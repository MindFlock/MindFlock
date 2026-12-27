/** A send MindFlock could not confirm (backend core/send_outcome.py): it
 * typed the text, never saw it in the agent's input box within ~5 s, and
 * pressed Enter anyway. It is never resent automatically, so the only honest
 * next step is a person looking: one action, "Check the session" (opens its
 * Agent tab). */

import type { UnconfirmedSend } from "../api/types";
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
