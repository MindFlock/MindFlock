/** The few words the page puts together itself, from what the server sent:
 * no state, count or reason is worked out here (PROJECTS-API.md "What a
 * page must know"). Pure, so the tests read them without a page. */

import { stateWord } from "../../words";
import type { Count, ListRow, ProjectState, ProofKind, StatementState, StateWord, Summary } from "./projectsApi";

/** A state word's tone: Stuck is the one red, waiting on you (or on you to
 * say what done is) amber, Done green, the rest neutral. */
export type Tone = "danger" | "attn" | "done" | "plain";

export function toneOf(word: StateWord | string | undefined): Tone {
  if (word === "stuck") return "danger";
  if (word === "you" || word === "no_finish") return "attn";
  if (word === "done") return "done";
  return "plain";
}

/** A statement's dot. */
export function dotTone(s: StatementState | string): "done" | "danger" | "attn" | "todo" {
  if (s === "true") return "done";
  if (s === "false") return "danger";
  if (s === "unchecked_since_deploy") return "attn";
  return "todo";
}

/** "4 of 6 true", "4 of 6 proposed points" while nobody has agreed, "No
 * finish line yet" with none. Never a percentage. */
export function countWords(c: Count | undefined): string {
  if (!c || !c.of) return "No finish line yet";
  if (c.proposed) return `${c.true} of ${c.of} proposed points`;
  return `${c.true} of ${c.of} true`;
}

/** The count split for the row: the number bold, the rest quiet. */
export function countParts(c: Count | undefined): { n: string; rest: string } | null {
  if (!c || !c.of) return null;
  return { n: `${c.true} of ${c.of}`, rest: c.proposed ? "proposed" : "true" };
}

/** An age the server measured, in words ("12 min ago", "2 h ago", "3 d
 * ago"). Only used while the server sends no words of its own; it never
 * reads this computer's clock. */
export function ageWords(ageS: number | undefined | null): string {
  const s = Math.max(0, Math.floor(Number(ageS) || 0));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

/** When a row was last touched: the server's words, else its age. */
export function touchedWords(r: Pick<ListRow, "touched_words" | "touched_age_s" | "touched_at">): string {
  if (r.touched_words) return r.touched_words;
  if (!r.touched_at) return "";
  return ageWords(r.touched_age_s);
}

/** "For Sam.", "For Sam and Priya.", "" for nobody. */
export function forWords(names: readonly string[] | undefined): string {
  const n = (names || []).filter(Boolean);
  if (!n.length) return "";
  return "For " + andList(n) + ".";
}

export function andList(items: readonly string[]): string {
  if (items.length <= 1) return items[0] || "";
  return items.slice(0, -1).join(", ") + " and " + items[items.length - 1];
}

/** What would count as proof, in words. */
export const KIND_WORDS: Record<ProofKind, string> = {
  merged: "merged",
  deployed: "deployed",
  checked_live: "checked live",
  you_said: "you say it works",
  test: "a test passes",
};

/** "Proof needed: deployed and checked live", "" when nothing is missing. */
export function proofNeeded(missing: readonly string[] | undefined): string {
  const m = (missing || []).map((k) => KIND_WORDS[k as ProofKind] || k.replace(/_/g, " "));
  return m.length ? "Proof needed: " + andList(m) : "";
}

/** The summary line under the title: the non-zero counts, slipping first. */
export function summaryParts(s: Summary | undefined): { key: string; n: number; words: string; note?: string; tone: Tone }[] {
  if (!s) return [];
  const out: { key: string; n: number; words: string; note?: string; tone: Tone }[] = [];
  const add = (key: string, n: number | undefined, one: string, many: string, tone: Tone, note?: string) => {
    if (n && n > 0) out.push({ key, n, words: n === 1 ? one : many, tone, note });
  };
  add("stuck", s.stuck, "stuck", "stuck", "danger", "(nobody’s move)");
  add("you", s.you, "waits on you", "wait on you", "attn");
  add("no_finish", s.no_finish, "needs a finish line", "need a finish line", "attn");
  add("other", s.other, "waits on someone else", "wait on someone else", "plain");
  add("track", s.track, "on track", "on track", "plain");
  add("done", s.done_week, "done this week", "done this week", "plain");
  return out;
}

/** The state's label, with the server's words; a missing one says the word. */
/** "If you don't answer: nothing happens, it waits." from the card's
 *  if_no_answer (the server's sentence, or an older server's few words). */
export function ifNoAnswerWords(v: string | { text: string } | null | undefined): string {
  const t = (typeof v === "string" ? v : v?.text || "").trim();
  if (!t) return "If you don\u2019t answer: nothing happens, it waits.";
  const s = t.charAt(0).toLowerCase() + t.slice(1);
  return "If you don\u2019t answer: " + (/[.!?]$/.test(s) ? s : s + ".");
}

export function stateLabel(st: ProjectState | undefined): string {
  if (!st) return "";
  if (st.label) return st.label;
  return { done: "Done", you: "Waiting on you", other: "Waits on someone else", track: "On track", no_finish: "No finish line yet", stuck: "Stuck" }[st.word] || "";
}

/** The phone pill's and the bar's words: "7 projects · 3 wait on you". */
export function pillWords(total: number, you: number): string {
  const head = total === 1 ? "1 project" : `${total} projects`;
  if (!you) return head;
  return `${head} · ${you} ${you === 1 ? "waits" : "wait"} on you`;
}

/** The proof kinds a typed point gets when the person adds one: the same as
 * the points beside it, else "you say it works", so it is always provable. */
export function kindsForNew(neighbours: readonly { proof_kinds: ProofKind[] }[]): ProofKind[] {
  const seen = new Set<ProofKind>();
  for (const s of neighbours) for (const k of s.proof_kinds || []) seen.add(k);
  return seen.size ? Array.from(seen) : ["you_said"];
}

/** "1 session", "3 sessions". */
export function sessionsWords(n: number): string {
  return n === 1 ? "1 session" : `${n} sessions`;
}

/** The word beside "Now": moving, stuck, waiting on you, idle, done. */
export function nowWord(kind: string | undefined): string {
  return { moving: stateWord("moving"), stuck: "Stuck", waiting: "Now", idle: stateWord("idle"), done: "Done" }[kind || ""] || "";
}

