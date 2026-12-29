/**
 * ProgressLine (T-015, SPEC §7.4): one route line in three sizes, fed by the
 * saved route + the flight status. The model (lib/routeLine) is checked as
 * data; the three sizes as SSR markup (vitest runs in node); the look as the
 * stylesheet's rules.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ProgressLine, StopPopover, type ProgressLineProps } from "../components/routes/ProgressLine";
import { COMPLEX, FAILED, FIVE_STOP, LONG, NEEDS_YOU, PAUSED, SAMPLES, SAVED, SHAPES, SHIP_IT_AT_5, TWO_STOP, sampleFlight } from "../components/routes/progressLineFixtures";
import type { FlightRow } from "../lib/flights";
import {
  dotsWindow,
  foldTone,
  fullSentence,
  PITCH,
  railWidth,
  routeLineOfFlight,
  routeLineOfPlan,
  routeLineOfRow,
  routeShort,
  scrollLeftFor,
  stepWord,
  stripText,
} from "../lib/routeLine";
import { code, css, cssRule } from "./sourceText";

const html = (p: ProgressLineProps) => renderToStaticMarkup(createElement(ProgressLine, p));
const CSS = css("components/routes/progressLine.css");

/** The tone of each drawn stop, in order, for one size's markup. */
function tones(markup: string, cls: "pl-dot" | "pl-seg" | "pl-stop"): string[] {
  return [...markup.matchAll(new RegExp('class="' + cls + " pl-t-([a-z]+)", "g"))].map((m) => m[1]);
}

describe("the model: stops, tones, the current stop", () => {
  it("Ship it at stop 5 of 5: four done, the fifth current and working", () => {
    const line = routeLineOfFlight(SHIP_IT_AT_5);
    expect(line.stops.map((s) => s.title)).toEqual(["Agent works", "Run the tests", "Second opinion", "Open a PR", "Wait for green CI"]);
    expect(line.stops.map((s) => s.tone)).toEqual(["done", "done", "done", "done", "working"]);
    expect(line.current).toBe(4);
    expect(stepWord(line)).toBe("Step 5 of 5");
    expect(stripText(line)).toBe("Step 5 of 5 · Wait for green CI");
    expect(routeShort(line)).toBe("Ship it 5/5");
    expect(line.stops[4].status).toBe("5 of 7 green");
  });

  it("the current stop takes its state colour: amber needs you, amber paused, red failed", () => {
    const you = routeLineOfFlight(NEEDS_YOU);
    expect(you.stops[you.current]).toMatchObject({ tone: "attn", word: "Needs you", status: "needs you", title: "Look it over" });
    const paused = routeLineOfFlight(PAUSED);
    expect(paused.stops[paused.current]).toMatchObject({ tone: "attn", word: "Paused", status: "paused", halt: true });
    const failed = routeLineOfFlight(FAILED);
    expect(failed.stops[failed.current]).toMatchObject({ tone: "danger", word: "Failed", status: "2 of 43 failed", current: true });
    expect(failed.stops[1].tone).toBe("future");
  });

  it("where it is, in lineWhere's words", () => {
    expect(routeLineOfFlight(NEEDS_YOU).where).toMatch(/^needs you at (Wait for me: )?Look it over/);
    expect(routeLineOfFlight(FIVE_STOP).where).toMatch(/^at Let the preview deploy/);
  });

  it("a Loop draws no stop: ↺ ×3 sits on the stop it repeats from; a group is one stop with a count; parallel stops share a column", () => {
    const line = routeLineOfFlight(SHAPES);
    expect(line.stops.map((s) => s.title)).toEqual(["Update deps", "2 at once", "Run the tests", "Build", "Tell me"]);
    expect(line.stops[0].tone).toBe("skipped");
    expect(line.stops[1].members?.map((m) => m.title)).toEqual(["Lint", "Types"]);
    expect(line.stops[2].loop).toMatchObject({ times: 3 });
    expect(line.stops[3]).toMatchObject({ count: 3, current: true, tone: "working", inner: ["Bundle", "Sign", "Upload"] });
    expect(line.complex).toBe(false);
  });

  it("a split or a join is too much for a line: complex", () => {
    expect(routeLineOfFlight(COMPLEX).complex).toBe(true);
  });

  it("a saved route with no run: every stop to come, none current", () => {
    const line = routeLineOfPlan(SAVED);
    expect(line.stops).toHaveLength(5);
    expect(new Set(line.stops.map((s) => s.tone))).toEqual(new Set(["future"]));
    expect(stepWord(line)).toBe("5 stops");
  });

  it("a session row's brief: behind the cursor done, at it the state colour, after it to come", () => {
    const row = {
      id: "f",
      plan_name: "Ship it",
      cursor: 1,
      total: 5,
      state: "waiting_you",
      step: { id: "s2", kind: "you", title: "Look it over", state: "waiting_you", actor: "you" },
    } as FlightRow;
    const line = routeLineOfRow(row);
    expect(line.stops.map((s) => s.tone)).toEqual(["done", "attn", "future", "future", "future"]);
    expect(stripText(line)).toBe("Step 2 of 5 · Look it over");
  });

  it("one tone for several stops: the most pressing", () => {
    expect(foldTone(["done", "danger", "working"])).toBe("danger");
    expect(foldTone(["done", "attn"])).toBe("attn");
    expect(foldTone(["done", "skipped"])).toBe("done");
    expect(foldTone(["skipped", "skipped"])).toBe("skipped");
    expect(foldTone(["done", "future"])).toBe("future");
  });

  it("'then it asks you' when a later stop waits on you", () => {
    expect(fullSentence(routeLineOfFlight(FIVE_STOP), FIVE_STOP.steps)).toEqual({ lead: "Step 3 of 5 · Let the preview deploy", next: "then it asks you" });
    expect(fullSentence(routeLineOfFlight(SHIP_IT_AT_5), SHIP_IT_AT_5.steps).next).toBe("");
  });
});

describe("acceptance: Ship it at stop 5 of 5 draws the same in every size", () => {
  it("same stops, same count, same colours as dots, strip and full", () => {
    const dots = html({ size: "dots", flight: SHIP_IT_AT_5 });
    const strip = html({ size: "strip", flight: SHIP_IT_AT_5 });
    const full = html({ size: "full", flight: SHIP_IT_AT_5 });
    const want = ["done", "done", "done", "done", "working"];
    expect(tones(dots, "pl-dot")).toEqual(want);
    expect(tones(strip, "pl-seg")).toEqual(want);
    expect(tones(full, "pl-stop")).toEqual(want);
    for (const m of [dots, strip, full]) expect(m).toContain('data-stops="5"');
  });

  it("every sample draws the same count and colours in all three sizes", () => {
    for (const { label, flight } of SAMPLES) {
      if (flight === LONG) continue; // the dots fold past nine
      const t = tones(html({ size: "full", flight }), "pl-stop");
      expect(tones(html({ size: "dots", flight }), "pl-dot"), label).toEqual(t);
      expect(tones(html({ size: "strip", flight }), "pl-seg"), label).toEqual(t);
    }
  });
});

describe("acceptance: a line is as long as its route", () => {
  it("(stops − 1) × 96 px: a 2-stop route 96, a 5-stop route 384", () => {
    expect(PITCH).toBe(96);
    expect(railWidth(2)).toBe(96);
    expect(railWidth(5)).toBe(384);
    expect(html({ size: "full", flight: TWO_STOP })).toMatch(/class="pl-rail"[^>]*style="width:96px"/);
    expect(html({ size: "full", flight: FIVE_STOP })).toMatch(/class="pl-rail"[^>]*style="width:384px"/);
  });

  it("every line starts at the same left edge: half a pitch in, whatever the count", () => {
    expect(cssRule(CSS, ".pl-rail")).toContain("left: calc(var(--pl-pitch) / 2)");
    expect(cssRule(CSS, ".pl-stop")).toContain("flex: 0 0 var(--pl-pitch)");
    expect(cssRule(CSS, ".pl")).toContain("--pl-pitch: 96px");
    expect(cssRule(CSS, ".pl-track")).not.toMatch(/justify-content:\s*(center|space)/);
  });

  it("a line wider than its column scrolls with the current stop in view", () => {
    expect(cssRule(CSS, ".pl-scroll")).toContain("overflow-x: auto");
    expect(cssRule(CSS, ".pl-full")).toContain("max-width: var(--pl-col)");
    // Already in view: unchanged. Out of view: the stop centred.
    expect(scrollLeftFor(2, 800, 0, 14)).toBe(0);
    expect(scrollLeftFor(9, 800, 0, 14)).toBe(9 * 96 - (800 - 96) / 2);
    expect(scrollLeftFor(13, 800, 0, 14)).toBe(14 * 96 - 800);
    expect(scrollLeftFor(-1, 800, 40, 14)).toBe(40);
  });
});

describe("acceptance: a failed stop is solid red everywhere, no bird, stops to come solid grey", () => {
  it("red in every size, with the soft ring at full size", () => {
    expect(tones(html({ size: "dots", flight: FAILED }), "pl-dot")).toEqual(["danger", "future"]);
    expect(tones(html({ size: "strip", flight: FAILED }), "pl-seg")).toEqual(["danger", "future"]);
    const full = html({ size: "full", flight: FAILED });
    expect(full).toContain('class="pl-disc pl-t-danger pl-cur"');
    expect(cssRule(CSS, ".pl-disc.pl-cur")).toContain("box-shadow: 0 0 0 var(--pl-halo) color-mix(in srgb, var(--pl-c) 25%, transparent)");
    expect(cssRule(CSS, ".pl")).toContain("--pl-halo: 4px");
  });

  it("the colours are the three state colours, the text colour and --border", () => {
    expect(cssRule(CSS, ".pl-t-done")).toContain("--pl-c: var(--done)");
    expect(cssRule(CSS, ".pl-t-working")).toContain("--pl-c: var(--text)");
    expect(cssRule(CSS, ".pl-t-attn")).toContain("--pl-c: var(--attn)");
    expect(cssRule(CSS, ".pl-t-danger")).toContain("--pl-c: var(--danger)");
    expect(cssRule(CSS, ".pl-t-future")).toContain("--pl-c: var(--border)");
  });

  it("solid only: dots, segments and circles are filled, never ringed, outlined or bolder", () => {
    for (const sel of [".pl-dot", ".pl-seg", ".pl-disc"]) {
      const r = cssRule(CSS, sel);
      expect(r, sel).toMatch(/background: var\(--pl-(c|mark, var\(--pl-c\))\)/);
      expect(r, sel).not.toMatch(/border:|outline|inset|transparent/);
    }
    // The current stop is no bigger than the rest.
    expect(cssRule(CSS, ".pl-dot.pl-cur") + cssRule(CSS, ".pl-seg.pl-cur")).toBe("");
    expect(cssRule(CSS, ".pl-disc.pl-cur")).not.toMatch(/width|height|border|inset/);
    expect(cssRule(CSS, ".pl")).toContain("--pl-dot: 5px");
    expect(cssRule(CSS, ".pl")).toContain("--pl-dot-gap: 3px");
    expect(cssRule(CSS, ".pl")).toContain("--pl-seg-h: 6px");
    expect(cssRule(CSS, ".pl")).toContain("--pl-disc: 28px");
  });

  it("no bird at any size, for any sample", () => {
    for (const { flight } of SAMPLES)
      for (const size of ["dots", "strip", "full"] as const) {
        const m = html({ size, flight });
        expect(m).not.toContain('data-icon="bird"');
        expect(m.toLowerCase()).not.toContain("bird");
      }
    expect(CSS.toLowerCase()).not.toContain("bird");
  });
});

describe("acceptance: no size prints a running time", () => {
  it("a stop four minutes in: no '4 min', '4m' or '(4m)' in any size", () => {
    const now = Date.now() / 1000;
    const f = sampleFlight(
      "Ship it",
      [
        { kind: "command", title: "Run the tests" },
        { kind: "ship", title: "Push" },
      ],
      0,
      "running",
      { 0: { state: "running", since: now - 240, note: "", detail: {}, rounds: 0 } }
    );
    for (const size of ["dots", "strip", "full"] as const) {
      // The markup whole: the words and the tooltips both.
      const m = html({ size, flight: f });
      expect(m, size).not.toMatch(/\b\d+\s*(min|m|s|h)\b/);
      expect(m, size).toContain("Step 1 of 2");
    }
  });
});

describe("the sizes", () => {
  it("dots: at most nine, the rest folded into +n, the current stop kept in view", () => {
    const line = routeLineOfFlight(LONG);
    expect(dotsWindow(line)).toEqual({ start: 3, end: 12, before: 3, after: 2 });
    const m = html({ size: "dots", flight: LONG });
    expect(tones(m, "pl-dot")).toHaveLength(9);
    expect(m).toMatch(/^.*?pl-more">\+3<.*pl-dot.*pl-more">\+2</);
    expect(m).toContain("pl-cur");
    expect(dotsWindow(routeLineOfFlight(FIVE_STOP))).toEqual({ start: 0, end: 5, before: 0, after: 0 });
  });

  it("strip: the route chip, one segment per stop, 'Step 2 of 5 · Run the tests'", () => {
    const m = html({ size: "strip", flight: TWO_STOP, chip: createElement("b", { className: "chip-x" }, "⋯ Test and settle ▾") });
    expect(m).toContain('class="chip-x"');
    expect(m).toContain("Step 2 of 2 · Let CI settle");
    expect(tones(m, "pl-seg")).toEqual(["done", "working"]);
  });

  it("full: glyphs in the circles (✓ when done), names under each, the halt badge, ↺ ×3, a group's count, stacked parallel stops", () => {
    const ship = html({ size: "full", flight: SHIP_IT_AT_5 });
    expect((ship.match(/data-icon="check"/g) || []).length).toBe(4);
    expect(ship).toContain('data-icon="stop-checks"');
    expect(ship).toContain('class="pl-name">Wait for green CI<');
    expect(ship).toContain('class="pl-status">5 of 7 green<');
    expect(html({ size: "full", flight: NEEDS_YOU })).toContain("pl-badge-halt");
    const shapes = html({ size: "full", flight: SHAPES });
    expect(shapes).toContain("↺ ×3");
    expect(shapes).toMatch(/pl-badge-count[^>]*>3</);
    const lint = shapes.indexOf('title="Lint"');
    const types = shapes.indexOf('title="Types"');
    expect(lint).toBeGreaterThan(0);
    expect(types).toBeGreaterThan(lint);
    expect(shapes.slice(lint, types)).not.toContain("<li");
  });

  it("the sentence above the line leads with the route's chip", () => {
    const m = html({ size: "full", flight: FIVE_STOP });
    expect(m).toMatch(/class="pl-head"><span class="pl-chip">Publish the guide<\/span>/);
    expect(m).toContain("Step 3 of 5 · Let the preview deploy");
    expect(m).toContain("then it asks you");
  });

  it("'Open on the canvas' only for a route too complex for a line", () => {
    expect(html({ size: "full", flight: COMPLEX })).toContain("Open on the canvas");
    expect(html({ size: "full", flight: SHAPES })).not.toContain("Open on the canvas");
  });

  it("the card slot sits above the line, never below", () => {
    const card = createElement("div", { className: "the-card" }, "Please fix it");
    for (const size of ["strip", "full"] as const) {
      const m = html({ size, flight: FAILED, cardSlot: card });
      const at = m.indexOf("the-card");
      expect(at, size).toBeGreaterThan(0);
      expect(at, size).toBeLessThan(m.indexOf(size === "full" ? "pl-track" : "pl-segs"));
    }
  });

  it("nothing to draw: no line", () => {
    expect(html({ size: "full" })).toBe("");
    expect(html({ size: "dots", plan: { name: "Empty", steps: [] } })).toBe("");
  });
});

describe("the stop popover", () => {
  const noop = () => {};
  const acts = { onRunAgain: noop, onSkip: noop, onJump: noop };
  const words = (m: string) => [...m.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((x) => x[1].replace(/<[^>]+>/g, "").trim());

  it("the current or a failed stop: Run it again · Skip this stop · Jump here", () => {
    const failed = routeLineOfFlight(FAILED).stops[0];
    const m = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop: failed, at: { x: 0, y: 0 }, onClose: noop, ...acts }));
    expect(words(m)).toEqual(["Run it again", "Skip this stop", "Jump here"]);
    expect(m).toContain('role="dialog"');
    expect(m).toContain("2 of 43 failed");
    expect(m).toContain('class="pl-pop-out">FAIL src/App.test.tsx: 2 failed, 41 passed<');
  });

  it("a stop to come or done: its details, no actions", () => {
    for (const stop of [routeLineOfFlight(FAILED).stops[1], routeLineOfFlight(SHIP_IT_AT_5).stops[0]]) {
      const m = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop, at: { x: 0, y: 0 }, onClose: noop, ...acts }));
      expect(words(m)).toEqual([]);
      expect(m).toContain(stop.title);
    }
  });
});

describe("a stop's popover stays in the window (judge 6 daily 11)", () => {
  const view = { w: 1440, h: 900 };
  const size = { w: 280, h: 200 };
  it("goes below the stop when it fits", async () => {
    const { popPlace } = await import("../components/routes/ProgressLine");
    expect(popPlace({ x: 500, y: 300, top: 270 }, size, view)).toEqual({ left: 360, top: 308, maxH: 584 });
  });
  it("goes above a stop low in the window instead of hanging off the bottom", async () => {
    const { popPlace } = await import("../components/routes/ProgressLine");
    const p = popPlace({ x: 548, y: 790, top: 720 }, size, view);
    expect(p.top).toBe(720 - 8 - 200);
    expect(p.top + size.h).toBeLessThanOrEqual(view.h - 8);
  });
  it("keeps 8 px inside both sides", async () => {
    const { popPlace } = await import("../components/routes/ProgressLine");
    expect(popPlace({ x: 20, y: 300 }, size, view).left).toBe(8);
    expect(popPlace({ x: 1430, y: 300 }, size, view).left).toBe(1440 - 280 - 8);
    // At 390 px wide a 280 px card still fits whole.
    const narrow = popPlace({ x: 380, y: 300 }, size, { w: 390, h: 844 });
    expect(narrow.left + size.w).toBeLessThanOrEqual(390 - 8);
  });
  it("taller than either side: the roomier side, scrolling inside", async () => {
    const { popPlace } = await import("../components/routes/ProgressLine");
    const p = popPlace({ x: 500, y: 700, top: 680 }, { w: 280, h: 1000 }, view);
    expect(p).toEqual({ left: 360, top: 8, maxH: 680 - 16 });
  });
  it("the popover is placed by popPlace and scrolls when taller than its room", () => {
    const src = code("components/routes/ProgressLine.tsx");
    expect(src).toContain("setPlace(popPlace(at, { w: r.width || 280, h: el.scrollHeight || r.height }, { w: window.innerWidth, h: window.innerHeight }));");
    expect(cssRule(css("components/routes/progressLine.css"), ".pl-pop")).toContain("overflow-y: auto");
  });
});

describe("a stop still to come can be seen (judge 9, finding 9)", () => {
  it("a dot or a strip segment to come is --route-future, a full line's circle keeps --border with its icon", () => {
    const future = cssRule(CSS, ".pl-t-future");
    expect(future).toContain("--pl-mark: var(--route-future);");
    expect(future).toContain("--pl-c: var(--border);");
    expect(cssRule(CSS, ".pl-dot")).toContain("background: var(--pl-mark, var(--pl-c));");
    expect(cssRule(CSS, ".pl-seg")).toContain("background: var(--pl-mark, var(--pl-c));");
    expect(cssRule(CSS, ".pl-disc")).toContain("background: var(--pl-c);");
    // one token for both themes, measured by scripts/qa/contrast.py at 3:1
    expect(css("styles/tokens.css")).toContain("--route-future: color-mix(in srgb, var(--muted) 85%, var(--bg));");
    // the legend draws the same dot
    expect(code("components/help/AboutPage.tsx")).toContain('<i className={"pl-dot pl-t-" + t.tone} aria-hidden="true" />');
  });
});
