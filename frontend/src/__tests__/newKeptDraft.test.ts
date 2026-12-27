/** Wave 1.20, N8: New keeps a cancelled draft on purpose; when it comes back
 * the caret goes to its end (new typing never lands in front of it) and one
 * small line says "Kept from last time · Clear". */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { caretToEnd } from "../components/dialogs/newSession";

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

  it("every opening focus puts it there: the opening's own and the one that waits for its page", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toMatch(/\) \{\s*el\.focus\(\);\s*caretToEnd\(el\);\s*\}/);
    expect(code("components/dialogs/newSession/DescribeSection.tsx")).toMatch(/focusOpeningNext\.current = false;\s*el\.focus\(\);\s*caretToEnd\(el\);/);
  });

  it("says 'Kept from last time · Clear' — set once per opening (never per letter), gone on a fresh one or Clear", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toContain("setKeptLine(!newSessionResume.keep && !!describe.trim());");
    // resetForm (a fresh opening, Clear) drops it.
    const reset = dlg.slice(dlg.indexOf("const resetForm = (prefill: string) => {"));
    expect(reset.slice(0, reset.indexOf("\n  };"))).toContain("setKeptLine(false);");
    expect(dlg).toMatch(/keptLine && describe\.trim\(\) \? \(\s*<p className="nw-kept" id="new-kept">\s*Kept from last time ·\{" "\}\s*<button type="button" className="linklike" id="new-kept-clear"[^>]*onClick=\{clearDraft\}>\s*Clear/);
    expect(dlg).not.toMatch(/useEffect\(\(\) => \{[^}]*setKeptLine/);
    expect(code("components/work/NewWorkWindow.tsx")).toContain("{!sending && p.kept}");
  });
});
