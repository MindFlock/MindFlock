/** When something may pop up by itself (first-time judge, finding 7): never
 * while the person is typing, and a feature tip never in their first
 * minutes either. Read by What's new and the feature tips.
 *
 *   typing        a key in a terminal or a text box in the last
 *                 TYPING_QUIET_MS (8 s)
 *   first minutes the first FIRST_MINUTES_MS (3 min) after the page loaded
 *                 (the feature tips)
 *
 * What moved has its own moment (daily judge D7: held for the first
 * minutes, it came up 3 to 7 minutes in, right after Start and over an
 * error toast). SPEC §14.4 says the first launch: it opens at load, before
 * the person has clicked or pressed anything — the first moment the screen
 * is free for it (`firstFree`), if that comes within AT_LOAD_MS of the app's
 * first screen being drawn, however long a slow computer took to draw it;
 * otherwise, or once they have acted, it waits for a real pause — no click or key for
 * ACT_QUIET_MS (30 s) and no toast on screen (movedMomentWhy). Never while
 * they type, in Home's field or anywhere.
 *
 * The key listener is installed when this module loads in a browser, so a
 * key pressed before the first check counts. */

/** When this page loaded. */
export const PAGE_LOADED_AT = Date.now();
/** No news pops up in the first minutes after a load. */
export const FIRST_MINUTES_MS = 3 * 60_000;
/** Keys in a terminal or a text box this recently = typing. */
export const TYPING_QUIET_MS = 8_000;

let lastTypedAt = 0;
/** The last click or key anywhere on the page (0: none since it loaded). */
let lastActedAt = 0;
let listening = false;

/** Keys here count as typing (a terminal's helper textarea is one). */
export function isTypingTarget(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null;
  if (!el || typeof el.closest !== "function") return false;
  if (el.closest(".xterm")) return true;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || !!el.isContentEditable;
}

/** Start noting keys (once per page; a no-op outside a browser). */
export function listenForTyping(): void {
  if (listening || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
  listening = true;
  document.addEventListener(
    "keydown",
    (e) => {
      lastActedAt = Date.now();
      if (isTypingTarget(e.target)) lastTypedAt = Date.now();
    },
    true
  );
  document.addEventListener(
    "pointerdown",
    () => {
      lastActedAt = Date.now();
    },
    true
  );
}

/** The last click or key (ms), 0 for none since the page loaded. Tests may
 * set it. */
export function lastActed(): number {
  return lastActedAt;
}
export function noteActed(at = Date.now()): void {
  lastActedAt = at;
}

/** The last key typed (ms), 0 for none yet. Tests may set it. */
export function lastTyped(): number {
  return lastTypedAt;
}
export function noteTyped(at = Date.now()): void {
  lastTypedAt = at;
}

export interface QuietCtx {
  now: number;
  loadedAt: number;
  lastTypedAt: number;
}

/** Why nothing may pop up now ("" = it may). Pure. `news`: only news (What
 * moved, a tip), which also keeps out of the first minutes. */
export function notQuietWhy(c: QuietCtx, news: boolean): "" | "typing" | "first minutes" {
  if (c.lastTypedAt && c.now - c.lastTypedAt < TYPING_QUIET_MS) return "typing";
  if (news && c.now - c.loadedAt < FIRST_MINUTES_MS) return "first minutes";
  return "";
}

/** May something pop up by itself now? */
export function quietMoment(news: boolean, now = Date.now()): boolean {
  listenForTyping();
  return notQuietWhy({ now, loadedAt: PAGE_LOADED_AT, lastTypedAt }, news) === "";
}

/** No click or key this long = a pause What moved may use. */
export const ACT_QUIET_MS = 30_000;

/** "At load": the first screen's own moment. Past it, What moved never pops
 * in a few seconds later over what the person has started reading or using
 * (the whole-day judge: it came seconds in, over Home); it waits for a
 * pause instead, from the load or the last click or key. The first moment
 * the screen is free (`firstFree`) within AT_LOAD_MS of the app's first
 * screen being drawn is at load too, however late a slow computer drew it:
 * a clock from the page's load alone lost that race (GitHub's runner,
 * test_what_moved_opens_at_load). */
export const AT_LOAD_MS = 1_500;

export interface MovedCtx {
  now: number;
  /** When the page loaded. */
  loadedAt: number;
  /** The last click or key anywhere, 0 for none since the page loaded. */
  lastActedAt: number;
  lastTypedAt: number;
  /** A toast is on screen (an error, a confirmation): never cover it. */
  toastUp: boolean;
  /** The first look with the screen free for it (no question, dialog, Needs
   * you; the list in): the first screen's own moment. */
  firstFree?: boolean;
}

/** Why What moved may not open now ("" = it may). Pure. At load (its first
 * moment, AT_LOAD_MS), before the person has done anything, it may; after
 * that only in a pause, counted from the load or the last click or key. */
export function movedMomentWhy(c: MovedCtx): "" | "toast" | "typing" | "busy" {
  if (c.toastUp) return "toast";
  if (c.lastTypedAt && c.now - c.lastTypedAt < TYPING_QUIET_MS) return "typing";
  if (c.lastActedAt && c.now - c.lastActedAt < ACT_QUIET_MS) return "busy";
  if (!c.lastActedAt && !c.firstFree && c.now - c.loadedAt > AT_LOAD_MS && c.now - c.loadedAt < ACT_QUIET_MS) return "busy";
  return "";
}

/** A toast on screen: the app's stack (ui/Toast) or the plain one
 * (lib/toast's #cs-toast, shown). */
export function toastUp(doc: Pick<Document, "querySelector"> | null = typeof document === "undefined" ? null : document): boolean {
  if (!doc || typeof doc.querySelector !== "function") return false;
  return !!doc.querySelector(".ui-toast, #cs-toast.show, #cs-toast-held.show");
}

/** May What moved open by itself now? `firstFree`: this is the first look
 * with the screen free for it. */
export function movedMoment(now = Date.now(), firstFree = false): boolean {
  listenForTyping();
  return movedMomentWhy({ now, loadedAt: PAGE_LOADED_AT, lastActedAt, lastTypedAt, toastUp: toastUp(), firstFree }) === "";
}

// A key or click before the first check counts (the sheet's first look
// comes once the list is in, seconds after a slow load).
listenForTyping();
