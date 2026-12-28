/** The one corner stack (first-time judge, finding 7): every panel that
 * floats at the bottom right — what waits for you, then warnings, then undo
 * and news — in one column with a fixed order, ONE showing at a time (judge
 * 6 newcomer 3: never more than one thing over the panes) — an Undo
 * excepted, which always gets a place so it stays reachable — and never
 * over a card, its Not now line, a list row's buttons or a dialog.
 *
 *   order (nearest the corner first)
 *     the corner card       a question from a session you can't see
 *                           (components/decisions/CornerCard: it places
 *                           itself; here it is a box to keep clear of, and
 *                           it takes the one place)
 *     warnings              the connection, memory, a long command
 *     undo and news         the toasts (an Undo first), the welcome card
 *
 * A panel that has no place, or no room, waits: it is not drawn and its
 * timer does not run (an Undo stays up for its full time once it shows); a
 * toast with no Undo that waits goes to the bell (ui/Toast).
 * Pure: components/corner/CornerStack measures and applies it. */

import { ROOM, touches, type Box } from "../components/ui/toastRoom";

/** At most this many panels show at once, the corner card included; a
 * toast with an Undo may be one more (`CornerWant.undo`). */
export const CORNER_MAX = 1;

/** The slots, nearest the corner first: the fixed order. */
export const CORNER_ORDER = ["connection", "memory", "long-command", "toasts", "welcome"] as const;
export type CornerSlotId = (typeof CORNER_ORDER)[number];

/** What is never covered: every card (the Needs you card, a pane's compact
 * card, the corner card), the Not now line, Routes' row buttons, an error
 * card (lib/errorPop: it stays until closed, at the stack's foot, so the
 * stack rises above it and a confirmation still shows), and any element
 * that marks itself `data-corner-clear`. A dialog draws over the
 * stack (it sits under the dialog layer), so it needs no entry here. */
export const CORNER_KEEP_CLEAR = ".corner-card, .dc-card, .dcc, #dc-later, .rl-acts, .rl-row button, .re-row-more, #cs-errors .cs-error, [data-corner-clear]";

/** Never higher than this (the two top bars stay clear), px from the top. */
export const TOP_ROOM = 88;

export interface CornerWant {
  id: CornerSlotId;
  /** Its height and width as drawn, px. */
  h: number;
  w: number;
  /** It holds an Undo (the toasts with one): it gets a place beyond
   * CORNER_MAX, so it stays reachable beside the corner card. */
  undo?: boolean;
}

export interface CornerView {
  /** The window. */
  vw: number;
  vh: number;
  /** The stack's right edge, px from the window's right. */
  right: number;
  /** Its resting foot, px over the window's foot (over the lower bar). */
  base: number;
  /** The gap between two panels, px. */
  gap: number;
  /** Places already taken (the corner card is up). */
  taken: number;
}

export interface CornerPlan {
  /** The slots drawn, nearest the corner first. */
  shown: CornerSlotId[];
  /** The stack's foot, px over the window's foot. */
  bottom: number;
}

/** The lowest foot (px over the window's foot) where a box `h` × `w` at the
 * right edge touches nothing to keep clear and stays under the top bars;
 * null when there is none. */
export function cornerFoot(h: number, w: number, keep: readonly Box[], v: CornerView): number | null {
  const left = v.vw - v.right - w;
  const right = v.vw - v.right;
  const beside = keep.filter((b) => b.right > b.left && b.bottom > b.top && b.left < right + ROOM && b.right > left - ROOM);
  const feet = [v.base, ...beside.map((b) => Math.ceil(v.vh - b.top + ROOM))].filter((f) => f >= v.base).sort((a, b) => a - b);
  for (const foot of feet) {
    const box: Box = { left, right, bottom: v.vh - foot, top: v.vh - foot - h };
    if (box.top < TOP_ROOM) return null;
    if (!beside.some((b) => touches(box, b))) return foot;
  }
  return null;
}

/** Which panels show and where (pure). In the fixed order, each joins while
 * there is a place (CORNER_MAX less the taken ones, one more for an Undo)
 * and the column still fits somewhere clear; one that does not fit waits,
 * and the next may still join. */
export function cornerPlan(wants: readonly CornerWant[], keep: readonly Box[], v: CornerView): CornerPlan {
  const order = (id: CornerSlotId) => CORNER_ORDER.indexOf(id);
  const sorted = wants.filter((w) => w.h > 0).sort((a, b) => order(a.id) - order(b.id));
  const shown: CornerWant[] = [];
  let bottom = v.base;
  for (const want of sorted) {
    if (shown.length + v.taken >= CORNER_MAX + (want.undo ? 1 : 0)) continue;
    const next = [...shown, want];
    const h = next.reduce((s, x) => s + x.h, 0) + v.gap * (next.length - 1);
    const w = Math.max(...next.map((x) => x.w));
    const foot = cornerFoot(h, w, keep, v);
    if (foot === null) continue;
    shown.push(want);
    bottom = foot;
  }
  return { shown: shown.map((s) => s.id), bottom };
}
