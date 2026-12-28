/** UX unity pass 2 on the Sky (judge M7, M8, M9, m6): the agent tile names
 * its step, routes group by device, the off-screen chips and the minimap
 * live in a band under the canvas, the Needs-you tab reads across. */
import { describe, expect, it } from "vitest";
import { code, css, cssRule } from "./sourceText";
import type { DiagramNode } from "../lib/flightDiagram";
import type { Instance } from "../api/types";
import { agentStep } from "../components/flights/SkyChain";
import { deviceTagOf, groupByDevice } from "../components/flights/skyDevices";
import { edgeWords } from "../components/flights/Minimap";

type N = Pick<DiagramNode, "kind" | "row" | "state" | "title" | "icon" | "ret">;
const stop = (title: string, state: string, icon = "agent", over: Partial<N> = {}): N => ({ kind: "stop", row: "main", state, title, icon, ...over }) as N;
const row = (over: Partial<Instance> = {}) => ({ activity: "idle", status: "running", sleeping: null, ...over }) as Instance;

describe("M8: the agent tile names the step it is on", () => {
  it("the current agent stop's title; a stop that is not the agent's never repeats on the agent", () => {
    expect(agentStep(row({ activity: "working" }), [stop("Plan it", "done"), stop("Write the fix", "current"), stop("Push", "pending", "ship")])).toBe("Write the fix");
    // The flight sits on a human/ship stop: the tile never says that stop's
    // name. The route is past the agent: its part is Done, not "Idle" (judge
    // finding 5: "Idle" on a stop the route had finished with).
    expect(agentStep(row({ activity: "idle" }), [stop("Write it", "done"), stop("Push", "current", "ship")])).toBe("Done");
  });
  it("an agent that isn't signed in says so, never Idle (judge 8)", () => {
    expect(agentStep(row({ activity: "idle" }), [], "Waits for sign-in")).toBe("Waits for sign-in");
    expect(agentStep(row({ activity: "idle" }), [], "Idle")).toBe("Idle");
  });

  it("judge finding 5: a passed agent stop says Done and wears the done check; a route not begun, Idle", () => {
    // routes-running's release-notes: Lint ✓, Tell me ✓, the agent idle.
    expect(agentStep(row({ activity: "idle" }), [stop("Lint", "done", "shell"), stop("Tell me", "done", "notify")])).toBe("Done");
    // At its first stop that is not the agent's (search-index's halt point, flaky-ci's failed tests).
    expect(agentStep(row({ activity: "idle" }), [stop("Run the tests", "failed", "shell")])).toBe("Done");
    expect(agentStep(row({ activity: "idle" }), [stop("Push", "paused", "ship")])).toBe("Done");
    // Not begun: every stop still to come.
    expect(agentStep(row({ activity: "idle" }), [stop("Lint", "pending", "shell")])).toBe("Idle");
    // The agent's own live state wins: working, asking, asleep.
    expect(agentStep(row({ activity: "working" }), [stop("Lint", "done", "shell"), stop("Push", "current", "ship")])).toBe("Working");
    expect(agentStep(row({ activity: "clarify" }), [stop("Lint", "done", "shell")], "Asks you")).toBe("Asks you");
    const src = code("components/flights/SkyChain.tsx");
    expect(src).toContain('const headDone = isHead && head.kind === "session" && head.title === AGENT_DONE;');
    expect(src).toContain('{((!isHead && !dot && dn.state === "done") || headDone) && (');
  });

  it("a fix loop says so", () => {
    expect(agentStep(row({ activity: "working" }), [stop("Run the tests", "current", "shell", { ret: { shown: "fixing" } as N["ret"] })])).toBe("Fixing Run the tests");
  });

  it("no flight: what the agent is doing, in words — never the CLI's name", () => {
    // Judge pass 2 M3: the table's words (lib/stateWords), one vocabulary.
    expect(agentStep(row({ activity: "working" }))).toBe("Working");
    expect(agentStep(row({ activity: "clarify" }), null, "Asks you")).toBe("Asks you");
    expect(agentStep(row({ activity: "clarify" }), null, "Asks you")).toBe("Asks you");
    expect(agentStep(row({ activity: "limit" }))).toBe("Waits · account limit");
    expect(agentStep(row({ activity: "offline" }))).toBe("Agent closed");
    expect(agentStep(row({ sleeping: { since: 1, reason: "idle" } as Instance["sleeping"] }))).toBe("Asleep");
    expect(agentStep(row({ activity: "idle" }))).toBe("Idle");
    for (const a of ["working", "idle", "clarify", "limit", "offline"]) expect(agentStep(row({ activity: a }))).not.toMatch(/Claude|Codex|Agent(?! closed$)/); // the table's own "Agent closed" is no CLI name
  });

  it("SkyLine and the pane's Flight tab both use it, the agent's name on hover", () => {
    expect(code("components/flights/SkyLine.tsx")).toContain("agentName={agent}");
    expect(code("components/flights/FlightChain.tsx")).toContain("const step = agentStep(row, moves.diagram.nodes,");
  });
});

describe("M7: routes from another device", () => {
  const rows = [
    { title: "a", device: "" },
    { title: "mac::x", device: "mac" },
    { title: "b", device: "" },
    { title: "pi::y", device: "pi" },
    { title: "mac::z", device: "mac" },
  ] as Instance[];

  it("this device's routes first, then each device's together, in first-seen order", () => {
    expect(groupByDevice(["mac::x", "a", "pi::y", "b", "mac::z", "gone"], rows)).toEqual(["a", "b", "gone", "mac::x", "mac::z", "pi::y"]);
    expect(groupByDevice([], rows)).toEqual([]);
  });

  it("the tag: the device's name, else its key; none on this device", () => {
    expect(deviceTagOf({ device: "mac", device_label: "Mac mini" } as Instance)).toEqual({ key: "mac", label: "Mac mini" });
    expect(deviceTagOf({ device: "mac" } as Instance)).toEqual({ key: "mac", label: "mac" });
    expect(deviceTagOf({ device: "" } as Instance)).toBeNull();
    expect(deviceTagOf(null)).toBeNull();
  });

  it("the sky lays routes out in that order", () => {
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toContain("const placeOrder = useMemo(() => groupByDevice(titles, rows), [titles, rows]);");
  });
});

describe("M9: nothing floats over the cards", () => {
  it("the off-screen chips and the minimap glyph live in a band under the canvas", () => {
    const sky = code("components/flights/SkyView.tsx");
    const band = sky.indexOf('<div className="sky-band">');
    expect(band).toBeGreaterThan(sky.indexOf('className="sky-viewport'));
    expect(sky.indexOf("<OffscreenHints", band)).toBeGreaterThan(band);
    expect(sky.indexOf('className="sky-minimap-host"', band)).toBeGreaterThan(band);
    const rule = cssRule(css("components/flights/Sky.css"), ".sky-band");
    expect(rule).toMatch(/height:\s*32px/);
    expect(rule).not.toContain("position: absolute");
    // No z-index: the shelf's Stops tabs paint over its left end.
    expect(rule).not.toContain("z-index");
  });

  it("each pill says the way it lies in its tooltip (judge pass 2 m7: no → ↓ arrows)", () => {
    expect(["right", "left", "top", "bottom"].map((e) => edgeWords(e as never))).toEqual(["to the right", "to the left", "above", "below"]);
  });
});

describe("m6: small text reads", () => {
  it("the Needs-you tab reads across, not up the side", () => {
    const tab = cssRule(css("components/flights/Sky.css"), ".sky-drawer-tab");
    expect(tab).toContain("writing-mode: horizontal-tb;");
  });

  it("the Intake card's empty line is at least 12 px on screen", () => {
    expect(cssRule(css("components/flights/IntakeLane.css"), ".sky-lane-head + .sky-lane-empty")).toContain("font-size: clamp(12px, calc(11px / var(--sky-z, 1)), 18px);");
  });

  it("the purpose line is at least 12 px on screen at any zoom", () => {
    expect(cssRule(css("components/flights/SkyLine.css"), ".skl-purpose")).toMatch(/font-size: clamp\(12px, calc\(11\.5px \/ var\(--sky-z, ?1\)\), 21px\)/);
  });
});

describe("judge finding 4: a lane head is never cut", () => {
  it("at a glance the bar's hidden chip, the room the drawn chip sits over, scales as the drawn chip does", () => {
    const sheet = css("components/flights/SkyChain.css");
    const at = sheet.indexOf(".skl-chainline.skl-frame[data-glance] > .skl-bar.skl-frame-bar > .skl-bar-mid > .skl-state-chip.mf-chip,");
    expect(at).toBeGreaterThan(-1);
    // The same rule as the drawn chip's (type, height, padding × --sky-g).
    const rule = sheet.slice(at, sheet.indexOf("}", at));
    expect(rule).toContain(".skl-glance-line .skl-state-chip.mf-chip {");
    expect(rule).toContain("font-size: calc(var(--fs-xs) * var(--sky-g));");
    expect(rule).toContain("padding: 0 calc(7px * var(--sky-g));");
  });
});
