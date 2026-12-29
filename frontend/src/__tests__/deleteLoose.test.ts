/** Delete never says a branch stays when it is a new branch that keeps the
 * commits (judge 12's final recheck). */
import { describe, expect, it } from "vitest";
import { boxLabel, keptBranchText, riskLine } from "../lib/deleteCheck";

const only = { title: "a", branch: "me/a", commits: 2, branch_commits: 0, loose: 2 };
const both = { ...only, commits: 3, branch_commits: 1 };

describe("a session whose only loose ends were made off its branch", () => {
  it("says they are kept on a branch of their own, ticked or not", () => {
    expect(riskLine([only])).toBe("2 commits made off its branch are kept on a branch of their own.");
    expect(boxLabel([only])).toBe("Also delete its branch");
    expect(keptBranchText([only], false)).toBe("2 commits kept on a branch of their own");
    expect(keptBranchText([only], true)).toBe("2 commits kept on a branch of their own");
  });
  it("keeps the usual words when the branch holds work too", () => {
    expect(riskLine([both])).toContain("stays unless you tick the box");
    expect(keptBranchText([both], true)).toBe("");
  });
});
