/* MindFlock phone page — Projects (update 3): the head's third pill, the
 * list, one project's page and Tell as a sheet.
 *
 * The desktop's Projects page (frontend/src/components/projects) on a phone.
 * Every word of a state, a reason, a count and a fact's age is the server's
 * (GET /api/projects, GET /api/project/{id}): nothing is computed here but
 * how it is laid out. Copying Tell's draft counts as told (POST
 * /api/project/{id}/told, with Undo); MindFlock never sends anything.
 *
 * mobile-home.js draws the pill (FL.loop's "projects") and, while its view is
 * "projects", hands this file the list box: paint(box, hooks). mobile.js
 * reads again on a `projects.changed` frame (refresh(true)) and on the
 * Home's own refresh, every READ_MS otherwise.
 *
 * hooks: { home() back to Home, open(title) a session's screen,
 *          card(id, hash) the Needs you card in the way, changed() paint
 *          again }
 */
var MindFlockProjects = (function () {
  "use strict";

  var READ_MS = 30000;
  var UNDO_MS = 8000;
  var STORE = "mf_projects_list";

  var P = {
    list: null, listAt: 0, busy: false,
    open: "", page: null, pageBusy: false, pageErr: "", pageAt: 0,
    hooks: {}, toast: null,
    finishDraft: {},   // project id -> the finish line being typed (kept over repaints)
  };

  function hook(name) {
    var f = P.hooks[name];
    return typeof f === "function" ? f : function () {};
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function btn(cls, text, fn) {
    var b = el("button", cls, text);
    b.type = "button";
    if (fn) b.addEventListener("click", fn);
    return b;
  }

  // ---- words (the server's, with plain fallbacks) ----------------------------
  var TONE = { stuck: "danger", you: "attn", no_finish: "attn", other: "wait", track: "track", done: "done" };
  function toneOf(word) { return TONE[word] || "track"; }
  // Only when an older server sends no words: "2 h ago", from its own age.
  function ageWords(s) {
    if (s == null || !isFinite(s)) return "";
    s = Math.max(0, Math.round(s));
    if (s < 60) return "just now";
    if (s < 3600) return Math.round(s / 60) + " min ago";
    if (s < 86400) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " d ago";
  }
  function touched(r) { return r.touched_words || ageWords(r.touched_age_s); }
  function countWords(c) {
    if (!c || !c.of) return "No finish line yet";
    return c.true + " of " + c.of + (c.proposed ? " proposed points" : " true");
  }
  function andList(names) {
    names = (names || []).filter(Boolean);
    if (names.length < 2) return names.join("");
    return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }
  var KIND = { merged: "merged", deployed: "deployed", checked_live: "checked live", you_said: "you say it works", test: "its test passes" };
  function kindWords(kinds) { return andList((kinds || []).map(function (k) { return KIND[k] || k; })); }
  // in_the_way.act {label, hash} (a Stuck project's way out) as the phone can
  // follow it: "#needs-you/<title>" opens that session, "#new" the + box;
  // anything else, or no label, is no button here.
  function wayAct(way) {
    var act = way && way.act;
    var label = act && typeof act.label === "string" ? act.label.trim() : "";
    var hash = act && typeof act.hash === "string" ? act.hash : "";
    if (!label) return null;
    var m = /^#needs-you\/(.+)$/.exec(hash);
    if (m) {
      var t = m[1];
      try { t = decodeURIComponent(t); } catch (x) {}
      return { label: label, open: t };
    }
    return hash === "#new" ? { label: label, open: "", fresh: true } : null;
  }
  function followAct(a) {
    if (a.open) { hook("open")(a.open); return; }
    var W = typeof window !== "undefined" && window.MindFlockWork;
    if (W && typeof W.openNew === "function") { W.openNew(); return; }
    var n = typeof document !== "undefined" && document.getElementById("home-new");
    if (n) n.click();
  }
  function ifNoAnswer(v) {
    var t = String((v && typeof v === "object" ? v.text : v) || "").trim();
    if (!t) return "If you don\u2019t answer: nothing happens, it waits.";
    t = t.charAt(0).toLowerCase() + t.slice(1);
    return "If you don\u2019t answer: " + (/[.!?]$/.test(t) ? t : t + ".");
  }
  function proofText(p) { return !p ? "" : typeof p === "string" ? p : String(p.text || ""); }
  // The finish line typed on the phone, one point a line, as the desktop's
  // editor sends it (FinishLine.tsx): words trimmed, empty lines dropped, at
  // most 12 points, each provable by "you say it works" (kindsForNew).
  function finishPoints(text) {
    return String(text || "").split(/\r?\n/).map(function (l) { return l.replace(/^\s*(?:[-*\u2022]|\d+[.)])\s*/, "").trim(); })
      .filter(Boolean).slice(0, 12).map(function (t) { return { text: t, proof_kinds: ["you_said"] }; });
  }
  // With no finish line the page says so once (u10, the phone walk: "No
  // finish line yet" three times and "Your move: say it." twice in the first
  // screenful): the head's word, the In the way box and the field below. The
  // lede's sentences about the finish line and the estimate that has none to
  // measure against go.
  function noFinish(p) { return !!p && !(p.statements || []).length; }
  function ledeShown(p) {
    var lede = (p && p.lede && p.lede.sentences) || [];
    if (!noFinish(p)) return lede;
    return lede.filter(function (x) { return !(x && x.opens && x.opens.kind === "finish_line"); });
  }
  function estimateShown(p) {
    var e = p && p.estimate;
    if (!e || !e.text) return null;
    return noFinish(p) && e.kind === "no_finish" ? null : e;
  }

  // The head's pill: "7 projects · 3 wait on you"; "Projects" until the
  // server has answered (no number of the page's own).
  function pill(body) {
    body = body === undefined ? P.list : body;
    if (!body || !Array.isArray(body.projects)) return { n: null, you: 0, sort: 0 };
    var s = body.summary || {};
    // Groups MindFlock offers to make projects of: the pill says "1 to sort"
    // while one waits (u10: an offer waited behind "0 projects" with nothing
    // pointing to it).
    var sort = Array.isArray(body.offers) ? body.offers.length : 0;
    return { n: body.projects.length, you: Math.max(0, Number(s.you) || 0), sort: sort };
  }

  // ---- reads -------------------------------------------------------------------
  function cached() {
    try {
      var v = JSON.parse(localStorage.getItem(STORE) || "null");
      return v && Array.isArray(v.projects) ? v : null;
    } catch (e) { return null; }
  }
  function keep(body) {
    try { localStorage.setItem(STORE, JSON.stringify(body)); } catch (e) { /* full: the next read */ }
  }
  function getJSON(url) {
    return fetch(url).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (b) { return { ok: r.ok, status: r.status, body: b }; });
    });
  }
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return null; }).then(function (b) { return { ok: r.ok, status: r.status, body: b }; }); });
  }
  function errWords(r, fallback) {
    var b = r && r.body;
    if (b && b.code === "answer_only") return "This phone can answer cards but not change projects.";
    if (b && b.code === "moved_on") return "They were told again since, so there is nothing to undo.";
    if (b && b.error) return String(b.error);
    return fallback;
  }

  function refresh(force) {
    var shown = !(typeof document !== "undefined" && document.hidden);
    if (!P.busy && (force || (shown && Date.now() - P.listAt > READ_MS))) readList();
    // The open page on the list's clock too: an event that never came (an
    // older server) leaves it at most READ_MS old.
    if (P.open && (force || !P.page || (shown && Date.now() - P.pageAt > READ_MS))) readPage(P.open);
  }
  function readList() {
    P.busy = true;
    getJSON("/api/projects").then(function (r) {
      P.busy = false;
      P.listAt = Date.now();
      if (!r.ok || !r.body || !Array.isArray(r.body.projects)) return;
      var was = JSON.stringify(P.list);
      P.list = r.body;
      keep(r.body);
      if (JSON.stringify(r.body) !== was) hook("changed")();
    }, function () { P.busy = false; P.listAt = Date.now(); });
  }
  function readPage(id) {
    if (P.pageBusy) return;
    P.pageBusy = true;
    getJSON("/api/project/" + encodeURIComponent(id)).then(function (r) {
      P.pageBusy = false;
      P.pageAt = Date.now();
      if (id !== P.open) return;
      P.pageErr = r.status === 404 ? "gone" : r.ok ? "" : "error";
      var was = JSON.stringify(P.page);
      P.page = r.ok ? r.body : null;
      if (JSON.stringify(P.page) !== was || P.pageErr) hook("changed")();
    }, function () { P.pageBusy = false; P.pageErr = "error"; hook("changed")(); });
  }
  // A `projects.changed` frame: the list, and the open page when it is named.
  function onEvent(f) {
    if (!f || f.event !== "projects.changed") return;
    var ids = (f.data && f.data.changed) || [];
    readList();
    if (P.open && (!ids.length || ids.indexOf(P.open) >= 0)) readPage(P.open);
  }

  function openProject(id) {
    P.open = id || "";
    P.page = null;
    P.pageErr = "";
    if (P.open) readPage(P.open);
    hook("changed")();
  }
  function sig() { return JSON.stringify([P.open, P.list, P.page, P.pageErr]); }

  // ---- paint --------------------------------------------------------------------
  function paint(box, hooks) {
    if (hooks) P.hooks = hooks;
    if (!P.list) P.list = cached();
    // A read that lands while the finish line is being typed repaints the
    // page: the field keeps its focus and its cursor.
    var f = typeof document !== "undefined" ? document.activeElement : null;
    var typing = f && f.id === "v1-pj-finish-text" ? { s: f.selectionStart, e: f.selectionEnd } : null;
    box.textContent = "";
    if (P.open) paintPage(box);
    else paintList(box);
    var again = typing && document.getElementById("v1-pj-finish-text");
    if (again) {
      again.focus();
      try { again.setSelectionRange(typing.s, typing.e); } catch (x) { /* not a text field */ }
    }
  }
  function backRow(box, label, fn) {
    var bar = el("div", "v1-back-row");
    var b = btn("v1-back", "\u2039 " + label, fn);
    bar.appendChild(b);
    box.appendChild(bar);
  }
  function mark(word) {
    var m = el("span", "v1-pj-mark v1-pj-" + toneOf(word));
    m.setAttribute("aria-hidden", "true");
    return m;
  }

  var WHAT_A_PROJECT = "A project is a piece of work with a finish line, not the folder it is in: one folder can hold several.";
  function paintList(box) {
    backRow(box, "Home", function () { hook("home")(); });
    var head = el("h2", "v1-pj-list-head", "Projects");
    head.appendChild(el("span", "v1-pj-quiet", " sorted by what is slipping"));
    box.appendChild(head);
    var body = P.list;
    if (!body) {
      for (var k = 0; k < 4; k++) { var g = el("div", "v1-row v1-ghost"); g.setAttribute("aria-hidden", "true"); box.appendChild(g); }
      return;
    }
    var rows = body.projects || [];
    var offers = body.offers || [];
    if (!rows.length && !offers.length) {
      box.appendChild(el("p", "v1-empty", "No projects yet. Start some work and MindFlock groups it into projects."));
      box.appendChild(el("p", "v1-pj-quiet v1-pj-what", WHAT_A_PROJECT));
      return;
    }
    // Before the first project: what one is, once (u10: a newcomer took the
    // project to be the folder, bakery-site).
    if (!rows.length) box.appendChild(el("p", "v1-pj-quiet v1-pj-what", WHAT_A_PROJECT));
    var s = body.summary || {};
    var parts = [];
    if (s.stuck) parts.push(s.stuck + " stuck");
    if (s.you) parts.push(s.you + " wait on you");
    if (s.no_finish) parts.push(s.no_finish + " with no finish line");
    if (s.other) parts.push(s.other + (s.other === 1 ? " waits on someone else" : " wait on someone else"));
    if (s.track) parts.push(s.track + " on track");
    if (s.done_week) parts.push(s.done_week + " done this week");
    if (parts.length) box.appendChild(el("p", "v1-pj-summary", parts.join(" \u00b7 ")));
    var sec = el("section", "v1-group v1-pj-list");
    rows.forEach(function (r) { sec.appendChild(listRow(r)); });
    box.appendChild(sec);
    if (body.done_earlier) box.appendChild(el("p", "v1-pj-quiet", "Done earlier \u00b7 " + body.done_earlier));
    if (offers.length) {
      box.appendChild(el("h2", "v1-group-head", offers.length === 1 ? "1 group to sort" : offers.length + " groups to sort"));
      offers.forEach(function (o) { box.appendChild(offerCard(o, rows)); });
    }
  }
  function listRow(r) {
    var st = r.state || {};
    var b = el("button", "v1-pj-row");
    b.type = "button";
    b.setAttribute("data-project", r.id);
    b.setAttribute("data-word", st.word || "");
    var top = el("span", "v1-pj-row-top");
    top.appendChild(mark(st.word));
    top.appendChild(el("span", "v1-pj-name", r.name));
    top.appendChild(el("span", "v1-pj-count", countWords(r.count)));
    b.appendChild(top);
    var w = el("span", "v1-pj-word v1-pj-" + toneOf(st.word), st.label || "");
    b.appendChild(w);
    var line = el("span", "v1-pj-line", st.reason || "");
    b.appendChild(line);
    var foot = el("span", "v1-pj-foot");
    var who = (r.who_waits || []).length ? "For " + andList(r.who_waits) + "." : "Nobody named as waiting for it.";
    foot.appendChild(el("span", "", who));
    b.appendChild(foot);
    // When it will be done, with its basis (an older server: last touched).
    if (r.estimate && r.estimate.text) b.appendChild(estLine(r.estimate));
    else if (touched(r)) foot.appendChild(el("span", "v1-pj-age", touched(r)));
    var wrap = el("div", "v1-pj-row-wrap");
    wrap.appendChild(b);
    // "slipped, not told" / "owed news": Tell, as a sheet, from the list.
    if (r.owed) {
      var one = (r.who_waits || []).length === 1 ? r.who_waits[0] : "";
      var owed = btn("v1-pj-owed", r.owed, function () { tellFromList(r, one); });
      owed.setAttribute("aria-label", r.owed + ": tell " + (one || "them") + " what changed");
      wrap.appendChild(owed);
    }
    // Someone else's move: the reminder, ready to copy (the server's words).
    var rem = st.whose_move && st.whose_move.reminder;
    if (rem) {
      var box = el("div", "v1-pj-reminder");
      box.appendChild(el("span", "v1-pj-quiet v1-pj-block", "Reminder, ready to copy:"));
      box.appendChild(el("p", "", rem));
      box.appendChild(btn("v1-pj-btn", "Copy", function () {
        copyText(rem).then(function (ok) { say(ok ? "Copied" : "Couldn't copy it. Select the words and copy them yourself."); });
      }));
      wrap.appendChild(box);
    }
    b.setAttribute("aria-label", r.name + ", " + (st.label || "") + ", " + countWords(r.count) + ": open it");
    b.addEventListener("click", function () { openProject(r.id); });
    return wrap;
  }
  // The offer's first words, the desktop's (FirstSort.tsx offerHead): one
  // session is a piece of work of its own, never "These 1 sessions".
  function offerHead(n) {
    return n === 1 ? "This session looks like a piece of work of its own:" : "These " + n + " sessions look like one piece of work:";
  }
  function offerCard(o, rows) {
    var c = el("div", "v1-pj-offer");
    var n = (o.sessions || []).length;
    c.appendChild(el("p", "v1-pj-offer-head", offerHead(n) + " " + o.name));
    if (o.why) c.appendChild(el("p", "v1-pj-quiet", o.why));
    var acts = el("div", "v1-pj-acts");
    acts.appendChild(btn("v1-pj-btn v1-pj-primary", "Make it a project", function () {
      post("/api/projects/make", { offer_id: o.offer_id }).then(function (r) {
        if (!r.ok) { say(errWords(r, "Couldn't make the project.")); return; }
        readList();
      });
    }));
    acts.appendChild(btn("v1-pj-btn", "Not one", function () {
      post("/api/projects/not-one", { offer_id: o.offer_id }).then(function (r) {
        if (!r.ok) { say(errWords(r, "Couldn't skip it.")); return; }
        readList();
      });
    }));
    c.appendChild(acts);
    return c;
  }

  function estLine(e) {
    var line = el("span", "v1-pj-est v1-pj-est-" + (e.kind || "days"));
    line.appendChild(el("b", "", e.short));
    line.appendChild(document.createTextNode(": " + e.basis + "."));
    return line;
  }
  // How far it goes by itself: the server's words, a choice of three, each
  // route stop it holds with Go ahead, and what it did without asking.
  function limitLine(p) {
    var lim = p.limit;
    var w = el("div", "v1-pj-limit");
    w.setAttribute("data-limit", lim.to);
    var head = el("label", "v1-pj-limit-head");
    head.appendChild(el("span", "", "How far it goes by itself"));
    var pick = document.createElement("select");
    pick.className = "v1-pj-limit-pick";
    (lim.options || []).forEach(function (o) {
      var opt = document.createElement("option");
      opt.value = o.to;
      opt.textContent = o.label + (o.locked ? " (locked)" : "");
      if (o.to === lim.to) opt.selected = true;
      pick.appendChild(opt);
    });
    pick.addEventListener("change", function () {
      var o = (lim.options || []).filter(function (x) { return x.to === pick.value; })[0] || {};
      if (o.locked) { say("All the way is locked. " + (o.why || "")); pick.value = lim.to; return; }
      post("/api/project/" + encodeURIComponent(p.id) + "/limit", { to: pick.value }).then(function (r) {
        if (!r.ok) { say(errWords(r, "Couldn't change it.")); pick.value = lim.to; return; }
        P.page = r.body; hook("changed")();
      });
    });
    head.appendChild(pick);
    w.appendChild(head);
    w.appendChild(el("p", "v1-pj-quiet", lim.says));
    (lim.held || []).forEach(function (h) {
      var row = el("div", "v1-pj-limit-held");
      row.appendChild(el("p", "", h.title + " waits for your go " + h.what + "."));
      row.appendChild(btn("v1-pj-btn v1-pj-primary", "Go ahead", function () {
        post("/api/project/" + encodeURIComponent(p.id) + "/go", { key: h.key }).then(function (r) {
          if (!r.ok) { say(errWords(r, "Couldn't let it go on.")); return; }
          P.page = r.body; hook("changed")(); say(h.title + " goes on.");
        });
      }));
      w.appendChild(row);
    });
    var alone = lim.alone || [];
    if (alone.length) {
      var d = document.createElement("details");
      d.className = "v1-pj-limit-alone";
      d.appendChild(el("summary", "", "Done without asking \u00b7 " + alone.length));
      alone.forEach(function (a) {
        var row = el("div", "v1-pj-limit-step");
        row.appendChild(el("p", "", a.text + (a.at_words ? " \u00b7 " + a.at_words : "")));
        if (a.undo) {
          row.appendChild(btn("v1-pj-btn", "Undo", function () {
            post("/api/project/" + encodeURIComponent(p.id) + "/undo", { key: a.key }).then(function (r) {
              if (!r.ok) { say(errWords(r, "Couldn't undo it.")); return; }
              P.page = r.body; hook("changed")(); say("Stopped. The route asks you before it merges.");
            });
          }));
        } else if (a.cant_undo) row.appendChild(el("p", "v1-pj-quiet", a.cant_undo));
        d.appendChild(row);
      });
      w.appendChild(d);
    }
    return w;
  }
  function paintPage(box) {
    backRow(box, "Projects", function () { openProject(""); });
    var row = ((P.list && P.list.projects) || []).filter(function (r) { return r.id === P.open; })[0];
    var p = P.page;
    if (P.pageErr === "gone") { box.appendChild(el("p", "v1-empty", "This project is gone.")); return; }
    if (!p) {
      box.appendChild(el("h2", "v1-pj-title", row ? row.name : "Project"));
      if (P.pageErr) box.appendChild(el("p", "v1-empty", "Couldn't read this project. It tries again by itself."));
      return;
    }
    var st = p.state || {};
    var h = el("div", "v1-pj-head");
    h.appendChild(el("h2", "v1-pj-title", p.name));
    h.appendChild(el("span", "v1-pj-word v1-pj-" + toneOf(st.word), st.label || ""));
    box.appendChild(h);
    var people = (p.people || []).map(function (x) { return x.name; });
    box.appendChild(el("p", "v1-pj-quiet", [touched(p) ? "last touched " + touched(p) : "", people.length ? "for " + andList(people) : ""].filter(Boolean).join(" \u00b7 ")));
    var target = people[0] || "";
    var tell = btn("v1-pj-btn", target ? "Tell " + target + "\u2026" : "Tell someone\u2026", function () { tellSheet(p, target); });
    tell.id = "v1-pj-tell";
    box.appendChild(tell);

    var lede = ledeShown(p);
    var est = estimateShown(p);
    if (lede.length) {
      var l = el("p", "v1-pj-lede");
      l.textContent = lede.map(function (s) { return s.text; }).join(" ");
      box.appendChild(l);
      if (est) box.appendChild(estLine(est));
      // Only how old it is when a computer is not answering.
      var foot = ((p.lede && p.lede.foot) || "").split(" \u00b7 ").filter(function (x) { return x.indexOf("as of") === 0; })[0] || "";
      if (foot) box.appendChild(el("p", "v1-pj-quiet", foot.charAt(0).toUpperCase() + foot.slice(1) + "."));
    } else if (est) box.appendChild(estLine(est));
    // What is in the way and its one action first; the setting for how far
    // the routes go after (above them, on a phone, it pushed the action
    // below the fold).
    box.appendChild(threeBoxes(p));
    if (p.limit) box.appendChild(limitLine(p));
    box.appendChild(finishLine(p));
    box.appendChild(workList(p));
  }
  function threeBoxes(p) {
    var w = el("div", "v1-pj-boxes");
    var way = (p.in_the_way || {});
    var mv = way.whose_move || {};
    var whose = mv.who === "you" ? "your move" : mv.who ? mv.who + "\u2019s move" : "nobody\u2019s move";
    var a = el("section", "v1-pj-box" + (mv.who === "you" ? " v1-pj-box-you" : ""));
    a.appendChild(el("h3", "v1-pj-box-head", "In the way \u00b7 " + whose));
    a.appendChild(el("p", way.text ? "" : "v1-pj-unknown", way.text || "Nothing in the way that MindFlock knows of."));
    if (way.card) {
      a.appendChild(el("p", "v1-pj-quiet", ifNoAnswer(way.card.if_no_answer)));
      a.appendChild(btn("v1-pj-btn v1-pj-primary", "Answer", function () { hook("card")(way.card.id, way.card.hash); }));
    }
    if (mv.move === "finish_line" && noFinish(p)) {
      var sayIt = btn("v1-pj-btn v1-pj-primary", "Say the finish line", function () {
        var f = document.getElementById("v1-pj-finish-text");
        if (f) { f.scrollIntoView({ block: "center" }); f.focus(); }
      });
      sayIt.id = "v1-pj-say-finish";
      a.appendChild(sayIt);
    }
    var act = wayAct(way);
    if (act) {
      var go = btn("v1-pj-btn" + (way.card ? "" : " v1-pj-primary"), act.label, function () { followAct(act); });
      go.id = "v1-pj-way-act";
      a.appendChild(go);
    }
    w.appendChild(a);
    var now = el("section", "v1-pj-box");
    now.appendChild(el("h3", "v1-pj-box-head", "Happening now"));
    now.appendChild(el("p", p.now && p.now.text ? "" : "v1-pj-unknown", (p.now && p.now.text) || "No session is working on it."));
    w.appendChild(now);
    var nx = el("section", "v1-pj-box");
    nx.appendChild(el("h3", "v1-pj-box-head", "Next"));
    nx.appendChild(el("p", p.next && p.next.text ? "" : "v1-pj-unknown", (p.next && p.next.text) || "Nothing is planned next."));
    w.appendChild(nx);
    return w;
  }
  function finishLine(p) {
    var sec = el("section", "v1-pj-finish");
    var fl = p.finish_line || {};
    var sts = p.statements || [];
    sec.appendChild(el("h3", "v1-group-head", "Finish line"));
    if (!sts.length) {
      // The desktop's editor, on the phone (it had only the question, as
      // plain text, and no way to answer it).
      var ask0 = fl.ask || {};
      var form = el("div", "v1-pj-ask v1-pj-finish-form");
      var lab = el("label", "", ask0.question || "What will be true when this is done?");
      lab.setAttribute("for", "v1-pj-finish-text");
      form.appendChild(lab);
      var ta = el("textarea", "v1-pj-draft");
      ta.id = "v1-pj-finish-text";
      ta.rows = 3;
      ta.placeholder = "One point a line: The site shows the new opening hours";
      ta.value = P.finishDraft[p.id] != null ? P.finishDraft[p.id] : String(ask0.start || "");
      ta.addEventListener("input", function () { P.finishDraft[p.id] = ta.value; });
      form.appendChild(ta);
      form.appendChild(el("p", "v1-pj-quiet", "One point a line. Each is true only with proof: merged, deployed, checked live, or you saying it works."));
      var save = btn("v1-pj-btn v1-pj-primary", "Save the finish line", function () {
        var edit = finishPoints(ta.value);
        if (!edit.length) { say("Write what will be true when it is done, one point a line."); ta.focus(); return; }
        save.disabled = true;
        post("/api/project/" + encodeURIComponent(p.id) + "/statements", { edit: edit }).then(function (r) {
          save.disabled = false;
          if (!r.ok) { say(errWords(r, "Couldn't save the finish line.")); return; }
          delete P.finishDraft[p.id];
          if (r.body && r.body.id === p.id) { P.page = r.body; hook("changed")(); }
          readPage(p.id);
          readList();
          say(edit.length === 1 ? "Finish line saved: 1 point." : "Finish line saved: " + edit.length + " points.");
        }, function () { save.disabled = false; say("Couldn't save the finish line."); });
      });
      save.id = "v1-pj-finish-save";
      var acts0 = el("div", "v1-pj-acts");
      acts0.appendChild(save);
      form.appendChild(acts0);
      sec.appendChild(form);
      return sec;
    }
    sec.appendChild(el("p", "v1-pj-quiet", countWords(p.count) + (fl.agreed ? (fl.agreed_words ? " \u00b7 agreed " + fl.agreed_words : " \u00b7 agreed") : " \u00b7 not agreed yet")));
    if (!fl.agreed) {
      var ask = el("div", "v1-pj-ask");
      ask.appendChild(el("p", "", "Is this the finish line?"));
      var acts = el("div", "v1-pj-acts");
      acts.appendChild(btn("v1-pj-btn v1-pj-primary", "Sounds good", function () {
        post("/api/project/" + encodeURIComponent(p.id) + "/statements", { agree: true }).then(function (r) {
          if (!r.ok) { say(errWords(r, "Couldn't agree to it.")); return; }
          readPage(p.id);
          readList();
        });
      }));
      ask.appendChild(acts);
      ask.appendChild(el("p", "v1-pj-quiet", "To change a point, open the project on your computer."));
      sec.appendChild(ask);
    }
    var ol = el("ol", "v1-pj-points");
    sts.forEach(function (s) {
      var li = el("li", "v1-pj-point v1-pj-pt-" + (s.state || "open"));
      li.setAttribute("data-statement", s.id);
      var m = el("span", "v1-pj-pt-mark", s.state === "true" ? "\u2713" : s.state === "false" ? "\u2715" : "");
      m.setAttribute("aria-label", s.state === "true" ? "true" : s.state === "false" ? "failed" : "not yet");
      li.appendChild(m);
      var t = el("span", "v1-pj-pt-body");
      t.appendChild(el("span", "v1-pj-pt-text", s.text));
      var proof = (s.proof || []).map(function (x) { return proofText(x); }).filter(Boolean);
      if (proof.length) t.appendChild(el("span", "v1-pj-pt-proof", proof.join(" \u00b7 ")));
      else if (s.state !== "true" && (s.missing || []).length) t.appendChild(el("span", "v1-pj-pt-need", "Proof needed: " + kindWords(s.missing)));
      li.appendChild(t);
      ol.appendChild(li);
    });
    sec.appendChild(ol);
    return sec;
  }
  function workList(p) {
    var sec = el("section", "v1-pj-work");
    var work = p.work || [];
    sec.appendChild(el("h3", "v1-group-head", "Work in it"));
    if (!work.length) { sec.appendChild(el("p", "v1-pj-unknown", "No session in it yet.")); return sec; }
    work.forEach(function (w) {
      var b = btn("v1-pj-work-row", "", function () { hook("open")(w.device ? w.device + "::" + w.title : w.title); });
      b.appendChild(el("span", "v1-pj-name", w.title));
      var line = w.line || w.why || "";
      if (line) b.appendChild(el("span", "v1-pj-line", line));
      if (w.device) b.appendChild(el("span", "v1-pj-age", w.device));
      sec.appendChild(b);
    });
    return sec;
  }

  // ---- Tell, as a sheet --------------------------------------------------------
  // From a list row: the project's page is read first (who was told when),
  // then the sheet opens on the list; the row's names do if that read fails.
  function tellFromList(r, person) {
    getJSON("/api/project/" + encodeURIComponent(r.id)).then(function (x) {
      tellSheet(x.ok && x.body ? x.body : rowAsPage(r), person);
    }, function () { tellSheet(rowAsPage(r), person); });
  }
  function rowAsPage(r) {
    return { id: r.id, name: r.name, people: (r.who_waits || []).map(function (n) { return { name: n }; }) };
  }
  // After Tell: the open page, or the list Tell was opened from.
  function readAfterTell(id) {
    if (P.open === id) readPage(id);
    else readList();
  }
  function closeTell() {
    var s = document.getElementById("v1-pj-tell-sheet");
    if (s) s.remove();
  }
  function tellSheet(p, person) {
    closeTell();
    var sheet = el("div", "sheet v1-pj-sheet");
    sheet.id = "v1-pj-tell-sheet";
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    sheet.setAttribute("aria-label", "Tell about " + p.name);
    var boxEl = el("div", "sheet-box");
    sheet.appendChild(boxEl);
    sheet.addEventListener("click", function (e) { if (e.target === sheet) closeTell(); });
    (document.getElementById("home") || document.body).appendChild(sheet);
    if (person) tellFor(boxEl, p, person);
    else pickPerson(boxEl, p);
  }
  function pickPerson(boxEl, p) {
    boxEl.textContent = "";
    sheetHead(boxEl, "Tell someone about " + p.name);
    var list = el("div", "v1-pj-acts v1-pj-people");
    (p.people || []).forEach(function (x) {
      list.appendChild(btn("v1-pj-btn", x.name, function () { tellFor(boxEl, p, x.name); }));
    });
    boxEl.appendChild(list);
    var f = el("form", "v1-pj-typed");
    var inp = el("input", "v1-pj-input");
    inp.type = "text";
    inp.placeholder = "Or type a name";
    inp.setAttribute("aria-label", "A name");
    f.appendChild(inp);
    f.appendChild(btn("v1-pj-btn", "Show what changed"));
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      var n = inp.value.trim();
      if (n) tellFor(boxEl, p, n);
    });
    boxEl.appendChild(f);
    var acts = el("div", "sheet-actions");
    acts.appendChild(btn("", "Cancel", closeTell));
    boxEl.appendChild(acts);
  }
  function sheetHead(boxEl, title) {
    var h = el("div", "v1-pj-sheet-head");
    h.appendChild(el("div", "sheet-title", title));
    var x = btn("v1-pj-x", "\u00d7", closeTell);
    x.setAttribute("aria-label", "Close");
    h.appendChild(x);
    boxEl.appendChild(h);
  }
  function tellFor(boxEl, p, person) {
    boxEl.textContent = "";
    var who = (p.people || []).filter(function (x) { return x.name === person; })[0];
    sheetHead(boxEl, who && who.told_at ? "What changed since you told " + person : "Tell " + person);
    boxEl.appendChild(el("p", "v1-pj-sub", [p.name, who && who.role ? person + ", " + who.role : person].join(" \u00b7 ")));
    var wait = el("p", "v1-pj-quiet", "Reading what changed\u2026");
    boxEl.appendChild(wait);
    getJSON("/api/project/" + encodeURIComponent(p.id) + "/tell?person=" + encodeURIComponent(person)).then(function (r) {
      wait.remove();
      if (!r.ok || !r.body) {
        boxEl.appendChild(el("p", "v1-pj-unknown", r.status === 404 || r.status === 405
          ? "This computer's MindFlock can't say what changed yet."
          : errWords(r, "Couldn't read what changed.")));
        var a0 = el("div", "sheet-actions");
        a0.appendChild(btn("", "Close", closeTell));
        boxEl.appendChild(a0);
        return;
      }
      tellBody(boxEl, p, person, r.body);
    });
  }
  function draftFrom(person, name, items, on) {
    var lines = items.filter(function (_, i) { return on[i]; }).map(function (it) {
      var pr = proofText(it.proof).replace(/[.\s]+$/, "");
      return it.text.replace(/[.\s]+$/, "") + (pr ? " (" + pr + ")" : "") + ".";
    });
    if (!lines.length) return "";
    return ["Hi " + person + ", a short update on " + name + ".", ""].concat(lines).join("\n");
  }
  function tellBody(boxEl, p, person, t) {
    var items = t.items || [];
    var on = items.map(function (it) { return !!it.on; });
    boxEl.appendChild(el("p", "v1-pj-quiet", t.told_words ? "Last told " + t.told_words + "." : "Not told yet."));
    var ta = el("textarea", "v1-pj-draft");
    ta.rows = 6;
    ta.setAttribute("aria-label", "The draft");
    ta.value = t.draft || draftFrom(person, p.name, items, on);
    var typed = false;
    ta.addEventListener("input", function () { typed = true; });
    if (items.length) {
      var ul = el("ul", "v1-pj-tell-items");
      items.forEach(function (it, i) {
        var li = el("li");
        var lab = el("label");
        var cb = el("input");
        cb.type = "checkbox";
        cb.checked = on[i];
        cb.addEventListener("change", function () {
          on[i] = cb.checked;
          if (!typed) ta.value = draftFrom(person, p.name, items, on);
        });
        lab.appendChild(cb);
        var sp = el("span");
        sp.appendChild(el("span", "", it.text));
        if (proofText(it.proof)) sp.appendChild(el("span", "v1-pj-quiet v1-pj-block", proofText(it.proof)));
        lab.appendChild(sp);
        li.appendChild(lab);
        ul.appendChild(li);
      });
      boxEl.appendChild(ul);
    } else boxEl.appendChild(el("p", "v1-pj-unknown", "Nothing changed since " + person + " was last told."));
    boxEl.appendChild(ta);
    boxEl.appendChild(el("p", "v1-pj-quiet", "MindFlock never sends this. Copying marks " + person + " as told today (Undo)."));
    var acts = el("div", "sheet-actions");
    var copy = btn("v1-pj-copy", "Copy", function () { copyAndTell(p, person, ta.value); });
    acts.appendChild(copy);
    boxEl.appendChild(acts);
  }
  function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return false; });
    } catch (e) { /* falls through */ }
    return Promise.resolve(false);
  }
  function copyAndTell(p, person, text) {
    copyText(text).then(function (ok) {
      if (!ok) { say("Couldn't copy it. Select the words and copy them yourself."); return; }
      closeTell();
      var url = "/api/project/" + encodeURIComponent(p.id) + "/told";
      post(url, { person: person }).then(function (r) {
        if (r.status === 404 || r.status === 405) { say("Copied. This computer's MindFlock can't keep who was told yet."); return; }
        if (!r.ok || !r.body) { say("Copied. " + errWords(r, "Couldn't mark " + person + " as told.")); return; }
        var undo = r.body.undo;
        readAfterTell(p.id);
        say("Copied. " + person + " is marked as told today.", undo ? "Undo" : "", function () {
          post(url, { person: person, undo: undo }).then(function (u) {
            if (!u.ok) say(errWords(u, "Couldn't undo it."));
            readAfterTell(p.id);
          });
        });
      });
    });
  }

  // A short line at the foot, with one action or none (the Home's look).
  function say(text, label, fn) {
    if (P.toast) P.toast.remove();
    var t = el("div", "v1-work-toast");
    t.setAttribute("role", "status");
    t.appendChild(el("span", "", text));
    if (label && fn) {
      t.appendChild(btn("v1-work-toast-btn", label, function () { t.remove(); P.toast = null; fn(); }));
    }
    document.body.appendChild(t);
    P.toast = t;
    setTimeout(function () { if (P.toast === t) { t.remove(); P.toast = null; } }, UNDO_MS);
  }

  return {
    paint: paint, refresh: refresh, onEvent: onEvent, pill: pill, sig: sig,
    open: openProject, opened: function () { return P.open; },
    take: function (body) { P.list = body; },
    // For tests (verify/ and tests/unit): the pure parts.
    countWords: countWords, ifNoAnswer: ifNoAnswer, wayAct: wayAct, ageWords: ageWords, andList: andList, draftFrom: draftFrom, toneOf: toneOf, proofText: proofText, offerHead: offerHead,
    finishPoints: finishPoints, ledeShown: ledeShown, estimateShown: estimateShown,
  };
})();

if (typeof window !== "undefined") window.MindFlockProjects = MindFlockProjects;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockProjects;
