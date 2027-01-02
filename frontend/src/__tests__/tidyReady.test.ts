/** The Left over list on its own ("List, one click", 2026-12-30): closed
 * sessions' folders that can go, each with its size and why, the total you
 * would free, one Put away per row and "Put away all that are safe". */

import { describe, expect, it } from "vitest";
import {
  emptiedLine,
  emptyAllBody,
  emptyAllLabel,
  emptyBody,
  heldLine,
  dropPinBody,
  dropNoteBody,
  keptPinLine,
  leftoverCount,
  putBackLine,
  readyHead,
  removeAllLabel,
  removedLine,
  seenOf,
  shownPath,
  FORGET_TITLE,
  forgetBody,
  forgetAllBody,
  dropGroupBody,
  strayBody,
  forgetTitle,
  repoWords,
  reopenHere,
  startHere,
  START_HERE,
  TIDY_INTRO,
} from "../components/tidy/tidyModel";
import { BRANCH_WENT, deletedToastText } from "../lib/sessionActions";
import { inUseOthers, onlyOthers, othersText, shellBusy, shellBusyText } from "../lib/sessionActions";
import { rewindClonesText } from "../components/flights/FlywayCanvas";
import { ApiError } from "../api/client";
import ACTIONS from "../lib/sessionActions.ts?raw";
import VIEW from "../components/tidy/TidyView.tsx?raw";
import HOOK from "../components/tidy/useLeftovers.ts?raw";
import TODO from "../components/todo/TodoDialog.tsx?raw";
import LAZY from "../lazyPages.ts?raw";

const GB = 1024 ** 3;

describe("closed sessions' folders that can go", () => {
  it("says how many, the total, and the one button's total", () => {
    expect(readyHead(1, 0)).toBe("1 closed session's folder can go");
    expect(readyHead(3, 4.2 * GB)).toBe("3 closed sessions' folders can go, 4.20 GB in all");
    expect(removeAllLabel(4.2 * GB)).toBe("Put away all that are safe · 4.20 GB");
    expect(removeAllLabel(0)).toBe("Put away all that are safe");
  });

  it("says what a Remove did, and why one stayed", () => {
    expect(removedLine({ removed: [{ id: "a", title: "a", bytes: GB }], kept: {}, bytes: GB })).toBe(
      "Moved 1 folder (1.00 GB) to Put away, as they were. Put back brings any of them back; Move to Trash sends them to your Trash.",
    );
    expect(
      removedLine(
        { removed: [], kept: { b: "changes nobody committed: draft.txt" }, bytes: 0 },
        (id) => (id === "b" ? "fix-login" : id),
      ),
    ).toBe("fix-login stays: changes nobody committed: draft.txt.");
    expect(removedLine({ removed: [], kept: { b: "x", c: "y" }, bytes: 0 })).toBe(
      "2 stay, each no longer safe: open the list again to see why.",
    );
  });

  it("counts them in the Left over tab", () => {
    const ready = { items: [{ id: "a", title: "a", path: "/p", branch: "u/a", bytes: 1, why: "w" }] };
    expect(leftoverCount({ count: 1, teardowns: [], kept_work: [], ready })).toBe(2);
    expect(leftoverCount({ count: 1 })).toBe(1); // an older server
  });

  it("shows each row's size, why and Remove, and one button for all, through the server's judge", () => {
    expect(VIEW).toContain("<ReadyRow it={it}");
    // Grouped: folders, branches, programs still running, sessions still open.
    for (const g of ['name="Folders"', 'name="Branches"', 'name="Programs still running"', 'name="Sessions still open"'])
      expect(VIEW).toContain(g);
    expect(VIEW).toContain("{humanSize(it.bytes)}");
    expect(VIEW).toContain("{it.why}");
    expect(VIEW).toContain('id="tidy-remove-all"');
    expect(VIEW).toContain("removeReady(ids)");
    expect(HOOK).toContain('api<RemoveResult>("/api/leftovers/remove", { json: { ids } })');
  });
});

/** The holding folder (1.0, after judge 12): nothing is deleted in place,
 * and MindFlock deletes nothing at all: what goes waits under Put away,
 * with Put back, and Move to Trash sends it to the person's own Trash. */
describe("folders put away", () => {
  it("names the one button with the size it moves", () => {
    expect(emptyAllLabel(4.2 * GB)).toBe("Move all to Trash · 4.20 GB");
    expect(emptyAllLabel(0)).toBe("Move all to Trash");
  });

  it("says who moved a folder, and where it is when no Trash can take it", () => {
    expect(heldLine({ why: "You pressed Remove" })).toBe("You pressed Remove.");
    expect(heldLine({ why: "Its session was deleted", trash: true, trash_words: "" })).toBe(
      "Its session was deleted.",
    );
    expect(
      heldLine({
        why: "You put it away",
        trash: false,
        trash_words: "The Trash (/t) is on another disk than this folder, so MindFlock can't move it there. It is at /h/x: remove it yourself when you are sure",
      }),
    ).toBe(
      "You put it away. The Trash (/t) is on another disk than this folder, so MindFlock can't move it there. It is at /h/x: remove it yourself when you are sure.",
    );
  });

  it("says, in the dialogs, that it moves to the Trash and leaves the disk when you empty it (judge 12)", () => {
    expect(emptyBody({ bytes: GB })).toBe("Moves it to the Trash. It leaves your disk when you empty the Trash.");
    expect(emptyAllBody([{ trash: true, bytes: GB }, { trash: true, bytes: GB }])).toBe(
      "Moves them to the Trash (2.00 GB). They leave your disk when you empty the Trash.",
    );
    expect(emptyAllBody([{ trash: true, bytes: GB }, { trash: false, bytes: GB }])).toBe(
      "Moves it to the Trash (1.00 GB). It leaves your disk when you empty the Trash. 1 folder stays: no Trash is on its disk.",
    );
    // The walk's F3: a closed session whose Reopen needs this folder says
    // plainly that Reopen can no longer bring it back from the Trash.
    expect(emptyBody({ bytes: GB, reopen: { id: "d1", title: "docs-refresh" } })).toBe(
      "Moves it to the Trash. It leaves your disk when you empty the Trash. Reopen of docs-refresh can no longer bring its folder back unless you put it back from the Trash first.",
    );
    expect(emptyBody({ bytes: GB, reopen: null })).toBe("Moves it to the Trash. It leaves your disk when you empty the Trash.");
    expect(
      emptyAllBody([
        { trash: true, bytes: GB, reopen: { id: "a", title: "a" } },
        { trash: true, bytes: GB, reopen: { id: "b", title: "b" } },
        { trash: false, bytes: GB, reopen: { id: "c", title: "c" } },
      ]),
    ).toBe(
      "Moves them to the Trash (2.00 GB). They leave your disk when you empty the Trash. Reopen can no longer bring the folders of 2 closed sessions back unless you put them back from the Trash first. 1 folder stays: no Trash is on its disk.",
    );
    // Only the rows the dialog listed, and only those a Trash can take.
    expect(seenOf([{ id: "a", trash: true }, { id: "b", trash: false }, { id: "c" }])).toEqual({ a: 0, c: 0 });
  });

  it("says what a Put back and a Move to Trash did", () => {
    expect(putBackLine({ back: [{ id: "h1", path: "/p", note: "", title: "fix" }], kept: {} }, () => "fix")).toBe("fix is back in /p.");
    // One folder says where it is now, the home folder as ~ (its session
    // may be deleted: "where it was" named no place to look).
    expect(putBackLine({ back: [{ id: "h1", path: "/Users/sam/code/acme/release-notes", note: "", title: "r" }], kept: {} }, () => "release-notes")).toBe(
      "release-notes is back in ~/code/acme/release-notes.",
    );
    expect(putBackLine({ back: [{ id: "h1", path: "/home/sam/w", note: "", title: "r" }], kept: {} }, () => "w")).toBe("w is back in ~/w.");
    expect(putBackLine({ back: [{ id: "h1", path: "", note: "", title: "r" }], kept: {} }, () => "w")).toBe("w is back where it was.");
    expect(
      putBackLine({ back: [{ id: "a", path: "/p/a", note: "", title: "a" }, { id: "b", path: "/p/b", note: "", title: "b" }], kept: {} }),
    ).toBe("2 folders are back where they were.");
    const long = shownPath("/Users/sam/" + "x".repeat(80) + "/release-notes");
    expect(long.length).toBe(56);
    expect(long.startsWith("~/xx")).toBe(true);
    expect(long.endsWith("/release-notes")).toBe(true);
    expect(shownPath("/Users/samantha")).toBe("~");
    expect(shownPath("/Users/sam2/x")).toBe("~/x");
    expect(shownPath("C:\\Users\\sam\\w")).toBe("~\\w");
    expect(shownPath("c:\\users\\Sam\\w")).toBe("~\\w");
    expect(shownPath("C:/Users/sam/w")).toBe("~/w");
    expect(shownPath("D:\\Users\\sam\\w")).toBe("~\\w");
    expect(shownPath("D:\\work\\w")).toBe("D:\\work\\w");
    expect(shownPath("C:\\Users\\Public\\w")).toBe("C:\\Users\\Public\\w");
    expect(shownPath("C:\\Users\\Default")).toBe("C:\\Users\\Default");
    expect(shownPath("C:\\Users\\Publicity\\w")).toBe("~\\w");
    expect(shownPath("\\\\server\\share\\w")).toBe("\\\\server\\share\\w");
    expect(
      putBackLine({ back: [], kept: { h1: "something is at /p now" } }, () => "fix"),
    ).toBe("fix stays put away: something is at /p now.");
    expect(emptiedLine({ emptied: [{ id: "a", bytes: GB }], kept: {}, bytes: GB })).toBe(
      "Moved 1 folder to the Trash (1.00 GB). It leaves your disk when you empty the Trash.",
    );
    expect(emptiedLine({ emptied: [], kept: { a: "no Trash" }, bytes: 0 })).toBe("1 not moved: no Trash.");
    // One by its name, several counted (the lead's ruling).
    expect(emptiedLine({ emptied: [{ id: "a", bytes: GB }], kept: {}, bytes: GB }, () => "search-index")).toBe(
      "Moved search-index to the Trash (1.00 GB). It leaves your disk when you empty the Trash.",
    );
    expect(emptiedLine({ emptied: [{ id: "a", bytes: GB }, { id: "b", bytes: GB }], kept: {}, bytes: 2 * GB }, () => "x")).toBe(
      "Moved 2 folders to the Trash (2.00 GB). They leave your disk when you empty the Trash.",
    );
    expect(VIEW).toContain("emptiedLine(await emptyHeld(ids, seenOf(heldItems), anyway), heldName)");
    // The last folder going empties the list: the line stays, above the
    // empty state (the walk at 390 jumped to "Nothing left over" unsaid).
    // One result line (with Start a session here when it offers one),
    // drawn in both: above the empty state and in the list.
    const emptyAt = VIEW.indexOf('id="tidy-empty"');
    expect(VIEW.split('id="tidy-result"').length - 1).toBe(1);
    expect(VIEW.split("{resultBox}").length - 1).toBe(2);
    const firstResult = VIEW.indexOf("{resultBox}");
    expect(firstResult).toBeGreaterThan(VIEW.indexOf(") : !anything ? ("));
    expect(firstResult).toBeLessThan(emptyAt);
    expect(VIEW).not.toContain("Empty again");
    expect(VIEW).not.toContain("destructive\n                    onConfirm={() => void empty(");
  });

  it("is a group with Put back per row and Move to Trash asked first, through the owner's routes", () => {
    expect(VIEW).toContain('name="Put away"');
    expect(VIEW).toContain('id="tidy-empty-all"');
    expect(VIEW).toContain("<HeldRow");
    expect(VIEW).toContain('setEmptyAsk("*")'); // the group's Empty only asks
    expect(VIEW).toContain('onConfirm={() => void empty("all", "*empty")}');
    expect(HOOK).toContain('"/api/leftovers/put-back"');
    expect(HOOK).toContain('"/api/leftovers/empty"');
    expect(VIEW).toContain("emptyHeld(ids, seenOf(heldItems), anyway)");
    expect(HOOK).toContain("{ all: true, seen }");
  });
});

describe("the commits MindFlock keeps (judges 10, 11, 12)", () => {
  it("says why a commit is kept when the server says", () => {
    expect(
      keptPinLine({
        title: "w1",
        path: "/w/u/w1",
        why: "w1 went to the Trash; its commit lives in the repository, so MindFlock still keeps it",
        words: "1 commit only this pin holds. A Drop deletes the pin only: git deletes it at its own next clean-up (git gc)",
      }),
    ).toBe(
      "w1 went to the Trash; its commit lives in the repository, so MindFlock still keeps it. 1 commit only this pin holds. A Drop deletes the pin only: git deletes it at its own next clean-up (git gc).",
    );
  });
  it("lists a kept pin with what a Drop takes, and asks naming it", () => {
    const p = {
      ref: "refs/mindflock/held/abc",
      repo: "/r/.git",
      sha: "0123456789abcdef",
      path: "/w/u/w1",
      title: "",
      only: 2,
      words: "2 commits only this pin holds: they go with a Drop",
    };
    expect(keptPinLine(p)).toBe(
      "w1 went back, but its commit was on no branch, so MindFlock still keeps it. 2 commits only this pin holds: they go with a Drop.",
    );
    expect(dropPinBody(p)).toBe(
      "Only the pin is deleted now. 2 commits only it holds (012345678) go when git next cleans up (git gc). Nothing else is touched.",
    );
    expect(dropPinBody({ ...p, only: 0 })).toBe(
      "A local branch, a tag or another kept pin has its commit (012345678) too: only the pin is deleted.",
    );
  });
  it("sends the count the dialog named, and the view disables Drop when it can't tell", () => {
    expect(HOOK).toContain('"/api/leftovers/drop-pin", { json: { ref, seen: Math.max(0, seen) } }');
    expect(VIEW).toContain("disabled={dropping || unsure}");
    expect(VIEW).toContain('id="tidy-kept-pins"');
  });
  it("lists a worktree note kept for its submodules, and its Drop names it (judge 13)", () => {
    expect(dropNoteBody({ name: "w1" })).toBe(
      "Deletes the history of w1's submodules that git kept in the repository after w1 went to the Trash: commits in them that were never pushed are lost. Nothing else is touched.",
    );
    expect(HOOK).toContain('"/api/leftovers/drop-note", { json: { note, seen } }');
    expect(VIEW).toContain("dropKeptNote(n.admin, n.name)");
    expect(VIEW).toContain("<KeptNoteRow n={n} />");
  });
});

describe("judge 14: what MindFlock can't see, clones, the Shell tab", () => {
  it("W1: a folder no longer in the Trash is a row with one press, Forget it", () => {
    expect(VIEW).toContain('name="No longer in the Trash"');
    expect(VIEW).toContain("Forget it");
    expect(VIEW).toContain("Forget all");
    expect(HOOK).toContain('"/api/leftovers/forget"');
    expect(FORGET_TITLE).toContain("its commits are kept first");
  });

  it("W5: every row says where its commits are; a clone's leave with it", () => {
    expect(heldLine({ why: "You removed it", commits: "A whole clone: commits never pushed exist only in it" })).toBe(
      "You removed it. A whole clone: commits never pushed exist only in it."
    );
    expect(emptyBody({ clone: true })).toContain("leave with it when you empty the Trash");
    expect(emptyBody({ clone: false })).toBe("Moves it to the Trash. It leaves your disk when you empty the Trash.");
  });

  it("W2: a Delete whose Shell tab still runs programs names them and asks", () => {
    const err = new ApiError(409, "shell busy", { error: "shell busy", programs: ["npm"], detached: ["caffeinate"] });
    const busy = shellBusy(err);
    expect(busy).toEqual({ programs: ["npm"], detached: ["caffeinate"], here: [], others: [] });
    expect(shellBusyText(busy!)).toBe(
      "Its Shell tab is still running npm. They're yours: Delete ends them only if you say so. caffeinate was detached to keep running, so it keeps running either way."
    );
    expect(shellBusy(new ApiError(409, "x", { error: "folder in use", sessions: [] }))).toBeNull();
    expect(ACTIONS).toContain('label: "End them and delete"');
    expect(ACTIONS).toContain("end_shell: true");
  });
});

describe("judge 15: Forget's cost, strays, Commits kept groups, the folder that moves", () => {
  it("X2: Forget asks first, in plain words, and never says nothing is lost", () => {
    expect(forgetBody({ repo: "/r/app", bin: "Trash" })).toBe(
      "If this folder still exists (in the Trash, or moved somewhere), it stops being a git checkout when git next cleans up its worktrees (git worktree prune, or a git gc after 3 months). Its files stay as they are. Its commits and what was staged stay in the app repository, under Commits kept."
    );
    expect(forgetAllBody([{ repo: "/r/a" }, { repo: "/r/a" }])).toContain("stay in the a repository, under Commits kept.");
    expect(forgetAllBody([{ repo: "/r/a" }, { repo: "/r/b" }])).toContain("stay in their repositories");
    expect(VIEW).toContain("forgetBody(f)");
    expect(VIEW).toContain("title={forgetTitle(f)}");
    expect(VIEW).toContain('verb="Forget it"');
    expect(VIEW).not.toMatch(/nothing is lost/i);
    expect(VIEW.match(/onClick=\{onForget\}/g)).toBeNull(); // the row's button only asks
  });

  it("X2: a folder without its record gets a row with Move to Trash only", () => {
    expect(VIEW).toContain('name="Without a record"');
    expect(VIEW).toContain("trashStray(f.id, f.name, anyway)");
    expect(HOOK).toContain('"/api/leftovers/stray-trash"');
    expect(strayBody()).toContain("Moves it to the Trash");
  });

  it("X4: one row and one Drop per held record, naming the count and the newest commit", () => {
    expect(dropGroupBody({ only: 40, newest: "amend 39", count: 41 })).toBe(
      "Only the pins are deleted now. 40 commits only they hold, the newest “amend 39”, go when git next cleans up (git gc). Nothing else is touched."
    );
    expect(dropGroupBody({ only: 0, newest: "x", count: 3 })).toBe(
      "A local branch, a tag or another kept pin has these commits too, the newest “x”: only the 3 pins are deleted."
    );
    expect(VIEW).toContain("p.group ? <KeptGroupRow p={p} /> : <KeptPinRow p={p} />");
    expect(HOOK).toContain("json: { group, seen: Math.max(0, seen) }");
    expect(VIEW).not.toContain("Drop all");
  });

  it("X5: what would keep running in the folder that moves is named on the same card", () => {
    const err = new ApiError(409, "shell busy", { error: "shell busy", programs: [], detached: [], here: ["node"] });
    const busy = shellBusy(err)!;
    expect(busy.here).toEqual(["node"]);
    expect(shellBusyText(busy)).toBe(
      "node is still running in this folder, and would keep writing into it in the Trash. Delete ends it only if you say so."
    );
    expect(shellBusyText({ programs: ["vim"], detached: [], here: ["node", "make"] })).toBe(
      "Its Shell tab is still running vim. They're yours: Delete ends them only if you say so. node, make are still running in this folder, and would keep writing into it in the Trash. Delete ends them only if you say so."
    );
  });
});

describe("judge 16: the Trash dialog says no more than the search saw", () => {
  it("Y3: a folder that may hold a clone says so; one that holds one names it", () => {
    expect(emptyBody({ clone: true, commits: "May hold a whole clone (not all of it was searched): commits never pushed could exist only in it" })).toBe(
      "Moves it to the Trash. It may hold a whole clone (not all of it was searched): commits never pushed could exist only in it, and would leave with it when you empty the Trash."
    );
    expect(emptyBody({ clone: true, commits: "Holds a whole clone (.venv/src/lib): commits never pushed exist only in it" })).toBe(
      "Moves it to the Trash. It holds a whole clone (.venv/src/lib): commits in it that were never pushed exist only there, and leave with it when you empty the Trash."
    );
    expect(emptyBody({ clone: true, commits: "A whole clone: commits never pushed exist only in it" })).toContain("It is a whole clone");
  });

  it("Y1: a Rewind's toast names what it kept of a nested clone", () => {
    expect(rewindClonesText(["kept 3 files of vendor/lib, another git clone inside this folder"])).toBe(
      " (kept 3 files of vendor/lib, another git clone inside this folder)"
    );
    expect(rewindClonesText(undefined)).toBe("");
    expect(rewindClonesText([])).toBe("");
  });
});

describe("judge 17: programs MindFlock didn't start, in a folder that moves", () => {
  const SAID = "Also in use by programs MindFlock didn't start: zsh, vim. They keep running; the folder moves under them.";

  it("Z2: a Delete names them, never ends them, and offers Delete anyway", () => {
    const err = new ApiError(409, "in use", { error: "in use", programs: [], detached: [], here: ["vim", "zsh"], others: ["zsh", "vim"] });
    const busy = shellBusy(err)!;
    expect(busy.others).toEqual(["zsh", "vim"]);
    expect(shellBusyText(busy)).toBe(SAID);
    expect(onlyOthers(busy)).toBe(true);
    expect(ACTIONS).toContain('label: "Delete anyway"');
    expect(ACTIONS).toContain("anyway: true");
  });

  it("Z2: with the session's own programs too, both are named and End them and delete stays", () => {
    const busy = shellBusy(
      new ApiError(409, "shell busy", { error: "shell busy", programs: ["npm"], detached: [], here: ["node", "vim"], others: ["vim"] })
    )!;
    expect(onlyOthers(busy)).toBe(false);
    expect(shellBusyText(busy)).toBe(
      "Its Shell tab is still running npm. They're yours: Delete ends them only if you say so. node is still running in this folder, and would keep writing into it in the Trash. Delete ends it only if you say so. Also in use by programs MindFlock didn't start: vim. They keep running; the folder moves under them."
    );
  });

  it("Z2: Move to Trash names them with Move anyway; nothing else is read as in use", () => {
    expect(othersText(["zsh", "vim"])).toBe(SAID);
    expect(inUseOthers(new ApiError(409, "in use", { error: "in use", others: ["zsh"], in_use: { a: ["zsh"] } }))).toEqual(["zsh"]);
    expect(inUseOthers(new ApiError(409, "x", { error: "folder in use", sessions: [] }))).toBeNull();
    expect(inUseOthers(new Error("x"))).toBeNull();
    expect(VIEW).toContain('verb="Move anyway"');
    expect(VIEW.match(/body=\{othersText\(/g)?.length).toBe(2);
    expect(HOOK).toContain("...(anyway ? { anyway: true } : {})");
  });

  it("Z2: no words promise that nothing runs there", () => {
    for (const src of [VIEW, ACTIONS]) expect(src).not.toMatch(/nothing (else )?is running (here|in (this|its) folder)/i);
  });
});

describe("Left over's page loads on first open", () => {
  it("TidyView is in lazyPages, and nothing in app.js imports it (tests/unit/test_bundle_budget.py)", () => {
    expect(LAZY).toContain('export { TidyView } from "./components/tidy/TidyView";');
    expect(TODO).not.toMatch(/from "\.\.\/tidy\/TidyView"/);
    expect(TODO).toContain("const pages = usePagesChunk(true);");
  });
});


describe("judge pass F3-F7: Forget's words, one path, the next step, the branch that went", () => {
  it("F3: Forget names this computer's Trash, the repository by name, the session by its title", () => {
    expect(forgetBody({ repo: "/r/app", bin: "Recycle Bin" })).toContain("(in the Recycle Bin, or moved somewhere)");
    expect(forgetBody({ repo: "/r/app" })).toContain("(in the Trash, or moved somewhere)");
    expect(forgetAllBody([{ repo: "/r/a", bin: "Recycle Bin" }, { repo: "/r/b" }])).toContain("in the Recycle Bin");
    expect(repoWords("/private/var/x/repos/acme-api")).toBe("the acme-api repository");
    expect(repoWords("/srv/bare/acme.git/")).toBe("the acme.git repository");
    expect(repoWords("/srv/acme/.git")).toBe("the acme repository");
    expect(repoWords("C:\\code\\acme")).toBe("the acme repository");
    expect(repoWords("")).toBe("its repository");
    expect(forgetTitle({ name: "csv-export_18f6c2f1aae04c28", title: "csv-export" })).toBe("Forget csv-export?");
    expect(forgetTitle({ name: "w1" })).toBe("Forget w1?");
  });

  it("F5: the result says the path as the server spells it (~), one spelling everywhere", () => {
    const r = { back: [{ id: "h", path: "/private/var/folders/x/home/.mindflock/worktrees/a/w_1", shown: "~/.mindflock/worktrees/a/w_1", note: "", title: "w" }], kept: {} };
    expect(putBackLine(r, () => "w")).toBe("w is back in ~/.mindflock/worktrees/a/w_1.");
  });

  it("F4: after a deleted session's folder came back, one button starts a session there", () => {
    const one = { back: [{ id: "h", path: "/home/sam/.mindflock/worktrees/a/w_1", note: "On its branch a/w again.", title: "w", start: true }], kept: {} };
    expect(startHere(one)).toEqual({ path: "/home/sam/.mindflock/worktrees/a/w_1", title: "w" });
    expect(putBackLine(one, () => "w")).toBe("w is back in ~/.mindflock/worktrees/a/w_1. On its branch a/w again. Its session is no longer in Recently closed.");
    expect(startHere({ back: [{ ...one.back[0], start: false }], kept: {} })).toBeNull();
    expect(startHere({ back: [one.back[0], { ...one.back[0], id: "h2" }], kept: {} })).toBeNull();
    expect(START_HERE).toBe("Start a session here");
    // The existing start, working in that folder on the branch it has out.
    expect(VIEW).toContain("postInstance({ title: startAt.title, repo_path: startAt.path, in_place: true }, \"\")");
    expect(VIEW).toContain('id="tidy-start-here"');
  });

  it("the cleanup story: after Put back, Reopen when its Recently closed row is still there", () => {
    const one = {
      back: [{ id: "h", path: "/home/sam/.mindflock/worktrees/a/w_1", note: "", title: "w", start: true, reopen: { id: "c1", title: "w" } }],
      kept: {},
    };
    expect(reopenHere(one)).toEqual({ id: "c1", title: "w" });
    // Start a session here only when there is no row to Reopen.
    expect(startHere(one)).toBeNull();
    expect(putBackLine(one, () => "w")).toBe("w is back in ~/.mindflock/worktrees/a/w_1.");
    expect(reopenHere({ back: [{ ...one.back[0], reopen: null }], kept: {} })).toBeNull();
    expect(reopenHere({ back: [one.back[0], { ...one.back[0], id: "h2" }], kept: {} })).toBeNull();
    expect(VIEW).toContain('id="tidy-reopen"');
    expect(VIEW).toContain("await reopenFromList(reopenAt)");
  });

  it("F6: the Delete toast says a branch went and that Put back brings it back", () => {
    expect(deletedToastText("w", false, null, BRANCH_WENT)).toBe("Deleted w: its folder is in Left over; its branch went too, and Put back brings it back");
    expect(ACTIONS).toContain("!!how.checked && (!!how.deleteBranch || !(how.risks || []).length)");
  });

  it("F7: the intro names deleted sessions too", () => {
    expect(TIDY_INTRO.startsWith("What closed and deleted sessions left behind")).toBe(true);
  });
});
