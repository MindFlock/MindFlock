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
 * The map (SPEC §6.2): every kind has exactly ONE Yes (`approve`) and ONE
 * No (`reject`); everything else is an extra (`extras`), never a decision.
 * A null op is shown disabled, with why. The words on the buttons come from
 * lib/buttonWords in the person's set (lib/cardFace picks them):
 *
 *   permission      the dialog's "yes" option · its "no" option (+ why)
 *                   · its other options (Allow always…) in ⋯
 *   choice          the answers as rows 1–n · Cancel (Esc)
 *   question        Yes / No… when it asks yes-or-no, else a reply
 *                   · Stop asking (dismiss)
 *   ship            Commit / Push / Open PR (ship-now) · Not yet… (why)
 *   team            the row's primary (Start the workers, Open the PR,
 *                   Retry, Run the check again) · Skip / Stop / Not this…
 *   route_step      Done · Not right… (why) · extras: Skip this stop
 *                   (Verify: Verified · Not verified…)
 *   route_paused    Carry on · Hold it… (stays paused, why)
 *                   · extras: Skip this stop
 *   halted          Let the agent fix it (op/fix: the agent fixes it,
 *                   then the stop runs again by itself) · Stop the route…
 *                   (why) · extras, shown on the full card: Run it again
 *                   (R), Skip this stop [OD-6, OD-51]
 *   plan            Go (on the session's Map) · Change the plan… (why)
 *   ready_to_check  Looks good: <how far> · Send back… (why)
 *   ready_for_pr    Open the PR (the PR dialog) · Not yet… (why)
 *   unattended      Run it again · Leave it
 *   agent_stopped   Restart it · Leave it
 *
 * `steer` is not a decision: it is the words channel a No's note and the ⋯
 * "Tell it something…" send through (0.24's Steer button). "Not now" (J)
 * puts a card at the back and decides nothing (0.24's Later).
 *
 * A provider that doesn't classify a prompt never shows one (no `asking`,
 * no clarify) — so its card simply doesn't appear. */

import type { AnswerModel } from "./answerBlock";
import type { Dialog, DialogOption, Instance, OutboxWaiting, TestPlan } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import { laneEffect } from "../components/todo/review/model";
import { attentionRows, deviceOfTitle, waitingStepId, type FlightWaiting, type NeedsYouRow } from "./needsYou";
import { askingOf } from "./ask";
import { isSelect, selectStage } from "./askSelect";
import { isFailing } from "../components/dialogs/verify";
import { isVerifySession } from "../components/dialogs/verifySession";
import { shipVerb, statText, waitingActions, type WaitAction } from "../components/outbox/outbox";
import { STATE_WORDS, type StateTone } from "./stateWords";
import type { Flight } from "./flights";
import { UNREAD_RETRY, UNREAD_RETRY_TITLE } from "./stopAsks";
import { checkKey, startAt, startIndex, waitingList } from "./waiting";
import { failureLine, isScheduledRun, rowFailure, runHeadline, type RunFailure } from "./unattended";
import { deriveSessionState, fmtClock, verifyOf } from "./sessionState";
import { lacks } from "./capabilities";
import { buttonWords, EXTRA_WORDS, ONE_WORDING } from "./buttonWords";
import { isPlanDialog, planPromptCard } from "./planPrompt";
import { pastReview } from "./pastReview";
import {
  EXTRA_FAMILY,
  EXTRA_KIND_WORDS,
  EXTRA_TROUBLE,
  EXTRA_TYPE_WORDS,
  extraKindCard,
  helperExtras,
  isExtraKind,
  type ExtraKind,
  type ExtraOp,
} from "../components/decisions/kinds/extra";
import type { Served } from "../components/decisions/kinds/served";

// --- Types ----------------------------------------------------------------------

export type DecisionKind =
  | "permission"
  /** An agent's plan waiting for a go (lib/planPrompt, components/decisions/PlanCard). */
  | "plan_prompt"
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
  | "unattended"
  /** The agent's terminal is gone (it exited or crashed): Restart it. */
  | "agent_stopped"
  /** It hit its usage limit and waits out the window by itself. */
  | "usage_limit"
  /** Its checks (or its pre-commit) failed. */
  | "checks_failed"
  /** Its Verify failed, or left steps only a person can try. */
  | "verify"
  /** The asks 0.24 put elsewhere (T-165, components/decisions/kinds/extra):
   * a project's setup, a budget, an edit outside its zone, the branch
   * moved, the PR's checks. */
  | ExtraKind;

/** The kinds that are news about a session rather than a question from its
 * agent: an agent that stopped, a usage limit, failing checks, a Verify.
 * They are cards in the deck, after what an agent asks; the "need you"
 * number (lib/needsYou `COUNTED_KINDS`) does not count them, so the deck's
 * count stays the rail's, the bell's and the phone's. */
export const TROUBLE_KINDS: readonly DecisionKind[] = ["agent_stopped", "usage_limit", "checks_failed", "verify", ...EXTRA_TROUBLE];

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
  | { op: "flight"; verb: "done" | "skip" | "retry" | "resume" | "skip_paused" | "cancel" | "fix" }
  /** A Ready to check card's verdict (the typed words ride as the note). */
  | {
      op: "verdict";
      verdict: "looks_good" | "send_back";
      /** A Looks good from the server's card (backend core.carry): how far
       * its button said it goes and its words. The server does exactly that,
       * or nothing and says what changed (409 `changed`). */
      far?: string;
      words?: { label: string; effect: string };
    }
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
  | { op: "dismiss" }
  /** Bring a stopped agent back the way its own button would, no words. */
  | { op: "restart" }
  /** Restart every stopped agent the card stands for. */
  | { op: "restart_all"; titles: string[] }
  /** A Verify: a person's verdict (the typed words ride with "not
   * verified"), hand what failed to the session's agent, take a failed one
   * off the list, or open its checks. */
  | { op: "verify"; act: "verified" | "not_verified" | "fix" | "dismiss" | "open"; plan: string }
  /** An answer of a T-165 card (components/decisions/kinds/extra). */
  | ExtraOp;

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

/** A button that is not the decision (SPEC §6.2's extras): Run it again,
 * Skip this stop. */
export interface DecisionExtra extends DecisionAction {
  /** Its key on the card ("R"); none when absent. */
  key?: string;
  /** The full card (the stack, a session's page, a tile alone) shows it as
   * a quiet button at the left of the No / Yes row; the compact card keeps
   * it in ⋯ [OD-51]. The server's card contract has the same flag. */
  show_on_full?: boolean;
}

/** The words channel (not a decision): what a No's note and "Tell it
 * something…" send. */
export interface DecisionSteer extends DecisionAction {
  /** The one-line box's placeholder. */
  placeholder: string;
}

export interface DecisionPrep {
  /** The command it wants to run. */
  command?: string;
  /** The file it wants to change (a file prompt's path). */
  file?: string;
  /** The dialog's or the question's own words. */
  question?: string;
  /** Its options (a choice, and a permission's — keys 1–9). */
  options?: DialogOption[];
  /** "3 files +120 −8": a compact diff summary (the diff opens below). */
  diff?: { files: number; add: number; del: number };
  /** The commit message or PR title it will use. */
  message?: string;
  /** The message can still be changed on the card (a ship held before its
   * commit: the "The message" fold's pencil). */
  editMessage?: boolean;
  /** A group's plan: one line per worker. */
  plan?: Array<{ title: string; paths: string[] }>;
  /** An agent's own plan, waiting for a go (kind `plan_prompt`). */
  agentPlan?: import("../api/types").DialogPlan;
  /** What the agent says it did (a check card's claims). */
  claims?: string[];
  /** The same claims with their evidence's result: the checklist. */
  checks?: Array<{ text: string; result: "pass" | "fail" | "none" }>;
  /** What a person should try (a check card's steps), and what they said
   * of each ("doesnt" goes along with a Send back by itself). */
  steps?: Array<{ text: string; expect: string; result?: "works" | "doesnt" | null }>;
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
  /** The one Yes. */
  approve: DecisionAction;
  /** The one No. */
  reject: DecisionAction;
  /** Everything else that is not a decision, in order. */
  extras?: DecisionExtra[];
  /** The words channel (see DecisionSteer). */
  steer: DecisionSteer;
  /** The session's diff can be opened below (it has a worktree here). */
  hasDiff: boolean;
  /** When it started waiting (epoch s; 0 unknown). */
  since: number;
  // What the actions address:
  /** `unread`: the stop finished but its result could not be read
   * (lib/stopAsks); `said` what it said. */
  flight?: { id: string; step_id: string; verify?: boolean; unread?: boolean; said?: string; stepKind?: string; stepTitle?: string };
  /** A card about a to-do of Your list (`todoCard`): its id. */
  todo?: { id: string };
  /** A Verify card: its checks, opened from the card's menu. */
  verifyOpen?: DecisionAction;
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
  /** unattended: the run's key when a schedule started it — its card opens
   * Incoming › Scheduled on its row (lib/unattended isScheduledRun). */
  scheduledKey?: string;
  /** One card for several sessions (agents that stopped together): their
   * titles. `title` is "" then. */
  group?: { titles: string[] };
  /** A Ready to check card: how far a Yes ships it by itself ("commit",
   * "push", "pr", "merge"; "" = nothing ships). */
  ships?: string;
  /** A pushed session whose PR step failed: why (lib/decisions `prFailed`;
   * the server's decisions.pr_failed). The card says "Pushed, but couldn't
   * open the PR: <why>" and Try again. */
  prFailed?: string;
  /** The item of lib/waiting's one list this card is (a Needs-you row's
   * key, "check:<id>", a ready row's key): what a door names to start here. */
  rowKey?: string;
  /** A card drawn from the server's copy (kind "ask",
   * components/decisions/kinds/served): the served card's facts. */
  served?: Served;
  /** The answer block's model (lib/answerBlock), when the server sent one. */
  answer?: AnswerModel | null;
  /** The server's paragraph (backend core.decisions_story), when the card
   * was drawn from its copy or the stack matched it to one. */
  story?: string;
  storyFrom?: string;
  /** The server's project line and what happens if nobody answers (w150),
   * when the card was drawn from its copy or the stack matched it to one. */
  project?: import("./oneList").ProjectLine | null;
  ifNoAnswer?: string;
  /** A dialog MindFlock could not read as data: the card shows the
   * session's own terminal, live (components/decisions/QuestionBlock
   * LiveTerm). */
  unread?: boolean;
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
  /** Card keys taken off the list for good on this browser: a session's
   * next ask of the same kind comes up in their place (a zone card's next
   * file). */
  dismissed?: ReadonlySet<string> | null;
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

/** The file a permission prompt asks about ("Edit file", "Create file": the
 * path is its detail), or undefined — never for a command. The server's
 * twin: core/decisions.py `dialog_file`. */
export function dialogFile(d: Pick<Dialog, "command" | "heading" | "detail"> | null | undefined): string | undefined {
  if (!d || d.command || !/\bfile\b/i.test(d.heading || "")) return undefined;
  return (d.detail || "").trim() || undefined;
}

/** What a permission dialog asks, in words anyone reads: "Wants to run a
 * command", "Wants to change a file". */
export function dialogWant(d: Pick<Dialog, "question" | "command" | "heading" | "kind"> | null | undefined): string {
  if (!d) return "Wants your permission";
  if (d.kind === "select") return "Asks you to choose";
  const q = ((d.heading || "") + " " + (d.question || "")).toLowerCase();
  if (/\btrust\b/.test(q)) return "Wants your OK to work in this folder";
  // A command is a command, whatever its description says (walk F11; the
  // server's decisions.dialog_want says the same).
  if (d.command || /\b(bash|shell)\b|\bcommand\b/.test((d.heading || "").toLowerCase())) return "Wants to run a command";
  if (/\b(edit|make this edit|write|overwrite|modify|apply (this|the) (patch|change))/.test(q)) return "Wants to change a file";
  if (/\bcreate\b/.test(q)) return "Wants to create a file";
  if (/\b(fetch|web ?search|url|website|browse)\b/.test(q)) return "Wants to look something up on the web";
  if (/\bdelete|remove\b/.test(q)) return "Wants to delete something";
  if (d.command) return "Wants to run a command";
  return "Wants your permission";
}

const chipOfKey = (k: keyof typeof STATE_WORDS) => ({ label: STATE_WORDS[k].label, tone: STATE_WORDS[k].tone });

const off = (label: string, why: string): DecisionAction => ({ label, op: null, why });

/** The words channel's label where a card has no words of its own. */
const TELL = EXTRA_WORDS.tellIt;

/** Words to the agent: the channel every card with a session has (a No's
 * note, "Tell it something…"). Not a decision. */
function steerSend(title: string, opts: { label?: string; placeholder?: string; why?: string } = {}): DecisionSteer {
  if (!title) return { label: TELL, op: null, why: "No session to tell — this one is about the whole group", placeholder: "" };
  return {
    label: opts.label || TELL,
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
    const wait = off("Yes", "Reading the prompt…");
    return {
      ...base,
      key: askKey || "ask:" + title + "@" + since,
      kind: "permission",
      chip: chipOfKey("permission"),
      want: "Wants your permission",
      prep: { diff: diffOf(inst) },
      approve: wait,
      reject: { ...wait, label: "No" },
      steer: { ...wait, label: TELL, placeholder: "" },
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
        ? off("Yes", "It asks you to choose — press 1–" + Math.min(9, d.options.length) + " for an answer, or Steer")
        : off("Yes", "It asks several things at once — answer them in its pop-up (Open)"),
      reject: { label: "Cancel", op: { op: "select", act: "cancel" }, why: "Close the question without an answer (Esc)" },
      steer: words
        ? {
            label: words.kind === "chat" ? "Chat about this" : "Type an answer",
            op: { op: "select", act: words.kind === "chat" ? "chat" : "text", key: words.key },
            why: words.label,
            placeholder: words.kind === "chat" ? "What to talk about…" : "Your answer…",
          }
        : { label: TELL, op: null, why: "This question takes no typed answer", placeholder: "" },
    };
  }
  if (!d || !d.parsed) {
    const why = "MindFlock could not turn this one into buttons; answer it in its terminal on the card";
    return {
      ...base,
      key,
      kind: "permission",
      chip: chipOfKey("permission"),
      want: dialogWant(d),
      prep: { question: d?.question || "", command: d?.command || undefined, file: dialogFile(d), diff: diffOf(inst) },
      approve: off("Yes", why),
      reject: off("No", why),
      steer: { label: TELL, op: null, why, placeholder: "" },
      unread: true,
    };
  }
  // A plan waiting for a go: the plan on the card, and buttons that name
  // the choice they press (lib/planPrompt).
  if (isPlanDialog(d)) return planPromptCard({ ...base, key, diff: diffOf(inst), steerOff: TELL }, d);
  const yes = d.options.find((o) => o.kind === "yes");
  const no = d.options.find((o) => o.kind === "no");
  return {
    ...base,
    key,
    kind: "permission",
    chip: chipOfKey("permission"),
    want: dialogWant(d),
    prep: { command: d.command || undefined, file: dialogFile(d), question: d.question, options: d.options, diff: diffOf(inst) },
    approve: yes
      ? { label: "Yes", op: { op: "answer", key: yes.key }, why: "Press " + yes.key + ": " + yes.label }
      : off("Yes", "This prompt has no plain Yes — press 1–" + Math.min(9, d.options.length) + " for one of its options"),
    reject: no
      ? { label: "No", op: { op: "answer", key: no.key }, why: "Press " + no.key + ": " + no.label }
      : off("No", "This prompt has no No — press 1–" + Math.min(9, d.options.length) + " for one of its options"),
    steer: no
      ? {
          label: TELL,
          op: { op: "answer_then_send", key: no.key },
          why: "Say no, then tell it what to do instead",
          placeholder: "No — instead…",
        }
      : { label: TELL, op: null, why: "This prompt has no No to answer before your words", placeholder: "" },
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
    approve: off("Yes", "It asked in words — answer it in words"),
    reject: { label: "Stop asking", op: { op: "dismiss_question" }, why: "Takes the question off the list. Nothing is sent" },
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
      editMessage: (w.actions || []).includes("edit_message") && (w.step || "commit") === "commit",
      diff: p.files || p.add || p.del ? { files: p.files || 0, add: p.add || 0, del: p.del || 0 } : diffOf(inst),
    },
    approve: { label: verb, op: { op: "ship_now" }, why: verb + " now, with the message shown — you asked to see it first" },
    reject: { label: ONE_WORDING.ship.no, op: { op: "send" }, why: "Nothing ships. The agent gets your why" },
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
        : off("Run it now", "Nothing to run again from here — its start is on " + (u?.device || "the computer it ran on")),
    reject: dismiss ? { label: "Dismiss", op: { op: "wait", key: "dismiss" }, why: dismiss.title } : off("Dismiss", "Nothing to dismiss"),
    steer: inst
      ? steerSend(w.title, { placeholder: "Tell its agent what to do…" })
      : { label: TELL, op: null, why: "No session to tell — this run never got one", placeholder: "" },
    hasDiff: hasDiffHere(inst),
    since: failure?.at || w.since || 0,
    failure,
    runName: u?.name || "",
    scheduledKey: u?.key && isScheduledRun(u) ? u.key : undefined,
  };
}

// --- News about a session: stopped, limited, failing, Verify ------------------

const LEAVE: DecisionAction = { label: "Dismiss", op: { op: "dismiss" }, why: "Takes it off this list. Nothing else changes" };

/** A restart's words for an agent that picks up its conversation; one that
 * can't says so instead (lib/capabilities, the `resume` row). */
const AGAIN_WITH = "Starts the agent again, with its conversation";

/** The agent's terminal is gone (it exited, crashed, or was killed for
 * memory): Restart brings it back, resuming its conversation (or, for an
 * agent that can't, in a new one, said so). */
function agentStoppedCard(inst: Instance, why: string, verb = ""): DecisionCard {
  return {
    key: "stopped:" + inst.title + "@" + String(inst.activity_since || 0),
    kind: "agent_stopped",
    title: inst.title,
    device: deviceOfTitle(inst.title) || "",
    chip: { label: STATE_WORDS.offline?.label || "Agent closed", tone: "failed" },
    want: "Its agent stopped — nothing runs until it is restarted",
    reason: why,
    prep: { diff: diffOf(inst) },
    approve: { label: verb && verb !== "Restart" ? verb : "Restart it", op: { op: "restart" }, why: lacks(inst.provider, "resume") || AGAIN_WITH },
    reject: { ...LEAVE, why: "Takes it off this list. The agent stays stopped" },
    steer: { label: "Restart it with a note", op: { op: "revive_send" }, why: "Restarts it. Your note goes in when it is ready", placeholder: "What should it do when it's back?" },
    hasDiff: hasDiffHere(inst),
    since: inst.activity_since || 0,
  };
}

/** How many stopped agents get one card each; from this many on they share
 * one ("5 agents stopped", Restart all): after a crash every session is
 * down at once, and one card per session would bury what the agents ask. */
export const STOPPED_TOGETHER = 2;

/** "a, b, c and 2 more" — the sessions a shared card stands for. */
export function namesLine(names: readonly string[], max = 3): string {
  const shown = names.slice(0, max);
  const rest = names.length - shown.length;
  if (rest > 0) return shown.join(", ") + " and " + rest + " more";
  return shown.length > 1 ? shown.slice(0, -1).join(", ") + " and " + shown[shown.length - 1] : shown.join("");
}

/** One card for several stopped agents. `cards` are their own cards. */
export function agentsStoppedCard(cards: readonly DecisionCard[]): DecisionCard {
  const titles = cards.map((c) => c.title);
  const since = Math.min(...cards.map((c) => c.since || Infinity));
  // Each own card's Restart words: an agent that can't pick up its
  // conversation said so there, and says so here (once per sentence).
  const fresh = [...new Set(cards.map((c) => c.approve?.why || "").filter((w) => w && w !== AGAIN_WITH))];
  return {
    key: "stopped-all:" + [...titles].sort().join("|"),
    kind: "agent_stopped",
    title: "",
    device: "",
    chip: cards[0].chip,
    want: titles.length + " agents stopped. Nothing runs in them until they are restarted",
    // (The view says them by the names they are shown under.)
    reason: namesLine(titles),
    prep: {},
    approve: { label: "Restart all", op: { op: "restart_all", titles }, why: "Starts each agent again, two at a time" + (fresh.length ? ". " + fresh.join(" ") : ", with its conversation") },
    reject: { ...LEAVE, why: "Takes it off this list. The agents stay stopped" },
    steer: { label: TELL, op: null, why: "Open a session to restart it with a note", placeholder: "" },
    hasDiff: false,
    since: Number.isFinite(since) ? since : 0,
    group: { titles },
  };
}

/** It hit its usage limit. Nothing to decide: it carries on by itself when
 * the window resets, and the card says when. */
function usageLimitCard(inst: Instance, resumeAt: number | undefined): DecisionCard {
  return {
    key: "limit:" + inst.title + "@" + String(resumeAt || inst.activity_since || 0),
    kind: "usage_limit",
    title: inst.title,
    device: deviceOfTitle(inst.title) || "",
    chip: { label: "Usage limit", tone: "attention" },
    want: resumeAt ? "Hit its usage limit — it carries on at " + fmtClock(resumeAt) : "Hit its usage limit — it carries on when the limit resets",
    reason: "Nothing is lost: what it was doing waits in its queue.",
    prep: {},
    approve: { label: "OK, let it wait", op: { op: "dismiss" }, why: "Takes it off this list. It carries on when the limit resets" },
    reject: off("", ""),
    steer: { label: TELL, op: null, why: "It can't read a note until the limit resets", placeholder: "" },
    hasDiff: false,
    since: inst.activity_since || 0,
  };
}

/** Its checks failed (pushing waits on them), or its pre-commit did. */
function checksFailedCard(inst: Instance, precommit: boolean): DecisionCard {
  const step = String(inst.failed_step || inst.check?.failed_step || "").trim();
  const what = precommit ? "pre-commit" : "checks";
  return {
    key: "checks:" + inst.title + "@" + String(inst.activity_since || 0) + ":" + step,
    kind: "checks_failed",
    title: inst.title,
    device: deviceOfTitle(inst.title) || "",
    chip: { label: precommit ? "Pre-commit failed" : "Checks failing", tone: "failed" },
    want: (precommit ? "Its pre-commit failed" : "Its checks failed") + (step ? " at “" + step + "”" : ""),
    reason: precommit ? "The commit did not happen." : "Pushing waits until they pass.",
    prep: { diff: diffOf(inst) },
    approve: {
      label: "Please fix it",
      op: { op: "revive_send", text: "The " + what + " failed" + (step ? " at “" + step + "”" : "") + ". Find out why, fix it, and run " + (precommit ? "the commit" : "the checks") + " again." },
      why: "Tells the agent to find out why, fix it and run " + (precommit ? "the commit" : "them") + " again",
    },
    reject: LEAVE,
    steer: steerSend(inst.title, { placeholder: "Tell it what to do about it…" }),
    hasDiff: hasDiffHere(inst),
    since: inst.activity_since || 0,
  };
}

/** The session's own Verify: it failed (or is blocked), or it left steps
 * only a person can try. */
function verifyCard(inst: Instance): DecisionCard | null {
  const v = verifyOf(inst);
  if (!v || !v.plan || (v.state !== "needs_you" && v.state !== "failed" && v.state !== "blocked")) return null;
  const base = {
    key: "verify:" + v.plan + "@" + String(v.at || 0) + ":" + v.state,
    kind: "verify" as const,
    title: inst.title,
    device: deviceOfTitle(inst.title) || "",
    hasDiff: hasDiffHere(inst),
    since: v.at || inst.activity_since || 0,
  };
  const open: DecisionAction = { label: "Open the checks", op: { op: "verify", act: "open", plan: v.plan }, why: "Shows every step of this Verify", opens: true };
  if (v.state === "needs_you") {
    const n = v.human_steps?.length || Number(v.steps?.human) || 0;
    return {
      ...base,
      chip: { label: "Confirm verified", tone: "attention" },
      want: n ? "Verify left " + n + (n === 1 ? " step" : " steps") + " for you to try" : "Verify waits for you to confirm",
      reason: v.detail || "",
      prep: { steps: (v.human_steps || []).map((x) => ({ text: x.text, expect: x.expect || "" })), diff: diffOf(inst) },
      approve: { label: "Verified", op: { op: "verify", act: "verified", plan: v.plan }, why: "Marks it verified: you tried the steps and they worked" },
      reject: off("", ""),
      steer: { label: "Not verified", op: { op: "verify", act: "not_verified", plan: v.plan }, why: "The agent gets what you saw and fixes it", placeholder: "What did you see?" },
      verifyOpen: open,
    };
  }
  const failed = v.failed_steps?.[0];
  return {
    ...base,
    chip: { label: v.state === "blocked" ? "Verify blocked" : "Verify failed", tone: "failed" },
    want: v.state === "blocked" ? "Its Verify could not finish" : "Its Verify failed" + (v.failed_steps?.length > 1 ? " on " + v.failed_steps.length + " steps" : ""),
    reason: failed ? failed.text + (failed.note ? " — " + failed.note : "") : v.detail || "",
    prep: { diff: diffOf(inst) },
    approve: { label: "Please fix it", op: { op: "verify", act: "fix", plan: v.plan }, why: "Its agent gets what failed, fixes it, then Verify runs again" },
    reject: { label: "Dismiss", op: { op: "verify", act: "dismiss", plan: v.plan }, why: "Takes it off the list. You have seen it" },
    steer: steerSend(inst.title, { placeholder: "Tell it what to do about it…" }),
    verifyOpen: open,
  };
}

/** A Verify with no session row saying so (a check on a branch, or one whose
 * session is closed): its checks are the place to answer it. */
function behaviorsCard(p: TestPlan, failing: boolean): DecisionCard {
  return {
    key: "verify:" + p.id + "@" + (failing ? "failed" : "you"),
    kind: "verify",
    title: "",
    device: "",
    chip: { label: failing ? "Verify failed" : "Confirm verified", tone: failing ? "failed" : "attention" },
    want: (failing ? "Verify failed: " : "Verify waits on you: ") + (p.title || p.branch || p.id),
    reason: p.branch ? "On " + p.branch : "",
    prep: {},
    approve: { label: "Open the checks", op: { op: "verify", act: "open", plan: p.id }, why: failing ? "Shows what failed, and the ways to fix it" : "Shows the steps it left for you to try", opens: true },
    reject: LEAVE,
    steer: { label: TELL, op: null, why: "No session to tell — answer it in its checks", placeholder: "" },
    hasDiff: false,
    since: 0,
    runName: p.title || p.branch || "",
  };
}

/** Who a card's toast names ("Run it now — “Docs sweep”"): its session, else
 * the run that never got one, else the team run. */
export function cardSubject(card: Pick<DecisionCard, "title" | "kind" | "runName" | "group" | "todo" | "served">, windowName: (t: string) => string): string {
  if (card.title) return windowName(card.title);
  // A server card about no session names what it is about ("mac-mini",
  // "search-index and api-docs", a follow-up): MindFlock's own questions
  // read "Yes, it can — mac-mini", never "— the team run" (judge 2, D8).
  if (card.served?.subject) return card.served.subject;
  if (card.group) return card.group.titles.length + " agents";
  if (card.kind === "unattended") return card.runName ? "“" + card.runName + "”" : "this run";
  if (card.kind === "verify") return card.runName ? "“" + card.runName + "”" : "this Verify";
  if (card.todo) return "Your list";
  return "the team run";
}

/** A to-do of Your list that waits on you (the server's `todo` waiting
 * row): its card says what waits and opens Your list, where its answers
 * are. It is in Needs you and its count like any other waiting row. */
export function todoCard(w: OutboxWaiting): DecisionCard {
  const approval = w.todo?.why !== "trouble";
  return {
    key: "wait:" + (w.key || "todo") + "@" + String(w.since || ""),
    kind: "team",
    title: "",
    device: "",
    chip: { label: approval ? "Approval" : "Your list", tone: "attention" },
    want: "On your list: " + (w.text || "a to-do"),
    reason: w.reason || "",
    prep: {},
    approve: { label: "Open Your list", op: null, opens: true, why: approval ? "Approve it, or say you will do it yourself, on the to-do" : "Have an agent check again, or take it back, on the to-do" },
    reject: off("No", "Nothing to turn down here — its answers are on the to-do"),
    steer: { ...off(TELL, "Its answers are on the to-do, in Your list"), placeholder: "" },
    hasDiff: false,
    since: w.since || 0,
    todo: { id: w.todo?.id || "" },
  };
}

/** A team run paused at its budget: its Yes resumes it with twice the
 * budget it hit ("<run> hit $5.00"), as the server's own card does
 * (backend core/decisions, kind budget); no amount in the row: it resumes as
 * it is. */
export function raiseRun(runId: string, name: string, reason: string): DecisionAction {
  const hit = /\$([0-9]+(?:\.[0-9]+)?)/.exec(reason);
  const usd = hit ? Math.round(parseFloat(hit[1]) * 2 * 100) / 100 : 0;
  return {
    label: "Raise the budget",
    op: { op: "extra", act: "raise_run", id: runId, name, usd },
    why: usd ? "Resumes the run with a $" + usd.toFixed(2) + " budget" : "Resumes the run",
  };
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
      ? runId
        ? raiseRun(runId, name, w.reason || "")
        : off("Raise the budget", "This row has no team run to act on")
      : primary
        ? { label: primary.label, op: { op: "wait", key: primary.key }, why: primary.title }
        : off("Yes", runId ? "Nothing to approve here — open it to see what it needs" : "This row has no team run to act on"),
    reject: budget
      ? (w.actions || []).includes("stop") && runId
        ? { label: "Stop the run", op: { op: "cancel_run" }, why: "Cancel the team run — nothing new starts or ships; sessions and branches stay" }
        : off("No", "Nothing to turn down here")
      : skip
        ? { label: skip.label, op: { op: "wait", key: skip.key }, why: skip.title }
        : off("No", "Nothing to turn down here — tell the lead in words instead"),
    steer: steerSend(inst ? w.title : "", { placeholder: "Tell the lead what to change…" }),
    // The helper memory card's other answers (Allow it, Keep restarting it,
    // Change the allowance…) in ⋯.
    extras: w.kind === "helper_memory" ? helperExtras(w, [primary?.key || "", skip?.key || ""]) : undefined,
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
    flight: fl ? { id: fl.id, step_id: fl.step_id, verify, stepKind: fl.step_kind, stepTitle: fl.step_title } : undefined,
    failure,
  };
  const can = (label: string, op: DecisionOp, why?: string): DecisionAction =>
    peer ? off(label, peerRoute(inst)) : !fl || !fl.step_id ? off(label, "MindFlock can't tell which stop this is — open the route on the Canvas") : { label, op, why };
  const extra = (label: string, op: DecisionOp, why: string, more: Partial<DecisionExtra> = {}): DecisionExtra => ({ ...can(label, op, why), ...more });
  // The route runs on another of your devices: its stop moves on there
  // (lib/routeRemote), but ending it, or handing words to its agent through
  // the route, happens on that device.
  const elsewhere = peer ? peerRoute(inst) : base.device ? "This route runs on " + base.device + " — open it there" : "";
  // Words reach a session on another device (the send path forwards); a
  // peer's shared session is read-only.
  const words = (label: string, why: string): DecisionAction => (peer ? off(label, peerRoute(inst)) : title ? { label, op: { op: "send" }, why } : off(label, "No session to tell"));
  if (halted) {
    // A failed stop (SPEC §6.2, OD-6, OD-51): Yes = the agent fixes it and
    // the stop runs again by itself; No = end the route here, with why. Run
    // it again and Skip this stop are extras the full card shows as buttons.
    const [fixWord, stopWord] = buttonWords("failed_stop");
    const fix = !title
      ? off(fixWord, "This route has no session whose agent could fix it")
      : elsewhere
        ? off(fixWord, elsewhere)
        : can(fixWord, { op: "flight", verb: "fix" }, "The agent fixes it, then " + stepWords + " runs again");
    return {
      ...base,
      kind: "halted",
      chip: chipOfKey("halted"),
      // The run, as the notification named it; the facts below say why.
      want: failure ? runHeadline(inst?.flight?.by, fl?.plan || "", failure) : "Stopped at " + stepWords + routeName,
      approve: fix,
      reject: elsewhere ? off(stopWord, elsewhere) : can(stopWord, { op: "flight", verb: "cancel" }, "Ends the route here; the work and the branch stay"),
      extras: [
        extra(EXTRA_WORDS.runAgain, { op: "flight", verb: "retry" }, failure?.retry || "Runs the stop again as it is, with no fix", { key: "R", show_on_full: true }),
        extra(EXTRA_WORDS.skipStop, { op: "flight", verb: "skip" }, "Moves on; the stop is marked skipped, not done", { show_on_full: true }),
      ],
      steer: steerSend(title, { placeholder: "What should it fix?", why: "Your words go to the agent. The route stays stopped" }),
    };
  }
  if (paused) {
    const [goWord, holdWord] = buttonWords("paused");
    return {
      ...base,
      kind: "route_paused",
      chip: chipOfKey("paused"),
      want: "Paused before " + stepWords + routeName + " — carry on?",
      approve: can(goWord, { op: "flight", verb: "resume" }, "Run " + stepWords),
      // Hold it… [OD-7]: it stays paused and the agent gets your why.
      reject: words(holdWord, "Stays paused. The agent gets your why"),
      extras: [extra(EXTRA_WORDS.skipStop, { op: "flight", verb: "skip_paused" }, "Skips " + stepWords + " and carries on")],
      steer: steerSend(title),
    };
  }
  // A stop that finished but whose result could not be read (the row's
  // flight.step.ask, lib/stopAsks `unread`): the card asks that, with that
  // ask's own answers. Done would count it as passed in one press.
  const rowStep = inst?.flight?.id === fl?.id && inst?.flight?.step?.id === fl?.step_id ? inst?.flight?.step : undefined;
  if (fl && state === "waiting_you" && rowStep?.ask === "unread") {
    const said = String(rowStep.said || "").trim();
    return {
      ...base,
      kind: "route_step",
      chip: chipOfKey("your_step"),
      want: String(rowStep.note || "").trim() || (fl.step_title || "A stop") + " finished but its result could not be read",
      flight: { id: fl.id, step_id: fl.step_id, unread: true, said },
      approve: can(UNREAD_RETRY, { op: "flight", verb: "retry" }, UNREAD_RETRY_TITLE),
      reject: elsewhere ? off(buttonWords("failed_stop", "plain")[1], elsewhere) : can(buttonWords("failed_stop", "plain")[1], { op: "flight", verb: "cancel" }, "Ends the route here. The work and the branch stay"),
      extras: [extra(EXTRA_WORDS.skipStop, { op: "flight", verb: "skip" }, "Moves on; the stop is marked skipped, not done")],
      steer: steerSend(title),
    };
  }
  const [doneWord, notWord] = verify ? [ONE_WORDING.verify.yes, ONE_WORDING.verify.no] : buttonWords("stop");
  return {
    ...base,
    kind: "route_step",
    chip: chipOfKey("your_step"),
    want: verify ? "Wants you to check its work (" + (fl?.step_title || "Verify") + ")" : "Waiting for you at " + stepWords + routeName,
    approve: can(doneWord, { op: "flight", verb: "done" }, verify ? "Done — a Verify stop opens its checks if they still need answers" : "Marks this stop done. The route goes on"),
    reject: words(notWord, "The agent gets your why and fixes it"),
    extras: [extra(EXTRA_WORDS.skipStop, { op: "flight", verb: "skip" }, "Moves on; the stop is marked skipped, not done")],
    steer: steerSend(title, verify ? { placeholder: "What's wrong?", why: "Tell the agent what to fix" } : {}),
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
    approve: { label: buttonWords("plan", "plain")[0], op: null, why: "Go is on the session's Map, where the plan's files and zones are — open it there", opens: true },
    reject: { label: buttonWords("plan", "plain")[1], op: { op: "send" }, why: "It re-plans with your note" },
    steer: steerSend(r.title, { placeholder: "Change the plan…" }),
    hasDiff: hasDiffHere(inst),
    since: inst?.activity_since || 0,
  };
}

/** Why a Yes that went to a PR stopped after its push ("" = it didn't): its
 * Fast-track run halted on the way to the PR, with a reason (the server's
 * decisions.pr_failed, judge 3 D10). Pure. */
export function prFailed(inst: Pick<Instance, "autopilot">): string {
  const a = inst.autopilot;
  if (!a || a.state !== "halted" || (a.depth !== "pr" && a.depth !== "merge")) return "";
  return String(a.reason || "").replace(/\s+/g, " ").trim();
}

/** "Pushed, but couldn't open the PR: <why>". */
export function prFailedLine(why: string): string {
  return "Pushed, but couldn't open the PR: " + why.replace(/\.$/, "");
}

function readyForPrCard(inst: Instance): DecisionCard {
  const failed = prFailed(inst);
  return {
    key: "pr:" + inst.title + "@" + String(inst.branch || ""),
    kind: "ready_for_pr",
    title: inst.title,
    device: deviceOfTitle(inst.title),
    chip: { label: "Pushed", tone: failed ? "failed" : "quiet" },
    want: failed ? prFailedLine(failed) : "Its work is pushed — open a pull request?",
    prFailed: failed || undefined,
    reason: agentWords(inst.last_report?.summary || inst.last_turn),
    prep: { diff: diffOf(inst) },
    approve: inst.title.includes("::")
      ? off("Open PR…", "This session is on " + deviceOfTitle(inst.title) + " — open its PR there")
      : { label: "Open PR…", op: { op: "make_pr" }, why: "Opens the PR dialog, where you pick the base and confirm", opens: true },
    reject: { label: ONE_WORDING.ready_for_pr.no, op: { op: "send" }, why: "No PR yet. The agent gets your why" },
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
      steps: (c.steps || []).map((s) => ({ text: s.text, expect: s.expect, result: s.result })),
    },
    approve: { label: "Looks good", op: { op: "verdict", verdict: "looks_good" }, why: reviewEffect(shipsOf(inst)) },
    reject: live
      ? { label: "Send back", op: { op: "verdict", verdict: "send_back" }, why: "Send it back to the agent to fix" }
      : off("Send back", "Its session is closed, so it can't take it back"),
    steer: live
      ? { label: "Send back with a note", op: { op: "verdict", verdict: "send_back" }, why: "Your note goes to the agent with the card", placeholder: "What's wrong?" }
      : { label: TELL, op: null, why: "Its session is closed — nothing to tell", placeholder: "" },
    hasDiff: hasDiffHere(inst),
    since: c.finished_at || 0,
    review: c.id,
    ships: shipsOf(inst),
  };
}

/** How far a Looks good carries the session by itself: its Fast-track's
 * rung ("" when it has none, or the session is not here). The server reads
 * the same record (addons/todo/review.py). */
export function shipsOf(inst: Instance | undefined): string {
  const d = String(inst?.autopilot?.depth || "");
  return d === "commit" || d === "push" || d === "pr" || d === "merge" ? d : "";
}

/** What a Looks good does, as one plain sentence: the server's words
 * (components/todo/review/model `laneEffect`, decisions.py `_lane_effect`),
 * "Marks it reviewed — nothing ships" when it has no rung. */
export function reviewEffect(ships: string): string {
  return laneEffect(ships);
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
  if (card.kind === "plan_prompt")
    return yes ? "Yes, start on the plan you made, and ask me before each edit." : "No, keep planning. Wait for my note.";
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
  needsAgent(op) || (!!op && (op.op === "ship_now" || op.op === "make_pr" || op.op === "dismiss_question" || (op.op === "verdict" && op.verdict === "send_back") || (op.op === "flight" && op.verb === "fix")));

/** The card for a session that isn't up: every action that needs the agent
 * brings it back first, or (gone) starts a new session with the card's
 * context — never a disabled dead end. Pure. */
export function withPresence(card: DecisionCard, presence: Presence, where: CardWhere): DecisionCard {
  const out: DecisionCard = { ...card, presence, where: { ...where, branch: where.branch || card.where?.branch || "" } };
  if (!card.title || presence === "up" || card.loading) return out;
  // News about the session itself: its buttons already say what they do to
  // a session that is down (Restart it, Dismiss), so they stay as they are.
  // So do the T-165 asks: none of their answers needs the agent up.
  if ((TROUBLE_KINDS.includes(card.kind) || isExtraKind(card.kind)) && presence !== "gone") return out;
  const verb = where.revive || "Restart";
  if (presence === "down" || presence === "closed") {
    const back = (label: string, text?: string): DecisionAction => ({
      label,
      op: { op: "revive_send", text },
      why: verb + "s it first. Your words go in when it is ready",
    });
    const steerPlaceholder = card.steer.placeholder || "Tell it what to do…";
    if (card.kind === "ready_to_check") {
      out.reject = { label: "Send back", op: { op: "verdict", verdict: "send_back" }, why: verb + " it, then send it back to fix", revive: true };
      out.steer = { label: "Send back with a note", op: { op: "verdict", verdict: "send_back" }, why: verb + " it, then your note goes with the card", placeholder: "What's wrong?", revive: true };
      return out;
    }
    out.steer = { label: card.steer.op || card.kind === "question" ? card.steer.label : TELL, op: { op: "revive_send" }, why: verb + "s it. Your note goes in when it is ready", placeholder: steerPlaceholder };
    if (card.kind === "permission" || card.kind === "choice" || card.kind === "plan_prompt") {
      out.approve = card.kind === "permission" || card.kind === "plan_prompt" ? back(card.approve.label, promptWords(card, true)) : out.approve;
      out.reject = back(card.reject.label, card.kind === "choice" ? "Never mind that question. Carry on without it." : promptWords(card, false));
      if (card.kind === "choice") out.approve = off("Yes", "Pick one of its options (1–9) — it gets your pick when it's back");
    }
    if (needsSession(out.approve.op) && out.approve.op?.op !== "revive_send") out.approve = { ...out.approve, revive: true };
    // A No that is words to the agent (Hold it…, Not right…, Not yet…):
    // the words wait on its queue until it is back.
    if (card.reject.op?.op === "send") out.reject = { label: card.reject.label, op: { op: "revive_send" }, why: verb + "s it first. Your words go in when it is ready" };
    return out;
  }
  if (presence === "away") {
    const dev = deviceOfTitle(card.title) || "another computer";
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
  const fresh: DecisionAction = { label: "Start a new one with this", op: { op: "fresh" }, why: "Starts one " + place + " with what this one was doing" };
  out.steer = { label: "Start a new session with a note", op: { op: "fresh" }, why: "The new session gets what this one was doing, and your note", placeholder: "What should the new session do?" };
  if (needsSession(card.approve.op) || !card.approve.op) out.approve = fresh;
  if (needsSession(card.reject.op) || !card.reject.op) out.reject = { label: "Dismiss", op: { op: "dismiss" }, why: "Takes it off this list. Nothing else changes" };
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

/** A command split into its pieces: the program, its flags, strings,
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
  plan_prompt: "plan",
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
  agent_stopped: "halted",
  usage_limit: "route",
  checks_failed: "halted",
  verify: "check",
  ...EXTRA_FAMILY,
};
/** The card's type badge: its family's word, except a run that started by
 * itself, which keeps the failed look under its own name. */
export function typeWords(card: Pick<DecisionCard, "kind"> & { todo?: unknown }, family: DecisionFamily): string {
  if (card.todo) return "Your list";
  if (card.kind === "agent_stopped") return "Agent stopped";
  if (card.kind === "usage_limit") return "Usage limit";
  if (card.kind === "checks_failed") return "Checks failing";
  if (card.kind === "verify") return "Verify";
  if (isExtraKind(card.kind)) return EXTRA_TYPE_WORDS[card.kind];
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
export function stackTally(cards: readonly Pick<DecisionCard, "kind">[]): { needs: number; check: number; trouble: number } {
  let check = 0;
  let trouble = 0;
  for (const c of cards) {
    if (c.kind === "ready_to_check" || c.kind === "ready_for_pr") check++;
    else if (TROUBLE_KINDS.includes(c.kind)) trouble++;
  }
  return { needs: cards.length - check - trouble, check, trouble };
}

/** The three groups of the stack, in its order: what an agent asks, news
 * about a session (it stopped, a limit, failing checks, a Verify), and
 * finished work to look at. */
export type Band = "needs" | "trouble" | "check";
export function bandOf(card: Pick<DecisionCard, "kind">): Band {
  if (card.kind === "ready_to_check" || card.kind === "ready_for_pr") return "check";
  return TROUBLE_KINDS.includes(card.kind) ? "trouble" : "needs";
}
/** A group's heading in the queue. */
export const BAND_WORDS: Readonly<Record<Band, string>> = { needs: "Needs you", trouble: "Stopped or failing", check: "To check" };

/** The name a card goes by where a session's name would stand. */
export function cardName(card: Pick<DecisionCard, "title" | "kind" | "group"> & { todo?: unknown }, windowName: (t: string) => string): string {
  if (card.title) return windowName(card.title);
  if (card.todo) return "Your list";
  if (card.group) return card.group.titles.length + " agents";
  return card.kind === "unattended" ? "Automatic run" : "Team run";
}

/** "5 need you · 6 to check" — each number named for what it counts, a
 * zero left out; "" for an empty stack. */
export function tallyWords(t: { needs: number; check: number; trouble?: number }): string {
  const parts: string[] = [];
  if (t.needs > 0) parts.push(t.needs + (t.needs === 1 ? " needs you" : " need you"));
  if (t.trouble) parts.push(t.trouble + " stopped or failing");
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
  const all = attentionRows({ instances, waiting: src.waiting, flights: src.flights, testPlans: src.testPlans });
  const list = waitingList(all, src.reviews);
  const rows = [...list.needs, ...list.ready];
  const out: DecisionCard[] = [];
  const trouble: DecisionCard[] = [];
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
          push(w.kind === "approve" ? shipCard(w, inst) : w.kind === "unattended" ? unattendedCard(w, inst) : w.kind === "todo" ? todoCard(w) : teamCard(w, inst));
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
        // Merged work is past a PR (lib/pastReview).
        if (inst && !pastReview(inst)) push(readyForPrCard(inst), later);
        break;
      default:
        break;
    }
  }
  // News about a session, after what an agent asks: an agent that stopped
  // (its state, bell or not: one held offline after a crash is out of the
  // bell and still gets its card), failing checks, a Verify (the list's
  // broken / checks / behaviors rows), then a usage limit (a state too). A broken row of another kind
  // (a failed setup, an agent not signed in or not installed) stays on its
  // session's chip.
  for (const r of all) {
    rowKey = r.key;
    if (r.kind === "behaviors" && r.behaviors) {
      push(behaviorsCard(r.behaviors, isFailing(r.behaviors)), trouble);
      continue;
    }
    if (r.kind !== "broken" && r.kind !== "checks") continue;
    const inst = byTitle.get(r.title);
    if (!inst) continue;
    const ss = deriveSessionState(inst);
    if (ss.reason === "checks_failing" || ss.reason === "precommit_failed") push(checksFailedCard(inst, ss.reason === "precommit_failed"), trouble);
    else if (ss.reason === "verify_confirm" || ss.reason === "verify_failed" || ss.reason === "verify_blocked") push(verifyCard(inst), trouble);
  }
  rowKey = "";
  const stopped: DecisionCard[] = [];
  // A session that already has a card waiting on you says it is offline on
  // that card (its presence line), and a note there restarts it: one card.
  const asked = new Set(out.map((c) => c.title));
  for (const inst of instances) {
    if (inst.workspace_missing || inst.status === "paused" || inst.device || isVerifySession(inst) || asked.has(inst.title)) continue;
    const ss = deriveSessionState(inst);
    // Not one that comes back by itself (killed for memory, a start that is
    // being tried again): only one that stays down until a person acts.
    if (ss.state === "offline" && ss.restartable && inst.auto_revive?.state !== "pending") push(agentStoppedCard(inst, ss.hint || "", ss.restartLabel), stopped);
    else if (ss.state === "limit") push(usageLimitCard(inst, ss.resumeAt), trouble);
  }
  // Several at once (a crash): one card for all of them.
  if (stopped.length >= STOPPED_TOGETHER) trouble.unshift(agentsStoppedCard(stopped));
  else trouble.unshift(...stopped);
  // The asks 0.24 put in a strip, an overlay or the map (T-165): a project's
  // setup, a budget, an edit outside its zone wait on you; the branch moved
  // and the PR's checks are news. One card a session: not one that has a
  // card already.
  const taken = new Set([...out.map((c) => c.title), ...troubleTitles(trouble)]);
  for (const inst of instances) {
    if (taken.has(inst.title)) continue;
    const c = extraKindCard(inst, src.dismissed);
    if (c) push(c, TROUBLE_KINDS.includes(c.kind) ? trouble : out);
  }
  // One card a session: lib/waiting's list already left out the check
  // card of a session that waits on you (`waitingList`); one whose agent
  // stopped or whose checks fail says THAT here, and its "finished, does it
  // look right?" card waits until it is settled.
  const down = troubleTitles(trouble);
  for (const c of list.checks) {
    if (c.session && down.has(c.session)) continue;
    // Merged work is past review: no "does it look right?" card for it.
    if (pastReview(byTitle.get(c.session))) continue;
    rowKey = checkKey(c.id);
    const rc = reviewCard(c, byTitle.get(c.session));
    push({ ...rc, where: { repo: "", repoPath: "", branch: c.branch || "", provider: "" } });
  }
  // The order: what an agent asks, then the news, then work to check, then
  // pushed work ready for a PR.
  const firstCheck = out.findIndex((c) => c.kind === "ready_to_check");
  const ordered = firstCheck < 0 ? out.concat(trouble) : [...out.slice(0, firstCheck), ...trouble, ...out.slice(firstCheck)];
  return ordered.concat(later).map((c) => {
    const p = presenceOf(c.title, byTitle.get(c.title), src.closed, src.gone);
    return withPresence(c, p.presence, p.where);
  });
}

/** The sessions a set of "Stopped or failing" cards is about (a card for
 * several stopped agents names each). */
export function troubleTitles(cards: readonly DecisionCard[]): Set<string> {
  const out = new Set<string>();
  for (const c of cards) {
    if (c.title) out.add(c.title);
    for (const t of c.group?.titles || []) out.add(t);
  }
  return out;
}

/** The "Stopped or failing" cards of `src` (the deck's middle band), for a
 * view that lists them: Decisions' List showed Needs you and Ready to check
 * and left these out. */
export function troubleCards(src: DecisionSources): DecisionCard[] {
  return decisionCards(src).filter((c) => bandOf(c) === "trouble");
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

/** The keys off the deck: the cards answered or put off here (`done`), and
 * the server card of every prompt answered anywhere (`answered`: its ids,
 * lib/oneList noteAnswered / session.answered), keyed as the deck draws one
 * (`card:<id>`). Without the second, a card's own copy flew off and the
 * server's card for the same prompt came up behind it for half a second,
 * until the list dropped it. */
export function offDeck(done: ReadonlySet<string>, answered: ReadonlySet<string>): ReadonlySet<string> {
  if (!answered.size) return done;
  return new Set([...done, ...[...answered].map((id) => "card:" + id)]);
}

/** The card a door names — a row or card key (`rowKey`, or the card's own
 * key), else the first card of a session's title, else a team run's
 * ("run:<id>") — or null. A key wins over a title, so a bell row opens on
 * that very row. */
export function cardFor(cards: readonly DecisionCard[], target: string | null | undefined): DecisionCard | null {
  const t = String(target || "");
  if (!t) return null;
  const items = cards.map((c) => ({ key: c.rowKey || c.key, title: c.title, run: c.run?.id }));
  // A card drawn from the server's own (two sessions, one file) is keyed
  // `card:<its id>`; a link carries the bare id.
  const own = cards.findIndex((c) => c.key === t || c.key === "card:" + t);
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
  /** Yes (Y) and No (N): the card's two buttons. `shift`: Shift+Y, the
   * one key a clean outward Yes answers to (lib/outwardKeys). */
  | { cmd: "approve"; shift?: true }
  | { cmd: "reject" }
  /** Open the note form for words to the agent: "Tell it something…" (S,
   * and in ⋯; not a decision — 0.24's Steer key). */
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
      return e.shiftKey ? { cmd: "approve", shift: true } : { cmd: "approve" };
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
    case "s":
    case "S":
      return { cmd: "steer" };
  }
  if (/^[1-9]$/.test(k) && !e.shiftKey) return { cmd: "pick", key: k };
  return null;
}

/** A swipe's meaning from how far the card moved (px) — null: not far
 * enough, it springs back. Only down is a gesture: Not now, which decides
 * nothing. */
export function swipeCommand(dx: number, dy: number, threshold = 90): DeckCommand | null {
  // Only "not now" is a gesture: a sideways swipe decided a card with no
  // word on screen saying it would.
  const ax = Math.abs(dx);
  const ay = Math.abs(dy);
  if (ay < threshold || ax >= ay) return null;
  return dy > 0 ? { cmd: "later" } : null;
}

/** The action a command runs on `card`: its one Yes, its one No, or its
 * words channel. */
export function actionOf(card: DecisionCard, cmd: "approve" | "reject" | "steer"): DecisionAction {
  return cmd === "approve" ? card.approve : cmd === "reject" ? card.reject : card.steer;
}

/** A pick (1–9) on a card that shows its options: the option, else null. */
export function pickOption(card: DecisionCard, key: string): DialogOption | null {
  if (card.kind !== "permission" && card.kind !== "choice" && card.kind !== "plan_prompt") return null;
  return card.prep.options?.find((o) => o.key === key) || null;
}

/** Each kind in a few plain words (the card's Details). */
export const KIND_WORDS: Readonly<Record<DecisionKind, string>> = {
  permission: "A permission prompt",
  plan_prompt: "A plan waiting for your go",
  choice: "A question with choices",
  question: "A question in words",
  ship: "A ship you asked to see first",
  team: "A team run's call",
  route_step: "A route stop that asks you",
  route_paused: "A route paused before a stop",
  halted: "A route stopped on a failure",
  plan: "A plan waiting for Go",
  ready_to_check: "Finished work to check",
  ready_for_pr: "Pushed work, ready for a PR",
  unattended: "A scheduled or automatic run that didn't succeed",
  agent_stopped: "An agent that exited or crashed",
  usage_limit: "A session waiting out its usage limit",
  checks_failed: "Checks or a pre-commit that failed",
  verify: "A Verify that failed, or waits on you",
  ...EXTRA_KIND_WORDS,
};

/** "3 left" — the counter's words. */
export function leftWords(n: number): string {
  return n === 0 ? "Nothing left" : n === 1 ? "1 left" : n + " left";
}
