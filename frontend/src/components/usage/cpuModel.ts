/** The sidebar gauge's CPU line (OverallMemory draws it under the Memory
 * row), pure so it is testable. Read from `cpu` of GET /api/system/memory
 * (backend/cpu_pressure.py):
 *
 *  - ok          → "CPU 2.1 jobs on 8 cores", muted (quiet when normal);
 *  - busy        → "CPU busy: 12 jobs on 8 cores", amber;
 *  - overloaded  → "CPU overloaded: 34 jobs on 8 cores", red;
 *  - unknown / absent (native Windows, an older server) → no line.
 *
 * "jobs" is the one-minute load average: what `uptime` calls load, in a
 * word a person reads without the manual. The level itself comes from the
 * kernel's CPU pressure (the share of the last minute a process waited for
 * a CPU) where there is one, so a `find` stuck on a network drive raising
 * the load without using CPU does not paint the line red. */

import type { CpuReading } from "../../api/types";
import type { MemoryRowTone } from "./memoryModel";

export interface CpuLine {
  text: string;
  title: string;
  tone: MemoryRowTone;
  /** CPU use 0–1 for the meter beside the text (as Memory's), or null. */
  share: number | null;
}

/** The load as a count: "34", "9.4", "2", "0.4". */
export function fmtJobs(load1: number): string {
  if (!Number.isFinite(load1) || load1 < 0) return "0";
  if (load1 >= 9.5) return String(Math.round(load1));
  const t = load1.toFixed(1);
  return t.endsWith(".0") && t !== "0.0" ? t.slice(0, -2) : t;
}

/** The top-bar gauge of a CPU line: "CPU" + a meter + "31%" (or the level's
 * word where there is no use percentage — an older server, or the first
 * reading off /proc that only primes: "ok", "busy", "overloaded"), the line's tone and tooltip. */
export function cpuGauge(line: CpuLine): { label: string; share: number | null; value: string; tone: CpuLine["tone"]; title: string } {
  const value =
    line.share != null ? Math.round(line.share * 100) + "%" : line.tone === "crit" ? "overloaded" : line.tone === "warn" ? "busy" : "ok";
  return { label: "CPU", share: line.share, value, tone: line.tone, title: line.title };
}

/** The line, or null when there is nothing to show. */
export function cpuLine(cpu: CpuReading | null | undefined, where?: string): CpuLine | null {
  if (!cpu || (cpu.level !== "ok" && cpu.level !== "busy" && cpu.level !== "overloaded")) return null;
  const load = Array.isArray(cpu.load) ? cpu.load : [];
  const cores = Number(cpu.cores) || 0;
  let tail = "";
  if (load.length && cores > 0) {
    const jobs = fmtJobs(Number(load[0]));
    tail = jobs + (jobs === "1" ? " job" : " jobs") + " on " + cores + (cores === 1 ? " core" : " cores");
  }
  const lead = where ? where + " · " : "";
  const util = typeof cpu.util === "number" && Number.isFinite(cpu.util) ? Math.max(0, Math.min(100, Math.round(cpu.util))) : null;
  // With a use percentage the row reads like Memory's ("CPU 43%", a meter
  // beside it) and names the level only when it is not ok; the job count
  // moves to the tooltip. Without one (an older macOS server) the load
  // sentence stays.
  const text =
    util != null
      ? lead + "CPU " + util + "%" + (cpu.level === "ok" ? "" : " · " + cpu.level)
      : lead + (cpu.level === "ok" ? (tail ? "CPU " + tail : "CPU ok") : "CPU " + cpu.level + (tail ? ": " + tail : ""));
  const bits: string[] = [];
  if (util != null) bits.push(util + "% in use" + (tail ? ", " + tail : ""));
  const wait = cpu.psi?.some_avg60;
  if (typeof wait === "number") bits.push("processes waited for a CPU " + Math.round(wait) + "% of the last minute");
  if (load.length >= 3)
    bits.push("load " + load.slice(0, 3).map((n) => Number(n).toFixed(1)).join(" / ") + " (1, 5, 15 min)" + (cores ? " on " + cores + " cores" : ""));
  let title = (where ? where + "'s CPU" : "This machine's CPU") + (bits.length ? ": " + bits.join("; ") : "");
  if (cpu.level === "busy") title += " — busy: everything runs slower";
  if (cpu.level === "overloaded")
    title += " — overloaded: everything crawls. Look for a command that runs long (the app names it), and stop it";
  return {
    text,
    title,
    tone: cpu.level === "overloaded" ? "crit" : cpu.level === "busy" ? "warn" : "",
    share: util != null ? util / 100 : null,
  };
}
