/** After an answer (w152): what it set in motion, step by step — the
 * server's `after` on Your answers (`GET /api/decisions?answers=1`, backend
 * core/projects `answers_after`: from the session's route or the project's
 * facts, never guessed). Drawn under the answered card's struck row in the
 * list and under the answer in Your answers. Pure helpers first. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ANSWERS_KEY, type AfterStep, type ServerAnswer, type ServerCard } from "../../lib/oneList";
import { answeredWhen } from "../../lib/answerLog";
import { Icon } from "../../icons";
import "./AnswerHistory.css";

const STATES = new Set(["done", "now", "next"]);

/** The server's `after`, read safely: steps with words and a known state. */
export function parseAfter(raw: unknown): AfterStep[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter((s): s is AfterStep => !!s && typeof s === "object" && typeof (s as AfterStep).text === "string" && !!(s as AfterStep).text.trim() && STATES.has((s as AfterStep).state));
}

/** The record from a body of `GET /api/decisions?answers=1`; null when the
 * server keeps none (an older one). Pure. */
export function parseAnswers(body: unknown): ServerAnswer[] | null {
  const b = (body && typeof body === "object" ? body : {}) as { answers?: unknown };
  if (!Array.isArray(b.answers)) return null;
  return b.answers.filter((a): a is ServerAnswer => !!a && typeof a === "object" && typeof (a as ServerAnswer).said === "string");
}

export async function fetchAnswers(): Promise<ServerAnswer[] | null> {
  try {
    return parseAnswers(await api("/api/decisions?answers=1"));
  } catch {
    return null;
  }
}

/** The record, shared by Your answers and the list (one query). */
export function useServerAnswers(): ServerAnswer[] | null | undefined {
  return useQuery({ queryKey: ANSWERS_KEY, queryFn: fetchAnswers, staleTime: 5_000 }).data;
}

/** The answer a struck row is: its card's own (by id or ref), else the
 * newest to its session given since it asked (both in seconds); never one
 * taken back. The record is newest first. Pure. */
export function answerFor(row: { card?: Pick<ServerCard, "id" | "ref">; title?: string; since?: number }, answers: readonly ServerAnswer[] | null | undefined): ServerAnswer | null {
  const live = (answers || []).filter((a) => !a.undone);
  const c = row.card;
  if (c) {
    const own = live.find((a) => (!!a.card && a.card === c.id) || (!!a.ref && a.ref === c.ref));
    if (own) return own;
  }
  if (!row.title) return null;
  const since = row.since && row.since > 0 ? row.since : 0;
  return live.find((a) => a.session === row.title && a.at >= since) || null;
}

/** Whether an answer can still be taken back from its row: the deck can undo
 * it (lib/deckSend `undoKind`) and nothing it set in motion is done yet. */
export function takeBackable(deckCan: boolean, steps: readonly AfterStep[]): boolean {
  return deckCan && !steps.some((s) => s.state === "done");
}

const WORD: Record<AfterStep["state"], string> = { done: "Done", now: "Now", next: "Next" };

/** The steps, in the server's order: done ✓ (with when), now, next. */
export function AfterSteps({ steps, now }: { steps: readonly AfterStep[]; now: number }) {
  if (!steps.length) return null;
  return (
    <ol className="after-steps">
      {steps.map((s, i) => (
        <li key={i} className="after-step" data-state={s.state}>
          <span className="after-mark" aria-hidden="true">
            {s.state === "done" ? <Icon name="check" size={12} /> : null}
          </span>
          <span className="sr-only">{WORD[s.state]}: </span>
          <span className="after-text">{s.text}</span>
          {s.state === "done" && s.at ? <span className="after-at"> · {answeredWhen(s.at * 1000, now)}</span> : null}
        </li>
      ))}
    </ol>
  );
}
