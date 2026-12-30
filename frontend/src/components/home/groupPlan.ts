/** + New's several lines as one group (pure): one PR for all of them or
 * each its own, how many run at once, and the ticket IDs among the lines
 * the server could not find. The row that offers these is quiet until the
 * field holds several new lines (PlanGroup in PlanCards.tsx); with one line,
 * or "One session with all N lines", nothing here shows. */

import { CONCURRENCY_MAX, CONCURRENCY_MIN, clampConcurrency, localItems, type Grouping, type PreviewResponse } from "../../lib/runStart";
import type { PlanItem } from "./newPlan";

export interface GroupChoice {
  grouping: Grouping;
  /** How many run at once; 0 = all of them (the plain start). */
  concurrency: number;
}

/** Each its own PR, all at once: the plain start, as before the row. */
export const GROUP_DEFAULT: GroupChoice = { grouping: "each", concurrency: 0 };

/** Whether the group row shows: two or more cards, every one starting new
 * on this computer in the same project (a group is one team run there),
 * and not folded into one session ("One session with all N lines"). */
export function groupShows(items: readonly Pick<PlanItem, "action" | "repo" | "computer">[] | null, oneSession: boolean): boolean {
  if (oneSession || !items || items.length < 2) return false;
  const repo = items[0].repo?.path || "";
  return items.every((i) => i.action === "new" && i.computer.this_computer && (i.repo?.path || "") === repo);
}

/** What /api/home/start's `run` carries, or undefined for a plain start. */
export function runFor(choice: GroupChoice, n: number, refs: readonly string[], grouped: boolean): GroupChoice | undefined {
  if (!grouped && !refs.length) return undefined;
  const g = grouped ? choice : GROUP_DEFAULT;
  if (!startsAsRun(g, n, refs)) return undefined;
  const c = groupFor(g, n).concurrency;
  // 0 = all at once: the server gives every line a slot.
  return { grouping: g.grouping, concurrency: c >= n ? 0 : c };
}

/** The ticket IDs among the field's lines (a line of IDs only: "SC-1",
 * "SC-1, SC-2"), in order, each once. */
export function ticketRefs(text: string): string[] {
  return localItems(text).flatMap((i) => (i.kind === "ticket" ? [i.ref] : []));
}

/** The refs the server's reading could not find. */
export function missingRefs(preview: Pick<PreviewResponse, "items"> | null): string[] {
  if (!preview) return [];
  return preview.items.filter((i) => i.error).map((i) => i.ref || i.id || i.text || "?");
}

/** "SC-9 couldn't be found — remove it or fix the ID first." (New's words.) */
export function missingWords(refs: readonly string[]): string {
  if (!refs.length) return "";
  return `${refs.join(", ")} couldn't be found — remove ${refs.length === 1 ? "it" : "them"} or fix the ID first.`;
}

/** The "at a time" limits for `n` lines: 1 up to n − 1 (at most the
 * server's cap); "all at once" (0) is the other choice. */
export function concurrencyChoices(n: number): number[] {
  const top = Math.min(CONCURRENCY_MAX, Math.floor(n) - 1);
  return top < CONCURRENCY_MIN ? [] : Array.from({ length: top - CONCURRENCY_MIN + 1 }, (_, i) => i + CONCURRENCY_MIN);
}

/** The choice as it applies to `n` lines: a limit of n or more is all at
 * once (`concurrency` n). */
export function groupFor(choice: GroupChoice, n: number): GroupChoice {
  const all = Math.max(1, n);
  const c = choice.concurrency > 0 ? Math.min(clampConcurrency(choice.concurrency), all) : all;
  return { grouping: choice.grouping, concurrency: c };
}

/** Whether these lines start as one run (POST /api/runs) rather than plain
 * sessions: one PR for all, fewer at once than there are lines, or ticket
 * IDs (the run reads each ticket into its task). */
export function startsAsRun(choice: GroupChoice, n: number, refs: readonly string[]): boolean {
  const g = groupFor(choice, n);
  return g.grouping === "together" || g.concurrency < n || refs.length > 0;
}

/** The row's sentence: "One PR for all 3 · 2 at a time". */
export function groupLine(choice: GroupChoice, n: number): string {
  const g = groupFor(choice, n);
  const pr = g.grouping === "together" ? "One PR for all " + n : "Each its own PR";
  return pr + " · " + (g.concurrency >= n ? "all at once" : g.concurrency + " at a time");
}
