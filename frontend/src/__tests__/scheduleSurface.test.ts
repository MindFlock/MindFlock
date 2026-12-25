/** Schedule, now Incoming › Scheduled (T-055): the doors (⋯ More with a
 * red count only for scheduled runs that FAILED, Alt+S), the old "schedule"
 * and "templates" names landing on the tab, and the tab's sections — on a
 * timer (each row's Run now ▾: Edit schedule… / Skip next / Pause), then the
 * saved setups with no timer — plus the pure helpers behind them. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import TOPBAR from "../components/TopBar.tsx?raw";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import INDEX_CSS from "../styles/index.css?raw";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { useUi } = await import("../state/store");
const { KEYMAP } = await import("../lib/keymap");
const { failingSchedules, inLabel, nextUp, withScheduleFlags } = await import("../lib/templates");
const { TEMPLATES_UI_INIT, formFromTemplate, scheduledOrder, templateBody } = await import(
  "../components/dialogs/TemplatesDialog"
);
const { ScheduledTabView, timerMenu } = await import("../components/work/ScheduledTab");

const NOW = new Date(2026, 9, 14, 9, 0);
const at = (h: number, m = 0, dayOffset = 0) => new Date(2026, 9, 14 + dayOffset, h, m).getTime() / 1000;

const T = [
  { name: "loose", repo_path: "/r", prompt: "just do it" },
  { name: "nightly", repo_path: "/r", prompt: "deps", schedule: { at: "21:00", days: "daily" as const } },
  { name: "standup", repo_path: "/r", prompt: "notes", schedule: { at: "11:00", days: "weekdays" as const } },
  { name: "held", repo_path: "/r", prompt: "x", schedule: { at: "08:00", days: "daily" as const, paused: true } },
];
const RUNS = {
  runs: {
    nightly: { next_at: at(21), last_error: "repo moved" },
    standup: { next_at: at(11), skipping_at: at(11) },
    held: { paused: true },
  },
  runs_here: true,
  runs_on: "",
};

function view(over: Partial<Parameters<typeof ScheduledTabView>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(ScheduledTabView, {
      templates: T,
      runs: RUNS,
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

describe("where Schedule opens from (T-019)", () => {
  it("no upper-bar button (SPEC §5.1); until Incoming › Scheduled holds it, a ⋯ More row says how many scheduled runs failed", () => {
    expect(TOPBAR).not.toContain('id="schedule-btn"');
    expect(TOPBAR).not.toContain('id="flights-btn"');
    expect(TOPBAR).toContain('...row("schedule", "Schedule", "schedule", "schedule", a.schedule),');
    expect(TOPBAR).toContain('detail: failed > 0 ? failed + " failed" : undefined,');
    expect(TOPBAR).toContain("schedFailing: failingSchedules(sched.templates, sched.status).length,");
    expect(TOPBAR).toContain('schedule: () => openDialogFor("schedule"),');
  });

  it("opens on Alt+S (Incoming › Scheduled, SPEC §8.4.2), guarded like Alt+I / Alt+V, and nothing else takes Alt+S", () => {
    const e = KEYMAP.find((k) => k.id === "schedule");
    expect(e).toMatchObject({ key: "s", alt: true });
    expect(e?.help?.[1]).toBe("Alt+S");
    expect(typeof e?.when).toBe("function");
    expect(KEYMAP.filter((k) => k.alt === true && !k.mod && String(k.key).toLowerCase() === "s").length).toBe(1);
    useUi.getState().closeDialog();
    e?.run({} as KeyboardEvent);
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("scheduled");
    useUi.getState().closeDialog();
  });
});

describe("the old name still lands", () => {
  it('openDialogFor("schedule" | "templates") opens Incoming › Scheduled, keeping the target', () => {
    useUi.getState().openDialogFor("templates", "new");
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("scheduled:new");
    useUi.getState().openDialogFor("schedule");
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("scheduled");
    useUi.getState().closeDialog();
  });

  it("the palette has Schedule… (on the short menu); \"templates\" finds it — one name, no second row", () => {
    expect(PALETTE).toContain('label: "Schedule…"');
    expect(PALETTE).toContain("top: TOP.schedule");
    expect(PALETTE).toContain('keywords: "templates template cron recurring nightly timer daily weekly scheduled routes chains stops"');
    expect(PALETTE).not.toContain('label: "Templates…"');
    expect(PALETTE).not.toContain('openDialogFor("templates"');
  });

  it("has no tour of its own (SPEC §10.3), and its stylesheet is wired", () => {
    const tours = import.meta.glob("../lib/tours/*.ts");
    expect(Object.keys(tours).sort()).toEqual(["../lib/tours/index.ts", "../lib/tours/welcome.ts"]);
    expect(INDEX_CSS).toContain('@import "../components/dialogs/ScheduleDialog.css" layer(components);');
  });
});

describe("the tab", () => {
  const row = (html: string, n: string) => {
    const i = html.indexOf('data-name="' + n + '"');
    const j = html.indexOf('data-name="', i + 1);
    return html.slice(i, j < 0 ? undefined : j);
  };
  const labels = (t: (typeof T)[number]) =>
    timerMenu(t, (RUNS.runs as Record<string, object>)[t.name] || {}, { onSchedule() {}, onSkip() {}, onPause() {}, onEdit() {}, onDelete() {}, busy: false }, NOW)
      .filter((e) => "label" in e)
      .map((e) => ("label" in e ? e.label : ""));

  it("is Incoming's page: On a timer, then Not scheduled", () => {
    const html = view();
    expect(html).toContain('id="incoming-title"');
    expect(html).toContain("3 on a timer");
    const sched = html.indexOf('id="schedule-scheduled"');
    const saved = html.indexOf('id="schedule-saved"');
    expect(sched > 0 && sched < saved).toBe(true);
    // On a timer: soonest first, paused last; the one with no timer is below.
    const order = ["standup", "nightly", "held", "loose"].map((n) => html.indexOf('data-name="' + n + '"'));
    expect(order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1]))).toBe(true);
    expect(html.slice(saved)).toContain("Not scheduled");
    expect(html.slice(saved)).toContain("Run now, or schedule one");
  });

  it("a row says its schedule and its last result; Run now ▾ has Edit schedule…, Skip next, Pause, Edit…, Delete…", () => {
    const html = view();
    expect(labels(T[1])).toEqual(["Edit schedule…", "Skip next", "Pause", "Edit…", "Delete…"]);
    expect(row(html, "nightly")).toContain("repo moved");
    expect(row(html, "nightly")).toContain('data-icon="st-failed"');
    expect(html).toContain('class="scd-row is-paused" data-name="held"');
    expect(labels(T[2])).toContain("Undo skip");
    // The skip rides THE schedule line: "… · next … (today skipped)"
    expect(row(html, "standup")).toMatch(/class="scd-when">Weekdays at 11:00[^<]* · next [^<]*\(today skipped\)</);
    expect(labels(T[3])).toContain("Resume");
    expect(labels(T[3])).not.toContain("Skip next");
    expect(row(html, "held")).toContain(">Paused<");
    for (const n of ["nightly", "standup", "held", "loose"]) {
      expect(row(html, n)).toContain(">Run now<");
      expect(row(html, n)).toContain('aria-label="More for “' + n + '”"');
    }
  });

  it("says when another device fires the schedules", () => {
    const html = view({ runs: { ...RUNS, runs_here: false, runs_on: "mac-mini" } });
    expect(html).toContain("Schedules start on <strong>mac-mini</strong>");
  });

  it("with only setups that have no timer, On a timer says how to get one", () => {
    const html = view({ templates: [T[0]], runs: { runs: {}, runs_here: true, runs_on: "" } });
    expect(html).toContain("Nothing starts on a timer yet");
  });
});
describe("helpers", () => {
  it("failingSchedules counts scheduled, unpaused templates whose last run failed", () => {
    const runs = { runs: { nightly: { last_error: "x" }, loose: { last_error: "y" }, held: { last_error: "z" } } };
    expect(failingSchedules(T, runs)).toEqual(["nightly"]);
    expect(failingSchedules(T, { runs: {} })).toEqual([]);
  });

  it("nextUp skips paused ones and picks the soonest", () => {
    expect(nextUp(T, RUNS)).toEqual({ name: "standup", at: at(11) });
    expect(nextUp([T[0]], RUNS)).toBeNull();
  });

  it("inLabel says how far off, briefly", () => {
    expect(inLabel(at(9, 5), NOW)).toBe("in 5 min");
    expect(inLabel(at(11), NOW)).toBe("in 2h");
    expect(inLabel(at(11, 30), NOW)).toBe("in 2h 30m");
    expect(inLabel(at(21), NOW)).toBe("in 12h");
    expect(inLabel(at(9, 0, 3), NOW)).toBe("in 3 days");
    expect(inLabel(at(8), NOW)).toBe("now");
  });

  it("withScheduleFlags flips one switch and drops what's off or past", () => {
    const now = at(9);
    expect(withScheduleFlags(T[1], { paused: true }, now).schedule).toEqual({ at: "21:00", days: "daily", paused: true });
    expect(withScheduleFlags(T[3], { paused: false }, now).schedule).toEqual({ at: "08:00", days: "daily" });
    expect(withScheduleFlags(T[1], { skip_until: at(21) }, now).schedule?.skip_until).toBe(at(21));
    expect(withScheduleFlags(T[1], { skip_until: at(8) }, now).schedule).toEqual({ at: "21:00", days: "daily" });
  });

  it("an edit keeps Pause, and keeps Skip next only for the same cadence", () => {
    const later = Date.now() / 1000 + 3600;
    const t = { ...T[1], schedule: { at: "21:00", days: "daily" as const, paused: true, skip_until: later } };
    const f = formFromTemplate(t);
    const same = templateBody(f);
    expect("body" in same && same.body.schedule).toEqual({ at: "21:00", days: "daily", paused: true, skip_until: later });
    const moved = templateBody({ ...f, at: "22:00" });
    expect("body" in moved && moved.body.schedule).toEqual({ at: "22:00", days: "daily", paused: true });
  });

  it("scheduledOrder: soonest first, no next run after, paused last", () => {
    const list = scheduledOrder(T, { runs: { nightly: { next_at: at(21) }, standup: {} } });
    expect(list.map((t) => t.name)).toEqual(["nightly", "standup", "held"]);
  });
});
