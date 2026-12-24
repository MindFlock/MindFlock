/** The terminal's type: the bundled JetBrains Mono at the one size the person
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

/** xterm takes a plain font-family list (no CSS variables): the bundled face
 * first, then the same system stack as `--mono` in styles/base.css. */
export const TERM_FONT_FAMILY = '"JetBrains Mono", ui-monospace, "Cascadia Code", Menlo, Consolas, monospace';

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

/** Why the listeners are called: the size changed, or the bundled face
 * finished loading and every terminal has to measure its cells again. */
export type TermFontChange = "size" | "face";
const listeners = new Set<(why: TermFontChange) => void>();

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
  notify("size");
  return size;
}

/** Called on every change; returns the unsubscribe. */
export function onTermFontChange(cb: (why: TermFontChange) => void): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

function notify(why: TermFontChange) {
  for (const cb of [...listeners]) {
    try {
      cb(why);
    } catch {
      /* one terminal's trouble is not the others' */
    }
  }
}

/** The part of an xterm this module touches (a fake in the tests). */
export interface TermFontTarget {
  options: { fontSize?: number; fontFamily?: string };
}

/** Bring one terminal to the current size. After the face has loaded, the
 * family is set away and back: xterm measures its cells only when the size
 * or the family CHANGES, and a terminal opened before the woff2 arrived
 * measured the fallback face, so its cells would stay the wrong width. The
 * caller refits afterwards (the grid may now hold more or fewer cells). */
export function restyleTerm(term: TermFontTarget, why: TermFontChange | null = null): void {
  term.options.fontSize = size;
  if (why === "face") {
    term.options.fontFamily = "monospace";
    term.options.fontFamily = TERM_FONT_FAMILY;
  }
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  // Another tab of this browser changed it: follow without a round trip.
  window.addEventListener("storage", (e) => {
    if (e.key === KEY) setTermFontSize(e.newValue);
  });
}

if (typeof document !== "undefined" && document.fonts && typeof document.fonts.load === "function") {
  // Ask for the face now, so the first terminal is not the one that starts
  // the download, and re-measure every terminal once it is in.
  document.fonts
    .load(`${size}px "JetBrains Mono"`)
    .then((faces) => {
      if (faces.length) notify("face");
    })
    .catch(() => {
      /* the system monospace stays */
    });
}
