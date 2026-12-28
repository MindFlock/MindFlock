/** The quiet line under one session's message box (wave 1.28): "This looks
 * like api-auth's work. Send it there instead". The server decides, by
 * names and sure shared words only (POST /api/router/elsewhere, words only:
 * nothing is sent and no model runs); never for a guess. It never blocks
 * Enter. Once a person sends the text anyway, or closes the line, it is not
 * shown again for that text. */

import { api } from "../../api/client";

export interface ElsewhereHint {
  title: string;
  line: string;
  how: "name" | "words";
}

/** Shortest text worth asking about. */
export const HINT_MIN_CHARS = 8;
/** The pause in typing before asking. */
export const HINT_WAIT_MS = 450;

const dismissed = new Set<string>();

function key(here: string, text: string): string {
  return here + "\u0000" + String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
}

/** The person sent `text` to `here` anyway, or closed the line: never again
 * for that text in that box. */
export function dismissElsewhere(here: string, text: string): void {
  if (String(text || "").trim()) dismissed.add(key(here, text));
}

export function isDismissed(here: string, text: string): boolean {
  return dismissed.has(key(here, text));
}

/** Tests. */
export function resetElsewhere(): void {
  dismissed.clear();
}

/** The hint for `text` typed into `here`'s box, or null (too short,
 * dismissed, the server sees no clear other session, or it can't be asked). */
export async function fetchElsewhere(here: string, text: string): Promise<ElsewhereHint | null> {
  const t = String(text || "").trim();
  if (!here || t.length < HINT_MIN_CHARS || isDismissed(here, t)) return null;
  try {
    const body = await api<{ hint?: ElsewhereHint | null }>("/api/router/elsewhere", { method: "POST", json: { text: t, here } });
    const h = body?.hint;
    return h && typeof h.title === "string" && h.title && h.title !== here ? h : null;
  } catch {
    return null; // a hint is never worth an error
  }
}
