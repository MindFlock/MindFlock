/** What picking a session means while Decisions shows (docs/web-ui.md
 * "Decisions: what waits on you, in one place", "Picking a session in
 * Decisions"). Pure, so the vitest suite pins it (src/__tests__/
 * decisionsPick.test.ts); components/decisions/DecisionsView applies it and
 * lib/sessionActions `selectSession` asks it first.
 *
 * A pick — a click on a rail row, Enter on it, its Alt+N, a toast's or a
 * chip's way to the session — is "show me this session's thing":
 *  - the session has something in Decisions: that thing comes to the front
 *    (its card on top of the deck, its row picked in the list; on Couldn't
 *    do or Left over when that is where it is), in the view's scope or, when
 *    it is outside it, with the scope cleared;
 *  - its thing is already in front (a second pick of the same session):
 *    nothing changes — the card stays, and Y still answers it (judge 1.0,
 *    first time: a second click left for Terminals and a Y meant for the
 *    card went to the terminal). Open the session (O) is on the card;
 *  - the session needs nothing from you: Decisions makes way and the
 *    session opens in the workspace — one click to the session, one click
 *    (Needs you) back to where you were.
 * Commands that NAME a session (the palette's Focus, a voice switch, Open
 * session) always open it: `selectSession(…, {open: true})`.
 *
 * Coming back: a plain door (the top bar's Needs you, Alt+J, the View row)
 * after leaving starts where you were — the tab and the session in front —
 * unless the session you are on now has something waiting (`doorStart`). */

/** Decisions' tabs: Needs you ("waiting") and your list's views. */
export type DecisionsTab = "waiting" | "todo" | "couldnt" | "leftovers" | "history" | "notdone";

/** The rule in a sentence, in Decisions' "?" (the rail row's own tooltip is
 * the row's to say). */
export const DECISIONS_PICK_HELP =
  "Click a session to see what it needs; click one that needs nothing to go to it, or press O on a card to open its session. Needs you brings you back here.";

/** What a pick can find, as session titles. */
export interface PickSources {
  /** The tab showing. */
  tab: DecisionsTab;
  /** The session whose card or row is in front on that tab ("" none). */
  front: string;
  /** Sessions with something on Needs you that the view shows: the deck's
   * live cards (not decided, not dismissed; a card put Later is still live)
   * or the list's rows — in the view's scope. */
  waiting: readonly string[];
  /** Sessions waiting on you outside the scope (a rail device header's
   * count opened the view on one device); [] with no scope. */
  elsewhere: readonly string[];
  /** Sessions with an open Couldn't do item. */
  couldnt: readonly string[];
  /** Sessions on Left over. */
  leftovers: readonly string[];
}

export type PickOutcome =
  /** Bring `target` to the front on `tab` (clear the scope first when
   * `unscope`). */
  | { kind: "show"; tab: DecisionsTab; target: string; unscope: boolean }
  /** Its thing is already in front: nothing changes. */
  | { kind: "stay" }
  /** Leave Decisions for the session: it needs nothing from you. */
  | { kind: "open"; why: "nothing" };

/** The tabs a session's thing can be on, in the order a pick looks. */
const LOOK: ReadonlyArray<"waiting" | "couldnt" | "leftovers"> = ["waiting", "couldnt", "leftovers"];

/** What a pick of `title` does (see the module doc). The tab showing is
 * looked at first, so a person tidying Left over who picks a session on it
 * stays on Left over; then Needs you, Couldn't do, Left over. */
export function decisionsPick(title: string, s: PickSources): PickOutcome {
  if (!title) return { kind: "open", why: "nothing" };
  if (s.front && s.front === title) return { kind: "stay" };
  const on = (tab: (typeof LOOK)[number]): boolean =>
    tab === "waiting" ? s.waiting.includes(title) || s.elsewhere.includes(title) : (tab === "couldnt" ? s.couldnt : s.leftovers).includes(title);
  const order = (LOOK as readonly DecisionsTab[]).includes(s.tab) ? [s.tab as (typeof LOOK)[number], ...LOOK.filter((t) => t !== s.tab)] : LOOK;
  for (const tab of order) {
    if (!on(tab)) continue;
    const unscope = tab === "waiting" && !s.waiting.includes(title);
    return { kind: "show", tab, target: title, unscope };
  }
  return { kind: "open", why: "nothing" };
}

/** Where Decisions was when it was left: its tab and the session in front. */
export interface DeckReturn {
  tab: DecisionsTab;
  target: string;
  /** The card on top of Needs you when it was left (its key): the tab and
   * Alt+J come back to it while it still waits (judge 10 daily, finding 10). */
  card?: string;
}

/** Where a door opens Decisions. A door that names a tab, or a target with
 * something waiting, opens there; a plain door (no tab, `back` set) whose
 * target has nothing waiting goes back to where Decisions was left; the
 * Needs you tab (`resume`) goes back to the card that was on top;
 * otherwise Needs you at the target (the deck then starts at the most
 * urgent). */
export function doorStart(
  door: { target: string; tab?: Exclude<DecisionsTab, "waiting">; back?: DeckReturn | null; resume?: boolean },
  hasWaiting: (target: string) => boolean
): DeckReturn {
  if (door.tab) return { tab: door.tab, target: "" };
  // The lower bar's Needs you and Alt+J: back on the card you were on. If it
  // no longer waits the deck finds nothing to start at, and opens at its
  // first card, as it would have.
  if (door.resume && door.back?.card) return { tab: "waiting", target: door.back.card };
  if (door.target && hasWaiting(door.target)) return { tab: "waiting", target: door.target };
  if (door.back) return { tab: door.back.tab, target: door.back.target };
  return { tab: "waiting", target: door.target };
}

/** How long a named card is looked for before the view says it isn't there:
 * a prompt being read brings its card a moment later. */
export const GONE_AFTER_MS = 1500;

/** What the view says when a link or a notification named something that no
 * longer waits: without it, another session's card stood there unexplained.
 * `name`: the session's name as shown, "" when the target is no session (a
 * card answered elsewhere). */
export function goneLine(name: string): string {
  return name ? name + " isn’t waiting on you now" : "That one is no longer waiting on you";
}

/** What `selectSession` gets back from the view: it showed the session's
 * thing, or the view makes way and the session opens. */
export type PickResult = "shown" | "open";

type Picker = (title: string) => PickResult;
let picker: Picker | null = null;

/** The Decisions view registers its picker while it is mounted (one at a
 * time: the main window's, or the one in its own window). */
export function setDecisionsPicker(fn: Picker | null): void {
  picker = fn;
}

/** Ask the mounted Decisions view about a pick; "open" when none is. */
export function pickInDecisions(title: string): PickResult {
  return picker ? picker(title) : "open";
}
