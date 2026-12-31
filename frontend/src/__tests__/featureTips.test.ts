/// <reference types="vite/client" />
/** Feature tips (lib/featureTips + components/tips/FeatureTips): the
 * registry names real controls, each tip goes once its feature is used,
 * and the pacing rules — one at a time, never in the first minute or the
 * first run, never over a dialog, never while typing, one switch. */

import { describe, expect, it, vi } from "vitest";
import TOPBAR_SRC from "../components/TopBar.tsx?raw";
import TOPBOX_SRC from "../components/omnibox/TopBox.tsx?raw";
import LOWERBAR_SRC from "../components/LowerBar.tsx?raw";
import FILTER_SRC from "../components/sidebar/RailFind.tsx?raw";
import PANE_SRC from "../components/grid/Pane.tsx?raw";
import HEAD_SRC from "../components/grid/PaneHead.tsx?raw";
import HELP_SRC from "../components/help/HelpMenu.tsx?raw";
import GRID_SRC from "../components/grid/TerminalGrid.tsx?raw";
import TIPS_SRC from "../components/tips/FeatureTips.tsx?raw";
import TIPS_CSS from "../components/tips/FeatureTips.css?raw";
import GENERAL_SRC from "../components/settings/screens/General.tsx?raw";
import STORE_SRC from "../state/store.ts?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};
// Someone who turned Show hints off before tips existed.
storage.set("mf_hints", "false");

const T = await import("../lib/featureTips");
const { useUi } = await import("../state/store");
const { fieldFocused } = await import("../components/tips/FeatureTips");

const NEUTRAL: import("../lib/featureTips").TipWatch = {
  openDialog: null,
  dialogTarget: null,
  view: "grid",
  railSort: "manual",
  lastTab: { a: "agent", b: "shell" },
  settingsScreen: "general",
};

const NOW = Date.parse("2026-12-09T12:00:00Z");
function ctx(over: Partial<import("../lib/featureTips").TipContext> = {}): import("../lib/featureTips").TipContext {
  return {
    now: NOW,
    loadedAt: NOW - 5 * 60_000,
    enabled: true,
    sessions: 2,
    overlay: false,
    lastTypedAt: 0,
    anchorShown: () => true,
    ...over,
  };
}

describe("the tips registry", () => {
  it("holds 6–10 tips under unique ids", () => {
    expect(T.FEATURE_TIPS.length).toBeGreaterThanOrEqual(6);
    expect(T.FEATURE_TIPS.length).toBeLessThanOrEqual(10);
    const ids = T.FEATURE_TIPS.map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("each tip is one plain sentence: no exclamation mark, no emoji", () => {
    for (const t of T.FEATURE_TIPS) {
      expect(t.text, t.id).toMatch(/^[A-Z].*\.$/);
      expect(t.text.replace(/\.$/, ""), t.id).not.toMatch(/[.!?]\s/);
      expect(t.text + t.tryLabel + t.feature, t.id).not.toMatch(/!/);
      expect(t.text + t.tryLabel, t.id).not.toMatch(/\p{Extended_Pictographic}/u);
      expect(t.tryLabel.length, t.id).toBeGreaterThan(0);
    }
  });

  it("anchors on controls that exist in this build", () => {
    const src: Record<string, string> = {
      "#palette-btn": TOPBOX_SRC,
      "#settings-btn": TOPBAR_SRC,
      // The views are tabs of the lower bar (T-019): their ids are fields
      // of each tab's spec there.
      "#todo-btn": LOWERBAR_SRC,
      "#intake-btn": LOWERBAR_SRC,
      "#view-routes-btn": LOWERBAR_SRC,
      "#rail-sort-toggle": FILTER_SRC,
      "#tb-help-btn": HELP_SRC,
    };
    for (const t of T.FEATURE_TIPS) {
      if (t.anchor === '#grid [data-tab="queue"]') {
        expect(GRID_SRC).toContain('id="grid"');
        expect(PANE_SRC).toMatch(/queue: \{\s*id: "queue",/);
        expect(HEAD_SRC).toContain("data-tab={t.id}");
      } else {
        const id = t.anchor.slice(1);
        expect(src[t.anchor], t.id + " " + t.anchor).toBeDefined();
        expect(src[t.anchor].includes('id="' + id + '"') || src[t.anchor].includes('id: "' + id + '"'), t.anchor).toBe(true);
      }
    }
  });

  it("no tip names the retired To-do: what waits on you is Needs you (newcomer judge N9)", () => {
    for (const t of T.FEATURE_TIPS) {
      for (const words of [t.feature, t.text, t.tryLabel]) expect(words, t.id).not.toMatch(/\bto-?dos?\b/i);
    }
    const needs = T.tipById("todo")!;
    expect(needs.feature).toBe("Needs you");
    expect(needs.tryLabel).toBe("Open Needs you");
    expect(needs.keys).toBe("decisions");
  });

  it("no tip counts as used on a neutral screen; each one's own use retires it", () => {
    for (const t of T.FEATURE_TIPS) expect(t.used(NEUTRAL), t.id).toBe(false);
    const uses: Record<string, Partial<import("../lib/featureTips").TipWatch>> = {
      palette: { openDialog: "palette" },
      todo: { view: "decisions" },
      "rail-needs-you": { railSort: "needs_you" },
      queue: { lastTab: { a: "queue" } },
      sky: { view: "sky" },
      intake: { openDialog: "intake" },
      schedule: { openDialog: "schedule" },
      phone: { settingsScreen: "mobile" },
      shortcuts: { openDialog: "shortcuts" },
    };
    for (const t of T.FEATURE_TIPS) {
      expect(uses[t.id], "a use for " + t.id).toBeDefined();
      const w = { ...NEUTRAL, ...uses[t.id] };
      expect(t.used(w), t.id).toBe(true);
      const p = T.markUsed(T.EMPTY_PROGRESS, w);
      expect(p.used).toContain(t.id);
      expect(T.retired(p, t.id)).toBe(true);
    }
    expect(T.markUsed(T.EMPTY_PROGRESS, NEUTRAL)).toBe(T.EMPTY_PROGRESS);
  });
});

describe("progress", () => {
  it("dismissed and shown MAX_SHOWS times retire a tip; turning tips back on re-arms only those", () => {
    let p = T.markDismissed(T.EMPTY_PROGRESS, "palette");
    expect(T.retired(p, "palette")).toBe(true);
    for (let i = 0; i < T.MAX_SHOWS; i++) p = T.markShown(p, "todo", NOW + i);
    expect(T.retired(p, "todo")).toBe(true);
    expect(p.last).toBe(NOW + T.MAX_SHOWS - 1);
    p = T.markUsed(p, { ...NEUTRAL, view: "sky" });
    const back = T.rearm(p);
    expect(T.retired(back, "palette")).toBe(false);
    expect(T.retired(back, "todo")).toBe(false);
    expect(T.retired(back, "sky")).toBe(true);
  });

  it("reads anything malformed as empty", () => {
    expect(T.parseProgress(null)).toEqual(T.EMPTY_PROGRESS);
    expect(T.parseProgress({ used: ["a", 3], shown: { a: 2, b: "x" }, last: "z" })).toEqual({
      used: ["a"],
      dismissed: [],
      shown: { a: 2 },
      last: 0,
    });
  });

  it("round-trips through this browser's storage under mf_feature_tips", () => {
    T.saveTipsProgress(T.markDismissed(T.EMPTY_PROGRESS, "sky"));
    expect(JSON.parse(storage.get(T.TIPS_PROGRESS_KEY)!).dismissed).toEqual(["sky"]);
    expect(T.loadTipsProgress().dismissed).toEqual(["sky"]);
    storage.delete(T.TIPS_PROGRESS_KEY);
  });
});

describe("when a tip may show", () => {
  it("shows when nothing stands in the way", () => {
    expect(T.tipBlocker(T.EMPTY_PROGRESS, ctx())).toBe("");
    expect(T.nextTip(T.EMPTY_PROGRESS, ctx())?.id).toBe(T.FEATURE_TIPS[0].id);
  });

  it("never: switched off, a guest, the first run, the first minute, too soon after the last, over a dialog, while typing, hidden", () => {
    const cases: Array<[Partial<import("../lib/featureTips").TipContext>, string]> = [
      [{ enabled: false }, "off"],
      [{ guest: true }, "guest"],
      [{ sessions: 0 }, "first run"],
      [{ loadedAt: NOW - 30_000 }, "just loaded"],
      [{ overlay: true }, "dialog"],
      [{ lastTypedAt: NOW - 2_000 }, "typing"],
      [{ hidden: true }, "hidden"],
    ];
    for (const [over, why] of cases) {
      expect(T.tipBlocker(T.EMPTY_PROGRESS, ctx(over))).toBe(why);
      expect(T.nextTip(T.EMPTY_PROGRESS, ctx(over))).toBeNull();
    }
    const recent = T.markShown(T.EMPTY_PROGRESS, "palette", NOW - 60_000);
    expect(T.tipBlocker(recent, ctx())).toBe("too soon");
    const longAgo = T.markShown(T.EMPTY_PROGRESS, "palette", NOW - T.TIP_GAP_MS - 1);
    expect(T.tipBlocker(longAgo, ctx())).toBe("");
    // Typing long enough ago no longer counts.
    expect(T.tipBlocker(T.EMPTY_PROGRESS, ctx({ lastTypedAt: NOW - T.TYPING_QUIET_MS - 1 }))).toBe("");
  });

  it("never over a rename field or a form, and gone the moment a dialog or a field opens (newcomer judge 5)", () => {
    expect(T.tipBlocker(T.EMPTY_PROGRESS, ctx({ editing: true }))).toBe("editing");
    const tip = T.FEATURE_TIPS[0];
    const up = { now: NOW, overlay: false, lastTypedAt: 0, enabled: true, anchorShown: () => true, hidden: false };
    expect(T.tipShouldHide(tip, NOW - 1000, up)).toBe(false);
    expect(T.tipShouldHide(tip, NOW - 1000, { ...up, editing: true })).toBe(true);
    // The card reads the focus each tick, hides on focusin, and on a dialog
    // opening without waiting for the tick.
    expect(TIPS_SRC).toContain("editing: fieldFocused(),");
    expect(TIPS_SRC).toMatch(/addEventListener\("focusin", onFocus, true\)/);
    expect(TIPS_SRC).toMatch(/else if \(cur && useUi\.getState\(\)\.openDialog\) setUp\(null\);/);
    // A focused terminal does not count, or no tip would ever show.
    expect(TIPS_SRC).toMatch(/closest\("\.xterm, \.ftip"\)\) return false;/);
  });

  it("an empty field waiting for a first word is not being edited; one with words is", () => {
    const field = (tag: string, value: string, inside = "") =>
      ({ tagName: tag, value, isContentEditable: false, closest: (sel: string) => (inside && sel.includes(inside) ? {} : null) }) as unknown as Element;
    // Home's field, focused as Home opens: tips may still show.
    expect(fieldFocused(field("TEXTAREA", ""))).toBe(false);
    expect(fieldFocused(field("TEXTAREA", "   "))).toBe(false);
    // A draft, a rename in place: no tip.
    expect(fieldFocused(field("TEXTAREA", "fix the login"))).toBe(true);
    expect(fieldFocused(field("INPUT", "api-auth"))).toBe(true);
    // A terminal's helper textarea never counts.
    expect(fieldFocused(field("TEXTAREA", "ls", ".xterm"))).toBe(false);
    const editable = { tagName: "DIV", isContentEditable: true, closest: () => null } as unknown as Element;
    expect(fieldFocused(editable)).toBe(true);
  });

  it("skips a retired tip and one whose control isn't on screen", () => {
    const first = T.FEATURE_TIPS[0];
    const second = T.FEATURE_TIPS[1];
    const p = T.markDismissed(T.EMPTY_PROGRESS, first.id);
    expect(T.nextTip(p, ctx())?.id).toBe(second.id);
    expect(T.nextTip(T.EMPTY_PROGRESS, ctx({ anchorShown: (s) => s !== first.anchor }))?.id).toBe(second.id);
    expect(T.nextTip(T.EMPTY_PROGRESS, ctx({ anchorShown: () => false }))).toBeNull();
  });

  it("the tip up goes on a dialog, a key typed, its control leaving, or time; hover holds it", () => {
    const tip = T.FEATURE_TIPS[0];
    const at = NOW - 1_000;
    expect(T.tipShouldHide(tip, at, ctx())).toBe(false);
    expect(T.tipShouldHide(tip, at, ctx({ overlay: true }))).toBe(true);
    expect(T.tipShouldHide(tip, at, ctx({ lastTypedAt: NOW - 500 }))).toBe(true);
    expect(T.tipShouldHide(tip, at, ctx({ anchorShown: () => false }))).toBe(true);
    expect(T.tipShouldHide(tip, at, ctx({ enabled: false }))).toBe(true);
    const old = NOW - T.TIP_VISIBLE_MS;
    expect(T.tipShouldHide(tip, old, ctx())).toBe(true);
    expect(T.tipShouldHide(tip, old, ctx(), true)).toBe(false);
  });
});

describe("the switch and the card", () => {
  it("unset, the switch follows Show hints (off here); setting it saves it and re-arms", () => {
    expect(useUi.getState().tipsEnabled).toBe(false);
    T.saveTipsProgress(T.markDismissed(T.markUsed(T.EMPTY_PROGRESS, { ...NEUTRAL, view: "sky" }), "todo"));
    useUi.getState().setTipsEnabled(true);
    expect(useUi.getState().tipsEnabled).toBe(true);
    expect(storage.get("mf_feature_tips_on")).toBe("true");
    const p = T.loadTipsProgress();
    expect(p.dismissed).toEqual([]);
    expect(p.used).toEqual(["sky"]);
    useUi.getState().setTipsEnabled(false);
    expect(storage.get("mf_feature_tips_on")).toBe("false");
    expect(STORE_SRC).toContain('load<boolean>("mf_feature_tips_on", load<boolean>("mf_hints", true))');
  });

  it("Settings → General → Help has the switch", () => {
    expect(GENERAL_SRC).toContain('id="general-feature-tips"');
    expect(GENERAL_SRC).toContain("Show feature tips");
    expect(GENERAL_SRC).toContain("setTipsEnabled(on);");
  });

  it("the top bar mounts the card once; the card is a note, never a dialog, and never a browser prompt", () => {
    expect(TOPBAR_SRC.match(/<FeatureTips \/>/g)?.length).toBe(1);
    expect(TIPS_SRC).toContain('role="note"');
    expect(TIPS_SRC).not.toMatch(/role="dialog"|aria-modal/);
    expect(TIPS_SRC).not.toMatch(/window\.(prompt|alert|confirm)|\b(prompt|alert|confirm)\(/);
    // It never takes focus by itself.
    expect(TIPS_SRC).not.toMatch(/\.focus\(/);
    expect(TIPS_SRC).toContain("isPopoutWindow()");
  });

  it("the card's style uses the design tokens, shows focus, and holds still under reduced motion", () => {
    expect(TIPS_CSS).not.toMatch(/border-radius:\s*\d/);
    expect(TIPS_CSS).toMatch(/focus-visible/);
    expect(TIPS_CSS).toMatch(/prefers-reduced-motion: reduce\)\s*\{\s*\.ftip\s*\{\s*animation: none/);
    expect(TIPS_CSS).not.toMatch(/#[0-9a-f]{3,6}\b/i);
  });
});

describe("a tip never covers the tabs, the bars or a strip (judge 8 finding 7)", () => {
  // The 1024 px window of the judge's picture: the top bar, the tab row
  // (the lower bar), While you were away in it, the bottom bar.
  const TOP = { left: 0, top: 0, right: 1024, bottom: 38 };
  const TABS = { left: 0, top: 38, right: 1024, bottom: 72 };
  const AWAY = { left: 550, top: 42, right: 760, bottom: 68 };
  const BOTTOM = { left: 0, top: 740, right: 1024, bottom: 768 };
  const NOTICES = { left: 0, top: 110, right: 258, bottom: 134 };
  const CLEAR = [TOP, TABS, AWAY, BOTTOM, NOTICES];
  const CARD = { w: 300, h: 110 };
  const card = (at: { left: number; top: number }) => ({ left: at.left, top: at.top, right: at.left + 300, bottom: at.top + 110 });

  it("the top box's tip goes below the tab row, not on it", () => {
    const box = { left: 250, top: 6, right: 762, bottom: 32 }; // #palette-btn
    const at = T.placeTip(box, 1024, 768, CARD, CLEAR)!;
    expect(at).not.toBeNull();
    expect(at.top).toBeGreaterThanOrEqual(TABS.bottom);
    for (const c of CLEAR) expect(T.boxesTouch(card(at), c, 0)).toBe(false);
  });

  it("a tip on a tab in the tab row sits under the row; one on the bottom bar above it", () => {
    const tab = { left: 270, top: 44, right: 360, bottom: 66 }; // #todo-btn
    const at = T.placeTip(tab, 1440, 900, CARD, [TOP, { ...TABS, right: 1440 }])!;
    expect(at.top).toBeGreaterThanOrEqual(TABS.bottom);
    const usage = { left: 1300, top: 878, right: 1430, bottom: 898 };
    const up = T.placeTip(usage, 1440, 900, CARD, [{ left: 0, top: 872, right: 1440, bottom: 900 }])!;
    expect(up.top + 110).toBeLessThanOrEqual(872);
  });

  it("the strip above a list is stepped over too; no clear place = no tip", () => {
    const fold = { left: 12, top: 84, right: 240, bottom: 104 };
    const at = T.placeTip(fold, 1024, 768, CARD, CLEAR)!;
    expect(T.boxesTouch(card(at), NOTICES, 0)).toBe(false);
    // A window all bars: nowhere to go.
    expect(T.placeTip(fold, 1024, 200, CARD, [{ left: 0, top: 0, right: 1024, bottom: 200 }])).toBeNull();
  });

  it("a tip with no clear place waits; the card and the tick use the same placement", () => {
    const p = T.EMPTY_PROGRESS;
    expect(T.nextTip(p, ctx({ placeable: (sel) => sel !== "#palette-btn" }))?.id).toBe("todo");
    expect(T.nextTip(p, ctx({ placeable: () => true }))?.id).toBe("palette");
    expect(TIPS_SRC).toContain('export const KEEP_CLEAR = "#topbar, .mf-lower-bar, .mf-bar--bottom, [role=tablist], #away-strip, .rail-notices";');
    expect(TIPS_SRC).toContain("placeable: (sel: string) => !!tipPlace(sel),");
    expect(TIPS_SRC).toContain("const at = tipPlace(up.tip.anchor, h);");
    expect(TIPS_SRC).not.toContain("placeCard(");
  });
});

describe("a tip waits for a quiet moment on its own page (judge 8, a working day, finding 9)", () => {
  const fresh = T.EMPTY_PROGRESS;
  it("never on Needs you while cards are answered, only on the page it belongs to", () => {
    expect(T.tipBlocker(fresh, ctx({ view: "decisions" }))).toBe("answering");
    expect(T.nextTip(fresh, ctx({ view: "decisions" }))).toBeNull();
    expect(T.nextTip(fresh, ctx({ view: "routes" }))).toBeNull();
    expect(T.nextTip(fresh, ctx({ view: "reports" }))).toBeNull();
    expect(T.nextTip(fresh, ctx({ view: "grid" }))?.id).toBe(T.FEATURE_TIPS[0].id);
    for (const t of T.FEATURE_TIPS) expect(T.tipBelongs(t, "grid")).toBe(true);
  });
  it("a click or a key (J, Y, a card's button) holds it for ACT_QUIET_MS", () => {
    expect(T.ACT_QUIET_MS).toBe(30_000);
    expect(T.tipBlocker(fresh, ctx({ view: "grid", lastActedAt: NOW - 2_000 }))).toBe("busy");
    expect(T.nextTip(fresh, ctx({ view: "grid", lastActedAt: NOW - 29_000 }))).toBeNull();
    expect(T.nextTip(fresh, ctx({ view: "grid", lastActedAt: NOW - 31_000 }))).not.toBeNull();
  });
  it("one up goes when the person moves to a page it doesn't belong to", () => {
    const tip = T.FEATURE_TIPS[0];
    expect(T.tipShouldHide(tip, NOW - 1000, ctx({ view: "decisions" }))).toBe(true);
    expect(T.tipShouldHide(tip, NOW - 1000, ctx({ view: "grid" }))).toBe(false);
  });
});
