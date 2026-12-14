/** The rail's "Needs you first" order — an OPTION beside Manual (the default).
 *
 * With a fleet of sessions the rail can put the ones that need the person at
 * the top by itself. Every row falls in one of five classes, read from the
 * same derived state every other surface reads (lib/sessionState
 * `deriveSessionState` and the one Needs-you list, lib/needsYou):
 *
 *   0  Needs you     — on the Needs-you list (a question, an approval, a
 *                      route waiting on you, pre-commit / setup failed, a
 *                      crashed agent, checks failing, a verify for you)
 *   1  Done, checking — the agent finished and something is checking or has
 *                      just checked it: its verify running or just passed,
 *                      the verification check running, or pushed and ready
 *                      for a PR (the bell's weakest row: finished work, not
 *                      a blocker, so it does not crowd the questions)
 *   2  Working       — working, starting, or waiting out a usage limit
 *   3  Idle          — and every window row (logs, Assistant, panes)
 *   4  Resting       — offline but out of the bell (held after a crash —
 *                      the rail's offline notice offers Start all —, coming
 *                      back by itself, folder missing), sleeping, paused
 *
 * Inside a class the person's manual order decides, so the sort is stable and
 * predictable: dragging still sets the manual order, which is the order
 * within each class. A family (an orchestrator and its workers) moves as one
 * block ranked by its most urgent member, keeping its own internal order, so
 * nesting never breaks; ship-lane run groups follow their members (a group's
 * header sits at its first, i.e. most urgent, member).
 *
 * The calm rules (`railSortStep`): the order on screen is a pure function of
 * the manual order and the class each row was LAST SORTED WITH (`applied`).
 * Live classes catch up to `applied` only:
 *  - once per settle window (`SETTLE_MS`): the first change opens a window,
 *    everything that changes inside it lands in one move when it closes, and a
 *    change that flips back inside the window never moves anything;
 *  - never while the rail is frozen — the pointer over the list, a row being
 *    dragged, or keyboard focus in the list; a closed window waits and lands
 *    the moment the freeze lifts;
 *  - a row that just ENTERED "needs you" moves up at the next settle; one that
 *    just LEFT it keeps its place for `LEAVE_GRACE_MS`, so answering a question
 *    does not make the row jump away under the cursor;
 *  - a NEW row is placed at once (it has to appear somewhere) and ranks no
 *    lower than Working for `NEW_GRACE_MS`, so a session you just made does
 *    not sink below the fold the moment its agent goes idle.
 * Manual order changes (a drag) and a mode switch apply at once: they are the
 * person's own act. */

import type { Instance } from "../api/types";
import { deriveSessionState, SLEEPING_LABEL, VERIFIED_LABEL, VERIFYING_LABEL } from "./sessionState";
import type { NeedsYouKind } from "./needsYou";

export type RailSortMode = "manual" | "needs_you";
export const RAIL_SORT_MODES: readonly RailSortMode[] = ["manual", "needs_you"];
export const RAIL_SORT_LABEL: Record<RailSortMode, string> = {
  manual: "Manual",
  needs_you: "Needs you first",
};

/** A stored value as a mode; anything unknown is Manual (the default). */
export function normRailSort(v: unknown): RailSortMode {
  return v === "needs_you" ? "needs_you" : "manual";
}

export type RailClass = 0 | 1 | 2 | 3 | 4;
export const CLASS_NEEDS_YOU: RailClass = 0;
export const CLASS_DONE: RailClass = 1;
export const CLASS_WORKING: RailClass = 2;
export const CLASS_IDLE: RailClass = 3;
export const CLASS_RESTING: RailClass = 4;

/** One re-sort per this window. Long enough to fold one turn's end into a
 * single move — the event bus delivers activity → idle, the question, the
 * diff stat and the stage as separate updates within a second or two, and
 * an agent between tool calls flips working ↔ idle about as fast — and short
 * enough that a question is at the top before the person has looked away. */
export const SETTLE_MS = 3_000;
/** How long a row that left "needs you" keeps its place. Long enough that the
 * person who just answered has moved on (to the pane, the next row) before
 * the row slides down; short enough that the top stays honest. */
export const LEAVE_GRACE_MS = 30_000;
/** How long a new row ranks no lower than Working. */
export const NEW_GRACE_MS = 120_000;

/** A session's class. `needsKind`: its kind on the Needs-you list (its most
 * pressing row), or null/undefined when it is not on it. */
export function railClassOf(inst: Partial<Instance>, needsKind?: NeedsYouKind | null): RailClass {
  if (needsKind && needsKind !== "ready") return CLASS_NEEDS_YOU;
  if (needsKind === "ready") return CLASS_DONE;
  const ss = deriveSessionState(inst);
  // On the bell but not (yet) on the list the bell is built from — e.g. a
  // remote row the list skips: still a request.
  if (ss.inBell) return CLASS_NEEDS_YOU;
  // Ready to check sorts with the finished work, never into the "+N quiet" fold.
  if (ss.readyToCheck || ss.label === VERIFYING_LABEL || ss.label === VERIFIED_LABEL) return CLASS_DONE;
  if (ss.state === "offline" || ss.label === SLEEPING_LABEL || inst.status === "paused") return CLASS_RESTING;
  if (ss.state === "working" || ss.state === "starting" || ss.state === "limit") return CLASS_WORKING;
  if (inst.check?.state === "running") return CLASS_DONE;
  return CLASS_IDLE;
}

/** `keys` (the manual rail order, families already together) re-sequenced by
 * class: each family is one block ranked by its most urgent member, blocks
 * stable-sorted, members in their given order. A key with no class (a window
 * the caller did not rank) counts as Idle. Returns `keys` itself when nothing
 * moves. */
export function sortRailBlocks(
  keys: readonly string[],
  parentOf: (key: string) => string | undefined,
  classOf: (key: string) => RailClass | undefined
): readonly string[] {
  const present = new Set(keys);
  const rootOf = (k: string) => {
    let r = k;
    for (let hops = 0; hops <= keys.length; hops++) {
      const p = parentOf(r) || "";
      if (!p || p === r || !present.has(p)) return r;
      r = p;
      if (r === k) return k; // a parent cycle: its own block
    }
    return k;
  };
  const blocks = new Map<string, string[]>();
  for (const k of keys) {
    const r = rootOf(k);
    if (!blocks.has(r)) blocks.set(r, []);
    blocks.get(r)!.push(k);
  }
  const rank = (members: string[]) => Math.min(...members.map((k) => classOf(k) ?? CLASS_IDLE));
  const out = [...blocks.values()]
    .map((members, i) => ({ members, i, c: rank(members) }))
    .sort((a, b) => a.c - b.c || a.i - b.i)
    .flatMap((b) => b.members);
  return out.every((k, i) => k === keys[i]) ? keys : out;
}

export interface RailSortState {
  mode: RailSortMode;
  /** The class each row was last sorted with: the order on screen. */
  applied: ReadonlyMap<string, RailClass>;
  /** When a row first appeared after the sort started (new-row grace). */
  firstSeen: ReadonlyMap<string, number>;
  /** When a row sorted as "needs you" stopped needing you (leave grace). */
  leftAt: ReadonlyMap<string, number>;
  /** When the open settle window closes; null with nothing pending. */
  due: number | null;
}

export interface RailSortInput {
  mode: RailSortMode;
  /** The manual rail order, families together (Sidebar's railKeys). */
  keys: readonly string[];
  parentOf: (key: string) => string | undefined;
  /** Each row's live class. */
  classOf: (key: string) => RailClass;
  /** The pointer is over the list, a row is dragged or keyboard-focused. */
  frozen: boolean;
  now: number;
}

export interface RailSortStep {
  state: RailSortState;
  /** The rail order to show. */
  keys: readonly string[];
  /** When to run the step again (a window closing, a grace ending); null:
   * nothing is waiting on time. */
  wakeAt: number | null;
}

/** One step of the calm sort (see the file comment): the order to show now
 * and the state to keep. Pure: `now` comes in, nothing is read from a clock. */
export function railSortStep(prev: RailSortState | null, input: RailSortInput): RailSortStep {
  const { mode, keys, parentOf, classOf, frozen, now } = input;
  if (mode === "manual") {
    return {
      state: { mode, applied: new Map(), firstSeen: new Map(), leftAt: new Map(), due: null },
      keys,
      wakeAt: null,
    };
  }
  // A transient empty list (a refetch, a reconnect) must not forget every
  // row: they would all come back "new".
  if (prev && prev.mode === mode && !keys.length) return { state: prev, keys, wakeAt: null };
  const fresh = !prev || prev.mode !== mode;
  const applied = new Map<string, RailClass>();
  const firstSeen = new Map<string, number>();
  const leftAt = new Map<string, number>();
  const want = new Map<string, RailClass>();
  let wakeAt: number | null = null;
  const wake = (t: number) => {
    if (t > now && (wakeAt === null || t < wakeAt)) wakeAt = t;
  };
  for (const k of keys) {
    let live = classOf(k);
    if (fresh) {
      // A mode switch (or the first render) sorts everything at once, and no
      // row is "new" — the whole rail just appeared.
      applied.set(k, live);
      want.set(k, live);
      continue;
    }
    const seen = prev!.firstSeen.get(k) ?? (prev!.applied.has(k) ? undefined : now);
    if (seen !== undefined && now - seen < NEW_GRACE_MS) {
      firstSeen.set(k, seen);
      wake(seen + NEW_GRACE_MS);
      if (live > CLASS_WORKING) live = CLASS_WORKING;
    }
    const was = prev!.applied.get(k);
    const sorted: RailClass = was ?? live; // a new row is placed at once
    applied.set(k, sorted);
    let w = live;
    if (sorted === CLASS_NEEDS_YOU && live !== CLASS_NEEDS_YOU) {
      // Kept until the row has actually moved, so a grace that ran out does
      // not start over while the move waits for its settle or a freeze.
      const left = prev!.leftAt.get(k) ?? now;
      leftAt.set(k, left);
      if (now - left < LEAVE_GRACE_MS) {
        wake(left + LEAVE_GRACE_MS);
        w = CLASS_NEEDS_YOU;
      }
    }
    want.set(k, w);
  }
  let due = fresh ? null : prev!.due;
  const pending = keys.some((k) => want.get(k) !== applied.get(k));
  if (!pending) due = null;
  else {
    if (due === null) due = now + SETTLE_MS;
    if (now >= due && !frozen) {
      for (const k of keys) applied.set(k, want.get(k)!);
      due = null;
    } else if (!frozen) wake(due);
  }
  const state: RailSortState = { mode, applied, firstSeen, leftAt, due };
  return { state, keys: sortRailBlocks(keys, parentOf, (k) => applied.get(k)), wakeAt };
}

/** The Needs-you titles in the order the rail shows them (Ctrl+K N under
 * "Needs you first", so "2 of 5" counts down the rail as you see it). Titles
 * not on the rail keep their list order, after the rest. */
export function inRailOrder(titles: readonly string[], railOrder: readonly string[]): string[] {
  const at = new Map(railOrder.map((k, i) => [k, i]));
  return titles
    .map((t, i) => ({ t, i, r: at.get(t) ?? Infinity }))
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map((x) => x.t);
}
