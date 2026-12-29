/**
 * Judge 8, finding 2 (BLOCKER) and finding 3: a route on a schedule with NO
 * time saved ("Work, then open a PR", builtin:schedule) was drawn as "Every
 * day at 21:00 · next today 21:00" with "Starts by itself" ON. A schedule
 * without a time never reads as scheduled: not in the editor, not in the
 * route list, not in Incoming › Scheduled — and no display code fills in a
 * default time, weekday or folder and shows it as set. (The server's half,
 * that it never starts by itself and its API words, is
 * tests/unit/test_flights_schedule.py; the phone's,
 * tests/unit/test_mobile_dispatch.py.)
 */
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { FlightPlan, FlightStep } from "../lib/flights";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const RS = await import("../components/routes/RouteStarts");
const RL = await import("../components/routes/RouteList");
const F = await import("../lib/flights");
const { triggerCron } = await import("../components/flights/TakeoffDialog");
const S = await import("../components/work/ScheduledTab");
const { TEMPLATES_UI_INIT, formFromTemplate } = await import("../components/dialogs/TemplatesDialog");

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["settings"], {});
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const step = (id: string, kind: string, title: string, config: Record<string, unknown> = {}): FlightStep => ({ id, kind, title, config, on_fail: "halt" });

/** builtin:schedule as the server sends it: a schedule trigger, no time, no paused flag, no folder. */
const BUILTIN: FlightPlan = {
  id: "builtin:schedule",
  name: "Work, then open a PR",
  description: "Run the agent, then commit, push and open a PR.",
  builtin: true,
  trigger: { kind: "schedule" } as FlightPlan["trigger"],
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps: [step("s1", "agent", "Agent works"), step("s2", "ship", "Commit", { lane: "commit" }), step("s3", "ship", "Push", { lane: "push" }), step("s4", "ship", "Open PR", { lane: "pr" })],
  updated: 0,
};
const mine = (trigger: Partial<FlightPlan["trigger"]>, session: Partial<FlightPlan["session"]> = {}, steps = BUILTIN.steps): FlightPlan => ({
  ...BUILTIN,
  id: "p_mine",
  name: "Run the tests, commit, push, then open a PR",
  builtin: false,
  trigger: { kind: "schedule", schedule: null, paused: false, ...trigger },
  session: { ...BUILTIN.session, ...session },
  steps,
});

/** Every way a set schedule reads: a time, a weekday word, a "next" line. */
const READS_SCHEDULED = /\b\d{1,2}:\d{2}\b|Every day|Weekdays|next today|next tomorrow|aria-checked="true"[^>]*aria-label="Starts by itself"/;

describe("a schedule with no time never reads as scheduled (desktop)", () => {
  it("the editor: Not scheduled yet with Pick a time, Starts by itself OFF and disabled, no next line", () => {
    const html = render(createElement(RS.RouteStarts, { plan: BUILTIN, onChange() {}, initialOpen: true }));
    expect(html).toContain('<span class="re-set-value">Not scheduled yet</span>');
    expect(html).toMatch(/class="btn btn-secondary btn-sm rs-pick-time"[^>]*>Pick a time<\/button>/);
    expect(html).toMatch(/role="switch" aria-checked="false" disabled=""[^>]*aria-label="Starts by itself"/);
    expect(html).toContain("Pick a time first. Then switch it on.");
    // No time field drawn with a value, no preview, nothing that reads as set.
    expect(html).not.toContain('id="tpl-at"');
    expect(html).not.toMatch(READS_SCHEDULED);
  });

  it("the same for a route of your own switched on with a folder but no time", () => {
    const html = render(createElement(RS.RouteStarts, { plan: mine({ paused: false }, { repo_path: "/home/me/app" }), onChange() {}, initialOpen: true }));
    expect(html).toContain("Not scheduled yet");
    expect(html).toMatch(/role="switch" aria-checked="false" disabled=""/);
    expect(html).not.toMatch(READS_SCHEDULED);
  });

  it("the route list and Incoming › Scheduled say Not scheduled yet, never On a schedule", () => {
    expect(RL.routeStarts(BUILTIN)).toBe("Not scheduled yet");
    expect(RL.routeStarts(mine({ paused: true }))).toBe("Not scheduled yet");
    expect(RL.startsIfNotByHand(BUILTIN)).toBe("Not scheduled yet");
    expect(RL.routeItemLine(BUILTIN)).toMatch(/^Not scheduled yet · /);
    const html = renderToStaticMarkup(
      createElement(S.ScheduledTabView, {
        templates: [],
        ui: TEMPLATES_UI_INIT,
        form: formFromTemplate(null),
        busy: false,
        loaded: true,
        onForm: () => {},
        dispatch: () => {},
        onSave: () => {},
        onDelete: () => {},
        now: new Date(2026, 11, 28, 15, 0),
        runs: { runs: {}, runs_here: true, runs_on: "" },
        flyways: [BUILTIN],
      })
    );
    const row = html.slice(html.indexOf('data-plan="builtin:schedule"'));
    expect(row).toContain("4 stops · Not scheduled yet");
    expect(row).toContain(">Pick a time</button>");
    expect(html).not.toContain("On a schedule");
    expect(html).not.toMatch(/\d+ on a timer/);
    expect(html).not.toMatch(/Next:/);
  });

  it("no form or preview fills in a default time, cron or day", () => {
    const w = F.whenFormOf(null);
    expect(w.at).toBe("");
    expect(w.cron).toBe("");
    expect(F.scheduleOfWhen(w)).toBeNull();
    expect(triggerCron(BUILTIN)).toBe("");
    // Picking Weekdays or Custom with no time typed still saves nothing.
    expect(F.scheduleOfWhen({ ...w, days: "weekdays" })).toBeNull();
    expect(F.scheduleOfWhen({ ...w, days: "cron" })).toBeNull();
    // The time box's empty hint is a format, never a time that reads as set.
    expect(code("components/dialogs/TemplateEditor.tsx")).toContain('placeholder="hh:mm"');
    // The Starts row's group switch never seeds a time.
    expect(code("components/routes/RouteStarts.tsx")).not.toMatch(/at: "\d{1,2}:\d{2}"/);
  });
});

describe("choosing On a schedule doesn't switch it on (finding 3)", () => {
  it("a fresh schedule is off; a time and a project folder let the person switch it on", () => {
    const byHand = mine({ kind: "manual", schedule: null, paused: false }, { repo_path: "/home/me/app" });
    const t = RS.triggerFor(byHand, "schedule");
    expect(t).toMatchObject({ kind: "schedule", schedule: null, paused: true });
    const git = { path: "/home/me/app", exists: true, is_dir: true, is_git: true };
    expect(RS.startsBlocked({ ...byHand, trigger: t }, git)).toBe("Pick a time first.");
    const timed = { ...byHand, trigger: { ...t, schedule: { at: "21:00", days: "daily" as const } } };
    expect(RS.startsBlocked(timed, git)).toBe("");
    expect(RS.startsBlocked({ ...timed, session: { ...timed.session, repo_path: "" } }, null)).toBe("Pick a folder first.");
  });

  it("a folder that is not a git repository says so at once, by name", () => {
    const home = { path: "/Users/me", exists: true, is_dir: true, is_git: false };
    const route = mine({ schedule: { at: "21:00", days: "daily" } }, { repo_path: "/Users/me" });
    expect(RS.folderProblem(route, home)).toBe("me is not a git repository: pick a project folder.");
    expect(RS.startsBlocked(route, home)).toBe("Pick a project folder first.");
    // A route with no stop that needs git: it says what it can't do, and may start.
    const commandOnly = mine({ schedule: { at: "21:00", days: "daily" } }, { repo_path: "/Users/me" }, [step("s1", "command", "Run the tests", { command: "make test" })]);
    expect(RS.routeNeedsGit(commandOnly)).toBe(false);
    expect(RS.folderProblem(commandOnly, home)).toBe("me is not a git repository: the route can run there, but it can't commit, push or work on a branch of its own.");
    expect(RS.startsBlocked(commandOnly, home)).toBe("");
    // An answer for another path (still typing) says nothing yet.
    expect(RS.folderProblem(route, { ...home, path: "/Users" })).toBe("");
    expect(RS.folderProblem(route, { path: "/Users/me", exists: false, is_dir: false, is_git: false })).toBe("me isn't there: pick a project folder.");
  });

  it("the editor asks the server about the folder and shows the line under Repository", () => {
    const src = code("components/routes/RouteStarts.tsx");
    expect(src).toContain('"/api/repos/check?path=" + encodeURIComponent(p)');
    expect(src).toContain(': problem || undefined}>');
  });
});
