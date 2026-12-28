/** Judge 7 newcomer 2: the Enter that sent one card's note answered the next
 * card with No, unread: focus had landed on its first button. The card takes
 * the focus itself, and Enter waits longer than Y and N after a new card. */
import { describe, expect, it } from "vitest";
import { ANSWER_GUARD_MS } from "../lib/askGuard";
import { ENTER_SETTLE_MS } from "../lib/deckHold";
import { FOCUS_HOME } from "../lib/focusHome";
import { code } from "./sourceText";

describe("after an answer, the next card is not answered by the same key", () => {
  it("the full card is where lost focus lands, before any of its buttons", () => {
    expect(FOCUS_HOME).toBe("[data-focus-home]");
    expect(code("components/decisions/DecisionCard.tsx")).toMatch(/data-size="full"\s*data-focus-home=""/);
    const home = code("lib/focusHome.ts");
    expect(home.indexOf("querySelectorAll<HTMLElement>(FOCUS_HOME)")).toBeGreaterThan(0);
    expect(home.indexOf("querySelectorAll<HTMLElement>(FOCUS_HOME)")).toBeLessThan(home.indexOf("tabStops(box).find(shown)"));
  });

  it("Enter is ignored longer than Y and N on a card that just came up", () => {
    expect(ENTER_SETTLE_MS).toBeGreaterThan(ANSWER_GUARD_MS);
    expect(code("components/decisions/DecisionsView.tsx")).toMatch(/if \(more === "enter"\) \{\s*if \(pressedAt\(\) - topChange\.current\.at < ENTER_SETTLE_MS\) return/);
  });
});
