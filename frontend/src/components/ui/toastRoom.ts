/** Where the toast stack (ui/Toast) may sit: never over a card's Yes or No.
 *
 * The round-8 walk found a toast over the card's Yes on two of three ships
 * at 1280 px and at 390 px — the notifications nudge, then an answer's own
 * toast — and the press waited until it went. The stack keeps its corner
 * while no answer is under it; when one is, it sits just above the highest
 * such button, or at the top of the window when there is no room above.
 * Measured on the page, so it holds for the Needs you card, a pane's compact
 * card and the corner card, at any width and wherever the corner card sits.
 * Pure: `ToastStack` measures and applies it. */

/** Every card's Yes and No: the Needs you card, a pane's compact card and
 * the corner card. */
export const ANSWER_BUTTONS = ".dc-yes, .dc-no, .dcc-yes, .dcc-no, .corner-yes, .corner-no";

export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** The room kept between a toast and a button (4 px grid). */
export const ROOM = 8;

/** Does a box over `zone` touch `b` (with `ROOM` around it)? A button with
 * no size (hidden) never does. */
export function touches(zone: Box, b: Box): boolean {
  return b.right > b.left && b.bottom > b.top && b.left < zone.right + ROOM && b.right > zone.left - ROOM && b.top < zone.bottom + ROOM && b.bottom > zone.top - ROOM;
}

/** Where the stack goes, from the toasts as they sit in its own corner:
 * `null` — stay (no answer under any toast); a number — its foot that many
 * px above the window's foot, clear above every button it would cover;
 * `"top"` — no room above them, so the top of the window. */
export function toastRoom(toasts: readonly Box[], buttons: readonly Box[], viewH: number): number | "top" | null {
  if (!toasts.length) return null;
  const hit = buttons.filter((b) => toasts.some((t) => touches(t, b)));
  if (!hit.length) return null;
  const top = Math.min(...toasts.map((t) => t.top));
  const bottom = Math.max(...toasts.map((t) => t.bottom));
  const above = Math.min(...hit.map((b) => b.top)) - ROOM;
  // Lifted whole, the stack must clear the window's top and not land on an
  // answer higher up.
  // (Each field by name: a DOMRect's are getters, which a spread drops.)
  const lifted = (t: Box): Box => ({ left: t.left, right: t.right, top: t.top - (bottom - above), bottom: t.bottom - (bottom - above) });
  if (above - (bottom - top) < ROOM || buttons.some((b) => toasts.some((t) => touches(lifted(t), b)))) return "top";
  return Math.round(viewH - above);
}
