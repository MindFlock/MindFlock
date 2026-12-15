// A rail row's marks beside its state chip (workspace sweep, 2026-12-14):
// one shows, the rest fold into "+N" whose menu says each in words, and the
// name keeps its first 12 characters — marks fold, then the state chip
// ellipsizes, before the name goes below that.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { foldOrder, markIsBad, markWords, NAME_FLOOR } from "../lib/rowMarks";
import { MoreMarksMenu } from "../components/sidebar/SidebarRow";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import ROW_CSS from "../components/sidebar/SidebarRow.css?raw";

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
    expect(ROW_SRC).toContain("const r = measureMarks(box, titleRef.current);");
    expect(ROW_SRC).toContain("new ResizeObserver(run)");
    expect(ROW_SRC).toContain('m.style.minWidth = floor ? Math.ceil(floor + Math.max(0, lead)) + "px" : "";');
    // Marks fold from the end (least urgent first) until the rest fit; the
    // state chip is never cut — the name gives way only if it alone can't fit.
    expect(ROW_SRC).toContain('while (n < order.length && !fits(n > 0)) present[order[n++]].setAttribute("data-folded", "");');
    expect(ROW_SRC).not.toContain("data-squeezed");
    // What still doesn't fit wraps under the name (a lone mark as itself);
    // the name gives way only when the state chip itself can't fit.
    expect(ROW_SRC).toContain("if (n === 1 && present.length === 1 && !fits(true)) {");
    expect(ROW_SRC).toContain("if (meta && title && chipWraps()) {");
  });
});

describe("the CSS", () => {
  it("the wrapper costs the row nothing; a folded mark is not drawn", () => {
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-marks \{\s*display: contents;/);
    expect(ROW_CSS).toMatch(/\.inst-row > \.row-marks > \[data-folded\] \{\s*display: none !important;/);
  });
  it("never cuts the state chip", () => {
    expect(ROW_CSS).not.toContain("data-squeezed");
  });

});
