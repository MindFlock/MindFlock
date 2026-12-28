/** What came of shipping a session, said on the session itself (judge 8,
 * finding 4): after "Looks great: commit, push, open PR" the pane went back
 * to "Done. Look over its work", the rail still said "Ready to review", and
 * the result only passed by in a toast (its bell row headed "Didn't work").
 *
 *   halted after the push   "Pushed · PR not opened: gh isn't installed"
 *                           it waits on you: the session's Needs you card
 *                           (backend decisions `ready_for_pr`) has Try again
 *   halted before the push  "Committed · not pushed: <reason>"
 *   finished                "PR #12 opened" / "PR #12 merged" / "Pushed"
 *
 * Read from the row's `autopilot` record (the Fast-track run a Yes that
 * ships arms) and said until the session's next change of state: once its
 * agent does anything after the run stopped (`activity_since` past the
 * record's `at`), the session reads as itself again. The rail (rowStatus)
 * and the pane (tileStatus) both read this one function. Pure. */

import type { Instance } from "../api/types";

export interface ShipOutcome {
  /** It did all it set out to do. */
  ok: boolean;
  /** The session's line: "Pushed · PR not opened: gh isn't installed". */
  line: string;
  /** The longer words: the whole reason, and how to try again. */
  tip: string;
}

/** The depths a Yes that ships carries the work to. */
const SHIPS = new Set(["push", "pr", "merge"]);

/** A reason short enough for a line: its first sentence, at most `max`
 * characters, cut at a word. */
export function shortReason(reason: string, max = 60): string {
  let t = String(reason || "").replace(/\s+/g, " ").trim();
  const dot = t.search(/[.;]\s/);
  if (dot > 0) t = t.slice(0, dot);
  t = t.replace(/[.;:\s]+$/, "");
  if (t.length <= max) return t;
  const cut = t.slice(0, max - 1).replace(/\s+\S*$/, "");
  return (cut || t.slice(0, max - 1)) + "…";
}

/** "PR #12" from a pull request's URL, else "The PR". */
export function prWords(url: string | null | undefined): string {
  const m = /\/pull\/(\d+)/.exec(String(url || ""));
  return m ? "PR #" + m[1] : "The PR";
}

/** What came of the session's last ship, while nothing newer happened. */
export function shipOutcomeOf(inst: Partial<Instance>): ShipOutcome | null {
  const run = inst.autopilot;
  if (!run || !SHIPS.has(run.depth) || (run.state !== "halted" && run.state !== "done")) return null;
  if (run.source === "flight") return null; // a route says it on its own strip
  const at = Number(run.at) || 0;
  if (!at) return null;
  // The next change of state ends it: the agent worked, asked, or went down
  // after the run stopped.
  if ((Number(inst.activity_since) || 0) > at + 1) return null;
  const act = String(inst.activity || "idle");
  if (act === "working" || act === "clarify") return null;
  const url = String(run.url || inst.pr_url || "");
  if (run.state === "done") {
    if (run.depth === "push") return { ok: true, line: "Pushed", tip: "Committed and pushed its branch." };
    if (inst.pr_merged) return { ok: true, line: prWords(url) + " merged", tip: "Committed, pushed, opened the PR and merged it." };
    if (url) return { ok: true, line: prWords(url) + " opened", tip: "Committed, pushed and opened " + prWords(url) + "." };
    return null;
  }
  const reason = String(run.reason || "").trim() || "it stopped";
  const why = shortReason(reason);
  const pushed = ["push", "pr", "merge"].includes(String(run.step || "")) || inst.stage === "pushed" || inst.stage === "pr";
  if (pushed && (run.depth === "pr" || run.depth === "merge") && !inst.pr_url)
    return {
      ok: false,
      line: "Pushed · PR not opened: " + why,
      tip: "Committed and pushed. The PR wasn't opened: " + reason + "\nOpen the PR again from its card in Needs you (Try again).",
    };
  if (pushed && run.depth === "merge")
    return {
      ok: false,
      line: prWords(url) + " opened · not merged: " + why,
      tip: "Committed, pushed and opened " + prWords(url) + ". It wasn't merged: " + reason,
    };
  const committed = String(run.step || "") === "commit" || inst.stage === "committed";
  return {
    ok: false,
    line: (committed ? "Committed · not pushed: " : "Not shipped: ") + why,
    tip: (committed ? "Committed. It wasn't pushed: " : "Nothing was shipped: ") + reason + "\nShip it again from its menu.",
  };
}
