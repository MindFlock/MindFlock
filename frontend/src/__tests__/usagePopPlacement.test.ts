import { describe, expect, it } from "vitest";
import { placePop } from "../components/usage/UsagePopover";

// The Memory and Usage rows sit at the window's foot: their popovers must open
// UP, and a list taller than the room above scrolls inside instead of falling
// off the screen (owner, 2026-12-14).
describe("placePop", () => {
  const vh = 900;
  it("opens below a row near the top when it fits", () => {
    expect(placePop({ top: 100, bottom: 120 }, 300, vh)).toEqual({ top: 124, maxHeight: 0 });
  });
  it("opens above a row at the foot", () => {
    expect(placePop({ top: 860, bottom: 880 }, 300, vh)).toEqual({ top: 556, maxHeight: 0 });
  });
  it("a list taller than the room above opens up from the top margin and scrolls, never below the foot", () => {
    const p = placePop({ top: 860, bottom: 880 }, 2000, vh);
    expect(p.top).toBe(8);
    expect(p.maxHeight).toBe(848);
    expect(p.top + p.maxHeight).toBeLessThanOrEqual(860 - 4);
  });
  it("takes the bigger side when neither fits", () => {
    const p = placePop({ top: 200, bottom: 220 }, 2000, vh);
    expect(p).toEqual({ top: 224, maxHeight: 668 });
  });
});

import { scrollIsInside } from "../components/usage/UsagePopover";

describe("scrolling the popover's own list keeps it open (owner, 2026-12-14)", () => {
  const inner = { nodeType: 1 } as unknown as Node;
  const outside = { nodeType: 1 } as unknown as Node;
  const pop = { contains: (n: Node) => n === inner };
  it("a scroll inside the popover is not a reason to close", () => {
    expect(scrollIsInside(inner, pop)).toBe(true);
  });
  it("a scroll of the rail, the page or a resize still closes it", () => {
    expect(scrollIsInside(outside, pop)).toBe(false);
    expect(scrollIsInside({ nodeType: 9 } as unknown as Node, pop)).toBe(false); // the document
    expect(scrollIsInside({} as EventTarget, pop)).toBe(false); // the window
    expect(scrollIsInside(inner, null)).toBe(false);
  });
});
