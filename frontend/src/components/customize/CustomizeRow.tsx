/** One row of a Customize page — the same shape on both pages: a ⠿ grip to
 * drag it, a switch, the item's name, one line saying what it is (or when it
 * shows), and ↑ ↓ for the keyboard. A drop lands the dragged row where this
 * one is. DOM only (no window.prompt / confirm: the desktop app has none). */

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../icons";

/** The drag payload type: rows only accept rows from their own list. */
const ROW_MIME = "application/x-mf-customize-row";

/** Where focus goes after a move: the arrow pressed (`focused`) may now be
 * disabled (the row reached the top or the bottom); then the other arrow,
 * when it is enabled. null: leave it where it is. */
export function moveFocusTarget(focused: "up" | "down", first: boolean, last: boolean): "up" | "down" | null {
  if (focused === "up" && first && !last) return "down";
  if (focused === "down" && last && !first) return "up";
  return null;
}

export function CustomizeRow({
  id,
  list,
  label,
  note,
  on,
  locked,
  lockedWhy,
  onToggle,
  onMove,
  onDropBefore,
  first,
  last,
}: {
  id: string;
  /** Which list the row is in: a drop from another list is ignored. */
  list: string;
  label: string;
  note: ReactNode;
  on: boolean;
  /** Can't be switched off (Agent). */
  locked?: boolean;
  lockedWhy?: string;
  onToggle(): void;
  onMove(dir: -1 | 1): void;
  /** A row of the same list was dropped on this one. */
  onDropBefore(dragged: string): void;
  first: boolean;
  last: boolean;
}) {
  const [over, setOver] = useState(false);
  const inputId = "cz-" + list + "-" + id;
  // A move to the end disables the arrow just pressed: hand focus to the
  // other one, so it never rests on a disabled button.
  // The arrow pressed is remembered at the press: a browser may already
  // have moved focus to the page when the button turned disabled.
  const upRef = useRef<HTMLButtonElement>(null);
  const downRef = useRef<HTMLButtonElement>(null);
  const pressed = useRef<"up" | "down" | null>(null);
  useEffect(() => {
    const focused = pressed.current;
    pressed.current = null;
    if (!focused || typeof document === "undefined") return;
    const active = document.activeElement;
    const own = focused === "up" ? upRef.current : downRef.current;
    if (active && active !== document.body && active !== own) return;
    const to = moveFocusTarget(focused, first, last);
    if (to) (to === "up" ? upRef : downRef).current?.focus();
  }, [first, last]);
  return (
    <li
      className={"cz-row" + (on ? "" : " is-off") + (over ? " drop-over" : "")}
      data-item={id}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes(ROW_MIME + "/" + list)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        setOver(false);
        const dragged = e.dataTransfer.getData(ROW_MIME + "/" + list);
        if (!dragged) return;
        e.preventDefault();
        if (dragged !== id) onDropBefore(dragged);
      }}
    >
      <span
        className="cz-grip"
        draggable
        title="Drag to reorder"
        aria-hidden="true"
        onDragStart={(e) => {
          e.dataTransfer.setData(ROW_MIME + "/" + list, id);
          e.dataTransfer.effectAllowed = "move";
        }}
      >
        <Icon name="grip" size={14} />
      </span>
      <label className="cz-switch" htmlFor={inputId} title={locked ? lockedWhy : on ? "Shown — click to hide" : "Hidden — click to show"}>
        <input
          id={inputId}
          type="checkbox"
          role="switch"
          checked={on}
          disabled={locked}
          onChange={onToggle}
        />
        <span className="cz-track" aria-hidden="true" />
      </label>
      <span className="cz-text">
        <label className="cz-name" htmlFor={inputId}>
          {label}
        </label>
        <span className="cz-note">{note}</span>
      </span>
      <span className="cz-move">
        <button ref={upRef} className="cz-move-btn" type="button" aria-label={"Move " + label + " up"} title="Move up" disabled={first}
          onClick={() => {
            pressed.current = "up";
            onMove(-1);
          }}
        >
          ↑
        </button>
        <button ref={downRef} className="cz-move-btn" type="button" aria-label={"Move " + label + " down"} title="Move down" disabled={last}
          onClick={() => {
            pressed.current = "down";
            onMove(1);
          }}
        >
          ↓
        </button>
      </span>
    </li>
  );
}
