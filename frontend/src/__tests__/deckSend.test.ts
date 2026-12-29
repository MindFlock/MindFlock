/** Needs you: an answer is sent at the click. No timer holds it back, no
 * GET /dialog goes first, a refusal comes back as one line for the card,
 * and Undo exists only where the server can take the decision back. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const calls: Array<{ path: string; json: unknown; keepalive?: boolean; method: string }> = [];
let respond: (path: string, json: unknown) => unknown = () => ({});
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
  const api = vi.fn(async (path: string, opts?: { json?: unknown; keepalive?: boolean }) => {
    calls.push({ path, json: opts?.json, keepalive: opts?.keepalive, method: opts?.json === undefined ? "GET" : "POST" });
    return respond(path, opts?.json);
  });
  return {
    api,
    instApi: (title: string, suffix: string, opts?: { json?: unknown }) => api("/api/instances/" + encodeURIComponent(title) + suffix, opts),
    ApiError,
  };
});
const toast = vi.fn();
const errorPop = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({ errorPop: (...a: unknown[]) => errorPop(...a) }));

const { ApiError } = await import("../api/client");
const { decisionCards } = await import("../lib/decisions");
const { runDecision, PROMPT_CHANGED, PROMPT_GONE } = await import("../lib/decisionsRun");
const { undoKind, returnedLine, withReturned, withoutReturned, notSentToast, RETURNED_MS, UNDO_MS } = await import("../lib/deckSend");

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const permission: Dialog = {
  id: "d1",
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command: "npm test",
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "No (esc)", kind: "no" },
  ],
};
const asking = inst("api", { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
const review = (id = "c1") => ({
  id,
  session: "web",
  title: "t",
  branch: "b",
  base: "main",
  ahead: 1,
  diff: { files: 1, added: 1, removed: 0 },
  pr: null,
  finished_at: NOW,
  claims: [],
  steps: [],
  verdict: { state: "open" as const },
  check: null,
});

beforeEach(() => {
  calls.length = 0;
  respond = () => ({});
  toast.mockClear();
  errorPop.mockClear();
});

describe("the answer goes out at the click", () => {
  it("the POST is made in the same tick as the click, before anything is awaited", () => {
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    // Read an hour ago: with its id as the pin, it is not read again first.
    void runDecision(c, c.approve.op!, { dialog: permission, loadedAt: Date.now() - 3_600_000 });
    expect(calls).toEqual([
      { path: "/api/instances/api/answer", json: { keys: ["1"], dialog_id: "d1", by: "user" }, keepalive: true, method: "POST" },
    ]);
  });

  it("one request in all: no GET /dialog before the answer", async () => {
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    expect(await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: 0 })).toBe(true);
    expect(calls.filter((x) => x.path.includes("/dialog"))).toEqual([]);
    expect(calls.filter((x) => x.path.endsWith("/answer"))).toHaveLength(1);
  });

  it("an answer outlives a closing tab: every answer route is sent keepalive", () => {
    expect(code("lib/flockActions.ts")).toContain('instApi(title, "/answer", { json, keepalive: true })');
    expect(code("lib/askSelect.ts")).toContain('instApi(title, "/answer", { json, keepalive: true })');
    expect(code("lib/ask.ts")).toMatch(/dialog_safe: true \},\s+keepalive: true/);
    expect(code("components/todo/review/data.ts")).toContain('{ method: "POST", json, keepalive: true }');
  });

  it("the deck holds nothing back: no Undo timer before the send, no flush on leaving", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).not.toContain("pagehide");
    expect(view).not.toContain("pending.current");
    expect(view).not.toMatch(/setTimeout\(\(\) => commit/);
    // The request starts before the card's flight, not in its callback.
    const decide = view.slice(view.indexOf("const decide = useCallback("), view.indexOf("const putLater = useCallback("));
    expect(decide.indexOf("send(card, op, text, revive, line, word)")).toBeGreaterThan(0);
    expect(decide.indexOf("send(card, op, text, revive, line, word)")).toBeLessThan(decide.indexOf("flyOff(card"));
  });
});

describe("a refusal comes back as one plain line", () => {
  const changed = () => new ApiError(409, "the prompt changed", { error: "the prompt changed", dialog_changed: true });
  const other: Dialog = { ...permission, id: "d2", command: "rm -rf build" };

  it("409 dialog_changed with another prompt up: nothing pressed, and the line says so", async () => {
    respond = (path) => {
      if (path.endsWith("/answer")) throw changed();
      return other; // GET /dialog: a different command
    };
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    const why: string[] = [];
    expect(await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: 0, onFail: (w) => why.push(w) })).toBe(false);
    // What changed, in words, then how to answer the one on screen now.
    expect(why).toHaveLength(1);
    expect(why[0]).toMatch(/^It now asks about another command: rm -rf build \(you answered .+\)\. Nothing was pressed\. Its card shows the prompt as it is now: answer again if you still mean it\.$/);
    expect(calls.filter((x) => x.path.endsWith("/answer"))).toHaveLength(1);
    // The deck shows it on the card: no pop over the card being read now.
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("the prompt is gone altogether: its own line", async () => {
    respond = (path) => {
      if (path.endsWith("/answer")) throw changed();
      return null;
    };
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    const why: string[] = [];
    await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: 0, onFail: (w) => why.push(w) });
    expect(why).toEqual([PROMPT_GONE]);
  });

  it("any other failure: the server's own reason", async () => {
    respond = () => {
      throw new ApiError(502, "tmux refused the keys", null);
    };
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    const why: string[] = [];
    expect(await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: 0, onFail: (w) => why.push(w) })).toBe(false);
    expect(why).toEqual(["tmux refused the keys"]);
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("without onFail (the other surfaces) the error pop still says it", async () => {
    respond = () => {
      throw new ApiError(502, "tmux refused the keys", null);
    };
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: 0 });
    expect(errorPop).toHaveBeenCalledTimes(1);
  });

  it("the line stays with the card, and with its session when the prompt (and so the key) changed", () => {
    const at = 1_000_000;
    let list = withReturned([], { key: "ask:api@d1", title: "api", why: PROMPT_CHANGED, at, follows: true });
    expect(returnedLine(list, { key: "ask:api@d1", title: "api" }, at + 1)).toBe(PROMPT_CHANGED);
    expect(returnedLine(list, { key: "ask:api@d2", title: "api" }, at + 1)).toBe(PROMPT_CHANGED);
    expect(returnedLine(list, { key: "ask:web@d9", title: "web" }, at + 1)).toBe("");
    // It does not stay for ever, and answering the card again clears it.
    expect(returnedLine(list, { key: "ask:api@d1", title: "api" }, at + RETURNED_MS + 1)).toBe("");
    list = withoutReturned(list, { key: "ask:api@d2", title: "api" });
    expect(list).toEqual([]);
    expect(notSentToast("api", "tmux refused the keys")).toBe("Not sent to api: tmux refused the keys");
  });

  it("any other refusal stays on its own card: never on the session's next card (judge 10 daily 2)", () => {
    const at = 1_000_000;
    // The server's own words for the route that a skip had just finished.
    const why = "this route has already finished";
    let list = withReturned([], { key: "card:paused-a328acf2a8f5", title: "search-index", why, at });
    expect(returnedLine(list, { key: "card:paused-a328acf2a8f5", title: "search-index" }, at + 1)).toBe(why);
    expect(returnedLine(list, { key: "card:review-9f1c", title: "search-index" }, at + 1)).toBe("");
    expect(returnedLine(list, { key: "flight:f_7d4feb:s2", title: "search-index" }, at + 1)).toBe("");
    // Answering another card of the session leaves that card's line alone.
    list = withoutReturned(list, { key: "card:review-9f1c", title: "search-index" });
    expect(list).toHaveLength(1);
  });

  it("a 409 because the prompt moved on follows the session; a route's 409 does not", async () => {
    let follows: boolean | undefined;
    respond = () => {
      throw new ApiError(409, "this route has already finished", { error: "this route has already finished", ok: false, step: "/api/flights/f/resume" });
    };
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    await runDecision(c, { op: "extra", act: "card", id: "paused-1", answer: "yes" } as never, { onFail: (_w, changed) => (follows = changed) });
    expect(follows).toBe(false);
    respond = () => {
      throw new ApiError(409, "The prompt changed", { error: "The prompt changed", code: "changed", ok: false });
    };
    await runDecision(c, { op: "extra", act: "card", id: "perm-1", answer: "yes" } as never, { onFail: (_w, changed) => (follows = changed) });
    expect(follows).toBe(true);
  });
});

describe("Undo only for what can really be taken back", () => {
  it("a key in a prompt, words, a route stop, a ship: none", () => {
    const [c] = decisionCards({ instances: [asking], dialogs: { api: permission } });
    expect(undoKind(c, c.approve.op!)).toBe("none");
    expect(undoKind(c, { op: "send" })).toBe("none");
    expect(undoKind(c, { op: "flight", verb: "done" })).toBe("none");
    expect(undoKind(c, { op: "ship_now" })).toBe("none");
    // SPEC §6.3: the Yes toast's Undo stays 4 s (it was 8 s before 1.0).
    expect(UNDO_MS).toBe(4000);
  });

  it("Looks good that shipped nothing: the reply carries an Undo that reopens the card", async () => {
    respond = (path, json) => ((json as { verdict?: string })?.verdict === "looks_good" ? { shipping: null, detail: "Marked reviewed. Its Fast-track is off, so nothing ships by itself." } : {});
    const [rc] = decisionCards({ instances: [inst("web")], reviews: [review()] });
    expect(undoKind(rc, rc.approve.op!)).toBe("server");
    let done: { line?: string; undo?: () => Promise<void> } = {};
    expect(await runDecision(rc, rc.approve.op!, { onDone: (d) => (done = d) })).toBe(true);
    expect(done.line).toBe("Marked reviewed. Its Fast-track is off, so nothing ships by itself.");
    expect(typeof done.undo).toBe("function");
    await done.undo!();
    expect(calls.map((x) => x.json)).toEqual([{ verdict: "looks_good" }, { verdict: "reopen" }]);
  });

  it("Looks good that started shipping, and Send back: no Undo", async () => {
    respond = () => ({ shipping: "pr", detail: "Marked reviewed; Fast-track carries it on until it is a pull request." });
    const [rc] = decisionCards({ instances: [inst("web")], reviews: [review()] });
    let done: { line?: string; undo?: () => Promise<void> } = {};
    await runDecision(rc, rc.approve.op!, { onDone: (d) => (done = d) });
    expect(done.undo).toBeUndefined();
    expect(done.line).toContain("Fast-track carries it on");
    respond = () => ({ shipping: null, detail: "Sent back to web." });
    await runDecision(rc, rc.reject.op!, { text: "grey button", onDone: (d) => (done = d) });
    expect(done.undo).toBeUndefined();
    expect(undoKind(rc, rc.reject.op!)).toBe("none");
  });
});
