/** The file view's pure parts (lib/fileView) and how the Diff tab, the check
 * card and the checks strip reach it. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import {
  changedLines,
  findInLines,
  firstChanged,
  openAt,
  lineWindow,
  LINE_PX,
  linesWord,
  nextMatch,
  OVERSCAN,
  scrollFor,
  splitLines,
  tokenizeLine,
  TOKENIZE_MAX,
} from "../lib/fileView";

const { firstNewLine } = await import("../components/grid/DiffTab");

describe("lines", () => {
  it("a last newline starts no empty line; CRLF splits too", () => {
    expect(splitLines("")).toEqual([]);
    expect(splitLines("a\nb\n")).toEqual(["a", "b"]);
    expect(splitLines("a\r\nb")).toEqual(["a", "b"]);
    expect(splitLines("a\n\n")).toEqual(["a", ""]);
  });
});

describe("syntax colours", () => {
  const tones = (line: string, lang: string) => tokenizeLine(line, lang).map((s) => s.tone + ":" + s.text);
  it("keywords, strings, numbers and comments in Python", () => {
    expect(tones("def add(a, b):  # sum", "python")).toEqual(["k:def", ": add(a, b):  ", "c:# sum"]);
    const t = tokenizeLine('x = "hi" + 42  # note', "python");
    expect(t.find((s) => s.tone === "s")?.text).toBe('"hi"');
    expect(t.find((s) => s.tone === "n")?.text).toBe("42");
    expect(t.find((s) => s.tone === "c")?.text).toBe("# note");
    expect(tokenizeLine("def f():", "python")[0]).toEqual({ text: "def", tone: "k" });
  });
  it("JS/TS comments, template strings and escapes", () => {
    const t = tokenizeLine("const s = `a\\`b`; // done", "js");
    expect(t[0]).toEqual({ text: "const", tone: "k" });
    expect(t.find((s) => s.tone === "s")?.text).toBe("`a\\`b`");
    expect(t[t.length - 1]).toEqual({ text: "// done", tone: "c" });
  });
  it("the text is always drawn whole, whatever the colours", () => {
    for (const [line, lang] of [
      ["def add(a, b): return a+b  # x", "python"],
      ['import { a } from "b"; /* c */ let d = 0x1F;', "js"],
      ["echo $HOME # not a comment#here", "shell"],
      ["SELECT * FROM t -- why", "sql"],
      ['<div class="x"><!-- c -->', "html"],
      ["unclosed 'string", "python"],
    ]) {
      expect(tokenizeLine(line, lang).map((s) => s.text).join("")).toBe(line);
    }
  });
  it("an unknown language or a very long line is plain", () => {
    expect(tokenizeLine("def x", "")).toEqual([{ text: "def x", tone: "" }]);
    const long = "x".repeat(TOKENIZE_MAX + 1);
    expect(tokenizeLine(long, "js")).toEqual([{ text: long, tone: "" }]);
  });
});

describe("find in the file", () => {
  const lines = ["Alpha beta", "gamma ALPHA", "delta"];
  it("plain text, any case, every place", () => {
    expect(findInLines(lines, "alpha")).toEqual([
      { line: 1, start: 0, end: 5 },
      { line: 2, start: 6, end: 11 },
    ]);
  });
  it("case and patterns when asked; a bad pattern finds nothing", () => {
    expect(findInLines(lines, "alpha", { caseSensitive: true })).toEqual([]);
    expect(findInLines(lines, "a.p", { regex: true })).toHaveLength(2);
    expect(findInLines(lines, "(", { regex: true })).toEqual([]);
    expect(findInLines(lines, "(")).toEqual([]);
  });
  it("next and previous wrap around", () => {
    const m = findInLines(lines, "a");
    expect(nextMatch(m, -1, 1)).toBe(0);
    expect(nextMatch(m, -1, -1)).toBe(m.length - 1);
    expect(nextMatch(m, m.length - 1, 1)).toBe(0);
    expect(nextMatch([], 0, 1)).toBe(-1);
  });
});

describe("a 20,000-line file draws only the lines near the view", () => {
  it("the window is the visible lines plus the overscan, never the file", () => {
    const [a, b] = lineWindow(0, 600, 20000);
    expect(a).toBe(0);
    expect(b).toBe(Math.ceil(600 / LINE_PX) + OVERSCAN);
    const [c, d] = lineWindow(10000 * LINE_PX, 600, 20000);
    expect(d - c).toBeLessThan(120);
    expect(c).toBe(10000 - OVERSCAN);
    const [e, f] = lineWindow(19990 * LINE_PX, 600, 20000);
    expect(f).toBe(20000);
    expect(e).toBeLessThan(f);
  });
  it("going to a line puts it a third of the way down", () => {
    expect(scrollFor(1, 600)).toBe(0);
    expect(scrollFor(101, 600)).toBe(100 * LINE_PX - 200);
  });
});

describe("where a file view opens, whichever answer comes first", () => {
  const all = new Set(Array.from({ length: 20000 }, (_, i) => i + 1));
  it("the asked line wins over the first change", () => {
    expect(openAt(19999, false, all)).toBe(19999);
    expect(openAt(19999, false, new Set())).toBe(19999);
  });
  it("the changed lines arriving after the view was placed never move it", () => {
    // CI: the text drew at line 19,999; the diff of a new 20,000-line file
    // came after it and pulled the view back to line 1.
    expect(openAt(null, true, all)).toBe(0);
    expect(openAt(null, true, new Set([5]))).toBe(0);
  });
  it("with no line asked, the first change, once it is known", () => {
    expect(openAt(null, false, new Set())).toBe(0);
    expect(openAt(null, false, new Set([40, 7]))).toBe(7);
  });
  it("the view marks itself placed after its first jump, and a new file starts unplaced", () => {
    const fv = code("components/files/FileView.tsx");
    expect(fv).toContain("const target = openAt(pendingLine.current, placed.current, changed);");
    expect(fv).toMatch(/jumpTo\(target\);\s*placed\.current = true;/);
    expect(fv).toMatch(/pendingLine\.current = p\.line \|\| null;\s*placed\.current = false;\s*void load\(\);/);
  });
});

describe("the lines this session changed", () => {
  const diff = ["diff --git a/x b/x", "--- a/x", "+++ b/x", "@@ -1,3 +1,4 @@", " a", "-b", "+B", "+C", " d", "@@ -10,2 +11,2 @@", " k", "+l"].join("\n");
  it("are the new side's added lines", () => {
    expect([...changedLines(diff)].sort((x, y) => x - y)).toEqual([2, 3, 12]);
    expect(firstChanged(changedLines(diff))).toBe(2);
    expect(firstChanged(new Set())).toBe(1);
    expect(firstNewLine(diff)).toBe(1);
    expect(firstNewLine("")).toBe(1);
  });
  it("say line or lines", () => {
    expect(linesWord(4, 4)).toBe("line 4");
    expect(linesWord(4, 9)).toBe("lines 4–9");
  });
});

describe("where the file view opens from", () => {
  const diff = code("components/grid/DiffTab.tsx");
  it("a file's name, a double-clicked line and a focus that asks for the file", () => {
    expect(diff).toContain("onClick={() => openView(seg.file, firstNewLine(");
    expect(diff).toContain("onDoubleClick={onLineOpen}");
    expect(diff).toContain("if (focus.file && focus.path) {");
    expect(diff).toContain("<FileView");
  });
  it("each changed file has its editor button, at its first change", () => {
    expect(diff).toContain("<EditorButton title={title} path={seg.file} line={firstNewLine(");
  });
  it("the check card and the checks strip open it through the store", () => {
    expect(code("components/decisions/ReviewBlock.tsx")).toContain("openFile(");
    expect(code("components/checks/PaneChecksStrip.tsx")).toContain("openFile(");
  });
  it("Ctrl+F, Ctrl+G and Ctrl+Shift+F are the view's own keys", () => {
    const fv = code("components/files/FileView.tsx");
    expect(fv).toMatch(/mod && e\.shiftKey && e\.key\.toLowerCase\(\) === "f"/);
    expect(fv).toMatch(/mod && e\.key\.toLowerCase\(\) === "g"/);
  });
  it("the phone is read and search only", () => {
    const fv = code("components/files/FileView.tsx");
    expect(fv).toContain("{sel && !editing && !p.readOnly && doc?.text != null && (");
  });
});

describe("the ticket a session came from, on the bottom bar", async () => {
  const { ticketItem, TICKET_MOVED_SHOWN_S } = await import("../components/bars/items/session/sessionItemModel");
  const t = { key: "sc-123", name: "Fix the login loop", state: "In review", url: "https://tracker.test/s/123", moved_at: 0 };
  it("names it and its state, and opens it", () => {
    expect(ticketItem(t, 1000)).toEqual({
      text: "sc-123 · In review",
      tip: "sc-123: Fix the login loop · In review. Click to open it",
      moved: false,
      url: "https://tracker.test/s/123",
    });
  });
  it("says it moved for half an hour after a move on the board", () => {
    expect(ticketItem({ ...t, moved_at: 1000 }, 1000 + 60)?.text).toBe("sc-123 · moved to In review");
    expect(ticketItem({ ...t, moved_at: 1000 }, 1000 + TICKET_MOVED_SHOWN_S + 1)?.text).toBe("sc-123 · In review");
  });
  it("is absent for a session that came from no ticket", () => {
    expect(ticketItem(null, 0)).toBeNull();
    expect(ticketItem({}, 0)).toBeNull();
  });
});
