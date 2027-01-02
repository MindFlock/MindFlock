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
    // w200: nothing is offered to sort any more (MindFlock sorts the work
    // into projects by itself); "sort" stays 0 for the pill's older reader.
    var n = body.projects.filter(function (r) { return !r.folded; }).length;
    return { n: n, you: Math.max(0, Number(s.you) || 0), sort: 0 };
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
    // "Since you last looked" counts from when the person leaves a page.
    if (P.open && P.open !== id) post("/api/project/" + encodeURIComponent(P.open) + "/looked", {});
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

  // ---- the row (core.project_rows: the words the desktop and Home say) ---------
  function sessionsWords(n) { return n === 1 ? "1 session" : (n || 0) + " sessions"; }
  function nowWord(kind) {
    return { moving: "Moving" /*w:state.moving*/, stuck: "Stuck", waiting: "Now", idle: "Idle" /*w:state.idle*/, done: "Done" }[kind || ""] || "";
  }
  // built · checked · merging · shipped, the desktop's: done ones ticked,
  // the current one a filled dot and its -ing word, the rest grey; even
  // gaps, no separator to stick to a word.
  function stepsEl(steps) {
    var w = el("span", "v1-pj-steps");
    var now = (steps || []).filter(function (x) { return x.state === "now"; })[0];
    w.setAttribute("role", "img");
    w.setAttribute("aria-label", now ? "Now: " + now.label : "Every step done");
    (steps || []).forEach(function (x) {
      var t = el("span", "v1-pj-step v1-pj-step-" + x.state, (x.state === "done" ? "\u2713 " : x.state === "now" ? "\u25cf " : "") + x.label + (x.note ? " (" + x.note + ")" : ""));
      t.setAttribute("aria-hidden", "true");
      w.appendChild(t);
    });
    return w;
  }
  // A dot only when it needs the person; an empty place otherwise.
  function needsMark(n) {
    var m = el("span", "v1-pj-mark" + (n ? " v1-pj-g-you" : " v1-pj-g-none"));
    m.setAttribute("aria-hidden", "true");
    return m;
  }
  // What a card's button says when it is not answered here: named for the
  // item, never "Answer" on a failure or on finished work.
  var LOOK_KINDS = ["review", "ready_to_check", "ready_for_pr"];
  var FAILED_KINDS = ["failed_stop", "halted", "checks", "checks_failed", "verify", "scheduled_failure", "unattended", "agent_closed", "agent_stopped", "pr_checks"];
  function cardAct(kind) {
    if (LOOK_KINDS.indexOf(kind) >= 0) return "Look it over";
    if (FAILED_KINDS.indexOf(kind) >= 0) return "See what failed";
    return "Answer";
  }

  function paintList(box) {
    backRow(box, "Home", function () { hook("home")(); });
    box.appendChild(el("h2", "v1-pj-list-head", "Projects"));
    var body = P.list;
    if (!body) {
      for (var k = 0; k < 4; k++) { var g = el("div", "v1-row v1-ghost"); g.setAttribute("aria-hidden", "true"); box.appendChild(g); }
      return;
    }
    var rows = body.projects || [];
    if (!rows.length) {
      box.appendChild(el("p", "v1-empty", "Projects appear here by themselves as soon as you start work."));
      return;
    }
    var shown = rows.filter(function (r) { return !r.folded; });
    var quiet = rows.filter(function (r) { return r.folded && r.group !== "done"; });
    var done = rows.filter(function (r) { return r.folded && r.group === "done"; });
    var sec = el("section", "v1-group v1-pj-list");
    shown.forEach(function (r) { sec.appendChild(listRow(r)); });
    // What needs you outside every project: the rows plus this are the
    // Needs you number.
    var away = body.not_in_project || 0;
    if (away) {
      var a = btn("v1-pj-row v1-pj-away", "", function () { hook("card")("", "#needs-you"); });
      var at = el("span", "v1-pj-row-top");
      at.appendChild(needsMark(away));
      at.appendChild(el("span", "v1-pj-name", "Not in a project"));
      at.appendChild(el("span", "v1-pj-needs-n", "needs you: " + away));
      a.appendChild(at);
      sec.appendChild(a);
    }
    if (!shown.length && !away) sec.appendChild(el("p", "v1-pj-quiet", "Nothing is going on right now."));
    box.appendChild(sec);
    fold(box, "Quiet", quiet);
    fold(box, "Done earlier", done);
  }
  function fold(box, label, rows) {
    if (!rows.length) return;
    var d = el("details", "v1-pj-fold");
    d.appendChild(el("summary", "", label + " \u00b7 " + rows.length));
    rows.forEach(function (r) { d.appendChild(listRow(r)); });
    box.appendChild(d);
  }
  function listRow(r) {
    var status = r.status || (r.state && r.state.label) || "";
    var b = el("button", "v1-pj-row");
    b.type = "button";
    b.setAttribute("data-project", r.id);
    b.setAttribute("data-group", r.group || "idle");
    // The first line: the dot, the name and "needs you: 2" right after it,
    // then the sessions and the time; the status; the steps.
    var top = el("span", "v1-pj-row-top");
    top.appendChild(needsMark(r.needs_you));
    top.appendChild(el("span", "v1-pj-name", r.name));
    if (r.needs_you) top.appendChild(el("span", "v1-pj-needs-n", "needs you: " + r.needs_you));
    top.appendChild(el("span", "v1-pj-grow"));
    if (touched(r)) top.appendChild(el("span", "v1-pj-age", touched(r)));
    b.appendChild(top);
    b.appendChild(el("span", "v1-pj-line", [r.sessions != null ? sessionsWords(r.sessions) : "", status].filter(Boolean).join(" \u00b7 ")));
    var foot = el("span", "v1-pj-foot");
    if (r.steps && r.steps.length) foot.appendChild(stepsEl(r.steps));
    if ((r.reports_to || []).length) foot.appendChild(el("span", "v1-pj-quiet", "reports to " + andList(r.reports_to)));
    b.appendChild(foot);
    b.setAttribute("aria-label", r.name + (r.needs_you ? ": needs you: " + r.needs_you : "") + ": " + status + ": open it");
    b.addEventListener("click", function () { openProject(r.id); });
    var wrap = el("div", "v1-pj-row-wrap");
    wrap.appendChild(b);
    return wrap;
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
  // A project's page (w200, the desktop's): arriving, two lines say where
  // it stands (what it is doing now, what finished since you last looked);
  // then "Open <session>", its cards, its sessions, what is left, History.
  function paintPage(box) {
    backRow(box, "Projects", function () { openProject(""); });
    var listed = ((P.list && P.list.projects) || []).filter(function (r) { return r.id === P.open; })[0];
    var p = P.page;
    if (P.pageErr === "gone") { box.appendChild(el("p", "v1-empty", "This project is gone.")); return; }
    if (!p) {
      box.appendChild(el("h2", "v1-pj-title", listed ? listed.name : "Project"));
      if (P.pageErr) box.appendChild(el("p", "v1-empty", "Couldn't read this project. It tries again by itself."));
      return;
    }
    var r = p.row || listed || { now: {}, since: {}, cards: [], steps: [], reports_to: [] };
    var h = el("div", "v1-pj-head");
    h.appendChild(needsMark(r.needs_you));
    h.appendChild(el("h2", "v1-pj-title", p.name));
    if (r.needs_you) h.appendChild(el("span", "v1-pj-needs-n", "needs you: " + r.needs_you));
    box.appendChild(h);
    // One line: the last change, who it reports to, then what it is tied to.
    var meta = [];
    if (r.touched_words) meta.push("last change " + r.touched_words);
    if ((r.reports_to || []).length) meta.push("reports to " + andList(r.reports_to));
    var prs = (p.tied_to && p.tied_to.prs) || [];
    var tix = (p.tied_to && p.tied_to.tickets) || [];
    var tied = el("p", "v1-pj-tied");
    if (meta.length) tied.appendChild(el("span", "v1-pj-quiet", meta.join(" \u00b7 ")));
    if (meta.length || prs.length || tix.length) box.appendChild(tied);
    if (prs.length || tix.length) {
      prs.forEach(function (x) {
        var a = el("a", "v1-pj-link", x.number ? "PR #" + x.number + (x.merged ? " (merged)" : "") : "pull request");
        a.href = x.url; a.target = "_blank"; a.rel = "noopener noreferrer";
        tied.appendChild(a);
      });
      // Its tickets (made from a ticket or an epic): "SC-12 Refunds", a done one ticked.
      tix.forEach(function (k) {
        var id = String(k.id || "").toUpperCase();
        var words = (k.done ? "\u2713 " : "") + (k.name && k.name.toUpperCase() !== id ? id + " " + k.name : id);
        var t;
        if (k.url) { t = el("a", "v1-pj-link", words); t.href = k.url; t.target = "_blank"; t.rel = "noopener noreferrer"; }
        else t = el("span", "v1-pj-link", words);
        if (k.done) t.className += " v1-pj-link-done";
        tied.appendChild(t);
      });
    }
    // The two lines on arrival: how many things need you, or what moves,
    // with the one filled button named for its session; what moves
    // meanwhile; what changed since you looked.
    var nw = r.now || {};
    var now = el("p", "v1-pj-now v1-pj-now-" + (nw.kind || "idle"));
    // With cards the line is their count: the first card, right under it,
    // says what it is, so it is said once.
    var nc = (r.cards || []).length;
    if (!nc) now.appendChild(el("b", "", nowWord(nw.kind) || "Now"));
    now.appendChild(document.createTextNode(nc ? (nc === 1 ? "1 thing needs you" : nc + " things need you") : " " + (nw.text || r.status || "")));
    box.appendChild(now);
    if (p.go && p.go.title) {
      var go = btn("v1-pj-btn v1-pj-primary v1-pj-go", "Open " + p.go.title + " \u203a", function () { hook("open")(p.go.title); });
      go.id = "v1-pj-go";
      box.appendChild(go);
    }
    if (nw.moving) box.appendChild(el("p", "v1-pj-moving", nw.moving));
    if (r.since && r.since.text) box.appendChild(el("p", "v1-pj-quiet v1-pj-since", r.since.text));
    if (r.steps && r.steps.length) box.appendChild(stepsEl(r.steps));
    // Needs you: each card whole, its button named for what it is; only
    // the first filled.
    if ((r.cards || []).length) {
      var wait = el("section", "v1-pj-waiting");
      wait.appendChild(el("h3", "v1-pj-h", "Needs you \u00b7 " + r.cards.length));
      r.cards.forEach(function (c, i) {
        var card = el("div", "v1-pj-card");
        card.appendChild(el("p", "", c.text || "A question for you"));
        card.appendChild(el("p", "v1-pj-quiet", [c.title, c.age_words].filter(Boolean).join(" \u00b7 ")));
        card.appendChild(btn("v1-pj-btn" + (i ? "" : " v1-pj-primary"), cardAct(c.kind), function () { hook("card")(c.id, c.hash); }));
        wait.appendChild(card);
      });
      box.appendChild(wait);
    }
    box.appendChild(workList(p));
    var left = p.left || [];
    if (left.length || (p.statements || []).length) {
      var ls = el("section", "v1-pj-left");
      ls.appendChild(el("h3", "v1-pj-h", "Left before it is done"));
      var ul = el("ul", "");
      left.forEach(function (t) { ul.appendChild(el("li", "", t)); });
      if (!left.length) ul.appendChild(el("li", "", "Nothing: it is done."));
      ls.appendChild(ul);
      box.appendChild(ls);
    }
    if ((p.statements || []).length) box.appendChild(finishLine(p));
    // The phone has no ⋯: how far it goes stays reachable, at the foot.
    if (p.limit) box.appendChild(limitLine(p));
    var hist = p.history || [];
    if (hist.length) {
      var d = el("details", "v1-pj-fold");
      d.appendChild(el("summary", "", "History \u00b7 " + hist.length));
      hist.forEach(function (x) { d.appendChild(el("p", "", x.text + (x.age_words ? " \u00b7 " + x.age_words : ""))); });
      box.appendChild(d);
    }
  }
  function finishLine(p) {
    var sec = el("section", "v1-pj-finish");
    var fl = p.finish_line || {};
    var sts = p.statements || [];
    sec.appendChild(el("h3", "v1-group-head", "Finish line"));
    sec.appendChild(el("p", "v1-pj-quiet", countWords(p.count) + (fl.agreed ? (fl.agreed_words ? " \u00b7 agreed " + fl.agreed_words : " \u00b7 agreed") : " \u00b7 not agreed yet")));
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
    sec.appendChild(el("h3", "v1-pj-h", "Sessions \u00b7 " + work.length));
    if (!work.length) { sec.appendChild(el("p", "v1-pj-unknown", "No session in it yet.")); return sec; }
    work.forEach(function (w) {
      var b = btn("v1-pj-work-row", "", function () { hook("open")(w.device ? w.device + "::" + w.title : w.title); });
      b.appendChild(el("span", "v1-pj-name", w.title));
      var line = w.line || w.why || "";
      if (line) b.appendChild(el("span", "v1-pj-line", line));
      // The computer only when it is another one.
      if (w.device) b.appendChild(el("span", "v1-pj-age", "on " + w.device));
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
    countWords: countWords, ifNoAnswer: ifNoAnswer, wayAct: wayAct, ageWords: ageWords, andList: andList, draftFrom: draftFrom, toneOf: toneOf, proofText: proofText,
    sessionsWords: sessionsWords, nowWord: nowWord, cardAct: cardAct,
    finishPoints: finishPoints, ledeShown: ledeShown, estimateShown: estimateShown,
  };
})();

if (typeof window !== "undefined") window.MindFlockProjects = MindFlockProjects;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockProjects;
