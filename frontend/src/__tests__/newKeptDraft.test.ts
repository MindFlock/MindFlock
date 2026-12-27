/** Wave 1.20, N8: New keeps a cancelled draft on purpose. Judge 4 daily 9:
 * typed words ran onto the end of it ("…public APIFix the footer…"), so it
 * now comes back SELECTED (typing replaces it; an arrow key keeps it), and
 * the line "Kept from last time · typing replaces it · Clear" is easy to
 * see and goes once the kept text is gone. Other openings still put the
 * caret at the end. */

import { describe, expect, it } from "vitest";
import { code, css } from "./sourceText";
import { caretToEnd, keptStill, selectAllText } from "../components/dialogs/newSession";

describe("a kept draft", () => {
  it("the caret goes to the end of the text", () => {
    const calls: Array<[number, number]> = [];
    const el = { value: "first draft about login", setSelectionRange: (a: number, b: number) => void calls.push([a, b]) };
    caretToEnd(el as unknown as HTMLTextAreaElement);
    expect(calls).toEqual([[23, 23]]);
    // Nothing to do without a box, or for one without a selection.
    expect(() => caretToEnd(null)).not.toThrow();
    expect(() => caretToEnd({ value: "x", setSelectionRange: () => { throw new Error("no"); } } as unknown as HTMLInputElement)).not.toThrow();
  });

  it("a kept draft comes back selected, so typing replaces it", () => {
    const calls: Array<[number, number]> = [];
    const el = { value: "first draft about login", setSelectionRange: (a: number, b: number) => void calls.push([a, b]) };
    selectAllText(el as unknown as HTMLTextAreaElement);
    expect(calls).toEqual([[0, 23]]);
    expect(() => selectAllText(null)).not.toThrow();
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toMatch(/el\.focus\(\);\s*if \(keptSelect\.current && el === describeRef\.current\) selectAllText\(el\);\s*else caretToEnd\(el\);/);
    // Only the opening that kept a Cancel's draft selects it.
    expect(dlg).toContain("keptSelect.current = !newSessionResume.keep && !!describe.trim();");
  });

  it("the kept line goes once typing replaced the kept text", () => {
    const kept = "Fix the footer links\nAdd rate limiting to the public API";
    expect(keptStill(kept, kept)).toBe(true);
    expect(keptStill(kept + " and more", kept)).toBe(true);
    expect(keptStill("Show the plan name", kept)).toBe(false);
    expect(keptStill("", kept)).toBe(false);
    expect(keptStill("anything", "")).toBe(false);
  });

  it("the kept line is easy to see: the text's own colour, not micro grey print", () => {
    const rule = css("components/dialogs/NewSessionDialog.css").match(/\.nw-kept \{[^}]*\}/)?.[0] || "";
    expect(rule).toContain("color: var(--text)");
    expect(rule).toContain("font-size: var(--fs-xs)");
    expect(rule).toContain("border: 1px solid var(--hair)");
    expect(rule).not.toContain("--muted");
  });

  it("every other opening focus puts the caret at the end: the one that waits for its page", () => {
    expect(code("components/dialogs/newSession/DescribeSection.tsx")).toMatch(/focusOpeningNext\.current = false;\s*el\.focus\(\);\s*caretToEnd\(el\);/);
  });

  it("says 'Kept from last time · Clear' — set once per opening (never per letter), gone on a fresh one or Clear", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toContain("setKeptLine(!newSessionResume.keep && !!describe.trim());");
    // resetForm (a fresh opening, Clear) drops it.
    const reset = dlg.slice(dlg.indexOf("const resetForm = (prefill: string) => {"));
    expect(reset.slice(0, reset.indexOf("\n  };"))).toContain("setKeptLine(false);");
    expect(dlg).toMatch(/keptLine && keptStill\(describe, keptText\.current\) \? \(\s*<p className="nw-kept" id="new-kept">\s*<Icon name="undo" size=\{14\} \/>\s*<b>Kept from last time<\/b> · typing replaces it ·\{" "\}\s*<button type="button" className="linklike" id="new-kept-clear"[^>]*onClick=\{clearDraft\}>\s*Clear/);
    expect(dlg).not.toMatch(/useEffect\(\(\) => \{[^}]*setKeptLine/);
    expect(code("components/work/NewWorkWindow.tsx")).toContain("{!sending && p.kept}");
  });
});
