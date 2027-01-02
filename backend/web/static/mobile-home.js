/* MindFlock phone page — the 1.0 Home (T-090, SPEC §11).
 *
 * What the phone opens on: the head (the monochrome logo, "MindFlock", ⋯, the
 * loop as three pills "Incoming › 5 on routes › 8 need you", and the status
 * line "6 working · Claude 42%"), then the Needs you block (how many, the
 * groups, the first one, Go through them), then Working and Quiet as rows
 * like the desktop sidebar's: the status icon on the left, the name, the
 * route dots on the right, line 2 the task. No state word and no running
 * time in a row: the word is the icon's label, and a long press opens the
 * session's sheet, which says it at the top.
 *
 * mobile.js owns the data (the session list, what each session needs) and
 * hands this file plain rows (paint); this file owns the DOM of the Home and
 * the two reads only the Home makes (GET /api/decisions for the count and
 * its groups, GET /api/usage for the status line). The pure rules are in
 * mobile-flock.js (window.MindFlockFlock).
 *
 * Where the next tickets attach:
 *   T-091 (the stack)  mobile-stack.js sets window.MindFlockStack = { open,
 *                      close, isOpen }: Go through them and the need-you pill
 *                      open it (without it both open the Needs you list,
 *                      hooks.needs); while it is open the pill is lit and a
 *                      second tap closes it.
 *   T-092 (session)    mobile-work.js: the session page; agentLogo() below
 *                      is the logo with its grey fallback, for the card and
 *                      session heads. Home ends with its Notices group
 *                      (MindFlockWork.notices, noticesSig in the paint sig).
 *   T-168 (parity)     ⋯ More is mobile.js flockMenu; hooks.menu opens it.
 *                      "Your list · 9" under the block (hooks.listCount):
 *                      a tap opens the "list" view, which mobile.js fills
 *                      with the To-do group (hooks.listInto, mobile-todo.js).
 *   T-173 (one count)  needsYouCount() is the one place the number is read;
 *                      the pill, the block and the back badge (mobile.js)
 *                      print it and nothing the page counts itself.
 *   T-183 (away)       After an absence, While you were away above the
 *                      block: the desktop's four numbers (GET /api/away),
 *                      each opening its filter: finished, stopped or
 *                      failed and still running list their rows here,
 *                      need you opens the stack. Each number is the length
 *                      of the rows it lists. The person's own taps and keys
 *                      say they are here (POST /api/away/here).
 *
 * Strings from a session, an agent or a branch only ever go in as text
 * (textContent, attributes), never as markup. */
/* Change marks (backend/web/core/phone_marks.py). The page's 4 s read of
 * GET /api/instances?marks=1 carries X-MindFlock-Marks, "fleet=1a2b3c4d,
 * decisions=…,outbox=…,todo=…,review=…": a hash per part of what that
 * part's read would answer now. A part is read again only when its mark
 * moved since its last good read, or SAFETY_MS passed; a part the server
 * gives no mark for (an older server, an addon off) keeps its own clock.
 * Nothing is read while the page is hidden. mobile.js take()s the header
 * after every answered poll; each reader asks due() before it reads and
 * saw() after a good answer, with the mark it read under. */
var MindFlockMarks = (function () {
  "use strict";
  var HEADER = "X-MindFlock-Marks";
  var SAFETY_MS = 60000;
  var M = { now: null, seen: {} };
  function hidden() { return typeof document !== "undefined" && !!document.hidden; }
  // An answered GET /api/instances (a fetch Response): its marks, or none.
  function take(res) {
    var h = res && res.headers && typeof res.headers.get === "function" ? res.headers.get(HEADER) : null;
    if (!h) { M.now = null; return; }
    var now = {};
    String(h).split(",").forEach(function (kv) {
      var i = kv.indexOf("=");
      if (i > 0) now[kv.slice(0, i).trim()] = kv.slice(i + 1).trim();
    });
    M.now = now;
  }
  function on(part) { return !!(M.now && Object.prototype.hasOwnProperty.call(M.now, part)); }
  function mark(part) { return on(part) ? M.now[part] : undefined; }
  // Read `part` now? lastAt: its last read (ms); everyMs: its own clock,
  // for a server without marks.
  function due(part, lastAt, everyMs) {
    if (hidden()) return false;
    var age = Date.now() - (Number(lastAt) || 0);
    if (!on(part)) return age > everyMs;
    return M.now[part] !== M.seen[part] || age > SAFETY_MS;
  }
  function saw(part, m) { if (m !== undefined) M.seen[part] = m; }
  return { HEADER: HEADER, SAFETY_MS: SAFETY_MS, take: take, on: on, mark: mark, due: due, saw: saw,
           _reset: function () { M.now = null; M.seen = {}; } };
})();
if (typeof window !== "undefined") window.MindFlockMarks = MindFlockMarks;

var MindFlockHome = (function () {
  "use strict";

  // sprite:begin (scripts/phone_shared.py --write copies these from frontend/src/icons/sprite.svg; do not edit)
  var GLYPHS = {
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "chev-l": '<path d="M14.5 6l-6 6 6 6"/>',
    "chev-r": '<path d="M9.5 6l6 6-6 6"/>',
    "idea": '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2h5c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z"/>',
    "mic": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>',
    "more": '<circle cx="5" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.5" fill="currentColor" stroke="none"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "schedule": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 9.5h17M8 3v4M16 3v4M12 12.5v3l2 1.2"/>',
    "send": '<path d="M4.5 11.8L19.5 4.5l-5.2 15-3.1-6.4zM11.2 13.1l8.3-8.6"/>',
    "st-asks": '<path d="M6.5 4.5h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H11l-4.5 3.5v-3.5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><path d="M12 7.6v3.6"/><circle cx="12" cy="13.8" r="1" fill="currentColor" stroke="none"/>',
    "st-failed": '<path d="M12 3.8l8.8 15.4H3.2z"/><path d="M12 9.6v4"/><circle cx="12" cy="16.4" r="1" fill="currentColor" stroke="none"/>',
    "st-idle": '<circle cx="12" cy="12" r="7.5"/>',
    "st-landed": '<path d="M6.5 11l3.5 3.5L17.5 7M4 19h16"/>',
    "st-offline": '<circle cx="12" cy="12" r="8" stroke-dasharray="4.6 3.78"/><path d="M6.6 17.4L17.4 6.6"/>',
    "st-paused": '<rect x="7" y="6" width="3.6" height="12" rx="1.2" fill="currentColor" stroke="none"/><rect x="13.4" y="6" width="3.6" height="12" rx="1.2" fill="currentColor" stroke="none"/>',
    "st-review": '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.6"/>',
    "st-waiting": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "st-working": '<circle cx="12" cy="12" r="3" fill="currentColor" stroke="none"/><circle class="i-turn" cx="12" cy="12" r="8" stroke-dasharray="2.6 3.68"/>',
    "chev-d": '<path d="M6 9.5l6 6 6-6"/>',
    "external": '<path d="M14 4.5h5.5V10M19.5 4.5L11 13M17 14v4a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V8.5A1.5 1.5 0 0 1 6 7h4"/>',
    "k-account": '<circle cx="9" cy="8.5" r="3"/><circle cx="16.5" cy="9.5" r="2.5"/><path d="M3.5 19c.5-3.3 2.7-5 5.5-5s5 1.7 5.5 5M16 14c2.6 0 4.2 1.5 4.6 4.5"/>',
    "k-failed": '<path d="M8.3 3h7.4L21 8.3v7.4L15.7 21H8.3L3 15.7V8.3z"/><path d="M12 7.5V13"/><circle cx="12" cy="16.2" r="1" fill="currentColor" stroke="none"/>',
    "k-followup": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.2 15.2l5.3 5.3M8 9.3h5M8 11.8h3.5"/>',
    "k-move": '<rect x="3" y="5" width="11" height="8" rx="1.5"/><path d="M6 17h5M15 15h6M18.5 12.5L21 15l-2.5 2.5"/>',
    "k-paused": '<rect x="7" y="6" width="3.6" height="12" rx="1.2"/><rect x="13.4" y="6" width="3.6" height="12" rx="1.2"/>',
    "k-permission": '<path d="M12 3l7 3v5.5c0 4.2-3 7.6-7 9.5-4-1.9-7-5.3-7-9.5V6z"/><circle cx="12" cy="10.5" r="1.6"/><path d="M12 12.1v3.4"/>',
    "k-plan": '<path d="M3.5 6.5L9 4l6 2.5L20.5 4v13.5L15 20l-6-2.5-5.5 2.5zM9 4v13.5M15 6.5V20"/>',
    "k-question": '<path d="M4 5.5h16v10H10l-4.5 4v-4H4z"/><path d="M10 9a2 2 0 1 1 3 1.7c-.7.4-1 .8-1 1.5"/><circle cx="12" cy="13.9" r=".9" fill="currentColor" stroke="none"/>',
    "k-review": '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.6"/>',
    "k-ship": '<circle cx="6.5" cy="5.5" r="2"/><circle cx="6.5" cy="18.5" r="2"/><circle cx="17.5" cy="18.5" r="2"/><path d="M6.5 7.5v9M17.5 16.5v-7A2.5 2.5 0 0 0 15 7h-4M12.5 4.5L10 7l2.5 2.5"/>',
    "k-stop": '<path d="M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14"/>',
    "merge": '<circle cx="6.5" cy="5.5" r="2"/><circle cx="6.5" cy="18.5" r="2"/><circle cx="17.5" cy="13" r="2"/><path d="M6.5 7.5v9M6.5 8c0 3.5 4 5 9 5"/>',
    "push": '<path d="M12 15V4.5M7.5 9L12 4.5 16.5 9M5 19.5h14"/>',
    "send-back": '<path d="M10 6l-5.5 5.5L10 17M5 11.5h9a5.5 5.5 0 0 1 5.5 5.5v1"/>',
    "x": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "shared": '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><circle cx="9.5" cy="13.5" r="1.6"/><circle cx="15" cy="13.5" r="1.6"/><path d="M11.1 13.5h2.3"/>',
    "attach": '<path d="M19.6 11.2l-7.4 7.4a4.4 4.4 0 0 1-6.2-6.2l7.8-7.8a2.9 2.9 0 0 1 4.1 4.1l-7.7 7.7a1.4 1.4 0 0 1-2-2l7.1-7.1"/>',
    "stop-add": '<path d="M12 5v14M5 12h14"/>',
    "stop-agent": '<path d="M12 4l2.1 5.9L20 12l-5.9 2.1L12 20l-2.1-5.9L4 12l5.9-2.1z"/>',
    "stop-budget": '<circle cx="12" cy="12" r="8.5"/><path d="M14.5 9.3c-.5-.9-1.4-1.3-2.5-1.3-1.6 0-2.6.8-2.6 1.9 0 2.6 5.3 1.3 5.3 4 0 1.2-1.1 2.1-2.7 2.1-1.3 0-2.3-.5-2.8-1.5M12 6v12"/>',
    "stop-call": '<path d="M7 8V4.5M11 8V4.5M4.5 8h9v3a4.5 4.5 0 0 1-9 0zM9 15.5V20M15 12h5.5M18 9.5l2.5 2.5-2.5 2.5"/>',
    "stop-checkpoint": '<path d="M6 21V3.5M6 4.5h11.5l-2.5 4 2.5 4H6"/>',
    "stop-checks": '<path d="M12 3l7.5 3v5.5c0 4.4-3.2 8.2-7.5 9.5-4.3-1.3-7.5-5.1-7.5-9.5V6zM8.5 12l2.5 2.5 4.5-4.5"/>',
    "stop-command": '<path d="M4 17l6-6-6-6M12 19h8"/>',
    "stop-flown": '<path d="M2.5 12.5l4 4L14 8M10 15.5l1 1L21.5 6"/>',
    "stop-join": '<path d="M4 6h3c4 0 5 6 8 6M4 18h3c4 0 5-6 8-6M15 12h5"/>',
    "stop-judge": '<path d="M12 4v16M8 20h8M5 7h14M2.5 13L5 7l2.5 6a2.5 2.5 0 0 1-5 0zM16.5 13L19 7l2.5 6a2.5 2.5 0 0 1-5 0z"/>',
    "stop-land": '<path d="M3.5 9.5l3-1 4 3.5 6.5-2.3a1.6 1.6 0 0 1 1.1 3L8 16.5l-3.5-1M4 20h16"/>',
    "stop-listen": '<circle cx="12" cy="9.5" r="1.6"/><path d="M12 11v10M8.5 6a5 5 0 0 0 0 7M15.5 6a5 5 0 0 1 0 7M5.5 3.5a9 9 0 0 0 0 12M18.5 3.5a9 9 0 0 1 0 12"/>',
    "stop-loop": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M18.5 3v4.2h-4.2"/>',
    "stop-notify": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/>',
    "stop-other": '<circle cx="12" cy="12" r="6"/>',
    "stop-preview": '<rect x="3" y="4" width="18" height="12" rx="2"/><circle cx="12" cy="10" r="3.6"/><path d="M9 20h6M12 16v4M8.4 10h7.2M12 6.4c1.6 1.8 1.6 5.4 0 7.2M12 6.4c-1.6 1.8-1.6 5.4 0 7.2"/>',
    "stop-review": '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    "stop-reviews": '<path d="M20 14a2 2 0 0 1-2 2H8l-4 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2zM8 9h8M8 12.5h5"/>',
    "stop-screenshot": '<path d="M4 8.5h3l1.6-2.5h6.8L17 8.5h3a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 18v-8A1.5 1.5 0 0 1 4 8.5z"/><circle cx="12" cy="13.5" r="3.2"/>',
    "stop-session": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 10l3 3-3 3M12 16h4"/>',
    "stop-ship": '<path d="M12 16V4M7 9l5-5 5 5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    "stop-someone": '<circle cx="12" cy="8" r="3.6"/><path d="M4.5 20.5c.8-4 3.9-6 7.5-6s6.7 2 7.5 6"/>',
    "stop-split": '<path d="M4 12h5M9 12c3 0 4-6 8-6h3M9 12c3 0 4 6 8 6h3"/>',
    "stop-sync": '<path d="M4 6h4c3 0 4 6 8 6h4M4 18h4c3 0 4-6 8-6M17 9l3 3-3 3"/>',
    "stop-task": '<rect x="5" y="5" width="14" height="16" rx="2"/><path d="M9 5V3.5h6V5M8.5 10.5h7M8.5 14.5h5"/>',
    "stop-test": '<path d="M9.5 3h5M10 3v6.2L5 18.5A1.8 1.8 0 0 0 6.6 21h10.8a1.8 1.8 0 0 0 1.6-2.5L14 9.2V3M7.5 15.5h9"/>',
    "stop-ticket": '<path d="M3 8a2 2 0 0 1 0 4 2 2 0 0 1 0 4v2h18v-2a2 2 0 0 1 0-4 2 2 0 0 1 0-4V6H3z"/><path d="M14 6v12" stroke-dasharray="2 2"/>',
    "stop-verify": '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M8 12.5l3 3L16.5 9"/>',
    "stop-wait": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "stop-you": '<path d="M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14"/>',
  };
  // sprite:end

  var FL = typeof window !== "undefined" ? window.MindFlockFlock : null;
  var SVG = "http://www.w3.org/2000/svg";
  var DECISIONS_MS = 5000, USAGE_MS = 60000, AWAY_MS = 60000, HERE_MS = 60000, WORK_MS = 30000;

  // ---- the one count ------------------------------------------------------
  // How many need you, as the server counts it (GET /api/decisions `count`,
  // the desktop's number). T-173 moves the count to its one field: change
  // this line and nothing else. null = no answer yet.
  function needsYouCount(body) {
    return body && typeof body.count === "number" ? body.count : null;
  }
  // The four groups of that count, by band (blocked, trouble, to_check, yours).
  function needsYouGroups(body) {
    return (body && body.counts) || {};
  }
  // Those groups in the server's own words, "5 waiting · 3 stopped · 3 to
  // check" (GET /api/decisions `parts`); an older server sends only counts.
  function needsYouParts(body) {
    if (body && typeof body.parts === "string") return body.parts;
    return FL ? FL.groupsLine(needsYouGroups(body)) : "";
  }
  // The band line under "1 needs you" says the count again when one band
  // holds all of it ("1 waiting"): said once (u10's phone walk).
  function partsSayMore(parts, need) {
    var m = /^(\d+) [^\u00b7]+$/.exec(String(parts || ""));
    return !!parts && !(m && Number(m[1]) === need);
  }
  // T-091's stack is on screen.
  function stackOpen() {
    var S = typeof window !== "undefined" ? window.MindFlockStack : null;
    return !!(S && typeof S.isOpen === "function" && S.isOpen());
  }

  // ---- small parts ----------------------------------------------------------
  // A glyph of the 1.0 icon set (frontend/src/icons/sprite.svg). Status
  // glyphs (st-*) carry their state's colour (the class v1-tone-*); every
  // other glyph is currentColor. GLYPHS is this file's own constant markup.
  function icon(name, size, label) {
    var svg = document.createElementNS(SVG, "svg");
    var px = String(size || 18);
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", px);
    svg.setAttribute("height", px);
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.6");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    var cls = "v1-icon";
    if (/^st-/.test(name) && FL) cls += " v1-tone-" + FL.iconTone(name);
    svg.setAttribute("class", cls);
    if (label) { svg.setAttribute("role", "img"); svg.setAttribute("aria-label", label); }
    else svg.setAttribute("aria-hidden", "true");
    svg.innerHTML = GLYPHS[name] || "";
    return svg;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  // An agent's own logo (SPEC §4.6), drawn as its file came, for the card
  // and session heads (T-091, T-092): url is the card's session.agent_logo
  // (/agents/<file>, the shared files of frontend/public/agents). No file,
  // or one that does not load, is the grey monogram, as on the desktop.
  function agentLogo(url, name, size) {
    var px = size || 16;
    var mono = function () {
      var m = el("span", "v1-logo-mono", String(name || "?").trim().slice(0, px >= 20 ? 2 : 1).toUpperCase() || "?");
      m.style.width = m.style.height = px + "px";
      m.style.fontSize = Math.round(px * 0.55) + "px";
      m.setAttribute("aria-hidden", "true");
      return m;
    };
    if (!url || !/^\/agents\/[A-Za-z0-9._%-]+$/.test(String(url))) return mono();
    var img = document.createElement("img");
    img.className = "v1-logo";
    img.src = String(url);
    img.alt = "";
    img.width = img.height = px;
    img.addEventListener("error", function () { if (img.parentNode) img.parentNode.replaceChild(mono(), img); });
    return img;
  }

  // ---- state ----------------------------------------------------------------
  var H = {
    els: null, hooks: {}, view: "home", model: null,
    decisions: null, decisionsAt: 0, decisionsBusy: false,
    usage: null, usageAt: 0, usageBusy: false, sig: "",
    away: null, awayAt: 0, awayBusy: false, awayFilter: "", hereAt: 0,
    work: null, workAt: 0, workBusy: false, wrongOpen: "", wrongText: "", workBusyId: "",
  };

  // els: { loop, status, list }; hooks (mobile.js):
  //   name(title)      the session's name as the page shows it
  //   open(title)      open the session's screen
  //   press(title)     its sheet (a long press): the state word heads it
  //   needs(box)       draw what needs you into box (0.24's cards, until T-091)
  //   empty()          the first-run explainer, an element
  //   incoming()       the Incoming list (on the computer's page for now)
  //   card(id, hash)   one Needs you card (a project's "In the way" Answer)
  //   changed()        the Home's data changed: paint again
  //   selectable() selecting() picked(title) pick(title) pickSig()
  //                    several at once (mobile-select.js): whether a long
  //                    press selects, whether rows are selected now, one
  //                    row's picked look, add or drop one, the paint's sig
  function mount(els, hooks) {
    H.els = els;
    H.hooks = hooks || {};
    headHeight(els && els.loop ? els.loop.parentNode : null);
  }
  // Home's thread (mobile-thread.js) lies under this head, never over it:
  // the pills stay pressable from Home. The head's height, as --v1-head-h
  // (0 while the head is not shown: a session's screen).
  function headHeight(bar) {
    if (!bar || typeof document === "undefined" || !document.documentElement) return;
    var put = function () { document.documentElement.style.setProperty("--v1-head-h", (bar.offsetHeight || 0) + "px"); };
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(put).observe(bar);
    put();
  }
  function thread() { return typeof window !== "undefined" ? window.MindFlockThread || null : null; }
  // A pill pressed from Home: Needs you opens the cards over Home, which is
  // there again when they close; another pill is the person choosing that
  // list (Home's own "‹ Sessions" does the same).
  function pillFromHome(key) {
    var T = thread();
    if (!T) return;
    if (key === "needs") { if (T.stepAside) T.stepAside(); return; }
    if (T.forget) T.forget();
    if (T.hide) T.hide();
  }
  function hook(name) {
    var f = H.hooks[name];
    if (typeof f !== "function") return function () {};
    // "Something changed": the page draws Home again (mobile.js: its rows,
    // its sheets). Not while a finger is down: right after its press
    // (mobile-press.js).
    if (name !== "changed") return f;
    return function () {
      var P = typeof window !== "undefined" ? window.MindFlockPress : null;
      if (P && P.hold("home-changed", f)) return;
      f();
    };
  }

  // The reads the Home makes, each at its own pace; paint follows.
  // The count and its groups: when their mark moved (MindFlockMarks), every
  // DECISIONS_MS from a server without marks, or now (`force`: a
  // decisions.changed event, the Home's own forced refresh).
  function readDecisions(force) {
    if (!(force || MindFlockMarks.due("decisions", H.decisionsAt, DECISIONS_MS))) return;
    share(force);
  }

  // ---- the one read of GET /api/decisions -----------------------------------
  // Home, the stack (mobile-stack.js) and the session's card (mobile-work.js)
  // each ask on their own clock; the phone makes ONE read for all of them:
  // one in flight at a time, an answer younger than SHARE_FRESH_MS serves the
  // next clock too, and every answer goes to take() and then to each reader
  // that listen()s. A read that fails waits 2 → 4 → 8 → 30 s before the next
  // (the server is down or the phone is off the network: three readers on
  // fixed clocks were battery and server load); the first answer ends it.
  // `force` (an answer just given, a decisions.changed event) skips the wait
  // and the freshness, and a forced ask while one is in flight reads again
  // right after it, so what the person just did is never answered by the
  // older read.
  var SHARE_FRESH_MS = 2000, SHARE_BACKOFF_MS = [2000, 4000, 8000, 30000];
  H.decisionsFails = 0;
  H.decisionsNext = 0;
  H.decisionsListen = [];
  function share(force) {
    var now = Date.now();
    if (H.decisionsBusy) { if (force) H.decisionsAgain = true; return; }
    if (!force && (now < H.decisionsNext || now - (H.decisionsAt || 0) < SHARE_FRESH_MS)) return;
    H.decisionsBusy = true;
    H.decisionsAgain = false;
    var under = MindFlockMarks.mark("decisions");
    read("/api/decisions", function (body) {
      H.decisionsBusy = false;
      // An answer is any object, as take() has always read it: an older
      // server sends only the count and its groups, no cards (the Home paints
      // those; the stack and the card read cards themselves). Asking for
      // cards here left such a Home on its grey rows for good.
      var ok = !!(body && typeof body === "object");
      if (ok) {
        H.decisionsFails = 0;
        H.decisionsNext = 0;
        MindFlockMarks.saw("decisions", under);
        take(body);
        H.decisionsListen.slice().forEach(function (f) { try { f(body); } catch (e) {} });
      } else {
        H.decisionsFails += 1;
        H.decisionsNext = Date.now() + SHARE_BACKOFF_MS[Math.min(H.decisionsFails, SHARE_BACKOFF_MS.length) - 1];
      }
      if (H.decisionsAgain) share(true);
    });
  }
  // A reader of the shared answer: f(body), the server's list as it came.
  function listen(f) {
    if (typeof f === "function" && H.decisionsListen.indexOf(f) < 0) H.decisionsListen.push(f);
  }
  function refresh(force) {
    var now = Date.now();
    readDecisions(force);
    // The Projects pill's count (mobile-projects.js, on its own clock).
    var PJ = projects();
    if (PJ) PJ.refresh(force);
    // Away and usage on their minute clocks, never while the page is hidden.
    var shown = !(typeof document !== "undefined" && document.hidden);
    if (!H.awayBusy && (force || (shown && now - H.awayAt > AWAY_MS))) readAway();
    if (!H.workBusy && (force || (shown && now - H.workAt > WORK_MS))) readWork();
    if (!H.usageBusy && (force || (shown && now - H.usageAt > USAGE_MS))) {
      H.usageBusy = true;
      // An answer-only phone may not read usage (core/phone_gate.py): the
      // line then says how many work, and nothing about usage.
      read("/api/usage", function (body) {
        H.usageBusy = false;
        H.usageAt = Date.now();
        // Kept whole: which account is in use is read against the session
        // rows at paint (mobile-flock.js usageTop, the desktop pill's rule).
        var changed = JSON.stringify(body || null) !== JSON.stringify(H.usage);
        H.usage = body || null;
        if (changed) hook("changed")();
      });
    }
  }
  // ---- While you were away (SPEC §6.4.1) -------------------------------------
  // GET /api/away: {away: false}, or the four numbers after an absence, each
  // {count, rows} (need: {count, oldest}). The number a button prints is
  // its rows' length (need: the one count), never the page's own count.
  var AWAY_FILTERS = ["finished", "stopped", "need", "running"];
  var PUT_AWAY_KEY = "mf.away.putAway";
  function readAway() {
    H.awayBusy = true;
    read("/api/away", function (body) {
      H.awayBusy = false;
      H.awayAt = Date.now();
      var next = body && body.away === true && body.id ? body : null;
      var changed = JSON.stringify(next) !== JSON.stringify(H.away);
      H.away = next;
      if (!next && H.view === "away") H.view = "home";
      if (changed) { hook("changed")(); awayToThread(); }
    });
  }
  // Home's thread shows the same strip (mobile-thread.js paintAway).
  function awayToThread() {
    var T = thread();
    if (T && typeof T.paintAway === "function") T.paintAway();
  }
  function putAwayId() {
    try { return localStorage.getItem(PUT_AWAY_KEY) || ""; } catch (e) { return ""; }
  }
  // The numbers to show: none when there is no absence or it was put away.
  function away() {
    return H.away && String(H.away.id) !== putAwayId() ? H.away : null;
  }
  // "still running": every row the status line counts as working, from the
  // same session list at the same moment (mobile-flock.js bucket, the
  // desktop bar's rule and the server's), so the strip never says 0 still
  // running over "2 working" (judge 8 daily, finding 1). The server's rows
  // stand in only until the page has the list.
  function runningRows(insts) {
    if (!FL || typeof FL.bucket !== "function" || !Array.isArray(insts)) return null;
    return insts.filter(function (i) { return FL.bucket(i) === "working"; }).map(function (i) {
      return { card: "", session: String(i.title || ""), subject: String(i.title || ""),
               short: FL.stateWord ? FL.stateWord("working") : "Working" /*w:state.working*/, glyph: "st-working", at: 0 };
    });
  }
  function awayRows(a, f) {
    if (f === "running") {
      var live = runningRows(H.model && H.model.loaded !== false ? H.model.insts : null);
      if (live) return live;
    }
    var x = a && a[f];
    return x && Array.isArray(x.rows) ? x.rows : [];
  }
  function awayCount(a, f) {
    if (f !== "need") return awayRows(a, f).length;
    var n = needsYouCount(H.decisions);
    return n != null ? n : needsYouCount(a.need) || 0;
  }
  function spanWords(sec) {
    var m = Math.max(0, Math.floor(sec / 60));
    if (m < 60) return m + " min";
    var h = Math.floor(m / 60);
    if (h < 24) return h + " h" + (m % 60 ? " " + (m % 60) + " min" : "");
    var d = Math.floor(h / 24);
    return d + " d" + (h % 24 ? " " + (h % 24) + " h" : "");
  }
  function waitedWords(since) {
    var s = Math.max(0, Math.floor(Date.now() / 1000 - since));
    if (s < 60) return "";
    if (s < 3600) return Math.floor(s / 60) + " min";
    if (s < 86400) return Math.floor(s / 3600) + " h";
    return Math.floor(s / 86400) + " d";
  }
  function filterWords(f, a) {
    if (f === "finished") return "finished";
    if (f === "stopped") return "stopped or failed";
    if (f === "running") return "still running";
    var oldest = a.need && typeof a.need.oldest === "number" ? waitedWords(a.need.oldest) : "";
    return "need you" + (oldest ? " \u00b7 oldest " + oldest : "");
  }
  function awayStrip(a) {
    var box = el("section", "v1-away");
    box.setAttribute("aria-label", "While you were away");
    var head = el("div", "v1-away-head");
    var t = el("p", "v1-away-t");
    t.appendChild(el("b", "", "While you were away"));
    t.appendChild(el("span", "v1-away-when", spanWords((a.end || 0) - (a.start || 0))));
    head.appendChild(t);
    var x = el("button", "v1-away-x");
    x.type = "button";
    x.setAttribute("aria-label", "Hide this until you have been away again");
    x.appendChild(icon("x", 16));
    x.addEventListener("click", function () {
      try { localStorage.setItem(PUT_AWAY_KEY, String(a.id)); } catch (e) {}
      H.awayFilter = "";
      show("home");
      awayToThread();
    });
    head.appendChild(x);
    box.appendChild(head);
    var nums = el("div", "v1-away-nums");
    AWAY_FILTERS.forEach(function (f) {
      var b = el("button", "v1-away-n");
      b.type = "button";
      b.setAttribute("data-away", f);
      b.appendChild(el("b", "", String(awayCount(a, f))));
      b.appendChild(document.createTextNode(" " + filterWords(f, a)));
      // From Home's thread too: Need you opens the cards over Home (back
      // when they close); another number is the person choosing that list.
      b.addEventListener("click", function () { pillFromHome(f === "need" ? "needs" : "away"); openAway(f); });
      nums.appendChild(b);
    });
    box.appendChild(nums);
    return box;
  }
  // A number opens its filter: need you is the stack (the whole list,
  // oldest first); the others list their rows.
  function openAway(f) {
    if (f === "need") { show("needs"); return; }
    H.awayFilter = f;
    show("away");
  }
  function paintAway(list, a) {
    var f = H.awayFilter, rows = awayRows(a, f);
    back(list, rows.length + " " + filterWords(f, a));
    var lead = f === "running"
      ? (rows.length ? (rows.length === 1 ? "This one is still working." : "These " + rows.length + " are still working.") + " Nothing to answer." : "Nothing is working now.")
      : f === "finished" ? (rows.length ? "What finished while you were away." : "Nothing finished while you were away.")
      : (rows.length ? "What stopped or failed while you were away." : "Nothing stopped or failed while you were away.");
    list.appendChild(el("p", "v1-away-lead", lead));
    var sec = el("section", "v1-group v1-away-list");
    rows.forEach(function (r) {
      var b = el("div", "v1-away-row");
      b.setAttribute("data-session", r.session || "");
      if (r.card) b.setAttribute("data-card", r.card);
      var name = r.session ? (hook("name")(r.session) || r.session) : (r.subject || "");
      b.appendChild(el("span", "v1-name", name));
      b.appendChild(el("span", "v1-line", r.short || ""));
      var o = el("button", "v1-away-open", "Open");
      o.type = "button";
      o.addEventListener("click", function () {
        var S = window.MindFlockStack;
        if (r.card && S && typeof S.open === "function") S.open(r.card);
        else if (r.session) hook("open")(r.session);
      });
      b.appendChild(o);
      sec.appendChild(b);
    });
    list.appendChild(sec);
  }
  // The person's own taps, keys and scrolls (trusted events only, at most
  // once a minute): what ends an absence. An agent or a poll never sends it.
  function here(ev) {
    if (!ev || ev.isTrusted !== true) return;
    var now = Date.now();
    if (now - H.hereAt < HERE_MS) return;
    H.hereAt = now;
    fetch("/api/away/here", { method: "POST" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (body) { if (body && body.ended) readAway(); });
  }
  if (typeof document !== "undefined" && document.addEventListener) {
    ["keydown", "pointerdown", "touchstart", "wheel"].forEach(function (t) {
      document.addEventListener(t, here, { capture: true, passive: true });
    });
  }

  function read(url, done) {
    fetch(url).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(done);
  }
  // A fresh answer of GET /api/decisions (this file's read, or the stack's):
  // the Home paints again when its count, groups or first card moved.
  function take(body) {
    if (!body || typeof body !== "object") return;
    H.decisionsRaw = body;
    body = withoutAnswered(body, Date.now());
    var was = H.decisions ? [needsYouCount(H.decisions), needsYouParts(H.decisions), firstKey(H.decisions)].join("|") : "";
    H.decisions = body;
    H.decisionsAt = Date.now();
    if ([needsYouCount(body), needsYouParts(body), firstKey(body)].join("|") !== was) hook("changed")();
  }

  // ---- answered anywhere ------------------------------------------------------
  // An answer given anywhere (session.answered: this phone, the desktop's
  // card or terminal, another computer) takes that session's WAITING card
  // off the count now — measured: the phone said "1 needs you" for 2.7-4.4 s
  // after an answer — and keeps it off while the server still lists it, for
  // ANSWERED_HOLD_MS at most (the desktop's rule, frontend lib/oneList). A
  // newer prompt is a card with a new id: it counts.
  var ANSWERED_HOLD_MS = 15000;
  H.answered = {};
  function withoutAnswered(body, now) {
    for (var id in H.answered) if (now - H.answered[id] > ANSWERED_HOLD_MS) delete H.answered[id];
    if (!body || !Array.isArray(body.cards)) return body;
    var gone = 0, counts = {}, k;
    for (k in body.counts || {}) counts[k] = body.counts[k];
    var cards = body.cards.filter(function (c) {
      if (!c || !H.answered[c.id]) return true;
      gone += 1;
      if (counts[c.band] > 0) counts[c.band] -= 1;
      return false;
    });
    if (!gone) return body;
    var out = {}, all = needsYouCount(body);
    for (k in body) if (k !== "parts") out[k] = body[k];
    out.cards = cards;
    out.counts = counts;
    out.count = Math.max(0, (all === null ? cards.length + gone : all) - gone);
    return out;
  }
  function answered(title) {
    var raw = H.decisionsRaw, now = Date.now(), hit = false;
    ((raw && raw.cards) || []).forEach(function (c) {
      if (c && c.band === "blocked" && c.session && c.session.title === title) { H.answered[c.id] = now; hit = true; }
    });
    if (hit) take(raw);
    return hit;
  }
  function decisions() { return H.decisions; }
  function firstKey(body) {
    var c = body && body.cards && body.cards[0];
    return c ? String(c.id || "") + ":" + String(c.headline || "") : "";
  }

  // ---- Not done yet (wave 1.28 "really done") -----------------------------------
  // GET /api/work-open: every piece of work the person started that is not
  // done. Home shows it as one row, "Not done yet · 5" (with "1 went wrong"
  // beside it), never cards under the thing one came for; the row opens the
  // list, grouped (mobile-flock.js groupWork, the desktop's order). A list
  // row is the name, the server's line and how long; a tap opens a sheet
  // with its actions (mobile-flock.js workPrimary, workMenu: the desktop's).
  // Never a colour on the need-you pill: most of it needs nothing from the
  // person.
  var ALL_DONE = "Everything you started is done.";
  // The web's lib/workOpen allDoneWords: done only when it is true.
  function allDone(aside) {
    return aside > 0 ? "Everything you started is done or set aside: " + aside + " set aside." : ALL_DONE;
  }
  var NOT_DONE_LINE = "Everything you started that isn't live and checked yet.";
  function readWork() {
    H.workBusy = true;
    read("/api/work-open", function (body) {
      H.workBusy = false;
      H.workAt = Date.now();
      // A server without the list (404): none, and no section.
      var next = body && Array.isArray(body.items) ? body : null;
      var changed = JSON.stringify(next) !== JSON.stringify(H.work);
      H.work = next;
      if (changed) hook("changed")();
    });
  }
  function workName(i) {
    var t = String(i.title || "");
    return t ? hook("name")(t) || (t.indexOf("::") >= 0 ? t.slice(t.indexOf("::") + 2) : t) : String(i.branch || "Work");
  }
  function workRef(i) {
    var t = String(i.title || "");
    return i.device && t.indexOf("::") < 0 ? i.device + "::" + t : t;
  }
  // True only when this phone is known to be answer-only (mobile-work.js).
  function workAnswerOnly() {
    var W = window.MindFlockWork;
    return !!(W && typeof W.answerOnly === "function" && W.answerOnly() === true);
  }
  function workAct(i, action, note) {
    H.workBusyId = i.id;
    hook("changed")();
    var body = note ? { note: note } : {};
    return fetch("/api/work-open/" + encodeURIComponent(i.id) + "/" + action, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }).then(function (r) { return r.ok; }).catch(function () { return false; }).then(function (ok) {
      H.workBusyId = "";
      readWork();
      if (!ok) hook("changed")();
      return ok;
    });
  }
  function openWork(i) {
    if (!i.title) return;
    if (i.stage === "you" && window.MindFlockStack && typeof window.MindFlockStack.open === "function") {
      // Its own card by its id (a closed session's card is no session's),
      // else its session's card (the desktop's NotDone cardTarget).
      window.MindFlockStack.open(i.card_id ? { id: String(i.card_id) } : { session: workRef(i) });
      return;
    }
    if (i.session_open) { hook("open")(workRef(i)); return; }
    if ((i.actions || []).indexOf("open") >= 0) workAct(i, "open").then(function (ok) { if (ok) hook("open")(workRef(i)); });
  }
  // Home's one row.
  function notDone() {
    if (!H.work || !FL || typeof FL.notDoneSummary !== "function") return null;
    var sum = FL.notDoneSummary(H.work.items);
    var b = el("button", "v1-row v1-list-row v1-nd-row");
    b.type = "button";
    b.id = "v1-notdone";
    b.setAttribute("aria-label", "Not done yet, " + sum.n + (sum.wrong ? ", " + sum.wrongText : "") + ": open the list");
    var st = el("span", "v1-st");
    st.appendChild(icon(sum.wrong ? "st-failed" : "st-waiting", 18));
    b.appendChild(st);
    var nm = el("span", "v1-name", "Not done yet");
    nm.appendChild(el("span", "v1-list-n", " \u00b7 " + sum.n));
    b.appendChild(nm);
    if (sum.wrong) b.appendChild(el("span", "v1-nd-wrong", sum.wrongText));
    var chev = el("span", "v1-dots");
    chev.setAttribute("aria-hidden", "true");
    chev.appendChild(icon("chev-r", 14));
    b.appendChild(chev);
    b.addEventListener("click", function () { show("notdone"); });
    return b;
  }
  // The list: name, status, age; a tap opens its sheet.
  function paintNotDone(list) {
    back(list, "Not done yet");
    var groups = H.work && FL ? FL.groupWork(H.work.items) : [];
    var old = H.work && FL && FL.oldWork ? FL.oldWork(H.work.items) : [];
    var aside = H.work && Array.isArray(H.work.set_aside) ? H.work.set_aside.filter(function (i) { return i && i.id; }) : [];
    if (!groups.length && !old.length) {
      list.appendChild(el("p", "v1-work-done", allDone(aside.length)));
      if (aside.length) list.appendChild(asideFold(aside));
      return;
    }
    list.appendChild(el("p", "v1-work-note", NOT_DONE_LINE));
    groups.forEach(function (g) {
      var h = el("h3", "v1-work-head", g.title);
      h.appendChild(el("span", "v1-work-n", " \u00b7 " + g.items.length));
      list.appendChild(h);
      var ul = el("ul", "v1-work-list");
      g.items.forEach(function (i) { ul.appendChild(workRow(i)); });
      list.appendChild(ul);
    });
    if (old.length) list.appendChild(oldFold(old));
    if (aside.length) list.appendChild(asideFold(aside));
  }
  // "Set aside (3)": quiet, at the end, opens in place; a row's sheet has
  // Reopen first, so set-aside work comes back after its Undo is gone.
  function asideFold(items) {
    var box = el("div", "v1-work-old v1-work-aside");
    var t = el("button", "v1-work-old-toggle", FL.setAsideLine ? FL.setAsideLine(items.length) : "Set aside (" + items.length + ")");
    t.type = "button";
    t.id = "v1-work-aside";
    t.setAttribute("aria-expanded", H.asideOpen ? "true" : "false");
    t.addEventListener("click", function () { H.asideOpen = !H.asideOpen; H.sig = ""; if (H.model) paint(H.model, true); });
    box.appendChild(t);
    if (!H.asideOpen) return box;
    var ul = el("ul", "v1-work-list");
    items.forEach(function (i) { ul.appendChild(workRow(i)); });
    box.appendChild(ul);
    return box;
  }
  // "12 older, not merged": one line that opens in place, with Set them
  // all aside (one call) and one Undo (the call the server names).
  function oldFold(items) {
    var box = el("div", "v1-work-old");
    var t = el("button", "v1-work-old-toggle", FL.oldLine(items.length));
    t.type = "button";
    t.id = "v1-work-old";
    t.setAttribute("aria-expanded", H.oldOpen ? "true" : "false");
    t.addEventListener("click", function () { H.oldOpen = !H.oldOpen; H.sig = ""; if (H.model) paint(H.model, true); });
    box.appendChild(t);
    if (!H.oldOpen) return box;
    var ul = el("ul", "v1-work-list");
    items.forEach(function (i) { ul.appendChild(workRow(i)); });
    box.appendChild(ul);
    var all = el("button", "v1-work-old-all", "Set them all aside");
    all.type = "button";
    all.id = "v1-work-old-all";
    all.addEventListener("click", function () {
      all.disabled = true;
      setAsideMany(items.map(function (i) { return i.id; })).then(function (r) {
        readWork();
        if (!r) { workToast("Couldn't set them aside", "Try again", function () { all.click(); }); return; }
        var n = (r.done || []).length;
        var undo = r.undo && String(r.undo.method || "").toUpperCase() === "POST" && /^\/api\/work-open\/[a-z_]+$/.test(String(r.undo.path || "")) ? r.undo : null;
        var said = n === 1 ? "Set aside 1 older piece of work" : "Set aside " + n + " older pieces of work";
        if (undo) workToast(said, "Undo", function () {
          fetch(undo.path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(undo.json || {}) })
            .catch(function () {}).then(function () { readWork(); });
        });
      });
    });
    box.appendChild(all);
    return box;
  }
  function setAsideMany(ids) {
    return fetch("/api/work-open/set_aside", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: ids }),
    }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }
  function workRow(i) {
    var li = el("li", "v1-work-row");
    li.setAttribute("data-stage", String(i.stage || ""));
    var top = el("button", "v1-work-main");
    top.type = "button";
    top.disabled = H.workBusyId === i.id;
    var name = workName(i);
    var age = FL && i.since ? waitedWords(Number(i.since)) : "";
    var said = String(i.line || "") + (i.wait_text ? " \u00b7 " + i.wait_text : "");
    top.setAttribute("aria-label", name + ": " + said + (age ? ", for " + age : "") + ". Its actions");
    top.setAttribute("aria-haspopup", "dialog");
    top.appendChild(el("span", "v1-name", name));
    if (age) top.appendChild(el("span", "v1-work-age", age));
    var line = el("span", "v1-work-line", String(i.line || ""));
    if (i.wait_text) line.appendChild(el("span", "v1-work-wait", " \u00b7 " + i.wait_text));
    top.appendChild(line);
    top.addEventListener("click", function () { workSheet(i); });
    li.appendChild(top);
    return li;
  }
  // The sheet: the why, the row's one action first (filled), the rest,
  // Cancel. A note (Send it back with a note..., Something's wrong...)
  // opens in the same sheet.
  function closeWorkSheet() {
    if (H.workSheet) { H.workSheet.layer.remove(); H.workSheet.sheet.remove(); H.workSheet = null; }
  }
  function workSheet(i, noteMode) {
    closeWorkSheet();
    var name = workName(i);
    var layer = el("div", "v1s-layer");
    var sh = el("div", "v1s-sheet v1-work-sheet");
    sh.setAttribute("role", "dialog");
    sh.setAttribute("aria-label", name);
    layer.addEventListener("click", closeWorkSheet);
    sh.appendChild(el("div", "v1s-grab"));
    sh.appendChild(el("b", "v1s-sh-title", name));
    sh.appendChild(el("p", "v1s-sh-ask", String(i.why || i.line || "")));
    document.body.appendChild(layer);
    document.body.appendChild(sh);
    H.workSheet = { layer: layer, sheet: sh, id: i.id };
    function cancelRow() {
      var row = el("div", "v1s-sh-row");
      var cancel = el("button", "v1s-sh-btn", "Cancel");
      cancel.type = "button";
      cancel.addEventListener("click", closeWorkSheet);
      row.appendChild(cancel);
      return row;
    }
    if (noteMode) {
      var needs = noteMode === "wrong";
      var lab = el("label", "v1s-sh-ask", needs ? "What is wrong? Your words go to " + name + "." : "Your note goes to " + name + " with what the check saw. You can leave it empty.");
      lab.setAttribute("for", "v1-work-note");
      sh.appendChild(lab);
      var ta = el("textarea", "v1s-note");
      ta.id = "v1-work-note";
      ta.rows = 3;
      sh.appendChild(ta);
      var err = el("p", "v1s-err");
      sh.appendChild(err);
      var row = cancelRow();
      row.appendChild(el("span", "v1s-grow"));
      var send = el("button", "v1s-sh-btn v1s-sh-send", needs ? "Send" : "Send it back");
      send.type = "button";
      send.disabled = needs;
      ta.addEventListener("input", function () { send.disabled = needs && !ta.value.trim(); });
      send.addEventListener("click", function () {
        var note = ta.value.trim();
        if (needs && !note) return;
        var how = !needs && (i.actions || []).indexOf("send_back") >= 0 ? "send_back" : "wrong";
        if (how === "wrong" && !note) { err.textContent = "Say what is wrong first"; return; }
        send.disabled = true;
        workAct(i, how, note).then(function (ok) {
          if (ok) closeWorkSheet(); else { err.textContent = "Couldn't send it. Try again."; send.disabled = false; }
        });
      });
      row.appendChild(send);
      sh.appendChild(row);
      setTimeout(function () { try { ta.focus(); } catch (e) { /* gone */ } }, 0);
      return;
    }
    var only = workAnswerOnly();
    var p = FL.workPrimary(i, only);
    function act(label, main, fn) {
      var b = el("button", main ? "v1s-sh-btn v1s-sh-send v1-work-main-act" : "v1s-sh-row-btn", label);
      b.type = "button";
      b.addEventListener("click", fn);
      sh.appendChild(b);
      return b;
    }
    if (p) act(p.label, true, function () {
      if (p.action === "open_card") { closeWorkSheet(); openWork(i); return; }
      if (p.action === "reopen") {
        closeWorkSheet();
        workAct(i, "reopen").then(function (ok) { if (ok) workToast("Reopened: " + name); });
        return;
      }
      // Without the server's send_back a note is needed: ask for it.
      if ((i.actions || []).indexOf("send_back") < 0) { workSheet(i, "wrong"); return; }
      closeWorkSheet();
      workAct(i, "send_back");
    });
    FL.workMenu(i, only).forEach(function (a) {
      act(a.label, false, function () {
        if (a.action === "note") { workSheet(i, "send_back"); return; }
        if (a.action === "wrong") { workSheet(i, "wrong"); return; }
        closeWorkSheet();
        if (a.action === "open") { openWork(Object.assign({}, i, { stage: "" })); return; }
        workAct(i, a.action).then(function (ok) {
          if (ok && a.action === "set_aside") workToast("Set aside: " + name, "Undo", function () { workAct(i, "reopen"); });
        });
      });
    });
    sh.appendChild(cancelRow());
  }
  // A short line at the foot with one action (Set aside's Undo), or none.
  function workToast(text, label, fn) {
    if (H.workToast) H.workToast.remove();
    var t = el("div", "v1-work-toast");
    t.setAttribute("role", "status");
    t.appendChild(el("span", "", text));
    if (label && fn) {
      var b = el("button", "v1-work-toast-btn", label);
      b.type = "button";
      b.addEventListener("click", function () { t.remove(); H.workToast = null; fn(); });
      t.appendChild(b);
    }
    document.body.appendChild(t);
    H.workToast = t;
    setTimeout(function () { if (H.workToast === t) { t.remove(); H.workToast = null; } }, 8000);
  }

  // ---- the view: Home, or one of the loop's lists ----------------------------
  // "home" | "needs" | "routes" | "projects" (mobile-projects.js). Incoming
  // has no list on the phone yet: ⋯ › Incoming opens the computer's page
  // (hooks.incoming).
  function show(view) {
    if (view === "incoming") { hook("incoming")(); return; }
    var PJ = projects();
    // The Projects pill again on a project's page: back to the list first.
    if (view === "projects" && PJ && H.view !== "projects" && PJ.opened()) PJ.open("");
    if (view === "projects" && PJ) PJ.refresh(true);
    if (view === "needs" && window.MindFlockStack && typeof window.MindFlockStack.open === "function") {
      window.MindFlockStack.open();
      return;
    }
    if (stackOpen() && typeof window.MindFlockStack.close === "function") window.MindFlockStack.close();
    H.view = view === "needs" || view === "routes" || view === "list" || view === "notdone" || (view === "projects" && PJ) || (view === "away" && away()) ? view : "home";
    H.sig = "";
    if (H.model) paint(H.model, true);
    if (H.els && H.els.list) H.els.list.scrollTop = 0;
  }
  function view() { return H.view; }

  // Quiet: idle, asleep, landed (SPEC §11). A session with a card (it stopped,
  // or its work waits to be checked) is counted in the block above and gone
  // through there: it is not quiet.
  function quietRows(rows, body) {
    var held = {};
    ((body && body.cards) || []).forEach(function (c) {
      if (c && c.session && c.session.title) held["t:" + c.session.title] = true;
    });
    return (rows || []).filter(function (r) { return r.group === "quiet" && !held["t:" + r.title]; });
  }

  // ---- paint ---------------------------------------------------------------
  // m (mobile.js): {
  //   loaded: bool       the session list has come
  //   settling: bool     the first scan is not in yet (show the skeleton)
  //   rows: [row]        every session in attention order:
  //     { title, group: "needs" | "working" | "waiting" | "quiet", state (FL.stateOf id),
  //       detail, line, dots: [..], route: "Docs review · stop 2 of 5: Push" | "" }
  //   needsSig: ""       changes when a card of the Needs you list does }
  // A row at work while its work waits says the work's line (mobile-flock
  // busyLine, the desktop's rowStatus): "Checking it live", not the task.
  function withWorkLines(rows, insts) {
    if (!FL || typeof FL.busyLine !== "function" || !Array.isArray(insts)) return rows;
    var by = {};
    insts.forEach(function (i) { if (i && i.title && !i.device && !by[i.title]) by[i.title] = i; });
    return rows.map(function (r) {
      var l = r && !r.quiet && by[r.title] ? FL.busyLine(by[r.title], r.state) : "";
      if (!l || l === r.line) return r;
      var c = {};
      for (var k in r) if (Object.prototype.hasOwnProperty.call(r, k)) c[k] = r[k];
      c.line = l;
      return c;
    });
  }
  function paint(m, force) {
    // A finger is down: the head and the list are drawn after its press
    // (mobile-press.js; iOS drops a tap's click when the page changes under it).
    if (typeof window !== "undefined" && window.MindFlockPress && window.MindFlockPress.hold("home", function () { paint(m, force); })) return;
    if (!H.els || !m) return;
    H.model = m;
    // The server's one count, or null until it has answered: the page never
    // shows a number of its own.
    var need = needsYouCount(H.decisions);
    var rows = withWorkLines(m.rows || [], m.insts);
    var working = rows.filter(function (r) { return r.group === "working"; });
    var waiting = rows.filter(function (r) { return r.group === "waiting"; });
    var quiet = quietRows(rows, H.decisions);
    // On a route now, by the desktop's rule (mobile-flock onRouteNow): a live
    // route, or Commit / Push / Open a PR / Merge not at its end — the same
    // number as the desktop's Routes door (judge 10 daily 6).
    var routes = rows.filter(function (r) { return r.onRoute != null ? r.onRoute : !!(r.dots && r.dots.length); });
    var counts = m.counts || { working: working.length, queued: 0, held: 0 };
    var PJ = projects();
    paintHead(need, counts, routes.length, PJ ? PJ.pill() : null, m.insts);
    var a = away();
    var sig = JSON.stringify([H.view, H.awayFilter, a, m.loaded, m.settling, need, needsYouParts(H.decisions), firstKey(H.decisions), rows, m.needsSig || "", noticesSig(), hook("pickSig")() || "", listCount(), H.work, H.workBusyId, H.view === "projects" && PJ ? PJ.sig() : ""]);
    if (sig === H.sig && !force) return;
    H.sig = sig;
    var list = H.els.list;
    list.textContent = "";
    if (!m.loaded || m.settling) { skeleton(list); return; }
    if (H.view === "needs") { paintNeeds(list, need); return; }
    if (H.view === "routes") { paintRoutes(list, routes); return; }
    if (H.view === "projects" && PJ) {
      PJ.paint(list, {
        home: function () { show("home"); },
        open: function (t) { hook("open")(t); },
        card: function (id, hash) { hook("card")(id, hash); },
        changed: function () { hook("changed")(); },
      });
      return;
    }
    if (H.view === "list") { paintList(list); return; }
    if (H.view === "notdone") { paintNotDone(list); return; }
    if (H.view === "away" && a) { paintAway(list, a); return; }
    if (!rows.length && need == null) { skeleton(list); return; }
    if (!rows.length && !need) { list.appendChild(hook("empty")() || el("p", "v1-empty", "No sessions yet")); return; }
    // After an absence: the four numbers, above the block (SPEC §6.4.1).
    if (a) list.appendChild(awayStrip(a));
    list.appendChild(block(need, counts.working));
    // Your list (SPEC §12.2 PH4): under the block, while it holds anything.
    var yl = yourList();
    if (yl) list.appendChild(yl);
    // Not done yet: one row that opens the list (wave 1.28).
    var nd = notDone();
    if (nd) list.appendChild(nd);
    group(list, "Working" /*w:state.working*/, working);
    // With them, the starts waiting to hear from another computer whether it
    // began them (mobile-work.js): each opens to its Start it here.
    var N0 = work();
    group(list, "Waits" /*w:state.waiting*/, waiting, N0 && typeof N0.starts === "function" ? N0.starts() : null);
    group(list, "Quiet", quiet);
    // T-092: Notices (a session that moved to another computer, sessions that
    // continued on another account), mobile-work.js's group.
    var N = work();
    var notes = N && typeof N.notices === "function" ? N.notices() : null;
    if (notes) list.appendChild(notes);
  }
  function work() { return typeof window !== "undefined" ? window.MindFlockWork : null; }
  function projects() { return typeof window !== "undefined" ? window.MindFlockProjects || null : null; }
  function noticesSig() {
    var N = work();
    return (N && typeof N.noticesSig === "function" ? N.noticesSig() : "") +
      (N && typeof N.startsSig === "function" ? N.startsSig() : "");
  }

  function paintHead(need, counts, routes, projectsPill, insts) {
    var loopEl = H.els.loop, statusEl = H.els.status;
    if (loopEl && FL) {
      var pills = FL.loop({ routes: routes, need: need, projects: projectsPill });
      var lit = stackOpen() ? "needs" : H.view;
      var sig = JSON.stringify(pills) + lit;
      if (loopEl.getAttribute("data-sig") !== sig) {
        loopEl.setAttribute("data-sig", sig);
        loopEl.textContent = "";
        pills.forEach(function (p, k) {
          // The loop's arrow joins Routes to Needs you; Projects stands apart.
          if (k && p.key !== "projects") { var sep = el("span", "v1-sep"); sep.appendChild(icon("chev-r", 12)); loopEl.appendChild(sep); }
          var b = el("button", "v1-pill" + (p.hot ? " v1-hot" : "") + (lit === p.key ? " v1-on" : ""));
          b.type = "button";
          b.setAttribute("data-pill", p.key);
          if (p.n != null) {
            b.appendChild(el("b", "", String(p.n)));
            b.appendChild(document.createTextNode(" " + p.text.replace(/^\d+ /, "")));
          } else b.textContent = p.text;
          if (p.extra) {
            b.appendChild(document.createTextNode(" \u00b7 "));
            b.appendChild(el("span", "v1-pill-attn", p.extra));
          }
          b.setAttribute("aria-label", p.text + (p.extra ? ", " + p.extra : "") + ": open the list");
          // What the number counts, as the desktop's door says it.
          if (p.key === "routes") b.title = (p.n === 1 ? "1 session is" : p.n + " sessions are") + " on a route now: a route, or Commit, Push, Open a PR or Merge after the agent";
          b.addEventListener("click", function () {
            pillFromHome(p.key);
            show((stackOpen() ? "needs" : H.view) === p.key ? "home" : p.key);
          });
          loopEl.appendChild(b);
        });
      }
    }
    if (statusEl && FL) {
      var line = FL.statusLine({ counts: counts, usage: H.usage ? FL.usageTop(H.usage, null, insts || []) : null });
      if (statusEl.textContent !== line) statusEl.textContent = line;
    }
  }

  // The Needs you block: the count, its groups, the first one, Go through them.
  function block(need, working) {
    var box = el("section", "v1-block");
    box.setAttribute("aria-label", "Needs you");
    if (need == null) {
      // The server has not answered yet: no number until it does.
      box.classList.add("v1-ghost");
      box.setAttribute("aria-busy", "true");
      return box;
    }
    if (!need) {
      box.classList.add("v1-clear");
      box.appendChild(el("h2", "v1-block-count", "Nothing needs you"));
      box.appendChild(el("p", "v1-block-groups", working ? working + " working on their own" : "Everything is quiet"));
      return box;
    }
    box.appendChild(el("h2", "v1-block-count", need + (need === 1 ? " needs you" : " need you")));
    var g = needsYouParts(H.decisions);
    if (partsSayMore(g, need)) box.appendChild(el("p", "v1-block-groups", g));
    var first = H.decisions && H.decisions.cards && H.decisions.cards[0];
    var fl = first && FL ? FL.firstLine(first, hook("name")) : "";
    if (fl) box.appendChild(el("p", "v1-block-first", fl));
    var go = el("button", "v1-go", "Go through them");
    go.type = "button";
    go.addEventListener("click", function () { show("needs"); });
    box.appendChild(go);
    return box;
  }

  // ---- Your list ------------------------------------------------------------
  // How many open items the person's own list holds (mobile-todo.js counts,
  // through hooks.listCount), or 0 when the list is not on this page.
  function listCount() {
    var n = Number(hook("listCount")());
    return isFinite(n) && n > 0 ? n : 0;
  }
  // "Your list · 9", one row under the block; a tap opens the list.
  function yourList() {
    var n = listCount();
    if (!n) return null;
    var b = el("button", "v1-row v1-list-row");
    b.type = "button";
    b.setAttribute("aria-label", "Your list, " + n + (n === 1 ? " item" : " items") + ": open it");
    var st = el("span", "v1-st");
    st.appendChild(icon("check", 18));
    b.appendChild(st);
    var nm = el("span", "v1-name", "Your list");
    nm.appendChild(el("span", "v1-list-n", " · " + n));
    b.appendChild(nm);
    var chev = el("span", "v1-dots");
    chev.setAttribute("aria-hidden", "true");
    chev.appendChild(icon("chev-r", 14));
    b.appendChild(chev);
    b.addEventListener("click", function () { show("list"); });
    return b;
  }
  function paintList(list) {
    back(list, "Your list");
    var box = el("div", "v1-your-list");
    list.appendChild(box);
    hook("listInto")(box);
  }

  function group(list, head, rows, more) {
    more = more || [];
    if (!rows.length && !more.length) return;
    var sec = el("section", "v1-group");
    var h = el("h2", "v1-group-head", head);
    sec.appendChild(h);
    rows.forEach(function (r) { sec.appendChild(row(r)); });
    more.forEach(function (n) { sec.appendChild(n); });
    list.appendChild(sec);
  }

  // One row, as the desktop sidebar's (SPEC §5.2): the status icon, the name,
  // the route dots; line 2 the task, or the route for the On routes list.
  function row(r, line2) {
    var word = FL ? FL.stateWord(r.state) : "";
    var name = hook("name")(r.title) || r.title;
    var b = el("div", "v1-row");
    b.setAttribute("role", "button");
    b.setAttribute("tabindex", "0");
    b.setAttribute("data-title", r.title);
    b.setAttribute("data-state", r.state || "");
    b.setAttribute("aria-label", name + ", " + word.toLowerCase() + (r.detail ? ": " + r.detail : ""));
    // Several at once (mobile-select.js, T-174): a picked row says so.
    if (hook("selecting")()) {
      var on = !!hook("picked")(r.title);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      if (on) b.classList.add("v1-picked");
    }
    var st = el("span", "v1-st");
    st.title = word + (r.detail ? " \u00b7 " + r.detail : "");
    st.appendChild(icon(FL ? FL.stateIcon(r.state) : "st-idle", 18));
    b.appendChild(st);
    b.appendChild(el("span", "v1-name", name));
    var d = el("span", "v1-dots");
    (r.dots || []).forEach(function (k) { d.appendChild(el("i", "v1-dot v1-dot-" + k)); });
    if (r.dots && r.dots.length) d.setAttribute("aria-hidden", "true");
    b.appendChild(d);
    var l = line2 != null ? line2 : r.line;
    b.appendChild(el("span", "v1-line", l || ""));
    if (r.moveFailed && line2 == null) b.classList.add("v1-move-failed");
    press(b, r.title);
    return b;
  }

  // Tap: the session. Long press (or a right click): its sheet, whose head is
  // the state word and its detail; on a phone that may do more than answer it
  // selects the row instead (mobile-select.js, T-174), and while rows are
  // selected a tap adds or drops one. A finger that moves is a scroll: it
  // cancels the press.
  var LONG_MS = 480;
  // The last long press, kept off the row: picking repaints Home, so the
  // click that ends the press lands on a new node of the same row.
  var lastLong = { title: "", at: 0 };
  function longPress(title) {
    lastLong = { title: title, at: Date.now() };
    if (hook("selectable")()) hook("pick")(title);
    else hook("press")(title);
  }
  function justLong(title) { return lastLong.title === title && Date.now() - lastLong.at < 1500; }
  function press(node, title) {
    var timer = null, long = false, x0 = 0, y0 = 0;
    function cancel() { if (timer) { clearTimeout(timer); timer = null; } }
    node.addEventListener("pointerdown", function (ev) {
      if (ev.button > 0) return;
      long = false; x0 = ev.clientX; y0 = ev.clientY; cancel();
      timer = setTimeout(function () { timer = null; long = true; longPress(title); }, LONG_MS);
    });
    node.addEventListener("pointermove", function (ev) {
      if (Math.abs(ev.clientX - x0) > 10 || Math.abs(ev.clientY - y0) > 10) cancel();
    });
    node.addEventListener("pointerup", cancel);
    node.addEventListener("pointercancel", cancel);
    node.addEventListener("contextmenu", function (ev) {
      ev.preventDefault(); cancel();
      if (!long) { long = true; longPress(title); }
    });
    node.addEventListener("click", function () {
      if (long || justLong(title)) { long = false; lastLong.at = 0; return; }
      if (hook("selecting")()) { hook("pick")(title); return; }
      hook("open")(title);
    });
    node.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        if (hook("selecting")() || (ev.key === " " && hook("selectable")())) hook("pick")(title);
        else hook("open")(title);
      }
    });
  }

  function back(list, head) {
    var bar = el("div", "v1-back-row");
    var b = el("button", "v1-back");
    b.type = "button";
    b.appendChild(icon("chev-l", 14));
    b.appendChild(document.createTextNode(" Home"));
    b.addEventListener("click", function () { show("home"); });
    bar.appendChild(b);
    list.appendChild(bar);
    list.appendChild(el("h2", "v1-group-head", head));
  }
  function paintNeeds(list, need) {
    back(list, need ? need + (need === 1 ? " needs you" : " need you") : "Needs you");
    var box = el("div", "v1-needs");
    list.appendChild(box);
    hook("needs")(box);
  }
  function paintRoutes(list, routes) {
    back(list, "On a route");
    if (!routes.length) { list.appendChild(el("p", "v1-empty", "No session is on a route.")); return; }
    var sec = el("section", "v1-group");
    routes.forEach(function (r) { sec.appendChild(row(r, r.route || r.line)); });
    list.appendChild(sec);
  }
  function skeleton(list) {
    for (var k = 0; k < 4; k++) {
      var g = el("div", "v1-row v1-ghost");
      g.setAttribute("aria-hidden", "true");
      list.appendChild(g);
    }
  }

  return {
    awayStrip: function () { var a = away(); return a ? awayStrip(a) : null; },
    mount: mount, paint: paint, refresh: refresh, show: show, view: view, take: take, decisions: decisions, answered: answered, readDecisions: readDecisions,
    share: share, listen: listen, SHARE_FRESH_MS: SHARE_FRESH_MS, SHARE_BACKOFF_MS: SHARE_BACKOFF_MS,
    withoutAnswered: withoutAnswered,
    // How many sessions the list holds, once it has loaded (null before).
    sessionCount: function () { return H.model && H.model.loaded ? (H.model.insts || []).length : null; },
    redraw: function () { H.sig = ""; if (H.model) paint(H.model, true); },
    needsYouCount: needsYouCount, needsYouGroups: needsYouGroups, needsYouParts: needsYouParts, partsSayMore: partsSayMore, quietRows: quietRows,
    away: away, awayCount: awayCount, awayRows: awayRows, openAway: openAway, readWork: readWork, notDone: notDone, paintNotDone: paintNotDone,
    icon: icon, agentLogo: agentLogo, el: el, GLYPHS: GLYPHS,
  };
})();

if (typeof window !== "undefined") window.MindFlockHome = MindFlockHome;
if (typeof module !== "undefined" && module.exports) { module.exports = MindFlockHome; module.exports.Marks = MindFlockMarks; }
