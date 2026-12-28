/** Move it… (wave 1.28: wrong session, one click): what was just sent to one
 * session goes to another, or to a new session.
 *
 *   POST /api/router/move {from, text, to, sent_at, anyway?}
 *
 * The server decides what the first session hears: words still in its queue
 * leave it (they never reached it); an agent still on them is told to
 * disregard them; an agent that already finished with them is a 409
 * `{acted: true, error}` saying so, and `anyway` sends them on with nothing
 * undone. MindFlock never undoes files. */

import { api, ApiError } from "../../api/client";
import { dropSent, noteSent, type SentEntry } from "../../lib/tileSent";

export type MoveTo = { kind: "session"; title: string } | { kind: "new" };

export interface Moved {
  /** "moved" words for the toast: "Moved to api-auth. docs was told to disregard it." */
  words: string;
  /** Where the words are now (a new session's name, a reopened one's). */
  to: string;
}

/** The first agent already acted: the server's sentence and the place, so
 * the person can send it on without undoing. */
export class AlreadyActed extends Error {
  to: MoveTo;
  constructor(words: string, to: MoveTo) {
    super(words);
    this.to = to;
  }
}

/** Move `entry` (what `from` was sent) to `to`. Throws AlreadyActed when the
 * first agent already finished with it and `anyway` was not given; any
 * other refusal throws as the API says it. */
export async function moveSent(from: string, entry: SentEntry, to: MoveTo, anyway = false): Promise<Moved> {
  try {
    const body = await api<{ words?: string; to?: string }>("/api/router/move", {
      method: "POST",
      json: { from, text: entry.text, to, sent_at: entry.at / 1000, ...(anyway ? { anyway: true } : {}) },
    });
    const landed = String(body?.to || (to.kind === "session" ? to.title : ""));
    dropSent(from);
    if (landed) noteSent(landed, entry.text);
    return { words: String(body?.words || "Moved to " + landed + "."), to: landed };
  } catch (err) {
    const b = err instanceof ApiError ? (err.body as { acted?: boolean; error?: string } | null) : null;
    if (err instanceof ApiError && err.status === 409 && b?.acted) throw new AlreadyActed(String(b.error || err.message), to);
    throw err;
  }
}

/** The session the words most likely belong to, other than `from` (POST
 * /api/router/route: names and shared words, no model), or "" — Move it…
 * lists it first. */
export async function likelyHome(from: string, text: string): Promise<string> {
  try {
    const r = await api<{ target?: string | null; choices?: string[] }>("/api/router/route", { method: "POST", json: { text } });
    const names = [r?.target || "", ...(r?.choices || [])].filter((t) => t && t !== from);
    return names[0] || "";
  } catch {
    return "";
  }
}
