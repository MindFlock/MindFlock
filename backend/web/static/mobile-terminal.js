/* The phone's live terminal: when it holds a socket, its type, and the way
 * back to live (mobile.js builds the xterm and speaks the socket).
 *
 * - A terminal holds a live socket only while it is on screen: a session's
 *   Terminal or Shell tab, the page in front. Home, a card, Reader, Diff and
 *   a page in the background hold none (memory and battery); the terminal
 *   attaches again the moment it is back on screen.
 * - Its type is the terminal's own: the computer's monospace font, the very
 *   list the desktop's terminals use (frontend/src/lib/terminalFont.ts
 *   TERM_FONT_FAMILY; a unit test pins the copy).
 * - Scrolled back (backend core/scroll_back.py): a drag up put the pane in
 *   tmux's scroll-back. The server says so with {"type": "scroll", "back":
 *   true|false}; the terminal shows one bar, "Scrolled back · Back to live"
 *   (the desktop's words, lib/scrolledBack.ts), and its button sends
 *   {"type": "live"}. Typing needs no button: the server leaves the
 *   scroll-back before the keys land.
 */
var MindFlockTerminal = (function () {
  "use strict";

  var FONT_FAMILY = 'ui-monospace, "Cascadia Code", Menlo, Consolas, monospace';
  var SCROLLED_BACK = "Scrolled back";
  var BACK_TO_LIVE = "Back to live";
  var LIVE_FRAME = JSON.stringify({ type: "live" });

  // s: {title, hidden, screen ("home" | "session"), view ("agent" | "shell" |
  // "chat" | "diff"), covered (a card or a sheet over the whole page)}.
  function onScreen(s) {
    s = s || {};
    if (!s.title || s.hidden || s.covered) return false;
    if (s.screen && s.screen !== "session") return false;
    return s.view === "agent" || s.view === "shell";
  }

  // The scroll frame's answer: true (scrolled back), false (live), or null
  // for any other frame.
  function scrollFrame(j) {
    if (!j || typeof j !== "object" || j.type !== "scroll") return null;
    return j.back === true;
  }

  // Show (back) or take away (!back) the bar over the terminal's host.
  function setScrolledBack(host, back, toLive) {
    if (!host || typeof document === "undefined") return;
    var bar = host.querySelector(":scope > .mt-back");
    if (!back) { if (bar) bar.remove(); return; }
    if (bar) return;
    bar = document.createElement("div");
    bar.className = "mt-back";
    bar.setAttribute("role", "status");
    var words = document.createElement("span");
    words.className = "mt-back-words";
    words.textContent = SCROLLED_BACK;
    var live = document.createElement("button");
    live.type = "button";
    live.className = "mt-back-live";
    live.textContent = BACK_TO_LIVE;
    // The terminal keeps the keyboard: a press never takes focus.
    live.addEventListener("mousedown", function (e) { e.preventDefault(); });
    live.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (toLive) toLive();
    });
    bar.appendChild(words);
    bar.appendChild(live);
    host.appendChild(bar);
  }

  return {
    FONT_FAMILY: FONT_FAMILY,
    SCROLLED_BACK: SCROLLED_BACK,
    BACK_TO_LIVE: BACK_TO_LIVE,
    LIVE_FRAME: LIVE_FRAME,
    onScreen: onScreen,
    scrollFrame: scrollFrame,
    setScrolledBack: setScrolledBack,
  };
})();

if (typeof window !== "undefined") window.MindFlockTerminal = MindFlockTerminal;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockTerminal;
