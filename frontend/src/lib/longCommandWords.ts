/** Words for a long command (backend core/long_commands.py): a command an
 * agent started that has run past the threshold while still busy. Pure, so
 * the card, the row chip, the toast and the bell say the same thing. */

import type { Instance, LongCommand } from "../api/types";

/** "21 min", "45s", "1h 05m" — the server's own spans. */
export function longSpan(seconds: number): string {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  if (s < 90) return s + "s";
  const m = Math.floor(s / 60);
  if (m < 90) return m + " min";
  return Math.floor(m / 60) + "h " + String(m % 60).padStart(2, "0") + "m";
}

/** What it is using: "98% CPU", "waiting on disk", "12% CPU, reading 40 MB/s". */
export function longUse(c: Pick<LongCommand, "cpu_pct" | "io_mb_s" | "blocked">): string {
  const cpu = Math.round(Number(c.cpu_pct) || 0);
  if (cpu < 10 && c.blocked) return "waiting on disk";
  let out = cpu + "% CPU";
  if (c.io_mb_s && cpu < 50) out += ", reading " + Math.round(Number(c.io_mb_s)) + " MB/s";
  return out;
}

/** One line: "grep -rIoh … ~ — 21 min, 98% CPU". */
export function longLine(c: LongCommand, max = 80): string {
  const cmd = (c.command || "").replace(/\s+/g, " ").trim();
  const short = cmd.length > max ? cmd.slice(0, max - 1).trimEnd() + "…" : cmd;
  return short + " — " + longSpan(c.elapsed_s) + ", " + longUse(c);
}

/** The session's long commands from its row (absent on an older server). */
export function longCommandsOf(inst: Pick<Instance, "long_commands"> | null | undefined): LongCommand[] {
  const list = inst?.long_commands;
  return Array.isArray(list) ? list.filter((c) => c && typeof c.pid === "number") : [];
}

/** The chip's compact span: "6m", "21m", "1h", "3h". */
export function chipSpan(seconds: number): string {
  const m = Math.max(1, Math.floor((Number(seconds) || 0) / 60));
  return m < 90 ? m + "m" : Math.floor(m / 60) + "h";
}

/** The row chip: null when there is none. */
export function longChip(inst: Pick<Instance, "long_commands"> | null | undefined): { label: string; title: string; cmd: LongCommand } | null {
  const list = longCommandsOf(inst);
  if (!list.length) return null;
  const top = list[0];
  return {
    // Small: the row is narrow and its title must keep its room. The clock
    // comes from CSS (.bg-long::before); the words are in the tooltip.
    label: list.length > 1 ? String(list.length) : chipSpan(top.elapsed_s),
    title: (list.length > 1 ? list.length + " long commands. " : "") + "A command this agent started has run " + longSpan(top.elapsed_s) + " and still uses " + longUse(top) + ": " + top.command + " — click to stop it or leave it",
    cmd: top,
  };
}

/** The toast for `session.long_command`; `name` is the session's name. */
export function longCommandNote(name: string, d: { command?: string; elapsed_s?: number; cpu_pct?: number; io_mb_s?: number | null; blocked?: boolean }): string {
  const cmd = String(d.command || "a command").replace(/\s+/g, " ").trim();
  const short = cmd.length > 60 ? cmd.slice(0, 59).trimEnd() + "…" : cmd;
  return name + ": " + short + " has run " + longSpan(Number(d.elapsed_s) || 0) + " at " + longUse({ cpu_pct: Number(d.cpu_pct) || 0, io_mb_s: d.io_mb_s ?? null, blocked: !!d.blocked });
}
