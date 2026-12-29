/** How long a piece of code takes to RUN, for the tests that hold a cost
 * budget ("200 routes placed in well under a second").
 *
 * They used to read the wall clock, so on a busy machine (the Python suite
 * beside them, five sessions building at once) they failed with nothing
 * wrong in the code: the time measured was the machine's queue. This reads
 * the CPU time of the calling thread instead (Node 23.9+:
 * `process.threadCpuUsage`), which is the code's own cost: the budgets stay
 * exactly as they were. Where Node has no per-thread reading it falls back
 * to the wall clock (`process.cpuUsage` would add every worker thread's
 * time in this process). */

type CpuUsage = { user: number; system: number };
const proc = (globalThis as { process?: { threadCpuUsage?: () => CpuUsage } }).process;

/** True when {@link elapsedMs} reads CPU time rather than the wall clock. */
export const CPU_CLOCK = typeof proc?.threadCpuUsage === "function";

function nowMs(): number {
  if (!CPU_CLOCK) return performance.now();
  const u = proc!.threadCpuUsage!();
  return (u.user + u.system) / 1000;
}

/** A start mark; pass it to {@link elapsedMs}. */
export function startClock(): number {
  return nowMs();
}

/** Milliseconds this thread spent running since *start* ({@link startClock}). */
export function elapsedMs(start: number): number {
  return nowMs() - start;
}
