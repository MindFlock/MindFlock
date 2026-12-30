/** Picking groups of rows at once (SPEC §5.2.1). The rail draws no tick
 * boxes: a row is picked by the row itself (./Selection: ⌘/Ctrl+click,
 * Shift+click, ⌘/Ctrl+A, Space, Shift+↑/↓; once something is picked a
 * plain click adds or removes a row) and a picked row is highlighted
 * (SidebarRow.css .bulk-picked). What only a box could do keeps a menu row:
 *
 *   a lead with its workers   the row's ⋯ › "Select with its 3 workers"
 *   every session of a computer  the header's ⋯ › "Select its 5 sessions"
 *   starting on a touch screen  the row's ⋯ › "Select" (then a tap adds)
 *
 * Each says "Unselect …" while all of its sessions are picked. */

import { useUi } from "../../state/store";

export type PickState = "on" | "off" | "some";

/** Whether `titles` are all, some or none of `picked`. Pure. */
export function pickStateOf(picked: ReadonlySet<string>, titles: readonly string[]): PickState {
  let n = 0;
  for (const t of titles) if (picked.has(t)) n += 1;
  if (!titles.length || n === 0) return "off";
  return n === titles.length ? "on" : "some";
}

/** The selection after picking `group` (a lead and its workers; a
 * computer's sessions): all of them go when all were picked, else all of
 * them are picked. Pure. */
export function toggledGroup(picked: ReadonlySet<string>, group: readonly string[]): Set<string> {
  const next = new Set(picked);
  const all = pickStateOf(picked, group) === "on";
  for (const t of group) {
    if (all) next.delete(t);
    else next.add(t);
  }
  return next;
}

/** Pick (or let go) a whole group, and turn select mode on. The last of
 * them is where a Shift+click's run starts. */
export function pressGroup(titles: readonly string[]): void {
  if (!titles.length) return;
  const ui = useUi.getState();
  const next = toggledGroup(ui.bulkSelected, titles);
  useUi.setState({ bulkSelected: next, bulkAnchor: titles[titles.length - 1], bulkMode: next.size > 0 || ui.bulkMode });
}

/** A lead's ⋯ row: "Select with its 3 workers", "Unselect …" while all of
 * them are picked. Pure. */
export function familyLabelOf(workers: number, state: PickState): string {
  return (state === "on" ? "Unselect" : "Select") + " with its " + workers + (workers === 1 ? " worker" : " workers");
}

/** A computer header's ⋯ row: "Select its 5 sessions", "Unselect …" while
 * all of them are picked. Pure. */
export function groupLabelOf(n: number, state: PickState): string {
  return (state === "on" ? "Unselect" : "Select") + " its " + n + (n === 1 ? " session" : " sessions");
}
