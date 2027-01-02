/* MindFlock phone page — Home (HOME-DESIGN.md step 8, layout A, the Thread).
 *
 * The phone opens on Home: the same thread as the desktop's Home pane, one
 * column, oldest first, opening at the newest: each thing typed in Home,
 * Ctrl+P, + New or here, whole, and under it every place a part went
 * (session and computer) with its state and the router's one-line why. What
 * needs you is above it: the server's one list (GET /api/decisions, read by
 * mobile-home.js), its count — the pill's — and its first cards, each
 * opening the stack at that card; no keyboard hints anywhere here. The
 * field at the bottom is the desktop's: Best place · New session · Ask Home
 * (Ask Home only while Home's agent is on), Send.
 *
 * Read from the server as it is (HOME-API.md v1): GET /api/home, kept
 * current by WS /api/home/live; a held part's places come from the server
 * (`choices`, each with its reason), never made up here. Sends: POST
 * /api/home/say (via "phone"); a part's Undo, Send again and a held part's
 * pick: POST /api/home/leg; New session: POST /api/home/plan, then POST
 * /api/home/start; Home's agent's question to close, delete, merge or push:
 * POST /api/home/confirm, on a person's press only.
 *
 * "‹ Sessions" goes to the list (mobile-home.js); the list's "Tell your
 * agents anything…" bar comes back here (mobile-dispatch.js asks this file
 * first). A session's question opens the session (hooks.open, mobile.js),
 * where the phone answers it. An answer-only phone (core/phone_gate.py)
 * reads Home and gets no field.
 *
 * Every string from a session, the router or the model goes in as text
 * (textContent), never as markup. The pure rules run under node
 * (tests/unit/test_mobile_thread.py). */
var MindFlockThread = (function () {
  "use strict";

  var LIMIT = 300;
  var HELD_MAX = 4;
  //: Cards of what needs you shown on Home before "and N more".
  var NEEDS_ROWS = 5;
  //: How often an open Home looks at that list again.
  var NEEDS_MS = 1500;

  // ---- pure rules --------------------------------------------------------------

  /** THE count in words (GET /api/decisions `count`, the number the
   * desktop's tab, the sidebar and the phone's pill say): "3 need you". */
  function needsWords(n) {
    return n + (n === 1 ? " needs you" : " need you");
  }
  /** What needs you on Home's first screen (judge fault 1): the server's one
   * list (Home's own questions are cards on it), its count, the first
   * `max` cards as rows ({id, what, who}) and "and N more". Pure. */
  function needsRows(body, max) {
    var n = body && typeof body.count === "number" ? body.count : 0;
    var cards = (body && body.cards) || [];
    var rows = cards.slice(0, max).map(function (c) {
      var t = c.session && c.session.title ? String(c.session.title) : "";
      return { id: String(c.id || ""), what: String(c.headline || c.short || ""), who: t || String(c.subject || "") };
    });
    var more = n - rows.length;
    return { count: n, rows: rows, more: more > 0 ? "and " + more + " more" : "" };
  }
  function needsYou(e) {
    return !!e && e.state === "needs_you";
  }
  /** Entries merged by id, oldest first; never drops one the server did not
   * say is gone. */
  function mergeEntries(have, incoming) {
    if (!incoming || !incoming.length) return have;
    var at = {};
    have.forEach(function (e, i) { at[e.id] = i; });
    var out = have.slice();
    var added = [];
    incoming.forEach(function (e) {
      if (at[e.id] === undefined) added.push(e);
      else out[at[e.id]] = e;
    });
    if (!added.length) return out;
    return out.concat(added).sort(function (a, b) { return a.at - b.at; });
  }
  function applyLive(page, msg) {
    if (!page || !msg) return page;
    var p = Object.assign({}, page);
    if (msg.type === "entry" && msg.entry) p.entries = mergeEntries(page.entries, [msg.entry]);
    else if (msg.type === "gone") {
      var gone = {};
      (msg.ids || []).forEach(function (id) { gone[id] = 1; });
      p.entries = page.entries.filter(function (e) { return !gone[e.id]; });
    } else if (msg.type === "host" && msg.host) p.host = msg.host;
    else if (msg.type === "agent" && msg.agent) p.agent = msg.agent;
    return p;
  }
  /** A waiting part's going time, from seconds_left as it arrives now. */
  function stampEntry(e, nowMs) {
    var now = (nowMs == null ? Date.now() : nowMs) / 1000;
    if (!e || !e.legs) return e;
    var any = e.legs.some(function (l) { return l.state === "waiting" && l.seconds_left != null; });
    if (!any) return e;
    return Object.assign({}, e, {
      legs: e.legs.map(function (l) {
        return l.state === "waiting" && l.seconds_left != null ? Object.assign({}, l, { goes_at: now + l.seconds_left }) : l;
      }),
    });
  }
  /** A computer's name as the desktop says it (components/home/homeApi
   * computerWords): without a Mac's ".local", so one computer has one name. */
  function computerWords(name) {
    return String(name || "").replace(/\.local$/i, "");
  }
  function placeWords(session, computer, here) {
    var where = computer ? computerWords(computer) + (here ? " (this one)" : "") : "";
    if (session && where) return session + " · " + where;
    return session || where;
  }
  /** Where a part went, in words. */
  function legPlace(leg) {
    switch (leg.kind) {
      case "home": return "Home's agent";
      case "new":
        return leg.session
          ? placeWords(leg.session, leg.computer, leg.this_computer)
          : "A new session" + (leg.computer ? " on " + computerWords(leg.computer) + (leg.this_computer ? " (this one)" : "") : "");
      case "idea": return "Kept as an idea";
      case "schedule": return "Scheduled";
      case "ticket": return "A ticket";
      case "remind": return "A reminder";
      default: return placeWords(leg.session, leg.computer, leg.this_computer);
    }
  }
  /** The session's state word, the words table's (frontend/src/words). */
  function sessionWord(s) {
    switch (s) {
      case "working": return "Working" /*w:state.working*/;
      case "asks": return "Asks you" /*w:state.asks*/;
      case "idle": return "Idle" /*w:state.idle*/;
      case "asleep": return "Asleep" /*w:state.asleep*/;
      case "done": return "Review it" /*w:state.review*/;
      case "closed": return "Agent closed" /*w:state.offline*/;
      default: return "";
    }
  }
  /** What a part says while it is still on its way. */
  function legMoving(leg, nowMs) {
    var now = (nowMs == null ? Date.now() : nowMs) / 1000;
    if (leg.state === "later") return "waits for " + (computerWords(leg.computer) || "its computer");
    if (leg.state === "stopping") return (leg.undo && leg.undo.words) || "";
    if (leg.state === "waiting") {
      var left = leg.goes_at ? Math.max(0, Math.ceil(leg.goes_at - now)) : Math.ceil(leg.seconds_left || 0);
      return left > 0 ? "goes in " + left + " s" : "going now";
    }
    if (leg.state === "sending") return "sending…";
    if (leg.state === "undoing") return "taking it back…";
    if (leg.state === "queued") return leg.this_computer ? "in its queue" : "in its queue there";
    if (leg.state === "undone") return "taken back";
    return "";
  }
  /** A part that went well and needs nothing: two lines, the words then
   * "api-auth on laptop · working". */
  function legWell(leg) {
    return (leg.state === "sent" || leg.state === "queued") && leg.kind !== "home" && !leg.asking && !leg.error && !startStalled(leg);
  }
  /** A Start right route whose agent never began its first stop: "<name>
   * has not started: …" (start.stalled) and what to do, as the desktop
   * says it (StartRight's startRouteWords): never "idle". */
  function startStalled(leg) {
    return !!(leg.start && leg.start.step === "started" && leg.start.stalled);
  }
  function wellLine(leg) {
    if (leg.state === "undone") return goneWords(leg);
    var where = leg.session ? leg.session + (leg.computer ? " on " + computerWords(leg.computer) : "") : legPlace(leg);
    var state = (sessionWord(leg.session_state) || legMoving(leg)).toLowerCase();
    return state ? where + " · " + state : where;
  }
  /** A part taken back says what became of it, in the server's words, as the
   * desktop's thread does (HomeThread "gone"): "Back in the box: it never
   * went anywhere." (u10: the phone read "Kept as an idea · taken back" for
   * words that went nowhere and were back in the field). */
  function goneWords(leg) {
    return (leg.undo && leg.undo.words) || "Taken back.";
  }
  /** A held part's places, best first: at most four, each with its reason. */
  function heldChoices(leg) {
    return (leg && leg.choices ? leg.choices : []).slice(0, HELD_MAX);
  }
  function askingWords(asking) {
    var t = asking && typeof asking.text === "string" ? asking.text.trim() : "";
    return t || "Asks you something";
  }
  /** The buttons a part offers, from the server's state only. */
  function legActions(leg) {
    var out = [];
    if (leg.state === "held") {
      // Its places are the buttons; its Undo puts the words back in the box
      // (it goes nowhere yet).
      if (leg.undo && leg.undo.can) out.push({ id: "undo", label: "Take it back" });
      return out;
    }
    if (leg.state === "waiting" && leg.undo && leg.undo.can) out.push({ id: "undo", label: "Undo" });
    if (sendsNow(leg)) out.push({ id: "now", label: "Send now" });
    if (leg.state === "failed") out.push({ id: "again", label: "Send again" });
    if (leg.asking && leg.session) out.push({ id: "answer", label: "Answer", primary: true });
    if (leg.session && leg.state !== "undone" && leg.kind !== "home") out.push({ id: "open", label: "Open" });
    return out;
  }
  /** Home's agent's reply, while it works on it (the desktop's homeApi). */
  function replyOpen(r) { return !!r && (r.state === "waking" || r.state === "answering"); }
  /** The time so far beside the live line: nothing under 5 s, then "12 s",
   * "1 min 5 s". */
  function elapsedWords(sinceS, nowMs) {
    if (!sinceS) return "";
    var s = Math.max(0, Math.floor((nowMs == null ? Date.now() : nowMs) / 1000 - sinceS));
    if (s < 5) return "";
    if (s < 60) return s + " s";
    var m = Math.floor(s / 60);
    return m + " min" + (s % 60 ? " " + (s % 60) + " s" : "");
  }
  /** The one line an open reply shows: the server's word for what the agent
   * does now (from its transcript, never made up here). */
  function replyLine(r, homeOff) {
    if (r.state === "waiting") return homeOff ? "Waits for Home's computer to be back." : "Home's agent has it next.";
    if (r.state === "off") return "Questions for Home's agent wait for its computer.";
    if (!replyOpen(r)) return "";
    if (homeOff) return "Home's computer is off: the answer comes when it is back.";
    if (r.now) return r.now;
    return r.state === "waking" ? "Waking Home's agent…" : "Working on an answer";
  }
  function tookWords(took) {
    if (took == null || !(took >= 0)) return "";
    var s = Math.round(took);
    return s < 60 ? "Took " + s + " s" : "Took " + Math.floor(s / 60) + " min" + (s % 60 ? " " + (s % 60) + " s" : "");
  }
  /** The words cut at each Shared files code (`file:2wt2`; "file:line" stays
   * words), as the desktop's HomeFiles does: [{text, code?}]. */
  function codeParts(text) {
    var out = [], at = 0, m;
    var re = /(?<![A-Za-z0-9_./:@-])(?:file|hub)(?:@([A-Za-z0-9][A-Za-z0-9-]{0,62}))?:([A-Za-z0-9]{4,8})(?![A-Za-z0-9_])/gi;
    text = String(text || "");
    while ((m = re.exec(text))) {
      if (!/^hub/i.test(m[0]) && !/^[a-hjkmnp-z2-9]{4,8}$/i.test(m[2])) continue;
      if (m.index > at) out.push({ text: text.slice(at, m.index) });
      out.push({ text: m[0], code: (m[1] ? "file@" + m[1].toLowerCase() + ":" : "file:") + m[2].toLowerCase() });
      at = m.index + m[0].length;
    }
    if (at < text.length) out.push({ text: text.slice(at) });
    return out;
  }
  /** A code's chip: its name (the server's, from the entry's files) and, for
   * a picture here, its small picture; it opens the file. */
  function fileChip(code, files) {
    var f = (files || []).filter(function (x) { return x && x.code === code; })[0];
    var local = /^file:([a-z0-9]+)$/.exec(code);
    if (!f || !f.name) {
      var gone = el("span", "hth-file is-unknown", code + " · not in Shared files");
      return gone;
    }
    var url = local ? "/api/hub/items/" + encodeURIComponent(local[1]) + "/raw" : "";
    var a = el(url ? "a" : "span", "hth-file");
    if (url) { a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; }
    if (url && f.kind === "image") {
      var img = el("img", "hth-file-thumb");
      img.src = url;
      img.alt = "";
      a.appendChild(img);
    }
    a.appendChild(el("span", "", f.name));
    return a;
  }
  function textWithFiles(cls, text, files) {
    var n = el("div", cls);
    codeParts(text).forEach(function (p) {
      n.appendChild(p.code ? fileChip(p.code, files) : document.createTextNode(p.text));
    });
    return n;
  }
  /** A part waiting out its 5 s goes at once on Send now (not a group's line). */
  function sendsNow(leg) { return leg.state === "waiting" && !!leg.batch && !leg.run; }
  /** "Close 3", "Merge invoice-pdf". */
  function confirmButton(c) {
    var verb = c.act === "close" ? "Close" : c.act === "delete" ? "Delete" : c.act === "merge" ? "Merge" : "Push";
    return verb + " " + (c.targets.length === 1 ? c.targets[0].session : String(c.targets.length));
  }
  /** Words taken back by Undo, above the words in the field now. */
  function withGivenBack(words, field) {
    if (!words) return field;
    if (!String(field || "").trim()) return words;
    return field.indexOf(words) >= 0 ? field : words + "\n" + field;
  }
  /** The field's choices: Ask Home only while Home's agent is on. */
  function fieldModes(agent) {
    var all = [["auto", "Best place"], ["new", "New session"], ["ask", "Ask Home"]];
    return all.filter(function (m) { return m[0] !== "ask" || !!(agent && agent.enabled); });
  }
  function placeholder(mode) {
    if (mode === "new") return "What should the new session do?";
    if (mode === "ask") return "Ask about your sessions and computers";
    return "Say what you want done";
  }
  /** + New's button: what one press does. */
  function planButton(items) {
    var fresh = items.filter(function (i) { return i.action === "new"; }).length;
    var cont = items.length - fresh;
    if (!items.length) return "Start";
    if (!cont) return fresh === 1 ? "Start" : "Start " + fresh;
    var there = cont === 1 ? "send 1 to a session that fits" : "send " + cont + " to sessions that fit";
    if (!fresh) return cont === 1 ? "Continue there" : "Send " + cont + " to sessions that fit";
    return "Start " + fresh + ", " + there;
  }
  function planStops(items) {
    var out = [];
    items.forEach(function (i) { if (i.action === "new") out = out.concat(i.stops || []); });
    return out;
  }
  function startItems(items) {
    return items.map(function (it) {
      var fit = it.fits && it.fits[0];
      if (it.action === "continue" && fit) return { line: it.line, action: "continue", to: fit.title, computer: fit.computer };
      return {
        line: it.line, action: "new", repo: it.repo ? it.repo.path : "",
        computer: it.computer && !it.computer.this_computer ? it.computer.name : "",
        name: it.name, agent: it.agent, route: it.route ? it.route.id : "", options: {},
      };
    });
  }
  /** The plan with the person's changes on it, kept by line (the desktop's
   * newPlan.ts withChanges): a project chosen by hand, No project included,
   * marks the card repo_picked and drops the server's plain-folder stop. */
  function applyChanges(items, changes) {
    return (items || []).map(function (it) {
      var c = changes && changes[it.line];
      if (!c) return it;
      var out = Object.assign({}, it, c);
      if (out.action === "continue" && !(it.fits && it.fits.length)) out.action = "new";
      if (c.repo !== undefined) {
        out.stops = (it.stops || []).filter(function (x) { return x.kind !== "plain_folder"; });
        out.repo_picked = true;
      }
      return out;
    });
  }
  /** New cards with no project from the server and none picked: "Pick a
   * project", and Start waits (newPlan.ts projectWaits). */
  function projectWaits(items) {
    return (items || []).filter(function (i) { return i.action === "new" && !i.repo && !i.repo_picked; });
  }
  var CHOOSE_FOLDER = "Choose a folder\u2026";
  function projectWord(it) {
    return it.repo ? it.repo.name : it.repo_picked ? "No project" : "Pick a project";
  }
  function computerWord(it) {
    return it.computer && !it.computer.this_computer ? it.computer.name : "This computer";
  }
  /** The project sheet's rows: the card's project, the recent ones (its best
   * guesses, at most 8), then No project. */
  function repoChoices(recent, it) {
    var out = [];
    var home = recent && recent.home ? String(recent.home).replace(/\/+$/, "") : "";
    var short = function (p) { return home && p.indexOf(home + "/") === 0 ? "~" + p.slice(home.length) : p; };
    if (it.repo) out.push({ label: it.repo.name, sub: it.repo.why || short(it.repo.path || ""), repo: { path: it.repo.path, name: it.repo.name }, on: true });
    ((recent && recent.repos) || []).filter(function (r) { return r && r.path && (!it.repo || r.path !== it.repo.path); }).slice(0, 8).forEach(function (r) {
      out.push({ label: r.name || r.path, sub: short(r.path), repo: { path: r.path, name: r.name || r.path }, on: false });
    });
    out.push({ label: "No project", sub: "", repo: null, on: !it.repo && !!it.repo_picked });
    return out;
  }
  /** The computer sheet's rows: those that can start sessions; an off one
   * stays in the list, not pressable. */
  function computerChoices(computers, it) {
    var now = it.computer ? it.computer.name : "";
    return (computers || []).filter(function (c) { return c && c.can_host !== false; }).map(function (c) {
      return { label: c.this_computer ? "This computer" : c.name, sub: c.on === false ? "off now" : "", name: c.name, this_computer: !!c.this_computer, off: c.on === false, on: c.name === now };
    });
  }
  /** A session's name as typed: spaces become dashes, "" keeps the old one. */
  function cleanName(v) { return String(v || "").trim().replace(/\s+/g, "-"); }
  /** What goes with a send: each attached file's name and its path in Shared
   * files (routes/home.py adds the paths to what the agent reads). */
  function sendFiles(files) {
    return (files || []).map(function (f) { return { name: f.name, path: f.path || f.ref || "" }; });
  }
  /** A part's words as Home shows them: the paths of the entry's files,
   * which the server adds for the agent, left out (the entry says "With …"). */
  function legWords(text, files) {
    var t = String(text || "");
    (files || []).forEach(function (f) { if (f && f.path) t = t.split(f.path).join(""); });
    return t.replace(/[ \t]+\n/g, "\n").replace(/\n{2,}/g, "\n").trim();
  }
  /** The asking leg whose card is drawn under its entry: the one chosen
   * (Answer, or stepped to) while it still asks, else the newest. One at a
   * time, so the stack's guard knows which card is on screen. */
  function answerTarget(entries, want) {
    var keys = [];
    (entries || []).forEach(function (e) {
      (e.legs || []).forEach(function (l) { if (l.asking && l.session) keys.push(e.id + "/" + l.id); });
    });
    if (want && keys.indexOf(want) >= 0) return want;
    return keys.length ? keys[keys.length - 1] : "";
  }
  /** A new card's line: "acme-api · mac-mini · claude". */
  function newCardLine(it) {
    var parts = [projectWord(it)];
    parts.push(it.computer && !it.computer.this_computer ? it.computer.name : "This computer");
    if (it.agent) parts.push(it.agent);
    if (it.route && it.route.label) parts.push(it.route.label);
    return parts.join(" · ");
  }
  function fromWords(e) {
    var via = e.from && e.from.via;
    var how = via === "quick" ? "Ctrl+P" : via === "new" ? "In New" : via === "phone" ? "From the phone" : "";
    var where = e.from && !e.from.this_computer && e.from.computer ? "on " + computerWords(e.from.computer) : "";
    return [how, where].filter(Boolean).join(" · ");
  }
  function clockWords(at) {
    var d = new Date(at * 1000);
    var h = d.getHours();
    var m = d.getMinutes();
    return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " am" : " pm");
  }
  function newRequestId() {
    var c = typeof crypto !== "undefined" ? crypto : null;
    if (c && c.randomUUID) return c.randomUUID().replace(/-/g, "").slice(0, 20);
    return (Date.now().toString(36) + Math.random().toString(36).slice(2, 12)).slice(0, 20);
  }

  // ---- state ---------------------------------------------------------------------
  var T = {
    page: null, ok: false, canSend: false, open: false, els: null, sock: null, retry: 0, dropped: false,
    mode: "auto", plan: null, planTimer: 0, planCtl: null, starting: false, err: "", busy: {},
    current: null, tick: 0, pending: [],
    // Entries whose "How it got this" is open.
    how: {},
    // + New's cards: the person's changes by line; the recent projects.
    changes: {}, recent: null, sheet: null,
    // Attached files ({name, path, ref, thumb}), uploads under way, the mic.
    files: [], attaching: 0, rec: null, listening: false,
    // The asking leg whose card the stack draws under its entry.
    answering: "", abFor: "", abHost: null,
  };
  var HOOKS = { open: null };
  function hooks(h) { HOOKS.open = h && h.open || null; }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function button(cls, label, onClick) {
    var b = el("button", cls, label);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }
  function icon(name, size) {
    var H = window.MindFlockHome;
    return H && H.icon ? H.icon(name, size || 16) : el("span");
  }
  function call(method, url, body) {
    var init = { method: method, headers: {} };
    if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error((j && (j.words || j.error)) || ("The server said " + r.status)); e.status = r.status; e.body = j; throw e; }
        return j;
      });
    });
  }

  // ---- the data --------------------------------------------------------------------
  function read() {
    return call("GET", "/api/home?limit=" + LIMIT).then(function (p) {
      var now = Date.now();
      p.entries = (p.entries || []).map(function (e) { return stampEntry(e, now); });
      T.page = p;
      paint();
      return p;
    });
  }
  function put(entry) {
    if (!T.page || !entry) return;
    T.page = applyLive(T.page, { type: "entry", entry: stampEntry(entry) });
    paint();
  }
  function connect() {
    if (T.sock || typeof WebSocket === "undefined") return;
    var s = new WebSocket((location.protocol === "https:" ? "wss" : "ws") + "://" + location.host + "/api/home/live");
    T.sock = s;
    s.onopen = function () { if (T.dropped) read().catch(function () {}); T.dropped = false; };
    s.onmessage = function (ev) {
      var msg;
      try { msg = JSON.parse(String(ev.data)); } catch (e) { return; }
      if (msg && msg.type === "entry") msg = { type: "entry", entry: stampEntry(msg.entry) };
      T.page = applyLive(T.page, msg);
      paint();
    };
    s.onclose = function () {
      if (T.sock === s) T.sock = null;
      T.dropped = true;
      clearTimeout(T.retry);
      T.retry = setTimeout(connect, 3000);
    };
  }

  // ---- doing -----------------------------------------------------------------------
  function say(text) {
    var request_id = newRequestId();
    var one = { request_id: request_id, text: text, mode: T.mode === "new" ? "auto" : T.mode, state: "sending", files: T.files };
    T.files = [];
    T.pending = T.pending.filter(function (x) { return x.request_id !== request_id; }).concat([one]);
    paint();
    go(one);
  }
  function go(one) {
    one.state = "sending";
    paint();
    call("POST", "/api/home/say", { text: one.text, mode: one.mode, here: "", files: sendFiles(one.files), via: "phone", request_id: one.request_id }).then(function (j) {
      T.pending = T.pending.filter(function (x) { return x.request_id !== one.request_id; });
      put(j.entry);
    }, function (err) {
      one.state = "failed";
      one.error = err.message;
      paint();
    });
  }
  function legAct(entry, leg, body, after) {
    var key = entry.id + "/" + leg.id;
    if (T.busy[key]) return;
    T.busy[key] = true;
    paint();
    call("POST", "/api/home/leg", Object.assign({ entry: entry.id, leg: leg.id }, body)).then(function (j) {
      delete T.busy[key];
      put(j.entry);
      if (after) after();
    }, function (err) {
      delete T.busy[key];
      T.err = err.message;
      paint();
    });
  }
  /** Stop: a person's press (never a script's); Home's agent's turn ends. */
  function stopReply(entry, ev) {
    if (!ev || ev.isTrusted === false) return;
    var key = entry.id + "/stop";
    if (T.busy[key]) return;
    T.busy[key] = true;
    paint();
    call("POST", "/api/home/stop", { entry: entry.id }).then(function (j) {
      delete T.busy[key];
      put(j.entry);
    }, function (err) {
      delete T.busy[key];
      T.err = err.message;
      paint();
    });
  }
  function confirm(entry, c, yes, ev) {
    // A press of the person's own, never a script's.
    if (!ev || ev.isTrusted === false) return;
    call("POST", "/api/home/confirm", { entry: entry.id, confirm: c.id, yes: yes }).then(function (j) { put(j.entry); }, function (err) { T.err = err.message; paint(); });
  }
  function openSession(leg) {
    var title = leg.this_computer || !leg.computer ? leg.session : leg.computer + "::" + leg.session;
    if (HOOKS.open && title) { hide(); HOOKS.open(title); }
  }
  function giveBack(words) {
    if (!T.els) return;
    T.els.field.value = withGivenBack(words, T.els.field.value);
    planSoon();
  }

  // New session: the plan for the field's words, read again as they change.
  function planSoon() {
    clearTimeout(T.planTimer);
    var t = T.els ? T.els.field.value.trim() : "";
    if (T.mode !== "new" || !t || t.charAt(0) === "@") { T.plan = null; paintField(); return; }
    T.planTimer = setTimeout(function () {
      if (T.planCtl && T.planCtl.abort) T.planCtl.abort();
      var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
      T.planCtl = ctl;
      fetch("/api/home/plan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: t }), signal: ctl ? ctl.signal : undefined })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (p) { if (p && Array.isArray(p.items)) { T.plan = p.items; paintField(); } })
        .catch(function () { /* off line or aborted: the last plan stays */ });
    }, 250);
  }
  function shownPlan() { return T.plan ? applyChanges(T.plan, T.changes) : null; }
  function start(anyway) {
    var t = T.els.field.value.trim();
    var items = shownPlan();
    if (!items || !items.length || T.starting || planStops(items).length || projectWaits(items).length) return;
    T.starting = true;
    T.err = "";
    paintField();
    var body = { text: t, via: "new", request_id: newRequestId(), items: startItems(items) };
    if (T.files.length) body.files = sendFiles(T.files);
    if (anyway) body.start_anyway = true;
    call("POST", "/api/home/start", body).then(function (j) {
      T.starting = false;
      T.plan = null;
      T.changes = {};
      T.files = [];
      T.els.field.value = "";
      put(j.entry);
      paintField();
    }, function (err) {
      T.starting = false;
      T.err = err.message;
      T.memory = !!(err.status === 409 && err.body && err.body.memory_confirm);
      paintField();
    });
  }
  function send() {
    var t = T.els.field.value.trim();
    if (!t || T.attaching) return;
    if (T.mode === "new" && t.charAt(0) !== "@") return start(false);
    say(t);
    T.els.field.value = "";
    paintField();
  }

  // ---- the paperclip and the mic: Dispatch's own code (mobile-dispatch.js) ----
  function attach(files) {
    var D = window.MindFlockDispatch;
    var list = Array.prototype.slice.call(files || []);
    if (!list.length || !D || !D.upload) return Promise.resolve();
    T.attaching += list.length;
    T.err = "";
    paintField();
    var chain = Promise.resolve();
    list.forEach(function (f) {
      chain = chain.then(function () {
        return D.upload(f).then(function (it) {
          var img = /^image\//.test(f.type || "") && typeof URL !== "undefined" && URL.createObjectURL ? URL.createObjectURL(f) : "";
          T.files.push({ name: it.name || f.name || "photo", path: it.path || "", ref: it.ref || "", thumb: img });
        }, function (err) { T.err = err.message; }).then(function () { T.attaching -= 1; paintField(); });
      });
    });
    return chain;
  }
  function canSpeak() { var D = window.MindFlockDispatch; return !!(D && D.canSpeak && D.canSpeak()); }
  function mic() {
    var D = window.MindFlockDispatch;
    if (T.rec) { T.rec.stop(); return; }
    if (!D || !D.startSpeech) return;
    T.rec = D.startSpeech(function (words) {
      var f = T.els.field;
      words = String(words || "").trim();
      if (!words) return;
      f.value = (f.value.trim() ? f.value.replace(/\s*$/, " ") : "") + words;
      planSoon();
      paintField();
    }, function (on) {
      T.listening = on;
      if (!on) T.rec = null;
      paintField();
    });
  }
  // Text shared to the page (the share sheet): into the field, not sent.
  function prefill(text, note) {
    if (!show()) return false;
    if (text) T.els.field.value = withGivenBack(String(text), T.els.field.value);
    if (note) T.err = String(note);
    planSoon();
    paintField();
    return true;
  }

  // ---- + New's sheets: project, computer, name, each a press on the card ----
  function sheet(title, fill) {
    closeSheet();
    var layer = el("div", "hth-layer");
    layer.addEventListener("click", closeSheet);
    var sh = el("div", "hth-sheet");
    sh.setAttribute("role", "dialog");
    sh.setAttribute("aria-label", title);
    sh.appendChild(el("b", "hth-sheet-title", title));
    fill(sh);
    sh.appendChild(button("hth-sheet-row is-quiet", "Cancel", closeSheet));
    T.els.box.appendChild(layer);
    T.els.box.appendChild(sh);
    T.sheet = { layer: layer, sh: sh };
  }
  function closeSheet() {
    if (!T.sheet) return;
    T.sheet.layer.remove();
    T.sheet.sh.remove();
    T.sheet = null;
  }
  function sheetRow(r, onPick) {
    var b = button("hth-sheet-row" + (r.on ? " is-on" : ""), "", onPick);
    b.appendChild(el("b", "", r.label));
    if (r.sub) b.appendChild(el("span", "hth-why", r.sub));
    if (r.on) b.setAttribute("aria-current", "true");
    return b;
  }
  function change(line, c) {
    T.changes[line] = Object.assign({}, T.changes[line], c);
    closeSheet();
    paintField();
  }
  function readRecent() {
    return call("GET", "/api/repos/recent").then(function (j) { T.recent = j || { repos: [] }; }, function () { T.recent = T.recent || { repos: [] }; });
  }
  function projectSheet(it) {
    sheet("Project", function (sh) {
      sh.appendChild(el("div", "hth-why", it.line));
      var list = el("div", "hth-sheet-list");
      sh.appendChild(list);
      var draw = function () {
        list.textContent = "";
        repoChoices(T.recent, it).forEach(function (r) { list.appendChild(sheetRow(r, function () { change(it.line, { repo: r.repo }); })); });
        if (!T.recent) list.appendChild(el("div", "hth-why", "Reading your projects\u2026"));
        // Any folder, not only the recent ones (the newcomer walk, P1): the
        // folders read are this computer's, so only for a start here.
        if (!it.computer || it.computer.this_computer)
          list.appendChild(sheetRow({ label: CHOOSE_FOLDER, sub: "Any folder on this computer" }, function () { folderSheet(it, ""); }));
      };
      draw();
      if (!T.recent) readRecent().then(function () { if (T.sheet) draw(); });
    });
  }
  /** The phone's folder picker (GET /api/browse): a tap opens a folder,
   * "Use this folder" picks the one open. A plain folder is fine: the
   * server sets it up. */
  function folderSheet(it, start) {
    sheet("Choose a folder", function (sh) {
      var cur = null;
      var where = el("div", "hth-why hth-folder-where", "");
      sh.appendChild(where);
      var use = button("hth-sheet-row is-primary", "Use this folder", function () {
        if (cur) change(it.line, { repo: { path: cur.path, name: folderName(cur.path) } });
      });
      use.disabled = true;
      sh.appendChild(use);
      var list = el("div", "hth-sheet-list");
      sh.appendChild(list);
      var go = function (p) {
        list.textContent = "";
        list.appendChild(el("div", "hth-why", "Reading\u2026"));
        call("GET", "/api/browse" + (p ? "?path=" + encodeURIComponent(p) : "")).then(function (j) {
          if (!T.sheet) return;
          cur = j;
          use.disabled = false;
          where.textContent = homeShort(j.path);
          list.textContent = "";
          if (j.parent) list.appendChild(sheetRow({ label: "\u2039 Up", sub: homeShort(j.parent) }, function () { go(j.parent); }));
          (j.entries || []).forEach(function (e) {
            list.appendChild(sheetRow({ label: e.name + " \u203a", sub: e.is_git ? "a project" : "" }, function () { go(e.path); }));
          });
          if (!(j.entries || []).length) list.appendChild(el("div", "hth-why", "No folders inside."));
        }, function (err) {
          if (!T.sheet) return;
          list.textContent = "";
          list.appendChild(el("div", "hth-why", "Couldn't read that folder: " + ((err && err.message) || "it is not there")));
        });
      };
      go(start || "");
    });
  }
  function folderName(p) {
    var parts = String(p || "").replace(/\/+$/, "").split("/");
    return parts[parts.length - 1] || String(p || "");
  }
  function homeShort(p) {
    var home = T.recent && T.recent.home ? String(T.recent.home).replace(/\/+$/, "") : "";
    p = String(p || "");
    return home && (p === home || p.indexOf(home + "/") === 0) ? "~" + p.slice(home.length) : p;
  }
  function computerSheet(it) {
    sheet("Computer", function (sh) {
      sh.appendChild(el("div", "hth-why", it.line));
      var list = el("div", "hth-sheet-list");
      computerChoices(T.page && T.page.host && T.page.host.computers, it).forEach(function (c) {
        var b = sheetRow(c, function () { change(it.line, { computer: { name: c.name, this_computer: c.this_computer } }); });
        b.disabled = c.off;
        list.appendChild(b);
      });
      sh.appendChild(list);
    });
  }
  function nameSheet(it) {
    sheet("The session's name", function (sh) {
      var inp = el("input", "hth-sheet-input");
      inp.value = it.name || "";
      inp.setAttribute("aria-label", "The session's name");
      inp.autocapitalize = "off";
      var keep = function () { var n = cleanName(inp.value); if (n && n !== it.name) change(it.line, { name: n }); else closeSheet(); };
      inp.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); keep(); } });
      sh.appendChild(inp);
      sh.appendChild(button("hth-sheet-row is-primary", "Keep this name", keep));
      setTimeout(function () { inp.focus(); }, 0);
    });
  }

  // ---- drawing -----------------------------------------------------------------------
  function build() {
    var box = el("section", "hth hidden");
    box.id = "hth";
    box.setAttribute("aria-label", "Home");
    var head = el("header", "hth-head");
    var back = button("hth-back", "", function () { forget(); hide(); dropEntry(); });
    back.setAttribute("aria-label", "Sessions");
    back.appendChild(icon("chev-l", 18));
    back.appendChild(el("span", "", "Sessions"));
    head.appendChild(back);
    var title = el("div", "hth-title");
    title.appendChild(el("b", "", "Home"));
    var where = el("span", "hth-where");
    title.appendChild(where);
    head.appendChild(title);
    box.appendChild(head);
    // The first screen's one block, above what Home kept: While you were
    // away (mobile-home.js's strip) first, what happened in the absence,
    // then what needs you now. One surface and a hairline between them,
    // never two banners stacked.
    var top = el("div", "hth-top hidden");
    var away = el("div", "hth-away hidden");
    top.appendChild(away);
    var needs = el("div", "hth-needs hidden");
    needs.setAttribute("role", "region");
    needs.setAttribute("aria-label", "Needs you");
    top.appendChild(needs);
    box.appendChild(top);
    var log = el("div", "hth-log");
    // Whether the person is at the newest: then what grows below (the
    // stack's card, read a moment later) keeps it in sight.
    log.addEventListener("scroll", function () { T.atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40; });
    box.appendChild(log);
    var form = el("div", "hth-box");
    var modes = el("div", "hth-modes");
    modes.setAttribute("role", "radiogroup");
    modes.setAttribute("aria-label", "Where it goes");
    form.appendChild(modes);
    // What is attached, above the field; it goes with the send.
    var files = el("div", "hth-files hidden");
    form.appendChild(files);
    var field = el("textarea", "hth-field");
    field.rows = 2;
    field.setAttribute("aria-label", "Say what you want done");
    field.addEventListener("input", function () { planSoon(); paintField(); });
    // A pasted picture is attached, as the paperclip would.
    field.addEventListener("paste", function (ev) {
      var fs = ev.clipboardData && ev.clipboardData.files;
      if (fs && fs.length) { ev.preventDefault(); attach(fs); }
    });
    form.appendChild(field);
    var plans = el("div", "hth-plans");
    plans.setAttribute("aria-live", "polite");
    form.appendChild(plans);
    var err = el("div", "hth-err hidden");
    err.setAttribute("role", "alert");
    form.appendChild(err);
    var listening = el("div", "hth-listen hidden", "Listening\u2026 tap the mic to stop");
    form.appendChild(listening);
    var row = el("div", "hth-row");
    var pick = el("input", "hidden");
    pick.type = "file";
    pick.multiple = true;
    pick.tabIndex = -1;
    pick.setAttribute("aria-hidden", "true");
    pick.addEventListener("change", function () { attach(pick.files).then(function () { pick.value = ""; }); });
    form.appendChild(pick);
    var clip = button("hth-round", "", function () { pick.click(); });
    clip.setAttribute("aria-label", "Add a photo or file");
    clip.title = "A photo or file: it goes to Shared files, and the agent gets its path";
    clip.appendChild(icon("attach", 18));   // u10: a paper clip, not the Shared files folder
    row.appendChild(clip);
    var micBtn = null;
    if (canSpeak()) {
      micBtn = button("hth-round", "", mic);
      micBtn.setAttribute("aria-label", "Speak instead");
      micBtn.appendChild(icon("mic", 18));
      row.appendChild(micBtn);
    }
    row.appendChild(el("span", "hth-grow"));
    var lone = button("hth-act hidden", "Start a new one", function () {
      var one = shownPlan();
      if (one && one.length === 1) change(one[0].line, { action: "new" });
    });
    row.appendChild(lone);
    var goBtn = button("hth-send", "Send", send);
    row.appendChild(goBtn);
    form.appendChild(row);
    box.appendChild(form);
    document.getElementById("app").appendChild(box);
    T.els = { box: box, where: where, top: top, needs: needs, away: away, log: log, form: form, modes: modes, field: field, plans: plans, err: err, lone: lone, go: goBtn, files: files, listening: listening, mic: micBtn, clip: clip };
  }

  function legNode(entry, leg, compact) {
    var n = el("div", "hth-leg" + (compact ? " is-compact" : "") + (leg.state === "held" ? " is-held" : "") + (leg.state === "failed" ? " is-failed" : ""));
    if (compact) {
      var line = el("div", "hth-leg-head");
      line.appendChild(el("span", "", wellLine(leg)));
      if (leg.session) line.appendChild(button("hth-link", "Open", function () { openSession(leg); }));
      n.appendChild(line);
      return n;
    }
    var said = legWords(leg.text, entry.files);
    if (said && !(entry.legs.length === 1 && sameWords(said, entry.text))) n.appendChild(el("div", "hth-leg-text", said));
    var head = el("div", "hth-leg-head");
    if (leg.state === "held") {
      head.appendChild(el("b", "hth-attn", "Not sure where this goes"));
    } else if (leg.state === "undone") {
      head.appendChild(el("span", "hth-why", goneWords(leg)));
    } else {
      head.appendChild(el("b", "", (leg.state === "waiting" ? "→ " : "") + legPlace(leg)));
      var w = sessionWord(leg.session_state) || legMoving(leg);
      if (leg.state === "failed") w = "Didn't go";
      if (startStalled(leg)) w = "has not started";
      if (w) head.appendChild(el("span", "hth-chip" + (startStalled(leg) ? " hth-attn" : ""), w));
    }
    n.appendChild(head);
    if (startStalled(leg)) {
      var stall = el("div", "hth-why hth-attn", leg.start.stalled + "." + (leg.start.stalled_how ? " " + leg.start.stalled_how : ""));
      stall.setAttribute("role", "status");
      n.appendChild(stall);
    } else if (leg.why) n.appendChild(el("div", "hth-why", leg.why));
    if (leg.line) n.appendChild(el("div", "hth-line", leg.line));
    if (leg.error) n.appendChild(el("div", "hth-why", leg.error));
    var key = entry.id + "/" + leg.id;
    var here = !!leg.asking && key === T.abTarget && !!T.abHost;
    // The card's own answer block (mobile-stack.js), drawn by the stack
    // under this entry; another asking part shows its words and Answer.
    if (here) n.appendChild(T.abHost);
    else if (leg.asking) n.appendChild(el("div", "hth-ask", askingWords(leg.asking)));
    var busy = !!T.busy[entry.id + "/" + leg.id];
    if (leg.state === "held") {
      var list = el("ol", "hth-held");
      heldChoices(leg).forEach(function (c, i) {
        var li = el("li");
        var b = button("hth-held-row", "", function () { legAct(entry, leg, { act: "pick", choice: i }); });
        b.disabled = busy;
        b.appendChild(el("span", "hth-held-n", String(i + 1)));
        var words = el("span", "hth-held-words");
        words.appendChild(el("b", "", c.label));
        if (c.to && c.to.why) words.appendChild(el("span", "hth-why", c.to.why));
        b.appendChild(words);
        li.appendChild(b);
        list.appendChild(li);
      });
      n.appendChild(list);
    }
    var acts = legActions(leg).filter(function (a) { return !(here && a.id === "answer"); });
    if (acts.length) {
      var row = el("div", "hth-acts");
      acts.forEach(function (a) {
        var b = button("hth-act" + (a.primary ? " is-primary" : ""), a.label, function () {
          if (a.id === "undo") legAct(entry, leg, { act: "undo" }, function () { giveBack(leg.text || entry.text); });
          else if (a.id === "now") legAct(entry, leg, { act: "now" });
          else if (a.id === "again") legAct(entry, leg, { act: "move" });
          else if (a.id === "answer" && window.MindFlockStack && window.MindFlockStack.inline) { T.answering = key; paint(); }
          else openSession(leg);
        });
        b.disabled = busy && (a.id === "undo" || a.id === "again" || a.id === "now");
        row.appendChild(b);
      });
      n.appendChild(row);
    }
    return n;
  }
  function sameWords(a, b) {
    var f = function (t) { return String(t || "").toLowerCase().replace(/[\s.!?]+/g, " ").trim(); };
    return f(a) === f(b);
  }
  function replyNode(entry) {
    var r = entry.reply;
    var open = replyOpen(r);
    var host = (T.page && T.page.host) || {};
    var homeOff = !host.this_computer && host.on === false;
    var n = el("div", "hth-leg" + (open ? " is-open" : "") + (r.state === "failed" && !r.stopped ? " is-failed" : "") + (r.stopped ? " is-stopped" : ""));
    var head = el("div", "hth-leg-head");
    head.appendChild(el("b", "", "Home"));
    if (!open && r.state !== "done" && r.state !== "waiting") head.appendChild(el("span", "hth-chip", r.state === "off" ? "off" : r.stopped ? "stopped" : "couldn't answer"));
    // While it works the live line says it all (the part above names Home's agent).
    if (!open) n.appendChild(head);
    // While it works: one line that changes, what it is doing now, the time
    // so far and Stop (the answer lands whole, under it, when sent).
    var line = replyLine(r, homeOff);
    if (line) {
      var live = el("div", "hth-live" + (r.queued ? " is-queued" : ""));
      var now = el("span", "hth-live-now", line);
      now.setAttribute("role", "status");
      live.appendChild(now);
      var t = open ? elapsedWords(r.since) : "";
      if (t) live.appendChild(el("span", "hth-live-took", t));
      if (open) {
        var stop = button("hth-act hth-stop", "Stop", function (ev) { stopReply(entry, ev); });
        stop.disabled = !!T.busy[entry.id + "/stop"];
        live.appendChild(stop);
      }
      n.appendChild(live);
    }
    if (r.text && !open) n.appendChild(el("div", "hth-reply", r.text));
    (r.rows || []).forEach(function (cells) { n.appendChild(el("div", "hth-why", cells.join(" · "))); });
    // Under a finished answer, quiet: the steps it took (which sessions,
    // files or commands it read), never its raw reasoning.
    if (!open && (r.steps || []).length) {
      var shown = !!T.how[entry.id];
      var how = button("hth-link hth-how", "How it got this " + (shown ? "▾" : "▸"), function () {
        T.how[entry.id] = !T.how[entry.id];
        paint();
      });
      how.setAttribute("aria-expanded", shown ? "true" : "false");
      n.appendChild(how);
      if (shown) {
        var ol = el("ol", "hth-steps");
        r.steps.forEach(function (st) {
          ol.appendChild(el("li", st.fail ? "is-failed" : st.said ? "is-said" : "", st.words + (st.fail ? " · failed" : "")));
        });
        var took = tookWords(r.took);
        if (took) ol.appendChild(el("li", "hth-steps-took", took));
        n.appendChild(ol);
      }
    }
    var c = r.confirm;
    if (c) {
      var card = el("div", "hth-confirm");
      card.appendChild(el("b", "", c.words));
      c.targets.forEach(function (t) { card.appendChild(el("div", "hth-why", t.session + " · " + t.computer)); });
      if (c.state === "asked") {
        var row = el("div", "hth-acts");
        row.appendChild(button("hth-act is-primary", confirmButton(c), function (ev) { confirm(entry, c, true, ev); }));
        row.appendChild(button("hth-act", "Not now", function (ev) { confirm(entry, c, false, ev); }));
        card.appendChild(row);
      } else {
        (c.results || []).forEach(function (x) { card.appendChild(el("div", "hth-why", x.words)); });
        if (c.state === "declined") card.appendChild(el("div", "hth-why", "Not done."));
      }
      n.appendChild(card);
    }
    return n;
  }
  function entryNode(e) {
    var needs = needsYou(e);
    var compact = !needs && !e.reply && e.legs.length > 0 && e.legs.every(legWell);
    var n = el("article", "hth-entry" + (needs ? " needs-you" : "") + (compact ? " is-compact" : "") + (e.id === T.current ? " is-current" : ""));
    n.setAttribute("data-id", e.id);
    var meta = el("div", "hth-meta", [clockWords(e.at), fromWords(e)].filter(Boolean).join(" · "));
    n.appendChild(meta);
    n.appendChild(textWithFiles("hth-text", e.text, e.files));
    var paths = (e.files || []).filter(function (f) { return f && !f.code; });
    if (paths.length) n.appendChild(el("div", "hth-why", "With " + paths.map(function (f) { return f.name; }).join(", ")));
    e.legs.forEach(function (l) { n.appendChild(legNode(e, l, compact)); });
    if (e.reply) n.appendChild(replyNode(e));
    return n;
  }
  function pendingNode(p) {
    var n = el("article", "hth-entry is-pending");
    n.appendChild(el("div", "hth-text", p.text));
    if (p.files && p.files.length) n.appendChild(el("div", "hth-why", "With " + p.files.map(function (f) { return f.name; }).join(", ")));
    if (p.state === "sending") n.appendChild(el("div", "hth-why", "Sending…"));
    else {
      var leg = el("div", "hth-leg is-failed");
      leg.appendChild(el("b", "", "Didn't go"));
      if (p.error) leg.appendChild(el("div", "hth-why", p.error));
      var row = el("div", "hth-acts");
      row.appendChild(button("hth-act is-primary", "Send again", function () { go(p); }));
      row.appendChild(button("hth-act", "Back in the field", function () {
        T.pending = T.pending.filter(function (x) { return x !== p; });
        T.files = (p.files || []).concat(T.files);
        giveBack(p.text);
        paint();
      }));
      leg.appendChild(row);
      n.appendChild(leg);
    }
    return n;
  }
  function firstDay() {
    var n = el("div", "hth-first");
    n.appendChild(el("b", "", "Say what you want done"));
    n.appendChild(el("p", "", "Type it below. Home finds the session that already has it, on any of your computers, or starts one. What you typed stays here, with where it went and what came of it."));
    if (firstOpen()) n.appendChild(el("p", "hth-first-where", FIRST_WHERE));
    return n;
  }
  // No session and no project yet: nothing said work needs a project folder
  // (u10's phone walk, a first open). Both counts known and 0; else nothing.
  // It leads where a start works from empty (P4): Choose a folder… (P1).
  var FIRST_WHERE = "Choose a folder to start: New session \u2192 Pick a project \u2192 Choose a folder\u2026";
  function firstOpen() {
    var W = typeof window !== "undefined" ? window : {};
    var H = W.MindFlockHome, PJ = W.MindFlockProjects;
    var s = H && typeof H.sessionCount === "function" ? H.sessionCount() : null;
    var p = PJ && typeof PJ.pill === "function" ? PJ.pill().n : null;
    return s === 0 && p === 0;
  }

  // The away strip again only when what it says changed (mobile-home.js
  // calls this when its numbers or the ✕ change them).
  function paintAway() {
    if (!T.els) return;
    var H = typeof window !== "undefined" ? window.MindFlockHome : null;
    var strip = H && H.awayStrip ? H.awayStrip() : null;
    var sig = strip ? strip.textContent : "";
    if (sig === T.awaySig) return;
    T.awaySig = sig;
    T.els.away.textContent = "";
    if (strip) T.els.away.appendChild(strip);
    T.els.away.classList.toggle("hidden", !strip);
    topShown();
  }
  // The block shows while either part has something to say.
  function topShown() {
    var e = T.els;
    e.top.classList.toggle("hidden", e.away.classList.contains("hidden") && e.needs.classList.contains("hidden"));
  }

  function paint() {
    // A finger is down: drawn after its press (mobile-press.js).
    if (typeof window !== "undefined" && window.MindFlockPress && window.MindFlockPress.hold("thread", paint)) return;
    if (!T.els || !T.page) return;
    paintAway();
    var p = T.page;
    var host = p.host || { computer: "", computers: [] };
    T.els.where.textContent = "Lives on " + computerWords(host.computer) + (host.this_computer ? " (this one)" : "") + (host.on === false ? " · off" : "");
    paintNeeds();
    var St = window.MindFlockStack;
    T.abTarget = St && St.inline ? answerTarget(p.entries, T.answering) : "";
    if (T.abTarget && !T.abHost) {
      T.abHost = el("div", "hth-ab");
      if (typeof ResizeObserver !== "undefined") new ResizeObserver(function () { if (T.atEnd && T.els) T.els.log.scrollTop = T.els.log.scrollHeight; }).observe(T.abHost);
    }
    // "goes in 4 s" counts down: the server sends seconds_left once.
    // An open answer's time so far counts too.
    var counting = p.entries.some(function (e) { return replyOpen(e.reply) || e.legs.some(function (l) { return l.state === "waiting"; }); });
    clearTimeout(T.tick);
    if (counting && T.open) T.tick = setTimeout(paint, 1000);
    // Everything the log is drawn from (legNode … firstDay read these), and
    // the second while something counts.
    var logSig = JSON.stringify([p.entries, T.pending, T.busy, T.abTarget, !!T.abHost, T.answering, T.current, T.how, T.files.map(function (f) { return f.name; }), !T.needCount, firstOpen(), counting ? Math.floor(Date.now() / 1000) : 0]);
    if (T.painted && logSig === T.logSig) { inlineCard(); paintField(); return; }
    T.logSig = logSig;
    var log = T.els.log;
    var atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    var top = log.scrollTop;
    log.textContent = "";
    T.firstShown = firstOpen();
    if (!p.entries.length && !T.pending.length && !T.needCount) log.appendChild(firstDay());
    p.entries.forEach(function (e) { log.appendChild(entryNode(e)); });
    T.pending.forEach(function (x) { log.appendChild(pendingNode(x)); });
    log.scrollTop = atEnd || !T.painted ? log.scrollHeight : top;
    T.atEnd = atEnd || !T.painted;
    T.painted = true;
    inlineCard();
    paintField();
  }
  // What needs you: the server's one list, read by mobile-home.js (its count
  // is the pill's). Made again only when what it shows changed: a poll that
  // brings nothing new leaves every button where it is.
  function paintNeeds() {
    if (!T.els) return;
    var Hm = typeof window !== "undefined" ? window.MindFlockHome : null;
    var body = Hm && Hm.decisions ? Hm.decisions() : null;
    var m = needsRows(body, NEEDS_ROWS);
    var sig = JSON.stringify(m);
    T.needCount = m.count;
    if (T.needsDrawn === sig) return;
    T.needsDrawn = sig;
    var box = T.els.needs;
    box.classList.toggle("hidden", !m.count);
    topShown();
    box.textContent = "";
    if (!m.count) return;
    var St = window.MindFlockStack;
    var go = function (id) {
      if (!St || !St.open) return;
      stepAside();
      St.open(id || undefined);
    };
    var head = el("div", "hth-needs-head");
    head.appendChild(el("span", "hth-dot"));
    head.appendChild(el("b", "hth-needs-n", needsWords(m.count)));
    head.appendChild(button("hth-act hth-needs-go", "Go through them", function () { go(""); }));
    box.appendChild(head);
    m.rows.forEach(function (r) {
      var b = button("hth-needs-row", "", function () { go(r.id); });
      b.setAttribute("data-card", r.id);
      b.appendChild(el("span", "hth-needs-what", r.what));
      if (r.who) b.appendChild(el("span", "hth-needs-who", r.who));
      box.appendChild(b);
    });
    if (m.more) box.appendChild(button("hth-needs-more", m.more, function () { go(""); }));
  }

  // The stack draws the asking card into T.abHost (once per target; the host
  // moves with each repaint of the log).
  function inlineCard() {
    var St = window.MindFlockStack;
    if (!St || !St.inline) return;
    var parts = T.abTarget ? T.abTarget.split("/") : [];
    var e = T.abTarget ? T.page.entries.filter(function (x) { return x.id === parts[0]; })[0] : null;
    var leg = e ? e.legs.filter(function (l) { return l.id === parts[1]; })[0] : null;
    // Once per card: a new target, or the same part asking something new.
    var sig = T.abTarget + (leg && leg.asking ? "|" + (leg.asking.dialog_id || "") + "|" + (leg.asking.seq || leg.asking.ts || "") : "");
    if (sig === T.abFor) return;
    T.abFor = sig;
    if (!T.abTarget) { St.inline(null); return; }
    if (!leg) return;
    var title = leg.this_computer || !leg.computer ? leg.session : leg.computer + "::" + leg.session;
    St.inline(T.abHost, title, stepAside);
  }
  function paintField() {
    if (typeof window !== "undefined" && window.MindFlockPress && window.MindFlockPress.hold("thread-field", paintField)) return;
    if (!T.els) return;
    var E = T.els;
    E.form.classList.toggle("hidden", !T.canSend);
    var modes = fieldModes(T.page && T.page.agent);
    if (!modes.some(function (m) { return m[0] === T.mode; })) T.mode = "auto";
    var modesSig = JSON.stringify([modes, T.mode]);
    var newModes = T.modesDrawn !== modesSig;
    if (newModes) { T.modesDrawn = modesSig; E.modes.textContent = ""; }
    if (newModes) modes.forEach(function (m) {
      var b = button("hth-mode" + (T.mode === m[0] ? " is-on" : ""), m[1], function () {
        T.mode = m[0];
        planSoon();
        paintField();
        E.field.focus();
      });
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", T.mode === m[0] ? "true" : "false");
      E.modes.appendChild(b);
    });
    E.field.placeholder = placeholder(T.mode);
    E.files.textContent = "";
    E.files.classList.toggle("hidden", !T.files.length && !T.attaching);
    T.files.forEach(function (f, i) {
      var chip = el("span", "hth-file");
      if (f.thumb) { var img = el("img", "hth-file-img"); img.src = f.thumb; img.alt = ""; chip.appendChild(img); }
      chip.appendChild(el("span", "hth-file-name", f.name));
      var x = button("hth-file-x", "", function () { T.files.splice(i, 1); paintField(); });
      x.setAttribute("aria-label", "Take " + f.name + " off");
      x.appendChild(icon("x", 14));
      chip.appendChild(x);
      E.files.appendChild(chip);
    });
    if (T.attaching) E.files.appendChild(el("span", "hth-why", "Adding it to Shared files\u2026"));
    E.listening.classList.toggle("hidden", !T.listening);
    if (E.mic) E.mic.setAttribute("aria-pressed", T.listening ? "true" : "false");
    var t = E.field.value.trim();
    var newMode = T.mode === "new" && t.charAt(0) !== "@";
    E.plans.textContent = "";
    var items = newMode && T.plan ? shownPlan() : [];
    var waits = projectWaits(items);
    items.forEach(function (it) {
      var card = el("div", "hth-plan" + (it.action === "continue" ? " is-continue" : ""));
      card.appendChild(el("div", "hth-plan-line", it.line));
      var fit = it.fits && it.fits[0];
      if (it.action === "continue" && fit) {
        card.appendChild(el("div", "", "Continue in " + (fit.name || fit.title) + (fit.why ? " · " + fit.why : "")));
        if (items.length > 1) card.appendChild(button("hth-act", "Start a new one", function () { change(it.line, { action: "new" }); }));
      } else {
        // Each part a press: a sheet with big rows (project, computer, name).
        var chips = el("div", "hth-chips");
        var ask = !it.repo && !it.repo_picked;
        var pc = button("hth-chip-btn" + (ask ? " is-ask" : ""), projectWord(it), function () { projectSheet(it); });
        pc.setAttribute("aria-label", ask ? "Pick a project" : "Project: " + projectWord(it));
        chips.appendChild(pc);
        chips.appendChild(button("hth-chip-btn", computerWord(it), function () { computerSheet(it); }));
        chips.appendChild(button("hth-chip-btn", it.name || "name", function () { nameSheet(it); }));
        card.appendChild(chips);
        var rest = [it.agent, it.route && it.route.label].filter(Boolean).join(" · ");
        if (rest) card.appendChild(el("div", "hth-why", rest));
        (it.stops || []).forEach(function (x) { card.appendChild(el("div", "hth-stop", x.words)); });
      }
      E.plans.appendChild(card);
    });
    if (waits.length) E.plans.appendChild(el("div", "hth-stop", "Pick a project first (or No project)"));
    var lone = items.length === 1 && items[0].action === "continue";
    E.lone.classList.toggle("hidden", !lone);
    E.err.classList.toggle("hidden", !T.err);
    E.err.textContent = T.err || "";
    if (T.err && T.memory) E.err.appendChild(button("hth-act", "Start anyway", function () { T.memory = false; start(true); }));
    E.go.textContent = newMode ? (T.starting ? "Starting…" : planButton(items.length ? items : [{ action: "new" }])) : "Send";
    E.go.disabled = !t || T.attaching > 0 || (newMode && (T.starting || !items.length || planStops(items).length > 0 || waits.length > 0));
  }

  // ---- showing -----------------------------------------------------------------------
  function show(mode) {
    if (!T.ok) return false;
    if (!T.els) build();
    if (mode === "new") { T.mode = "new"; planSoon(); }
    T.open = true;
    T.els.box.classList.remove("hidden");
    document.getElementById("app").classList.add("hth-open");
    paint();
    connect();
    // What needs you follows the list mobile-home.js reads (its own clock).
    clearInterval(T.needsTimer);
    // The first-open line waits on Home's and Projects' counts: drawn once
    // both have come (their reads are on their own clocks).
    T.needsTimer = setInterval(function () { if (T.open && !document.hidden) { var was = T.needsDrawn; paintNeeds(); if (was !== T.needsDrawn || firstOpen() !== T.firstShown) paint(); } }, NEEDS_MS);
    return true;
  }
  // Opened by a press on the list (its bar, its +): Home holds one history
  // entry, so the phone's Back closes it instead of leaving the page. Home
  // as the first screen holds none.
  function open(mode) {
    if (!show(mode)) return false;
    if (!T.history && typeof history !== "undefined") {
      try { history.pushState({ mfHome: true }, ""); T.history = true; } catch (x) {}
    }
    return true;
  }
  // ‹ Sessions closed it: its entry goes too (a Back later is the page's).
  function dropEntry() {
    if (!T.history) return;
    T.history = false;
    T.popping = true;
    try { history.back(); } catch (x) { T.popping = false; }
  }
  function onPop() {
    if (T.popping) { T.popping = false; return; }
    // A layer over Home (a card it opened) popped: Home's entry is current.
    if (!T.history || (history.state && history.state.mfHome)) return;
    T.history = false;
    if (T.open) { forget(); hide(); }
  }
  function hide() {
    if (!T.els) return;
    if (T.rec) T.rec.stop();
    closeSheet();
    if (T.abFor && window.MindFlockStack && window.MindFlockStack.inline) window.MindFlockStack.inline(null);
    T.abFor = "";
    T.open = false;
    clearInterval(T.needsTimer);
    T.els.box.classList.add("hidden");
    document.getElementById("app").classList.remove("hth-open");
  }
  // Home steps aside for a card, a sheet or a question it opened (the
  // stack's cards and ⋯ sheet, the phone's question sheet, a card link):
  // when that closes, the person is back in Home, not on the list. Going to
  // a session forgets it (Back from there is the list's), and so does Home's
  // own "‹ Sessions".
  function stepAside() {
    if (!T.open) return;
    hide();
    T.away = true;
  }
  // The stack's cards are open (a card the address named, over Home).
  function stackOpen() {
    var St = typeof window !== "undefined" ? window.MindFlockStack : null;
    return !!(St && St.isOpen && St.isOpen());
  }
  function back() {
    if (!T.away) return false;
    // A card is still open (another came by its link while the one before
    // it closed): Home waits under it, and comes back when the stack closes.
    if (stackOpen()) return false;
    T.away = false;
    return show();
  }
  /** "#home" (the iPhone app's and the computer's own links) opens Home. */
  function isHomeHash(hash) { return /^#home\/?$/i.test(String(hash || "")); }
  function clearHash() {
    try { history.replaceState(history.state, "", location.pathname + location.search); } catch (x) {}
  }
  function goHome() {
    // The stack's close brings Home back when Home had stepped aside for it.
    if (stackOpen()) window.MindFlockStack.close();
    if (T.open) return;
    T.away = false;
    show();
  }
  function forget() { T.away = false; }
  function ready() { return T.ok; }

  // ---- styles: this file's own, on the 1.0 tokens (constant text) ---------------
  var CSS = [
    // Under the phone's head (its pills stay pressable: mobile-home.js sets
    // --v1-head-h), full height where the head is not shown.
    ".hth { position: fixed; inset: 0; top: var(--v1-head-h, 0px); z-index: 40; display: flex; flex-direction: column; background: var(--bg); color: var(--text); }",
    ".hth.hidden, .hth .hidden { display: none; }",
    // One block: one surface and its hairline under it; the away strip's
    // own card frame and the needs list's banner tint give way to it, a
    // hairline between the two. The away numbers sit in one row of four
    // (the number over its word), so the needs list's five rows and its
    // "and N more" fit under them; the block stops short of the field and
    // the thread's newest line, and scrolls past that.
    ".hth-top { flex: 0 0 auto; max-height: 64%; overflow-y: auto; overscroll-behavior: contain; border-bottom: 1px solid var(--hair); background: var(--panel); }",
    ".hth-top .v1-away { margin: 0; padding: var(--s2) var(--s4) var(--s3); border: 0; border-radius: 0; background: none; }",
    ".hth-top .hth-needs { border-bottom: 0; background: none; }",
    ".hth-top .v1-away-nums { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s1); }",
    ".hth-top .v1-away-n { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: 0; padding: var(--s1) var(--s2); font-size: var(--fs-sm); line-height: 1.2; }",
    ".hth-top .hth-away:not(.hidden) + .hth-needs:not(.hidden) { border-top: 1px solid var(--hair); }",
    // What Home covers is not there while it is open: the list's rows took
    // no tap (Home lay over them) yet a key or a screen reader still reached
    // them. The head above Home stays (its pills, its + and ⋯).
    "#app.hth-open #home-list, #app.hth-open #home-note { visibility: hidden; }",
    // One card on the page at a time (the newcomer walk, P6): the session
    // screen's own card and key row under Home are not a second copy to tap,
    // Tab to or hear; Home's card is the one.
    "#app.hth-open #wk-session, #app.hth-open #smart-keys { visibility: hidden; }",
    ".hth-head { flex: 0 0 auto; display: flex; align-items: center; gap: var(--s2); padding: max(10px, calc(env(safe-area-inset-top) - var(--v1-head-h, 0px))) var(--s4) var(--s2) var(--s2); background: var(--panel); border-bottom: 1px solid var(--hair); }",
    ".hth-back { flex: 0 0 auto; min-height: 44px; display: inline-flex; align-items: center; gap: 2px; padding: 0 var(--s2); border: 0; background: transparent; color: var(--muted); font-size: var(--fs-sm); }",
    ".hth-title { display: grid; gap: 2px; min-width: 0; } .hth-title b { font-size: 16px; font-weight: var(--fw-semibold); }",
    ".hth-where { color: var(--muted); font-size: var(--fs-sm); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }",
    // What needs you: ONE line, pressed to step; never a stack of rows.
    ".hth-needs { flex: 0 0 auto; display: flex; flex-direction: column; padding: var(--s1) var(--s4) var(--s2); border-bottom: 1px solid var(--hair); background: color-mix(in srgb, var(--attn) 14%, var(--bg)); color: var(--attn-text); font-size: var(--fs-md); }",
    ".hth-needs-head { display: flex; align-items: center; gap: var(--s2); min-height: 44px; } .hth-needs-n { font-weight: 600; } .hth-needs-go { margin-left: auto; }",
    ".hth-needs-row { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; min-height: 44px; justify-content: center; padding: var(--s1) 0; border: 0; border-top: 1px solid var(--hair); background: none; color: var(--text); font: inherit; font-size: var(--fs-md); text-align: left; width: 100%; }",
    // Never cut in Needs you (the owner's rule): the question wraps whole, the
    // name wraps too (a long generated name takes two lines).
    ".hth-needs-what { max-width: 100%; overflow-wrap: anywhere; text-align: left; } .hth-needs-who { max-width: 100%; overflow-wrap: anywhere; text-align: left; color: var(--muted); font-size: var(--fs-sm); }",
    ".hth-needs-more { min-height: 44px; border: 0; border-top: 1px solid var(--hair); background: none; color: var(--muted); font: inherit; font-size: var(--fs-sm); text-align: left; padding: 0; }",
    ".hth-dot { flex: none; width: 6px; height: 6px; border-radius: 50%; background: var(--attn); } .hth-muted { color: var(--muted); }",
    ".hth-log { flex: 1 1 auto; min-height: 0; overflow-y: auto; -webkit-overflow-scrolling: touch; padding: var(--s3) var(--s4); display: grid; align-content: start; gap: var(--s4); }",
    ".hth-first { display: grid; gap: var(--s2); padding: var(--s6) 0; } .hth-first b { font-size: 18px; } .hth-first p { margin: 0; color: var(--muted); }",
    ".hth-entry { display: grid; gap: var(--s1); padding-bottom: var(--s3); border-bottom: 1px solid var(--hair); }",
    ".hth-entry.is-compact { gap: 2px; } .hth-entry.is-current { outline: 2px solid var(--accent); outline-offset: 4px; border-radius: var(--r6); }",
    ".hth-meta { color: var(--muted); font-size: var(--fs-sm); } .hth-text { font-weight: var(--fw-medium); white-space: pre-wrap; overflow-wrap: anywhere; }",
    ".hth-leg { display: grid; gap: var(--s1); padding-left: var(--s3); border-left: 2px solid var(--hair); }",
    ".hth-leg.is-held { border-left-color: var(--attn); } .hth-leg.is-failed { border-left-color: var(--danger); }",
    ".hth-leg.is-compact { border-left: 0; padding-left: 0; color: var(--muted); font-size: var(--fs-sm); }",
    ".hth-leg-text { color: var(--muted); font-size: var(--fs-sm); white-space: pre-wrap; overflow-wrap: anywhere; }",
    ".hth-leg-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); min-width: 0; } .hth-leg-head b { font-weight: var(--fw-medium); overflow-wrap: anywhere; }",
    ".hth-attn { color: var(--attn-text); }",
    ".hth-chip { padding: 1px var(--s2); border: 1px solid var(--border); border-radius: 999px; color: var(--muted); font-size: var(--fs-sm); }",
    ".hth-why, .hth-line { color: var(--muted); font-size: var(--fs-sm); white-space: normal; overflow-wrap: anywhere; }",
    ".hth-ask, .hth-reply { white-space: pre-wrap; overflow-wrap: anywhere; }",
    ".hth-leg.is-stopped { border-left-color: var(--border); }",
    ".hth-file { display: inline-flex; align-items: center; gap: var(--s1); max-width: 100%; padding: 2px var(--s2) 2px 2px; vertical-align: middle; border: 1px solid var(--border); border-radius: var(--r8); background: var(--panel); color: var(--text); font-weight: normal; font-size: var(--fs-sm); text-decoration: none; overflow-wrap: anywhere; }",
    ".hth-file.is-unknown { border-style: dashed; color: var(--muted); padding-left: var(--s2); } .hth-file-thumb { flex: none; width: 40px; height: 30px; object-fit: cover; border-radius: 4px; background: var(--bg); }",
    ".hth-live { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s2); min-height: 36px; }",
    ".hth-live-now { flex: 1 1 12em; min-width: 0; overflow-wrap: anywhere; } .hth-live.is-queued .hth-live-now { color: var(--muted); }",
    ".hth-live-took { color: var(--muted); font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }",
    ".hth-how { margin-left: 0; padding: 0; justify-self: start; }",
    ".hth-steps { margin: 0; padding-left: 1.4em; display: grid; gap: 2px; color: var(--muted); font-size: var(--fs-sm); overflow-wrap: anywhere; }",
    ".hth-steps .is-failed { color: var(--danger); } .hth-steps .is-said { font-style: italic; } .hth-steps-took { list-style: none; margin-left: -1.4em; }",
    ".hth-held { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--s1); }",
    ".hth-held-row { width: 100%; min-height: 44px; display: grid; grid-template-columns: 22px 1fr; align-items: start; gap: var(--s2); padding: var(--s2) var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: var(--panel); color: var(--text); text-align: left; font-size: var(--fs-md); }",
    ".hth-held-n { color: var(--muted); } .hth-held-words { display: grid; gap: 2px; min-width: 0; }",
    ".hth-acts { display: flex; flex-wrap: wrap; gap: var(--s2); }",
    ".hth-act, .hth-link { min-height: 36px; padding: 0 var(--s3); border: 1px solid var(--border); border-radius: 999px; background: var(--bg); color: var(--text); font-size: var(--fs-sm); }",
    ".hth-link { min-height: 28px; margin-left: auto; border: 0; color: var(--muted); }",
    ".hth-act.is-primary { border-color: var(--accent); background: var(--accent); color: var(--accent-ink); } .hth-act:disabled { opacity: 0.5; }",
    ".hth-confirm { display: grid; gap: var(--s1); padding: var(--s3); border: 1px solid var(--attn); border-radius: var(--r8); }",
    ".hth-box { flex: 0 0 auto; display: grid; gap: var(--s2); padding: var(--s2) max(var(--s4), env(safe-area-inset-right)) calc(var(--s2) + env(safe-area-inset-bottom)) max(var(--s4), env(safe-area-inset-left)); background: var(--panel); border-top: 1px solid var(--hair); max-height: 60vh; overflow-y: auto; }",
    ".hth-modes { display: flex; gap: var(--s1); } .hth-mode { position: relative; min-height: 32px; padding: 0 var(--s3); border: 1px solid transparent; border-radius: 999px; background: transparent; color: var(--muted); font-size: var(--fs-sm); }",
    // A press reaches 44 px tall (the drawn pill stays 32): 6 px above and
    // below, inside the form's padding and the gap under the row.
    ".hth-mode::before { content: \"\"; position: absolute; top: -7px; bottom: -7px; left: 0; right: 0; }",
    ".hth-mode.is-on { border-color: var(--border); background: var(--bg); color: var(--text); }",
    ".hth-field { width: 100%; box-sizing: border-box; resize: none; padding: var(--s2) var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: var(--bg); color: var(--text); font: inherit; font-size: 16px; }",
    ".hth-field:focus { outline: none; border-color: var(--accent); }",
    ".hth-plans { display: grid; gap: var(--s2); } .hth-plans:empty { display: none; }",
    ".hth-plan { display: grid; gap: 2px; padding-left: var(--s3); border-left: 2px solid var(--hair); font-size: var(--fs-md); } .hth-plan.is-continue { border-left-color: var(--accent); }",
    ".hth-plan-line { font-weight: var(--fw-medium); overflow-wrap: anywhere; } .hth-stop, .hth-err { color: var(--attn-text); font-size: var(--fs-sm); }",
    ".hth-row { display: flex; align-items: center; justify-content: flex-end; gap: var(--s2); } .hth-grow { flex: 1 1 auto; }",
    ".hth-round { flex: 0 0 auto; width: 44px; height: 44px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--border); border-radius: 999px; background: var(--bg); color: var(--text); touch-action: manipulation; }",
    ".hth-round[aria-pressed=true] { border-color: var(--attn-text); color: var(--attn-text); } .hth-listen { color: var(--attn-text); font-size: var(--fs-sm); }",
    ".hth-files { display: flex; flex-wrap: wrap; gap: var(--s2); }",
    ".hth-file { display: inline-flex; align-items: center; gap: var(--s2); max-width: 100%; min-height: 36px; padding: 2px 2px 2px var(--s2); border: 1px solid var(--hair); border-radius: var(--r8); background: var(--panel-2); font-size: var(--fs-sm); }",
    ".hth-file-img { width: 32px; height: 32px; object-fit: cover; border-radius: var(--r6); } .hth-file-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 14em; }",
    ".hth-file-x { width: 32px; height: 32px; display: inline-flex; align-items: center; justify-content: center; border: 0; border-radius: var(--r6); background: transparent; color: var(--muted); }",
    ".hth-chips { display: flex; flex-wrap: wrap; gap: var(--s2); margin: 2px 0; }",
    ".hth-chip-btn { min-height: 44px; max-width: 100%; padding: 0 var(--s3); border: 1px solid var(--border); border-radius: var(--r8); background: var(--bg); color: var(--text); font-size: var(--fs-md); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; touch-action: manipulation; }",
    ".hth-chip-btn.is-ask { border-color: var(--attn-text); color: var(--attn-text); font-weight: var(--fw-medium); }",
    ".hth-layer { position: absolute; inset: 0; z-index: 2; background: rgba(0,0,0,0.4); }",
    ".hth-sheet { position: absolute; left: 0; right: 0; bottom: 0; z-index: 3; display: grid; gap: var(--s2); max-height: 80%; overflow-y: auto; padding: var(--s4) max(var(--s4), env(safe-area-inset-right)) calc(var(--s4) + env(safe-area-inset-bottom)) max(var(--s4), env(safe-area-inset-left)); border-radius: var(--r12) var(--r12) 0 0; background: var(--panel); border-top: 1px solid var(--hair); }",
    ".hth-sheet-title { font-size: var(--fs-lg, 17px); } .hth-sheet-list { display: grid; gap: var(--s1); }",
    ".hth-sheet-row { display: grid; align-content: center; gap: 2px; min-height: 52px; padding: var(--s2) var(--s3); border: 1px solid var(--hair); border-radius: var(--r8); background: var(--bg); color: var(--text); text-align: left; font-size: var(--fs-md); touch-action: manipulation; }",
    ".hth-sheet-row.is-on { border-color: var(--accent); } .hth-sheet-row:disabled { opacity: 0.5; } .hth-sheet-row.is-quiet { justify-items: center; border-color: transparent; background: transparent; color: var(--muted); }",
    ".hth-sheet-row.is-primary { justify-items: center; border: 0; background: var(--accent); color: var(--accent-ink); font-weight: var(--fw-medium); }",
    ".hth-sheet-input { width: 100%; box-sizing: border-box; min-height: 44px; padding: 0 var(--s3); border: 1px solid var(--accent); border-radius: var(--r8); background: var(--bg); color: var(--text); font: inherit; font-size: 16px; }",
    ".hth-ab { display: grid; gap: var(--s2); margin-top: var(--s1); } .hth-ab .v1s-card { padding: var(--s3); } .hth-ab .v1s-btns { padding: 0; border-top: 0; background: transparent; } .hth-ab .v1s-hint { display: none; }",
    ".hth-send { min-height: 44px; padding: 0 var(--s5); border: 0; border-radius: 999px; background: var(--accent); color: var(--accent-ink); font-size: 15px; font-weight: var(--fw-medium); } .hth-send:disabled { opacity: 0.5; }",
  ].join("\n");

  function mount() {
    var root = document.documentElement;
    if (!root.classList.contains("v1") || !document.getElementById("home")) return;
    var st = document.createElement("style");
    st.id = "hth-style";
    st.textContent = CSS;
    document.head.appendChild(st);
    // A server with Home (an older one, or a guest link: 404 / 403, and the
    // phone stays as it was). Home is the first screen unless the address
    // already names a place.
    // "#home" names Home; a card link already open (fresh /m#card=…) stays
    // on top, with Home under it for when it closes.
    if (isHomeHash(location.hash)) clearHash();
    window.addEventListener("popstate", onPop);
    window.addEventListener("hashchange", function () {
      if (!isHomeHash(location.hash)) return;
      clearHash();
      goHome();
    });
    // A session's link (/m?s=<title>: a notification's tap) names a place
    // too: its terminal, not Home over it. Noted now: mobile.js takes ?s=
    // out of the address once it has opened the session, before this read.
    var linked = /[?&]s=[^&]/.test(location.search);
    read().then(function () {
      T.ok = true;
      if (!location.hash && !linked) {
        if (stackOpen()) T.away = true;
        else show();
      }
      call("GET", "/api/dispatch/settings").then(function () { T.canSend = true; paintField(); }).catch(function () {});
    }).catch(function () {});
  }

  return {
    mount: mount, show: show, open: open, hide: hide, ready: ready, hooks: hooks, prefill: prefill, paintAway: paintAway,
    stepAside: stepAside, back: back, forget: forget, away: function () { return !!T.away; },
    applyChanges: applyChanges, projectWaits: projectWaits, projectWord: projectWord, repoChoices: repoChoices,
    computerChoices: computerChoices, cleanName: cleanName, sendFiles: sendFiles, answerTarget: answerTarget, legWords: legWords,
    needsWords: needsWords, needsRows: needsRows, needsYou: needsYou, mergeEntries: mergeEntries, applyLive: applyLive, stampEntry: stampEntry,
    firstOpen: firstOpen, FIRST_WHERE: FIRST_WHERE, goneWords: goneWords,
    computerWords: computerWords, legPlace: legPlace, sessionWord: sessionWord, legMoving: legMoving, legWell: legWell, startStalled: startStalled, wellLine: wellLine,
    heldChoices: heldChoices, askingWords: askingWords, legActions: legActions, confirmButton: confirmButton,
    isHomeHash: isHomeHash, codeParts: codeParts, replyOpen: replyOpen, elapsedWords: elapsedWords, replyLine: replyLine, tookWords: tookWords, sendsNow: sendsNow,
    withGivenBack: withGivenBack, fieldModes: fieldModes, placeholder: placeholder, planButton: planButton,
    planStops: planStops, startItems: startItems, newCardLine: newCardLine, fromWords: fromWords, sameWords: sameWords,
  };
})();

if (typeof window !== "undefined") {
  window.MindFlockThread = MindFlockThread;
  if (typeof document !== "undefined" && document.getElementById) MindFlockThread.mount();
}
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockThread;
