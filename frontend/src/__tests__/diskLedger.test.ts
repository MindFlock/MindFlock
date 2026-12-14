/** Settings → Disk cleanup's "Agent leftovers" (LedgerPanel in
 * components/settings/screens/Cleanup.tsx + lib/cleanup.ts): the
 * breakdown by kind and by session, what the next pass does per mode, what
 * needs a person, the removal log, and the rows of an agent's leftovers in
 * the list (never a Remove for one that holds work: the server refuses). */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const lib = await import("../lib/cleanup");
const { CleanupView, LedgerPanel } = await import("../components/settings/screens/Cleanup");
type Item = import("../lib/cleanup").CleanupItem;
type Ledger = import("../lib/cleanup").LedgerView;

const NOW = 1_800_000_000;
const GB = 1024 ** 3;
const MB = 1024 ** 2;

const ledger: Ledger = {
  by_kind: [
    { key: "worktree", count: 4, bytes: 6 * GB, safe_count: 2, safe_bytes: 2 * GB, person_count: 1, in_use_count: 1 },
    { key: "scratch", count: 3, bytes: 300 * MB, safe_count: 3, safe_bytes: 300 * MB, person_count: 0, in_use_count: 0 },
  ],
  by_session: [
    { key: "fix-bug", count: 2, bytes: 1 * GB, safe_count: 1, safe_bytes: 512 * MB, person_count: 1, in_use_count: 0 },
    { key: "", count: 5, bytes: null, safe_count: 4, safe_bytes: null, person_count: 0, in_use_count: 1 },
  ],
  inside: [{ key: "node_modules", count: 6, bytes: 2 * GB }],
  next_pass: { count: 5, bytes: 2.3 * GB },
  needs_person: { count: 1, bytes: 700 * MB },
  log: [
    {
      at: NOW - 3 * 3600,
      path: "/tmp/claude-1000/s/123",
      kind: "scratch",
      category: "scratch",
      session: "fix-bug",
      bytes: 40 * MB,
      by: "auto",
    },
  ],
  freed_total: 40 * MB,
  next_pass_at: NOW + 3 * 3600,
};

const scratch: Item = {
  id: "s1",
  path: "/tmp/claude-1000/s/9",
  name: "scratchpad 9",
  kind: "scratch",
  category: "scratch",
  agent: true,
  repo: "",
  branch: "",
  state: "holds_work",
  safe: false,
  ours: false,
  in_use: "",
  merged: "",
  merged_into: "",
  kept: ["1 commit in proj on no remote (it has no remote)"],
  blockers: ["unpushed_commits"],
  size_bytes: 10 * MB,
  free_bytes: 10 * MB,
  last_used: NOW - 30 * 86400,
  session: "fix-bug",
  tracked_changes: 0,
  untracked_files: 0,
  unsaved_commits: 1,
};

function panel(over: Partial<Parameters<typeof LedgerPanel>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(LedgerPanel, {
      ledger,
      mode: "auto",
      busy: "",
      canCollect: true,
      onCollect: () => {},
      now: NOW,
      ...over,
    }),
  );
}

describe("the ledger's words", () => {
  it("names every kind and the session-less row", () => {
    expect(lib.kindLabel("scratch")).toBe("Claude temp folders");
    expect(lib.kindLabel("agent_worktree")).toBe("Agents' worktrees");
    expect(lib.kindLabel("node_modules")).toBe("node_modules copies");
    expect(lib.kindLabel("something-new")).toBe("something-new");
    expect(lib.sessionLabel("")).toBe("Not tied to a session");
    expect(lib.sessionLabel("fix-bug")).toBe("fix-bug");
  });

  it("says what happens to a row's items", () => {
    expect(lib.ledgerRowFacts(ledger.by_kind[0])).toBe("2 go next pass (2.0 GB) · 1 needs you · 1 in use");
    expect(lib.ledgerRowFacts({ ...ledger.by_kind[0], safe_count: 0, person_count: 2, in_use_count: 0 })).toBe(
      "2 need you",
    );
  });

  it("says what the next pass does in each mode", () => {
    expect(lib.nextPassText(ledger, "auto", NOW)).toBe("Next pass in 3 hours removes 5 leftovers (2.3 GB).");
    expect(lib.nextPassText(ledger, "ask", NOW)).toBe(
      "Next check in 3 hours: 5 leftovers (2.3 GB) can go safely; nothing is removed until you press Clean now.",
    );
    expect(lib.nextPassText(ledger, "off", NOW)).toBe(
      "Background cleanup is off: 5 leftovers (2.3 GB) can go when you press Clean now.",
    );
    const none = { ...ledger, next_pass: { count: 0, bytes: 0 }, next_pass_at: null };
    expect(lib.nextPassText(none, "auto", NOW)).toBe("Next pass: nothing to remove yet.");
    expect(lib.nextPassText({ ...ledger, next_pass_at: NOW + 30 }, "auto", NOW)).toContain("any moment");
  });

  it("names what needs a person, and nothing when nothing does", () => {
    expect(lib.needsPersonText(ledger)).toBe(
      "1 needs you (700 MB): uncommitted or unpushed work, never deleted. They are listed under Kept.",
    );
    expect(lib.needsPersonText({ ...ledger, needs_person: { count: 0, bytes: 0 } })).toBe("");
  });

  it("writes one log line per removal, who did it and when", () => {
    expect(lib.logLine(ledger.log[0], NOW)).toBe("123 (Claude temp folder, fix-bug) · 40 MB · 3 hours ago by the pass");
    expect(lib.logLine({ ...ledger.log[0], by: "person", session: "", at: NOW - 60 }, NOW)).toBe(
      "123 (Claude temp folder) · 40 MB · just now by you",
    );
  });

  it("toasts what Clean now removed", () => {
    expect(lib.collectedText({ removed: [1, 2], freed_bytes: GB })).toBe("Removed 2 leftovers, 1.0 GB freed.");
    expect(lib.collectedText({ removed: [], freed_bytes: 0 })).toContain("Nothing was removed");
  });

  it("counts agents' leftovers in the summary", () => {
    const line = lib.summaryLine({ count: 2, bytes: GB, agent_count: 3, agent_bytes: 300 * MB, safe_count: 0, safe_bytes: 0 });
    expect(line).toContain("Agents left 3 more (300 MB)");
  });
});

describe("an agent's leftover in the list", () => {
  it("never offers Remove for one that holds work, and offers it for a recent one", () => {
    expect(lib.canRemove(scratch)).toBe(false);
    const recent: Item = { ...scratch, state: "recent", kept: ["changed 2 hours ago"], blockers: ["recent"] };
    expect(lib.canRemove(recent)).toBe(true);
    expect(lib.needsConfirm(recent)).toBe(true);
    expect(lib.confirmText(recent)).toContain("deleted for good");
  });

  it("says the server's reason when it is safe", () => {
    const safe: Item = {
      ...scratch,
      state: "safe",
      safe: true,
      kept: [],
      blockers: [],
      safe_reason: "an agent's temp folder: no checkout in it holds work, no process uses it",
    };
    expect(lib.whyLine(safe)).toBe("An agent's temp folder: no checkout in it holds work, no process uses it.");
  });

  it("shows its kind and session on its row", () => {
    const html = renderToStaticMarkup(
      createElement(CleanupView, {
        rep: {
          items: [scratch],
          summary: { count: 0, bytes: 0, agent_count: 1, agent_bytes: 10 * MB, safe_count: 0, safe_bytes: 0 },
          scanning: false,
          settings: { mode: "auto", after_days: 3 },
        },
        busy: "",
        asking: null,
        days: "3",
        onDays: () => {},
        onSaveDays: () => {},
        onMode: () => {},
        onRefresh: () => {},
        onCollect: () => {},
        onRemove: () => {},
        onCancel: () => {},
      }),
    );
    expect(html).toContain("Claude temp folder · fix-bug · 10 MB");
    expect(html).not.toContain('class="test-btn cleanup-remove"');
    // No ledger in the report: no panel (an older server).
    expect(html).not.toContain("cleanup-ledger");
  });
});

describe("the Agent leftovers panel", () => {
  it("draws both breakdowns, the inside row, the next pass and the log", () => {
    const html = panel();
    expect(html).toContain("Agent leftovers");
    expect(html).toMatch(/id="cleanup-by-kind".*Session worktrees.*6\.0 GB.*Claude temp folders.*300 MB/s);
    expect(html).toContain("node_modules copies (inside the above)");
    expect(html).toMatch(/id="cleanup-by-session".*fix-bug.*Not tied to a session/s);
    expect(html).toContain("Next pass in 3 hours removes 5 leftovers (2.3 GB).");
    expect(html).toContain("1 needs you (700 MB)");
    expect(html).toContain("Removed lately");
    expect(html).toContain("40 MB back in all");
    expect(html).toContain("123 (Claude temp folder, fix-bug)");
  });

  it("has one Clean now button, off while busy or with nothing safe", () => {
    expect(panel()).toMatch(/<button[^>]*id="cleanup-clean-now"[^>]*>Clean now</);
    expect(panel()).not.toMatch(/id="cleanup-clean-now" disabled/);
    expect(panel({ canCollect: false })).toMatch(/disabled=""[^>]*>Clean now|id="cleanup-clean-now" disabled/);
    expect(panel({ busy: "collect" })).toContain("Cleaning…");
  });

  it("says nothing was removed yet before the first pass, and an error plainly", () => {
    const empty = { ...ledger, log: [], freed_total: 0 };
    expect(panel({ ledger: empty })).toContain("Nothing removed yet; the log starts with the first pass.");
    expect(panel({ ledger: { ...ledger, error: "boom" } })).toContain("Couldn&#x27;t build the breakdown: boom");
  });

  it("is drawn by the screen when the report carries a ledger", () => {
    const html = renderToStaticMarkup(
      createElement(CleanupView, {
        rep: {
          items: [],
          summary: { count: 0, bytes: 0, safe_count: 0, safe_bytes: 0 },
          scanning: false,
          settings: { mode: "ask", after_days: 3 },
          ledger,
        },
        busy: "",
        asking: null,
        days: "3",
        onDays: () => {},
        onSaveDays: () => {},
        onMode: () => {},
        onRefresh: () => {},
        onCollect: () => {},
        onRemove: () => {},
        onCancel: () => {},
      }),
    );
    expect(html).toContain('id="cleanup-ledger"');
    expect(html).toContain("Next check in");
  });
});
