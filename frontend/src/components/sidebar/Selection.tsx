/** Selecting rows in the sidebar (SPEC §5.2.1, ledger S13 / K7).
 *
 * Ctrl+click (⌘+click on macOS) adds or removes a row; Shift+click selects
 * the run between it and the last one picked; Ctrl+A (⌘+A) with the list
 * focused selects every row on the list. The picks live in the store
 * (`bulkSelected`, `pickRow`); what acts on them is the selection bar (T-174,
 * today's BulkBar), Esc clears them there, and the top box's "Select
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

/** `#instance-list`'s onClickCapture: a modifier-click on any part of a row
 * selects the row, and nothing under the pointer sees the click. */
export function selectionClickCapture(e: ReactMouseEvent<HTMLElement>): void {
  const title = selectTarget(e.currentTarget, e.target, e);
  if (!title) return;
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

/** `#instance-list`'s onKeyDown: Ctrl+A (⌘+A) selects every row, instead of
 * the page's text. Not in a text field (a rename keeps its own Ctrl+A). */
export function selectionKeyDown(e: ReactKeyboardEvent<HTMLElement>): void {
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
