/** What a sidebar row says about its session's state (SPEC §5.2, §5.3): the
 * status icon on the left, the words of its tooltip and aria label, and line
 * 2 while the session needs you. Rows never print the state word itself
 * (OD-39): the icon and its tooltip carry it, unless the person turns on
 * Appearance › Layout › "Show the state word on rows" (OD-80, T-162).
 *
 * Read from the one session state (lib/sessionState deriveSessionState), so
 * the row's icon can never disagree with the tile or the cards. */

import type { Instance } from "../../api/types";
import { STATE_WORD, type StateIconName } from "../../icons/names";
import { askWordKey } from "../../lib/stateWords";
import { dialogWant } from "../../lib/decisions";
import { fmtClock, type AgentBlock, type SessionState } from "../../lib/sessionState";

export interface RowStatus {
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
   * "2 tests failed"); "" when line 2 is the task. */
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
  const d = (a as { dialog?: { command?: string; question?: string; heading?: string; kind?: string } } | null | undefined)?.dialog;
  const cmd = oneLine(d?.command);
  if (askWordKey(inst as { asking?: { kind?: unknown; select?: unknown } | null }) === "permission") {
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

type FlightLite = { state?: string; reason?: string; step?: { title?: string; state?: string } | null };

/** The row's status. `noAgent` is the agent-blocked reading (not installed
 * here, not signed in), which wins over everything: nothing starts. */
export function rowStatus(inst: Partial<Instance>, ss: SessionState, noAgent?: AgentBlock | null): RowStatus {
  const out = (icon: StateIconName, word: string, detail = "", needsYou = false, line = ""): RowStatus => ({
    icon,
    word,
    detail,
    tip: statusTip(word, detail),
    needsYou,
    line,
  });
  const fl = (inst.flight || null) as FlightLite | null;
  const step = oneLine(fl?.step?.title);

  if (noAgent) return out("st-asks", STATE_WORD["st-asks"], lower(oneLine(ss.hint) || ss.label), false, ss.label);
  if (inst.workspace_missing) return out("st-failed", STATE_WORD["st-failed"], "its folder is gone");
  if (ss.waiting) {
    const memory = /memory/i.test(ss.label + " " + (ss.hint || ""));
    return out("st-waiting", memory ? "Waits for memory" : "Waits", memory ? "" : lower(oneLine(ss.hint)));
  }
  if (ss.startFailed) return out("st-failed", STATE_WORD["st-failed"], lower(oneLine(ss.hint).split(/[\n.]/)[0] || "it couldn't start"));
  if (ss.held) return out("st-offline", STATE_WORD["st-offline"], "after a crash", true);
  if (inst.sleeping) return out("st-waiting", "Asleep", "wakes on your next message");

  if (ss.state === "needs_you") {
    switch (ss.reason) {
      case "question": {
        const w = askWords(inst as AskRow);
        return out("st-asks", STATE_WORD["st-asks"], w.detail, true, w.line);
      }
      case "flight_you":
        return out("st-asks", STATE_WORD["st-asks"], step ? "waiting for you at " + step : "waiting for you", true, step || "Your turn on its route");
      case "flight_paused":
        return out("st-paused", STATE_WORD["st-paused"], step ? "before " + step : "", true, step ? "Paused before " + step : "Paused on its route");
      case "flight_halted": {
        const n = failedCount(fl?.reason);
        const detail = [step, n].filter(Boolean).join(", ");
        return out("st-failed", STATE_WORD["st-failed"], detail, true, n || (step ? step + " failed" : "A stop failed"));
      }
      case "precommit_failed":
        return out("st-failed", STATE_WORD["st-failed"], "pre-commit", true, "Pre-commit failed");
      case "checks_failing":
        return out("st-failed", STATE_WORD["st-failed"], "its checks", true, "Checks failed");
      case "setup_failed":
        return out("st-failed", STATE_WORD["st-failed"], "setup", true, "Setup failed");
      case "verify_failed":
        return out("st-failed", STATE_WORD["st-failed"], lower(ss.label), true, ss.label);
      case "verify_confirm":
        return out("st-review", STATE_WORD["st-review"], lower(ss.label), true, ss.label);
      default:
        return out("st-asks", STATE_WORD["st-asks"], lower(ss.label), true, ss.label);
    }
  }
  if (ss.state === "offline") return out("st-offline", STATE_WORD["st-offline"], "", true);
  if (ss.state === "limit") {
    const at = ss.resumeAt ? fmtClock(ss.resumeAt) : "";
    const who = oneLine(inst.profile_label);
    return out("st-waiting", at ? "Waits · " + at : "Waits", at ? (who ? who + " resets " + at : "resets " + at) : "for its account limit");
  }
  if (ss.state === "starting") return out("st-waiting", ss.label === "Moving…" ? "Moving" : "Starting");
  if (ss.state === "working") return out("st-working", STATE_WORD["st-working"]);
  // Idle: landed beats ready to check (a merged PR's card is a receipt).
  if (inst.pr_merged) return out("st-landed", STATE_WORD["st-landed"], mergedWords(inst));
  if (ss.readyToCheck) return out("st-review", STATE_WORD["st-review"], "", true, "Ready to review");
  if (ss.end === "stopped") return out("st-idle", STATE_WORD["st-idle"], "stopped by you");
  // Honest end states: an end the agent never reported is not "your turn".
  if (ss.end === "unconfirmed") return out("st-idle", STATE_WORD["st-idle"], "can't confirm it finished");
  if (ss.uncommitted) {
    const n = ss.uncommitted.files;
    return out("st-idle", STATE_WORD["st-idle"], n + " uncommitted file" + (n === 1 ? "" : "s"));
  }
  return out("st-idle", STATE_WORD["st-idle"], "your turn");
}

/** The row's aria label: "api-auth, asks you: wants to run uv add redis,
 * Claude Code" (SPEC §5.2). */
export function rowAria(name: string, s: Pick<RowStatus, "word" | "detail">, agent: string): string {
  return [name, lower(s.word) + (s.detail ? ": " + s.detail : ""), agent].filter(Boolean).join(", ");
}
