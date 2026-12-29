/** The session pane's "waiting for your approval" card
 * (components/setup/SetupApproval.tsx; backend core/setup_trust.py) and Disk
 * cleanup's at-risk files, closed codes and "Ignore"
 * (components/settings/screens/Cleanup.tsx; backend core/worktree_gc*.py). */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import paneSrc from "../components/grid/Pane.tsx?raw";
import approvalSrc from "../components/setup/SetupApproval.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { CleanupView } = await import("../components/settings/screens/Cleanup");
const { atRiskLine, splitDismissed, removedText } = await import("../lib/cleanup");
type Row = import("../lib/cleanup").CleanupItem;
type Req = import("../api/types").SetupApprovalRequest;

const req = (o: Partial<Req> = {}): Req => ({
  id: "r1",
  repo: "acme/app",
  kind: "setup",
  hash: "a".repeat(64),
  text: "npm ci",
  sessions: ["s1"],
  summary: "acme/app asks MindFlock to run these setup commands you haven't approved",
  ...o,
});

describe("the pane and held-back code", () => {
  it("keeps the secrets note on every pane; the question is the server's card", () => {
    expect(paneSrc).toContain("<SetupApproval inst={inst} />");
    // The pane answers nothing itself: the card goes through
    // POST /api/decisions/<id>/<op> with the hash of the text it showed.
    expect(approvalSrc).not.toContain("/api/setup-trust/approve");
    expect(approvalSrc).not.toContain("/api/setup-trust/decline");
    // Never the browser's own dialogs: they do nothing in the desktop app.
    expect(approvalSrc).not.toMatch(/window\.(confirm|prompt|alert)/);
  });
});

const row = (o: Partial<Row> = {}): Row =>
  ({
    id: "a",
    path: "/h/.mindflock/worktrees/u/x_1",
    name: "u/x_1",
    kind: "worktree",
    repo: "/r",
    branch: "u/x",
    state: "safe",
    safe: true,
    ours: true,
    in_use: "",
    merged: "ancestor",
    merged_into: "main",
    kept: [],
    size_bytes: 1024,
    last_used: 1,
    session: "x",
    tracked_changes: 0,
    untracked_files: 0,
    unsaved_commits: 0,
    ...o,
  }) as Row;

describe("cleanup that explains itself", () => {
  it("names gitignored files that exist only here, and what happens to them", () => {
    expect(atRiskLine(row())).toBe("");
    const r = row({ at_risk: { files: [".env", "local.json"], count: 2, complete: true } });
    expect(atRiskLine(r)).toBe(
      "2 gitignored files exist only here: .env, local.json. Removing it copies them to the kept-work folder first.",
    );
    const big = row({
      safe: false,
      blockers: ["ignored_files"],
      at_risk: { files: [".env"], count: 9, complete: true },
    });
    expect(atRiskLine(big)).toContain("Too large to save first, so it is kept.");
  });

  it("lists ignored rows apart, with Show again", () => {
    const items = [row({ id: "a" }), row({ id: "b", name: "u/ign", dismissed: true, safe: false, blockers: ["dismissed"] })];
    const { shown, ignored } = splitDismissed(items);
    expect(shown.map((i) => i.id)).toEqual(["a"]);
    expect(ignored.map((i) => i.id)).toEqual(["b"]);
    const noop = () => {};
    const html = renderToStaticMarkup(
      createElement(CleanupView, {
        rep: {
          items,
          summary: { count: 2, bytes: 2048, safe_count: 1, safe_bytes: 1024 },
          scanning: false,
          settings: { mode: "auto", after_days: 3 },
        },
        busy: "",
        asking: null,
        days: "3",
        onDays: noop,
        onSaveDays: noop,
        onMode: noop,
        onRefresh: noop,
        onCollect: noop,
        onRemove: noop,
        onDismiss: noop,
        onCancel: noop,
      } as never),
    );
    expect(html).toContain("Ignored by you (until they change)");
    expect(html).toContain("Show again");
    expect(html).toContain(">Ignore<");
    expect(html).toContain('data-blockers="dismissed"');
  });
});

describe("the words for what waits on you", () => {
  it("names a removed worktree's saved ignored files", () => {
    const t = removedText(row(), {
      ok: true,
      saved: { dir: "/k/x", patch: "", bundle: "", kept_branch: "", ignored: "/k/x" },
      branch_deleted: "",
    });
    expect(t).toBe("Removed u/x_1. Gitignored files only it had saved to /k/x/ignored.");
  });

  it("says setup and checks wait for approval, and that a declined one didn't run", async () => {
    const { liveStep, checkChip } = await import("../lib/stage");
    const waiting = liveStep({ setup: { state: "approval", hold: true, approval: req() } } as never);
    expect(waiting?.label).toBe("waits for your approval");
    expect(waiting?.tone).toBe("blocked");
    expect(waiting?.title).toContain("answer its card in Needs you");
    expect(liveStep({ setup: { state: "declined", hold: false } } as never)?.label).toBe("setup not run");
    const chk = { stage: "committed", check: { state: "approval", command: "npm test" } };
    expect(liveStep(chk as never)?.label).toBe("waits for your approval");
    expect(checkChip(chk as never)?.label).toBe("Checks: approve?");
    const declined = { stage: "committed", check: { state: "failed", declined: true, command: "npm test" } };
    expect(liveStep(declined as never)?.label).toBe("checks declined");
    expect(checkChip(declined as never)?.label).toBe("Checks declined");
    // An ordinary failure still reads as a failure.
    expect(checkChip({ check: { state: "failed", rc: 1 } } as never)?.label).toBe("Checks failed");
  });
});
