/** Projects' list (w200): "how is X doing?" at a glance. MindFlock sorts
 * the work into projects by itself (core.projects `derive`); nothing here
 * asks the person to sort. One row a project, every word the server's
 * (core.project_rows, the same words Home and the phone say):
 *
 *   • acme-web: theme toggle  needs you: 1            2 sessions   3 h ago
 *     2 working · nothing merged yet
 *     ✓ built  ● checking  merged  shipped              reports to Dana
 *
 * The dot and "needs you: N" only when something needs the person; the
 * numbers plus "Not in a project: N" add up to the nav's Needs you.
 * Needing you first, then working, then idle, then done. A project done
 * more than a day ago folds under "Done earlier", an idle one with no
 * change for a week under "Quiet"; each opens on a press. */

import { useState } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { openHomeNew } from "../home/homeOpen";
import { openHash, openProjects } from "./address";
import { openReports } from "../reports/address";
import { andList, sessionsWords, touchedWords } from "./projectWords";
import { TicketStart } from "./TicketStart";
import { type ListRow, type ProjectsList as ListData, type Step } from "./projectsApi";

/** The four steps to done: done ones ticked, the current one a filled dot
 * and its -ing word from the server ("merging"), the rest grey. Read apart
 * without a legend, the same on the list, the page and the phone. */
export function Steps({ steps }: { steps: readonly Step[] | undefined }) {
  if (!steps || !steps.length) return null;
  const now = steps.find((s) => s.state === "now");
  return (
    <span className="pj-steps" role="img" aria-label={now ? `Now: ${now.label}` : "Every step done"}>
      {steps.map((s) => (
        <span key={s.key} className={"pj-step is-" + s.state} aria-hidden="true">
          {s.state === "done" && <Icon name="check" size={12} />}
          {s.state === "now" && <span className="pj-step-dot" />}
          {s.label}
          {s.note && <span className="pj-step-note">({s.note})</span>}
        </span>
      ))}
    </span>
  );
}

/** A project's mark: a dot only when it needs the person; an empty place
 * otherwise, so the names line up. */
export function StateMark({ needs }: { needs: number | undefined }) {
  return <span className={"pj-mark" + (needs ? " is-you" : "")} aria-hidden="true" />;
}

/** "needs you: 2", opening the oldest of its cards; nothing at 0. */
export function NeedsYou({ row, n: counted }: { row: Pick<ListRow, "needs_you" | "needs_you_hash" | "name">; n?: number }) {
  const n = counted ?? (row.needs_you || 0);
  if (!n) return null;
  return (
    <button
      type="button"
      className={btnClass("quiet", "sm") + " pj-needs"}
      aria-label={`${row.name} needs you: ${n}`}
      onClick={(e) => {
        e.stopPropagation();
        openHash(row.needs_you_hash || "#needs-you");
      }}>
      needs you: {n}
    </button>
  );
}

export function ProjectRow({ row }: { row: ListRow }) {
  const open = () => openProjects({ id: row.id });
  const touched = touchedWords(row);
  const status = row.status || row.state?.label || "";
  const n = row.needs_you || 0;
  // The whole row opens the project: the name's button stretches over it
  // (projects.css); "needs you" sits above it and opens the cards. The
  // sessions and the time are fixed columns, so nothing shifts row to row.
  return (
    <li className="pj-row" data-project={row.id} data-group={row.group || "idle"}>
      <span className="pj-row-a">
        <StateMark needs={n} />
        <button type="button" className="pj-row-main" onClick={open} aria-label={`${row.name}: ${status}`}>
          <span className="pj-name">{row.name}</span>
        </button>
        <NeedsYou row={row} n={n} />
        <span className="pj-grow" />
        {row.sessions !== undefined && <span className="pj-quiet pj-n">{sessionsWords(row.sessions)}</span>}
        <span className="pj-quiet pj-when">{touched}</span>
      </span>
      <span className="pj-row-b">{status}</span>
      <span className="pj-row-c">
        <Steps steps={row.steps} />
        {row.reports_to && row.reports_to.length > 0 && <span className="pj-quiet pj-reports">reports to {andList(row.reports_to)}</span>}
      </span>
    </li>
  );
}

function Fold({ label, rows }: { label: string; rows: readonly ListRow[] }) {
  const [open, setOpen] = useState(false);
  if (!rows.length) return null;
  return (
    <section className="pj-fold" aria-label={label}>
      <button type="button" className={btnClass("quiet", "sm") + " pj-fold-head"} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={open ? "chev-d" : "chev-r"} size={12} />
        {label} · {rows.length}
      </button>
      {open && (
        <ul className="pj-rows" aria-label={label}>
          {rows.map((r) => (
            <ProjectRow key={r.id} row={r} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** The foot when some facts are old: "As of 3 h ago (mac-mini is off)". */
export function AsOf({ quiet, words }: { quiet: string[]; words: string }) {
  if (!quiet.length) return null;
  return (
    <p className="pj-asof">
      As of {words} ({quiet.join(", ")} {quiet.length === 1 ? "is" : "are"} off).
    </p>
  );
}

/** What needs the person outside every project, so the list's numbers add
 * up to the nav's: "Not in a project: needs you: 2", opening Needs you. */
function NotInAProject({ n }: { n: number }) {
  if (!n) return null;
  return (
    <li className="pj-row pj-row-away">
      <span className="pj-row-a">
        <StateMark needs={n} />
        <button type="button" className="pj-row-main" onClick={() => openHash("#needs-you")} aria-label={`Not in a project: needs you: ${n}`}>
          <span className="pj-name">Not in a project</span>
        </button>
        <span className="pj-needs-n">needs you: {n}</span>
      </span>
    </li>
  );
}

export function ProjectsList({ data }: { data: ListData | undefined }) {
  if (!data) {
    // The first start ever, before the server answers: the frame, no table.
    return (
      <div className="pj-col">
        <h1 className="pj-title">Projects</h1>
        <p className="pj-quiet pj-loading">Reading your projects…</p>
      </div>
    );
  }
  const rows = data.projects;
  if (!rows.length) return <NoProjects />;
  const shown = rows.filter((r) => !r.folded);
  const quiet = rows.filter((r) => r.folded && r.group !== "done");
  const done = rows.filter((r) => r.folded && r.group === "done");
  // The rows plus this add up to the nav's Needs you number.
  const away = data.not_in_project || 0;
  return (
    <div className="pj-col">
      <div className="pj-head">
        <h1 className="pj-title">Projects</h1>
        <span className="pj-grow" />
        <button type="button" className={btnClass("quiet", "sm")} onClick={() => openReports()} title="Merged, sent back and time, over every project">
          Numbers
        </button>
        <TicketStart />
      </div>
      {shown.length > 0 || away > 0 ? (
        <ul className="pj-rows" aria-label="Projects">
          {shown.map((r) => (
            <ProjectRow key={r.id} row={r} />
          ))}
          <NotInAProject n={away} />
        </ul>
      ) : (
        <p className="pj-quiet">Nothing is going on right now.</p>
      )}
      <Fold label="Quiet" rows={quiet} />
      <Fold label="Done earlier" rows={done} />
      <AsOf quiet={data.devices_quiet} words={ageFoot(data.oldest_fact_age_s)} />
    </div>
  );
}

function ageFoot(s: number): string {
  if (s < 3600) return `${Math.max(1, Math.floor(s / 60))} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

function NoProjects() {
  return (
    <div className="pj-col pj-none">
      <h1 className="pj-title">Projects</h1>
      <p>Projects appear here by themselves as soon as you start work.</p>
      <button type="button" className={btnClass("primary", "md")} onClick={() => openHomeNew()}>
        <Icon name="plus" size={14} />
        Start work
      </button>
      <TicketStart />
    </div>
  );
}
