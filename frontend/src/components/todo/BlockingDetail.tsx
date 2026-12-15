/** The right side of To-do for a Blocking row (components/todo/TodoDialog).
 * Its own file: it draws the Sky's perch block (flights/SkyDrawer), which the
 * row — imported by the bell — must not pull in early.
 *
 * Head: the row's chip, its name and purpose (the row's words, TodoRow).
 * Then what is waiting, whole:
 *  - a prompt: the command and the agent's own question, with the same
 *    choices the agent offers ("1 Yes", "2 Yes, and don't ask again…",
 *    "3 No, and tell Claude what to do differently…") — pressed as you, under
 *    the dialog's id, exactly as the row's buttons and the phone's card do.
 *    A prompt the provider couldn't read off the screen still says what it
 *    asks (the session's ask signal) and offers Answer (the ask pop-up);
 *  - a question in words: the question and Answer;
 *  - a route's stop: the Sky's perch block, every remedy;
 *  - a team run's approval or escalation: its whole waiting card;
 * and the doors: the session, its route on the Sky. */

import { useFlightKinds } from "../../state/queries";
import { useRuns } from "../../state/runs";
import { useUi } from "../../state/store";
import { openSession } from "../../lib/quietSession";
import { openAsk } from "../../lib/ask";
import { windowName } from "../../lib/windowName";
import { PerchRow } from "../flights/SkyDrawer";
import { WaitingRow } from "../outbox/WaitingRow";
import { blockingName } from "./BlockingRow";
import { PromptChoices, RouteActions, pressable, useRowInstance, useRowPrompt } from "./TodoRow";
import { FailureFacts } from "../unattended/FailureFacts";
import { rowFailure } from "../../lib/unattended";
import { isQuestion, rowAsk, rowChip, rowPurpose } from "./todoWords";
import type { NeedsYouRow } from "../../lib/needsYou";
import { ACTION_WORDS } from "../../lib/stateWords";
import { StateChip } from "../ui/StateChip";
import { btnClass } from "../ui/Button";

export function BlockingDetail({ it, leave }: { it: NeedsYouRow; leave(): void }) {
  const inst = useRowInstance(it);
  const kinds = useFlightKinds().data;
  const { data: runs } = useRuns();
  const strip = useRowPrompt(it, inst);
  const d = strip.state.dialog;
  const chip = rowChip(it, inst, d);
  const name = blockingName(it);
  const purpose = rowPurpose(it, inst);
  const ask = rowAsk(it, inst, d);
  const question = it.kind === "asking" && isQuestion(it, inst, d);
  const failure =
    it.waiting?.kind === "unattended" && it.waiting.unattended?.reason?.text
      ? it.waiting.unattended.reason
      : it.kind === "halted" || it.kind === "wait_for_me"
        ? rowFailure(inst)
        : null;
  const canPress = it.kind === "asking" && !question && pressable(d);
  const showOnSky = (title: string) => {
    leave();
    useUi.getState().showSky(title);
  };
  const runId = it.waiting?.run?.id || "";
  // A team run's item (not a route's stop): its own card, with its buttons.
  const teamCard = !!it.waiting && !it.flight && it.kind === "approval";
  return (
    <div className="todo-detail todo-blocking-detail" data-needs={it.key} data-kind={it.kind}>
      <div className="todo-detail-top">
        <StateChip label={chip.label} tone={chip.tone} size="md" className="todo-chip" />
        {inst?.device && <span className="todo-row-device muted">{String(inst.device)}</span>}
      </div>
      <h3 className="todo-detail-title">{name}</h3>
      {purpose && purpose !== name && <p className="todo-detail-purpose">{purpose}</p>}
      {it.title && it.title !== name && <div className="todo-detail-sub muted mono">{it.title}</div>}

      {it.kind === "asking" && (
        <section className="todo-prompt" aria-label={question ? "The question" : "The prompt"} data-dialog={d?.id || undefined}>
          {d?.heading && <div className="todo-prompt-heading">{d.heading}</div>}
          {ask.code && (
            <pre className="todo-prompt-cmd">
              <code>{ask.code}</code>
            </pre>
          )}
          {ask.text ? (
            <p className="todo-prompt-q">{ask.text}</p>
          ) : (
            <p className="todo-prompt-q muted">{strip.state.phase === "loading" ? "Reading the prompt…" : "It is waiting on you."}</p>
          )}
          <div className="todo-prompt-acts">
            {canPress ? (
              <PromptChoices state={strip.state} pick={strip.pick} wide />
            ) : (
              <button
                type="button"
                className={btnClass("primary")}
                onClick={() => {
                  leave();
                  openAsk(it.title);
                }}
              >
                {ACTION_WORDS.answer}
              </button>
            )}
          </div>
          {strip.state.note && <p className="todo-prompt-note">{strip.state.note}</p>}
          {!canPress && !question && !!d && strip.state.phase === "ready" && (
            // The screen is there but its choices couldn't be read: say so,
            // rather than offer a box to type a yes into.
            <p className="todo-prompt-note muted">Its choices couldn’t be read from the screen — answer it in the pop-up or open the session.</p>
          )}
        </section>
      )}

      {failure ? (
        // A run that started by itself: why, the stop, when, the fix, and
        // what Retry does.
        <FailureFacts failure={failure} />
      ) : (
        it.kind !== "asking" && ask.text && !teamCard && <p className="todo-detail-reason">{ask.text}</p>
      )}

      {!it.flight && inst?.device && (it.kind === "wait_for_me" || it.kind === "halted") && (
        // A route on another of your devices: its stop's buttons act there
        // (lib/routeRemote) — its full route is not on this server.
        <div className="todo-detail-acts todo-detail-remote">
          <RouteActions it={it} inst={inst} open={null} openLead={null} />
        </div>
      )}

      {it.flight && (
        // The stop and its own buttons — the same block the Sky's Needs you
        // drawer draws for it.
        <div className="todo-detail-stop">
          <div className="todo-detail-label">{it.flight.plan_name}</div>
          <PerchRow
            flight={it.flight}
            kinds={kinds}
            onFocus={(t) => showOnSky(t)}
            onFocusFlight={() => {
              leave();
              useUi.getState().showSky();
            }}
          />
        </div>
      )}

      {teamCard && it.waiting && (
        <div className="todo-detail-card">
          <WaitingRow
            w={it.waiting}
            row={inst}
            shown={windowName}
            group={runId ? it.waiting.run?.name || runs?.find((r) => r.id === runId)?.name || "" : ""}
            runInfo={runId ? runs?.find((r) => r.id === runId) : undefined}
          />
        </div>
      )}

      <div className="todo-detail-acts">
        {it.plan ? (
          <button
            type="button"
            className={btnClass("primary")}
            onClick={() => {
              leave();
              useUi.getState().openMap(it.title, { section: "plan" });
            }}
          >
            Open the plan
          </button>
        ) : null}
        {inst && (
          <button
            type="button"
            className={btnClass("secondary") + " todo-open-session"}
            onClick={() => {
              leave();
              // A quiet session (an agent check) is un-quieted first.
              openSession(it.title);
            }}
          >
            Open session
          </button>
        )}
        {inst && (it.kind === "wait_for_me" || it.kind === "halted") && (
          <button type="button" className={btnClass("ghost")} onClick={() => showOnSky(it.title)}>
            Show its route
          </button>
        )}
      </div>
    </div>
  );
}
