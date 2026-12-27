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

/** What Z says when there is nothing it can take back (judge 3, N5): what
 * it does take back, and the way to take back an answer an agent already
 * has. */
export const NOTHING_TO_UNDO =
  "Nothing to take back. Z takes back Not now, Leave it, or a Looks good that shipped nothing. An answer an agent already has can't be taken back: tell it something (S).";

/** A decision that came back unsent, as one line for its card. */
export interface Returned {
  key: string;
  title: string;
  why: string;
  at: number;
}

/** What a card says when its answer did not go through and nothing said
 * why (a helper that reported its own error). */
export const NOT_SENT = "That did not go through, so nothing changed. The card is back.";

/** How long a returned card keeps its line. */
export const RETURNED_MS = 90_000;

/** The line a card carries because its last answer was refused, or "".
 * Matched by the card's key, or by its session: a prompt that changed is a
 * new card (another key) for the same session, and it is the one that has
 * to say why the answer was not sent. */
export function returnedLine(list: readonly Returned[], card: Pick<DecisionCard, "key" | "title">, now = Date.now()): string {
  for (let i = list.length - 1; i >= 0; i--) {
    const r = list[i];
    if (now - r.at > RETURNED_MS) continue;
    if (r.key === card.key || (!!r.title && r.title === card.title)) return r.why;
  }
  return "";
}

/** `list` with `r` added (one line per session or key, the newest). */
export function withReturned(list: readonly Returned[], r: Returned): Returned[] {
  return [...list.filter((x) => x.key !== r.key && (!r.title || x.title !== r.title)), r];
}

/** `list` without the lines of `card` (it was answered again). */
export function withoutReturned(list: readonly Returned[], card: Pick<DecisionCard, "key" | "title">): Returned[] {
  const next = list.filter((x) => x.key !== card.key && (!card.title || x.title !== card.title));
  return next.length === list.length ? (list as Returned[]) : next;
}

/** "Not sent to api-auth: …" — the toast for a refusal, said where the
 * person is looking now (the card itself may be behind another one). */
export function notSentToast(name: string, why: string): string {
  return "Not sent" + (name ? " to " + name : "") + ": " + why;
}
