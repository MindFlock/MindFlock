/** History › "What you answered": the record of answers given in this
 * browser (lib/answerLog) — when, to which session, what was asked and
 * what you said. History used to list to-dos only: after ten answers it
 * read "No history yet", and nothing recorded what was answered. An answer
 * already sent cannot be taken back here; the record is how you check it,
 * and Open goes to the session to put it right. */

import { useSyncExternalStore } from "react";
import { answerLog, answeredWhen, subscribeAnswers, type Answered } from "../../lib/answerLog";
import { btnClass } from "../ui/Button";
import "./AnswerHistory.css";

export const ANSWERS_HEAD = "What you answered";
export const ANSWERS_NOTE = "Kept in this browser. An answer already sent cannot be taken back here: open the session to put it right.";
export const ANSWERS_EMPTY = "Nothing answered yet. Each answer you give in Needs you, the ask pop-up or a row is listed here.";

export function AnswerRows({ rows, now, nameOf, onOpen }: { rows: readonly Answered[]; now: number; nameOf(t: string): string; onOpen?(t: string): void }) {
  return (
    <ol className="ans-list">
      {rows.map((a, i) => (
        <li key={a.at + ":" + i} className={"ans-row" + (a.undone ? " is-undone" : "")}>
          <span className="ans-when">{answeredWhen(a.at, now)}</span>
          <span className="ans-who">{a.title ? nameOf(a.title) : a.subject || "Your list"}</span>
          <span className="ans-want" title={a.want}>
            {a.want || "A card"}
          </span>
          <span className="ans-said">
            {a.answer}
            {a.undone ? " (undone)" : ""}
          </span>
          {a.title && onOpen && (
            <button type="button" className={btnClass("ghost", "sm")} onClick={() => onOpen(a.title)} title={"Open " + nameOf(a.title)}>
              Open
            </button>
          )}
        </li>
      ))}
    </ol>
  );
}

export function AnswerHistory({ nameOf, onOpen }: { nameOf(t: string): string; onOpen(t: string): void }) {
  const rows = useSyncExternalStore(subscribeAnswers, answerLog, answerLog);
  return (
    <section className="ans-history" id="answer-history" aria-labelledby="answer-history-h">
      <h3 className="todo-group-head mf-section-label" id="answer-history-h">
        {ANSWERS_HEAD}
        {rows.length > 0 && <span className="todo-count is-quiet">{rows.length}</span>}
      </h3>
      <p className="ans-note">{rows.length ? ANSWERS_NOTE : ANSWERS_EMPTY}</p>
      {rows.length > 0 && <AnswerRows rows={rows} now={Date.now()} nameOf={nameOf} onOpen={onOpen} />}
    </section>
  );
}
