/** The doors into Reports that live on other pages (SPEC §5.8):
 *
 *   HowItsDoing    the card a Settings › Projects page opens with: four
 *                  numbers for that project and "Open in Reports ›" (Work,
 *                  narrowed to it). Settings › Projects is T-060's page; it
 *                  mounts this card with the project's name.
 *   ReportsLink    one line under Needs you's History: "How much you sent
 *                  back › Reports › Sent back". */

import { fmtDur, sentBackCell, checksCell } from "./reportsModel";
import { openReports, type ReportsTab } from "./address";
import { useProjects } from "./reportsData";
import "./reports.css";

export function HowItsDoing({ project }: { project: string }) {
  const q = useProjects();
  const r = (q.data?.projects || []).find((p) => p.name === project) || null;
  const nums = r
    ? [
        { label: "Checks on main", num: checksCell(r).text },
        { label: "Merged this week", num: String(r.merged_week) },
        { label: "Sent back", num: sentBackCell(r) },
        { label: "Median time to commit", num: fmtDur(r.median_to_commit) },
      ]
    : null;
  return (
    <section className="rpt-card rpt-doing" aria-label="How it's doing">
      <div className="rpt-h-row">
        <h2 className="rpt-h">How it's doing</h2>
        <button type="button" className="linklike rpt-inline-link" style={{ marginLeft: "auto" }} onClick={() => openReports("work", { project })}>
          Open in Reports ›
        </button>
      </div>
      {nums ? (
        <div className="rpt-doing-nums">
          {nums.map((n) => (
            <div key={n.label}>
              <div className="rpt-kpi-label">{n.label}</div>
              <div className="rpt-kpi-num">{n.num}</div>
            </div>
          ))}
        </div>
      ) : (
        <p className="rpt-muted">{q.isLoading ? "Counting…" : "Nothing counted for this project yet."}</p>
      )}
    </section>
  );
}

export function ReportsLink({ tab, words, label }: { tab: ReportsTab; words: string; label: string }) {
  return (
    <p className="rpt-foot" id={"reports-door-" + tab}>
      {words + " "}
      <button type="button" className="linklike rpt-inline-link" onClick={() => openReports(tab)}>
        {label}
      </button>
    </p>
  );
}
