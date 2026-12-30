/** The bottom bar's computer item (bottom right), as pure functions. One item
 * for the computer you are working on; the rest are one click away.
 *
 *   `▭ laptop`                       calm: the name alone
 *   `▭ laptop · disk 6 GB`           only what is wrong, in words, amber
 *   `▭ laptop · memory nearly full`  …or red when it is serious
 *   `▭ laptop ●`                     a dot: ANOTHER computer needs a look
 *                                    (not connected, low disk, short of
 *                                    memory or CPU), never its numbers
 *
 * The computer you are working on is the one the focused session runs on;
 * this computer when no session is focused, or on Home.
 *
 * Its one menu, "Computers": the working computer first and open, with
 * memory, CPU and free disk as three rows of one shape (words, number, thin
 * meter) and what uses the most; every other computer as one line (its name
 * and the worst of its three, "not connected" said), opening to the same
 * three rows.
 *
 * Reads what the server already serves: GET /api/devices (your computers and
 * which are connected), GET /api/system/memory (this computer, live) and GET
 * /api/placement/devices (each computer's last report: memory, CPU, disk). */

import type { CpuReading, Device, DevicesResponse, MemoryReading } from "../../../../api/types";
import type { CapabilityReport, PeerEntry, PlacementDevices } from "../../../../lib/placement";
import { deviceLabel } from "../../../../lib/devices";
import { fmtMb } from "../../../../lib/sessionMemory";
import { fmtUsedOfTotal, machineFromReading, type MemoryDetail } from "../../../usage/memoryModel";
import { cpuLine } from "../../../usage/cpuModel";
import { linkedDevices, selfName } from "../devices/devicesItemModel";
import { cleanupElsewhere, heldLine, reportDisk, whereLine, type DiskState } from "../disk/diskItemModel";

export type Tone = "" | "warn" | "crit";
export type Gauge = "memory" | "cpu" | "disk";

/** A level as each reading says it; "unknown" when it does not. */
export type MemLevel = "ok" | "low" | "critical" | "unknown";

export interface ComputerState {
  /** The device key ("" never: this computer is its own key or ":self"). */
  key: string;
  /** "laptop", "mac-mini": a host's ".local" ending says nothing here. */
  name: string;
  /** The computer this window runs on. */
  here: boolean;
  connected: boolean;
  /** "Not connected", "Not reporting", or "" when the numbers are there. */
  note: string;
  memory: { usedMb: number | null; totalMb: number | null; level: MemLevel };
  /** CPU use 0–100, and how short it runs: amber busy, red very busy (the
   * reading's level as cpuModel tones it); `known` false when it says none. */
  cpu: { pct: number | null; tone: Tone; known: boolean };
  disk: DiskState;
  /** What a report says runs heaviest there (another computer's titles). */
  heavy: string[];
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** "mac-mini.local" → "mac-mini". */
export function shortHost(name: string): string {
  return name.replace(/\.local$/i, "");
}

function memLevel(v: unknown): MemLevel {
  return v === "ok" || v === "low" || v === "critical" ? v : "unknown";
}

/** A CPU level as cpuModel reads it: its tone, and whether it said one. */
function cpuOfLevel(level: unknown, pct: number | null): ComputerState["cpu"] {
  const line = typeof level === "string" ? cpuLine({ level } as CpuReading) : null;
  return { pct, tone: line?.tone ?? "", known: !!line };
}

const NO_DISK: ComputerState["disk"] = { freeMb: null, totalMb: null, level: "unknown", where: "", heldMb: null };
const NO_MEM: ComputerState["memory"] = { usedMb: null, totalMb: null, level: "unknown" };
const NO_CPU: ComputerState["cpu"] = { pct: null, tone: "", known: false };

function diskOf(r: CapabilityReport | null | undefined): ComputerState["disk"] {
  return r ? reportDisk(r) : NO_DISK;
}

function memOf(r: CapabilityReport | null | undefined): ComputerState["memory"] {
  if (!r) return NO_MEM;
  const ram = num(r.ram_mb);
  const avail = num(r.headroom?.memory?.available_mb);
  const used = ram != null && ram > 0 && avail != null ? Math.max(0, ram - Math.min(avail, ram)) : null;
  return { usedMb: used, totalMb: ram != null && ram > 0 ? ram : null, level: memLevel(r.headroom?.memory?.level) };
}

function cpuOf(r: CapabilityReport | null | undefined): ComputerState["cpu"] {
  if (!r) return NO_CPU;
  return cpuOfLevel(r.headroom?.cpu?.level, num(r.headroom?.cpu?.util_pct));
}

/** This computer: live memory and CPU from /api/system/memory (its report's
 * when the reading has none), the disk from its own report. */
export function thisComputer(
  resp: DevicesResponse | null | undefined,
  reading: MemoryReading | null | undefined,
  placement: PlacementDevices | null | undefined,
): ComputerState {
  const m = machineFromReading(reading);
  const rep = placement?.self ?? null;
  const memory = m.usedMb != null || reading?.level ? { usedMb: m.usedMb, totalMb: m.totalMb, level: memLevel(reading?.level) } : memOf(rep);
  const util = num(reading?.cpu?.util);
  const cpu = util != null || reading?.cpu?.level ? cpuOfLevel(reading?.cpu?.level, util) : cpuOf(rep);
  return {
    key: resp?.self?.device || ":self",
    name: shortHost(selfName(resp)),
    here: true,
    connected: true,
    note: "",
    memory,
    cpu,
    disk: diskOf(rep),
    heavy: [],
  };
}

/** Another computer: its last fresh report, never old numbers shown as
 * now's (a stale or failed pull reads "Not reporting"). */
export function otherComputer(d: Device, all: Device[], peer: PeerEntry | null | undefined, selfHost = ""): ComputerState {
  const fresh = peer && peer.ok && !peer.stale && peer.report ? peer.report : null;
  const name = shortHost(String(fresh?.label || "").trim() || deviceLabel(d, all, selfHost));
  const on = !!d.connected;
  const rep = on ? fresh : null;
  return {
    key: d.device,
    name,
    here: false,
    connected: on,
    note: !on ? "Not connected" : !fresh ? "Not reporting" : "",
    memory: memOf(rep),
    cpu: cpuOf(rep),
    disk: diskOf(rep),
    heavy: (rep?.headroom?.heavy || []).map((h) => String(h?.title || "")).filter(Boolean),
  };
}

/** Every computer: this one first, then the others connected first and by
 * name. */
export function allComputers(
  resp: DevicesResponse | null | undefined,
  reading: MemoryReading | null | undefined,
  placement: PlacementDevices | null | undefined,
): ComputerState[] {
  const others = linkedDevices(resp);
  const peers = new Map((placement?.peers || []).map((p) => [p.device, p]));
  const selfHost = resp?.self?.host || "";
  const rows = others.map((d) => otherComputer(d, others, peers.get(d.device), selfHost));
  rows.sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name));
  return [thisComputer(resp, reading, placement), ...rows];
}

/** The computer you are working on: the focused session's (`device`, "" or
 * absent for this computer), else this computer. Never a computer that is
 * not one of yours: then this one. */
export function workingComputer(list: readonly ComputerState[], device: string | null | undefined): ComputerState {
  return (device && list.find((c) => !c.here && c.key === device)) || list[0];
}

// ---- what is wrong ------------------------------------------------------------

export interface Problem {
  what: Gauge;
  /** The bar's words: "disk 6 GB", "memory tight", "CPU busy". */
  words: string;
  tone: Exclude<Tone, "">;
}

/** What is wrong with a computer, worst first (red before amber; then disk,
 * memory, CPU). Empty when calm, or when it does not say. */
export function problemsOf(c: ComputerState): Problem[] {
  const out: Problem[] = [];
  if (c.connected) {
    if (c.disk.freeMb != null && (c.disk.level === "low" || c.disk.level === "critical")) {
      out.push({ what: "disk", words: "disk " + fmtMb(c.disk.freeMb), tone: c.disk.level === "critical" ? "crit" : "warn" });
    }
    if (c.memory.level === "low") out.push({ what: "memory", words: "memory tight", tone: "warn" });
    if (c.memory.level === "critical") out.push({ what: "memory", words: "memory nearly full", tone: "crit" });
    if (c.cpu.tone === "warn") out.push({ what: "cpu", words: "CPU busy", tone: "warn" });
    if (c.cpu.tone === "crit") out.push({ what: "cpu", words: "CPU very busy", tone: "crit" });
  }
  return out.sort((a, b) => Number(b.tone === "crit") - Number(a.tone === "crit"));
}

/** What the bar says of a computer: its problems, less this computer's
 * memory while it is short. The memory banner above the bar (MemoryNotice)
 * says that already, with what to do; saying it twice a few pixels apart
 * says nothing more. Its Hide keeps it quiet until it gets worse, and the
 * bar stays quiet with it. The Computers menu still shows it in its row. */
export function barProblems(c: ComputerState): Problem[] {
  return problemsOf(c).filter((p) => !(c.here && p.what === "memory"));
}

/** Whether another computer needs a look: not connected, or something wrong.
 * (Not reporting is not known to be wrong.) */
export function needsLook(c: ComputerState): boolean {
  return !c.connected || barProblems(c).length > 0;
}

/** One computer's state in a few words, for the menu's one line and the
 * tooltip: only what is wrong ("not connected", "disk 6 GB"), "not
 * reporting" without numbers, and nothing at all while it is calm, so the
 * eye finds the one that needs it. */
export function worstWords(c: ComputerState): { words: string; tone: Tone } {
  if (!c.connected) return { words: "not connected", tone: "crit" };
  const p = problemsOf(c)[0];
  if (p) return { words: p.words, tone: p.tone };
  const said = c.memory.usedMb != null || c.cpu.pct != null || c.disk.freeMb != null;
  return { words: said ? "" : c.note ? c.note.toLowerCase() : "not reporting", tone: "" };
}

// ---- the bar ------------------------------------------------------------------

export interface ComputerItemView {
  name: string;
  /** What is wrong with the working computer, worst first. */
  problems: Problem[];
  /** The other computers that need a look, by name (the dot). */
  elsewhere: { name: string; words: string }[];
  /** The dot's tone: red while one is not connected or serious. */
  elsewhereTone: Tone;
  /** The words as plain text ("laptop · disk 6 GB"). */
  text: string;
  /** The tooltip and the button's name. */
  title: string;
}

export function computerItemView(working: ComputerState, list: readonly ComputerState[]): ComputerItemView {
  const problems = barProblems(working);
  const elsewhere = list
    .filter((c) => c.key !== working.key && needsLook(c))
    .map((c) => {
      const p = c.connected ? barProblems(c)[0] : null;
      return p ? { name: c.name, words: p.words, crit: p.tone === "crit" } : { name: c.name, words: "not connected", crit: true };
    });
  const text = [working.name, ...problems.map((p) => p.words)].join(" · ");
  // Named by its own words first (a screen reader's user hears what is shown).
  const who = working.here ? "this computer, the one you are working on" : "the computer you are working on";
  const state = !problems.length && working.note ? ", " + working.note.toLowerCase() : "";
  const more = elsewhere.length ? " " + elsewhere.map((e) => e.name + ": " + e.words).join(". ") + "." : "";
  return {
    name: working.name,
    problems,
    elsewhere: elsewhere.map(({ name, words }) => ({ name, words })),
    elsewhereTone: elsewhere.some((e) => e.crit) ? "crit" : elsewhere.length ? "warn" : "",
    text,
    title: text + ": " + who + state + "." + more + " Click for your computers.",
  };
}

// ---- the menu's three rows ------------------------------------------------------

export interface GaugeRow {
  what: Gauge;
  /** "Memory", "CPU", "Free disk". */
  label: string;
  /** Only where it is not fine: "Tight", "Busy", "Low", …; "" when fine or
   * not known (the number and the meter carry the rest). */
  word: string;
  /** "9.1 of 16 GB", "42%", "35 GB of 228 GB"; "Not reported" without one. */
  number: string;
  /** How full, 0–100 (the meter), or null. */
  pct: number | null;
  tone: Tone;
}

function clampPct(v: number): number {
  return Math.round(Math.max(0, Math.min(100, v)));
}

function memPct(c: ComputerState): number | null {
  const { usedMb, totalMb } = c.memory;
  return usedMb != null && totalMb != null && totalMb > 0 ? clampPct((usedMb / totalMb) * 100) : null;
}

function diskPct(c: ComputerState): number | null {
  const { freeMb, totalMb } = c.disk;
  return freeMb != null && totalMb != null && totalMb > 0 ? clampPct(((totalMb - freeMb) / totalMb) * 100) : null;
}

const NOT_REPORTED = "Not reported";

/** Memory, CPU and free disk, in that order, each in the same shape. */
export function gaugeRows(c: ComputerState): GaugeRow[] {
  const mem = fmtUsedOfTotal(c.memory.usedMb, c.memory.totalMb);
  const memWord = { ok: "", low: "Tight", critical: "Nearly full", unknown: "" }[c.memory.level];
  const cpuWord = !c.cpu.known ? "" : c.cpu.tone === "crit" ? "Very busy" : c.cpu.tone === "warn" ? "Busy" : "";
  const diskWord = { ok: "", low: "Low", critical: "Almost full", unknown: "" }[c.disk.level];
  const d = c.disk;
  return [
    {
      what: "memory",
      label: "Memory",
      word: memWord,
      number: mem ? mem.replace(" / ", " of ") : NOT_REPORTED,
      pct: memPct(c),
      tone: c.memory.level === "critical" ? "crit" : c.memory.level === "low" ? "warn" : "",
    },
    {
      what: "cpu",
      label: "CPU",
      word: cpuWord,
      // A share, said as one, beside memory's and disk's amounts.
      number: c.cpu.pct != null ? clampPct(c.cpu.pct) + "% busy" : NOT_REPORTED,
      pct: c.cpu.pct != null ? clampPct(c.cpu.pct) : null,
      tone: c.cpu.tone,
    },
    {
      what: "disk",
      label: "Free disk",
      word: diskWord,
      number: d.freeMb == null ? NOT_REPORTED : fmtMb(d.freeMb) + (d.totalMb != null && d.totalMb > 0 ? " of " + fmtMb(d.totalMb) : ""),
      pct: diskPct(c),
      tone: d.level === "critical" ? "crit" : d.level === "low" ? "warn" : "",
    },
  ];
}

/** The quieter lines under the rows: which drive counts (WSL), the space
 * Linux's disk file holds, and, for another computer short of disk, where to
 * clean it up. */
export function diskNotes(c: ComputerState): { where: string; held: string; elsewhere: string } {
  return { where: whereLine(c.disk), held: c.here ? heldLine(c.disk) : "", elsewhere: cleanupElsewhere(c.disk, c.here) };
}

/** The most "what uses the most" names. */
export const TOP_MAX = 3;

/** What uses the most memory on this computer: its sessions and the other
 * programs GET /api/memory names (not MindFlock itself), biggest first:
 * "api-auth 3.1 GB · Chrome 2.4 GB". Another computer: the titles its report
 * calls heavy. "" when nothing is known. */
export function topUsers(c: ComputerState, detail?: MemoryDetail | null): string {
  if (!c.here) return c.heavy.slice(0, TOP_MAX).join(" · ");
  // A program that runs more than once ("claude" twice) is one line.
  const by = new Map<string, number>();
  const add = (name: string, mb: number) => by.set(name, (by.get(name) || 0) + mb);
  for (const s of detail?.sessions || []) if (s?.title && num(s.mb)) add(s.title, s.mb);
  for (const o of detail?.others || []) if (o && !o.server && o.name && num(o.mb)) add(o.name, o.mb);
  const rows = [...by].map(([name, mb]) => ({ name, mb })).sort((a, b) => b.mb - a.mb);
  return rows
    .slice(0, TOP_MAX)
    .map((r) => r.name + " " + fmtMb(r.mb))
    .join(" · ");
}
