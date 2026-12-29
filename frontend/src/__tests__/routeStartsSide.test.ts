/**
 * Routes › Saved, T-044 (SPEC §7.2, §7.6): the editor's Starts row (where the
 * "When … starts" dialog retired) and its right column — What it does ·
 * Used by · Usually. The markup is SSR (vitest runs in node).
 */
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";
import type { FlightPlan, FlightStep } from "../lib/flights";
import type { JobUsageSummary } from "../lib/jobUsage";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const RS = await import("../components/routes/RouteStarts");
const SIDE = await import("../components/routes/RouteSide");
const F = await import("../lib/flights");
const { planAsTemplate, scheduleEntries } = await import("../components/dialogs/TemplatesDialog");
const { templateScheduleLine } = await import("../lib/templates");
const { routeStarts } = await import("../components/routes/RouteList");

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const step = (id: string, kind: string, title: string, config: Record<string, unknown> = {}): FlightStep => ({ id, kind, title, config, on_fail: "halt" });
const plan = (extra: Partial<FlightPlan> = {}): FlightPlan => ({
  id: "p_ship",
  name: "Ship it",
  description: "",
  builtin: false,
  trigger: { kind: "manual", schedule: null, paused: false },
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps: [
    step("s1", "agent", "Agent works"),
    step("s2", "test", "Run the tests"),
    step("s3", "review", "Second opinion"),
    step("s4", "ship", "Open a PR", { lane: "pr" }),
    step("s5", "checks", "Wait for green CI"),
  ],
  needs_you: "asks you once, at green CI",
  updated: 1,
  ...extra,
});

const usage = (extra: Partial<JobUsageSummary> = {}): JobUsageSummary => ({
  id: "route:p_ship",
  kind: "route",
  key: "p_ship",
  name: "Ship it",
  scheduled: false,
  schedule_text: "",
  runs: 8,
  avg_duration_s: 1500,
  median_duration_s: 1440,
  avg_tokens: null,
  avg_cost: null,
  avg_session_pct: 6.2,
  avg_weekly_pct: 0.6,
  runs_per_week: null,
  week_share_pct: null,
  last: null,
  recent: [],
  ...extra,
});

// ---- Starts ------------------------------------------------------------------

describe("Starts: what starts the route, in the editor", () => {
  it("picking a group keeps what the route holds: an event kind stays; a fresh schedule has no time and is off", () => {
    const issue = plan({ trigger: { kind: "issue", schedule: null, paused: false } });
    expect(RS.triggerFor(issue, "event").kind).toBe("issue");
    expect(RS.triggerFor(plan(), "event").kind).toBe("ticket");
    // Judge 8 findings 2 and 3: never a default time, never switched on by the click.
    expect(RS.triggerFor(plan(), "schedule")).toEqual({ kind: "schedule", schedule: null, paused: true });
    const sched = plan({ trigger: { kind: "schedule", schedule: { at: "03:00", days: "weekdays" }, paused: false } });
    expect(RS.triggerFor(sched, "schedule").schedule).toEqual({ at: "03:00", days: "weekdays" });
    expect(RS.triggerFor(sched, "manual")).toEqual({ kind: "manual", schedule: null, paused: false });
  });

  it("the event kinds are the six, in their words", () => {
    expect(RS.eventItems().map((i) => i.label)).toEqual(["A ticket", "A pull request", "An issue", "Main moves", "Main is red", "A hook fires"]);
  });

  it("the agents: Default first, the installed ones, the chosen one even when missing; the rest folded", () => {
    const { items, rest } = RS.agentItems(["claude", "codex", "aider"], { claude: true, codex: false, aider: false }, "claude", "aider");
    expect(items.map((i) => i.id)).toEqual(["", "claude", "aider"]);
    expect(items[0].label).toBe("Default · claude");
    expect(rest.map((i) => i.id)).toEqual(["codex"]);
    // Nothing known about what is installed: every agent, nothing folded.
    expect(RS.agentItems(["claude", "codex"], null, "", "").items.map((i) => i.id)).toEqual(["", "claude", "codex"]);
    expect(RS.agentItems(["claude", "codex"], null, "", "").rest).toEqual([]);
  });

  it("a closed More options names what is set in it", () => {
    const w = { days: "daily" as const, precheck: "./has-work.sh", spread: false };
    const sched = plan({ trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: false }, session: { repo_path: "/r", program: "", model: "opus", in_place: false } });
    expect(RS.moreOptionsOn(sched, w)).toBe("model opus, check first");
    const hook = plan({ trigger: { kind: "hook", schedule: null, paused: false, quiet_minutes: 15 } });
    expect(RS.moreOptionsOn(hook, { ...w, precheck: "" })).toBe("15 min quiet");
    const byHand = plan({ session: { repo_path: "/r", program: "codex", model: "", in_place: false } });
    expect(RS.moreOptionsOn(byHand, { ...w, precheck: "" })).toBe("repository set, codex");
  });

  it("By hand: one row and its line; nothing to switch off", () => {
    const html = render(createElement(RS.RouteStarts, { plan: plan(), onChange() {}, initialOpen: true }));
    expect(html).toContain('<section class="rs-starts" aria-label="What starts it">');
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*>By hand</);
    expect(html).toContain(RS.BY_HAND_HINT);
    expect(html).not.toContain('role="switch"');
  });

  it("a built-in route's Starts is words, not controls", () => {
    const html = render(createElement(RS.RouteStarts, { plan: plan({ id: "builtin:lane-pr", lane: "pr" }), fixed: true, onChange() {} }));
    expect(html).toContain('<span class="rs-says">Starts by hand</span>');
    expect(html).not.toContain('role="radio"');
    expect(html).not.toContain("Change");
  });

  it("one sentence that opens to edit: Starts by hand · Change; the fields only once opened", () => {
    const shut = render(createElement(RS.RouteStarts, { plan: plan(), onChange() {} }));
    expect(shut).toContain('<span class="rs-says">Starts by hand</span>');
    expect(shut).toMatch(/aria-expanded="false"[^>]*aria-label="Change what starts it"/);
    expect(shut).toContain(">Change<");
    expect(shut).not.toContain('role="radio"');
    expect(RS.startsSentence(plan({ trigger: { kind: "ticket", schedule: null, paused: false } } as never))).toBe("Starts with each new ticket");
    expect(RS.startsSentence({ trigger: { kind: "schedule", schedule: { at: "09:00", days: "weekdays" }, paused: false } } as never)).toBe("Starts on weekdays at 09:00");
    expect(RS.startsSentence({ trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: true } } as never)).toBe("Starts every day at 03:00 (paused)");
    expect(RS.startsSentence({ trigger: { kind: "main_push", schedule: null, paused: false } } as never)).toBe("Starts when main moves");
    expect(RS.startsSentence({ trigger: { kind: "schedule", schedule: null, paused: true } } as never)).toBe("Not scheduled yet");
  });

  it("acceptance: Nightly chores set to Every day at 03:00 is in the scheduled list with 'next tomorrow'", () => {
    // What the row saves: On a schedule, then the time typed as 03:00.
    const nightly = plan({ id: "p_nightly", name: "Nightly chores" });
    const trigger = RS.triggerFor(nightly, "schedule");
    const schedule = F.scheduleOfWhen({ ...F.whenFormOf(trigger.schedule), days: "daily", at: "03:00" });
    // Then the person switches it on.
    const saved = { ...nightly, trigger: { ...trigger, schedule, paused: false } };
    expect(saved.trigger).toEqual({ kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: false });
    expect(routeStarts(saved)).toBe("Every day at 03:00");
    // The server's next run (tomorrow 03:00) as the scheduled list says it.
    const now = new Date(2026, 11, 24, 20, 0);
    const next = new Date(2026, 11, 25, 3, 0).getTime() / 1000;
    const listed = { ...saved, runs: { next_at: next } };
    const entries = scheduleEntries([], { runs: {} }, [listed]);
    expect(entries.map((e) => (e.kind === "plan" ? e.f.name : ""))).toEqual(["Nightly chores"]);
    const { t, status } = planAsTemplate(listed);
    const line = templateScheduleLine(t, status, now);
    expect(line).toContain("Every day at 03:00");
    expect(line).toContain("next tomorrow 03:00");
  });

  it("the editor draws it under the title and saves through the editor; the dialog's door focuses it", () => {
    const editor = code("components/routes/RouteEditor.tsx");
    expect(editor).toContain("<RouteStarts key={plan.id} plan={draft} fixed={fixed} onChange={(p, delay) => commit({ ...latest.current, ...p }, delay)} />");
    expect(editor).toContain("<RouteFacts plan={plan} />");
    expect(editor).not.toContain("RouteSide plan");
    const door = code("components/flights/TakeoffDialog.tsx");
    expect(door).toContain("focusStartsOf(plan.id);");
    expect(code("components/routes/RouteStarts.tsx")).toContain("if (focusNext !== plan.id || !host.current) return;");
  });
});

// ---- the facts line (once a right column) ---------------------------------------

describe("What it does: one sentence", () => {
  it("said from the stops, then when it asks you", () => {
    expect(SIDE.routeDoes(plan())).toBe("Works, runs the tests, gets a second opinion, opens a PR and waits for green CI. Asks you once, at green CI.");
  });

  it("the route's own description wins; a route with no stops says so", () => {
    expect(SIDE.routeDoes(plan({ description: "Updates dependencies and opens a PR." }))).toBe("Updates dependencies and opens a PR.");
    expect(SIDE.routeDoes(plan({ steps: [], needs_you: "" }))).toBe("No stops yet.");
  });

  it("a blank route (only the agent's turn) says so plainly (judge 3 N9)", () => {
    const blank = plan({ steps: [step("a", "agent", "Agent works")], needs_you: "never asks you unless it fails" });
    expect(SIDE.routeDoes(blank)).toBe("The agent works; nothing else happens.");
  });

  it("a kind it has no words for says its title in the third person; a stop said twice is said once", () => {
    expect(SIDE.thirdPerson("Run")).toBe("runs");
    expect(SIDE.thirdPerson("Push")).toBe("pushes");
    expect(SIDE.thirdPerson("Verify")).toBe("verifies");
    expect(SIDE.stopPhrase(step("x", "command", "Build the docs"))).toBe("builds the docs");
    expect(SIDE.stopPhrase(step("x", "command", "Upload to S3"))).toBe("uploads to S3");
    expect(SIDE.stopPhrase(step("x", "ship", "Merge", { lane: "merge" }))).toBe("merges when green");
    const twice = plan({ steps: [step("a", "agent", "A"), step("b", "test", "T"), step("c", "agent", "A2")], needs_you: "" });
    expect(SIDE.routeDoes(twice)).toBe("Works and runs the tests.");
  });
});

describe("Used by", () => {
  it("a default at New, a batch default, a source's route, the sessions on it now", () => {
    const lines = SIDE.usedByLines(plan(), {
      defaultRoute: "p_ship",
      batchRoute: "p_ship",
      sources: [
        { id: "sc", name: "Shortcut", plan: "p_ship" },
        { id: "jira", name: "Jira", plan: "other" },
      ],
      sessions: ["api-auth"],
    });
    expect(lines.map((l) => l.text)).toEqual(["Default at New", "Default for batches at New", "New tickets from Shortcut", "1 session on it now: api-auth"]);
  });

  it("no session: says so, muted; many: three names then +n", () => {
    expect(SIDE.usedByLines(plan(), {})).toEqual([{ icon: "flock", text: "No session on it now", muted: true }]);
    const many = SIDE.usedByLines(plan(), { sessions: ["a", "b", "c", "d", "e"] });
    expect(many[0].text).toBe("5 sessions on it now: a, b, c +2");
  });

  it("the sessions on it: a live flight under the route's name", () => {
    const fl = (plan_name: string, state: string) => ({ id: "f", plan_name, cursor: 0, total: 5, state }) as never;
    const insts = [
      { title: "api-auth", flight: fl("Ship it", "running") },
      { title: "done-one", flight: fl("Ship it", "done") },
      { title: "other", flight: fl("Docs review", "running") },
      { title: "bare", flight: null },
    ];
    expect(SIDE.sessionsOn(plan(), insts as never)).toEqual(["api-auth"]);
  });
});

describe("Usually: time and share of the 5-hour window, from job usage", () => {
  it("reads '24 min start to green · about 6.2% of a 5-hour window'", () => {
    expect(SIDE.usuallyLine(usage(), plan())).toBe("24 min start to green · about 6.2% of a 5-hour window");
    expect(SIDE.usuallyLine(usage({ avg_session_pct: 6 }), plan())).toBe("24 min start to green · about 6% of a 5-hour window");
    expect(SIDE.usuallyFrom(usage())).toBe("From the last 8 runs");
    expect(SIDE.usuallyFrom(usage({ runs: 1 }))).toBe("From 1 run");
  });

  it("a scheduled one says per run; one that merges says start to merged; any other end, the time alone", () => {
    expect(SIDE.usuallyLine(usage({ scheduled: true, avg_session_pct: 3 }), plan())).toBe("24 min start to green · about 3% of a 5-hour window per run");
    const merge = plan({ steps: [step("a", "agent", "A"), step("m", "ship", "Merge", { lane: "merge" })] });
    expect(SIDE.usuallyLine(usage(), merge)).toBe("24 min start to merged · about 6.2% of a 5-hour window");
    const tests = plan({ steps: [step("a", "agent", "A"), step("t", "test", "T")] });
    expect(SIDE.usuallyLine(usage({ avg_session_pct: null }), tests)).toBe("24 min");
  });

  it("nothing measured: empty, and the facts line says nothing of it", () => {
    expect(SIDE.usuallyLine(null, plan())).toBe("");
    expect(SIDE.usuallyLine(usage({ runs: 0 }), plan())).toBe("");
    const html = render(createElement(SIDE.RouteFactsView, { plan: plan(), usedBy: [], usage: null }));
    expect(html).toBe("");
  });

  it("reads the route's job by id (the server keys a route's runs by its plan id)", () => {
    expect(code("components/routes/RouteSide.tsx")).toContain('byJobId(list)[jobKey("route", plan.id)]');
  });
});

describe("the facts line as drawn", () => {
  it("one line, only what has something to say; Open on the canvas only for parallel stops or a loop", () => {
    const html = render(
      createElement(SIDE.RouteFactsView, {
        plan: plan(),
        usedBy: [{ icon: "plus", text: "Default at New" }, { icon: "flock", text: "No session on it now", muted: true }],
        usage: usage(),
      })
    );
    expect(html).toMatch(/^<p class="rs-facts"/);
    expect(html).not.toContain("<h2");
    expect(html).toContain('<span class="rs-fact">Default at New</span>');
    expect(html).not.toContain("No session on it now");
    expect(html).toContain("Usually 24 min start to green · about 6.2% of a 5-hour window (from the last 8 runs)");
    expect(html).not.toContain("Open on the canvas");
    const split = plan({ steps: [step("a", "agent", "A"), step("s", "split", "Split"), step("j", "join", "Join")] });
    expect(render(createElement(SIDE.RouteFactsView, { plan: split, usedBy: [], usage: null }))).toContain("Open on the canvas");
  });

  it("styles: tokens only, two columns (no third), one column when narrow", () => {
    const sheet = css("components/routes/routeSide.css");
    expect(sheet).not.toContain("rs-with-side");
    expect(sheet).not.toContain(".rs-side");
    expect(sheet).toMatch(/@media \(max-width: 720px\)/);
    expect(sheet).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(sheet).not.toMatch(/text-transform:\s*uppercase/);
  });
});
