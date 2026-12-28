/** Each line of New's box has a project of its own (judge 4 daily, finding
 * 1: a guess from one line's words moved EVERY line to another repository,
 * silently, and stuck for the next New).
 *
 * The rule:
 *   - The folder chip is the person's: a guess from the box's words never
 *     moves it (NewSessionDialog's guess applies only on the form, page 2,
 *     where the Where row shows the guess and its reason).
 *   - Each line is guessed by itself, with the same placement the top box
 *     uses for a new session (POST /api/repo-guess, core/repo_guess). A line
 *     whose guess is another repository says so ON THAT LINE ("Looks like
 *     acme-api"), with a button that puts that line there ("Use acme-api":
 *     it only moves the line, it starts nothing); once picked it reads as the top box says a place ("in
 *     acme-api"), with Undo.
 *   - Several lines start in ONE trip: each picked line goes to POST
 *     /api/instances/batch as `{task, repo_path}`; the rest take the chip's
 *     folder.
 * One line alone: its "Use acme-api" moves the chip (the line is the whole
 * start), which the person did; Enter then starts it there. "Start it in"
 * read as starting at once (judge 7 newcomer 9). */

import { useEffect, useRef, useState } from "react";
import { shouldGuess, type PlaceGuess } from "./placeGuess";

/** A line's own project, picked by the person. */
export type LinePick = { path: string; name: string };

/** The wait after typing before the lines are guessed. */
export const LINE_GUESS_MS = 400;

function same(a: string, b: string): boolean {
  const n = (s: string) => String(s || "").replace(/[\\/]+$/, "");
  return !!a && n(a) === n(b);
}

/** The other repository a line's guess names, or null: only a repository
 * (never General), with a path, that is not the chip's folder. */
export function otherPlace(guess: PlaceGuess | null | undefined, folderPath: string, general: boolean): LinePick | null {
  if (!guess || guess.kind !== "repo" || !guess.path) return null;
  if (!general && same(guess.path, folderPath)) return null;
  return { path: guess.path, name: guess.name || guess.path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || guess.path };
}

/** The words (the top box's "New session · in acme-api" for a place). */
export const looksLike = (name: string) => "Looks like " + name;
export const placeWords = (name: string) => "Use " + name;
export const inPlace = (name: string) => "in " + name;
export const UNDO_PLACE = "Undo";

/** The tasks POST /api/instances/batch gets: a line the person put in a
 * project of its own as `{task, repo_path}`, every other line as itself. */
export function batchTasks(tasks: readonly string[], picks: Readonly<Record<string, LinePick>>): Array<string | { task: string; repo_path: string }> {
  return tasks.map((t) => (picks[t] ? { task: t, repo_path: picks[t].path } : t));
}

/** Each line's guess, by its text (one ask per new line, LINE_GUESS_MS
 * after typing stops; a line asked once is not asked again). `ask` is
 * POST /api/repo-guess. Off: nothing is asked, nothing is kept. */
export function useLineGuesses(lines: readonly string[], on: boolean, ask: (prompt: string) => Promise<PlaceGuess>): Record<string, PlaceGuess | null> {
  const [got, setGot] = useState<Record<string, PlaceGuess | null>>({});
  const asked = useRef(new Set<string>());
  const key = on ? JSON.stringify(lines) : "";
  useEffect(() => {
    if (!on) return;
    const todo = lines.filter((l) => shouldGuess(l) && !asked.current.has(l));
    if (!todo.length) return;
    let live = true;
    const t = window.setTimeout(() => {
      for (const line of todo) {
        asked.current.add(line);
        ask(line)
          .then((g) => live && setGot((m) => ({ ...m, [line]: g || null })))
          .catch(() => {
            asked.current.delete(line);
          });
      }
    }, LINE_GUESS_MS);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
    // `key` stands for the lines.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, on, ask]);
  return got;
}
