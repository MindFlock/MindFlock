/** Customize › Move up / Move down (CustomizeRow): a move that takes a row
 * to the end of its list disables the arrow just pressed. Focus must not
 * stay on a disabled button (a screen reader and Tab lose their place, and
 * the button sweep read it as stuck): it goes to the other arrow. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const { moveFocusTarget } = await import("../components/customize/CustomizeRow");

describe("Move up / down keeps focus on something enabled", () => {
  it("the arrow that became disabled hands focus to the other one", () => {
    expect(moveFocusTarget("up", true, false)).toBe("down");
    expect(moveFocusTarget("down", false, true)).toBe("up");
  });
  it("an arrow still enabled keeps it; a lone row (both off) has nowhere to go", () => {
    expect(moveFocusTarget("up", false, false)).toBe(null);
    expect(moveFocusTarget("down", true, false)).toBe(null);
    expect(moveFocusTarget("up", true, true)).toBe(null);
  });
  it("the row runs it whenever it becomes first or last", () => {
    const row = code("components/customize/CustomizeRow.tsx");
    expect(row).toContain("moveFocusTarget(focused, first, last)");
    expect(row).toMatch(/\}, \[first, last\]\);/);
  });
});
