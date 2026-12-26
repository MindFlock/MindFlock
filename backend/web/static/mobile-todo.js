/* MindFlock phone page — the To-do section of the Flock Home (mobile.js FLOCK).
 *
 * The open items of the To-do list (GET /api/todo, the todo addon) as one
 * group on Home, inside the summary line at the top (mobile.js
 * flockDigestPaint reads counts()): what a person has to do by hand — a manual
 * test, a decision, a route's stop, a follow-up's verdict. A ✓ ticks one off
 * (PATCH /api/todo/items/<id> {done: true}); the session name opens it.
 *
 * To-dos that check themselves (the desktop list's waits.js, whose rules W
 * below copies — frontend/src/__tests__/todoWaits.test.ts pins the two
 * equal): an approval wanted leads the list as a card (Approve / I'll do it
 * myself / Not needed); an item whose wait or check went wrong says why
 * under it; what MindFlock handles for the person (waiting on an event, its
 * check running, checked and closed in the last 7 days) is a second, quieter
 * group "Handled for you", never counted (localStorage mf_todo_handled =
 * "folded" folds it to two lines). The wait suggestion is desktop-only.
 *
 * A seam: delete this file and its <script> line in mobile.html and Home has
 * no To-do group, nothing else changes. mobile.js only calls
 * window.MindFlockHomeTodo.mount(listEl, hooks) and .refresh().
 */
var MindFlockHomeTodo = (function () {
  "use strict";
  var REFRESH_MS = 15000;      // the list is people's work: it moves slowly
  var MAX_SHOWN = 6;
  var UNDO_MS = 5000;          // a tick waits this long, with Undo, before it is saved
  var state = { items: [], at: 0, busy: false, host: null, hooks: null, err: "", more: false, pending: {}, acting: {}, aerr: {}, confirm: {}, fold: {}, found: {} };

  // --- the waits rules: a copy of static/extensions/todo/waits.js ------------
  var W = (function () {
    var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    function waitOf(t) {
      var w = t && t.wait && typeof t.wait === "object" ? t.wait : null;
      return w && typeof w.on === "string" && typeof w.state === "string" ? w : null;
    }
    function approvalOf(t) {
      var a = t && t.approval && typeof t.approval === "object" ? t.approval : null;
      return a && typeof a.what === "string" && a.what.trim() ? a : null;
    }
    function cs(t) {
      var c = t && t.check && typeof t.check === "object" ? t.check : null;
      return c && typeof c.state === "string" ? c.state : "";
    }
    // A "starting" claim older than 5 minutes never got its session
    // (waits.js STARTING_STALE_S, the server's same rule).
    function nowOf(nowS) { return typeof nowS === "number" && isFinite(nowS) ? nowS : Date.now() / 1000; }
    function startStale(t, nowS) {
      if (cs(t) !== "starting") return false;
      return nowOf(nowS) - (Number(t.check.at) || 0) > 300;
    }
    function busyCheck(t, nowS) { var c = cs(t); return c === "working" || (c === "starting" && !startStale(t, nowS)); }
    function unanswered(t) { var a = approvalOf(t); return !!a && !a.approved_at && !a.declined_at; }
    function declined(t) { var a = approvalOf(t); return !!a && !!a.declined_at && !a.approved_at; }
    function prName(url) {
      var m = /\/pulls?\/(\d+)/.exec(String(url || ""));
      return m ? "PR #" + m[1] : "the PR";
    }
    function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
    function lowerLead(s) { return /^[A-Z][a-z]/.test(s) && !/^I\b/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
    function clock12(d) {
      var h = d.getHours(), m = d.getMinutes();
      return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " am" : " pm");
    }
    function whenWords(at, now) {
      var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(String(at || ""));
      if (!m) return "";
      var d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
      if (isNaN(d.getTime())) return "";
      var n = now instanceof Date ? now : new Date(now);
      var day = function (x) { return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
      var days = Math.round((day(d) - day(n)) / 86400000);
      if (days === 0) return "today at " + clock12(d);
      if (days === 1) return "tomorrow at " + clock12(d);
      if (days > 1 && days <= 6) return DAYS[d.getDay()] + " " + clock12(d);
      return MONTHS[d.getMonth()] + " " + d.getDate() + (d.getFullYear() === n.getFullYear() ? "" : ", " + d.getFullYear()) + ", " + clock12(d);
    }
    function minutes(n) {
      if (n >= 120 && n % 60 === 0) return n / 60 + " hours";
      if (n === 60) return "an hour";
      return n + " min";
    }
    function eventWords(w, now) {
      if (!w) return "";
      if (w.on === "time") {
        var when = whenWords(w.at, now);
        return when.indexOf("today") === 0 || when.indexOf("tomorrow") === 0 ? when : "on " + when;
      }
      var pr = prName(w.pr_url);
      if (w.on === "live") {
        var d = Number(w.delay_min);
        var after = isFinite(d) && d > 0 ? "about " + minutes(d) + " after " : "a few minutes after ";
        return "when it is live (" + (d === 0 ? "as soon as " + pr + " merges" : after + pr + " merges") + ")";
      }
      return "when " + pr + " merges";
    }
    function wantsApproval(t, nowS) {
      var w = waitOf(t);
      return !!t && !t.done && !!w && w.state === "met" && unanswered(t) && !busyCheck(t, nowS);
    }
    function inTrouble(t, nowS) {
      var w = waitOf(t);
      if (!t || t.done || !w) return false;
      if (busyCheck(t, nowS)) return false;
      if (declined(t)) return false;
      if (startStale(t, nowS)) return true;
      if (w.state === "waiting") return !!w.flagged_at;
      return w.state === "met" && (cs(t) === "stopped" || startStale(t, nowS));
    }
    function troubleLine(t, nowS) {
      var w = waitOf(t);
      if (!w) return "";
      var pr = prName(w.pr_url);
      if (startStale(t, nowS)) return "The check didn't start.";
      if (w.state === "waiting") {
        var e = String(w.error || "").trim();
        if (!e) return "The wait stopped, so nothing checks this now.";
        if (/closed without merging/i.test(e)) return pr + " was closed without merging.";
        if (/^can'?t read/i.test(e)) return "MindFlock can't read " + pr + " right now, so nothing checks this yet.";
        return "The wait stopped: " + e.replace(/\.$/, "") + ".";
      }
      var c = t.check && typeof t.check === "object" ? t.check : {};
      if (c.error && !c.session) {
        var ce = String(c.error).trim().replace(/\.$/, "");
        if (/^the check (didn'?t|did not|couldn'?t|could not) start\b/i.test(ce)) return cap(ce) + ".";
        return "The check couldn't start: " + ce + ".";
      }
      return "The check never reported.";
    }
    function handledKind(t, nowS) {
      if (!t || typeof t !== "object") return "";
      var c = cs(t);
      if (t.done) {
        if (c !== "done") return "";
        var at = Number(t.done_at) || Number(t.check && t.check.reported_at) || 0;
        return at && nowS - at <= 7 * 86400 ? "checked" : "";
      }
      var w = waitOf(t);
      if (!w || c === "needs_you" || c === "stopped" || startStale(t, nowS)) return "";
      if (w.state === "waiting") return w.flagged_at ? "" : "waiting";
      return w.state === "met" && busyCheck(t, nowS) ? "checking" : "";
    }
    function reportOf(t) {
      var th = t && Array.isArray(t.thread) ? t.thread : [];
      for (var i = th.length - 1; i >= 0; i--) {
        var m = th[i];
        if (m && m.role === "agent" && m.kind === "check" && typeof m.text === "string" && m.text.trim()) return m.text.trim();
      }
      return "";
    }
    function firstSentence(text, max) {
      max = max || 180;
      var s = String(text || "").replace(/```[\s\S]*?```/g, " ").replace(/[*_`#>]+/g, "").replace(/\s+/g, " ").trim();
      s = s.replace(/^(checked|verified|worked|done|result)\s*[:\-—]\s*/i, "");
      var m = /^(.+?[.!?])(\s+(?=[A-Z0-9"“(])|$)/.exec(s);
      if (m) s = m[1];
      if (s.length > max) s = s.slice(0, max - 1).replace(/\s+\S*$/, "") + "…";
      return cap(s);
    }
    function waitLine(t, now) {
      var w = waitOf(t), c = cs(t);
      var nowS = (now instanceof Date ? now : new Date(now)).getTime() / 1000;
      var kind = handledKind(t, nowS);
      if (kind === "checked") {
        var r = firstSentence(reportOf(t));
        return r ? "Checked for you: " + lowerLead(r).replace(/[.!?…]?$/, function (x) { return x || "."; }) : "Checked for you.";
      }
      if (!t || t.done) return "";
      if (busyCheck(t, nowS) && w) return "An agent is checking this now.";
      if (declined(t)) return "You said you'd do this yourself.";
      if (inTrouble(t, nowS)) return troubleLine(t, nowS);
      if (c === "needs_you" && w) {
        var r2 = firstSentence(reportOf(t));
        return "An agent checked and says this needs you" + (r2 ? ": " + lowerLead(r2) : ".");
      }
      if (!w || w.state !== "waiting") return "";
      var a = approvalOf(t);
      var ev = eventWords(w, now);
      if (a && !a.approved_at) return cap(ev) + ", you're asked to approve this; then an agent does it.";
      return "An agent checks this " + ev + ". Nothing for you to do.";
    }
    function approvalWords(t) {
      var w = waitOf(t) || {}, a = approvalOf(t) || { what: "" };
      var seen = String(w.seen || "").trim(), pr = prName(w.pr_url), lead;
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
    // POST /approve's body: the action as drawn and its token (a 409 when
    // the item changed since); what the answer came to (waits.js
    // approveBody / approveResult, the same words).
    function approveBody(t, now) {
      var a = approvalOf(t) || { what: "" };
      var body = { what: a.what, seen: typeof a.token === "string" ? a.token : "" };
      if (now) body.now = true;
      return body;
    }
    // "I'll do it": /decline while its action is unanswered, else the wait
    // cancelled (waits.js waitRequest("take_back")).
    function takeBack(t) {
      return unanswered(t) ? { path: "/decline", body: {} } : { path: "/wait", body: { cancel: true } };
    }
    // The in-place line before Approve now (waits.js approveNowLine).
    function approveNowLine(t, now) {
      var w = waitOf(t);
      if (!w || w.state !== "waiting" || w.flagged_at || declined(t)) return "Approve now? An agent does this right away:";
      return "Approve now? An agent does this right away instead of " + eventWords(w, now) + ":";
    }
    var PERSON_ONLY = "Approve this on the computer the to-do lives on.";
    var NEEDS_APPROVAL = "This one waits for your approval.";
    // A refused check's words (waits.js NEEDS_APPROVAL_LINE), or "".
    function checkRefusal(status, body) {
      return status === 409 && body && body.code === "needs_approval" ? NEEDS_APPROVAL : "";
    }
    function approveResult(status, body) {
      var b = body && typeof body === "object" ? body : {};
      var todo = b.todo && typeof b.todo === "object" && b.todo.id ? b.todo : null;
      var said = String((typeof b.detail === "string" && b.detail) || (typeof b.error === "string" && b.error) || "").trim();
      function no(error) { return { todo: todo, approved: false, stale: false, error: error }; }
      if (status === 403 && b.reason === "person_only") return no(PERSON_ONLY);
      if (status === 409 && b.code === "changed") {
        var out = { todo: null, approved: false, stale: true, error: "This changed since you looked. Read it again before you approve." };
        if (typeof b.what === "string" && b.what.trim()) out.what = b.what;
        if (typeof b.token === "string") out.token = b.token;
        return out;
      }
      var ok = status >= 200 && status < 300, busy = b.code === "busy", a = approvalOf(todo);
      if ((ok && b.approved === false) || (status === 409 && b.code === "needs_approval")) {
        return { todo: todo, approved: false, stale: true, error: "It changed while the agent was starting, so nothing was approved. Read it again." };
      }
      if (ok && !busy && b.ok !== false && (!todo || !!(a && a.approved_at) || busyCheck(todo))) return { todo: todo, approved: true, stale: false, error: "" };
      if (busy || status === 502 || (ok && !busy)) {
        var reason = said.replace(/^Couldn't start the check:\s*/i, "");
        var why = busy && !reason ? "an agent is busy with it" : reason;
        return no("Not approved yet: the agent didn't start" + (why ? " (" + why.replace(/[.!?]$/, "") + ")" : "") + ". Try Approve again.");
      }
      return no("Not approved: " + (said ? said.replace(/[.!?]$/, "") : "MindFlock couldn't do that") + ".");
    }
    return { handledKind: handledKind, wantsApproval: wantsApproval, inTrouble: inTrouble, waitLine: waitLine, approvalWords: approvalWords, approveBody: approveBody, approveResult: approveResult, personOnly: PERSON_ONLY, checkRefusal: checkRefusal, unanswered: unanswered, declined: declined, takeBack: takeBack, approveNowLine: approveNowLine, eventWords: eventWords };
  })();

  function nowS() { return Date.now() / 1000; }
  // A follow-up's needs_you mirror (key "followup:<id>") is not a to-do of
  // its own: the follow-up is where it's decided, so it isn't listed here.
  // Nor is what MindFlock handles for the person (W.handledKind): that is
  // the "Handled for you" group.
  function open(items) {
    var now = nowS();
    return (items || []).filter(function (t) {
      return t && !t.done && String(t.key || "").indexOf("followup:") !== 0 && !W.handledKind(t, now);
    });
  }
  function handled(items) {
    var now = nowS(), out = [];
    (items || []).forEach(function (t) {
      if (!t || String(t.key || "").indexOf("followup:") === 0) return;
      var k = W.handledKind(t, now);
      if (k) out.push({ item: t, kind: k });
    });
    var rank = { checking: 0, waiting: 1, checked: 2 };
    return out.sort(function (a, b) {
      return rank[a.kind] - rank[b.kind] || (a.kind === "checked" ? (Number(b.item.done_at) || 0) - (Number(a.item.done_at) || 0) : 0);
    });
  }
  function yours(t) { return t.kind === "needs_you" || W.inTrouble(t) || W.wantsApproval(t) || W.declined(t); }
  // An approval wanted first, then needs-you (or gone wrong), then high
  // priority, then oldest first.
  function rank(t) {
    return (W.wantsApproval(t) ? -4 : 0) + (yours(t) ? 0 : 2) + (t.priority === "high" ? 0 : 1);
  }
  function sorted(items) {
    return open(items).slice().sort(function (a, b) {
      return rank(a) - rank(b) || (Number(a.created_at) || 0) - (Number(b.created_at) || 0);
    });
  }

  function fetchNow(force) {
    if (state.busy) return;
    if (!force && Date.now() - state.at < REFRESH_MS) return;
    state.busy = true;
    fetch("/api/todo", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        state.busy = false;
        state.at = Date.now();
        if (!j || !Array.isArray(j.todos)) return;   // no To-do addon: no group
        state.items = j.todos;
        state.err = "";
        render();
      }, function () { state.busy = false; state.at = Date.now(); });
  }

  // A tick checks the row off where you see it, with Undo for a few
  // seconds; only then is it saved. A stray tap while scrolling costs
  // nothing.
  function tick(t) {
    if (state.pending[t.id]) return;
    state.pending[t.id] = setTimeout(function () { save(t); }, UNDO_MS);
    render();
  }
  function undo(t) {
    clearTimeout(state.pending[t.id]);
    delete state.pending[t.id];
    render();
  }
  function save(t) {
    fetch("/api/todo/items/" + encodeURIComponent(t.id), {
      method: "PATCH",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ done: true }),
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      delete state.pending[t.id];
      t.done = true;
      render();
      fetchNow(true);
    }).catch(function () {
      delete state.pending[t.id];
      state.err = "Couldn't tick that off. Try again.";
      render();
    });
  }

  // Approve / I'll do it myself / Have an agent check again / I'll do it:
  // one request, the list refetched; a refusal is said under the list.
  function act(t, path, body, method) {
    if (state.acting[t.id]) return;
    state.acting[t.id] = true;
    render();
    fetch("/api/todo/items/" + encodeURIComponent(t.id) + path, {
      method: method || "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.status === 403 && j && j.reason === "person_only") throw new Error(W.personOnly);
        if (W.checkRefusal(r.status, j)) throw new Error(W.checkRefusal(r.status, j));
        if (!r.ok) throw new Error((j && j.error) || "HTTP " + r.status);
      });
    }).then(function () {
      delete state.acting[t.id];
      state.err = "";
      fetchNow(true);
    }).catch(function (e) {
      delete state.acting[t.id];
      var m = e && e.message ? e.message : "";
      state.err = m === W.personOnly || m === W.checkRefusal(409, { code: "needs_approval" }) ? m : "Couldn't do that: " + (m || "try again") + ".";
      render();
    });
  }
  // Approve: what the card showed and its token. A 409 or a start that
  // failed or was busy is said on the card (Approve stays); the list is
  // re-read either way, so the card redraws from the item, not from what
  // was sent.
  function approve(t, early) {
    if (state.acting[t.id]) return;
    delete state.confirm[t.id];
    state.acting[t.id] = true;
    delete state.aerr[t.id];
    render();
    fetch("/api/todo/items/" + encodeURIComponent(t.id) + "/approve", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(W.approveBody(t, !!early)),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return W.approveResult(r.status, j); });
    }, function () {
      return { approved: false, error: "Couldn't reach MindFlock. Try again." };
    }).then(function (res) {
      delete state.acting[t.id];
      if (res.approved) delete state.aerr[t.id]; else state.aerr[t.id] = res.error;
      // 409 changed: the card shows the action the item has now at once
      // (the re-read below confirms it), never the one that was sent.
      if (res.stale && (res.what || res.token)) {
        state.items = state.items.map(function (x) {
          if (x.id !== t.id) return x;
          var a = x.approval && typeof x.approval === "object" ? x.approval : {};
          var na = {};
          for (var k in a) na[k] = a[k];
          na.what = res.what || a.what || "";
          na.token = res.token || "";
          var nx = {};
          for (var k2 in x) nx[k2] = x[k2];
          nx.approval = na;
          return nx;
        });
      }
      fetchNow(true);
      render();
    });
  }
  function button(label, cls, fn, busy) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "fl-todo-btn" + (cls ? " " + cls : "");
    b.textContent = label;
    if (busy) b.disabled = true;
    b.addEventListener("click", fn);
    return b;
  }
  // Approve now's in-place confirm: the line, the quoted action, then
  // Approve now (now: true) and Cancel into `btns`.
  function confirmNow(t, body, btns, busy) {
    body.appendChild(line(W.approveNowLine(t, new Date()), "fl-todo-ask"));
    body.appendChild(line("“" + t.approval.what + "”", "fl-todo-what"));
    btns.appendChild(button(busy ? "Starting…" : "Approve now", "is-primary", function () { approve(t, true); }, busy));
    btns.appendChild(button("Cancel", "is-quiet", function () { delete state.confirm[t.id]; render(); }, busy));
  }
  function line(text, cls) {
    var d = document.createElement("div");
    d.className = "fl-todo-wline" + (cls ? " " + cls : "");
    d.textContent = text;
    return d;
  }

  function row(t) {
    var el = document.createElement("div");
    var ticked = !!state.pending[t.id];
    var approval = W.wantsApproval(t);
    el.className = "fl-todo" + (yours(t) ? " fl-todo-you" : "") + (t.priority === "high" ? " fl-todo-high" : "") +
      (ticked ? " fl-todo-ticked" : "") + (approval ? " fl-todo-approval" : "");
    el.setAttribute("data-todo", t.id);
    var check = document.createElement("button");
    check.type = "button";
    check.className = "fl-todo-check";
    check.setAttribute("aria-label", "Mark done: " + t.text);
    check.setAttribute("aria-pressed", ticked ? "true" : "false");
    check.addEventListener("click", function () { if (ticked) undo(t); else tick(t); });
    el.appendChild(check);
    var body = document.createElement("div");
    body.className = "fl-todo-body";
    var text = document.createElement("div");
    text.className = "fl-todo-text";
    text.textContent = t.text;
    body.appendChild(text);
    var busy = !!state.acting[t.id];
    if (approval) {
      var aw = W.approvalWords(t);
      body.appendChild(line(aw.seen, "fl-todo-seen"));
      body.appendChild(line(aw.ask, "fl-todo-ask"));
      body.appendChild(line("“" + aw.action + "”", "fl-todo-what"));
      var ab = document.createElement("div");
      ab.className = "fl-todo-btns";
      ab.appendChild(button(busy ? "Starting…" : "Approve", "is-primary", function () { approve(t); }, busy));
      ab.appendChild(button("I'll do it myself", "", function () { act(t, "/decline", {}); }, busy));
      ab.appendChild(button("Not needed", "is-quiet", function () { tick(t); }, busy || ticked));
      body.appendChild(ab);
      if (state.aerr[t.id]) {
        var ae = line(state.aerr[t.id], "is-trouble");
        ae.setAttribute("role", "alert");
        body.appendChild(ae);
      }
    } else {
      var wl = W.waitLine(t, new Date());
      if (wl) body.appendChild(line(wl, W.inTrouble(t) ? "is-trouble" : ""));
      if (W.inTrouble(t)) {
        var tb = document.createElement("div");
        tb.className = "fl-todo-btns";
        if (W.unanswered(t)) {
          // An action nobody answered: only Approve starts an agent on it
          // (no plain check); Approve now asks once in place first.
          if (state.confirm[t.id]) {
            confirmNow(t, body, tb, busy);
          } else {
            tb.appendChild(button("Approve now…", "is-primary", function () { state.confirm[t.id] = true; render(); }, busy));
            tb.appendChild(button("I'll do it myself", "", function () { act(t, "/decline", {}); }, busy));
            tb.appendChild(button("Not needed", "is-quiet", function () { tick(t); }, busy || ticked));
          }
        } else {
          tb.appendChild(button("Have an agent check again", "", function () { act(t, "/check", {}); }, busy));
          // "I'll do it" cancels a wait that still waits (a wait changes
          // only through /wait); a check that stopped after its wait
          // happened is already yours.
          if ((t.wait || {}).state === "waiting") tb.appendChild(button("I'll do it", "", function () { var r = W.takeBack(t); act(t, r.path, r.body); }, busy));
        }
        if (state.aerr[t.id]) {
          var te = line(state.aerr[t.id], "is-trouble");
          te.setAttribute("role", "alert");
          body.appendChild(te);
        }
        body.appendChild(tb);
      } else if (W.declined(t) && !t.done) {
        // "I'll do it myself" said: still theirs to hand over, only through
        // Approve (the same in-place confirm, now: true).
        var db = document.createElement("div");
        db.className = "fl-todo-btns";
        if (state.confirm[t.id]) confirmNow(t, body, db, busy);
        else db.appendChild(button("Have an agent do it after all…", "is-quiet", function () { state.confirm[t.id] = true; render(); }, busy));
        if (state.aerr[t.id]) {
          var de = line(state.aerr[t.id], "is-trouble");
          de.setAttribute("role", "alert");
          body.appendChild(de);
        }
        body.appendChild(db);
      }
    }
    var meta = [];
    if (t.priority === "high") meta.push("high");
    if (t.kind === "manual_test") meta.push("test by hand");
    if (meta.length || t.session) {
      var m = document.createElement("div");
      m.className = "fl-todo-meta";
      if (meta.length) m.appendChild(document.createTextNode(meta.join(" · ") + (t.session ? " · " : "")));
      if (t.session && state.hooks && state.hooks.has(t.session)) {
        var s = document.createElement("button");
        s.type = "button";
        s.className = "fl-todo-session";
        s.textContent = state.hooks.name(t.session);
        s.addEventListener("click", function () { state.hooks.open(t.session); });
        m.appendChild(s);
      } else if (t.session) {
        m.appendChild(document.createTextNode(t.session));
      }
      body.appendChild(m);
    }
    el.appendChild(body);
    // A phone that may only answer reads the list and ticks nothing: the gate
    // refuses every change to it (core/phone_gate.py), so no button for one.
    if (readOnly()) {
      Array.prototype.slice.call(body.querySelectorAll(".fl-todo-btns")).forEach(function (n) { n.parentNode.removeChild(n); });
      var mark = document.createElement("span");
      mark.className = "fl-todo-check fl-todo-check-ro";
      mark.setAttribute("aria-hidden", "true");
      el.replaceChild(mark, check);
      return el;
    }
    if (ticked) {
      var u = document.createElement("button");
      u.type = "button";
      u.className = "fl-todo-undo";
      u.textContent = "Undo";
      u.setAttribute("aria-label", "Undo: " + t.text);
      u.addEventListener("click", function () { undo(t); });
      el.appendChild(u);
    }
    return el;
  }

  // A row under "Handled for you": a mark, the text, its one line; a checked
  // one's "See what it found" shows the agent's whole report in place.
  function hrow(h) {
    var t = h.item;
    var el = document.createElement("div");
    el.className = "fl-todo fl-todo-handled is-" + h.kind;
    el.setAttribute("data-todo", t.id);
    var mark = document.createElement("span");
    mark.className = "fl-todo-hmark";
    mark.setAttribute("aria-hidden", "true");
    mark.textContent = h.kind === "checked" ? "✓" : h.kind === "checking" ? "●" : "◷";
    el.appendChild(mark);
    var body = document.createElement("div");
    body.className = "fl-todo-body";
    var text = document.createElement("div");
    text.className = "fl-todo-text";
    text.textContent = t.text;
    body.appendChild(text);
    body.appendChild(line(W.waitLine(t, new Date())));
    if (h.kind === "checked") {
      var th = Array.isArray(t.thread) ? t.thread : [];
      var rep = "";
      for (var i = th.length - 1; i >= 0 && !rep; i--) if (th[i] && th[i].role === "agent" && th[i].kind === "check") rep = String(th[i].text || "");
      if (rep) {
        var on = !!state.found[t.id];
        if (on) body.appendChild(line(rep, "fl-todo-report"));
        body.appendChild(button(on ? "Hide what it found" : "See what it found", "is-link", function () {
          if (state.found[t.id]) delete state.found[t.id]; else state.found[t.id] = true;
          render();
        }));
      }
    }
    el.appendChild(body);
    return el;
  }

  function handledMode() {
    try { return String(localStorage.getItem("mf_todo_handled") || "").replace(/"/g, "") === "folded" ? "folded" : "open"; } catch (e) { return "open"; }
  }

  function renderHandled(host, hs) {
    if (!hs.length) return;
    var wrap = document.createElement("div");
    wrap.className = "fl-todo-hgroup";
    function head(label, n, sub, key) {
      var h = document.createElement(key ? "button" : "h3");
      h.className = "fl-todo-hhead" + (key ? " fl-todo-fold" : "");
      if (key) {
        h.type = "button";
        h.setAttribute("aria-expanded", state.fold[key] ? "true" : "false");
        h.addEventListener("click", function () { state.fold[key] = !state.fold[key]; render(); });
      }
      h.textContent = (key ? (state.fold[key] ? "▾ " : "▸ ") : "") + label + " ";
      var c = document.createElement("span");
      c.className = "fl-todo-hn";
      c.textContent = String(n);
      h.appendChild(c);
      if (sub) {
        var s = document.createElement("span");
        s.className = "fl-todo-hsub";
        s.textContent = " — " + sub;
        h.appendChild(s);
      }
      wrap.appendChild(h);
    }
    if (handledMode() === "folded") {
      var waiting = hs.filter(function (h) { return h.kind !== "checked"; });
      var checked = hs.filter(function (h) { return h.kind === "checked"; });
      if (waiting.length) {
        head("Waiting on something", waiting.length, "An agent checks each of these when the time comes.", "waiting");
        if (state.fold.waiting) waiting.forEach(function (h) { wrap.appendChild(hrow(h)); });
      }
      if (checked.length) {
        head("Checked for you", checked.length, "", "checked");
        if (state.fold.checked) checked.forEach(function (h) { wrap.appendChild(hrow(h)); });
      }
    } else {
      head("Handled for you", hs.length);
      hs.forEach(function (h) { wrap.appendChild(hrow(h)); });
    }
    host.appendChild(wrap);
  }

  // hooks.readOnly() → true on a phone that may only answer.
  function readOnly() {
    return !!(state.hooks && typeof state.hooks.readOnly === "function" && state.hooks.readOnly());
  }

  function render() {
    var host = state.host;
    if (!host) return;
    var list = sorted(state.items);
    var hs = handled(state.items);
    host.textContent = "";
    host.classList.toggle("hidden", !list.length && !hs.length);
    if (state.hooks && state.hooks.changed) state.hooks.changed();
    if (!list.length && !hs.length) return;
    var head = document.createElement("h2");
    head.className = "fl-head";
    // The one word for your own list (docs/vocabulary.md "Your list").
    head.textContent = "Your list";
    var c = document.createElement("span");
    c.className = "fl-count";
    c.textContent = String(list.length);
    head.appendChild(c);
    host.appendChild(head);
    if (!list.length) {
      var none = document.createElement("div");
      none.className = "fl-todo-none";
      none.textContent = "Nothing for you to do right now.";
      host.appendChild(none);
    } else if (readOnly()) {
      var ro = document.createElement("div");
      ro.className = "fl-todo-none";
      ro.textContent = "This phone can only answer: tick these off on your computer.";
      host.appendChild(ro);
    }
    var shown = state.more ? list : list.slice(0, MAX_SHOWN);
    shown.forEach(function (t) { host.appendChild(row(t)); });
    if (list.length > MAX_SHOWN) {
      var more = document.createElement("button");
      more.type = "button";
      more.className = "fl-todo-more";
      more.textContent = state.more ? "Show fewer" : "Show all " + list.length;
      more.addEventListener("click", function () { state.more = !state.more; render(); });
      host.appendChild(more);
    }
    if (state.err) {
      var e = document.createElement("div");
      e.className = "fl-todo-err";
      e.textContent = state.err;
      host.appendChild(e);
    }
    renderHandled(host, hs);
  }

  return {
    // hooks: { has(title) → bool, name(title) → string, open(title),
    //          changed() — optional: the list was drawn again (Home's summary line),
    //          readOnly() — optional: true on a phone that may only answer }
    mount: function (host, hooks) { state.host = host; state.hooks = hooks; render(); fetchNow(true); },
    refresh: function () { fetchNow(false); },
    // { open, you, handled }: the person's open items (what MindFlock
    // handles for them left out), how many of them are theirs to act on
    // (needs_you, an approval wanted, a wait or check gone wrong), and how
    // many it handles.
    counts: function () {
      var list = sorted(state.items);
      return { open: list.length, you: list.filter(yours).length, handled: handled(state.items).length };
    },
    render: render,
    _sorted: sorted,
    _handled: handled,
    _waits: W,
  };
})();

if (typeof window !== "undefined") window.MindFlockHomeTodo = MindFlockHomeTodo;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockHomeTodo;
