/** The rail's tick boxes (SPEC §5.2.1): one on every session row, in the
 * gutter left of its status icon, and one on each computer's header.
 *
 * A row's box is drawn while the row is hovered or has keyboard focus, on a
 * touch screen, and on every row as soon as anything is selected; the gutter
 * is always there, so nothing moves when the boxes show. A click ticks or
 * unticks; Shift+click ticks the run from the last one ticked (the store's
 * pickRow); with something ticked, a plain click on another row's box adds
 * it. A lead's box ticks it with all its workers (folded or not), and shows
 * a dash while only some of them are ticked; a header's box does the same
 * for every session of that computer. Ctrl/⌘-click on a row (./Selection)
 * still picks that one row only, a lead without its workers.
 *
 * The keyboard: Space on a focused row ticks it, Shift+↑/↓ extends the run
 * (./Selection). The box itself takes no Tab stop; the row is the stop. */

import { useUi } from "../../state/store";

export type PickState = "on" | "off" | "some";

/** Whether `titles` are all, some or none of `picked`. Pure. */
export function pickStateOf(picked: ReadonlySet<string>, titles: readonly string[]): PickState {
  let n = 0;
  for (const t of titles) if (picked.has(t)) n += 1;
  if (!titles.length || n === 0) return "off";
  return n === titles.length ? "on" : "some";
}

/** The selection after a press on a box for `group` (a row: itself; a lead:
 * itself and its workers; a header: its sessions): all of them go when all
 * were ticked, else all of them are ticked. Pure. */
export function toggledGroup(picked: ReadonlySet<string>, group: readonly string[]): Set<string> {
  const next = new Set(picked);
  const all = pickStateOf(picked, group) === "on";
  for (const t of group) {
    if (all) next.delete(t);
    else next.add(t);
  }
  return next;
}

/** A press on a row's box. `group` is the row and, for a lead, its workers.
 * Shift: the run from the last tick to this row (pickRow), then the group. */
export function pressPick(title: string, group: readonly string[], shift = false): void {
  const ui = useUi.getState();
  if (shift && ui.bulkAnchor && ui.bulkAnchor !== title && ui.bulkSelected.size) {
    ui.pickRow(title, true);
    if (group.length > 1) useUi.getState().setBulk(group.slice(), true);
    return;
  }
  const next = toggledGroup(ui.bulkSelected, group.length ? group : [title]);
  useUi.setState({ bulkSelected: next, bulkAnchor: title, bulkMode: next.size > 0 || ui.bulkMode });
}

/** A press on a header's box: every session in it ticked, or all let go. */
export function pressGroup(titles: readonly string[]): void {
  if (!titles.length) return;
  const ui = useUi.getState();
  const next = toggledGroup(ui.bulkSelected, titles);
  useUi.setState({ bulkSelected: next, bulkAnchor: titles[titles.length - 1], bulkMode: next.size > 0 || ui.bulkMode });
}

/** The box's name: "Select api-auth", "Select orchestrator and its 3
 * workers", "Unselect …" while all of them are ticked. Pure. */
export function pickLabelOf(name: string, workers: number, state: PickState): string {
  const what = workers ? name + " and its " + workers + (workers === 1 ? " worker" : " workers") : name;
  return (state === "on" ? "Unselect " : "Select ") + what;
}
