/** The row's Close question names the commits that exist nowhere else, as
 * the Put away confirm does (newcomer walk, N3). */

import { describe, expect, it } from "vitest";
import { closeAskBody, onlyHereWords } from "../lib/closeAsk";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";

describe("the Close question", () => {
  it("says what stays, and the commits only on this branch", () => {
    expect(closeAskBody(2, 1)).toBe(
      "Its 2 uncommitted changes stay in its folder, with the branch and its commits. 1 commit is only on this branch: not in main yet. Recently closed can reopen it.",
    );
    expect(onlyHereWords(3)).toBe("3 commits are only on this branch: not in main yet.");
  });
  it("claims nothing when none or not known", () => {
    const plain = "Its 1 uncommitted change stays in its folder, with the branch and its commits. Recently closed can reopen it.";
    expect(closeAskBody(1, 0)).toBe(plain);
    expect(closeAskBody(1, null)).toBe(plain);
  });
  it("the row asks the server while its question is up", () => {
    expect(ROW_SRC).toContain("body={closeAskBody(uncommitted, closeOnlyHere)}");
    expect(ROW_SRC).toContain("fetchDeleteCheck([title])");
  });
});
