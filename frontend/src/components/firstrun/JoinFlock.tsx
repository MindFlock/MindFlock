/** Join your flock (SPEC §10.1 "1 (join)", §13.1.2; T-145): the first run
 * on a second computer. One code instead of the three steps, then one
 * sign-in.
 *
 *   ① Code · ② Sign in
 *   Join your flock
 *   Your projects, routes and settings come along from your other computer.
 *   [ 4F7K-92QD ]
 *   Find the code on your other computer: Settings › Your computers ›
 *   Add a computer.
 *   ‹ Back                                                   [Join ↵]
 *
 * then
 *
 *   You're in.
 *   3 projects, 4 routes and your settings came along. Sign in to Claude
 *   Code on this computer to start.
 *   [Claude Code · Installed · sign in]
 *   🔒 A browser opens. Logins never travel between computers, so each one
 *      signs in once.
 *                                                         [Sign in ↵]
 *
 * Steps 2 and 3 are skipped: Start (or Sign in, once signed in) lands on
 * Terminals with the other computers' sessions in the sidebar.
 *
 * The code goes to POST /api/fleet/join `{code}` (backend: the one MindFlock
 * of yours this computer can join; several → "Which computer made the
 * code?"; the code is never tried on each). Someone's peer invite is caught
 * here and by the server, and never sent as an own-computer code. A wrong or
 * expired code says so in one line under the field, and the field keeps
 * what was typed. Logins never travel: the agent the other computer uses
 * comes along by name only, and is installed and signed in HERE. */

import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type KeyboardEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import type { FleetJoin, SetupStatus } from "../../api/types";
import { Icon } from "../../icons";
import { agentName } from "../../lib/agentNames";
import {
  JOIN_HINT,
  JOIN_LEAD,
  JOIN_TITLE,
  LOGINS_STAY,
  PEER_NOT_COMPUTER,
  cameAlong,
  codeKind,
  codeToSend,
  errorLine,
  formatTyped,
  type Along,
} from "../../lib/joinFlock";
import { queryClient } from "../../state/queries";
import { refreshSetup, SETUP_KEY } from "../setup/useSetup";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import "./joinFlock.css";
import { CONSENT_LINE, SignInTerm, agentTiles, installAgent, isInstalled, stateWords, type AgentTile } from "./StepAgent";

interface Choice {
  device: string;
  host: string;
}

export interface JoinFlockProps {
  /** Back to step 1. */
  onBack(): void;
  /** The first run is done (lands on Terminals). */
  onDone(): void;
}

/** The two-step stepper of a join (the mockup's "Code · Sign in"). */
function JoinStepper({ step }: { step: 1 | 2 }) {
  return (
    <ol className="fr-stepper" aria-label={`Step ${step} of 2`}>
      {["Code", "Sign in"].map((name, i) => {
        const n = i + 1;
        const state = n === step ? "on" : n < step ? "done" : "todo";
        return (
          <li key={name} className={"fr-st fr-st-" + state} aria-current={n === step ? "step" : undefined}>
            <span className="fr-n" aria-hidden="true">
              {n < step ? <Icon name="check" size={12} /> : n}
            </span>
            {name}
          </li>
        );
      })}
    </ol>
  );
}

// --- The hold: the card stays up until Done or Back ---------------------------
// Once joined, this computer lists the other's sessions and adopts its
// settings, which ends the first start at once (the server's onboarded flag)
// and would take the sign-in step with it. While Join your flock is on
// screen, the card stays open (FirstRunGate) until the person leaves it.

let held = false;
const holdListeners = new Set<() => void>();

function setHold(on: boolean) {
  if (held === on) return;
  held = on;
  holdListeners.forEach((fn) => fn());
}

/** Whether Join your flock is holding the first run open. */
export function useJoinHold(): boolean {
  return useSyncExternalStore(
    (fn) => {
      holdListeners.add(fn);
      return () => void holdListeners.delete(fn);
    },
    () => held,
    () => held
  );
}

export default function JoinFlock({ onBack, onDone }: JoinFlockProps) {
  useEffect(() => {
    setHold(true);
    return () => setHold(false);
  }, []);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState<Choice[]>([]);
  const [device, setDevice] = useState("");
  const [joined, setJoined] = useState<FleetJoin | null>(null);
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => {
    field.current?.focus({ preventScroll: true });
  }, []);

  const kind = codeKind(text);
  const code = codeToSend(text);
  const peer = kind === "peer";
  const canJoin = !!code && !busy && (!choices.length || !!device);

  const join = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!canJoin) return;
    setBusy(true);
    setError("");
    try {
      const j = await api<FleetJoin>("/api/fleet/join", { json: device ? { code, device } : { code } });
      setJoined(j);
      void refreshSetup(true);
    } catch (err) {
      const body = (err instanceof ApiError ? err.body : null) as { code?: string; choices?: Choice[] } | null;
      if (body?.code === "choose" && body.choices?.length) {
        setChoices(body.choices);
        setError("");
      } else {
        setError(errorLine(err instanceof Error ? err.message : ""));
        // The field keeps what was typed; the cursor goes back to it.
        field.current?.focus({ preventScroll: true });
      }
    }
    setBusy(false);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      if (!busy) onBack();
    }
  };

  if (joined)
    return <Joined along={joined.along ?? null} synced={!joined.error} host={joined.host || joined.device} onDone={onDone} />;

  return (
    <div className="fr-join" onKeyDown={onKeyDown}>
      <JoinStepper step={1} />
      <form className="fr-top" onSubmit={join} id="fr-join-form">
        <div className="fr-ask">
          <h2 className="fr-q">{JOIN_TITLE}</h2>
          <p className="fr-lead">{JOIN_LEAD}</p>
        </div>
        <div className="fr-body fr-join-body">
          <Field
            inputRef={field}
            className="fr-join-field"
            id="fr-join-code"
            value={text}
            onChange={(v) => {
              // A pasted command or invite stays as pasted; a typed code gets
              // its dash.
              setText(/\s|:/.test(v) ? v : formatTyped(v));
              setError("");
              setChoices([]);
              setDevice("");
            }}
            invalid={!!error || peer}
            maxLength={2048}
            spellCheck={false}
            autoComplete="off"
            autoCapitalize="characters"
            label="The code from your other computer"
            aria-describedby="fr-join-line"
            placeholder="XXXX-XXXX"
          />
          {choices.length ? (
            <fieldset className="fr-join-choose">
              <legend className="fr-agent-note">Which computer made the code?</legend>
              {choices.map((c) => (
                <label key={c.device} className="fr-join-choice">
                  <input
                    type="radio"
                    name="fr-join-device"
                    value={c.device}
                    checked={device === c.device}
                    onChange={() => setDevice(c.device)}
                  />
                  {c.host || c.device}
                </label>
              ))}
            </fieldset>
          ) : null}
          <p className={"fr-join-line" + (error || peer ? " is-bad" : "")} id="fr-join-line" role={error || peer ? "alert" : undefined}>
            {error || peer ? <Icon name="st-failed" size={12} /> : null}
            {error || (peer ? PEER_NOT_COMPUTER : JOIN_HINT)}
          </p>
        </div>
      </form>
      <div className="fr-foot">
        <Button variant="quiet" icon="chev-l" className="fr-back" onClick={onBack} disabled={busy}>
          Back
        </Button>
        <span className="fr-grow" />
        <Button
          variant="primary"
          size="lg"
          className="fr-next"
          type="submit"
          form="fr-join-form"
          kbd="Enter"
          aria-keyshortcuts="Enter"
          disabled={!canJoin}
        >
          {busy ? "Joining…" : "Join"}
        </Button>
      </div>
    </div>
  );
}

// --- After the code: one sign-in ------------------------------------------------

function Joined({ along, synced, host, onDone }: { along: Along | null; synced: boolean; host: string; onDone(): void }) {
  // Follow the agent's install and sign-in here (the server re-reads
  // logins on each ask).
  const { data: status } = useQuery(
    {
      queryKey: SETUP_KEY,
      queryFn: () => api<SetupStatus>("/api/setup"),
      refetchInterval: 3000,
    },
    queryClient
  );
  const [installing, setInstalling] = useState(false);
  const [term, setTerm] = useState(false);
  const agent = along?.agent || status?.default_provider || "claude";
  const tiles = agentTiles(status, { installing: installing ? agent : "" });
  const tile: AgentTile = tiles.find((t) => t.name === agent) || {
    name: agent,
    label: agentName(agent),
    state: installing ? "installing" : "missing",
  };
  const name = tile.label;
  const ready = tile.state === "signed-in" || tile.state === "api-key";
  useEffect(() => {
    if (installing && isInstalled(tile)) setInstalling(false);
  }, [installing, tile]);

  const signIn = () => {
    if (ready) return onDone();
    if (tile.state === "missing" || tile.state === "failed") {
      setInstalling(true);
      void installAgent(agent);
      return;
    }
    if (tile.state !== "installing") setTerm(true);
  };

  const w = stateWords(tile);
  return (
    <div className="fr-join">
      <JoinStepper step={2} />
      <div className="fr-top">
        <div className="fr-ask">
          <h2 className="fr-q" id="fr-joined">
            You're in.
          </h2>
          <p className="fr-lead">
            {cameAlong(along, synced)}{" "}
            {ready ? `${name} is signed in on this computer too.` : `Sign in to ${name} on this computer to start.`}
          </p>
        </div>
        <div className="fr-body fr-join-body">
          <div className="fr-agents fr-join-agent">
            <div className="fr-agent is-on" data-agent={tile.name} data-state={tile.state}>
              <AgentLogo agent={tile.name} name={name} size={40} decorative />
              <span className="fr-agent-name">{name}</span>
              <span className="fr-agent-state">
                {w.icon ? <Icon name={w.icon} size={12} /> : null}
                {w.text}
              </span>
            </div>
          </div>
          {term ? (
            <SignInTerm provider={tile.name} onClose={() => setTerm(false)} />
          ) : ready ? null : (
            <p className="fr-join-line fr-join-lock">
              <Icon name="account" size={14} /> {LOGINS_STAY}
            </p>
          )}
          {tile.state === "missing" || tile.state === "failed" ? <p className="fr-agent-consent">{CONSENT_LINE}</p> : null}
        </div>
      </div>
      <div className="fr-foot" data-joined={host}>
        {ready ? null : (
          <Button variant="quiet" className="fr-skip" onClick={onDone} title="Sign in later, from Finish setting up">
            Skip setup
          </Button>
        )}
        <span className="fr-grow" />
        {term && !ready ? null : (
          <Button
            variant="primary"
            size="lg"
            className="fr-next"
            kbd="Enter"
            aria-keyshortcuts="Enter"
            disabled={tile.state === "installing"}
            onClick={signIn}
          >
            {ready ? "Start" : tile.state === "installing" ? "Installing…" : "Sign in"}
          </Button>
        )}
      </div>
    </div>
  );
}
