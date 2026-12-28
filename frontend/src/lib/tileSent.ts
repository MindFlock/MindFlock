/** "You sent: …" — what a session was just sent from MindFlock (Dispatch, the
 * work box, a session's message box, the selection bar), kept until its
 * agent replies, so its tile can say "You sent: <first words>" and offer
 * **Move it…** (wave 1.28: wrong session, one click).
 *
 * The memory is per tab, by session title: the words as sent and when
 * (epoch ms). `sentEntry` hands both to Move it…, which tells the server
 * when they went (so it can tell an agent still on them from one that
 * already finished with them). */

import type { SessionState } from "./sessionState";

/** How long a send shows before the session's state has caught up with it
 * (the row still reads idle for a poll or two after the click). */
export const SENT_GRACE_MS = 6000;

export interface SentEntry {
  /** The words as sent, spaces folded. */
  text: string;
  /** When (epoch ms). */
  at: number;
}

const sent = new Map<string, SentEntry>();
const listeners = new Set<() => void>();

function changed(): void {
  for (const fn of listeners) fn();
}

/** Called when a send is noted, moved or forgotten (the tile redraws). */
export function onSentChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** `text` was just sent to `title`: its tile says "You sent: <first words>"
 * until the agent replies. */
export function noteSent(title: string, text: string, now: number = Date.now()): void {
  const t = String(text || "").replace(/\s+/g, " ").trim();
  if (title && t) {
    sent.set(title, { text: t, at: now });
    changed();
  }
}

/** Forget a send (tests; a closed session; the words moved elsewhere). */
export function dropSent(title?: string): void {
  if (title) sent.delete(title);
  else sent.clear();
  changed();
}

/** What `title` was last sent, while its tile still says so (else null). */
export function sentEntry(title: string): SentEntry | null {
  return sent.get(title) || null;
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

/** The tile's sentence begins this way while it shows a send. */
export const SENT_PREFIX = "You sent: ";
