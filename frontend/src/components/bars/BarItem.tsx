/** The bars' drawing side of the item API (registry.ts): <Bar> lays one
 * bar's registered items out in its zones, <BarButton> and <BarText> are
 * what an item's render returns, and the right-click menu is the same on
 * all three bars (SPEC §5.1 "All three bars").
 *
 *   <Bar name="bottom" ctx={{ view: "terminals", session: "api-auth" }} />
 *
 * An item whose render returns null leaves nothing behind: the bar wraps no
 * element around it. Its <BarButton> opens the item's popover (if it has
 * one) downward from the upper and lower bars and upward from the bottom
 * bar. A bar too narrow for its items folds them by FOLD step until they
 * fit (SPEC §5.1 "Narrow windows").
 *
 * Right-click on any bar: "Show in the bar", a checkbox per optional item of
 * that bar, then "Customize…" (Appearance › Layout › Bars). The bars themselves
 * cannot be hidden.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type RefObject,
} from "react";
import { Icon, type IconName } from "../../icons";
import { ContextMenu, Menu, useContextMenu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Popover } from "../ui/Popover";
import { Tooltip } from "../ui/Tooltip";
import { useIsoLayoutEffect } from "../ui/placement";
import { openLayout } from "../customize/openLayout";
import { isItemShown, setBarItemShown, useBarsPref, type BarsPref } from "../../state/bars";
import {
  BAR_LABEL,
  BAR_ZONES,
  barItem,
  barItems,
  foldedAs,
  foldLevel,
  foldRuleAt,
  foldSteps,
  itemInContext,
  middleHolder,
  popoverAlign,
  popoverSide,
  subscribeBarItems,
  type BarContext,
  type BarItemSpec,
  type BarName,
  type BarPopoverFrame,
  type BarPopoverSpec,
  type FoldTo,
} from "./registry";
import "./bars.css";

// ---- which items a bar draws ----------------------------------------------

/** The items a bar draws now, by zone: in context, and not turned off. */
export function itemsToDraw(
  list: readonly BarItemSpec[],
  ctx: BarContext,
  pref: BarsPref,
): BarItemSpec[] {
  return list.filter((it) => itemInContext(it, ctx) && isItemShown(it, pref));
}

/** The right-click menu's rows for one bar: "Show in the bar" with a
 * checkbox per optional item (in context or not: a session's items are
 * listed on a view with no session in sight too), then "Customize…". */
export function barMenuEntries(
  bar: BarName,
  list: readonly BarItemSpec[],
  pref: BarsPref,
  toggle: (id: string, shown: boolean) => void = (id, shown) => void setBarItemShown(id, shown),
  customize: () => void = () => openLayout("bars"),
): MenuEntry[] {
  const optional = list.filter((it) => it.bar === bar && it.optional);
  const rows: MenuEntry[] = [];
  if (optional.length) {
    rows.push({ kind: "group", label: "Show in the bar" });
    for (const it of optional) {
      const shown = isItemShown(it, pref);
      rows.push({
        id: it.id,
        label: it.label,
        checked: shown,
        keepOpen: true,
        onSelect: () => toggle(it.id, !shown),
      });
    }
    rows.push({ kind: "group" });
  }
  rows.push({ id: "customize", label: "Customize…", onSelect: customize });
  return rows;
}

function useBarItems(bar: BarName): BarItemSpec[] {
  const get = useCallback(() => barItems(bar), [bar]);
  return useSyncExternalStore(subscribeBarItems, get, get);
}

type BarMenuTarget = {
  onContextMenu: (e: ReactMouseEvent<HTMLElement>) => void;
  onKeyDown: (e: ReactKeyboardEvent<HTMLElement>) => void;
};

/** A bar's right-click menu, for a bar drawn by hand (today's upper bar)
 * as much as for <Bar>: spread `targetProps` on the bar, render `menu`. An
 * item with a right-click menu of its own (the mic) keeps it: a right-click
 * it already handled (preventDefault) does not open the bar's too. */
export function useBarMenu(bar: BarName): { targetProps: BarMenuTarget; menu: ReactNode } {
  const cm = useContextMenu<HTMLElement>();
  const targetProps: BarMenuTarget = {
    onContextMenu: (e) => {
      if (!e.defaultPrevented) cm.targetProps.onContextMenu(e);
    },
    onKeyDown: (e) => {
      if (!e.defaultPrevented) cm.targetProps.onKeyDown(e);
    },
  };
  const list = useBarItems(bar);
  const pref = useBarsPref();
  const menu = cm.at ? (
    <ContextMenu
      at={cm.at}
      onClose={cm.close}
      label={"Items in " + BAR_LABEL[bar]}
      entries={barMenuEntries(bar, list, pref)}
    />
  ) : null;
  return { targetProps, menu };
}

/** Whether one item is drawn as far as the person's ticks go: for an item a
 * bar drawn by hand places itself. Unregistered ids are shown. */
export function useBarItemShown(id: string): boolean {
  const pref = useBarsPref();
  const get = useCallback(() => barItem(id), [id]);
  const spec = useSyncExternalStore(subscribeBarItems, get, get);
  return spec ? isItemShown(spec, pref) : true;
}

// ---- folding ------------------------------------------------------------------

/** How many fold steps a bar takes: none while its items fit, one more each
 * time they overflow, back to none when it grows. Measured before paint, so
 * a fold never flashes. Measured again when an item grows by itself, and
 * from none when other items are drawn (`drawn`: a selection starts or
 * ends). (No layout, as in a test: it never folds.) */
export function useFoldTaken(ref: RefObject<HTMLElement | null>, stepCount: number, drawn = ""): number {
  const [taken, setTaken] = useState(0);
  const [, setTick] = useState(0);
  const lastWidth = useRef(-1);

  useIsoLayoutEffect(() => setTaken(0), [drawn]);

  useIsoLayoutEffect(() => {
    const el = ref.current;
    if (!el || taken >= stepCount) return;
    if (el.scrollWidth > el.clientWidth + 1) setTaken(taken + 1);
  });

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      const w = el.clientWidth;
      if (w === lastWidth.current) return;
      const grew = w > lastWidth.current;
      lastWidth.current = w;
      if (grew) setTaken(0);
      else setTick((t) => t + 1);
    });
    ro.observe(el);
    // An item's own store can change its words without the bar drawing again.
    const zones = new ResizeObserver(() => {
      if (el.scrollWidth > el.clientWidth + 1) setTick((t) => t + 1);
    });
    for (const z of Array.from(el.children)) zones.observe(z);
    return () => {
      ro.disconnect();
      zones.disconnect();
    };
  }, [ref]);

  return Math.min(taken, stepCount);
}

// ---- one item -------------------------------------------------------------------

type ItemFrame = {
  spec: BarItemSpec;
  ctx: BarContext;
  folded: FoldTo | null;
};

const ItemCtx = createContext<ItemFrame | null>(null);

/** One item: its render, inside what <BarButton> needs to know. No element
 * of its own, so a render that returns null draws nothing. */
function BarItemSlot({ spec, ctx, folded, level }: ItemFrame & { level: number }) {
  const Render = spec.render;
  // Only an item that folds more than once is told its step.
  const step = Array.isArray(spec.foldAs) ? (foldRuleAt(spec, level)?.step ?? null) : undefined;
  return (
    <ItemCtx.Provider value={{ spec, ctx, folded }}>
      {step === undefined ? <Render ctx={ctx} folded={folded} bar={spec.bar} /> : <Render ctx={ctx} folded={folded} bar={spec.bar} foldStep={step} />}
    </ItemCtx.Provider>
  );
}

export type BarButtonProps = {
  /** Its name: the tooltip, and the button's name when only the icon shows. */
  label: string;
  /** The button's name even while words show, when the words leave
   * something out (the computer item says the whole state). */
  ariaLabel?: string;
  kbd?: string;
  icon?: IconName;
  /** The words beside the icon. Left out (or folded to `icon`): icon only. */
  children?: ReactNode;
  /** Mono text (a branch, ports). */
  mono?: boolean;
  /** The bars' only colour: an amber dot in front (usage at 80% or more). */
  dot?: "attn";
  /** For an item with no popover. Gets the button, for something that hangs
   * from it. */
  onClick?: (button: HTMLButtonElement | null) => void;
  /** A menu this button opens instead of a popover (the branch menu):
   * upward from the bottom bar, downward from the others. */
  menu?: MenuEntry[];
  /** The menu's name for a screen reader (default: the label). */
  menuLabel?: string;
  /** The pressed look (an open view tab, a menu that is open). */
  active?: boolean;
  className?: string;
};

/** The button an item draws. Opens the item's popover, if it has one, or
 * its `menu`. */
export function BarButton({ label, ariaLabel, kbd, icon, children, mono, dot, onClick, menu, menuLabel, active, className }: BarButtonProps) {
  const frame = useContext(ItemCtx);
  const ref = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const popover = menu ? undefined : frame?.spec.popover;
  const iconOnly = !children || frame?.folded === "icon";
  const side = frame ? popoverSide(frame.spec.bar) : "bottom";
  const align = frame ? popoverAlign(frame.spec.zone) : "start";

  return (
    <>
      {/* No tooltip while its own popover or menu is open: it would only
          cover what the pill opened (the This computer popover's rows). */}
      <Tooltip label={label} kbd={kbd} side={frame ? popoverSide(frame.spec.bar) : "bottom"} disabled={!!active || open}>
        <button
          ref={ref}
          type="button"
          className={
            "mf-bar-btn" +
            (mono ? " mf-bar-mono" : "") +
            (iconOnly ? " mf-bar-icononly" : "") +
            (active || open ? " is-active" : "") +
            (className ? " " + className : "")
          }
          aria-label={ariaLabel || (iconOnly ? label : undefined)}
          aria-haspopup={popover ? "dialog" : menu ? "menu" : undefined}
          aria-expanded={popover || menu ? open : undefined}
          data-bar-item={frame?.spec.id}
          onClick={() => {
            if (popover || menu) setOpen((o) => !o);
            onClick?.(ref.current);
          }}
        >
          {dot && <span className="mf-bar-dot" data-tone={dot} aria-hidden="true" />}
          {icon && <Icon name={icon} size={14} />}
          {!iconOnly && <span className="mf-bar-label">{children}</span>}
        </button>
      </Tooltip>
      {open && menu && (
        <Menu
          label={menuLabel || label}
          entries={menu}
          anchor={{ ref }}
          side={side}
          align={align}
          onClose={() => setOpen(false)}
        />
      )}
      {open && popover && frame && (
        <BarPopover spec={popover} ctx={frame.ctx} anchorRef={ref} side={side} align={align} close={() => setOpen(false)} />
      )}
    </>
  );
}

/** An item's open popover: its spec's body, or what its `useFrame` hook
 * gives (head status and action, footer rows, a body of its own). */
function BarPopover({
  spec,
  ctx,
  anchorRef,
  side,
  align,
  close,
}: {
  spec: BarPopoverSpec;
  ctx: BarContext;
  anchorRef: RefObject<HTMLButtonElement | null>;
  side: "top" | "bottom";
  align: "start" | "end";
  close: () => void;
}) {
  const props = { ctx, close };
  // The same hook (or none) for the item's whole life: registered once.
  const f: BarPopoverFrame = spec.useFrame ? spec.useFrame(props) : {};
  const Body = spec.body;
  const body = f.children !== undefined ? f.children : Body ? <Body {...props} /> : null;
  return (
    <Popover
      title={f.title ?? spec.title}
      status={f.status}
      action={f.action}
      footer={f.footer}
      anchor={{ ref: anchorRef }}
      width={spec.width}
      side={side}
      align={align}
      onClose={close}
    >
      {body}
    </Popover>
  );
}

/** Quiet words that open nothing. */
export function BarText({ children, mono, title }: { children: ReactNode; mono?: boolean; title?: string }) {
  return (
    <span className={"mf-bar-text" + (mono ? " mf-bar-mono" : "")} title={title}>
      {children}
    </span>
  );
}

// ---- a whole bar ----------------------------------------------------------------

/** The lower bar middle's ▾: the items that folded `to: "menu"`. */
function FoldedMenu({ items, ctx }: { items: BarItemSpec[]; ctx: BarContext }) {
  const m = useMenuTrigger();
  const entries = items.flatMap((it) => (it.menuEntry ? [it.menuEntry(ctx)] : []));
  if (!entries.length) return null;
  return (
    <>
      <Tooltip label="This view's controls">
        <button type="button" className="mf-bar-btn mf-bar-icononly" aria-label="This view's controls" {...m.triggerProps}>
          <Icon name="chev-d" size={14} />
        </button>
      </Tooltip>
      {m.open && <Menu {...m.menuProps} label="This view's controls" entries={entries} />}
    </>
  );
}

export type BarProps = {
  name: BarName;
  ctx: BarContext;
  className?: string;
  /** Anything the bar draws itself after its zones (the window buttons). */
  children?: ReactNode;
};

/** The item that has the lower bar's middle to itself now (`takesMiddle`),
 * live: the bar redraws when any holder's store changes. */
function useMiddleHolder(drawn: readonly BarItemSpec[]): string | null {
  const holders = drawn.filter((it) => it.bar === "lower" && it.zone === "middle" && it.takesMiddle);
  const key = holders.map((h) => h.id).join(",");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const subscribe = useCallback(
    (fn: () => void) => {
      const offs = holders.map((h) => (h.bar === "lower" && h.takesMiddle ? h.takesMiddle.subscribe(fn) : () => {}));
      return () => offs.forEach((off) => off());
    },
    [key],
  );
  const get = () => middleHolder(holders);
  return useSyncExternalStore(subscribe, get, get);
}

/** One of the three bars, drawn from the registry. */
/** The middle zone, all folds taken and still too narrow, scrolls
 * (bars.css): the edge with more past it fades (data-more, as the dialog
 * tabs' row does: ui/DialogTabs), so a cut label reads as "scroll", not
 * clipped ("e yet 9" at 390 px). `key`: what is drawn, measured again when
 * it changes. */
export function useZoneEdges(ref: RefObject<HTMLElement | null>, key: string): void {
  useEffect(() => {
    const zone = ref.current?.querySelector<HTMLElement>('.mf-bar-zone[data-zone="middle"]');
    if (!zone) return;
    const edges = () => {
      const less = zone.scrollLeft > 1;
      const more = zone.scrollLeft + zone.clientWidth < zone.scrollWidth - 1;
      const v = less && more ? "both" : more ? "end" : less ? "start" : "";
      if ((zone.dataset.more || "") !== v) zone.dataset.more = v;
    };
    edges();
    zone.addEventListener("scroll", edges, { passive: true });
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(edges);
    ro?.observe(zone);
    for (const c of Array.from(zone.children)) ro?.observe(c);
    return () => {
      zone.removeEventListener("scroll", edges);
      ro?.disconnect();
    };
  }, [ref, key]);
}

export function Bar({ name, ctx, className, children }: BarProps) {
  const ref = useRef<HTMLDivElement>(null);
  const pref = useBarsPref();
  const drawn = itemsToDraw(useBarItems(name), ctx, pref);
  const holder = useMiddleHolder(drawn);
  const steps = foldSteps(drawn);
  const level = foldLevel(steps, useFoldTaken(ref, steps.length, drawn.map((it) => it.id).join(" ") + "|" + (holder || "")));
  const { targetProps, menu } = useBarMenu(name);
  useZoneEdges(ref, drawn.map((it) => it.id).join(" ") + "|" + level + "|" + (holder || ""));

  return (
    <div
      ref={ref}
      className={"mf-bar mf-bar--" + name + (className ? " " + className : "")}
      role="group"
      aria-label={BAR_LABEL[name].replace(/^the /, "The ")}
      data-bar={name}
      data-fold={level || undefined}
      // Every fold taken: what is left gives way rather than overlap (bars.css).
      data-fold-all={steps.length > 0 && level === steps[steps.length - 1] ? "" : undefined}
      {...targetProps}
    >
      {(BAR_ZONES[name] as readonly string[]).map((zone) => {
        const inZone = drawn.filter((it) => it.zone === zone);
        const toMenu = inZone.filter((it) => foldedAs(it, level, holder) === "menu");
        return (
          <div key={zone} className="mf-bar-zone" data-zone={zone} data-held={zone === "middle" && holder ? holder : undefined}>
            {inZone.map((it) => {
              const folded = foldedAs(it, level, holder);
              if (folded === "hide" || folded === "menu") return null;
              return <BarItemSlot key={it.id} spec={it} ctx={ctx} folded={folded} level={level} />;
            })}
            {toMenu.length > 0 && <FoldedMenu items={toMenu} ctx={ctx} />}
          </div>
        );
      })}
      {children}
      {menu}
    </div>
  );
}
