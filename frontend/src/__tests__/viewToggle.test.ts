/** The views' toggle lives on the sidebar's View row, next to 9 (the
 * owner: "I wish the grid/sky icon was at the bottom next to 9 instead of
 * just Sky down there"): since the usability round (2026-12) a segmented
 * control of three icons — Terminals, Overview, Decisions — with Terminals'
 * pane counts beside it only while Terminals shows. The row is always
 * there; the calm first hour hides only its numbers. The top bar wears the toggle only while that row is out of
 * sight — the sidebar hidden, or a phone-narrow window — so there is exactly
 * one visible toggle. */

/// <reference types="vite/client" />
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";
import type { Flight } from "../lib/flights";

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
const { ViewRow } = await import("../components/sidebar/Sidebar");
const { TopBar } = await import("../components/TopBar");

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in (after the imports: some modules probe
// for a real one when they load). TopBar reads `window` (the dev shell's
// badge): a bare one is a browser tab.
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

/** A flight perched on a `you` stop (`halted` = it failed and waits for a
 * retry or a skip). */
const perched = (id: string, state: "waiting_you" | "halted" = "waiting_you") =>
  ({
    id,
    session: "s-" + id,
    state,
    cursor: 0,
    steps: [{ kind: "you", label: "Approve" }],
  }) as unknown as Flight;

function render(el: ReactElement, flights: Flight[] = []) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["flights"], flights);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const buttons = (html: string) => [...html.matchAll(/<button[^>]*>/g)].map((m) => m[0]);
const viewButtons = (html: string, cls: string) =>
  buttons(html).filter((b) => b.includes(`class="${cls}`) && /data-view="(grid|sky)"/.test(b));

afterEach(() => {
  setUi({ view: "grid", viewMode: "auto", sidebarHidden: false, narrow: false });
});

describe("the sidebar's View row: one calm line — Terminals' pane counts only in Terminals, the views as one segmented control", () => {
  it("in Terminals: Auto 1 2 4 9, then the three views as icons, the active one filled", () => {
    setUi({ view: "grid", viewMode: "4" });
    const html = render(createElement(ViewRow, { calm: false }));
    // The counts take the row's start; no "View" word beside them.
    expect(html).toMatch(/^<div class="vm-caption" id="vm-caption" aria-hidden="true">Panes on screen<\/div><div id="view-modes"><span class="vm-nums" role="group" aria-label="Terminals layout"/);
    expect(html).not.toContain('class="vm-label"');
    for (const v of ["auto", "1", "2", "4", "9"]) expect(html).toContain(`data-view="${v}"`);
    expect(html).toMatch(/class="vm active" aria-pressed="true" data-view="4">4</);
    // The counts, then the segmented control: ⊞ sits right after 9.
    expect(html.indexOf('data-view="9"')).toBeLessThan(html.indexOf('class="vt-seg"'));
    expect(html).toContain('<span class="vt-seg" role="group" aria-label="View">');
    const [grid, sky] = viewButtons(html, "vt");
    expect(grid).toContain('data-view="grid"');
    expect(grid).toContain('class="vt active"');
    expect(grid).toContain('aria-pressed="true"');
    expect(sky).toContain('data-view="sky"');
    expect(sky).toContain('data-tour="view-sky"');
    expect(sky).toContain('class="vt"');
    expect(sky).toContain('aria-pressed="false"');
    expect(html).toContain('data-view="decisions"');
    // Icons only — four panes, the bird, the card stack — named by aria-label.
    expect(html).toMatch(/<svg class="mf-icon vt-icon" data-icon="v-terminals"/);
    expect(html).toMatch(/<svg class="mf-icon[^"]* vt-icon" data-icon="st-asks"/);
    expect(html).toMatch(/<svg class="fl-bird vt-icon"/);
    expect(html).not.toContain("vt-word");
    expect(grid).toContain('aria-label="Terminals"');
    expect(sky).toContain('aria-label="Overview"');
    expect(html).toContain('aria-label="Decisions"');
    // The tooltips: the view's name (and its old one, once), its blurb, its shortcut.
    expect(grid).toMatch(/title="Terminals \(was Grid\) — Every agent&#x27;s terminal and tabs[^"]*\(Ctrl\+Y\)"/);
    expect(sky).toMatch(/title="Overview \(was Sky\) — Every task as a line on one map[^"]*\(Ctrl\+Y\)"/);
    expect(html).toMatch(/title="Decisions — [^"]*"/);
  });

  it("a number sets Terminals' layout only; the counts' tooltip says what each does", () => {
    const side = code("components/sidebar/Sidebar.tsx");
    expect(side).toContain("onClick={() => ui.setViewMode(v)}");
    expect(side).toContain('const showNums = ui.view === "grid" && (!calm || ui.viewMode !== "auto");');
    expect(side).toContain("onClick={() => setView(v)}");
    setUi({ view: "grid", viewMode: "auto" });
    expect(render(createElement(ViewRow, { calm: false }))).toContain('title="Terminals layout — Auto grows with sessions;');
  });

  it("in the Overview and Decisions: no counts — the row says View, then the control", () => {
    for (const view of ["sky", "decisions"]) {
      setUi({ view, viewMode: "4" });
      const html = render(createElement(ViewRow, { calm: false }));
      expect(html).toMatch(/^<div id="view-modes"><span class="vm-label">View<\/span><span class="vt-seg"/);
      expect(html).not.toContain("vm-nums");
      expect(html).not.toMatch(/class="vm( active)?"/);
      const [grid, sky] = viewButtons(html, "vt");
      expect(grid).not.toContain("active");
      if (view === "sky") expect(sky).toContain('class="vt active"');
    }
  });

  it("the Overview segment wears the need-you count — nothing at zero, the attention tone even when one halted", () => {
    expect(render(createElement(ViewRow, { calm: false }))).not.toContain("vt-count");
    const two = render(createElement(ViewRow, { calm: false }), [perched("a"), perched("b")]);
    expect(two).toMatch(/<svg class="fl-bird vt-icon"[\s\S]*?<\/svg><span class="vt-count mf-count-need-you">2<\/span><\/button>/);
    expect(two).toMatch(/aria-label="Overview, 2 need you"/);
    expect(two).toMatch(/title="Overview \(was Sky\) — [^"]*\n2 need you"/);
    const halted = render(createElement(ViewRow, { calm: false }), [perched("a", "halted")]);
    // One idea, one tone (common.md): a halted route is still counted in
    // the attention tone; its tooltip says one is halted.
    expect(halted).toContain('<span class="vt-count mf-count-need-you">1</span>');
    expect(halted).not.toContain("is-failing");
    expect(halted).toMatch(/title="Overview \(was Sky\) — [^"]*\n1 need you — a route is halted"/);
  });

  it("the calm first hour hides the numbers, never the views", () => {
    const calm = render(createElement(ViewRow, { calm: true }));
    expect(calm).toContain('id="view-modes"');
    expect(calm).toContain('<span class="vm-label">View</span>');
    expect(calm).not.toContain("vm-nums");
    expect(calm).not.toContain('data-view="auto"');
    expect(viewButtons(calm, "vt")).toHaveLength(2);
    expect(calm).toContain('data-view="decisions"');
    expect(calm).toContain('data-tour="view-sky"');
    // A count already picked stays visible (it is in effect).
    setUi({ view: "grid", viewMode: "2" });
    expect(render(createElement(ViewRow, { calm: true }))).toContain('class="vm active" aria-pressed="true" data-view="2"');
  });

  it("styles: one bordered group, a hairline between segments, the accent fill when active; no narrow-row word rule", () => {
    const s = css("components/sidebar/Sidebar.css");
    expect(s).toMatch(/#view-modes \.vt-seg \{[^}]*border: 1px solid var\(--border\);[^}]*border-radius: var\(--radius\);/);
    expect(s).toMatch(/#view-modes \.vt \{[^}]*font-size: 11px;[^}]*min-height: var\(--ctl-h-sm\);/);
    expect(s).toMatch(/#view-modes \.vt \+ \.vt \{\s*border-left: 1px solid var\(--border\);/);
    expect(s).toMatch(/#view-modes \.vt\.active \{[^}]*background: var\(--accent\);/);
    expect(s).not.toContain("vt-word");
    expect(s).not.toContain("@container view-row");
  });
});

describe("the top bar wears the toggle only on a phone-narrow window", () => {
  const bar = () => render(createElement(TopBar));

  it("sidebar shown: no toggle on the bar — the sidebar's is the one", () => {
    setUi({ sidebarHidden: false, narrow: false });
    const html = bar();
    expect(html).not.toContain("tb-views");
    expect(html).not.toContain('data-tour="view-sky"');
    expect(html).toContain('id="new-btn"');
    expect(html).toContain('id="intake-btn"');
  });

  it("sidebar hidden on a wide window: still no toggle on the bar (Ctrl+Y / the palette switch)", () => {
    setUi({ sidebarHidden: true, narrow: false });
    const html = bar();
    expect(html).not.toContain("tb-views");
    expect(html).not.toContain('data-fold="view"');
    expect(html).not.toContain('id="view-sky-btn"');
    expect(html).toContain('id="new-btn"');
    expect(html).toContain('id="intake-btn"');
  });

  it("phone-narrow: the pair beside New (where the ⋯ fold can take it), Overview the tour's target", () => {
    // The narrow store hides the sidebar by itself; an overlay drawer opened
    // over it doesn't take the bar's toggle away.
    for (const sidebarHidden of [false, true]) {
      setUi({ sidebarHidden, narrow: true });
      const html = bar();
      expect(html).toContain('data-fold="view"');
      expect(html).toContain('id="view-grid-btn"');
      expect(html).toContain('id="view-sky-btn"');
      expect(html).toContain('data-tour="view-sky"');
      expect(html.indexOf('id="new-btn"')).toBeLessThan(html.indexOf('data-fold="view"'));
      expect(html.indexOf('data-fold="view"')).toBeLessThan(html.indexOf('id="intake-btn"'));
      // Incoming work never folds: on a phone-narrow bar its label is one
      // word, the full name in its aria-label, so To-do still fits.
      expect(html).toMatch(/id="intake-btn"[^>]*aria-label="Incoming work"[^>]*>Incoming<\/button>/);
    }
    setUi({ sidebarHidden: false, narrow: false });
    expect(bar()).toMatch(/id="intake-btn"[^>]*>Incoming work<\/button>/);
    expect(bar()).not.toMatch(/id="intake-btn"[^>]*aria-label=/);
    const top = code("components/TopBar.tsx");
    expect(top).toContain("const barViews = ui.narrow;");
    expect(top).toMatch(/barViews && \{\s*key: "view",/);
  });

  it("the view glyphs are the icon set's, not copies of their own (ViewGlyphs is retired, T-026)", () => {
    for (const f of ["components/TopBar.tsx", "components/sidebar/Sidebar.tsx"]) {
      const src = code(f);
      expect(src).toContain('<Icon name="v-terminals" size={12}');
      expect(src).toContain('<Icon name="st-asks" size={12}');
      expect(src).not.toContain("ViewGlyphs");
      expect(src).not.toContain("function GridGlyph");
    }
  });
});
