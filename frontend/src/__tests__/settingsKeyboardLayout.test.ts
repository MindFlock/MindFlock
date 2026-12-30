/** T-070: Settings › Keyboard is the shortcut editor and the "?" sheet only
 * reads; Appearance › Layout holds the Sidebar and Tile head editors and a
 * Bars card (the bars' right-click list, `ui.bars`).
 *
 * The 0.24 saves are written to storage BEFORE the keymap and the store load,
 * as a 0.24 install leaves them: a bare combo per action (the format before
 * actions held several), hidden sidebar bars and their order, the finder off,
 * a pane header the person chose. Each must load with the same effect. */

/// <reference types="vite/client" />
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
// 0.24's saves.
storage.set("mf_keymap", JSON.stringify({ keys: { new: { key: "e", mod: false, shift: false, alt: true } }, chords: {} }));
storage.set("mf_hiddenbars", JSON.stringify(["usage", "prompts"]));
storage.set("mf_barorder", JSON.stringify(["assistant", "sessions", "usage"]));
storage.set("mf_show_filter", "false");
storage.set("mf_paneheader", JSON.stringify({ order: ["copy", "history"], hidden: ["history"] }));

// Nothing reaches a server; the top bar's own heavy parts stay out.
vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../components/NotificationsBell", () => ({ NotificationsBell: () => null }));
vi.mock("../components/TopBarMic", () => ({ TopBarMic: () => null }));
vi.mock("../components/EventToasts", () => ({ redrawFavicon: vi.fn() }));

const keymap = await import("../lib/keymap");
const { barKey } = await import("../components/TopBar");
await import("../components/bars/BottomBar");
const { Keyboard, recordKey, rowWords, keyRowId } = await import("../components/settings/screens/Keyboard");
const { ShortcutsSheet } = await import("../components/palette/ShortcutsSheet");
const { BarsCard, barsCardItems, barRowId } = await import("../components/settings/screens/Layout");
const { OPTIONAL_ITEMS } = await import("../components/settings/screens/AppearanceLayout");
const { SidebarBarsPicker } = await import("../components/customize/SidebarBarsPicker");
const { PaneHeaderPicker } = await import("../components/customize/PaneHeaderPicker");
const { barMenuEntries, itemsToDraw } = await import("../components/bars/BarItem");
const { barItem, barItems, BAR_NAMES } = await import("../components/bars/registry");
const { EMPTY_BARS_PREF, getBarsPref, setBarItemShown } = await import("../state/bars");
const { SETTINGS_SEARCH, searchSettings } = await import("../components/palette/settingsSearch");
const { useUi } = await import("../state/store");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const noop = () => {};
const screenProps = { active: true, gotoScreen: noop, onOpenSysLogsPane: noop };
const html = (el: ReactElement) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, el));

/** One Row's markup, by its id. */
function rowHtml(markup: string, id: string): string {
  const i = markup.indexOf('id="' + id + '"');
  expect(i, id).toBeGreaterThan(-1);
  // A Row opens `<div id=… class="ui-row…" data-ui-row="">`: up to the next one.
  const own = markup.indexOf('data-ui-row=""', i);
  const next = markup.indexOf('data-ui-row=""', own + 1);
  return markup.slice(i, next < 0 ? undefined : next);
}

describe("a 0.24 key binding still loads, with the same effect", () => {
  it("the bare combo is read as a one-combo list and drives the New button's tooltip", () => {
    expect(keymap.getKeyOverride("new")).toEqual([{ key: "e", mod: false, shift: false, alt: true }]);
    // The browser-safe Alt+N retires with its primary, as in 0.24.
    expect(barKey("new", false)).toBe("Alt+E");
    expect(barKey("new", true)).toBe("Alt+E");
  });

  it("Settings › Keyboard shows it changed, with its reset", () => {
    const m = html(createElement(Keyboard, screenProps));
    const row = rowHtml(m, "keyboard-new");
    expect(row).toContain(">Alt+E<");
    expect(row).toContain("changed");
    expect(row).toContain('class="btn btn-ghost btn-sm btn-icon shortcut-reset"');
    expect(rowHtml(m, "prefs.keymap")).toContain("1 changed from the built-in ones");
  });
});

describe("rebinding New in Settings › Keyboard changes the tooltip on the New button", () => {
  const meta = { kind: "key" as const, id: "new", custom: true };
  const press = (key: string, o: Partial<{ ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean }> = {}) => ({
    key,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    altKey: false,
    ...o,
  });

  it("a recorded key replaces the old one, and the top bar reads it", () => {
    expect(recordKey({ meta, mode: "set" }, press("b", { altKey: true }))).toEqual({ done: true });
    expect(barKey("new", false)).toBe("Alt+B");
    expect(code("components/TopBar.tsx")).toContain('<Tooltip label="New session" kbd={barKey("new")}>');
  });

  it("+ adds a key beside it; a key it already has is refused", () => {
    expect(recordKey({ meta, mode: "add" }, press("u", { altKey: true }))).toEqual({ done: true });
    expect(keymap.shortcutLabels("new")).toEqual(["Alt+B", "Alt+U"]);
    expect(recordKey({ meta, mode: "add" }, press("u", { altKey: true })).done).toBe(false);
  });

  it("a bare letter is refused and the recording goes on", () => {
    const r = recordKey({ meta, mode: "set" }, press("q"));
    expect(r.done).toBe(false);
    expect(r.problem).toBeTruthy();
    expect(barKey("new", false)).toBe("Alt+B");
  });

  it("a chord takes one plain key", () => {
    const chord = Object.keys(keymap.CHORDS)[0];
    const r = recordKey({ meta: { kind: "chord", id: chord, custom: false }, mode: "set" }, press("x", { ctrlKey: true }));
    expect(r).toMatchObject({ done: false });
  });

  it("↺ puts the default back: Ctrl+N on the desktop, Alt+N in a tab", () => {
    keymap.resetKeyOverride("new");
    expect(barKey("new", false)).toBe("Ctrl+N");
    expect(barKey("new", true)).toBe("Alt+N");
  });

  it("rows read their words and link ids from the sheet's rows", () => {
    expect(rowWords("New session — in the Overview, a card")).toEqual({ label: "New session", help: "in the Overview, a card" });
    expect(rowWords("Settings")).toEqual({ label: "Settings" });
    expect(keyRowId({ kind: "key", id: "new", custom: false })).toBe("keyboard-new");
    expect(keyRowId({ kind: "chord", id: "g", custom: false })).toBe("keyboard-chord-g");
    expect(keyRowId(null)).toBeUndefined();
  });
});

describe('the "?" sheet only reads', () => {
  it("lists the shortcuts and sends you to Settings to change one", () => {
    // A server render reads the store's initial state: make it this one.
    useUi.setState({ openDialog: "shortcuts" });
    Object.assign(useUi.getInitialState(), useUi.getState());
    const m = html(createElement(ShortcutsSheet));
    useUi.setState({ openDialog: null });
    Object.assign(useUi.getInitialState(), useUi.getState());
    expect(m).toContain("Keyboard shortcuts");
    expect(m).toContain(">Change shortcuts…<");
    // Three columns (SPEC §5.7): Anywhere · A card in Needs you · A session.
    expect(m.indexOf(">Anywhere<")).toBeGreaterThan(0);
    expect(m.indexOf(">A card in Needs you<")).toBeGreaterThan(m.indexOf(">Anywhere<"));
    expect(m.indexOf(">A session<")).toBeGreaterThan(m.indexOf(">A card in Needs you<"));
    expect(m).not.toContain("Change keys");
    expect(m).not.toContain('role="button"');
    expect(m).toContain('class="shortcut-row');
  });
});

describe("Appearance › Layout › Bars", () => {
  const optionalCardIds = new Set(OPTIONAL_ITEMS.filter((x) => x.kind === "bar").map((x) => x.id));

  it("lists the bars' right-click items, less the ones Optional items switches", () => {
    const ids = barsCardItems().map((it) => it.id);
    for (const id of ["upper.mic", "upper.help", "bottom.branch", "bottom.route", "bottom.ports", "bottom.fleet", "bottom.computer", "bottom.usage"])
      expect(ids, id).toContain(id);
    for (const id of optionalCardIds) expect(ids).not.toContain(id);
    const menu = BAR_NAMES.flatMap((bar) =>
      barMenuEntries(bar, barItems(bar), EMPTY_BARS_PREF)
        .map((e) => ("id" in e ? e.id : undefined))
        .filter((id): id is string => !!id && id !== "customize" && !optionalCardIds.has(id)),
    );
    expect(ids).toEqual(menu);
  });

  it("unticking Ports hides the ports item from the bottom bar", () => {
    const ports = barItem("bottom.ports")!;
    const ctx = { view: "terminals" as const, session: "api-auth" };
    expect(itemsToDraw(barItems("bottom"), ctx, getBarsPref())).toContain(ports);
    expect(rowHtml(html(createElement(BarsCard)), barRowId("bottom.ports"))).toContain('aria-checked="true"');
    void setBarItemShown("bottom.ports", false);
    expect(getBarsPref().items["bottom.ports"]).toBe(false);
    expect(itemsToDraw(barItems("bottom"), ctx, getBarsPref())).not.toContain(ports);
    expect(rowHtml(html(createElement(BarsCard)), barRowId("bottom.ports"))).toContain('aria-checked="false"');
  });

  it("a bar's right-click Customize… opens Appearance on this card", () => {
    expect(code("components/bars/BarItem.tsx")).toContain('customize: () => void = () => openLayout("bars"),');
    const entries = barMenuEntries("bottom", barItems("bottom"), EMPTY_BARS_PREF);
    const customize = entries.find((e) => "id" in e && e.id === "customize") as { onSelect(): void };
    customize.onSelect();
    expect(useUi.getState().openDialog).toBe("settings");
    expect(useUi.getState().dialogTarget).toBe("appearance");
    useUi.setState({ openDialog: null, dialogTarget: null });
  });
});

describe("a 0.24 sidebar and tile head layout still loads, with the same effect", () => {
  it("the sidebar card draws the saved bars, order and finder", () => {
    const s = useUi.getState();
    expect(s.barsExplicit).toBe(true);
    expect([...s.hiddenBars].sort()).toEqual(["prompts", "usage"]);
    expect(s.barOrder).toEqual(["assistant", "sessions", "usage"]);
    const m = html(createElement(SidebarBarsPicker));
    const input = (id: string) => m.slice(m.indexOf('id="' + id + '"') - 120, m.indexOf('id="' + id + '"') + 120);
    expect(input("cz-bars-usage")).not.toContain("checked");
    expect(input("cz-bars-assistant")).toContain("checked");
    // Assistant sits above the session list, Usage below it, as saved.
    expect(m.indexOf('data-item="assistant"')).toBeLessThan(m.indexOf("cz-anchor"));
    expect(m.indexOf("cz-anchor")).toBeLessThan(m.indexOf('data-item="usage"'));
    expect(input("cz-session-filter")).not.toContain("checked");
  });

  it("the tile head card draws the saved header", () => {
    expect(useUi.getState().paneHeader).toEqual({ order: ["copy", "history"], hidden: ["history"] });
    const m = html(createElement(PaneHeaderPicker));
    const tag = (id: string) => {
      const i = m.indexOf('id="' + id + '"');
      return m.slice(m.lastIndexOf("<input", i), m.indexOf(">", i));
    };
    expect(tag("cz-buttons-copy")).toContain("checked");
    expect(tag("cz-buttons-history")).not.toContain("checked");
  });
});

describe("every moved setting is findable in Settings search", () => {
  it.each([
    ["shortcuts", "keyboard"],
    ["rebind", "keyboard"],
    ["pane header", "appearance"],
    ["sidebar bars", "appearance"],
    ["needs you first", "appearance"],
    ["ports", "appearance"],
    ["bottom bar", "appearance"],
  ])("“%s” finds %s", (q, key) => {
    expect(searchSettings(q, 50).some((e) => e.key === key)).toBe(true);
  });

  it("each Layout card has its entry, landing on the card", () => {
    for (const anchor of ["#appearance-layout-sidebar", "#appearance-layout-tile", "#appearance-layout-bars"])
      expect(SETTINGS_SEARCH.some((e) => e.anchor === anchor), anchor).toBe(true);
  });
});
