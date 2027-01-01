/** Where a new session runs: a repo or General, guessed from its prompt.
 *
 * `POST /api/repo-guess {prompt}` (backend/web/core/repo_guess.py) answers
 * with the best place and a few words of why — keyword scoring over what is
 * already on disk (past sessions' tasks, repo names, README words), no model.
 * The New dialog shows it as the pre-selected chip of its "Where" row, next to
 * a General chip; Move to repo… seeds its field with it. Pure helpers here,
 * so the rules are tested without a DOM. */

export interface PlaceGuess {
  kind: "repo" | "general";
  /** The repo root ("" for General). */
  path: string;
  name: string;
  /** A few words: "“mindflock” is named in the prompt", "like “…”". */
  why: string;
  confident?: boolean;
  alternatives?: PlaceGuess[];
}

/** One chip of the dialog's Where row. */
export interface PlaceChip {
  kind: "repo" | "general";
  path: string;
  label: string;
  why: string;
  /** The guess's own pick (the one pre-selected while untouched). */
  guessed: boolean;
}

/** The label a General session goes by everywhere. */
export const GENERAL_LABEL = "General";
/** What General means, on its chip and in its tooltip. */
export const GENERAL_SAYS = "Ask or do anything on this computer";
/** A General session's place where a session's branch goes (its tile head,
 * its ⋯ menu): the branch slot's own question, answered. A bare "General"
 * there read like a branch of that name (whole-day walk). */
export const GENERAL_SLOT = "no repo";
/** Its tooltip: the Where row's words for the same place. */
export const GENERAL_TIP = "General: " + GENERAL_SAYS.toLowerCase() + " — no repo, no branch, a folder of its own";

/** Under this many characters a prompt is not worth guessing from. */
export const GUESS_MIN_CHARS = 8;
/** Typing pause before the guess is asked again (ms). */
export const GUESS_DEBOUNCE_MS = 450;

/** Whether `prompt` is worth a guess yet. */
export function shouldGuess(prompt: string): boolean {
  return prompt.trim().length >= GUESS_MIN_CHARS;
}

function base(path: string): string {
  return path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
}

/** The Where row's chips for a guess: General always first (one click, no
 * folder), then the guessed repo, then up to two alternatives — each repo
 * once. With no guess yet: just General. */
export function placeChips(guess: PlaceGuess | null | undefined, max = 3): PlaceChip[] {
  const chips: PlaceChip[] = [
    {
      kind: "general",
      path: "",
      label: GENERAL_LABEL,
      why: guess?.kind === "general" ? guess.why : GENERAL_SAYS,
      guessed: guess?.kind === "general",
    },
  ];
  if (!guess) return chips;
  const seen = new Set<string>();
  const add = (g: PlaceGuess, guessed: boolean) => {
    if (g.kind !== "repo" || !g.path || seen.has(g.path)) return;
    seen.add(g.path);
    chips.push({ kind: "repo", path: g.path, label: g.name || base(g.path), why: g.why, guessed });
  };
  if (guess.kind === "repo") add(guess, true);
  for (const alt of guess.alternatives || []) {
    if (chips.length > max) break;
    add(alt, false);
  }
  return chips;
}

/** The chip that reads as selected: General when the form says General, else
 * the repo chip whose path is the folder field's. */
export function selectedChip(chips: PlaceChip[], general: boolean, folder: string): PlaceChip | undefined {
  if (general) return chips.find((c) => c.kind === "general");
  const f = folder.replace(/[\\/]+$/, "");
  return chips.find((c) => c.kind === "repo" && c.path.replace(/[\\/]+$/, "") === f);
}

/** Whether the guess may move the form: only while the person has not picked
 * a place themselves (typed or browsed a folder, clicked a chip) — a repo
 * whenever one was found, General only when the guess is sure (a vague task
 * keeps the folder the dialog opened on). */
export function guessMayApply(touched: boolean, guess: PlaceGuess | null | undefined): boolean {
  if (touched || !guess) return false;
  return guess.kind === "general" ? !!guess.confident : !!guess.path;
}
