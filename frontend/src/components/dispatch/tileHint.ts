/** "This looks like billing-export's work, on rig" — told in time, where you
 * type (wave 1.36).
 *
 * The owner types straight into a session's terminal, so the Queue box's
 * hint never helped them. Here, per tile:
 *
 *  - the person's own keys in a tile's agent terminal (lib/terminals
 *    `onAgentKeys`) start a short wait; each key starts it again. Nothing
 *    else ever asks: no polling, no timer that runs on its own;
 *  - when typing pauses, the agent's input box is read (GET /api/instances/
 *    {title}/box: the words as the agent has them, not a copy made from
 *    keys) and the router is asked (fits.ts, `want: "tile"`: only when sure,
 *    and only when this session does not fit). One request at a time per
 *    tile; keys during it mean one more ask when it ends, never two at once;
 *  - an answer for words that are no longer there is dropped;
 *  - Enter before the hint: the words just sent are asked about instead
 *    (the last words read, or the keys typed since the last Enter when the
 *    box was never read), and a sure answer goes on the "You sent: …" line
 *    with Move (MoveSent) for a short while.
 *
 * Move it there (`moveFromBox`): the words come out of this box only if they
 * are still exactly those (POST …/box/take decides, with the cursor check),
 * go to that session (queued if it is busy, woken if asleep, reopened if
 * closed), and the toast says where, with Undo. Words that can't be taken out
 * safely are copied there and the toast says so. */

import { api, ApiError } from "../../api/client";
import type { Instance } from "../../api/types";
import { errMsg } from "../../lib/format";
import { noteSent } from "../../lib/tileSent";
import { toast } from "../../lib/toast";
import { fetchFits, learnRouter, type Fit } from "./fits";

/** The pause in typing before asking. */
export const TILE_WAIT_MS = 700;
/** Shortest box worth asking about. */
export const TILE_MIN_CHARS = 8;
/** How long a sent line keeps its "looks like" after the Enter. */
export const SENT_FIT_MS = 90_000;

export interface TileHint {
  /** The words the answer is for, as read off the box. */
  text: string;
  fit: Fit;
}

export interface SentFit {
  text: string;
  fit: Fit;
  at: number;
}

interface Tile {
  hint: TileHint | null;
  sent: SentFit | null;
  /** Bumped by every key: an answer asked before the last key is stale. */
  keys: number;
  timer: ReturnType<typeof setTimeout> | null;
  busy: boolean;
  again: boolean;
  /** The last words read off the box since the last Enter, and the key
   * count they were read at (stale once another key came). */
  read: string;
  readAt: number;
  /** The keys typed since the last Enter, while they are plain typing. */
  buf: string;
  bufOk: boolean;
}

const tiles = new Map<string, Tile>();
const dismissed = new Set<string>();
const listeners = new Set<() => void>();
let rows: () => readonly Partial<Instance>[] = () => [];

function tile(title: string): Tile {
  let t = tiles.get(title);
  if (!t) {
    t = { hint: null, sent: null, keys: 0, timer: null, busy: false, again: false, read: "", readAt: -1, buf: "", bufOk: true };
    tiles.set(title, t);
  }
  return t;
}

function changed(): void {
  for (const fn of listeners) fn();
}

function fold(text: string): string {
  return String(text || "").replace(/\s+/g, " ").trim();
}

function key(title: string, text: string): string {
  return title + "\u0000" + fold(text).toLowerCase();
}

/** Redraw when a tile's hint or sent line changes. */
export function onTileHintChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** The session list, for the answers of an older server (fits.ts). */
export function setHintRows(get: () => readonly Partial<Instance>[]): void {
  rows = get;
}

/** The hint showing on `title`'s tile, or null. */
export function tileHint(title: string): TileHint | null {
  return tiles.get(title)?.hint || null;
}

/** The "looks like" of what `title` was just sent, while it lasts. */
export function sentFit(title: string, now: number = Date.now()): SentFit | null {
  const s = tiles.get(title)?.sent || null;
  if (!s) return null;
  if (now - s.at < SENT_FIT_MS) return s;
  tile(title).sent = null;
  return null;
}

/** × on the line: never again for these words in this tile. */
export function dismissTileHint(title: string): void {
  const t = tiles.get(title);
  if (!t) return;
  // Closing it says the words were not that session's: the router learns.
  for (const h of [t.hint, t.sent]) {
    if (!h) continue;
    dismissed.add(key(title, h.text));
    learnRouter({ text: h.text, away: h.fit.title });
  }
  t.hint = null;
  t.sent = null;
  changed();
}

/** Tests. */
export function resetTileHints(): void {
  for (const t of tiles.values()) if (t.timer) clearTimeout(t.timer);
  tiles.clear();
  dismissed.clear();
  rows = () => [];
}

/** One chunk of keys into the line buffer: what was typed since the last
 * Enter, while it is plain typing (an arrow, a paste or a history recall
 * makes it unknown). */
export function bufStep(buf: string, ok: boolean, data: string): { buf: string; ok: boolean } {
  if (data === "\x1b") return { buf: "", ok: true }; // Escape clears the agent's box
  if (/\x1b/.test(data)) return { buf, ok: false };
  for (const ch of data) {
    if (ch === "\x7f" || ch === "\b") buf = buf.slice(0, -1);
    else if (ch === "\x15" || ch === "\x03") {
      buf = "";
      ok = true;
    } else if (ch === "\r" || ch === "\n") {
      if (data.length > 1) ok = false; // a pasted block
    } else if (ch >= " ") buf += ch;
    else ok = false;
  }
  return { buf, ok };
}

/** What the terminal says by itself, not a person's key: its answers to the
 * program's questions (device attributes `ESC[?1;2c` / `ESC[>0;276;0c`, a
 * cursor position `ESC[12;40R`, a colour or title report `ESC]…`, `ESC P…`)
 * and focus in/out (`ESC[I` / `ESC[O`). xterm hands these to onData like
 * keys; they must never start a question. */
const TERMINAL_REPLY = /^(?:\x1b\[[?>]?[\d;]*c|\x1b\[\d+;\d+R|\x1b\[[IO]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1bP[^\x1b]*(?:\x1b\\)?)+$/;

/** Whether a chunk from onData is a person's key (or paste). */
export function isPersonKey(data: string): boolean {
  return !!data && !TERMINAL_REPLY.test(data);
}

/** The person's own keys reached `title`'s agent terminal. */
export function noteAgentKeys(title: string, data: string): void {
  if (!title || !data || !isPersonKey(data)) return;
  const t = tile(title);
  t.keys++;
  if (t.timer) clearTimeout(t.timer);
  t.timer = null;
  const enter = data === "\r";
  if (enter) {
    // The box as last read, if no key came since (this Enter is one);
    // else the keys typed since the last Enter, while they are plain typing.
    const fresh = t.read && t.readAt === t.keys - 1;
    const words = fold(fresh ? t.read : t.bufOk ? t.buf : "");
    t.read = "";
    t.readAt = -1;
    t.buf = "";
    t.bufOk = true;
    const had = t.hint;
    if (t.hint || t.sent) {
      t.hint = null;
      t.sent = null;
      changed();
    }
    if (words.length >= TILE_MIN_CHARS && !dismissed.has(key(title, words))) {
      if (had && fold(had.text) === words) showSent(title, words, had.fit);
      else void askSent(title, words, t.keys);
    }
    return;
  }
  const b = bufStep(t.buf, t.bufOk, data);
  t.buf = b.buf;
  t.bufOk = b.ok;
  if (t.hint) {
    t.hint = null; // the words changed: asked again after the pause
    changed();
  }
  t.timer = setTimeout(() => {
    t.timer = null;
    void ask(title);
  }, TILE_WAIT_MS);
}

function showSent(title: string, text: string, fit: Fit): void {
  noteSent(title, text);
  tile(title).sent = { text, fit, at: Date.now() };
  changed();
}

async function askSent(title: string, text: string, keys: number): Promise<void> {
  const got = await fetchFits({ text, want: "tile", here: title }, rows());
  const t = tile(title);
  const fit = got.fits[0];
  // Typed on since: the next words matter more than the last ones.
  if (!fit || fit.sure !== "yes" || t.keys !== keys) return;
  showSent(title, text, fit);
}

async function ask(title: string): Promise<void> {
  const t = tile(title);
  if (t.busy) {
    t.again = true;
    return;
  }
  t.busy = true;
  t.again = false;
  const keys = t.keys;
  try {
    let text = "";
    try {
      const b = await api<{ text?: string | null }>("/api/instances/" + encodeURIComponent(title) + "/box");
      text = fold(b?.text || "");
    } catch {
      text = ""; // an older computer, or the box can't be read: no hint
    }
    if (t.keys !== keys) return;
    t.read = text;
    t.readAt = keys;
    if (text.length < TILE_MIN_CHARS || dismissed.has(key(title, text))) return;
    const got = await fetchFits({ text, want: "tile", here: title }, rows());
    const fit = got.fits[0];
    if (t.keys !== keys || !fit || fit.sure !== "yes" || got.here_fits === true) return;
    t.hint = { text, fit };
    changed();
  } finally {
    t.busy = false;
    if (t.again && t.keys !== keys) void ask(title);
    t.again = false;
  }
}

/** Where words went, for the toast: "billing-export on rig". */
function place(f: Pick<Fit, "name" | "computer">): string {
  return f.name + (f.computer ? " on " + f.computer : "");
}

/** Send `text` to `fit`'s session: queued if busy, woken if asleep,
 * reopened if closed. The title it landed in. */
async function deliver(fit: Fit, text: string): Promise<string> {
  if (fit.state === "closed") {
    const b = await api<{ title?: string }>("/api/instances/" + encodeURIComponent(fit.title) + "/revive-send", { method: "POST", json: { text } });
    return String(b?.title || fit.title);
  }
  await api("/api/router/send", { method: "POST", json: { text, target: fit.title, how: "tile", reason: fit.why.slice(0, 200) } });
  return fit.title;
}

/** Move it there: from `here`'s box (or, `sent`, from what was just sent
 * there) to the fitting session. True when the words reached it. */
export async function moveFromBox(here: string, h: TileHint): Promise<boolean> {
  const text = h.text;
  const t = tile(here);
  t.hint = null;
  changed();
  let taken = false;
  let why = "";
  try {
    const r = await api<{ taken?: boolean; why?: string }>("/api/instances/" + encodeURIComponent(here) + "/box/take", { method: "POST", json: { text } });
    taken = r?.taken === true;
    why = String(r?.why || "");
  } catch (err) {
    why = err instanceof ApiError && err.status === 404 ? "this computer can't take words out of a box yet" : errMsg(err);
  }
  let landed = "";
  try {
    landed = await deliver(h.fit, text);
  } catch (err) {
    if (taken) {
      // Not delivered: the words go back where they were.
      await api("/api/instances/" + encodeURIComponent(here) + "/box/put", { method: "POST", json: { text } }).catch(() => null);
    }
    toast("Couldn't move it to " + place(h.fit) + ": " + errMsg(err), { error: true });
    return false;
  }
  noteSent(landed, text);
  // Typed here, belonged there: no other route sees this move.
  learnRouter({ text, away: here, to: h.fit.title });
  const at = Date.now();
  if (taken) {
    toast("Moved to " + place(h.fit) + ": taken out of this box.", {
      message: h.fit.state === "working" ? "It is queued there." : h.fit.state === "asleep" ? "It wakes and reads it." : "",
      action: { label: "Undo", onClick: () => void undoMove(here, landed, text, at) },
    });
  } else {
    // The whole point in the first line: the small toast shows only that.
    toast("Copied to " + place(h.fit) + ". It is still in this box: clear it before Enter.", {
      message: why ? "Not taken out: " + why + "." : "",
      duration: 9000,
    });
  }
  return true;
}

async function undoMove(here: string, to: string, text: string, at: number): Promise<void> {
  try {
    const r = await api<{ words?: string }>("/api/instances/" + encodeURIComponent(here) + "/box/undo", {
      method: "POST",
      json: { text, sent_to: to, sent_at: at / 1000 },
    });
    toast(String(r?.words || "Taken back."));
  } catch (err) {
    const b = err instanceof ApiError ? (err.body as { error?: string } | null) : null;
    toast(String(b?.error || "Couldn't take it back: " + errMsg(err)), { error: true });
  }
}
