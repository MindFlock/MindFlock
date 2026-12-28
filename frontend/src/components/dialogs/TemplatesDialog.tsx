/** The schedule's state, shared by Incoming › Scheduled
 * (components/work/ScheduledTab, SPEC §8.4.2), and the ONE list of saved
 * New-session setups (server-side, `/api/templates`, synced between devices)
 * it starts from. It was the Schedule window (the Templates dialog before
 * that); the window retired in T-055 and every door that opened it
 * (`openDialogFor("schedule" | "templates", target)`, `#schedule`,
 * `#templates`, Alt+S) lands on the tab (state/store.ts).
 *
 * What is here:
 *
 *  - the pure helpers every schedule surface reads: a scheduled setup's
 *    cadence, next and last lines, the list's order (soonest first, paused
 *    last), the saved routes on a timer read as setups (planAsTemplate), the
 *    one list (scheduleEntries), Skip next on a route (planWithSkip);
 *  - the editor's state machine, a pure reducer (templatesReducer): which
 *    setup's editor or compact schedule row is open, the delete question,
 *    "Discard changes?";
 *  - `useSchedule`, the hook the tab draws from: the lists from the server,
 *    and every verb — **Run now** (a fresh session, its task already sent —
 *    lib/templateRun; a refusal is the server's own sentence, never
 *    "Started…"; a saved route with no repository asks for a folder first),
 *    **Edit** (the whole form), **Edit schedule…** (a setup's compact row:
 *    days, a 24-hour time, a date or a cron, with the next runs the server
 *    previews as you type; a route's Starts row on Routes › Saved), **Skip
 *    next** / **Pause** (schedule.skip_until / schedule.paused, or the
 *    route's trigger), **Delete** (asked first; a built-in route has none:
 *    the server would only reset it).
 *
 * Every question is asked in the page (ui/Confirm, an inline row), never a
 * browser dialog: Electron has no window.confirm/prompt/alert. */

import { useEffect, useReducer, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { errMsg } from "../../lib/format";
import {
  TEMPLATES_CHANGED,
  cadenceText,
  cronOf,
  cronPreview,
  onceOf,
  deleteTemplate,
  fastTrackNeedsGitHub,
  hasSchedule,
  ensureTemplates,
  inLabel,
  nextUp,
  withScheduleFlags,
  readTemplatesTarget,
  runProblem,
  saveTemplate,
  templateRefusal,
  templateRunsNow,
  templateScheduleLine,
  templatesNow,
  whenLabel,
  type CronPreview,
  type Template,
  type TemplateAutopilot,
  type TemplateRunEntry,
  type TemplateRunInfo,
  type TemplateRunsStatus,
} from "../../lib/templates";
import { runTemplateNow } from "../../lib/templateRun";
import { byJobId, fetchJobUsage, type JobUsageSummary } from "../../lib/jobUsage";
import { selectSession } from "../../lib/sessionActions";
import { LANE_LABEL } from "../../lib/autopilot";
import { api } from "../../api/client";
import type { FleetStatus } from "../../api/types";
import { useConfig, useFlightPlans, useGithubConnected, useInstances } from "../../state/queries";
import { isExampleRoute, scheduleOfWhen, whenFormOf, type FlightPlan, type FlightSchedule, type WhenForm } from "../../lib/flights";
import { deletePlan, savePlan, takeOff } from "../../lib/flightsApi";
import { openRoutes } from "../routes/RoutesPage";
import { focusStartsOf } from "../routes/RouteStarts";
import { leafName, type InstalledMap, type RepoSuggestion } from "./newSession";
import {
  defaultFolder,
  formFromTemplate,
  templateBody,
  type TemplateForm,
  type WhenFields,
} from "./TemplateEditor";

// The editor's form and its helpers live with the editor; the dialog's tests
// (and anything else) keep importing them from here.
export { cronPreviewLine, formFromTemplate, templateBody, type TemplateForm } from "./TemplateEditor";

/** This browser's zone abbreviation ("EDT") — the stand-in for the
 * server's until a scheduled template's run row names it. */
function localZone(): string {
  try {
    const parts = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" }).formatToParts(new Date());
    return parts.find((x) => x.type === "timeZoneName")?.value || "";
  } catch {
    return "";
  }
}

/** The dialog's UI state: which card is open for editing ("" = the + New
 * form, null = none), whether that is the whole form or just its schedule
 * (a card's Schedule… / Change schedule), and which card is asking
 * "delete?". One at a time — opening an editor closes the question and the
 * other way round, so the card never shows two things the next click could
 * mean. */
export interface TemplatesUiState {
  editing: string | null;
  /** The editor is the compact schedule-only row, not the whole form. */
  scheduleOnly?: boolean;
  /** "Add one" opened the form: Folder takes the caret and a highlight. */
  focus?: "folder" | "";
  confirming: string | null;
  error: string;
  /** Why the server refused ("agent_missing" / "github_required" / …). */
  reason?: string;
  /** The open editor has unsaved changes and something asked to leave it:
   * the "Discard changes?" row is up, and `then` is what Discard goes on to
   * do ("close" = close the dialog). */
  discarding?: { then: TemplatesUiAction | "close" };
}

export type TemplatesUiAction =
  | { t: "edit"; name: string; focus?: "folder" }
  | { t: "schedule"; name: string }
  | { t: "new" }
  | { t: "ask-delete"; name: string }
  | { t: "cancel" }
  /** Escape on an open editor: Cancel, but asked first when it has changes. */
  | { t: "dismiss" }
  | { t: "ask-discard"; then: TemplatesUiAction | "close" }
  | { t: "keep-editing" }
  | { t: "saved" }
  | { t: "deleted" }
  | { t: "error"; message: string; reason?: string };

export const TEMPLATES_UI_INIT: TemplatesUiState = { editing: null, confirming: null, error: "" };

export function templatesReducer(s: TemplatesUiState, a: TemplatesUiAction): TemplatesUiState {
  switch (a.t) {
    case "edit":
      return { editing: a.name, confirming: null, error: "", focus: a.focus };
    case "schedule":
      // A NEW template's schedule (the palette's "New scheduled template…")
      // is the whole form: it has no name or folder yet.
      return { editing: a.name, confirming: null, error: "", scheduleOnly: a.name ? true : undefined };
    case "new":
      return { editing: "", confirming: null, error: "" };
    case "ask-delete":
      return { editing: null, confirming: a.name, error: "" };
    case "cancel":
    case "dismiss":
    case "saved":
    case "deleted":
      return { editing: null, confirming: null, error: "" };
    case "ask-discard":
      return { ...s, discarding: { then: a.then } };
    case "keep-editing":
      return { ...s, discarding: undefined };
    case "error":
      return { ...s, error: a.message, reason: a.reason };
  }
}

/** Whether the form differs from what its editor opened with. */
export function formDirty(form: TemplateForm, seed: TemplateForm | null): boolean {
  return !!seed && JSON.stringify(form) !== JSON.stringify(seed);
}

/** Whether `a` would throw away the open editor's changes — another card's
 * Edit / Schedule… / Delete, + New, Escape — and so asks "Discard changes?"
 * first. Cancel is itself the answer, and needs no question. */
export function needsDiscard(ui: TemplatesUiState, a: TemplatesUiAction, dirty: boolean): boolean {
  if (ui.editing === null || !dirty) return false;
  // Schedule-only row → its whole form: the same template, the edits go along.
  if (a.t === "edit" && a.name === ui.editing) return false;
  return a.t === "edit" || a.t === "schedule" || a.t === "new" || a.t === "ask-delete" || a.t === "dismiss";
}

/** A rename is a save under the new name AND a delete of the old one — the
 * server upserts by name, so without the delete both would remain. Same
 * name ignoring case is the server's own overwrite: nothing to delete. */
export function renameLeaves(oldName: string, newName: string): string | null {
  const a = oldName.trim().toLowerCase();
  const b = newName.trim().toLowerCase();
  return a && a !== b ? oldName : null;
}

/** The card's words for a run's Fast-track: the ladder's own labels. */
const AUTOPILOT_THEN: Record<TemplateAutopilot, string> = {
  commit: LANE_LABEL.commit,
  push: LANE_LABEL.push,
  pr: LANE_LABEL.pr,
};

/** One line about a template, for the card under its name. */
export function templateMeta(t: Template): string {
  const bits: string[] = [];
  if (t.program) bits.push(t.program);
  // The folder's own name; the card's tooltip carries the whole path, which
  // wrapped beside the buttons into a four-line column.
  if (t.repo_path) bits.push(leafName(t.repo_path));
  // The New form's words: a separate worktree, or this folder directly, and
  // "provisioned" as the box on top of the worktree.
  bits.push(
    t.provisioned
      ? "separate worktree, provisioned" + (t.workspace_strategy === "clone" ? " (full clone)" : "")
      : t.in_place
        ? "this folder directly"
        : "separate worktree"
  );
  if (t.init_repo) bits.push("git init");
  if (t.autopilot) bits.push("route: " + (AUTOPILOT_THEN[t.autopilot] || t.autopilot));
  return bits.join(" · ");
}

/** Whether a history row is a failure (round-5 rows say so; older ones only
 * carry the error). */
export function failedRow(h: TemplateRunEntry): boolean {
  return h.status ? h.status === "failed" : !!h.error && !h.skipped;
}

/** A Fast-track level as the ladder says it ("Open PR"). */
function levelWord(v: string): string {
  return AUTOPILOT_THEN[v as TemplateAutopilot] || v;
}

/** One history row: "today 21:00 · scheduled → nightly-oct14" (or why it
 * failed / was skipped). */
export function historyLine(h: TemplateRunEntry, now: Date = new Date()): string {
  const bits = [whenLabel(h.at, now), h.trigger === "schedule" ? "scheduled" : "by hand"];
  let line = bits.join(" · ");
  if (h.skipped) line += " — skipped: " + h.skipped;
  else if (failedRow(h)) line += " — failed: " + (h.error || "it couldn't start");
  else if (h.session) line += " → " + h.session + (h.autopilot ? " (route: " + levelWord(h.autopilot) + ")" : "");
  return line;
}

/** A scheduled card's cadence, with the zone of the computer that runs
 * schedules: "Weekdays at 21:00 EDT", "Every 30 minutes". */
export function cadenceLine(
  t: Template,
  info: TemplateRunInfo,
  status: Pick<TemplateRunsStatus, "runs_here" | "runs_on" | "tz"> = { runs_here: true, runs_on: "" }
): string {
  return cadenceText(t, info, status);
}

/** A scheduled card's "when next": "Next today 21:00 · in 9h", "Paused",
 * "Starts on mac-mini" (another device fires schedules), or "". */
export function nextLine(
  t: Template,
  info: TemplateRunInfo,
  status: Pick<TemplateRunsStatus, "runs_here" | "runs_on">,
  now: Date = new Date()
): string {
  if (t.schedule?.paused || info.paused) return "Paused";
  if (!status.runs_here && status.runs_on) return "Starts on " + status.runs_on;
  if (!info.next_at) return "";
  // The schedule line already says when ("next Fri 07:30"): this is how far.
  return inLabel(info.next_at, now);
}

/** The card's last-run line when the last run STARTED fine: "Last run today
 * 09:00 · scheduled → nightly-oct14" ("" when it never ran). */
export function lastLine(info: TemplateRunInfo, now: Date = new Date()): string {
  if (!info.last_at) return "";
  const how = info.last_trigger === "schedule" ? "scheduled" : info.last_trigger === "manual" ? "by hand" : "";
  return (
    "Last run " +
    whenLabel(info.last_at, now) +
    (how ? " · " + how : "") +
    (info.last_session ? " → " + info.last_session : "")
  );
}

/** The scheduled templates in the order the surface lists them: soonest
 * next run first, then any with no next run, then the paused ones. */
export function scheduledOrder(templates: Template[], status: Pick<TemplateRunsStatus, "runs">): Template[] {
  const rank = (t: Template) => {
    if (t.schedule?.paused) return [2, 0];
    const at = Number(status.runs[t.name.trim().toLowerCase()]?.next_at) || 0;
    return at ? [0, at] : [1, 0];
  };
  return templates
    .filter(hasSchedule)
    .map((t, i) => ({ t, i, r: rank(t) }))
    .sort((a, b) => a.r[0] - b.r[0] || a.r[1] - b.r[1] || a.i - b.i)
    .map((x) => x.t);
}

// --- Scheduled saved chains ------------------------------------------------------
// A saved chain whose trigger is a schedule starts itself like a template does
// (docs/flights.md "Scheduled plans"), so Schedule lists it IN THE SAME LIST
// as the templates — one list of what starts by itself on a timer — with a
// template card's anatomy (name, schedule line, next run, last result) and
// its verbs: Run now, Schedule… / Change schedule, Skip next, Pause / Resume,
// and Edit (its Takes off dialog).

/** A flyway's schedule record (`runs` on GET /api/flights/plans): a
 * template's run record, plus where schedules fire. */
export type FlywayRuns = TemplateRunInfo & { runs_here?: boolean; runs_on?: string };
export type ScheduledFlyway = FlightPlan & { runs?: FlywayRuns };

/** The flyways that start themselves, in the order the surface lists them:
 * soonest next run first, then any with no next run, then the paused ones. */
export function scheduledFlyways(plans: readonly ScheduledFlyway[] | null | undefined): ScheduledFlyway[] {
  const rank = (p: ScheduledFlyway): [number, number] => {
    if (p.trigger.paused || p.runs?.paused) return [2, 0];
    const at = Number(p.runs?.next_at) || 0;
    return at ? [0, at] : [1, 0];
  };
  return (plans || [])
    .filter((p) => p.trigger?.kind === "schedule")
    .map((p) => ({ p, r: rank(p) }))
    .sort((a, b) => a.r[0] - b.r[0] || a.r[1] - b.r[1])
    .map((x) => x.p);
}

/** A scheduled plan read as a template, so its card says its schedule in a
 * template card's exact words (templateScheduleLine, nextLine, Skip next):
 * a stand-in template named by the plan id, whose schedule is the trigger's
 * (its `paused` folded in), and a run status holding the plan's row. */
export function planAsTemplate(f: ScheduledFlyway): { t: Template; info: TemplateRunInfo; status: TemplateRunsStatus } {
  const r: FlywayRuns = f.runs || {};
  const sched = f.trigger.schedule ? ({ ...f.trigger.schedule } as NonNullable<Template["schedule"]>) : undefined;
  if (sched && f.trigger.paused) sched.paused = true;
  const info: TemplateRunInfo = { ...r };
  return {
    t: { name: f.id, repo_path: f.session?.repo_path || "", schedule: sched },
    info,
    status: { runs: { [f.id.trim().toLowerCase()]: info }, runs_here: r.runs_here !== false, runs_on: r.runs_on || "", tz: r.tz || "" },
  };
}

/** One card of Schedule's list: a template or a saved chain on a schedule. */
export type ScheduleEntry = { kind: "template"; t: Template } | { kind: "plan"; f: ScheduledFlyway };

/** Schedule's ONE list of what starts by itself on a timer: the scheduled
 * templates and the scheduled saved chains together — soonest next run
 * first, then any with no next run, then the paused ones; a tie keeps
 * templates first. A saved chain whose trigger is a schedule with no time
 * set yet is not on it (it is "Not scheduled"), nor is a built-in example
 * never switched on (isExampleRoute: offered under "Not scheduled"). */
export function scheduleEntries(
  templates: Template[],
  status: Pick<TemplateRunsStatus, "runs">,
  plans: readonly ScheduledFlyway[] | null | undefined
): ScheduleEntry[] {
  const rank = (paused: boolean, at: number): [number, number] => (paused ? [2, 0] : at ? [0, at] : [1, 0]);
  const rows: Array<{ e: ScheduleEntry; r: [number, number] }> = [
    ...scheduledOrder(templates, status).map((t) => ({
      e: { kind: "template" as const, t },
      r: rank(!!t.schedule?.paused, Number(status.runs[t.name.trim().toLowerCase()]?.next_at) || 0),
    })),
    ...scheduledFlyways(plans)
      .filter((f) => !!f.trigger.schedule && !isExampleRoute(f))
      .map((f) => ({
        e: { kind: "plan" as const, f },
        r: rank(!!(f.trigger.paused || f.runs?.paused), Number(f.runs?.next_at) || 0),
      })),
  ];
  return rows
    .map((x, i) => ({ ...x, i }))
    .sort((a, b) => a.r[0] - b.r[0] || a.r[1] - b.r[1] || a.i - b.i)
    .map((x) => x.e);
}

/** What runs next across the whole list, templates and saved chains alike. */
export function nextAcross(
  templates: Template[],
  status: Pick<TemplateRunsStatus, "runs">,
  plans: readonly ScheduledFlyway[] | null | undefined
): { name: string; at: number } | null {
  let best = nextUp(templates, status);
  for (const f of scheduledFlyways(plans)) {
    if (!f.trigger.schedule || f.trigger.paused || f.runs?.paused || f.runs?.runs_here === false) continue;
    const at = Number(f.runs?.next_at) || 0;
    if (at && (!best || at < best.at)) best = { name: f.name, at };
  }
  return best;
}

/** A plan's schedule after Skip next (the slot's epoch) / Undo skip (0). */
export function planWithSkip(f: FlightPlan, until: number, nowSec: number = Date.now() / 1000): FlightPlan {
  const sched = { ...(f.trigger.schedule || {}) } as Record<string, unknown>;
  if (until && until > nowSec) sched.skip_until = until;
  else delete sched.skip_until;
  return { ...f, trigger: { ...f.trigger, schedule: sched as unknown as FlightSchedule } };
}

/** The plan with its schedule's Skip when usage is over set to `pct` (0 =
 * off: the key goes, the shape a 0.24 schedule has). */
export function planWithUsageSkip(f: FlightPlan, pct: number): FlightPlan {
  const sched = { ...(f.trigger.schedule || {}) } as Record<string, unknown>;
  if (pct > 0) sched.usage_skip = pct;
  else delete sched.usage_skip;
  return { ...f, trigger: { ...f.trigger, schedule: sched as unknown as FlightSchedule } };
}

/** The toast after Skip when usage is over is turned on or off. */
export function usageSkipSaid(name: string, pct: number): string {
  return pct > 0
    ? `“${name}” skips a scheduled run when its account is over ${pct}% — Run now still starts`
    : `“${name}” runs on schedule whatever the usage`;
}

/** The plan with the compact row's schedule: its cadence; a Skip next held
 * only while the cadence is the same one it was set for. null = the fields
 * don't name a schedule yet. */
export function planWithWhen(f: FlightPlan, when: WhenFields): FlightPlan | null {
  const next = scheduleOfWhen({ ...when, seeded: when.seeded || "" } as WhenForm);
  if (!next) return null;
  const old = f.trigger.schedule as (FlightSchedule & { skip_until?: number }) | null;
  // Same CADENCE (the check / spread don't move a slot): the skip still holds.
  const cadence = (x: FlightSchedule | null) => {
    const { precheck: _p, spread: _s, ...rest } = (x || {}) as FlightSchedule;
    return JSON.stringify(rest);
  };
  const same = !!old && cadence(scheduleOfWhen(whenFormOf(old))) === cadence(next);
  const sched = { ...next } as Record<string, unknown>;
  if (same && old?.skip_until) sched.skip_until = old.skip_until;
  // No field edits Skip when usage is over (Run now ▾ does): a save keeps it.
  if (!sched.usage_skip && old?.usage_skip) sched.usage_skip = old.usage_skip;
  return { ...f, trigger: { ...f.trigger, schedule: sched as unknown as FlightSchedule } };
}

/** A route's Edit schedule… / Schedule…: Routes › Saved on that route, its
 * Starts row in view and focused (SPEC §7.6: a route's schedule is set
 * there). Incoming steps aside. */
export function editRouteStarts(id: string): void {
  focusStartsOf(id);
  const ui = useUi.getState();
  if (ui.openDialog) ui.closeDialog();
  openRoutes("saved", { id });
}

/** The plan as savePlan sends it: the run record is the server's to add. */
export function barePlan(f: ScheduledFlyway): FlightPlan {
  const out = { ...f } as ScheduledFlyway;
  delete out.runs;
  return out;
}

/** Everything Incoming › Scheduled draws (components/work/ScheduledTab):
 * the lists, the open editor or row, and what each control does. */
export interface ScheduleViewProps {
  templates: Template[];
  ui: TemplatesUiState;
  /** The form being edited (when ui.editing is not null). */
  form: TemplateForm;
  busy: boolean;
  loaded: boolean;
  /** Why the list could not be fetched on open ("" = it was, or still is
   * loading). Shown at list level: `ui.error` only renders inside the editor
   * or a confirming card, so a failed GET used to leave "Loading templates…"
   * up forever. */
  loadError?: string;
  /** Retry on a failed load (the same button Make PR offers). */
  onRetryLoad?: () => void;
  onForm: (patch: Partial<TemplateForm>) => void;
  dispatch: (a: TemplatesUiAction) => void;
  onSave: () => void;
  onDelete: (name: string) => void;
  /** Next/last runs (GET /api/templates `runs`), and whether schedules fire
   * here. */
  runs?: TemplateRunsStatus;
  /** Run now: a fresh session from the template. */
  onRun?: (name: string) => void;
  /** The template whose Run now is in flight. */
  running?: string;
  /** The agents to offer in the editor (GET /api/providers/manage). */
  agents?: string[];
  /** The editor was opened by a card's Schedule…: the time takes the caret. */
  scheduleFocus?: boolean;
  /** This device's time zone ("EDT"), which a schedule's time is in. */
  tz?: string;
  /** The server's reading of the cron field being typed. */
  cronPreview?: CronPreview | null;
  /** A card's Pause / Resume (true = pause). */
  onPause?: (name: string, paused: boolean) => void;
  /** A card's Skip next (the slot's epoch) / Undo skip (0). */
  onSkip?: (name: string, until: number) => void;
  /** A card's Skip when usage is over (the percent; 0 = off). */
  onUsageSkip?: (name: string, pct: number) => void;
  /** The percent Skip when usage is over turns on at (Settings › New work
   * › Schedule; /api/config `schedule_usage_skip`). */
  usageSkipDefault?: number;
  /** The template whose Pause / Skip is being saved. */
  flagging?: string;
  /** The editor's folder chips (GET /api/repos/suggest) and $HOME. */
  folderSuggestions?: RepoSuggestion[];
  homePath?: string;
  /** What each job's runs cost (GET /api/job-usage), by job id; undefined
   * until it loads (the cards then say nothing about it). */
  jobUsage?: Record<string, JobUsageSummary>;
  /** Injectable clock for the "in 2h" words (tests). */
  now?: Date;
  /** This device's agents (GET /api/providers/status), null = unknown. */
  installed?: InstalledMap | null;
  /** Whether GitHub is connected (null = unknown / not asked). */
  githubConnected?: boolean | null;
  /** The sessions that exist right now: a run's session is a link to it, or
   * "(closed)" once it's gone. undefined = unknown (no link, no "(closed)"). */
  liveSessions?: ReadonlySet<string>;
  /** A run's session link: close Schedule and focus the session. */
  onOpenSession?: (title: string) => void;
  /** This template list syncs to other linked devices (Delete says so). */
  otherDevices?: boolean;
  /** A card's "Stop schedule" (the compact row): save it unscheduled. */
  onStopSchedule?: () => void;
  /** The open editor has unsaved changes: a backdrop press doesn't close. */
  dirty?: boolean;
  /** "Discard changes?" → Discard: drop the edits and do what was asked. */
  onDiscard?: () => void;
  /** Every flyway (GET /api/flights/plans); the scheduled ones are cards in
   * the list beside the templates. */
  flyways?: readonly ScheduledFlyway[] | null;
  /** A plan card's Run now: a flight takes off on it in a new session (one
   * with no repository opens the card's folder row instead). */
  onRunPlan?: (plan: ScheduledFlyway) => void;
  /** The plan whose Run now is starting. */
  runningPlan?: string;
  /** A route's Edit schedule… (and a saved route's Schedule…): its Starts
   * row on Routes › Saved, where a route's schedule is set (SPEC §7.6). */
  onEditPlan?: (plan: Pick<FlightPlan, "id">) => void;
  /** A plan card's Pause / Resume (true = pause: trigger.paused). */
  onPausePlan?: (plan: ScheduledFlyway, paused: boolean) => void;
  /** A plan card's Skip next (the slot's epoch) / Undo skip (0). */
  onSkipPlan?: (plan: ScheduledFlyway, until: number) => void;
  /** A plan card's Skip when usage is over (the percent; 0 = off). */
  onUsageSkipPlan?: (plan: ScheduledFlyway, pct: number) => void;
  /** The plan whose Pause / Skip is being saved. */
  planFlagging?: string;
  /** A plan card's folder row (Run now with no repository). */
  planFolder?: { id: string; path: string; keep: boolean } | null;
  /** Change it (a patch) or close it (null). */
  onPlanFolder?: (patch: Partial<{ path: string; keep: boolean }> | null) => void;
  /** The folder row's Run now: start it in `path` (and keep it when `keep`). */
  onRunPlanIn?: (plan: ScheduledFlyway, path: string, keep: boolean) => void;
  /** The plan card asking "delete?" (its inline confirm row), and whether
   * the delete is in flight / why it failed. */
  planDelete?: { id: string; busy: boolean; error: string } | null;
  /** Open (a plan) or close (null) a plan card's delete question. */
  onAskDeletePlan?: (plan: ScheduledFlyway | null) => void;
  /** The confirm row's Delete: the saved route goes, its schedule with it. */
  onDeletePlan?: (plan: ScheduledFlyway) => void;
}

/** The state of Incoming › Scheduled and what its controls do: the saved
 * setups and the saved routes on a timer, the editor or row that is open,
 * and every verb (Run now, Edit, Edit schedule…, Skip next, Pause, Delete).
 * `target` is the deep link it opened on (lib/templates readTemplatesTarget:
 * "new", "schedule", "schedule:<name>", "new|…"); a new target reopens it
 * there. Mounted only while the tab is on screen. */
export function useSchedule(target: string | null): ScheduleViewProps {
  const closeDialog = useUi((s) => s.closeDialog);
  const [templates, setList] = useState<Template[]>(() => templatesNow());
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState("");
  // Bumped per list load (on open, and from Retry), and on close: a late
  // answer for an earlier one is dropped.
  const loadSeq = useRef(0);
  /** Fetch the template list (on open, and from the failed load's Retry). */
  // What each job's runs cost: asked with the list; a card says nothing
  // about it until it lands (or when it can't be read).
  const [jobUsage, setJobUsage] = useState<Record<string, JobUsageSummary> | undefined>(undefined);
  const loadList = () => {
    const seq = ++loadSeq.current;
    setLoadError("");
    fetchJobUsage()
      .then((list) => seq === loadSeq.current && setJobUsage(byJobId(list)))
      .catch(() => {});
    ensureTemplates(true)
      .then((list) => {
        if (seq !== loadSeq.current) return;
        setList(list);
        setRuns(templateRunsNow());
        setLoaded(true);
      })
      .catch((err) => {
        if (seq === loadSeq.current) setLoadError(errMsg(err));
      });
  };
  const [ui, dispatch] = useReducer(templatesReducer, TEMPLATES_UI_INIT);
  const [form, setForm] = useState<TemplateForm>(() => formFromTemplate(null));
  // What the open editor started from: the form differs from it = unsaved.
  const [seed, setSeed] = useState<TemplateForm | null>(null);
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<TemplateRunsStatus>(() => templateRunsNow());
  const [running, setRunning] = useState("");
  const [flagging, setFlagging] = useState("");
  // Saved chains on a schedule (the plans with a schedule trigger) are cards
  // in the same list.
  const flyways = useFlightPlans().data as ScheduledFlyway[] | null | undefined;
  const [runningPlan, setRunningPlan] = useState("");
  const [planFlagging, setPlanFlagging] = useState("");
  const [planFolder, setPlanFolder] = useState<{ id: string; path: string; keep: boolean } | null>(null);
  const [planDelete, setPlanDelete] = useState<{ id: string; busy: boolean; error: string } | null>(null);
  const planFolderSeeded = useRef(false);
  const [agents, setAgents] = useState<string[]>([]);
  const [installed, setInstalled] = useState<InstalledMap | null>(null);
  const [otherDevices, setOtherDevices] = useState(false);
  const fleetAsked = useRef(false);
  const folderSeeded = useRef(false);
  const [scheduleFocus, setScheduleFocus] = useState(false);
  const [preview, setPreview] = useState<CronPreview | null>(null);
  const editingRef = useRef<string | null>(null);
  const [folderSuggestions, setFolderSuggestions] = useState<RepoSuggestion[]>([]);
  const suggestAsked = useRef(false);
  const { data: config } = useConfig();
  const { data: instances } = useInstances();
  const github = useGithubConnected(ui.editing !== null && fastTrackNeedsGitHub(form.autopilot));
  const liveSessions = instances ? new Set(instances.map((i) => i.title)) : undefined;

  // The editor's folder chips — the New form's Recent / Home line. Asked
  // once per opening, and only when an editor opens: the endpoint walks the
  // disk, which a glance at the list should not pay for.
  const editorOpen = ui.editing !== null || !!planFolder;
  useEffect(() => {
    if (!editorOpen || suggestAsked.current) return;
    suggestAsked.current = true;
    api<{ suggestions?: RepoSuggestion[] }>("/api/repos/suggest")
      .then((d) => setFolderSuggestions(d.suggestions || []))
      // Chips are sugar: the field and Browse… work without them.
      .catch(() => setFolderSuggestions([]));
  }, [editorOpen]);

  // A NEW template starts on the most recent repo (the "Use: 📦 repo" chip),
  // once per opening: a template with a folder can run, and clearing the
  // field afterwards is the person's call.
  useEffect(() => {
    if (ui.editing !== "") {
      folderSeeded.current = false;
      return;
    }
    if (folderSeeded.current || !folderSuggestions.length) return;
    folderSeeded.current = true;
    const path = defaultFolder(folderSuggestions);
    if (path) {
      setForm((f) => (f.repo_path ? f : { ...f, repo_path: path }));
      setSeed((f) => (f && !f.repo_path ? { ...f, repo_path: path } : f));
    }
  }, [ui.editing, folderSuggestions]);

  // A plan's folder row starts on the most recent repo too, once the chips
  // are in (a path typed meanwhile is never replaced).
  useEffect(() => {
    if (!planFolder) {
      planFolderSeeded.current = false;
      return;
    }
    if (planFolderSeeded.current || !folderSuggestions.length) return;
    planFolderSeeded.current = true;
    const path = defaultFolder(folderSuggestions);
    if (path) setPlanFolder((pf) => (pf && !pf.path ? { ...pf, path } : pf));
  }, [planFolder, folderSuggestions]);

  // Delete says "your other linked devices" only when there are some.
  useEffect(() => {
    if (!ui.confirming || fleetAsked.current) return;
    fleetAsked.current = true;
    api<FleetStatus>("/api/fleet")
      .then((f) => setOtherDevices(!!f?.in_fleet && (f.members || []).some((m) => !m.self)))
      .catch(() => setOtherDevices(false));
  }, [ui.confirming]);

  // What the schedule means, asked of the server as it is typed (debounced;
  // a stale answer never overwrites a newer one) — in EVERY mode: days +
  // time asks as its cron ("30 7 * * 1-5"), so Every day and Weekdays show
  // their next runs too, and Once asks as its minute ("2026-10-28T21:00").
  const wantsPreview = ui.editing !== null && (form.scheduled || !!ui.scheduleOnly);
  const cronText = (
    form.days === "cron" ? form.cron : form.days === "once" ? onceOf(form.date, form.at) : cronOf(form.at, form.days)
  ).trim();
  useEffect(() => {
    if (!wantsPreview || !cronText) {
      setPreview(null);
      return;
    }
    let live = true;
    const timer = setTimeout(() => {
      cronPreview(cronText)
        .then((pv) => {
          if (live) setPreview(pv);
        })
        .catch(() => {
          if (live) setPreview(null);
        });
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [wantsPreview, cronText]);

  // The list from the server on every opening, and again whenever anything
  // (this dialog, the New dialog's "Save prompt", a sync pull) changes it.
  useEffect(() => {
    dispatch({ t: "cancel" });
    setPlanFolder(null);
    // The palette's "Schedule a session…" opens straight onto a NEW template's
    // editor with its schedule already switched on; a template chip's ⏰ in
    // New opens that template's.
    const want = readTemplatesTarget(target).schedule;
    if (want !== null) {
      setScheduleFocus(true);
      dispatch(want ? { t: "schedule", name: want } : { t: "new" });
    }
    setBusy(false);
    setLoadError("");
    let live = true;
    const reload = () => {
      setList(templatesNow());
      setRuns(templateRunsNow());
    };
    document.addEventListener(TEMPLATES_CHANGED, reload);
    // The editor's Agent picker: this device's agents, and which of them are
    // installed (a missing one is tagged, and can't be scheduled).
    api<{ providers?: Array<{ name: string }> }>("/api/providers/manage")
      .then((d) => {
        if (live) setAgents((d.providers || []).map((x) => x.name));
      })
      .catch(() => {});
    api<{ providers?: Array<{ name: string; installed?: boolean }> }>("/api/providers/status")
      .then((d) => {
        if (!live) return;
        const have: InstalledMap = {};
        for (const x of d.providers || []) if (typeof x.installed === "boolean") have[x.name] = x.installed;
        setInstalled(have);
      })
      .catch(() => {
        if (live) setInstalled(null);
      });
    loadList();
    return () => {
      live = false;
      loadSeq.current++;
      document.removeEventListener(TEMPLATES_CHANGED, reload);
    };
  }, [target]);

  // Opening an editor seeds the form from the card it is for.
  useEffect(() => {
    if (ui.editing === editingRef.current) return;
    if (ui.editing === null) {
      editingRef.current = null;
      return;
    }
    const t = ui.editing ? templates.find((x) => x.name === ui.editing) || null : null;
    // Opened for a template the list hasn't brought yet (New's ⏰ on a cold
    // list): seed once it lands, never a blank form under its name.
    if (ui.editing && !t) return;
    editingRef.current = ui.editing;
    const f = formFromTemplate(t);
    // A NEW template starts on the most recent repo (when the chips are in
    // already; the effect above fills it when they land later).
    if (!t && folderSuggestions.length) {
      f.repo_path = defaultFolder(folderSuggestions);
      folderSeeded.current = true;
    }
    // Schedule… on a card (its compact row) or the palette's New scheduled
    // template…: the schedule already on.
    if (scheduleFocus || ui.scheduleOnly) f.scheduled = true;
    setForm(f);
    setSeed(f);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ui.editing, templates]);

  const dirty = ui.editing !== null && formDirty(form, seed);

  /** Stop schedule's Undo: the template as it was, schedule and all. */
  const undoStop = async (before: Template) => {
    try {
      await saveTemplate(before);
      setList(templatesNow());
      await ensureTemplates(true).catch(() => {});
      setRuns(templateRunsNow());
      toast(`“${before.name}” runs on its schedule again — ${templateScheduleLine(before, templateRunsNow())}`);
    } catch (err) {
      toast("Couldn't put the schedule back: " + errMsg(err));
    }
  };

  const save = async (f: TemplateForm = form, stopping = false) => {
    const r = templateBody(f, installed, templates, ui.editing);
    if ("error" in r) {
      dispatch({ t: "error", message: r.error, reason: /isn't installed/.test(r.error) ? "agent_missing" : "" });
      return;
    }
    const before = ui.editing ? templates.find((x) => x.name === ui.editing) || null : null;
    setBusy(true);
    try {
      await saveTemplate(r.body);
      const gone = ui.editing ? renameLeaves(ui.editing, r.body.name) : null;
      if (gone) await deleteTemplate(gone);
      const body = r.body;
      // The next run moves with a new schedule; a scheduled save says THE
      // schedule line (as the card will) once the server has placed it.
      void ensureTemplates(true)
        .catch(() => {})
        .then(() => {
          const st = templateRunsNow();
          setRuns(st);
          if (body.schedule && !stopping) toast(`Saved “${body.name}” — ${templateScheduleLine(body, st)}`);
        });
      setList(templatesNow());
      dispatch({ t: "saved" });
      if (stopping && before && hasSchedule(before)) {
        // Stopping a schedule is one click from a nightly run never
        // happening again: say so, and offer it back.
        toast(`Stopped the schedule of “${body.name}” — nothing starts on its own`, {
          action: { label: "Undo", onClick: () => void undoStop(before) },
        });
      } else if (!body.schedule) {
        // Saved, but it can't run yet: say what's missing, once.
        toast(runProblem(body) ? "Saved — add a folder to run it" : `Saved template “${body.name}”`);
      }
    } catch (err) {
      // The server's own sentence and what would fix it (409 agent_missing /
      // github_required), not its terse error.
      const why = templateRefusal(err);
      dispatch({ t: "error", message: why.text, reason: why.reason });
    } finally {
      setBusy(false);
    }
  };

  const del = async (name: string) => {
    setBusy(true);
    try {
      const ok = await deleteTemplate(name);
      setList(templatesNow());
      dispatch({ t: "deleted" });
      // The old modal never looked: a 403 (not the owner) or a name the
      // server no longer had read as "deleted" while the card stayed put.
      toast(ok ? `Deleted template “${name}”` : `“${name}” was already gone`);
    } catch (err) {
      dispatch({ t: "error", message: "Couldn't delete: " + errMsg(err) });
    } finally {
      setBusy(false);
    }
  };

  const run = async (name: string) => {
    setRunning(name);
    try {
      // Focusing the new session is the point; the dialog steps aside.
      if (await runTemplateNow(name)) closeDialog();
    } finally {
      setRunning("");
    }
  };

  // Pause / Resume / Skip next / Undo skip: the whole template POSTed with
  // its schedule's switch flipped, then the run rows re-read (the next run
  // moves).
  const flag = async (name: string, patch: { paused?: boolean; skip_until?: number; usage_skip?: number }, said: string) => {
    const t = templates.find((x) => x.name === name);
    if (!t) return;
    setFlagging(name);
    try {
      await saveTemplate(withScheduleFlags(t, patch));
      setList(templatesNow());
      await ensureTemplates(true).catch(() => {});
      setRuns(templateRunsNow());
      toast(said);
    } catch (err) {
      toast("Couldn't change the schedule: " + errMsg(err));
    } finally {
      setFlagging("");
    }
  };

  // --- Saved chains on a schedule: a template card's verbs -------------------

  /** Save the plan as `change` makes it (the run record left off), and say
   * so; a refusal is the server's own sentence. */
  const putPlan = async (f: ScheduledFlyway, change: (b: FlightPlan) => FlightPlan, said: string): Promise<boolean> => {
    try {
      await savePlan(change(barePlan(f)));
      if (said) toast(said);
      return true;
    } catch (err) {
      toast("Couldn't change “" + f.name + "”: " + errMsg(err));
      return false;
    }
  };

  const flagPlan = async (f: ScheduledFlyway, change: (b: FlightPlan) => FlightPlan, said: string) => {
    setPlanFlagging(f.id);
    try {
      await putPlan(f, change, said);
    } finally {
      setPlanFlagging("");
    }
  };

  /** A plan card's confirmed Delete: the saved route goes (and with it its
   * schedule). The list re-reads from the server (deletePlan refreshes). */
  const removePlan = async (f: ScheduledFlyway) => {
    setPlanDelete({ id: f.id, busy: true, error: "" });
    try {
      await deletePlan(f.id);
      setPlanDelete(null);
      if (planFolder?.id === f.id) setPlanFolder(null);
      toast(`Deleted “${f.name}”`);
    } catch (err) {
      setPlanDelete({ id: f.id, busy: false, error: "Couldn't delete: " + errMsg(err) });
    }
  };

  /** Run now: a flight takes off on the plan in a new session. With no
   * repository there is nowhere to start one, so the card asks (its folder
   * row) instead of failing with "pick a folder". */
  const runPlan = async (f: ScheduledFlyway, path = "", keep = false) => {
    if (runningPlan) return;
    const repo = (path || f.session?.repo_path || "").trim();
    if (!repo) {
      setPlanFolder({ id: f.id, path: defaultFolder(folderSuggestions), keep: true });
      return;
    }
    setRunningPlan(f.id);
    try {
      if (path && keep) await putPlan(f, (b) => ({ ...b, session: { ...b.session, repo_path: repo } }), "");
      // takeOff selects the new session once its row exists.
      const flight = await takeOff(path ? { plan_id: f.id, repo_path: repo } : { plan_id: f.id });
      if (flight) {
        setPlanFolder(null);
        closeDialog();
      }
    } finally {
      setRunningPlan("");
    }
  };

  return {
    templates,
    flagging,
    onPause: (name, paused) =>
      void flag(name, { paused }, paused ? `Paused “${name}” — it starts nothing until you resume it` : `Resumed “${name}”`)
    ,
    onSkip: (name, until) =>
      void flag(
        name,
        { skip_until: until },
        until ? `“${name}” will skip ${whenLabel(until)} — the run after it goes ahead` : `“${name}” runs next time as usual`
      )
    ,
    onUsageSkip: (name, pct) => void flag(name, { usage_skip: pct }, usageSkipSaid(name, pct)),
    usageSkipDefault: config?.schedule_usage_skip,
    runs,
    jobUsage,
    running,
    cronPreview: preview,
    onRun: (name) => void run(name),
    ui,
    form,
    busy,
    loaded,
    loadError,
    onRetryLoad: loadList,
    onForm: (patch) => setForm((f) => ({ ...f, ...patch })),
    dispatch: (a) => {
      if (needsDiscard(ui, a, dirty)) {
        dispatch({ t: "ask-discard", then: a });
        return;
      }
      if (a.t !== "keep-editing") setScheduleFocus(a.t === "schedule");
      // A template's editor or row and a plan's row are never open at once.
      if (a.t === "new" || a.t === "edit" || a.t === "schedule") setPlanFolder(null);
      if (a.t === "new" || a.t === "edit" || a.t === "schedule" || a.t === "ask-delete") setPlanDelete(null);
      dispatch(a);
    },
    dirty,
    onDiscard: () => {
      const then = ui.discarding?.then;
      if (!then) return;
      dispatch({ t: "cancel" });
      if (then === "close") return;
      setScheduleFocus(then.t === "schedule");
      dispatch(then);
    },
    agents,
    folderSuggestions,
    homePath: config?.home || "",
    scheduleFocus,
    tz: Object.values(runs.runs || {}).map((r) => r.tz).find(Boolean) || runs.tz || localZone(),
    onSave: () => void save(),
    onStopSchedule: () => void save({ ...form, scheduled: false }, true),
    onDelete: (name) => void del(name),
    installed,
    githubConnected: github.data ?? null,
    liveSessions,
    onOpenSession: (title) => {
      closeDialog();
      selectSession(title);
    },
    otherDevices,
    flyways,
    runningPlan,
    onRunPlan: (f) => void runPlan(f),
    onRunPlanIn: (f, path, keep) => void runPlan(f, path, keep),
    planFolder,
    onPlanFolder: (patch) => setPlanFolder((pf) => (patch && pf ? { ...pf, ...patch } : null)),
    onEditPlan: (f) => editRouteStarts(f.id),
    planFlagging,
    onPausePlan: (f, paused) =>
      void flagPlan(
        f,
        (b) => ({ ...b, trigger: { ...b.trigger, paused } }),
        paused ? `Paused “${f.name}” — it starts nothing until you resume it` : `Resumed “${f.name}”`
      )
    ,
    onSkipPlan: (f, until) =>
      void flagPlan(
        f,
        (b) => planWithSkip(b, until),
        until ? `“${f.name}” will skip ${whenLabel(until)} — the run after it goes ahead` : `“${f.name}” runs next time as usual`
      )
    ,
    onUsageSkipPlan: (f, pct) => void flagPlan(f, (b) => planWithUsageSkip(b, pct), usageSkipSaid(f.name, pct)),
    planDelete,
    onAskDeletePlan: (f) => {
      if (!f) return setPlanDelete(null);
      // One question at a time: a template's confirm or a clean editor steps aside.
      if (!dirty) dispatch({ t: "cancel" });
      setPlanDelete({ id: f.id, busy: false, error: "" });
    },
    onDeletePlan: (f) => void removePlan(f),
  };
}
