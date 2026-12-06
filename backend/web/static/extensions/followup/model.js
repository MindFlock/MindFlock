/** followup/model.js — the Follow-ups pane's pure logic: no DOM, no fetch,
 * no clock of its own (every time-dependent function takes `now`), so vitest
 * can pin it (frontend/src/__tests__/followupExtension.test.ts).
 *
 * The record shape is docs/followups.md's: times are epoch SECONDS (float),
 * `status` is watching | checking | needs_you | closed, `checks` is oldest
 * first, `schedule` = {next_at, queue, every_min, max_checks, until}. A
 * hand-edited file may miss any field, so every reader here tolerates
 * absence and never throws. */

// --- verdicts, outcomes, modes ---------------------------------------------

/** Verdict → what the person reads and how loud it is. `tone` drives the
 * colour: good (green), bad (red), neutral (muted), warning (gold, the check
 * itself went wrong) and due (accent: time to look yourself). */
export const VERDICTS = {
  worked: { label: "Worked", tone: "good", icon: "check", words: "it worked" },
  didnt_work: { label: "Didn't work", tone: "bad", icon: "cross", words: "it didn't work" },
  inconclusive: { label: "Inconclusive", tone: "neutral", icon: "question", words: "could not tell" },
  not_yet: { label: "Not yet", tone: "neutral", icon: "clock", words: "too early to tell" },
  stalled: { label: "Check stalled", tone: "warning", icon: "warning", words: "the check never reported" },
  due: { label: "Time to look", tone: "due", icon: "bell", words: "time to look" },
};

export function verdictInfo(verdict) {
  const v = VERDICTS[verdict];
  if (v) return v;
  const label = verdict ? String(verdict).replace(/_/g, " ") : "No verdict";
  return { label: label.charAt(0).toUpperCase() + label.slice(1), tone: "neutral", icon: "question", words: label };
}

export function verdictTone(verdict) {
  return verdictInfo(verdict).tone;
}

/** Closed outcome → badge. */
export const OUTCOMES = {
  worked: { label: "Worked", tone: "good", icon: "check" },
  didnt_work: { label: "Didn't work", tone: "bad", icon: "cross" },
  dropped: { label: "Dropped", tone: "neutral", icon: "close" },
};

export function outcomeInfo(outcome) {
  return OUTCOMES[outcome] || { label: "Closed", tone: "neutral", icon: "check" };
}

/** How a check is made: the Add dialog's three big choices and the row's
 * mode icon. */
export const MODES = [
  { id: "agent", label: "An agent investigates", short: "Agent checks", icon: "agent", hint: "It reads the logs, runs the numbers, and reports a verdict." },
  { id: "you", label: "Just remind me", short: "Reminds you", icon: "bell", hint: "At that time it lands in Needs you, and you take the look." },
  { id: "command", label: "Run a command", short: "Runs a command", icon: "terminal", hint: "Exit 0 means it worked. The output is the evidence." },
];

export function modeInfo(mode) {
  return MODES.find((m) => m.id === mode) || MODES[0];
}

export const PRIORITIES = ["high", "normal", "low"];
export const PRIORITY_LABELS = { high: "High", normal: "Normal", low: "Low" };

function prioRank(f) {
  const p = f && f.priority;
  return p === "high" ? 0 : p === "low" ? 2 : 1;
}

// --- reading a record --------------------------------------------------------

function num(x) {
  const n = Number(x);
  return Number.isFinite(n) && x !== null && x !== "" ? n : null;
}

export function checksOf(f) {
  return f && Array.isArray(f.checks) ? f.checks.filter((c) => c && typeof c === "object") : [];
}

/** The newest check (the last one: checks are stored oldest first). */
export function latestCheck(f) {
  const c = checksOf(f);
  return c.length ? c[c.length - 1] : null;
}

export function nextAt(f) {
  return num(f && f.schedule && f.schedule.next_at);
}

/** The session to jump to for a record: the latest check's session when a
 * check ran in its own session, else the one checking now, else the origin. */
export function focusTarget(f) {
  const last = latestCheck(f);
  if (last && last.session) return last.session;
  if (f && f.checking && f.checking.session) return f.checking.session;
  return (f && f.session) || "";
}

/** Why it needs the person, in one line: the server's reason when it gave
 * one, else the latest verdict in words. */
export function needsReason(f) {
  if (f && f.needs_you_reason) return String(f.needs_you_reason);
  const last = latestCheck(f);
  if (last) return verdictInfo(last.verdict).words;
  return "waiting for your call";
}

// --- sections ----------------------------------------------------------------

/** The Open tab's three sections, from whatever the server sent:
 *   needsYou   status needs_you — high priority first, then the one
 *              waiting longest (its latest check, else updated_at, oldest)
 *   checking   status checking — the longest-running check first
 *   watching   status watching — soonest next check first (none last)
 * Closed records (and anything without an id) are left out; ties keep the
 * incoming order. */
export function buildSections(followups) {
  const open = (followups || []).map((f, i) => ({ f, i })).filter(({ f }) => f && f.id && f.status !== "closed");
  const since = (f) => {
    const last = latestCheck(f);
    return num(last && last.at) ?? num(f.updated_at) ?? 0;
  };
  const needsYou = open
    .filter(({ f }) => f.status === "needs_you")
    .sort((a, b) => prioRank(a.f) - prioRank(b.f) || since(a.f) - since(b.f) || a.i - b.i)
    .map((x) => x.f);
  const checking = open
    .filter(({ f }) => f.status === "checking")
    .sort((a, b) => (num(a.f.checking && a.f.checking.since) ?? 0) - (num(b.f.checking && b.f.checking.since) ?? 0) || a.i - b.i)
    .map((x) => x.f);
  const watching = open
    .filter(({ f }) => f.status !== "needs_you" && f.status !== "checking")
    .sort((a, b) => {
      const x = nextAt(a.f);
      const y = nextAt(b.f);
      if (x === null || y === null) return (x === null) - (y === null) || a.i - b.i;
      return x - y || a.i - b.i;
    })
    .map((x) => x.f);
  return { needsYou, checking, watching };
}

/** Closed records, newest first (closed_at, falling back to updated_at). */
export function closedList(followups) {
  const at = (f) => num(f.closed_at) ?? num(f.updated_at) ?? 0;
  return (followups || [])
    .map((f, i) => ({ f, i }))
    .filter(({ f }) => f && f.id && f.status === "closed")
    .sort((a, b) => at(b.f) - at(a.f) || a.i - b.i)
    .map((x) => x.f);
}

/** {needs_you, checking, watching, next_at} for the header: the server's
 * counts when they came with the list, else counted here; next_at is the
 * soonest scheduled check among the watching ones (null when none). */
export function headerCounts(followups, serverCounts) {
  const s = buildSections(followups);
  const pick = (k, n) => {
    const v = serverCounts ? num(serverCounts[k]) : null;
    return v === null ? n : v;
  };
  const times = s.watching.map(nextAt).filter((t) => t !== null);
  return {
    needs_you: pick("needs_you", s.needsYou.length),
    checking: pick("checking", s.checking.length),
    watching: pick("watching", s.watching.length),
    next_at: times.length ? Math.min(...times) : null,
  };
}

/** The Open tab's state in words:
 *   "2 need you · 1 checking · 5 watching, next check in 3h"
 * Zero parts are left out; nothing open reads "Nothing open". An overdue
 * next check reads "next check due now". */
export function headerLine(counts, now) {
  const c = counts || {};
  const parts = [];
  if (c.needs_you) parts.push(c.needs_you + (c.needs_you === 1 ? " needs you" : " need you"));
  if (c.checking) parts.push(c.checking + " checking");
  if (c.watching) parts.push(c.watching + " watching");
  if (!parts.length) return "Nothing open";
  let line = parts.join(" · ");
  const next = num(c.next_at);
  if (c.watching && next !== null) {
    const secs = next - nowSec(now);
    line += secs <= 30 ? ", next check due now" : ", next check in " + span(secs, true);
  }
  return line;
}

/** The pane title: "Follow-ups", plus how many need the person. */
export function paneTitle(needs) {
  if (!needs) return "Follow-ups";
  return "Follow-ups · " + needs + (needs === 1 ? " needs you" : " need you");
}

// --- time ----------------------------------------------------------------------

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY_MS = 86400000;

function nowSec(now) {
  if (now instanceof Date) return now.getTime() / 1000;
  return Number(now) || 0;
}

function asDate(epoch) {
  return new Date(epoch * 1000);
}

function startOfDay(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/** Whole local days from a's day to b's day (DST-safe). */
function dayDiff(a, b) {
  return Math.round((startOfDay(b) - startOfDay(a)) / DAY_MS);
}

/** A length of time, compact: "<1 min", "45 min", "3h 20m", "2d 3h".
 * `coarse` keeps only the largest unit ("3h", "2d"), for one-line headers.
 * Rounds to the minute; a whole unit drops its zero tail ("3h", not
 * "3h 0m"). */
export function span(seconds, coarse) {
  const s = Math.max(0, Number(seconds) || 0);
  const mins = Math.round(s / 60);
  if (mins < 1) return "<1 min";
  if (mins < 60) return mins + " min";
  const days = Math.floor(mins / 1440);
  const hours = Math.floor((mins % 1440) / 60);
  const m = mins % 60;
  if (days) {
    if (coarse) return days + "d";
    return hours ? days + "d " + hours + "h" : days + "d";
  }
  if (coarse) return hours + "h";
  return m ? hours + "h " + m + "m" : hours + "h";
}

/** "9:00 AM" of a Date. */
export function clock12(d) {
  const h = d.getHours();
  const m = String(d.getMinutes()).padStart(2, "0");
  return (h % 12 || 12) + ":" + m + (h < 12 ? " AM" : " PM");
}

/** An absolute local time, as near as useful: "today 9:00 PM",
 * "tomorrow 9:00 AM", "yesterday 3:10 PM", "Tue 9:00 AM" within a week
 * either way, else "Dec 20 9:00 AM" (", 2027" outside `now`'s year). */
export function absTime(epoch, now) {
  const e = num(epoch);
  if (e === null) return "";
  const d = asDate(e);
  const n = asDate(nowSec(now));
  const days = dayDiff(n, d);
  const t = clock12(d);
  if (days === 0) return "today " + t;
  if (days === 1) return "tomorrow " + t;
  if (days === -1) return "yesterday " + t;
  if (Math.abs(days) <= 6) return WEEKDAYS[d.getDay()] + " " + t;
  const date = MONTHS[d.getMonth()] + " " + d.getDate() + (d.getFullYear() === n.getFullYear() ? "" : ", " + d.getFullYear());
  return date + " " + t;
}

/** Relative to now: "in 2d 3h", "in 45 min", "due now" (within 30 s),
 * "overdue 20 min" for a scheduled time that has passed. */
export function relTime(epoch, now) {
  const e = num(epoch);
  if (e === null) return "";
  const secs = e - nowSec(now);
  if (Math.abs(secs) <= 30) return "due now";
  return secs > 0 ? "in " + span(secs) : "overdue " + span(-secs);
}

/** How long ago something happened: "just now", "20 min ago", "3h ago". */
export function ago(epoch, now) {
  const e = num(epoch);
  if (e === null) return "";
  const secs = nowSec(now) - e;
  if (secs < 60) return "just now";
  return span(secs, true) + " ago";
}

/** A scheduled check, both ways: "in 2d 3h · Tue 9:00 AM". The `overdue`
 * flag lets the row colour a late check. */
export function whenLabel(epoch, now) {
  const e = num(epoch);
  if (e === null) return { text: "not scheduled", rel: "", abs: "", overdue: false };
  const rel = relTime(e, now);
  const abs = absTime(e, now);
  return { text: rel + " · " + abs, rel, abs, overdue: e - nowSec(now) < -30 };
}

/** `every_min` → "30 min", "6h", "1d", "1w", "90 min", "36h". */
export function everyLabel(minutes) {
  const m = num(minutes);
  if (m === null || m <= 0) return "";
  if (m % 10080 === 0) return m / 10080 + "w";
  if (m % 1440 === 0) return m / 1440 + "d";
  if (m % 60 === 0) return m / 60 + "h";
  return m + " min";
}

/** The repeat line of a watching row, or "" when it is a one-off:
 *   "every 6h, 2 of 5 checks"   every_min + max_checks
 *   "every 6h"                  every_min alone
 *   "2 of 5 checks"             max_checks alone
 *   "+2 checkpoints"            fixed later checkpoints queued
 * Pieces join with ", "; `until` adds "until Tue 9:00 AM". */
export function repeatInfo(f, now) {
  const s = (f && f.schedule) || {};
  const parts = [];
  const every = everyLabel(s.every_min);
  if (every) parts.push("every " + every);
  const max = num(s.max_checks);
  if (max !== null && max > 0) parts.push(checksOf(f).length + " of " + max + " checks");
  const queued = Array.isArray(s.queue) ? s.queue.length : 0;
  if (queued) parts.push("+" + queued + (queued === 1 ? " checkpoint" : " checkpoints"));
  const until = num(s.until);
  if (until !== null && now !== undefined) parts.push("until " + absTime(until, now));
  return parts.join(", ");
}

// --- who is checking ---------------------------------------------------------

/** One line saying who is checking now and where:
 *   origin   "Asked <session>, where it was made"
 *   new      "A check agent in <session>"
 *   command  "Running the command"
 * plus {since: "12 min", session} for the row's chip and timer. */
export function checkingInfo(f, now) {
  const c = (f && f.checking) || {};
  const sess = c.session || "";
  let who;
  // The session itself shows as a chip beside this line: never name it twice.
  if (c.via === "origin") who = "Asked the session where it was made";
  else if (c.via === "new") who = "A new read-only check agent";
  else if (c.via === "command") who = "Running the command";
  else who = "Checking";
  const since = num(c.since);
  return { who, since: since === null ? "" : span(nowSec(now) - since), session: c.via === "command" ? "" : sess };
}

/** Who made a past check, short: "agent in check-x", "origin session",
 * "command", "you". */
export function byLine(check) {
  const c = check || {};
  if (c.via === "command" || c.by === "command") return "command";
  if (c.by === "you") return "you";
  if (c.by === "server" || c.by === "mindflock") return "MindFlock";
  const who = c.by || "agent";
  if (c.via === "origin") return c.session ? who + " in " + c.session + " (origin)" : who + " in the origin session";
  if (c.session) return who + " in " + c.session;
  return who;
}

/** The expanded record's timeline, oldest first:
 *   {kind: "created", at, text}
 *   {kind: "check", n, at, by, verdict, label, tone, summary, evidence,
 *    session, next_at}
 *   {kind: "checking", at, text}        a check running now
 *   {kind: "closed", at, outcome, label, tone, text}
 * Rows without a time keep their place (a check is never dropped). */
export function timeline(f) {
  if (!f) return [];
  const rows = [];
  const created = num(f.created_at);
  if (created) rows.push({ kind: "created", at: created, text: f.created_by && f.created_by !== "you" ? "Added by " + (f.created_by === "assistant" ? "the Assistant" : "an agent") : "Added" });
  checksOf(f).forEach((c, i) => {
    const v = verdictInfo(c.verdict);
    rows.push({
      kind: "check",
      n: num(c.n) ?? i + 1,
      at: num(c.at),
      by: byLine(c),
      verdict: c.verdict || "",
      label: v.label,
      tone: v.tone,
      summary: c.summary ? String(c.summary) : "",
      evidence: c.evidence ? String(c.evidence) : "",
      session: c.session || "",
      next_at: num(c.next_at),
    });
  });
  if (f.status === "checking" && f.checking) {
    rows.push({ kind: "checking", at: num(f.checking.since), text: checkingInfo(f, 0).who });
  }
  if (f.status === "closed") {
    const o = outcomeInfo(f.outcome);
    rows.push({ kind: "closed", at: num(f.closed_at), outcome: f.outcome || "", label: o.label, tone: o.tone, text: f.outcome_note ? String(f.outcome_note) : "" });
  }
  return rows;
}

// --- "when" chips ----------------------------------------------------------

/** The quick picks; `when` is text the server's parse_when accepts. */
export const QUICK_WHEN = [
  { label: "In 1 hour", when: "in 1h" },
  { label: "Tonight", when: "tonight" },
  { label: "Tomorrow 9am", when: "tomorrow 9am" },
  { label: "In 3 days", when: "in 3d" },
  { label: "In 1 week", when: "in 1w" },
  { label: "Next week", when: "next week" },
];

/** The /api/followups/when reply → the preview line under a when box:
 *   {ok: true, text: "in 3h · today 5:00 PM", more: "+1 more check, then every 6h"}
 *   {ok: false, text: <the server's error>}
 * `reply.times` are epoch seconds; the first is the next check. */
export function previewLine(reply, now) {
  const r = reply || {};
  if (!r.ok) return { ok: false, text: r.error ? String(r.error) : "Could not read that time.", more: "" };
  const times = Array.isArray(r.times) ? r.times.map(num).filter((t) => t !== null) : [];
  if (!times.length) return { ok: false, text: "No time in that.", more: "" };
  const more = [];
  if (times.length > 1) more.push("+" + (times.length - 1) + (times.length === 2 ? " more check" : " more checks"));
  const every = everyLabel(r.every_min);
  if (every) more.push("then every " + every);
  return { ok: true, text: whenLabel(times[0], now).text, more: more.join(", ") };
}

// --- the Add form ------------------------------------------------------------

/** Field names the server may name in a 400, in the order the form shows
 * them. */
export const FORM_FIELDS = [
  "title",
  "question",
  "when",
  "every",
  "max_checks",
  "until",
  "mode",
  "command",
  "cwd",
  "success",
  "baseline",
  "how",
  "links",
  "pr_url",
  "priority",
  "session",
];

/** Which form field a server error names, or "" (the error then shows in
 * the dialog's status line). Matches a field name as a whole word
 * ("title is required", "bad when: 'tomorow'", "max_checks must be ≥ 1");
 * the first field the message names, in message order, wins. */
export function errorField(message) {
  const msg = String(message || "");
  let best = "";
  let at = Infinity;
  for (const f of FORM_FIELDS) {
    const m = new RegExp("(^|[^a-z_])" + f + "(?![a-z_])", "i").exec(msg);
    if (m && m.index < at) {
      at = m.index;
      best = f;
    }
  }
  return best;
}

/** Links text (one per line, or space/comma separated) → a clean array of
 * at most 20 unique entries. */
export function parseLinks(text) {
  const out = [];
  for (const piece of String(text || "").split(/[\s,]+/)) {
    const p = piece.trim();
    if (p && !out.includes(p)) out.push(p);
    if (out.length >= 20) break;
  }
  return out;
}

const PR_RE = /^https?:\/\/\S+\/(pull|merge_requests)\/\d+/;

/** The Add form's values → the POST /api/followups body. Blank optional
 * fields are left out so the server's defaults apply; `when` blank means
 * the server default ("tomorrow"). Repeat fields go only with `repeat` on. */
export function buildCreateBody(v) {
  const s = (x) => (typeof x === "string" ? x.trim() : "");
  const body = { title: s(v.title), question: s(v.question), created_by: "you" };
  const when = s(v.when);
  if (when) body.when = when;
  if (v.repeat) {
    const every = s(v.every);
    if (every) body.every = every;
    const max = parseInt(s(String(v.max_checks ?? "")), 10);
    if (Number.isFinite(max) && max > 0) body.max_checks = max;
  }
  const mode = MODES.some((m) => m.id === v.mode) ? v.mode : "agent";
  body.mode = mode;
  if (mode === "command") {
    body.command = s(v.command);
    if (s(v.cwd)) body.cwd = s(v.cwd);
  }
  if (mode === "agent" && v.prefer_origin === false) body.prefer_origin = false;
  for (const k of ["success", "baseline", "how", "pr_url", "session"]) if (s(v[k])) body[k] = s(v[k]);
  // One "Links / PR" box: the first pull-request URL in it is the PR.
  const links = parseLinks(v.links);
  if (!body.pr_url) {
    const pr = links.find((l) => PR_RE.test(l));
    if (pr) {
      body.pr_url = pr;
      links.splice(links.indexOf(pr), 1);
    }
  }
  if (links.length) body.links = links;
  if (v.priority === "high" || v.priority === "low") body.priority = v.priority;
  return body;
}

/** Local mirror of a decision, so the card leaves at once (the refetch
 * brings the truth): close → status closed with the outcome; snooze →
 * watching. Returns a new array. */
export function applyLocal(followups, id, change) {
  return (followups || []).map((f) => {
    if (!f || f.id !== id) return f;
    if (change.close) return Object.assign({}, f, { status: "closed", outcome: change.close, outcome_note: change.note || "", closed_at: change.at || f.closed_at || null });
    if (change.snooze) {
      return Object.assign({}, f, { status: "watching", needs_you_reason: "", schedule: Object.assign({}, f.schedule || {}, { next_at: num(change.next_at) }) });
    }
    if (change.checkNow) return Object.assign({}, f, { status: "checking", checking: { since: change.at || null, via: f.mode === "command" ? "command" : "", session: "" } });
    return f;
  });
}
