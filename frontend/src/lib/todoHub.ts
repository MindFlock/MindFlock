/** The rules behind the doors into what waits on you — Decisions, where
 * To-do folded in (docs/web-ui.md "Decisions: what waits on you, in one
 * place") — split out so vitest covers them in node.
 *
 *  - Blocking an agent = the Needs-you rows (lib/needsYou `useNeedsYou`):
 *    asking, approval, wait_for_me, halted, plan — the kinds the one rule
 *    counts (`COUNTED_KINDS`). Offline, `checks`, `behaviors` and `ready`
 *    stay on the sessions (their chips, the Sky).
 *  - The top bar's ONE count (`todoTally` → `placePill`): what needs you now
 *    = exactly lib/needsYou's count, in the attention tone — the same number
 *    the rail, the Sky, Decisions and the phone show. With nothing needing
 *    you, the work to check is a quiet outlined count labelled for what it is
 *    ("3 to check"), never "need you"; your own to-dos are never on the bar
 *    (they wait for you; nothing is stopped). The breakdown ("6 need you · 3
 *    to check · 2 open to-dos, 2 marked for you") is the tooltip's. The to-do
 *    numbers come from `GET /api/todo/badge` (`needs_you`, `ready`, `open`,
 *    read defensively: an older server answers only `{count, title}`).
 *  - The doors: `openWaiting` (Decisions at the focused session's item — the
 *    top bar, the bell, a rail chip) and `openTodo` (your list — Alt+T, the
 *    palette, voice, the due reminder, the sidebar's To-do bar).
 *  - Pin as pane: the person can keep your list as the To-do grid pane
 *    instead; `openTodo` honours it. */

import { useSyncExternalStore } from "react";
import { useUi } from "../state/store";
import { extensionEnabled } from "../extensions/host";
import { COUNTED_KINDS, type NeedsYouKind, type NeedsYouRow } from "./needsYou";
import { openTodoList } from "./todoExt";

/** The Needs-you kinds that block an agent — the board's first group and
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
  waiting?: unknown;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : typeof v === "number" ? 0 : null;
}

/** What To-do holds, counted: `needYou` = agents blocked on you — exactly
 * lib/needsYou's count (`blocked`, the same number); `mine` = your open
 * to-dos marked for you (kind needs_you / manual_test); `toCheck` = work
 * ready to check; `open` = your open to-dos (`mine` among them), the ones
 * MindFlock handles for you left out; `handled` = those (the badge's
 * `waiting`: to-dos waiting on an event that an agent then checks — Your
 * list's "Handled for you"). An answer without `needs_you` (an older
 * server) has no to-dos marked for you and its `count` as `open`; one
 * without `ready` has no check cards, one without `waiting` none handled.
 * Anything malformed is 0. */
export interface TodoTally {
  needYou: number;
  blocked: number;
  mine: number;
  toCheck: number;
  open: number;
  handled: number;
}

export function todoTally(blocked: number, resp: unknown): TodoTally {
  const r = (resp && typeof resp === "object" ? resp : {}) as TodoBadgeResp;
  const b = Math.max(0, Math.floor(Number(blocked) || 0));
  const mine = num(r.needs_you) ?? 0;
  const all = num(r.open) ?? num(r.count) ?? 0;
  const handled = Math.min(all, num(r.waiting) ?? 0);
  return { needYou: b, blocked: b, mine, toCheck: num(r.ready) ?? 0, open: all - handled, handled };
}

/** "1 needs you" / "6 need you": the words of THE count (lib/needsYou). */
export function needYouWords(n: number): string {
  return n + (n === 1 ? " needs you" : " need you");
}

/** The breakdown in one line, zeros left out: "6 need you · 3 to check ·
 * 2 open to-dos, 2 marked for you · 4 handled for you" ("" when To-do is
 * empty). The tooltip's and the dialog head's. Only the first part says
 * "need you", and it is lib/needsYou's count; what MindFlock handles for you
 * is said apart, never in the open to-dos. */
export function todoTallyLine(t: TodoTally): string {
  const parts: string[] = [];
  if (t.needYou > 0) parts.push(needYouWords(t.needYou));
  if (t.toCheck > 0) parts.push(t.toCheck + " to check");
  if (t.open > 0)
    parts.push(
      t.open + (t.open === 1 ? " open to-do" : " open to-dos") + (t.mine > 0 ? ", " + t.mine + " marked for you" : "")
    );
  else if (t.mine > 0) parts.push(t.mine + (t.mine === 1 ? " to-do marked for you" : " to-dos marked for you"));
  if (t.handled > 0) parts.push(t.handled + " handled for you");
  return parts.join(" · ");
}

/** The top bar's door to Decisions: the word for what it holds (the unity
 * A/B: "Needs you" beat "Decisions" and "To-do" for "what is waiting on me",
 * 20–0 each) — the same word as its first tab and every need-you count. */
export const NEEDS_YOU_DOOR = "Needs you";

/** Your own list's ONE name: Decisions' tab (the top bar's door to it is
 * Needs you, whose tooltip names it; no button of its own since 2026-12-15). */
export const YOUR_LIST = "Your list";

/** The bell's one line pointing there: "3 need you → Decisions" — n is
 * lib/needsYou's count. */
export function waitingLine(n: number): string {
  return needYouWords(n) + " → Needs you";
}

/** The top bar's Decisions item: ONE count — what needs you now (attention,
 * lib/waiting's count, the same number everywhere); with none, the work to
 * check as a quiet count labelled for what it is ("3 to check"); else none.
 * Your own to-dos are not in it: they wait for you, nothing is stopped. */
export function placePill(t: TodoTally): { n: number; tone: "need" | "check"; label: string } | null {
  if (t.needYou > 0) return { n: t.needYou, tone: "need", label: needYouWords(t.needYou) };
  if (t.toCheck > 0) return { n: t.toCheck, tone: "check", label: t.toCheck + " to check" };
  return null;
}

/** The stack's ONE count, from the very cards it holds (lib/decisions
 * `stackTally`): what needs you, else the work to check — placePill's rule,
 * so it is the same number the lower bar shows from lib/needsYou. */
export function stackPill(t: { needs: number; check: number }): { n: number; tone: "need" | "check"; label: string } | null {
  if (t.needs > 0) return { n: t.needs, tone: "need", label: needYouWords(t.needs) };
  if (t.check > 0) return { n: t.check, tone: "check", label: t.check + " to check" };
  return null;
}

type Pill = ReturnType<typeof stackPill>;
/** While the stack is open it says its count here, and the lower bar's
 * Needs you tab shows it: a card decided in the stack leaves the tab and the
 * stack's head at once, before the server has caught up (T-034). undefined:
 * the stack is not open; null: it is open and holds nothing. */
let stackLive: Pill | undefined = undefined;
const stackListeners = new Set<() => void>();

/** The stack's count (`stackPill`), or undefined as it closes. */
export function setStackPill(p: Pill | undefined): void {
  const same = p === stackLive || (!!p && !!stackLive && p.n === stackLive.n && p.tone === stackLive.tone);
  if (same) return;
  stackLive = p;
  for (const l of [...stackListeners]) l();
}

export function stackPillNow(): Pill | undefined {
  return stackLive;
}

function subscribeStackPill(fn: () => void): () => void {
  stackListeners.add(fn);
  return () => stackListeners.delete(fn);
}

/** The stack's count while it is open, undefined while it is not. */
export function useStackPill(): Pill | undefined {
  return useSyncExternalStore(subscribeStackPill, stackPillNow, stackPillNow);
}

/** The page of Needs you in front: the stack, Your list (its Couldn't do
 * and Left over tabs among it) or Your answers. The view says it; the lower
 * bar's middle marks its link (T-034). */
export type NeedsYouPage = "stack" | "yours" | "answers" | "notdone";
let pageNow: NeedsYouPage = "stack";
const pageListeners = new Set<() => void>();

export function setNeedsYouPage(p: NeedsYouPage): void {
  if (p === pageNow) return;
  pageNow = p;
  for (const l of [...pageListeners]) l();
}

function needsYouPageNow(): NeedsYouPage {
  return pageNow;
}

export function useNeedsYouPage(): NeedsYouPage {
  return useSyncExternalStore(
    (fn) => {
      pageListeners.add(fn);
      return () => pageListeners.delete(fn);
    },
    needsYouPageNow,
    needsYouPageNow
  );
}

/** The Decisions item's tooltip: what it is in plain verbs, then what the
 * number counts, then the breakdown. */
export function placeTitle(t: TodoTally, keys = ""): string {
  const pill = placePill(t);
  const lines = [
    NEEDS_YOU_DOOR + " — what is waiting on you, and your own list: agents stopped until you answer or approve, finished work to check, and your own to-dos and notes (in Decisions)." + keys,
  ];
  if (pill?.tone === "need") lines.push("The number: " + pill.label + " — sessions and routes stopped until you act.");
  else if (pill) lines.push("The number: " + pill.label + ".");
  const line = todoTallyLine(t);
  if (line) lines.push(line);
  return lines.join("\n");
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

/** Where a door into your list lands: the grid pane when it is pinned and
 * the extension is on, else Decisions' Your list ("dialog": its old name). */
export function todoDoor(pinned: boolean, extOn: boolean): "pane" | "dialog" {
  return pinned && extOn ? "pane" : "dialog";
}

/** Open your list the way the person chose (the pinned pane, else
 * Decisions' Your list): Alt+T, the palette, voice, the due reminder and the
 * sidebar To-do bar call this. */
export function openTodo(): void {
  if (todoDoor(todoPinned(), extensionEnabled("todo")) === "pane") openTodoList();
  else useUi.getState().openDialogFor("todo", "todo:list");
}

/** Open what waits on you — Needs you — at `target`'s card (the bell's
 * line, a rail chip, a notification); with none (the lower bar's tab) on
 * the card you were on when you left, while it still waits, else at the
 * oldest card of the first group (SPEC §6.6; judge 10 daily, finding 10). */
export function openWaiting(target?: string | null): void {
  useUi.getState().openDecisions(target ? { target } : { target: "", resume: true });
}

/** Pin as pane: remember it, open the grid pane. */
export function pinTodoAsPane(): void {
  setTodoPinned(true);
  openTodoList();
}

/** The pane's way back: forget the pin and open your list in Decisions. */
export function openTodoAsDialog(): void {
  setTodoPinned(false);
  useUi.getState().openDialogFor("todo", "todo:list");
}
