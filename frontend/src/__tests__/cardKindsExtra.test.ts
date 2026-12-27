/** T-165: every question 0.24 asked arrives as a two-answer card — a
 * project's setup, a budget, an edit outside its zone, the branch moved, the
 * PR's checks — each from the row the server already sends; and the card
 * extras: S tells it something, suggested replies fill the note, a ship's
 * message can be edited, a route's card shows it on the canvas, the helper
 * memory card keeps its 0.24 answers, the queue head filters by computer. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const calls: Array<{ path: string; json?: unknown }> = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    api: vi.fn(async (path: string, opts?: { json?: unknown }) => (calls.push({ path, json: opts?.json }), { ok: true })),
    instApi: vi.fn(async (title: string, path: string, opts?: { json?: unknown }) => (calls.push({ path: "/api/instances/" + title + path, json: opts?.json }), { ok: true })),
  };
});
const rebase = vi.fn(async (..._a: unknown[]) => true);
vi.mock("../lib/sessionActions", async (orig) => ({ ...(await orig<typeof import("../lib/sessionActions")>()), rebaseRemoteAndPush: (...a: unknown[]) => rebase(...a) }));

const { decisionCards, deckKey, bandOf } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { cardKeyAct } = await import("../components/decisions/DecisionCard");
const { OUTWARD_LINE } = await import("../lib/outwardKeys");
const { allowanceMb, budgetSuggestion, canvasFits, helperExtras, extraOpButton, noteFills, shipMessage, yesMenu } = await import("../components/decisions/kinds/extra");
const { runExtraOp } = await import("../components/decisions/kinds/extraRun");
const { deviceCounts, deviceWord, groupOf } = await import("../components/decisions/Queue");
const { rebaseStoppedWords } = await import("../lib/sessionActions");
const { ApiError } = await import("../api/client");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null, branch: "feat/" + title, ...extra }) as Instance;
const one = (i: Instance) => {
  const cards = decisionCards({ instances: [i] });
  expect(cards).toHaveLength(1);
  return cards[0];
};
const Y = { key: "y" };

beforeEach(() => {
  calls.length = 0;
  rebase.mockClear();
});

describe("Wants to run this project's setup", () => {
  const approval = { id: "r1", repo: "acme/api", kind: "setup" as const, hash: "h1", text: "npm ci\nmake db", sessions: ["api"], summary: "" };
  const card = one(inst("api", { setup: { state: "approval", approval } }));
  it("waits on you: Approve and run · Don't run…, the commands to look at", () => {
    expect(card.kind).toBe("setup");
    expect(bandOf(card)).toBe("needs");
    expect(groupOf(card)).toBe("waiting");
    const f = cardFace(card);
    expect(f.headline).toBe("Wants to run this project's setup");
    expect(f.lookAt).toEqual({ text: "npm ci\nmake db", code: true });
    expect(f.yes).toMatchObject({ label: "Approve and run", key: "Y" });
    expect(f.no).toMatchObject({ label: "Don't run…", key: "N", note: { send: "Don't run" } });
  });
  it("approves with the hash read, or declines and tells the agent why", async () => {
    await runExtraOp(card, card.approve.op as never, "");
    await runExtraOp(card, card.reject.op as never, "");
    expect(calls).toEqual([
      { path: "/api/setup-trust/approve", json: { id: "r1", hash: "h1" } },
      { path: "/api/setup-trust/decline", json: { id: "r1" } },
    ]);
  });
});

describe("Reached its budget", () => {
  const card = one(inst("api", { budget: { cost: 5.2, base: 5, limit: 5, expires: null, locked: true } }));
  it("Raise for 1 hour ▾ (4 hours, 24 hours, for good) · Leave it stopped, one click", () => {
    const f = cardFace(card);
    expect(f.headline).toBe("Reached its budget: $5.20 of $5.00");
    expect(f.yes).toMatchObject({ label: "Raise for 1 hour", key: "Y" });
    expect(f.no).toMatchObject({ label: "Leave it stopped" });
    expect(f.no?.note).toBeUndefined();
    expect(yesMenu(card, f).map((b) => b.label)).toEqual(["Raise for 4 hours", "Raise for 24 hours", "Raise for good"]);
    expect(card.reject.op).toEqual({ op: "dismiss" });
  });
  it("raises past the spend, as the 0.24 lock did", async () => {
    expect(budgetSuggestion(5.2, 5)).toBe(6.5);
    await runExtraOp(card, card.approve.op as never, "");
    const forGood = yesMenu(card, cardFace(card))[2];
    await runExtraOp(card, (forGood.run as unknown as { op: never }).op, "");
    expect(calls).toEqual([
      { path: "/api/instances/api/budget/raise", json: { limit: 6.5, hours: 1 } },
      { path: "/api/instances/api/budget/raise", json: { limit: 6.5, hours: 0 } },
    ]);
  });
});

describe("Wants to edit outside its zone", () => {
  const redzone = { zones: 1, breaches: 0, last_block_ts: NOW, guard: "guarded", mode: "green", scope_requests: [{ path: "src/db.py", ts: NOW - 5, reason: "" }] };
  const card = one(inst("api", { redzone }));
  it("Allow this file · No… (the why goes to the agent, the file named)", async () => {
    const f = cardFace(card);
    expect(f.headline).toBe("Wants to edit outside its zone");
    expect(f.lookAt).toEqual({ text: "src/db.py", code: false });
    expect(f.yes?.label).toBe("Allow this file");
    expect(f.no?.note?.prefix).toBe("Leave src/db.py alone: it stays outside your zone. ");
    expect(card.reject.op).toEqual({ op: "dismiss" });
    await runExtraOp(card, card.approve.op as never, "");
    expect(calls).toEqual([{ path: "/api/instances/api/red-zones/allow", json: { path: "src/db.py" } }]);
  });
  it("one file at a time, the oldest first: once one is left with No…, the next comes up", () => {
    const two = { ...redzone, scope_requests: [{ path: "src/db.py", ts: NOW - 5, reason: "" }, { path: "README.md", ts: NOW - 50, reason: "" }] };
    const first = decisionCards({ instances: [inst("api", { redzone: two })] })[0];
    expect(first.prep.command).toBe("README.md");
    const next = decisionCards({ instances: [inst("api", { redzone: two })], dismissed: new Set([first.key]) })[0];
    expect(next.prep.command).toBe("src/db.py");
    expect(decisionCards({ instances: [inst("api", { redzone: two })], dismissed: new Set([first.key, next.key]) })).toEqual([]);
  });
});

describe("The branch moved", () => {
  const card = one(inst("api", { behind: 2, shared_branch: true }));
  it("is news (Stopped or failing): Rebase and push sends work out, so no key presses it", async () => {
    expect(bandOf(card)).toBe("trouble");
    const f = cardFace(card);
    expect(f.headline).toBe("The branch moved: 2 new commits on origin/feat/api");
    expect(f.yes).toMatchObject({ label: "Rebase and push", outward: true, key: "" });
    expect(cardKeyAct(Y, card, f)).toEqual({ act: "say", line: OUTWARD_LINE });
    // Clean: Shift+Y presses it (OD-99).
    expect(cardKeyAct({ ...Y, key: "Y", shiftKey: true }, card, f)).toEqual({ act: "press", button: f.yes });
    expect(f.no).toMatchObject({ label: "Don't rebase…", note: { prefix: "Not now: " } });
    expect(await runExtraOp(card, card.approve.op as never, "")).toBe(true);
    expect(rebase).toHaveBeenCalledWith("api", "origin");
  });
  it("a rebase that stopped keeps the card, in the server's own words", async () => {
    rebase.mockResolvedValueOnce(false);
    expect(await runExtraOp(card, card.approve.op as never, "")).toBe(false);
    const conflict = new ApiError(409, "rebasing onto origin/feat/api conflicts in a.py — the rebase was aborted", { conflicts: ["a.py"] });
    expect(rebaseStoppedWords(conflict)).toBe("Rebase stopped — nothing changed");
    const mid = new ApiError(500, "rebasing onto origin/feat/api conflicted and the abort did not finish", { mid_rebase: true });
    expect(rebaseStoppedWords(mid)).toBe("Rebase stopped partway — its worktree is still mid-rebase");
  });
});

describe("The PR's checks failed", () => {
  const ms = { number: 42, url: "https://github.com/acme/api/pull/42", state: "unstable", mergeable: true, checks: "failed", can_merge: false, blockers: [] };
  const card = one(inst("api", { merge_state: ms }));
  it("Please fix it (the Fix checks prompt) · Leave it", async () => {
    expect(bandOf(card)).toBe("trouble");
    const f = cardFace(card);
    expect(f.headline).toBe("PR #42's checks failed");
    expect(f.tone).toBe("failed");
    expect(f.yes?.label).toBe("Please fix it");
    expect(f.no?.label).toBe("Leave it");
  });
  it("Leave it holds while the session works, and comes back with a new push", () => {
    const left = one(inst("api", { merge_state: { ...ms, head: "a".repeat(40) } as never }));
    const busy = one(inst("api", { activity: "running", activity_since: NOW - 1, merge_state: { ...ms, head: "a".repeat(40) } as never }));
    expect(busy.key).toBe(left.key);
    const pushed = one(inst("api", { merge_state: { ...ms, head: "b".repeat(40) } as never }));
    expect(pushed.key).not.toBe(left.key);
  });
  it("none when they pass, and one card a session", () => {
    expect(decisionCards({ instances: [inst("api", { merge_state: { ...ms, checks: "ok" } })] })).toEqual([]);
    const both = decisionCards({ instances: [inst("api", { merge_state: ms, behind: 1 })] });
    expect(both.map((c) => c.kind)).toEqual(["branch_moved"]);
  });
});

describe("card extras", () => {
  it("S tells it something, without deciding", () => {
    expect(deckKey({ key: "s" })).toEqual({ cmd: "steer" });
    const card = one(inst("api", { behind: 1 }));
    const f = cardFace(card);
    const a = cardKeyAct({ key: "s" }, card, f);
    expect(a).toMatchObject({ act: "press", button: { run: { do: "say" } } });
  });
  it("suggested replies fill a No's note: a question's own answers first", () => {
    const asks = inst("asks", { asking: { kind: "question", text: "Should I push now?", ts: NOW, dialog_id: null, parsed: false, source: null } });
    const f = cardFace(one(asks));
    expect(f.no?.note?.fills).toEqual(["Not yet", "Let's do it differently"]);
    expect(noteFills("question", ["Redis", "Postgres"])).toEqual(["Redis", "Postgres", "Not yet", "Let's do it differently"]);
    expect(noteFills("checks_failed")).toEqual([]);
  });
  it("a route's card shows it on the canvas; one on another computer does not", () => {
    expect(canvasFits({ title: "api", device: "", flight: { id: "f", step_id: "s" }, presence: "up" })).toBe(true);
    expect(canvasFits({ title: "api", device: "mini", flight: { id: "f", step_id: "s" }, presence: "up" })).toBe(false);
    expect(canvasFits({ title: "api", device: "", presence: "up" })).toBe(false);
  });
  it("the ship card's message is edited on the card and goes with the ship", () => {
    shipMessage.set("ship:api@1", "Fix the login loop", "WIP");
    expect(shipMessage.get("ship:api@1")).toBe("Fix the login loop");
    shipMessage.set("ship:api@1", "WIP", "WIP");
    expect(shipMessage.get("ship:api@1")).toBeUndefined();
  });
  it("the helper memory card keeps Allow it, Keep restarting it and Change the allowance…", () => {
    const w = { kind: "helper_memory", actions: ["restart_helper", "leave_helper", "allow_helper", "keep_helper", "budget_helper"], helper: { id: "shared:aws", label: "aws MCP server", allow_mb: 900 } } as unknown as OutboxWaiting;
    const extras = helperExtras(w, ["restart_helper", "leave_helper"]);
    expect(extras.map((x) => x.label)).toEqual(["Allow it", "Keep restarting it", "Change the allowance…"]);
    const change = extraOpButton(extras[2])!;
    expect(change.note?.send).toBe("Set");
    expect(allowanceMb("2 GB")).toBe(2048);
    expect(allowanceMb("800mb")).toBe(800);
    expect(allowanceMb("a lot")).toBe(0);
  });
  it("the queue head names each computer and how many it holds", () => {
    expect(deviceCounts([{ device: "mini" }, { device: "" }, { device: "mini" }])).toEqual([
      { device: "", n: 1 },
      { device: "mini", n: 2 },
    ]);
    expect(deviceWord(undefined)).toBe("All computers");
    expect(deviceWord("")).toBe("This computer");
  });
});
