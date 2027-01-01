/* MindFlock phone page — your computers, and Move to (T-154, SPEC §11 and
 * §13.1, §13.1.1).
 *
 *   The chip     with more than one computer the Home's head carries
 *                "work-laptop ▾" (an amber dot while this computer runs
 *                short). It opens Your computers.
 *   Your computers  each one in words: "fine", "memory tight", "CPU busy",
 *                "not connected"; free memory, free disk space ("Disk 35 GB
 *                free", amber when low, red when almost full) and whether it
 *                takes sessions.
 *                A row opens that computer's page.
 *   One computer's page  This computer's says the desktop's This computer
 *                lead sentence ("All fine. Nothing to do." / "Memory is
 *                tight. MindFlock put 2 idle sessions to sleep. Next, …"),
 *                with Don't move it when the ladder offers a move; another
 *                computer's says how it reads.
 *   Move to      the session's ⋯ sheet: the same list as the desktop's Move
 *                to ›, the same greyed reasons, the same note about a dev
 *                server, and Bring back for a session that was moved. One tap
 *                on a computer moves it: the server keeps the move until the
 *                session's next pause, as for the desktop (POST
 *                /api/instances/<title>/move-to {device}; backend
 *                core/move_wait, T-188), so it goes with this page closed.
 *                The row's line 2 is the row's own (`move.wait`): "To
 *                mac-mini at its next pause", then "Moving to mac-mini…";
 *                Cancel is in the sheet while the server offers it. Never
 *                move this one is the sheet's last row; a pinned session's
 *                sheet says "Stays on this computer". After a Move to for
 *                several (the selection bar) the selection clears.
 *
 * In the iPhone app (mobile-bridge.js, cap "computers") Your computers also
 * offers the app's own Computers sheet (switch, add, sign out) and its
 * scanner to connect this iPhone to another computer. An answer-only phone
 * reads none of this (core/phone_gate.py refuses /api/devices and the moves):
 * it gets no chip from here, and no Move to; in the app its chip opens the
 * app's Computers sheet, which asks nothing of the server.
 *
 * mobile.js mounts it (hooks below). Names of computers, sessions and agents
 * go in as text only (textContent, attributes), never as markup. */
var MindFlockComputers = (function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var DEVICES_MS = 30000;   // the computers and this one's memory, at most this often
  var PENDING_MS = 15000;   // a move just asked for shows until the row carries it
  var CALM_LEAD = "All fine. Nothing to do.";
  var STAYS_HERE = "Stays on this computer \u00b7 you pinned it";
  var NEVER_MOVE = "Never move this one";
  // Its line while off: what the pin does, in a person's words (not "the
  // ladder", the server's name for the steps that free memory).
  var NEVER_MOVE_OFF = "Keeps it on this computer, even when memory runs low";

  // ---- pure rules (tests/unit/test_mobile_computers.py runs these in node) --
  function str(v) { return v == null ? "" : String(v); }
  function num(v) { return typeof v === "number" && isFinite(v) ? v : null; }
  function gb1(mb) { return (Math.max(0, mb) / 1024).toFixed(1); }
  // The desktop's one size rule (lib/sessionMemory fmtMb): "215 MB" under
  // 1 GB, "1.4 GB" under 10 GB, "35 GB", "1.8 TB" from 1000 GB.
  function fmtMb(mb) {
    var n = Math.max(0, Number(mb) || 0);
    if (n < 1000) return Math.round(n) + " MB";
    var gb = n / 1024;
    if (gb < 10) return gb.toFixed(1).replace(/\.0$/, "") + " GB";
    if (gb < 999.5) return Math.round(gb) + " GB";
    var tb = gb / 1024;
    return (tb < 10 ? tb.toFixed(1).replace(/\.0$/, "") : String(Math.round(tb))) + " TB";
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function andList(names) {
    return names.length <= 1 ? (names[0] || "") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }

  // GET /api/devices: one of your computers (not this one).
  function isLinked(d) { return !!(d && (d.member || d.same_fleet || d.has_token || d.connected)); }
  function linked(resp) {
    var self = resp && resp.self ? str(resp.self.device) : "";
    return ((resp && resp.devices) || []).filter(function (d) { return isLinked(d) && str(d.device) !== self; });
  }
  // A computer's name as the desktop says it (lib/hostName shortHost):
  // without a Mac's ".local", so one computer has one name on the phone too.
  function shortHost(name) {
    return str(name).replace(/\.local$/i, "");
  }
  function selfName(resp) {
    var s = resp && resp.self;
    return shortHost(str(s && (s.host || s.device)).trim()) || "This computer";
  }
  // A device's name as the desktop says it (lib/devices deviceLabel).
  function deviceLabel(d, all, selfHost) {
    var host = str(d.host);
    if (!host) return str(d.device);
    var clash = host === selfHost || all.filter(function (o) { return str(o.host) === host; }).length > 1;
    return clash ? str(d.device) : host;
  }

  // The server's levels that mean short (core/memory_guard, placement): keys,
  // not words shown to anyone.
  var MEM_SHORT = { low: 1, critical: 1 }, CPU_SHORT = { busy: 1, overloaded: 1 };
  // A computer's report in words (thisComputerModel reportWord).
  function reportWord(r) {
    if (!r) return "not reporting";
    var h = r.headroom || {};
    var mem = h.memory && h.memory.level, cpu = h.cpu && h.cpu.level;
    if (MEM_SHORT[mem] === 1) return "memory tight";
    if (CPU_SHORT[cpu] === 1) return "CPU busy";
    return "fine";
  }

  // A report's free disk space (headroom.disk, core/disk_space.py), as the
  // desktop's Devices popover says it (bars/items/disk diskDeviceWords):
  // { text: "Disk 35 GB free", tone: "" | "warn" | "crit", free, total }, or
  // null when it has no number (an older MindFlock, a disk not read).
  var DISK_WORD = { low: "low", critical: "almost full" };
  function diskOf(r) {
    var d = r && r.headroom && r.headroom.disk;
    var free = num(d && d.free_mb);
    if (free == null || free < 0) return null;
    var total = num(d.total_mb);
    var word = DISK_WORD[d.level] || "";
    return {
      text: "Disk " + fmtMb(free) + " free" + (word ? ", " + word : ""),
      tone: d.level === "critical" ? "crit" : d.level === "low" ? "warn" : "",
      free: free,
      total: total != null && total >= free ? total : null,
    };
  }

  // Your other computers (thisComputerModel otherComputers): from GET
  // /api/placement/devices (peers' reports), /api/placement/takes (the
  // person's switches) and /api/devices (which are yours). Connected first,
  // then by name.
  function others(placement, targets, devices) {
    var peers = {};
    ((placement && placement.peers) || []).forEach(function (p) { if (p && p.device) peers[p.device] = p; });
    var all = devices ? linked(devices) : null;
    var keys = all ? all.map(function (d) { return str(d.device); }) : Object.keys(peers);
    var selfHost = devices && devices.self ? str(devices.self.host) : "";
    var out = keys.map(function (key) {
      var p = peers[key] || null;
      var d = all ? all.filter(function (x) { return str(x.device) === key; })[0] : null;
      var fresh = p && p.ok && !p.stale && p.report ? p.report : null;
      var avail = num(fresh && fresh.headroom && fresh.headroom.memory && fresh.headroom.memory.available_mb);
      var connected = d ? !!d.connected : !!(p && p.ok && !p.stale && !p.offline_since);
      var t = targets && targets[key];
      var name = shortHost(str(fresh && fresh.label).trim() || str(p && p.report && p.report.label).trim() ||
        (d && all ? deviceLabel(d, all, selfHost) : "") || str(p && p.host) || key);
      return {
        key: key,
        name: name,
        connected: connected,
        word: !connected ? "not connected" : reportWord(fresh),
        free: avail != null ? gb1(avail) + " GB free" : "",
        disk: connected ? diskOf(fresh) : null,
        takes: targets ? !!(t && t.takes) : !!(fresh && fresh.seat && fresh.seat.here),
        alwaysOn: !!(t && t.always_on),
        report: fresh,
      };
    });
    out.sort(function (a, b) { return Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name); });
    return out;
  }
  // "fine · 9.8 GB free · Disk 35 GB free · takes sessions", as parts: the
  // disk's part carries its tone (amber low, red almost full).
  function otherLineParts(c) {
    var d = c.connected && c.disk ? c.disk : null;
    return [
      { text: c.word, tone: "" },
      { text: c.connected ? c.free : "", tone: "" },
      { text: d ? d.text : "", tone: d ? d.tone : "" },
      { text: c.connected && c.takes ? "takes sessions" : "", tone: "" },
    ].filter(function (p) { return !!p.text; });
  }
  function otherLine(c) {
    return otherLineParts(c).map(function (p) { return p.text; }).join(" \u00b7 ");
  }
  // This computer's line in the list: "fine · Disk 212 GB free".
  function thisLineParts(reading, selfReport) {
    var d = diskOf(selfReport);
    var out = [{ text: thisWord(reading), tone: "" }];
    if (d) out.push({ text: d.text, tone: d.tone });
    return out;
  }

  // This computer short of memory or CPU (GET /api/system/memory), or null.
  function shortNow(reading) {
    if (!reading) return null;
    if (MEM_SHORT[reading.level] === 1) return "memory";
    if (CPU_SHORT[reading.cpu && reading.cpu.level] === 1) return "cpu";
    return null;
  }
  function thisWord(reading) {
    var s = shortNow(reading);
    return s === "memory" ? "memory tight" : s === "cpu" ? "CPU busy" : "fine";
  }

  // The meters: "Memory 22.4 of 25.4 GB", "CPU 34%"; only the short one hot.
  // With this computer's report, a third: "Disk 35 GB free of 228 GB", hot
  // when low, red ("crit") when almost full.
  var MIB = 1024 * 1024;
  function meters(reading, selfReport) {
    var short = shortNow(reading);
    var total = num(reading && reading.total), avail = num(reading && reading.available);
    var totalMb = total && total > 0 ? Math.floor(total / MIB) : null;
    var usedMb = totalMb != null && avail != null ? Math.max(0, totalMb - Math.floor(avail / MIB)) : null;
    var util = num(reading && reading.cpu && reading.cpu.util);
    var lvl = reading && reading.cpu && reading.cpu.level;
    var pct = util != null ? Math.round(Math.max(0, Math.min(100, util))) : null;
    return [
      { label: "Memory", pct: totalMb && usedMb != null ? Math.round(usedMb / totalMb * 100) : null,
        text: totalMb && usedMb != null ? gb1(usedMb) + " of " + gb1(totalMb) + " GB" : "not measured", hot: short === "memory" },
      { label: "CPU", pct: pct,
        text: pct != null ? pct + "%" : CPU_SHORT[lvl] === 1 ? "busy" : lvl === "ok" ? "fine" : "not measured", hot: short === "cpu" },
    ].concat(diskMeter(selfReport));
  }
  function diskMeter(selfReport) {
    var d = diskOf(selfReport);
    if (!d) return [];
    var word = d.tone === "crit" ? "almost full: " : d.tone === "warn" ? "low: " : "";
    return [{
      label: "Disk",
      pct: d.total ? Math.max(0, Math.min(100, Math.round((d.total - d.free) / d.total * 100))) : null,
      text: word + fmtMb(d.free) + " free" + (d.total ? " of " + fmtMb(d.total) : ""),
      hot: d.tone !== "",
      tone: d.tone,
    }];
  }

  // The This computer lead (thisComputerModel leadOf). input: { reading,
  // episode (GET /api/memory/capacity shield.episode), here: [{title,
  // sleptForMemory}], moves, proposals, names: {device: name} }.
  function nextMove(input) {
    var here = {};
    (input.here || []).forEach(function (s) { here[s.title] = true; });
    var names = input.names || {};
    var moving = (input.moves || []).filter(function (m) { return m && m.state === "running" && m.title && here[m.title]; })[0];
    if (moving) return { kind: "moving", title: str(moving.title), to: names[moving.device] || str(moving.device) || "another computer", id: str(moving.id) };
    var props = (input.proposals || []).slice().sort(function (a, b) { return (num(b.at) || 0) - (num(a.at) || 0); });
    var prop = props.filter(function (p) { return p && p.title && here[p.title]; })[0];
    if (prop) return { kind: "proposal", title: str(prop.title), to: str(prop.label) || names[prop.device] || str(prop.device) || "another computer", id: str(prop.id) };
    return null;
  }
  function sleptForMemory(input) {
    var out = [];
    var ep = input.episode && input.episode.open;
    ((ep && ep.slept) || []).forEach(function (t) { if (t && out.indexOf(t) < 0) out.push(t); });
    (input.here || []).forEach(function (s) { if (s.sleptForMemory && out.indexOf(s.title) < 0) out.push(s.title); });
    return out;
  }
  function leadOf(input) {
    var short = shortNow(input.reading);
    if (!short) return { text: CALM_LEAD, keep: null };
    var what;
    if (short === "memory") {
      var n = sleptForMemory(input).length;
      what = "Memory is tight." + (n ? " MindFlock put " + plural(n, "idle session", "idle sessions") + " to sleep." : "");
    } else {
      var q = ((input.reading.gate && input.reading.gate.queued) || []).length;
      what = "CPU is busy." + (q ? " New starts wait (" + q + " queued)." : "");
    }
    var next = nextMove(input);
    if (!next) return { text: what, keep: null };
    var name = typeof input.name === "function" ? input.name(next.title) || next.title : next.title;
    if (next.kind === "moving") return { text: what + " Next, " + name + " moves to " + next.to + " at its next pause.", keep: null };
    return { text: what + " Next, " + name + " can move to " + next.to + ".", keep: next };
  }
  // Another computer's page says how it reads, in one sentence.
  function otherLead(c) {
    if (!c.connected) return c.name + " is not connected.";
    if (c.word === "not reporting") return c.name + " is connected but has not said how it is.";
    if (c.word === "memory tight") return "Memory is tight on " + c.name + ".";
    if (c.word === "CPU busy") return "CPU is busy on " + c.name + ".";
    return CALM_LEAD;
  }

  // Why a computer cannot take a session (placement hardReason): {why, note}.
  function agentWord(name) {
    var n = str(name).trim();
    var M = { claude: "Claude Code", codex: "Codex", gemini: "Gemini", aider: "Aider", opencode: "OpenCode", goose: "Goose", copilot: "Copilot", cline: "Cline" };
    return M[n.toLowerCase()] || n;
  }
  function hardReason(excluded) {
    var e = str(excluded).trim();
    var m;
    if (!e) return { why: "", note: "" };
    if ((m = /^has no checkout of (.+)$/.exec(e))) return { why: "", note: m[1] + " isn't there yet \u00b7 it is copied over first" };
    if (e === "takes no automatic placements") return { why: "", note: "" };
    if (e === "is offline or not answering") return { why: "not connected", note: "" };
    if ((m = /^(.+) is not signed in there$/.exec(e))) return { why: agentWord(m[1]) + " isn't signed in there", note: "" };
    if ((m = /^(.+) is not installed there$/.exec(e))) return { why: agentWord(m[1]) + " isn't installed there", note: "" };
    if (e === "runs an older MindFlock") return { why: e, note: "" };
    if (e === "is not one of your linked computers" || e === "is not one of your linked devices") return { why: "not one of your computers", note: "" };
    if ((m = /^can't take it: (.+)$/.exec(e))) return { why: m[1], note: "" };
    return { why: e.replace(/^is /, ""), note: "" };
  }

  // The computers one session could move to (MoveToMenu moveTargets):
  // decision is POST /api/placement/decide's answer for it (or null).
  function targetsFor(computers, decision, on) {
    var cands = {};
    ((decision && decision.candidates) || []).forEach(function (c) { if (c && c.device) cands[c.device] = c; });
    return (computers || []).filter(function (c) { return c.key !== on; }).map(function (c) {
      var cand = cands[c.key] || null;
      var rule = cand ? hardReason(cand.excluded) : { why: "", note: "" };
      var power = c.report && c.report.power;
      var why = !c.connected ? "not connected" : rule.why ? rule.why : power && power.on_battery ? "on battery"
        : c.report && c.report.headroom && c.report.headroom.room_for === 0 ? "no room" : "";
      var always = c.alwaysOn || !!(cand && cand.always_on);
      return {
        key: c.key, name: c.name, why: why,
        room: c.connected ? [c.free, always ? "always on" : ""].filter(Boolean).join(" \u00b7 ") : "",
        note: why ? "" : rule.note,
      };
    });
  }
  // What does not travel, said before the tap (MoveToMenu staysHereNote).
  function staysHereNote(inst) {
    var ports = ((inst && inst.listening) || []).map(function (l) { return l && l.port; })
      .filter(function (p) { return typeof p === "number" && isFinite(p); }).slice(0, 2);
    if (!ports.length) return "";
    return "Its dev server on " + ports.map(function (p) { return ":" + p; }).join(" and ") + " stops here. Start it again there.";
  }
  // This computer's own session (not another computer's row, not a peer's).
  function isLocal(inst) {
    return !!inst && !inst.device && !inst.remote_peer && str(inst.title).indexOf("::") < 0;
  }
  // A move may go now: the session is not mid-turn and not asking (the
  // desktop's atPause: not working, needing you or starting). state is the
  // Home's state id (mobile-flock.js stateOf).
  function atPause(state) { return state !== "working" && state !== "asks"; }
  // The row's line 2 while a move is held, going or failed.
  function moveWords(line) {
    if (!line) return "";
    if (line.stage === "waiting") return line.why ? line.why + ". To " + line.to + " after that" : "To " + line.to + " at its next pause";
    if (line.stage === "moving") return "Moving to " + line.to + "\u2026";
    if (line.stage === "ask") return line.ask || "Moving to " + line.to + " needs your answer";
    if (line.stage === "failed") {
      var why = line.error || "it could not be reached";
      return line.back ? "Couldn't bring it back: " + why + ". Still on " + line.from + "." : "Couldn't move to " + line.to + ": " + why + ". Still here.";
    }
    return "";
  }
  // A finished move of this session (Bring back's record).
  function moveOf(inst, moves) {
    if (!inst || isLocal(inst)) return null;
    var t = str(inst.title), dev = str(inst.device), name = t.indexOf("::") >= 0 ? t.split("::").slice(1).join("::") : t;
    return (moves || []).filter(function (m) {
      return m && m.state === "done" && (str(m.namespaced) === t || (dev && str(m.device) === dev && str(m.remote_title) === name));
    }).sort(function (a, b) { return (num(b.started) || 0) - (num(a.started) || 0); })[0] || null;
  }
  // The head's chip: shown with more than one computer.
  function chipOf(o) {
    var n = num(o.count) || 0;
    if (n < 2) return { show: false, text: "", hot: false };
    return { show: true, text: str(o.name) || "This computer", hot: !!o.short };
  }
  // The skips of a Move to for several (the selection bar): the ones on
  // another computer.
  // another computer, and the pinned ones (Never move this one).
  function moveManySplit(rows) {
    var apply = [], skip = [];
    (rows || []).forEach(function (r) {
      if (!r.local) skip.push({ title: r.title, one: "is on another computer", many: "are on other computers" });
      else if (r.pinned) skip.push({ title: r.title, one: "is pinned to this computer", many: "are pinned to this computer" });
      else apply.push(r.title);
    });
    return { apply: apply, skip: skip };
  }
  // The line a row shows (pure): a Bring back under way on this phone, else
  // the server's (the row's move.wait, the same on every window), else a
  // move just asked for (for a moment) or one the server refused.
  function lineOf(inst, local, now) {
    if (local && local.back) return local;
    var w = inst && inst.move && inst.move.wait;
    if (w && w.device) {
      return {
        title: str(inst.title), device: str(w.device), to: str(w.label || w.device),
        stage: w.ask ? "ask" : str(w.stage), ask: str(w.ask), error: str(w.error),
        cancel: w.cancel !== false, server: true,
      };
    }
    if (!local) return null;
    if (local.stage === "failed" || (now || Date.now()) - (local.at || 0) < PENDING_MS) return local;
    return null;
  }
  function pinnedOf(inst) { return !!(inst && inst.move && inst.move.pinned); }

  // ---- state ---------------------------------------------------------------------
  var C = {
    hooks: {}, mounted: false, answerOnly: null,
    devices: null, devicesOk: true, placement: null, targets: null, reading: null, readAt: 0, reading$: false,
    moves: null, decide: {}, lines: {}, watch: {}, sheet: null, els: null, chipSig: "", moveMany: false,
  };
  function hook(name) { var f = C.hooks[name]; return typeof f === "function" ? f : function () {}; }
  function B() { return W && W.MindFlockBridge; }
  function H() { return W && W.MindFlockHome; }
  function nameOf(t) { return hook("name")(t) || str(t); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  }
  function icon(name, size) { var h = H(); return h && h.icon ? h.icon(name, size || 16) : el("span"); }
  function button(cls, label, onClick) {
    var b = el("button", cls, label);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }
  function call(method, url, body) {
    var init = { method: method, headers: {} };
    if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    return fetch(url, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; });
    }, function () { return { status: 0, j: {} }; });
  }
  function enc(s) { return encodeURIComponent(str(s)); }

  // ---- mount ------------------------------------------------------------------------
  // hooks (mobile.js):
  //   name(title)      the session's name as the page shows it
  //   inst(title)      its row of GET /api/instances
  //   rows()           every row of GET /api/instances
  //   state(title)     its Home state id (mobile-flock.js stateOf)
  //   changed()        a row's line 2 moved: paint Home again
  //   leave(url)       open a page of the computer (the desktop page)
  //   answerOnly(fn)   calls fn(true|false) once this phone's rights are known
  function mount(hooks) {
    if (C.mounted || !W || !document.documentElement.classList.contains("v1")) return;
    C.mounted = true;
    C.hooks = hooks || {};
    var st = document.createElement("style");
    st.id = "mc-style";
    st.textContent = CSS;
    document.head.appendChild(st);
    build();
    hook("answerOnly")(function (only) {
      C.answerOnly = !!only;
      if (!C.answerOnly) refresh(true);
      paintChip();
    });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(false); });
  }
  function build() {
    var app = document.getElementById("app");
    var head = document.querySelector("#home-bar .home-head");
    if (!app) return;
    var chip = button("mc-chip", "", function () { openChip(); });
    chip.id = "mc-chip";
    chip.hidden = true;
    chip.setAttribute("aria-haspopup", "dialog");
    if (head) head.appendChild(chip);
    var layer = el("div", "wk-layer mc-layer");
    layer.hidden = true;
    layer.addEventListener("click", function () { close(); });
    var sheet = el("div", "wk-sheet mc-sheet");
    sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    app.appendChild(layer);
    app.appendChild(sheet);
    C.els = { chip: chip, layer: layer, sheet: sheet };
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && C.sheet) close(); });
  }

  // The reads, at their pace: the computers (once a while), this computer's
  // memory (for the chip's dot and the lead).
  function refresh(force) {
    if (C.answerOnly !== false || !C.devicesOk) return;
    var now = Date.now();
    if (!force && now - C.readAt < DEVICES_MS) return;
    C.readAt = now;
    call("GET", "/api/devices").then(function (res) {
      if (res.status === 403 || res.status === 404) { C.devicesOk = false; paintChip(); return; }
      if (res.status !== 200) return;
      C.devices = res.j;
      paintChip();
      // The rest only matters with another computer.
      if (linked(C.devices).length) readMore();
    });
    call("GET", "/api/system/memory").then(function (res) {
      if (res.status === 200) { C.reading = res.j; paintChip(); if (C.sheet && C.sheet.kind === "computer") repaint(); }
    });
  }
  function readMore(then) {
    var left = 3;
    function done() { left -= 1; if (!left) { if (C.sheet) repaint(); if (then) then(); } }
    call("GET", "/api/placement/devices").then(function (res) { if (res.status === 200) C.placement = res.j; done(); });
    call("GET", "/api/placement/takes").then(function (res) { if (res.status === 200) C.targets = res.j.targets || null; done(); });
    readMoves(done);
  }
  function readMoves(then) {
    call("GET", "/api/placement/moves").then(function (res) {
      if (res.status === 200 && Array.isArray(res.j.moves)) C.moves = res.j.moves;
      if (then) then();
    });
  }
  function computers() { return others(C.placement, C.targets, C.devices); }
  function names() {
    var out = {};
    computers().forEach(function (c) { out[c.key] = c.name; });
    return out;
  }
  function here() { return selfName(C.devices); }

  // ---- the chip -------------------------------------------------------------------------
  function paintChip() {
    if (!C.els) return;
    var app = B() && B().appComputer ? B().appComputer() : null;
    var c;
    if (C.answerOnly === false && C.devices) {
      c = chipOf({ count: linked(C.devices).length + 1, name: here(), short: !!shortNow(C.reading) });
    } else if (C.answerOnly === true && app && B().can("computers")) {
      // Answer-only, in the app: the app's own list of computers.
      c = chipOf({ count: app.computers, name: app.name, short: false });
    } else c = { show: false };
    var sig = JSON.stringify(c);
    if (sig === C.chipSig) return;
    C.chipSig = sig;
    var chip = C.els.chip;
    chip.hidden = !c.show;
    if (!c.show) return;
    chip.textContent = "";
    if (c.hot) {
      var dot = el("i", "mc-dot");
      dot.setAttribute("aria-hidden", "true");
      chip.appendChild(dot);
    }
    chip.appendChild(el("span", "mc-chip-name", c.text));
    chip.appendChild(icon("chev-d", 12));
    chip.setAttribute("aria-label", "Your computers: " + c.text + (c.hot ? ", running short" : ""));
  }
  function openChip() {
    if (C.answerOnly === true) { B() && B().openComputers(); return; }
    openList();
  }

  // ---- the sheets -----------------------------------------------------------------------
  function open(kind, arg) {
    C.sheet = { kind: kind, arg: arg, err: "", busy: "" };
    C.els.layer.hidden = false;
    C.els.sheet.hidden = false;
    repaint();
  }
  function close() {
    C.sheet = null;
    if (!C.els) return;
    C.els.layer.hidden = true;
    C.els.sheet.hidden = true;
    C.els.sheet.textContent = "";
  }
  function repaint() {
    if (!C.sheet || !C.els) return;
    var sh = C.els.sheet;
    sh.textContent = "";
    sh.appendChild(el("div", "wk-grab"));
    if (C.sheet.kind === "list") paintList(sh);
    else if (C.sheet.kind === "computer") paintComputer(sh, C.sheet.arg);
    else if (C.sheet.kind === "move") paintMove(sh, C.sheet.arg);
    var err = el("p", "wk-err", C.sheet.err || "");
    err.setAttribute("role", "alert");
    sh.appendChild(err);
  }
  function head(sh, title, back) {
    var h = el("div", "wk-sh-head");
    if (back) {
      var b = button("mc-back", "", back);
      b.setAttribute("aria-label", "Back");
      b.appendChild(icon("chev-l", 16));
      h.appendChild(b);
    }
    h.appendChild(el("span", "wk-sh-title", title));
    h.appendChild(el("span", "wk-grow"));
    var x = button("mc-x", "", close);
    x.setAttribute("aria-label", "Close");
    x.appendChild(icon("x", 16));
    h.appendChild(x);
    sh.appendChild(h);
    C.els.sheet.setAttribute("aria-label", title);
  }
  // A line made of parts: each toned part in its own span (amber, red).
  function partsEl(parts) {
    var span = el("span", "mc-row-sub");
    parts.forEach(function (p, i) {
      if (i) span.appendChild(document.createTextNode(" \u00b7 "));
      if (p.tone) span.appendChild(el("span", "mc-tone-" + p.tone, p.text));
      else span.appendChild(document.createTextNode(p.text));
    });
    return span;
  }
  function row(main, sub, onClick, opts) {
    opts = opts || {};
    var b = button("mc-row" + (opts.off ? " mc-off" : ""), "", opts.off ? null : onClick);
    if (opts.off) b.setAttribute("aria-disabled", "true");
    var top = el("span", "mc-row-top");
    top.appendChild(el("span", "mc-row-name", main));
    if (opts.detail) top.appendChild(el("span", "mc-row-detail", opts.detail));
    if (opts.chev) top.appendChild(icon("chev-r", 14));
    b.appendChild(top);
    if (opts.parts) b.appendChild(partsEl(opts.parts));
    else if (sub) b.appendChild(el("span", "mc-row-sub", sub));
    return b;
  }

  // Your computers.
  function openList() {
    if (!C.devices || !C.placement) readMore();
    refresh(true);
    open("list");
  }
  function paintList(sh) {
    head(sh, "Your computers");
    var me = here();
    var list = el("div", "mc-list");
    // In words (SPEC §11); the one colour in a row is a disk running low,
    // which says so in words too ("Disk 6.1 GB free, low").
    var self = C.placement && C.placement.self;
    list.appendChild(row(me + " (this one)", "", function () { open("computer", ""); }, { chev: true, parts: thisLineParts(C.reading, self) }));
    var cs = computers();
    cs.forEach(function (c) {
      list.appendChild(row(c.name, "", function () { open("computer", c.key); }, { chev: true, parts: otherLineParts(c) }));
    });
    sh.appendChild(list);
    if (!cs.length && C.devices) sh.appendChild(el("p", "wk-sh-sub", "No other computer of yours is linked yet."));
    var foot = el("div", "mc-foot");
    var b = B();
    // In the app: its own Computers sheet (the computers this iPhone shows)
    // and its scanner (connect this iPhone to another computer).
    if (b && b.can("computers")) {
      foot.appendChild(button("wk-qbtn", "Computers on this iPhone", function () { b.openComputers(); }));
    }
    if (b && b.can("scan")) foot.appendChild(button("wk-qbtn", "Scan a code", scanIt));
    foot.appendChild(button("wk-qbtn", "Add a computer\u2026", function () { close(); hook("leave")("/#settings/devices"); }));
    sh.appendChild(foot);
    if (b && !b.can("scan")) {
      sh.appendChild(el("p", "wk-sh-sub", "To show another computer on this phone, open Settings \u203a Your phone on it and scan its code with the camera."));
    }
  }
  function scanIt() {
    var b = B();
    if (!b) return;
    b.scan().then(function (r) {
      if (!C.sheet) return;
      if (r.ok && r.kind === "pair") C.sheet.err = "";
      else if (r.ok) C.sheet.err = "That is not a MindFlock code. Open Settings \u203a Your phone on the other computer and scan the code there.";
      else if (r.error === "cancelled") C.sheet.err = "";
      else C.sheet.err = "The scanner did not open.";
      repaint();
    });
  }

  // One computer's page: "" is this one.
  function paintComputer(sh, key) {
    if (!key) {
      head(sh, "This computer \u00b7 " + here(), function () { open("list"); });
      if (!C.sheet.lead) readLead();
      var ms = meters(C.reading, C.placement && C.placement.self);
      var mbox = el("div", "mc-meters");
      ms.forEach(function (m) {
        var line = el("div", "mc-meter" + (m.hot ? " mc-hot" : "") + (m.tone === "crit" ? " mc-crit" : ""));
        line.appendChild(el("span", "mc-meter-label", m.label));
        line.appendChild(el("span", "mc-meter-text", m.text));
        var bar = el("span", "mc-bar");
        var fill = el("i", "mc-fill");
        fill.style.width = (m.pct != null ? m.pct : 0) + "%";
        bar.appendChild(fill);
        bar.setAttribute("aria-hidden", "true");
        line.appendChild(bar);
        mbox.appendChild(line);
      });
      sh.appendChild(mbox);
      var lead = C.sheet.lead || (shortNow(C.reading) ? null : { text: CALM_LEAD, keep: null });
      sh.appendChild(el("p", "mc-lead", lead ? lead.text : "Reading\u2026"));
      if (lead && lead.keep) {
        var keep = lead.keep;
        sh.appendChild(button("wk-qbtn", "Don't move it", function () {
          call("POST", "/api/placement/proposals/" + enc(keep.id) + "/dismiss", {}).then(function (res) {
            if (!C.sheet) return;
            if (res.status >= 200 && res.status < 300) { C.sheet.lead = null; readLead(); }
            else { C.sheet.err = str(res.j.error) || "That did not go through."; repaint(); }
          });
        }));
      }
      var foot = el("div", "mc-foot");
      foot.appendChild(button("wk-link-btn", "When this computer runs short\u2026", function () { close(); hook("leave")("/#settings/devices"); }));
      sh.appendChild(foot);
      return;
    }
    var c = computers().filter(function (x) { return x.key === key; })[0];
    if (!c) { head(sh, "Your computers", function () { open("list"); }); sh.appendChild(el("p", "wk-sh-sub", "That computer is no longer linked.")); return; }
    head(sh, c.name, function () { open("list"); });
    sh.appendChild(el("p", "mc-lead", otherLead(c)));
    var facts = [c.connected && c.free ? c.free : "", c.connected ? (c.takes ? "Takes sessions when this computer runs short" : "Does not take sessions") : "", c.alwaysOn ? "Always on" : ""].filter(Boolean);
    facts.forEach(function (f) { sh.appendChild(el("p", "wk-sh-sub", f)); });
    if (c.connected && c.disk) sh.appendChild(el("p", "wk-sh-sub" + (c.disk.tone ? " mc-tone-" + c.disk.tone : ""), c.disk.text));
  }
  // The facts the lead needs, read when the page opens.
  function readLead() {
    var got = { reading: C.reading, episode: null, proposals: [], moves: C.moves || [] };
    var left = 4;
    function done() {
      left -= 1;
      if (left || !C.sheet || C.sheet.kind !== "computer") return;
      var rows = hook("rows")() || [];
      got.here = rows.filter(isLocal).map(function (i) {
        return { title: str(i.title), sleptForMemory: !!(i.sleeping && i.sleeping.reason === "memory") };
      });
      got.names = names();
      got.name = nameOf;
      C.sheet.lead = leadOf(got);
      repaint();
    }
    call("GET", "/api/system/memory").then(function (r) { if (r.status === 200) { C.reading = got.reading = r.j; } done(); });
    call("GET", "/api/memory/capacity").then(function (r) { got.episode = r.status === 200 && r.j.shield ? r.j.shield.episode || null : null; done(); });
    call("GET", "/api/placement/proposals").then(function (r) { got.proposals = r.status === 200 && Array.isArray(r.j.proposals) ? r.j.proposals : []; done(); });
    readMoves(function () { got.moves = C.moves || []; done(); });
  }

  // ---- Move to ----------------------------------------------------------------------------
  // The session's ⋯ sheet row (mobile.js renderActSheet): make(label, hint,
  // run) is the sheet's own row maker. null when this phone may not move.
  function moveRow(title, inst, make) {
    if (C.answerOnly !== false || !inst || inst.remote_peer || typeof make !== "function") return null;
    var line = lineNow(title);
    var hint = line ? moveWords(line) : pinnedOf(inst) ? "stays on this computer: you pinned it" : isLocal(inst) ? "to another of your computers" : "it runs on " + str(inst.device || "another computer");
    return make("Move to \u203a", hint, function () { openMove(title); });
  }
  function openMove(titles) {
    var list = Array.isArray(titles) ? titles.slice() : [str(titles)];
    if (!list.length) return;
    // From the selection bar (a list): the selection clears once a
    // computer is picked, as on the desktop.
    C.moveMany = Array.isArray(titles);
    readMore();
    if (list.length === 1) {
      var inst = hook("inst")(list[0]);
      if (inst && isLocal(inst)) decide(inst);
    }
    open("move", list);
  }
  function decide(inst) {
    var t = str(inst.title);
    var at = C.decide[t];
    if (at && Date.now() - at.at < 15000) return;
    C.decide[t] = { at: Date.now(), body: at ? at.body : null };
    call("POST", "/api/placement/decide", { prompt: str(inst.task), repo_path: str(inst.path), program: str(inst.program), background: true }).then(function (res) {
      if (res.status === 200) C.decide[t].body = res.j;
      if (C.sheet && C.sheet.kind === "move") repaint();
    });
  }
  function paintMove(sh, titles) {
    var one = titles.length === 1;
    var inst = one ? hook("inst")(titles[0]) : null;
    head(sh, one ? "Move " + nameOf(titles[0]) + " to" : "Move " + titles.length + " sessions to");
    var list = el("div", "mc-list");
    // A move that waits for its pause can still be cancelled (and one under
    // way while the server says the session here can still be kept).
    var waiting = titles.filter(function (t) {
      var l = lineNow(t);
      return l && !l.back && (l.stage === "waiting" || l.stage === "ask" || (l.stage === "moving" && l.server && l.cancel));
    });
    if (waiting.length) {
      list.appendChild(row(waiting.length === 1 ? "Cancel the move" : "Cancel " + waiting.length + " moves",
        waiting.length === 1 ? moveWords(lineNow(waiting[0])) : "they wait for their next pause", function () {
          waiting.forEach(cancelMove);
          repaint();
        }));
    }
    if (one && inst && !isLocal(inst)) {
      // It runs on another computer: Bring back, when this computer moved it.
      var rec = moveOf(inst, C.moves);
      list.appendChild(row("Bring back to " + here(), rec ? "" : "move it from " + str(inst.device || "where it runs"),
        function () { bringBack(inst, rec); }, { off: !rec }));
      sh.appendChild(list);
      return;
    }
    var rows = titles.map(function (t) { var i = hook("inst")(t); return { title: t, local: isLocal(i), pinned: pinnedOf(i) }; });
    var pinned = one && pinnedOf(inst);
    var split = moveManySplit(rows);
    if (!one && split.skip.length) {
      var names2 = split.skip.map(function (s) { return nameOf(s.title); });
      sh.appendChild(el("p", "wk-sh-sub", andList(names2) + " " + (names2.length === 1 ? split.skip[0].one : split.skip[0].many) + ": " + (names2.length === 1 ? "it stays" : "they stay") + "."));
    }
    var note = pinned ? STAYS_HERE : one ? staysHereNote(inst) : "";
    if (note) sh.appendChild(el("p", "wk-sh-sub", note));
    var dec = one && C.decide[titles[0]] ? C.decide[titles[0]].body : null;
    var ts = targetsFor(computers(), dec, "");
    var cur = one ? lineNow(titles[0]) : null;
    var to = cur && !cur.back && cur.stage === "waiting" ? cur.device : "";
    if (!C.devices) list.appendChild(row("Reading your computers\u2026", "", null, { off: true }));
    else if (!ts.length) list.appendChild(row("No other computer yet", "add one first", null, { off: true }));
    else if (!split.apply.length && !pinned) list.appendChild(row("Nothing here to move", split.skip.length && split.skip.every(function (k) { return k.one.indexOf("pinned") >= 0; }) ? "you pinned them here" : "they run on other computers", null, { off: true }));
    else ts.forEach(function (t) {
      var sub = pinned ? "unpin it first" : t.why || t.note;
      list.appendChild(row(t.name, sub, function () {
        split.apply.forEach(function (title) { requestMove(title, t.key, t.name); });
        close();
        if (C.moveMany && W && W.MindFlockSelect && W.MindFlockSelect.clear) W.MindFlockSelect.clear();
        hook("changed")();
      }, { off: pinned || !!t.why, detail: t.key === to ? "at its next pause" : t.room }));
    });
    if (one && inst && isLocal(inst))
      list.appendChild(row(NEVER_MOVE, pinned ? "on: it stays on this computer. Tap to unpin" : NEVER_MOVE_OFF, function () {
        setNeverMove(titles[0], !pinned);
        close();
      }, { detail: pinned ? "on" : "off" }));
    sh.appendChild(list);
    var foot = el("div", "mc-foot");
    foot.appendChild(button("wk-link-btn", "Add a computer\u2026", function () { close(); hook("leave")("/#settings/devices"); }));
    sh.appendChild(foot);
  }

  // A move asked for: the server keeps it until the session's next pause
  // (backend core/move_wait), the same request as the desktop's.
  function requestMove(title, device, label) {
    var inst = hook("inst")(title);
    if (!inst || !isLocal(inst) || pinnedOf(inst)) return;
    var l = { title: title, device: device, to: label || device, stage: "waiting", at: Date.now() };
    C.lines[title] = l;
    // One session moved (not the selection bar's several): followed until
    // its move ends, each new step said (watch).
    if (!C.moveMany) C.watch[title] = { to: label || device, said: "", stage: "" };
    call("POST", "/api/instances/" + enc(title) + "/move-to", { device: device, label: label || device, from: "phone" }).then(function (res) {
      if (C.lines[title] !== l) return;
      if (res.status >= 200 && res.status < 300) {
        // The row carries it from here (the next poll); until then, l shows.
        if (res.j && res.j.move) inst.move = res.j.move;
        delete C.lines[title];
      } else {
        l.stage = "failed";
        l.error = shortWhy(res.status === 0 ? "it could not be reached" : dropName(str(res.j.error || res.j.detail || res.j.message), title));
      }
      watch();
      hook("changed")();
    });
  }
  // A move this phone asked for, followed: its row's line shows only in the
  // list, and the server may fail it after the request was taken (the phone
  // walk: picked from inside the session, "mac-mini's MindFlock cannot
  // receive files yet" and nothing on screen). Each new step is said once
  // through the page's status line (hook say), wherever the person is.
  // watchStep is one step: w the following ({to, said, stage}), line the
  // row's line now (lineOf; null once the move is over), here whether the
  // session is still on this computer. {say, fail, done}.
  function watchStep(w, line, here) {
    if (!line) return { say: !here && w.stage === "moving" ? "Moved to " + w.to + "." : "", fail: false, done: true };
    var words = moveWords(line);
    return { say: words && words !== w.said ? words : "", fail: line.stage === "failed", done: line.stage === "failed" };
  }
  // After each list read (mobile.js poll) and the request's own answer.
  function watch() {
    Object.keys(C.watch).forEach(function (t) {
      var w = C.watch[t], inst = hook("inst")(t), line = lineNow(t);
      var step = watchStep(w, line, !!inst && isLocal(inst));
      if (line) w.stage = line.stage;
      if (step.say) { w.said = step.say; hook("say")(step.say, step.fail); }
      if (step.done) delete C.watch[t];
    });
  }
  function cancelMove(title) {
    var l = C.lines[title];
    if (l && l.back) return;
    if (l) delete C.lines[title];
    call("POST", "/api/instances/" + enc(title) + "/move-to/cancel").then(function (res) {
      var inst = hook("inst")(title);
      if (inst && res.status === 200 && res.j) inst.move = res.j.move || null;
      hook("changed")();
    });
    hook("changed")();
  }
  // Never move this one: a pin saved with the session (the server's).
  function setNeverMove(title, on) {
    call("POST", "/api/instances/" + enc(title) + "/never-move", { pinned: !!on }).then(function (res) {
      var inst = hook("inst")(title);
      if (inst && res.status === 200 && res.j) inst.move = res.j.move || null;
      hook("changed")();
    });
  }
  // The server's reason without the session's own name in front.
  function dropName(msg, title) { return msg.indexOf(title + " ") === 0 ? msg.slice(title.length + 1) : msg; }
  function lineNow(title) { return lineOf(hook("inst")(title), C.lines[title], Date.now()); }
  function shortWhy(msg) {
    var line = str(msg).split("\n")[0].replace(/\.\s*$/, "").trim();
    if (!line) return "";
    return line.length > 80 ? line.slice(0, 79).trimEnd() + "\u2026" : line;
  }
  function bringBack(inst, rec) {
    if (!rec || !rec.id) return;
    var t = str(inst.title);
    C.lines[t] = { title: t, stage: "moving", to: here(), back: true, from: str(inst.device) };
    close();
    hook("changed")();
    call("POST", "/api/placement/moves/" + enc(rec.id) + "/undo", {}).then(function (res) {
      if (res.status >= 200 && res.status < 300) { delete C.lines[t]; readMoves(); hook("changed")(); return; }
      C.lines[t].stage = "failed";
      C.lines[t].error = shortWhy(str(res.j.error)) || "";
      hook("changed")();
    });
  }
  // The row's line 2 while its move waits, goes or failed ("" = none).
  function lineFor(title) { return moveWords(lineNow(title)); }
  // Whether that line is a move or a Bring back that failed: its row shows
  // the whole reason, wrapped, not one clipped line (judge 4, daily 3).
  function failedFor(title) { var l = lineNow(title); return !!(l && l.stage === "failed"); }
  function linesSig() {
    var titles = Object.keys(C.lines);
    (hook("rows")() || []).forEach(function (r) { if (r && r.move && r.move.wait && titles.indexOf(str(r.title)) < 0) titles.push(str(r.title)); });
    return JSON.stringify(titles.sort().map(function (t) { return [t, lineFor(t)]; }));
  }

  var CSS = [
    ".mc-chip { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; min-height: 28px; margin-top: 2px; padding: 0 var(--s2); border: 1px solid var(--hair); border-radius: 999px; background: transparent; color: var(--muted); font: inherit; font-size: var(--fs-sm); touch-action: manipulation; }",
    ".mc-chip[hidden] { display: none; } .mc-chip-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }",
    ".mc-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--attn); }",
    ".mc-sheet { gap: var(--s3); }",
    ".mc-back, .mc-x { flex: none; width: 36px; height: 36px; display: inline-grid; place-items: center; border: 0; border-radius: var(--r6); background: none; color: var(--muted); touch-action: manipulation; }",
    ".mc-list { display: grid; gap: 2px; }",
    ".mc-row { display: grid; gap: 2px; width: 100%; min-height: 48px; padding: var(--s2) var(--s2); border: 0; border-radius: var(--r8); background: none; color: var(--text); font: inherit; text-align: left; touch-action: manipulation; }",
    ".mc-row:active { background: var(--press); } .mc-off { opacity: 0.5; }",
    ".mc-row-top { display: flex; align-items: center; gap: var(--s2); min-width: 0; } .mc-row-name { flex: 1 1 auto; min-width: 0; font-size: var(--fs-md); font-weight: var(--fw-medium); overflow-wrap: anywhere; }",
    ".mc-row-detail { flex: none; font-size: var(--fs-sm); color: var(--muted); } .mc-row-sub { font-size: var(--fs-sm); color: var(--muted); overflow-wrap: anywhere; }",
    ".mc-foot { display: flex; flex-wrap: wrap; gap: var(--s2); align-items: center; }",
    ".mc-meters { display: grid; gap: var(--s2); } .mc-meter { display: grid; grid-template-columns: auto 1fr; gap: 4px var(--s2); font-size: var(--fs-sm); }",
    ".mc-meter-label { color: var(--muted); } .mc-meter-text { text-align: right; color: var(--text); } .mc-hot .mc-meter-text { color: var(--attn-text); }",
    ".mc-bar { grid-column: 1 / -1; height: 4px; border-radius: 2px; background: var(--hair); overflow: hidden; } .mc-fill { display: block; height: 100%; background: var(--muted); } .mc-hot .mc-fill { background: var(--attn); }",
    ".mc-tone-warn { color: var(--attn-text); } .mc-tone-crit { color: var(--danger-text); } .mc-crit .mc-meter-text { color: var(--danger-text); } .mc-crit .mc-fill { background: var(--danger); }",
    ".mc-lead { margin: 0; font-size: var(--fs-md); line-height: 1.45; color: var(--text); overflow-wrap: anywhere; }",
  ].join("\n");

  return {
    mount: mount, refresh: refresh, openList: openList, openMove: openMove, moveRow: moveRow,
    lineFor: lineFor, failedFor: failedFor, linesSig: linesSig, requestMove: requestMove, cancelMove: cancelMove, setNeverMove: setNeverMove, close: close, watch: watch,
    isOpen: function () { return !!C.sheet; },
    // Your other computers as last read ([{device, host}]), for Dispatch's
    // "move flaky-ci to mac-mini" (mobile-dispatch.js verbOnName).
    linkedNow: function () { return C.devices ? linked(C.devices) : []; },
    // The launch gate's queue as last read (GET /api/system/memory), for the
    // head's "N queued" (mobile-flock.js fleetCounts), or null.
    gateNow: function () { return C.reading && C.reading.gate && Array.isArray(C.reading.gate.queued) ? C.reading.gate.queued : null; },
    // the pure rules, for the tests
    linked: linked, selfName: selfName, reportWord: reportWord, others: others, otherLine: otherLine,
    otherLineParts: otherLineParts, thisLineParts: thisLineParts, diskOf: diskOf, fmtMb: fmtMb,
    shortNow: shortNow, thisWord: thisWord, meters: meters, leadOf: leadOf, otherLead: otherLead, nextMove: nextMove,
    hardReason: hardReason, targetsFor: targetsFor, staysHereNote: staysHereNote, isLocal: isLocal, atPause: atPause,
    moveWords: moveWords, moveOf: moveOf, chipOf: chipOf, moveManySplit: moveManySplit, lineOf: lineOf, watchStep: watchStep, CALM_LEAD: CALM_LEAD,
  };
})();

if (typeof window !== "undefined") window.MindFlockComputers = MindFlockComputers;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockComputers;
