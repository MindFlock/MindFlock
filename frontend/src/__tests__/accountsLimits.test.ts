/** Settings › Accounts & limits (SPEC §9.4, T-073).
 *
 * Pinned here:
 *  - a card per pool, its accounts in the pool's order with a position, the
 *    plan line and a 5-hour and a week bar each ending in its reset
 *    ("72% · 3:40 pm", "41% · Mon");
 *  - a drag (or ↑ ↓) is one PUT of the pool's order, and the profiles list
 *    follows it so the New dialog and the account chip show it too;
 *  - two accounts or more: the rules inside the card; one account: what
 *    happens at its limit and "+ Add a second Claude account", no rules;
 *  - the ⋯ menu, the safety line, the retired Kind-first form and hidden
 *    limit-swap select;
 *  - model downshift and Keep usage windows warm moved to Spending with
 *    their keys, and Settings search finds them there. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { AuthProfile } from "../api/types";
import { src } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const M = await import("../components/settings/screens/accounts/accountsModel");
const { PoolCard } = await import("../components/settings/screens/accounts/PoolCard");
const { SETTINGS_SEARCH } = await import("../components/palette/settingsSearch");

/** 3:40 pm today, and a Monday a few days on, as epoch seconds. */
const NOW = new Date(2026, 11, 21, 12, 0, 0).getTime() / 1000; // a Monday noon
const AT_340 = new Date(2026, 11, 21, 15, 40, 0).getTime() / 1000;
const NEXT_MON = new Date(2026, 11, 28, 9, 0, 0).getTime() / 1000;

const POOL: import("../components/settings/screens/accounts/accountsModel").PoolConfig = {
  agent: "claude",
  order: ["personal", "work", "spare"],
  labels: { personal: "Personal", work: "Work", spare: "Spare" },
  policy: "in_order",
  reserve_id: "spare",
  early_pct: 90,
  on_limit: "switch",
  left_out: [],
  share_history: true,
};

const reading = (five: number, week: number) => ({
  session: { percent_used: five, end: AT_340 },
  weekly: { percent_used: week, end: NEXT_MON },
  window_kind: "session" as const,
  percent_used: five,
  end: AT_340,
});

const METERS = {
  claude: {
    agent: "claude",
    accounts: [
      { id: "spare", label: "Spare", position: 3, signed_in: true, reading: reading(12, 5) },
      { id: "work", label: "Work", position: 2, signed_in: true, reading: reading(41, 22) },
      { id: "personal", label: "Personal", position: 1, signed_in: true, reading: reading(72, 41) },
    ],
  },
};

const LOGINS = {
  personal: { signed_in: true, identity: { email: "you@example.com", plan: "Max plan" } },
  work: { signed_in: true, identity: { email: "you@company.com", plan: "Team plan" } },
  spare: { signed_in: true, identity: { email: "spare@example.com", plan: "Pro plan" } },
};

describe("the pool's view", () => {
  const [view] = M.poolViews({ claude: POOL }, METERS, LOGINS, NOW);

  it("lists the accounts in the pool's order, whatever order the meters came in", () => {
    expect(view.accounts.map((a) => [a.position, a.name])).toEqual([
      [1, "Personal"],
      [2, "Work"],
      [3, "Spare"],
    ]);
  });

  it("writes each bar as its share and its reset: '72% · 3:40 pm', '41% · Mon'", () => {
    const p = view.accounts[0];
    expect(p.bars.map((b) => b.label + " · " + b.text)).toEqual(["5-hour · 72% · 3:40 pm", "Week · 41% · Mon"]);
    // The e-mail address the agent wrote is never shown (T-119): the
    // person's own label names the account.
    expect(p.sub).toBe("Max plan · Signed in");
  });

  it("tags the kept account, a spent one, and one that needs a sign-in", () => {
    expect(view.accounts[2].tag).toBe("kept for you");
    const spent = M.poolViews(
      { claude: POOL },
      { claude: { agent: "claude", accounts: [{ id: "personal", label: "Personal", position: 1, reading: reading(100, 60) }] } },
      {},
      NOW,
    )[0];
    expect(spent.accounts[0].tag).toBe("out until 3:40 pm");
    const out = M.poolViews({ claude: POOL }, { claude: { agent: "claude", accounts: [{ id: "work", label: "Work", position: 2, signed_in: false, unread: "signed_out" }] } }, {}, NOW)[0];
    expect(out.accounts[1].tag).toBe("needs sign-in");
    expect(out.accounts[1].note).toBe("Not signed in");
  });

  it("names the agent's own login plainly, and never offers to rename or remove it", () => {
    const own = M.poolViews({ claude: { ...POOL, order: ["default", ...POOL.order] } }, METERS, LOGINS, NOW)[0].accounts[0];
    expect(own.name).toBe("Your own login");
    const menu = M.accountMenu(own, 4);
    expect(menu.find((e) => e.action === "rename")?.disabled).toBeTruthy();
    expect(menu.find((e) => e.action === "remove")?.disabled).toBeTruthy();
  });

  it("has the five actions of the ⋯ menu, Remove last and red", () => {
    const menu = M.accountMenu(view.accounts[2], 3);
    expect(menu.map((e) => e.label)).toEqual(["Rename", "Sign in again", "Keep for sessions I start", "Leave out of rotation", "Remove"]);
    expect(menu.find((e) => e.action === "keep")?.checked).toBe(true);
    expect(menu[4].danger).toBe(true);
  });

  it("shows no card for an agent with no account here", () => {
    expect(M.poolViews({ codex: { agent: "codex", order: [] } }, null, null, NOW)).toEqual([]);
  });

  it("warns about a copied login, the one thing to fix", () => {
    expect(M.loginWarning({ copied_login_with: ["Personal"] })).toBe("Shares its login with Personal. Sign in again so each has its own.");
  });
});

describe("moving an account", () => {
  it("drags Spare to the top", () => {
    expect(M.moveTo(["personal", "work", "spare"], "spare", 0)).toEqual(["spare", "personal", "work"]);
    expect(M.moveTo(["personal", "work", "spare"], "personal", 9)).toEqual(["work", "spare", "personal"]);
  });

  it("puts the profiles list in the same order, leaving keys and other agents where they are", () => {
    const profiles: AuthProfile[] = [
      { id: "personal", kind: "account", provider: "claude" },
      { id: "key", kind: "api_key", provider: "claude" },
      { id: "cx", kind: "account", provider: "codex" },
      { id: "work", kind: "account", provider: "claude" },
      { id: "spare", kind: "account", provider: "claude" },
    ];
    const next = M.profilesInPoolOrder(profiles, "claude", ["spare", "default", "personal", "work"]);
    expect(next.map((p) => p.id)).toEqual(["spare", "key", "cx", "personal", "work"]);
    expect(M.profilesInPoolOrder(next, "claude", ["spare", "personal", "work"])).toEqual(next);
  });

  it("saves the order through the pool, the order the usage popover and new sessions read", () => {
    const screen = src("components/settings/screens/Accounts.tsx");
    expect(screen).toContain('"/api/settings/auth-profiles/pools/" + encodeURIComponent(agent)');
    expect(screen).toContain("profilesInPoolOrder(profiles, agent, changes.order)");
    const card = src("components/settings/screens/accounts/PoolCard.tsx");
    expect(card).toContain("savePool(agent, { order: next }, from)");
    expect(card).toContain('e.key !== "ArrowUp" && e.key !== "ArrowDown"');
  });
});

describe("the card", () => {
  const render = (pool: typeof POOL) => {
    const [view] = M.poolViews({ claude: pool }, METERS, LOGINS, NOW);
    return renderToStaticMarkup(createElement(PoolCard, { view, pool, savePool: () => {}, onAction: () => {}, onAdd: () => {} }));
  };

  it("with three accounts: all three in order with their bars, and the rules inside the card", () => {
    const html = render(POOL);
    const order = [...html.matchAll(/data-account="([a-z]+)"/g)].map((m) => m[1]);
    expect(order).toEqual(["personal", "work", "spare"]);
    expect(html).toContain("5-hour · 72% · 3:40 pm");
    expect(html).toContain("Week · 41% · Mon");
    for (const label of ["When an account hits its limit", "Start new sessions on the next account early", "Use accounts", "Keep one account for sessions I start"]) {
      expect(html).toContain(label);
    }
    expect(html).toContain("3 accounts");
    expect(html).not.toContain("Add a second");
  });

  it("hides the early switch under Spread evenly", () => {
    expect(render({ ...POOL, policy: "spread" })).not.toContain("Start new sessions on the next account early");
  });

  it("with one account: what happens at its limit, and '+ Add a second Claude account', no rules", () => {
    const html = render({ ...POOL, order: ["personal"] });
    expect(html).toContain("When it hits its limit, sessions wait and carry on by themselves at the reset.");
    expect(html).toContain("Add a second Claude account");
    expect(html).not.toContain("When an account hits its limit");
    expect(html).not.toContain("Use accounts");
  });

  it("offers the three things the server does at a limit, and the all-out row (T-119)", () => {
    // The server switches a running session and its conversation goes along
    // (core.limit_switch), asks with one card per batch, or lets it wait.
    expect(M.onLimitOptions().map((o) => [o.value, o.label])).toEqual([
      ["switch", "Switch and continue"],
      ["ask", "Ask me"],
      ["wait", "Wait for reset"],
    ]);
    const html = render(POOL);
    expect(html).toContain("When every account is out");
    expect(M.allOutOptions("claude").map((o) => o.label)).toEqual(["Wait", "Offer Codex"]);
    expect(M.allOutOptions("codex").map((o) => o.label)).toEqual(["Wait", "Offer Claude"]);
    expect(M.allOutHelp("offer", "claude")).toContain("never by itself");
  });

  it("reads on_limit_default truthfully: an updater's pool waits until the person picks", () => {
    expect(M.onLimitHelp("wait", true)).toBe("Not chosen yet: sessions wait for the reset, as before");
    expect(M.onLimitHelp("wait", false)).toBe("Sessions wait and carry on by themselves at the reset");
    expect(M.onLimitHelp("switch", true)).toMatch(/^New pool's default/);
    expect(M.onLimitHelp("switch", false)).toBe("Sessions continue on the next account, same conversation");
    expect(render({ ...POOL, on_limit: "wait", on_limit_default: true })).toContain("Not chosen yet");
    // A pool that says nothing waits (the server's own default for one it
    // never stamped). (The early-switch row shows only under Switch and continue.)
    expect(render({ ...POOL, on_limit: undefined })).not.toContain("Start new sessions on the next account early");
    // Each help fits its one line.
    for (const v of ["switch", "ask", "wait"]) for (const d of [true, false]) expect(M.onLimitHelp(v, d).length).toBeLessThanOrEqual(60);
    expect(M.allOutHelp("offer", "claude").length).toBeLessThanOrEqual(60);
  });
});

describe("the screen", () => {
  const screen = src("components/settings/screens/Accounts.tsx");

  it("always shows the safety line", () => {
    expect(M.SAFETY_LINE).toMatch(/^Logins are never copied\./);
    expect(M.SAFETY_LINE).toContain("never a password or token");
    expect(screen).toContain("<span>{SAFETY_LINE}</span>");
  });

  it("retires the Kind-first form and the hidden limit-swap select", () => {
    expect(screen).not.toContain("KINDS");
    expect(screen).not.toContain("limit_swap");
    const keys = src("components/settings/screens/accounts/ApiKeysCard.tsx");
    expect(keys.indexOf('label="For"')).toBeLessThan(keys.indexOf('label="Key from"'));
  });

  it("links each part of where the plan went to its place", () => {
    expect(M.PLAN_PLACES.map((p) => [p.label, p.href])).toEqual([
      ["Your sessions", "#terminals"],
      ["Ideas", "#your-list"],
      ["Scheduled runs", "#incoming/scheduled"],
      ["Sending tasks", "#settings/new-work"],
    ]);
    const went = M.planWent(METERS, NOW);
    expect(went).toEqual([{ agent: "claude", name: "Claude", pct: 42, line: "42% of the 5-hour window used · resets 3:40 pm" }]);
  });
});

describe("Spending holds model downshift and Keep usage windows warm (SPEC §9.4)", () => {
  const spending = src("components/settings/screens/Spending.tsx");

  it("keeps their settings keys, so saved values carry over", () => {
    expect(spending).toContain('field="model_downshift"');
    expect(spending).toContain("dflt={true}");
    expect(spending).toContain("<WindowRefresh />");
    expect(src("components/settings/screens/accounts/WindowRefresh.tsx")).toContain('api<WrConfig>("/api/window-refresh")');
  });

  it("is where they are no longer: Agents and Agent teams", () => {
    expect(src("components/settings/screens/AgentOrchestration.tsx")).not.toContain("model_downshift");
    expect(src("components/settings/screens/CodingCli.tsx")).not.toContain("function WindowRefresh");
  });

  it("is where Settings search lands for both", () => {
    const find = (label: string) => SETTINGS_SEARCH.find((e) => e.label === label);
    expect(find("Accounts & limits → Keep usage windows warm")).toMatchObject({ key: "spending", anchor: "#wr-row" });
    expect(find("Accounts & limits → Switch to the next model when one runs out")).toMatchObject({
      key: "spending",
      anchor: "#accounts-model-downshift",
    });
    expect(spending).toContain('id="accounts-model-downshift"');
  });
});
