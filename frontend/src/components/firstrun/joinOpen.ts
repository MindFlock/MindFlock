/** Join your flock on a new install: Home's first-start line ("MindFlock is
 * already on mac-mini. · Join it", ./StartLine) asks for it, and
 * ./FirstRunGate opens the card straight on the code (./JoinFlock). The card
 * opens for nothing else. */

import { useSyncExternalStore } from "react";

let asked = false;
const subs = new Set<() => void>();

function set(on: boolean): void {
  if (asked === on) return;
  asked = on;
  subs.forEach((f) => f());
}

/** Open Join your flock. */
export function openJoinFlock(): void {
  set(true);
}

/** Close it (Back, or joined). */
export function closeJoinFlock(): void {
  set(false);
}

/** Whether Join your flock was asked for and is still open. */
export function useJoinAsked(): boolean {
  return useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => void subs.delete(f);
    },
    () => asked
  );
}
