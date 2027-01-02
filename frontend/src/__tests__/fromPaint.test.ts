/** The answer guard counts from the paint, wherever a card takes answers
 * (lib/fromPaint; proved in Chrome by tests/e2e/round8 first_half_second). */
import { describe, expect, it } from "vitest";
import { NOTHING_SHOWN, nextShowing, pressedAt, pressVerdict } from "../lib/deckHold";
import { startedAt } from "../lib/fromPaint";
import { SOURCES } from "./sourceText";

describe("the half second counts from when the card is on the screen", () => {
  it("a press is held off by the paint, not by the first draw", () => {
    const drawn = nextShowing(NOTHING_SHOWN, { key: "a", title: "t", kind: "permission" }, { now: 1000 });
    expect(pressVerdict(drawn, 1600)).toBe("take");
    expect(pressVerdict(startedAt(drawn, 1550), 1600)).toBe("settling");
  });

  it("a press handled late counts from when it was pressed", () => {
    const shown = startedAt(nextShowing(NOTHING_SHOWN, { key: "a", title: "t", kind: "permission" }, { now: 1000 }), 1000);
    // Pressed 100 ms after the card, handled 700 ms after that.
    const at = pressedAt({ timeStamp: 5000 }, 1800, 5700);
    expect(at).toBe(1100);
    expect(pressVerdict(shown, at)).toBe("settling");
    expect(pressedAt(undefined, 1800, 5700)).toBe(1800);
    expect(pressedAt({ timeStamp: 0 }, 1800, 5700)).toBe(1800);
  });

  it("every place that notes what it shows starts the clock there", () => {
    const places = Object.entries(SOURCES).filter(([path, text]) => path !== "lib/fromPaint.ts" && /\.current = nextShowing\(/.test(text));
    // The deck, the corner card, the ask pop-up (the tile holds no card).
    expect(places.length).toBe(3);
    for (const [path, text] of places) {
      const ref = /(\w+)\.current = nextShowing\(/.exec(text)![1];
      expect(text, path).toContain("useFromPaint(" + ref + ");");
    }
  });

  it("Needs you listens for keys once, so none is lost while the card changes", () => {
    const src = SOURCES["components/decisions/DecisionsView.tsx"];
    expect(src).toMatch(/window\.addEventListener\("keydown", listen, true\);\s*return \(\) => window\.removeEventListener\("keydown", listen, true\);\s*\}, \[\]\);/);
    expect(src.match(/addEventListener\("keydown"/g)).toHaveLength(1);
  });
});
