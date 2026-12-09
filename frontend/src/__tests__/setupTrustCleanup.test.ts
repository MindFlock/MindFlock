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

const { approvalLead, requestsFor } = await import("../components/setup/SetupApproval");
const { CleanupView, atRiskLine, splitDismissed } = await import("../components/settings/screens/Cleanup");
type Req = import("../api/types").SetupApprovalRequest;
type Row = import("../components/settings/screens/Cleanup").CleanupRow;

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

describe("the approval card", () => {
  it("says what waits and what is held, per kind", () => {
    expect(approvalLead(req())).toContain("acme/app asks MindFlock to run new or changed setup commands");
    expect(approvalLead(req())).toContain("queued prompts wait");
    expect(approvalLead(req({ kind: "check" }))).toContain("push gate stays shut");
    expect(approvalLead(req({ kind: "script" }))).toContain("provisioned without it");
  });

  it("shows a session only the requests it waits on, once each", () => {
    const pend = [req(), req({ id: "r2", sessions: ["other"] })];
    expect(requestsFor("s1", pend).map((r) => r.id)).toEqual(["r1"]);
    const inst = { setup: { state: "approval", approval: req() }, check: { state: "approval", approval: req({ id: "r3", kind: "check" }) } };
    expect(requestsFor("s1", pend, inst as never).map((r) => r.id)).toEqual(["r1", "r3"]);
    expect(requestsFor("s1", [], { setup: { state: "ok" }, check: null } as never)).toEqual([]);
  });

  it("is mounted on every session pane and asks the person-only routes", () => {
    expect(paneSrc).toContain("<SetupApproval inst={inst} />");
    expect(approvalSrc).toContain('"/api/setup-trust/" + how');
    expect(approvalSrc).toContain("hash: req.hash");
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
