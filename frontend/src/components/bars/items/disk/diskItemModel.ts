/** A computer's free disk space where MindFlock keeps its work, from its own
 * report (`headroom.disk`, core/disk_space.py), as pure functions. The bottom
 * bar's computer item reads it (items/computer): "disk 6 GB" beside the name
 * when low (amber) or almost full (red), and the Free disk row of its menu.
 *
 * Numbers go through fmtMb (lib/sessionMemory), the memory rows' formatter:
 * "215 MB", "1.4 GB", "35 GB", "1.8 TB". */

import { fmtMb } from "../../../../lib/sessionMemory";

export type DiskLevel = "ok" | "low" | "critical" | "unknown";

/** A report's `headroom.disk`. Null: the report has none (an older
 * MindFlock). */
export interface DiskReading {
  free_mb: number | null;
  total_mb: number | null;
  level: string;
  where: string;
  /** Inside WSL: what Linux's disk file holds that it no longer uses (the
   * server says it only from 20 GB). */
  held_mb?: number | null;
}

/** One computer's disk, checked again here (numbers only, a known level). */
export interface DiskState {
  freeMb: number | null;
  totalMb: number | null;
  level: DiskLevel;
  /** "Windows drive C:" when that drive is the one that limits, else "". */
  where: string;
  /** Inside WSL: MB Linux's disk file holds that Linux no longer uses, or
   * null. */
  heldMb: number | null;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null;
}

function levelOf(v: unknown): DiskLevel {
  return v === "ok" || v === "low" || v === "critical" ? v : "unknown";
}

/** A report's disk: no number (and level unknown) when the report has none,
 * or junk. */
export function reportDisk(report: { headroom?: { disk?: DiskReading | null } } | null | undefined): DiskState {
  const d = report?.headroom?.disk;
  const free = d && typeof d === "object" ? num(d.free_mb) : null;
  if (!d || free == null) return { freeMb: null, totalMb: null, level: "unknown", where: "", heldMb: null };
  const total = num(d.total_mb);
  return {
    freeMb: free,
    totalMb: total != null && total >= free ? total : null,
    level: levelOf(d.level),
    where: typeof d.where === "string" && /^Windows drive [A-Z]:$/.test(d.where) ? d.where : "",
    heldMb: num(d.held_mb),
  };
}

/** Low or almost full. */
export function diskShort(d: Pick<DiskState, "level">): boolean {
  return d.level === "low" || d.level === "critical";
}

/** What limits it, when that is not obvious: inside WSL the Windows drive
 * holding the Linux disk can fill first. */
export function whereLine(d: Pick<DiskState, "where">): string {
  return d.where ? "Counted on " + d.where + ", which holds its Linux disk" : "";
}

/** Where the docs say how to give Windows the space back. */
export const COMPACT_DOC = "web-ui.md#give-windows-back-the-space-of-the-linux-disk-file";

/** Inside WSL, when Linux's disk file holds space Linux no longer uses
 * (the server says it from 20 GB): one line. MindFlock never compacts it. */
export function heldLine(d: Pick<DiskState, "heldMb">): string {
  if (d.heldMb == null || d.heldMb <= 0) return "";
  return "Linux's disk file holds " + fmtMb(d.heldMb) + " it no longer uses. Windows gets it back only when the file is compacted.";
}

/** The hint for another computer that is low: there is no door to its own
 * MindFlock from here, so say where to go. */
export function cleanupElsewhere(d: Pick<DiskState, "level">, here: boolean): string {
  return !here && diskShort(d) ? "Clean up from its own Settings › Disk cleanup" : "";
}
