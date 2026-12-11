/** The "Couldn't do" list (backend core/couldnt_do.py, `/api/couldnt-do`):
 * tasks an agent did not finish, each with what was asked, what went wrong
 * and why — the request was unclear, there was no way to check the work, or
 * the model can't do it yet — kept so they can be tried again with a
 * clearer request, a better check or a newer model.
 *
 * Pure pieces first (labels, the summary line, the Try again text), then the
 * query and the calls, then the one-shot "this New was a Try again" that the
 * create path claims to record the try. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { queryClient } from "../state/queries";
import { useUi } from "../state/store";

export type CouldntDoReason = "unclear" | "no_check" | "model_limit" | "";

export interface CouldntDoTry {
  ts: number;
  session: string;
  model: string;
  /** "started", or what that session reported: done / failed / blocked. */
  outcome: string;
}

export interface CouldntDoItem {
  id: string;
  created: number;
  updated: number;
  task: string;
  what_went_wrong: string;
  reason: CouldntDoReason;
  session: string;
  repo: string;
  program: string;
  model: string;
  models_offered: string[];
  tries: CouldntDoTry[];
  state: "open" | "done" | "dropped";
  source: "person" | "report";
  /** The agent's models offered now that it was not made or last tried
   * with, best first (the server adds this). */
  newer_models?: string[];
}

export interface CouldntDoCounts {
  unclear: number;
  no_check: number;
  model_limit: number;
  unsorted: number;
}

export interface CouldntDoList {
  items: CouldntDoItem[];
  counts: CouldntDoCounts;
  open: number;
}

/** The chip on a row, and the dialog's choices. */
export const REASON_LABEL: Record<CouldntDoReason, string> = {
  unclear: "Unclear request",
  no_check: "No way to check it",
  model_limit: "Model can't yet",
  "": "Not sorted",
};

/** What each choice means, under it in the dialog. */
export const REASON_HINT: Record<Exclude<CouldntDoReason, "">, string> = {
  unclear: "The agent did not know exactly what was wanted.",
  no_check: "Nothing could tell whether the work was right: no test, no command, nothing to look at.",
  model_limit: "The request was clear and checkable, and the model still could not do it.",
};

export const REASONS: Exclude<CouldntDoReason, "">[] = ["unclear", "no_check", "model_limit"];

/** The one line over the list: "5 unclear · 3 no way to check · 1 model
 * can't yet · 2 not sorted" — zero counts left out; "" for an empty list. */
export function reasonSummary(c: Partial<CouldntDoCounts> | null | undefined): string {
  if (!c) return "";
  const parts: string[] = [];
  if (c.unclear) parts.push(`${c.unclear} unclear`);
  if (c.no_check) parts.push(`${c.no_check} no way to check`);
  if (c.model_limit) parts.push(`${c.model_limit} model can't yet`);
  if (c.unsorted) parts.push(`${c.unsorted} not sorted`);
  return parts.join(" · ");
}

/** How many of the sorted ones can be fixed today (unclear + no way to
 * check), as a sentence — "" when none is sorted yet. */
export function fixableNote(c: Partial<CouldntDoCounts> | null | undefined): string {
  if (!c) return "";
  const fix = (c.unclear || 0) + (c.no_check || 0);
  const sorted = fix + (c.model_limit || 0);
  if (!sorted) return "";
  if (fix === sorted) return "Every sorted one can be fixed now: a clearer request or a way to check it.";
  if (!fix) return "";
  return `${fix} of ${sorted} sorted can be fixed now: a clearer request or a way to check it.`;
}

/** The newest model offered now that the item was not tried with, or "". */
export function newestNewer(item: Pick<CouldntDoItem, "newer_models">): string {
  return item.newer_models?.[0] || "";
}

/** The text a Try again session starts with: the task, what went wrong last
 * time, a line for the reason it was sorted under, and the ask to say how
 * the result will be checked — and to say so if it still can't be done. */
export function tryAgainText(item: Pick<CouldntDoItem, "task" | "what_went_wrong" | "reason">): string {
  const parts = [item.task.trim()];
  const wrong = item.what_went_wrong.trim();
  if (wrong) parts.push("Last time this was tried, it did not get done. What went wrong:\n" + wrong);
  if (item.reason === "unclear")
    parts.push("Last time the request was unclear. If anything here is still unclear, ask before you start.");
  else if (item.reason === "no_check")
    parts.push("Last time there was no way to check the work. Set one up before you change anything.");
  parts.push(
    "Before you start, say how the result will be checked (a test, a command, or something a person can look at). " +
      "If you still can't do it, say so plainly and say why."
  );
  return parts.join("\n\n");
}

/** "1 try" / "3 tries" / "" — and how the newest one ended. */
export function triesLabel(tries: readonly CouldntDoTry[]): string {
  if (!tries.length) return "";
  const last = tries[tries.length - 1];
  const n = tries.length === 1 ? "1 try" : `${tries.length} tries`;
  const how =
    last.outcome === "done"
      ? "last one reported done"
      : last.outcome === "failed"
        ? "last one failed too"
        : last.outcome === "blocked"
          ? "last one is blocked"
          : "last one started";
  return `${n} · ${how}`;
}

// --------------------------------------------------------------------------- //
// The list and its calls
// --------------------------------------------------------------------------- //
export const COULDNT_DO_KEY = ["couldnt-do"] as const;
/** The To-do dialog target that opens it on the Couldn't do view. */
export const COULDNT_DO_TODO_TARGET = "couldnt-do";
const POLL_MS = 60_000;
const EMPTY: CouldntDoList = { items: [], counts: { unclear: 0, no_check: 0, model_limit: 0, unsorted: 0 }, open: 0 };

async function fetchList(): Promise<CouldntDoList> {
  try {
    const r = await api<CouldntDoList>("/api/couldnt-do");
    return r && Array.isArray(r.items) ? r : EMPTY;
  } catch (e) {
    // A server without the list (an older one): nothing to show.
    if (e && typeof e === "object" && "status" in e && [404, 405].includes((e as { status: number }).status))
      return EMPTY;
    throw e;
  }
}

export function useCouldntDo() {
  return useQuery({ queryKey: COULDNT_DO_KEY, queryFn: fetchList, refetchInterval: POLL_MS });
}

export function refreshCouldntDo() {
  return queryClient.invalidateQueries({ queryKey: COULDNT_DO_KEY });
}

const itemPath = (id: string, what = "") => "/api/couldnt-do/" + encodeURIComponent(id) + (what ? "/" + what : "");

async function done<T>(p: Promise<T>): Promise<T> {
  const r = await p;
  void refreshCouldntDo();
  return r;
}

export interface CouldntDoDraft {
  task: string;
  what_went_wrong: string;
  program: string;
  model: string;
  repo: string;
}

export function draftFor(session: string): Promise<CouldntDoDraft> {
  return api<CouldntDoDraft>("/api/couldnt-do/draft?session=" + encodeURIComponent(session));
}

export function addItem(body: { task?: string; what_went_wrong: string; reason: CouldntDoReason; session?: string }) {
  return done(api<{ item: CouldntDoItem }>("/api/couldnt-do", { json: body }));
}

export function patchItem(id: string, body: Partial<Pick<CouldntDoItem, "task" | "what_went_wrong" | "reason" | "state">>) {
  return done(api<{ item: CouldntDoItem }>(itemPath(id), { method: "PATCH", json: body }));
}

export function dropItem(id: string) {
  return done(api<{ item: CouldntDoItem }>(itemPath(id, "drop"), { method: "POST" }));
}

export function markDone(id: string) {
  return done(api<{ item: CouldntDoItem }>(itemPath(id, "done"), { method: "POST" }));
}

export function recordTry(id: string, session: string, model: string) {
  return done(api<{ item: CouldntDoItem }>(itemPath(id, "try"), { json: { session, model } }));
}

// --------------------------------------------------------------------------- //
// Try again: open New, then record the try once the session is made
// --------------------------------------------------------------------------- //
/** The Try again New is waiting on: which item, and the start of its task
 * (a create whose task no longer holds it was not this try). */
let pending: { id: string; head: string; at: number } | null = null;
/** A Try again left open longer than this is not the next create's. */
const PENDING_MS = 2 * 60 * 60 * 1000;

const squash = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();

/** Open New on the item: its folder, agent and task, and the newest newer
 * model when there is one (else the model it ran on). */
export function tryAgain(item: CouldntDoItem) {
  pending = { id: item.id, head: squash(item.task).slice(0, 40), at: Date.now() };
  useUi.getState().openNewWith(tryAgainText(item), {
    batch: false,
    form: { repo: item.repo, program: item.program, model: newestNewer(item) || item.model },
  });
}

/** Whether a create body (`prompt`) is the pending Try again's (pure). */
export function isPendingTry(p: typeof pending, prompt: string, now: number): boolean {
  if (!p || now - p.at > PENDING_MS) return false;
  return !!p.head && squash(prompt).includes(p.head);
}

/** The create path's call once the server made `title` from `body`: when it
 * is the pending Try again, record the try on its item. Never throws. */
export function claimTry(title: string, body: Record<string, unknown>) {
  const p = pending;
  if (!isPendingTry(p, String(body.prompt || ""), Date.now())) return;
  pending = null;
  void recordTry(p!.id, title, String(body.profile_model || "")).catch(() => {});
}

/** Tests only. */
export function _setPending(p: typeof pending) {
  pending = p;
}
