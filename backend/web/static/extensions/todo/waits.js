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

/** "PR #3931" from a pull request URL ("the PR" when it has no number). */
export function prName(url) {
  const m = /\/pulls?\/(\d+)/.exec(String(url || ""));
  return m ? "PR #" + m[1] : "the PR";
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
export function wantsApproval(t) {
  const w = waitOf(t);
  const a = approvalOf(t);
  return !!t && !t.done && !!w && w.state === "met" && !!a && !a.approved_at && !a.declined_at && checkStateOf(t) !== "working";
}

/** Can the person approve early (the row menu's "Approve now")? The item
 * still waits and has an action nobody has answered yet. */
export function canApproveNow(t) {
  const w = waitOf(t);
  const a = approvalOf(t);
  return !!t && !t.done && !!w && w.state === "waiting" && !!a && !a.approved_at && !a.declined_at;
}

/** Something stopped the wait or its check, so the item is the person's
 * again, with the reason (`troubleLine`): a wait with an error (a PR closed
 * unmerged, a PR that can't be read), or a check that couldn't start or
 * never reported. Not while an agent is on it. */
export function inTrouble(t) {
  const w = waitOf(t);
  if (!t || t.done || !w) return false;
  const cs = checkStateOf(t);
  if (cs === "working") return false;
  if (w.state === "waiting") return !!w.error;
  return w.state === "met" && cs === "stopped";
}

/** Why it is the person's again, in words. */
export function troubleLine(t) {
  const w = waitOf(t);
  if (!w) return "";
  const pr = prName(w.pr_url);
  if (w.state === "waiting" && w.error) {
    const e = String(w.error);
    if (/closed without merging/i.test(e)) return pr + " was closed without merging.";
    if (/^can'?t read/i.test(e)) return "MindFlock can't read " + pr + " right now, so nothing checks this yet.";
    return "The wait stopped: " + e.replace(/\.$/, "") + ".";
  }
  const c = t.check && typeof t.check === "object" ? t.check : {};
  if (c.error && !c.session) return "The check couldn't start: " + String(c.error).replace(/\.$/, "") + ".";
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
  if (!w || cs === "needs_you") return "";
  if (w.state === "waiting") return w.error ? "" : "waiting";
  return w.state === "met" && cs === "working" ? "checking" : "";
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
  const kind = handledKind(t, (now instanceof Date ? now : new Date(now)).getTime() / 1000);
  if (kind === "checked") {
    const r = firstSentence(reportOf(t));
    return r ? "Checked for you: " + lowerLead(r).replace(/[.!?…]?$/, (x) => x || ".") : "Checked for you.";
  }
  if (!t || t.done) return "";
  if (cs === "working" && w) return "An agent is checking this now.";
  if (inTrouble(t)) return troubleLine(t);
  if (cs === "needs_you" && w) {
    const r = firstSentence(reportOf(t));
    return "An agent checked and says this needs you" + (r ? ": " + lowerLead(r) : ".");
  }
  if (!w || w.state !== "waiting") return "";
  const a = approvalOf(t);
  if (a && a.declined_at) return "";
  const ev = eventWords(w, now);
  if (a && !a.approved_at) return cap(ev) + ", you're asked to approve; then an agent will " + a.what + ".";
  return "An agent checks this " + ev + ". Nothing for you to do.";
}

/** The approval card's words: {seen, ask}. */
export function approvalWords(t) {
  const w = waitOf(t) || {};
  const a = approvalOf(t) || { what: "" };
  const seen = String(w.seen || "").trim();
  const pr = prName(w.pr_url);
  // `seen` is the watcher's words: "PR #88 merged 14:02, live from 14:07",
  // "PR #412 merged 14:02", "the time came (2026-12-16 15:00)".
  let lead;
  if (w.on === "live") lead = "It's live (" + (seen || pr + " merged") + ").";
  else if (w.on === "time") lead = "It's time" + (seen ? " (" + seen.replace(/^the time came\s*\(?|\)$/g, "") + ")" : "") + ".";
  else lead = cap(seen || pr + " merged") + ".";
  const prod = /\bprod(uction)?\b|\blive\b/i.test(a.what + " " + (t && t.text));
  const why = prod ? "This changes production, so it waits for you." : "This reaches outside your code, so it waits for you.";
  return {
    seen: lead + " " + why,
    ask: "If you approve, an agent will " + a.what + " once and report what it did. Nothing else.",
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

/** What a sent approval came to, from the answer's status and body:
 *   {todo, approved, stale, error}
 * `stale` (409): the item changed since it was drawn — re-read the list and
 * redraw so the person reads the new action first. A start that failed or
 * was busy leaves the item unapproved: `error` says so, Approve stays. */
export function approveResult(status, body) {
  const b = body && typeof body === "object" ? body : {};
  const todo = b.todo && typeof b.todo === "object" && b.todo.id ? b.todo : null;
  const said = String((typeof b.detail === "string" && b.detail) || (typeof b.error === "string" && b.error) || "").trim();
  if (status === 409) {
    return { todo: null, approved: false, stale: true, error: "This changed since you looked. Read it again before you approve" + (said ? " (" + said.replace(/[.!?]$/, "") + ")." : ".") };
  }
  const ok = status >= 200 && status < 300;
  const busy = b.code === "busy";
  const a = approvalOf(todo);
  // Approved: a 2xx that is not "busy" or ok: false, whose item (when it
  // came back) carries approved_at or a running check.
  const approved = ok && !busy && b.ok !== false && (!todo || !!(a && a.approved_at) || checkStateOf(todo) === "working");
  if (approved) return { todo, approved, stale: false, error: "" };
  const why = said || (busy ? "an agent is busy with it" : "");
  return { todo, approved: false, stale: false, error: "Not approved yet: the agent didn't start" + (why ? " (" + why.replace(/[.!?]$/, "") + ")" : "") + ". Try Approve again." };
}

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
 * "Stop waiting", and "I'll do it" on an item whose wait or check went
 * wrong (its wait and approval dropped: plainly the person's). */
export function waitRequest(kind, t) {
  const id = t && t.id;
  if (kind === "approve_now") return { method: "POST", path: itemPath(id, "approve"), body: approveBody(t, true) };
  if (kind === "stop") return { method: "POST", path: itemPath(id, "wait"), body: { cancel: true } };
  if (kind === "take_back") return { method: "PATCH", path: itemPath(id), body: { wait: "", approval: "" } };
  return null;
}

/** The in-place confirm line before "Approve now". */
export function approveNowLine(t, now) {
  const a = approvalOf(t) || { what: "" };
  const ev = eventWords(waitOf(t), now);
  return "Approve now? An agent will " + a.what + " right away instead of " + ev + ".";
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
  const ev = s.on === "live" ? (s.pr_url ? "when it is live, after " + prName(s.pr_url) + " merges" : "when it is live") : s.pr_url ? "when " + prName(s.pr_url) + " merges" : "once its PR merges";
  return s.approval ? "This reads like something an agent could do " + ev + ", after you approve." : "This reads like something an agent could check " + ev + ".";
}

/** POST /wait's body for the suggestion, or null when it names no PR (the
 * in-place form asks for one). */
export function suggestBody(t) {
  const s = (t && t.suggest) || {};
  if (!s.pr_url || (s.on !== "pr_merged" && s.on !== "live")) return null;
  const body = { on: s.on, pr_url: s.pr_url };
  if (s.approval) body.approval = { what: String(t.text || "").trim() };
  return body;
}

/** The in-place form's body ({on, pr, at, approve}) → POST /wait's body, or
 * {error} in words. */
export function formBody(f, t) {
  const on = f && (f.on === "time" || f.on === "live") ? f.on : "pr_merged";
  const body = { on };
  if (on === "time") {
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(String((f && f.at) || ""))) return { error: "Pick a day and time." };
    body.at = String(f.at).slice(0, 16);
  } else {
    const pr = String((f && f.pr) || "").trim();
    if (!isPrUrl(pr)) return { error: "Paste the pull request's link, like https://github.com/org/repo/pull/123." };
    body.pr_url = pr;
  }
  if (f && f.approve) body.approval = { what: String((t && t.text) || "").trim() };
  return body;
}

/** The form's start: from the suggestion, else the item's own PR. */
export function formStart(t) {
  const s = (t && t.suggest) || {};
  const pr = s.pr_url || (t && t.pr_url) || "";
  return { on: s.on === "live" ? "live" : "pr_merged", pr, at: "", approve: !!s.approval, error: "", sending: false };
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
    if (wantsApproval(t)) {
      approvals.push(t);
      continue;
    }
    mine.push(!t.done && inTrouble(t) && t.kind !== "needs_you" && t.kind !== "manual_test" ? Object.assign({}, t, { kind: "needs_you" }) : t);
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
