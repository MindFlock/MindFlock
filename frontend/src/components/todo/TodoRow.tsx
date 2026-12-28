/** THE row of To-do's "Need you" group — one component for every kind of
 * stop, so the list reads as one list. Calm: one line each, one action.
 *
 *   name  [chip]                                       (device)
 *   what it asks, one line: `uv add redis` — Do you want to proceed?
 *   [1 Yes] [⋯]          ⋯ shows the rest in place: [2 Always] [3 No…] [Open]
 *
 * (The purpose and the whole prompt are on the right, BlockingDetail.)
 * The buttons are the stop's own (common.md's words): a permission prompt's
 * own choices, read from the agent's screen (GET /dialog — never a free-text
 * box for a yes/no); Answer for a question in words (the ask pop-up); Done /
 * Skip at a Wait for me stop; Carry on / Skip at a halt point; Retry (or the
 * remedy that leads) / Skip on a halted route; Open for the rest. A press on
 * the row selects it and the right side (BlockingDetail) shows the whole
 * prompt with the same choices, or the stop with every remedy. */

import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import type { Dialog, DialogOption, Instance } from "../../api/types";
import { useFlightKinds, useFlights, useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { openSession } from "../../lib/quietSession";
import { StateChip } from "../ui/StateChip";
import { btnClass } from "../ui/Button";
import { windowName } from "../../lib/windowName";
import { openAsk } from "../../lib/ask";
import { isSelect, selectStage } from "../../lib/askSelect";
import { verifyOf } from "../../lib/sessionState";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { controlFlight, flyAgain, stepDone, stepFix, stepRetry, stepSkip } from "../../lib/flightsApi";
import { canFixStep, haltedRemedies, retryWorksGone, sessionGone, stepGap, type Flight } from "../../lib/flights";
import { askOffers, flightAsk } from "../../lib/stopAsks";
import { FLIGHT_PAUSED, deviceOfTitle, type NeedsYouRow, type FlightWaiting } from "../../lib/needsYou";
import { remoteRouteAct } from "../../lib/routeRemote";
import type { RouteVerb } from "../../lib/unattended";
import { optionLabel, primaryIndex, useAnswerStrip, type StripState } from "../AnswerStrip";
import { doWaitAction, skipPausedStop } from "../outbox/WaitingRow";
import { waitingActions } from "../outbox/outbox";
import { blockingName } from "./BlockingRow";
import { isQuestion, rowAsk, rowChip } from "./todoWords";
import { ACTION_WORDS } from "../../lib/stateWords";
import { Icon } from "../../icons";

/** The session behind a row (undefined: a route or a team-run item with no
 * session here). */
export function useRowInstance(it: Pick<NeedsYouRow, "title">): Instance | undefined {
  const { data: instances = [] } = useInstances();
  return it.title ? instances.find((i) => i.title === it.title) : undefined;
}

/** The prompt an asking row waits on, read from the agent's screen while it
 * is a prompt (not a question in words): the strip's own fetch, answered
 * latch and dialog-id guard (components/AnswerStrip `useAnswerStrip`). */
export function useRowPrompt(it: NeedsYouRow, inst: Instance | undefined) {
  const prompt = it.kind === "asking" && it.attn?.question === undefined && inst?.asking?.kind !== "question";
  return useAnswerStrip(it.title, prompt && !!it.title, { activity: inst?.activity || "" });
}

/** The prompt's choices can be pressed from here: read, parsed, and a single
 * press (Claude's multi-step question prompt is walked in the ask pop-up). */
export function pressable(d: Dialog | null | undefined): d is Dialog {
  return !!d && d.parsed && d.options.length > 0 && !(isSelect(d) && (d.multi || selectStage(d) === "review"));
}

/** A prompt's choices as buttons: "1 Yes", "2 Always", "3 No…" in the row
 * (`wide` false), the dialog's own fuller words in the detail. "Always"
 * is never the primary. */
export function PromptChoices({ state, pick, wide }: { state: StripState; pick(key: string): boolean; wide?: boolean }) {
  const d = state.dialog;
  // A row's buttons are the small size; the detail pane's, the default.
  const size = wide ? "md" : "sm";
  if (!pressable(d)) return null;
  const busy = state.phase === "sending" || state.phase === "answered";
  const prim = primaryIndex(d.options);
  return (
    <>
      {d.options.map((o, i) => (
        <button
          key={o.key}
          type="button"
          className={btnClass(i === prim ? "primary" : "secondary", size) + " todo-choice" + (state.picked === o.key ? " picked" : "")}
          data-key={o.key}
          data-kind={o.kind}
          disabled={busy}
          title={"Press " + o.key + ": " + o.label}
          onClick={() => void pick(o.key)}
        >
          <span className="todo-choice-key">{o.key}</span>
          {wide ? fullLabel(o) : optionLabel(o, "bell", d)}
        </button>
      ))}
      {state.phase === "sending" && <span className="todo-choice-state muted">Sending…</span>}
      {state.phase === "answered" && <span className="todo-choice-state muted">Answered</span>}
    </>
  );
}

/** The detail's label: the dialog's own words, "(esc)" dropped; an option
 * that asks what to do instead says so with "…". */
function fullLabel(o: DialogOption): string {
  const words = o.label.replace(/\s*\(esc\)\s*$/i, "").trim() || optionLabel(o, "thread");
  return o.kind === "no" && !words.endsWith("…") ? words + "…" : words;
}

/** Enter / Space on the row itself (never a button in it) selects it. */
function rowKey(e: KeyboardEvent<HTMLElement>) {
  if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  e.currentTarget.click();
}

export interface TodoRowProps {
  it: NeedsYouRow;
  /** A press on the row (not one of its buttons). */
  onSelect(): void;
  /** Close the dialog before going somewhere else. */
  leave(): void;
  selected?: boolean;
  flashing?: boolean;
}

export function TodoRow({ it, onSelect, leave, selected, flashing }: TodoRowProps) {
  const [more, setMore] = useState(false);
  const inst = useRowInstance(it);
  // Rows are named by windowName, which reads renames from the store.
  useUi((s) => s.aliases);
  const strip = useRowPrompt(it, inst);
  const d = strip.state.dialog;
  const chip = rowChip(it, inst, d);
  const ask = rowAsk(it, inst, d);
  const name = blockingName(it);
  const device = inst?.device ? String(inst.device) : "";
  return (
    <div
      className={"todo-row" + (selected ? " is-selected" : "") + (flashing ? " flash" : "")}
      role="button"
      tabIndex={0}
      onKeyDown={rowKey}
      onClick={onSelect}
      aria-current={selected ? "true" : undefined}
      data-needs={it.key}
      data-kind={it.kind}
      data-attn={it.title || undefined}
      data-run={it.waiting?.run?.id || undefined}
    >
      <div className="todo-row-top">
        <span className="todo-row-name">{name}</span>
        <StateChip label={chip.label} tone={chip.tone} title={ask.text || undefined} className="todo-chip" />
        {device && (
          <span className="todo-row-device muted" title={"Runs on " + device}>
            {device}
          </span>
        )}
      </div>
      {(ask.code || ask.text) && (
        <div className="todo-row-ask" title={[ask.code, ask.text].filter(Boolean).join(" — ")}>
          {ask.code && <code>{ask.code}</code>}
          {ask.code && ask.text ? " — " : ""}
          {ask.text}
        </div>
      )}
      {/* Its buttons act; they never also select the row. */}
      <div
        className={"todo-row-acts" + (more ? " is-open" : "")}
        onClick={(e) => e.stopPropagation()}
      >
        <RowActions it={it} inst={inst} strip={strip} leave={leave} />
        {/* The first action shows; ⋯ shows the others in place (CSS hides
            it when there are none). */}
        <button
          type="button"
          className={btnClass("secondary", "sm") + " todo-more"}
          aria-expanded={more}
          aria-label={more ? "Fewer actions" : "More actions"}
          title={more ? "Fewer actions" : "More actions: the other choices, Skip, Open"}
          onClick={() => setMore((m) => !m)}
        >
          <Icon name={more ? "chev-l" : "more"} size={14} />
        </button>
      </div>
    </div>
  );
}

type Strip = ReturnType<typeof useRowPrompt>;

/** A row's buttons, by kind (see the file's header). */
function RowActions({
  it,
  inst,
  strip,
  leave,
}: {
  it: NeedsYouRow;
  inst: Instance | undefined;
  strip: Strip;
  leave(): void;
}) {
  // Open: secondary beside a row's own action, primary when it is the row's
  // first and only one — in a row that needs you the first action is always
  // primary (components/ui/Button).
  const openBtn = (lead: boolean) =>
    inst ? (
      <button
        type="button"
        className={btnClass(lead ? "primary" : "secondary", "sm") + " todo-open"}
        title={"Open " + windowName(it.title)}
        onClick={() => {
          leave();
          // A quiet session (an agent check) is un-quieted first.
          openSession(it.title);
        }}
      >
        Open
      </button>
    ) : null;
  const open = openBtn(false);

  if (it.kind === "asking") {
    const d = strip.state.dialog;
    if (pressable(d) && !isQuestion(it, inst, d))
      return (
        <>
          <PromptChoices state={strip.state} pick={strip.pick} />
          {open}
        </>
      );
    // A question in words, a prompt still being read or one that can't be
    // pressed from here: the ask pop-up answers it (typed or spoken).
    return (
      <>
        <button
          type="button"
          className={btnClass("primary", "sm")}
          onClick={() => {
            leave();
            openAsk(it.title);
          }}
        >
          {ACTION_WORDS.answer}
        </button>
        {open}
      </>
    );
  }
  if (it.kind === "wait_for_me" || it.kind === "halted") return <RouteActions it={it} inst={inst} open={open} openLead={openBtn(true)} />;
  if (it.plan)
    return (
      <>
        <button
          type="button"
          className={btnClass("primary", "sm")}
          title="Read the plan on the session's Map and press Go"
          onClick={() => {
            leave();
            useUi.getState().openMap(it.title, { section: "plan" });
          }}
        >
          Open
        </button>
      </>
    );
  // A Verify waiting on a person: its steps.
  const v = inst ? verifyOf(inst) : null;
  if (v?.state === "needs_you")
    return (
      <>
        <button
          type="button"
          className={btnClass("primary", "sm")}
          title="See its Verify steps and confirm them"
          onClick={() => {
            leave();
            openBehaviors({ planId: v.plan || it.title, title: it.title });
          }}
        >
          Open
        </button>
      </>
    );
  // A run that started by itself and didn't succeed: Run it now / Dismiss.
  if (it.waiting?.kind === "unattended") return <UnattendedActions w={it.waiting} open={open} />;
  // A team run's approval or escalation: its buttons and preview are on the
  // right (the whole waiting card); Open the session from here.
  return openBtn(true);
}

/** A failed unattended run's own buttons (outbox waitingActions). */
function UnattendedActions({ w, open }: { w: NonNullable<NeedsYouRow["waiting"]>; open: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const acts = waitingActions(w, { row: !!open, run: false, task: false }).filter((a) => a.key !== "open");
  return (
    <>
      {acts.map((a, i) => (
        <button
          key={a.key}
          type="button"
          className={btnClass(i === 0 ? "primary" : "secondary", "sm")}
          disabled={busy}
          title={a.title}
          onClick={() => {
            setBusy(true);
            void doWaitAction(a.key, w, "", "").finally(() => setBusy(false));
          }}
        >
          {a.label}
        </button>
      ))}
      {open}
    </>
  );
}

/** A route parked on you: the stop's own buttons. */
export function RouteActions({
  it,
  inst,
  open,
  openLead,
}: {
  it: NeedsYouRow;
  inst: Instance | undefined;
  /** Open as a secondary, beside the stop's own action. */
  open: ReactNode;
  /** Open as the row's primary, when it is the only action. */
  openLead: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const flights = useFlights().data;
  const kinds = useFlightKinds().data;
  const { data: instances } = useInstances();
  const w = it.waiting as FlightWaiting | undefined;
  const id = w?.flight?.id || inst?.flight?.id || it.flight?.id || "";
  // The live route first: a waiting snapshot can lag a Skip or Retry, and a
  // Done aimed at the stop it names would land on a stop already passed (409).
  const full: Flight | undefined = useMemo(() => flights?.find((f) => f.id === id) || it.flight, [it.flight, flights, id]);
  const stepId = (full ? full.steps[full.cursor]?.id : "") || w?.flight?.step_id || inst?.flight?.step?.id || "";
  const step = full?.steps.find((s) => s.id === stepId);
  const at = step?.title || w?.flight?.step_title || "";
  const gone = !inst && !!full && sessionGone(full, instances);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };
  if (!id || !stepId) return <>{openLead}</>;
  // A route on another of your devices moves on THERE, by its session (the
  // route and its stops live on that device's server, not this one). A
  // peer's shared session is read-only: Open only.
  const device = deviceOfTitle(it.title);
  if (device && (inst as { remote_peer?: unknown } | undefined)?.remote_peer) return <>{openLead}</>;
  const there = (verb: RouteVerb, here: () => Promise<unknown>) =>
    device ? () => remoteRouteAct({ title: it.title, device, flight: { step_id: stepId } }, verb) : here;
  const skip = (fn: () => Promise<unknown>, title: string) => (
    <button type="button" className={btnClass("secondary", "sm")} disabled={busy} title={title} onClick={() => void run(fn)}>
      Skip
    </button>
  );

  if (it.kind === "halted") {
    const kind = step?.kind || "";
    const remedies = haltedRemedies({
      kind,
      state: full?.state || "halted",
      canFix: !!full && !gone && canFixStep(full),
      gone,
      retryWorks: retryWorksGone(kind, kinds),
      gap: stepGap(full)?.kind,
    }).filter((r) => !device || r === "retry" || r === "skip");
    const lead = remedies[0];
    return (
      <>
        {lead === "again" ? (
          <button type="button" className={btnClass("primary", "sm")} disabled={busy} title="Run the route again: its session reopens" onClick={() => void run(() => flyAgain(id))}>
            Run it again
          </button>
        ) : lead === "fix" ? (
          <button type="button" className={btnClass("primary", "sm")} disabled={busy} title={"Hand the failure to the agent — “" + (at || "this stop") + "” runs again after its fix"} onClick={() => void run(() => stepFix(id, stepId))}>
            Let the agent fix it
          </button>
        ) : (
          <button type="button" className={btnClass("primary", "sm")} disabled={busy} title={"Run “" + (at || "this stop") + "” again"} onClick={() => void run(there("retry", () => stepRetry(id, stepId)))}>
            {ACTION_WORDS.retry}
          </button>
        )}
        {remedies.includes("skip") && skip(there("skip", () => stepSkip(id, stepId)), "Skip “" + (at || "this stop") + "” — the route goes on without it")}
        {open}
      </>
    );
  }
  const paused = w ? w.kind === FLIGHT_PAUSED : (full?.state || inst?.flight?.state) === "paused";
  if (paused)
    return (
      <>
        <button type="button" className={btnClass("primary", "sm")} disabled={busy} title={"Carry on — “" + (at || "this stop") + "” runs and the route goes on"} onClick={() => void run(there("resume", () => controlFlight(id, "resume")))}>
          Carry on
        </button>
        {/* A skip alone leaves a paused route paused at the next stop: carry
            on after it, as the Canvas does (skipPausedStop). */}
        {skip(there("skip_paused", () => skipPausedStop({ id, step: { id: stepId } }, full)), "Skip “" + (at || "this stop") + "” — the route goes on without it")}
        {open}
      </>
    );
  // A Wait for me stop. A Verify stop moves on when its Verify is confirmed
  // (the server refuses Done), and a stop that asks for more than Done (a
  // review out of rounds, checks owed) says so on the right: Open… there.
  const ask = full && full.steps[full.cursor]?.id === stepId ? flightAsk(full) : "";
  if (step?.kind === "verify")
    return (
      <>
        <button type="button" className={btnClass("primary", "sm")} title={"Open the Verify of “" + at + "” — the route goes on once you confirm it"} onClick={() => openBehaviors({ title: it.title })}>
          Open
        </button>
        {skip(() => stepSkip(id, stepId), "Skip “" + (at || "this stop") + "” — the route goes on without it")}
      </>
    );
  // Its answers (and what they answer) are on the right, with the stop.
  if (askOffers(ask)) return <>{openLead}</>;
  return (
    <>
      <button type="button" className={btnClass("primary", "sm")} disabled={busy} title={"Mark “" + (at || "this stop") + "” done — the route goes on"} onClick={() => void run(there("done", () => stepDone(id, stepId)))}>
        Done
      </button>
      {skip(() => stepSkip(id, stepId), "Skip “" + (at || "this stop") + "” — the route goes on without it")}
      {open}
    </>
  );
}
