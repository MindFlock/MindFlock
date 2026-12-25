/** THE way to open Settings. The screen key is typed from the screen
 * registry (SettingsDialog's SCREENS), so a misspelled key fails tsc instead
 * of silently landing on General. Old and feature-named keys
 * (settings/screenKeys.ts) still resolve for links from outside the app;
 * inside it, name the screen. */

import type { SettingsScreen } from "../components/settings/SettingsDialog";
import { useUi } from "../state/store";

export type { SettingsScreen };

/** Where Settings opens when nothing names a screen: Connections — the
 * status of everything MindFlock talks to, and the first-hour screen (General
 * opens on budgets and sleep timers a new user can't use yet). */
export const DEFAULT_SETTINGS_SCREEN: SettingsScreen = "connections";

/** Open Settings on `screen` (a section, or one of today's screen keys:
 * it lands on the section that holds it), or — with none named (the gear
 * button, Ctrl+,) — on the place you last had open this page life (lib/
 * settingsLastScreen), else the default. A named screen is a deep link and
 * always wins. With none named while Settings is open, it closes: the gear
 * again returns to where you were (SPEC §9.1). */
export function openSettings(screen?: SettingsScreen): void {
  const ui = useUi.getState();
  if (!screen && ui.openDialog === "settings") ui.closeDialog();
  else ui.openDialogFor("settings", screen ?? null);
}

/** The Settings page's own move to a place it has already resolved against
 * its registry (SettingsPage.tsx): `<section>[/<sub>]`, `projects/<repo>` or
 * `changed`, as the URL says it. Everything else opens Settings with
 * {@link openSettings}, where a key is type-checked. */
export function showSettingsPlace(target: string): void {
  useUi.getState().openDialogFor("settings", target);
}
