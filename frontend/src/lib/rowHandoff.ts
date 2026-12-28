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
 * terminal that has the keyboard, F2 included once you clicked into it
 * (SPEC §15.2 takes no F2 from a terminal: Rename… F2 is a row's key).
 *
 * When the row takes F2, what the person types next is the new name, never
 * the agent's (judge 8 daily, finding 7: a name and Enter typed into the
 * agent). The name box appears a render later, and later still while the
 * page is busy, so from the F2 on the keys are caught (catchRenameKeys):
 * none reaches the terminal, and the name box takes them as it appears
 * (takeRenameKeys, replayRenameKeys): the letters, Backspace, Enter to save
 * and Esc to cancel, in the order they were pressed. */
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
  stopCatch();
}

// ---- the keys typed between F2 and the name box ---------------------------

/** How long keys wait for the name box at most; past it they are dropped
 * (never sent to the agent) and the keyboard is the terminal's again. */
export const CATCH_MS = 3000;

let catching: { title: string; keys: string[]; until: number } | null = null;

/** The keys a name box takes: one character, or an editing key. */
export function renameKey(e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean }): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return false;
  return e.key.length === 1 || e.key === "Backspace" || e.key === "Enter" || e.key === "Escape";
}

function stopCatch(): void {
  catching = null;
  if (typeof document !== "undefined") document.removeEventListener("keydown", onCatchKey, true);
}

function onCatchKey(e: KeyboardEvent): void {
  if (!catching) return;
  if (Date.now() > catching.until) return stopCatch();
  const t = e.target as Element | null;
  // The name box has the keyboard: it types for itself.
  if (t && t.classList && t.classList.contains("title-edit")) return stopCatch();
  if (!renameKey(e)) return;
  catching.keys.push(e.key);
  e.preventDefault();
  e.stopPropagation();
  e.stopImmediatePropagation();
}

/** From now until `title`'s name box takes them (or CATCH_MS), every key
 * typed is kept for the name box, and none reaches a terminal. Called in
 * the F2's own key handler, so even the very next key is caught. */
export function catchRenameKeys(title: string, now = Date.now()): void {
  stopCatch();
  catching = { title, keys: [], until: now + CATCH_MS };
  if (typeof document !== "undefined") document.addEventListener("keydown", onCatchKey, true);
}

/** The keys kept for `title`'s name box, in order (and the catch ends). */
export function takeRenameKeys(title: string): string[] {
  if (!catching || catching.title !== title) return [];
  const keys = catching.keys;
  stopCatch();
  return keys;
}

/** Whether keys are being kept for a name box now (the tests). */
export function catchingFor(): string {
  return catching ? catching.title : "";
}

/** What the name box holds after `keys`, typed into it with its whole
 * `value` selected (as it opens): the first letter replaces the name, as
 * typing over a selection does; Enter saves, Esc cancels, and keys after
 * either are not the name box's. */
export function replayRenameKeys(value: string, keys: readonly string[]): { value: string; end: "save" | "cancel" | null } {
  let v = value;
  let selected = true;
  for (const k of keys) {
    if (k === "Enter") return { value: v, end: "save" };
    if (k === "Escape") return { value: v, end: "cancel" };
    if (k === "Backspace") v = selected ? "" : v.slice(0, -1);
    else v = (selected ? "" : v) + k;
    selected = false;
  }
  return { value: v, end: null };
}

/** Whether `title`'s row is drawn (the sidebar may be hidden or folded):
 * only a row on screen can take F2 from its terminal. */
export function rowOnScreen(title: string): boolean {
  if (typeof document === "undefined" || !title) return false;
  const esc = typeof CSS !== "undefined" && CSS.escape ? CSS.escape(title) : title.replace(/["\\]/g, "\\$&");
  return !!document.querySelector('li.inst[data-title="' + esc + '"]');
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
  stopCatch();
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

/** Hand the key back to the row: it renames, or opens its menu. A rename
 * keeps the keys typed from here on for the name box (catchRenameKeys). */
export function askRow(what: RowHandoffWhat): void {
  if (!handedTo) return;
  if (what === "rename") catchRenameKeys(handedTo);
  useRowHandoffAsk.setState((s) => ({ title: handedTo, what, n: s.n + 1 }));
}
