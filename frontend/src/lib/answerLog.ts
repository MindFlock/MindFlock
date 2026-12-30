/** What you answered: a record kept in this browser.
 *
 * Answers are sent at the click, so the record is what stands in for an
 * undo of the ones that cannot be taken back (a permission Yes is already
 * with the agent): each answer is written down — what was asked, what you
 * said, to which session, when. Decisions' "Done" group is read from it,
 * so it survives a reload and a change of tab, and its History tab lists
 * it. Kept in localStorage (this browser only), newest first, at most
 * LOG_MAX entries and LOG_KEEP_MS old. The pure part is tested in node.
 *
 * Each answer is also written down on the server (POST
 * /api/decisions/answers, T-173): Your answers, the page of Needs you, reads
 * that record, so the desktop and the phone list the same answers; and the
 * answer takes its card off every Needs you number at once (lib/oneList
 * `noteAnswered`). */

import { api } from "../api/client";
import { noteAnswered, refreshAnswers, unnoteAnswered } from "./oneList";

export interface Answered {
  /** When, ms. */
  at: number;
  /** The session it went to ("" for an answer about no session). */
  title: string;
  /** What it was about when no session was ("mac-mini"). */
  subject?: string;
  /** What was asked, in the card's words. */
  want: string;
  /** What you said: the button's words. */
  answer: string;
  /** The card's key, so Done can tell it from a card that came back. */
  key: string;
  /** Where it was given. */
  from: "deck" | "list" | "popup" | "row" | "tile";
  /** Taken back with Undo (kept in the record, said so). */
  undone?: boolean;
  /** What came of it, when the surface knows ("PR #412 opened"). */
  outcome?: string;
  /** The words sent with it (a No's why). */
  note?: string;
}

export const LOG_MAX = 300;
export const LOG_KEEP_MS = 14 * 24 * 3600 * 1000;
/** How far back Decisions' Done group reads the record. */
export const DONE_KEEP_MS = 12 * 3600 * 1000;
const STORE = "mf-answer-log";

/** `list` with `a` first, old and extra entries dropped. Pure. */
export function withAnswer(list: readonly Answered[], a: Answered, now = a.at): Answered[] {
  return [a, ...list.filter((x) => now - x.at < LOG_KEEP_MS)].slice(0, LOG_MAX);
}

/** `list` with the newest entry for `key` marked undone. Pure. */
export function withUndone(list: readonly Answered[], key: string): Answered[] {
  const at = list.findIndex((x) => x.key === key && !x.undone);
  return at < 0 ? [...list] : list.map((x, i) => (i === at ? { ...x, undone: true } : x));
}

/** What a stored value holds: only well-formed entries. Pure. */
export function parseLog(raw: string | null | undefined): Answered[] {
  try {
    const v = JSON.parse(raw || "[]");
    if (!Array.isArray(v)) return [];
    return v.filter((x): x is Answered => !!x && typeof x === "object" && typeof x.at === "number" && typeof x.answer === "string" && typeof x.key === "string");
  } catch {
    return [];
  }
}

/** The Done group after a reload: the answers of the last DONE_KEEP_MS that
 * were not undone, newest last (the order they were given), one per card. */
export function doneFromLog(list: readonly Answered[], now: number): Answered[] {
  const seen = new Set<string>();
  const out: Answered[] = [];
  for (const a of list) {
    if (a.undone || now - a.at > DONE_KEEP_MS || seen.has(a.key)) continue;
    seen.add(a.key);
    out.push(a);
  }
  return out.reverse();
}

/** "14:02" today, "Mon 14:02" this week, else the date. */
export function answeredWhen(at: number, now: number): string {
  const d = new Date(at);
  const hm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  const sameDay = new Date(now).toDateString() === d.toDateString();
  if (sameDay) return hm;
  if (now - at < 6 * 24 * 3600 * 1000) return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getDay()] + " " + hm;
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0") + " " + hm;
}

// --- The stored record --------------------------------------------------------

let cache: Answered[] | null = null;
const subs = new Set<() => void>();

function load(): Answered[] {
  if (cache) return cache;
  try {
    cache = parseLog(typeof localStorage === "undefined" ? null : localStorage.getItem(STORE));
  } catch {
    cache = [];
  }
  return cache;
}

function save(next: Answered[]): void {
  cache = next;
  try {
    localStorage.setItem(STORE, JSON.stringify(next));
  } catch {
    // Private mode, a full store: the record lasts this page.
  }
  subs.forEach((f) => f());
}

export function answerLog(): readonly Answered[] {
  return load();
}

/** What an answer is about, for the Needs you numbers (lib/oneList refs). */
export function answerRefs(a: Pick<Answered, "title" | "key">): string[] {
  const out = a.title ? ["session:" + a.title] : [];
  if (a.key.startsWith("unattended:")) out.push("unattended:" + a.key.slice("unattended:".length).split("@")[0]);
  return out;
}

/** The server's record of it (Your answers). Never throws. */
function tellServer(body: Record<string, unknown>): void {
  if (typeof window === "undefined") return;
  try {
    void api("/api/decisions/answers", { method: "POST", json: body }).then(refreshAnswers, () => {});
  } catch {
    // The browser record still has it.
  }
}

/** Did the server write this answer down itself? A server card's answer
 * (`card:<id>`, sent to `POST /api/decisions/{id}/{op}`) is recorded there,
 * with its subject: sending it again listed it twice in Your answers, the
 * second time as "Your list". Pure. */
export function serverKept(key: string): boolean {
  return key.startsWith("card:");
}

/** `kept`: the answer went through `POST /api/decisions/{id}/{op}` (a served
 * card's own op), which wrote it down already: one Skip listed twice in Your
 * answers, once with its result and once without (judge 11, finding 8).
 * `goesOn`: a step of a question with another step after it — written down,
 * but its session still waits on the next step, so its card stays on the
 * numbers and on the deck (the hold follows it to that step); the last step
 * takes it off. */
export function logAnswer(a: Omit<Answered, "at"> & { at?: number; kept?: boolean; goesOn?: boolean }): void {
  const { kept, goesOn, ...rest } = a;
  const at = rest.at ?? Date.now();
  save(withAnswer(load(), { ...rest, at }, at));
  if (!goesOn) noteAnswered(answerRefs(rest), rest.key, at);
  refreshAnswers();
  if (kept || serverKept(rest.key)) return;
  tellServer({ said: a.answer, card: a.key, session: a.title, subject: a.subject || "", note: a.note || "", asked: a.want, outcome: a.outcome || "", ref: answerRefs(a)[0] || "" });
}

export function markUndone(key: string): void {
  const hit = load().find((x) => x.key === key && !x.undone);
  save(withUndone(load(), key));
  if (hit) unnoteAnswered(answerRefs(hit), key);
  tellServer({ card: key, undone: true });
}

export function subscribeAnswers(f: () => void): () => void {
  subs.add(f);
  return () => void subs.delete(f);
}
