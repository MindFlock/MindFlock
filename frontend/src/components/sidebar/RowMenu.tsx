/** A sidebar row's floating menu: opened from the row's ⋯ (hung under it) or
 * a right-click / Shift+F10 / the Menu key on the row (at the pointer).
 *
 * The session menu (a <SessionMenu> child) IS a ui/Menu: its model becomes
 * Menu entries (SessionMenu.sessionMenuEntries), so the row's menu has the
 * one look, keys and type-ahead every menu has. Any other child (a chip's
 * small menu) is drawn on the same ui surface (.mf-float.mf-menu), placed
 * and dismissed by ui/placement the way a Menu is.
 *
 * Portalled to <body> and position: fixed, collision-aware: the sidebar list
 * scrolls, and the pane-menu clipping bug (#210) was a popover drawn inside a
 * box that clipped or painted over it. */

import {
  isValidElement,
  useCallback,
  useRef,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import type { MenuAnchor } from "../../lib/menuPlace";
import { Menu, type CloseReason } from "../ui/Menu";
import {
  FLOAT_TREE_ATTR,
  inLayer,
  useDismiss,
  useFloatPosition,
  useIsoLayoutEffect,
  useTreeId,
  type Anchor,
} from "../ui/placement";
import { SessionMenu, sessionMenuEntries, type SessionMenuProps } from "./SessionMenu";

export interface RowMenuOpen extends MenuAnchor {
  /** Opened from the keyboard: focus goes to its first item. */
  keyboard: boolean;
}

interface RowMenuProps {
  id: string;
  at: RowMenuOpen;
  label: string;
  /** The control that opened it: a press on it toggles the menu, so it isn't "outside". */
  opener: HTMLElement | null;
  /** `refocus`: hand focus back to the opener (Escape). */
  onClose(refocus: boolean): void;
  children: ReactNode;
}

/** Where it hangs: under the opener, right edges lined up, for the ⋯; at
 * the pointer for a right-click. */
export function rowMenuAnchor(at: RowMenuOpen, opener: HTMLElement | null): { anchor: Anchor; align: "start" | "end"; gap: number } {
  if (at.align === "end") {
    if (opener && opener.isConnected) return { anchor: { el: opener }, align: "end", gap: 4 };
    return { anchor: { rect: { x: at.x, y: at.flipY, width: 0, height: Math.max(0, at.y - at.flipY) } }, align: "end", gap: 0 };
  }
  return { anchor: { point: { x: at.x, y: at.y } }, align: "start", gap: 0 };
}

const refocusOn = (r: CloseReason) => r === "escape" || r === "tab";

export function RowMenu(props: RowMenuProps) {
  const { id, at, label, opener, onClose, children } = props;
  if (isValidElement(children) && children.type === SessionMenu) {
    const sm = children.props as SessionMenuProps;
    const { anchor, align, gap } = rowMenuAnchor(at, opener);
    return (
      <Menu
        id={id}
        label={label}
        anchor={anchor}
        side="bottom"
        align={align}
        gap={gap}
        initialFocus={at.keyboard ? "first" : "none"}
        entries={sessionMenuEntries({ ...sm, onDone: undefined })}
        // Close session stays in view while the rest scrolls, as on a pane.
        pinFrom="close"
        onClose={(r) => onClose(refocusOn(r))}
      />
    );
  }
  return <RowFloat {...props} />;
}

const ITEMS = "button:not(:disabled), [role='menuitem']:not([aria-disabled='true'])";

/** Any other child, on the ui/Menu surface. */
function RowFloat({ id, at, label, opener, onClose, children }: RowMenuProps) {
  const tree = useTreeId();
  const box = useRef<HTMLDivElement | null>(null);
  const close = useRef(onClose);
  close.current = onClose;
  const { anchor, align, gap } = rowMenuAnchor(at, opener);
  useDismiss({ tree, anchor, onOutside: () => close.current(false), onEscape: () => close.current(true) });
  const { style, placement } = useFloatPosition(anchor, box, { side: "bottom", align, gap });

  // Opened from the keyboard: its first item takes focus, once it is placed.
  const focused = useRef(false);
  useIsoLayoutEffect(() => {
    if (!placement || !at.keyboard || focused.current) return;
    focused.current = true;
    box.current?.querySelector<HTMLElement>(ITEMS)?.focus();
  }, [placement, at.keyboard]);

  // ↑/↓ walk the items, Home/End jump to the ends, Tab closes.
  const onKeyDown = useCallback((e: ReactKeyboardEvent) => {
    if (e.key === "Tab") {
      e.preventDefault();
      close.current(true);
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    const items = Array.from(box.current?.querySelectorAll<HTMLElement>(ITEMS) ?? []);
    if (!items.length) return;
    e.preventDefault();
    const i = items.indexOf(document.activeElement as HTMLElement);
    const n = items.length;
    const next =
      e.key === "Home" ? 0 : e.key === "End" ? n - 1 : e.key === "ArrowDown" ? (i + 1) % n : (i - 1 + n) % n;
    items[next].focus();
  }, []);

  return inLayer(
    <div
      ref={box}
      id={id}
      className="mf-float mf-menu"
      role="menu"
      aria-label={label}
      data-side={placement?.side}
      {...{ [FLOAT_TREE_ATTR]: tree }}
      style={style}
      onKeyDown={onKeyDown}
      // A press inside never reaches the row (select, rename, drag).
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      {children}
    </div>,
  );
}
