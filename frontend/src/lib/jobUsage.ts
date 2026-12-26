/** What a scheduled job costs (GET /api/job-usage; backend core/job_usage):
 * how long its runs take and how much of Claude's 5-hour window and weekly
 * limit each one eats. Types, the fetch and the words — all pure but the
 * fetch, and tested in __tests__/jobUsage.test.ts. */

import { api } from "../api/client";
import { fmtTokens } from "./format";
import { whenLabel } from "./templates";

export interface JobRunTokens {
  in?: number;
  out?: number;
  cache_read?: number;
  cache_write?: number;
  total?: number;
  cost?: number;
}

/** One measured run, as the summary lists it. */
export interface JobRun {
  id?: string;
  trigger?: string;
  started_at: number;
  ended_at?: number;
  duration_s: number;
  sessions?: string[];
  tokens?: JobRunTokens;
  cost?: number;
  /** % of the 5-hour window / of the week this run ate (null = not known:
   * another agent, or no meter reading). */
  session_pct?: number | null;
  weekly_pct?: number | null;
  /** Other sessions were busy and there was no way to take them out: the
   * percents include their work too. */
  shared?: boolean;
  /** A window reset during the run: its percent is the part since then. */
  session_reset?: boolean;
  weekly_reset?: boolean;
  metered?: boolean;
  how?: string;
  /** The account its sessions ran on ("default" = the agent's own login)
   * and its name when the run closed (backend core/job_usage). */
  account?: string;
  account_label?: string;
}

/** One job's averages. */
export interface JobUsageSummary {
  id: string;
  kind: "template" | "route" | string;
  key: string;
  name: string;
  scheduled: boolean;
  schedule_text: string;
  runs: number;
  avg_duration_s: number | null;
  median_duration_s: number | null;
  avg_tokens: number | null;
  avg_cost: number | null;
  avg_session_pct: number | null;
  avg_weekly_pct: number | null;
  metered_runs?: number;
  shared_runs?: number;
  runs_per_week: number | null;
  week_share_pct: number | null;
  last: JobRun | null;
  recent: JobRun[];
  running?: number;
}

export interface JobUsageList {
  jobs: JobUsageSummary[];
  open?: number;
}

/** The job id the server keys a template or a route by. */
export function jobKey(kind: "template" | "route", name: string): string {
  return kind + ":" + (name || "").trim().toLowerCase();
}

/** The list, keyed by job id. */
export function byJobId(list: JobUsageList | null | undefined): Record<string, JobUsageSummary> {
  const out: Record<string, JobUsageSummary> = {};
  for (const j of list?.jobs || []) out[j.id] = j;
  return out;
}

export function fetchJobUsage(): Promise<JobUsageList> {
  return api<JobUsageList>("/api/job-usage");
}

/** "45 s", "12 min", "1 h 20 min". */
export function fmtJobDuration(sec: number | null | undefined): string {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  if (s < 60) return s + " s";
  const m = Math.round(s / 60);
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  const rest = m % 60;
  return rest ? h + " h " + rest + " min" : h + " h";
}

/** A percent as people say it: "3%", "0.6%", "under 0.1%". */
export function fmtPct(p: number | null | undefined): string {
  if (p === null || p === undefined || !isFinite(p)) return "";
  if (p <= 0) return "0%";
  if (p < 0.1) return "under 0.1%";
  if (p < 10) return String(Math.round(p * 10) / 10) + "%";
  return Math.round(p) + "%";
}

/** The card's line: "Usually 12 min · about 3% of the 5-hour window · 0.6%
 * of the week (last 8 runs)". Another agent's job (no percents) says its
 * tokens instead. Before any run: "No runs measured yet". */
export function jobUsageLine(s: JobUsageSummary | null | undefined): string {
  if (!s || !s.runs) return "No runs measured yet";
  const bits = ["Usually " + fmtJobDuration(s.median_duration_s ?? s.avg_duration_s)];
  if (s.avg_session_pct !== null && s.avg_session_pct !== undefined)
    bits.push("about " + fmtPct(s.avg_session_pct) + " of the 5-hour window");
  if (s.avg_weekly_pct !== null && s.avg_weekly_pct !== undefined) bits.push(fmtPct(s.avg_weekly_pct) + " of the week");
  if (bits.length === 1 && s.avg_tokens) bits.push("about " + fmtTokens(s.avg_tokens) + " tokens");
  return bits.join(" · ") + " (" + (s.runs === 1 ? "1 run" : "last " + s.runs + " runs") + ")";
}

/** The line's fine print when other sessions were running at the same
 * time and couldn't be taken out ("" when none were). */
export function sharedNote(s: JobUsageSummary | null | undefined): string {
  const n = s?.shared_runs || 0;
  if (!n) return "";
  return (n === 1 ? "1 run" : n + " runs") + " shared the limit with other sessions, so the % may be high.";
}

/** One row of the expand: "today 21:00 · 12 min · 3% of 5-hour · 0.6% of
 * week · 41k tokens". */
export function jobRunLine(r: JobRun, now: Date = new Date()): string {
  const bits = [whenLabel(r.started_at, now), fmtJobDuration(r.duration_s)];
  if (r.session_pct !== null && r.session_pct !== undefined)
    bits.push(fmtPct(r.session_pct) + " of 5-hour" + (r.session_reset ? " (window reset)" : ""));
  if (r.weekly_pct !== null && r.weekly_pct !== undefined) bits.push(fmtPct(r.weekly_pct) + " of week");
  const total = r.tokens?.total || 0;
  if (total) bits.push(fmtTokens(total) + " tokens");
  if (r.shared) bits.push("shared");
  return bits.join(" · ");
}

/** How often it runs: "7 a week", "every day", "about 1 a month", "paused",
 * "" (a one-off or no schedule). */
export function perWeekText(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  if (n <= 0) return "paused";
  if (n < 0.9) return "about " + Math.max(1, Math.round(n * 4.3)) + " a month";
  const r = Math.round(n * 10) / 10;
  return r + " a week";
}

/** The popover's rows: [job, how often, per run, a week]. A job with no
 * measured run says so in its "per run" cell. */
export function scheduledJobRows(list: JobUsageList | null | undefined): [string, string, string, string][] {
  return (list?.jobs || [])
    .filter((j) => j.scheduled || j.runs > 0)
    .map((j) => {
      const per = !j.runs
        ? "no runs yet"
        : j.avg_weekly_pct !== null && j.avg_weekly_pct !== undefined
          ? fmtPct(j.avg_weekly_pct)
          : fmtJobDuration(j.median_duration_s);
      const week = j.week_share_pct !== null && j.week_share_pct !== undefined ? fmtPct(j.week_share_pct) : "";
      return [j.name, perWeekText(j.runs_per_week) || (j.scheduled ? "once" : "by hand"), per, week];
    });
}
