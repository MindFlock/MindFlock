/** The "drop to pop out" edge: while a session (a pane header, a rail row) or
 * a view (the Sky, To-do) is being dragged and could go into a window of its
 * own, a strip down the window's right edge says so; a drop on it opens that
 * window right there (grid/tearOff `useTearDrag`). Dropping outside the window
 * does the same; the edge is the way when there is no "outside" to reach — a
 * maximized window on one screen — or when the desktop does not report where
 * a drag ended outside the window. */

import { useState, type DragEvent } from "react";
import { useTearDrag } from "./tearOff";
import "./TearOffEdge.css";
import { Icon } from "../../icons";

export function TearOffEdge() {
  const active = useTearDrag((s) => s.active);
  const [over, setOver] = useState(false);
  if (!active) return null;
  const accept = (ev: DragEvent<HTMLDivElement>) => {
    ev.preventDefault();
    ev.dataTransfer.dropEffect = "move";
    if (!over) setOver(true);
  };
  return (
    <div
      id="tear-off-edge"
      className={over ? "is-over" : undefined}
      role="region"
      aria-label={"Drop to open " + active.label + " in a new window"}
      onDragEnter={accept}
      onDragOver={accept}
      onDragLeave={(ev) => {
        if (!ev.currentTarget.contains(ev.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        setOver(false);
        const t = useTearDrag.getState().active;
        useTearDrag.getState().set(null);
        t?.drop({ x: ev.screenX, y: ev.screenY });
      }}
    >
      <span className="tear-off-glyph" aria-hidden="true">
        <Icon name="popout" size={14} />
      </span>
      <span className="tear-off-words">
        Drop to open <b>{active.label}</b> in a new window
      </span>
    </div>
  );
}
