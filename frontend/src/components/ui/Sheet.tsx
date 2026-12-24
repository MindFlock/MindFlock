/** ui/Sheet — THE phone bottom sheet (SPEC §4.7): the phone's ⋯ menu, the
 * phone No note. It rises from the bottom edge over a scrim, with a grab
 * handle on top.
 *
 * It closes four ways, all through `onClose`: a tap on the scrim, Esc, a tap
 * on the grab handle (it is a button, so a screen reader can close it too),
 * or dragging the handle or the head down past SHEET_CLOSE_DRAG px. Focus
 * stays inside while it is open and goes back to the opener after
 * (`useModalFocus`, shared with ui/Dialog).
 *
 *   <Sheet title="api-auth" onClose={close}>…rows…</Sheet> */

import { useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode, type RefObject } from "react";
import { ModalPortal, trapTab, useModalFocus } from "./Dialog";
import "./dialog.css";

/** How far down the sheet must be dragged to close it. */
export const SHEET_CLOSE_DRAG = 80;

/** Whether a drag that ended `dy` px down (negative: up) closes the sheet. */
export function dragCloses(dy: number): boolean {
  return dy >= SHEET_CLOSE_DRAG;
}

/** How far a drag moves the sheet: down follows the finger, up barely gives. */
export function dragOffset(dy: number): number {
  return dy > 0 ? dy : Math.max(-12, dy / 6);
}

export interface SheetProps {
  /** The sheet's head; also its name for a screen reader. */
  title?: ReactNode;
  /** The name for a screen reader when there is no title. */
  label?: string;
  children?: ReactNode;
  onClose(): void;
  initialFocus?: RefObject<HTMLElement | null>;
  /** Layout classes only — never a colour. */
  className?: string;
  inline?: boolean;
}

export function Sheet({ title, label, children, onClose, initialFocus, className, inline }: SheetProps) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId() + "-title";
  const drag = useRef<{ y: number; id: number } | null>(null);
  // A drag ends in a click on the handle: that click must not close it again.
  const dragged = useRef(false);
  const [dy, setDy] = useState(0);
  useModalFocus(panel, initialFocus);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onClose();
    } else if (e.key === "Tab" && panel.current) {
      e.stopPropagation();
      trapTab(e, panel.current);
    }
  };

  const down = (e: PointerEvent<HTMLElement>) => {
    drag.current = { y: e.clientY, id: e.pointerId };
    dragged.current = false;
  };
  const move = (e: PointerEvent<HTMLElement>) => {
    if (!drag.current || drag.current.id !== e.pointerId) return;
    const d = e.clientY - drag.current.y;
    // Capture only once it is a drag: capturing on press would take the
    // click away from the handle button, and a tap there closes the sheet.
    if (!dragged.current && Math.abs(d) > 4) {
      dragged.current = true;
      e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    setDy(d);
  };
  const up = (e: PointerEvent<HTMLElement>) => {
    if (!drag.current || drag.current.id !== e.pointerId) return;
    const moved = e.clientY - drag.current.y;
    drag.current = null;
    setDy(0);
    if (dragCloses(moved)) onClose();
  };
  const grip = { onPointerDown: down, onPointerMove: move, onPointerUp: up, onPointerCancel: up };

  return (
    <ModalPortal inline={inline}>
      <div className="ui-sheet-layer">
        <div className="ui-dlg-scrim" onMouseDown={onClose} aria-hidden="true" />
        <div
          ref={panel}
          className={"ui-sheet" + (dy ? " is-dragging" : "") + (className ? " " + className : "")}
          role="dialog"
          aria-modal="true"
          aria-labelledby={title ? titleId : undefined}
          aria-label={title ? undefined : label}
          tabIndex={-1}
          onKeyDown={onKeyDown}
          style={dy ? { transform: `translateY(${dragOffset(dy)}px)` } : undefined}
        >
          <div className="ui-sheet-top" {...grip}>
            <button
              type="button"
              className="ui-sheet-grab"
              aria-label="Close"
              onClick={() => {
                if (!dragged.current) onClose();
                dragged.current = false;
              }}
            >
              <span className="ui-sheet-bar" aria-hidden="true" />
            </button>
            {title ? (
              <h2 id={titleId} className="ui-sheet-title">
                {title}
              </h2>
            ) : null}
          </div>
          <div className="ui-sheet-body">{children}</div>
        </div>
      </div>
    </ModalPortal>
  );
}
