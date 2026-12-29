/** Needs you — what happens at the click (the pure half; the deck in
 * components/decisions/DecisionsView carries it out).
 *
 * An answer is SENT AT THE CLICK. Nothing is held back for an Undo timer:
 * the agent is blocked until the answer lands, and a held answer is lost
 * when the tab closes. So Undo exists only where the server can really take
 * the decision back, and this file is the one list of those:
 *
 *   Not now                       nothing was decided; the card comes back
 *                                 to the top (this browser only)
 *   Looks good, nothing shipped   POST verdict "reopen": the check card is
 *                                 open again (the server refuses it once
 *                                 Fast-track has started shipping)
 *   Dismiss a check card          POST verdict "reopen"
 *   Leave it, with no words       the card was only taken off this
 *                                 browser's list: it goes back on it
 *
 * Everything else cannot be taken back once it is sent and offers no Undo:
 * a key pressed in a prompt, words typed to an agent, a route stop moved
 * on, a commit, push, pull request or merge, a run started or cancelled, a
 * session restarted. Their toast reports what happened instead. */

import type { Instance } from "../api/types";
import { tellItAction } from "./answerToast";
import type { DecisionCard, DecisionOp } from "./decisions";

/** How long the Undo of a reversible decision stays on its toast: 4 s
 * (SPEC §6.3, "<the Yes words> — csv-export · Undo" for 4 s). */
export const UNDO_MS = 4000;

/** Whether `op` on `card` (with the words `text` that went with it) can be
 * taken back after it is sent:
 *  "server"  the server reopens it (asked for when the reply says nothing
 *            shipped);
 *  "local"   it only left this browser's list: it goes back on it;
 *  "none"    it cannot. */
export function undoKind(card: Pick<DecisionCard, "review">, op: DecisionOp, text = ""): "server" | "local" | "none" {
  if (!card.review) return op.op === "dismiss" && !text.trim() ? "local" : "none";
  if (op.op === "dismiss") return "server";
  if (op.op === "verdict" && op.verdict === "looks_good") return "server";
  return "none";
}

/** The toast options of an answer's toast, from the press on: one that
 * cannot be taken back gets "Tell it something…" as its one action (judge 7
 * newcomer 2b: an Undo there would pretend); one that can gets its Undo
 * once the server has answered, so nothing here. A new session started
 * with the words has no session to tell yet. */
export function tellItOpts(
  card: Pick<DecisionCard, "review" | "title">,
  op: DecisionOp,
  text = ""
): { action?: { label: string; ariaLabel: string; onClick(): void } } {
  if (undoKind(card, op, text) !== "none" || op.op === "fresh" || op.op === "make_pr") return {};
  const action = tellItAction(card.title || "");
  return action ? { action } : {};
}

/** The session an answer's outcome toast is about, as its muted line: in
 * the bell its row is then headed by the session's name, never only
 * "Didn't work" (judge 8, finding 4). Nothing for a card about no session. */
export function named(title: string | null | undefined): { message?: string } {
  return title ? { message: title } : {};
}

/** What Z says when there is nothing it can take back (judge 3, N5), in two
 * short sentences (judge 7 newcomer 2b): an answer an agent already has
 * stays with it, and the way to change it. What Z does take back is in the
 * keys sheet and the page's help. */
export const NOTHING_TO_UNDO = "Nothing to take back. To change an answer, tell the agent something (S).";

/** A decision that came back unsent, as one line for its card. */
export interface Returned {
  key: string;
  title: string;
  why: string;
  at: number;
  /** The prompt changed under the press: the session's card as it is now
   * (a new key) carries the line. Any other refusal stays on its own card. */
  follows?: boolean;
}

/** What a card says when its answer did not go through and nothing said
 * why (a helper that reported its own error). */
export const NOT_SENT = "That did not go through, so nothing changed. The card is back.";

/** How long a returned card keeps its line. */
export const RETURNED_MS = 90_000;

/** The line a card carries because its last answer was refused, or "".
 * Matched by the card's key. Only a refusal because the prompt changed
 * follows the session (`follows`): that prompt is a new card (another key)
 * for the same session, and it is the one that has to say why the answer
 * was not sent. An error never moves onto another card of the session
 * (judge 10 daily 2: a route's "Not sent" sat on its review card). */
export function returnedLine(list: readonly Returned[], card: Pick<DecisionCard, "key" | "title">, now = Date.now()): string {
  for (let i = list.length - 1; i >= 0; i--) {
    const r = list[i];
    if (now - r.at > RETURNED_MS) continue;
    if (r.key === card.key || (!!r.follows && !!r.title && r.title === card.title)) return r.why;
  }
  return "";
}

/** `list` with `r` added (one line per key; a line that follows its
 * session replaces that session's other following line). */
export function withReturned(list: readonly Returned[], r: Returned): Returned[] {
  return [...list.filter((x) => x.key !== r.key && !(r.follows && x.follows && !!r.title && x.title === r.title)), r];
}

/** `list` without the lines `card` carries (it was answered again). */
export function withoutReturned(list: readonly Returned[], card: Pick<DecisionCard, "key" | "title">): Returned[] {
  const next = list.filter((x) => x.key !== card.key && !(x.follows && !!card.title && x.title === card.title));
  return next.length === list.length ? (list as Returned[]) : next;
}

/** "Not sent to api-auth: …" — the toast for a refusal, said where the
 * person is looking now (the card itself may be behind another one). */
export function notSentToast(name: string, why: string): string {
  return "Not sent" + (name ? " to " + name : "") + ": " + why;
}

// --- A session coming back: the line ends -----------------------------------------

/** A session the deck brought back (Restart, Resume, Reopen, Wake, with or
 * without words): the deck's line under the card while it comes back. */
export interface Revival {
  title: string;
  /** restarted · resumed · reopened · woke (the server's `how`). */
  how: string;
  queued: boolean;
  /** When the press went out (ms). */
  at: number;
}

/** How long a revival may say "Restarting…" with no sign either way: then
 * it says it didn't start (judge 3, D6: the pill spun for good). */
export const REVIVAL_WAIT_MS = 30_000;
/** How long "started" stays before the line goes. */
export const REVIVAL_SAID_MS = 6_000;
/** How long "Didn't start" stays: until it is read, at most this. */
export const REVIVAL_FAILED_MS = 120_000;

/** Where a revival is: still coming back, started, or didn't start (with
 * the reason the server gave, else what was seen). `since` is when it
 * ended (ms; for how long its line stays). Pure. */
export type RevivalState = { state: "coming" } | { state: "started"; since: number } | { state: "failed"; why: string; since: number };

type Seen = Pick<Instance, "activity"> & Partial<Pick<Instance, "status" | "held_offline" | "held_since" | "held_reason" | "start_failed" | "agent_start" | "waiting_for_memory">>;

export function revivalState(r: Revival, inst: Seen | null | undefined, now: number): RevivalState {
  const after = (sec: number | null | undefined) => !!sec && sec * 1000 >= r.at - 1000;
  if (!inst) return now - r.at > 5000 ? { state: "failed", why: "it is no longer in the list", since: now } : { state: "coming" };
  if (inst.start_failed && after(inst.start_failed.at)) return { state: "failed", why: inst.start_failed.error || "its agent did not start", since: now };
  if (inst.agent_start?.state === "gave_up") return { state: "failed", why: inst.agent_start.text.replace(/^Couldn't start:\s*/i, "") || "its agent did not start", since: now };
  if (inst.held_offline && after(inst.held_since)) return { state: "failed", why: inst.held_reason || "its agent closed again", since: now };
  // Waiting for memory is a real wait with its own row: not a failure.
  if (inst.waiting_for_memory) return { state: "coming" };
  // Up: anything but offline, a moment after the press (the list read
  // before the press still says offline, or still says idle for a moment).
  if (inst.activity !== "offline" && !inst.held_offline && now - r.at > 1500) return { state: "started", since: now };
  if (now - r.at > REVIVAL_WAIT_MS) return { state: "failed", why: "its agent closed again", since: now };
  return { state: "coming" };
}

/** The words of a revival that ended: "db-migration started" or "Didn't
 * start: <why>" (the deck adds · Open). */
export function revivalWords(name: string, s: RevivalState): string {
  if (s.state === "started") return name + " started";
  if (s.state === "failed") return "Didn't start: " + name + " — " + s.why;
  return "";
}
