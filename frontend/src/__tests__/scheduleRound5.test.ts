/** Schedule, round 5 (the r5-schedule judge's findings): a failed run is
 * never a success; Custom (cron) starts from the schedule on screen and every
 * mode previews its next runs, in one 24-hour format with the zone of the
 * computer that runs schedules; one word — template — and one schedule line
 * everywhere; a new template runnable by default; Schedule… as a compact
 * schedule-only row; links to a run's session; the six-step tour. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import DIALOG from "../components/dialogs/TemplatesDialog.tsx?raw";
import TAB from "../components/work/ScheduledTab.tsx?raw";
import CSS from "../components/dialogs/ScheduleDialog.css?raw";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import EDITOR from "../components/dialogs/TemplateEditor.tsx?raw";
import { squash } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const T = await import("../lib/templates");
const { TEMPLATES_UI_INIT, formFromTemplate, templateBody, templatesReducer } = await import(
  "../components/dialogs/TemplatesDialog"
);
const { ScheduledTabView, timerMenu } = await import("../components/work/ScheduledTab");
const { daysPatch, defaultFolder, missingAgent } = await import("../components/dialogs/TemplateEditor");
const { chipScheduleText } = await import("../components/dialogs/newSession/TemplatesStrip");

const NOW = new Date(2026, 9, 15, 9, 0); // Thu Oct 15 2026
const at = (d: number, h: number, m = 0, y = 2026, mo = 9) => new Date(y, mo, d, h, m).getTime() / 1000;

const DAILY = { name: "nightly tests", repo_path: "/r", prompt: "run the tests", schedule: { at: "07:30", days: "daily" as const } };

function view(over: Partial<Parameters<typeof ScheduledTabView>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(ScheduledTabView, {
      templates: [DAILY],
      ui: TEMPLATES_UI_INIT,
      form: formFromTemplate(null),
      busy: false,
      loaded: true,
      onForm: () => {},
      dispatch: () => {},
      onSave: () => {},
      onDelete: () => {},
      now: NOW,
      ...over,
    })
  );
}

describe("finding 1 — a failed run is never a success", () => {
  it("the Agent select tags a missing agent as New does", () => {
    const html = view({
      ui: { ...TEMPLATES_UI_INIT, editing: "" },
      agents: ["claude", "codex"],
      installed: { claude: true, codex: false },
    });
    // The rows say it (one label rule for New and the template editor)…
    expect(html).toMatch(/<button id="tpl-program" type="button" class="ui-picker"/);
    // …and so does the closed field once the missing one is picked.
    const pick = (program: string) =>
      view({
        ui: { ...TEMPLATES_UI_INIT, editing: "" },
        form: { ...formFromTemplate(null), program },
        agents: ["claude", "codex"],
        installed: { claude: true, codex: false },
      });
    expect(pick("codex")).toMatch(/<button id="tpl-program"[^>]*aria-label="codex \(not installed\), Agent"/);
    expect(pick("claude")).toMatch(/<button id="tpl-program"[^>]*aria-label="claude, Agent"/);
  });

  it("refuses to save a schedule whose agent is missing, and says the fix", () => {
    const f = { ...formFromTemplate(DAILY), program: "codex", scheduled: true };
    expect(templateBody(f, { codex: false })).toEqual({ error: "codex isn't installed — Install or pick another agent" });
    // unknown / installed / unscheduled: saved
    expect("body" in templateBody(f, null)).toBe(true);
    expect("body" in templateBody(f, { codex: true })).toBe(true);
    expect("body" in templateBody({ ...f, scheduled: false }, { codex: false })).toBe(true);
    expect(missingAgent("", { claude: false })).toBe("");
    const html = view({
      ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" },
      form: f,
      agents: ["codex"],
      installed: { codex: false },
    });
    expect(html).toMatch(/class="tpl-agent-missing error"[^>]*>codex isn&#x27;t installed —/);
    expect(html).toContain(">Install</button> or pick another agent");
  });

  it("Open PR / Merge when green without GitHub says Needs GitHub — Connect GitHub", () => {
    const form = { ...formFromTemplate(DAILY), autopilot: "pr" as const };
    const off = view({ ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" }, form, githubConnected: false });
    expect(off).toMatch(/class="tpl-gh-needed error"[^>]*>Needs GitHub —/);
    expect(off).toContain(">Connect GitHub</button>");
    expect(view({ ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" }, form, githubConnected: true })).not.toContain(
      "Needs GitHub"
    );
    expect(T.fastTrackNeedsGitHub("merge")).toBe(true);
    expect(T.fastTrackNeedsGitHub("push")).toBe(false);
    // the server's own 409 offers the same fix
    expect(
      view({
        ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests", error: "Fast-track needs GitHub", reason: "github_required" },
        form,
      })
    ).toMatch(/Fast-track needs GitHub <button[^>]*>Connect GitHub/);
  });

  it("a refusal reads the server's detail and reason", () => {
    const err = Object.assign(new Error("codex isn't installed"), {
      body: { error: "codex isn't installed", detail: "codex isn't installed — install it…", reason: "agent_missing", agent: "codex" },
    });
    expect(T.templateRefusal(err)).toEqual({ text: "codex isn't installed — install it…", reason: "agent_missing", agent: "codex" });
    expect(T.templateRefusal(new Error("boom"), "Couldn't start x").text).toBe("Couldn't start x: boom");
  });

  it("a recorded failed run is red on the card and counted by the badge", () => {
    const runs = {
      runs: { "nightly tests": { last_error: "codex isn't installed", last_status: "failed", last_reason: "agent_missing" } },
      runs_here: true,
      runs_on: "",
    };
    const html = view({ runs });
    expect(html).toMatch(/class="scd-last is-failed">[\s\S]*?codex isn&#x27;t installed/);
    expect(html).toContain('data-icon="st-failed"');
    expect(T.failingSchedules([DAILY], runs)).toEqual(["nightly tests"]);
    // a later good run (status "started") is no failure
    expect(T.lastRunFailed({ last_error: "x", last_status: "started" })).toBe(false);
    expect(T.lastRunFailed({ last_error: "x" })).toBe(true);
  });
});

describe("findings 2, 9, 10, 11 — cron seeding and previews", () => {
  it("Custom (cron) starts from the days + time on screen, and back keeps the time", () => {
    expect(daysPatch({ days: "daily", at: "07:30", cron: "0 21 * * 1-5" }, "cron")).toEqual({ days: "cron", cron: "30 7 * * *" });
    expect(daysPatch({ days: "weekdays", at: "07:30", cron: "" }, "cron")).toEqual({ days: "cron", cron: "30 7 * * 1-5" });
    expect(daysPatch({ days: "cron", at: "21:00", cron: "15 6 * * 1-5" }, "daily")).toEqual({ days: "daily", at: "06:15" });
    expect(daysPatch({ days: "cron", at: "21:00", cron: "*/30 * * * *" }, "weekdays")).toEqual({ days: "weekdays" });
    expect(T.cronOf("bad", "daily")).toBe("");
    expect(T.normalizeAt("7:30")).toBe("07:30");
    expect(T.normalizeAt("730")).toBe("07:30");
    expect(T.normalizeAt("25:00")).toBe("25:00");
  });

  it("every mode asks for its next runs (days + time ask as their cron)", () => {
    expect(DIALOG).toContain(
      'form.days === "cron" ? form.cron : form.days === "once" ? onceOf(form.date, form.at) : cronOf(form.at, form.days)'
    );
    expect(DIALOG).toContain("(form.scheduled || !!ui.scheduleOnly)");
    const html = view({
      ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" },
      form: { ...formFromTemplate(DAILY) },
      cronPreview: { ok: true, label: "Every day at 07:30", next: [at(16, 7, 30), at(17, 7, 30)] },
      tz: "EDT",
    });
    // (the editor reads the real clock, so only the shape is pinned here)
    expect(html).toMatch(/id="tpl-cron-preview"[^>]*>Every day at 07:30 EDT — next [^<,]*07:30, [^<,]*07:30</);
  });

  it("one 24-hour time format: a text field, never <input type=time>", () => {
    const html = view({ ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" }, form: formFromTemplate(DAILY) });
    expect(html).toMatch(/<input id="tpl-at" type="text" inputMode="numeric" aria-label="Time \(24-hour\)"/);
    expect(html).not.toContain('type="time"');
  });

  it("names the zone of the computer that runs schedules", () => {
    expect(T.zoneSuffix("EDT", { runs_here: true, runs_on: "" })).toBe(" EDT");
    expect(T.zoneSuffix("EDT", { runs_here: false, runs_on: "mac-mini" })).toBe(" EDT (mac-mini's time)");
  });

  it("rare dates name the year", () => {
    expect(T.whenLabel(at(29, 0, 0, 2028, 1), NOW)).toBe("Feb 29 2028 00:00");
    expect(T.whenLabel(at(3, 9, 0, 2026, 10), NOW)).toBe("Nov 3 09:00");
    expect(T.nextRunsLabel([at(29, 0, 0, 2028, 1), at(29, 0, 0, 2032, 1), at(29, 0, 0, 2036, 1)], NOW)).toBe(
      "Feb 29 2028, 2032, 2036"
    );
    expect(
      T.schedulePreviewLine({ ok: true, label: "Every Feb 29 at 00:00", next: [at(29, 0, 0, 2028, 1), at(29, 0, 0, 2032, 1)] }, NOW)
    ).toBe("Every Feb 29 at 00:00 — next Feb 29 2028, 2032");
  });
});

describe("finding 3 — one word: template", () => {
  it("the palette says task and Run now, never template (SPEC §17.4)", () => {
    // Round 5 chose "template" for the palette; SPEC §17.4 later listed
    // "templates (in the UI)" under Not. "template" stays a search word.
    expect(PALETTE).toContain('hint: "fresh session, task sent"');
    expect(PALETTE).toContain('label: "Schedule a task…"');
    expect(PALETTE).not.toMatch(/label: "[^"]*[Tt]emplate/);
    expect(PALETTE).not.toMatch(/saved setups|prompt sent|"daily or weekdays"/);
  });

  it("the surface and its form drop setup / autopilot / automation", () => {
    const html = view({
      templates: [DAILY, { name: "loose", repo_path: "/r" }],
      ui: { ...TEMPLATES_UI_INIT, editing: "loose" },
      form: { ...formFromTemplate({ name: "loose", repo_path: "/r", autopilot: "pr" }), mode: "worktree" },
      runs: { runs: {}, runs_here: false, runs_on: "mac-mini" },
    });
    expect(html).toContain("Can&#x27;t commit or open a PR for you — needs its own worktree");
    expect(html).toContain("the computer that runs schedules");
    expect(html).not.toMatch(/autopilot off|computer that runs automation|Saved setups|session setup/);
  });
});

describe("findings 6, 7, 12, 13, 14 — runnable by default", () => {
  it("a new template starts on the most recent repo", () => {
    const sugg = [
      { path: "/home/me/notes", name: "notes", is_git: false, source: "recent" },
      { path: "/home/me/app", name: "app", is_git: true, source: "recent" },
      { path: "/home/me/old", name: "old", is_git: true, source: "nearby" },
    ];
    expect(defaultFolder(sugg)).toBe("/home/me/app");
    expect(defaultFolder([sugg[2]])).toBe("/home/me/old");
    expect(defaultFolder([])).toBe("");
    expect(DIALOG).toContain("const path = defaultFolder(folderSuggestions);");
  });

  it("saving without a folder says how to make it run", () => {
    expect(DIALOG).toContain('toast(runProblem(body) ? "Saved — add a folder to run it" : `Saved template “${body.name}”`);');
  });

  it("Add one opens the form on Folder, ringed", () => {
    expect(TAB).toContain('p.dispatch({ t: "edit", name: t.name, focus: "folder" })');
    const s = templatesReducer(TEMPLATES_UI_INIT, { t: "edit", name: "x", focus: "folder" });
    expect(s.focus).toBe("folder");
    const html = view({
      templates: [{ name: "x" }],
      ui: s,
      form: formFromTemplate({ name: "x" }),
    });
    expect(html).toContain('class="tpl-folder-wrap tpl-flash"');
  });

  it("Schedule… / Edit schedule… is a compact row inside the row; Edit… keeps the whole form", () => {
    const ui = templatesReducer(TEMPLATES_UI_INIT, { t: "schedule", name: "nightly tests" });
    const html = view({ ui, form: { ...formFromTemplate(DAILY) }, onStopSchedule: () => {} });
    const card = html.slice(html.indexOf('data-name="nightly tests"'));
    expect(card).toContain('<div class="scd-under tpl-sched-row"><form class="tpl-editor tpl-sched-editor">');
    expect(card).toContain('id="tpl-days"');
    expect(card).toContain(">Stop schedule<");
    expect(card).not.toContain('id="tpl-name"');
    expect(card).not.toContain('id="tpl-repo-path"');
    const edit = view({ ui: templatesReducer(TEMPLATES_UI_INIT, { t: "edit", name: "nightly tests" }), form: formFromTemplate(DAILY) });
    expect(edit).toContain('id="tpl-name"');
    expect(edit).not.toContain("tpl-sched-row");
  });

  it("the form's footer sticks, so Save is always in view", () => {
    const html = view({ ui: { ...TEMPLATES_UI_INIT, editing: "" } });
    expect(html).toContain('class="tpl-row-actions tpl-sticky"');
    const rule = CSS.slice(CSS.indexOf(".tpl-card-editing .tpl-row-actions.tpl-sticky {"));
    expect(rule.slice(0, rule.indexOf("}"))).toContain("position: sticky;");
  });
});

describe("finding 4 / §3a / 15 — one schedule line everywhere", () => {
  const runs = {
    runs: { "nightly tests": { next_at: at(16, 7, 30), skipping_at: at(15, 7, 30), tz: "EDT" } },
    runs_here: true,
    runs_on: "",
  };

  it("templateScheduleLine", () => {
    expect(T.templateScheduleLine(DAILY, runs, new Date(2026, 9, 14, 22, 0))).toBe(
      "Every day at 07:30 EDT · next Fri 07:30 (tomorrow skipped)"
    );
    expect(
      T.templateScheduleLine({ ...DAILY, schedule: { ...DAILY.schedule, paused: true } }, runs, NOW)
    ).toBe("Every day at 07:30 EDT · paused");
    expect(T.templateScheduleLine(DAILY, { ...runs, runs_here: false, runs_on: "mac-mini" }, new Date(2026, 9, 14, 22, 0))).toBe(
      "Every day at 07:30 EDT (mac-mini's time) · next Fri 07:30 (tomorrow skipped)"
    );
    expect(T.templateScheduleLine({ name: "x" }, runs, NOW)).toBe("");
  });

  it("the card says it", () => {
    expect(view({ runs, now: new Date(2026, 9, 14, 22, 0) })).toContain(
      '<span class="scd-when">Every day at 07:30 EDT · next Fri 07:30 (tomorrow skipped)</span>'
    );
  });

  it("New's chip shows the time on its face", () => {
    expect(chipScheduleText(DAILY, "Every day at 07:30 EDT · next Fri 07:30")).toBe("07:30");
    expect(chipScheduleText({ name: "c", schedule: { cron: "*/30 * * * *" } }, "Every 30 minutes")).toBe("on");
    expect(chipScheduleText({ name: "x" })).toBe("");
  });
});

describe("findings 8, 18 — history links and the delete question", () => {
  const runs = {
    runs: {
      "nightly tests": {
        last_at: at(15, 7, 30),
        last_session: "nightly-tests-oct15",
        last_trigger: "schedule",
        history: [
          { at: at(15, 7, 30), trigger: "schedule", session: "nightly-tests-oct15", status: "started" },
          { at: at(14, 7, 30), trigger: "schedule", session: "nightly-tests-oct14", status: "started" },
        ],
      },
    },
    runs_here: true,
    runs_on: "",
  };

  it("a run's session is a link while it exists, (closed) once it's gone", () => {
    const html = view({ runs, liveSessions: new Set(["nightly-tests-oct15"]) });
    // The row's last result, and each run in its Recent runs fold.
    expect(html).toMatch(/Ran today 07:30 · <button[^>]*class="linklike tpl-session-link"[^>]*>nightly-tests-oct15<\/button>/);
    expect(html).toMatch(/today 07:30 · scheduled → <button[^>]*class="linklike tpl-session-link"[^>]*>nightly-tests-oct15<\/button>/);
    expect(html).toContain('nightly-tests-oct14 <span class="muted">(closed)</span>');
    // unknown: plain text, no guess
    expect(view({ runs })).not.toContain("tpl-session-link");
  });

  it("Delete names other devices only when there are some", () => {
    const ui = { ...TEMPLATES_UI_INIT, confirming: "nightly tests" };
    expect(view({ ui })).toContain("Delete “nightly tests”?");
    expect(view({ ui })).not.toContain("other linked computers");
    expect(view({ ui, otherDevices: true })).toContain(
      "It stops starting on its timer. Sessions it started stay. This also removes it from your other linked computers."
    );
    expect(view({ ui })).not.toContain("every computer");
  });
});

describe("the Schedule hooks (help places point at them; no Schedule tour, SPEC §10.3)", () => {
  it("the hooks are on the page", () => {
    const list = view();
    expect(list).toMatch(/<button[^>]*id="schedule-task"[^>]*data-tour="schedule-new"/);
    // Only the hooks help places use (lib/helpPlaces): Run now has none.
    expect(list).not.toContain('data-tour="schedule-run"');
    const form = view({ ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" }, form: formFromTemplate(DAILY) });
    for (const hook of ["schedule-name", "schedule-folder", "schedule-task", "schedule-when"])
      expect(form).toContain(`data-tour="${hook}"`);
  });
});

describe("one-offs — run once on a date at a time", () => {
  const ONCE = { name: "release notes", repo_path: "/r", prompt: "write them", schedule: { once: "2026-10-28T21:00" } };

  it("the form reads and writes {once}", () => {
    const f = formFromTemplate(ONCE);
    expect([f.scheduled, f.days, f.date, f.at, f.seeded]).toEqual([true, "once", "2026-10-28", "21:00", "once:2026-10-28T21:00"]);
    const r = templateBody(f, null, [], null, NOW);
    expect("body" in r && r.body.schedule).toEqual({ once: "2026-10-28T21:00" });
    // A one-off is its own cadence: a skip set for it survives an edit, a
    // moved date drops it.
    const later = Date.now() / 1000 + 86400;
    const kept = templateBody({ ...f, skip_until: later }, null, [], null, NOW);
    expect("body" in kept && kept.body.schedule).toEqual({ once: "2026-10-28T21:00", skip_until: later });
    const moved = templateBody({ ...f, date: "2026-10-29", skip_until: later }, null, [], null, NOW);
    expect("body" in moved && moved.body.schedule).toEqual({ once: "2026-10-29T21:00" });
  });

  it("refuses a minute that isn't still ahead, or no date at all", () => {
    const f = formFromTemplate(ONCE);
    expect(templateBody({ ...f, date: "2026-10-15", at: "09:00" }, null, [], null, NOW)).toEqual({ error: T.ONCE_PAST });
    expect(templateBody({ ...f, date: "2026-10-15", at: "09:01" }, null, [], null, NOW)).not.toHaveProperty("error");
    // The one-off the template already carries re-saves as it is once spent
    // (an edit of its task), and the editor says where to go, not "error".
    const after = new Date(2026, 10, 1, 9, 0);
    expect(templateBody(f, null, [], null, after)).not.toHaveProperty("error");
    expect(templateBody({ ...f, at: "22:00" }, null, [], null, after)).toEqual({ error: T.ONCE_PAST });
    const html = view({
      ui: { ...TEMPLATES_UI_INIT, editing: "release notes" },
      templates: [ONCE],
      form: f,
      cronPreview: { ok: false, error: T.ONCE_PAST },
    });
    expect(html).toMatch(/class="tpl-cron-preview muted" id="tpl-cron-preview"[^>]*>Already behind the clock — pick a new date to run it again\.</);
    expect(templateBody({ ...f, date: "" }, null, [], null, NOW)).toEqual({ error: "Pick a date for the run." });
    expect(templateBody({ ...f, date: "2026-02-30" }, null, [], null, NOW)).toEqual({ error: "Pick a date for the run." });
    expect(templateBody({ ...f, at: "9pm" }, null, [], null, NOW)).toEqual({ error: "Pick a time for the schedule, like 21:00." });
  });

  it("picking Once keeps the time and starts on the first day it is still ahead", () => {
    // NOW is Thu Oct 15 09:00: 07:30 has passed today, 21:00 hasn't.
    expect(daysPatch({ days: "daily", at: "07:30", cron: "" }, "once", NOW)).toEqual({ days: "once", date: "2026-10-16" });
    expect(daysPatch({ days: "weekdays", at: "21:00", cron: "" }, "once", NOW)).toEqual({ days: "once", date: "2026-10-15" });
    expect(daysPatch({ days: "daily", at: "07:30", cron: "", date: "2026-12-24" }, "once", NOW)).toEqual({ days: "once", date: "2026-12-24" });
    expect(daysPatch({ days: "once", at: "21:00", cron: "", date: "2026-10-28" }, "once", NOW)).toEqual({});
    // Leaving Once: the time stays, Custom (cron) starts from it as daily.
    expect(daysPatch({ days: "once", at: "21:00", cron: "", date: "2026-10-28" }, "weekdays", NOW)).toEqual({ days: "weekdays" });
    expect(daysPatch({ days: "once", at: "21:00", cron: "", date: "2026-10-28" }, "cron", NOW)).toEqual({ days: "cron", cron: "0 21 * * *" });
    expect(T.onceOf("2026-10-28", "9:05")).toBe("2026-10-28T09:05");
    expect(T.onceOf("2026-10-28", "")).toBe("");
    expect(T.onceOf("", "21:00")).toBe("");
  });

  it("the editor offers Once with a date beside the time", () => {
    const html = view({ ui: { ...TEMPLATES_UI_INIT, editing: "release notes" }, templates: [ONCE], form: formFromTemplate(ONCE) });
    expect(html).toMatch(/<button id="tpl-days" type="button" class="ui-picker"[^>]*aria-label="Once, Which days"/);
    // Once sits between Weekdays and Custom (cron) in the days picker's rows.
    expect(squash(EDITOR)).toContain(
      squash('{ id: "weekdays", label: "Weekdays" }, { id: "once", label: "Once" }, { id: "cron", label: "Custom (cron)" },')
    );
    expect(html).toMatch(/<input id="tpl-date" type="date" aria-label="Date" value="2026-10-28"\/>/);
    expect(html).toMatch(/<input id="tpl-at" type="text"[^>]*value="21:00"/);
    // Not in the other modes.
    expect(view({ ui: { ...TEMPLATES_UI_INIT, editing: "nightly tests" }, form: formFromTemplate(DAILY) })).not.toContain('id="tpl-date"');
  });

  it("the preview line says the one run, and after it ran the card says so", () => {
    expect(T.scheduleLabel({ once: "2026-10-28T21:00" }, NOW)).toBe("Once on Wed 28 Oct at 21:00");
    expect(T.scheduleLabel({ once: "2027-01-04T08:30" }, NOW)).toBe("Once on Mon 4 Jan 2027 at 08:30");
    expect(
      T.schedulePreviewLine({ ok: true, once: "2026-10-28T21:00", label: "Once on Wed 28 Oct at 21:00", next: [at(28, 21)] }, NOW, " EDT")
    ).toBe("Once on Wed 28 Oct at 21:00 EDT — next Oct 28 21:00");
    expect(T.schedulePreviewLine({ ok: false, error: T.ONCE_PAST }, NOW)).toBe(T.ONCE_PAST);
    const spent = { runs: { "release notes": { schedule_label: "Ran once on Wed 28 Oct at 21:00", next_at: null, once_done: "ran" as const, last_status: "started", tz: "EDT" } }, runs_here: true, runs_on: "" };
    expect(T.templateScheduleLine(ONCE, spent, NOW)).toBe("Ran once on Wed 28 Oct at 21:00 EDT");
    expect(T.hasSchedule(ONCE)).toBe(true);
    // The badge counts a spent one-off only when its run actually failed.
    expect(T.failingSchedules([ONCE], spent)).toEqual([]);
    expect(T.failingSchedules([ONCE], { runs: { "release notes": { once_done: "failed", last_status: "failed", last_error: "codex isn't installed" } } })).toEqual(["release notes"]);
    expect(T.nextUp([ONCE], spent)).toBeNull();
    // Its menu keeps Edit schedule… and drops Pause — nothing left to hold.
    const html = view({ templates: [ONCE], runs: spent });
    expect(html).toContain('<span class="scd-when">Ran once on Wed 28 Oct at 21:00 EDT</span>');
    const menu = timerMenu(ONCE, spent.runs["release notes"], { onSchedule() {}, onSkip() {}, onPause() {}, onEdit() {}, onDelete() {}, busy: false }, NOW)
      .filter((e) => "label" in e)
      .map((e) => ("label" in e ? e.label : ""));
    expect(menu).toContain("Edit schedule…");
    expect(menu).not.toContain("Pause");
    expect(menu).not.toContain("Skip next");
  });

  it("the copy names it beside daily, weekdays and cron", () => {
    expect(PALETTE).toContain('hint: "daily, weekdays, once or cron"');
    expect(TAB).toContain("every day, weekdays, once or on a cron");
  });
});
