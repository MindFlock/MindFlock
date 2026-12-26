/* MindFlock phone page — the iPhone app's bridge and the install basics
 * (T-154, SPEC §11.1, docs/ios-bridge.md).
 *
 * One page serves the browser and the app. In the iPhone app a frozen
 * window.mfshell (kind "ios") offers a few things a page cannot do on an
 * iPhone; everywhere else there is none. Everything here asks the shell's
 * caps, never its version or the platform, and every call has a page-only
 * fallback, so the page is complete with no bridge at all:
 *
 *   haptic(kind)     the app's tap / success / warning; else navigator.vibrate
 *                    where the browser has it (Android); else nothing.
 *   scan()           the app's camera. A pairing code never reaches the page:
 *                    the app pairs and replies kind "pair". Without it the
 *                    caller says how to do it by hand (scanQuietly below).
 *   speech           the app's dictation (events "speech"); without it the
 *                    page's own speech recognition (mobile-dispatch.js).
 *   shared text      the app's share sheet (shareIn.take, event "share"); the
 *                    page-only way is the web manifest's share_target
 *                    (/m?text=…), read once at load. Both fill Dispatch.
 *   follow(title)    the app's Lock Screen follow; without it nothing is
 *                    offered (the page's own notifications stay).
 *   unfollow()       stops it. The app has no call that says what it
 *                    follows, so followed() is the session this page last
 *                    asked it to follow (kept per computer, cleared by a
 *                    taken unfollow): its ⋯ sheet offers to stop (T-168).
 *   openComputers()  the app's Computers sheet (switch, add, sign out);
 *                    the page's own Your computers sheet is the fallback
 *                    (mobile-computers.js).
 *
 * The install basics: mobile.html links the web manifest (standalone, the
 * icons, share_target); in Safari on an iPhone, outside a Home Screen web
 * app and outside the app, a one-line banner offers "Open in the app".
 *
 * The page never sees a secret through here (the app keeps its sign-in in
 * an HttpOnly cookie; a scanned pairing code goes to native pairing). Text
 * that comes back (a scanned code, shared text, spoken words) goes into the
 * page as text only (a field's value, textContent), never as markup. */
var MindFlockBridge = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var BANNER_STORE = "mf_app_banner";
  var FOLLOW_STORE = "mf_followed";
  var SHARED_MAX = 4000;
  // The page-only haptics: a short buzz where the browser can (an iPhone's
  // Safari cannot; Android's Chrome can).
  var VIBRATE = { tap: 10, success: [14, 60, 22], warning: [40, 60, 40] };
  var KINDS = { tap: 1, success: 1, warning: 1 };

  // ---- pure rules (tests/unit/test_mobile_bridge.py runs these in node) ------
  // The iPhone app's shell, or null: a frozen object with kind "ios", a
  // contract version and its caps. The desktop app's mfshell has no kind and
  // is never this one (it never loads /m anyway).
  function shellOf(w) {
    var s = w && w.mfshell;
    if (!s || typeof s !== "object" || s.kind !== "ios") return null;
    if (typeof s.v !== "number" || s.v < 1) return null;
    if (!s.caps || typeof s.caps !== "object") return null;
    return s;
  }
  // Whether the shell offers one capability, and the call that goes with it.
  var CALL_OF = {
    haptics: function (s) { return s.haptic; },
    scan: function (s) { return s.scan; },
    speech: function (s) { return s.speech && s.speech.start; },
    shareIn: function (s) { return s.shareIn && s.shareIn.take; },
    follow: function (s) { return s.follow; },
    computers: function (s) { return s.openComputers; },
  };
  function canIn(w, cap) {
    var s = shellOf(w);
    if (!s || s.caps[cap] !== true) return false;
    var f = CALL_OF[cap] ? CALL_OF[cap](s) : null;
    return typeof f === "function";
  }
  // A reply as the contract promises it, whatever came back: {ok: true, …}
  // or {ok: false, error}. A refusal (a rejection) is error "refused".
  function settle(p) {
    return Promise.resolve(p).then(function (r) {
      return r && typeof r === "object" && typeof r.ok === "boolean" ? r : { ok: false, error: "unknown" };
    }, function (e) {
      return { ok: false, error: e && e.message === "refused" ? "refused" : "unknown" };
    });
  }
  function unsupported() { return Promise.resolve({ ok: false, error: "unsupported" }); }

  // An iPhone or an iPad (an iPad's Safari says it is a Mac with touch).
  function isIOS(nav) {
    if (!nav) return false;
    var ua = String(nav.userAgent || "");
    if (/iPhone|iPad|iPod/.test(ua)) return true;
    return nav.platform === "MacIntel" && Number(nav.maxTouchPoints) > 1;
  }
  // Opened from the Home Screen (a web app of its own), not a Safari tab.
  function isStandalone(w) {
    if (!w) return false;
    if (w.navigator && w.navigator.standalone === true) return true;
    try { return !!(w.matchMedia && w.matchMedia("(display-mode: standalone)").matches); } catch (e) { return false; }
  }
  // The "Open in the app" banner: Safari on an iPhone, not the app, not a
  // Home Screen web app, not turned away before.
  function bannerWanted(w, said) {
    if (!w || shellOf(w) || isStandalone(w) || !isIOS(w.navigator)) return false;
    return said !== "no";
  }
  // What a share_target link carried (/m?title=…&text=…&url=…): one text,
  // each part once, or "" for none.
  function sharedFromSearch(search) {
    var q;
    try { q = new URLSearchParams(String(search || "")); } catch (e) { return ""; }
    var parts = [];
    ["title", "text", "url"].forEach(function (k) {
      var v = String(q.get(k) || "").trim();
      if (v && parts.indexOf(v) < 0) parts.push(v);
    });
    // A part another one already holds is said once (a title that heads its text).
    parts = parts.filter(function (p, i) { return !parts.some(function (q, k) { return k !== i && q.indexOf(p) >= 0; }); });
    return clip(parts.join("\n"));
  }
  // The app's shared items as one text: strings, {text}, {url}; a picture
  // or a file the page cannot take is counted, not dropped silently.
  function sharedFromItems(items) {
    var parts = [], skipped = 0;
    (Array.isArray(items) ? items : []).forEach(function (it) {
      var t = "";
      if (typeof it === "string") t = it;
      else if (it && typeof it === "object") t = String(it.text || it.url || "");
      t = t.trim();
      if (t) parts.push(t);
      else skipped += 1;
    });
    return { text: clip(parts.join("\n")), skipped: skipped };
  }
  function clip(s) { s = String(s || ""); return s.length > SHARED_MAX ? s.slice(0, SHARED_MAX) : s; }
  // The share_target keys stripped from an address (so a reload does not
  // fill Dispatch again); "" when nothing changes.
  function withoutShared(href) {
    var u;
    try { u = new URL(String(href)); } catch (e) { return ""; }
    var had = false;
    ["title", "text", "url"].forEach(function (k) { if (u.searchParams.has(k)) { u.searchParams.delete(k); had = true; } });
    return had ? u.pathname + (u.searchParams.toString() ? "?" + u.searchParams.toString() : "") + u.hash : "";
  }

  // ---- the calls ---------------------------------------------------------------
  function shell() { return shellOf(W); }
  function can(cap) { return canIn(W, cap); }

  // A tap, a success or a warning. Resolves true when something buzzed (or
  // the app took it), false when nothing on this phone can.
  function haptic(kind) {
    if (!KINDS[kind]) kind = "tap";
    if (can("haptics")) {
      return settle(shell().haptic(kind)).then(function (r) { return !!r.ok || vibrate(kind); });
    }
    return Promise.resolve(vibrate(kind));
  }
  function vibrate(kind) {
    var n = W && W.navigator;
    if (!n || typeof n.vibrate !== "function") return false;
    try { return !!n.vibrate(VIBRATE[kind] || VIBRATE.tap); } catch (e) { return false; }
  }

  // The app's scanner: {ok, kind: "text", text} | {ok, kind: "pair"} |
  // {ok: false, error: "cancelled" | "unsupported" | …}.
  function scan() {
    return can("scan") ? settle(shell().scan()) : unsupported();
  }

  // Dictation by the app. onWords(text, final) for each piece; resolves the
  // start's reply ({ok: false, error: "unsupported"} without the app's: the
  // caller then uses the page's own recognition).
  var speechOff = null;
  function startSpeech(lang, onWords) {
    if (!can("speech")) return unsupported();
    stopListeningEvents();
    speechOff = on("speech", function (d) {
      if (typeof onWords === "function") onWords(String(d.text || ""), !!d.final);
    });
    return settle(shell().speech.start({ lang: lang || (W && W.navigator && W.navigator.language) || "en-US" })).then(function (r) {
      if (!r.ok) stopListeningEvents();
      return r;
    });
  }
  function stopSpeech() {
    stopListeningEvents();
    var s = shell();
    return can("speech") && s.speech && typeof s.speech.stop === "function" ? settle(s.speech.stop()) : unsupported();
  }
  function stopListeningEvents() { if (speechOff) { try { speechOff(); } catch (e) { /* gone */ } speechOff = null; } }

  function on(type, fn) {
    var s = shell();
    if (!s || typeof s.on !== "function") return function () {};
    try { return s.on(type, fn) || function () {}; } catch (e) { return function () {}; }
  }

  function keepFollowed(title) {
    try {
      if (title) W.localStorage.setItem(FOLLOW_STORE, title);
      else W.localStorage.removeItem(FOLLOW_STORE);
    } catch (e) { /* this visit only */ }
  }
  // The session this page asked the app to follow, "" for none (or no app).
  function followed() {
    if (!can("follow")) return "";
    try { return String(W.localStorage.getItem(FOLLOW_STORE) || ""); } catch (e) { return ""; }
  }
  function follow(title) {
    if (!can("follow")) return unsupported();
    var t = String(title || "");
    return settle(shell().follow(t)).then(function (r) { if (r.ok) keepFollowed(t); return r; });
  }
  function unfollow() {
    var s = shell();
    if (!(can("follow") && typeof s.unfollow === "function")) return unsupported();
    return settle(s.unfollow()).then(function (r) { if (r.ok) keepFollowed(""); return r; });
  }
  function openComputers() { return can("computers") ? settle(shell().openComputers()) : unsupported(); }

  // The app's idea of the computer showing (its name, how many it has
  // paired), or null without the app.
  function appComputer() {
    var s = shell();
    var c = s && s.computer;
    if (!c || typeof c !== "object") return null;
    return { name: String(c.name || ""), computers: Number(c.computers) || 0 };
  }

  // ---- shared text -> Dispatch ---------------------------------------------------
  // fill(text, note): mobile-dispatch.js prefill. Taken once at load from the
  // address (page-only) or the app; then again on each "share" event.
  function shared(fill) {
    if (!W || typeof fill !== "function") return;
    var text = sharedFromSearch(W.location && W.location.search);
    if (text) {
      var clean = withoutShared(W.location.href);
      if (clean && W.history && W.history.replaceState) { try { W.history.replaceState(W.history.state, "", clean); } catch (e) { /* keep it */ } }
      fill(text, "");
    }
    if (!can("shareIn")) return;
    var take = function () {
      settle(shell().shareIn.take()).then(function (r) {
        if (!r.ok) return;
        var got = sharedFromItems(r.items);
        var note = got.skipped ? (got.skipped === 1 ? "1 shared item is not text and was left out." : got.skipped + " shared items are not text and were left out.") : "";
        if (got.text || note) fill(got.text, note);
      });
    };
    take();
    on("share", take);
  }

  // ---- "Open in the app" -------------------------------------------------------
  function bannerSaid() { try { return W.localStorage.getItem(BANNER_STORE) || ""; } catch (e) { return ""; } }
  function banner(host, before) {
    if (!host || !bannerWanted(W, bannerSaid()) || document.getElementById("mb-banner")) return null;
    var box = document.createElement("div");
    box.id = "mb-banner";
    box.className = "mb-banner";
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", "The MindFlock app");
    var t = document.createElement("span");
    t.className = "mb-banner-text";
    t.textContent = "Have the MindFlock app? It answers from notifications.";
    box.appendChild(t);
    var open = document.createElement("a");
    open.className = "mb-banner-open";
    open.href = "mindflock://computers";
    open.textContent = "Open in the app";
    box.appendChild(open);
    var x = document.createElement("button");
    x.type = "button";
    x.className = "mb-banner-x";
    x.setAttribute("aria-label", "Not now");
    x.textContent = "\u00d7";
    x.addEventListener("click", function () {
      try { W.localStorage.setItem(BANNER_STORE, "no"); } catch (e) { /* this visit only */ }
      if (box.parentNode) box.parentNode.removeChild(box);
    });
    box.appendChild(x);
    host.insertBefore(box, before && before.parentNode === host ? before : host.firstChild);
    return box;
  }

  var CSS = [
    ".mb-banner { display: flex; flex: none; align-items: center; gap: var(--s2); margin: var(--s2) max(var(--s3), env(safe-area-inset-right)) 0 max(var(--s3), env(safe-area-inset-left)); padding: var(--s2) var(--s3); border: 1px solid var(--hair); border-radius: var(--r8); background: var(--panel-2); color: var(--text); font-size: var(--fs-sm); }",
    ".mb-banner-text { flex: 1 1 auto; min-width: 0; color: var(--muted); }",
    ".mb-banner-open { flex: none; color: var(--text); font-weight: var(--fw-semibold); text-decoration: underline; text-underline-offset: 2px; min-height: 44px; display: inline-flex; align-items: center; }",
    ".mb-banner-x { flex: none; width: 44px; height: 44px; margin: -4px -6px -4px 0; border: 0; border-radius: var(--r6); background: none; color: var(--muted); font: inherit; font-size: var(--fs-lg); touch-action: manipulation; }",
  ].join("\n");

  // The page wires the rest (mobile.js, mobile-dispatch.js); here only the
  // banner on the 1.0 Home.
  function mount() {
    if (!W || typeof document === "undefined" || !document.documentElement.classList.contains("v1")) return;
    if (!document.getElementById("mb-style")) {
      var st = document.createElement("style");
      st.id = "mb-style";
      st.textContent = CSS;
      document.head.appendChild(st);
    }
    // Under the head, above the Home's list (its note line keeps its place).
    banner(document.getElementById("home"), document.getElementById("home-note"));
  }

  return {
    mount: mount, shell: shell, can: can, haptic: haptic, scan: scan,
    startSpeech: startSpeech, stopSpeech: stopSpeech, on: on, follow: follow, unfollow: unfollow, followed: followed,
    openComputers: openComputers, appComputer: appComputer, shared: shared,
    // the pure rules, for the tests
    shellOf: shellOf, canIn: canIn, settle: settle, isIOS: isIOS, isStandalone: isStandalone,
    bannerWanted: bannerWanted, sharedFromSearch: sharedFromSearch, sharedFromItems: sharedFromItems,
    withoutShared: withoutShared, VIBRATE: VIBRATE,
  };
})();

if (typeof window !== "undefined") window.MindFlockBridge = MindFlockBridge;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockBridge;
