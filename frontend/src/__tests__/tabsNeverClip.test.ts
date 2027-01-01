/** A narrow window (390 px) scrolls a row that doesn't fit, never clips a
 * label (the lead's ruling, Leftovers, next): Your list's tabs cut "Done or
 * removed" at the edge, and the lower bar cut "Not done yet" and its count.
 * Measured in a scratch preview: the tab row 390 px of tabs in 366 px, the
 * bar's middle 133 px in 94 px, both scrolling now. */

import { describe, expect, it } from "vitest";
import MODAL from "../components/Modal.css?raw";
import BARS from "../components/bars/bars.css?raw";
import TABS from "../components/ui/DialogTabs.tsx?raw";

const rule = (css: string, sel: string) => {
  const i = css.indexOf(sel + " {");
  expect(i, sel).toBeGreaterThanOrEqual(0);
  return css.slice(i, css.indexOf("}", i));
};

describe("a row that doesn't fit scrolls", () => {
  it("a dialog's tabs scroll sideways, the hairline drawn inside the row", () => {
    const row = rule(MODAL, ".dlg-tabs");
    expect(row).toContain("overflow-x: auto;");
    expect(row).toContain("overflow-y: hidden;");
    expect(row).toContain("scrollbar-width: none;");
    // A border under a scrolling box clipped the active tab's underline.
    expect(row).not.toContain("border-bottom");
    expect(row).toContain("box-shadow: inset 0 -1px 0 var(--border);");
    const tab = rule(MODAL, ".dlg-tab");
    expect(tab).toContain("flex: none;");
    expect(tab).not.toContain("margin-bottom: -1px");
  });

  it("the edge with more tabs past it fades, and the tab shown is scrolled into the row", () => {
    for (const v of ["end", "start", "both"]) expect(MODAL).toContain(`.dlg-tabs[data-more="${v}"] {`);
    expect(TABS).toContain('const v = less && more ? "both" : more ? "end" : less ? "start" : "";');
    expect(TABS).toContain('row.addEventListener("scroll", edges, { passive: true });');
    expect(TABS).toContain("row.scrollLeft = Math.max(0, left - 12);");
    expect(TABS).toContain("ref={rowRef}");
  });

  it("the lower bar's middle, all folded and still too narrow, scrolls instead of clipping", () => {
    const mid = rule(BARS, '.mf-bar--lower[data-fold-all] .mf-bar-zone[data-zone="middle"]');
    expect(mid).toContain("overflow-x: auto;");
    expect(mid).not.toMatch(/overflow: hidden/);
  });
});
