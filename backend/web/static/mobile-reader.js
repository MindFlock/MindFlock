/* MindFlock phone page — the reader's rows, from the structured transcript.
 *
 * The "Aa" reader (mobile.js READER) used to draw GET /history?pane=agent: the
 * conversation flattened to "## User / ## Claude" text, every tool call and
 * edit dropped. Where the server has GET /api/instances/<t>/conversation
 * (core/transcript_blocks.py: typed blocks with a byte offset each) the
 * reader draws these rows instead:
 *
 *   you        what you sent (a queued message says so)
 *   work       a run of tool calls, edits and the agent's notes between them,
 *              as ONE row that says what it did ("6 steps · 2 files edited")
 *              and opens to the list; an edit opens to a compact diff
 *   checklist  the agent's to-do list (TodoWrite / update_plan), as ticks
 *   answer     what the agent said; a finished turn is its question, one
 *              work row and its last answer
 *
 * The newest turn, while the agent is still on it, shows each run and note
 * as it comes. Reading is incremental: the reader keeps the blocks it has
 * and asks only for what is past `offset` (merge()).
 *
 * The seam (mobile.js readerLoad): when the endpoint is missing (an older
 * server, or this branch merged before the transcript one), or the session's
 * CLI has no decoder (provider ""), the reader falls back to the flattened
 * text exactly as before. Without this file the same happens.
 *
 * Block shapes (docs/web-api.md, "Structured transcript"):
 *   {kind: "user", offset, ts, text, queued?, truncated?}
 *   {kind: "assistant", offset, ts, text, truncated?}
 *   {kind: "tool_call", offset, ts, id, tool, summary}
 *   {kind: "tool_result", offset, ts, id, is_error, summary, chars, hunks?, path?}
 *   {kind: "edit", offset, ts, id, tool, path, hunks: [{old_start, old_lines,
 *     new_start, new_lines, lines: [" x", "-y", "+z"]}], created?, more_lines?}
 *   {kind: "todo", offset, ts, id, items: [{text, status}]}
 *   {kind: "image", offset, ts, media_type, bytes}
 *
 * Pure half: merge(), rows(), workSummary(), and the markdown tables'
 * splitRow() / tableAt() / parseTable() (node runs them,
 * tests/unit/test_mobile_reader_js.py, test_mobile_reader_table.py). DOM
 * half: render(), renderTable(). */
var MindFlockReader = (function () {
  "use strict";

  var MAX_DIFF_LINES = 40;      // per edit, in the reader; the rest is counted
  var MAX_BLOCKS = 20000;       // blocks kept in memory; the oldest go first

  // --- the conversation, kept and grown ----------------------------------
  function start() { return { cid: "", offset: 0, blocks: [], provider: null }; }

  // Fold one /conversation answer into the kept state. A changed
  // conversation (or reset) starts over; otherwise new blocks append (a
  // block already held, by offset+kind+id, is not added twice).
  function merge(state, resp) {
    state = state || start();
    if (!resp || !Array.isArray(resp.blocks)) return state;
    var fresh = resp.reset || (resp.conversation_id || "") !== state.cid;
    var blocks = fresh ? [] : state.blocks.slice();
    var seen = {};
    if (!fresh) {
      for (var i = Math.max(0, blocks.length - 200); i < blocks.length; i++) seen[keyOf(blocks[i])] = true;
    }
    resp.blocks.forEach(function (b) {
      if (!b || typeof b !== "object") return;
      var k = keyOf(b);
      if (seen[k]) return;
      seen[k] = true;
      blocks.push(b);
    });
    if (blocks.length > MAX_BLOCKS) blocks = blocks.slice(blocks.length - MAX_BLOCKS);
    return {
      cid: resp.conversation_id || "",
      offset: Number(resp.offset) || 0,
      blocks: blocks,
      provider: resp.provider || "",
      more: !!resp.more,
    };
  }
  function keyOf(b) { return [b.offset, b.kind, b.id || "", (b.text || "").length].join(":"); }

  // --- rows ------------------------------------------------------------------
  // blocks → turns: each starts at a user block (a reply before any is turn 0).
  function turns(blocks) {
    var out = [], cur = null;
    (blocks || []).forEach(function (b) {
      if (b.kind === "user") { cur = { user: b, body: [], pictures: 0 }; out.push(cur); return; }
      if (!cur) { cur = { user: null, body: [], pictures: 0 }; out.push(cur); }
      // A picture right after your message (nothing else yet) is one you
      // pasted with it: it goes on your row, not into the agent's work.
      if (b.kind === "image" && cur.user && !cur.body.length) { cur.pictures++; return; }
      cur.body.push(b);
    });
    return out;
  }

  // One work item per tool call (its result folded in), edit, note, image.
  function workItems(body) {
    var items = [], byId = {};
    body.forEach(function (b) {
      if (b.kind === "tool_call") {
        var it = { type: "call", tool: b.tool || "tool", summary: b.summary || "", id: b.id || "", offset: b.offset };
        items.push(it);
        if (b.id) byId[b.id] = it;
      } else if (b.kind === "tool_result") {
        var call = b.id && byId[b.id];
        if (call) { call.result = b.summary || ""; call.error = !!b.is_error; if (b.hunks && b.hunks.length) { call.hunks = b.hunks; call.path = b.path || ""; } }
        else items.push({ type: "call", tool: "result", summary: b.summary || "", result: "", error: !!b.is_error, offset: b.offset });
      } else if (b.kind === "edit") {
        // An edit block and its tool_call share an id: the edit replaces it.
        var same = b.id && byId[b.id];
        var ed = { type: "edit", tool: b.tool || "Edit", path: b.path || "", hunks: b.hunks || [], created: !!b.created,
                   more: Number(b.more_lines) || 0, offset: b.offset };
        if (same) { items[items.indexOf(same)] = ed; byId[b.id] = ed; }
        else { items.push(ed); if (b.id) byId[b.id] = ed; }
      } else if (b.kind === "assistant") {
        items.push({ type: "note", text: b.text || "", offset: b.offset });
      } else if (b.kind === "image") {
        items.push({ type: "image", media: b.media_type || "", offset: b.offset });
      }
    });
    return items;
  }

  // "6 steps · 2 files edited · 1 failed"
  function workSummary(items) {
    var steps = 0, files = {}, failed = 0;
    items.forEach(function (it) {
      if (it.type === "note") return;
      steps++;
      if (it.type === "edit" && it.path) files[it.path] = true;
      else if (it.type === "edit") files["?" + it.offset] = true;
      if (it.error) failed++;
    });
    var nf = Object.keys(files).length;
    var parts = [steps + (steps === 1 ? " step" : " steps")];
    if (nf) parts.push(nf + (nf === 1 ? " file edited" : " files edited"));
    if (failed) parts.push(failed + " failed");
    return parts.join(" · ");
  }

  function lastTodo(body) {
    for (var i = body.length - 1; i >= 0; i--) if (body[i].kind === "todo") return body[i];
    return null;
  }

  // The reader's rows. live: the agent is still on the newest turn.
  // Each row: {type: "you"|"work"|"checklist"|"answer", key, …}.
  function rows(blocks, live) {
    var all = turns(blocks), out = [];
    all.forEach(function (t, ti) {
      var newest = ti === all.length - 1;
      if (t.user) out.push({ type: "you", key: "u" + t.user.offset, text: t.user.text || "", queued: !!t.user.queued,
                             pictures: t.pictures || 0, turn: ti });
      var body = t.body.filter(function (b) { return b.kind !== "todo"; });
      var todo = lastTodo(t.body);
      if (newest && live) {
        // Still working: each run of work and each thing said, in order.
        var run = [];
        var flush = function () {
          if (!run.length) return;
          var items = workItems(run);
          out.push({ type: "work", key: "w" + run[0].offset, items: items, summary: workSummary(items), live: true, turn: ti });
          run = [];
        };
        body.forEach(function (b) {
          if (b.kind === "assistant") { flush(); out.push({ type: "answer", key: "a" + b.offset, text: b.text || "", turn: ti }); }
          else run.push(b);
        });
        flush();
        if (todo) out.push({ type: "checklist", key: "t" + todo.offset, items: todo.items || [], turn: ti });
        return;
      }
      // Finished: the work (and the notes between steps) as one row, then
      // the checklist as it ended, then the last thing said.
      var lastSaid = -1;
      for (var i = body.length - 1; i >= 0; i--) if (body[i].kind === "assistant") { lastSaid = i; break; }
      var work = lastSaid < 0 ? body : body.slice(0, lastSaid).concat(body.slice(lastSaid + 1));
      var items = workItems(work);
      if (items.some(function (it) { return it.type !== "note"; }))
        out.push({ type: "work", key: "w" + work[0].offset, items: items, summary: workSummary(items), turn: ti });
      else if (items.length) items.forEach(function (it) { out.push({ type: "answer", key: "a" + it.offset, text: it.text, turn: ti }); });
      if (todo) out.push({ type: "checklist", key: "t" + todo.offset, items: todo.items || [], turn: ti });
      if (lastSaid >= 0) out.push({ type: "answer", key: "a" + body[lastSaid].offset, text: body[lastSaid].text || "", turn: ti });
    });
    return out;
  }

  // The diff lines an edit shows: capped, with what was left out counted.
  function diffLines(hunks, max) {
    max = max || MAX_DIFF_LINES;
    var lines = [], dropped = 0;
    (hunks || []).forEach(function (h, i) {
      if (i > 0) { if (lines.length < max) lines.push("@@"); }
      (h.lines || []).forEach(function (l) {
        if (lines.length < max) lines.push(String(l));
        else dropped++;
      });
    });
    return { lines: lines, dropped: dropped };
  }
  function diffCounts(hunks) {
    var add = 0, del = 0;
    (hunks || []).forEach(function (h) {
      (h.lines || []).forEach(function (l) {
        if (l[0] === "+") add++;
        else if (l[0] === "-") del++;
      });
    });
    return { add: add, del: del };
  }

  // --- tables (GitHub-style pipe tables in what the agent said) -------------
  // An agent's markdown table:
  //
  //   | File | Lines |          header row
  //   |:-----|------:|          the alignment row: :--- left, :---: center, ---: right
  //   | `a|b` | 12 |           body rows
  //
  // tableAt(lines, i) → the index just past the table that starts at line i,
  // or -1 when none does; parseTable(lines) → {head, align, rows} or null when
  // the lines are not a table a person could read as one. A null keeps the
  // block as monospace text (mobile.js readerMarkdown), exactly as before.
  var TABLE_SEP_CELL = /^\s*:?-+:?\s*$/;
  var MAX_TABLE_COLS = 40;

  // One row's cells. The outer pipes are optional; `\|` is a pipe inside a
  // cell, and so is any pipe inside a `code` span (a command, a regex).
  function splitRow(line) {
    var s = String(line).trim();
    if (s.charAt(0) === "|") s = s.slice(1);
    if (s.length && s.charAt(s.length - 1) === "|" && s.charAt(s.length - 2) !== "\\") s = s.slice(0, -1);
    var cells = [], cur = "", i = 0;
    while (i < s.length) {
      var c = s.charAt(i);
      if (c === "\\" && s.charAt(i + 1) === "|") { cur += "|"; i += 2; continue; }
      if (c === "`") {
        var run = 1;
        while (s.charAt(i + run) === "`") run++;
        var fence = s.substr(i, run);
        var close = s.indexOf(fence, i + run);
        // Only a span that closes inside this row keeps its pipes; a stray
        // backtick is just a character.
        if (close > 0 && s.charAt(close + run) !== "`") {
          cur += s.slice(i, close + run).replace(/\\\|/g, "|");
          i = close + run;
          continue;
        }
        cur += fence;
        i += run;
        continue;
      }
      if (c === "|") { cells.push(cur.trim()); cur = ""; i++; continue; }
      cur += c;
      i++;
    }
    cells.push(cur.trim());
    return cells;
  }
  function isSepRow(line) {
    var s = String(line || "");
    if (s.indexOf("|") < 0 || s.indexOf("-") < 0) return false;
    var cells = splitRow(s);
    return cells.length > 0 && cells.every(function (c) { return TABLE_SEP_CELL.test(c); });
  }
  function alignOf(cell) {
    var c = cell.trim(), l = c.charAt(0) === ":", r = c.charAt(c.length - 1) === ":";
    return l && r ? "center" : r ? "right" : l ? "left" : "";
  }
  function tableAt(lines, i) {
    var head = lines[i];
    if (head == null || head.indexOf("|") < 0 || !head.trim() || isSepRow(head)) return -1;
    if (/^\s*(```|~~~)/.test(head)) return -1;
    if (!isSepRow(lines[i + 1])) return -1;
    var end = i + 2;
    while (end < lines.length && lines[end].trim() && lines[end].indexOf("|") >= 0 && !/^\s*(```|~~~)/.test(lines[end])) end++;
    return end;
  }
  function parseTable(lines) {
    if (!lines || lines.length < 2 || !isSepRow(lines[1])) return null;
    var head = splitRow(lines[0]);
    var sep = splitRow(lines[1]);
    // The header and the alignment row must agree (GitHub's own rule), and
    // a table wider than any screen could scroll is not one.
    if (head.length !== sep.length || head.length > MAX_TABLE_COLS) return null;
    if (head.length === 1 && !/^\s*\|/.test(lines[0])) return null;
    var rows = [];
    for (var r = 2; r < lines.length; r++) {
      var cells = splitRow(lines[r]);
      // A row with MORE cells than the header would lose words: ragged
      // beyond repair, so the block stays as text. A short row is padded.
      if (cells.length > head.length) return null;
      while (cells.length < head.length) cells.push("");
      rows.push(cells);
    }
    return { head: head, align: sep.map(alignOf), rows: rows };
  }

  // ======================= DOM ===============================================
  // renderTable(box, table, inline): a parsed table as a <table> that scrolls
  // sideways in its own box. `inline(el, text)` fills a cell (mobile.js
  // readerInline: `code` and **bold**, built as DOM — never innerHTML).
  function renderTable(box, t, inline) {
    var wrap = document.createElement("div");
    wrap.className = "rd-table-wrap";
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", "Table");
    wrap.tabIndex = 0;   // a keyboard can scroll it sideways
    var table = document.createElement("table");
    table.className = "rd-table";
    // Each cell's words sit in a box with a reading width: the column is as
    // wide as its longest line up to that width (the table scrolls), and a
    // long cell wraps inside it instead of squeezing every other column.
    var fill = function (cell, text, a) {
      if (a) cell.style.textAlign = a;
      var c = document.createElement("div");
      c.className = "rd-cell";
      if (inline) inline(c, text); else c.textContent = text;
      cell.appendChild(c);
    };
    var thead = document.createElement("thead"), hr = document.createElement("tr");
    t.head.forEach(function (h, i) {
      var th = document.createElement("th");
      th.setAttribute("scope", "col");
      fill(th, h, t.align[i]);
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = document.createElement("tbody");
    t.rows.forEach(function (row) {
      var tr = document.createElement("tr");
      row.forEach(function (c, i) {
        var td = document.createElement("td");
        fill(td, c, t.align[i]);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    box.appendChild(wrap);
    return wrap;
  }

  // render(frag, rows, deps) appends the rows' elements to frag.
  // deps: {markdown(box, text), open: {key: true} (the work rows a reader
  // opened, kept across refreshes), you: "You", agent: "Claude"}
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function baseName(p) { return String(p || "").split(/[\\/]/).pop() || String(p || ""); }

  function renderDiff(box, hunks, more) {
    var d = diffLines(hunks);
    var pre = el("pre", "rd-diff");
    d.lines.forEach(function (l) {
      var cls = l === "@@" ? "rd-dh" : l[0] === "+" ? "rd-da" : l[0] === "-" ? "rd-dd" : "rd-dc";
      var line = el("span", cls, l === "@@" ? "⋯" : l);
      pre.appendChild(line);
      pre.appendChild(document.createTextNode("\n"));
    });
    box.appendChild(pre);
    var left = d.dropped + (more || 0);
    if (left) box.appendChild(el("div", "rd-dmore", left + (left === 1 ? " more line" : " more lines") + " in the Diff tab"));
  }

  function renderItem(list, it, deps) {
    var li = el("li", "rd-step rd-step-" + it.type + (it.error ? " rd-err" : ""));
    if (it.type === "note") {
      var nb = el("div", "rd-note-text");
      deps.markdown(nb, it.text);
      li.appendChild(nb);
    } else if (it.type === "image") {
      li.appendChild(el("span", "rd-tool", "Picture"));
      li.appendChild(el("span", "rd-sum", it.media));
    } else if (it.type === "edit") {
      var c = diffCounts(it.hunks);
      var det = el("details", "rd-edit");
      var sum = el("summary");
      sum.appendChild(el("span", "rd-tool", it.created ? "Created" : "Edited"));
      sum.appendChild(el("span", "rd-path", baseName(it.path)));
      sum.appendChild(el("span", "rd-count", "+" + c.add + " −" + c.del));
      det.appendChild(sum);
      if (it.path && baseName(it.path) !== it.path) det.appendChild(el("div", "rd-fullpath", it.path));
      renderDiff(det, it.hunks, it.more);
      li.appendChild(det);
    } else {
      li.appendChild(el("span", "rd-tool", it.tool));
      if (it.summary) li.appendChild(el("span", "rd-sum", it.summary));
      if (it.error) li.appendChild(el("div", "rd-res", "Failed: " + (it.result || "")));
      if (it.hunks && it.hunks.length) renderDiff(li, it.hunks, 0);
    }
    list.appendChild(li);
  }

  function render(frag, rs, deps) {
    deps = deps || {};
    var open = deps.open || {};
    rs.forEach(function (r) {
      if (r.type === "you" || r.type === "answer") {
        var mine = r.type === "you";
        var sec = el("section", "rd-turn " + (mine ? "rd-user" : "rd-agent"));
        var who = mine ? (deps.you || "You") + (r.queued ? " · queued" : "") +
          (r.pictures ? " · " + r.pictures + (r.pictures === 1 ? " picture" : " pictures") : "") : (deps.agent || "Agent");
        sec.appendChild(el("div", "rd-who", who));
        var body = el("div", "rd-text");
        deps.markdown(body, r.text);
        sec.appendChild(body);
        frag.appendChild(sec);
        return;
      }
      if (r.type === "checklist") {
        var box = el("section", "rd-check");
        var done = r.items.filter(function (i) { return i.status === "completed"; }).length;
        box.appendChild(el("div", "rd-who", "Checklist · " + done + " of " + r.items.length + " done"));
        var ul = el("ul", "rd-check-list");
        r.items.forEach(function (i) {
          var st = i.status === "completed" ? "done" : i.status === "in_progress" ? "now" : "todo";
          var li = el("li", "rd-ci rd-ci-" + st);
          var mark = el("span", "rd-ci-mark", st === "done" ? "✓" : st === "now" ? "▸" : "");
          mark.setAttribute("aria-hidden", "true");
          li.appendChild(mark);
          li.appendChild(el("span", "rd-ci-text", i.text || ""));
          li.setAttribute("aria-label", (st === "done" ? "Done: " : st === "now" ? "Doing: " : "To do: ") + (i.text || ""));
          ul.appendChild(li);
        });
        box.appendChild(ul);
        frag.appendChild(box);
        return;
      }
      // work
      var det = el("details", "rd-work" + (r.live ? " rd-live" : ""));
      det.dataset.key = r.key;
      if (open[r.key]) det.open = true;
      var s = el("summary", "rd-work-sum");
      s.appendChild(el("span", "rd-work-what", r.live ? "Working: " + r.summary : r.summary));
      var tools = [];
      r.items.forEach(function (it) {
        var w = it.type === "edit" ? baseName(it.path) : it.type === "call" ? it.tool : "";
        if (w && tools.indexOf(w) < 0 && tools.length < 4) tools.push(w);
      });
      if (tools.length) s.appendChild(el("span", "rd-work-tools", tools.join(", ")));
      det.appendChild(s);
      det.addEventListener("toggle", function () {
        if (det.open) open[r.key] = true; else delete open[r.key];
      });
      var list = el("ol", "rd-steps");
      r.items.forEach(function (it) { renderItem(list, it, deps); });
      det.appendChild(list);
      frag.appendChild(det);
    });
  }

  // ---- Where the reader opens again (switching sessions) ----
  // The Chat tab's reader is closed and opened again on every switch, and it
  // used to open at the newest line every time: reading higher up in one
  // session, switching away and back, threw your place away. Now a session
  // you left scrolled up opens where you left it (the same window of rows,
  // `from` / `back`, and the same scroll offset into it — rows only ever
  // arrive below, so that offset still points at the same row); one you left
  // at the bottom opens at the newest line, following it as before. Pure:
  // `places` is the caller's plain object, keyed by placeKey().
  var PLACES_MAX = 40;
  function placeKey(title, pane) { return (pane || "agent") + "\u0000" + (title || ""); }
  function keepPlace(places, key, p) {
    delete places[key];   // re-added last: the newest place is kept longest
    if (!p || p.atBottom || !(p.top > 0)) return places;
    places[key] = { from: p.from, back: p.back || 0, top: p.top };
    var keys = Object.keys(places);
    for (var i = 0; i < keys.length - PLACES_MAX; i++) delete places[keys[i]];
    return places;
  }
  function openPlace(places, key) {
    var p = places && places[key];
    return p ? { from: p.from, back: p.back, top: p.top } : null;
  }

  return {
    start: start, merge: merge, turns: turns, rows: rows, workItems: workItems,
    workSummary: workSummary, diffLines: diffLines, diffCounts: diffCounts,
    splitRow: splitRow, tableAt: tableAt, parseTable: parseTable,
    render: render, renderTable: renderTable,
    placeKey: placeKey, keepPlace: keepPlace, openPlace: openPlace,
  };
})();

if (typeof window !== "undefined") window.MindFlockReader = MindFlockReader;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockReader;
