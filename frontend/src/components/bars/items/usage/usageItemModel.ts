/** The usage item and its popover, as pure functions (SPEC §5.5, §5.5.1;
 * OD-50). Read from `GET /api/usage` (state/queries useUsage; the popover
 * asks `?refresh=1` when it opens, because only that reads each account):
 *
 *   the item     each agent in use, its own logo and its 5-hour %, the one
 *                with the least room first, at most two: `[C] 42% │ [Codex]
 *                18%`; an amber dot in front at 80% or more; every account
 *                out: `[C] all waiting · 3:40 pm`
 *   the popover  per agent: its logo and name, then per account (the `pools`
 *                part of the answer, when the server has one) or the agent's
 *                own reading: a 5-hour bar and a week bar, each ending in its
 *                reset time ("72% · 3:40 pm", "41% · Mon")
 *
 * An answer with no `pools` (an older server, or an agent with one login)
 * draws the agent's own reading as its one account: the popover never
 * waits on per-account numbers to say something. */

import type { UsageProviderEntry, UsageWindows, PlanMeter, PlanWindow } from "../../../usage/usageModel";
import { fmtUsd } from "../../../../lib/format";
import { agentName } from "../../../../lib/agentNames";

/** The amber dot from this share used (SPEC §5.1: "usage is ≥ 80%"). */
export const USAGE_HOT = 80;

/** At most this many agents in the item; the rest live in the popover. */
export const USAGE_ITEM_MAX = 2;

// ---- the per-account part of /api/usage (`pools`) ---------------------------

/** One account's own reading (`pools.<agent>.accounts[].reading`). */
export interface AccountReading {
  session?: PlanMeter | null;
  weekly?: PlanMeter | null;
  window_kind?: "session" | "weekly" | null;
  percent_used?: number | null;
  end?: number | null;
  fetched_at?: number | null;
  stale?: boolean | null;
  source?: string | null;
}

export interface PoolAccount {
  id: string;
  label: string;
  position: number;
  /** The reserve account ("kept for you"). */
  kept?: boolean;
  left_out?: boolean;
  signed_in?: boolean | null;
  /** Out until this time (epoch s), or null. */
  cooling_until?: number | null;
  reading?: AccountReading | null;
  /** Why there is no reading: signed_out, expiring, keychain, no_token,
   * unreadable, no_reading. */
  unread?: string;
  /** The account itself, as a one-way mark: the same on every computer
   * signed in to it. An older computer sends none. */
  who?: string;
  email?: string;
}

export interface UsagePool {
  agent: string;
  label?: string;
  reserve_id?: string | null;
  updated_at?: number | null;
  accounts?: PoolAccount[];
}

export type UsagePools = Record<string, UsagePool>;

/** One batch of sessions switched off one account at its limit, as
 * `GET /api/usage` serves the last day's (`switches`, core.limit_switch
 * `recent`): newest first. Labels are the ones the person gave. */
export interface SwitchBatch {
  batch: string;
  agent: string;
  /** When the newest of them went over (epoch s). */
  at: number;
  from: string;
  from_label: string;
  to: string;
  to_label: string;
  /** When the spent account is back (epoch s), or null: not known. */
  reset_at: number | null;
  titles: string[];
}

/** The answer with its per-account part, when there is one. */
export type UsageAnswer = UsageWindows & { pools?: UsagePools | null; switches?: SwitchBatch[] | null };

/** The switches of an answer, sound ones only, newest first. */
export function switchesOf(usage: UsageAnswer | null | undefined): SwitchBatch[] {
  const list = usage?.switches;
  if (!Array.isArray(list)) return [];
  return list
    .filter((b) => b && typeof b === "object" && typeof b.at === "number" && Number.isFinite(b.at) && Array.isArray(b.titles) && b.titles.length && typeof b.to_label === "string")
    .slice()
    .sort((a, b) => b.at - a.at);
}

/** A session row as far as the usage item reads it: which agent, which
 * account (`profile_effective`: "" or "default" is the agent's own login). */
export interface UsageRow {
  title: string;
  provider?: string;
  program?: string;
  profile_effective?: string;
  status?: string;
}

/** The id of an agent's own login in its pool. */
const OWN = "default";

/** How many open sessions of `agent` run on each account, by account id. */
export function inUseCounts(agent: string, rows: readonly UsageRow[] | null | undefined): Record<string, number> {
  const out: Record<string, number> = {};
  for (const r of rows || []) {
    if ((r.provider || r.program || "") !== agent) continue;
    if (r.status === "closed" || r.status === "deleted") continue;
    const id = r.profile_effective || OWN;
    out[id] = (out[id] || 0) + 1;
  }
  return out;
}

/** The pools of an answer, or null when it has none (it degrades to one
 * account per agent). Anything malformed reads as none. */
export function poolsOf(usage: UsageAnswer | null | undefined): UsagePools | null {
  const p = usage?.pools;
  if (!p || typeof p !== "object" || Array.isArray(p)) return null;
  const out: UsagePools = {};
  for (const [k, v] of Object.entries(p)) {
    if (v && typeof v === "object" && Array.isArray(v.accounts) && v.accounts.length) out[k] = v;
  }
  return Object.keys(out).length ? out : null;
}

// ---- numbers ------------------------------------------------------------------

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** A meter's share used, 0–100 (rounded), or null. */
function pctOf(m: { percent_used?: number | null } | null | undefined): number | null {
  const v = num(m?.percent_used);
  return v == null ? null : Math.max(0, Math.round(v));
}

/** The 5-hour meter of a plan window, or of an account's reading: its
 * `session`, else the headline when the headline is the 5-hour window. A
 * weekly-only plan has none. */
export function fiveHourOf(w: PlanWindow | AccountReading | null | undefined): { pct: number | null; end: number | null } | null {
  if (!w) return null;
  if (w.session && (num(w.session.percent_used) != null || num(w.session.end) != null)) {
    return { pct: pctOf(w.session), end: num(w.session.end) };
  }
  if (w.window_kind === "weekly") return null;
  if (num(w.percent_used) == null && num(w.end) == null) return null;
  return { pct: pctOf(w), end: num(w.end) };
}

/** The week meter: its `weekly`, else the headline of a weekly-only plan. */
export function weekOf(w: PlanWindow | AccountReading | null | undefined): { pct: number | null; end: number | null } | null {
  if (!w) return null;
  if (w.weekly && (num(w.weekly.percent_used) != null || num(w.weekly.end) != null)) {
    return { pct: pctOf(w.weekly), end: num(w.weekly.end) };
  }
  if (w.window_kind === "weekly" && (num(w.percent_used) != null || num(w.end) != null)) {
    return { pct: pctOf(w), end: num(w.end) };
  }
  return null;
}

/** The share an item shows for one window: the 5-hour one, else the week's
 * (a weekly-only plan). */
export function shareOf(w: PlanWindow | AccountReading | null | undefined): { pct: number | null; end: number | null; weekly: boolean } | null {
  const five = fiveHourOf(w);
  if (five && five.pct != null) return { ...five, weekly: false };
  const week = weekOf(w);
  if (week && week.pct != null) return { ...week, weekly: true };
  return null;
}

// ---- time words ---------------------------------------------------------------

/** "3:40 pm": a reset today, in the person's clock. */
export function clockAt(epochSec: number): string {
  return new Date(epochSec * 1000)
    .toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    .replace(/\s?([AP])M$/i, (_m, ap: string) => " " + ap.toLowerCase() + "m");
}

/** A reset as the bars write it: the time when it is within a day, else
 * the weekday ("3:40 pm", "Mon"). */
export function resetWord(epochSec: number | null, nowSec: number = Date.now() / 1000): string {
  if (epochSec == null) return "";
  if (epochSec - nowSec < 86_400) return clockAt(epochSec);
  return new Date(epochSec * 1000).toLocaleDateString([], { weekday: "short" });
}

/** "updated 2 min ago" for the popover's head ("updated just now" under a
 * minute; "" with no time). */
export function updatedWords(atSec: number | null | undefined, nowSec: number = Date.now() / 1000): string {
  if (atSec == null || !Number.isFinite(atSec) || atSec <= 0) return "";
  const s = Math.max(0, nowSec - atSec);
  if (s < 60) return "updated just now";
  const m = Math.floor(s / 60);
  if (m < 60) return "updated " + m + " min ago";
  const h = Math.floor(m / 60);
  return "updated " + h + " h ago";
}

// ---- the item -------------------------------------------------------------------

/** One agent in the item. */
export interface UsageItemAgent {
  agent: string;
  /** The agent's short name ("Claude", "Codex"). */
  name: string;
  /** Share of its 5-hour window used (the week's for a weekly-only plan),
   * or null: MindFlock has no reading, so it is not known (never 0%). */
  pct: number | null;
  /** When that window starts over (epoch s), or null. */
  end: number | null;
  weekly: boolean;
  /** Every account of it is out: "all waiting · 3:40 pm". */
  allOut: boolean;
  /** The pool's account the share is of (the one most of its sessions run
   * on, else the one a new session starts on), or "" with no pool. */
  account: string;
  /** How many open sessions run on that account. */
  sessions: number;
  /** One account across your computers (usageAcross.ts): its own key, the
   * computers it runs on ("" when there is one account only), and whether
   * it is out. */
  key?: string;
  where?: string;
  out?: boolean;
}

/** The item: the agents it shows, its dot, and its tooltip. `agents` empty
 * with `cost` set: no plan window to show, so the default agent's spend. */
export interface UsageItemModel {
  agents: UsageItemAgent[];
  dot: boolean;
  title: string;
  /** No windowed agent: the default agent and today's estimated spend. */
  cost: { agent: string; text: string } | null;
}

/** The short agent name the bar uses ("Claude Code" → "Claude"). */
export function shortAgent(agent: string, label?: string | null): string {
  return (label || agentName(agent)).replace(/ Code$/, "").replace(/ CLI$/, "");
}

/** Every account of an agent's pool is out right now (cooling, or a reading
 * at 100%). With no pool: its own window at 100%. */
function allAccountsOut(pool: UsagePool | undefined, own: { pct: number | null } | null, nowSec: number): boolean {
  const accts = (pool?.accounts || []).filter((a) => !a.left_out);
  if (accts.length) {
    return accts.every((a) => {
      if (num(a.cooling_until) != null && (a.cooling_until as number) > nowSec) return true;
      const h = shareOf(a.reading);
      return !!h && h.pct != null && h.pct >= 100;
    });
  }
  return !!own && own.pct != null && own.pct >= 100;
}

/** The latest reset among an agent's accounts that are out: when one is
 * back. With no pool, its own window's. */
function backAt(pool: UsagePool | undefined, own: { end: number | null } | null, nowSec: number): number | null {
  const ends: number[] = [];
  for (const a of pool?.accounts || []) {
    if (a.left_out) continue;
    if (num(a.cooling_until) != null && (a.cooling_until as number) > nowSec) ends.push(a.cooling_until as number);
    const h = shareOf(a.reading);
    if (h?.end != null) ends.push(h.end);
  }
  if (ends.length) return Math.min(...ends);
  return own?.end ?? null;
}

/** An account is out right now: cooling, or its reading at 100%. */
export function accountOut(a: PoolAccount, nowSec: number): boolean {
  if (num(a.cooling_until) != null && (a.cooling_until as number) > nowSec) return true;
  const h = shareOf(a.reading);
  return !!h && h.pct != null && h.pct >= 100;
}

function needsSignIn(a: PoolAccount): boolean {
  return a.signed_in === false || a.unread === "signed_out" || a.unread === "no_token";
}

/** The account a new session of the pool starts on: the first one in order
 * (left out, out and signed-out ones skipped; the kept one last, since work
 * that starts by itself never uses it), or null when none can. An account
 * with no reading counts as one with room (SPEC §13.2: unknown is eligible). */
export function nextAccount(pool: UsagePool | null | undefined, nowSec: number): PoolAccount | null {
  const live = (pool?.accounts || []).filter((a) => !a.left_out && !needsSignIn(a) && !accountOut(a, nowSec));
  const notKept = live.filter((a) => !a.kept && a.id !== pool?.reserve_id);
  return notKept[0] || live[0] || null;
}

/** The pool's account in use: the one most of its open sessions run on (ties:
 * the pool's order), else the one a new session starts on. */
export function inUseAccount(pool: UsagePool, counts: Record<string, number>, nowSec: number): { account: PoolAccount; sessions: number } | null {
  let best: PoolAccount | null = null;
  for (const a of pool.accounts || []) {
    if (a.left_out || !(counts[a.id] > 0)) continue;
    if (!best || counts[a.id] > counts[best.id]) best = a;
  }
  if (best) return { account: best, sessions: counts[best.id] };
  const next = nextAccount(pool, nowSec);
  return next ? { account: next, sessions: counts[next.id] || 0 } : null;
}

/** What the usage item draws (SPEC §5.5, OD-50): the windowed agents with
 * a reading, least room first (ties: the focused session's agent, then the
 * server's order), at most two. */
export function usageItemModel(
  usage: UsageAnswer | null | undefined,
  opts: { focusedAgent?: string | null; nowSec?: number; max?: number; rows?: readonly UsageRow[] | null } = {},
): UsageItemModel {
  const nowSec = opts.nowSec ?? Date.now() / 1000;
  const provs: UsageProviderEntry[] = Array.isArray(usage?.providers) ? usage!.providers! : [];
  const pools = poolsOf(usage) || {};
  const found: Array<UsageItemAgent & { order: number }> = [];
  provs.forEach((p, order) => {
    if (p.mode !== "windowed") return;
    const own = shareOf(p.window);
    const pool = pools[p.name];
    const allOut = allAccountsOut(pool, own, nowSec);
    // With a pool: the account in use and its own reading (none: unknown,
    // never the agent's combined number). Without: the agent's own reading.
    const use = pool ? inUseAccount(pool, inUseCounts(p.name, opts.rows), nowSec) : null;
    const head = pool ? (use ? shareOf(use.account.reading) : null) : own;
    found.push({
      agent: p.name,
      name: shortAgent(p.name, p.label),
      pct: allOut ? 100 : head?.pct ?? null,
      end: allOut ? backAt(pool, own, nowSec) : head?.end ?? null,
      weekly: !!head?.weekly,
      allOut,
      account: allOut || !use ? "" : use.account.label || use.account.id,
      sessions: use?.sessions || 0,
      order,
    });
  });
  const focused = opts.focusedAgent || "";
  const rank = (a: { pct: number | null }) => (a.pct == null ? -1 : a.pct);
  found.sort((a, b) => rank(b) - rank(a) || Number(b.agent === focused) - Number(a.agent === focused) || a.order - b.order);
  const agents = found.slice(0, opts.max ?? USAGE_ITEM_MAX).map(({ order: _o, ...a }) => a);
  const dot = agents.some((a) => a.pct != null && a.pct >= USAGE_HOT);

  let cost: UsageItemModel["cost"] = null;
  if (!agents.length) {
    const d = provs.find((p) => p.name === usage?.default) || provs[0];
    const day = d?.periods?.day?.cost ?? usage?.day?.cost;
    if (d) cost = { agent: d.name, text: "~" + fmtUsd(day || 0) + " today" };
  }

  const parts = found.map((a) => {
    if (a.allOut) return a.name + ": every account is waiting" + (a.end ? ", back at " + clockAt(a.end) : "");
    const on = a.account ? " on " + a.account + (a.sessions ? " (" + a.sessions + (a.sessions === 1 ? " session)" : " sessions)") : "") : "";
    if (a.pct == null) return a.name + on + ": no numbers yet";
    const what = a.weekly ? "% of its week" : "% of its 5-hour window";
    return a.name + " " + a.pct + what + on + (a.end ? ", starts over " + (a.weekly ? resetWord(a.end, nowSec) : "at " + clockAt(a.end)) : "");
  });
  const title = parts.length
    ? "Usage: " + parts.join(" · ")
    : cost
      ? "Usage: " + shortAgent(cost.agent) + " pays per use, " + cost.text
      : "Usage";
  return { agents, dot, title, cost };
}

/** An agent's words in the item: "42%", "all waiting · 3:40 pm", or "–"
 * when there is no reading (unknown is never shown as 0%). */
export function agentItemText(a: UsageItemAgent, nowSec?: number): string {
  if (a.out) return "out" + (a.end ? " · " + resetWord(a.end, nowSec) : "");
  if (a.allOut) return "all waiting" + (a.end ? " · " + resetWord(a.end, nowSec) : "");
  return a.pct == null ? "–" : a.pct + "%";
}

// ---- the switch flash and Today (SPEC §5.5, §13.2) -----------------------------

/** How long the item shows `⇄ Work` after an automatic switch. */
export const FLASH_MS = 10_000;

/** The item's flash words: the account the sessions continued on. */
export function flashWords(b: Pick<SwitchBatch, "to_label">): string {
  return b.to_label;
}

/** "4 sessions continued on Work · Personal back 3:40 pm" — the flash's
 * tooltip. The reset only when it is known. */
export function flashTitle(b: Pick<SwitchBatch, "titles" | "to_label" | "from_label" | "reset_at">, nowSec: number = Date.now() / 1000): string {
  const n = b.titles.length;
  const head = (n === 1 ? b.titles[0] : n + " sessions") + " continued on " + b.to_label;
  const back = b.reset_at != null && b.reset_at > nowSec && b.from_label ? " · " + b.from_label + " back " + resetWord(b.reset_at, nowSec) : "";
  return head + back;
}

/** The batch still flashing at `nowMs`, if any: switched within FLASH_MS. */
export function flashingBatch(list: readonly SwitchBatch[], nowMs: number): SwitchBatch | null {
  const b = list[0];
  if (!b) return null;
  const age = nowMs - b.at * 1000;
  return age >= -5000 && age < FLASH_MS ? b : null;
}

/** The Usage popover's Today: "11:02 · 4 sessions continued on Work", one
 * line per batch switched today (the person's day), newest first. */
export function todayLines(list: readonly SwitchBatch[], nowSec: number = Date.now() / 1000): string[] {
  const today = new Date(nowSec * 1000).toDateString();
  return list
    .filter((b) => new Date(b.at * 1000).toDateString() === today)
    .map((b) => {
      const n = b.titles.length;
      return clockAt(b.at) + " · " + (n === 1 ? b.titles[0] : n + " sessions") + " continued on " + b.to_label;
    });
}

/** The newest switch that put `title` on the account it is on now, if any:
 * the tile's chip says "Continued on Work at 11:02". */
export function switchOf(list: readonly SwitchBatch[], title: string, onAccount: string): SwitchBatch | null {
  for (const b of list) if (b.titles.includes(title)) return (onAccount || OWN) === (b.to || OWN) ? b : null;
  return null;
}

// ---- the popover ------------------------------------------------------------------

/** One bar in the popover: "5-hour" or "Week", its share, its end. */
export interface UsageBar {
  label: "5-hour" | "Week";
  pct: number | null;
  /** "72% · 3:40 pm" (or "not started" with no reading). */
  text: string;
  hot: boolean;
}

export interface UsageAccountView {
  key: string;
  /** "1", "2" … in the pool's order; "" for an agent's own login. */
  position: string;
  name: string;
  /** "kept for you", "out until 3:40 pm", "needs sign-in", or "". */
  tag: string;
  bars: UsageBar[];
  /** The computers it is used on, one muted line under its name. */
  where?: string;
  /** Why there are no bars ("Can't read it right now"), or "". */
  note: string;
}

export interface UsageAgentView {
  agent: string;
  name: string;
  /** "pay per use · ~$4.20 today" for a metered agent; "" on a plan. */
  line: string;
  accounts: UsageAccountView[];
}

function bar(label: UsageBar["label"], m: { pct: number | null; end: number | null } | null, nowSec: number): UsageBar {
  if (!m || (m.pct == null && m.end == null)) return { label, pct: null, text: "not started", hot: false };
  const pct = m.pct;
  const end = resetWord(m.end, nowSec);
  return {
    label,
    pct,
    text: (pct == null ? "in use" : pct + "%") + (end ? " · " + end : ""),
    hot: pct != null && pct >= USAGE_HOT,
  };
}

export function accountBars(w: PlanWindow | AccountReading | null | undefined, nowSec: number): UsageBar[] {
  const five = fiveHourOf(w);
  const week = weekOf(w);
  const out: UsageBar[] = [];
  if (five || !week) out.push(bar("5-hour", five, nowSec));
  if (week) out.push(bar("Week", week, nowSec));
  return out;
}

const UNREAD_WORDS: Record<string, string> = {
  signed_out: "Not signed in",
  expiring: "Its login renews in its next session; numbers then",
  keychain: "Numbers show once one of its sessions runs",
  no_token: "Not signed in",
  unreadable: "Can't read it right now",
  no_reading: "No numbers yet",
};

/** Why an account has no bars. */
export function accountNote(a: PoolAccount): string {
  return UNREAD_WORDS[a.unread || ""] || UNREAD_WORDS.no_reading;
}

/** An account's tag (SPEC §5.5.1), most pressing first: "needs sign-in",
 * "out until 3:40 pm", "in use · 5" (open sessions on it), "next" (where a
 * new session starts), "kept for you". */
export function accountTag(a: PoolAccount, nowSec: number, inUse = 0, next = false): string {
  if (needsSignIn(a)) return "needs sign-in";
  if (num(a.cooling_until) != null && (a.cooling_until as number) > nowSec) return "out until " + resetWord(a.cooling_until as number, nowSec);
  const h = shareOf(a.reading);
  if (h && h.pct != null && h.pct >= 100) return "out until " + resetWord(h.end, nowSec);
  if (inUse > 0) return "in use · " + inUse;
  if (next) return "next";
  if (a.kept) return "kept for you";
  return "";
}

/** The popover's agents, in the server's order: each with its accounts (the
 * pool's, or its own reading as one), or its spend when it pays per use. */
export function usagePopoverModel(usage: UsageAnswer | null | undefined, nowSec: number = Date.now() / 1000, rows?: readonly UsageRow[] | null): UsageAgentView[] {
  const provs: UsageProviderEntry[] = Array.isArray(usage?.providers) ? usage!.providers! : [];
  const pools = poolsOf(usage) || {};
  return provs.map((p) => {
    const name = shortAgent(p.name, p.label);
    if (p.mode !== "windowed") {
      const day = p.periods?.day?.cost;
      return { agent: p.name, name, line: "pay per use" + (day != null ? " · ~" + fmtUsd(day) + " today" : ""), accounts: [] };
    }
    const pool = pools[p.name];
    const counts = inUseCounts(p.name, rows);
    const next = pool ? nextAccount(pool, nowSec) : null;
    const accounts: UsageAccountView[] = pool
      ? (pool.accounts || [])
          .filter((a) => !a.left_out)
          .map((a) => {
            const bars = a.reading ? accountBars(a.reading, nowSec) : [];
            return {
              key: a.id,
              position: String(a.position || ""),
              name: a.label || a.id,
              tag: accountTag(a, nowSec, counts[a.id] || 0, !!next && next.id === a.id && (pool.accounts || []).length > 1),
              bars,
              note: bars.length ? "" : UNREAD_WORDS[a.unread || ""] || UNREAD_WORDS.no_reading,
            };
          })
      : [{ key: p.name, position: "", name: "", tag: "", bars: accountBars(p.window, nowSec), note: "" }];
    return { agent: p.name, name, line: "", accounts };
  });
}

/** The newest reading time in the answer (epoch s): the pools' own, else
 * the plan windows'. */
export function usageUpdatedAt(usage: UsageAnswer | null | undefined): number | null {
  const stamps: number[] = [];
  for (const pool of Object.values(poolsOf(usage) || {})) if (num(pool.updated_at) != null) stamps.push(pool.updated_at as number);
  for (const p of usage?.providers || []) if (num(p.window?.fetched_at) != null) stamps.push(p.window!.fetched_at as number);
  return stamps.length ? Math.max(...stamps) : null;
}

// ---- the Ideas line -----------------------------------------------------------------

export interface IdeasStatus {
  ideas?: Array<{ status?: string }>;
  settings?: { auto?: boolean; session_limit?: number };
  ready?: boolean;
  usage?: { five_hour?: number | null };
}

/** "Ideas start when Claude is under 50% (now 42%): 1 will start soon." —
 * or "" when Ideas start only by hand or nothing is waiting. */
export function ideasLine(s: IdeasStatus | null | undefined): string {
  if (!s || !s.settings?.auto) return "";
  const waiting = (s.ideas || []).filter((i) => i.status === "waiting").length;
  if (!waiting) return "";
  const limit = num(s.settings.session_limit);
  const now = num(s.usage?.five_hour);
  const rule = limit != null ? "Ideas start when Claude is under " + Math.round(limit) + "%" + (now != null ? " (now " + Math.round(now) + "%)" : "") : "Ideas start when there is room";
  const tail = s.ready ? "1 will start soon." : waiting + (waiting === 1 ? " is waiting." : " are waiting.");
  return rule + ": " + tail;
}
