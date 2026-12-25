/** What the top box's list shows, pure (SPEC §5.6). The box reads what is
 * typed and picks one of four lists:
 *
 *   empty  the hint card ("Write as much as you like…", Try an example), then
 *          the sessions that need you, the ones you looked at last, and the
 *          short command menu
 *   name   a session's exact name: "Open api-auth" first; Enter opens it and
 *          nothing is sent
 *   one    one thought: "Dispatch · Send it" first, then the work box's four
 *          destinations (Tab), Sessions, Commands with the Settings › rows,
 *          Routes ›. A short search ("budget", "api") that a command, a
 *          setting or a session's name holds leads with that match instead,
 *          so finding never sends a word to an agent
 *   many   two or more thoughts: "Send all N thoughts" and one line per
 *          thought saying where it goes; "Or send all of it to one place ·
 *          Tab" brings back the one-thought list
 *
 * After Enter the list is the trail (dispatchTrail.ts). The footer's key
 * hints follow the list. */

import { splitThoughts } from "./thoughts";
import { platformKeys } from "../../lib/platform";
import { fuzzyScore } from "../palette/paletteRank";

export type BoxMode = "empty" | "name" | "one" | "many";

/** The session whose name is exactly `text` (case and edge spaces ignored). */
export function exactName<T extends { name: string; title: string }>(text: string, rows: readonly T[]): T | null {
  const t = String(text || "").trim().toLowerCase();
  if (!t) return null;
  return rows.find((r) => r.name.toLowerCase() === t || r.title.toLowerCase() === t) ?? null;
}

/** Which list `text` gets. */
export function boxMode(text: string, names: readonly { name: string; title: string }[]): BoxMode {
  if (!String(text || "").trim()) return "empty";
  if (exactName(text, names)) return "name";
  return splitThoughts(text).length >= 2 ? "many" : "one";
}

/** At most this many words reads as a search rather than a task. */
export const FIND_WORDS = 2;

/** A short query ("budget", "api auth") rather than a task: few words, no
 * sentence end. Only such a query may lead with a match over Dispatch. */
export function looksLikeFind(text: string): boolean {
  const t = String(text || "").trim();
  if (!t || /[.!?]$/.test(t) || t.includes("\n")) return false;
  return t.split(/\s+/).length <= FIND_WORDS;
}

/** A command's label holds the query as one piece ("budget" in "… budget"):
 * the strong match that may lead. Spread-out letters never do. */
export function commandHolds(query: string, label: string): boolean {
  const s = fuzzyScore(query.trim(), label);
  return s >= 0 && s < 1000;
}

/** "General → Per-session budget" → "Settings › General · Per-session
 * budget": a Settings search entry as the top box lists it. */
export function settingsRowLabel(entryLabel: string): string {
  const [screen, ...rest] = String(entryLabel || "").split(" → ");
  return "Settings › " + screen + (rest.length ? " · " + rest.join(" · ") : "");
}

export type FootState = "list" | "many" | "sent";

/** The footer's words (SPEC §5.6), keys written the platform's way. */
export function footerWords(state: FootState, mac: boolean): string {
  const words =
    state === "sent"
      ? "Esc closes · each session's tile shows “You sent: …”"
      : state === "many"
        ? "Enter sends all · Tab sends it to one place instead · Shift+Enter new line · Esc close"
        : "↑↓ move · Enter open · Tab destinations · Esc close";
  return platformKeys(words, mac);
}

/** The prototype's six thoughts (SPEC §5.6 "Try an example"). */
export const EXAMPLE_TEXT =
  "the csv export should also handle refunds, the amounts were off in its test. tell api-auth to make the reset tokens last 15 minutes, not 30. can someone look at why the date picker test flakes in safari too. we should add a /health endpoint to acme-api that returns the build version. and eventually dark mode for the invoice pdf. every friday morning, update the dependencies";

/** The field grows to five lines as you write. */
export const MAX_LINES = 5;

/** How many lines the field shows for `text` in a box about `cols`
 * characters wide: its own lines and the wrapped ones, 1 to MAX_LINES. */
export function fieldRows(text: string, cols = 70): number {
  const lines = String(text || "")
    .split("\n")
    .reduce((n, l) => n + Math.max(1, Math.ceil(l.length / cols)), 0);
  return Math.min(MAX_LINES, Math.max(1, lines));
}
