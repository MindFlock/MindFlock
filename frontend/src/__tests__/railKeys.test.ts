/** Keys act where the person is looking.
 *
 * - Delete closed the SELECTED session while the focus ring was on another
 *   rail row (a session with a pending permission question was closed).
 * - A jump (Alt+N, the palette's Focus, Ctrl+K N) moved the highlight and
 *   left the keyboard in the old session's terminal when the new one was
 *   not on screen yet: typed text went to the wrong session. */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { jumpFocusStep } from "../lib/terminals";

describe("Delete / Ctrl+W", () => {
  const keymap = code("lib/keymap.ts");
  it("closes the rail row with the focus ring, else the selected session", () => {
    expect(keymap).toContain("return railRow || selected;");
    expect(keymap).toContain("const f = closeTarget(useUi.getState().focused, railRowFocused());");
    expect(keymap).toContain('closest?.("li.inst[data-title]")?.getAttribute("data-title")');
    // The rail's rows carry that attribute.
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("data-title={title}");
  });
});

describe("the keyboard follows a jump", () => {
  const at = { inTarget: false, inOtherTerm: false, editingElsewhere: false, targetShown: false };
  it("another session's terminal lets go of the keyboard", () => {
    expect(jumpFocusStep({ ...at, inOtherTerm: true })).toBe("blur");
    expect(jumpFocusStep({ ...at, inOtherTerm: true, targetShown: true })).toBe("blur");
  });
  it("a terminal not on screen yet is tried again", () => {
    expect(jumpFocusStep(at)).toBe("retry");
    expect(jumpFocusStep({ ...at, targetShown: true })).toBe("done");
    expect(jumpFocusStep({ ...at, inTarget: true })).toBe("done");
  });
  it("a field the person moved to keeps the keyboard", () => {
    expect(jumpFocusStep({ ...at, editingElsewhere: true })).toBe("stop");
  });
  it("selecting a session uses it", () => {
    expect(code("lib/sessionActions.ts")).toContain("if (!opts?.noKeyboard) focusTermAfterJump(title);");
    const t = code("lib/terminals.ts");
    expect(t).toContain('if (next === "blur") active?.blur();');
    expect(t).toContain("if (Date.now() - started < JUMP_FOCUS_MS) setTimeout(() => step(false), 80);");
  });
});
