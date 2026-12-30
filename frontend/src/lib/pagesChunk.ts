/** The chunk of pages that load on first open (../lazyPages.ts: Settings,
 * the Canvas, the Code map, the first run, SPEC §16): fetched once, by the
 * first door that needs it or a moment before, then drawn at once.
 *
 * Not React.lazy and <Suspense>: React holds a boundary's content back for
 * up to 300 ms after its fallback showed, so every first open cost a third
 * of a second even with the code already at hand (T-122 measured 332 ms for
 * Settings and 340 ms for the Canvas; docs/qa/1.0-performance.md). A door
 * draws nothing until the chunk is in (about 70 ms here), then the page
 * itself; once it is in, every door draws its page in the same frame.
 *
 * Warming: the pointer or the keyboard reaching a door starts the fetch, so
 * the click that follows finds the chunk there. Nothing is fetched before
 * that: the first screen stays light, and a window that never opens these
 * pages never pays for them. */

import { useEffect, useState } from "react";

export type PagesChunk = typeof import("../lazyPages");

let chunk: PagesChunk | null = null;
let loading: Promise<PagesChunk> | null = null;

/** The chunk, fetched once; a failed fetch (the server restarting) is tried
 * again by the next caller. */
export function loadPages(): Promise<PagesChunk> {
  if (chunk) return Promise.resolve(chunk);
  if (!loading) {
    loading = import("../lazyPages").then(
      (m) => (chunk = m),
      (err: unknown) => {
        loading = null;
        throw err;
      }
    );
  }
  return loading;
}

/** How long a door waits before asking again after a failed fetch. */
const RETRY_MS = 3000;

/** The chunk for a door that wants it now (null until it is in). */
export function usePagesChunk(wanted: boolean): PagesChunk | null {
  const [got, setGot] = useState<PagesChunk | null>(chunk);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!wanted || got) return;
    let live = true;
    let retry: ReturnType<typeof setTimeout> | undefined;
    loadPages().then(
      (m) => {
        if (live) setGot(m);
      },
      () => {
        if (live) retry = setTimeout(() => setTries((n) => n + 1), RETRY_MS);
      }
    );
    return () => {
      live = false;
      if (retry !== undefined) clearTimeout(retry);
    };
  }, [wanted, got, tries]);
  return got ?? chunk;
}

/** The doors: the top bar's Settings, the lower bar's Routes and Projects'
 * Numbers, the Routes
 * page's tabs (Canvas), a pane's Code map tab. */
const DOORS = '#settings-btn, #view-routes-btn, #lb-projects-numbers, .rp-tab, .tile-tab[data-tab="map"], .home-row';

/** How long after the page settles the chunk is fetched anyway: Home is in
 * it, and Home may be the first pane, so it is ready before the first press
 * while the first screen still loads app.js alone. */
const IDLE_WARM_MS = 2000;

/** One listener for the whole page; returns its removal. */
export function installPageWarming(): () => void {
  const near = (e: Event) => {
    if (chunk || loading) return;
    const t = e.target as Element | null;
    if (t && typeof t.closest === "function" && t.closest(DOORS)) void loadPages().catch(() => {});
  };
  document.addEventListener("pointerover", near, { passive: true });
  document.addEventListener("focusin", near);
  const idle = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number; cancelIdleCallback?: (id: number) => void };
  const warm = () => void loadPages().catch(() => {});
  let idleId: number | undefined;
  const t = setTimeout(() => {
    if (idle.requestIdleCallback) idleId = idle.requestIdleCallback(warm, { timeout: IDLE_WARM_MS });
    else warm();
  }, IDLE_WARM_MS);
  return () => {
    clearTimeout(t);
    if (idleId !== undefined) idle.cancelIdleCallback?.(idleId);
    document.removeEventListener("pointerover", near);
    document.removeEventListener("focusin", near);
  };
}
