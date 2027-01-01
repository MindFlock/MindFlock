/** A person's send that did not go, but whose words the server kept on the
 * session (backend core/send_outcome.py ``keep``: `kept: true` on the
 * error): on the row and in Needs you, Send again one press away, whatever
 * the draft does. The send box, the rail's Send a prompt… and the phone say
 * so after the reason. No imports beyond the API client: the rail's
 * sendPrompt reads it. */

import { ApiError } from "../api/client";

/** What follows the reason when the words were kept. */
export const KEPT_LINE = "Kept on the session: Send again from Needs you";

/** The send failed and the server kept the words (`kept: true`). Pure. */
export function keptOnError(err: unknown): boolean {
  const body = err instanceof ApiError ? err.body : (err as { body?: unknown } | null)?.body;
  return !!body && typeof body === "object" && (body as { kept?: unknown }).kept === true;
}

/** "Send failed: <why>", then that the words are kept when they are. Pure. */
export function sendFailedLine(err: unknown, lead = "Send failed"): string {
  const why = (err as Error | null)?.message || "";
  return lead + (why ? ": " + why : "") + (keptOnError(err) ? ". " + KEPT_LINE : "");
}
