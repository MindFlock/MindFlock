/** Saved routes for the route picker's tests and its ui sheet section
 * (RoutePicker.tsx): the 1.0 drawing's three starred routes, one more and a
 * built-in, in the server's order (built-ins first, then by name), which is
 * not the picker's. */
import type { FlightPlan, FlightStep } from "../../lib/flights";

export const step = (id: string, kind: string, title: string, config: Record<string, unknown> = {}): FlightStep =>
  ({ id, kind, title, config, on_fail: "halt" }) as FlightStep;

export const plan = (id: string, name: string, steps: FlightStep[], extra: Partial<FlightPlan> = {}): FlightPlan => ({
  id,
  name,
  description: "",
  builtin: false,
  trigger: { kind: "manual", schedule: null, paused: false } as FlightPlan["trigger"],
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps,
  updated: 0,
  ...extra,
});

export const SHIP_IT = plan(
  "p_ship",
  "Ship it",
  [
    step("s1", "agent", "Agent works"),
    step("s2", "test", "Run the tests"),
    step("s3", "review", "Second opinion"),
    step("s4", "ship", "Open a PR", { lane: "pr" }),
    step("s5", "checks", "Wait for green CI"),
  ],
  { starred: true, order: 1, needs_you: "asks you once, at green CI" },
);
export const TICKET = plan("p_ticket", "Ticket to merge", [step("s1", "agent", "Agent works"), step("s2", "ship", "Push", { lane: "push" })], {
  starred: true,
  order: 2,
  needs_you: "pauses before Push, as you asked",
});
export const DOCS = plan("p_docs", "Docs review", [step("s1", "agent", "Agent works"), step("s2", "you", "Look over the guide")], {
  starred: true,
  order: 3,
  needs_you: "asks you once, to look over the guide",
});
export const NIGHTLY = plan("p_night", "Nightly chores", [step("s1", "agent", "Update"), step("s2", "test", "Test")], {
  needs_you: "never asks you unless it fails",
});
export const BUILTIN = plan("builtin:pr", "Pull request", [step("s1", "agent", "Agent")], { builtin: true });

// The server's order: built-ins first, then by name — not the picker's.
export const PLANS = [BUILTIN, DOCS, NIGHTLY, SHIP_IT, TICKET];
