/** T-041 · the route on every tile, and switching it in two clicks (SPEC
 * §5.4, §7.4, §7.5).
 *
 *  - grid/PaneRouteStrip: the chip `Ship it ▾` + the strip segments + "Step
 *    2 of 5" folded into the status row (inline), + "· Run the tests" under a
 *    card (strip); "Put on a route ▾" off a route; a lane route's chip;
 *  - the switch menu: Just the agent 0, the starred routes 1 2 3 with the
 *    current one checked "on it now · stop 3 of 5", More routes…, Start at…,
 *    "Keeps the 2 done stops · undo for 10 s";
 *  - picking posts POST /api/flights/switch at once and the toast offers Undo
 *    for 10 s, which posts the server's undo body back;
 *  - Pane mounts it in PaneStatus's route slot and no longer mounts the old
 *    PaneFlightStrip; ⋯ › Route opens the same menu.
 * The vitest environment is node: components render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { FlightRow } from "../lib/flights";
import type { MenuItem } from "../components/ui/Menu";
import { code } from "./sourceText";

const api = vi.fn();
const toast = vi.fn();
vi.mock("../api/client", () => ({
  api: (...a: unknown[]) => api(...a),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class ApiError extends Error {
    body: unknown;
    constructor(_s: number, m: string, b: unknown) {
      super(m);
      this.body = b;
    }
  },
}));
const retractToast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a), retractToast: (...a: unknown[]) => retractToast(...a) }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const S = await import("../components/grid/PaneRouteStrip");
const { PLANS, SHIP_IT, DOCS } = await import("../components/routes/routePickerFixtures");
const { routeLineOf } = await import("../lib/routeLine");
const { errorPop } = await import("../lib/errorPop");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const row = (o: Partial<FlightRow> = {}): FlightRow =>
  ({
    id: "f_ship",
    plan_name: "Ship it",
    cursor: 2,
    total: 5,
    state: "running",
    step: { id: "s3", kind: "test", title: "Run the tests", state: "running", actor: "robot" },
    ...o,
  }) as FlightRow;

function render(el: ReturnType<typeof h>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  return renderToStaticMarkup(h(QueryClientProvider, { client: qc }, el));
}

const items = (entries: ReturnType<typeof S.switchEntries>) => entries.filter((e): e is MenuItem => e.kind !== "group");

beforeEach(() => {
  api.mockReset();
  toast.mockReset();
  retractToast.mockReset();
  vi.mocked(errorPop).mockReset();
});

describe("the strip on the tile", () => {
  it("inline: the chip, one segment per stop, 'Step 3 of 5' (the sentence names the stop)", () => {
    const html = render(h(S.PaneRouteStrip, { inst: { title: "api-auth", flight: row() }, size: "inline" }));
    expect(html).toContain("pl pl-strip prs prs-inline");
    expect(html).toMatch(/<button[^>]*class="ui-chip prs-chip"[^>]*title="Switch route"[^>]*aria-haspopup="menu"/);
    expect(html).toContain('<span class="ui-chip-label">Ship it</span>');
    expect(html.match(/class="pl-seg /g)?.length).toBe(5);
    expect(html).toContain('<span class="pl-words">Step 3 of 5</span>');
    expect(html).not.toContain("Step 3 of 5 · Run the tests</span>");
    // No running time, ever.
    expect(html).not.toMatch(/\d+\s?(min|s)\b/);
  });

  it("strip (under a card): the stop's name too, and never a button but the chip", () => {
    const html = render(h(S.PaneRouteStrip, { inst: { title: "api-auth", flight: row({ state: "waiting_you" }) }, size: "strip" }));
    expect(html).toContain("prs-strip");
    expect(html).toContain('<span class="pl-words">Step 3 of 5 · Run the tests</span>');
    expect(html.match(/<button/g)?.length).toBe(1);
  });

  it("off a route: 'Put on a route ▾' in the status row, nothing under a card", () => {
    const html = render(h(S.PaneRouteStrip, { inst: { title: "api-auth", flight: null }, size: "inline" }));
    expect(html).toMatch(/<button[^>]*class="btn btn-ghost btn-sm prs-put"[^>]*aria-haspopup="menu"/);
    expect(html).toContain("Put on a route");
    expect(render(h(S.PaneRouteStrip, { inst: { title: "api-auth", flight: null }, size: "strip" }))).toBe("");
    // A route that ended is no route.
    expect(render(h(S.PaneRouteStrip, { inst: { title: "x", flight: row({ state: "done" }) }, size: "strip" }))).toBe("");
  });

  it("a session on a lane route shows that route's chip; a copy window does not", () => {
    const lane = { target: "pr", ask_first: false, owner: "api-auth" };
    const html = render(h(S.PaneRouteStrip, { inst: { title: "api-auth", flight: null, lane }, size: "inline" }));
    expect(html).toContain('data-route="builtin:lane-pr"');
    expect(html).toContain(">Open a PR</span>");
    expect(S.laneRouteOf({ title: "copy", lane })).toBe("");
    expect(S.laneRouteOf({ title: "api-auth", lane: { ...lane, target: "leave" } })).toBe("");
  });

  it("the chip a tile alone on screen leads its full line with", () => {
    expect(render(h(S.PaneRouteChip, { inst: { title: "api-auth", flight: row() } }))).toContain("prs-chip");
    expect(render(h(S.PaneRouteChip, { inst: { title: "api-auth", flight: null } }))).toBe("");
  });
});

describe("the switch menu", () => {
  const onShipIt = { id: SHIP_IT.id, name: "Ship it", line: routeLineOf({ row: row() }) };

  it("Just the agent 0, the starred routes 1 2 3, the current one checked 'on it now · stop 3 of 5'", () => {
    const rows = items(S.switchEntries({ current: onShipIt, plans: PLANS }, () => {}, () => {}));
    expect(rows.slice(0, 4).map((r) => [r.label, r.shortcut])).toEqual([
      ["Just the agent", "0"],
      ["Ship it", undefined],
      ["Ticket to merge", "2"],
      ["Docs review", "3"],
    ]);
    const cur = rows[1];
    expect(cur.checked).toBe(true);
    expect(cur.detail).toBe("on it now · stop 3 of 5");
    expect(cur.onSelect).toBeUndefined();
    expect(rows[2].checked).toBeUndefined();
  });

  it("More routes… counts the rest; Start at… lists each starred route's stops", () => {
    const rows = items(S.switchEntries({ current: onShipIt, plans: PLANS }, () => {}, () => {}));
    const more = rows.find((r) => r.label === "More routes…")!;
    expect(more.detail).toBe("2 more");
    const startAt = rows.find((r) => r.label === "Start at…")!;
    const routes = startAt.submenu as MenuItem[];
    expect(routes.map((r) => r.label)).toEqual(["Docs review", "Ship it", "Ticket to merge"]);
    const docs = routes[0].submenu as MenuItem[];
    expect(docs.map((r) => r.label)).toEqual(["1. Agent works", "2. Look over the guide"]);
  });

  it("a pick is one click: the row calls pick with the route (and the stop, from Start at…)", () => {
    const pick = vi.fn();
    const rows = items(S.switchEntries({ current: onShipIt, plans: PLANS }, pick, () => {}));
    rows.find((r) => r.label === "Docs review")!.onSelect!();
    expect(pick).toHaveBeenLastCalledWith(DOCS.id);
    const startAt = rows.find((r) => r.label === "Start at…")!.submenu as MenuItem[];
    ((startAt[0].submenu as MenuItem[])[1].onSelect as () => void)();
    expect(pick).toHaveBeenLastCalledWith(DOCS.id, "s2");
  });

  it("with only the row's brief loaded, the current route is found by its name", () => {
    const rows = items(S.switchEntries({ current: { ...onShipIt, id: "" }, plans: PLANS }, () => {}, () => {}));
    expect(rows[1]).toMatchObject({ label: "Ship it", checked: true, detail: "on it now · stop 3 of 5" });
    const adhoc = items(S.switchEntries({ current: { id: "", name: "Route on api-auth", line: null }, plans: PLANS }, () => {}, () => {}));
    expect(adhoc.find((r) => r.checked)).toMatchObject({ label: "Route on api-auth", detail: "on it now" });
    expect(adhoc.filter((r) => r.checked)).toHaveLength(1);
  });

  it("off a route, Just the agent is the checked one", () => {
    const rows = items(S.switchEntries({ current: null, plans: PLANS }, () => {}, () => {}));
    expect(rows[0]).toMatchObject({ label: "Just the agent", checked: true, detail: "now" });
    expect(rows[1].shortcut).toBe("1");
  });

  it("the one line: what is kept and the undo window", () => {
    expect(S.switchHint(4, true)).toBe("Keeps the 4 done stops · undo for 10 s");
    expect(S.switchHint(1, true)).toBe("Keeps the 1 done stop · undo for 10 s");
    expect(S.switchHint(0, true)).toBe("Nothing is done yet · undo for 10 s");
    expect(S.switchHint(0, false)).toBe("Starts after the agent's stop · undo for 10 s");
    expect(S.doneStops(onShipIt.line)).toBe(2);
    expect(S.onItNow(onShipIt.line)).toBe("on it now · stop 3 of 5");
  });
});

describe("switching, and its Undo", () => {
  it("posts the switch at once; the toast offers Undo for 10 s, which posts the undo body back", async () => {
    const undo = { title: "api-auth", back_to: "f_ship", lane: "leave" };
    api.mockResolvedValueOnce({ flight: { id: "f_docs" }, from: "f_ship", kept: 2, route: DOCS.id, undo });
    await S.switchRoute("api-auth", DOCS.id, { to: "Docs review", from: "Ship it" });
    expect(api).toHaveBeenCalledWith("/api/flights/switch", { json: { title: "api-auth", plan_id: DOCS.id } });
    // Said at the click (judge 3, D8), then replaced in place by the answer.
    const [asked, askedOpts] = toast.mock.calls[0];
    expect(asked).toBe("Putting api-auth on Docs review…");
    expect(askedOpts).toMatchObject({ id: "route-switch:api-auth", icon: "st-waiting" });
    const [msg, opts] = toast.mock.calls[1];
    expect(msg).toBe("api-auth started Docs review");
    expect(opts.id).toBe("route-switch:api-auth");
    expect(opts.duration).toBe(S.UNDO_MS);
    expect(S.UNDO_MS).toBe(10_000);
    expect(opts.action.label).toBe("Undo");

    api.mockResolvedValueOnce({ flight: { id: "f_ship2" }, from: "f_docs", kept: 0, route: SHIP_IT.id, undo: null });
    opts.action.onClick();
    await vi.waitFor(() => expect(toast).toHaveBeenCalledTimes(3));
    expect(api).toHaveBeenLastCalledWith("/api/flights/switch", { json: undo });
    expect(toast.mock.calls[2][0]).toBe("api-auth is back on Ship it");
  });

  it("Start at… sends the stop; Just the agent reads as taking it off", async () => {
    api.mockResolvedValue({ flight: null, from: "f_ship", kept: 2, route: "none", undo: { title: "a", back_to: "f_ship", lane: "leave" } });
    await S.switchRoute("a", DOCS.id, { startAt: "s2", to: "Docs review", from: "Ship it" });
    expect(api).toHaveBeenLastCalledWith("/api/flights/switch", { json: { title: "a", plan_id: DOCS.id, start_at: "s2" } });
    await S.switchRoute("a", "none", { to: "Just the agent", from: "Ship it" });
    expect(toast.mock.calls[2][0]).toBe("Taking a off Ship it…");
    expect(toast.mock.calls[3][0]).toBe("Took a off Ship it");
  });

  it("a refusal opens the error card with the server's words, and no toast", async () => {
    const { ApiError } = await import("../api/client");
    api.mockRejectedValueOnce(new ApiError(409, "Conflict", { error: "no_repo", detail: "no repository" }));
    expect(await S.switchRoute("a", DOCS.id, { to: "Docs review", from: "Ship it" })).toBeNull();
    expect(errorPop).toHaveBeenCalledWith("Switching the route failed", "no repository");
    // The "Putting…" said at the click is taken down; nothing says it worked.
    expect(toast).toHaveBeenCalledTimes(1);
    expect(retractToast).toHaveBeenCalledWith("Putting a on Docs review…");
  });

  it("⋯ › Route reaches the menu on the chip on screen, else says no", () => {
    const g = globalThis as Record<string, unknown>;
    const had = g.window;
    const target = new EventTarget();
    g.window = target;
    try {
      expect(S.openRouteSwitch("api-auth")).toBe(false);
      const on = (e: Event) => (e as CustomEvent).detail.title === "api-auth" && e.preventDefault();
      target.addEventListener("mf-route-switch", on);
      expect(S.openRouteSwitch("api-auth")).toBe(true);
      expect(S.openRouteSwitch("other")).toBe(false);
    } finally {
      g.window = had;
    }
  });
});

describe("Pane wiring", () => {
  const pane = code("components/grid/Pane.tsx");

  it("the route slot holds the strip; the old PaneFlightStrip is off the tile", () => {
    expect(pane).toContain("route={(size) => (routeStripShown(inst, size) ? <PaneRouteStrip inst={inst} size={size} /> : null)}");
    expect(pane).toContain("line={fullLine ? <PaneFullLine inst={inst} chip={<PaneRouteChip inst={inst} />} /> : null}");
    expect(pane).not.toContain("PaneFlightStrip");
  });

  it("⋯ › Route: Switch route… and Put on a route… open the menu; Edit opens the route's editor", () => {
    expect(pane).toContain('onSwitch: () => openRouteSwitch(title) || showTab("flight"),');
    expect(pane).toContain('onPutOnRoute: () => openRouteSwitch(title) || showTab("flight"),');
    expect(pane).toContain('onEdit: () => void editRouteOf(routeRow.id, () => showTab("flight")),');
  });
});
