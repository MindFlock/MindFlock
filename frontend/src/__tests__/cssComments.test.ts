/** style.css ships without our comments (vite.config.ts `stripCssComments`;
 * T-122, docs/qa/1.0-performance.md): they were 30 % of its bytes. The
 * rules stay as written; a legal comment and a quoted "/*" stay too. */

import { describe, expect, it } from "vitest";
import { stripCssComments } from "../../vite.config";

describe("stripCssComments", () => {
  it("drops comments and the blank lines they leave, nothing else", () => {
    const css = "/* a note\n   on two lines */\n.a {\n  color: red; /* why */\n}\n\n\n.b {\n  margin: 0;\n}\n";
    expect(stripCssComments(css)).toBe(".a {\n  color: red; \n}\n.b {\n  margin: 0;\n}\n");
  });
  it("keeps a legal comment", () => {
    expect(stripCssComments("/*! licence */\n.a{}")).toBe("/*! licence */\n.a{}");
  });
  it("never takes a quoted /* for a comment", () => {
    const css = '.a::before { content: "/* not a comment */"; }\n.b { content: \'*/\'; } /* gone */';
    expect(stripCssComments(css)).toBe('.a::before { content: "/* not a comment */"; }\n.b { content: \'*/\'; } ');
  });
  it("keeps an escaped quote inside a string", () => {
    const css = '.a { content: "say \\"/*\\""; } /* x */';
    expect(stripCssComments(css)).toBe('.a { content: "say \\"/*\\""; } ');
  });
});
