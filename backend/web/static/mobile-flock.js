/* MindFlock phone page — the Flock layout's pure rules (mobile.js FLOCK).
 *
 * Three things the phone decides that must never be wrong, kept here as plain
 * functions of their inputs so node can run them (tests/unit/data/flock and
 * verify/check_flock_nav.mjs) on exactly the code the page runs:
 *
 *   group(row)        which Home group a session sits in: needs / working / quiet
 *   devices(rows)     the split of sessions by device; onDevice filters
 *   home(rows)        the whole Home list: three groups, ordered, counted
 *   fold(rows, opts)  Home's folds: Needs you on top (never folded), then each
 *                     device's sessions, workers under their parent; hidden()
 *                     and digest() go with it
 *   columns(rows)     landscape Home: one column per device, needs-you rows
 *                     lit at the top of their own device's column; layout()
 *                     picks it, words() is the chip and button table,
 *                     lines() what a row or card says under its name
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

  // The quiet count's breakdown, for experts (the usability study, E08:
  // "quiet" stays — non-programmers read "idle" as stuck — but programmers
  // wanted idle, paused and closed told apart): "2 Awaiting task · 1 Agent
  // closed", each row's own chip word, the most common first. "" for none.
  function quietBreakdown(rows) {
    var n = {}, order = [];
    (rows || []).forEach(function (r) {
      if (!r) return;
      var w = String((r.ss && r.ss.label) || "Quiet");
      if (!n[w]) { n[w] = 0; order.push(w); }
      n[w] += 1;
    });
    order.sort(function (a, b) { return n[b] - n[a] || order.indexOf(a) - order.indexOf(b); });
    return order.map(function (w) { return n[w] + " " + w; }).join(" · ");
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
        by[key] = { key: key, label: key ? String(r.deviceLabel || key) : "This computer", total: 0, needs: 0 };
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
    // A finished one (its work to check, or merged) opens on the Reader: what
    // it did is the thing to read (u10's phone walk: it opened on Terminal).
    if (row && row.done) return "chat";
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

  // ---- Home's folds -----------------------------------------------------
  // Home folds three ways: workers under the session that started them, a
  // device's sessions under its header, and the To-do and Ready to check
  // lists into one summary line. One rule holds over all of them: a session
  // that needs you is never folded away. It is always a card in the Needs
  // you list at the top, whatever is folded below it, and a fold that holds
  // one says so with a needs-you count on its header or its parent's card.
  //
  // rows: in attention order, as mobile.js flockRows makes them:
  //   { title, needs: "" | kind, state, device: "" | key, deviceLabel, parent: "" | title }
  // opts: { closed: { deviceKey: true }, open: { parentTitle: true } } — what
  //   the person folded: a device header shut, a parent's workers shown.
  // →
  //   { needs:    [entry],   every session that needs you, on every device
  //     sections: [section], this device first, then the others as they came
  //     multi:    bool,      sessions on more than one device (headers show)
  //     count:    n,         how many need you
  //     total:    n }        sessions in all
  //   section: { key, label, total, needs, open, entries: [entry] } — total
  //     and needs count every session on the device, folded or not; entries
  //     are its sessions that do not need you (those are on top), workers
  //     under their parent, busy ones first.
  //   entry: { row, kids: [row], kidsNeed: n, open: bool }. A family is its
  //     topmost session still listed; kids are everyone below it, in order. A
  //     worker whose parent is gone stands on its own.
  function devKey(r) { return r && r.device ? String(r.device) : ""; }
  function fold(rows, opts) {
    opts = opts || {};
    var closed = opts.closed || {}, opened = opts.open || {};
    var list = [], by = {}, at = {};
    (rows || []).forEach(function (r) {
      if (!r || !r.title || by[r.title]) return;
      by[r.title] = r;
      at[r.title] = list.length;
      list.push(r);
    });
    // The topmost listed ancestor of each row. Parents that name each other
    // in a loop are led by the one listed first, whoever is asked.
    function root(r) {
      var cur = r, chain = [r], seen = {};
      seen[cur.title] = true;
      while (cur.parent && by[cur.parent]) {
        if (seen[cur.parent]) {
          var loop = chain.slice(chain.indexOf(by[cur.parent]));
          return loop.reduce(function (a, b) { return at[b.title] < at[a.title] ? b : a; });
        }
        cur = by[cur.parent];
        seen[cur.title] = true;
        chain.push(cur);
      }
      return cur;
    }
    var fam = {}, roots = [];
    list.forEach(function (r) {
      var top = root(r);
      if (!fam[top.title]) {
        fam[top.title] = { row: top, kids: [], kidsNeed: 0, open: !!opened[top.title] };
        roots.push(top.title);
      }
      if (top !== r) {
        fam[top.title].kids.push(r);
        if (r.needs) fam[top.title].kidsNeed += 1;
      }
    });
    var out = { needs: [], sections: [], multi: false, count: 0, total: list.length };
    var secs = {}, order = [];
    function section(r) {
      var k = devKey(r);
      if (!secs[k]) {
        secs[k] = { key: k, label: k ? String(r.deviceLabel || k) : "This computer", total: 0, needs: 0, open: !closed[k], entries: [] };
        order.push(k);
      }
      return secs[k];
    }
    list.forEach(function (r) {
      var s = section(r);
      s.total += 1;
      if (r.needs) { s.needs += 1; out.count += 1; }
    });
    // Needs you: every session that does, in the order it came. A parent
    // brings its family (its card says how many workers, and opens them); a
    // worker is its own card here as well as under its parent.
    list.forEach(function (r) {
      if (!r.needs) return;
      out.needs.push(fam[r.title] || { row: r, kids: [], kidsNeed: 0, open: false });
    });
    roots.forEach(function (t) {
      var e = fam[t];
      if (e.row.needs) return;
      section(e.row).entries.push(e);
    });
    order.sort(function (a, b) { return (a === "" ? 0 : 1) - (b === "" ? 0 : 1); });
    out.sections = order.map(function (k) {
      var s = secs[k];
      // Busy first, the rest after: each keeps the order it came in.
      var busy = s.entries.filter(function (e) { return group(e.row) === "working"; });
      var rest = s.entries.filter(function (e) { return group(e.row) !== "working"; });
      s.entries = busy.concat(rest);
      return s;
    });
    out.multi = out.sections.length > 1;
    // One device: there is nothing to fold by device, so nothing is.
    if (!out.multi) out.sections.forEach(function (s) { s.open = true; });
    return out;
  }

  // The titles that need you and are missing from fold()'s Needs you list:
  // the rule above says this is always [].
  // f: fold()'s result, or columns()'s (each col's entries are on screen).
  function hidden(rows, f) {
    var on = {};
    ((f && f.needs) || []).forEach(function (e) { on[e.row.title] = true; });
    ((f && f.cols) || []).forEach(function (c) {
      c.entries.forEach(function (e) { if (e.row.needs) on[e.row.title] = true; });
    });
    var miss = [];
    (rows || []).forEach(function (r) {
      if (r && r.title && r.needs && !on[r.title] && miss.indexOf(r.title) < 0) miss.push(r.title);
    });
    return miss;
  }

  // What a fold says when it is shut. A device header: its sessions and how
  // many need you. A parent's card: how many workers, and how many need you.
  function needWords(k) { return k + (k === 1 ? " needs you" : " need you"); }
  function deviceWords(s) {
    var w = plural(s.total, "session", "sessions");
    return s.needs ? w + " · " + needWords(s.needs) : w;
  }
  function kidsWords(e) {
    var k = e && e.kids ? e.kids.length : 0;
    if (!k) return "";
    var w = plural(k, "worker", "workers");
    return e.kidsNeed ? w + " · " + needWords(e.kidsNeed) : w;
  }

  // counts: { check, todo, you } — open check cards, open to-dos, and how
  // many of those to-dos are yours to do → the summary line: { parts: [{ key:
  // "check" | "todo", n, text }], you: n, mark: "(1 waiting on you)" | "" }.
  // The mark names what it counts: it is NOT the "need you" count (sessions
  // stopped until you act), so it never says "needs you" beside that number.
  // No parts when there is nothing to check and nothing to do.
  function digest(counts) {
    var c = counts || {};
    var check = n(c.check), todo = n(c.todo), you = Math.min(n(c.you), todo);
    var parts = [];
    if (check) parts.push({ key: "check", n: check, text: check + " to check" });
    if (todo) parts.push({ key: "todo", n: todo, text: plural(todo, "to-do", "to-dos") });
    return { parts: parts, you: you, mark: you ? "(" + you + " waiting on you)" : "" };
  }

  // ---- the words ---------------------------------------------------------
  // One table for a session's chip and its one button, the same on the desktop
  // and here (.100x common rules): Asks you / Paused in the attention tone,
  // Failed / Agent closed in the failed one, Review it quiet (the words
  // table's state words, stamped); the buttons Answer, Done, Carry on, Run it
  // again, Restart, Open. An ellipsis only on a button
  // that opens a further choice, so none of these has one: each does its
  // thing in one tap (Answer opens the answer sheet, which IS the answer).
  // s: { needs: "" | kind, reason: sessionState reason, dialog: bool (a
  //      tool-approval prompt), offline: bool, verifyStop: bool (the route
  //      stop is a Verify, answered in the session), unread: bool (the
  //      stop finished but its result could not be read), checkable: bool (it
  //      finished and an open check card waits on your look: "3 to check"),
  //      state: rail state word }
  // → { chip, tone: "attention" | "failed" | "quiet", act, verb } or null:
  //   not one of the table's states, the caller keeps its own words.
  function words(s) {
    s = s || {};
    if (s.needs === "asking") return { chip: "Asks you" /*w:state.asks*/, tone: "attention", act: "answer", verb: "Answer" };
    if (s.reason === "flight_paused") return { chip: "Paused" /*w:state.paused*/, tone: "attention", act: "carry_on", verb: "Carry on" };
    // A stop whose result could not be read: Run it again leads, never Done
    // (Done would count it as passed in one tap).
    if (s.needs === "wait_for_me" && s.unread) return { chip: "Asks you" /*w:state.asks*/, tone: "attention", act: "retry", verb: "Run it again" };
    if (s.needs === "wait_for_me")
      return s.verifyStop ? { chip: "Asks you" /*w:state.asks*/, tone: "attention", act: "open", verb: "Open" }
                          : { chip: "Asks you" /*w:state.asks*/, tone: "attention", act: "done", verb: "Done" };
    if (s.needs === "halted") return { chip: "Failed" /*w:state.failed*/, tone: "failed", act: "retry", verb: "Run it again" };
    // Offline is NOT needs-you: red, with its Restart, but never counted.
    if (s.offline) return { chip: "Agent closed" /*w:state.offline*/, tone: "failed", act: "restart", verb: "Restart" };
    // Finished and not looked at yet: what the summary line's "N to check"
    // counts, so each of them can be found on Home. Quiet: it asks nothing.
    if (s.checkable && !s.needs && !BUSY[s.state]) return { chip: "Review it" /*w:state.review*/, tone: "quiet", act: "open", verb: "Open" };
    return null;
  }

  // ---- the two buttons of a Needs-you card ----------------------------------
  // The desktop's one card shape, on the phone (frontend lib/cardFace): No at
  // the left, an outline; Yes at the right, the only filled one; each says
  // what it will do. The words come from the same table, in the same three
  // sets (the browser's `mf-card-words`; Friendly when unset).
  //   s: what words() takes, plus
  //      canFix    a halted stop the agent can be handed (this device's)
  //      gap       a push that failed for want of a remote ("no_remote") or
  //                a sign-in ("no_sign_in"): no agent can fix it, so the
  //                Yes skips the stop or runs it again (row flight.step.gap,
  //                the server's core.remote_gap)
  //      restart   the word for bringing a stopped agent back (Restart,
  //                Start, Wake)
  //      ship      the next git step's label when work is ready ("Push")
  //      shipAct   that step ("commit" | "push" | "pr" | "merge")
  //   → { yes: { label, does, act }, no: { label, does, act } | null } | null
  // act says what the page does: answer (open the question), done, carry_on,
  // fix, retry, restart, checks_fix, verify_yes, verify_no, verify_fix,
  // ship, sheet (open its sheet), say (a note to the agent), leave (take
  // the buttons off this card, in this browser).
  var PAIR_WORDS = {
    paused: { plain: ["Carry on", "Hold it\u2026"], friendly: ["Carry on", "Wait a bit\u2026"], casual: ["Carry on", "Hold up\u2026"] },
    stop: { plain: ["Done", "Not right\u2026"], friendly: ["All good", "Not quite\u2026"], casual: ["Nice", "Nah, redo it\u2026"] },
    failed: { plain: ["Let the agent fix it"], friendly: ["Please fix it"], casual: ["Intern, please fix"] },
    plan: { plain: ["Go", "Change the plan\u2026"], friendly: ["Sounds good", "Let's change it\u2026"], casual: ["Go for it", "Nah, re-plan\u2026"] },
  };
  var SHIP_DOES = {
    commit: "Commits the work", push: "Pushes the branch", pr: "Opens the pull request form", merge: "Opens the merge step",
  };
  function pair(s, set) {
    s = s || {};
    var w = function (k) { return (PAIR_WORDS[k][set] || PAIR_WORDS[k].friendly); };
    var b = function (label, does, act) { return { label: label, does: does, act: act }; };
    var LEAVE = b("Leave it", "Takes the buttons off this card", "leave");
    if (s.needs === "asking") return { yes: b("Answer\u2026", "Opens its question", "answer"), no: null };
    if (s.reason === "flight_paused")
      return { yes: b(w("paused")[0], "The route carries on", "carry_on"),
               no: b(w("paused")[1], "Stays paused. The agent gets your why", "say") };
    // The desktop's ask (lib/stopAsks.ts `unread`): Run it again first, the
    // other answers one tap away in its sheet.
    if (s.needs === "wait_for_me" && s.unread)
      return { yes: b("Run it again", "Runs the stop again from the start", "retry"),
               no: b("More answers\u2026", "Count it as passed, send it to the agent, or stop the route", "sheet") };
    if (s.needs === "wait_for_me")
      return s.verifyStop ? { yes: b("Open the checks", "Shows the steps to try", "open"), no: null }
                          : { yes: b(w("stop")[0], "Marks this stop done. The route goes on", "done"),
                              no: b(w("stop")[1], "The agent gets your why and fixes it", "say") };
    if (s.needs === "halted" && s.gap === "no_remote")
      return { yes: b("Skip this stop", "Nothing to push to. The route goes on", "skip"),
               no: b("More answers\u2026", "Run it again, or open it", "sheet") };
    if (s.needs === "halted" && s.gap)
      return { yes: b("Run it again", "Sign in first, or it fails the same way", "retry"),
               no: b("More answers\u2026", "Skip it, or open it", "sheet") };
    if (s.needs === "halted")
      return { yes: s.canFix ? b(w("failed")[0], "The agent fixes it, then the stop runs again", "fix")
                             : b("Run it again", "Runs the stop again as it is", "retry"),
               no: b("More answers\u2026", "Run it again, skip it, or open it", "sheet") };
    if (s.reason === "verify_confirm")
      return { yes: b("Verified", "You tried the steps and they worked", "verify_yes"),
               no: b("Not verified\u2026", "The agent gets what you saw", "verify_no") };
    if (s.reason === "verify_failed" || s.reason === "verify_blocked")
      return { yes: b("Please fix it", "Its agent gets what failed and fixes it", "verify_fix"), no: LEAVE };
    if (s.reason === "checks_failing" || s.reason === "precommit_failed")
      return { yes: b("Please fix it", "Tells the agent to find out why and fix it", "checks_fix"), no: LEAVE };
    if (s.needs === "plan")
      return { yes: b(w("plan")[0] + "\u2026", "Opens the plan. You press Go there", "sheet"),
               no: b(w("plan")[1], "It re-plans with your note", "say") };
    if (s.needs === "approval")
      return { yes: b("Approve\u2026", "Opens what it wants to ship", "sheet"),
               no: b("Not yet\u2026", "Nothing ships. The agent gets your why", "say") };
    if (s.needs === "ready" && s.ship)
      return { yes: b(s.ship, SHIP_DOES[s.shipAct] || "Takes the next step", "ship"),
               no: b("Not yet\u2026", "Nothing ships. The agent gets your why", "say") };
    if (s.needs) return { yes: b(s.needs === "behaviors" ? "Open the checks" : "Fix\u2026", s.needs === "behaviors" ? "Shows what Verify found" : "Opens what is wrong", "sheet"), no: null };
    if (s.offline) {
      var word = s.restart || "Restart";
      return { yes: b(word === "Restart" || word === "Start" || word === "Wake" ? word + " it" : word, "Starts the agent again, with its conversation", "restart"),
               no: b("Leave it", "The agent stays stopped", "leave") };
    }
    return null;
  }

  // ---- what a row says under its name -------------------------------------
  // The shared rule (.100x common.md): the purpose is the subtitle wherever a
  // session is listed, and the chip carries the state. A row with a button (it
  // needs you, or it is Offline) is "lit": its purpose gets a line of its own
  // (never squeezed beside the chip and the button), then what it waits on.
  // s: { needs: "" | kind, offline: bool, purpose, headline (the task's own
  //      words, when no purpose came), why (the command you would approve,
  //      the question, the stop) }
  // → { lit, purpose, why } — why only on a row that needs you, and never a
  //   repeat of the purpose.
  function oneLine(v) { return String(v == null ? "" : v).replace(/\s+/g, " ").trim(); }
  function lines(s) {
    s = s || {};
    var purpose = oneLine(s.purpose) || oneLine(s.headline);
    var why = s.needs ? oneLine(s.why) : "";
    if (why === purpose) why = "";
    return { lit: !!(s.needs || s.offline), purpose: purpose, why: why };
  }

  // ---- landscape: a column per device ------------------------------------
  // Which Home layout a screen gets: "columns" (one column per device, a
  // one-line row per session) on a screen wider than it is tall and wide
  // enough for two columns, else "list". Width and orientation decide, never
  // height alone: an 844-wide phone is columns at 390 tall and at 600 tall.
  var COLUMNS_MIN_W = 560;
  function layout(w, h) {
    w = Number(w) || 0; h = Number(h) || 0;
    return w > h && w >= COLUMNS_MIN_W ? "columns" : "list";
  }

  // rows, opts: as fold(). → { cols: [col], count, total } — one col per
  // device, this one first (one col when every session is on this device):
  //   col: { key, label, total, needs, weight, entries: [entry] }
  // weight: the column's share of the width (CSS flex-grow). More sessions,
  // a wider column, but at most 5:3 to a small one: a row needs room for
  // its purpose, and a device with few sessions still gets a readable column.
  // A col's entries are its sessions that need you first (lit, in attention
  // order), then the rest as fold() orders them (busy first). Workers stay
  // folded under their parent (entry.kids, "3 workers · 1 needs you"); a
  // worker that needs you is ALSO its own entry in its device's column, so no
  // fold hides it. count and total are fold()'s, so every number agrees.
  function columns(rows, opts) {
    var f = fold(rows, { open: (opts && opts.open) || {} });
    var cols = f.sections.map(function (s) {
      var mine = f.needs.filter(function (e) { return devKey(e.row) === s.key; });
      var entries = mine.concat(s.entries);
      return { key: s.key, label: s.label, total: s.total, needs: s.needs, weight: colWeight(entries.length), entries: entries };
    });
    return { cols: cols, count: f.count, total: f.total };
  }

  var COL_WEIGHT_MIN = 3, COL_WEIGHT_MAX = 5;
  function colWeight(k) { return Math.min(COL_WEIGHT_MAX, Math.max(COL_WEIGHT_MIN, n(k))); }

  // Where text typed in the box goes: on Home it starts a new session
  // ("new"); on a session screen it goes to that session and nowhere else.
  function composeTo(state) {
    if (!state || state.screen !== "session" || !state.current) return { kind: "new", title: null };
    return { kind: "send", title: state.current };
  }

  // ---- 1.0: the page, and what its Home says (T-090, SPEC §11) --------------
  // Three pages, one switch (⋯ › Classic layout, or the link's ?layout=):
  //   "v1"     the 1.0 Home: what needs you first (the default)
  //   "flock"  0.24's Home, kept one release as ?layout=classic (OD-34)
  //   "one"    the page before the Flock: one session on screen, the others
  //            behind its name (0.24 stored it as "classic"; now ?layout=one)
  // query: the link's ?layout= value; stored: localStorage mf_m_layout. A
  // link's value is for that visit; the stored one is what ⋯ chose.
  // mobile.html's first-paint script says the same in a line: keep in step.
  function layoutOf(query, stored) {
    var q = String(query || "");
    if (q === "v1") return "v1";
    if (q === "classic" || q === "flock") return "flock";
    if (q === "one") return "one";
    var s = String(stored || "");
    if (s === "classic") return "one";
    if (s === "classic-home") return "flock";
    return "v1";
  }
  // The stored value for a page (layoutOf reads it back as the same page).
  function layoutStored(mode) { return mode === "one" ? "classic" : mode === "flock" ? "classic-home" : "v1"; }

  // The state words (words.json, stamped by scripts/check_words.py --write)
  // and each state's icon (words.json `icon`; the sprite's st-* glyphs). A
  // row never prints the word: it is the icon's label and its long press.
  var STATE_WORD = {
    working: "Working" /*w:state.working*/,
    asks: "Asks you" /*w:state.asks*/,
    paused: "Paused" /*w:state.paused*/,
    review: "Review it" /*w:state.review*/,
    failed: "Failed" /*w:state.failed*/,
    offline: "Agent closed" /*w:state.offline*/,
    waiting: "Waits" /*w:state.waiting*/,
    idle: "Idle" /*w:state.idle*/,
    asleep: "Asleep" /*w:state.asleep*/,
    landed: "Landed" /*w:state.landed*/,
    moving: "Moving" /*w:state.moving*/,
  };
  var STATE_ICON = {
    working: "st-working", asks: "st-asks", paused: "st-paused", review: "st-review", failed: "st-failed",
    offline: "st-offline", waiting: "st-waiting", idle: "st-idle", asleep: "st-waiting", landed: "st-landed",
    moving: "st-waiting",
  };
  // The one colour of each status glyph (frontend/src/icons/names.ts): the
  // only colour a row carries, with its route dots (SPEC §4.3).
  var ICON_TONE = {
    "st-working": "text", "st-asks": "attn", "st-review": "attn", "st-paused": "attn", "st-failed": "danger",
    "st-offline": "danger", "st-waiting": "muted", "st-idle": "muted", "st-landed": "done",
  };

  // Which 1.0 state a session is in (SPEC §5.3's table).
  // s: { needs: "" | kind (mobile.js needsYouKind), reason (sessionState),
  //      state (rail word), offline, asleep, landed, moving, checkable }
  // → a words.json state id.
  function stateOf(s) {
    s = s || {};
    if (s.reason === "flight_paused") return "paused";
    // A question, a permission, a plan, a stop that waits for you (§5.3:
    // "waits for you at a stop" is Asks you).
    if (s.needs === "asking" || s.needs === "approval" || s.needs === "plan" || s.needs === "wait_for_me") return "asks";
    if (s.needs === "halted" || s.needs === "broken" || s.needs === "checks") return "failed";
    // Its Needs you card decided its line (backend core.decisions
    // session_line, judge 8 daily 5): never calmer than the card. Not while
    // it works or is down. Asleep, the card still leads ("Ready to review ·
    // asleep", judge 9 finding 3: Needs you and the row agree).
    // Its work (workSays, wave 1.28): a card's "Landed" never stands over
    // work that is not done.
    var w = s.work || null;
    var cardLanded = s.card && s.card.state === "landed";
    if (s.card && s.card.state && !(cardLanded && w) && !s.offline && !s.moving && !BUSY[s.state]) return s.card.state;
    if (s.needs) return "review";   // ready to ship, what Verify found: work to look at
    if (s.offline) return "offline";
    if (s.moving) return "moving";
    if (s.state === "limit") return "waiting";
    if (BUSY[s.state]) return "working";
    if (s.asleep && s.checkable) return "review";
    // Merged is not done: Waits with the server's line, Failed when the live
    // check found something wrong, Landed only once the stage is done.
    if (w && (w.state !== "landed" || !s.asleep)) return w.state;
    if (s.asleep) return "asleep";
    if (s.landed) return "landed";
    if (s.checkable) return "review";
    return "idle";
  }
  // The line the session's card decided ({state, word}), from a GET
  // /api/decisions body: null without a card, or for a card that decides
  // nothing (a question says itself already). The desktop's lib/oneList
  // cardLineOf, the same rule.
  var CARD_LINE_STATES = { failed: true, review: true, landed: true };
  function cardLineOf(body, title) {
    var cards = body && body.cards;
    if (!cards || !title) return null;
    for (var i = 0; i < cards.length; i++) {
      var c = cards[i] || {}, ses = c.session || {};
      if (ses.title !== title || ses.device) continue;
      var l = c.line;
      return l && l.word && CARD_LINE_STATES[l.state] ? { state: l.state, word: String(l.word) } : null;
    }
    return null;
  }
  // A session's piece of work (wave 1.28 "really done": merged is not
  // done). THE phone's copy of the desktop's one rule, lib/workOpen
  // workSays (src/__tests__/workOpen.test.ts feeds both the same rows):
  // null when the work changes nothing on the row (no work; being built and
  // not merged); else { state: "landed" | "failed" | "waiting", line,
  // blocksLanded }.
  function workSays(inst) {
    var w = inst && inst.work;
    if (!w || !w.id || !w.stage) return null;
    var line = oneLine(w.line);
    // Merged is the work's own fact when it says (judge 10, daily 7).
    var merged = typeof w.merged === "boolean" ? w.merged : !!inst.pr_merged;
    // Done and not merged (set aside) never reads Landed: the session says
    // itself, as the server's row_status does.
    if (w.stage === "done") return merged ? { state: "landed", line: line, blocksLanded: false } : null;
    if (w.stage === "failed") return { state: "failed", line: line, blocksLanded: true };
    if (w.stage === "building" && !merged) return null;
    if (w.stage === "you" && w.merged === false && inst.ready_to_check) return null;
    return { state: "waiting", line: line, blocksLanded: true };
  }
  // At work while its work waits (checked live, a deploy): line 2 says what
  // the work waits on, not the task (the desktop's rowStatus, its
  // "working" case; judge 12 recheck 4: a live check's verify made the
  // phone's row say its task for good). "" when the row keeps its line.
  function busyLine(inst, state) {
    if (state !== "working") return "";
    var w = workSays(inst);
    return w && w.state === "waiting" && w.line ? w.line : "";
  }
  // Not done yet's groups, in order (the desktop's lib/workOpen WORK_GROUPS).
  var WORK_GROUPS = [
    { stage: "failed", title: "Something's wrong" },
    { stage: "you", title: "Waits for you" },
    { stage: "checking", title: "Checking it live" },
    { stage: "deploy", title: "Waits for the deploy" },
    { stage: "building", title: "Being built" },
  ];
  // The open items of GET /api/work-open grouped in that order, oldest
  // first in each, empty groups left out; an unknown stage is Being built.
  function groupWork(items) {
    var known = {};
    WORK_GROUPS.forEach(function (g) { known[g.stage] = true; });
    var out = [];
    WORK_GROUPS.forEach(function (g) {
      var rows = (items || []).filter(function (i) {
        if (!i || !i.id || !i.stage || i.stage === "done" || i.old === true) return false;
        return (known[i.stage] ? i.stage : "building") === g.stage;
      }).sort(function (a, b) { return (Number(a.since) || 0) - (Number(b.since) || 0); });
      if (rows.length) out.push({ stage: g.stage, title: g.title, items: rows });
    });
    return out;
  }
  // Merged work is past review (the desktop's lib/pastReview): merged, or
  // the server follows it past the merge. No "Ready to review", review
  // card or "Ready for a PR" for it, anywhere.
  function pastReview(inst) {
    if (!inst) return false;
    var w = inst.work;
    // One fact decides merged: the work's, when the row has work.
    if (w && w.id && w.stage && typeof w.merged === "boolean") return w.merged;
    if (inst.pr_merged) return true;
    if (!w || !w.id || !w.stage) return false;
    // Ready for your review waits for you too: only `merged` tells.
    if (w.stage === "you" && w.merged === false) return false;
    return w.stage !== "building";
  }
  // A row's one action (the desktop's NotDone rowPrimary): failed work is
  // sent back, a card waiting on you opens, work on its way has none.
  // An answer-only phone (core/phone_gate.py) may post only these to open
  // work; it sends work back, or checks it, through the work's card.
  var WORK_ANSWER_ONLY = ["works", "set_aside", "reopen", "keep_waiting", "open"];
  function workPrimary(i, answerOnly) {
    var acts = (i && i.actions) || [];
    // Set aside: it comes back (the desktop's rowPrimary).
    if (i && i.stage === "done" && acts.indexOf("reopen") >= 0) return { action: "reopen", label: "Reopen" };
    if (i && i.stage === "failed" && (acts.indexOf("send_back") >= 0 || acts.indexOf("wrong") >= 0))
      return answerOnly ? (i.title ? { action: "open_card", label: "Open card" } : null)
                        : { action: "send_back", label: "Send it back" };
    if (i && i.stage === "you" && i.title) return { action: "open_card", label: "Open card" };
    return null;
  }
  // The rest, in order (the desktop's rowMenu): "It works" never on work
  // that is not live yet.
  var WORK_MENU = [
    { action: "check_now", label: "Check now" },
    { action: "works", label: "It works" },
    { action: "wrong", label: "Something's wrong..." },
    { action: "note", label: "Send it back with a note..." },
    { action: "keep_waiting", label: "Keep waiting" },
    { action: "reopen", label: "Reopen" },
    { action: "set_aside", label: "Set aside" },
    { action: "open", label: "Open session" },
  ];
  function workMenu(i, answerOnly) {
    var acts = (i && i.actions) || [];
    var p = workPrimary(i, answerOnly);
    var failed = !!p && p.action === "send_back";
    return WORK_MENU.filter(function (a) {
      if (p && a.action === p.action) return false;
      if (answerOnly && WORK_ANSWER_ONLY.indexOf(a.action) < 0) return false;
      if (a.action === "note") return failed;
      if (a.action === "wrong") return !failed && acts.indexOf("wrong") >= 0;
      if (a.action === "works" && (i.stage === "deploy" || i.stage === "building")) return false;
      if (a.action === "open") return !!i.title && !(p && p.action === "open_card") && acts.indexOf("open") >= 0;
      return acts.indexOf(a.action) >= 0;
    });
  }
  // Home's one row: "Not done yet · 5", with "1 went wrong" beside it.
  // Old work (the server's `old`: not merged, closed, over a week, among
  // many) is one folded line under the groups (the desktop's oldWork), in
  // no count.
  function oldWork(items) {
    return (items || []).filter(function (i) { return i && i.id && i.stage && i.stage !== "done" && i.old === true; })
      .sort(function (a, b) { return (Number(a.since) || 0) - (Number(b.since) || 0); });
  }
  function oldLine(n) { return n + " older, not merged"; }
  // Set aside work, kept its days: the quiet fold at the end of Not done
  // yet (the server's set_aside), each with Reopen.
  function setAsideLine(n) { return "Set aside (" + n + ")"; }
  function notDoneSummary(items) {
    var open = (items || []).filter(function (i) { return i && i.id && i.stage && i.stage !== "done" && i.old !== true; });
    var wrong = open.filter(function (i) { return i.stage === "failed"; }).length;
    return { n: open.length, wrong: wrong, wrongText: wrong ? wrong + " went wrong" : "" };
  }
  function stateWord(id) { return STATE_WORD[id] || STATE_WORD.idle; }
  function stateIcon(id) { return STATE_ICON[id] || STATE_ICON.idle; }
  function iconTone(icon) { return ICON_TONE[icon] || "muted"; }

  // A route as dots, the small progress line (SPEC §7.4): one per stop,
  // done ones in --done, the one it is on in --text (--attn when it waits on
  // you, --danger when it failed), the rest hollow. [] off a route or done.
  // fl: the row's flight { id, total, cursor, state }.
  var DOTS_MAX = 8;
  function dots(fl) {
    if (!fl || !fl.id || fl.state === "done") return [];
    var total = n(fl.total);
    if (!total) return [];
    var cur = Math.min(n(fl.cursor), total - 1);
    var here = fl.state === "halted" ? "fail" : fl.state === "waiting_you" || fl.state === "paused" ? "attn" : "now";
    var out = [];
    // A long route keeps its last dots: the one it is on stays in view.
    var from = Math.max(0, Math.min(cur - DOTS_MAX + 2, total - DOTS_MAX));
    for (var i = from; i < Math.min(total, from + DOTS_MAX); i++) out.push(i < cur ? "done" : i === cur ? here : "todo");
    return out;
  }
  function onRoute(fl) { return !!(fl && fl.id && fl.state !== "done"); }

  // On a route now, by the desktop's rule (frontend PaneRouteStrip
  // onRouteNow, the server's Running by itself "On a route"): a live route,
  // or a short route — Commit, Push, Open a PR, Merge — not at its end yet.
  // The Routes pill counts these, so the phone and the desktop say the same
  // number (judge 10 daily 6: "Routes 6" there, "2 on routes" here).
  var LIVE_ROUTE = { running: 1, waiting_you: 1, paused: 1, halted: 1 };
  var LANE_NAME = { commit: "Commit", push: "Push", pr: "Open a PR", merge: "Merge" };
  function laneOf(inst) {
    var l = (inst && inst.lane) || {};
    var t = String(l.target || "").trim().toLowerCase();
    if (!LANE_NAME[t] || (l.owner && l.owner !== inst.title)) return "";
    return t;
  }
  function onRouteNow(inst) {
    if (!inst) return false;
    if (inst.flight && LIVE_ROUTE[inst.flight.state]) return true;
    return !!laneOf(inst) && !(inst.autopilot && inst.autopilot.state === "done");
  }
  // A short route's line on the On a route list: "Open a PR when the agent is done".
  function laneWords(inst) {
    var t = laneOf(inst);
    return t ? LANE_NAME[t] + " when the agent is done" : "";
  }

  // The head's three pills (SPEC §11, update 3): "5 on routes › 8 need you
  // · 7 projects · 3 wait on you", each opening its list. Projects took
  // Incoming's place (Incoming is under ⋯, with a dot while something there
  // waits). c: { routes, need, projects: { n, you } | null (no count to give
  // yet: the pill says "Projects") }. `extra` is the projects pill's second
  // part, drawn in the attention colour.
  function loop(c) {
    c = c || {};
    var routes = n(c.routes);
    // need: the server's one count, null until it has answered (no number).
    var need = c.need == null ? null : n(c.need);
    var pj = c.projects && c.projects.n != null ? c.projects : null;
    var pn = pj ? n(pj.n) : null, you = pj ? n(pj.you) : 0, sort = pj ? n(pj.sort) : 0;
    return [
      { key: "routes", n: routes, text: routes + " on routes" },
      { key: "needs", n: need, text: need == null ? "Needs you" : needWords(need), hot: need > 0 },
      // What waits on you first; else a group MindFlock offers to make a
      // project of ("1 to sort"), so the offer has something pointing to it.
      { key: "projects", n: pn, text: pn == null ? "Projects" : pn + (pn === 1 ? " project" : " projects"), extra: you ? you + " wait on you" : sort ? sort + " to sort" : "" },
    ];
  }

  // The usage figure, by the desktop pill's rule (frontend bars/items/usage
  // usageItemModel, OD-50; judge finding 3: the phone said "Claude 12%", the
  // account with the most room, while the desktop said 100%): per agent on a
  // plan window, the account most of its open sessions run on (ties: the
  // pool's order), else the one a new session starts on, and that account's
  // own reading (none: unknown, null); every account out is 100%; with no
  // pool, the agent's own reading. The agent shown is the one with the least
  // room (null last), ties to the server's order. From GET /api/usage and the
  // session rows (GET /api/instances: provider|program, profile_effective,
  // status). → { name: "Claude", pct } (pct null: no reading) or null.
  // nowSec: the clock (seconds), for accounts cooling down.
  function pctOf(m) {
    var v = m && m.percent_used;
    return v == null || typeof v !== "number" || !isFinite(v) ? null : Math.max(0, Math.round(v));
  }
  function has(v) { return typeof v === "number" && isFinite(v); }
  // Its 5-hour meter, else its week's (a weekly-only plan): the desktop's
  // fiveHourOf / weekOf / headlineOf, step for step.
  function fiveOf(w) {
    if (w.session && (has(w.session.percent_used) || has(w.session.end))) return pctOf(w.session);
    if (w.window_kind === "weekly") return null;
    if (!has(w.percent_used) && !has(w.end)) return null;
    return pctOf(w);
  }
  function weekOf(w) {
    if (w.weekly && (has(w.weekly.percent_used) || has(w.weekly.end))) return pctOf(w.weekly);
    if (w.window_kind === "weekly" && (has(w.percent_used) || has(w.end))) return pctOf(w);
    return null;
  }
  function headOf(w) {
    if (!w) return null;
    var five = fiveOf(w);
    return five != null ? five : weekOf(w);
  }
  function acctOut(a, now) {
    if (has(a.cooling_until) && a.cooling_until > now) return true;
    var h = headOf(a.reading);
    return h != null && h >= 100;
  }
  function signedOut(a) { return a.signed_in === false || a.unread === "signed_out" || a.unread === "no_token"; }
  function inUseAccount(pool, agent, rows, now) {
    var counts = {};
    (rows || []).forEach(function (r) {
      if (!r || String(r.provider || r.program || "") !== agent) return;
      if (r.status === "closed" || r.status === "deleted") return;
      var id = r.profile_effective || "default";
      counts[id] = (counts[id] || 0) + 1;
    });
    var best = null;
    (pool.accounts || []).forEach(function (a) {
      if (!a || a.left_out || !(counts[a.id] > 0)) return;
      if (!best || counts[a.id] > counts[best.id]) best = a;
    });
    if (best) return best;
    var live = (pool.accounts || []).filter(function (a) { return a && !a.left_out && !signedOut(a) && !acctOut(a, now); });
    var notKept = live.filter(function (a) { return !a.kept && a.id !== pool.reserve_id; });
    return notKept[0] || live[0] || null;
  }
  function usageTop(body, nowSec, rows) {
    var now = nowSec == null ? Date.now() / 1000 : Number(nowSec);
    var pools = (body && body.pools && typeof body.pools === "object" && !Array.isArray(body.pools)) ? body.pools : {};
    var best = null;
    ((body && body.providers) || []).forEach(function (p, order) {
      if (!p || p.mode !== "windowed") return;
      var own = headOf(p.window);
      var pool = pools[p.name] && Array.isArray(pools[p.name].accounts) && pools[p.name].accounts.length ? pools[p.name] : null;
      var accts = pool ? pool.accounts.filter(function (a) { return a && !a.left_out; }) : [];
      var out = accts.length ? accts.every(function (a) { return acctOut(a, now); }) : own != null && own >= 100;
      var use = pool ? inUseAccount(pool, p.name, rows, now) : null;
      var head = pool ? (use ? headOf(use.reading) : null) : own;
      var pct = out ? 100 : head;
      var name = String(p.label || p.name || "").replace(/ Code$/, "").replace(/ CLI$/, "");
      if (!name) return;
      var rank = pct == null ? -1 : pct;
      if (!best || rank > best.rank) best = { name: name, pct: pct, rank: rank };
    });
    return best ? { name: best.name, pct: best.pct } : null;
  }
  // The status line under the pills: "2 working · 1 queued · Claude 42% used".
  // c: { counts (fleetCounts), usage (usageTop) }; an older caller's
  // { working: n } still reads.
  function statusLine(c) {
    c = c || {};
    var counts = c.counts || { working: n(c.working), queued: 0, held: 0 };
    var bits = [fleetText(counts) || "0 working"];
    var u = usageWords(c.usage);
    if (u) bits.push(u);
    return bits.join(" \u00b7 ");
  }
  // The usage half, said as what it is: the share of the agent's plan window
  // USED ("Claude 42% used"; a bare "Claude 100%" read as a riddle), and "usage
  // unknown" with no reading (never a dash, never 0%).
  function usageWords(u) {
    if (!u || !u.name) return "";
    return u.name + (u.pct == null ? " usage unknown" : " " + n(u.pct) + "% used");
  }

  // Working, queued and held: ONE rule, the desktop bottom bar's (frontend
  // bars/items/fleet/fleetItemModel fleetCounts; judge finding 3: the phone
  // said "3 working" with a queued session among them while the desktop
  // said "2 working · 1 queued"). Over the raw /api/instances rows:
  //   queued   an automatic start waiting in the launch gate (waiting_for_memory,
  //            a row still being made included; and a gate item with no row)
  //   held     a worker its lead holds until its turn (order.state "held")
  //   working  its agent is at work (activity "working")
  //   asleep   put to sleep (shown in no count)
  // Sessions shared to you from someone else's computer (peer_share) and a
  // row still being made (pending) that does not wait in the gate are not
  // counted; your other computers' are (judge 6 daily 6: the phone said
  // "1 queued" while the desktop and the API said 3).
  function bucket(inst) {
    if (!inst || inst.peer_share) return "";
    // Another computer's session whose computer did not answer its last ask
    // (the server's device_quiet): what it does now is not known.
    if (inst.device && inst.device_quiet) return "";
    if (inst.waiting_for_memory) return "queued";
    if (inst.pending) return "";
    if (inst.order && inst.order.state === "held") return "held";
    if (inst.activity === "working") return "working";
    if (inst.sleeping) return "asleep";
    return "";
  }
  // gate: the launch gate's queue (GET /api/system/memory gate.queued), when
  // the page has it: a start with no row yet is queued too, once per title.
  function fleetCounts(insts, gate) {
    var out = { working: 0, queued: 0, held: 0, asleep: 0 };
    var seen = {};
    (insts || []).forEach(function (i) {
      var b = bucket(i);
      if (i && !i.peer_share && (b || !i.pending)) seen[i.title] = 1;
      if (b) out[b] += 1;
    });
    (gate || []).forEach(function (w) {
      var t = w && w.title ? String(w.title) : "";
      if (!t || seen[t]) return;
      seen[t] = 1;
      out.queued += 1;
    });
    return out;
  }
  // "2 working · 1 queued · 1 held", a 0 left out; null with none of them
  // (the desktop item draws nothing then).
  function fleetText(c) {
    c = c || {};
    if (!n(c.working) && !n(c.queued) && !n(c.held)) return null;
    var parts = [n(c.working) + " working"];
    if (n(c.queued)) parts.push(n(c.queued) + " queued");
    if (n(c.held)) parts.push(n(c.held) + " held");
    return parts.join(" \u00b7 ");
  }
  // A session on another computer that did not answer its last ask (the
  // server's device_quiet): its row says when it was last heard from, in the
  // desktop's words (lib/deviceHeard heardLine), never Working as if known.
  function quietRow(inst) { return !!(inst && inst.device && inst.device_quiet); }
  function agoWords(sec) {
    var s = Math.max(0, Math.floor(sec));
    if (s < 60) return s + " s";
    if (s < 3600) return Math.floor(s / 60) + " min";
    if (s < 86400) return Math.floor(s / 3600) + " h";
    return Math.floor(s / 86400) + " d";
  }
  function heardLine(inst, nowSec) {
    inst = inst || {};
    var where = String(inst.device_label || inst.device || "that computer");
    var heard = n(inst.device_heard);
    if (heard <= 0) return "Not heard from " + where + " yet";
    var now = nowSec == null ? Date.now() / 1000 : nowSec;
    return "Last heard from " + where + " " + agoWords(now - heard) + " ago";
  }

  // The 1.0 Home's group of a session, by the same rule: what needs you,
  // then the counted working, then what waits to start or to go on by itself
  // (queued, held, an account's limit, a start under way), then the rest.
  // row: { needs, state (the rail's state word), inst (the raw row) }.
  function homeGroup(row) {
    if (row && row.needs) return "needs";
    var b = bucket(row && row.inst);
    if (b === "working") return "working";
    if (b === "queued" || b === "held") return "waiting";
    if (row && (row.state === "limit" || row.state === "starting")) return "waiting";
    return "quiet";
  }

  // The Needs you block's second line, from GET /api/decisions `counts`
  // (one per band): "5 waiting · 3 stopped · 3 to check · 1 from your list".
  var GROUP_SHORT = {
    blocked: "waiting" /*w:group.waiting.short*/,
    trouble: "stopped" /*w:group.stopped.short*/,
    to_check: "to check" /*w:group.check.short*/,
    yours: "from your list" /*w:group.yours.short*/,
  };
  function groupsLine(counts) {
    counts = counts || {};
    return ["blocked", "trouble", "to_check", "yours"].filter(function (b) { return n(counts[b]) > 0; })
      .map(function (b) { return n(counts[b]) + " " + GROUP_SHORT[b]; }).join(" \u00b7 ");
  }
  // "First: docs-refresh: Rewrote the guide for you to look over". card: a
  // /api/decisions card; name(title) the session's name as the page shows it.
  function firstLine(card, name) {
    if (!card) return "";
    var t = card.session && card.session.title ? String(card.session.title) : "";
    var who = t ? (name ? name(t) : t) : String(card.subject || "");
    var head = oneLine(card.headline);
    return "First: " + (who && head ? who + ": " + head : who || head);
  }

  return {
    layoutOf: layoutOf, layoutStored: layoutStored, stateOf: stateOf, cardLineOf: cardLineOf, stateWord: stateWord, stateIcon: stateIcon,
    iconTone: iconTone, dots: dots, onRoute: onRoute, onRouteNow: onRouteNow, laneWords: laneWords, loop: loop, usageTop: usageTop, statusLine: statusLine, usageWords: usageWords,
    bucket: bucket, fleetCounts: fleetCounts, fleetText: fleetText, homeGroup: homeGroup,
    quietRow: quietRow, heardLine: heardLine, workSays: workSays, busyLine: busyLine, groupWork: groupWork, WORK_GROUPS: WORK_GROUPS, workPrimary: workPrimary, WORK_ANSWER_ONLY: WORK_ANSWER_ONLY, workMenu: workMenu, pastReview: pastReview, notDoneSummary: notDoneSummary, oldWork: oldWork, oldLine: oldLine, setAsideLine: setAsideLine,
    groupsLine: groupsLine, firstLine: firstLine, STATE_WORD: STATE_WORD, STATE_ICON: STATE_ICON,
    GROUPS: GROUPS, VIEWS: VIEWS,
    group: group, home: home, quietBreakdown: quietBreakdown, devices: devices, onDevice: onDevice, shipStep: shipStep, fresh: fresh,
    start: start, nav: nav, socketFor: socketFor, composeTo: composeTo,
    chatLines: chatLines,
    fold: fold, hidden: hidden, deviceWords: deviceWords, kidsWords: kidsWords, digest: digest,
    words: words, pair: pair, lines: lines, layout: layout, columns: columns, colWeight: colWeight,
  };
})();

if (typeof window !== "undefined") window.MindFlockFlock = MindFlockFlock;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockFlock;
