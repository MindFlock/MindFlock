/** Decisions, the view and its seams: each card action goes out through the
 * endpoint its own surface already uses (lib/decisionsRun); the view is one
 * of the main area's views (lib/viewMode VIEWS, `#needs-you`, Alt+J,
 * the palette); and it draws the top card, the counter and the empty state. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
// These pin the deck (one card at a time): the view opens on it unless the
// person picked the List (lib/deckMode).

const calls: Array<{ path: string; json: unknown }> = [];
vi.mock("../api/client", () => {
  const api = vi.fn(async (path: string, opts?: { json?: unknown }) => {
    calls.push({ path, json: opts?.json });
    return {};
  });
  return {
    api,
    instApi: (title: string, suffix: string, opts?: { json?: unknown }) => api("/api/instances/" + encodeURIComponent(title) + suffix, opts),
    ApiError: class extends Error {},
  };
});
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));


const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { queryClient } = await import("../state/queries");
const { useUi } = await import("../state/store");
const { decisionCards } = await import("../lib/decisions");
const { runDecision } = await import("../lib/decisionsRun");
const { VIEWS, viewLabel, toggleView } = await import("../lib/viewMode");
const { viewHash, parseViewHash } = await import("../lib/surfaceHash");
const { KEYMAP } = await import("../lib/keymap");
const { DecisionsView } = await import("../components/decisions/DecisionsView");

// A server render has no document: a quiet one stands in (after the
// imports — the store reads a real one when it loads).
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

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({
    title,
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "idle",
    activity_since: NOW,
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    ...extra,
  }) as Instance;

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
const askingInst = inst("api", {
  activity: "clarify",
  asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null },
});

beforeEach(() => {
  calls.length = 0;
});

describe("each action goes out the way its own surface sends it", () => {
  it("Approve on a permission presses the dialog's own key, pinned to its id", async () => {
    const [c] = decisionCards({ instances: [askingInst], dialogs: { api: permission } });
    expect(await runDecision(c, c.approve.op!, { dialog: permission, loadedAt: Date.now() })).toBe(true);
    expect(calls).toEqual([{ path: "/api/instances/api/answer", json: { keys: ["1"], dialog_id: "d1", by: "user" } }]);
  });

  it("Steer on a permission: No, then the words, dialog-safe", async () => {
    vi.useFakeTimers();
    try {
      const [c] = decisionCards({ instances: [askingInst], dialogs: { api: permission } });
      const p = runDecision(c, c.steer.op!, { dialog: permission, loadedAt: Date.now(), text: "use pnpm instead" });
      await vi.runAllTimersAsync();
      expect(await p).toBe(true);
    } finally {
      vi.useRealTimers();
    }
    expect(calls[0]).toEqual({ path: "/api/instances/api/answer", json: { keys: ["2"], dialog_id: "d1", by: "user" } });
    expect(calls[1]).toEqual({ path: "/api/instances/api/send", json: { text: "use pnpm instead", dialog_safe: true } });
  });

  it("a question: Reply sends the words; Not now dismisses it", async () => {
    const q = inst("docs", { asking: { kind: "question", text: "README too?", ts: NOW, dialog_id: null, parsed: false, source: null } });
    const [c] = decisionCards({ instances: [q] });
    await runDecision(c, c.steer.op!, { text: "yes please" });
    await runDecision(c, c.reject.op!);
    expect(calls.map((x) => x.path)).toEqual(["/api/instances/docs/send", "/api/instances/docs/asking/dismiss"]);
    expect(calls[0].json).toEqual({ text: "yes please", dialog_safe: true });
  });

  it("a held ship: ship-now; a failed stop: op/fix, the route's cancel, then its retry / skip extras", async () => {
    const w: OutboxWaiting = { key: "a", title: "web", kind: "approve", step: "commit", actions: ["ship"] };
    const [ship] = decisionCards({ instances: [inst("web")], waiting: [w] });
    await runDecision(ship, ship.approve.op!);
    const flight = { id: "f1", plan_name: "R", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Test", state: "failed", actor: "agent" } };
    const [h] = decisionCards({ instances: [inst("r", { flight: flight as Instance["flight"] })] });
    await runDecision(h, h.approve.op!);
    await runDecision(h, h.reject.op!);
    for (const x of h.extras || []) await runDecision(h, x.op!);
    expect(calls.map((x) => x.path)).toEqual([
      "/api/instances/web/ship-now",
      "/api/flights/f1/steps/s1/op/fix",
      "/api/flights/f1/cancel",
      "/api/flights/f1/steps/s1/retry",
      "/api/flights/f1/steps/s1/skip",
    ]);
  });

  it("a group's plan: the bell's Start the workers; Ready to check: the card's verdict, the note riding along", async () => {
    const w: OutboxWaiting = { key: "plan:r1", title: "lead", kind: "plan", run: { id: "r1" }, actions: ["approve"], preview: { pieces: [{ title: "A", paths: [] }] } };
    queryClient.setQueryData(["outbox"], { groups: { waiting: [w] } });
    const [plan] = decisionCards({ instances: [inst("lead")], waiting: [w] });
    await runDecision(plan, plan.approve.op!);
    const review = {
      id: "c1",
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
    };
    const [rc] = decisionCards({ instances: [inst("web")], reviews: [review] });
    await runDecision(rc, rc.steer.op!, { text: "the button is still blue" });
    await runDecision(rc, rc.approve.op!);
    expect(calls).toEqual([
      { path: "/api/runs/r1/plan/approve", json: {} },
      { path: "/api/todo/review/c1/verdict", json: { verdict: "send_back", note: "the button is still blue" } },
      { path: "/api/todo/review/c1/verdict", json: { verdict: "looks_good" } },
    ]);
  });

  it("nothing is sent without its words", async () => {
    const q = inst("docs", { asking: { kind: "question", text: "?", ts: NOW, dialog_id: null, parsed: false, source: null } });
    const [c] = decisionCards({ instances: [q] });
    expect(await runDecision(c, c.steer.op!, { text: "   " })).toBe(false);
    expect(calls).toEqual([]);
  });
});

describe("Decisions is one of the main area's views", () => {
  it("is the lower bar's Needs you, after Terminals and Routes, has its own address, and Ctrl+Y leaves it for the grid, then Routes", () => {
    expect(VIEWS).toEqual(["grid", "routes", "decisions"]);
    expect(viewLabel("decisions")).toBe("Needs you");
    expect(viewHash({ view: "decisions", skyMode: "all", focused: "x" })).toBe("#needs-you");
    expect(parseViewHash("#needs-you")).toEqual({ view: "decisions", focus: "" });
    // The old address still lands (SPEC §14.1).
    expect(parseViewHash("#decisions")).toEqual({ view: "decisions", focus: "" });
    useUi.setState({ view: "decisions" } as never);
    toggleView();
    expect(useUi.getState().view).toBe("grid");
    toggleView();
    expect(useUi.getState().view).toBe("routes");
  });

  it("has its own shortcut, Alt+J, which goes back to the grid when pressed again", () => {
    const k = KEYMAP.find((b) => b.id === "decisions");
    expect(k).toMatchObject({ key: "j", alt: true });
    // No other binding takes Alt+J.
    expect(KEYMAP.filter((b) => b.key === "j" && b.alt && !b.mod)).toHaveLength(1);
    useUi.setState({ view: "grid" } as never);
    k!.run({} as KeyboardEvent);
    expect(useUi.getState().view).toBe("decisions");
    k!.run({} as KeyboardEvent);
    expect(useUi.getState().view).toBe("grid");
  });
});

describe("the ask pop-up stays out of the deck's way", () => {
  it("doesn't open by itself while Decisions shows — the deck answers the prompt", async () => {
    const { askSuppressed } = await import("../lib/ask");
    const item = { title: "api", kind: "dialog" as const, text: "", ts: NOW, dialogId: "d1", key: "d:d1@1", parsed: true };
    const base = { popupOn: true, memory: { handled: () => false }, focused: null, typedAt: 0, otherDialog: false };
    expect(askSuppressed(item, base)).toBe("");
    expect(askSuppressed(item, { ...base, deck: true })).toBe("deck");
    // The setting off still says so first.
    expect(askSuppressed(item, { ...base, popupOn: false, deck: true })).toBe("off");
  });
});

describe("the view", () => {
  function render(seed: (c: InstanceType<typeof QueryClient>) => void) {
    const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
    seed(c);
    return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(DecisionsView)));
  }

  it("shows the top card — who, what it wants, what to look at — the count and the two buttons", () => {
    // The oldest card is on top (T-034: oldest first in each group): the
    // ship asked long before the route stopped.
    const w: OutboxWaiting = { key: "a", title: "web", kind: "approve", step: "push", actions: ["ship"], since: 1000, preview: { commit_message: "Fix login", files: 2, add: 9, del: 1 } };
    const html = render((c) => {
      c.setQueryData(["instances"], [inst("web"), inst("r", { flight: { id: "f1", plan_name: "R", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Test", state: "failed", actor: "agent" } } as unknown as Instance["flight"] })]);
      c.setQueryData(["outbox"], { groups: { waiting: [w] } });
    });
    expect(html).toContain('id="decisions-view"');
    expect(html).toContain("2 need you");
    expect(html).toContain("Wants to send its work to the remote (push)");
    expect(html).toContain("Fix login");
    // What it will ship is the one thing to look at.
    expect(html).toMatch(/class="dc-look"[\s\S]*?<span class="dc-look-text">Fix login<\/span>/);
    expect(html).not.toContain("Look at:");
    expect(html).toMatch(/Files<span class="dc-fold-counts">2 · <span class="dc-add">\+9<\/span> <span class="dc-del">−1<\/span>/);
    // A ship says what it does in its button, and under it.
    expect(html).toMatch(/class="btn btn-primary dc-btn dc-yes dc-approve"[^>]*>[\s\S]*?<span class="dc-btn-label">Push<\/span><kbd>⇧Y<\/kbd><\/span><span class="dc-btn-effect">Pushes the branch to the remote</);
    expect(html).toMatch(/<span class="dc-btn-label">Not yet…<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">Nothing ships\. The agent gets your why</);
    // No button says Reject, Approve or Steer, and nothing is shown disabled
    // with a list of reasons.
    for (const gone of [">← Reject", "Approve →", "↑ Steer", "dc-why", "↓ Later"]) expect(html).not.toContain(gone);
    expect(html).toContain("Next: r — Stopped at “Test” on R");
    // The pile: one neutral edge per card behind — no coloured card edges.
    expect(html.match(/class="dc-ghost /g)).toHaveLength(1);
    expect(html).toMatch(/class="dc-ghost dc-ghost-1" aria-hidden="true"/);
    expect(html).not.toContain("dc-stamp");
  });

  it("the pile shows at most two edges, and none for the last card", () => {
    const flight = (id: string) =>
      ({ id, plan_name: "R", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Test", state: "failed", actor: "agent" } }) as unknown as Instance["flight"];
    const four = render((c) => c.setQueryData(["instances"], ["a", "b", "c", "d"].map((t) => inst(t, { flight: flight("f" + t) }))));
    expect(four).toContain("4 need you");
    expect(four.match(/class="dc-ghost /g)).toHaveLength(2);
    const one = render((c) => c.setQueryData(["instances"], [inst("a", { flight: flight("fa") })]));
    expect(one).toContain("1 needs you");
    expect(one).not.toContain("dc-ghost");
  });

  it("with nothing waiting: Nothing needs you, the resting flock, and the way to Your list (SPEC §6.4)", () => {
    const html = render((c) => {
      c.setQueryData(["instances"], [inst("busy", { activity: "working", task_headline: "Fix the flaky upload test" }), inst("calm")]);
    });
    // One agent is at work, so the SPEC's words stand.
    expect(html).toContain("<h2>Nothing waits on you. Your agents are working.</h2>");
    expect(html).toContain('class="dc-flock dc-flock-rest"');
    expect(html).toMatch(/id="dc-empty-yourlist"[^>]*>Open Your list</);
    // No running time in the view but the queue's waits: the working list
    // (with its states) is gone from the empty state.
    expect(html).not.toContain("Fix the flaky upload test");
    expect(html).not.toContain('id="dc-queue"');
  });
});
