/** What of Reports every start needs: its tab in the lower bar, the old
 * dialogs' commands, and the slot the app mounts. The page itself
 * (./ReportsPage) comes with the pages that load on first open
 * (lazyPages.ts, SPEC §16). */

import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { moveCommand } from "../../extensions/host";
import { usePagesChunk } from "../../lib/pagesChunk";
import { Tooltip } from "../ui/Tooltip";
import { FOLD, registerBarItem, type BarItemProps } from "../bars/registry";
import { openReports } from "./address";

/** The Reports view: the page, the moment its chunk is in. */
export function ReportsSlot() {
  const pages = usePagesChunk(true);
  if (!pages) return null; // on its way (lib/pagesChunk)
  const { ReportsPage } = pages;
  return <ReportsPage />;
}

// ---- the lower bar's Reports (after Terminals ▾, outside the loop) ------------------

export function ReportsBarTab({ ctx, folded }: BarItemProps) {
  const on = ctx.view === "reports" && !useUi((s) => s.openDialog === "intake");
  const iconOnly = folded === "short";
  return (
    <Tooltip label="Reports: how the work and each project are doing">
      <button
        type="button"
        id="view-reports-btn"
        className={"lb-tab rpt-bar-tab" + (on ? " is-on" : "")}
        aria-current={on ? "page" : undefined}
        aria-label={iconOnly ? "Reports" : undefined}
        data-view="reports"
        onClick={() => openReports()}
      >
        <Icon name="queue" size={14} />
        {!iconOnly && <span className="lb-label">Reports</span>}
      </button>
    </Tooltip>
  );
}

registerBarItem({
  id: "lower.reports",
  bar: "lower",
  zone: "left",
  order: 11,
  label: "Reports",
  render: ReportsBarTab,
  foldAs: { step: FOLD.viewLabels, to: "short" },
});

// ---- the old doors ------------------------------------------------------------------

// The Workflow and Usage Optimizer dialogs live here now: their commands
// (the extensions' sidebar bars, palette rows, voice) open the tabs. Their
// "as a window" commands still open the old panes.
moveCommand("workflow.open", () => openReports("work"));
moveCommand("optimizer.open", () => openReports("usage"));
