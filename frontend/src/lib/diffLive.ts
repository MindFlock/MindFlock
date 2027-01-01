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
 * A server that does not have the route (an older device) ends the watch
 * quietly: the row's diff stats still refresh the tab as before. An ask
 * that fails, or a folder that cannot be fingerprinted now, does not: the
 * watch asks again, less and less often (DIFF_LIVE_MAX_MS at most), and the
 * tab says it is not following meanwhile (`onTrouble`). A tab left on an old
 * diff without a word was the fault: one slow answer ended the watch for
 * good. Answered again, it catches up. */

export const DIFF_LIVE_MS = 1200;
/** The longest wait between asks while the stamp cannot be told. */
export const DIFF_LIVE_MAX_MS = 30_000;

export interface DiffWatch {
  /** The stamp now: "" when it cannot be told now; a throw: the ask failed. */
  read(): Promise<string>;
  /** Whether the tab is on screen right now (a hidden one asks nothing). */
  shown(): boolean;
  /** The worktree changed since the last stamp. */
  onChange(): void;
  /** It cannot follow now (true), or follows again (false): once each. */
  onTrouble?(trouble: boolean): void;
  /** A failure that means never (the server has no such route): the watch
   * ends quietly. Any other failure is asked again. */
  final?(err: unknown): boolean;
  every?: number;
}

/** Start watching; returns the stop. The first read is the baseline (the
 * tab has just loaded its diff), every later one that differs is a change.
 * One read at a time: a slow answer delays the next ask, never stacks. */
export function watchDiff(w: DiffWatch): () => void {
  const every = w.every ?? DIFF_LIVE_MS;
  let off = false;
  let last = "";
  let fails = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const again = (ms = every) => {
    if (!off) timer = setTimeout(tick, ms);
  };
  // Not told this time: say so once, and ask again, half as often each time.
  const trouble = () => {
    fails++;
    if (fails === 1) w.onTrouble?.(true);
    again(Math.min(every * 2 ** fails, DIFF_LIVE_MAX_MS));
  };
  const tick = () => {
    if (off) return;
    if (!w.shown()) return again();
    w.read().then(
      (stamp) => {
        if (off) return;
        if (!stamp) return trouble();
        if (fails) {
          fails = 0;
          w.onTrouble?.(false);
          // Never told where the tab stood: what it shows may be old.
          if (!last) w.onChange();
        }
        if (last && stamp !== last) w.onChange();
        last = stamp;
        again();
      },
      (err) => {
        if (off || w.final?.(err)) return;
        trouble();
      }
    );
  };
  tick();
  return () => {
    off = true;
    if (timer !== undefined) clearTimeout(timer);
  };
}
