/** Memory-pressure notice — shown while the machine's memory reads low or
 * critical (GET /api/system/memory, backend/memory_pressure.py). A big job
 * can start agents faster than the machine holds them; once RAM runs out the
 * box swaps and the OOM killer takes agents down mid-turn. This says so
 * BEFORE that happens, and says what MindFlock is already doing about it:
 * automatic starts wait in the launch gate's queue (backend
 * core/launch_gate.py), team runs start no new lines, and a person's own
 * New / Start asks first (lib/memoryConfirm).
 *
 * While the card is up it also says what `mindflock slot` is holding back
 * (GET /api/system/slots): heavy commands — test suites, builds — queued for
 * a machine-wide slot instead of all running at once.
 *
 * "Hide" lasts until the level gets WORSE (low → critical) or clears and
 * comes back: a hidden "low" must not swallow the "critical" that follows. */

import { useRef, useState } from "react";
import { useMemory, useSlots } from "../state/queries";
import { MemoryPopAt } from "./usage/OverallMemory";
import type { MemoryReading, SlotJob, SlotsReading } from "../api/types";
import { FREE_MEMORY_HINT, SLOW_SESSIONS_LINE } from "../lib/memorySlow";
import { Icon } from "../icons";
import { memoryConfirmDeps, sleptLine } from "../lib/memoryConfirm";
import { toast } from "../lib/toast";
import { refreshInstances } from "../state/queries";
import { sleepOffer, sleepOfferWords } from "./usage/memoryActs";
import { useActSessions } from "./usage/useMemoryActs";

const GB = 1024 ** 3;
const RANK: Record<string, number> = { ok: 0, unknown: 0, low: 1, critical: 2 };

function gb(n?: number): string {
  return ((n || 0) / GB).toFixed(1) + " GB";
}

/** "2.1 GB free of 23.5 GB (9%) · swap 86% used · stalled 17% of the last
 * minute" — only the parts that say something. Swap in use is left out on
 * macOS (the snapshot has `available_source` only there): it sizes its swap
 * files to what it has swapped, so "swap 86% used" is routine, not a sign.
 * Exported for tests. */
export function memoryDetail(m: MemoryReading, omitStall = false): string {
  const bits = [gb(m.available) + " free of " + gb(m.total) + " (" + Math.round(m.available_pct || 0) + "%)"];
  const swapTotal = m.swap_total || 0;
  if (swapTotal > 0 && m.available_source == null) {
    const used = 1 - (m.swap_free || 0) / swapTotal;
    if (used >= 0.25) bits.push("swap " + Math.round(used * 100) + "% used");
  }
  // The stall is said once: when the server's reason (memoryReason, the line
  // under this one) already names it, it is left out here.
  const stall = m.psi?.some_avg60 || 0;
  const said = (m.why || []).some((w) => typeof w === "string" && /stall/i.test(w));
  if (stall >= 5 && !omitStall && !said) bits.push("stalled on memory " + Math.round(stall) + "% of the last minute");
  return bits.join(" · ");
}

/** Why the level is what it is, in the server's words: "Processes stalled
 * on memory 34% of the last minute" (the snapshot's `why`), else its
 * `message`, "" when neither says. Shown under the GB numbers so a
 * "critically low" header over 13 GB free names its real cause (a stall,
 * swap-in, an OOM kill, Windows' commit charge). Exported for tests. */
export function memoryReason(m: MemoryReading): string {
  const why = (m.why || []).filter((w) => typeof w === "string" && w.trim());
  const line = why.length ? why.join("; ") : (m.message || "").trim();
  return line ? line.charAt(0).toUpperCase() + line.slice(1) : "";
}

/** Whether WINDOWS (the WSL host), not the Linux side, is what reads low:
 * the host's level is set and at least as bad as the guest's. Then the
 * notice must show Windows' numbers — "13.4 GB free of 19.5 GB" under
 * "critically low" read as a bug when the 13.4 GB was inside WSL. */
export function windowsIsShort(m: MemoryReading): boolean {
  const host = RANK[m.host?.level || "ok"] ?? 0;
  const guest = RANK[m.guest_level || "ok"] ?? 0;
  return host > 0 && host >= guest;
}

/** "Windows: 0.5 GB free of 31.4 GB (2%) · WSL can reuse 0.3 GB it already
 * holds · WSL holds 5.1 GB it isn't using" — exported for tests. The reuse part is what
 * the server counts as Windows headroom (memory_pressure.host_headroom): WSL's
 * page cache is already Windows' memory spent, so a new agent reusing it costs
 * Windows nothing; it is named so the reader sees why the level is what it is. */
export function windowsDetail(m: MemoryReading): string {
  const h = m.host || {};
  const bits = ["Windows: " + gb(h.available) + " free of " + gb(h.total) + " (" + Math.round(h.available_pct || 0) + "%)"];
  if ((h.guest_reusable || 0) >= 0.1 * GB) bits.push("WSL can reuse " + gb(h.guest_reusable) + " it already holds");
  if (m.total) bits.push("WSL holds " + gb(m.available) + " it isn't using");
  return bits.join(" · ");
}

/** The notice's head, in the words table's name for the state ("Memory:
 * tight", SPEC §13.1, §17.4): "Memory is tight", "Memory is very tight —
 * agents may be killed", or Windows' own when it is what reads short. */
export function noticeHead(critical: boolean, windows: boolean): string {
  return (windows ? "Windows memory is " : "Memory is ") + (critical ? "very tight" : "tight");
}

/** Who a slot job is: its session, else its folder, else its pid. */
function jobName(j: SlotJob): string {
  if (j.session) return j.session;
  const base = (j.cwd || "").replace(/\/+$/, "").split("/").pop();
  return base || (j.pid ? "pid " + j.pid : "a job");
}

/** "Heavy jobs: fix-auth running · 2 waiting for a slot" — what
 * `mindflock slot` is holding back right now, "" when nothing uses it.
 * Exported for tests. */
export function slotsLine(s: SlotsReading | undefined): string {
  if (!s || (!s.running && !s.waiting)) return "";
  const holders = s.pools.flatMap((p) => p.holders);
  const bits: string[] = [];
  if (holders.length) {
    const names = holders.slice(0, 2).map(jobName).join(", ");
    const more = holders.length > 2 ? " +" + (holders.length - 2) : "";
    bits.push(names + more + " running");
  }
  if (s.waiting) bits.push(s.waiting + " waiting for a slot");
  return "Heavy jobs: " + bits.join(" · ");
}

export function MemoryNotice() {
  const { data, isError } = useMemory();
  // The level the user hid it at; 0 = not hidden.
  const [hiddenAt, setHiddenAt] = useState(0);
  // "See what's using it": the Memory popover, at this button.
  const seeRef = useRef<HTMLButtonElement | null>(null);
  const [popHere, setPopHere] = useState(false);
  const [sleeping, setSleeping] = useState(false);
  // "Put 3 idle agents to sleep · frees about 1.2 GB" (finding 6): the fix
  // the notice names, as its first button.
  const acts = useActSessions();
  const rank = RANK[data?.level || "ok"] ?? 0;
  const shown = !!data && !isError && rank > 0 && !(hiddenAt && rank <= hiddenAt);
  // Only while the card is up: the slots are context for low memory.
  const { data: slots } = useSlots(shown);
  // Cleared (or worsened past what was hidden): forget the hide.
  if (hiddenAt && (rank === 0 || rank > hiddenAt)) setHiddenAt(0);
  // The card went away (hidden, or memory recovered): its popover goes too.
  if (!shown && popHere) setPopHere(false);
  if (!data || !shown) return null;
  const heavy = slotsLine(slots);
  const offer = sleepOfferWords(sleepOffer(acts));

  const critical = data.level === "critical";
  const windows = windowsIsShort(data);
  const reason = memoryReason(data);
  // The reason is said once: the server's sentence names the stall, so the
  // numbers line leaves it out.
  const detail = windows ? windowsDetail(data) : memoryDetail(data, /stall/i.test(reason));
  return (
    <div id="memory-notice" role="status" className={critical ? "critical" : ""}>
      <div className="mn-head">
        <Icon name="st-failed" size={14} /> {noticeHead(critical, windows)}
      </div>
      <div className="mn-detail">{detail}</div>
      {reason && <div className="mn-detail mn-why">{reason}</div>}
      {heavy && <div className="mn-detail mn-slots">{heavy}</div>}
      <div className="mn-detail mn-slow">
        {SLOW_SESSIONS_LINE} {windows ? (
          <>
            Close Windows apps, or run <code>wsl --shutdown</code> and reopen to make WSL give memory back.
          </>
        ) : (
          FREE_MEMORY_HINT
        )}
        {critical ? " Agents may be killed soon." : ""}
      </div>
      <div className="mn-foot">
        {offer && (
          <button
            type="button"
            className="btn btn-primary btn-sm mn-sleep"
            disabled={sleeping}
            title="Their conversations are kept; each wakes on your next message"
            onClick={() => {
              setSleeping(true);
              void memoryConfirmDeps
                .sleepIdle()
                .then((a) => toast(sleptLine(a)))
                .catch((err) => toast("Couldn't put them to sleep: " + (err as Error).message))
                .finally(() => {
                  setSleeping(false);
                  void refreshInstances();
                });
            }}
          >
            {offer.label}
            {offer.frees && <span className="mn-frees"> · {offer.frees}</span>}
          </button>
        )}
        <button
          type="button"
          ref={seeRef}
          className="btn btn-secondary btn-sm mn-see"
          title="Sessions and other processes, biggest first"
          onClick={(ev) => {
            // the popover's outside-click close must not see this click
            ev.stopPropagation();
            setPopHere((o) => !o);
          }}
        >
          See what&apos;s using it
        </button>
        <button type="button" className="btn btn-ghost btn-sm mn-btn" onClick={() => setHiddenAt(rank)}>
          Hide
        </button>
      </div>
      {popHere && seeRef.current && <MemoryPopAt anchor={seeRef.current} className="mem-pop-over-notice" onClose={() => setPopHere(false)} />}
    </div>
  );
}
