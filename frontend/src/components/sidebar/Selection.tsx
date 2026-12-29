/** Selecting rows in the sidebar (SPEC §5.2.1, ledger S13 / K7).
 *
 * Ctrl+click (⌘+click on macOS) adds or removes a row; Shift+click selects
 * the run between it and the last one picked; Ctrl+A (⌘+A) with the list
 * focused selects every row on the list; with something selected, Delete
 * (Backspace on a Mac) asks the one Delete question. From the keyboard, with a row
 * focused, Space adds or removes it and Shift+↑/↓ extends the run to the
 * row above or below (and moves there), so selecting needs no mouse. The picks live in the store
 * (`bulkSelected`, `pickRow`); what acts on them is the selection bar
 * (./SelectionBar, T-174), Esc clears them, and the top box's "Select
 * sessions…" (K7) starts select mode without a click.
 *
 * A modifier-click selects WHATEVER part of the row is under the pointer and
 * does nothing else (friction F12): before this, Cmd+click on a worker chip
 * opened Needs you, on the status icon it opened the card, and on a crashed
 * row it pressed the hover "Restart" link. So the list catches the click on
 * its way DOWN (`onClickCapture` on `#instance-list`), ahead of every chip,
 * link and button inside the row, and stops it there.
 *
 * Not a selection: a window row (logs, extension panes: they are not
 * sessions), a row still being made, a peer row whose link is down, and a
 * click in the rename field or any other text field. A click in a menu that
 * a row opened (it is portalled out of the list, but React still bubbles it
 * through the row) is left alone too. */

import type { KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent } from "react";
import { useUi } from "../../state/store";
import { isEditingTarget } from "../../lib/keymap";
import { pressDeleteMany } from "./SelectionBar";

/** Delete, or Backspace on a Mac (its delete key), with no modifier: the
 * selection's one Delete question, while the keyboard is in the rail. Pure
 * but for the platform, which a test may hand in. */
export function isDeleteKey(
  e: ModKeys & { key: string },
  mac: boolean = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || ""),
): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return false;
  return e.key === "Delete" || (mac && e.key === "Backspace");
}

/** A row of the list a modifier-click may select: a session's row, not a
 * window's, a pending one or a gone peer's. */
const SELECTABLE_ROW = "li.inst[data-title]:not(.window-row):not(.is-pending):not(.peer-gone)";

type ModKeys = { ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean };

/** Whether a click with these keys is a selecting one: Ctrl, ⌘ or Shift,
 * never with Alt (Alt is the 1–9 index's key). */
export function isSelectClick(e: ModKeys): boolean {
  return (e.ctrlKey || e.metaKey || e.shiftKey) && !e.altKey;
}

/** The session a selecting click under `list` lands on, or null when the
 * click is not one this module takes. Exported for tests. */
export function selectTarget(list: Element, target: EventTarget | null, e: ModKeys): string | null {
  // Duck-typed, not `instanceof Element`: a text node has no closest().
  if (!isSelectClick(e) || !target || typeof (target as Element).closest !== "function") return null;
  const el = target as Element;
  // Portalled content (a row's menu, its hover card) is not in the list.
  if (!list.contains(el)) return null;
  if (isEditingTarget(el)) return null;
  const li = el.closest("li.inst[data-title]");
  if (!li || !list.contains(li) || !li.matches(SELECTABLE_ROW)) return null;
  return li.getAttribute("data-title") || null;
}

/** A plain click on a row: remembered, so a ⌘- or Shift-click after it takes
 * that row too (the store's pickRow). */
export function notePlainClick(list: Element, target: EventTarget | null, e: ModKeys): void {
  if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  const el = target as Element | null;
  if (!el || typeof el.closest !== "function" || !list.contains(el)) return;
  const title = el.closest("li.inst[data-title]")?.getAttribute("data-title");
  if (title) useUi.setState({ railClicked: title });
}

/** `#instance-list`'s onClickCapture: a modifier-click on any part of a row
 * selects the row, and nothing under the pointer sees the click. */
export function selectionClickCapture(e: ReactMouseEvent<HTMLElement>): void {
  const title = selectTarget(e.currentTarget, e.target, e);
  if (!title) {
    notePlainClick(e.currentTarget, e.target, e);
    return;
  }
  e.preventDefault();
  e.stopPropagation();
  useUi.getState().pickRow(title, e.shiftKey);
}

/** `#instance-list`'s onMouseDownCapture: a Shift+press would start a text
 * selection across the rows on its way to the click; the press is the
 * click's, so nothing is selected as text. */
export function selectionMouseDownCapture(e: ReactMouseEvent<HTMLElement>): void {
  if (e.shiftKey && selectTarget(e.currentTarget, e.target, e)) e.preventDefault();
}

/** The sessions Ctrl+A selects: every session row in the list's order
 * (the store's railOrder, which is what is drawn), windows and the rows a
 * click would not select (`skip`: still being made, a gone peer's) left out.
 * Exported for tests. */
export function selectableKeys(railOrder: readonly string[], skip: ReadonlySet<string> = new Set()): string[] {
  return railOrder.filter((k) => !k.startsWith("\u0000") && !skip.has(k));
}

/** The rows of `list` that are drawn but not selectable (pending, gone). */
function unselectableIn(list: Element | null): Set<string> {
  const out = new Set<string>();
  if (!list || typeof list.querySelectorAll !== "function") return out;
  for (const li of Array.from(list.querySelectorAll("li.inst[data-title]")))
    if (!li.matches(SELECTABLE_ROW)) out.add(li.getAttribute("data-title") || "");
  return out;
}

/** Select every session on the list (Ctrl+A). Returns how many. */
export function selectAllRows(list: Element | null = null): number {
  const { railOrder, bulkSelected } = useUi.getState();
  const keys = selectableKeys(railOrder, unselectableIn(list));
  if (!keys.length) return 0;
  const next = new Set(bulkSelected);
  for (const k of keys) next.add(k);
  useUi.setState({ bulkSelected: next, bulkMode: true, bulkAnchor: keys[keys.length - 1] });
  return keys.length;
}

/** What a key on a focused row does to the selection: Space toggles the
 * row, Shift+↑/↓ extends the run. Null for any other key (or modifiers).
 * Pure. */
export function selectKey(e: ModKeys & { key: string }): "toggle" | "up" | "down" | null {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  if (e.key === " " && !e.shiftKey) return "toggle";
  if (e.shiftKey && e.key === "ArrowUp") return "up";
  if (e.shiftKey && e.key === "ArrowDown") return "down";
  return null;
}

/** The selectable row a key landed on: the focused row itself, never a
 * control inside it (a chip's Space presses the chip). */
function keyRow(list: Element, target: EventTarget | null): HTMLElement | null {
  const el = target as HTMLElement | null;
  if (!el || typeof el.matches !== "function" || !list.contains(el)) return null;
  return el.matches(SELECTABLE_ROW) ? el : null;
}

/** Space / Shift+↑/↓ on a focused row (./SidebarRow leaves both keys to the
 * list). Returns whether the key was taken. */
export function selectionRowKey(list: Element, target: EventTarget | null, e: ModKeys & { key: string }): boolean {
  const k = selectKey(e);
  if (!k) return false;
  const row = keyRow(list, target);
  if (!row) return false;
  const title = row.getAttribute("data-title") || "";
  if (!title) return false;
  const ui = useUi.getState();
  if (k === "toggle") {
    ui.toggleBulk(title);
    return true;
  }
  // The run starts at this row: it is picked first if it was not.
  if (!ui.bulkSelected.has(title)) ui.toggleBulk(title);
  else if (ui.bulkAnchor !== title) useUi.setState({ bulkAnchor: title });
  const rows = Array.from(list.querySelectorAll<HTMLElement>("li.inst[tabindex]"));
  const at = rows.indexOf(row);
  const step = k === "up" ? -1 : 1;
  let next: HTMLElement | undefined;
  for (let i = at + step; i >= 0 && i < rows.length; i += step)
    if (rows[i].matches(SELECTABLE_ROW)) {
      next = rows[i];
      break;
    }
  if (!next) return true;
  const to = next.getAttribute("data-title") || "";
  if (to) useUi.getState().pickRow(to, true);
  next.focus();
  return true;
}

/** `#instance-list`'s onKeyDown: Ctrl+A (⌘+A) selects every row, instead of
 * the page's text; Space and Shift+↑/↓ on a focused row select from the
 * keyboard (`selectionRowKey`). Not in a text field (a rename keeps its own
 * Ctrl+A). */
export function selectionKeyDown(e: ReactKeyboardEvent<HTMLElement>): void {
  if (!isEditingTarget(e.target as Element) && isDeleteKey(e) && useUi.getState().bulkSelected.size > 0) {
    e.preventDefault();
    e.stopPropagation();
    pressDeleteMany();
    return;
  }
  if (!isEditingTarget(e.target as Element) && selectionRowKey(e.currentTarget, e.target, e)) {
    e.preventDefault();
    e.stopPropagation();
    return;
  }
  if (e.key !== "a" && e.key !== "A") return;
  if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
  if (isEditingTarget(e.target as Element)) return;
  if (selectAllRows(e.currentTarget) > 0) {
    e.preventDefault();
    e.stopPropagation();
  }
}

/** The handlers `#instance-list` spreads. */
export const selectionListProps = {
  onClickCapture: selectionClickCapture,
  onMouseDownCapture: selectionMouseDownCapture,
  onKeyDown: selectionKeyDown,
};
