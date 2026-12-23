/** Needs you, pushed (the pure half; state/queries bridges the events).
 *
 * Two events keep every window in step without waiting for a poll:
 *
 *  - `session.answered` — a prompt was answered (here, in another window, on
 *    the phone, by an agent): the row stops asking at once, so its card, its
 *    rail state and the one count all drop together.
 *  - `session.activity_changed` to `clarify`, with `data.asking` — the row
 *    starts asking at once, and `asking.dialog` is the prompt itself, so the
 *    card paints its question and its buttons from the push.
 *
 * Both only patch the cached rows; the fetch that follows is the truth. */

import type { Dialog, Instance } from "../api/types";
import { normDialog } from "./flockActions";

/** What `session.answered` carries. */
export interface AnsweredData {
  dialog_id?: string | null;
  seq?: number | null;
}

type AskingRow = NonNullable<Instance["asking"]>;

/** Was the prompt `row` shows the one that was answered? An answer that
 * named no prompt (typed into the terminal) answered whichever is up; one
 * that names another ask (the row already moved on) answered nothing here. */
export function answersRow(row: Pick<Instance, "asking" | "activity">, data: AnsweredData): boolean {
  const a = row.asking;
  if (!a || a.kind !== "dialog") return false;
  if (typeof data.seq === "number" && typeof a.seq === "number") return data.seq === a.seq;
  if (data.dialog_id && a.dialog_id) return data.dialog_id === a.dialog_id;
  return true;
}

/** The rows after `title`'s prompt was answered: it stops asking and reads
 * working (the agent has the answer) until the server says what came next.
 * The same array when nothing changes. */
export function rowsAnswered(rows: Instance[], title: string, data: AnsweredData): Instance[] {
  const at = rows.findIndex((r) => r.title === title);
  if (at < 0 || !answersRow(rows[at], data)) return rows;
  const out = rows.slice();
  out[at] = { ...rows[at], asking: null, activity: "working" };
  return out;
}

/** The rows after `title` began to ask (`asking` = the event's own copy of
 * the row field). The same array when the row already says so. */
export function rowsAsking(rows: Instance[], title: string, asking: unknown, ts: number): Instance[] {
  const a = asking && typeof asking === "object" ? (asking as AskingRow) : null;
  if (!a || a.kind !== "dialog") return rows;
  const at = rows.findIndex((r) => r.title === title);
  if (at < 0) return rows;
  const was = rows[at].asking;
  if (rows[at].activity === "clarify" && was && was.dialog_id === a.dialog_id && was.seq === a.seq && !!was.dialog === !!a.dialog) return rows;
  const out = rows.slice();
  out[at] = { ...rows[at], asking: a, activity: "clarify", activity_since: a.ts || ts || rows[at].activity_since };
  return out;
}

/** The prompt a row's `asking` carries (`asking.dialog`, GET /dialog's
 * shape), ready to paint: a parsed permission or choice prompt with its
 * options. Undefined when the row carries none — the card reads /dialog. */
export function pushedDialog(asking: { dialog?: unknown } | null | undefined): Dialog | undefined {
  const raw = asking?.dialog;
  if (!raw || typeof raw !== "object") return undefined;
  const d = normDialog(raw);
  if (!d.id || !d.parsed || d.kind === "select" || d.kind === "question") return undefined;
  return d;
}
