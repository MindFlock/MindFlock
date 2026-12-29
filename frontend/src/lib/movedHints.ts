/** "Moved" hints: when something moves in the UI, its OLD place keeps one
 * quiet line for a while — "What waits on you moved to Needs you · Open Needs you" — with a
 * link that opens the new place. Pure, so vitest covers it; the line is
 * components/tips/MovedHint.tsx.
 *
 * Bounded twice:
 *  - by date: past `removeAfter` the line draws nothing, and
 *    __tests__/movedHints.test.ts FAILS — a stale hint breaks CI on its date,
 *    so whoever sees it deletes the entry and its <MovedHint id=…/>.
 *  - by use: once its link has been followed on this browser
 *    (localStorage `mf_moved_seen`, a list of ids), the line is gone there.
 *
 * Only real moves, each with the CHANGELOG release that made it. Permanent
 * pointers are not hints: a Settings row whose control now lives in Intake
 * keeps its "Set in Intake ›" row (settings/screens/SetInIntake.tsx — the
 * settings search lands on it), and Your phone keeps its #mobile-voice line
 * (deep links scroll to it). */

export interface MovedHintDef {
  id: string;
  /** The one line, as the old place shows it. */
  text: string;
  /** The link's words: it opens the new place. */
  link: string;
  /** The CHANGELOG release the move shipped in, and its date (YYYY-MM-DD). */
  release: string;
  since: string;
  /** Past this date (YYYY-MM-DD, end of day UTC) the hint is gone. */
  removeAfter: string;
}

/** The longest a hint may stay up after its move. */
export const MAX_HINT_DAYS = 120;

export const MOVED_HINTS: readonly MovedHintDef[] = [
  {
    // CHANGELOG 0.15.4 "The bell is a feed": the bell's section of what
    // waits on you moved out of the bell — to To-do's Blocking group, then
    // Decisions, which 1.0 names Needs you (docs/vocabulary.md), so the line
    // names that: never "Needs you moved to Decisions", the other way round
    // (judge 10, daily 12). The bell's panel shows this while nothing is
    // waiting (when something is, its "N need you → Needs you" line already
    // points there).
    id: "bell-needs-you",
    text: "What waits on you moved to Needs you.",
    link: "Open Needs you",
    release: "0.15.4",
    since: "2026-12-08",
    removeAfter: "2027-03-08",
  },
];

export const MOVED_SEEN_KEY = "mf_moved_seen";

/** End of the `removeAfter` day, epoch ms (NaN for a malformed date). */
export function hintEndsAt(h: Pick<MovedHintDef, "removeAfter">): number {
  return /^\d{4}-\d{2}-\d{2}$/.test(h.removeAfter) ? Date.parse(h.removeAfter + "T23:59:59Z") : NaN;
}

/** The hint still shows at `now` (before its remove-after day ends) and its
 * link hasn't been followed here. */
export function movedHintLive(id: string, now: number, seen: readonly string[] = []): MovedHintDef | null {
  const h = MOVED_HINTS.find((x) => x.id === id);
  if (!h || seen.includes(id)) return null;
  const end = hintEndsAt(h);
  return isFinite(end) && now <= end ? h : null;
}

/** The stored seen list read leniently. */
export function parseSeen(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
}

export function loadMovedSeen(): string[] {
  try {
    const raw = localStorage.getItem(MOVED_SEEN_KEY);
    return parseSeen(raw ? JSON.parse(raw) : null);
  } catch {
    return [];
  }
}

export function saveMovedSeen(ids: readonly string[]): void {
  try {
    localStorage.setItem(MOVED_SEEN_KEY, JSON.stringify([...ids]));
  } catch {
    /* private mode / quota: the line just stays until its date */
  }
}
