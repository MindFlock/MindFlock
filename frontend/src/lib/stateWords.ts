/** ONE table of state words and tones, the same on desktop and phone.
 *
 * Every chip that names a session's state takes its word and its tone from
 * here, so the rail, the grid, the Sky, To-do and the phone can't drift apart
 * ("Question" in one place, "Permission" in another; a Halted band yellow in
 * one place and red in the other). static/mobile.js can't import TS: its
 * words are kept in step by hand and must match `STATE_WORDS` below, except
 * the ones words/words.json now holds (Agent closed), which
 * scripts/check_words.py stamps into the phone files.
 *
 *   state                        key             chip            tone
 *   tool-approval prompt         permission      Asks you        attention
 *   free-text prompt             question        Asks you        attention
 *   route stop waiting on you    your_step       Asks you        attention
 *   route paused before a step   paused          Paused          attention
 *   halted or failed             halted          Failed          failed
 *   crashed or not running       offline         Agent closed    failed
 *   couldn't start, gave up      couldnt_start   Couldn't start  failed
 *   couldn't start, retrying     trying_again    Trying again    quiet
 *   working                      working         Working         working
 *   idle                         idle            Idle            quiet
 *   finished, unreviewed         ready_to_check  Review it       quiet
 *
 * Every word that names one of SPEC §17.1's states is that state's word in
 * words/words.json (`stateWord`): a permission, a question and a stop that
 * waits on you are all "Asks you" (the card's glyph tells them apart), a
 * failed stop is "Failed", a finished session with work to check is
 * "Review it". Only Couldn't start and Trying again, which the table does
 * not name, keep words of their own.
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
import { actionWord, stateWord } from "../words";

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
  permission: { label: stateWord("asks"), tone: "attention", needsYou: true },
  question: { label: stateWord("asks"), tone: "attention", needsYou: true },
  your_step: { label: stateWord("asks"), tone: "attention", needsYou: true },
  paused: { label: stateWord("paused"), tone: "attention", needsYou: true },
  halted: { label: stateWord("failed"), tone: "failed", needsYou: true },
  offline: { label: stateWord("offline"), tone: "failed", needsYou: false },
  couldnt_start: { label: "Couldn't start", tone: "failed", needsYou: false },
  trying_again: { label: "Trying again", tone: "quiet", needsYou: false },
  working: { label: stateWord("working"), tone: "working", needsYou: false },
  idle: { label: stateWord("idle"), tone: "quiet", needsYou: false },
  ready_to_check: { label: stateWord("review"), tone: "quiet", needsYou: false },
};

/** The action words, the same on every surface. An ellipsis ("Carry on…")
 * only when the button opens a further choice: add it at the call site. */
export const ACTION_WORDS = {
  answer: "Answer",
  done: "Done",
  carryOn: "Carry on",
  /** A failed stop runs again (the table's `run-again`). */
  retry: actionWord("run-again"),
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
type AskingRow = { asking?: { kind?: unknown; select?: unknown } | null };

/** Permission or Question: a tool-approval dialog (Yes/No choices, the CLI's
 * own prompt — `asking.kind` "dialog") is a Permission; a question in plain
 * words (or one not read yet) is a Question, and so is a dialog that offers
 * choices to pick from (the question tool: `asking.select`). mobile.js says
 * the same. */
export function askWordKey(inst: AskingRow | null | undefined): "permission" | "question" {
  const a = inst?.asking;
  return a && typeof a === "object" && a.kind === "dialog" && !a.select ? "permission" : "question";
}

/** Which word of the table a session's state is, or null when it is one of
 * the rarer states that keep their own words (Starting, Waits · account limit,
 * Asleep, Setup failed, Verify failed…). */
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

/** The words a rail sub-line uses for the state its chip already says
 * (lowercase, without a leading glyph). The chip on the name's line is the
 * one place a row says its state ("Working"); a sub-line built elsewhere
 * (a worker's "working · 32m", a lane's "→ PR · working 12m", a held
 * start's "waiting 3m", an agent's "Not signed in") says it again, so
 * `withoutChipWords` takes those words out and keeps what the chip does not
 * say: the age, what it waits for, the step, why it is held.
 *
 * `namesState` is false for a chip that names a git stage or a group's step
 * ("PR open", "Committed"), not the session's state: then only the chip's
 * own words count as said. */
export function chipSaidWords(
  ss: Pick<SessionState, "state" | "reason" | "label" | "tone" | "end" | "waiting">,
  chipLabel: string,
  namesState = true,
  inst?: AskingRow | null
): string[] {
  const out = [String(chipLabel || "").trim().toLowerCase()];
  if (!namesState) return out.filter(Boolean);
  const key = stateWordKey(ss, inst);
  if (key === "working") out.push("working");
  else if (key === "idle") out.push("idle");
  else if (key === "offline") out.push("offline");
  else if (key === "permission" || key === "question") out.push("needs you", "needs your answer", "question");
  if (ss.state === "limit") out.push("usage limit — waiting", "usage limit", "waiting on limit");
  // The table's Waits and Asleep, and the words a row said before them.
  if (ss.waiting || (ss.state === "starting" && /^(waiting|waits)\b/i.test(ss.label))) out.push("waiting", "waits");
  if (/^(sleeping|asleep)$/i.test(ss.label)) out.push("sleeping", "asleep");
  return out.filter(Boolean);
}

/** A leading glyph a status line puts before its words ("? needs you",
 * "✗ blocked", "! failed"). An arrow that leads a lane ("→ PR") is words of
 * its own and stays. */
const LEAD_GLYPH = /^[?✓✗!⇡⇄]\s*/;
/** An age as the rail writes one: "40s", "32m", "2h", "3d", "2h 10m". */
const AGE = /^\d+[smhd](\s+\d+[smhd])*$/;

/** `text` (parts joined by " · ") without the parts that only say `said`
 * (chipSaidWords): "working · 32m" under a Working chip → "32m", "→ PR ·
 * working 12m" → "→ PR · 12m", "idle — no report" under Awaiting task →
 * "no report", "? needs you · question" under Question → "". Parts that say
 * something else stay, in order. */
export function withoutChipWords(text: string, said: readonly string[]): string {
  const words = [...said].map((w) => w.toLowerCase().replace(LEAD_GLYPH, "").trim()).filter(Boolean);
  words.sort((a, b) => b.length - a.length);
  const keep: string[] = [];
  for (const part of String(text || "").split(" · ")) {
    const p = part.trim();
    if (!p) continue;
    const bare = p.replace(LEAD_GLYPH, "");
    const low = bare.toLowerCase();
    let kept: string | null = p;
    for (const w of words) {
      if (low === w) {
        kept = null;
        break;
      }
      if (low.startsWith(w + " ")) {
        const rest = bare.slice(w.length).trim();
        // "working 12m" → "12m"; "idle — no report" → "no report".
        if (AGE.test(rest)) kept = rest;
        else if (rest.startsWith("— ")) kept = rest.slice(2).trim() || null;
        else continue;
        break;
      }
    }
    if (kept) keep.push(kept);
  }
  return keep.join(" · ");
}
