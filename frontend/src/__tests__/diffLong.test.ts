/** A long diff draws only the files near the view.
 *
 * Measured on a 200-file, 20,000-line diff (1 MB of text) in a 1500 px
 * window, headless Chrome: drawn whole it was 123,621 elements, one 633 ms
 * frozen frame on open, +100 MB of heap that stayed while the tab was hidden,
 * and 21 frames a second on the wheel. Drawn near the view: 4,420 elements,
 * no frame over 50 ms, +5 MB, 60 frames a second. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const { diffIsLong, lazyBodyHeight, DIFF_LAZY_LINES, DIFF_LINE_PX } = await import("../components/grid/DiffTab");

const seg = (n: number) => ({ lines: Array.from({ length: n }, () => "+x") });

describe("which diffs are long", () => {
  it("an everyday diff is drawn whole, as before", () => {
    expect(diffIsLong([])).toBe(false);
    expect(diffIsLong([seg(40), seg(300), seg(12)])).toBe(false);
    expect(diffIsLong([seg(DIFF_LAZY_LINES)])).toBe(false);
  });
  it("the lines of every file count together", () => {
    expect(diffIsLong([seg(DIFF_LAZY_LINES + 1)])).toBe(true);
    expect(diffIsLong(Array.from({ length: 200 }, () => seg(100)))).toBe(true);
  });
});

describe("the room a file holds while it is not drawn", () => {
  it("is a guess from its line count before it was ever drawn", () => {
    expect(lazyBodyHeight(0, 100)).toBe(100 * DIFF_LINE_PX);
    expect(lazyBodyHeight(0, 0)).toBe(DIFF_LINE_PX);
  });
  it("is what it measured once it has been drawn", () => {
    expect(lazyBodyHeight(5144, 100)).toBe(5144);
  });
});

describe("the Diff tab wires it", () => {
  const src = code("components/grid/DiffTab.tsx");
  it("only a long diff goes through the lazy body", () => {
    expect(src).toMatch(/\{long \? \(\s*<LazyBody lines=\{seg\.lines\.length\} keep=\{pinned === seg\.file\}>/);
    expect(src).toContain("const long = diffIsLong(segments);");
  });
  it("a note's jump draws its file even off screen", () => {
    expect(src).toMatch(/const showFile = useCallback\(\(f: string\) => \{\s*setPinned\(f\);/);
  });
  it("watches the pane's own scroll box, and keeps the measured height on the way out", () => {
    expect(src).toContain('root: el.closest(".pane-diff")');
    expect(src).toContain("measured.current = el.offsetHeight");
    expect(src).toContain("{drawn ? children() : null}");
  });
});
