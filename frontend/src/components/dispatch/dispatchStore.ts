/** Dispatch's state on this page (SPEC §8.3, T-140): the batches the server
 * keeps (T-139's engine, `backend/web/routes/dispatch.py`, docs/web-api.md
 * "Dispatch"), which one the top box's trail shows, and whether the docked
 * panel is open.
 *
 *   POST /api/dispatch {text}                    split, place, and send after the grace
 *   GET  /api/dispatch                           every batch (oldest first) + settings
 *   GET  /api/dispatch/{batch}                   one batch, read again while a piece moves
 *   POST /api/dispatch/{batch}/{piece}/undo      take it back (409 cannot_undo: it can't)
 *   POST /api/dispatch/{batch}/{piece}/move      {to?, start_anyway?}: elsewhere, or again
 *   POST /api/dispatch/{batch}/{piece}/pick      {choice} | {to}: a held piece placed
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
import { api, ApiError } from "../../api/client";
import { choiceField, usePlaceChoice } from "../omnibox/placeChoice";
import { holdWorking } from "../../state/queries";
import { noteSent } from "../../lib/tileState";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { giveBack, openTopBox, topBoxDraft } from "../../lib/topBoxOpen";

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
  choices?: DPlace[];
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

export type DSettings = { grace_s: number; start_new: boolean; ask_if_working: boolean; model: "auto" | "words" };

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

/** The piece as one string that changes when anything drawn of it does. */
function pieceKey(b: string, p: string): string {
  return b + ":" + p;
}

// --------------------------------------------------------------------------- //
// The store
// --------------------------------------------------------------------------- //

type DispatchStore = {
  /** Every batch the server keeps, oldest first. */
  batches: DBatch[];
  settings: DSettings | null;
  /** GET /api/dispatch has answered once. */
  loaded: boolean;
  /** POST /api/dispatch is in flight (the model may take up to 15 s). */
  sending: boolean;
  /** The batch the top box's trail shows, until the box closes. */
  shownId: string | null;
  /** Words to show on a piece after an action the server refused, by
   * "batch:piece" (the server's own words: never "taken back"). */
  notes: Record<string, string>;
  /** Pieces with an action in flight, by "batch:piece". */
  busy: Record<string, boolean>;
  /** A move refused because the first agent already acted on the words
   * (409 `acted`): the place it was going to, by "batch:piece", so the
   * piece offers "Send without undoing" (wave 1.28). */
  offers: Record<string, DPlace>;
  /** The docked panel (desktop) is open. */
  panelOpen: boolean;
  /** Words handed to the panel's box (openDispatch({text})); it takes them
   * and sets this back to null. */
  handed: string | null;
  /** The panel should start listening once its box has the focus. */
  listen: boolean;

  load(): Promise<void>;
  /** Send what was written. Resolves to the batch, or throws the server's
   * words (the caller keeps the text). */
  /** `here`: the session in focus; new work no project is named for runs
   * in its project (the top box sends it). */
  /** `pieces`: the split the person saw in the top box, each line with its
   * place, sent once a line's place was changed by hand (the server takes it
   * as it is). */
  send(text: string, opts?: { here?: string | null; pieces?: { quote: string; to?: Record<string, unknown>; picked?: boolean }[] }): Promise<DBatch>;
  undo(batch: string, piece: string): Promise<void>;
  /** Elsewhere (`to`), or the same place again (no `to`: Send it again,
   * Try again, Start anyway with `startAnyway`). */
  move(batch: string, piece: string, to?: DPlace, startAnyway?: boolean, anyway?: boolean): Promise<void>;
  /** A held piece given one of its two places, or any place. */
  pick(batch: string, piece: string, choice: number | DPlace): Promise<void>;
  hideTrail(): void;
  /** Show a batch in the top box again (a held one, to place it). */
  showTrail(id: string): void;
  openPanel(opts?: { text?: string; listen?: boolean }): void;
  closePanel(): void;
  togglePanel(): void;
};

const timers = new Map<string, ReturnType<typeof setTimeout>>();

function errWords(err: unknown): string {
  if (err instanceof ApiError) {
    const body = err.body as { error?: string } | null;
    if (body && typeof body.error === "string" && body.error) return body.error;
  }
  return err instanceof Error ? err.message : String(err);
}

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
  const put = (b: DBatch) => {
    const list = get().batches;
    const i = list.findIndex((x) => x.id === b.id);
    noteReached(i >= 0 ? list[i] : undefined, b);
    const next = i >= 0 ? list.map((x, k) => (k === i ? b : x)) : [...list, b];
    const was = i >= 0 ? list[i] : undefined;
    set({ batches: next });
    // It failed with the box closed over it: said, never only in the log.
    if (was) sayPartly(b, was);
    if (was && get().shownId !== b.id) sayFailed(b, b.pieces.filter((p) => p.state === "failed" && was.pieces.find((q) => q.id === p.id)?.state !== "failed"));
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

  /** One action on a piece: the answer's batch replaces ours; a refusal
   * keeps the server's words on the piece, and the batch is read again. */
  const act = async (batch: string, piece: string, path: string, json: unknown) => {
    const key = pieceKey(batch, piece);
    if (get().busy[key]) return;
    set({ busy: { ...get().busy, [key]: true } });
    const { [key]: _gone, ...notes } = get().notes;
    const { [key]: _offer, ...offers } = get().offers;
    set({ notes, offers });
    try {
      const body = await api<{ batch?: DBatch }>("/api/dispatch/" + encodeURIComponent(batch) + "/" + encodeURIComponent(piece) + "/" + path, { method: "POST", json });
      const nb = batchOf(body);
      if (nb) put(nb);
    } catch (err) {
      set({ notes: { ...get().notes, [key]: errWords(err) } });
      const to = (json as { to?: DPlace } | null)?.to;
      if (err instanceof ApiError && err.status === 409 && (err.body as { acted?: boolean } | null)?.acted && to)
        set({ offers: { ...get().offers, [key]: to } });
      try {
        const nb = batchOf(await api("/api/dispatch/" + encodeURIComponent(batch)));
        if (nb) put(nb);
      } catch {
        /* the words on the piece say what happened */
      }
    } finally {
      const { [key]: _done, ...busy } = get().busy;
      set({ busy });
    }
  };

  return {
    batches: [],
    settings: null,
    loaded: false,
    sending: false,
    shownId: null,
    notes: {},
    busy: {},
    offers: {},
    panelOpen: false,
    handed: null,
    listen: false,

    async load() {
      try {
        const body = await api<{ batches?: DBatch[]; settings?: DSettings }>("/api/dispatch");
        if (!Array.isArray(body?.batches)) {
          set({ settings: body?.settings ?? get().settings, loaded: true });
          return;
        }
        const list = body.batches.filter((b) => b && typeof b.id === "string" && Array.isArray(b.pieces));
        set({ batches: list, settings: body.settings ?? get().settings, loaded: true });
        for (const b of list) watch(b);
      } catch {
        set({ loaded: true });
      }
    },

    async send(text, opts) {
      const t = String(text || "").trim();
      if (!t) throw new Error("Write something first.");
      set({ sending: true });
      try {
        const json = { text: t, ...(opts?.here ? { here: opts.here } : {}), ...(opts?.pieces?.length ? { pieces: opts.pieces } : {}), ...choiceField() };
        const body = await api<{ batch?: DBatch }>("/api/dispatch", { method: "POST", json });
        const b = batchOf(body);
        if (!b) throw new Error("The server did not say where it went.");
        put(b);
        set({ shownId: b.id });
        usePlaceChoice.getState().reset();
        if (!get().settings) void get().load();
        return b;
      } catch (err) {
        throw new Error(errWords(err));
      } finally {
        set({ sending: false });
      }
    },

    undo: (batch, piece) => act(batch, piece, "undo", {}),
    move: (batch, piece, to, startAnyway, anyway) =>
      act(batch, piece, "move", { ...(to ? { to } : {}), ...(startAnyway ? { start_anyway: true } : {}), ...(anyway ? { anyway: true } : {}) }),
    pick: (batch, piece, choice) => act(batch, piece, "pick", typeof choice === "number" ? { choice } : { to: choice }),

    hideTrail() {
      if (get().shownId !== null) set({ shownId: null });
    },
    showTrail(id) {
      set({ shownId: id });
    },
    openPanel(opts) {
      set({ panelOpen: true, ...(opts?.text !== undefined ? { handed: opts.text } : {}), ...(opts?.listen ? { listen: true } : {}) });
      void get().load();
    },
    closePanel() {
      if (get().panelOpen) set({ panelOpen: false });
    },
    togglePanel() {
      if (get().panelOpen) get().closePanel();
      else get().openPanel();
    },
  };
});

/** The batch the top box shows, or null. */
export function shownBatch(s: Pick<DispatchStore, "batches" | "shownId">): DBatch | null {
  return s.shownId ? s.batches.find((b) => b.id === s.shownId) ?? null : null;
}

/** A held message is offered in the empty box this long. */
export const HELD_FOR_S = 24 * 3600;
const HELD_MAX = 3;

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

/** A message that did not go, after its box closed (judge 14): where to, why,
 * and the way back to it. */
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
    action: {
      label: "See it",
      onClick: () => {
        openTopBox("");
        useDispatch.getState().showTrail(b.id);
      },
    },
  });
}

/** The batches with a piece that waits for a place or did not go, newest first. */
export function heldBatches(batches: readonly DBatch[], now: number = Date.now()): DBatch[] {
  return batches
    .filter((b) => now / 1000 - b.at < HELD_FOR_S && b.pieces.some((p) => p.state === "held" || p.state === "failed"))
    .slice(-HELD_MAX)
    .reverse();
}

/** Undo on the trail in the box: the words are there again when the box
 * opens next, unless they were sent again from the trail (judge 14). */
export async function undoKeep(batch: string, p: Pick<DPiece, "id" | "quote">): Promise<void> {
  await useDispatch.getState().undo(batch, p.id);
  const q = useDispatch.getState().batches.find((b) => b.id === batch)?.pieces.find((x) => x.id === p.id);
  if (q?.state !== "undone" && q?.state !== "undoing" && q?.state !== "stopping") return;
  const newer = topBoxDraft.read();
  if (!newer.includes(p.quote)) topBoxDraft.save(newer ? p.quote + "\n" + newer : p.quote);
}

/** Sent again after all: the kept words go. */
export function dropKept(p: Pick<DPiece, "quote">): void {
  if (topBoxDraft.read() === p.quote) topBoxDraft.save("");
}

/** Undo in the notice: the words come back only when the server took them
 * back; pressed too late, it says so (judge 13). */
export async function undoAndGiveBack(b: DBatch, going: readonly DPiece[]): Promise<void> {
  await Promise.all(going.map((p) => useDispatch.getState().undo(b.id, p.id)));
  const s = useDispatch.getState();
  const now = s.batches.find((x) => x.id === b.id);
  const back = going.filter((p) => {
    const q = now?.pieces.find((x) => x.id === p.id);
    return !!q && (q.state === "undone" || q.state === "undoing" || q.state === "stopping");
  });
  if (back.length) giveBack(back.length === b.pieces.length && b.text ? b.text : back.map((p) => p.quote).join("\n"));
  const gone = going.filter((p) => !back.includes(p));
  if (!gone.length) return;
  const why = noteFor(s, b.id, gone[0].id);
  const to = gone[0].to;
  toast((gone.length === 1 ? "Couldn't undo it" : "Couldn't undo " + gone.length + " of them") + (why ? ": " + why : ": it already went"), {
    error: true,
    // Something to press also keeps it on screen beside a question's card.
    ...(to?.kind === "session" && to.title ? { action: { label: "Correct it", onClick: () => openTopBox("@" + to.title + " ") } } : {}),
  });
}

/** The box closes over its trail. What the trail could still do stays on
 * screen: Undo while a piece has not gone, a held piece's place (judge 12,
 * blockers 2 and 3). */
export function leaveTrail(now: number = Date.now()): void {
  const s = useDispatch.getState();
  const b = shownBatch(s);
  s.hideTrail();
  if (!b) return;
  const held = b.pieces.filter((p) => p.state === "held");
  sayFailed(b, b.pieces.filter((p) => p.state === "failed"));
  const going = b.pieces.filter((p) => p.state === "waiting" && p.undo.can);
  if (going.length) {
    const left = Math.max(...going.map((p) => (p.goes_at ? p.goes_at - now / 1000 : p.seconds_left || 0)));
    const extra = held.length ? " · " + held.length + " not sent yet: open the box to place " + (held.length === 1 ? "it" : "them") : "";
    const one = going[0].to;
    const what = one?.kind === "remind" ? (one.when ? "Reminder: " + one.when.replace(/^Once\s+/, "") : "To Your list, with no date") : "Sending it";
    toast((going.length === 1 ? what : "Sending " + going.length + " thoughts") + extra, {
      icon: "st-waiting",
      duration: Math.max(1000, Math.ceil(left * 1000)),
      action: {
        label: "Undo",
        onClick: () => {
          void undoAndGiveBack(b, going);
        },
      },
    });
  } else if (held.length) {
    toast(held.length === 1 ? "Not sent yet: it needs a place" : held.length + " thoughts not sent yet: they need a place", {
      icon: "st-waiting",
      action: {
        label: "Choose",
        onClick: () => {
          openTopBox("");
          useDispatch.getState().showTrail(b.id);
        },
      },
    });
  }
}

/** Tests: forget everything (and every timer). */
export function resetDispatch(): void {
  for (const t of timers.values()) clearTimeout(t);
  timers.clear();
  useDispatch.setState({ batches: [], settings: null, loaded: false, sending: false, shownId: null, notes: {}, busy: {}, offers: {}, panelOpen: false, handed: null, listen: false });
}

/** What the trail's rows read for a piece's action notes. */
export function noteFor(s: Pick<DispatchStore, "notes">, batch: string, piece: string): string {
  return s.notes[pieceKey(batch, piece)] || "";
}

export function busyFor(s: Pick<DispatchStore, "busy">, batch: string, piece: string): boolean {
  return !!s.busy[pieceKey(batch, piece)];
}

// --------------------------------------------------------------------------- //
// The grid while the panel is docked
// --------------------------------------------------------------------------- //

/** While the panel is docked the grid shows two panes, full width, stacked
 * (SPEC §8.3): the focused one and the first other, in their order. */
export function dockedRows(rows: string[][], focused: string | null | undefined): string[][] {
  const all = rows.flat();
  if (all.length <= 1) return all.map((t) => [t]);
  const keep = new Set<string>();
  if (focused && all.includes(focused)) keep.add(focused);
  for (const t of all) {
    if (keep.size >= 2) break;
    keep.add(t);
  }
  return all.filter((t) => keep.has(t)).map((t) => [t]);
}

/** The place a refused move offers to send to without undoing, or null. */
export function offerFor(s: Pick<DispatchStore, "offers">, batch: string, piece: string): DPlace | null {
  return s.offers[pieceKey(batch, piece)] || null;
}
