/** A session picked in the sidebar while Routes › Saved or Running by itself
 * is open (first-time judge, finding 3: "clicking a session row changes
 * nothing on screen"). The pick always shows something:
 *
 *   on a route   Routes › Running by itself, that session's row open (its
 *                full line, its card, a failed stop's actions) and scrolled
 *                into view: its route and its run
 *   on none      its terminal (Terminals, the session focused)
 *
 * The Routes page registers the picker (components/routes/RoutesPage), the
 * way Needs you registers its own (lib/decisionsPick); Running by itself
 * reads `useRunningFocus` to open and scroll to the row, and falls back to
 * the session's Route tab when the list has no row for it. The Canvas (the
 * `sky` view) keeps its own pick. Only the rail's own click comes here:
 * the "Open the session" buttons on the Routes page still go to the
 * terminal. */

import { create } from "zustand";
import type { Instance } from "../api/types";
import { normalizeLane } from "./autopilot";
import { isShown, type FlightRow } from "./flights";
import { isPopoutWindow } from "./popout";
import { selectSession } from "./sessionActions";
import { useUi } from "../state/store";

/** The session is on a route: a saved route in the air or built and waiting,
 * or one of the four lane routes (Commit · Push · Open a PR · Merge when
 * green) on its own record. */
export function onARoute(inst: Pick<Instance, "title" | "flight" | "lane"> | undefined | null): boolean {
  if (!inst) return false;
  const row = (inst.flight as FlightRow | null | undefined) || null;
  if (row && isShown(row)) return true;
  const lane = normalizeLane(inst.lane?.target || "");
  return !!lane && lane !== "leave" && (!inst.lane?.owner || inst.lane.owner === inst.title);
}

type Picker = (title: string) => boolean;
let picker: Picker | null = null;

/** The Routes page's picker: true when it showed the session. */
export function setRoutesPicker(fn: Picker | null): void {
  picker = fn;
}

/** The Routes page's way to its Running by itself tab on one session's row
 * (registered by the page, as the picker is). */
let runOpener: ((title: string) => void) | null = null;

export function setRunOpener(fn: ((title: string) => void) | null): void {
  runOpener = fn;
}

/** A session New just started on a route while the Routes page is on
 * screen: Running by itself opens on its row, so the run is what you see,
 * not the editor you started from (newcomer judge 4, finding 10). True when
 * it did; Just the agent ("none" or "") and any other page are left alone. */
export function showStartedRun(title: string, route: string): boolean {
  if (!title || !route || route === "none" || !runOpener) return false;
  if (useUi.getState().view !== "routes" || isPopoutWindow()) return false;
  runOpener(title);
  return true;
}

/** The session Running by itself should open and scroll to; `n` counts the
 * asks, so the same session asked twice scrolls again. */
export const useRunningFocus = create<{ title: string; n: number }>(() => ({ title: "", n: 0 }));

export function focusRunning(title: string): void {
  useRunningFocus.setState((s) => ({ title, n: s.n + 1 }));
}

/** "Stop all…" asked for from elsewhere (the top box's "stop everything"):
 * Running by itself opens its own Stop all confirm once its list is read.
 * `asked` counts the asks, `done` the ones the page answered, so an ask
 * made before the page mounts is still answered, and only once. */
export const useStopAllAsk = create<{ asked: number; done: number }>(() => ({ asked: 0, done: 0 }));

export function askStopAll(): void {
  useStopAllAsk.setState((s) => ({ asked: s.asked + 1 }));
}

/** The sidebar row's click. On Routes (Saved or Running): the session's run
 * when it is on a route, else its terminal; anywhere else: select it. */
export function railPick(title: string): void {
  const ui = useUi.getState();
  if (ui.view === "routes" && !isPopoutWindow()) {
    if (picker && picker(title)) {
      selectSession(title, { noKeyboard: true });
      return;
    }
    ui.setView("grid");
  }
  selectSession(title);
}
