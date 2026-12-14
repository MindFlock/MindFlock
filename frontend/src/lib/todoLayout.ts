/** How To-do's list is laid out, and in what order — pure, so vitest covers
 * it in node (components/todo/TodoDialog; the A/B behind it:
 * ~/MindFlock/ux-lab/orla-ab/TODO-REPORT.md).
 *
 *   list   (default) the list on the left, most urgent first, each row its
 *          name, chip, one line of what it asks and ONE action (the rest
 *          behind its ⋯); the picked item whole on the right
 *   focus  "One thing at a time": the most urgent item whole on top, the
 *          groups folded under it with their counts
 *
 * Non-programmers preferred focus, programmers and switchers the list, so the
 * list is the default and focus is a choice in To-do's ⋯, remembered in this
 * browser (`mf_todo_layout`). */

import { FLIGHT_PAUSED, type NeedsYouRow } from "./needsYou";

export type TodoLayout = "list" | "focus";
export const TODO_LAYOUT_KEY = "mf_todo_layout";

export function todoLayout(kv: Pick<Storage, "getItem"> | null = safeStorage()): TodoLayout {
  try {
    return kv?.getItem(TODO_LAYOUT_KEY) === "focus" ? "focus" : "list";
  } catch {
    return "list";
  }
}

export function setTodoLayout(v: TodoLayout, kv: Pick<Storage, "setItem" | "removeItem"> | null = safeStorage()): void {
  try {
    if (v === "focus") kv?.setItem(TODO_LAYOUT_KEY, "focus");
    else kv?.removeItem(TODO_LAYOUT_KEY);
  } catch {
    /* storage unavailable: the choice lasts this page */
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** How soon a blocking row wants you, lowest first: an agent asking (one
 * press frees it) → a step that is yours (a route's Wait for me, a plan's
 * Go, a team run's approval) → a halted route (it needs a decision) → a
 * route paused at its own halt point (it stopped on purpose). */
export function urgencyRank(r: Pick<NeedsYouRow, "kind" | "waiting">): number {
  if (r.kind === "asking") return 0;
  if (r.kind === "halted") return 2;
  if (r.kind === "wait_for_me" && r.waiting?.kind === FLIGHT_PAUSED) return 3;
  return 1;
}

/** The rows by urgency; ties keep their list order. */
export function byUrgency<T extends Pick<NeedsYouRow, "kind" | "waiting">>(rows: readonly T[]): T[] {
  return rows
    .map((r, i) => [r, i] as const)
    .sort((a, b) => urgencyRank(a[0]) - urgencyRank(b[0]) || a[1] - b[1])
    .map(([r]) => r);
}

/** The line over the picked Blocking item: "Start here · 1 of 6 that need
 * you" on the first (the most urgent), "3 of 6 that need you" on another;
 * one item alone is just "Start here". */
export function focusLead(at: number, total: number): { label: string; of: string } {
  const of = total > 1 && at >= 0 ? at + 1 + " of " + total + " that need you" : "";
  return { label: at <= 0 ? "Start here" : "Needs you", of };
}
