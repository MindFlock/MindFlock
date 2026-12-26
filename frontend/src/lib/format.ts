/** Formatting helpers (ports of app.js sections 2/5/7/8). */

import type { Instance } from "../api/types";
import { agentName } from "./agentNames";

/** Human error string from an unknown catch value, with a safe fallback.
 * Consolidates the repeated `(err as Error).message` cast used at catch
 * sites. */
export function errMsg(err: unknown): string {
  const msg = (err as Error)?.message;
  if (typeof msg === "string" && msg) return msg;
  if (typeof err === "string" && err) return err;
  return "Something went wrong, and MindFlock got no reason why.";
}

export function fmtTokens(n: number | null | undefined): string {
  n = n || 0;
  if (n < 1000) return String(n);
  if (n < 1e6) return (n / 1e3).toFixed(n < 1e4 ? 1 : 0) + "k";
  return (n / 1e6).toFixed(1) + "M";
}

export function fmtUsd(u: number | null | undefined): string {
  u = u || 0;
  if (u <= 0) return "$0";
  if (u < 0.01) return "<$0.01";
  if (u < 10) return "$" + u.toFixed(2);
  if (u < 1000) return "$" + u.toFixed(1);
  return "$" + (u / 1e3).toFixed(1) + "k";
}

/** Human label for a coding provider: the agent's product name, the same as
 * every other screen (lib/agentNames), short enough for a chip — "Claude",
 * not "Claude Code", the way the Sky's chain reads it. A user-defined CLI
 * reads as its id, capitalised. */
export function provLabel(name: string | null | undefined): string {
  if (!name) return "";
  return agentName(name).replace(/ Code$/, "");
}

/** "40s ago" / "6m ago" / "2h ago" / "3d ago" since `ts` (epoch seconds) —
 * THE relative-time formatter. `suffix` replaces " ago": "" for the bare "6m"
 * a status line wants ("working · 6m"), " old" for an item's age. `now` pins
 * the clock (epoch seconds; default the real one). A future `ts` reads 0s. */
export function relTime(ts: number, opts: { suffix?: string; now?: number } = {}): string {
  const suffix = opts.suffix ?? " ago";
  const [n, unit] = ladder((opts.now ?? Date.now() / 1000) - ts);
  return n + unit + suffix;
}

/** The one step from seconds to s / m / h / d, rounded down. */
function ladder(seconds: number): [number, "s" | "m" | "h" | "d"] {
  const secs = Math.max(0, Math.floor(seconds));
  if (secs < 60) return [secs, "s"];
  if (secs < 3600) return [Math.floor(secs / 60), "m"];
  if (secs < 86400) return [Math.floor(secs / 3600), "h"];
  return [Math.floor(secs / 86400), "d"];
}

const known = (at: number | null | undefined): at is number => typeof at === "number" && Number.isFinite(at) && at > 0;

/** How long something has waited, for a row: "now", "12 min", "1 h", "3 d";
 * "" when not known. `since` in epoch seconds, `now` in ms. */
export function sinceWords(since: number | null | undefined, now: number): string {
  if (!known(since)) return "";
  const [n, unit] = ladder(now / 1000 - since);
  return unit === "s" ? "now" : n + { m: " min", h: " h", d: " d" }[unit];
}

/** The same for a screen reader: "12 minutes", "1 hour". */
export function sinceSpoken(since: number | null | undefined, now: number): string {
  if (!known(since)) return "";
  const [n, unit] = ladder(now / 1000 - since);
  return unit === "s" ? "less than a minute" : n + { m: " minute", h: " hour", d: " day" }[unit] + (n === 1 ? "" : "s");
}

/** Compact millisecond countdown ("2h 11m" / "~7m"), rounded to the nearest
 * minute (min 1). Port of _queueRelTime from 060-prompt-queue.js — shared by
 * the queue tab and the usage-window reset labels. Distinct from relTime
 * above, which formats an epoch-seconds "X ago". */
export function fmtDurationShort(ms: number): string {
  const mm = Math.max(1, Math.round(ms / 60000));
  return mm >= 60 ? Math.floor(mm / 60) + "h " + (mm % 60) + "m" : "~" + mm + "m";
}

/** For Shortcut/provisioned branches show just the descriptive slug
 * (feature/sc-19827/scan-sms-… -> scan-sms-…). */
export function displayBranch(inst: Pick<Instance, "branch" | "program">): string {
  const full = inst.branch || "";
  let m = full.match(/^feature\/sc-\d+\/(.+)$/);
  if (m) return m[1];
  m = full.match(/^mindflock\/(.+)$/);
  if (m) return m[1];
  return full || inst.program || "";
}

export function humanSize(bytes: number): string {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  return (bytes / (1024 * 1024 * 1024)).toFixed(2) + " GB";
}

export function pathBasename(p: string): string {
  const s = (p || "").replace(/[\\/]+$/, "");
  const i = Math.max(s.lastIndexOf("/"), s.lastIndexOf("\\"));
  return i >= 0 ? s.slice(i + 1) : s;
}

/** The first non-empty line of a text, trimmed ("" for none) — how a
 * session's create task reads on one line. */
export function firstLine(text: string | null | undefined): string {
  for (const l of String(text || "").split("\n")) {
    const t = l.trim();
    if (t) return t;
  }
  return "";
}
