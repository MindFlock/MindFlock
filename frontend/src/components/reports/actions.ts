/** The palette's (and so the top box's) Reports rows (SPEC §5.8's door
 * "reports", "sent back", "how is acme-api doing"). Apart from the page so
 * the palette's catalog imports only this. */

import { queryClient } from "../../state/queries";
import type { PaletteAction } from "../palette/paletteRank";
import { openReports } from "./address";
import { PROJECTS_KEY } from "./reportsData";
import type { ProjectsAnswer } from "./reportsModel";

/** The palette's (and so the top box's) Reports rows: the page, each tab,
 * and "How is <project> doing" for each project already counted. */
export function reportsActions(): PaletteAction[] {
  const acts: PaletteAction[] = [
    { label: "Reports", keywords: "reports stats statistics how is it going doing dashboard numbers report", run: () => openReports() },
    { label: "Reports: Projects", keywords: "reports projects repos repositories checks main merges health how is doing", run: () => openReports("projects") },
    { label: "Reports: Work", keywords: "reports work workflow optimizer where time goes time to commit bottlenecks phases", run: () => openReports("work") },
    { label: "Reports: Sent back", keywords: "reports sent back rework rejected returned send back verdicts", run: () => openReports("sent-back") },
    { label: "Reports: Usage", keywords: "reports usage optimizer plan capacity window weekly cap am i using my plan well history cost", run: () => openReports("usage") },
    { label: "Reports: Couldn't do", keywords: "reports couldnt could not do failed counts reasons", run: () => openReports("couldnt-do") },
  ];
  const known = queryClient.getQueryData<ProjectsAnswer>(PROJECTS_KEY);
  for (const p of known?.projects || [])
    acts.push({ label: "How is " + p.name + " doing", keywords: "reports project how doing " + p.name, run: () => openReports("work", { project: p.name }) });
  return acts;
}
