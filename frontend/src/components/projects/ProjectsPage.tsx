/** Projects (PROJECTS-DESIGN §3): the main view `projects`, `#projects…`
 * (./address). The list, or one project's page; on a wide window the page
 * has the projects down its left, where the session list sat (the body
 * class `projects-rail`, as Needs you does), and on a narrow one a
 * "‹ Projects" line instead. The list sits alone in its column. Tell opens over the page (./TellDialog). */

import { useEffect, useRef } from "react";
import { Icon } from "../../icons";
import { useUi } from "../../state/store";
import { btnClass } from "../ui/Button";
import { openProjects, useProjectsAt } from "./address";
import { useHiddenProjects } from "./pendingDelete";
import { useProjectPage, useProjectsList, errorWords, type ListRow } from "./projectsApi";
import { ProjectsList, StateMark } from "./ProjectsList";
import { ProjectView } from "./ProjectView";
import { TellDialog } from "./TellDialog";
import "./projects.css";

/** The rail, for switching: names only, one line each, the dot and the
 * number when it needs the person. The status sentence is on the list and
 * in the page's header. */
function Rail({ rows, on }: { rows: readonly ListRow[]; on: string }) {
  return (
    <nav className="pj-rail" aria-label="Projects">
      <button type="button" className={btnClass("quiet", "sm") + " pj-rail-head"} onClick={() => openProjects({ id: "" })}>
        <Icon name="chev-l" size={12} />
        All projects
      </button>
      <ul>
        {rows.filter((r) => !r.folded || r.id === on).map((r) => {
          const n = r.needs_you || 0;
          return (
            <li key={r.id}>
              <button
                type="button"
                className={"pj-rail-row" + (r.id === on ? " is-on" : "")}
                aria-current={r.id === on ? "page" : undefined}
                aria-label={n ? `${r.name}: needs you: ${n}` : r.name}
                title={r.status || r.state?.label || r.name}
                onClick={() => openProjects({ id: r.id })}>
                <StateMark needs={n} />
                <span className="pj-rail-name">{r.name}</span>
                {n > 0 && <span className="pj-rail-n">{n}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function OnePage({ id, rows }: { id: string; rows: readonly ListRow[] }) {
  const p = useProjectPage(id);
  const tell = useProjectsAt((s) => s.tell);
  if (p.gone)
    return (
      <div className="pj-col">
        <p>
          <em className="pj-unknown">That project is gone: it was deleted, here or on another computer.</em>
        </p>
        <button type="button" className={btnClass("secondary", "sm")} onClick={() => openProjects({ id: "" })}>
          Back to Projects
        </button>
      </div>
    );
  if (!p.data) {
    const row = rows.find((r) => r.id === id);
    return (
      <div className="pj-page">
        <header className="pj-page-head">
          <h1 className="pj-page-title">{row?.name || "Project"}</h1>
        </header>
        <p className="pj-quiet">{p.error ? errorWords(p.error, "Couldn't read this project.") : "Reading…"}</p>
      </div>
    );
  }
  return (
    <>
      <ProjectView key={p.data.id} page={p.data} projects={rows} />
      {tell !== null && <TellDialog page={p.data} person={tell} />}
    </>
  );
}

export function ProjectsPage() {
  const id = useProjectsAt((s) => s.id);
  const list = useProjectsList();
  const hidden = useHiddenProjects();
  const narrow = useUi((s) => s.narrow);
  const data = list.data && hidden.size ? { ...list.data, projects: list.data.projects.filter((r) => !hidden.has(r.id)) } : list.data;
  const rows = data?.projects || [];
  const rail = !!id && !narrow;
  // Another project (or the list) starts at its top.
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = 0;
  }, [id]);
  // Projects has one side column, like Needs you: on a wide window the
  // session list steps aside while the view shows (its own state untouched).
  useEffect(() => {
    document.body.classList.toggle("projects-rail", !narrow);
    const t = setTimeout(() => window.dispatchEvent(new Event("resize")), 60);
    return () => {
      clearTimeout(t);
      document.body.classList.remove("projects-rail");
    };
  }, [narrow]);
  // A deleted project's page goes back to the list.
  useEffect(() => {
    if (id && hidden.has(id)) openProjects({ id: "" });
  }, [id, hidden]);
  return (
    <main id="projects-page" className={"pj-view" + (rail ? " has-rail" : "")} aria-label="Projects" data-at={id ? "project" : "list"}>
      {rail && <Rail rows={rows} on={id} />}
      <div className="pj-scroll" ref={scroller}>
        {id ? (
          <>
            {narrow && (
              <button type="button" className={btnClass("quiet", "sm") + " pj-back"} onClick={() => openProjects({ id: "" })}>
                <Icon name="chev-l" size={12} />
                Projects
              </button>
            )}
            <OnePage id={id} rows={rows} />
          </>
        ) : (
          <ProjectsList data={data} />
        )}
      </div>
    </main>
  );
}
