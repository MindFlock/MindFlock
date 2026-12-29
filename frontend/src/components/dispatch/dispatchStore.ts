/** Dispatch's batches on this page (T-139's engine,
 * `backend/web/routes/dispatch.py`, docs/web-api.md "Dispatch"): what the
 * tiles' "You sent: …" line follows. Sends go through Home (POST
 * /api/home/say), and every act on a part through Home's leg (HOME-API.md);
 * Home's thread is where a send is seen and changed.
 *
 *   GET  /api/dispatch                           every batch (oldest first) + settings
 *   GET  /api/dispatch/{batch}                   one batch, read again while a piece moves
 *
 * The server's words are drawn as given (`head`, `undo.words`,
 * `kept_by.words`, `stopping.words`): this file never says a piece was taken
 * back unless the server's piece says `undone`. A piece whose session is
 * still starting answers `stopping` before `undone`, so the batch is read
 * again until nothing in it moves.
 *
 * When a piece reaches a session (sent, or in its queue), that session's
 * tile says "You sent: …" (lib/tileState noteSent) and its row reads
 * Working at once (holdWorking). */

import { create } from "zustand";
import { api } from "../../api/client";
import { holdWorking } from "../../state/queries";
import { noteSent } from "../../lib/tileState";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { openTopBox } from "../../lib/topBoxOpen";
import { homeOnScreen, openHome } from "../home/homeOpen";

// --------------------------------------------------------------------------- //
// The server's shapes
// --------------------------------------------------------------------------- //

export type DPlace =
  /** Another computer's session or new work there (`device`,
   * `device_label`); `here`: this computer, said when there are others;
   * `when_back`: kept until that computer answers. */
  | { kind: "session"; /** Moved ones: name here → "<device>::<name>" where it lives. */ away?: Record<string, string>; title: string; also?: string[]; device_label?: string; here?: boolean; when_back?: boolean }
  | { kind: "new"; title?: string; repo_path?: string; repo_name?: string; repo_here?: { path?: string; name?: string }; device?: string; device_label?: string; here?: boolean; when_back?: boolean }
  | { kind: "idea" }
  | { kind: "remind"; text?: string; due?: string; when?: string }
  | { kind: "schedule"; when?: string; prompt?: string; repo_path?: string; repo_why?: string }
  | { kind: "ticket"; source?: string; id: string; title?: string };

export type DState = "waiting" | "later" | "held" | "sending" | "undoing" | "sent" | "queued" | "failed" | "stopping" | "undone";

export type DPiece = {
  id: string;
  quote: string;
  text: string;
  to: DPlace | null;
  confidence?: "high" | "low";
  why?: string;
  how?: string;
  /** Where a held piece could go, the likelier first: up to three sessions
   * and a new one; `why` tells each apart from the others. */
  choices?: (DPlace & { why?: string })[];
  state: DState;
  goes_at?: number;
  seconds_left?: number;
  result?: { errors?: string[]; typed?: string[]; queued?: Record<string, string>; session?: string; idea?: string; template?: string } | null;
  error?: string;
  memory_confirm?: boolean;
  /** Another computer did not say whether it started it: look there first. */
  maybe_started?: boolean;
  reached?: boolean;
  kept_by?: { place?: DPlace | null; words: string } | null;
  undo_error?: string;
  stopping?: { place?: DPlace | null; session?: string; words: string } | null;
  undo: { can: boolean; words: string };
};

export type DBatch = { id: string; at: number; text?: string; head: string; pieces: DPiece[] };


// --------------------------------------------------------------------------- //
// Pure rules
// --------------------------------------------------------------------------- //

/** States in which the server will still change the piece by itself. */
const MOVING: ReadonlySet<DState> = new Set(["waiting", "sending", "undoing", "stopping", "queued"]);

/** The piece will change without anyone pressing anything: read it again. */
export function moving(p: Pick<DPiece, "state" | "stopping">): boolean {
  return MOVING.has(p.state) || !!p.stopping;
}

/** How soon to read a batch again: soon while a grace runs or a send is in
 * flight, slower while a session starts or a queue waits; null when nothing
 * in it moves. */
export function readAgainIn(b: Pick<DBatch, "pieces">): number | null {
  let ms: number | null = null;
  for (const p of b.pieces) {
    if (!moving(p)) continue;
    const fast = p.state === "waiting" || p.state === "sending" || p.state === "undoing";
    const here = fast ? 1000 : 3000;
    ms = ms === null ? here : Math.min(ms, here);
  }
  return ms;
}

/** The sessions a piece reached by now: typed in, or in their queue. */
export function reachedSessions(p: Pick<DPiece, "to" | "state" | "result">): string[] {
  if (p.state !== "sent" && p.state !== "queued") return [];
  if (!p.to || p.to.kind !== "session") return [];
  const r = p.result || {};
  const named = [...(r.typed || []), ...Object.keys(r.queued || {})];
  return named.length ? named : [p.to.title, ...(p.to.also || [])];
}

/** The sessions whose tiles offer Move it… for a piece: the ones it
 * reached, or the new session it started (a wrong start is often seen only
 * in that session, judge 10 D3). */
export function landedSessions(p: Pick<DPiece, "to" | "state" | "result">): string[] {
  if (p.state === "sent" && p.to?.kind === "new") {
    const t = p.result?.session || p.to.title || "";
    return t ? [t] : [];
  }
  return reachedSessions(p);
}

// --------------------------------------------------------------------------- //
// The store
// --------------------------------------------------------------------------- //

type DispatchStore = {
  /** Every batch the server keeps, oldest first. */
  batches: DBatch[];
  load(): Promise<void>;
  /** Follow one batch (a send from Home or the quick form) until nothing in
   * it moves, so its tiles say "You sent: …". */
  follow(id: string): void;
};

const timers = new Map<string, ReturnType<typeof setTimeout>>();

function batchOf(body: unknown): DBatch | null {
  const b = (body as { batch?: DBatch } | null)?.batch;
  return b && typeof b.id === "string" && Array.isArray(b.pieces) ? b : null;
}

export const useDispatch = create<DispatchStore>((set, get) => {
  /** A piece just reached a session, or started one: its tile says "You
   * sent: …" and offers Move it…, which moves this very piece. A batch seen
   * for the first time (a reload) keeps its own time, so an old send
   * shows no line and Move it… only while it is recent. */
  const noteReached = (before: DBatch | undefined, after: DBatch) => {
    for (const p of after.pieces) {
      const was = before?.pieces.find((q) => q.id === p.id);
      const now = landedSessions(p);
      if (!now.length) continue;
      const had = was ? landedSessions(was) : [];
      for (const title of now) {
        if (had.includes(title)) continue;
        noteSent(title, p.text, before ? Date.now() : after.at * 1000, { batch: after.id, piece: p.id });
        if (p.state === "sent") holdWorking(title);
      }
    }
  };

  /** Put a batch from the server in its place (or at the end). */
  const put = (b: DBatch, fresh = false) => {
    const list = get().batches;
    const i = list.findIndex((x) => x.id === b.id);
    noteReached(i >= 0 ? list[i] : fresh ? { ...b, pieces: [] } : undefined, b);
    const next = i >= 0 ? list.map((x, k) => (k === i ? b : x)) : [...list, b];
    const was = i >= 0 ? list[i] : undefined;
    set({ batches: next });
    // It failed with Home off screen: said, never only in the log.
    if (was) sayPartly(b, was);
    if (was && !homeOnScreen()) sayFailed(b, b.pieces.filter((p) => p.state === "failed" && was.pieces.find((q) => q.id === p.id)?.state !== "failed"));
    watch(b);
  };

  /** Read the batch again while anything in it moves. */
  const watch = (b: DBatch) => {
    clearTimeout(timers.get(b.id));
    timers.delete(b.id);
    const ms = readAgainIn(b);
    if (ms === null) return;
    timers.set(
      b.id,
      setTimeout(() => {
        timers.delete(b.id);
        api<{ batch?: DBatch }>("/api/dispatch/" + encodeURIComponent(b.id))
          .then((body) => {
            const nb = batchOf(body);
            if (nb) put(nb);
          })
          .catch(() => {
            // Off line for a moment: try again later; never guess a state.
            const cur = get().batches.find((x) => x.id === b.id);
            if (cur) setTimeout(() => watch(cur), 4000);
          });
      }, ms)
    );
  };

  return {
    batches: [],

    async load() {
      try {
        const body = await api<{ batches?: DBatch[] }>("/api/dispatch");
        if (!Array.isArray(body?.batches)) return;
        const list = body.batches.filter((b) => b && typeof b.id === "string" && Array.isArray(b.pieces));
        set({ batches: list });
        for (const b of list) watch(b);
      } catch {
        /* off line: the next load reads them */
      }
    },

    follow(id) {
      api<{ batch?: DBatch }>("/api/dispatch/" + encodeURIComponent(id)).then(
        (body) => {
          const nb = batchOf(body);
          // Sent just now: every session it reached is new.
          if (nb) put(nb, true);
        },
        () => {
          /* Home's thread says where it went */
        }
      );
    },
  };
});

/** One message to two sessions reached one and not the other: said, with the
 * one it missed (its line says "sent"). */
function sayPartly(b: DBatch, was: DBatch): void {
  for (const p of b.pieces) {
    // Each is "title: why", as the server writes it.
    const errors = p.result?.errors || [];
    if (p.state === "failed" || !errors.length || was.pieces.find((q) => q.id === p.id)?.result?.errors?.length) continue;
    const titles = p.to?.kind === "session" ? [p.to.title, ...(p.to.also || [])] : [];
    const missed = titles.filter((t) => errors.some((x) => x.startsWith(t + ": ")));
    if (!missed.length) continue;
    const why = errors.find((x) => x.startsWith(missed[0] + ": "))!.slice(missed[0].length + 2).replace(missed[0] + ": ", "");
    toast("Your message didn't go to " + missed.map(windowName).join(", ") + ": " + why, {
      id: "dispatch-missed-" + p.id,
      error: true,
      action: { label: "Send it there", onClick: () => openTopBox("@" + missed[0] + " " + p.text) },
    });
  }
}

/** A message that did not go, with Home off screen (judge 14): where to,
 * why, and the way back to it (Home shows it, with Send it again). */
export function sayFailed(b: DBatch, failed: readonly DPiece[]): void {
  if (!failed.length) return;
  const p = failed[0];
  const to = p.to?.kind === "session" ? " to " + windowName(p.to.title) : "";
  const title = p.to?.kind === "session" ? p.to.title : "";
  let why = (p.undo.words || p.why || "").replace(/^It never went:\s*/, "");
  if (title && why.startsWith(title + ": ")) why = why.slice(title.length + 2);
  toast(failed.length === 1 ? "Your message didn't go" + to + (why ? ": " + why : "") : failed.length + " messages didn't go", {
    id: "dispatch-failed-" + b.id,
    error: true,
    action: { label: "See it", onClick: openHome },
  });
}

/** Tests: forget everything (and every timer). */
export function resetDispatch(): void {
  for (const t of timers.values()) clearTimeout(t);
  timers.clear();
  useDispatch.setState({ batches: [] });
}
