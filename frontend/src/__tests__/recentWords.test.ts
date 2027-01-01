/** Recently closed in plain words (newcomer judge 3, "read twice" line 5):
 * "2 in use hidden", Delete next to Forget, "Delete unused worktrees". */

import { describe, expect, it } from "vitest";
import { notListedText, pruneLabel } from "../components/dialogs/RecentDialog";
import RECENT from "../components/dialogs/RecentDialog.tsx?raw";

describe("what the list leaves out", () => {
  it("says why a row is not listed, not that it is hidden", () => {
    expect(notListedText(2, 0)).toBe("not listed: 2 in use by running sessions");
    expect(notListedText(0, 1, "12 MB")).toBe("not listed: 1 the app keeps (12 MB)");
    expect(notListedText(2, 1)).toBe("not listed: 2 in use by running sessions, 1 the app keeps");
    expect(notListedText(0, 0)).toBe("");
    expect(RECENT).not.toContain(" hidden`");
  });
});

describe("the buttons say what they do to what", () => {
  it("the clean-up names its age", () => {
    expect(pruneLabel(7)).toBe("Put away folders unused for a week");
    expect(pruneLabel(14)).toBe("Put away folders unused for 14 days");
    expect(RECENT).not.toContain("Delete unused worktrees{");
    // It moves them to Left over › Put away: never "Delete" on the button.
    expect(RECENT).not.toContain('"Delete folders unused for "');
  });
  it("a row's two ways out: from the disk, or from the list", () => {
    expect(RECENT).toContain("Put away\n");
    expect(RECENT).not.toContain("Permanently");
    expect(RECENT).toContain("Remove from the list\n");
    expect(RECENT).not.toMatch(/>\s*Forget\s*</);
    expect(RECENT).not.toMatch(/>\s*Delete\s*</);
  });
});

describe("the list and Reopen first (newcomer judge 5, finding 6)", () => {
  const at = (needle: string) => {
    const i = RECENT.indexOf(needle);
    expect(i, needle).toBeGreaterThan(0);
    return i;
  };
  it("the sizes, the clean-up and Refresh come after the list", () => {
    const list = at('<div id="recent-list">');
    expect(at('id="recent-total"')).toBeGreaterThan(list);
    expect(at('id="recent-prune"')).toBeGreaterThan(list);
    expect(at('id="recent-refresh"')).toBeGreaterThan(list);
    // The question a delete asks sits beside the buttons that ask it.
    expect(at('id="recent-ask"')).toBeGreaterThan(at('id="recent-prune"'));
    // The filter is the first thing under the title.
    expect(at('id="recent-filter"')).toBeLessThan(list);
    // Reopen is a row's first button.
    const actions = RECENT.slice(at('<div className="recent-actions">'));
    expect(actions.indexOf("recent-reopen")).toBeLessThan(actions.indexOf("recent-wipe"));
  });
  it("nothing is red until you press it: only the question's Delete is", () => {
    const prune = RECENT.slice(RECENT.lastIndexOf("<button", at('id="recent-prune"')), at('id="recent-prune"'));
    expect(prune).not.toContain("btn-broken");
    expect(RECENT).not.toContain("btn-broken");
    expect(RECENT).toContain('className={ask.danger ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm"}');
  });
});
