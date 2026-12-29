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
 * judge 7 daily 1: "reopen release-notes" (or "bring back …", "restart …")
 * looks in Recently closed as well as the open sessions, and "rename
 * usage-report to usage-sql" carries the new name (one word after "to"), so
 * the top box renames it at once. "restart the worker when it crashes" and
 * "reopen the file handle after a fork" are still tasks.
 *
 * Pure: the phone's Dispatch has the same rule (mobile-dispatch.js
 * verbOnName), and both run the cases in __tests__/verbOnNameCases.json. */

/** What each command word does to the session. "stop" pauses, as it does
 * for a full name (omniModel stopRequest). */
export type NameVerb = "close" | "rename" | "move" | "sleep" | "wake" | "open" | "pause" | "reopen";

export const NAME_VERBS: Readonly<Record<string, NameVerb>> = {
  close: "close",
  rename: "rename",
  move: "move",
  sleep: "sleep",
  wake: "wake",
  open: "open",
  stop: "pause",
  pause: "pause",
  reopen: "reopen",
  restart: "reopen",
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

/** A computer's name with its spaces, dashes and dots taken out: "mac mini",
 * "Mac-Mini" and "macmini" all name mac-mini. */
const squash = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

/** The computer `said` names, exactly or as squashed, else undefined. */
function computerCalled<C extends { device: string; host?: string }>(computers: readonly C[], said: string): C | undefined {
  const exact = computers.find((d) => computerNames(d).includes(said));
  if (exact) return exact;
  const want = squash(said);
  const hits = want.length >= 3 ? computers.filter((d) => computerNames(d).some((n) => squash(n) === want)) : [];
  return hits.length === 1 ? hits[0] : undefined;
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
  /** Per hit: it is a closed session (Recently closed), not an open one.
   * Only "reopen" looks there. */
  closed: boolean[];
  /** "rename usage-report to usage-sql": the new name as typed; null when
   * none was said (then the top box asks for it). */
  to: string | null;
  /** Said as "bring back …" / "bring … back": on a session that moved to
   * another computer that is Bring back, not a reopen of its original. */
  bringBack?: boolean;
}

/** A new name said after "to": one word of letters, digits, "-", "_", ".". */
const NEW_NAME = /^[A-Za-z0-9][\w.-]{0,59}$/;

/** The command `text` asks for on a session, or null (then it is sent).
 * `closed` are the Recently closed sessions, which only "reopen" names. */
export function verbOnName<T extends { name: string; title: string }, C extends { name: string; title: string } = T>(
  text: string,
  sessions: readonly T[],
  computers: readonly { device: string; host?: string }[] = [],
  closed: readonly C[] = []
): NameAsk<T | C> | null {
  let t = String(text || "").trim();
  if (!t || t.includes("\n") || t.length > 80) return null;
  // The words as typed, for a new name's own capitals.
  const said = t.replace(/[.!?…]+$/, "").replace(/[,\s]+please$/i, "").trim();
  t = t
    .toLowerCase()
    .replace(/[.!?…]+$/, "")
    .replace(POLITE, "")
    .replace(/[,\s]+please$/, "")
    .replace(/\s+/g, " ")
    .trim();
  const back = /^bring back |^bring .+ back$/.test(t);
  t = t
    .replace(/^bring back /, "reopen ")
    .replace(/^bring (.+) back$/, "reopen $1");
  const m = /^([a-z]+)(?: up)? (.+)$/.exec(t);
  if (!m || !(m[1] in NAME_VERBS)) return null;
  const verb = NAME_VERBS[m[1]];
  let rest = m[2];
  let computer: string | null = null;
  if (verb === "move") {
    const to = /^(.+?) (?:over )?to (?:the )?(.+?)(?: (?:computer|machine|mac|pc))?$/.exec(rest);
    if (to) {
      const c = computerCalled(computers, to[2]);
      if (!c) return null;
      computer = c.device;
      rest = to[1];
    }
  }
  let to: string | null = null;
  if (verb === "rename") {
    const named = /^(.+?) to (\S+)$/.exec(rest);
    const asTyped = /\sto\s+(\S+)$/i.exec(said);
    if (named && asTyped && NEW_NAME.test(asTyped[1])) {
      to = asTyped[1];
      rest = named[1];
    }
  }
  rest = rest
    .replace(/^@/, "")
    .replace(/^(?:the|my|this|that) /, "")
    .replace(/ (?:session|agent|one)$/, "")
    .trim();
  const words = rest.split(" ").filter(Boolean);
  if (!words.length || words.length > 2) return null;
  const nameOf = (r: T | C) => [r.name, r.title.split("::").pop() || r.title].map((n) => String(n || "").toLowerCase()).filter(Boolean);
  const scored: { r: T | C; s: number; i: number }[] = [];
  // Reopen: a closed session first (that is what the word asks for), then
  // the open ones (one whose agent is down restarts).
  const pool: (T | C)[] = verb === "reopen" ? [...closed, ...sessions] : [...sessions];
  const shut = new Set<T | C>(verb === "reopen" ? closed : []);
  pool.forEach((r, i) => {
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
  // "bring back X" where X moved to another computer: Bring back that copy,
  // never reopen the original it left here (that would be a second copy).
  // Only a copy that MOVED there counts (and the same session, when both
  // rows carry a lineage): another computer's session that merely shares
  // the name is a different session.
  if (back) {
    const away = scored.filter((x) => !shut.has(x.r) && x.r.title.includes("::") && !!(x.r as { moved?: unknown }).moved).map((x) => x.r);
    const copyOf = (r: T | C) =>
      away.some((a) => {
        if (nameOf(a)[0] !== nameOf(r)[0]) return false;
        const la = String((a as { lineage_id?: unknown }).lineage_id || "");
        const lr = String((r as { lineage_id?: unknown }).lineage_id || "");
        return !(la && lr) || la === lr;
      });
    for (let k = scored.length - 1; k >= 0; k--) if (shut.has(scored[k].r) && copyOf(scored[k].r)) scored.splice(k, 1);
  }
  scored.sort((a, b) => a.s - b.s || a.i - b.i);
  const tie = scored.length > 1 && scored[0].s === scored[1].s;
  const hits = scored.slice(0, VERB_ROWS_MAX).map((x) => x.r);
  return { verb, query: rest, hits, tie, computer, closed: hits.map((h) => shut.has(h)), to, ...(back && verb === "reopen" ? { bringBack: true } : {}) };
}
