/** The words on a Needs you card's buttons: ONE string table (SPEC §6.2,
 * docs/vocabulary.md "Card buttons: three word sets").
 *
 * Three sets, Plain · Friendly · Casual; Friendly is the default (OD-44) and
 * Settings › General › Card buttons switches it (the registry's
 * `browser.card_words`, kept in this browser's localStorage `mf-card-words`).
 *
 * Rules the table keeps:
 *  - Only the button WORDS change with the set. The effect line under each
 *    button is plain in every set and is not in this table (lib/cardFace
 *    writes it from what the press really does).
 *  - A No that opens the note form ends in "…" in every set.
 *  - The review Yes is the set's word, a colon and how far the work goes:
 *    "Looks great: commit, push, open PR". When nothing ships it marks the
 *    work reviewed and drops its shipping word (OD-52): "Looks great: mark
 *    it reviewed", Casual "Nice: mark it reviewed".
 *  - Kinds outside the set table keep one wording in every set
 *    (`ONE_WORDING`); the extras that are not decisions have one wording too
 *    (`EXTRA_WORDS`).
 *
 * The server keeps the same table for `GET /api/decisions`
 * (backend/web/core/decisions.py `BUTTON_WORDS`, `REVIEW_NOTHING_SHIPS`,
 * `FAR_WORDS`); tests/unit/test_button_words_parity.py holds the two equal. */

/** The three word sets. */
export type WordSet = "plain" | "friendly" | "casual";
export const WORD_SETS: readonly WordSet[] = ["plain", "friendly", "casual"];
/** The set a new install shows (OD-44). */
export const DEFAULT_WORD_SET: WordSet = "friendly";

/** [Yes, No]. */
export type Pair = readonly [yes: string, no: string];

/** The kinds whose two buttons change with the set (the server's kind ids). */
export type WordKind = "review" | "permission" | "failed_stop" | "paused" | "stop" | "plan" | "scheduled_failure" | "finish_line";

/** kind → set → [Yes, No] (SPEC §6.2). */
export const BUTTON_WORDS: Readonly<Record<WordKind, Readonly<Record<WordSet, Pair>>>> = {
  review: {
    plain: ["Looks good", "Send back…"],
    friendly: ["Looks great", "Not quite…"],
    casual: ["Ship it", "Nah, fix it…"],
  },
  permission: {
    plain: ["Allow once", "Don't allow…"],
    friendly: ["Sure, just this once", "No thanks…"],
    casual: ["Sure, once", "Nah…"],
  },
  failed_stop: {
    plain: ["Let the agent fix it", "Stop the route…"],
    friendly: ["Please fix it", "Stop here…"],
    casual: ["Intern, please fix", "Stop, I'll look…"],
  },
  paused: {
    plain: ["Carry on", "Hold it…"],
    friendly: ["Carry on", "Wait a bit…"],
    casual: ["Carry on", "Hold up…"],
  },
  stop: {
    plain: ["Done", "Not right…"],
    friendly: ["All good", "Not quite…"],
    casual: ["Nice", "Nah, redo it…"],
  },
  plan: {
    plain: ["Go", "Change the plan…"],
    friendly: ["Sounds good", "Let's change it…"],
    casual: ["Go for it", "Nah, re-plan…"],
  },
  scheduled_failure: {
    plain: ["Run it again", "Leave it"],
    friendly: ["Try again", "Leave it"],
    casual: ["Run it again", "Leave it"],
  },
  finish_line: {
    plain: ["Agree", "Change it…"],
    friendly: ["Sounds good", "Let's change it…"],
    casual: ["Yep, that's it", "Nah, change it…"],
  },
};

/** The review Yes word when nothing ships: no "ship it" (OD-52). */
export const REVIEW_NOTHING_SHIPS: Readonly<Record<WordSet, string>> = {
  plain: "Looks good",
  friendly: "Looks great",
  casual: "Nice",
};

/** How far a review's Yes carries the work (SPEC §6.1.1), after the colon.
 * "" = nothing ships: it marks the work reviewed. */
export const FAR_WORDS: Readonly<Record<string, string>> = {
  "": "mark it reviewed",
  commit: "commit",
  push: "commit, push",
  pr: "commit, push, open PR",
  merge: "commit, push, open PR, merge when green",
};

/** The review Yes put in front of the colon when a check failed and the
 * press would still ship (SPEC §6.1.1). */
export const DO_IT_ANYWAY = "Do it anyway";

/** Kinds outside the set table: one wording in every set (SPEC §6.2's full
 * table, Friendly column). `yes` / `no` absent = the kind has no fixed word
 * there (its label names the act, or it has no such button). */
export const ONE_WORDING = {
  question: { yes: "Yes", no: "No…" },
  verify: { yes: "Verified", no: "Not verified…" },
  ship: { no: "Not yet…" },
  ready_for_pr: { yes: "Open the PR", no: "Not yet…" },
  team: { no: "Not this…" },
  agent_closed: { yes: "Restart it", no: "Leave it closed" },
  approval: { no: "Not needed…" },
  followup: { yes: "It worked", no: "Didn't work…" },
} as const;

/** The buttons that are not the decision: one wording in every set. */
export const EXTRA_WORDS = {
  /** A failed stop, run again as it is (R). */
  runAgain: "Run it again",
  skipStop: "Skip this stop",
  /** Words to the agent, from a card's ⋯ (0.24's "Steer"). */
  tellIt: "Tell it something…",
  allowAlways: "Allow always",
  openSession: "Open the session",
  openDiff: "Open the diff",
  agentReview: "Have an agent review it",
} as const;

/** [Yes, No] of `kind` in `set` (an unknown set reads as the default). */
export function buttonWords(kind: WordKind, set: WordSet = DEFAULT_WORD_SET): Pair {
  const sets = BUTTON_WORDS[kind];
  return sets[set] || sets[DEFAULT_WORD_SET];
}

/** The review Yes: "Looks great: commit, push, open PR", "Looks great: mark
 * it reviewed" when nothing ships (OD-52), "Do it anyway: …" when a check
 * failed and it ships. `far` is how far it carries ("", "commit", "push",
 * "pr", "merge"; anything else reads as ""). */
export function reviewYes(set: WordSet, far: string, failedCheck = false): string {
  const how = far in FAR_WORDS ? far : "";
  const word = how ? (failedCheck ? DO_IT_ANYWAY : buttonWords("review", set)[0]) : REVIEW_NOTHING_SHIPS[set] || REVIEW_NOTHING_SHIPS[DEFAULT_WORD_SET];
  return word + ": " + FAR_WORDS[how];
}

/** What each set is called in Settings, with its review buttons as the
 * example. */
export const WORD_SET_LABELS: Readonly<Record<WordSet, string>> = {
  plain: "Plain (Looks good / Send back…)",
  friendly: "Friendly (Looks great / Not quite…)",
  casual: "Casual (Ship it / Nah, fix it…)",
};

// --- Which set this browser uses -----------------------------------------------

/** The registry's `browser.card_words` storage key (settings_schema.py). */
export const WORDS_KEY = "mf-card-words";

/** The set this browser uses (Friendly when unset or unknown). */
export function cardWordSet(): WordSet {
  try {
    const v = localStorage.getItem(WORDS_KEY);
    return v === "plain" || v === "casual" || v === "friendly" ? v : DEFAULT_WORD_SET;
  } catch {
    return DEFAULT_WORD_SET;
  }
}

const wordListeners = new Set<() => void>();

/** Switch the set here; every card re-words itself at once. */
export function setCardWordSet(set: WordSet): void {
  try {
    localStorage.setItem(WORDS_KEY, set);
  } catch {
    /* private mode: the default stays */
  }
  for (const fn of [...wordListeners]) fn();
}

/** The hand-it-to-the-agent button of a stop that failed, wherever it is
 * drawn (the stop's dialog, its strip, its menu, the Verify card, the bell):
 * the failed-stop card's own Yes in this browser's set ("Please fix it"),
 * so they all say one thing (judge 3, point 8: the stop dialog said "Ask
 * agent to fix" next to a card's "Please fix it"). */
export function askFix(): string {
  return buttonWords("failed_stop", cardWordSet())[0];
}

/** Told when the set changes here (Settings › General › Card buttons). */
export function subscribeCardWords(fn: () => void): () => void {
  wordListeners.add(fn);
  return () => void wordListeners.delete(fn);
}
