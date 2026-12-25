/** The trail (SPEC §5.6 "After Enter"): what you just sent from the top box,
 * each piece waiting a few seconds so Undo stops it, then going to its place
 * through the endpoints that already do the job:
 *
 *   a session      POST /api/router/send {text, target, how, reason}
 *                  (its tile then says "You sent: …", lib/tileState)
 *   a new session  POST /api/router/send {text, new: true, repo_path?}
 *   an idea        POST /api/ideas {text}
 *   a schedule     POST /api/templates {name, prompt, schedule}
 *
 * A held piece waits for you to pick one of its two places, then waits its
 * few seconds like the rest. Undo only works inside the wait: after that
 * the piece has gone (taking a send back is the dispatch engine's, T-139).
 * Nothing on screen moves: no panel opens, no pane is added. */

import { create } from "zustand";
import { api, ApiError } from "../../api/client";
import { holdWorking, releaseWorking } from "../../state/queries";
import { noteSent } from "../../lib/tileState";
import { scheduleName } from "../work/WorkBox";
import { routePrompt } from "./placer";
import { instances } from "../../lib/sessionActions";
import { placeWords, type Piece, type Place } from "./thoughts";

/** How long each piece waits before it goes (Undo stops it). */
export const GRACE_MS = 5000;

export type PieceState = "waiting" | "held" | "sending" | "sent" | "undone" | "failed";

export type TrailPiece = Piece & {
  id: number;
  state: PieceState;
  /** Epoch ms the wait ends ("waiting" only). */
  goesAt?: number;
  error?: string;
  /** A failed new session that may start anyway (low memory). */
  startAnyway?: boolean;
};

export type Batch = { id: number; at: number; pieces: TrailPiece[] };

/** "Sent 5 of 6", "1 needs a place": the trail's head, counted. A piece
 * that is waiting its few seconds counts as sent (Undo still stops it). */
export function trailCounts(pieces: readonly Pick<TrailPiece, "state" | "to">[]): { sent: number; total: number; held: number; failed: number } {
  let sent = 0,
    held = 0,
    failed = 0;
  for (const p of pieces) {
    if (p.state === "held" || (!p.to && p.state !== "undone")) held++;
    else if (p.state === "failed") failed++;
    else if (p.state !== "undone") sent++;
  }
  return { sent, total: pieces.length, held, failed };
}

/** "Sent 5 of 6 · 1 needs a place". */
export function trailHead(pieces: readonly Pick<TrailPiece, "state" | "to">[]): string {
  const c = trailCounts(pieces);
  let s = `Sent ${c.sent} of ${c.total}`;
  if (c.held) s += ` · ${c.held} ${c.held === 1 ? "needs" : "need"} a place`;
  if (c.failed) s += ` · ${c.failed} didn't go`;
  return s;
}

/** What a sent piece's row says after "→". */
export function pieceWhere(p: Pick<TrailPiece, "to" | "state">): string {
  return p.to ? placeWords(p.to) : "";
}

type Send = (p: TrailPiece) => Promise<void>;

/** The folder a scheduled run starts in (a template needs one): the router's
 * guess for its task, else the folder of the session it is about; "" when
 * neither knows (the server then says so). */
export async function scheduleFolder(to: Extract<Place, { kind: "schedule" }>): Promise<string> {
  if (to.repoPath) return to.repoPath;
  try {
    const pick = await routePrompt(to.prompt);
    if (pick.repo?.path) return pick.repo.path;
    const inst = pick.target ? instances().find((i) => i.title === pick.target) : undefined;
    return inst?.path || "";
  } catch {
    return "";
  }
}

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** Send one piece to its place. Throws with the server's words. */
export const sendPiece: Send = async (p) => {
  const to = p.to as Place;
  if (to.kind === "session") {
    // Each session named gets the same words, one after the other.
    for (const title of [to.title, ...(to.also || [])]) {
      holdWorking(title); // its row says Working at once
      try {
        const r = await api<{ item?: { status?: string } }>("/api/router/send", {
          json: { text: p.text, target: title, how: to.how, reason: to.why, confidence: to.confidence },
        });
        if (r?.item?.status === "queued") releaseWorking(title);
        noteSent(title, p.text);
      } catch (err) {
        releaseWorking(title);
        throw err;
      }
    }
  } else if (to.kind === "new") {
    await api("/api/router/send", { json: { text: p.text, new: true, repo_path: to.repoPath || undefined, start_anyway: p.startAnyway || undefined } });
  } else if (to.kind === "idea") {
    await api("/api/ideas", { json: { text: p.text } });
  } else {
    await api("/api/templates", { json: { name: scheduleName(to.prompt), prompt: to.prompt, schedule: to.schedule, repo_path: (await scheduleFolder(to)) || undefined } });
  }
};

type TrailStore = {
  /** The last few batches, newest last; pieces of an older one may still be
   * waiting or sending. */
  batches: Batch[];
  /** The newest batch shows in the box (until it closes). */
  shown: boolean;
  /** Send these pieces: each waits GRACE_MS, a held one waits for a pick. */
  dispatch(pieces: Piece[]): void;
  undo(id: number): void;
  /** Send it again after an Undo. */
  redo(id: number): void;
  /** Give a held piece one of its places. */
  pick(id: number, place: Place): void;
  /** Try a failed piece again (a new session: start it anyway). */
  retry(id: number): void;
  /** The box closed: the trail stops showing. Pieces still waiting keep
   * going; closing the box is not Undo. */
  hide(): void;
};

/** Batches kept (for their timers and the next opening's trail). */
export const KEEP_BATCHES = 10;

const timers = new Map<number, ReturnType<typeof setTimeout>>();
let nextId = 1;
let sender: Send = sendPiece;

/** Tests: send pieces through `fn` instead of the server. */
export function setPieceSender(fn: Send | null): void {
  sender = fn ?? sendPiece;
}

/** The batch the box shows, or null. */
export function shownBatch(s: Pick<TrailStore, "batches" | "shown">): Batch | null {
  return s.shown && s.batches.length ? s.batches[s.batches.length - 1] : null;
}

export const useTrail = create<TrailStore>((set, get) => {
  const patch = (id: number, fn: (p: TrailPiece) => Partial<TrailPiece>) => {
    set({
      batches: get().batches.map((b) => (b.pieces.some((p) => p.id === id) ? { ...b, pieces: b.pieces.map((p) => (p.id === id ? { ...p, ...fn(p) } : p)) } : b)),
    });
  };
  const find = (id: number) => {
    for (const b of get().batches) for (const p of b.pieces) if (p.id === id) return p;
    return undefined;
  };
  const go = async (id: number) => {
    timers.delete(id);
    const p = find(id);
    if (!p || p.state !== "waiting" || !p.to) return;
    patch(id, () => ({ state: "sending", goesAt: undefined }));
    try {
      await sender(p);
      patch(id, () => ({ state: "sent", error: undefined, startAnyway: undefined }));
    } catch (err) {
      const body = err instanceof ApiError ? (err.body as { result?: { memory_confirm?: boolean; message?: string } } | null) : null;
      if (body?.result?.memory_confirm) patch(id, () => ({ state: "failed", error: (body.result?.message || "This computer is short of memory") + ".", startAnyway: true }));
      else patch(id, () => ({ state: "failed", error: errText(err) }));
    }
  };
  const wait = (id: number) => {
    clearTimeout(timers.get(id));
    patch(id, () => ({ state: "waiting", goesAt: Date.now() + GRACE_MS, error: undefined }));
    timers.set(
      id,
      setTimeout(() => void go(id), GRACE_MS)
    );
  };
  return {
    batches: [],
    shown: false,
    dispatch(pieces) {
      const now = Date.now();
      const made: TrailPiece[] = pieces.map((p) => ({ ...p, id: nextId++, state: p.to ? "waiting" : "held", goesAt: p.to ? now + GRACE_MS : undefined }));
      set({ batches: [...get().batches, { id: nextId++, at: now, pieces: made }].slice(-KEEP_BATCHES), shown: true });
      for (const p of made) if (p.to) wait(p.id);
    },
    undo(id) {
      const p = find(id);
      if (!p || p.state !== "waiting") return;
      clearTimeout(timers.get(id));
      timers.delete(id);
      patch(id, () => ({ state: "undone", goesAt: undefined }));
    },
    redo(id) {
      const p = find(id);
      if (!p || p.state !== "undone" || !p.to) return;
      wait(id);
    },
    pick(id, place) {
      const p = find(id);
      if (!p || p.state !== "held") return;
      patch(id, () => ({ to: place }));
      wait(id);
    },
    retry(id) {
      const p = find(id);
      if (!p || p.state !== "failed") return;
      wait(id);
    },
    hide() {
      if (get().shown) set({ shown: false });
    },
  };
});
