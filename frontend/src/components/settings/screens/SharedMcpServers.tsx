/** Settings › Agent teams › Shared tools › Shared MCP servers (rows in that
 * ui/Card).
 *
 * Every agent window normally starts its own copy of every MCP server in the
 * user's Claude config. A server switched on here runs ONCE per machine in
 * MindFlock's bridge (backend.mcp.bridge) and every window connects to that
 * copy instead — bound to `general.mcp_shared_servers`, read at launch, so a
 * change applies to each session's next (re)launch. Off by default: a server
 * that works on its launch folder or keeps per-client state behaves
 * differently when shared, and the row's caution line says so. */

import { useCallback, useEffect, useState } from "react";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { useSettings } from "../useSettings";
import { InfoTip } from "../../InfoTip";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";

/** One row of GET /api/settings/mcp-shared (backend.providers.claude_mcp.list_servers). */
export interface McpServerRow {
  name: string;
  transport: string;
  command: string;
  shareable: boolean;
  caution: string;
  reason: string;
  shared: boolean;
}

interface BridgeUpstream {
  name: string;
  pid: number | null;
  running: boolean;
  sessions: number;
  refused_requests?: Record<string, number>;
}

/** GET /api/settings/mcp-shared. */
export interface McpSharedInfo {
  available: boolean;
  servers: McpServerRow[];
  shared: string[];
  bridge: { running: boolean; sessions?: number; upstreams: BridgeUpstream[]; log_dir?: string };
}

export function SharedMcpServers() {
  const s = useSettings();
  const [info, setInfo] = useState<McpSharedInfo | null>(null);
  const [failed, setFailed] = useState(false);
  const stored = s.get("general", "mcp_shared_servers");
  const shared = Array.isArray(stored) ? (stored as string[]) : [];

  const load = useCallback(() => {
    api<McpSharedInfo>("/api/settings/mcp-shared")
      .then((r) => {
        setInfo(r || null);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  const toggle = async (name: string, on: boolean) => {
    const next = shared.filter((n) => n !== name);
    if (on) next.push(name);
    // A failed save is already toasted; don't follow it with "shared".
    if (!(await s.saveField("general", "mcp_shared_servers", next))) return;
    toast(
      on
        ? `${name} shared — from each session's next launch`
        : `${name} back to one copy per window — from each session's next launch`
    );
    load();
  };

  return (
    <SharedMcpServersView info={info} failed={failed} shared={shared} onToggle={toggle} />
  );
}

/** The rows themselves, from a GET /api/settings/mcp-shared payload (`null`
 * while loading) — pure, so they render in tests. They sit in the Shared
 * tools card: a head row, then a row with a switch per server. */
export function SharedMcpServersView({
  info,
  failed,
  shared,
  onToggle,
}: {
  info: McpSharedInfo | null;
  failed: boolean;
  shared: string[];
  onToggle: (name: string, on: boolean) => void;
}) {
  const upstream = (name: string) => info?.bridge?.upstreams?.find((u) => u.name === name);
  const status = failed
    ? "Couldn't read your MCP servers."
    : info === null
      ? "Reading your MCP servers…"
      : !info.available
        ? "Off on this computer: MindFlock was started with MINDFLOCK_MCP_SHARE=0, or this system can't share them."
        : info.servers.length === 0
          ? "No MCP servers in your Claude config."
          : "";

  return (
    <>
      <Row
        id="orch-shared-mcp"
        className={info && !info.available ? "mcp-share-unavailable" : info && info.servers.length === 0 ? "mcp-share-empty" : undefined}
        label={
          <>
            Shared MCP servers
            <InfoTip>
              Every agent window starts its own copy of each MCP server in your Claude config — often hundreds of MB per
              window. A server switched on here runs once on this machine and every session connects to that copy.
              Applies on each session's next launch; needs Allow workers to be on.
            </InfoTip>
          </>
        }
        help={status || "Run each of your MCP servers once for every session, to save memory"}
      />
      {info &&
        info.servers.map((row) => {
          const on = shared.includes(row.name);
          const up = upstream(row.name);
          const refused = Object.keys(up?.refused_requests || {});
          const help = !row.shareable
            ? row.reason
            : on && refused.length > 0
              ? `It asked the client for ${refused.join(", ")}, which a shared copy can't answer — switch it off.`
              : on && up?.running
                ? `Running once (pid ${up.pid}) for ${up.sessions} session${up.sessions === 1 ? "" : "s"}.`
                : row.caution || "One copy for every session instead of one per window.";
          return (
            <div className="mcp-share-row set-agents-sub" key={row.name} data-mcp-server={row.name}>
              <Row
                label={
                  <>
                    {row.name} <span className="muted mcp-share-cmd">{row.command}</span>
                  </>
                }
                help={help}
              >
                <Switch
                  label={`Share ${row.name} across sessions`}
                  checked={on && row.shareable}
                  disabled={!row.shareable || !info.available}
                  onChange={(v) => onToggle(row.name, v)}
                />
              </Row>
            </div>
          );
        })}
    </>
  );
}
