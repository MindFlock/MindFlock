/** What this machine's memory is spent on, in two places:
 *
 *  - MemoryPopAt: the low-memory notice's "See what's using it" popover —
 *    the machine line, a last-hour sparkline, the sessions biggest first (a
 *    click opens one, as its rail row does), the processes "Outside
 *    MindFlock", "MindFlock itself" and your other devices.
 *  - MemoryDetails: the bottom bar's This computer popover's Details fold
 *    (SPEC §12.2(b) U5) — the sparkline, Outside MindFlock and MindFlock
 *    itself, read only while the fold is open.
 *
 * The model is pure in ./memoryModel. (The top bar's CPU and Mem gauges that
 * first drew this popover are gone: SPEC §5.1 puts them in the bottom bar.) */

import { useMemo } from "react";
import { useInstances, useMemory, useMemoryDetail, useMemoryHistory, useSlots } from "../../state/queries";
import { useUi } from "../../state/store";
import { selectSession } from "../../lib/sessionActions";
import { UsagePopNote, UsagePopTable, UsagePopover } from "./UsagePopover";
import {
  machineFromDetail,
  machineFromReading,
  memoryPopModel,
  memoryReasons,
  noticeNumbers,
  sparkPoints,
  type MemoryPopRow,
} from "./memoryModel";
import { fmtMb } from "../../lib/sessionMemory";
import { SelfMemorySection } from "./SelfMemory";
import { OtherDevicesSection } from "./OtherDevices";
import { gateWhy } from "../../lib/waitWhy";
import { sleepSession } from "../../lib/wake";
import { actionConsequence, actionWord } from "../../words";
import { btnClass } from "../ui/Button";
import { cancelMove, moveLineWords, requestMove, useMoveLine } from "../devices/MoveToMenu";
import { moveWords, rowActs, type RowActs } from "./memoryActs";
import { useActSessions, useRoomyComputer } from "./useMemoryActs";
import {
  namespaceDetail,
  useDeviceMemory,
  useDeviceMemoryDetail,
  useDeviceMemoryHistory,
  type GaugeDevice,
} from "../../lib/deviceGauges";

const SPARK_W = 200;
const SPARK_H = 28;

function BarRows({ rows, onPick, actsFor }: { rows: MemoryPopRow[]; onPick?: (title: string) => void; actsFor?: (title: string) => RowActs }) {
  return (
    <ul className="mem-pop-list">
      {rows.map((r) => {
        const inner = (
          <>
            <span className="mem-pop-name">
              <span className="mem-pop-label">{r.label}</span>
              {r.sub && <span className="mem-pop-sub">{r.sub}</span>}
            </span>
            <span className="mem-pop-bar" aria-hidden="true">
              <span style={{ width: Math.max(2, Math.round(r.frac * 100)) + "%" }} />
            </span>
            <span className="mem-pop-num">{r.value}</span>
          </>
        );
        const acts = actsFor && r.title ? actsFor(r.title) : null;
        return (
          <li key={r.key}>
            {onPick && r.title ? (
              <button
                type="button"
                className="mem-pop-row mem-pop-pick"
                title={r.tip}
                onClick={(ev) => {
                  ev.stopPropagation();
                  onPick(r.title);
                }}
              >
                {inner}
              </button>
            ) : (
              <div className="mem-pop-row" title={r.tip}>
                {inner}
              </div>
            )}
            {acts && (acts.sleep || acts.move) && <RowActButtons title={r.title} acts={acts} />}
          </li>
        );
      })}
    </ul>
  );
}

/** What a session row offers while memory is tight (./memoryActs): Sleep
 * beside an idle one, "Move to mac-mini" when a computer has room. Once a
 * move is asked for, the row says so in the same place at once — "To
 * mac-mini at its next pause · Cancel" — and a refusal comes back there in
 * its words, with Try again (judge 2, D5). */
function RowActButtons({ title, acts }: { title: string; acts: RowActs }) {
  const inst = useInstances().data?.find((i) => i.title === title);
  const line = useMoveLine(inst ?? { title });
  const said = moveLineWords(line, inst?.provider);
  if (line && said)
    return (
      <span className="mem-pop-acts mem-pop-moving">
        <span className="mem-pop-move-line" title={said.title}>
          {said.text}
        </span>
        {said.cancel && (
          <button
            type="button"
            className={btnClass("secondary", "sm") + " mem-pop-cancel"}
            onClick={(ev) => {
              ev.stopPropagation();
              cancelMove(title);
            }}
          >
            Cancel
          </button>
        )}
        {line.stage === "failed" && !line.back && (
          <button
            type="button"
            className={btnClass("secondary", "sm") + " mem-pop-again"}
            onClick={(ev) => {
              ev.stopPropagation();
              requestMove(title, line.device, line.label || line.device);
            }}
          >
            Try again
          </button>
        )}
      </span>
    );
  return (
    <span className="mem-pop-acts">
      {acts.sleep && (
        <button
          type="button"
          className={btnClass("secondary", "sm") + " mem-pop-sleep"}
          title={actionConsequence("sleep")}
          onClick={(ev) => {
            ev.stopPropagation();
            void sleepSession(title);
          }}
        >
          {actionWord("sleep")}
        </button>
      )}
      {acts.move && (
        <button
          type="button"
          className={btnClass("secondary", "sm") + " mem-pop-move"}
          title={(acts.move.room ? acts.move.name + ": " + acts.move.room + ". " : "") + "It goes at its next pause, with its branch and changes."}
          onClick={(ev) => {
            ev.stopPropagation();
            requestMove(title, acts.move!.key, acts.move!.name);
          }}
        >
          {moveWords(acts.move)}
        </button>
      )}
    </span>
  );
}

/** The numbers behind the row and its popover: the machine (detail, else the
 * notice's reading), the reasons, and — while open — the popover's model and
 * last-hour sparkline. `detailOn` polls /api/memory. `device`: another of
 * your devices to read instead (its own routes, through the relay); this
 * machine's /api/memory and history then stay idle. `failed`: that device
 * did not answer — never this machine's numbers in its place. */
function useMemoryPopData(open: boolean, detailOn: boolean, device: GaugeDevice | null = null) {
  const aliases = useUi((s) => s.aliases);
  const dk = device?.key ?? null;
  // /api/memory polls only while asked to; /api/system/memory is the memory
  // notice's own query (always on), reused as the fallback.
  const localQ = useMemoryDetail(detailOn && !dk);
  const { data: localReading } = useMemory();
  const remoteQ = useDeviceMemoryDetail(dk, detailOn);
  const { data: remoteReading } = useDeviceMemory(dk, detailOn);
  const detailQ = dk ? remoteQ : localQ;
  const reading = dk ? remoteReading : localReading;
  const detail = useMemo(() => {
    if (detailQ.isError) return null;
    return dk ? namespaceDetail(detailQ.data, dk) : detailQ.data ?? null;
  }, [detailQ.isError, detailQ.data, dk]);
  const { data: localHist } = useMemoryHistory(open && !!detail && !dk);
  const { data: remoteHist } = useDeviceMemoryHistory(dk, open && !!detail);
  const hist = dk ? remoteHist : localHist;
  const failed = !!dk && detailQ.isError;

  const machine = useMemo(
    () => (detail ? machineFromDetail(detail.system) : machineFromReading(reading)),
    [detail, reading],
  );
  // The same words as the rail's wait bar (lib/waitWhy) and the memory
  // notice's reasons: an OK level beside a queue never reads "room to spare",
  // and a low one says what the server saw (stalls, swap-in, OOM kills…).
  const ctx = useMemo(
    () => ({ gate: gateWhy(reading?.gate), reasons: memoryReasons(reading) }),
    [reading],
  );
  const model = useMemo(
    () => (open ? memoryPopModel(detail, machine, aliases, ctx) : null),
    [open, detail, machine, aliases, ctx],
  );
  const spark = useMemo(
    () => (open && hist ? sparkPoints(hist.samples, SPARK_W, SPARK_H) : null),
    [open, hist],
  );
  return { detailQ, machine, ctx, model, spark, failed, reading };
}

/** Pick a session from the popover: what a rail row's click does
 * (SidebarRow reselect) — focus it, and on a narrow window close the sidebar
 * overlay over it. */
function pickSession(t: string) {
  selectSession(t);
  const ui = useUi.getState();
  if (ui.narrow && !ui.sidebarHidden) ui.toggleSidebar();
}

/** The popover's inside: the machine, the sparkline, the sessions biggest
 * first, the processes outside MindFlock. */
function MemoryPopBody({ model, spark, onPick, where, actsFor, numbers }: {
  model: NonNullable<ReturnType<typeof useMemoryPopData>["model"]>;
  spark: ReturnType<typeof useMemoryPopData>["spark"];
  onPick: (title: string) => void;
  /** Sleep and Move to per session (this machine's notice popover). */
  actsFor?: (title: string) => RowActs;
  /** Another of your devices' name; absent = this machine. */
  where?: string;
  /** The memory notice's numbers (free memory, swap, the stall, heavy jobs
   * held back): the notice says the pressure in words and leaves these here. */
  numbers?: string[];
}) {
  return (
    <>
      <div className={"usage-pop-head" + (model.tone ? " mem-" + model.tone : "")}>{where || "This machine"}</div>
      <UsagePopTable rows={model.machine} />
      {numbers?.map((n) => (
        <div key={n} className="mem-pop-number">
          {n}
        </div>
      ))}
      {spark && <MemorySpark spark={spark} />}
      {model.sessions.length > 0 && (
        <>
          <div className="usage-pop-head mem-pop-sec">Sessions</div>
          <BarRows rows={model.sessions} onPick={onPick} actsFor={actsFor} />
        </>
      )}
      {model.others.length > 0 && (
        <>
          <div className="usage-pop-head mem-pop-sec">Outside MindFlock</div>
          <BarRows rows={model.others} />
        </>
      )}
      {!where && <SelfMemorySection open />}
      {!where && <OtherDevicesSection open />}
      <UsagePopNote
        text={
          model.machineOnly
            ? "This server reports the machine only — update MindFlock to see what each session holds."
            : "Each session counts its whole process tree (agent, MCP servers, tests), sampled every 15 s."
        }
      />
    </>
  );
}

/** The This computer popover's Details fold (SPEC §12.2(b) U5): the
 * last-hour graph, "Outside MindFlock" and "MindFlock itself". Mounted only
 * while the fold is open, so its reads (the history, /api/self/memory) run
 * only then. */
export function MemoryDetails() {
  const { model, spark } = useMemoryPopData(true, true);
  if (!model) return null;
  return (
    <div className="mem-details">
      {spark && <MemorySpark spark={spark} />}
      {model.others.length > 0 && (
        <>
          <div className="usage-pop-head mem-pop-sec">Outside MindFlock</div>
          <BarRows rows={model.others} />
        </>
      )}
      <SelfMemorySection open />
    </div>
  );
}

function MemorySpark({ spark }: { spark: NonNullable<ReturnType<typeof useMemoryPopData>["spark"]> }) {
  return (
    <div className="mem-spark" title={"Memory in use over the last hour — now " + fmtMb(spark.lastUsedMb) + " of " + fmtMb(spark.totalMb)}>
      <svg viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} preserveAspectRatio="none" role="img" aria-label="Memory in use over the last hour">
        <polyline points={spark.points} fill="none" vectorEffect="non-scaling-stroke" />
      </svg>
      <span className="mem-spark-cap">last hour</span>
    </div>
  );
}

/** The Memory popover anchored at the low-memory notice's "See what's
 * using it". */
export function MemoryPopAt({ anchor, className, onClose, rise }: { anchor: HTMLElement; className?: string; onClose: () => void; rise?: boolean }) {
  const { model, spark, reading } = useMemoryPopData(true, true);
  const { data: slots } = useSlots(true);
  // Sleep beside each idle session, Move to where a computer has room
  // (first-time judge, finding 6).
  const sessions = useActSessions();
  const target = useRoomyComputer(true);
  const byTitle = useMemo(() => new Map(sessions.map((s) => [s.title, s])), [sessions]);
  if (!model) return null;
  return (
    <UsagePopover anchor={anchor} className={className} onClose={onClose} rise={rise}>
      <MemoryPopBody
        model={model}
        spark={spark}
        actsFor={(t) => rowActs(byTitle.get(t), target)}
        numbers={noticeNumbers(reading, slots)}
        onPick={(t) => {
          pickSession(t);
          onClose();
        }}
      />
    </UsagePopover>
  );
}
