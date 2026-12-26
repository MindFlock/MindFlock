/** todo/waits.js — the pure part of "to-dos that check themselves".
 *
 * A to-do can wait on an event (GET /api/todo: `wait: {on: pr_merged | live
 * | time, pr_url?, at?, delay_min?, state: waiting | met | cancelled, since,
 * met_at?, seen?, error?}`), ask the person's approval for its one action
 * first (`approval: {what, token, approved_at?, declined_at?}`; the server
 * may add one itself to a waiting item that reads like a production change,
 * so the card is drawn from the item, never from what was sent), and then
 * be checked
 * by an agent (`check: {session, state, error?}`). The server also offers a
 * wait for an open item whose words read like one (`suggest: {on, pr_url?,
 * approval, why}`). This module sorts Your list into what the person must do
 * ("For you") and what MindFlock handles for them ("Handled for you"), and
 * says each in plain words (the waits-words / waits-place / waits-approve
 * studies, ~/MindFlock/ux-lab/orla-ab/WAITS-REPORT.md). No DOM, no fetch, no
 * clock of its own: vitest pins it (frontend/src/__tests__/todoWaits.test.ts).
 *
 * The phone list (static/mobile-todo.js) is a classic script and carries a
 * copy of the few rules it needs; the same test pins both. */

/** How long an item an agent checked and closed stays under "Handled for
 * you" (days). */
export const CHECKED_DAYS = 7;

/** localStorage: "open" (default: the group drawn open) | "folded" (two
 * folded lines, the study's variant B). A temporary switch. */
export const HANDLED_KEY = "mf_todo_handled";

/** localStorage: the ids whose wait suggestion the person said No to. */
export const SUGGEST_NO_KEY = "mf_todo_suggest_no";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The item's wait, or null. */
export function waitOf(t) {
  const w = t && t.wait && typeof t.wait === "object" ? t.wait : null;
  return w && typeof w.on === "string" && typeof w.state === "string" ? w : null;
}

/** The item's approval, or null. */
export function approvalOf(t) {
  const a = t && t.approval && typeof t.approval === "object" ? t.approval : null;
  return a && typeof a.what === "string" && a.what.trim() ? a : null;
}

/** The item's check state ("" when none) — read here even for a check that
 * never started (no session, `state: stopped` with an `error`). */
export function checkStateOf(t) {
  const c = t && t.check && typeof t.check === "object" ? t.check : null;
  return c && typeof c.state === "string" ? c.state : "";
}

/** A `starting` claim older than this (seconds, from `check.at`) never got
 * its session: the check didn't start (the server's same 5-minute rule). */
export const STARTING_STALE_S = 300;

/** `nowS` (epoch seconds), or the clock's when a caller gave none. */
function nowOf(nowS) {
  return typeof nowS === "number" && Number.isFinite(nowS) ? nowS : Date.now() / 1000;
}

/** A `starting` check whose claim is older than STARTING_STALE_S. */
export function startStale(t, nowS) {
  if (checkStateOf(t) !== "starting") return false;
  // The server's own test (store.stale_start): a claim with no `at` is as
  // old as can be.
  return nowOf(nowS) - (Number(t.check.at) || 0) > STARTING_STALE_S;
}

/** An agent check is on it: claimed (`starting`, for up to
 * STARTING_STALE_S) or running (`working`). */
export function checkBusy(t, nowS) {
  const cs = checkStateOf(t);
  return cs === "working" || (cs === "starting" && !startStale(t, nowS));
}

/** An action nobody answered yet: an approval neither approved nor
 * declined. Nothing starts an agent on such an item but Approve. */
export function unansweredApproval(t) {
  const a = approvalOf(t);
  return !!a && !a.approved_at && !a.declined_at;
}

/** The person said they'd do it themselves (I'll do it myself): an
 * approval declined and not approved since. It is their own to-do; only
 * an Approve ("Have an agent do it after all…") starts an agent on it. */
export function declinedApproval(t) {
  const a = approvalOf(t);
  return !!a && !!a.declined_at && !a.approved_at;
}

/** Nothing but /approve may start an agent check (the server's
 * `store.approval_unanswered`: an approval not approved — asked or
 * declined). */
export function approvalBlocksCheck(t) {
  const a = approvalOf(t);
  return !!a && !a.approved_at;
}

/** The ⋯ menu's "Have an agent do it after all…": an open to-do whose
 * approval the person declined (the in-place Approve now confirm). */
export function canApproveAfterAll(t) {
  return !!t && !t.done && declinedApproval(t) && !checkBusy(t);
}

/** "PR #3931" from a pull request URL ("the PR" when it has no number). */
export function prName(url) {
  const m = /\/pulls?\/(\d+)/.exec(String(url || ""));
  return m ? "PR #" + m[1] : "the PR";
}

/** The same, spelled out for a first mention: "pull request (PR) #3931"
 * ("the pull request (PR)" with no number). */
export function prNameFirst(url) {
  const m = /\/pulls?\/(\d+)/.exec(String(url || ""));
  return m ? "pull request (PR) #" + m[1] : "the pull request (PR)";
}

/** A GitHub pull request URL (what the in-place form accepts). */
export function isPrUrl(s) {
  return /^https?:\/\/(www\.)?github\.com\/[^/\s]+\/[^/\s]+\/pulls?\/\d+\/?(\S*)$/i.test(String(s || "").trim());
}

/** "3:00 pm". */
export function clock12(d) {
  const h = d.getHours();
  const m = d.getMinutes();
  return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " am" : " pm");
}

/** A wait's local time ("YYYY-MM-DDTHH:MM") in words, from `now`: "today at
 * 3:00 pm", "tomorrow at 9:00 am", "Tue 3:00 pm" (within six days), else
 * "Dec 30, 3:00 pm". "" for a malformed time. */
export function whenWords(at, now) {
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(String(at || ""));
  if (!m) return "";
  const d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  if (isNaN(d.getTime())) return "";
  const n = now instanceof Date ? now : new Date(now);
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(d) - day(n)) / 86400000);
  if (days === 0) return "today at " + clock12(d);
  if (days === 1) return "tomorrow at " + clock12(d);
  if (days > 1 && days <= 6) return WEEKDAYS[d.getDay()] + " " + clock12(d);
  return MONTHS[d.getMonth()] + " " + d.getDate() + (d.getFullYear() === n.getFullYear() ? "" : ", " + d.getFullYear()) + ", " + clock12(d);
}

/** What the wait is for, as the end of "An agent checks this …":
 * "when PR #3931 merges", "when it is live (about 5 min after PR #88
 * merges)", "on Tue 3:00 pm". */
export function eventWords(w, now) {
  if (!w) return "";
  if (w.on === "time") {
    const when = whenWords(w.at, now);
    return when.startsWith("today") || when.startsWith("tomorrow") ? when : "on " + when;
  }
  const pr = prName(w.pr_url);
  if (w.on === "live") {
    const d = Number(w.delay_min);
    const after = Number.isFinite(d) && d > 0 ? "about " + minutes(d) + " after " : "a few minutes after ";
    return "when it is live (" + (d === 0 ? "as soon as " + pr + " merges" : after + pr + " merges") + ")";
  }
  return "when " + pr + " merges";
}

function minutes(n) {
  if (n >= 120 && n % 60 === 0) return n / 60 + " hours";
  if (n === 60) return "an hour";
  return n + " min";
}

/** "All three jobs…" → "all three jobs…" after a colon; "PR #3 …" and
 * "I …" stay. */
function lowerLead(s) {
  return /^[A-Z][a-z]/.test(s) && !/^I\b/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s;
}

function cap(s) {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/** The approval wanted now: the wait happened, its one action is neither
 * approved nor declined, the item is open. */
export function wantsApproval(t, nowS) {
  const w = waitOf(t);
  return !!t && !t.done && !!w && w.state === "met" && unansweredApproval(t) && !checkBusy(t, nowS);
}

/** Can the person approve early (the row menu's "Approve now")? The item
 * still waits and has an action nobody has answered yet. */
export function canApproveNow(t) {
  const w = waitOf(t);
  const a = approvalOf(t);
  return !!t && !t.done && !!w && w.state === "waiting" && !!a && !a.approved_at && !a.declined_at;
}

/** Something stopped the wait or its check, so the item is the person's
 * again, with the reason (`troubleLine`): a wait the server handed to the
 * person (`flagged_at`: a PR closed unmerged, a PR it couldn't read for 30
 * minutes — `error` says which), or a check that couldn't start or never
 * reported. Not while an agent is on it; a wait whose lookup is failing but
 * not yet flagged is still MindFlock's (as the server's `store.handled`). */
export function inTrouble(t, nowS) {
  const w = waitOf(t);
  if (!t || t.done || !w || checkBusy(t, nowS)) return false;
  // Declined ("I'll do it myself"): the person's own, said plainly — no
  // reason line or re-check (the server refuses one without Approve).
  if (declinedApproval(t)) return false;
  // A claim gone stale is the person's whatever the wait says (as
  // store.handled).
  if (startStale(t, nowS)) return true;
  if (w.state === "waiting") return !!w.flagged_at;
  return w.state === "met" && (checkStateOf(t) === "stopped" || startStale(t, nowS));
}

/** The answers under an item in trouble, in order: one whose action nobody
 * answered gets the approval card's (Approve now — after the in-place
 * confirm —, I'll do it myself, Not needed: no check starts without that
 * Approve); the rest Have an agent check again and I'll do it. */
export function troubleActions(t, nowS) {
  if (!inTrouble(t, nowS)) return [];
  return unansweredApproval(t) ? ["approve_now", "decline", "notneeded"] : ["recheck", "take_back"];
}

/** Why it is the person's again, in words. */
export function troubleLine(t, nowS) {
  const w = waitOf(t);
  if (!w) return "";
  const pr = prName(w.pr_url);
  if (startStale(t, nowS)) return "The check didn't start.";
  if (w.state === "waiting") {
    const e = String(w.error || "").trim();
    if (!e) return "The wait stopped, so nothing checks this now.";
    if (/closed without merging/i.test(e)) return pr + " was closed without merging.";
    if (/^can'?t read/i.test(e)) return "MindFlock can't read " + pr + " right now, so nothing checks this yet.";
    return "The wait stopped: " + e.replace(/\.$/, "") + ".";
  }
  const c = t.check && typeof t.check === "object" ? t.check : {};
  if (c.error && !c.session) {
    const e = String(c.error).trim().replace(/\.$/, "");
    // A reason that already says it ("the check didn't start (…)") is not
    // led by "The check couldn't start: " again.
    if (/^the check (didn'?t|did not|couldn'?t|could not) start\b/i.test(e)) return cap(e) + ".";
    return "The check couldn't start: " + e + ".";
  }
  return "The check never reported.";
}

/** Where an item sits under "Handled for you", or "": `waiting` (its wait
 * has not happened and nothing went wrong), `checking` (the wait happened
 * and the agent check it started is running), `checked` (an agent checked
 * it and closed it within CHECKED_DAYS of `nowS`, epoch seconds). Mirrors
 * the server's `store.handled` for the open ones, so these never count as
 * needs-you; an item that wants the person (an approval, a reason, a check
 * that says it needs them) is never here. */
export function handledKind(t, nowS) {
  if (!t || typeof t !== "object") return "";
  const cs = checkStateOf(t);
  if (t.done) {
    if (cs !== "done") return "";
    const at = Number(t.done_at) || Number(t.check && t.check.reported_at) || 0;
    return at && nowS - at <= CHECKED_DAYS * 86400 ? "checked" : "";
  }
  const w = waitOf(t);
  if (!w || cs === "needs_you" || cs === "stopped" || startStale(t, nowS)) return "";
  if (w.state === "waiting") return w.flagged_at ? "" : "waiting";
  return w.state === "met" && checkBusy(t, nowS) ? "checking" : "";
}

/** The agent's report: its newest check message ("" when none). */
export function reportOf(t) {
  const th = t && Array.isArray(t.thread) ? t.thread : [];
  for (let i = th.length - 1; i >= 0; i--) {
    const m = th[i];
    if (m && m.role === "agent" && m.kind === "check" && typeof m.text === "string" && m.text.trim()) return m.text.trim();
  }
  return "";
}

/** The report's first sentence, without a "Checked:" lead and Markdown,
 * at most `max` characters. */
export function firstSentence(text, max = 180) {
  let s = String(text || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[*_`#>]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
  s = s.replace(/^(checked|verified|worked|done|result)\s*[:\-—]\s*/i, "");
  const m = /^(.+?[.!?])(\s+(?=[A-Z0-9"“(])|$)/.exec(s);
  if (m) s = m[1];
  if (s.length > max) s = s.slice(0, max - 1).replace(/\s+\S*$/, "") + "…";
  return cap(s);
}

/** The one plain line under an item that waits, is checked, was checked, or
 * is in trouble ("" for a plain item). `now`: a Date. */
export function waitLine(t, now) {
  const w = waitOf(t);
  const cs = checkStateOf(t);
  const nowS = (now instanceof Date ? now : new Date(now)).getTime() / 1000;
  const kind = handledKind(t, nowS);
  if (kind === "checked") {
    const r = firstSentence(reportOf(t));
    return r ? "Checked for you: " + lowerLead(r).replace(/[.!?…]?$/, (x) => x || ".") : "Checked for you.";
  }
  if (!t || t.done) return "";
  if (checkBusy(t, nowS) && w) return "An agent is checking this now.";
  if (declinedApproval(t)) return "You said you'd do this yourself.";
  if (inTrouble(t, nowS)) return troubleLine(t, nowS);
  if (cs === "needs_you" && w) {
    const r = firstSentence(reportOf(t));
    return "An agent checked and says this needs you" + (r ? ": " + lowerLead(r) : ".");
  }
  if (!w || w.state !== "waiting") return "";
  const a = approvalOf(t);

  const ev = eventWords(w, now);
  if (a && !a.approved_at) return cap(ev) + ", you're asked to approve this; then an agent does it.";
  return "An agent checks this " + ev + ". Nothing for you to do.";
}

/** The approval card's words: {seen, ask, action}. The action is never
 * spliced into a sentence (its words are whatever the to-do said): the card
 * quotes it on its own line under `ask`. Any approval means it reaches
 * outside the code — that is the fact the card says, never a guess from a
 * word like "live". */
export function approvalWords(t) {
  const w = waitOf(t) || {};
  const a = approvalOf(t) || { what: "" };
  const seen = String(w.seen || "").trim();
  const pr = prName(w.pr_url);
  // `seen` is the watcher's words: "PR #88 merged 14:02, live from 14:07",
  // "PR #412 merged 14:02", "the time came (2026-12-16 15:00)".
  let lead;
  // Before it happened (an Approve now whose start failed leaves the wait
  // waiting): never "It's live".
  if (w.state !== "met") lead = "It hasn't happened yet: you're asked " + eventWords(w, new Date()) + ".";
  else if (w.on === "live") lead = "It's live (" + (seen || pr + " merged") + ").";
  else if (w.on === "time") lead = "It's time" + (seen ? " (" + seen.replace(/^the time came\s*\(?|\)$/g, "") + ")" : "") + ".";
  else lead = cap(seen || pr + " merged") + ".";
  return {
    seen: lead + " This changes something outside the code, so it waits for you.",
    ask: "If you approve, an agent does this once and reports what it did. Nothing else:",
    action: a.what,
  };
}

/** An item's route: /api/todo/items/<id>[/<tail>]. */
export function itemPath(id, tail) {
  return "/api/todo/items/" + encodeURIComponent(String(id)) + (tail ? "/" + tail : "");
}

/** POST /approve's body: the action the person read and the item's
 * `approval.token` as drawn, so the server refuses (409) an approval of
 * something that changed since; `now` before the wait happened. */
export function approveBody(t, now) {
  const a = approvalOf(t) || { what: "" };
  const body = { what: a.what, seen: typeof a.token === "string" ? a.token : "" };
  if (now) body.now = true;
  return body;
}

/** The line for a 403 `person_only`: approve and decline are the person's
 * own, from the page on the device the to-do lives on (a phone or window
 * going through another device gets this). */
export const PERSON_ONLY_LINE = "Approve this on the computer the to-do lives on.";

/** A check refused (409 / a batch row `code: "needs_approval"`): the to-do
 * waits for the person's approval, and only Approve starts an agent on it. */
export const NEEDS_APPROVAL_LINE = "This one waits for your approval.";

/** An approve that came to nothing because the to-do changed meanwhile (a
 * 200 with `approved: false`, the check started without it; or a 409
 * `needs_approval` from the claim). */
export const CHANGED_WHILE_STARTING_LINE = "It changed while the agent was starting, so nothing was approved. Read it again.";

/** POST /wait refused (409) while an agent check is starting or running. */
export const CHECK_BUSY_LINE = "An agent is checking this right now. Change it when the check is done.";

/** Under the form's box when the person unticked it and the server kept an
 * approval anyway (it decides what reaches outside the code). */
export const KEPT_APPROVAL_LINE = "This still asks you first, because it changes something outside the code.";

/** Did the server keep an approval the form asked to go without? */
export function keptApproval(f, todo) {
  const a = approvalOf(todo);
  return !!f && !f.approve && !!a && !a.declined_at;
}

/** What a sent approval came to, from the answer's status and body:
 *   {todo, approved, stale, error, what?, token?}
 * `stale` (409 `code: "changed"`): the action changed since it was drawn —
 * `what`/`token` are the item's now; redraw the card from them (and re-read
 * the list) so the person reads the new action first. A start that failed
 * (502) or was busy (409 `busy`), or any other refusal, approves nothing:
 * `error` says so and Approve stays. */
export function approveResult(status, body) {
  const b = body && typeof body === "object" ? body : {};
  const todo = b.todo && typeof b.todo === "object" && b.todo.id ? b.todo : null;
  const said = String((typeof b.detail === "string" && b.detail) || (typeof b.error === "string" && b.error) || "").trim();
  const no = (error) => ({ todo, approved: false, stale: false, error });
  if (status === 403 && b.reason === "person_only") return no(PERSON_ONLY_LINE);
  if (status === 409 && b.code === "changed") {
    const out = { todo: null, approved: false, stale: true, error: "This changed since you looked. Read it again before you approve." };
    if (typeof b.what === "string" && b.what.trim()) out.what = b.what;
    if (typeof b.token === "string") out.token = b.token;
    return out;
  }
  const ok = status >= 200 && status < 300;
  if ((ok && b.approved === false) || (status === 409 && b.code === "needs_approval")) {
    return { todo, approved: false, stale: true, error: CHANGED_WHILE_STARTING_LINE };
  }
  const busy = b.code === "busy";
  const a = approvalOf(todo);
  // Approved: a 2xx that is not "busy" or ok: false, whose item (when it
  // came back) carries approved_at or a check on it.
  if (ok && !busy && b.ok !== false && (!todo || !!(a && a.approved_at) || checkBusy(todo))) return { todo, approved: true, stale: false, error: "" };
  if (busy || status === 502 || (ok && !busy)) {
    const reason = said.replace(/^Couldn't start the check:\s*/i, "");
    const why = busy && !reason ? "an agent is busy with it" : reason;
    return no("Not approved yet: the agent didn't start" + (why ? " (" + why.replace(/[.!?]$/, "") + ")" : "") + ". Try Approve again.");
  }
  return no("Not approved: " + (said ? said.replace(/[.!?]$/, "") : "MindFlock couldn't do that") + ".");
}

/** The approval card after a 409 `changed`: the item with the action and
 * token the server says it has now (the rest unchanged). */
export function withApproval(t, what, token) {
  const a = approvalOf(t) || {};
  return Object.assign({}, t, { approval: Object.assign({}, a, { what: what || a.what || "", token: token || "" }) });
}

/** A refused request's words for the card: a 403 `person_only` is the
 * device line; a 400 on a PR link says what one looks like. */
export function refusalLine(status, body, fallback) {
  const b = body && typeof body === "object" ? body : {};
  if (status === 403 && b.reason === "person_only") return PERSON_ONLY_LINE;
  const said = typeof b.error === "string" ? b.error : "";
  if (status === 409 && b.code === "needs_approval") return NEEDS_APPROVAL_LINE;
  if (status === 409 && /check\b.*\b(running|starting|working)|\b(running|starting|working)\b.*check/i.test(said)) return CHECK_BUSY_LINE;
  if (status === 400) {
    // Plain words, never the field's own message ("wait.at goes with …").
    if (/pr_url|pull[- ]request|github\.com|\bPR\b/i.test(said)) return PR_LINK_LINE;
    if (/\bat\b|time/i.test(said)) return "Pick a day and time.";
    if (/delay/i.test(said)) return "Say how many minutes after it merges.";
    if (/approval/i.test(said)) return "Say in a few plain words what the agent should do.";
    return "MindFlock couldn't set that up. Check the link or the time and try again.";
  }
  return fallback || said || "MindFlock couldn't do that.";
}

/** What the form says about a link that is not a pull request's. */
export const PR_LINK_LINE = "Paste the pull request's link, like https://github.com/org/repo/pull/123.";

/** The approval card's three answers, in order, each with the request it
 * makes: Approve (the agent does exactly that one action), I'll do it
 * myself (it stays the person's own to-do), Not needed (checked off). */
export function approvalActions(t) {
  const id = t && t.id;
  return [
    { key: "approve", label: "Approve", primary: true, method: "POST", path: itemPath(id, "approve"), body: approveBody(t) },
    { key: "decline", label: "I'll do it myself", method: "POST", path: itemPath(id, "decline"), body: {} },
    { key: "notneeded", label: "Not needed", quiet: true, method: "PATCH", path: itemPath(id), body: { done: true } },
  ];
}

/** The other wait requests: "Approve now" (before the wait happened),
 * "Stop waiting", and "I'll do it" on an item whose wait went wrong — it
 * becomes plainly the person's: /decline when it has an action nobody
 * answered (that also cancels a waiting wait), else /wait {cancel} (a wait
 * and an approval change only there, never through a PATCH). */
export function waitRequest(kind, t) {
  const id = t && t.id;
  if (kind === "approve_now") return { method: "POST", path: itemPath(id, "approve"), body: approveBody(t, true) };
  if (kind === "stop") return { method: "POST", path: itemPath(id, "wait"), body: { cancel: true } };
  if (kind === "take_back") {
    const a = approvalOf(t);
    if (a && !a.approved_at && !a.declined_at) return { method: "POST", path: itemPath(id, "decline"), body: {} };
    return { method: "POST", path: itemPath(id, "wait"), body: { cancel: true } };
  }
  return null;
}

/** The in-place confirm line before "Approve now". */
export function approveNowLine(t, now) {
  // The action is quoted under this line (never spliced in). A flagged
  // wait (a PR closed unmerged) will not happen: no "instead of when …".
  // Only a wait that still waits for its event has an "instead of": a
  // flagged one (a PR closed unmerged) or a declined one never happens.
  const w = waitOf(t);
  if (!w || w.state !== "waiting" || w.flagged_at || declinedApproval(t)) return "Approve now? An agent does this right away:";
  return "Approve now? An agent does this right away instead of " + eventWords(w, now) + ":";
}

/** Offer the server's wait suggestion? (open, not handled, not said No to) */
export function offersSuggest(t, no) {
  const s = t && t.suggest && typeof t.suggest === "object" ? t.suggest : null;
  if (!s || t.done || waitOf(t) || String(t.id || "").startsWith("tmp-")) return false;
  return !(no && (no instanceof Set ? no.has(t.id) : Array.isArray(no) && no.includes(t.id)));
}

/** The offer's words. */
export function suggestLine(t) {
  const s = (t && t.suggest) || {};
  const ev = s.on === "live" ? (s.pr_url ? "when it is live, after " + prNameFirst(s.pr_url) + " merges" : "when it is live") : s.pr_url ? "when " + prNameFirst(s.pr_url) + " merges" : "once its pull request (PR) merges";
  return s.approval ? "This reads like something an agent could do " + ev + ", after you approve." : "This reads like something an agent could check " + ev + ".";
}

/** The most an approval's words may run (the server's own cap). */
export const ACTION_MAX = 300;

/** The one action a to-do's text names, for an approval: the text without
 * a leading event clause ("After it merges, …", "Once PR #9 merges, …",
 * "When it is live, …"), its first letter lower-cased, cut to ACTION_MAX
 * characters at a word boundary. Never the whole text blindly: the card
 * quotes these words as what an agent will do. */
export function actionWords(text) {
  let s = String(text || "").replace(/\s+/g, " ").trim();
  // An event clause is not the action: a leading one ("After it merges,
  // …", also after a label: "Cron (PR #1): after it merges, …") and a
  // trailing one ("… after it merges", "…, once it is live"). The server
  // keeps its own cleaned words on the item; this is only the request.
  const lead = /(?:^|[:;]\s*)(after|once|when)\b[^,:;]{0,120}[,:]\s*/i.exec(s);
  if (lead && s.slice(lead.index + lead[0].length).trim()) s = s.slice(lead.index + lead[0].length);
  const tail = s.replace(/[,;]?\s+(after|once|when)\s+(it|its|the|this|that|pr\b|pull)\b[^,;]*$/i, "");
  if (tail.trim()) s = tail.replace(/[\s,;:.]+$/, "");
  if (/^[A-Z][a-z]/.test(s)) s = s.charAt(0).toLowerCase() + s.slice(1);
  if (s.length > ACTION_MAX) {
    s = s.slice(0, ACTION_MAX + 1);
    const sp = s.lastIndexOf(" ");
    s = (sp > 0 ? s.slice(0, sp) : s.slice(0, ACTION_MAX)).replace(/[\s,;:]+$/, "");
  }
  return s;
}

/** POST /wait's body for the suggestion, or null when it names no PR (the
 * in-place form asks for one). An approval it asks for is the text's
 * action words; one the item already has is left alone. */
export function suggestBody(t) {
  const s = (t && t.suggest) || {};
  if (!s.pr_url || (s.on !== "pr_merged" && s.on !== "live")) return null;
  const body = { on: s.on, pr_url: s.pr_url };
  if (s.approval && !approvalOf(t)) body.approval = { what: actionWords(t.text) };
  return body;
}

/** The in-place form's body ({on, pr, at, approve, approveWas}) → POST
 * /wait's body, or {error} in words. The approval goes along only when the
 * person changed the box (`approveWas`: how it opened): ticked asks for one
 * (the text's action words), unticked sends "" (the server decides: it may
 * keep one); left as it was, the item's own approval stays as it is. */
export function formBody(f, t) {
  const on = f && (f.on === "time" || f.on === "live") ? f.on : "pr_merged";
  const body = { on };
  if (on === "time") {
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(String((f && f.at) || ""))) return { error: "Pick a day and time." };
    body.at = String(f.at).slice(0, 16);
  } else {
    const pr = String((f && f.pr) || "").trim();
    if (!isPrUrl(pr)) return { error: PR_LINK_LINE };
    body.pr_url = pr;
  }
  const was = f && typeof f.approveWas === "boolean" ? f.approveWas : false;
  const now = !!(f && f.approve);
  if (now !== was) body.approval = now ? { what: actionWords(t && t.text) } : "";
  return body;
}

/** The form's start: from the suggestion, else the item's own PR. A box
 * ticked from the suggestion counts as the person's choice (it opened
 * unticked: nothing set yet). */
export function formStart(t) {
  const s = (t && t.suggest) || {};
  const pr = s.pr_url || (t && t.pr_url) || "";
  return { on: s.on === "live" ? "live" : "pr_merged", pr, at: "", approve: !!s.approval, approveWas: false, error: "", sending: false };
}

/** The form for an item: a waiting wait opens on its own values and its
 * approval as it stands (so leaving the box alone sends no approval),
 * anything else starts from formStart. */
export function formFor(t) {
  const f = formStart(t);
  const w = waitOf(t);
  if (w && w.state === "waiting") {
    f.on = w.on === "time" || w.on === "live" ? w.on : "pr_merged";
    f.pr = w.pr_url || f.pr;
    f.at = w.at || "";
    f.approve = f.approveWas = !!approvalOf(t);
  } else if (approvalOf(t)) {
    f.approve = f.approveWas = true;
  }
  return f;
}

/** Your list, split:
 *   approvals  open items whose approval is wanted now (For you, first)
 *   mine       the rest of what the person sees as theirs — the input for
 *              model.buildSections; an item in trouble comes back marked
 *              needs_you (a copy) so it sits under For you
 *   handled    [{item, kind}] (handledKind), running checks first, then
 *              the waiting ones, then the checked ones newest first
 * `items`: the own items (open and done); `nowS`: epoch seconds. */
export function splitYourList(items, nowS) {
  const approvals = [];
  const mine = [];
  const handled = [];
  for (const t of items || []) {
    if (!t || typeof t !== "object") continue;
    const kind = handledKind(t, nowS);
    if (kind) {
      handled.push({ item: t, kind });
      continue;
    }
    if (wantsApproval(t, nowS)) {
      approvals.push(t);
      continue;
    }
    mine.push(!t.done && (inTrouble(t, nowS) || declinedApproval(t)) && t.kind !== "needs_you" && t.kind !== "manual_test" ? Object.assign({}, t, { kind: "needs_you" }) : t);
  }
  const rank = { checking: 0, waiting: 1, checked: 2 };
  const doneAt = (h) => Number(h.item.done_at) || 0;
  handled.sort((a, b) => rank[a.kind] - rank[b.kind] || (a.kind === "checked" ? doneAt(b) - doneAt(a) : 0));
  return { approvals, mine, handled };
}

/** The folded variant's two lines: {waiting, checked} counts. */
export function handledCounts(handled) {
  let waiting = 0;
  let checked = 0;
  for (const h of handled || []) {
    if (h.kind === "checked") checked++;
    else waiting++;
  }
  return { waiting, checked };
}

/** "open" | "folded" from the stored switch (anything else is "open"). */
export function handledMode(stored) {
  return stored === "folded" ? "folded" : "open";
}
