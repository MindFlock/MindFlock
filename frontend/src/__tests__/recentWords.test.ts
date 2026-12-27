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
    expect(pruneLabel(7)).toBe("Delete folders unused for a week");
    expect(pruneLabel(14)).toBe("Delete folders unused for 14 days");
    expect(RECENT).not.toContain("Delete unused worktrees{");
  });
  it("a row's two ways out: from the disk, or from the list", () => {
    expect(RECENT).toContain("Delete from disk\n");
    expect(RECENT).toContain("Remove from the list\n");
    expect(RECENT).not.toMatch(/>\s*Forget\s*</);
    expect(RECENT).not.toMatch(/>\s*Delete\s*</);
  });
});
