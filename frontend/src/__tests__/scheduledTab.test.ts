/** Incoming › Scheduled (T-055, SPEC §8.4.2): a run a schedule started that
 * failed or did not start is a red row on top with its card's two answers in
 * the chosen word set, its Needs you card opens the tab on that row, the
 * lower bar's tab says "1 failed" with a red dot, each row says what one run
 * costs of a 5-hour window, the starred routes with no timer each offer
 * Schedule…, + Schedule a task opens New on "Schedule it instead…", and the
 * old Schedule window's links land here. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { FlightPlan } from "../lib/flights";
import type { OutboxResponse, OutboxWaiting } from "../api/types";
import TAB from "../components/work/ScheduledTab.tsx?raw";
import PAGE from "../components/work/IncomingTab.tsx?raw";
import DECISIONS from "../components/decisions/DecisionsView.tsx?raw";
import PANE from "../components/grid/PaneDecision.tsx?raw";
import RUNNING from "../components/routes/RunningList.tsx?raw";
import NEW_WINDOW from "../components/work/NewWorkWindow.tsx?raw";
import NEW_DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { TEMPLATES_UI_INIT, formFromTemplate } = await import("../components/dialogs/TemplatesDialog");
const S = await import("../components/work/ScheduledTab");
const { useUi } = await import("../state/store");
const { hashFor, parseHash } = await import("../lib/surfaceHash");
const { decisionCards } = await import("../lib/decisions");
const { cardFace, SCHEDULED_PLACE } = await import("../lib/cardFace");
const { buttonWords } = await import("../lib/buttonWords");
const { isScheduledRun } = await import("../lib/unattended");

const AT = 1_765_800_000;
const NOW = new Date(2026, 9, 14, 9, 0);

/** The Outbox row of a saved setup's scheduled run that failed. */
const failedRow = (over: Partial<OutboxWaiting> = {}, by = "schedule"): OutboxWaiting =>
  ({
    key: "unattended::template:nightly:" + AT,
    title: "",
    kind: "unattended",
    reason: "Couldn't start: Claude is logged out",
    since: AT,
    text: "Scheduled run of “nightly” didn't succeed",
    actions: ["run_now", "dismiss"],
    unattended: {
      key: "template:nightly:" + AT,
      name: "nightly",
      by,
      device: "",
      reason: { code: "signed_out", text: "Couldn't start: Claude is logged out", fix: "Log in, then Try again", retry: "", step: "", at: AT, device: "" },
      action: { kind: "run_template", template: "nightly" },
    },
    ...over,
  }) as unknown as OutboxWaiting;

const outbox = (...waiting: OutboxWaiting[]) => ({ groups: { waiting } }) as unknown as OutboxResponse;

const NIGHTLY = { name: "nightly", repo_path: "/home/me/app", prompt: "run the tests", schedule: { at: "07:30", days: "daily" as const } };

function view(over: Partial<Parameters<typeof S.ScheduledTabView>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(S.ScheduledTabView, {
      templates: [NIGHTLY],
      ui: TEMPLATES_UI_INIT,
      form: formFromTemplate(null),
      busy: false,
      loaded: true,
      onForm: () => {},
      dispatch: () => {},
      onSave: () => {},
      onDelete: () => {},
      now: NOW,
      runs: { runs: { nightly: { next_at: new Date(2026, 9, 15, 7, 30).getTime() / 1000 } }, runs_here: true, runs_on: "" },
      ...over,
    })
  );
}

describe("a run a schedule started that failed or did not start", () => {
  it("is read from the same Outbox row as its Needs you card and bell entry", () => {
    expect(isScheduledRun({ by: "schedule" })).toBe(true);
    expect(isScheduledRun({ by: "pipeline" })).toBe(false);
    expect(isScheduledRun(null)).toBe(false);
    const [f] = S.scheduledFailures(outbox(failedRow()));
    expect(f).toMatchObject({
      key: "template:nightly:" + AT,
      name: "nightly",
      template: "nightly",
      planId: "",
      missed: false,
      canRun: true,
      canLeave: true,
    });
    expect(f.line).toContain("Claude is logged out");
    // Only a schedule's runs: a pipeline's failed run is not on this tab.
    expect(S.scheduledFailures(outbox(failedRow({}, "pipeline")))).toEqual([]);
    expect(S.scheduledFailures(null)).toEqual([]);
    // A due time that passed with no run is "did not start".
    const missed = failedRow({
      unattended: { ...failedRow().unattended!, key: "missed:plan:p1", reason: { ...failedRow().unattended!.reason, code: "device_offline" }, action: { kind: "run_plan", plan_id: "p1" } },
    });
    expect(S.scheduledFailures(outbox(missed))[0]).toMatchObject({ missed: true, planId: "p1", template: "" });
  });

  it("its Needs you card offers Open in Incoming › Scheduled, which opens this tab on its row", () => {
    const [c] = decisionCards({ instances: [], waiting: [failedRow()] });
    expect(c.scheduledKey).toBe("template:nightly:" + AT);
    const face = cardFace(c, "friendly");
    const door = face.extras.find((x) => x.label === SCHEDULED_PLACE);
    expect(SCHEDULED_PLACE).toBe("Open in Incoming › Scheduled");
    expect(door?.run).toEqual({ do: "scheduled", key: "template:nightly:" + AT });
    // The card's own answers in the friendly set.
    expect(face.yes?.label).toBe("Try again");
    expect(face.no?.label).toBe("Leave it");
    // A run nothing scheduled keeps its card without the door.
    const [other] = decisionCards({ instances: [], waiting: [failedRow({}, "pipeline")] });
    expect(other.scheduledKey).toBeUndefined();
    expect(cardFace(other, "friendly").extras.some((x) => x.label === SCHEDULED_PLACE)).toBe(false);
    // Each place a card is pressed opens it the same way.
    for (const src of [DECISIONS, PANE, RUNNING]) expect(src).toContain("openScheduledRun(");
    S.openScheduledRun("template:nightly:" + AT);
    expect([useUi.getState().openDialog, useUi.getState().dialogTarget]).toEqual(["intake", "scheduled:run:template:nightly:" + AT]);
    expect(S.readScheduledTarget(useUi.getState().dialogTarget)).toEqual({ run: "template:nightly:" + AT, link: null });
    expect(hashFor("intake", useUi.getState().dialogTarget)).toBe("#incoming/scheduled");
    useUi.getState().closeDialog();
  });

  it("is a red row on top with the card's two answers, ringed when the card opened it", () => {
    const [f] = S.scheduledFailures(outbox(failedRow()));
    const other = { name: "docs", repo_path: "/r", prompt: "x", schedule: { at: "06:00", days: "daily" as const } };
    const html = view({
      templates: [other, NIGHTLY],
      failures: [f],
      words: buttonWords("scheduled_failure", "friendly"),
      ring: f.key,
    });
    const list = html.slice(html.indexOf('id="schedule-list"'));
    // First on the list, though docs starts sooner.
    expect(list.indexOf('data-name="nightly"')).toBeLessThan(list.indexOf('data-name="docs"'));
    const row = list.slice(list.indexOf('data-name="nightly"') - 80, list.indexOf('data-name="docs"'));
    expect(row).toContain('class="scd-row is-failed is-cur"');
    expect(row).toContain('data-run="' + f.key + '"');
    expect(row).toContain('data-icon="st-failed"');
    expect(row).toMatch(/class="scd-last is-failed">[\s\S]*?Couldn&#x27;t start: Claude is logged out/);
    // Said once: the schedule line beside it says "last run failed".
    expect(row).not.toContain("Last run failed:");
    expect(row).toMatch(/class="[^"]*scd-leave"[^>]*>Leave it</);
    expect(row).toMatch(/class="[^"]*scd-again"[^>]*>Try again</);
    // Every word set: the card's words.
    expect(view({ failures: [f], words: buttonWords("scheduled_failure", "plain") })).toContain(">Run it again<");
    // No row of its own: it still shows, on top.
    const loose = S.scheduledFailures(outbox(failedRow({ unattended: { ...failedRow().unattended!, name: "gone", action: { kind: "schedule" } } })));
    const alone = view({ templates: [], failures: loose, words: buttonWords("scheduled_failure", "friendly") });
    expect(alone).toContain("gone");
    expect(alone).toContain(">Try again<");
  });

  it("Try again and Leave it send the card's own answers, which clear the card and the bell", () => {
    // The same POST as the card (/api/unattended/{key}/run|dismiss); the
    // server's run.unattended_cleared takes the card and the bell row away.
    expect(TAB).toContain('onTryAgain={(f) => answer(f, "run_now")}');
    expect(TAB).toContain('onLeave={(f) => answer(f, "dismiss")}');
    expect(TAB).toContain('void doWaitAction(key, f.w, "", "")');
    expect(TAB).toContain('words={buttonWords("scheduled_failure", set)}');
  });

  it("the lower bar's Scheduled tab: a red dot and 1 failed", () => {
    expect(S.failedWords(0)).toBe("");
    expect(S.failedWords(1)).toBe("1 failed");
    expect(S.failedWords(3)).toBe("3 failed");
    expect(PAGE).toContain('{t.key === "scheduled" && <ScheduledFailedMark />}');
    expect(TAB).toContain('<span className="scd-dot" aria-hidden="true" />');
  });
});

describe("each row", () => {
  const usage = (over: Record<string, unknown> = {}) =>
    ({ key: "template:nightly", kind: "template", name: "nightly", runs: 4, avg_session_pct: 3, avg_tokens: 120000, last: null, ...over }) as never;

  it("says its per-run share of the 5-hour window", () => {
    expect(S.perRunWords(usage())).toBe("About 3% of a 5-hour window per run");
    // Another agent's job (no window): its tokens.
    expect(S.perRunWords(usage({ avg_session_pct: null }))).toBe("About 120k tokens per run");
    expect(S.perRunWords(usage({ runs: 0 }))).toBe("Its cost shows here once it has run");
    expect(S.perRunWords(null)).toBe("Its cost shows here once it has run");
    const html = view({ jobUsage: { "template:nightly": usage() } });
    expect(html).toMatch(/class="scd-cost"[^>]*>About 3% of a 5-hour window per run</);
  });

  it("name · cadence + next · last result · Run now ▾", () => {
    const html = view({
      runs: { runs: { nightly: { next_at: new Date(2026, 9, 15, 7, 30).getTime() / 1000, last_at: new Date(2026, 9, 14, 7, 30).getTime() / 1000 } }, runs_here: true, runs_on: "" },
    });
    const row = html.slice(html.indexOf('data-name="nightly"'));
    expect(row).toContain("nightly");
    expect(row).toContain('<span class="scd-when">Every day at 07:30 · next tomorrow 07:30</span>');
    expect(row).toContain("Ran today 07:30");
    expect(row).toContain(">Run now<");
    expect(row).toContain('aria-label="More for “nightly”"');
  });

  it("Run now ▾: Edit schedule… · Skip next · Pause · Edit… · Delete…", () => {
    const acts = { onSchedule() {}, onSkip() {}, onPause() {}, onEdit() {}, onDelete() {}, busy: false };
    const labels = S.timerMenu(NIGHTLY, { next_at: new Date(2026, 9, 15, 7, 30).getTime() / 1000 }, acts, NOW).flatMap((e) =>
      e.kind === "group" ? ["—"] : [e.label]
    );
    expect(labels).toEqual(["Edit schedule…", "Skip next", "Pause", "Edit…", "—", "Delete…"]);
  });

  it("Run now ▾: Skip when usage is over 80% — off by default, a check when on (T-187)", () => {
    const set: number[] = [];
    const acts = { onSchedule() {}, onSkip() {}, onPause() {}, onUsageSkip: (n: number) => set.push(n), onEdit() {}, onDelete() {}, busy: false };
    const info = { next_at: new Date(2026, 9, 15, 7, 30).getTime() / 1000 };
    const item = (t: Parameters<typeof S.timerMenu>[0]) => S.timerMenu(t, info, acts, NOW).find((e) => e.kind !== "group" && e.id === "usage-skip");
    const off = item(NIGHTLY);
    expect(off && off.kind !== "group" && off.label).toBe("Skip when usage is over 80%");
    expect(off && off.kind !== "group" && off.checked).toBe(false);
    if (off && off.kind !== "group") off.onSelect?.();
    const on = item({ ...NIGHTLY, schedule: { ...NIGHTLY.schedule, usage_skip: 90 } });
    expect(on && on.kind !== "group" && on.label).toBe("Skip when usage is over 90%");
    expect(on && on.kind !== "group" && on.checked).toBe(true);
    if (on && on.kind !== "group") on.onSelect?.();
    expect(set).toEqual([80, 0]);
    const labels = S.timerMenu(NIGHTLY, info, acts, NOW).flatMap((e) => (e.kind === "group" ? ["—"] : [e.label]));
    expect(labels).toEqual(["Edit schedule…", "Skip next", "Pause", "Skip when usage is over 80%", "Edit…", "—", "Delete…"]);
  });

  it("a run skipped over usage reads as a skip with its time, never a failure", () => {
    const at = new Date(2026, 9, 14, 3, 0).getTime() / 1000;
    const info = {
      last_skip: "Work is at its limit",
      last_skip_at: at,
      health: { state: "skipped" as const, at, text: "Skipped: Work is at its limit", missed: 0 },
      history: [{ at, trigger: "schedule" as const, skipped: "Work is at its limit", reason: "skipped_usage" }],
    };
    expect(S.lastResult(info, NOW)).toEqual({ tone: "muted", text: "Skipped today 03:00: Work is at its limit" });
  });

  it("lastResult says how the last run went in a few words", () => {
    expect(S.lastResult({}, NOW)).toEqual({ tone: "muted", text: "Not run yet" });
    expect(S.lastResult({ last_error: "repo moved", last_status: "failed" }, NOW).tone).toBe("failed");
    expect(S.lastResult({ last_at: new Date(2026, 9, 14, 7, 30).getTime() / 1000 }, NOW)).toEqual({ tone: "ok", text: "Ran today 07:30" });
  });
});

describe("saved routes with no timer", () => {
  const route = (over: Partial<FlightPlan>): FlightPlan =>
    ({
      id: "p",
      name: "P",
      description: "",
      builtin: false,
      trigger: { kind: "manual", schedule: null, paused: false },
      session: { repo_path: "/home/me/app", program: "claude", model: "", in_place: false },
      steps: [{ id: "s1", kind: "agent", title: "Work", config: {}, on_fail: "halt" }],
      updated: 0,
      ...over,
    }) as FlightPlan;

  it("lists the starred routes with no schedule, each with Schedule… to its Starts row", () => {
    const html = view({
      flyways: [route({ id: "p_star", name: "Ship it", starred: true } as never), route({ id: "p_plain", name: "Not starred" })],
    });
    const sec = html.slice(html.indexOf('id="schedule-routes"'));
    expect(sec).toContain("Saved routes with no timer");
    expect(sec).toContain("Ship it");
    expect(sec).toContain(">Schedule…<");
    expect(html).not.toContain("Not starred");
    expect(view({ flyways: [route({ id: "p_plain" })] })).not.toContain('id="schedule-routes"');
    expect(TAB).toContain("onEditPlan");
  });
});

describe("the seeded Nightly chores on a fresh install (judge 9, finding 2)", () => {
  const nightly = (over: Partial<FlightPlan> = {}): FlightPlan =>
    ({
      id: "builtin:nightly",
      name: "Nightly chores",
      description: "Every night at 03:00: update the dependencies, run the tests, open a PR.",
      builtin: true,
      trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: true },
      session: { repo_path: "", program: "", model: "", in_place: false },
      steps: [{ id: "s1", kind: "agent", title: "Agent updates deps", config: {}, on_fail: "halt" }],
      updated: 0,
      ...over,
    }) as FlightPlan;

  it("is an example under Not scheduled: 'Example · off', Set it up, no warning, no count", async () => {
    const { isExampleRoute } = await import("../lib/flights");
    const { scheduledCount } = await import("../components/intake/ScheduledTemplates");
    const { scheduleEntries } = await import("../components/dialogs/TemplatesDialog");
    expect(isExampleRoute(nightly())).toBe(true);
    const html = view({ templates: [], runs: { runs: {}, runs_here: true, runs_on: "" }, flyways: [nightly()] });
    const timer = html.slice(html.indexOf('id="schedule-scheduled"'), html.indexOf('id="schedule-saved"'));
    expect(timer).not.toContain("Nightly chores");
    expect(timer).not.toContain("scd-count");
    expect(timer).toContain("Nothing starts on a timer yet");
    const not = html.slice(html.indexOf('id="schedule-saved"'));
    expect(not).toContain("Nightly chores");
    expect(not).toContain("Example · off");
    expect(not).toContain(">Set it up<");
    expect(not).not.toContain("scd-count");
    expect(html).not.toContain("needs a folder");
    expect(html).not.toMatch(/\d scheduled</);
    expect(scheduledCount([], [nightly()])).toBe(0);
    expect(scheduleEntries([], { runs: {} }, [nightly()])).toEqual([]);
    expect(PAGE).toContain("timedRouteCount(useFlightPlans().data)");
  });

  it("once it has a folder or is switched on it is the person's, counted like any route", async () => {
    const { isExampleRoute } = await import("../lib/flights");
    const { scheduledCount } = await import("../components/intake/ScheduledTemplates");
    const on = nightly({ trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: false } } as never);
    const placed = nightly({ session: { repo_path: "/home/me/app", program: "", model: "", in_place: false } });
    for (const f of [on, placed]) {
      expect(isExampleRoute(f)).toBe(false);
      expect(scheduledCount([], [f])).toBe(1);
    }
    // switched on with no folder: its warning stays
    expect(view({ templates: [], flyways: [on] })).toContain("This one needs a folder of its own to run.");
  });

  it("a route of the person's own without a folder keeps its warning", async () => {
    const own = nightly({ id: "p_mine", name: "My nightly", builtin: false });
    const html = view({ templates: [], flyways: [own] });
    expect(html.slice(html.indexOf('id="schedule-scheduled"'))).toContain("My nightly");
    expect(html).toContain("This one needs a folder of its own to run.");
    expect(html).not.toContain("Example · off");
  });
});

describe("+ Schedule a task, and the old Schedule window's doors", () => {
  it("+ Schedule a task opens Home's field with Schedule it instead… open under it", async () => {
    expect(view()).toMatch(/id="schedule-task"[^>]*>[\s\S]*?Schedule a task</);
    const H = await import("../components/home/homeOpen");
    useUi.getState().openDialogFor("intake", "scheduled");
    S.scheduleATask();
    expect(useUi.getState().openDialog).toBeNull();
    expect(H.takeHomeNew()).toEqual({ keep: "schedule" });
    // The old window's own schedule-first door stays while New's first page does.
    expect(NEW_DIALOG).toContain('s.openDialog === "new-session" && s.dialogTarget === "schedule"');
    expect(NEW_WINDOW).toContain("useState<ScheduleFields | null>(p.scheduleFirst ? defaultSchedule() : null)");
  });

  it("#schedule and #new/scheduled land on Incoming › Scheduled; the window is gone", () => {
    expect(parseHash("#new/scheduled")).toEqual({ name: "intake", target: "scheduled" });
    useUi.getState().openDialogFor("schedule");
    expect([useUi.getState().openDialog, useUi.getState().dialogTarget]).toEqual(["intake", "scheduled"]);
    expect(hashFor("intake", "scheduled")).toBe("#incoming/scheduled");
    useUi.getState().openDialogFor("templates", "schedule:nightly");
    expect(useUi.getState().dialogTarget).toBe("scheduled:schedule:nightly");
    expect(S.readScheduledTarget("scheduled:schedule:nightly")).toEqual({ run: "", link: "schedule:nightly" });
    useUi.getState().closeDialog();
    expect(NEW_DIALOG).not.toContain("<TemplatesDialog");
    expect(PAGE).not.toContain("TemplatesDialog");
  });

  it("no lazy chunk of its own", () => {
    for (const src of [TAB, PAGE]) {
      expect(src).not.toMatch(/React\.lazy|\blazy\(/);
      expect(src).not.toMatch(/\bimport\(\s*["'.]/);
    }
  });
});

describe("every scheduled row shows its project (judge 10 newcomer 2)", () => {
  it("a task the top box scheduled says where it runs, on its row", () => {
    // As the scratch app's session_templates.json holds a Dispatch schedule.
    const bump = { name: "bump-dependencies-acme-web", prompt: "Bump the dependencies in acme-web", repo_path: "/scratch/repos/acme-web", schedule: { once: "2026-10-15T09:00" } };
    const html = view({ templates: [bump, NIGHTLY] });
    expect(html).toContain('<span class="scd-kind scd-in" title="/scratch/repos/acme-web">in acme-web</span>');
    expect(html).toContain('<span class="scd-kind scd-in" title="/home/me/app">in app</span>');
  });
});
