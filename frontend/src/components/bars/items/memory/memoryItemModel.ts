/** The bottom bar's memory item (SPEC §5.5 "This computer"; vocabulary:
 * "the memory item"), as a pure function. Drawn only when this computer runs
 * short, or just eased:
 *
 *   memory low or critical   `● Memory tight`   amber dot
 *   CPU busy or overloaded   `● CPU busy`       amber dot (memory calm)
 *   back to normal           `Eased · 1 moved`  neutral, for 10 minutes
 *                            (`Eased` when the episode moved nothing)
 *   calm                     nothing at all
 *
 * Today's three distress levels (calm · low · critical, the memory notice's
 * neutral · amber · red) map onto the bar's states: calm draws nothing, low
 * and critical are both "tight" with the one amber dot (the bottom bar's
 * only colour, SPEC §5.1); the numbers and the level's words are in the
 * tooltip. Read from GET /api/system/memory (state/queries useMemory). */

import type { MemoryReading } from "../../../../api/types";
import { pressureWord } from "../../../../words";
import { fmtUsedOfTotal, machineFromReading, memoryReasons } from "../../../usage/memoryModel";

/** How long "Eased" stays after this computer stops running short. */
export const EASED_MS = 10 * 60_000;

export type ShortWhat = "memory" | "cpu";

/** What the item remembers between readings: when it last ran short, and
 * of what. */
export type ShortTrack = { at: number; what: ShortWhat } | null;

export interface MemoryItemView {
  kind: "tight" | "eased";
  what: ShortWhat;
  text: string;
  title: string;
  dot: boolean;
}

/** What runs short in this reading, or null when nothing does. */
export function shortNow(r: MemoryReading | null | undefined): ShortWhat | null {
  if (!r) return null;
  if (r.level === "low" || r.level === "critical") return "memory";
  const cpu = r.cpu?.level;
  if (cpu === "busy" || cpu === "overloaded") return "cpu";
  return null;
}

function memLine(r: MemoryReading | null | undefined): string {
  const m = machineFromReading(r);
  const nums = fmtUsedOfTotal(m.usedMb, m.totalMb);
  return nums ? nums.replace(" / ", " of ") + " in use" : "";
}

function cpuLine(r: MemoryReading | null | undefined): string {
  const util = r?.cpu?.util;
  return typeof util === "number" && Number.isFinite(util) ? "CPU " + Math.round(util) + "% in use" : "";
}

/** The item for this reading, and what to remember for the next one.
 * `moved`: how many sessions the episode that just eased moved to another
 * computer (GET /api/memory/capacity → shield.episode, easedMoved). */
export function memoryItemState(
  r: MemoryReading | null | undefined,
  track: ShortTrack,
  nowMs: number = Date.now(),
  moved = 0,
): { view: MemoryItemView | null; track: ShortTrack } {
  const what = shortNow(r);
  if (what) {
    const nums = what === "memory" ? memLine(r) : cpuLine(r);
    const level =
      what === "memory"
        ? r!.level === "critical"
          ? "Memory is critically low"
          : "Memory is tight"
        : r!.cpu?.level === "overloaded"
          ? "The CPU is overloaded"
          : "The CPU is busy";
    const why = what === "memory" ? memoryReasons(r) : "";
    const title = ["This computer: " + level + (nums ? " (" + nums + ")" : "") + ".", why ? why.charAt(0).toUpperCase() + why.slice(1) + "." : "", "Click for what is using it."]
      .filter(Boolean)
      .join(" ");
    return {
      view: { kind: "tight", what, text: pressureWord(what === "memory" ? "memory" : "cpu"), title, dot: true },
      track: { at: nowMs, what },
    };
  }
  if (track && nowMs - track.at < EASED_MS) {
    const nums = track.what === "memory" ? memLine(r) : cpuLine(r);
    const was = track.what === "memory" ? "memory was tight" : "the CPU was busy";
    const n = moved > 0 ? Math.floor(moved) : 0;
    const title = "This computer: " + was + (nums ? ", now " + nums : "") + "." + (n ? " " + n + (n === 1 ? " session" : " sessions") + " moved to another computer." : "");
    return {
      view: { kind: "eased", what: track.what, text: n ? "Eased · " + n + " moved" : "Eased", title, dot: false },
      track,
    };
  }
  return { view: null, track: null };
}

/** How many sessions the episode that eased last moved, when it ended within
 * the item's ten minutes (GET /api/memory/capacity → shield.episode.recent,
 * newest first; `ended` in epoch seconds). 0 otherwise. */
export function easedMoved(
  episode: { recent?: Array<{ ended?: number | null; moved?: unknown[] | null }> | null } | null | undefined,
  nowMs: number = Date.now(),
): number {
  const last = episode?.recent?.[0];
  const ended = typeof last?.ended === "number" ? last.ended * 1000 : null;
  if (ended == null || nowMs - ended >= EASED_MS || nowMs - ended < -60_000) return 0;
  return Array.isArray(last?.moved) ? last!.moved!.length : 0;
}
