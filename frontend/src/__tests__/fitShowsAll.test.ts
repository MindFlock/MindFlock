/** Judge 2 D11: Fit on the Canvas shows every route, with nothing under the
 * panels, down to a readable minimum; below that it says "17 sessions, 12
 * shown" with a way to see the rest. The note counts routes: a lead's line
 * draws its workers inside it. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { FIT_MIN_Z, legibleFit, SHOWN_HEAD, shortNote, shownCount } from "../components/flights/glance";
import { boundsOf, fitCamera, type Rect } from "../lib/skyLayout";

const VW = 1180;
const VH = 720;
/** 17 lines of 520 × 220 in rows of five: wider than a 1180 × 720 window at
 * the legible floor, so the fifth column is off its right edge. */
const LINES: Rect[] = Array.from({ length: 17 }, (_, i) => ({ x: (i % 5) * 560, y: Math.floor(i / 5) * 260, w: 520, h: 220 }));

describe("Fit with more than reads well", () => {
  it("counts the lines whose head is on screen", () => {
    const cam = legibleFit(boundsOf(LINES), VW, VH, 1);
    expect(cam.z).toBe(FIT_MIN_Z);
    const shown = shownCount(LINES, cam, VW, VH);
    expect(shown).toBe(14);
    expect(shortNote(17, shown)).toBe("17 routes, 14 shown");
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

  it("an open drawer's width is left out of the fit, and the note sits in the band with Show all", () => {
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toContain("coverRef.current = cover;");
    expect(sky).toContain("const w = vp.w - coverRef.current;");
    expect(sky).toContain("setFitShortZ(c.z > fitCamera(b, w, vp.h, maxZ).z + 1e-9 ? c.z : null);");
    const band = sky.slice(sky.indexOf('<div className="sky-band">'), sky.indexOf("<OffscreenHints"));
    expect(band).toContain('<span className="sky-fit-short" role="status">');
    expect(band).toContain("onClick={fitEverything}");
    expect(band).toContain("Show all");
    expect(sky).toContain("goTo(fitCamera(boundsOf(everyRect()), vp.w - coverRef.current, vp.h, mode === \"one\" ? 1.5 : 1));");
  });
});
