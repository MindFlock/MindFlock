// Pass 2 of the workspace sweep: small fixes, each pinned here.
import { describe, expect, it } from "vitest";
import SIDEBAR_CSS from "../components/sidebar/Sidebar.css?raw";

const rule = (css: string, sel: string): string => {
  const i = css.indexOf(sel + " {");
  return i < 0 ? "" : css.slice(i, css.indexOf("}", i));
};

describe("the rail's device header", () => {
  it("never cuts the name: a long host wraps in its own column, the counts stay on its line", () => {
    expect(rule(SIDEBAR_CSS, "#sidebar .device-group .dev-toggle")).toContain("flex-wrap: nowrap");
    const name = rule(SIDEBAR_CSS, "#sidebar .device-group .dev-name");
    expect(name).toContain("white-space: normal");
    expect(name).toContain("overflow-wrap: anywhere");
  });
});

import SIDEBAR_SRC from "../components/sidebar/Sidebar.tsx?raw";
import RAIL_EMPTY_SRC from "../components/sidebar/RailEmpty.tsx?raw";
import { RAIL_EMPTY_TEXT } from "../components/sidebar/railPin";

describe("the empty rail", () => {
  it("says so in one quiet line, not a second New button", () => {
    expect(RAIL_EMPTY_TEXT).toBe("No sessions yet — New (Alt+N) starts one.");
    // The rail draws RailEmpty when no session is open; with nothing in
    // Recently closed it is the one line and no button (finding 2 adds the
    // Reopen button only while something is closed).
    expect(SIDEBAR_SRC).toContain("{instancesRead && instances.length === 0 && <RailEmpty closed={closed} />}");
    const at = RAIL_EMPTY_SRC.indexOf("if (!rows.length)");
    expect(at).toBeGreaterThan(0);
    const block = RAIL_EMPTY_SRC.slice(at, RAIL_EMPTY_SRC.indexOf(");", at));
    expect(block).toContain('<p className="rail-empty" id="rail-empty">');
    // On a touch screen the (Alt+N) is left out (P5): lib/touch withoutKeys.
    expect(block).toContain("{withoutKeys(RAIL_EMPTY_TEXT)}");
    expect(block).not.toContain("<button");
    expect(rule(SIDEBAR_CSS, "#sidebar .rail-empty")).toContain("color: var(--muted)");
  });
});
