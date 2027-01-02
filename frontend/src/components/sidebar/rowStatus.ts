/** What a sidebar row says about its session's state (SPEC §5.2, §5.3): the
 * status icon on the left, the words of its tooltip and aria label, and line
 * 2 while the session needs you. Rows never print the state word itself
 * (OD-39): the icon and its tooltip carry it, unless the person turns on
 * Appearance › Layout › "Show the state word on rows" (OD-80, T-162).
 *
 * Read from the one session state (lib/sessionState deriveSessionState), so
 * the row's icon can never disagree with the tile or the cards. */

import type { Instance } from "../../api/types";
import type { StateIconName } from "../../icons/names";
import { askWordKey } from "../../lib/stateWords";
import { STATES, stateWord, type StateId } from "../../words";
import { dialogWant } from "../../lib/decisions";
import { heardLine, quietRow } from "../../lib/deviceHeard";
import { shipOutcomeOf } from "../../lib/shipOutcome";
import { workSays } from "../../lib/workOpen";
import { limitLine } from "../../lib/tileState";
import type { CardLine } from "../../lib/oneList";
import { lacksWords, cachedProviders, type ProviderCaps } from "../../lib/capabilities";
import { APPROVAL_LABEL, ASLEEP_REVIEW_LINE, fmtClock, readyToCheckOf, SIGN_IN_LABEL, START_FAILED_LABEL, type AgentBlock, type SessionState } from "../../lib/sessionState";

export interface RowStatus {
  /** The state (words/words.json, SPEC §17.1): the same id `mindflock ls`
   * prints (backend/words.py `state_of`). */
  state: StateId;
  /** The status icon (18 px, coloured by the icon set: SPEC §4.3). */
  icon: StateIconName;
  /** The state's one word (SPEC §5.3): "Asks you", "Failed", "Waits". */
  word: string;
  /** One detail after the word: "wants to run uv add redis". */
  detail: string;
  /** The icon's tooltip: "Asks you · wants to run uv add redis". */
  tip: string;
  /** It waits on you: the icon opens Needs you at its card. */
  needsYou: boolean;
  /** Line 2 while it needs you, phrased as the ask ("Allow uv add redis?",
   * "2 tests failed"), or while it waits to start ("Waits its turn · 2
   * ahead"); "" when line 2 is the task. */
  line: string;
}

/** "Asks you · wants to run uv add redis"; a detail that reads on from the
 * word ("before Push") joins it with a space. */
export function statusTip(word: string, detail: string): string {
  if (!detail) return word;
  return /^(before|at|for) /.test(detail) ? word + " " + detail : word + " · " + detail;
}

const lower = (s: string) => (s ? s[0].toLowerCase() + s.slice(1) : s);
const oneLine = (s: string | null | undefined) => String(s || "").replace(/\s+/g, " ").trim();

/** "2 tests failed" from a test command's output ("…: 2 failed, 41 passed"),
 * else "" (the caller falls back to the stop's name). */
export function failedCount(reason: string | null | undefined): string {
  const m = /\b(\d+) (?:tests? )?failed\b/i.exec(String(reason || ""));
  if (!m) return "";
  return m[1] + (m[1] === "1" ? " test failed" : " tests failed");
}

/** The PR number of a merged session ("PR #312 merged"), else "merged". */
function mergedWords(inst: Partial<Instance>): string {
  const url = String(inst.pr_url || inst.merge_state?.url || "");
  const m = /\/pull\/(\d+)/.exec(url);
  return m ? "PR #" + m[1] + " merged" : "merged";
}

type AskRow = Pick<Instance, "asking">;

/** A permission ask in words: what the agent wants, and line 2's question.
 * "uv add redis" reads "wants to run uv add redis" / "Allow uv add redis?". */
function askWords(inst: AskRow): { detail: string; line: string } {
  const a = inst.asking;
  const d = (a as { dialog?: { command?: string; question?: string; heading?: string; kind?: string; plan?: { title?: string } | null } } | null | undefined)?.dialog;
  const cmd = oneLine(d?.command);
  if (askWordKey(inst as { asking?: { kind?: unknown; select?: unknown } | null }) === "permission") {
    // A plan waiting for a go (core/plan_card.py): what it wants, as its
    // card says it — never the plan's first lines read as a question.
    if (d?.plan && typeof d.plan === "object") {
      const title = oneLine(d.plan.title);
      return { detail: "wants to start on its plan", line: title ? "Plan: " + title : "Wants to start on its plan" };
    }
    if (cmd) return { detail: "wants to run " + cmd, line: "Allow " + cmd + "?" };
    // No command to name: the parsed dialog's question when it has one (its
    // boilerplate "Do you want to proceed?" dropped), else what it wants.
    // Never the ask's raw text: read off the screen mid-redraw it can be a
    // fragment ("ancel" of "Esc to cancel").
    const said = oneLine(d?.question).replace(/\s*Do you want to (proceed|continue)\?\s*$/i, "");
    if (said) return { detail: lower(said), line: said };
    const want = dialogWant(d ? ({ question: d.question || "", command: "", heading: d.heading || "", kind: d.kind || "dialog" } as Parameters<typeof dialogWant>[0]) : null);
    return { detail: lower(want), line: want };
  }
  const q = oneLine(d?.question || a?.text);
  return { detail: q ? lower(q) : "asks a question", line: q || "Answer its question" };
}

/** The words of the first sentence that may not have reached the agent:
 * the queue's held item, then the kept ones; "" for none. */
export function unsureWords(inst: Partial<Pick<Instance, "queue">>): string {
  const q = inst.queue;
  if (!q) return "";
  if (q.unsure && q.unsure.words) return oneLine(q.unsure.words);
  const k = (q.kept || []).find((x) => x && x.words);
  return k ? oneLine(k.words) : "";
}

type FlightLite = { state?: string; reason?: string; step?: { title?: string; state?: string } | null };

/** The row's status. `noAgent` is the agent-blocked reading (not installed
 * here, not signed in), which wins over everything: nothing starts. */
export function rowStatus(
  inst: Partial<Instance>,
  ss: SessionState,
  noAgent?: AgentBlock | null,
  card?: CardLine | null,
  providers: readonly ProviderCaps[] = cachedProviders()
): RowStatus {
  // The icon and the word are the state's, from the table; a word passed in
  // only adds to it ("Waits its turn · 2 ahead", "Waits · 3:40 pm").
  const out = (state: StateId, word: string = stateWord(state), detail = "", needsYou = false, line = ""): RowStatus => ({
    state,
    icon: STATES[state].icon,
    word,
    detail,
    tip: statusTip(word, detail),
    needsYou,
    line,
  });
  const fl = (inst.flight || null) as FlightLite | null;
  const step = oneLine(fl?.step?.title);

  // Its agent isn't installed here or isn't signed in: a card in Needs you
  // (backend core/decisions_start), so the icon opens it there. The words
  // are the one state's: "Waits for sign-in" (backend/words.py the same).
  const blocked = noAgent || ss.block;
  if (blocked) {
    const why = lower(oneLine(ss.hint).split("\n")[0] || ss.label);
    if (blocked.why === "missing") return out("failed", undefined, why, true, ss.label);
    return out("waiting", SIGN_IN_LABEL, why, true, SIGN_IN_LABEL);
  }
  if (inst.workspace_missing) return out("failed", undefined, "its folder is gone");
  // A start the launch gate holds: the gate's own chip, the same words the
  // tile, the Canvas and the phone say ("Waits its turn · 2 ahead", "Waits ·
  // memory"; lib/waitWhy waitChip, words/index.ts waitTurnWord).
  // Line 2 says it too: the row never shows the state word on line 1, and a
  // queued start has no task line worth more than where it is in line.
  if (ss.waiting) return out("waiting", ss.label || undefined, "", false, ss.label || "");
  // A start that waited and then failed says so on line 2 ("Couldn't start"),
  // never a blank task line; a queued one has its card (backend
  // core.decisions_start), so the icon opens it there.
  if (ss.startFailed) return out("failed", undefined, lower(oneLine(ss.hint).split(/[\n.]/)[0] || "it couldn't start"), !!card, card?.word || START_FAILED_LABEL);
  if (ss.held) return out("offline", undefined, "after a crash", true);
  // Asleep with a card in Needs you, or work to check (judge 9, finding 3):
  // the row says what Needs you says ("Ready to review"), "asleep" the
  // quieter second word; the Wake chip stays (SidebarRow). The sweep can
  // sleep a finished session whose work waits (core/sleep.py vetoes on
  // activity, not on review: tests/unit/test_sleep.py pins it).
  if (inst.sleeping && card && card.state !== "landed")
    return out(card.state, undefined, stateWord("asleep").toLowerCase(), true, card.word + " · " + stateWord("asleep").toLowerCase());
  if (inst.sleeping && readyToCheckOf(inst)) return out("review", undefined, stateWord("asleep").toLowerCase(), true, ASLEEP_REVIEW_LINE);
  // Its work is not done (lib/workOpen workSays, the one rule): asleep, the
  // row still says what the work waits for, "asleep" the quieter word.
  const work = workSays(inst);
  if (inst.sleeping && work && work.state !== "landed")
    return out(work.state, undefined, stateWord("asleep").toLowerCase(), false, (work.line || stateWord(work.state)) + " · " + stateWord("asleep").toLowerCase());
  if (inst.sleeping) return out("asleep", undefined, "wakes on your next message");

  if (ss.state === "needs_you") {
    switch (ss.reason) {
      case "question": {
        const w = askWords(inst as AskRow);
        return out("asks", undefined, w.detail, true, w.line);
      }
      case "flight_you":
        return out("asks", undefined, step ? "at " + step : "", true, step || "Your turn on its route");
      case "flight_paused":
        return out("paused", undefined, step ? "before " + step : "", true, step ? "Paused before " + step : "Paused on its route");
      case "flight_halted": {
        const n = failedCount(fl?.reason);
        const detail = [step, n].filter(Boolean).join(", ");
        return out("failed", undefined, detail, true, n || (step ? step + " failed" : "A stop failed"));
      }
      case "precommit_failed":
        return out("failed", undefined, "pre-commit", true, "Pre-commit failed");
      case "checks_failing":
        return out("failed", undefined, "its checks", true, "Checks failed");
      case "setup_failed":
        return out("failed", undefined, "setup", true, "Setup failed");
      case "verify_failed":
        return out("failed", undefined, lower(ss.label), true, ss.label);
      case "verify_confirm":
        return out("review", undefined, lower(ss.label), true, ss.label);
      case "approval":
        // Held back until you answer its card (backend core/setup_trust).
        return out("asks", APPROVAL_LABEL, "", true, APPROVAL_LABEL);
      default:
        return out("asks", undefined, lower(ss.label), true, ss.label);
    }
  }
  // Its computer did not answer its last ask (lib/deviceHeard): what it
  // does now is not known, so never Working as if it were. The icon is the
  // quiet one; the word and line 2 say when it was last heard from.
  if (quietRow(inst)) {
    const heard = heardLine(inst);
    return out("idle", heard, "", false, heard);
  }
  if (ss.state === "offline") return out("offline", undefined, "", true);
  if (ss.state === "limit") {
    const at = ss.resumeAt ? fmtClock(ss.resumeAt) : "";
    const who = oneLine(inst.profile_label);
    // Line 2 says why it waits, not its task: after lunch a row at its
    // limit read as one still at work (second desktop walk).
    return out(
      "waiting",
      at ? stateWord("waiting") + " · " + at : undefined,
      at ? (who ? who + " resets " + at : "resets " + at) : "for its account limit",
      false,
      limitLine(inst.profile_label, ss.resumeAt)
    );
  }
  // Starting is a wait like any other (it starts by itself): "Waits · starting".
  if (ss.state === "starting") return ss.label === "Moving…" ? out("moving") : out("waiting", undefined, "starting");
  // At work while its work is checked live: line 2 says so, not the task.
  if (ss.state === "working") return work && work.state === "waiting" && work.line ? out("working", undefined, "", false, work.line) : out("working");
  // What came of its last ship, until its next change of state (judge 8,
  // finding 4; the pane says the same, lib/tileState).
  const shipped = shipOutcomeOf(inst);
  // Idle with a card in Needs you: the line says what the card decided
  // (judge 8 daily 5; backend core.decisions `session_line`), never calmer:
  // "PR didn't open" (Failed), "Landed", "Ready for a PR". The card's state
  // and the ship's own words when both tell of the same failure.
  // A sentence that may not have reached its agent (backend
  // core/send_outcome: the queue's held item, or one kept in no queue): the
  // row says it in the server's words, the first one, and opens Needs you
  // at its card (Send again / It arrived).
  const unsure = unsureWords(inst);
  if (unsure) return out(card && card.state !== "landed" ? card.state : "asks", undefined, lower(unsure), true, unsure);
  if (card && card.state !== "landed") {
    const said = card.state === "failed" && shipped && !shipped.ok ? shipped.line : card.word;
    return out(card.state, undefined, card.state === "failed" ? lower(said) : "", true, said);
  }
  // Its work (lib/workOpen workSays): merged is not done. Green Landed only
  // once the stage is done; until then Waits with the server's line, or
  // Failed when the live check found something wrong. Never a card's or a
  // merged PR's "Landed" over work that is not done.
  if (work) {
    const line = work.line || (work.state === "landed" ? stateWord("landed") : "");
    if (work.state === "landed") return out("landed", undefined, lower(line), false, line);
    return out(work.state, undefined, lower(line), false, line);
  }
  if (card) return out("landed", undefined, inst.pr_merged ? mergedWords(inst) : "", false, card.word);
  // Idle: landed beats ready to check (a merged PR's card is a receipt).
  if (inst.pr_merged) return out("landed", undefined, mergedWords(inst));
  // A PR that wasn't opened waits on you, as Failed: its Needs you card
  // says so too, with Try again.
  if (shipped) return shipped.ok ? out("idle", undefined, lower(shipped.line), false, shipped.line) : out("failed", undefined, lower(shipped.line), true, shipped.line);
  if (ss.readyToCheck) return out("review", undefined, "", true, "Ready to review");
  if (ss.end === "stopped") return out("idle", undefined, "stopped by you");
  // An agent whose screen MindFlock doesn't read for a question (34 of the
  // 44: lib/capabilities `activity`): idle may be waiting on you, so the
  // row says what it can't know instead of "ready for your next message".
  const unread = lacksWords(providers, inst.provider, "activity");
  if (unread) return out("idle", undefined, lower(unread), false, unread);
  // Honest end states: an end the agent never reported is not a plain idle.
  if (ss.end === "unconfirmed") return out("idle", undefined, "can't confirm it finished");
  if (ss.uncommitted) {
    const n = ss.uncommitted.files;
    return out("idle", undefined, n + " uncommitted file" + (n === 1 ? "" : "s"));
  }
  return out("idle", undefined, "ready for your next message");
}

/** The row's aria label: "api-auth, asks you: wants to run uv add redis,
 * Claude Code" (SPEC §5.2). */
export function rowAria(name: string, s: Pick<RowStatus, "word" | "detail">, agent: string): string {
  return [name, lower(s.word) + (s.detail ? ": " + s.detail : ""), agent].filter(Boolean).join(", ");
}
