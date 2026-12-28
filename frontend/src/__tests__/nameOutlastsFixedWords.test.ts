/** When a line is too narrow, the fixed words give way first and the name
 * stays (judge 8 finding 10): the route editor's title ("Run the tests,
 * commit, push, then oper" beside a full "Show in New"), the Canvas card
 * ("write-tests-list c", a stub of its branch), the sidebar's notices line
 * ("3 notices · Agents wait to start · Agents …"). The plan card's head is
 * the decision card's (components/decisions, out of this change's reach). */
import { describe, expect, it } from "vitest";
import { branchSaysName } from "../components/flights/SkyLine";

const raw = async (p: string) => (await import(/* @vite-ignore */ p + "?raw")).default as string;
const rule = (css: string, sel: string) => {
  const at = css.indexOf(sel + " {");
  expect(at, sel).toBeGreaterThanOrEqual(0);
  return css.slice(at, css.indexOf("}", at));
};

describe("a long name outlasts the fixed words beside it", () => {
  it("the route editor: Saved, Show in New and ⋯ wrap under the name before it is cut", async () => {
    const css = await raw("../components/routes/routeEditor.css");
    expect(rule(css, ".re-head")).toContain("flex-wrap: wrap");
    // Its basis is the name's width (the field sizes to it), so the row
    // breaks after it before it shrinks.
    expect(rule(css, ".re-title-edit")).toContain("flex: 1 1 auto");
    expect(rule(css, ".re-title-edit .re-title-input")).toContain("field-sizing: content");
    expect(rule(css, ".re-star")).toContain("flex: none");
  });

  it("the Canvas card leaves off a branch that only says the name again", async () => {
    expect(branchSaysName("crustacean/write-tests-list", "write-tests-list")).toBe(true);
    expect(branchSaysName("write-tests-list", "Write tests list")).toBe(true);
    expect(branchSaysName("feature/me", "billing-export")).toBe(false);
    expect(branchSaysName("", "x")).toBe(false);
    const src = await raw("../components/flights/SkyLine.tsx");
    expect(src).toContain("{row?.branch && !branchSaysName(row.branch, name) && (");
  });

  it("the sidebar's notices line: what they are first, the count a small mark after", async () => {
    const src = await raw("../components/sidebar/RailNotices.tsx");
    const folded = src.slice(src.indexOf("{open ? ("));
    expect(folded.indexOf('className="rn-fold-what"')).toBeLessThan(folded.indexOf('className="rn-fold-count"'));
    expect(folded).toContain('aria-label={line}');
    const css = await raw("../components/sidebar/BulkBar.css");
    expect(rule(css, ".rn-fold-what")).toContain("-webkit-line-clamp: 2");
    expect(rule(css, ".rn-fold-count")).toContain("flex: none");
  });
});
