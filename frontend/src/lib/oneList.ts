/** Needs you is one list (SPEC §6.4, T-173): the server's.
 *
 * `GET /api/decisions` holds every card that waits on you, one per session,
 * each in one of four groups, and THE count (backend core/needs_you). Every
 * number that says what needs you prints that count: the lower bar's tab and
 * its tooltip, the bell's first line, the list head and its group headings,
 * the page head. Nothing here counts cards of its own; the server's list is
 * refetched whenever it changes (`decisions.changed`, with the new count in
 * the event, so the number moves before the refetch lands).
 *
 * The one thing done here: an answer given in this window takes its card
 * off the numbers at once (`noteAnswered`), until the server's list catches
 * up or ANSWERED_HOLD_MS pass — so answering drops every number by one
 * within a second, not at the next poll.
 *
 *   useOneList()          → OneList | null   the list as served (null: not
 *                                            read yet, or an older server)
 *   useOneCount()         → OneCount | null  count, groups, head, parts,
 *                                            answers in this window taken off
 *   refsOf(card)          → string[]         what a card of the web's own is
 *                                            about, to find the server's
 *   serverOrder(...)      → the web's cards in the server's order and groups
 *   nextInGroup(...)      → the card after an answer: the next one in the
 *                                            same group (SPEC §6.3)
 *
 * Pure helpers first, for vitest in node. */

import { useEffect, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { queryClient, type EventEnvelope } from "../state/queries";
import { GROUPS, GROUP_IDS, type GroupId } from "../words";

/** A band as the server names it (`card.band`). */
export type Band = "blocked" | "trouble" | "to_check" | "yours";

/** The bands in the list's order, from the words table. */
export const BAND_ORDER: readonly Band[] = GROUP_IDS.map((g) => GROUPS[g].band as Band);

/** The group a band is. */
export function groupOfBand(band: string): GroupId | null {
  return GROUP_IDS.find((g) => GROUPS[g].band === band) || null;
}

/** A card as `GET /api/decisions` serves it: what a list row draws. */
export interface ServerCard {
  id: string;
  kind: string;
  glyph: string;
  band: Band;
  session: { title: string; lead?: string; agent?: string; device?: string } | null;
  subject: string;
  since: number;
  age_text?: string;
  headline: string;
  /** The row's few words ("Agent closed"). */
  short: string;
  /** An ask card's answer block model (backend core/answer_block.py):
   * every answer the terminal offers, with what each one allows. */
  answer?: unknown;
  /** The card's paragraph (backend core.decisions_story): what it was asked
   * to do, what it did or wants and why, what Yes and No each do. Absent
   * from an older server. */
  story?: string;
  /** Where the paragraph came from: report · reply · model · facts. */
  story_from?: string;
  /** What the work is, in a few words ("Export invoices as CSV"). */
  topic?: string;
  /** What it is about: "session:<title>", "todo:<id>", "unattended:<key>",
   * else "card:<id>". */
  ref: string;
  /** Its Yes: `outward` (sends work out: never plain Y) and `careful` (no
   * key at all) are the server's, never guessed here (lib/outwardKeys). */
  yes?: { label: string; effect: string; op: string; outward?: boolean; careful?: boolean; note_optional?: boolean } | null;
  no?: { label: string; effect: string; op: string; note_required?: boolean } | null;
  look_at?: { text: string; kind?: "command" | "file" } | null;
  extras?: Array<{ label: string; op: string; key?: string; outward?: boolean; text?: string }>;
  /** A card to check: the whole review (SPEC §6.1.1, backend core.carry). */
  review?: ServerReview | null;
  /** A plan waiting for a go: the plan itself (backend core.plan_card). */
  plan?: import("../api/types").DialogPlan | null;
  /** A prompt MindFlock could not read yet: no Yes / No, the answer is in
   * the session. Read a moment later, it is the same question. */
  unreadable?: boolean;
  /** The work can't leave this computer (backend core.remote_gap, judge 7
   * daily 2): the repository has no remote, or nobody is signed in to push.
   * The card's Yes is then what can be done (Skip this stop, Run it again
   * once signed in, Commit), never "Please fix it" or "pushes it". */
  gap?: ServerGap | null;
  /** What the session's line says while this is its card (backend
   * core.decisions `session_line`, judge 8 daily 5): "PR didn't open",
   * "Landed", "Ready for a PR". The sidebar and the phone's list say it, so
   * a line is never calmer than its card. */
  line?: CardLine | null;
  /** Code MindFlock held back (backend core/setup_trust): the request, the
   * hash of the text the card shows (sent back with every answer), and when
   * there is nothing to approve, why. */
  trust?: ServerTrust | null;
  /** The folds the server built ("What would run": the exact text). */
  folds?: Array<{ id: string; title: string; body: string; exact?: boolean }>;
  /** The project its session serves (backend core.projects
   * `project_line_for`, w150): absent when it serves none, and on an older
   * computer's card. */
  project?: ProjectLine | null;
  /** What happens if nobody answers, a whole sentence ("Nothing happens, it
   * waits. Point 5 waits with it, and so does Sam."). */
  if_no_answer?: { text: string } | null;
}

/** A card's project line (w150 `project`). `statement` is null while the
 * project has no finish line; `proposed` while its finish line isn't agreed. */
export interface ProjectLine {
  id: string;
  name: string;
  /** The finish line isn't agreed yet: the server sends how many points are
   * proposed (0 none), an older one a flag. */
  proposed?: boolean | number;
  statement?: { id: string; n: number; of: number; text: string } | null;
  /** What waits behind it, in a sentence or two ("" none known). */
  behind?: string;
  /** The project's state as the Projects page says it, in sentence case
   * ("Stuck", "Waiting on you", "No finish line yet", "On track", "Done 30
   * Dec"), when served (backend core/projects `_line_index`). */
  state?: string;
  /** The same state as a word to colour by: stuck, you, other, no_finish,
   * on_track, done. */
  state_word?: string;
  /** The project's place on the page: lower first (most waits behind it). */
  rank?: number;
}

/** A served card's `trust` (backend core/decision_kinds `trust_card`). */
export interface ServerTrust {
  id: string;
  hash: string;
  kind: string;
  /** Said over a card whose text changed while it was shown. */
  changed_line?: string;
  /** No Approve: why (its folder couldn't be read). */
  no_approve?: string;
}

/** A session's line as its card decided it. `state` is a state id of the
 * words table. */
export interface CardLine {
  state: "failed" | "review" | "landed";
  word: string;
}

/** The line `title`'s card decided, or null: no card for it, or one that
 * decides nothing (a question says itself on the row already). Pure. */
export function cardLineOf(list: Pick<OneList, "cards"> | null | undefined, title: string): CardLine | null {
  if (!list || !title) return null;
  const c = list.cards.find((x) => x.session?.title === title && !x.session?.device);
  const l = c?.line;
  return l && l.word && (l.state === "failed" || l.state === "review" || l.state === "landed") ? l : null;
}

/** Why work can't leave this computer, as the server says it. */
export interface ServerGap {
  kind: "no_remote" | "no_sign_in" | string;
  name: string;
  /** "acme-api has no remote". */
  why: string;
  /** "acme-api has no remote, so it stops at commit". */
  says: string;
  /** What a person can do about it. */
  how: string;
}

/** One check that ran for the work: passed, failed, or not known / still
 * running (`passed: null`). */
export interface ServerCheck {
  name: string;
  detail: string;
  passed: boolean | null;
  running?: boolean;
}

/** The review block of a card to check (backend decisions `_review_card`):
 * what changed, the checks, the overlap, and how far its Yes goes — `far`
 * and the words on the button come from the same code that carries it out
 * (core.carry), and the press sends them back to be checked. */
export interface ServerReview {
  files: Array<{ path: string; added: number; removed: number }>;
  diff?: { files: number; added: number; removed: number };
  checks: ServerCheck[];
  /** "all 2 passed" · "1 of 2 failed" · "1 still running". */
  checks_head?: string;
  overlap?: { path: string; sessions: string[] } | null;
  /** "" mark it reviewed · commit · push · pr · merge. */
  far: string;
  /** The words after the chip: "acme-api's rule", "this card only". */
  far_rule: string;
  far_source?: "card" | "project" | "default" | "before" | "closed" | "half" | string;
  /** The five ends; empty when the chip can't change. */
  far_options: Array<{ id: string; label: string }>;
  project?: string;
  project_name?: string;
  /** A carry that stopped half way: what was done, what is left. */
  half?: { done: string[]; rest: string[]; reason: string } | null;
  review_id?: string;
  branch?: string;
  base?: string;
}

export interface OneGroup {
  id: GroupId;
  band: Band;
  heading: string;
  short: string;
  count: number;
}

/** One answer of Your answers (backend core/needs_you). */
export interface ServerAnswer {
  id: string;
  at: number;
  card: string;
  ref: string;
  kind: string;
  session: string;
  subject: string;
  asked: string;
  said: string;
  outcome: string;
  note: string;
  op: string;
  source: string;
  undone: boolean;
  /** What the answer set in motion, step by step, until its point is true
   * (backend core/projects `answers_after`); absent when nothing is known. */
  after?: AfterStep[];
}

/** One step of what an answer set in motion (w150 `after`). */
export interface AfterStep {
  text: string;
  state: "done" | "now" | "next";
  /** When it was done (seconds), on a done step. */
  at?: number;
}

/** A file two live sessions change now (backend core/overlap): card or not. */
export interface OneOverlap {
  path: string;
  sessions: string[];
}

export interface OneList {
  /** Every file two live sessions change now (T-178); absent from an older server. */
  overlaps?: OneOverlap[];
  count: number;
  counts: Record<Band, number>;
  groups: OneGroup[];
  head: string;
  parts: string;
  cards: ServerCard[];
}

export interface OneCount {
  count: number;
  counts: Record<Band, number>;
  groups: OneGroup[];
  head: string;
  parts: string;
}

// --- Pure ---------------------------------------------------------------------------

function zero(): Record<Band, number> {
  return { blocked: 0, trouble: 0, to_check: 0, yours: 0 };
}

/** The four groups for these counts, in the list's order. */
export function groupsOf(counts: Partial<Record<string, number>>): OneGroup[] {
  return GROUP_IDS.map((g) => ({
    id: g,
    band: GROUPS[g].band as Band,
    heading: GROUPS[g].word,
    short: GROUPS[g].short,
    count: Math.max(0, Math.floor(Number(counts[GROUPS[g].band]) || 0)),
  }));
}

/** "5 waiting · 3 stopped · 3 to check · 1 from your list", a group with
 * nothing left out (the server's `parts`, for counts the event carried). */
export function partsOf(counts: Partial<Record<string, number>>): string {
  return groupsOf(counts)
    .filter((g) => g.count > 0)
    .map((g) => g.count + " " + g.short)
    .join(" · ");
}

/** "Needs you 12 · 5 waiting · 3 stopped · 3 to check · 1 from your list". */
export function headOf(counts: Partial<Record<string, number>>): string {
  const total = groupsOf(counts).reduce((a, g) => a + g.count, 0);
  const parts = partsOf(counts);
  return "Needs you " + total + (parts ? " · " + parts : "");
}

/** What a body of `GET /api/decisions` is, or null when it is not one this
 * file can read (an older server sends no `groups`). */
export function parseList(body: unknown): OneList | null {
  const b = (body && typeof body === "object" ? body : {}) as Partial<OneList>;
  if (typeof b.count !== "number" || !Array.isArray(b.groups) || !Array.isArray(b.cards)) return null;
  const counts = { ...zero(), ...(b.counts || {}) } as Record<Band, number>;
  return {
    count: b.count,
    counts,
    groups: groupsOf(counts),
    head: typeof b.head === "string" ? b.head : headOf(counts),
    parts: typeof b.parts === "string" ? b.parts : partsOf(counts),
    cards: b.cards.filter((c): c is ServerCard => !!c && typeof c === "object" && typeof (c as ServerCard).id === "string"),
    ...(Array.isArray(b.overlaps)
      ? { overlaps: b.overlaps.filter((o): o is OneOverlap => !!o && typeof o.path === "string" && Array.isArray(o.sessions)).map((o) => ({ path: o.path, sessions: o.sessions.map(String) })) }
      : {}),
  };
}

/** The list with the counts a `decisions.changed` event carried: the numbers
 * move now; the cards follow with the refetch. */
export function withEventCounts(list: OneList, data: Record<string, unknown> | null | undefined): OneList {
  const c = data && typeof data.counts === "object" && data.counts ? (data.counts as Record<string, number>) : null;
  if (!c || typeof data?.count !== "number") return list;
  const counts = { ...zero(), ...c } as Record<Band, number>;
  return { ...list, count: data.count as number, counts, groups: groupsOf(counts), head: headOf(counts), parts: partsOf(counts) };
}

/** The count with the cards answered in this window (`answered`: refs or card
 * ids) taken off while the server still lists them. Pure. */
export function countOf(list: OneList, answered: ReadonlySet<string>): OneCount {
  const counts = { ...list.counts };
  let count = list.count;
  if (answered.size) {
    for (const c of list.cards) {
      if (!answered.has(c.ref) && !answered.has(c.id)) continue;
      if (counts[c.band] > 0) counts[c.band] -= 1;
      count = Math.max(0, count - 1);
    }
  }
  if (count === list.count) return { count, counts, groups: list.groups, head: list.head, parts: list.parts };
  return { count, counts, groups: groupsOf(counts), head: headOf(counts), parts: partsOf(counts) };
}

/** A card of the web's own (lib/decisions), as far as finding the server's
 * card for the same thing needs it. */
export interface Matchable {
  key: string;
  title: string;
  todo?: { id: string };
  group?: { titles: string[] };
}

/** Every ref the server could give the same thing: its session (each
 * session of a card for several), its to-do, its scheduled run. */
export function refsOf(card: Matchable): string[] {
  const out: string[] = [];
  if (card.title) out.push("session:" + card.title);
  for (const t of card.group?.titles || []) out.push("session:" + t);
  if (card.todo?.id) out.push("todo:" + card.todo.id);
  if (card.key.startsWith("unattended:")) out.push("unattended:" + card.key.slice("unattended:".length).split("@")[0]);
  // A card the server built and the web draws from its copy (an overlap).
  if (card.key.startsWith("card:")) out.push(card.key);
  return out;
}

/** The server's card for a card of the web's own, or null. */
export function serverCardFor(card: Matchable, cards: readonly ServerCard[]): ServerCard | null {
  const refs = new Set(refsOf(card));
  return cards.find((c) => refs.has(c.ref)) || null;
}

/** The web's card for a server card (a click on its row), or null: the
 * copy drawn from that very card first (`card:<id>`), else one about the
 * same thing. */
export function ownCardFor<T extends Matchable>(server: Pick<ServerCard, "ref"> & { id?: string }, cards: readonly T[]): T | null {
  return (server.id ? cards.find((c) => c.key === "card:" + server.id) : undefined) || cards.find((c) => refsOf(c).includes(server.ref)) || null;
}

/** The web's cards in the server's order: a card the server lists takes its
 * place and its group; one it does not list keeps `ownGroup` and comes after
 * the server's cards of that group, in the order it came. Pure, stable. */
/** The web's kinds of card an agent waits on (its prompt, its question). */
const WAITS_KINDS: ReadonlySet<string> = new Set(["permission", "choice", "question", "plan_prompt"]);

export function serverOrder<T extends Matchable>(
  cards: readonly T[],
  server: readonly ServerCard[],
  ownGroup: (c: T) => GroupId
): Array<{ card: T; group: GroupId }> {
  const at = new Map<string, number>();
  server.forEach((c, i) => {
    if (!at.has(c.ref)) at.set(c.ref, i);
  });
  return cards
    .map((card, i) => {
      const hit = refsOf(card).map((r) => at.get(r)).filter((x): x is number => x !== undefined);
      const pos = hit.length ? Math.min(...hit) : Infinity;
      let group = pos < Infinity ? groupOfBand(server[pos].band) || ownGroup(card) : ownGroup(card);
      // An agent that waits on you comes first (walk F10): its ask is in the
      // first group even while the server's card for that session is still
      // another one (a check card; the ask not listed yet).
      const kind = (card as { kind?: string }).kind || "";
      if (WAITS_KINDS.has(kind)) group = GROUP_IDS[0];
      return { card, group, g: GROUP_IDS.indexOf(group), pos, i };
    })
    .sort((a, b) => a.g - b.g || a.pos - b.pos || a.i - b.i)
    .map(({ card, group }) => ({ card, group }));
}

/** The card to show after `answered` (SPEC §6.3): the next one in the same
 * group after where it was, else the first left in that group, else ""
 * (the deck's own first card). `order` is the deck before the answer. */
export function nextInGroup<T extends { key: string }>(
  order: readonly T[],
  answered: string,
  groupOf: (c: T) => string,
  gone: (key: string) => boolean = () => false
): string {
  return sameGroupQueue(order, answered, groupOf, gone)[0]?.key || "";
}

/** Every card of the answered card's group in the order `nextInGroup` tries
 * them: after where it was, then before. Taken at the press. */
export function sameGroupQueue<T extends { key: string }>(
  order: readonly T[],
  answered: string,
  groupOf: (c: T) => string,
  gone: (key: string) => boolean = () => false
): T[] {
  const at = order.findIndex((c) => c.key === answered);
  if (at < 0) return [];
  const g = groupOf(order[at]);
  const same = (c: T) => c.key !== answered && !gone(c.key) && groupOf(c) === g;
  return [...order.slice(at + 1).filter(same), ...order.slice(0, at).filter(same)];
}

/** The deck as it is walked: the card on top, then the rest of its group in
 * the order an answer takes them (`sameGroupQueue` over `order`), then the
 * others as they were. So "Next:", Not now and an answer all go to the same
 * card (judge 10 daily, finding 10: "Next: mac-mini", and Y went to
 * api-docs — a door's card sat mid-group, and the deck went on from the
 * list's first card while an answer went on in the group). `rear`: cards
 * put off with Not now, which stay at the back. */
export function groupNext<T extends { key: string }>(
  deck: readonly T[],
  order: readonly { key: string }[],
  groupOf: (key: string) => string,
  rear: ReadonlySet<string> = new Set()
): T[] {
  const top = deck[0];
  if (!top) return [];
  const byKey = new Map(deck.slice(1).map((c) => [c.key, c] as const));
  const pull = sameGroupQueue(order, top.key, (c) => groupOf(c.key), (k) => !byKey.has(k) || rear.has(k));
  if (!pull.length) return deck.slice();
  const pulled = new Set(pull.map((c) => c.key));
  return [top, ...pull.map((c) => byKey.get(c.key)!), ...deck.slice(1).filter((c) => !pulled.has(c.key))];
}

/** The card to bring up once an answered card has flown off (SPEC §6.3).
 * `queue` is `sameGroupQueue` taken at the press: by the end of the flight
 * the answered card may have left the deck (its session's list dropped it),
 * and the next of its group can no longer be read from the deck alone. The
 * first of the queue still in the deck wins — by key, or by its session
 * and kind when its key changed (a prompt read again). null: the group is done, and
 * the deck's own first card (the next group) comes up. */
export function nextAfterAnswer<T extends { key: string; title?: string; kind?: string }>(
  queue: readonly T[],
  now: readonly T[],
  gone: (key: string) => boolean = () => false
): { key: string; title: string } | null {
  for (const c of queue) {
    if (gone(c.key)) continue;
    const hit = now.find((x) => x.key === c.key) || (c.title ? now.find((x) => x.title === c.title && x.kind === c.kind && !gone(x.key)) : undefined);
    if (hit) return { key: hit.key, title: hit.title || "" };
  }
  return null;
}

// --- The live list ------------------------------------------------------------------

export const ONE_LIST_KEY = ["decisions", "one-list"] as const;
/** Your answers' query key (components/decisions/History): under the one
 * list's, so the same refetch that follows `decisions.changed` reads it. */
export const ANSWERS_KEY = [...ONE_LIST_KEY, "answers"] as const;
/** How long after an answer Your answers reads the server's record again,
 * for a record written a moment after the answer's reply. */
export const ANSWERS_AGAIN_MS = 1500;

/** An answer was given (here, from a card, a tile or the corner): Your
 * answers, open or not, reads the server's record now and once more a
 * moment later, so the new row shows while the page is open (newcomer
 * judge 4, finding 9). No list event comes when the card stays the same. */
export function refreshAnswers(): void {
  void queryClient.invalidateQueries({ queryKey: ANSWERS_KEY });
  setTimeout(() => void queryClient.invalidateQueries({ queryKey: ANSWERS_KEY }), ANSWERS_AGAIN_MS);
}
/** How long an answer given here stays off the numbers if the server's list
 * never drops its card (it was refused, or it came back). */
export const ANSWERED_HOLD_MS = 15_000;

async function fetchList(): Promise<OneList | null> {
  try {
    return parseList(await api("/api/decisions"));
  } catch {
    return null;
  }
}

let bridged = false;
/** `decisions.changed` → the new count now, the cards on the refetch. */
function bridgeEvents(): void {
  const ev = typeof window === "undefined" ? undefined : window.mindflock?.events;
  if (bridged || !ev) return;
  bridged = true;
  ev.subscribe("decisions.changed", (env: EventEnvelope) => {
    const cur = queryClient.getQueryData<OneList | null>(ONE_LIST_KEY);
    if (cur) queryClient.setQueryData(ONE_LIST_KEY, withEventCounts(cur, env.data));
    void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY });
  });
  // An answer given anywhere — a card here, the session's terminal, another
  // browser, the phone, another computer (backend _announce_answered) — takes
  // that session's waiting card off the numbers now, in every window; the
  // list's own refetch follows. Replays (history after a reconnect) only
  // refetch.
  ev.subscribe("session.answered", (env: EventEnvelope) => {
    const title = String(env?.session || "");
    if (!title || (typeof ev.isReplay === "function" && ev.isReplay(env))) return;
    noteSessionAnswered(title);
  });
}

/** The server's list (null until read, or from a server without it). */
export function useOneList(): OneList | null {
  useEffect(bridgeEvents, []);
  const q = useQuery({
    queryKey: ONE_LIST_KEY,
    queryFn: fetchList,
    staleTime: 5_000,
    // The event is the signal; this is only the net under a lost socket.
    refetchInterval: 60_000,
  });
  return q.data || null;
}

/** The cards the list holds for these refs: what an answer about them takes
 * off. The card, never its session: the session's next card (a route's next
 * stop, the agent's next question) is a new one, and counts. Pure. */
export function answeredCards(refs: readonly string[], list: OneList | null): string[] {
  return (list?.cards || []).filter((c) => refs.includes(c.ref) || refs.includes(c.id)).map((c) => c.id);
}

// Answers given in this window, by the server card's id → when, what they
// were about, and the web card they answered.
const answeredAt = new Map<string, { at: number; refs: readonly string[] }>();
// The web cards noted, by key → when: an answer is noted as its card leaves
// and again as it is written down, and the second must not take off the card
// that came after it.
const notedKeys = new Map<string, number>();
const answeredSubs = new Set<() => void>();
let answeredSnap: ReadonlySet<string> = new Set();

function publishAnswered(): void {
  answeredSnap = new Set(answeredAt.keys());
  for (const f of [...answeredSubs]) f();
}

/** An answer was given here: take its card off the numbers now. `refs` are
 * what the card is about (`refsOf`), or the server card's id; `key` is the
 * web's card, so one answer noted twice counts once. */
export function noteAnswered(refs: readonly string[], key = "", now = Date.now()): void {
  if (!refs.length) return;
  for (const [k, at] of notedKeys) if (now - at > ANSWERED_HOLD_MS) notedKeys.delete(k);
  if (key && notedKeys.has(key)) return;
  if (key) notedKeys.set(key, now);
  for (const id of answeredCards(refs, queryClient.getQueryData<OneList | null>(ONE_LIST_KEY) || null)) answeredAt.set(id, { at: now, refs });
  publishAnswered();
  void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY });
  setTimeout(() => forgetAnswered(), ANSWERED_HOLD_MS + 50);
}

/** Sessions whose question goes on to a next step here, by title → when that
 * step was answered (the owner's try of update 2b). The server says
 * `session.answered` for a step too; while it goes on here, its card stays
 * listed, so the deck keeps it for the next step. Marked at the press,
 * before the answer goes: the event can come before the answer's reply. */
const stepsGoOn = new Map<string, number>();
/** How long a step's mark covers the server's word for it (ms). */
export const STEP_GOES_ON_MS = 5_000;
export function noteStepGoesOn(title: string, now = Date.now()): void {
  if (title) stepsGoOn.set(title, now);
}

/** `title`'s prompt was answered (anywhere): its WAITING card — the one
 * listed now, never a newer prompt's card, never its card to check — is off
 * the numbers until the server's list drops it (or the hold lapses). */
export function noteSessionAnswered(title: string, now = Date.now()): void {
  const step = stepsGoOn.get(title);
  if (step !== undefined && now - step < STEP_GOES_ON_MS) return;
  const list = queryClient.getQueryData<OneList | null>(ONE_LIST_KEY) || null;
  const ref = "session:" + title;
  const ids = (list?.cards || []).filter((c) => c.ref === ref && c.band === "blocked").map((c) => c.id);
  if (!ids.length) return;
  for (const id of ids) answeredAt.set(id, { at: now, refs: [ref] });
  publishAnswered();
  // No read of its own: the server's decisions.changed re-reads the list as
  // it drops the card, and until then the answered set keeps it off.
  setTimeout(() => forgetAnswered(), ANSWERED_HOLD_MS + 50);
}

/** The answer was taken back (Undo) or refused: its card counts again. */
export function unnoteAnswered(refs: readonly string[], key = ""): void {
  let changed = false;
  if (key) notedKeys.delete(key);
  for (const [id, a] of answeredAt) if (refs.includes(id) || a.refs.some((r) => refs.includes(r))) changed = answeredAt.delete(id) || changed;
  if (changed) publishAnswered();
}

/** Drop what the server no longer lists, and what is older than the hold. */
export function forgetAnswered(list: OneList | null = queryClient.getQueryData<OneList | null>(ONE_LIST_KEY) || null, now = Date.now()): void {
  const listed = new Set((list?.cards || []).map((c) => c.id));
  let changed = false;
  for (const [id, { at }] of answeredAt) {
    if (now - at > ANSWERED_HOLD_MS || (list && !listed.has(id))) {
      answeredAt.delete(id);
      changed = true;
    }
  }
  if (changed) publishAnswered();
}

function subscribeAnswered(f: () => void): () => void {
  answeredSubs.add(f);
  return () => void answeredSubs.delete(f);
}

/** The answered cards' ids, outside React. */
export const answeredCardsNow = () => answeredSnap;

/** The server cards answered in this window, by id (the list strikes them). */
export function useAnsweredCards(): ReadonlySet<string> {
  return useSyncExternalStore(subscribeAnswered, answeredCardsNow, answeredCardsNow);
}

/** THE count, its groups and words, with answers given here taken off. */
/** The cards that still wait: the list's, less those answered in this
 * window (the same rule as `countOf`, so the rows and the number agree).
 * Pure. */
export function liveCards(list: Pick<OneList, "cards">, answered: ReadonlySet<string>): ServerCard[] {
  if (!answered.size) return list.cards.slice();
  return list.cards.filter((c) => !answered.has(c.ref) && !answered.has(c.id));
}

/** `liveCards` of the list as served, live (null: not read yet). */
export function useLiveCards(): ServerCard[] | null {
  const list = useOneList();
  const answered = useSyncExternalStore(subscribeAnswered, answeredCardsNow, answeredCardsNow);
  return list ? liveCards(list, answered) : null;
}

export function useOneCount(): OneCount | null {
  const list = useOneList();
  const answered = useSyncExternalStore(subscribeAnswered, answeredCardsNow, answeredCardsNow);
  useEffect(() => {
    if (list && answered.size) forgetAnswered(list);
  }, [list, answered]);
  return list ? countOf(list, answered) : null;
}
