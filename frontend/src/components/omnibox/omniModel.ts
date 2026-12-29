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
 *          Routes ›. One or two words that are part of open sessions'
 *          names ("migration", "worker api") lead with an "Open <session>"
 *          row for each, the best first (nameMatches). A short search
 *          ("budget", "api") that a command, a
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

export type BoxMode = "empty" | "name" | "closed" | "one" | "many";

/** The session whose name is exactly `text` (case and edge spaces ignored). */
export function exactName<T extends { name: string; title: string }>(text: string, rows: readonly T[]): T | null {
  const t = String(text || "").trim().toLowerCase();
  if (!t) return null;
  return rows.find((r) => r.name.toLowerCase() === t || r.title.toLowerCase() === t) ?? null;
}

/** Every session whose name is exactly `text`: two when computers share
 * the name (one here, one on mac-mini), else at most one. */
export function exactNames<T extends { name: string; title: string }>(text: string, rows: readonly T[]): T[] {
  const t = String(text || "").trim().toLowerCase();
  if (!t) return [];
  const exact = rows.filter((r) => r.title.toLowerCase() === t);
  const named = rows.filter((r) => r.name.toLowerCase() === t);
  // A title typed in full names that session alone; else every session
  // showing that name.
  return exact.length === 1 && !named.some((r) => r !== exact[0] && r.title.includes("::")) ? exact : named.length ? named : exact;
}

/** Which list `text` gets. `closed` is Recently closed: a closed session's
 * exact name is a name too ("closed": Reopen first, Enter reopens it and
 * never starts a second session of that name). An open session wins a tie. */
export function boxMode(text: string, names: readonly { name: string; title: string }[], closed: readonly { name: string; title: string }[] = []): BoxMode {
  if (!String(text || "").trim()) return "empty";
  if (exactName(text, names)) return "name";
  if (exactName(text, closed)) return "closed";
  return splitThoughts(text).length >= 2 ? "many" : "one";
}

/** A Recently closed entry as the top box lists it: its name (the alias, or
 * the title), and whether its folder is still there to reopen. */
export interface ClosedRow {
  id: string;
  title: string;
  name: string;
  exists: boolean;
  closedAt: number;
}

/** Recently closed (GET /api/recently-closed) as rows: the newest entry of
 * each title, leaving out a title that is open again, newest first. */
export function closedRows(
  list: unknown,
  open: readonly { title: string }[],
  nameOf: (title: string) => string = (t) => t
): ClosedRow[] {
  if (!Array.isArray(list)) return [];
  const openTitles = new Set(open.map((o) => o.title));
  const when = (v: unknown) => {
    const n = typeof v === "number" ? v : Date.parse(String(v ?? ""));
    return isNaN(n) ? 0 : n;
  };
  const best = new Map<string, ClosedRow>();
  for (const e of list as { id?: unknown; title?: unknown; exists?: unknown; closed_at?: unknown }[]) {
    const title = typeof e?.title === "string" ? e.title : "";
    if (!title || openTitles.has(title) || typeof e.id !== "string") continue;
    const row: ClosedRow = { id: e.id, title, name: nameOf(title) || title, exists: e.exists !== false, closedAt: when(e.closed_at) };
    const had = best.get(title);
    if (!had || row.closedAt > had.closedAt) best.set(title, row);
  }
  return [...best.values()].sort((a, b) => b.closedAt - a.closedAt);
}

/** The closed sessions a search finds: the name or title holds the query
 * (case ignored), the ones that start with it first. */
export function findClosed(text: string, rows: readonly ClosedRow[]): ClosedRow[] {
  const q = String(text || "").trim().toLowerCase();
  if (!q) return [];
  const holds = (r: ClosedRow) => r.name.toLowerCase().includes(q) || r.title.toLowerCase().includes(q);
  const starts = (r: ClosedRow) => r.name.toLowerCase().startsWith(q) || r.title.toLowerCase().startsWith(q);
  const hits = rows.filter(holds);
  return [...hits.filter(starts), ...hits.filter((r) => !starts(r))];
}

/** The closed session a search clearly means, so Reopen leads: its exact
 * name, or the only closed session whose name starts with the query while
 * no open session's name does. */
export function clearClosed(text: string, rows: readonly ClosedRow[], openNames: readonly { name: string; title: string }[]): ClosedRow | null {
  const q = String(text || "").trim().toLowerCase();
  if (!q) return null;
  const exact = exactName(text, rows);
  if (exact) return exact;
  if (openNames.some((o) => o.name.toLowerCase().startsWith(q) || o.title.toLowerCase().startsWith(q))) return null;
  const starts = rows.filter((r) => r.name.toLowerCase().startsWith(q) || r.title.toLowerCase().startsWith(q));
  return starts.length === 1 ? starts[0] : null;
}

/** The row that reopens a closed session, as the top box words it. */
export function reopenRowWords(r: ClosedRow): { label: string; sub: string } {
  return r.exists
    ? { label: "Reopen " + r.name, sub: "Closed · Enter brings it back where it was" }
    : { label: "Reopen " + r.name + "…", sub: "Closed, and its folder is gone · opens Recently closed" };
}

// --------------------------------------------------------------------------- //
// A request to stop (newcomer judge N1)
// --------------------------------------------------------------------------- //

/** What a request to stop asks for: everything running by itself (Stop
 * all… on Routes › Running by itself, with its confirm), or one session's
 * own Pause or Close. */
export type StopAsk = { kind: "all" } | { kind: "one"; action: "pause" | "close"; title: string; name: string };

/** Verbs that stop everything when said alone or with "all". */
const STOP_ALL_VERBS = "stop|pause|halt|freeze|kill|abort";
/** Verbs that act on one named session, and which of its commands each is. */
const ONE_VERBS: Record<string, "pause" | "close"> = {
  stop: "pause",
  pause: "pause",
  halt: "pause",
  freeze: "pause",
  close: "close",
  end: "close",
  quit: "close",
};
/** "all", "everything", "every agent", "the sessions", "all the work"… */
const EVERYTHING =
  "all|everything|everyone|everybody|it all|all of it|all of them|them all|(?:every|each) (?:agent|session|thing)s?|(?:all )?(?:of )?(?:the |my )?(?:agents|sessions|work|routes)|all work";
const STOP_ALL_RE = new RegExp("^(?:" + STOP_ALL_VERBS + ")(?: (?:" + EVERYTHING + "))?(?: now)?$");

/** The text as a short command: lower case, edge spaces, a polite word and
 * the end mark taken off ("Please stop everything!" → "stop everything"). */
function commandWords(text: string): string {
  return String(text || "")
    .trim()
    .toLowerCase()
    .replace(/[.!]+$/, "")
    .replace(/^(?:please|ok|okay|hey)[ ,]+/, "")
    .replace(/[ ,]+please$/, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Whether `text` is a request to stop, and what it stops: "stop", "stop
 * all", "stop everything", "pause all", "halt" are Stop all…; "pause
 * api-auth", "stop api-auth", "close api-auth" are that session's own
 * command (its name as its row shows it, or its title). Only a short
 * command counts: "stop the server when the tests pass" is a task for an
 * agent. A request to stop never starts a session. */
export function stopRequest<T extends { name: string; title: string }>(text: string, sessions: readonly T[]): StopAsk | null {
  const t = commandWords(text);
  if (!t || t.length > 80) return null;
  if (STOP_ALL_RE.test(t)) return { kind: "all" };
  const m = /^(\w+) (?:the )?(.+?)(?: session)?$/.exec(t);
  if (!m || !(m[1] in ONE_VERBS)) return null;
  const hit = exactName(m[2], sessions);
  return hit ? { kind: "one", action: ONE_VERBS[m[1]], title: hit.title, name: hit.name } : null;
}

/** Words a stop typed in a hurry is made of ("stop allstop everything"). */
const STOP_TYPO_WORDS = new Set(["stop", "pause", "halt", "freeze", "all", "everything", "every", "each", "agent", "agents", "session", "sessions", "the", "my", "of", "them", "it", "work", "routes", "now", "and"]);

/** A stop request with a slip in it (judge 6 newcomer 1): two stops run
 * together ("stop allstop everything"), a word doubled ("stop stop all").
 * Every word is one a stop is made of and one of them is a verb. It is
 * not sure enough to refuse a send: Stop all… leads and "Send it" comes
 * second. The exact forms are stopRequest's. */
export function looseStop(text: string): boolean {
  const t = commandWords(text);
  if (!t || t.length > 80 || t.includes("\n")) return false;
  const words = t.replace(/([a-z])(stop|pause|halt|freeze)/g, "$1 $2").split(" ").filter(Boolean);
  return words.some((w) => /^(?:stop|pause|halt|freeze)$/.test(w)) && words.every((w) => STOP_TYPO_WORDS.has(w));
}

// --------------------------------------------------------------------------- //
// A question about MindFlock (judge 6 newcomer 1)
// --------------------------------------------------------------------------- //

/** How a question starts: "how do I", "where is", "what does", "can I"…
 * Not "can you" or "could we": those ask an agent to do something. */
const QUESTION_START =
  /^(?:how(?: do| can| could| should| would| does| to)?|where(?:'s| is| are| do| does| can)?|what(?:'s| is| are| does| do)?|whats|which|can i|could i|is (?:there|it)|are there|do i|does (?:it|this|mindflock)|why (?:can't|cant|won't|doesn't|does|do|is|are) (?:i|my|it|this|mindflock|the (?:session|route|phone|top box|sidebar)))\b/;

/** MindFlock's own words: a question that holds one is about the app. A
 * question about the person's code ("how does the login flow work in
 * acme-api", "why does the test fail") holds none and stays a send. */
const MINDFLOCK_WORDS =
  /\b(?:mindflock|this app|the app|use this|phones?|mobile|iphone|android|sessions?|routes?|settings?|preferences|accounts?|needs you|top box|sidebar|panes?|terminals?|canvas|incoming|intake|scheduled?|schedules?|bell|notifications?|ntfy|tailscale|themes?|light mode|shortcuts?|hotkeys?|tour|agents?|flock|dispatch|recently closed|recently sent|to-?dos?|stop all|stop everything|my computers?|another computer|worktrees?|copy of the repo|new session|new route|usage limits?)\b/;

/** A word that reads as code: a file, a path, a dotted or snake name, camel
 * case, `backticks` ("login.ts", "src/auth", "useAuth"). A hyphenated name
 * ("acme-api") is the person's when it is one of theirs: `names`. */
const CODE_PATH = /`|\b[a-z][a-z0-9]*(?:[._/][a-z0-9]+)+\b/;
const CODE_CAMEL = /\b[a-z]+[A-Z][a-zA-Z]*\b/;
/** Product names cased like code that are not. */
const CODE_WORD_OK = /\b(?:iphone|ipad|macos|ios)\b/gi;

/** Whether `text` is a question about MindFlock itself (judge 6 newcomer 1):
 * it reads as a question ("how do I…", "where is…", "what does … mean",
 * "can I…", or it ends in "?"), it is one line, and it holds one of
 * MindFlock's own words — and no word that reads as code, nor the name of
 * one of `names` (a repo or a session: the person's own work). Then "Ask
 * how something works: …" leads the top box's list and "Send it" comes
 * second. A question about the person's code stays a send. */
export function asksAboutMindFlock(text: string, names: readonly string[] = []): boolean {
  const raw = String(text || "").trim();
  if (!raw || raw.includes("\n") || raw.length > 200 || raw.startsWith("@")) return false;
  const plain = raw.replace(CODE_WORD_OK, " ");
  if (CODE_PATH.test(plain.toLowerCase()) || CODE_CAMEL.test(plain)) return false;
  const t = raw.toLowerCase().replace(/\s+/g, " ");
  // "Can you…?", "could we…?", "please…": a request to an agent.
  if (/^(?:(?:can|could|would|will) (?:you|we)|please|let's|lets)\b/.test(t)) return false;
  if (!QUESTION_START.test(t) && !t.endsWith("?")) return false;
  const padded = " " + t.replace(/[^a-z0-9-]+/g, " ") + " ";
  if (names.some((n) => n && n.length >= 3 && padded.includes(" " + n.toLowerCase() + " "))) return false;
  return MINDFLOCK_WORDS.test(t);
}

/** The words the help row says: "Ask how something works: <question>". */
export function askRowLabel(text: string): string {
  const t = String(text || "").trim().replace(/\s+/g, " ");
  return "Ask how something works: " + (t.length > 70 ? t.slice(0, 69).trimEnd() + "…" : t);
}

// --------------------------------------------------------------------------- //
// "What do the dots mean?" (newcomer judge, task 6)
// --------------------------------------------------------------------------- //

/** The words people use for the signs on screen. */
const LEGEND_RE = /\b(colou?rs?|icons?|legend|dots?|symbols?|signs?|shapes?|marks?|key to the)\b/;
/** The keywords the legend's command is found by. */
export const LEGEND_KEYWORDS = "colours colors icons legend dots signs symbols shapes marks states what do the dots mean what does this icon mean key";

/** Whether `text` asks what the colours, icons or dots on screen mean: a
 * short search ("colours", "icons", "legend") or a short question ("what do
 * the dots mean?"). Then About this page's legend leads the list. */
export function asksForLegend(text: string): boolean {
  const t = String(text || "").trim().toLowerCase();
  if (!t || t.includes("\n") || !LEGEND_RE.test(t)) return false;
  const words = t.split(/\s+/).length;
  if (words <= FIND_WORDS) return true;
  return words <= 8 && (/^(what|which|how|where)\b/.test(t) || t.endsWith("?"));
}

// --------------------------------------------------------------------------- //
// Hints
// --------------------------------------------------------------------------- //

/** A key's name in a hint ("Ctrl", "Alt", "Enter", "F1"), or one sign. */
const KEY_TOKEN = /^(?:ctrl|alt|shift|meta|cmd|option|enter|return|esc|tab|space|backspace|delete|del|up|down|left|right|home|end|pgup|pgdn|f\d{1,2}|\S)$/i;

/** Whether a row's hint is a key ("Ctrl+B", "?", "Alt+N", "Ctrl+K G") —
 * drawn as a keycap, the platform's way — rather than words ("in Routes ›
 * Saved", "fresh session, prompt sent"), drawn as plain text with its
 * spaces. Only a hint made of key names is a key; one word that is not
 * ("in", "while") makes it words. */
export function isKeyHint(hint: string): boolean {
  const t = String(hint || "").trim();
  if (!t) return false;
  return t.split(/\s+/).every((tok) => {
    const keys = tok.split("+").filter(Boolean);
    return keys.length > 0 && keys.every((k) => KEY_TOKEN.test(k));
  });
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

/** Words that read as a task, not a search (judge 9, finding 6): several
 * thoughts, or one longer than a short search. The top box lists no
 * settings under them. */
export function readsAsTask(text: string, mode: BoxMode): boolean {
  if (mode === "many") return true;
  return mode === "one" && !looksLikeFind(text);
}

/** At most this many "Open <session>" rows lead the list. */
export const OPEN_ROWS_MAX = 5;

/** How well one typed word fits a session's name, lower is better, -1 none:
 * the name starts with it (0), it is one of the name's words (1), a word of
 * the name starts with it (2), or a piece of 3+ letters inside the name (3).
 * One or two letters count only as a whole word or a start ("db"). */
function nameWordScore(name: string, word: string): number {
  if (name.startsWith(word)) return 0;
  const words = name.split(/[\s\-_/.:]+/).filter(Boolean);
  if (words.includes(word)) return 1;
  if (words.some((w) => w.startsWith(word))) return 2;
  if (word.length >= 3 && name.includes(word)) return 3;
  return -1;
}

/** The open sessions a short search names (judge 5 daily 1): one or two
 * words, each part of the session's name (any word in it, the start of one,
 * or a piece of 3+ letters), best first; ties keep the rail's order. Then
 * "Open <session>" is the Enter row and "Send it" comes second. A task
 * sentence (3+ words, a sentence end, or a word no name holds) finds none,
 * so it still sends. The name is the one the row shows; the title (the key,
 * without a device prefix) counts too. */
export function nameMatches<T extends { name: string; title: string }>(text: string, rows: readonly T[]): T[] {
  if (!looksLikeFind(text)) return [];
  const words = String(text).trim().toLowerCase().split(/\s+/).filter(Boolean);
  const out: { r: T; s: number; i: number }[] = [];
  rows.forEach((r, i) => {
    const names = [r.name, r.title.split("::").pop() || r.title].map((n) => n.toLowerCase()).filter(Boolean);
    let s = 0;
    for (const w of words) {
      const best = Math.min(...names.map((n) => nameWordScore(n, w)).map((x) => (x < 0 ? Infinity : x)));
      if (best === Infinity) return;
      s += best;
    }
    out.push({ r, s, i });
  });
  return out.sort((a, b) => a.s - b.s || a.i - b.i).map((x) => x.r);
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
  // A part named as its page says it once (judge 9, finding 6: "Settings ›
  // Updates · Updates").
  const parts = String(entryLabel || "")
    .split(" → ")
    .filter((p, i, all) => i === 0 || p.trim().toLowerCase() !== all[i - 1].trim().toLowerCase());
  const [screen, ...rest] = parts;
  return "Settings › " + screen + (rest.length ? " · " + rest.join(" · ") : "");
}

export type FootState = "list" | "many" | "sent";

/** The footer's words (SPEC §5.6), keys written the platform's way. */
export function footerWords(state: FootState, mac: boolean): string {
  const words =
    state === "sent"
      ? "Esc closes · Undo stays a few seconds"
      : state === "many"
        ? "Enter sends each to the session it is about, or starts one · Shift+Enter new line · Tab sends it all to one place · Esc close"
        : "↑↓ move · Enter open · Shift+Enter new line · Tab destinations · Esc close";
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
