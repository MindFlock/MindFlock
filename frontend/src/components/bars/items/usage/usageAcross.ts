/** One account is one line, however many of your computers use it: the
 * Usage pop-up lists each account once with the computers that use it
 * (acrossPopover). The bar shows only the working computer's account
 * (workingItem), and a dot for another computer's that is nearly out.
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
  usageItemModel,
  weekOf,
  type AccountReading,
  type PoolAccount,
  type UsageAgentView,
  type UsageAnswer,
  type UsageItemAgent,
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

/** An account in use on another computer that is nearly out or waiting:
 * the bar's dot, never its number. */
export interface ElsewhereHot {
  key: string;
  /** "Claude Work". */
  name: string;
  /** "rig", "rig and mac-mini". */
  where: string;
  /** "is nearly out", "is waiting until 3:40 pm". */
  words: string;
}

/** The accounts in use on other computers than `device` ("" for this one)
 * that are at USAGE_HOT or more, or out. An account in use on `device`
 * too is the working computer's own, shown already. */
export function elsewhereHot(list: readonly AccountAcross[], device: string, nowSec: number): ElsewhereHot[] {
  const out: ElsewhereHot[] = [];
  for (const x of list) {
    if (!x.uses.length || x.uses.some((u) => u.device === device)) continue;
    const head = shareOf(x.window);
    const gone = accountOut({ ...x.account, reading: x.window as AccountReading | null }, nowSec);
    if (!gone && !(head?.pct != null && head.pct >= USAGE_HOT)) continue;
    const end = x.account.cooling_until || head?.end || null;
    out.push({
      key: x.key,
      name: x.agentName + " " + x.name,
      where: whereWords(x.uses),
      words: gone ? "is waiting" + (end ? " until " + resetWord(end, nowSec) : "") : "is nearly out",
    });
  }
  return out;
}

/** The bar: the account in use on the computer you are working on, one logo
 * and one share (its dot at USAGE_HOT), or "all waiting" when every account
 * of that agent is out; `elsewhere`, the accounts of other computers that
 * are nearly out or waiting (a dot of their own, no number). The tooltip
 * says both. `device`: the working computer ("" for this one); a computer
 * whose numbers are missing gives nothing to draw. */
export function workingItem(
  sources: readonly UsageSource[],
  device: string,
  focusedAgent: string | null,
  nowSec: number,
): UsageItemModel & { elsewhere: ElsewhereHot[] } {
  const src = sources.find((s) => s.device === device) ?? sources[0];
  const here = src && src.device === device ? src : null;
  const read = here ? usageItemModel(here.usage, { focusedAgent, nowSec, max: 1, rows: here.rows }) : null;
  // A computer not read yet still shows its session's agent, not known (–),
  // so the Usage menu stays one click away.
  const base: UsageItemModel =
    read && (read.agents.length || read.cost)
      ? read
      : focusedAgent && device
        ? { agents: [unread(focusedAgent)], dot: false, title: "Usage: " + shortAgent(focusedAgent) + " not read yet", cost: null }
        : (read ?? { agents: [], dot: false, title: "Usage", cost: null });
  const elsewhere = elsewhereHot(accountsAcross(sources, nowSec), device, nowSec);
  const name = here?.name ?? sources.find((s) => s.device === device)?.name ?? "";
  const where = name && sources.length > 1 ? " (on " + name + ")" : "";
  const title =
    base.title.replace(/^Usage: /, "Usage" + where + ": ") +
    (elsewhere.length ? ". " + elsewhere.map((e) => e.name + " on " + e.where + " " + e.words).join(". ") + "." : "");
  return { ...base, title, elsewhere };
}

function unread(agent: string): UsageItemAgent {
  return { agent, name: shortAgent(agent), pct: null, end: null, weekly: false, allOut: false, account: "", sessions: 0 };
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
