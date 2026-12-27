/** The keys a sidebar row advertises, after a click on that row.
 *
 * A click on a session row selects it and hands the keyboard to its terminal,
 * so you can click a row and type to its agent. The row's own keys then land
 * in the terminal too: F2 ("Double-click to rename (F2)") went to the agent
 * as an escape code ("OQ" in its input line), and the Menu key pasted the
 * clipboard into it (the terminal's right-click paste).
 *
 * So while a ROW is the last thing the person clicked, the terminal it
 * handed the keyboard to gives the row back its two non-typing keys:
 *   - F2: rename the row, in place;
 *   - the Menu key / Shift+F10: the row's menu, under its ⋮.
 * Typing keys (letters, Enter, Space, Delete, Backspace) still go to the
 * agent: that is what the click is for. A click INTO the terminal (or
 * anywhere else that is not a row) ends this, and F2 is the agent's again.
 *
 * Function keys the app takes before any terminal, wherever the keyboard is
 * (lib/keymap's capture listener and the desktop window): F1 (Help), F11
 * (full screen, desktop app), F12 (developer tools, desktop app). F5 is the
 * browser's reload in a browser tab. Every other function key reaches the
 * terminal that has the keyboard, F2 included once you clicked into it. */
import { create } from "zustand";

/** What a row is asked to do from its terminal. */
export type RowHandoffWhat = "rename" | "menu";

/** The last ask, for the row named `title`; `n` counts asks, so a row acts on
 * each one once and a row that mounts later never acts on an old one. */
export const useRowHandoffAsk = create<{ title: string; what: RowHandoffWhat; n: number }>(() => ({
  title: "",
  what: "rename",
  n: 0,
}));

let handedTo = "";
let listening = false;

/** A pointer press anywhere that is not a session row ends the hand-off: the
 * person clicked into the terminal, or somewhere else. */
function onPointerDown(e: Event): void {
  const t = e.target as Element | null;
  if (t && typeof t.closest === "function" && t.closest("li.inst[data-title]")) return;
  handedTo = "";
}

/** A click on `title`'s row (or Enter on it) handed the keyboard to its
 * terminal. */
export function noteRowHandoff(title: string): void {
  handedTo = title;
  if (!listening && typeof document !== "undefined") {
    listening = true;
    document.addEventListener("pointerdown", onPointerDown, true);
  }
}

/** The row the keyboard was handed from, or "" (for the tests, and the
 * terminal's right-click guard). */
export function rowHandedTo(): string {
  return handedTo;
}

/** Forget the hand-off (the tests). */
export function clearRowHandoff(): void {
  handedTo = "";
}

/** What a key pressed in `session`'s terminal does for the row that handed
 * it the keyboard: "rename" (F2), "menu" (the Menu key, Shift+F10), or null
 * — the key is the terminal's. Pure but for the hand-off it reads. */
export function rowHandoffKey(
  e: { type?: string; key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; shiftKey?: boolean },
  session?: string
): RowHandoffWhat | null {
  if (!handedTo) return null;
  if (session && session !== handedTo) return null;
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  if (e.key === "F2" && !e.shiftKey) return "rename";
  if (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) return "menu";
  return null;
}

/** Hand the key back to the row: it renames, or opens its menu. */
export function askRow(what: RowHandoffWhat): void {
  if (!handedTo) return;
  useRowHandoffAsk.setState((s) => ({ title: handedTo, what, n: s.n + 1 }));
}
