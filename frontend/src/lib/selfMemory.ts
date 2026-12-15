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
  rss_mb: number;
  pss_mb?: number | null;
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
  const top = Math.max(1, ...comps.map((c) => c.rss_mb || 0));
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
    return {
      key: c.id,
      id: c.id,
      label: c.label,
      sub: flagged ? c.why || c.state : "budget " + fmtMb(c.budget_mb) + cpu,
      value: fmtMb(c.rss_mb),
      frac: (c.rss_mb || 0) / top,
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
