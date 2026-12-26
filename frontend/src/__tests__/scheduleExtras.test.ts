/** A schedule's check command and spread (core/schedules.py): one editor
 * (ScheduleWhen → ScheduleExtrasFields) for templates and routes, saved only
 * when set, kept through an edit, Pause and Skip next; a changed check keeps a
 * Skip next (it doesn't move the slot); the schedule line says "starting now"
 * while a spread run waits out its offset. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const F = await import("../lib/flights");
const T = await import("../lib/templates");
const { formFromTemplate, templateBody } = await import("../components/dialogs/TemplatesDialog");
const { ScheduleWhen } = await import("../components/dialogs/TemplateEditor");
const { planWithSkip, planWithWhen, planWithUsageSkip } = await import("../components/dialogs/TemplatesDialog");

const NOW = new Date(2026, 9, 15, 9, 0);

const CHECKED = {
  name: "nightly",
  repo_path: "/r",
  prompt: "go",
  schedule: { at: "07:00", days: "daily" as const, precheck: { command: "./has-work.sh", timeout_s: 30 }, spread: true },
};

describe("schedule check + spread", () => {
  it("round-trips through a route's form, only what is set", () => {
    const w = F.whenFormOf({ cron: "0 9 * * 1-5", precheck: { command: "git fetch -q" }, spread: true });
    expect(w.precheck).toBe("git fetch -q");
    expect(w.spread).toBe(true);
    expect(F.scheduleOfWhen(w)).toEqual({ cron: "0 9 * * 1-5", precheck: { command: "git fetch -q" }, spread: true });
    expect(F.scheduleOfWhen({ ...w, precheck: "  ", spread: false })).toEqual({ cron: "0 9 * * 1-5" });
    // A one-off is never spread.
    expect(F.scheduleOfWhen({ ...w, days: "once", date: "2027-01-02", at: "09:00" })).toEqual({
      once: "2027-01-02T09:00",
      precheck: { command: "git fetch -q" },
    });
  });

  it("a template edit keeps the check (and its timeout) and the spread", () => {
    const f = formFromTemplate(CHECKED);
    expect(f.precheck).toBe("./has-work.sh");
    const got = templateBody(f, null, [], "nightly", NOW);
    expect("body" in got && got.body.schedule).toEqual({
      at: "07:00",
      days: "daily",
      precheck: { command: "./has-work.sh", timeout_s: 30 },
      spread: true,
    });
    // Pause / Skip next re-POST the whole schedule: both kept.
    const paused = T.withScheduleFlags(CHECKED, { paused: true }, NOW.getTime() / 1000);
    expect(paused.schedule?.precheck?.command).toBe("./has-work.sh");
    expect(paused.schedule?.spread).toBe(true);
  });

  it("changing only the check keeps a route's Skip next", () => {
    const plan = {
      id: "p_1",
      name: "Nightly",
      trigger: { kind: "schedule", schedule: { at: "21:00", days: "daily" }, paused: false },
      steps: [],
    } as never;
    const future = Date.now() / 1000 + 3600;
    const skipped = planWithSkip(plan, future);
    const w = { ...F.whenFormOf({ at: "21:00", days: "daily" }), precheck: "./has-work.sh" };
    const next = planWithWhen(skipped, w)!;
    expect(next.trigger.schedule).toEqual({
      at: "21:00",
      days: "daily",
      precheck: { command: "./has-work.sh" },
      skip_until: future,
    });
  });

  it("the editor shows the check and the spread (not for a one-off)", () => {
    const html = (days: "daily" | "once") =>
      renderToStaticMarkup(
        createElement(ScheduleWhen, {
          form: { ...F.whenFormOf(null), days, precheck: "./has-work.sh" },
          onForm: () => {},
        })
      );
    expect(html("daily")).toContain('id="tpl-precheck"');
    expect(html("daily")).toContain("./has-work.sh");
    expect(html("daily")).toContain("Spread the start");
    expect(html("daily")).toContain("or when the check says no");
    expect(html("once")).not.toContain("Spread the start");
  });

  it("a spread run waiting out its offset reads starting now", () => {
    const status = {
      runs: { nightly: { next_at: NOW.getTime() / 1000 + 86400, starting_at: NOW.getTime() / 1000 + 60 } },
      runs_here: true,
      runs_on: "",
    };
    expect(T.templateScheduleLine(CHECKED, status, NOW)).toContain("starting now");
  });
});

describe("Skip when usage is over rides along every save (T-187)", () => {
  it("a 0.24 schedule's form saves no usage_skip", () => {
    expect(F.scheduleOfWhen(F.whenFormOf({ at: "03:00", days: "daily" }))).toEqual({ at: "03:00", days: "daily" });
  });

  it("the route editor's form keeps it", () => {
    const w = F.whenFormOf({ at: "03:00", days: "daily", usage_skip: 80 });
    expect(F.scheduleOfWhen({ ...w, at: "04:00" })).toEqual({ at: "04:00", days: "daily", usage_skip: 80 });
  });

  it("the setup editor's save keeps it", () => {
    const f = formFromTemplate({ name: "nightly", repo_path: "/r", prompt: "p", schedule: { at: "03:00", days: "daily", usage_skip: 80 } });
    const got = templateBody({ ...f, at: "04:00" }, null, [], "nightly", NOW);
    expect("body" in got && got.body.schedule).toEqual({ at: "04:00", days: "daily", usage_skip: 80 });
  });

  it("the row's switch sets and clears it on a setup and on a route", () => {
    const t = { name: "n", schedule: { at: "03:00", days: "daily" as const } };
    expect(T.withScheduleFlags(t, { usage_skip: 80 }).schedule).toEqual({ at: "03:00", days: "daily", usage_skip: 80 });
    expect(T.withScheduleFlags({ ...t, schedule: { ...t.schedule, usage_skip: 80 } }, { usage_skip: 0 }).schedule).toEqual({ at: "03:00", days: "daily" });
    const plan = { id: "p", name: "Nightly", trigger: { kind: "schedule", schedule: { at: "09:00", days: "daily" }, paused: false }, steps: [] } as never;
    const on = planWithUsageSkip(plan, 80);
    expect(on.trigger.schedule).toEqual({ at: "09:00", days: "daily", usage_skip: 80 });
    expect(planWithUsageSkip(on, 0).trigger.schedule).toEqual({ at: "09:00", days: "daily" });
    expect(planWithWhen(on, { ...F.whenFormOf({ at: "09:00", days: "daily" }), at: "10:00" })!.trigger.schedule).toEqual({ at: "10:00", days: "daily", usage_skip: 80 });
  });
});
