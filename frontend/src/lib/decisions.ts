/** Decisions — everything waiting on you, as a deck of cards (docs/web-ui.md
 * "Decisions"). This file is the pure half: which rows become cards, what
 * each card says, and which EXISTING action its Approve / Reject / Steer
 * runs. The view (components/decisions/DecisionsView) draws the top card and
 * lib/decisionsRun carries an action out through the helpers every other
 * surface already uses. No new detector: the cards are read from
 *
 *   lib/needsYou `attentionRows`  the one "needs you" rule — asking (a
 *                                 permission/choice dialog or a question in
 *                                 plain words), approval (the outbox's
 *                                 waiting rows: a ship you asked to see, a
 *                                 group's plan / PR / budget, an escalation),
 *                                 wait_for_me (a route stop on you, a halt
 *                                 point), halted, plan (Plan first, waiting
 *                                 for Go) — plus "ready" (pushed, ready for
 *                                 a PR);
 *   GET /instances/{t}/dialog     the prompt's own options (AnswerStrip's
 *                                 read), so a card presses the CLI's own key;
 *   GET /api/todo/review          To-do's Ready to check cards.
 *
 * The map, kind → Approve · Reject · Steer (null op = shown disabled, with
 * why):
 *
 *   permission      the dialog's "yes" option · its "no" option · "no",
 *                   then the typed words sent to the agent
 *   choice          — (pick 1–9) · Cancel (Esc) · "Chat about this" /
 *                   "Type something" with the words
 *   question        — (it asked in words) · Not now (dismiss) · the reply
 *   ship            Commit / Push / Open PR (ship-now) · — · words to agent
 *   team            the row's primary (Start the workers, Open the PR,
 *                   Retry, Run the check again) · Skip / Stop · words to the
 *                   session (the lead for a group's row)
 *   route_step      Done · Skip · words to the agent (Verify: "Ask agent to
 *                   fix")
 *   route_paused    Carry on · Skip · words to the agent
 *   halted          Retry · Skip · "Ask agent to fix" (words to the agent)
 *   plan            — (Go is on the Map) · — · words to the agent
 *   ready_to_check  Looks good · Send back · Send back with a note
 *   ready_for_pr    Open PR… (the PR dialog) · — · words to the agent
 *
 * A provider that doesn't classify a prompt never shows one (no `asking`,
 * no clarify) — so its card simply doesn't appear. */

import type { Dialog, DialogOption, Instance, OutboxWaiting, TestPlan } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import { attentionRows, deviceOfTitle, waitingStepId, type FlightWaiting, type NeedsYouRow } from "./needsYou";
import { askingOf } from "./ask";
import { isSelect, selectStage } from "./askSelect";
import { shipVerb, statText, waitingActions, type WaitAction } from "../components/outbox/outbox";
import { STATE_WORDS, type StateTone } from "./stateWords";
import type { Flight } from "./flights";
import { checkKey, startAt, startIndex, waitingList } from "./waiting";
import { failureLine, rowFailure, runHeadline, type RunFailure } from "./unattended";

// --- Types ----------------------------------------------------------------------

export type DecisionKind =
  | "permission"
  | "choice"
  | "question"
  | "ship"
  | "team"
  | "route_step"
  | "route_paused"
  | "halted"
  | "plan"
  | "ready_to_check"
  | "ready_for_pr"
  /** A run that started by itself and didn't succeed, with no route stop to
   * Retry (a missed schedule, a refused start, a ticket that failed). */
  | "unattended";

/** What an action does — data, so the model is testable; lib/decisionsRun
 * carries it out. */
export type DecisionOp =
  /** Press the dialog's option `key` (POST /answer, AnswerStrip's way). */
  | { op: "answer"; key: string }
  /** Press "no", then send the typed words to the agent (POST /send). */
  | { op: "answer_then_send"; key: string }
  /** Claude's question prompt: Cancel (Esc), or a words option with text. */
  | { op: "select"; act: "cancel" | "chat" | "text"; key?: string }
  /** Type the words into the session (POST /send, dialog-safe). */
  | { op: "send" }
  /** A question in plain words: the server stops reporting it. */
  | { op: "dismiss_question" }
  /** A ship you asked to see first: take it through now (ship-now). */
  | { op: "ship_now" }
  /** A Waiting row's own button (outbox waitingActions). */
  | { op: "wait"; key: WaitAction["key"] }
  /** A team run's budget pause: Stop the run. */
  | { op: "cancel_run" }
  /** A route stop. */
  | { op: "flight"; verb: "done" | "skip" | "retry" | "resume" | "skip_paused" | "cancel" }
  /** A Ready to check card's verdict (the typed words ride as the note). */
  | { op: "verdict"; verdict: "looks_good" | "send_back" }
  /** Pushed, ready for a PR: open the PR dialog (a further choice). */
  | { op: "make_pr" }
  /** The session isn't up: bring it back the way its own button would
   * (Restart, Resume, Start, Wake, Reopen), then the words wait on its prompt
   * queue until the agent is idle (POST /revive-send). `text` is fixed words
   * (an Approve / Reject on a prompt that left with the agent); without it,
   * the Steer box's words. */
  | { op: "revive_send"; text?: string }
  /** The session is gone: start a new one in the same repo (or General),
   * seeded with what the old one was doing, its last words and the note. */
  | { op: "fresh" }
  /** A gone session's card leaves the deck (a check card: its Dismiss). */
  | { op: "dismiss" };

export interface DecisionAction {
  /** The button's word. */
  label: string;
  /** null: shown disabled, `why` says so. */
  op: DecisionOp | null;
  /** The tooltip — and, disabled, the reason. */
  why?: string;
  /** Opens something to finish the choice there: the card stays put and
   * there is nothing to undo. */
  opens?: boolean;
  /** Brings the session back first (POST /revive-send, no words), then runs
   * `op` — a check card's Send back to a closed session. */
  revive?: boolean;
}

export interface DecisionSteer extends DecisionAction {
  /** The one-line box's placeholder. */
  placeholder: string;
}

export interface DecisionPrep {
  /** The command it wants to run. */
  command?: string;
  /** The dialog's or the question's own words. */
  question?: string;
  /** Its options (a choice, and a permission's — keys 1–9). */
  options?: DialogOption[];
  /** "3 files +120 −8": a compact diff summary (the diff opens below). */
  diff?: { files: number; add: number; del: number };
  /** The commit message or PR title it will use. */
  message?: string;
  /** A group's plan: one line per worker. */
  plan?: Array<{ title: string; paths: string[] }>;
  /** What the agent says it did (a check card's claims). */
  claims?: string[];
  /** The same claims with their evidence's result: the checklist. */
  checks?: Array<{ text: string; result: "pass" | "fail" | "none" }>;
  /** What a person should try (a check card's steps). */
  steps?: Array<{ text: string; expect: string }>;
}

export interface DecisionCard {
  /** The card's identity: a new prompt on the same session is a new card. */
  key: string;
  kind: DecisionKind;
  /** The session ("" for a row about none). */
  title: string;
  /** "" = this device, else the device of a `<device>::<title>` row. */
  device: string;
  chip: { label: string; tone: StateTone };
  /** One plain-English line: what the agent wants from you. */
  want: string;
  /** The agent's own short words, when it left some. */
  reason: string;
  prep: DecisionPrep;
  approve: DecisionAction;
  reject: DecisionAction;
  steer: DecisionSteer;
  /** The session's diff can be opened below (it has a worktree here). */
  hasDiff: boolean;
  /** When it started waiting (epoch s; 0 unknown). */
  since: number;
  // What the actions address:
  flight?: { id: string; step_id: string; verify?: boolean };
  run?: { id: string; task: string; name: string };
  review?: string;
  /** Still reading the prompt (GET /dialog in flight). */
  loading?: boolean;
  /** Whether the session can take words now (`decisionCards` sets it). */
  presence?: Presence;
  /** Where its work lives: repo · branch, the agent, the folder. */
  where?: CardWhere;
  /** A run that started by itself and didn't succeed: why, the stop, when,
   * the fix and what Retry does (lib/unattended). */
  failure?: RunFailure;
  /** A run with no session: its schedule's or route's name, for its toast. */
  runName?: string;
  /** The item of lib/waiting's one list this card is (a Needs-you row's
   * key, "check:<id>", a ready row's key): what a door names to start here. */
  rowKey?: string;
}

/** Whether a card's session can take words now:
 *  up      running here (or asleep: a send wakes it);
 *  down    here, but paused, offline, crashed or held: Steer brings it back;
 *  closed  not here, in Recently closed with its folder: Steer reopens it;
 *  gone    not here and no way back: Steer starts a new session with it;
 *  away    on another device that isn't answering: open it there. */
export type Presence = "up" | "down" | "closed" | "gone" | "away";

export interface CardWhere {
  /** The repo's short name ("" for a General session). */
  repo: string;
  /** The repo's path, for a new session in the same place. */
  repoPath: string;
  branch: string;
  /** The agent's provider key ("claude"). */
  provider: string;
  /** The word for bringing it back: Restart, Resume, Start, Reopen. */
  revive?: string;
  /** What state it is in, for the card's banner ("offline", "paused"…). */
  state?: string;
}

/** A Recently closed entry, as much as the deck reads. */
export interface ClosedLite {
  title: string;
  folder?: string;
  branch?: string;
  exists?: boolean;
  /** The repo it worked in ("" General) and its agent. */
  repo?: string;
  program?: string;
  general?: boolean;
}

export interface DecisionSources {
  instances: readonly Instance[];
  waiting?: readonly OutboxWaiting[] | null;
  flights?: readonly Flight[] | null;
  testPlans?: readonly TestPlan[] | null;
  /** The prompt each asking session shows (undefined: not read yet; null:
   * none could be read). */
  dialogs?: Readonly<Record<string, Dialog | null | undefined>>;
  /** To-do's Ready to check cards (any verdict; open ones become cards). */
  reviews?: readonly ReviewCard[] | null;
  /** Recently closed (GET /api/recently-closed): a session there comes back. */
  closed?: readonly ClosedLite[] | null;
  /** Sessions a decision found gone (a 404 that said so). */
  gone?: ReadonlySet<string> | null;
}

// --- Words ------------------------------------------------------------------------

/** The last sentence or line of what the agent said, short — its own reason. */
export function agentWords(text: string | null | undefined, max = 180): string {
  const s = String(text || "")
    .replace(/\s+/g, " ")
    .trim();
  if (!s) return "";
  if (s.length <= max) return s;
  // The END of a turn is where it says what it wants: keep the tail, cut at a
  // sentence start when one is near.
  const tail = s.slice(-max);
  const at = tail.search(/[.!?]\s+[A-Z]/);
  return "…" + (at >= 0 && at < max / 2 ? tail.slice(at + 2) : tail.replace(/^\S*\s/, ""));
}

/** What a permission dialog asks, in words anyone reads: "Wants to run a
 * command", "Wants to change a file". */
export function dialogWant(d: Pick<Dialog, "question" | "command" | "heading" | "kind"> | null | undefined): string {
  if (!d) return "Wants your permission";
  if (d.kind === "select") return "Asks you to choose";
  const q = ((d.heading || "") + " " + (d.question || "")).toLowerCase();
  if (/\btrust\b/.test(q)) return "Wants your OK to work in this folder";
  if (/\b(edit|make this edit|write|overwrite|modify|apply (this|the) (patch|change))/.test(q)) return "Wants to change a file";
  if (/\bcreate\b/.test(q)) return "Wants to create a file";
  if (/\b(fetch|web ?search|url|website|browse)\b/.test(q)) return "Wants to look something up on the web";
  if (/\bdelete|remove\b/.test(q)) return "Wants to delete something";
  if (d.command) return "Wants to run a command";
  return "Wants your permission";
}

const chipOfKey = (k: keyof typeof STATE_WORDS) => ({ label: STATE_WORDS[k].label, tone: STATE_WORDS[k].tone });

const off = (label: string, why: string): DecisionAction => ({ label, op: null, why });

/** Words to the agent: the Steer every card with a session has. */
function steerSend(title: string, opts: { label?: string; placeholder?: string; why?: string } = {}): DecisionSteer {
  if (!title) return { label: "Steer", op: null, why: "No session to tell — this one is about the whole group", placeholder: "" };
  return {
    label: opts.label || "Steer",
    op: { op: "send" },
    why: opts.why || "Type a line — it goes to the agent as guidance",
    placeholder: opts.placeholder || "Tell it what to do instead…",
  };
}

function diffOf(inst: Instance | undefined): DecisionPrep["diff"] | undefined {
  const d = inst?.diff_stat;
  if (!d || !(d.files || d.additions || d.deletions)) return undefined;
  return { files: d.files, add: d.additions, del: d.deletions };
}

/** "3 files, +120 −8" — the compact diff summary. */
export function diffWords(d: DecisionPrep["diff"] | undefined): string {
  if (!d) return "";
  return statText({ files: d.files, add: d.add, del: d.del });
}

/** Can the session's diff be read here (a worktree on this device)? */
function hasDiffHere(inst: Instance | undefined): boolean {
  return !!inst && !inst.general && !inst.title.includes("::") && !inst.device && inst.git_repo !== false;
}

// --- One card per source ----------------------------------------------------------

/** A session's prompt — permission, choice, or (unparsed) one we can't press. */
export function dialogCard(inst: Instance, d: Dialog | null | undefined, since: number): DecisionCard {
  const title = inst.title;
  // The ask's own number (the server counts them per session) keys the
  // card: the same prompt asked again is a NEW card, never hidden as the
  // one just decided, and a redraw (another dialog id) is the SAME card.
  // An older server sends none: the dialog's id, as before.
  const seq = d?.seq ?? askingOf(inst)?.seq;
  const askKey = seq !== undefined ? "ask:" + title + "#" + seq : "";
  const base = {
    title,
    device: deviceOfTitle(title),
    reason: agentWords(inst.last_turn),
    hasDiff: hasDiffHere(inst),
    since,
  };
  if (d === undefined) {
    const wait = off("Approve", "Reading the prompt…");
    return {
      ...base,
      key: askKey || "ask:" + title + "@" + since,
      kind: "permission",
      chip: chipOfKey("permission"),
      want: "Wants your permission",
      prep: { diff: diffOf(inst) },
      approve: wait,
      reject: { ...wait, label: "Reject" },
      steer: { ...wait, label: "Steer", placeholder: "" },
      loading: true,
    };
  }
  const key = askKey || "ask:" + title + "@" + (d?.id || since);
  if (d && isSelect(d)) {
    const stage = selectStage(d);
    const words = d.options.find((o) => o.kind === "chat") || d.options.find((o) => o.kind === "text");
    const single = stage === "single";
    return {
      ...base,
      key,
      kind: "choice",
      chip: chipOfKey("question"),
      want: d.question ? "Asks you to choose: " + d.question : "Asks you to choose",
      prep: { question: d.question, options: single ? d.options.filter((o) => o.kind !== "text" && o.kind !== "chat") : undefined, diff: diffOf(inst) },
      approve: single
        ? off("Approve", "It asks you to choose — press 1–" + Math.min(9, d.options.length) + " for an answer, or Steer")
        : off("Approve", "It asks several things at once — answer them in its pop-up (Open)"),
      reject: { label: "Cancel", op: { op: "select", act: "cancel" }, why: "Close the question without an answer (Esc)" },
      steer: words
        ? {
            label: words.kind === "chat" ? "Chat about this" : "Type an answer",
            op: { op: "select", act: words.kind === "chat" ? "chat" : "text", key: words.key },
            why: words.label,
            placeholder: words.kind === "chat" ? "What to talk about…" : "Your answer…",
          }
        : { label: "Steer", op: null, why: "This question takes no typed answer", placeholder: "" },
    };
  }
  if (!d || !d.parsed) {
    const why = "MindFlock couldn't read this prompt's buttons — open the session to answer it";
    return {
      ...base,
      key,
      kind: "permission",
      chip: chipOfKey("permission"),
      want: dialogWant(d),
      prep: { question: d?.question || "", command: d?.command || undefined, diff: diffOf(inst) },
      approve: off("Approve", why),
      reject: off("Reject", why),
      steer: { label: "Steer", op: null, why, placeholder: "" },
    };
  }
  const yes = d.options.find((o) => o.kind === "yes");
  const no = d.options.find((o) => o.kind === "no");
  return {
    ...base,
    key,
    kind: "permission",
    chip: chipOfKey("permission"),
    want: dialogWant(d),
    prep: { command: d.command || undefined, question: d.question, options: d.options, diff: diffOf(inst) },
    approve: yes
      ? { label: "Approve", op: { op: "answer", key: yes.key }, why: "Press " + yes.key + ": " + yes.label }
      : off("Approve", "This prompt has no plain Yes — press 1–" + Math.min(9, d.options.length) + " for one of its options"),
    reject: no
      ? { label: "Reject", op: { op: "answer", key: no.key }, why: "Press " + no.key + ": " + no.label }
      : off("Reject", "This prompt has no No — press 1–" + Math.min(9, d.options.length) + " for one of its options"),
    steer: no
      ? {
          label: "Steer",
          op: { op: "answer_then_send", key: no.key },
          why: "Say no, then tell it what to do instead",
          placeholder: "No — instead…",
        }
      : { label: "Steer", op: null, why: "This prompt has no No to answer before your words", placeholder: "" },
  };
}

/** A question the agent asked in plain words. */
export function questionCard(inst: Instance, text: string, since: number): DecisionCard {
  return {
    key: "q:" + inst.title + "@" + since,
    kind: "question",
    title: inst.title,
    device: deviceOfTitle(inst.title),
    chip: chipOfKey("question"),
    want: "Asks you a question",
    reason: "",
    prep: { question: text || agentWords(inst.last_turn, 400) || "It asked you a question in its reply", diff: diffOf(inst) },
    approve: off("Approve", "It asked in words — answer it with Steer (↑)"),
    reject: { label: "Not now", op: { op: "dismiss_question" }, why: "Stop asking — the question leaves the list" },
    steer: { label: "Reply", op: { op: "send" }, why: "Type the answer — it goes to the agent", placeholder: "Your answer…" },
    hasDiff: hasDiffHere(inst),
    since,
  };
}

function shipCard(w: OutboxWaiting, inst: Instance | undefined): DecisionCard {
  const verb = shipVerb(w.step);
  const p = w.preview || {};
  return {
    key: "ship:" + w.title + "@" + String(w.armed_at || w.since || ""),
    kind: "ship",
    title: w.title,
    device: deviceOfTitle(w.title),
    chip: { label: "Ready to " + verb.toLowerCase().replace("open pr", "open a PR"), tone: "attention" },
    want: verb === "Commit" ? "Wants to save its work (commit)" : verb === "Push" ? "Wants to send its work to the remote (push)" : verb === "Open PR" ? "Wants to open a pull request" : "Wants to merge its pull request",
    reason: agentWords(inst?.last_report?.summary || inst?.last_turn),
    prep: {
      message: (p.commit_message || p.pr_title || "").trim() || undefined,
      diff: p.files || p.add || p.del ? { files: p.files || 0, add: p.add || 0, del: p.del || 0 } : diffOf(inst),
    },
    approve: { label: verb, op: { op: "ship_now" }, why: verb + " now, with the message shown — you asked to see it first" },
    reject: off("Reject", "There's no \"don't ship\" here — it waits until you ship. Later (↓) puts it at the back"),
    steer: steerSend(w.title, { placeholder: "Change something first…" }),
    hasDiff: hasDiffHere(inst),
    since: w.since || 0,
  };
}

/** A run that started by itself and didn't succeed, with no route stop to
 * Retry: why (and the fix), then Run it now / Dismiss (POST
 * /api/unattended/{key}/run|dismiss). */
function unattendedCard(w: OutboxWaiting, inst: Instance | undefined): DecisionCard {
  const u = w.unattended;
  const failure = u?.reason?.text ? u.reason : undefined;
  const acts = waitingActions(w, { row: !!inst, run: false, task: false });
  const run = acts.find((a) => a.key === "run_now");
  const sched = acts.find((a) => a.key === "schedule");
  const dismiss = acts.find((a) => a.key === "dismiss");
  const missed = failure?.code === "missed" || failure?.code === "device_offline";
  return {
    key: "unattended:" + (u?.key || w.key || w.title) + "@" + String(w.since || ""),
    kind: "unattended",
    title: w.title || "",
    device: deviceOfTitle(w.title) || "",
    chip: { label: missed ? "Didn't start" : "Didn't succeed", tone: "failed" },
    want: w.text || failure?.text || "A scheduled run didn't succeed",
    reason: failure ? failureLine(failure) : w.reason || "",
    prep: { diff: diffOf(inst) },
    approve: run
      ? { label: run.label, op: { op: "wait", key: "run_now" }, why: run.title }
      : sched
        ? { label: sched.label, op: { op: "wait", key: "schedule" }, why: sched.title }
      : inst
        ? { label: "Open", op: null, why: "Open the session it left to see what happened", opens: true }
        : off("Run it now", "Nothing to run again from here — its start is on " + (u?.device || "the device it ran on")),
    reject: dismiss ? { label: "Dismiss", op: { op: "wait", key: "dismiss" }, why: dismiss.title } : off("Dismiss", "Nothing to dismiss"),
    steer: inst
      ? steerSend(w.title, { placeholder: "Tell its agent what to do…" })
      : { label: "Steer", op: null, why: "No session to tell — this run never got one", placeholder: "" },
    hasDiff: hasDiffHere(inst),
    since: failure?.at || w.since || 0,
    failure,
    runName: u?.name || "",
  };
}

/** Who a card's toast names ("Run it now — “Docs sweep”"): its session, else
 * the run that never got one, else the team run. */
export function cardSubject(card: Pick<DecisionCard, "title" | "kind" | "runName">, windowName: (t: string) => string): string {
  if (card.title) return windowName(card.title);
  if (card.kind === "unattended") return card.runName ? "“" + card.runName + "”" : "this run";
  return "the team run";
}

function teamCard(w: OutboxWaiting, inst: Instance | undefined): DecisionCard {
  const runId = w.run?.id || "";
  const task = w.run?.task || inst?.run?.task || "";
  const acts = waitingActions(w, { row: !!inst, run: !!runId, task: !!task }).filter((a) => a.key !== "open");
  const primary = acts.find(
    (a) => a.primary && a.key !== "cancel_group" && a.key !== "skip" && a.key !== "leave_helper" && a.key !== "keep_helper",
  );
  const skip = acts.find((a) => a.key === "skip" || a.key === "cancel_group" || a.key === "leave_helper" || a.key === "keep_helper");
  const name = w.run?.name || "";
  const plan = w.kind === "plan" ? w.preview?.pieces : undefined;
  let want = w.reason || "Needs your call";
  if (w.kind === "plan") want = "Wants to start " + (plan?.length || "its") + (plan?.length === 1 ? " worker" : " workers") + " on a plan";
  else if (w.kind === "release") want = "Has one pull request ready to open for the group";
  else if (w.kind === "check_failed") want = "The check failed on the merged branch";
  else if (w.kind === "budget") want = "Stopped: the team run's budget is used up";
  else if (w.kind === "conflict") want = "Hit a merge conflict and stopped";
  else if (w.kind === "lead_gone") want = "Its lead session is gone — nothing can carry on";
  else if (w.kind === "helper_memory") want = (w.helper?.label || "A MindFlock helper") + " holds too much memory";
  const budget = w.kind === "budget";
  return {
    key: "wait:" + (w.key || w.kind + ":" + w.title) + "@" + String(w.since || ""),
    kind: "team",
    title: w.title,
    device: deviceOfTitle(w.title),
    chip: { label: budget ? "Budget" : w.kind === "plan" ? "Plan" : w.kind === "helper_memory" ? "Memory" : "Needs you", tone: w.kind === "check_failed" || w.kind === "conflict" ? "failed" : "attention" },
    want,
    reason: w.kind === "plan" || w.kind === "release" || w.kind === "helper_memory" ? w.reason || "" : agentWords(inst?.last_turn),
    prep: {
      plan: plan?.map((p) => ({ title: p.title, paths: p.paths || [] })),
      message: w.kind === "release" ? w.preview?.pr_title || undefined : undefined,
      diff: diffOf(inst),
    },
    approve: budget
      ? off("Approve", "Choose the new budget in the bell — it resumes the run")
      : primary
        ? { label: primary.label, op: { op: "wait", key: primary.key }, why: primary.title }
        : off("Approve", runId ? "Nothing to approve here — open it to see what it needs" : "This row has no team run to act on"),
    reject: budget
      ? (w.actions || []).includes("stop") && runId
        ? { label: "Stop the run", op: { op: "cancel_run" }, why: "Cancel the team run — nothing new starts or ships; sessions and branches stay" }
        : off("Reject", "Nothing to turn down here")
      : skip
        ? { label: skip.label, op: { op: "wait", key: skip.key }, why: skip.title }
        : off("Reject", "Nothing to turn down here — Later (↓) puts it at the back"),
    steer: steerSend(inst ? w.title : "", { placeholder: "Tell the lead what to change…" }),
    hasDiff: hasDiffHere(inst),
    since: w.since || 0,
    run: runId ? { id: runId, task, name } : undefined,
  };
}

/** The route of a row: its waiting row's flight, else the session's own. */
function routeOf(r: NeedsYouRow, inst: Instance | undefined): { id: string; step_id: string; step_title: string; step_kind: string; plan: string; reason: string } | null {
  const w = r.waiting as FlightWaiting | undefined;
  const fl = inst?.flight;
  const id = w?.flight?.id || fl?.id || r.flight?.id || "";
  if (!id) return null;
  const full = r.flight;
  const step = full?.steps?.[full.cursor];
  // The stop's id, words and kind from ONE source, the freshest first: the
  // waiting row (the server's names it `step`), the full route, then the
  // session row (polled: a stop behind after a Skip). Mixing them sent Done
  // for the stop before while the card showed the next one (409, "does not
  // need you now").
  const wStep = waitingStepId(w);
  const at = wStep
    ? { id: wStep, title: w?.flight?.step_title || "", kind: w?.flight?.kind || "" }
    : step?.id
      ? { id: step.id, title: step.title || "", kind: (step as { kind?: string }).kind || "" }
      : { id: fl?.step?.id || "", title: fl?.step?.title || "", kind: fl?.step?.kind || "" };
  return {
    id,
    step_id: at.id,
    step_title: at.title || fl?.step?.title || step?.title || "",
    step_kind: at.kind || fl?.step?.kind || (step as { kind?: string } | undefined)?.kind || "",
    plan: fl?.plan_name || full?.plan_name || w?.text || "",
    // The session row's own words last: a route on another device has no
    // full route or waiting row here, only its row's flight.
    reason: full?.reason || w?.reason || fl?.reason || "",
  };
}

/** A peer's shared session (peer link): read-only — its routes belong to
 * the person whose machine it runs on. Another of YOUR devices is not one:
 * its route moves on from here (POST /api/instances/<device>::<title>/route). */
const peerRoute = (inst: Instance | undefined) =>
  "This session is shared with you from " + (deviceOfTitle(inst?.title) || "a peer") + "'s machine — only they can move its route on";

function routeCard(r: NeedsYouRow, inst: Instance | undefined): DecisionCard | null {
  const fl = routeOf(r, inst);
  const title = r.title;
  const peer = !!(inst as { remote_peer?: unknown } | undefined)?.remote_peer;
  const failure = rowFailure(inst) || undefined;
  const wk = r.waiting?.kind || "";
  const state = inst?.flight?.state || r.flight?.state || "";
  const paused = wk === "flight_paused" || (r.kind === "wait_for_me" && state === "paused");
  const halted = r.kind === "halted";
  const verify = fl?.step_kind === "verify";
  const stepWords = fl?.step_title ? "“" + fl.step_title + "”" : "a stop";
  const routeName = fl?.plan ? " on " + fl.plan : "";
  const base = {
    key: (halted ? "halt:" : paused ? "pause:" : "step:") + (fl?.id || title) + ":" + (fl?.step_id || ""),
    title,
    device: deviceOfTitle(title),
    // A run that started by itself says why in plain words, and the fix.
    reason: failure ? failureLine(failure) : halted ? agentWords(fl?.reason || r.waiting?.reason, 220) : agentWords(inst?.last_turn),
    prep: { diff: diffOf(inst) },
    hasDiff: hasDiffHere(inst),
    since: failure?.at || r.waiting?.since || inst?.activity_since || 0,
    flight: fl ? { id: fl.id, step_id: fl.step_id, verify } : undefined,
    failure,
  };
  const can = (label: string, op: DecisionOp, why?: string): DecisionAction =>
    peer ? off(label, peerRoute(inst)) : !fl || !fl.step_id ? off(label, "MindFlock can't tell which stop this is — open the route in the Overview") : { label, op, why };
  if (halted) {
    return {
      ...base,
      kind: "halted",
      chip: chipOfKey("halted"),
      // The run, as the notification named it; the facts below say why.
      want: failure ? runHeadline(inst?.flight?.by, fl?.plan || "", failure) : "Stopped at " + stepWords + routeName + " — it needs you to retry or skip",
      approve: can("Retry", { op: "flight", verb: "retry" }, failure?.retry || "Run the stop again"),
      reject: can("Skip", { op: "flight", verb: "skip" }, "Skip this stop — the route moves on"),
      steer: steerSend(title, { label: "Ask agent to fix", placeholder: "What should it fix?", why: "Tell the agent what to fix — then Retry once it's done" }),
    };
  }
  if (paused) {
    return {
      ...base,
      kind: "route_paused",
      chip: chipOfKey("paused"),
      want: "Paused before " + stepWords + routeName + " — carry on?",
      approve: can("Carry on", { op: "flight", verb: "resume" }, "Run " + stepWords),
      reject: can("Skip", { op: "flight", verb: "skip_paused" }, "Skip " + stepWords + " and carry on"),
      steer: steerSend(title),
    };
  }
  return {
    ...base,
    kind: "route_step",
    chip: chipOfKey("your_step"),
    want: verify ? "Wants you to check its work (" + (fl?.step_title || "Verify") + ")" : "Waiting for you at " + stepWords + routeName,
    approve: can("Done", { op: "flight", verb: "done" }, verify ? "Done — a Verify stop opens its checks if they still need answers" : "Mark this stop done — the route moves on"),
    reject: can("Skip", { op: "flight", verb: "skip" }, "Skip this stop — the route moves on"),
    steer: steerSend(title, verify ? { label: "Ask agent to fix", placeholder: "What's wrong?", why: "Tell the agent what to fix" } : {}),
  };
}

function planCard(r: NeedsYouRow, inst: Instance | undefined): DecisionCard {
  const n = r.plan || 0;
  return {
    key: "plan:" + r.title + "@" + String(inst?.activity_since || ""),
    kind: "plan",
    title: r.title,
    device: deviceOfTitle(r.title),
    chip: { label: "Plan", tone: "attention" },
    want: "Has a plan for " + n + (n === 1 ? " file" : " files") + " and waits for your Go",
    reason: agentWords(inst?.last_turn),
    prep: { diff: diffOf(inst) },
    approve: { label: "Approve", op: null, why: "Go is on the session's Map, where the plan's files and zones are — open it there", opens: true },
    reject: off("Reject", "There's no \"no\" to a plan — Steer it, or leave it waiting"),
    steer: steerSend(r.title, { placeholder: "Change the plan…" }),
    hasDiff: hasDiffHere(inst),
    since: inst?.activity_since || 0,
  };
}

function readyForPrCard(inst: Instance): DecisionCard {
  return {
    key: "pr:" + inst.title + "@" + String(inst.branch || ""),
    kind: "ready_for_pr",
    title: inst.title,
    device: deviceOfTitle(inst.title),
    chip: { label: "Pushed", tone: "quiet" },
    want: "Its work is pushed — open a pull request?",
    reason: agentWords(inst.last_report?.summary || inst.last_turn),
    prep: { diff: diffOf(inst) },
    approve: inst.title.includes("::")
      ? off("Open PR…", "This session is on " + deviceOfTitle(inst.title) + " — open its PR there")
      : { label: "Open PR…", op: { op: "make_pr" }, why: "Opens the PR dialog, where you pick the base and confirm", opens: true },
    reject: off("Reject", "Nothing to turn down — it's pushed. Later (↓) puts it at the back"),
    steer: steerSend(inst.title, { placeholder: "Change something first…" }),
    hasDiff: hasDiffHere(inst),
    since: inst.activity_since || 0,
  };
}

/** A Ready to check card (To-do), unless its verdict is in. */
export function reviewCard(c: ReviewCard, inst: Instance | undefined): DecisionCard {
  const live = !!inst;
  return {
    key: "check:" + c.id,
    kind: "ready_to_check",
    title: c.session,
    device: deviceOfTitle(c.session),
    chip: { label: STATE_WORDS.ready_to_check.label, tone: STATE_WORDS.ready_to_check.tone },
    want: "Finished" + (c.title ? ": " + c.title : "") + " — does it look right?",
    // Its claims are listed below; the agent's words are its report's.
    reason: agentWords(inst?.last_report?.summary),
    prep: {
      diff: c.diff && (c.diff.files || c.diff.added || c.diff.removed) ? { files: c.diff.files, add: c.diff.added, del: c.diff.removed } : diffOf(inst),
      claims: (c.claims || []).map((x) => x.text).filter(Boolean),
      checks: (c.claims || [])
        .filter((x) => x.text)
        .map((x) => ({ text: x.text, result: x.evidence?.result === "pass" || x.evidence?.result === "fail" ? x.evidence.result : "none" })),
      steps: (c.steps || []).map((s) => ({ text: s.text, expect: s.expect })),
    },
    approve: { label: "Looks good", op: { op: "verdict", verdict: "looks_good" }, why: "Mark it checked — its Fast-track (if on) carries it on" },
    reject: live
      ? { label: "Send back", op: { op: "verdict", verdict: "send_back" }, why: "Send it back to the agent to fix" }
      : off("Send back", "Its session is closed, so it can't take it back"),
    steer: live
      ? { label: "Send back with a note", op: { op: "verdict", verdict: "send_back" }, why: "Your note goes to the agent with the card", placeholder: "What's wrong?" }
      : { label: "Steer", op: null, why: "Its session is closed — nothing to tell", placeholder: "" },
    hasDiff: hasDiffHere(inst),
    since: c.finished_at || 0,
    review: c.id,
  };
}

// --- Whether the session can take words: Steer never dead-ends -------------------

const baseName = (p: string | null | undefined) => String(p || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";

/** Where a card's work lives and whether its session can take words now. */
export function presenceOf(
  title: string,
  inst: Instance | undefined,
  closed: readonly ClosedLite[] | null | undefined,
  gone?: ReadonlySet<string> | null
): { presence: Presence; where: CardWhere } {
  const none: CardWhere = { repo: "", repoPath: "", branch: "", provider: "" };
  if (!title) return { presence: "up", where: none };
  if (inst && !gone?.has(title)) {
    const where: CardWhere = {
      repo: inst.general ? "" : baseName(inst.repo) || inst.folder_label,
      repoPath: inst.general ? "" : inst.repo || inst.folder || "",
      branch: inst.general ? "" : inst.branch || "",
      provider: inst.provider || inst.program || "",
    };
    if (inst.workspace_missing) return { presence: "gone", where: { ...where, state: "its folder is gone" } };
    if (inst.status === "paused") return { presence: "down", where: { ...where, revive: "Resume", state: "paused" } };
    if (inst.held_offline && !inst.device) return { presence: "down", where: { ...where, revive: "Start", state: "offline" } };
    if (inst.activity === "offline" && !inst.sleeping && inst.status !== "loading" && !inst.pending)
      return { presence: "down", where: { ...where, revive: "Restart", state: "offline" } };
    return { presence: "up", where };
  }
  if (title.includes("::") && !gone?.has(title)) return { presence: "away", where: none };
  const entries = (closed || []).filter((e) => e.title === title);
  const ent = entries.find((e) => e.exists !== false) || entries[0];
  const where: CardWhere = ent
    ? {
        repo: ent.general ? "" : baseName(ent.repo),
        repoPath: ent.general ? "" : ent.repo || "",
        branch: ent.branch || "",
        provider: ent.program || "",
      }
    : none;
  if (ent && ent.exists !== false && !gone?.has(title)) return { presence: "closed", where: { ...where, revive: "Reopen", state: "closed" } };
  return { presence: "gone", where: { ...where, state: ent ? "deleted" : "gone" } };
}

/** What an Approve / Reject on a prompt says once the prompt has left with
 * its agent: the same answer, in words, queued for when it is back. */
function promptWords(card: DecisionCard, yes: boolean): string {
  const what = card.prep.command ? " (" + card.prep.command.split("\n")[0].slice(0, 160) + ")" : "";
  return yes
    ? "Yes, go ahead with what you asked me about" + what + "."
    : "No, don't do what you asked me about" + what + ". Wait for my next instruction.";
}

/** Ops that need the agent itself, so they can't run while it is down. */
const needsAgent = (op: DecisionOp | null) =>
  !!op && (op.op === "answer" || op.op === "answer_then_send" || op.op === "select" || op.op === "send");
/** Ops that need the session to exist at all. */
const needsSession = (op: DecisionOp | null) =>
  needsAgent(op) || (!!op && (op.op === "ship_now" || op.op === "make_pr" || op.op === "dismiss_question" || (op.op === "verdict" && op.verdict === "send_back")));

/** The card for a session that isn't up: every action that needs the agent
 * brings it back first, or (gone) starts a new session with the card's
 * context — never a disabled dead end. Pure. */
export function withPresence(card: DecisionCard, presence: Presence, where: CardWhere): DecisionCard {
  const out: DecisionCard = { ...card, presence, where: { ...where, branch: where.branch || card.where?.branch || "" } };
  if (!card.title || presence === "up" || card.loading) return out;
  const verb = where.revive || "Restart";
  const ing = verb === "Reopen" ? "Reopening" : verb === "Resume" ? "Resuming" : verb === "Start" ? "Starting" : "Restarting";
  if (presence === "down" || presence === "closed") {
    const back = (label: string, text?: string): DecisionAction => ({
      label,
      op: { op: "revive_send", text },
      why: ing + " it first — the words go in when it's ready",
    });
    const steerPlaceholder = card.steer.placeholder || "Tell it what to do…";
    if (card.kind === "ready_to_check") {
      out.reject = { label: "Send back", op: { op: "verdict", verdict: "send_back" }, why: verb + " it, then send it back to fix", revive: true };
      out.steer = { label: "Send back with a note", op: { op: "verdict", verdict: "send_back" }, why: verb + " it, then your note goes with the card", placeholder: "What's wrong?", revive: true };
      return out;
    }
    out.steer = { label: card.steer.op || card.kind === "question" ? card.steer.label : "Steer", op: { op: "revive_send" }, why: ing + " it — your note goes in when it's ready", placeholder: steerPlaceholder };
    if (card.kind === "permission" || card.kind === "choice") {
      out.approve = card.kind === "permission" ? back(card.approve.label === "Approve" ? "Approve" : card.approve.label, promptWords(card, true)) : out.approve;
      out.reject = back(card.reject.label, card.kind === "choice" ? "Never mind that question. Carry on without it." : promptWords(card, false));
      if (card.kind === "choice") out.approve = off("Approve", "Pick one of its options (1–9) — it gets your pick when it's back");
    }
    if (needsSession(out.approve.op) && out.approve.op?.op !== "revive_send") out.approve = { ...out.approve, revive: true };
    return out;
  }
  if (presence === "away") {
    const dev = deviceOfTitle(card.title) || "another device";
    const why = dev + " isn't answering — open it on " + dev;
    // A route's stop stays pressable: the click tries the device and says,
    // in words, that it isn't answering (lib/routeRemote) — never a dead
    // button for something a click could do once it is back.
    const offIfNeeded = (a: DecisionAction) => (needsSession(a.op) ? off(a.label, why) : a);
    out.approve = offIfNeeded(card.approve);
    out.reject = offIfNeeded(card.reject);
    out.steer = { label: card.steer.label, op: null, why, placeholder: "" };
    return out;
  }
  // Gone: nothing to bring back. Steer and Approve start a new session with
  // what this one was doing; Reject takes the card away.
  const place = where.repo ? "in " + where.repo : "as a General session";
  const fresh: DecisionAction = { label: "Start fresh", op: { op: "fresh" }, why: "Start a new session " + place + " with what this one was doing and its last words" };
  out.steer = { label: "Start a new session with this", op: { op: "fresh" }, why: "A new session " + place + " gets what this one was doing, its last words and your note", placeholder: "What should the new session do?" };
  if (needsSession(card.approve.op) || !card.approve.op) out.approve = fresh;
  if (needsSession(card.reject.op) || !card.reject.op) out.reject = { label: "Dismiss", op: { op: "dismiss" }, why: "Take the card away — its session is gone" };
  return out;
}

/** The first prompt of a new session that takes over from a gone one: what
 * the old agent was asking or had done, its last words, then the note (or,
 * with none, "pick up where it left off"). Pure. */
export function freshPrompt(card: DecisionCard, note: string): string {
  const lines: string[] = [];
  const old = card.title.includes("::") ? card.title.split("::").slice(1).join("::") : card.title;
  lines.push("You're taking over from an earlier session, \"" + old + "\", which is gone now" + (card.where?.branch ? " (it worked on branch " + card.where.branch + ")" : "") + ".");
  lines.push("It was waiting on me: " + card.want.replace(/[.\s]+$/, "") + ".");
  const p = card.prep;
  if (p.command) lines.push("The command it wanted to run: " + p.command.split("\n")[0].slice(0, 300));
  if (p.message) lines.push("Its commit message: " + p.message);
  if (card.kind === "question" && p.question) lines.push("Its question: " + p.question.slice(0, 600));
  if (p.checks?.length) lines.push("What it said it did:\n" + p.checks.slice(0, 8).map((c) => "- " + c.text).join("\n"));
  else if (p.claims?.length) lines.push("What it said it did:\n" + p.claims.slice(0, 8).map((c) => "- " + c).join("\n"));
  if (p.plan?.length) lines.push("Its plan:\n" + p.plan.slice(0, 8).map((x) => "- " + x.title).join("\n"));
  if (card.reason) lines.push("Its last words: \"" + card.reason.replace(/^…/, "") + "\"");
  const t = note.trim();
  lines.push(t ? "My note: " + t : "Pick up where it left off.");
  return lines.join("\n\n");
}

/** "waiting 12 min" — how long a card has waited (`since`, epoch s). */
export function waitingWords(since: number, nowMs = Date.now()): string {
  if (!since || !Number.isFinite(since)) return "";
  const s = Math.max(0, Math.round(nowMs / 1000 - since));
  if (s < 60) return "waiting just now";
  const m = Math.floor(s / 60);
  if (m < 60) return "waiting " + m + " min";
  const h = Math.floor(m / 60);
  if (h < 48) return "waiting " + h + " h";
  return "waiting " + Math.floor(h / 24) + " days";
}

export type ShellTok = { t: string; k: "cmd" | "flag" | "str" | "op" | "var" | "path" | "text" | "space" };

/** A command split into tinted pieces: the program, its flags, strings,
 * operators and variables. Presentation only — it never changes the text
 * (the pieces join back to the command exactly). Pure. */
export function shellTokens(cmd: string): ShellTok[] {
  const out: ShellTok[] = [];
  const re = /(\s+)|('(?:[^'\\]|\\.)*'?|"(?:[^"\\]|\\.)*"?)|(&&|\|\||[|;&<>]+)|(\$\{?[A-Za-z_][A-Za-z0-9_]*\}?)|([^\s'"|;&<>$]+|\$)/g;
  let atCmd = true;
  let m: RegExpExecArray | null;
  while ((m = re.exec(cmd))) {
    const [t, sp, str, op, v, word] = m;
    if (sp) {
      out.push({ t, k: "space" });
      if (sp.includes("\n")) atCmd = true;
    } else if (str) out.push({ t, k: "str" });
    else if (op) {
      out.push({ t, k: "op" });
      atCmd = op !== ">" && op !== "<" && op !== ">>";
    } else if (v) out.push({ t, k: "var" });
    else if (word) {
      if (atCmd && /^[A-Za-z_][A-Za-z0-9_]*=/.test(word)) out.push({ t, k: "var" });
      else if (atCmd) {
        out.push({ t, k: "cmd" });
        atCmd = /^(sudo|env|time|exec|nohup|uv|npx|bunx)$/.test(word);
      } else if (/^--?[A-Za-z0-9]/.test(word)) out.push({ t, k: "flag" });
      else if (/[/.]/.test(word) && !/^\d/.test(word)) out.push({ t, k: "path" });
      else out.push({ t, k: "text" });
    }
  }
  return out;
}

/** The files of a unified diff, the most changed first: `{path, add, del}`. */
export function diffFiles(text: string): Array<{ path: string; add: number; del: number }> {
  const files: Array<{ path: string; add: number; del: number }> = [];
  let cur: { path: string; add: number; del: number } | null = null;
  for (const line of String(text || "").split("\n")) {
    const head = /^diff --git a\/(.+?) b\/(.+)$/.exec(line);
    if (head) {
      cur = { path: head[2], add: 0, del: 0 };
      files.push(cur);
      continue;
    }
    if (!cur) continue;
    if (line.startsWith("+++ ") || line.startsWith("--- ")) {
      const p = line.slice(4).replace(/^[ab]\//, "");
      if (line.startsWith("+++ ") && p !== "/dev/null") cur.path = p;
      continue;
    }
    if (line.startsWith("+")) cur.add++;
    else if (line.startsWith("-")) cur.del++;
  }
  return files.sort((a, b) => b.add + b.del - (a.add + a.del));
}

/** The answers a question in plain words offers, as chips to tap: its own
 * listed options ("1. …", "- …", "(a) …"), "A or B?", or Yes / No for a
 * yes-or-no question. [] when none reads clearly. Pure. */
export function questionChips(text: string): string[] {
  const s = String(text || "").trim();
  if (!s) return [];
  const listed = s
    .split("\n")
    .map((l) => /^\s*(?:\d+[.)]|[-*•]|\(?[a-e]\))\s+(.{1,60})$/.exec(l)?.[1]?.trim() || "")
    .filter(Boolean);
  if (listed.length >= 2 && listed.length <= 6) return listed;
  const last = (s.split(/(?<=[.!?])\s+/).filter((x) => x.includes("?")).pop() || "").trim();
  if (!last) return [];
  const or = /(?:^|,\s*|\b(?:use|keep|go with|prefer|want|choose|pick)\s+)([^,?]{1,40}?)\s+or\s+([^,?]{1,40})\?$/i.exec(last);
  if (or && or[1].split(" ").length <= 5 && or[2].split(" ").length <= 5) {
    const a = or[1]
      .replace(/^(?:(?:should|shall|can|could|would|do)\s+(?:i|we|you)\s+|(?:do you want|would you like)(?:\s+me)?(?:\s+to)?\s+)?(?:use|keep|go with|try|pick|choose|prefer|add)?\s*/i, "")
      .trim();
    const b = or[2].trim();
    if (a && b) return [a.charAt(0).toUpperCase() + a.slice(1), b.charAt(0).toUpperCase() + b.slice(1)];
  }
  if (/^(should|shall|do|does|can|could|is|are|will|would|may|want)\b/i.test(last)) return ["Yes", "No"];
  return [];
}

/** Each kind's family: one look (accent, icon, word) per family. */
export type DecisionFamily = "permission" | "question" | "check" | "route" | "halted" | "ship" | "plan" | "team";
export const FAMILY_OF: Readonly<Record<DecisionKind, DecisionFamily>> = {
  permission: "permission",
  choice: "question",
  question: "question",
  ship: "ship",
  team: "team",
  route_step: "route",
  route_paused: "route",
  halted: "halted",
  plan: "plan",
  ready_to_check: "check",
  ready_for_pr: "ship",
  // A failed run: the halted look (red, the failure icon).
  unattended: "halted",
};
/** The card's type badge: its family's word, except a run that started by
 * itself, which keeps the failed look under its own name. */
export function typeWords(card: Pick<DecisionCard, "kind">, family: DecisionFamily): string {
  return card.kind === "unattended" ? "Automatic run" : FAMILY_WORDS[family];
}

export const FAMILY_WORDS: Readonly<Record<DecisionFamily, string>> = {
  permission: "Permission",
  question: "Question",
  check: "Ready to check",
  route: "Route stop",
  halted: "Route stopped",
  ship: "Ship",
  plan: "Plan",
  team: "Team run",
};

/** The progress strip: "3 of 9" — the card on top among this visit's. */
export function progressWords(decided: number, left: number): string {
  if (!left) return decided ? "All " + decided + " done" : "";
  return decided + 1 + " of " + (decided + left);
}

/** The stack's two numbers, from the cards it holds: how many are stopped
 * until you act ("need you" — the number the Needs you tab and every badge
 * show) and how many are finished work to look at ("to check": Ready to
 * check, ready for a PR). One list, so the tab and the stack cannot count
 * different things, and a card decided here leaves both at once. */
export function stackTally(cards: readonly Pick<DecisionCard, "kind">[]): { needs: number; check: number } {
  let check = 0;
  for (const c of cards) if (c.kind === "ready_to_check" || c.kind === "ready_for_pr") check++;
  return { needs: cards.length - check, check };
}

/** "5 need you · 6 to check" — each number named for what it counts, a
 * zero left out; "" for an empty stack. */
export function tallyWords(t: { needs: number; check: number }): string {
  const parts: string[] = [];
  if (t.needs > 0) parts.push(t.needs + (t.needs === 1 ? " needs you" : " need you"));
  if (t.check > 0) parts.push(t.check + " to check");
  return parts.join(" · ");
}

// --- The deck ---------------------------------------------------------------------

/** One card per item of lib/waiting's ONE list, in its order: what needs
 * you (most urgent first), then Ready to check, then pushed-ready-for-a-PR.
 * Pure. */
export function decisionCards(src: DecisionSources): DecisionCard[] {
  const instances = src.instances || [];
  const byTitle = new Map(instances.map((i) => [i.title, i]));
  const list = waitingList(attentionRows({ instances, waiting: src.waiting, flights: src.flights, testPlans: src.testPlans }), src.reviews);
  const rows = [...list.needs, ...list.ready];
  const out: DecisionCard[] = [];
  const later: DecisionCard[] = [];
  const seen = new Set<string>();
  let rowKey = "";
  const push = (c: DecisionCard | null, to = out) => {
    if (!c || seen.has(c.key)) return;
    seen.add(c.key);
    to.push(rowKey ? { ...c, rowKey } : c);
  };
  const dialogs = src.dialogs || {};
  for (const r of rows) {
    const inst = byTitle.get(r.title);
    rowKey = r.key;
    switch (r.kind) {
      case "asking":
      case "approval": {
        const w = r.waiting;
        if (r.kind === "approval" && w && w.kind !== "prompt" && w.kind !== "question") {
          push(w.kind === "approve" ? shipCard(w, inst) : w.kind === "unattended" ? unattendedCard(w, inst) : teamCard(w, inst));
          break;
        }
        if (!inst) break;
        const a = askingOf(inst);
        const since = a?.ts || inst.activity_since || 0;
        const asksInWords = r.attn?.question !== undefined || w?.kind === "question" || a?.kind === "question";
        if (asksInWords && a?.kind !== "dialog") push(questionCard(inst, r.attn?.question || w?.text || a?.text || "", since));
        else push(dialogCard(inst, dialogs[inst.title], since));
        break;
      }
      case "wait_for_me":
      case "halted":
        push(routeCard(r, inst));
        break;
      case "plan":
        push(planCard(r, inst));
        break;
      case "ready":
        if (inst) push(readyForPrCard(inst), later);
        break;
      default:
        break; // broken, checks, behaviors: on their session's chip, not a decision
    }
  }
  for (const c of list.checks) {
    rowKey = checkKey(c.id);
    const rc = reviewCard(c, byTitle.get(c.session));
    push({ ...rc, where: { repo: "", repoPath: "", branch: c.branch || "", provider: "" } });
  }
  return out.concat(later).map((c) => {
    const p = presenceOf(c.title, byTitle.get(c.title), src.closed, src.gone);
    return withPresence(c, p.presence, p.where);
  });
}

/** The deck as shown: `done` cards (decided, the server not caught up yet)
 * left out, `later` ones moved to the back in the order they were put
 * there, and the `start` card (where a door opened it: the session you were
 * on) on top, the rest in THE order after it. Pure. */
export function deckOrder(
  cards: readonly DecisionCard[],
  later: readonly string[],
  done: ReadonlySet<string> = new Set(),
  start = ""
): DecisionCard[] {
  const live = cards.filter((c) => !done.has(c.key));
  const back = new Map(later.map((k, i) => [k, i]));
  const front = live.filter((c) => !back.has(c.key));
  const rear = live.filter((c) => back.has(c.key)).sort((a, b) => back.get(a.key)! - back.get(b.key)!);
  const at = start ? front.findIndex((c) => c.key === start) : -1;
  return startAt(front, at).concat(rear);
}

/** The card a door names — a row or card key (`rowKey`, or the card's own
 * key), else the first card of a session's title, else a team run's
 * ("run:<id>") — or null. A key wins over a title, so a bell row opens on
 * that very row. */
export function cardFor(cards: readonly DecisionCard[], target: string | null | undefined): DecisionCard | null {
  const t = String(target || "");
  if (!t) return null;
  const items = cards.map((c) => ({ key: c.rowKey || c.key, title: c.title, run: c.run?.id }));
  const own = cards.findIndex((c) => c.key === t);
  const at = own >= 0 ? own : startIndex(items, t);
  return at >= 0 ? cards[at] : null;
}

/** Where the deck's start card is now. A door's card keeps its key while it
 * is there; a permission card's key changes once its prompt is read
 * (`ask:<title>@<since>` → `ask:<title>@<dialog id>`), so a start that is
 * gone without being acted on follows its session's card. "" once the
 * start was acted on (`acted`: decided, later, done) or its session has no
 * card left. */
export function followStartKey(
  cards: readonly DecisionCard[],
  start: { key: string; title: string } | null,
  acted: (key: string) => boolean
): string {
  if (!start || !start.key || acted(start.key)) return "";
  if (cards.some((c) => c.key === start.key)) return start.key;
  const next = cards.find((c) => c.title === start.title && !acted(c.key));
  return next ? next.key : "";
}

/** The sessions whose prompt the deck needs read (permission / choice). */
export function titlesToRead(src: Pick<DecisionSources, "instances" | "waiting" | "flights" | "testPlans">): string[] {
  const byTitle = new Map((src.instances || []).map((i) => [i.title, i]));
  const out: string[] = [];
  for (const r of attentionRows(src)) {
    if (r.kind !== "asking" && !(r.kind === "approval" && r.waiting?.kind === "prompt")) continue;
    const inst = byTitle.get(r.title);
    const a = inst ? askingOf(inst) : null;
    if (inst && a?.kind === "dialog" && !out.includes(inst.title)) out.push(inst.title);
  }
  return out;
}

// --- Keys -------------------------------------------------------------------------

export type DeckCommand =
  /** Yes (Y) and No (N): the card's two buttons. */
  | { cmd: "approve" }
  | { cmd: "reject" }
  /** Open the note form with the card's own words operation. */
  | { cmd: "steer" }
  /** Not now (J, ↓): the next card; nothing is decided. */
  | { cmd: "later" }
  /** Back (K, ↑): the card last put off comes back on top. */
  | { cmd: "back" }
  | { cmd: "undo" }
  /** Open or close the folds (E). */
  | { cmd: "details" }
  | { cmd: "open" }
  /** Open the diff (D). */
  | { cmd: "diff" }
  /** A failed stop's Run it again (R). */
  | { cmd: "again" }
  /** A choice card's answer 1–n. */
  | { cmd: "pick"; key: string };

/** What a key press on the deck means — null: not the deck's. Never while
 * typing (the steer box handles its own Enter / Esc), never with Alt, and
 * Ctrl/⌘ only for Undo (Ctrl+Z). */
export function deckKey(e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; shiftKey?: boolean; repeat?: boolean }, editing = false): DeckCommand | null {
  if (editing || e.altKey) return null;
  const mod = !!(e.ctrlKey || e.metaKey);
  const k = e.key;
  if (mod) return k === "z" || k === "Z" ? { cmd: "undo" } : null;
  if (e.repeat) return null;
  // No arrow key decides: an arrow is how a person moves about a page, and
  // → used to approve whatever card was on top.
  switch (k) {
    case "y":
    case "Y":
      return { cmd: "approve" };
    case "n":
    case "N":
      return { cmd: "reject" };
    case "j":
    case "J":
    case "ArrowDown":
      return { cmd: "later" };
    case "k":
    case "K":
    case "ArrowUp":
      return { cmd: "back" };
    case "z":
    case "Z":
      return { cmd: "undo" };
    case "e":
    case "E":
      return { cmd: "details" };
    case "o":
    case "O":
      return { cmd: "open" };
    case "d":
    case "D":
      return { cmd: "diff" };
    case "r":
    case "R":
      return { cmd: "again" };
  }
  if (/^[1-9]$/.test(k) && !e.shiftKey) return { cmd: "pick", key: k };
  return null;
}

/** A swipe's meaning from how far the card moved (px) — null: not far
 * enough, it springs back. Mostly-sideways is Approve/Reject; up is Steer;
 * down is Later. */
export function swipeCommand(dx: number, dy: number, threshold = 90): DeckCommand | null {
  // Only "not now" is a gesture: a sideways swipe decided a card with no
  // word on screen saying it would.
  const ax = Math.abs(dx);
  const ay = Math.abs(dy);
  if (ay < threshold || ax >= ay) return null;
  return dy > 0 ? { cmd: "later" } : null;
}

/** The action a command runs on `card` (approve / reject / steer), or null. */
export function actionOf(card: DecisionCard, cmd: "approve" | "reject" | "steer"): DecisionAction {
  return cmd === "approve" ? card.approve : cmd === "reject" ? card.reject : card.steer;
}

/** A pick (1–9) on a card that shows its options: the option, else null. */
export function pickOption(card: DecisionCard, key: string): DialogOption | null {
  if (card.kind !== "permission" && card.kind !== "choice") return null;
  return card.prep.options?.find((o) => o.key === key) || null;
}

/** Each kind in a few plain words (the card's Details). */
export const KIND_WORDS: Readonly<Record<DecisionKind, string>> = {
  permission: "A permission prompt",
  choice: "A question with choices",
  question: "A question in words",
  ship: "A ship you asked to see first",
  team: "A team run's call",
  route_step: "A route stop waiting for you",
  route_paused: "A route paused before a stop",
  halted: "A route stopped on a failure",
  plan: "A plan waiting for Go",
  ready_to_check: "Finished work to check",
  ready_for_pr: "Pushed work, ready for a PR",
  unattended: "A scheduled or automatic run that didn't succeed",
};

/** "3 left" — the counter's words. */
export function leftWords(n: number): string {
  return n === 0 ? "Nothing left" : n === 1 ? "1 left" : n + " left";
}
