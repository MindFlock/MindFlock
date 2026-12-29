/** One account is one line, however many of your computers use it.
 *
 * Each computer answers `GET /api/usage` for itself. An account is the same
 * on two of them when its fingerprint is (`pools[].accounts[].who`); a
 * computer on an older version sends none, and is matched when both of its
 * windows start over at the same moment. Its newest reading is drawn, with
 * the computers whose sessions run on it now. Pure. */

import type { PlanWindow } from "../../../usage/usageModel";
import {
  USAGE_HOT,
  accountBars,
  accountNote,
  accountOut,
  fiveHourOf,
  inUseAccount,
  inUseCounts,
  poolsOf,
  shareOf,
  resetWord,
  shortAgent,
  weekOf,
  type AccountReading,
  type PoolAccount,
  type UsageAgentView,
  type UsageAnswer,
  type UsageItemModel,
  type UsageRow,
} from "./usageItemModel";

/** One computer's own answer. */
export interface UsageSource {
  /** "" for this computer. */
  device: string;
  name: string;
  usage: UsageAnswer | null | undefined;
  /** The open sessions that run there. */
  rows: readonly UsageRow[];
}

export interface AccountAcross {
  key: string;
  agent: string;
  agentName: string;
  /** What you call it: its name, else its email. */
  name: string;
  account: PoolAccount;
  window: PlanWindow | AccountReading | null;
  /** The computers with open sessions on it, this one first. */
  uses: { device: string; name: string; sessions: number }[];
  /** Where it is signed in, used or not. */
  on: string[];
}

const GENERIC = /^(your own login|default)$/i;

/** Two readings of one account: both of their windows start over together
 * (within two minutes; two accounts never share both). */
export function sameWindows(a: PlanWindow | AccountReading | null, b: PlanWindow | AccountReading | null): boolean {
  const near = (x?: number | null, y?: number | null) => x != null && y != null && Math.abs(x - y) <= 120;
  return near(fiveHourOf(a)?.end, fiveHourOf(b)?.end) && near(weekOf(a)?.end, weekOf(b)?.end);
}

const readAt = (w: PlanWindow | AccountReading | null) => Number((w as AccountReading | null)?.fetched_at || 0);

export function accountsAcross(sources: readonly UsageSource[], nowSec: number): AccountAcross[] {
  const out: AccountAcross[] = [];
  for (const s of sources) {
    const pools = poolsOf(s.usage) || {};
    for (const p of s.usage?.providers || []) {
      if (p.mode !== "windowed") continue;
      const counts = inUseCounts(p.name, s.rows);
      const pool = pools[p.name];
      const open = Object.values(counts).reduce((n, c) => n + c, 0);
      // An older computer has no per-account part: its own reading is one.
      const list: PoolAccount[] = pool ? (pool.accounts || []).filter((a) => !a.left_out) : [{ id: "default", label: "", position: 1 }];
      const used = pool ? inUseAccount(pool, counts, nowSec) : null;
      for (const a of list) {
        const window = (pool ? a.reading : p.window) || null;
        if (!pool && !window && !open) continue;
        const sessions = pool ? counts[a.id] || 0 : open;
        const who = a.who || "";
        let hit = out.find((x) => x.agent === p.name && (who && x.account.who ? x.account.who === who : sameWindows(x.window, window)));
        const label = a.label && !GENERIC.test(a.label) ? a.label : "";
        if (!hit) {
          hit = {
            key: p.name + ":" + (who || s.device + ":" + a.id),
            agent: p.name,
            agentName: shortAgent(p.name, p.label),
            name: label || a.email || "",
            account: a,
            window,
            uses: [],
            on: [],
          };
          out.push(hit);
        } else {
          if (label && (!hit.name || hit.name === hit.account.email)) hit.name = label;
          if (window && (!hit.window || readAt(window) > readAt(hit.window))) {
            hit.window = window;
            hit.account = { ...a, who: who || hit.account.who, email: a.email || hit.account.email };
          }
        }
        if (!hit.on.includes(s.name)) hit.on.push(s.name);
        // This computer with nothing open still shows the account it is on.
        const idle = !s.device && !open && used?.account.id === a.id;
        if (sessions || idle) hit.uses.push({ device: s.device, name: s.name, sessions });
      }
    }
  }
  for (const x of out) if (!x.name) x.name = x.on.length ? "Login on " + x.on[0] : x.agentName;
  return out;
}

/** "laptop", "laptop and ml-rig", "3 computers". */
export function whereWords(uses: AccountAcross["uses"]): string {
  const n = uses.map((u) => u.name);
  return n.length > 2 ? n.length + " computers" : n.join(" and ");
}

/** What stands beside an account's share: the computers that use it. Several
 * in use on the same ones are told apart by their names, alone when every
 * account in the bar is on those computers. An email says its first part. */
export function besideWords(x: AccountAcross, used: readonly AccountAcross[]): string {
  if (used.length < 2) return "";
  const where = whereWords(x.uses);
  if (used.filter((u) => whereWords(u.uses) === where).length < 2) return where;
  const name = x.name.startsWith("Login on ") ? x.agentName + " login" : x.name.replace(/@.*$/, "");
  return used.every((u) => whereWords(u.uses) === where) ? name : where + " · " + name;
}

/** The most accounts the bar draws; the rest are in the pop-up. */
export const ACROSS_MAX = 3;

/** The bar: the accounts in use now, on which computer, least room first. */
export function acrossItem(list: readonly AccountAcross[], base: UsageItemModel, nowSec: number, max = ACROSS_MAX): UsageItemModel {
  const used = list.filter((x) => x.uses.length);
  if (!used.length) return base;
  const agents = used
    .map((x) => {
      const head = shareOf(x.window);
      const out = accountOut({ ...x.account, reading: x.window as AccountReading | null }, nowSec);
      return {
        key: x.key,
        agent: x.agent,
        name: x.agentName,
        pct: out ? 100 : (head?.pct ?? null),
        end: x.account.cooling_until || head?.end || null,
        weekly: !!head?.weekly,
        allOut: false,
        out,
        account: x.name,
        sessions: x.uses.reduce((n, u) => n + u.sessions, 0),
        where: besideWords(x, used),
      };
    })
    .sort((a, b) => (b.pct ?? -1) - (a.pct ?? -1));
  const title =
    "Usage: " +
    used
      .map((x) => {
        const a = agents.find((v) => v.key === x.key)!;
        const n = a.sessions;
        const at = " on " + whereWords(x.uses) + (n ? " (" + n + (n === 1 ? " session)" : " sessions)") : "");
        const share = a.out ? "out" + (a.end ? " until " + resetWord(a.end, nowSec) : "") : a.pct == null ? "no numbers yet" : a.pct + "% used" + (a.end ? ", starts over " + resetWord(a.end, nowSec) : "");
        return x.agentName + " " + x.name + at + ": " + share;
      })
      .join(" · ");
  return { agents: agents.slice(0, max), dot: agents.some((a) => a.pct != null && a.pct >= USAGE_HOT), title, cost: null };
}

/** The pop-up: each account once, saying which computers use it. Agents that
 * pay per use stay as this computer reads them (`own`). */
export function acrossPopover(list: readonly AccountAcross[], own: readonly UsageAgentView[], nowSec: number): UsageAgentView[] {
  const out: UsageAgentView[] = own.filter((a) => a.line);
  for (const agent of [...new Set(list.map((x) => x.agent))].reverse()) {
    const mine = list.filter((x) => x.agent === agent);
    mine.sort((a, b) => Number(b.uses.length > 0) - Number(a.uses.length > 0));
    out.unshift({
      agent,
      name: mine[0].agentName,
      line: "",
      accounts: mine.map((x) => {
        const n = x.uses.reduce((c, u) => c + u.sessions, 0);
        const bars = accountBars(x.window, nowSec);
        const out = accountOut({ ...x.account, reading: x.window as AccountReading | null }, nowSec);
        return {
          key: x.key,
          position: "",
          name: x.name,
          tag: out ? "out" : "",
          where: x.uses.length
            ? "In use on " + x.uses.map((u) => u.name + (u.sessions ? " (" + u.sessions + ")" : "")).join(", ")
            : "Not in use · signed in on " + x.on.join(", "),
          bars,
          note: bars.length ? "" : accountNote(x.account),
          sessions: n,
        };
      }),
    });
  }
  return out;
}

/** The computers whose numbers are missing or old, in one line ("" = none). */
export function quietWords(sources: readonly { name: string; failed: boolean; asked: boolean }[]): string {
  const old = sources.filter((s) => s.failed && s.asked).map((s) => s.name);
  const none = sources.filter((s) => s.failed && !s.asked).map((s) => s.name);
  const are = (l: string[]) => l.join(" and ") + (l.length === 1 ? " isn't" : " aren't") + " answering";
  return [none.length ? are(none) + ", so accounts used only there are missing." : "", old.length ? are(old) + ": last numbers shown." : ""].filter(Boolean).join(" ");
}
