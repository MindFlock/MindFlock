/** The sky view: the drawer at the sky's right edge, "Not running":
 *
 *  - Offline — sessions whose agent is not running (lib/needsYou
 *    `attentionRows`, kind broken, chip Offline), each with Restart, and NOT
 *    counted as needing you — an offline session doesn't need you.
 *  - Finished — finished routes, folded.
 *
 * What it no longer holds (T-046, after T-038 and T-053): the Needs you band
 * (Needs you is a view of its own, its cards the shared decision cards) and
 * the Waiting to start list (work starts from Incoming's Start ▾, SPEC §7.8).
 * A route's perch block (`PerchRow`) stays exported: To-do's detail draws it. */

import { useState } from "react";
import { useFlightKinds, useFlights, useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { windowName } from "../../lib/windowName";
import { perchWhy } from "../../lib/groundedLines";
import { pausedAtLine, useAttentionRows, type NeedsYouRow } from "../../lib/needsYou";
import { ACTION_WORDS, STATE_WORDS } from "../../lib/stateWords";
import { HALT_POINT_REASON } from "../../lib/flightDiagram";
import { openAsk } from "../../lib/ask";
import { deriveSessionState } from "../../lib/sessionState";
import { lacks } from "../../lib/capabilities";
import { reviveSession, startSession } from "../../lib/revive";
import { AnswerStrip } from "../AnswerStrip";
import { WaitingRow as OutboxWaitingRow } from "../outbox/WaitingRow";
import { FlightCard, YouStepActions, flightHeadline, sessionGone } from "./FlightStrip";
import {
  isLive,
  perchLabel,
  perchedOnYou,
  stepActor,
  type Flight,
  type StepKindDef,
} from "../../lib/flights";
import type { WaitingTarget } from "../../lib/flightsApi";
import "./Flights.css";

/** The saved stop a source names for its flights (`TicketingSource.plan`,
 * `github.repo_settings[repo].plan`, `issue_repo_settings[repo].plan`), "" =
 * none (the server then uses the built-in cut at the source's depth). */
export function sourcePlan(settings: Record<string, unknown> | undefined, t: WaitingTarget): string {
  const s = (settings || {}) as {
    ticketing?: { sources?: Array<{ id?: string; plan?: string }> };
    github?: {
      repo_settings?: Record<string, { plan?: string }>;
      issue_repo_settings?: Record<string, { plan?: string }>;
    };
  };
  if (t.kind === "tickets") return (s.ticketing?.sources || []).find((x) => x.id === t.source)?.plan || "";
  const per = t.kind === "prs" ? s.github?.repo_settings : s.github?.issue_repo_settings;
  return per?.[t.repo]?.plan || "";
}

/** A perch row's stop line: the stop, then WHY it waits — for a halted
 * route its failure, for a waiting one the stop's note or failure reason,
 * at a halt point the bell's "Paused before <stop> — Carry on". */
export function perchLine(flight: Flight, kinds?: readonly StepKindDef[] | null): string {
  const step = flight.steps[flight.cursor];
  // At a halt point: the bell's own words (round 5), "Paused before Push — Carry on".
  if (flight.state === "paused" && flight.reason === HALT_POINT_REASON) return pausedAtLine(step?.title);
  // Parked at a Wait for me stop: "Needs you: <stop>", as its chip says.
  const what = step ? (stepActor(step, kinds) === "you" ? (flight.state === "waiting_you" ? perchedOnYou(step.title) : perchLabel(step.title)) : step.title) : "";
  const why = perchWhy(flight);
  return what && why ? what + " — " + why : what || why;
}

/** One flight perched on you (or halted): its headline (a press flies the
 * sky to its line — a session's, or the route itself when it runs on its
 * own), where it stopped and why, and the perch block — the checklist with
 * Done / Skip, Retry / Skip when it halted, Carry on at a halt point. */
export function PerchRow({ flight, kinds, onFocus, onFocusFlight }: { flight: Flight; kinds?: readonly StepKindDef[] | null; onFocus(title: string): void; onFocusFlight?(id: string): void }) {
  const halted = flight.state === "halted";
  // Its session closed under it: nothing to fly to, no agent to fix it —
  // Stop the route ends it (YouStepActions `gone`).
  const gone = sessionGone(flight, useInstances().data);
  // The subject's headline, else the session's shown name (never its raw title).
  const head = flight.subject?.title || flight.subject?.id || !flight.session ? flightHeadline(flight) : windowName(flight.session);
  const go = () => (flight.session ? onFocus(flight.session) : onFocusFlight?.(flight.id));
  return (
    <div className={"sky-perch" + (halted ? " is-halted" : "")} data-flight={flight.id}>
      {gone ? (
        <span className="sky-perch-name" title={windowName(flight.session) + " is closed"}>
          {head}
        </span>
      ) : (
        <button type="button" className="sky-perch-name" title={flight.session ? "Show " + windowName(flight.session) + "'s route" : "Show this route on the Canvas"} onClick={go}>
          {head}
        </button>
      )}
      <div className="sky-perch-step muted">{perchLine(flight, kinds)}</div>
      <YouStepActions flight={flight} gone={gone} />
    </div>
  );
}


/** Any other row of the one Needs-you list (lib/needsYou): a session asking
 * you something (its question and the answer strip — the bell's own), an
 * approval or escalation (the bell's waiting row) or a plan waiting for Go —
 * or a row of the drawer's Offline list (an agent not running, with its
 * Restart). A press on its name flies the sky to its route. */
function NeedsLine({ row, onFocus }: { row: NeedsYouRow; onFocus(title: string): void }) {
  const { data: instances } = useInstances();
  const inst = row.title ? instances?.find((i) => i.title === row.title) : undefined;
  if (row.waiting) {
    return (
      <div className="sky-perch sky-needs-wait" data-needs={row.key}>
        <OutboxWaitingRow w={row.waiting} row={inst} shown={windowName} group={row.waiting.run?.name || ""} />
      </div>
    );
  }
  const a = row.attn;
  // An offline agent (the Offline list): its remedy right here, as on the
  // rail — Restart (a session held offline after a crash is started with
  // startSession, which releases the hold) — not a bare "Offline".
  const ss = inst ? deriveSessionState(inst) : null;
  const revive = row.kind === "broken" && ss?.state === "offline" && (ss.restartable || ss.held) ? (ss.held ? "start" : "restart") : "";
  const what = row.plan ? "Plan ready — review & Go" : revive && ss ? ss.hint : a?.reason || "";
  return (
    <div className={"sky-perch sky-needs-" + row.kind} data-needs={row.key}>
      {row.title ? (
        <button type="button" className="sky-perch-name" title={"Show " + windowName(row.title) + "'s route"} onClick={() => onFocus(row.title)}>
          {windowName(row.title)}
        </button>
      ) : null}
      {what && row.kind !== "asking" && <div className="sky-perch-step muted">{what}</div>}
      {row.kind === "asking" && a ? (
        <AnswerStrip
          title={row.title}
          activity={a.question !== undefined ? "idle" : "clarify"}
          question={a.question}
          variant="bell"
          onOpen={() => onFocus(row.title)}
          onReply={() => openAsk(row.title)}
        />
      ) : row.plan ? (
        <button type="button" className="btn btn-primary btn-sm fl-btn" onClick={() => useUi.getState().openMap(row.title, { section: "plan" })}>
          Review the plan
        </button>
      ) : revive ? (
        <ReviveButton title={row.title} start={revive === "start"} provider={inst?.provider} />
      ) : null}
    </div>
  );
}


/** The drawer's Restart for an offline agent (a held one: startSession). */
function ReviveButton({ title, start, provider }: { title: string; start: boolean; provider?: string }) {
  const fresh = lacks(provider, "resume");
  const [busy, setBusy] = useState(false);
  const word = ACTION_WORDS.restart;
  return (
    <button
      type="button"
      className="btn btn-primary btn-sm fl-btn"
      disabled={busy}
      title={(start ? "Restart the agent — it was held offline after a crash" : fresh ? "Relaunch the agent" : "Relaunch the agent, resuming its conversation") + (fresh ? ". " + fresh : "")}
      onClick={() => {
        setBusy(true);
        void (start ? startSession(title) : reviveSession(title)).finally(() => setBusy(false));
      }}
    >
      {busy ? "Restarting…" : word}
    </button>
  );
}

/** The broad list's offline agents (lib/needsYou `attentionRows`, kind
 * broken, whose state is offline): the drawer's Offline list. Not counted —
 * `useNeedsYou` never has them. */
function useOfflineRows(): NeedsYouRow[] {
  const rows = useAttentionRows();
  const { data: instances } = useInstances();
  const byTitle = new Map((instances || []).map((i) => [i.title, i]));
  return rows.filter((r) => {
    if (r.kind !== "broken" || !r.title) return false;
    const inst = byTitle.get(r.title);
    return !!inst && deriveSessionState(inst).state === "offline";
  });
}

/** What the drawer is called: what it holds now that Needs you is a view of
 * its own and waiting work starts from Incoming (T-038, T-053) — agents that
 * closed and routes that finished. It was "Offline and finished" (judge 2 N9
 * read it twice; "Offline" is not the state's word, Agent closed is). */
export const DRAWER_NAME = "Not running";

/** The folded drawer's tab, in the sky's band (judge pass 2 m7): one pill at
 * the band's start that opens the drawer, with the count of offline agents
 * when there are any (muted: an offline agent doesn't need you). What needs
 * you is the Needs you view's, never counted here a second time. */
export function DrawerBandTab({ onOpen }: { onOpen(): void }) {
  const offline = useOfflineRows().length;
  return (
    <button type="button" className="sky-drawer-tab sky-band-drawer" aria-expanded={false} title="Agents that closed and routes that finished: open the drawer" onClick={onOpen} data-tour="flights-drawer">
      <span className="sky-drawer-tab-word">{DRAWER_NAME}</span>
      {offline > 0 && <span className="fl-count muted">{offline}</span>}
    </button>
  );
}

export interface SkyDrawerProps {
  open: boolean;
  onToggle(): void;
  /** Fly the sky to a session's line. */
  onFocus(title: string): void;
  /** Fly the sky to a route with no session (one running on its own). */
  onFocusFlight?(id: string): void;
}

export function SkyDrawer({ open, onToggle, onFocus }: SkyDrawerProps) {
  const flightsQ = useFlights();
  const kinds = useFlightKinds().data;
  const [landedOpen, setLandedOpen] = useState(false);

  const flights: Flight[] = flightsQ.data || [];
  // Offline agents: listed under their own head, never counted as needing you.
  const offline = useOfflineRows();
  const landed = flights.filter((f) => !isLive(f)).sort((a, b) => (b.finished || b.updated) - (a.finished || a.updated)).slice(0, 20);
  const empty = !offline.length && !landed.length;

  return (
    // Folded, the drawer draws nothing here: its tab is the band's
    // (`DrawerBandTab`). Open, its tab folds it away again.
    <aside className={"sky-drawer" + (open ? " open" : "")} aria-label={DRAWER_NAME} data-tour={open ? "flights-drawer" : undefined} hidden={!open}>
      <button type="button" className="sky-drawer-tab" aria-expanded={open} title={open ? "Fold the drawer away" : "Agents that closed and routes that finished"} onClick={onToggle}>
        <span className="sky-drawer-tab-word">{DRAWER_NAME}</span>
        {offline.length > 0 && <span className="fl-count muted">{offline.length}</span>}
      </button>
      {open && (
        <div className="sky-drawer-body">
          {flightsQ.data === null && (
            <p className="fl-note muted" role="status">
              This server can't run routes yet. Update MindFlock to run them.
            </p>
          )}
          {empty && flightsQ.data !== null && <p className="fl-empty muted">No agent has closed and no route has finished yet.</p>}
          {offline.length > 0 && (
            <section className="fl-group fl-group-offline" id="fl-group-offline" aria-labelledby="fl-group-offline-h">
              <h3 id="fl-group-offline-h" className="fl-group-head">
                {STATE_WORDS.offline.label}
                <span className="fl-count muted">{offline.length}</span>
              </h3>
              {offline.map((r) => (
                <NeedsLine key={r.key} row={r} onFocus={onFocus} />
              ))}
            </section>
          )}
          {landed.length > 0 && (
            <details className="fl-group fl-group-landed" open={landedOpen} onToggle={(e) => setLandedOpen((e.target as HTMLDetailsElement).open)}>
              <summary className="fl-group-head">
                Finished<span className="fl-count muted">{landed.length}</span>
              </summary>
              {landedOpen && landed.map((f) => <FlightCard key={f.id} flight={f} kinds={kinds} />)}
            </details>
          )}
        </div>
      )}
    </aside>
  );
}
