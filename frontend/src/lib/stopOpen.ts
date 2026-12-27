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
import { useUi } from "../state/store";

export interface StopAsk {
  title: string;
  /** The stop's id on its route. */
  step: string;
  /** Its settings unfolded ("Edit the stop…"), else its output first. */
  edit: boolean;
  at: number;
}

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

/** Open `title` on its Route tab with stop `step`'s dialog. */
export function openStop(title: string, step: string, edit = false): void {
  if (!title || !step) return;
  pending = { title, step, edit, at: Date.now() };
  selectSession(title, { open: true });
  useUi.getState().setLastTab(title, "flight");
  useUi.getState().closeDialog();
  subs.forEach((f) => f());
}
