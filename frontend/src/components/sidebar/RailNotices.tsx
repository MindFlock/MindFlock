/** The rail's notices as ONE line that opens (first-time judge, finding 7:
 * "Agent limit reached — new agents wait", "1 offline after a crash" and
 * the Customize tip stacked three blocks over the sessions and pushed them
 * down).
 *
 *   one notice     that notice's own compact row, as before
 *   two or more    "▸ 2 notices · Agent limit reached — new agents wait…",
 *                  a button; it opens to the rows, and ▾ folds them again
 *
 * The wait line (./MemoryWaitBar), the offline bar (./OfflineBar) and the
 * tip each decide whether they show; this only arranges them. Open or
 * folded is this page's (a new notice does not reopen it). */

import { useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import { useUi } from "../../state/store";
import { useMemoryWaitBar } from "./MemoryWaitBar";
import { useOfflineBar } from "./OfflineBar";

/** The tip's id (the dismissed-hints set, as `<Hint id="customize">`). */
export const TIP_ID = "customize";
// Short, and its row wraps to two lines: at 1440 the old sentence was cut
// at "The sidebar can show more, such…" and had to be clicked (judge 7).
export const TIP_WORDS = "Add saved prompts and more: the gear below.";

/** The folded line's words: "2 notices". Pure. */
export function noticesLine(n: number): string {
  return n === 1 ? "1 notice" : n + " notices";
}

/** Whether the notices fold into one line (two or more). Pure. */
export function foldsNotices(n: number): boolean {
  return n >= 2;
}

/** The tip as a compact row: the sentence (two lines at most, its whole in
 * the tooltip) and ×. */
export function TipRow() {
  const dismissHint = useUi((s) => s.dismissHint);
  return (
    <div className="rn-tip" role="note" title={TIP_WORDS}>
      <Icon name="idea" size={12} />
      <span className="rn-tip-text">{TIP_WORDS}</span>
      <button type="button" className="rn-x" aria-label="Dismiss hint" title="Dismiss this hint" onClick={() => dismissHint(TIP_ID)}>
        <Icon name="x" size={12} />
      </button>
    </div>
  );
}

export function RailNotices({ tip }: { tip: boolean }) {
  const wait = useMemoryWaitBar();
  const offline = useOfflineBar();
  const hintsOn = useUi((s) => s.hintsEnabled);
  const tipGone = useUi((s) => s.dismissedHints.has(TIP_ID));
  const [open, setOpen] = useState(false);
  const rows: { id: string; node: ReactNode; words: string }[] = [];
  if (wait) rows.push({ id: "wait", node: wait, words: "Agents wait to start" });
  if (offline) rows.push({ id: "offline", node: offline, words: "Agents offline" });
  if (tip && hintsOn && !tipGone) rows.push({ id: "tip", node: <TipRow />, words: "A tip" });
  if (!rows.length) return null;
  if (!foldsNotices(rows.length)) return <div className="rail-notices">{rows[0].node}</div>;
  const line = noticesLine(rows.length);
  return (
    <div className="rail-notices" data-open={open ? "true" : undefined}>
      <button
        type="button"
        className="rn-fold"
        id="rail-notices-fold"
        aria-expanded={open}
        title={rows.map((r) => r.words).join(" · ")}
        onClick={() => setOpen(!open)}
      >
        <Icon name={open ? "chev-d" : "chev-r"} size={12} />
        {/* Folded: what the notices are, then their count as a small mark —
            the fixed words give way, never the notices' own (judge 8
            finding 10: "3 notices · Agents wait to start · Agents …"). */}
        {open ? (
          <span className="rn-fold-n">{line}</span>
        ) : (
          <>
            <span className="rn-fold-what">{rows.map((r) => r.words).join(" · ")}</span>
            <span className="rn-fold-count" aria-label={line}>
              {rows.length}
            </span>
          </>
        )}
      </button>
      {open && rows.map((r) => <div key={r.id}>{r.node}</div>)}
    </div>
  );
}
