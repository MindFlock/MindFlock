/** A session's pull request, check by check — the data behind the pane's
 * checks row (components/checks/PaneChecksStrip).
 *
 * The server does the work (backend/web/core/pr_checks.py, pr_watch.py;
 * docs/web-api.md "PR checks and PR watch"): one row per check, the end of
 * a failed GitHub Actions job's log, the unresolved review threads, the one
 * next step, and the PR watch. This file is the routes, their shapes, and
 * `checksStripView` — what the row says and which buttons it shows, pure so
 * it is pinned in tests. */

import { api } from "../api/client";
import type { Instance } from "../api/types";

export type CheckState = "failed" | "pending" | "passed" | "skipped";

export interface CheckRow {
  /** "c<check run id>" or "s<status id>": what /pr-checks/log takes. */
  id: string;
  kind: "check" | "status";
  name: string;
  state: CheckState | string;
  /** GitHub's word: failure, timed_out, success, skipped, in_progress… */
  conclusion: string;
  /** How long it ran (still running: so far); null when GitHub doesn't say. */
  seconds: number | null;
  url: string;
  /** "GitHub Actions", or the app that posted it ("" for a status). */
  app: string;
  /** The Actions job behind it — only these have a log here. */
  job_id: number | null;
  /** The check's own one-line title / a status's description. */
  summary: string;
}

export interface ChecksSummary {
  verdict: "ok" | "failed" | "pending" | "none" | "unknown" | string;
  total: number;
  failed: number;
  pending: number;
  passed: number;
  skipped: number;
}

/** One of the server's closed set (pr_checks.NEXT_STEPS). */
export type NextStepId =
  | "none"
  | "wait"
  | "resolve_conflicts"
  | "fix_commit"
  | "commit"
  | "add_remote"
  | "pull"
  | "push"
  | "open_pr"
  | "update_branch"
  | "fix_checks"
  | "resolve_comments"
  | "merge"
  | "done";

export interface NextStepDoc {
  step: NextStepId | string;
  label: string;
  why: string;
}

export interface PrWatch {
  mode: "off" | "once" | "standing" | string;
  events?: string[];
  since?: number;
  until?: number;
  by?: string;
  notes?: { at: number; key: string; text: string }[];
  parked?: number;
}

/** One unresolved review thread on the strip (backend pr_checks.thread_rows):
 * where it is in the code, its page on the code host, who said what. */
export interface ReviewThreadRow {
  path: string;
  line: number | null;
  url: string;
  author: string;
  text: string;
}

export interface PrChecksDoc {
  title: string;
  branch: string;
  pr: { number: number | null; url: string; state: string; head: string; base: string } | null;
  head_sha: string;
  checks: CheckRow[];
  summary: ChecksSummary;
  /** null: no open PR; unresolved null: couldn't read them (error says why). */
  comments: { unresolved: number | null; error: string; threads?: ReviewThreadRow[] } | null;
  conflicts: string[];
  next_step: NextStepDoc;
  watch: PrWatch | null;
  /** Set when the checks couldn't be read at all. */
  why: string;
  rate_limited_until: number;
  fetched_at: number;
}

const inst = (title: string) => "/api/instances/" + encodeURIComponent(title);

export function fetchPrChecks(title: string, force = false): Promise<PrChecksDoc> {
  return api<PrChecksDoc>(inst(title) + "/pr-checks" + (force ? "?force=1" : ""));
}

export function fetchCheckLog(title: string, id: string): Promise<{ id: string; tail: string; error: string }> {
  return api(inst(title) + "/pr-checks/log?id=" + encodeURIComponent(id));
}

/** Queue the Fix checks prompt (failed checks + the ends of their logs). */
export function fixChecks(title: string): Promise<{ queued: boolean; checks: number; held?: boolean }> {
  return api(inst(title) + "/pr-checks/fix", { method: "POST" });
}

/** Queue the Resolve comments prompt (unresolved review threads). */
export function resolveComments(title: string): Promise<{ queued: boolean; threads: number; held?: boolean }> {
  return api(inst(title) + "/pr-comments/resolve", { method: "POST" });
}

export function setPrWatch(title: string, mode: "off" | "once" | "standing"): Promise<PrWatch> {
  return api<PrWatch>(inst(title) + "/pr-watch", { method: "POST", json: { mode, by: "person" } });
}

/** Whether the pane shows the checks row: a session with an open PR. */
export function checksRowShown(i: Partial<Pick<Instance, "stage" | "merge_state" | "pr_url">>): boolean {
  return i.stage === "pr";
}

/** "45s", "3m 05s", "1h 02m" — a check's duration; "" when unknown. */
export function durationWord(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !isFinite(seconds) || seconds < 0) return "";
  const s = Math.floor(seconds);
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m " + String(s % 60).padStart(2, "0") + "s";
  return Math.floor(s / 3600) + "h " + String(Math.floor((s % 3600) / 60)).padStart(2, "0") + "m";
}

/** The mark a check row wears (an icon name, or a character; components/Mark
 * draws either); the word stays beside it for screen readers. */
export function checkGlyph(state: string): string {
  return state === "failed" ? "st-failed" : state === "pending" ? "…" : state === "passed" ? "check" : "–";
}

export type ChecksActionKey = "fix" | "resolve" | "watch" | "details";

export interface ChecksAction {
  key: ChecksActionKey;
  label: string;
  title: string;
  primary?: boolean;
  pressed?: boolean;
}

export interface ChecksStripView {
  tone: "failed" | "pending" | "ok" | "quiet";
  glyph: string;
  line: string;
  /** "Next: Fix checks" — the one thing to do on the branch, or "". */
  next: string;
  nextTitle: string;
  actions: ChecksAction[];
}

function plural(n: number, one: string): string {
  return n + " " + one + (n === 1 ? "" : "s");
}

/** What the checks row says and offers. `doc` absent = still loading: the
 * row falls back to the verdict the session row already carries. */
export function checksStripView(
  doc: PrChecksDoc | null | undefined,
  fallbackVerdict = "",
  open = false,
): ChecksStripView {
  const s = doc?.summary;
  const verdict = s?.verdict || fallbackVerdict || "unknown";
  const failedRows = (doc?.checks || []).filter((r) => r.state === "failed");
  const unresolved = doc?.comments?.unresolved ?? null;
  let line: string;
  if (doc?.why) line = "Checks: " + doc.why;
  else if (!s) line = verdict === "failed" ? "Checks failing" : verdict === "pending" ? "Checks running" : verdict === "ok" ? "Checks passed" : "Checks";
  else if (verdict === "failed") {
    const names = failedRows.slice(0, 2).map((r) => r.name).join(", ");
    line = plural(s.failed, "check") + " failing" + (names ? ": " + names + (failedRows.length > 2 ? "…" : "") : "") + " · " + s.passed + " of " + s.total + " passed";
  } else if (verdict === "pending") line = plural(s.pending, "check") + " running · " + s.passed + " of " + s.total + " passed";
  else if (verdict === "ok") line = "All " + plural(s.total, "check") + " passed";
  else if (verdict === "none") line = "No checks report on this PR";
  else line = "Checks";
  if (unresolved) line += " · " + plural(unresolved, "review thread") + " open";
  const tone: ChecksStripView["tone"] = verdict === "failed" ? "failed" : verdict === "pending" ? "pending" : verdict === "ok" ? "ok" : "quiet";
  const glyph = verdict === "failed" ? "st-failed" : verdict === "pending" ? "…" : verdict === "ok" ? "check" : "·";
  const ns = doc?.next_step;
  const showNext = !!ns && !!ns.label && ns.step !== "none" && ns.step !== "fix_checks" && ns.step !== "resolve_comments";
  const actions: ChecksAction[] = [];
  if (failedRows.length) {
    actions.push({
      key: "fix",
      label: "Fix checks",
      title: "Send the agent the failed checks and the end of each log (first 5) — delivered when its turn ends",
      primary: ns?.step === "fix_checks",
    });
  }
  if (unresolved) {
    actions.push({
      key: "resolve",
      label: "Resolve comments",
      title: "Send the agent the unresolved review threads — delivered when its turn ends",
      primary: ns?.step === "resolve_comments",
    });
  }
  const watching = !!doc?.watch && doc.watch.mode !== "off";
  if (doc) {
    actions.push({
      key: "watch",
      label: watching ? "Watching" : "Watch",
      title: watching
        ? "The agent hears when CI finishes, the PR conflicts, merges or gets a review — between its turns. Click to stop"
        : "Tell the agent when CI finishes, the PR conflicts, merges or gets a review — a short note between its turns",
      pressed: watching,
    });
  }
  if (doc && doc.checks.length) {
    actions.push({ key: "details", label: open ? "Hide" : "Checks", title: open ? "Hide the checks" : "Each check, how long it took, its link", pressed: open });
  }
  return {
    tone,
    glyph,
    line,
    next: showNext ? "Next: " + ns!.label : "",
    nextTitle: showNext ? ns!.why : "",
    actions,
  };
}

/** How often the row re-reads: GitHub is asked at most this often by the
 * server's cache anyway; a running check is worth watching sooner. */
export function checksRefetchMs(doc: PrChecksDoc | null | undefined): number {
  return doc?.summary?.verdict === "pending" ? 20_000 : 120_000;
}
