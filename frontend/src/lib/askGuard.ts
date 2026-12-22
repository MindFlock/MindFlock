/** When may a single key answer a card? (The pure half; the ask pop-up, the
 * Decisions deck and the sidebar row's answer strip apply it.)
 *
 * A pop-up that opened by itself used to take the keyboard: a Space or a
 * "y" in the middle of a sentence typed to one session approved a command
 * in another. Two rules stop that, wherever a key can answer:
 *
 *  1. ARMED. A card that came up by itself never takes focus, and its keys
 *     (Y / N / A, digits, Enter, Space) do nothing until the person goes to
 *     it on purpose: a click on the card, Tab into it, or the "go to the
 *     ask" shortcut (Alt+A). A card the person opened is armed from the
 *     start.
 *  2. GUARD. For ANSWER_GUARD_MS after a card appears or changes, no answer
 *     is taken — by key or by click: nobody has read it yet, and a press on
 *     its way was meant for what was there before. */

/** How long after a card appeared or changed an answer is ignored (ms). */
export const ANSWER_GUARD_MS = 500;

/** Is an answer at `now` inside the guard of a card shown at `shownAt`
 * (ms; 0 = not shown yet, which is guarded too)? */
export function guarded(shownAt: number, now: number = Date.now()): boolean {
  return !shownAt || now - shownAt < ANSWER_GUARD_MS;
}

/** May a key answer the card? Only an armed card, past its guard. */
export function keysLive(armed: boolean, shownAt: number, now: number = Date.now()): boolean {
  return armed && !guarded(shownAt, now);
}

/** The "go to the ask" shortcut: Alt+A, matched on the physical key (macOS
 * reports Option+A as "å"). */
export function isGoToAsk(e: Pick<KeyboardEvent, "code" | "key" | "altKey" | "ctrlKey" | "metaKey">): boolean {
  if (!e.altKey || e.ctrlKey || e.metaKey) return false;
  return e.code === "KeyA" || (!e.code && (e.key === "a" || e.key === "A"));
}

/** What the pop-up says while it is not armed. */
export const ARM_HINT = "Click here or press Alt+A to answer with keys";

// --- Whether the open pop-up is armed ---------------------------------------- //

let armed = true;
const subs = new Set<() => void>();

/** The open pop-up's "armed" state (rule 1), outside React: the opener
 * decides it before the dialog mounts. */
export const askArm = {
  get: () => armed,
  set(v: boolean) {
    if (armed === v) return;
    armed = v;
    subs.forEach((f) => f());
  },
  subscribe(f: () => void) {
    subs.add(f);
    return () => {
      subs.delete(f);
    };
  },
};
