/** Tearing a whole VIEW off the main window (lib/popout PopView): the Sky's
 * button in the sidebar and top bar, To-do's in the top bar. Dragged outside
 * the window (grid/tearOff), or onto the "drop to pop out" edge, the view
 * opens in a window of its own there; a click is still a click. The same
 * semantics as a pane header or a rail row. */

import type { DragEvent } from "react";
import { isViewPoppedOut, keyView, VIEW_LABEL, viewPopoutSupported, type PopView } from "../../lib/popout";
import { dockView, popOutView } from "../../lib/sessionActions";
import { tearOffPlacement, trackDrag, useTearDrag } from "./tearOff";

/** The MIME a view's drag carries (so nothing else reads it as text to drop). */
export const VIEW_DRAG_MIME = "application/x-mf-view";

/** The view drag in flight. One at a time. */
let tear: { v: PopView; track: ReturnType<typeof trackDrag>; grabX: number } | null = null;

/** Drag props for a control that stands for view `v`; none where views can't
 * go out (a phone, an old desktop app) or `v` already is. */
export function viewTearProps(v: PopView) {
  if (!viewPopoutSupported() || isViewPoppedOut(v)) return {};
  return {
    draggable: true,
    onDragStart: (ev: DragEvent<HTMLElement>) => {
      ev.dataTransfer.setData(VIEW_DRAG_MIME, v);
      ev.dataTransfer.setData("text/plain", VIEW_LABEL[v]);
      ev.dataTransfer.effectAllowed = "move";
      const r = ev.currentTarget.getBoundingClientRect();
      const grabX = Math.min(Math.max(0, ev.clientX - r.left), 80);
      const edge = { label: VIEW_LABEL[v], drop: (pt: { x: number; y: number }) => popOutView(v, tearOffPlacement(pt, grabX)) };
      tear = { v, track: trackDrag(edge), grabX };
    },
    onDragEnd: (ev: DragEvent<HTMLElement>) => {
      const t = tear;
      tear = null;
      if (!t || t.v !== v) return;
      const out = t.track.end({ dropEffect: ev.dataTransfer.dropEffect, screenX: ev.screenX, screenY: ev.screenY });
      if (out) popOutView(v, tearOffPlacement(out, t.grabX));
    },
  };
}

/** The view a dropped {@link VIEW_DRAG_MIME} names: a view's name (a button
 * here) or its key (a view window's grip). Pure. */
export function droppedView(data: string): PopView | null {
  const v = keyView(data) || data;
  return v === "sky" || v === "todo" ? v : null;
}

/** The main window: a view's window grip (⠿) dropped anywhere on it gives the
 * view back (lib/sessionActions dockView). A drag of this window's own Sky or
 * To-do button is a tear-off, not a dock (grid/tearOff `useTearDrag` is set
 * then). Returns an uninstall. */
export function installViewDockTarget(): () => void {
  if (typeof window === "undefined") return () => {};
  const foreign = (e: globalThis.DragEvent) =>
    !!e.dataTransfer?.types?.includes(VIEW_DRAG_MIME) && !useTearDrag.getState().active;
  const over = (e: globalThis.DragEvent) => {
    if (!foreign(e)) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
  };
  const drop = (e: globalThis.DragEvent) => {
    if (!foreign(e)) return;
    e.preventDefault();
    const v = droppedView(e.dataTransfer?.getData(VIEW_DRAG_MIME) || "");
    if (v && isViewPoppedOut(v)) dockView(v);
  };
  window.addEventListener("dragover", over);
  window.addEventListener("drop", drop);
  return () => {
    window.removeEventListener("dragover", over);
    window.removeEventListener("drop", drop);
  };
}
