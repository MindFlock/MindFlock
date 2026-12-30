/** The corner card's new line (w152): the project its session serves, in
 * one short quiet line above the headline — its name and which point
 * ("Invoice export · point 5 of 6"); the point's own words, what happens
 * if you don't answer and the offer stay on the whole card in Needs you,
 * so the corner keeps no more text than before. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { cornerProject } = await import("../components/decisions/CornerCard");

const LINE = { id: "p-inv", name: "Invoice export", proposed: false, statement: { id: "s5", n: 5, of: 6, text: "Each invoice can be downloaded as a PDF" }, behind: "" };

describe("the corner's project line", () => {
  it("names the project and which point, without the point's words", () => {
    expect(cornerProject(LINE)).toBe("Invoice export · point 5 of 6");
  });
  it("a finish line not agreed yet says so", () => {
    expect(cornerProject({ ...LINE, proposed: 2 })).toBe("Invoice export · proposed point 5 of 6");
  });
  it("a project with no point yet: its name", () => {
    expect(cornerProject({ ...LINE, statement: null })).toBe("Invoice export");
  });
  it("no project: no line", () => {
    expect(cornerProject(null)).toBe("");
    expect(cornerProject(undefined)).toBe("");
  });
  it("is drawn above the headline, opening the project", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/\{!fold && proj && \(\s*<a className="corner-project" href=\{"#projects\/" \+ encodeURIComponent\(card\.project!\.id\)\}/);
    expect(src.indexOf('className="corner-project"')).toBeLessThan(src.indexOf('className="corner-headline"'));
    expect(src).not.toMatch(/corner-if-no|corner-offer/);
  });
});
