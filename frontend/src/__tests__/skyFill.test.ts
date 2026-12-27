/** Tidy fills the screen (docs/flights.md "As built: Tidy fills the screen"):
 * `fillWidth` picks the wrap width whose layout a fit shows largest — wide
 * rows on a landscape window, a tall column on a portrait one, rows the
 * window holds at the floor for a fleet too big for it — and Tidy (and Fit)
 * end on the whole fit. */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { FIT_PAD, INTAKE_KEY, LINES_LEFT, SKY_MARGIN, assignSpots, boundsOf, fillWidth, type LineBox, type PlacedLine } from "../lib/skyLayout";

const MIN = LINES_LEFT + 900;
const area = (width = MIN) => ({ width, left: SKY_MARGIN, top: SKY_MARGIN });
const chains = (n: number, w = 900, h = 200): LineBox[] => Array.from({ length: n }, (_, i) => ({ id: `s${i}`, w, h }));
const lane: LineBox = { id: INTAKE_KEY, w: 240, h: 600 };

/** The bounds a fit sees for these items placed at `width` (the lane flat). */
function boundsAt(items: LineBox[], width: number) {
  const spots = assignSpots([], items, area(width));
  return boundsOf(items.map((l) => ({ ...spots[l.id], w: l.w, h: l.id === INTAKE_KEY ? 1 : l.h })))!;
}
const zoomOf = (b: { w: number; h: number }, vw: number, vh: number) => Math.min(1, (vw - 2 * FIT_PAD) / b.w, (vh - 2 * FIT_PAD) / b.h);

describe("fillWidth", () => {
  const twelve = [lane, ...chains(12)];

  it("a landscape window gets wider rows: a fit shows them larger, closer to its shape", () => {
    const w = fillWidth([], twelve, area(), 1920, 1080, { flat: [INTAKE_KEY] });
    expect(w).toBeGreaterThan(MIN);
    const wide = boundsAt(twelve, w);
    const tall = boundsAt(twelve, MIN);
    expect(zoomOf(wide, 1920, 1080)).toBeGreaterThan(zoomOf(tall, 1920, 1080));
    const want = 16 / 9;
    expect(Math.abs(Math.log(wide.w / wide.h / want))).toBeLessThan(Math.abs(Math.log(tall.w / tall.h / want)));
  });

  it("a portrait window gets whatever a fit shows largest (judge 2 D11: no 10 % bar a wider layout must clear)", () => {
    for (const [vw, vh, min] of [
      [1080, 1920, MIN],
      [1440, 2560, 1440],
    ]) {
      const w = fillWidth([], twelve, area(min), vw, vh, { flat: [INTAKE_KEY] });
      expect(zoomOf(boundsAt(twelve, w), vw, vh)).toBeGreaterThanOrEqual(zoomOf(boundsAt(twelve, min), vw, vh) - 1e-9);
    }
    // The 1080 × 1920 case: two columns show the chains 8 % larger than the
    // tall column under the lane, which the old 10 % bar kept.
    const w = fillWidth([], twelve, area(), 1080, 1920, { flat: [INTAKE_KEY] });
    expect(w).toBeGreaterThan(MIN);
    expect(zoomOf(boundsAt(twelve, w), 1080, 1920)).toBeGreaterThan(zoomOf(boundsAt(twelve, MIN), 1080, 1920) * 1.05);
  });

  it("a few small lines that already fit at full size: a tie, so the window's own width", () => {
    expect(fillWidth([], [lane, ...chains(2, 300, 80)], area(), 1920, 1080, { flat: [INTAKE_KEY] })).toBe(MIN);
  });

  it("never narrower than the widest line, and never a smaller fit than the window's own width gives", () => {
    for (const [vw, vh] of [
      [1920, 1080],
      [3840, 1080],
      [800, 2400],
      [400, 300],
    ])
      for (const n of [1, 3, 12, 40]) {
        const items = [lane, ...chains(n)];
        const w = fillWidth([], items, area(), vw, vh, { flat: [INTAKE_KEY] });
        expect(w).toBeGreaterThanOrEqual(SKY_MARGIN + 900);
        expect(zoomOf(boundsAt(items, w), vw, vh)).toBeGreaterThanOrEqual(zoomOf(boundsAt(items, MIN), vw, vh) - 1e-9);
      }
  });

  it("a fleet that does not fit even at the floor: rows as wide as the window holds there, the rest below", () => {
    const many = [lane, ...chains(40, 500, 240)];
    const w = fillWidth([], many, area(), 1180, 720, { flat: [INTAKE_KEY], floor: 0.5625 });
    const b = boundsAt(many, w);
    expect(b.w * 0.5625).toBeLessThanOrEqual(1180 - 2 * FIT_PAD);
    // Without the floor the best is wider than the window holds at 56 %.
    const free = boundsAt(many, fillWidth([], many, area(), 1180, 720, { flat: [INTAKE_KEY] }));
    expect(free.w * 0.5625).toBeGreaterThan(1180 - 2 * FIT_PAD);
  });

  it("nothing to place, or no window yet: the minimum", () => {
    const placed: PlacedLine[] = chains(4).map((l, i) => ({ ...l, x: LINES_LEFT, y: SKY_MARGIN + i * 300 }));
    expect(fillWidth(placed, chains(4), area(), 1920, 1080)).toBe(MIN);
    expect(fillWidth([], twelve, area(), 0, 0)).toBe(MIN);
  });

  it("the right column's width counts: a wide one keeps the rows narrower", () => {
    const right: LineBox[] = [{ id: "landing", w: 1600, h: 240 }];
    const plain = fillWidth([], twelve, area(), 1920, 1080, { flat: [INTAKE_KEY] });
    const withCol = fillWidth([], twelve, area(), 1920, 1080, { flat: [INTAKE_KEY], right });
    expect(withCol).toBeLessThanOrEqual(plain);
  });
});

describe("the sky view uses it", () => {
  const sky = code("components/flights/SkyView.tsx");

  it("placement wraps at fillWidth's width, and the memo reruns on the window's height", () => {
    expect(sky).toContain("area.width = fillWidth(existing, newcomers, area, vp.w - coverRef.current, vp.h, { flat: [INTAKE_KEY, PALETTE_KEY], right: rightItems, floor: FIT_MIN_Z });");
    expect(sky).toMatch(/return \{ place, fresh \};\s*\}, \[[^\]]*\bvp\.h\b[^\]]*\]\);/);
  });

  it("Tidy arms a whole fit that fires once every shown line has its spot; Tidy these doesn't", () => {
    expect(sky).toMatch(/const armFit = useCallback\(\(\) => \{\s*tidyFit\.current = true;/);
    expect(sky.match(/const tidy = \(\) => \{[\s\S]*?\n {2}\};/)?.[0]).toContain("armFit();");
    // Once: fitAll itself disarms before it fits.
    expect(sky).toMatch(/if \(!tidyFit\.current\) return;[\s\S]*?\n {4}fitAll\(\);/);
    expect(sky.match(/const fitAll = useCallback\([\s\S]*?\n {2}\}, \[/)?.[0]).toMatch(/tidyFit\.current = false;\s*if \(!flow\) opening\.current = performance\.now\(\) \+ OPENING_MS;\s*fitBounds\.current = b;\s*const maxZ = [^;]*;\s*const c = legibleFit\([\s\S]*?goTo\(c, instant\);/);
    const these = sky.match(/const tidyThese = \(ids: string\[\]\) => \{[\s\S]*?\n {2}\};/);
    expect(these).not.toBeNull();
    expect(these![0]).not.toMatch(/tidyFit|armFit/);
  });
});
