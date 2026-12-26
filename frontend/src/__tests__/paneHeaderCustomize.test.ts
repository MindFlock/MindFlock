/** Customize → Pane header (owner, 2026-10-14): "Just like how we can
 * customize the view on the left, there should be a customize tab for the top
 * banner. By default I want to see Agent, Terminal, Diff and Queue along with
 * the fast-forward button and the copy-all button. The 3 dots should be on the
 * far right for those extra options. The Customize menu should be 2 pages …
 * use text instead of icons on the top bar up until the point where they
 * don't fit."
 *
 *  - lib/paneHeader: the default set, Agent locked, order + visibility, an id
 *    added after a save, calm folding only an untouched header;
 *  - hidden items stay reachable in ⋯ (lib/sessionMenu), a hidden tab you are
 *    on still shows, ⋯ is the last thing in the row;
 *  - the choice is the synced pref `pane_header` (store → localStorage
 *    `mf_paneheader` → /api/prefs), and Reset clears it;
 *  - words → icons by measurement (fitDecision), with hysteresis. */

import { describe, expect, it, vi } from "vitest";
import { CSS, code } from "./sourceText";
import type { Instance } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const {
  FIT_HYSTERESIS_PX,
  FIT_LEVELS,
  FIT_START,
  fitDecision,
  fitForget,
  fitLevelOf,
  fitStep,
  headerItems,
  movePaneItem,
  placePaneItem,
  resolvePaneHeader,
  togglePaneItem,
  asPaneHeaderPref,
} = await import("../lib/paneHeader");
const { useUi } = await import("../state/store");
const { prefFieldFor, PREF_DEFAULTS } = await import("../lib/prefs");
const { sessionMenu } = await import("../lib/sessionMenu");
const { actionCtx } = await import("../lib/sessionActionTable");

const ctx = (o: Partial<Parameters<typeof headerItems>[1]> = {}) => ({
  active: "agent",
  sharedFolder: false,
  git: true,
  thread: false,
  calm: false,
  queueBusy: false,
  ftBusy: false,
  ...o,
});

describe("the default set and the rules", () => {
  it("is the tile head of SPEC §5.4: Agent · Shell · Diff · Queue (Map left it 2026-12-15), and every button in ⋯", () => {
    // T-022: "Header buttons default into ⋯; Customize › Tile head can pin
    // them back". (The Pane still shows Queue only with something in it.)
    expect(headerItems(null, ctx())).toEqual({
      tabs: ["agent", "shell", "diff", "queue"],
      buttons: [],
    });
    const r = resolvePaneHeader(null);
    for (const off of ["map", "thread", "copy", "memory", "next", "history", "cost", "diffstat", "hide"] as const)
      expect(r.shown.has(off), off).toBe(false);
  });

  it("Agent can't be switched off", () => {
    const p = togglePaneItem(null, "agent");
    expect(resolvePaneHeader(p).shown.has("agent")).toBe(true);
    expect(headerItems({ order: [], hidden: ["agent"] }, ctx({ active: "diff" })).tabs).toContain("agent");
  });

  it("switches and reorders within each kind", () => {
    let p = togglePaneItem(null, "map"); // Map is off by default: this shows it
    expect(headerItems(p, ctx()).tabs).toContain("map");
    p = togglePaneItem(p, "copy");
    p = togglePaneItem(p, "history");
    p = togglePaneItem(p, "memory");
    p = togglePaneItem(p, "queue");
    expect(headerItems(p, ctx())).toEqual({
      tabs: ["agent", "shell", "diff", "map"],
      buttons: ["copy", "history", "memory"],
    });
    // (One step can land beside a button in ⋯, so drag places it.)
    p = placePaneItem(p, "memory", "copy");
    expect(headerItems(p, ctx()).buttons).toEqual(["memory", "copy", "history"]);
    // A tab never moves among the buttons, and the ends don't wrap.
    expect(movePaneItem(p, "agent", -1)).toEqual(p);
    p = placePaneItem(p, "map", "agent");
    expect(headerItems(p, ctx()).tabs).toEqual(["map", "agent", "shell", "diff"]);
    expect(placePaneItem(p, "map", "copy")).toEqual(p);
  });

  it("an item a saved choice never mentioned takes its default (a newer build's item)", () => {
    // Saved before "hide" existed: hide keeps its default (off), at its default place.
    const saved = { order: ["agent", "shell", "diff", "queue", "map", "thread", "fasttrack", "copy", "next", "history", "cost", "diffstat"], hidden: [] };
    const r = resolvePaneHeader(saved);
    expect(r.buttons.at(-1)).toBe("hide");
    expect(r.shown.has("hide")).toBe(false);
    expect(r.shown.has("map")).toBe(true); // mentioned, not hidden
    // Unknown ids from a newer build are ignored, not drawn.
    expect(resolvePaneHeader({ order: ["agent", "zap"], hidden: [] }).tabs).not.toContain("zap");
  });

  it("leaves out what the session can't have, whatever the setting", () => {
    let p = togglePaneItem(null, "map");
    p = togglePaneItem(p, "thread");
    expect(headerItems(p, ctx({ sharedFolder: true })).tabs).not.toContain("shell");
    expect(headerItems(p, ctx({ git: false })).tabs).toEqual(["agent", "shell", "queue"]);
    expect(headerItems(p, ctx({ thread: false })).tabs).not.toContain("thread");
    expect(headerItems(p, ctx({ thread: true })).tabs).toContain("thread");
  });

  it("a hidden tab you are ON still shows while you are on it", () => {
    expect(headerItems(null, ctx({ active: "map" })).tabs).toEqual(["agent", "shell", "diff", "queue", "map"]);
    const noQueue = togglePaneItem(null, "queue");
    expect(headerItems(noQueue, ctx({ active: "queue" })).tabs).toContain("queue");
    expect(headerItems(noQueue, ctx({ active: "agent" })).tabs).not.toContain("queue");
    // …but never a tab the session can't have.
    expect(headerItems(null, ctx({ active: "map", git: false })).tabs).not.toContain("map");
  });

  it("calm folds Queue only from an untouched header, and never its state (the ⏩ button is gone, OD-24)", () => {
    // Every button starts in ⋯ (SPEC §5.4), so calm has only Queue to fold.
    expect(headerItems(null, ctx({ calm: true }))).toEqual({ tabs: ["agent", "shell", "diff"], buttons: [] });
    expect(headerItems(null, ctx({ calm: true, queueBusy: true }))).toEqual({
      tabs: ["agent", "shell", "diff", "queue"],
      buttons: [],
    });
    // A button pinned back is a choice: calm leaves a customized header alone.
    const pinned = togglePaneItem(null, "copy");
    expect(headerItems(pinned, ctx({ calm: true })).buttons).toEqual(["copy"]);
    // An updater's saved header that still names the ⏩ button drops it.
    expect(headerItems({ order: ["fasttrack" as never, "copy"], hidden: [] }, ctx()).buttons).toEqual(["copy"]);
    expect(headerItems(null, ctx({ calm: true, active: "queue" })).tabs).toContain("queue");
    // Customized (even to the same set): calm leaves it alone.
    const custom = togglePaneItem(togglePaneItem(null, "map"), "map");
    expect(headerItems(custom, ctx({ calm: true }))).toEqual(headerItems(null, ctx()));
  });

  it("reads a stored value strictly", () => {
    expect(asPaneHeaderPref(null)).toBeNull();
    expect(asPaneHeaderPref({ order: "x" })).toBeNull();
    expect(asPaneHeaderPref([])).toBeNull();
    expect(asPaneHeaderPref({ order: ["a", 1], hidden: [] })).toEqual({ order: ["a"], hidden: [] });
  });
});

describe("hidden items stay reachable from ⋯", () => {
  const caps = { git: true, tailscale: true, ticketing: true, github: true };
  const inst = {
    title: "s",
    status: "ready",
    branch: "me/b",
    folder: "/w/s",
    diff_stat: { files: 1, additions: 2, deletions: 0, uncommitted: { files: 1, additions: 2, deletions: 0 } },
  } as unknown as Instance;
  const keys = (opts = {}) => {
    const m = sessionMenu(inst, actionCtx("s", { inst, caps }), opts);
    return [...m.groups.flatMap((g) => g.items.map((i) => i.key)), ...m.more.map((i) => i.key)];
  };

  it("tabs the header doesn't draw are in More; the ones it draws are not", () => {
    const shown = keys({ visibleTabs: ["agent", "queue"] });
    for (const k of ["terminal", "diff", "map"]) expect(shown, k).toContain(k);
    // Team run is only for a session that leads a team run (this one doesn't).
    expect(shown).not.toContain("thread");
    const all = keys({ visibleTabs: ["agent", "shell", "diff", "queue", "map"] });
    for (const k of ["terminal", "diff", "map"]) expect(all, k).not.toContain(k);
    // Queue is Work's "Queue prompt…" (it opens the Queue tab) — always.
    expect(shown).toContain("queue");
  });

  it("the session menu offers Team run only on a team run's lead", () => {
    const lead = { ...inst, run: { id: "r", name: "n", task: "t", role: "lead", grouping: "together" } } as unknown as Instance;
    const m = sessionMenu(lead, actionCtx("s", { inst: lead, caps }), { visibleTabs: ["agent"] });
    const items = [...m.groups.flatMap((g) => g.items), ...m.more];
    expect(items.find((i) => i.key === "thread")?.label).toBe("Team run");
    const piece = { ...inst, run: { id: "r", name: "n", task: "t", role: "piece", grouping: "together" } } as unknown as Instance;
    const m2 = sessionMenu(piece, actionCtx("s", { inst: piece, caps }), { visibleTabs: ["agent"] });
    expect([...m2.groups.flatMap((g) => g.items), ...m2.more].map((i) => i.key)).not.toContain("thread");
  });

  it("History, Copy, Hide and Fast-track… are in the menu", () => {
    const k = keys({ onHistory: () => {}, onCopyHistory: () => {} });
    for (const x of ["history", "copy-history", "hide", "fast-track"]) expect(k, x).toContain(x);
  });

  it("a hidden next-step button is first under Ship, unless Ship already has it by name", () => {
    const run = vi.fn();
    const m = sessionMenu(inst, actionCtx("s", { inst, caps }), { onNextStep: { label: "Re-commit", run } });
    const ship = m.groups.find((g) => g.id === "ship")!;
    expect(ship.items[0].key).toBe("next-step");
    expect(ship.items[0].label).toBe("Re-commit");
    ship.items[0].run();
    expect(run).toHaveBeenCalledOnce();
    // "Commit…" is already Ship's own item: not twice.
    const m2 = sessionMenu(inst, actionCtx("s", { inst, caps }), { onNextStep: { label: "Commit…", run } });
    expect(m2.groups.find((g) => g.id === "ship")!.items.filter((i) => i.label === "Commit…")).toHaveLength(1);
  });

  it("the pane wires every hidden item to its ⋯ (source)", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain('onHistory: shows("history") ? undefined : openHistory,');
    expect(pane).toContain('onNextStep: shows("next") ? undefined : shownStep ?? undefined,');
    // The cost and the memory number the head leaves out are ⋯'s Cost and
    // Memory rows (lib/paneHeader tileMenuEntries).
    expect(pane).toContain('const readouts = paneMenuReadout(inst, { cost: !shows("cost"), diff: false, mem: !shows("memory") ? mem : null });');
    expect(pane).toContain('cost: readout("Cost") ? { detail: readout("Cost")! } : null,');
    expect(pane).toContain('memory: readout("Memory") ?? null,');
    expect(pane).toContain("tileMenuEntries(menu(), {");
  });

  it("⋯ is the last thing in the header, after the person's buttons", () => {
    const head = code("components/grid/PaneHead.tsx");
    const view = head.slice(head.indexOf("<div\n      ref={headRef}"), head.indexOf("export function PaneChips"));
    const buttons = view.indexOf('{p.buttons ? <div className="actions tile-pinned">{p.buttons}</div> : null}');
    const tail = view.indexOf('<div className="head-tail">');
    const more = view.indexOf("{p.menu}");
    expect(buttons).toBeGreaterThan(0);
    expect(buttons).toBeLessThan(tail);
    expect(tail).toBeLessThan(more);
    // Nothing is drawn after ⋯ inside the tail.
    // (Its wrapper is the New tour's ring target, data-tour="pane-menu".)
    expect(view.slice(view.indexOf("{p.menu}"))).toMatch(/^\{p\.menu\}\s*<\/span>\s*<\/div>\s*<\/div>\s*\);\s*\}\s*$/);
    expect(view).toContain('<span className="pane-menu-hook" data-tour="pane-menu">');
    // The pane hands its ⋯ to the head's menu slot.
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toMatch(/menu=\{\s*<PaneMoreMenu/);
    expect(pane).toContain("buttons={items.buttons.length ? items.buttons.map((id) => buttonEls[id]) : null}");
  });
});

describe("the choice is a synced pref, and Reset clears it", () => {
  it("maps pane_header ↔ mf_paneheader, unset by default", () => {
    expect(prefFieldFor("mf_paneheader")).toBe("pane_header");
    expect(PREF_DEFAULTS.pane_header).toBeNull();
    expect(prefFieldFor("mf_customize_page")).toBeNull(); // the open page is this browser's own
  });

  it("setPaneHeader saves it; null removes it (the server gets null)", () => {
    const p = togglePaneItem(null, "map");
    useUi.getState().setPaneHeader(p);
    expect(JSON.parse(storage.get("mf_paneheader")!)).toEqual(p);
    expect(useUi.getState().paneHeader).toEqual(p);
    useUi.getState().setPaneHeader(null);
    expect(storage.has("mf_paneheader")).toBe(false);
    expect(useUi.getState().paneHeader).toBeNull();
  });

  it("an adopted value from another device lands in the store", () => {
    const sync = code("lib/prefsSync.ts");
    expect(sync).toContain('case "pane_header":');
    expect(sync).toContain("st.paneHeader = asPaneHeaderPref(v);");
  });

  it("Reset to default on the Sidebar page restores the starter bars and order", () => {
    const ui = useUi.getState();
    ui.toggleBarHidden("verify");
    ui.setBarOrder(["prompts", "usage"]);
    ui.setShowFilter(false);
    useUi.getState().resetSidebarBars();
    const s = useUi.getState();
    expect(s.barsExplicit).toBe(false);
    expect(s.barOrder).toEqual([]);
    expect(s.showFilter).toBe(true);
    expect(storage.has("mf_hiddenbars")).toBe(false);
    expect(storage.has("mf_barorder")).toBe(false);
  });

  it("Customize remembers its page", () => {
    useUi.getState().setCustomizePage("pane");
    expect(useUi.getState().customizePage).toBe("pane");
    expect(storage.get("mf_customize_page")).toBe('"pane"');
  });
});

describe("Customize's two pages are Appearance › Layout's cards (T-070)", () => {
  const layout = code("components/settings/screens/Layout.tsx");
  it("Sidebar and Tile head, each with its one line and a Reset", () => {
    expect(layout).toContain('title="Sidebar"');
    expect(layout).toContain('sub="Which bars sit around your session list, and in what order"');
    expect(layout).toContain('title="Tile head"');
    expect(layout).toContain("<SidebarBarsPicker />");
    expect(layout).toContain("<PaneHeaderPicker />");
    // Reset goes through resetLayout, which hands back an Undo for the toast.
    expect(layout).toContain("const undo = resetLayout(page);");
    expect(layout).toContain('action: { label: "Undo", ariaLabel: "Undo the reset", onClick: undo }');
    expect(layout).toContain("Reset to default");
    // The old window's door lands on the card it named.
    const dlg = code("components/customize/CustomizeDialog.tsx");
    expect(dlg).toContain('if (open) openLayout(page === "pane" ? "pane" : "sidebar");');
  });

  it("the Pane header page previews the header with the real classes, words and icons", () => {
    const picker = code("components/customize/PaneHeaderPicker.tsx");
    expect(picker).toContain('"pane-head pane-head-fit cz-preview-head" + (icons ? " head-icons" : "")');
    expect(picker).toContain("<PreviewHead tabs={shownTabs} buttons={shownButtons} icons={false} />");
    expect(picker).toContain("<PreviewHead tabs={shownTabs} buttons={shownButtons} icons={true} />");
    expect(picker).toContain("<InfoTip");
    expect(CSS["components/customize/CustomizeDialog.css"]).toMatch(/\.cz-preview \{\s*position: sticky;/);
  });

  it("both pages draw the same row (switch · name · line · ↑ ↓ · drag)", () => {
    for (const f of ["components/customize/SidebarBarsPicker.tsx", "components/customize/PaneHeaderPicker.tsx"])
      expect(code(f), f).toContain("<CustomizeRow");
    const row = code("components/customize/CustomizeRow.tsx");
    expect(row).toContain('role="switch"');
    expect(row).toMatch(/pressed\.current = "up";\s*onMove\(-1\);/);
    expect(row).toMatch(/pressed\.current = "down";\s*onMove\(1\);/);
    expect(row).toContain("draggable");
  });
});

describe("words until they don't fit, then icons", () => {
  const words = { icons: false, textNeed: null };

  it("words stay while they fit and go the moment they don't", () => {
    expect(fitDecision(words, 600, 520)).toEqual({ icons: false, textNeed: 520 });
    expect(fitDecision(words, 600, 600)).toEqual({ icons: false, textNeed: 600 });
    expect(fitDecision(words, 600, 601)).toEqual({ icons: true, textNeed: 601 });
  });

  it("words come back only past the hysteresis — no flicker at the edge", () => {
    let s = fitDecision(words, 500, 520); // icons, words needed 520
    expect(s.icons).toBe(true);
    for (const w of [500, 520, 521, 520 + FIT_HYSTERESIS_PX - 1]) {
      s = fitDecision(s, w, 300); // need while drawn as icons doesn't matter
      expect(s.icons, String(w)).toBe(true);
    }
    s = fitDecision(s, 520 + FIT_HYSTERESIS_PX, 300);
    expect(s).toEqual({ icons: false, textNeed: 520 });
  });

  it("an unknown need (the header's contents changed) tries the words once", () => {
    expect(fitDecision({ icons: true, textNeed: null }, 400, 300)).toEqual({ icons: false, textNeed: null });
    // …and the next measure (with words) decides, remembering what it saw.
    expect(fitDecision({ icons: false, textNeed: null }, 400, 480)).toEqual({ icons: true, textNeed: 480 });
  });

  it("a header with no width (hidden) changes nothing", () => {
    const s = { icons: true, textNeed: 500 };
    expect(fitDecision(s, 0, 100)).toBe(s);
  });

  it("the pane measures before paint, on resize, and when its contents change", () => {
    // The tile head (grid/PaneHead) measures itself; the pane hands it the key.
    const head = code("components/grid/PaneHead.tsx");
    // Before paint, but only when what the header holds changed (its fit
    // key, icons state or text) — not on every render of every pane.
    expect(head).toContain("const sig = headMeasureSig(el);");
    expect(head).toContain("if (sig === measuredSig.current) return;");
    expect(head).not.toContain("useLayoutEffect(measureFit);");
    expect(head).toContain("const ro = new ResizeObserver(() => measureFit());");
    expect(head).toContain("data-fit-key={p.fitKey}");
    expect(head).toContain('className={"pane-head tile-head pane-head-fit" + FIT_CLASS[level]}');
    expect(head).toContain('export const FIT_CLASS = [" head-words", " head-lean", " head-tight", " head-icons"] as const;');
    expect(code("components/grid/Pane.tsx")).toContain("fitKey={fitKeyNow}");
  });
});

// Workspace sweep (2026-12-14): four steps instead of two, so a roomy tile
// names every tab and ⏩ off says "Goes as far as…", and a tight one looks
// exactly as before (the tab you're on named, ⏩ a glyph), then icons.
describe("the header's four steps: every word, ⏩ words, the old look, icons", () => {
  it("starts at every word and steps down one overflow at a time", () => {
    expect(FIT_LEVELS).toBe(4);
    let s = FIT_START;
    expect(fitLevelOf(s)).toBe(0);
    s = fitStep(s, 400, 640); // every word needs 640: too much
    expect(fitLevelOf(s)).toBe(1);
    s = fitStep(s, 400, 520); // ⏩ words still too much
    expect(fitLevelOf(s)).toBe(2);
    s = fitStep(s, 400, 390); // the old look fits: it stays
    expect(fitLevelOf(s)).toBe(2);
    expect(fitStep(s, 400, 390)).toEqual(s);
  });

  it("a header too narrow for the old look goes to icons, and comes back past the hysteresis only", () => {
    let s = fitStep(fitStep(fitStep(FIT_START, 300, 640), 300, 520), 300, 390);
    expect(fitLevelOf(s)).toBe(3);
    s = fitStep(s, 390 + FIT_HYSTERESIS_PX - 1, 250);
    expect(fitLevelOf(s)).toBe(3);
    s = fitStep(s, 390 + FIT_HYSTERESIS_PX, 250);
    expect(fitLevelOf(s)).toBe(2);
  });

  it("widening climbs back one step per measure, to the roomiest that fits", () => {
    let s = fitStep(fitStep(fitStep(FIT_START, 300, 640), 300, 520), 300, 390);
    s = fitStep(s, 700, 250);
    expect(fitLevelOf(s)).toBe(2);
    s = fitStep(s, 700, 390);
    expect(fitLevelOf(s)).toBe(1);
    s = fitStep(s, 700, 520);
    expect(fitLevelOf(s)).toBe(0);
  });

  it("new contents forget every need, so the next measure tries the step above", () => {
    const tight = fitStep(fitStep(FIT_START, 400, 640), 400, 520);
    expect(fitLevelOf(tight)).toBe(2);
    const fresh = fitForget(tight);
    expect(fresh.every((x) => x.textNeed === null)).toBe(true);
    expect(fitLevelOf(fitStep(fresh, 400, 390))).toBe(1);
  });

  it("a header with no width changes nothing", () => {
    expect(fitStep(FIT_START, 0, 900)).toBe(FIT_START);
  });

  it("the classes name the steps (the ⏩ button and its words are gone, T-042)", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).not.toContain('className="ft-word"');
    expect(pane).not.toContain("Goes as far as");
    const css = code("components/grid/Pane.css");
    expect(css).toMatch(/\.pane-head\.head-words \.tabs button:not\(\.active\) \.tab-label,\s*\.pane-head\.head-lean \.tabs button:not\(\.active\) \.tab-label \{\s*position: static;/);
    expect(css).toMatch(/\.pane-head\.head-tight \.nextstep-fast \.ft-word,\s*\.pane-head\.head-icons \.nextstep-fast \.ft-word \{\s*display: none;/);
  });
  it("the Workers word and the memory number give way before any tab word (.head-lean)", () => {
    // The Workers control is ⋯ → Workers ▸ now (SPEC §5.4): not in the head.
    const pane = code("components/grid/Pane.tsx");
    expect(pane).not.toContain("nextstep-flock");
    expect(pane).toContain("workers: flockShown ? workersModes(inst, menuCtx) : [],");
    // A pinned button's words give way at .head-lean, before any tab word.
    const tileCss = code("components/grid/PaneHead.css");
    expect(tileCss).toMatch(/\.pane-head\.tile-head\.head-lean \.tile-pinned \.ft-word,[^{]*\{\s*display: none;/);
    expect(tileCss).not.toMatch(/\.pane-head\.tile-head\.head-lean \.tile-tab[^{]*\{\s*display: none/);
    const css = code("components/grid/Pane.css");
    expect(css).toMatch(/\.pane-head\.head-lean \.nextstep-flock \.wk-word,[^{]*\{\s*display: none;/);
    // A warning-coloured memory number stays: that is when it must be seen.
    expect(css).toMatch(/\.pane-head\.head-lean \.ctxline\.mem-chip:not\(\.mem-warn\):not\(\.mem-crit\),[^{]*\{\s*display: none !important;/);
    // .head-lean still names every tab.
    expect(css).not.toMatch(/\.pane-head\.head-lean \.tabs [^{]*\{\s*position: absolute/);
  });
  it("the Diff tab's toolbar wraps in a narrow tile instead of running off the edge", () => {
    const css = code("components/grid/DiffTab.css");
    expect(css).toMatch(/\.diff-toolbar \{[^}]*flex-wrap: wrap;/);
  });
  it("the middle step keeps Diff named beside the tab you are on", () => {
    const css = code("components/grid/Pane.css");
    expect(css).toMatch(/\.pane-head\.head-tight \.tabs button\[data-tab="diff"\] \.tab-label \{\s*position: static;/);
  });
});
