/** "Schedule a session…" from the palette, and scheduled templates listed in
 * Intake → Auto-start (what starts on its own). */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import { scheduledCount, scheduledLineText, scheduledRows } from "../components/intake/ScheduledTemplates";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import TEMPLATES_DIALOG from "../components/dialogs/TemplatesDialog.tsx?raw";
import QUEUE from "../components/intake/QueueTab.tsx?raw";
import SCHEDULED from "../components/intake/ScheduledTemplates.tsx?raw";

const NOW = new Date(2026, 9, 14, 9, 0);
const at = (h: number, m = 0, dayOffset = 0) =>
  new Date(2026, 9, 14 + dayOffset, h, m).getTime() / 1000;

describe("scheduledRows", () => {
  const list = [
    { name: "Nightly deps", repo_path: "/r", schedule: { at: "21:00", days: "daily" as const } },
    { name: "One-off", repo_path: "/r", prompt: "x" },
    { name: "Standup notes", schedule: { at: "08:30", days: "weekdays" as const } },
  ];

  it("lists only templates with a schedule: name · when · next run", () => {
    const rows = scheduledRows(
      list,
      { runs: { "nightly deps": { next_at: at(21) }, "standup notes": { next_at: at(8, 30, 1) } }, runs_here: true, runs_on: "" },
      NOW
    );
    // Each row also carries THE schedule line (templateScheduleLine).
    expect(rows.map((r) => r.line)).toEqual(["Every day at 21:00 · next today 21:00", "Weekdays at 08:30 · next tomorrow 08:30"]);
    expect(rows.map(({ line: _line, ...r }) => r)).toEqual([
      { name: "Nightly deps", when: "Every day at 21:00", next: "next today 21:00", problem: "" },
      {
        name: "Standup notes",
        when: "Weekdays at 08:30",
        next: "next tomorrow 08:30",
        problem: "Pick a folder for this template first",
      },
    ]);
  });

  it("lists a cron schedule too, in the server's words, and says paused", () => {
    const rows = scheduledRows(
      [
        { name: "Watch", repo_path: "/r", prompt: "p", schedule: { cron: "*/30 * * * *" } },
        { name: "Held", repo_path: "/r", prompt: "p", schedule: { at: "09:00", days: "daily", paused: true } },
      ],
      { runs: { watch: { schedule_label: "Every 30 minutes", next_at: at(9, 30) } }, runs_here: true, runs_on: "" },
      NOW
    );
    expect(rows.map((r) => [r.name, r.when, r.next])).toEqual([
      ["Watch", "Every 30 minutes", "next today 09:30"],
      ["Held", "Every day at 09:00", "paused"],
    ]);
  });

  it("lists a one-off, and says it ran once it has", () => {
    const once = { name: "Release notes", repo_path: "/r", prompt: "p", schedule: { once: "2026-10-28T21:00" } };
    const ahead = scheduledRows([once], { runs: { "release notes": { next_at: at(21, 0, 14), tz: "EDT" } }, runs_here: true, runs_on: "" }, NOW);
    expect(ahead.map((r) => [r.when, r.next])).toEqual([["Once on Wed 28 Oct at 21:00 EDT", "next Oct 28 21:00"]]);
    const spent = scheduledRows(
      [once],
      { runs: { "release notes": { schedule_label: "Ran once on Wed 28 Oct at 21:00", next_at: null, once_done: "ran" } }, runs_here: true, runs_on: "" },
      NOW
    );
    expect(spent.map((r) => [r.when, r.next, r.line])).toEqual([["Ran once on Wed 28 Oct at 21:00", "", "Ran once on Wed 28 Oct at 21:00"]]);
  });

  it("says which device fires them when it isn't this one", () => {
    const rows = scheduledRows(list, { runs: {}, runs_here: false, runs_on: "mac-mini" }, NOW);
    expect(rows[0].next).toBe("starts on mac-mini");
  });
});

describe("wiring", () => {
  it("Auto-start ends on ONE line — \"N scheduled — Open Schedule ›\" — not a second list", () => {
    expect(QUEUE).toContain("{!filter.active && <ScheduledTemplates />}");
    expect(SCHEDULED).toContain('<span className="ik-queue-kind">{scheduledLineText(n)}</span>');
    expect(SCHEDULED).not.toContain("Scheduled templates</span>");
    expect(SCHEDULED).not.toContain("runTemplateNow");
    expect(SCHEDULED).not.toContain("rows.map(");
    // Its link goes to Schedule, the surface's name on the top bar.
    expect(SCHEDULED).toContain('openDialogFor("schedule")');
    expect(SCHEDULED).toContain("Open Schedule ›");
  });

  it("the count is everything Schedule lists on a timer: scheduled templates + saved stops with a time", () => {
    const plans = [
      { trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: true } },
      { trigger: { kind: "schedule", schedule: null, paused: false } },
      { trigger: { kind: "manual", schedule: null, paused: false } },
    ] as never;
    const tpls = [
      { name: "Nightly deps", repo_path: "/r", schedule: { at: "21:00", days: "daily" as const } },
      { name: "One-off", repo_path: "/r", prompt: "x" },
    ];
    expect(scheduledCount(tpls, plans)).toBe(2);
    expect(scheduledCount([], null)).toBe(0);
    expect(scheduledLineText(0)).toBe("Nothing on a timer yet");
    expect(scheduledLineText(3)).toBe("3 scheduled");
  });

  it("the palette's Schedule a task… opens a new schedule's form", () => {
    // SPEC §17.4: no "template" in the UI; the door is unchanged.
    expect(PALETTE).toContain('label: "Schedule a task…"');
    expect(PALETTE).toContain('hint: "daily, weekdays, once or cron"');
    expect(PALETTE).toContain('ui.openDialogFor("schedule", "schedule")');
    // "schedule" = a new template; New's ⏰ on a chip names one (lib/templates'
    // readTemplatesTarget, pinned in newSessionDraft.test.ts).
    // The store sends it to Incoming › Scheduled as "scheduled:schedule"
    // (flatTopBar.test.ts); the tab hands useSchedule the part after it.
    expect(TEMPLATES_DIALOG).toContain("const want = readTemplatesTarget(target).schedule;");
    expect(TEMPLATES_DIALOG).toMatch(/setScheduleFocus\(true\);\s*dispatch\(want \? \{ t: "schedule", name: want \} : \{ t: "new" \}\);/);
  });
});
