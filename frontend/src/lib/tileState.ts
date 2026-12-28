/** What a grid tile's status line says (SPEC §5.3, §5.4): one state icon and
 * one plain sentence about what is happening, never tinted, with no age or
 * running time after it.
 *
 *   state                          icon         word               sentence (example)
 *   working                        st-working   Working            "Writing tests for the reset token"
 *   asks you (permission)          st-asks      Asks you           "Wants to run: uv add redis"
 *   asks you (question / choice)   st-asks      Asks you           "Which database should it use? (3 options)"
 *   ready to review                st-review    Review it          "Done. Look over its work" (needs you: the compact review card)
 *   paused at your stop            st-paused    Paused             "Paused before Push, as you asked"
 *   waits for you at a stop        st-asks      Asks you           "Waiting for you at Look over the guide"
 *   failed                         st-failed    Failed             "Failed: npm test, 2 of 43 tests"
 *   agent closed                   st-offline   Agent closed       "The agent closed after a crash. Your work is kept."
 *   queued in the launch gate      st-waiting   Waits its turn · 2 ahead   (the same: lib/waitWhy waitChip)
 *   at its limit, waiting          st-waiting   Waits · 3:40 pm    "Waits for Personal to reset at 3:40 pm"
 *   asleep                         st-waiting   Asleep             "Asleep. Wakes on your next message"
 *   idle                           st-idle      Idle               "Idle. Ready for your next message"
 *   landed                         st-landed    Landed             "Landed: PR #312 merged"
 *
 * The word is the icon's tooltip and screen-reader label; the sentence is
 * the line. What MindFlock itself is doing to the session (pushing, opening
 * the PR, its setup commands waiting for your approval) is the sentence
 * while it lasts: it outranks the agent's own words, never a state that
 * needs you. Right after Dispatch or the work box sends something, the line
 * says "You sent: <first words>" until the agent replies (`noteSent`).
 *
 * `needsYou` marks the states whose sentence the compact decision card
 * replaces (PaneDecision, T-038). `body` names the special bodies drawn in
 * place of the terminal with ui/Empty (Agent closed, Moving…, Asleep).
 *
 * Pure, apart from the small "You sent" memory. */

import type { Instance } from "../api/types";
import { STATE_WORD, type StateIconName } from "../icons/names";
import { haltedWhy } from "./flights";
import { HELD_WORKER_LABEL, SIGN_IN_LABEL, type SessionState } from "./sessionState";
import { agentName } from "./agentNames";
import { shipOutcomeOf } from "./shipOutcome";
import { liveStep } from "./stage";
import { STATE_WORDS, askWordKey } from "./stateWords";
import { stateWord, waitWord } from "../words";

const IDLE = stateWord("idle");

/** An idle tile's line: the state's word, then what it waits for. */
export const IDLE_LINE = IDLE + ". Ready for your next message";

export type TileBody = "closed" | "moving" | "asleep";

export interface TileStatus {
  /** The state glyph; it alone carries the colour. */
  icon: StateIconName;
  /** The state's word (SPEC §5.3): the icon's tooltip and label. */
  word: string;
  /** The one plain sentence. */
  sentence: string;
  /** The sentence's tooltip, when there is more to it than the line shows. */
  tip: string;
  /** Stopped until you act: the compact card replaces the sentence. */
  needsYou: boolean;
  /** A special body in place of the terminal, else null. */
  body: TileBody | null;
}

export interface TileStatusOpts {
  /** Epoch ms "now" (tests); default Date.now(). */
  now?: number;
  /** The account the session runs on, by name ("Personal"), for the limit
   * sentence; default the row's `profile_label`. */
  account?: string;
}

// --- "You sent: …" -------------------------------------------------------------

/** How long a send shows before the session's state has caught up with it
 * (the row still reads idle for a poll or two after the click). */
export const SENT_GRACE_MS = 6000;

const sent = new Map<string, { text: string; at: number }>();

/** Dispatch or the work box just sent `text` to `title`: its tile says "You
 * sent: <first words>" until the agent replies. */
export function noteSent(title: string, text: string, now: number = Date.now()): void {
  const t = String(text || "").replace(/\s+/g, " ").trim();
  if (title && t) sent.set(title, { text: t, at: now });
}

/** Forget a send (tests; a closed session). */
export function dropSent(title?: string): void {
  if (title) sent.delete(title);
  else sent.clear();
}

/** The first words of what was sent, while the agent has not replied: the
 * grace after the click, then for as long as the agent works on it. Once
 * the session reads anything but working after the grace, the reply is in
 * and the memory goes. */
export function sentLine(title: string, ss: Pick<SessionState, "state">, now: number = Date.now()): string | null {
  const s = sent.get(title);
  if (!s) return null;
  if (now - s.at < SENT_GRACE_MS) return firstWords(s.text);
  if (ss.state === "working" || ss.state === "starting") return firstWords(s.text);
  sent.delete(title);
  return null;
}

/** The first few words of a send, cut at a word with an ellipsis. */
export function firstWords(text: string, max = 48): string {
  const t = String(text || "").replace(/\s+/g, " ").trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const sp = cut.lastIndexOf(" ");
  return (sp > max / 2 ? cut.slice(0, sp) : cut).replace(/[\s,.;:]+$/, "") + "…";
}

// --- Words ---------------------------------------------------------------------

const cap = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const clean = (s: unknown) =>
  String(s ?? "")
    .replace(/\s+/g, " ")
    .trim();

/** "3:40 pm": the clock as the status line says it. */
export function clockWords(epochS: number): string {
  const d = new Date(epochS * 1000);
  const h = d.getHours();
  const mm = String(d.getMinutes()).padStart(2, "0");
  return (h % 12 || 12) + ":" + mm + (h < 12 ? " am" : " pm");
}

/** What the session is about: its purpose, else the task headline, else its
 * latest prompt, else the task it was made with. */
export function aboutLine(inst: Partial<Instance>): string {
  return (
    clean(inst.purpose) ||
    clean(inst.task_headline) ||
    clean(inst.last_prompt) ||
    clean(String(inst.task || "").split("\n").find((l) => l.trim()))
  );
}

type DialogLike = { question?: unknown; command?: unknown; options?: unknown; kind?: unknown };

function dialogOf(inst: Partial<Instance>): DialogLike | null {
  const d = inst.asking?.dialog;
  return d && typeof d === "object" ? (d as DialogLike) : null;
}

/** A screen read mid-redraw can leave a scrap ("ancel" of "Esc to cancel"):
 * only words that read as a question or a sentence are said. */
const readsAsWords = (t: string) => /\?$/.test(t) || t.split(" ").length >= 3;

/** What a permission prompt wants, in one line: "Wants to run: uv add redis". */
function permissionLine(inst: Partial<Instance>): string {
  const d = dialogOf(inst);
  const cmd = clean(d?.command);
  if (cmd) return "Wants to run: " + cmd;
  return [clean(d?.question), clean(inst.asking?.text)].find(readsAsWords) || "Wants your permission";
}

/** What a question asks, with the number of choices when it offers some. */
function questionLine(inst: Partial<Instance>): string {
  const d = dialogOf(inst);
  const q = [clean(d?.question), clean(inst.asking?.text)].find(readsAsWords) || "";
  const n = Array.isArray(d?.options) ? (d!.options as unknown[]).length : 0;
  if (!q) return "Asks you a question";
  return n > 1 ? q + " (" + n + " options)" : q;
}

/** A PR number out of its URL ("…/pull/312" → "#312"). */
function prNumber(url: string | null | undefined): string {
  const m = /\/pull\/(\d+)/.exec(String(url || ""));
  return m ? "#" + m[1] : "";
}

/** MindFlock's own step on the session (lib/stage liveStep) as a sentence,
 * or null when there is none to say. The PR's plain "PR open" is a stage,
 * not something happening, and stays out. */
function stepLine(inst: Partial<Instance>): { sentence: string; tip: string; blocked: boolean } | null {
  const step = liveStep(inst);
  if (!step || step.tone === "ok") return null;
  const label = clean(step.label);
  if (!label) return null;
  return { sentence: cap(label) + (step.tone === "work" ? "…" : ""), tip: clean(step.title), blocked: step.tone === "blocked" };
}

const make = (
  icon: StateIconName,
  sentence: string,
  o: Partial<Pick<TileStatus, "word" | "tip" | "needsYou" | "body">> = {},
): TileStatus => ({
  icon,
  word: o.word ?? STATE_WORD[icon],
  sentence,
  tip: o.tip ?? "",
  needsYou: !!o.needsYou,
  body: o.body ?? null,
});

// --- The status ----------------------------------------------------------------

/** A tile's status line, read from its row and its derived state (the same
 * `deriveSessionState` the rail reads, so the two never name one session two
 * ways). */
export function tileStatus(inst: Partial<Instance>, ss: SessionState, opts: TileStatusOpts = {}): TileStatus {
  const now = opts.now ?? Date.now();
  const title = inst.title || "";
  const fl = inst.flight;
  const stop = clean(fl?.step?.title);

  // Mid-move: the folder travels; nothing to do here until it lands.
  if ((inst as { moving?: boolean }).moving)
    return make("st-waiting", "Moving the session…", { word: "Moving", tip: ss.hint || "", body: "moving" });
  if (inst.handoff?.receiving) {
    const from = clean(inst.handoff.from) || "another computer";
    return make("st-waiting", "Moving here from " + from + "…", { word: "Moving", body: "moving" });
  }
  if (inst.sleeping)
    return make("st-waiting", "Asleep. Wakes on your next message", { word: "Asleep", tip: ss.hint || "", body: "asleep" });

  // Its agent isn't signed in: it waits for you, never a red "Failed".
  if (ss.block?.why === "signed_out")
    return make("st-asks", SIGN_IN_LABEL + " to " + agentName(ss.block.name), { word: SIGN_IN_LABEL, needsYou: true, tip: ss.hint || "" });
  if (ss.state === "needs_you") {
    switch (ss.reason) {
      case "question":
        return askWordKey(inst) === "permission"
          ? make("st-asks", permissionLine(inst), { needsYou: true, tip: ss.hint })
          : make("st-asks", questionLine(inst), { needsYou: true, tip: ss.hint });
      case "flight_you":
        return make("st-asks", stop ? "Waiting for you at " + stop : "Waiting for you", { needsYou: true, tip: ss.hint });
      case "flight_paused":
        return make("st-paused", stop ? "Paused before " + stop + ", as you asked" : "Paused, as you asked", {
          needsYou: true,
          tip: ss.hint,
        });
      case "flight_halted": {
        const why = clean(fl?.failure?.text) || haltedWhy(stop, fl?.reason) || clean(fl?.step?.note);
        return make("st-failed", why ? "Failed: " + why.replace(/^failed:\s*/i, "") : stop ? "Failed at " + stop : "The route stopped on a failure", {
          needsYou: true,
          tip: ss.hint,
        });
      }
      case "verify_confirm":
        return make("st-review", "Check its work: " + (clean(ss.label) || "confirm it is verified"), { needsYou: true, tip: ss.hint });
      default: {
        // Pre-commit, checks, setup or a verify that failed or is blocked.
        const step = stepLine(inst);
        const words = step?.blocked ? step.sentence : clean(ss.label);
        return make("st-failed", words ? "Failed: " + words.replace(/^failed:\s*/i, "") : "Failed", {
          needsYou: true,
          tip: step?.tip || ss.hint || "",
        });
      }
    }
  }

  if (ss.state === "offline") {
    if (ss.label === STATE_WORDS.couldnt_start.label || ss.startFailed)
      return make("st-offline", "Couldn't start. Your work is kept.", { word: ss.label, tip: ss.hint || "", body: "closed" });
    return make("st-offline", "The agent closed after a crash. Your work is kept.", { tip: ss.hint || "", body: "closed" });
  }

  if (ss.state === "limit") {
    const at = ss.resumeAt ? clockWords(ss.resumeAt) : "";
    const who = clean(opts.account ?? inst.profile_label);
    const named = who && who.toLowerCase() !== "default" ? who : "its usage limit";
    return make("st-waiting", at ? "Waits for " + named + " to reset at " + at : "Waits for " + named + " to reset", {
      word: at ? "Waits · " + at : "Waits",
      tip: ss.hint || "",
    });
  }

  const you = title ? sentLine(title, ss, now) : null;

  if (ss.state === "starting") {
    // The gate's chip is the word AND the line: one wording for one state
    // on the rail, the tile, the Canvas and the phone (judge D7).
    if (ss.waiting) {
      const word = ss.label || waitWord("memory");
      return make("st-waiting", word, { word, tip: ss.hint || "" });
    }
    if (ss.label === STATE_WORDS.trying_again.label)
      return make("st-waiting", "Couldn't start yet. Trying again", { word: ss.label, tip: ss.hint || "" });
    if (ss.label === HELD_WORKER_LABEL) return make("st-waiting", HELD_WORKER_LABEL, { word: HELD_WORKER_LABEL, tip: ss.hint || "" });
    if (you) return make("st-working", "You sent: " + you, { tip: ss.hint || "" });
    const step = stepLine(inst);
    return make("st-working", step?.sentence || "Starting the agent…", { tip: step?.tip || ss.hint || "" });
  }

  if (ss.state === "working") {
    if (you) return make("st-working", "You sent: " + you, { tip: aboutLine(inst) });
    const step = stepLine(inst);
    if (step) return make("st-working", step.sentence, { tip: step.tip });
    const about = aboutLine(inst);
    return make("st-working", about || "Working", { tip: about.length > 60 ? about : "" });
  }

  // Idle: your turn, unless MindFlock is busy with it or something landed.
  if (you) return make("st-working", "You sent: " + you, { tip: aboutLine(inst) });
  // What came of its last ship, until its next change of state (judge 8,
  // finding 4): "Pushed · PR not opened: <why>" waits on you (its card has
  // Try again); "PR #12 opened" says what was done.
  const shipped = inst.pr_merged ? null : shipOutcomeOf(inst);
  if (shipped)
    return shipped.ok
      ? make("st-idle", shipped.line, { word: stateWord("idle"), tip: shipped.tip })
      : make("st-review", shipped.line, { needsYou: true, tip: shipped.tip });
  const step = stepLine(inst);
  if (step) return make(step.blocked ? "st-failed" : "st-working", step.sentence, { tip: step.tip, word: step.blocked ? "Failed" : undefined });
  if (inst.pr_merged) {
    const n = prNumber(inst.pr_url);
    return make("st-landed", n ? "Landed: PR " + n + " merged" : "Landed: its pull request is merged");
  }
  // Ready to review: the compact review card takes the line, with its two
  // answers in the big card's words (SPEC §6.7, judge 7 daily 3); the line
  // stays while the card is not built yet.
  if (ss.readyToCheck) return make("st-review", "Done. Look over its work", { tip: aboutLine(inst), needsYou: true });
  // Idle says the state's own word first, as the rail, the Canvas and the
  // legend do (judge N9: "Done. Your turn" against "Idle"; SPEC §17.4
  // retires "Your turn").
  if (ss.end === "stopped") return make("st-idle", IDLE + ". You stopped it", { tip: ss.hint || "" });
  if (ss.end === "unconfirmed") return make("st-idle", IDLE + ". It stopped without saying it finished", { tip: ss.hint || "" });
  if (ss.uncommitted) {
    const n = ss.uncommitted.files;
    return make("st-idle", IDLE + ", with " + n + (n === 1 ? " file" : " files") + " not committed", { tip: ss.hint || "" });
  }
  if (fl?.state === "paused") return make("st-paused", stop ? "Route paused at " + stop : "Route paused", { word: "Paused", tip: ss.hint || "" });
  return make("st-idle", IDLE_LINE, { tip: aboutLine(inst) });
}

/** A route parked on you (waiting for you, failed) or paused: its strip
 * still holds the way on until the compact card does (T-038). */
export function routeParked(f: { state?: string } | null | undefined): boolean {
  return !!f && (f.state === "waiting_you" || f.state === "halted" || f.state === "paused");
}
