/** Session clicks on Routes go somewhere (first-time judge, finding 3): a
 * sidebar click while Routes › Saved or Running by itself is open shows that
 * session's run (Running by itself, its row open), or its terminal when it
 * is on no route — never nothing; the pane's Route tab is this session's
 * route with a way to its run; ⋯ › Edit opens only this session's saved
 * route. */

import { beforeEach, describe, expect, it, vi } from "vitest";

const selected: string[] = [];
vi.mock("../lib/sessionActions", async (orig) => ({
  ...((await orig()) as object),
  selectSession: (t: string) => void selected.push(t),
}));
const apiMock = vi.fn();
vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: (...a: unknown[]) => apiMock(...a) }));

const { onARoute, railPick, useRunningFocus } = await import("../lib/routesPick");
const { useRoutesTab } = await import("../components/routes/RoutesPage");
const { pickedRow } = await import("../components/routes/RunningByItself");
const { editRouteOf } = await import("../components/grid/PaneRouteStrip");
const { RUN_LINK } = await import("../components/flights/SessionFlight");
const { useUi } = await import("../state/store");
const { queryClient } = await import("../state/queries");
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import FLIGHT_SRC from "../components/flights/SessionFlight.tsx?raw";

const flight = (state: string) => ({ id: "f1", plan_name: "Fix the flaky test", cursor: 0, total: 2, state, step: { id: "s", kind: "cmd", title: "Run the tests", state: "failed", actor: "mf" } });

beforeEach(() => {
  selected.length = 0;
  queryClient.setQueryData(["instances"], [
    { title: "flaky-ci", flight: flight("halted") },
    { title: "pushy", lane: { target: "push" } },
    { title: "plain", flight: null },
  ]);
  useRoutesTab.setState({ tab: "saved", savedId: "" });
  useRunningFocus.setState({ title: "", n: 0 });
});

describe("what counts as on a route", () => {
  it("a route in the air or built, or a lane route of its own", () => {
    expect(onARoute({ title: "a", flight: flight("halted") } as never)).toBe(true);
    expect(onARoute({ title: "a", flight: flight("ready") } as never)).toBe(true);
    expect(onARoute({ title: "a", flight: flight("done") } as never)).toBe(false);
    expect(onARoute({ title: "a", lane: { target: "push" } } as never)).toBe(true);
    expect(onARoute({ title: "a", lane: { target: "push", owner: "lead" } } as never)).toBe(false);
    expect(onARoute({ title: "a" } as never)).toBe(false);
  });
});

describe("a sidebar click on Routes", () => {
  it("on Saved, a session on a route: Running by itself, its row asked for", () => {
    useUi.getState().setView("routes");
    railPick("flaky-ci");
    expect(useUi.getState().view).toBe("routes");
    expect(useRoutesTab.getState().tab).toBe("running");
    expect(useRunningFocus.getState()).toMatchObject({ title: "flaky-ci", n: 1 });
    expect(selected).toEqual(["flaky-ci"]);
  });
  it("on Running, the same; a second click asks again", () => {
    useUi.getState().setView("routes");
    useRoutesTab.setState({ tab: "running" });
    railPick("pushy");
    railPick("pushy");
    expect(useRunningFocus.getState()).toMatchObject({ title: "pushy", n: 2 });
  });
  it("a session on no route: its terminal", () => {
    useUi.getState().setView("routes");
    railPick("plain");
    expect(useUi.getState().view).toBe("grid");
    expect(useRunningFocus.getState().title).toBe("");
    expect(selected).toEqual(["plain"]);
  });
  it("elsewhere a click only selects", () => {
    useUi.getState().setView("grid");
    railPick("flaky-ci");
    expect(useUi.getState().view).toBe("grid");
    expect(useRunningFocus.getState().title).toBe("");
  });
  it("the row's click is railPick", () => {
    const at = ROW_SRC.indexOf("const reselect = () => {");
    expect(ROW_SRC.slice(at, at + 200)).toContain("railPick(title);");
  });
  it("Running by itself opens the session's route row (another computer's too)", () => {
    const rows = [
      { id: "w", group: "working", title: "flaky-ci" },
      { id: "r", group: "route", title: "mac-mini::flaky-ci" },
    ] as never;
    expect(pickedRow(rows, "flaky-ci")?.id).toBe("r");
    expect(pickedRow(rows, "nope")).toBeNull();
  });
});

describe("the pane's Route tab and ⋯ › Edit", () => {
  it("the Route tab's head offers this session's run", () => {
    expect(RUN_LINK).toBe("Its run on Routes");
    expect(FLIGHT_SRC).toContain("onClick={() => openRunOf(title)}");
  });
  it("⋯ › Edit with the route list not read yet reads it first, and never opens another route", async () => {
    queryClient.removeQueries({ queryKey: ["flight-plans"] });
    queryClient.setQueryData(["flights"], [{ id: "f1", plan_id: "adhoc-1" }]);
    apiMock.mockResolvedValueOnce({ plans: [{ id: "ticket-to-merge" }] });
    const fallback = vi.fn();
    useUi.getState().setView("grid");
    await editRouteOf("f1", fallback);
    expect(fallback).toHaveBeenCalledTimes(1);
    expect(useUi.getState().view).toBe("grid");
  });
  it("⋯ › Edit on a saved route opens that route on Saved", async () => {
    queryClient.removeQueries({ queryKey: ["flight-plans"] });
    queryClient.setQueryData(["flights"], [{ id: "f1", plan_id: "fix-flaky" }]);
    apiMock.mockResolvedValueOnce({ plans: [{ id: "fix-flaky" }] });
    const fallback = vi.fn();
    await editRouteOf("f1", fallback);
    expect(fallback).not.toHaveBeenCalled();
    expect(useRoutesTab.getState()).toMatchObject({ tab: "saved", savedId: "fix-flaky" });
    expect(useUi.getState().view).toBe("routes");
  });
});
