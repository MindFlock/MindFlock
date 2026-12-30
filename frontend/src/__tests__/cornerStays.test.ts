/** The corner card on the owner's laptop (update 2): it stays where and as
 * it came — a page's text arriving under it no longer folds it to the top
 * 2.3 s later — and, with one pane filling the screen and the keyboard in
 * it, the card and the toasts leave that pane's last lines (the line being
 * typed) clear: the card at the pane's top right, the toasts above them. */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const { cornerSpot, typingBand, outsidePane, outsidePanes, paneSeen, underHeader } = await import("../components/decisions/CornerCard");
const { CORNER_KEEP_CLEAR } = await import("../lib/cornerStack");

const box = (left: number, top: number, right: number, bottom: number) => ({ left, top, right, bottom });

describe("one pane fills the screen, the keyboard in it", () => {
  const pane = box(280, 80, 1490, 900);
  const whole = { bottom: box(1148, 808, 1488, 898), top: box(1148, 84, 1488, 174) };
  const line = { bottom: box(1148, 858, 1488, 898), top: box(1148, 84, 1488, 124) };
  const band = typingBand(pane, 18, 4);
  it("its last four lines are the band the card must not cover", () => {
    expect(band).toEqual(box(280, 828, 1490, 900));
  });
  it("the card goes to the pane's top right, over the pane's own text, never on the band", () => {
    // The terminal's text under the top corner (read boxes inside the pane).
    const paneText = [box(300, 90, 1480, 108), box(300, 850, 1480, 868)];
    expect(cornerSpot(whole, line, [band], outsidePane(paneText, pane), pane)).toEqual({ place: "top", fold: false });
    // The band alone, nothing read: still never the bottom.
    expect(cornerSpot(whole, line, [band], [], pane).place).toBe("top");
  });
  it("the toasts stay above the band: it is drawn as a box the corner stack keeps clear", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/className="typing-band"\s+data-corner-clear=""/);
    expect(CORNER_KEEP_CLEAR).toContain("[data-corner-clear]");
    // Card or no card: the band is drawn before the card's early return.
    expect(src.indexOf("if (!card) return bandEl;")).toBeGreaterThan(-1);
  });
});

describe("the card stays as it came", () => {
  it("is placed again only when the person moves the keyboard or the window changes", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/pinned\.current\?\.id === id && pinned\.current\.why === why/);
  });
});

// Owner's laptop, update 2: no corner card for a session whose tile lay
// under Home open large; the tile still measured 605 x 409, so it counted as
// on screen. A covered tile is not seen.
describe("a tile the person cannot see gets its corner card", () => {
  const tile = { left: 280, top: 100, right: 880, bottom: 500, width: 600, height: 400 };
  const pane = { getBoundingClientRect: () => tile, contains: (n: unknown) => n === inPane } as unknown as HTMLElement;
  const inPane = { closest: () => null } as unknown as Element;
  const home = { closest: () => null } as unknown as Element;
  const card = { closest: (s: string) => (s.includes(".corner-card") ? card : null) } as unknown as Element;
  const at = (top: (x: number, y: number) => Element[]) => ({ elementsFromPoint: top, innerWidth: 1500, innerHeight: 950 });

  it("a tile with nothing over it is seen", () => {
    expect(paneSeen(pane, at(() => [inPane]))).toBe(true);
  });
  it("a tile under Home open large is not seen, though it has a size", () => {
    expect(paneSeen(pane, at(() => [home, inPane]))).toBe(false);
  });
  it("the corner card itself over part of the tile does not hide it", () => {
    expect(paneSeen(pane, at((x, y) => (y > 400 ? [card, inPane] : [inPane])))).toBe(true);
  });
  it("seen while any part shows: Home over its left half only", () => {
    expect(paneSeen(pane, at((x) => (x < 580 ? [home, inPane] : [inPane])))).toBe(true);
  });
  it("a tile with no size, or out of the window, is not seen", () => {
    const flat = { getBoundingClientRect: () => ({ ...tile, width: 0, right: tile.left }), contains: () => true } as unknown as HTMLElement;
    expect(paneSeen(flat, at(() => [inPane]))).toBe(false);
    const away = { getBoundingClientRect: () => ({ ...tile, left: 1600, right: 2200 }), contains: () => true } as unknown as HTMLElement;
    expect(paneSeen(away, at(() => [inPane]))).toBe(false);
  });
});

// Owner's laptop, update 2: in a grid of four, while typing, the card of a
// session not in the grid stayed off for 6 s (only the toast showed): the
// other tiles' lines filled both corners. It is shown over another tile's
// lines rather than not at all; never over the line being typed.
describe("in a grid of four the card of a session outside it shows", () => {
  const tl = box(10, 90, 750, 500), tr = box(750, 90, 1490, 500);
  const bl = box(10, 500, 750, 900), br = box(750, 500, 1490, 900);
  const whole = { bottom: box(1150, 810, 1490, 900), top: box(1150, 90, 1490, 180) };
  const line = { bottom: box(1150, 866, 1490, 900), top: box(1150, 90, 1490, 124) };
  const lines = [box(1100, 120, 1480, 170), box(1100, 820, 1480, 890)];

  it("other tiles' lines alone keep it off; past them it shows", () => {
    const band = typingBand(tl, 18, 4)!;
    expect(cornerSpot(whole, line, [band], lines, tl).place).toBe("off");
    expect(outsidePanes(lines, [tl, tr, bl, br])).toEqual([]);
    expect(cornerSpot(whole, line, [band], outsidePanes(lines, [tl, tr, bl, br]), tl)).toEqual({ place: "bottom", fold: false });
  });
  it("text outside every tile still counts", () => {
    const side = box(1100, 120, 1480, 170);
    expect(outsidePanes([side], [bl, br])).toEqual([side]);
  });
  it("the effect looks past the tiles' lines only when no place is free", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/if \(spot\.place === "off"\)[\s\S]{0,900}outsidePanes\(/);
  });
});

// The corner shows the prompt's own answers as Needs you does; its slim
// line put the No under "More (2)". Stacked, every answer is in sight.
describe("the corner's answers are all in sight, numbered as on Needs you", () => {
  it("the corner's yes-or-no block is stacked: every answer on its own line, no More", () => {
    expect(code("components/decisions/CornerCard.tsx")).toMatch(/<AnswerBlock[^>]*\? "stack" : "slim"/);
    const ab = code("components/decisions/AnswerBlock.tsx");
    expect(ab).toContain('size?: "full" | "slim" | "stack";');
    expect(ab.match(/useSlimFit\(slim && size !== "stack", /g)?.length).toBe(2);
    expect(ab).not.toContain('size === "slim"');
    expect(code("components/decisions/AnswerBlock.css")).toMatch(/\.ab-slim\.ab-stack \.ab-rows \{[^}]*flex-direction: column;/);
  });
});

// A pane's own buttons (its tabs: Diff, Files) are never covered: only a
// terminal's lines may lie under the card (e2e test_c: the card at the
// pane's top right lay on its Diff tab).
describe("a pane's own tabs stay clear", () => {
  it("only the terminal's lines are left out, not the pane's header", () => {
    const screen = box(20, 130, 1480, 900);
    const tab = box(1300, 96, 1360, 122);
    const line = box(1100, 140, 1470, 158);
    expect(outsidePane([tab, line], screen)).toEqual([tab]);
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain("const cover = [...controls, ...outsidePane(read, termBox(kp))];");
    expect(src).toMatch(/\.map\(\(el\) => termBox\(el\)\)/);
    expect(src).toMatch(/function termBox\(el: HTMLElement \| null\): Box \| null \{[\s\S]{0,200}\.xterm-screen/);
  });
});

// One pane fills the screen and has the keyboard: the bottom right is the
// line being typed, the top right its own tabs. The card goes to that pane's
// top right just under its header, on the terminal's top lines, whole.
describe("over a pane that fills the screen, the card sits under its tabs", () => {
  it("the top under the bars is taken by the tabs; under the header it is free", () => {
    const screen = box(20, 130, 1480, 900);
    const band = typingBand(screen, 18, 4)!;
    const tab = box(1300, 96, 1360, 122);
    const at = underHeader(screen);
    expect(at).toBe(134);
    const whole = { bottom: box(1150, 810, 1490, 900), top: box(1150, 84, 1490, 174) };
    const line = { bottom: box(1150, 866, 1490, 900), top: box(1150, 84, 1490, 118) };
    expect(cornerSpot(whole, line, [band], [tab], screen).place).not.toBe("top");
    const lower = { ...whole, top: box(1150, at, 1490, at + 90) };
    expect(cornerSpot(lower, { ...line, top: box(1150, at, 1490, at + 34) }, [band], [tab], screen)).toEqual({ place: "top", fold: false });
  });
  it("the effect tries it before a fold, and the card is drawn there", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/if \(screen && \(spot\.place === "off" \|\| spot\.fold\)\)/);
    expect(src).toContain("style={place === \"top\" && spot.at !== undefined ? { top: spot.at } : undefined}");
  });
});

describe("a hidden card is looked at again; only a card in sight keeps its place", () => {
  it("off is never pinned, and a new place under the header is drawn", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('pinned.current = id && s.place !== "off" ? { id, spot: s, why } : null;');
    expect(src).toContain("was.at === s.at");
  });
  it("only a yes-or-no prompt is stacked; a question keeps its one line and More", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('size={block.shape === "permission" || block.shape === "trust" ? "stack" : "slim"}');
  });
});

describe("under Home open large, the card may lie over Home's thread, never its field", () => {
  it("the fallback counts Home's thread as lines it may cover", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('const READ_AREAS = ".home-over .home-scroll";');
    expect(src).toMatch(/document\.querySelectorAll<HTMLElement>\(READ_AREAS\)/);
  });
});

describe("the line being typed is a terminal's: Home's field is a field", () => {
  it("the band is drawn only for a pane with a terminal", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/function typingBandNow[\s\S]{0,200}const screen = p\.querySelector\("\.xterm-screen"\) as HTMLElement \| null;\s*if \(!screen\) return null;/);
  });
});

describe("the card keeps its place until the screen itself changes", () => {
  it("a pane's tab switched (its Thread over its terminal): it is placed again", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/section\.pane \[role=tab\]\[aria-selected=true\]/);
  });
  it("a pane opened or closed, the view switched or Home opened: it is placed again", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/const why = \[[^\]]*location\.hash[^\]]*paneTitles\(\)[^\]]*\.home-over[^\]]*\]\.join\("\|"\);/);
  });
});

describe("a card showing the prompt's own answers still opens in Needs you", () => {
  // The walk of the ways out (docs/qa/1.0-leaving-and-returning.md): with
  // the answers in the card there was no way left to the whole card.
  const src = code("components/decisions/CornerCard.tsx");
  it("its buttons' row has Answer in Needs you, which opens the card there", () => {
    expect(src).toMatch(/\{block && \(\s*<button[^>]*className=\{btnClass\("quiet", "sm"\) \+ " corner-open"\}[^>]*onClick=\{openCard\}[^>]*>\s*\{CORNER_OPEN\}/);
  });
});
