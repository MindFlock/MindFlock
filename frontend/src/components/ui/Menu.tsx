/** Menu — THE floating menu, and the context menu (SPEC §4.7). One surface
 * and one row anatomy for every menu in the app; Popover's footer and the
 * Picker's list reuse the row.
 *
 *   surface   --float, 1 px --hair edge, radius 10, 4 px inset,
 *             --shadow-float, 220–340 wide (float.css)
 *   head      optional: agent logo (or an icon) + title + a muted sub-line
 *             ("api-auth · feat/password-reset · Claude Code")
 *   row       28 px: a 16 px icon column (kept empty when there is no icon,
 *             so labels line up) · label · muted detail · shortcut, or a
 *             chevron for a submenu
 *   groups    `{ kind: "group", label }` starts a group under an 11 px muted
 *             label; `{ kind: "group" }` with no label is a hairline
 *   checked   a check in the icon column, in the text colour
 *   disabled  dimmed, with the REASON as its detail ("no PR yet") — the
 *             reason is required, so a dimmed row never leaves you guessing
 *   danger    red, and always last behind a hairline (the Menu moves it
 *             there); its onSelect opens a ui/Confirm, never acts at once
 *
 * Placement: under the trigger (`anchor`), or at the pointer for a context
 * menu, flipped to stay on screen (placement.ts). Keys: ↑ ↓ Home End move,
 * → or Enter opens a submenu, ← or Esc closes it, Enter or Space picks,
 * a letter jumps to the next row starting with it (type-ahead), Esc or Tab
 * closes the menu, and focus goes back to the trigger. Roles: menu,
 * menuitem / menuitemcheckbox, group; a row's name reads with its
 * shortcut ("Rename, F2").
 *
 * In JSX:
 *   const m = useMenuTrigger();
 *   <button {...m.triggerProps}>…</button>
 *   {m.open && <Menu {...m.menuProps} label="Session" entries={[…]} />}
 *
 *   const cm = useContextMenu();
 *   <div {...cm.targetProps}>…</div>
 *   {cm.at && <ContextMenu at={cm.at} onClose={cm.close} label="Session" entries={[…]} />}
 */

import {
  Fragment,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { Icon, type IconName } from "../../icons";
import { shownKey } from "../../lib/platform";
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
import "./float.css";

export type MenuItem = {
  kind?: "item";
  /** A stable key; the label is used when it is left out. */
  id?: string;
  label: string;
  icon?: IconName;
  /** Muted words on the right ("3 files", "main"). */
  detail?: string;
  /** A muted second line under the label, only when something needs saying
   * ("acme-api isn't there yet · it is copied over first"). */
  sub?: string;
  /** The key that does the same thing, as shown ("F2", "⌘K", "Alt+R"). */
  shortcut?: string;
  /** The row's tooltip: what a shortened label or sub-line leaves out (a
   * folder's full path). */
  title?: string;
  /** A toggle that is on: a check in the icon column. Set `false` for one
   * that is off, so it reads as a checkbox. */
  checked?: boolean;
  /** Why it cannot be used now ("no PR yet"). Dims the row and shows the
   * reason as its detail. */
  disabled?: string;
  /** Destructive: red, last, behind a hairline. Open a ui/Confirm. */
  danger?: boolean;
  /** A menu one level in; the row shows a chevron. */
  submenu?: MenuEntry[];
  onSelect?: () => void;
  /** Stay open after it is picked (a toggle you may flip more than once). */
  keepOpen?: boolean;
};
/** `wrap`: the label is a sentence (a note before the rows, "Its dev server
 * on :5173 stops here…"): it wraps instead of being cut. */
export type MenuGroup = { kind: "group"; label?: string; wrap?: boolean };
export type MenuEntry = MenuItem | MenuGroup;

export type MenuHead = {
  /** The agent's logo (`<AgentLogo>`), drawn at 16. */
  logo?: ReactNode;
  icon?: IconName;
  title: string;
  sub?: string;
};

export type CloseReason = "select" | "escape" | "outside" | "tab";
/** Which row has the focus when a menu opens; a number is that row's index
 * (a menu whose default is not its first row: Enter takes the default). */
export type InitialFocus = "first" | "last" | "none" | number;

export type MenuSection = { label?: string; wrap?: boolean; sep: boolean; items: MenuItem[] };

export function isItem(e: MenuEntry): e is MenuItem {
  return e.kind !== "group";
}

/** The rows a Menu draws, in order: groups as given, empty groups dropped,
 * and every danger row moved into one last group behind a hairline. */
export function arrangeMenu(entries: MenuEntry[]): MenuSection[] {
  const sections: MenuSection[] = [{ sep: false, items: [] }];
  const danger: MenuItem[] = [];
  for (const e of entries) {
    if (!isItem(e)) {
      sections.push({ label: e.label || undefined, ...(e.wrap && e.label ? { wrap: true } : {}), sep: !e.label, items: [] });
    } else if (e.danger) danger.push(e);
    else sections[sections.length - 1].items.push(e);
  }
  const out = sections.filter((s) => s.items.length > 0);
  if (danger.length) out.push({ sep: true, items: danger });
  if (out.length) out[0] = { ...out[0], sep: false };
  return out;
}

/** The index type-ahead lands on: the next row (after `from`, wrapping)
 * whose label starts with `query`. A query of one letter typed again and
 * again ("rrr") steps through the rows starting with that letter. -1 when
 * nothing matches. */
export function typeAheadIndex(labels: string[], from: number, query: string): number {
  if (!query || !labels.length) return -1;
  const q = query.toLowerCase();
  const same = q.split("").every((c) => c === q[0]);
  const n = labels.length;
  // A longer query keeps the current row if it still matches.
  const start = q.length > 1 && !same ? Math.max(from, 0) : from + 1;
  for (let k = 0; k < n; k++) {
    const i = (((start + k) % n) + n) % n;
    const l = labels[i].toLowerCase();
    if (l.startsWith(q) || (same && l.startsWith(q[0]))) return i;
  }
  return -1;
}

const KEY_NAMES: Record<string, string> = {
  "⌘": "Meta",
  Cmd: "Meta",
  "⌥": "Alt",
  Option: "Alt",
  "⇧": "Shift",
  "⌃": "Control",
  Ctrl: "Control",
  Del: "Delete",
  "⌫": "Backspace",
  Esc: "Escape",
  "↵": "Enter",
  "↑": "ArrowUp",
  "↓": "ArrowDown",
  "←": "ArrowLeft",
  "→": "ArrowRight",
};

/** A shown shortcut as an `aria-keyshortcuts` value: "⌘K" → "Meta+K",
 * "Ctrl+Shift+P" → "Control+Shift+P", "F2" → "F2". */
export function ariaKeyShortcuts(shortcut: string): string {
  const parts: string[] = [];
  for (const raw of shortcut.split("+")) {
    let rest = raw.trim();
    // Peel the mac symbols off the front: "⌘⇧P" → Meta, Shift, P.
    while (rest.length > 1 && /^[⌘⌥⇧⌃]/.test(rest)) {
      parts.push(KEY_NAMES[rest[0]]);
      rest = rest.slice(1);
    }
    if (rest) parts.push(KEY_NAMES[rest] ?? (rest.length === 1 ? rest.toUpperCase() : rest));
  }
  return parts.join("+");
}

/** The name a screen reader says for a row: label, then why it is dimmed
 * (or its detail), then its key — "Rename, F2". */
export function menuItemName(item: MenuItem): string {
  return [item.label, item.disabled ?? item.detail, item.sub, item.shortcut && shownKey(item.shortcut)].filter(Boolean).join(", ");
}

/** The inside of a row (icon column, label, detail, key, chevron): the one
 * row anatomy, shared by Menu, Popover's footer and the Picker. */
export function MenuRowContent({ item, chevron }: { item: MenuItem; chevron?: boolean }) {
  const right = item.disabled ?? item.detail;
  return (
    <>
      <span className="mf-mrow-ic" aria-hidden="true">
        {item.checked ? <Icon name="check" size={14} /> : item.icon ? <Icon name={item.icon} size={14} /> : null}
      </span>
      <span className="mf-mrow-label">
        {item.label}
        {item.sub ? <span className="mf-mrow-sub2">{item.sub}</span> : null}
      </span>
      {right ? <span className="mf-mrow-detail">{right}</span> : null}
      {item.shortcut && !item.submenu ? (
        <kbd className="mf-mrow-key" aria-hidden="true">
          {shownKey(item.shortcut)}
        </kbd>
      ) : null}
      {item.submenu || chevron ? <Icon name="chev-r" size={12} className="mf-mrow-sub" /> : null}
    </>
  );
}

/** The classes a row wears. */
export function menuRowClass(item: MenuItem, active = false): string {
  return (
    "mf-mrow" +
    (item.disabled ? " is-disabled" : "") +
    (item.danger ? " is-danger" : "") +
    (item.checked ? " is-checked" : "") +
    (item.sub ? " has-sub" : "") +
    (active ? " is-active" : "")
  );
}

/** The menu's head: logo or icon, title, muted sub-line. */
export function MenuHeadView({ head }: { head: MenuHead }) {
  return (
    <div className="mf-mhead">
      {head.logo ? (
        <span className="mf-mhead-logo">{head.logo}</span>
      ) : head.icon ? (
        <span className="mf-mhead-logo">
          <Icon name={head.icon} size={16} />
        </span>
      ) : null}
      <span className="mf-mhead-text">
        <span className="mf-mhead-title">{head.title}</span>
        {head.sub ? <span className="mf-mhead-sub">{head.sub}</span> : null}
      </span>
    </div>
  );
}

export type MenuProps = {
  /** The menu's name for a screen reader ("Session", "More"). */
  label: string;
  entries: MenuEntry[];
  /** What it hangs from: the trigger, or a point for a context menu. */
  anchor: Anchor;
  onClose: (reason: CloseReason) => void;
  head?: MenuHead;
  /** Which row has focus when it opens (default first). */
  initialFocus?: InitialFocus;
  side?: Side;
  align?: Align;
  gap?: number;
  /** A fixed width, held between 220 and 340. */
  width?: number;
  id?: string;
  className?: string;
  /** The id of the row whose group, and every group after it, stays at the
   * menu's foot while the rows above scroll (the session menu's Close
   * session…: never below the fold, judge 7 newcomer 4). */
  pinFrom?: string;
};

type SurfaceProps = MenuProps & {
  tree: string;
  level: number;
  closeAll: (r: CloseReason) => void;
  /** A submenu's way back to the row that opened it. */
  onBack?: () => void;
  /** The pointer came onto a submenu: its parent keeps it open. */
  onHover?: () => void;
  offset?: number;
};

/** Space picks a row on keydown; its keyup would then land on the trigger
 * that focus went back to and press it again (reopening the menu). */
function swallowSpaceUp() {
  if (typeof document === "undefined") return;
  const up = (e: KeyboardEvent) => {
    if (e.key !== " ") return;
    e.preventDefault();
    document.removeEventListener("keyup", up, true);
  };
  document.addEventListener("keyup", up, true);
  setTimeout(() => document.removeEventListener("keyup", up, true), 1000);
}

/** Whether a scrolling menu hides rows below the ones in view (its cue
 * shows, judge 7 newcomer 4). */
export function menuHidesBelow(el: Pick<HTMLElement, "scrollTop" | "clientHeight" | "scrollHeight">): boolean {
  return el.scrollTop + el.clientHeight < el.scrollHeight - 2;
}

const SUBMENU_DELAY = 120;
const TYPEAHEAD_RESET = 500;

function MenuSurface(props: SurfaceProps) {
  const { label, entries, anchor, head, tree, level, closeAll, onBack, initialFocus = "first" } = props;
  const sections = arrangeMenu(entries);
  const items = sections.flatMap((s) => s.items);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const rowRefs = useRef<(HTMLDivElement | null)[]>([]);
  const [active, setActive] = useState(-1);
  const [sub, setSub] = useState<{ index: number; focus: InitialFocus } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typed = useRef({ q: "", at: 0 });
  const autoId = useId();
  const id = props.id ?? autoId;

  const { style, placement } = useFloatPosition(anchor, surfaceRef, {
    side: props.side ?? (level ? "right" : "bottom"),
    align: props.align ?? "start",
    gap: props.gap ?? (level ? 2 : 4),
    offset: props.offset,
    // Room in the window, not beside the trigger: it slides to fit whole.
    ...(level ? {} : { slide: true }),
  });

  // The groups from `pinFrom` on stay at the foot; while rows are hidden
  // below the ones in view, a cue says so (judge 7 newcomer 4).
  const pinAt = props.pinFrom ? sections.findIndex((s) => s.items.some((it) => (it.id ?? it.label) === props.pinFrom)) : -1;
  const footRef = useRef<HTMLDivElement>(null);
  const [below, setBelow] = useState(false);
  const lookBelow = useCallback(() => {
    const el = surfaceRef.current;
    if (!el) return;
    setBelow(menuHidesBelow(el));
    // A row reached by the keys scrolls clear of the pinned foot.
    const foot = footRef.current;
    el.style.scrollPaddingBottom = foot ? foot.offsetHeight + "px" : "";
  }, []);
  useIsoLayoutEffect(lookBelow, [placement?.maxHeight, placement?.y, entries.length, lookBelow]);

  const focusRow = useCallback((i: number) => {
    setActive(i);
    const row = rowRefs.current[i];
    row?.focus({ preventScroll: true });
    // The active row stays in view in a menu taller than the window (it
    // scrolls, placement.ts): End lands on the last row, on screen.
    row?.scrollIntoView?.({ block: "nearest" });
  }, []);

  // Focus a row once the menu is placed (a hidden element cannot take focus).
  const placed = placement !== null;
  const focused = useRef(false);
  useIsoLayoutEffect(() => {
    if (!placed || focused.current) return;
    focused.current = true;
    if (initialFocus === "none" || !items.length) {
      if (level === 0) surfaceRef.current?.focus({ preventScroll: true });
      return;
    }
    focusRow(initialFocus === "last" ? items.length - 1 : typeof initialFocus === "number" ? Math.max(0, Math.min(items.length - 1, initialFocus)) : 0);
  }, [placed]);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  const later = (fn: () => void) => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(fn, SUBMENU_DELAY);
  };

  const openSub = (i: number, focus: InitialFocus) => {
    if (timer.current) clearTimeout(timer.current);
    setActive(i);
    setSub({ index: i, focus });
  };

  const activate = (i: number, how: "key" | "mouse") => {
    const item = items[i];
    if (!item || item.disabled) return;
    if (item.submenu) {
      openSub(i, how === "key" ? "first" : "none");
      return;
    }
    if (!item.keepOpen) closeAll("select");
    item.onSelect?.();
  };

  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    // A submenu is portalled elsewhere in the page but its React events
    // still bubble through here: leave them to it.
    if (!surfaceRef.current?.contains(e.target as Node)) return;
    const n = items.length;
    const cur = active < 0 ? -1 : active;
    let handled = true;
    switch (e.key) {
      case "ArrowDown":
        if (n) focusRow((cur + 1) % n);
        break;
      case "ArrowUp":
        if (n) focusRow(cur <= 0 ? n - 1 : cur - 1);
        break;
      case "Home":
      case "PageUp":
        if (n) focusRow(0);
        break;
      case "End":
      case "PageDown":
        if (n) focusRow(n - 1);
        break;
      case "ArrowRight":
        if (cur >= 0 && items[cur].submenu && !items[cur].disabled) openSub(cur, "first");
        break;
      case "ArrowLeft":
        if (level > 0) onBack?.();
        break;
      case "Enter":
      case " ":
        if (e.key === " ") swallowSpaceUp();
        if (cur >= 0) activate(cur, "key");
        break;
      case "Escape":
        if (level > 0) onBack?.();
        else closeAll("escape");
        break;
      case "Tab":
        closeAll("tab");
        break;
      default:
        if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
          const now = Date.now();
          const t = typed.current;
          t.q = now - t.at > TYPEAHEAD_RESET ? e.key : t.q + e.key;
          t.at = now;
          const i = typeAheadIndex(
            items.map((it) => it.label),
            cur,
            t.q,
          );
          if (i >= 0) focusRow(i);
        } else handled = false;
    }
    if (handled) {
      e.preventDefault();
      e.stopPropagation();
    }
  };

  const onRowPointer = (i: number) => (e: ReactPointerEvent) => {
    if (e.pointerType !== "mouse") return;
    if (active !== i) focusRow(i);
    const item = items[i];
    if (item.submenu && !item.disabled) {
      if (sub?.index !== i) later(() => openSub(i, "none"));
      else if (timer.current) clearTimeout(timer.current);
    } else if (sub) later(() => setSub(null));
    else if (timer.current) clearTimeout(timer.current);
  };

  const onRowClick = (i: number) => (e: ReactMouseEvent) => {
    e.preventDefault();
    activate(i, e.detail === 0 ? "key" : "mouse");
  };

  const subItem = sub ? items[sub.index] : undefined;
  let k = 0;
  const groups = sections.map((s, si) => {
    const labelId = s.label ? `${id}-g${si}` : undefined;
    const rows = s.items.map((item) => {
      const i = k++;
      const role = item.checked !== undefined ? "menuitemcheckbox" : "menuitem";
      return (
        <div
          key={item.id ?? item.label}
          ref={(el) => {
            rowRefs.current[i] = el;
          }}
          role={role}
          tabIndex={active === i || (active < 0 && i === 0) ? 0 : -1}
          className={menuRowClass(item, active === i)}
          aria-label={menuItemName(item)}
          title={item.title}
          aria-keyshortcuts={item.shortcut ? ariaKeyShortcuts(shownKey(item.shortcut)) : undefined}
          aria-disabled={item.disabled ? true : undefined}
          aria-checked={item.checked !== undefined ? item.checked : undefined}
          aria-haspopup={item.submenu ? "menu" : undefined}
          aria-expanded={item.submenu ? sub?.index === i : undefined}
          data-danger={item.danger ? "" : undefined}
          onPointerMove={onRowPointer(i)}
          onClick={onRowClick(i)}
        >
          <MenuRowContent item={item} />
        </div>
      );
    });
    const group = (
      <Fragment key={si}>
        {s.sep ? <div role="separator" className="mf-msep" /> : null}
        {s.label ? (
          <>
            <div className={"mf-mlabel" + (s.wrap ? " is-note" : "")} id={labelId} aria-hidden="true">
              {s.label}
            </div>
            <div role="group" aria-labelledby={labelId}>
              {rows}
            </div>
          </>
        ) : (
          rows
        )}
      </Fragment>
    );
    return group;
  });
  const pinned = level === 0 && pinAt > 0;
  const surface = (
    <div
      ref={surfaceRef}
      id={id}
      role="menu"
      aria-label={label}
      tabIndex={-1}
      className={"mf-float mf-menu" + (props.className ? " " + props.className : "")}
      data-side={placement?.side}
      data-level={level}
      {...{ [FLOAT_TREE_ATTR]: tree }}
      style={{ ...style, ...(props.width ? { width: Math.min(340, Math.max(220, props.width)) } : {}) }}
      onKeyDown={onKeyDown}
      onPointerEnter={props.onHover}
      onScroll={level ? undefined : lookBelow}
    >
      {head ? <MenuHeadView head={head} /> : null}
      {pinned ? groups.slice(0, pinAt) : groups}
      {level === 0 && (pinned || below) ? (
        <div ref={footRef} role="none" className={"mf-mfoot" + (pinned ? " is-pinned" : "")}>
          {below ? (
            <div
              className="mf-mmore"
              aria-hidden="true"
              title="More below: scroll, or press ↓"
              onClick={() => surfaceRef.current?.scrollBy({ top: surfaceRef.current.clientHeight * 0.6, behavior: "smooth" })}
            >
              <Icon name="chev-d" size={14} />
            </div>
          ) : null}
          {pinned ? groups.slice(pinAt) : null}
        </div>
      ) : null}
    </div>
  );

  return (
    <>
      {level === 0 ? inLayer(surface) : surface}
      {sub && subItem?.submenu
        ? inLayer(
            <MenuSurface
              key={`${sub.index}:${sub.focus}`}
              label={subItem.label}
              entries={subItem.submenu}
              anchor={{ el: rowRefs.current[sub.index] }}
              onClose={props.onClose}
              tree={tree}
              level={level + 1}
              closeAll={closeAll}
              initialFocus={sub.focus}
              offset={-5}
              onHover={() => {
                if (timer.current) clearTimeout(timer.current);
              }}
              onBack={() => {
                const i = sub.index;
                setSub(null);
                focusRow(i);
              }}
            />,
          )
        : null}
    </>
  );
}

/** The menu. Mount it to open it; it calls `onClose` with why it closed
 * (a row picked, Esc, a press outside, Tab) and the owner unmounts it. */
export function Menu(props: MenuProps) {
  const tree = useTreeId();
  const onClose = props.onClose;
  const closeAll = useCallback((r: CloseReason) => onClose(r), [onClose]);
  useDismiss({ tree, anchor: props.anchor, onOutside: () => closeAll("outside"), onEscape: () => closeAll("escape") });
  return <MenuRoot {...props} tree={tree} closeAll={closeAll} />;
}

function MenuRoot(props: MenuProps & { tree: string; closeAll: (r: CloseReason) => void }) {
  // Focus goes back where it was when the menu opened; anywhere in the tree
  // (the menu or a submenu) counts as "focus still in the menu".
  useReturnFocus((el) => inTree(el, props.tree));
  return <MenuSurface {...props} level={0} />;
}

export type ContextMenuProps = Omit<MenuProps, "anchor" | "side" | "align" | "gap"> & {
  /** The pointer, in window coordinates (`e.clientX`, `e.clientY`). */
  at: { x: number; y: number };
};

/** A Menu that opens at the pointer: down and right of it, flipped up or
 * left near the window's edge. */
export function ContextMenu({ at, ...rest }: ContextMenuProps) {
  return <Menu {...rest} anchor={{ point: at }} side="bottom" align="start" gap={0} />;
}

/** A button that opens a Menu under itself: Enter, Space or a click open it
 * on its first row, ↓ on its first and ↑ on its last. */
export function useMenuTrigger<T extends HTMLElement = HTMLButtonElement>() {
  const ref = useRef<T>(null);
  const [state, setState] = useState<{ open: boolean; focus: InitialFocus }>({ open: false, focus: "first" });
  const id = useId();
  const close = useCallback(() => setState((s) => ({ ...s, open: false })), []);
  const triggerProps = {
    ref,
    "aria-haspopup": "menu" as const,
    "aria-expanded": state.open,
    "aria-controls": state.open ? id : undefined,
    onClick: () => setState((s) => ({ open: !s.open, focus: "first" })),
    onKeyDown: (e: ReactKeyboardEvent<T>) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setState({ open: true, focus: e.key === "ArrowUp" ? "last" : "first" });
      }
    },
  };
  const menuProps = { id, anchor: { ref } as Anchor, initialFocus: state.focus, onClose: close };
  return { open: state.open, close, triggerProps, menuProps };
}

/** Opens a ContextMenu from a right-click, or from the keyboard (Shift+F10
 * or the Menu key) on the focused element, just under it. */
export function useContextMenu<T extends HTMLElement = HTMLElement>() {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const close = useCallback(() => setAt(null), []);
  const targetProps = {
    onContextMenu: (e: ReactMouseEvent<T>) => {
      e.preventDefault();
      if (e.clientX === 0 && e.clientY === 0) {
        const r = e.currentTarget.getBoundingClientRect();
        setAt({ x: r.left + 8, y: r.bottom });
      } else setAt({ x: e.clientX, y: e.clientY });
    },
    onKeyDown: (e: ReactKeyboardEvent<T>) => {
      if ((e.shiftKey && e.key === "F10") || e.key === "ContextMenu") {
        e.preventDefault();
        const r = e.currentTarget.getBoundingClientRect();
        setAt({ x: r.left + 8, y: r.bottom });
      }
    },
  };
  return { at, close, targetProps };
}
