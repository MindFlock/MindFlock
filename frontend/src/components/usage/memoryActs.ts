/** What a person can do about tight memory, next to where it is said
 * (first-time judge, finding 6: "the app says what to do and then makes you
 * hunt for it"):
 *
 *  - the memory notice's own button: "Put 3 idle agents to sleep" with about
 *    how much it frees, from the idle, awake sessions here and their last
 *    memory reading (an estimate: the server picks the idle, unwatched ones,
 *    POST /api/server/sleep-idle, and says what it really freed);
 *  - each session in "See what's using it": Sleep beside an idle one, and
 *    "Move to <computer>" when one of your computers has room for it.
 *
 * Pure (no React, no fetch) so the vitest node env can pin it. */

import { fmtMb } from "../../lib/sessionMemory";

/** A session as these helpers need it. */
export interface ActSession {
  title: string;
  /** Idle and still awake: Sleep can put it to sleep. */
  sleepable: boolean;
  /** It may be moved by hand: on this computer, not pinned, not asleep. */
  movable: boolean;
  /** Its last memory reading, MB (0 unknown). */
  mb: number;
}

/** A computer with room, as Move to's rows read it. */
export interface RoomyComputer {
  key: string;
  name: string;
  /** "9.8 GB free · always on", "" unknown. */
  room: string;
}

/** The notice's offer: how many idle agents, and about how much they hold. */
export interface SleepOffer {
  titles: string[];
  mb: number;
}

export function sleepOffer(sessions: readonly ActSession[]): SleepOffer {
  const idle = sessions.filter((s) => s.sleepable);
  return { titles: idle.map((s) => s.title), mb: idle.reduce((n, s) => n + (s.mb > 0 ? s.mb : 0), 0) };
}

/** Less than this is not worth a number beside the button. */
const WORTH_SAYING_MB = 100;

/** "Put 3 idle agents to sleep" and "frees about 1.2 GB" ("" when no reading
 * says). Null when no agent is idle. */
export function sleepOfferWords(o: SleepOffer): { label: string; frees: string } | null {
  const n = o.titles.length;
  if (!n) return null;
  return {
    label: "Put " + (n === 1 ? "1 idle agent" : n + " idle agents") + " to sleep",
    frees: o.mb >= WORTH_SAYING_MB ? "frees about " + fmtMb(o.mb) : "",
  };
}

/** The first computer that can take sessions now: connected, room, not on
 * battery (Move to's own reasons, `why` empty). */
export function roomyComputer(targets: readonly { key: string; name: string; room: string; why: string }[]): RoomyComputer | null {
  const t = targets.find((x) => !x.why);
  return t ? { key: t.key, name: t.name, room: t.room } : null;
}

/** What each session row offers: Sleep (idle and awake) and Move to (a
 * computer has room, and the session may move). */
export interface RowActs {
  sleep: boolean;
  move: RoomyComputer | null;
}

export function rowActs(s: ActSession | undefined, target: RoomyComputer | null): RowActs {
  if (!s) return { sleep: false, move: null };
  return { sleep: s.sleepable, move: s.movable && target ? target : null };
}

/** "Move to mac-mini" — the row button's words. */
export function moveWords(t: RoomyComputer): string {
  return "Move to " + t.name;
}
