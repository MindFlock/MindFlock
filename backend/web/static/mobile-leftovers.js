/* MindFlock phone page — Left over: the folders deleted sessions left behind
 * (the owner's pick for the phone, "Everything": the desktop's Put away, kept
 * small, with no Disk cleanup on the phone).
 *
 *   A row       the session's name, the folder's size and when it was put
 *               away, and why it is here ("Its session was deleted. Its
 *               commits stay in the acme-api repository.").
 *   Put back    returns the folder where it was (POST /api/leftovers/put-back).
 *               The line says where it is now, with one button: Reopen when
 *               its session is still in Recently closed (the session, its
 *               folder and its agent), else "Its session is no longer in
 *               Recently closed." and Start a session here: a new session in
 *               that folder, on its branch.
 *   Move to Trash  asks first, in the desktop's words ("Moves it to the
 *               Trash. It leaves your disk when you empty the Trash."),
 *               then POST /api/leftovers/empty; programs MindFlock didn't
 *               start working in it are named and asked about once more
 *               (Move anyway), never ended.
 *
 * Every sentence is the desktop's: window.MindFlockTidyWords
 * (mobile-tidy-words.js, generated from frontend/src/components/tidy/
 * tidyPhone.ts). Reached from ⋯ More (Left over) and from the line a Delete
 * leaves (Open Left over). Only this computer's folders, as on the desktop;
 * a phone that may only answer gets no row (the server refuses the routes to
 * it: disk cleanup is the owner's).
 *
 * mobile.js mounts it (hooks below). Names and paths go in as text only
 * (textContent), never as markup. */
var MindFlockLeftovers = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var L = { hooks: {}, mounted: false, els: null, rows: [], loaded: false, seq: 0,
            busy: "", ask: "", anyway: null, result: "", start: null, reopen: null, error: "" };

  function T() { return (W && W.MindFlockTidyWords) || null; }
  function hook(name) { return typeof L.hooks[name] === "function" ? L.hooks[name] : function () {}; }

  // ---- pure rules (tests/unit/test_mobile_leftovers.py runs these in node) --
  // GET /api/leftovers → its folders put away ([] from a server without them).
  function heldRows(list) {
    var held = list && list.held;
    return held && Array.isArray(held.items) ? held.items : [];
  }
  // The row's name: the session's, else the folder's.
  function rowName(h) {
    var base = String((h && h.path) || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop();
    return String((h && h.title) || base || (h && h.id) || "folder");
  }
  // "1.2 MB · 3h ago": its size, and when it was put away.
  function sizeAge(h, words) {
    return words.humanSize(Number(h.bytes) || 0) + (h.at ? " \u00b7 " + words.relTime(h.at) : "");
  }
  // What went wrong, in the server's words when it sent some.
  function failText(err, what) {
    return (err && err.message) || what;
  }

  // ---- the page ------------------------------------------------------------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function button(cls, text, run) {
    var b = el("button", cls, text);
    b.type = "button";
    b.addEventListener("click", function (ev) { ev.stopPropagation(); run(); });
    return b;
  }
  function call(method, path, body) {
    return fetch(path, method === "GET" ? {} : {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) {
          var e = new Error((j && j.error) || "failed (" + r.status + ")");
          e.status = r.status;
          e.body = j;
          throw e;
        }
        return j;
      });
    });
  }

  // ---- mount ---------------------------------------------------------------
  // hooks (mobile.js):
  //   name(title)         a session's name as the page shows it
  //   start(title, path)  start a session working in that folder (in place,
  //                       on its branch); a promise of its title
  //   reopen(id, title)   Reopen a Recently closed row; a promise of its title
  function mount(hooks) {
    if (L.mounted || !W) return;
    L.mounted = true;
    L.hooks = hooks || {};
    var host = document.getElementById("app") || document.body;
    var sheet = el("div", "sheet hidden");
    sheet.id = "lo-sheet";
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    sheet.setAttribute("aria-label", "Left over");
    var box = el("div", "sheet-box");
    box.appendChild(el("div", "sheet-title", "Left over"));
    var result = el("div", "lo-result new-muted hidden");
    result.id = "lo-result";
    result.setAttribute("role", "status");
    result.setAttribute("aria-live", "polite");
    var list = el("div", "sheet-list");
    list.id = "lo-list";
    var err = el("div", "new-error hidden");
    err.setAttribute("aria-live", "polite");
    var acts = el("div", "sheet-actions");
    acts.appendChild(button("", "Done", close));
    box.appendChild(result);
    box.appendChild(list);
    box.appendChild(err);
    box.appendChild(acts);
    sheet.appendChild(box);
    host.appendChild(sheet);
    var st = el("style", "", CSS);
    st.id = "lo-style";
    document.head.appendChild(st);
    L.els = { sheet: sheet, list: list, result: result, err: err };
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && isOpen()) close(); });
  }
  var CSS =
    "#lo-sheet .lo-row{flex-wrap:wrap;align-items:flex-start;gap:6px 10px}" +
    "#lo-sheet .lo-row .sess-text{flex:1 1 100%;min-width:0}" +
    "#lo-sheet .lo-why{white-space:normal}" +
    "#lo-sheet .lo-acts{display:flex;gap:8px;flex-wrap:wrap;margin-left:auto}" +
    "#lo-sheet .lo-acts .act,#lo-sheet .lo-result .act{flex:0 0 auto;min-height:44px;padding:9px 14px}" +
    "#lo-sheet .lo-row .delete-strip{flex:1 1 100%}" +
    "#lo-sheet .lo-result{margin:0 0 8px;white-space:normal}" +
    "#lo-sheet .lo-result button{margin-top:6px;display:block}" +
    // The Delete line's Open Left over, in the line that says it.
    ".lo-open{background:none;border:0;padding:0 0 0 4px;font:inherit;color:inherit;" +
    "text-decoration:underline;text-underline-offset:3px;cursor:pointer}";

  function isOpen() { return !!(L.els && !L.els.sheet.classList.contains("hidden")); }
  function open() {
    if (!L.els) return;
    L.ask = ""; L.anyway = null; L.result = ""; L.start = null; L.reopen = null; L.error = "";
    L.els.sheet.classList.remove("hidden");
    load();
    // Opened from a Delete's line: its branch goes just behind the answer,
    // so the rows are read again as that lands (the desktop's
    // leftoversChanged, 0.8 s and 4 s).
    [800, 4000].forEach(function (ms) {
      setTimeout(function () { if (isOpen() && !L.busy) load(); }, ms);
    });
  }
  function close() {
    if (L.els) L.els.sheet.classList.add("hidden");
  }

  function load() {
    var seq = ++L.seq;
    if (!L.loaded) paintNote("Loading\u2026");
    return call("GET", "/api/leftovers")
      .then(function (j) {
        if (seq !== L.seq) return;
        L.rows = heldRows(j);
        L.loaded = true;
        L.error = "";
        paint();
      })
      .catch(function (e) {
        if (seq !== L.seq) return;
        L.error = "Couldn't read Left over: " + failText(e, "the computer didn't answer");
        paint();
      });
  }

  function paintNote(msg) {
    var list = L.els.list;
    list.textContent = "";
    list.appendChild(el("div", "new-muted", msg));
  }

  function paint() {
    var words = T();
    if (!L.els) return;
    var list = L.els.list;
    list.textContent = "";
    var res = L.els.result;
    res.textContent = "";
    res.classList.toggle("hidden", !L.result);
    if (L.result) {
      res.appendChild(document.createTextNode(L.result));
      if (L.reopen && words) {
        var ro = button("act lo-reopen", L.busy === "reopen" ? "Reopening\u2026" : "Reopen", reopenThere);
        ro.id = "lo-reopen";
        ro.disabled = !!L.busy;
        res.appendChild(ro);
      }
      if (L.start && words) {
        var go = button("act lo-start", L.busy === "start" ? "Starting\u2026" : words.START_HERE, startThere);
        go.id = "lo-start-here";
        go.disabled = !!L.busy;
        res.appendChild(go);
      }
    }
    L.els.err.textContent = L.error;
    L.els.err.classList.toggle("hidden", !L.error);
    if (!words) { paintNote("Left over couldn't load its words: reload the page."); return; }
    if (!L.loaded) return;
    if (!L.rows.length) { list.appendChild(el("div", "new-muted lo-empty", words.HELD_EMPTY)); return; }
    L.rows.forEach(function (h) { list.appendChild(row(h, words)); });
  }

  function row(h, words) {
    var name = rowName(h);
    var r = el("div", "recent-row lo-row");
    r.setAttribute("data-held", h.id);
    var text = el("span", "sess-text");
    text.appendChild(el("span", "sess-name", name));
    text.appendChild(el("span", "sess-sub", sizeAge(h, words)));
    text.appendChild(el("span", "sess-sub lo-why", words.heldLine(h)));
    r.appendChild(text);
    var acts = el("span", "lo-acts");
    var back = button("act lo-put-back", L.busy === "back:" + h.id ? "Putting back\u2026" : "Put back", function () { putBack(h); });
    back.disabled = !!L.busy;
    if (h.trash !== false) {
      var trash = button("act lo-trash", "Move to Trash", function () { L.ask = h.id; L.anyway = null; paint(); });
      trash.disabled = !!L.busy;
      acts.appendChild(trash);
    }
    acts.appendChild(back);
    r.appendChild(acts);
    if (L.ask === h.id) r.appendChild(askStrip(h, name, words));
    return r;
  }

  // The desktop's question, in the Delete question's strip: Cancel first,
  // so a second tap never moves it.
  function askStrip(h, name, words) {
    var anyway = L.anyway && L.anyway.id === h.id ? L.anyway : null;
    var strip = el("div", "delete-strip lo-ask");
    strip.appendChild(el("div", "lo-ask-title", "Move " + name + " to the Trash?"));
    strip.appendChild(el("div", "", anyway ? words.othersText(anyway.others) : words.emptyBody(h)));
    var btns = el("div", "delete-strip-btns");
    var cancel = button("", "Cancel", function () { L.ask = ""; L.anyway = null; paint(); });
    var go = button("act-danger lo-trash-go", anyway ? "Move anyway" : "Move to Trash", function () { trash(h, !!anyway); });
    go.disabled = !!L.busy;
    btns.appendChild(cancel);
    btns.appendChild(go);
    strip.appendChild(btns);
    setTimeout(function () { try { cancel.focus(); } catch (e) {} }, 0);
    return strip;
  }

  function putBack(h) {
    if (L.busy) return;
    var words = T();
    L.busy = "back:" + h.id; L.ask = ""; L.anyway = null; L.result = ""; L.start = null; L.reopen = null; L.error = "";
    paint();
    call("POST", "/api/leftovers/put-back", { ids: [h.id] })
      .then(function (j) {
        var r = { back: (j && j.back) || [], kept: (j && j.kept) || {} };
        L.result = words.putBackLine(r, function () { return rowName(h); });
        L.start = words.startHere(r);
        L.reopen = words.reopenHere(r);
      })
      .catch(function (e) { L.result = "Couldn't put " + rowName(h) + " back: " + failText(e, "the computer didn't answer"); })
      .then(function () { L.busy = ""; return load(); });
  }

  function trash(h, anyway) {
    if (L.busy) return;
    var words = T();
    L.busy = "trash:" + h.id; L.result = ""; L.start = null; L.reopen = null; L.error = "";
    paint();
    var body = { ids: [h.id], seen: words.seenOf([h]) };
    if (anyway) body.anyway = true;
    call("POST", "/api/leftovers/empty", body)
      .then(function (j) {
        L.ask = ""; L.anyway = null;
        L.result = words.emptiedLine({ emptied: (j && j.emptied) || [], kept: (j && j.kept) || {}, bytes: (j && j.bytes) || 0 },
          function () { return rowName(h); });
      })
      .catch(function (e) {
        var b = e && e.body;
        if (e && e.status === 409 && b && b.error === "in use" && Array.isArray(b.others)) {
          L.anyway = { id: h.id, others: b.others.map(String) };
          return;
        }
        L.ask = ""; L.anyway = null;
        L.result = "Couldn't move to the Trash: " + failText(e, "the computer didn't answer");
      })
      .then(function () { L.busy = ""; return load(); });
  }

  function reopenThere() {
    if (L.busy || !L.reopen) return;
    var at = L.reopen;
    L.busy = "reopen";
    paint();
    Promise.resolve(hook("reopen")(at.id, at.title))
      .then(function () { L.busy = ""; L.reopen = null; close(); })
      .catch(function (e) {
        L.busy = "";
        L.result = "Couldn't reopen it: " + failText(e, "the computer didn't answer");
        paint();
      });
  }

  function startThere() {
    if (L.busy || !L.start) return;
    var at = L.start;
    L.busy = "start";
    paint();
    Promise.resolve(hook("start")(at.title, at.path))
      .then(function () { L.busy = ""; L.start = null; close(); })
      .catch(function (e) {
        L.busy = "";
        L.result = "Couldn't start a session there: " + failText(e, "the computer didn't answer");
        paint();
      });
  }

  return {
    mount: mount, open: open, close: close, isOpen: isOpen,
    heldRows: heldRows, rowName: rowName, sizeAge: sizeAge,
  };
})();
if (typeof window !== "undefined") window.MindFlockLeftovers = MindFlockLeftovers;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockLeftovers;
