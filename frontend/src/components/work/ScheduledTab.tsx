/** Incoming › Scheduled (`#incoming/scheduled`, Alt+S; SPEC §8.4.2, T-055):
 * everything on a timer, its last result and what each run costs. The second
 * tab of the Incoming page (components/work/IncomingTab draws the frame and
 * the lower bar's tabs); it replaced the Schedule window, and every door
 * that opened that window lands here (state/store.ts).
 *
 * Top to bottom:
 *
 *   On a timer      every saved setup and saved route with a schedule, one
 *                   row each: name · "Every day at 03:00 · next tomorrow
 *                   03:00" · its last result · "About 3% of a 5-hour window
 *                   per run" (GET /api/job-usage) · **Run now ▾** (Edit
 *                   schedule… · Skip next · Pause · Edit… · Delete). A run
 *                   that failed or did not start is a red row at the top
 *                   with its Needs you card's two answers in the chosen word
 *                   set (Friendly: Try again / Leave it); deciding one clears
 *                   the other, and the bell's entry with it (the card and the
 *                   row read the same Outbox row: POST
 *                   /api/unattended/{key}/run|dismiss).
 *   + Schedule a task  New with "Schedule it instead…" chosen; its ▾ sets
 *                   one up with every option (the whole setup form, here).
 *   Saved routes with no timer  the starred routes that have no schedule,
 *                   each with Schedule… (its Starts row on Routes › Saved).
 *   Not scheduled   the saved setups with no timer (and any saved route
 *                   whose Starts is a schedule with no time yet): Run now,
 *                   Schedule…, Edit…, Delete (SPEC §12.2 H1). Last, a
 *                   built-in example never switched on (Nightly chores):
 *                   "Example · off" and Set it up, never counted.
 *
 * The state and every verb are the schedule's own hook (dialogs/
 * TemplatesDialog `useSchedule`); this file is the markup, a props-only view
 * (ScheduledTabView) so it is tested without a DOM, and the pure helpers its
 * rows read. */

import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Icon } from "../../icons";
import type { OutboxResponse, OutboxWaiting } from "../../api/types";
import { buttonWords, type Pair } from "../../lib/buttonWords";
import { useCardWordSet } from "../../lib/cardWords";
import { isExampleRoute, type FlightPlan } from "../../lib/flights";
import { fmtTokens } from "../../lib/format";
import { fmtPct, jobKey, type JobUsageSummary } from "../../lib/jobUsage";
import {
  hasSchedule,
  inLabel,
  lastRunFailed,
  readTemplatesTarget,
  runProblem,
  templateScheduleLine,
  whenLabel,
  type Template,
  type TemplateRunEntry,
  type TemplateRunInfo,
  type TemplateRunsStatus,
} from "../../lib/templates";
import { failureLine, healthFailing, healthLines, isScheduledRun } from "../../lib/unattended";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { doWaitAction } from "../outbox/WaitingRow";
import { waitingActions } from "../outbox/outbox";
import { JobUsageLine } from "../dialogs/JobUsageLine";
import { newSessionResume, leafName } from "../dialogs/newSession";
import { ScheduleEditor, TemplateEditor } from "../dialogs/TemplateEditor";
import {
  failedRow,
  historyLine,
  nextAcross,
  planAsTemplate,
  scheduleEntries,
  useSchedule,
  type ScheduleEntry,
  type ScheduleViewProps,
  type ScheduledFlyway,
} from "../dialogs/TemplatesDialog";
import { embeddedGuard } from "../flights/embedGuard";
import { STATE_WORDS } from "../../lib/stateWords";
import { PathField } from "../PathField";
import { routeStarts } from "../routes/RouteList";
import { starredRoutes, stopCount } from "../routes/RoutePicker";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { IncomingHead } from "./IncomingTab";
import { openHomeNew } from "../home/homeOpen";
import "./scheduledTab.css";

// ---- where it opens -------------------------------------------------------------

/** The store's `dialogTarget` for a failed run's row: "scheduled:run:<key>". */
const RUN_TARGET = "scheduled:run:";

/** A failed run's card ("Open in Incoming › Scheduled"): this tab, on its
 * red row. */
export function openScheduledRun(key: string): void {
  useUi.getState().openDialogFor("intake", RUN_TARGET + key);
}

/** What the tab's target asks for: the failed run to ring (`run`), or the
 * schedule's own deep link (`link`: "new", "schedule", "schedule:<name>",
 * "new|…", read by lib/templates readTemplatesTarget). */
export function readScheduledTarget(target: string | null | undefined): { run: string; link: string | null } {
  const t = (target || "").trim();
  if (t.startsWith(RUN_TARGET)) return { run: t.slice(RUN_TARGET.length), link: null };
  if (t.startsWith("scheduled:")) return { run: "", link: t.slice("scheduled:".length) || null };
  return { run: "", link: null };
}

/** + Schedule a task: Home's field with New session, "Schedule it
 * instead…" already open under it (the words stay; nothing starts). */
export function scheduleATask(): void {
  // Over Incoming, the page it was asked from goes: Home is where it lands.
  if (useUi.getState().openDialog === "intake") useUi.getState().closeDialog();
  openHomeNew({ keep: "schedule" });
}

// ---- runs that failed or did not start -------------------------------------------

/** A run a schedule started that failed or did not start: its Needs you
 * card's Outbox row, read for the tab. */
export type FailedRun = {
  /** The run's key (POST /api/unattended/{key}/…; the card's door). */
  key: string;
  name: string;
  /** "Couldn't start: Claude is logged out — log in, then Try again". */
  line: string;
  /** Didn't start (missed, device offline) rather than failed. */
  missed: boolean;
  /** The saved setup / saved route it belongs to ("" none). */
  template: string;
  planId: string;
  /** What its card offers: start it again, open its session, leave it. */
  canRun: boolean;
  canOpen: boolean;
  canLeave: boolean;
  session: string;
  w: OutboxWaiting;
};

/** The runs a schedule started that failed or did not start (the
 * Outbox's `unattended` rows whose run a schedule started), newest first.
 * Pure, for the test. */
export function scheduledFailures(outbox: OutboxResponse | null | undefined): FailedRun[] {
  const rows = outbox?.groups?.waiting || [];
  const out: FailedRun[] = [];
  for (const w of rows) {
    const u = w.unattended;
    if (w.kind !== "unattended" || !u?.key || !isScheduledRun(u)) continue;
    const acts = waitingActions(w, { row: false, run: false, task: false });
    const a = new Set(w.actions || []);
    const code = u.reason?.code || "";
    const action = (u.action || {}) as { template?: unknown; plan_id?: unknown; session?: unknown };
    out.push({
      key: u.key,
      name: u.name || w.title || "A scheduled run",
      line: failureLine(u.reason) || w.text || w.reason || "It didn't succeed",
      missed: code === "missed" || code === "device_offline",
      template: typeof action.template === "string" ? action.template : "",
      planId: typeof action.plan_id === "string" ? action.plan_id : "",
      canRun: acts.some((x) => x.key === "run_now"),
      canOpen: a.has("open") && !!w.title,
      canLeave: acts.some((x) => x.key === "dismiss"),
      session: w.title || "",
      w,
    });
  }
  return out.sort((x, y) => (y.w.since || 0) - (x.w.since || 0));
}

/** The failed runs, live (the same Outbox read Needs you and the bell use). */
export function useScheduledFailures(): FailedRun[] {
  const { data } = useOutbox();
  return scheduledFailures(data);
}

/** "1 failed" (with a red dot) on the lower bar's Scheduled tab, nothing at 0. */
export function failedWords(n: number): string {
  return n > 0 ? n + " failed" : "";
}

/** The lower bar's Scheduled tab: a red dot and "1 failed" while a run a
 * schedule started failed or did not start (SPEC §5.1). */
export function ScheduledFailedMark() {
  const n = useScheduledFailures().length;
  if (!n) return null;
  return (
    <span className="scd-failed-mark" id="lb-scheduled-failed">
      <span className="scd-dot" aria-hidden="true" />
      {failedWords(n)}
    </span>
  );
}

// ---- the words of a row -------------------------------------------------------------

/** "About 3% of a 5-hour window per run" — what one run costs (GET
 * /api/job-usage, averaged over its measured runs). Another agent's job (no
 * window) says its tokens; before a measured run it says so. */
export function perRunWords(s: JobUsageSummary | null | undefined): string {
  if (!s || !s.runs) return "Its cost shows here once it has run";
  if (s.avg_session_pct !== null && s.avg_session_pct !== undefined) return "About " + fmtPct(s.avg_session_pct) + " of a 5-hour window per run";
  if (s.avg_tokens) return "About " + fmtTokens(s.avg_tokens) + " tokens per run";
  return "";
}

/** The account the last measured run used ("" its agent's own login). */
function perRunAccount(s: JobUsageSummary | null | undefined): string {
  const l = s?.last;
  return l && l.account && l.account !== "default" ? l.account_label || l.account : "";
}

export type LastResult = { tone: "ok" | "failed" | "muted" | "running"; text: string };

/** How the last run went, in a few words: "PR #305 opened", "3 tests failed",
 * "running now", "skipped Mon 9:00: still busy", "not run yet". */
export function lastResult(info: TemplateRunInfo, now: Date = new Date()): LastResult {
  const h = info.health;
  if (h && (h.state === "failed" || h.state === "did_not_start")) {
    const why = h.reason?.text || h.text.replace(/^(Failed|Didn't start):\s*/, "");
    return { tone: "failed", text: (h.state === "did_not_start" ? "Didn't start: " : "") + why };
  }
  if (h?.state === "running") return { tone: "running", text: "Running now" };
  if (lastRunFailed(info)) return { tone: "failed", text: info.last_error || "Last run failed" };
  if (h && h.missed > 0) return { tone: "failed", text: h.missed === 1 ? "A due time passed with no run" : h.missed + " due times passed with no run" };
  if (info.last_skip && (info.last_skip_at || 0) >= (info.last_at || 0))
    return { tone: "muted", text: "Skipped " + whenLabel(info.last_skip_at, now) + ": " + info.last_skip };
  if (h?.state === "succeeded" || info.last_at) return { tone: "ok", text: "Ran " + whenLabel(h?.at || info.last_at, now) };
  if (h?.state === "stopped") return { tone: "muted", text: "Stopped before the end" };
  return { tone: "muted", text: "Not run yet" };
}

// ---- Run now ▾ ------------------------------------------------------------------------

type RowActs = {
  /** Edit schedule… (a setup: its compact row; a route: its Starts row). */
  onSchedule(): void;
  onSkip(until: number): void;
  onPause(paused: boolean): void;
  /** Skip when usage is over: the percent to skip at (0 = off). */
  onUsageSkip?: (pct: number) => void;
  /** The percent it turns on at (Settings › New work › Schedule). */
  usageSkipDefault?: number;
  /** Edit… — the whole setup (a route has its Starts row instead). */
  onEdit?: () => void;
  /** null: it can't be deleted (a built-in route) — with why. */
  onDelete: (() => void) | null;
  busy: boolean;
};

/** "Skip when usage is over" turned on without a number (SPEC §8.4.2 [80%];
 * the server's USAGE_SKIP_DEFAULT). The person's own percent comes from
 * Settings › New work › Schedule (/api/config `schedule_usage_skip`, the
 * view's `usageSkipDefault`); this is what is used before it is known. */
export const USAGE_SKIP_DEFAULT = 80;

/** Run now ▾'s menu for a row on a timer (SPEC §8.4.2): Edit schedule…,
 * Skip next / Undo skip, Pause / Resume, Skip when usage is over, Edit…,
 * Delete. Pure, for the test. */
export function timerMenu(t: Template, info: TemplateRunInfo, acts: RowActs, now: Date = new Date()): MenuEntry[] {
  const paused = !!(t.schedule?.paused || info.paused);
  const skipping = !paused && info.skipping_at ? info.skipping_at : 0;
  const out: MenuEntry[] = [
    { id: "schedule", label: "Edit schedule…", icon: "schedule", detail: acts.onEdit ? "" : "in Routes", onSelect: acts.onSchedule },
  ];
  if (!paused && skipping)
    out.push({ id: "skip", label: "Undo skip", icon: "restart", detail: whenLabel(skipping, now), disabled: acts.busy ? "saving…" : undefined, onSelect: () => acts.onSkip(0) });
  else if (!paused && info.next_at)
    out.push({ id: "skip", label: "Skip next", icon: "chev-r", detail: whenLabel(info.next_at, now), disabled: acts.busy ? "saving…" : undefined, onSelect: () => acts.onSkip(Number(info.next_at)) });
  // A spent one-off has nothing left to pause: Edit schedule… runs it again.
  if (paused || !info.once_done)
    out.push({ id: "pause", label: paused ? "Resume" : "Pause", icon: paused ? "play" : "pause", disabled: acts.busy ? "saving…" : undefined, onSelect: () => acts.onPause(!paused) });
  // A scheduled run only: Run now, pressed by a person, never skips.
  const usageSkip = Number(t.schedule?.usage_skip) || 0;
  if (acts.onUsageSkip && !info.once_done) {
    const set = acts.onUsageSkip;
    const dflt = acts.usageSkipDefault || USAGE_SKIP_DEFAULT;
    out.push({
      id: "usage-skip",
      label: "Skip when usage is over " + (usageSkip || dflt) + "%",
      checked: usageSkip > 0,
      sub: usageSkip > 0 ? "A scheduled run waits for the next time when its account is that full" : undefined,
      disabled: acts.busy ? "saving…" : undefined,
      onSelect: () => set(usageSkip > 0 ? 0 : dflt),
    });
  }
  if (acts.onEdit) out.push({ id: "edit", label: "Edit…", icon: "edit", detail: "folder, agent, task", onSelect: acts.onEdit });
  out.push({ kind: "group" });
  out.push(
    acts.onDelete
      ? { id: "delete", label: "Delete…", icon: "trash", danger: true, onSelect: acts.onDelete }
      : { id: "delete", label: "Delete…", icon: "trash", disabled: "built in: Pause stops it" }
  );
  return out;
}

/** A saved setup with no timer: Schedule…, Edit…, Delete. Pure, for the test. */
export function setupMenu(acts: { onSchedule(): void; onEdit(): void; onDelete(): void }): MenuEntry[] {
  return [
    { id: "schedule", label: "Schedule…", icon: "schedule", detail: "every day, weekdays, once or on a cron", onSelect: acts.onSchedule },
    { id: "edit", label: "Edit…", icon: "edit", detail: "folder, agent, task", onSelect: acts.onEdit },
    { kind: "group" },
    { id: "delete", label: "Delete…", icon: "trash", danger: true, onSelect: acts.onDelete },
  ];
}

/** A split button: the action, and ▾ with the rest. */
function SplitRun({
  label,
  onRun,
  disabled,
  why,
  menuLabel,
  entries,
  primary,
}: {
  label: ReactNode;
  onRun(): void;
  disabled?: boolean;
  why?: string;
  menuLabel: string;
  entries: MenuEntry[];
  primary?: boolean;
}) {
  const m = useMenuTrigger<HTMLButtonElement>();
  return (
    <span className="scd-split">
      <Button size="sm" variant={primary ? "primary" : "secondary"} className="scd-run" disabled={disabled} title={why} onClick={onRun}>
        {label}
      </Button>
      <Button
        {...m.triggerProps}
        size="sm"
        variant={primary ? "primary" : "secondary"}
        className="scd-more"
        aria-label={menuLabel}
        title={menuLabel}
      >
        <Icon name="chev-d" size={12} />
      </Button>
      {m.open && <Menu {...m.menuProps} label={menuLabel} entries={entries} align="end" />}
    </span>
  );
}

/** A ▾ alone (a red row keeps its menu beside its two answers). */
function MoreMenu({ label, entries }: { label: string; entries: MenuEntry[] }) {
  const m = useMenuTrigger<HTMLButtonElement>();
  return (
    <>
      <Button {...m.triggerProps} size="sm" variant="ghost" className="scd-more scd-more-solo" aria-label={label} title={label}>
        <Icon name="chev-d" size={12} />
      </Button>
      {m.open && <Menu {...m.menuProps} label={label} entries={entries} align="end" />}
    </>
  );
}

// ---- the view -------------------------------------------------------------------------

export type ScheduledTabViewProps = ScheduleViewProps & {
  failures?: FailedRun[];
  /** The card's two answers in the chosen word set (Try again / Leave it). */
  words?: Pair;
  /** The failed run whose answer is being sent. */
  answering?: string;
  onTryAgain?: (f: FailedRun) => void;
  onLeave?: (f: FailedRun) => void;
  onOpenRun?: (f: FailedRun) => void;
  /** The failed run the tab opened on (its card's door): ringed, in view. */
  ring?: string;
  onScheduleTask?: () => void;
};

const NO_WORDS: Pair = buttonWords("scheduled_failure");

/** A delete question opens on "Keep it", never on the dialog (where Enter
 * runs Delete): ui/Confirm's own initialFocus, pointed at its Keep it button
 * once it is drawn (as SessionMenu's Delete… does). */
const KEEP_FOCUS = {
  get current() {
    if (typeof document === "undefined") return null;
    const all = document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel");
    return all[all.length - 1] ?? null;
  },
} as RefObject<HTMLElement | null>;

/** Markup only: everything it shows comes in as props. */
export function ScheduledTabView(p: ScheduledTabViewProps) {
  const { templates, ui, form, busy, loaded } = p;
  const runs = p.runs || { runs: {}, runs_here: true, runs_on: "" };
  const now = p.now || new Date();
  const words = p.words || NO_WORDS;
  const failures = p.failures || [];
  // The editor's folder browser takes Escape first (it puts the folder back).
  const escapeRef = useRef<(() => boolean) | null>(null);
  const infoFor = (t: Template): TemplateRunInfo => runs.runs[t.name.trim().toLowerCase()] || {};

  const failureOf = (e: ScheduleEntry): FailedRun | undefined =>
    e.kind === "template"
      ? failures.find((f) => f.template && f.template.trim().toLowerCase() === e.t.name.trim().toLowerCase())
      : failures.find((f) => f.planId === e.f.id);

  const entries = scheduleEntries(templates, runs, p.flyways);
  const plans = (p.flyways || []) as ScheduledFlyway[];
  const timed = (f: FlightPlan) => f.trigger?.kind === "schedule" && !!f.trigger.schedule;
  const bareStarred = starredRoutes(plans).filter((f) => !timed(f));
  const starredIds = new Set(bareStarred.map((f) => f.id));
  // A saved route whose Starts is "On a schedule" with no time yet, and not
  // in the picker: still listed, so nothing that was on Schedule goes missing.
  const untimedPlans = plans.filter((f) => f.trigger?.kind === "schedule" && !f.trigger.schedule && !starredIds.has(f.id));
  const bareSetups = templates.filter((t) => !hasSchedule(t));
  // A built-in seeded on a timer but never switched on (Nightly chores): an
  // example under Not scheduled, never counted, never warned about.
  const examples = plans.filter(isExampleRoute);
  const matched = new Set(entries.map(failureOf).filter(Boolean).map((f) => (f as FailedRun).key));
  const loose = failures.filter((f) => !matched.has(f.key));
  // Red rows first: a run that failed is the first thing to see.
  const timerRows = [...entries].sort((a, b) => Number(!!failureOf(b)) - Number(!!failureOf(a)));
  const elsewhere = !runs.runs_here && !!runs.runs_on;
  // What starts next, across setups and routes (paused ones never do).
  const up = nextAcross(templates, runs, p.flyways);
  const loadError = p.loadError || "";

  // Its card's door: the red row in view.
  const listRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!p.ring) return;
    const el = listRef.current?.querySelector<HTMLElement>('[data-run="' + CSS.escape(p.ring) + '"]');
    el?.scrollIntoView?.({ block: "center" });
  }, [p.ring, failures.length]);

  const discardRow = ui.discarding ? (
    <div className="tpl-confirm tpl-discard" role="alert">
      <span>Discard changes{ui.editing ? ` to “${ui.editing}”` : ""}?</span>
      <Button size="sm" onClick={() => p.dispatch({ t: "keep-editing" })}>
        Keep editing
      </Button>
      <Button size="sm" variant="danger" className="tpl-del" onClick={p.onDiscard}>
        Discard
      </Button>
    </div>
  ) : null;
  const editor = (
    <TemplateEditor
      form={form}
      onForm={p.onForm}
      error={ui.error}
      busy={busy}
      onSave={p.onSave}
      onCancel={() => p.dispatch({ t: "cancel" })}
      agents={p.agents}
      scheduleFocus={ui.editing !== null && p.scheduleFocus === true}
      tz={p.tz}
      cronPreview={p.cronPreview}
      runs={p.runs}
      folderSuggestions={p.folderSuggestions}
      homePath={p.homePath}
      escapeRef={escapeRef}
      installed={p.installed}
      githubConnected={p.githubConnected}
      errorReason={ui.reason}
      focusFolder={ui.focus === "folder"}
    />
  );

  /** A run's session: a link that focuses it while it exists, "(closed)"
   * once it's gone, plain text when nobody knows. */
  const sessionRef = (title: string): ReactNode => {
    const live = p.liveSessions;
    if (!live) return title;
    if (!live.has(title))
      return (
        <span className="tpl-session-gone">
          {title} <span className="muted">(closed)</span>
        </span>
      );
    return (
      <button type="button" className="linklike tpl-session-link" title={"Show “" + title + "”"} onClick={() => p.onOpenSession?.(title)}>
        {title}
      </button>
    );
  };
  const historyRow = (h: TemplateRunEntry): ReactNode => {
    const line = historyLine(h, now);
    if (!h.session || h.skipped || failedRow(h)) return line;
    const at = line.indexOf(" → " + h.session);
    if (at < 0) return line;
    return (
      <>
        {line.slice(0, at)} → {sessionRef(h.session)}
        {line.slice(at + 3 + h.session.length)}
      </>
    );
  };

  /** The fold under a row: how the last runs went (the full reason and its
   * fix), each run with its session, and what each run cost. */
  const fold = (info: TemplateRunInfo, usage: JobUsageSummary | undefined, t: Template) => {
    const health = healthLines(info.health, now);
    const history = info.history || [];
    if (!health.length && !history.length && !usage?.runs && !t.prompt) return null;
    return (
      <details className="scd-fold">
        <summary>{history.length ? "Recent runs (" + history.length + ")" : "Details"}</summary>
        {health.map((h, i) => (
          <div key={i} className={"tpl-health tpl-health-" + h.tone + (h.tone === "failed" ? " error" : h.tone === "muted" ? " muted" : "")}>
            {h.text}
          </div>
        ))}
        {history.length > 0 && (
          <ul className="scd-history">
            {history.map((h, i) => (
              <li key={i} className={failedRow(h) ? "error" : h.skipped ? "muted" : ""}>
                {historyRow(h)}
              </li>
            ))}
          </ul>
        )}
        {usage && <JobUsageLine summary={usage} now={now} />}
        {t.prompt && <div className="tpl-prompt">{t.prompt}</div>}
      </details>
    );
  };

  /** Try again / Leave it: the card's own two answers, in its words. */
  const answers = (f: FailedRun) => (
    <>
      {f.canLeave && (
        <Button size="sm" className="scd-leave" disabled={p.answering === f.key} onClick={() => p.onLeave?.(f)} title="Takes it off the list. Nothing runs">
          {words[1]}
        </Button>
      )}
      {f.canRun ? (
        <Button size="sm" variant="primary" className="scd-again" disabled={p.answering === f.key} onClick={() => p.onTryAgain?.(f)} title="Starts it now in a new session">
          {words[0]}
        </Button>
      ) : (
        f.canOpen && (
          <Button size="sm" variant="primary" className="scd-open" onClick={() => p.onOpenRun?.(f)} title="Open the session it left to see what happened">
            Open
          </Button>
        )
      )}
    </>
  );

  /** One row on a timer: a saved setup, or a saved route read as one. */
  const timerRow = (e: ScheduleEntry) => {
    const isPlan = e.kind === "plan";
    const read = isPlan ? planAsTemplate(e.f) : null;
    const t = read ? read.t : (e as Extract<ScheduleEntry, { kind: "template" }>).t;
    const info = read ? read.info : infoFor(t);
    const st: TemplateRunsStatus = read ? read.status : runs;
    const id = isPlan ? e.f.id : t.name;
    // A route read as a setup is named by its id: say its own name.
    const name = isPlan ? e.f.name : t.name;
    const failed = failureOf(e);
    const paused = !!(t.schedule?.paused || info.paused);
    const usage = p.jobUsage?.[isPlan ? jobKey("route", e.f.id) : jobKey("template", t.name)];
    const last = lastResult(info, now);
    const sick = !paused && (failed || lastRunFailed(info) || healthFailing(info.health));
    const editing = !isPlan && ui.editing === t.name;
    const schedOpen = editing && !!ui.scheduleOnly;
    // The folder question open in the row says it already.
    const noFolder = isPlan ? !(e.f.session?.repo_path || "").trim() && p.planFolder?.id !== e.f.id : !!runProblem(t);
    const running = isPlan ? p.runningPlan === e.f.id : p.running === t.name;
    const builtin = isPlan && !!e.f.builtin;
    const acts: RowActs = isPlan
      ? {
          onSchedule: () => p.onEditPlan?.(e.f),
          onSkip: (until) => p.onSkipPlan?.(e.f, until),
          onPause: (v) => p.onPausePlan?.(e.f, v),
          onUsageSkip: p.onUsageSkipPlan ? (pct) => p.onUsageSkipPlan?.(e.f, pct) : undefined,
          usageSkipDefault: p.usageSkipDefault,
          onDelete: builtin ? null : () => p.onAskDeletePlan?.(e.f),
          busy: p.planFlagging === e.f.id,
        }
      : {
          onSchedule: () => p.dispatch({ t: "schedule", name: t.name }),
          onSkip: (until) => p.onSkip?.(t.name, until),
          onPause: (v) => p.onPause?.(t.name, v),
          onUsageSkip: p.onUsageSkip ? (pct) => p.onUsageSkip?.(t.name, pct) : undefined,
          usageSkipDefault: p.usageSkipDefault,
          onEdit: () => p.dispatch({ t: "edit", name: t.name }),
          onDelete: () => p.dispatch({ t: "ask-delete", name: t.name }),
          busy: p.flagging === t.name,
        };
    const menu = timerMenu(t, info, acts, now);
    const menuLabel = "More for “" + name + "”";
    if (editing && !schedOpen)
      return (
        <div key={"edit:" + id} className="scd-edit tpl-card tpl-card-editing" data-name={t.name}>
          {discardRow}
          {editor}
        </div>
      );
    // Said once the costs have loaded (a row says nothing about them before).
    const per = p.jobUsage ? perRunWords(usage) : "";
    const account = perRunAccount(usage);
    return (
      <div
        key={(isPlan ? "plan:" : "tpl:") + id}
        className={"scd-row" + (failed ? " is-failed" : "") + (paused ? " is-paused" : "") + (failed && p.ring === failed.key ? " is-cur" : "")}
        data-name={isPlan ? undefined : t.name}
        data-plan={isPlan ? e.f.id : undefined}
        data-run={failed?.key}
      >
        <span className="scd-ico">
          {failed || sick ? <Icon name="st-failed" size={16} label={failed?.missed ? "Didn't start" : "Last run failed"} /> : <Icon name={isPlan ? "route" : "schedule"} size={16} />}
        </span>
        <span className="scd-t">
          {name}
          {paused && <span className="scd-chip">{STATE_WORDS.paused.label}</span>}
        </span>
        <span className="scd-m">
          <span className="scd-when">{templateScheduleLine(t, st, now) || "Not on a timer"}</span>
          {failed ? (
            <span className="scd-last is-failed">
              {/* The schedule line beside it already says "last run failed". */}
              <Icon name="x" size={12} /> {failed.missed ? "Didn't start: " : ""}
              {failed.line}
            </span>
          ) : (
            <span className={"scd-last is-" + last.tone}>
              {last.tone === "ok" && <Icon name="check" size={12} />}
              {last.tone === "failed" && <Icon name="x" size={12} />} {last.text}
              {last.tone === "ok" && info.last_session ? <> · {sessionRef(info.last_session)}</> : null}
            </span>
          )}
        </span>
        <span className="scd-m scd-m2">
          {per && (
            <span className="scd-cost" title={account ? "Measured on " + account : "Measured on each run, from your usage"}>
              {per}
            </span>
          )}
          {/* Where it will run, on every row (judge 10 newcomer 2: a task
              for acme-web showed no project anywhere). */}
          {!isPlan && t.repo_path && (
            <span className="scd-kind scd-in" title={t.repo_path}>
              {"in " + leafName(t.repo_path)}
            </span>
          )}
          {isPlan && (
            <span className="scd-kind" title={e.f.session?.repo_path || undefined}>
              {["Saved route", stopCount(e.f.steps.length), e.f.session?.repo_path ? leafName(e.f.session.repo_path) : "", e.f.session?.program || ""].filter(Boolean).join(" · ")}
            </span>
          )}
          {noFolder && (
            <span className="tpl-needs">
              This one needs a folder of its own to run.{" "}
              <button
                type="button"
                className="linklike"
                onClick={() => (isPlan ? p.onRunPlan?.(e.f) : p.dispatch({ t: "edit", name: t.name, focus: "folder" }))}
              >
                {isPlan ? "Pick one" : "Add one"}
              </button>
            </span>
          )}
        </span>
        <span className="scd-a">
          {failed ? (
            <>
              {answers(failed)}
              <MoreMenu label={menuLabel} entries={menu} />
            </>
          ) : (
            <SplitRun
              label={running ? "Starting…" : "Run now"}
              onRun={() => (isPlan ? p.onRunPlan?.(e.f) : p.onRun?.(t.name))}
              disabled={(!isPlan && !!runProblem(t)) || !!p.running || !!p.runningPlan}
              why={!isPlan && runProblem(t) ? "Run now needs a folder" : "Starts a new session now"}
              menuLabel={menuLabel}
              entries={menu}
            />
          )}
        </span>
        {schedOpen && (
          <div className="scd-under tpl-sched-row">
            {discardRow}
            <ScheduleEditor
              form={form}
              onForm={p.onForm}
              error={ui.error}
              busy={busy}
              onSave={p.onSave}
              onCancel={() => p.dispatch({ t: "cancel" })}
              onStop={hasSchedule(t) ? p.onStopSchedule : undefined}
              onEdit={() => p.dispatch({ t: "edit", name: t.name })}
              tz={p.tz}
              cronPreview={p.cronPreview}
              runs={p.runs}
            />
          </div>
        )}
        {isPlan && folderRow(e.f)}
        <div className="scd-under">{fold(info, usage, t)}</div>
      </div>
    );
  };

  /** A failed run with no row of its own (the setup is gone, or several due
   * times passed): its card's two answers, here too. */
  const looseRow = (f: FailedRun) => (
    <div key={"run:" + f.key} className={"scd-row is-failed" + (p.ring === f.key ? " is-cur" : "")} data-run={f.key}>
      <span className="scd-ico">
        <Icon name="st-failed" size={16} label={f.missed ? "Didn't start" : "Last run failed"} />
      </span>
      <span className="scd-t">{f.name}</span>
      <span className="scd-m">
        <span className="scd-last is-failed">
          <Icon name="x" size={12} /> {f.missed ? "Didn't start: " : ""}
          {f.line}
        </span>
      </span>
      <span className="scd-a">{answers(f)}</span>
    </div>
  );

  /** Run now on a saved route with no repository asks where, in the row. */
  function folderRow(f: ScheduledFlyway) {
    const pf = p.planFolder;
    if (!pf || pf.id !== f.id) return null;
    const running = p.runningPlan === f.id;
    return (
      <div className="scd-under tpl-sched-row sch-plan-folder">
        <form
          className="tpl-editor tpl-sched-editor"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (pf.path.trim()) p.onRunPlanIn?.(f, pf.path.trim(), pf.keep);
          }}
        >
          <label className="sch-plan-folder-label" htmlFor={"sch-plan-folder-" + f.id}>
            Which folder should it start in?
          </label>
          <PathField
            id={"sch-plan-folder-" + f.id}
            value={pf.path}
            placeholder="A folder, usually a git repository"
            pickerTitle={"The folder “" + f.name + "” starts its session in"}
            onChange={(v) => p.onPlanFolder?.({ path: v })}
          />
          <label className="check sch-plan-keep">
            <input type="checkbox" checked={pf.keep} onChange={(ev) => p.onPlanFolder?.({ keep: ev.target.checked })} />
            Keep it for its scheduled runs too
          </label>
          <div className="tpl-row-actions">
            <Button onClick={() => p.onPlanFolder?.(null)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={!pf.path.trim() || running}>
              {running ? "Starting…" : "Run now"}
            </Button>
          </div>
        </form>
      </div>
    );
  }

  /** A saved setup with no timer: Run now ▾ (Schedule… · Edit… · Delete). */
  const setupRow = (t: Template) => {
    if (ui.editing === t.name && !ui.scheduleOnly)
      return (
        <div key={"edit:" + t.name} className="scd-edit tpl-card tpl-card-editing" data-name={t.name}>
          {discardRow}
          {editor}
        </div>
      );
    const info = infoFor(t);
    const schedOpen = ui.editing === t.name && !!ui.scheduleOnly;
    const last = lastResult(info, now);
    const meta = [t.repo_path ? leafName(t.repo_path) : "", t.program || ""].filter(Boolean).join(" · ");
    return (
      <div key={"tpl:" + t.name} className="scd-row" data-name={t.name}>
        <span className="scd-ico">
          <Icon name="play" size={16} />
        </span>
        <span className="scd-t">{t.name}</span>
        <span className="scd-m">
          {meta && <span title={t.repo_path || undefined}>{meta}</span>}
          {info.last_at || info.health ? <span className={"scd-last is-" + last.tone}>{last.text}</span> : null}
          {runProblem(t) && (
            <span className="tpl-needs">
              This one needs a folder of its own to run.{" "}
              <button type="button" className="linklike" onClick={() => p.dispatch({ t: "edit", name: t.name, focus: "folder" })}>
                Add one
              </button>
            </span>
          )}
        </span>
        <span className="scd-a">
          <SplitRun
            label={p.running === t.name ? "Starting…" : "Run now"}
            onRun={() => p.onRun?.(t.name)}
            disabled={!!runProblem(t) || !!p.running}
            why={runProblem(t) ? "Run now needs a folder" : "Starts a new session now"}
            menuLabel={"More for “" + t.name + "”"}
            entries={setupMenu({
              onSchedule: () => p.dispatch({ t: "schedule", name: t.name }),
              onEdit: () => p.dispatch({ t: "edit", name: t.name }),
              onDelete: () => p.dispatch({ t: "ask-delete", name: t.name }),
            })}
          />
        </span>
        {schedOpen && (
          <div className="scd-under tpl-sched-row">
            {discardRow}
            <ScheduleEditor
              form={form}
              onForm={p.onForm}
              error={ui.error}
              busy={busy}
              onSave={p.onSave}
              onCancel={() => p.dispatch({ t: "cancel" })}
              onEdit={() => p.dispatch({ t: "edit", name: t.name })}
              tz={p.tz}
              cronPreview={p.cronPreview}
              runs={p.runs}
            />
          </div>
        )}
      </div>
    );
  };

  /** A saved route with no timer: Schedule… opens its Starts row. */
  const routeRow = (f: ScheduledFlyway) => (
    <div key={"plan:" + f.id} className="scd-row" data-plan={f.id}>
      <span className="scd-ico">
        <Icon name="route" size={16} />
      </span>
      <span className="scd-t">{f.name}</span>
      <span className="scd-m">{stopCount(f.steps.length) + " · " + routeStarts(f)}</span>
      <span className="scd-a">
        <Button size="sm" variant="quiet" className="scd-sched" onClick={() => p.onEditPlan?.(f)} title="Give it a time in its Starts row, then switch it on">
          {f.trigger?.kind === "schedule" ? "Pick a time" : "Schedule…"}
        </Button>
      </span>
    </div>
  );

  /** A built-in example (isExampleRoute): what it would do, and Set it up
   * (its Starts row on Routes › Saved: a folder, then switch it on). Plain,
   * with no warning: the person never made it. */
  const exampleRow = (f: ScheduledFlyway) => (
    <div key={"example:" + f.id} className="scd-row is-example" data-plan={f.id}>
      <span className="scd-ico">
        <Icon name="route" size={16} />
      </span>
      <span className="scd-t">
        {f.name}
        <span className="scd-chip">Example · off</span>
      </span>
      <span className="scd-m">{f.description || stopCount(f.steps.length)}</span>
      <span className="scd-a">
        <Button size="sm" variant="quiet" className="scd-sched scd-setup" onClick={() => p.onEditPlan?.(f)} title="Pick its folder and its time in its Starts row, then switch it on">
          Set it up
        </Button>
      </span>
    </div>
  );

  // The two questions: a setup's Delete (the reducer's `confirming`) and a
  // saved route's (`planDelete`). ui/Confirm: focus lands on Keep it.
  const askTpl = ui.confirming ? templates.find((x) => x.name === ui.confirming) : undefined;
  const askPlan = p.planDelete ? plans.find((x) => x.id === p.planDelete?.id) : undefined;

  const scheduleTask = useMenuTrigger<HTMLButtonElement>();
  const n = entries.length;
  const onEscape = () => {
    if (ui.discarding) {
      p.dispatch({ t: "keep-editing" });
      return true;
    }
    if (ui.editing !== null && escapeRef.current?.()) return true;
    if (ui.editing === null && !ui.confirming) return false;
    p.dispatch(ui.editing !== null ? { t: "dismiss" } : { t: "cancel" });
    return true;
  };
  // The page is the host: it asks the tab about Escape (IncomingTab).
  embeddedGuard.current = { escape: onEscape, dirty: () => !!p.dirty };

  return (
    <section className="inc-body scd-tab" id="incoming-scheduled" aria-labelledby="incoming-title">
      <IncomingHead
        pill={n > 0 ? n + " scheduled" : undefined}
        line="Everything here starts a new session by itself on a timer, or now with Run now. To tell a session that is already running, write @ and its name in the top box."
      />
      {elsewhere ? (
        <p className="scd-note" id="schedule-elsewhere">
          Schedules start on <strong>{runs.runs_on}</strong>, the computer that runs schedules.
        </p>
      ) : (
        up && (
          <p className="scd-note" id="schedule-next">
            Next: <strong>{up.name}</strong> {inLabel(up.at, now)}, {whenLabel(up.at, now)}
          </p>
        )
      )}
      {loadError && (
        <p className="error scd-load-error" role="alert">
          Couldn't load what's on a timer. {loadError}{" "}
          {p.onRetryLoad && (
            <button type="button" className="linklike" id="templates-retry" onClick={p.onRetryLoad}>
              Read them again
            </button>
          )}
        </p>
      )}
      <div className="scd-list" id="schedule-list" ref={listRef}>
        <h2 className="scd-head" id="schedule-scheduled">
          <Icon name="schedule" size={14} /> On a timer
          {n > 0 && <span className="scd-count">{n}</span>}
        </h2>
        {loose.map(looseRow)}
        {timerRows.map(timerRow)}
        {!loaded && !loadError && n === 0 && <p className="scd-none muted">Loading…</p>}
        {loaded && n === 0 && !loose.length && (
          <p className="scd-none muted" id="schedule-empty">
            Nothing starts on a timer yet. Schedule a task, or give a saved route a time below.
          </p>
        )}
        {ui.editing === "" && (
          <div className="scd-edit tpl-card tpl-card-editing tpl-card-new">
            {discardRow}
            {editor}
          </div>
        )}
        <span className="scd-split scd-add">
          <Button variant="quiet" icon="plus" id="schedule-task" data-tour="schedule-new" onClick={p.onScheduleTask}>
            Schedule a task
          </Button>
          <Button {...scheduleTask.triggerProps} variant="quiet" className="scd-more" aria-label="More ways to schedule" title="More ways to schedule">
            <Icon name="chev-d" size={12} />
          </Button>
          {scheduleTask.open && (
            <Menu
              {...scheduleTask.menuProps}
              label="More ways to schedule"
              entries={[
                { id: "task", label: "Schedule a task", icon: "schedule", detail: "in New", onSelect: () => p.onScheduleTask?.() },
                { id: "setup", label: "Set one up with every option…", icon: "edit", detail: "folder, agent, task, when", onSelect: () => p.dispatch({ t: "new" }) },
              ]}
            />
          )}
        </span>

        {bareStarred.length > 0 && (
          <>
            <h2 className="scd-head" id="schedule-routes">
              <Icon name="route" size={14} /> Saved routes with no timer
              <span className="scd-head-hint">give one a time and it starts by itself</span>
            </h2>
            {bareStarred.map(routeRow)}
          </>
        )}
        {bareSetups.length + untimedPlans.length + examples.length > 0 && (
          <>
            <h2 className="scd-head" id="schedule-saved">
              <Icon name="play" size={14} /> Not scheduled
              {bareSetups.length + untimedPlans.length > 0 && <span className="scd-count">{bareSetups.length + untimedPlans.length}</span>}
              <span className="scd-head-hint">Run now, or schedule one</span>
            </h2>
            {bareSetups.map(setupRow)}
            {untimedPlans.map(routeRow)}
            {examples.map(exampleRow)}
          </>
        )}
      </div>
      {askTpl && (
        <Confirm
          title={"Delete “" + askTpl.name + "”?"}
          body={
            (hasSchedule(askTpl) ? "It stops starting on its timer. " : "") +
            "Sessions it started stay." +
            (p.otherDevices ? " This also removes it from your other linked computers." : "")
          }
          verb={busy ? "Deleting…" : "Delete"}
          destructive
          initialFocus={KEEP_FOCUS}
          onConfirm={() => p.onDelete(askTpl.name)}
          onCancel={() => p.dispatch({ t: "cancel" })}
        >
          {ui.error ? <p className="error">{ui.error}</p> : null}
        </Confirm>
      )}
      {askPlan && p.planDelete && (
        <Confirm
          title={"Delete the route “" + askPlan.name + "”?"}
          body="Its schedule goes with it. Sessions it started stay."
          verb={p.planDelete.busy ? "Deleting…" : "Delete route"}
          destructive
          initialFocus={KEEP_FOCUS}
          onConfirm={() => p.onDeletePlan?.(askPlan)}
          onCancel={() => p.onAskDeletePlan?.(null)}
        >
          {p.planDelete.error ? <p className="error">{p.planDelete.error}</p> : null}
        </Confirm>
      )}
    </section>
  );
}

// ---- the tab ---------------------------------------------------------------------------

/** The tab: the schedule's state (useSchedule), the failed runs, and the
 * card's two answers. `target` is the store's `dialogTarget` ("scheduled",
 * "scheduled:run:<key>", "scheduled:<schedule link>"). */
export function ScheduledTab({ target }: { target: string | null }) {
  const { run, link } = readScheduledTarget(target);
  const sched = useSchedule(link);
  const failures = useScheduledFailures();
  const set = useCardWordSet();
  const [answering, setAnswering] = useState("");
  // Came from New (a template chip's Schedule…, Save as template's toast):
  // leaving the page hands the person back to New as they left it.
  const fromNew = readTemplatesTarget(link).fromNew;
  useEffect(
    () => () => {
      embeddedGuard.current = null;
      if (fromNew && !useUi.getState().openDialog) {
        newSessionResume.keep = true;
        useUi.getState().openDialogFor("new-session");
      }
    },
    [fromNew]
  );
  const answer = (f: FailedRun, key: "run_now" | "dismiss") => {
    setAnswering(f.key);
    void doWaitAction(key, f.w, "", "").finally(() => setAnswering(""));
  };
  return (
    <ScheduledTabView
      {...sched}
      failures={failures}
      words={buttonWords("scheduled_failure", set)}
      answering={answering}
      onTryAgain={(f) => answer(f, "run_now")}
      onLeave={(f) => answer(f, "dismiss")}
      onOpenRun={(f) => sched.onOpenSession?.(f.session)}
      ring={run}
      onScheduleTask={scheduleATask}
    />
  );
}
