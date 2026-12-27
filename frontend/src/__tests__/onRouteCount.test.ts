/** The Routes tab's number and Running by itself's "On a route" are one rule
 * (judge 4: 4 on the tab, 6 on the page). */
import { describe, expect, it } from "vitest";
import { onRouteNow } from "../components/grid/PaneRouteStrip";

const inst = (o: object) => ({ title: "a", ...o }) as never;

describe("on a route now", () => {
  it("a live route, whether it works or waits", () => {
    expect(onRouteNow(inst({ flight: { id: "f", state: "running" } }))).toBe(true);
    expect(onRouteNow(inst({ flight: { id: "f", state: "halted" } }))).toBe(true);
  });
  it("a short route that has not reached its end", () => {
    expect(onRouteNow(inst({ lane: { target: "pr" } }))).toBe(true);
    expect(onRouteNow(inst({ lane: { target: "push" }, autopilot: { state: "halted" } }))).toBe(true);
    expect(onRouteNow(inst({ lane: { target: "pr" }, autopilot: { state: "done" } }))).toBe(false);
  });
  it("just the agent, or another session's lane: not on a route", () => {
    expect(onRouteNow(inst({}))).toBe(false);
    expect(onRouteNow(inst({ lane: { target: "leave" } }))).toBe(false);
    expect(onRouteNow(inst({ lane: { target: "pr", owner: "b" } }))).toBe(false);
  });
});
