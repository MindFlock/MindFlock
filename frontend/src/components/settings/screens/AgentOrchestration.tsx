/** Settings › Agent teams (key "orchestration", SPEC §9.3), on ui/Card +
 * ui/Row: what an agent may do with the rest of the flock through the
 * MindFlock MCP, and how far it may fan out.
 *
 *   Workers       Allow workers (the MCP switch) · Workers per session ·
 *                 Workers in all · Close workers when they're done (+ the
 *                 minutes they stay open); More options: Let the agent place
 *                 each prompt · Workers request · Workers model · Switch to
 *                 the next model when one runs out · How deep workers can nest
 *   Shared tools  everything under More options (judge 2 N10: the MCP and
 *                 hook rows frightened a newcomer up front): Sessions an
 *                 agent may manage (the MCP scope) · Shared MCP servers
 *                 (SharedMcpServers) · Checks before a start or a prompt
 *                 (GuardHooks, with their own Save and Undo)
 *
 * A setting a server environment variable rules is drawn as it applies and
 * locked, "Locked" on it and the reason as its one line (judge 2 N10: Allow
 * workers showed on beside "Off for now").
 *
 * The spawn caps are guard-rails the server applies at each spawn
 * (backend.web.core.lineage), read per request, so a change applies to the
 * next spawn — no relaunch. An env var (MINDFLOCK_MAX_*) set on the server
 * still wins; the row says so. The MCP switch and its scope are read at
 * launch, so they apply to each session's next (re)launch. */

import { useEffect, useState } from "react";
import {
  ASK_WORKERS_KEYS,
  DEFAULT_WORKERS_MODEL,
  DEFAULT_WORKERS_TEMPLATE,
  FLOCK_KEYS,
} from "../../../lib/workersRequest";
import { useConfig } from "../../../state/queries";
import type { OrchestrationCap } from "../../../api/types";
import { useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Card } from "../../ui/Card";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { SettingNumberRow, SettingTextRow, storedOn } from "../rows";
import { ENV_CHIP } from "../kit/ScopeChip";
import { GuardHooks } from "./GuardHooks";
import { SharedMcpServers } from "./SharedMcpServers";
import "./agents.css";

export function AgentOrchestration(_: ScreenProps) {
  return (
    <>
      <Card
        title="Workers"
        sub="Sessions a session starts for parts of its task"
        id="orch-workers-card"
        more={{
          summary: "Where each prompt goes, the workers request and model, how deep workers nest",
          count: 4,
          children: (
            <>
              <WorkersRows />
              <CapRow
                cap="max_spawn_depth"
                field="agent_max_spawn_depth"
                label="How deep workers can nest"
                hint="1: only your sessions start workers; 2: their workers may too"
              />
            </>
          ),
        }}
      >
        <AgentMcpRows />
        <CapRow cap="max_children" field="agent_max_children" label="Workers per session" hint="Most workers one session may have running" />
        <CapRow cap="max_spawned" field="agent_max_spawned" label="Workers in all" hint="Most workers running at the same time, all sessions together" />
        <AutoCloseRows />
      </Card>
      <Card
        title="Shared tools"
        sub="What agents may do to other sessions, and the tool servers they share. You rarely need to change these."
        id="orch-shared-tools"
        more={{
          summary: "Which sessions an agent may manage, shared tool servers, your own checks",
          count: 3,
          children: (
            <>
              <AgentMcpScopeRow />
              <SharedMcpServers />
              <GuardHooks />
            </>
          ),
        }}
      />
    </>
  );
}

/** The workers request: a template (`{model}` becomes "Workers model") the
 * server fills in and serves as `/api/config` → `flock.request`. Empty means
 * the default (shown as the placeholder). Saved on blur (still under
 * `general`, where the server reads it); the row marks "✓ Saved", a failure
 * toasts and re-syncs. */
function WorkersRows() {
  const s = useSettings();
  const stored = s.get("general", "workers_request");
  const display = typeof stored === "string" ? stored : "";
  const [value, setValue] = useState(display);
  useEffect(() => setValue(display), [display]);
  // Unset reads as on (settings.GeneralSettings.workers_decide).
  const decide = storedOn(s.get("general", "workers_decide"), true);
  return (
    <>
      <Row
        setting="general.workers_decide"
        id="orch-workers-decide"
        className="workers-decide-row"
        label={
          <>
            Let the agent decide where each prompt goes
            <InfoTip>
              With "Workers on every prompt" on ({FLOCK_KEYS}), keep sending ideas to one session: its agent does a
              small follow-up itself, splits a big one across workers and merges them back, and starts a separate idea
              as its own session on its own branch, off the base branch. Off: every prompt asks for workers.
            </InfoTip>
          </>
        }
        help="Here, across workers, or as a new session"
      >
        <span data-group="general" data-field="workers_decide">
          <Switch checked={decide} onChange={(on) => void s.saveField("general", "workers_decide", on)} />
        </span>
      </Row>
      <div className="ui-row set-agents-textarea-row" id="orch-workers" data-ui-row="">
        <div className="ui-row-text">
          <div className="ui-row-head">
            <label className="ui-row-label" htmlFor="orch-workers-request">
              Workers request
            </label>
            <InfoTip>
              What "Ask for workers once" types ({ASK_WORKERS_KEYS}), and how "Workers on every prompt" asks for workers
              ({FLOCK_KEYS}) — every time, or when the agent decides a prompt needs them. <code>{"{model}"}</code>{" "}
              becomes the model below; empty uses the default.
            </InfoTip>
          </div>
          <p className="ui-row-help">What a session is told when you want it to use workers</p>
        </div>
        <textarea
          id="orch-workers-request"
          className="workers-request"
          data-group="general"
          data-field="workers_request"
          rows={4}
          spellCheck={false}
          placeholder={DEFAULT_WORKERS_TEMPLATE}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onBlur={() => {
            if (value !== display) void s.saveField("general", "workers_request", value);
          }}
        />
      </div>
      <SettingTextRow
        id="orch-workers-model"
        group="general"
        field="workers_model"
        placeholder={DEFAULT_WORKERS_MODEL}
        label="Workers model"
        help="The model the workers request names"
      />
    </>
  );
}

/** The switch's words (exported for tests). */
export const AUTO_CLOSE_LABEL = "Close workers when they're done";
export const AUTO_CLOSE_NOTE =
  "A worker an agent started closes by itself once it has reported done, sits idle, and its work is merged, or pushed or in an open PR (its parent session then carries the PR). It stays in Recently closed.";

/** Finished workers close themselves (backend core/auto_close.py): ON by
 * default (unset reads as on, `general.auto_close_children`), after
 * `general.auto_close_grace_minutes` (empty = 10). Blocked workers, unmerged
 * work and anything you are looking at stay open; a session's ⋯ → Keep open
 * opts one out. */
function AutoCloseRows() {
  const s = useSettings();
  const on = storedOn(s.get("general", "auto_close_children"), true);
  return (
    <>
      <Row
        setting="general.auto_close_children"
        id="orch-auto-close"
        label={
          <>
            {AUTO_CLOSE_LABEL}
            <InfoTip>
              {AUTO_CLOSE_NOTE} Blocked workers, unpushed work, a worker with a wakeup scheduled and a worker you have open
              stay. Turn it off for one worker from its More menu: Keep open.
            </InfoTip>
          </>
        }
        help="Once it reported done and its work is merged, pushed or in a PR"
      >
        <span data-group="general" data-field="auto_close_children">
          <Switch checked={on} onChange={(v) => void s.saveField("general", "auto_close_children", v)} />
        </span>
      </Row>
      {on && (
        <SettingNumberRow
          id="orch-auto-close-grace"
          group="general"
          field="auto_close_grace_minutes"
          unit="min"
          default={10}
          label="A finished worker stays open"
          help="Time for its lead to read it; typing into it keeps it open"
        />
      )}
    </>
  );
}

/** One spawn cap: a number over `general.<field>` (blank = the built-in
 * default), and what applies now — including when a server env var
 * overrides the box. */
function CapRow({
  cap,
  field,
  label,
  hint,
}: {
  cap: "max_children" | "max_spawn_depth" | "max_spawned";
  field: string;
  label: string;
  hint: string;
}) {
  const { data: config } = useConfig();
  const now: OrchestrationCap | undefined = config?.caps?.orchestration?.[cap];
  const env = now && now.source === "env";
  return (
    <SettingNumberRow
      id={"orch-cap-" + cap}
      className="orch-cap-row"
      group="general"
      field={field}
      default={now ? now.default : undefined}
      // Ruled by the server's environment: the value that applies, locked,
      // with the reason as the row's line (judge 2 N10).
      locked={env ? now.value : undefined}
      chips={env ? [ENV_CHIP] : undefined}
      label={label}
      help={env ? envReason(now.env, now.value) : hint}
    />
  );
}

/** The one line on a locked row: what applies and why. */
export function envReason(env: string, value: string | number): string {
  return `${value} for now: MindFlock was started with ${env}=${value}. Start it without that to change this here.`;
}

/** The scope picker's options. "" is the server's default (`children`: its
 * workers); stored only when the user picks something else
 * (settings.GeneralSettings). */
export const AGENT_MCP_SCOPE_OPTIONS = [
  { value: "", label: "Default (its workers)" },
  { value: "children", label: "Its workers — manage only sessions it started" },
  { value: "readonly", label: "Read-only — look and check its inbox, no messaging" },
  { value: "all", label: "All — manage any session" },
];

/** The picker's id for the "" option (a picker item needs a non-empty id). */
const SCOPE_DEFAULT_ID = "default";

/** MindFlock MCP auto-attach: every Claude / Codex session's CLI is launched
 * with the MindFlock MCP server, so its agent can list the flock, message other
 * sessions and spawn / steer workers. Unset reads as on (see
 * settings.GeneralSettings.agent_mcp). Read at LAUNCH, so it applies to each
 * session's next (re)launch — a running agent keeps the tools it started
 * with. */
function AgentMcpRows() {
  const s = useSettings();
  const { data: config } = useConfig();
  const on = storedOn(s.get("general", "agent_mcp"), true);
  // The server's MINDFLOCK_AGENT_MCP=0 wins over this switch: drawn off and
  // locked, with the reason (judge 2 N10: it showed on beside "Off for now").
  // `=== false` so an older server (no agent_mcp cap) is not reported as
  // overriding anything.
  const envOff = config?.caps?.agent_mcp?.enabled === false;
  const providers = config?.caps?.agent_mcp?.providers;
  // Provider ids are lower-case ("claude"); the sentence names products.
  const clis =
    providers && providers.length
      ? providers.map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(" and ")
      : "Claude and Codex";
  return (
    <Row
      setting="general.agent_mcp"
      id="orch-allow-workers"
      className="agent-mcp-row"
      chips={envOff ? [ENV_CHIP] : undefined}
      label={
        <>
          Allow workers
          <InfoTip>
            Gives each {clis} session MindFlock's tools, so its agent can see the other sessions, message them, and
            start and steer worker sessions of its own. Applies on each session's next start; running agents keep what
            they started with. For scripts: this is MindFlock's MCP server, general.agent_mcp.
          </InfoTip>
        </>
      }
      help={
        envOff
          ? AGENT_TOOLS_OFF
          : "A lead can start, message and steer helpers for parts of its task"
      }
    >
      {/* saveField marks "✓ Saved" by the switch once the save lands (a
          failed save says so instead); no second toast up front. */}
      <Switch checked={on && !envOff} disabled={envOff} onChange={(v) => void s.saveField("general", "agent_mcp", v)} />
    </Row>
  );
}

/** Allow workers, while this run of MindFlock has them turned off: in plain
 * words; the variable's name is only in the "for scripts" line (newcomer
 * judge 5, finding 7). */
export const AGENT_TOOLS_OFF = "Off for now: this run of MindFlock was started with workers turned off. Start it again normally to turn this on. For scripts: MINDFLOCK_AGENT_MCP=0.";

/** How far an agent may MANAGE other sessions through the MCP (answer their
 * prompts, kill them, re-parent them). Seeing the other sessions and
 * messaging are allowed in every scope except read-only. */
function AgentMcpScopeRow() {
  const s = useSettings();
  const raw = s.get("general", "agent_mcp_scope");
  const value = typeof raw === "string" ? raw : "";
  return (
    <Row
      setting="general.agent_mcp_scope"
      id="orch-agent-mcp-scope"
      label={
        <>
          Sessions an agent may manage
          <InfoTip>
            How far an agent may manage other sessions through the MCP: answer their prompts, close them, re-parent them.
            Applies on each session's next launch. A guard-rail, not a security boundary.
          </InfoTip>
        </>
      }
      help="Its own workers, any session, or none: look only"
    >
      <span data-group="general" data-field="agent_mcp_scope">
        <Picker
          label="Sessions an agent may manage"
          value={value || SCOPE_DEFAULT_ID}
          items={AGENT_MCP_SCOPE_OPTIONS.map((o) => ({ id: o.value || SCOPE_DEFAULT_ID, label: o.label }))}
          onChange={(v) => void s.saveField("general", "agent_mcp_scope", v === SCOPE_DEFAULT_ID ? "" : v)}
        />
      </span>
    </Row>
  );
}
