/**
 * The bar item skeleton (T-009; SPEC §5.1, §5.5; OD-45 as changed in round 3):
 * one item API for the upper, lower and bottom bars, each item in exactly one
 * bar; items with nothing to say not drawn; the fold order; popovers open
 * away from the window's edge; the right-click "Show in the bar" menu; the
 * synced `ui.bars` pref; and polling that stops while the window is hidden.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: apiMock,
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import {
  BAR_ZONES,
  FOLD,
  _resetBarItems,
  allBarItems,
  barItem,
  barItems,
  foldLevel,
  foldSteps,
  foldedAs,
  itemInContext,
  popoverAlign,
  popoverSide,
  registerBarItem,
  sessionInSight,
  validateBarItems,
  type BarContext,
  type BarItemProps,
  type BarItemSpec,
} from "../components/bars/registry";
import { Bar, BarButton, barMenuEntries, itemsToDraw } from "../components/bars/BarItem";
import {
  EMPTY_BARS_PREF,
  adoptBarsPref,
  barQueryOptions,
  barsPrefFromSettings,
  getBarsPref,
  isItemShown,
  normalizeBarsPref,
  pageHidden,
  pollWhileVisible,
  setBarItemShown,
  withItemShown,
  type VisibilitySource,
} from "../state/bars";
import { CSS, SOURCES, code, codeFilesWith, cssRule, css } from "./sourceText";

const nothing = () => null;
const words = (text: string) => () => createElement(BarButton, { label: text }, text);

function item(over: Partial<BarItemSpec> & Pick<BarItemSpec, "id">): BarItemSpec {
  return { bar: "bottom", zone: "right", order: 0, label: over.id, render: nothing, ...over } as BarItemSpec;
}

const TERMINALS: BarContext = { view: "terminals", session: "api-auth" };

beforeEach(() => _resetBarItems());

describe("each item lives in exactly one bar", () => {
  it("refuses an id another bar already holds", () => {
    registerBarItem(item({ id: "x.usage", bar: "bottom", zone: "right" }));
    expect(() => registerBarItem(item({ id: "x.usage", bar: "upper", zone: "right" }))).toThrow(
      /in the bottom bar and in the upper bar: an item lives in exactly one bar/,
    );
    expect(allBarItems().map((it) => it.bar)).toEqual(["bottom"]);
  });

  it("says so for a set of items, as a test can check", () => {
    const problems = validateBarItems([
      item({ id: "a", bar: "lower", zone: "right" }),
      item({ id: "a", bar: "bottom", zone: "left" }),
    ]);
    expect(problems).toEqual([`"a" is in the lower bar and in the bottom bar: an item lives in exactly one bar`]);
  });

  it("hands React the same snapshot until the registry changes (no render loop)", () => {
    // useSyncExternalStore loops forever on a snapshot that is new on every
    // read: the upper bar did exactly that once (a fresh concat per read).
    registerBarItem(item({ id: "upper.mic", bar: "upper", zone: "right" }));
    expect(barItem("upper.mic")).toBe(barItem("upper.mic"));
    expect(barItems("upper")).toBe(barItems("upper"));
    expect(barItem("nope")).toBeNull();
    expect(code("components/bars/BarItem.tsx")).not.toMatch(/useCallback\(\(\) => barItems\([^)]*\)\.concat/);
  });

  it("replaces an item re-registered in the same bar (a module reloaded)", () => {
    registerBarItem(item({ id: "a", order: 1 }));
    registerBarItem(item({ id: "a", order: 2 }));
    expect(barItems("bottom").map((it) => it.order)).toEqual([2]);
  });

  it("every item the app registers names one bar, once", () => {
    // A source scan: every registerBarItem({ id, bar }) in the app.
    const seen = new Map<string, string>();
    for (const [path, text] of Object.entries(SOURCES)) {
      for (const m of text.matchAll(/registerBarItem\(\{\s*id:\s*"([^"]+)",\s*bar:\s*"(upper|lower|bottom)"/g)) {
        const [, id, bar] = m;
        expect(seen.get(id), `${id} (${path})`).toBeUndefined();
        seen.set(id, bar);
      }
    }
    expect(seen.get("upper.mic")).toBe("upper");
  });

  it("checks zones, views and the ▾", () => {
    expect(validateBarItems([item({ id: "z", bar: "bottom", zone: "middle" as never })])).toEqual([
      `"z": the bottom bar has no "middle" zone`,
    ]);
    expect(validateBarItems([item({ id: "v", bar: "lower", zone: "right", view: "routes" } as never)])).toEqual([
      `"v": only the lower bar's middle belongs to a view`,
    ]);
    expect(
      validateBarItems([item({ id: "m", bar: "lower", zone: "middle", foldAs: { step: FOLD.lowerMiddle, to: "menu" } })]),
    ).toEqual([`"m": folds into the ▾ but has no menuEntry`]);
    expect(validateBarItems([item({ id: "d", defaultShown: false })])).toEqual([
      `"d": defaultShown only means something on an optional item`,
    ]);
  });

  it("has the zones of SPEC §5.1 and §5.5", () => {
    expect(BAR_ZONES).toEqual({
      upper: ["left", "center", "right"],
      lower: ["left", "middle", "right"],
      bottom: ["left", "right"],
    });
  });

  it("sorts a bar by zone, then order, and keeps the same array until it changes", () => {
    registerBarItem(item({ id: "r2", zone: "right", order: 2 }));
    registerBarItem(item({ id: "l9", zone: "left", order: 9 }));
    registerBarItem(item({ id: "r1", zone: "right", order: 1 }));
    const first = barItems("bottom");
    expect(first.map((it) => it.id)).toEqual(["l9", "r1", "r2"]);
    expect(barItems("bottom")).toBe(first);
    const off = registerBarItem(item({ id: "l1", zone: "left", order: 1 }));
    expect(barItems("bottom").map((it) => it.id)).toEqual(["l1", "l9", "r1", "r2"]);
    off();
    expect(barItems("bottom").map((it) => it.id)).toEqual(["l9", "r1", "r2"]);
  });
});

describe("what a bar draws", () => {
  it("the focused session's items only where a session is in sight", () => {
    expect(sessionInSight(TERMINALS)).toBe(true);
    expect(sessionInSight({ view: "session", session: "a" })).toBe(true);
    expect(sessionInSight({ view: "routes", session: "a" })).toBe(false);
    expect(sessionInSight({ view: "terminals", session: null })).toBe(false);
  });

  it("the lower bar's middle by view", () => {
    const tabs = item({ id: "routes.tabs", bar: "lower", zone: "middle", view: ["routes"] } as never);
    expect(itemInContext(tabs, { view: "routes", session: null })).toBe(true);
    expect(itemInContext(tabs, TERMINALS)).toBe(false);
  });

  it("leaves out what the person turned off, and what is out of context", () => {
    const list = [
      item({ id: "branch", zone: "left", visibleWhen: sessionInSight }),
      item({ id: "usage", optional: true }),
      item({ id: "devices", optional: true }),
    ];
    const pref = withItemShown(EMPTY_BARS_PREF, "devices", false);
    expect(itemsToDraw(list, TERMINALS, pref).map((it) => it.id)).toEqual(["branch", "usage"]);
    expect(itemsToDraw(list, { view: "routes", session: "x" }, pref).map((it) => it.id)).toEqual(["usage"]);
  });

  it("draws nothing at all for an item with nothing to say", () => {
    registerBarItem(item({ id: "quiet", zone: "left", render: nothing }));
    registerBarItem(item({ id: "usage", zone: "right", order: 1, render: words("42%") }));
    const html = renderToStaticMarkup(createElement(Bar, { name: "bottom", ctx: TERMINALS }));
    expect(html).toContain('data-bar="bottom"');
    expect(html).toContain('aria-label="The bottom bar"');
    expect(html).toMatch(/<div class="mf-bar-zone" data-zone="left"><\/div>/);
    expect(html).toContain('data-bar-item="usage"');
    expect(html).toContain("42%");
    expect(html).not.toContain("quiet");
  });

  it("an item's render gets the context, its fold and its bar", () => {
    const seen: BarItemProps[] = [];
    registerBarItem(item({ id: "spy", render: (p: BarItemProps) => (seen.push(p), null) }));
    renderToStaticMarkup(createElement(Bar, { name: "bottom", ctx: TERMINALS }));
    expect(seen[0]).toEqual({ ctx: TERMINALS, folded: null, bar: "bottom" });
  });
});

describe("narrow windows fold in SPEC §5.1's order", () => {
  it("About this page's words go first; the view labels last", () => {
    const order = Object.entries(FOLD)
      .sort((a, b) => a[1] - b[1])
      .map(([k]) => k);
    expect(order).toEqual([
      "aboutWords",
      "topBoxHint",
      "sessionFacts",
      "computerWords",
      "lowerMiddle",
      "viewLabels",
    ]);
  });

  it("folds one used step at a time, lowest first", () => {
    const list = [
      item({ id: "about", foldAs: { step: FOLD.aboutWords, to: "icon" } }),
      item({ id: "route", foldAs: { step: FOLD.sessionFacts, to: "hide" } }),
      item({ id: "computer", foldAs: { step: FOLD.computerWords, to: "short" } }),
      item({ id: "never" }),
    ];
    const steps = foldSteps(list);
    expect(steps).toEqual([FOLD.aboutWords, FOLD.sessionFacts, FOLD.computerWords]);
    expect(foldLevel(steps, 0)).toBe(0);
    expect(foldLevel(steps, 2)).toBe(FOLD.sessionFacts);
    expect(foldLevel(steps, 9)).toBe(FOLD.computerWords);
    const at = (level: number) => list.map((it) => foldedAs(it, level));
    expect(at(0)).toEqual([null, null, null, null]);
    expect(at(FOLD.sessionFacts)).toEqual(["icon", "hide", null, null]);
    expect(at(FOLD.computerWords)).toEqual(["icon", "hide", "short", null]);
  });
});

describe("popovers open away from the window's edge", () => {
  it("downward from the upper and lower bars, upward from the bottom bar", () => {
    expect(popoverSide("upper")).toBe("bottom");
    expect(popoverSide("lower")).toBe("bottom");
    expect(popoverSide("bottom")).toBe("top");
    expect(popoverAlign("right")).toBe("end");
    expect(popoverAlign("left")).toBe("start");
  });

  it("an item with a popover says so on its button", () => {
    registerBarItem(
      item({ id: "usage", render: words("42%"), popover: { title: "Usage", body: () => null } }),
    );
    const html = renderToStaticMarkup(createElement(Bar, { name: "bottom", ctx: TERMINALS }));
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('aria-expanded="false"');
  });
});

describe("right-click: Show in the bar", () => {
  const list = [
    item({ id: "upper.mic", bar: "upper", zone: "right", label: "Mic", optional: true }),
    item({ id: "upper.help", bar: "upper", zone: "right", label: "Help", optional: true, defaultShown: false }),
    item({ id: "upper.new", bar: "upper", zone: "left", label: "New" }),
    item({ id: "bottom.usage", bar: "bottom", zone: "right", label: "Usage", optional: true }),
  ];

  it("lists the bar's optional items as checkboxes, then Customize…", () => {
    const pref = withItemShown(EMPTY_BARS_PREF, "upper.mic", false);
    const rows = barMenuEntries("upper", list, pref, () => {}, () => {});
    expect(rows.map((r) => ("label" in r ? r.label : "—"))).toEqual(["Show in the bar", "Mic", "Help", "—", "Customize…"]);
    expect(rows[1]).toMatchObject({ checked: false, keepOpen: true });
    expect(rows[2]).toMatchObject({ checked: false });
  });

  it("a tick flips the item; Customize… opens the layout settings", () => {
    const toggle = vi.fn();
    const customize = vi.fn();
    const rows = barMenuEntries("upper", list, EMPTY_BARS_PREF, toggle, customize);
    (rows[1] as { onSelect: () => void }).onSelect();
    expect(toggle).toHaveBeenCalledWith("upper.mic", false);
    (rows[4] as { onSelect: () => void }).onSelect();
    expect(customize).toHaveBeenCalled();
  });

  it("a bar with no optional items still offers Customize…", () => {
    const rows = barMenuEntries("lower", list, EMPTY_BARS_PREF, () => {}, () => {});
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ label: "Customize…" });
  });

  it("is on the upper bar today, and the mic obeys it", () => {
    const top = code("components/TopBar.tsx");
    expect(top).toContain('useBarMenu("upper")');
    expect(top).toContain("{...barMenu.targetProps}");
    expect(top).toContain('useBarItemShown("upper.mic")');
    expect(top).toMatch(/registerBarItem\(\{\s*id: "upper.mic",\s*bar: "upper"/);
  });
});

describe("ui.bars, the person's ticks", () => {
  beforeEach(() => {
    apiMock.mockReset();
    adoptBarsPref(EMPTY_BARS_PREF);
  });

  it("keeps only string ids and real booleans, as the server does", () => {
    expect(normalizeBarsPref({ items: { a: true, b: "false", c: 0, " d ": false, "": true } })).toEqual({
      items: { a: true, d: false },
    });
    expect(normalizeBarsPref(null)).toEqual(EMPTY_BARS_PREF);
    expect(normalizeBarsPref({ items: [] })).toEqual(EMPTY_BARS_PREF);
    expect(barsPrefFromSettings({ ui: { bars: { items: { m: false } } } })).toEqual({ items: { m: false } });
    expect(barsPrefFromSettings({})).toEqual(EMPTY_BARS_PREF);
  });

  it("an item is shown unless it is optional and turned off", () => {
    const pref = { items: { a: false, b: true } };
    expect(isItemShown({ id: "a" }, pref)).toBe(true);
    expect(isItemShown({ id: "a", optional: true }, pref)).toBe(false);
    expect(isItemShown({ id: "b", optional: true, defaultShown: false }, pref)).toBe(true);
    expect(isItemShown({ id: "c", optional: true, defaultShown: false }, pref)).toBe(false);
    expect(isItemShown({ id: "c", optional: true }, pref)).toBe(true);
  });

  it("a tick is drawn at once and saved whole to settings.json", async () => {
    adoptBarsPref({ items: { "upper.help": true } });
    apiMock.mockResolvedValue({ settings: { ui: { bars: { items: { "upper.help": true, "upper.mic": false } } } } });
    const saving = setBarItemShown("upper.mic", false);
    expect(getBarsPref().items["upper.mic"]).toBe(false);
    await saving;
    expect(apiMock).toHaveBeenCalledWith("/api/settings", {
      json: { ui: { bars: { items: { "upper.help": true, "upper.mic": false } } } },
    });
  });

  it("a failed save puts it back", async () => {
    apiMock.mockRejectedValue(new Error("offline"));
    await setBarItemShown("upper.mic", false);
    expect(getBarsPref()).toEqual(EMPTY_BARS_PREF);
  });

  it("is ui.bars, never round 1's ui.statusbar", () => {
    const bars = code("state/bars.ts");
    expect(bars).toContain("{ ui: { bars: next } }");
    expect(codeFilesWith("ui.statusbar")).toEqual([]);
  });
});

describe("polling stops while the window is hidden", () => {
  class FakeDoc extends EventTarget {
    hidden = false;
    hide(h: boolean) {
      this.hidden = h;
      this.dispatchEvent(new Event("visibilitychange"));
    }
  }

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("asks nothing for 60 s hidden, then catches up once on return", () => {
    const doc = new FakeDoc();
    const fn = vi.fn();
    const stop = pollWhileVisible(fn, 5_000, doc as unknown as VisibilitySource);
    vi.advanceTimersByTime(10_000);
    expect(fn).toHaveBeenCalledTimes(2);

    doc.hide(true);
    vi.advanceTimersByTime(60_000);
    expect(fn).toHaveBeenCalledTimes(2);

    doc.hide(false);
    expect(fn).toHaveBeenCalledTimes(3);
    vi.advanceTimersByTime(5_000);
    expect(fn).toHaveBeenCalledTimes(4);

    stop();
    vi.advanceTimersByTime(60_000);
    expect(fn).toHaveBeenCalledTimes(4);
  });

  it("starting hidden asks nothing until seen", () => {
    const doc = new FakeDoc();
    doc.hidden = true;
    const fn = vi.fn();
    const stop = pollWhileVisible(fn, 5_000, doc as unknown as VisibilitySource);
    vi.advanceTimersByTime(60_000);
    expect(fn).not.toHaveBeenCalled();
    doc.hide(false);
    expect(fn).toHaveBeenCalledTimes(1);
    stop();
  });

  it("a bar query is off while hidden and does not poll", () => {
    const fn = async () => 1;
    expect(barQueryOptions(["usage"], fn, 4_000, { visible: false }).enabled).toBe(false);
    expect(barQueryOptions(["usage"], fn, 4_000, { visible: true }).enabled).toBe(true);
    expect(barQueryOptions(["usage"], fn, 4_000, { visible: true, enabled: false }).enabled).toBe(false);
    const opts = barQueryOptions(["usage"], fn, 4_000, { visible: true });
    expect(opts.refetchIntervalInBackground).toBe(false);
    const g = globalThis as { document?: unknown };
    const had = g.document;
    try {
      g.document = { hidden: true };
      expect(pageHidden()).toBe(true);
      expect(opts.refetchInterval()).toBe(false);
      g.document = { hidden: false };
      expect(opts.refetchInterval()).toBe(4_000);
    } finally {
      g.document = had;
    }
  });
});

describe("the lower bar folded all it can (390 px)", () => {
  const bars = css("components/bars/bars.css");

  it("says Not done without \"yet\", and fades the middle's cut edge like the dialog tabs", () => {
    expect(cssRule(bars, ".mf-bar--lower[data-fold-all] #lb-notdone .lb-yet")).toContain("display: none");
    expect(code("components/LowerBar.tsx")).toContain('<span className="lb-yet">{NOT_DONE.slice(NOT_DONE_SHORT.length)}</span>');
    for (const edge of ["end", "start", "both"])
      expect(cssRule(bars, '.mf-bar--lower[data-fold-all] .mf-bar-zone[data-zone="middle"][data-more="' + edge + '"]')).toContain("mask-image");
    expect(code("components/bars/BarItem.tsx")).toContain('useZoneEdges(ref, drawn.map((it) => it.id).join(" ")');
  });
});

describe("the bottom bar's look, and what it is not", () => {
  const bars = css("components/bars/bars.css");

  it("30 px on --bg, a hairline above, quiet 11 px muted text", () => {
    // SPEC §5.5, docs/vocabulary.md and the prototype's measured bar all say 30.
    expect(bars).toMatch(/--bottom-bar-h:\s*30px/);
    const bottom = cssRule(bars, ".mf-bar--bottom");
    expect(bottom).toContain("height: var(--bottom-bar-h)");
    expect(bottom).toContain("background: var(--bg)");
    expect(bottom).toContain("border-top: 1px solid var(--hair)");
    expect(bottom).toContain("font-size: var(--fs-micro)");
    expect(bottom).toContain("color: var(--muted)");
  });

  it("items never shrink, so a full bar overflows and folds instead of clipping words", () => {
    expect(bars).toMatch(/\.mf-bar-btn,\s*\.mf-bar-text\s*\{[^}]*flex: none;/);
    expect(cssRule(bars, ".mf-bar")).toContain("overflow: hidden");
  });

  it("no pills: items are text-height with a 4 px radius, the only colour the amber dot", () => {
    expect(bars).not.toMatch(/999px|--radius-pill/);
    expect(cssRule(bars, ".mf-bar-dot[data-tone=\"attn\"]")).toContain("var(--attn)");
    const colours = bars.match(/#[0-9a-f]{3,8}\b|rgb\(/gi) || [];
    expect(colours).toEqual([]);
  });

  it("is not added to the App grid, and the bars have no hide key", () => {
    expect(code("App.tsx")).not.toMatch(/<Bar\b[^>]*name="bottom"/);
    expect(code("lib/keymap.ts")).not.toMatch(/Ctrl\+Alt\+B/i);
    expect(CSS["components/bars/bars.css"]).toBeDefined();
  });
});

describe("a pill with its popover open", () => {
  it("shows no tooltip over what it opened (the This computer popover's rows)", () => {
    expect(code("components/bars/BarItem.tsx")).toMatch(/<Tooltip label=\{label\} kbd=\{kbd\}[^>]*disabled=\{!!active \|\| open\}>/);
  });
});
