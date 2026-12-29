/** Decisions (lib/decisions): every source the "needs you" rule already
 * reads becomes one card, each card's Approve / Reject / Steer maps onto an
 * EXISTING action — or is disabled with the reason — the deck's order, and
 * the keys and swipes that drive it. */

import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";

vi.mock("../api/client", () => ({
  api: vi.fn(async () => ({})),
  instApi: vi.fn(async () => ({})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { decisionCards, deckOrder, deckKey, swipeCommand, dialogWant, agentWords, pickOption, titlesToRead, leftWords } = await import(
  "../lib/decisions"
);
const D = await import("../lib/decisions");
const U = await import("../lib/unattended");

const NOW = 1_797_000_000;

function inst(title: string, extra: Partial<Instance> = {}): Instance {
  return {
    title,
    branch: "b/" + title,
    repo: "/r",
    folder: "/r",
    folder_label: "r",
    program: "claude",
    provider: "claude",
    path: "/w/" + title,
    status: "running",
    started: true,
    tmux_name: title,
    provisioned: true,
    workspace_strategy: "worktree",
    in_place: false,
    diff_stat: { files: 2, additions: 30, deletions: 4 },
    workspace_missing: false,
    has_origin: true,
    stage: "agent",
    pr_url: null,
    queue: null,
    tokens: 0,
    tokens_in: 0,
    tokens_cache_read: 0,
    tokens_cache_write: 0,
    tokens_ctx: 0,
    tokens_ctx_window: 0,
    tokens_cost: 0,
    tokens_model: "",
    budget: null,
    activity: "idle",
    activity_since: NOW - 60,
    last_turn: null,
    setup: null,
    check: null,
    ports: null,
    ...extra,
  } as Instance;
}

const asking = (title: string, extra: Partial<Instance> = {}) =>
  inst(title, {
    activity: "clarify",
    asking: { kind: "dialog", text: null, ts: NOW - 30, dialog_id: "d1", parsed: true, source: null },
    last_turn: "I need to install the test deps first. Let me run npm install.",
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
    { key: "2", label: "Yes, and don't ask again for npm commands", kind: "always" },
    { key: "3", label: "No, and tell Claude what to do differently (esc)", kind: "no" },
  ],
};

const select: Dialog = {
  id: "s1",
  parsed: true,
  kind: "select",
  question: "Which database should I use?",
  command: null,
  options: [
    { key: "1", label: "Postgres", kind: "other" },
    { key: "2", label: "SQLite", kind: "other" },
    { key: "3", label: "Type something.", kind: "text" },
    { key: "4", label: "Chat about this", kind: "chat" },
  ],
  steps: [{ label: "Database", done: false }, { label: "Submit", done: false, submit: true }],
  step: 0,
};

const flightRow = (state: string, kind = "agent", stepTitle = "Review") =>
  ({ id: "f_" + state, plan_name: "Ticket to merge", cursor: 1, total: 3, state, step: { id: "s2", kind, title: stepTitle, state: "running", actor: "you" } }) as unknown as Instance["flight"];

describe("each source becomes a card", () => {
  it("a permission prompt: Approve presses its Yes, Reject its No, Steer No + the words — never Always", () => {
    const [c] = decisionCards({ instances: [asking("api")], dialogs: { api: permission } });
    expect(c.kind).toBe("permission");
    expect(c.want).toBe("Wants to run a command");
    expect(c.prep.command).toBe("npm install --save-dev vitest");
    expect(c.reason).toContain("Let me run npm install");
    expect(c.approve.op).toEqual({ op: "answer", key: "1" });
    expect(c.reject.op).toEqual({ op: "answer", key: "3" });
    expect(c.steer.op).toEqual({ op: "answer_then_send", key: "3" });
    expect(c.chip.label).toBe("Asks you");
    expect(c.prep.diff).toEqual({ files: 2, add: 30, del: 4 });
    // A new prompt on the same session is a new card.
    const [again] = decisionCards({ instances: [asking("api")], dialogs: { api: { ...permission, id: "d2" } } });
    expect(again.key).not.toBe(c.key);
  });

  it("a prompt not read yet: every action waits, saying so", () => {
    const [c] = decisionCards({ instances: [asking("api")], dialogs: {} });
    expect(c.loading).toBe(true);
    for (const a of [c.approve, c.reject, c.steer]) {
      expect(a.op).toBeNull();
      expect(a.why).toBe("Reading the prompt…");
    }
  });

  it("an unparsed prompt: nothing is pressed blind — disabled with the reason", () => {
    const [c] = decisionCards({ instances: [asking("api")], dialogs: { api: { id: "u", parsed: false, question: "Something?", command: null, options: [] } } });
    expect(c.approve.op).toBeNull();
    expect(c.reject.op).toBeNull();
    expect(c.steer.op).toBeNull();
    expect(c.approve.why).toMatch(/could not turn this one into buttons/);
    // Its card shows the session's own terminal (QuestionBlock LiveTerm).
    expect(c.unread).toBe(true);
  });

  it("a prompt with no plain Yes: Approve is disabled and points at 1–9", () => {
    const d: Dialog = { ...permission, options: [{ key: "1", label: "Trust this folder", kind: "other" }, { key: "2", label: "Exit", kind: "no" }] };
    const [c] = decisionCards({ instances: [asking("api")], dialogs: { api: d } });
    expect(c.approve.op).toBeNull();
    expect(c.approve.why).toMatch(/1–2/);
    expect(pickOption(c, "1")?.label).toBe("Trust this folder");
    expect(pickOption(c, "7")).toBeNull();
  });

  it("Claude's question prompt: pick 1–9, Cancel is Esc, Steer is 'Chat about this'", () => {
    const [c] = decisionCards({ instances: [asking("api")], dialogs: { api: select } });
    expect(c.kind).toBe("choice");
    expect(c.want).toBe("Asks you to choose: Which database should I use?");
    expect(c.approve.op).toBeNull();
    expect(c.approve.why).toMatch(/press 1–4/);
    expect(c.reject.op).toEqual({ op: "select", act: "cancel" });
    expect(c.steer.op).toEqual({ op: "select", act: "chat", key: "4" });
    // The options a key picks — the words options are the Steer box's.
    expect(c.prep.options?.map((o) => o.label)).toEqual(["Postgres", "SQLite"]);
  });

  it("a question asked in plain words: Reply is the Steer, Not now dismisses, Approve says why not", () => {
    const i = inst("docs", {
      asking: { kind: "question", text: "Should I also update the README?", ts: NOW - 10, dialog_id: null, parsed: false, source: null },
    });
    const [c] = decisionCards({ instances: [i] });
    expect(c.kind).toBe("question");
    expect(c.prep.question).toBe("Should I also update the README?");
    expect(c.approve.op).toBeNull();
    expect(c.approve.why).toMatch(/answer it in words/);
    expect(c.reject.op).toEqual({ op: "dismiss_question" });
    expect(c.steer.op).toEqual({ op: "send" });
    expect(c.steer.label).toBe("Reply");
    expect(titlesToRead({ instances: [i] })).toEqual([]);
  });

  it("a ship you asked to see first: Yes ships (named for the step); No is Not yet…, words to the agent", () => {
    const w: OutboxWaiting = { key: "approve:web", title: "web", kind: "approve", step: "push", since: NOW - 5, preview: { commit_message: "Fix login\n\nbody", files: 3, add: 40, del: 2 }, actions: ["ship", "diff"] };
    const [c] = decisionCards({ instances: [inst("web")], waiting: [w] });
    expect(c.kind).toBe("ship");
    expect(c.approve).toMatchObject({ label: "Push", op: { op: "ship_now" } });
    // SPEC §6.2: Not yet… holds it and the agent gets your why — never a
    // "Later" that decides nothing.
    expect(c.reject).toMatchObject({ label: "Not yet…", op: { op: "send" } });
    expect(c.prep.message).toBe("Fix login\n\nbody");
    expect(c.prep.diff).toEqual({ files: 3, add: 40, del: 2 });
    expect(c.steer.op).toEqual({ op: "send" });
  });

  it("a group's plan: Approve starts the workers (the bell's button); Steer goes to the lead", () => {
    const w: OutboxWaiting = {
      key: "plan:r1",
      title: "lead",
      kind: "plan",
      run: { id: "r1", name: "Split" },
      actions: ["approve", "open"],
      preview: { pieces: [{ title: "API", paths: ["api/"] }, { title: "UI", paths: ["ui/"] }] },
    };
    const [c] = decisionCards({ instances: [inst("lead")], waiting: [w] });
    expect(c.kind).toBe("team");
    expect(c.want).toBe("Wants to start 2 workers on a plan");
    expect(c.approve).toMatchObject({ label: "Start 2 workers", op: { op: "wait", key: "approve" } });
    expect(c.reject.op).toBeNull();
    expect(c.prep.plan?.map((p) => p.title)).toEqual(["API", "UI"]);
    expect(c.run).toEqual({ id: "r1", task: "", name: "Split" });
  });

  it("an escalation: Retry / Skip are the row's own; a budget pause raises (twice the budget it hit) or stops", () => {
    const stuck: OutboxWaiting = { key: "stuck:w", title: "w", kind: "stuck", run: { id: "r1", task: "t1" }, actions: ["retry", "retry_fresh", "skip", "open"], reason: "stuck for 20 min" };
    const [s] = decisionCards({ instances: [inst("w")], waiting: [stuck] });
    expect(s.approve.op).toEqual({ op: "wait", key: "retry" });
    expect(s.reject.op).toEqual({ op: "wait", key: "skip" });
    const budget: OutboxWaiting = { key: "budget:r1", title: "", kind: "budget", run: { id: "r1", name: "Split" }, actions: ["raise_budget", "stop"], reason: "Split hit $5.00" };
    const [b] = decisionCards({ instances: [], waiting: [budget] });
    // The bell no longer holds it: the card's own Yes raises, as the server's card does.
    expect(b.approve).toEqual({ label: "Raise the budget", op: { op: "extra", act: "raise_run", id: "r1", name: "Split", usd: 10 }, why: "Resumes the run with a $10.00 budget" });
    const [plain] = decisionCards({ instances: [], waiting: [{ ...budget, reason: "the budget is used up" }] });
    expect(plain.approve.op).toEqual({ op: "extra", act: "raise_run", id: "r1", name: "Split", usd: 0 });
    expect(plain.approve.why).toBe("Resumes the run");
    expect(b.reject.op).toEqual({ op: "cancel_run" });
    // No session to tell.
    expect(b.steer.op).toBeNull();
  });

  it("a route stop on you: All good / Not quite… (words), Skip this stop an extra; a Verify stop: Verified / Not verified…", () => {
    const [c] = decisionCards({ instances: [inst("r", { flight: flightRow("waiting_you") })] });
    expect(c.kind).toBe("route_step");
    expect(c.approve).toMatchObject({ label: "All good", op: { op: "flight", verb: "done" } });
    expect(c.reject).toMatchObject({ label: "Not quite…", op: { op: "send" } });
    expect(c.extras).toEqual([expect.objectContaining({ label: "Skip this stop", op: { op: "flight", verb: "skip" } })]);
    expect(c.flight).toMatchObject({ id: "f_waiting_you", step_id: "s2", verify: false });
    const [v] = decisionCards({ instances: [inst("r", { flight: flightRow("waiting_you", "verify", "Verify") })] });
    expect(v.want).toBe("Wants you to check its work (Verify)");
    expect(v.approve.label).toBe("Verified");
    expect(v.reject.label).toBe("Not verified…");
    expect(v.steer.op).toEqual({ op: "send" });
  });

  it("a route stop's Done goes to the stop the card shows, never the session row's older one", () => {
    // After a Skip the session row (polled) still says the stop before
    // (s1, "Build") while the server's waiting row names the next one as
    // `step` (core/outbox.py), not `step_id`: the card's words AND its id
    // come from that row. Mixing them posted Done to s1 → 409.
    const stale = { id: "f1", plan_name: "R", cursor: 0, total: 2, state: "waiting_you", step: { id: "s1", kind: "command", title: "Build", state: "skipped", actor: "agent" } } as unknown as Instance["flight"];
    const w = {
      key: "flight::f1::s2",
      title: "r",
      kind: "flight_you",
      reason: "Look it over",
      actions: ["done", "skip", "open"],
      flight: { id: "f1", plan_name: "R", step: "s2", step_title: "Look it over", kind: "you", items: [] },
    } as unknown as OutboxWaiting;
    const [c] = decisionCards({ instances: [inst("r", { flight: stale })], waiting: [w] });
    expect(c.kind).toBe("route_step");
    expect(c.want).toContain("“Look it over”");
    expect(c.flight).toMatchObject({ id: "f1", step_id: "s2", verify: false });
    expect(c.key).toBe("step:f1:s2");
  });

  it("a failed stop: fix it / stop the route, Run it again (R) and Skip this stop shown on the full card; paused: Carry on / Wait a bit… (words), Skip an extra", () => {
    const [h] = decisionCards({ instances: [inst("r", { flight: flightRow("halted") })] });
    expect(h.kind).toBe("halted");
    expect(h.chip).toEqual({ label: "Failed", tone: "failed" });
    // OD-6: Yes is the server's op/fix — the agent fixes it, then the stop
    // runs again by itself.
    expect(h.approve).toMatchObject({ label: "Please fix it", op: { op: "flight", verb: "fix" } });
    expect(h.reject).toMatchObject({ label: "Stop here…", op: { op: "flight", verb: "cancel" } });
    // OD-51: the two other actions are extras, marked for the full card.
    expect(h.extras).toEqual([
      expect.objectContaining({ label: "Run it again", op: { op: "flight", verb: "retry" }, key: "R", show_on_full: true }),
      expect.objectContaining({ label: "Skip this stop", op: { op: "flight", verb: "skip" }, show_on_full: true }),
    ]);
    expect(h.want).not.toMatch(/retry or skip/);
    const paused = { ...flightRow("paused"), reason: "halt point" } as Instance["flight"];
    const [p] = decisionCards({ instances: [inst("r", { flight: paused })] });
    expect(p.kind).toBe("route_paused");
    expect(p.approve.op).toEqual({ op: "flight", verb: "resume" });
    // OD-7: Hold it… — it stays paused and the agent gets your why.
    expect(p.reject).toMatchObject({ label: "Wait a bit…", op: { op: "send" } });
    expect(p.extras).toEqual([expect.objectContaining({ label: "Skip this stop", op: { op: "flight", verb: "skip_paused" } })]);
  });

  it("another of your devices' route: its buttons act from here (the device moves it on)", () => {
    const [c] = decisionCards({ instances: [inst("mini::r", { flight: flightRow("waiting_you"), device: "mini" })] });
    expect(c.device).toBe("mini");
    expect(c.approve.op).toEqual({ op: "flight", verb: "done" });
    expect(c.extras?.[0].op).toEqual({ op: "flight", verb: "skip" });
    expect(c.flight).toMatchObject({ id: "f_waiting_you", step_id: "s2", verify: false });
    // Words still reach the session (the send path forwards).
    expect(c.steer.op).toEqual({ op: "send" });
    expect(c.reject.op).toEqual({ op: "send" });
    // A failed stop there: Run it again and Skip move it on from here; the
    // fix and ending the route happen on that device.
    const [h] = decisionCards({ instances: [inst("mini::r", { flight: flightRow("halted"), device: "mini" })] });
    expect(h.approve.op).toBeNull();
    expect(h.approve.why).toMatch(/mini/);
    expect(h.extras?.map((x) => x.op)).toEqual([
      { op: "flight", verb: "retry" },
      { op: "flight", verb: "skip" },
    ]);
  });

  it("a device that isn't answering keeps the route's buttons: the click says so", () => {
    const [c] = decisionCards({ instances: [inst("mini::r", { flight: flightRow("halted"), device: "mini" })] });
    const away = D.withPresence(c, "away", { repo: "", repoPath: "", branch: "", provider: "" });
    expect(away.extras?.map((x) => x.op)).toEqual([
      { op: "flight", verb: "retry" },
      { op: "flight", verb: "skip" },
    ]);
  });

  it("a peer's shared session stays read-only: its route's buttons are off, naming the peer", () => {
    const [c] = decisionCards({
      instances: [inst("Bob::r", { flight: flightRow("halted"), device: "Bob", remote_peer: true } as Partial<Instance>)],
    });
    expect(c.approve.op).toBeNull();
    expect(c.approve.why).toBe("This session is shared with you from Bob's machine — only they can move its route on");
  });

  it("a scheduled run that failed says why, when, the fix and what Run it again does — not the agent's words", () => {
    const failure = {
      code: "signed_out",
      text: "Couldn't start: Claude is logged out on ethans-mac-mini",
      fix: "Log in there, then Run it again",
      retry: "Run it again starts the agent again with the same task",
      step: "Draft the post",
      at: 1765800000,
      device: "ethans-mac-mini",
    };
    const fl = { ...(flightRow("halted") as object), plan_name: "Weekly blog post", reason: "Halted at Draft the post", by: "schedule", failure } as Instance["flight"];
    const [c] = decisionCards({ instances: [inst("ethans-mac-mini::are-drafting-week-s-post", { flight: fl, device: "ethans-mac-mini" })] });
    expect(c.kind).toBe("halted");
    expect(c.want).toBe("Scheduled run of “Weekly blog post” didn't succeed");
    expect(c.reason).toBe("Couldn't start: Claude is logged out on ethans-mac-mini — Log in there, then Run it again");
    expect(c.failure).toEqual(failure);
    expect(c.since).toBe(1765800000);
    expect(c.extras?.[0]).toMatchObject({ label: "Run it again", why: "Run it again starts the agent again with the same task" });
    // The deck card draws the facts, not the agent quote.
    const { failureFacts } = U;
    expect(failureFacts(c.failure, 1765800000 + 7200).map((f) => f.label)).toEqual(["What happened", "Stopped at", "When", "What to do", "Run it again"]);
  });

  it("a remote halted route without a failure still shows the server's reason", () => {
    const fl = { ...(flightRow("halted") as object), reason: "Run the tests: exited 1" } as Instance["flight"];
    const [c] = decisionCards({ instances: [inst("mini::r", { flight: fl, device: "mini" })] });
    expect(c.reason).toBe("Run the tests: exited 1");
  });

  it("Plan first waiting for Go: Go lives on the Map — Approve says so", () => {
    const i = inst("p", { redzone: { plan_pending: 4 } as Instance["redzone"] });
    const [c] = decisionCards({ instances: [i] });
    expect(c.kind).toBe("plan");
    expect(c.want).toBe("Has a plan for 4 files and waits for your Go");
    expect(c.approve.op).toBeNull();
    expect(c.approve.why).toMatch(/Map/);
    expect(c.steer.op).toEqual({ op: "send" });
  });

  it("Ready to check: Looks good · Send back · Send back with a note; a gone session's card never dead-ends", () => {
    const card: ReviewCard = {
      id: "c1",
      session: "web",
      title: "Fix the login form",
      branch: "b/web",
      base: "main",
      ahead: 2,
      diff: { files: 3, added: 12, removed: 1 },
      pr: null,
      finished_at: NOW,
      claims: [{ text: "Login works with SSO" } as ReviewCard["claims"][number]],
      steps: [{ text: "Sign in", expect: "you land on the dashboard", result: null }],
      verdict: { state: "open" },
      check: null,
    };
    const [c] = decisionCards({ instances: [inst("web")], reviews: [card] });
    expect(c.kind).toBe("ready_to_check");
    expect(c.want).toBe("Finished: Fix the login form — does it look right?");
    expect(c.approve.op).toEqual({ op: "verdict", verdict: "looks_good" });
    expect(c.reject.op).toEqual({ op: "verdict", verdict: "send_back" });
    expect(c.steer).toMatchObject({ label: "Send back with a note", op: { op: "verdict", verdict: "send_back" } });
    expect(c.prep.steps).toEqual([{ text: "Sign in", expect: "you land on the dashboard", result: null }]);
    expect(c.prep.diff).toEqual({ files: 3, add: 12, del: 1 });
    // Its session gone for good: Looks good still marks it; Send back can't
    // reach anyone, so it is Dismiss; Steer starts a new session with it.
    const [gone] = decisionCards({ instances: [], reviews: [card] });
    expect(gone.presence).toBe("gone");
    expect(gone.approve.op).toEqual({ op: "verdict", verdict: "looks_good" });
    expect(gone.reject).toMatchObject({ label: "Dismiss", op: { op: "dismiss" } });
    expect(gone.steer).toMatchObject({ label: "Start a new session with a note", op: { op: "fresh" } });
    // A verdict in: no card.
    expect(decisionCards({ instances: [], reviews: [{ ...card, verdict: { state: "looks_good" } }] })).toEqual([]);
  });

  it("pushed, ready for a PR: Open PR… opens the PR dialog (a further choice); No is Not yet…", () => {
    const [c] = decisionCards({ instances: [inst("pr", { stage: "pushed" })] });
    expect(c.kind).toBe("ready_for_pr");
    expect(c.approve).toMatchObject({ label: "Open PR…", op: { op: "make_pr" }, opens: true });
    expect(c.reject).toMatchObject({ label: "Not yet…", op: { op: "send" } });
  });

  it("no card when nothing waits — a working session, or a provider that never classifies a prompt", () => {
    expect(decisionCards({ instances: [inst("busy", { activity: "working" })] })).toEqual([]);
    // An idle session with no `asking` (its CLI's prompts aren't read) is not a card.
    expect(decisionCards({ instances: [inst("aider", { program: "aider", provider: "aider" })] })).toEqual([]);
  });
});

describe("the deck's order", () => {
  const review: ReviewCard = {
    id: "c9",
    session: "z",
    title: "",
    branch: "",
    base: "",
    ahead: 0,
    diff: { files: 0, added: 0, removed: 0 },
    pr: null,
    finished_at: NOW,
    claims: [],
    steps: [],
    verdict: { state: "open" },
    check: null,
  };
  const sources = () => ({
    instances: [
      inst("pushed", { stage: "pushed" }),
      inst("halt", { flight: flightRow("halted") }),
      inst("step", { flight: flightRow("waiting_you") }),
      asking("ask"),
      inst("z"),
    ],
    waiting: [{ key: "approve:ship", title: "ship", kind: "approve", step: "commit", actions: ["ship"] } as OutboxWaiting],
    dialogs: { ask: permission },
    reviews: [review],
  });

  it("needs-you order (asking, approval, your step, halted), then Ready to check, then ready for a PR", () => {
    const kinds = decisionCards({ ...sources(), instances: [...sources().instances, inst("ship")] }).map((c) => c.kind);
    expect(kinds).toEqual(["permission", "ship", "route_step", "halted", "ready_to_check", "ready_for_pr"]);
  });

  it("Later moves a card to the back, in the order they were put there; decided cards are out", () => {
    const cards = decisionCards(sources());
    const keys = cards.map((c) => c.key);
    const order = deckOrder(cards, [keys[1], keys[0]]).map((c) => c.key);
    expect(order.slice(-2)).toEqual([keys[1], keys[0]]);
    expect(order[0]).toBe(keys[2]);
    expect(deckOrder(cards, [], new Set([keys[0]])).map((c) => c.key)).toEqual(keys.slice(1));
    expect(leftWords(0)).toBe("Nothing left");
    expect(leftWords(1)).toBe("1 left");
    expect(leftWords(4)).toBe("4 left");
  });

  it("only sessions on a dialog have their prompt read", () => {
    expect(titlesToRead(sources())).toEqual(["ask"]);
  });
});

describe("words a non-programmer reads", () => {
  it("says what a prompt wants in plain words", () => {
    expect(dialogWant({ question: "Do you want to make this edit to app.ts?", command: null })).toBe("Wants to change a file");
    expect(dialogWant({ question: "Do you want to create notes.md?", command: null })).toBe("Wants to create a file");
    expect(dialogWant({ question: "Allow fetch of https://example.com?", command: null })).toBe("Wants to look something up on the web");
    expect(dialogWant({ question: "Do you trust the files in this folder?", command: null })).toBe("Wants your OK to work in this folder");
    expect(dialogWant({ question: "Proceed?", command: "rm -rf build" })).toBe("Wants to run a command");
    expect(dialogWant(null)).toBe("Wants your permission");
  });

  it("a Bash command that mentions writing still says it runs a command (walk F11)", () => {
    expect(dialogWant({ heading: "Bash command", question: "Bash command — Write the invoices to a CSV file. Do you want to proceed?", command: "python scripts/export.py > out/invoices.csv" })).toBe("Wants to run a command");
    expect(dialogWant({ heading: "shell", question: "Delete the old exports?", command: null })).toBe("Wants to run a command");
    expect(dialogWant({ heading: "Edit file", question: "Do you want to make this edit to app.py?", command: null })).toBe("Wants to change a file");
  });

  it("keeps the END of a long reply — where the agent says what it wants", () => {
    const long = "A".repeat(300) + ". Then I ran the tests. Shall I push it now?";
    const w = agentWords(long, 60);
    expect(w.startsWith("…")).toBe(true);
    expect(w).toContain("Shall I push it now?");
    expect(agentWords("  short\n reply ")).toBe("short reply");
    expect(agentWords(null)).toBe("");
  });
});

describe("the keyboard", () => {
  const k = (key: string, extra: Record<string, boolean> = {}) => deckKey({ key, ...extra });
  it("Y is yes, N is no, J or ↓ is not now, K or ↑ is back", () => {
    expect(k("y")).toEqual({ cmd: "approve" });
    // Shift+Y is still Yes, marked: the one key a clean outward Yes takes (T-179).
    expect(k("Y", { shiftKey: true })).toEqual({ cmd: "approve", shift: true });
    expect(k("n")).toEqual({ cmd: "reject" });
    expect(k("j")).toEqual({ cmd: "later" });
    expect(k("ArrowDown")).toEqual({ cmd: "later" });
    expect(k("k")).toEqual({ cmd: "back" });
    expect(k("ArrowUp")).toEqual({ cmd: "back" });
  });
  it("no arrow key decides a card; S tells it something without deciding (T-165)", () => {
    // → approved whatever was on top; an arrow is how a person moves about.
    expect(k("ArrowRight")).toBeNull();
    expect(k("ArrowLeft")).toBeNull();
    // 0.24's Steer key is back, as "Tell it something…" (SPEC §12.2 Q4/K16).
    expect(k("s")).toEqual({ cmd: "steer" });
    expect(k("S")).toEqual({ cmd: "steer" });
    expect(k("u")).toBeNull();
    expect(k("Enter")).toBeNull();
    expect(k(" ")).toBeNull();
  });
  it("Z and Ctrl/⌘+Z undo; E the folds; O opens; D the diff; R runs a failed stop again; 1–9 pick an answer", () => {
    expect(k("z")).toEqual({ cmd: "undo" });
    expect(k("z", { ctrlKey: true })).toEqual({ cmd: "undo" });
    expect(k("z", { metaKey: true })).toEqual({ cmd: "undo" });
    expect(k("e")).toEqual({ cmd: "details" });
    expect(k("o")).toEqual({ cmd: "open" });
    expect(k("d")).toEqual({ cmd: "diff" });
    expect(k("r")).toEqual({ cmd: "again" });
    expect(k("3")).toEqual({ cmd: "pick", key: "3" });
    expect(k("0")).toBeNull();
  });
  it("leaves alone: typing, Alt, other Ctrl keys, auto-repeat, keys it doesn't know", () => {
    expect(deckKey({ key: "y" }, true)).toBeNull();
    expect(deckKey({ key: "n" }, true)).toBeNull();
    expect(k("y", { altKey: true })).toBeNull();
    expect(k("y", { ctrlKey: true })).toBeNull();
    expect(k("y", { repeat: true })).toBeNull();
    expect(k("x")).toBeNull();
  });
  it("the only gesture is down for not now: a sideways swipe decides nothing", () => {
    expect(swipeCommand(120, 10)).toBeNull();
    expect(swipeCommand(-120, 30)).toBeNull();
    expect(swipeCommand(20, -140)).toBeNull();
    expect(swipeCommand(-10, 130)).toEqual({ cmd: "later" });
    expect(swipeCommand(50, 40)).toBeNull();
  });
});
