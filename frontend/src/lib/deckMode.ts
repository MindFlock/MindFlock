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
 * same wish as the cards: a browser that had it starts on the cards. So does
 * one that used the deck before it had a List (settleDeckMode, once, at boot). */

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

/** Traces the deck (cards only, before List existed) left in this browser: a
 * card dismissed for good, or Decisions as the view the app last showed. */
export const DECK_HISTORY_KEYS = { dismissed: "mf.decisions.dismissed", view: "mf_view" } as const;

/** Once per browser, at boot (before anything sets the view this load):
 * with no choice stored, store one — the cards for a person who used the deck
 * or To-do's one-at-a-time, else the List. Read later, "Decisions is my view"
 * says nothing: everyone opening it on List writes that too. */
export function settleDeckMode(kv: Pick<Storage, "getItem" | "setItem" | "removeItem"> | null = safeStorage()): DeckMode | null {
  try {
    if (!kv) return null;
    const had = kv.getItem(DECK_MODE_KEY);
    if (had === "cards" || had === "list") return had;
    const used =
      kv.getItem(OLD_TODO_LAYOUT_KEY) === "focus" ||
      kv.getItem(DECK_HISTORY_KEYS.dismissed) !== null ||
      kv.getItem(DECK_HISTORY_KEYS.view) === "decisions";
    const mode: DeckMode = used ? "cards" : DEFAULT_DECK_MODE;
    kv.setItem(DECK_MODE_KEY, mode);
    kv.removeItem(OLD_TODO_LAYOUT_KEY);
    return mode;
  } catch {
    return null;
  }
}

/** The one-time hint at the mode toggle (first open of Decisions). */
export const MODE_HINT_KEY = "mf_decisions_mode_hint";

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
    ? "Everything waiting on you, in one list. Prefer one card at a time? Switch here."
    : "One card at a time, as before. To see everything at once, switch to List here.";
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
