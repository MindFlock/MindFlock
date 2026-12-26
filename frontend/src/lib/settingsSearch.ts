/** Landing on one setting (SPEC §9.1, §9.2): open Settings where the row
 * is, then bring the row itself forward — its More options fold opened, a
 * 3 s tint, its control focused (ui/Card `revealRow`).
 *
 * A row's id is its registry id (`group.field`), which has a dot in it, so
 * rows are found by id, never by a CSS selector. The row is drawn after the
 * section mounts (and after its data arrives), so landing looks for it a
 * few times before giving up quietly. */

import { revealRow } from "../components/ui/Card";
import { openSettings, type SettingsScreen } from "./openSettings";

/** How long landing waits for a row to be drawn: tries × gap ≈ 2 s. */
const TRIES = 50;
const GAP_MS = 40;

/** Bring the row `id` forward once it is on the page; true from the first
 * look when it already is. Gives up quietly after ~2 s. */
export function landOnRow(id: string, opts: { focus?: boolean } = {}): void {
  if (typeof document === "undefined" || !id) return;
  let tries = 0;
  const look = () => {
    if (revealRow(id, opts)) return;
    if (++tries < TRIES) setTimeout(look, GAP_MS);
  };
  setTimeout(look, 0);
}

/** Open Settings on `section` and land on its row `id`. */
export function openSettingRow(section: SettingsScreen, id: string, opts: { focus?: boolean } = {}): void {
  openSettings(section);
  landOnRow(id, opts);
}
