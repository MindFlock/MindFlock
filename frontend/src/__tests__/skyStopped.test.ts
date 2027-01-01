/** Sky and routes clarity, round 3 — when things stop or go wrong: an offline
 * agent's chip on the Sky (and its Needs-you row) carries Restart; a route
 * whose session was closed says so, not only in a tooltip; a failed stop's
 * dialog says the failure once ("It failed: test_export_empty"), a pause says
 * whose it is; an ended route offers "Run again" (the vocabulary's word),
 * never "Fly again". */

import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Flight, FlightStep, StepRunState } from "../lib/flights";
import type { DiagramNode } from "../lib/flightDiagram";
import type { SessionState } from "../lib/sessionState";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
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
const { SkyStateChip } = await import("../components/flights/SkyLine");
const { YouStepActions, GONE_LINE } = await import("../components/flights/FlightStrip");
const { hereStop } = await import("../components/flights/useSessionLine");
const RS = await import("../lib/routeStart");
const API = await import("../lib/flightsApi");

const NOW = Math.floor(Date.now() / 1000);
const step = (id: string, kind: string, title: string): FlightStep => ({ id, kind, title, config: {}, on_fail: "halt" }) as FlightStep;
const rec = (state: string, note = ""): StepRunState => ({ state, since: NOW - 60, note, detail: {}, rounds: 0 }) as unknown as StepRunState;
const STEPS = [step("s1", "agent", "Work"), step("s2", "checks", "CI checks"), step("s3", "ship", "Push")];
const flight = (over: Partial<Flight> = {}): Flight =>
  ({
    id: "f_1", plan_id: "p", plan_name: "Ship it", steps: STEPS, subject: {}, session: "sc-1", repo_root: "/r", branch: "b",
    state: "halted", cursor: 1, step_states: { s1: rec("done"), s2: rec("failed"), s3: rec("pending") },
    reason: "CI checks failed: test_export_empty", history: [], started: NOW - 600, updated: NOW - 60, finished: 0, by: "user", ...over,
  }) as unknown as Flight;
const node = (over: Partial<DiagramNode> = {}): DiagramNode =>
  ({ id: "stop:s2", kind: "stop", row: "main", title: "CI checks", sub: "", state: "halted", icon: "checks", step: STEPS[1], index: 1, editable: false, ...over }) as DiagramNode;

function withClient(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const offline: SessionState = { state: "offline", label: "Offline", tone: "broken", inBell: true, restartable: true, hint: "The agent's terminal is gone — Restart relaunches it (resuming the conversation)" };

describe("an offline agent carries its remedy on the Sky", () => {
  it("the chip says Offline (a StateChip); Restart is its own primary button beside it (judge pass 2 M3)", () => {
    const html = renderToStaticMarkup(createElement(SkyStateChip, { ss: offline, title: "sc-1", className: "skl-state-chip" }));
    expect(html).toContain('<span class="skl-state-chip mf-chip mf-chip-sm mf-tone-failed"');
    expect(html).toContain(">Offline</span>");
    expect(html).toContain('<button type="button" class="btn btn-primary btn-sm sky-restart"');
    expect(html).toContain('aria-label="Restart the agent"');
    expect(html).toContain(">Restart</button>");
    expect(html).not.toContain("Offline · Restart");
  });

  it("one on another device (not restartable here) is the chip alone", () => {
    const html = renderToStaticMarkup(createElement(SkyStateChip, { ss: { ...offline, restartable: false }, title: "sc-1", className: "c" }));
    // The tooltip leads with the chip's own words (a narrow frame can end the
    // chip in an ellipsis; T-120), then the hint.
    expect(html).toBe('<span class="c mf-chip mf-chip-sm mf-tone-failed" title="Offline\n' + (offline.hint || "").replace(/'/g, "&#x27;") + '">Offline</span>');
  });

  it("the Needs-you drawer's offline row says why and offers Restart", () => {
    const src = code("components/flights/SkyDrawer.tsx");
    expect(src).toContain('const revive = row.kind === "broken" && ss?.state === "offline"');
    expect(src).toContain("<ReviveButton title={row.title} start={revive === \"start\"} provider={inst?.provider} />");
  });
});

describe("a route whose session was closed says so", () => {
  it("in the words under its stop, not only a tooltip", () => {
    const html = withClient(createElement(YouStepActions, { flight: flight(), gone: true }));
    expect(html).toContain(GONE_LINE);
    expect(html).toContain(">Stop<");
    expect(withClient(createElement(YouStepActions, { flight: flight() }))).not.toContain(GONE_LINE);
  });
});

describe("a stopped stop's dialog says it once, and plainly", () => {
  it("the failure without the stop's name in front", () => {
    expect(hereStop(flight(), node({ reason: "CI checks failed: test_export_empty" })).why).toBe("It failed: test_export_empty");
    expect(hereStop(flight({ reason: "Checks went red" }), node({ reason: "Checks went red" })).why).toBe("It failed: Checks went red");
  });

  it("a pause says whose it is: yours, or the reason the server gave", () => {
    const paused = flight({ state: "paused", reason: "", step_states: { s1: rec("done"), s2: rec("running"), s3: rec("pending") } });
    expect(hereStop(paused, node({ state: "paused", reason: "" })).why).toBe("Paused by you — Carry on picks it up again.");
    const removed = flight({ state: "paused", reason: "stop removed", step_states: { s1: rec("done"), s2: rec("running"), s3: rec("pending") } });
    expect(hereStop(removed, node({ state: "paused", reason: "" })).why).toBe("Paused: stop removed — Carry on picks it up again.");
  });
});

describe("an ended route offers Run again", () => {
  it("in the vocabulary's word everywhere it is said", () => {
    expect(RS.flyAgainLabel(flight({ state: "done", cursor: 3 }))).toBe("Run it again");
    expect(API.againText("same", "Push", "sc-1")).toBe("Running again from Push");
    for (const f of ["lib/routeStart.ts", "components/flights/FlightStrip.tsx", "components/flights/useChainMenu.tsx", "components/flights/RouteStartMenu.tsx", "lib/flightsApi.ts"]) {
      const strings = code(f).match(/"[^"\n]*"/g) || [];
      expect(strings.filter((s) => /\bFly(ing)? (it )?again\b|\bflies again\b|"Fly “/.test(s)), f).toEqual([]);
    }
  });
});
