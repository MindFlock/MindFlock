/** To-do, the place for what waits on you (docs/vision/todo.md): the pure
 * rules behind the top bar's To-do item, its one count and the doors that
 * open it — split out so vitest covers them in node.
 *
 *  - Blocking an agent = the Needs-you rows (lib/needsYou) of the kinds an
 *    agent or a route is stopped on: asking, approval, wait_for_me, halted,
 *    plan. `broken`, `checks`, `behaviors` and `ready` stay on the sessions
 *    (their chips, the Sky) and are not To-do items.
 *  - The top bar's ONE count (`todoTally` → `todoPill`): what needs you now
 *    = Blocking rows + your own to-dos that need you, in red. With nothing
 *    needing you, the work to check is a quiet outlined count instead;
 *    nothing at all, no count. Never two pills: the breakdown ("3 need you ·
 *    5 to check · 12 open") is the tooltip's and the dialog head's. The to-do
 *    numbers come from `GET /api/todo/badge` (`needs_you`, `ready`, `open`,
 *    read defensively: an older server answers only `{count, title}`).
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

/** What To-do holds, counted: `needYou` = agents blocked on you
 * (`blocked`) + your own to-dos that need you (`mine`); `toCheck` = work
 * ready to check; `open` = your open to-dos. An answer without `needs_you`
 * (an older server) has no to-dos that need you and its `count` as `open`;
 * one without `ready` has no check cards. Anything malformed is 0. */
export interface TodoTally {
  needYou: number;
  blocked: number;
  mine: number;
  toCheck: number;
  open: number;
}

export function todoTally(blocked: number, resp: unknown): TodoTally {
  const r = (resp && typeof resp === "object" ? resp : {}) as TodoBadgeResp;
  const b = Math.max(0, Math.floor(Number(blocked) || 0));
  const mine = num(r.needs_you) ?? 0;
  return { needYou: b + mine, blocked: b, mine, toCheck: num(r.ready) ?? 0, open: num(r.open) ?? num(r.count) ?? 0 };
}

/** The top bar item's one count: what needs you now, in red; else the
 * work to check, quiet; else nothing. */
export function todoPill(t: TodoTally): { n: number; tone: "need" | "check" } | null {
  if (t.needYou > 0) return { n: t.needYou, tone: "need" };
  if (t.toCheck > 0) return { n: t.toCheck, tone: "check" };
  return null;
}

/** The breakdown in one line, zeros left out: "3 need you · 5 to check ·
 * 12 open" ("" when To-do is empty). The tooltip's and the dialog head's. */
export function todoTallyLine(t: TodoTally): string {
  const parts: string[] = [];
  if (t.needYou > 0) parts.push(t.needYou + (t.needYou === 1 ? " needs you" : " need you"));
  if (t.toCheck > 0) parts.push(t.toCheck + " to check");
  if (t.open > 0) parts.push(t.open + " open");
  return parts.join(" · ");
}

/** The top bar item's tooltip: what it is, the breakdown, then who is
 * blocked when an agent is. */
export function todoTitle(t: TodoTally, keys = ""): string {
  const lines = ["To-do — what waits on you: agents blocked on you, work to check, your own list" + keys];
  const line = todoTallyLine(t);
  if (line) lines.push(line);
  if (t.blocked > 0) lines.push(t.blocked + (t.blocked === 1 ? " agent is blocked on you" : " agents are blocked on you"));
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
