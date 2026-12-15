/** MindFlock's own memory (`GET /api/self/memory`, backend core/self_watch):
 * what each process MindFlock started holds — its server, the shared MCP
 * servers, the ticket pipeline, tmux… — against a budget per kind, and the
 * one-click fixes. Pure model + the two actions; the Mem gauge's popover
 * draws it (components/usage/SelfMemory), the bell and Decisions carry its
 * asks (an outbox `helper_memory` row: components/outbox). */

import { api } from "../api/client";
import { fmtMb } from "./sessionMemory";
import { toast } from "./toast";
import { errMsg } from "./format";

export interface SelfCall {
  state: "running" | "abandoned";
  method?: string;
  tool?: string;
  client?: string;
  title?: string;
  age_s?: number;
}

export interface SelfComponent {
  id: string;
  kind: string;
  name?: string;
  label: string;
  /** What it holds — what stopping it would free: RSS (PSS near its
   * budget) + swap, or its scope's own count. Judged on. */
  mb?: number;
  rss_mb: number;
  swap_mb?: number;
  pss_mb?: number | null;
  /** Being slowed at its soft ceiling right now. */
  throttled?: boolean;
  cpu_pct?: number | null;
  age_s?: number | null;
  count?: number;
  children?: number;
  budget_mb: number;
  state: "ok" | "over" | "growing" | "holding";
  why?: string;
  restartable?: boolean;
  ceiling_mb?: number;
  busy?: boolean;
  calls?: SelfCall[];
}

export interface SelfMemory {
  on?: boolean;
  total_mb?: number;
  own_mb?: number;
  agents_mb?: number;
  components?: SelfComponent[];
  events?: Array<{ at: number; id: string; action: string; detail?: string }>;
  at?: number;
  /** Why the watch only measures, or stopped ("" when it acts). */
  stopped?: string;
  /** Quiet lines: a restart that keeps failing ("Couldn't restart aws: …"). */
  notes?: string[];
}

/** The lines under the rows: why the watch isn't acting, then any notes. */
export function selfNotes(data: SelfMemory | null | undefined): string[] {
  if (!data) return [];
  return [data.stopped || "", ...(data.notes || [])].filter((x) => !!x);
}

export interface SelfRow {
  key: string;
  id: string;
  label: string;
  /** Under the label: why it is flagged, else its budget. */
  sub: string;
  value: string;
  frac: number;
  tone: "" | "warn" | "crit";
  /** The Restart this row offers, or null. */
  restart: null | { label: string; tip: string; server: boolean };
}

const TONE: Record<string, SelfRow["tone"]> = { over: "crit", growing: "warn", holding: "warn" };

/** The rows, biggest first, as the server sent them. Restart is offered on a
 * shared server (the next call brings it back) and, only when it is flagged,
 * on MindFlock's own server. */
export function selfRows(data: SelfMemory | null | undefined): SelfRow[] {
  const comps = data?.components || [];
  const held = (c: SelfComponent) => (typeof c.mb === "number" ? c.mb : c.rss_mb || 0);
  const top = Math.max(1, ...comps.map(held));
  return comps.map((c) => {
    const flagged = c.state && c.state !== "ok";
    const busy = c.kind === "shared" && c.busy;
    let restart: SelfRow["restart"] = null;
    if (c.restartable && c.kind === "shared")
      restart = {
        label: "Restart",
        server: false,
        tip: busy
          ? "A call is running on it — restarting stops that call; the next one starts it again"
          : "Stop it now; the next call starts a fresh copy",
      };
    else if (c.restartable && c.kind === "server" && flagged)
      restart = { label: "Restart MindFlock", server: true, tip: "Restart the MindFlock server; open views reconnect" };
    const cpu = typeof c.cpu_pct === "number" ? " · CPU " + Math.round(c.cpu_pct) + "%" : "";
    const swap = (c.swap_mb || 0) >= 1 ? " · " + fmtMb(c.swap_mb || 0) + " in swap" : "";
    return {
      key: c.id,
      id: c.id,
      label: c.label,
      sub: flagged ? c.why || c.state : "budget " + fmtMb(c.budget_mb) + swap + cpu,
      value: fmtMb(held(c)),
      frac: held(c) / top,
      tone: TONE[c.state] || "",
      restart,
    };
  });
}

/** The section's last line: everything MindFlock runs itself, against the agents. */
export function selfTotalLine(data: SelfMemory | null | undefined): string {
  if (!data?.components?.length) return "";
  const own = fmtMb(data.own_mb || 0);
  const agents = data.agents_mb ? "; agents and their jobs hold " + fmtMb(data.agents_mb) : "";
  const off = data.on === false ? ". Restarting by itself is off (Settings → General)" : "";
  return "MindFlock's own helpers hold " + own + agents + off + ".";
}

/** "Restart it": a shared server through the watch, MindFlock itself through
 * its own restart. Says what happened in a toast. */
export async function restartSelf(row: Pick<SelfRow, "id" | "label" | "restart">): Promise<boolean> {
  try {
    if (row.restart?.server) {
      await api("/api/server/restart", { method: "POST", json: { keep_mode: true } });
      toast("Restarting MindFlock…");
    } else {
      await api("/api/self/restart/" + encodeURIComponent(row.id), { method: "POST" });
      toast("Restarted " + row.label);
    }
    return true;
  } catch (e) {
    toast("Couldn't restart " + row.label + ": " + errMsg(e));
    return false;
  }
}

/** "Leave it alone": no ask about it until it grows by half again. */
export async function leaveSelf(id: string, label: string): Promise<boolean> {
  try {
    await api("/api/self/leave/" + encodeURIComponent(id), { method: "POST" });
    toast("Leaving " + label + " alone");
    return true;
  } catch (e) {
    toast("Couldn't do that: " + errMsg(e));
    return false;
  }
}

async function answer(path: string, done: string, json?: unknown): Promise<boolean> {
  try {
    await api(path, { method: "POST", json });
    toast(done);
    return true;
  } catch (e) {
    toast("Couldn't do that: " + errMsg(e));
    return false;
  }
}

/** "Allow it": a server that settles above its allowance may hold that. */
export function allowSelf(id: string, label: string, mb?: number | null): Promise<boolean> {
  return answer("/api/self/allow/" + encodeURIComponent(id), mb ? label + " may hold up to " + fmtMb(mb) : "Allowed " + label);
}

/** "Keep restarting it": MindFlock goes on restarting it when it is idle. */
export function keepSelf(id: string, label: string): Promise<boolean> {
  return answer("/api/self/keep/" + encodeURIComponent(id), "MindFlock keeps restarting " + label + " when it holds too much");
}

/** "Change the allowance": this server's own budget, in MB. */
export function budgetSelf(id: string, label: string, mb: number): Promise<boolean> {
  return answer("/api/self/budget/" + encodeURIComponent(id), label + " may hold up to " + fmtMb(mb), { mb });
}

/** A typed allowance in MB, or null when it is not one the server takes. */
export function allowanceMb(text: string): number | null {
  const n = Math.round(Number(text));
  return Number.isFinite(n) && n >= 64 && n <= 1024 * 1024 ? n : null;
}
