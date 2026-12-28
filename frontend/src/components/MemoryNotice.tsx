/** Memory-pressure notice — shown while the machine's memory reads low or
 * critical (GET /api/system/memory, backend/memory_pressure.py). A big job
 * can start agents faster than the machine holds them; once RAM runs out the
 * box swaps and the OOM killer takes agents down mid-turn. This says so
 * BEFORE that happens, with what helps next to it.
 *
 * One line along the foot of the window, just above the bottom bar, that the
 * page makes room for (MemoryNotice.css): it covers no control on any page,
 * Settings included (judge 2, N11). It says the pressure once, in words
 * ("Memory is nearly full; things will be slow."); the numbers — free
 * memory, swap, the stall, heavy jobs held back — are under "See what's
 * using it".
 *
 * Its first button is the fix: "Put 2 idle agents to sleep", counted by the
 * server by the rule the press applies (`sleep_now`, backend core/sleep
 * .offer), so it never offers what it then refuses (judge 2, D3). With
 * nothing to put to sleep it says why and leads with what does help: See
 * what's using it, and Move to when a computer of yours has room.
 *
 * "Hide" lasts until the level gets WORSE (low → critical) or clears and
 * comes back: a hidden "low" must not swallow the "critical" that follows. */

import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useMemory } from "../state/queries";
import { MemoryPopAt } from "./usage/OverallMemory";
import type { MemoryReading } from "../api/types";
import { Icon } from "../icons";
import { parkedTitles } from "../lib/terminals";
import { displayName } from "../state/store";
import { nothingToSleepWhy, sleepOffer, sleepOfferWords } from "./usage/memoryActs";
import { useActSessions, useRoomyComputer } from "./usage/useMemoryActs";
import { pressSleepAndSay } from "./usage/sleepPress";
import { windowsIsShort } from "./usage/memoryModel";
import { pressureWord } from "../words";
import "./MemoryNoticeRoom.css";

// The press is shared with the sidebar (./usage/sleepPress); kept importable here.
export { pressSleep } from "./usage/sleepPress";
// The numbers moved to the popover (./usage/memoryModel); kept importable here.
export { memoryDetail, memoryReason, slotsLine, windowsDetail, windowsIsShort } from "./usage/memoryModel";

const RANK: Record<string, number> = { ok: 0, unknown: 0, low: 1, critical: 2 };

/** The state's one name (words.json `pressure`, OD-63): the same as the
 * bottom bar's item. The notice's label for a screen reader and its
 * tooltip; the line itself says it in a sentence. Exported for tests. */
export function memoryHead(windows: boolean): string {
  return pressureWord("memory") + (windows ? " on Windows" : "");
}

/** The pressure, said once, in words a person knows. Exported for tests. */
export function pressureLine(critical: boolean, windows: boolean): string {
  const what = windows ? "Windows memory" : "Memory";
  if (critical) return what + " is full; things will be slow and agents may be stopped.";
  return what + " is nearly full; things will be slow.";
}

/** What WSL's case adds: the one thing only Windows can do about it. */
const WINDOWS_HINT = "Close Windows apps, or run wsl --shutdown and reopen, to make WSL give memory back.";

/** The page makes room for the notice: its height, as `--memory-strip-h` on
 * the root (MemoryNotice.css adds it to the bottom bar's strip). */
function useStripHeight(ref: React.RefObject<HTMLDivElement | null>, on: boolean) {
  useLayoutEffect(() => {
    const el = ref.current;
    const root = document.documentElement;
    if (!on || !el) return;
    const put = () => root.style.setProperty("--memory-strip-h", Math.ceil(el.getBoundingClientRect().height) + "px");
    put();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(put) : null;
    ro?.observe(el);
    return () => {
      ro?.disconnect();
      root.style.removeProperty("--memory-strip-h");
    };
  }, [ref, on]);
}

export function MemoryNotice() {
  const { data, isError } = useMemory();
  // The level the user hid it at; 0 = not hidden.
  const [hiddenAt, setHiddenAt] = useState(0);
  // "See what's using it": the Memory popover, at this button.
  const seeRef = useRef<HTMLButtonElement | null>(null);
  const stripRef = useRef<HTMLDivElement | null>(null);
  const [popHere, setPopHere] = useState(false);
  const [sleeping, setSleeping] = useState(false);
  const acts = useActSessions();
  const rank = RANK[data?.level || "ok"] ?? 0;
  const shown = !!data && !isError && rank > 0 && !(hiddenAt && rank <= hiddenAt);
  const now = data?.sleep_now ?? null;
  const parked = parkedTitles();
  const offer = sleepOffer(acts, now, parked);
  const words = sleepOfferWords(offer);
  // Only while it helps: a computer of yours with room (reads the computers).
  const target = useRoomyComputer(shown && !words);
  useStripHeight(stripRef, shown);
  // Cleared (or worsened past what was hidden): forget the hide.
  if (hiddenAt && (rank === 0 || rank > hiddenAt)) setHiddenAt(0);
  // The notice went away (hidden, or memory recovered): its popover goes too.
  if (!shown && popHere) setPopHere(false);
  if (!data || !shown) return null;

  const critical = data.level === "critical";
  const windows = windowsIsShort(data as MemoryReading);
  const why = words ? "" : nothingToSleepWhy(now, parked, displayName);
  const togglePop = (ev: React.MouseEvent) => {
    // the popover's outside-click close must not see this click
    ev.stopPropagation();
    setPopHere((o) => !o);
  };
  return createPortal(
    <div
      id="memory-notice"
      ref={stripRef}
      role="status"
      aria-label={memoryHead(windows)}
      title={memoryHead(windows)}
      className={critical ? "critical" : ""}
    >
      <span className="mn-say">
        <Icon name="st-failed" size={14} />
        <span className="mn-line">{pressureLine(critical, windows)}</span>
        {windows && <span className="mn-hint">{WINDOWS_HINT}</span>}
        {why && <span className="mn-hint mn-why">Nothing to put to sleep: {why}.</span>}
      </span>
      <span className="mn-foot">
        {words && (
          <button
            type="button"
            className="btn btn-primary btn-sm mn-sleep"
            disabled={sleeping}
            title="Their conversations are kept; each wakes on your next message"
            onClick={() => {
              setSleeping(true);
              void pressSleepAndSay(offer.release).finally(() => setSleeping(false));
            }}
          >
            {words.label}
            {words.frees && <span className="mn-frees"> · {words.frees}</span>}
          </button>
        )}
        <button
          type="button"
          ref={seeRef}
          className={"btn btn-sm mn-see " + (words ? "btn-secondary" : "btn-primary")}
          title="Free memory, swap and what each session holds, biggest first"
          onClick={(ev) => { ev.stopPropagation(); setPopHere((o) => !o); }}
        >
          See what&apos;s using it
        </button>
        {!words && target && (
          <button
            type="button"
            className="btn btn-secondary btn-sm mn-move"
            title={(target.room ? target.name + ": " + target.room + ". " : "") + "Pick a session in the list; it goes at its next pause."}
            onClick={togglePop}
          >
            Move to {target.name}…
          </button>
        )}
        <button type="button" className="btn btn-ghost btn-sm mn-btn" onClick={() => setHiddenAt(rank)}>
          Hide
        </button>
      </span>
      {popHere && seeRef.current && <MemoryPopAt anchor={seeRef.current} className="mem-pop-over-notice" rise onClose={() => setPopHere(false)} />}
    </div>,
    document.body
  );
}
