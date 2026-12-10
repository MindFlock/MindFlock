/* MindFlock phone page — the Flock layout's pure rules (mobile.js FLOCK).
 *
 * Three things the phone decides that must never be wrong, kept here as plain
 * functions of their inputs so node can run them (tests/unit/data/flock and
 * verify/check_flock_nav.mjs) on exactly the code the page runs:
 *
 *   group(row)        which Home group a session sits in: needs / working / quiet
 *   devices(rows)     the split of sessions by device (Home's strip); onDevice filters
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

  // The split of sessions by device, for the strip at the top of Home:
  // [{ key, label, total, needs }], this device ("" key) first, then each
  // other device in the order its first session came. [] when every session
  // is on one device: there is nothing to split.
  // row: { title, needs, device: "" | key, deviceLabel }
  function devices(rows) {
    var by = {}, order = [], seen = {};
    (rows || []).forEach(function (r) {
      if (!r || !r.title || seen[r.title]) return;
      seen[r.title] = true;
      var key = r.device ? String(r.device) : "";
      if (!by[key]) {
        by[key] = { key: key, label: key ? String(r.deviceLabel || key) : "This device", total: 0, needs: 0 };
        order.push(key);
      }
      by[key].total += 1;
      if (r.needs) by[key].needs += 1;
    });
    if (order.length < 2) return [];
    order.sort(function (a, b) { return (a === "" ? 0 : 1) - (b === "" ? 0 : 1); });
    return order.map(function (k) { return by[k]; });
  }
  // The rows of one device (key; "" = this one). null = every device, and a
  // device no row is on any more (it went away) is every device too.
  function onDevice(rows, key) {
    rows = rows || [];
    if (key == null) return rows;
    var some = rows.filter(function (r) { return r && (r.device ? String(r.device) : "") === key; });
    return some.length ? some : rows;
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
    /^\s*\S\s+\S+…\s*\(\d+s\b/,      // ✻ Sublimating… (2607s · ↓ 96542 tokens …
    /^\s*(thinking|tokens)\)?\s*$/,           // that line's wrapped tail
    /^\s*[⏸⏵]+\s/,                  // ⏸ manual mode on / ⏵⏵ accept edits on
    /^\s*❯\s*Try "/,                      // ❯ Try "fix lint errors"
    /^\s*Esc to cancel\b/i,                    // a dialog's keyboard hints
    /^\s*\[[\w.\-]{1,40}[:\]]\s*(\d+:)?[\w.\-]*[*\-#!~Z]?(\s|$)/,   // tmux's status bar: [mindflock0:bash*
    /^\s*\d{1,2}:\d{2}(\s+\d{1,2}-[A-Za-z]{3}-\d{2,4})?\s*$/,      // …and its clock, wrapped
  ];
  // A line you typed: "> Add a reset flow" (not a dialog's "❯ 1. Yes").
  var PROMPT = /^\s*[>❯]\s*(?!\d+\.\s)\S/;
  // A dialog's options: a run of numbered lines, one a Yes or a No.
  var OPTION = /^\s*[❯>]?\s*\d+\.\s+\S/;
  var YESNO = /^\s*[❯>]?\s*\d+\.\s+(Yes|No)\b/;
  var SAID = /^\s*\u25cf\s/;   // the agent speaking: "● I'll add redis."
  function chrome(line) {
    for (var i = 0; i < CHROME.length; i++) if (CHROME[i].test(line)) return true;
    return false;
  }
  function same(a, b) {
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }
  function prefixOf(a, b) {   // a, cut short at the screen's bottom, is the start of b
    if (!a.length || a.length > b.length) return false;
    for (var i = 0; i < a.length; i++) {
      var last = i === a.length - 1;
      if (a[i] !== b[i] && !(last && a[i] && b[i].indexOf(a[i]) === 0)) return false;
    }
    return true;
  }
  function trimEnd(a) { a = a.slice(); while (a.length && !a[a.length - 1].trim()) a.pop(); return a; }

  // lines: the screen's lines, top first → what was said, each turn once and
  // in order. Only ever drops lines: the result is the input minus some lines,
  // in the input's order (so an answer can't come before its question).
  //   1. the CLI's chrome, tmux's bar and blank runs go;
  //   2. a dialog (its question and its numbered Yes/No options) goes: the
  //      page shows a waiting dialog as its own row, and an old one is UI;
  //   3. a redrawn frame (6+ lines repeating the ones before) goes;
  //   4. lines above the first prompt that the screen shows again below it
  //      go (a frame cut at the top: a reply before its question);
  //   5. a turn (a prompt and what follows) that repeats the turn before it,
  //      or the start of it, goes: a resize redraws the screen;
  //   6. a closing paragraph the CLI shows again, with no prompt between, goes.
  function chatLines(lines) {
    var kept = [];
    (lines || []).forEach(function (l) {
      l = String(l);
      if (chrome(l)) return;
      if (!l.trim() && (!kept.length || !kept[kept.length - 1].trim())) return;
      kept.push(l);
    });
    // 2. dialogs
    var drop = {};
    for (var i = 0; i < kept.length; i++) {
      if (!OPTION.test(kept[i])) continue;
      var j = i, run = [], yn = false;
      while (j < kept.length && (OPTION.test(kept[j]) || (!kept[j].trim() && j + 1 < kept.length && OPTION.test(kept[j + 1])))) {
        if (kept[j].trim()) { run.push(j); if (YESNO.test(kept[j])) yn = true; }
        j++;
      }
      if (run.length >= 2 && yn) {
        run.forEach(function (k) { drop[k] = true; });
        // …its question, and the box above it (the tool and what it would
        // run), back to what was said before it.
        for (var q = i - 1; q >= 0 && q >= i - 3; q--) {
          if (!kept[q].trim()) continue;
          if (/\?\s*$/.test(kept[q])) {
            drop[q] = true;
            for (var b = q - 1; b >= 0 && b >= q - 8; b--) {
              if (PROMPT.test(kept[b]) || SAID.test(kept[b])) break;
              drop[b] = true;
            }
          }
          break;
        }
      }
      i = j;
    }
    kept = kept.filter(function (l, k) { return !drop[k]; }).filter(function (l, k, all) {
      return l.trim() || (k > 0 && all[k - 1].trim());
    });
    // 3. a redrawn frame
    var MIN_RUN = 6, MIN_WORDS = 3;
    var out = [];
    for (i = 0; i < kept.length; ) {
      var skip = 0;
      for (var p = MIN_RUN; p <= Math.min(80, out.length) && !skip; p++) {
        var k = Math.min(p, kept.length - i);
        if (k < MIN_RUN) break;
        var ok = true, words = 0;
        for (j = 0; j < k && ok; j++) {
          var mine = kept[i + j], was = out[out.length - p + j];
          var cut = i + j === kept.length - 1 && mine.length > 0 && was.indexOf(mine) === 0;
          ok = mine === was || cut;
          if (mine.trim()) words++;
        }
        if (ok && words >= MIN_WORDS) skip = k;
      }
      if (skip) { i += skip; continue; }
      out.push(kept[i++]);
    }
    // 4. above the first prompt
    var first = -1;
    for (i = 0; i < out.length && first < 0; i++) if (PROMPT.test(out[i])) first = i;
    if (first > 0) {
      var below = {};
      out.slice(first).forEach(function (l) { if (l.trim()) below[l] = true; });
      var head = out.slice(0, first).filter(function (l) { return !l.trim() || !below[l]; });
      out = head.concat(out.slice(first));
    }
    // 5. turns
    var turns = [], cur = [];
    out.forEach(function (l) {
      if (PROMPT.test(l) && cur.length) { turns.push(cur); cur = []; }
      cur.push(l);
    });
    if (cur.length) turns.push(cur);
    var kt = [];
    turns.forEach(function (t, n) {
      var prev = kt.length ? trimEnd(kt[kt.length - 1]) : null;
      var mine = trimEnd(t);
      if (n > 0 && prev && PROMPT.test(t[0]) && (same(mine, prev) || prefixOf(mine, prev))) return;
      kt.push(t);
    });
    out = [];
    kt.forEach(function (t) { out = out.concat(t); });
    while (out.length && !out[0].trim()) out.shift();
    while (out.length && !out[out.length - 1].trim()) out.pop();
    // 6. a closing paragraph shown again
    var last = out.length - 1;
    while (last > 0 && out[last].trim()) last--;
    var tail = out.slice(last ? last + 1 : 0);
    if (last > 0 && tail.length && tail.length <= 6) {
      var seenAt = -1;
      for (var x = last - tail.length; x >= Math.max(0, last - 60) && seenAt < 0; x--) {
        var all = true;
        for (var y = 0; y < tail.length && all; y++) all = out[x + y] === tail[y];
        if (all) seenAt = x;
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
    group: group, home: home, devices: devices, onDevice: onDevice, shipStep: shipStep, fresh: fresh,
    start: start, nav: nav, socketFor: socketFor, composeTo: composeTo,
    chatLines: chatLines,
  };
})();

if (typeof window !== "undefined") window.MindFlockFlock = MindFlockFlock;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockFlock;
