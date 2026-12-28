/** Scheduled job usage — the words (lib/jobUsage), the card line
 * (JobUsageLine), the popover table (ScheduledJobsTable) and the Templates
 * dialog's cards with it. Pure / rendered through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const {
  byJobId,
  fmtJobDuration,
  fmtPct,
  jobKey,
  jobRunLine,
  jobUsageLine,
  perWeekText,
  scheduledJobRows,
  sharedNote,
} = await import("../lib/jobUsage");
const { JobUsageLine } = await import("../components/dialogs/JobUsageLine");
const { ScheduledJobsTable } = await import("../components/usage/ScheduledJobs");
const { TEMPLATES_UI_INIT, formFromTemplate } = await import(
  "../components/dialogs/TemplatesDialog"
);
const { ScheduledTabView } = await import("../components/work/ScheduledTab");

type Summary = import("../lib/jobUsage").JobUsageSummary;

const NOW = new Date(2026, 11, 21, 12, 0);
const at = (h: number, m = 0) => new Date(2026, 11, 21, h, m).getTime() / 1000;

function summary(over: Partial<Summary> = {}): Summary {
  return {
    id: "template:nightly",
    kind: "template",
    key: "nightly",
    name: "Nightly",
    scheduled: true,
    schedule_text: "Every day at 21:00",
    runs: 8,
    avg_duration_s: 700,
    median_duration_s: 720,
    avg_tokens: 41000,
    avg_cost: 1.2,
    avg_session_pct: 3.2,
    avg_weekly_pct: 0.6,
    runs_per_week: 7,
    week_share_pct: 4.2,
    last: null,
    recent: [],
    ...over,
  };
}

describe("the words", () => {
  it("durations read as people say them", () => {
    expect(fmtJobDuration(45)).toBe("45 s");
    expect(fmtJobDuration(720)).toBe("12 min");
    expect(fmtJobDuration(3600)).toBe("1 h");
    expect(fmtJobDuration(4800)).toBe("1 h 20 min");
    expect(fmtJobDuration(null)).toBe("0 s");
  });
  it("percents: small ones keep a decimal, tiny ones say under", () => {
    expect(fmtPct(3.24)).toBe("3.2%");
    expect(fmtPct(0.6)).toBe("0.6%");
    expect(fmtPct(12.6)).toBe("13%");
    expect(fmtPct(0.04)).toBe("under 0.1%");
    expect(fmtPct(0)).toBe("0%");
    expect(fmtPct(null)).toBe("");
  });
  it("the card line", () => {
    expect(jobUsageLine(summary())).toBe(
      "Usually 12 min · about 3.2% of the 5-hour window · 0.6% of the week (last 8 runs)"
    );
    expect(jobUsageLine(summary({ runs: 1 }))).toMatch(/\(1 run\)$/);
    expect(jobUsageLine(summary({ runs: 0 }))).toBe("No runs measured yet");
    expect(jobUsageLine(undefined)).toBe("No runs measured yet");
  });
  it("another agent's job says its tokens instead of percents", () => {
    expect(jobUsageLine(summary({ avg_session_pct: null, avg_weekly_pct: null, runs: 3 }))).toBe(
      "Usually 12 min · about 41k tokens (last 3 runs)"
    );
  });
  it("one run's row", () => {
    const line = jobRunLine(
      { started_at: at(9, 5), duration_s: 600, session_pct: 2, weekly_pct: 0.4, tokens: { total: 12500 }, session_reset: true, shared: true },
      NOW
    );
    expect(line).toBe("today 09:05 · 10 min · 2% of 5-hour (window reset) · 0.4% of week · 13k tokens · shared");
  });
  it("how often, and the shared note", () => {
    expect(perWeekText(7)).toBe("7 a week");
    expect(perWeekText(0.23)).toBe("about 1 a month");
    expect(perWeekText(0)).toBe("paused");
    expect(perWeekText(null)).toBe("");
    expect(sharedNote(summary({ shared_runs: 2 }))).toMatch(/^2 runs shared the limit/);
    expect(sharedNote(summary())).toBe("");
  });
  it("job keys match the server's", () => {
    expect(jobKey("template", " Nightly ")).toBe("template:nightly");
    expect(jobKey("route", "p_ABC")).toBe("route:p_abc");
    expect(byJobId({ jobs: [summary()] })["template:nightly"].name).toBe("Nightly");
  });
  it("the popover rows", () => {
    const rows = scheduledJobRows({
      jobs: [
        summary(),
        summary({ id: "route:p1", name: "Sweep", runs: 0, avg_weekly_pct: null, week_share_pct: null, runs_per_week: 5 }),
        summary({ id: "template:loose", name: "Loose", scheduled: false, runs: 0 }),
        summary({ id: "template:once", name: "Once", runs_per_week: null, week_share_pct: null }),
      ],
    });
    expect(rows).toEqual([
      ["Nightly", "7 a week", "0.6%", "4.2%"],
      ["Sweep", "5 a week", "no runs yet", ""],
      ["Once", "once", "0.6%", ""],
    ]);
  });
});

describe("rendered", () => {
  it("the line opens to its recent runs", () => {
    const html = renderToStaticMarkup(
      createElement(JobUsageLine, {
        summary: summary({ recent: [{ started_at: at(9), duration_s: 720, session_pct: 3, weekly_pct: 0.6 }] }),
        now: NOW,
      })
    );
    expect(html).toContain("<details");
    expect(html).toContain("Usually 12 min");
    expect(html).toContain("today 09:00 · 12 min · 3% of 5-hour · 0.6% of week");
  });
  it("before any run it says so, plainly", () => {
    const html = renderToStaticMarkup(createElement(JobUsageLine, { summary: summary({ runs: 0 }) }));
    expect(html).toContain("No runs measured yet");
    expect(html).not.toContain("<details");
  });
  it("the popover table, and nothing when there are no jobs", () => {
    const html = renderToStaticMarkup(createElement(ScheduledJobsTable, { list: { jobs: [summary()] } }));
    expect(html).toContain("Scheduled jobs");
    expect(html).toContain("4.2%");
    expect(renderToStaticMarkup(createElement(ScheduledJobsTable, { list: { jobs: [] } }))).toBe("");
  });
  it("a scheduled row carries its per-run share once usage has loaded", () => {
    const base = {
      templates: [{ name: "Nightly", prompt: "go", repo_path: "/r", schedule: { at: "21:00", days: "daily" as const } }],
      ui: TEMPLATES_UI_INIT,
      form: formFromTemplate(null),
      busy: false,
      loaded: true,
      onForm: () => {},
      dispatch: () => {},
      onSave: () => {},
      onDelete: () => {},
      now: NOW,
    };
    const without = renderToStaticMarkup(createElement(ScheduledTabView, base));
    expect(without).not.toContain("tpl-usage");
    expect(without).not.toContain("5-hour window");
    const withUsage = renderToStaticMarkup(
      createElement(ScheduledTabView, { ...base, jobUsage: { "template:nightly": summary() } })
    );
    // On the row, per run (SPEC §8.4.2); the whole line, with each run, in its fold.
    expect(withUsage).toContain('class="scd-cost"');
    expect(withUsage).toContain("About 3.2% of a 5-hour window per run");
    expect(withUsage).toContain("about 3.2% of the 5-hour window");
    const none = renderToStaticMarkup(createElement(ScheduledTabView, { ...base, jobUsage: {} }));
    expect(none).toContain("Its cost shows here once it has run");
  });
});
