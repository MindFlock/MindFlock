/** How Decisions shows what waits on you — one card at a time, or the list.
 * Pure, so vitest covers it in node.
 *
 *   cards  one card at a time: approve, reject, steer or later (the deck) —
 *          THE default, for everyone
 *   list   every item on one screen, most urgent first, each its name, one
 *          chip, one line of what it asks and ONE action (the rest behind its
 *          ⋯); the picked item whole on the right
 *
 * Only a press on the head's toggle is a choice, and only a choice is stored
 * (`mf_decisions_mode_pick`). v0.19.0 wrote `mf_decisions_mode` at boot for
 * everyone, "list" for most — a default, not a choice — and the same key on a
 * toggle press, so the two can't be told apart: that key (and To-do's older
 * `mf_todo_layout`) is dropped once at boot and never read, which puts
 * everyone back on the deck once; a toggle press from then on is remembered. */

export type DeckMode = "cards" | "list";
/** The person's choice: written ONLY by a press on the toggle (setDeckMode). */
export const DECK_MODE_KEY = "mf_decisions_mode_pick";
/** v0.19.0's key (a boot default or a choice, indistinguishable) and To-do's
 * older layout key: dropped at boot (dropOldDeckMode), never read. */
export const OLD_DECK_MODE_KEYS = ["mf_decisions_mode", "mf_todo_layout"] as const;
/** With no choice made: one card at a time (the deck). */
export const DEFAULT_DECK_MODE: DeckMode = "cards";

export function deckMode(kv: Pick<Storage, "getItem"> | null = safeStorage()): DeckMode {
  try {
    const v = kv?.getItem(DECK_MODE_KEY);
    return v === "cards" || v === "list" ? v : DEFAULT_DECK_MODE;
  } catch {
    return DEFAULT_DECK_MODE;
  }
}

/** At boot: forget the keys that may hold a default rather than a choice
 * (above). Idempotent; a choice under DECK_MODE_KEY is untouched. */
export function dropOldDeckMode(kv: Pick<Storage, "removeItem"> | null = safeStorage()): void {
  try {
    for (const k of OLD_DECK_MODE_KEYS) kv?.removeItem(k);
  } catch {
    /* storage unavailable: nothing to drop */
  }
}

/** The one-time hint at the mode toggle (first open of Decisions). A new key
 * since the deck became the default again: everyone v0.19.0 put on the List
 * lands on the deck and is told once where the List went. */
export const MODE_HINT_KEY = "mf_decisions_mode_hint2";

export function modeHintSeen(kv: Pick<Storage, "getItem"> | null = safeStorage()): boolean {
  try {
    return !kv || kv.getItem(MODE_HINT_KEY) !== null;
  } catch {
    return true;
  }
}

export function markModeHintSeen(kv: Pick<Storage, "setItem"> | null = safeStorage()): void {
  try {
    kv?.setItem(MODE_HINT_KEY, "1");
  } catch {
    /* storage unavailable: it shows again next load */
  }
}

/** The hint's words, by the mode Decisions opened in. */
export function modeHintWords(mode: DeckMode): string {
  return mode === "list"
    ? "Everything waiting on you, in one list. For one card at a time, switch here."
    : "One card at a time. To see everything on one screen, switch to All at once here.";
}

/** A press on the toggle (Needs you's head, or the lower bar's middle):
 * the person's choice, remembered in this browser and told to whoever
 * listens, so the two toggles and the view stay one. */
export function setDeckMode(v: DeckMode, kv: Pick<Storage, "setItem"> | null = safeStorage()): void {
  try {
    kv?.setItem(DECK_MODE_KEY, v);
  } catch {
    /* storage unavailable: the choice lasts this page */
  }
  for (const l of [...deckModeListeners]) l(v);
}

const deckModeListeners = new Set<(v: DeckMode) => void>();

/** Hear every choice made by setDeckMode; returns the unsubscribe. */
export function subscribeDeckMode(fn: (v: DeckMode) => void): () => void {
  deckModeListeners.add(fn);
  return () => deckModeListeners.delete(fn);
}

function safeStorage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** The toggle's words and what each does (its tooltip). */
export const DECK_MODE_WORDS: Readonly<Record<DeckMode, { label: string; title: string }>> = {
  cards: {
    label: "One at a time",
    title: "One card at a time, with its two answers (Y / N) — the session you were on first",
  },
  list: {
    // SPEC §6.4 and the approved round-8 picture: "One at a time · All at once".
    label: "All at once",
    title: "Everything waiting on one screen, most urgent first: one button a row, the picked one whole on the right",
  },
};
