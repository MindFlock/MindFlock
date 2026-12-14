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

// --- Notes (verbatim from the vanilla fragment) ---------------------------- //

export const USAGE_NOTE =
  "Totals are cumulative across every turn — each turn re-reads " +
  "the whole context, so cache-read dwarfs real input. Cost is estimated from " +
  "daily feed prices.";

export const USAGE_WINDOW_NOTE: Record<"day" | "week" | "month" | "year", string> = {
  day: "Rolling last 24 hours across all sessions. Cost estimated from daily feed prices.",
  week: "Rolling last 7 days across all sessions. Cost estimated from daily feed prices.",
  month: "Rolling last 30 days across all sessions. Cost estimated from daily feed prices.",
  year: "Rolling last 365 days across all sessions. Cost estimated from daily feed prices.",
};

// Shown alongside the breakdown when the default CLI runs on a subscription
// plan (mode "windowed" from /api/usage): marginal spend is $0 there, so
// dollars are only an API-equivalent yardstick.
export const USAGE_NOTE_PLAN =
  "You're on a subscription plan — dollar figures are " +
  "API-equivalent estimates of what this usage would cost pay-per-token, not " +
  "billed spend. Window % is estimated against your budget in Settings; the " +
  "provider's real server-side meter may differ.";

/** The caveat under the Year figure when part of it is an estimate, or null.
 * Only the year can reach back to days the older ledger approximated. */
export function yearEstimateNote(
  period: string,
  estimatedBefore: string | null | undefined,
): string | null {
  if (period !== "year" || !estimatedBefore) return null;
  return "Includes estimates before " + estimatedBefore + ".";
}

// --- Periods --------------------------------------------------------------- //

export type UsagePeriodKey = "session" | "day" | "week" | "month" | "year";

export const USAGE_PERIODS: ReadonlyArray<readonly [UsagePeriodKey, string]> = [
  ["session", "Session"],
  ["day", "Day"],
  ["week", "Week"],
  ["month", "Month"],
  ["year", "Year"],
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
    [plan ? "≈ API-equiv. cost" : "Est. cost", "~" + fmtUsd(info.tokens_cost || 0)],
  ];
  const win = info.tokens_ctx_window || 0;
  if (win) {
    const used = info.tokens_ctx || 0;
    rows.push([
      "Context",
      fmtTokens(used) + " / " + fmtTokens(win) + " (" + Math.round((100 * used) / win) + "%)",
    ]);
  }
  rows.push(["Input", (info.tokens_in || 0).toLocaleString()]);
  rows.push(["Output", (info.tokens || 0).toLocaleString()]);
  rows.push(["Cache read", (info.tokens_cache_read || 0).toLocaleString()]);
  rows.push(["Cache write", (info.tokens_cache_write || 0).toLocaleString()]);
  if (info.tokens_model) rows.push(["Model", info.tokens_model]);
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
  return isWeekly(w) ? "weekly limit" : "plan window";
}

function meterValue(m: PlanMeter, weekday: boolean): string {
  let v = m.percent_used != null ? m.percent_used.toFixed(0) + "% used" : "active";
  if (m.end) {
    v +=
      " · resets " +
      (weekday
        ? new Date(m.end * 1000).toLocaleDateString([], { weekday: "short" })
        : fmtWeeklyReset(m.end));
  }
  return v;
}

function modelRows(w: PlanWindow, weekday: boolean): UsageRowData[] {
  return (w.weekly_models || [])
    .filter((m) => m && m.label && (m.percent_used != null || m.end))
    .map((m) => ["Weekly (" + m.label + ")", meterValue(m, weekday)] as UsageRowData);
}

/** [label, value] rows describing ONE plan window (used %, reset, weekly cap,
 * billed extra-usage) — shared by the per-provider tab and, compactly, the
 * combined view. `w` is a provider's `.window` (may be null = fresh/idle).
 * A weekly-only plan (window_kind "weekly") leads with the weekly meter and
 * shows no 5-hour rows at all; a plan with both shows the session first. */
export function planStripRows(w: PlanWindow | null | undefined): UsageRowData[] {
  const rows: UsageRowData[] = [];
  const live = !!w && w.source === "live"; // provider's own meter vs our estimate
  if (w && isWeekly(w)) {
    if (w.percent_used != null) {
      rows.push(["Weekly limit used", w.percent_used.toFixed(0) + "%" + (live ? "" : " (est.)")]);
    } else {
      rows.push(["Weekly limit used", "not known yet — the live meter is unavailable", "wrap"]);
    }
    if (w.end) rows.push(["Week resets", fmtWeeklyReset(w.end) + " (in " + fmtResetInDays(w.end) + ")"]);
    if (w.cost != null) rows.push(["Week cost (≈API)", "~" + fmtUsd(w.cost)]);
    if (w.weekly_opus && (w.weekly_opus.percent_used != null || w.weekly_opus.end)) {
      rows.push(["Weekly (Opus)", meterValue(w.weekly_opus, false)]);
    }
    modelRows(w, false).forEach((r) => rows.push(r));
  } else if (w && w.end) {
    if (w.groups && w.groups.length) {
      // Per-model-group quotas (Antigravity): one row per group beats a
      // single ambiguous "plan window" number.
      w.groups.forEach((g) => {
        if (g.percent_used == null && !g.end) return;
        let v = g.percent_used != null ? g.percent_used.toFixed(0) + "% used" : "active";
        if (g.end) v += " · resets " + fmtResetIn(g.end);
        rows.push([g.label || "Quota", v]);
      });
    } else if (w.percent_used != null) {
      rows.push(["Plan window used", w.percent_used.toFixed(0) + "%" + (live ? "" : " (est.)")]);
    }
    if (!(w.groups && w.groups.length)) {
      const at = new Date(w.end * 1000).toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit",
      });
      rows.push(["Window resets", at + " (in " + fmtResetIn(w.end) + ")"]);
    }
    if (w.cost != null) rows.push(["Window cost (≈API)", "~" + fmtUsd(w.cost)]);
    if (w.weekly && w.weekly.percent_used != null) {
      rows.push(["Weekly cap", meterValue(w.weekly, true)]);
    }
    if (w.weekly_opus && w.weekly_opus.percent_used != null) {
      rows.push(["Weekly (Opus)", meterValue(w.weekly_opus, true)]);
    }
    modelRows(w, true).forEach((r) => rows.push(r));
  } else {
    rows.push(["Plan window", "fresh — your next message starts a new one", "wrap"]);
    return rows;
  }
  if (w.extra && w.extra.limit) {
    rows.push([
      "Extra usage (billed)",
      "$" + w.extra.used.toFixed(0) + " / $" + w.extra.limit.toFixed(0) + " this month",
    ]);
  }
  const stale = staleLabel(w);
  if (stale) rows.push(["Live reading", stale]);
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
  if (!t) return [["—", "no data yet"]];
  return [
    [plan ? "≈ API-equiv. cost" : "Est. cost", "~" + fmtUsd(t.cost || 0)],
    ["Input", (t.in || 0).toLocaleString()],
    ["Output", (t.out || 0).toLocaleString()],
    ["Cache read", (t.cache_read || 0).toLocaleString()],
    ["Cache write", (t.cache_write || 0).toLocaleString()],
  ];
}

/** One compact "remaining" line for a provider in the combined view. */
export function providerSummaryRow(p: UsageProviderEntry): UsageRowData {
  if (p.mode === "windowed") {
    const w = p.window;
    if (w && isWeekly(w) && (w.end || w.percent_used != null)) {
      const left =
        w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% left this week" : "this week";
      return [p.label, w.end ? left + " · resets " + fmtWeeklyReset(w.end) : left];
    }
    if (w && w.end) {
      const left =
        w.percent_used != null ? Math.max(0, 100 - w.percent_used).toFixed(0) + "% left" : "active";
      return [p.label, left + " · resets " + fmtResetIn(w.end)];
    }
    return [p.label, "fresh window"];
  }
  return [p.label, "metered (own API key)"];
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
