/** Whether this computer runs short right now, from GET /api/system/memory
 * (state/queries useMemory): of memory when its level is low or critical,
 * else of CPU when the CPU is busy. The This computer popover
 * (thisComputerModel) reads it; the bottom bar's computer item says the
 * same in words beside the name (items/computer). */

import type { MemoryReading } from "../../../../api/types";
import { cpuLine } from "../../../usage/cpuModel";

export type ShortWhat = "memory" | "cpu";

/** What runs short in this reading, or null when nothing does. */
export function shortNow(r: MemoryReading | null | undefined): ShortWhat | null {
  if (!r) return null;
  if (r.level === "low" || r.level === "critical") return "memory";
  return cpuLine(r.cpu)?.tone ? "cpu" : null;
}
