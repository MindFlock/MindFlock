/** First run, step 1: "Who does the work?" (SPEC §10.1, rows 1 and 1b).
 *
 * The card (./FirstRun) draws the welcome line, the question and the footer;
 * this is the body under them:
 *   - the agent tiles: the agent's own logo at 40 px, its name and its state
 *     (Signed in · Installed · sign in · Not installed — we'll install it ·
 *     Installing…), the agents found on this computer first, then
 *     "Another agent · Show all N" for every agent MindFlock can set up;
 *   - the pick is prefilled: the first signed-in agent, else the first
 *     installed one, else Claude Code;
 *   - picking an agent that is not installed starts its install right away
 *     (as does Continue on one), and the tile shows the progress; the person
 *     keeps choosing while it runs;
 *   - an agent that is not signed in gets a sign-in panel in place: what will
 *     happen, then Sign in, which opens the agent's own login in a terminal
 *     inside the card (the older sign-in window sits under the card), with
 *     its prompts spelled out; "Using an API key instead? Add a key";
 *   - Continue always stays enabled ("You can go on — sign-in waits for
 *     you");
 *   - the consent line last, right above Continue.
 *
 * Step 1 asks one thing. "How much should it ask you?" is not here: the
 * safe answer (asks before it acts) is already the default, so nothing is
 * written, and step 3's summary line changes it.
 *
 * Nothing here installs or signs in by itself: the install starts on a click
 * (a tile, or Continue), the sign-in on Sign in. */

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { handoffAgent } from "../../lib/firstRunHandoff";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { AuthProfile, AuthProfilesResponse, SetupStatus } from "../../api/types";
import { Icon, type IconName } from "../../icons";
import { agentName } from "../../lib/agentNames";
import { copyText } from "../../lib/clipboard";
import { toast } from "../../lib/toast";
import { useWsTerm } from "../../lib/wsTerm";
import { queryClient } from "../../state/queries";
import { closeLoginTerminal, loginTerminalPath, signInSteps, termStateText, useLoginWatch } from "../dialogs/AgentSignIn";
import { fmtElapsed, INSTALL_SLOW_S, manualCommands } from "../dialogs/InstallTerminal";
import { notifyConnectionsChanged } from "../settings/screens/Connections";
import { chooseSetupAgent, refreshSetup, SETUP_KEY } from "../setup/useSetup";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import type { FirstRunStepProps } from "./FirstRun";
import { FoundLine } from "./FoundLine";
import "./stepAgent.css";

// --- The words (exact copy, SPEC §10.1) ------------------------------------

export const CONSENT_LINE = "It installs into your home folder and may ask for your password once.";
export const GO_ON_LINE = "You can go on — sign-in waits for you.";
export const SIGN_IN_LINE = "A browser opens; come back here when it says you're in.";

// --- The tiles: pure, so vitest covers them --------------------------------

/** What a tile says about its agent. */
export type AgentState =
  | "signed-in" // installed, and a login was found
  | "sign-in" // installed, no login found
  | "installed" // installed; whether it is signed in can't be known
  | "missing" // not installed; MindFlock can install it
  | "installing"
  | "failed" // its install didn't finish
  | "api-key"; // runs on the API key added here

export interface AgentTile {
  name: string;
  label: string;
  state: AgentState;
}

/** The agents shown before "Show all", when they are not installed: the
 * ones most people have an account for. */
export const FEATURED = ["claude", "codex", "gemini", "opencode"] as const;

/** How many tiles show before "Show all" (more when more are installed). */
export const TILE_COUNT = 4;

/** Every agent step 1 can offer, each with its state. `installing` and
 * `failed` name the agent whose install is running or didn't finish;
 * `keyFor` the agent that runs on an API key added here. */
export function agentTiles(
  status: Pick<SetupStatus, "agents" | "logins"> | null | undefined,
  run: { installing?: string; failed?: string; keyFor?: string } = {}
): AgentTile[] {
  const logins = new Map((status?.logins || []).map((l) => [l.name, l]));
  return (status?.agents || []).map((a) => {
    const login = logins.get(a.name);
    const installed = a.installed || !!login?.installed;
    let state: AgentState;
    if (run.installing === a.name && !installed) state = "installing";
    else if (run.failed === a.name && !installed) state = "failed";
    else if (!installed) state = "missing";
    else if (login?.logged_in === true) state = "signed-in";
    else if (run.keyFor === a.name) state = "api-key";
    else if (login?.logged_in === false) state = "sign-in";
    else state = "installed";
    return { name: a.name, label: a.label || agentName(a.name), state };
  });
}

/** Installed in any form (signed in or not). */
export function isInstalled(t: AgentTile | undefined): boolean {
  return !!t && (t.state === "signed-in" || t.state === "sign-in" || t.state === "installed" || t.state === "api-key");
}

/** The tiles shown before "Show all": every installed agent, then the
 * featured ones that are not, until there are TILE_COUNT. A picked agent
 * from the full list is shown too, so the pick is never hidden. */
export function shownTiles(tiles: AgentTile[], pick = ""): AgentTile[] {
  const out = tiles.filter(isInstalled);
  for (const name of FEATURED) {
    if (out.length >= TILE_COUNT) break;
    const t = tiles.find((x) => x.name === name);
    if (t && !out.includes(t)) out.push(t);
  }
  for (const t of tiles) {
    if (out.length >= TILE_COUNT) break;
    if (!out.includes(t)) out.push(t);
  }
  const picked = tiles.find((t) => t.name === pick);
  if (picked && !out.includes(picked)) out.push(picked);
  return out;
}

/** The prefilled pick: the agent picked on the desktop app's install card
 * when there was one and it is offered here, else the first signed-in agent,
 * else the first installed one, else Claude Code (else the first there is). */
export function defaultPick(tiles: AgentTile[], handedOver = ""): string {
  return (
    (handedOver && tiles.find((t) => t.name === handedOver)?.name) ||
    tiles.find((t) => t.state === "signed-in")?.name ||
    tiles.find(isInstalled)?.name ||
    tiles.find((t) => t.name === "claude")?.name ||
    tiles[0]?.name ||
    ""
  );
}

/** A tile's state line and its status icon (colour lives only there). */
export function stateWords(t: AgentTile, elapsed?: number | null): { text: string; icon?: IconName } {
  switch (t.state) {
    case "signed-in":
      return { text: "Signed in", icon: "st-landed" };
    case "api-key":
      return { text: "Uses your API key", icon: "st-landed" };
    case "sign-in":
      return { text: "Installed · sign in", icon: "st-asks" };
    case "installed":
      return { text: "Installed" };
    case "installing":
      return { text: "Installing…" + (elapsed != null ? " " + fmtElapsed(elapsed) : ""), icon: "st-working" };
    case "failed":
      return { text: "The install didn't finish", icon: "st-failed" };
    default:
      return { text: "Not installed — we'll install it" };
  }
}

/** Agents an API key can run (Settings › Accounts' API key kind). */
export const API_KEY_AGENTS = ["claude", "codex", "aider", "goose"];

/** The account an API key added here becomes: the default for new sessions. */
export function apiKeyProfile(provider: string, key: string): AuthProfile {
  return {
    id: provider + "-api-key",
    label: agentName(provider) + " API key",
    kind: "api_key",
    provider,
    api_key: key.trim(),
  };
}

// --- The install: started once, kept going past this step ----------------

export interface InstallState {
  running: boolean;
  exit_code: number | null;
  started_at?: number | null;
}

const INSTALL_WS = "/api/doctor/install-terminal";

/** The socket that started the install. Opening the install terminal is
 * what starts the run (the server builds the script from a fresh probe and
 * reattaches to a run still going); it is kept here, not in the step, so
 * Continue can move on while the run goes. The server keeps the run going
 * when it closes. */
let keeper: WebSocket | null = null;

function startInstallSocket(): void {
  if (keeper && keeper.readyState <= WebSocket.OPEN) return;
  try {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    keeper = new WebSocket(proto + "://" + location.host + INSTALL_WS);
    const mine = keeper;
    mine.onclose = () => {
      if (keeper === mine) keeper = null;
    };
    watchKeeper(mine);
  } catch {
    keeper = null;
  }
}

/** Close the socket once its run has ended, whether or not the step is
 * still on screen (Continue may have moved on). */
function watchKeeper(sock: WebSocket): void {
  let saw = false;
  const started = Date.now();
  const t = window.setInterval(async () => {
    if (keeper !== sock) return window.clearInterval(t);
    try {
      const s = await api<InstallState>("/api/doctor/install-state");
      if (s?.running) saw = true;
      else if ((saw && s?.exit_code != null) || (!saw && Date.now() - started > 60_000)) {
        window.clearInterval(t);
        if (keeper === sock) stopInstallSocket();
      }
    } catch {
      /* keep the socket; the server may be restarting */
    }
  }, 2000);
}

/** Make `name` the default agent and start its install: Join your flock's
 * Sign in (./JoinFlock), when the agent the other computer uses isn't on
 * this one yet. The run outlives the screen, as step 1's does. */
export async function installAgent(name: string): Promise<void> {
  await chooseSetupAgent(name).catch(() => {
    /* the old default stays; the install still runs for the default */
  });
  startInstallSocket();
}

function stopInstallSocket(): void {
  try {
    keeper?.close();
  } catch {
    /* already gone */
  }
  keeper = null;
}

/** How long a run may take to show up after the click: the server probes
 * the computer twice first (the new default, then the install plan). */
export const START_WAIT_MS = 45_000;

/** What one look at the install says: still `running`; `wait` (not started
 * yet: the server probes first, and an exit status read now may be an older
 * run's); `done`; or `failed` (it failed, or no run ever showed up: nothing
 * to install, or the server refused). */
export function runVerdict(
  s: Pick<InstallState, "running" | "exit_code">,
  saw: boolean,
  waitedMs: number
): "running" | "wait" | "done" | "failed" {
  if (s.running) return "running";
  if (!saw) return waitedMs < START_WAIT_MS ? "wait" : "failed";
  return s.exit_code === 0 ? "done" : "failed";
}

/** The pick of this page life, kept when the person goes Back to step 1. */
let remembered = "";

// --- The step ---------------------------------------------------------------

export default function StepAgent({ setReady, setOnNext, join }: FirstRunStepProps) {
  const { data: status, isError, refetch } = useQuery(
    { queryKey: SETUP_KEY, queryFn: () => api<SetupStatus>("/api/setup"), staleTime: 30_000 },
    queryClient
  );
  const { data: profiles } = useQuery(
    {
      queryKey: ["auth-profiles"],
      queryFn: () => api<AuthProfilesResponse>("/api/settings/auth-profiles"),
      staleTime: 30_000,
    },
    queryClient
  );
  const [pick, setPickState] = useState(remembered);
  const [showAll, setShowAll] = useState(false);
  const [installing, setInstalling] = useState("");
  const [failed, setFailed] = useState("");
  const [run, setRun] = useState<InstallState | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const since = useRef(Date.now());
  const choosing = useRef<{ name: string; done: Promise<void> } | null>(null);

  // Continue is never held back here: sign-in waits for the person.
  useEffect(() => setReady(true), [setReady]);

  const keyProfile = (profiles?.profiles || []).find(
    (p) => p.id === profiles?.default_profile && p.kind === "api_key"
  );
  const tiles = agentTiles(status, { installing, failed, keyFor: keyProfile?.provider || "" });
  const chosen = pick || defaultPick(tiles, handoffAgent());
  const tile = tiles.find((t) => t.name === chosen);

  const setPick = (name: string) => {
    remembered = name;
    setPickState(name);
  };

  /** Make `name` the default agent (once per change), so the install and
   * the rest of the first run use it. */
  const makeDefault = useCallback(
    (name: string): Promise<void> => {
      const pending = choosing.current;
      if (pending?.name === name) return pending.done;
      if (!name || (!pending && status?.default_provider === name)) return Promise.resolve();
      const done = (pending ? pending.done : Promise.resolve())
        .then(() => chooseSetupAgent(name))
        .catch(() => {
          /* the old default stays; the tile still shows the pick */
        })
        .finally(() => {
          if (choosing.current?.done === done) choosing.current = null;
        });
      choosing.current = { name, done };
      return done;
    },
    [status?.default_provider]
  );

  const install = useCallback(
    async (name: string) => {
      setFailed("");
      setInstalling(name);
      since.current = Date.now();
      await makeDefault(name);
      startInstallSocket();
    },
    [makeDefault]
  );

  // A run already going when the step opens (a reload, the desktop app's
  // own start): the default agent's tile follows it.
  const checked = useRef(false);
  useEffect(() => {
    if (checked.current || !status) return;
    checked.current = true;
    void api<InstallState>("/api/doctor/install-state")
      .then((s) => {
        const def = tiles.find((t) => t.name === status.default_provider);
        if (s?.running && def && def.state === "missing") {
          setInstalling(def.name);
          setRun(s);
          if (!remembered) setPick(def.name);
        }
      })
      .catch(() => {
        /* an older server: nothing to follow */
      });
  }, [status, tiles]);

  // While it installs: follow the run each second; when it ends, re-probe.
  useEffect(() => {
    if (!installing) return;
    let live = true;
    let saw = false;
    const t = window.setInterval(async () => {
      setNow(Date.now());
      try {
        const s = await api<InstallState>("/api/doctor/install-state");
        if (!live) return;
        const verdict = runVerdict(s, saw, Date.now() - since.current);
        if (verdict === "running") {
          saw = true;
          setRun(s);
          return;
        }
        if (verdict === "wait") return;
        live = false;
        window.clearInterval(t);
        stopInstallSocket();
        await refreshSetup(true);
        notifyConnectionsChanged();
        const name = installing;
        setInstalling("");
        setRun(null);
        if (verdict === "failed") setFailed(name);
      } catch {
        /* the connection banner owns an unreachable server */
      }
    }, 1000);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [installing]);

  const choose = (name: string) => {
    setPick(name);
    const t = tiles.find((x) => x.name === name);
    if ((t?.state === "missing" || t?.state === "failed") && !installing) void install(name);
    else if (isInstalled(t)) void makeDefault(name);
  };

  // Continue: the pick becomes the default, and an agent that is not
  // installed starts installing (the run outlives this step).
  const latest = useRef({ chosen, tile, installing, install, makeDefault });
  latest.current = { chosen, tile, installing, install, makeDefault };
  useEffect(() => {
    setOnNext(async () => {
      const cur = latest.current;
      const t = cur.tile;
      if (t && (t.state === "missing" || t.state === "failed") && !cur.installing) await cur.install(cur.chosen);
      else await cur.makeDefault(cur.chosen);
      return true;
    });
    return () => setOnNext(null);
  }, [setOnNext]);

  return (
    <StepAgentBody
      status={status}
      loadFailed={isError && !status}
      onRetry={() => void refetch()}
      tiles={tiles}
      chosen={chosen}
      showAll={showAll}
      onShowAll={() => setShowAll(true)}
      onChoose={choose}
      elapsed={installing ? elapsedSecs(run, since.current, now) : null}
      installing={installing}
      onRetryInstall={(n) => void install(n)}
      found={join ? <FoundLine onJoin={join} /> : null}
    />
  );
}

function elapsedSecs(run: InstallState | null, seenAt: number, now: number): number {
  const from = run?.started_at ? run.started_at * 1000 : seenAt;
  return Math.max(0, (now - from) / 1000);
}

export interface ViewProps {
  status: SetupStatus | undefined;
  loadFailed: boolean;
  onRetry(): void;
  tiles: AgentTile[];
  chosen: string;
  showAll: boolean;
  onShowAll(): void;
  onChoose(name: string): void;
  elapsed: number | null;
  installing: string;
  onRetryInstall(name: string): void;
  /** Above the tiles: "MindFlock is already on mac-mini. · Join it" (T-145). */
  found?: ReactNode;
}

export function StepAgentBody({
  status,
  loadFailed,
  onRetry,
  tiles,
  chosen,
  showAll,
  onShowAll,
  onChoose,
  elapsed,
  installing,
  onRetryInstall,
  found,
}: ViewProps) {
  const tile = tiles.find((t) => t.name === chosen);
  const shown = showAll ? tiles : shownTiles(tiles, chosen);
  const anyFound = tiles.some(isInstalled);
  const steps = status?.doctor?.install?.steps;

  return (
    <div className="fr-agent-step">
      {!status ? (
        loadFailed ? (
          <p className="fr-agent-note">
            Couldn't look for coding agents.{" "}
            <button type="button" className="linklike" onClick={onRetry}>
              Try again
            </button>
          </p>
        ) : (
          <p className="fr-agent-note" aria-busy="true">
            Looking for coding agents…
          </p>
        )
      ) : (
        <>
          {found}
          <p className="fr-agent-note">
            {anyFound
              ? "Found on this computer"
              : "None found on this computer yet. Pick one and MindFlock installs it."}
          </p>
          <div className={"fr-agents" + (showAll ? " fr-agents-all" : "")} role="radiogroup" aria-label="Who does the work?">
            {shown.map((t) => (
              <AgentTileButton
                key={t.name}
                tile={t}
                on={t.name === chosen}
                small={showAll}
                elapsed={t.state === "installing" ? elapsed : null}
                onPick={() => onChoose(t.name)}
              />
            ))}
          </div>
          {!showAll && tiles.length > shown.length ? (
            <Button variant="quiet" className="fr-agent-more" onClick={onShowAll}>
              Another agent · Show all {tiles.length}
            </Button>
          ) : null}
          {tile && tile.state === "installing" && elapsed !== null && elapsed >= INSTALL_SLOW_S ? (
            <RunItYourself steps={steps} lead="Taking a while — it may be stuck on the network." />
          ) : null}
          {tile && tile.state === "failed" ? (
            <div className="fr-agent-panel" role="status">
              <p className="fr-agent-line">
                <Icon name="st-failed" size={14} /> The install of {tile.label} didn't finish.
              </p>
              <div className="fr-agent-row">
                <Button onClick={() => onRetryInstall(tile.name)}>Try again</Button>
              </div>
              <RunItYourself steps={steps} lead="" />
            </div>
          ) : null}
          {tile && needsSignIn(tile) ? <SignInPanel key={tile.name} tile={tile} busy={!!installing} /> : null}
        </>
      )}
      {consentShown(tile) ? <p className="fr-agent-consent">{CONSENT_LINE}</p> : null}
    </div>
  );
}

/** The install sentence shows only while the picked agent is one MindFlock
 * would install (not installed, installing, or its install failed): under
 * an agent that is installed and signed in it read as a step still to come
 * (first-time judge, finding 9). */
export function consentShown(tile: AgentTile | undefined): boolean {
  return !!tile && !isInstalled(tile);
}

/** A tile asks for a sign-in: installed without a login, or on its way. */
export function needsSignIn(t: AgentTile): boolean {
  return t.state === "sign-in" || t.state === "missing" || t.state === "installing";
}

function AgentTileButton({
  tile,
  on,
  small,
  elapsed,
  onPick,
}: {
  tile: AgentTile;
  on: boolean;
  /** In the full list: the 22 px logo. */
  small?: boolean;
  elapsed: number | null;
  onPick(): void;
}) {
  const w = stateWords(tile, elapsed);
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      className={"fr-agent" + (on ? " is-on" : "")}
      data-agent={tile.name}
      data-state={tile.state}
      onClick={onPick}
    >
      <AgentLogo agent={tile.name} name={tile.label} size={small ? 22 : 40} decorative />
      <span className="fr-agent-name">{tile.label}</span>
      <span className="fr-agent-state">
        {w.icon ? <Icon name={w.icon} size={12} /> : null}
        {w.text}
      </span>
    </button>
  );
}

function RunItYourself({ steps, lead }: { steps: Array<{ cmd: string; id: string; label: string }> | undefined; lead: string }) {
  const cmds = manualCommands(steps);
  const [open, setOpen] = useState(false);
  return (
    <div className="fr-agent-slow">
      <p className="fr-agent-line">
        {lead ? lead + " " : null}
        {cmds ? (
          <button type="button" className="linklike" aria-expanded={open} onClick={() => setOpen(!open)}>
            Run it yourself
          </button>
        ) : null}
      </p>
      {open && cmds ? (
        <div className="fr-agent-cmds">
          <pre className="fr-agent-pre">{cmds}</pre>
          <Button
            size="sm"
            icon="copy"
            onClick={async () => {
              if (await copyText(cmds)) toast("Copied — paste it into a terminal");
            }}
          >
            Copy
          </Button>
        </div>
      ) : null}
    </div>
  );
}

// --- Sign-in in place -------------------------------------------------------

function SignInPanel({ tile, busy }: { tile: AgentTile; busy: boolean }) {
  const [term, setTerm] = useState(false);
  const [keyOpen, setKeyOpen] = useState(false);
  const ready = tile.state === "sign-in";
  const name = tile.label;
  return (
    <section className="fr-agent-panel" aria-label={"Sign in to " + name}>
      <p className="fr-agent-title">Sign in to {name}</p>
      {ready ? (
        <p className="fr-agent-line">{SIGN_IN_LINE}</p>
      ) : (
        <p className="fr-agent-line">
          {busy ? "Once it's installed, sign in. Here's what happens:" : "After the install, you sign in. Here's what happens:"}
        </p>
      )}
      {!term ? (
        <ol className="fr-agent-steps">
          {signInSteps(tile.name).map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      ) : null}
      {term ? (
        <SignInTerm provider={tile.name} onClose={() => setTerm(false)} />
      ) : (
        <div className="fr-agent-row">
          <Button onClick={() => setTerm(true)} disabled={!ready} title={ready ? undefined : "Waits for the install"}>
            Sign in
          </Button>
          {API_KEY_AGENTS.includes(tile.name) && !keyOpen ? (
            <span className="fr-agent-aside">
              Using an API key instead?{" "}
              <button type="button" className="linklike fr-agent-key" onClick={() => setKeyOpen(true)}>
                Add a key
              </button>
            </span>
          ) : null}
        </div>
      )}
      {keyOpen && !term ? <ApiKeyForm provider={tile.name} onCancel={() => setKeyOpen(false)} /> : null}
      <p className="fr-agent-aside">{GO_ON_LINE}</p>
    </section>
  );
}

/** The agent's own login, in a terminal inside the card. Keys typed there
 * stay there: Esc and Enter are the terminal's, not the card's. */
export function SignInTerm({ provider, onClose }: { provider: string; onClose(): void }) {
  const host = useRef<HTMLDivElement>(null);
  const state = useWsTerm(host, loginTerminalPath(provider), true);
  const signedIn = useLoginWatch(provider);
  const closed = useRef(false);
  const close = useCallback(async () => {
    if (closed.current) return;
    closed.current = true;
    await closeLoginTerminal(provider);
    await refreshSetup(true);
    notifyConnectionsChanged();
    onClose();
  }, [provider, onClose]);
  // Signed in: say so, then fold the terminal away.
  useEffect(() => {
    if (!signedIn) return;
    const t = window.setTimeout(() => void close(), 1200);
    return () => window.clearTimeout(t);
  }, [signedIn, close]);
  useEffect(
    () => () => {
      if (!closed.current) void closeLoginTerminal(provider);
    },
    [provider]
  );
  const line = signedIn
    ? "Signed in."
    : state === "disconnected"
      ? "The terminal closed. If you didn't finish, close it and sign in again."
      : termStateText(state);
  const stop = (e: KeyboardEvent) => e.stopPropagation();
  return (
    <div className="fr-agent-signin">
      <ol className="fr-agent-steps">
        {signInSteps(provider).map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
      <div className="fr-agent-term" ref={host} onKeyDown={stop} />
      <div className="fr-agent-row">
        <span className="fr-agent-aside" role="status">
          {signedIn ? <Icon name="st-landed" size={12} /> : null} {line}
        </span>
        <span className="fr-grow" />
        <Button variant="quiet" size="sm" onClick={() => void close()}>
          {signedIn ? "Done" : "Close"}
        </Button>
      </div>
    </div>
  );
}

/** "Add a key": the key becomes an account (Settings › Accounts, kind API
 * key) and the default for new sessions. */
function ApiKeyForm({ provider, onCancel }: { provider: string; onCancel(): void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async () => {
    if (!key.trim() || saving) return;
    setSaving(true);
    setError("");
    try {
      const cur = await api<AuthProfilesResponse>("/api/settings/auth-profiles");
      const mine = apiKeyProfile(provider, key);
      const others = (cur?.profiles || []).filter((p) => p.id !== mine.id);
      const r = await api<AuthProfilesResponse>("/api/settings/auth-profiles", {
        method: "PUT",
        json: { profiles: [...others, mine], default_profile: mine.id },
      });
      queryClient.setQueryData(["auth-profiles"], r);
      setKey("");
      onCancel();
    } catch (err) {
      setError((err as Error).message || "Couldn't save the key");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="fr-agent-keyform">
      <div className="fr-agent-row">
        <Field
          type="password"
          className="fr-agent-keyfield"
          value={key}
          onChange={setKey}
          label={agentName(provider) + " API key"}
          placeholder={"Paste your " + agentName(provider) + " API key"}
          autoComplete="off"
          autoFocus
          spellCheck={false}
          invalid={!!error}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              e.stopPropagation();
              void save();
            } else if (e.key === "Escape") {
              e.stopPropagation();
              onCancel();
            }
          }}
        />
        <Button onClick={() => void save()} disabled={!key.trim() || saving}>
          Use this key
        </Button>
        <Button variant="quiet" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      {error ? (
        <p className="fr-agent-aside" role="alert">
          <Icon name="st-failed" size={12} /> Couldn't save the key: {error}
        </p>
      ) : (
        <p className="fr-agent-aside">Sessions use it instead of a sign-in. It stays on this computer.</p>
      )}
    </div>
  );
}

