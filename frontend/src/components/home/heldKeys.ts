/** Letters typed while Home's field is still on its way.
 *
 * + New (or the key that opens Home) is pressed, and the field takes the
 * keyboard a few milliseconds later, once it is drawn. A letter typed in
 * between went to the button that was pressed and was lost ("quick heron"
 * arrived as "uick heron"). So from the press until the field has the
 * keyboard, plain letters are kept here, and the field puts them in front
 * of what is typed next. Keys with Ctrl, ⌘ or Alt, and keys typed in
 * another text field, are left alone. */

import { isEditingTarget } from "../../lib/keymap";

/** The longest the field may take; after it nothing is held any more. Long:
 * the first opening on a busy machine took more than 1.5 s, and everything
 * typed meanwhile was dropped. Closing Home ends the hold at once
 * ({@link dropHeldKeys}). */
export const HOLD_MS = 8000;

let held = "";
let until = 0;
let on = false;

type Key = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "isComposing">;

/** Is this a letter the field would have written? Pure. */
export function writes(e: Key): boolean {
  return e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && !e.isComposing;
}

function stop(): void {
  if (!on) return;
  on = false;
  window.removeEventListener("keydown", onKey, true);
}

function onKey(e: KeyboardEvent): void {
  const at = document.activeElement;
  if (Date.now() > until || at?.classList.contains("home-input")) return void stop();
  if (isEditingTarget(at) || !writes(e)) return;
  e.preventDefault();
  e.stopPropagation();
  held += e.key;
}

/** Home was asked to open: keep the letters until its field has the keyboard. */
export function holdKeysForHome(now: number = Date.now()): void {
  if (typeof window === "undefined") return;
  if (document.activeElement?.classList.contains("home-input")) return;
  if (now > until) held = "";
  until = now + HOLD_MS;
  if (on) return;
  on = true;
  window.addEventListener("keydown", onKey, true);
}

/** Home was closed before its field came: nothing is kept any more. */
export function dropHeldKeys(): void {
  stop();
  held = "";
  until = 0;
}

/** The field has the keyboard: the letters kept for it, once. */
export function takeHeldKeys(now: number = Date.now()): string {
  stop();
  const t = now <= until ? held : "";
  held = "";
  until = 0;
  return t;
}
