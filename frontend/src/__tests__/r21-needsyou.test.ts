/** Round 21 (JUDGE-R21-2 #1): ONE Needs-you list. The bell, the Sky's Needs
 * you strip/panel and the lower bar's Needs you tab all read lib/needsYou's
 * `needsYouRows` (through `useNeedsYou`), so a session that asks, a route at a
 * Wait for me stop and a halted route show up in every one of them, in the
 * same order, under one count. */

import { describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting, TestPlan } from "../api/types";
import type { Flight, FlightRow } from "../lib/flights";
import { code, fn, has } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { needsYouRows, attentionRows, needsYouBadge, needsYouTitles, withFlightRows, NEEDS_YOU_KINDS } = await import("../lib/needsYou");

const NOW = Date.now() / 1000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, status: "running", activity: "idle", stage: "agent", branch: "", activity_since: NOW - 60, ...extra }) as Instance;

const steps = [
  { id: "s1", kind: "agent", title: "Agent works the ticket", config: {} },
  { id: "s2", kind: "checks", title: "CI checks", config: {} },
  { id: "s3", kind: "you", title: "Wait for me: Try it on staging", config: {} },
];
function flight(id: string, session: string, state: Flight["state"], cursor: number, reason = ""): Flight {
  return {
    id,
    plan_id: "adhoc",
    plan_name: "Ticket to PR",
    steps,
    subject: {},
    session,
    repo_root: "/r",
    branch: "b",
    state,
    cursor,
    step_states: {},
    reason,
    history: [],
    started: NOW - 600,
    updated: NOW - 60,
    finished: 0,
    by: "user",
  } as unknown as Flight;
}
function row(f: Flight): FlightRow {
  const s = f.steps[f.cursor];
  return {
    id: f.id,
    plan_name: f.plan_name,
    cursor: f.cursor,
    total: f.steps.length,
    state: f.state,
    step: { id: s.id, kind: s.kind, title: s.title, state: "pending", actor: s.kind === "you" ? "you" : "robot" },
  };
}

// The judges' fixture: one session asking, one route at a Wait for me stop,
// one route halted at CI checks, one session just working.
const fAsk = flight("f_ask", "ask", "running", 0);
const fYou = flight("f_you", "you", "waiting_you", 2);
const fHalt = flight("f_halt", "halt", "halted", 1, "CI checks failed: 2 of 14 checks red");
const fWork = flight("f_work", "work", "running", 0);
const FLIGHTS = [fAsk, fYou, fHalt, fWork];
const INSTANCES = [
  inst("work", { activity: "working", flight: row(fWork) }),
  inst("halt", { stage: "pushed", flight: row(fHalt) }),
  inst("you", { flight: row(fYou) }),
  inst("ask", { asking: { kind: "question", text: "Redis or in-memory?", ts: NOW } as Instance["asking"], flight: row(fAsk) }),
];

describe("the one Needs-you list", () => {
  it("asking + Wait for me + halted, in that order; the working session is not in it", () => {
    const rows = needsYouRows({ instances: INSTANCES, waiting: [], flights: FLIGHTS });
    expect(rows.map((r) => [r.title, r.kind])).toEqual([
      ["ask", "asking"],
      ["you", "wait_for_me"],
      ["halt", "halted"],
    ]);
    // The asking row carries its question (the bell's and the panel's strip).
    expect(rows[0].attn?.question).toBe("Redis or in-memory?");
    // The routes carry their full flight (the panel's stop block) …
    expect(rows[1].flight?.id).toBe("f_you");
    expect(rows[2].flight?.id).toBe("f_halt");
    // … and the halted one says why, with Retry / Skip on offer.
    expect(rows[2].waiting).toMatchObject({ kind: "flight_halted", reason: "CI checks failed: 2 of 14 checks red", actions: ["retry", "skip", "open"] });
    // A halted route outranks its session's "ready for PR".
    expect(rows.filter((r) => r.title === "halt")).toHaveLength(1);
  });

  it("is the same list (and count) whatever surface asks", () => {
    const a = needsYouRows({ instances: INSTANCES, waiting: [], flights: FLIGHTS });
    const b = needsYouRows({ instances: INSTANCES, waiting: [], flights: FLIGHTS });
    expect(a.map((r) => r.key)).toEqual(b.map((r) => r.key));
    expect(needsYouBadge(a)).toEqual({ count: 3, failing: true });
    expect(needsYouTitles(INSTANCES, [], FLIGHTS)).toEqual(["ask", "you", "halt"]);
  });

  it("nothing needs you → an empty list and no badge", () => {
    const rows = needsYouRows({ instances: [inst("work", { activity: "working", flight: row(fWork) })], waiting: [], flights: [fWork] });
    expect(rows).toEqual([]);
    expect(needsYouBadge(rows)).toEqual({ count: 0, failing: false });
  });

  it("the session rows alone are enough (an older server, flights not loaded yet)", () => {
    const rows = needsYouRows({ instances: INSTANCES, waiting: undefined, flights: null });
    expect(rows.map((r) => r.kind)).toEqual(["asking", "wait_for_me", "halted"]);
    expect(rows[2].waiting).toMatchObject({ kind: "flight_halted", flight: { id: "f_halt", step_id: "s2", step_title: "CI checks" } });
  });

  it("a route the session rows don't show yet, or one with no session, still counts", () => {
    const loose = flight("f_loose", "", "halted", 1, "lint failed");
    const rows = needsYouRows({ instances: [inst("you")], waiting: [], flights: [fYou, loose] });
    expect(rows.map((r) => [r.key, r.title, r.kind])).toEqual([
      ["you", "you", "wait_for_me"],
      ["flight:f_loose", "", "halted"],
    ]);
    // No session to jump to: Ctrl+K N skips it.
    expect(needsYouTitles([inst("you")], [], [fYou, loose])).toEqual(["you"]);
  });

  it("the server's own Wait-for-me row and the session row are one row", () => {
    const listed: OutboxWaiting[] = [{ key: "k", title: "you", kind: "flight_you", reason: "Needs you: Try it on staging" }];
    const merged = withFlightRows(listed, INSTANCES, FLIGHTS);
    expect(merged.filter((w) => w.title === "you")).toHaveLength(1);
    const rows = needsYouRows({ instances: INSTANCES, waiting: listed, flights: FLIGHTS });
    expect(rows.find((r) => r.title === "you")?.flight?.id).toBe("f_you");
  });

  it("approvals come after a question, behaviors after checks", () => {
    const approve: OutboxWaiting = { key: "a", title: "work", kind: "approve", step: "commit" };
    const plan = { id: "p1", title: "Login", state: "ready", steps: [{ id: "1", result: "fail" }], verdict: "fail" } as unknown as TestPlan;
    const rows = needsYouRows({ instances: INSTANCES, waiting: [approve], flights: FLIGHTS, testPlans: [plan] });
    const kinds = rows.map((r) => r.kind);
    expect(kinds.slice(0, 4)).toEqual(["asking", "approval", "wait_for_me", "halted"]);
    // Every row's kind is one the phone page names too.
    for (const k of kinds) expect(NEEDS_YOU_KINDS).toContain(k);
  });
});

describe("a session's own verify is one bell row", () => {
  it("drops the Behaviors row for a plan its session row already shows", () => {
    const plan = { id: "p1", title: "Login", state: "due", steps: [{ id: "1", text: "Log in" }] } as unknown as TestPlan;
    const base = attentionRows({ instances: INSTANCES, waiting: [], flights: FLIGHTS, testPlans: [plan] });
    expect(base.some((r) => r.kind === "behaviors")).toBe(true);
    const withVerify = [...INSTANCES, { ...inst("v1"), verify: { state: "failed", plan: "p1" } } as unknown as Instance];
    const rows = attentionRows({ instances: withVerify, waiting: [], flights: FLIGHTS, testPlans: [plan] });
    expect(rows.some((r) => r.kind === "behaviors")).toBe(false);
  });
});

// The owner's "3 need you with every session closed": a check made BEFORE
// the merge left "blocked — needs you: run aws sso login", then its session
// was closed. Nobody is left to carry it on, and it sat in the list for days.
describe("a verify nobody is left to ask about", () => {
  const blocked = (id: string, walker: string, extra: Record<string, unknown> = {}) =>
    ({
      id,
      title: id,
      repo_root: "/home/u/repo",
      branch: "feature/" + id,
      state: "generated",
      live_at: 0,
      merged_at: 0,
      steps: [{ id: "s1", text: "Open the page" }],
      runs: [
        {
          at: NOW - 86400,
          by: "agent",
          session: walker,
          prelive: true,
          verdict: "partial",
          results: { s1: { result: "blocked", note: "needs you: run aws sso login", at: NOW - 86400, by: "agent" } },
        },
      ],
      ...extra,
    }) as unknown as TestPlan;
  const count = (instances: Instance[], plan: TestPlan) =>
    attentionRows({ instances, waiting: [], flights: [], testPlans: [plan] }).filter((r) => r.kind === "behaviors").length;

  it("is not a row once its session and its walker are both closed", () => {
    expect(count([inst("other")], blocked("sc-1", "sc-1"))).toBe(0);
    expect(count([inst("other")], blocked("sc-2", "verify-sc-2-abc1234"))).toBe(0);
    expect(count([], blocked("sc-1", "sc-1"))).toBe(0);
  });

  it("is a row while the session it covers is open (by title, or repo + branch)", () => {
    expect(count([inst("sc-1")], blocked("sc-1", "verify-sc-1-abc1234"))).toBe(1);
    const twin = inst("sc-1-copy", { branch: "feature/sc-1", repo: "repo" } as Partial<Instance>);
    expect(count([twin], blocked("sc-1", "verify-sc-1-abc1234"))).toBe(1);
  });

  it("is a row while the session that walked it is open", () => {
    expect(count([inst("pr-repo-12")], blocked("some-plan", "pr-repo-12"))).toBe(1);
  });

  it("is a row with no session at all once the work has shipped", () => {
    expect(count([], blocked("sc-1", "sc-1", { state: "due", live_at: NOW - 60 }))).toBe(1);
  });

  it("a failed check goes the same way", () => {
    const failed = (extra: Record<string, unknown> = {}) =>
      blocked("sc-9", "sc-9", {
        runs: [{ at: NOW - 60, by: "agent", session: "sc-9", prelive: true, verdict: "fail", results: { s1: { result: "fail", note: "500", at: NOW - 60, by: "agent" } } }],
        ...extra,
      });
    expect(count([], failed())).toBe(0);
    expect(count([inst("sc-9")], failed())).toBe(1);
  });
});

describe("every surface reads it", () => {
  it("Decisions' Needs you (lib/waiting), and the bell's line pointing there", () => {
    // The bell's Needs-you section moved to To-do, and To-do folded into
    // Decisions: its Needs you group is lib/waiting's needs — the counted
    // rows, by THE urgency order; the bell keeps one line.
    const list = fn("lib/waiting.ts", "waitingList");
    expect(has(list, "const needs = byUrgency(rows.filter((r) => countsAsNeedsYou(r)));")).toBe(true);
    expect(has(fn("lib/waiting.ts", "useWaiting"), "const rows = useAttentionRows();")).toBe(true);
    expect(has(fn("components/todo/TodoDialog.tsx", "TodoBoard"), "const all = useWaiting();")).toBe(true);
    const bell = fn("components/NotificationsBell.tsx", "NotificationsBell");
    expect(has(bell, "const needs = useNeedsYou();")).toBe(true);
    // Its one line prints THE count: the server's (lib/oneList, T-173).
    expect(has(bell, "const needN = oneCount ? oneCount.count : attn.length;")).toBe(true);
    expect(has(bell, "{waitingLine(needN)}")).toBe(true);
  });

  it("the Sky's drawer keeps no second Needs you list or count (T-046: Needs you is its own view)", () => {
    const drawer = fn("components/flights/SkyDrawer.tsx", "SkyDrawer");
    expect(has(drawer, "useNeedsYou(")).toBe(false);
    expect(has(fn("components/flights/SkyDrawer.tsx", "DrawerBandTab"), "useNeedsYou(")).toBe(false);
    expect(code("components/flights/SkyDrawer.tsx")).not.toContain("needsYouFlights");
  });

  it("the lower bar's Needs you tab", () => {
    const bar = code("components/LowerBar.tsx");
    expect(bar).toContain("const tally = todoTally(oneCount ? oneCount.count : ownNeeds, useTodoBadge());");
    expect(bar).toContain("const ownNeeds = needsYouCount(useNeedsYou());");
  });

  it("a halted route has Retry / Skip in the bell", () => {
    const w = code("components/outbox/WaitingRow.tsx");
    expect(w).toContain('if (w.kind === "flight_halted") return <FlightHaltedRow w={w} row={row} shown={shown} />;');
    expect(has(w, "stepRetry(fl.id, fl.step.id)")).toBe(true);
  });

  it("a prompt with nothing to press draws no empty box in To-do's Blocking rows", () => {
    // The row draws the prompt's own choices only when there are some to
    // press; otherwise it offers Answer… (the ask pop-up) — never an empty
    // strip or a free-text box for a permission prompt.
    const row = code("components/todo/TodoRow.tsx");
    expect(row).toContain("return !!d && d.parsed && d.options.length > 0");
    expect(row).not.toContain("<AnswerStrip");
    expect(code("components/todo/BlockingDetail.tsx")).not.toContain("<AnswerStrip");
  });
});
