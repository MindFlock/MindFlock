/**
 * The Routes page (T-029, SPEC §7.2): three tabs — Saved · Running by itself
 * · Canvas — in the lower bar's middle, each with its address; the Canvas is
 * today's Overview, fetched only when its tab is first opened; Ctrl+Y steps
 * Terminals → Routes → Needs you. The markup is SSR (vitest runs in node).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { code, codeFilesWith, css, cssRule } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const PLANS = [
  { id: "builtin:ship", name: "Ship it", description: "Works, tests, opens a PR.", builtin: true, trigger: { kind: "manual", schedule: null, paused: false }, session: {}, steps: [{ id: "a", title: "Agent works" }, { id: "b", title: "Run the tests" }], updated: 0 },
  { id: "p_2", name: "Nightly chores", description: "", builtin: false, trigger: { kind: "schedule", schedule: null, paused: false }, session: {}, steps: [{ id: "a", title: "Agent works" }], updated: 0 },
];
const ROW = { id: "f1", plan_name: "Ship it", cursor: 1, total: 2, state: "running", step: { id: "b", kind: "tests", title: "Run the tests", state: "running", actor: "machine" } };
const INSTANCES = [
  { title: "api-auth", program: "claude", flight: ROW },
  { title: "idle-one", program: "codex", flight: null },
];
vi.mock("../state/queries", async (orig) => ({
  ...(await orig<typeof import("../state/queries")>()),
  useFlightPlans: () => ({ data: PLANS, isLoading: false }),
  useInstances: () => ({ data: INSTANCES }),
  useFlightKinds: () => ({ data: [] }),
  useFlights: () => ({ data: [] }),
  useTestPlans: () => ({ data: undefined }),
  useConfig: () => ({ data: {} }),
  useTicketingSources: () => ({ data: [] }),
  useTicketingCatalog: () => ({ data: [] }),
}));
// Running's cards come from the Needs you stack's caches (T-045).
vi.mock("../state/runs", async (orig) => ({ ...(await orig<typeof import("../state/runs")>()), useOutbox: () => ({ data: undefined }) }));
vi.mock("../components/todo/review/data", async (orig) => ({
  ...(await orig<typeof import("../components/todo/review/data")>()),
  useReviewQuery: () => ({ data: undefined }),
}));

const { useUi } = await import("../state/store");
const RP = await import("../components/routes/RoutesPage");
const { barItem, itemInContext } = await import("../components/bars/registry");
const { installSurfaceHash, parseViewHash, viewHash } = await import("../lib/surfaceHash");
const { nextView, toggleView } = await import("../lib/viewMode");
const { KEYMAP } = await import("../lib/keymap");

afterEach(() => {
  useUi.setState({ view: "grid", skyMode: "mine", focused: null, openDialog: null, dialogTarget: null } as never);
  RP.useRoutesTab.setState({ tab: "saved", savedId: "" });
});

describe("the address", () => {
  it("each tab has its hash, and the hash names the tab back", () => {
    const cases: Array<[string, ReturnType<typeof RP.parseRoutesHash>]> = [
      ["#routes", { tab: "saved" }],
      ["#routes/saved", { tab: "saved" }],
      ["#routes/saved/builtin%3Aship", { tab: "saved", id: "builtin:ship" }],
      ["#routes/running", { tab: "running" }],
      ["#routes/canvas", { tab: "canvas" }],
      ["#routes/canvas/fix%20login", { tab: "canvas", title: "fix login" }],
    ];
    for (const [hash, want] of cases) expect(RP.parseRoutesHash(hash)).toEqual(want);
    expect(RP.routesHash({ tab: "saved" })).toBe("#routes");
    expect(RP.routesHash({ tab: "saved", id: "builtin:ship" })).toBe("#routes/saved/builtin%3Aship");
    expect(RP.routesHash({ tab: "running" })).toBe("#routes/running");
    expect(RP.routesHash({ tab: "canvas" })).toBe("#routes/canvas");
    expect(RP.routesHash({ tab: "canvas", title: "fix login" })).toBe("#routes/canvas/fix%20login");
    // Not the page's: other views, and an unknown tab lands on Saved.
    expect(RP.parseRoutesHash("#sky")).toBeNull();
    expect(RP.parseRoutesHash("#routesx")).toBeNull();
    expect(RP.parseRoutesHash("#routes/nope")).toEqual({ tab: "saved" });
  });

  it("the view hash: Saved and Running are the routes view, the Canvas is the sky", () => {
    expect(parseViewHash("#routes/running")).toEqual({ view: "routes", focus: "", tab: "running" });
    expect(parseViewHash("#routes/saved/p_2")).toEqual({ view: "routes", focus: "", tab: "saved", id: "p_2" });
    expect(parseViewHash("#routes/canvas/a")).toEqual({ view: "sky", focus: "a" });
    RP.useRoutesTab.setState({ tab: "running" });
    expect(viewHash({ view: "routes", skyMode: "all", focused: null })).toBe("#routes/running");
    RP.useRoutesTab.setState({ tab: "saved", savedId: "p_2" });
    expect(viewHash({ view: "routes", skyMode: "all", focused: null })).toBe("#routes/saved/p_2");
  });

  const fakeWin = (hash: string) => {
    const calls: string[] = [];
    const listeners: Array<() => void> = [];
    const loc = { pathname: "/", search: "", hash };
    const set = (url: string) => void (loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "");
    const win = {
      location: loc,
      history: {
        pushState: (_s: unknown, _t: string, url: string) => (calls.push("push " + url), set(url)),
        replaceState: (_s: unknown, _t: string, url: string) => (calls.push("replace " + url), set(url)),
        back: () => calls.push("back"),
      },
      addEventListener: (_t: string, f: () => void) => void listeners.push(f),
      removeEventListener: () => {},
    } as unknown as Window;
    return { win, loc, calls, pop: () => listeners.forEach((f) => f()) };
  };

  it("a #routes/running link opens Running; switching tabs replaces the entry", () => {
    const w = fakeWin("#routes/running");
    const off = installSurfaceHash(w.win);
    expect(useUi.getState().view).toBe("routes");
    expect(RP.useRoutesTab.getState().tab).toBe("running");
    RP.openRoutes("saved", { id: "p_2" });
    expect(w.loc.hash).toBe("#routes/saved/p_2");
    RP.openRoutes("canvas");
    expect(useUi.getState().view).toBe("sky");
    expect(w.loc.hash).toBe("#routes/canvas");
    RP.openRoutes("running");
    expect(w.loc.hash).toBe("#routes/running");
    expect(w.calls.every((c) => c.startsWith("replace "))).toBe(true);
    // Back / Forward onto a Routes address.
    w.loc.hash = "#routes";
    w.pop();
    expect([useUi.getState().view, RP.useRoutesTab.getState().tab]).toEqual(["routes", "saved"]);
    off();
  });
});

describe("the tabs sit in the lower bar's middle while Routes is open", () => {
  it("one bar item, on the Routes view only, folding into the middle's ▾", () => {
    const it = barItem("lower.routes.tabs")!;
    expect(it).toMatchObject({ bar: "lower", zone: "middle", view: "routes", foldAs: { to: "menu" } });
    expect(itemInContext(it, { view: "routes", session: null })).toBe(true);
    expect(itemInContext(it, { view: "terminals", session: null })).toBe(false);
    expect(itemInContext(it, { view: "needs-you", session: null })).toBe(false);
    const menu = it.menuEntry!({ view: "routes", session: null });
    expect((menu.submenu || []).map((e) => ("label" in e ? e.label : ""))).toEqual(["Saved", "Running by itself", "Canvas"]);
  });

  it("Saved · 2 · Running by itself · 1 · Canvas, the open one underlined", () => {
    const counts = { saved: 2, running: 1, canvas: null };
    const html = renderToStaticMarkup(createElement(RP.RoutesTabStrip, { on: "saved", counts }));
    const words = [...html.matchAll(/<span class="mf-bar-label">(.*?)<\/span><\/button>/g)].map((m) => m[1].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim());
    expect(words).toEqual(["Saved 2", "Running by itself 1", "Canvas"]);
    expect(html.match(/rp-tab rp-tab-on/g)).toHaveLength(1);
    expect(html).toMatch(/rp-tab rp-tab-on[^"]*"[^>]*>(?:(?!<\/button>).)*Saved/);
    // The open tab follows the view: the sky is the Canvas.
    expect(RP.currentRoutesTab("sky", "saved")).toBe("canvas");
    expect(RP.currentRoutesTab("routes", "running")).toBe("running");
    expect(RP.currentRoutesTab("grid", "running")).toBeNull();
    const onCanvas = renderToStaticMarkup(createElement(RP.RoutesTabStrip, { on: "canvas", counts }));
    expect(onCanvas).toMatch(/rp-tab rp-tab-on[^"]*"[^>]*>(?:(?!<\/button>).)*Canvas/);
    // The underline is the accent; nothing else on the page takes it.
    const sheet = css("components/routes/routesPage.css");
    expect(cssRule(sheet, ".mf-bar-btn.rp-tab.rp-tab-on")).toContain("box-shadow: inset 0 -2px 0 var(--accent)");
    expect(sheet.match(/var\(--accent\)/g)).toHaveLength(1);
  });

  it("the shell's lower bar draws the tabs; the page's stand-in is gone (T-019)", () => {
    const page = code("components/routes/RoutesPage.tsx");
    expect(page).not.toContain("rp-standin");
    expect(page).not.toContain('<Bar name="lower"');
    expect(code("App.tsx")).toContain("<LowerBar />");
    expect(code("components/LowerBar.tsx")).toContain('<Bar name="lower" ctx={ctx} className="mf-lower-bar" />');
  });
});

describe("the page", () => {
  it("Saved lists the saved routes, what starts each and how many run on it", () => {
    const html = renderToStaticMarkup(createElement(RP.RoutesPageView, { on: "saved" }));
    expect(html).toContain('id="routes-page"');
    expect(html).toContain('data-tab="saved"');
    // No "By hand": only what is not by hand.
    expect(html).not.toContain("By hand");
    // A schedule with no time is not scheduled (judge 8 finding 2).
    expect(html).toContain('<span class="re-item-starts">Not scheduled yet · </span>');
    // A ready-made route with a session on it stays in sight under the shut
    // fold, with its small mark.
    expect(html).toContain('class="re-list-more" aria-expanded="false"');
    expect(html).toMatch(/data-route="builtin:ship"[\s\S]*?aria-label="1 running"/);
    // Your own route opens first when none is named.
    expect(html).toMatch(/<section class="re-editor" aria-label="Route: Nightly chores" data-route="p_2">/);
    // Its Starts sentence; no right column.
    expect(html).toContain('<section class="rs-starts" aria-label="What starts it">');
    expect(html).toContain('<span class="rs-says">Not scheduled yet</span>');
    expect(html).not.toContain("rs-side");
  });

  it("Running by itself draws the server's list: a session on a route, and not one that is idle", async () => {
    const { queryClient } = await import("../state/queries");
    const row = { id: "route:api-auth", group: "route", name: "Ship it", title: "api-auth", agent: "claude", device: "", device_name: "", state: "running", what: "Step 1 of 2", next: "", sends_out: false, stop: "Stop", can_start: true };
    queryClient.setQueryData(["unattended-running"], { rows: [row], count: 1, parts: { route: 1, working: 0, schedules: 0, sources: 0, helpers: 0, total: 1 }, line: "", device: "" });
    const html = renderToStaticMarkup(createElement(RP.RoutesPageView, { on: "running" }));
    queryClient.removeQueries({ queryKey: ["unattended-running"] });
    expect(html).toContain('data-tab="running"');
    expect(html).toContain("api-auth");
    // A route row's button is End route (SPEC §7.2), even from an older
    // server that still says "Stop".
    expect(html).toMatch(/>End route<\/button>/);
    expect(html).not.toMatch(/>Stop<\/button>/);
    expect(html).not.toContain("idle-one");
  });

  it("the Canvas is today's Overview, fetched when its tab is first opened", () => {
    const page = code("components/routes/RoutesPage.tsx");
    expect(page).toContain("const pages = usePagesChunk(true);");
    expect(page).toContain("const { SkyView } = pages;");
    // Nothing but the lazy entry imports SkyView, so its code is in the chunk
    // of pages that load on first open (lazyPages.ts).
    expect(code("lazyPages.ts")).toContain('export { SkyView } from "./components/flights/SkyView";');
    const statics = codeFilesWith('from "../flights/SkyView"')
      .concat(codeFilesWith('from "./components/flights/SkyView"'), codeFilesWith('from "../components/flights/SkyView"'), codeFilesWith('from "./SkyView"'))
      .filter((p) => !p.startsWith("__tests__/") && p !== "lazyPages.ts");
    expect(statics).toEqual([]);
    expect(code("popout/ViewApp.tsx")).toContain("<CanvasView />");
    const canvas = renderToStaticMarkup(createElement(RP.RoutesPageView, { on: "canvas" }));
    expect(canvas).toContain('data-tab="canvas"');
    // Until the chunk arrives, a quiet placeholder; never the lists.
    expect(canvas).toContain("rp-canvas-wait");
    expect(canvas).not.toContain("rp-saved");
  });
});

describe("Ctrl+Y", () => {
  it("cycles Terminals → Routes → Needs you; from the Canvas it goes on to Needs you", () => {
    expect(nextView("grid")).toBe("routes");
    expect(nextView("routes")).toBe("decisions");
    expect(nextView("sky")).toBe("decisions");
    expect(nextView("decisions")).toBe("grid");
    const y = KEYMAP.find((k) => k.id === "view")!;
    expect(y.help?.[2]).toContain("Terminals, Routes and Needs you");
    toggleView();
    expect(useUi.getState().view).toBe("routes");
  });
});
