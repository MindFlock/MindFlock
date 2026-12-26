/** Where a dialog opened from inside the Overview is rendered (a ui/Confirm
 * under a line, a box, a card). The dialog draws in a portal on <body>, but
 * React still bubbles its events up the tree it was rendered in: a press on
 * it would reach the line's drag, the canvas's marquee or a box's click, and
 * a key the canvas's Delete. The island stops them here. The dialog has
 * answered its own keys (Esc, Enter, Tab) before they get this far.
 * `display: contents`: it draws nothing. */

import type { ReactNode, SyntheticEvent } from "react";

const stop = (e: SyntheticEvent) => e.stopPropagation();

export function DialogIsland({ children }: { children: ReactNode }) {
  return (
    <div
      className="sky-dialog-island"
      style={{ display: "contents" }}
      onPointerDown={stop}
      onPointerUp={stop}
      onMouseDown={stop}
      onMouseUp={stop}
      onClick={stop}
      onDoubleClick={stop}
      onContextMenu={stop}
      onKeyDown={stop}
      onKeyUp={stop}
      onWheel={stop}
    >
      {children}
    </div>
  );
}
