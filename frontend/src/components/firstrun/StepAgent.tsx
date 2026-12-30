/** The agent pieces the first start shares: the agent tiles and their state
 * words (Settings › Coding CLI and Join your flock draw them), the install
 * MindFlock runs (Home's start line and Join your flock start it), what one
 * look at a running install says, and the agent's own sign-in in a terminal.
 *
 * The first-run card's agent step these came from is gone: Home is the
 * first screen, and its start line (./StartLine) says what is missing.
 *
 * Nothing here installs or signs in by itself: the install starts on a
 * click, the sign-in on Sign in. */

import { useCallback, useEffect, useRef, type KeyboardEvent } from "react";
import { api } from "../../api/client";
import type { SetupStatus } from "../../api/types";
import { Icon, type IconName } from "../../icons";
import { agentName } from "../../lib/agentNames";
import { useWsTerm } from "../../lib/wsTerm";
import { closeLoginTerminal, loginTerminalPath, signInSteps, termStateText, useLoginWatch } from "../dialogs/AgentSignIn";
import { fmtElapsed } from "../dialogs/InstallTerminal";
import { notifyConnectionsChanged } from "../settings/screens/Connections";
import { chooseSetupAgent, refreshSetup } from "../setup/useSetup";
import { Button } from "../ui/Button";
import "./stepAgent.css";

// --- The words (exact copy, SPEC §10.1) ------------------------------------

export const CONSENT_LINE = "It installs into your home folder and may ask for your password once.";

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

/** Every agent MindFlock can set up, each with its state. `installing` and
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

// --- The install: started once, kept going past the screen that started it --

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
 * this one yet, and Home's start line. The run outlives the screen. */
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

/** The agent's own login, in a terminal (under Home's start line, in the
 * Join card). Keys typed there stay there: Esc and Enter are the
 * terminal's. */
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
