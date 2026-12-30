/** Needs you — what a card SAYS (the pure half of the one card shape).
 *
 * lib/decisions builds each card's data and its operations; this turns one
 * into the face a person reads, the same on the desktop stack, the compact
 * card on a session and the phone:
 *
 *   the headline     what happened or what it asks, once, in plain words
 *   look at          the one thing to look at (the command, the first step)
 *   No  /  Yes       exactly two buttons — No at the left, an outline; Yes
 *                    at the right, the only filled one — each with a line
 *                    under it that says what pressing it will do
 *   choice rows      a question with several answers shows them as rows
 *                    with keys 1–n, the first filled, instead of Yes / No
 *   more             every further answer ("Yes, and don't ask again", a
 *                    typed reply, Skip this stop), in the ⋯ menu — never
 *                    only a key
 *
 * Rules the words follow:
 *  - A No that sends work back to an agent ends in "…" and opens the note
 *    form; nothing is sent without words.
 *  - "Reject" is not a button. Each No says what it does: "No thanks…"
 *    answers the prompt No, "Not quite…" sends work back, "Skip this stop"
 *    skips, "Leave it" takes a failed run off the list.
 *  - Anything that commits, pushes, opens a pull request or merges says so
 *    in its button, and a merge asks once more before it goes.
 *  - No PLAIN KEY sends work out. Whether a Yes sends work out of this
 *    computer (`outward`) or takes a click only (`careful`) is the server's
 *    word (lib/outwardKeys, `GET /api/decisions` `yes.outward/careful`):
 *    plain Y on its card does nothing but say why; on a clean card (not
 *    careful, no failed check) Shift+Y presses it and the button shows ⇧Y;
 *    otherwise the button shows "no key" and takes a click (OD-99). Before
 *    this, Y meant "mark checked" on most finished cards and "commit and
 *    push" on one, and a run of Ys pushed. With no server card to go by (an
 *    older server, a card only the web has), a button whose label commits,
 *    pushes, opens a pull request, merges, publishes or deletes is read as
 *    outward, so nothing gets a key it did not have.
 *  - The line under a button is plain in every word set. */

import { normAnswer, type AnswerModel } from "./answerBlock";
import { questionChips, reviewEffect, TROUBLE_KINDS, type DecisionCard, type DecisionExtra, type DecisionKind, type DecisionOp } from "./decisions";
import { UNREAD_DONE, UNREAD_FIX, UNREAD_RETRY } from "./stopAsks";
import { buttonWords, reviewYes, EXTRA_WORDS, ONE_WORDING, type Pair, type WordKind, type WordSet } from "./buttonWords";
import { agentCheckButton, CANVAS_BUTTON, canvasFits, EXTRA_TONE, extraFace, extraOpButton, noteFills } from "../components/decisions/kinds/extra";
import { CAREFUL_LINE, OUTWARD_LINE, type ServerKeys } from "./outwardKeys";
import type { ProjectLine, ProjectOffer, ServerReview } from "./oneList";
import { projectOf } from "../components/decisions/kinds/served";
import { planFace } from "./planPrompt";
import { alwaysWords, isTrustPrompt, trustWords } from "./promptTruth";

// --- The words -------------------------------------------------------------------

// The button words live in ONE string table, lib/buttonWords (SPEC §6.2):
// re-exported here so the surfaces that read them from this face keep one
// import. CARD_WORDS is that same table, not a copy.
export {
  BUTTON_WORDS as CARD_WORDS,
  WORD_SETS,
  WORD_SET_LABELS,
  cardWordSet,
  setCardWordSet,
  subscribeCardWords,
  type WordSet,
} from "./buttonWords";

/** The permission No's effect line (SPEC §6.2): one sentence on the card,
 * the rail's strip, the ask pop-up and the phone (mobile.js askPairWords). */
/** A failed stop's "Edit the stop…": its dialog with its settings open. */
export const EDIT_STOP: FaceButton = { label: "Edit the stop…", effect: "Opens this stop's settings. Save, then Run it again", key: "", run: { do: "stop", edit: true } };

export const PERMISSION_NO_DOES = "Answers No and tells it why";

/** The keys a card answers to, for the view's ? help: the head of the stack
 * carries no legend, and each button shows its own key. */
export const DECK_KEYS_HELP =
  "Keys: Y yes · ⇧Y yes when it sends work out of this computer · N no, with your why · 1–9 pick an answer on a question · S tell it something, without deciding · J not now · K back · E details · O open the session · D open the diff · R run a failed stop again · Z take back Not now, Leave it, or a Looks good that shipped nothing. An answer an agent already has can't be taken back: tell it something (S). A Yes that sends work out of this computer (a push, a pull request) needs Shift+Y, so a stray Y never sends it. When the button says “no key”, click it.";

// --- The face --------------------------------------------------------------------

/** What a button does, as a command the surface carries out. */
export type FaceRun =
  /** The card's own approve / reject operation. */
  | { do: "approve" }
  | { do: "reject" }
  /** The card's words operation, with these fixed words. */
  | { do: "say"; text: string }
  /** Press the prompt's own option `key`. */
  | { do: "pick"; key: string }
  /** Open the session, its diff, or the prompt's own pop-up. */
  | { do: "open" }
  | { do: "diff" }
  | { do: "popup" }
  /** A Verify card: open its checks. */
  | { do: "verify_open" }
  /** End the route at this stop. */
  | { do: "end_route" }
  /** A failed route stop's own dialog, on its session's Route tab: its
   * output, or (`edit`) its settings unfolded (lib/stopOpen). The card opens
   * it itself; no host carries it out. */
  | { do: "stop"; edit: boolean }
  /** A run a schedule started: Incoming › Scheduled, on its row (`key`: the
   * run's key, lib/unattended). */
  | { do: "scheduled"; key: string }
  /** A route stop's own op: count it as passed (done), the agent fixes it
   * and it runs again (fix), run it again as it is (retry), skip it. */
  | { do: "route"; verb: Extract<DecisionOp, { op: "flight" }>["verb"] }
  /** One of the card's other operations (a budget's 4-hour raise, the
   * helper memory card's Allow it): decided like its Yes. */
  | { do: "op"; op: DecisionOp }
  /** Open Routes › Canvas at the card's session. */
  | { do: "canvas" };

/** The note form a button opens instead of acting. */
export interface FaceNote {
  /** The line over the box. */
  ask: string;
  /** The send button's words. */
  send: string;
  /** Goes in front of the typed words ("No. "). */
  prefix?: string;
  /** After the words went: also end the route (Stop here…). */
  then?: "end_route";
  /** Suggested replies: one tap puts the words in the box (Q6). */
  fills?: string[];
}

export interface FaceButton {
  label: string;
  /** What pressing it will do, in plain words. */
  effect: string;
  /** The key shown on it ("" = none). */
  key: string;
  run: FaceRun;
  /** Opens the note form; `run` then goes with the typed words. */
  note?: FaceNote;
  /** Asks once more first: the question and the word of the button that
   * goes ahead. */
  confirm?: { ask: string; go: string };
  /** Why it can't be pressed ("" / undefined = it can). */
  off?: string;
  /** It sends work out of this computer (the server's `yes.outward`): plain
   * Y never presses it; Shift+Y does unless it is `careful`. */
  outward?: boolean;
  /** No key at all, only a click: the server marked it careful, or it is an
   * outward Yes on a card whose own check failed. */
  careful?: boolean;
  /** No key presses it until the card was read (lib/approvalRead): a card
   * about code MindFlock held back. A click always does. */
  readFirst?: boolean;
}

/** One answer of a choice card. */
export interface FaceRow {
  key: string;
  label: string;
  desc: string;
  run: FaceRun;
}

/** The label before a look-at line: "It wants to run:" for a command, "The
 * file:" for a file, else none — the text says what it is (a newcomer read
 * "Look at:" as an order with no object). core/decisions.py LOOK_LABELS and
 * mobile-stack.js lookLabel say the same. */
export function lookLabel(look: { code?: boolean; file?: boolean; kind?: string } | null | undefined): string {
  if (!look) return "";
  if (look.code || look.kind === "command") return "It wants to run:";
  if (look.file || look.kind === "file") return "The file:";
  return "";
}

/** A look-at line as one string: its label, then its text. */
export function lookLine(look: { text: string; code?: boolean; file?: boolean; kind?: string } | null | undefined): string {
  if (!look || !look.text) return "";
  const l = lookLabel(look);
  return l ? l + " " + look.text : look.text;
}

export type FaceTone = "attention" | "failed" | "done";

export interface CardFace {
  headline: string;
  /** The one thing to look at ("" = nothing). `code` = it is a command,
   * `file` = a file it wants to change (lookLabel names both). */
  lookAt: { text: string; code: boolean; file?: boolean } | null;
  yes: FaceButton | null;
  no: FaceButton | null;
  /** Quiet buttons beside No / Yes on the full card (a failed stop's Run it
   * again, Skip this stop); in ⋯ on the compact card. */
  quiet: FaceButton[];
  /** A choice card's answers (then `yes` / `no` are null). */
  rows: FaceRow[];
  /** More answers than the rows shown: "More…" opens the pop-up. */
  more: boolean;
  /** Everything else, in the ⋯ menu. */
  extras: FaceButton[];
  /** The other answer, as one line under the two buttons ("Or: billing-export
   * goes first", T-178). */
  alt?: FaceButton | null;
  /** Amber: it waits on you. Red: something failed. Green: finished work. */
  tone: FaceTone;
  /** A card to check, as the server served it (SPEC §6.1.1): what changed,
   * the checks, the overlap and how far its Yes goes (components/decisions
   * ReviewBlock, FarChip). Null: no served card (an older server). */
  review?: ServerReview | null;
  /** The served card's id (the chip's `POST /api/carry/cards/<id>`). */
  servedId?: string;
  /** The card's body: the server's paragraph (backend core.decisions_story),
   * whole, in reading size. "" from an older server: the card reads as
   * before. */
  story?: string;
  /** Where it came from: report · reply · model · facts. */
  storyFrom?: string;
  /** The answer block's model (lib/answerBlock): the served card's, else
   * the copy's own. Drawn instead of the pair and the rows on an ask. */
  answer?: AnswerModel | null;
  /** The project its session serves, first on the card (w150); null none. */
  project?: ProjectLine | null;
  /** What happens if nobody answers, said last ("" an older server's card:
   * no line). */
  ifNoAnswer?: string;
  /** "New project: Invoice export? · Make it · No" on a session's first
   * card. */
  offer?: ProjectOffer | null;
}

/** A project line in words: the name, which point of the finish line it
 * moves ("point 5 of 6: “…”", "proposed point 2 of 4: “…”" while the finish
 * line isn't agreed; "" with no finish line yet) and what waits behind it.
 * Pure. */
export function projectWords(p: ProjectLine): { name: string; point: string; behind: string } {
  const s = p.statement;
  const point = s && s.n && s.of ? (p.proposed ? "proposed " : "") + "point " + s.n + " of " + s.of + (s.text ? ": “" + s.text.trim() + "”" : "") : "";
  return { name: p.name, point, behind: String(p.behind || "").trim() };
}

/** "If you don't answer": the server's sentence, and what waits behind it
 * when that sentence names nothing waiting (the project line is one line;
 * its second sentence is said here, w152). Pure. */
export function ifNoWords(text: string, project: ProjectLine | null | undefined): string {
  const t = String(text || "").trim();
  const behind = String(project?.behind || "").trim();
  if (!t || !behind || /\bwaits? with it\b/i.test(t)) return t;
  return t + " " + behind;
}

/** The server's project line, what happens if nobody answers and its offer
 * (w150): the served card's, else the copy's own. Pure. */
export function servedProject(face: CardFace, card: Pick<DecisionCard, "project" | "ifNoAnswer" | "offer">, server: ServerKeys | null): CardFace {
  const own = server?.served ? projectOf(server.served) : null;
  face.project = own?.project || card.project || null;
  face.ifNoAnswer = own?.ifNoAnswer || card.ifNoAnswer || "";
  face.offer = own ? own.offer || null : card.offer || null;
  return face;
}

/** How many answers a choice card shows as rows before "More…". */
export const ROWS_MAX = 5;

const clean = (label: string) => String(label || "").replace(/\s*\(esc\)\s*$/i, "").trim();
const lastQuestion = (text: string) =>
  (String(text || "")
    .split(/(?<=[.!?])\s+/)
    .filter((x) => x.includes("?"))
    .pop() || "").trim();

/** Does a question in words ask for a yes or a no? ("Should I push?" — not
 * "Which database?", not "Redis or Postgres?".) */
export function asksYesOrNo(text: string): boolean {
  const q = lastQuestion(text);
  if (!q || /\bor\b/i.test(q)) return false;
  return /^(?:so,?\s+|and\s+|ok,?\s+)?(?:should|shall|can|could|would|will|do|does|did|is|are|was|may|have|has|want me to|ready to|ok to|okay to)\b/i.test(q);
}

/** A scheduled run's door to its row (SPEC §6.2: the kind's extra). */
export const SCHEDULED_PLACE = "Open in Incoming › Scheduled";

/** A scheduled run's "What to do" with its "Run it again" said as the
 * button drawn (`yes`), or, with none, where to run it from. Pure; the
 * server's decisions_extra.fix_in_words. */
export function fixInWords(fix: string, yes: string): string {
  return fix.replace(/\bRun it again\b/, yes || "run it again from Incoming › Scheduled");
}

/** A failed stop's "What to do", in the card's own button names: the
 * agent's fix first, then doing it yourself. Pure. */
export function fixWhat(fixWord: string, stop: string): string {
  return fixWord + ": the agent fixes it, then " + stop + " runs again. Or fix it yourself in the session, then " + EXTRA_WORDS.runAgain;
}

/** The card's failure facts as its face draws them: "What to do" says the
 * buttons drawn, by the names they have in this word set (judge 3, D12: it
 * said "fix it, then Run it again" over a "Please fix it"). Pure. */
export function faceFailure(card: DecisionCard, face: CardFace): DecisionCard["failure"] {
  const f = card.failure;
  if (!f) return f;
  const yes = face.yes && face.yes.run.do === "approve" ? face.yes.label : "";
  if (card.kind === "halted" && f.code === "step_failed" && yes) {
    const stop = card.flight?.stepTitle ? "“" + card.flight.stepTitle + "”" : "the stop";
    return { ...f, fix: fixWhat(yes, stop) };
  }
  if (card.kind === "unattended" && f.fix) {
    const op = card.approve.op;
    const run = op && op.op === "wait" && op.key === "run_now" ? yes : "";
    return { ...f, fix: fixInWords(f.fix, run) };
  }
  return f;
}

/** A failed stop's title without its error, when the card shows that error
 * below it (its Look at line or What happened): "“Run the tests” failed:
 * exited 1: FAIL …" → "“Run the tests” failed"; "Scheduled run of “Weekly
 * digest” failed at “Check the links”: exited 1: …" → up to the stop. A title
 * with no error after it is kept. Pure. */
export function errorOnce(headline: string): string {
  const m = /^(.*?\bfailed(?: at “[^”]*”)?): \S/s.exec(headline);
  return m ? m[1] : headline;
}

/** The No of a card that only takes itself off the list. */
const LEAVE_IT = "Leave it";
const OPEN: FaceButton = { label: EXTRA_WORDS.openSession, effect: "Shows its terminal", key: "O", run: { do: "open" } };
const DIFF: FaceButton = { label: EXTRA_WORDS.openDiff, effect: "Shows what it changed", key: "D", run: { do: "diff" } };
const TONE: Readonly<Record<DecisionKind, FaceTone>> = {
  permission: "attention",
  plan_prompt: "attention",
  choice: "attention",
  question: "attention",
  ship: "attention",
  team: "attention",
  route_step: "attention",
  route_paused: "attention",
  halted: "failed",
  plan: "attention",
  ready_to_check: "done",
  ready_for_pr: "done",
  unattended: "failed",
  agent_stopped: "failed",
  usage_limit: "attention",
  checks_failed: "failed",
  verify: "attention",
  ...EXTRA_TONE,
};

/** What a ship button says it does. The word names the act. */
export function shipEffect(label: string): { effect: string; confirm?: FaceButton["confirm"] } {
  const l = label.toLowerCase();
  if (l.includes("merge"))
    return {
      effect: "Merges the pull request. This can't be undone from here",
      confirm: { ask: "Merge it now? A merge can't be undone from here.", go: "Merge" },
    };
  if (l.includes("pr")) return { effect: "Opens a pull request with the title shown" };
  if (l.includes("push")) return { effect: "Pushes the branch to the remote" };
  return { effect: "Commits the work with the message shown" };
}

/** The card's own action as a button (its label and what it says it does):
 * the fallback for a kind with no words of its own, and for a card whose
 * session isn't up (its actions bring it back first, and say so). */
function own(card: DecisionCard, which: "approve" | "reject", key: string): FaceButton | null {
  const a = card[which];
  if (!a.op && !a.opens) return a.why ? { label: a.label, effect: a.why, key, run: { do: which }, off: a.why } : null;
  return { label: a.label, effect: a.why || "", key, run: { do: which } };
}

/** A No that opens the note form and sends the words with the card's words
 * operation. Null when the card can't take words. */
function noteNo(card: DecisionCard, label: string, effect: string, ask: string, note: Partial<FaceNote> = {}): FaceButton | null {
  if (!card.steer.op) return null;
  return { label, effect, key: "N", run: { do: "say", text: "" }, note: { ask, send: "Send", ...note } };
}

const name = (card: DecisionCard) => card.title || "the agent";
/** The words button's label: the card's own ("Start a new session with
 * this…"); 0.24's plain "Steer" reads "Tell it something…". */
const wordsLabel = (card: DecisionCard) => (card.steer.label === "Steer" ? EXTRA_WORDS.tellIt : clean(card.steer.label).replace(/…$/, "") + "…");

/** One of the card's extras (lib/decisions `extras`) as a button. A route
 * stop's op runs as `route`; an extra that can't be pressed is left out. */
function extraButton(x: DecisionExtra): FaceButton | null {
  if (!x.op) return null;
  if (x.op.op !== "flight") return extraOpButton(x);
  return { label: x.label, effect: x.why || "", key: x.key || "", run: { do: "route", verb: x.op.verb } };
}
/** The card's extras as buttons: `full` = only those the full card shows
 * beside No / Yes (`show_on_full`), else only the others. */
function extrasOf(card: DecisionCard, full: boolean): FaceButton[] {
  return (card.extras || [])
    .filter((x) => !!x.show_on_full === full)
    .map(extraButton)
    .filter((b): b is FaceButton => !!b);
}

/** Words that name an act which leaves this machine or can't be taken
 * back. */
const OUTWARD_WORDS = /\b(commit|commits|push|pushes|merge|merges|publish|publishes|delete|deletes|deploy|deploys|release|releases|ship|ships)\b|\bpull request\b|\bPRs?\b/i;
/** Route stops that send work out when they run (flights STEP_KINDS with
 * risk "remote" that act by themselves). */
const OUTWARD_STOPS: ReadonlySet<string> = new Set(["ship", "join", "ticket"]);

/** Does this button's label name an outward act? */
export function outwardWords(label: string): boolean {
  return OUTWARD_WORDS.test(label);
}

/** Would pressing `b` send work out by itself? A button that only opens
 * something (the session, a form — its label ends in "…", or it opens a
 * note box) does not: what it opens is where the act is confirmed. */
export function isOutward(b: FaceButton): boolean {
  if (b.outward) return true;
  if (b.note || /…$/.test(b.label)) return false;
  if (b.run.do !== "approve" && b.run.do !== "reject" && b.run.do !== "route" && b.run.do !== "end_route") return false;
  return outwardWords(b.label);
}

/** Does this Yes act by itself (not one that only opens where the act is
 * confirmed: the session, Your list, a form, a note box)? */
function acts(b: FaceButton, card: DecisionCard): boolean {
  if (card.approve?.opens || b.note || /…$/.test(b.label)) return false;
  return b.run.do === "approve" || b.run.do === "route" || b.run.do === "op" || b.run.do === "end_route";
}

/** The key rule (see the header): the server's flags when it served this
 * card, else the label read as before. An outward or careful button carries
 * no plain key. */
function guardOutward(face: CardFace, card: DecisionCard, keys: ServerKeys | null): CardFace {
  // A served card with no Yes says nothing about this one's Yes.
  const server = keys && !keys.headlineOnly ? keys : null;
  const failed = !!card.prep?.checks?.some((c) => c.result === "fail");
  for (const b of [face.yes, face.no, ...face.quiet, ...face.extras]) {
    if (!b) continue;
    if (b === face.yes && server && acts(b, card)) {
      b.outward = server.outward;
      b.careful = server.careful || (server.outward && failed);
    } else if (server && b.key === "R" && server.outwardOps.includes("run_again")) {
      b.outward = true;
    } else if (isOutward(b)) {
      b.outward = true;
      if (b === face.yes && failed) b.careful = true;
    }
    if (b.outward || b.careful) b.key = "";
  }
  return face;
}

/** What the card says when Y is pressed on a Yes it does not press: plain Y
 * on an outward Yes, any key on a careful one (SPEC §6.3). */
export function outwardKeyLine(b: Pick<FaceButton, "careful"> & { label?: string }): string {
  return b.careful ? CAREFUL_LINE : OUTWARD_LINE;
}

/** The Yes Shift+Y presses: an outward one on a clean card, else null. */
export function shiftYes(face: Pick<CardFace, "yes">): FaceButton | null {
  const y = face.yes;
  return y && y.outward && !y.careful && !y.off ? y : null;
}

/** The face of `card` in word set `set`. `server`: the server's key flags
 * for it (lib/outwardKeys `serverKeysFor`). Pure. */
export function cardFace(card: DecisionCard, set: WordSet = "friendly", server: ServerKeys | null = null): CardFace {
  return servedProject(servedStory(withProduction(withGap(servedEffects(failedOnce(servedHeadline(withServedReview(guardOutward(withExtras(buildFace(card, set), card), card, server), card, server), server), card), server), card, server), card), card, server), card, server);
}

/** The server's paragraph for the card, its body on every reader (backend
 * core.decisions_story): the served card's, else the copy's own. Pure. */
export function servedStory(face: CardFace, card: Pick<DecisionCard, "story" | "storyFrom" | "answer">, server: ServerKeys | null): CardFace {
  face.answer = normAnswer(server?.served?.answer) || card.answer || null;
  const story = String(server?.served?.story || card.story || "").trim();
  if (!story) return face;
  face.story = story;
  face.storyFrom = String(server?.served?.story_from || card.storyFrom || "");
  return face;
}

/** "Where does <project> run once it's merged?" (wave 1.28): none of its
 * three answers sends work out ("Nothing to deploy" only names a deploy),
 * so each keeps its key: Y opens the form, N says nothing to deploy, L is
 * Not now. Its effect lines are its own, never a served Yes's. Pure. */
export function withProduction(face: CardFace, card: DecisionCard): CardFace {
  if (!card.served?.production) return face;
  const plain = (b: FaceButton | null, key: string, effect?: string): FaceButton | null => (b ? { ...b, outward: false, careful: false, key, effect: effect || b.effect } : b);
  face.yes = plain(face.yes, "Y", card.approve.why);
  face.no = plain(face.no, "N", card.reject.why);
  const later = card.extras?.[0]?.label;
  face.extras = face.extras.map((b) => (b.label === later ? (plain(b, "L", card.extras?.[0]?.why) as FaceButton) : b));
  return face;
}

/** The kinds whose Yes the server rewords when the work can't leave this
 * computer (backend decisions: the paused card, the failed stop, the ship
 * you asked to see first). */
const GAP_KINDS: ReadonlySet<string> = new Set(["route_paused", "halted", "ship"]);

/** Work that can't leave this computer (judge 7 daily 2, backend
 * core.remote_gap): the repository has no remote, or nobody is signed in to
 * push. The server's card then says what can be done, and this face says
 * the same and does the same: its Yes is the server's (Skip this stop; Run
 * it again, once signed in; Commit), pressed as the server's own Yes, and
 * the how ("add a remote: git remote add origin …") is the line to look
 * at. "Please fix it", "Carry on: run “Push”" and "pushes it" are gone from
 * it: no agent can add your remote or sign you in. Pure. */
export function withGap(face: CardFace, card: DecisionCard, server: ServerKeys | null): CardFace {
  const sc = server?.served;
  const gap = sc?.gap;
  if (!sc || !gap || !sc.yes || !GAP_KINDS.has(card.kind)) return face;
  const outward = !!sc.yes.outward;
  face.yes = {
    label: sc.yes.label,
    effect: sc.yes.effect,
    key: outward || sc.yes.careful ? "" : "Y",
    run: { do: "op", op: { op: "extra", act: "card", id: sc.id, answer: sc.yes.op || "yes" } as DecisionOp },
    outward,
    careful: !!sc.yes.careful,
  };
  face.lookAt = { text: sc.look_at?.text || gap.how, code: false };
  // The presses the server took off the card (the agent fix, and the Skip or
  // Run it again that is the Yes now) go from the quiet row and ⋯ too.
  const kept = new Set((sc.extras || []).map((x) => x.op));
  const same = (b: FaceButton) =>
    b.run.do === "route" && (b.run.verb === "fix" || (b.run.verb === "retry" && !kept.has("run_again")) || ((b.run.verb === "skip" || b.run.verb === "skip_paused") && !kept.has("skip")));
  face.quiet = face.quiet.filter((b) => !same(b));
  face.extras = face.extras.filter((b) => !same(b));
  return face;
}

/** A failed stop says its error once: under the title (its Look at line or
 * What happened), not also in the title the server served (judge 5 daily 6:
 * "“Run the tests” failed: exited 1: FAIL …" over "exited 1: FAIL …"). */
function failedOnce(face: CardFace, card: DecisionCard): CardFace {
  if (card.kind === "halted" && (card.reason || card.failure)) face.headline = errorOnce(face.headline);
  return face;
}

/** The presses a served card's Yes or No can stand for: the card's own
 * answer, not a door (open the session, the pop-up, the diff, a stop's
 * dialog, a row elsewhere), which says what it opens instead. */
const ANSWERS: ReadonlySet<FaceRun["do"]> = new Set(["approve", "reject", "say", "pick", "op", "route", "end_route"]);

/** One effect line per button (judge 3, D1): when the server served this
 * card, its Yes and No say the server's effect lines — the very lines the
 * phone, the corner card and the bell print — so no two surfaces tell a
 * person two things about one press. The words on the button stay this
 * browser's word set (the effect is plain in every set). A button that is
 * a door (it opens the session, a form, the pop-up), or one that can't be
 * pressed, keeps its own line. Pure. */
export function servedEffects(face: CardFace, server: ServerKeys | null): CardFace {
  const sc = server?.served;
  if (!sc) return face;
  const take = (b: FaceButton | null, said: { effect?: string } | null | undefined): FaceButton | null => {
    const effect = String(said?.effect || "").trim();
    if (!b || !effect || b.off || !ANSWERS.has(b.run.do)) return b;
    // A door ("Open a PR…": a form, where the act is confirmed) is another
    // press than the server's, which acts at once: it keeps its own line.
    if (/…$/.test(b.label) && !b.note) return b;
    return b.effect === effect ? b : { ...b, effect };
  };
  if (!server?.headlineOnly) face.yes = take(face.yes, sc.yes);
  face.no = take(face.no, sc.no);
  return face;
}

/** One headline per card (judge finding 3): the server's card is where it
 * is made (backend core/decisions.py: "what happened, never a generic
 * word" — the agent's summary, the command it wants to run, why a stop
 * failed), and the phone, the bell, the corner card and notifications all
 * print it. So the big card prints it too, whenever the server has served
 * this card; its own words stay only until the list has loaded. */
export function servedHeadline(face: CardFace, server: ServerKeys | null): CardFace {
  const h = String(server?.served?.headline || "").trim();
  if (h) face.headline = h;
  return face;
}

/** A card to check that the server served: its Yes says the server's words
 * and its press sends them back with how far they said (backend core.carry
 * check_seen), so the press never goes further than the button read; the
 * review block and the chip read the same card. A run that stopped half
 * way gets the server's headline and its "Leave it here". */
function withServedReview(face: CardFace, card: DecisionCard, server: ServerKeys | null): CardFace {
  const sc = server?.served;
  const rv = sc?.review;
  if (card.kind !== "ready_to_check" || !sc || !rv || !sc.yes || !face.yes) return face;
  const label = sc.yes.label;
  const effect = sc.yes.effect;
  face.yes = {
    ...face.yes,
    label,
    effect,
    run: { do: "op", op: { op: "verdict", verdict: "looks_good", far: rv.far, words: { label, effect } } },
    outward: !!sc.yes.outward,
    careful: !!sc.yes.careful,
  };
  if (face.yes.outward || face.yes.careful) face.yes.key = "";
  else face.yes.key = "Y";
  if (rv.half) {
    face.headline = sc.headline || face.headline;
    if (sc.no) face.no = { label: sc.no.label, effect: sc.no.effect, key: "N", run: { do: "op", op: { op: "dismiss" } } };
  }
  face.review = rv;
  face.servedId = sc.id;
  return face;
}

/** What every face gets on top of its kind's (T-165): "Show on the canvas"
 * in ⋯ on a route's card, and suggested replies in the No's note form (a
 * question's own answers first). */
function withExtras(face: CardFace, card: DecisionCard): CardFace {
  if (canvasFits(card)) face.extras.push(CANVAS_BUTTON);
  if (face.no?.note) {
    // A question's own answers, but never "Yes" / "No" as a reason for No.
    const chips = card.kind === "question" ? questionChips(card.prep.question || "").filter((c) => !/^(yes|no)$/i.test(c)) : [];
    const fills = noteFills(card.kind, chips);
    if (fills.length) face.no = { ...face.no, note: { ...face.no.note, fills } };
  }
  return face;
}

function buildFace(card: DecisionCard, set: WordSet): CardFace {
  const w = (k: WordKind): Pair => buttonWords(k, set);
  const face: CardFace = {
    headline: card.want,
    lookAt: null,
    yes: null,
    no: null,
    quiet: [],
    rows: [],
    more: false,
    extras: [],
    tone: TONE[card.kind] || "attention",
  };
  const presence = card.presence || "up";
  const words = card.steer.op
    ? { label: wordsLabel(card), effect: card.steer.why || "Your words go to the agent", key: "", run: { do: "say", text: "" } as FaceRun, note: { ask: card.steer.placeholder || "Tell it what to do", send: "Send" } }
    : null;
  const openIf = card.title && presence !== "gone" ? [OPEN] : [];
  const diffIf = card.hasDiff ? [DIFF] : [];

  // Its session isn't up, or the prompt is still being read: the card's own
  // actions, which say what they will do (Restart and send, Reopen, …).
  if (card.loading) {
    face.headline = "Wants your permission";
    face.yes = { label: w("permission")[0], effect: "Reading the prompt…", key: "Y", run: { do: "approve" }, off: "Reading the prompt…" };
    face.no = { label: w("permission")[1], effect: "Reading the prompt…", key: "N", run: { do: "reject" }, off: "Reading the prompt…" };
    face.extras = [...openIf];
    return face;
  }
  // Its session is gone for good. The card says so once (its banner); the
  // buttons are what still makes sense: start a new session with what this
  // one was doing (or the card's own Yes, when that needs no session: a
  // finished piece of work can still be marked checked), or take the card
  // off the list. No diff and no session to open.
  if (presence === "gone") {
    face.yes = own(card, "approve", "Y");
    face.no = card.reject.op ? { label: card.reject.op.op === "dismiss" ? LEAVE_IT : card.reject.label, effect: card.reject.why || "", key: "N", run: { do: "reject" } } : null;
    if (words) face.extras.push({ ...words, note: { ask: card.steer.placeholder || "What should the new session do?", send: "Start it" } });
    return face;
  }
  // The asks 0.24 put elsewhere (T-165): their answers need no agent, so
  // their face is the same whether it is up or not.
  const extra = extraFace(card, face, [...(words ? [words] : []), ...diffIf, ...openIf]);
  if (extra) return extra;
  // (News about the session itself — it stopped, a limit, failing checks, a
  // Verify — keeps its own two buttons whether the agent is up or down. So
  // does a failed stop: its fix brings the agent back first, and ending the
  // route or running the stop again needs no agent.)
  if (presence !== "up" && !TROUBLE_KINDS.includes(card.kind) && card.kind !== "halted") {
    face.yes = own(card, "approve", "Y");
    face.no = noteNo(card, wordsLabel(card), card.steer.why || "Your words go to the agent", card.steer.placeholder || "Tell it what to do") || own(card, "reject", "N");
    // A No that is not words (Skip, Dismiss) stays reachable from ⋯; a
    // words No is the note form already.
    const wordsNo = card.reject.op?.op === "send" || card.reject.op?.op === "revive_send";
    if (face.no && face.no.note && card.reject.op && !wordsNo) face.extras.push({ label: card.reject.label, effect: card.reject.why || "", key: "", run: { do: "reject" } });
    face.extras.push(...diffIf, ...openIf);
    return face;
  }

  switch (card.kind) {
    case "plan_prompt":
      return planFace(card, face, { noteNo: (l, e, a) => noteNo(card, l, e, a), after: [...diffIf, ...openIf], open: openIf[0] || null });
    case "permission": {
      const options = card.prep.options || [];
      if (card.prep.command) face.lookAt = { text: card.prep.command, code: true };
      else if (card.prep.file) face.lookAt = { text: card.prep.file, code: false, file: true };
      if (!card.approve.op) {
        // No plain Yes: its own answers as rows — or nothing parsed, open it.
        if (options.length) return asRows(face, card, options.map((o) => ({ key: o.key, label: clean(o.label), desc: o.desc || "", run: { do: "pick", key: o.key } })), openIf);
        face.yes = { ...OPEN, key: "Y", effect: card.approve.why || OPEN.effect };
        return face;
      }
      const yesKey = card.approve.op.op === "answer" ? card.approve.op.key : "";
      const noKey = card.reject.op && card.reject.op.op === "answer" ? card.reject.op.key : "";
      face.yes = { label: w("permission")[0], effect: card.prep.command ? "Runs this one command" : "Answers Yes, this once", key: "Y", run: { do: "approve" } };
      face.no = noteNo(card, w("permission")[1], PERMISSION_NO_DOES, "Why not? " + name(card) + " reads this and carries on without it.");
      // A folder-trust gate: its Yes lasts, its No may quit the agent
      // (lib/promptTruth: the words say what the option does).
      const yesOpt = options.find((o) => o.key === yesKey);
      const noOpt = options.find((o) => o.key === noKey);
      if (yesOpt && noOpt && isTrustPrompt(card.prep.question || "", yesOpt)) {
        const t = trustWords(yesOpt, noOpt);
        face.yes = { ...face.yes, label: t.yes[0], effect: t.yes[1] };
        face.no = t.quits ? { label: t.no[0], effect: t.no[1], key: "N", run: { do: "reject" } } : noteNo(card, t.no[0], t.no[1], "Why not? " + name(card) + " reads this.");
      }
      // Every other answer the prompt offers, by its own words.
      for (const o of options) {
        if (o.key === yesKey || o.key === noKey) continue;
        // "Allow always" lives only here, in ⋯, never as a third button
        // (OD-11); its effect line keeps what the CLI's own words said.
        face.extras.push({
          label: o.kind === "always" ? alwaysWords(o)[0] : clean(o.label),
          effect: o.kind === "always" ? alwaysWords(o)[1] : o.desc || "Answers with this",
          key: "",
          run: { do: "pick", key: o.key },
        });
      }
      // No "No, with no note": a No that goes to an agent always carries a
      // why (SPEC §6.3; the server refuses one without).
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "choice": {
      const options = card.prep.options || [];
      if (!options.length) {
        // Several questions at once: answered in its own pop-up.
        face.yes = { label: "Answer it…", effect: "Opens its questions, one after the other", key: "Y", run: { do: "popup" } };
      }
      const extras: FaceButton[] = [];
      if (words) extras.push({ ...words, label: clean(card.steer.label) + "…", note: { ask: card.prep.question || "Your answer", send: "Send" } });
      if (card.reject.op) extras.push({ label: "Close the question", effect: "Leaves it without an answer", key: "", run: { do: "reject" } });
      return asRows(face, card, options.map((o) => ({ key: o.key, label: clean(o.label), desc: o.desc || "", run: { do: "pick", key: o.key } })), [...extras, ...openIf]);
    }
    case "question": {
      const q = card.prep.question || "";
      face.headline = lastQuestion(q) || card.want;
      const stop: FaceButton = { label: "Stop asking", effect: "Takes the question off the list. Nothing is sent", key: "", run: { do: "reject" } };
      const chips = questionChips(q);
      const yesNo = asksYesOrNo(q) || (chips.length === 2 && chips[0] === "Yes" && chips[1] === "No");
      if (chips.length >= 2 && !yesNo) {
        const reply = words ? [{ ...words, label: "Type an answer…", note: { ask: face.headline, send: "Send" } }] : [];
        return asRows(face, card, chips.map((c, i) => ({ key: String(i + 1), label: c, desc: "", run: { do: "say", text: c } })), [...reply, stop, ...openIf]);
      }
      if (yesNo) {
        face.yes = { label: "Yes", effect: "Sends “Yes”", key: "Y", run: { do: "say", text: "Yes" } };
        face.no = noteNo(card, "No…", "Sends No and your why", "Why not? " + name(card) + " reads this.", { prefix: "No. " });
        if (words) face.extras.push({ ...words, label: "Type an answer…", note: { ask: face.headline, send: "Send" } });
      } else if (words) {
        // An open question: the answer is words.
        face.yes = { ...words, label: "Reply…", effect: "Your answer goes to " + name(card), key: "Y", note: { ask: face.headline, send: "Send" } };
      }
      face.extras.push(stop, ...openIf);
      return face;
    }
    case "ready_to_check": {
      const step = card.prep.steps?.[0];
      const failed = card.prep.checks?.find((c) => c.result === "fail");
      if (failed) face.lookAt = { text: failed.text.replace(/[.\s]+$/, "") + " — its own check of this failed", code: false };
      else if (step) face.lookAt = { text: step.text + (step.expect ? " " + step.expect : ""), code: false };
      // "Looks great: commit, push, open PR"; "Looks great: mark it
      // reviewed" when nothing ships (OD-52); "Do it anyway: …" when its own
      // check failed and it would still ship.
      face.yes = { label: reviewYes(set, card.ships || "", !!failed), effect: reviewEffect(card.ships || ""), key: "Y", run: { do: "approve" }, outward: !!card.ships };
      face.no = noteNo(card, w("review")[1], "You say why and the agent fixes it", "What's wrong? " + name(card) + " reads this, fixes it, and the card comes back.", { send: "Send back" });
      // Have an agent review it (SPEC §6.2), for a card on this computer.
      if (card.review && !card.device) face.extras.push(agentCheckButton(card.review));
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "route_step": {
      if (card.flight?.unread) {
        // The stop finished but its result could not be read (lib/stopAsks
        // `unread`): what it said, Run it again as the one filled button,
        // Stop the route as the No, and the two other answers quiet.
        const here = !card.device;
        const said = card.flight.said || "";
        if (said) face.lookAt = { text: said, code: false };
        face.yes = { label: UNREAD_RETRY, effect: "Runs the stop again from the start", key: "Y", run: { do: "approve" }, off: card.approve.op ? undefined : card.approve.why };
        face.no = here
          ? {
              label: "Stop the route…",
              effect: "Ends the route here. The work and the branch stay",
              key: "N",
              run: { do: "end_route" },
              note: { ask: "Why stop here? " + name(card) + " reads this. The route ends; the work and the branch stay.", send: "Stop the route", then: "end_route" },
            }
          : null;
        if (card.approve.op) face.quiet.push({ label: UNREAD_DONE, effect: "The route goes on. The stop is recorded as passed by you", key: "", run: { do: "route", verb: "done" } });
        if (card.approve.op && here && said) face.quiet.push({ label: UNREAD_FIX, effect: "The agent gets what it said as findings to fix. That counts as a round", key: "", run: { do: "route", verb: "fix" } });
        face.extras.push(...diffIf, ...openIf);
        return face;
      }
      const verify = !!card.flight?.verify;
      face.yes = { label: verify ? ONE_WORDING.verify.yes : w("stop")[0], effect: verify ? "Marks the stop done. Its checks open if they still need answers" : "Marks this stop done. The route goes on", key: "Y", run: { do: "approve" }, off: card.approve.op ? undefined : card.approve.why };
      face.no = noteNo(card, verify ? ONE_WORDING.verify.no : w("stop")[1], "The agent gets your why and fixes it", "What's wrong? " + name(card) + " reads this and fixes it.");
      face.extras.push(...extrasOf(card, false));
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "route_paused": {
      // The stop it is paused before may push or merge: then Carry on says
      // so, and is a click (no key).
      const out = !!card.approve.op && (OUTWARD_STOPS.has(card.flight?.stepKind || "") || outwardWords(card.flight?.stepTitle || ""));
      const stop = card.flight?.stepTitle ? "“" + card.flight.stepTitle + "”" : "the stop";
      face.yes = {
        label: out ? w("paused")[0] + ": run " + stop : w("paused")[0],
        effect: out ? "Runs " + stop + " now. It sends work out of this machine" : card.approve.why || "The route carries on",
        key: "Y",
        run: { do: "approve" },
        off: card.approve.op ? undefined : card.approve.why,
        outward: out,
      };
      face.no = noteNo(card, w("paused")[1], "Stays paused. The agent gets your why", "What should " + name(card) + " know? The route stays paused.");
      face.extras.push(...extrasOf(card, false));
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "halted": {
      const here = !card.device && !!card.flight;
      // The headline says what happened; the buttons say what can be done.
      face.headline = card.want.replace(/\s+—\s+it needs you to retry or skip$/i, "");
      if (card.reason && !card.failure) face.lookAt = { text: card.reason, code: false };
      // Yes: the agent fixes it, then the stop runs again by itself (the
      // server's op/fix). No: end the route here, with why. Run it again
      // and Skip this stop are quiet buttons on the full card [OD-51].
      const stop = card.flight?.stepTitle ? "“" + card.flight.stepTitle + "”" : "the stop";
      face.yes = card.approve.op ? { label: w("failed_stop")[0], effect: "The agent fixes it, then " + stop + " runs again", key: "Y", run: { do: "approve" } } : null;
      face.no = here && card.reject.op
        ? {
            label: w("failed_stop")[1],
            effect: "Ends the route here. The work and the branch stay",
            key: "N",
            run: { do: "end_route" },
            note: { ask: "Why stop here? " + name(card) + " reads this. The route ends; the work and the branch stay.", send: "Stop the route", then: "end_route" },
          }
        : null;
      face.quiet.push(...extrasOf(card, true));
      if (!face.yes && face.quiet.length) face.yes = { ...face.quiet.shift()!, key: "Y" };
      // Its settings in one press (judge 2, D9: the way there was ⋯ › Show
      // on the canvas › the stop › Its settings).
      if (here && card.title && card.flight?.step_id) face.quiet.push(EDIT_STOP);
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "plan": {
      face.yes = { label: w("plan")[0] + "…", effect: "Opens the plan. You press Go there", key: "Y", run: { do: "open" } };
      face.no = noteNo(card, w("plan")[1], "It re-plans with your note", "What should change? " + name(card) + " re-plans with this.");
      return face;
    }
    case "ship": {
      const label = card.approve.label;
      const said = shipEffect(label);
      if (card.prep.message) face.lookAt = { text: card.prep.message, code: false };
      face.yes = { label, effect: said.effect, key: "Y", run: { do: "approve" }, confirm: said.confirm, off: card.approve.op ? undefined : card.approve.why };
      face.no = noteNo(card, "Not yet…", "Nothing ships. The agent gets your why", "What should change first? " + name(card) + " reads this. Nothing ships.");
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "ready_for_pr": {
      // Its PR step failed: the card says why, and Try again opens the form.
      face.headline = card.prFailed ? card.want : "Its work is pushed. Open a pull request?";
      if (card.prFailed) face.tone = "failed";
      face.yes = card.approve.op
        ? card.prFailed
          ? { label: "Try again…", effect: "Opens the PR form again. You pick the base and confirm", key: "Y", run: { do: "approve" } }
          : { label: "Open a PR…", effect: "Opens the form. You pick the base and confirm", key: "Y", run: { do: "approve" } }
        : own(card, "approve", "Y");
      face.no = noteNo(card, "Not yet…", "The agent gets your why", "What should change first? " + name(card) + " reads this.");
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
    case "unattended": {
      face.yes = card.approve.op
        ? { label: card.approve.label.toLowerCase().includes("run") ? w("scheduled_failure")[0] : card.approve.label, effect: card.approve.why || "Starts it now", key: "Y", run: { do: "approve" } }
        : card.title
          ? { ...OPEN, key: "Y" }
          : own(card, "approve", "Y");
      face.no = card.reject.op ? { label: w("scheduled_failure")[1], effect: "Takes it off the list. Nothing runs", key: "N", run: { do: "reject" } } : null;
      if (words) face.extras.push(words);
      if (card.approve.op) face.extras.push(...openIf);
      if (card.scheduledKey) face.extras.push({ label: SCHEDULED_PLACE, effect: "Shows it with everything else on a timer", key: "", run: { do: "scheduled", key: card.scheduledKey } });
      return face;
    }
    default: {
      // Team rows and the kinds lib/decisions words itself (an agent that
      // stopped, a usage limit, failing checks, Verify): the card's own
      // buttons, which name what they do.
      if (card.chip.tone === "failed") face.tone = "failed";
      if (card.kind !== "team" && card.reason && !card.group) face.lookAt = { text: card.reason, code: false };
      face.yes = own(card, "approve", "Y");
      face.no = card.reject.op
        ? { label: card.reject.op.op === "dismiss" || (card.reject.op.op === "verify" && card.reject.op.act === "dismiss") ? LEAVE_IT : card.reject.label, effect: card.reject.why || "", key: "N", run: { do: "reject" } }
        : noteNo(card, card.kind === "team" ? "Not this…" : wordsLabel(card), card.steer.why || "Your words go to the agent", card.steer.placeholder || "Tell it what to do");
      if (card.reject.op && words) face.extras.push(words);
      face.extras.push(...extrasOf(card, false));
      if (card.verifyOpen && card.approve.op !== card.verifyOpen.op) face.extras.push({ label: card.verifyOpen.label, effect: card.verifyOpen.why || "", key: "", run: { do: "verify_open" } });
      face.extras.push(...diffIf, ...openIf);
      return face;
    }
  }
}

/** A choice face: the answers as rows (at most ROWS_MAX, then More…). */
function asRows(face: CardFace, card: DecisionCard, rows: FaceRow[], extras: FaceButton[]): CardFace {
  face.rows = rows.slice(0, ROWS_MAX);
  face.more = rows.length > ROWS_MAX;
  face.no = null;
  if (rows.length) face.yes = null;
  if (card.prep.question && card.kind === "choice") face.headline = card.prep.question;
  face.extras = extras;
  return face;
}

/** Every button of a face a key can reach, by its key (upper case). */
export function faceKey(face: CardFace, key: string): FaceButton | FaceRow | null {
  const k = key.toUpperCase();
  if (/^[1-9]$/.test(k)) return face.rows.find((r) => r.key === k) || null;
  for (const b of [face.yes, face.no, ...face.quiet, ...face.extras]) if (b && b.key === k) return b;
  return null;
}

/** "6 min ago" — when it asked or finished; the one time on the card. */
export function agoWords(since: number, nowMs: number = Date.now()): string {
  if (!since || !Number.isFinite(since)) return "";
  const s = Math.max(0, Math.round(nowMs / 1000 - since));
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return m + " min ago";
  const h = Math.floor(m / 60);
  if (h < 48) return h + " h ago";
  return Math.floor(h / 24) + " days ago";
}

/** The key hints, one line: only keys this card answers to. */
export function keyHints(face: CardFace): Array<{ key: string; word: string }> {
  const out: Array<{ key: string; word: string }> = [];
  if (face.rows.length) out.push({ key: "1–" + face.rows.length, word: "answer" });
  if (face.yes && face.yes.key === "Y") out.push({ key: "Y", word: face.rows.length ? face.yes.label.toLowerCase() : "yes" });
  else if (shiftYes(face)) out.push({ key: "⇧Y", word: "yes" });
  if (face.no) out.push({ key: "N", word: face.no.note ? "no, say why" : "no" });
  if (face.quiet.some((b) => b.key === "R")) out.push({ key: "R", word: "run it again" });
  out.push({ key: "J", word: "not now" }, { key: "K", word: "back" }, { key: "E", word: "details" }, { key: "O", word: "open" });
  if ([...face.extras, ...face.quiet].some((b) => b.key === "D")) out.push({ key: "D", word: "diff" });
  out.push({ key: "Z", word: "undo" });
  return out;
}
