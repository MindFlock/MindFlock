/** "I am going there" (docs/qa/1.0-leaving-and-returning.md, rule 1): the
 * person went somewhere on purpose — a tab of the top or lower bar (the one
 * already on screen too), a session or window row, a link or notification
 * that opens a page or a session, a key that does the same, the back
 * button. What was open over the place they left gets out of the way, so
 * what they clicked is what they see.
 *
 * The doors say it (lib/viewMode's tabs, lib/sessionActions' selectSession
 * and selectWindow, the store's Needs you / Canvas / Incoming / Settings
 * doors, lib/surfaceHash's Back); whatever opens over a place listens
 * (components/home/homeOpen: Home open large). A door that is not the
 * person's pick (following a guest's focus) does not say it, and neither
 * does the grid re-focusing a row by itself: nothing closes on its own. */

const subs = new Set<() => void>();

/** This move leaves Home's address (#home): until it is done, the place it
 * goes to takes a history entry of its own instead of replacing Home's
 * (lib/surfaceHash), so Back returns to Home. */
let fromHome = false;
export function leftHome(): boolean {
  return fromHome;
}

/** A person went elsewhere on purpose: tell whatever is open over the place. */
export function wentElsewhere(): void {
  if (typeof location !== "undefined" && location.hash === "#home" && !fromHome) {
    fromHome = true;
    queueMicrotask(() => (fromHome = false));
  }
  for (const f of [...subs]) f();
}

/** Listen for it; returns the removal. */
export function onWentElsewhere(f: () => void): () => void {
  subs.add(f);
  return () => void subs.delete(f);
}
