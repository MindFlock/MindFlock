/** A path the person pastes or sends, for a session on another computer
 * (backend core/paste_paths.py decides; docs/web-ui.md "Shared files").
 *
 * The server carries a file named by a path here to the computer the session
 * runs on and puts its path THERE in the text. All this side does:
 *  - marks every request of the app's own page (PERSON_HEADER), so the server
 *    knows the person sent it and not an agent;
 *  - tells whether text may hold a path (`looksLikePaths`, the server's own
 *    regex), so the terminal's paste stays instant for ordinary text;
 *  - while such a request is held for a copy, says "Sending the file to
 *    mac-mini…", then what the server did (`paste_note`). */

import { retractToast, toast } from "./toast";

/** The header the server reads (core/paste_paths.py PERSON_HEADER). */
export const PERSON_HEADER = "X-MindFlock-Person";

/** Text longer than this is never looked at (the server's TEXT_MAX). */
export const TEXT_MAX = 16 * 1024;

/** The start of a path, never glued to a word or a URL: `~/`, `/a/b` (a
 * second segment, so `/compact` is no path), `C:\`, `\\server`, `file://`.
 * The same rule as the server's LOOKS_RE. */
export const LOOKS_RE = /(?:^|(?<=[\s"'(<[=`]))(?:~[/\\]|\/[^\s/]+\/|[A-Za-z]:[\\/]|\\\\[^\s\\]|file:\/\/)/m;

export function looksLikePaths(text: unknown): boolean {
  return typeof text === "string" && text.length > 0 && text.length <= TEXT_MAX && LOOKS_RE.test(text);
}

/** The toast's id: "Sending…" is replaced in place by what happened. */
export const PASTE_TOAST = "paste-paths";

/** The computer a namespaced title (`mac-mini::fix-login`) runs on, else "". */
function deviceOf(encodedTitle: string): string {
  let t = encodedTitle;
  try {
    t = decodeURIComponent(encodedTitle);
  } catch {
    /* as it is */
  }
  const i = t.indexOf("::");
  return i > 0 ? t.slice(0, i) : "";
}

const SESSION_ROUTES = /^\/api\/instances\/([^/?#]+)\/(send|queue|queue\/edit|answer)(?:[?#]|$)/;
const FWD_CREATE = /^\/api\/devices\/([^/?#]+)\/fwd\/api\/instances(?:[?#]|$)/;
const PASTE_IMAGE = /^\/api\/paste-image\?(?:.*&)?session=([^&#]+)/;

/** What to say while a request may be held for a copy to another computer,
 * or "" when it won't be. */
export function sendingWords(path: string, init: { method?: string; json?: unknown; body?: unknown }): string {
  if ((init.method || (init.json !== undefined ? "POST" : "GET")).toUpperCase() !== "POST") return "";
  const img = PASTE_IMAGE.exec(path);
  if (img) {
    const dev = deviceOf(img[1]);
    return dev ? "Sending the picture to " + dev + "…" : "";
  }
  let dev = "";
  const s = SESSION_ROUTES.exec(path);
  if (s) dev = deviceOf(s[1]);
  else {
    const f = FWD_CREATE.exec(path);
    if (f) dev = deviceOf(f[1]) || f[1];
  }
  if (!dev) return "";
  const j = init.json as Record<string, unknown> | undefined;
  if (!j || typeof j !== "object") return "";
  const texts: unknown[] = [j.text, j.prompt, ...(Array.isArray(j.texts) ? j.texts : [])];
  return texts.some(looksLikePaths) ? "Sending the file to " + dev + "…" : "";
}

/** Hold a "Sending…" toast while `run` is in flight (shown only when it
 * takes a moment), then say the answer's `paste_note` — said for any
 * answer that has one (a session here gets "That file isn't on laptop"). */
export async function withSendingToast(words: string, run: () => Promise<string>): Promise<string> {
  if (!words) {
    const text = await run();
    const note = pasteNote(text);
    if (note) toast(note, { id: PASTE_TOAST });
    return text;
  }
  let shown = false;
  const timer = setTimeout(() => {
    shown = true;
    toast(words, { id: PASTE_TOAST, duration: 120000 });
  }, 400);
  try {
    const text = await run();
    clearTimeout(timer);
    const note = pasteNote(text);
    if (note) toast(note, { id: PASTE_TOAST });
    else if (shown) retractToast(words);
    return text;
  } catch (err) {
    clearTimeout(timer);
    if (shown) retractToast(words);
    throw err;
  }
}

/** An answer's `paste_note` (what was carried, and what was not and why). */
export function pasteNote(text: string): string {
  if (!text || text.indexOf('"paste_note"') < 0) return "";
  try {
    const v = JSON.parse(text) as { paste_note?: unknown };
    return typeof v?.paste_note === "string" ? v.paste_note : "";
  } catch {
    return "";
  }
}
