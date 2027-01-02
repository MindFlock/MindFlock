/** Recently closed in plain words (newcomer judge 3, "read twice" line 5):
 * "2 in use hidden", Delete next to Forget, "Delete unused worktrees". */

import { describe, expect, it } from "vitest";
import { notListedText } from "../components/dialogs/RecentDialog";
import { deletedBadge } from "../components/dialogs/recentRows";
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
  it("has no age sweep of its own: one age rule, Disk cleanup's (the cleanup story, T2-2)", () => {
    expect(RECENT).not.toContain("recent-prune");
    expect(RECENT).not.toContain("prune-worktrees");
    expect(RECENT).not.toMatch(/unused for/);
  });
  it("Put away keeps the row: the person's Put away, never a delete", () => {
    expect(RECENT).toContain("/api/kept-work/${encodeURIComponent(e.id)}/put-away");
    expect(RECENT).not.toContain("json: { wipe: true }");
    expect(RECENT).toContain('okLabel: "Put away"');
    expect(RECENT).not.toContain('okLabel: "Delete"');
    expect(RECENT).not.toContain("Delete failed");
    expect(RECENT).toContain("or put its folder away: it waits in Left over.");
  });
  it("a deleted row says where its folder is, and Reopen is its action", () => {
    expect(deletedBadge({ wiped: true, held: true, exists: true })).toBe("deleted · its folder is in Left over");
    expect(deletedBadge({ wiped: true, held: false, exists: true })).toBe("deleted · its folder is back");
    expect(deletedBadge({ wiped: true, held: false, exists: false })).toBe("deleted · its folder is gone");
    expect(deletedBadge({ wiped: false, exists: false })).toBe("");
    // A deleted row offers no Put away (its folder is in Left over already).
    expect(RECENT).toMatch(/function deletable\(e: RecentRow\): boolean \{\n  return e\.exists && !e\.tidied && !e\.wiped/);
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
  it("the sizes and Refresh come after the list", () => {
    const list = at('<div id="recent-list">');
    expect(at('id="recent-total"')).toBeGreaterThan(list);
    expect(at('id="recent-refresh"')).toBeGreaterThan(list);
    // The question a Put away asks sits beside the buttons that ask it.
    expect(at('id="recent-ask"')).toBeGreaterThan(at('id="recent-refresh"'));
    // The filter is the first thing under the title.
    expect(at('id="recent-filter"')).toBeLessThan(list);
    // Reopen is a row's first button.
    const actions = RECENT.slice(at('<div className="recent-actions">'));
    expect(actions.indexOf("recent-reopen")).toBeLessThan(actions.indexOf("recent-wipe"));
  });
  it("nothing is red until you press it", () => {
    expect(RECENT).not.toContain("btn-broken");
    expect(RECENT).toContain('className={ask.danger ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm"}');
  });
});
