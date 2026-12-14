/** To-do, the place for what waits on you (docs/vision/todo.md): the pure
 * rules behind the top bar's To-do item, its one count and the doors that
 * open it — split out so vitest covers them in node.
 *
 *  - Blocking an agent = the Needs-you rows (lib/needsYou `useNeedsYou`):
 *    asking, approval, wait_for_me, halted, plan — the kinds the one rule
 *    counts (`COUNTED_KINDS`). Offline, `checks`, `behaviors` and `ready`
 *    stay on the sessions (their chips, the Sky) and are not To-do items.
 *  - The top bar's ONE count (`todoTally` → `todoPill`): what needs you now
 *    = exactly lib/needsYou's count, in the attention tone — the same number
 *    the rail, the Sky and the phone show. Your own to-dos are not in it
 *    (they are not an agent stopped on you): with nothing needing you, the
 *    to-dos marked for you plus the work to check are a quiet outlined
 *    count instead, labelled for what it is ("5 in To-do"), never "need
 *    you"; nothing at all, no count. Never two pills: the breakdown ("6 need
 *    you · 3 to check · 2 open to-dos, 2 marked for you") is the tooltip's
 *    and the dialog head's. The to-do numbers come from `GET /api/todo/badge`
 *    (`needs_you`, `ready`, `open`, read defensively: an older server
 *    answers only `{count, title}`).
 *  - Pin as pane: the person can keep the old To-do grid pane instead of the
 *    dialog; every door (the top bar, Alt+T, voice, the due reminder, the
 *    sidebar's To-do bar) honours it. */

import { useUi } from "../state/store";
import { extensionEnabled } from "../extensions/host";
import { COUNTED_KINDS, type NeedsYouKind, type NeedsYouRow } from "./needsYou";
import { openTodoList } from "./todoExt";

/** The Needs-you kinds that block an agent — the dialog's first group and
 * the count. lib/needsYou's counted kinds, by definition the same. */
export const BLOCKING_KINDS: readonly NeedsYouKind[] = COUNTED_KINDS;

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

/** What To-do holds, counted: `needYou` = agents blocked on you — exactly
 * lib/needsYou's count (`blocked`, the same number); `mine` = your open
 * to-dos marked for you (kind needs_you / manual_test); `toCheck` = work
 * ready to check; `open` = your open to-dos (`mine` among them). An answer
 * without `needs_you` (an older server) has no to-dos marked for you and its
 * `count` as `open`; one without `ready` has no check cards. Anything
 * malformed is 0. */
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
  return { needYou: b, blocked: b, mine, toCheck: num(r.ready) ?? 0, open: num(r.open) ?? num(r.count) ?? 0 };
}

/** The top bar item's one count, with what it counts in words (its
 * aria-label): what needs you now ("6 need you", attention tone — the
 * selector's number); else your to-dos marked for you plus the work to check
 * ("5 in To-do: 2 to-dos marked for you, 3 to check", quiet); else nothing. */
export function todoPill(t: TodoTally): { n: number; tone: "need" | "check"; label: string } | null {
  if (t.needYou > 0) return { n: t.needYou, tone: "need", label: needYouWords(t.needYou) };
  const n = t.mine + t.toCheck;
  if (n <= 0) return null;
  const what: string[] = [];
  if (t.mine > 0) what.push(t.mine + (t.mine === 1 ? " to-do marked for you" : " to-dos marked for you"));
  if (t.toCheck > 0) what.push(t.toCheck + " to check");
  return { n, tone: "check", label: n + " in To-do: " + what.join(", ") };
}

/** "1 needs you" / "6 need you": the words of THE count (lib/needsYou). */
export function needYouWords(n: number): string {
  return n + (n === 1 ? " needs you" : " need you");
}

/** The breakdown in one line, zeros left out: "6 need you · 3 to check ·
 * 2 open to-dos, 2 marked for you" ("" when To-do is empty). The tooltip's
 * and the dialog head's. Only the first part says "need you", and it is
 * lib/needsYou's count. */
export function todoTallyLine(t: TodoTally): string {
  const parts: string[] = [];
  if (t.needYou > 0) parts.push(needYouWords(t.needYou));
  if (t.toCheck > 0) parts.push(t.toCheck + " to check");
  if (t.open > 0)
    parts.push(
      t.open + (t.open === 1 ? " open to-do" : " open to-dos") + (t.mine > 0 ? ", " + t.mine + " marked for you" : "")
    );
  else if (t.mine > 0) parts.push(t.mine + (t.mine === 1 ? " to-do marked for you" : " to-dos marked for you"));
  return parts.join(" · ");
}

/** The top bar item's tooltip, in two layers (the usability study, E10 —
 * its B beat the old line 19-1): what it is and what the number means in
 * plain verbs first ("3 need you: agents stopped until you answer or
 * approve"), then the precise definition of what is counted, which the
 * power users asked to keep, then the breakdown. */
export function todoTitle(t: TodoTally, keys = ""): string {
  const pill = todoPill(t);
  const lines: string[] = [];
  if (pill?.tone === "need") {
    lines.push(
      "To-do — what's waiting on you. " +
        pill.label +
        ": agents stopped until you answer or approve. Also here: finished work to check, and your own list." +
        keys
    );
    lines.push("Counted: sessions and routes stopped until you act.");
  } else {
    lines.push(
      "To-do — what's waiting on you: agents stopped until you answer or approve, finished work to check, and your own list." + keys
    );
    if (pill) lines.push("The number: " + pill.label);
  }
  const line = todoTallyLine(t);
  if (line) lines.push(line);
  return lines.join("\n");
}

/** The bell's one line pointing here: "3 need you → To-do" — n is
 * lib/needsYou's count. */
export function waitingLine(n: number): string {
  return needYouWords(n) + " → To-do";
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
