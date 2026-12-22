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
 *     meant for. */

import { ANSWER_GUARD_MS } from "./askGuard";

/** How long after the top card changed a decision is ignored: the one
 * guard every card that takes a key uses (lib/askGuard). */
export const TOP_SETTLE_MS = ANSWER_GUARD_MS;

/** What the deck holds on top: the card's key, and its session so the hold
 * can follow a card whose key changed (an older server's prompt, once
 * read). */
export interface Held {
  key: string;
  title: string;
  kind: string;
}

/** Where the held card is now in `cards`: its key, the key of the same
 * session's card of the same kind (its key changed), or "" when it is gone. */
export function heldKey(cards: readonly { key: string; title: string; kind: string }[], held: Held | null): string {
  if (!held || !held.key) return "";
  if (cards.some((c) => c.key === held.key)) return held.key;
  if (!held.title) return "";
  const same = cards.find((c) => c.title === held.title && c.kind === held.kind);
  return same ? same.key : "";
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
