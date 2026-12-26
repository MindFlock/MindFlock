/** What waits on you, as data — pure, so the bell's arithmetic is unit-tested
 * in node. (The folder keeps its old name: `GET /api/outbox` is still the
 * route these rows come from.)
 *
 * One `GET /api/outbox?group=all` feeds the bell's waiting rows
 * (`needsAttention` merges them into the bell's one list) and a finished
 * group's summary, which its rail header's ⋯ menu — or, for a split /
 * one-for-all group, its lead's Thread tab — copies (`summaryText`).
 *
 * Rows are de-duplicated on `key` — the server's `(repo, branch)` — because the
 * owner runs two windows on one branch ("foo" + "foo-copy"): one branch's PR is
 * one row, never two. */

import { fmtMb } from "../../lib/sessionMemory";
import type { OutboxResponse, OutboxSummary, OutboxWaiting } from "../../api/types";
import { releaseChoices } from "../../lib/splitRun";
import type { AttentionItem } from "../sidebar/ordering";
import { askWordKey, STATE_WORDS } from "../../lib/stateWords";
import { actionWord } from "../../words";

type Keyed = { key?: string; title?: string };

/** First of each `(repo, branch)` key (title when the server sent no key). */
export function dedupe<T extends Keyed>(list: readonly T[] | undefined): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const it of list || []) {
    const k = it.key || it.title || "";
    if (k && seen.has(k)) continue;
    if (k) seen.add(k);
    out.push(it);
  }
  return out;
}

/** A finished group's summary (the Markdown its header's "Copy summary"
 * copies), or null when the server has none for it. */
export function summaryFor(data: OutboxResponse | null | undefined, runId: string): OutboxSummary | null {
  if (!runId) return null;
  const s = (data?.summaries || []).find((x) => x.run === runId);
  return s && String(s.text_md || "").trim() ? s : null;
}

/** The Markdown a finished group's "Copy summary" copies: the summary
 * `GET /api/outbox` holds (its last week of finished groups), else the one the
 * run record keeps (`GET /api/runs/{id}` → `run.summary.text_md`, no age
 * limit). "" when neither has one. */
export function summaryText(
  data: OutboxResponse | null | undefined,
  runId: string,
  run?: { summary?: { text_md?: string } | null } | null
): string {
  const kept = summaryFor(data, runId);
  if (kept) return kept.text_md;
  const own = String(run?.summary?.text_md || "");
  return own.trim() ? own : "";
}

/** The button that carries an approved ship one step, named for that step. */
export function shipVerb(step: string | undefined): string {
  switch (String(step || "")) {
    case "push":
      return "Push";
    case "pr":
    case "make_pr":
      return "Open PR";
    case "merge":
      return "Merge";
    default:
      return "Commit";
  }
}

const LADDER = ["commit", "push", "pr", "merge"];
const STEP_WORD: Record<string, string> = { commit: "commit", push: "push", pr: "PR", merge: "merge" };

/** What happens after the approved step, given the session's lane:
 * "stays local — this session's lane ends at commit", or "then push, PR". */
export function thenText(step: string | undefined, laneTarget: string | undefined): string {
  const s = String(step || "commit") === "make_pr" ? "pr" : String(step || "commit");
  const lane = String(laneTarget || s);
  const from = LADDER.indexOf(s);
  const to = LADDER.indexOf(lane);
  if (from < 0 || to <= from) {
    return s === "commit"
      ? "stays local — its route ends at commit"
      : "its route ends at " + (STEP_WORD[s] || s);
  }
  return "then " + LADDER.slice(from + 1, to + 1).map((x) => STEP_WORD[x]).join(", ");
}

/** "its agent is asking" / "ready to commit — you asked to see it first" /
 * an escalation's reason — the chip on a Waiting row. */
export function waitingChip(w: OutboxWaiting): { text: string; cls: string } {
  if (w.kind === "prompt") return { text: w.reason || "its agent is asking", cls: "warn" };
  if (w.kind === "plan") return { text: w.reason || "the lead proposed the workers — approve them", cls: "warn" };
  if (w.kind === "release") return { text: w.reason || "one PR is ready to open", cls: "" };
  if (w.kind === "check_failed") return { text: w.reason || "the check failed on the merged branch", cls: "bad" };
  if (w.kind === "helper_memory") return { text: w.reason || "one of MindFlock's helpers holds too much memory", cls: w.helper?.cause ? "bad" : "warn" };
  if (w.kind === "unattended") return { text: w.reason || "it didn't succeed", cls: "bad" };
  if (w.kind === "stray") return { text: w.reason || "changes no worker owns in the lead's folder", cls: "warn" };
  if (w.kind === "approve")
    return {
      text: "ready to " + shipVerb(w.step).toLowerCase().replace("open pr", "open the PR") + " — you asked to see it first",
      cls: "",
    };
  return { text: w.reason || "needs you", cls: "bad" };
}

/** The identity of ONE approval card (the session + when its lane was armed):
 * a message typed over the preview belongs to that card only — a later
 * approval of the same session starts from the server's preview again. */
export function approvalKey(w: Pick<OutboxWaiting, "title" | "armed_at" | "since">): string {
  return w.title + "@" + String(w.armed_at || w.since || "");
}

/** The first line of a (possibly multi-line) commit message, with "…" when
 * there is a body — what the card shows; editing keeps the whole message. */
export function messageHead(msg: string | null | undefined): string {
  const s = String(msg || "");
  const i = s.indexOf("\n");
  return i < 0 ? s : s.slice(0, i).trimEnd() + " …";
}

/** "5 files +210 −32" from an approval preview. */
export function statText(p: { files?: number; add?: number; del?: number } | null | undefined): string {
  if (!p) return "";
  const bits: string[] = [];
  if (p.files) bits.push(p.files + (p.files === 1 ? " file" : " files"));
  if (p.add || p.del) bits.push("+" + (p.add || 0) + " −" + (p.del || 0));
  return bits.join(" ");
}

/** A group-level row (its title is the group's lead): the plan to approve,
 * the one PR to open, the check that failed on the merged branch. */
export const LEAD_KINDS: ReadonlySet<string> = new Set(["plan", "release", "check_failed", "conflict", "stray"]);

export interface WaitAction {
  key:
    | "approve"
    | "release"
    | "release_merge"
    | "retry_check"
    | "retry"
    | "retry_fresh"
    | "open"
    | "skip"
    | "cancel_group"
    | "restart_helper"
    | "restart_server"
    | "leave_helper"
    | "allow_helper"
    | "keep_helper"
    | "budget_helper"
    | "run_now"
    | "schedule"
    | "open_list"
    | "dismiss";
  label: string;
  primary: boolean;
  title?: string;
  /** Goes to the session (Open): drawn with the external glyph after the label. */
  go?: boolean;
}

/** The buttons of a Waiting row that is not a prompt or an approval, in the
 * order they sit — ONE horizontal row, the primary first (the mockup's
 * Retry · Open · Skip). Only what the server offered (`actions`) and what
 * this row can address (a run, a task, a live session) is listed. */
export function waitingActions(
  w: Pick<OutboxWaiting, "kind" | "actions" | "preview" | "helper" | "unattended" | "todo">,
  can: { row: boolean; run: boolean; task: boolean }
): WaitAction[] {
  const a = new Set(w.actions || []);
  const out: WaitAction[] = [];
  const open = (title?: string) => {
    if (can.row && (a.has("open") || LEAD_KINDS.has(w.kind)))
      out.push({ key: "open", label: LEAD_KINDS.has(w.kind) ? "Open the team run" : "Open", primary: false, title, go: true });
  };
  if (w.kind === "plan") {
    const n = w.preview?.pieces?.length || 0;
    if (a.has("approve") && can.run)
      out.push({
        key: "approve",
        label: n ? "Start " + n + (n === 1 ? " worker" : " workers") : "Approve the plan",
        primary: true,
        title: "MindFlock starts one worker per task, each fenced to its paths",
      });
    open("Read the plan in the lead's Team run tab — edit a worker's task there");
    return out;
  }
  if (w.kind === "release") {
    // Labelled from the group's own lane: "Open the PR" never merges.
    if (a.has("release") && can.run)
      for (const c of releaseChoices(w.preview?.lane, w.preview?.local_origin))
        out.push({ key: c.merge ? "release_merge" : "release", label: c.label, primary: c.primary, title: c.title });
    open("The lead's Team run tab has the PR's title, body and the merged diff");
    return out;
  }
  if (w.kind === "lead_gone") {
    // Nothing can start, merge or ship without the lead: the way out is
    // cancelling the group (its sessions and branches are kept).
    if (a.has("cancel_group") && can.run)
      out.push({
        key: "cancel_group",
        label: "Cancel the team run",
        primary: true,
        title: "Stop the team run — its sessions and branches are kept",
      });
    return out;
  }
  if (w.kind === "helper_memory") {
    // One of MindFlock's own processes (backend core/self_watch): restart it
    // (a shared MCP server; the next call brings it back) or MindFlock
    // itself, or leave it be.
    if (a.has("restart_helper"))
      out.push({ key: "restart_helper", label: "Restart it", primary: true, title: "Stop it now — its running call fails; the next call starts a fresh copy" });
    if (a.has("restart_server"))
      out.push({ key: "restart_server", label: "Restart MindFlock", primary: true, title: "Restart the MindFlock server; sessions keep running and open views reconnect" });
    if (a.has("leave_helper"))
      out.push({ key: "leave_helper", label: "Leave it alone", primary: false, title: "No restart and no more asks about it unless it grows by half again" });
    // One that settles above its allowance (it grew back after restarts).
    const allow = w.helper?.allow_mb;
    if (a.has("allow_helper"))
      out.push({
        key: "allow_helper",
        label: "Allow it",
        primary: true,
        title: allow ? "Let it hold up to " + fmtMb(allow) + "; MindFlock stops asking" : "Let it hold what it settles at",
      });
    if (a.has("keep_helper"))
      out.push({ key: "keep_helper", label: "Keep restarting it", primary: false, title: "MindFlock restarts it whenever it holds too much with nothing running, waiting longer each time" });
    if (a.has("budget_helper"))
      out.push({ key: "budget_helper", label: "Change the allowance", primary: false, title: "Set how much this server may hold" });
    return out;
  }
  if (w.kind === "todo") {
    // A to-do of Your list that waits on you: its answers (Approve, I'll do
    // it myself, check again) are on the to-do itself.
    out.push({ key: "open_list", label: "Open Your list", primary: true, title: "Its answers are on the to-do, in Your list" });
    return out;
  }
  if (w.kind === "unattended") {
    // A run that started by itself and didn't succeed, with no route stop to
    // Retry: start it now, open the session it left, or let it go.
    const u = w.unattended;
    if (a.has("run_now"))
      out.push({ key: "run_now", label: "Run it now", primary: true, title: u?.reason?.retry || "Start it again now, the way its schedule would" });
    // Several schedules missed while this device was away: each one's own
    // Run now is in Schedule.
    if (a.has("schedule"))
      out.push({ key: "schedule", label: "Open Schedule", primary: !a.has("run_now"), title: "See each schedule and run any you still want" });
    if (a.has("open") && can.row) out.push({ key: "open", label: "Open", primary: !a.has("run_now") && !a.has("schedule"), go: true });
    if (a.has("dismiss")) out.push({ key: "dismiss", label: "Dismiss", primary: !out.length, title: "Take it off the list — nothing is run" });
    return out;
  }
  if (w.kind === "check_failed") {
    if (a.has("retry_check") && can.run)
      out.push({ key: "retry_check", label: "Run the check again", primary: true });
    open();
    return out;
  }
  if (a.has("retry") && can.run && can.task) out.push({ key: "retry", label: actionWord("run-again"), primary: true });
  if (a.has("retry_fresh") && can.run && can.task)
    out.push({ key: "retry_fresh", label: "Start over", primary: false, title: "Start it again on a new branch; the old one is kept" });
  if (can.row) out.push({ key: "open", label: w.kind === "conflict" ? "Open the team run" : "Open", primary: false, go: true });
  if (a.has("skip") && can.run && can.task)
    out.push({ key: "skip", label: "Skip", primary: false, title: "Take it out of the team run — its session and branch stay" });
  return out;
}

/** One row of the bell's "Needs attention" list: a session's attention item
 * (an answer, a broken session, failing checks, ready for a PR) or a
 * waiting item from `GET /api/outbox` (an approval, an escalation, a group's plan or budget). */
export interface NeedsRow {
  /** The session's title, or for a group-level item with none the server's
   * own waiting key ("run::<id>", "run::<id>::<task>"; "run:<id>" if it sent
   * none). Address a group's rows by `waiting.run.id`, never by this key. */
  key: string;
  title: string;
  /** 0 answer · 1 approve / escalation · 2 broken · 3 checks failing · 4 ready. */
  rank: number;
  attn?: AttentionItem;
  waiting?: OutboxWaiting;
  /** A plan waiting for Go: how many files it names (the row's
   * `redzone.plan_pending`). The row opens the Map's Plan section. */
  plan?: number;
}

/** The bell's ONE list of what waits on you: the sidebar's attention items
 * merged with the server's waiting rows, one row per session. A session whose
 * agent is asking keeps its answer row (the server's "prompt" item is that same
 * question, so it is dropped; a `question` row — asked in plain words — is that
 * session's answer row when the rows don't show it yet); otherwise an
 * approval or escalation outranks the
 * session's other attention reasons. Ordered answer → approvals/escalations →
 * broken → checks failing → ready, stable within a rank. */
export function needsAttention(
  attn: readonly AttentionItem[],
  waiting: readonly OutboxWaiting[] | undefined
): NeedsRow[] {
  const rows = new Map<string, NeedsRow>();
  for (const a of attn) {
    if (!rows.has(a.title)) rows.set(a.title, { key: a.title, title: a.title, rank: a.p === 0 ? 0 : a.p + 1, attn: a });
  }
  for (const w of dedupe(waiting).filter((x) => x.kind !== "prompt")) {
    // A question asked in plain words (lib/ask.ts) is an answer, ranked with
    // a prompt: it reads as the session's own Question row — the rows poll
    // may not show it yet — and folds into one already there.
    if (w.kind === "question" && w.title) {
      if (!rows.has(w.title) || rows.get(w.title)!.rank > 0) {
        const text = String(w.text || "");
        rows.set(w.title, {
          key: w.title,
          title: w.title,
          rank: 0,
          // The chip's word from the one table (lib/stateWords): a question
          // asked in plain words is a Question, never a Permission.
          attn: { p: 0, title: w.title, reason: STATE_WORDS[askWordKey({ asking: { kind: w.kind } })].label, snippet: text, question: text },
        });
      }
      continue;
    }
    // Only a row about a SESSION folds into that session's row. A group-level
    // item with no session (a budget pause, a ticket line that never resolved,
    // a lead-less ask) keeps the server's own key: one run can hold several,
    // and each carries its own Retry / Skip / Raise budget.
    if (w.title) {
      const had = rows.get(w.title);
      if (had && (had.rank === 0 || had.waiting)) continue;
      rows.set(w.title, { key: w.title, title: w.title, rank: 1, waiting: w });
      continue;
    }
    const key = w.key || "run:" + (w.run?.id || "") + (w.run?.task ? ":" + w.run.task : "");
    if (rows.has(key)) continue;
    rows.set(key, { key, title: "", rank: 1, waiting: w });
  }
  return [...rows.values()].sort((a, b) => a.rank - b.rank);
}

/** `rows` plus "Plan ready — review & Go" for every session whose agent waits
 * on Go for its plan (`redzone.plan_pending`, from the server's red-zone loop —
 * so it shows with the Map closed). Ranked like an approval: it outranks the
 * session's other attention reasons, never its question or a waiting item. */
export function withPlanReady(
  rows: readonly NeedsRow[],
  instances: readonly {
    title: string;
    status?: string;
    workspace_missing?: boolean;
    redzone?: { plan_pending?: number } | null;
  }[]
): NeedsRow[] {
  const out = [...rows];
  let added = false;
  for (const inst of instances || []) {
    const n = inst.redzone?.plan_pending || 0;
    if (n <= 0 || inst.workspace_missing || inst.status === "paused") continue;
    const at = out.findIndex((r) => r.title === inst.title);
    const plan: NeedsRow = { key: inst.title, title: inst.title, rank: 1, plan: n };
    if (at < 0) out.push(plan);
    else if (out[at].rank > 1) out[at] = plan;
    else continue;
    added = true;
  }
  return added ? out.sort((a, b) => a.rank - b.rank) : out;
}
