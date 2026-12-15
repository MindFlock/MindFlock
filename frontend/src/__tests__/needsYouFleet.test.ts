/** ONE "needs you" count (pass-1 judge B2): the rule of .100x common.md in
 * lib/needsYou, over the fleet the judge saw on screen and over each state
 * on its own. Something counts when it is stopped until the person acts — a
 * question, a permission, a route stop waiting on you, a route paused before
 * a step, a halted route — once per session or sessionless route, on any
 * device, a worker of an orchestrator included. Offline is NOT counted. */

import { describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import type { Flight, FlightRow } from "../lib/flights";
import instancesRaw from "./fixtures/fleet/fleet-instances.json?raw";
import flightsRaw from "./fixtures/fleet/fleet-flights.json?raw";
import waitingRaw from "./fixtures/fleet/fleet-outbox.json?raw";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const {
  needsYouRows,
  needsYouCount,
  needsYouBadge,
  needsYouByDevice,
  needsYouTitles,
  attentionRows,
  countsAsNeedsYou,
  deviceOfTitle,
  COUNTED_KINDS,
  NEEDS_YOU_KINDS,
} = await import("../lib/needsYou");
const { deriveSessionState } = await import("../lib/sessionState");
const { chipOf } = await import("../lib/stateWords");
const { placePill, todoTally, BLOCKING_KINDS } = await import("../lib/todoHub");
const { HALT_POINT_REASON } = await import("../lib/flightDiagram");

const FLEET = {
  instances: JSON.parse(instancesRaw) as Instance[],
  flights: JSON.parse(flightsRaw) as Flight[],
  waiting: JSON.parse(waitingRaw) as OutboxWaiting[],
  testPlans: [],
};

/** A session's chip as the rail draws it: its state, then the table's word. */
const chip = (i: Instance) => chipOf(deriveSessionState(i, { activity: i.activity }), i);
const byTitle = (t: string) => FLEET.instances.find((i) => i.title === t)!;

describe("the fleet scenario (the judge's B2 screen)", () => {
  const rows = needsYouRows(FLEET);

  it("needs you: six — five here, one on ethans-mac-mini; db-migration (Offline) is not one", () => {
    expect(rows.map((r) => r.title).sort()).toEqual(
      [
        "billing-export", // Permission
        "worker-charts", // Permission, a worker of orchestrator
        "docs-refresh", // Your step
        "search-index", // Paused before a step
        "flaky-ci", // Halted
        "ethans-mac-mini::android-release", // Permission, the other device
      ].sort()
    );
    expect(needsYouCount(rows)).toBe(6);
    expect(needsYouBadge(rows)).toEqual({ count: 6, failing: true });
    expect(Object.fromEntries(needsYouByDevice(rows))).toEqual({ "": 5, "ethans-mac-mini": 1 });
    expect(rows.some((r) => r.title === "db-migration")).toBe(false);
  });

  it("the broad list still has Offline db-migration, and the count never takes it", () => {
    const all = attentionRows(FLEET);
    expect(all.find((r) => r.title === "db-migration")?.kind).toBe("broken");
    expect(needsYouCount(all)).toBe(6);
  });

  it("every surface's count is the same number", () => {
    // The top bar Decisions badge (the fleet's GET /api/todo/badge answer).
    const pill = placePill(todoTally(needsYouCount(rows), { count: 2, needs_you: 2, open: 2, ready: 3 }));
    expect(pill).toEqual({ n: 6, tone: "need", label: "6 need you" });
    // Ctrl+K N walks the same six sessions.
    expect(needsYouTitles(FLEET.instances, FLEET.waiting, FLEET.flights)).toHaveLength(6);
    // The device headers add up to it.
    expect([...needsYouByDevice(rows).values()].reduce((a, b) => a + b, 0)).toBe(needsYouCount(rows));
  });

  it("chips say the table's words, in its tones", () => {
    const want: Record<string, [string, string]> = {
      "billing-export": ["Asks permission", "attention"],
      "worker-charts": ["Asks permission", "attention"],
      "ethans-mac-mini::android-release": ["Asks permission", "attention"],
      "docs-refresh": ["Your turn", "attention"],
      "search-index": ["Paused", "attention"],
      "flaky-ci": ["Step failed", "failed"],
      "db-migration": ["Agent closed", "failed"],
      "api-auth": ["Working", "working"],
      "release-notes": ["Awaiting task", "quiet"],
    };
    for (const [t, [label, tone]] of Object.entries(want)) expect([chip(byTitle(t)).label, chip(byTitle(t)).tone], t).toEqual([label, tone]);
  });
});

// --- Each state on its own ------------------------------------------------- //

const NOW = Date.now() / 1000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, status: "running", activity: "idle", stage: "agent", branch: "", activity_since: NOW - 60, ...extra }) as Instance;
const flight = (state: FlightRow["state"], extra: Partial<FlightRow> = {}): FlightRow =>
  ({
    id: "f_" + state,
    plan_name: "Ticket to PR",
    cursor: 1,
    total: 3,
    state,
    step: { id: "s2", kind: "you", title: "Try it on staging", state, actor: "you" },
    ...extra,
  }) as FlightRow;
const ask = (kind: "dialog" | "question") => ({ asking: { kind, text: "Proceed?", ts: NOW - 5, dialog_id: kind === "dialog" ? "d1" : null } }) as Partial<Instance>;
const count = (...instances: Instance[]) => needsYouCount(needsYouRows({ instances, waiting: [], flights: [] }));

describe("what counts as needing you", () => {
  it("a question in words: Question, counted", () => {
    const i = inst("q", { activity: "clarify", ...ask("question") });
    expect(count(i)).toBe(1);
    expect(chip(i)).toMatchObject({ key: "question", label: "Question", tone: "attention" });
  });

  it("a permission prompt (a tool-approval dialog): Permission, counted", () => {
    const i = inst("p", { activity: "clarify", ...ask("dialog") });
    expect(count(i)).toBe(1);
    expect(chip(i)).toMatchObject({ key: "permission", label: "Asks permission", tone: "attention" });
  });

  it("a route stop waiting on you: Your step, counted", () => {
    const i = inst("y", { flight: flight("waiting_you") });
    expect(count(i)).toBe(1);
    expect(chip(i)).toMatchObject({ key: "your_step", label: "Your turn", tone: "attention" });
    expect(deriveSessionState(i, { activity: "idle" }).label).toBe("Your turn: Try it on staging");
  });

  it("a route paused before a step at its halt point: Paused, counted; a pause a person made is not", () => {
    const halt = inst("h", { flight: flight("paused", { reason: HALT_POINT_REASON } as Partial<FlightRow>) });
    expect(count(halt)).toBe(1);
    expect(chip(halt)).toMatchObject({ key: "paused", label: "Paused", tone: "attention" });
    const byYou = inst("u", { flight: flight("paused") });
    expect(count(byYou)).toBe(0);
  });

  it("a halted route: Halted (red), counted", () => {
    const i = inst("x", { flight: flight("halted", { reason: "exited 1" } as Partial<FlightRow>) });
    expect(count(i)).toBe(1);
    expect(chip(i)).toMatchObject({ key: "halted", label: "Step failed", tone: "failed" });
  });

  it("an offline session: Offline (red), NOT counted — its action is Restart", () => {
    const i = inst("off", { activity: "offline" });
    expect(count(i)).toBe(0);
    expect(chip(i)).toMatchObject({ key: "offline", label: "Agent closed", tone: "failed" });
    expect(attentionRows({ instances: [i], waiting: [], flights: [] }).map((r) => r.kind)).toEqual(["broken"]);
  });

  it("a worker of an orchestrator that asks counts like any session", () => {
    const lead = inst("lead", { activity: "working" });
    const worker = inst("worker-ui", { activity: "clarify", parent: "lead", ...ask("dialog") } as Partial<Instance>);
    expect(count(lead, worker)).toBe(1);
  });

  it("another device's sessions count under that device, a halted route included", () => {
    const remote = inst("mini::android", { activity: "clarify", device: "mini", ...ask("dialog") } as Partial<Instance>);
    const halted = inst("mini::ios", { device: "mini", flight: flight("halted") } as Partial<Instance>);
    const offline = inst("mini::backup", { device: "mini", activity: "offline" } as Partial<Instance>);
    const rows = needsYouRows({ instances: [remote, halted, offline], waiting: [], flights: [] });
    expect(rows.map((r) => [r.title, r.kind])).toEqual([
      ["mini::android", "asking"],
      ["mini::ios", "halted"],
    ]);
    expect(Object.fromEntries(needsYouByDevice(rows))).toEqual({ mini: 2 });
    expect(deviceOfTitle("mini::ios")).toBe("mini");
    expect(deviceOfTitle("local")).toBe("");
  });

  it("a session that asks AND whose route halted is counted once", () => {
    const i = inst("both", { activity: "clarify", ...ask("question"), flight: flight("halted") });
    expect(count(i)).toBe(1);
  });

  it("working, idle, failing checks and ready for a PR are not counted", () => {
    expect(count(inst("w", { activity: "working" }), inst("i"), inst("c", { check: { state: "failed", rc: 1 } } as Partial<Instance>))).toBe(0);
  });

  it("the counted kinds are To-do's Blocking kinds, and are on the phone's list", () => {
    expect([...COUNTED_KINDS]).toEqual(["asking", "approval", "wait_for_me", "halted", "plan"]);
    expect(BLOCKING_KINDS).toBe(COUNTED_KINDS);
    for (const k of COUNTED_KINDS) expect(NEEDS_YOU_KINDS).toContain(k);
    expect(NEEDS_YOU_KINDS.filter((k) => !countsAsNeedsYou(k))).toEqual(["broken", "checks", "behaviors", "ready"]);
  });

  it("needsYouCount filters a broader list, so an offline row can't be counted by mistake", () => {
    expect(needsYouCount([{ kind: "broken" }, { kind: "asking" }, { kind: "ready" }])).toBe(1);
  });
});
