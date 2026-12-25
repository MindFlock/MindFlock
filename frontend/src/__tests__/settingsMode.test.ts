/** Settings' nav since it became a page (SPEC §9.1), and what is left of
 * basic vs advanced (components/settings/settingsMode.tsx) until T-061
 * retires it.
 *
 * Pinned here:
 *  - the nav lists every section under its five group headings, always:
 *    no "Show all settings" switch, whatever the saved choice says;
 *  - a deep link (a section, one of today's screen keys, an old or
 *    feature-named key) opens the section that holds that screen, without
 *    flipping the saved mode;
 *  - the mode is still a synced pref (`settings_advanced`, cached in
 *    localStorage `mf_settings_advanced`), never a per-browser flag: the
 *    folds read it;
 *  - the device / phone / Tailscale-flavoured controls on basic screens sit
 *    in a collapsed Advanced fold. */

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
const { ADVANCED_LS, navHeading, navScreens, readAdvancedMode, writeAdvancedMode } = await import(
  "../components/settings/settingsMode"
);
const { pendingFields, prefFieldFor, PREF_DEFAULTS } = await import("../lib/prefs");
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

  it("the saved advanced choice changes nothing in the nav", () => {
    store[ADVANCED_LS] = "true";
    expect(renderNav().items).toEqual(SECTION_ORDER);
  });

  it("the toggle's write is still the synced pref (folds read it until T-061)", () => {
    expect(ADVANCED_LS).toBe("mf_settings_advanced");
    expect(prefFieldFor(ADVANCED_LS)).toBe("settings_advanced");
    expect(PREF_DEFAULTS.settings_advanced).toBeNull();
    expect(readAdvancedMode()).toBe(false);
    writeAdvancedMode(true);
    expect(store[ADVANCED_LS]).toBe("true");
    expect(readAdvancedMode()).toBe(true);
    expect(pendingFields().has("settings_advanced")).toBe(true);
    writeAdvancedMode(false);
    expect(readAdvancedMode()).toBe(false);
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
      // …and the saved mode did not flip.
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

describe("navScreens / navHeading", () => {
  const S = [
    { key: "a", group: undefined, advanced: false },
    { key: "b", group: "G", advanced: false },
    { key: "c", group: "G", advanced: true },
    { key: "d", group: "H", advanced: true },
  ];
  it("filters by mode and keeps the active screen", () => {
    expect(navScreens(S, false, "a").map((s) => s.key)).toEqual(["a", "b"]);
    expect(navScreens(S, false, "d").map((s) => s.key)).toEqual(["a", "b", "d"]);
    expect(navScreens(S, true, "a").map((s) => s.key)).toEqual(["a", "b", "c", "d"]);
  });
  it("headings: groups in both modes, 'Advanced' over a peek in basic", () => {
    const all = navScreens(S, true, "");
    expect(all.map((_, i) => navHeading(all, i, true))).toEqual(["", "G", "", "H"]);
    const peek = navScreens(S, false, "d");
    expect(peek.map((_, i) => navHeading(peek, i, false))).toEqual(["", "G", "Advanced"]);
  });
});

describe("advanced controls on basic screens are folded", () => {
  const folds: Array<[string, string, RegExp]> = [
    // Phone push (ntfy) — the phone, during basic use.
    // Optional, not expert: these two stay on the basic screen, folded.
    ["screens/Notifications.tsx", "notif-advanced", /<AdvancedFold id="notif-advanced" summary="Phone alerts \(ntfy\)" basic>\s*<Ntfy /],
    ["screens/Notifications.tsx", "notif-more-events", /<AdvancedFold\s+id="notif-more-events"\s+basic/],
    ["screens/CodingCli.tsx", "coding-advanced", /<AdvancedFold id="coding-advanced">\s*<WindowRefresh \/>/],
    ["screens/General.tsx", "general-advanced", /<ScrollSpeedRow \/>[\s\S]*<AdvancedFold id="general-advanced" summary=\{GENERAL_FOLD_SUMMARY\} defaultOpen=\{false\}>[\s\S]*window_budget_usd/],
    ["screens/Workspace.tsx", "workspace-advanced", /<AdvancedFold id="workspace-advanced">[\s\S]*live_branch[\s\S]*fasttrack_depth[\s\S]*precommit_retry_hooks/],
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

  it("the fold is closed in basic mode and open in advanced mode", () => {
    const mode = src("components/settings/settingsMode.tsx");
    // Open in advanced mode unless the fold says `defaultOpen={false}`.
    expect(mode).toContain("const initial = defaultOpen ?? advanced;");
    expect(mode).toContain("const [open, setOpen] = useState(initial);");
    expect(mode).toContain("useEffect(() => setOpen(initial), [initial]);");
    // The 2026-12 sweep: a rare setting folds, it never disappears — basic
    // mode renders the fold (closed), so search and a reader both reach it.
    expect(mode).not.toContain("return null;");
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
