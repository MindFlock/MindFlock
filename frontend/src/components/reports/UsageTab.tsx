/** Reports › Usage: "am I using my plan well" on one page (SPEC §5.8).
 *
 *   The Usage Optimizer on top, every card kept (GET /api/optimizer/summary):
 *     Capacity used (the score ring) · This window · Weekly cap · the advice
 *     · Window fill · Uptime · Time split · Tokens per bucket — on Overall,
 *     each agent's mini card, the advice across them and how the score works.
 *     Sample now records a reading this second (POST /api/optimizer/sample).
 *   Then Usage history (what each span cost; the Usage popover's view) and
 *     What scheduled runs cost (GET /api/job-usage).
 *
 * The account switch (All · each account · each pay-per-use agent) narrows
 * the page to one: that account's own meters, and the Optimizer on its
 * agent. Range (24h / 7d / 30d) is remembered per browser. */

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useUsage } from "../../state/queries";
import { useNow } from "../../lib/useNow";
import { toast } from "../../lib/toast";
import { fetchJobUsage, scheduledJobRows } from "../../lib/jobUsage";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Empty } from "../ui/Empty";
import { Loading } from "../ui/Loading";
import { Picker } from "../ui/Picker";
import { Segment } from "../ui/Segment";
import { usagePopoverModel, type UsageAnswer, type UsageAgentView } from "../bars/items/usage/usageItemModel";
import { UsageHistoryBody, UsagePopoverBody } from "../usage/UsagePopover";
import { ScheduledJobsTable } from "../usage/ScheduledJobs";
import { Gauge, Ring, TokenColumns, UptimeStrip, WindowBars } from "./charts";
import {
  OPT_HOW,
  RANGE_WORDS,
  SPLIT_LABEL,
  SPLIT_ROWS,
  USAGE_RANGES,
  basisNote,
  fmtClock,
  fmtDay,
  fmtDur,
  fmtHours,
  liveFacts,
  miniLine,
  optHead,
  paceTone,
  paceWords,
  scoreNote,
  usageCsv,
  weeklyFacts,
  type OptProvider,
  type OptSummary,
} from "./reportsModel";
import { setReportCsv, useOptimizer } from "./reportsData";

const RANGE_KEY = "mf_reports_usage_range";
const ALL = "*";

function loadRange(): string {
  try {
    const v = localStorage.getItem(RANGE_KEY);
    return v && (USAGE_RANGES as readonly string[]).includes(v) ? v : "7d";
  } catch {
    return "7d";
  }
}

/** The switch's choices: All, then each account by name (an agent with one
 * unnamed account, or a pay-per-use one, by the agent's name). Pure. */
export function accountChoices(agents: UsageAgentView[]): { value: string; label: string; agent: string; account: string }[] {
  const out: { value: string; label: string; agent: string; account: string }[] = [];
  for (const a of agents) {
    const named = a.accounts.filter((x) => x.name);
    if (!named.length) out.push({ value: a.agent, label: a.name, agent: a.agent, account: "" });
    else for (const x of named) out.push({ value: a.agent + ":" + x.key, label: x.name + (agents.length > 1 ? " (" + a.name + ")" : ""), agent: a.agent, account: x.key });
  }
  return out;
}

export function UsageTab() {
  const [range, setRangeState] = useState(loadRange);
  const [pick, setPick] = useState(ALL);
  const q = useOptimizer(range);
  const usage = useUsage().data as UsageAnswer | undefined;
  const now = useNow(30_000) / 1000;
  const agents = useMemo(() => usagePopoverModel(usage, now), [usage, now]);
  const choices = accountChoices(agents);
  const chosen = choices.find((c) => c.value === pick) || null;
  const data = q.data;
  useEffect(() => {
    if (data) setReportCsv("usage", "usage", usageCsv(data));
  }, [data]);
  const setRange = (r: string) => {
    setRangeState(r);
    try {
      localStorage.setItem(RANGE_KEY, r);
    } catch {
      /* private mode */
    }
  };
  const sample = async () => {
    try {
      const r = await api<{ ok?: boolean; written?: number }>("/api/optimizer/sample", { method: "POST", json: {} });
      toast(r && r.ok ? "Usage sample recorded (" + (r.written || 0) + " provider" + (r.written === 1 ? "" : "s") + ")" : "Could not record a sample");
      void q.refetch();
    } catch {
      toast("Could not record a sample");
    }
  };
  const acctOptions = [{ value: ALL, label: "All" }, ...choices.map((c) => ({ value: c.value, label: c.label }))];
  const rangeLabel = RANGE_WORDS[range] || range;
  return (
    <div className="rpt-tab" id="reports-usage">
      <div className="rpt-controls">
        <Segment label="Span" options={USAGE_RANGES.map((r) => ({ value: r, label: r }))} value={range} onChange={setRange} />
        {choices.length > 0 && (
          <span className="rpt-filter">
            <span className="rpt-filter-label">Account</span>
            {acctOptions.length <= 4 ? (
              <Segment label="Account" options={acctOptions} value={chosen ? pick : ALL} onChange={setPick} />
            ) : (
              <Picker label="Account" className="rpt-picker" items={acctOptions.map((o) => ({ id: o.value, label: o.label }))} value={chosen ? pick : ALL} onChange={setPick} />
            )}
          </span>
        )}
        <span className="rpt-grow" />
        {data && (
          <span className="rpt-here" title={data.attended_now ? "Someone typed into a MindFlock window in the last " + Math.round(data.attended_s / 60) + " minutes" : "No keystrokes into MindFlock for " + Math.round(data.attended_s / 60) + "+ minutes: this time counts as running on its own"}>
            {data.attended_now ? "You're here" : "Unattended"}
          </span>
        )}
        <Button size="sm" variant="secondary" onClick={() => void sample()} title="Record a usage sample this second">
          Sample now
        </Button>
        <span className="rpt-status">{q.isFetching ? "refreshing…" : data ? "updated " + fmtClock(data.now) : ""}</span>
      </div>
      {chosen && (
        <section className="rpt-card">
          <UsagePopoverBody agents={agents.filter((a) => a.agent === chosen.agent).map((a) => ({ ...a, accounts: chosen.account ? a.accounts.filter((x) => x.key === chosen.account) : a.accounts }))} ideas="" />
        </section>
      )}
      {!data && q.isLoading ? (
        <Loading line="Loading usage history…" />
      ) : !data ? (
        <Empty title="Couldn't load usage" line={(q.error as Error)?.message || "Couldn't reach MindFlock. Is it still running?"} action={{ label: "Try again", onClick: () => void q.refetch() }} />
      ) : (
        <OptimizerBody data={data} rangeLabel={rangeLabel} only={chosen?.agent || ""} />
      )}
      <h2 className="rpt-h">Usage history</h2>
      <section className="rpt-card">
        <UsageHistoryBody usage={usage} />
      </section>
      <h2 className="rpt-h">What scheduled runs cost</h2>
      <section className="rpt-card">
        <ScheduledCost />
      </section>
    </div>
  );
}

function ScheduledCost() {
  const q = useQuery({ queryKey: ["job-usage"], queryFn: fetchJobUsage, staleTime: 30_000, retry: false });
  if (q.isLoading) return <p className="rpt-muted">Reading…</p>;
  if (!scheduledJobRows(q.data).length) return <p className="rpt-muted">Nothing runs on a schedule yet. A route or template with a schedule shows here with what each run costs.</p>;
  return (
    <div className="mf-usage-pop">
      <ScheduledJobsTable list={q.data} />
    </div>
  );
}

/** The Optimizer for one answer: Overall, or one agent's sections. */
export function OptimizerBody({ data, rangeLabel, only }: { data: OptSummary; rangeLabel: string; only: string }) {
  const provs = data.providers || [];
  if (!provs.length) return <p className="rpt-muted">No providers to watch: the optimizer follows the CLIs the cost panel shows (Claude, Codex, Antigravity, Aider).</p>;
  const one = only ? provs.find((p) => p.name === only) : provs.length === 1 ? provs[0] : undefined;
  const head = optHead(data, rangeLabel);
  return (
    <>
      <div className="rpt-h-row">
        <h2 className="rpt-h">Usage report</h2>
        <span className="rpt-muted">{(one ? one.label + " · " : "") + "last " + rangeLabel + " · sampled every minute"}</span>
      </div>
      <section className="rpt-card rpt-opt-head">
        <Ring score={one ? one.score?.score ?? null : data.overall} />
        <div>
          <div className="rpt-strong">{one ? "Capacity used" : head.title}</div>
          <div className="rpt-muted">{one ? "Share of the plan capacity your windows actually used. 100 = every window reset full." : head.line}</div>
          {one && <div className="rpt-muted">{scoreNote(one, rangeLabel)}</div>}
          {one && basisNote(one) && <div className="rpt-muted">{basisNote(one)}</div>}
        </div>
      </section>
      {one ? <ProviderSections p={one} data={data} rangeLabel={rangeLabel} /> : <Overall data={data} rangeLabel={rangeLabel} />}
    </>
  );
}

function Tips({ items }: { items: { title: string; text: string; level?: string }[] }) {
  if (!items.length) return null;
  return (
    <ol className="rpt-list rpt-advice">
      {items.map((a, i) => (
        <li key={i} className="rpt-advice-row">
          <span className="rpt-n">{i + 1}</span>
          <div>
            <div className="rpt-advice-title">
              <b>{a.title}</b>
            </div>
            <div className="rpt-muted">{a.text}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

function Overall({ data, rangeLabel }: { data: OptSummary; rangeLabel: string }) {
  const provs = data.providers || [];
  const tips = provs.flatMap((p) => (p.advice || []).filter((a) => a.level !== "ok"));
  const ok = provs.every((p) => (p.advice || []).every((a) => a.level === "ok"));
  return (
    <>
      <div className="rpt-minis">
        {provs.map((p) => (
          <section key={p.name} className="rpt-card rpt-mini">
            <div className="rpt-mini-head">
              <Ring score={p.score?.score ?? null} size={48} />
              <div>
                <div className="rpt-strong rpt-mini-name">
                  <AgentLogo agent={p.name} size={16} decorative /> {p.label}
                </div>
                <div className="rpt-muted">{miniLine(p)}</div>
              </div>
            </div>
            {p.live && <Gauge pct={p.live.pct} elapsedFrac={p.live.elapsed_frac} projected={p.live.projected} hot={paceTone(p.live.ratio) === "hot"} />}
            {p.weekly && <div className="rpt-muted">{"weekly cap " + Math.round(p.weekly.pct) + "% · resets in " + fmtDur(p.weekly.remaining_s)}</div>}
          </section>
        ))}
      </div>
      {tips.length ? <Tips items={tips} /> : ok && provs.length ? <Tips items={[{ title: "Nothing to fix right now", text: "Windows are filling at a sustainable pace. Pick an account above for its charts." }]} /> : null}
      <p className="rpt-foot">{OPT_HOW(rangeLabel, provs[0]?.window_hours)}</p>
      {provs.map((p) => (
        <ProviderSections key={p.name} p={p} data={data} rangeLabel={rangeLabel} titled />
      ))}
    </>
  );
}

function ProviderSections({ p, data, rangeLabel, titled = false }: { p: OptProvider; data: OptSummary; rangeLabel: string; titled?: boolean }) {
  const now = data.now;
  const since = now - data.period_s;
  const pre = titled ? p.label + " · " : "";
  const note = basisNote(p);
  return (
    <>
      {titled && (
        <div className="rpt-h-row rpt-prov-head">
          <h2 className="rpt-h">
            <AgentLogo agent={p.name} size={16} decorative /> {p.label}
          </h2>
          <span className="rpt-muted">{scoreNote(p, rangeLabel) + (note ? " " + note : "")}</span>
        </div>
      )}
      <div className="rpt-opt-cards">
        <LiveCard p={p} now={now} />
        <WeeklyCard p={p} now={now} />
      </div>
      {!titled && <Tips items={p.advice || []} />}
      {p.mode === "windowed" && (
        <>
          <div className="rpt-h-row">
            <h2 className="rpt-h">{pre + "Window fill"}</h2>
            <span className="rpt-muted">how full each window got before it reset</span>
          </div>
          <section className="rpt-card">
            {p.windows && p.windows.length ? <WindowBars windows={p.windows} since={since} now={now} windowHours={p.window_hours} /> : <p className="rpt-muted">No windows recorded in this range yet.</p>}
            <p className="rpt-muted">One bar per plan window, at its reset time; height is how much of it was used. The strong bars ran mostly while you were here, the light ones on their own. The outlined bar is the live window.</p>
          </section>
        </>
      )}
      <h2 className="rpt-h">{pre + "Uptime"}</h2>
      <section className="rpt-card">
        <p className="rpt-muted">What this provider's sessions were doing, and (the thin row on top) when you were typing into MindFlock.</p>
        <UptimeStrip buckets={p.timeline || []} since={since} now={now} />
        <div className="rpt-legend">
          <span className="rpt-key is-static">
            <i className="rpt-swatch rpt-att-sw" aria-hidden="true" />
            you were here
          </span>
          {(["working", "idle", "limited", "offline", "unknown"] as const).map((k) => (
            <span key={k} className="rpt-key is-static">
              <i className={"rpt-swatch rpt-cell-sw is-" + k} aria-hidden="true" />
              {({ working: "agents working", idle: "agents idle", limited: "locked out", offline: "no sessions", unknown: "not watching" } as const)[k]}
            </span>
          ))}
        </div>
      </section>
      <h2 className="rpt-h">{pre + "Time split"}</h2>
      <section className="rpt-card rpt-flush">
        <SplitTable split={p.split || {}} />
      </section>
      {p.tokens && p.tokens.length > 0 && (
        <>
          <h2 className="rpt-h">{pre + "Tokens per " + (data.bucket_s >= 3600 ? Math.round(data.bucket_s / 3600) + "h" : Math.round(data.bucket_s / 60) + "m")}</h2>
          <section className="rpt-card">
            <TokenColumns points={p.tokens} since={since} now={now} />
          </section>
        </>
      )}
    </>
  );
}

function LiveCard({ p, now }: { p: OptProvider; now: number }) {
  if (p.mode !== "windowed")
    return (
      <section className="rpt-card rpt-opt-card">
        <div className="rpt-kpi-label">This window</div>
        <p className="rpt-muted">Pay-per-token: there is no window to fill, only spend. The uptime strip still shows what the sessions did.</p>
      </section>
    );
  const live = p.live;
  if (!live)
    return (
      <section className="rpt-card rpt-opt-card">
        <div className="rpt-kpi-label">This window</div>
        <p className="rpt-muted">No active window: nothing has been sent since the last reset. The next message starts one.</p>
      </section>
    );
  const hot = paceTone(live.ratio) === "hot";
  return (
    <section className="rpt-card rpt-opt-card">
      <div className="rpt-kpi-label">This window</div>
      <div className="rpt-kpi-num">
        <span className={hot ? "rpt-attn" : undefined}>{Math.round(live.pct) + "%"}</span>
        <span className="rpt-muted rpt-kpi-tail">{" used · resets in " + fmtDur(live.remaining_s) + " (" + fmtClock(live.end) + ")"}</span>
      </div>
      <Gauge pct={live.pct} elapsedFrac={live.elapsed_frac} projected={live.projected} hot={hot} />
      <div className={hot ? "rpt-attn" : undefined}>{paceWords(live.ratio)}</div>
      <div className="rpt-muted">{liveFacts(live, now)}</div>
    </section>
  );
}

function WeeklyCard({ p, now }: { p: OptProvider; now: number }) {
  if (p.mode !== "windowed" || !p.weekly_hours) return null;
  const w = p.weekly;
  if (!w)
    return (
      <section className="rpt-card rpt-opt-card">
        <div className="rpt-kpi-label">Weekly cap</div>
        <p className="rpt-muted">No weekly reading from this provider yet.</p>
      </section>
    );
  const hot = paceTone(w.ratio) === "hot" || w.pct >= 100;
  return (
    <section className="rpt-card rpt-opt-card">
      <div className="rpt-kpi-label">Weekly cap</div>
      <div className="rpt-kpi-num">
        <span className={hot ? "rpt-attn" : undefined}>{Math.round(w.pct) + "%"}</span>
        <span className="rpt-muted rpt-kpi-tail">{" used · resets " + fmtDay(w.end) + " " + fmtClock(w.end) + " (in " + fmtDur(w.remaining_s) + ")"}</span>
      </div>
      <Gauge pct={w.pct} elapsedFrac={w.elapsed_frac} projected={w.projected} hot={hot} />
      <div className={hot ? "rpt-attn" : "rpt-muted"}>{weeklyFacts(w, now)}</div>
    </section>
  );
}

function SplitTable({ split }: { split: NonNullable<OptProvider["split"]> }) {
  const at = split.attended || {};
  const un = split.unattended || {};
  const total = Math.max(1, (split.total || 0) - (split.unknown || 0));
  const pc = (s: number | undefined) => Math.round((100 * (s || 0)) / total) + "%";
  return (
    <>
      <table className="rpt-table">
        <thead>
          <tr>
            <th />
            <th className="num">You at the keyboard</th>
            <th className="num">Running on its own</th>
          </tr>
        </thead>
        <tbody>
          {SPLIT_ROWS.map((r) => (
            <tr key={r}>
              <td>{SPLIT_LABEL[r]}</td>
              <td className="num">{fmtHours(at[r]) + " · " + pc(at[r])}</td>
              <td className="num">{fmtHours(un[r]) + " · " + pc(un[r])}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {(split.unknown || 0) > 60 && <p className="rpt-muted rpt-pad">{"Not watched (server off): " + fmtHours(split.unknown) + "."}</p>}
    </>
  );
}
