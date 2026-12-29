/** The Routes door says the same number on the desktop and the phone (judge
 * 10 daily 6: "Routes 6" on the desktop, "2 on routes" on the phone at the
 * same moment; SPEC §7.2: the door counts the sessions on a route). Both
 * rules run over the same session rows, as GET /api/instances sends them. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { onRouteNow } from "../components/grid/PaneRouteStrip";
import { code } from "./sourceText";
import HOME from "../../../backend/web/static/mobile-home.js?raw";
import MOBILE from "../../../backend/web/static/mobile.js?raw";
import FLOCK_JS from "../../../backend/web/static/mobile-flock.js?raw";

// The phone's script as the page loads it (phoneDesktopParity's way).
function phoneModule<T>(src: string): T {
  const module = { exports: {} as unknown };
  new Function("module", src)(module);
  return module.exports as T;
}
const FL = phoneModule<{ onRouteNow: (i: unknown) => boolean; laneWords: (i: unknown) => string }>(FLOCK_JS);

const row = (title: string, extra: Record<string, unknown> = {}) => ({ title, flight: null, lane: null, autopilot: null, ...extra });
// The morning of the judge's day: two routes in the air, four short routes
// (an Open a PR, two commits, a push) not at their end, and what is not on a
// route: a finished route, a cancelled one, a lane at its end, "Just the
// agent", a copy window on its owner's lane.
const ROWS = [
  row("search-index", { flight: { id: "f1", state: "paused" } }),
  row("flaky-ci", { flight: { id: "f2", state: "running" } }),
  row("api-docs", { lane: { target: "pr", owner: "api-docs" }, autopilot: { state: "watching" } }),
  row("theme-toggle", { lane: { target: "commit", owner: "theme-toggle" } }),
  row("usage-report", { lane: { target: "commit" }, autopilot: { state: "running" } }),
  row("billing", { lane: { target: "push", owner: "billing" } }),
  row("old-work", { flight: { id: "f3", state: "done" } }),
  row("dropped", { flight: { id: "f4", state: "cancelled" } }),
  row("shipped", { lane: { target: "pr", owner: "shipped" }, autopilot: { state: "done" } }),
  row("just-agent", { lane: { target: "leave", owner: "just-agent" } }),
  row("copy", { lane: { target: "pr", owner: "api-docs" } }),
];

describe("the Routes door counts the same on both", () => {
  it("the phone's rule says what the desktop's says, row by row", () => {
    const desk = ROWS.map((r) => onRouteNow(r as unknown as Instance));
    const phone = ROWS.map((r) => FL.onRouteNow(r));
    expect(phone).toEqual(desk);
    expect(desk.filter(Boolean).length).toBe(6);
  });

  it("a short route is on the phone's On a route list with its words", () => {
    expect(FL.laneWords(ROWS[2])).toBe("Open a PR when the agent is done");
    expect(FL.laneWords(ROWS[3])).toBe("Commit when the agent is done");
    expect(FL.laneWords(ROWS[9])).toBe("");
  });

  it("the phone's pill counts by it, and says what it counts", () => {
    expect(MOBILE).toContain("onRoute: FL.onRouteNow ? FL.onRouteNow(inst) : !!(FL.dots(fl) || []).length,");
    expect(HOME).toContain("var routes = rows.filter(function (r) { return r.onRoute != null ? r.onRoute : !!(r.dots && r.dots.length); });");
    expect(HOME).toContain('" on a route now: a route, or Commit, Push, Open a PR or Merge after the agent"');
  });

  it("the desktop's door and tab say what each number counts", () => {
    // The door's own tip is pinned with its numbers in viewToggle.test.ts.
    expect(code("components/LowerBar.tsx")).toContain('": a route, or Commit, Push, Open a PR or Merge after the agent. Running by itself also counts');
    expect(code("components/routes/RoutesPage.tsx")).toContain("Its number counts all of them; Routes counts the sessions on a route");
  });
});
