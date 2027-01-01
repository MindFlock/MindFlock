/** A send MindFlock could not confirm (backend core/send_outcome.py): it
 * typed the text, never saw it in the agent's input box within ~5 s, and
 * pressed Enter anyway. It is never resent automatically, so the only honest
 * next step is a person looking: one action, "Check the session" (opens its
 * Agent tab). */

import type { KeptSentence, UnconfirmedSend, UnsureAction, UnsureSend } from "../api/types";
import { instApi } from "../api/client";
import { useUi } from "../state/store";
import { selectSession } from "./sessionActions";
import { displayName } from "../state/store";
import { toast } from "./toast";

export const CHECK_SESSION_LABEL = "Check the session";

const VIA: Record<string, string> = {
  queue: "the queue",
  message: "a message",
  you: "you",
  "usage resume": "the usage-limit resume",
};

/** One line for an unconfirmed send. Pure (tests). */
export function unconfirmedLine(rec: Pick<UnconfirmedSend, "via" | "text">): string {
  const who = VIA[rec.via] || rec.via || "MindFlock";
  const snip = (rec.text || "").replace(/\s+/g, " ").trim();
  const short = snip.length > 48 ? snip.slice(0, 47) + "…" : snip;
  return (
    "Sent by " +
    who +
    ", but MindFlock couldn't see it arrive" +
    (short ? " (“" + short + "”)" : "") +
    " — it won't be resent."
  );
}

/** Open the session on its Agent tab, where the person can see whether the
 * prompt landed. */
export function checkSession(title: string): void {
  try {
    useUi.getState().setLastTab(title, "agent");
  } catch {
    /* a store without the tab memory still selects */
  }
  selectSession(title);
}

/** The toast after a send the server couldn't confirm. */
export function toastUnconfirmed(title: string): void {
  toast("Sent to " + displayName(title) + " — but MindFlock couldn't confirm it arrived", {
    icon: "st-waiting",
    action: { label: CHECK_SESSION_LABEL, onClick: () => checkSession(title) },
    duration: 10000,
  });
}

export { KEPT_LINE, keptOnError, sendFailedLine } from "./keptSend";

/** A sentence that may not have reached the agent, as the Queue tab and
 * the row show it: its words, its two answers, and what to post them with. */
export interface UnsureLine {
  key: string;
  words: string;
  actions: UnsureAction[];
  ref: { item_id: string } | { kept_id: string };
}

/** The queue's held item first, then the kept sentences. Pure. */
export function unsureLines(q: { unsure?: UnsureSend | null; kept?: KeptSentence[] | null } | null | undefined): UnsureLine[] {
  if (!q) return [];
  const out: UnsureLine[] = [];
  if (q.unsure && q.unsure.item_id) {
    out.push({ key: "item:" + q.unsure.item_id, words: q.unsure.words, actions: q.unsure.actions || [], ref: { item_id: q.unsure.item_id } });
  }
  for (const k of q.kept || []) {
    if (k && k.id) out.push({ key: "kept:" + k.id, words: k.words, actions: k.actions || [], ref: { kept_id: k.id } });
  }
  return out;
}

/** The old one-line banner: only for an unconfirmed send no person can
 * answer here (an agent's message, the usage-limit resume: no queue item,
 * nothing kept). Pure. */
export function plainUnconfirmed(q: { unconfirmed?: UnconfirmedSend | null; unsure?: UnsureSend | null; kept?: KeptSentence[] | null } | null | undefined): UnconfirmedSend | null {
  if (!q || !q.unconfirmed || q.unconfirmed.item_id) return null;
  return unsureLines(q).length ? null : q.unconfirmed;
}

/** Answer one: Send again or It arrived / Leave it. */
export function answerUnsure(title: string, line: UnsureLine, op: UnsureAction["op"]): Promise<unknown> {
  return instApi(title, "/unsure/" + op, { method: "POST", json: line.ref });
}
