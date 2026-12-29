/** Fetch wrapper — port of app.js api(). JSON in/out; non-2xx throws with the
 * server's error message when it sent one. A 401 means the access-token gate
 * turned on mid-session: reload so the auth screen takes over. */

import { PERSON_HEADER, sendingWords, withSendingToast } from "../lib/pastePaths";
import { toast } from "../lib/toast";
import { guardNoticeText, mayCarryGuard } from "./guardNotice";

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(status: number, message: string, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

/** The shared request: JSON body encoding, the 401 reload, and a thrown
 * ApiError (the server's message when it sent one) on non-2xx. Resolves to the
 * raw response text. */
async function request(path: string, opts?: RequestInit & { json?: unknown }): Promise<string> {
  // A path in words for a session on another computer: the server carries
  // the file there first (lib/pastePaths), so the answer may take a moment.
  return withSendingToast(sendingWords(path, opts || {}), () => send(path, opts));
}

/** The app's own page says so on every request (lib/pastePaths): only such a
 * request may make the server read a file the person named. */
function personHeaders(h: HeadersInit | undefined): Headers {
  const out = new Headers(h || {});
  out.set(PERSON_HEADER, "1");
  return out;
}

async function send(path: string, opts?: RequestInit & { json?: unknown }): Promise<string> {
  const init: RequestInit = { ...opts };
  if (opts && "json" in opts && opts.json !== undefined) {
    init.method = init.method || "POST";
    init.headers = { "Content-Type": "application/json", ...(init.headers || {}) };
    init.body = JSON.stringify(opts.json);
  }
  init.headers = personHeaders(init.headers);
  let r: Response;
  try {
    r = await fetch(path, init);
  } catch (err) {
    // A cancelled request stays what it was: callers tell it apart by name.
    if ((err as Error)?.name === "AbortError") throw err;
    // The browser's own "Failed to fetch" / "NetworkError…" names no reason a
    // person can act on: the server is down or restarting.
    throw new ApiError(0, UNREACHABLE, null);
  }
  if (r.status === 401) {
    location.reload();
    throw new ApiError(401, "unauthorized", null);
  }
  const text = await r.text();
  if (!r.ok) {
    const body = parse(text);
    // Words, never the request: "/api/test-plans/x/fix -> 500" in a toast is
    // the server's address, not a reason. `detail` is the plain sentence a
    // route writes for people; `error` is the older terse field.
    let msg = statusSentence(r.status);
    if (body && typeof body === "object") {
      const b = body as Json;
      const listed = validationSentence(b.detail);
      if (typeof b.detail === "string" && b.detail) msg = b.detail;
      else if (listed) msg = listed;
      else if (typeof b.error === "string" && b.error) msg = b.error;
    }
    throw new ApiError(r.status, msg, body);
  }
  // A guard hook rewrote the prompt, or failed open: said once, here, for
  // every caller (api/guardNotice).
  if (mayCarryGuard(text)) {
    const note = guardNoticeText(parse(text));
    if (note && typeof document !== "undefined") toast(note, { duration: 6000 });
  }
  return text;
}

/** What a request says when the server never answered (status 0). */
export const UNREACHABLE = "Couldn't reach MindFlock. Is it still running?";

/** FastAPI's 422 puts a list in `detail`: [{loc: ["body", "title"], msg}].
 * The first entry's message, with the field it is about when there is one;
 * "" when `detail` is not that list. */
function validationSentence(detail: unknown): string {
  if (!Array.isArray(detail) || !detail.length) return "";
  const first = detail[0] as { loc?: unknown; msg?: unknown } | null;
  const msg = typeof first?.msg === "string" ? first.msg.trim() : "";
  if (!msg) return "";
  const loc = Array.isArray(first?.loc) ? first.loc : [];
  const field = loc.length > 1 ? loc[loc.length - 1] : "";
  return typeof field === "string" && field ? field + ": " + msg : msg;
}

/** What a failed request says when the server sent no reason of its own. */
export function statusSentence(status: number): string {
  if (status === 404) return "MindFlock couldn't find that — it may have just been removed.";
  if (status >= 500) return "MindFlock hit an error (details in the log).";
  return "MindFlock couldn't do that (error " + status + ").";
}

function parse(text: string): unknown {
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return text;
  }
}

export async function api<T = unknown>(
  path: string,
  opts?: RequestInit & { json?: unknown }
): Promise<T> {
  return parse(await request(path, opts)) as T;
}

/** api() for a plain-text endpoint (a pane's history capture): the same 401
 * reload and error handling, but the body comes back verbatim — never run
 * through JSON.parse, which would turn an empty capture into null. */
export function apiText(path: string, opts?: RequestInit & { json?: unknown }): Promise<string> {
  return request(path, opts);
}

/** For bytes: a raw body in (a recorded clip for /api/voice/transcribe) or
 * audio out (/api/voice/speak). The same 401 reload as api(), but the
 * Response comes back whatever its status — the caller reads the body the way
 * it needs (arrayBuffer, or json for the error). */
export async function apiRaw(path: string, init?: RequestInit): Promise<Response> {
  const r = await fetch(path, { ...init, headers: personHeaders(init?.headers) });
  if (r.status === 401) {
    location.reload();
    throw new ApiError(401, "unauthorized", null);
  }
  return r;
}

/** Instance-scoped fetch: `api('/api/instances/' + encodeURIComponent(title) +
 * suffix, opts)`. Centralizes the encode-and-concat so no call site can forget
 * encodeURIComponent. `suffix` starts the path segment(s) after the title,
 * e.g. `'/close'`, `'/queue'`, `'?item=' + …`, or `''` for the bare instance. */
export function instApi<T = unknown>(
  title: string,
  suffix: string,
  opts?: RequestInit & { json?: unknown }
): Promise<T> {
  return api<T>("/api/instances/" + encodeURIComponent(title) + suffix, opts);
}

type Json = Record<string, unknown>;
