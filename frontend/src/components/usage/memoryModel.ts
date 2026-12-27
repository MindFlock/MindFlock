/** The sidebar's overall memory row and its popover — the Usage row's twin
 * (OverallUsage). The owner, 2026-11-05, after a reboot that turned out to be
 * another app's python: "overall memory as well in the sidebar — just like
 * claude usage".
 *
 * Two sources, newest first:
 *  - GET /api/memory (core/memory_watch.py): the machine, every session's
 *    process tree biggest first, and the top processes outside any session;
 *  - GET /api/system/memory (useMemory(), the memory notice's reading): the
 *    machine only, in bytes — what an older server has, so the row still
 *    reads and the popover shows only the machine line.
 * GET /api/memory/history feeds the popover's last-hour sparkline.
 *
 * Pure (no React, no fetch) so the vitest node env can pin it. */

import type { MemoryReading, SlotJob, SlotsReading } from "../../api/types";
import { fmtMb } from "../../lib/sessionMemory";
import { gaugeOkWords, type WaitWhy } from "../../lib/waitWhy";
import type { UsageRowData } from "./usageModel";

/** `system` of GET /api/memory (binary MB; any field may be null). */
export interface MemorySystem {
  total_mb?: number | null;
  available_mb?: number | null;
  swap_total_mb?: number | null;
  swap_used_mb?: number | null;
  psi_some_avg10?: number | null;
  psi_full_avg10?: number | null;
  level?: string;
  /** WSL only: Windows' own memory; `level` is the worse of it and the VM's. */
  host_total_mb?: number | null;
  host_available_mb?: number | null;
  host_level?: string | null;
  /** WSL only: the VM's own level (before Windows is folded in). */
  guest_level?: string | null;
}

export interface MemorySessionRow {
  title: string;
  mb: number;
  peak_mb?: number;
  agent_mb?: number;
  mcp_mb?: number;
  other_mb?: number;
  procs?: number;
  at?: number;
}

export interface MemoryOtherRow {
  pid: number;
  name: string;
  cmd: string;
  mb: number;
  /** The MindFlock server itself. */
  server?: boolean;
}

/** GET /api/memory. */
export interface MemoryDetail {
  system: MemorySystem;
  sessions: MemorySessionRow[];
  others: MemoryOtherRow[];
  at?: number | null;
  tick_ms?: number | null;
  tick_cpu_ms?: number | null;
}

/** One line of GET /api/memory/history. */
export interface MemoryHistorySample {
  at: number;
  system?: MemorySystem;
  sessions?: Record<string, number>;
  others?: MemoryOtherRow[];
}

export interface MemoryHistory {
  samples: MemoryHistorySample[];
}

export type MemoryLevel = "ok" | "low" | "critical" | "unknown";
/** Same vocabulary as the pane chip (lib/sessionMemory MemoryTone). */
export type MemoryRowTone = "" | "warn" | "crit";

const MIB = 1024 * 1024;

const num = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : NaN;
  return Number.isFinite(n) ? n : null;
};

function asLevel(v: unknown): MemoryLevel {
  return v === "ok" || v === "low" || v === "critical" ? v : "unknown";
}

/** The machine, in MB, whichever endpoint it came from. */
export interface MachineMemory {
  totalMb: number | null;
  usedMb: number | null;
  swapTotalMb: number | null;
  swapUsedMb: number | null;
  level: MemoryLevel;
  /** WSL only: the Windows host (absent elsewhere / from older servers). */
  hostTotalMb?: number | null;
  hostUsedMb?: number | null;
  hostLevel?: MemoryLevel;
  guestLevel?: MemoryLevel;
}

/** From GET /api/memory's `system`. Used = total − available. */
export function machineFromDetail(sys: MemorySystem | null | undefined): MachineMemory {
  const s = sys || {};
  const total = num(s.total_mb);
  const avail = num(s.available_mb);
  const out: MachineMemory = {
    totalMb: total && total > 0 ? total : null,
    usedMb: total && total > 0 && avail != null ? Math.max(0, total - avail) : null,
    swapTotalMb: num(s.swap_total_mb),
    swapUsedMb: num(s.swap_used_mb),
    level: asLevel(s.level),
  };
  const hTotal = num(s.host_total_mb);
  const hAvail = num(s.host_available_mb);
  if (hTotal && hTotal > 0 && hAvail != null) {
    out.hostTotalMb = hTotal;
    out.hostUsedMb = Math.max(0, hTotal - hAvail);
    out.hostLevel = asLevel(s.host_level);
    if (s.guest_level != null) out.guestLevel = asLevel(s.guest_level);
  }
  return out;
}

/** From GET /api/system/memory (bytes) — the older server's fallback. */
export function machineFromReading(r: MemoryReading | null | undefined): MachineMemory {
  if (!r) return { totalMb: null, usedMb: null, swapTotalMb: null, swapUsedMb: null, level: "unknown" };
  const total = num(r.total);
  const avail = num(r.available);
  const swapTotal = num(r.swap_total);
  const swapFree = num(r.swap_free);
  const totalMb = total && total > 0 ? Math.floor(total / MIB) : null;
  return {
    totalMb,
    usedMb: totalMb != null && avail != null ? Math.max(0, totalMb - Math.floor(avail / MIB)) : null,
    swapTotalMb: swapTotal != null ? Math.floor(swapTotal / MIB) : null,
    swapUsedMb: swapTotal != null ? Math.max(0, Math.floor((swapTotal - (swapFree ?? 0)) / MIB)) : null,
    level: asLevel(r.level),
  };
}

/** GB with one decimal, ".0" dropped ("9.8", "16", "19.5") — binary, like
 * fmtMb. The row wants the decimal on BOTH sides ("9.8 / 19.5 GB"), which
 * fmtMb rounds away from 10 GB up. */
function gb1(mb: number): string {
  return (Math.max(0, mb) / 1024).toFixed(1).replace(/\.0$/, "");
}

/** "9.8 / 19.5 GB" — or, while one side is under 1 GB on a tiny box, each
 * side in fmtMb's own words ("812 MB / 1.9 GB"). Null when unknown. */
export function fmtUsedOfTotal(usedMb: number | null, totalMb: number | null): string | null {
  if (usedMb == null || totalMb == null || totalMb <= 0) return null;
  if (usedMb < 1000 || totalMb < 1000) return fmtMb(usedMb) + " / " + fmtMb(totalMb);
  return gb1(usedMb) + " / " + gb1(totalMb) + " GB";
}

/** The row's colour: neutral unless the server's level says otherwise —
 * amber at "low", red at "critical" (the same levels the memory notice and
 * the launch gate act on, stepped with hysteresis server-side). */
export function memoryRowTone(level: string | null | undefined): MemoryRowTone {
  if (level === "critical") return "crit";
  if (level === "low") return "warn";
  return "";
}

/** The pressure level in words, for the popover and the tooltip. `gate`:
 * what the launch gate holds starts back for right now (lib/waitWhy), so an
 * OK level beside a queue never reads "room to spare". */
export function levelWords(level: string | null | undefined, gate?: WaitWhy | null): string {
  switch (level) {
    case "ok":
      return gate ? gaugeOkWords(gate) : "OK — room to spare";
    // The words table's name for the state (SPEC §17.4 "Memory: tight"):
    // "Low" read as "fine" to a newcomer (first-time judge, finding 6).
    case "low":
      return "Tight — little is free, so new agents wait";
    case "critical":
      return "Very tight — agents may be killed; sleep or close some";
    default:
      return "Not measured";
  }
}

/** True when Windows alone (not the WSL VM) is what raised the level. */
export function hostIsCause(m: MachineMemory): boolean {
  if (m.hostLevel == null || m.hostLevel !== m.level) return false;
  if (m.level !== "low" && m.level !== "critical") return false;
  return m.guestLevel == null || m.guestLevel !== m.level;
}

/** The server's reasons behind a low/critical level, as one line ("Processes
 * stalled on memory 34% of the last minute; swap-in 40 MB/s"): its `why`
 * list, else its `message` — but not a message that only restates the free
 * figures every surface already shows. "" when there is nothing to add. */
/** The server's reason in plain words: "processes stalled on memory 24% of
 * the last minute" reads as "programs were waiting for memory 24% of the
 * last minute" (newcomer judge 4: "Why: Processes stalled on memory 24% of
 * the last minute", read twice). Anything else is kept as it is. */
export function plainMemoryWhy(w: string): string {
  return w
    .replace(/\bevery (?:running process|task) stalled on memory\b/gi, "every program was waiting for memory")
    .replace(/\bprocesses stalled on memory\b/gi, "programs were waiting for memory");
}

export function memoryReasons(r: { why?: unknown; message?: string | null } | null | undefined): string {
  const raw = r && Array.isArray(r.why) ? (r.why as unknown[]) : [];
  const list = raw.filter((w): w is string => typeof w === "string" && !!w.trim()).map((w) => plainMemoryWhy(w.trim()));
  let line = list.join("; ");
  if (!line) {
    const msg = String(r?.message || "").trim();
    if (!msg || /GB free of/.test(msg)) return "";
    line = msg.replace(/^(windows )?memory is (critically low|critical|low):\s*/i, "");
  }
  return line ? line[0].toUpperCase() + line.slice(1) : "";
}

/** What the gauge reads beside the machine's numbers: the gate's why while
 * it holds anything, and the server's reasons for the level. */
export interface MemoryContext {
  gate?: WaitWhy | null;
  reasons?: string;
}

/** The collapsed row ("Memory 9.8 / 19.5 GB") and its tooltip. */
export function memoryRowText(
  m: MachineMemory,
  ctx: MemoryContext = {},
  /** Another of your devices the row is reading (lib/deviceGauges): its
   * name leads the row and the tooltip. Absent = this machine. */
  where?: string,
): { head: string; title: string; share: number | null } {
  const pair = fmtUsedOfTotal(m.usedMb, m.totalMb);
  const share = m.usedMb != null && m.totalMb ? Math.min(1, m.usedMb / m.totalMb) : null;
  const head = (where ? where + " · " : "") + "Memory " + (pair ?? "—");
  const whose = where ? where + "'s memory" : "This machine's memory";
  let title = pair
    ? whose + ": " + pair + " in use (" + Math.round((share || 0) * 100) + "%)"
    : whose;
  if (m.level === "low" || m.level === "critical") {
    title += " — " + (hostIsCause(m) ? "Windows is short of memory: " : "") + levelWords(m.level).toLowerCase();
    if (ctx.reasons) title += " (" + ctx.reasons[0].toLowerCase() + ctx.reasons.slice(1) + ")";
  } else if (m.level === "ok" && ctx.gate) {
    title += " — " + gaugeOkWords(ctx.gate).replace(/^OK(, but| —) /, "");
  }
  return {
    head,
    title: title + " — click for what holds it" + (where ? " (focus one of this machine's sessions for its own)" : ""),
    share,
  };
}

/** The top-bar gauge of the machine's memory: "Mem" + a meter + "3.3/25 GB"
 * (the pair without its spaces), the row's tone, and memoryRowText's tooltip
 * whole. */
export function memoryGauge(
  m: MachineMemory,
  ctx: MemoryContext = {},
  where?: string,
): { label: string; share: number | null; value: string; tone: MemoryRowTone; title: string } {
  const { title, share } = memoryRowText(m, ctx, where);
  const pair = fmtUsedOfTotal(m.usedMb, m.totalMb);
  return { label: "Mem", share, value: pair ? pair.replace(" / ", "/") : "—", tone: memoryRowTone(m.level), title };
}

/** One bar row in the popover (a session or an outside process). */
export interface MemoryPopRow {
  key: string;
  /** A session's title (click target); "" for an outside process. */
  title: string;
  label: string;
  /** Outside processes: their command line, short — the full one rides the tooltip. */
  sub: string;
  tip: string;
  mb: number;
  value: string;
  /** 0..1 of the biggest row in the popover (the bar's length). */
  frac: number;
}

export interface MemoryPopModel {
  /** [label, value] rows for the machine table; a third "wrap" entry lets a
   * prose value break onto more lines instead of widening the popover. */
  machine: UsageRowData[];
  tone: MemoryRowTone;
  sessions: MemoryPopRow[];
  others: MemoryPopRow[];
  /** True when only the machine line is known (an older server). */
  machineOnly: boolean;
}

/** "python -m foo.bar --x" → "python -m foo.bar"; ≤ `max` chars, ellipsized. */
export function shortCmd(cmd: string, max = 40): string {
  const s = (cmd || "").replace(/\s+/g, " ").trim();
  // Drop absolute paths' directories: "/usr/bin/python3 /home/me/x.py" reads as "python3 x.py".
  const words = s.split(" ").map((w) => (/^\/\S+\/[^/]+$/.test(w) ? w.slice(w.lastIndexOf("/") + 1) : w));
  const t = words.join(" ");
  return t.length <= max ? t : t.slice(0, max - 1) + "…";
}

/** Build the popover from /api/memory (or, absent, the fallback machine). */
export function memoryPopModel(
  detail: MemoryDetail | null | undefined,
  fallback: MachineMemory,
  aliases: Record<string, string> = {},
  ctx: MemoryContext = {},
): MemoryPopModel {
  const m = detail ? machineFromDetail(detail.system) : fallback;
  const machine: UsageRowData[] = [];
  const pair = fmtUsedOfTotal(m.usedMb, m.totalMb);
  if (pair) {
    const pct = Math.round(((m.usedMb || 0) / (m.totalMb || 1)) * 100);
    machine.push(["In use", pair + " (" + pct + "%)"]);
  }
  if ((m.swapUsedMb || 0) > 0) {
    machine.push(["Swap", fmtMb(m.swapUsedMb || 0) + (m.swapTotalMb ? " of " + fmtMb(m.swapTotalMb) : "")]);
  }
  const host = fmtUsedOfTotal(m.hostUsedMb ?? null, m.hostTotalMb ?? null);
  if (host) {
    const pct = Math.round(((m.hostUsedMb || 0) / (m.hostTotalMb || 1)) * 100);
    machine.push(["Windows", host + " (" + pct + "%)"]);
  }
  // Memory (the level) and Why are words, not numbers: they wrap inside the popover's
  // width (a long "Why" used to push every value past its right edge).
  machine.push(["Memory", (hostIsCause(m) ? "Windows: " : "") + levelWords(m.level, ctx.gate), "wrap"]);
  if (ctx.reasons && (m.level === "low" || m.level === "critical")) machine.push(["Why", ctx.reasons, "wrap"]);

  const sess = detail && Array.isArray(detail.sessions) ? detail.sessions.filter((r) => r && r.mb > 0) : [];
  const oth = detail && Array.isArray(detail.others) ? detail.others.filter((r) => r && r.mb > 0) : [];
  sess.sort((a, b) => b.mb - a.mb);
  oth.sort((a, b) => b.mb - a.mb);
  // One scale for both lists, so a 5 GB outsider is visibly bigger than
  // every session — the point of the "Outside MindFlock" list.
  const top = Math.max(1, ...sess.map((r) => r.mb), ...oth.map((r) => r.mb));

  const sessions: MemoryPopRow[] = sess.map((r) => {
    const parts: string[] = [];
    if ((r.agent_mb || 0) > 0) parts.push("agent " + fmtMb(r.agent_mb || 0));
    if ((r.mcp_mb || 0) > 0) parts.push("MCP servers " + fmtMb(r.mcp_mb || 0));
    if ((r.other_mb || 0) > 0) parts.push("other " + fmtMb(r.other_mb || 0));
    const label = aliases[r.title] || r.title;
    return {
      key: "s:" + r.title,
      title: r.title,
      label,
      sub: "",
      tip: label + ": " + fmtMb(r.mb) + (parts.length ? " — " + parts.join(" · ") : "") + " — click to open it",
      mb: r.mb,
      value: fmtMb(r.mb),
      frac: r.mb / top,
    };
  });
  const others: MemoryPopRow[] = oth.map((r) => {
    const label = r.server ? "MindFlock server" : r.name || "process " + r.pid;
    return {
      key: "p:" + r.pid,
      title: "",
      label,
      sub: shortCmd(r.cmd),
      tip: label + " (pid " + r.pid + "): " + fmtMb(r.mb) + (r.cmd ? "\n" + r.cmd : ""),
      mb: r.mb,
      value: fmtMb(r.mb),
      frac: r.mb / top,
    };
  });
  return { machine, tone: memoryRowTone(m.level), sessions, others, machineOnly: !detail };
}

/** The sparkline: the machine's used MB over the samples, as an SVG polyline
 * `points` string in a `w`×`h` box (y = 0 at the top = the machine's total).
 * Null under two usable samples. At most `maxPoints` points (evenly thinned). */
export function sparkPoints(
  samples: MemoryHistorySample[] | null | undefined,
  w: number,
  h: number,
  maxPoints = 120,
): { points: string; lastUsedMb: number; totalMb: number } | null {
  const pts: { at: number; used: number; total: number }[] = [];
  for (const s of samples || []) {
    const m = machineFromDetail(s && s.system);
    if (m.usedMb == null || m.totalMb == null || !Number.isFinite(s.at)) continue;
    pts.push({ at: s.at, used: m.usedMb, total: m.totalMb });
  }
  if (pts.length < 2) return null;
  const step = Math.max(1, Math.ceil(pts.length / maxPoints));
  const kept = pts.filter((_, i) => i % step === 0 || i === pts.length - 1);
  const t0 = kept[0].at;
  const span = Math.max(1, kept[kept.length - 1].at - t0);
  const totalMb = Math.max(...kept.map((p) => p.total));
  const r1 = (n: number) => Math.round(n * 10) / 10;
  const points = kept
    .map((p) => r1(((p.at - t0) / span) * w) + "," + r1(h - (Math.min(p.used, totalMb) / totalMb) * h))
    .join(" ");
  return { points, lastUsedMb: kept[kept.length - 1].used, totalMb };
}

// ---- the numbers the memory notice leaves to "See what's using it" ---------
//
// The notice says the pressure once, in words (components/MemoryNotice); the
// numbers behind it live in its popover (judge 2, N11: "swap 38% used" and
// "Processes stalled on memory 24%" read twice). These were the notice's.

const GB = 1024 ** 3;
const RANK: Record<string, number> = { ok: 0, unknown: 0, low: 1, critical: 2 };

function gbOf(n?: number): string {
  return ((n || 0) / GB).toFixed(1) + " GB";
}

/** "2.1 GB free of 23.5 GB (9%) · swap 86% used · stalled 17% of the last
 * minute" — only the parts that say something. Swap in use is left out on
 * macOS (the snapshot has `available_source` only there): it sizes its swap
 * files to what it has swapped, so "swap 86% used" is routine, not a sign. */
export function memoryDetail(m: MemoryReading): string {
  const bits = [gbOf(m.available) + " free of " + gbOf(m.total) + " (" + Math.round(m.available_pct || 0) + "%)"];
  const swapTotal = m.swap_total || 0;
  if (swapTotal > 0 && m.available_source == null) {
    const used = 1 - (m.swap_free || 0) / swapTotal;
    if (used >= 0.25) bits.push("swap " + Math.round(used * 100) + "% used");
  }
  // The stall is said once: when the server's reason (memoryReason) already
  // names it, it is left out here.
  const stall = m.psi?.some_avg60 || 0;
  const said = (m.why || []).some((w) => typeof w === "string" && /stall/i.test(w));
  if (stall >= 5 && !said) bits.push("waiting for memory " + Math.round(stall) + "% of the last minute");
  return bits.join(" · ");
}

/** Why the level is what it is, in the server's words: "Processes stalled
 * on memory 34% of the last minute" (the snapshot's `why`), else its
 * `message`, "" when neither says. */
export function memoryReason(m: MemoryReading): string {
  const why = (m.why || []).filter((w) => typeof w === "string" && w.trim()).map(plainMemoryWhy);
  const line = why.length ? why.join("; ") : plainMemoryWhy((m.message || "").trim());
  return line ? line.charAt(0).toUpperCase() + line.slice(1) : "";
}

/** Whether WINDOWS (the WSL host), not the Linux side, is what reads low:
 * the host's level is set and at least as bad as the guest's. Then the
 * notice must speak of Windows — "13.4 GB free of 19.5 GB" under "critically
 * low" read as a bug when the 13.4 GB was inside WSL. */
export function windowsIsShort(m: MemoryReading): boolean {
  const host = RANK[m.host?.level || "ok"] ?? 0;
  const guest = RANK[m.guest_level || "ok"] ?? 0;
  return host > 0 && host >= guest;
}

/** "Windows: 0.5 GB free of 31.4 GB (2%) · WSL can reuse 0.3 GB it already
 * holds · WSL holds 5.1 GB it isn't using". The reuse part is what the server
 * counts as Windows headroom (memory_pressure.host_headroom): WSL's page
 * cache is already Windows' memory spent, so a new agent reusing it costs
 * Windows nothing; it is named so the reader sees why the level is what it is. */
export function windowsDetail(m: MemoryReading): string {
  const h = m.host || {};
  const bits = ["Windows: " + gbOf(h.available) + " free of " + gbOf(h.total) + " (" + Math.round(h.available_pct || 0) + "%)"];
  if ((h.guest_reusable || 0) >= 0.1 * GB) bits.push("WSL can reuse " + gbOf(h.guest_reusable) + " it already holds");
  if (m.total) bits.push("WSL holds " + gbOf(m.available) + " it isn't using");
  return bits.join(" · ");
}

/** Who a slot job is: its session, else its folder, else its pid. */
function jobName(j: SlotJob): string {
  if (j.session) return j.session;
  const base = (j.cwd || "").replace(/\/+$/, "").split("/").pop();
  return base || (j.pid ? "pid " + j.pid : "a job");
}

/** "Heavy jobs: fix-auth running · 2 waiting for a slot" — what
 * `mindflock slot` is holding back right now, "" when nothing uses it. */
export function slotsLine(s: SlotsReading | undefined): string {
  if (!s || (!s.running && !s.waiting)) return "";
  const holders = s.pools.flatMap((p) => p.holders);
  const bits: string[] = [];
  if (holders.length) {
    const names = holders.slice(0, 2).map(jobName).join(", ");
    const more = holders.length > 2 ? " +" + (holders.length - 2) : "";
    bits.push(names + more + " running");
  }
  if (s.waiting) bits.push(s.waiting + " waiting for a slot");
  return "Heavy jobs: " + bits.join(" · ");
}

/** What the notice's popover adds under its table (which already has the
 * memory used, swap and the server's "Why"): Windows' own numbers when
 * Windows is the one short, and the heavy jobs held back. */
export function noticeNumbers(m: MemoryReading | null | undefined, slots?: SlotsReading): string[] {
  if (!m) return [];
  return [windowsIsShort(m) ? windowsDetail(m) : "", slotsLine(slots)].filter(Boolean);
}
