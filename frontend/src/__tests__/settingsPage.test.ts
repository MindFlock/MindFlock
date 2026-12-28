/** Settings as a page (T-060, SPEC §9.1, §14.1, OD-17).
 *
 * Pinned here:
 *  - a place in Settings is `<section>[/<sub>]`, and every older name lands:
 *    a section id or alias, one of today's screen keys, a feature name;
 *  - every `openSettings("<key>")` in the app, every search entry and every
 *    screen resolves to a section (nothing reachable today is lost);
 *  - `#settings/connections` lands on Health, and the URL then says so;
 *  - the gear (openSettings with no place) closes the page when it is open;
 *  - no view tab is selected in the lower bar while the page is open;
 *  - the page is drawn over the view (which stays mounted) under the two
 *    top bars, and above the first-run card. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { src } from "./sourceText";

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

// The page's queries never answer here; the top bar's noisy parts stand down
// (the lower bar imports the top bar's key words).
vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../components/NotificationsBell", () => ({ NotificationsBell: () => null }));
vi.mock("../components/TopBarMic", () => ({ TopBarMic: () => null }));
vi.mock("../components/EventToasts", () => ({ redrawFavicon: vi.fn() }));

const { liveSections, placeScreen, placeTarget, resolvePlace, SCREENS, SECTIONS } = await import(
  "../components/settings/SettingsDialog"
);
const { landingPlace, SettingsPage } = await import("../components/settings/SettingsPage");
const { finishLine, repoName } = await import("../components/settings/SettingsNav");
const { openSettings } = await import("../lib/openSettings");
const { hashFor, parseHash } = await import("../lib/surfaceHash");
const { loopTabs } = await import("../components/LowerBar");
const { SETTINGS_SEARCH } = await import("../components/palette/settingsSearch");
const { LEGACY_SCREEN_TABS } = await import("../components/intake/IntakeDialog");
const { useUi } = await import("../state/store");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const sections = liveSections(false);
const where = (t: string | null) => {
  const p = resolvePlace(t, sections);
  return p ? placeTarget(p) : null;
};

afterEach(() => {
  useUi.setState({ openDialog: null, dialogTarget: null } as never);
  Object.assign(useUi.getInitialState(), useUi.getState());
});

describe("a place in Settings", () => {
  it("old screen keys land on the section that holds them now (SPEC §14.1)", () => {
    // Connections has its own page (newcomer judge 5, finding 7).
    expect(where("connections")).toBe("connections");
    expect(where("doctor")).toBe("health");
    expect(where("logs")).toBe("health/logs");
    expect(where("coding")).toBe("agents");
    expect(where("providers")).toBe("agents/providers");
    expect(where("localmodel")).toBe("agents/localmodel");
    expect(where("orchestration")).toBe("agent-teams");
    expect(where("workspace")).toBe("projects-git");
    expect(where("ide")).toBe("projects-git/ide");
    expect(where("devices")).toBe("computers");
    expect(where("mobile")).toBe("phone");
    expect(where("peer")).toBe("people");
    expect(where("advanced")).toBe("updates");
    expect(where("security")).toBe("security");
  });

  it("section ids, their aliases and feature names land too", () => {
    expect(where("health")).toBe("health");
    // The first screen of a section is its top: no sub.
    expect(where("health/doctor")).toBe("health");
    expect(where("health/thiscomputer")).toBe("health/thiscomputer");
    // A screen that moved to its own page: the old link lands there.
    expect(where("health/connections")).toBe("connections");
    // A sub the section does not hold is just the section.
    expect(where("health/voice")).toBe("health");
    expect(where("access")).toBe("security");
    expect(where("teams")).toBe("agent-teams");
    expect(where("routes-checks")).toBe("routes");
    expect(where("tailnet-trust")).toBe("computers");
    expect(where("your-phone")).toBe("phone");
    expect(where("microphone")).toBe("voice");
    expect(where("changed")).toBe("changed");
    expect(where("projects/acme/api")).toBe("projects/acme/api");
    expect(where("projects")).toBe("projects-git");
  });

  it("an unknown or empty name is no place (the page falls back)", () => {
    expect(resolvePlace("", sections)).toBeNull();
    expect(resolvePlace(null, sections)).toBeNull();
    expect(resolvePlace("nope", sections)).toBeNull();
  });

  it("Site traffic is only a place in a dev shell", () => {
    expect(where("traffic")).toBeNull();
    const dev = liveSections(true);
    const p = resolvePlace("traffic", dev);
    expect(p && placeTarget(p)).toBe("extensions/traffic");
  });

  it("a plain open lands where you last were, else on the default (Connections)", () => {
    expect(placeTarget(landingPlace(null, sections, null))).toBe("connections");
    expect(placeTarget(landingPlace(null, sections, "doctor"))).toBe("health");
    expect(placeTarget(landingPlace(null, sections, "thiscomputer"))).toBe("health/thiscomputer");
    expect(placeTarget(landingPlace(null, sections, "retired-key"))).toBe("connections");
    // A named place always wins over the last one.
    expect(placeTarget(landingPlace("voice", sections, "doctor"))).toBe("voice");
    // What "where you were" remembers is the screen shown, the key older
    // readers (feature tips, the assistant) know.
    expect(placeScreen(landingPlace("phone", sections, null), sections)).toBe("mobile");
  });
});

describe("nothing reachable today is lost", () => {
  it("every screen (less dev-only Site traffic) sits in exactly one section", () => {
    const held = SECTIONS.flatMap((s) => ("parts" in s ? s.parts.map((p) => p.screen as string) : []));
    expect(new Set(held).size).toBe(held.length);
    for (const s of SCREENS) expect(held, s.key).toContain(s.key);
  });

  it("every openSettings(\"<key>\") in the app resolves to a section", () => {
    const files = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../__tests__/**"], {
      query: "?raw",
      import: "default",
      eager: true,
    });
    const keys = new Set<string>();
    for (const text of Object.values(files)) for (const m of text.matchAll(/openSettings\("([a-z-]+)"\)/g)) keys.add(m[1]);
    // The callers as of this ticket: the bell, the first-run card, Help,
    // the palette, the doctor, Connections' cards and the rest.
    expect([...keys].sort()).toEqual(
      expect.arrayContaining(["accounts", "coding", "connections", "devices", "doctor", "extensions", "mobile", "peer", "workspace"])
    );
    for (const k of keys) expect(where(k), k).not.toBeNull();
  });

  it("every gotoScreen(\"<key>\") on a screen and every search entry lands", () => {
    const files = import.meta.glob<string>("../components/settings/**/*.tsx", { query: "?raw", import: "default", eager: true });
    const keys = new Set<string>(SETTINGS_SEARCH.map((e) => e.key as string));
    for (const text of Object.values(files)) for (const m of text.matchAll(/gotoScreen\("([a-z-]+)"\)/g)) keys.add(m[1]);
    for (const k of keys) expect(where(k) !== null || k in LEGACY_SCREEN_TABS, k).toBe(true);
  });
});

describe("the URL", () => {
  it("says a place with its slashes, and reads it back", () => {
    expect(hashFor("settings", "health/logs")).toBe("#settings/health/logs");
    expect(parseHash("#settings/health/logs")).toEqual({ name: "settings", target: "health/logs" });
    expect(hashFor("settings", "projects/acme/api")).toBe("#settings/projects/acme/api");
    // Other surfaces keep encoding their target whole.
    expect(hashFor("intake", "a/b")).toBe("#incoming/a%2Fb");
  });
});

describe("the gear opens and closes it", () => {
  it("with no place: opens, then closes; with a place: moves there", () => {
    openSettings();
    expect(useUi.getState().openDialog).toBe("settings");
    openSettings("doctor");
    expect(useUi.getState().dialogTarget).toBe("doctor");
    openSettings();
    expect(useUi.getState().openDialog).toBeNull();
  });
});

describe("the lower bar under the page", () => {
  it("selects no view tab while Settings is open", () => {
    const noop = () => {};
    const tabs = loopTabs(
      { view: "settings", incomingOpen: false, onRoute: 0, needs: 0, needsLine: "", key: () => undefined },
      { incoming: noop, routes: noop, "needs-you": noop, terminals: noop }
    );
    expect(tabs.some((t) => t.selected)).toBe(false);
    const bar = src("components/LowerBar.tsx");
    expect(bar).toContain('view: settingsOpen ? "settings" : ctx.view,');
    // A view tab leaves the page.
    expect(bar).toContain('.map((t) => (t.key === "incoming" ? t : { ...t, open: leave(t.open) }));');
  });
});

/** Render the open page on `target` (the settings document loaded). */
function render(target: string | null) {
  useUi.setState({ openDialog: "settings", dialogTarget: target } as never);
  Object.assign(useUi.getInitialState(), useUi.getState());
  const client = new QueryClient();
  client.setQueryData(["settings"], {});
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(SettingsPage, {})));
}

describe("the page", () => {
  it("#settings/connections lands on Connections, its own page: its title, its nav row, its screen", () => {
    const parsed = parseHash("#settings/connections");
    const html = render(parsed!.target);
    expect(html).toMatch(/<h1 class="set-page-title" id="settings-title">Connections<\/h1>/);
    expect(html).toContain("Settings › Connections");
    expect(html).toMatch(/class="set-nav-item active" data-section="connections"/);
    expect(html).toMatch(/class="set-screen active" data-screen="connections"/);
    expect(html).not.toMatch(/class="set-screen active" data-screen="doctor"/);
    // The old address, from before it had its own page, lands there too.
    expect(render(parseHash("#settings/health/connections")!.target)).toMatch(/class="set-nav-item active" data-section="connections"/);
  });

  it("#settings/health holds the tools and this computer, with System logs as a drill-in", () => {
    const html = render(parseHash("#settings/health")!.target);
    expect(html).toMatch(/<h1 class="set-page-title" id="settings-title">Health<\/h1>/);
    expect(html).toMatch(/class="set-nav-item active" data-section="health"/);
    expect(html).toMatch(/class="set-screen active" data-screen="doctor"/);
    expect(html).not.toMatch(/class="set-screen active" data-screen="connections"/);
    // System logs is a drill-in row, not stacked.
    expect(html).toMatch(/class="set-drill" data-drill="logs"/);
    expect(html).not.toMatch(/data-screen="logs"/);
  });

  it("has Back, Search, the section list, the select and Changed from default", () => {
    const html = render("general");
    const nav = html.split('id="settings-nav"', 2)[1].split("</nav>", 1)[0];
    expect(nav).toContain("Back to your flock");
    expect(nav).toContain('id="settings-search"');
    expect(nav).toContain('id="settings-nav-select"');
    expect(nav).toContain('id="settings-changed"');
    for (const s of sections) expect(nav).toContain('data-section="' + s.id + '"');
  });

  it("New work and Routes & checks are screens of their own, each with its door (T-071)", () => {
    // Keyboard is no door since T-070: the editor itself is its screen.
    expect(render("keyboard")).not.toContain('id="door-keyboard"');
    expect(SECTIONS.find((x) => x.id === "keyboard")).toMatchObject({ parts: [{ screen: "keyboard", bare: true }] });
    expect(SECTIONS.find((x) => x.id === "new-work")).toMatchObject({ parts: [{ screen: "newwork", bare: true }] });
    expect(SECTIONS.find((x) => x.id === "routes")).toMatchObject({ parts: [{ screen: "routeschecks", bare: true }] });
    expect(render("new-work")).toMatch(/class="set-screen active" data-screen="newwork"/);
    // Routes & checks draws its door before the registry is read.
    expect(render("routes")).toMatch(/id="door-routes"[\s\S]*data-door="routes"[^>]*>Open Routes</);
    expect(SECTIONS.some((x) => "door" in x)).toBe(false);
  });

  it("is a page under the two top bars, over the view, and over the first-run card", () => {
    const css = src("components/settings/SettingsDialog.css");
    expect(css).toMatch(/#settings-page\.modal\.set-page \{[^}]*inset: var\(--topbar-h, 40px\) 0 0 0;[^}]*z-index: 50;/);
    expect(css).toMatch(/grid-template-columns: 256px minmax\(0, 1fr\);/);
    expect(css).toMatch(/\.set-page-col \{[^}]*max-width: 720px;/);
    expect(css).toMatch(/body:has\(\.fr-layer\) #settings-page\.set-page \{[^}]*z-index: 795;/);
    // The view is not unmounted under it: App renders the page beside it.
    const app = src("App.tsx");
    expect(app).toContain('<SettingsSlot onOpenSysLogsPane={() => toggleSpecial("syslogs")} />');
    expect(app).toContain("<TerminalGrid specialPanes={specialPanes} />");
    // Its code loads on first open, in the one chunk of such pages
    // (lazyPages.ts); App never imports the page itself.
    expect(app).not.toMatch(/from "\.\/components\/settings\/SettingsPage"/);
    const slot = src("components/settings/SettingsSlot.tsx");
    expect(slot).toContain("const pages = usePagesChunk(open || ever);");
    expect(slot).toContain("const { SettingsPage } = pages;");
    expect(slot).toMatch(/if \(!open && !ever\) return null;/);
  });

  it("over the first-run card it holds focus, so the card's Esc (skip setup) cannot fire beneath it", () => {
    // Seen in a browser: the card's focus trap pulled focus back from the
    // page, and Esc skipped setup while Settings stayed open.
    const page = src("components/settings/SettingsPage.tsx");
    expect(page).toContain("{firstRunShowing() ? <HoldFocus panel={panel} /> : null}");
    expect(page).toMatch(/function HoldFocus\([^)]*\) \{\s*useModalFocus\(panel\);/);
    // and no Settings tour opens by itself, over the card or after it (SPEC §10.3)
    expect(page).not.toContain("useAutoTour");
  });
});

describe("nav helpers", () => {
  it("names a repo by its last part", () => {
    expect(repoName("acme/api")).toBe("api");
    expect(repoName("/Users/me/code/web")).toBe("web");
  });

  it("Finish setting up says how many are left and which", () => {
    expect(finishLine(undefined)).toBeNull();
    const steps = [
      { id: "tools", title: "Install Claude Code", required: true, group: "start", done: true, at: null, skipped: false, status: "done" },
      { id: "agent_login", title: "Sign in to your agent", required: true, group: "start", done: true, at: null, skipped: false, status: "done" },
      { id: "repo", title: "Start your first agent", required: true, group: "start", done: true, at: null, skipped: false, status: "done" },
      { id: "github", title: "Connect GitHub", required: false, group: "connect", done: false, at: null, skipped: false, status: "todo" },
      { id: "tracker", title: "Connect your tracker", required: false, group: "connect", done: false, at: null, skipped: false, status: "todo" },
      { id: "phone", title: "Use it from your phone", required: false, group: "later", done: false, at: null, skipped: false, status: "todo" },
    ];
    const status = { steps, summary: { done: 3, total: 3, required_done: true, complete: false, next: "github" } } as never;
    // SPEC §9.1: "Finish setting up · 3 left — GitHub, your tracker, phone".
    expect(finishLine(status)).toEqual({ title: "Finish setting up · 3 left", sub: "GitHub, your tracker, phone" });
    // Connecting GitHub: the same count drops by one, in the same words.
    const gh = { ...steps[3], done: true, status: "done" };
    const after = { steps: steps.map((s) => (s.id === "github" ? gh : s)), summary: { done: 4, total: 5, required_done: true, complete: false, next: "tracker" } } as never;
    expect(finishLine(after)).toEqual({ title: "Finish setting up · 2 left", sub: "Your tracker, phone" });
    const all = { steps: steps.map((s) => ({ ...s, done: true, status: "done" })), summary: { done: 5, total: 5, required_done: true, complete: true, next: "" } } as never;
    expect(finishLine(all)).toBeNull();
  });
});
