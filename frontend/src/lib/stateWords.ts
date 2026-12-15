/** ONE table of state words and tones, the same on desktop and phone.
 *
 * Every chip that names a session's state takes its word and its tone from
 * here, so the rail, the grid, the Sky, To-do and the phone can't drift apart
 * ("Question" in one place, "Permission" in another; a Halted band yellow in
 * one place and red in the other). static/mobile.js can't import TS: its
 * words are kept in step by hand and must match `STATE_WORDS` below.
 *
 *   state                        key             chip            tone
 *   tool-approval prompt         permission      Asks permission attention
 *   free-text prompt             question        Question        attention
 *   route stop waiting on you    your_step       Your turn       attention
 *   route paused before a step   paused          Paused          attention
 *   halted or failed             halted          Step failed     failed
 *   crashed or not running       offline         Agent closed    failed
 *   couldn't start, gave up      couldnt_start   Couldn't start  failed
 *   couldn't start, retrying     trying_again    Trying again    quiet
 *   working                      working         Working         working
 *   idle                         idle            Awaiting task   quiet
 *   finished, unreviewed         ready_to_check  Ready to check  quiet
 *
 * One or two words each. Five of the words were picked in the usability
 * study's per-word follow-up (ux-lab Orla A/B, 20 personas, each word tried
 * in the full chip set): Step failed (was Halted, 20-0 over each rival) and
 * Agent closed (was Offline, 19-0) were clear wins; Asks permission (was
 * Permission) and Awaiting task (was Idle) scored best in every group but
 * short of the clear-win bar; Your turn (was Your step) was within noise
 * (non-programmers and switchers preferred it, programmers did not).
 *
 * Couldn't start / Trying again: the agent CLI refused to start for a
 * reason outside its task (backend core/start_guard: a file it reads first
 * could not be read — the Windows drive not answering inside WSL). While the
 * server retries by itself the chip says Trying again (quiet: nothing to
 * do); once it gives up, Couldn't start, with Restart as its Try again. The
 * full sentence ("Couldn't start: Windows drive not answering. Trying
 * again…") is the chip's tooltip.
 *
 * Offline: the agent's process exited or crashed (the row's `activity`
 * "offline", or `held_offline`) — the chip says "Agent closed" and nothing more;
 * Restart is the button beside it. Ready to check: idle, and the row's
 * `ready_to_check` names an open check card (the cards "N to check" counts);
 * it replaces the git stage's old "Committed" chip.
 *
 * Tones, four of them, one CSS variable and one class each
 * (styles/tones.css): attention (yellow — stopped until you act), failed (red
 * — halted, offline), working (green), quiet (everything that asks nothing).
 *
 * The four attention states, plus halted, are what "needs you" counts
 * (lib/needsYou `needsYouCount`); offline is failed but NOT needs you: its
 * action is Restart.
 *
 * Usage:
 *   import { STATE_WORDS, chipOf, toneClass } from "../lib/stateWords";
 *   const c = chipOf(deriveSessionState(inst), inst);   // { key, label, tone }
 *   <span className={"chip " + toneClass(c.tone)}>{c.label}</span>
 *   <span className={"badge " + NEED_YOU_COUNT_CLASS}>{needsYouCount(rows)}</span>
 */

import type { SessionState, SessionTone } from "./sessionState";

/** The four tones a state can wear. */
export type StateTone = "attention" | "failed" | "working" | "quiet";

/** The states with a word of their own (the table above). */
export type StateWordKey =
  | "permission"
  | "question"
  | "your_step"
  | "paused"
  | "halted"
  | "offline"
  | "couldnt_start"
  | "trying_again"
  | "working"
  | "idle"
  | "ready_to_check";

export interface StateWord {
  /** The chip's word, the same on every surface. */
  label: string;
  tone: StateTone;
  /** Counted by "need you" (lib/needsYou). */
  needsYou: boolean;
}

export const STATE_WORDS: Readonly<Record<StateWordKey, StateWord>> = {
  permission: { label: "Asks permission", tone: "attention", needsYou: true },
  question: { label: "Question", tone: "attention", needsYou: true },
  your_step: { label: "Your turn", tone: "attention", needsYou: true },
  paused: { label: "Paused", tone: "attention", needsYou: true },
  halted: { label: "Step failed", tone: "failed", needsYou: true },
  offline: { label: "Agent closed", tone: "failed", needsYou: false },
  couldnt_start: { label: "Couldn't start", tone: "failed", needsYou: false },
  trying_again: { label: "Trying again", tone: "quiet", needsYou: false },
  working: { label: "Working", tone: "working", needsYou: false },
  idle: { label: "Awaiting task", tone: "quiet", needsYou: false },
  ready_to_check: { label: "Ready to check", tone: "quiet", needsYou: false },
};

/** The action words, the same on every surface. An ellipsis ("Carry on…")
 * only when the button opens a further choice: add it at the call site. */
export const ACTION_WORDS = {
  answer: "Answer",
  done: "Done",
  carryOn: "Carry on",
  retry: "Retry",
  skip: "Skip",
  restart: "Restart",
  open: "Open",
} as const;

/** The CSS class of each tone (styles/tones.css). */
export function toneClass(tone: StateTone): string {
  return "mf-tone-" + tone;
}

/** The class every "need you" count badge wears: the attention fill
 * (styles/tones.css). */
export const NEED_YOU_COUNT_CLASS = "mf-count-need-you";

/** One of lib/sessionState's finer tones, folded into the four. */
export function toneOf(t: SessionTone | null | undefined): StateTone {
  switch (t) {
    case "attention":
      return "attention";
    case "broken":
      return "failed";
    case "working":
    case "verifying":
      return "working";
    default:
      return "quiet";
  }
}

/** The asking row of a session, as far as the word needs it. */
type AskingRow = { asking?: { kind?: unknown } | null };

/** Permission or Question: a tool-approval dialog (Yes/No choices, the CLI's
 * own prompt — `asking.kind` "dialog") is a Permission; a question in plain
 * words (or one not read yet) is a Question. mobile.js says the same. */
export function askWordKey(inst: AskingRow | null | undefined): "permission" | "question" {
  const a = inst?.asking;
  return a && typeof a === "object" && a.kind === "dialog" ? "permission" : "question";
}

/** Which word of the table a session's state is, or null when it is one of
 * the rarer states that keep their own words (Starting, Waiting on limit,
 * Sleeping, Setup failed, Verify failed…). */
export function stateWordKey(ss: Pick<SessionState, "state" | "reason" | "end"> & { label?: string }, inst?: AskingRow | null): StateWordKey | null {
  if (ss.state === "needs_you") {
    switch (ss.reason) {
      case "question":
        return askWordKey(inst);
      case "flight_you":
        return "your_step";
      case "flight_paused":
        return "paused";
      case "flight_halted":
        return "halted";
      default:
        return null;
    }
  }
  if (ss.state === "offline") {
    if (ss.label === STATE_WORDS.couldnt_start.label) return "couldnt_start";
    return ss.label === STATE_WORDS.offline.label ? "offline" : null;
  }
  if (ss.state === "starting") return ss.label === STATE_WORDS.trying_again.label ? "trying_again" : null;
  if (ss.state === "working") return ss.label === STATE_WORDS.working.label ? "working" : null;
  if (ss.state === "idle") {
    if (ss.label === STATE_WORDS.ready_to_check.label) return "ready_to_check";
    return ss.label === STATE_WORDS.idle.label && !ss.end ? "idle" : null;
  }
  return null;
}

/** A session's chip: its word and tone from the table, or — for the rarer
 * states — its own label in its folded tone. */
export function chipOf(
  ss: Pick<SessionState, "state" | "reason" | "label" | "tone" | "end">,
  inst?: AskingRow | null
): { key: StateWordKey | null; label: string; tone: StateTone } {
  const key = stateWordKey(ss, inst);
  if (key) return { key, label: STATE_WORDS[key].label, tone: STATE_WORDS[key].tone };
  return { key: null, label: ss.label, tone: toneOf(ss.tone) };
}
