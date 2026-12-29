/** The terminal's type: the computer's own monospace font (the owner's word,
 * 29 December 2026: "default always for that") at the one size the person
 * sets (Settings → Appearance → Terminal → Font size, the synced setting
 * `ui.terminal_font_size`). Every xterm the app makes (the grid's panes in
 * lib/terminals, the windows in lib/wsTerm) starts at this size and follows
 * it live: a change resizes each open terminal and refits it, no reload.
 *
 * The size is kept in localStorage too, so a terminal made before the
 * settings document has loaded already has the right size. */

export const TERM_FONT_SIZE_DEFAULT = 13;
export const TERM_FONT_SIZE_MIN = 9;
export const TERM_FONT_SIZE_MAX = 24;

/** xterm takes a plain font-family list (no CSS variables). Never the bundled
 * JetBrains Mono: that one is `--mono`, for code in the rest of the app. */
export const TERM_FONT_FAMILY = 'ui-monospace, "Cascadia Code", Menlo, Consolas, monospace';

const KEY = "cs_term_font_size";

/** A stored or typed size as a whole number of px in range; anything that is
 * not a number (unset, blank, junk) is the default. */
export function clampTermFontSize(v: unknown): number {
  if (v === null || v === undefined || v === "") return TERM_FONT_SIZE_DEFAULT;
  const n = Math.round(Number(v));
  if (!Number.isFinite(n)) return TERM_FONT_SIZE_DEFAULT;
  return Math.min(TERM_FONT_SIZE_MAX, Math.max(TERM_FONT_SIZE_MIN, n));
}

function readStored(): number {
  try {
    return clampTermFontSize(localStorage.getItem(KEY));
  } catch {
    return TERM_FONT_SIZE_DEFAULT;
  }
}

let size = readStored();

const listeners = new Set<() => void>();

/** The terminal font size now, in px. */
export function termFontSize(): number {
  return size;
}

/** Set the size (clamped). Every open terminal follows. Returns the size
 * kept. */
export function setTermFontSize(v: unknown): number {
  const next = clampTermFontSize(v);
  if (next === size) return size;
  size = next;
  try {
    localStorage.setItem(KEY, String(next));
  } catch {
    /* private mode: this page still follows */
  }
  notify();
  return size;
}

/** Called on every change; returns the unsubscribe. */
export function onTermFontChange(cb: () => void): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

function notify() {
  for (const cb of [...listeners]) {
    try {
      cb();
    } catch {
      /* one terminal's trouble is not the others' */
    }
  }
}

/** The part of an xterm this module touches (a fake in the tests). */
export interface TermFontTarget {
  options: { fontSize?: number };
}

/** Bring one terminal to the current size. The caller refits afterwards (the
 * grid may now hold more or fewer cells). */
export function restyleTerm(term: TermFontTarget): void {
  term.options.fontSize = size;
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  // Another tab of this browser changed it: follow without a round trip.
  window.addEventListener("storage", (e) => {
    if (e.key === KEY) setTermFontSize(e.newValue);
  });
}
