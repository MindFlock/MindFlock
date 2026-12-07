/** todo/chat.js — the pure part of a to-do's chat ("Ask about a to-do").
 *
 * A to-do an agent added names its session; the person asks that agent what
 * exactly it needs (POST /api/todo/items/<id>/ask) and its answer lands on the
 * item's `thread` ({role: "you"|"agent", text, at, from?, amended?}, oldest
 * first). This module reads that state for the window (view.js draws it);
 * nothing here touches the DOM, so vitest covers it. */

/** The item's messages, cleaned: unknown roles and empty texts dropped. */
export function threadOf(t) {
  const raw = t && Array.isArray(t.thread) ? t.thread : [];
  return raw.filter((m) => m && (m.role === "you" || m.role === "agent") && typeof m.text === "string" && m.text.trim());
}

/** Is the person's last question still unanswered? */
export function waiting(t) {
  const th = threadOf(t);
  return th.length > 0 && th[th.length - 1].role === "you";
}

/** "dev::title" — a session on another device (read-only from here). */
export function isRemote(session) {
  return typeof session === "string" && session.includes("::");
}

/** Who can be asked about `t`, given the open sessions (`known`: a Set of
 * titles, or null when the host cannot say):
 *   {state: "none"}    no session added it: no chat
 *   {state: "remote"}  on another device: read-only, no box
 *   {state: "closed"}  not open here: asking reopens it (Recently closed)
 *   {state: "live"}    ask away */
export function askTarget(t, known) {
  const s = t && typeof t.session === "string" ? t.session.trim() : "";
  if (!s) return { state: "none", session: "" };
  if (isRemote(s)) return { state: "remote", session: s };
  if (known && !known.has(s)) return { state: "closed", session: s };
  return { state: "live", session: s };
}

/** Show the chat for this row? Any item a session added, or one that
 * already has a conversation. */
export function hasChat(t, known) {
  return askTarget(t, known).state !== "none" || threadOf(t).length > 0;
}

/** Answers newer than `seenAt` (epoch seconds; 0 = never looked). */
export function unseenAnswers(t, seenAt) {
  const since = Number(seenAt) || 0;
  return threadOf(t).filter((m) => m.role === "agent" && (Number(m.at) || 0) > since).length;
}

/** The newest message time (what "seen" records when the chat is open). */
export function lastAt(t) {
  const th = threadOf(t);
  return th.length ? Number(th[th.length - 1].at) || 0 : 0;
}

/** A failed ask (the route's {error, code}) → what the chat says and the
 * one action it offers: {line, action: "reopen"|null}. */
export function askFailure(err) {
  const body = err && err.body && typeof err.body === "object" ? err.body : {};
  const code = typeof body.code === "string" ? body.code : "";
  const line = (typeof body.error === "string" && body.error) || (err && err.message) || "Couldn't send the question.";
  return { line, code, action: code === "closed" ? "reopen" : null };
}

/** "Updated the to-do's text and details" for an answer that rewrote it. */
export function amendedLine(m) {
  const f = m && Array.isArray(m.amended) ? m.amended.filter((x) => x === "text" || x === "details") : [];
  if (!f.length) return "";
  return "Updated the to-do's " + (f.length === 2 ? "text and details" : f[0]);
}

/** Prune the seen-map (api.storage) to the items still listed. */
export function pruneSeen(seen, ids) {
  const keep = new Set(ids);
  const out = {};
  for (const [k, v] of Object.entries(seen || {})) if (keep.has(k)) out[k] = v;
  return out;
}
