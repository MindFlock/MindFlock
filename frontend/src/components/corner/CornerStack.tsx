/** The one corner stack (lib/cornerStack; first-time judge, finding 7): the
 * warnings (connection, memory, a long command), the toasts and the welcome
 * card in one column at the bottom right, nearest the corner first, at most
 * one showing (the corner card counts; an Undo always gets a place), never
 * over a card, its Not now line,
 * Routes' row buttons or a dialog (the stack sits under the dialog layer).
 *
 * Each panel decides by itself whether it has something to say; its slot
 * here sees that it drew something, the plan says whether it may show, and
 * one that may not waits: out of the column, unseen, and a toast's timer
 * held (`useCornerShown`). Placed again before each paint when anything on
 * the page changes, on every frame while something moves (a card sliding in
 * is measured where it is, not where it ends), and every 250 ms. */

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { CORNER_KEEP_CLEAR, CORNER_ORDER, cornerPlan, type CornerSlotId, type CornerWant } from "../../lib/cornerStack";
import "./CornerStack.css";

/** Whether this slot's panel is on screen (false: it waits). */
const ShownCtx = createContext(true);
export function useCornerShown(): boolean {
  return useContext(ShownCtx);
}

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** How often the stack looks again while a panel wants room (a scroll or a
 * transition no DOM change shows). */
const LOOK_MS = 250;

/** How long after an animation or a transition starts the stack looks on
 * every frame: longer than any the app draws a card with. */
const MOVING_MS = 500;

function px(v: string): number {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : 0;
}

export function CornerStack({ slots }: { slots: Partial<Record<CornerSlotId, ReactNode>> }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [shown, setShown] = useState<readonly CornerSlotId[]>([]);
  const [bottom, setBottom] = useState<number | null>(null);
  const shownKey = useRef("");

  useBeforePaint(() => {
    const host = ref.current;
    if (!host || typeof window === "undefined") return;
    let frame = 0;
    let movingUntil = 0;
    const place = () => {
      const els = Array.from(host.querySelectorAll<HTMLElement>(":scope > [data-slot]"));
      const wants: CornerWant[] = els.map((el) => {
        const panel = el.firstElementChild as HTMLElement | null;
        // A slot whose panel drew nothing, or only an empty box (the toast
        // stack with no toast), wants no room.
        const h = panel && panel.childElementCount + (panel.textContent || "").trim().length > 0 ? el.offsetHeight : 0;
        // A toast with an Undo always gets a place (lib/cornerStack), and so
        // does an answer's own toast (ui/Toast isAnswerToast): the person
        // just pressed it, and it no longer waits its way into the bell.
        const undo = !!panel?.querySelector('.ui-toast.has-action, .ui-toast[data-toast-id^="answer:"]');
        return { id: el.dataset.slot as CornerSlotId, h, w: el.offsetWidth, undo };
      });
      const css = getComputedStyle(host);
      const keep = Array.from(document.querySelectorAll<HTMLElement>(CORNER_KEEP_CLEAR))
        .filter((el) => !host.contains(el))
        .map((el) => el.getBoundingClientRect());
      const taken = document.querySelector(".corner-card") ? 1 : 0;
      const plan = cornerPlan(wants, keep, {
        vw: window.innerWidth,
        vh: window.innerHeight,
        right: px(css.right),
        base: px(css.getPropertyValue("--corner-base")) || 48,
        gap: px(css.rowGap) || 8,
        taken,
      });
      const key = plan.shown.join(",");
      if (key !== shownKey.current) {
        shownKey.current = key;
        setShown(plan.shown);
      }
      setBottom(plan.shown.length ? plan.bottom : null);
    };
    // Drawn in the same frame it was measured in: left to React, the move
    // came a paint later, over a card that had just grown.
    const onFrame = () => {
      frame = 0;
      flushSync(place);
      if (performance.now() < movingUntil) soon();
    };
    const soon = () => {
      if (!frame) frame = requestAnimationFrame(onFrame);
    };
    const moves = (ev: Event) => {
      // Not the stack's own (a toast's timer line).
      if (ev.target instanceof Node && host.contains(ev.target)) return;
      movingUntil = performance.now() + MOVING_MS;
      soon();
    };
    place();
    // A card or a panel of the stack came, went or changed: placed at once
    // (one card replaces another under a standing toast on J). Anything else
    // (a terminal's lines) waits for the frame.
    const about = (n: Node): boolean => n instanceof Element && (n.matches(CORNER_KEEP_CLEAR) || !!n.querySelector(CORNER_KEEP_CLEAR));
    // A change inside a card counts as the card's: a plan's text that loads
    // pushes the card's Yes down, under a standing toast.
    const inCard = (n: Node): boolean => !!(n instanceof Element ? n : n.parentElement)?.closest(CORNER_KEEP_CLEAR);
    const seen = new MutationObserver((records) => {
      const now =
        shownKey.current !== "" &&
        records.some((m) => host.contains(m.target) || inCard(m.target) || [...m.addedNodes].some(about));
      if (now) flushSync(place);
      soon();
    });
    // Not "style": the stack's own move must not wake it again.
    seen.observe(document.body, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden", "data-size", "data-place", "data-open"] });
    const iv = window.setInterval(soon, LOOK_MS);
    window.addEventListener("resize", soon);
    window.addEventListener("scroll", soon, true);
    document.addEventListener("animationstart", moves, true);
    document.addEventListener("transitionrun", moves, true);
    return () => {
      if (frame) cancelAnimationFrame(frame);
      seen.disconnect();
      window.clearInterval(iv);
      window.removeEventListener("resize", soon);
      window.removeEventListener("scroll", soon, true);
      document.removeEventListener("animationstart", moves, true);
      document.removeEventListener("transitionrun", moves, true);
    };
  }, []);

  return (
    <div ref={ref} id="corner-stack" className="corner-stack" style={bottom !== null ? { bottom: bottom + "px" } : undefined}>
      {CORNER_ORDER.filter((id) => slots[id] !== undefined).map((id) => {
        const on = shown.includes(id);
        return (
          <div key={id} className="corner-slot" data-slot={id} data-waiting={on ? undefined : "true"} aria-hidden={on ? undefined : true}>
            <ShownCtx.Provider value={on}>{slots[id]}</ShownCtx.Provider>
          </div>
        );
      })}
    </div>
  );
}
