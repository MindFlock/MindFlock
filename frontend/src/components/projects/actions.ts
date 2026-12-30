/** The top box's Projects rows: the list, and "How is <project> going" for
 * each project on the cached list (the question people are asked). Apart
 * from the page so the palette's catalog imports only this. */

import type { PaletteAction } from "../palette/paletteRank";
import { openProjects } from "./address";
import { cachedList, LIST_KEY, type ProjectsList } from "./projectsApi";
import { queryClient } from "../../state/queries";

export function projectsActions(): PaletteAction[] {
  const acts: PaletteAction[] = [
    { label: "Projects", keywords: "projects status finish line slipping stuck how is it going who to tell", run: () => openProjects({ id: "" }) },
  ];
  const list = queryClient.getQueryData<ProjectsList>(LIST_KEY) || cachedList();
  for (const p of list?.projects || [])
    acts.push({ label: "How is " + p.name + " going", keywords: "project status how going doing " + p.name, run: () => openProjects({ id: p.id }) });
  return acts;
}
