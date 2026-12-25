/** Automatic housekeeping is quiet (SPEC §1.3 principle 6, C16; T-027).
 *
 * Things MindFlock did by itself — an idea it started under its usage rule,
 * a session it moved, a model it switched down, a helper it restarted, the
 * steps it took while memory was tight — never raise a toast. Each is one
 * row in the bell, with the same one action a toast would have had ("Bring
 * it back", "Move it back"). Toasts are for the outcome of something you
 * just did.
 *
 * EventToasts asks `quietToastFor` before it toasts a move; the bell maps
 * these events to rows through `quietBellRow` (its `notifFromEvent`
 * default). An event this file does not know is neither. */

import type { EventEnvelope } from "../state/queries";
import { modelDownshiftText, MODEL_DOWNSHIFT_EVENT, type ModelDownshiftData } from "./modelDownshift";
import { movedToast, moveWithAsk, placementApi } from "./placement";

/** A bell row for an automatic event. */
export interface QuietRow {
  text: string;
  /** The session the row is about (its name and its click). */
  session?: string;
  /** The row's name when it is about no one session ("Memory"). */
  name?: string;
  /** The row's one button. */
  action?: { label: string; run(): void };
  /** Same fact, same key: a replay adds no second row. */
  dedupe?: string;
}

type MoveData = { id?: string; title?: string; device?: string; label?: string; auto?: boolean; reason?: string; kind?: string; session?: string };

/** A move (made, proposed or rolled back) the memory ladder made: its reason
 * says memory. Those are told once, in the episode's bell row
 * (`system.memory_eased`), never one by one. */
export function isMemoryMove(d: MoveData | null | undefined): boolean {
  return /memory/i.test(String(d?.reason || ""));
}

/** A move MindFlock made by itself: automatic, or for memory. */
export function isAutomaticMove(d: MoveData | null | undefined): boolean {
  return !!d?.auto || isMemoryMove(d);
}

/** Whether a placement event's toast stays down. A move you asked for, and
 * a proposal that is not for memory, still toast. */
export function quietToastFor(event: string, d: MoveData | null | undefined): boolean {
  switch (event) {
    case "placement.moved":
      return isAutomaticMove(d);
    case "placement.move_proposed":
      return isMemoryMove(d);
    case "placement.decision":
      return d?.kind === "move.rolled_back" && isAutomaticMove(d);
    default:
      return false;
  }
}

/** Undo one move, through the same ask a toast's Move it back uses. */
function moveBack(id: string, done: string): Promise<void> {
  return moveWithAsk((ok) => placementApi.undo(id, ok), done, "Couldn't move it back: ");
}

/** Undo the episode's moves, one after another. */
async function bringBack(undo: ReadonlyArray<{ title?: string; id?: string }>): Promise<void> {
  for (const u of undo) if (u?.id) await moveBack(String(u.id), "Bringing " + (u.title || "it") + " back…");
}

/** The bell row for an automatic event, or null for any other event. */
export function quietBellRow(env: EventEnvelope): QuietRow | null {
  const d = (env.data || {}) as Record<string, unknown>;
  switch (env.event) {
    // An idea that started by itself (Settings › New work › Ideas). A
    // person's own Start now is no news: the session they opened says it.
    case "ideas.changed": {
      if (d.what !== "started" || !d.auto || !d.session) return null;
      const text = String(d.text || "").replace(/\s+/g, " ").trim();
      return {
        text: "Started from Ideas" + (text ? ": " + text : ""),
        session: String(d.session),
        dedupe: "idea-started:" + String(d.id || d.session),
      };
    }
    // One row per memory episode, after it eased: what was done, and
    // Bring it back for the moves (core/memory_episode). Nothing done, no row.
    case "system.memory_eased": {
      const text = String(d.detail || "").trim();
      if (!d.bell || !text) return null;
      const undo = (Array.isArray(d.undo) ? d.undo : []) as Array<{ title?: string; id?: string }>;
      const row: QuietRow = { text, name: "Memory", dedupe: "memory-eased:" + String(d.id || env.new || env.ts || "") };
      if (undo.some((u) => u?.id)) row.action = { label: "Bring it back", run: () => void bringBack(undo) };
      return row;
    }
    // A session MindFlock moved by itself. A memory move is in its
    // episode's row instead; a move you made is your own toast.
    case "placement.moved": {
      const m = d as MoveData;
      if (!isAutomaticMove(m) || isMemoryMove(m)) return null;
      const row: QuietRow = { text: movedToast(m), session: String(m.title || env.session || ""), dedupe: "moved:" + String(m.id || env.ts || "") };
      if (m.id) row.action = { label: "Move it back", run: () => void moveBack(String(m.id), "Moving it back…") };
      return row;
    }
    // One model ran out while the plan has room: switched to the next.
    case MODEL_DOWNSHIFT_EVENT:
      return env.session ? { text: modelDownshiftText(d as ModelDownshiftData, env.session), session: env.session } : null;
    // MindFlock restarted one of its own helpers to free memory.
    case "system.helper_restarted": {
      const text = String(d.detail || "").trim();
      return text ? { text, name: "MindFlock", dedupe: "helper:" + String(env.new || "") + ":" + String(d.at || env.ts || "") } : null;
    }
    default:
      return null;
  }
}
