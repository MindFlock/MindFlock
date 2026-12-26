/** Ports the pure usage/cost helpers from 050-usage-cost.js: per-session
 * headline + breakdown rows, plan-window helpers (isPlanMode / planStripRows /
 * windowPillText / fmtResetIn — a weekly-only plan's headline is its weekly
 * limit, never a 5-hour countdown), period rows, provider summary rows, and the
 * usage-note texts (verbatim). The /api/usage payload itself comes from
 * useUsage() in state/queries.ts — no fetching happens here. */

import type { Instance, UsageResponse } from "../../api/types";
import { fmtDurationShort, fmtTokens, fmtUsd, provLabel } from "../../lib/format";

// --- /api/usage payload shapes (what the server actually sends) ----------- //
// api/types.ts keeps UsageResponse deliberately loose; these are the fields
// the usage UI interprets ({day,week,month,year,mode,window,providers,default}).

export interface UsageAgg {
  cost: number;
  in: number;
  out: number;
  cache_read: number;
  cache_write: number;
}

export interface PlanWindowGroup {
  label?: string | null;
  percent_used?: number | null;
  end?: number | null;
}

export interface PlanMeter {
  percent_used?: number | null;
  end?: number | null;
}

export interface PlanWindow {
  end?: number | null;
  /** "live" = the provider's own meter; anything else is our estimate. */
  source?: string | null;
  /** Which window the headline (percent_used/end) is: "session" = the 5-hour
   * window; "weekly" = a plan with only a weekly limit (no 5-hour window, so
   * no 5-hour countdown anywhere). Absent = "session". */
  window_kind?: "session" | "weekly" | null;
  percent_used?: number | null;
  cost?: number | null;
  groups?: PlanWindowGroup[] | null;
  session?: PlanMeter | null;
  weekly?: PlanMeter | null;
  weekly_opus?: PlanMeter | null;
  /** Per-model weekly limits (the endpoint's "weekly_scoped" rows). */
  weekly_models?: Array<PlanMeter & { label: string }> | null;
  extra?: { used: number; limit: number } | null;
  /** When the live reading was taken (epoch s), and whether it is old: the
   * meter is shared per machine and backs off on a 429, serving the last
   * good reading meanwhile. */
  fetched_at?: number | null;
  stale?: boolean | null;
  backoff_until?: number | null;
}

export type PeriodTotals = {
  day?: UsageAgg;
  week?: UsageAgg;
  month?: UsageAgg;
  year?: UsageAgg;
};

export interface UsageProviderEntry {
  name: string;
  label: string;
  mode?: string | null;
  window?: PlanWindow | null;
  window_note?: string | null;
  periods?: PeriodTotals | null;
  /** Per-account breakdown (auth profiles): present only when the provider
   * has account profiles configured. `id` "default" = the ambient login. */
  accounts?: Array<{ id: string; label: string; periods?: PeriodTotals | null }>;
  /** "YYYY-MM-DD": this provider's year includes approximate days before it
   * (kept from an older ledger whose transcripts are gone). */
  estimated_before?: string | null;
}

export interface UsageWindows extends PeriodTotals {
  providers?: UsageProviderEntry[];
  default?: string | null;
  /** Combined counterpart of UsageProviderEntry.estimated_before. */
  year_estimated_before?: string | null;
}

/** Interpret the loosely-typed useUsage() payload as the shape above. */
export function asUsageWindows(data: UsageResponse | null | undefined): UsageWindows | null {
  return data ? (data as unknown as UsageWindows) : null;
}

// [label, value] rows; the optional third entry is an extra class ("wrap")
// on the value cell, same as _usageTableEl's r[2].
export type UsageRowData = [string, string] | [string, string, string];

// --- Notes (plain words: what each number is, over which time, and what
// happens at 100%; the workspace sweep's follow-up, 2026-12-15) ----------- //

export const USAGE_NOTE =
  "What the sessions open now have used so far. Each reply re-reads the " +
  "whole conversation, so \"Re-read from cache\" is much bigger than what was " +
  "typed. Cost is an estimate at today's API prices.";

export const USAGE_WINDOW_NOTE: Record<"day" | "week" | "month" | "year", string> = {
  day: "The last 24 hours, every session, open or closed. Cost is an estimate at API prices.",
  week: "The last 7 days, every session, open or closed. Cost is an estimate at API prices.",
  month: "The last 30 days, every session, open or closed. Cost is an estimate at API prices.",
  year: "The last 12 months, every session, open or closed. Cost is an estimate at API prices.",
};

// Shown alongside the breakdown when the default CLI runs on a subscription
// plan (mode "windowed" from /api/usage): marginal spend is $0 there, so
// dollars are only an API-equivalent yardstick.
export const USAGE_NOTE_PLAN =
  "Your plan has a fixed price, so these dollars are not a bill: they are " +
  "what the same use would cost at API prices. The % is how much of your " +
  "plan's limit is used; at 100% the agent stops until the limit starts " +
  "over (with extra usage on, it keeps going and you pay for it). " +
  "\"Estimate\" means it is worked out from your budget in Settings, not read " +
  "from your plan's own meter.";

/** The metered tab's note when the provider sends none of its own. */
export const USAGE_NOTE_METERED =
  "Runs on your own API key: you pay for each use, and there is no plan limit to run out of.";

/** The By account table's note. */
export const USAGE_NOTE_ACCOUNTS = "Split by account from the day you added accounts; earlier days count only in the total.";

/** The popover's tabs: every agent together, then one per agent. */
export const USAGE_ALL_TAB = "All agents";

/** The row labels for tokens and cost, one set for every usage table (the
 * top bar's popover and a session's own). */
export const USAGE_LABEL = {
  planCost: "Cost at API prices",
  cost: "Estimated cost",
  context: "Conversation size",
  in: "Tokens sent",
  out: "Tokens written",
  cacheRead: "Re-read from cache",
  cacheWrite: "Saved to cache",
  model: "Model",
} as const;

/** The caveat under the Year figure when part of it is an estimate, or null.
 * Only the year can reach back to days the older ledger approximated. */
export function yearEstimateNote(
  period: string,
  estimatedBefore: string | null | undefined,
): string | null {
  if (period !== "year" || !estimatedBefore) return null;
  return "Days before " + estimatedBefore + " are estimates.";
}

// --- Periods --------------------------------------------------------------- //

export type UsagePeriodKey = "session" | "day" | "week" | "month" | "year";

/** Each period's button: the sessions open now, then rolling spans. */
export const USAGE_PERIODS: ReadonlyArray<readonly [UsagePeriodKey, string]> = [
  ["session", "Open now"],
  ["day", "24 hours"],
  ["week", "7 days"],
  ["month", "30 days"],
  ["year", "12 months"],
];

export const ZERO_AGG: UsageAgg = { cost: 0, in: 0, out: 0, cache_read: 0, cache_write: 0 };

// --- Per-session helpers ---------------------------------------------------- //

/** The headline's three parts, separately, so a narrow pane head can drop
 * the provider and the context fill and keep the cost. `prov` and `ctx` are
 * "" when there is nothing to say; `cost` is always set. */
export function usageHeadParts(info: Instance): { prov: string; cost: string; ctx: string } {
  const win = info.tokens_ctx_window || 0;
  return {
    prov: provLabel(info.provider),
    cost: "~" + fmtUsd(info.tokens_cost || 0),
    ctx: win ? fmtTokens(info.tokens_ctx || 0) + "/" + fmtTokens(win) : "",
  };
}

/** Collapsed headline for one session: "Codex · ~$0.62 · 128k/200k". The
 * provider prefix tells you at a glance exactly who is serving this window. */
export function usageHeadline(info: Instance): string {
  const { prov, cost, ctx } = usageHeadParts(info);
  return [prov, cost, ctx].filter(Boolean).join(" · ");
}

/** [label, value] rows for the expanded dropdown of one session. `plan` is
 * isPlanMode(usage) — on a subscription plan the per-session dollars aren't
 * billed spend, just the API-equivalent yardstick (still useful — it's how
 * you spot which session eats the window). */
export function usageRows(info: Instance, plan = false): UsageRowData[] {
  const rows: UsageRowData[] = [
    [plan ? USAGE_LABEL.planCost : USAGE_LABEL.cost, "~" + fmtUsd(info.tokens_cost || 0)],
  ];
  const win = info.tokens_ctx_window || 0;
  if (win) {
    const used = info.tokens_ctx || 0;
    rows.push([
      USAGE_LABEL.context,
      fmtTokens(used) + " / " + fmtTokens(win) + " (" + Math.round((100 * used) / win) + "%)",
    ]);
  }
  rows.push([USAGE_LABEL.in, (info.tokens_in || 0).toLocaleString()]);
  rows.push([USAGE_LABEL.out, (info.tokens || 0).toLocaleString()]);
  rows.push([USAGE_LABEL.cacheRead, (info.tokens_cache_read || 0).toLocaleString()]);
  rows.push([USAGE_LABEL.cacheWrite, (info.tokens_cache_write || 0).toLocaleString()]);
  if (info.tokens_model) rows.push([USAGE_LABEL.model, info.tokens_model]);
  return rows;
}

// --- Plan-window helpers ----------------------------------------------------- //

/** "2h 11m" / "~7m" until an epoch-seconds deadline; "now" once past. */
export function fmtResetIn(endEpochSec: number): string {
  const ms = endEpochSec * 1000 - Date.now();
  return ms <= 0 ? "now" : fmtDurationShort(ms);
}

/** True when any reported provider runs on a subscription plan (windowed). */
export function isPlanMode(usage: UsageWindows | null | undefined): boolean {
  return usageProviders(usage).some((p) => p.mode === "windowed");
}

/** Per-provider usage entries from /api/usage ({name,label,mode,window,
 * window_note}). */
export function usageProviders(usage: UsageWindows | null | undefined): UsageProviderEntry[] {
  return usage && Array.isArray(usage.providers) ? usage.providers : [];
}

/** True when the window's headline is a WEEKLY limit (a plan with no 5-hour
 * window). */
export function isWeekly(w: PlanWindow | null | undefined): boolean {
  return !!w && w.window_kind === "weekly";
}

/** "2d 4h" for a weekly reset, falling back to fmtResetIn under a day. */
export function fmtResetInDays(endEpochSec: number): string {
  const ms = endEpochSec * 1000 - Date.now();
  if (ms < 86_400_000) return fmtResetIn(endEpochSec);
  const h = Math.round(ms / 3_600_000);
  return Math.floor(h / 24) + "d " + (h % 24) + "h";
}

/** A weekly reset as weekday + time in the user's locale: "Tue 9:00 AM". */
export function fmtWeeklyReset(endEpochSec: number): string {
  return new Date(endEpochSec * 1000).toLocaleString([], {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** "as of 12 min ago" when the live reading is stale (served from the shared
 * cache through a backoff), else null. */
export function staleLabel(w: PlanWindow | null | undefined, nowMs: number = Date.now()): string | null {
  if (!w || !w.stale || !w.fetched_at) return null;
  const min = Math.max(1, Math.round((nowMs - w.fetched_at * 1000) / 60000));
  if (min < 90) return "as of " + min + " min ago";
  return "as of " + Math.round(min / 60) + " h ago";
}

function credits(w: PlanWindow): string | null {
  // Window exhausted + extra-usage credits flowing: the one moment on a plan
  // where tokens ARE real billed dollars — say so.
  if (w.percent_used != null && w.percent_used >= 99.5 && w.extra && w.extra.limit) {
    return "on credits ($" + w.extra.used.toFixed(0) + ")";
  }
  return null;
}

/** The pill's window text after "<Label> usage: ", or null when no window is
 * active:
 *   session  ->  "94% left · resets 3h 15m"
 *   weekly   ->  "65% left this week · resets Tue 9:00 AM"   (never a 5-hour countdown) */
export function windowPillText(w: PlanWindow | null | undefined): string | null {
  if (!w) return null;
  const onCredits = credits(w);
  if (isWeekly(w)) {
    if (!w.end && w.percent_used == null) return null;
    // What is LEFT, like every other window: "Week 81%" read as either.
    const head =
      onCredits ||
      (w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% left this week" : "This week");
    return w.end ? head + " · resets " + fmtWeeklyReset(w.end) : head;
  }
  if (!w.end) return null;
  if (onCredits) return onCredits + " · resets " + fmtResetIn(w.end);
  const left = w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% left · " : "";
  return left + "resets " + fmtResetIn(w.end);
}

/** The top-bar gauge's number and meter for a plan window: the share USED
 * (the meter fills as it does, like CPU and Memory beside it), amber from
 * 80% and red from 95%; "credits" once extra-usage credits are flowing; "—"
 * with no window open yet. The tooltip keeps the pill's words ("58% left ·
 * resets in 2h"). */
export function windowGauge(w: PlanWindow | null | undefined): { share: number | null; value: string; tone: "" | "warn" | "crit" } {
  if (!w) return { share: null, value: "—", tone: "" };
  if (credits(w)) return { share: 1, value: "credits", tone: "crit" };
  const pu = w.percent_used;
  if (pu == null) return { share: null, value: "—", tone: "" };
  const used = Math.max(0, Math.min(100, pu));
  return { share: used / 100, value: Math.round(used) + "%", tone: used >= 95 ? "crit" : used >= 80 ? "warn" : "" };
}

/** The single-provider view's heading suffix: what the plan meters. */
export function planHeadLabel(w: PlanWindow | null | undefined): string {
  return isWeekly(w) ? "weekly limit" : "5-hour limit";
}

/** A provider tab's heading: "Claude · 5-hour limit", "Aider · pay per use". */
export function providerHead(p: UsageProviderEntry): string {
  return p.label + " · " + (p.mode === "windowed" ? planHeadLabel(p.window) : "pay per use");
}

function meterValue(m: PlanMeter, weekday: boolean): string {
  let v = m.percent_used != null ? m.percent_used.toFixed(0) + "% used" : "in use";
  if (m.end) {
    v +=
      " · starts over " +
      (weekday
        ? new Date(m.end * 1000).toLocaleDateString([], { weekday: "short" })
        : fmtWeeklyReset(m.end));
  }
  return v;
}

function modelRows(w: PlanWindow, weekday: boolean): UsageRowData[] {
  return (w.weekly_models || [])
    .filter((m) => m && m.label && (m.percent_used != null || m.end))
    .map((m) => [m.label + " this week", meterValue(m, weekday)] as UsageRowData);
}

/** [label, value] rows describing ONE plan window (used %, reset, weekly cap,
 * billed extra-usage) — shared by the per-provider tab and, compactly, the
 * combined view. `w` is a provider's `.window` (may be null = fresh/idle).
 * A weekly-only plan (window_kind "weekly") leads with the weekly meter and
 * shows no 5-hour rows at all; a plan with both shows the session first. */
export function planStripRows(w: PlanWindow | null | undefined): UsageRowData[] {
  const rows: UsageRowData[] = [];
  const live = !!w && w.source === "live"; // provider's own meter vs our estimate
  const est = live ? "" : " (estimate)";
  if (w && isWeekly(w)) {
    if (w.percent_used != null) {
      rows.push(["Weekly limit used", w.percent_used.toFixed(0) + "%" + est]);
    } else {
      rows.push(["Weekly limit used", "not known yet — your plan's meter can't be read right now", "wrap"]);
    }
    if (w.end) rows.push(["Week starts over", fmtWeeklyReset(w.end) + " (in " + fmtResetInDays(w.end) + ")"]);
    if (w.cost != null) rows.push(["This week at API prices", "~" + fmtUsd(w.cost)]);
    if (w.weekly_opus && (w.weekly_opus.percent_used != null || w.weekly_opus.end)) {
      rows.push(["Opus this week", meterValue(w.weekly_opus, false)]);
    }
    modelRows(w, false).forEach((r) => rows.push(r));
  } else if (w && w.end) {
    if (w.groups && w.groups.length) {
      // Per-model-group quotas (Antigravity): one row per group beats a
      // single ambiguous "plan window" number.
      w.groups.forEach((g) => {
        if (g.percent_used == null && !g.end) return;
        let v = g.percent_used != null ? g.percent_used.toFixed(0) + "% used" : "in use";
        if (g.end) v += " · starts over in " + fmtResetIn(g.end);
        rows.push([g.label || "Limit", v]);
      });
    } else if (w.percent_used != null) {
      rows.push(["5-hour limit used", w.percent_used.toFixed(0) + "%" + est]);
    }
    if (!(w.groups && w.groups.length)) {
      const at = new Date(w.end * 1000).toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit",
      });
      rows.push(["5 hours start over", at + " (in " + fmtResetIn(w.end) + ")"]);
    }
    if (w.cost != null) rows.push(["These 5 hours at API prices", "~" + fmtUsd(w.cost)]);
    if (w.weekly && w.weekly.percent_used != null) {
      rows.push(["Weekly limit used", meterValue(w.weekly, true)]);
    }
    if (w.weekly_opus && w.weekly_opus.percent_used != null) {
      rows.push(["Opus this week", meterValue(w.weekly_opus, true)]);
    }
    modelRows(w, true).forEach((r) => rows.push(r));
  } else {
    rows.push(["5-hour limit", "not started — your next message starts it", "wrap"]);
    return rows;
  }
  if (w.extra && w.extra.limit) {
    rows.push([
      "Extra usage you pay for",
      "$" + w.extra.used.toFixed(0) + " of $" + w.extra.limit.toFixed(0) + " this month",
    ]);
  }
  const stale = staleLabel(w);
  if (stale) rows.push(["Numbers from", stale.replace(/^as of /, "")]);
  return rows;
}

// --- Overall breakdown helpers ---------------------------------------------- //

/** Token/cost rows for one period. `sessionAgg` covers the live "session"
 * period (summed from current panes); `periods` is the {day,week,month,year}
 * history object (combined top-level, or one provider's own `.periods`).
 * `plan` picks the cost label (API-equivalent yardstick on a subscription). */
export function periodRows(
  sessionAgg: UsageAgg | null | undefined,
  periods: PeriodTotals | null | undefined,
  period: UsagePeriodKey,
  plan: boolean,
): UsageRowData[] {
  const t = period === "session" ? sessionAgg : periods && periods[period];
  if (!t) return [["Nothing recorded yet", ""]];
  return [
    [plan ? USAGE_LABEL.planCost : USAGE_LABEL.cost, "~" + fmtUsd(t.cost || 0)],
    [USAGE_LABEL.in, (t.in || 0).toLocaleString()],
    [USAGE_LABEL.out, (t.out || 0).toLocaleString()],
    [USAGE_LABEL.cacheRead, (t.cache_read || 0).toLocaleString()],
    [USAGE_LABEL.cacheWrite, (t.cache_write || 0).toLocaleString()],
  ];
}

/** What the sessions open now used, summed (the "Open now" span): their
 * cost and their four kinds of tokens. */
export function openNowAgg(
  instances: ReadonlyArray<{ tokens_cost?: number | null; tokens_in?: number | null; tokens?: number | null; tokens_cache_read?: number | null; tokens_cache_write?: number | null }>,
): UsageAgg {
  const a: UsageAgg = { ...ZERO_AGG };
  for (const i of instances) {
    a.cost += i.tokens_cost || 0;
    a.in += i.tokens_in || 0;
    a.out += i.tokens || 0;
    a.cache_read += i.tokens_cache_read || 0;
    a.cache_write += i.tokens_cache_write || 0;
  }
  return a;
}

/** Usage history's table (SPEC §5.5.1, §12.2 U2): one row per span (Open
 * now, 24 hours, 7 days, 30 days, 12 months), each with its cost and the four
 * kinds of tokens: sent, written, re-read from cache, saved to cache. A span
 * with nothing recorded says so. Pure. */
export const HISTORY_COLUMNS = ["Cost", "Sent", "Written", "Re-read", "Saved to cache"] as const;
export interface HistoryRow {
  span: string;
  /** null: nothing recorded for this span yet. */
  cells: string[] | null;
}
export function historyRows(open: UsageAgg | null, periods: PeriodTotals | null | undefined): HistoryRow[] {
  return USAGE_PERIODS.map(([k, span]) => {
    const t = k === "session" ? open : periods && periods[k];
    if (!t || (k === "session" && !t.cost && !t.in && !t.out && !t.cache_read && !t.cache_write)) return { span, cells: null };
    return { span, cells: ["~" + fmtUsd(t.cost || 0), fmtTokens(t.in || 0), fmtTokens(t.out || 0), fmtTokens(t.cache_read || 0), fmtTokens(t.cache_write || 0)] };
  });
}

/** One compact "remaining" line for a provider in the combined view. */
export function providerSummaryRow(p: UsageProviderEntry): UsageRowData {
  if (p.mode === "windowed") {
    const w = p.window;
    if (w && isWeekly(w) && (w.end || w.percent_used != null)) {
      const left =
        w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% left this week" : "this week";
      return [p.label, w.end ? left + " · starts over " + fmtWeeklyReset(w.end) : left];
    }
    if (w && w.end) {
      const left =
        w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% of 5 hours left" : "in use";
      return [p.label, left + " · starts over in " + fmtResetIn(w.end)];
    }
    return [p.label, "nothing used yet"];
  }
  return [p.label, "pay per use (your API key)"];
}

// --- localStorage persistence (same keys as the vanilla app) --------------- //

export function loadUsagePeriod(): UsagePeriodKey {
  try {
    const raw = localStorage.getItem("mindflock.usagePeriod") || "session";
    return USAGE_PERIODS.some(([k]) => k === raw) ? (raw as UsagePeriodKey) : "session";
  } catch {
    return "session";
  }
}

export function saveUsagePeriod(key: UsagePeriodKey): void {
  try {
    localStorage.setItem("mindflock.usagePeriod", key);
  } catch {
    /* ignore */
  }
}

/** Selected tab in the overall-usage popover: "combined" or "p:<provider>". */
export function loadUsageTab(): string {
  try {
    return localStorage.getItem("mindflock.usageTab") || "combined";
  } catch {
    return "combined";
  }
}

export function saveUsageTab(key: string): void {
  try {
    localStorage.setItem("mindflock.usageTab", key);
  } catch {
    /* ignore */
  }
}
