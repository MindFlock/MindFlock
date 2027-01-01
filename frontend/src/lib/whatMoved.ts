/** What moved — the one-time sheet for a person updating from 0.x to 1.0
 * (SPEC §14.4, T-130 + T-185). Pure: the words, who sees it, when it may
 * open, and what its "Show me" points at. The dialog is
 * components/onboarding/WhatMoved.tsx; its state lives beside What's new's
 * (components/whatsNew/seen.ts), because for an updating person What moved
 * IS What's new in 1.0 (SPEC §5.7).
 *
 * Who sees it: somebody who used 0.x. The sign is the synced
 * `prefs.whats_new_seen`: 0.x wrote the 0.x version it showed; the 1.0 UI
 * never writes a version below 1.0.0 (`seenFloor`), so a seen version below
 * it means the last MindFlock this person read news in was 0.x. Somebody
 * past first run with no seen version at all, on a release, used a 0.x from
 * before What's new (What's new read them the same way). A new install has
 * neither: its first run writes the floor, so it never sees the sheet.
 *
 * Once: closing it in any way writes the floor as seen and adds `what-moved`
 * to the synced `tours_seen`, which is also how Help knows to reopen What
 * moved (not What's new) for this person. */

import { compareVersions, isReleaseVersion, laterVersion, parseVersion } from "./whatsNew";
import { VIEW_WAS } from "./viewMode";
import type { IconName } from "../icons";

/** The lowest version the 1.0 UI records as seen. */
export const V1_SEEN = "1.0.0";

/** The mark in the synced `tours_seen` list: What moved was shown here. */
export const MOVED_MARK = "what-moved";

export const WHAT_MOVED_TITLE = "MindFlock 1.0: what moved";
export const WHAT_MOVED_PURPOSE = "Everything you used is still here. Eight things moved.";
export const SHOW_ME = "Show me";
export const GOT_IT = "Got it";

export interface MovedRow {
  icon: IconName;
  text: string;
}

/** The eight rows, in SPEC §14.4's order and words. */
export const MOVED_ROWS: readonly MovedRow[] = [
  {
    icon: "device",
    text: "Usage and your computers are at the bottom right; the branch, route and ports of the session you're on sit at the bottom left",
  },
  { icon: "route", text: "The Overview is now Routes › Canvas; pick routes from New and from each tile" },
  {
    icon: "k-question",
    // The old name from its one home (lib/viewMode VIEW_WAS: "Decisions").
    text: VIEW_WAS.decisions + " is now Needs you: one list of everything that waits on you, and every card says what its buttons do",
  },
  {
    icon: "send",
    text: "The Router is the box at the top (Ctrl+Space) and the New box: write several things at once, or put @name in front to send to a session",
  },
  {
    icon: "idea",
    text: "Ideas are a section of Your list and wait until you start one; Schedule sits beside Incoming work on the Incoming page",
  },
  {
    icon: "diff",
    text: "The Map's facts are on the Diff tab and on cards (who else changed a file); its tree picture is in Settings › Experimental",
  },
  { icon: "gear", text: "Settings is a page; search finds every setting" },
  { icon: "keyboard", text: "Your shortcuts still work; Y no longer presses a button that pushes or opens a PR" },
];

/** The one line for an install whose tidy removed by itself before 1.0 and
 * was switched off (GET /api/config ``tidy_switched_off``; backend
 * core/tidy_default.py): shown under the rows, like the other lines of
 * this install's own. */
export const TIDY_OFF_LINE =
  "Nothing is removed by itself any more: automatic tidy is off. Left over lists each folder with its size and why it is safe; one press removes it";

/** On a Mac the Router row names ⌘K, the top box's key there. */
export function rowText(row: MovedRow, mac: boolean): string {
  return mac ? row.text.replace("(Ctrl+Space)", "(⌘K)") : row.text;
}

/** Where "Show me" points, once each (SPEC §14.4, row 1): the bottom bar's
 * usage item and computers item at the right, and its left side, where the
 * branch, route and ports of the session you're on sit. */
export const SHOW_ME_TARGETS: readonly string[] = [
  '.mf-bar--bottom [data-bar-item="bottom.usage"]',
  '.mf-bar--bottom [data-bar-item="bottom.computer"]',
  '.mf-bar--bottom .mf-bar-zone[data-zone="left"]',
];

/** The class that pulses a place once (WhatMoved.css). */
export const PULSE_CLASS = "wm-pulse";
export const PULSE_MS = 1600;

/** A 0.x version (major 0). */
function isZeroX(v: string): boolean {
  const p = parseVersion(v);
  return !!p && p[0] === 0;
}

export interface MovedInput {
  /** The seen What's new version (synced prefs + this browser, the higher). */
  seen: string | null | undefined;
  /** Past first run: the welcome seen or `config.onboarded`. */
  onboarded: boolean;
  /** The synced `tours_seen` list. */
  toursSeen: readonly string[];
  /** The running engine says a release version (not a source tree). */
  release: boolean;
}

/** Page load: "show" (an updater who has not seen it), "wait" (used 0.x but
 * not past first run on this server yet: decide again when that flips), or
 * "none" (a new install, a 1.x user, or already shown). */
export function planWhatMoved(input: MovedInput): "show" | "wait" | "none" {
  if (input.toursSeen.includes(MOVED_MARK)) return "none";
  const seen = isReleaseVersion(input.seen) ? input.seen!.trim() : null;
  if (seen) {
    if (!isZeroX(seen)) return "none";
    return input.onboarded ? "show" : "wait";
  }
  // No seen version but past first run: a 0.x from before What's new, the
  // same reading What's new made of it, and like it only on a release (a
  // source tree's first run records nothing to tell it from a newcomer).
  return input.onboarded && input.release ? "show" : "none";
}

/** The seen version to record once 1.0 has shown its news: the running
 * version or the one already seen, whichever is higher, and never below
 * 1.0.0 (see the header: a 0.x seen version means "used 0.x"). */
export function seenFloor(running: string | null | undefined, seen: string | null | undefined): string {
  const top = laterVersion(running, seen);
  return top && compareVersions(top, V1_SEEN) > 0 ? top : V1_SEEN;
}

/** The first release whose own notes replace What moved behind "What's new". */
export const NOTES_AFTER_MOVED = "1.1.0";

/** Whether "What's new" (Help, the palette, the bell, a toast) opens What
 * moved for somebody who updated from 0.x: while the notes it would show are
 * all from before 1.1. Once a 1.1 entry exists, those doors show its notes. */
export function movedIsTheNews(updatedFrom0x: boolean, entries: readonly { version: string }[]): boolean {
  return updatedFrom0x && entries.every((r) => compareVersions(r.version, NOTES_AFTER_MOVED) < 0);
}

export interface MovedTurn {
  /** A dialog, a menu or a tour holds the screen. */
  otherOpen: boolean;
  /** What's new is open (by hand). */
  whatsNewOpen: boolean;
  /** Needs you is the open view: a card is never covered mid-decision. */
  deciding: boolean;
  /** The one list has loaded, so a waiting question is known. */
  listLoaded: boolean;
  /** The corner card shows a question that waits on you. */
  questionUp: boolean;
  /** At load, or later only in a pause with no toast up (lib/quietMoment
   * movedMoment; daily judge D7). Left out: quiet. */
  quiet?: boolean;
}

/** May a due What moved open now? Never over a question that waits (the
 * corner card), Needs you, What's new, a dialog, a menu or a tour; and not
 * before the list of what waits is in, so it cannot open a moment before a
 * question would have shown; never while the person types or in their first
 * minutes (it came 30–60 s in, over the work: first-time judge, finding 7). */
export function movedMayOpen(q: MovedTurn): boolean {
  return q.quiet !== false && q.listLoaded && !q.questionUp && !q.otherOpen && !q.whatsNewOpen && !q.deciding;
}

/** What 1.0 says for a saved key whose action is gone. Steer was ↑ on a
 * card in 0.x and is S on a card now (SPEC §14.2). */
const REMOVED_ACTION: Record<string, { name: string; why: string }> = {
  steer: { name: "Steer", why: "Steer is S on a card in Needs you now" },
};

/** The ids of the person's own keys (`prefs.keymap.keys`) whose action 1.0
 * no longer has: they bind nothing. `known` is every action id 1.0 has. */
export function droppedKeyIds(saved: unknown, known: ReadonlySet<string>): string[] {
  const keys = saved && typeof saved === "object" ? (saved as { keys?: unknown }).keys : null;
  if (!keys || typeof keys !== "object") return [];
  return Object.keys(keys as Record<string, unknown>)
    .filter((id) => !known.has(id))
    .sort();
}

/** The extra line for keys that bind nothing now, or "". */
export function droppedKeysLine(ids: readonly string[]): string {
  if (!ids.length) return "";
  if (ids.length === 1) {
    const id = ids[0];
    const known = REMOVED_ACTION[id];
    return known
      ? `Your own key for ${known.name} does nothing now: ${known.why}.`
      : `Your own key for “${id}” does nothing now: 1.0 has no such action.`;
  }
  return `${ids.length} of your own keys do nothing now (${ids.join(", ")}): 1.0 has no such actions.`;
}
