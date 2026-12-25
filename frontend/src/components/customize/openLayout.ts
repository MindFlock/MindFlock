/** Open Settings › Appearance › Layout on one of its cards: what every
 * "Customize…" in the app does (the sidebar footer, the palette, a bar's
 * right-click, the old Customize window's door; SPEC §5.1, §9.3, T-070).
 * A leaf module, so the bars can import it without pulling in the editors. */

import { openSettings } from "../../lib/openSettings";
import { revealInSettings } from "../palette/settingsSearch";

/** The Layout cards' deep-link ids (search lands on them too). */
export const LAYOUT_CARD_IDS = {
  sidebar: "appearance-layout-sidebar",
  pane: "appearance-layout-tile",
  bars: "appearance-layout-bars",
} as const;

export type LayoutCard = keyof typeof LAYOUT_CARD_IDS;

export function openLayout(card: LayoutCard = "sidebar"): void {
  openSettings("appearance");
  revealInSettings("#" + LAYOUT_CARD_IDS[card]);
}
