/** Focus never falls to the page body (SPEC §15.1).
 *
 * Two ways it used to: the focused thing went away (a closed session's row,
 * an answered card, the terminal of a view that was switched away), or a key
 * opened another view while nothing had focus (Alt+J from a terminal, which
 * the switch unmounts). Either way the next Tab started again at the top bar
 * and a screen reader said nothing.
 *
 * `installFocusHome()` watches for the first (a `focusout` whose element is
 * no longer in the page once the commit is done) and `focusHome()` answers
 * both: focus goes to the nearest part of the page that is still there — its
 * first control — or else to the open view's `<main>`. Nothing moves when
 * something else already took focus (a dialog handing it back to its opener,
 * a click), and a window losing focus to another app is not a loss. */

import { tabStops } from "../components/ui/Dialog";

/** Where focus goes when nothing nearer is left, in this order: the top
 * modal, a page over the view (Settings, Incoming: the Modal shell), the
 * open view's main area, the sidebar. */
const HOMES = ['[aria-modal="true"]', ".modal", 'main, [role="main"]', "#sidebar"];

/** True when nothing on the page has focus. */
export function focusIsLost(active: Element | null, body: Element | null): boolean {
  return !active || active === body || !active.isConnected;
}

/** The first element of `path` (nearest first) still in the page, unless it
 * is the body or the root, which say nothing about where the person was. */
export function nearestLeft<T extends { isConnected: boolean }>(path: readonly T[], top: readonly T[]): T | null {
  for (const el of path) {
    if (top.includes(el)) return null;
    if (el.isConnected) return el;
  }
  return null;
}

function shown(el: HTMLElement): boolean {
  if (el.closest("[inert], [hidden], [aria-hidden='true']")) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
}

/** What a box holds that takes the focus itself, instead of its first
 * control: a card to answer. Its first control can be its No, and the Enter
 * that answered the last card would answer this one unread (judge 7
 * newcomer 2). */
export const FOCUS_HOME = "[data-focus-home]";

// What a rescue last gave focus to, while it still has it: a place nobody
// chose. Whoever puts the keyboard back on purpose a moment later (a renamed
// session's row: lib/renameFocus) may take it from there.
let rescuedEl: Element | null = null;

/** `el` has focus only because a rescue put it there (nobody chose it). */
export function focusWasRescued(el: Element | null): boolean {
  return !!el && el === rescuedEl && document.activeElement === el;
}

function rescued(el: HTMLElement): boolean {
  if (document.activeElement !== el) return false;
  rescuedEl = el;
  return true;
}

function focusIn(box: Element | null): boolean {
  if (!(box instanceof HTMLElement)) return false;
  const own = Array.from(box.querySelectorAll<HTMLElement>(FOCUS_HOME)).find(shown);
  if (own) {
    if (!own.hasAttribute("tabindex")) own.tabIndex = -1;
    own.focus({ preventScroll: true });
    return rescued(own);
  }
  const first = tabStops(box).find(shown);
  if (first) {
    first.focus({ preventScroll: false });
    return rescued(first);
  }
  return false;
}

function focusHomeBox(): boolean {
  let home: HTMLElement | undefined;
  for (const sel of HOMES) {
    // The last of a kind: the modal on top, the innermost main.
    const all = Array.from(document.querySelectorAll<HTMLElement>(sel)).filter((el) => el.isConnected && !el.closest("[hidden]"));
    home = all[all.length - 1];
    if (home) break;
  }
  if (!home) return false;
  if (!home.hasAttribute("tabindex")) home.tabIndex = -1;
  home.focus({ preventScroll: true });
  return rescued(home);
}

/** Give focus a home if it has none: near `path`'s first surviving element
 * when given, else the open view's main area. True when it moved. */
export function focusHome(path: readonly Element[] = []): boolean {
  if (typeof document === "undefined") return false;
  if (!focusIsLost(document.activeElement, document.body)) return false;
  const near = nearestLeft(path, [document.body, document.documentElement]);
  if (near && !near.matches("#root, #app") && focusIn(near)) return true;
  return focusHomeBox();
}

/** `focusHome()` once the view that just opened has drawn its main area (the
 * Canvas arrives a moment later, as a chunk of its own): tries now and then
 * every 100 ms for up to a second, while focus is still lost. */
export function focusHomeSoon(): () => void {
  if (typeof document === "undefined") return () => {};
  let tries = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const go = () => {
    if (!focusIsLost(document.activeElement, document.body)) return;
    const ready = document.querySelector('[aria-modal="true"], .modal, main, [role="main"]');
    if (ready || tries >= 10) {
      focusHome();
      return;
    }
    tries++;
    timer = setTimeout(go, 100);
  };
  timer = setTimeout(go, 0);
  return () => clearTimeout(timer);
}

let installed = false;

/** Once per page: rescue focus whose element was removed. */
export function installFocusHome(): () => void {
  if (installed || typeof document === "undefined") return () => {};
  installed = true;
  let path: Element[] = [];
  const onIn = (e: FocusEvent) => {
    const t = e.target;
    if (!(t instanceof Element)) return;
    if (t !== rescuedEl) rescuedEl = null;
    const p: Element[] = [];
    for (let el: Element | null = t.parentElement; el; el = el.parentElement) p.push(el);
    path = p;
  };
  const onOut = (e: FocusEvent) => {
    if (e.relatedTarget) return;
    const gone = e.target;
    if (!(gone instanceof Element)) return;
    const was = path;
    // After the commit that removed it, and after whatever hands focus back
    // on purpose (a dialog's opener, a menu's trigger).
    setTimeout(() => {
      if (gone.isConnected) return;
      focusHome(was);
    }, 0);
  };
  document.addEventListener("focusin", onIn, true);
  document.addEventListener("focusout", onOut, true);
  return () => {
    installed = false;
    document.removeEventListener("focusin", onIn, true);
    document.removeEventListener("focusout", onOut, true);
  };
}
