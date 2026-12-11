/** The rail's "Needs you first" order, live: runs lib/railSort's calm step on
 * every Sidebar render and wakes itself when a settle window closes or a
 * grace ends. Manual mode hands the keys straight back. */

import { useEffect, useRef, useState } from "react";
import { railSortStep, type RailClass, type RailSortMode, type RailSortState } from "../../lib/railSort";

export function useRailSort(opts: {
  mode: RailSortMode;
  keys: readonly string[];
  parentOf: (key: string) => string | undefined;
  classOf: (key: string) => RailClass;
  frozen: boolean;
}): readonly string[] {
  const state = useRef<RailSortState | null>(null);
  const last = useRef<readonly string[]>(opts.keys);
  const [, wake] = useState(0);
  // The step is idempotent for one `now` (a second run sees the classes it
  // already applied), so a render React repeats or drops does no harm.
  const step = railSortStep(state.current, { ...opts, now: Date.now() });
  state.current = step.state;
  const at = step.wakeAt;
  useEffect(() => {
    if (at === null) return;
    const t = setTimeout(() => wake((n) => n + 1), Math.max(0, at - Date.now()) + 25);
    return () => clearTimeout(t);
  }, [at]);
  // Same rows in the same order: the same array, so nothing downstream redraws.
  const prev = last.current;
  if (prev.length !== step.keys.length || prev.some((k, i) => k !== step.keys[i])) last.current = step.keys;
  return last.current;
}
