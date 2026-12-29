/** The bottom bar's devices item (SPEC §5.5 "Devices"; C13, C14; OD-23,
 * OD-50), as pure functions:
 *
 *   `▭ ethan-laptop +2`        this computer's name, then how many of your
 *                              other computers are linked
 *   `▭ ethan-laptop +2 ⊘`      a red st-offline icon while one of them is
 *                              not connected
 *   `▭ ethan-laptop`           no other computer linked
 *
 * The Devices popover: each computer (this one first) with
 * "Memory 11.8 / 25.4 GB · Disk 35 GB free" (the disk amber when low, red
 * when almost full: bars/items/disk), its CPU, and, for your other computers, its
 * "Takes sessions when another runs short" switch: the person's own choice
 * (`targets`, GET /api/placement/takes), the same tick as Settings › Your
 * computers › When this computer runs short › Move them to. Then This
 * computer ›, Add a computer…, Your phone….
 *
 * Reads what the server already serves: GET /api/devices (the computers and
 * which are connected), GET /api/system/memory (this computer, live) and,
 * while the popover is open, GET /api/placement/devices (each computer's
 * last capability report: memory, CPU, whether it takes sessions). */

import type { Device, DevicesResponse, MemoryReading } from "../../../../api/types";
import type { CapabilityReport, PeerEntry, PlacementDevices } from "../../../../lib/placement";
import type { Targets } from "../memory/thisComputerModel";
import { deviceLabel } from "../../../../lib/devices";
import { fmtUsedOfTotal, machineFromReading } from "../../../usage/memoryModel";
import { diskDeviceWords, diskTone, reportDisk } from "../disk/diskItemModel";

/** The switch's words (SPEC §5.5, §13.1). */
export const TAKES_LABEL = "Takes sessions when another runs short";

/** One of your other computers counts once it is linked: one of Your
 * devices, paired with a token, or answering now. A MindFlock merely seen on
 * the tailnet is not yours yet. */
export function isLinked(d: Partial<Device>): boolean {
  return !!(d.member || d.same_fleet || d.has_token || d.connected);
}

/** Your other computers (not this one), linked ones only. */
export function linkedDevices(resp: DevicesResponse | null | undefined): Device[] {
  const self = resp?.self?.device || "";
  return (resp?.devices || []).filter((d) => d && d.device && d.device !== self && isLinked(d));
}

/** What this computer is called: its hostname, else its tailnet name. */
export function selfName(resp: DevicesResponse | null | undefined): string {
  return String(resp?.self?.host || resp?.self?.device || "").trim() || "This computer";
}

export interface DevicesItemView {
  name: string;
  /** How many other computers are linked ("+2"); 0 shows no count. */
  more: number;
  /** How many of them are not connected (the red icon). */
  offline: number;
  text: string;
  title: string;
}

export function devicesItemView(resp: DevicesResponse | null | undefined): DevicesItemView {
  const name = selfName(resp);
  const others = linkedDevices(resp);
  const offline = others.filter((d) => !d.connected).length;
  const text = others.length ? name + " +" + others.length : name;
  const which =
    others.length === 0
      ? "No other computer is linked"
      : others.length +
        (others.length === 1 ? " other computer" : " other computers") +
        (offline ? ", " + offline + " not connected" : "");
  return { name, more: others.length, offline, text, title: "Your computers: " + name + " (this one). " + which + "." };
}

// ---- the popover --------------------------------------------------------------

export interface ComputerRow {
  key: string;
  name: string;
  here: boolean;
  connected: boolean;
  /** "Memory 11.8 / 25.4 GB", or null when not known. */
  memory: string | null;
  /** "CPU 23%", "CPU busy", or null when not known. */
  cpu: string | null;
  /** "Disk 35 GB free" (", low" / ", almost full"), beside memory; null
   * when not known. */
  disk: string | null;
  /** Its colour: amber when low, red when almost full. */
  diskTone: "" | "warn" | "crit";
  /** Shown instead of numbers it does not have: "Not connected",
   * "Not reporting". "" when the numbers are there. */
  note: string;
  /** Whether it takes sessions when another runs short; null: not known. */
  takes: boolean | null;
  /** Why (the report's own words), for the switch's tooltip. */
  takesWhy: string;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function memoryWords(usedMb: number | null, totalMb: number | null): string | null {
  const pair = fmtUsedOfTotal(usedMb, totalMb);
  return pair ? "Memory " + pair : null;
}

function cpuWords(util: number | null, level: string | null | undefined): string | null {
  if (util != null) return "CPU " + Math.round(Math.max(0, Math.min(100, util))) + "%";
  if (level === "busy" || level === "overloaded") return "CPU " + level;
  if (level === "ok") return "CPU calm";
  return null;
}

/** Memory and CPU from a capability report. */
function reportNumbers(r: CapabilityReport | null | undefined): { memory: string | null; cpu: string | null } {
  if (!r) return { memory: null, cpu: null };
  const ram = num(r.ram_mb);
  const avail = num(r.headroom?.memory?.available_mb);
  const used = ram != null && ram > 0 && avail != null ? Math.max(0, ram - Math.min(avail, ram)) : null;
  return {
    memory: memoryWords(used, ram),
    cpu: cpuWords(num(r.headroom?.cpu?.util_pct), r.headroom?.cpu?.level),
  };
}

/** The disk words and tone from a capability report. */
function diskOf(r: CapabilityReport | null | undefined): { disk: string | null; diskTone: "" | "warn" | "crit" } {
  const d = reportDisk(r);
  return { disk: diskDeviceWords(d), diskTone: d.freeMb == null ? "" : diskTone(d.level) };
}

function takesOf(r: CapabilityReport | null | undefined): { takes: boolean | null; takesWhy: string } {
  if (!r || !r.seat || typeof r.seat.here !== "boolean") return { takes: null, takesWhy: "" };
  return { takes: r.seat.here, takesWhy: String(r.seat.why || "").trim() };
}

/** This computer's row: live numbers from /api/system/memory, the report's
 * when the reading has none. */
export function thisComputerRow(
  resp: DevicesResponse | null | undefined,
  reading: MemoryReading | null | undefined,
  placement: PlacementDevices | null | undefined,
): ComputerRow {
  const m = machineFromReading(reading);
  const rep = reportNumbers(placement?.self);
  return {
    key: resp?.self?.device || ":self",
    name: selfName(resp),
    here: true,
    connected: true,
    memory: memoryWords(m.usedMb, m.totalMb) ?? rep.memory,
    cpu: cpuWords(num(reading?.cpu?.util), reading?.cpu?.level) ?? rep.cpu,
    ...diskOf(placement?.self),
    note: "",
    ...takesOf(placement?.self),
  };
}

/** Another computer's row: its last report, never old numbers shown as
 * now's (a stale or failed pull reads "Not reporting"). */
export function otherComputerRow(d: Device, all: Device[], peer: PeerEntry | null | undefined, selfHost = ""): ComputerRow {
  const fresh = peer && peer.ok && !peer.stale && peer.report ? peer.report : null;
  const nums = reportNumbers(fresh);
  const name = String(fresh?.label || "").trim() || deviceLabel(d, all, selfHost);
  const disk = d.connected ? diskOf(fresh) : { disk: null, diskTone: "" as const };
  const note = !d.connected ? "Not connected" : !fresh || (!nums.memory && !nums.cpu && !disk.disk) ? "Not reporting" : "";
  return {
    key: d.device,
    name,
    here: false,
    connected: !!d.connected,
    memory: d.connected ? nums.memory : null,
    cpu: d.connected ? nums.cpu : null,
    ...disk,
    note,
    ...takesOf(fresh ?? peer?.report),
  };
}

/** Every computer, this one first, then the others connected first and by
 * name. */
export function computerRows(
  resp: DevicesResponse | null | undefined,
  reading: MemoryReading | null | undefined,
  placement: PlacementDevices | null | undefined,
  targets?: Targets | null,
): ComputerRow[] {
  const others = linkedDevices(resp);
  const peers = new Map((placement?.peers || []).map((p) => [p.device, p]));
  const selfHost = resp?.self?.host || "";
  const rows = others.map((d) => {
    const row = otherComputerRow(d, others, peers.get(d.device), selfHost);
    // The person's switch, when the server says it (as Settings reads it).
    return targets ? { ...row, takes: !!targets[d.device]?.takes } : row;
  });
  rows.sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name));
  return [thisComputerRow(resp, reading, placement), ...rows];
}
