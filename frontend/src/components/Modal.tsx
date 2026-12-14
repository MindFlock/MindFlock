/** The one modal shell. Every dialog used to hand-roll the same three things —
 * a `.modal` backdrop, a dismiss-on-backdrop handler and its own Escape
 * keydown listener — and each copy drifted: some closed on a backdrop CLICK
 * (so a text selection that started in the form and overshot the card threw
 * the dialog away), some stacked Escape listeners so one press closed two
 * dialogs, some took the keyboard from the terminal and some didn't.
 *
 * What it does:
 *  - Renders `<div className="modal …">` (the class lib/keymap.ts's
 *    OVERLAY_SELECTOR keys on, so Ctrl+W / Delete stay guarded while it is up)
 *    with whatever id/role/aria the dialog passes.
 *  - Backdrop: dismisses on a MOUSEDOWN that started on the backdrop itself,
 *    never on click — a press inside the card whose release lands outside is a
 *    selection, not a dismissal (CommitDialog learned this first).
 *  - Escape: closes the TOPMOST open modal only (a module-level stack, so a
 *    sign-in window over Settings closes the window, not both). `onEscape`
 *    runs first and returns true when it handled the key itself (closed a
 *    dropdown, cancelled an inline edit). A key some inner handler already
 *    claimed (defaultPrevented) is left alone. `escapeCapture` listens in the
 *    window capture phase and stops propagation (otherwise: window, bubble) — for overlays that sit on top
 *    of a dialog that still owns its own listener.
 *  - Focus: on open, if the dialog didn't focus something inside itself, the
 *    shell takes focus (so keys stop going to the terminal behind it); on
 *    close, focus goes back to where it was unless something else took it.
 *    `keepFocus` opts out (a reminder that pops up on its own must not take
 *    the keys from someone typing to an agent): the shell leaves focus where
 *    it is, and answers Escape only while focus is inside it. Until then
 *    Escape goes to the modal under it, as if this one weren't stacked.
 *  - Announces itself (`MODAL_OPEN_EVENT`) on open: in a phone-narrow window
 *    the sidebar is a drawer drawn OVER the page (z-index 60), and a dialog
 *    opened from it (the Setup chip, Shortcuts, a row's Rename) opened under
 *    it, unclickable. The sidebar closes its drawer on this event.
 *
 * Electron has no window.prompt/alert/confirm — dialogs are DOM, always. */

import { useEffect, useRef, type HTMLAttributes, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { NEED_YOU_COUNT_CLASS } from "../lib/stateWords";

export interface ModalProps extends Omit<HTMLAttributes<HTMLDivElement>, "onMouseDown" | "onClick"> {
  /** Dismiss — the backdrop press and Escape both call it. */
  onClose(): void;
  /** Runs before Escape closes; return true to keep the modal open (the key
   * was spent on something inside it). */
  onEscape?(e: KeyboardEvent): boolean | void;
  /** Default true. */
  closeOnBackdrop?: boolean;
  /** Default true. False leaves Escape entirely to the dialog. */
  closeOnEscape?: boolean;
  /** Listen for Escape in the window capture phase and stop it there. */
  escapeCapture?: boolean;
  /** Render into document.body instead of in place. */
  portal?: boolean;
  /** Default false. True: don't take focus on open, and answer Escape only
   * once focus is inside (see the header). */
  keepFocus?: boolean;
  children?: ReactNode;
}

/** A stack entry. `passive()` true = skip it for Escape right now (a
 * `keepFocus` modal the person hasn't clicked into). */
type ModalToken = { passive?: () => boolean };

/** Open modals, oldest first — only the last one answers Escape. */
const stack: ModalToken[] = [];

/** Fired on window when any modal opens (see the header: the narrow
 * sidebar drawer closes on it, so a dialog is never drawn under it). */
export const MODAL_OPEN_EVENT = "mf:modal-open";

/** The backdrop's press handler: only a mousedown whose target IS the
 * backdrop counts (a press bubbling up from the card never does). */
export function backdropPress(onClose: () => void) {
  return (e: MouseEvent<HTMLDivElement>) => {
    if (e.target === e.currentTarget) onClose();
  };
}

/** The Escape decision, exported for the test: true when this modal took the
 * key (and closed, unless onEscape spent it). */
export function modalEscape(
  token: object,
  e: KeyboardEvent,
  p: Pick<ModalProps, "onClose" | "onEscape" | "closeOnEscape" | "escapeCapture">
): boolean {
  if (e.key !== "Escape" || e.defaultPrevented) return false;
  let top = stack.length - 1;
  while (top >= 0 && stack[top].passive?.()) top--;
  if (stack[top] !== token) return false;
  const spent = p.onEscape?.(e) === true;
  if (!spent && p.closeOnEscape === false) return false;
  e.preventDefault();
  if (p.escapeCapture) e.stopPropagation();
  if (!spent) p.onClose();
  return true;
}

/** Push/pop helpers so the test can drive the stack without a DOM. */
export function pushModal(token: ModalToken): () => void {
  stack.push(token);
  return () => {
    const i = stack.lastIndexOf(token);
    if (i >= 0) stack.splice(i, 1);
  };
}

export function Modal({
  onClose,
  onEscape,
  closeOnBackdrop = true,
  closeOnEscape = true,
  escapeCapture = false,
  portal = false,
  keepFocus = false,
  className,
  children,
  ...rest
}: ModalProps) {
  const ref = useRef<HTMLDivElement | null>(null);
  // Latest props for the one long-lived listener.
  const props = useRef({ onClose, onEscape, closeOnEscape, escapeCapture });
  props.current = { onClose, onEscape, closeOnEscape, escapeCapture };

  useEffect(() => {
    const token: ModalToken = keepFocus
      ? { passive: () => !(ref.current && ref.current.contains(document.activeElement)) }
      : {};
    const pop = pushModal(token);
    window.dispatchEvent(new CustomEvent(MODAL_OPEN_EVENT));
    const onKey = (e: KeyboardEvent) => {
      modalEscape(token, e, props.current);
    };
    // Bubble phase on window by default — the last stop, so a popover's own
    // document-level Escape (or a React handler) can claim the key first.
    window.addEventListener("keydown", onKey, escapeCapture);

    // Focus: take it only when the dialog's own autoFocus didn't land inside.
    // Dialogs that focus an input from a setTimeout run after this and win.
    const node = ref.current;
    const prev = document.activeElement as HTMLElement | null;
    if (node && !keepFocus && !node.contains(prev)) node.focus({ preventScroll: true });

    return () => {
      window.removeEventListener("keydown", onKey, escapeCapture);
      pop();
      // Hand focus back only if nothing else claimed it on the way out (a
      // removed focused node leaves activeElement on <body>).
      const now = document.activeElement;
      const orphaned = !now || now === document.body || (node ? node.contains(now) : false);
      if (orphaned && prev && prev !== document.body && prev.isConnected) {
        prev.focus({ preventScroll: true });
      }
    };
    // Mount-scoped by design: the listener reads the latest props through ref.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const shell = (
    <div
      {...rest}
      ref={ref}
      tabIndex={-1}
      className={className ? "modal " + className : "modal"}
      onMouseDown={closeOnBackdrop ? backdropPress(onClose) : undefined}
    >
      {children}
    </div>
  );
  return portal ? createPortal(shell, document.body) : shell;
}

// --- The one dialog frame --------------------------------------------------
//
// Settings, Intake, New, To-do and the Shared files drawer each drew their own
// head: a subtitle cut off at the head's width here, five buttons used as
// tabs there, an "✕" instead of Close in the drawer. One frame now:
//
//   title · ? · (short counts) · ─ spacer ─ · primary action · Close
//
// and, under it, the dialog's tabs when it has views (Intake, To-do —
// DialogTabs); Settings keeps its left nav (it has twenty screens). The "?"
// is the dialog's tour (onboarding/TourButton) or its help text (HelpTip,
// InfoTip.tsx) — never a subtitle line. The top edge is the shell's
// (`.modal.top-dialog`, Modal.css); each card keeps the width its content
// wants.

export interface DialogHeadProps {
  title: ReactNode;
  /** The h2's id (the card's aria-labelledby). */
  titleId?: string;
  /** The "?": a `<TourButton tour=… />` or a `<HelpTip>…</HelpTip>`. */
  help?: ReactNode;
  /** A few words right after the "?" (To-do's counts). Never a sentence:
   * a sentence goes in the "?". */
  meta?: ReactNode;
  /** The primary action(s), right-aligned before Close. */
  actions?: ReactNode;
  /** Close. Omitted: no Close (a host that closes the dialog itself). */
  onClose?: () => void;
  closeId?: string;
  /** Close's accessible name, when "Close" alone is ambiguous. */
  closeLabel?: string;
  className?: string;
  id?: string;
}

export function DialogHead({ title, titleId, help, meta, actions, onClose, closeId, closeLabel, className, id }: DialogHeadProps) {
  return (
    <div className={"ws-head dlg-head" + (className ? " " + className : "")} id={id}>
      {title != null && title !== "" && <h2 id={titleId}>{title}</h2>}
      {help}
      {meta}
      <span className="dlg-head-sp" aria-hidden="true" />
      {actions}
      {onClose && (
        <button type="button" id={closeId} className="dlg-close" title="Close (Esc)" aria-label={closeLabel} onClick={onClose}>
          Close
        </button>
      )}
    </div>
  );
}

export interface DialogTab {
  key: string;
  label: ReactNode;
  /** A count beside the label (0 or absent: none). */
  count?: number;
  /** The count's tone: "attention" (something needs you — common.md's
   * yellow), "failed" (red), default the accent. */
  tone?: "attention" | "failed";
  /** The tab button's own id (default `${idPrefix}-tab-${key}`). */
  id?: string;
  /** The panel it shows (aria-controls). */
  controls?: string;
  title?: string;
  disabled?: boolean;
}

/** Which tab a key press moves to: ←/→ wrap, Home/End, -1 for any other
 * key. Exported for the test. */
export function tabKeyTarget(key: string, at: number, n: number): number {
  if (n <= 0) return -1;
  if (key === "ArrowRight") return (at + 1) % n;
  if (key === "ArrowLeft") return (at - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return -1;
}

/** A dialog's views, as tabs under its title (Intake's look): one tab stop,
 * the arrows move between them. */
export function DialogTabs({
  tabs,
  value,
  onChange,
  label,
  idPrefix,
  id,
}: {
  tabs: readonly DialogTab[];
  value: string;
  onChange(key: string): void;
  /** The tablist's accessible name. */
  label: string;
  idPrefix: string;
  id?: string;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const live = tabs.filter((t) => !t.disabled);
  const onKey = (e: ReactKeyboardEvent<HTMLButtonElement>, key: string) => {
    const to = tabKeyTarget(e.key, live.findIndex((t) => t.key === key), live.length);
    if (to < 0) return;
    e.preventDefault();
    onChange(live[to].key);
    refs.current[live[to].key]?.focus();
  };
  return (
    <div className="dlg-tabs" role="tablist" aria-label={label} id={id}>
      {tabs.map((t) => {
        const on = t.key === value;
        return (
          <button
            key={t.key}
            ref={(el) => {
              refs.current[t.key] = el;
            }}
            type="button"
            role="tab"
            id={t.id || idPrefix + "-tab-" + t.key}
            aria-selected={on}
            aria-controls={t.controls}
            tabIndex={on ? 0 : -1}
            disabled={t.disabled}
            title={t.title}
            className={"dlg-tab" + (on ? " active" : "")}
            data-tab={t.key}
            onClick={() => onChange(t.key)}
            onKeyDown={(e) => onKey(e, t.key)}
          >
            {t.label}
            {!!t.count && t.count > 0 && (
              <span className={"dlg-tab-count" + (t.tone ? " tone-" + t.tone : "") + (t.tone === "attention" ? " " + NEED_YOU_COUNT_CLASS : "")}>
                {t.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
