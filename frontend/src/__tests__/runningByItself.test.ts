/** Routes › Running by itself (components/routes/RunningByItself.tsx, T-184,
 * SPEC §7.2, OD-90, OD-100): every unattended thing in four groups — On a
 * route · Agents working with no route · Starts by itself · Helpers still
 * running — each row with the one button that stops it, a stopped row with
 * Start again, the count of what is still going, and Stop all's confirm
 * with the server's numbers. The markup is SSR (vitest runs in node). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const NOW = Date.now() / 1000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "working", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const flightRow = (title: string) =>
  ({ id: "f-" + title, plan_name: "Ship it", cursor: 1, total: 4, state: "running", step: { id: "s2", kind: "command", title: "Run the tests", state: "running", actor: "machine" } }) as unknown as Instance["flight"];

const INSTANCES = [inst("api-auth", { flight: flightRow("api-auth") }), inst("worker-1")];

vi.mock("../state/queries", async (orig) => ({
  ...(await orig<typeof import("../state/queries")>()),
  useInstances: () => ({ data: INSTANCES }),
  useFlights: () => ({ data: [] }),
  useFlightKinds: () => ({ data: [] }),
  useFlightPlans: () => ({ data: [] }),
  useTestPlans: () => ({ data: undefined }),
}));
vi.mock("../state/runs", async (orig) => ({ ...(await orig<typeof import("../state/runs")>()), useOutbox: () => ({ data: undefined }) }));
vi.mock("../components/todo/review/data", async (orig) => ({
  ...(await orig<typeof import("../components/todo/review/data")>()),
  useReviewQuery: () => ({ data: undefined }),
}));

const RB = await import("../components/routes/RunningByItself");
type Row = import("../components/routes/RunningByItself").UnattendedRow;

const base = { title: "", agent: "", device: "", device_name: "", state: "running" as const, what: "", next: "", sends_out: false, can_start: true };
const ROWS: Row[] = [
  { ...base, id: "route:api-auth", group: "route", name: "Ship it", title: "api-auth", agent: "claude", what: "Step 2 of 4 · Run the tests", next: "then push, by itself", sends_out: true, stop: "Stop", flight: "f-api-auth" },
  { ...base, id: "mac-mini::route:search-index", group: "route", name: "Ship it", title: "search-index", agent: "codex", device: "mac-mini", device_name: "mac-mini", what: "Step 1 of 4 · Agent works", next: "then run the tests", stop: "Stop" },
  { ...base, id: "agent:worker-1", group: "working", name: "worker-1", title: "worker-1", agent: "claude", what: "Working, no route: it stops by itself when the agent is done", task: "Rename the flags", stop: "Pause" },
  { ...base, id: "template:nightly deps", group: "starts", name: "Nightly deps", what: "Every day at 03:00 · starts a new session", cost: "about 3% of a 5-hour window per run", stop: "Stop" },
  { ...base, id: "intake", group: "starts", name: "New tickets", what: "Each new ticket in Incoming starts a session", stop: "Stop" },
  { ...base, id: "plan:p1", group: "starts", name: "Nightly audit", state: "stopped", what: "Every day at 02:00 · starts the route", stop: "Stop" },
  { ...base, id: "helper:old-review", group: "helpers", name: "old-review", title: "old-review", agent: "claude", what: "A reviewer for old-work", why: "Its route finished 41 min ago; this reviewer never reported", can_start: false, stop: "Close" },
];
const PARTS = { route: 2, working: 1, schedules: 1, sources: 1, helpers: 1, total: 6 };
const DATA = { rows: ROWS, count: 6, parts: PARTS, line: "2 routes stop where they are…", device: "laptop" };

const draw = (data: unknown) => renderToStaticMarkup(createElement(RB.RunningByItself, { data: data as never }));

describe("the rows", () => {
  it("groups the server's rows in the page's order and counts what still goes", () => {
    const g = RB.groupRows(ROWS);
    expect(Object.keys(g)).toEqual(["route", "working", "starts", "helpers"]);
    expect(g.starts.map((r) => r.id)).toEqual(["template:nightly deps", "intake", "plan:p1"]);
    // The stopped schedule stays on the page but is not counted.
    expect(RB.liveCount(ROWS)).toBe(6);
    expect(RB.stopAllTitle(6)).toBe("Stop all 6?");
  });

  it("says what each stop did", () => {
    expect(RB.stoppedToast({ group: "route", name: "Ship it", title: "api-auth" })).toBe("Took api-auth off Ship it. Its work and branch stay");
    expect(RB.stoppedToast({ group: "working", name: "worker-1", title: "worker-1" })).toBe("worker-1 pauses at the end of its turn");
    expect(RB.stoppedToast({ group: "starts", name: "Nightly deps", title: "" })).toBe("Nightly deps stops starting work. It is kept as it is");
    expect(RB.stoppedWord({ group: "starts", what: "Every day at 03:00 · starts a new session" })).toBe("Stopped · Every day at 03:00 · starts a new session");
    expect(RB.stoppedWord({ group: "starts", what: "" })).toBe("Stopped");
  });

  it("a route row finds its session's RunningList row, on the same computer", () => {
    const items = [
      { title: "api-auth", device: "" },
      { title: "api-auth", device: "mac-mini" },
    ] as never;
    expect(RB.itemFor(ROWS[0], items)).toMatchObject({ device: "" });
    expect(RB.itemFor({ ...ROWS[0], device: "mac-mini" }, items)).toMatchObject({ device: "mac-mini" });
    expect(RB.itemFor(ROWS[3], items)).toBeNull();
  });
});

describe("your other computers (judge 3, newcomer finding 2)", () => {
  const OFF = {
    key: "work-pc",
    name: "work-pc",
    why: "offline" as const,
    working: [],
    line: "work-pc is offline, so what runs by itself on it is not listed here and Stop all can't reach it. Last seen 2 h ago.",
  };
  const MUM = {
    key: "mac-mini",
    name: "mac-mini",
    why: "no_answer" as const,
    working: ["docs-search"],
    line: "mac-mini didn't answer, so what runs by itself on it is not listed here and Stop all can't reach it. Working there when last seen: docs-search.",
  };

  it("a computer whose rows can't be read is one honest line under the head", () => {
    const page = draw({ ...DATA, computers: [MUM, OFF] });
    expect(page).toContain('data-computer="mac-mini"');
    expect(page).toContain("Working there when last seen: docs-search.");
    expect(page).toContain('data-computer="work-pc"');
    // Every computer answered: no line.
    expect(draw(DATA)).not.toContain("data-computer");
  });

  it("Stop all's words say what it can't reach", () => {
    expect(RB.unheardText([MUM, OFF])).toBe(MUM.line + " " + OFF.line);
    expect(RB.unheardText(undefined)).toBe("");
  });
});

describe("Stop all asks in short lines (judge 4, newcomer finding 5)", () => {
  it("the counts, one line for what it can't reach, and that nothing is lost", () => {
    const lines = ["4 routes stop where they are.", "1 helper closes."];
    const not_reached = "Stop all can't reach mac-mini or work-pc, so anything running by itself there keeps running.";
    expect(RB.stopAllLines({ line: "old", lines, not_reached })).toEqual([...lines, not_reached, "Every row stays here with Start again."]);
  });
  it("its cancel says Cancel, not Keep it (judge 6 newcomer, words read twice)", () => {
    expect(code("components/routes/RunningByItself.tsx")).toMatch(/verb=\{"Stop all " \+ parts\.total\}[\s\S]{0,200}keepLabel="Cancel"/);
  });
  it("an older server's one sentence still says everything", () => {
    expect(RB.stopAllLines({ line: "Stops 2." })).toEqual(["Stops 2.", "Every row stays here with Start again."]);
  });
});

describe("the page", () => {
  const page = draw(DATA);

  it("the head: the count, the line, Stop all N…", () => {
    expect(page).toMatch(/Running by itself <span class="rp-count">6<\/span>/);
    expect(page).toContain(RB.HEAD_LINE.replace(/;/g, ";"));
    expect(page).toContain("Stop all 6…");
  });

  it("four groups in order, each named", () => {
    const at = (s: string) => page.indexOf(s);
    for (const g of RB.RUN_GROUPS) expect(at(RB.RUN_GROUP_LABEL[g])).toBeGreaterThan(-1);
    expect(at("On a route")).toBeLessThan(at("Agents working with no route"));
    expect(at("Agents working with no route")).toBeLessThan(at("Starts by itself"));
    expect(at("Starts by itself")).toBeLessThan(at("Helpers still running"));
  });

  it("a live route row is RunningList's, with Stop and the amber next line", () => {
    const row = page.slice(page.indexOf('data-session="api-auth"'));
    expect(row).toContain("rl-row");
    expect(row).toMatch(/>Stop<\/button>/);
    expect(row).toContain('class="rbi-next rbi-out">then push, by itself');
  });

  it("a row on another computer names it", () => {
    const row = page.slice(page.indexOf('data-row="mac-mini::route:search-index"'));
    expect(row).toContain("· on mac-mini");
    expect(row).toContain('class="rbi-next">then run the tests');
  });

  it("each group's button; a stopped row has Start again; a helper says why", () => {
    const rowOf = (id: string) => {
      const at = page.indexOf('data-row="' + id + '"');
      return page.slice(at, page.indexOf("</li>", at));
    };
    expect(rowOf("agent:worker-1")).toContain(">Pause<");
    expect(rowOf("agent:worker-1")).toContain("Rename the flags");
    expect(rowOf("template:nightly deps")).toContain(">Stop<");
    expect(rowOf("plan:p1")).toContain("Start again");
    expect(rowOf("plan:p1")).toContain('data-state="stopped"');
    expect(rowOf("helper:old-review")).toContain(">Close<");
    expect(rowOf("helper:old-review")).toContain("never reported");
  });

  it("a schedule says what a run costs, only when the server measured one", () => {
    const rowOf = (id: string) => {
      const at = page.indexOf('data-row="' + id + '"');
      return page.slice(at, page.indexOf("</li>", at));
    };
    expect(rowOf("template:nightly deps")).toContain('class="rbi-cost">about 3% of a 5-hour window per run<');
    // Nothing measured (cost "" or absent): no cost element at all.
    expect(rowOf("plan:p1")).not.toContain("rbi-cost");
    expect(rowOf("intake")).not.toContain("rbi-cost");
    expect(page.match(/rbi-cost/g)?.length).toBe(1);
  });

  it("nothing running: an empty page with no Stop all", () => {
    const empty = draw({ ...DATA, rows: [], count: 0, parts: { ...PARTS, total: 0 } });
    expect(empty).toContain("Nothing is running by itself");
    expect(empty).not.toContain("Stop all");
  });

  it("a list that couldn't be read says so", () => {
    expect(draw(null)).toContain("The list couldn&#x27;t be read");
  });
});
