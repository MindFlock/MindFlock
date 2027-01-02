/** The merged Recently-closed page's pure half — row identity and, above all,
 * the words its destructive sweep asks permission with.
 *
 * vitest here has no DOM, so the dialog itself is never rendered; these
 * functions are where the copy of an irreversible action can be pinned at all.
 * The server-side guarantees are asserted in tests/unit/test_workspaces.py. */

import { describe, it, expect } from "vitest";
import { code } from "./sourceText";
import {
  branchStaysLine,
  dirNote,
  entryLabel,
  projectNote,
  rowSearchFields,
  rowSortValue,
  sumBytes,
  whenText,
  type RecentRow,
} from "../components/dialogs/recentRows";

const row = (over: Partial<RecentRow> = {}): RecentRow => ({
  id: "id-1",
  source: "closed",
  name: "feature/x_ab12",
  path: "/w/feature/x_ab12",
  folder: "/w/feature/x_ab12",
  kind: "worktree",
  worktree: true,
  exists: true,
  ...over,
});

describe("entryLabel", () => {
  it("prefers the saved name, then the session's name, then the branch (judge 5 daily 11)", () => {
    const e = row({ branch: "feature/big-thing", title: "shortcut-21018" });
    expect(entryLabel(e, "rapisynth")).toBe("rapisynth");
    expect(entryLabel(e)).toBe("shortcut-21018");
    expect(entryLabel(row({ title: null, branch: "feature/big-thing" }))).toBe("feature/big-thing");
  });

  it("falls back to the directory name for a row that was never a session", () => {
    // The whole point of the merge: a leftover directory has no session
    // identity at all, and "(untitled)" would be a worse answer than its path.
    expect(entryLabel(row({ source: "disk", name: "pr-2623", title: null }))).toBe(
      "pr-2623"
    );
  });
});

describe("dirNote", () => {
  it("names the directory when the headline does not", () => {
    // Eight closed in-place sessions all read "main" otherwise.
    const e = row({ branch: "main", path: "/home/u/sitecheck-bot7", kind: "in-place" });
    expect(dirNote(e)).toBe("sitecheck-bot7");
  });

  it("stays quiet when the headline already contains it", () => {
    expect(dirNote(row({ name: "feature/x_ab12", path: "/w/feature/x_ab12" }))).toBe("");
  });
});

describe("rowSortValue", () => {
  it("dates closed sessions and leftover directories on ONE axis", () => {
    const closed = row({ last_used: 1000 });
    const disk = row({ source: "disk", last_used: 2000 });
    expect(rowSortValue(closed, "date")).toBe(1000);
    expect(rowSortValue(disk, "date")).toBe(2000);
  });

  it("returns null for a size that has not been computed yet", () => {
    // sortRows parks nulls at the bottom, so the list holds its order until the
    // ?sizes=1 pass lands instead of flickering row by row.
    expect(rowSortValue(row(), "size")).toBeNull();
    expect(rowSortValue(row({ size_bytes: 4096 }), "size")).toBe(4096);
  });
});

describe("rowSearchFields", () => {
  it("makes every badge the row SHOWS searchable", () => {
    const fields = rowSearchFields(
      row({ exists: false, in_place: true, provisioned: true }),
      "saved"
    ).filter(Boolean);
    for (const word of ["saved", "in-place", "provisioned", "copy of the repo gone"]) {
      expect(fields).toContain(word);
    }
    // A deleted row is found by where its folder is, never "repo gone".
    const del = rowSearchFields(row({ exists: true, wiped: true, held: true }), "").filter(Boolean);
    expect(del).toContain("deleted · its folder is in Left over");
    expect(del).not.toContain("copy of the repo gone");
  });
});

describe("the project folder", () => {
  const wt = row({
    path: "/home/u/.mindflock/worktrees/me/fix-login_18ea",
    branch: "me/fix-login",
    repo: "/home/u/work/_base_shop-api",
  });

  it("finds a worktree row by the folder it was cut from", () => {
    const hay = rowSearchFields(wt).filter(Boolean).join(" ").toLowerCase();
    expect(hay).toContain("shop-api");
    expect(hay).toContain("/home/u/work");
  });

  it("names the folder without MindFlock's own base-clone prefix", () => {
    expect(projectNote(wt)).toBe("shop-api");
    expect(projectNote(row({ path: "/x/wt", repo: "/home/u/code/site" }))).toBe("site");
  });

  it("says nothing when the row's own directory is the folder", () => {
    expect(projectNote(row({ path: "/home/u/code/site", repo: "" }))).toBe("");
    expect(projectNote(row({ path: "/home/u/code/site", repo: "/other/site" }))).toBe("");
  });
});

describe("sumBytes", () => {
  it("counts a shared directory once", () => {
    // A session and its copy produce two closed rows for ONE worktree (the
    // store dedupes on folder AND title), each sized by its own du.
    const rows = [
      row({ id: "a", size_bytes: 100 }),
      row({ id: "b", size_bytes: 100 }),
      row({ id: "c", path: "/w/other", size_bytes: 5 }),
    ];
    expect(sumBytes(rows)).toBe(105);
  });
});

describe("whenText", () => {
  it("dates a closed session by its close and a directory by its last touch", () => {
    const closedAt = new Date(Date.now() - 3 * 86400_000).toISOString();
    expect(whenText(row({ closed_at: closedAt }))).toBe("closed 3d ago");
    expect(
      whenText(row({ source: "disk", last_used: Date.now() / 1000 - 2 * 86400 }))
    ).toBe("used 2d ago");
  });

  it("says nothing rather than guessing when there is no timestamp", () => {
    expect(whenText(row({ closed_at: null }))).toBe("");
  });
});

describe("Recently closed › Refresh says when nothing changed", () => {
  const row = (id: string, at = 1) => ({ id, source: "closed", name: id, path: "/w/" + id, folder: "/w", kind: "worktree", closed_at: at }) as never;
  it("“Up to date” when the rows are the same ones, in any order", async () => {
    const { refreshNote } = await import("../components/dialogs/recentRows");
    expect(refreshNote([row("a"), row("b")], [row("b"), row("a")])).toBe("Up to date");
  });
  it("says what changed otherwise", async () => {
    const { refreshNote } = await import("../components/dialogs/recentRows");
    expect(refreshNote([row("a")], [row("a"), row("b")])).toBe("1 new");
    expect(refreshNote([row("a"), row("b")], [row("a")])).toBe("1 gone");
    expect(refreshNote([row("a")], [row("b"), row("c")])).toBe("2 new · 1 gone");
    // Nothing on screen before (the first load): nothing to compare.
    expect(refreshNote(null, [row("a")])).toBe("");
  });
  it("the dialog keeps the list while it reads again and shows the note in a polite status", () => {
    const src = code("components/dialogs/RecentDialog.tsx");
    expect(src).toContain('id="recent-refresh"');
    expect(src).toContain("refreshNote(before, after.rows)");
    expect(src).toMatch(/id="recent-note"[^>]*role="status"/);
  });
});

describe("Put away says the branch stays (judge 10 daily 5)", () => {
  const closed = (o: Record<string, unknown> = {}) =>
    ({ id: "rc1", source: "closed", name: "x", path: "/w/x", folder: "/w/x", kind: "worktree", worktree: true, exists: true, ...o }) as never;
  it("one row: with the number when its commits are nowhere else", () => {
    expect(branchStaysLine([closed()], [{ id: "rc1", title: "x", branch: "me/x", commits: 2 }])).toBe(
      "Its branch “me/x” stays, with its 2 commits that are nowhere else.\n"
    );
    expect(branchStaysLine([closed()], [])).toBe("Its branch and commits stay in the repository it came from.\n");
    expect(branchStaysLine([closed({ worktree: false })], [])).toBe("");
  });
  it("several rows: how many branches and commits", () => {
    const risks = [
      { id: "rc1", title: "x", branch: "me/x", commits: 1 },
      { id: "rc2", title: "y", branch: "me/y", commits: 2 },
    ];
    expect(branchStaysLine([closed(), closed({ id: "rc2" })], risks)).toBe("2 of their branches stay, with 3 commits that are nowhere else.\n");
    expect(branchStaysLine([closed(), closed({ id: "rc2" })], [])).toBe("");
  });
});
