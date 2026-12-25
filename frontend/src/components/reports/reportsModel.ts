/** Reports' pure pieces: the payload shapes the tabs read, the words and
 * numbers they draw (ported from the 0.24 Workflow report and Usage
 * Optimizer, static/extensions/workflow/view.js and optimizer/view.js +
 * charts.js, so the same data says the same thing), the Projects rows'
 * cells, and the CSV every tab exports. No React here: the tests read it. */

// ---- shapes --------------------------------------------------------------------

export type Phase = { id: string; label: string; group: string; hint: string };
export type PhaseStat = { phase: string; label: string; group: string; hint: string; share: number; total_s: number; median_s: number | null; p90_s: number | null; items: number };
export type GroupStat = { group: string; label: string; share: number; total_s?: number };
export type Advice = { phase: string; title: string; detail: string; level?: string; at_stake_s: number; share: number };
export type TrendWeek = { start?: number; end: number; median_to_commit: number | null; items: number };
export type WorkItem = {
  id: string;
  key: string;
  repo: string;
  branch: string;
  ticket: string;
  name: string;
  pr: string;
  sessions: string[];
  status: string;
  start: number;
  commit_at: number | null;
  estimated: boolean;
  end: number;
  lead_to_commit: number | null;
  active_to_commit: number | null;
  elapsed: number;
  to_commit: Record<string, number>;
  after_commit: Record<string, number>;
  hook_runs: number;
  hook_failures: number;
  your_time_s?: number;
};
export type WorkSummary = {
  error?: string;
  now: number;
  period_s: number;
  tracking_since: number | null;
  phases: Phase[];
  kpi: { items: number; committed: number; estimated: number; median_to_commit: number | null; p90_to_commit: number | null; median_active_to_commit: number | null; in_progress: number };
  basis: "committed" | "all";
  to_commit: PhaseStat[];
  to_commit_groups: GroupStat[];
  after_commit: PhaseStat[];
  advice: Advice[];
  trend: TrendWeek[];
  items: WorkItem[];
  include_me: boolean;
  hide: string[];
  count_after: string[];
  excluded?: { phases: string[]; total_s: number };
  hidden?: { phases: string[]; total_s: number };
  range: string;
  project?: string;
};
export type TimelineSeg = { ph: string; start: number; end: number; at?: number };

export type SbSpan = { start?: number; end: number; rejected: number; accepted?: number; judged: number; rate: number | null; enough: boolean };
export type SentBack = {
  error?: string;
  weeks: SbSpan[];
  current: SbSpan;
  previous: SbSpan;
  total: SbSpan;
  trend: "up" | "down" | "flat" | "too_little";
  advise: boolean;
  min_sample?: number;
  repos: { repo: string; name: string; rejected: number; judged: number }[];
  notes: { note: string; kind: string; session: string; repo: string; surface: string; ts: number }[];
};

export type ProjectRow = {
  name: string;
  github: { state: "connected" | "no_token" | "no_remote" | "no_copy" | "error" | "unknown"; why: string; url: string; slug: string };
  branch: string;
  checks: "ok" | "failed" | "pending" | "none" | "unknown" | null;
  checks_why: string;
  last_merge: { at: number; number: number | null; url: string | null } | null;
  merged_week: number;
  merged_weeks: number[];
  merges_from: "github" | "mindflock";
  sent_back: { rejected: number; judged: number };
  median_to_commit: number | null;
  p90_to_commit: number | null;
  median_active_to_commit: number | null;
  committed: number;
  in_progress: number;
  prs_open: number | null;
  prs_failing: number | null;
  verify: { passed: number; failed: number };
  couldnt_do: number;
};
export type ProjectsAnswer = { error?: string; now: number; devices: string[]; weeks: number; projects: ProjectRow[] };

// ---- numbers and times -------------------------------------------------------------

/** "42s", "10m", "1h 25m", "2d 3h"; "—" for none (the cards' own words). */
export function fmtDur(s: number | null | undefined): string {
  if (s === null || s === undefined) return "—";
  s = Math.max(0, Math.round(s));
  if (s < 60) return s + "s";
  const m = Math.round(s / 60);
  if (m < 60) return m + "m";
  const h = Math.floor(m / 60);
  const rm = m % 60;
  if (h < 24) return rm ? h + "h " + rm + "m" : h + "h";
  const d = Math.floor(h / 24);
  const rh = h % 24;
  return rh ? d + "d " + rh + "h" : d + "d";
}

export const pad2 = (n: number) => (n < 10 ? "0" : "") + n;

/** "14:05". */
export function fmtClock(epoch: number): string {
  const d = new Date(epoch * 1000);
  return pad2(d.getHours()) + ":" + pad2(d.getMinutes());
}

/** "Thu, Dec 24". */
export function fmtDay(epoch: number): string {
  return new Date(epoch * 1000).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

/** "Dec 24 14:05". */
export function fmtWhen(epoch: number | null | undefined): string {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " " + fmtClock(epoch);
}

/** "Dec 24". */
export function fmtDate(epoch: number): string {
  return new Date(epoch * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** A share as "21%"; "<1%" for a sliver. */
export function pct(share: number | null | undefined): string {
  const v = Math.round((share || 0) * 100);
  return v < 1 && (share || 0) > 0 ? "<1%" : v + "%";
}

export function fmtHours(s: number | null | undefined): string {
  const h = Math.max(0, s || 0) / 3600;
  if (h < 0.1) return "0h";
  return (h < 10 ? h.toFixed(1) : Math.round(h)) + "h";
}

export function fmtTokensShort(n: number | null | undefined): string {
  n = Number(n) || 0;
  if (n >= 1e9) return (n / 1e9).toFixed(1) + "B";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e5 ? 0 : 1) + "k";
  return String(n);
}

/** "2 h ago", "yesterday", "3 d ago" for the Projects table. */
export function agoWords(epoch: number, now: number): string {
  const s = Math.max(0, now - epoch);
  if (s < 3600) return Math.max(1, Math.round(s / 60)) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  if (s < 2 * 86400) return "yesterday";
  return Math.round(s / 86400) + " d ago";
}

// ---- Work (the 0.24 Workflow report's words) -----------------------------------------

export const WORK_RANGES = ["7d", "30d", "90d"] as const;
export type WorkRange = (typeof WORK_RANGES)[number];
export const RANGE_WORDS: Record<string, string> = { "24h": "24 hours", "7d": "7 days", "30d": "30 days", "90d": "90 days" };
export const HINT_OFF = "Off: assumes you respond instantly — only agent, tooling and limit time count.";
export const HINT_ON = "On: your answers, your turns and time away count too.";
/** The handoffs after a commit (analysis.AFTER_PHASES). */
export const AFTER_PHASES = ["to_push", "to_pr", "review"];
export const STATUS_WORDS: Record<string, string> = { committed: "committed", in_progress: "in progress", abandoned: "abandoned" };

/** " plus pushing, pr open" for the handoffs counted in the headline. */
export function afterWords(data: Pick<WorkSummary, "phases" | "count_after">): string {
  const lab: Record<string, string> = {};
  for (const p of data.phases || []) lab[p.id] = p.label;
  const on = (data.count_after || []).map((id) => lab[id] || id);
  return on.length ? ", plus " + on.join(", ").toLowerCase() : "";
}

export type Kpi = { num: string; label: string; sub: string };

/** The four headline tiles, in the report's own words. */
export function workKpis(data: WorkSummary, rangeLabel: string): Kpi[] {
  const k = data.kpi;
  const mine = data.include_me !== false;
  return [
    {
      num: fmtDur(k.median_to_commit),
      label: (mine ? "median time to commit, including your time" : "median time to commit, excluding your time") + afterWords(data),
      sub: k.p90_to_commit !== null && k.p90_to_commit !== undefined ? "p90 " + fmtDur(k.p90_to_commit) : "nothing committed in the last " + rangeLabel,
    },
    { num: fmtDur(k.median_active_to_commit), label: "median active time to commit", sub: mine ? "without idle-while-away and untracked time" : "without untracked time" },
    { num: String(k.committed || 0), label: "units committed", sub: (k.estimated ? k.estimated + " estimated · " : "") + (k.items || 0) + " units" },
    { num: String(k.in_progress || 0), label: "in progress", sub: "not committed yet" },
  ];
}

export function phaseLabels(data: Pick<WorkSummary, "phases"> | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of data?.phases || []) out[p.id] = p.label;
  return out;
}

/** The note under "Where time to commit goes": the basis, your time, the
 * handoffs and the hidden phases. */
export function workBasisNote(data: WorkSummary, rangeLabel: string, hidden: ReadonlySet<string>): string {
  const lab = phaseLabels(data);
  const n = data.kpi.committed || 0;
  const basis =
    data.basis === "committed"
      ? "Over the " + n + " unit" + (n === 1 ? "" : "s") + " committed in the last " + rangeLabel + ", from first work to the commit." + (data.kpi.estimated ? " " + data.kpi.estimated + " of the commit times are estimated (recorded before commits were tracked)." : "")
      : "Nothing committed in the last " + rangeLabel + " — so far, across every unit in progress.";
  const on = data.count_after || [];
  const after = on.length
    ? " Also counted, after the commit: " + on.map((p) => (lab[p] || p).toLowerCase()).join(", ") + "."
    : " Pushing, the PR and review come after the commit and aren't counted — switch one on below to add it.";
  const me =
    data.include_me === false
      ? "Your own time is left out" + (data.excluded && data.excluded.total_s ? " (" + fmtDur(data.excluded.total_s) + " of answers, turns and time away)" : "") + ", as if you answered instantly." + after
      : "Includes your own time: answering questions, your turns and time away." + after;
  const off = [...hidden].filter((p) => !AFTER_PHASES.includes(p));
  const hid = off.length
    ? " Hidden (click a struck-out phase to bring it back): " + off.map((p) => lab[p] || p).join(", ") + (data.hidden && data.hidden.total_s ? " — " + fmtDur(data.hidden.total_s) + " left out." : ".")
    : " Click a phase below to hide it.";
  return basis + " " + me + hid;
}

/** The "Nothing recorded yet" card's line. */
export function workEmptyLine(data: Pick<WorkSummary, "tracking_since" | "include_me">): string {
  return (
    "The optimizer records every session's phase from the moment it is installed" +
    (data.tracking_since ? " (recording since " + fmtWhen(data.tracking_since) + ")" : "") +
    ". Work something through to a commit and the breakdown appears here: agent time, pre-commit hooks and limits" +
    (data.include_me === false ? "." : ", and your turns.")
  );
}

export function itemTitle(it: Pick<WorkItem, "ticket" | "name" | "branch" | "key">): string {
  const bits: string[] = [];
  if (it.ticket) bits.push(it.ticket);
  const name = it.name && it.name !== it.ticket ? it.name : "";
  if (name) bits.push(name);
  return bits.join(" · ") || it.branch || it.key;
}

export function itemLead(it: WorkItem): string {
  return it.lead_to_commit !== null && it.lead_to_commit !== undefined
    ? fmtDur(it.lead_to_commit) + " to commit" + (it.estimated ? " (est.)" : "")
    : fmtDur(it.elapsed) + " so far";
}

/** The facts line of an opened unit. */
export function itemFacts(it: WorkItem): string {
  return [
    "started " + fmtWhen(it.start),
    it.commit_at ? (it.estimated ? "committed ~" : "committed ") + fmtWhen(it.commit_at) : null,
    it.estimated ? "commit time estimated (recorded before commits were tracked)" : null,
    it.hook_runs ? it.hook_runs + " hook run" + (it.hook_runs === 1 ? "" : "s") + (it.hook_failures ? ", " + it.hook_failures + " failed" : "") : null,
    it.sessions && it.sessions.length ? "window" + (it.sessions.length === 1 ? "" : "s") + ": " + it.sessions.join(", ") : null,
    it.your_time_s ? fmtDur(it.your_time_s) + " of your time left out" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Stacked-bar pieces from `{phase: seconds}`, in the catalog's order. */
export function stackPieces(totals: Record<string, number>, labels: Record<string, string>): { phase: string; label: string; s: number; share: number }[] {
  const entries = Object.entries(totals || {}).filter(([, v]) => v > 0);
  const sum = entries.reduce((a, [, v]) => a + v, 0);
  if (!sum) return [];
  const order = Object.keys(labels);
  entries.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
  return entries.map(([phase, s]) => ({ phase, label: labels[phase] || phase, s, share: s / sum }));
}

/** The query string the Work tab asks with: the range, the project, and
 * the three switches once known (null = the saved setting). */
export function workQuery(range: string, project: string, includeMe: boolean | null, hidden: ReadonlySet<string> | null, counted: ReadonlySet<string> | null): string {
  return (
    "range=" +
    encodeURIComponent(range) +
    (project ? "&project=" + encodeURIComponent(project) : "") +
    (includeMe === null ? "" : "&include_me=" + (includeMe ? "1" : "0")) +
    (hidden === null ? "" : "&hide=" + encodeURIComponent([...hidden].join(","))) +
    (counted === null ? "" : "&count_after=" + encodeURIComponent([...counted].join(",")))
  );
}

// ---- Sent back ----------------------------------------------------------------------

export const SB_KINDS: Record<string, string> = { sent_back: "Sent back", not_verified: "Not verified", step_failed: "A step failed" };
export const SB_SURFACES: Record<string, string> = { check: "Ready to check", verify: "Verify", route: "a route's Verify" };
export const SB_INTRO = "Of the finished work you judged (Ready to check, Verify, a merged PR), how much you sent back to its agent.";
export const SB_ADVICE = "More of the agents' finished work is coming back. Tighten the checks (Verify steps, tests) before handing agents bigger jobs.";

/** "3 of 14 sent back (21%)"; no percentage below the minimum sample. */
export function sbShare(span: SbSpan | null | undefined): string {
  if (!span || !span.judged) return "nothing judged";
  const base = span.rejected + " of " + span.judged + " sent back";
  return span.enough ? base + " (" + pct(span.rate) + ")" : base;
}

/** The plain sentence under the two numbers (null when there is nothing to say). */
export function sbVerdict(sb: SentBack | null | undefined): string | null {
  if (!sb || !sb.total || !sb.total.judged) return null;
  const min = sb.min_sample || 5;
  if (sb.trend === "up") return "Up from last week.";
  if (sb.trend === "down") return "Down from last week.";
  if (sb.trend === "flat") return "About the same as last week.";
  return "Too little to compare yet: a share needs at least " + min + " judged in a week, this week and last.";
}

export function sbEmptyLine(sb: SentBack): string {
  return "Nothing judged in the last " + (sb.weeks || []).length + " weeks yet. Every Send back, Looks good, Verify answer and merged PR counts here from now on.";
}

export function sbNoteMeta(n: SentBack["notes"][number]): string {
  return [SB_KINDS[n.kind] || n.kind, n.session, n.repo, SB_SURFACES[n.surface] || "", fmtWhen(n.ts)].filter(Boolean).join(" · ");
}

// ---- Usage (the 0.24 Usage Optimizer's words) ---------------------------------------

export const USAGE_RANGES = ["24h", "7d", "30d"] as const;

export function paceWords(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined) return "too early to tell";
  if (ratio > 1.4) return "draining " + ratio.toFixed(1) + "× faster than the window";
  if (ratio > 1.15) return "a little ahead of the window (" + ratio.toFixed(1) + "×)";
  if (ratio < 0.6) return "well under pace (" + ratio.toFixed(1) + "×) — capacity going unused";
  return "on pace (" + ratio.toFixed(1) + "×)";
}

/** Pace → a tone: only "hot" (draining fast: needs you) takes a colour. */
export function paceTone(ratio: number | null | undefined): "" | "hot" | "warm" | "cold" | "ok" {
  if (ratio === null || ratio === undefined) return "";
  if (ratio > 1.4) return "hot";
  if (ratio > 1.15) return "warm";
  if (ratio < 0.6) return "cold";
  return "ok";
}

export function stateLabel(s: string): string {
  return ({ working: "agents working", idle: "agents idle", limited: "locked out (usage limit)", offline: "no sessions", unknown: "not watching" } as Record<string, string>)[s] || s;
}

export const OPT_HOW = (rangeLabel: string, windowHours: number | null | undefined) =>
  "How the score works: over the last " +
  rangeLabel +
  " a provider with a " +
  (windowHours ? windowHours + "-hour" : "rolling") +
  " window could have filled a fixed number of windows. The score is the share of that ceiling the windows you actually ran reached — a window that reset at 40% counts 0.4, one you never opened counts 0. Pace compares the share used with the share of the window elapsed: above 1× you will hit the limit before the reset; below it capacity goes unused.";

export type OptLive = { pct: number; elapsed_frac: number; projected: number; ratio: number | null; remaining_s: number; end: number; rate_pct_h?: number | null; eta_limit?: number | null; src?: string };
export type OptWeekly = OptLive;
export type OptProvider = {
  name: string;
  label: string;
  mode: string;
  window_hours?: number;
  weekly_hours?: number;
  live?: OptLive | null;
  weekly?: OptWeekly | null;
  score?: { score: number | null; windows: number; avg_fill: number | null; ceiling: number; basis?: string };
  calibration?: { capacity?: number };
  advice?: { title: string; text: string; level?: string }[];
  windows?: { start: number; end: number; final_pct: number; attended_share: number; live?: boolean }[];
  timeline?: { t: number; state: string; att?: boolean; pct?: number | null }[];
  split?: { attended?: Record<string, number>; unattended?: Record<string, number>; total?: number; unknown?: number };
  tokens?: { t: number; tokens: number }[];
};
export type OptSummary = { error?: string; now: number; period_s: number; bucket_s: number; overall: number | null; attended_now: boolean; attended_s: number; providers: OptProvider[] };

/** Live-window facts: "burning 12%/h · limit in 1h 5m · estimated (budget)". */
export function liveFacts(live: OptLive, now: number): string {
  const facts: string[] = [];
  if (live.rate_pct_h !== null && live.rate_pct_h !== undefined) facts.push("burning " + live.rate_pct_h.toFixed(live.rate_pct_h < 10 ? 1 : 0) + "%/h");
  if (live.eta_limit) facts.push("limit in " + fmtDur(live.eta_limit - now));
  else facts.push("projected " + Math.round(live.projected) + "% at reset");
  if (live.src && live.src !== "live") facts.push("estimated (" + live.src + ")");
  return facts.join(" · ");
}

export function weeklyFacts(w: OptWeekly, now: number): string {
  const facts = [w.pct >= 100 ? "cap reached — locked out until the reset" : w.ratio !== null && w.ratio !== undefined ? paceWords(w.ratio) : "too early to tell"];
  if (w.pct >= 100) {
    /* nothing to project */
  } else if (w.eta_limit) facts.push("runs out in " + fmtDur(w.eta_limit - now) + ", " + fmtDur(w.end - w.eta_limit) + " before the reset");
  else facts.push("projected " + Math.round(w.projected) + "% at reset");
  return facts.join(" · ");
}

export function scoreNote(p: OptProvider, rangeLabel: string): string {
  const s = p.score;
  if (!s || s.score === null || s.score === undefined) return "Appears after the first window reset the optimizer has watched.";
  return (
    s.windows +
    " window" +
    (s.windows === 1 ? "" : "s") +
    " reset in the last " +
    rangeLabel +
    (s.avg_fill !== null && s.avg_fill !== undefined ? ", filled " + Math.round(s.avg_fill) + "% on average" : "") +
    ". Ceiling: " +
    Math.round(s.ceiling * 10) / 10 +
    " windows could have been filled."
  );
}

/** Where a percent came from when the provider's own meter did not answer. */
export function basisNote(p: OptProvider): string | null {
  const basis = (p.score && p.score.basis) || (p.live && p.live.src) || "";
  if (!basis || basis === "live") return null;
  const cap = p.calibration?.capacity ? "$" + Math.round(p.calibration.capacity) : "";
  return (
    (
      {
        budget: "No live meter: percent is the window's estimated API cost against your window budget (" + cap + ").",
        learned: "No live meter: percent is the window's estimated API cost against what a window cost when you last hit the limit (" + cap + ").",
        provisional: "No live meter and no lockout seen yet: percent is relative to your most expensive window so far (" + cap + "). It firms up after the first lockout, or set a window budget in Settings.",
        estimate: "Some readings are transcript estimates, not the provider's own meter.",
      } as Record<string, string>
    )[basis] || "Readings are estimates, not the provider's own meter."
  );
}

/** The mini card's line on Overall. */
export function miniLine(p: OptProvider): string {
  if (p.mode !== "windowed") return "pay-per-token";
  return p.live ? Math.round(p.live.pct) + "% of this window · " + paceWords(p.live.ratio) : "no active window";
}

/** The Usage head: "Capacity used, last 7 days" and its line. */
export function optHead(data: OptSummary, rangeLabel: string): { title: string; line: string } {
  const scored = (data.providers || []).filter((p) => p.score && p.score.score !== null).length;
  if (data.overall === null || data.overall === undefined)
    return { title: "No score yet", line: "The score appears after the first plan window the optimizer watched resets." };
  return {
    title: "Capacity used, last " + rangeLabel,
    line: "Mean across " + scored + " provider" + (scored === 1 ? "" : "s") + ". Every window that resets below 100% is capacity gone for good.",
  };
}

export const SPLIT_ROWS = ["working", "idle", "limited", "offline"] as const;
export const SPLIT_LABEL: Record<string, string> = { working: "Agents working", idle: "Agents idle", limited: "Locked out", offline: "No sessions" };

// ---- Projects ------------------------------------------------------------------------

/** The checks cell: words and whether it means "failed". */
export function checksCell(r: ProjectRow): { text: string; tone: "" | "done" | "danger" | "muted" } {
  if (r.github.state === "no_token") return { text: "Connect GitHub to see checks", tone: "muted" };
  if (r.github.state === "no_remote") return { text: "Not on GitHub", tone: "muted" };
  if (r.github.state === "no_copy") return { text: "Not on this computer", tone: "muted" };
  if (r.github.state !== "connected") return { text: r.github.state === "error" ? "Couldn't ask GitHub" : "—", tone: "muted" };
  switch (r.checks) {
    case "ok":
      return { text: "passing", tone: "done" };
    case "failed":
      return { text: "failing", tone: "danger" };
    case "pending":
      return { text: "running", tone: "" };
    case "none":
      return { text: "no checks", tone: "muted" };
    default:
      return { text: r.checks_why || "unknown", tone: "muted" };
  }
}

export function lastMergeCell(r: ProjectRow, now: number): string {
  if (!r.last_merge) return "—";
  return agoWords(r.last_merge.at, now) + (r.last_merge.number ? " · #" + r.last_merge.number : "");
}

/** "25% · 2 of 8"; "—" with nothing judged. */
export function sentBackCell(r: ProjectRow): string {
  const { rejected, judged } = r.sent_back;
  if (!judged) return "—";
  return pct(rejected / judged) + " · " + rejected + " of " + judged;
}

export function verifyCell(r: ProjectRow): { passed: string; failed: string } {
  const { passed, failed } = r.verify;
  if (!passed && !failed) return { passed: "—", failed: "" };
  if (!passed) return { passed: "", failed: failed + " failed" };
  return { passed: passed + " passed", failed: failed ? failed + " failed" : "" };
}

export function prsFailingCell(r: ProjectRow): string {
  if (r.github.state !== "connected" || r.prs_failing === null) return "—";
  return String(r.prs_failing);
}

// ---- CSV ------------------------------------------------------------------------------

/** One CSV field: quoted when it holds a comma, a quote or a line break;
 * a leading = + - @ is prefixed with ' so a spreadsheet does not run it. */
export function csvField(v: unknown): string {
  let s = v === null || v === undefined ? "" : String(v);
  if (/^[=+\-@]/.test(s)) s = "'" + s;
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

export function toCsv(rows: ReadonlyArray<ReadonlyArray<unknown>>): string {
  return rows.map((r) => r.map(csvField).join(",")).join("\r\n") + "\r\n";
}

export const secs = (v: number | null | undefined) => (v === null || v === undefined ? "" : Math.round(v));

export function projectsCsv(rows: ProjectRow[]): string[][] {
  return [
    ["Project", "Checks on main", "Open PRs with failing checks", "Last merge", "Merged this week", "Sent back", "Judged", "Median time to commit (s)", "p90 time to commit (s)", "Verify passed", "Verify failed", "Couldn't do"],
    ...rows.map((r) => [
      r.name,
      checksCell(r).text,
      prsFailingCell(r) === "—" ? "" : prsFailingCell(r),
      r.last_merge ? new Date(r.last_merge.at * 1000).toISOString() : "",
      String(r.merged_week),
      String(r.sent_back.rejected),
      String(r.sent_back.judged),
      String(secs(r.median_to_commit)),
      String(secs(r.p90_to_commit)),
      String(r.verify.passed),
      String(r.verify.failed),
      String(r.couldnt_do),
    ]),
  ];
}

export function workCsv(data: WorkSummary): string[][] {
  const lab = phaseLabels(data);
  return [
    ["Unit", "Project", "Branch", "Status", "Started", "Committed", "Time to commit (s)", "Active time to commit (s)", ...Object.keys(lab).map((p) => lab[p] + " (s)")],
    ...(data.items || []).map((it) => [
      itemTitle(it),
      it.repo,
      it.branch,
      STATUS_WORDS[it.status] || it.status,
      new Date(it.start * 1000).toISOString(),
      it.commit_at ? new Date(it.commit_at * 1000).toISOString() : "",
      String(secs(it.lead_to_commit)),
      String(secs(it.active_to_commit)),
      ...Object.keys(lab).map((p) => String(secs(it.to_commit?.[p]))),
    ]),
  ];
}

export function sentBackCsv(sb: SentBack): string[][] {
  return [
    ["Week ending", "Sent back", "Judged", "Share"],
    ...(sb.weeks || []).map((w) => [new Date(w.end * 1000).toISOString().slice(0, 10), String(w.rejected), String(w.judged), w.judged && w.rate !== null ? pct(w.rate) : ""]),
  ];
}

export function usageCsv(data: OptSummary): string[][] {
  const rows: string[][] = [["Agent", "Window reset", "Used (%)", "With you at the keyboard (%)"]];
  for (const p of data.providers || []) for (const w of p.windows || []) rows.push([p.label, new Date(w.end * 1000).toISOString(), String(w.final_pct), String(Math.round(w.attended_share * 100))]);
  return rows;
}
