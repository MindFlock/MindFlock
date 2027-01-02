/** Left over as a new person first sees it (Leftovers, next (2)): looked at
 * in a scratch preview with 0, 1 and 30 folders, at a desktop width and at
 * 390x844 (scripts/preview_scenarios/leftovers.py), with no docs. */

import { describe, expect, it } from "vitest";
import { TIDY_EMPTY, TIDY_INTRO } from "../components/tidy/tidyModel";
import VIEW from "../components/tidy/TidyView.tsx?raw";
import CSS from "../components/tidy/TidyView.css?raw";
import DC_CSS from "../components/decisions/Decisions.css?raw";

describe("Left over's first look", () => {
  it("says what the page is and what its two buttons do, in words a newcomer has", () => {
    expect(TIDY_INTRO).toMatch(/^What closed and deleted sessions left behind/);
    expect(TIDY_INTRO).toContain("Put back returns a folder to where it was");
    expect(TIDY_INTRO).toContain("Move to Trash sends it to your Trash");
    expect(TIDY_INTRO).toContain("MindFlock deletes nothing");
    // Phrases that needed the docs: a verb no button has, a row's parts.
    for (const t of [TIDY_INTRO, TIDY_EMPTY]) {
      expect(t).not.toMatch(/before you tidy|with why and one button/);
    }
    expect(TIDY_EMPTY).toMatch(/^Nothing left over\. When a session closes/);
    expect(VIEW).toContain("{TIDY_EMPTY}");
  });

  it("counts folders, not a bare number", () => {
    expect(VIEW).toContain('{noun ? " " + noun[count === 1 ? 0 : 1] : ""}');
    expect(VIEW.match(/noun=\{\["folder", "folders"\]\}/g)?.length).toBe(2);
  });

  it("offers Move all to Trash only for two or more: one folder has its own under More", () => {
    expect(VIEW).toMatch(/heldItems\.length > 1 && \(\s*<button[^>]*?\s*type="button"[\s\S]*?id="tidy-empty-all"/);
  });

  it("says how long ago each folder was put away, beside its size", () => {
    expect(VIEW).toContain('{h.at ? " · " + relTime(h.at) : ""}');
  });

  it("has no empty cell before every row, and no text against the window's edge", () => {
    expect(CSS).toMatch(/\.tidy-tick-none \{\s*display: none;/);
    expect(CSS).toMatch(/\.tidy-row \{\s*display: grid;\s*grid-template-columns: minmax\(0, 1fr\) auto;/);
    // The rail's edge drops the view's padding on the waiting tab only
    // (Decisions.css), so Left over needs no padding of its own.
    expect(CSS).not.toContain("needs-you-rail");
    expect(DC_CSS).toMatch(/body\.needs-you-rail #decisions-view\[data-tab="waiting"\] \{\s*padding-left: 0;/);
    expect(DC_CSS).not.toMatch(/body\.needs-you-rail #decisions-view \{/);
  });
});
