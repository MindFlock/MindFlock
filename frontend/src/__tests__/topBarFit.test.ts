/** A narrow top bar folds instead of clipping (round 5: at 420 px the palette
 * icon was under the window's edge and "Settings" read "Setting"). The rule is
 * fitTopBar's — pure, so it is pinned here — and the wiring around it is pinned
 * against TopBar's source. */

import { describe, expect, it, vi } from "vitest";
import TOPBAR from "../components/TopBar.tsx?raw";
import CSS from "../components/TopBar.css?raw";

// TopBar's imports read `document` (EventToasts, the store's theme class) and
// `localStorage` at load; no DOM here, so a stand-in for each. fitTopBar
// itself touches neither.
const noop = () => {};
// The title badge draws a favicon with `Image` (as in attentionWiring.test.ts).
vi.mock("../lib/titleBadge", () => ({ clearAttention: vi.fn(), updateTitleBadge: vi.fn(), useTitleBadge: vi.fn() }));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: noop, removeItem: noop });
const g = globalThis as unknown as { document?: unknown };
if (typeof g.document === "undefined")
  g.document = {
    hidden: false,
    title: "",
    documentElement: { classList: { contains: () => false, add: noop, remove: noop, toggle: noop } },
    addEventListener: noop,
    removeEventListener: noop,
  };
const { fitTopBar } = await import("../components/TopBar");

// Roughly the real bar: left cluster + New + Incoming work + Needs you +
// palette + gaps ≈ 270, the word "MindFlock" ≈ 80 and its version ≈ 40,
// Schedule / Settings ≈ 75 / 70, ⋯ ≈ 30, the gauges 200 whole, 120 without
// labels, 44 as dots.
const BAR = { fixed: 270, brand: 80, version: 40, items: [75, 70], more: 30, gauges: [200, 120, 44] };
// Everything: 270 + 80 + 40 + 145 + 200 = 735.
const fit = (o: Partial<typeof BAR> & { room: number }) => fitTopBar({ ...BAR, ...o });

describe("fitTopBar: what a narrow bar gives up, and in which order — the word MindFlock last", () => {
  it("keeps everything when everything fits", () => {
    expect(fit({ room: 1440 })).toEqual({ brand: true, version: true, shown: 2, gauges: 0 });
    // Exactly full still fits (and so does the half-px rounding slack).
    expect(fit({ room: 735 })).toEqual({ brand: true, version: true, shown: 2, gauges: 0 });
    expect(fit({ room: 734.6 })).toEqual({ brand: true, version: true, shown: 2, gauges: 0 });
  });

  it("gives up the version number first, keeping the word", () => {
    expect(fit({ room: 734 })).toEqual({ brand: true, version: false, shown: 2, gauges: 0 });
    expect(fit({ room: 695 })).toEqual({ brand: true, version: false, shown: 2, gauges: 0 });
  });

  it("then folds from the right — Settings, Schedule — making room for ⋯, the word still on the bar (it went first before 2026-12-15)", () => {
    // 270 + 80 + 75 + 30 + 200 = 655: Settings folds.
    expect(fit({ room: 694 })).toEqual({ brand: true, version: false, shown: 1, gauges: 0 });
    expect(fit({ room: 655 })).toEqual({ brand: true, version: false, shown: 1, gauges: 0 });
    // 270 + 80 + 30 + 200 = 580: Schedule follows.
    expect(fit({ room: 654 })).toEqual({ brand: true, version: false, shown: 0, gauges: 0 });
    expect(fit({ room: 580 })).toEqual({ brand: true, version: false, shown: 0, gauges: 0 });
  });

  it("then the gauges go compact: no labels, then a dot each", () => {
    // 270 + 80 + 30 + 120 = 500.
    expect(fit({ room: 579 })).toEqual({ brand: true, version: false, shown: 0, gauges: 1 });
    expect(fit({ room: 500 })).toEqual({ brand: true, version: false, shown: 0, gauges: 1 });
    // 270 + 80 + 30 + 44 = 424.
    expect(fit({ room: 499 })).toEqual({ brand: true, version: false, shown: 0, gauges: 2 });
    expect(fit({ room: 424 })).toEqual({ brand: true, version: false, shown: 0, gauges: 2 });
  });

  it("gives up the word only when nothing else is left to fold", () => {
    expect(fit({ room: 423 })).toEqual({ brand: false, version: false, shown: 0, gauges: 2 });
    expect(fit({ room: 100 })).toEqual({ brand: false, version: false, shown: 0, gauges: 2 });
  });

  it("on the owner's window (1100 px, desktop buttons) the word stays", () => {
    // Measured from the preview: 1100 − 14 padding − 138 window buttons.
    expect(fit({ room: 948, fixed: 520, items: [70, 75], gauges: [214, 146, 44] }).brand).toBe(true);
  });

  it("reserves the ⋯ only when something folds", () => {
    // All need 735 with no ⋯ — a huge ⋯ is no reason to fold any.
    expect(fit({ room: 735, more: 1000 }).shown).toBe(2);
  });

  it("with no version and no gauges it skips those steps", () => {
    const bare = { fixed: 270, brand: 80, items: [75, 70], more: 30 };
    expect(fitTopBar({ ...bare, room: 495 })).toEqual({ brand: true, version: true, shown: 2, gauges: 0 });
    expect(fitTopBar({ ...bare, room: 494 })).toEqual({ brand: true, version: false, shown: 1, gauges: 0 });
    expect(fitTopBar({ ...bare, room: 349 })).toEqual({ brand: false, version: false, shown: 0, gauges: 0 });
  });

  it("folds only what is on the bar", () => {
    // Settings alone: kept, or folded straight into ⋯.
    const calm = { items: [70], version: 0 };
    expect(fit({ ...calm, room: 270 + 80 + 70 + 200 })).toEqual({ brand: true, version: true, shown: 1, gauges: 0 });
    expect(fit({ ...calm, room: 270 + 80 + 70 + 199 })).toEqual({ brand: true, version: false, shown: 0, gauges: 0 });
    expect(fit({ room: 900, items: [] })).toEqual({ brand: true, version: true, shown: 0, gauges: 0 });
  });
});

describe("TopBar wiring around the fold", () => {
  it("keeps every id on its own bar button, and folds by class, not by unmounting", () => {
    for (const id of ["new-btn", "intake-btn", "schedule-btn", "settings-btn", "palette-btn"])
      expect(TOPBAR, id).toContain(`id="${id}"`);
    // Verify is a stop on the route, not a place: no button (docs/behaviors.md §4).
    expect(TOPBAR).not.toContain('id="verify-btn"');
    // The Flights button is gone (Sky round 8: the bar is flat again).
    expect(TOPBAR).not.toContain('id="flights-btn"');
    for (const key of ["schedule"]) {
      expect(TOPBAR).toContain(`className={"tb-item" + (quiet.${key} ? " tb-quiet" : "") + (isFolded("${key}") ? " tb-folded" : "")}`);
      expect(TOPBAR).toContain(`data-fold="${key}"`);
    }
    expect(TOPBAR).toContain(`className={"tb-item" + (isFolded("settings") ? " tb-folded" : "")}`);
    expect(TOPBAR).toContain(`data-fold="settings"`);
    // New, Intake and the palette never fold.
    for (const id of ["new-btn", "intake-btn", "palette-btn"]) {
      const at = TOPBAR.indexOf(`id="${id}"`);
      expect(TOPBAR.slice(at, at + 200), id).not.toContain("tb-folded");
    }
    // The Grid · Sky toggle folds last: it is first of the foldable items, and
    // the fold takes items from the right end (Settings, Schedule).
    expect(TOPBAR).toContain('<span className={"tb-views" + (isFolded("view") ? " tb-folded" : "")} data-fold="view"');
    const order = ['key: "view"', 'key: "schedule"', '{ key: "settings"'].map((k) => TOPBAR.indexOf(k));
    expect(order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1]))).toBe(true);
    // ...and it sits right after New on the bar, before Intake.
    expect(TOPBAR.indexOf('id="new-btn"')).toBeLessThan(TOPBAR.indexOf('data-fold="view"'));
    expect(TOPBAR.indexOf('data-fold="view"')).toBeLessThan(TOPBAR.indexOf('id="intake-btn"'));
    expect(fitTopBar({ ...BAR, items: [90, 60], room: 270 + 60 + 30 }).shown).toBe(0);
    // ⋯ sits after Settings and before the palette.
    const se = TOPBAR.indexOf('id="settings-btn"');
    const mo = TOPBAR.indexOf('id="more-btn"');
    const pa = TOPBAR.indexOf('id="palette-btn"');
    expect(se < mo && mo < pa).toBe(true);
  });

  it("the mic never folds: it rides in the left cluster, measured as fixed width", () => {
    // The fold measures `start.firstElementChild` (the .tb-left cluster) as
    // one fixed width, so the mic beside the bell is counted, never folded.
    const left = TOPBAR.slice(TOPBAR.indexOf('<div className="tb-left">'), TOPBAR.indexOf('<nav className="tb-menu"'));
    expect(left).toContain("<TopBarMic />");
    expect(TOPBAR).toContain("w(start.firstElementChild)");
    const mic = TOPBAR.indexOf("<TopBarMic />");
    expect(TOPBAR.slice(mic - 80, mic + 80)).not.toContain("tb-folded");
  });

  it("Schedule is always a foldable item (the calm rule only draws it quiet); Verify is no item", () => {
    expect(TOPBAR).not.toMatch(/shows\.(verify|schedule) &&/);
    expect(TOPBAR).not.toMatch(/key: "verify"/);
    expect(TOPBAR).toMatch(/\{\s*key: "schedule",\s*label: "Schedule"/);
  });

  it("⋯ carries the folded items' counts and opens a real menu", () => {
    expect(TOPBAR).toContain("{foldedCount > 0 && (");
    expect(TOPBAR).toContain('aria-haspopup="menu"');
    expect(TOPBAR).toContain('role="menuitem"');
    // Each row wears its bar button's tooltip (shortcut and count line).
    expect(TOPBAR).toContain("title: scheduleTitle,");
    // The toggle's row carries the perch count, as its Sky half does.
    expect(TOPBAR).toContain("count: perch.count,");
  });

  it("measures before paint and on resize — no breakpoint list", () => {
    expect(TOPBAR).toContain("useLayoutEffect(() => measure.current());");
    expect(TOPBAR).toContain("new ResizeObserver(");
    expect(CSS).not.toMatch(/@media \(max-width: 5[26]0px\)/);
    expect(CSS).toMatch(/#topbar \.tb-menu \.tb-folded,\s*#topbar \.tb-brand\.tb-folded,\s*#topbar \.tb-version-word\.tb-folded \{\s*display: none;/);
  });
});
