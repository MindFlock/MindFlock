/* MindFlock phone page — the session page and the work (T-092, SPEC §11).
 *
 * Three pieces of the 1.0 phone, each drawn here and nowhere else:
 *
 *   The session page   above the terminal: the full route line (SPEC §7.4:
 *                      28 px stops at a 96 px pitch, done green with a check,
 *                      the current one in its state colour with a soft ring,
 *                      names under each, no bird). The head gains the agent's
 *                      logo and the state icon. Never a Needs you card: the
 *                      agent's own terminal is where it is answered, and its
 *                      cards live in Needs you (the stack, Home). On a tab
 *                      without that terminal (Reader, Shell, Diff), one thin
 *                      line "Asking in Terminal" switches to it.
 *   "+"                the Dispatch bar's small + (and Home's): a sheet with
 *                      the box. Several lines are several sessions, "@name"
 *                      sends to that session, Save as an idea keeps it in Your
 *                      list, and Start with one task opens New session step by
 *                      step (mobile.js's sheet), as 0.24 did.
 *   Notices            a group at the end of Home: a session that moved to
 *                      another of your computers ("search-index moved to
 *                      mac-mini to free memory" · Bring back) and sessions
 *                      that continued on another account ("4 sessions
 *                      continued on Work · Personal back 3:40 pm").
 *
 * What a phone may press is what the server lets it (core/phone_gate.py): an
 * answer-only phone gets the card's answers the stack's face() allows for that
 * kind, the route line without its stop actions (it may not read
 * /api/flights, so the line is drawn from the session row), no "+" and no
 * Bring back. A Yes that sends work out of this computer is a tap on its
 * button here: nothing on this page sends an answer by a swipe or by voice.
 *
 * mobile.js mounts it (hooks below) and calls session() on every poll; it
 * needs mobile-home.js (icons, logos) and uses mobile-stack.js's pure rules
 * when the page has them. Text from agents, sessions and branches only ever
 * goes in as text (textContent, attributes), never as markup; the glyphs are
 * mobile-home.js's own constant markup. */
var MindFlockWork = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var PITCH = 96;            // the full line's pitch (SPEC §7.2)
  var DECISIONS_MS = 5000;   // the session's card, while its page is open
  var FLIGHT_MS = 15000;     // the route's stops, at least this often
  var MOVES_MS = 20000;      // the moves list, for Home's notices
  var STARTS_MS = 30000;     // the starts waiting to hear from another computer
  var NOTICE_S = 24 * 3600;  // a notice stays a day

  // guard:begin (scripts/phone_shared.py --write copies this from frontend/src/lib/deckHold.ts; do not edit)
  // A press in the first ANSWER_GUARD_MS after the question shown appeared,
  // or became another one, takes nothing; when it replaced a question not
  // answered here, the place says CHANGED_NOW (the desktop's lib/deckHold).
  // A face: {key, title, kind, want, loading}; a Showing: {face, id, at,
  // changed}. Re-reading the same question keeps its clock.
  var ANSWER_GUARD_MS = 500;
  var CHANGED_NOW = "This just changed. Read it, then answer.";
  var CHANGED_SIGN_MS = 1800;
  var GUARD_PROMPT_KINDS = ["permission", "choice", "question", "plan_prompt", "ask"];
  var NOTHING_SHOWN = { face: null, id: "", at: 0, changed: false };
  function guardNumbered(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") >= 0; }
  function guardOldKey(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") < 0; }
  function sameAsk(was, now, ids) {
    ids = ids || {};
    if (was.key === now.key) return true;
    if (!was.title || was.title !== now.title) return false;
    if (was.loading && GUARD_PROMPT_KINDS.indexOf(now.kind) >= 0) return true;
    if (ids.was && ids.was === ids.now) return true;
    if (was.kind !== now.kind) return false;
    if (guardNumbered(was.key) && guardNumbered(now.key)) return false;
    if (guardOldKey(was.key) !== guardOldKey(now.key) && !was.want) return false;
    return (was.want || "") === (now.want || "");
  }
  function nextShowing(prev, face, o) {
    o = o || {};
    if (!face) return prev.face ? NOTHING_SHOWN : prev;
    if (prev.face && sameAsk(prev.face, face, { was: prev.id, now: o.id })) return { face: face, id: o.id, at: prev.at, changed: prev.changed };
    var changed = !!prev.face && !(o.acted && o.acted(prev.face.key));
    return { face: face, id: o.id, at: o.now != null ? o.now : Date.now(), changed: changed };
  }
  function pressVerdict(s, now) {
    if (!s.face) return "settling";
    if ((now != null ? now : Date.now()) - s.at >= ANSWER_GUARD_MS) return "take";
    return s.changed ? "changed" : "settling";
  }
  // A card of GET /api/decisions as the guard knows it (the desktop's corner
  // card agrees): its id names the ask, so another question is another id;
  // a prompt not read yet (`unreadable`) that is read now is the same one.
  function guardCardFace(c) {
    if (!c) return null;
    return { key: String(c.id || ""), title: String((c.session && c.session.title) || ""), kind: String(c.kind || ""), want: String(c.headline || ""), loading: !!c.unreadable };
  }
  // A dialog read from the screen (GET /dialog, /keys) as the guard knows
  // it: the ask's number when the server gave one, else its id; its words.
  function guardDialogFace(title, d) {
    if (!d) return null;
    var n = d.seq;
    return { key: "ask:" + title + (n !== undefined && n !== null ? "#" + n : "@" + (d.id || "")), title: title, kind: "permission", want: [d.question || "", d.command || ""].join("\n") };
  }
  // guard:end
  var DEST_MS = 400;         // the "+" box asks where a task could go

  // ---- pure rules (tests/unit/test_mobile_work.py runs these in node) -------
  function str(v) { return v == null ? "" : String(v); }
  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }
  function clip(s, n) { s = str(s).replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + "\u2026" : s; }

  // The route stop glyphs the sprite has (frontend/src/icons/names.ts
  // "Route stops"); any other kind is stop-other.
  var STOP_GLYPHS = ["agent", "task", "session", "ship", "verify", "wait", "reviews", "checks", "command", "ticket",
    "notify", "add", "flown", "split", "join", "test", "sync", "checkpoint", "land", "budget", "review", "judge",
    "call", "listen", "someone", "preview", "loop", "screenshot"];
  function stopGlyph(kind) {
    kind = str(kind);
    if (kind === "you" || kind === "perch") return "stop-you";
    return STOP_GLYPHS.indexOf(kind) >= 0 ? "stop-" + kind : "stop-other";
  }

  function isLive(f) { var s = f && f.state; return s === "running" || s === "waiting_you" || s === "paused" || s === "halted"; }
  // A step's own state: its run record, else where the cursor is.
  function stepState(f, step, i) {
    var rec = f.step_states && step && f.step_states[step.id];
    if (rec && rec.state) return str(rec.state);
    var cur = num(f.cursor);
    if (i < cur) return "done";
    if (i === cur && isLive(f)) return f.state === "waiting_you" ? "waiting_you" : f.state === "paused" ? "pending" : "running";
    return "pending";
  }
  function parallelSpan(steps, i) {
    var pid = steps[i] && steps[i].parallel && steps[i].parallel.id;
    if (!pid) return [i, i + 1];
    var lo = i, hi = i + 1;
    while (lo > 0 && steps[lo - 1] && steps[lo - 1].parallel && steps[lo - 1].parallel.id === pid) lo--;
    while (hi < steps.length && steps[hi] && steps[hi].parallel && steps[hi].parallel.id === pid) hi++;
    return [lo, hi];
  }

  var TONE = { done: "done", current: "working", perched: "attn", paused: "attn", halted: "danger", failed: "danger",
    skipped: "skipped", pending: "future" };
  var CURRENT = { current: 1, perched: 1, paused: 1, halted: 1 };
  var WORD = { done: "Done", working: "Working" /*w:state.working*/, attn: "Needs you", danger: "Failed" /*w:state.failed*/, skipped: "Skipped", future: "To come" };
  var RANK = { danger: 5, attn: 4, working: 3 };

  function stopStatus(tone, paused, current, note) {
    if (tone === "attn") return paused ? "paused" : "needs you";
    if (tone === "danger" && current) return "failed";
    if (tone === "working") return clip(note, 24);
    if (tone === "skipped") return "skipped";
    return "";
  }
  // Several stops as one (a group, stops that run at once): the most pressing
  // tone, else done when every one flew, skipped when none was done.
  function foldTone(tones) {
    var best = "", k;
    for (k = 0; k < tones.length; k++) if (RANK[tones[k]] && (!best || RANK[tones[k]] > RANK[best])) best = tones[k];
    if (best) return best;
    var flown = tones.every(function (t) { return t === "done" || t === "skipped"; });
    if (!flown) return "future";
    return tones.some(function (t) { return t === "done"; }) ? "done" : "skipped";
  }

  // The line of a route that runs (or ran), from the flight record (GET
  // /api/flights/<id>): one stop per step, a group or stops that run at once
  // folded into one stop with a count, Loop stops drawn as a ↺ on the stop
  // they go back from (the desktop's lib/routeLine, for a phone).
  function lineOfFlight(f) {
    var steps = Array.isArray(f && f.steps) ? f.steps : [];
    var live = isLive(f), cur = num(f && f.cursor);
    var span = parallelSpan(steps, cur);
    var raw = [];
    steps.forEach(function (s, i) {
      if (!s) return;
      var st = stepState(f, s, i);
      var inSpan = span[1] - span[0] > 1 && i >= span[0] && i < span[1];
      var at = live && (i === cur || inSpan);
      var state = st === "done" ? "done" : st === "skipped" ? "skipped" : st === "failed" ? "failed" :
        st === "waiting_you" ? "perched" : st === "running" ? "current" : "pending";
      if (inSpan && state === "done") { /* a member through, its column still flying */ }
      else if (at && f.state === "halted") { if (!inSpan || st === "failed") state = "halted"; }
      else if (at && f.state === "paused") { if (state === "current" || state === "pending") state = "paused"; }
      var rec = (f.step_states && f.step_states[s.id]) || {};
      if (s.kind === "loop") {
        // Not a stop of its own: a ↺ on the stop before it.
        var prev = raw[raw.length - 1];
        if (prev) prev.loop = Math.max(1, num(rec.detail && rec.detail.runs));
        return;
      }
      var tone = TONE[state];
      var current = !!CURRENT[state];
      var note = str(rec.note);
      var reason = str(rec.detail && rec.detail.failed_reason) || (current && (state === "halted") ? str(f.reason) : "");
      raw.push({
        key: str(s.id) || "s" + i, stepId: str(s.id), index: i,
        title: str(s.title).trim() || str(s.kind),
        glyph: tone === "done" ? "check" : stopGlyph(s.kind),
        tone: tone, current: current, paused: state === "paused",
        word: state === "paused" ? "Paused" /*w:state.paused*/ : WORD[tone],
        status: stopStatus(tone, state === "paused", current, note),
        note: note, reason: reason, halt: !!s.halt,
        group: str((s.group && s.group.id) || (s.parallel && s.parallel.id)),
        groupName: str(s.group && (s.group.name || s.group.title)),
        kind: str(s.kind), count: 1, loop: 0,
      });
    });
    var stops = [];
    raw.forEach(function (r) {
      var last = stops[stops.length - 1];
      if (r.group && last && last.group === r.group) {
        last.members.push(r);
        last.count = last.members.length;
        last.tone = foldTone(last.members.map(function (m) { return m.tone; }));
        last.current = last.members.some(function (m) { return m.current; });
        var lead = last.members.filter(function (m) { return m.current; })[0] || last.members[0];
        last.stepId = lead.stepId;
        last.word = lead.current ? lead.word : WORD[last.tone];
        last.status = lead.current ? lead.status : "";
        last.note = lead.note; last.reason = lead.reason;
        last.glyph = last.tone === "done" ? "check" : stopGlyph(lead.kind);
        last.loop = Math.max(last.loop, r.loop);
        return;
      }
      var s = Object.assign({}, r, { members: [r] });
      if (r.groupName) s.title = r.groupName;
      stops.push(s);
    });
    stops.forEach(function (s) { delete s.members; });
    return {
      name: str(f && f.plan_name), source: "flight", state: str(f && f.state), stops: stops,
      current: indexOfCurrent(stops), steps: steps,
    };
  }
  function indexOfCurrent(stops) {
    for (var i = 0; i < stops.length; i++) if (stops[i].current) return i;
    return -1;
  }
  // The line from a session row's brief (its `flight`: no full record at
  // hand, as on a phone that may only answer): one stop per step, only the
  // current one named. lib/routeLine routeLineOfRow, for a phone.
  function lineOfRow(row) {
    row = row || {};
    var total = Math.max(0, Math.floor(num(row.total)));
    var cursor = Math.floor(num(row.cursor));
    var live = isLive(row);
    var step = row.step || {};
    var curTone = row.state === "halted" || step.state === "failed" ? "danger" : row.state === "waiting_you" || row.state === "paused" ? "attn" : "working";
    var stops = [];
    for (var i = 0; i < total; i++) {
      var at = live && i === cursor;
      var tone = row.state === "done" ? "done" : at ? curTone : i < cursor && row.state !== "ready" ? "done" : "future";
      stops.push({
        key: "row:" + i, stepId: at ? str(step.id) : "", index: i,
        title: at ? str(step.title) : "",
        glyph: tone === "done" ? "check" : at ? stopGlyph(step.kind) : "stop-other",
        tone: tone, current: at, paused: at && row.state === "paused",
        word: at && row.state === "paused" ? "Paused" /*w:state.paused*/ : WORD[tone],
        status: at ? stopStatus(curTone, row.state === "paused", true, step.note) : "",
        note: at ? str(step.note) : "", reason: at ? str(step.failed_reason || row.reason) : "",
        halt: false, kind: at ? str(step.kind) : "", count: 1, loop: 0,
      });
    }
    return { name: str(row.plan_name), source: "row", state: str(row.state), stops: stops, current: indexOfCurrent(stops), steps: null };
  }
  // "Step 2 of 5" while it runs; "5 stops" before; "Finished" / "Stopped".
  function stepWord(line) {
    var n = line.stops.length;
    if (line.current >= 0) return "Step " + (line.current + 1) + " of " + n;
    if (line.state === "done") return "Finished";
    if (line.state === "cancelled") return "Stopped";
    return n + (n === 1 ? " stop" : " stops");
  }
  // The sentence after the route's name: "Step 3 of 4 · Wait for green CI"
  // and, when a later stop waits on you, "then it asks you".
  function sentence(line) {
    var cur = line.stops[line.current];
    var lead = [stepWord(line), cur && cur.title || ""].filter(Boolean).join(" \u00b7 ");
    var next = "";
    if (cur && cur.tone !== "attn" && cur.tone !== "danger" && line.steps) {
      var later = line.steps.slice(num(cur.index) + 1);
      if (later.some(function (s) { return s && (s.kind === "you" || s.kind === "perch"); })) next = "then it asks you";
    }
    return { lead: lead, next: next };
  }
  // What a stop offers when tapped: the current or a failed one may run
  // again (failed) or be skipped; none on a phone that may only answer (the
  // route verbs are refused there), none on a stop a line drawn from the row
  // cannot name.
  function stopActions(stop, answerOnly) {
    if (answerOnly || !stop || !stop.stepId) return [];
    var out = [];
    if (stop.tone === "danger") out.push({ verb: "retry", label: "Run it again" /*w:run-again*/ });
    if (stop.current || stop.tone === "danger") out.push({ verb: "skip", label: "Skip this stop" /*w:skip*/ });
    return out;
  }

  // ---- the notices ------------------------------------------------------------
  // Why a session moved, as the line says it (SPEC §13.1, words table:
  // "moved to", never another verb).
  var MOVED_WHY = { memory: " to free memory", cpu: " to free CPU", short: " to free memory and CPU", you: "" };
  // The last part of a namespaced title "mac-mini::docs-search".
  function bare(title) { title = str(title); var k = title.indexOf("::"); return k >= 0 ? title.slice(k + 2) : title; }

  // Starts waiting to hear from another computer (GET /api/placement/unsettled):
  // a start sent to a computer that never answered whether it began it. The
  // same words as the computer's sidebar (frontend UnsettledStarts.tsx):
  // the server's own sentence, and what Start it here does, both ways.
  function startRows(items) {
    return (Array.isArray(items) ? items : []).filter(function (it) { return it && it.id; }).map(function (it) {
      var who = str(it.label).trim() || str(it.device).trim() || "the other computer";
      var name = str(it.name).trim() || bare(it.title) || str(it.task).trim() || "This start";
      var line = str(it.sentence).trim() || "Waiting to hear from " + who + " whether it started this";
      var both = it.state === "here"
        ? "Start it here tries it on this computer again."
        : "Start it here starts it on this computer now, and " + who + " is told to cancel it. If " + who +
          " had already started it, it runs on both computers: close the one you don\u2019t need.";
      var task = str(it.task).trim();
      return { id: str(it.id), name: name, computer: who, line: line, both: both, task: task === name ? "" : task,
        here: (it.actions || []).indexOf("here") >= 0 };
    });
  }
  function deviceOf(row) { var t = str(row && row.title); return str(row && row.device) || (t.indexOf("::") > 0 ? t.slice(0, t.indexOf("::")) : ""); }
  // One computer under two of its names ("ethans-mac-mini.local" and the
  // tailnet's "ethans-mac-mini"): the first label, in any case. here: the
  // names this computer answers to.
  function sameComputer(name, here) {
    var a = str(name).toLowerCase().split(".")[0];
    return !!a && [].concat(here || []).some(function (h) { return str(h).toLowerCase().split(".")[0] === a; });
  }
  // The finished move that put a remote row where it is (the desktop's
  // MoveToMenu moveOf): what Bring back undoes.
  function moveOf(row, moves) {
    var title = str(row && row.title), name = bare(title), dev = deviceOf(row);
    return (moves || []).filter(function (m) {
      return m && m.state === "done" && (m.namespaced === title || (m.device === dev && m.remote_title === name));
    })[0] || null;
  }
  // Home's move notices. o: { rows (GET /api/instances), moves (GET
  // /api/placement/moves, null when this phone may not read it), here (the
  // names this computer answers to, /api/remote/hello), now (seconds) } →
  // [{ key, kind: "move", title, text, move: id | "", busy }].
  //   - a session of yours that moved from this computer, still there: "<name>
  //     moved to <computer> to free memory", Bring back when there is a move
  //     to undo (and this phone may undo it);
  //   - a move under way: "<name>: Moving to <computer>…";
  //   - one that failed and rolled back: "Couldn't move <name> to <computer>:
  //     <why>. Still here."
  function moveNotices(o) {
    o = o || {};
    var rows = Array.isArray(o.rows) ? o.rows : [];
    var moves = Array.isArray(o.moves) ? o.moves : null;
    var now = num(o.now), here = [].concat(o.here || []);
    var out = [], seen = {};
    var local = {};
    rows.forEach(function (r) { if (r && !deviceOf(r)) local[str(r.title)] = true; });
    rows.forEach(function (r) {
      if (!r || !deviceOf(r) || !r.moved || typeof r.moved !== "object") return;
      var why = r.moved.reason;
      if (!Object.prototype.hasOwnProperty.call(MOVED_WHY, str(why))) return;
      var rec = moves ? moveOf(r, moves) : null;
      // Moved from THIS computer: a move of ours, or the row says so.
      if (!rec && !sameComputer(r.moved.from, here)) return;
      var at = num(r.moved.at) || num(rec && (rec.finished || rec.started));
      if (at && now && now - at > NOTICE_S) return;
      var name = str(r.display_title) || bare(r.title);
      var where = str(r.device_label) || deviceOf(r);
      seen[name + "@" + deviceOf(r)] = true;
      if (rec) seen["id:" + rec.id] = true;
      out.push({
        key: "move:" + str(r.title), kind: "move", title: str(r.title), at: at,
        text: name + " moved to " + where + MOVED_WHY[why],
        move: rec && rec.id ? str(rec.id) : "",
      });
    });
    (moves || []).forEach(function (m) {
      if (!m || seen["id:" + m.id]) return;
      var t = num(m.finished || m.started);
      if (now && t && now - t > NOTICE_S) return;
      var name = str(m.title), where = str(m.label || m.device);
      if (m.state === "running") {
        out.push({ key: "moving:" + name, kind: "move", title: name, at: t, text: name + ": Moving to " + where + "\u2026", move: "" });
      } else if (m.state === "rolled_back" && m.error && local[name]) {
        out.push({ key: "back:" + m.id, kind: "move", title: name, at: t,
          text: "Couldn\u2019t move " + name + " to " + where + ": " + str(m.error).replace(/\.$/, "") + ". Still here.", move: "" });
      } else if (m.state === "done" && !local[name] && !seen[name + "@" + m.device]) {
        // Its row is not listed (that computer is not connected now).
        var why = /cpu/i.test(str(m.reason)) ? MOVED_WHY.cpu : /memory/i.test(str(m.reason)) ? MOVED_WHY.memory : "";
        out.push({ key: "move:" + m.id, kind: "move", title: name, at: t, text: name + " moved to " + where + why, move: str(m.id) });
      }
    });
    return out.sort(function (a, b) { return b.at - a.at; });
  }
  // "3:40 pm" from epoch seconds, on this phone's clock.
  function clock(sec) {
    var d = new Date(num(sec) * 1000);
    var h = d.getHours(), m = d.getMinutes();
    return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " am" : " pm");
  }
  // Home's account notices from session.account_switched frames (the event
  // stream, docs/extensions.md): one per batch, "4 sessions continued on
  // Work · Personal back 3:40 pm". frames: [{session, data, ts}], name(title).
  function switchNotices(frames, name, now) {
    var by = {}, order = [];
    (frames || []).forEach(function (f) {
      var d = (f && f.data) || {};
      if (!f || !d.to) return;
      if (now && num(f.ts) && now - num(f.ts) > NOTICE_S) return;
      var key = str(d.batch) || str(d.to) + "@" + Math.floor(num(f.ts) / 60);
      if (!by[key]) { by[key] = { frames: [], d: d, ts: num(f.ts) }; order.push(key); }
      if (by[key].frames.indexOf(str(f.session)) < 0) by[key].frames.push(str(f.session));
      by[key].ts = Math.max(by[key].ts, num(f.ts));
    });
    return order.map(function (k) {
      var b = by[k], d = b.d, n = b.frames.length;
      var who = n === 1 ? (name ? name(b.frames[0]) : "") || bare(b.frames[0]) : n + " sessions";
      var text = who + " continued on " + (str(d.to_label) || str(d.to));
      if (num(d.reset_at) > 0) text += " \u00b7 " + (str(d.from_label) || str(d.from)) + " back " + clock(d.reset_at);
      return { key: "switch:" + k, kind: "switch", title: n === 1 ? b.frames[0] : "", at: b.ts, text: text, move: "" };
    }).sort(function (a, b) { return b.at - a.at; });
  }

  // ---- the "+" box --------------------------------------------------------------
  function taskLines(text) { return str(text).split("\n").map(function (l) { return l.trim(); }).filter(Boolean); }
  // "@api-auth make the tokens last 15 minutes" → { target, text }; null when
  // the box does not start with a name.
  function addressed(text) {
    var m = /^\s*@([^\s@]+)\s+([\s\S]*\S)\s*$/.exec(str(text));
    return m ? { target: m[1], text: m[2] } : null;
  }
  // What the box would do now: { kind: "send" | "many" | "one" | "", label,
  // idea }. Start's word and Save's word follow the text.
  function plan(text) {
    var t = str(text).trim();
    var lines = taskLines(t);
    var idea = lines.length > 1 ? "Add as " + lines.length + " ideas" : "Save as an idea";
    if (!t) return { kind: "", label: "Start", idea: idea, lines: 0 };
    var at = addressed(t);
    if (at) return { kind: "send", label: "Send to " + at.target, idea: idea, lines: lines.length, target: at.target, text: at.text };
    if (lines.length > 1) return { kind: "many", label: "Start " + lines.length + " sessions", idea: idea, lines: lines.length };
    return { kind: "one", label: "Start", idea: idea, lines: 1 };
  }

  // ---- state ---------------------------------------------------------------------
  var S = {
    hooks: {}, mounted: false, answerOnly: null, phoneRead: false, phoneWait: [], here: [], hereRead: false,
    title: "", inst: null, row: null, els: null,
    decisions: null, decAt: 0, decBusy: false, decTimer: null,
    flight: null, flightId: "", flightSig: "", flightAt: 0, flightBusy: false, flightOk: true,
    busy: "", say: null, noteFor: "", sheet: null,
    moves: null, movesAt: 0, movesBusy: false, movesOk: true, notes: {}, noteBusy: {},
    starts: null, startsAt: 0, startsBusy: false, startsOk: true, startOpen: "", startBusy: {}, startErr: {},
    frames: [], sock: null, sockBackoff: 2000, noticeSig: "",
    nw: null, dest: null, destSeq: 0, destTimer: null, nwBusy: false, fit: null, fitSeq: 0, noFits: false,
    // The answer guard (guard:begin above): the card shown and since when,
    // and the cards answered here (their leaving is no change under a thumb).
    shown: NOTHING_SHOWN, mine: {}, holdTimer: null,
  };
  function H() { return W && W.MindFlockHome; }
  function ST() { return W && W.MindFlockStack; }
  // The iPhone app's haptics (mobile-bridge.js); nothing without them.
  function buzz(kind) { var B = W && W.MindFlockBridge; if (B && typeof B.haptic === "function") B.haptic(kind); }
  function hook(name) { var f = S.hooks[name]; return typeof f === "function" ? f : function () {}; }
  function nameOf(title) { return hook("name")(title) || bare(title); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function icon(name, size, label) { var h = H(); return h && h.icon ? h.icon(name, size || 16, label) : el("span"); }
  function button(cls, label, onClick) {
    var b = el("button", cls, label);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }
  function call(method, url, body) {
    var init = { method: method, headers: {} };
    if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; });
    }, function () { return { status: 0, j: {} }; });
  }
  function enc(s) { return encodeURIComponent(str(s)); }

  // Whether this phone may only answer: its own row of the Paired phones list
  // says can_type false (as the stack reads it). Until it is known, nothing
  // that needs more than answering is drawn.
  function readPhone(then) {
    if (then) S.phoneWait.push(then);
    if (S.phoneRead) { if (S.answerOnly !== null) flushPhone(); return; }
    S.phoneRead = true;
    call("GET", "/api/mobile/phones").then(function (res) {
      var list = res.status === 200 && Array.isArray(res.j.phones) ? res.j.phones : [];
      var me = list.filter(function (p) { return p && p.this; })[0];
      // Unread (an error): treated as a phone that may only answer, so
      // nothing it may not press is drawn.
      S.answerOnly = res.status === 200 ? !!(me && me.can_type === false) : true;
      var app = document.getElementById("app");
      if (app) app.classList.toggle("wk-ro", S.answerOnly);
      if (res.status !== 200) S.phoneRead = false;
      flushPhone();
      paintSession(true);
      tick(true);
      changed();
    });
  }
  function flushPhone() {
    var w = S.phoneWait;
    S.phoneWait = [];
    w.forEach(function (f) { f(); });
  }
  function readHere() {
    if (S.hereRead) return;
    S.hereRead = true;
    call("GET", "/api/remote/hello").then(function (res) {
      S.here = [str(res.j && res.j.device), str(res.j && res.j.host)].filter(Boolean);
      changed();
    });
  }

  // ---- mount -----------------------------------------------------------------------
  // hooks (mobile.js):
  //   name(title)        the session's name as the page shows it
  //   open(title)        open a session's screen
  //   rows()             the session list (GET /api/instances), as last read
  //   stepByStep(text)   0.24's New session sheet, its box filled, reading it
  //   toast(text)        a passing line on Home
  function mount(hooks) {
    if (S.mounted || !W || !document.documentElement.classList.contains("v1")) return;
    S.mounted = true;
    S.hooks = hooks || {};
    var st = document.createElement("style");
    st.id = "wk-style";
    st.textContent = CSS;
    document.head.appendChild(st);
    buildSession();
    readPhone();
    readHere();
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { tick(true); socket(); } });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { if (S.nw && !S.nw.root.hidden) closeNew(); else closeSheet(); } });
    socket();
    tick(true);
  }

  // ---- the session page ------------------------------------------------------------
  function buildSession() {
    var app = document.getElementById("app");
    var term = document.getElementById("term-wrap");
    if (!app || !term) return;
    var box = el("section", "wk-session");
    box.id = "wk-session";
    box.hidden = true;
    box.setAttribute("aria-label", "This session's route");
    var card = el("div", "wk-cardbox");
    card.setAttribute("aria-live", "polite");
    var line = el("div", "wk-linebox");
    // "Asking in Terminal": the one line on a tab that does not show the
    // agent's terminal while it asks; a tap opens that tab.
    var asking = el("button", "wk-asking");
    asking.type = "button";
    asking.hidden = true;
    asking.addEventListener("click", function () {
      var t = agentTab();
      if (t) t.click();
    });
    box.appendChild(asking);
    box.appendChild(card);
    box.appendChild(line);
    app.insertBefore(box, term);
    // A tab switch repaints at once (mobile.js switchTab; the poll would
    // catch it a few seconds later).
    var tabs = document.getElementById("tabs");
    if (tabs) tabs.addEventListener("click", function () { setTimeout(function () { paintSession(); }, 0); });
    // The head: the agent's logo before the name; the state icon in the dot's place.
    var picker = document.getElementById("picker"), dot = document.getElementById("dot");
    var logo = el("span", "wk-logo");
    logo.setAttribute("aria-hidden", "true");
    if (picker && picker.parentNode) picker.parentNode.insertBefore(logo, picker);
    var state = el("span", "wk-state");
    if (dot && dot.parentNode) dot.parentNode.insertBefore(state, dot);
    var layer = el("div", "wk-layer");
    layer.hidden = true;
    layer.addEventListener("click", function () { closeSheet(); });
    var sheet = el("div", "wk-sheet");
    sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    app.appendChild(layer);
    app.appendChild(sheet);
    // A phone that may only answer: the gate refuses its typing, Stop, keys,
    // files and ship, so they go and one line says where they are.
    var composer = document.getElementById("composer");
    if (composer && composer.parentNode) {
      var ro = el("p", "wk-ro-line", "This phone can only answer. Type to this session on your computer.");
      composer.parentNode.insertBefore(ro, composer);
    }
    S.els = { box: box, asking: asking, card: card, line: line, logo: logo, state: state, layer: layer, sheet: sheet, logoKey: "", stateKey: "" };
  }

  // mobile.js, every poll and every screen change: the session on screen (its
  // row of /api/instances and its Home row {state, ...}), or null on Home.
  function session(inst, row) {
    if (!S.els) return;
    var was = S.title;
    S.inst = inst || null;
    S.row = row || null;
    S.title = inst ? str(inst.title) : "";
    if (S.title !== was) {
      S.shown = NOTHING_SHOWN;
      S.say = null; S.noteFor = ""; S.busy = ""; S.flight = null; S.flightId = ""; S.flightSig = "";
      closeSheet(true);
      if (S.els.line) S.els.line.removeAttribute("data-scrolled");
    }
    tick(S.title !== was);
    paintSession(S.title !== was);
  }

  // The reads, each at its pace: the card while a session is open, its
  // route's stops when they move, the moves for Home's notices.
  function tick(force) {
    if (!S.mounted || document.hidden) return;
    var now = Date.now();
    if (S.title && !S.decBusy && (force || now - S.decAt > DECISIONS_MS)) readDecisions(force);
    if (S.title) readFlight(force);
    // The moves list only for a phone that may do more than answer (the gate
    // refuses it the read, and its Bring back).
    if (!S.title && S.answerOnly === false && S.movesOk && !S.movesBusy && (force || now - S.movesAt > MOVES_MS)) readMoves();
    // Likewise the starts waiting to hear from another computer, and their Start it here.
    if (!S.title && S.answerOnly === false && S.startsOk && !S.startsBusy && (force || now - S.startsAt > STARTS_MS)) readStarts();
  }
  // The session's card from Home's one shared read (mobile-home.js share:
  // one read for the phone, backoff when it fails); without Home its own.
  function listened(body) {
    S.decAt = Date.now();
    if (!body || !Array.isArray(body.cards)) return;
    S.decisions = body;
    if (S.title) paintSession();
  }
  function readDecisions(force) {
    var h = H();
    if (h && h.share && h.listen) {
      h.listen(listened);
      S.decAt = Date.now();
      h.share(!!force);
      return;
    }
    S.decBusy = true;
    call("GET", "/api/decisions").then(function (res) {
      S.decBusy = false;
      S.decAt = Date.now();
      if (res.status !== 200 || !res.j || !Array.isArray(res.j.cards)) return;
      S.decisions = res.j;
      var h = H();
      if (h && h.take) h.take(res.j);
      paintSession();
    });
  }
  function readFlight(force) {
    var fl = S.inst && S.inst.flight;
    var id = fl && fl.id ? str(fl.id) : "";
    var sig = fl ? [id, fl.cursor, fl.state, fl.step && fl.step.id, fl.step && fl.step.state].join("|") : "";
    if (!id) { S.flight = null; S.flightId = ""; S.flightSig = ""; return; }
    // A phone that may only answer reads no /api/flights: the row's brief.
    if (S.answerOnly !== false || !S.flightOk || S.flightBusy) return;
    if (!force && id === S.flightId && sig === S.flightSig && Date.now() - S.flightAt < FLIGHT_MS) return;
    // A route of another computer's session lives there.
    if (str(S.title).indexOf("::") >= 0) return;
    S.flightBusy = true;
    call("GET", "/api/flights/" + enc(id)).then(function (res) {
      S.flightBusy = false;
      S.flightAt = Date.now();
      if (res.status === 403) { S.flightOk = false; return; }
      if (res.status !== 200 || !res.j.flight) return;
      if (!S.inst || !S.inst.flight || str(S.inst.flight.id) !== id) return;
      S.flight = res.j.flight;
      S.flightId = id;
      S.flightSig = sig;
      paintSession();
    });
  }

  function sessionCards() {
    var cards = S.decisions && Array.isArray(S.decisions.cards) ? S.decisions.cards : [];
    var st = ST(), t = S.title;
    return cards.filter(function (c) {
      if (st && st.sameSession) return st.sameSession(c, t);
      return c && c.session && str(c.session.title) === t;
    });
  }
  function face(card) {
    var st = ST();
    if (st && st.face) return st.face(card, !!S.answerOnly);
    // Without the stack's rules this page draws no answer at all.
    return { kind: str(card.kind), yes: null, no: null, rows: [], quiet: [], extras: [], hidden: [], computer: "", outward: false, careful: false, note: false };
  }

  // The tab that shows the agent's own terminal (mobile.html data-tab
  // "agent": "Terminal" on the 1.0 page, "Agent" on the classic one), and
  // whether it is the one on screen. No tab row: the terminal is.
  function agentTab() {
    return document.querySelector('#tabs .tab[data-tab="agent"]');
  }
  function onAgentTab() {
    var on = document.querySelector("#tabs .tab.active");
    return !on || on.getAttribute("data-tab") === "agent";
  }

  function paintSession(force) {
    if (!S.els) return;
    var box = S.els.box;
    if (!S.title) {
      var was = box.hidden;
      box.hidden = true;
      var a = document.getElementById("app");
      if (a) a.classList.remove("wk-card-on");
      if (!was) laidOut();
      return;
    }
    paintHead();
    var cards = sessionCards();
    S.shown = nextShowing(S.shown, guardCardFace(cards[0] || null), { id: cards[0] ? str(cards[0].id) : "", acted: function (k) { return !!S.mine[k]; } });
    holdCard();
    var fl = S.inst && S.inst.flight;
    var line = null;
    if (S.flight && S.flightId === str(fl && fl.id)) line = lineOfFlight(S.flight);
    else if (fl && fl.id && num(fl.total)) line = lineOfRow(fl);
    // Never a card here (the terminal answers it; Needs you has the card):
    // off the agent's terminal, one line says where it asks.
    var t = agentTab();
    var asks = cards.some(function (c) { return GUARD_PROMPT_KINDS.indexOf(str(c && c.kind)) >= 0; });
    var ask = asks && !onAgentTab() ? "Asking in " + (t ? str(t.textContent).trim() || "Terminal" : "Terminal") : "";
    var sig = JSON.stringify([S.title, ask, line]);
    if (!force && sig === box.getAttribute("data-sig")) return;
    box.setAttribute("data-sig", sig);
    S.els.card.textContent = "";
    S.els.asking.textContent = ask;
    S.els.asking.hidden = !ask;
    S.els.line.textContent = "";
    if (line && line.stops.length) S.els.line.appendChild(lineEl(line));
    box.hidden = !ask && !(line && line.stops.length);
    var app = document.getElementById("app");
    if (app) app.classList.remove("wk-card-on");
    if (line && line.current >= 0) scrollToCurrent(line);
    laidOut();
  }
  // The card sits above the terminal: drawn anew, it may take or give back
  // rows, and the terminal is fitted again (mobile.js fitSoon).
  function laidOut() {
    if (S.hooks && typeof S.hooks.layout === "function") S.hooks.layout();
  }

  function paintHead() {
    var inst = S.inst || {}, row = S.row || {};
    var agent = str(inst.provider || inst.program).split(/\s+/)[0].replace(/[^A-Za-z0-9._-]/g, "");
    var key = agent + "|" + S.title;
    if (S.els.logoKey !== key) {
      S.els.logoKey = key;
      S.els.logo.textContent = "";
      S.els.logo.appendChild(logoOf(agent, nameOf(S.title)));
    }
    var FL = W.MindFlockFlock;
    var sid = str(row.state);
    var skey = sid + "|" + str(row.detail);
    if (FL && sid && S.els.stateKey !== skey) {
      S.els.stateKey = skey;
      var word = FL.stateWord(sid);
      S.els.state.textContent = "";
      S.els.state.appendChild(icon(FL.stateIcon(sid), 18, word));
      S.els.state.title = word + (row.detail ? " \u00b7 " + row.detail : "");
    }
    document.documentElement.classList.toggle("wk-head", !!(FL && sid));
  }
  // The agent's own logo: its .svg, else its .png, else the grey monogram.
  function logoOf(agent, name) {
    var h = H();
    if (!h || !h.agentLogo) return el("span");
    if (!agent) return h.agentLogo("", name, 18);
    var img = document.createElement("img");
    img.className = "v1-logo";
    img.alt = "";
    img.width = img.height = 18;
    var tried = 0;
    img.addEventListener("error", function () {
      tried += 1;
      if (tried === 1) { img.src = "/agents/" + agent + ".png"; return; }
      if (img.parentNode) img.parentNode.replaceChild(h.agentLogo("", agent, 18), img);
    });
    img.src = "/agents/" + agent + ".svg";
    return img;
  }

  // ---- the card, above the line ---------------------------------------------------
  function cardEl(c, count) {
    var f = face(c);
    var card = el("article", "wk-card");
    card.setAttribute("data-card", str(c.id));
    card.setAttribute("data-kind", f.kind);
    var head = el("div", "wk-card-head");
    head.appendChild(icon(str(c.glyph) || "k-question", 16));
    head.appendChild(el("span", "wk-card-kind", c.age_text ? str(c.age_text) : ""));
    if (count > 1) head.appendChild(el("span", "wk-card-more", (count - 1) + " more after this"));
    card.appendChild(head);
    card.appendChild(el("p", "wk-hl", str(c.headline)));
    // A plan waiting for a go: the plan itself (mobile-stack.js planEl).
    var stp = ST();
    if (c.kind === "plan" && c.plan && stp && stp.planEl) card.appendChild(stp.planEl(c.plan, null, "v1s-plan wk-plan"));
    // Not when it says nothing the headline does not (a failed stop's reason).
    var st0 = ST();
    var look = st0 && st0.lookAtText ? st0.lookAtText(c) : str(c.look_at && c.look_at.text);
    if (look) card.appendChild(el("p", "wk-look", (st0 && st0.lookLabel ? st0.lookLabel(c) : "") + look));
    var st = ST();
    var chk = st && st.checksLine ? st.checksLine(c.review) : null;
    if (chk) card.appendChild(el("p", "wk-look" + (chk.bad ? " wk-bad" : ""), chk.text));
    var quiet = f.quiet.concat(f.extras.filter(function (x) { return x.op !== "open"; }));
    if (quiet.length) {
      var q = el("div", "wk-quiet");
      quiet.forEach(function (x) {
        var b = button("wk-qbtn", str(x.label), function () { press(c, x.op, str(x.label)); });
        b.disabled = !!S.busy;
        if (x.outward) b.setAttribute("aria-description", "Sends work out of this computer");
        q.appendChild(b);
      });
      card.appendChild(q);
    }
    if (f.computer) card.appendChild(el("p", "wk-computer", f.computer));
    if (f.rows.length) {
      var rows = el("div", "wk-rows");
      f.rows.forEach(function (o, i) {
        var b = button("wk-btn" + (i === 0 ? " wk-yes" : ""), str(o.label), function () { press(c, o.op, str(o.label)); });
        b.disabled = !!S.busy;
        rows.appendChild(b);
      });
      card.appendChild(rows);
    } else if (f.yes || f.no) {
      var two = el("div", "wk-two");
      if (f.no) {
        var no = button("wk-btn wk-no", "", function () {
          if (f.note && !S.answerOnly) { S.noteFor = S.noteFor === c.id ? "" : str(c.id); paintSession(true); focusNote(); }
          else press(c, f.no.op, str(f.no.label));
        });
        no.appendChild(el("b", "", str(f.no.label)));
        if (f.no.effect) no.appendChild(el("span", "wk-eff", str(f.no.effect)));
        no.disabled = !!S.busy;
        no.setAttribute("aria-expanded", S.noteFor === c.id ? "true" : "false");
        two.appendChild(no);
      }
      if (f.yes) {
        // A tap, never a swipe: an outward Yes (push, PR, merge, a message
        // elsewhere) is sent only by this button; with a failed check it is
        // the amber outline, not filled.
        var yes = button("wk-btn wk-yes" + (f.careful ? " wk-careful" : "") + (f.outward ? " wk-out" : ""), "", function () { press(c, f.yes.op, str(f.yes.label)); });
        yes.appendChild(el("b", "", str(f.yes.label)));
        if (f.yes.effect) yes.appendChild(el("span", "wk-eff", str(f.yes.effect)));
        if (f.outward) yes.setAttribute("aria-description", "Sends work out of this computer");
        yes.disabled = !!S.busy;
        two.appendChild(yes);
      }
      if (two.childNodes.length === 1) two.classList.add("wk-one");
      card.appendChild(two);
    }
    if (S.noteFor === c.id && f.no) card.appendChild(noteEl(c, f));
    if (S.say && S.say.id === c.id && S.say.text) {
      var say = el("p", "wk-say", S.say.text);
      say.setAttribute("role", "status");
      card.appendChild(say);
    }
    return card;
  }
  // The No's note, in place (SPEC §6.3: a No that sends work back carries a
  // note): the server's question, "Also sent:" chips, Send off until there
  // are words.
  function noteEl(c, f) {
    var st = ST();
    var box = el("div", "wk-note");
    var ask = el("label", "wk-note-ask", st && st.noteAsk ? st.noteAsk(c) : "Say why");
    ask.setAttribute("for", "wk-note-" + str(c.id).replace(/[^A-Za-z0-9_-]/g, ""));
    box.appendChild(ask);
    var ta = el("textarea", "");
    ta.id = ask.getAttribute("for");
    ta.rows = 2;
    ta.placeholder = "A few words are enough";
    ta.setAttribute("enterkeyhint", "send");
    box.appendChild(ta);
    var also = st && st.alsoSent ? st.alsoSent(c) : [];
    if (also.length) {
      var as = el("div", "wk-also");
      as.appendChild(el("span", "", "Also sent:"));
      also.forEach(function (t) { as.appendChild(el("span", "wk-chip", t)); });
      box.appendChild(as);
    }
    var row = el("div", "wk-note-row");
    row.appendChild(button("wk-qbtn", "Cancel", function () { S.noteFor = ""; paintSession(true); }));
    var send = button("wk-send", "Send", go);
    send.disabled = true;
    function go() { var t = ta.value.trim(); if (t) press(c, f.no.op, str(f.no.label), t); }
    ta.addEventListener("input", function () { send.disabled = !ta.value.trim() || !!S.busy; });
    ta.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); go(); } });
    row.appendChild(send);
    box.appendChild(row);
    return box;
  }
  function focusNote() {
    var ta = S.els && S.els.card.querySelector(".wk-note textarea");
    if (ta) { try { ta.focus({ preventScroll: false }); } catch (e) { ta.focus(); } }
  }
  // The card's buttons dim for the guard's half second after it appeared
  // or became another question (the desktop's [data-not-yet]).
  function holdCard() {
    var b = S.els && S.els.card;
    if (!b) return;
    var left = S.shown.face ? ANSWER_GUARD_MS - (Date.now() - S.shown.at) : 0;
    clearTimeout(S.holdTimer);
    if (left <= 0) { b.removeAttribute("data-not-yet"); return; }
    b.setAttribute("data-not-yet", "");
    S.holdTimer = setTimeout(function () { b.removeAttribute("data-not-yet"); }, left);
  }
  // Whether a press on `c` lands inside the guard: nothing is sent, and when
  // `c` replaced a card not answered here it says CHANGED_NOW for
  // CHANGED_SIGN_MS. A press for a card that is not the one shown, likewise.
  function guardRefuses(c) {
    var v = S.shown.face && S.shown.id === str(c.id) ? pressVerdict(S.shown) : "changed";
    if (v === "take") return false;
    if (v === "changed") {
      buzz("warning");
      var said = { id: c.id, text: CHANGED_NOW };
      S.say = said;
      setTimeout(function () { if (S.say === said) { S.say = null; paintSession(true); } }, CHANGED_SIGN_MS);
    }
    paintSession(true);
    return true;
  }
  // One of the card's ops: POST /api/decisions/<id>/<op> {note?}. Nothing is
  // queued: with no answer from the computer nothing was sent, and it says so.
  function press(c, op, label, note) {
    if (!c || S.busy) return;
    op = str(op);
    if (op === "open") return;
    // Words the person wrote (a No's reason) took longer than the guard.
    if (!note && guardRefuses(c)) return;
    S.busy = str(c.id);
    S.say = null;
    paintSession(true);
    call("POST", "/api/decisions/" + enc(c.id) + "/" + enc(op), note ? { note: note } : {}).then(function (res) {
      S.busy = "";
      var j = res.j;
      var st = ST();
      var word = st && st.word ? st.word(label) : label;
      if (res.status >= 200 && res.status < 300 && j.ok !== false) {
        var yf = face(c);
        buzz(yf.yes && yf.yes.op === op ? "success" : "tap");
        S.mine[str(c.id)] = true;
        S.noteFor = "";
        if (j.open && str(j.open) !== S.title) { hook("open")(str(j.open)); return; }
        // The card leaves this page; what came of it stays as a line until
        // the next card or the next read.
        if (S.decisions) S.decisions = Object.assign({}, S.decisions, { cards: S.decisions.cards.filter(function (x) { return x.id !== c.id; }) });
        S.say = null;
        hook("status")(word + (j.said || j.effect ? " \u2014 " + str(j.said || j.effect) : ""));
        paintSession(true);
        readDecisions();
        return;
      }
      if (res.status === 400 && j.code === "note_required") { S.noteFor = str(c.id); S.say = { id: c.id, text: str(j.error) }; paintSession(true); focusNote(); return; }
      if (res.status === 404 && j.code === "gone") { S.say = null; readDecisions(); return; }
      if (res.status === 403 && j.code === "answer_only") { S.answerOnly = true; S.noteFor = ""; }
      buzz("warning");
      S.say = { id: c.id, text: res.status === 0 ? "Couldn\u2019t reach your computer. Nothing was sent." : (str(j.error) || "That did not go through.") };
      paintSession(true);
    });
  }

  // ---- the full route line ----------------------------------------------------------
  function lineEl(line) {
    var w = el("div", "wk-line");
    var s = sentence(line);
    var head = el("div", "wk-line-head");
    head.appendChild(el("b", "wk-route", line.name || "Route" /*w:route*/));
    head.appendChild(el("span", "wk-sep"));
    head.appendChild(el("span", "wk-words", s.lead));
    if (s.next) head.appendChild(el("span", "wk-next", "\u2014 " + s.next));
    w.appendChild(head);
    var scroll = el("div", "wk-scroll");
    var track = el("ol", "wk-track");
    track.style.width = line.stops.length * PITCH + "px";
    track.setAttribute("aria-label", [line.name, s.lead].filter(Boolean).join(" \u00b7 "));
    var rail = el("div", "wk-rail");
    rail.setAttribute("aria-hidden", "true");
    rail.style.width = Math.max(0, line.stops.length - 1) * PITCH + "px";
    for (var k = 0; k + 1 < line.stops.length; k++) {
      var link = el("i", "wk-link" + (line.stops[k + 1].tone === "done" || (line.stops[k].tone === "done" && line.stops[k + 1].current) ? " wk-link-done" : ""));
      link.style.left = k * PITCH + "px";
      rail.appendChild(link);
    }
    track.appendChild(rail);
    line.stops.forEach(function (st, i) {
      var li = el("li", "wk-stop wk-t-" + st.tone + (st.current ? " wk-cur" : ""));
      var hit = button("wk-hit", "", function () { stopSheet(line, st); });
      hit.setAttribute("aria-label", (st.title || "Stop " + (i + 1)) + ": " + st.word.toLowerCase() + (st.status && st.status !== st.word.toLowerCase() ? ", " + st.status : ""));
      if (st.current) hit.setAttribute("aria-current", "step");
      var disc = el("span", "wk-disc");
      disc.appendChild(icon(st.glyph, 15));
      hit.appendChild(disc);
      if (st.halt) { var hb = el("span", "wk-badge wk-badge-halt", "\u2016"); hb.title = "Pauses before this stop"; hit.appendChild(hb); }
      if (st.count > 1) hit.appendChild(el("span", "wk-badge wk-badge-n", "\u00d7" + st.count));
      else if (st.loop) hit.appendChild(el("span", "wk-badge wk-badge-n", "\u21ba" + (st.loop > 1 ? " \u00d7" + st.loop : "")));
      hit.appendChild(el("span", "wk-name", st.title || ""));
      if (st.status) hit.appendChild(el("span", "wk-status", st.status));
      li.appendChild(hit);
      track.appendChild(li);
    });
    scroll.appendChild(track);
    w.appendChild(scroll);
    return w;
  }
  // The current stop in view: once per session, and again when it moved out.
  function scrollToCurrent(line) {
    var sc = S.els.line.querySelector(".wk-scroll");
    if (!sc) return;
    var x = line.current * PITCH;
    var key = S.title + ":" + line.current;
    var view = sc.clientWidth || 0;
    if (S.els.line.getAttribute("data-scrolled") === key && x >= sc.scrollLeft && x + PITCH <= sc.scrollLeft + view) return;
    S.els.line.setAttribute("data-scrolled", key);
    sc.scrollLeft = Math.max(0, x - Math.max(0, (view - PITCH) / 2));
  }
  // A stop's sheet: its details, and for the current or a failed stop Run it
  // again · Skip this stop (POST /api/instances/<title>/route/<verb>, the
  // step as the guard), when this phone may.
  function stopSheet(line, st) {
    var sh = openSheet("stop");
    var head = el("div", "wk-sh-head");
    var disc = el("span", "wk-disc wk-t-" + st.tone);
    disc.appendChild(icon(st.glyph, 15));
    head.appendChild(disc);
    head.appendChild(el("b", "wk-sh-title", st.title || stepWord(line)));
    sh.appendChild(head);
    sh.appendChild(el("p", "wk-sh-word", [st.word, st.status && st.status !== st.word.toLowerCase() ? st.status : ""].filter(Boolean).join(" \u00b7 ")));
    [st.reason, st.note && st.note !== st.reason ? st.note : ""].forEach(function (t) { if (t) sh.appendChild(el("p", "wk-sh-text", t)); });
    if (st.count > 1) sh.appendChild(el("p", "wk-sh-text", st.count + " stops in one"));
    if (line.source === "row" && !st.title) sh.appendChild(el("p", "wk-sh-text", "Its name and details are on your computer."));
    var acts = stopActions(st, S.answerOnly !== false);
    var err = el("p", "wk-err");
    err.setAttribute("role", "alert");
    var row = el("div", "wk-sh-row");
    row.appendChild(button("wk-qbtn", "Close", function () { closeSheet(); }));
    acts.forEach(function (a, k) {
      var b = button(k === 0 ? "wk-send" : "wk-qbtn", a.label, function () {
        var title = S.title;
        row.querySelectorAll("button").forEach(function (x) { x.disabled = true; });
        call("POST", "/api/instances/" + enc(title) + "/route/" + a.verb, { step: st.stepId }).then(function (res) {
          if (res.status === 200 && res.j.ok !== false) {
            closeSheet();
            hook("status")(a.label + " \u2014 " + (st.title || "the stop"));
            if (S.inst && res.j.flight) S.inst = Object.assign({}, S.inst, { flight: res.j.flight });
            S.flightSig = "";
            tick(true);
            return;
          }
          row.querySelectorAll("button").forEach(function (x) { x.disabled = false; });
          err.textContent = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing was sent." : str(res.j.error) || "That did not go through.";
        });
      });
      row.appendChild(b);
    });
    sh.appendChild(err);
    sh.appendChild(row);
  }
  function openSheet(kind) {
    var sh = S.els.sheet;
    sh.textContent = "";
    sh.setAttribute("data-kind", kind);
    sh.setAttribute("aria-label", kind === "stop" ? "Route stop" : "Details");
    sh.hidden = false;
    S.els.layer.hidden = false;
    S.sheet = kind;
    return sh;
  }
  function closeSheet() {
    if (!S.els) return;
    S.els.sheet.hidden = true;
    S.els.layer.hidden = true;
    S.sheet = null;
  }

  // ---- Home's notices --------------------------------------------------------------
  function readMoves() {
    S.movesBusy = true;
    call("GET", "/api/placement/moves").then(function (res) {
      S.movesBusy = false;
      S.movesAt = Date.now();
      // Refused (a phone that may only answer, a guest link): no Bring back,
      // and the notices come from the rows alone.
      if (res.status === 401 || res.status === 403) { S.movesOk = false; S.moves = null; return; }
      if (res.status !== 200 || !Array.isArray(res.j.moves)) return;
      S.moves = res.j.moves;
      changed();
    });
  }
  function noticeList() {
    var rows = hook("rows")() || [];
    var now = Date.now() / 1000;
    var moves = moveNotices({ rows: rows, moves: S.movesOk ? S.moves : null, here: S.here, now: now });
    if (S.answerOnly !== false) moves.forEach(function (n) { n.move = ""; });
    return moves.concat(switchNotices(S.frames, nameOf, now)).sort(function (a, b) { return b.at - a.at; });
  }
  // mobile-home.js asks, as it paints Home: the Notices group, or null.
  function noticesSig() {
    return JSON.stringify([noticeList().map(function (n) { return [n.key, n.text, n.move]; }), S.notes, S.noteBusy]);
  }
  function notices() {
    var list = noticeList();
    if (!list.length) return null;
    var sec = el("section", "v1-group wk-notices");
    sec.setAttribute("aria-label", "Notices");
    sec.appendChild(el("h2", "v1-group-head", "Notices"));
    list.forEach(function (n) {
      var r = el("div", "wk-notice");
      r.setAttribute("data-key", n.key);
      r.appendChild(icon(n.kind === "move" ? "k-move" : "k-account", 16));
      var body = el("div", "wk-notice-body");
      body.appendChild(el("span", "wk-notice-text", n.text));
      if (S.notes[n.key]) body.appendChild(el("span", "wk-notice-err", S.notes[n.key]));
      r.appendChild(body);
      if (n.move) {
        var b = button("wk-qbtn", S.noteBusy[n.key] ? "Moving\u2026" : "Bring back" /*w:bring-back*/, function () { bringBack(n); });
        b.disabled = !!S.noteBusy[n.key];
        r.appendChild(b);
      }
      sec.appendChild(r);
    });
    return sec;
  }
  // Bring back: the server undoes the move (it waits for the session's turn
  // there, checks the tree, rolls back on failure). No question first.
  function bringBack(n) {
    if (S.noteBusy[n.key]) return;
    S.noteBusy[n.key] = true;
    delete S.notes[n.key];
    changed();
    call("POST", "/api/placement/moves/" + enc(n.move) + "/undo", {}).then(function (res) {
      delete S.noteBusy[n.key];
      if (res.status === 200 && res.j.ok) {
        hook("toast")(bare(n.title) + " is back on this computer");
        S.moves = (S.moves || []).filter(function (m) { return m.id !== n.move; });
      } else {
        var why = str(res.j.error);
        S.notes[n.key] = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing moved." :
          /^could(n\u2019t|n't| not)\b/i.test(why) ? why.charAt(0).toUpperCase() + why.slice(1) :
          "Couldn\u2019t bring it back: " + (why || "that computer said no");
      }
      changed();
      readMoves();
    });
  }
  // ---- Home's starts waiting to hear from another computer -------------------------
  function readStarts() {
    S.startsBusy = true;
    call("GET", "/api/placement/unsettled").then(function (res) {
      S.startsBusy = false;
      S.startsAt = Date.now();
      if (res.status === 401 || res.status === 403) { S.startsOk = false; S.starts = null; changed(); return; }
      if (res.status !== 200 || !Array.isArray(res.j.items)) return;
      S.starts = res.j.items;
      changed();
    });
  }
  function startList() { return S.startsOk && S.answerOnly === false ? startRows(S.starts) : []; }
  function startsSig() {
    return JSON.stringify([startList(), S.startOpen, S.startBusy, S.startErr]);
  }
  // mobile-home.js asks, as it paints Home: one row per start, for its
  // Waiting to start group. A tap opens what Start it here does under it.
  function starts() {
    return startList().map(function (r) {
      var box = el("div", "wk-start");
      box.setAttribute("data-unsettled", r.id);
      var open = S.startOpen === r.id;
      var b = el("div", "v1-row wk-start-row");
      b.setAttribute("role", "button");
      b.setAttribute("tabindex", "0");
      b.setAttribute("aria-expanded", open ? "true" : "false");
      b.setAttribute("aria-label", r.name + ": " + r.line);
      var st = el("span", "v1-st");
      st.appendChild(icon("st-waiting", 18));
      b.appendChild(st);
      b.appendChild(el("span", "v1-name", r.name));
      b.appendChild(el("span", "v1-dots"));
      b.appendChild(el("span", "v1-line", r.line));
      var flip = function () { S.startOpen = open ? "" : r.id; changed(); };
      b.addEventListener("click", flip);
      b.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); }
      });
      box.appendChild(b);
      if (open) {
        var more = el("div", "wk-start-more");
        if (r.task) more.appendChild(el("p", "wk-start-task", r.task));
        more.appendChild(el("p", "wk-start-both", r.both));
        if (S.startErr[r.id]) more.appendChild(el("p", "wk-notice-err", S.startErr[r.id]));
        if (r.here) {
          var go = button("wk-qbtn", S.startBusy[r.id] ? "Starting\u2026" : "Start it here", function () { startHere(r); });
          go.disabled = !!S.startBusy[r.id];
          more.appendChild(go);
        }
        box.appendChild(more);
      }
      return box;
    });
  }
  // Start it here: the server starts it on this computer and tells the other
  // to cancel; the new session comes in with the next session list.
  function startHere(r) {
    if (S.startBusy[r.id]) return;
    S.startBusy[r.id] = true;
    delete S.startErr[r.id];
    changed();
    call("POST", "/api/placement/unsettled/" + enc(r.id) + "/here", {}).then(function (res) {
      delete S.startBusy[r.id];
      if (res.status >= 200 && res.status < 300) {
        S.starts = (S.starts || []).filter(function (it) { return str(it.id) !== r.id; });
        if (S.startOpen === r.id) S.startOpen = "";
      } else {
        var why = str(res.j.error);
        S.startErr[r.id] = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing started." :
          "Couldn\u2019t start it here: " + (why || "your computer said no");
      }
      changed();
      readStarts();
    });
  }
  function changed() {
    var sig = noticesSig() + startsSig();
    if (sig === S.noticeSig) return;
    S.noticeSig = sig;
    var h = H();
    if (h && h.redraw && !S.title) h.redraw();
  }
  // session.account_switched frames (and placement.moved, which reads the
  // moves again) from the event stream, while the page is up.
  function socket() {
    if (!W || !W.WebSocket || S.sock || document.hidden) return;
    var url = (location.protocol === "https:" ? "wss" : "ws") + "://" + location.host + "/api/events";
    var sock;
    try { sock = new WebSocket(url); } catch (e) { return; }
    S.sock = sock;
    sock.onopen = function () { S.sockBackoff = 2000; };
    sock.onmessage = function (ev) {
      var f;
      try { f = JSON.parse(ev.data); } catch (e) { return; }
      if (!f || typeof f !== "object") return;
      if (f.event === "session.account_switched") {
        S.frames.push({ session: str(f.session), data: f.data || {}, ts: num(f.ts) || Date.now() / 1000 });
        if (S.frames.length > 50) S.frames = S.frames.slice(-50);
        changed();
      } else if (f.event === "placement.moved" && S.movesOk) readMoves();
    };
    sock.onclose = function () {
      S.sock = null;
      if (document.hidden) return;
      setTimeout(socket, S.sockBackoff);
      S.sockBackoff = Math.min(60000, S.sockBackoff * 2);
    };
  }

  // ---- "+": the box ------------------------------------------------------------------
  function openNew() {
    if (!S.mounted) return;
    readPhone(function () {
      // A phone that may only answer cannot start work or keep an idea.
      if (S.answerOnly !== false) { hook("toast")("This phone can only answer. Start new work on your computer."); return; }
      if (!S.nw) buildNew();
      var n = S.nw;
      n.root.hidden = false;
      n.layer.hidden = false;
      n.err.textContent = "";
      n.anyway.hidden = true;
      paintNew();
      setTimeout(function () { try { n.field.focus({ preventScroll: true }); } catch (e) { n.field.focus(); } }, 30);
    });
  }
  function closeNew() {
    if (!S.nw) return;
    S.nw.root.hidden = true;
    S.nw.layer.hidden = true;
  }
  function buildNew() {
    var app = document.getElementById("app");
    var layer = el("div", "wk-layer wk-layer-new");
    layer.hidden = true;
    layer.addEventListener("click", function () { if (!S.nwBusy) closeNew(); });
    var root = el("div", "wk-sheet wk-new");
    root.id = "wk-new";
    root.hidden = true;
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-label", "New session");
    root.appendChild(el("div", "wk-grab"));
    root.appendChild(el("b", "wk-sh-title", "New session"));
    root.appendChild(el("p", "wk-sh-sub", "Say it the way you\u2019d say it to a colleague. Several lines start several sessions; @name sends it to that session."));
    var field = el("textarea", "wk-field");
    field.rows = 4;
    field.maxLength = 4000;
    field.placeholder = "e.g. show the plan name on the billing page";
    field.setAttribute("aria-label", "What should the agent do?");
    field.addEventListener("input", function () { paintNew(); askWhere(); });
    root.appendChild(field);
    var hint = el("div", "wk-hint");
    root.appendChild(hint);
    var err = el("p", "wk-err");
    err.setAttribute("role", "alert");
    root.appendChild(err);
    var anyway = button("wk-qbtn wk-anyway", "Start anyway", function () { start(true); });
    anyway.hidden = true;
    root.appendChild(anyway);
    var row = el("div", "wk-sh-row");
    var idea = button("wk-qbtn wk-idea", "", saveIdea);
    var start1 = button("wk-send wk-start", "", function () { start(false); });
    row.appendChild(idea);
    row.appendChild(el("span", "wk-grow"));
    row.appendChild(start1);
    root.appendChild(row);
    var rule = el("p", "wk-rule");
    root.appendChild(rule);
    app.appendChild(layer);
    app.appendChild(root);
    S.nw = { root: root, layer: layer, field: field, hint: hint, err: err, anyway: anyway, idea: idea, start: start1, rule: rule };
    if (W.visualViewport) W.visualViewport.addEventListener("resize", liftNew);
  }
  // Over the keyboard: the sheet sits on what is left of the screen.
  function liftNew() {
    if (!S.nw || S.nw.root.hidden || !W.visualViewport) return;
    var vv = W.visualViewport;
    S.nw.root.style.bottom = Math.max(0, W.innerHeight - vv.height - vv.offsetTop) + "px";
  }
  function paintNew() {
    var n = S.nw;
    if (!n) return;
    var p = plan(n.field.value);
    n.idea.textContent = "";
    n.idea.appendChild(icon("idea", 14));
    n.idea.appendChild(document.createTextNode(" " + p.idea));
    n.start.textContent = "";
    n.start.appendChild(icon(p.kind === "send" ? "send" : "plus", 14));
    n.start.appendChild(document.createTextNode(" " + p.label));
    n.idea.disabled = n.start.disabled = !p.kind || S.nwBusy;
    var ruleWords = S.dest && S.dest.idea && S.dest.idea.rule ? str(S.dest.idea.rule) : "Kept in Your list until you start it";
    n.idea.title = ruleWords;
    n.rule.textContent = p.kind ? p.idea + ": " + ruleWords.charAt(0).toLowerCase() + ruleWords.slice(1) : "";
    // A session already on this (wave 1.36, POST /api/router/fits): "api-auth
    // is on this: you asked about the CSV header there 20 min ago" with
    // Continue there (Reopen for a closed one). Start stays as it is.
    n.hint.textContent = "";
    var f = p.kind === "one" ? fitFor(n.field.value.trim()) : null;
    if (f) {
      var why = f.why ? f.why.charAt(0).toLowerCase() + f.why.slice(1) : "";
      n.hint.appendChild(el("span", "wk-hint-text", f.name + " is on this" + (f.computer ? ", on " + f.computer : "") + (why ? ": " + why : "")));
      n.hint.appendChild(button("wk-qbtn wk-continue", f.state === "closed" ? "Reopen" : "Continue there", function () { continueThere(f); }));
    }
  }
  // The session the box's words continue, when sure: /fits' answer, or (a
  // computer without /fits) /api/work/destinations' confident match.
  function fitFor(text) {
    if (!text) return null;
    if (S.fit && S.fit.text === text) {
      var top = S.fit.fits[0];
      return top && top.title && top.sure === "yes" ? {
        title: str(top.title), name: str(top.name) || nameOf(top.title), computer: str(top.computer),
        state: str(top.state), why: str(top.why)
      } : null;
    }
    var m = S.noFits && S.dest && S.dest.text === text && S.dest.match;
    return m && m.title && m.confidence === "high" ? { title: str(m.title), name: nameOf(m.title), computer: "", state: "", why: "" } : null;
  }
  function askFits(t) {
    if (S.noFits) return;
    var mine = ++S.fitSeq;
    call("POST", "/api/router/fits", { text: t, want: "new" }).then(function (res) {
      if (mine !== S.fitSeq) return;
      if (res.status === 404 || res.status === 405) { S.noFits = true; paintNew(); return; }
      if (res.status !== 200) return;
      S.fit = { text: t, fits: (res.j && res.j.fits) || [] };
      paintNew();
    });
  }
  // Continue there: the words go to that session (woken if asleep, queued if
  // busy, reopened if closed) instead of a new one.
  function continueThere(f) {
    var n = S.nw, text = n.field.value.trim();
    if (!text || S.nwBusy) return;
    busyNew(true);
    n.err.textContent = "";
    var req = f.state === "closed"
      ? call("POST", "/api/instances/" + encodeURIComponent(f.title) + "/revive-send", { text: text })
      : call("POST", "/api/router/send", { text: text, target: f.title, how: "continue", reason: f.why.slice(0, 200) });
    req.then(function (res) {
      busyNew(false);
      if (res.status >= 200 && res.status < 300 && res.j.ok !== false) {
        n.field.value = "";
        closeNew();
        hook("toast")((f.state === "closed" ? "Reopened " : "Sent to ") + f.name + (f.computer ? " on " + f.computer : ""));
        return;
      }
      n.err.textContent = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing was sent." : "Couldn\u2019t send it: " + (str(res.j.error) || "the computer said no");
    });
  }
  // Where the task could go (POST /api/work/destinations, the desktop New's
  // read): the match for the hint line and the Ideas rule. Nothing is sent.
  function askWhere() {
    clearTimeout(S.destTimer);
    var t = S.nw ? S.nw.field.value.trim() : "";
    if (!t || addressed(t) || taskLines(t).length > 1) return;
    S.destTimer = setTimeout(function () {
      askFits(t);
      var mine = ++S.destSeq;
      call("POST", "/api/work/destinations", { text: t, place: "new" }).then(function (res) {
        if (mine !== S.destSeq || res.status !== 200) return;
        S.dest = Object.assign({}, res.j, { text: t });
        paintNew();
      });
    }, DEST_MS);
  }
  function busyNew(on) { S.nwBusy = on; paintNew(); }
  function saveIdea() {
    var n = S.nw, text = n.field.value.trim();
    if (!text || S.nwBusy) return;
    var lines = taskLines(text);
    busyNew(true);
    call("POST", "/api/ideas", lines.length > 1 ? { texts: lines } : { text: text }).then(function (res) {
      busyNew(false);
      if (res.status === 201 || res.status === 200) {
        n.field.value = "";
        closeNew();
        hook("toast")(lines.length > 1 ? "Added " + lines.length + " ideas to Your list" : "Saved as an idea in Your list");
        return;
      }
      n.err.textContent = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing was saved." : "Couldn\u2019t save it: " + (str(res.j.error) || "the computer said no");
    });
  }
  function start(anyway) {
    var n = S.nw, text = n.field.value.trim();
    var p = plan(text);
    if (!p.kind || S.nwBusy) return;
    n.err.textContent = "";
    n.anyway.hidden = true;
    if (p.kind === "one") {
      // Start past "X is on this": the router learns the words were not X's
      // (POST /api/router/learn; an older computer answers 404, no harm).
      var f = fitFor(text);
      if (f) call("POST", "/api/router/learn", { text: text, away: f.title });
      // One task: New session step by step (its name, folder and agent).
      closeNew();
      n.field.value = "";
      hook("stepByStep")(text);
      return;
    }
    busyNew(true);
    if (p.kind === "send") {
      call("POST", "/api/router/send", { text: p.text, target: p.target, how: "named", reason: "you named it in the + box" }).then(function (res) {
        busyNew(false);
        if (res.status >= 200 && res.status < 300 && res.j.ok !== false) {
          n.field.value = "";
          closeNew();
          hook("toast")("Sent to " + nameOf(p.target));
          return;
        }
        n.err.textContent = res.status === 0 ? "Couldn\u2019t reach your computer. Nothing was sent." : "Couldn\u2019t send it: " + (str(res.j.error) || "the computer said no");
      });
      return;
    }
    // Several lines: one new session each, one after another; a line that
    // fails stays in the box with what was said.
    var lines = taskLines(text), started = [], k = 0;
    var repo = S.dest && S.dest.repo && S.dest.repo.path ? str(S.dest.repo.path) : "";
    (function next() {
      if (k >= lines.length) {
        busyNew(false);
        n.field.value = "";
        closeNew();
        hook("toast")("Started " + started.length + (started.length === 1 ? " session" : " sessions"));
        return;
      }
      var body = { text: lines[k], new: true };
      if (repo) body.repo_path = repo;
      if (anyway) body.start_anyway = true;
      call("POST", "/api/router/send", body).then(function (res) {
        if (res.status >= 200 && res.status < 300 && res.j.ok !== false) {
          started.push(str(res.j.item && res.j.item.target) || lines[k]);
          k += 1;
          next();
          return;
        }
        busyNew(false);
        n.field.value = lines.slice(k).join("\n");
        paintNew();
        var r = res.j.result || {};
        if (r.memory_confirm) { n.err.textContent = (str(r.message) || "This computer is short of memory") + "."; n.anyway.hidden = false; }
        else n.err.textContent = (started.length ? "Started " + started.length + ". " : "") +
          (res.status === 0 ? "Couldn\u2019t reach your computer." : "Couldn\u2019t start \u201c" + clip(lines[k], 40) + "\u201d: " + (str(res.j.error || r.message) || "the computer said no"));
      });
    })();
  }

  // ---- styles: this file's own, on the 1.0 tokens (constant text) -------------------
  var CSS = [
    "#wk-session { display: none; }",
    "html.v1 #app.flock[data-screen=\"session\"]:not(.full) > #wk-session:not([hidden]) { display: block; flex: 0 0 auto; max-height: 46vh; overflow-y: auto; -webkit-overflow-scrolling: touch; padding: var(--s2) max(var(--s3), env(safe-area-inset-right)) var(--s2) max(var(--s3), env(safe-area-inset-left)); border-bottom: 1px solid var(--hair); background: var(--bg); }",
    ".wk-logo { display: none; } html.v1 #app.flock .wk-logo { display: inline-flex; flex: none; align-items: center; }",
    // The state is the icon (its label carries the word, SPEC §5.3): no
    // coloured word under the name.
    ".wk-state { display: none; } html.v1.wk-head #app.flock .wk-state { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 24px; height: 24px; } html.v1.wk-head #app.flock #dot, html.v1.wk-head #app.flock #state-chip { display: none; }",
    "html.v1 #app.flock.wk-card-on[data-screen=\"session\"] #ship-btn { display: none; }",
    ".wk-ro-line { display: none; }",
    // The Shell's socket is refused to such a phone (core/phone_gate.py): no tab for it (T-168).
    "html.v1 #app.flock.wk-ro[data-screen=\"session\"] :is(#composer, #chat-stop-row, #keys, #smart-keys, #ship-btn, #hub-attach, #tabs .tab[data-tab=\"shell\"]) { display: none !important; }",
    "html.v1 #app.flock.wk-ro[data-screen=\"session\"] .wk-ro-line { display: block; margin: 0; padding: var(--s3) var(--s4) calc(var(--s3) + env(safe-area-inset-bottom)); border-top: 1px solid var(--border); color: var(--muted); font-size: var(--fs-sm); }",
    ".wk-card { display: grid; gap: var(--s2); padding: var(--s3); border: 1px solid var(--hair); border-radius: var(--r12); background: var(--dialog); margin-bottom: var(--s3); }",
    ".wk-card-head { display: flex; align-items: center; gap: var(--s2); color: var(--muted); font-size: var(--fs-sm); } .wk-card-more { margin-left: auto; }",
    ".wk-hl { margin: 0; font-size: var(--fs-lg); line-height: 1.35; font-weight: var(--fw-semibold); color: var(--text); overflow-wrap: anywhere; }",
    ".wk-look { margin: 0; font-size: var(--fs-md); line-height: 1.4; color: var(--muted); overflow-wrap: anywhere; } .wk-bad { color: var(--danger-text); }",
    ".wk-computer { margin: 0; font-size: var(--fs-sm); color: var(--muted); }",
    ".wk-quiet { display: flex; flex-wrap: wrap; gap: var(--s2); }",
    ".wk-qbtn { min-height: 40px; padding: 0 var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: transparent; color: var(--text); font: inherit; font-size: var(--fs-md); touch-action: manipulation; display: inline-flex; align-items: center; gap: var(--s1); }",
    ".wk-qbtn:active, .wk-btn:active { background: var(--press); } .wk-qbtn:disabled, .wk-btn:disabled, .wk-send:disabled { opacity: 0.5; }",
    ".wk-two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s2); } .wk-two.wk-one { grid-template-columns: 1fr; } .wk-rows { display: grid; gap: var(--s2); }",
    ".wk-btn { display: grid; gap: 2px; align-content: center; min-height: 48px; padding: var(--s2) var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: transparent; color: var(--text); font: inherit; text-align: left; touch-action: manipulation; }",
    ".wk-btn b { font-size: var(--fs-md); font-weight: var(--fw-semibold); } .wk-eff { font-size: var(--fs-micro); line-height: 1.3; color: var(--muted); }",
    ".wk-btn.wk-yes { border-color: var(--accent); background: var(--accent); color: var(--accent-ink); } .wk-btn.wk-yes .wk-eff { color: inherit; opacity: 0.85; }",
    ".wk-btn.wk-yes.wk-careful { border-color: var(--attn); background: transparent; color: var(--attn-text); } .wk-btn.wk-yes.wk-careful .wk-eff { color: var(--muted); opacity: 1; }",
    ".wk-note { display: grid; gap: var(--s2); } .wk-note-ask { font-size: var(--fs-md); color: var(--text); }",
    ".wk-note textarea, .wk-field { width: 100%; box-sizing: border-box; resize: none; padding: var(--s2) var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: var(--bg); color: var(--text); font: inherit; font-size: 16px; }",
    ".wk-note textarea:focus, .wk-field:focus { outline: none; border-color: var(--accent); }",
    ".wk-also { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s1); font-size: var(--fs-sm); color: var(--muted); } .wk-chip { padding: 2px var(--s2); border: 1px solid var(--hair); border-radius: 999px; color: var(--text); }",
    ".wk-note-row, .wk-sh-row { display: flex; align-items: center; justify-content: flex-end; gap: var(--s2); } .wk-grow { flex: 1 1 auto; }",
    ".wk-send { min-height: 40px; padding: 0 var(--s4); border: 0; border-radius: var(--r8); background: var(--accent); color: var(--accent-ink); font: inherit; font-size: var(--fs-md); font-weight: var(--fw-medium); display: inline-flex; align-items: center; gap: var(--s1); touch-action: manipulation; }",
    ".wk-say { margin: 0; font-size: var(--fs-sm); color: var(--text); }",
    ".wk-cardbox[data-not-yet] button { opacity: .45; }",
    ".wk-asking { display: block; width: 100%; min-height: 32px; margin: 0; padding: var(--s1) 0; border: 0; background: transparent; color: var(--accent); font: inherit; font-size: var(--fs-sm); text-align: left; touch-action: manipulation; }",
    ".wk-asking[hidden] { display: none; }",
    ".wk-line { width: 100%; } .wk-line-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s1) var(--s2); font-size: var(--fs-sm); margin-bottom: var(--s2); color: var(--text); }",
    ".wk-route { font-weight: var(--fw-semibold); } .wk-sep { width: 1px; height: var(--s3); background: var(--hair); } .wk-next { color: var(--muted); }",
    ".wk-scroll { overflow-x: auto; overflow-y: hidden; padding-top: 4px; -webkit-overflow-scrolling: touch; scrollbar-width: none; } .wk-scroll::-webkit-scrollbar { display: none; }",
    ".wk-track { position: relative; display: flex; align-items: flex-start; margin: 0; padding: 0; list-style: none; }",
    ".wk-rail { position: absolute; left: 48px; top: 13px; height: 2px; } .wk-link { position: absolute; top: 0; width: 96px; height: 100%; background: var(--border); } .wk-link-done { background: var(--done); }",
    ".wk-stop { flex: 0 0 96px; width: 96px; position: relative; z-index: 1; }",
    ".wk-hit { position: relative; display: flex; flex-direction: column; align-items: center; gap: var(--s1); width: 100%; min-height: 44px; padding: 0 0 var(--s1); border: 0; background: none; color: inherit; font: inherit; border-radius: var(--r6); touch-action: manipulation; }",
    ".wk-t-done { --wk-c: var(--done); --wk-ink: var(--done-ink); } .wk-t-working { --wk-c: var(--text); --wk-ink: var(--bg); } .wk-t-attn { --wk-c: var(--attn); --wk-ink: var(--attn-ink); }",
    ".wk-t-danger { --wk-c: var(--danger); --wk-ink: var(--danger-ink); } .wk-t-skipped { --wk-c: var(--muted); --wk-ink: var(--bg); } .wk-t-future { --wk-c: var(--border); --wk-ink: var(--muted); }",
    ".wk-disc { width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; flex: none; background: var(--wk-c); color: var(--wk-ink); }",
    ".wk-cur .wk-disc { box-shadow: 0 0 0 4px color-mix(in srgb, var(--wk-c) 25%, transparent); }",
    ".wk-badge { position: absolute; top: -4px; padding: 0 4px; border-radius: var(--r4); background: var(--panel-2); color: var(--muted); font-size: var(--fs-micro); line-height: 1.3; box-shadow: 0 0 0 1px var(--hair); } .wk-badge-halt { left: 22px; } .wk-badge-n { left: 58px; }",
    ".wk-name { max-width: 88px; font-size: var(--fs-micro); line-height: 1.3; color: var(--muted); text-align: center; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow-wrap: anywhere; }",
    ".wk-cur .wk-name { color: var(--text); font-weight: var(--fw-medium); } .wk-t-skipped .wk-name { text-decoration: line-through; }",
    ".wk-status { max-width: 88px; font-size: var(--fs-micro); color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }",
    ".wk-layer { position: fixed; inset: 0; z-index: 70; background: var(--scrim); } .wk-layer[hidden], .wk-sheet[hidden] { display: none; }",
    ".wk-sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: 71; display: grid; gap: var(--s2); max-height: 80vh; overflow-y: auto; padding: var(--s4) max(var(--s4), env(safe-area-inset-right)) calc(var(--s4) + env(safe-area-inset-bottom)) max(var(--s4), env(safe-area-inset-left)); border-radius: var(--r12) var(--r12) 0 0; background: var(--dialog); color: var(--text); box-shadow: var(--shadow-float); }",
    ".wk-grab { justify-self: center; width: 36px; height: 4px; border-radius: 2px; background: var(--border); }",
    ".wk-sh-head { display: flex; align-items: center; gap: var(--s2); } .wk-sh-title { font-size: var(--fs-lg); font-weight: var(--fw-semibold); }",
    ".wk-sh-word, .wk-sh-sub, .wk-rule { margin: 0; font-size: var(--fs-sm); color: var(--muted); } .wk-sh-text { margin: 0; font-size: var(--fs-md); line-height: 1.45; overflow-wrap: anywhere; white-space: pre-line; }",
    ".wk-err { margin: 0; font-size: var(--fs-sm); color: var(--danger-text); } .wk-err:empty { display: none; } .wk-anyway[hidden] { display: none; }",
    ".wk-hint { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s1) var(--s2); font-size: var(--fs-sm); color: var(--muted); } .wk-hint:empty { display: none; }",
    ".wk-hint-text { flex: 1 1 12em; min-width: 0; color: var(--text); overflow-wrap: anywhere; } .wk-continue { flex: none; }",
    ".wk-link-btn { min-height: 36px; padding: 0; border: 0; background: none; color: var(--text); font: inherit; text-decoration: underline; text-underline-offset: 2px; }",
    // A short screen (360 x 640): the effect lines are read out but not shown,
    // so the card and the whole line fit; an outward Yes keeps its line.
    "@media (max-height: 700px) { html.v1 #app.flock[data-screen=\"session\"]:not(.full) > #wk-session:not([hidden]) { max-height: 56vh; } .wk-card { padding: var(--s2) var(--s3); gap: 6px; margin-bottom: var(--s2); } .wk-btn { min-height: 44px; } .wk-btn:not(.wk-out) .wk-eff { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; } .wk-look { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } .wk-line-head { margin-bottom: var(--s1); } }",
    ".wk-notice { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: var(--s2) var(--s3); padding: var(--s2) var(--s2); border-radius: var(--r8); color: var(--muted); }",
    ".wk-notice-body { display: grid; gap: 2px; min-width: 0; } .wk-notice-text { font-size: var(--fs-md); color: var(--text); overflow-wrap: anywhere; } .wk-notice-err { font-size: var(--fs-sm); color: var(--danger-text); }",
    // A start waiting to hear from another computer: its row, and under it
    // when tapped, what Start it here does and the button.
    ".wk-start { margin: 0 0 var(--s2); } .wk-start > .wk-start-row { margin: 0; } .wk-start-row[aria-expanded=\"true\"] { border-bottom-left-radius: 0; border-bottom-right-radius: 0; } .wk-start-row[aria-expanded=\"true\"] .v1-line { white-space: normal; }",
    ".wk-start-more { display: grid; justify-items: start; gap: var(--s2); padding: 0 var(--s3) var(--s3) calc(18px + 2 * var(--s3)); border-radius: 0 0 var(--r12) var(--r12); background: var(--panel); }",
    ".wk-start-more p { margin: 0; font-size: var(--fs-sm); color: var(--muted); overflow-wrap: anywhere; } .wk-start-more .wk-start-task { color: var(--text); }",
  ].join("\n");

  return {
    mount: mount, session: session, openNew: openNew, closeNew: closeNew, notices: notices, noticesSig: noticesSig,
    starts: starts, startsSig: startsSig,
    tick: tick,
    // This phone's rights (T-154): null until known, then true when it may
    // only answer; whenPhone(fn) calls fn(answerOnly) once they are known.
    answerOnly: function () { return S.answerOnly; },
    whenPhone: function (fn) { readPhone(function () { fn(!!S.answerOnly); }); },
    // the pure rules, for the tests
    lineOfFlight: lineOfFlight, lineOfRow: lineOfRow, stepWord: stepWord, sentence: sentence, stopActions: stopActions,
    stopGlyph: stopGlyph, foldTone: foldTone, moveNotices: moveNotices, moveOf: moveOf, sameComputer: sameComputer, switchNotices: switchNotices,
    clock: clock, taskLines: taskLines, addressed: addressed, plan: plan, startRows: startRows, STOP_GLYPHS: STOP_GLYPHS,
  };
})();

if (typeof window !== "undefined") window.MindFlockWork = MindFlockWork;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockWork;
