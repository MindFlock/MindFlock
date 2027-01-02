/** The upper and the lower bar (SPEC §5.1, T-019). The upper bar is what you
 * do, app-wide: logo, sidebar, + New, the top box's slot, then bell · ⋯ ·
 * ? · Settings. The lower bar is where you are: the views read as the loop
 * (Incoming › Routes › Needs you), a hairline, Terminals ▾ (Panes on
 * screen), then the open view's own controls in its middle. The sidebar's
 * View row and the upper bar's old view toggle are gone; the old fold of
 * the bar's words into ⋯ (fitTopBar) is gone with them: the side groups keep
 * their full width and the box gives way. */

/// <reference types="vite/client" />
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";

/** A Map-backed localStorage, installed BEFORE the store module loads. */
const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
// The bar's bell and mic are their own suites; here they are only neighbours.
vi.mock("../components/NotificationsBell", () => ({ NotificationsBell: () => null }));
vi.mock("../components/TopBarMic", () => ({ TopBarMic: () => null }));
vi.mock("../components/EventToasts", () => ({ redrawFavicon: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { useUi } = await import("../state/store");
const { TopBar, moreEntries } = await import("../components/TopBar");
const { LowerBar, loopTabs, paneEntries, tabKeyTarget } = await import("../components/LowerBar");
// The Routes page registers its tabs as the lower bar's middle on Routes.
await import("../components/routes/RoutesPage");
const { KEYMAP } = await import("../lib/keymap");

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in (after the imports: some modules probe
// for a real one when they load). A bare `window` is a browser tab.
(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  title: "MindFlock",
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};
(globalThis as Record<string, unknown>).window ??= globalThis;

/** A server render reads the store's INITIAL state (zustand's server
 * snapshot), so a patch lands in both. */
function setUi(patch: Record<string, unknown>) {
  useUi.setState(patch as never);
  Object.assign(useUi.getInitialState(), useUi.getState());
}

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const at = (html: string, needle: string) => {
  const i = html.indexOf(needle);
  expect(i, needle).toBeGreaterThanOrEqual(0);
  return i;
};

afterEach(() => {
  setUi({ view: "grid", viewMode: "auto", sidebarHidden: false, narrow: false, openDialog: null });
});

describe("the upper bar: exactly SPEC §5.1's items, in order", () => {
  const bar = () => render(createElement(TopBar));

  it("logo + wordmark · sidebar · a hairline · + New · the top box · ⋯ · ? · Settings", () => {
    const html = bar();
    const order = [
      'id="brand-logo-btn"',
      'id="sidebar-toggle"',
      'class="tb-hair"',
      'id="new-btn"',
      'id="tb-box"',
      'id="more-btn"',
      'id="tb-help-btn"',
      'id="settings-btn"',
    ].map((n) => at(html, n));
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // The wordmark is in the logo's button; What's new is its tooltip.
    expect(html).toMatch(/id="brand-logo-btn"[^>]*>.*<span class="tb-word">MindFlock<\/span>/);
    // + New is the primary button, the bar's one accent.
    expect(html).toMatch(/<button id="new-btn" type="button" class="btn btn-primary btn-sm tb-new"/);
    // The window's title bar: a toolbar.
    expect(html).toMatch(/^<header id="topbar" class="mf-upper-bar" role="toolbar" aria-label="The upper bar"/);
  });

  it("no version number, no gauges, no theme toggle, no views, and none of the old words on it", () => {
    const html = bar();
    // (Text only: an icon's path data has "v3.2" in it.)
    expect(html.replace(/<svg[\s\S]*?<\/svg>/g, "")).not.toMatch(/v\d+\.\d+/);
    for (const gone of [
      "tb-gauge",
      'id="theme-btn"',
      "tb-views",
      'id="intake-btn"',
      'id="todo-btn"',
      'id="schedule-btn"',
      'id="ideas-btn"',
      'id="router-btn"',
      'id="popped-btn"',
      "tb-version-word",
    ])
      expect(html, gone).not.toContain(gone);
    const top = code("components/TopBar.tsx");
    expect(top).not.toContain("fitTopBar");
    expect(top).not.toContain("TopGauges");
  });

  it("a browser tab keeps no room for traffic lights", () => {
    const html = bar();
    expect(html).not.toContain("data-mac");
  });

  it("the side groups share the free space and keep their full width; each drag gutter keeps 16 px", () => {
    const s = css("components/TopBar.css");
    expect(s).toMatch(/#topbar \{[^}]*grid-template-columns: minmax\(max-content, 1fr\) minmax\(180px, 540px\) minmax\(max-content, 1fr\);/);
    expect(s).toMatch(/#topbar \{[^}]*height: var\(--upper-bar-h\);[^}]*background: var\(--panel\);/);
    expect(s).toMatch(/#topbar \.tb-side \{[^}]*min-width: max-content;/);
    expect(s).toMatch(/#topbar \.tb-drag \{[^}]*min-width: 16px;/);
    expect(s).toMatch(/#topbar\[data-mac-lights\] \.tb-side-l \{\s*padding-left: 76px;/);
    expect(s).toMatch(/#topbar \{[^}]*-webkit-app-region: drag;/);
    expect(s).toMatch(/#topbar button,[^{]*\{\s*-webkit-app-region: no-drag;/);
  });
});

describe("⋯ More", () => {
  const actions = {
    restartToUpdate: vi.fn(),
    sharedFiles: vi.fn(),
    prompts: vi.fn(),
    recent: vi.fn(),
    favorites: vi.fn(),
    theme: vi.fn(),
  };
  const labels = (e: ReturnType<typeof moreEntries>) => e.map((r) => ("label" in r ? r.label : "—"));
  const keys: Record<string, string> = { hub: "Alt+H", reopen: "Ctrl+Shift+T", theme: "Ctrl+Shift+L" };

  it("Shared files, Prompts, Recently closed, Favorites, then the theme; no Help row", () => {
    const e = moreEntries({ update: "", windows: [], windowCount: 0, light: false, key: (id) => keys[id] }, actions);
    expect(labels(e)).toEqual(["Shared files", "Prompts", "Recently closed", "Favorites", "—", "Light theme"]);
    expect(e.find((r) => "id" in r && r.id === "theme")).toMatchObject({ shortcut: "Ctrl+Shift+L" });
    expect(e.find((r) => "id" in r && r.id === "shared")).toMatchObject({ shortcut: "Alt+H" });
    expect(labels(moreEntries({ update: "", windows: [], windowCount: 0, light: true, key: () => undefined }, actions)).at(-1)).toBe(
      "Dark theme"
    );
  });

  it("an update that has downloaded, and windows of their own, come first — only when there are any", () => {
    const e = moreEntries(
      { update: "1.0.2", windows: [{ id: "x", label: "api" }], windowCount: 2, light: false, key: () => undefined },
      actions
    );
    expect(labels(e).slice(0, 3)).toEqual(["Update ready · Restart to update", "2 in their own windows", "—"]);
    expect(e[0]).toMatchObject({ detail: "v1.0.2" });
    expect(e[1]).toMatchObject({ submenu: [{ id: "x", label: "api" }] });
    (e[0] as { onSelect: () => void }).onSelect();
    expect(actions.restartToUpdate).toHaveBeenCalledTimes(1);
    expect(labels(moreEntries({ update: "", windows: [], windowCount: 1, light: false, key: () => undefined }, actions))[0]).toBe(
      "1 in its own window"
    );
  });

  it("is a ui/Menu under the bar, and the keymap knows it is a popover", () => {
    const top = code("components/TopBar.tsx");
    expect(top).toContain('<Menu {...m.menuProps} id="more-menu" label="More" side="bottom" align="end" entries={entries} />');
    expect(code("lib/keymap.ts")).toContain('"help-menu", "more-menu"]');
  });
});

describe("the lower bar: the loop, then Terminals ▾, then the open view's controls", () => {
  const bar = () => render(createElement(LowerBar));

  it("Incoming · Routes · Needs you │ Terminals, as one tablist; the open view is the selected tab", () => {
    setUi({ view: "grid" });
    const html = bar();
    expect(html).toContain('role="tablist" aria-label="Views"');
    const order = ['id="intake-btn"', 'id="view-routes-btn"', 'id="todo-btn"', 'id="view-terminals-btn"', 'id="panes-btn"'].map((n) =>
      at(html, n)
    );
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // No chevrons between the tabs: they read as a path (N7).
    expect(html).not.toContain("lb-arrow");
    expect(html.match(/class="lb-hair"/g)).toHaveLength(1);
    expect(html).toMatch(/id="view-terminals-btn"[^>]*role="tab" aria-selected="true"[^>]*class="lb-tab is-on"/);
    expect(html).toMatch(/id="view-routes-btn"[^>]*aria-selected="false"/);
    // Nothing counted: the labels stay, no counts.
    expect(html).not.toContain('class="lb-n"');
    for (const w of ["Incoming", "Routes", "Needs you", "Terminals"]) expect(html).toContain(`<span class="lb-label">${w}</span>`);
  });

  it("Routes puts Saved · Running by itself · Canvas in the middle; Needs you puts One at a time · All at once there", () => {
    setUi({ view: "routes" });
    let html = bar();
    expect(html).toMatch(/id="view-routes-btn"[^>]*aria-selected="true"/);
    expect(html).toContain('aria-label="Routes"');
    for (const w of ["Saved", "Running by itself", "Canvas"]) expect(html).toContain(w);
    expect(html).not.toContain("One at a time");
    // The Canvas is a tab of Routes: the Routes tab stays selected there.
    setUi({ view: "sky" });
    expect(bar()).toMatch(/id="view-routes-btn"[^>]*aria-selected="true"/);
    setUi({ view: "decisions" });
    html = bar();
    expect(html).toMatch(/id="todo-btn"[^>]*aria-selected="true"/);
    expect(html).toContain("One at a time");
    expect(html).toContain(">All at once<");
    expect(html).not.toContain(">List<");
    expect(html).not.toContain("Running by itself");
  });

  it("the tabs' words, counts and keys (pure)", () => {
    const open = { incoming: vi.fn(), routes: vi.fn(), "needs-you": vi.fn(), terminals: vi.fn() };
    const keys: Record<string, string> = { intake: "Alt+I", routes: "Alt+R", decisions: "Alt+J", view: "Ctrl+Y" };
    const t = loopTabs(
      { view: "needs-you", incomingOpen: false, onRoute: 4, needs: 5, needsLine: "5 need you", key: (id) => keys[id] },
      open
    );
    expect(t.map((x) => x.label)).toEqual(["Incoming", "Routes", "Needs you", "Terminals"]);
    expect(t.map((x) => x.kbd)).toEqual(["Alt+I", "Alt+R", "Alt+J", "Ctrl+Y"]);
    expect(t.map((x) => x.count)).toEqual([0, 4, 5, 0]);
    expect(t.map((x) => x.selected)).toEqual([false, false, true, false]);
    // Home over the view: none of them is the one showing, none is lit (N7).
    const under = loopTabs(
      { view: "terminals", incomingOpen: false, homeOver: true, onRoute: 0, needs: 0, needsLine: "", key: () => undefined },
      open
    );
    expect(under.map((x) => x.selected)).toEqual([false, false, false, false]);
    // Needs you's icon is amber while its count is above 0, and only then.
    expect(t[2].attn).toBe(true);
    expect(loopTabs({ view: "x", incomingOpen: false, onRoute: 0, needs: 0, needsLine: "", key: () => undefined }, open)[2].attn).toBe(false);
    expect(t[1].tip).toContain("4 sessions are on a route now: a route, or Commit, Push, Open a PR or Merge after the agent.");
    // The badge says what it counts, and why Running by itself's count is
    // bigger (judge 3, daily: "the Routes badge counts fewer than the list
    // under it").
    expect(t[1].tip).toContain("Running by itself also counts agents working with no route, and what starts work by itself");
    expect(t[1].countWords).toBe("4 sessions on a route");
    expect(t[2].tip).toBe("Needs you: everything that waits on you · 5 need you");
    // Incoming open (today's dialog): it is the selected one.
    const inc = loopTabs({ view: "terminals", incomingOpen: true, onRoute: 0, needs: 0, needsLine: "", key: () => undefined }, open);
    expect(inc.map((x) => x.selected)).toEqual([true, false, false, false]);
  });

  it("← → Home End move along the tablist", () => {
    expect(tabKeyTarget("ArrowRight", 3, 4)).toBe(0);
    expect(tabKeyTarget("ArrowLeft", 0, 4)).toBe(3);
    expect(tabKeyTarget("Home", 2, 4)).toBe(0);
    expect(tabKeyTarget("End", 0, 4)).toBe(3);
    expect(tabKeyTarget("a", 0, 4)).toBeNull();
  });

  it("Terminals ▾ is Panes on screen: Auto · up to 4 · 1 · 2 · 3 · 4 · 6 · small panes · 9 · small panes, the one on screen checked", () => {
    const choose = vi.fn();
    const rows = paneEntries("9", choose);
    expect(rows.map((r) => r.label)).toEqual(["Auto", "1", "2", "3", "4", "6", "9"]);
    expect(rows.map((r) => r.detail)).toEqual(["up to 4", undefined, undefined, undefined, undefined, "small panes", "small panes"]);
    expect(rows.map((r) => r.checked)).toEqual([false, false, false, false, false, false, true]);
    rows[0].onSelect!();
    expect(choose).toHaveBeenCalledWith("auto");
    rows[6].onSelect!();
    expect(choose).toHaveBeenCalledWith("9");
  });

  it("is fixed under the upper bar; counts are neutral and the open tab's line is the only accent", () => {
    const s = css("components/LowerBar.css");
    expect(s).toMatch(/\.mf-lower-bar \{[^}]*position: fixed;[^}]*top: var\(--upper-bar-h\);/);
    expect(s).toMatch(/body:has\(#topbar\):has\(\.mf-lower-bar\) \{\s*--topbar-h: calc\(var\(--upper-bar-h\) \+ var\(--lower-bar-h\)\);/);
    expect(s).toMatch(/\.lb-tab \{[^}]*font-size: 13px;[^}]*font-weight: 500;/);
    expect(s).toMatch(/\.lb-tab\.is-on::after \{[^}]*background: var\(--accent\);/);
    expect(s).toMatch(/\.lb-n \{[^}]*color: var\(--muted\);/);
    expect(s).toMatch(/\.lb-tab \.lb-attn \{\s*color: var\(--attn\);/);
    // The accent appears once in the sheet: the open tab's underline.
    expect(s.match(/var\(--accent\)/g)).toHaveLength(1);
    // The bell's count is neutral too (SPEC §4.3: no count in colour).
    expect(css("components/NotificationsBell.css")).toMatch(/\.notif-badge\.unread \{[^}]*background: var\(--text\);/);
    expect(css("components/NotificationsBell.css")).not.toMatch(/\.notif-badge\.unread \{[^}]*accent/);
    // Both colours are the bar's own: the window's --bg is white under a
    // coloured bar in light mode, and the number was white on white.
    expect(css("components/NotificationsBell.css")).toMatch(/\.notif-badge\.unread \{[^}]*[^-]color: var\(--panel\);/);
    expect(css("components/NotificationsBell.css")).not.toMatch(/\.notif-badge[^{]*\{[^}]*(position: absolute|var\(--bg\))/);
  });

  it("is mounted under the upper bar, and the Routes page draws no stand-in", () => {
    const app = code("App.tsx");
    expect(app.indexOf("<TopBar />")).toBeLessThan(app.indexOf("<LowerBar />"));
    const page = code("components/routes/RoutesPage.tsx");
    expect(page).not.toContain("rp-standin");
    expect(page).not.toContain("StandInLowerBar");
  });
});

describe("the keys (SPEC §14.2, §15.2)", () => {
  it("Alt+R opens Routes; Ctrl+Shift+L turns the theme; Ctrl+, opens Settings", () => {
    const r = KEYMAP.find((k) => k.id === "routes")!;
    expect(r).toMatchObject({ key: "r", alt: true });
    expect(r.help?.[1]).toBe("Alt+R");
    expect(KEYMAP.filter((k) => k.key === "r" && k.alt && !k.mod)).toHaveLength(1);
    setUi({ view: "grid" });
    r.run({} as KeyboardEvent);
    expect(useUi.getState().view).toBe("routes");
    // On the Canvas it stays: the Canvas is a tab of Routes.
    setUi({ view: "sky" });
    r.run({} as KeyboardEvent);
    expect(useUi.getState().view).toBe("sky");

    const l = KEYMAP.find((k) => k.id === "theme")!;
    expect(l).toMatchObject({ key: "l", mod: true, shift: true });
    expect(l.help?.[1]).toBe("Ctrl+Shift+L");
    const s = KEYMAP.find((k) => k.id === "settings")!;
    expect(s).toMatchObject({ key: ",", mod: true });
  });
});

describe("Not done yet in the lower bar", () => {
  it("keeps its place and its count when the bar folds (judge 10, newcomer 8)", async () => {
    const { barItem, foldSteps, barItems, foldedAs } = await import("../components/bars/registry");
    const item = barItem("lower.needsyou.notdone");
    expect(item?.label).toBe("Not done yet");
    expect(item?.foldAs).toBeUndefined();
    const lower = barItems("lower");
    const deepest = Math.max(...foldSteps(lower));
    expect(foldedAs(item!, deepest)).toBeNull();
    // Your list and Your answers still fold into the ▾, without it.
    const pages = barItem("lower.needsyou.pages")!;
    expect(foldedAs(pages, deepest)).toBe("menu");
    const entry = pages.menuEntry!({ view: "needs-you", session: null, overlay: false } as never);
    expect(JSON.stringify(entry)).not.toContain("Not done yet");
  });
});
