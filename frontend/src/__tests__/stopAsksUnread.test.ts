/** A stop that finished but whose result could not be read (`detail.ask`
 * "unread", backend flights.py `unread_ask`): it is never run again by
 * itself and never passed by itself. The person gets its sentence, what it
 * said, and three answers — Run it again (the step retry), Count it as
 * passed (Done), Stop the route — on every surface that words a parked
 * stop. And a stop that ran more than once says why (`repeats`). */

/// <reference types="vite/client" />
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Flight, FlightStep, StepRunState } from "../lib/flights";
import type { DiagramNode } from "../lib/flightDiagram";

vi.mock("../api/client", () => ({
  api: vi.fn(async () => ({})),
  ApiError: class extends Error {},
  instApi: vi.fn(),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  documentElement: { classList: { contains: () => false, add: () => {}, remove: () => {}, toggle: () => {} } },
};

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const A = await import("../lib/stopAsks");
const { flightStops } = await import("../lib/flightDiagram");
const { hereStop } = await import("../components/flights/useSessionLine");
const { freeStopRemedies } = await import("../components/flights/useGroundedLine");
const { YouStepActions } = await import("../components/flights/FlightStrip");
const { repeatLines, repeatsOf } = await import("../lib/flights");

const step = (id: string, kind: string, title: string): FlightStep => ({ id, kind, title, config: {}, on_fail: "agent" }) as unknown as FlightStep;
const rec = (state: string, note = "", detail: Record<string, unknown> = {}, more: Record<string, unknown> = {}): StepRunState => ({ state, since: 0, note, detail, rounds: 0, ...more }) as unknown as StepRunState;

const SAID = "I went through the change and wrote my notes in REVIEW.md.";
const NOTE = "Security review finished but its result could not be read";
const REVIEW = step("s2", "review", "Security review");
const unread = (over: Partial<Flight> = {}): Flight =>
  ({
    id: "f_u",
    plan_name: "Ticket to merge",
    session: "lead",
    steps: [step("s1", "agent", "Work"), REVIEW, step("s3", "ship", "Push")],
    cursor: 1,
    state: "waiting_you",
    reason: "",
    history: [],
    step_states: {
      s1: rec("done"),
      s2: rec("waiting_you", NOTE, { ask: "unread", said: SAID, findings: "" }),
      s3: rec("pending"),
    },
    ...over,
  }) as unknown as Flight;

const nodeAt = (f: Flight): DiagramNode => flightStops(f).find((n) => n.index === f.cursor)!;

function withClient(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>([^<]+)<\/button>/g)].map((m) => m[1]);

describe("a stop whose result could not be read", () => {
  it("is its own ask, on any kind of stop, and never on a failure handed to you", () => {
    expect(A.flightAsk(unread())).toBe("unread");
    expect(A.stopAskOf(step("x", "judge", "Judge"), rec("waiting_you", "", { ask: "unread" }))).toBe("unread");
    expect(A.stopAskOf(REVIEW, rec("waiting_you", "", { ask: "unread", failed_reason: "x" }))).toBe("");
    expect(A.stopAskOf(REVIEW, rec("running", "", { ask: "unread" }))).toBe("");
  });

  it("offers Run it again first, then Count it as passed", () => {
    expect(A.askOffers("unread")!.map((o) => [o.key, o.label, o.primary])).toEqual([
      ["retry", "Run it again", true],
      ["done", "Count it as passed", false],
    ]);
    expect(A.askRetries("unread")).toBe(true);
    expect(A.askRetries("owed")).toBe(false);
  });

  it("shows what it said, not findings", () => {
    const d = unread().step_states.s2.detail;
    expect(A.askTextOf("unread", d)).toBe(SAID);
    expect(A.askTextOf("unresolved", d)).toBe("");
    expect(A.askRoom("unread", d)).toBeGreaterThan(0);
    expect(A.askRoom("unread", {})).toBe(0);
  });

  it("the route strip says so in plain words, with the three answers", () => {
    const html = withClient(createElement(YouStepActions, { flight: unread() }));
    expect(html).toContain(NOTE);
    expect(html).toContain(SAID);
    expect(html).toContain('aria-label="What it said"');
    expect(buttons(html)).toEqual(["Run it again", "Count it as passed", "Stop the route"]);
  });

  it("the stop's dialog retries with those words and shows what it said", () => {
    const f = unread();
    const h = hereStop(f, nodeAt(f));
    expect(h.ask).toBe("unread");
    expect(h.retry).toBe(true);
    expect(h.primary).toBe("retry");
    expect(h.done).toBe("done");
    expect(h.findings).toBe(SAID);
    expect(h.words.retry?.[0]).toBe("Run it again");
    expect(h.words.done?.[0]).toBe("Count it as passed");
  });

  it("a chain with no session offers the same retry", () => {
    const f = unread({ session: "" });
    expect(freeStopRemedies(f, nodeAt(f)).retry).toBe(true);
  });
});

describe("why a stop ran again", () => {
  it("is one line per repeat, oldest first", () => {
    const r = rec("running", "", {}, {
      starts: 3,
      repeats: [
        { run: 2, at: 10, why: "after the agent's fix (round 1): the security review has 1 finding:" },
        { run: 3, at: 20, why: "the reviewer did not finish — asking another reviewer" },
      ],
    });
    expect(repeatLines(r)).toEqual([
      "Run 2: after the agent's fix (round 1): the security review has 1 finding:",
      "Run 3: the reviewer did not finish — asking another reviewer",
    ]);
  });

  it("is empty for a stop that ran once, and for an older server's record", () => {
    expect(repeatLines(rec("done"))).toEqual([]);
    expect(repeatsOf(null)).toEqual([]);
    expect(repeatsOf(rec("done", "", {}, { repeats: [{ run: 2, at: 1, why: " " }, "x"] }))).toEqual([]);
  });
});
