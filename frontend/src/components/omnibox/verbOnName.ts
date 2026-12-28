/** A command word and part of a session's name (judge 6 daily 2): "close
 * add-health", "sleep flaky", "move flaky-ci to mac-mini". Then that command
 * on that session is the top box's Enter row and "Send it" comes second, so
 * a near name never starts an agent named "close-add-health".
 *
 * Strict on purpose, so real work is still sent: after the command word
 * (and "the" or "my") at most two words may follow, each one part of the
 * SAME session's name (its start, one of its words, the start of one, or a
 * piece of 3+ letters), and a word like "in", "for" or "to" is never a name.
 * "close the file handle in export.py", "open a PR for the parser fix" and
 * "rename the User model to Account" are tasks and stay a send. A move may
 * end in "to <one of your computers>"; any other "to …" is a task.
 *
 * Pure: the phone's Dispatch has the same rule (mobile-dispatch.js
 * verbOnName), and both run the cases in __tests__/verbOnNameCases.json. */

/** What each command word does to the session. "stop" pauses, as it does
 * for a full name (omniModel stopRequest). */
export type NameVerb = "close" | "rename" | "move" | "sleep" | "wake" | "open" | "pause";

export const NAME_VERBS: Readonly<Record<string, NameVerb>> = {
  close: "close",
  rename: "rename",
  move: "move",
  sleep: "sleep",
  wake: "wake",
  open: "open",
  stop: "pause",
  pause: "pause",
};

/** At most this many sessions are offered for one command. */
export const VERB_ROWS_MAX = 3;

/** Words that are never part of a name, however a session is called. */
const NOT_NAMES = new Set(
  "a an the this that these those it its it's them all everything every each my our your his her their of in on at by for to into onto from with without and or but not no as is are be up down out over off now then so me us".split(
    " "
  )
);

const POLITE = /^(?:(?:please|pls|can you|could you|would you|ok(?:ay)?|hey|now)[,\s]+)+/;

/** A computer's names as people say them (boxCommands' rule): its key, and
 * its host with and without ".local". */
function computerNames(c: { device: string; host?: string }): string[] {
  const host = String(c.host || "").toLowerCase();
  return [String(c.device || "").toLowerCase(), host, host.replace(/\.local$/, "")].filter(Boolean);
}

/** How well one typed word fits one name, lower is better, -1 none (the
 * top box's nameMatches tiers): the name starts with it (0), it is one of
 * the name's words (1), a word of the name starts with it (2), a piece of
 * 3+ letters inside the name (3). */
function wordScore(name: string, word: string): number {
  if (name.startsWith(word)) return 0;
  const words = name.split(/[\s\-_/.:]+/).filter(Boolean);
  if (words.includes(word)) return 1;
  if (words.some((w) => w.startsWith(word))) return 2;
  if (name.includes(word)) return 3;
  return -1;
}

export interface NameAsk<T> {
  verb: NameVerb;
  /** The name as typed ("add-health"). */
  query: string;
  /** The sessions it names, the closest first (ties keep the list's order),
   * at most VERB_ROWS_MAX. */
  hits: T[];
  /** The two closest fit equally well: Enter must not act on a guess. */
  tie: boolean;
  /** "move … to mac-mini": that computer's key; null when none was said. */
  computer: string | null;
}

/** The command `text` asks for on a session, or null (then it is sent). */
export function verbOnName<T extends { name: string; title: string }>(
  text: string,
  sessions: readonly T[],
  computers: readonly { device: string; host?: string }[] = []
): NameAsk<T> | null {
  let t = String(text || "").trim();
  if (!t || t.includes("\n") || t.length > 80) return null;
  t = t
    .toLowerCase()
    .replace(/[.!?…]+$/, "")
    .replace(POLITE, "")
    .replace(/[,\s]+please$/, "")
    .replace(/\s+/g, " ")
    .trim();
  const m = /^([a-z]+)(?: up)? (.+)$/.exec(t);
  if (!m || !(m[1] in NAME_VERBS)) return null;
  const verb = NAME_VERBS[m[1]];
  let rest = m[2];
  let computer: string | null = null;
  if (verb === "move") {
    const to = /^(.+?) (?:over )?to (?:the )?(.+?)(?: (?:computer|machine|mac|pc))?$/.exec(rest);
    if (to) {
      const c = computers.find((d) => computerNames(d).includes(to[2]));
      if (!c) return null;
      computer = c.device;
      rest = to[1];
    }
  }
  rest = rest
    .replace(/^@/, "")
    .replace(/^(?:the|my|this|that) /, "")
    .replace(/ (?:session|agent|one)$/, "")
    .trim();
  const words = rest.split(" ").filter(Boolean);
  if (!words.length || words.length > 2) return null;
  const nameOf = (r: T) => [r.name, r.title.split("::").pop() || r.title].map((n) => String(n || "").toLowerCase()).filter(Boolean);
  const scored: { r: T; s: number; i: number }[] = [];
  sessions.forEach((r, i) => {
    const names = nameOf(r);
    // Its whole name beats any part of a name.
    if (names.includes(rest)) return void scored.push({ r, s: -1, i });
    let s = 0;
    for (const w of words) {
      if (w.length < 3 || NOT_NAMES.has(w)) return;
      const best = Math.min(...names.map((n) => wordScore(n, w)).map((x) => (x < 0 ? Infinity : x)));
      if (best === Infinity) return;
      s += best;
    }
    scored.push({ r, s, i });
  });
  if (!scored.length) return null;
  scored.sort((a, b) => a.s - b.s || a.i - b.i);
  const tie = scored.length > 1 && scored[0].s === scored[1].s;
  return { verb, query: rest, hits: scored.slice(0, VERB_ROWS_MAX).map((x) => x.r), tie, computer };
}
