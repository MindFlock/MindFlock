/** Held offline (backend core/held.py): a session whose agent DIED — a
 * crash, the server restarting, the OOM killer — stays Offline until a person
 * presses Start. Nothing brings it back by itself (not the terminal socket,
 * not a send, not the queue, not the boot sweep), so a crash under memory
 * pressure can't refill memory and crash again.
 *
 * The words and the small decisions every surface shares live here: the
 * pane's placeholder (components/grid/HeldBody), the rail chip and the Sky
 * tile's chip ("Offline" — Restart is the button beside it, never the
 * chip's words), the rail notice + Restart all
 * (components/sidebar/OfflineBar) and the send paths' "Queued" toast. The
 * Start itself is lib/revive's `startSession` (POST
 * /api/instances/{title}/revive), which releases the hold on the server. */

import { ApiError } from "../api/client";
import type { Instance } from "../api/types";
import { STATE_WORDS } from "./stateWords";

/** The chip's word for a held session: the state alone, from the one table
 * (lib/stateWords). The remedy is the Restart button beside it, never a verb
 * inside the chip (pass-2 judge M1/M3). */
export const HELD_CHIP = STATE_WORDS.offline.label;

/** The second sentence of the pane's placeholder. */
export const HELD_TEXT = "It won't start by itself, so it uses no memory.";

/** A row the server holds offline, and that this device can Start: never a
 * remote device's row (its own server owns its hold), a paused one (Resume
 * is its way back) or one whose folder is gone. */
export function isHeldOffline(inst: Partial<Instance> | null | undefined): boolean {
  if (!inst || !inst.held_offline) return false;
  if (inst.device || inst.status === "paused" || inst.workspace_missing) return false;
  return true;
}

/** "Offline since the server restarted." — `reason` as the server sent it,
 * a plain "Offline since a crash." when it sent none. */
export function heldSince(reason: string | null | undefined): string {
  const r = String(reason || "").trim().replace(/[.\s]+$/, "");
  return "Offline since " + (r || "a crash") + ".";
}

/** The pane placeholder's sentence: why it is down, then why it stays down. */
export function heldLine(reason: string | null | undefined): string {
  return heldSince(reason) + " " + HELD_TEXT;
}

/** The chip's tooltip (rail row, Sky tile). */
export function heldHint(reason: string | null | undefined): string {
  return heldSince(reason) + " " + HELD_TEXT + " Press Start to bring it back.";
}

/** A /send the server refused because the session is held: 409 with
 * `{"error": HELD_REFUSED, "held": true}`. The prompt is QUEUED on the
 * server and sent after Start — so it is not a failure to toast as one. */
export function isHeldRefusal(err: unknown): boolean {
  if (!(err instanceof ApiError) || err.status !== 409) return false;
  const b = err.body as { held?: unknown } | null;
  return !!b && typeof b === "object" && b.held === true;
}

/** Whether the held refusal KEPT the prompt: /send answers `queued: true`
 * (or no `queued` at all — Send now keeps its queue item); an unsubmitted
 * paste, an Enter or dictation is `queued: false`, nothing kept. */
export function heldWasQueued(err: unknown): boolean {
  const b = err instanceof ApiError ? (err.body as { queued?: unknown } | null) : null;
  return !(b && typeof b === "object" && b.queued === false);
}

/** The toast for a send to a held session (`queued`: the server kept it). */
export function heldQueuedText(name: string, queued = true): string {
  return queued ? "Queued — " + name + " is offline; press Restart to send it." : name + " is offline since a crash — press Restart, then send it again.";
}

/** The rows the rail's notice counts (this device's held sessions).
 * `missing` = the session's agent CLI isn't installed here (sessionState's
 * `agentMissing`, passed in: that module imports this one): Start all skips
 * such a row (`agent not installed`) and its pane offers Install instead, so
 * the notice doesn't count it or offer to Start it. */
export function heldRows(instances: Instance[], missing?: (i: Instance) => boolean): Instance[] {
  return instances.filter((i) => !i.pending && !i.sleeping && isHeldOffline(i) && !(missing && missing(i)));
}

/** The rail notice's sentence for `n` held sessions (n ≥ 1). */
export function heldNoticeText(n: number): string {
  const who = n === 1 ? "1 session stayed" : n + " sessions stayed";
  const them = n === 1 ? "it uses" : "they use";
  return who + " offline after a crash, so " + them + " no memory. Start the ones you need.";
}

/** What a dismissed notice remembers: WHICH sessions it was about. A new
 * session held later (a second crash) brings the notice back; the same set
 * shrinking as you Start them one by one does not. */
export function heldNoticeKey(rows: Pick<Instance, "title">[]): string {
  return rows
    .map((r) => r.title)
    .sort()
    .join("\n");
}

/** Whether a notice dismissed for `dismissed` stays hidden for `current`:
 * every session it is about now was already in the dismissed set. */
export function heldNoticeHidden(dismissed: string | null | undefined, current: string): boolean {
  if (!dismissed || !current) return !current;
  const seen = new Set(dismissed.split("\n"));
  return current.split("\n").every((t) => seen.has(t));
}
