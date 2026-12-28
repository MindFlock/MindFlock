/** Open one route stop's dialog from a card (judge 2, D9).
 *
 * A failed stop's "Open ↗" opened the session's Diff tab, and changing the
 * stop took ⋯ › Show on the canvas › the stop › Its settings. Now a card
 * asks for the stop itself: the session opens on its Route tab
 * (components/flights/SessionFlight), and the line there opens that stop's
 * dialog (components/flights/useSessionLine), with its output ("What it
 * did") or, for "Edit the stop…", its settings unfolded.
 *
 * The request waits here until the Route tab's line for that session takes
 * it (it mounts a moment after the tab opens); a request older than
 * STOP_ASK_MS is dropped, so a stale one never opens a dialog later. */

import { selectSession } from "./sessionActions";
import { isPopoutWindow } from "./popout";
import { useUi, type MainView } from "../state/store";

export interface StopAsk {
  title: string;
  /** The stop's id on its route. */
  step: string;
  /** Its settings unfolded ("Edit the stop…"), else its output first. */
  edit: boolean;
  at: number;
  /** Asked from a Needs you card: the session whose card closing the
   * dialog goes back to (judge 5 daily 5); from Routes, VIEW_MARK + the
   * view, which it goes back to; else "". */
  back?: string;
}

/** Marks a `back` that is a view, not a session (no title holds a NUL). */
const VIEW_MARK = "\u0000";

/** How long a request waits for the Route tab to take it. */
export const STOP_ASK_MS = 10_000;

let pending: StopAsk | null = null;
const subs = new Set<() => void>();

/** The request for `title`'s line, if one waits and is fresh (else null). Pure
 * over its arguments. */
export function stopAskFor(ask: StopAsk | null, title: string, now: number = Date.now()): StopAsk | null {
  return ask && ask.title === title && now - ask.at < STOP_ASK_MS ? ask : null;
}

/** The waiting request for `title`, taken (it opens once). */
export function takeStopAsk(title: string): StopAsk | null {
  const hit = stopAskFor(pending, title);
  if (hit) pending = null;
  return hit;
}

export function subscribeStopAsk(fn: () => void): () => void {
  subs.add(fn);
  return () => void subs.delete(fn);
}

/** Open `title` on its Route tab with stop `step`'s dialog. Asked from
 * Needs you, closing the dialog brings you back to the same card
 * (backToCard). */
export function openStop(title: string, step: string, edit = false): void {
  if (!title || !step) return;
  // The dialog lives on the session's Route tab, on Terminals: Routes (or
  // Reports) makes way for it, or the button would do nothing (judge 6
  // daily 1), and comes back when the dialog closes.
  const view = useUi.getState().view;
  const away = view !== "decisions" && view !== "grid" && !isPopoutWindow();
  const back = view === "decisions" ? title : away ? VIEW_MARK + view : "";
  pending = { title, step, edit, at: Date.now(), ...(back ? { back } : {}) };
  if (away) useUi.getState().setView("grid");
  selectSession(title, { open: true });
  useUi.getState().setLastTab(title, "flight");
  useUi.getState().closeDialog();
  subs.forEach((f) => f());
}

/** The stop's dialog that a card opened has closed: back to Needs you, on
 * that session's card ("Needs you brings you back here"), or to Routes. */
export function backToCard(back: string | undefined): void {
  if (back?.startsWith(VIEW_MARK)) useUi.getState().setView(back.slice(1) as MainView);
  else if (back) useUi.getState().openDecisions({ target: back });
}
