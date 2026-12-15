// A rail row's marks beside its state chip (workspace sweep, 2026-12-14):
// one shows, the rest fold into "+N" whose menu says each in words, and the
// name keeps its first 12 characters — marks fold, then the state chip
// ellipsizes, before the name goes below that.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { actionsMode, chipsUnder, foldOrder, markIsBad, marksInline, marksToFold, markWords, NAME_FLOOR, railNarrow, ROW_ACTIONS_W } from "../lib/rowMarks";
import WINDOWS_SRC from "../components/sidebar/WindowList.tsx?raw";
import { MoreMarksMenu } from "../components/sidebar/SidebarRow";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import ROW_CSS from "../components/sidebar/SidebarRow.css?raw";
import TASK_SRC from "../components/sidebar/TaskLine.tsx?raw";

describe("which marks fold", () => {
  it("the least urgent first, as they stop fitting", () => {
    expect(foldOrder([])).toEqual([]);
    expect(foldOrder([false, false, false])).toEqual([2, 1, 0]);
  });
  it("never one that says something went wrong", () => {
    expect(foldOrder([true, false, false])).toEqual([2, 1]);
    expect(foldOrder([false, true, false])).toEqual([2, 0]);
    expect(foldOrder([true])).toEqual([]);
  });
  it("keeps twelve characters of the name", () => {
    expect(NAME_FLOOR).toBe(12);
  });
});

describe("what a folded mark says", () => {
  it("its tooltip's first line, without the click hint", () => {
    expect(markWords({ title: "Checks failed (exit 1)\nClick to see them" })).toBe("Checks failed (exit 1)");
    expect(markWords({ title: "In its own window — click to show it" })).toBe("In its own window");
  });
  it("else its accessible name, else its text", () => {
    expect(markWords({ title: "", label: "shared branch", text: "⑂" })).toBe("shared branch");
    expect(markWords({ text: ":5173" })).toBe(":5173");
    expect(markWords({})).toBe("Mark");
  });
});

describe("a folded failure still reads red", () => {
  it("failed checks, a failing verdict, a stuck job are bad", () => {
    expect(markIsBad("stagechip checkchip s-interrupt")).toBe(true);
    expect(markIsBad("vchip v-fail")).toBe(true);
    expect(markIsBad("stagechip bgchip bg-stuck")).toBe(true);
  });
  it("ports, a long command, a shared branch, running checks are not", () => {
    expect(markIsBad("stagechip portchip port-local")).toBe(false);
    expect(markIsBad("stagechip bgchip bg-long")).toBe(false);
    expect(markIsBad("shared-branch-mark")).toBe(false);
    expect(markIsBad("stagechip checkchip s-provisioning")).toBe(false);
  });
  it("the +N takes the red when it holds one", () => {
    expect(ROW_SRC).toContain('(foldedMarksShown.some((f) => f.bad) ? " row-more-bad" : "")');
    expect(ROW_CSS).toMatch(/\.inst \.stagechip\.row-more\.row-more-bad \{[^}]*background: var\(--red\);/);
  });
});

describe("the +N menu", () => {
  const html = renderToStaticMarkup(
    createElement(MoreMarksMenu, {
      marks: [
        { words: "Checks failed", acts: false, bad: true },
        { words: "A command has run 71 min", acts: true, bad: false },
      ],
      onPick: () => {},
    }),
  );
  it("heads itself and says each mark, in the row's order", () => {
    expect(html).toContain("Also on this session");
    expect(html.indexOf("Checks failed")).toBeLessThan(html.indexOf("A command has run 71 min"));
  });
  it("makes a mark that does something a menu item, the rest plain lines", () => {
    expect(html).toMatch(/role="menuitem"[^>]*>.*A command has run 71 min/);
    expect(html).toMatch(/class="more-marks-line more-marks-bad">Checks failed</);
  });
});

describe("the row draws its marks in the order a person acts on them", () => {
  const marks = ROW_SRC.slice(ROW_SRC.indexOf('<span className="row-marks" ref={marksRef}>'), ROW_SRC.indexOf('className="stagechip row-more"'));
  it("inside one wrapper, before the +N", () => {
    expect(marks.length).toBeGreaterThan(0);
  });
  it("stuck job, checks, Verify, red zone, long command, slowed, peer, ports, own window, presence, shared branch, guests", () => {
    const order = [
      "{bg &&",
      "{extra.check && (",
      "<VerdictChip inst={inst} where=\"row\" />",
      "{rz && !pending && (",
      "{long && (",
      "{slowed && (",
      "{peer && (",
      "<PortChips inst={inst} />",
      "{popped && (",
      "<PresenceDots inst={inst} me={me} />",
      "{inst.shared_branch && (",
      "<GuestPills title={inst.title} />",
    ];
    const at = order.map((o) => marks.indexOf(o));
    expect(at.every((i) => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  });
  it("the +N names what it holds and opens a menu", () => {
    expect(ROW_SRC).toContain('aria-label={foldedMarksShown.length + " more: " + foldedMarksShown.map((f) => f.words).join("; ")}');
    expect(ROW_SRC).toContain("+{foldedMarksShown.length}");
    expect(ROW_SRC).toContain('label={"More about " + shown}');
  });
  it("a chip's own menu opened from the +N hangs under the +N", () => {
    for (const r of ["jobChipRef", "longChipRef", "slowChipRef"]) expect(ROW_SRC).toContain(`const b = anchorOf(${r}.current);`);
  });
  it("measures on every render and on resize, and floors the name's box", () => {
    expect(ROW_SRC).toContain("const r = measureMarks(box, titleRef.current, wordsRef.current);");
    expect(ROW_SRC).toContain("new ResizeObserver(run)");
    expect(ROW_SRC).toContain('m.style.minWidth = floor ? Math.ceil(floor + Math.max(0, lead)) + "px" : "";');
    // Marks fold by lib/rowMarks' decision against the sub-line's room, after
    // its words (and a chip that leads it).
    expect(ROW_SRC).toContain("const folded = marksToFold({");
    expect(ROW_SRC).toContain("room: sub.clientWidth,");
    expect(ROW_SRC).toContain("words: head + wordsW,");
    expect(ROW_SRC).not.toContain("data-squeezed");
    // The chip moves under the name, never the name below its floor; the
    // answer is the same wherever the chip is drawn (sums, not positions).
    expect(ROW_SRC).toContain("chipUnder = chipsUnder({");
    expect(ROW_SRC).toContain("setChipUnder(r.chipUnder);");
    // Hovering never changes the row's lines: the decisions use the chip as
    // it is drawn on hover (an offline chip's "↻ Restart" joins it then).
    expect(ROW_SRC).toContain('for (const el of remedies) el.style.display = "inline";');
    expect(ROW_SRC).toContain("chips: hovered,");
    expect(ROW_SRC).toContain('textWidth(title, title.textContent || "") - chipGrows;');
    expect(ROW_SRC).not.toContain("chipWraps");
  });
});

// Rail-row layout (2026-12-15): the marks used to be the row's own flex items
// on the name's line, so a tight line wrapped them onto a line of their own
// that started at the ROW's left edge, under the number and over the guide
// line. They now end the sub-line, at the name's edge.
describe("the sub-line holds the marks", () => {
  const sub = ROW_SRC.slice(ROW_SRC.indexOf('<div className="row-sub"'), ROW_SRC.indexOf("{wideRoll && rollEl}"));
  it("one line under the name: a chip that can't fit beside the name, the words, then the marks", () => {
    expect(sub.length).toBeGreaterThan(0);
    const at = ["{chipUnder && chipEl}", '<span className="row-sub-words" ref={wordsRef}>', '<span className="row-marks" ref={marksRef}>'].map((t) => sub.indexOf(t));
    expect(at.every((i) => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    // The status lines live there, not in the name's column any more.
    expect(sub).toContain('className={"lineage ship-line "');
    expect(sub).toContain("{wlineText}");
    const meta = ROW_SRC.slice(ROW_SRC.indexOf('<span className={"meta"'), ROW_SRC.indexOf("{!chipUnder && chipEl}"));
    expect(meta).not.toContain("ship-line");
    expect(meta).not.toContain("row-marks");
  });
  it("the +N ends the marks, so it wraps with them", () => {
    const marks = sub.slice(sub.indexOf('<span className="row-marks"'));
    expect(marks.indexOf('className={"stagechip row-more"')).toBeGreaterThan(marks.indexOf("<GuestPills title={inst.title} />"));
    expect(marks.indexOf('className={"stagechip row-more"')).toBeLessThan(marks.indexOf("</span>\n          </div>"));
  });
  it("starts at the name's measured edge, like the purpose under it", () => {
    expect(ROW_SRC).toContain('row.style.setProperty("--name-x", Math.round(x) + "px");');
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-sub \{[^}]*margin-left: var\(--name-x, var\(--name-indent, 16px\)\);/);
    expect(TASK_SRC).toContain('marginLeft: "var(--name-x, " + indent + "px)"');
  });
});

describe("marksToFold: what fits after the sub-line's words", () => {
  const m = (...ws: number[]) => ws.map((w) => ({ w, bad: false }));
  const base = { gap: 4, more: 24 };
  it("folds nothing when everything fits", () => {
    expect(marksToFold({ ...base, room: 300, words: 80, wordsFloor: 80, marks: m(50, 40) })).toEqual([]);
    expect(marksToFold({ ...base, room: 300, words: 0, wordsFloor: 0, marks: [] })).toEqual([]);
  });
  it("folds the least urgent first, with room for the +N", () => {
    // 80 + 4 + 60 + 4 + 50 + 4 + 40 = 242 > 200: fold the last (40), then the +N needs room too.
    expect(marksToFold({ ...base, room: 200, words: 80, wordsFloor: 80, marks: m(60, 50, 40) })).toEqual([1, 2]);
    expect(marksToFold({ ...base, room: 230, words: 80, wordsFloor: 80, marks: m(60, 50, 40) })).toEqual([2]);
  });
  it("never folds a mark that says something went wrong", () => {
    const marks = [{ w: 60, bad: true }, { w: 50, bad: false }, { w: 40, bad: true }];
    expect(marksToFold({ ...base, room: 150, words: 0, wordsFloor: 0, marks })).toEqual([1]);
  });
  it("keeps the words whole while folding makes room, then lets them shrink to their floor", () => {
    // Whole words (150) + both marks need 238 > 210: folding the last into a
    // +1 (24) makes 202, which fits — the words stay whole.
    expect(marksToFold({ ...base, room: 210, words: 150, wordsFloor: 70, marks: m(20, 60) })).toEqual([1]);
    // A bad mark can't fold: the words give way to their floor instead.
    expect(marksToFold({ ...base, room: 160, words: 150, wordsFloor: 70, marks: [{ w: 80, bad: true }] })).toEqual([]);
  });
  it("marks that can't follow the words take a line of their own and fold only against it", () => {
    const marks = [{ w: 90, bad: true }, { w: 60, bad: false }];
    // After 120px of words nothing fits; alone on a 200px line both do.
    expect(marksToFold({ ...base, room: 200, words: 120, wordsFloor: 120, marks })).toEqual([]);
  });
  it("draws a lone mark as itself, never as a +1", () => {
    expect(marksToFold({ ...base, room: 100, words: 90, wordsFloor: 90, marks: m(60) })).toEqual([]);
  });
});

describe("marksInline: a row with no sub-line words", () => {
  it("puts its marks on the name's line when all fit beside the whole name", () => {
    expect(marksInline(50, 60, 6)).toBe(true);
    expect(marksInline(50, 55, 6)).toBe(false);
    expect(marksInline(0, 200, 6)).toBe(false);
  });
});

// Mindflock's call (2026-12-15): keeping the ⋮ ✕ room on every row made
// most rows three lines at the default 260 px rail.
describe("where the ⋮ ✕ go: their room kept, or drawn over the name's line", () => {
  it("the rail is narrow while any row's chip would go under its name with the room kept", () => {
    expect(railNarrow([])).toBe(false);
    expect(railNarrow([false, false])).toBe(false);
    expect(railNarrow([false, true, false])).toBe(true);
  });
  it("wide rail: kept on every row; narrow rail: over, except on the selected row", () => {
    expect(actionsMode(false, false)).toBe("reserve");
    expect(actionsMode(false, true)).toBe("reserve");
    expect(actionsMode(true, false)).toBe("over");
    expect(actionsMode(true, true)).toBe("reserve");
  });
  it("is measured, not a breakpoint: each row says whether the kept room drops its chip", () => {
    expect(ROW_ACTIONS_W).toBe(56);
    expect(ROW_SRC).toContain("drops = chipsUnder({ ...fit, line: inner - (parseFloat(cs.paddingRight) - keeps) - (hoverable ? ROW_ACTIONS_W : 0) });");
    expect(ROW_SRC).toContain("noteRowFit(inst.title, r.drops);");
    expect(ROW_SRC).toContain('(actionsMode(railNarrow, focused === title) === "over" ? " acts-over" : "")');
    // Window rows follow the same rail, so the chips keep one column.
    expect(WINDOWS_SRC).toContain('actionsMode(railNarrow, onScreen) === "over" ? " acts-over" : ""');
  });
  it("over: no room kept, drawn on a backing that hides the chip's end, nothing moves", () => {
    // Only where a pointer hovers: touch keeps its own rule (the selected
    // row shows them in its line; a long press opens the menu).
    const hover = ROW_CSS.match(/@media \(hover: hover\) \{([\s\S]*?)\n\}/)![1];
    expect(hover).toMatch(/\.inst-row\.acts-over \{\s*--row-act-w: 0px;\s*\}/);
    expect(hover).toMatch(/\.inst-row\.acts-over > \.row-kebab:not\(:hover\):not\(\.open\),\s*\.inst-row\.acts-over > \.kill:not\(\.cleanup\):not\(:hover\) \{\s*background: var\(--panel-2\);/);
    expect(hover).toMatch(/\.inst-row\.acts-over > \.row-kebab::before \{[^}]*right: 100%;[^}]*linear-gradient\(to right, transparent, var\(--panel-2\)\);/);
    // Still inside the row's box: the same absolute slots as when kept.
    expect(hover).toMatch(/\.inst-row > \.kill \{\s*right: 4px;/);
    expect(ROW_CSS.replace(hover, "")).not.toContain(".inst-row.acts-over");
  });
});

describe("chipsUnder: the name keeps its floor, the chip moves", () => {
  it("stays on the name's line when the name at its floor and the chips fit", () => {
    expect(chipsUnder({ line: 200, lead: 22, name: 80, gap: 6, chips: [60] })).toBe(false);
  });
  it("leads the sub-line when they don't", () => {
    expect(chipsUnder({ line: 180, lead: 22, name: 80, gap: 6, chips: [94] })).toBe(true);
    expect(chipsUnder({ line: 300, lead: 22, name: 80, gap: 6, chips: [94, 80] })).toBe(false);
    expect(chipsUnder({ line: 180, lead: 22, name: 80, gap: 6, chips: [] })).toBe(false);
  });
});

describe("the CSS", () => {
  it("the marks sit on the sub-line, a folded one is not drawn, and an empty sub-line is no line", () => {
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-sub \{[^}]*flex: 1 0 100%;[^}]*order: 1;[^}]*flex-wrap: wrap;/);
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-sub > \.row-marks > \[data-folded\] \{\s*display: none !important;/);
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-sub:not\(:has\(> \.row-sub-words\)\):not\(:has\(> \.stagechip\)\)[^{]*\{\s*display: none;/);
    // No marks wrapper is a direct item of the row's lines any more.
    expect(ROW_CSS).not.toMatch(/\.inst-row > \.row-marks/);
  });
  it("marks with no words beside them go on the name's line, before the chip", () => {
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-sub\[data-inline\] \{\s*display: contents;/);
    expect(ROW_CSS).toMatch(/\.inst-row:has\(> \.row-sub\[data-inline\]\) > \.stagechip \{\s*order: 1;/);
  });
  // The owner (2026-12-15), on a selected lead row at 520 px: "overhang here
  // is bad" — the ✕ hung past the row's right edge into the rail's gutter.
  it("the ⋮ ✕ stay inside the row: nothing can widen it past the list", () => {
    expect(ROW_CSS).toMatch(/#sidebar #instance-list > \.inst \{[^}]*min-width: 0;[^}]*max-width: 100%;/);
    expect(ROW_CSS).toMatch(/\n\.inst-row \{\s*min-width: 0;\s*box-sizing: border-box;/);
    // Inside the row's right padding, which always holds their room.
    expect(ROW_CSS).toMatch(/\.inst-row > \.kill \{\s*right: 4px;/);
    expect(ROW_CSS).toMatch(/\.inst-row \{\s*--row-act-w: 56px;[\s\S]*?padding-right: calc\(4px \+ var\(--row-act-w\)\);/);
    // The lines under the name never overflow it: each is as wide as the
    // row less its indent (the roll-up's plain 16px margin on a 100% basis
    // overflowed by its margin).
    expect(ROW_CSS).toMatch(/\.inst-row > \.roll-line \{[^}]*margin-left: var\(--name-x, 16px\);\s*max-width: calc\(100% - var\(--name-x, 16px\)\);/);
    expect(ROW_CSS).toMatch(/\.inst \.inst-row > \.roll-line \{[^}]*max-width: calc\(100% - var\(--name-x, 16px\) \+ var\(--row-act-w\)\);/);
    expect(ROW_CSS).not.toMatch(/\.inst-row > \.roll-line \{[^}]*margin-left: 16px;/);
  });
  it("never cuts the state chip", () => {
    expect(ROW_CSS).not.toContain("data-squeezed");
  });

});
