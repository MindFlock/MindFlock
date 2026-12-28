/** Judge 2 D12: a long session name keeps its icon and its row: one line,
 * shortened in the middle. The name's box used to grow to the name's full
 * width, and the wrapping row put it on a line of its own under the icon. */
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { code, css, cssRule } from "./sourceText";
import { MidName } from "../components/sidebar/MidName";

describe("a long name in the rail", () => {
  it("the name's box has a ceiling that leaves line 1 room for the icon and the row's end", () => {
    const meta = cssRule(css("components/sidebar/SidebarRow.css"), ".inst .meta");
    expect(meta).toContain("max-width: calc(100% - 18px - var(--s2) - var(--row-end-room, 44px))");
    expect(meta).toContain("min-width: 0");
    // The row still wraps for line 2, so the ceiling is what keeps line 1.
    expect(cssRule(css("components/sidebar/SidebarRow.css"), ".inst-row")).toContain("flex-wrap: wrap");
  });

  it("every name is drawn by MidName: the head gives way, the end stays", () => {
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("<MidName text={shown} />");
    const html = renderToStaticMarkup(createElement(MidName, { text: "write-1-5-changelog-merged-prs" }));
    expect(html).toContain('class="mid-head"');
    // The tail is the name's last whole words, never part of one (judge 6
    // newcomer 2: "write-tests-ad…ving-dos").
    expect(html).toContain('<span class="mid-tail">merged-prs</span>');
    expect(renderToStaticMarkup(createElement(MidName, { text: "api-docs" }))).toBe("api-docs");
  });
});
