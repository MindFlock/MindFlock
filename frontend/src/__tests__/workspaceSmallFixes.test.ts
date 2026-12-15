// Pass 2 of the workspace sweep: small fixes, each pinned here.
import { describe, expect, it } from "vitest";
import SIDEBAR_CSS from "../components/sidebar/Sidebar.css?raw";

const rule = (css: string, sel: string): string => {
  const i = css.indexOf(sel + " {");
  return i < 0 ? "" : css.slice(i, css.indexOf("}", i));
};

describe("the rail's device header", () => {
  it("never cuts the name: the counts drop under it, a long host wraps", () => {
    expect(rule(SIDEBAR_CSS, "#sidebar .device-group .dev-toggle")).toContain("flex-wrap: wrap");
    const name = rule(SIDEBAR_CSS, "#sidebar .device-group .dev-name");
    expect(name).toContain("white-space: normal");
    expect(name).toContain("overflow-wrap: anywhere");
  });
});
