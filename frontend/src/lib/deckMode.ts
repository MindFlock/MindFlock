/** How Decisions shows what waits on you — one card at a time, or the list —
 * the person's choice (the head's toggle), remembered in this browser
 * (`mf_decisions_mode`). Pure, so vitest covers it in node.
 *
 *   cards  one card at a time: approve, reject, steer or later (the deck)
 *   list   every item on one screen, most urgent first, each its name, one
 *          chip, one line of what it asks and ONE action (the rest behind its
 *          ⋯); the picked item whole on the right (To-do's old list)
 *
 * To-do's old "One thing at a time" setting (`mf_todo_layout = focus`) was the
 * same wish as the cards: a browser that had it starts on the cards. */

export type DeckMode = "cards" | "list";
export const DECK_MODE_KEY = "mf_decisions_mode";
/** To-do's old layout key: "focus" meant one thing at a time. */
export const OLD_TODO_LAYOUT_KEY = "mf_todo_layout";
/** With no choice made: the list (the unity A/B, UNITY-REPORT.md: it won
 * overall and with programmers and switchers; non-programmers leaned to the
 * cards — one click away in the head, and remembered). */
export const DEFAULT_DECK_MODE: DeckMode = "list";

export function deckMode(kv: Pick<Storage, "getItem"> | null = safeStorage()): DeckMode {
  try {
    const v = kv?.getItem(DECK_MODE_KEY);
    if (v === "cards" || v === "list") return v;
    if (kv?.getItem(OLD_TODO_LAYOUT_KEY) === "focus") return "cards";
    return DEFAULT_DECK_MODE;
  } catch {
    return DEFAULT_DECK_MODE;
  }
}

export function setDeckMode(v: DeckMode, kv: Pick<Storage, "setItem" | "removeItem"> | null = safeStorage()): void {
  try {
    kv?.setItem(DECK_MODE_KEY, v);
    kv?.removeItem(OLD_TODO_LAYOUT_KEY);
  } catch {
    /* storage unavailable: the choice lasts this page */
  }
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
    title: "One card at a time: approve, reject, steer or later (→ ← ↑ ↓) — the session you were on first",
  },
  list: {
    label: "List",
    title: "Everything waiting on one screen, most urgent first: one button a row, the picked one whole on the right",
  },
};
