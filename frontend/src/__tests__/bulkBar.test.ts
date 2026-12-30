/** The selection bar (T-174) and its styles, and the per-row checkbox that
 * is gone. First moved from tests/unit/test_frontend_bulk.py, which grepped
 * the built bundle; the bar left the top of the list for the lower bar. */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import { ALL_CODE } from "./sourceText";
import BAR from "../components/sidebar/SelectionBar.tsx?raw";
import BAR_CSS from "../components/sidebar/SelectionBar.css?raw";
import SIDEBAR from "../components/sidebar/Sidebar.tsx?raw";


describe("the selection bar", () => {
  it("is a lower-bar item, not a strip over the list", () => {
    expect(BAR).toContain('id: "lower.selection"');
    expect(BAR).toContain('bar: "lower"');
    expect(BAR).toContain('zone: "middle"');
    expect(BAR).toContain('<div className="mf-selbar" role="toolbar"');
    // Nothing above the list moves the rows down when a selection starts.
    expect(SIDEBAR).not.toContain("<BulkBar");
    expect(SIDEBAR).toContain('import "./SelectionBar";');
  });

  it("has no per-row bulk checkbox", () => {
    // 0.24's per-row bulk-select checkbox stays gone, and so does 1.0's tick
    // box (owner, 2026-12-29: "no need for the check box on the hover"): the
    // row itself is picked and highlighted (sidebar/Selection, rowPick).
    expect(ALL_CODE).not.toContain('class="bulk-cb"');
    expect(ALL_CODE).not.toContain('"bulk-cb"');
    expect(ALL_CODE).not.toContain("row-pick");
    expect(ALL_CODE).not.toContain("dev-pick");
  });

  it("is styled", () => {
    for (const sel of [".mf-selbar", ".mf-selbar-btn.is-off", ".mf-selbar-move > button"]) expect(BAR_CSS, sel).toContain(sel);
  });
});
