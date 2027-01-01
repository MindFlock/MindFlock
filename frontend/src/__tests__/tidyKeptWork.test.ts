/** A closed session whose folder stays for work nobody saved is said once,
 * in Left over, with Open, Save it to its branch and Throw it away. */
import { describe, expect, it } from "vitest";
import { keptHead, keptLeft, leftoverCount, leftRunningLine, pinKeptLine } from "../components/tidy/tidyModel";
import { endedBadge } from "../components/dialogs/recentRows";
import VIEW from "../components/tidy/TidyView.tsx?raw";
import HOOK from "../components/tidy/useLeftovers.ts?raw";

const k = { changed: 2, untracked: 1, files: ["a.txt", "b.txt", "shots/one.png"] };

describe("work nobody saved in a closed session", () => {
  it("says what is there and that the folder stays", () => {
    expect(keptHead("nl-work")).toBe("“nl-work” was closed with work nobody saved");
    expect(keptLeft(k)).toBe(
      "2 changed files and 1 new file (a.txt, b.txt, shots/one.png). Its folder stays until you choose.",
    );
    expect(keptLeft({ changed: 0, untracked: 5, files: ["x"] })).toBe("5 new files (x, …). Its folder stays until you choose.");
  });

  it("says where saved work is once its folder went", () => {
    expect(keptLeft({ ...k, saved: true })).toBe(
      "2 changed files and 1 new file (a.txt, b.txt, shots/one.png). Its folder went; MindFlock kept them, and Open puts them back as they were.",
    );
    // Its one button is Open, which lays the work back.
    expect(VIEW).toMatch(/: k\.saved\s*\?\s*\{ label: "Open"/);
  });

  it("counts on the Left over tab", () => {
    const one = { id: "r", title: "t", folder: "/f", branch: "b", closed_at: 0, ...k };
    expect(leftoverCount({ count: 1, kept_work: [one] })).toBe(2);
  });

  it("offers the three ways out, throwing away only after asking", () => {
    for (const w of ["Open", "Save it to its branch", "Throw it away"]) expect(VIEW).toContain(w);
    expect(VIEW).toMatch(/state === "asking" && \(\s*<Confirm/);
    expect(HOOK).toContain('json: { confirm: true }');
  });
});

describe("what a close left running or kept", () => {
  it("says a program was left for the person, and why", () => {
    expect(
      leftRunningLine({ title: "w", pid: 41, command: "node", cwd: "/x", why: "it works in /x, outside the session's folder" }, "w"),
    ).toBe("node (pid 41) from “w” is still running: it works in /x, outside the session's folder. MindFlock left it for you.");
  });

  it("names the port of a program that serves one", () => {
    expect(
      leftRunningLine(
        { title: "w", pid: 41, start: 1, command: "python3", cwd: "/x", why: "it serves port 8000", serves: ["port 8000"] },
        "w",
      ),
    ).toBe("python3 from “w” is still running on port 8000. MindFlock never ends a program that serves a port by itself.");
  });

  it("names a kept pin by branch and repository", () => {
    expect(
      pinKeptLine({ repo: "/r/acme-api", ref: "refs/mindflock/merged/20200101/agent/w1", why: "its commits are on no branch, remote or tag any more" }),
    ).toBe(
      "agent/w1 in acme-api: kept, because its commits are on no branch, remote or tag any more. It stays until you delete it (git update-ref -d refs/mindflock/merged/20200101/agent/w1).",
    );
    expect(VIEW).toContain('id="tidy-left"');
  });

  it("names on Recently closed what a close ended", () => {
    expect(endedBadge(["node (pid 1)", "node (pid 2)", "vite (pid 3)", "make (pid 4)"])).toBe("ended node, vite +1");
  });
});

describe("a folder kept for files git doesn't track", () => {
  it("says the size of those files and of the folder", () => {
    expect(
      keptLeft({ changed: 0, untracked: 0, files: [], ignored: "It holds 7.3 GB of files git doesn't track, that exist nowhere else: too large to keep aside", bytes: 8 * 1024 ** 3 }),
    ).toBe("It holds 7.3 GB of files git doesn't track, that exist nowhere else: too large to keep aside. Its folder stays until you choose. The folder holds 8.00 GB.");
    expect(keptLeft({ ...k, bytes: 2048 })).toMatch(/until you choose\. The folder holds 2\.0 KB\.$/);
  });

  it("offers Open and Delete, never Save, and asks first", () => {
    expect(VIEW).toMatch(/!k\.saved && !k\.ignored && \(/);
    expect(VIEW).toMatch(/const main = gone\s*\?\s*\{ label: "Delete", title: "Ask before deleting", run: \(\) => setState\("asking"\) \}/);
    // 1.0: Delete moves the folder to Put away; Move to Trash there sends
    // it to the person's own Trash (judge 12: MindFlock deletes nothing).
    expect(VIEW).toContain("Move to Trash there sends it to your Trash");
  });
});

describe("a folder the tidy kept for another reason", () => {
  it("says that one reason and the size left", () => {
    expect(
      keptLeft({ changed: 0, untracked: 0, files: [], why: "It holds 1 file git ignores that exist nowhere else (.env)", bytes: 4096 }),
    ).toBe("It holds 1 file git ignores that exist nowhere else (.env). Its folder stays until you choose. The folder holds 4.0 KB.");
  });

  it("offers Put it away (its work kept), and Save or Throw away only for changes", () => {
    expect(VIEW).toContain("Put it away");
    expect(HOOK).toContain("/put-away");
    expect(VIEW).toMatch(/\{dirty && !k\.saved && !k\.ignored && \(/);
    expect(VIEW).toMatch(/\{dirty && !k\.saved && !gone && \(/);
    // Put it away is the one button of a folder still there with work in it.
    expect(VIEW).toMatch(/label: state === "putting" \? "Putting away…" : "Put it away"/);
  });

  it("a kept copy a Reopen couldn't put back: its reason, Delete only (no Open, no Put it away)", () => {
    const why = "A Reopen couldn't put back .env.local: a different file is there now";
    expect(keptLeft({ changed: 0, untracked: 0, files: [".env.local"], copy: true, why, bytes: 2048 })).toBe(
      why + ". They stay until you delete them. The folder holds 2.0 KB.",
    );
    expect(VIEW).toContain("const gone = k.ignored || k.copy;");
    expect(VIEW).toContain("{!k.copy && !k.saved && <button");
    expect(VIEW).toMatch(/const main = gone\s*\?/); // Delete, never Put it away
  });
});
