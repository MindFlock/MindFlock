/** Check cards, the pure half: which cards the list shows, the row's status
 * chip, the proof counts, and the words the verdict bar and its toast say.
 * No React and no fetches, so the tests can pin every rule. */

import { normalizeLane, type Lane } from "../../../lib/autopilot";
import type { ReviewCard, ReviewClaim, ReviewEvidence, ReviewStep, ReviewVerdict } from "./types";

/** `check.state` values that mean an independent agent is still at it. */
const CHECK_LIVE = new Set(["working", "checking", "running", "starting", "queued", "pending"]);

/** Whether the card's independent check is still in flight. */
export function checkInFlight(card: Pick<ReviewCard, "check">): boolean {
  return !!card.check && CHECK_LIVE.has(String(card.check.state || "").toLowerCase());
}

/** Whether a card belongs in "Ready to check": still open, or sent back and
 * since finished again (its agent's next turn made it ready once more). A
 * verdict of looks_good or dismissed takes it out for good. */
export function isListed(card: ReviewCard): boolean {
  const v = card.verdict?.state || "open";
  if (v === "open") return true;
  if (v === "sent_back") return (card.finished_at || 0) > (card.verdict.at || 0);
  return false;
}

/** The cards the list shows, newest finish first. */
export function listedCards(cards: readonly ReviewCard[] | null | undefined): ReviewCard[] {
  return (cards || []).filter(isListed).sort((a, b) => (b.finished_at || 0) - (a.finished_at || 0));
}

export const hasProof = (e: ReviewEvidence | undefined) => !!e && (e.result === "pass" || e.result === "fail");

/** "N of M claims have proof": how many claims carry evidence either way. */
export function proofCount(claims: readonly ReviewClaim[]): { proved: number; total: number } {
  return { proved: claims.filter((c) => hasProof(c.evidence)).length, total: claims.length };
}

/** How many things say it is broken: failed claims plus steps marked Doesn't. */
export function failCount(card: Pick<ReviewCard, "claims" | "steps">): number {
  return (
    card.claims.filter((c) => c.evidence?.result === "fail").length +
    card.steps.filter((s) => s.result === "doesnt").length
  );
}

export type StatusKind = "checking" | "sent_back" | "failed" | "no_proof" | "all_checked" | "unchecked";

export interface CardStatus {
  kind: StatusKind;
  label: string;
}

/** The row's status chip, first match wins:
 *  - an agent check in flight → "Agent checking…"
 *  - sent back before → "sent back"
 *  - a claim failed or a step doesn't work → "N failed"
 *  - no claim has evidence (and no step answered) → "claims, no proof"
 *  - every claim passed → "all checked"
 *  - else → "N of M unchecked" (claims without proof, of all claims). */
export function cardStatus(card: ReviewCard): CardStatus {
  if (checkInFlight(card)) return { kind: "checking", label: "Agent checking…" };
  if (card.verdict?.state === "sent_back") return { kind: "sent_back", label: "sent back" };
  const fails = failCount(card);
  if (fails) return { kind: "failed", label: fails + " failed" };
  const { proved, total } = proofCount(card.claims);
  const stepped = card.steps.some((s) => s.result !== null);
  if (!proved && !stepped) return { kind: "no_proof", label: "claims, no proof" };
  if (total && card.claims.every((c) => c.evidence?.result === "pass")) return { kind: "all_checked", label: "all checked" };
  return { kind: "unchecked", label: total - proved + " of " + total + " unchecked" };
}

/** Who checked a claim, in words. */
export function byLabel(by: ReviewEvidence["by"]): string {
  if (by === "independent") return "independent check";
  if (by === "you") return "you";
  if (by === "agent") return "agent";
  return "";
}

/** Whether `how` reads as a command (shown mono): one line with a shell
 * look — a leading `$`, a known runner, or a flag. */
export function looksLikeCommand(how: string | undefined): boolean {
  const s = String(how || "").trim();
  if (!s || s.includes("\n") || s.length > 200) return false;
  if (s.startsWith("$ ") || s.startsWith("`")) return true;
  return /^(npm|npx|pnpm|yarn|uv|python3?|pytest|node|go|cargo|make|curl|git|bash|sh|docker|mindflock|vitest|tsc|gh)\b/.test(s) || /\s--?[a-z]/.test(s);
}

/** "+12 −3". */
export function diffStat(diff: ReviewCard["diff"]): string {
  return "+" + (diff?.added || 0) + " −" + (diff?.removed || 0);
}

export function filesLabel(n: number): string {
  return n + (n === 1 ? " file" : " files");
}

/** What a Looks good says when it ships nothing (SPEC §6.3, OD-52): the
 * server's `NOTHING_SHIPS`, never "is on its way". */
export const NOTHING_SHIPS = "Marked reviewed — nothing ships";

/** How long the toast keeps the answer's own line before the server's
 * outcome replaces it (SPEC §6.3: "for 4 s; then the toast updates"). */
export const OUTCOME_HOLD_MS = 4000;

/** The effect line for a Fast-track rung: the same sentences the server
 * writes (decisions.py `_lane_effect`). */
export function laneEffect(lane: string | null | undefined, base = "", branch = ""): string {
  const l: Lane | "" = normalizeLane(lane);
  const into = base || "its base branch";
  if (l === "commit") return "Commits the work" + (branch ? " on " + branch : "");
  if (l === "push") return "Commits and pushes it to origin";
  if (l === "pr") return "Commits, pushes and opens a PR into " + into;
  if (l === "merge") return "Commits, pushes, opens a PR into " + into + " and merges it when checks pass";
  return "Marks it reviewed — nothing ships";
}

/** What ✓ Looks good will do for this card: the server's own effect line
 * when it sent one (computed from the session's Fast-track and route), else
 * the same words from `lane` (the session's Fast-track rung). */
export function looksGoodNote(lane: string | null | undefined, card?: Pick<ReviewCard, "ship" | "base" | "branch"> | null): string {
  const said = card?.ship?.effect;
  if (typeof said === "string" && said.trim()) return said;
  return laneEffect(lane, card?.base || "", card?.branch || "");
}

/** The toast after a verdict: the server's own sentence (`detail`) when it
 * sent one. A Looks good with no word from the server says what its reply
 * shows: shipping started, or nothing ships. */
export function verdictToast(verdict: ReviewVerdict, card: Pick<ReviewCard, "title" | "session">, reply?: unknown): string {
  const r = reply && typeof reply === "object" ? (reply as Record<string, unknown>) : null;
  if (r) {
    for (const k of ["detail", "message", "summary", "did"]) {
      if (typeof r[k] === "string" && (r[k] as string).trim()) return r[k] as string;
    }
  }
  const name = card.title || card.session;
  if (verdict === "send_back") return "Sent back to " + card.session + " with your note";
  if (verdict === "dismiss") return "Dismissed “" + name + "”";
  if (verdict === "reopen") return "Back on your list";
  // Only a reply that names a rung started a ship ("is on its way" read as
  // pushed when nothing was).
  if (r && typeof r.shipping === "string" && r.shipping) return "Marked reviewed. Fast-track carries “" + name + "” on";
  return NOTHING_SHIPS;
}

/** One `todo.review` event's outcome for card `id`: the line a ship a
 * Looks good started has reached ("Pushed feat/x to origin", "PR #412
 * opened into main"), and whether it is the last. Null for any other
 * event. */
export function outcomeOf(id: string, data: unknown): { line: string; final: boolean } | null {
  if (!data || typeof data !== "object") return null;
  const d = data as Record<string, unknown>;
  if (d.reason !== "outcome" || d.id !== id) return null;
  const line = typeof d.outcome === "string" ? d.outcome.trim() : "";
  return line ? { line, final: !!d.final } : null;
}

/** The answer's word in the record and on Undo's label. */
export function verdictWord(verdict: ReviewVerdict): string {
  return verdict === "send_back" ? "Send back" : verdict === "dismiss" ? "Dismiss" : verdict === "reopen" ? "Reopen" : "Looks good";
}

/** Whether the server can take `verdict` back (POST verdict "reopen"): a
 * Looks good that shipped nothing, or a dismissal. A Send back has typed
 * its note into the agent, and a ship has started: neither comes back. */
export function verdictUndoable(verdict: ReviewVerdict, reply?: unknown): boolean {
  if (verdict === "dismiss") return true;
  if (verdict !== "looks_good") return false;
  return !(reply && typeof reply === "object" && (reply as { shipping?: unknown }).shipping);
}

/** The note a Send back carries when the person typed none: the failed
 * claims and steps, so the agent still knows what to fix. */
export function sendBackDefault(card: Pick<ReviewCard, "claims" | "steps">): string {
  const bad = [
    ...card.claims.filter((c) => c.evidence?.result === "fail").map((c) => "Claim failed: " + c.text),
    ...card.steps.filter((s: ReviewStep) => s.result === "doesnt").map((s) => "Doesn't work: " + s.text),
  ];
  return bad.join("\n");
}
