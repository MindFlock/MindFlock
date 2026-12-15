/** Whether the rail is narrow (lib/rowMarks railNarrow): each row says, as
 * it measures, whether keeping the ⋮ ✕ room would push its state chip under
 * its name; the rail is narrow while any row says so. Rows subscribe, so the
 * whole rail switches together and its chips stay in one column. */

import { railNarrow } from "../../lib/rowMarks";

const drops = new Map<string, boolean>();
const listeners = new Set<() => void>();
let narrow = false;

function settle() {
  const next = railNarrow(drops.values());
  if (next === narrow) return;
  narrow = next;
  for (const l of listeners) l();
}

/** A row's answer, from its latest measure. */
export function noteRowFit(key: string, drop: boolean): void {
  if (drops.get(key) === drop) return;
  drops.set(key, drop);
  settle();
}

/** A row left the rail. */
export function forgetRowFit(key: string): void {
  if (!drops.delete(key)) return;
  settle();
}

export function isRailNarrow(): boolean {
  return narrow;
}

export function subscribeRailFit(cb: () => void): () => void {
  listeners.add(cb);
  return () => listeners.delete(cb);
}
