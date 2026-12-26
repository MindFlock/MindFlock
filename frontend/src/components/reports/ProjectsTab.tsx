/** Reports › Projects (opens first; SPEC §5.8): one row per project —
 * checks on main now · open PRs with failing checks · last merge · merged
 * this week · sent back · median time to commit · Verify results ·
 * Couldn't do — then "Merged, by week" per project. A row opens Work
 * narrowed to that project. Numbers that need GitHub say so in place
 * ("Connect GitHub to see checks"). GET /api/reports/projects
 * (core/project_stats.py). */

import { useEffect } from "react";
import { Empty } from "../ui/Empty";
import { Loading } from "../ui/Loading";
import { Icon } from "../../icons";
import { openReports } from "./address";
import { Columns } from "./charts";
import { checksCell, fmtDate, fmtDur, lastMergeCell, prsFailingCell, projectsCsv, sentBackCell, verifyCell, type ProjectRow, type ProjectsAnswer } from "./reportsModel";
import { setReportCsv, useProjects } from "./reportsData";

const WEEK_S = 7 * 86400;

export function ProjectsTab() {
  const q = useProjects();
  const data = q.data;
  useEffect(() => {
    if (data) setReportCsv("projects", "projects", projectsCsv(data.projects || []));
  }, [data]);
  if (!data && q.isLoading) return <Loading line="Counting each project…" />;
  if (!data) return <Empty title="Couldn't load the projects" line={(q.error as Error)?.message || ""} action={{ label: "Try again", onClick: () => void q.refetch() }} />;
  return (
    <div className="rpt-tab" id="reports-projects">
      <ProjectsBody data={data} open={(name) => openReports("work", { project: name })} />
    </div>
  );
}

/** The table and the weekly cards for one answer (pure, for the test). */
export function ProjectsBody({ data, open }: { data: ProjectsAnswer; open(name: string): void }) {
  const rows = data.projects || [];
  if (!rows.length)
    return <Empty icon="folder" title="No projects yet" line="A project shows here once a session has worked in it: its checks, merges, what you sent back and how long work takes to commit." />;
  return (
    <>
      <section className="rpt-card rpt-flush">
        <table className="rpt-table rpt-projects">
          <thead>
            <tr>
              <th>Project</th>
              <th>Checks on main</th>
              <th className="num">Open PRs with failing checks</th>
              <th>Last merge</th>
              <th className="num">Merged this week</th>
              <th className="num">Sent back</th>
              <th className="num">Median time to commit</th>
              <th>Verify results</th>
              <th className="num">Couldn't do</th>
              <th aria-hidden="true" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <ProjectRowView key={r.name} r={r} now={data.now} open={open} />
            ))}
          </tbody>
        </table>
      </section>
      <div className="rpt-h-row">
        <h2 className="rpt-h">Merged, by week</h2>
        <span className="rpt-muted">{"the last " + (data.weeks || 8) + " weeks"}</span>
      </div>
      <div className="rpt-weeks">
        {rows.map((r) => (
          <MergedCard key={r.name} r={r} now={data.now} />
        ))}
      </div>
      <p className="rpt-foot">
        A row opens that project in Work. Checks, pull requests and merge numbers come from GitHub when it is connected; everything else is counted by MindFlock on each of your computers
        {data.devices && data.devices.length > 1 ? " (" + data.devices.join(", ") + ")" : ""}.
      </p>
    </>
  );
}

function ProjectRowView({ r, now, open }: { r: ProjectRow; now: number; open(name: string): void }) {
  const checks = checksCell(r);
  const verify = verifyCell(r);
  const failing = prsFailingCell(r);
  const go = () => open(r.name);
  return (
    <tr
      className="rpt-click"
      tabIndex={0}
      aria-label={"Open " + r.name + " in Work"}
      onClick={go}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          go();
        }
      }}
    >
      <td className="rpt-proj">
        <Icon name="folder" size={14} className="rpt-ic" />
        {r.name}
      </td>
      <td className={"rpt-checks is-" + (checks.tone || "plain")} title={r.checks_why || r.github.why || undefined}>
        {checks.tone === "done" && <Icon name="st-landed" size={12} />}
        {checks.tone === "danger" && <Icon name="st-failed" size={12} />}
        {checks.text}
      </td>
      <td className={"num" + (failing !== "—" && Number(failing) > 0 ? " rpt-danger" : "")}>{failing}</td>
      <td>{lastMergeCell(r, now)}</td>
      <td className="num">{r.merged_week}</td>
      <td className="num">{sentBackCell(r)}</td>
      <td className="num" title={r.p90_to_commit !== null ? "p90 " + fmtDur(r.p90_to_commit) : undefined}>
        {fmtDur(r.median_to_commit)}
      </td>
      <td>
        {verify.passed}
        {verify.failed && (
          <>
            {verify.passed && " · "}
            <span className="rpt-danger">{verify.failed}</span>
          </>
        )}
      </td>
      <td className="num">{r.couldnt_do}</td>
      <td className="rpt-chev" aria-hidden="true">
        <Icon name="chev-r" size={12} />
      </td>
    </tr>
  );
}

function MergedCard({ r, now }: { r: ProjectRow; now: number }) {
  const weeks = r.merged_weeks || [];
  const max = Math.max(1, ...weeks);
  const total = weeks.reduce((a, b) => a + b, 0);
  return (
    <section className="rpt-card rpt-week-card">
      <div className="rpt-week-head">
        <span className="rpt-proj">
          <Icon name="folder" size={14} className="rpt-ic" />
          {r.name}
        </span>
        <span className="rpt-muted">{r.merged_week + " this week · " + total + " in " + weeks.length}</span>
      </div>
      <Columns
        label={r.name + ": merged by week"}
        cols={weeks.map((n, i) => {
          const isNow = i === weeks.length - 1;
          const end = now - (weeks.length - 1 - i) * WEEK_S;
          return {
            key: String(i),
            h: n ? Math.max(6, (100 * n) / max) : 0,
            empty: !n,
            now: isNow,
            top: String(n),
            bottom: isNow ? "Now" : i === 0 ? fmtDate(end - WEEK_S) : "",
            title: (isNow ? "This week" : "Week ending " + fmtDate(end)) + ": " + n + " merged",
          };
        })}
      />
      {r.merges_from === "mindflock" && <div className="rpt-muted rpt-week-note">Merges MindFlock saw</div>}
    </section>
  );
}
