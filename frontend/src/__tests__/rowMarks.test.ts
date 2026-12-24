// A rail row's marks. The 1.0 row (SPEC §5.2) draws them in its hover card,
// where nothing folds; lib/rowMarks's measuring helpers stay pinned here for
// the window rows that still read them (WindowList actionsMode).
import { describe, expect, it } from "vitest";
import { actionsMode, chipsUnder, foldOrder, markIsBad, marksInline, marksToFold, markWords, NAME_FLOOR, railNarrow } from "../lib/rowMarks";
import WINDOWS_SRC from "../components/sidebar/WindowList.tsx?raw";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";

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
});

describe("the row's card draws its marks in the order a person acts on them", () => {
  const marks = ROW_SRC.slice(ROW_SRC.indexOf('<div className="rc-marks row-marks">'), ROW_SRC.indexOf("{/* end rc-marks */}"));
  it("inside one wrapper in the hover card, nothing folded", () => {
    expect(marks.length).toBeGreaterThan(0);
    expect(ROW_SRC).not.toContain("row-more");
    expect(ROW_SRC).not.toContain("measureMarks");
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
  it("a chip's own menu opens from the chip in the card", () => {
    for (const r of ["jobChipRef", "longChipRef", "slowChipRef"]) expect(ROW_SRC).toContain(`const b = anchorOf(${r}.current);`);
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
    // Window rows read it (the session row no longer measures its fit).
    expect(WINDOWS_SRC).toContain('actionsMode(railNarrow, onScreen) === "over" ? " acts-over" : ""');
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
