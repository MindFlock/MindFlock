/** A session on another computer that did not answer its last ask (judge 8
 * daily, finding 4). Its row (core/remote merged_instances: `device_quiet`,
 * `device_heard`) is what the computer said when last heard, so no page
 * shows it as Working as if that were known: the sidebar's row says when it
 * was last heard from, and the counts (bars/items/fleet fleetBucket) leave
 * it out of "working". The phone says the same words (mobile-flock.js
 * heardLine). Pure, for vitest. */

import type { Instance } from "../api/types";

type QuietRow = Pick<Partial<Instance>, "device" | "device_label" | "device_quiet" | "device_heard">;

/** It is another computer's session, and that computer did not answer. */
export function quietRow(r: QuietRow | null | undefined): boolean {
  return !!(r && r.device && r.device_quiet);
}

/** "40 s", "2 min", "3 h", "2 d". */
export function agoWords(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return s + " s";
  if (s < 3600) return Math.floor(s / 60) + " min";
  if (s < 86400) return Math.floor(s / 3600) + " h";
  return Math.floor(s / 86400) + " d";
}

/** "Last heard from mac-mini 2 min ago" ("Not heard from mac-mini yet"
 * when it never sent a list). */
export function heardLine(r: QuietRow, nowSec = Date.now() / 1000): string {
  const where = String(r.device_label || r.device || "that computer");
  const heard = Number(r.device_heard) || 0;
  if (heard <= 0) return "Not heard from " + where + " yet";
  return "Last heard from " + where + " " + agoWords(nowSec - heard) + " ago";
}
