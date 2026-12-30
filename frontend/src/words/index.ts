/** The one table of words (SPEC §17): what a session is doing (its state) and
 * what you can do (an action), with the word every surface says for each.
 *
 * The table is `words.json` beside this file. The web reads it here; the
 * other surfaces get a copy from `scripts/check_words.py --write` (run by
 * `npm run build`): `backend/words.py` for the CLI and the server, the
 * stamped words in the phone files (`"Agent closed" /*w:state.offline*\/`),
 * and the tables of `docs/vocabulary.md`. A lint in the same script fails on
 * a word the table bans and on a state word written out instead of looked up.
 *
 * Usage:
 *   import { stateWord, stateCli, actionWord, STATES } from "../words";
 *   stateWord("offline")   // "Agent closed": the tooltip, aria and phone word
 *   stateCli("offline")    // "closed": the CLI's STATE column and --json
 *   actionWord("run-again") // "Run it again"
 *   waitWord("limit")      // "Waits · account limit"
 *   waitTurnWord(2)        // "Waits its turn · 2 ahead"
 *   pressureWord("memory") // "Memory tight"
 */

import TABLE from "./words.json";

/** A session's state (SPEC §17.1). */
export type StateId = "working" | "asks" | "paused" | "review" | "failed" | "offline" | "waiting" | "idle" | "asleep" | "landed" | "moving";

/** What you can do (SPEC §17.2). */
export type ActionId =
  | "new"
  | "message"
  | "answer"
  | "sleep"
  | "wake"
  | "pause"
  | "resume"
  | "move"
  | "bring-back"
  | "route"
  | "stop-route"
  | "run-again"
  | "skip"
  | "restart"
  | "close"
  | "delete"
  | "carry"
  | "undo"
  | "select";

/** A group of Needs you (SPEC §6.4, §17.1). */
export type GroupId = "waiting" | "stopped" | "check" | "yours";

/** Why a session waits (SPEC §17.1 `waiting`): its word is the state's word,
 * then the reason, "Waits · account limit". Short enough for a Canvas lane
 * head and a rail chip. */
export type WaitId = "limit" | "memory" | "slot" | "warming" | "spacing" | "queue" | "turn" | "drive" | "signin" | "approval";

/** A computer that runs short (SPEC §13.1, OD-63): one name per kind. */
export type PressureId = "memory" | "cpu";

/** The status icons a state draws (icons/names `StateIconName`). */
export type StateIcon = "st-working" | "st-asks" | "st-review" | "st-paused" | "st-failed" | "st-offline" | "st-waiting" | "st-idle" | "st-landed";

export interface StateEntry {
  id: StateId;
  /** The word on the web and the phone: tooltip, aria label, card. */
  word: string;
  /** The word of the CLI's STATE column and of `--json`'s `state`. */
  cli: string;
  /** Its status icon (colour lives only there: SPEC §4.3). */
  icon: StateIcon;
  /** The Needs you group it falls in, or null when it asks nothing. */
  group: GroupId | null;
  /** What it means, for the docs. */
  means: string;
}

export interface ActionEntry {
  id: ActionId;
  word: string;
  key: string | null;
  /** The line under a button, in a tooltip, in a confirm and in --help. */
  consequence: string | null;
  cli: string;
  note: string | null;
}

export interface GroupEntry {
  id: GroupId;
  /** The group's heading: "Waiting on you". */
  word: string;
  /** Its word in a count: "5 waiting · 3 stopped". */
  short: string;
  /** The server's band for it (GET /api/decisions `counts`). */
  band: string;
}

export interface WaitEntry {
  id: WaitId;
  /** The reason after the state's word: "account limit". */
  why: string;
  /** Its own word, when "Waits · why" would read oddly: "Waits its turn".
   * Always starts with the state's word (scripts/check_words.py checks). */
  word?: string;
  means: string;
}

export interface PressureEntry {
  id: PressureId;
  /** The bottom bar's, the rail's and the corner card's word: "Memory tight". */
  word: string;
  /** In a sentence or a list: "memory tight". */
  short: string;
  means: string;
}

export interface BannedWord {
  not: string;
  say: string;
}

const byId = <T extends { id: string }>(rows: readonly T[]) => Object.fromEntries(rows.map((r) => [r.id, r]));

export const STATE_IDS = TABLE.states.map((s) => s.id) as readonly StateId[];
export const ACTION_IDS = TABLE.actions.map((a) => a.id) as readonly ActionId[];
export const GROUP_IDS = TABLE.groups.map((g) => g.id) as readonly GroupId[];

export const STATES = byId(TABLE.states as StateEntry[]) as Readonly<Record<StateId, StateEntry>>;
export const ACTIONS = byId(TABLE.actions as ActionEntry[]) as Readonly<Record<ActionId, ActionEntry>>;
export const GROUPS = byId(TABLE.groups as GroupEntry[]) as Readonly<Record<GroupId, GroupEntry>>;
export const BANNED: readonly BannedWord[] = TABLE.banned;
export const WAITS = byId(TABLE.waits as WaitEntry[]) as Readonly<Record<WaitId, WaitEntry>>;
export const PRESSURE = byId(TABLE.pressure as PressureEntry[]) as Readonly<Record<PressureId, PressureEntry>>;

/** The state's word on the web and the phone ("Agent closed"). */
export function stateWord(id: StateId): string {
  return STATES[id].word;
}

/** The word of a session that waits, with why: "Waits · account limit". The
 * state's word always comes first, so a chip, a lane head and the phone
 * read the same state (round 9 judge, finding 4). */
export function waitWord(id: WaitId): string {
  return WAITS[id].word || STATES.waiting.word + " · " + WAITS[id].why;
}

/** A session that waits for the ones ahead of it to start: "Waits its turn
 * · 2 ahead", or "Waits its turn" when none is ahead or the count is not
 * known. The ONE rule for it: the rail, the tiles, the Canvas, Select ▾
 * and the phone (backend/words.py wait_turn_word) all read these words. */
export function waitTurnWord(ahead = 0): string {
  const n = Math.max(0, Math.floor(Number(ahead) || 0));
  return waitWord("queue") + (n ? " · " + n + " ahead" : "");
}

/** The word of a computer that runs short: "Memory tight", "CPU busy". */
export function pressureWord(id: PressureId): string {
  return PRESSURE[id].word;
}

/** The state's word in the CLI ("closed"). */
export function stateCli(id: StateId): string {
  return STATES[id].cli;
}

/** The action's word ("Run it again"). */
export function actionWord(id: ActionId): string {
  return ACTIONS[id].word;
}

/** The action's consequence line, "" when it has none of its own. */
export function actionConsequence(id: ActionId): string {
  return ACTIONS[id].consequence || "";
}

/** A view with an About this page card (SPEC §5.1, §10.3; T-181). */
export type PageId = "terminals" | "incoming" | "routes" | "canvas" | "needs-you" | "your-list" | "projects" | "reports";

/** A route dot's colour (lib/routeLine StopTone). */
export type PageTone = "done" | "working" | "attn" | "danger" | "skipped" | "future";

export interface PageEntry {
  id: PageId;
  /** The view's name ("Needs you"). */
  name: string;
  /** What the page is for. */
  for: string;
  /** Its one rule that is not obvious. */
  rule: string;
  /** Where its numbers come from. */
  numbers: string;
  /** Its page under docs/ ("flights.md"). */
  docs: string;
  /** Terminals only: the row signs, the route dots and the usage line. */
  legend?: {
    signs: string;
    dots: string;
    tones: { tone: PageTone; word: string }[];
    usage: string;
  };
}

export const PAGE_IDS = (TABLE.pages as PageEntry[]).map((p) => p.id) as readonly PageId[];
export const PAGES = byId(TABLE.pages as PageEntry[]) as Readonly<Record<PageId, PageEntry>>;

/** The About this page words of a view: the card, the Help menu's row and
 * docs/vocabulary.md read these same sentences. */
export function pageWords(id: PageId): PageEntry {
  return PAGES[id];
}
