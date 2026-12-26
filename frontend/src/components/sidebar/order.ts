/** The sidebar is the fleet view (SPEC §5.2, OD-88, T-182): inside each
 * computer's group the rows are ordered by what waits on you, longest wait
 * first.
 *
 *   0  waiting on you       (the Needs you list's "Waiting on you" group)
 *   1  stopped or failing   ("Stopped or failing")
 *   2  to check             ("To check")
 *   3  working
 *   4  waiting to start     (waits for memory or an account limit, starting, moving)
 *   5  idle
 *   6  finished             (landed, asleep)
 *
 * The first three are the server's one Needs you list (lib/oneList): a
 * session with a card there ranks by its card's group and waits since its
 * card's `since`; one without a card ranks no higher than working, whatever
 * its row says, so the sidebar never keeps a second count of what needs you.
 * The rest come from the row's `urgency` and `since`, which the server
 * stamps on every row (backend core/session_view.py); an older server's row
 * is read here with the same table.
 *
 * Calm (`fleetStep`): a session that starts needing you moves up within a
 * second (one settle of FLEET_SETTLE_MS folds a burst of updates into one
 * move), but no row moves while the pointer is over the list, a row is
 * dragged, or a person is typing; what changed meanwhile lands the moment
 * that ends. A row that stops needing you keeps its place for
 * LEAVE_GRACE_MS, and a new row ranks no lower than working for
 * NEW_GRACE_MS, as under 0.24's "Needs you first" (lib/railSort).
 *
 * Sort ▾ offers this order, By name and By project. A 0.24 choice that was
 * saved ("manual", the drag order; "needs_you", Needs you first) keeps
 * exactly its old effect: it is read as itself and runs 0.24's code. */

import { useEffect, useRef, useState } from "react";
import type { Instance } from "../../api/types";
import type { ServerCard } from "../../lib/oneList";
import { LEAVE_GRACE_MS, NEW_GRACE_MS } from "../../lib/railSort";
import { deriveSessionState } from "../../lib/sessionState";
import type { StateId } from "../../words";
import { rowStatus } from "./rowStatus";

// --- The sort choice -----------------------------------------------------------------

/** How the rail orders its rows. `fleet` (what waits on you first) is the
 * default; `manual` and `needs_you` are 0.24's two choices, kept for whoever
 * saved one. */
export type RailSort = "fleet" | "name" | "project" | "manual" | "needs_you";

/** What Sort ▾ offers everyone. */
export const SORT_CHOICES: readonly RailSort[] = ["fleet", "name", "project"];

export const SORT_LABEL: Readonly<Record<RailSort, string>> = {
  fleet: "What waits on you first",
  name: "By name",
  project: "By project",
  manual: "Your own order",
  needs_you: "Needs you first, then your own order",
};

/** One line on each, for the menu and the button's tooltip. */
export const SORT_DETAIL: Readonly<Record<RailSort, string>> = {
  fleet: "the longest wait at the top",
  name: "A to Z",
  project: "A to Z by project, then by name",
  manual: "the order you drag rows into",
  needs_you: "your drag order inside each group",
};

/** The stored choice as a sort. Nothing stored (or anything unknown) is the
 * fleet order; 0.24's saved "manual" and "needs_you" stay what they were. */
export function normSort(v: unknown): RailSort {
  return v === "name" || v === "project" || v === "manual" || v === "needs_you" || v === "fleet" ? v : "fleet";
}

/** The choices Sort ▾ lists: the three, plus a 0.24 choice while it is the
 * one in use (so it shows checked, and leaving it is one click). */
export function sortChoices(current: RailSort): RailSort[] {
  return SORT_CHOICES.includes(current) ? [...SORT_CHOICES] : [...SORT_CHOICES, current];
}

// --- Urgency and since ---------------------------------------------------------------

export const URGENCY = {
  waiting: 0,
  stopped: 1,
  check: 2,
  working: 3,
  starting: 4,
  idle: 5,
  finished: 6,
} as const;

/** A row's state → its urgency. The same table as the server's
 * (backend core/session_view.py), for a row that came without `urgency`. */
export const STATE_URGENCY: Readonly<Record<StateId, number>> = {
  asks: URGENCY.waiting,
  paused: URGENCY.waiting,
  failed: URGENCY.stopped,
  offline: URGENCY.stopped,
  review: URGENCY.check,
  working: URGENCY.working,
  waiting: URGENCY.starting,
  moving: URGENCY.starting,
  idle: URGENCY.idle,
  landed: URGENCY.finished,
  asleep: URGENCY.finished,
};

/** A Needs you card's band → its urgency; null for a band that is no
 * session's (your list). */
export function bandUrgency(band: string | null | undefined): number | null {
  if (band === "blocked") return URGENCY.waiting;
  if (band === "trouble") return URGENCY.stopped;
  if (band === "to_check") return URGENCY.check;
  return null;
}

/** Where a row sits in the fleet order: its urgency, and since when (epoch
 * seconds) it has been in that state; null when not known. */
export interface Place {
  rank: number;
  since: number | null;
}

type Row = Partial<Instance> & { urgency?: number | null; since?: number | null };

const num = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) && n > 0 ? n : null;
};

/** The row's own urgency: the server's, else read from its state here. */
export function rowUrgency(inst: Row): number {
  const u = inst.urgency;
  if (typeof u === "number" && u >= 0 && u <= 6) return Math.floor(u);
  return STATE_URGENCY[rowStatus(inst, deriveSessionState(inst)).state] ?? URGENCY.idle;
}

/** A Needs you card, as far as the order reads it. */
export type CardPlace = Pick<ServerCard, "band" | "since">;

/** The row's place. `card`: its session's card on the one list, if any.
 * `listKnown`: the list has been read (an older server has none: then the
 * row's own urgency stands, all seven ranks). */
export function placeOf(inst: Row, card: CardPlace | null | undefined, listKnown: boolean): Place {
  const fromCard = card ? bandUrgency(card.band) : null;
  if (fromCard !== null) return { rank: fromCard, since: num(card!.since) ?? num(inst.since) ?? num(inst.activity_since) };
  let rank = rowUrgency(inst);
  // Not on the list: nothing waits on you there, whatever the row says.
  if (listKnown && rank <= URGENCY.check) rank = URGENCY.idle;
  return { rank, since: num(inst.since) ?? num(inst.activity_since) };
}

/** The one list's session cards by rail key ("<device>::<title>" for
 * another device's session, as the rail names it). The most urgent card of
 * a session wins (the list holds one per session; this is belt and braces). */
export function cardsByRow(cards: readonly ServerCard[] | null | undefined): Map<string, CardPlace> {
  const out = new Map<string, CardPlace>();
  for (const c of cards || []) {
    const s = c.session;
    if (!s || !s.title || bandUrgency(c.band) === null) continue;
    const key = s.device && !s.title.includes("::") ? s.device + "::" + s.title : s.title;
    const had = out.get(key);
    if (!had || (bandUrgency(c.band) as number) < (bandUrgency(had.band) as number)) out.set(key, { band: c.band, since: c.since });
  }
  return out;
}

/** Whether line 2 shows since when: a row that waits on you or is stopped,
 * to check, idle or finished. Never a working row (nothing counts up while
 * you watch), nor one waiting to start. */
export function showsSince(rank: number): boolean {
  return rank !== URGENCY.working && rank !== URGENCY.starting;
}

/** "now", "12 min", "1 h", "3 d"; "" when not known. `now` in ms. */
export function sinceWords(since: number | null | undefined, now: number): string {
  const at = num(since);
  if (at === null) return "";
  const secs = Math.max(0, Math.floor(now / 1000 - at));
  if (secs < 60) return "now";
  if (secs < 3600) return Math.floor(secs / 60) + " min";
  if (secs < 86400) return Math.floor(secs / 3600) + " h";
  return Math.floor(secs / 86400) + " d";
}

/** The same in words for the row's aria label: "12 minutes", "1 hour". */
export function sinceSpoken(since: number | null | undefined, now: number): string {
  const at = num(since);
  if (at === null) return "";
  const secs = Math.max(0, Math.floor(now / 1000 - at));
  const n = (k: number, one: string) => k + " " + one + (k === 1 ? "" : "s");
  if (secs < 60) return "less than a minute";
  if (secs < 3600) return n(Math.floor(secs / 60), "minute");
  if (secs < 86400) return n(Math.floor(secs / 3600), "hour");
  return n(Math.floor(secs / 86400), "day");
}

// --- The orders -----------------------------------------------------------------------

/** `keys` as blocks: a family (a lead and its workers) is one block keyed
 * by its top member, members in their given order. */
function blocksOf(keys: readonly string[], parentOf: (key: string) => string | undefined): Map<string, string[]> {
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
  return blocks;
}

const same = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every((k, i) => k === b[i]);

/** `keys` (the drag order, families together) in the fleet order: each
 * family one block, ranked by its most urgent member and, within a rank,
 * the longest wait first (the earliest `since` of its members at that
 * rank); a block with no known since keeps its drag place after those that
 * have one. A key with no place (a window) ranks as idle. Returns `keys`
 * itself when nothing moves. */
export function fleetOrder(
  keys: readonly string[],
  parentOf: (key: string) => string | undefined,
  place: (key: string) => Place | undefined
): readonly string[] {
  const ranked = [...blocksOf(keys, parentOf).values()].map((members, i) => {
    let rank = Infinity;
    let since = Infinity;
    for (const k of members) {
      const p = place(k) || { rank: URGENCY.idle, since: null };
      const s = p.since ?? Infinity;
      if (p.rank < rank) {
        rank = p.rank;
        since = s;
      } else if (p.rank === rank && s < since) since = s;
    }
    return { members, i, rank, since };
  });
  ranked.sort((a, b) => a.rank - b.rank || (a.since === b.since ? 0 : a.since < b.since ? -1 : 1) || a.i - b.i);
  const out = ranked.flatMap((b) => b.members);
  return same(out, keys) ? keys : out;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/** `keys` by name (and by project first, with `projectOf`): families stay
 * one block, filed under their lead. A key with no name (a window) keeps
 * the end, in its given order. Returns `keys` itself when nothing moves. */
export function namedOrder(
  keys: readonly string[],
  parentOf: (key: string) => string | undefined,
  nameOf: (key: string) => string,
  projectOf?: (key: string) => string
): readonly string[] {
  const blocks = [...blocksOf(keys, parentOf).entries()].map(([root, members], i) => ({
    members,
    i,
    name: nameOf(root),
    project: projectOf ? projectOf(root) : "",
  }));
  const cmp = (a: string, b: string) => (a === b ? 0 : !a ? 1 : !b ? -1 : collator.compare(a, b));
  blocks.sort((a, b) => (projectOf ? cmp(a.project, b.project) : 0) || cmp(a.name, b.name) || a.i - b.i);
  const out = blocks.flatMap((b) => b.members);
  return same(out, keys) ? keys : out;
}

// --- The calm step --------------------------------------------------------------------

/** One move per this window: long enough to fold one burst of updates (the
 * list's refetch, the row's poll) into a single move, short enough that a
 * new ask is at the top within a second. */
export const FLEET_SETTLE_MS = 300;

export interface FleetState {
  /** The place each row was last sorted with: the order on screen. */
  applied: ReadonlyMap<string, Place>;
  firstSeen: ReadonlyMap<string, number>;
  leftAt: ReadonlyMap<string, number>;
  due: number | null;
  /** A session row has been sorted. Until then every step sorts at once,
   * as the first: a page whose first render had no rows yet (the list still
   * loading) must not count every row as new when they arrive. */
  seeded: boolean;
}

export interface FleetInput {
  keys: readonly string[];
  parentOf: (key: string) => string | undefined;
  place: (key: string) => Place | undefined;
  /** The pointer is over the list, a row is dragged, the keyboard is in
   * the list, or a person is typing. */
  frozen: boolean;
  now: number;
}

const samePlace = (a: Place | undefined, b: Place | undefined) =>
  !!a && !!b && a.rank === b.rank && a.since === b.since;

/** One step of the calm fleet order: the order to show now, the state to
 * keep, and when to run again (null: nothing waits on time). Pure. */
export function fleetStep(prev: FleetState | null, input: FleetInput): { state: FleetState; keys: readonly string[]; wakeAt: number | null } {
  const { keys, parentOf, place, frozen, now } = input;
  // A transient empty list (a refetch, a reconnect) must not forget every row.
  if (prev && !keys.length) return { state: prev, keys, wakeAt: null };
  const fresh = !prev || !prev.seeded;
  const applied = new Map<string, Place>();
  const firstSeen = new Map<string, number>();
  const leftAt = new Map<string, number>();
  const want = new Map<string, Place>();
  let wakeAt: number | null = null;
  const wake = (t: number) => {
    if (t > now && (wakeAt === null || t < wakeAt)) wakeAt = t;
  };
  for (const k of keys) {
    const live0 = place(k) || { rank: URGENCY.idle, since: null };
    let live = live0;
    if (fresh) {
      applied.set(k, live);
      want.set(k, live);
      continue;
    }
    const seen = prev!.firstSeen.get(k) ?? (prev!.applied.has(k) ? undefined : now);
    if (seen !== undefined && now - seen < NEW_GRACE_MS) {
      firstSeen.set(k, seen);
      wake(seen + NEW_GRACE_MS);
      if (live.rank > URGENCY.working) live = { rank: URGENCY.working, since: live.since };
    }
    const was = prev!.applied.get(k);
    const sorted = was ?? live; // a new row is placed at once
    applied.set(k, sorted);
    let w = live;
    if (sorted.rank <= URGENCY.check && live.rank > URGENCY.check) {
      // It stopped needing you: keep its place a while, so the row just
      // answered does not slide away under the cursor.
      const left = prev!.leftAt.get(k) ?? now;
      leftAt.set(k, left);
      if (now - left < LEAVE_GRACE_MS) {
        wake(left + LEAVE_GRACE_MS);
        w = sorted;
      }
    }
    want.set(k, w);
  }
  let due = fresh ? null : prev!.due;
  const pending = keys.some((k) => !samePlace(want.get(k), applied.get(k)));
  if (!pending) due = null;
  else {
    if (due === null) due = now + FLEET_SETTLE_MS;
    if (now >= due && !frozen) {
      for (const k of keys) applied.set(k, want.get(k)!);
      due = null;
    } else if (!frozen) wake(due);
  }
  return {
    state: { applied, firstSeen, leftAt, due, seeded: keys.some((k) => place(k) !== undefined) || !!prev?.seeded },
    keys: fleetOrder(keys, parentOf, (k) => applied.get(k)),
    wakeAt,
  };
}

// --- Hooks ----------------------------------------------------------------------------

/** How long after a key press the rail still counts a person as typing. */
export const TYPING_HOLD_MS = 1_200;

/** True while a person is typing anywhere in this window (a key pressed in
 * the last TYPING_HOLD_MS; modifier keys alone do not count). */
export function useTyping(): boolean {
  const [typing, setTyping] = useState(false);
  useEffect(() => {
    let t: ReturnType<typeof setTimeout> | undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Shift" || e.key === "Control" || e.key === "Alt" || e.key === "Meta") return;
      setTyping(true);
      if (t) clearTimeout(t);
      t = setTimeout(() => setTyping(false), TYPING_HOLD_MS);
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (t) clearTimeout(t);
    };
  }, []);
  return typing;
}

/** The fleet order, live and calm (`fleetStep` each render, woken when a
 * settle window closes or a grace ends), with the place each row was sorted
 * with. Same rows in the same order: the same `keys` array, so nothing
 * downstream redraws. */
export function useFleetOrder(opts: Omit<FleetInput, "now">): { keys: readonly string[]; applied: ReadonlyMap<string, Place> } {
  const state = useRef<FleetState | null>(null);
  const last = useRef<readonly string[]>(opts.keys);
  const [, wake] = useState(0);
  const step = fleetStep(state.current, { ...opts, now: Date.now() });
  state.current = step.state;
  const at = step.wakeAt;
  useEffect(() => {
    if (at === null) return;
    const t = setTimeout(() => wake((n) => n + 1), Math.max(0, at - Date.now()) + 25);
    return () => clearTimeout(t);
  }, [at]);
  if (!same(last.current, step.keys)) last.current = step.keys;
  return { keys: last.current, applied: step.state.applied };
}
