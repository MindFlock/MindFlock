/** What of Projects every start needs: its tab in the lower bar (where
 * Reports was: after Terminals ▾, outside the loop's arrows), its middle
 * ("All 7 · Numbers": the list, and Numbers, which is what Reports was) and
 * the slot the app mounts.
 *
 * The page is in the app's own chunk, not a lazy one: the list draws in the
 * first frame from its cache (./projectsApi), so a chunk to fetch first would
 * be the slowest part of opening it. */

import { useUi } from "../../state/store";
import { Icon } from "../../icons";
import { Tooltip } from "../ui/Tooltip";
import { FOLD, registerBarItem, type BarContext, type BarItemProps } from "../bars/registry";
import type { MenuItem } from "../ui/Menu";
import { openReports } from "../reports/address";
import { openProjects } from "./address";
import { useHiddenProjects } from "./pendingDelete";
import { cachedList, useProjectsList } from "./projectsApi";
import { ProjectsPage } from "./ProjectsPage";

export function ProjectsSlot() {
  return <ProjectsPage />;
}

/** Projects or its Numbers tab is the view. */
function onProjects(view: string): boolean {
  return view === "projects" || view === "reports";
}

// ---- the lower bar's Projects (after Terminals ▾) ----------------------------------------

export function ProjectsBarTab({ ctx, folded }: BarItemProps) {
  const on = onProjects(ctx.view) && !useUi((s) => s.openDialog === "intake");
  const iconOnly = folded === "short";
  return (
    <Tooltip label="Projects: which piece of work is slipping, and why">
      <button
        type="button"
        id="view-projects-btn"
        className={"lb-tab pj-bar-tab" + (on ? " is-on" : "")}
        aria-current={on ? "page" : undefined}
        aria-label={iconOnly ? "Projects" : undefined}
        data-view="projects"
        onClick={() => openProjects({ id: "" })}>
        <Icon name="flock" size={14} />
        {!iconOnly && <span className="lb-label">Projects</span>}
      </button>
    </Tooltip>
  );
}

registerBarItem({
  id: "lower.projects",
  bar: "lower",
  zone: "left",
  order: 11,
  label: "Projects",
  render: ProjectsBarTab,
  foldAs: { step: FOLD.viewLabels, to: "short" },
});

// ---- Numbers' middle: All 7 · Numbers (the way back to the list) ---------------------------
// Under Projects nothing shows here: a lone "All" said nothing, and Numbers
// is a quiet button in the list's head (ProjectsList).

export function ProjectsPagesItem({ ctx }: BarItemProps) {
  const list = useProjectsList().data;
  const hidden = useHiddenProjects();
  const n = (list?.projects || []).filter((r) => !hidden.has(r.id)).length;
  const all = ctx.view === "projects";
  return (
    <span className="lb-views" id="lb-projects-pages">
      <button type="button" className={"mf-bar-btn" + (all ? " is-active" : "")} id="lb-projects-all" aria-current={all ? "page" : undefined} onClick={() => openProjects({ id: "" })}>
        All
        {n > 0 && <span className="lb-n">{n}</span>}
      </button>
      <button type="button" className={"mf-bar-btn" + (ctx.view === "reports" ? " is-active" : "")} id="lb-projects-numbers" aria-current={ctx.view === "reports" ? "page" : undefined} onClick={() => openReports()}>
        Numbers
      </button>
    </span>
  );
}

function pagesMenuEntry(ctx: BarContext): MenuItem {
  const n = cachedList()?.projects.length || 0;
  return {
    id: "projects.pages",
    label: "Projects",
    icon: "flock",
    detail: ctx.view === "reports" ? "Numbers" : "All",
    submenu: [
      { id: "projects.pages.all", label: n ? `All ${n}` : "All", checked: ctx.view === "projects", onSelect: () => openProjects({ id: "" }) },
      { id: "projects.pages.numbers", label: "Numbers", checked: ctx.view === "reports", onSelect: () => openReports() },
    ],
  };
}

registerBarItem({
  id: "lower.projects.pages",
  bar: "lower",
  zone: "middle",
  order: 10,
  label: "All projects or Numbers",
  view: ["reports"],
  render: ProjectsPagesItem,
  foldAs: { step: FOLD.lowerMiddle, to: "menu" },
  menuEntry: pagesMenuEntry,
});
