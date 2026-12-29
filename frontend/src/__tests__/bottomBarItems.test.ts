/**
 * The bottom bar's items (T-018; SPEC §5.5, §5.5.1; OD-50): the usage item
 * (least room first, at most two, the amber dot at 80%, "all waiting"), its
 * popover (per account when the answer has `pools`, the agent's own reading
 * when it has not, `?refresh=1` on opening), the memory item (only when this
 * computer runs short, "Eased" for 10 minutes), the focused session's
 * branch + PR, route and ports, and where each item lives.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: apiMock,
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import type { Instance, MemoryReading } from "../api/types";
import {
  USAGE_HOT,
  agentItemText,
  clockAt,
  fiveHourOf,
  ideasLine,
  poolsOf,
  resetWord,
  updatedWords,
  usageItemModel,
  usagePopoverModel,
  weekOf,
  type UsageAnswer,
} from "../components/bars/items/usage/usageItemModel";
import { EASED_MS, memoryItemState, shortNow } from "../components/bars/items/memory/memoryItemModel";
import {
  branchTitle,
  branchUrl,
  checksIcon,
  portsText,
  prFacts,
  prNumberOf,
  routeItemText,
  sessionPorts,
} from "../components/bars/items/session/sessionItemModel";
import { USAGE_REFRESH_PATH, UsagePopoverBody, usageRefreshQuery } from "../components/usage/UsagePopover";
import { allBarItems, barItem, foldRules, sessionInSight, type BarContext } from "../components/bars/registry";
import { branchMenu } from "../components/bars/items/session/SessionItems";
import "../components/bars/items/memory/MemoryItem";
import "../components/bars/items/usage/UsageItem";
import { barViewOf } from "../components/bars/BottomBar";
import { code, css } from "./sourceText";

const NOW = 1_800_000_000; // epoch s
const H = 3600;

function windowed(name: string, pct: number | null, opts: { end?: number; weekPct?: number; weekEnd?: number; label?: string } = {}) {
  return {
    name,
    label: opts.label ?? name,
    mode: "windowed",
    window: {
      percent_used: pct,
      end: opts.end ?? NOW + 2 * H,
      session: { percent_used: pct, end: opts.end ?? NOW + 2 * H },
      weekly: opts.weekPct != null ? { percent_used: opts.weekPct, end: opts.weekEnd ?? NOW + 4 * 24 * H } : null,
    },
  };
}

const answer = (providers: unknown[], extra: Partial<UsageAnswer> = {}): UsageAnswer =>
  ({ providers, default: "claude", ...extra }) as UsageAnswer;

describe("the usage item: each agent in use, the least room first", () => {
  it("reads `[logo] 42%` for one agent, no dot under 80%", () => {
    const m = usageItemModel(answer([windowed("claude", 42, { label: "Claude Code" })]), { nowSec: NOW });
    expect(m.agents.map((a) => [a.agent, a.name, agentItemText(a, NOW)])).toEqual([["claude", "Claude", "42%"]]);
    expect(m.dot).toBe(false);
    expect(m.title).toContain("Claude 42% of its 5-hour window, starts over at " + clockAt(NOW + 2 * H));
  });

  it("puts the agent with the least room first, at most two, and keeps one when folded", () => {
    const u = answer([windowed("codex", 18), windowed("claude", 42), windowed("aider", 7)]);
    expect(usageItemModel(u, { nowSec: NOW }).agents.map((a) => a.agent)).toEqual(["claude", "codex"]);
    expect(usageItemModel(u, { nowSec: NOW, max: 1 }).agents.map((a) => a.agent)).toEqual(["claude"]);
  });

  it("breaks a tie for the focused session's agent", () => {
    const u = answer([windowed("claude", 30), windowed("codex", 30)]);
    expect(usageItemModel(u, { nowSec: NOW, focusedAgent: "codex" }).agents[0].agent).toBe("codex");
    expect(usageItemModel(u, { nowSec: NOW }).agents[0].agent).toBe("claude");
  });

  it("puts the amber dot in front at 80% or more", () => {
    expect(usageItemModel(answer([windowed("claude", USAGE_HOT - 1)]), { nowSec: NOW }).dot).toBe(false);
    expect(usageItemModel(answer([windowed("claude", USAGE_HOT)]), { nowSec: NOW }).dot).toBe(true);
  });

  it("every account out reads `all waiting · 3:40 pm`", () => {
    const m = usageItemModel(answer([windowed("claude", 100, { end: NOW + H })]), { nowSec: NOW });
    expect(agentItemText(m.agents[0], NOW)).toBe("all waiting · " + clockAt(NOW + H));
    expect(m.dot).toBe(true);
  });

  it("a plan with no reading reads as unknown, never 0% (T-119)", () => {
    const m = usageItemModel(answer([{ name: "claude", label: "Claude", mode: "windowed", window: null }]), { nowSec: NOW });
    expect(m.agents.map((a) => agentItemText(a, NOW))).toEqual(["–"]);
    expect(m.agents[0].pct).toBeNull();
    expect(m.title).toBe("Usage: Claude: no numbers yet");
    expect(m.dot).toBe(false);
  });

  it("a weekly-only plan shows its week", () => {
    const u = answer([
      { name: "claude", label: "Claude", mode: "windowed", window: { window_kind: "weekly", percent_used: 61, end: NOW + 3 * 24 * H, session: null } },
    ]);
    const m = usageItemModel(u, { nowSec: NOW });
    expect(m.agents[0]).toMatchObject({ pct: 61, weekly: true });
    expect(m.title).toContain("61% of its week");
  });

  it("with no plan window it shows the default agent's spend, and nothing with no agent at all", () => {
    const m = usageItemModel(answer([{ name: "aider", label: "Aider", mode: "metered", periods: { day: { cost: 4.2 } } }], { default: "aider" }), { nowSec: NOW });
    expect(m.agents).toEqual([]);
    expect(m.cost?.agent).toBe("aider");
    expect(m.cost?.text).toMatch(/^~\$4\.2/);
    expect(usageItemModel(answer([]), { nowSec: NOW })).toMatchObject({ agents: [], cost: null });
  });

  it("with pools, reads the account with the most room, and is all waiting only when every account is out", () => {
    const pools = {
      claude: {
        agent: "claude",
        accounts: [
          { id: "personal", label: "Personal", position: 1, reading: { session: { percent_used: 100, end: NOW + H } } },
          { id: "work", label: "Work", position: 2, reading: { session: { percent_used: 35, end: NOW + 3 * H } } },
        ],
      },
    };
    const m = usageItemModel(answer([windowed("claude", 100)], { pools }), { nowSec: NOW });
    expect(m.agents[0]).toMatchObject({ pct: 35, allOut: false });
    const out = { claude: { ...pools.claude, accounts: [{ ...pools.claude.accounts[0] }, { ...pools.claude.accounts[1], cooling_until: NOW + 2 * H }] } };
    expect(usageItemModel(answer([windowed("claude", 100)], { pools: out }), { nowSec: NOW }).agents[0]).toMatchObject({ allOut: true, end: NOW + H });
  });
});

describe("the Usage popover", () => {
  it("asks /api/usage?refresh=1 anew every time it opens", async () => {
    const q = usageRefreshQuery();
    expect(USAGE_REFRESH_PATH).toBe("/api/usage?refresh=1");
    expect(q.refetchOnMount).toBe("always");
    expect(q.staleTime).toBe(0);
    apiMock.mockResolvedValueOnce({ providers: [] });
    await q.queryFn();
    expect(apiMock).toHaveBeenCalledWith("/api/usage?refresh=1");
  });

  it("without per-account numbers: the agent's own 5-hour and week bars, each ending in its reset", () => {
    const u = answer([windowed("claude", 72, { end: NOW + 2 * H, weekPct: 41, weekEnd: NOW + 4 * 24 * H })]);
    expect(poolsOf(u)).toBeNull();
    const [agent] = usagePopoverModel(u, NOW);
    expect(agent.accounts).toHaveLength(1);
    expect(agent.accounts[0].bars.map((b) => [b.label, b.text])).toEqual([
      ["5-hour", "72% · " + clockAt(NOW + 2 * H)],
      ["Week", "41% · " + resetWord(NOW + 4 * 24 * H, NOW)],
    ]);
    const html = renderToStaticMarkup(createElement(UsagePopoverBody, { agents: [agent], ideas: "" }));
    expect(html).toContain("5-hour");
    expect(html).toContain("72% · " + clockAt(NOW + 2 * H));
    expect(html).toContain('aria-valuenow="72"');
  });

  it("with pools: each account with its position, name, tag and bars; a missing reading says why", () => {
    const u = answer([windowed("claude", 40)], {
      pools: {
        claude: {
          agent: "claude",
          accounts: [
            { id: "p", label: "Personal", position: 1, reading: { session: { percent_used: 100, end: NOW + H }, weekly: { percent_used: 50, end: NOW + 5 * 24 * H } } },
            { id: "w", label: "Work", position: 2, reading: { session: { percent_used: 20, end: NOW + 4 * H } } },
            { id: "s", label: "Spare", position: 3, kept: true, reading: null, unread: "no_reading" },
            { id: "x", label: "Old", position: 4, signed_in: false, reading: null, unread: "signed_out" },
          ],
        },
      },
    });
    const accts = usagePopoverModel(u, NOW)[0].accounts;
    expect(accts.map((a) => [a.position, a.name, a.tag])).toEqual([
      ["1", "Personal", "out until " + clockAt(NOW + H)],
      // Where a new session starts (the first one in order with room).
      ["2", "Work", "next"],
      ["3", "Spare", "kept for you"],
      ["4", "Old", "needs sign-in"],
    ]);
    expect(accts[0].bars.map((b) => b.hot)).toEqual([true, false]);
    expect(accts[2].note).toBe("No numbers yet");
  });

  it("a metered agent says it pays per use", () => {
    const [a] = usagePopoverModel(answer([{ name: "aider", label: "Aider", mode: "metered", periods: { day: { cost: 1.5 } } }]), NOW);
    expect(a.line).toMatch(/^pay per use · ~\$1\.5/);
    expect(a.accounts).toEqual([]);
  });

  it("says when it was updated", () => {
    expect(updatedWords(NOW - 10, NOW)).toBe("updated just now");
    expect(updatedWords(NOW - 125, NOW)).toBe("updated 2 min ago");
    expect(updatedWords(null, NOW)).toBe("");
  });

  it("one line from Ideas, only when Ideas start by themselves and one waits", () => {
    const s = { ideas: [{ status: "waiting" }], settings: { auto: true, session_limit: 50 }, ready: true, usage: { five_hour: 42 } };
    expect(ideasLine(s)).toBe("Ideas start when Claude is under 50% (now 42%): 1 will start soon.");
    expect(ideasLine({ ...s, ready: false, ideas: [{ status: "waiting" }, { status: "waiting" }] })).toBe(
      "Ideas start when Claude is under 50% (now 42%): 2 are waiting.",
    );
    expect(ideasLine({ ...s, settings: { auto: false } })).toBe("");
    expect(ideasLine({ ...s, ideas: [] })).toBe("");
  });

  it("its footer rows are the three the ticket names, and it opens upward from the bar", () => {
    const src = code("components/usage/UsagePopover.tsx");
    for (const row of ["What scheduled runs cost", "Usage history", "Accounts and switching…"]) expect(src).toContain(`label: "${row}"`);
    expect(src).toContain('openSettings("accounts")');
    expect(barItem("bottom.usage")).toMatchObject({ bar: "bottom", zone: "right" });
  });

  it("reads the meters from either form of a window", () => {
    expect(fiveHourOf({ percent_used: 30, end: NOW })).toEqual({ pct: 30, end: NOW });
    expect(fiveHourOf({ window_kind: "weekly", percent_used: 30 })).toBeNull();
    expect(weekOf({ window_kind: "weekly", percent_used: 30, end: NOW })).toEqual({ pct: 30, end: NOW });
  });
});

describe("the memory item: only when this computer runs short", () => {
  const GB = 1024 ** 3;
  const reading = (level: MemoryReading["level"], cpu?: string): MemoryReading =>
    ({ level, total: 25.4 * GB, available: 3 * GB, cpu: cpu ? { level: cpu, util: 97 } : undefined }) as MemoryReading;

  it("draws nothing while memory and the CPU are calm", () => {
    expect(memoryItemState(reading("ok"), null, 0)).toEqual({ view: null, track: null });
  });

  it("memory low or critical: `Memory tight` with the amber dot, the numbers in the tooltip", () => {
    for (const level of ["low", "critical"] as const) {
      const { view } = memoryItemState(reading(level), null, 0);
      expect(view).toMatchObject({ kind: "tight", text: "Memory tight", dot: true });
      expect(view!.title).toContain("22.4 of 25.4 GB in use");
    }
  });

  it("the CPU busy while memory is calm: `CPU busy`", () => {
    expect(shortNow(reading("ok", "busy"))).toBe("cpu");
    expect(memoryItemState(reading("ok", "overloaded"), null, 0).view).toMatchObject({ text: "CPU busy", dot: true });
  });

  it("after easing: `Eased`, neutral, for 10 minutes, then nothing", () => {
    const { track } = memoryItemState(reading("low"), null, 1000);
    const eased = memoryItemState(reading("ok"), track, 1000 + EASED_MS - 1);
    expect(eased.view).toMatchObject({ kind: "eased", text: "Eased", dot: false });
    expect(memoryItemState(reading("ok"), eased.track, 1000 + EASED_MS).view).toBeNull();
  });

  it("is not optional and lives at the bottom bar's right", () => {
    expect(barItem("bottom.memory")).toMatchObject({ bar: "bottom", zone: "right" });
    expect(barItem("bottom.memory")!.optional).toBeFalsy();
  });
});

describe("the focused session's items", () => {
  const inst = (over: Partial<Instance> = {}) =>
    ({ title: "api-auth", branch: "feat/x", pr_url: null, pr_merged: false, merge_state: null, listening: [], device: undefined, ...over }) as Instance;

  it("the PR follows the branch, with its checks icon", () => {
    const ms = { number: 318, url: "https://github.com/o/r/pull/318", state: "clean", mergeable: true, checks: "ok", can_merge: true, blockers: [] };
    const pr = prFacts(inst({ merge_state: ms }));
    expect(pr).toEqual({ number: 318, url: ms.url, checks: { icon: "check", word: "Checks passed" } });
    expect(prFacts(inst({ pr_url: "https://github.com/o/r/pull/9" }))?.number).toBe(9);
    expect(prFacts(inst({ pr_url: "https://github.com/o/r/pull/9", pr_merged: true }))).toBeNull();
    expect(prNumberOf("https://github.com/o/r/pull/318/files")).toBe(318);
    expect(checksIcon("failed")?.icon).toBe("st-failed");
    expect(checksIcon("none")).toBeNull();
    expect(branchTitle("feat/x", pr)).toContain("PR #318: checks passed");
  });

  it("the branch menu: copy, editor, GitHub, the PR, its checks, Watch the PR, its link", () => {
    const rows = branchMenu(inst({ pr_url: "https://github.com/o/r/pull/318" }));
    const items = rows.filter((r): r is Extract<typeof r, { label: string }> => "label" in r && !!r.label && r.kind !== "group");
    expect(items.map((r) => r.label)).toEqual([
      "Copy branch name",
      "Open in your editor",
      "Open on GitHub",
      "Open the PR",
      "View checks",
      "Watch the PR",
      "Copy link",
    ]);
    expect(items.every((r) => !r.disabled)).toBe(true);
    const none = branchMenu(inst()).filter((r) => "label" in r && r.kind !== "group");
    expect(none.filter((r) => "disabled" in r && r.disabled).map((r) => (r as { label: string }).label)).toEqual([
      "Open on GitHub",
      "Open the PR",
      "View checks",
      "Copy link",
    ]);
    expect(branchUrl("feat/x", "https://github.com/o/r/pull/318")).toBe("https://github.com/o/r/tree/feat/x");
  });

  it("the route reads `Ship it 2/5`, and nothing without a route", () => {
    const row = { id: "f", plan_name: "Ship it", cursor: 1, total: 5, state: "running", step: { id: "s", kind: "test", title: "Run the tests", state: "running", actor: "agent" } };
    expect(routeItemText(row as never)).toBe("Ship it 2/5");
    expect(routeItemText(null)).toBeNull();
    expect(routeItemText({ ...row, state: "cancelled" } as never)).toBeNull();
  });

  it("the ports: the fleet reading's, else the row's; never another device's", () => {
    const fleet = { sessions: { "api-auth": [{ port: 8000, loopback: false, proc: "uvicorn" }, { port: 5173, loopback: true, proc: "vite" }] } };
    expect(sessionPorts(inst(), fleet).map((p) => p.port)).toEqual([5173, 8000]);
    expect(sessionPorts(inst({ listening: [{ port: 3000, loopback: false, proc: "" }] }), null).map((p) => p.port)).toEqual([3000]);
    expect(sessionPorts(inst({ device: "mac-mini" } as Partial<Instance>), fleet)).toEqual([]);
    expect(portsText(sessionPorts(inst(), fleet))).toBe(":5173 :8000");
    expect(portsText([1, 2, 3, 4, 5].map((n) => ({ port: 3000 + n, loopback: false, proc: "" })))).toBe(":3001 :3002 :3003 +2");
  });

  it("show on Terminals with a focused session, hide elsewhere, fold to the branch alone", () => {
    for (const id of ["bottom.branch", "bottom.route", "bottom.ports"]) {
      const it = barItem(id)!;
      expect(it).toMatchObject({ bar: "bottom", zone: "left", optional: true, visibleWhen: sessionInSight });
    }
    expect(foldRules(barItem("bottom.branch")!)[0]?.to).toBe("short");
    expect(foldRules(barItem("bottom.route")!)[0]?.to).toBe("hide");
    const on: BarContext = { view: barViewOf("grid"), session: "api-auth" };
    expect(sessionInSight(on)).toBe(true);
    expect(sessionInSight({ view: barViewOf("decisions"), session: "api-auth" })).toBe(false);
  });
});

describe("the bottom bar in the shell", () => {
  it("is mounted, fixed at the window's foot, and the body keeps its strip", () => {
    expect(code("App.tsx")).toMatch(/<BottomBar \/>/);
    const bars = css("components/bars/bars.css");
    expect(bars).toMatch(/\.mf-bottom-bar\s*\{[^}]*position: fixed;[^}]*bottom: 0;/);
    expect(bars).toMatch(/body:has\(\.mf-bottom-bar\)\s*\{\s*padding-bottom: var\(--bottom-bar-h\);/);
  });

  it("usage and memory live only in the bottom bar: the top bar's gauges are gone", () => {
    expect(code("components/TopBar.tsx")).not.toMatch(/<TopGauges\b/);
    const ids = allBarItems().map((i) => i.id);
    expect(ids).toEqual(expect.arrayContaining(["bottom.usage", "bottom.memory", "bottom.branch", "bottom.route", "bottom.ports"]));
  });

  beforeEach(() => apiMock.mockReset());
});
