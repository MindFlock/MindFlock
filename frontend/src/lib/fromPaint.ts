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

/** A plain clock for a block that keys its question by a string (the answer
 * block): `drawn(key)` in the layout effect starts it for a question that is
 * new there, `painted(key)` at the frame that shows it starts it again —
 * only for that same draw. Pure (times are passed in). */
export class PaintClock {
  at: number;
  private key: string | null = null;
  private drawnAt = 0;

  constructor(now: number) {
    this.at = now;
  }

  drawn(key: string, now: number): void {
    if (key === this.key) return;
    this.key = key;
    this.drawnAt = now;
    this.at = now;
  }

  painted(key: string, now: number): void {
    if (key !== this.key || this.at !== this.drawnAt) return;
    this.at = now;
  }
}

/** The guard's clock for `key` (what the block shows: its prompt, its step),
 * started when that is drawn and again when it is painted. `.current` is the
 * time to pass to `guarded`; a block may set it itself (a changed prompt). */
export function usePaintClock(key: string): { current: number } {
  const clock = useRef<PaintClock | null>(null);
  if (!clock.current) clock.current = new PaintClock(Date.now());
  const c = clock.current;
  useLayoutEffect(() => {
    c.drawn(key, Date.now());
    if (typeof requestAnimationFrame !== "function") return;
    requestAnimationFrame(() => c.painted(key, Date.now()));
  });
  return useRef({
    get current() {
      return c.at;
    },
    set current(v: number) {
      c.at = v;
    },
  }).current;
}

/** The key on the screen, and since when: set two frames after `key` was
 * drawn, so it is painted by then. A press is aimed at this card (lib/
 * deckHold `aimedAt`), never at one that came while the key went down. */
export function usePaintedKey(key: string): { readonly current: { key: string; at: number } } {
  const ref = useRef({ key: "", at: 0 });
  useLayoutEffect(() => {
    let b = 0;
    const a = requestAnimationFrame(() => {
      b = requestAnimationFrame(() => {
        ref.current = { key, at: Date.now() };
      });
    });
    return () => {
      cancelAnimationFrame(a);
      cancelAnimationFrame(b);
    };
  }, [key]);
  return ref;
}
