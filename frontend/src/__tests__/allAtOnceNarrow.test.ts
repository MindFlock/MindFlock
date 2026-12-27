/** "All at once" at 1024 px cut every row's words to one letter ("W..",
 * "A..", judge 4 daily 8): the list put name, words and age on one line in
 * a 320 px column. Under 560 px the list's rows go back to two lines, the
 * words under the name, so each row says what its card asks; wider, the
 * list keeps its one line. The vitest environment cannot lay CSS out, so
 * the rule itself is pinned. */

import { describe, expect, it } from "vitest";
import { css, cssRule } from "./sourceText";

const CSS = css("components/decisions/Decisions.css");
const narrow = (() => {
  const at = CSS.indexOf("@container dc-queue (max-width: 560px)");
  return at < 0 ? "" : CSS.slice(at, CSS.indexOf("\n}\n", at));
})();

describe("the list in a narrow column", () => {
  it("measures its own width", () => {
    expect(cssRule(CSS, ".dc-queue-col.is-full")).toContain("container: dc-queue / inline-size");
  });

  it("under 560 px puts the words on a line of their own, under the name", () => {
    expect(narrow).not.toBe("");
    expect(cssRule(narrow, ".dc-queue-col.is-full .dc-q-btn")).toContain("grid-template-columns: 16px minmax(0, 1fr) auto");
    const words = cssRule(narrow, ".dc-queue-col.is-full .dc-q-words");
    expect(words).toContain("grid-column: 2 / 4");
    expect(words).toContain("grid-row: 2");
    expect(words).toContain("white-space: normal");
  });

  it("wider, keeps one line a row", () => {
    expect(cssRule(CSS, ".dc-queue-col.is-full .dc-q-btn")).toContain("grid-template-columns: 16px minmax(120px, 200px) minmax(0, 1fr) auto");
  });
});
