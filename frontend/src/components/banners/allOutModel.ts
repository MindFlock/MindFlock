/** The all-out banner as pure functions (SPEC §13.2, OD-29, T-119): one calm,
 * neutral line above the sessions when every account of an agent is at its
 * limit, read from three answers of the server:
 *
 *   GET /api/usage  → pools                  each account's reading, its
 *                                            cooling mark, sign-in, left out
 *   GET /api/instances                       which sessions of that agent
 *                                            wait for the reset
 *   GET /api/settings/auth-profiles/pools    the pool's "When every account
 *                                            is out" (Wait · Offer Codex)
 *
 * "Every Claude account is at its limit: Personal, Work and Spare. 4
 * sessions wait and carry on by themselves at 3:40 pm, when Personal
 * resets." Then the fixed reason that applies (one account; others left
 * out; one needs signing in again), and "Move api-auth and flaky-ci to
 * Codex…" only when the pool offers Codex and Codex has room. Nothing is
 * moved by itself. Only what the server measured counts: an account with no
 * reading has room as far as anyone knows, so it is not out. */

import { agentName } from "../../lib/agentNames";
import {
  clockAt,
  fiveHourOf,
  resetWord,
  weekOf,
  type PoolAccount,
  type UsageAnswer,
  type UsagePool,
} from "../bars/items/usage/usageItemModel";

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** A session row as far as the banner reads it. */
export interface AllOutRow {
  title: string;
  provider?: string;
  program?: string;
  activity?: string;
  status?: string;
  queue?: { limited_until?: number | null } | null;
}

/** The pool's setting the banner reads. */
export interface AllOutPoolConfig {
  all_out?: string;
}

export interface AllOutView {
  agent: string;
  /** "Every Claude account is at its limit: Personal, Work and Spare." */
  head: string;
  /** "4 sessions wait and carry on by themselves at 3:40 pm, when Personal resets." */
  line: string;
  /** The fixed reasons that apply (SPEC §13.2), or none. */
  reasons: string[];
  /** The sessions that wait, by name. */
  waiting: string[];
  /** When the first account is back (epoch s), or null: not known. */
  backAt: number | null;
  /** "Move api-auth and flaky-ci to Codex…", or "" when not offered. */
  offer: string;
  /** The agent the offer moves them to ("codex"), or "". */
  offerTo: string;
}

/** Where an account stands right now. */
function standing(a: PoolAccount, nowSec: number): { out: boolean; back: number | null; signIn: boolean } {
  const signIn = a.signed_in === false || a.unread === "signed_out" || a.unread === "no_token";
  const cool = num(a.cooling_until);
  if (cool != null && cool > nowSec) return { out: true, back: cool, signIn };
  const five = fiveHourOf(a.reading);
  if (five && five.pct != null && five.pct >= 100) return { out: true, back: five.end, signIn };
  const week = weekOf(a.reading);
  if (week && week.pct != null && week.pct >= 100) return { out: true, back: week.end, signIn };
  return { out: false, back: null, signIn };
}

/** "Personal, Work and Spare". */
export function namesList(names: readonly string[]): string {
  if (names.length <= 1) return names.join("");
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

/** "Claude Code" → "Claude". */
function short(agent: string): string {
  return agentName(agent).replace(/\s+Code$/, "");
}

/** The sessions of `agent` that wait at their account's limit. */
export function waitingAtLimit(agent: string, rows: readonly AllOutRow[] | null | undefined, nowSec: number): string[] {
  return (rows || [])
    .filter((r) => (r.provider || r.program || "") === agent && r.status !== "closed")
    .filter((r) => r.activity === "limit" || (num(r.queue?.limited_until) ?? 0) > nowSec)
    .map((r) => r.title)
    .sort();
}

/** Whether `agent` has room for more work, as far as the server measured: a
 * windowed plan under 100% (its own reading, or any account of its pool with
 * room). No reading at all is not room anyone can promise. */
export function hasRoom(usage: UsageAnswer | null | undefined, agent: string, nowSec: number): boolean {
  const prov = (usage?.providers || []).find((p) => p.name === agent);
  if (!prov) return false;
  const pool = usage?.pools?.[agent] as UsagePool | undefined;
  if (pool && Array.isArray(pool.accounts) && pool.accounts.length) {
    return pool.accounts.some((a) => {
      if (a.left_out) return false;
      const s = standing(a, nowSec);
      if (s.out || s.signIn) return false;
      const five = fiveHourOf(a.reading);
      return !!five && five.pct != null && five.pct < 100;
    });
  }
  if (prov.mode !== "windowed") return true; // pays per use: no window to run out of
  const five = fiveHourOf(prov.window);
  return !!five && five.pct != null && five.pct < 100;
}

/** "Move api-auth and flaky-ci to Codex…" (names up to two, else a count). */
export function offerWords(titles: readonly string[], to: string): string {
  const who = titles.length <= 2 ? namesList(titles) : titles.length + " sessions";
  return "Move " + who + " to " + short(to) + "…";
}

/** The banner for each agent whose every account is out, Claude first. */
export function allOutViews(
  usage: UsageAnswer | null | undefined,
  rows: readonly AllOutRow[] | null | undefined,
  configs: Record<string, AllOutPoolConfig> | null | undefined,
  nowSec: number = Date.now() / 1000,
): AllOutView[] {
  const out: AllOutView[] = [];
  const pools = usage?.pools || {};
  for (const [agent, pool] of Object.entries(pools)) {
    const all = (pool?.accounts || []) as PoolAccount[];
    const live = all.filter((a) => !a.left_out);
    if (!live.length) continue;
    const st = live.map((a) => ({ a, ...standing(a, nowSec) }));
    // Every account in rotation is out or can't be used until someone signs
    // in; at least one is out (a pool that only needs signing in is not "at
    // its limit").
    if (!st.every((s) => s.out || s.signIn) || !st.some((s) => s.out)) continue;
    const name = short(agent);
    const labels = live.map((a) => a.label || a.id);
    const backs = st.filter((s) => s.out && s.back != null && s.back > nowSec).sort((x, y) => (x.back as number) - (y.back as number));
    const first = backs[0] || null;
    const backAt = first ? (first.back as number) : null;
    const waiting = waitingAtLimit(agent, rows, nowSec);

    const head = live.length === 1 ? "Your " + name + " account " + labels[0] + " is at its limit." : "Every " + name + " account is at its limit: " + namesList(labels) + ".";
    const soon = backAt != null && backAt - nowSec < 86_400;
    const whenClause = backAt == null ? "" : soon ? " at " + clockAt(backAt) : " on " + resetWord(backAt, nowSec);
    const who = first ? first.a.label || first.a.id : "";
    const whose = backAt != null && live.length > 1 && who ? ", when " + who + " resets" : "";
    const line = waiting.length
      ? (waiting.length === 1 ? waiting[0] + " waits and carries on by itself" : waiting.length + " sessions wait and carry on by themselves") +
        (whenClause ? whenClause + whose : live.length > 1 ? " when one resets" : " when it resets") +
        "."
      : "New " + name + " sessions wait " + (backAt == null ? "for the reset" : "until " + (soon ? clockAt(backAt) : resetWord(backAt, nowSec))) + whose + ".";

    const reasons: string[] = [];
    if (all.length === 1) reasons.push("Only one " + name + " account here, so there's nothing to switch to. Add one in Accounts & limits.");
    else if (all.length > live.length && live.length === 1) reasons.push("Your other accounts are left out of rotation.");
    for (const s of st) if (s.signIn) reasons.push((s.a.label || s.a.id) + " needs signing in again.");

    const to = agent === "claude" ? "codex" : "claude";
    const offered = (configs?.[agent]?.all_out || "") === "offer" && waiting.length > 0 && hasRoom(usage, to, nowSec);
    out.push({
      agent,
      head,
      line,
      reasons,
      waiting,
      backAt,
      offer: offered ? offerWords(waiting, to) : "",
      offerTo: offered ? to : "",
    });
  }
  return out.sort((x, y) => (x.agent === "claude" ? -1 : y.agent === "claude" ? 1 : 0));
}
