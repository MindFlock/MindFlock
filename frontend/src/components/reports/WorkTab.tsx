/** Reports › Work: the 0.24 Workflow report, every card kept (SPEC §5.8),
 * plus a project filter.
 *
 * GET /api/reports/work?range=&project= is /api/workflow/summary narrowed
 * to one project (core/project_stats.py), same payload. The cards: the four
 * headline numbers (median time to commit and its p90, active time, units
 * committed, in progress) · Where time to commit goes (the stacked bar, the
 * groups, the legend whose chips hide a phase or count a handoff after the
 * commit) · Bottlenecks — what to change · Phases (until / after the
 * commit) · Median time to commit, by week · Units of work, each opening
 * its own timeline (GET /api/workflow/item). "Include my time" and the
 * legend's switches save the Workflow report's own settings (POST
 * /api/workflow/settings) and reload at once with explicit overrides,
 * keeping the old numbers on screen until the new ones land. The Sent back
 * card is its own tab now. Refreshes every minute while open. */

import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Empty } from "../ui/Empty";
import { Icon } from "../../icons";
import { Loading } from "../ui/Loading";
import { Segment } from "../ui/Segment";
import { Switch } from "../ui/Switch";
import { Picker } from "../ui/Picker";
import { useReportsTab } from "./address";
import { Columns, StackBar, Swatch, TimelineStrip, shadeOf } from "./charts";
import {
  AFTER_PHASES,
  HINT_OFF,
  HINT_ON,
  RANGE_WORDS,
  STATUS_WORDS,
  WORK_RANGES,
  fmtDate,
  fmtDur,
  fmtWhen,
  itemFacts,
  itemLead,
  itemTitle,
  pct,
  phaseLabels,
  stackPieces,
  workBasisNote,
  workCsv,
  workEmptyLine,
  workKpis,
  workQuery,
  type PhaseStat,
  type TimelineSeg,
  type WorkItem,
  type WorkSummary,
} from "./reportsModel";
import { setReportCsv, useProjects } from "./reportsData";

const RANGE_KEY = "mf_reports_work_range";
const VIEW_KEY = "mf_reports_work_view";

function loadLs(key: string, ok: readonly string[], dflt: string): string {
  try {
    const v = localStorage.getItem(key);
    return v && ok.includes(v) ? v : dflt;
  } catch {
    return dflt;
  }
}
function saveLs(key: string, v: string) {
  try {
    localStorage.setItem(key, v);
  } catch {
    /* private mode */
  }
}

async function saveSetting(body: Record<string, unknown>) {
  await api("/api/workflow/settings", { method: "POST", json: body });
}

export function WorkTab() {
  const project = useReportsTab((s) => s.project);
  const [range, setRangeState] = useState(() => loadLs(RANGE_KEY, WORK_RANGES, "7d"));
  const [view, setViewState] = useState(() => loadLs(VIEW_KEY, ["to_commit", "after_commit"], "to_commit") as "to_commit" | "after_commit");
  // null until the server says (the saved setting); then what this view shows.
  const [includeMe, setIncludeMe] = useState<boolean | null>(null);
  const [hidden, setHidden] = useState<Set<string> | null>(null);
  const [counted, setCounted] = useState<Set<string> | null>(null);
  const [saveErr, setSaveErr] = useState("");
  const qs = workQuery(range, project, includeMe, hidden, counted);
  const q = useQuery({
    queryKey: ["reports", "work", qs],
    queryFn: async () => {
      const r = await api<WorkSummary>("/api/reports/work?" + qs);
      if (r && r.error) throw new Error(r.error);
      return r;
    },
    refetchInterval: 60_000,
    placeholderData: keepPreviousData,
    retry: false,
  });
  const data = q.data;
  useEffect(() => {
    if (!data) return;
    if (includeMe === null && typeof data.include_me === "boolean") setIncludeMe(data.include_me);
    if (hidden === null && Array.isArray(data.hide)) setHidden(new Set(data.hide));
    if (counted === null && Array.isArray(data.count_after)) setCounted(new Set(data.count_after));
  }, [data, includeMe, hidden, counted]);
  useEffect(() => {
    if (data) setReportCsv("work", project ? "work-" + project : "work", workCsv(data));
  }, [data, project]);

  const setRange = (r: string) => {
    setRangeState(r);
    saveLs(RANGE_KEY, r);
  };
  const flip = (body: Record<string, unknown>) => {
    setSaveErr("");
    saveSetting(body).catch(() => setSaveErr("could not save the setting"));
  };
  const toggleMe = (on: boolean) => {
    setIncludeMe(on);
    flip({ include_me: on });
  };
  const toggleHidden = (id: string) => {
    const next = new Set(hidden || []);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setHidden(next);
    flip({ hidden: [...next] });
  };
  const toggleCounted = (id: string) => {
    const next = new Set(counted || []);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setCounted(next);
    flip({ count_after: [...next] });
  };

  const rangeLabel = RANGE_WORDS[range] || range;
  const hint = includeMe ? HINT_ON : HINT_OFF;
  return (
    <div className="rpt-tab" id="reports-work">
      <div className="rpt-controls">
        <Segment label="Span" options={WORK_RANGES.map((r) => ({ value: r, label: r }))} value={range} onChange={setRange} />
        <ProjectFilter />
        <span className="rpt-grow" />
        <label className="rpt-switch" title={hint}>
          <Switch checked={includeMe === true} disabled={includeMe === null} onChange={toggleMe} label="Include my time" />
          <span>Include my time</span>
        </label>
        <span className="rpt-status">{q.isFetching ? "refreshing…" : saveErr || (data ? "updated " + fmtWhen(data.now).split(" ").pop() : "")}</span>
      </div>
      <p className="rpt-hint">{hint}</p>
      {!data && q.isLoading ? (
        <Loading line="Loading the workflow timeline…" />
      ) : !data ? (
        <Empty title="Couldn't load workflow" line={(q.error as Error)?.message || "Couldn't reach MindFlock. Is it still running?"} action={{ label: "Try again", onClick: () => void q.refetch() }} />
      ) : (
        <WorkBody data={data} rangeLabel={rangeLabel} view={view} setView={(v) => (setViewState(v), saveLs(VIEW_KEY, v))} hidden={hidden || new Set()} onHide={toggleHidden} onCount={toggleCounted} qs={qs} />
      )}
    </div>
  );
}

/** All projects, or one: a segment for a few, a picker past four. */
function ProjectFilter() {
  const project = useReportsTab((s) => s.project);
  const names = (useProjects().data?.projects || []).map((p) => p.name);
  if (project && !names.includes(project)) names.unshift(project);
  const set = (v: string) => useReportsTab.setState({ project: v === "*" ? "" : v });
  if (!names.length) return null;
  if (names.length <= 3)
    return (
      <span className="rpt-filter">
        <span className="rpt-filter-label">Project</span>
        <Segment label="Project" options={[{ value: "*", label: "All projects" }, ...names.map((n) => ({ value: n, label: n }))]} value={project || "*"} onChange={set} />
      </span>
    );
  return (
    <span className="rpt-filter">
      <span className="rpt-filter-label">Project</span>
      <Picker label="Project" className="rpt-picker" items={[{ id: "*", label: "All projects" }, ...names.map((n) => ({ id: n, label: n, icon: "folder" as const }))]} value={project || "*"} onChange={set} searchPlaceholder="Find a project…" />
    </span>
  );
}

function WorkBody({
  data,
  rangeLabel,
  view,
  setView,
  hidden,
  onHide,
  onCount,
  qs,
}: {
  data: WorkSummary;
  rangeLabel: string;
  view: "to_commit" | "after_commit";
  setView(v: "to_commit" | "after_commit"): void;
  hidden: ReadonlySet<string>;
  onHide(id: string): void;
  onCount(id: string): void;
  qs: string;
}) {
  const lab = phaseLabels(data);
  const order = useMemo(() => (data.phases || []).map((p) => p.id), [data.phases]);
  const shade = (id: string) => shadeOf(id, order);
  const items = data.items || [];
  if (!items.length)
    return (
      <section className="rpt-card">
        <h2 className="rpt-h">Nothing recorded yet</h2>
        <p className="rpt-muted">{workEmptyLine(data)}</p>
      </section>
    );
  const totals: Record<string, number> = {};
  for (const r of data.to_commit || []) totals[r.phase] = r.total_s;
  const present = new Set((data.to_commit || []).map((r) => r.phase));
  const off = new Set([...hidden].filter((p) => !AFTER_PHASES.includes(p)));
  const on = new Set(data.count_after || []);
  const afterPresent = new Set([...(data.after_commit || []).map((r) => r.phase), ...on]);
  const pieces = stackPieces(totals, lab).map((p) => ({ key: p.phase, label: p.label, share: p.share, shade: shade(p.phase), title: p.label + " — " + fmtDur(p.s) + " (" + pct(p.share) + ")" }));
  const before = (data.phases || []).filter((p) => !AFTER_PHASES.includes(p.id) && (present.has(p.id) || off.has(p.id)));
  const later = (data.phases || []).filter((p) => AFTER_PHASES.includes(p.id) && afterPresent.has(p.id));
  return (
    <>
      <div className="rpt-kpis">
        {workKpis(data, rangeLabel).map((k) => (
          <div key={k.label} className="rpt-kpi">
            <div className="rpt-kpi-label">{k.label}</div>
            <div className="rpt-kpi-num">{k.num}</div>
            <div className="rpt-kpi-sub">{k.sub}</div>
          </div>
        ))}
      </div>
      <h2 className="rpt-h">Where time to commit goes</h2>
      <section className="rpt-card">
        <p className="rpt-muted">{workBasisNote(data, rangeLabel, hidden)}</p>
        <StackBar big pieces={pieces} label="Where time to commit goes" />
        <div className="rpt-groups">
          {(data.to_commit_groups || []).map((g) => (
            <span key={g.group} className="rpt-group">
              <b>{pct(g.share)}</b> {g.label}
            </span>
          ))}
        </div>
        {(before.length > 0 || later.length > 0) && (
          <div className="rpt-legend">
            {before.map((p) => {
              const shown = !off.has(p.id);
              return (
                <button key={p.id} type="button" className={"rpt-key" + (shown ? "" : " is-off")} aria-pressed={shown} title={(shown ? "Click to hide it and leave its time out" : "Hidden — click to show it again") + ": " + p.hint} onClick={() => onHide(p.id)}>
                  <Swatch shade={shade(p.id)} />
                  {p.label}
                  {shown && totals[p.id] ? <span className="rpt-key-n">{pct(totals[p.id] / Math.max(1, Object.values(totals).reduce((a, b) => a + b, 0)))}</span> : null}
                </button>
              );
            })}
            {later.length > 0 && <span className="rpt-muted rpt-legend-sep">After the commit:</span>}
            {later.map((p) => {
              const c = on.has(p.id);
              return (
                <button key={p.id} type="button" className={"rpt-key" + (c ? "" : " is-off")} aria-pressed={c} title={(c ? "Counted — click to leave it out again" : "Not counted — click to add its time to the total") + ": " + p.hint} onClick={() => onCount(p.id)}>
                  <Swatch shade={shade(p.id)} />
                  {p.label}
                </button>
              );
            })}
          </div>
        )}
      </section>
      {data.advice && data.advice.length > 0 && (
        <>
          <h2 className="rpt-h">Bottlenecks — what to change</h2>
          <ol className="rpt-list rpt-advice">
            {data.advice.map((a, i) => (
              <li key={i} className="rpt-advice-row">
                <span className="rpt-n">{i + 1}</span>
                <div>
                  <div className="rpt-advice-title">
                    <b>{a.title}</b>
                    <span className="rpt-muted">{" · " + fmtDur(a.at_stake_s) + " (" + pct(a.share) + ")"}</span>
                  </div>
                  <div className="rpt-muted">{a.detail}</div>
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
      <div className="rpt-h-row">
        <h2 className="rpt-h">Phases</h2>
        <Segment
          label="Phases"
          options={[
            { value: "to_commit", label: "Until the commit" },
            { value: "after_commit", label: "After the commit" },
          ]}
          value={view}
          onChange={setView}
        />
      </div>
      <section className="rpt-card rpt-flush">
        <PhaseTable rows={view === "after_commit" ? data.after_commit : data.to_commit} shade={shade} />
      </section>
      <TrendCard data={data} />
      <h2 className="rpt-h">{"Units of work (" + items.length + ")"}</h2>
      <section className="rpt-list">
        {items.map((it) => (
          <UnitRow key={it.id} it={it} lab={lab} shade={shade} qs={qs} />
        ))}
      </section>
    </>
  );
}

function PhaseTable({ rows, shade }: { rows: PhaseStat[]; shade(id: string): number }) {
  if (!rows || !rows.length) return <p className="rpt-muted rpt-pad">Nothing recorded for this span yet.</p>;
  const max = Math.max(...rows.map((r) => r.share || 0), 0.0001);
  return (
    <table className="rpt-table">
      <thead>
        <tr>
          <th>Phase</th>
          <th>Share</th>
          <th className="num">Total</th>
          <th className="num">Median / item</th>
          <th className="num">p90 / item</th>
          <th className="num">Items</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.phase} title={r.hint}>
            <td>
              <Swatch shade={shade(r.phase)} />
              {r.label}
            </td>
            <td className="rpt-share">
              <span className="rpt-track">
                <span className={"rpt-track-fill rpt-shade-" + shade(r.phase)} style={{ width: ((100 * (r.share || 0)) / max).toFixed(1) + "%" }} />
              </span>
              <span className="rpt-share-n">{pct(r.share)}</span>
            </td>
            <td className="num">{fmtDur(r.total_s)}</td>
            <td className="num">{fmtDur(r.median_s)}</td>
            <td className="num">{fmtDur(r.p90_s)}</td>
            <td className="num">{r.items}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function TrendCard({ data }: { data: WorkSummary }) {
  const trend = data.trend || [];
  const vals = trend.map((w) => w.median_to_commit);
  if (trend.length < 2 || !vals.some((v) => v !== null && v !== undefined)) return null;
  const max = Math.max(...(vals.filter((v) => v !== null && v !== undefined) as number[]), 1);
  return (
    <>
      <h2 className="rpt-h">Median time to commit, by week</h2>
      <section className="rpt-card">
        <Columns
          label="Median time to commit, by week"
          cols={trend.map((w, i) => ({
            key: String(w.end),
            h: w.median_to_commit ? Math.max(4, (100 * w.median_to_commit) / max) : 0,
            empty: !w.median_to_commit,
            now: i === trend.length - 1,
            top: w.median_to_commit ? fmtDur(w.median_to_commit) : "–",
            bottom: i === trend.length - 1 ? "Now" : fmtDate(w.end),
            title: "Week ending " + fmtWhen(w.end) + ": " + (w.median_to_commit ? fmtDur(w.median_to_commit) + " median over " + w.items + " unit" + (w.items === 1 ? "" : "s") : "no commits"),
          }))}
        />
      </section>
    </>
  );
}

function UnitRow({ it, lab, shade, qs }: { it: WorkItem; lab: Record<string, string>; shade(id: string): number; qs: string }) {
  const [open, setOpen] = useState(false);
  const extra = qs.split("&").filter((p) => /^(include_me|hide|count_after)=/.test(p));
  const d = useQuery({
    queryKey: ["reports", "work-item", it.id, extra.join("&")],
    queryFn: () => api<{ timeline?: TimelineSeg[] }>("/api/workflow/item?id=" + encodeURIComponent(it.id) + (extra.length ? "&" + extra.join("&") : "")),
    enabled: open,
    retry: false,
  });
  const tl = d.data?.timeline || [];
  const compressed = tl.length > 0 && tl[0].at !== undefined;
  const pieces = stackPieces(it.to_commit || {}, lab).map((p) => ({ key: p.phase, label: p.label, share: p.share, shade: shade(p.phase), title: p.label + " — " + fmtDur(p.s) + " (" + pct(p.share) + ")" }));
  return (
    <div className={"rpt-unit" + (open ? " is-open" : "")}>
      <button type="button" className="rpt-unit-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="rpt-unit-name">{itemTitle(it)}</span>
        <span className="rpt-unit-status">{STATUS_WORDS[it.status] || it.status}</span>
        <span className="rpt-muted rpt-unit-branch">{(it.repo ? it.repo + " · " : "") + it.branch}</span>
        <span className="rpt-unit-lead">{itemLead(it)}</span>
      </button>
      <StackBar pieces={pieces} label={itemTitle(it)} />
      {open && (
        <div className="rpt-unit-detail">
          <div className="rpt-muted">{itemFacts(it)}</div>
          {d.data ? (
            <>
              <TimelineStrip segs={tl} shadeFor={shade} titleFor={(s) => (lab[s.ph] || s.ph) + " — " + fmtDur(s.end - s.start) + " from " + fmtWhen((s as TimelineSeg).at !== undefined ? (s as TimelineSeg).at : s.start)} />
              <div className="rpt-axis-row rpt-muted">
                <span>{fmtWhen(tl.length ? tl[0].start : it.start)}</span>
                {compressed ? <span>your time cut out</span> : null}
                <span>{fmtWhen(compressed || !tl.length ? it.end : tl[tl.length - 1].end)}</span>
              </div>
            </>
          ) : (
            <div className="rpt-muted">Loading timeline…</div>
          )}
          <div className="rpt-keys">
            {Object.entries(it.to_commit || {})
              .sort((a, b) => b[1] - a[1])
              .map(([ph, s]) => (
                <span key={ph} className="rpt-key is-static">
                  <Swatch shade={shade(ph)} />
                  {(lab[ph] || ph) + " " + fmtDur(s)}
                </span>
              ))}
          </div>
          {Object.keys(it.after_commit || {}).length > 0 && (
            <div className="rpt-keys">
              <span className="rpt-muted">After the commit: </span>
              {Object.entries(it.after_commit).map(([ph, s]) => (
                <span key={ph} className="rpt-key is-static">
                  <Swatch shade={shade(ph)} />
                  {(lab[ph] || ph) + " " + fmtDur(s)}
                </span>
              ))}
            </div>
          )}
          {it.pr ? (
            <a className="rpt-link" href={it.pr} target="_blank" rel="noopener">
              Open the PR <Icon name="external" size={12} />
            </a>
          ) : null}
        </div>
      )}
    </div>
  );
}
