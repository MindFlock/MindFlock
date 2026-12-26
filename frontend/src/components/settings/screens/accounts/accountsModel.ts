/** Settings › Accounts & limits (SPEC §9.4, T-073), as pure functions: what
 * each card draws, read from three answers of the server.
 *
 *   GET /api/settings/auth-profiles/pools   each agent's pool: its order, its
 *                                           rules (policy, on_limit,
 *                                           early_pct, reserve_id, left_out)
 *                                           and the history switch
 *   GET /api/usage?refresh=1  → pools       each account's own reading (a
 *                                           5-hour and a week meter), its
 *                                           signed-in state, its cooling mark
 *   GET /api/connections/accounts           who each added account signed in
 *                                           as ("you@company.com · Team
 *                                           plan"), and copied logins
 *
 * Nothing here reads or shows a key or a token: the identity is the email
 * and plan the agent itself wrote in the account's folder. */

import { agentName } from "../../../../lib/agentNames";
import {
  USAGE_HOT,
  fiveHourOf,
  resetWord,
  weekOf,
  type AccountReading,
  type PoolAccount,
  type UsagePools,
} from "../../../bars/items/usage/usageItemModel";
import type { AuthProfile } from "../../../../api/types";

/** The id of an agent's own login in its pool (auth_profiles.AMBIENT_ID). */
export const OWN_LOGIN = "default";

/** One agent's pool as `GET /api/settings/auth-profiles/pools` resolves it. */
export interface PoolConfig {
  agent: string;
  order: string[];
  labels?: Record<string, string>;
  policy?: "in_order" | "spread" | string;
  reserve_id?: string;
  reserve_default?: boolean;
  early_pct?: number;
  on_limit?: "switch" | "ask" | "wait" | string;
  all_out?: string;
  left_out?: string[];
  share_history?: boolean;
  share_history_state?: string;
  share_history_line?: string;
}

/** What `GET /api/connections/accounts` says about one added account. */
export interface AccountLoginInfo {
  signed_in?: boolean | null;
  identity?: { email?: string; plan?: string } | null;
  copied_login_with?: string[];
  same_account_as?: string[];
}

/** One mini bar: "5-hour · 72% · 3:40 pm". */
export interface MiniBar {
  label: "5-hour" | "Week";
  pct: number | null;
  /** "72% · 3:40 pm", "41% · Mon", or "no numbers yet". */
  text: string;
  hot: boolean;
}

export interface AccountRow {
  id: string;
  /** 1, 2, 3 in the pool's order. */
  position: number;
  name: string;
  /** The agent's own login (cannot be renamed or removed). */
  own: boolean;
  /** "you@company.com · Team plan · Signed in". */
  sub: string;
  /** "kept for you", "out until 3:40 pm", "needs sign-in", "left out", or "". */
  tag: string;
  bars: MiniBar[];
  /** Why there are no bars ("No numbers yet"), or "". */
  note: string;
  /** A warning to act on ("Shares its login with Personal…"), or "". */
  warning: string;
  kept: boolean;
  leftOut: boolean;
}

export interface PoolView {
  agent: string;
  /** "Claude Code". */
  name: string;
  /** "Claude": how the add button and the one-account line say it. */
  short: string;
  accounts: AccountRow[];
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** "Claude Code" → "Claude"; "Codex" stays. */
export function shortName(agent: string): string {
  return agentName(agent).replace(/\s+Code$/, "");
}

/** The label of an account: the pool's, with the own login said plainly. */
export function accountName(pool: PoolConfig, id: string): string {
  if (id === OWN_LOGIN) return "Your own login";
  return (pool.labels || {})[id] || id;
}

/** A meter as a mini bar. */
export function miniBar(label: MiniBar["label"], m: { pct: number | null; end: number | null } | null, nowSec: number): MiniBar {
  if (!m || (m.pct == null && m.end == null)) return { label, pct: null, text: "not started", hot: false };
  const end = resetWord(m.end, nowSec);
  return {
    label,
    pct: m.pct,
    text: (m.pct == null ? "in use" : m.pct + "%") + (end ? " · " + end : ""),
    hot: m.pct != null && m.pct >= USAGE_HOT,
  };
}

/** The two mini bars of a reading: the 5-hour one and the week, each ending
 * in its reset. A weekly-only plan shows the week alone. */
export function miniBars(r: AccountReading | null | undefined, nowSec: number): MiniBar[] {
  if (!r) return [];
  const five = fiveHourOf(r);
  const week = weekOf(r);
  const out: MiniBar[] = [];
  if (five || !week) out.push(miniBar("5-hour", five, nowSec));
  if (week) out.push(miniBar("Week", week, nowSec));
  return out;
}

const UNREAD: Record<string, string> = {
  signed_out: "Not signed in",
  no_token: "Not signed in",
  expiring: "Its login renews in its next session; numbers then",
  keychain: "Numbers come from its sessions",
  unreadable: "Can't read it right now",
  shared_history: "Its numbers can't be told apart from the others'",
  no_reading: "No numbers yet",
};

function signedOut(meter: PoolAccount | undefined, login: AccountLoginInfo | undefined): boolean {
  if (meter && (meter.signed_in === false || meter.unread === "signed_out" || meter.unread === "no_token")) return true;
  return !meter && login?.signed_in === false;
}

/** The account's tag, most pressing first. */
export function accountTag(
  id: string,
  pool: PoolConfig,
  meter: PoolAccount | undefined,
  login: AccountLoginInfo | undefined,
  nowSec: number,
): string {
  if ((pool.left_out || []).includes(id)) return "left out";
  if (signedOut(meter, login)) return "needs sign-in";
  const cool = num(meter?.cooling_until);
  if (cool != null && cool > nowSec) return "out until " + resetWord(cool, nowSec);
  const five = fiveHourOf(meter?.reading);
  if (five?.pct != null && five.pct >= 100) return "out until " + resetWord(five.end, nowSec);
  if (pool.reserve_id && pool.reserve_id === id) return "kept for you";
  return "";
}

/** "you@company.com · Team plan · Signed in" (the parts that are known). */
export function accountSub(meter: PoolAccount | undefined, login: AccountLoginInfo | undefined): string {
  const parts: string[] = [];
  if (login?.identity?.email) parts.push(login.identity.email);
  if (login?.identity?.plan) parts.push(login.identity.plan);
  const out = signedOut(meter, login);
  const known = out || meter?.signed_in === true || login?.signed_in === true || !!login?.identity;
  if (known) parts.push(out ? "Not signed in" : "Signed in");
  return parts.join(" · ");
}

/** A copied login is the one thing to fix here: it can sign the other out. */
export function loginWarning(login: AccountLoginInfo | undefined): string {
  const with_ = login?.copied_login_with || [];
  if (with_.length) return "Shares its login with " + with_.join(" and ") + ". Sign in again so each has its own.";
  const same = login?.same_account_as || [];
  if (same.length) return "The same account as " + same.join(" and ") + ", so it adds no room.";
  return "";
}

/** The cards: one per agent whose pool holds at least one account. */
export function poolViews(
  pools: Record<string, PoolConfig> | null | undefined,
  meters: UsagePools | null | undefined,
  logins: Record<string, AccountLoginInfo> | null | undefined,
  nowSec: number = Date.now() / 1000,
): PoolView[] {
  const out: PoolView[] = [];
  for (const pool of Object.values(pools || {})) {
    if (!pool || !Array.isArray(pool.order) || !pool.order.length) continue;
    const byId = new Map((meters?.[pool.agent]?.accounts || []).map((a) => [a.id, a]));
    const accounts = pool.order.map((id, i): AccountRow => {
      const meter = byId.get(id);
      const login = id === OWN_LOGIN ? undefined : logins?.[id];
      const bars = miniBars(meter?.reading, nowSec);
      return {
        id,
        position: i + 1,
        name: accountName(pool, id),
        own: id === OWN_LOGIN,
        sub: accountSub(meter, login),
        tag: accountTag(id, pool, meter, login, nowSec),
        bars,
        note: bars.length ? "" : UNREAD[meter?.unread || ""] || UNREAD.no_reading,
        warning: loginWarning(login),
        kept: !!pool.reserve_id && pool.reserve_id === id,
        leftOut: (pool.left_out || []).includes(id),
      };
    });
    out.push({ agent: pool.agent, name: agentName(pool.agent), short: shortName(pool.agent), accounts });
  }
  // Claude first, then Codex, then any other, as the server names them.
  const rank = (a: string) => (a === "claude" ? 0 : a === "codex" ? 1 : 2);
  return out.sort((a, b) => rank(a.agent) - rank(b.agent));
}

/** `order` with `id` moved to `to` (0-based, clamped). */
export function moveTo(order: readonly string[], id: string, to: number): string[] {
  const from = order.indexOf(id);
  if (from < 0) return [...order];
  const next = order.filter((x) => x !== id);
  const at = Math.max(0, Math.min(next.length, to));
  next.splice(at, 0, id);
  return next;
}

/** The profiles list with `agent`'s added accounts in the pool's `order`
 * (every other profile keeps its place), so the New dialog and the account
 * chip, which list profiles as saved, show the order the pool has. The same
 * list when nothing moves. */
export function profilesInPoolOrder(profiles: readonly AuthProfile[], agent: string, order: readonly string[]): AuthProfile[] {
  const rank = new Map(order.map((id, i) => [id, i]));
  const mine = (p: AuthProfile) => p.kind === "account" && (p.provider || "claude") === agent && rank.has(p.id);
  const sorted = profiles.filter(mine).sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
  let i = 0;
  return profiles.map((p) => (mine(p) ? sorted[i++] : p));
}

// ---- the rules inside a card -------------------------------------------------

/** "When an account hits its limit". On this server a switch happens when a
 * new session starts (session_create.pool_start): a running session at its
 * limit waits for the reset whatever is picked, so the words say only that.
 * "Ask me" is shown only when it is the saved value: nothing asks yet. */
export function onLimitOptions(saved: string): { value: string; label: string }[] {
  const out = [
    { value: "switch", label: "Switch" },
    { value: "wait", label: "Wait for reset" },
  ];
  if (saved === "ask") out.splice(1, 0, { value: "ask", label: "Ask me" });
  return out;
}

export function onLimitHelp(value: string): string {
  if (value === "switch") return "New sessions start on the next account with room";
  return "New sessions stay on their account until it resets";
}

export const POLICY_OPTIONS = [
  { value: "in_order", label: "In order" },
  { value: "spread", label: "Spread evenly" },
] as const;

export function policyHelp(value: string): string {
  return value === "spread" ? "The account with the most room goes first" : "The first account with room goes first";
}

/** The kept-account picker: None, then every account. */
export function reserveItems(view: PoolView): { id: string; label: string }[] {
  return [{ id: "", label: "None" }, ...view.accounts.map((a) => ({ id: a.id, label: a.name }))];
}

// ---- the ⋯ menu ----------------------------------------------------------------

export type AccountAction = "rename" | "signin" | "keep" | "leave-out" | "remove";

export interface AccountMenuEntry {
  action: AccountAction;
  label: string;
  checked?: boolean;
  /** Why it can't be used, or undefined. */
  disabled?: string;
  danger?: boolean;
}

/** Rename · Sign in again · Keep for sessions I start · Leave out of
 * rotation · Remove (SPEC §9.4). The own login keeps its name and stays. */
export function accountMenu(a: AccountRow, accounts: number): AccountMenuEntry[] {
  const own = a.own ? "It is the agent's own login" : undefined;
  return [
    { action: "rename", label: "Rename", disabled: own },
    { action: "signin", label: "Sign in again" },
    { action: "keep", label: "Keep for sessions I start", checked: a.kept, disabled: accounts < 2 ? "Needs a second account" : undefined },
    { action: "leave-out", label: "Leave out of rotation", checked: a.leftOut, disabled: accounts < 2 ? "Needs a second account" : undefined },
    { action: "remove", label: "Remove", danger: true, disabled: own },
  ];
}

// ---- API keys ----------------------------------------------------------------

/** Profiles that are keys rather than a second login. */
export function keyProfiles(profiles: readonly AuthProfile[]): AuthProfile[] {
  return profiles.filter((p) => p.kind === "api_key" || p.kind === "openrouter");
}

/** "API key · Claude Code", "OpenRouter · any agent", "+ model". */
export function keyLine(p: AuthProfile): string {
  const who = p.kind === "openrouter" ? "OpenRouter" : "API key";
  const agent = p.provider ? agentName(p.provider) : "any agent";
  return [who, agent, p.model ? p.model : ""].filter(Boolean).join(" · ");
}

/** Who a new key can be for. */
export const KEY_AGENTS = ["claude", "codex", "aider", "goose"] as const;

/** Where a new key comes from: the agent's maker, or OpenRouter. */
export const KEY_SOURCES = [
  { value: "api_key", label: "The agent's maker" },
  { value: "openrouter", label: "OpenRouter" },
] as const;

// ---- where your plan went today -------------------------------------------------

/** The places each part of the bar opens (SPEC §9.4). */
export const PLAN_PLACES = [
  { key: "sessions", label: "Your sessions", href: "#terminals" },
  { key: "ideas", label: "Ideas", href: "#your-list" },
  { key: "scheduled", label: "Scheduled runs", href: "#incoming/scheduled" },
  { key: "sending", label: "Sending tasks", href: "#settings/new-work" },
] as const;

export interface PlanWentView {
  agent: string;
  name: string;
  /** The 5-hour share used across the pool's accounts in rotation, 0–100. */
  pct: number | null;
  /** "42% of the 5-hour window used · resets 3:40 pm". */
  line: string;
}

/** One bar per pool: the 5-hour share the accounts in rotation have used
 * (their mean, as one plan's worth of room). The server reports each
 * account's share, not which kind of work spent it, so the bar is one part
 * until it does. */
export function planWent(meters: UsagePools | null | undefined, nowSec: number = Date.now() / 1000): PlanWentView[] {
  const out: PlanWentView[] = [];
  for (const pool of Object.values(meters || {})) {
    const live = (pool.accounts || []).filter((a) => !a.left_out);
    const fives = live.map((a) => fiveHourOf(a.reading)).filter((f): f is { pct: number; end: number | null } => f?.pct != null);
    if (!fives.length) continue;
    const pct = Math.round(fives.reduce((s, f) => s + Math.min(100, f.pct), 0) / fives.length);
    const ends = fives.map((f) => f.end).filter((e): e is number => e != null && e > nowSec);
    const soonest = ends.length ? Math.min(...ends) : null;
    out.push({
      agent: pool.agent,
      name: shortName(pool.agent),
      pct,
      line: pct + "% of the 5-hour window used" + (soonest ? " · resets " + resetWord(soonest, nowSec) : ""),
    });
  }
  return out.sort((a, b) => (a.agent === "claude" ? -1 : b.agent === "claude" ? 1 : 0));
}

/** The safety line, always visible (SPEC §9.4). */
export const SAFETY_LINE =
  "Logins are never copied. Copying a login can sign out the original, so each account signs in once, in its own folder. Only the conversation moves between accounts, never a password or token.";
