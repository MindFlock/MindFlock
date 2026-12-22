/** An open Diff tab follows the worktree itself.
 *
 * The tab used to refresh only when the session row's diff stats moved, and
 * the server recomputes those every 10 s on a 4 s tick: an agent's edit took
 * 2 to 15 s to show. While a Diff tab is open AND on screen it now asks
 * `GET /api/instances/{title}/diff-stamp` every `DIFF_LIVE_MS`: a fingerprint
 * of what the diff depends on (HEAD, the fork point, the changed paths and
 * their mtime and size; two quick git reads, no diff). When it moves, the
 * tab loads the diff again. No Diff tab open, a hidden window or a hidden
 * pane: no request at all.
 *
 * A server that does not have the route (an older device), or one that
 * cannot fingerprint the folder, ends the watch quietly: the row's diff
 * stats still refresh the tab as before. */

export const DIFF_LIVE_MS = 1200;

export interface DiffWatch {
  /** The stamp now: "" when it cannot be told; a throw ends the watch. */
  read(): Promise<string>;
  /** Whether the tab is on screen right now (a hidden one asks nothing). */
  shown(): boolean;
  /** The worktree changed since the last stamp. */
  onChange(): void;
  every?: number;
}

/** Start watching; returns the stop. The first read is the baseline (the
 * tab has just loaded its diff), every later one that differs is a change.
 * One read at a time: a slow answer delays the next ask, never stacks. */
export function watchDiff(w: DiffWatch): () => void {
  const every = w.every ?? DIFF_LIVE_MS;
  let off = false;
  let last = "";
  let timer: ReturnType<typeof setTimeout> | undefined;
  const again = () => {
    if (!off) timer = setTimeout(tick, every);
  };
  const tick = () => {
    if (off) return;
    if (!w.shown()) return again();
    w.read().then(
      (stamp) => {
        if (off) return;
        // No stamp: the server cannot fingerprint this folder. The row's
        // stats drive the tab; asking again would cost and learn nothing.
        if (!stamp) return;
        if (last && stamp !== last) w.onChange();
        last = stamp;
        again();
      },
      () => {
        // No such route there, or it is unreachable: the watch ends.
      }
    );
  };
  tick();
  return () => {
    off = true;
    if (timer !== undefined) clearTimeout(timer);
  };
}
