/** To-do, the place for what waits on you (docs/vision/todo.md): the pure
 * rules behind the top bar's To-do item, its two counts and the doors that
 * open it — split out so vitest covers them in node.
 *
 *  - Blocking an agent = the Needs-you rows (lib/needsYou) of the kinds an
 *    agent or a route is stopped on: asking, approval, wait_for_me, halted,
 *    plan. `broken`, `checks`, `behaviors` and `ready` stay on the sessions
 *    (their chips, the Sky) and are not To-do items.
 *  - The top bar's red count = Blocking rows; its purple count = ready-to-
 *    check cards + the person's own to-dos that need them, from
 *    `GET /api/todo/badge` (`ready` + `needs_you`, read defensively: an
 *    older server answers only `{count, title}`).
 *  - Pin as pane: the person can keep the old To-do grid pane instead of the
 *    dialog; every door (the top bar, Alt+T, voice, the due reminder, the
 *    sidebar's To-do bar) honours it. */

import { useUi } from "../state/store";
import { extensionEnabled } from "../extensions/host";
import type { NeedsYouKind, NeedsYouRow } from "./needsYou";
import { openTodoList } from "./todoExt";

/** The Needs-you kinds that block an agent — the dialog's first group and
 * the red count. In the Needs-you list's own order. */
export const BLOCKING_KINDS: readonly NeedsYouKind[] = ["asking", "approval", "wait_for_me", "halted", "plan"];

/** The Blocking group: the Needs-you rows an agent is stopped on, list order. */
export function blockingRows<T extends Pick<NeedsYouRow, "kind">>(rows: readonly T[]): T[] {
  return rows.filter((r) => BLOCKING_KINDS.includes(r.kind));
}

/** `GET /api/todo/badge`'s answer, every field optional (an older server
 * sends only `count` and `title`). */
export interface TodoBadgeResp {
  count?: unknown;
  title?: unknown;
  needs_you?: unknown;
  open?: unknown;
  ready?: unknown;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : typeof v === "number" ? 0 : null;
}

/** The purple count: work ready to check + the person's to-dos that need
 * them. An answer without `needs_you` (an older server) falls back to its
 * `count` (every open to-do, which is what the sidebar bar showed); one
 * without `ready` has no check cards. Anything malformed is 0. */
export function purpleCount(resp: unknown): number {
  if (!resp || typeof resp !== "object") return 0;
  const r = resp as TodoBadgeResp;
  const needs = num(r.needs_you) ?? num(r.count) ?? 0;
  const ready = num(r.ready) ?? 0;
  return needs + ready;
}

/** The top bar item's tooltip: what it is, then each count said. */
export function todoTitle(red: number, purple: number, keys = ""): string {
  const lines = ["To-do — what waits on you: agents blocked on you, work to check, your own list" + keys];
  if (red > 0) lines.push(red + (red === 1 ? " agent is blocked on you" : " agents are blocked on you"));
  if (purple > 0) lines.push(purple + " to check or do");
  return lines.join("\n");
}

/** The bell's one line pointing here: "3 waiting on you → To-do". */
export function waitingLine(n: number): string {
  return n + " waiting on you → To-do";
}

// --- Pin as pane --------------------------------------------------------- //

/** The To-do extension's grid pane (its `list` surface): the pinned door,
 * whose head carries "Open as dialog". */
export const TODO_PANE_KEY = "todo:list";

/** This browser remembers whether To-do opens as the grid pane. */
export const TODO_PINNED_KEY = "mf_todo_pinned";

export function todoPinned(kv: Pick<Storage, "getItem"> | null = safeStorage()): boolean {
  try {
    return kv?.getItem(TODO_PINNED_KEY) === "1";
  } catch {
    return false;
  }
}

export function setTodoPinned(on: boolean, kv: Pick<Storage, "setItem" | "removeItem"> | null = safeStorage()): void {
  try {
    if (on) kv?.setItem(TODO_PINNED_KEY, "1");
    else kv?.removeItem(TODO_PINNED_KEY);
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

/** Where a door into To-do lands: the grid pane when it is pinned and the
 * extension is on, else the dialog (Blocking and Ready to check work with
 * the extension off). */
export function todoDoor(pinned: boolean, extOn: boolean): "pane" | "dialog" {
  return pinned && extOn ? "pane" : "dialog";
}

/** Open To-do the way the person chose: every door calls this. */
export function openTodo(): void {
  if (todoDoor(todoPinned(), extensionEnabled("todo")) === "pane") openTodoList();
  else useUi.getState().openDialogFor("todo");
}

/** Pin as pane: remember it, close the dialog, open the grid pane. */
export function pinTodoAsPane(): void {
  setTodoPinned(true);
  if (useUi.getState().openDialog === "todo") useUi.getState().closeDialog();
  openTodoList();
}

/** The pane's way back: forget the pin and open the dialog. */
export function openTodoAsDialog(): void {
  setTodoPinned(false);
  useUi.getState().openDialogFor("todo");
}
