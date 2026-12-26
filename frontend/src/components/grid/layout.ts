/** Pure grid-layout logic (ports of app.js sections 3 + 15's viewCap /
 * computeVisible / balancedRows / insertIntoGrid / reconcileGridRows /
 * placeInGrid / previewRowsFor). No DOM — the components render the rows. */

import type { Instance } from "../../api/types";
import type { ViewMode } from "../../state/store";
import { orderedInstances, orderedKeys } from "../sidebar/ordering";

/** Hard ceiling on simultaneously-rendered panes (the "9 · small panes" choice). */
export const MAX_VISIBLE = 9;

/** Auto never draws more than this (SPEC §5.1, OD-88): past four a pane is
 * too small to read, and the sidebar is where the whole fleet is seen. */
export const AUTO_MAX = 4;

/** Sentinel slot marking where a dragged window will land. */
export const DROP_PH = "\u0000drop";

export function viewCap(viewMode: ViewMode | string): number {
  return viewMode === "auto" ? AUTO_MAX : parseInt(viewMode, 10);
}

export interface VisibleOpts {
  hidden: Set<string>;
  viewMode: ViewMode | string;
  mru: string[];
  order: string[];
  /** Sessions in windows of their own (lib/popout): on screen ELSEWHERE, so
   * they take no slot here. Unlike `hidden` this is no choice of the user's —
   * the order and the MRU keep them, so one that comes back is judged
   * exactly as it was before it left. */
  poppedOut?: ReadonlySet<string>;
  /** Auto only: the focused session (always on screen) and this computer's
   * sessions most urgent first (the store's `urgentOrder`, the sidebar's
   * calm fleet order): with more than AUTO_MAX, Auto shows the focused one
   * and the most urgent. Without them Auto keeps the most recently used. */
  focused?: string | null;
  urgent?: readonly string[];
}

/** Not shown in THIS window: hidden, or popped out into one of its own. */
function offGrid(opts: VisibleOpts): (t: string) => boolean {
  const out = opts.poppedOut;
  return (t) => opts.hidden.has(t) || (!!out && out.has(t));
}

/** Keep the `cap` most-recently-selected of `all`, in the ORDER GIVEN (the MRU
 * decides who stays, never where they sit — a window must not jump around the
 * grid because you looked at it). */
function capTitles(all: string[], cap: number, mru: string[]): string[] {
  if (all.length <= cap) return all;
  const byMru = mru.filter((t) => all.includes(t));
  const rest = all.filter((t) => !byMru.includes(t));
  const chosen = new Set(byMru.concat(rest).slice(0, cap));
  return all.filter((t) => chosen.has(t));
}

/** Auto with more than AUTO_MAX: the focused one, then the window that is no
 * session (`windows`: Database, a log, a verify run) a person opened or used
 * last, as long as it is among the `cap` last used: opening one always shows
 * it, however many sessions need you. Then the most urgent,
 * then (should those not fill it) the most recently used — kept in the
 * ORDER GIVEN, like capTitles. */
export function autoTitles(
  all: string[],
  cap: number,
  focused: string | null | undefined,
  urgent: readonly string[],
  mru: string[],
  windows: readonly string[] = []
): string[] {
  if (all.length <= cap) return all;
  const have = new Set(all);
  const pick: string[] = [];
  const add = (t: string) => {
    if (pick.length < cap && have.has(t) && !pick.includes(t)) pick.push(t);
  };
  if (focused) add(focused);
  const opened = mru.filter((t) => have.has(t)).slice(0, cap).find((t) => windows.includes(t));
  if (opened) add(opened);
  urgent.forEach(add);
  mru.forEach(add);
  all.forEach(add);
  const chosen = new Set(pick);
  return all.filter((t) => chosen.has(t));
}

/** The capped titles of `all` for the opts' layout. */
function capFor(all: string[], opts: VisibleOpts, windows: readonly string[] = []): string[] {
  const cap = Math.min(viewCap(opts.viewMode), MAX_VISIBLE);
  if (opts.viewMode === "auto" && opts.urgent && opts.urgent.length)
    return autoTitles(all, cap, opts.focused, opts.urgent, opts.mru, windows);
  return capTitles(all, cap, opts.mru);
}

/** Which instances get a pane: hidden never; fixed views cap to the N
 * most-recently-selected (MRU, filled from stable order), Auto to the
 * focused one and the most urgent (autoTitles); displayed in stable sidebar
 * order. */
export function computeVisible(instances: Instance[], opts: VisibleOpts): Instance[] {
  const { rows } = orderedInstances(instances, opts.order);
  const off = offGrid(opts);
  const shown = rows.filter((i) => !off(i.title));
  const chosen = new Set(capFor(shown.map((i) => i.title), opts));
  return shown.filter((i) => chosen.has(i.title));
}

/** Every window that gets a slot, sessions and non-sessions together.
 *
 * `specialKeys` are the grid tokens of the windows that are not sessions — the
 * assistant, the log tails, a verify watch, an extension's table. They used to
 * be appended AFTER the cap, so "view: 1" showed one session plus however many
 * of those happened to be open. A window is a window: they compete for the same
 * slots, on the same MRU, and one of them is on screen at "1" only when it is
 * the one you picked.
 *
 * Ordered over the UNION: the saved drag order holds window sentinels next to
 * session titles (the rail interleaves them), so a window dragged between two
 * sessions keeps that position here too — never-dragged windows still land
 * after the sessions, exactly where the old append put them. */
export function computeVisibleSlots(
  instances: Instance[],
  specialKeys: string[],
  opts: VisibleOpts
): string[] {
  const all = orderedKeys(
    instances.map((i) => i.title).concat(specialKeys),
    opts.order
  ).filter((t) => !offGrid(opts)(t));
  return capFor(all, opts, specialKeys);
}

/** Balanced default: 2 windows -> one row of two; 4 -> 2x2; etc. */
export function balancedRows(titles: string[]): string[][] {
  const n = titles.length;
  if (!n) return [];
  const rowCount = Math.max(1, Math.round(Math.sqrt(n)));
  const perRow = Math.ceil(n / rowCount);
  const rows: string[][] = [];
  for (let i = 0; i < n; i += perRow) rows.push(titles.slice(i, i + perRow));
  return rows;
}

/** Append a new window into the next available slot (existing windows never
 * move because of an addition). Mutates and returns `rows`. */
function insertIntoGrid(rows: string[][], title: string): string[][] {
  const n = rows.flat().length + 1;
  const rowCount = Math.max(1, Math.round(Math.sqrt(n)));
  const perRow = Math.ceil(n / rowCount);
  const last = rows[rows.length - 1];
  if (last && last.length < perRow) last.push(title);
  else rows.push([title]);
  return rows;
}

/** Keep rows covering exactly the visible set with minimum disturbance: a
 * window swapped into view takes the EXACT spot of the one it replaced. */
export function reconcileGridRows(prev: string[][], visibleTitles: string[]): string[][] {
  const vis = new Set(visibleTitles);
  const kept = new Set(prev.flat().filter((t) => vis.has(t)));
  const incoming = visibleTitles.filter((t) => !kept.has(t));
  let rows = prev
    .map((r) => r.map((t) => (vis.has(t) ? t : incoming.shift() || null)).filter(Boolean) as string[])
    .filter((r) => r.length);
  if (!rows.length) return balancedRows(visibleTitles);
  for (const t of incoming) rows = insertIntoGrid(rows, t);
  return rows;
}

/** The titles the saved rows are reconciled against: the visible slots, plus
 * every popped-out session that already holds a place in them (and is still
 * a live, unhidden session). That place is PARKED — kept in the saved layout
 * but never drawn ({@link withoutParked}) — so when its window closes the
 * session comes back to the very spot it left, not to the end of the grid. */
export function withParked(
  slotTitles: string[],
  prevRows: string[][],
  poppedOut: ReadonlySet<string>,
  live: ReadonlySet<string>,
  hidden: ReadonlySet<string>
): string[] {
  if (!poppedOut.size) return slotTitles;
  const have = new Set(slotTitles);
  const parked = prevRows
    .flat()
    .filter((t) => poppedOut.has(t) && live.has(t) && !hidden.has(t) && !have.has(t));
  return parked.length ? slotTitles.concat(parked) : slotTitles;
}

/** The rows as drawn: parked (popped-out) titles left out, and a row they
 * emptied dropped. The same array when nothing is parked. */
export function withoutParked(rows: string[][], poppedOut: ReadonlySet<string>): string[][] {
  if (!poppedOut.size || !rows.some((r) => r.some((t) => poppedOut.has(t)))) return rows;
  return rows.map((r) => r.filter((t) => !poppedOut.has(t))).filter((r) => r.length);
}

export type DropSide = "left" | "right" | "top" | "bottom";

/** Shared filter/locate/splice for placeInGrid and previewRowsFor: drop
 * `removeTitle` from every row, locate targetTitle's cell, then splice `token`
 * in beside it (left/right = same row, top/bottom = a new stacked row; a bare
 * new row when the target is gone). */
function insertBeside(
  prev: string[][],
  removeTitle: string,
  token: string,
  targetTitle: string,
  side: DropSide
): string[][] {
  const rows = prev.map((r) => r.filter((t) => t !== removeTitle)).filter((r) => r.length);
  let ri = -1,
    ci = -1;
  rows.forEach((r, i) => {
    const j = r.indexOf(targetTitle);
    if (j >= 0) {
      ri = i;
      ci = j;
    }
  });
  if (ri < 0) rows.push([token]);
  else if (side === "left") rows[ri].splice(ci, 0, token);
  else if (side === "right") rows[ri].splice(ci + 1, 0, token);
  else if (side === "top") rows.splice(ri, 0, [token]);
  else rows.splice(ri + 1, 0, [token]);
  return rows;
}

/** Move dragTitle next to targetTitle on the given side. */
export function placeInGrid(
  prev: string[][],
  dragTitle: string,
  targetTitle: string,
  side: DropSide
): string[][] {
  if (!dragTitle || dragTitle === targetTitle) return prev;
  return insertBeside(prev, dragTitle, dragTitle, targetTitle, side);
}

/** Rows as they WOULD be if dropped now, the dragged window replaced by the
 * DROP_PH placeholder (the dragged pane is "picked up"). */
export function previewRowsFor(
  prev: string[][],
  dragTitle: string,
  targetTitle: string,
  side: DropSide
): string[][] {
  return insertBeside(prev, dragTitle, DROP_PH, targetTitle, side);
}

/** Nearest of the 4 sides of a pane's rect (left/right = same row,
 * top/bottom = new stacked row). */
export function dropSideFor(rect: DOMRect, clientX: number, clientY: number): DropSide {
  const dx = (clientX - rect.left) / rect.width - 0.5;
  const dy = (clientY - rect.top) / rect.height - 0.5;
  if (Math.abs(dx) >= Math.abs(dy)) return dx < 0 ? "left" : "right";
  return dy < 0 ? "top" : "bottom";
}
