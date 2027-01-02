/** ONE session state, read by every channel.
 *
 * The rail dot used to read `inst.status` (green for running), the chip read
 * the live activity and then the git stage, the bell kept its own list and
 * its own words ("needs your answer"), the toasts theirs ("needs your input"),
 * and the tab badge counted only clarify. A crashed agent therefore showed a
 * green dot beside an "offline" chip, and "limit" was painted red although
 * it auto-resumes. `deriveSessionState` is the single reading all of them
 * now share — the dot and the chip on a row are painted from the SAME object,
 * the bell lists exactly the states whose `inBell` is true, and the label
 * here is the word every surface uses.
 *
 *   state      tone       who acts   in bell   label
 *   starting   muted      nobody     no        Starting
 *   working    working    the agent  no        Working
 *   needs_you  attention  you        yes       the reason (words: lib/stateWords):
 *                                              Permission (a tool-approval dialog) ·
 *                                              Question (a reply that asks in
 *                                              plain words) ·
 *                                              Your step: <step> (a flight parked on a
 *                                              *you* step, docs/flights.md) ·
 *                                              Halted (a route halted at a
 *                                              stop until you Retry or Skip;
 *                                              the broken tone — red) ·
 *                                              Pre-commit failed · Checks failing ·
 *                                              Setup failed
 *   idle       neutral    nobody     no        Idle (the ship-stage chip shows
 *                                              beside it)
 *   idle       neutral    nobody     no        Idle, with a quiet note "3 files
 *   (uncommitted)                              uncommitted · idle 25m" — 20 min
 *                                              idle on changes nobody committed
 *                                              (`uncommitted`); a fact with
 *                                              Commit… / Carry on, not a request
 *   idle       writing    you        no        Writing… — text typed into the
 *   (draft)                                    agent's box and not sent, left 5 s
 *                                              (`draft`, backend core/draft.py),
 *                                              and you are in another session
 *   limit      waiting    nobody     no        Waits · account limit[, resumes HH:MM]
 *   offline    broken     you        yes       Offline (the chip's Restart action;
 *                                              in the bell, but NOT counted by
 *                                              "need you": lib/needsYou)
 *   idle       neutral    nobody     no        Stopped by you ■ — you pressed Esc /
 *   (stopped)                                  Ctrl+C while it worked and the turn
 *                                              ended (`stopped_by_you`): neutral,
 *                                              not an error, not "done"
 *   idle       muted      nobody     no        Can't confirm it finished ◌ — idle,
 *   (unconfirmed)                              but not from the agent's own turn-end
 *                                              report (`end_unconfirmed`): never
 *                                              shown as done
 *   offline    broken     you        no        Offline — HELD after a crash
 *   (held)                                     (lib/heldOffline): the chip says
 *                                              "Offline" (Restart is its
 *                                              button); one rail notice
 *                                              instead of the bell
 *   idle       neutral    nobody     no        Ready to check — finished, with
 *   (ready)                                    an open check card
 *                                              (`ready_to_check`)
 *
 * Verify (the row's `verify` — the session's own agent checking its work, in
 * its own terminal; docs/web-ui.md "Verify"):
 *
 *   working    verifying  the agent  no        Verifying ("3 of 5 steps done")
 *   needs_you  attention  you        yes       Confirm verified (its steps done;
 *                                              the hint lists yours)
 *   needs_you  broken     you        yes       Verify failed · Verify blocked
 *   idle       verified   nobody     no        Verified (for ten minutes)
 *
 * Three rows outside the table — a paused session, one whose folder is gone,
 * and one whose agent is asleep — keep their own words ("Paused", "Missing",
 * the table's "Asleep"): none is a state of a running AGENT, and none waits on anyone in
 * the bell. A sleeping agent (backend core/sleep.py) was stopped on purpose,
 * idle, to give its memory back; its activity reads "offline", but it is not
 * broken — it is neither Offline nor counted by "Restart all", and opening it
 * or sending it anything wakes it.
 *
 * The live-activity debounce (`effectiveActivity` and friends) lives here too,
 * because it is the input every state reads; stage.ts re-exports it so the
 * guided ship ladder keeps its import. */

import { lacks } from "./capabilities";
import type { ApprovalKind, Instance, RowApproval, SessionVerify, SetupSummary } from "../api/types";
import { backgroundHint, backgroundJobs } from "./backgroundJobs";
import { agentName } from "./agentNames";
import { haltedWhy, perchedOnYou } from "./flights";
import { heldHint, isHeldOffline } from "./heldOffline";
import { waitChip, waitHint, waitWhyOf } from "./waitWhy";
import { STATE_WORDS, askWordKey } from "./stateWords";
import { pastReview } from "./pastReview";
import { stateWord, waitWord } from "../words";

/** Whether a session's worktree setup holds its queued prompts right now:
 * running or failed, and not the automatic kind (`hold: false` — the
 * dependency / pin-file preparation, which runs beside the agent). A status
 * from an older server has no `hold` and holds, as it always did. */
export function setupHolds(setup: SetupSummary | null | undefined): boolean {
  if (!setup || (setup.state !== "running" && setup.state !== "failed")) return false;
  return setup.hold !== false;
}

// --- Live agent activity, debounced across 2 polls (events push instantly) --

const actShown = new Map<string, string>();
const actPending = new Map<string, { value: string; count: number }>();

export function noteActivity(inst: Instance) {
  const title = inst.title;
  if (inst.sleeping) {
    // Asleep: its "offline" is not a reading to carry into the wake — drop
    // it, so the first row after the wake is shown as-is instead of keeping
    // "Offline" up for two more polls.
    dropActivity(title);
    return;
  }
  const raw = inst.activity || "idle";
  if (!actShown.has(title)) {
    actShown.set(title, raw);
    return;
  }
  if (actShown.get(title) === raw) {
    actPending.delete(title);
    return;
  }
  // Into or out of Offline at once: the server reports "offline" only on
  // proof (an exit marker, a pane left to a shell, a tmux session confirmed
  // gone — backend core/agent_state), and a relaunch is its own news. The
  // 2-poll wait is for working/idle flicker, and it could stall for good:
  // a poll identical to the last one keeps the rows' reference (react-query
  // structural sharing), App's effect never runs again, and a crashed agent
  // kept saying "Idle" until some other row changed (pass-2 judge M1).
  // Out of "starting" at once too: it is a row listed before its agent was
  // ever read (backend server.UNREAD_ACTIVITY), so the first reading is
  // news. Into it keeps the wait: a restarted server lists every session so
  // for a few seconds, which must not flash Starting down the sidebar.
  if (raw === "offline" || actShown.get(title) === "offline" || actShown.get(title) === "starting") {
    actShown.set(title, raw);
    actPending.delete(title);
    return;
  }
  const p = actPending.get(title);
  if (p && p.value === raw) {
    p.count += 1;
    if (p.count >= 2) {
      actShown.set(title, raw);
      actPending.delete(title);
    }
  } else {
    actPending.set(title, { value: raw, count: 1 });
  }
}

/** Authoritative push from the event stream — no debounce. */
export function forceActivity(title: string, value: string) {
  if (!title) return;
  actShown.set(title, value || "idle");
  actPending.delete(title);
}

export function dropActivity(title: string) {
  actShown.delete(title);
  actPending.delete(title);
}

export function effectiveActivity(inst: Partial<Instance>): string {
  return actShown.get(inst.title || "") || inst.activity || "idle";
}

// --- The state ----------------------------------------------------------------

export type SessionStateKey = "starting" | "working" | "needs_you" | "idle" | "limit" | "offline";
export type SessionReason =
  | "question"
  | "flight_you"
  | "flight_paused"
  | "flight_halted"
  | "precommit_failed"
  | "checks_failing"
  | "setup_failed"
  | "verify_confirm"
  | "verify_failed"
  | "verify_blocked"
  | "approval";
export type SessionTone =
  | "muted"
  | "working"
  | "attention"
  | "neutral"
  | "waiting"
  | "broken"
  | "verifying"
  | "verified"
  | "writing";

export interface SessionState {
  state: SessionStateKey;
  reason?: SessionReason;
  /** The one word (or phrase) every surface uses for this state. */
  label: string;
  tone: SessionTone;
  /** Listed under the bell's "Needs attention". */
  inBell: boolean;
  /** Epoch seconds the usage window reopens (limit only, when known). */
  resumeAt?: number;
  /** The chip offers Restart (offline, local, not paused, folder present). */
  restartable: boolean;
  /** What that Restart reads, when not "Restart": "Try again" on an agent
   * that could not start. */
  restartLabel?: string;
  /** Tooltip detail: the hook that failed, how long it has been idle. */
  hint?: string;
  /** Held offline after a crash (lib/heldOffline): its remedy is Start, and
   * nothing else will bring it back. */
  held?: boolean;
  /** A route parked on you at a Wait for me stop: its remedy is Done (any
   * other stop that waits on you is answered instead). */
  perch?: boolean;
  /** Waiting in the launch gate (lib/launchGate): it starts by itself once
   * the gate allows; its remedies are Start anyway and Stop waiting. */
  waiting?: boolean;
  /** An automatic start that waited and then failed (`start_failed`): the
   * row says "Couldn't start" with the error. */
  startFailed?: boolean;
  /** How an idle turn ended, when "finished" would overclaim: "stopped" (a
   * person's Esc / Ctrl+C) or "unconfirmed" (no turn-end evidence). */
  end?: "stopped" | "unconfirmed";
  /** The state's own glyph SHAPE (■ stopped, ◌ unconfirmed): drawn in front
   * of the chip's words, so it reads without colour. */
  glyph?: string;
  /** Finished, with an open check card (`ready_to_check` on the row): the
   * chip says "Review it". */
  readyToCheck?: boolean;
  /** Its agent isn't installed here or isn't signed in (`agentBlocked`):
   * every surface says "Waits for sign-in" (or that it isn't installed) and
   * offers the one action that helps. */
  block?: AgentBlock;
  /** Idle a while on changes nobody committed (`idleUncommittedOf`): a calm
   * fact the row and the Sky say with Commit… and Carry on — never a request,
   * so out of the bell and never the Sky's amber frame. */
  uncommitted?: IdleUncommitted;
}

/** What an idle session left uncommitted, and for how long it has sat. The
 * counts are the row's `diff_stat.uncommitted` (`git diff --shortstat HEAD`,
 * untracked files included). */
export interface IdleUncommitted {
  files: number;
  additions: number;
  deletions: number;
  /** Seconds idle. */
  idleS: number;
}

export interface SessionStateExtras {
  /** Epoch ms "now" (tests); default Date.now(). */
  now?: number;
  /** The session the person is in (tests); default the store's `focused`,
   * as `noteFocusedSession` last heard it. */
  focused?: string | null;
  /** The live activity to read; default `effectiveActivity(inst)`. */
  activity?: string;
}

/** The row's `ready_to_check` (GET /api/instances, backend
 * core/ready_to_check): `{card, since}` when the session has an OPEN check
 * card — the cards To-do's "Ready to check" lists and "N to check" counts —
 * else null. The phone (static/mobile.js) reads the same field. */
export function readyToCheckOf(inst: Partial<Instance>): { card: string; since: number } | null {
  const r = (inst as { ready_to_check?: { card?: unknown; since?: unknown } | null }).ready_to_check;
  if (!r || typeof r !== "object" || !r.card) return null;
  // Merged work is past review: never "Ready to review" over it.
  if (pastReview(inst as Parameters<typeof pastReview>[0])) return null;
  return { card: String(r.card), since: Number(r.since) || 0 };
}

/** A sleeping session's line while it has work to check (judge 9, finding
 * 3): the review first, "asleep" the quieter second word — the row, the
 * pane and the phone (static/mobile.js) say the same. */
export const ASLEEP_REVIEW_LINE = "Ready to review · " + stateWord("asleep").toLowerCase();

/** The tooltip of a Review it chip. */
export const READY_TO_CHECK_HINT = "Finished: its work waits in Needs you › To check";

/** The calm words of an unsent prompt left in the agent's box. */
export const WRITING_LABEL = "Writing…";

// The session the person is in (the store's `focused`; state/store.ts
// setFocused tells it here), so a draft you are looking at stays "Idle".
let focusedTitle: string | null = null;
export function noteFocusedSession(title: string | null) {
  focusedTitle = title;
}

/** Whether the row says "Writing…": the server saw text typed into the
 * agent's input box and not sent, untouched for 5 s (`draft`; the server
 * waits the 5 s, so a row that flips to it re-renders), and the person is in
 * ANOTHER session — the draft in front of you needs no reminder. */
export function showsDraft(inst: Partial<Instance>, focused: string | null): boolean {
  return !!inst.draft && Number(inst.draft.at) > 0 && !!inst.title && inst.title !== focused;
}

/** Idle this long on uncommitted changes and the row says so (calmly). */
export const UNCOMMITTED_IDLE_S = 20 * 60;

/** The label of each state that has only one. */
export const STATE_LABEL: Record<Exclude<SessionStateKey, "needs_you">, string> = {
  starting: "Starting",
  // Literals (tests/unit/test_mobile_parity.py reads them against the
  // phone's table); stateWords.test pins them to lib/stateWords.
  // A literal with a /*w:…*/ mark is a word of words/words.json, written
  // here by scripts/check_words.py --write: change the table, not this line.
  working: "Working" /*w:state.working*/,
  idle: "Idle" /*w:state.idle*/,
  // "Waits · account limit": the table's word, then why (words.json waits).
  limit: "Waits · account limit" /*w:wait.limit*/,
  offline: "Agent closed" /*w:state.offline*/,
};

/** The label of each reason a session can need you. Literals: the phone's
 * mirror table (static/mobile.js REASON_LABEL) is read against them by
 * tests/unit/test_mobile_parity.py. The words a person SEES for the
 * need-you states are lib/stateWords' (stateWords.test pins these to it): a
 * question whose agent shows a tool-approval dialog says Permission
 * (`deriveSessionState`, stateWords `askWordKey`), and a route stop waiting
 * on you says "Your step: <stop>" (flightYouLabel). */
export const REASON_LABEL: Record<SessionReason, string> = {
  question: "Asks you" /*w:state.asks*/,
  // The chip is flightYouLabel's "Your step: <the stop's title>"
  // (lib/stateWords), at a Wait for me stop or any other stop that waits on
  // you; the phone's mirror table says the same. "Needs you" is the count of
  // everything stopped on the person, never one state's chip. "Wait for me"
  // stays the stop kind's name (the shelf, the stop).
  flight_you: "Asks you" /*w:state.asks*/,
  // A route at a halt point a person put on a stop reads Paused before
  // <stop> (haltPointLabel), amber — it waits on you to Carry on, as the bell
  // and the Sky's frame say. A pause a person made stays calm (Paused by you).
  flight_paused: "Paused before its halt point",
  // A route halted at a stop until you Retry or Skip it; the reason (the
  // stop and what failed) is the chip's tooltip, not its words.
  flight_halted: "Failed" /*w:state.failed*/,
  precommit_failed: "Pre-commit failed",
  checks_failing: "Checks failing",
  setup_failed: "Setup failed",
  // The agent did its own verify steps; a person did theirs and says so.
  verify_confirm: "Confirm verified",
  verify_failed: "Verify failed",
  verify_blocked: "Verify blocked",
  // MindFlock held back a command, an install or an agent in a folder whose
  // code may not be yours (backend core/setup_trust): its card is in Needs
  // you. One word on the rail, the tile, the Canvas and the phone.
  approval: "Waits for your approval" /*w:wait.approval*/,
};

/** The calm words of a verify that is under way, and one that passed. */
export const VERIFYING_LABEL = "Verifying";
export const VERIFIED_LABEL = "Verified";

/** The Settings → Notifications switch that gates a state's toast and badge
 * (the bell shows it regardless — the bell is the source of truth). A rule
 * the server does not list counts as on (`ruleOn`), so an id named here for
 * a switch that does not exist yet is harmless. "" = never gated. */
export const NOTIFY_RULE: Record<SessionReason | "offline", string> = {
  question: "needs_input",
  flight_you: "flight_needs_you",
  flight_paused: "flight_needs_you",
  // The server rings a halt as one of a route's finishes (addons/notify.py).
  flight_halted: "flight_finished",
  precommit_failed: "precommit_failed",
  setup_failed: "setup_failed",
  checks_failing: "checks_failing",
  verify_confirm: "verify_needs_you",
  verify_failed: "verify_failed",
  verify_blocked: "verify_failed",
  // No rule announces it; its card is in Needs you whatever the switches say.
  approval: "",
  offline: "session_offline",
};

export function notifyRuleFor(ss: SessionState): string {
  if (ss.state === "offline") return NOTIFY_RULE.offline;
  if (ss.reason) return NOTIFY_RULE[ss.reason];
  return "";
}

/** Bell priority (lower = more urgent): a question first, then broken, then
 * checks. Mirrors the ranks `needsAttention` merges with. */
export function attentionPriority(ss: SessionState): number {
  if (ss.reason === "question") return 0;
  if (ss.reason === "checks_failing") return 2;
  return 1; // pre-commit / setup failed, offline, verify
}

/** "HH:MM" local time for an epoch in seconds. */
export function fmtClock(epochS: number): string {
  const d = new Date(epochS * 1000);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return hh + ":" + mm;
}

/** "25m" / "3h" for a span in seconds, the rail's idle-for word. */
function spanWord(secs: number): string {
  if (secs < 3600) return Math.max(1, Math.round(secs / 60)) + "m";
  if (secs < 86400) return Math.round(secs / 3600) + "h";
  return Math.round(secs / 86400) + "d";
}

/** The idle-on-uncommitted-changes reading, or null where it would say
 * nothing about the session's OWN work:
 *  - an in-place session (`in_place`): its folder is a person's checkout,
 *    whose uncommitted changes are as likely theirs as the agent's;
 *  - a background job that will wake the agent (running / waiting): it is
 *    waiting on its job, not left alone — a stuck job never wakes it, so
 *    that one still counts;
 *  - a route in flight (`flight.state` running): the route owns the next
 *    step, its own Commit stop included.
 * A paused, sleeping, held or moving session never gets here (each has its
 * own row state above), nor a route paused, halted or waiting on you. */
export function idleUncommittedOf(inst: Partial<Instance>, idleS: number): IdleUncommitted | null {
  if (!(idleS > UNCOMMITTED_IDLE_S)) return null;
  const un = (inst.diff_stat as { uncommitted?: { files?: number; additions?: number; deletions?: number } | null } | null | undefined)
    ?.uncommitted;
  const files = Number(un?.files) || 0;
  const additions = Number(un?.additions) || 0;
  const deletions = Number(un?.deletions) || 0;
  if (files + additions + deletions <= 0) return null;
  if (inst.in_place) return null;
  if (backgroundJobs(inst).some((j) => j.state !== "stuck")) return null;
  if (inst.flight?.state === "running") return null;
  return { files, additions, deletions, idleS };
}

/** "3 files uncommitted" — or, from a server that sends no file count,
 * "+120 −4 uncommitted". */
export function uncommittedWhat(u: Pick<IdleUncommitted, "files" | "additions" | "deletions">): string {
  if (u.files > 0) return u.files + (u.files === 1 ? " file" : " files") + " uncommitted";
  return "+" + u.additions + " \u2212" + u.deletions + " uncommitted";
}

/** The marker's words: "3 files uncommitted · idle 25m". */
export function idleUncommittedText(u: IdleUncommitted): string {
  return uncommittedWhat(u) + " · idle " + spanWord(u.idleS);
}

/** Its tooltip: the words, the line counts, and what you can do — said as a
 * fact, not a request. */
export function idleUncommittedHint(u: IdleUncommitted): string {
  return (
    idleUncommittedText(u) +
    (u.files > 0 ? " (+" + u.additions + " \u2212" + u.deletions + ")" : "") +
    "\nThe agent stopped with changes nobody has committed. Nothing is waiting on you — Commit… keeps them, Carry on tells the agent to finish."
  );
}

/** The row says its agent asked a question in plain words (`asking.kind`
 * "question"). Read here rather than through lib/ask (which reads this file). */
function askedInWords(inst: Partial<Instance>): boolean {
  const a = (inst as { asking?: { kind?: unknown } | null }).asking;
  return !!a && typeof a === "object" && a.kind === "question";
}

/** The dialog it asks on is a plan waiting for a go (the server's
 * core/plan_card.py put the plan on the row's `asking.dialog`). */
function planAsked(inst: Partial<Instance>): boolean {
  const d = inst.asking?.dialog;
  return !!d && typeof d === "object" && !!(d as { plan?: unknown }).plan;
}

function needsYou(reason: SessionReason, hint?: string): SessionState {
  return { state: "needs_you", reason, label: REASON_LABEL[reason], tone: "attention", inBell: true, restartable: false, hint };
}

/** "Your step: Approve the merge" — a route parked on you, as the rail chip,
 * the Sky, the bell and the phone say it (round 5: never "Wait for me: …" on
 * a session — that is the stop kind's name). A title that already starts
 * "Wait for me:" (or the old "Perch:" / "You:") is read without it. */
export function flightYouLabel(stepTitle: string | null | undefined): string {
  return perchedOnYou(stepTitle);
}

/** "Paused before Push" — a route stopped at a halt point, as its amber chip
 * says it (the bell's row adds "— Carry on": lib/needsYou `pausedAtLine`). */
export function haltPointLabel(stepTitle: string | null | undefined): string {
  const t = String(stepTitle || "").trim();
  return t ? "Paused before " + t : REASON_LABEL.flight_paused;
}

/** Why a route halted, without the stop's own name in front (lib/flights,
 * where the pane strip's line reads it too). */
export { haltedWhy };

/** The tooltip of a failed route's chip: "Stopped at CI checks — Failed: 2
 * of 14 checks red", then which route waits and where to act. */
export function haltedHint(fl: {
  plan_name?: string;
  reason?: string;
  step?: { title?: string } | null;
  failure?: { text?: string; fix?: string } | null;
}): string {
  const at = String(fl.step?.title || "").trim();
  // A run that started by itself says why in plain words, and the fix
  // (backend core/unattended — lib/unattended failureLine).
  const f = fl.failure;
  const why = f?.text ? f.text + (f.fix ? " — " + f.fix : "") : haltedWhy(at, fl.reason);
  return (
    (at ? "Stopped at " + at : REASON_LABEL.flight_halted) + (why ? " — " + why : "") +
    "\nRoute “" + (fl.plan_name || "") + "” waits for Run it again or Skip on its strip, the Canvas or the bell"
  );
}

function haltedState(fl: NonNullable<Instance["flight"]>): SessionState {
  return { ...needsYou("flight_halted", haltedHint(fl as Parameters<typeof haltedHint>[0])), tone: "broken" };
}

/** The rail chip of a session whose flight is paused by the server (a stop
 * removed while it ran, uncommitted changes to look at): a calm idle state,
 * not a needs-you one. */
export const PAUSED_FLIGHT_LABEL = "Paused route";

/** The rail chip of a session whose route a person paused: calm — whoever
 * paused it carries it on (round 5; docs/vocabulary.md "Paused"). */
export const PAUSED_BY_YOU_LABEL = "Paused by you";

/** Whether a chip is one of the calm paused-route chips ("Paused by you",
 * "Paused route") — never the amber halt-point one. */
export function isPausedRouteChip(ss: { label?: string } | null | undefined): boolean {
  return ss?.label === PAUSED_FLIGHT_LABEL || ss?.label === PAUSED_BY_YOU_LABEL;
}

/** The rail's word for a held worker whose agent starts on its turn. */
export const HELD_WORKER_LABEL = "Waits its turn" /*w:wait.turn*/;

/** The rail's word for a session whose start waits for memory (one of the
 * launch gate's whys — lib/waitWhy has the words for the others). */
export const WAITING_FOR_MEMORY_LABEL = "Waits · memory" /*w:wait.memory*/;

function waitingState(w: NonNullable<Instance["waiting_for_memory"]>, now: number): SessionState {
  const label = waitChip(waitWhyOf(w), Number(w.position) || 1);
  return { state: "starting", label, tone: "muted", inBell: false, restartable: false, waiting: true, hint: waitHint(w, now) };
}

/** The rail's word for an automatic start that waited and then failed. */
export const START_FAILED_LABEL = "Couldn't start";

/** "Couldn't start at 14:02: <error>" and, when the start carried one, the
 * prompt it would have sent. The row's line and the chip's tooltip. */
export function startFailedHint(f: NonNullable<Instance["start_failed"]>): string {
  const err = String(f.error || "").trim() || "it failed to start";
  const at = Number(f.at) || 0;
  let hint = START_FAILED_LABEL + (at > 0 ? " at " + fmtClock(at) : "") + ": " + err;
  const prompt = String(f.prompt_preview || "").trim();
  if (prompt) hint += "\nIts prompt: " + prompt;
  return hint + "\nNothing retries it by itself — its More menu has what you can do.";
}

/** The tooltip of an agent that could not start: what happened, what it
 * means, and what happens next. */
export function agentStartHint(a: NonNullable<Instance["agent_start"]>): string {
  const lines = [String(a.text || "").trim() || "Couldn't start.", String(a.detail || "").trim()];
  if (a.state === "gave_up") lines.push("Try again starts it again. Its task is kept until the agent starts.");
  else lines.push("Its task is kept and goes to the agent once it starts.");
  return lines.filter(Boolean).join("\n");
}

function agentStartState(inst: Pick<Partial<Instance>, "device">, a: NonNullable<Instance["agent_start"]>): SessionState {
  // Out of the bell either way: retrying asks nothing of anyone, and a
  // give-up raised its one needs-you To-do (the bell counts that). Its
  // Restart reads "Try again" and follows the plain offline row's rule.
  if (a.state === "gave_up")
    return { state: "offline", label: STATE_WORDS.couldnt_start.label, tone: "broken", inBell: false, restartable: !inst.device, restartLabel: "Try again", hint: agentStartHint(a) };
  return { state: "starting", label: STATE_WORDS.trying_again.label, tone: "muted", inBell: false, restartable: false, hint: agentStartHint(a) };
}

function startFailedState(f: NonNullable<Instance["start_failed"]>): SessionState {
  // Broken, but out of the bell and out of Restart all (restartable false):
  // the row itself says what failed, and its menu holds the remedies.
  return {
    state: "offline",
    label: START_FAILED_LABEL,
    tone: "broken",
    inBell: false,
    restartable: false,
    startFailed: true,
    hint: startFailedHint(f),
  };
}

/** The two honest end states: a person's stop, and an idle with no turn-end evidence. */
export const STOPPED_BY_YOU_LABEL = "Stopped by you";
export const CANT_CONFIRM_LABEL = "Can't confirm it finished";
/** Their glyph shapes: a stop square, a dotted ring. */
export const STOPPED_GLYPH = "\u25A0";
export const CANT_CONFIRM_GLYPH = "\u25CC";

function stoppedState(at: number): SessionState {
  return {
    state: "idle",
    label: STOPPED_BY_YOU_LABEL,
    tone: "neutral",
    inBell: false,
    restartable: false,
    end: "stopped",
    glyph: STOPPED_GLYPH,
    hint:
      "You stopped it" + (at > 0 ? " at " + fmtClock(at) : "") +
      " (Esc / Ctrl+C) while it was working. Its turn did not finish — nothing went wrong; send it a prompt to carry on.",
  };
}

function cantConfirmState(why: string): SessionState {
  return {
    state: "idle",
    label: CANT_CONFIRM_LABEL,
    tone: "muted",
    inBell: false,
    restartable: false,
    end: "unconfirmed",
    glyph: CANT_CONFIRM_GLYPH,
    hint:
      why === "probe"
        ? "MindFlock couldn't read this session just now, so this is its last known reading — it may still be working. Open it to look."
        : "Its turn ended, but the agent didn't report finishing (its turn-end signal is missing or old) — open it to check before relying on the result.",
  };
}

/** The rail's word for a sleeping session. */
export const SLEEPING_LABEL = "Asleep" /*w:state.asleep*/;
/** A session found down when MindFlock started (reason "shutdown"): it gave
 * no memory back, so it does not say Asleep, which is kept for a session put
 * to sleep for room (leftovers-simple's disk walk, word d). */
export const RESTART_STOPPED_LABEL = "Stopped at restart";
export const RESTART_STOPPED_LINE = "Stopped when MindFlock restarted · wakes on your next message";
/** Either resting label: asleep, or stopped at a restart. */
export function isSleepLabel(label: string): boolean {
  return label === SLEEPING_LABEL || label === RESTART_STOPPED_LABEL;
}

function sleepingState(info: NonNullable<Instance["sleeping"]>, now: number): SessionState {
  const since = Number(info.since) || 0;
  const freed = Number(info.freed_mb) || 0;
  const when = since > 0 ? " " + fmtClock(since) + " (" + spanWord(now / 1000 - since) + ")" : "";
  if (info.reason === "shutdown") {
    // Found down at server start, no crash in sight (backend core/revive
    // hold_on_boot): the computer or MindFlock restarted. It freed nothing,
    // so it is not "Asleep". Only a person wakes it.
    let said = "Stopped when MindFlock restarted" + (when ? " (at" + when + ")" : "");
    if (info.mid_turn) said += ", in the middle of its work; when it wakes it is asked to continue where it left off";
    return { state: "idle", label: RESTART_STOPPED_LABEL, tone: "muted", inBell: false, restartable: false, hint: said + " · wakes on your next message, resuming the conversation." };
  }
  let hint = "Asleep" + (when ? " since" + when : "");
  hint += info.reason === "memory" ? " — memory was low" : info.reason === "manual" ? "" : " — it was idle";
  if (freed > 0) hint += "; freed ~" + (freed >= 1024 ? (freed / 1024).toFixed(1) + " GB" : freed + " MB");
  hint += ". Your next message wakes it, resuming the conversation.";
  return { state: "idle", label: SLEEPING_LABEL, tone: "muted", inBell: false, restartable: false, hint };
}

// --- Verify ------------------------------------------------------------------

/** The row's verify, or null — an older server sends no `verify` at all. */
export function verifyOf(inst: Partial<Instance>): SessionVerify | null {
  const v = (inst as { verify?: SessionVerify | null }).verify;
  return v && typeof v === "object" && typeof v.state === "string" ? v : null;
}

/** "3 of 5 steps done" — the agent's own steps (a person's are not its to do). */
export function verifyProgress(v: Pick<SessionVerify, "steps">): string {
  const total = Number(v.steps?.total) || 0;
  const human = Number(v.steps?.human) || 0;
  const done = Number(v.steps?.agent_done) || 0;
  const mine = Math.max(0, total - human);
  if (!total) return "writing its steps";
  if (!mine) return "every step needs a person";
  return Math.min(done, mine) + " of " + mine + (mine === 1 ? " step" : " steps") + " done";
}

/** One bulleted line per step: "• Open the app — the banner shows". */
export function verifyStepLines(steps: ReadonlyArray<{ text: string; expect?: string; note?: string; paste?: string }>): string {
  return steps
    .map((s) => {
      const tail = String(s.expect || s.note || "").trim();
      const paste = String(s.paste || "").trim();
      return "• " + String(s.text || "").trim() + (tail ? " — " + tail : "") + (paste ? "\n    Paste: " + paste : "");
    })
    .join("\n");
}

/** The one word of each verify state — the row's pill, and the Sky's Verify
 * tile (flights/SkyChain `behaviorsMarkOf`): Verifying, Confirm verified,
 * Verify failed, Verify blocked, Verified; "" for a state it doesn't know. */
export function verifyWord(state: string): string {
  switch (state) {
    case "verifying":
      return VERIFYING_LABEL;
    case "needs_you":
      return REASON_LABEL.verify_confirm;
    case "failed":
      return REASON_LABEL.verify_failed;
    case "blocked":
      return REASON_LABEL.verify_blocked;
    case "passed":
      return VERIFIED_LABEL;
  }
  return "";
}

/** The mark in front of each verify state's line (the pane's verify row): an
 * icon name for passed ("check") and failed ("st-failed"), a character for the
 * rest; `components/Mark` draws either. The check only once it is verified. */
export function verifyGlyph(state: string): string {
  switch (state) {
    case "verifying":
      return "…";
    case "needs_you":
      return "?";
    case "failed":
      return "st-failed";
    case "blocked":
      return "!";
    case "passed":
      return "check";
  }
  return "";
}

/** A sign-off with no step left for a person: the agent did them all and
 * the person only confirms (Who: "Agent, then my sign-off"). */
function signOffOnly(v: Pick<SessionVerify, "steps" | "human_steps">): boolean {
  return !(v.human_steps || []).length && !(Number(v.steps?.human) || 0);
}

/** The tooltip (and the bell's line) of each verify state. */
export function verifyHint(v: SessionVerify): string {
  const human = Number(v.steps?.human) || 0;
  switch (v.state) {
    case "verifying":
      return (
        "Checking its work: " + verifyProgress(v) +
        (human ? " · " + human + (human === 1 ? " step needs" : " steps need") + " a person after" : "")
      );
    case "needs_you": {
      if (signOffOnly(v)) {
        const said = String(v.detail || "").trim();
        return "The agent did its steps" + (said ? " — " + said : "") + ". Press Confirm verified once you're sure it works (or Not verified…)";
      }
      const list = verifyStepLines(v.human_steps || []);
      const n = (v.human_steps || []).length || human;
      return (
        "The agent checked what it can. Do " + (n === 1 ? "this step" : "these steps") +
        ", then press Confirm verified (or Not verified…):" + (list ? "\n" + list : "")
      );
    }
    case "failed": {
      const list = verifyStepLines(v.failed_steps || []);
      return "Verify failed" + (list ? ":\n" + list : v.detail ? " — " + v.detail : "");
    }
    case "blocked":
      return "Verify couldn't go on" + (v.detail ? " — " + v.detail : "") + ". Open the session to see why";
    case "passed":
      return "Verified" + (v.detail ? " — " + v.detail : "");
  }
  return "";
}

/** The pane's verify row in one line: "Verifying — 3 of 5 steps done",
 * "Confirm verified — the agent did its steps; do yours, then confirm",
 * "Verify failed — 2 steps", "Verify blocked — <why>", "Verified". */
export function verifyLine(v: SessionVerify): string {
  const detail = String(v.detail || "").trim();
  switch (v.state) {
    case "verifying":
      return VERIFYING_LABEL + " — " + verifyProgress(v);
    case "needs_you":
      if (signOffOnly(v)) return REASON_LABEL.verify_confirm + " — " + (detail || "the agent did its steps; confirm it works");
      return REASON_LABEL.verify_confirm + " — the agent did its steps; do yours, then confirm";
    case "failed": {
      const n = (v.failed_steps || []).length;
      return REASON_LABEL.verify_failed + (n ? " — " + n + (n === 1 ? " step" : " steps") : detail ? " — " + detail : "");
    }
    case "blocked":
      return REASON_LABEL.verify_blocked + (detail ? " — " + detail : "");
    case "passed":
      return VERIFIED_LABEL + (detail ? " — " + detail : "");
  }
  return "";
}

function verifyNeedsYou(v: SessionVerify): SessionState | null {
  // Open work's live check: the row's work speaks (backend words.py the same).
  if (v.live) return null;
  if (v.state === "needs_you") return needsYou("verify_confirm", verifyHint(v));
  if (v.state === "failed") return { ...needsYou("verify_failed", verifyHint(v)), tone: "broken" };
  if (v.state === "blocked") return { ...needsYou("verify_blocked", verifyHint(v)), tone: "broken" };
  return null;
}

/** The row's `turn_failure` (backend core/agent_state.turn_failure_row): how
 * the session's last turn ended on an error the CLI reported itself, while
 * that is still the newest thing it did. `kind` "auth" reads as the signed-out
 * block (`agentBlocked`); "limit" is the limit state (the activity says it);
 * "billing" and "error" change no state. */
export interface TurnFailure {
  kind: "limit" | "auth" | "billing" | "error" | string;
  error: string;
  ts?: number;
  message?: string;
}

/** The row's turn failure, or null. */
export function turnFailureOf(inst: Partial<Instance>): TurnFailure | null {
  const v = (inst as Partial<Instance> & { turn_failure?: unknown }).turn_failure as TurnFailure | null | undefined;
  return v && typeof v === "object" && typeof v.kind === "string" ? v : null;
}

/** The one session state. Pure: reads the row and the debounced activity. */
export function deriveSessionState(inst: Partial<Instance>, extras?: SessionStateExtras): SessionState {
  const now = extras?.now ?? Date.now();
  if (inst.workspace_missing)
    return {
      state: "offline",
      label: "Missing",
      tone: "broken",
      inBell: false,
      restartable: false,
      hint: "Workspace directory no longer exists — delete this session",
    };
  if (inst.status === "paused")
    return { state: "idle", label: "Paused", tone: "muted", inBell: false, restartable: false, hint: "Session paused" };
  // Mid-move (lib/sessionActions moveSession → state/queries markMoving): the
  // agent is paused while its folder travels; it resumes there by itself.
  if ((inst as Instance & { moving?: boolean }).moving)
    return { state: "starting", label: "Moving…", tone: "muted", inBell: false, restartable: false, hint: "Moving the session's folder — it resumes there when the move is done" };
  if (inst.waiting_for_memory) return waitingState(inst.waiting_for_memory, now);
  // An automatic start that waited and then failed: never a healthy
  // "Starting" or a plain "Offline" — it says what failed.
  if (inst.start_failed) return startFailedState(inst.start_failed);
  // Its agent could not START (backend core/start_guard): never "Agent
  // closed" or "Awaiting task" as if nothing was wrong, and never a Question
  // over the error dialog it stays up on.
  if (inst.agent_start) return agentStartState(inst, inst.agent_start);
  if (inst.pending || inst.status === "loading")
    return { state: "starting", label: STATE_LABEL.starting, tone: "muted", inBell: false, restartable: false, hint: inst.waking ? lacks(inst.provider, "resume") || "Waking its agent; it carries on with the same conversation" : "Provisioning workspace" };
  // Its agent isn't installed here or isn't signed in (the row's
  // `agent_block`, backend core/agent_block): never Idle, a Question over its
  // sign-in screen or "Agent closed". The server's one reading, so the rail,
  // the pane, the Canvas and the phone all say the same.
  const blocked = rowBlock(inst);
  if (blocked) return agentBlockedState(blocked);
  // Held offline after a crash (backend core/held.py): no agent, no memory,
  // and nothing starts it but a person's Start. Out of the bell — after a
  // crash that would be every session at once; the rail's one notice says it.
  // Ahead of Sleeping: a held session refuses the wake, so "opening it wakes
  // it" would be wrong — it reads "Offline" (Restart is its button), with
  // its reason in the tooltip.
  if (isHeldOffline(inst))
    return { state: "offline", label: STATE_LABEL.offline, tone: "broken", inBell: false, restartable: true, held: true, hint: heldHint(inst.held_reason) };
  if (inst.sleeping) return sleepingState(inst.sleeping, now);
  // MindFlock held something back here and asks (backend core/setup_trust):
  // it goes on only once you answer its card in Needs you.
  const asked = approvalOf(inst);
  if (asked) return needsYou("approval", APPROVAL_HINT[asked.kind] || APPROVAL_HINT.setup);
  if (inst.setup && inst.setup.state === "running" && setupHolds(inst.setup))
    return {
      state: "starting",
      label: STATE_LABEL.starting,
      tone: "muted",
      inBell: false,
      restartable: false,
      hint: "Worktree setup running (deps / env files) — queued prompts are held until it finishes",
    };
  if (inst.setup && inst.setup.state === "failed" && setupHolds(inst.setup))
    return needsYou(
      "setup_failed",
      "Worktree setup failed — prompts are held; re-run it from the actions menu (log: .mindflock_setup.log)"
    );
  const act = extras?.activity ?? effectiveActivity(inst);
  // Listed before its agent was ever read (backend server.UNREAD_ACTIVITY):
  // never Idle — every reader takes that as free for work.
  if (act === "starting")
    return { state: "starting", label: STATE_LABEL.starting, tone: "muted", inBell: false, restartable: false, hint: "Starting its agent" };
  if (act === "clarify") {
    // Permission (a tool-approval dialog) or Question (asked in words):
    // lib/stateWords, the phone's word too.
    const word = askWordKey(inst as { asking?: { kind?: unknown; select?: unknown } | null });
    return {
      ...needsYou(
        "question",
        word === "permission" && planAsked(inst)
          ? "The agent wants to start on its plan — answer it in its pane or from To-do"
          : word === "permission"
          ? "The agent asks permission — answer it in its pane or from To-do"
          : "The agent asked you a question — answer it in its pane or from To-do"
      ),
      label: STATE_WORDS[word].label,
    };
  }
  // A flight parked on you: it waits for you, whatever the agent is doing —
  // so ahead of Working. "Your step: <stop>" either way: a Wait for me stop
  // (Done), or any other stop waiting on the person — a Review out of fix
  // rounds, a failure handed to you (answered on the stop). A Verify stop whose verify
  // already says it (Confirm verified, failed, blocked) keeps that chip.
  const fl = inst.flight;
  const verifyEarly = verifyOf(inst);
  const verifySpeaks = fl?.step?.kind === "verify" && !!verifyEarly && !!verifyNeedsYou(verifyEarly);
  if (fl && fl.state === "waiting_you" && fl.step && (fl.step.actor === "you" || !verifySpeaks)) {
    const perch = fl.step.actor === "you";
    const label = flightYouLabel(fl.step.title);
    const why = String((fl.step as { note?: unknown }).note ?? "").trim();
    return {
      perch,
      ...needsYou(
        "flight_you",
        label +
          " — route “" + fl.plan_name + "” needs you" +
          (!perch && why ? ": " + why : "") +
          (perch ? "; press Done on its strip, the Canvas or the bell" : "; answer it on its strip, the Canvas or the bell")
      ),
      label,
    };
  }
  // A route halted at a stop until you Retry or Skip it: the rank of a Wait
  // for me stop (it waits on you whatever the agent does), in red — behind a
  // question in plain words too, so the session keeps its answer row.
  if (fl && fl.id && fl.state === "halted" && !askedInWords(inst)) return haltedState(fl);
  // A route at a halt point a person set: it waits on you to Carry on, so it
  // needs you (amber), as the bell and the Sky's frame say — whatever the
  // agent is doing. Behind a question in plain words, like a halt.
  if (fl && fl.id && fl.state === "paused" && (fl as { reason?: string }).reason === "halt point" && !askedInWords(inst))
    return {
      ...needsYou(
        "flight_paused",
        "Route “" + fl.plan_name + "” reached its halt point before " + (fl.step?.title || "its next stop") +
          " — Carry on from its strip, its stop on the Canvas or the bell"
      ),
      label: haltPointLabel(fl.step?.title),
    };
  const bgHint = backgroundHint(inst);
  const verify = verifyOf(inst);
  // The agent checking its own work: its own pill, whether it is mid-turn or
  // between steps — a usage limit and a dead terminal still say so below.
  if (verify?.state === "verifying" && act !== "limit" && act !== "offline")
    return { state: "working", label: VERIFYING_LABEL, tone: "verifying", inBell: false, restartable: false, hint: verifyHint(verify) };
  if (act === "working")
    return { state: "working", label: STATE_LABEL.working, tone: "working", inBell: false, restartable: false, hint: bgHint || "Agent is working" };
  if (act === "limit") {
    const until = Number(inst.queue?.limited_until) || 0;
    const resumeAt = until > now / 1000 ? until : undefined;
    return {
      state: "limit",
      label: STATE_LABEL.limit + (resumeAt ? ", resumes " + fmtClock(resumeAt) : ""),
      tone: "waiting",
      inBell: false,
      resumeAt,
      restartable: false,
      hint: "Usage limit reached — the queue waits out the window and auto-resumes when it resets",
    };
  }
  // A held worker (core.worker_order): created, its agent not started until
  // the workers before it finish — waiting, not down. Not restartable, so
  // "Start all" leaves it alone (its own Start still boots it early).
  if (act === "offline" && inst.order?.state === "held")
    return {
      state: "starting",
      label: HELD_WORKER_LABEL,
      tone: "muted",
      inBell: false,
      restartable: false,
      hint:
        "Waits for its turn" +
        (inst.order.detail ? " — " + inst.order.detail : "") +
        ". Its agent starts when the workers before it finish; Start starts it early.",
    };
  if (act === "offline") {
    // Killed for memory and coming back by itself: nothing to wait on you for
    // (out of the bell), and the hint says why it is down.
    const revive = inst.auto_revive;
    return {
      state: "offline",
      label: STATE_LABEL.offline,
      tone: "broken",
      inBell: revive?.state !== "pending",
      restartable: !inst.device,
      hint: revive?.reason || "The agent's terminal is gone — Restart relaunches it (resuming the conversation)",
    };
  }
  // Verify waits on a person (Confirm verified), or failed: once the agent's
  // turn is over — ahead of the Question its reply may end with, since the
  // reply IS the human steps and the confirm is what answers it.
  const verifyYou = verify && verifyNeedsYou(verify);
  if (verifyYou) return verifyYou;
  // The agent's reply ended with a question in plain words and nobody has
  // typed to it since (the row's `asking`, lib/ask.ts): the same Question as
  // a dialog — the chip, the toast and the bell all read this one state.
  if (askedInWords(inst))
    return needsYou("question", "The agent asked you a question in its reply — answer it from the pop-up, the bell or its pane");
  if (inst.stage === "interrupt") {
    const step = (inst.failed_step || "").trim();
    return needsYou("precommit_failed", step ? "Pre-commit failed at: " + step : "Pre-commit failed");
  }
  if (inst.check && inst.check.state === "failed" && !(inst.check as { stale?: boolean }).stale)
    return needsYou("checks_failing", "Checks failed — push is gated until they pass (or push anyway)");
  // How the turn ended, when "Idle" would read as done: a person's stop (not
  // an error), or no turn-end evidence (never shown as finished). Ahead of
  // Writing…: Claude puts a stopped prompt back in its box, and "Stopped by
  // you" is what happened.
  if (act === "idle" && Number(inst.stopped_by_you) > 0) return stoppedState(Number(inst.stopped_by_you));
  if (act === "idle" && inst.end_unconfirmed) return cantConfirmState(String(inst.end_unconfirmed));
  // A prompt you started typing and left unsent: ahead of every calm idle
  // reading, behind everything that works or waits on you. Only while idle —
  // the activity above already returned for working, limit and offline.
  if (act === "idle" && showsDraft(inst, extras?.focused !== undefined ? extras.focused : focusedTitle))
    return { state: "idle", label: WRITING_LABEL, tone: "writing", inBell: false, restartable: false, hint: "Unsent text in the prompt box" };
  // A paused flight: calm, out of the bell, and said as what it is — "Paused
  // by you" when a person paused it (no reason), "Paused route" when the
  // server did (its reason is the hint). A halt point is above (amber).
  if (inst.flight?.state === "paused") {
    const why = String((inst.flight as { reason?: string }).reason || "").trim();
    return {
      state: "idle",
      label: why ? PAUSED_FLIGHT_LABEL : PAUSED_BY_YOU_LABEL,
      tone: "neutral",
      inBell: false,
      restartable: false,
      hint:
        "Route “" + inst.flight.plan_name + "” " + (why ? "is paused at " : "was paused by you at ") +
        (inst.flight.step?.title || "its current stop") +
        (why ? " (" + why + ")" : "") +
        " — Carry on from its strip or its stop on the Canvas",
    };
  }
  // Verified, calm, for the ten minutes the server keeps saying so.
  if (verify?.state === "passed")
    return { state: "idle", label: VERIFIED_LABEL, tone: "verified", inBell: false, restartable: false, hint: verifyHint(verify) };
  // Finished and not yet looked at: the server lists an open check card for
  // it (`ready_to_check`, backend core/ready_to_check — the same cards the
  // "N to check" count counts). Calm and out of the bell: it asks nothing
  // until you choose to look.
  if (readyToCheckOf(inst))
    return {
      state: "idle",
      label: STATE_WORDS.ready_to_check.label,
      tone: "neutral",
      inBell: false,
      restartable: false,
      readyToCheck: true,
      hint: READY_TO_CHECK_HINT,
    };
  // Idle a while on changes nobody committed: said as what it is ("3 files
  // uncommitted · idle 25m", `uncommitted`), calm and out of the bell — an
  // agent that finished its turn and a person who walked away look the same
  // from here, and neither is a request. The row and the Sky offer Commit…
  // and Carry on beside it. A committed branch has nothing to say here.
  const since = Number(inst.activity_since) || 0;
  const idleFor = since > 0 ? now / 1000 - since : 0;
  const left = idleUncommittedOf(inst, idleFor);
  if (left)
    return { state: "idle", label: STATE_LABEL.idle, tone: "neutral", inBell: false, restartable: false, uncommitted: left, hint: idleUncommittedHint(left) };
  return { state: "idle", label: STATE_LABEL.idle, tone: "neutral", inBell: false, restartable: false, hint: bgHint || "Agent is idle — waiting for input" };
}

/** What a "needs you" chip does when clicked — it is a door to where you act,
 * never a label: a Question opens the bell at its row (the answer strip is
 * there), a failed pre-commit hook the session's Terminal, a failed setup
 * re-runs it, failing checks open the PR (its checks) or, with no PR yet, the
 * Terminal. Null for every other state. `aria` says it for a screen reader. */
export type NeedsYouAct = "bell" | "terminal" | "setup" | "pr" | "verify";
export function needsYouAction(
  ss: SessionState,
  prUrl?: string | null
): { act: NeedsYouAct; aria: string } | null {
  if (ss.state !== "needs_you") return null;
  switch (ss.reason) {
    case "question":
      return { act: "bell", aria: ss.label + " — answer it in the bell" };
    case "flight_you":
      return { act: "bell", aria: ss.label + (ss.perch ? " — press Done in the bell" : " — answer it in the bell") };
    case "flight_paused":
      return { act: "bell", aria: ss.label + " — your halt point: Carry on in the bell" };
    case "flight_halted":
      return { act: "bell", aria: "Failed: Run it again or Skip in the bell" };
    case "precommit_failed":
      return { act: "terminal", aria: "Pre-commit failed — open its Terminal" };
    case "setup_failed":
      return { act: "setup", aria: "Setup failed — re-run worktree setup" };
    case "verify_confirm":
      return { act: "verify", aria: "Confirm verified — open the session to confirm" };
    case "verify_failed":
      return { act: "verify", aria: "Verify failed — open the session to see what failed" };
    case "verify_blocked":
      return { act: "verify", aria: "Verify blocked — open the session to see why" };
    case "approval":
      return { act: "bell", aria: ss.label + " — read what would run and answer it in Needs you" };
    case "checks_failing":
      return prUrl
        ? { act: "pr", aria: "Checks failing — open the PR" }
        : { act: "terminal", aria: "Checks failing — open its Terminal (output in .mindflock_check.log)" };
    default:
      return null;
  }
}

/** The bell row's words for a state that is in the bell: its label. */
export function attentionReason(ss: SessionState): string {
  return ss.label;
}

// --- An agent that can't launch -------------------------------------------

/** What GET /api/setup says about each agent CLI (`logins`): enough to tell
 * a session whose agent isn't on this machine, or isn't signed in. */
export interface AgentInstallRow {
  name: string;
  installed: boolean;
  /** true = a login was found, false = none where the CLI keeps it, null =
   * can't tell (never read as signed out). */
  logged_in?: boolean | null;
}

/** The session's agent is not installed here: the CLI the session runs is
 * one the server knows and reports missing, and nothing says the agent is
 * running anyway. Its terminal printed `claude: not found` and exited — Idle
 * then Offline/Restart was a lie about a session that can never start; this
 * says so, and the row offers Install. Remote rows (another device's
 * install) and custom providers the server doesn't list never match. `null`
 * when the agent is there (or can't be told). */
export function agentMissing(
  inst: Partial<Instance>,
  logins: AgentInstallRow[] | null | undefined,
  activity: string = effectiveActivity(inst)
): string | null {
  if (!logins || !logins.length || inst.device || inst.pending) return null;
  if (activity === "working" || activity === "clarify" || activity === "limit") return null;
  const name = String(inst.provider || inst.program || "").trim();
  if (!name) return null;
  const row = logins.find((l) => l.name === name);
  return row && row.installed === false ? name : null;
}

/** The state a session with a missing agent shows instead of Idle/Offline:
 * "Failed: claude isn't installed", in the bell's broken tone. */
export function agentMissingState(name: string): SessionState {
  return {
    state: "offline",
    label: "Failed: " + name + " isn't installed",
    tone: "broken",
    inBell: true,
    restartable: false,
    hint: name + " isn't installed on this computer, so this session's agent couldn't start — install it, then Restart",
  };
}

/** Why a session's agent can't do its task: not installed here, or installed
 * but not signed in. `exited` = its terminal is gone (the agent quit at
 * launch), so the fix is sign in, then Restart. */
export interface AgentBlock {
  name: string;
  why: "missing" | "signed_out";
  exited: boolean;
  /** Signed out because the CLI itself said its login failed mid-session
   * (the row's `turn_failure`, kind "auth"): the error it reported, e.g.
   * "authentication_failed". Absent for the Setup login probe's reading. */
  reported?: string;
}

/** `agentMissing`, plus the signed-out case: the CLI is installed, its login
 * probe found nothing (`logged_in === false` — "can't tell" never counts), the
 * session runs the ambient login (no account profile of its own), and the
 * agent is not working. A first-run Claude Code then sits at its theme
 * picker or login questions, which read as Idle or a Question — neither is
 * true, and the session can never start on its task until it is signed in. */
/** Has the session's agent completed a turn (its latest turn's words, a
 * report, or tokens spent)? A session at its login screen has none. The
 * backend's core/agent_block has_done_a_turn, the same rule. */
export function hasDoneATurn(inst: Partial<Instance>): boolean {
  return !!String(inst.last_turn || "").trim() || !!inst.last_report || Number(inst.tokens || 0) > 0;
}

/** Is the person trying to go on with the session: a prompt waits in its
 * queue, or a start of its agent was tried? (backend agent_block goes_on) */
export function goesOn(inst: Partial<Instance>): boolean {
  return Number(inst.queue?.pending || 0) > 0 || !!inst.agent_start;
}

/** Why the session waits for its agent, or null. A session that has done a
 * turn is never blocked by the Setup probe alone (judge 8 review): only by
 * the CLI's own auth failure, its sign-in screen up now (`atSignIn`: the
 * server reads it with the provider's own patterns; a browser can't), or
 * its agent gone while the person tries to go on. The shared cases:
 * __tests__/fixtures/agentBlock.json. */
export function agentBlocked(
  inst: Partial<Instance>,
  logins: AgentInstallRow[] | null | undefined,
  activity: string = effectiveActivity(inst),
  atSignIn = false
): AgentBlock | null {
  // The server read it (backend core/agent_block, from the same Setup
  // probe): its reading is the one, so every view says the same. Only a row
  // from an older server, without the field, is read here.
  if (inst.agent_block !== undefined) return rowBlock(inst);
  const done = hasDoneATurn(inst);
  const missing = agentMissing(inst, logins, activity);
  if (missing && (!done || goesOn(inst))) return { name: missing, why: "missing", exited: activity === "offline" };
  // The CLI's own word: its last turn failed on its login (Claude's
  // StopFailure `authentication_failed` …). It needs no Setup probe and holds
  // for a session on an account profile too — the session's own login failed.
  const failed = turnFailureOf(inst);
  if (failed && failed.kind === "auth" && activity === "idle" && !inst.device && !inst.pending) {
    const who = String(inst.provider || inst.program || "").trim();
    if (who) return { name: who, why: "signed_out", exited: false, reported: failed.error || "auth" };
  }
  if (inst.device || inst.pending) return null;
  if (activity === "working" || activity === "limit") return null;
  const name = String(inst.provider || inst.program || "").trim();
  if (!name) return null;
  // What can really be seen: its sign-in screen is up now.
  if (atSignIn) return { name, why: "signed_out", exited: false };
  if (!logins || !logins.length || inst.profile_effective) return null;
  // The Setup probe alone: only a session that has not completed a turn.
  if (done) return null;
  const row = logins.find((l) => l.name === name);
  if (!row || !row.installed || row.logged_in !== false) return null;
  return { name, why: "signed_out", exited: activity === "offline" };
}

/** The row's own `agent_block` (the server's reading), or null. */
export function rowBlock(inst: Partial<Instance>): AgentBlock | null {
  const b = inst.agent_block;
  if (!b || typeof b !== "object" || !b.name || (b.why !== "missing" && b.why !== "signed_out")) return null;
  if (inst.device) return null;
  const out: AgentBlock = { name: String(b.name), why: b.why, exited: !!b.exited };
  if (b.reported) out.reported = String(b.reported);
  return out;
}

/** The one word of a session that waits on a request MindFlock holds back
 * (words.json waits.approval; backend/words.py and the phone the same). */
export const APPROVAL_LABEL = waitWord("approval");

/** What it waits to do, by the request's kind: the tooltip of the word and
 * the tile's sentence. */
export const APPROVAL_HINT: Record<ApprovalKind, string> = {
  setup: "Waits for your approval to run its project's setup commands — answer it in Needs you",
  check: "Waits for your approval to run its project's check — answer it in Needs you",
  script: "Waits for your approval to run its project's script — answer it in Needs you",
  install: "Waits for your approval to install its dependencies — answer it in Needs you",
  agent: "Waits for your approval to start its agent — answer it in Needs you",
  folder: "Waits for you to say whether the code in its folder is yours — answer it in Needs you",
  command: "Waits for your approval to run a command — answer it in Needs you",
};

/** The open request a session waits on: its row's `approval`, else a setup
 * or check status that reads "approval" (an older server, or the first sight
 * before the row catches up). */
export function approvalOf(inst: Partial<Instance>): RowApproval | null {
  const a = inst.approval;
  if (a && a.id) return a;
  for (const st of [inst.setup, inst.check] as Array<{ state?: string; approval?: { id?: string; kind?: string } } | null | undefined>) {
    if (st && st.state === "approval") return { id: String(st.approval?.id || ""), kind: (st.approval?.kind as ApprovalKind) || "setup" };
  }
  return null;
}

/** The one word of a session that waits for its agent's sign-in. */
export const SIGN_IN_LABEL = waitWord("signin");

/** The state a blocked session shows instead of Idle / Question / Offline. */
export function agentBlockedState(b: AgentBlock): SessionState {
  if (b.why === "missing") return { ...agentMissingState(b.name), block: b };
  const who = agentName(b.name);
  return {
    state: "needs_you",
    label: SIGN_IN_LABEL,
    tone: "attention",
    inBell: true,
    restartable: false,
    block: b,
    hint: b.exited
      ? who + " isn't signed in, so its agent stopped — sign in, then it restarts"
      : b.reported
        ? who + " says its login failed (" + b.reported + ") — sign in again in its terminal (/login), or switch the session's account"
        : who + " isn't signed in, so this session can't start on its task — finish signing in in its terminal",
  };
}

/** The row's sub-line for a blocked session. */
export function agentBlockedLine(b: AgentBlock): string {
  return b.why === "missing" ? "Failed: " + b.name + " isn't installed" : SIGN_IN_LABEL;
}
