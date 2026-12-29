/** Where the keyboard goes when an asleep tile wakes (grid/PaneStatus).
 *
 * The asleep cover is swapped for the agent's terminal once the agent is
 * back, which takes seconds (a wake relaunches it). The control that had
 * the keyboard (the cover's message box or Wake it now) goes with the
 * cover, and focusHome handed it to the first control left in the tile:
 * Hide, which the next Enter pressed. So the terminal takes the keyboard
 * when it is on screen, but only while the person is still in that tile
 * (or nowhere): one who moved on to another tile or a field keeps it. */

import { peekTerm } from "./terminals";

/** How long the keyboard waits for a waking agent's terminal, in ms. */
export const WAKE_FOCUS_MS = 20000;

/** One look. "done": the terminal has the keyboard, or was just given it.
 * "retry": not on screen yet. "stop": the person is somewhere else. Pure. */
export function wakeFocusStep(at: { inTarget: boolean; stillHere: boolean; targetShown: boolean }): "focus" | "done" | "retry" | "stop" {
  if (at.inTarget) return "done";
  if (!at.stillHere) return "stop";
  return at.targetShown ? "focus" : "retry";
}

/** Whether `active` is where a wake from `tile` left the keyboard: in that
 * tile, nowhere (the page body, an element gone from the page), or on a
 * tile's focus home: only lib/focusHome puts it there (the waking tile is
 * drawn anew, so it may land in a neighbour's), never the person. */
export function stillInTile(active: Element | null, tile: Element | null, body: Element | null): boolean {
  if (!active || active === body || !active.isConnected) return true;
  if (tile && tile.contains(active)) return true;
  return typeof active.matches === "function" && active.matches(TILE_HOME);
}

/** A tile's focus home: its terminal's box, or its "waking" body. */
export const TILE_HOME = ".pane [data-focus-home]:not(input):not(textarea)";

/** Hand the keyboard to `title`'s agent terminal once it is back, while
 * the person stays in `tile` (the pane the wake came from). */
export function focusWhenAwake(title: string, tile: Element | null, ms: number = WAKE_FOCUS_MS): void {
  if (typeof document === "undefined") return;
  const started = Date.now();
  const look = () => {
    const el = peekTerm(title, "agent")?.term.element || null;
    const active = document.activeElement;
    const step = wakeFocusStep({
      inTarget: !!(el && active && el.contains(active)),
      stillHere: stillInTile(active, tile, document.body),
      targetShown: !!(el && el.isConnected && el.getClientRects().length),
    });
    if (step === "focus") peekTerm(title, "agent")?.term.focus();
    if (step !== "retry") return;
    if (Date.now() - started < ms) setTimeout(look, 100);
  };
  look();
}
