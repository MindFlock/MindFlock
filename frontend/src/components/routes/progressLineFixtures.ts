/** Sample routes for the ProgressLine sheet (progress-line.html) and its
 * tests: the `routes-running` preview scenario's three routes as flight
 * records (scripts/mfpreview/scenarios.py "two-stop", "five-stop",
 * "failed"), "Ship it" at stop 5 of 5, and one route per drawing rule (a
 * stop that needs you, a halt point, a loop, a group, stops that run at once,
 * a skipped stop, a long route, a split, a saved route). Not app data. */
import type { Flight, FlightState, FlightStep, StepRunState, StepState } from "../../lib/flights";

type StepIn = Partial<FlightStep> & { kind: string; title: string };

function steps(list: StepIn[]): FlightStep[] {
  return list.map((s, i) => ({ id: "s" + (i + 1), config: {}, on_fail: "halt", ...s }));
}

function rec(state: StepState, extra: Partial<StepRunState> = {}): StepRunState {
  return { state, since: 0, note: "", detail: {}, rounds: 0, ...extra };
}

export function sampleFlight(
  name: string,
  list: StepIn[],
  cursor: number,
  state: FlightState,
  records: Record<number, StepRunState> = {},
  extra: Partial<Flight> = {}
): Flight {
  const st = steps(list);
  const step_states: Record<string, StepRunState> = {};
  for (const [i, r] of Object.entries(records)) step_states[st[Number(i)].id] = r;
  return {
    id: "f-" + name.toLowerCase().replace(/\W+/g, "-"),
    plan_id: "",
    plan_name: name,
    steps: st,
    subject: { kind: "manual", source: "", id: "", title: "", url: "" },
    session: "sample",
    repo_root: "",
    branch: "",
    state,
    cursor,
    step_states,
    reason: "",
    history: [],
    started: 0,
    updated: 0,
    finished: 0,
    by: "user",
    ...extra,
  };
}

const SHIP_IT: StepIn[] = [
  { kind: "agent", title: "Agent works" },
  { kind: "command", title: "Run the tests", config: { command: "npm test" } },
  { kind: "review", title: "Second opinion" },
  { kind: "ship", title: "Open a PR", config: { lane: "pr" } },
  { kind: "checks", title: "Wait for green CI" },
];

/** "Ship it" at stop 5 of 5, waiting for CI. */
export const SHIP_IT_AT_5 = sampleFlight("Ship it", SHIP_IT, 4, "running", {
  0: rec("done"),
  1: rec("done", { detail: { receipt: "312 passed" } }),
  2: rec("done"),
  3: rec("done", { detail: { receipt: "PR #318" } }),
  4: rec("running", { note: "5 of 7 green" }),
});

/** routes-running · api-auth: "Test and settle", 2 stops, at the second. */
export const TWO_STOP = sampleFlight(
  "Test and settle",
  [
    { kind: "command", title: "Run the tests", config: { command: "true" } },
    { kind: "wait", title: "Let CI settle", config: { seconds: 3600 } },
  ],
  1,
  "running",
  { 0: rec("done"), 1: rec("running") }
);

/** routes-running · docs-refresh: "Publish the guide", 5 stops, at the third. */
export const FIVE_STOP = sampleFlight(
  "Publish the guide",
  [
    { kind: "command", title: "Lint", config: { command: "true" } },
    { kind: "command", title: "Build the docs", config: { command: "true" } },
    { kind: "wait", title: "Let the preview deploy", config: { seconds: 3600 } },
    { kind: "you", title: "Look over the guide", config: { text: "Read the preview" } },
    { kind: "ship", title: "Push", config: { lane: "push" } },
  ],
  2,
  "running",
  { 0: rec("done"), 1: rec("done"), 2: rec("running") }
);

/** routes-running · flaky-ci: "Fix the flaky test", its Command stop failed. */
export const FAILED = sampleFlight(
  "Fix the flaky test",
  [
    { kind: "command", title: "Run the tests", config: { command: "echo 'FAIL src/App.test.tsx: 2 failed, 41 passed'; exit 1" } },
    { kind: "you", title: "Check the fix", config: { text: "Re-run CI" } },
  ],
  0,
  "halted",
  { 0: rec("failed", { note: "FAIL src/App.test.tsx: 2 failed, 41 passed", detail: { receipt: "2 of 43 failed" } }) },
  { reason: "Run the tests failed: 2 of 43 failed" }
);

/** Ship it waiting on you at "Look it over" (stop 3 of 5). */
export const NEEDS_YOU = sampleFlight(
  "Ticket to merge",
  [
    { kind: "agent", title: "Agent works" },
    { kind: "command", title: "Run the tests" },
    { kind: "you", title: "Look it over", config: { text: "Check the screenshots" } },
    { kind: "ship", title: "Open a PR", halt: true, config: { lane: "pr" } },
    { kind: "checks", title: "Wait for green CI" },
  ],
  2,
  "waiting_you",
  { 0: rec("done"), 1: rec("done"), 2: rec("waiting_you") }
);

/** Paused at a halt point before Push. */
export const PAUSED = sampleFlight(
  "Reindex and push",
  [
    { kind: "command", title: "Rebuild the index" },
    { kind: "ship", title: "Push", halt: true, config: { lane: "push" } },
  ],
  1,
  "paused",
  { 0: rec("done") }
);

/** A loop (↺ ×3), a group of three, two stops at once and a skipped stop. */
export const SHAPES = sampleFlight(
  "Nightly chores",
  [
    { kind: "command", title: "Update deps" },
    { kind: "command", title: "Lint", parallel: { id: "p_1" } },
    { kind: "command", title: "Types", parallel: { id: "p_1" } },
    { kind: "test", title: "Run the tests" },
    { kind: "loop", title: "Loop", config: { times: 3 } },
    { kind: "command", title: "Bundle", group: { id: "g1", name: "Build", plan_id: "" } },
    { kind: "command", title: "Sign", group: { id: "g1", name: "Build", plan_id: "" } },
    { kind: "command", title: "Upload", group: { id: "g1", name: "Build", plan_id: "" } },
    { kind: "notify", title: "Tell me" },
  ],
  5,
  "running",
  { 0: rec("skipped"), 1: rec("done"), 2: rec("done"), 3: rec("done"), 4: rec("done", { detail: { runs: 3 } }), 5: rec("running") }
);

/** Fourteen stops: the dots fold to nine and "+n", the full line scrolls. */
export const LONG = sampleFlight(
  "Release train",
  Array.from({ length: 14 }, (_, i) => ({ kind: i % 3 === 0 ? "agent" : i % 3 === 1 ? "command" : "review", title: "Stop " + (i + 1) })),
  11,
  "running",
  Object.fromEntries(Array.from({ length: 11 }, (_, i) => [i, rec("done")]))
);

/** A split and a join: the line plus "Open on the canvas". */
export const COMPLEX = sampleFlight(
  "Fan out the fixes",
  [
    { kind: "agent", title: "Plan the fixes" },
    { kind: "split", title: "Split into workers" },
    { kind: "join", title: "Wait for workers" },
    { kind: "ship", title: "Open a PR" },
  ],
  1,
  "running",
  { 0: rec("done"), 1: rec("running") }
);

/** A saved route with no run: every stop to come. */
export const SAVED = { name: "Ship it", steps: steps(SHIP_IT) };

export const SAMPLES: { label: string; flight: Flight }[] = [
  { label: "Ship it at stop 5 of 5", flight: SHIP_IT_AT_5 },
  { label: "routes-running · api-auth · 2 stops", flight: TWO_STOP },
  { label: "routes-running · docs-refresh · 5 stops", flight: FIVE_STOP },
  { label: "routes-running · flaky-ci · failed", flight: FAILED },
  { label: "Needs you", flight: NEEDS_YOU },
  { label: "Paused at a halt point", flight: PAUSED },
  { label: "Loop, group, at once, skipped", flight: SHAPES },
  { label: "14 stops", flight: LONG },
  { label: "Split and join", flight: COMPLEX },
];
