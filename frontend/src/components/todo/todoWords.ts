/** The words of To-do's one row (TodoRow) and its detail — pure, so the
 * test pins them without a DOM.
 *
 * Every blocking item reads the same way: its name, ONE chip saying what
 * kind of stop it is, its purpose (the session's one-line `purpose`, the
 * subtitle it has everywhere a session is listed), what exactly it asks,
 * then its buttons. The chip words and tones are the shared ones the phone
 * uses too (the pass-1 rules, docs/web-ui.md "To-do"):
 *
 *   tool-approval prompt        Permission   attention
 *   free-text prompt            Question     attention
 *   route stop waiting on you   Your step    attention
 *   route paused before a step  Paused       attention
 *   halted or failed            Halted       failed
 */

import type { Dialog, Instance } from "../../api/types";
import { FLIGHT_PAUSED, type NeedsYouRow } from "../../lib/needsYou";
import type { TodoTally } from "../../lib/todoHub";
import { STATE_WORDS } from "../../lib/stateWords";

export type ChipTone = "attention" | "failed";

export interface RowChip {
  /** lib/stateWords' word for the state (Asks permission, Question, Your
   * turn, Paused, Step failed). */
  label: string;
  tone: ChipTone;
}

type AskingOf = Pick<Instance, "asking"> | undefined;

/** Is this asking row a question in words (answered by typing) rather than a
 * prompt with keys to press? A dialog that is Claude's question prompt (kind
 * "select") is a question too. */
export function isQuestion(r: Pick<NeedsYouRow, "attn">, inst?: AskingOf, dialog?: Pick<Dialog, "kind"> | null): boolean {
  if (r.attn?.question !== undefined) return true;
  if (dialog?.kind === "select" || dialog?.kind === "question") return true;
  return inst?.asking?.kind === "question";
}

/** The row's chip. */
export function rowChip(
  r: Pick<NeedsYouRow, "kind" | "attn" | "waiting">,
  inst?: Pick<Instance, "asking" | "flight">,
  dialog?: Pick<Dialog, "kind"> | null
): RowChip {
  if (r.kind === "halted") return { label: STATE_WORDS.halted.label, tone: "failed" };
  if (r.kind === "asking")
    return { label: isQuestion(r, inst, dialog) ? STATE_WORDS.question.label : STATE_WORDS.permission.label, tone: "attention" };
  // Paused at a halt point: its waiting row says so, or (a row from the
  // session's own state) its route does.
  if (r.kind === "wait_for_me" && (r.waiting ? r.waiting.kind === FLIGHT_PAUSED : inst?.flight?.state === "paused"))
    return { label: STATE_WORDS.paused.label, tone: "attention" };
  // A route's Wait for me stop, a team run's approval or escalation, a plan
  // waiting for Go, a Verify waiting on a person: your step.
  return { label: STATE_WORDS.your_step.label, tone: "attention" };
}

/** The row's subtitle: the session's purpose; with no session, what the
 * route or the team run is for. Never a status — the chip says that. */
export function rowPurpose(
  r: Pick<NeedsYouRow, "title" | "flight" | "waiting" | "behaviors">,
  inst?: Pick<Instance, "purpose" | "task_headline"> | undefined
): string {
  const p = String(inst?.purpose || inst?.task_headline || "").trim();
  if (p) return p;
  if (r.flight) return r.flight.subject?.title || r.flight.plan_name || "";
  if (r.behaviors) return r.behaviors.title || "";
  return String(r.waiting?.text || "").trim();
}

/** What exactly it asks, in one line: a prompt's command (`code`) and its
 * question; the stop a route waits at; why it halted. Empty: nothing more
 * than the chip to say. `dialog` is the prompt as read (GET /dialog); with
 * none (not read yet, or the provider couldn't parse the screen) the
 * session's own ask signal (`asking.text`) says it — the phone does the same. */
export function rowAsk(
  r: Pick<NeedsYouRow, "kind" | "attn" | "waiting" | "plan">,
  inst?: AskingOf,
  dialog?: Pick<Dialog, "question" | "command"> | null
): { code: string; text: string } {
  if (r.kind === "asking") {
    const code = String(dialog?.command || "").trim();
    const q = String(dialog?.question || "").trim();
    if (code || q) return { code, text: q };
    if (r.attn?.question !== undefined) return { code: "", text: String(r.attn.question || "").trim() };
    return { code: "", text: String(inst?.asking?.text || "").trim() };
  }
  if (r.plan) return { code: "", text: r.plan + " planned file" + (r.plan === 1 ? "" : "s") + " — review the plan and press Go" };
  const w = r.waiting as (NeedsYouRow["waiting"] & { flight?: { step_title?: string } }) | undefined;
  const step = String(w?.flight?.step_title || "").trim();
  if (r.kind === "halted") {
    const why = String(w?.reason || "").trim();
    // The reason often only repeats "Halted at <step>": say the stop then.
    if (why && !/^halted\b/i.test(why)) return { code: "", text: (step ? step + ": " : "") + why };
    return { code: "", text: step ? "At " + step : "" };
  }
  if (r.kind === "wait_for_me") {
    if (w?.kind === FLIGHT_PAUSED) return { code: "", text: step ? "Before " + step : "At its halt point" };
    return { code: "", text: step };
  }
  return { code: "", text: String(w?.reason || w?.text || "").trim() };
}

/** The head's counts, zeros left out. "N need you" is the agents and routes
 * stopped until you act — the Blocking rows, the same number every needs-you
 * count shows — in the attention tone. Your own to-dos are counted as your
 * list ("open"), not as needing you. */
export function todoHeadCounts(t: Pick<TodoTally, "blocked" | "toCheck" | "open">): { key: string; text: string; tone?: ChipTone }[] {
  const out: { key: string; text: string; tone?: ChipTone }[] = [];
  if (t.blocked > 0) out.push({ key: "need", text: t.blocked + (t.blocked === 1 ? " needs you" : " need you"), tone: "attention" });
  if (t.toCheck > 0) out.push({ key: "check", text: t.toCheck + " to check" });
  if (t.open > 0) out.push({ key: "open", text: t.open + " on your list" });
  return out;
}
