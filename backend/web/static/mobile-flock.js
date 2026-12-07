/* MindFlock phone page — the Flock layout's pure rules (mobile.js FLOCK).
 *
 * Three things the phone decides that must never be wrong, kept here as plain
 * functions of their inputs so node can run them (tests/unit/data/flock and
 * verify/check_flock_nav.mjs) on exactly the code the page runs:
 *
 *   group(row)        which Home group a session sits in: needs / working / quiet
 *   home(rows)        the whole Home list: three groups, ordered, counted
 *   shipStep(inst, a) the one "next step" button: Commit N files / Push / Open PR / Merge
 *   nav(state, act)   the screen: Home or one session, which tab, and where
 *                     the socket and anything you type are allowed to go
 *
 * No DOM, no fetch, no globals read. window.MindFlockFlock in the page,
 * module.exports under node. */
var MindFlockFlock = (function () {
  "use strict";

  var GROUPS = ["needs", "working", "quiet"];
  var VIEWS = ["chat", "agent", "shell", "diff"];
  // States that mean "busy on its own": the rail's working, starting, the
  // verify run and a usage limit it waits out by itself.
  var BUSY = { working: true, starting: true, verifying: true, limit: true };

  // row: { title, needs: "" | kind, state: rail state word }
  function group(row) {
    if (row && row.needs) return "needs";
    if (row && BUSY[row.state]) return "working";
    return "quiet";
  }

  // rows in attention order (mobile.js attnRank) → { needs: [], working: [],
  // quiet: [], count: needs.length, total }. A row's place inside its group is
  // the order it came in, so the rail's ranking survives.
  function home(rows) {
    var out = { needs: [], working: [], quiet: [], count: 0, total: 0 };
    var seen = {};
    (rows || []).forEach(function (r) {
      if (!r || !r.title || seen[r.title]) return;
      seen[r.title] = true;
      out[group(r)].push(r);
      out.total += 1;
    });
    out.count = out.needs.length;
    return out;
  }

  function n(v) { var x = Number(v); return isFinite(x) && x > 0 ? Math.floor(x) : 0; }
  function plural(k, one, many) { return k + " " + (k === 1 ? one : many); }

  // inst: an /api/instances row; act: mobile.js nextAct(inst) ("commit" |
  // "push" | "pr" | "merge" | null). → { act, label } or null when there is
  // nothing to ship. Commit is offered only with something to commit: a stage
  // of "agent" with a clean tree has nothing to put in a commit.
  function shipStep(inst, act) {
    if (!inst || !act) return null;
    if (act === "commit") {
      var un = (inst.diff_stat && inst.diff_stat.uncommitted) || {};
      var files = n(un.files);
      var forced = inst.stage === "interrupt" || !!inst.stage_reset;
      if (!files && !forced) return null;
      return { act: "commit", label: files ? "Commit " + plural(files, "file", "files") : "Commit" };
    }
    if (act === "push") return { act: "push", label: "Push" };
    if (act === "pr") return { act: "pr", label: "Open PR" };
    if (act === "merge") return { act: "merge", label: "Merge" };
    return null;
  }

  // "New since you looked": a quiet session whose last change came after you
  // last had it on screen. since and seenAt are seconds; a session never
  // opened here is not new (or every card would be, on a fresh phone).
  function fresh(row, since, seenAt) {
    if (!row || group(row) !== "quiet") return false;
    var a = Number(since), b = Number(seenAt);
    return isFinite(a) && isFinite(b) && b > 0 && a > b;
  }

  // ---- the screen -------------------------------------------------------
  // state: { screen: "home" | "session", current: title | null,
  //          view: "chat" | "agent" | "shell" | "diff", note: "" }
  // list:  [{ title, peer: bool, ready: bool }] — ready = has a terminal to
  //        attach to (not loading, not paused, workspace there)
  function start() { return { screen: "home", current: null, view: "chat", note: "" }; }

  function find(list, title) {
    for (var i = 0; i < (list || []).length; i++) if (list[i] && list[i].title === title) return list[i];
    return null;
  }
  function firstView(row, pref) {
    if (row && row.peer) return "agent";        // a peer's row has its agent and nothing else
    return pref === "agent" ? "agent" : "chat";
  }

  // act: { type: "open", title, pref } | { type: "back" } | { type: "tab", view }
  //    | { type: "poll" } | { type: "closed", title }
  // Every refusal returns the SAME state object, so a caller can tell.
  function nav(state, act, list) {
    var s = state || start();
    var a = act || {};
    if (a.type === "open") {
      var row = find(list, a.title);
      if (!row) return s;
      return { screen: "session", current: row.title, view: firstView(row, a.pref), note: "" };
    }
    if (a.type === "back") {
      if (s.screen === "home" && !s.note) return s;
      return { screen: "home", current: null, view: s.view, note: "" };
    }
    if (a.type === "tab") {
      if (s.screen !== "session" || VIEWS.indexOf(a.view) < 0 || a.view === s.view) return s;
      var cur = find(list, s.current);
      if (cur && cur.peer && a.view !== "agent" && a.view !== "chat") return s;
      return { screen: s.screen, current: s.current, view: a.view, note: s.note };
    }
    if (a.type === "poll" || a.type === "closed") {
      if (s.screen !== "session") return s;
      var gone = a.type === "closed" ? a.title === s.current : !find(list, s.current);
      if (!gone) return s;
      return { screen: "home", current: null, view: s.view, note: "gone" };
    }
    return s;
  }

  // Where the socket may point: the session on screen, and only when it has a
  // terminal to attach to. Home holds none. A session whose agent is gone
  // (row.gone) still has its Shell, but nothing to attach on Live or Chat.
  function socketFor(state, list) {
    if (!state || state.screen !== "session" || !state.current) return null;
    var row = find(list, state.current);
    if (!row || !row.ready) return null;
    if (row.gone && state.view !== "shell") return null;
    return row.title;
  }

  // Chat for a session with no transcript reads its screen. These are the
  // agent CLI's own chrome, not what it said: a spinner line, the mode bar,
  // the shortcut hint, the prompt's suggestion.
  var CHROME = [
    /esc to interrupt/i,
    /\?\s*for shortcuts/i,
    /^\s*\S\s+\S+\u2026\s*\(\d+s\b/,      // ✻ Sublimating… (2607s · ↓ 96542 tokens …
    /^\s*(thinking|tokens)\)?\s*$/,           // that line's wrapped tail
    /^\s*[\u23f8\u23f5]+\s/,                  // ⏸ manual mode on / ⏵⏵ accept edits on
    /^\s*\u276f\s*Try "/,                      // ❯ Try "fix lint errors"
  ];
  var PROMPT = /^\s*[>\u276f]\s*\S/;   // a line you typed: "> Add a reset flow"
  function chrome(line) {
    for (var i = 0; i < CHROME.length; i++) if (CHROME[i].test(line)) return true;
    return false;
  }
  // lines: the screen's lines, top first → the same minus chrome, blank
  // runs folded to one, and a redrawn frame dropped.
  function chatLines(lines) {
    var kept = [];
    (lines || []).forEach(function (l) {
      l = String(l);
      if (chrome(l)) return;
      if (!l.trim() && (!kept.length || !kept[kept.length - 1].trim())) return;
      kept.push(l);
    });
    // A redrawn frame: a run of at least 6 lines (3 with words) that repeats,
    // in order, the lines kept P back. Shorter runs stay: the same short
    // question asked twice is two turns, not a redraw. The newest copy may be
    // cut short by the screen's bottom (its last line a prefix). The result is
    // always the input minus some lines, in the input's order.
    var MIN_RUN = 6, MIN_WORDS = 3;
    var out = [];
    for (var i = 0; i < kept.length; ) {
      var skip = 0;
      for (var p = MIN_RUN; p <= Math.min(80, out.length) && !skip; p++) {
        var k = Math.min(p, kept.length - i);
        if (k < MIN_RUN) break;
        var same = true, words = 0;
        for (var j = 0; j < k && same; j++) {
          var mine = kept[i + j], was = out[out.length - p + j];
          var cut = i + j === kept.length - 1 && mine.length > 0 && was.indexOf(mine) === 0;
          same = mine === was || cut;
          if (mine.trim()) words++;
        }
        if (same && words >= MIN_WORDS) skip = k;
      }
      if (skip) { i += skip; continue; }
      out.push(kept[i++]);
    }
    while (out.length && !out[out.length - 1].trim()) out.pop();
    // A CLI shows its last message again at the bottom of the screen: a
    // closing paragraph that already stands in the last 60 lines goes, but
    // only when no prompt of yours sits between the two copies. After a
    // prompt, the same words are a new answer to a new turn.
    var last = out.length - 1;
    while (last > 0 && out[last].trim()) last--;
    var tail = out.slice(last ? last + 1 : 0);
    if (last > 0 && tail.length && tail.length <= 6) {
      var seenAt = -1;
      for (var a = last - tail.length; a >= Math.max(0, last - 60) && seenAt < 0; a--) {
        var all = true;
        for (var b = 0; b < tail.length && all; b++) all = out[a + b] === tail[b];
        if (all) seenAt = a;
      }
      var turned = false;
      for (var c = seenAt + tail.length; seenAt >= 0 && c < last && !turned; c++) turned = PROMPT.test(out[c]);
      if (seenAt >= 0 && !turned) {
        out = out.slice(0, last);
        while (out.length && !out[out.length - 1].trim()) out.pop();
      }
    }
    return out;
  }

  // Where text typed in the box goes: on Home it starts a new session
  // ("new"); on a session screen it goes to that session and nowhere else.
  function composeTo(state) {
    if (!state || state.screen !== "session" || !state.current) return { kind: "new", title: null };
    return { kind: "send", title: state.current };
  }

  return {
    GROUPS: GROUPS, VIEWS: VIEWS,
    group: group, home: home, shipStep: shipStep, fresh: fresh,
    start: start, nav: nav, socketFor: socketFor, composeTo: composeTo,
    chatLines: chatLines,
  };
})();

if (typeof window !== "undefined") window.MindFlockFlock = MindFlockFlock;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockFlock;
