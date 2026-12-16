/** todo/chat.js — the pure part of a to-do's chat ("Ask about a to-do").
 *
 * A to-do an agent added names its session; the person asks that agent what
 * exactly it needs (POST /api/todo/items/<id>/ask) and its answer lands on the
 * item's `thread` ({role: "you"|"agent", text, at, from?, amended?}, oldest
 * first). This module reads that state for the window (view.js draws it);
 * nothing here touches the DOM, so vitest covers it. */

import { approvalBlocksCheck, checkBusy } from "./waits.js";

/** The item's messages, cleaned: unknown roles and empty texts dropped. */
export function threadOf(t) {
  const raw = t && Array.isArray(t.thread) ? t.thread : [];
  return raw.filter((m) => m && (m.role === "you" || m.role === "agent") && typeof m.text === "string" && m.text.trim());
}

/** Is the person's last question still unanswered? (Handing the to-do to an
 * agent — a "check" message — is not a question.) */
export function waiting(t) {
  const th = threadOf(t);
  const last = th[th.length - 1];
  return !!last && last.role === "you" && last.kind !== "check";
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

/* --- "Have an agent check" ------------------------------------------------
 * The person hands a to-do to an agent (POST /api/todo/items/<id>/check, or
 * /api/todo/check for several): the session that added it when it is live,
 * else a new session. The item carries `check: {session, state, at, how}`
 * (state: working | done | needs_you | stopped); the agent's report is an
 * agent message on the thread with kind "check". */


const CHECK_STATES = ["working", "done", "needs_you", "stopped"];

/** The item's agent check, or null. */
export function checkOf(t) {
  const c = t && t.check && typeof t.check === "object" ? t.check : null;
  if (!c || typeof c.session !== "string" || !c.session || !CHECK_STATES.includes(c.state)) return null;
  return c;
}

/** Is an agent on it right now? (running, or `starting`: the server has
 * claimed the item for a check whose session is not up yet — for at most
 * waits.STARTING_STALE_S; an older claim never started). `nowS`: epoch
 * seconds (the clock's when left out). */
export function checking(t, nowS) {
  const c = checkOf(t);
  if (c && c.state === "working") return true;
  return checkBusy(t, nowS);
}

/** Can the person hand it to an agent? (open, no agent on it, and no
 * approval short of approved — asked or declined: only Approve starts an
 * agent on that one, as the server's store.approval_unanswered.) */
export function canCheck(t, nowS) {
  return !!t && !t.done && !String(t.id || "").startsWith("tmp-") && !checking(t, nowS) && !approvalBlocksCheck(t);
}

/** The row's chip for its check: {label, state, title}, or null. */
export function checkChip(t) {
  const c = checkOf(t);
  if (!c) return null;
  const who = c.session;
  if (c.state === "working") return { state: "working", label: "Agent checking", title: (c.quiet ? "An agent is checking this in the background." : who + " is checking this.") + " Its report shows up under the to-do." };
  if (c.state === "done") return { state: "done", label: "Agent checked", title: who + " checked this off. Its report is under the to-do." };
  if (c.state === "needs_you") return { state: "needs_you", label: "Agent: needs you", title: who + " checked and says you still have to act. Its report is under the to-do." };
  return { state: "stopped", label: "Agent stopped", title: who + " went away before it reported." };
}

/** Words for the check button, by where the work would go. */
export function checkWords(t, known) {
  const target = askTarget(t, known);
  const again = !!checkOf(t);
  const button = again ? "Have an agent check again" : "Have an agent check";
  const hint =
    target.state === "live"
      ? "Sends it to " + target.session + ", which added it, to do or verify it itself. Its report shows up here."
      : "Starts a new session to do or verify it. Its report shows up here.";
  return { button, hint };
}

/** A bulk check's results ({id, ok, code?, error?, session?}) → what to
 * tell the person: {started: n, needFolder: [ids], errors: [lines]}. */
export function checkOutcome(results) {
  const out = { started: 0, needFolder: [], needsApproval: [], errors: [] };
  for (const r of Array.isArray(results) ? results : []) {
    if (!r || typeof r !== "object") continue;
    if (r.ok) out.started++;
    else if (r.code === "need_folder") out.needFolder.push(String(r.id));
    // Waits for the person's approval: said on its card, not as an error.
    else if (r.code === "needs_approval") out.needsApproval.push(String(r.id));
    else if (r.error) out.errors.push(String(r.error));
  }
  return out;
}
