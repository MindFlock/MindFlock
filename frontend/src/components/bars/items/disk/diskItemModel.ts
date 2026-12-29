/** The bottom bar's disk item (bottom left, before the session's facts), as
 * pure functions. Each computer's free disk space where MindFlock keeps its
 * work, from its own report (`headroom.disk`, core/disk_space.py):
 *
 *   `⛁ 212 GB free`                          one computer
 *   `⛁ This computer 212 GB · mac-mini 35 GB`  two or three
 *   `⛁ This computer 212 GB · rig 6.1 GB low +2`  more than three: this one,
 *                                             those low, then how many more
 *
 * A level other than ok is said in words on that computer's part ("low",
 * "almost full") and coloured there only (amber, red). A computer that does
 * not report is left out of the bar's words; the popover names it. Narrow
 * windows fold the item twice (registry FOLD.diskSome, FOLD.diskLeast):
 * first to this computer plus any low one, then to the lowest number alone.
 *
 * Numbers go through fmtMb (lib/sessionMemory), the memory rows' formatter:
 * "215 MB", "1.4 GB", "35 GB", "1.8 TB". */

import type { Device, DevicesResponse } from "../../../../api/types";
import type { PeerEntry, PlacementDevices } from "../../../../lib/placement";
import { fmtMb } from "../../../../lib/sessionMemory";
import { deviceLabel } from "../../../../lib/devices";
import { linkedDevices, selfName } from "../devices/devicesItemModel";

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

/** The words a level adds after the number (never colour alone). */
export const LEVEL_WORD: Record<DiskLevel, string> = { ok: "", low: "low", critical: "almost full", unknown: "" };

/** The tone a level gives a computer's part: amber, red, or none. */
export function diskTone(level: DiskLevel): "" | "warn" | "crit" {
  return level === "critical" ? "crit" : level === "low" ? "warn" : "";
}

/** Shown instead of a number in the popover. */
export const NOT_CONNECTED = "Not connected";
export const NOT_REPORTING = "Not reporting";
export const OLDER = "This MindFlock is older and doesn't say";
export const UNREADABLE = "Couldn't read its disk";

export interface DiskRow {
  key: string;
  /** Its name in the popover ("laptop", "mac-mini"). */
  name: string;
  /** Its name in the bar: "This computer" for this one. */
  short: string;
  here: boolean;
  connected: boolean;
  freeMb: number | null;
  totalMb: number | null;
  level: DiskLevel;
  /** "Windows drive C:" when that drive is the one that limits, else "". */
  where: string;
  /** Why there is no number ("Not connected", …); "" when there is one. */
  note: string;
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

/** One report's disk, checked again here (numbers only, a known level). */
function fromReading(d: DiskReading | null | undefined): Pick<DiskRow, "freeMb" | "totalMb" | "level" | "where" | "note" | "heldMb"> {
  if (!d || typeof d !== "object") return { freeMb: null, totalMb: null, level: "unknown", where: "", note: OLDER, heldMb: null };
  const free = num(d.free_mb);
  const total = num(d.total_mb);
  if (free == null) return { freeMb: null, totalMb: null, level: "unknown", where: "", note: UNREADABLE, heldMb: null };
  const where = typeof d.where === "string" && /^Windows drive [A-Z]:$/.test(d.where) ? d.where : "";
  return {
    freeMb: free,
    totalMb: total != null && total >= free ? total : null,
    level: levelOf(d.level),
    where,
    note: "",
    heldMb: num(d.held_mb),
  };
}

function diskOf(report: { headroom?: { disk?: DiskReading | null } } | null | undefined): DiskReading | null {
  return (report?.headroom?.disk as DiskReading | null | undefined) ?? null;
}

/** This computer's row, from its own report. */
export function thisDiskRow(resp: DevicesResponse | null | undefined, placement: PlacementDevices | null | undefined): DiskRow {
  const base = placement?.self
    ? fromReading(diskOf(placement.self))
    : { freeMb: null, totalMb: null, level: "unknown" as const, where: "", note: NOT_REPORTING, heldMb: null };
  return { key: resp?.self?.device || ":self", name: selfName(resp), short: "This computer", here: true, connected: true, ...base };
}

/** Another computer's row: its last fresh report, never an old number shown
 * as now's. */
export function otherDiskRow(d: Device, all: Device[], peer: PeerEntry | null | undefined, selfHost = ""): DiskRow {
  const fresh = peer && peer.ok && !peer.stale && peer.report ? peer.report : null;
  // The short name the Devices item uses.
  const name = String(fresh?.label || "").trim() || deviceLabel(d, all, selfHost);
  const none = { freeMb: null, totalMb: null, level: "unknown" as const, where: "", heldMb: null };
  const base = !d.connected ? { ...none, note: NOT_CONNECTED } : !fresh ? { ...none, note: NOT_REPORTING } : fromReading(diskOf(fresh));
  return { key: d.device, name, short: name, here: false, connected: !!d.connected, ...base };
}

/** Every computer, this one first, then the others connected first and by
 * name (the Devices popover's order). */
export function diskRows(resp: DevicesResponse | null | undefined, placement: PlacementDevices | null | undefined): DiskRow[] {
  const others = linkedDevices(resp);
  const peers = new Map((placement?.peers || []).map((p) => [p.device, p]));
  const selfHost = resp?.self?.host || "";
  const rows = others.map((d) => otherDiskRow(d, others, peers.get(d.device), selfHost));
  rows.sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name));
  return [thisDiskRow(resp, placement), ...rows];
}

// ---- the bar's words ----------------------------------------------------------------

/** One computer's part of the bar's words. */
export interface DiskPart {
  key: string;
  /** "This computer", "mac-mini"; "" when it is the only computer. */
  name: string;
  /** "212 GB", "1.4 GB"; "212 GB free" when it is the only computer. */
  amount: string;
  /** What goes between the amount and the word: " ", or ", " alone. */
  sep: string;
  /** "low", "almost full", or "". */
  word: string;
  tone: "" | "warn" | "crit";
}

export type DiskFold = null | "some" | "least";

export interface DiskItemView {
  parts: DiskPart[];
  /** How many reporting computers the words leave out ("+2"); 0: none. */
  more: number;
  /** One computer alone: its words end in "free". */
  alone: boolean;
  /** The tooltip and the button's accessible name. */
  label: string;
  /** The words as plain text (tests, the folded check). */
  text: string;
}

/** Above this many computers the bar keeps this one and those low. */
export const MOST_IN_BAR = 3;

function isShort(r: DiskRow): boolean {
  return r.level === "low" || r.level === "critical";
}

function partOf(r: DiskRow, named: boolean, alone: boolean): DiskPart {
  return {
    key: r.key,
    name: named ? r.short : "",
    amount: fmtMb(r.freeMb ?? 0) + (alone ? " free" : ""),
    sep: alone ? ", " : " ",
    word: LEVEL_WORD[r.level],
    tone: diskTone(r.level),
  };
}

export function partText(p: DiskPart): string {
  return (p.name ? p.name + " " : "") + p.amount + (p.word ? p.sep + p.word : "");
}

/** The item's words at a fold (null: full width, "some": this computer plus
 * any low one, "least": the lowest number alone). Null when no computer
 * reports a number: the item is not drawn. */
export function diskItemView(rows: DiskRow[], fold: DiskFold = null): DiskItemView | null {
  const reporting = rows.filter((r) => r.freeMb != null);
  if (!reporting.length) return null;
  const alone = rows.length === 1;
  let shown: DiskRow[];
  if (fold === "least") {
    shown = [reporting.reduce((a, b) => ((b.freeMb as number) < (a.freeMb as number) ? b : a))];
  } else if (fold === "some" || reporting.length > MOST_IN_BAR) {
    shown = reporting.filter((r) => r.here || isShort(r));
    if (!shown.length) shown = [reporting[0]];
  } else {
    shown = reporting;
  }
  const named = !alone && fold !== "least";
  const parts = shown.map((r) => partOf(r, named, alone));
  const more = fold === "least" ? 0 : reporting.length - shown.length;
  const text = parts.map(partText).join(" · ") + (more ? " +" + more : "");
  return { parts, more, alone, label: diskLabel(rows), text };
}

/** "Free disk space: this computer 212 GB, mac-mini 35 GB (low). rig doesn't
 * report." */
export function diskLabel(rows: DiskRow[]): string {
  const said = rows
    .filter((r) => r.freeMb != null)
    .map((r) => {
      const who = rows.length === 1 ? "" : (r.here ? "this computer" : r.name) + " ";
      const word = LEVEL_WORD[r.level];
      return who + fmtMb(r.freeMb as number) + " free" + (word ? " (" + word + ")" : "");
    });
  const quiet = rows.filter((r) => r.freeMb == null).map((r) => (r.here ? "This computer" : r.name));
  const tail = quiet.length ? " " + quiet.join(", ") + (quiet.length === 1 ? " doesn't" : " don't") + " report." : "";
  return "Free disk space: " + (said.join(", ") || "not known") + "." + tail;
}

// ---- the popover ------------------------------------------------------------------

/** "35 GB free of 228 GB" (or "35 GB free" with no total). */
export function freeOfTotal(r: Pick<DiskRow, "freeMb" | "totalMb">): string {
  if (r.freeMb == null) return "";
  return fmtMb(r.freeMb) + " free" + (r.totalMb != null && r.totalMb > 0 ? " of " + fmtMb(r.totalMb) : "");
}

/** How full its disk is, 0–100 (the meter), or null with no total. */
export function usedPct(r: Pick<DiskRow, "freeMb" | "totalMb">): number | null {
  if (r.freeMb == null || r.totalMb == null || r.totalMb <= 0) return null;
  return Math.max(0, Math.min(100, Math.round(((r.totalMb - r.freeMb) / r.totalMb) * 100)));
}

/** The popover's line for one computer under its name. */
export function diskLine(r: DiskRow): string {
  if (r.freeMb == null) return r.note;
  const word = r.level === "critical" ? "Almost full" : r.level === "low" ? "Low" : "";
  return (word ? word + ": " : "") + freeOfTotal(r);
}

/** What limits it, when that is not obvious: inside WSL the Windows drive
 * holding the Linux disk can fill first. */
export function whereLine(r: DiskRow): string {
  return r.where ? "Counted on " + r.where + ", which holds its Linux disk" : "";
}

/** Where the docs say how to give Windows the space back. */
export const COMPACT_DOC = "web-ui.md#give-windows-back-the-space-of-the-linux-disk-file";

/** Inside WSL, when Linux's disk file holds space Linux no longer uses
 * (the server says it from 20 GB): one line. MindFlock never compacts it. */
export function heldLine(r: Pick<DiskRow, "heldMb">): string {
  if (r.heldMb == null || r.heldMb <= 0) return "";
  return "Linux's disk file holds " + fmtMb(r.heldMb) + " it no longer uses. Windows gets it back only when the file is compacted.";
}

/** The hint for another computer that is low: there is no door to its own
 * MindFlock from here, so say where to go. */
export function cleanupElsewhere(r: DiskRow): string {
  return !r.here && isShort(r) ? "Clean up from its own Settings › Disk cleanup" : "";
}

/** "Disk 35 GB free" beside memory in the Devices popover and on the phone;
 * null with no number. */
export function diskDeviceWords(r: Pick<DiskRow, "freeMb" | "level">): string | null {
  if (r.freeMb == null) return null;
  const word = LEVEL_WORD[r.level];
  return "Disk " + fmtMb(r.freeMb) + " free" + (word ? ", " + word : "");
}

/** A report's disk as a row's numbers (for the Devices popover). */
export function reportDisk(report: { headroom?: { disk?: DiskReading | null } } | null | undefined): Pick<DiskRow, "freeMb" | "totalMb" | "level" | "where"> {
  const r = fromReading(diskOf(report));
  return { freeMb: r.freeMb, totalMb: r.totalMb, level: r.level, where: r.where };
}
