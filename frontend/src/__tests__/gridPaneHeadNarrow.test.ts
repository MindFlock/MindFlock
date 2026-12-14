/** UX unity pass (2026-12): three panes across at 1280 (heads near 325px)
 * cut names to "release-no…" while the controls kept every pixel. Under
 * 400px the controls give way before the name. docs/web-ui.md "The pane
 * header". */

import { describe, expect, it } from "vitest";
import { code, css } from "./sourceText";

describe("a narrow pane head keeps the name", () => {
  const sheet = () => css("components/grid/Pane.css");
  const block = () => {
    const s = sheet();
    const at = s.indexOf("@container (max-width: 400px) {");
    expect(at).toBeGreaterThan(-1);
    return s.slice(at, s.indexOf("\n}\n", at));
  };

  it("drops the grip, the Map count and Copy all (it is in the ⋯ too) under 400px", () => {
    expect(block()).toMatch(/\.pane-head \.grip,\s*\.pane-head \.tabs \.map-badge,\s*\.pane-head \.act\.copy-history \{\s*display: none;/);
    expect(code("lib/sessionMenu.ts")).toContain('key: "copy-history"');
  });

  it("gives the name a third of the head (about a dozen characters), after the 440px floor it replaces", () => {
    expect(block()).toMatch(/\.pane-head \.title \{\s*min-width: min\(7\.5rem, 33cqw\);/);
    const s = sheet();
    // Same specificity: the later rule wins, so it must come after the 2.25rem one.
    expect(s.indexOf("@container (max-width: 400px) {")).toBeGreaterThan(s.indexOf("min-width: 2.25rem;"));
  });

  it("the full name is one hover away", () => {
    expect(code("components/grid/Pane.tsx")).toContain('<span className="title" title={nameTip}>');
  });
});
