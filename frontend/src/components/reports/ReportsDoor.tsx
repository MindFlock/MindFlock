/** What of Reports (on screen: Numbers, Projects' second tab) every start
 * needs: the old dialogs' commands, and the slot the app mounts. The page itself
 * (./ReportsPage) comes with the pages that load on first open
 * (lazyPages.ts, SPEC §16). */

import { moveCommand } from "../../extensions/host";
import { usePagesChunk } from "../../lib/pagesChunk";
import { openReports } from "./address";

/** The Reports view: the page, the moment its chunk is in. */
export function ReportsSlot() {
  const pages = usePagesChunk(true);
  if (!pages) return null; // on its way (lib/pagesChunk)
  const { ReportsPage } = pages;
  return <ReportsPage />;
}

// The lower bar has no Reports tab of its own any more: Projects took its
// place (components/projects/ProjectsDoor), and this page is Projects'
// Numbers tab. Every `#reports…` link and openReports() still lands here.

// ---- the old doors ------------------------------------------------------------------

// The Workflow and Usage Optimizer dialogs live here now: their commands
// (the extensions' sidebar bars, palette rows, voice) open the tabs. Their
// "as a window" commands still open the old panes.
moveCommand("workflow.open", () => openReports("work"));
moveCommand("optimizer.open", () => openReports("usage"));
