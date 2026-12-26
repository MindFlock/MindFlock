/** When something may pop up by itself (first-time judge, finding 7): never
 * while the person is typing, and the things that are only news (What
 * moved, a feature tip) never in their first minutes either. One rule, read
 * by What moved, What's new and the feature tips.
 *
 *   typing        a key in a terminal or a text box in the last
 *                 TYPING_QUIET_MS (8 s)
 *   first minutes the first FIRST_MINUTES_MS (3 min) after the page loaded
 *
 * The key listener is installed once, by the first caller in a browser. */

/** When this page loaded. */
export const PAGE_LOADED_AT = Date.now();
/** No news pops up in the first minutes after a load. */
export const FIRST_MINUTES_MS = 3 * 60_000;
/** Keys in a terminal or a text box this recently = typing. */
export const TYPING_QUIET_MS = 8_000;

let lastTypedAt = 0;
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
      if (isTypingTarget(e.target)) lastTypedAt = Date.now();
    },
    true
  );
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
