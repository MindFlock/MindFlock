/* MindFlock phone page — several sessions at once (T-174's phone half,
 * SPEC §11 "Several at once on the phone", §5.2.1).
 *
 * Long-press a row on Home to select it, tap others to add them (a tap on a
 * picked row drops it). While something is picked a bar sits at the bottom,
 * over the Dispatch bar:
 *
 *   3 selected                                   Clear ✕
 *   Message… · Sleep · Pause · Move to · Close
 *
 * The rules are the desktop's (frontend/src/components/sidebar/
 * SelectionBar.tsx, ported word for word): each verb says under it how many
 * of the selection it applies to ("all 3", "1 of 3"), is greyed when none
 * (a tap says why: "None of them can sleep now: 2 are working"), and when
 * pressed acts on those and names the ones it skipped ("Put 1 of them to
 * sleep · api-auth and docs-refresh are working"). As on the desktop the
 * selection stays after Message, Sleep and Pause, and ends with a Close.
 *
 *   Message…   one line; Send types the same words into each. The receipt
 *              counts: "3 of 3 sessions got it", naming any that could not.
 *   Sleep      the ones that are not working go to sleep.
 *   Pause      each working one stops at the end of its turn (held here
 *              until its turn ends, then paused: nothing is lost).
 *   Move to    the computers list of one session's Move to
 *              (mobile-computers.js), for this computer's own sessions.
 *   Close      the rows go at the tap, one request closes them all
 *              (POST /api/instances/end), and one Undo brings all back. It
 *              asks first, once, when a picked session is working, asking you
 *              something, or has files nobody committed.
 *
 * Only a phone that may do more than answer gets any of this: an answer-only
 * phone's long press opens the session's sheet as before, and it is never
 * shown a verb core/phone_gate.py refuses. Long press keeps out of the way:
 * a finger that moves (a scroll) cancels it, the rows are not selectable
 * text, and Home's rows have no swipe of their own.
 *
 * mobile.js mounts it (hooks below); mobile-home.js asks it whether a row is
 * picked. Names of sessions go in as text only (textContent), never markup. */
var MindFlockSelect = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var UNDO_MS = 10000;
  var TICK_MS = 3000;

  // ---- pure rules (tests/unit/test_mobile_select.py runs these in node) ------
  function str(v) { return v == null ? "" : String(v); }
  function why(title, one, many) { return { title: title, one: one, many: many }; }
  var WORKING = ["is working", "are working"];
  var ASKING = ["is asking you", "are asking you"];
  var ASLEEP = ["is already asleep", "are already asleep"];
  var PAUSED = ["is paused", "are paused"];
  var ELSEWHERE = ["is on another computer", "are on other computers"];
  var NOT_WORKING = ["is not working", "are not working"];
  var NOT_RUNNING = ["is not running", "are not running"];
  var THEIRS = ["is someone else's", "are someone else's"];

  // What a rule needs to know of one picked session: inst is its row of GET
  // /api/instances, state its Home state id (mobile-flock.js stateOf).
  function judge(inst, state) {
    inst = inst || {};
    var un = inst.diff_stat && inst.diff_stat.uncommitted;
    return {
      title: str(inst.title),
      state: str(state),
      local: !inst.device && !inst.remote_peer && str(inst.title).indexOf("::") < 0,
      peer: !!inst.remote_peer,
      paused: inst.status === "paused",
      files: Number(un && un.files) || 0,
    };
  }
  function split(rows, skipOf) {
    var out = { apply: [], skip: [] };
    rows.forEach(function (r) {
      var s = skipOf(r);
      if (s) out.skip.push(s);
      else out.apply.push(r.title);
    });
    return out;
  }
  // Sleep: the ones that are not working (nor asking you, nor asleep).
  function sleepApplies(rows) {
    return split(rows, function (r) {
      if (r.peer) return why(r.title, THEIRS[0], THEIRS[1]);
      if (r.state === "asleep") return why(r.title, ASLEEP[0], ASLEEP[1]);
      if (r.state === "working") return why(r.title, WORKING[0], WORKING[1]);
      if (r.state === "asks") return why(r.title, ASKING[0], ASKING[1]);
      if (!r.local) return why(r.title, ELSEWHERE[0], ELSEWHERE[1]);
      if (r.paused) return why(r.title, PAUSED[0], PAUSED[1]);
      if (r.state === "offline") return why(r.title, NOT_RUNNING[0], NOT_RUNNING[1]);
      return null;
    });
  }
  // Pause: the working ones (each stops at the end of its turn).
  function pauseApplies(rows) {
    return split(rows, function (r) {
      if (r.peer) return why(r.title, THEIRS[0], THEIRS[1]);
      if (r.state !== "working") return why(r.title, NOT_WORKING[0], NOT_WORKING[1]);
      if (!r.local) return why(r.title, ELSEWHERE[0], ELSEWHERE[1]);
      if (r.paused) return why(r.title, PAUSED[0], PAUSED[1]);
      return null;
    });
  }
  // Move to: this computer's own sessions.
  function moveApplies(rows) {
    return split(rows, function (r) {
      if (r.peer) return why(r.title, THEIRS[0], THEIRS[1]);
      return r.local ? null : why(r.title, ELSEWHERE[0], ELSEWHERE[1]);
    });
  }
  // Message… and Close: every one of yours.
  function yoursApplies(rows) {
    return split(rows, function (r) { return r.peer ? why(r.title, THEIRS[0], THEIRS[1]) : null; });
  }

  function list(names) {
    return names.length === 1 ? names[0] : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }
  // "api-auth and docs-refresh are working, flaky-ci is asleep".
  function skippedLine(skip, name) {
    name = name || function (t) { return t; };
    var by = [], at = {};
    skip.forEach(function (s) {
      if (!(s.one in at)) { at[s.one] = by.length; by.push([]); }
      by[at[s.one]].push(s);
    });
    return by.map(function (g) {
      return list(g.map(function (s) { return name(s.title); })) + " " + (g.length === 1 ? g[0].one : g[0].many);
    }).join(", ");
  }
  // "None of them can sleep now: 2 are working, 1 is asleep".
  function noneLine(lead, skip) {
    var by = [], at = {};
    skip.forEach(function (s) {
      if (!(s.one in at)) { at[s.one] = by.length; by.push([]); }
      by[at[s.one]].push(s);
    });
    var parts = by.map(function (g) { return g.length + " " + (g.length === 1 ? g[0].one : g[0].many); });
    return parts.length ? lead + ": " + parts.join(", ") : lead;
  }
  // "1 of them", "all 3", "it".
  function ofThem(k, n) { return k === n ? (n === 1 ? "it" : "all " + n) : k + " of them"; }
  // Under each verb: "all 3", "1 of 3", "none".
  function countWord(k, n) { return !k ? "none" : k === n ? (n === 1 ? "" : "all " + n) : k + " of " + n; }
  function doneLine(head, skip, name) { return skip.length ? head + " \u00b7 " + skippedLine(skip, name) : head; }
  function sessionsWord(n) { return n + (n === 1 ? " session" : " sessions"); }
  function shortWhy(msg, max) {
    max = max || 80;
    var line = str(msg).split("\n")[0].trim() || "no reason given";
    return line.length > max ? line.slice(0, max - 1).trimEnd() + "\u2026" : line;
  }
  // "3 of 3 sessions got it · flaky-ci gets it when it can take it · x: why".
  function receiptText(got, total, failed, later) {
    later = later || [];
    var parts = [got + " of " + total + (total === 1 ? " session" : " sessions") + " got it"];
    if (later.length) parts.push(list(later) + (later.length === 1 ? " gets it when it can take it" : " get it when they can take it"));
    if (failed.length) parts.push(failed.map(function (f) { return f.name + ": " + shortWhy(f.why); }).join("; "));
    return parts.join(" \u00b7 ");
  }
  // "Closed 4 sessions", "Closed 3 of 4 sessions · 2 worker sessions kept running".
  function bulkEndText(verb, done, total, kept) {
    var n = done === total ? String(total) : done + " of " + total;
    return verb + " " + n + " " + (total === 1 ? "session" : "sessions") + (kept ? " \u00b7 " + kept : "");
  }
  function keptText(n) { return !n ? "" : n === 1 ? "1 worker session kept running" : n + " worker sessions kept running"; }
  // What a Close of these would lose, one line per session (the cases a
  // single Close asks about); [] when nothing.
  function closeRisks(rows, name) {
    name = name || function (t) { return t; };
    var out = [];
    rows.forEach(function (r) {
      var parts = [];
      if (r.state === "working") parts.push("is working: its turn stops");
      else if (r.state === "asks") parts.push("is asking you something: the question goes unanswered");
      if (r.files > 0) parts.push((parts.length ? "and has " : "has ") + r.files + (r.files === 1 ? " file" : " files") + " nobody committed (kept in its folder)");
      if (parts.length) out.push(name(r.title) + " " + parts.join(" "));
    });
    return out;
  }
  // The bar's verbs: label, the count under it, and why when none.
  function verbs(rows) {
    var n = rows.length;
    var a = { message: yoursApplies(rows), sleep: sleepApplies(rows), pause: pauseApplies(rows), move: moveApplies(rows), close: yoursApplies(rows) };
    var k = function (x) { return x.apply.length; };
    var none = {
      message: noneLine("None of them can take a message here", a.message.skip),
      sleep: noneLine(n === 1 ? "It can't sleep now" : "None of them can sleep now", a.sleep.skip),
      pause: noneLine(n === 1 ? "It is not working" : "None of them is working", a.pause.skip),
      move: noneLine("They run on other computers: move them there", a.move.skip),
      close: noneLine("None of them can be closed here", a.close.skip),
    };
    var LABEL = { message: "Message\u2026", sleep: "Sleep", pause: "Pause", move: "Move to", close: "Close" };
    return ["message", "sleep", "pause", "move", "close"].map(function (key) {
      return { key: key, label: LABEL[key], count: countWord(k(a[key]), n), off: !k(a[key]), why: k(a[key]) ? "" : none[key], applies: a[key] };
    });
  }

  // ---- state -----------------------------------------------------------------------
  var S = {
    hooks: {}, mounted: false, answerOnly: null, picked: [], els: null, panel: "", risks: null,
    say: "", undo: null, toastTimer: null, tick: null, pauseAt: {}, busy: false,
  };
  function hook(name) { var f = S.hooks[name]; return typeof f === "function" ? f : function () {}; }
  function nameOf(t) { return hook("name")(t) || str(t); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function button(cls, label, onClick) {
    var b = el("button", cls, label);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }
  function icon(name, size) { var H = W && W.MindFlockHome; return H && H.icon ? H.icon(name, size || 16) : el("span"); }
  function call(method, url, body) {
    var init = { method: method, headers: {} };
    if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; });
    }, function () { return { status: 0, j: {} }; });
  }
  function enc(s) { return encodeURIComponent(str(s)); }
  function errOf(res) {
    if (res.status === 0) return "your computer did not answer";
    var j = res.j || {};
    return str(j.error || j.detail || j.message) || "it answered " + res.status;
  }
  function buzz(kind) { var B = W && W.MindFlockBridge; if (B && B.haptic) B.haptic(kind); }

  // ---- mount -------------------------------------------------------------------------
  // hooks (mobile.js):
  //   name(t) inst(t) state(t)   the session's name, row and Home state id
  //   answerOnly(fn)             fn(true | false) once this phone's rights are known
  //   redraw()                   paint Home again (a row's picked look)
  //   begin(t) settled(t) refused(t)   the rows go at the tap; come back if refused
  //   poll()                     read the session list again
  //   move(titles)               open Move to for these (mobile-computers.js)
  function mount(hooks) {
    if (S.mounted || !W || !document.documentElement.classList.contains("v1")) return;
    S.mounted = true;
    S.hooks = hooks || {};
    var st = document.createElement("style");
    st.id = "ms-style";
    st.textContent = CSS;
    document.head.appendChild(st);
    build();
    hook("answerOnly")(function (only) { S.answerOnly = !!only; if (only) clear(); });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" || !S.picked.length) return;
      if (S.panel) { S.panel = ""; paint(); } else clear();
    });
  }
  function build() {
    var app = document.getElementById("app");
    if (!app) return;
    var bar = el("section", "ms-bar");
    bar.id = "ms-bar";
    bar.hidden = true;
    bar.setAttribute("aria-label", "Selected sessions");
    var toast = el("div", "ms-toast");
    toast.hidden = true;
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    app.appendChild(toast);
    app.appendChild(bar);
    S.els = { bar: bar, toast: toast };
  }

  // Whether a long press selects (a phone that may do more than answer).
  function selectable() { return S.mounted && S.answerOnly === false; }
  function selecting() { return S.picked.length > 0; }
  function picked(title) { return S.picked.indexOf(title) >= 0; }
  function pickSig() { return S.picked.join("\u0001"); }
  // A long press (start or add), or a tap while selecting (add or drop).
  function pick(title) {
    if (!selectable() || !title) return;
    var at = S.picked.indexOf(title);
    if (at >= 0) S.picked.splice(at, 1);
    else { S.picked.push(title); buzz("tap"); }
    S.panel = "";
    S.say = "";
    S.risks = null;
    changed();
  }
  function clear() {
    if (!S.picked.length && !S.panel) return;
    S.picked = [];
    S.panel = "";
    S.say = "";
    S.risks = null;
    changed();
  }
  function changed() {
    paint();
    hook("redraw")();
    watch();
  }
  // While something is picked: drop the ones that are gone, clear when Home
  // is not on screen; and the pauses that wait for a turn's end.
  function watch() {
    var need = S.picked.length || Object.keys(S.pauseAt).length;
    if (need && !S.tick) S.tick = setInterval(sweep, TICK_MS);
    if (!need && S.tick) { clearInterval(S.tick); S.tick = null; }
  }
  function sweep() {
    var home = document.getElementById("home");
    var shown = home && home.offsetParent !== null && !(W.MindFlockStack && W.MindFlockStack.isOpen && W.MindFlockStack.isOpen());
    var keep = S.picked.filter(function (t) { return !!hook("inst")(t); });
    if (!shown) keep = [];
    if (keep.length !== S.picked.length) { S.picked = keep; if (!keep.length) S.panel = ""; changed(); }
    Object.keys(S.pauseAt).forEach(function (t) {
      if (!hook("inst")(t)) { delete S.pauseAt[t]; return; }
      if (hook("state")(t) === "working") return;
      delete S.pauseAt[t];
      call("POST", "/api/instances/" + enc(t) + "/pause", {}).then(function (res) {
        if (res.status >= 300 || res.status === 0) toast("Couldn't pause " + nameOf(t) + ": " + shortWhy(errOf(res)), null, 8000);
        hook("poll")();
      });
    });
    watch();
  }
  function rows() {
    return S.picked.map(function (t) { return judge(hook("inst")(t) || { title: t }, hook("state")(t)); });
  }

  // ---- the bar -----------------------------------------------------------------------
  function paint() {
    if (!S.els) return;
    var bar = S.els.bar;
    var app = document.getElementById("app");
    if (!S.picked.length) {
      bar.hidden = true;
      bar.textContent = "";
      if (app) app.classList.remove("ms-on");
      return;
    }
    if (app) app.classList.add("ms-on");
    bar.hidden = false;
    bar.textContent = "";
    var rs = rows();
    var n = rs.length;
    var vs = verbs(rs);
    if (S.panel === "message") bar.appendChild(messagePanel(vs[0]));
    if (S.panel === "close") bar.appendChild(closePanel());
    var head = el("div", "ms-head");
    head.appendChild(el("b", "ms-count", n + " selected"));
    head.appendChild(el("span", "ms-grow"));
    var x = button("ms-clear", "Clear", clear);
    x.appendChild(icon("x", 14));
    x.setAttribute("aria-label", "Clear the selection");
    head.appendChild(x);
    bar.appendChild(head);
    var say = el("p", "ms-say", S.say);
    say.setAttribute("aria-live", "polite");
    bar.appendChild(say);
    var row = el("div", "ms-verbs");
    vs.forEach(function (v) {
      var b = button("ms-verb" + (v.off ? " ms-off" : "") + (S.panel === v.key ? " ms-open" : ""), "", function () { press(v); });
      b.setAttribute("data-verb", v.key);
      b.appendChild(el("span", "ms-verb-label", v.label));
      b.appendChild(el("span", "ms-verb-n", v.count));
      if (v.off) b.setAttribute("aria-disabled", "true");
      b.setAttribute("aria-label", v.label.replace("\u2026", "") + (v.off ? ": " + v.why : v.count ? ", " + v.count : ""));
      row.appendChild(b);
    });
    bar.appendChild(row);
  }
  function press(v) {
    if (S.busy) return;
    // Greyed: say why, do nothing.
    if (v.off) { S.say = v.why; paint(); return; }
    S.say = "";
    var a = v.applies, n = S.picked.length;
    if (v.key === "message") { S.panel = S.panel === "message" ? "" : "message"; paint(); focusField(); return; }
    if (v.key === "sleep") { sleepMany(a, n); return; }
    if (v.key === "pause") { pauseMany(a, n); return; }
    if (v.key === "move") { hook("move")(a.apply.slice()); if (a.skip.length) { S.say = skippedLine(a.skip, nameOf) + ": " + (a.skip.length === 1 ? "it stays" : "they stay"); paint(); } return; }
    if (v.key === "close") {
      var risks = closeRisks(rows().filter(function (r) { return a.apply.indexOf(r.title) >= 0; }), nameOf);
      if (risks.length) { S.panel = "close"; S.risks = risks; paint(); return; }
      closeMany(a.apply.slice());
    }
  }

  // Message…: one line, Send to each.
  function messagePanel(v) {
    var box = el("div", "ms-panel");
    var n = v.applies.apply.length;
    box.appendChild(el("p", "ms-panel-head", n === 1 ? "Write once; it gets it" : "Write once; all " + n + " get it"));
    var form = el("form", "ms-msg");
    var field = el("input", "wk-field ms-field");
    field.type = "text";
    field.setAttribute("enterkeyhint", "send");
    field.setAttribute("aria-label", "Message to " + sessionsWord(n));
    field.placeholder = "Tell them something\u2026";
    field.value = S.draft || "";
    field.addEventListener("input", function () { S.draft = field.value; send.disabled = !field.value.trim(); });
    var send = button("wk-send ms-send", "Send");
    send.type = "submit";
    send.disabled = !field.value.trim();
    form.appendChild(field);
    form.appendChild(send);
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var text = field.value.trim();
      if (!text || S.busy) return;
      field.disabled = true;
      send.disabled = true;
      send.textContent = "Sending\u2026";
      messageMany(v.applies, text);
    });
    box.appendChild(form);
    return box;
  }
  function focusField() {
    setTimeout(function () { var f = S.els && S.els.bar.querySelector(".ms-field"); if (f) f.focus(); }, 30);
  }
  function messageMany(a, text) {
    S.busy = true;
    var titles = a.apply.slice();
    Promise.all(titles.map(function (t) {
      return call("POST", "/api/instances/" + enc(t) + "/send", { text: text, dialog_safe: true }).then(function (res) {
        if (res.status >= 200 && res.status < 300) return { t: t, w: res.j && res.j.queued ? "queued" : "" };
        return { t: t, w: errOf(res) };
      });
    })).then(function (out) {
      S.busy = false;
      var got = out.filter(function (o) { return !o.w; });
      var later = out.filter(function (o) { return o.w === "queued"; });
      var failed = out.filter(function (o) { return o.w && o.w !== "queued"; });
      var text2 = receiptText(got.length, titles.length, failed.map(function (f) { return { name: nameOf(f.t), why: f.w }; }), later.map(function (o) { return nameOf(o.t); }));
      if (a.skip.length) text2 += " \u00b7 " + skippedLine(a.skip, nameOf);
      buzz(failed.length && !got.length ? "warning" : "success");
      S.draft = "";
      S.panel = "";
      toast(text2, null, failed.length || later.length ? 8000 : 5000);
      paint();
    });
  }

  function sleepMany(a, n) {
    S.busy = true;
    Promise.all(a.apply.map(function (t) {
      return call("POST", "/api/instances/" + enc(t) + "/sleep", {}).then(function (res) {
        return res.status >= 200 && res.status < 300 ? null : { name: nameOf(t), why: errOf(res) };
      });
    })).then(function (out) {
      S.busy = false;
      var failed = out.filter(Boolean);
      var k = a.apply.length - failed.length;
      var text = doneLine("Put " + ofThem(k, n) + " to sleep", a.skip, nameOf);
      if (failed.length) text += " \u00b7 couldn't put " + failed.map(function (f) { return f.name + " \u2014 " + shortWhy(f.why); }).join("; ") + " to sleep";
      toast(text, null, failed.length ? 8000 : 5000);
      hook("poll")();
      paint();
    });
  }
  function pauseMany(a, n) {
    a.apply.forEach(function (t) { S.pauseAt[t] = Date.now(); });
    var k = a.apply.length;
    toast(doneLine((k === n && n > 1 ? "All " + n : String(k)) + " will pause at the end of " + (k === 1 ? "its" : "their") + " turn", a.skip, nameOf), null, 5000);
    paint();
    watch();
    sweep();
  }

  // Close: asks first only when something would be lost.
  function closePanel() {
    var box = el("div", "ms-panel");
    var n = S.picked.length;
    box.appendChild(el("p", "ms-panel-head", n === 1 ? "Close it?" : "Close these " + n + " sessions?"));
    (S.risks || []).forEach(function (line) { box.appendChild(el("p", "ms-risk", line)); });
    box.appendChild(el("p", "ms-panel-sub", (n === 1 ? "Its branch stays" : "Their branches stay") + ", and Undo brings " + (n === 1 ? "it" : "them") + " back."));
    var btns = el("div", "ms-panel-btns");
    var keep = button("wk-qbtn", n === 1 ? "Keep it" : "Keep them", function () { S.panel = ""; S.risks = null; paint(); });
    var go = button("wk-qbtn ms-danger", n === 1 ? "Close it" : "Close " + n, function () {
      var a = verbs(rows())[4].applies;
      S.panel = "";
      S.risks = null;
      closeMany(a.apply.slice());
    });
    btns.appendChild(keep);
    btns.appendChild(go);
    box.appendChild(btns);
    setTimeout(function () { try { keep.focus(); } catch (e) { /* gone */ } }, 30);
    return box;
  }
  function closeMany(titles) {
    if (!titles.length) return;
    var local = titles.filter(function (t) { return t.indexOf("::") < 0; });
    var remote = titles.filter(function (t) { return t.indexOf("::") >= 0; });
    titles.forEach(function (t) { hook("begin")(t); });
    var said = bulkEndText("Closed", titles.length, titles.length, "");
    var closed = titles.slice();
    var request;
    var waited = [];
    // One that was waiting for a slot had not started (judge 6 daily 5): its
    // Undo puts it back in the queue; the others come back from Recently closed.
    var undo = function () {
      request.then(function () {
        reopen(closed.filter(function (t) { return waited.indexOf(t) < 0; }));
        putBack(closed.filter(function (t) { return waited.indexOf(t) >= 0; }));
      });
    };
    toast(said, undo, UNDO_MS);
    clear();
    var done = [], failed = [], kept = 0;
    var work = remote.map(function (t) {
      return call("POST", "/api/instances/" + enc(t) + "/close", {}).then(function (res) {
        if (res.status >= 200 && res.status < 300) { done.push(t); kept += (res.j.children || []).length; if (res.j.waiting) waited.push(t); }
        else failed.push({ title: t, why: errOf(res) });
      });
    });
    if (local.length) {
      work.push(call("POST", "/api/instances/end", { titles: local, wipe: false, scrub: false }).then(function (res) {
        if (res.status === 404 || res.status === 405) {
          return Promise.all(local.map(function (t) {
            return call("POST", "/api/instances/" + enc(t) + "/close", {}).then(function (r2) {
              if (r2.status >= 200 && r2.status < 300) { done.push(t); kept += (r2.j.children || []).length; if (r2.j.waiting) waited.push(t); }
              else failed.push({ title: t, why: errOf(r2) });
            });
          }));
        }
        if (res.status < 200 || res.status >= 300) { local.forEach(function (t) { failed.push({ title: t, why: errOf(res) }); }); return; }
        (res.j.ended || []).forEach(function (e) { if (e && e.title) { done.push(e.title); kept += (e.children || []).length; if (e.waiting) waited.push(e.title); } });
        Object.keys(res.j.in_use || {}).forEach(function (t) { failed.push({ title: t, why: "its folder is in use" }); });
        Object.keys(res.j.failed || {}).forEach(function (t) { failed.push({ title: t, why: str(res.j.failed[t]) }); });
        local.forEach(function (t) {
          if (done.indexOf(t) < 0 && !failed.some(function (f) { return f.title === t; })) failed.push({ title: t, why: "no answer" });
        });
      }));
    }
    request = Promise.all(work);
    request.then(function () {
      closed = titles.filter(function (t) { return done.indexOf(t) >= 0; });
      titles.forEach(function (t) { if (done.indexOf(t) >= 0) hook("settled")(t); else hook("refused")(t); });
      if (failed.length || kept) {
        var text = bulkEndText("Closed", done.length, titles.length, keptText(kept));
        if (failed.length) text += " \u00b7 still open: " + failed.map(function (f) { return nameOf(f.title) + " \u2014 " + shortWhy(f.why); }).join("; ");
        if (failed.length) buzz("warning");
        toast(text, done.length ? undo : null, UNDO_MS);
      }
    });
  }
  // Undo for one that was waiting for a slot: it waits again where it stood.
  function putBack(titles) {
    if (!titles.length) return;
    var bad = 0;
    Promise.all(titles.map(function (t) {
      return call("POST", "/api/launch-gate/" + enc(t) + "/put-back", {}).then(function (r) { if (r.status < 200 || r.status >= 300) bad += 1; });
    })).then(function () {
      var ok = titles.length - bad;
      toast((ok === 1 ? "1 session waits for a slot again" : ok + " sessions wait for a slot again") + (bad ? " \u00b7 " + bad + " could not be put back" : ""), null, 5000);
      hook("poll")();
    });
  }
  // Undo: each closed one back from Recently closed, newest entry per name.
  function reopen(titles) {
    if (!titles.length) return;
    call("GET", "/api/recently-closed").then(function (res) {
      var all = Array.isArray(res.j) ? res.j : [];
      var when = function (e) { var n = typeof e.closed_at === "number" ? e.closed_at : Date.parse(e.closed_at); return isNaN(n) ? 0 : n; };
      var ents = titles.map(function (t) {
        return all.filter(function (e) { return e && e.title === t; }).sort(function (a, b) { return when(b) - when(a); })[0];
      }).filter(Boolean);
      var bad = titles.length - ents.length;
      return Promise.all(ents.map(function (e) {
        if (e.exists === false) { bad += 1; return null; }
        return call("POST", "/api/recently-closed/" + enc(e.id) + "/reopen", {}).then(function (r) { if (r.status < 200 || r.status >= 300) bad += 1; });
      })).then(function () {
        var ok = titles.length - bad;
        toast((ok === 1 ? "Reopened 1 session" : "Reopened " + ok + " sessions") + (bad ? " \u00b7 " + bad + " could not be reopened" : ""), null, 5000);
        hook("poll")();
      });
    });
  }

  // A passing line over the bottom, with Undo when there is one.
  function toast(text, undo, ms) {
    var t = S.els && S.els.toast;
    if (!t) return;
    t.textContent = "";
    t.appendChild(el("span", "ms-toast-text", text));
    if (undo) {
      var u = button("ms-undo", "Undo", function () { t.hidden = true; undo(); });
      u.setAttribute("aria-label", "Undo: " + text);
      t.appendChild(u);
    }
    t.hidden = false;
    clearTimeout(S.toastTimer);
    S.toastTimer = setTimeout(function () { t.hidden = true; }, ms || 5000);
  }

  var CSS = [
    "html.v1 .v1-row.v1-picked { background: color-mix(in srgb, var(--accent) 16%, var(--panel)); box-shadow: inset 0 0 0 2px var(--accent); }",
    ".ms-bar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 60; display: grid; gap: var(--s1); padding: var(--s2) max(var(--s3), env(safe-area-inset-right)) calc(var(--s2) + env(safe-area-inset-bottom)) max(var(--s3), env(safe-area-inset-left)); border-top: 1px solid var(--border); background: var(--dialog); color: var(--text); box-shadow: var(--shadow-float); }",
    ".ms-bar[hidden], .ms-toast[hidden] { display: none; }",
    // Only over Home's list: gone at once on any other screen or the stack
    // (the next sweep then clears the selection itself).
    "#app[data-screen]:not([data-screen=\"home\"]) > .ms-bar, #app.v1-stacked > .ms-bar { display: none; }",
    "html.v1 #app.ms-on #home-list { padding-bottom: 168px; }",
    ".ms-head { display: flex; align-items: center; gap: var(--s2); min-height: 32px; } .ms-count { font-size: var(--fs-md); font-weight: var(--fw-semibold); } .ms-grow { flex: 1 1 auto; }",
    ".ms-clear { display: inline-flex; align-items: center; gap: 4px; min-height: 36px; padding: 0 var(--s2); border: 0; border-radius: var(--r6); background: none; color: var(--muted); font: inherit; font-size: var(--fs-sm); touch-action: manipulation; }",
    ".ms-say { margin: 0; font-size: var(--fs-sm); color: var(--muted); overflow-wrap: anywhere; } .ms-say:empty { display: none; }",
    ".ms-verbs { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 4px; }",
    ".ms-verb { display: grid; justify-items: center; align-content: center; gap: 1px; min-height: 52px; padding: 4px 2px; border: 1px solid var(--border); border-radius: var(--r8); background: transparent; color: var(--text); font: inherit; touch-action: manipulation; }",
    ".ms-verb:active { background: var(--press); } .ms-verb.ms-open { border-color: var(--accent); } .ms-off { opacity: 0.45; }",
    ".ms-verb-label { font-size: var(--fs-sm); font-weight: var(--fw-medium); white-space: nowrap; } .ms-verb-n { font-size: var(--fs-micro); color: var(--muted); min-height: 1.2em; white-space: nowrap; }",
    ".ms-panel { display: grid; gap: var(--s2); padding: var(--s2) 0 var(--s2); border-bottom: 1px solid var(--hair); }",
    ".ms-panel-head { margin: 0; font-size: var(--fs-md); font-weight: var(--fw-semibold); } .ms-panel-sub, .ms-risk { margin: 0; font-size: var(--fs-sm); color: var(--muted); overflow-wrap: anywhere; } .ms-risk { color: var(--text); }",
    ".ms-panel-btns { display: flex; justify-content: flex-end; gap: var(--s2); } .ms-danger { border-color: var(--danger); color: var(--danger-text); }",
    ".ms-msg { display: flex; gap: var(--s2); } .ms-field { flex: 1 1 auto; min-width: 0; min-height: 40px; }",
    ".ms-toast { position: fixed; left: max(var(--s3), env(safe-area-inset-left)); right: max(var(--s3), env(safe-area-inset-right)); bottom: calc(96px + env(safe-area-inset-bottom)); z-index: 65; display: flex; align-items: center; gap: var(--s2); padding: var(--s2) var(--s3); border-radius: var(--r8); background: var(--text); color: var(--bg); font-size: var(--fs-sm); box-shadow: var(--shadow-float); }",
    "html.v1 #app.ms-on .ms-toast { bottom: calc(176px + env(safe-area-inset-bottom)); }",
    ".ms-toast-text { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; } .ms-undo { flex: none; min-height: 36px; padding: 0 var(--s3); border: 0; border-radius: var(--r6); background: none; color: inherit; font: inherit; font-weight: var(--fw-semibold); text-decoration: underline; text-underline-offset: 2px; touch-action: manipulation; }",
  ].join("\n");

  return {
    mount: mount, selectable: selectable, selecting: selecting, picked: picked, pick: pick, clear: clear, pickSig: pickSig,
    // the pure rules, for the tests
    judge: judge, sleepApplies: sleepApplies, pauseApplies: pauseApplies, moveApplies: moveApplies, yoursApplies: yoursApplies,
    skippedLine: skippedLine, noneLine: noneLine, ofThem: ofThem, countWord: countWord, doneLine: doneLine,
    receiptText: receiptText, bulkEndText: bulkEndText, keptText: keptText, closeRisks: closeRisks, verbs: verbs,
  };
})();

if (typeof window !== "undefined") window.MindFlockSelect = MindFlockSelect;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockSelect;
