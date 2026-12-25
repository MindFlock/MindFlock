/** Settings' nav since it became a page (SPEC §9.1), and the end of basic
 * vs advanced (components/settings/settingsMode.tsx, T-061).
 *
 * Pinned here:
 *  - the nav lists every section under its five group headings, always:
 *    no "Show all settings" switch, whatever an old saved choice says;
 *  - a deep link (a section, one of today's screen keys, an old or
 *    feature-named key) opens the section that holds that screen;
 *  - no mode is left to read: settingsMode exports no reader or writer, and
 *    nothing in the app reads `settings_advanced` any more;
 *  - the rare rows outside a ui/Card sit in a closed More options fold that
 *    opens only when asked (or when search lands on a row inside it). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

const { navTitle } = await import("../components/settings/SettingsDialog");
const { SettingsPage: SettingsDialog } = await import("../components/settings/SettingsPage");
const MODE = await import("../components/settings/settingsMode");
const { AdvancedFold, foldSummary } = MODE;
/** The old "Show all settings" choice's localStorage key. */
const ADVANCED_LS = "mf_settings_advanced";
const { useUi } = await import("../state/store");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

/** The page's sections in nav order (SPEC §9.3; the registry's ids);
 * Experimental is always there, last (SPEC §9.7). */
const SECTION_ORDER = [
  "general",
  "appearance",
  "notifications",
  "voice",
  "keyboard",
  "agents",
  "accounts",
  "agent-teams",
  "new-work",
  "routes",
  "projects-git",
  "cleanup",
  "computers",
  "phone",
  "people",
  "security",
  "health",
  "updates",
  "extensions",
  "experimental",
];
const GROUP_HEADINGS = ["You", "Agents", "Work", "Devices & people", "MindFlock"];

/** Render the open dialog (optionally deep-linked) and read its nav. */
function renderNav(target: string | null = null) {
  useUi.setState({ openDialog: "settings", dialogTarget: target } as never);
  // A server render reads the store's INITIAL state (useSyncExternalStore's
  // server snapshot): copy the live state into it (as flockRail.test does).
  Object.assign(useUi.getInitialState(), useUi.getState());
  const client = new QueryClient();
  // The screens render once the settings document has loaded (before that
  // the dialog says "Loading settings…" instead of showing blank values).
  client.setQueryData(["settings"], {});
  const html = renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement(SettingsDialog, {}))
  );
  const nav = html.split('id="settings-nav"', 2)[1].split("</nav>", 1)[0];
  const items = [...nav.matchAll(/class="set-nav-item[^"]*" data-section="([^"]+)"/g)].map((m) => m[1]);
  const headings = [...nav.matchAll(/class="set-nav-group"[^>]*>([^<]+)</g)].map((m) => m[1].replace(/&amp;/g, "&"));
  const active = nav.match(/class="set-nav-item active" data-section="([^"]+)"/)?.[1];
  return { html, nav, items, headings, active };
}

beforeEach(() => {
  for (const k of Object.keys(store)) delete store[k];
});
afterEach(() => {
  useUi.setState({ openDialog: null, dialogTarget: null } as never);
  Object.assign(useUi.getInitialState(), useUi.getState());
});

describe("the page's nav: every section, always (SPEC §9.1)", () => {
  it("lists every section under the five group headings, with no mode switch", () => {
    const { items, headings, nav, active } = renderNav();
    expect(items).toEqual(SECTION_ORDER);
    expect(headings).toEqual(GROUP_HEADINGS);
    // A plain open lands on the default screen's section: Connections, the
    // status page (r5-settings #4), is Health's first card now.
    expect(active).toBe("health");
    expect(nav).not.toContain("settings-advanced-toggle");
    expect(nav).not.toContain("Show all settings");
    // Back first, then Search, then the list; Changed from default at the foot.
    expect(nav.indexOf('id="settings-back"')).toBeLessThan(nav.indexOf('id="settings-search"'));
    expect(nav.indexOf('id="settings-search"')).toBeLessThan(nav.indexOf("set-nav-item"));
    expect(nav).toContain("Back to your flock");
    expect(nav).toMatch(/id="settings-changed"[\s\S]*Changed from default/);
  });

  it("an old saved advanced choice changes nothing in the nav", () => {
    store[ADVANCED_LS] = "true";
    expect(renderNav().items).toEqual(SECTION_ORDER);
  });

  it("no mode is left to read or write (T-061)", () => {
    expect(Object.keys(MODE).sort()).toEqual(["AdvancedFold", "foldSummary"]);
    for (const f of [
      "components/settings/SettingsPage.tsx",
      "components/settings/SettingsNav.tsx",
      "components/settings/settingsMode.tsx",
      "components/palette/settingsSearch.ts",
      "components/helpAsk/askApi.ts",
      "lib/helpPlaces.ts",
    ]) {
      const text = src(f);
      expect(text, f).not.toMatch(/readAdvancedMode|writeAdvancedMode|useAdvancedSettings|SettingsModeCtx/);
      expect(text, f).not.toContain(ADVANCED_LS);
    }
  });
});

describe("deep links land on the section that holds the screen", () => {
  for (const [target, section, screen] of [
    ["devices", "computers", "devices"],
    ["localmodel", "agents", "localmodel"],
    ["doctor", "health", "doctor"],
    ["connections", "health", "connections"],
    ["providers", "agents", "providers"],
    ["security", "security", "security"],
    ["access", "security", "security"],
    ["workspace", "projects-git", "workspace"],
    // A legacy / feature-named key resolves first (screenKeys.ts).
    ["tailnet-trust", "computers", "devices"],
    ["fleet", "computers", "devices"],
    ["mobile-voice", "voice", "voice"],
    ["microphone", "voice", "voice"],
  ] as const) {
    it(`${target} opens ${section}, showing ${screen}`, () => {
      const { items, active, html } = renderNav(target);
      expect(active).toBe(section);
      expect(items).toEqual(SECTION_ORDER);
      expect(html).toMatch(new RegExp('class="set-screen active" data-screen="' + screen + '"'));
      // …and nothing was written for it.
      expect(store[ADVANCED_LS]).toBeUndefined();
    });
  }

  it("a drill-in shows alone under its section's crumb", () => {
    const { active, html } = renderNav("health/logs");
    expect(active).toBe("health");
    expect(html).toMatch(/class="set-screen active" data-screen="logs"/);
    expect(html).not.toMatch(/data-screen="connections" data-part/);
    expect(html).toContain("Settings ›");
  });
});

describe("the More options fold", () => {
  it("says what it holds after More options, and never the word Advanced alone", () => {
    expect(foldSummary()).toBe("More options");
    expect(foldSummary("Advanced")).toBe("More options");
    expect(foldSummary("Phone alerts (ntfy)")).toBe("More options · Phone alerts (ntfy)");
  });

  it("is closed until asked, whatever an old saved choice says, and opens when told", () => {
    store[ADVANCED_LS] = "true";
    const closed = renderToStaticMarkup(createElement(AdvancedFold, { id: "f", summary: "Extra", children: "inside" }));
    expect(closed).toMatch(/^<details class="set-more-fold" id="f" data-more-fold="">/);
    expect(closed).toContain("More options · Extra");
    expect(closed).toContain("inside");
    const open = renderToStaticMarkup(createElement(AdvancedFold, { id: "f", defaultOpen: true, children: "inside" }));
    expect(open).toMatch(/^<details class="set-more-fold" id="f" data-more-fold="" open="">/);
  });

  it("opens when search lands on a row inside it", () => {
    const mode = src("components/settings/settingsMode.tsx");
    expect(mode).toContain("document.addEventListener(REVEAL_EVENT, onReveal);");
    expect(mode).toContain("if (el && me && me.contains(el)) setOpen(true);");
    const search = src("components/palette/settingsSearch.ts");
    expect(search).toMatch(/closest\("\.ui-card-fold, \[data-more-fold\]"\)/);
  });
});

describe("advanced controls on basic screens are folded", () => {
  const folds: Array<[string, string, RegExp]> = [
    // Phone push (ntfy) — the phone, during basic use.
    // Optional, not expert: these two stay on the basic screen, folded.
    ["screens/Notifications.tsx", "notif-advanced", /<AdvancedFold id="notif-advanced" summary="Phone alerts \(ntfy\)" basic>\s*<Ntfy /],
    ["screens/Notifications.tsx", "notif-more-events", /<AdvancedFold\s+id="notif-more-events"\s+basic/],
    ["screens/CodingCli.tsx", "coding-advanced", /<AdvancedFold id="coding-advanced">\s*<WindowRefresh \/>/],
    // Folded by default even in advanced mode (r5 settings #8).
    ["screens/Connections.tsx", "connections-advanced", /<AdvancedFold id="connections-advanced" summary="More connections" defaultOpen=\{false\}>\s*\{more\.map\(renderGroup\)\}/],
    // "Other agents on this computer" is a plain fold on purpose: visible
    // (closed) in basic mode too — agentJourney.test.ts pins it.
  ];
  for (const [file, id, shape] of folds) {
    it(file + " folds its advanced part", () => {
      const text = src("components/settings/" + file);
      expect(text).toContain('import { AdvancedFold');
      expect(text, id).toMatch(shape);
    });
  }

  it("Connections keeps devices, orchestration and the rest out of the basic list", async () => {
    const { BASIC_KINDS, isBasicKind } = await import("../components/settings/screens/Connections");
    expect([...BASIC_KINDS].sort()).toEqual(["agent", "github", "tracker"]);
    for (const k of ["devices", "mcp", "database", "notifications", "extension", "system", undefined])
      expect(isBasicKind(k), String(k)).toBe(false);
  });

  it("the screens T-061 rebuilt fold on their cards, never in an AdvancedFold or a raw <details>", () => {
    for (const f of ["General", "Appearance", "Advanced", "Workspace", "Security", "Extensions", "Spending", "ThisComputer"]) {
      const text = src("components/settings/screens/" + f + ".tsx");
      expect(text, f).not.toContain("AdvancedFold");
      expect(text, f).not.toMatch(/<details[\s>]/);
      expect(text, f).not.toContain("set-switch-row");
    }
    // A fold never disappears: it renders closed, so search and a reader reach it.
    expect(src("components/settings/settingsMode.tsx")).not.toContain("return null;");
  });

  it("only Notifications' optional folds opt back into basic mode", () => {
    for (const f of ["General", "Workspace", "CodingCli", "Connections"]) {
      const text = src("components/settings/screens/" + f + ".tsx");
      expect(text, f).not.toMatch(/<AdvancedFold[^>]*\sbasic[\s>]/);
    }
  });

  it("the basic screens don't tell a newcomer about other devices", () => {
    for (const f of ["General", "Workspace", "Appearance", "CodingCli", "Voice"]) {
      const text = src("components/settings/screens/" + f + ".tsx");
      expect(text, f).not.toMatch(/Tailscale|your devices|Your phone/i);
    }
  });
});

// Two layers (the usability study, E07/E11): each nav item keeps its plain
// label; the precise term a programmer looks for rides its tooltip, with the
// lede. Connections leads with GitHub and points to Incoming work.
describe("the nav's two layers", () => {
  it("a plain label, the precise term and the lede in its tooltip", () => {
    expect(navTitle({ label: "Connections", term: "GitHub & trackers", lede: "X." })).toBe("Connections (GitHub & trackers) — X.");
    expect(navTitle({ label: "Voice", lede: "Talk to it." })).toBe("Talk to it.");
    expect(navTitle({ label: "Voice" })).toBeUndefined();
    // The page's nav: a section's tooltip is its lede; the label stays plain.
    const { nav } = renderNav();
    const title = (k: string) => nav.match(new RegExp(`data-section="${k}"[^>]*title="([^"]*)"`))?.[1];
    expect(title("projects-git")).toBe("Folders, branches, your editor and commits.");
    expect(nav).toMatch(/data-section="health"[^>]*>[\s\S]*?<span class="set-nav-label">Health<\/span><\/button>/);
  });

  it("Connections points a tracker to Incoming work", () => {
    const c = src("components/settings/screens/Connections.tsx");
    expect(c).toContain('id="connections-incoming-door"');
    expect(c).toContain('onClick={() => deps.openDialogFor("intake", "tickets")}');
    expect(c).toContain("Tickets, PRs and issues come in through Incoming work —");
    expect(c).toContain("Connect a tracker ›");
  });
});
