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
import { attentionRows, deviceOfTitle, type FlightWaiting, type NeedsYouRow } from "./needsYou";
import { askingOf } from "./ask";
import { isSelect, selectStage } from "./askSelect";
import { shipVerb, statText, waitingActions, type WaitAction } from "../components/outbox/outbox";
import { STATE_WORDS, type StateTone } from "./stateWords";
import type { Flight } from "./flights";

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
  | "ready_for_pr";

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
  | { op: "flight"; verb: "done" | "skip" | "retry" | "resume" | "skip_paused" }
  /** A Ready to check card's verdict (the typed words ride as the note). */
  | { op: "verdict"; verdict: "looks_good" | "send_back" }
  /** Pushed, ready for a PR: open the PR dialog (a further choice). */
  | { op: "make_pr" };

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
      key: "ask:" + title + "@" + since,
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
  const key = "ask:" + title + "@" + (d?.id || since);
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

function teamCard(w: OutboxWaiting, inst: Instance | undefined): DecisionCard {
  const runId = w.run?.id || "";
  const task = w.run?.task || inst?.run?.task || "";
  const acts = waitingActions(w, { row: !!inst, run: !!runId, task: !!task }).filter((a) => a.key !== "open");
  const primary = acts.find((a) => a.primary && a.key !== "cancel_group" && a.key !== "skip");
  const skip = acts.find((a) => a.key === "skip" || a.key === "cancel_group");
  const name = w.run?.name || "";
  const plan = w.kind === "plan" ? w.preview?.pieces : undefined;
  let want = w.reason || "Needs your call";
  if (w.kind === "plan") want = "Wants to start " + (plan?.length || "its") + (plan?.length === 1 ? " worker" : " workers") + " on a plan";
  else if (w.kind === "release") want = "Has one pull request ready to open for the group";
  else if (w.kind === "check_failed") want = "The check failed on the merged branch";
  else if (w.kind === "budget") want = "Stopped: the team run's budget is used up";
  else if (w.kind === "conflict") want = "Hit a merge conflict and stopped";
  else if (w.kind === "lead_gone") want = "Its lead session is gone — nothing can carry on";
  const budget = w.kind === "budget";
  return {
    key: "wait:" + (w.key || w.kind + ":" + w.title) + "@" + String(w.since || ""),
    kind: "team",
    title: w.title,
    device: deviceOfTitle(w.title),
    chip: { label: budget ? "Budget" : w.kind === "plan" ? "Plan" : "Needs you", tone: w.kind === "check_failed" || w.kind === "conflict" ? "failed" : "attention" },
    want,
    reason: w.kind === "plan" || w.kind === "release" ? w.reason || "" : agentWords(inst?.last_turn),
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
  return {
    id,
    step_id: w?.flight?.step_id || fl?.step?.id || step?.id || "",
    step_title: w?.flight?.step_title || fl?.step?.title || step?.title || "",
    step_kind: fl?.step?.kind || (step as { kind?: string } | undefined)?.kind || "",
    plan: fl?.plan_name || full?.plan_name || w?.text || "",
    reason: full?.reason || w?.reason || "",
  };
}

const remoteRoute = (title: string) =>
  "This route runs on " + (deviceOfTitle(title) || "another device") + " — open it there to move it on";

function routeCard(r: NeedsYouRow, inst: Instance | undefined): DecisionCard | null {
  const fl = routeOf(r, inst);
  const title = r.title;
  const remote = !!title && (title.includes("::") || !!inst?.device);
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
    reason: halted ? agentWords(fl?.reason || r.waiting?.reason, 220) : agentWords(inst?.last_turn),
    prep: { diff: diffOf(inst) },
    hasDiff: hasDiffHere(inst),
    since: r.waiting?.since || inst?.activity_since || 0,
    flight: fl ? { id: fl.id, step_id: fl.step_id, verify } : undefined,
  };
  const can = (label: string, op: DecisionOp, why?: string): DecisionAction =>
    remote ? off(label, remoteRoute(title)) : !fl || !fl.step_id ? off(label, "MindFlock can't tell which stop this is — open the route in the Overview") : { label, op, why };
  if (halted) {
    return {
      ...base,
      kind: "halted",
      chip: chipOfKey("halted"),
      want: "Stopped at " + stepWords + routeName + " — it needs you to retry or skip",
      approve: can("Retry", { op: "flight", verb: "retry" }, "Run the stop again"),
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

// --- The deck ---------------------------------------------------------------------

/** One card per row that waits on a decision, in the "needs you" order,
 * then Ready to check, then pushed-ready-for-a-PR. Pure. */
export function decisionCards(src: DecisionSources): DecisionCard[] {
  const instances = src.instances || [];
  const byTitle = new Map(instances.map((i) => [i.title, i]));
  const rows = attentionRows({ instances, waiting: src.waiting, flights: src.flights, testPlans: src.testPlans });
  const out: DecisionCard[] = [];
  const later: DecisionCard[] = [];
  const seen = new Set<string>();
  const push = (c: DecisionCard | null, to = out) => {
    if (!c || seen.has(c.key)) return;
    seen.add(c.key);
    to.push(c);
  };
  const dialogs = src.dialogs || {};
  for (const r of rows) {
    const inst = byTitle.get(r.title);
    switch (r.kind) {
      case "asking":
      case "approval": {
        const w = r.waiting;
        if (r.kind === "approval" && w && w.kind !== "prompt" && w.kind !== "question") {
          push(w.kind === "approve" ? shipCard(w, inst) : teamCard(w, inst));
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
  for (const c of src.reviews || []) {
    if (c.verdict?.state !== "open") continue;
    push(reviewCard(c, byTitle.get(c.session)));
  }
  return out.concat(later);
}

/** The deck as shown: `done` cards (decided, the server not caught up yet)
 * left out, `later` ones moved to the back in the order they were put
 * there. Pure. */
export function deckOrder(cards: readonly DecisionCard[], later: readonly string[], done: ReadonlySet<string> = new Set()): DecisionCard[] {
  const live = cards.filter((c) => !done.has(c.key));
  const back = new Map(later.map((k, i) => [k, i]));
  const front = live.filter((c) => !back.has(c.key));
  const rear = live.filter((c) => back.has(c.key)).sort((a, b) => back.get(a.key)! - back.get(b.key)!);
  return front.concat(rear);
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
  | { cmd: "approve" }
  | { cmd: "reject" }
  | { cmd: "steer" }
  | { cmd: "later" }
  | { cmd: "undo" }
  | { cmd: "details" }
  | { cmd: "open" }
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
  switch (k) {
    case "ArrowRight":
      return { cmd: "approve" };
    case "ArrowLeft":
      return { cmd: "reject" };
    case "ArrowUp":
    case "s":
    case "S":
      return { cmd: "steer" };
    case "ArrowDown":
      return { cmd: "later" };
    case "z":
    case "Z":
    case "u":
    case "U":
      return { cmd: "undo" };
    case "d":
    case "D":
      return { cmd: "details" };
    case "o":
    case "O":
      return { cmd: "open" };
  }
  if (/^[1-9]$/.test(k) && !e.shiftKey) return { cmd: "pick", key: k };
  return null;
}

/** A swipe's meaning from how far the card moved (px) — null: not far
 * enough, it springs back. Mostly-sideways is Approve/Reject; up is Steer;
 * down is Later. */
export function swipeCommand(dx: number, dy: number, threshold = 90): DeckCommand | null {
  const ax = Math.abs(dx);
  const ay = Math.abs(dy);
  if (ax < threshold && ay < threshold) return null;
  if (ax >= ay) return dx > 0 ? { cmd: "approve" } : { cmd: "reject" };
  return dy < 0 ? { cmd: "steer" } : { cmd: "later" };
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
};

/** "3 left" — the counter's words. */
export function leftWords(n: number): string {
  return n === 0 ? "Nothing left" : n === 1 ? "1 left" : n + " left";
}
