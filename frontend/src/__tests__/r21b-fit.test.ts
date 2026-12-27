/** Round 21b "fit": the judge's pass-2 findings 1, 2, 6 and 8 (ux-lab
 * round21/JUDGE-R21-3.md). */
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import { code, css, cssRule } from "./sourceText";

import { LOD_MID, boundsOf, fitCamera, firstFit, type Rect } from "../lib/skyLayout";
import { FIT_MIN_Z, legibleFit } from "../components/flights/glance";
import { OffscreenHints, edgeChips, type MinimapRect } from "../components/flights/Minimap";
import { CARD_PAD, cardCamera, phoneRouteZoom, scrollToShow } from "../lib/skyCamera";

const sky = code("components/flights/SkyView.tsx");

/** Whether every rect is wholly inside a vw × vh window under camera c. */
const allOnScreen = (rects: Rect[], c: { x: number; y: number; z: number }, vw: number, vh: number) =>
  rects.every((r) => r.x * c.z + c.x >= -0.5 && r.y * c.z + c.y >= -0.5 && (r.x + r.w) * c.z + c.x <= vw + 0.5 && (r.y + r.h) * c.z + c.y <= vh + 0.5);

describe("finding 1: 0, Shift+1, the zoom menu's Fit all and the Fit button are ONE fit", () => {
  // The judge's 12-session sky: routes in a tall stack, a note above them.
  const rects: Rect[] = [
    { x: 40, y: -120, w: 200, h: 160 },
    { x: 300, y: 0, w: 1400, h: 300 },
    { x: 300, y: 340, w: 1400, h: 420 },
    { x: 300, y: 800, w: 1400, h: 400 },
    { x: 300, y: 1240, w: 1400, h: 380 },
  ];
  const VW = 1143;
  const VH = 780;

  it("the bare fit holds everything; the legible first picture would not", () => {
    const b = boundsOf(rects);
    expect(allOnScreen(rects, fitCamera(b, VW, VH, 1), VW, VH)).toBe(true);
    expect(allOnScreen(rects, firstFit(b, VW, VH, 1), VW, VH)).toBe(false);
  });

  it("M8: Fit all stops at the legible floor (titles ≥ 11 px) and scrolls from the top-left; above it, it is the bare fit", () => {
    // Judge finding 5: the floor is where the glance counter-scale caps
    // (--sky-g ≤ 1.6), under the mid level's 62 %: down to it a stop's name
    // reads as it does at 62 %, so Fit shows more without a smaller label.
    expect(FIT_MIN_Z).toBe(0.9 / 1.6);
    expect(FIT_MIN_Z).toBeLessThan(LOD_MID);
    const named = (z: number) => 12.5 * Math.min(1.6, Math.max(1, 0.9 / z)) * z;
    expect(named(FIT_MIN_Z)).toBeCloseTo(named(LOD_MID), 6);
    expect(cssRule(css("components/flights/SkyChain.css"), ".skl[data-glance]")).toContain("--sky-g: clamp(1, calc(0.9 / var(--sky-z, 1)), 1.6);");
    const b = boundsOf(rects)!;
    // Too tall for the floor: the floor, the bounds' top-left at the pad.
    const cam = legibleFit(b, VW, VH, 1, 56);
    expect(fitCamera(b, VW, VH, 1, 56).z).toBeLessThan(FIT_MIN_Z);
    expect(cam.z).toBe(FIT_MIN_Z);
    expect(b.x * cam.z + cam.x).toBeCloseTo(b.w * cam.z + 112 <= VW ? (VW - b.w * cam.z) / 2 : 56);
    expect(b.y * cam.z + cam.y).toBeCloseTo(56);
    // A stop title (12.5 px at 1) counter-scaled by --sky-g reads ≥ 11 px there.
    expect(12.5 * Math.max(1, 0.9 / cam.z) * cam.z).toBeGreaterThanOrEqual(11);
    // Room enough: the bare fit, unchanged.
    const small = { x: 0, y: 0, w: 600, h: 300 };
    expect(legibleFit(small, VW, VH)).toEqual(fitCamera(small, VW, VH));
    expect(legibleFit(null, VW, VH)).toEqual(fitCamera(null, VW, VH));
  });

  it("judge finding 5, then judge 2 D11: every Fit flows the lines on an automatic spot again first (not only under the floor)", () => {
    const fit = sky.match(/const fitAll = useCallback\(\(instant = false, flow = true\) => \{[\s\S]*?\n {2}\}, \[/)![0];
    expect(fit).toContain("const b = boundsOf(everyRect());");
    // In the room an open drawer leaves (judge 2 D11).
    expect(fit).toContain("const w = vp.w - coverRef.current;");
    expect(fit).toContain('if (flow && !tidyFit.current && mode !== "one" && Object.keys(autoPos).length) {');
    // Only the automatic spots go (pinned lines and open windows stay), and
    // the fit follows once the lines have their new spots — once.
    expect(fit).toContain("setAutoPos({});\n      armFit();\n      return;");
    expect(fit).not.toContain("tidySkyLayout");
    expect(fit).not.toContain("closeSkyWindows");
    expect(fit).toContain("tidyFit.current = false;");
    // Where the route is never widens its card: it fills the room left.
    expect(cssRule(css("components/flights/SkyLine.css"), ".skl-chainline > .skl-bar.skl-label .skl-where:not(.skl-clock)")).toMatch(/flex: 1 1 0;\s*width: 0;/);
  });

  it("fitAll is legibleFit over every line, the lane, the right column and the notes — no `whole` flag", () => {
    const fit = sky.match(/const fitAll = useCallback\(\(instant = false, flow = true\) => \{[\s\S]*?\n {2}\}, \[/);
    expect(fit).not.toBeNull();
    expect(fit![0]).toContain("const maxZ = mode === \"one\" ? 1.5 : 1;");
    expect(fit![0]).toContain("const c = legibleFit(b, w, vp.h, maxZ);");
    expect(fit![0]).toContain("goTo(c, instant);");
    expect(fit![0]).not.toContain("firstFit");
    // One call with arguments: the first picture's (at once, no second flow).
    expect(sky.match(/fitAll\((true|false)/g)).toEqual(["fitAll(true"]);
    expect(sky).toContain("useCallback(() => fitAll(true, false), [fitAll])");
    const every = sky.match(/const everyRect = useCallback\(\(\): Rect\[\] => \{[\s\S]*?\n {2}\}, \[/);
    expect(every).not.toBeNull();
    expect(every![0]).toContain('if (o.def.kind === "note") rects.push({ ...posOf(o.key), ...objectBox(o) });');
  });

  it("every way in calls the same fitAll() — the key 0, Shift+1, the zoom menu and the Fit button", () => {
    expect(sky).toMatch(/e\.shiftKey && \(digit\("1"\) \|\| k === "!"\)\) \{\s*handled\(\);\s*fitAll\(\);/);
    expect(sky).toMatch(/k === "0"\) \{\s*handled\(\);\s*fitAll\(\);/);
    expect(sky).toContain("onFitAll={() => fitAll()}");
    expect(sky).toMatch(/className="sky-zoom-btn sky-fit"[\s\S]{0,200}onClick=\{\(\) => fitAll\(\)\}/);
  });

  it("the first picture is the same fit as Fit (judge 2 D11), of the spots the Canvas has just given", () => {
    expect(sky).not.toContain("firstFit(");
    expect(sky).toContain("const firstPicture = useCallback(() => fitAll(true, false), [fitAll]);");
    expect(sky).toContain('else if (mode !== "one") firstPicture();');
  });
});

describe("finding 2: the edge chips stack in a gutter inside the visible sky", () => {
  const VIEW = { w: 1000, h: 700 };
  const cam = { x: 0, y: 0, z: 1 };
  const line = (id: string, x: number, y: number, w = 400, needsYou = false): MinimapRect => ({ id, x, y, w, h: 100, kind: "line", label: id, needsYou });

  it("a route at least half on screen gets no chip — needing you or not; mostly off and needing you gets one", () => {
    // 60 % on screen (600 of 1000 px wide inside a 1000 px window from x=400).
    expect(edgeChips([line("pay", 400, 100, 1000, true)], cam, VIEW)).toEqual([]);
    // 40 % on screen.
    expect(edgeChips([line("pay", 600, 100, 1000, true)], cam, VIEW)).toEqual([{ id: "pay", edge: "right", needs: true }]);
    // Mostly off, but it doesn't need you: no chip (only wholly-off routes get a plain one).
    expect(edgeChips([line("idle", 600, 100, 1000)], cam, VIEW)).toEqual([]);
    expect(edgeChips([line("idle", 1100, 100)], cam, VIEW)).toEqual([{ id: "idle", edge: "right", needs: false }]);
  });

  it("each edge's stack puts the ones that need you first, then the rest along the edge; the cap keeps them", () => {
    const rects = [line("b", 1100, 500), line("a", 1100, 100), line("pay", 1100, 600, 400, true), line("down", 300, 900)];
    expect(edgeChips(rects, cam, VIEW).map((c) => c.edge + ":" + c.id)).toEqual(["right:pay", "right:a", "right:b", "bottom:down"]);
    const many = [...Array.from({ length: 10 }, (_, i) => line("x" + i, 1100 + i * 10, 100)), line("far-pay", 9000, 100, 400, true)];
    const kept = edgeChips(many, cam, VIEW, 8);
    expect(kept).toHaveLength(8);
    expect(kept[0]).toMatchObject({ id: "far-pay", needs: true });
  });

  it("an open drawer over the sky narrows what is visible: a route under it gets its chip", () => {
    const rects = [line("under", 750, 100, 200, true)];
    expect(edgeChips(rects, cam, VIEW)).toEqual([]);
    expect(edgeChips(rects, cam, { w: 700, h: 700 })).toEqual([{ id: "under", edge: "right", needs: true }]);
    const html = renderToStaticMarkup(createElement(OffscreenHints, { rects, cam, viewport: VIEW, inset: { right: 300 }, onJump: () => {} }));
    expect(html).toContain('data-id="under"');
    // M9: the row lives in the band under the sky, never placed over it.
    expect(html).not.toMatch(/class="sky-offscreen"[^>]*style=/);
  });

  it("OffscreenHints draws one flat row: the ones that need you first, then the rest, each name with its chip, no coordinates", () => {
    const rects = [line("b", 1100, 500), { ...line("pay", 1100, 600, 400, true), chip: { label: "Your step", tone: "attention" as const } }, line("down", 300, 900)];
    const html = renderToStaticMarkup(createElement(OffscreenHints, { rects, cam, viewport: VIEW, onJump: () => {} }));
    const at = (id: string) => html.indexOf('data-id="' + id + '"');
    expect(at("pay")).toBeGreaterThan(-1);
    expect(at("pay")).toBeLessThan(at("b"));
    expect(at("b")).toBeLessThan(at("down"));
    // Judge pass 2 m7: the pill says the session's name with its chip — no
    // "Needs you" repeated on every pill, no → ↓ arrows; the way is words.
    expect(html).not.toContain("Needs you");
    expect(html).not.toContain("sky-offscreen-arrow");
    expect(html).toMatch(/data-id="pay"[^>]*>(?:(?!<\/button>).)*<span class="mf-chip mf-chip-sm mf-tone-attention">Your step<\/span>/);
    expect(html).toContain('title="Go to down (below)"');
    expect(html).not.toContain("sky-offscreen-gutter");
    expect(html).not.toMatch(/sky-offscreen-chip[^>]*style="[^"]*(left|top|right|bottom):/);
  });

  it("Minimap.css: one row, chips 4 px apart in flow; a chip that does not fit wraps out of sight whole", () => {
    const text = css("components/flights/Minimap.css");
    const row = cssRule(text, ".sky-offscreen");
    expect(row).toMatch(/display:\s*flex/);
    expect(row).toMatch(/gap:\s*4px/);
    expect(row).toMatch(/flex-wrap:\s*wrap/);
    expect(row).toMatch(/height:\s*24px/);
    expect(row).toMatch(/overflow:\s*hidden/);
    expect(text).not.toMatch(/sky-offscreen-chip\.edge-(left|right|top|bottom)\s*\{[^}]*transform/);
  });
});

describe("finding 6 (brief 3): Enter zooms to at least 100 % centred on the open card; Esc goes back", () => {
  it("from the route's 75 % fit: 100 %, the card's centre at the window's centre", () => {
    const c = { x: 60, y: 300, z: 0.75 };
    // The judge's card: 541 × 368 at 75 % (viewport px).
    const r = { x: 60, y: 331, w: 541, h: 368 };
    const to = cardCamera(c, r, 1143, 780);
    expect(to.z).toBe(1);
    // The card's plane centre lands on the window's centre.
    const px = (r.x + r.w / 2 - c.x) / c.z;
    const py = (r.y + r.h / 2 - c.y) / c.z;
    expect(px * to.z + to.x).toBeCloseTo(1143 / 2, 6);
    expect(py * to.z + to.y).toBeCloseTo(780 / 2, 6);
  });

  it("already closer than 100 %: the zoom stays; a card bigger than the window starts top-left, CARD_PAD in", () => {
    expect(cardCamera({ x: 0, y: 0, z: 1.4 }, { x: 100, y: 100, w: 400, h: 300 }, 1143, 780).z).toBe(1.4);
    const big = cardCamera({ x: 0, y: 0, z: 0.5 }, { x: 200, y: 100, w: 700, h: 500 }, 1143, 780);
    expect(big.z).toBe(1);
    expect((200 / 0.5) * big.z + big.x).toBeCloseTo(CARD_PAD, 6);
    expect((100 / 0.5) * big.z + big.y).toBeCloseTo(CARD_PAD, 6);
  });

  it("the sky wires it: Enter keeps the camera it leaves and glides by cardCamera; Esc (focused or This session) closes and restores", () => {
    expect(sky).toMatch(/beforeEnter\.current = \{ id, cam: camRef\.current \};/);
    expect(sky).toContain("goToRef.current(cardCamera(camRef.current, { x: c.left - v.left, y: c.top - v.top, w: c.width, h: c.height }, v.width, v.height));");
    expect(sky).toMatch(/k === "Escape" && \(focusLine \|\| oneLine\) && layout\[focusLine \|\| oneLine\]\?\.open\) \{\s*handled\(\);\s*const id = focusLine \|\| oneLine;\s*onLayout\(id, \{ open: false \}\);\s*restoreAfterEnter\(id\);/);
    expect(sky).toMatch(/if \(mode === "one"\) autoFit\.current = true;\s*else goTo\(was\.cam\);/);
  });
});

describe("finding 8 (brief 4): the phone — New session clear of the Stops tab, the needs-you stop whole", () => {
  it("phoneRouteZoom fits a route to the width, 100 % at most, the route fit's floor at least", () => {
    expect(phoneRouteZoom(300, 370)).toBe(1);
    expect(phoneRouteZoom(500, 370)).toBeCloseTo(0.74, 6);
    expect(phoneRouteZoom(794, 370)).toBe(0.6);
    expect(phoneRouteZoom(794, 370, 0.4)).toBeCloseTo(370 / 794, 6);
    expect(phoneRouteZoom(0, 370)).toBe(1);
  });

  it("scrollToShow leaves a whole stop alone, brings a cut one in with room to spare, and a too-wide one starts at its left", () => {
    expect(scrollToShow(0, 370, 200, 293)).toBe(0);
    // The judge's halted stop at 0.6: 286..379 in a 370 px scroller.
    expect(scrollToShow(0, 370, 286, 379)).toBe(379 + 12 - 370);
    expect(scrollToShow(300, 370, 100, 200)).toBe(88);
    expect(scrollToShow(0, 370, 500, 1000)).toBe(488);
  });

  it("the narrow This session wraps each route in a sideways scroller whose inner zoom is the fit; the stop that needs you is found by its state", () => {
    expect(sky).toContain('const phoneOne = narrow && mode === "one";');
    expect(sky).toMatch(/<div className="sky-list" ref=\{phoneList\}>/);
    expect(sky).toMatch(/<div key=\{l\.id\} className="sky-phone-fit" data-fit=\{l\.id\}>\s*<div className="sky-phone-fit-in" style=\{phoneFit\[l\.id\] && phoneFit\[l\.id\] !== 1 \? \{ zoom: phoneFit\[l\.id\] \} : undefined\}>/);
    expect(sky).toContain("next[id] = phoneRouteZoom(inner.getBoundingClientRect().width / z0, outer.clientWidth, ROUTE_FIT_MIN);");
    expect(sky).toContain('inner.querySelector(".sky-node-stop.st-perched, .sky-node-stop.st-halted, .sky-node-stop.st-failed, .sky-node-stop.st-waiting_you")');
    expect(sky).toContain("outer.scrollLeft = scrollToShow(outer.scrollLeft, outer.clientWidth, left, left + r.width);");
  });

  it("Sky.css: the list keeps clear of the tab, the empty card keeps a shelf's height below it, the route scrolls on its own", () => {
    const text = css("components/flights/Sky.css");
    const shelf = css("components/flights/StopShelf.css");
    // The tab rides 25 px over the shelf's top edge.
    expect(cssRule(shelf, ".sky-shelf-tabs")).toMatch(/top:\s*-25px/);
    expect(cssRule(text, ".sky-narrow .sky-list")).toMatch(/padding-bottom:\s*16px/);
    const room = cssRule(text, ".sky-narrow .sky-list > .sky-empty-plain");
    expect(room).toMatch(/margin-bottom:\s*52px/);
    expect(cssRule(text, ".sky-narrow .sky-list > .sky-empty-card")).toBe(room);
    expect(cssRule(text, ".sky-phone-fit")).toMatch(/overflow-x:\s*auto/);
    expect(cssRule(text, ".sky-phone-fit-in")).toMatch(/width:\s*max-content/);
  });
});
