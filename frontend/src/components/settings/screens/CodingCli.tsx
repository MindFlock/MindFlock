/** Settings › Agents (key "coding", SPEC §9.3), on ui/Card + ui/Row:
 *
 *   Default agent           a tile per agent: its own logo (a grey monogram
 *                           when it has none, ui/AgentLogo), its name and its
 *                           state (Signed in · Installed · sign in · not
 *                           installed). Claude Code, Codex, Gemini CLI and
 *                           opencode show; "Show all 44" lists the rest. A
 *                           tile of an installed agent makes it the default;
 *                           any tile shows that agent's card under the tiles
 *                           (components/setup/AgentCard, the same card as
 *                           Health, Installed agents and the Setup checklist:
 *                           Install → Sign in → Test).
 *   How new sessions start  Ask before it acts (on, Recommended: OD-10) ·
 *                           Start in plan mode · Sessions running at once
 *                           (This computer); More options: ticket sessions at
 *                           once (set in Incoming work), where workers' limits
 *                           are, and Keep usage windows warm.
 *
 * "Ask before it acts" replaces the skip-permissions chip: it is stored where
 * that chip wrote, in each agent's extra flags (`coding_cli.default_launch_args`,
 * a name -> flags map re-sent whole on every edit). Off adds each installed
 * agent's own skip flag; on takes every skip flag out. "Start in plan mode"
 * does the same with the plan flag of the agents that have one. Each agent's
 * flags are edited in its row under Installed agents (AgentFlagsField, here,
 * beside the words and the save). */

import { SKIP_PERMS_LABEL, SKIP_PERMS_TITLE } from "../../../lib/vocab";
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { Json } from "../../../api/types";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import { useAutosave } from "../../intake/autosave";
import { agentName } from "../../../lib/agentNames";
import { openSettings } from "../../../lib/openSettings";
import { putSettingsDoc, queryClient } from "../../../state/queries";
import { useSettings } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { revealInSettings } from "../../palette/settingsSearch";
import { AgentCard } from "../../setup/AgentCard";
import { refreshSetup, useSetup } from "../../setup/useSetup";
import { agentTiles, stateWords, type AgentTile } from "../../firstrun/StepAgent";
import { SESSIONS_AT_ONCE_HINT } from "../../../lib/waitWhy";
import { Icon } from "../../../icons";
import { InfoTip } from "../../InfoTip";
import { AgentLogo } from "../../ui/AgentLogo";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { SettingNumberRow, SwitchRow } from "../rows";
import { openIntakeAt } from "./SetInIntake";
import "./agents.css";

/** The flags field's example, per agent: a harmless flag that agent really
 * takes — never a permission-skipping one, which as grey placeholder text
 * read as if it were already set. */
export const FLAG_EXAMPLES: Record<string, string> = {
  claude: "e.g. --model opus",
  codex: "e.g. --search",
  antigravity: "e.g. --sandbox",
  aider: "e.g. --no-auto-commits",
};

/** Flags that let an agent act without asking (each agent's "skip
 * permissions" flag: claude/agy, codex, aider, opencode). The registry's own
 * `skip_perms_flag` of every agent counts too (skipFlagsOf). */
export const SKIP_PERMISSION_FLAGS = [
  "--dangerously-skip-permissions",
  "--dangerously-bypass-approvals-and-sandbox",
  "--yes-always",
  "--auto",
];

/** The plan flag of each agent that has a plan mode ("Start in plan mode"). */
export const PLAN_FLAGS: Readonly<Record<string, string>> = {
  claude: "--permission-mode plan",
};

/** The warning's words, for every place that says a flag skips asking:
 * the label says it is a risk, the tooltip says what it does. One source:
 * lib/vocab (the New dialog's chips use it too). */
export const SKIP_PERMISSIONS_LABEL = SKIP_PERMS_LABEL;
export const SKIP_PERMISSIONS_TIP = SKIP_PERMS_TITLE;

/** The words of "Ask before it acts" (OD-10: on, and Recommended). */
export const ASK_LABEL = "Ask before it acts";
export const ASK_HELP = "The agent asks before it runs commands or edits files";
export const PLAN_LABEL = "Start in plan mode";

/** The agents the Default agent card shows before "Show all" (SPEC §9.3). */
export const FEATURED_AGENTS = ["claude", "codex", "gemini", "opencode"] as const;

/** The flags `flags` holds, as tokens. */
function tokensOf(flags: string): string[] {
  return (flags || "").split(/\s+/).filter(Boolean);
}

/** Where the token run `seq` starts in `tokens`, or -1. */
function seqAt(tokens: string[], seq: string[]): number {
  if (!seq.length) return -1;
  for (let i = 0; i + seq.length <= tokens.length; i++) if (seq.every((t, j) => tokens[i + j] === t)) return i;
  return -1;
}

/** Whether `flags` holds the flag `flag` (one or more tokens). */
export function hasFlag(flags: string, flag: string): boolean {
  return seqAt(tokensOf(flags), tokensOf(flag)) >= 0;
}

/** `flags` with `flag` added at the end, or every copy of it taken out. */
export function withFlag(flags: string, flag: string, on: boolean): string {
  let tokens = tokensOf(flags);
  const seq = tokensOf(flag);
  if (!seq.length) return tokens.join(" ");
  for (let i = seqAt(tokens, seq); i >= 0; i = seqAt(tokens, seq)) tokens = [...tokens.slice(0, i), ...tokens.slice(i + seq.length)];
  if (on) tokens = [...tokens, ...seq];
  return tokens.join(" ");
}

export function skipsPermissions(flags: string, extra: readonly string[] = []): boolean {
  const tokens = tokensOf(flags);
  return [...SKIP_PERMISSION_FLAGS, ...extra].some((f) => f && seqAt(tokens, tokensOf(f)) >= 0);
}

export function flagsPlaceholder(provider: string): string {
  return FLAG_EXAMPLES[(provider || "").trim().toLowerCase()] || "";
}

/** One agent as the launch-flag switches see it. */
export interface FlagAgent {
  name: string;
  installed: boolean;
  /** The registry's skip-permissions flag ("" = it has none). */
  skip: string;
}

/** The skip flags any agent of `agents` declares, beyond the known ones. */
export function skipFlagsOf(agents: readonly FlagAgent[]): string[] {
  return agents.map((a) => a.skip).filter(Boolean);
}

/** The agents whose saved flags skip asking (by name, in map order). */
export function agentsThatSkip(map: Readonly<Record<string, string>>, agents: readonly FlagAgent[]): string[] {
  const extra = skipFlagsOf(agents);
  return Object.keys(map).filter((name) => skipsPermissions(map[name], extra));
}

/** "Ask before it acts" from the saved flags: on unless some agent's flags
 * skip asking. Unset (no flags at all) is on, the OD-10 default. */
export function asksBeforeActing(map: Readonly<Record<string, string>>, agents: readonly FlagAgent[]): boolean {
  return agentsThatSkip(map, agents).length === 0;
}

/** The flags map after "Ask before it acts" is turned `ask`: on takes every
 * skip flag out of every agent's flags; off adds each installed agent's own
 * skip flag. An agent left with no flags drops out of the map. */
export function setAskBeforeActing(
  map: Readonly<Record<string, string>>,
  agents: readonly FlagAgent[],
  ask: boolean
): Record<string, string> {
  const out: Record<string, string> = { ...map };
  if (ask) {
    const all = [...SKIP_PERMISSION_FLAGS, ...skipFlagsOf(agents)];
    for (const name of Object.keys(out)) for (const f of all) out[name] = withFlag(out[name], f, false);
  } else {
    for (const a of agents) if (a.installed && a.skip) out[a.name] = withFlag(out[a.name] || "", a.skip, true);
  }
  for (const name of Object.keys(out)) if (!out[name]) delete out[name];
  return out;
}

/** "Start in plan mode" from the saved flags: on when every installed agent
 * that has a plan mode starts in it (and at least one has). */
export function startsInPlanMode(map: Readonly<Record<string, string>>, agents: readonly FlagAgent[]): boolean {
  const planners = agents.filter((a) => a.installed && PLAN_FLAGS[a.name]);
  const names = planners.length ? planners.map((a) => a.name) : Object.keys(PLAN_FLAGS).filter((n) => map[n]);
  return names.length > 0 && names.every((n) => hasFlag(map[n] || "", PLAN_FLAGS[n]));
}

/** The flags map after "Start in plan mode" is turned `on`. */
export function setPlanMode(map: Readonly<Record<string, string>>, on: boolean): Record<string, string> {
  const out: Record<string, string> = { ...map };
  for (const name of Object.keys(PLAN_FLAGS)) out[name] = withFlag(out[name] || "", PLAN_FLAGS[name], on);
  for (const name of Object.keys(out)) if (!out[name]) delete out[name];
  return out;
}

/** The saved flags map (`coding_cli.default_launch_args`), never null. */
export function launchArgsOf(v: unknown): Record<string, string> {
  if (!v || typeof v !== "object" || Array.isArray(v)) return {};
  const out: Record<string, string> = {};
  for (const [k, x] of Object.entries(v as Record<string, unknown>)) if (typeof x === "string" && x.trim()) out[k] = x;
  return out;
}

/** Save the whole flags map (re-sent whole, so saving one agent's flags never
 * wipes another's), and mark "✓ Saved" by `from`. False when it failed (the
 * server's reason is toasted). */
export async function saveLaunchArgs(map: Record<string, string>, from?: Element | null): Promise<boolean> {
  try {
    const r = await api<{ settings?: Json }>("/api/settings", {
      json: { coding_cli: { default_launch_args: map } },
    });
    if (r?.settings) putSettingsDoc(r.settings);
    // "Saved" by the row, like every other field here.
    if (!flashSaved(from ?? document.getElementById("default-launch-args-input"))) toast("Saved launch flags");
    return true;
  } catch (err) {
    // The server's reason, like every other "Save failed" in Settings.
    toast("Save failed: " + ((err as Error)?.message || "launch flags"));
    return false;
  }
}

interface ManagedRow {
  name: string;
  skip_perms_flag?: string;
  resume_flag?: string;
  source?: string;
  editable?: boolean;
  aliases?: string[];
  command?: string;
  binary_path?: string;
  launch_args?: string[];
}

/** `/api/providers/manage`: every agent's registry flags (skip, resume). One
 * query for this screen, Installed agents and the first run's last step. */
export const MANAGE_KEY = ["providers-manage"] as const;
export function useManagedProviders() {
  return useQuery(
    {
      queryKey: MANAGE_KEY,
      queryFn: () => api<{ providers?: ManagedRow[] }>("/api/providers/manage"),
      staleTime: 60_000,
    },
    queryClient
  );
}

interface Provider {
  name: string;
  aliases?: string[];
  command?: string;
  installed: boolean;
  path?: string;
}

/** The agent a link asked Agents to show ("" = none) — read once, when the
 * screen next mounts. */
const agentsFocus = { provider: "" };

/** Settings → Agents with `provider`'s card showing — its install and sign-in
 * steps. A session whose agent isn't installed goes here: the Setup checklist
 * only checks the DEFAULT agent. */
export function openAgentSettings(provider: string): void {
  agentsFocus.provider = provider;
  openSettings("coding");
}

/** The tiles the Default agent card shows before "Show all": the featured
 * four, then the default when it is another agent, so the pick is never
 * hidden. Pure, for the test. */
export function featuredTiles(tiles: readonly AgentTile[], selected: string, focus = ""): AgentTile[] {
  const out: AgentTile[] = [];
  for (const name of FEATURED_AGENTS) {
    const t = tiles.find((x) => x.name === name);
    if (t) out.push(t);
  }
  for (const name of [selected, focus]) {
    const t = name ? tiles.find((x) => x.name === name) : undefined;
    if (t && !out.includes(t)) out.push(t);
  }
  return out;
}

/** "Show all 44": every agent MindFlock knows. */
export function showAllLabel(n: number): string {
  return "Show all " + n;
}

export function CodingCli({ gotoScreen }: ScreenProps) {
  return (
    <>
      <DefaultAgent gotoScreen={gotoScreen} />
      <HowSessionsStart gotoScreen={gotoScreen} />
    </>
  );
}

/** The Default agent card: the tiles, and the card of the agent in focus. */
function DefaultAgent({ gotoScreen }: { gotoScreen(name: string): void }) {
  const s = useSettings();
  const setup = useSetup();
  const [providers, setProviders] = useState<Provider[]>([]);
  const [selected, setSelected] = useState("");
  const [showAll, setShowAll] = useState(false);
  // A link that named an agent (openAgentSettings): its card, in focus.
  const [focusAgent] = useState(() => {
    const p = agentsFocus.provider;
    agentsFocus.provider = "";
    return p;
  });
  /** The agent whose card shows under the tiles; "" = the default's. */
  const [otherProvider, setOtherProvider] = useState(focusAgent);
  useEffect(() => {
    if (!focusAgent) return;
    const t = setTimeout(() => {
      document.getElementById("coding-agent-status")?.scrollIntoView?.({ block: "center" });
    }, 0);
    return () => clearTimeout(t);
  }, [focusAgent, providers.length]);

  useEffect(() => {
    (async () => {
      let provs: Provider[] = [];
      let saved = "";
      try {
        // Use /status (not /manage): it carries `installed`, and only an
        // installed CLI may be the default — you can't launch what isn't there.
        const [d, st] = await Promise.all([
          api<{ providers?: Provider[] }>("/api/providers/status"),
          api<{ settings?: { coding_cli?: { default_provider?: string } } }>("/api/settings"),
        ]);
        provs = d?.providers || [];
        const cc = st?.settings?.coding_cli;
        if (cc?.default_provider != null) saved = String(cc.default_provider).trim();
      } catch {
        /* providers/settings are optional */
      }
      setProviders(provs);
      // Candidate defaults are installed CLIs only. Map the saved raw command /
      // alias to an installed provider NAME.
      const installed = provs.filter((p) => p.installed);
      const lower = saved.toLowerCase();
      const match = installed.find(
        (p) =>
          (p.name || "").toLowerCase() === lower ||
          (p.aliases || []).some((a) => String(a).toLowerCase() === lower) ||
          String(p.command || "").toLowerCase() === lower
      );
      // If the stored default isn't installed, fall back to the first installed
      // CLI and PERSIST the correction, so the default is never a missing CLI.
      const value = match ? match.name : saved ? installed[0]?.name || "" : "";
      setSelected(value);
      if (saved && !match && value) {
        s.saveField("coding_cli", "default_provider", value);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Bumped after the default changes, so the agent's card re-reads it. */
  const [defaultSaved, setDefaultSaved] = useState(0);
  const pickProvider = (name: string) => {
    setSelected(name);
    setOtherProvider("");
    void s.saveField("coding_cli", "default_provider", name).then((ok) => {
      if (!ok) return;
      setDefaultSaved((n) => n + 1);
      void refreshSetup();
    });
  };

  const tiles = agentTiles(setup.data);
  const shown = showAll ? tiles : featuredTiles(tiles, selected, otherProvider);
  const focus = otherProvider && otherProvider !== selected ? otherProvider : selected;
  const pickTile = (t: AgentTile) => {
    const installed = t.state !== "missing" && t.state !== "installing" && t.state !== "failed";
    if (installed) pickProvider(t.name);
    else setOtherProvider(t.name);
  };

  return (
    <Card title="Default agent" sub="New sessions start with this agent" id="coding-default-agent">
      <div className="set-agents-tiles-wrap">
        {!setup.data ? (
          <p className="set-agents-note" role="status">
            {setup.isError ? "Couldn't look for coding agents." : "Looking for coding agents…"}
          </p>
        ) : (
          <div
            className={"fr-agents set-agents-tiles" + (showAll ? " fr-agents-all" : "")}
            role="radiogroup"
            aria-label="Default agent"
            data-tour="settings-default-agent"
          >
            {shown.map((t) => (
              <AgentTileButton key={t.name} tile={t} on={t.name === selected} onPick={() => pickTile(t)} />
            ))}
          </div>
        )}
        {tiles.length > FEATURED_AGENTS.length ? (
          <Button size="sm" variant="quiet" className="set-agents-more" icon={showAll ? "chev-u" : "chev-r"} onClick={() => setShowAll(!showAll)}>
            {showAll ? "Show fewer" : showAllLabel(tiles.length)}
          </Button>
        ) : null}
      </div>
      {/* The hidden field keeps the default where search and the legacy
          [data-group] wiring find it. */}
      <input type="hidden" id="default-provider-input" data-group="coding_cli" data-field="default_provider" value={selected} readOnly />
      {/* The agent in focus: the same card as Health and Installed agents
          (status, and its one next action: Install → Sign in → Test). */}
      {focus ? (
        <div className="set-agent-card coding-agent-status" id="coding-agent-status" data-focus={focus === selected ? "default" : "other"}>
          <AgentCard key={focus + ":" + defaultSaved} provider={focus} here="coding" gotoScreen={gotoScreen} />
        </div>
      ) : null}
    </Card>
  );
}

/** One tile: the agent's logo, its name, its state (colour only in the
 * status icon). The default is the checked one. */
function AgentTileButton({ tile, on, onPick }: { tile: AgentTile; on: boolean; onPick(): void }) {
  const w = tile.state === "missing" ? { text: "Install…", icon: undefined } : stateWords(tile);
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      className={"fr-agent set-agent-tile" + (on ? " is-on" : "")}
      data-agent={tile.name}
      data-state={tile.state}
      onClick={onPick}
    >
      <AgentLogo agent={tile.name} name={tile.label} size={22} decorative />
      <span className="fr-agent-name">{tile.label}</span>
      <span className="fr-agent-state">
        {w.icon ? <Icon name={w.icon} size={12} /> : null}
        {w.text}
      </span>
    </button>
  );
}

/** The agents as the launch-flag switches see them: every agent the status
 * lists, with the registry's skip flag. */
function useFlagAgents(): FlagAgent[] {
  const setup = useSetup();
  const managed = useManagedProviders().data?.providers || [];
  const skip = new Map(managed.map((m) => [m.name, m.skip_perms_flag || ""]));
  return agentTiles(setup.data).map((t) => ({
    name: t.name,
    installed: t.state !== "missing" && t.state !== "installing" && t.state !== "failed",
    skip: skip.get(t.name) || "",
  }));
}

/** How new sessions start: Ask before it acts, plan mode, how many at once. */
function HowSessionsStart({ gotoScreen }: { gotoScreen(name: string): void }) {
  const s = useSettings();
  const agents = useFlagAgents();
  const map = launchArgsOf(s.get("coding_cli", "default_launch_args"));
  const ask = asksBeforeActing(map, agents);
  const skipping = agentsThatSkip(map, agents).map(agentName);
  const plan = startsInPlanMode(map, agents);
  const planners = Object.keys(PLAN_FLAGS).map(agentName);
  return (
    <Card
      title="How new sessions start"
      id="coding-how-sessions-start"
      more={{
        summary: "Ticket sessions, workers' limits, keep usage windows warm",
        count: 4,
        children: (
          <>
            <Row
              id="coding-ticket-sessions-at-once"
              label="Ticket sessions at once"
              help="Auto-started ticket sessions have a limit of their own"
            >
              <Button size="sm" variant="quiet" data-open-intake="autostart" onClick={() => openIntakeAt("autostart", "#ik-max-sessions-row")}>
                Edit in Incoming ›
              </Button>
            </Row>
            <Row id="coding-workers-limits" label="Workers' limits" help="Sessions an agent starts have their own limits">
              <Button size="sm" variant="quiet" data-goto-screen="orchestration" onClick={() => gotoScreen("orchestration")}>
                Agent teams ›
              </Button>
            </Row>
            {/* People look for "stop agents from being slowed down" on this
                screen (the settings sweep's first-click test); the switch is
                Health › This computer's. */}
            <Row id="coding-fair-share-pointer" label="Agents slowed down?" help="Make room for new work when the CPU is busy">
              <Button
                size="sm"
                variant="quiet"
                data-goto-screen="thiscomputer"
                onClick={() => {
                  gotoScreen("thiscomputer");
                  revealInSettings("#general-fair-share");
                }}
              >
                This computer ›
              </Button>
            </Row>
            <WindowRefresh />
          </>
        ),
      }}
    >
      <SwitchRow
        id="agents-ask-before-acting"
        label={ASK_LABEL}
        chips={["Recommended"]}
        help={ask ? ASK_HELP : SKIP_PERMISSIONS_LABEL + " for " + skipping.join(", ")}
        checked={ask}
        onChange={(on) => void saveLaunchArgs(setAskBeforeActing(map, agents, on), document.getElementById("agents-ask-before-acting"))}
      />
      <SwitchRow
        id="agents-plan-mode"
        label={PLAN_LABEL}
        help={planners.join(", ") + " writes a plan and waits for your go"}
        checked={plan}
        onChange={(on) => void saveLaunchArgs(setPlanMode(map, on), document.getElementById("agents-plan-mode"))}
      />
      <SettingNumberRow
        id="coding-sessions-at-once"
        group="general"
        field="max_live_agents"
        chips={["This computer"]}
        placeholder="auto"
        default="by memory"
        label={
          <>
            Sessions running at once
            <InfoTip>{SESSIONS_AT_ONCE_HINT}</InfoTip>
          </>
        }
        help="More wait in line; blank sizes it to memory, 0 is no limit"
      />
    </Card>
  );
}

/** One agent's own extra flags, in its row under Installed agents: added
 * every time that agent starts. Saves the whole map on blur or Enter; a flag
 * that skips asking says so (Ask before it acts reads the same flags). */
export function AgentFlagsField({ provider, skip = "" }: { provider: string; skip?: string }) {
  const s = useSettings();
  const map = launchArgsOf(s.get("coding_cli", "default_launch_args"));
  const stored = map[provider] || "";
  const [flags, setFlags] = useState(stored);
  useEffect(() => setFlags(stored), [stored]);
  const saveFlags = useCallback(
    async (value: string, from?: Element | null) => {
      const prov = provider.trim();
      if (!prov) return;
      const val = value.trim();
      if (val === stored.trim()) return;
      const next = { ...map };
      if (val) next[prov] = val;
      else delete next[prov];
      await saveLaunchArgs(next, from);
    },
    [provider, stored, map]
  );
  const id = "flags-" + provider;
  return (
    <Row
      id={id}
      className="set-agent-flags"
      label="Extra flags"
      help={
        skipsPermissions(flags, skip ? [skip] : [])
          ? SKIP_PERMISSIONS_LABEL + ": " + SKIP_PERMISSIONS_TIP.charAt(0).toLowerCase() + SKIP_PERMISSIONS_TIP.slice(1)
          : "Added every time " + agentName(provider) + " starts"
      }
    >
      <Field
        className="set-text-wide"
        data-provider={provider}
        autoComplete="off"
        spellCheck={false}
        placeholder={flagsPlaceholder(provider)}
        value={flags}
        onChange={setFlags}
        onBlur={(e) => void saveFlags(flags, e.currentTarget.closest(".ui-row"))}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

/** Window-refresh keepalive (E): anchor a CLI's rolling usage window. Rows
 * in How new sessions start's More options. */
function WindowRefresh() {
  interface WrOption {
    name: string;
    window?: { hours?: number; kind?: string; note?: string };
    next_fire?: number;
  }
  interface WrConfig {
    enabled?: boolean;
    interval_hours?: number;
    anchor_time?: string;
    providers?: string[];
    options?: WrOption[];
  }
  const [cfg, setCfg] = useState<WrConfig>({});

  const load = useCallback(async () => {
    try {
      setCfg(await api<WrConfig>("/api/window-refresh"));
    } catch {
      /* optional */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  /** `el` is the control the change came from: "✓ Saved" lands beside it. */
  const save = async (patch: Record<string, unknown>, el?: Element | null) => {
    try {
      await api("/api/window-refresh", { json: patch });
      await load();
      if (!flashSaved(el)) toast("Saved");
    } catch {
      toast("Couldn't update window refresh");
    }
  };
  // The time and the interval are typed: sent once typing pauses (or on
  // blur / the dialog closing), not one POST per keystroke.
  const anchorEl = useRef<HTMLInputElement>(null);
  const intervalEl = useRef<HTMLInputElement>(null);
  const [anchor, setAnchor] = useState("");
  const [interval, setIntervalText] = useState("");
  useEffect(() => setAnchor(cfg.anchor_time || ""), [cfg.anchor_time]);
  useEffect(() => setIntervalText(typeof cfg.interval_hours === "number" ? String(cfg.interval_hours) : ""), [cfg.interval_hours]);
  const anchorSave = useAutosave<string>((v) => {
    if (v !== (cfg.anchor_time || "")) void save({ anchor_time: v }, anchorEl.current);
  });
  const intervalSave = useAutosave<number>((v) => {
    if (v !== cfg.interval_hours) void save({ interval_hours: v }, intervalEl.current);
  });

  const selected = new Set(cfg.providers || []);
  const opts = cfg.options || [];
  const fmtWhen = (epoch: number) => {
    try {
      return new Date(epoch * 1000).toLocaleString();
    } catch {
      return "soon";
    }
  };
  const statusLines = opts
    .filter((o) => selected.has(o.name) && o.next_fire)
    .map((o) => agentName(o.name) + ": next ~" + fmtWhen(o.next_fire!));

  return (
    <>
      <Row
        id="wr-row"
        label={
          <>
            Keep usage windows warm
            <InfoTip>
              Sends a tiny, connection-free message on a schedule so a provider's rolling usage window starts when you
              want it, such as the start of your work day.
            </InfoTip>
          </>
        }
        help="A fresh usage window starts when you want it"
      >
        <Switch id="wr-enabled" checked={!!cfg.enabled} onChange={(on) => void save({ enabled: on }, document.getElementById("wr-row"))} />
      </Row>
      {cfg.enabled && (
        <div id="wr-opts" className="set-agents-sub">
          <Row label="Fresh window at" help="Daily, at this local time; empty uses the interval below">
            <Field
              type="time"
              id="wr-anchor"
              className="set-num"
              inputRef={anchorEl}
              value={anchor}
              onChange={(v) => {
                setAnchor(v);
                anchorSave.schedule(v || "");
              }}
              onBlur={() => anchorSave.flush()}
            />
          </Row>
          <Row
            id="wr-interval-row"
            className={(cfg.anchor_time || "").trim() ? "feature-off" : undefined}
            label="Or every"
            help="Used when no time is set"
            default="5 hours for Claude and Codex"
          >
            <Field
              type="number"
              id="wr-interval"
              className="set-num"
              inputRef={intervalEl}
              min={0.25}
              max={168}
              step={0.25}
              value={interval}
              end={<span className="set-unit">hours</span>}
              onChange={(text) => {
                setIntervalText(text);
                const v = parseFloat(text);
                if (!isNaN(v)) intervalSave.schedule(v);
              }}
              onBlur={() => intervalSave.flush()}
            />
          </Row>
          <Row label="Agents" help="The agents whose window it keeps">
            <div id="wr-providers" className="wr-providers">
              {opts.map((o) => (
                <label className="wr-prov" key={o.name}>
                  <input
                    type="checkbox"
                    checked={selected.has(o.name)}
                    onChange={(e) => {
                      const next = new Set(selected);
                      if (e.target.checked) next.add(o.name);
                      else next.delete(o.name);
                      save({ providers: [...next] }, e.currentTarget);
                    }}
                  />
                  <span title={o.window?.note || ""}>
                    {agentName(o.name) +
                      (o.window?.hours ? " · " + o.window.hours + "h window" : o.window?.kind ? " · " + o.window.kind : "")}
                  </span>
                </label>
              ))}
            </div>
          </Row>
          <p className="set-agents-wr-status" id="wr-status" role="status">
            {cfg.enabled && statusLines.length ? statusLines.join(" · ") : ""}
          </p>
        </div>
      )}
    </>
  );
}
