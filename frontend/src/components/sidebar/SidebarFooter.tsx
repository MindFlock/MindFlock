/** The sidebar's footer (SPEC §5.2): Recently closed · Favorites (icons with
 * tooltips) · the Finish setting up chip (until done or dismissed) ·
 * Customize, on one calm line. No ? here: Help is the upper bar's ? between
 * ⋯ and the gear, one Help in one place (SPEC §5.7, OD-61). Above it, while they apply: the
 * doctor's "setup issues" line and the view picker. */

import type { ReactNode } from "react";
import { Icon } from "../../icons";
import { useUi } from "../../state/store";
import { btnClass } from "../ui/Button";
import { Tooltip } from "../ui/Tooltip";
import { FooterCustomize } from "./FooterCustomize";

export interface SidebarFooterProps {
  /** Sessions in Recently closed (0 hides the button). */
  closedCount: number;
  /** Starred sessions (0 hides the button). */
  favCount: number;
  /** The Finish setting up chip, while any required step is left. */
  setupChip?: ReactNode;
  /** Lines above the footer row: the doctor's warning, the view picker. */
  children?: ReactNode;
}

/** The tooltip words of the two icon buttons. */
export const RECENT_TIP = "Recently closed: reopen a session or clear what it left (Ctrl+Shift+T reopens the last)";
/** The Recently closed button's word and count, so it is found without
 * knowing the icon (first-time judge, finding 2): "Closed 2". */
export const RECENT_WORD = "Closed";
export function recentLabel(n: number): string {
  return "Recently closed: " + n + (n === 1 ? " session" : " sessions");
}
export const FAVORITES_TIP = "Favorites: the sessions you starred";

export function SidebarFooter({ closedCount, favCount, setupChip, children }: SidebarFooterProps) {
  const openDialogFor = useUi((s) => s.openDialogFor);
  return (
    <footer id="sidebar-footer">
      {children}
      <div className="foot-row foot-tools">
        {closedCount > 0 && (
          <Tooltip label={RECENT_TIP} kbd="Ctrl+Shift+T">
            <button
              type="button"
              id="recent-btn"
              className={btnClass("ghost", "sm") + " foot-icon foot-closed"}
              aria-label={recentLabel(closedCount)}
              onClick={() => openDialogFor("recent")}
            >
              <Icon name="restart" size={14} />
              <span className="foot-closed-word">{RECENT_WORD}</span>
              <span className="foot-closed-n">{closedCount}</span>
            </button>
          </Tooltip>
        )}
        {favCount > 0 && (
          <Tooltip label={FAVORITES_TIP}>
            <button
              type="button"
              id="favorites-btn"
              className={btnClass("ghost", "sm") + " foot-icon"}
              aria-label="Favorites"
              onClick={() => openDialogFor("favorites")}
            >
              <Icon name="pin" size={14} />
            </button>
          </Tooltip>
        )}
        {setupChip ? <span className="setup-chip-slot">{setupChip}</span> : null}
        <span className="foot-spacer" />
        <FooterCustomize />
      </div>
    </footer>
  );
}
