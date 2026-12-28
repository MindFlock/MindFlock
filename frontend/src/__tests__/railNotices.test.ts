/** The rail's notices are one line that opens (first-time judge, finding
 * 7): the wait line, the offline bar and the tip stacked three blocks over
 * the sessions. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TipRow, foldsNotices, noticesLine, TIP_ID } from "../components/sidebar/RailNotices";
import SIDEBAR from "../components/sidebar/Sidebar.tsx?raw";

describe("the rail's notices", () => {
  it("fold into one line from two up", () => {
    expect(foldsNotices(1)).toBe(false);
    expect(foldsNotices(2)).toBe(true);
    expect(noticesLine(3)).toBe("3 notices");
  });
  it("one notice is its own compact row; the tip is one line with its ×", async () => {
    const out = renderToStaticMarkup(h(TipRow));
    expect(out).toContain('class="rn-tip"');
    expect(out).toContain("The sidebar can show more, such as your saved prompts: click the gear at its bottom (Customize).");
    expect(out).toContain('aria-label="Dismiss hint"');
    const src = (await import("../components/sidebar/RailNotices.tsx?raw")).default;
    expect(src).toContain('if (!foldsNotices(rows.length)) return <div className="rail-notices">{rows[0].node}</div>;');
    expect(src).toContain("if (tip && hintsOn && !tipGone) rows.push(");
    void TIP_ID;
  });
  it("the sidebar draws them in one place, the footer no hint block", () => {
    expect(SIDEBAR).toContain("<RailNotices tip={!calm} />");
    expect(SIDEBAR).not.toContain("<MemoryWaitBar />");
    expect(SIDEBAR).not.toContain("<OfflineBar />");
    expect(SIDEBAR).not.toContain('<Hint id="customize"');
  });
  it("two or more: a button that says how many and what, closed until pressed", async () => {
    const src = (await import("../components/sidebar/RailNotices.tsx?raw")).default;
    expect(src).toContain('aria-expanded={open}');
    expect(src).toContain("{open && rows.map((r) => <div key={r.id}>{r.node}</div>)}");
  });
});
