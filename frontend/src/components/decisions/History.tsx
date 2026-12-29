/** Your answers, a page of the Needs you view (SPEC §6.3, T-173): every
 * answer you gave — what you said, to which session, what came of it, when
 * — read from the server (`GET /api/decisions?answers=1`, backend
 * core/needs_you), so the desktop and the phone list the same record. An
 * answer from the phone or the CLI is here too. A session's own History (in
 * its menu) is another thing and never shares this name.
 *
 * A server too old to keep the record: the answers given in this browser
 * (components/decisions/AnswerHistory) instead. Pure helpers first. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ANSWERS_KEY, type ServerAnswer } from "../../lib/oneList";
import { answeredWhen } from "../../lib/answerLog";
import { CHANGE_THIS, changeAt } from "../../lib/changeAt";
import { openSettings } from "../../lib/openSettings";
import { btnClass } from "../ui/Button";
import { Icon } from "../../icons";
import { AnswerHistory } from "./AnswerHistory";
import "./AnswerHistory.css";

export const ANSWERS_PAGE_HEAD = "Your answers";
export const ANSWERS_PAGE_LINE = "Every answer you gave: what you said, to which session, and what came of it. The same list on your phone.";
export const ANSWERS_PAGE_EMPTY = "Nothing answered yet. Each answer you give, here, on a tile, on your phone or in the CLI, is listed here.";

/** The record's query key (lib/oneList): under the one list's, so the same
 * refetch that follows `decisions.changed` reads it again, and every answer
 * given here reads it again too (`refreshAnswers`). */
export { ANSWERS_KEY };

/** What came of an answer, in one line: the server's outcome, else the note
 * you sent in quotes, else nothing. Pure. */
export function cameOf(a: Pick<ServerAnswer, "outcome" | "note" | "undone">): string {
  if (a.undone) return "Undone";
  if (a.note) return "“" + a.note + "”";
  return a.outcome || "";
}

/** Where it was given, when not here: "on your phone". Pure. */
export function fromWords(source: string): string {
  return source === "phone" ? "on your phone" : "";
}

/** The record from a body of `GET /api/decisions?answers=1`; null when the
 * server keeps none (an older one). Pure. */
export function parseAnswers(body: unknown): ServerAnswer[] | null {
  const b = (body && typeof body === "object" ? body : {}) as { answers?: unknown };
  if (!Array.isArray(b.answers)) return null;
  return b.answers.filter((a): a is ServerAnswer => !!a && typeof a === "object" && typeof (a as ServerAnswer).said === "string");
}

async function fetchAnswers(): Promise<ServerAnswer[] | null> {
  try {
    return parseAnswers(await api("/api/decisions?answers=1"));
  } catch {
    return null;
  }
}

/** A question no agent asked (Can mac-mini take sessions…?): the answer is
 * changed where its own No line said, in Settings (lib/changeAt). */
function ChangeThis({ kind }: { kind: string }) {
  const p = changeAt(kind);
  if (!p) return <span />;
  return (
    <button type="button" className={btnClass("ghost", "sm") + " ans-change"} onClick={() => openSettings(p.screen)} title={"Change it in " + p.where}>
      {CHANGE_THIS}
    </button>
  );
}

export function YourAnswers({ nameOf, onOpen }: { nameOf(t: string): string; onOpen(t: string): void }) {
  const q = useQuery({ queryKey: ANSWERS_KEY, queryFn: fetchAnswers, staleTime: 5_000 });
  if (q.isLoading) return null;
  const rows = q.data;
  // A server that keeps no record: this browser's own.
  if (!rows) return <AnswerHistory nameOf={nameOf} onOpen={onOpen} />;
  const now = Date.now();
  return (
    // The page's head already says "Your answers" (DecisionsView): the
    // section says what is in it.
    <section className="ans-history" id="your-answers" aria-label={ANSWERS_PAGE_HEAD}>
      <p className="ans-note">{rows.length ? ANSWERS_PAGE_LINE : ANSWERS_PAGE_EMPTY}</p>
      {rows.length > 0 && (
        <ol className="ans-list" id="your-answers-list">
          {rows.map((a) => {
            const who = a.session ? nameOf(a.session) : a.subject || "Your list";
            const from = fromWords(a.source);
            return (
              <li key={a.id} className={"ans-row" + (a.undone ? " is-undone" : "")}>
                <span className="ans-when">{answeredWhen(a.at * 1000, now)}</span>
                <span className="ans-who">{who}</span>
                <span className="ans-want" title={a.asked}>
                  <Icon name="check" size={12} /> {a.said}
                  {from ? " · " + from : ""}
                </span>
                <span className="ans-said" title={cameOf(a)}>
                  {cameOf(a)}
                </span>
                {a.session ? (
                  <button type="button" className={btnClass("ghost", "sm")} onClick={() => onOpen(a.session)} title={"Open " + who}>
                    Open
                  </button>
                ) : (
                  <ChangeThis kind={a.kind} />
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
