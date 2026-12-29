/** Move it… (wave 1.28: wrong session, one click): what was just sent to one
 * session goes to another, to a new session, or is kept as an idea.
 *
 *   POST /api/router/move {from, text, to, sent_at, anyway?}
 *
 * A send Dispatch made moves its piece instead (POST /api/dispatch/{batch}/
 * {piece}/move {to, anyway?}): the same rules, and a session the piece
 * started is stopped and removed, as Undo would.
 *
 * The server decides what the first session hears: words still in its queue
 * leave it (they never reached it); an agent still on them is told to
 * disregard them; an agent that already finished with them is a 409
 * `{acted: true, error}` saying so, and `anyway` sends them on with nothing
 * undone. MindFlock never undoes files. */

import { api, ApiError } from "../../api/client";
import { dropSent, noteSent, type SentEntry } from "../../lib/tileSent";

export type MoveTo = { kind: "session"; title: string } | { kind: "new" } | { kind: "idea" };

/** The menu row that keeps the words as an idea instead (Move it…, on a
 * tile and in Dispatch's trail). */
export const KEEP_AS_IDEA = "Keep it as an idea";

/** The line once kept as an idea. */
export const KEPT_AS_IDEA = "Kept as an idea in Your list.";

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
  if (entry.from) return movePiece(from, entry, entry.from, to, anyway);
  try {
    const body = await api<{ words?: string; to?: string }>("/api/router/move", {
      method: "POST",
      json: { from, text: entry.text, to, sent_at: entry.at / 1000, ...(anyway ? { anyway: true } : {}) },
    });
    const landed = to.kind === "idea" ? "" : String(body?.to || (to.kind === "session" ? to.title : ""));
    dropSent(from);
    if (landed) noteSent(landed, entry.text);
    return { words: String(body?.words || (to.kind === "idea" ? KEPT_AS_IDEA : "Moved to " + landed + ".")), to: landed };
  } catch (err) {
    const b = err instanceof ApiError ? (err.body as { acted?: boolean; error?: string } | null) : null;
    if (err instanceof ApiError && err.status === 409 && b?.acted) throw new AlreadyActed(String(b.error || err.message), to);
    throw err;
  }
}

type Piece = { state?: string; to?: { kind?: string; title?: string } | null; kept_by?: { words?: string } | null; stopping?: { words?: string } | null };

/** Move the Dispatch piece `pid` that sent `entry` to `from`. */
async function movePiece(from: string, entry: SentEntry, pid: { batch: string; piece: string }, to: MoveTo, anyway: boolean): Promise<Moved> {
  const place = to.kind === "session" ? { kind: "session", title: to.title } : { kind: to.kind };
  try {
    const body = await api<{ batch?: { pieces?: (Piece & { id?: string })[] } }>(
      "/api/dispatch/" + encodeURIComponent(pid.batch) + "/" + encodeURIComponent(pid.piece) + "/move",
      { method: "POST", json: { to: place, ...(anyway ? { anyway: true } : {}) } }
    );
    dropSent(from);
    const p = body?.batch?.pieces?.find((x) => x.id === pid.piece);
    const where = to.kind === "session" ? "Moved to " + to.title + "." : to.kind === "new" ? "Moved to a new session." : KEPT_AS_IDEA;
    const extra = [p?.kept_by?.words, p?.stopping?.words].filter(Boolean).join(" ");
    return { words: extra ? where + " " + extra : where, to: to.kind === "session" ? to.title : "" };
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
