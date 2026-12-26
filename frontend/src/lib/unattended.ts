/** Runs that started by themselves and didn't succeed (backend
 * core/unattended.py; docs/web-api.md "Unattended runs"), and moving a
 * route on that runs on another of your devices (core/session_route.py).
 *
 * The reason travels on the session row's `flight.failure` (a route), on a
 * `run.unattended_failed` event (the toast, the bell, the desktop
 * notification) and on an Outbox waiting row of kind `unattended` (a
 * schedule that didn't start: no route to run again). Pure helpers here; the
 * components draw them. */

import { ApiError, instApi, api } from "../api/client";
import { relTime } from "./format";
import { whenLabel } from "./templates";

/** Why a run didn't succeed — the same shape everywhere. */
export interface RunFailure {
  /** signed_out | dialog | usage_limit | billing | agent_error |
   * start_failed | agent_missing | folder_missing | refused | step_failed |
   * stalled | nothing_done | missed | device_offline | ticket_failed |
   * trigger_error */
  code: string;
  /** "Couldn't start: Claude is logged out on ethans-mac-mini". */
  text: string;
  /** "Log in there, then Run it again". */
  fix: string;
  /** What Run it again (or Run it now) does. */
  retry: string;
  /** The stop it failed at ("" none). */
  step: string;
  /** When it failed (epoch s). */
  at: number;
  /** The device it ran on ("" this one). */
  device: string;
  source?: string;
}

/** One unattended run that didn't succeed (GET /api/unattended). */
export interface UnattendedItem {
  key: string;
  kind: "flight" | "template" | "plan" | "trigger" | "ticket" | "missed" | string;
  name: string;
  by: string;
  session: string;
  device: string;
  flight: string;
  plan_id: string;
  template: string;
  reason: RunFailure;
  at: number;
  state: "open" | "cleared";
  push: boolean;
  origin: string;
  action: { kind: "retry" | "run_plan" | "run_template" | "open" | "intake" | "schedule" | "none" | string; [k: string]: unknown };
  /** Schedules missed while this device was asleep or off: one item listing
   * them, never announced (no toast, OS notification or push). */
  quiet?: boolean;
  runs?: Array<{ kind: string; key: string; name: string; due: number }>;
  /** On the event only: the headline and "reason — fix". */
  title?: string;
  detail?: string;
}

/** The facts a detail pane lists for a failure: what failed, why, when, what
 * Run it again does, the fix. Empty lines are left out. */
export function failureFacts(f: RunFailure | null | undefined, now = Date.now() / 1000): Array<{ label: string; text: string }> {
  if (!f || !f.text) return [];
  const out: Array<{ label: string; text: string }> = [{ label: "What happened", text: f.text }];
  if (f.step) out.push({ label: "Stopped at", text: f.step });
  if (f.at) out.push({ label: "When", text: whenWords(f.at, now) });
  if (f.fix) out.push({ label: "What to do", text: f.fix });
  if (f.retry) out.push({ label: "Run it again", text: f.retry });
  return out;
}

/** "at 09:02 (3 h ago)" — the clock and how long ago. */
export function whenWords(at: number, now = Date.now() / 1000): string {
  const d = new Date(at * 1000);
  const clock = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const day = new Date(now * 1000).toDateString() === d.toDateString() ? "" : d.toLocaleDateString([], { weekday: "short" }) + " ";
  return day + clock + " (" + relTime(at, { now }) + ")";
}

/** The one line a card or a row says: the reason, then the fix. */
export function failureLine(f: RunFailure | null | undefined): string {
  if (!f || !f.text) return "";
  return f.fix ? f.text + " — " + f.fix : f.text;
}

/** A row's route failure (`flight.failure`), or null. */
export function rowFailure(inst: { flight?: { failure?: RunFailure | null } | null } | null | undefined): RunFailure | null {
  const f = inst?.flight?.failure;
  return f && f.text ? f : null;
}

// --- A route on another of your devices --------------------------------------

/** What a card may ask of a route on another device (core.session_route). */
export type RouteVerb = "retry" | "skip" | "done" | "resume" | "skip_paused";

/** The plain sentence for a route action that didn't land on `device`:
 *  - not reachable (the proxy's 502, or no answer at all): try again later;
 *  - an older server there (a bare 404 without our `error` word): update it;
 *  - the server's own words otherwise ("That stop has moved on…"). */
export function routeActionError(err: unknown, device: string): string {
  const where = device || "that computer";
  if (err instanceof ApiError) {
    const body = (err.body && typeof err.body === "object" ? err.body : {}) as { error?: unknown; detail?: unknown };
    if (err.status === 0 || err.status === 502 || err.status === 504)
      return "Couldn't reach " + where + ": it isn't answering. Try again when it's back";
    if (err.status === 404 && !body.error) return where + " needs updating before it can be moved on from here — open the session there for now";
    if (typeof body.detail === "string" && body.detail) return body.detail;
    if (typeof body.error === "string" && body.error) return body.error;
    return err.message;
  }
  return err instanceof Error ? err.message : String(err);
}

/** Move `title`'s own route on where it runs — here, or on the device in a
 * `<device>::<title>` — guarded by the stop the card showed (`step`). */
export function routeAction(title: string, verb: RouteVerb, step = "", note = ""): Promise<unknown> {
  return instApi(title, "/route/" + verb, { json: { step, ...(note ? { note } : {}) } });
}

/** Run it now / Dismiss on an unattended item (POST /api/unattended/{key}/…). */
export function unattendedAct(key: string, what: "run" | "dismiss"): Promise<{ started?: string }> {
  return api<{ started?: string }>("/api/unattended/" + encodeURIComponent(key) + "/" + what, { method: "POST" });
}

/** What an Outbox waiting row of kind `unattended` carries. */
export interface UnattendedWaiting {
  key: string;
  name: string;
  by: string;
  device: string;
  reason: RunFailure;
  action: UnattendedItem["action"];
}

/** A run a schedule started (a saved setup's or a saved route's timer, or
 * a due time that passed with no run): its card opens Incoming › Scheduled,
 * where it is a red row at the top (SPEC §8.4.2). */
export function isScheduledRun(u: Pick<UnattendedWaiting, "by"> | null | undefined): boolean {
  return u?.by === "schedule";
}

/** Its notify rule's id (backend addons/notify.py, Settings → Notifications). */
export const UNATTENDED_RULE = "unattended_failed";

/** The toast / desktop notification for a `run.unattended_failed` event:
 * the headline and "reason — fix". None for a quiet item (missed while this
 * device was away): it waits in Decisions and the bell instead. */
export function unattendedNote(data: Partial<UnattendedItem> | null | undefined): { title: string; body: string } | null {
  if (!data || !data.reason?.text || data.quiet) return null;
  return { title: data.title || "A scheduled run didn't succeed", body: data.detail || failureLine(data.reason) };
}

// --- A schedule's health (the Schedule dialog, the CLI's columns) -----------

/** A schedule's last outcome (backend core/unattended `health`). */
export interface RunHealth {
  state: "running" | "succeeded" | "failed" | "did_not_start" | "skipped" | "stopped" | "none" | string;
  at: number | null;
  text: string;
  reason?: RunFailure | null;
  /** Due times in the last day that passed with no run. */
  missed: number;
  missed_at?: number;
}

/** The lines a Schedule card says about its health, worst first: a failed
 * or unstarted last run (with the reason and the fix), the due times that
 * passed with no run. `tone` failed marks the card. A good or running last
 * run is one quiet line; a skip and "never ran" are left to the card's own
 * lines (null). */
export function healthLines(h: RunHealth | null | undefined, now: Date = new Date()): Array<{ text: string; tone: "failed" | "ok" | "running" | "muted" }> {
  if (!h) return [];
  const out: Array<{ text: string; tone: "failed" | "ok" | "running" | "muted" }> = [];
  const when = h.at ? " " + whenLabel(h.at, now) : "";
  const why = h.reason?.text || h.text.replace(/^(Failed|Didn't start):\s*/, "");
  const fix = h.reason?.fix ? " — " + h.reason.fix : "";
  if (h.state === "failed") out.push({ text: "Last run failed" + when + ": " + why + fix, tone: "failed" });
  else if (h.state === "did_not_start") out.push({ text: "Last run didn't start" + when + ": " + why + fix, tone: "failed" });
  else if (h.state === "running") out.push({ text: h.text + (when ? " · started" + when : ""), tone: "running" });
  else if (h.state === "succeeded") out.push({ text: "Last run " + (h.text === "Succeeded" ? "succeeded" : "ran") + when, tone: "ok" });
  else if (h.state === "stopped") out.push({ text: "Last run stopped before the end" + when, tone: "muted" });
  if (h.missed > 0) {
    const last = h.missed_at ? " (last " + whenLabel(h.missed_at, now) + ")" : "";
    const words = h.missed === 1 ? "A due time passed with no run" : h.missed + " due times passed with no run";
    const reason = h.reason && (h.reason.code === "missed" || h.reason.code === "device_offline") ? ": " + h.reason.text : "";
    out.push({ text: words + last + reason, tone: "failed" });
  }
  return out;
}

/** The card is marked failing: its last run failed or didn't start, or a
 * due time passed with no run. */
export function healthFailing(h: RunHealth | null | undefined): boolean {
  return !!h && (h.state === "failed" || h.state === "did_not_start" || h.missed > 0);
}

/** The health says how the last run went (the card's own "Last run …" line
 * then stays out). */
export function healthTellsLast(h: RunHealth | null | undefined): boolean {
  return !!h && ["failed", "did_not_start", "running", "succeeded", "stopped"].includes(h.state);
}

/** Who started a run, as the headline says it (backend unattended BY_WORDS). */
const BY_WORDS: Record<string, string> = {
  schedule: "scheduled",
  main_push: "branch-watch",
  main_red: "failing-checks",
  hook: "webhook",
  intake: "ticket pipeline",
};

/** "Scheduled run of “Weekly post” didn't succeed" — the card's headline,
 * the same words as the notification (backend unattended `title_line`). */
export function runHeadline(by: string | undefined, name: string, f?: Pick<RunFailure, "code"> | null): string {
  const w = BY_WORDS[by || ""] || "automatic";
  const head = w.charAt(0).toUpperCase() + w.slice(1) + " run" + (name ? " of “" + name + "”" : "");
  return head + (f?.code === "missed" || f?.code === "device_offline" ? " didn't start" : " didn't succeed");
}
