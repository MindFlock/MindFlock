/** Popover — THE popover (SPEC §4.7): the Menu's surface with a head, a free
 * body and footer rows. Usage, the bell, memory, CPU, devices and ports all
 * open one.
 *
 *   head    title 13/600 · a muted status ("updated 2 min ago") · at most
 *           one icon action on the right (with its tooltip)
 *   body    anything
 *   footer  Menu rows with a chevron ("Open Settings › Accounts")
 *
 * From a bar pill it opens downward under the pill, lined up with its start
 * edge and shifted or flipped to stay on screen (placement.ts). It is a
 * non-modal dialog named by its title: it takes focus when it opens, Tab
 * walks through it, ↑ ↓ move between footer rows, Esc, a press outside or a
 * Tab past either end closes it, and focus goes back to the pill (never to
 * the page body, where the popover's layer would leave it, SPEC §15.1).
 *
 *   const p = usePopoverTrigger();
 *   <button {...p.triggerProps}>…</button>
 *   {p.open && <Popover {...p.popoverProps} title="Usage" status="updated 2 min ago">…</Popover>}
 */

import { useCallback, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { btnClass } from "./Button";
import { MenuRowContent, menuItemName, menuRowClass, type CloseReason, type MenuItem } from "./Menu";
import {
  FLOAT_TREE_ATTR,
  inLayer,
  inTree,
  useDismiss,
  useFloatPosition,
  useIsoLayoutEffect,
  useReturnFocus,
  useTreeId,
  type Align,
  type Anchor,
  type Side,
} from "./placement";
import { Tooltip } from "./Tooltip";
import { tabStops } from "./Dialog";
import "./float.css";

export type PopoverAction = {
  icon: IconName;
  /** Its name and tooltip ("Refresh"). */
  label: string;
  kbd?: string;
  onClick: () => void;
};

export type PopoverProps = {
  title: string;
  anchor: Anchor;
  onClose: (reason: CloseReason) => void;
  /** Muted words beside the title ("updated 2 min ago"). */
  status?: ReactNode;
  /** The one icon action in the head. */
  action?: PopoverAction;
  /** Footer rows: Menu rows, each with a chevron. */
  footer?: MenuItem[];
  children?: ReactNode;
  side?: Side;
  align?: Align;
  /** Default 340. */
  width?: number;
  id?: string;
  className?: string;
};

/** The head, body and footer, without the floating: Popover draws it; a
 * sheet or a test can too. */
export function PopoverFrame({
  title,
  titleId,
  status,
  action,
  footer,
  children,
  onPick,
}: Pick<PopoverProps, "title" | "status" | "action" | "footer" | "children"> & {
  titleId?: string;
  onPick?: (item: MenuItem) => void;
}) {
  // The footer is a small menu: one Tab stop, ↑ ↓ move along its rows.
  const footRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const [footAt, setFootAt] = useState(0);
  const onFootKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const n = footer?.length ?? 0;
    if (!n) return;
    let next = -1;
    if (e.key === "ArrowDown") next = (footAt + 1) % n;
    else if (e.key === "ArrowUp") next = (footAt - 1 + n) % n;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = n - 1;
    if (next < 0) return;
    e.preventDefault();
    setFootAt(next);
    footRefs.current[next]?.focus();
  };
  return (
    <>
      <div className="mf-pophead">
        <span className="mf-pophead-title" id={titleId}>
          {title}
        </span>
        {status ? <span className="mf-pophead-status">{status}</span> : null}
        {action ? (
          <Tooltip label={action.label} kbd={action.kbd}>
            <button type="button" className={btnClass("ghost", "sm") + " mf-pophead-action"} aria-label={action.label} onClick={action.onClick}>
              <Icon name={action.icon} size={14} />
            </button>
          </Tooltip>
        ) : null}
      </div>
      {children !== undefined && children !== null ? <div className="mf-popbody">{children}</div> : null}
      {footer?.length ? (
        <div className="mf-popfoot" role="menu" aria-label={"More about " + title} onKeyDown={onFootKey}>
          {footer.map((item, i) => (
            <button
              key={item.id ?? item.label}
              ref={(el) => {
                footRefs.current[i] = el;
              }}
              type="button"
              role="menuitem"
              tabIndex={i === footAt ? 0 : -1}
              onFocus={() => setFootAt(i)}
              className={menuRowClass(item)}
              aria-label={menuItemName(item)}
              aria-disabled={item.disabled ? true : undefined}
              onClick={() => {
                if (!item.disabled) onPick?.(item);
              }}
            >
              <MenuRowContent item={item} chevron={!item.danger} />
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}

/** Whether a Tab leaves the popover: past its last control going forward,
 * before its first going back (or from the surface itself), or when it has
 * none. `index` is -1 when focus is on the surface. */
export function tabLeaves(count: number, index: number, back: boolean): boolean {
  if (count === 0) return true;
  return back ? index <= 0 : index === count - 1;
}

export function Popover(props: PopoverProps) {
  const { title, anchor, onClose, width = 340 } = props;
  const tree = useTreeId();
  const surface = useRef<HTMLDivElement>(null);
  const autoId = useId();
  const id = props.id ?? autoId;
  const titleId = id + "-title";

  useDismiss({ tree, anchor, onOutside: () => onClose("outside"), onEscape: () => onClose("escape") });
  useReturnFocus((el) => inTree(el, tree));
  const { style, placement } = useFloatPosition(anchor, surface, {
    side: props.side ?? "bottom",
    align: props.align ?? "start",
    gap: 4,
  });

  const placed = placement !== null;
  const focused = useRef(false);
  useIsoLayoutEffect(() => {
    if (!placed || focused.current) return;
    focused.current = true;
    surface.current?.focus({ preventScroll: true });
  }, [placed]);

  const pick = (item: MenuItem) => {
    if (!item.keepOpen) onClose("select");
    item.onSelect?.();
  };

  return inLayer(
    <div
      ref={surface}
      id={id}
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      tabIndex={-1}
      onKeyDown={(e) => {
        if (e.key !== "Tab" || e.defaultPrevented || !surface.current) return;
        const items = tabStops(surface.current);
        if (!tabLeaves(items.length, items.indexOf(document.activeElement as HTMLElement), e.shiftKey)) return;
        e.preventDefault();
        onClose("tab");
      }}
      className={"mf-float mf-pop" + (props.className ? " " + props.className : "")}
      data-side={placement?.side}
      {...{ [FLOAT_TREE_ATTR]: tree }}
      style={{ ...style, width }}
    >
      <PopoverFrame
        title={title}
        titleId={titleId}
        status={props.status}
        action={props.action}
        footer={props.footer}
        onPick={pick}
      >
        {props.children}
      </PopoverFrame>
    </div>,
  );
}

/** A bar pill that opens a Popover under itself. */
export function usePopoverTrigger<T extends HTMLElement = HTMLButtonElement>() {
  const ref = useRef<T>(null);
  const [open, setOpen] = useState(false);
  const id = useId();
  const close = useCallback(() => setOpen(false), []);
  const triggerProps = {
    ref,
    "aria-haspopup": "dialog" as const,
    "aria-expanded": open,
    "aria-controls": open ? id : undefined,
    onClick: () => setOpen((o) => !o),
  };
  const popoverProps = { id, anchor: { ref } as Anchor, onClose: close };
  return { open, close, triggerProps, popoverProps };
}
