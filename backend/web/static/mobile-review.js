/* MindFlock phone page — the Ready to check section of the Flock Home (mobile.js FLOCK).
 *
 * The open check cards (GET /api/todo/review, docs/vision/todo.md "Check
 * cards") as one group on Home, inside the summary line at the top (mobile.js
 * flockDigestPaint reads count()): work an agent
 * finished on a branch that hasn't shipped, with what it says it did and how
 * you can check it. A row shows the task, its session, the diff size, the PR
 * and how many claims came with proof; a tap opens it: the claims (✓ ✗ ?)
 * with how each was checked, the check-it-yourself steps (Works / Doesn't →
 * POST …/step), and Looks good / Send back (with a note) / Have an agent
 * check (POST …/verdict, …/check).
 *
 * A seam: delete this file and its <script> line in mobile.html and Home has
 * no Ready to check group, nothing else changes. A server without the
 * endpoint (404) or with no open cards draws nothing. mobile.js only calls
 * window.MindFlockHomeReview.mount(sectionEl, hooks), .refresh(force),
 * .count(), .sessions() and .holding().
 */
var MindFlockHomeReview = (function () {
  "use strict";
  var REFRESH_MS = 15000;      // cards change when a turn ends: slow
  var MAX_SHOWN = 4;
  var API = "/api/todo/review";
  var state = {
    cards: [], at: 0, busy: false, host: null, hooks: null, more: false, sig: "",
    open: {},      // card id → expanded
    note: {},      // card id → the Send back box is open
    draft: {},     // card id → the note typed so far
    err: {},       // card id → the last error, said in the card
    sending: {},   // card id → a verdict/check is on its way
    dirty: false,  // a redraw waited for the note box to lose focus
  };

  function isOpen(c) {
    return !!c && typeof c === "object" && !!c.id && (!c.verdict || !c.verdict.state || c.verdict.state === "open");
  }
  function openCards(cards) {
    return (cards || []).filter(isOpen).sort(function (a, b) {
      return (Number(b.finished_at) || 0) - (Number(a.finished_at) || 0);   // newest first
    });
  }
  function withProof(c) {
    return (c.claims || []).filter(function (k) {
      var r = k && k.evidence && k.evidence.result;
      return r === "pass" || r === "fail";
    }).length;
  }
  function failed(c) {
    return (c.claims || []).filter(function (k) { return k && k.evidence && k.evidence.result === "fail"; }).length +
      (c.steps || []).filter(function (s) { return s && s.result === "doesnt"; }).length;
  }
  // "3 of 4 checked", "claims, no proof", "" (no claims at all).
  function proofLine(c) {
    var n = (c.claims || []).length;
    if (!n) return "";
    var p = withProof(c);
    if (!p) return "claims, no proof";
    return p + " of " + n + " checked";
  }
  function diffLine(c) {
    var d = c.diff || {};
    var parts = [];
    if (d.added != null || d.removed != null) parts.push("+" + (Number(d.added) || 0) + " \u2212" + (Number(d.removed) || 0));
    if (d.files != null) parts.push((Number(d.files) || 0) + (Number(d.files) === 1 ? " file" : " files"));
    return parts.join(" \u00b7 ");
  }
  function checking(c) {
    var s = c.check && String(c.check.state || "");
    return !!c.check && !/^(done|finished|failed|error|closed)$/.test(s);
  }
  function mark(result) {
    return result === "pass" ? "\u2713" : result === "fail" ? "\u2717" : "?";
  }
  function byWords(e) {
    if (!e || !e.by) return "";
    return e.by === "independent" ? "checked by another agent" : e.by === "you" ? "checked by you" : "the agent's check";
  }

  // The note box holds focus: a redraw would throw away the keyboard. A
  // fetch that lands meanwhile waits (dirty) for the next one after it.
  function typing() {
    var a = typeof document !== "undefined" && document.activeElement;
    return !!(a && state.host && state.host.contains(a) && a.tagName === "TEXTAREA");
  }

  // Unforced: when the cards' mark moved (window.MindFlockMarks,
  // mobile-home.js), or every REFRESH_MS from a server without marks.
  function marks() { return typeof window !== "undefined" ? window.MindFlockMarks : null; }
  function fetchNow(force) {
    if (state.busy) return;
    var M = marks();
    if (!force && (M ? !M.due("review", state.at, REFRESH_MS) : Date.now() - state.at < REFRESH_MS)) return;
    var under = M ? M.mark("review") : undefined;
    state.busy = true;
    fetch(API, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        state.busy = false;
        state.at = Date.now();
        if (j && M) M.saw("review", under);
        // No endpoint (an older server, 404) or no cards: no group.
        state.cards = j && Array.isArray(j.cards) ? j.cards : [];
        paint();
      }, function () { state.busy = false; state.at = Date.now(); });
  }
  // Redraw only when something changed, and never under a thumb that is typing.
  function paint() {
    var sig = JSON.stringify(openCards(state.cards));
    if (sig === state.sig && !state.dirty) return;
    if (typing()) { state.dirty = true; return; }
    render();
  }

  function post(c, path, body) {
    return fetch(API + "/" + encodeURIComponent(c.id) + path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      if (r.ok) return r.json().catch(function () { return {}; });
      return r.json().catch(function () { return {}; }).then(function (j) {
        var msg = j && (j.error || j.detail);
        throw new Error(typeof msg === "string" && msg ? msg : "HTTP " + r.status);
      });
    });
  }
  // A returned card (the server's newest word on it) replaces ours.
  function adopt(c, j) {
    var fresh = j && (j.card || (j.id === c.id ? j : null));
    if (fresh && fresh.id === c.id) {
      state.cards = state.cards.map(function (x) { return x.id === c.id ? fresh : x; });
    }
  }

  function step(c, i, result) {
    var s = c.steps[i];
    var was = s.result;
    s.result = was === result ? null : result;   // a second tap takes it back
    delete state.err[c.id];
    render();
    post(c, "/step", { index: i, result: s.result }).then(function (j) {
      adopt(c, j);
      render();
    }).catch(function (e) {
      s.result = was;
      state.err[c.id] = "Couldn't save that step: " + e.message;
      render();
    });
  }
  function verdict(c, v, note) {
    if (state.sending[c.id]) return;
    state.sending[c.id] = v;
    delete state.err[c.id];
    render();
    var body = { verdict: v };
    if (note) body.note = note;
    post(c, "/verdict", body).then(function (j) {
      // Looks good and Dismiss were instant, with no way back. Where the
      // server can take it back (nothing shipped; a Send back has already
      // typed its note into the agent) a line offers Undo for a while.
      if (undoable(v, j)) offerUndo(c, v);
      delete state.sending[c.id];
      delete state.note[c.id];
      delete state.draft[c.id];
      delete state.open[c.id];
      // It leaves the group here and now; the next fetch says the rest.
      state.cards = state.cards.filter(function (x) { return x.id !== c.id; });
      render();
      fetchNow(true);
    }).catch(function (e) {
      delete state.sending[c.id];
      state.err[c.id] = (v === "send_back" ? "Couldn't send it back: " : "Couldn't save that: ") + e.message;
      render();
    });
  }
  // Whether the server can reopen the card after `v` (the desktop's
  // verdictUndoable): a Looks good that shipped nothing, or a dismissal.
  function undoable(v, reply) {
    if (v === "dismiss") return true;
    if (v !== "looks_good") return false;
    return !(reply && reply.shipping);
  }
  var UNDO_MS = 8000;
  function offerUndo(c, v) {
    if (state.undo && state.undo.timer) clearTimeout(state.undo.timer);
    var u = { c: c, v: v, timer: 0 };
    u.timer = setTimeout(function () { if (state.undo === u) { state.undo = null; render(); } }, UNDO_MS);
    state.undo = u;
  }
  function undoVerdict() {
    var u = state.undo;
    if (!u) return;
    clearTimeout(u.timer);
    state.undo = null;
    render();
    post(u.c, "/verdict", { verdict: "reopen" }).then(function () { fetchNow(true); }).catch(function (e) {
      state.err[u.c.id] = "Couldn't undo that: " + e.message;
      fetchNow(true);
    });
  }
  function undoLine() {
    var u = state.undo;
    var line = el("div", "fl-rv-undo");
    line.setAttribute("role", "status");
    line.appendChild(el("span", "fl-rv-undo-text", (u.v === "dismiss" ? "Dismissed" : "Marked as checked") + ": " + (u.c.title || u.c.session || "it")));
    line.appendChild(btn("fl-rv-pill fl-rv-undo-btn", "Undo", undoVerdict));
    return line;
  }
  function agentCheck(c) {
    if (state.sending[c.id] || checking(c)) return;
    state.sending[c.id] = "check";
    delete state.err[c.id];
    render();
    post(c, "/check", {}).then(function (j) {
      delete state.sending[c.id];
      adopt(c, j);
      var now = state.cards.filter(function (x) { return x.id === c.id; })[0] || c;
      if (!now.check) now.check = { session: (j && j.session) || "", state: "running" };
      render();
      fetchNow(true);
    }).catch(function (e) {
      delete state.sending[c.id];
      state.err[c.id] = "Couldn't start a check: " + e.message;
      render();
    });
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function btn(cls, text, run) {
    var b = el("button", cls, text);
    b.type = "button";
    b.addEventListener("click", function (ev) { ev.stopPropagation(); run(ev); });
    return b;
  }
  function sessionLink(title) {
    var h = state.hooks;
    if (title && h && h.has(title)) {
      var s = btn("fl-todo-session fl-rv-session", h.name(title), function () { h.open(title); });
      s.setAttribute("aria-label", "Open session " + h.name(title));
      return s;
    }
    return el("span", "fl-rv-session-off", title || "");
  }

  function card(c) {
    var opened = !!state.open[c.id];
    var box = el("div", "fl-rv" + (opened ? " fl-rv-open" : "") + (failed(c) ? " fl-rv-failed" : ""));
    box.setAttribute("data-review", c.id);

    var top = el("div", "fl-rv-top");
    var title = btn("fl-rv-title", c.title || c.branch || c.session || "Finished work", function () {
      state.open[c.id] = !opened;
      render();
    });
    title.setAttribute("aria-expanded", opened ? "true" : "false");
    top.appendChild(title);
    top.addEventListener("click", function () { title.click(); });

    var meta = el("div", "fl-rv-meta");
    meta.appendChild(sessionLink(c.session));
    var bits = [diffLine(c)];
    if (c.pr && c.pr.number) bits.push("PR #" + c.pr.number);
    var proof = proofLine(c);
    meta.appendChild(document.createTextNode(bits.filter(Boolean).map(function (b) { return " \u00b7 " + b; }).join("")));
    if (proof) {
      meta.appendChild(document.createTextNode(" \u00b7 "));
      meta.appendChild(el("span", "fl-rv-proof" + (withProof(c) ? "" : " fl-rv-noproof"), proof));
    }
    var f = failed(c);
    if (f) {
      meta.appendChild(document.createTextNode(" \u00b7 "));
      meta.appendChild(el("span", "fl-rv-bad", f + " failed"));
    }
    if (checking(c)) {
      meta.appendChild(document.createTextNode(" \u00b7 "));
      meta.appendChild(el("span", "fl-rv-checking", "an agent is checking"));
    }
    top.appendChild(meta);
    box.appendChild(top);

    if (opened) box.appendChild(detail(c));
    if (state.err[c.id]) box.appendChild(el("div", "fl-todo-err fl-rv-err", state.err[c.id]));
    return box;
  }

  function detail(c) {
    var d = el("div", "fl-rv-detail");
    var claims = c.claims || [];
    if (claims.length) {
      d.appendChild(el("div", "fl-rv-sub", "What it says it did"));
      var ul = el("ul", "fl-rv-claims");
      claims.forEach(function (k) {
        var e = (k && k.evidence) || {};
        var r = e.result === "pass" || e.result === "fail" ? e.result : "none";
        var li = el("li", "fl-rv-claim fl-rv-" + r);
        var m = el("span", "fl-rv-mark", mark(r));
        m.setAttribute("aria-label", r === "pass" ? "checked, passed" : r === "fail" ? "checked, failed" : "no proof");
        li.appendChild(m);
        var body = el("div", "fl-rv-claim-body");
        body.appendChild(el("div", "fl-rv-claim-text", k && k.text || ""));
        // A claim with no proof (core/decisions.py NO_PROOF, the desktop's
        // CheckCardDetail NO_PROOF).
        var how = r === "none" ? "the agent says so; not checked" : [e.how, byWords(e)].filter(Boolean).join(" \u2014 ");
        if (how) body.appendChild(el("div", "fl-rv-how", how));
        if (e.link) {
          var a = el("a", "fl-rv-link", "See the proof");
          a.href = e.link;
          a.target = "_blank";
          a.rel = "noopener";
          body.appendChild(a);
        }
        li.appendChild(body);
        ul.appendChild(li);
      });
      d.appendChild(ul);
    }
    var steps = c.steps || [];
    if (steps.length) {
      d.appendChild(el("div", "fl-rv-sub", "Check it yourself"));
      var ol = el("ol", "fl-rv-steps");
      steps.forEach(function (s, i) {
        var li = el("li", "fl-rv-step" + (s.result ? " fl-rv-step-" + s.result : ""));
        var body = el("div", "fl-rv-step-body");
        body.appendChild(el("div", "fl-rv-step-text", s.text || ""));
        if (s.expect) body.appendChild(el("div", "fl-rv-how", "Expect: " + s.expect));
        li.appendChild(body);
        var row = el("div", "fl-rv-step-btns");
        var works = btn("fl-rv-pill fl-rv-works", "Works", function () { step(c, i, "works"); });
        works.setAttribute("aria-pressed", s.result === "works" ? "true" : "false");
        var nope = btn("fl-rv-pill fl-rv-doesnt", "Doesn\u2019t", function () { step(c, i, "doesnt"); });
        nope.setAttribute("aria-pressed", s.result === "doesnt" ? "true" : "false");
        row.appendChild(works);
        row.appendChild(nope);
        li.appendChild(row);
        ol.appendChild(li);
      });
      d.appendChild(ol);
    }
    if (c.pr && c.pr.url) {
      var pr = el("a", "fl-rv-link fl-rv-pr", "Open PR #" + (c.pr.number || "") + (c.pr.state ? " (" + c.pr.state + ")" : ""));
      pr.href = c.pr.url;
      pr.target = "_blank";
      pr.rel = "noopener";
      d.appendChild(pr);
    }
    if (c.check && c.check.session) {
      var ck = el("div", "fl-rv-how fl-rv-checkline");
      ck.appendChild(document.createTextNode(checking(c) ? "Being checked in " : "Checked in "));
      ck.appendChild(sessionLink(c.check.session));
      d.appendChild(ck);
    }

    var sending = state.sending[c.id];
    if (state.note[c.id]) {
      var form = el("div", "fl-rv-note");
      var ta = el("textarea", "fl-rv-note-box");
      ta.rows = 3;
      ta.placeholder = "What's wrong? \u201cI don't like it, try again\u201d is enough";
      ta.setAttribute("aria-label", "Note for the agent");
      ta.value = state.draft[c.id] || "";
      ta.addEventListener("input", function () {
        state.draft[c.id] = ta.value;
        // A Send back needs words: the server refuses one without a note.
        send.disabled = !!sending || !ta.value.trim();
      });
      ta.addEventListener("click", function (ev) { ev.stopPropagation(); });
      form.appendChild(ta);
      var nb = el("div", "fl-rv-actions");
      var send = btn("fl-rv-pill fl-rv-primary", sending === "send_back" ? "Sending\u2026" : "Send back", function () {
        verdict(c, "send_back", (state.draft[c.id] || "").trim());
      });
      send.disabled = !!sending || !(state.draft[c.id] || "").trim();
      nb.appendChild(send);
      nb.appendChild(btn("fl-rv-pill", "Cancel", function () { delete state.note[c.id]; render(); }));
      form.appendChild(nb);
      d.appendChild(form);
    } else {
      var acts = el("div", "fl-rv-actions");
      var good = btn("fl-rv-pill fl-rv-primary", sending === "looks_good" ? "Saving\u2026" : "Looks good", function () { verdict(c, "looks_good"); });
      var back = btn("fl-rv-pill", "Send back", function () { state.note[c.id] = true; render(); focusNote(c); });
      var busy = checking(c);
      var agent = btn("fl-rv-pill", sending === "check" ? "Starting\u2026" : busy ? "Agent checking\u2026" : "Have an agent check", function () { agentCheck(c); });
      good.disabled = back.disabled = !!sending;
      agent.disabled = !!sending || busy;
      acts.appendChild(good);
      acts.appendChild(back);
      acts.appendChild(agent);
      d.appendChild(acts);
    }
    return d;
  }
  function focusNote(c) {
    var ta = state.host && state.host.querySelector('[data-review="' + String(c.id).replace(/["\\]/g, "\\$&") + '"] .fl-rv-note-box');
    if (ta) try { ta.focus(); } catch (e) {}
  }

  function render() {
    var host = state.host;
    if (!host) return;
    var list = openCards(state.cards);
    state.sig = JSON.stringify(list);   // what is on screen, local edits included
    state.dirty = false;
    host.textContent = "";
    host.classList.toggle("hidden", !list.length && !state.undo);
    if (state.hooks && state.hooks.changed) state.hooks.changed();
    if (state.undo) host.appendChild(undoLine());
    if (!list.length) return;
    var head = el("h2", "fl-head", "To check" /*w:group.check*/);
    head.appendChild(el("span", "fl-count", String(list.length)));
    host.appendChild(head);
    var shown = state.more ? list : list.slice(0, MAX_SHOWN);
    shown.forEach(function (c) { host.appendChild(card(c)); });
    if (list.length > MAX_SHOWN) {
      host.appendChild(btn("fl-todo-more", state.more ? "Show fewer" : "Show all " + list.length, function () {
        state.more = !state.more;
        render();
      }));
    }
  }

  return {
    // hooks: { has(title) → bool, name(title) → string, open(title),
    //          changed() — optional: the list was drawn again (Home's summary line) }
    mount: function (host, hooks) { state.host = host; state.hooks = hooks; render(); fetchNow(true); },
    // How many cards are open (Home's summary line: "2 to check").
    count: function () { return openCards(state.cards).length; },
    // The sessions those cards are about: Home's row of each reads "Ready to
    // check" (mobile-flock.js words), so "3 to check" leads somewhere.
    sessions: function () {
      return openCards(state.cards).map(function (c) { return c.session ? String(c.session) : ""; }).filter(Boolean);
    },
    // force: the todo.review event (a card was added or changed).
    refresh: function (force) { fetchNow(!!force); },
    // True while a note is being typed: Home should not redraw under it.
    holding: typing,
    render: render,
    _open: openCards,
    _proof: proofLine,
    _diff: diffLine,
  };
})();

if (typeof window !== "undefined") window.MindFlockHomeReview = MindFlockHomeReview;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockHomeReview;
