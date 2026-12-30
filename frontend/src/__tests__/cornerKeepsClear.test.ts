/** The corner card never covers what a person is using (CI 631: on a slow
 * runner the card sat on Home's Start, on "One session with all 3 lines" and
 * on the middle of the terminal being clicked into, and the press landed on
 * the card).
 *
 *  - Home is drawn as a pane, but its buttons are buttons: they count as the
 *    page's controls (a terminal pane's lines still do not).
 *  - Home's typing box, its plans and its foot's row are kept clear whether
 *    or not the field has the keyboard (not the field's whole box: under
 *    Home open large it fills the screen).
 *  - A card that stays where it came moves when a control or a field comes
 *    under it (Home's field growing as lines are typed), and the page is
 *    looked at again as the person types and clicks.
 *  - Over the pane with the keyboard, the newer half of its terminal (the
 *    line being typed and what the agent just wrote) is never covered: a
 *    whole card that would reach it folds to its line.
 *  - In its first half second at a new place the card lets a press through
 *    to what is under it; a card that changed in place keeps the "not taken"
 *    sign on its answers. */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const { controlBoxes, keepClearBoxes, newerHalf, coversAny, arrivesAt, cornerSpot } = await import("../components/decisions/CornerCard");

type B = { left: number; top: number; right: number; bottom: number };
const box = (left: number, top: number, right: number, bottom: number): B => ({ left, top, right, bottom });

/** One simple selector (".a", ".a:not(.b)") against an element's own and
 * its ancestors' classes, innermost first. */
function matches(chain: string[][], sel: string): boolean {
  const m = /^\.([\w-]+)(?::not\(\.([\w-]+)\))?$/.exec(sel.trim());
  if (!m) return false;
  return chain.some((cls) => cls.includes(m[1]) && !(m[2] && cls.includes(m[2])));
}

/** A fake element: its box and the classes of it and its ancestors. */
function el(b: B | null, ...chain: string[][]) {
  return {
    getBoundingClientRect: () => (b ? { ...b, width: b.right - b.left, height: b.bottom - b.top } : { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }),
    closest: (sel: string) => (sel.split(",").some((s) => chain.some((_, i) => matches(chain.slice(i), s))) ? {} : null),
  };
}

const doc = (els: ReturnType<typeof el>[]) => ({ querySelectorAll: () => els }) as unknown as Document;

describe("Home's buttons are the page's controls", () => {
  const corner = box(880, 600, 1268, 760);
  it("a button in Home counts; a button in a terminal pane does not", () => {
    const go = el(box(1150, 700, 1260, 730), ["btn"], ["home-field-foot"], ["home-field"], ["pane", "home-pane", "home-over"]);
    const tab = el(box(1000, 650, 1080, 670), ["btn"], ["pane-head"], ["pane"]);
    expect(controlBoxes([corner], doc([go, tab]))).toEqual([box(1150, 700, 1260, 730)]);
  });
});

describe("Home's field is kept clear, typed in or not", () => {
  it("its typing box, its plans and its foot's row", () => {
    const home = ["pane", "home-pane", "home-over"];
    const input = el(box(300, 520, 1270, 600), ["home-input"], ["home-field"], home);
    const plans = el(box(300, 600, 1270, 700), ["home-plans"], ["home-field"], home);
    const foot = el(box(300, 700, 1270, 740), ["home-field-foot"], ["home-field"], home);
    expect(keepClearBoxes(doc([input, plans, foot]))).toEqual([box(300, 520, 1270, 600), box(300, 600, 1270, 700), box(300, 700, 1270, 740)]);
    expect(code("components/decisions/CornerCard.tsx")).toContain('const KEEP_CLEAR = ".home-input, .home-plans, .home-field-foot";');
  });
  it("a field with no size (Home closed) keeps nothing clear", () => {
    expect(keepClearBoxes(doc([el(null, ["home-field-foot"])]))).toEqual([]);
  });
  it("a card that would cover it folds or goes to the top", () => {
    const field = box(300, 520, 1270, 780);
    const whole = { bottom: box(880, 560, 1268, 760), top: box(880, 84, 1268, 284) };
    const line = { bottom: box(880, 720, 1268, 760), top: box(880, 84, 1268, 124) };
    expect(cornerSpot(whole, line, [field], [])).toEqual({ place: "top", fold: false });
  });
});

describe("a card that stays where it came moves when a control comes under it", () => {
  it("coversAny: the card's box over a control or a field", () => {
    const card = box(880, 560, 1268, 760);
    expect(coversAny(card, [box(1150, 700, 1260, 730)])).toBe(true);
    expect(coversAny(card, [box(300, 300, 800, 330)])).toBe(false);
    expect(coversAny(card, [])).toBe(false);
  });
  it("the pinned card is placed again when it covers one, and typing and clicks look again", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/pinned\.current\?\.id === id && pinned\.current\.why === why && !coversAny\(/);
    expect(src).toMatch(/window\.addEventListener\("input", soon, true\)/);
    expect(src).toMatch(/window\.addEventListener\("click", soon, true\)/);
  });
});

describe("over the pane with the keyboard, its newer half stays clear", () => {
  const screen = box(640, 120, 1270, 760);
  it("newerHalf: from the terminal's middle to its foot", () => {
    expect(newerHalf(screen)).toEqual(box(640, 440, 1270, 760));
  });
  it("a whole card that would reach it folds to its line at the pane's top right", () => {
    const whole = { bottom: box(880, 560, 1268, 760), top: box(880, 124, 1268, 474) };
    const line = { bottom: box(880, 720, 1268, 760), top: box(880, 124, 1268, 164) };
    expect(cornerSpot(whole, line, [newerHalf(screen)], [], screen)).toEqual({ place: "top", fold: true });
  });
  it("a short card stays whole over the older half (one pane filling a large window)", () => {
    const big = box(280, 120, 1490, 900);
    const whole = { bottom: box(1148, 700, 1488, 898), top: box(1148, 124, 1488, 324) };
    const line = { bottom: box(1148, 858, 1488, 898), top: box(1148, 124, 1488, 164) };
    expect(cornerSpot(whole, line, [newerHalf(big)], [], big)).toEqual({ place: "top", fold: false });
  });
  it("the effect keeps the newer half clear, not only the last four lines", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/newerHalf\(screen\)/);
  });
});

describe("a press in the card's first half second at a new place goes through", () => {
  it("arrivesAt: a card where none was, or at another place, arrives; one in the same place does not", () => {
    expect(arrivesAt("", "bottom|whole")).toBe(true);
    expect(arrivesAt("bottom|whole", "top|whole")).toBe(true);
    expect(arrivesAt("bottom|whole", "bottom|line")).toBe(true);
    expect(arrivesAt("bottom|whole", "bottom|whole")).toBe(false);
    expect(arrivesAt("bottom|whole", "")).toBe(false);
  });
  it("the arriving card takes no press, and stops arriving when it goes off or moves on", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/data-arriving=\{arriving \? "true" : undefined\}/);
    expect(code("components/decisions/CornerCard.css")).toMatch(/\.corner-card\[data-arriving\]\s*\{[^}]*pointer-events:\s*none/);
    expect(src).toMatch(/return \(\) => \{\s*clearTimeout\(t\);\s*setArriving\(false\);\s*\};\s*\}, \[spotKey\]\);/);
  });
});
