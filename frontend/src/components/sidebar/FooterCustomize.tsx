/** Footer ⚙ Customize: the door to the Customize dialog (which bars the
 * sidebar shows — customize/SidebarBarsPicker.tsx — and what a pane's header
 * holds, its Pane header page). An icon with its tooltip, like Recently
 * closed and Favorites beside it, so the Finish setting up chip keeps its
 * words and the row holds on one line at the sidebar's default width
 * (SPEC §5.2 footer). Sits between the chip and Help. */

import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { Tooltip } from "../ui/Tooltip";

/** The tooltip's words (the button's name, Customize, is its aria-label). */
export const CUSTOMIZE_TIP = "Choose which bars the sidebar shows (Prompts, Assistant, Tickets…) and what each pane's header holds";

export function FooterCustomize() {
  const openDialogFor = useUi((s) => s.openDialogFor);
  return (
    <div id="foot-customize">
      <Tooltip label={CUSTOMIZE_TIP}>
        <button id="foot-customize-btn" type="button" className={btnClass("ghost", "sm") + " foot-icon"} aria-label="Customize" onClick={() => openDialogFor("customize")}>
          <Icon name="gear" size={14} />
        </button>
      </Tooltip>
    </div>
  );
}
