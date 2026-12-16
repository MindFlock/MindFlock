/** The top bar's machine gauges — CPU and Mem, beside the agent's usage
 * (TopGauges): each a short label, a small meter and a number ("CPU 31%",
 * "Mem 3.3/25 GB", Gauge), amber / red when the machine is short. Either
 * opens the same body-mounted popover (UsagePopover, dropping down from the
 * bar): the machine line, the sessions biggest first (a click opens one, as
 * its rail row does), the processes "Outside MindFlock", and a last-hour
 * sparkline. Its own bar key ("memory" in sidebar/barDefs) so Customize
 * hides it like Usage. The model is pure in ./memoryModel and ./cpuModel.
 *
 * The low-memory notice's "See what's using it" opens the same popover:
 * through the store (askMemoryPop) on the Mem gauge when it is on screen,
 * else anchored at the notice's own button (MemoryPopAt).
 *
 * While a session on another of your devices is focused, the gauges read THAT
 * device's memory, named for it (lib/deviceGauges) — this machine's polls
 * pause meanwhile; a device that can't answer reads "can't read memory". The
 * notice is about this machine, so it then opens its own popover.
 *
 * Without focusing anything, the popover's "Your other devices" section
 * (OtherDevices) has one line per linked device from the placement reports
 * this server already pulls. */

import { useEffect, useMemo, useRef, useState } from "react";
import { useMemory, useMemoryDetail, useMemoryHistory } from "../../state/queries";
import { useUi } from "../../state/store";
import { selectSession } from "../../lib/sessionActions";
import { UsagePopNote, UsagePopTable, UsagePopover } from "./UsagePopover";
import {
  machineFromDetail,
  machineFromReading,
  memoryPopModel,
  memoryReasons,
  memoryGauge,
  sparkPoints,
  type MemoryPopRow,
} from "./memoryModel";
import { fmtMb } from "../../lib/sessionMemory";
import { cpuGauge, cpuLine } from "./cpuModel";
import { Gauge } from "./Gauge";
import { SelfMemorySection } from "./SelfMemory";
import { OtherDevicesSection } from "./OtherDevices";
import { gateWhy } from "../../lib/waitWhy";
import {
  cantReadText,
  namespaceDetail,
  useDeviceMemory,
  useDeviceMemoryDetail,
  useDeviceMemoryHistory,
  useGaugeDevice,
  type GaugeDevice,
} from "../../lib/deviceGauges";

const SPARK_W = 200;
const SPARK_H = 28;

function BarRows({ rows, onPick }: { rows: MemoryPopRow[]; onPick?: (title: string) => void }) {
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
          </li>
        );
      })}
    </ul>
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
function MemoryPopBody({ model, spark, onPick, where }: {
  model: NonNullable<ReturnType<typeof useMemoryPopData>["model"]>;
  spark: ReturnType<typeof useMemoryPopData>["spark"];
  onPick: (title: string) => void;
  /** Another of your devices' name; absent = this machine. */
  where?: string;
}) {
  return (
    <>
      <div className={"usage-pop-head" + (model.tone ? " mem-" + model.tone : "")}>{where || "This machine"}</div>
      <UsagePopTable rows={model.machine} />
      {spark && (
        <div className="mem-spark" title={"Memory in use over the last hour — now " + fmtMb(spark.lastUsedMb) + " of " + fmtMb(spark.totalMb)}>
          <svg
            viewBox={`0 0 ${SPARK_W} ${SPARK_H}`}
            preserveAspectRatio="none"
            role="img"
            aria-label="Memory in use over the last hour"
          >
            <polyline points={spark.points} fill="none" vectorEffect="non-scaling-stroke" />
          </svg>
          <span className="mem-spark-cap">last hour</span>
        </div>
      )}
      {model.sessions.length > 0 && (
        <>
          <div className="usage-pop-head mem-pop-sec">Sessions</div>
          <BarRows rows={model.sessions} onPick={onPick} />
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

/** Whether the top bar's Mem gauge is on screen to open its popover from:
 * it is drawn (Customize can hide it; the bar shows only its dot on a narrow
 * window, still a box) and it is reading THIS machine (`data-device` names
 * another device it reads). The rail no longer matters: the gauge is not in it. */
export function memoryRowShown(row: HTMLElement | null): boolean {
  return !!row && row.offsetParent !== null && !row.getAttribute("data-device");
}

/** The Memory popover anchored somewhere else (the low-memory notice's
 * button), for when the sidebar's row is not on screen. */
export function MemoryPopAt({ anchor, className, onClose }: { anchor: HTMLElement; className?: string; onClose: () => void }) {
  const { model, spark } = useMemoryPopData(true, true);
  if (!model) return null;
  return (
    <UsagePopover anchor={anchor} className={className} onClose={onClose}>
      <MemoryPopBody
        model={model}
        spark={spark}
        onPick={(t) => {
          pickSession(t);
          onClose();
        }}
      />
    </UsagePopover>
  );
}

export function OverallMemory() {
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const cpuRef = useRef<HTMLButtonElement | null>(null);
  // The popover hangs from whichever gauge opened it (CPU or Mem: the same
  // machine, one popover); null = closed.
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const open = anchor != null;
  const device = useGaugeDevice();
  // The top bar is always on screen, so the detail polls as the rail's row
  // did whenever the rail showed.
  const { detailQ, machine, ctx, model, spark, failed, reading } = useMemoryPopData(open, true, device);
  const where = device?.label;
  const mem = memoryGauge(machine, ctx, where);
  // The CPU beside it (cpuModel): quiet when normal, amber / red when the
  // machine is choking — the 2026-12-14 load of 34 read "8.1 / 25.4 GB" here.
  const cpu = cpuLine(reading?.cpu, where);
  // Another device: its popover closes when the focus moves to another one.
  const shownKey = device?.key ?? "";
  const lastKey = useRef(shownKey);
  useEffect(() => {
    if (lastKey.current === shownKey) return;
    lastKey.current = shownKey;
    setAnchor(null);
  }, [shownKey]);

  // Asked from elsewhere (the low-memory notice): open, with fresh numbers.
  const ask = useUi((s) => s.memoryPopAsk);
  const seenAsk = useRef(ask);
  useEffect(() => {
    if (ask === seenAsk.current) return;
    seenAsk.current = ask;
    if (!btnRef.current) return;
    setAnchor(btnRef.current);
    void detailQ.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ask]);

  // Opening is the moment someone reads these numbers: fresh ones.
  const toggleFrom = (el: HTMLElement | null) => {
    if (!el) return;
    if (anchor === el) return setAnchor(null);
    if (!anchor) void detailQ.refetch();
    setAnchor(el);
  };

  // Another device that does not answer (offline, or too old to share it):
  // say so, under its name — never this machine's numbers.
  if (device && failed) {
    const cant = cantReadText(device.label, "memory");
    return (
      <Gauge
        id="overall-memory"
        className="device-cant-read"
        device={device.key}
        view={{ label: "Mem", share: null, value: "—", tone: "", title: cant.title }}
        onClick={(ev) => {
          ev.stopPropagation();
          void detailQ.refetch();
        }}
      />
    );
  }
  // Nothing measured at all (memory unreadable — a kernel without
  // /proc/meminfo, psutil failing — or the server down): no Mem gauge.
  // Another device still being asked keeps its gauge ("Mem —"). The CPU
  // gauge can still stand alone (a load average needs no memory reading).
  if (machine.totalMb == null && !device) return cpu ? <Gauge id="overall-cpu" view={cpuGauge(cpu)} /> : null;

  return (
    <>
      {cpu && (
        <Gauge
          id="overall-cpu"
          btnRef={cpuRef}
          device={device?.key}
          view={cpuGauge(cpu)}
          onClick={(ev) => {
            ev.stopPropagation();
            toggleFrom(cpuRef.current);
          }}
        />
      )}
      <Gauge
        id="overall-memory"
        btnRef={btnRef}
        device={device?.key}
        view={mem}
        onClick={(ev) => {
          ev.stopPropagation();
          toggleFrom(btnRef.current);
        }}
      />
      {open && anchor && model && (
        <UsagePopover anchor={anchor} onClose={() => setAnchor(null)}>
          <MemoryPopBody
            model={model}
            spark={spark}
            where={where}
            onPick={(t) => {
              pickSession(t);
              setAnchor(null);
            }}
          />
        </UsagePopover>
      )}
    </>
  );
}
