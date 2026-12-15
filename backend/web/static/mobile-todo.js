/* MindFlock phone page — the To-do section of the Flock Home (mobile.js FLOCK).
 *
 * The open items of the To-do list (GET /api/todo, the todo addon) as one
 * group on Home, inside the summary line at the top (mobile.js
 * flockDigestPaint reads counts()): what a person has to do by hand — a manual
 * test, a decision, a route's stop, a follow-up's verdict. A ✓ ticks one off
 * (PATCH /api/todo/items/<id> {done: true}); the session name opens it.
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
  var state = { items: [], at: 0, busy: false, host: null, hooks: null, err: "", more: false, pending: {} };

  // A follow-up's needs_you mirror (key "followup:<id>") is not a to-do of
  // its own: the follow-up is where it's decided, so it isn't listed here.
  function open(items) {
    return (items || []).filter(function (t) {
      return t && !t.done && String(t.key || "").indexOf("followup:") !== 0;
    });
  }
  // Needs-you first, then high priority, then oldest first.
  function rank(t) {
    return (t.kind === "needs_you" ? 0 : 2) + (t.priority === "high" ? 0 : 1);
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

  function row(t) {
    var el = document.createElement("div");
    var ticked = !!state.pending[t.id];
    el.className = "fl-todo" + (t.kind === "needs_you" ? " fl-todo-you" : "") + (t.priority === "high" ? " fl-todo-high" : "") +
      (ticked ? " fl-todo-ticked" : "");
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

  function render() {
    var host = state.host;
    if (!host) return;
    var list = sorted(state.items);
    host.textContent = "";
    host.classList.toggle("hidden", !list.length);
    if (state.hooks && state.hooks.changed) state.hooks.changed();
    if (!list.length) return;
    var head = document.createElement("h2");
    head.className = "fl-head";
    // The one word for your own list (docs/vocabulary.md "Your list").
    head.textContent = "Your list";
    var c = document.createElement("span");
    c.className = "fl-count";
    c.textContent = String(list.length);
    head.appendChild(c);
    host.appendChild(head);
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
  }

  return {
    // hooks: { has(title) → bool, name(title) → string, open(title),
    //          changed() — optional: the list was drawn again (Home's summary line) }
    mount: function (host, hooks) { state.host = host; state.hooks = hooks; render(); fetchNow(true); },
    refresh: function () { fetchNow(false); },
    // { open, you }: the open items, and how many of them are kind needs_you.
    counts: function () {
      var list = sorted(state.items);
      return { open: list.length, you: list.filter(function (t) { return t.kind === "needs_you"; }).length };
    },
    render: render,
    _sorted: sorted,
  };
})();

if (typeof window !== "undefined") window.MindFlockHomeTodo = MindFlockHomeTodo;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockHomeTodo;
