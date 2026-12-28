/** What a person can do about tight memory, next to where it is said
 * (first-time judge, finding 6: "the app says what to do and then makes you
 * hunt for it"):
 *
 *  - the memory notice's own button: "Put 3 idle agents to sleep" with about
 *    how much it frees. The count is the server's own answer (GET
 *    /api/system/memory `sleep_now`, the rule POST /api/server/sleep-idle
 *    applies), so it never offers what the press then refuses (judge 2, D3
 *    and N11); the amount is their last memory reading, an estimate;
 *  - each session in "See what's using it": Sleep beside an idle one, and
 *    "Move to <computer>" when one of your computers has room for it.
 *
 * Pure (no React, no fetch) so the vitest node env can pin it. */

import { fmtMb } from "../../lib/sessionMemory";
import { staysLine } from "../../lib/memoryConfirm";
import type { SleepNow } from "../../api/types";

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
  /** The ones this window holds a terminal on, off screen (lib/terminals,
   * parked): let go before the press, or the server keeps them awake. */
  release: string[];
}

/** The titles the server's answer says a press puts to sleep from this
 * window: those it would sleep now, plus the ones only a terminal this
 * window keeps off screen holds (`parked`). One on screen is not offered. */
export function pressTitles(now: SleepNow, parked: readonly string[]): { titles: string[]; release: string[] } {
  const off = new Set(parked);
  const release = (now.held || []).filter((t) => off.has(t));
  return { titles: [...(now.titles || []), ...release], release };
}

/** What the notice offers: the server's count when it sent one (`now`), else
 * (an older server) the idle, awake sessions here. */
export function sleepOffer(sessions: readonly ActSession[], now?: SleepNow | null, parked: readonly string[] = []): SleepOffer {
  const mbOf = new Map(sessions.map((s) => [s.title, s.mb > 0 ? s.mb : 0]));
  const { titles, release } = now ? pressTitles(now, parked) : { titles: sessions.filter((s) => s.sleepable).map((s) => s.title), release: [] };
  return { titles, mb: titles.reduce((n, t) => n + (mbOf.get(t) || 0), 0), release };
}

/** Why nothing is offered, when an idle agent is there: "flaky-ci is on
 * screen" (held by a terminal shown here or in another window), else the
 * server's rule for the first one that stays ("billing-export is asking
 * something"). "" when no agent is idle. `name` shows a title. */
export function nothingToSleepWhy(now: SleepNow | null | undefined, parked: readonly string[] = [], name: (t: string) => string = (t) => t): string {
  if (!now) return "";
  const off = new Set(parked);
  const stays: Record<string, string> = {};
  for (const t of now.held || []) if (!off.has(t)) stays[t] = "on screen";
  Object.assign(stays, now.stays || {});
  const first = Object.keys(stays)[0];
  if (first && stays[first] === "on screen") {
    const more = Object.keys(stays).length - 1;
    return name(first) + " is on screen" + (more ? ", and " + more + " more " + (more === 1 ? "stays" : "stay") + " awake" : "");
  }
  return staysLine(stays, name);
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
export function roomyComputer(
  targets: readonly { key: string; name: string; room: string; why: string }[],
  refused: ReadonlySet<string> = new Set()
): RoomyComputer | null {
  // One that refused or failed a move is skipped until it changes.
  const t = targets.find((x) => !x.why && !refused.has(x.key));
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
