/** Decisions: rich cards, and Steer that never dead-ends (docs/web-ui.md
 * "Decisions" → "Steer never dead-ends", "What a card shows").
 *
 * - a card's session that isn't up (paused, offline, crashed, held) is
 *   brought back by its own way (POST /revive-send), its words queued until
 *   the agent is ready;
 * - one closed (Recently closed) is reopened the same way;
 * - one gone for good offers "Start a new session with this", seeded with
 *   the card's context, in the same repo (or General);
 * - a remote device's card goes through the device forwarding, or says
 *   "open it on <device>";
 * - and the card's content: type, colour dot, repo · branch, waiting time,
 *   the tinted command, the diff bar, the checklist, answer chips, the
 *   agent's quote, the progress strip, the empty state's flock. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
// These pin the deck (one card at a time): the view opens on it unless the
// person picked the List (lib/deckMode).

/** Each POST's path and body; `reply` answers by path (a thrown value is a
 * failed request). */
const calls: Array<{ path: string; json: unknown }> = [];
let reply: (path: string, json: unknown) => unknown = () => ({});
vi.mock("../api/client", () => {
  class ApiError extends Error {
    status: number;
    body: unknown;
    constructor(status: number, message: string, body: unknown) {
      super(message);
      this.status = status;
      this.body = body;
    }
  }
  const api = vi.fn(async (path: string, opts?: { json?: unknown }) => {
    calls.push({ path, json: opts?.json });
    const r = reply(path, opts?.json);
    if (r instanceof Error) throw r;
    return r;
  });
  return {
    api,
    instApi: (title: string, suffix: string, opts?: { json?: unknown }) => api("/api/instances/" + encodeURIComponent(title) + suffix, opts),
    ApiError,
  };
});
const toasts: string[] = [];
vi.mock("../lib/toast", () => ({ toast: vi.fn((t: string) => void toasts.push(t)) }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

const { ApiError } = (await import("../api/client")) as unknown as { ApiError: new (s: number, m: string, b: unknown) => Error };
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const D = await import("../lib/decisions");
const { decisionCards, presenceOf, waitingWords, shellTokens, diffFiles, questionChips, freshPrompt, progressWords } = D;
const { runDecision, revivingLine } = await import("../lib/decisionsRun");
const { DecisionsView } = await import("../components/decisions/DecisionsView");
const { DecisionCard: CardView } = await import("../components/decisions/DecisionCard");
const { cardFace } = await import("../lib/cardFace");
const { rowSub } = await import("../components/decisions/GroupedList");
const { refsOf } = await import("../lib/oneList");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  title: "MindFlock",
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  dispatchEvent: () => true,
};
(globalThis as Record<string, unknown>).window ??= globalThis;

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({
    title,
    branch: "feature/" + title,
    repo: "/src/acme-api",
    folder: "/w/" + title,
    folder_label: "acme-api",
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "idle",
    activity_since: NOW - 720,
    diff_stat: { files: 3, additions: 40, deletions: 10 },
    workspace_missing: false,
    last_turn: "The test runner needs the dev deps. I'll install them first.",
    ...extra,
  }) as Instance;

const halted = (title: string, extra: Partial<Instance> = {}) =>
  inst(title, {
    flight: { id: "f-" + title, plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"],
    ...extra,
  });

const review = (session: string, extra: Partial<ReviewCard> = {}): ReviewCard => ({
  id: "c-" + session,
  session,
  title: "Fix the login form",
  branch: "feature/" + session,
  base: "main",
  ahead: 1,
  diff: { files: 2, added: 30, removed: 4 },
  pr: null,
  finished_at: NOW - 300,
  claims: [
    { text: "Login works with SSO", evidence: { result: "pass" } },
    { text: "The error text is translated", evidence: { result: "none" } },
  ],
  steps: [],
  verdict: { state: "open" },
  check: null,
  ...extra,
});

const permission: Dialog = {
  id: "d1",
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command: "npm install --save-dev vitest",
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "No (esc)", kind: "no" },
  ],
};

beforeEach(() => {
  calls.length = 0;
  toasts.length = 0;
  reply = () => ({});
});

// --- Who can take words now ---------------------------------------------------

describe("whether a card's session can take words now", () => {
  it("reads paused, held, offline and asleep from the session, closed and gone from Recently closed", () => {
    expect(presenceOf("a", inst("a"), null).presence).toBe("up");
    expect(presenceOf("a", inst("a", { status: "paused" }), null).where.revive).toBe("Resume");
    expect(presenceOf("a", inst("a", { held_offline: true }), null).where.revive).toBe("Start");
    expect(presenceOf("a", inst("a", { activity: "offline" }), null)).toMatchObject({ presence: "down", where: { revive: "Restart", state: "offline" } });
    // Asleep: a send wakes it — nothing to bring back first.
    expect(presenceOf("a", inst("a", { activity: "offline", sleeping: { since: 1 } } as Partial<Instance>), null).presence).toBe("up");
    const closed = [{ title: "c", folder: "/w/c", branch: "feature/c", exists: true, repo: "/src/acme-web", program: "codex" }];
    expect(presenceOf("c", undefined, closed)).toMatchObject({ presence: "closed", where: { revive: "Reopen", repo: "acme-web", provider: "codex" } });
    // Its folder deleted: gone, but a new session still knows its repo.
    expect(presenceOf("c", undefined, [{ ...closed[0], exists: false }])).toMatchObject({ presence: "gone", where: { repo: "acme-web", repoPath: "/src/acme-web", state: "deleted" } });
    expect(presenceOf("x", undefined, closed).presence).toBe("gone");
    expect(presenceOf("mac::x", undefined, null).presence).toBe("away");
    // A 404 that said so wins over a stale list.
    expect(presenceOf("a", inst("a"), null, new Set(["a"])).presence).toBe("gone");
  });
});

// --- Every action has a way on ------------------------------------------------

describe("Steer never dead-ends", () => {
  it("an offline session: Steer brings it back and queues the words (POST /revive-send)", async () => {
    const [c] = decisionCards({ instances: [halted("api", { activity: "offline" })] });
    expect(c.kind).toBe("halted");
    expect(c.steer.op).toEqual({ op: "revive_send" });
    expect(c.steer.why).toBe("Restarts it. Your note goes in when it is ready");
    reply = (p) => (p.endsWith("/revive-send") ? { title: "api", how: "restarted", queued: true } : {});
    const heard: unknown[] = [];
    expect(await runDecision(c, c.steer.op!, { text: "skip the flaky test", onReviving: (r) => heard.push(r) })).toBe(true);
    expect(calls).toEqual([{ path: "/api/instances/api/revive-send", json: { text: "skip the flaky test" } }]);
    expect(toasts).toContain("Restarting api…, your note goes in when it's ready");
    expect(heard).toEqual([{ title: "api", was: "api", how: "restarted", queued: true }]);
    // Please fix it needs the agent: it brings it back first. Ending the
    // route, Run it again and Skip need no agent and stay as they are.
    expect(c.approve).toMatchObject({ op: { op: "flight", verb: "fix" }, revive: true });
    expect(c.reject.op).toEqual({ op: "flight", verb: "cancel" });
    expect(c.extras?.map((x) => x.op)).toEqual([
      { op: "flight", verb: "retry" },
      { op: "flight", verb: "skip" },
    ]);
  });

  it("a paused one says Resume; a held one Start", () => {
    const [p] = decisionCards({ instances: [halted("p", { status: "paused" })] });
    expect(p.where?.revive).toBe("Resume");
    expect(p.steer.why).toBe("Resumes it. Your note goes in when it is ready");
    const [h] = decisionCards({ instances: [halted("h", { activity: "offline", held_offline: true })] });
    expect(h.steer.why).toMatch(/^Starts it\. /);
  });

  it("a prompt whose agent died: Approve / Reject bring it back and say the answer in words", async () => {
    const asking = inst("api", { activity: "offline", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
    // The deck still holds the card (its rows lag a poll); the agent is gone.
    const card = D.withPresence(D.dialogCard(asking, permission, NOW), "down", { repo: "acme-api", repoPath: "/src/acme-api", branch: "b", provider: "claude", revive: "Restart" });
    expect(card.approve.op).toEqual({ op: "revive_send", text: "Yes, go ahead with what you asked me about (npm install --save-dev vitest)." });
    expect(card.reject.op).toMatchObject({ op: "revive_send", text: expect.stringMatching(/^No, don't/) });
    reply = () => ({ title: "api", how: "restarted", queued: true });
    expect(await runDecision(card, card.approve.op!)).toBe(true);
    expect(calls[0]).toEqual({ path: "/api/instances/api/revive-send", json: { text: "Yes, go ahead with what you asked me about (npm install --save-dev vitest)." } });
  });

  it("a closed session (Recently closed): Steer reopens it; Send back reopens it first, then sends the card back", async () => {
    const closed = [{ title: "web", folder: "/w/web", branch: "feature/web", exists: true, repo: "/src/acme-web" }];
    const [c] = decisionCards({ instances: [], reviews: [review("web")], closed });
    expect(c.presence).toBe("closed");
    expect(c.reject).toMatchObject({ label: "Send back", op: { op: "verdict", verdict: "send_back" }, revive: true });
    expect(c.steer).toMatchObject({ label: "Send back with a note", revive: true });
    reply = (p) => (p.endsWith("/revive-send") ? { title: "web", how: "reopened", queued: false } : {});
    expect(await runDecision(c, c.steer.op!, { text: "the button is still blue", revive: true })).toBe(true);
    expect(calls).toEqual([
      { path: "/api/instances/web/revive-send", json: { text: "" } },
      { path: "/api/todo/review/c-web/verdict", json: { verdict: "send_back", note: "the button is still blue" } },
    ]);
    expect(toasts[0]).toBe("Reopening web…, your note goes in when it's ready");
  });

  it("a closed session's check card is kept on purpose: it says closed, and its Yes still goes in (judge finding 9)", async () => {
    const closed = [{ title: "web", folder: "/w/web", branch: "feature/web", exists: true, repo: "/src/acme-web" }];
    const [c] = decisionCards({ instances: [], reviews: [review("web")], closed });
    // The card's banner says it.
    const html = renderToStaticMarkup(createElement(CardView, { card: c, face: cardFace(c), instances: [], now: NOW, onPress: () => {}, onOpen: () => {} }));
    expect(html).toMatch(/web<\/strong> was closed\.|web was closed\./);
    // Yes: the verdict goes in as it is (nothing ships, nothing to reopen).
    reply = () => ({});
    expect(await runDecision(c, c.approve.op!)).toBe(true);
    expect(calls.some((x) => x.path === "/api/todo/review/c-web/verdict")).toBe(true);
    // The queue's row says it too, as the card does.
    const sc = { session: { title: "web" }, subject: "", ref: "session:web" } as never;
    expect(rowSub(sc, (t) => t, new Set(refsOf(c)))).toBe("Closed · web");
    expect(rowSub(sc, (t) => t, new Set())).toBe("web");
  });

  it("a session the server says is gone: the card learns it and turns into a start-fresh card", async () => {
    const [c] = decisionCards({ instances: [halted("api", { activity: "offline" })] });
    reply = () => new ApiError(404, "api is gone", { code: "gone", error: "api is gone — start a new session" });
    const gone: string[] = [];
    expect(await runDecision(c, c.steer.op!, { text: "x", onGone: (t) => gone.push(t) })).toBe(false);
    expect(gone).toEqual(["api"]);
    const [again] = decisionCards({ instances: [halted("api", { activity: "offline" })], gone: new Set(gone) });
    expect(again.presence).toBe("gone");
    expect(again.steer.op).toEqual({ op: "fresh" });
  });

  it("a plain send to a session that vanished meanwhile: gone, not an error box", async () => {
    const q = inst("docs", { asking: { kind: "question", text: "README too?", ts: NOW, dialog_id: null, parsed: false, source: null } });
    const [c] = decisionCards({ instances: [q] });
    reply = () => new ApiError(404, "instance not found: docs", { error: "instance not found: docs" });
    const gone: string[] = [];
    expect(await runDecision(c, c.steer.op!, { text: "yes", onGone: (t) => gone.push(t) })).toBe(false);
    expect(gone).toEqual(["docs"]);
  });

  it("gone for good: Start a new session with this — same repo, same agent, seeded with the card's context and the note", async () => {
    const entry = [{ title: "web", folder: "/w/web", branch: "feature/web", exists: false, repo: "/src/acme-web", program: "codex" }];
    const [c] = decisionCards({ instances: [], reviews: [review("web")], closed: entry });
    expect(c.presence).toBe("gone");
    expect(c.steer).toMatchObject({ label: "Start a new session with a note", op: { op: "fresh" } });
    expect(c.reject).toMatchObject({ label: "Dismiss", op: { op: "dismiss" }, why: "Takes it off this list. Nothing else changes" });
    reply = (p) => (p === "/api/instances" ? { title: "web-2" } : {});
    expect(await runDecision(c, c.steer.op!, { text: "keep the SSO part" })).toBe(true);
    const body = calls[0].json as Record<string, string>;
    expect(calls[0].path).toBe("/api/instances");
    expect(body).toMatchObject({ title: "", repo_path: "/src/acme-web", program: "codex" });
    expect(body.prompt).toContain('earlier session, "web", which is gone now (it worked on branch feature/web)');
    expect(body.prompt).toContain("- Login works with SSO");
    expect(body.prompt).toMatch(/My note: keep the SSO part$/);
    expect(toasts[0]).toMatch(/^Started web-2 in acme-web/);
    // Dismiss: the check card's own Dismiss verdict.
    calls.length = 0;
    expect(await runDecision(c, c.reject.op!)).toBe(true);
    expect(calls).toEqual([{ path: "/api/todo/review/c-web/verdict", json: { verdict: "dismiss" } }]);
  });

  it("gone with no repo known: a General session; a held ship's Approve starts fresh too", async () => {
    const w: OutboxWaiting = { key: "a", title: "lost", kind: "approve", step: "commit", actions: ["ship"], preview: { commit_message: "Fix it" } };
    const [c] = decisionCards({ instances: [], waiting: [w] });
    expect(c.approve).toMatchObject({ label: "Start a new one with this", op: { op: "fresh" }, why: "Starts one as a General session with what this one was doing" });
    reply = () => ({ title: "general-1" });
    await runDecision(c, c.approve.op!);
    expect(calls[0].json).toMatchObject({ repo_path: "", general: true });
    expect((calls[0].json as { prompt: string }).prompt).toContain("Its commit message: Fix it");
    expect((calls[0].json as { prompt: string }).prompt).toMatch(/Pick up where it left off\.$/);
  });

  it("another device: an answering one is steered through its forwarding; an unreachable one says open it there", async () => {
    const remote = halted("mac::api", { activity: "idle" });
    const [up] = decisionCards({ instances: [remote] });
    await runDecision(up, up.steer.op!, { text: "go on" });
    expect(calls[0].path).toBe("/api/instances/mac%3A%3Aapi/send");
    const [down] = decisionCards({ instances: [halted("mac::api", { activity: "offline" })] });
    calls.length = 0;
    reply = () => ({ title: "mac::api", how: "restarted", queued: true });
    await runDecision(down, down.steer.op!, { text: "go on" });
    expect(calls[0].path).toBe("/api/instances/mac%3A%3Aapi/revive-send");
    // A device that predates /revive-send: a bare 404 — said where to go.
    calls.length = 0;
    toasts.length = 0;
    reply = () => new ApiError(404, "Not Found", { detail: "Not Found" });
    expect(await runDecision(down, down.steer.op!, { text: "go on" })).toBe(false);
    expect(toasts).toEqual(["Couldn't reach it from here — open it on mac"]);
    const away = D.withPresence(up, "away", { repo: "", repoPath: "", branch: "", provider: "" });
    expect(away.steer.op).toBeNull();
    expect(away.steer.why).toBe("mac isn't answering — open it on mac");
  });

  it("a route on another of your devices moves on THERE, by its session, guarded by the stop shown", async () => {
    const { errorPop } = (await import("../lib/errorPop")) as unknown as { errorPop: ReturnType<typeof vi.fn> };
    const remote = halted("mac::api", { device: "mac" });
    const [c] = decisionCards({ instances: [remote] });
    calls.length = 0;
    toasts.length = 0;
    reply = () => ({ ok: true });
    // Run it again (the fix happens on that device).
    expect(c.approve.op).toBeNull();
    expect(await runDecision(c, c.extras![0].op!)).toBe(true);
    // No flight or stop id in the address — the session's, on its device.
    expect(calls[0]).toEqual({ path: "/api/instances/mac%3A%3Aapi/route/retry", json: { step: "s1" } });
    for (const verb of ["skip", "done", "resume", "skip_paused"] as const) {
      calls.length = 0;
      await runDecision(c, { op: "flight", verb });
      expect(calls[0].path).toBe("/api/instances/mac%3A%3Aapi/route/" + verb);
      // Never this server's own flight routes.
      expect(calls.some((x) => x.path.startsWith("/api/flights/"))).toBe(false);
    }
    // The stop moved on meanwhile: said, nothing else happens.
    calls.length = 0;
    toasts.length = 0;
    reply = () => new ApiError(409, "That stop has moved on — showing where the route is now", { error: "moved_on", detail: "That stop has moved on — showing where the route is now" });
    expect(await runDecision(c, c.extras![0].op!)).toBe(false);
    expect(toasts).toEqual(["That stop has moved on — showing where the route is now"]);
    // The device isn't answering: in words, never silent.
    errorPop.mockClear();
    reply = () => new ApiError(502, "device 'mac' unreachable", { error: "device 'mac' unreachable" });
    expect(await runDecision(c, c.extras![0].op!)).toBe(false);
    expect(errorPop.mock.calls[0][1]).toBe("Couldn't reach mac: it isn't answering. Try again when it's back");
    // An older MindFlock there (no such route): update it.
    errorPop.mockClear();
    reply = () => new ApiError(404, "Not Found", { detail: "Not Found" });
    expect(await runDecision(c, c.extras![0].op!)).toBe(false);
    expect(errorPop.mock.calls[0][1]).toBe("mac needs updating before it can be moved on from here — open the session there for now");
  });

  it("the memory confirm on a revive is the app's own: Start anyway resends it; Cancel sends nothing more", async () => {
    const mc = await import("../lib/memoryConfirm");
    const [c] = decisionCards({ instances: [halted("api", { activity: "offline" })] });
    const low = () => new ApiError(409, "Memory is low", { memory_confirm: true, level: "low", message: "Memory is low" });
    let n = 0;
    reply = () => (n++ === 0 ? low() : { title: "api", how: "restarted", queued: true });
    const p = runDecision(c, c.steer.op!, { text: "x" });
    await vi.waitFor(() => expect(mc.currentMemoryConfirm()).not.toBeNull());
    mc.currentMemoryConfirm()!.resolve("start");
    expect(await p).toBe(true);
    expect(calls.map((x) => x.json)).toEqual([{ text: "x" }, { text: "x", start_anyway: true }]);
    calls.length = 0;
    reply = low;
    const q = runDecision(c, c.steer.op!, { text: "x" });
    await vi.waitFor(() => expect(mc.currentMemoryConfirm()).not.toBeNull());
    mc.currentMemoryConfirm()!.resolve("cancel");
    expect(await q).toBe(false);
    expect(calls).toHaveLength(1);
  });
});

// --- What a card shows ----------------------------------------------------------

describe("the card's prepared work, read well", () => {
  it("waiting words", () => {
    const now = 1_000_000_000_000;
    expect(waitingWords(now / 1000 - 20, now)).toBe("waiting just now");
    expect(waitingWords(now / 1000 - 12 * 60, now)).toBe("waiting 12 min");
    expect(waitingWords(now / 1000 - 3 * 3600, now)).toBe("waiting 3 h");
    expect(waitingWords(now / 1000 - 3 * 86400, now)).toBe("waiting 3 days");
    expect(waitingWords(0, now)).toBe("");
  });

  it("a command's tint never changes its text", () => {
    const cmd = `FOO=1 npm install --save-dev "vitest@3" && rm -rf ./dist | tee $LOG > out.txt`;
    const t = shellTokens(cmd);
    expect(t.map((x) => x.t).join("")).toBe(cmd);
    const kind = (w: string) => t.find((x) => x.t === w)?.k;
    expect(kind("FOO=1")).toBe("var");
    expect(kind("npm")).toBe("cmd");
    expect(kind("--save-dev")).toBe("flag");
    expect(kind('"vitest@3"')).toBe("str");
    expect(kind("&&")).toBe("op");
    expect(kind("rm")).toBe("cmd");
    expect(kind("./dist")).toBe("path");
    expect(kind("$LOG")).toBe("var");
  });

  it("the diff's files, most changed first", () => {
    const diff = [
      "diff --git a/app/a.py b/app/a.py",
      "--- a/app/a.py",
      "+++ b/app/a.py",
      "@@ -1 +1,2 @@",
      "-x",
      "+y",
      "+z",
      "diff --git a/README.md b/README.md",
      "+++ b/README.md",
      "+one",
      "diff --git a/old.txt b/old.txt",
      "+++ /dev/null",
      "-1",
      "-2",
      "-3",
      "-4",
    ].join("\n");
    expect(diffFiles(diff)).toEqual([
      { path: "old.txt", add: 0, del: 4 },
      { path: "app/a.py", add: 2, del: 1 },
      { path: "README.md", add: 1, del: 0 },
    ]);
  });

  it("a question's answers as chips: its own list, A or B, yes / no — none when unclear", () => {
    expect(questionChips("Which one?\n1. Postgres\n2. SQLite\n3. Both")).toEqual(["Postgres", "SQLite", "Both"]);
    expect(questionChips("Done with the API. Should I use pnpm or npm?")).toEqual(["Pnpm", "Npm"]);
    expect(questionChips("Should I update the README too?")).toEqual(["Yes", "No"]);
    expect(questionChips("What should the banner say?")).toEqual([]);
    expect(questionChips("")).toEqual([]);
  });

  it("the progress words", () => {
    expect(progressWords(0, 7)).toBe("1 of 7");
    expect(progressWords(3, 4)).toBe("4 of 7");
    expect(progressWords(5, 0)).toBe("All 5 done");
  });

  it("a fresh session's first prompt carries what it was doing and its last words", () => {
    const w: OutboxWaiting = { key: "a", title: "api", kind: "approve", step: "push", actions: ["ship"] };
    const [c] = decisionCards({ instances: [inst("api")], waiting: [w] });
    const text = freshPrompt({ ...c, prep: { ...c.prep, command: "npm test" } }, "");
    expect(text).toContain("It was waiting on me: Wants to send its work to the remote (push).");
    expect(text).toContain("The command it wanted to run: npm test");
    expect(text).toContain("Its last words: \"The test runner needs the dev deps. I'll install them first.\"");
    expect(text.endsWith("Pick up where it left off.")).toBe(true);
  });

  it("the reviving line", () => {
    expect(revivingLine("api", "restarted", true)).toBe("Restarting api…, your note goes in when it's ready");
    expect(revivingLine("api", "reopened", false)).toBe("Reopening api…");
    expect(revivingLine("api", "up", true)).toBe("Queued for api — it goes in when it's ready");
  });
});

describe("the view", () => {
  function render(seed: (c: InstanceType<typeof QueryClient>) => void) {
    const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
    seed(c);
    return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(DecisionsView)));
  }

  it("the one card shape: the session and when, the headline once, the folds closed, two buttons that say what they do", () => {
    const html = render((c) => {
      c.setQueryData(["instances"], [halted("api"), halted("web")]);
    });
    expect(html).toMatch(/<article class="dc-card" data-kind="halted" data-tone="failed"/);
    // The head: the agent's logo, the session and when it asked. No type
    // badge, state chip, colour dot, repo or branch (those are in the
    // Details fold), no product name and no "asked"/"finished" verb.
    expect(html).toMatch(/<header class="dc-head-row"><img class="mf-agent-logo dc-head-mark" data-agent="claude"[^>]*\/><button type="button" class="dc-session"[^>]*>api<\/button><span class="dc-ago"[^>]*>· (just now|\d+ min ago|\d+ h ago|\d+ days ago)<\/span>/);
    const head = html.slice(html.indexOf('<header class="dc-head-row">'), html.indexOf("</header>"));
    for (const word of [">Claude Code<", "asked", "finished"]) expect(head).not.toContain(word);
    for (const gone of ["dc-type-badge", "dc-dot", "dc-repo", "dc-branch", "dc-quote", "mf-chip", "dc-stamp"]) expect(html).not.toContain(gone);
    // The headline appears once.
    expect(html.match(/<h2 class="dc-want">/g)).toHaveLength(1);
    // The folds are closed: titles with their counts, no body.
    expect(html).toMatch(/class="dc-fold" aria-expanded="false"><span class="dc-fold-mark"><svg[^>]*data-icon="chev-r"[\s\S]*?<\/svg><\/span>Files<span class="dc-fold-counts">3 · <span class="dc-add">\+40<\/span> <span class="dc-del">−10<\/span>/);
    expect(html).toMatch(/class="dc-fold" aria-expanded="false"><span class="dc-fold-mark"><svg[^>]*data-icon="chev-r"[\s\S]*?<\/svg><\/span>Details/);
    expect(html).not.toContain("dc-fold-body");
    // A failed stop: Please fix it (the only filled button) at the right,
    // Stop here… at its left with the pencil, each with its effect line;
    // Run it again (R) and Skip this stop as quiet buttons.
    expect(html).toMatch(/class="btn btn-primary dc-btn dc-yes dc-approve"[^>]*data-key="Y"[^>]*><span class="dc-btn-top"><svg[^>]*data-icon="check"[\s\S]*?<\/svg><span class="dc-btn-label">Please fix it<\/span><kbd>Y<\/kbd><\/span><span class="dc-btn-effect">The agent fixes it, then “[^”]+” runs again<\/span>/);
    expect(html).toMatch(/class="btn btn-secondary dc-btn dc-no"[^>]*data-key="N"[^>]*><span class="dc-btn-top"><svg[^>]*data-icon="send-back"[\s\S]*?<\/svg><span class="dc-btn-label">Stop here…<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">Ends the route here\. The work and the branch stay<\/span>/);
    expect(html.match(/btn-primary dc-btn/g)).toHaveLength(1);
    expect(html.indexOf("dc-btn dc-no")).toBeLessThan(html.indexOf("dc-btn dc-yes"));
    expect(html).toMatch(/class="btn btn-ghost dc-quiet"[^>]*data-key="R"[^>]*>Run it again<kbd>R<\/kbd>/);
    expect(html).toMatch(/class="btn btn-ghost dc-quiet"[^>]*>Skip this stop</);
    // The head (T-034): "Needs you 2", its parts, then Keys ▾ (folded: the
    // key line opens under it); every key is in the ? help too. The queue's
    // group heading has its own number.
    expect(html).toMatch(/<h1 class="dc-title" id="dc-title">Needs you<span class="dc-pill" id="dc-count" aria-label="2 need you">2<\/span><\/h1>/);
    // Two failed stops: Stopped or failing (SPEC §6.4), still THE count.
    expect(html).toContain('<span class="dc-parts" id="dc-parts">2 stopped</span>');
    expect(html).toMatch(/id="dc-keys-tog" aria-expanded="false"[^>]*>[\s\S]*? Keys /);
    expect(html).not.toContain('id="dc-keys"');
    expect(html).toContain("Keys: Y yes · ⇧Y yes when it sends work out of this computer · N no, with your why · 1–9 pick an answer on a question · S tell it something, without deciding · J not now · K back · E details · O open the session · D open the diff · R run a failed stop again · Z take back Not now, Leave it, or a Looks good that shipped nothing.");
    expect(html).toMatch(/<li class="dc-q-band" data-band="stopped">Stopped or failing<span class="dc-q-band-n"> 2<\/span><\/li>/);
    expect(html.match(/class="dc-q-band"/g)).toHaveLength(1);
    expect(html).not.toMatch(/<kbd>[←→]<\/kbd>/);
    expect(html.match(/<li class="dc-q[ "]/g)).toHaveLength(2);
    expect(html).toMatch(/<li class="dc-q dc-q-now" data-tone="failed">/);
    expect(html).toMatch(/id="dc-later"[^>]*>[\s\S]*?Not now <kbd>J<\/kbd>/);
  });

  it("a check card: its claims in a closed fold with their counts; a yes/no question: Yes and No…", () => {
    const html = render((c) => {
      c.setQueryData(["instances"], [inst("web")]);
      c.setQueryData(["todo-review"], [review("web")]);
    });
    expect(html).toMatch(/data-kind="ready_to_check" data-tone="done"/);
    expect(html).toMatch(/What it did<span class="dc-fold-counts">/);
    // Closed: the claims are behind the fold, not on the card.
    expect(html).not.toContain("dc-checkmark");
    expect(html).toMatch(/<span class="dc-btn-label">Looks great: mark it reviewed<\/span><kbd>Y<\/kbd>/);
    expect(html).toMatch(/<span class="dc-btn-label">Not quite…<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">You say why and the agent fixes it</);
    const q = inst("docs", { asking: { kind: "question", text: "Should I update the README too?", ts: NOW, dialog_id: null, parsed: false, source: null } });
    const qh = render((c) => c.setQueryData(["instances"], [q]));
    // The agent's question is the headline, in its own words.
    expect(qh).toContain('<h2 class="dc-want">Should I update the README too?</h2>');
    expect(qh).toMatch(/<span class="dc-btn-label">Yes<\/span><kbd>Y<\/kbd><\/span><span class="dc-btn-effect">Sends “Yes”</);
    expect(qh).toMatch(/<span class="dc-btn-label">No…<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">Sends No and your why</);
    expect(qh).toContain('data-tone="attention"');
  });

  it("an offline session's card says a note brings it back", () => {
    const html = render((c) => c.setQueryData(["instances"], [halted("api", { activity: "offline" })]));
    expect(html).toContain('data-presence="down"');
    expect(html).toContain("<b>api is offline.</b> A note restarts it and goes in when it&#x27;s ready.");
    // A failed stop keeps its two buttons: ending the route needs no agent.
    expect(html).toMatch(/class="btn btn-secondary dc-btn dc-no"[^>]*>[\s\S]*?<span class="dc-btn-label">Stop here…<\/span>/);
    expect(html).not.toMatch(/dc-no" disabled/);
  });

  it("a gone session's card offers a new session with it", () => {
    const html = render((c) => {
      c.setQueryData(["instances"], []);
      c.setQueryData(["recently-closed"], [{ id: "x", title: "web", folder: "/w/web", exists: false, repo: "/src/acme-web", branch: "feature/web" }]);
      c.setQueryData(["outbox"], { groups: { waiting: [{ key: "a", title: "web", kind: "approve", step: "commit", actions: ["ship"] } as OutboxWaiting] } });
    });
    expect(html).toContain('data-presence="gone"');
    // It says it is gone once, and nothing more: the buttons say the rest.
    expect(html).toContain('<p class="dc-banner" data-presence="gone"><b>web is gone — it was deleted.</b></p>');
    expect(html.match(/is gone/g)).toHaveLength(1);
    expect(html).toMatch(/<span class="dc-btn-label">Start a new one with this<\/span><kbd>Y<\/kbd><\/span><span class="dc-btn-effect">Starts one in acme-web with what this one was doing</);
    expect(html).toMatch(/<span class="dc-btn-label">Leave it<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">Takes it off this list\. Nothing else changes</);
    expect(html.indexOf("dc-btn dc-no")).toBeLessThan(html.indexOf("dc-btn dc-yes"));
  });

  it("nothing waiting: the app's own flock at rest, not a plain sentence", () => {
    const html = render((c) => c.setQueryData(["instances"], []));
    expect(html).toContain('class="dc-flock dc-flock-rest"');
    expect(html.match(/class="dc-bird"/g)).toHaveLength(3);
    // No session, so no agent at work: not "Your agents are working".
    expect(html).toContain("Nothing waits on you. No agent is working right now.");
  });
});
