/** Settings → Disk cleanup (components/settings/screens/Cleanup.tsx +
 * lib/cleanup.ts): the words for why an item goes or stays, the confirm
 * card's consequence for anything holding work (never window.confirm — the
 * desktop app has none), the screen's sections and its one collect button,
 * and the wiring that makes it reachable (nav, palette, assistant, toast). */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import screenSrc from "../components/settings/screens/Cleanup.tsx?raw";
import navSrc from "../components/settings/SettingsDialog.tsx?raw";
import toastsSrc from "../components/EventToasts.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const lib = await import("../lib/cleanup");
const { CleanupView } = await import("../components/settings/screens/Cleanup");
const { searchSettings } = await import("../components/palette/settingsSearch");
const { ASSISTANT_SETTINGS_SCREENS } = await import("../lib/assistantHost");
type Item = import("../lib/cleanup").CleanupItem;

const base: Item = {
  id: "a",
  path: "/h/.mindflock/worktrees/u/done_1",
  name: "u/done_1",
  kind: "worktree",
  repo: "/r",
  branch: "u/done",
  state: "safe",
  safe: true,
  ours: true,
  in_use: "",
  merged: "content",
  merged_into: "main",
  kept: [],
  size_bytes: 3 * 1024 ** 3,
  last_used: Date.now() / 1000 - 40 * 86400,
  session: "done",
  tracked_changes: 0,
  untracked_files: 0,
  unsaved_commits: 0,
};
const item = (o: Partial<Item>): Item => ({ ...base, ...o });

describe("the words", () => {
  it("says why a safe item goes", () => {
    expect(lib.whyLine(base)).toBe("Merged into main; nothing uncommitted.");
    expect(lib.whyLine(item({ merged: "pr" }))).toBe("Its PR merged; nothing uncommitted.");
    expect(lib.whyLine(item({ merged: "" }))).toContain("Its branch is kept");
  });

  it("lists every reason a kept item stays", () => {
    const it2 = item({ safe: false, state: "holds_work", kept: ["2 uncommitted changes", "used 3 days ago"] });
    expect(lib.whyLine(it2)).toBe("2 uncommitted changes; used 3 days ago.");
  });

  it("asks only for what holds work, and says where the work goes", () => {
    expect(lib.needsConfirm(base)).toBe(false);
    const wip = item({ safe: false, state: "holds_work", untracked_files: 1, kept: ["1 untracked file"] });
    expect(lib.needsConfirm(wip)).toBe(true);
    // 1.0 (after judge 8): nothing is deleted in place; the folder moves whole.
    expect(lib.confirmText(wip, "/h/.mindflock/kept-work")).toContain("moves whole, its work with it, to Left over");
    expect(lib.confirmText(item({ safe: false, unsaved_commits: 2 }))).toContain("branch u/done is kept");
    expect(lib.confirmText(item({ kind: "orphan", safe: false }))).toContain("can't be checked");
  });

  it("never offers Remove on something in use or locked", () => {
    expect(lib.canRemove(item({ in_use: "session 'x' (running)" }))).toBe(false);
    expect(lib.canRemove(item({ kept: ["locked in git"] }))).toBe(false);
    expect(lib.canRemove(item({ safe: false, kept: ["1 untracked file"] }))).toBe(true);
  });

  it("tells where removed work was saved", () => {
    const t = lib.removedText(base, {
      ok: true,
      saved: { dir: "/k/x", patch: "/k/x/changes.patch", bundle: "", kept_branch: "" },
      branch_deleted: "",
    });
    expect(t).toBe("Removed u/done_1. Uncommitted changes saved to /k/x/changes.patch.");
  });

  it("formats sizes and the summary", () => {
    expect(lib.humanBytes(3 * 1024 ** 3)).toBe("3.0 GB");
    expect(lib.humanBytes(null)).toBe("…");
    expect(lib.summaryLine({ count: 3, bytes: 4 * 1024 ** 3, safe_count: 1, safe_bytes: 3 * 1024 ** 3 })).toBe(
      "MindFlock made 3 of these: 4.0 GB. 1 can go safely to Left over (3.0 GB).",
    );
    // Worktrees MindFlock didn't make never inflate "mine" or "reclaimable".
    expect(
      lib.summaryLine({ count: 1, bytes: 1024, other_count: 82, other_bytes: 5 * 1024 ** 3, safe_count: 0, safe_bytes: 0 }),
    ).toBe(
      "MindFlock made 1 of these: 1.0 KB. Nothing can go right now. 82 other worktrees of the same repos (5.0 GB) are listed, never touched.",
    );
    expect(lib.summaryLine({ count: 1, bytes: 10, safe_count: 0, safe_bytes: 0 })).toContain("Nothing can go");
  });

  it("says in one line what MindFlock uses and frees by itself, and when", () => {
    const now = new Date(2026, 11, 29, 10, 0).getTime() / 1000;
    const at = new Date(2026, 11, 29, 10, 10).getTime() / 1000;
    const own = { used_bytes: 12 * 1024 ** 3, frees_bytes: 4 * 1024 ** 3, frees_by: at, frees_count: 3, mode: "auto" as const };
    const line = lib.ownLine(own, now);
    expect(line).toMatch(/^MindFlock uses 12 GB now\. It moves 4\.0 GB to Left over by itself \(3 finished folders\) by \S+/);
    expect(lib.ownLine({ ...own, frees_count: 0, frees_bytes: 0, frees_by: null }, now)).toBe(
      "MindFlock uses 12 GB now. Nothing more goes by itself right now.",
    );
    // Anything but auto: nothing goes by itself ("List, one click").
    for (const mode of ["off", "ask"] as const)
      expect(lib.ownLine({ ...own, mode }, now)).toBe(
        "MindFlock uses 12 GB now. Nothing goes by itself: Left over lists what can go, one press each.",
      );
    // Sizes still measured: never a number that quietly counts them as zero.
    expect(lib.ownLine({ ...own, used_bytes: null, frees_bytes: null }, now)).toContain("uses … now");
    expect(lib.byWhen(at + 86400, now)).toMatch(/^by tomorrow /);
    expect(lib.ownLine(undefined)).toBe("");
  });

  it("tells on-disk size from what a removal frees (hard-linked caches)", () => {
    expect(lib.sizeText(item({ size_bytes: 10 * 1024 ** 3, free_bytes: 1.7 * 1024 ** 3 }))).toBe(
      "10 GB on disk · 1.7 GB its own",
    );
    expect(lib.sizeText(item({ size_bytes: 1024 ** 3, free_bytes: 1024 ** 3 }))).toBe("1.0 GB");
    expect(lib.freeBytes(item({ free_bytes: undefined, size_bytes: 5 }))).toBe(5);
  });

  it("never sums a section whose sizes are still being measured", () => {
    const sized = item({ free_bytes: 1024 ** 3 });
    const pending = item({ id: "p", size_bytes: null, free_bytes: null });
    expect(lib.groupFreesText([sized])).toBe("1.0 GB");
    expect(lib.groupFreesText([sized, pending])).toBe("…");
    // A folder that is already gone has no size and doesn't hold it up.
    expect(lib.groupFreesText([sized, item({ ...pending, state: "missing" })])).toBe("1.0 GB");
    expect(lib.summaryLine({ count: 2, bytes: null, safe_count: 1, safe_bytes: null })).toBe(
      "MindFlock made 2 of these: …. 1 can go safely to Left over (…).",
    );
  });

  it("says what a running scan is doing", () => {
    const rep = (o: Partial<import("../lib/cleanup").CleanupReport>) =>
      ({ items: [], scanning: true, settings: { mode: "ask", after_days: 14 }, ...o }) as import("../lib/cleanup").CleanupReport;
    expect(lib.scanNote(rep({ scanning: false }))).toBe("");
    expect(lib.scanNote(rep({ items: null }))).toBe("");
    expect(lib.scanNote(rep({}))).toBe(" Checking again…");
    expect(lib.scanNote(rep({ sizing: true }))).toBe(" Measuring sizes…");
    expect(lib.scanNote(rep({ sizing: true, progress: { phase: "size", done: 3, total: 40 } }))).toBe(
      " Measuring sizes… 3/40",
    );
  });

  it("defaults the mode to Off; Automatic lives in Experimental, not yet proven", () => {
    expect(lib.cleanupModeOf(undefined)).toBe("off");
    expect(lib.cleanupModeOf("")).toBe("off");
    expect(lib.cleanupModeOf("ask")).toBe("ask");
    expect(lib.cleanupModeOf("auto")).toBe("auto");
    expect(lib.CLEANUP_MODES.map((m) => m.label)).toEqual(["Ask me", "Off"]);
    // Shown in Disk cleanup only while chosen, so it can be left from there.
    expect(lib.modeChoices("off").map((m) => m.value)).toEqual(["ask", "off"]);
    expect(lib.modeChoices("auto").map((m) => m.value)).toEqual(["auto", "ask", "off"]);
    expect(lib.AUTO_MODE.hint).toMatch(/^Not yet proven\./);
    expect(lib.AUTO_TIDY_CHIP).toBe("Not yet proven");
    expect(lib.AUTO_TIDY_LABEL.split(" ").length).toBeLessThanOrEqual(6);
    expect(lib.AUTO_TIDY_HELP.length).toBeLessThanOrEqual(80);
  });
});

function render(over: Partial<Parameters<typeof CleanupView>[0]> = {}) {
  const noop = () => {};
  return renderToStaticMarkup(
    createElement(CleanupView, {
      rep: {
        items: [
          base,
          item({ id: "b", name: "u/wip", state: "holds_work", safe: false, kept: ["1 untracked file"], untracked_files: 1 }),
          item({ id: "c", name: "u/live", state: "in_use", safe: false, in_use: "session 'live' (running)", kept: ["session 'live' (running)"] }),
        ],
        summary: { count: 3, bytes: 9 * 1024 ** 3, safe_count: 1, safe_bytes: 3 * 1024 ** 3 },
        scanning: false,
        settings: { mode: "ask", after_days: 14 },
        kept_dir: "/h/.mindflock/kept-work",
      },
      busy: "",
      asking: null,
      days: "14",
      onDays: noop,
      onSaveDays: noop,
      onMode: noop,
      onRefresh: noop,
      onCollect: noop,
      onRemove: noop,
      onCancel: noop,
      ...over,
    }),
  );
}

const facts = (o: Partial<import("../lib/cleanup").InspectFacts> = {}): import("../lib/cleanup").InspectFacts => ({
  path: "/h/.mindflock/worktrees/u/gone_1",
  name: "u/gone_1",
  files: 120,
  dirs: 9,
  bytes: 5 * 1024 ** 2,
  newest: 1_700_000_000,
  newest_file: "notes.md",
  work_files: 3,
  work_bytes: 2048,
  dependency_files: 117,
  symlinks: 0,
  mounts: [],
  complete: true,
  top: [{ name: "node_modules", dir: true, kind: "dependency", files: 117, bytes: 5 * 1024 ** 2 }],
  top_more: 0,
  work_sample: [{ path: "notes.md", bytes: 12, mtime: 1_700_000_000 }],
  git: {
    dot: "file",
    gitdir: "/r/.git/worktrees/gone_1",
    gitdir_exists: false,
    repo: "/r",
    repo_exists: true,
    branch: "u/gone",
    compare: { changed_count: 1, missing_count: 0, extra_count: 1, changed: ["a.py"], missing: [], extra: ["notes.md"] },
    notes: [],
  },
  verdict: "differs",
  safe: false,
  summary: ["120 files in 9 folders (5.0 MB).", "2 files differ from branch u/gone: 1 changed, 1 only here, 0 missing here."],
  ...o,
});
const gone = item({
  id: "g",
  path: "/h/.mindflock/worktrees/u/gone_1",
  name: "u/gone_1",
  kind: "orphan",
  state: "unchecked",
  safe: false,
  branch: "",
  size_bytes: 6 * 1024 ** 2,
  kept: ["git no longer lists it as a worktree of /r, so its files can't be checked"],
  unchecked_why: "unregistered",
});

describe("folders that can't be checked", () => {
  it("get their own section, never a plain Remove, and count in the summary", () => {
    expect(lib.STATE_LABEL.unchecked).toBe("Can't be checked");
    expect(lib.canRemove(gone)).toBe(false);
    const groups = lib.groupItems([base, gone]);
    expect(groups.map((g) => g.key)).toEqual(["safe", "unchecked"]);
    expect(groups[1].title).toContain("never moved by itself");
    expect(
      lib.summaryLine({ count: 2, bytes: 1, safe_count: 0, safe_bytes: 0, unchecked_count: 1, unchecked_bytes: 1024 }),
    ).toContain("1 can't be checked (1.0 KB): look inside each to decide.");
  });

  it("confirms in two steps naming the folder, its size and its work files", () => {
    const one = lib.uncheckedConfirm(gone, facts(), 1);
    expect(one.title).toBe("Put u/gone_1 (6.0 MB) away?");
    expect(one.body).toContain("120 files (5.0 MB), 3 of them look like work");
    expect(one.body).toContain("Move to Trash there sends it to your Trash");
    const two = lib.uncheckedConfirm(gone, facts(), 2);
    expect(two.title).toBe("Last check: move u/gone_1 to Left over?");
    expect(two.body).toContain("3 files that look like work and 6.0 MB");
    expect(two.confirmLabel).toBe("Move it");
  });

  it("says a move to the holding folder as one", () => {
    expect(lib.removedText(gone, { ok: true, held: true, branch_deleted: "" })).toBe(
      "Moved u/gone_1 to Left over, as it was.",
    );
  });

  it("says an unchecked folder's removal as the move it is, never a deletion", () => {
    expect(lib.removedText(gone, { ok: true, held: true, deleted: { files: 120, work_files: 3, bytes: 1024 } })).toBe(
      "Moved u/gone_1 to Left over, as it was.",
    );
  });
});

describe("the screen", () => {
  it("draws the summary, one collect button and the sections", () => {
    const html = render();
    expect(html).toContain("Disk cleanup");
    expect(html).toContain("Clean now: move 1 to Left over (3.0 GB)");
    expect(html).toContain("Can go to Left over");
    expect(html).toContain("Kept");
    expect(html).toContain("In use");
    // The mode is a ui/Segment (radio buttons): "Ask me" is the one checked.
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*>Ask me</);
    // One collect button on the whole screen (T-061 removed the ledger's twin).
    expect(html.split("Clean now").length - 1).toBe(1);
  });

  it("shows the list while the sizes are still being measured", () => {
    const html = render({
      rep: {
        items: [item({ size_bytes: null, free_bytes: null })],
        summary: { count: 1, bytes: null, safe_count: 1, safe_bytes: null },
        scanning: true,
        sizing: true,
        progress: { phase: "size", done: 0, total: 1 },
        settings: { mode: "ask", after_days: 14 },
      },
    });
    expect(html).toContain("u/done_1");
    expect(html).toContain("Measuring sizes… 0/1");
    expect(html).toContain('<span class="cleanup-size">…</span>');
    expect(html).not.toContain('<span class="cleanup-size">0 B</span>');
  });

  it("shows the app's own confirm card for an item holding work", () => {
    const wip = item({ id: "b", name: "u/wip", state: "holds_work", safe: false, kept: ["1 untracked file"], untracked_files: 1 });
    const html = render({ asking: wip });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Put u/wip away?");
    expect(html).toContain("Put away anyway");
    expect(html).toContain("Left over");
  });

  it("offers Look inside for a folder that can't be checked, and no Put away", () => {
    const html = render({
      rep: {
        items: [gone],
        summary: { count: 1, bytes: 1, safe_count: 0, safe_bytes: 0, unchecked_count: 1, unchecked_bytes: 1 },
        scanning: false,
        settings: { mode: "ask", after_days: 14 },
      },
    });
    expect(html).toContain("Can&#x27;t be checked (never moved by itself)");
    expect(html).toContain("Look inside");
    expect(html).not.toContain(">Put away<");
  });

  it("shows what is inside and Put away anyway…, then each confirm step in the page", () => {
    const rep = {
      items: [gone],
      summary: { count: 1, bytes: 1, safe_count: 0, safe_bytes: 0 },
      scanning: false,
      settings: { mode: "ask" as const, after_days: 14 },
    };
    let html = render({ rep, looks: { g: facts() } });
    expect(html).toContain("120 files in 9 folders");
    expect(html).toContain("node_modules/");
    expect(html).toContain("notes.md");
    expect(html).toContain("Changed: a.py");
    expect(html).toContain("Put away anyway…");
    expect(html).not.toContain('role="alertdialog"');
    html = render({ rep, looks: { g: facts() }, deleting: { id: "g", step: 1 } });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Put u/gone_1 (6.0 MB) away?");
    expect(html).toContain("Continue…");
    html = render({ rep, looks: { g: facts() }, deleting: { id: "g", step: 2 } });
    expect(html).toContain("Move it");
    expect(html).toContain("Keep it");
  });

  it("offers a plain Put away when the look found nothing that could be lost", () => {
    const rep = {
      items: [gone],
      summary: { count: 1, bytes: 1, safe_count: 0, safe_bytes: 0 },
      scanning: false,
      settings: { mode: "ask" as const, after_days: 14 },
    };
    const html = render({ rep, looks: { g: facts({ safe: true, verdict: "matches" }) } });
    expect(html).toContain(">Put away<");
    expect(html).not.toContain("Put away anyway…");
  });

  it("says the closed rule in one plain line next to Unused for (the cleanup story)", () => {
    const html = render({});
    const days = html.indexOf('id="cleanup.after_days"');
    const line = html.indexOf('id="cleanup-closed-wait"');
    expect(days).toBeGreaterThan(-1);
    expect(line).toBeGreaterThan(days);
    expect(html).toContain("A closed session&#x27;s folder waits a day instead (an agent&#x27;s, 10 minutes); Reopen brings it back.");
    // The tip no longer carries a second copy of the rule.
    expect(html).not.toContain("goes sooner");
  });

  it("before the first scan says it is looking", () => {
    const html = render({ rep: { items: null, scanning: true, settings: { mode: "ask", after_days: 14 } } });
    expect(html).toContain("Looking at your disk");
    expect(html).toContain("Nothing can go");
  });

  it("uses no browser dialog", () => {
    expect(screenSrc).not.toMatch(/window\.(confirm|alert|prompt)\(|\bconfirm\(/);
  });
});

describe("the wiring", () => {
  it("is a Settings screen, found by search and by the assistant", () => {
    // Basic since the 2026-12 settings sweep ("free up disk space": 2/20 found
    // it behind the advanced switch, 20/20 in the short list).
    expect(navSrc).toContain(`{ key: "cleanup", label: "Disk cleanup", lede: `);
    expect(navSrc).toContain(`parts: [{ screen: "cleanup", bare: true }]`);
    expect(searchSettings("disk space").some((e) => e.key === "cleanup")).toBe(true);
    expect(searchSettings("old worktrees").some((e) => e.key === "cleanup")).toBe(true);
    expect(ASSISTANT_SETTINGS_SCREENS.cleanup).toBe("Disk cleanup");
  });

  it("toasts the server's one-time notice with a way in", () => {
    expect(toastsSrc).toContain('ev.subscribe("system.cleanup_available"');
    expect(toastsSrc).toContain('openSettings("cleanup")');
    expect(lib.cleanupNoticeText({ detail: "12 leftover worktrees (31 GB) can be removed safely." })).toContain("31 GB");
  });
});

import { finishedOfferText, finishedStillClearing } from "../lib/cleanup";

describe("finished work's one offer", () => {
  it("says the size in bold and that git has it all under it", () => {
    expect(
      finishedOfferText({ detail: "139.0 GB of finished work can go. Everything is saved in git.", count: 173 })
    ).toEqual({ title: "139.0 GB of finished work can go.", message: "Everything is saved in git." });
  });
  it("falls back to a count", () => {
    expect(finishedOfferText({ count: 3 }).title).toBe("3 folders of finished work can go.");
  });
  it("keeps asking only while a clear runs", () => {
    expect(finishedStillClearing({ line: "x", clearing: { running: true } })).toBe(true);
    expect(finishedStillClearing({ line: "Cleared 3 folders", clearing: { running: false } })).toBe(false);
    expect(finishedStillClearing(null)).toBe(false);
  });
});

import { foldLine, foldWorkers, type RecentRow } from "../components/dialogs/recentRows";

function row(id: string, extra: Partial<RecentRow> = {}): RecentRow {
  return { id, source: "closed", title: id, name: id, path: "/w/" + id, folder: "/w/" + id, kind: "", worktree: true, exists: true, ...extra };
}

describe("finished workers fold under their parent in Recently closed", () => {
  it("folds two or more workers right after their parent's row", () => {
    const rows = [row("w1", { spawned: true, parent: "lead" }), row("lead"), row("w2", { spawned: true, parent: "lead" }), row("mine")];
    const items = foldWorkers(rows);
    expect(items.map((i) => ("fold" in i ? "fold:" + i.fold + ":" + i.rows.length : i.row.id))).toEqual(["lead", "fold:lead:2", "mine"]);
  });
  it("puts the fold where the first worker was when the parent is still open", () => {
    const rows = [row("mine"), row("w1", { spawned: true, parent: "live" }), row("w2", { spawned: true, parent: "live" })];
    expect(foldWorkers(rows).map((i) => ("fold" in i ? "fold" : i.row.id))).toEqual(["mine", "fold"]);
  });
  it("keeps a lone worker, a person's session and disk rows as rows", () => {
    const rows = [row("w1", { spawned: true, parent: "lead" }), row("p", { parent: "lead" }), row("d", { source: "disk" })];
    expect(foldWorkers(rows).every((i) => "row" in i)).toBe(true);
  });
  it("forty closed workers of one lead take two lines", () => {
    const rows = [row("lead"), ...Array.from({ length: 40 }, (_, i) => row("w" + i, { spawned: true, parent: "lead" }))];
    expect(foldWorkers(rows)).toHaveLength(2);
    // Not "finished": a failed worker folds here too (i).
    expect(foldLine("lead", 40)).toBe("40 workers of lead");
  });
});
