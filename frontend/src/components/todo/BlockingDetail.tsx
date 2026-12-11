/** The right side of To-do for a Blocking row (components/todo/TodoDialog).
 * Its own file: it draws the Sky's perch block (flights/SkyDrawer), which the
 * row — imported by the bell — must not pull in early. */

import type { Instance } from "../../api/types";
import { useFlightKinds, useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { openSession } from "../../lib/quietSession";
import { openAsk } from "../../lib/ask";
import { PerchRow } from "../flights/SkyDrawer";
import { BLOCKING_KIND_LABEL, blockingName, blockingReason } from "./BlockingRow";
import type { NeedsYouRow } from "../../lib/needsYou";

/** The right side for a Blocking row: what is waiting (the session, why),
 * the stop with its own actions when a route waits (the Sky's perch block:
 * a Wait for me checklist with Done / Skip, Retry / Skip, Carry on), and the
 * doors — the session, its question, its plan, its route on the Sky. */
export function BlockingDetail({ it, leave }: { it: NeedsYouRow; leave(): void }) {
  const { data: instances = [] } = useInstances();
  const kinds = useFlightKinds().data;
  const inst: Instance | undefined = it.title ? instances.find((i) => i.title === it.title) : undefined;
  const a = it.attn;
  const question = a?.p === 0 ? (typeof a.question === "string" ? a.question : "") : "";
  const snippet = a?.snippet ? (typeof a.snippet === "string" ? a.snippet : JSON.stringify(a.snippet)) : "";
  const showOnSky = (title: string) => {
    leave();
    useUi.getState().showSky(title);
  };
  return (
    <div className="todo-detail todo-blocking-detail" data-needs={it.key} data-kind={it.kind}>
      <div className="todo-detail-kind">{BLOCKING_KIND_LABEL[it.kind] || it.kind}</div>
      <h3 className="todo-detail-title">{blockingName(it)}</h3>
      {it.title && it.title !== blockingName(it) && <div className="todo-detail-sub muted mono">{it.title}</div>}
      <p className="todo-detail-reason">{blockingReason(it)}</p>
      {question && <blockquote className="todo-detail-question">{question}</blockquote>}
      {!question && snippet && <blockquote className="todo-detail-question">“{snippet}”</blockquote>}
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
      {it.plan ? (
        <p className="muted">
          {it.plan} planned file{it.plan === 1 ? "" : "s"} — review the plan on the session's Map and press Go.
        </p>
      ) : null}
      <div className="todo-detail-acts">
        {it.kind === "asking" && it.title && (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              leave();
              openAsk(it.title);
            }}
          >
            Answer…
          </button>
        )}
        {it.plan ? (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              leave();
              useUi.getState().openMap(it.title, { section: "plan" });
            }}
          >
            Review the plan
          </button>
        ) : null}
        {inst && (
          <button
            type="button"
            className="test-btn todo-open-session"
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
          <button type="button" className="test-btn" onClick={() => showOnSky(it.title)}>
            Show its route
          </button>
        )}
      </div>
    </div>
  );
}
