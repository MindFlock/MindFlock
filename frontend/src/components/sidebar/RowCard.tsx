/** The sidebar row's hover card (SPEC §5.2): after 600 ms over a row (or
 * keyboard focus on it), a card beside the sidebar with the session's state
 * and its remedy, the lines the row no longer prints, and its marks (checks,
 * verdicts, presence, shared branch, red zone, long command, background job,
 * guests, ports…). The row stays two calm lines; the detail is one pause
 * away.
 *
 * The card lives in the row's own DOM (hidden while closed) and is placed
 * with `position: fixed` beside the sidebar, so the chips inside keep their
 * refs and the menus they open hang from them. Moving the pointer from the
 * row onto the card keeps it open; leaving both closes it after a short
 * grace. A touch never opens it. */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type FocusEvent, type PointerEvent, type RefObject } from "react";

/** How long the pointer rests on a row before its card opens. */
export const ROW_CARD_DELAY = 600;
/** How long the card waits, once the pointer left row and card, to close:
 * enough to cross the gap between them. */
export const ROW_CARD_GRACE = 160;
/** The gap between the sidebar's edge and the card. */
const GAP = 8;
const EDGE = 8;

/** Where the card goes: just right of the sidebar (else of the row), its top
 * at the row's, kept inside the window. Pure, for the tests. */
export function rowCardPlace(
  row: { left: number; right: number; top: number },
  sidebarRight: number | null,
  card: { width: number; height: number },
  vp: { width: number; height: number },
): { left: number; top: number } {
  let left = (sidebarRight ?? row.right) + GAP;
  // No room on the right (a narrow window's drawer): over the row instead.
  if (left + card.width > vp.width - EDGE) left = Math.max(EDGE, Math.min(row.left, vp.width - EDGE - card.width));
  const top = Math.max(EDGE, Math.min(row.top, vp.height - EDGE - card.height));
  return { left: Math.round(left), top: Math.round(top) };
}

export function useRowCard(rowRef: RefObject<HTMLElement | null>) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const overCard = useRef(false);
  const overRow = useRef(false);
  const cardEl = useRef<HTMLDivElement | null>(null);

  const clear = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };
  const close = useCallback(() => {
    clear();
    setOpen(false);
    setPos(null);
  }, []);
  const openSoon = () => {
    clear();
    timer.current = setTimeout(() => setOpen(true), ROW_CARD_DELAY);
  };
  const closeSoon = () => {
    clear();
    timer.current = setTimeout(() => {
      if (!overCard.current && !overRow.current) {
        setOpen(false);
        setPos(null);
      }
    }, ROW_CARD_GRACE);
  };

  useEffect(() => () => clear(), []);

  // Placed once it is drawn (its height is known then).
  useLayoutEffect(() => {
    if (!open) return;
    const row = rowRef.current;
    const el = cardEl.current;
    if (!row || !el) return;
    const r = row.getBoundingClientRect();
    const side = row.closest("#sidebar")?.getBoundingClientRect().right ?? null;
    setPos(rowCardPlace(r, side, { width: el.offsetWidth, height: el.offsetHeight }, { width: window.innerWidth, height: window.innerHeight }));
  }, [open, rowRef]);

  // Esc, a scroll of the list, or the window losing focus closes it.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    const onScroll = (e: Event) => {
      if (cardEl.current && e.target instanceof Node && cardEl.current.contains(e.target)) return;
      // Only a scroll that moves the row (the list, the page): a terminal
      // printing beside the sidebar scrolls all the time.
      const row = rowRef.current;
      if (row && e.target instanceof Node && e.target !== document && !e.target.contains(row)) return;
      close();
    };
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("blur", close);
    return () => {
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("blur", close);
    };
  }, [open, close, rowRef]);

  const style: CSSProperties = pos ? { left: pos.left, top: pos.top } : { left: 0, top: 0, visibility: "hidden" };

  /** Open it at once (a click or a tap on a row that has no session to
   * open: its card is all there is). */
  const openNow = useCallback(() => {
    clear();
    setOpen(true);
  }, []);

  return {
    open,
    style,
    close,
    openNow,
    rowProps: {
      onPointerEnter: (e: PointerEvent) => {
        overRow.current = true;
        if (e.pointerType === "touch") return;
        if (open) clear();
        else openSoon();
      },
      onPointerLeave: () => {
        overRow.current = false;
        closeSoon();
      },
      // A press on the row is the row's: the card steps away.
      onPointerDown: (e: PointerEvent) => {
        if (cardEl.current?.contains(e.target as Node)) return;
        close();
      },
    },
    cardProps: {
      ref: (el: HTMLDivElement | null) => {
        cardEl.current = el;
      },
      onPointerEnter: () => {
        overCard.current = true;
        clear();
      },
      onPointerLeave: () => {
        overCard.current = false;
        closeSoon();
      },
    },
    /** Keyboard focus on the row itself opens it after the same pause. */
    onRowFocus: (e: FocusEvent<HTMLElement>) => {
      if (e.target !== e.currentTarget) return;
      if ((e.target as Element).matches?.(":focus-visible")) openSoon();
    },
    onRowBlur: (e: FocusEvent<HTMLElement>) => {
      if (e.currentTarget.contains(e.relatedTarget as Node | null)) return;
      if (!overRow.current && !overCard.current) close();
    },
  };
}
