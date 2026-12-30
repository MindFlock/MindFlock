/** Home's server contract, version 1 (~/mindflock-v1/v1/build/HOME-API.md,
 * owned by home-server): the shapes GET /api/home and WS /api/home/live send,
 * and the pure helpers every Home surface reads them with. No React here, so
 * the sidebar's row (in app.js) and the pane (in the lazy chunk) share it. */

export type HomeVia = "home" | "quick" | "new" | "phone";
export type HomeMode = "auto" | "new" | "ask";
export type EntryState = "needs_you" | "working" | "done" | "failed";

/** Dispatch's place object, passed back untouched in move / pick. */
export interface HomePlace {
  kind: string;
  title?: string;
  device?: string;
  repo_path?: string;
  [k: string]: unknown;
}

export type LegState =
  | "waiting"
  | "later"
  | "held"
  | "sending"
  | "sent"
  | "queued"
  | "failed"
  | "undoing"
  | "stopping"
  | "undone";

export type LegKind = "session" | "new" | "idea" | "schedule" | "ticket" | "remind" | "home";

export type SessionState = "working" | "idle" | "asks" | "asleep" | "closed" | "done";

export interface HomeLeg {
  id: string;
  text: string;
  kind: LegKind;
  session: string | null;
  computer: string | null;
  this_computer: boolean;
  batch?: string | null;
  piece?: string | null;
  sent_by?: string | null;
  state: LegState;
  seconds_left?: number | null;
  /** The page's own: when a waiting leg goes, in epoch seconds, from
   * seconds_left as it arrived (the server doesn't push every second). */
  goes_at?: number;
  why?: string | null;
  named?: boolean;
  /** A held part's places, best first, each with the router's reason
   * (`to.why`). */
  choices?: Array<{ label: string; to: HomePlace & { why?: string } }> | null;
  undo?: { can: boolean; words: string } | null;
  error?: string | null;
  session_state?: SessionState | null;
  line?: string | null;
  /** The session's open question, exactly as GET /api/instances rows give it. */
  asking?: Record<string, unknown> | null;
}

export interface HomeConfirm {
  id: string;
  act: "close" | "delete" | "merge" | "push";
  targets: Array<{ session: string; computer: string }>;
  words: string;
  state: "asked" | "doing" | "done" | "declined" | "failed";
  results?: Array<{ session: string; computer: string; ok: boolean; words: string }> | null;
}

export interface HomeReply {
  state: "waiting" | "waking" | "answering" | "done" | "off" | "failed";
  at?: number | null;
  text?: string | null;
  rows?: string[][] | null;
  confirm?: HomeConfirm | null;
}

/** A file an entry carries: a path the field attached, or a Shared files
 * item its words point at by `code` (drawn where the code stands). */
export interface HomeFile {
  name: string;
  path: string;
  code?: string;
  kind?: string;
}

export interface HomeEntry {
  id: string;
  at: number;
  from: { computer: string; this_computer: boolean; via: HomeVia };
  text: string;
  mode: HomeMode;
  here?: string | null;
  files?: HomeFile[];
  legs: HomeLeg[];
  reply?: HomeReply | null;
  kept?: "waiting" | null;
  state: EntryState;
}

export interface HomeComputer {
  name: string;
  this_computer: boolean;
  on: boolean;
  version?: string;
  can_host?: boolean;
}

export interface HomeHost {
  computer: string;
  this_computer: boolean;
  epoch: number;
  on: boolean;
  off_since?: number | null;
  copy_at?: number | null;
  read_only?: boolean;
  moved_to?: string | null;
  can_move_here?: boolean;
  pending?: number;
  computers: HomeComputer[];
}

export interface HomeAgent {
  state: "asleep" | "waking" | "idle" | "working" | "asks" | "limit" | "off";
  line: string;
  program?: string;
  enabled: boolean;
}

export interface HomePage {
  entries: HomeEntry[];
  more: boolean;
  host: HomeHost;
  agent: HomeAgent;
}

export type HomeLive =
  | { type: "entry"; entry: HomeEntry }
  | { type: "gone"; ids: string[] }
  | { type: "host"; host: HomeHost }
  | { type: "agent"; agent: HomeAgent };

/** How many entries the first read asks for: the bar is 300 in 200 ms. */
export const HOME_LIMIT = 300;

/** Entries merged by id, oldest first: a newer copy of an entry replaces the
 * older one in place, a new id joins in `at` order. Never drops an entry the
 * server did not say is gone. */
export function mergeEntries(have: HomeEntry[], incoming: HomeEntry[]): HomeEntry[] {
  if (!incoming.length) return have;
  const byId = new Map(have.map((e, i) => [e.id, i]));
  const out = have.slice();
  const added: HomeEntry[] = [];
  for (const e of incoming) {
    const i = byId.get(e.id);
    if (i === undefined) added.push(e);
    else out[i] = e;
  }
  if (!added.length) return out;
  return out.concat(added).sort((a, b) => a.at - b.at);
}

/** A live message applied to the page the first read gave. */
export function applyLive(page: HomePage, msg: HomeLive): HomePage {
  switch (msg.type) {
    case "entry":
      return { ...page, entries: mergeEntries(page.entries, [msg.entry]) };
    case "gone": {
      const gone = new Set(msg.ids);
      return { ...page, entries: page.entries.filter((e) => !gone.has(e.id)) };
    }
    case "host":
      return { ...page, host: msg.host };
    case "agent":
      return { ...page, agent: msg.agent };
  }
}

/** An entry with each waiting leg's going time stamped from its
 * seconds_left as it arrives now. Pure. */
export function stampEntry(e: HomeEntry, nowMs = Date.now()): HomeEntry {
  if (!e.legs.some((l) => l.state === "waiting" && l.seconds_left != null)) return e;
  return {
    ...e,
    legs: e.legs.map((l) => (l.state === "waiting" && l.seconds_left != null ? { ...l, goes_at: nowMs / 1000 + l.seconds_left } : l)),
  };
}

/** The row title a leg's session answers to here: its own title on this
 * computer, "<computer>::<title>" on another. */
export function legRowTitle(leg: Pick<HomeLeg, "session" | "computer" | "this_computer">): string {
  if (!leg.session) return "";
  return leg.this_computer || !leg.computer ? leg.session : leg.computer + "::" + leg.session;
}

/** Whether a session's question was answered here a moment ago (the answer
 * log, lib/answerLog: the same record that takes it off the strip, the rail
 * and Needs you). */
export type AnsweredHere = (row: string) => boolean;

/** Whether an entry waits on the person now: the server's roll-up says so,
 * unless all it waited on is a question answered here since. */
export function needsYou(e: HomeEntry, answered?: AnsweredHere): boolean {
  if (e.state !== "needs_you") return false;
  if (!answered) return true;
  if (e.legs.some((l) => l.state === "held") || e.reply?.confirm?.state === "asked") return true;
  const asks = e.legs.filter((l) => l.asking);
  return !asks.length || asks.some((l) => !answered(legRowTitle(l)));
}

/** Home counts only its own parts that wait on you (Needs you counts every
 * session), so it says so: "1 of yours needs you", "2 of yours here need
 * you". */
export function needsWords(n: number, here = false): string {
  return n + " of yours" + (here ? " here" : "") + (n === 1 ? " needs you" : " need you");
}

/** The line under "Home" in the session list: "1 of yours needs you · 5
 * working". */
export function homeRowLine(entries: HomeEntry[], answered?: AnsweredHere): string {
  let needs = 0;
  let working = 0;
  for (const e of entries) {
    if (needsYou(e, answered)) needs++;
    else if (e.state === "working") working++;
  }
  const parts: string[] = [];
  if (needs) parts.push(needsWords(needs));
  if (working) parts.push(working + " working");
  return parts.join(" · ");
}

/** "invoice-pdf · mac-mini", "login-limit · laptop (this one)". */
export function placeWords(session: string | null | undefined, computer: string | null | undefined, here: boolean): string {
  const where = computer ? computer + (here ? " (this one)" : "") : "";
  if (session && where) return session + " · " + where;
  return session || where;
}

/** A send's own id (8–64 of A-Za-z0-9-): sent again with the same id, the
 * server answers the first entry and sends nothing twice. */
export function newRequestId(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, "").slice(0, 20);
  return (Date.now().toString(36) + Math.random().toString(36).slice(2, 12)).slice(0, 20);
}

/** The words a confirm's press says: "Close 3", "Merge invoice-pdf". */
export function confirmButton(c: Pick<HomeConfirm, "act" | "targets">): string {
  const verb = c.act === "close" ? "Close" : c.act === "delete" ? "Delete" : c.act === "merge" ? "Merge" : "Push";
  return verb + " " + (c.targets.length === 1 ? c.targets[0].session : String(c.targets.length));
}

/** Words taken back by Undo, put above the words in the field now, so
 * neither is lost (the top box's giveBack, without opening it). Pure. */
export function withGivenBack(words: string, field: string): string {
  if (!words) return field;
  if (!field.trim()) return words;
  return field.includes(words) ? field : words + "\n" + field;
}

/** The words of a session's question: row.asking's text (core/asking.py),
 * or a plain line for a dialog whose screen isn't read yet. Pure. */
export function askingWords(asking: Record<string, unknown> | null | undefined): string {
  const t = asking && typeof asking.text === "string" ? asking.text.trim() : "";
  return t || "Asks you something";
}
