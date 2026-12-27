/** Judge 2 D11: Fit on the Canvas shows every route, with nothing under the
 * panels, down to a readable minimum; below that it says "17 sessions, 12
 * shown" with a way to see the rest. The note counts routes: a lead's line
 * draws its workers inside it. */
import { describe, expect, it } from "vitest";
import { code, css } from "./sourceText";
import { atFit, FIT_MIN_Z, legibleFit, lineShown, SHOWN_HEAD, shortNote, shownCount } from "../components/flights/glance";
import { boundsOf, fitCamera, type Rect } from "../lib/skyLayout";

const VW = 1180;
const VH = 720;
/** 17 lines of 520 × 220 in rows of five: wider than a 1180 × 720 window at
 * the legible floor, so the fourth column is cut at its right edge and the
 * fifth is off it. */
const LINES: Rect[] = Array.from({ length: 17 }, (_, i) => ({ x: (i % 5) * 560, y: Math.floor(i / 5) * 260, w: 520, h: 220 }));

describe("Fit with more than reads well", () => {
  it("counts the lines whole on screen (a cut one is not shown)", () => {
    const cam = legibleFit(boundsOf(LINES), VW, VH, 1);
    expect(cam.z).toBe(FIT_MIN_Z);
    const shown = shownCount(LINES, cam, VW, VH);
    // Three whole columns of the four rows: 3 + 3 + 3 + 2.
    expect(shown).toBe(11);
    expect(shortNote(17, shown)).toBe("17 routes, 11 shown");
    // The way to see the rest: a fit with no floor shows every one.
    const all = fitCamera(boundsOf(LINES), VW, VH, 1);
    expect(shownCount(LINES, all, VW, VH)).toBe(17);
    expect(shortNote(17, 17)).toBe("");
  });

  it("a line counts by its head, so a route wider than the window still counts once its start is on screen", () => {
    const wide: Rect[] = [{ x: 0, y: 0, w: 4000, h: 200 }];
    expect(shownCount(wide, { x: 10, y: 10, z: 1 }, VW, VH)).toBe(1);
    expect(shownCount(wide, { x: -10, y: 10, z: 1 }, VW, VH)).toBe(0);
    expect(SHOWN_HEAD.w).toBeLessThan(VW);
  });

  it("a route that would fit but is cut at the band is not shown (the orchestrator at 1024 × 768: no note while it was cut)", () => {
    // 495 tall, its top at 400 of a 720 window: its head is on screen, its
    // workers are under the band.
    const tall: Rect[] = [{ x: 0, y: 400, w: 512, h: 495 }];
    expect(shownCount(tall, { x: 10, y: 0, z: 1 }, VW, VH)).toBe(0);
    expect(shownCount(tall, { x: 10, y: -200, z: 1 }, VW, VH)).toBe(1);
  });

  it("an open drawer's width is left out of the fit, and the note sits in the band with Show all", () => {
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toContain("coverRef.current = cover;");
    expect(sky).toContain("const w = vp.w - coverRef.current;");
    expect(sky).toContain("const short = c.z > fitCamera(b, w, vp.h, maxZ).z + 1e-9;");
    expect(sky).toContain("setFitShortZ(short ? c.z : null);");
    const band = sky.slice(sky.indexOf('<div className="sky-band">'), sky.indexOf("<OffscreenHints"));
    expect(band).toContain('<span className="sky-fit-short" role="status">');
    expect(band).toContain("onClick={fitEverything}");
    expect(band).toContain("Show all");
    expect(sky).toContain("goTo(fitCamera(boundsOf(everyRect()), vp.w - coverRef.current, vp.h, mode === \"one\" ? 1.5 : 1));");
  });
});

describe("a Fit at the floor draws no route cut in half (judge 3, daily)", () => {
  const cam = { x: 0, y: 0, z: 0.5 };
  it("a line is shown whole, or not drawn while the camera stays at the fit", () => {
    expect(lineShown({ x: 0, y: 0, w: 400, h: 200 }, cam, 1000, 800)).toBe(true);
    // The next row starts on screen and ends past the bottom edge: cut.
    expect(lineShown({ x: 0, y: 1500, w: 400, h: 200 }, cam, 1000, 800)).toBe(false);
    // shownCount is the same rule, line by line.
    const rects = [{ x: 0, y: 0, w: 400, h: 200 }, { x: 0, y: 1500, w: 400, h: 200 }];
    expect(shownCount(rects, cam, 1000, 800)).toBe(rects.filter((r) => lineShown(r, cam, 1000, 800)).length);
  });
  it("only at the fit: a pan, a zoom or the ease toward it draws every line", () => {
    expect(atFit(cam, cam)).toBe(true);
    expect(atFit({ ...cam, y: -40 }, cam)).toBe(false);
    expect(atFit({ ...cam, z: 0.6 }, cam)).toBe(false);
    expect(atFit(cam, null)).toBe(false);
  });
  it("the Canvas marks the lines it leaves out, and the stylesheet hides them without a re-flow", () => {
    const view = code("components/flights/SkyView.tsx");
    expect(view).toContain("const cutAtFit = fitShortZ !== null && atFit(cam, shortFitCam.current);");
    expect(view).toContain('data-cut={cutOff(l.id, l.w, l.h) ? "" : undefined}');
    expect(view).toContain("shortFitCam.current = short ? c : null;");
    expect(css("components/flights/Sky.css")).toMatch(/\.sky-line-slot\[data-cut\] \{[^}]*opacity: 0;/);
  });
});
