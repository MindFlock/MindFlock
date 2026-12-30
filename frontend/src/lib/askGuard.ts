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
 *     its way was meant for what was there before. A key dropped this way
 *     is never held for later (it would land on the new card, the very
 *     thing the guard stops, and a Yes can send work out): instead the
 *     card's buttons dim for the rest of the guard (`notYet`), so the
 *     person sees the press was not taken. No pop-up, no sound. */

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

/** The shortest the "not taken yet" sign shows, so it can be seen (ms). */
export const NOT_YET_MIN_MS = 200;

/** How long the sign shows for a press at `now` on a card shown at
 * `shownAt`: the rest of the guard, and at least NOT_YET_MIN_MS. */
export function notYetFor(shownAt: number, now: number = Date.now()): number {
  return Math.max(NOT_YET_MIN_MS, shownAt ? ANSWER_GUARD_MS - (now - shownAt) : ANSWER_GUARD_MS);
}

const notYetTimers = new WeakMap<Element, ReturnType<typeof setTimeout>>();

/** The guard dropped a key meant for the card `el`: its buttons dim
 * (`[data-not-yet]`, styles/system.css) until the card takes answers.
 * `shownAt` may be a clock to read again at the end: a card pressed before
 * it was painted starts its half second later than the press. */
export function notYet(el: Element | null | undefined, shownAt: number | (() => number), now: number = Date.now()): void {
  if (!el) return;
  const at = typeof shownAt === "function" ? shownAt : () => shownAt;
  el.setAttribute("data-not-yet", "");
  const was = notYetTimers.get(el);
  if (was) clearTimeout(was);
  const end = () => {
    const left = typeof shownAt === "function" && at() ? ANSWER_GUARD_MS - (Date.now() - at()) : 0;
    if (left > 0) return void notYetTimers.set(el, setTimeout(end, left));
    el.removeAttribute("data-not-yet");
    notYetTimers.delete(el);
  };
  notYetTimers.set(el, setTimeout(end, notYetFor(at(), now)));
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
