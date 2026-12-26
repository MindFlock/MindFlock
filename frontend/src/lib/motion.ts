/** Reduce motion: one answer for the app's own switch (Settings › Appearance,
 * `mf_reduce_motion`) and the system setting (`prefers-reduced-motion`).
 *
 * `index.html` sets `.reduce-motion` on `<html>` before first paint when
 * either is on; `installReduceMotion` keeps it in step with the switch and
 * the system setting after that. One rule in `styles/base.css` stills every
 * animation and transition under that class, and every script that moves
 * something (the flock, the weather, the view change, smooth scrolls) asks
 * `motionReduced()`, so the switch does exactly what the system setting does
 * (SPEC §15.1). */

export const REDUCE_MOTION_CLASS = "reduce-motion";
const QUERY = "(prefers-reduced-motion: reduce)";

function systemReduces(): boolean {
  try {
    return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(QUERY).matches;
  } catch {
    return false;
  }
}

/** True when movement must stop: the app's switch or the system setting. */
export function motionReduced(): boolean {
  if (typeof document !== "undefined" && document.documentElement?.classList?.contains(REDUCE_MOTION_CLASS)) return true;
  return systemReduces();
}

/** Set the class from the switch (`on`) and the system setting. */
export function applyReduceMotion(on: boolean): void {
  if (typeof document === "undefined") return;
  document.documentElement.classList.toggle(REDUCE_MOTION_CLASS, on || systemReduces());
}

/** Follow `motionReduced()` while subscribed: the class on `<html>` (the
 * switch) and the system setting. Returns the unsubscribe. */
export function watchMotion(cb: (reduced: boolean) => void): () => void {
  if (typeof document === "undefined") return () => {};
  const fire = () => cb(motionReduced());
  const mo = typeof MutationObserver === "function" ? new MutationObserver(fire) : null;
  mo?.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  let mq: MediaQueryList | null = null;
  try {
    mq = typeof window.matchMedia === "function" ? window.matchMedia(QUERY) : null;
  } catch {
    mq = null;
  }
  mq?.addEventListener?.("change", fire);
  return () => {
    mo?.disconnect();
    mq?.removeEventListener?.("change", fire);
  };
}

/** Wire the class to the store's switch, now and on every change, and to the
 * system setting. `get`/`subscribe` are the store's (kept as arguments so
 * this module stays free of the store). */
export function installReduceMotion(get: () => boolean, subscribe: (fn: () => void) => () => void): () => void {
  let last = get();
  applyReduceMotion(last);
  const offStore = subscribe(() => {
    const on = get();
    if (on !== last) {
      last = on;
      applyReduceMotion(on);
    }
  });
  let mq: MediaQueryList | null = null;
  try {
    mq = typeof window.matchMedia === "function" ? window.matchMedia(QUERY) : null;
  } catch {
    mq = null;
  }
  const onSystem = () => applyReduceMotion(get());
  mq?.addEventListener?.("change", onSystem);
  return () => {
    offStore();
    mq?.removeEventListener?.("change", onSystem);
  };
}
