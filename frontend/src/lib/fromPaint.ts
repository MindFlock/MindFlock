/** The answer guard's clock (lib/deckHold `Showing.at`) starts when the
 * question is on the screen, not when React began to draw it. On a busy
 * machine the two were far enough apart that a key 450 ms after a card came
 * up was taken: the 500 ms in which nobody can have read it were partly gone
 * before it showed. */
import { useLayoutEffect, useRef, type MutableRefObject } from "react";
import type { Showing } from "./deckHold";

/** `s` with its clock started at `now`. Pure. */
export function startedAt(s: Showing, now: number): Showing {
  return { ...s, at: now };
}

/** Call after `ref.current = nextShowing(…)` in the render: a question that
 * is new there starts its clock when it is drawn, and again at the frame that
 * paints it. (A hidden tab gets no frame: the first start stands.) */
export function useFromPaint(ref: MutableRefObject<Showing>): void {
  const started = useRef(0);
  useLayoutEffect(() => {
    if (!ref.current.face || ref.current.at === started.current) return;
    const start = () => {
      started.current = Date.now();
      ref.current = startedAt(ref.current, started.current);
    };
    start();
    if (typeof requestAnimationFrame !== "function") return;
    const drawn = started.current;
    requestAnimationFrame(() => {
      if (ref.current.face && ref.current.at === drawn) start();
    });
  });
}
