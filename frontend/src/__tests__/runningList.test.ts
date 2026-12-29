/** Routes › Running by itself (components/routes/RunningList.tsx, T-045,
 * SPEC §7.2, §7.4, OD-51): every session on a route in three groups —
 * Needs you · Working · Finished today; a row is agent logo · session · the
 * route's chip and strip line, with the compact card's buttons when it needs
 * you; an open row draws the full line with the full card ABOVE it, a failed
 * stop's four actions included. A lane route (T-042) is listed like any
 * other. The markup is SSR (vitest runs in node). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { Flight } from "../lib/flights";
import { css } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const NOW_MS = new Date(2026, 11, 24, 15, 0, 0).getTime();
const NOW = NOW_MS / 1000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 360, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const row = (title: string, state: string, step: { id: string; kind: string; title: string; state: string }, plan = "Ship it", cursor = 0, total = 2) =>
  ({ id: "f-" + title, plan_name: plan, cursor, total, state, step: { ...step, actor: "machine" } }) as unknown as Instance["flight"];

const FAILED = inst("flaky-ci", { flight: row("flaky-ci", "halted", { id: "s1", kind: "command", title: "Run the tests", state: "failed" }, "Fix the flaky test") });
const WORKING = inst("api-auth", { flight: row("api-auth", "running", { id: "s2", kind: "wait", title: "Let CI settle", state: "running" }, "Test and settle", 1) });
const LANE = inst("orchestrator", { lane: { target: "push", ask_first: false } });
const LANE_DONE = inst("shipped", { lane: { target: "commit", ask_first: false }, autopilot: { depth: "commit", state: "done", step: "", reason: "", source: "", item: "" } });
const NO_ROUTE = inst("idle-one", { flight: null });

const flight = (session: string, state: Flight["state"], finished: number, plan = "Lint the release notes"): Flight =>
  ({
    id: "f-" + session + "-" + state,
    plan_id: "p",
    plan_name: plan,
    steps: [
      { id: "a", kind: "command", title: "Lint", config: {} },
      { id: "b", kind: "notify", title: "Tell me", config: {} },
    ],
    subject: { kind: "manual" },
    session,
    repo_root: "",
    branch: "",
    state,
    cursor: 2,
    step_states: { a: { state: "done" }, b: { state: "done" } },
    reason: "",
    history: [],
    started: finished - 60,
    updated: finished,
    finished,
    by: "user",
  }) as unknown as Flight;

const FLIGHTS = [
  flight("release-notes", "done", NOW - 600),
  flight("release-notes", "done", NOW - 3600, "Older run"),
  flight("yesterday", "done", NOW - 86400),
  flight("cancelled-today", "cancelled", NOW - 60),
];
const INSTANCES = [FAILED, WORKING, LANE, LANE_DONE, NO_ROUTE, inst("release-notes")];

vi.mock("../state/queries", async (orig) => ({
  ...(await orig<typeof import("../state/queries")>()),
  useInstances: () => ({ data: INSTANCES }),
  useFlights: () => ({ data: FLIGHTS }),
  useFlightKinds: () => ({ data: [] }),
  useFlightPlans: () => ({ data: [] }),
  useTestPlans: () => ({ data: undefined }),
}));
vi.mock("../state/runs", async (orig) => ({ ...(await orig<typeof import("../state/runs")>()), useOutbox: () => ({ data: undefined }) }));
vi.mock("../components/todo/review/data", async (orig) => ({
  ...(await orig<typeof import("../components/todo/review/data")>()),
  useReviewQuery: () => ({ data: undefined }),
}));

const RL = await import("../components/routes/RunningList");
const { decisionCards } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { code } = await import("./sourceText");

const cards = decisionCards({ instances: INSTANCES, flights: FLIGHTS });
const groups = RL.runningGroups({ instances: INSTANCES, flights: FLIGHTS, cards, now: NOW_MS });
const titles = (g: keyof typeof groups) => groups[g].map((x) => x.title);

describe("the groups", () => {
  it("Needs you · Working · Finished today, each session once, only those on a route", () => {
    expect(titles("needs")).toEqual(["flaky-ci"]);
    expect(titles("working")).toEqual(["api-auth", "orchestrator"]);
    // A lane that reached its rung, and the newest route finished today; not
    // yesterday's, not one that was ended.
    expect(titles("finished")).toEqual(["shipped", "release-notes"]);
    expect(groups.finished[1].route).toBe("Lint the release notes");
    const all = [...titles("needs"), ...titles("working"), ...titles("finished")];
    expect(all).not.toContain("idle-one");
    expect(new Set(all).size).toBe(all.length);
  });

  it("the failed row carries the stack's own card; a lane route reads as its route", () => {
    expect(groups.needs[0].card?.kind).toBe("halted");
    const lane = groups.working.find((x) => x.title === "orchestrator")!;
    expect(lane.lane).toBe("push");
    expect(lane.route).toBe("Push");
    expect(lane.row).toBeNull();
  });

  it("a route that waits on you is in Needs you even before its card is built", () => {
    const paused = inst("search-index", { flight: row("search-index", "paused", { id: "s2", kind: "ship", title: "Push", state: "pending" }, "Reindex and push", 1) });
    const g = RL.runningGroups({ instances: [paused], flights: [], cards: [], now: NOW_MS });
    expect(g.needs.map((x) => x.title)).toEqual(["search-index"]);
  });

  it("finished work to check is not the route's decision: that row stays in Working", () => {
    const check = { key: "check:1", kind: "ready_to_check", title: "api-auth" } as unknown as (typeof cards)[number];
    const g = RL.runningGroups({ instances: [WORKING], flights: [], cards: [check], now: NOW_MS });
    expect(g.working.map((x) => x.title)).toEqual(["api-auth"]);
    expect(g.needs).toEqual([]);
  });

  it("a lane route without a flight says what it does, never the server's raw note", () => {
    const run = { depth: "pr", state: "running", step: "", reason: "", source: "", item: "", note: "agent is clarify" };
    expect(RL.laneWords({ autopilot: run }, "pr")).toBe("Opens a PR when the agent is done");
    expect(RL.laneWords(undefined, "push")).toBe("Pushes when the agent is done");
    expect(RL.laneWords({ autopilot: { ...run, state: "halted", reason: "pre-commit failed" } }, "commit")).toBe("Stopped: pre-commit failed");
  });

  it("the count is the sessions on a route now (Needs you + Working); the tab carries Running by itself's own count", () => {
    expect(RL.runningCount(groups)).toBe(3);
    // T-184: the tab's number is the rows on Running by itself still going.
    expect(code("components/routes/RoutesPage.tsx")).toContain("const running = unattended ? liveCount(unattended.rows) : null;");
  });

  it("today starts at local midnight", () => {
    expect(RL.startOfToday(NOW_MS)).toBe(new Date(2026, 11, 24).getTime() / 1000);
    expect(RL.finishedWords(new Date(2026, 11, 24, 9, 5).getTime() / 1000)).toBe("finished at 09:05");
  });
});

describe("pressing the card from the list", () => {
  const card = groups.needs[0].card!;
  const face = cardFace(card, "friendly");
  it("Please fix it: the agent fixes the stop, then it runs again", () => {
    expect(face.yes?.label).toBe("Please fix it");
    expect(RL.pressPlan(card, face.yes!)).toEqual({ kind: "op", op: { op: "flight", verb: "fix" }, text: "", revive: false });
  });
  it("Run it again and Skip this stop: the stop's own ops", () => {
    const [again, skip] = face.quiet;
    expect([again.label, skip.label]).toEqual(["Run it again", "Skip this stop"]);
    expect(RL.pressPlan(card, again)).toMatchObject({ kind: "op", op: { op: "flight", verb: "retry" } });
    expect(RL.pressPlan(card, skip)).toMatchObject({ kind: "op", op: { op: "flight", verb: "skip" } });
  });
  it("Stop here… with words ends the route and says why", () => {
    expect(face.no?.label).toBe("Stop here…");
    const plan = RL.pressPlan(card, face.no!, "the test is wrong");
    expect(plan).toMatchObject({ kind: "op", op: { op: "flight", verb: "cancel" } });
    expect((plan as { text: string }).text).toContain("the test is wrong");
  });
});

describe("the list", () => {
  const page = renderToStaticMarkup(createElement(RL.RunningList));

  it("draws the groups in order with their counts", () => {
    const at = (s: string) => page.indexOf(s);
    expect(at("Needs you")).toBeGreaterThan(-1);
    expect(at("Needs you")).toBeLessThan(at(">Working <"));
    expect(at(">Working <")).toBeLessThan(at("Finished today"));
    expect(page).toMatch(/Running by itself <span class="rp-count">3<\/span>/);
  });

  it("a row is ONE line of words: logo · session · route chip · where it is; Needs you adds the compact card", () => {
    const failed = page.slice(page.indexOf('data-session="flaky-ci"'), page.indexOf('data-session="api-auth"'));
    expect(failed).toContain("Fix the flaky test");
    expect(failed).toContain('data-size="compact"');
    expect(failed).toContain("Please fix it");
    // Where it is sits in the row's line, above the card; no strip drawn.
    expect(failed.indexOf('class="rl-where"')).toBeLessThan(failed.indexOf('data-size="compact"'));
    expect(failed).not.toContain("pl-strip");
    const working = page.slice(page.indexOf('data-session="api-auth"'), page.indexOf('data-session="orchestrator"'));
    expect(working).toContain("Test and settle");
    expect(working).toContain('<span class="rl-where">Step 2 of 2');
    // No drawing of the stops on a shut row.
    expect(working).not.toContain("pl-strip");
    expect(working).not.toContain("pl-seg");
    expect(working).not.toContain("dc-card");
    expect(page).not.toContain('data-session="idle-one"');
  });

  it("the lane route's row reads as its route", () => {
    const lane = page.slice(page.indexOf('data-session="orchestrator"'));
    expect(lane).toContain(">Push<");
  });

  it("opening the failed row: the full card's four actions above its full line", () => {
    const open = renderToStaticMarkup(createElement(RL.RunningList, { initialOpen: "flaky-ci" }));
    const failed = open.slice(open.indexOf('data-session="flaky-ci"'), open.indexOf('data-session="api-auth"'));
    expect(failed).toContain('aria-expanded="true"');
    expect(failed).toContain('class="pl pl-full');
    expect(failed).toContain('data-size="full"');
    for (const w of ["Please fix it", "Run it again", "Skip this stop", "Stop here…"]) expect(failed).toContain(w);
    // Nothing that needs you below the steps.
    const stops = failed.indexOf("pl-scroll");
    expect(stops).toBeGreaterThan(-1);
    for (const w of ["Please fix it", "Run it again", "Skip this stop", "Stop here…"]) expect(failed.indexOf(w)).toBeLessThan(stops);
  });
});

describe("the source", () => {
  it("no lazy chunk of its own", () => {
    const src = code("components/routes/RunningList.tsx");
    expect(src).not.toMatch(/\blazy\(|import\(/);
  });
});

describe("narrow, a row's words get their own line (judge 6 daily 8)", () => {
  it("the list follows its own width: under 560 px the words go under the name", () => {
    const sheet = css("components/routes/runningList.css");
    expect(sheet).toContain("container: rl-rows / inline-size;");
    const narrow = sheet.slice(sheet.indexOf("@container rl-rows (max-width: 560px)"));
    expect(narrow).not.toBe("");
    expect(narrow).toMatch(/\.rl-head > \.rl-what \{\s*grid-column: 2 \/ -1;\s*grid-row: 2;/);
    // A row is a line, not a box: the card under it is the one box.
    const row = sheet.slice(sheet.indexOf(".rl-row {"), sheet.indexOf("}", sheet.indexOf(".rl-row {")));
    expect(row).toContain("border-bottom: 1px solid var(--hair)");
    expect(row).not.toMatch(/border-radius|background/);
    // The card's headline and detail wrap in a row, never cut.
    expect(sheet).toMatch(/\.rl-card :is\(\.dcc-hl, \.dcc-look, \.dcc-eff\) \{[^}]*white-space: normal;/);
    // The words wrap; nothing is cut.
    expect(sheet.slice(sheet.indexOf(".rl-name {"), sheet.indexOf("}", sheet.indexOf(".rl-name {")))).not.toContain("ellipsis");
  });
});
