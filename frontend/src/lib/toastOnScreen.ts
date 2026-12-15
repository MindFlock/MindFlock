/** Whether a "needs you" toast would only repeat what is in front of the
 * person (workspace sweep, 2026-12-14): the window has focus, Terminals is
 * the view, and the session's tile is one of the panes on screen — its
 * amber band, its chip and the question in its terminal already say it, and
 * the rail row says it again. A popped-out session counts as not here (its
 * own window shows it). Anything else — another view, a hidden pane, a
 * window in the background — still gets the toast; the bell and the desktop
 * notification are untouched.
 *
 * Pure: EventToasts passes the live values in. */

import type { Instance } from "../api/types";
import { computeVisible, type VisibleOpts } from "../components/grid/layout";
import { isQuiet } from "./quietSession";

export interface ToastScreen {
  /** document.hasFocus(): the person is looking at this window. */
  focused: boolean;
  /** The main area's view ("grid" = Terminals). */
  view: string;
  instances: Instance[];
  layout: VisibleOpts;
}

export function toastRepeatsScreen(title: string, s: ToastScreen): boolean {
  if (!s.focused || s.view !== "grid") return false;
  return computeVisible(
    s.instances.filter((i) => !isQuiet(i)),
    s.layout
  ).some((i) => i.title === title);
}
