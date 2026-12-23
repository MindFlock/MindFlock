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
const { barTight, fitTopBar } = await import("../components/TopBar");

// Roughly the real bar: left cluster + New + Intake + palette + gaps ≈ 270,
// the wordmark ≈ 140, Verify / Schedule / Settings ≈ 60 / 75 / 70, ⋯ ≈ 30.
const BAR = { fixed: 270, brand: 140, items: [60, 75, 70], more: 30 };

describe("fitTopBar: what a narrow bar gives up, and in which order", () => {
  it("keeps everything when everything fits", () => {
    expect(fitTopBar({ ...BAR, room: 1440 })).toEqual({ brand: true, shown: 3 });
    // Exactly full still fits (and so does the half-px rounding slack).
    expect(fitTopBar({ ...BAR, room: 615 })).toEqual({ brand: true, shown: 3 });
    expect(fitTopBar({ ...BAR, room: 614.6 })).toEqual({ brand: true, shown: 3 });
  });

  it("drops the wordmark before any control", () => {
    expect(fitTopBar({ ...BAR, room: 614 })).toEqual({ brand: false, shown: 3 });
    expect(fitTopBar({ ...BAR, room: 475 })).toEqual({ brand: false, shown: 3 });
  });

  it("then folds from the right — Settings, Schedule, Verify — making room for ⋯", () => {
    // 270 + 60 + 75 + 30 = 435: Settings folds.
    expect(fitTopBar({ ...BAR, room: 474 })).toEqual({ brand: false, shown: 2 });
    expect(fitTopBar({ ...BAR, room: 435 })).toEqual({ brand: false, shown: 2 });
    // 270 + 60 + 30 = 360: Schedule follows.
    expect(fitTopBar({ ...BAR, room: 434 })).toEqual({ brand: false, shown: 1 });
    expect(fitTopBar({ ...BAR, room: 360 })).toEqual({ brand: false, shown: 1 });
    // Then Verify, and that is the floor: New, Intake and the palette stay.
    expect(fitTopBar({ ...BAR, room: 359 })).toEqual({ brand: false, shown: 0 });
    expect(fitTopBar({ ...BAR, room: 100 })).toEqual({ brand: false, shown: 0 });
  });

  it("reserves the ⋯ only when something folds", () => {
    // All three need 475 with no ⋯ — a huge ⋯ is no reason to fold any.
    expect(fitTopBar({ ...BAR, room: 475, more: 1000 }).shown).toBe(3);
  });

  it("folds only what is on the bar (calm hides Verify and Schedule first)", () => {
    // Settings alone: kept, or folded straight into ⋯.
    const calm = { ...BAR, items: [70] };
    expect(fitTopBar({ ...calm, room: 340 })).toEqual({ brand: false, shown: 1 });
    expect(fitTopBar({ ...calm, room: 339 })).toEqual({ brand: false, shown: 0 });
    expect(fitTopBar({ ...calm, room: 900, items: [] })).toEqual({ brand: true, shown: 0 });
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
    expect(TOPBAR).toContain('full("left", w(start.firstElementChild))');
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

  it("a need-you count under ⋯ wears the attention tone, not the failure red", () => {
    expect(TOPBAR).toContain("const foldedNeed = !foldedFailing && menuItems.some((f) => f.count > 0 && f.need);");
    expect(TOPBAR).toContain('(foldedFailing ? " is-failing" : foldedNeed ? " " + NEED_YOU_COUNT_CLASS : "")');
  });

  it("measures before paint and on resize — no breakpoint list", () => {
    expect(TOPBAR).toContain("useLayoutEffect(() => measure.current());");
    expect(TOPBAR).toContain("new ResizeObserver(");
    expect(CSS).not.toMatch(/@media \(max-width: 5[26]0px\)/);
    expect(CSS).toMatch(/#topbar \.tb-menu \.tb-folded,\s*#topbar \.tb-brand\.tb-folded \{\s*display: none;/);
  });

  // At 390 px the bar with everything folded was still about 480 px wide: the
  // ⋯ (Router, Schedule, Ideas, Settings) and the finder were under the edge.
  it("a bar that is too wide with everything folded is tight", () => {
    // left cluster 165 + New 47 + Incoming 77 + Needs you 104, ⋯ 49.
    const phone = { fixed: 165 + 47 + 77 + 104 + 31, more: 49, brand: 140, items: [60, 75, 70] };
    const tight = (w: typeof phone & { room: number }) => barTight(w, fitTopBar(w));
    expect(tight({ ...phone, room: 376 })).toBe(true);
    expect(tight({ ...phone, room: 472 })).toBe(true);
    expect(tight({ ...phone, room: 473 })).toBe(false);
    // Half a px of slack, as fitTopBar has.
    expect(tight({ ...phone, fixed: 300, more: 30, room: 329.6 })).toBe(false);
  });

  it("a tight bar hides the theme toggle, the mic and the finder icon, and ⋯ gets rows for two of them", () => {
    expect(TOPBAR).toContain('className={tight ? "tb-tight" : undefined}');
    const rule = CSS.match(/#topbar\.tb-tight \.tb-gauges,[^{]*\{[^}]*\}/)![0];
    for (const sel of ["#theme-btn", ".mic-wrap", "#palette-btn"]) expect(rule).toContain("#topbar.tb-tight " + sel);
    expect(rule).toContain("display: none;");
    const rows = TOPBAR.slice(TOPBAR.indexOf("const tightItems = tight"), TOPBAR.indexOf("const menuItems ="));
    expect(rows).toContain('label: "Find a session"');
    expect(rows).toContain("open: () => openSessionFinder()");
    expect(rows).toContain('label: light ? "Dark mode" : "Light mode"');
    expect(rows).toContain("open: () => toggleTheme()");
    expect(TOPBAR).toMatch(/const menuItems = \[\.\.\.folded, [^;]*\.\.\.tightItems\];/);
  });

  it("what a tight bar hid still counts at its old width, so the bar does not flip back", () => {
    // Hidden, the three have no width: measured again the bar would "fit",
    // show them, overflow, hide them… The last width each had stands in.
    expect(TOPBAR).toContain('if (el.id === "palette-btn") width = full("palette", width);');
    expect(TOPBAR).toContain("return tightNow ? seen[key] || now : now;");
    expect(TOPBAR).toContain("if (!tightNow && now > 0) seen[key] = now;");
    for (const part of ['full("left", w(start.firstElementChild))', 'full("end", w(end))', 'full("gauges", w(gaugesRef.current))']) expect(TOPBAR).toContain(part);
    // The gauges alone under the edge do not make a bar tight.
    expect(TOPBAR).toContain("const nextTight = barTight({ ...bw, fixed: bw.fixed - gaugesW }, next);");
  });
});

describe("barTight: a bar too wide even with everything folded", () => {
  const tight = (room: number) => barTight({ ...BAR, room }, fitTopBar({ ...BAR, room }));
  it("is not tight while folding is enough", () => {
    expect(tight(1440)).toBe(false);
    expect(tight(400)).toBe(false);
    // Everything foldable in ⋯, and that just fits: 270 + 30.
    expect(tight(300)).toBe(false);
  });
  it("is tight once the kept items and ⋯ run past the window", () => {
    expect(fitTopBar({ ...BAR, room: 299 })).toEqual({ brand: false, shown: 0 });
    expect(tight(299)).toBe(true);
    expect(tight(240)).toBe(true);
  });
  it("a tight bar hides what has another home, and never Needs you", () => {
    const rule = CSS.match(/#topbar\.tb-tight \.tb-gauges,[^{]*\{[^}]*\}/)![0];
    for (const sel of ["#theme-btn", ".mic-wrap", "#brand-logo-btn", "#more-btn .tb-count"]) expect(rule).toContain("#topbar.tb-tight " + sel);
    expect(rule).toContain("display: none;");
    expect(rule).not.toContain("todo-btn");
    expect(rule).not.toContain("new-btn");
    expect(TOPBAR).toContain('className={tight ? "tb-tight" : undefined}');
    // Measured at full dress: a tight bar does not read itself roomy again.
    expect(TOPBAR).toContain('const tightNow = bar.classList.contains("tb-tight");');
    expect(TOPBAR).toContain("return tightNow ? seen[key] || now : now;");
  });
});
