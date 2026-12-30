/** Needs you — the card on top never changes under the hand (the pure
 * half; components/decisions/DecisionsView applies it).
 *
 * The deck is sorted by urgency on every data change. Without a hold, a new
 * permission prompt from another session took the top spot while a click
 * or a key press was on its way: the answer was correctly pinned, to a
 * prompt the person had not read. Two rules stop that:
 *
 *  1. The card being shown is HELD on top until the person acts on it (or
 *     it leaves by itself). Cards that would sort before it queue behind it
 *     and are announced ("1 new, more urgent"), they never take its place.
 *  2. Whenever the top card does change, for any reason — a decision, Not
 *     now, the server took the card away, a door — a decision made within
 *     TOP_SETTLE_MS is ignored: nobody has read the new card yet. This also
 *     stops a double press from answering the card after the one it was
 *     meant for.
 *  3. When the shown card's session asks something ELSE while it is shown
 *     (a review that turned into a failed Push, one stop's ask into the
 *     next), the card does not turn into the new question: it stays, marked
 *     "This changed: see the new one", and takes no answer until the person
 *     goes to the new one (`changedUnder`). A prompt that was only read
 *     (a permission whose text came in as a choice or a plan: the same ask)
 *     is no change, and follows quietly (`sameAsk`).
 *
 * Every other place that answers (the corner card, a tile's Yes/No, the ask
 * pop-up and its buttons) keeps rule 2 by the same clock: `nextShowing`
 * notes when what it shows became another question, `pressVerdict` says
 * whether a press now may answer, and `signChange` shows a press that was
 * not taken because the question had just changed. */

import type { Dialog } from "../api/types";
import { ANSWER_GUARD_MS, notYet } from "./askGuard";
import { isSelect, selectFinal } from "./askSelect";

/** How long after the top card changed a decision is ignored: the one
 * guard every card that takes a key uses (lib/askGuard). */
export const TOP_SETTLE_MS = ANSWER_GUARD_MS;

/** How long after the top card changed Enter is ignored: longer than Y and N,
 * because Enter also sends the note that answered the card before, and a
 * second press of it must not answer a card nobody has read (judge 7
 * newcomer 2). */
export const ENTER_SETTLE_MS = 1500;

/** What the deck holds on top: the card's key, and its session so the hold
 * can follow a card whose key changed (an older server's prompt, once
 * read). */
export interface Held {
  key: string;
  title: string;
  kind: string;
  /** What it asks, in the card's words (two asks of one kind tell apart). */
  want?: string;
  /** Its prompt was not read yet ("Reading the prompt…"). */
  loading?: boolean;
  /** Its prompt could not be read: it took no answer (AskFace `unread`). */
  unread?: boolean;
  /** Its exact text is what an answer approves (AskFace `exact`). */
  exact?: boolean;
}

/** A card as `sameAsk` compares two of them. */
export interface AskFace {
  key: string;
  title: string;
  kind: string;
  want?: string;
  loading?: boolean;
  /** A prompt MindFlock could not read as data: the card took no answer
   * (its terminal shows live), so its reading later is no change (F2). */
  unread?: boolean;
  /** Its exact text is what an answer approves (a card about code MindFlock
   * held back): another key is another text, whatever the words say. */
  exact?: boolean;
}

/** The kinds one prompt on an agent's screen can be read as (a served copy,
 * kind "ask", included). Which it is shows only once its text is read. */
const PROMPT_KINDS: ReadonlySet<string> = new Set(["permission", "choice", "question", "plan_prompt", "ask"]);

/** An older server's prompt key: `ask:<title>@<dialog id or since>`, with no
 * ask number (`#<seq>`), so a redraw of the same prompt changes it. */
const oldAskKey = (k: string) => k.startsWith("ask:") && !k.includes("#");

/** A prompt key with the server's ask number (`ask:<title>#<seq>`): two of
 * them name two asks, even when they ask the same words. */
const numberedAskKey = (k: string) => k.startsWith("ask:") && k.includes("#");

/** Is `now` the same ask as `was` (the same session's card, perhaps under
 * another key)? Yes when only its reading changed: the same key; a prompt
 * whose text had not come in yet, or that could not be read (it took no
 * answer), read now as any prompt kind; the same card
 * on the server (`ids`: the server card each stands for, stable for the life
 * of an ask); an older server's prompt redrawn; the same kind asking the same
 * words. Anything else is another question (SPEC §6.1: "an answer can never
 * land on a newer question"). Pure. */
/** A card whose exact text is what an answer approves: one marked so, or a
 * served copy of a card about held-back code (its `served.trust`). */
function exactAsk(f: AskFace): boolean {
  return !!f.exact || !!(f as { served?: { trust?: unknown } | null }).served?.trust;
}

export function sameAsk(was: AskFace, now: AskFace, ids: { was?: string; now?: string } = {}): boolean {
  if (was.key === now.key) return true;
  // Held-back code: the card's key names the hash of its text.
  if (exactAsk(was) || exactAsk(now)) return false;
  if (!was.title || was.title !== now.title) return false;
  // Not read yet, or unread (no answer on it): read now as any prompt kind.
  if ((was.loading || was.unread) && PROMPT_KINDS.has(now.kind)) return true;
  if (ids.was && ids.was === ids.now) return true;
  if (was.kind !== now.kind) return false;
  // The server numbered both asks, differently: two asks, whatever they say.
  if (numberedAskKey(was.key) && numberedAskKey(now.key)) return false;
  // An older server's prompt redrawn: the same words, under another id.
  if (oldAskKey(was.key) !== oldAskKey(now.key) && !was.want) return false;
  return (was.want || "") === (now.want || "");
}

/** Where the held card is now in `cards`: its key, the key of the same
 * session's card for the same ask (its key changed: `sameAsk`), or "" when
 * it is gone. */
export function heldKey(
  cards: readonly AskFace[],
  held: Held | null,
  stepping: (title: string) => boolean = () => false,
  sameServed: (c: AskFace) => boolean = () => false
): string {
  if (!held || !held.key) return "";
  if (cards.some((c) => c.key === held.key)) return held.key;
  if (!held.title) return "";
  // `sameServed`: the server's card for it is the held one's (a question in
  // steps keeps one server card from step 1 to its review: core.decisions),
  // also while its next step is still being read (a loading card).
  const same = cards.find((c) => c.title === held.title && (sameAsk(held, c) || nextStep(held, c, stepping) || (STEP_KINDS.has(held.kind) && (STEP_KINDS.has(c.kind) || !!c.loading) && sameServed(c))));
  return same ? same.key : "";
}

/** The kinds a question with steps is read as: its next step is one of them. */
const STEP_KINDS: ReadonlySet<string> = new Set(["question", "choice", "ask"]);

/** Is `now` the next step of the question `was`, which the person is
 * answering here right now (`stepping`: the answer block's flow is between
 * its steps)? The server numbers each step as a new ask; on the card it is
 * the same question going on, shown in place (the owner's first update,
 * item 6). A permission or any other kind of ask is still news. */
function nextStep(was: AskFace, now: AskFace, stepping: (title: string) => boolean): boolean {
  return !!was.title && was.title === now.title && STEP_KINDS.has(was.kind) && STEP_KINDS.has(now.kind) && stepping(was.title);
}

/** The card shown is gone and its session asks something else now: that new
 * card, else null. `shown`: the card on top at the last paint; `acted`: a
 * key the person answered, put off or let go of here (a card that left
 * because of the person is not a change under their hand); `idOf` / `shownId`:
 * the server card each stands for (`sameAsk`). Pure. */
export function changedUnder<T extends AskFace>(
  shown: AskFace | null,
  cards: readonly T[],
  acted: (key: string) => boolean,
  idOf: (c: T) => string = () => "",
  shownId = "",
  stepping: (title: string) => boolean = () => false
): T | null {
  if (!shown || !shown.title || acted(shown.key)) return null;
  if (cards.some((c) => c.key === shown.key)) return null;
  const next = cards.find((c) => c.title === shown.title && !acted(c.key));
  if (!next) return null;
  if (nextStep(shown, next, stepping)) return null;
  return sameAsk(shown, next, { was: shownId, now: idOf(next) }) ? null : next;
}

/** The changed card's line, over it. */
export const CHANGED_HEAD = "This changed: see the new one";
/** The same over a card about code MindFlock held back whose text changed
 * (backend core/decision_kinds CHANGED_WHILE_SHOWN). */
export const CHANGED_EXACT = "This changed while you looked: read it again";
/** Said when a key or a click reached the changed card. */
export const CHANGED_LINE = "This question changed while it was shown, so it takes no answer. Press J or See the new one.";
/** The button that goes to the new card. */
export const SEE_NEW = "See the new one";

/** What one place that answers shows, for the guard (rule 2): the question,
 * the server card it stands for, when it last became ANOTHER question
 * (`sameAsk`: a prompt that was only read is the same one), and whether it
 * replaced one the person had not answered there (`changed`). */
export interface Showing {
  face: AskFace | null;
  id?: string;
  at: number;
  changed: boolean;
}

/** Nothing shown yet. */
export const NOTHING_SHOWN: Showing = { face: null, at: 0, changed: false };

/** `prev` after a paint that shows `face` (null: nothing to answer). The
 * clock starts again only when it is another question, not when the same
 * one was read or redrawn. `acted(key)`: the person answered or put off that
 * card here, so the next one is no change under their hand. Pure. */
export function nextShowing(prev: Showing, face: AskFace | null, o: { now?: number; id?: string; acted?: (key: string) => boolean } = {}): Showing {
  if (!face) return prev.face ? NOTHING_SHOWN : prev;
  if (prev.face && sameAsk(prev.face, face, { was: prev.id, now: o.id })) return { ...prev, face, id: o.id };
  const changed = !!prev.face && !(o.acted && o.acted(prev.face.key));
  return { face, id: o.id, at: o.now ?? Date.now(), changed };
}

/** When the key or click being handled was PRESSED (ms, as `Date.now()`):
 * on a busy machine it is handled later, and by then the guard it was
 * pressed in was over, so an answer to a card nobody had read was taken.
 * Outside an event: now. */
export function pressedAt(ev: { timeStamp: number } | undefined = globalThis.window?.event, now: number = Date.now(), clock: number = performance.now()): number {
  const late = ev && ev.timeStamp > 0 ? clock - ev.timeStamp : 0;
  return late > 0 ? now - late : now;
}

/** Does answering `op` on the prompt `d` leave the question going on: a pick
 * on a step with another step after it (claude's tabs), not the review's
 * Submit or Cancel? Then the card stays: the answer only moves it to its
 * next step (live run 3: the deck ended the card at step 1 and showed the
 * next session's, and a "2" meant for step 2 answered that one). Pure. */
export function stepGoesOn(d: Dialog | null | undefined, op: { op: string; key?: string } | null | undefined): boolean {
  if (!d || !op || op.op !== "answer" || !op.key || !isSelect(d)) return false;
  if (!Array.isArray(d.steps) || d.steps.length < 2) return false;
  return !selectFinal(d, { type: "pick", key: op.key });
}

/** Was a press aimed at the card shown now? Only when the card painted on
 * the screen is that card and was painted before the key went down (`pressed`,
 * {@link pressedAt}): a card that came while the finger went down never takes
 * the press — it is refused, never sent on to another card. Pure. */
export function aimedAt(painted: { key: string; at: number }, shown: string, pressed: number): boolean {
  return !!shown && painted.key === shown && painted.at <= pressed;
}

/** What a press at `now` does: `take` it; `changed` (the question became
 * another one a moment ago: take nothing and say so); `settling` (it just
 * appeared: take nothing, quietly). Pure. */
export type PressVerdict = "take" | "changed" | "settling";
export function pressVerdict(s: Showing, now: number = pressedAt()): PressVerdict {
  if (!s.face) return "settling";
  if (now - s.at >= ANSWER_GUARD_MS) return "take";
  return s.changed ? "changed" : "settling";
}

/** The sign a press gets when it was not taken because the question had
 * just changed. */
export const CHANGED_NOW = "This just changed. Read it, then answer.";
/** How long the sign stays, so it can be read (ms). */
export const CHANGED_SIGN_MS = 1800;

const signTimers = new WeakMap<Element, ReturnType<typeof setTimeout>>();

/** A press on `el` was not taken: its buttons dim for the rest of the guard
 * (lib/askGuard `notYet`), and when the question had just changed the card
 * says so (`[data-changed-now]`, styles/system.css). */
export function signChange(el: Element | null | undefined, s: Showing, now: number = pressedAt()): PressVerdict {
  const v = pressVerdict(s, now);
  if (!el || v === "take") return v;
  notYet(el, s.at, now);
  if (v !== "changed") return v;
  el.setAttribute("data-changed-now", CHANGED_NOW);
  const was = signTimers.get(el);
  if (was) clearTimeout(was);
  signTimers.set(
    el,
    setTimeout(() => {
      el.removeAttribute("data-changed-now");
      signTimers.delete(el);
    }, CHANGED_SIGN_MS),
  );
  return v;
}

/** A prompt on an agent's screen as `sameAsk` compares it: keyed by the
 * server's ask number when it has one, else by its dialog id (an older
 * server: the same words under another id are the same prompt). */
export function dialogFace(title: string, d: Dialog | null | undefined): AskFace | null {
  if (!d) return null;
  const n = (d as { seq?: number }).seq;
  return {
    key: "ask:" + title + (n !== undefined && n !== null ? "#" + n : "@" + (d.id || "")),
    title,
    kind: "permission",
    want: [d.question || "", d.command || ""].join("\n"),
  };
}

/** `deck` with the held card first and the rest in their own order. A hold
 * on a card that is not there changes nothing. */
export function holdTop<T extends { key: string }>(deck: readonly T[], key: string): T[] {
  const at = key ? deck.findIndex((c) => c.key === key) : -1;
  if (at <= 0) return deck.slice();
  return [deck[at], ...deck.slice(0, at), ...deck.slice(at + 1)];
}

/** What `seenAtHold` remembers of a card besides its key: its session and
 * kind. A prompt's key changes once it has been read (an older server), and
 * the same card under its new key is not a new arrival. */
export function sameCard(c: { title?: string; kind?: string }): string {
  return c.title ? "\u0000" + c.title + "\u0000" + (c.kind || "") : "";
}

/** Everything the deck holds now, for `newAhead`: each card's key and its
 * session-and-kind. */
export function seenNow(cards: readonly { key: string; title?: string; kind?: string }[]): Set<string> {
  const seen = new Set<string>();
  for (const c of cards) {
    seen.add(c.key);
    const same = sameCard(c);
    if (same) seen.add(same);
  }
  return seen;
}

/** The cards that arrived since the hold began and would sort BEFORE the
 * held card: they wait behind it. `seen` is what the deck had when the hold
 * began (`seenNow`): a card whose key changed since is not new. */
export function newAhead<T extends { key: string; title?: string; kind?: string }>(natural: readonly T[], key: string, seen: ReadonlySet<string>): T[] {
  const at = key ? natural.findIndex((c) => c.key === key) : -1;
  if (at <= 0) return [];
  return natural.slice(0, at).filter((c) => !seen.has(c.key) && !(sameCard(c) && seen.has(sameCard(c))));
}

/** How long after the view opened its first card may still give way. */
export const OPEN_SETTLE_MS = 1500;

/** May the card on top still give way to a more urgent one? Only a card
 * the deck put there by itself (`autoAt` > 0: when; 0 = the person chose
 * it), and only while nobody can have read it: within TOP_SETTLE_MS of it
 * coming up, or within OPEN_SETTLE_MS of the view opening (the page's data
 * arrives in pieces, and the first piece is not always the most urgent). A
 * decision made in that time is ignored anyway (`tooSoon`), and giving way
 * starts that time again, so no press lands on a card that just came up. */
export function yields(autoAt: number, openedAt: number, now: number = Date.now()): boolean {
  if (autoAt <= 0) return false;
  return now - autoAt < TOP_SETTLE_MS || now - openedAt < OPEN_SETTLE_MS;
}

/** "1 new, more urgent" — the line that announces them without moving
 * the card. "" for none. */
export function newAheadWords(n: number): string {
  if (n <= 0) return "";
  return n === 1 ? "1 new, more urgent. It is next." : n + " new, more urgent. They are next.";
}

/** Is a decision at `now` too soon after the top card changed at
 * `changedAt` (ms; 0 = never changed)? */
export function tooSoon(changedAt: number, now: number = Date.now()): boolean {
  return changedAt > 0 && now - changedAt < TOP_SETTLE_MS;
}

/** The commands the settle window swallows: the ones that decide. Not now
 * (nothing is decided), opening the session, the details or the note form,
 * and Undo are not decisions. */
export function decides(cmd: string): boolean {
  return cmd === "approve" || cmd === "reject" || cmd === "pick" || cmd === "extra";
}

/** Does the note box stay open, with what was typed in it, when the top
 * card goes from `was` to `now`? Yes while it is the same session's card of
 * the same kind and something was typed: a card that refreshed (its prompt
 * was read again, the same question under another key) must never throw
 * typed words away. Another session's card, or an empty box, starts closed. */
export function keepsNote(was: { title?: string; kind?: string } | null, now: { title?: string; kind?: string } | null, typed: string): boolean {
  if (!was || !now || !typed.trim()) return false;
  const a = sameCard(was);
  return !!a && a === sameCard(now);
}

/** Said once when the card under an open note box changed. */
export const NOTE_KEPT = "This card refreshed while you were typing. Your text is kept: check the card still asks what you are answering.";
