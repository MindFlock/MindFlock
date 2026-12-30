/** Settings › Notifications' matrix (SPEC §9.3, T-065): 42 switches become
 * 8 rows without losing one.
 *
 * Pinned here, on the screen as it renders from the server's answer:
 *  - 8 rows in the spec's order, each with its count and a switch for This
 *    computer and one for Phone; "2 of 6" where a group is partly on, and
 *    pressing that switch turns the whole group on;
 *  - an off channel is greyed with its own Set up…, and its switches can't
 *    be pressed;
 *  - opening Routes lists its 2 events, each with both switches and its
 *    default;
 *  - a matrix switch is one save for its group and its channel, and the
 *    answer lands in the shared query at once.
 * The server side (the 8 groups, the per-channel saves, a 0.24 rules file
 * keeping its effect) is tests/unit/test_notify_groups.py. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const store: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (k in store ? store[k] : null),
  setItem: (k: string, v: string) => {
    store[k] = String(v);
  },
  removeItem: (k: string) => {
    delete store[k];
  },
});
const api = vi.fn();
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const g = globalThis as Record<string, unknown>;
g.window ??= { isSecureContext: true };
g.document ??= { documentElement: { getAttribute: () => null, classList: { contains: () => false } }, getElementById: () => null, addEventListener: () => {}, removeEventListener: () => {} };

const { QueryClientProvider } = await import("@tanstack/react-query");
const { queryClient } = await import("../state/queries");
const { Notifications, GroupDrill, ColumnHead, GroupRow, saveRules } = await import("../components/settings/screens/Notifications");
const { groupRules, cellState, nextCellValue, cellLabel, ruleChanged, channelOffWhy, matrixChannels, showAppColumn, NO_RULE_LINE, NO_RULE_KINDS, ruleOnFor } = await import(
  "../components/settings/screens/notifyCopy"
);

/** The server's groups and rules, as GET /api/notify/config sends them. */
const GROUPS: Array<[string, string, number]> = [
  ["sessions", "Sessions", 6],
  ["routes", "Routes", 2],
  ["prs", "Pull requests", 3],
  ["needs", "Needs you", 6],
  ["verify", "Verify", 7],
  ["usage", "Usage & money", 3],
  ["safety", "Safety", 5],
  ["computer", "This computer", 10],
];
function config() {
  const rules = GROUPS.flatMap(([id, , n]) =>
    Array.from({ length: n }, (_, i) => ({
      id: id + "_" + i,
      label: "Event " + i + " of " + id,
      description: "One plain line.",
      group: id,
      enabled: true,
      // Sessions: 2 of 6 on for the phone.
      phone: id === "sessions" ? i < 2 : true,
      default_on: !(id === "routes" && i === 1),
    }))
  );
  rules.find((r) => r.id === "routes_0")!.label = "A route needs you";
  rules.find((r) => r.id === "routes_1")!.label = "A route finishes";
  return { rules, groups: GROUPS.map(([id, label]) => ({ id, label })), policies: [] };
}

function render(el: ReturnType<typeof createElement>): string {
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, el));
}

/** The matrix rows: one `notifications.group.<id>` row each. */
function rows(html: string): string[] {
  return [...html.matchAll(/id="notifications\.group\.([a-z]+)"/g)].map((m) => m[1]);
}

describe("the matrix", () => {
  queryClient.setQueryData(["notify-config"], config());
  const html = render(createElement(Notifications, { gotoScreen: () => {} } as never));

  it("shows 8 rows in the spec's order, each with its count and two switches", () => {
    expect(rows(html)).toEqual(GROUPS.map(([id]) => id));
    expect(html).toContain("The bell always lists everything");
    for (const [id, label, n] of GROUPS) {
      const row = html.split('id="notifications.group.' + id + '"')[1].split('id="notifications.group.')[0].split('class="ui-card-more"')[0];
      expect(row, id).toContain(">" + label.replace("&", "&amp;") + "<");
      expect(row, id).toContain("· " + n);
      expect((row.match(/role="switch"/g) || []).length, id).toBe(2);
    }
    // Where alerts go first, then the matrix; 42 rules, 8 rows.
    expect(html.indexOf("Where alerts go")).toBeLessThan(html.indexOf("What sends one"));
  });

  it("a partly-on group says how many, and its switch turns them all on", () => {
    const sessions = html.split('id="notifications.group.sessions"')[1].split('id="notifications.group.routes"')[0];
    expect(sessions).toContain('data-state="partial"');
    expect(sessions).toContain(">2 of 6<");
    expect(sessions).toContain('aria-label="Sessions on Phone: 2 of 6 on"');
    const c = cellState(config().rules.filter((r) => r.group === "sessions"), "phone");
    expect(c).toEqual({ on: 2, total: 6, state: "partial" });
    expect(nextCellValue(c)).toBe(true);
    expect(nextCellValue({ on: 6, total: 6, state: "on" })).toBe(false);
    expect(cellLabel("Routes", "computer", { on: 0, total: 2, state: "off" })).toBe("Routes on This computer: off");
  });

  it("This computer off here (no notifications in this test's browser): its column is greyed with Set up…", () => {
    const head = html.split('class="notif-mx-head"')[1].split('data-ui-row=""')[0];
    expect(head).toMatch(/class="notif-mx-col is-off" data-channel="computer"[^>]*>[\s\S]*data-setup="computer"[^>]*>Set up…</);
    expect(head).not.toContain('data-setup="phone"');
    // Every This computer switch is disabled; no Phone switch is.
    const cells = [...html.matchAll(/data-channel="(computer|phone)" data-state="([a-z]+)"( title="[^"]*")?><button([^>]*)>/g)];
    expect(cells.length).toBe(16);
    for (const m of cells) expect(m[4].includes('disabled=""'), m[0]).toBe(m[1] === "computer");
    // Judge 7 daily 6: a switch that can't be pressed is drawn OFF, whatever
    // was chosen (kept in data-state), and says why and how on the cell.
    const why = channelOffWhy("computer", "unsupported", true);
    for (const m of cells.filter((c) => c[1] === "computer")) {
      expect(m[4]).toContain('aria-checked="false"');
      expect(m[3]).toBe(' title="' + why + '"');
      expect(m[4]).toContain("off for now. " + why);
    }
    expect(cells.filter((c) => c[1] === "computer" && c[2] === "on").length).toBeGreaterThan(0);
    // No "5 of 6" beside a switch that is drawn off.
    const sessions = html.split('id="notifications.group.sessions"')[1].split('id="notifications.group.routes"')[0];
    expect(sessions.split('data-channel="computer"')[1].split('data-channel="phone"')[0]).not.toContain("notif-mx-part");
    // One line under the heads says how to turn it on, and that nothing is lost.
    expect(html).toContain("This computer is off, so its switches are drawn off. Set up… at the top of its column turns it on; what you chose here is kept for then.");
  });
});

describe("an off Phone column", () => {
  it("is greyed with its own Set up…", () => {
    const whyOff = (ch: "computer" | "phone") => channelOffWhy(ch, "on", false);
    const head = render(createElement(ColumnHead, { first: "Group", whyOff, onSetUp: () => {} }));
    expect(head).toMatch(/notif-mx-col is-off" data-channel="phone"/);
    expect(head).toContain('data-setup="phone"');
    expect(head).not.toContain('data-setup="computer"');
    const group = groupRules(config().rules)[1];
    const row = render(createElement(GroupRow, { group, whyOff, onOpen: () => {} }));
    expect(row).toMatch(/data-channel="phone" data-state="on" title="Phone alerts are off\. Set them up to use this column\."><button[^>]*aria-checked="false"[^>]*disabled=""[^>]*>/);
    expect(row).toMatch(/data-channel="computer" data-state="on"><button[^>]*aria-checked="true"[^>]*>/);
    expect(row).not.toMatch(/data-channel="computer" data-state="on"><button[^>]*disabled=""[^>]*>/);
    expect(head).toContain("Phone is off, so its switches are drawn off.");
  });
});

describe("opening Routes", () => {
  it("lists its 2 events, each with both switches and its default", () => {
    const routes = groupRules(config().rules).find((x) => x.id === "routes")!;
    const html = render(createElement(GroupDrill, { group: routes, whyOff: () => "", onSetUp: () => {}, gotoScreen: () => {} }));
    const events = [...html.matchAll(/id="notifications\.rule\.([a-z_0-9]+)"/g)].map((m) => m[1]);
    expect(events).toEqual(["routes_0", "routes_1"]);
    expect(html).toContain(">A route needs you<");
    expect(html).toContain(">A route finishes<");
    expect((html.match(/role="switch"/g) || []).length).toBe(4);
    expect(html).toContain("One plain line. · Default: on");
    // routes_1 is off by default and on here: changed, and says so.
    expect(html).toContain("One plain line. · Default: off");
    expect(ruleChanged(routes.rules[1])).toBe(true);
    expect(ruleChanged(routes.rules[0])).toBe(false);
  });
});

describe("a matrix switch", () => {
  it("turning a group's phone off is one save for that group and channel, and its events read off at once", async () => {
    const after = config().rules.map((r) => (r.group === "routes" ? { ...r, phone: false } : r));
    api.mockResolvedValueOnce({ rules: after });
    await saveRules("/api/notify/groups/routes", { enabled: false, channel: "phone" }, null, "Off: Routes on Phone");
    expect(api).toHaveBeenCalledWith("/api/notify/groups/routes", { json: { enabled: false, channel: "phone" } });
    const cached = queryClient.getQueryData<{ rules: Array<{ id: string; group: string; phone: boolean; enabled: boolean }> }>(["notify-config"]);
    const routes = cached!.rules.filter((r) => r.group === "routes");
    expect(routes.map((r) => [r.phone, r.enabled])).toEqual([
      [false, true],
      [false, true],
    ]);
  });
});

describe("the iPhone app column", () => {
  it("shows only once a phone with the app is paired or the relay address is set", () => {
    expect(showAppColumn([], { relay_set: false, relay_problem: "" })).toBe(false);
    expect(showAppColumn([{ kind: "browser" }], null)).toBe(false);
    expect(showAppColumn([{ kind: "app" }], null)).toBe(true);
    expect(showAppColumn([], { relay_set: true, relay_problem: "" })).toBe(true);
    // An address that was refused is still one the person set.
    expect(showAppColumn(null, { relay_set: false, relay_problem: "The address must start with https://" })).toBe(true);
    expect(matrixChannels(false).map((c) => c.id)).toEqual(["computer", "phone"]);
    expect(matrixChannels(true).map((c) => c.id)).toEqual(["computer", "phone", "app"]);
  });

  it("a group row has a third switch that reads the rule's `app` flag", () => {
    const rules = config().rules.filter((r) => r.group === "routes").map((r, i) => ({ ...r, app: i === 0 }));
    const group = groupRules(rules)[0];
    const whyOff = (ch: "computer" | "phone" | "app") => channelOffWhy(ch, "on", true, true);
    const row = render(createElement(GroupRow, { group, whyOff, onOpen: () => {}, channels: matrixChannels(true) }));
    expect((row.match(/role="switch"/g) || []).length).toBe(3);
    expect(row).toContain('class="ui-row notif-mx-row has-app"');
    expect(row).toMatch(/data-channel="app" data-state="partial"/);
    expect(row).toContain('aria-label="Routes on iPhone app: 1 of 2 on"');
    expect(ruleOnFor({ id: "x" }, "app")).toBe(true);
    expect(ruleOnFor({ id: "x", app: false }, "app")).toBe(false);
  });

  it("while the app's notifications are off its head says Set up…, and its switches still work", () => {
    const whyOff = (ch: "computer" | "phone" | "app") => channelOffWhy(ch, "on", true, false);
    const head = render(createElement(ColumnHead, { first: "Group", whyOff, onSetUp: () => {}, channels: matrixChannels(true) }));
    expect(head).toMatch(/notif-mx-col is-off" data-channel="app"[^>]*>[\s\S]*data-setup="app"[^>]*>Set up…</);
    expect(head).toContain(">iPhone app<");
    const group = groupRules(config().rules)[1];
    const row = render(createElement(GroupRow, { group, whyOff, onOpen: () => {}, channels: matrixChannels(true) }));
    // Turning a rule off everywhere must reach the app too, set up or not.
    expect(row).not.toMatch(/data-channel="app" data-state="[a-z]+"><button[^>]*disabled=""/);
  });

  it("a rule the app alone differs on is marked changed only while the column shows", () => {
    const rule = { id: "r", enabled: true, phone: true, app: false, default_on: true };
    expect(ruleChanged(rule)).toBe(false);
    expect(ruleChanged(rule, true)).toBe(true);
  });

  it("names the cards no rule covers in one short line", () => {
    expect(NO_RULE_KINDS.map(([k]) => k)).toEqual(["setup", "ship", "finished", "ready_for_pr", "branch_moved", "checks", "pr_checks", "share_history", "memory_move", "device_takes", "finish_line"]);
    expect(NO_RULE_LINE.split("\n").length).toBe(1);
    expect(NO_RULE_LINE.length).toBeLessThan(200);
    expect(NO_RULE_LINE).not.toMatch(/device/i);
  });
});
