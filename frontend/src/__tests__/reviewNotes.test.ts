/** Review notes on the Diff tab: the pure helpers (lib/reviewNotes) and how
 * the tab, the pane and the notes module are wired. */

import { describe, expect, it } from "vitest";
import { code, css } from "./sourceText";
import {
  extendTarget,
  indexDiffLines,
  inlineSlots,
  lineKey,
  noteState,
  noteWhere,
  numberUnified,
  quoteFrom,
  sendLabel,
  sentToast,
  showsInline,
  unsentCount,
  type ReviewNote,
} from "../lib/reviewNotes";
import { parseUnifiedDiff, unifiedBody } from "../lib/diff";

const DIFF = [
  "diff --git a/app.py b/app.py",
  "index 1..2 100644",
  "--- a/app.py",
  "+++ b/app.py",
  "@@ -1,4 +1,4 @@",
  " a = 1",
  "-old = 0",
  "+b = 2",
  "+b2 = 3",
  " c = 3",
  "\\ No newline at end of file",
  "@@ -20,2 +21,2 @@",
  " x",
  "-y",
  "",
].join("\n");

function note(over: Partial<ReviewNote>): ReviewNote {
  return {
    id: "rn_1",
    file: "app.py",
    side: "new",
    start: 2,
    end: 2,
    quote: ["b = 2"],
    text: "t",
    image: "",
    base: "fork",
    created: 1,
    updated: 1,
    sent: null,
    sent_via: "",
    ...over,
  };
}

describe("line index and quotes", () => {
  const idx = indexDiffLines(DIFF);

  it("numbers each side from the hunk headers; no-newline and blank rows are not lines", () => {
    expect([...idx.new.entries()]).toEqual([
      [1, "a = 1"],
      [2, "b = 2"],
      [3, "b2 = 3"],
      [4, "c = 3"],
      [21, "x"],
    ]);
    expect([...idx.old.entries()]).toEqual([
      [1, "a = 1"],
      [2, "old = 0"],
      [3, "c = 3"],
      [20, "x"],
      [21, "y"],
    ]);
  });

  it("quotes a range inside a hunk, refuses one that crosses a gap", () => {
    expect(quoteFrom(idx, "new", 2, 3)).toEqual({ quote: ["b = 2", "b2 = 3"] });
    expect(quoteFrom(idx, "old", 2, 2)).toEqual({ quote: ["old = 0"] });
    expect(quoteFrom(idx, "", null, null)).toEqual({ quote: [] });
    expect("error" in quoteFrom(idx, "new", 4, 21)).toBe(true);
    expect("error" in quoteFrom(undefined, "new", 1, 1)).toBe(true);
  });

  it("numbers the unified view's lines the same way", () => {
    const lines = unifiedBody(parseUnifiedDiff(DIFF));
    const nums = numberUnified(lines);
    const byText = (t: string) => nums[lines.findIndex((l) => l.text === t)];
    expect(byText("+b2 = 3")).toEqual({ old: null, new: 3 });
    expect(byText("-old = 0")).toEqual({ old: 2, new: null });
    expect(byText(" c = 3")).toEqual({ old: 3, new: 4 });
    expect(byText("\\ No newline at end of file")).toEqual({ old: null, new: null });
    expect(byText("-y")).toEqual({ old: 21, new: null });
  });
});

describe("targets, placement and words", () => {
  it("a shift-click stretches the open note on the same file and side, else starts over", () => {
    const t = { file: "a", side: "new" as const, start: 5, end: 5 };
    expect(extendTarget(t, "a", "new", 9)).toEqual({ file: "a", side: "new", start: 5, end: 9 });
    expect(extendTarget({ ...t, end: 9 }, "a", "new", 2)).toEqual({ file: "a", side: "new", start: 2, end: 9 });
    expect(extendTarget(t, "a", "old", 9)).toEqual({ file: "a", side: "old", start: 9, end: 9 });
    expect(extendTarget(null, "b", "new", 3)).toEqual({ file: "b", side: "new", start: 3, end: 3 });
  });

  it("an outdated note is never drawn at its old line; old-side notes only on their base", () => {
    expect(showsInline(note({ status: "current" }), "head")).toBe(true);
    expect(showsInline(note({ status: "outdated" }), "fork")).toBe(false);
    expect(showsInline(note({ side: "old", base: "fork" }), "head")).toBe(false);
    expect(showsInline(note({ side: "old", base: "fork" }), "fork")).toBe(true);
    expect(showsInline(note({ side: "", start: null, end: null }), "fork")).toBe(false);
    const slots = inlineSlots([note({ start: 2, end: 4 }), note({ id: "rn_2", status: "outdated" })], "fork");
    expect([...slots.keys()]).toEqual([lineKey("app.py", "new", 4)]);
  });

  it("says where, how many and what happened", () => {
    expect(noteWhere(note({}))).toBe("L2");
    expect(noteWhere(note({ start: 2, end: 5 }))).toBe("L2–5");
    expect(noteWhere(note({ side: "old" }))).toBe("L2 (removed)");
    expect(noteWhere(note({ side: "", start: null, end: null }))).toBe("whole file");
    expect(sendLabel(1)).toBe("Send 1 note");
    expect(sendLabel(3)).toBe("Send 3 notes");
    expect(unsentCount([note({}), note({ sent: 5 })])).toBe(1);
    expect(sentToast({ told: "queued", sent: 2, left: 0 })).toBe(
      "Queued 2 notes — they reach the agent when its turn ends"
    );
    expect(sentToast({ told: "sent", sent: 1, left: 4 })).toContain("4 more didn't fit");
    expect(noteState(note({ sent: 1000, sent_via: "pulled" }), 1030)).toBe("taken by the agent just now");
    expect(noteState(note({ status: "outdated", sent: 1000, sent_via: "send" }), 1000 + 600)).toBe(
      "outdated · sent 10 min ago"
    );
  });
});

describe("wiring", () => {
  const tab = code("components/grid/DiffTab.tsx");
  const mod = code("components/diff/ReviewNotes.tsx");

  it("the Diff tab wraps both views in the notes provider and carries the pieces", () => {
    expect(tab.match(/\{withNotes\(<>/g)?.length).toBe(2);
    expect(tab).toContain("<NotesToolbar />");
    expect(tab).toContain("<NotesPanel />");
    expect(tab).toContain("<FileNoteButton file={seg.file} />");
    expect(tab).toContain("<FileSlot file={seg.file} />");
    expect(tab).toContain('<LineAdd file={file} side="new" line={newLine} first={isFirst} />');
    expect(tab).toContain('{newLine != null && <LineSlot file={file} side="new" line={newLine} />}');
    expect(tab).toContain("{ln != null && <LineAdd file={file} side={side} line={ln} first={isFirst} />}");
    // The width rule still measures the pane, not a box-less wrapper.
    expect(tab).toContain('<div className="pane-diff-inner" ref={setRootEl} onDoubleClick={onLineOpen}>\n      {withNotes(<>');
  });

  it("the pane's Diff tab shows the unsent count", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("const notesUnsent = useUnsentNoteCount(title);");
    expect(pane).toContain('className="queue-tab-badge diff-notes-badge"');
  });

  it("is keyboard reachable and never uses the browser's dialogs", () => {
    expect(mod).toContain('e.key === "Enter" && e.shiftKey');
    expect(mod).toContain('e.key === "ArrowDown"');
    expect(mod).toContain('e.key === "Escape"');
    expect(mod).toContain("tabIndex={props.first ? 0 : -1}");
    expect(css("components/diff/ReviewNotes.css")).toContain(".rn-add:focus");
    for (const src of [mod, tab]) {
      expect(src).not.toMatch(/window\.(prompt|alert|confirm)\(|\b(prompt|alert|confirm)\(/);
    }
  });
});
