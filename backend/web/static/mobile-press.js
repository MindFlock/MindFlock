/* MindFlock phone page: a press is never lost to a redraw.
 *
 * WebKit on iOS drops the click of a tap when the page changes around it
 * between the finger going down and coming up, even when the button pressed
 * is the same node, still connected (the iPhone's live walk, 2 presses in
 * 24: the list and the pills redrawn 15–19 ms after pointer down, pointer up
 * on the same button, no click, nothing sent).
 *
 * So while a finger is down, every redraw that is not the person's own
 * waits: a redraw path calls
 *
 *   if (window.MindFlockPress && MindFlockPress.hold("<its name>", function () { <itself, again> })) return;
 *
 * as its first line. hold() is false when no finger is down (draw now), and
 * true when one is: the redraw is kept, the last one per name, and runs
 * right after the press ends (its click has been handled, or the press was
 * cancelled, e.g. it became a scroll). Once the click is on its way it can
 * no longer be lost, so what the click itself draws is drawn at once.
 */
var MindFlockPress = (function () {
  "use strict";
  var W = typeof window !== "undefined" ? window : null;
  if (W && W.MindFlockPress) return W.MindFlockPress;

  // How long after the finger comes up a click may still arrive; then the
  // press is over without one (it moved off the button, say).
  var CLICK_WAIT_MS = 350;
  // A finger that never comes up (an up the page never heard): redraws go on.
  var STUCK_MS = 8000;

  var P = { fingers: 0, order: [], kept: {}, upTimer: null, stuckTimer: null };

  function down() { return P.fingers > 0; }

  function hold(name, again) {
    if (!down()) return false;
    if (!Object.prototype.hasOwnProperty.call(P.kept, name)) P.order.push(name);
    P.kept[name] = again;
    return true;
  }

  function release() {
    P.fingers = 0;
    clearTimeout(P.upTimer);
    clearTimeout(P.stuckTimer);
    var order = P.order, kept = P.kept;
    P.order = [];
    P.kept = {};
    order.forEach(function (name) {
      try { kept[name](); } catch (e) { if (typeof console !== "undefined") console.error(e); }
    });
  }
  // After the event in hand has run all its listeners.
  function releaseSoon() { clearTimeout(P.upTimer); P.upTimer = setTimeout(release, 0); }

  function onDown(ev) {
    if (ev && ev.isPrimary === false && P.fingers) return;
    P.fingers += 1;
    clearTimeout(P.upTimer);
    clearTimeout(P.stuckTimer);
    P.stuckTimer = setTimeout(release, STUCK_MS);
  }
  function onUp() {
    if (!P.fingers) return;
    // Still held until its click (or CLICK_WAIT_MS without one).
    clearTimeout(P.upTimer);
    P.upTimer = setTimeout(release, CLICK_WAIT_MS);
  }
  function onClick() {
    if (!P.fingers) return;
    // The click is here: nothing can lose it now. What it draws, it draws
    // at once; the held redraws run when its listeners are done.
    P.fingers = 0;
    releaseSoon();
  }
  function onCancel() { if (P.fingers) releaseSoon(); }

  function install(doc) {
    if (!doc || !doc.addEventListener) return;
    // Capture, on the document: before any listener of the page's own.
    doc.addEventListener("pointerdown", onDown, true);
    doc.addEventListener("pointerup", onUp, true);
    doc.addEventListener("pointercancel", onCancel, true);
    doc.addEventListener("click", onClick, true);
  }

  var api = { hold: hold, down: down, release: release, install: install, CLICK_WAIT_MS: CLICK_WAIT_MS, STUCK_MS: STUCK_MS };
  if (W) {
    W.MindFlockPress = api;
    if (typeof document !== "undefined") install(document);
  }
  return api;
})();

if (typeof module !== "undefined" && module.exports) module.exports = MindFlockPress;
