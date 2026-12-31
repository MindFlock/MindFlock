/* Mobile single-terminal head for mindflock.
 *
 * One full-screen xterm.js bound to one session at a time, plus a session
 * picker and a soft-key bar. It speaks the exact same websocket protocol the
 * desktop grid (app.js) uses:
 *   - connect to  /api/instances/<title>/terminal   (agent)  or  /shell
 *   - ws.binaryType = "arraybuffer"; PTY output arrives as binary frames,
 *     control/error messages as JSON text frames
 *   - keystrokes are sent verbatim via term.onData
 *   - a resize is a JSON text frame {type:"resize", cols, rows}
 *   - reconnect on close unless code 4404 (instance gone) / 4409 (workspace gone)
 *     / 4423 (session paused — waits for Resume, then attaches)
 */
(function () {
  "use strict";

  // The phone page is the person's own page: every request to this
  // MindFlock says so (backend core/paste_paths.py PERSON_HEADER), so only
  // words the person sends may make it carry a file they named to the
  // computer a session runs on — never an agent's.
  (function markPersonRequests() {
    if (!window.fetch || window.fetch.mfPerson) return;
    var orig = window.fetch.bind(window);
    var marked = function (input, init) {
      var url = typeof input === "string" ? input : (input && input.url) || "";
      if (typeof input === "string" && url.indexOf("/api/") === 0) {
        init = init || {};
        var h = new Headers(init.headers || {});
        h.set("X-MindFlock-Person", "1");
        init = Object.assign({}, init, { headers: h });
      }
      return orig(input, init);
    };
    marked.mfPerson = true;
    window.fetch = marked;
  })();
  // A path in a message (the server's core/paste_paths.py LOOKS_RE): such a
  // message goes through POST /send, where a file named by a path on this
  // computer is carried to the session's computer first.
  var PASTE_LOOKS_RE = /(?:^|(?<=[\s"'(<[=`]))(?:~[/\\]|\/[^\s/]+\/|[A-Za-z]:[\\/]|\\\\[^\s\\]|file:\/\/)/m;
  function looksLikePaths(t) {
    return typeof t === "string" && t.length > 0 && t.length <= 16384 && PASTE_LOOKS_RE.test(t);
  }

  // guard:begin (scripts/phone_shared.py --write copies this from frontend/src/lib/deckHold.ts; do not edit)
  // A press in the first ANSWER_GUARD_MS after the question shown appeared,
  // or became another one, takes nothing; when it replaced a question not
  // answered here, the place says CHANGED_NOW (the desktop's lib/deckHold).
  // A face: {key, title, kind, want, loading}; a Showing: {face, id, at,
  // changed}. Re-reading the same question keeps its clock.
  var ANSWER_GUARD_MS = 500;
  var CHANGED_NOW = "This just changed. Read it, then answer.";
  var CHANGED_SIGN_MS = 1800;
  var GUARD_PROMPT_KINDS = ["permission", "choice", "question", "plan_prompt", "ask"];
  var NOTHING_SHOWN = { face: null, id: "", at: 0, changed: false };
  function guardNumbered(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") >= 0; }
  function guardOldKey(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") < 0; }
  function sameAsk(was, now, ids) {
    ids = ids || {};
    if (was.key === now.key) return true;
    if (!was.title || was.title !== now.title) return false;
    if (was.loading && GUARD_PROMPT_KINDS.indexOf(now.kind) >= 0) return true;
    if (ids.was && ids.was === ids.now) return true;
    if (was.kind !== now.kind) return false;
    if (guardNumbered(was.key) && guardNumbered(now.key)) return false;
    if (guardOldKey(was.key) !== guardOldKey(now.key) && !was.want) return false;
    return (was.want || "") === (now.want || "");
  }
  function nextShowing(prev, face, o) {
    o = o || {};
    if (!face) return prev.face ? NOTHING_SHOWN : prev;
    if (prev.face && sameAsk(prev.face, face, { was: prev.id, now: o.id })) return { face: face, id: o.id, at: prev.at, changed: prev.changed };
    var changed = !!prev.face && !(o.acted && o.acted(prev.face.key));
    return { face: face, id: o.id, at: o.now != null ? o.now : Date.now(), changed: changed };
  }
  function pressVerdict(s, now) {
    if (!s.face) return "settling";
    if ((now != null ? now : Date.now()) - s.at >= ANSWER_GUARD_MS) return "take";
    return s.changed ? "changed" : "settling";
  }
  // A card of GET /api/decisions as the guard knows it (the desktop's corner
  // card agrees): its id names the ask, so another question is another id;
  // a prompt not read yet (`unreadable`) that is read now is the same one.
  function guardCardFace(c) {
    if (!c) return null;
    return { key: String(c.id || ""), title: String((c.session && c.session.title) || ""), kind: String(c.kind || ""), want: String(c.headline || ""), loading: !!c.unreadable };
  }
  // A dialog read from the screen (GET /dialog, /keys) as the guard knows
  // it: the ask's number when the server gave one, else its id; its words.
  function guardDialogFace(title, d) {
    if (!d) return null;
    var n = d.seq;
    return { key: "ask:" + title + (n !== undefined && n !== null ? "#" + n : "@" + (d.id || "")), title: title, kind: "permission", want: [d.question || "", d.command || ""].join("\n") };
  }
  // guard:end

  var FitAddon = window.FitAddon ? window.FitAddon.FitAddon : null;
  // Terminal colors follow the shared appearance themes (theme.css): the
  // surface set drives the canvas, the accent drives the cursor. Fallbacks are
  // the classic desktop dark palette.
  function cssVar(name, fallback) {
    try {
      var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      if (v) return v;
    } catch (e) {}
    return fallback;
  }
  function isLight() { return document.documentElement.classList.contains("light"); }
  function termTheme() {
    if (isLight()) return {
      background: cssVar("--term-bg", "#ffffff"),
      foreground: cssVar("--term-fg", "#1b2030"),
      cursor: cssVar("--accent", "#7d56f4"),
      selectionBackground: "#b9c0d466",
      // The desktop's light ANSI palette (frontend/src/lib/termPalette.ts ANSI_LIGHT).
      black: "#24292f", red: "#c3212c", green: "#116329", yellow: "#6f4b00",
      blue: "#0a5fcc", magenta: "#7340c8", cyan: "#136b72", white: "#59616b",
      brightBlack: "#57606a", brightRed: "#a40e26", brightGreen: "#1a7136",
      brightYellow: "#633c01", brightBlue: "#0550ae", brightMagenta: "#6639ba",
      brightCyan: "#0f5b61", brightWhite: "#424a53",
    };
    return {
      background: cssVar("--term-bg", "#0f1117"),
      foreground: cssVar("--term-fg", "#d7dae3"),
      cursor: cssVar("--accent", "#7d56f4"),
      selectionBackground: "#33384a",
      // The desktop's dark ANSI palette (frontend/src/lib/termPalette.ts
      // ANSI_DARK — a vitest pins the copy): every colour ≥ 4.5:1 on each
      // surface set's terminal background. xterm's own blue was 3.9:1.
      black: "#484f58", red: "#ff7b72", green: "#56d364", yellow: "#e3b341",
      blue: "#58a6ff", magenta: "#d2a8ff", cyan: "#39c5cf", white: "#c9d1d9",
      brightBlack: "#8b949e", brightRed: "#ffa198", brightGreen: "#7ee787",
      brightYellow: "#f2cc60", brightBlue: "#a5d6ff", brightMagenta: "#e2c5ff",
      brightCyan: "#7fe3eb", brightWhite: "#f0f6fc",
    };
  }

  var pickerEl = document.getElementById("picker");       // opens the Sessions sheet
  var pickerTitleEl = document.getElementById("picker-title");
  var stateChipEl = document.getElementById("state-chip");
  var sessionListEl = document.getElementById("session-list");
  var dotEl = document.getElementById("dot");
  var termWrap = document.getElementById("term-wrap");
  var readBtn = document.getElementById("read-btn");   // the reader (READER section)
  var termHost = document.getElementById("term");
  var emptyEl = document.getElementById("empty");
  var statusEl = document.getElementById("status");
  var ctrlBtn = document.getElementById("ctrl");
  // The key bar's layout and the agent's keys (mobile-keys.js); null without it.
  var KEYS = window.MindFlockKeys || null;
  // The live terminal's rules (mobile-terminal.js) and the diff's files
  // (mobile-diff.js); null without them.
  var TERM = window.MindFlockTerminal || null;
  var DF = window.MindFlockDiff || null;
  var actionsEl = document.getElementById("actions");
  var commitSheet = document.getElementById("commit-sheet");
  var commitText = document.getElementById("commit-text");
  var diffWrap = document.getElementById("diff-wrap");
  var diffBody = document.getElementById("diff-body");
  var diffStat = document.getElementById("diff-stat");
  var diffBaseBtn = document.getElementById("diff-base");

  var term = null;
  var fit = null;
  var ws = null;
  var closedByUs = false;       // true when we intentionally tear down a ws
  var current = null;           // selected session title
  var previousSel = null;       // the one selected before it: voice's "go back" (switch_back)
  // Two different "which tab": `view` is what the screen shows (the Diff panel
  // is a view with no PTY behind it), `tab` is which tmux session the terminal
  // is attached to. Splitting them is what lets Diff overlay the terminal
  // without rebuilding the xterm on the way back (its socket lets go behind
  // Diff and attaches again: termSocketSync).
  var view = "agent";           // "agent" | "shell" | "diff"
  var tab = "agent";            // "agent" | "shell"
  var ctrlActive = false;       // sticky Ctrl modifier
  var instances = [];
  // The Flock layout (FLOCK section, mobile-flock.js): a Home of every session
  // first, one session's screen second. Its Home is the 1.0 one (flock.v1,
  // mobile-home.js) unless ?layout=classic (or ⋯ → Classic layout) asks for
  // 0.24's, kept one release; ?layout=one gives the page before the Flock:
  // one session on screen, the rest behind its name (mobile-flock.js
  // layoutOf). The rules that decide what is on screen and where typing goes
  // are window.MindFlockFlock's, so node checks the same code (verify/).
  var FL = window.MindFlockFlock || null;
  // Merged work is past review (mobile-flock.js pastReview): no "Ready to
  // review", check card word or "Ready for a PR" for it.
  function pastReviewOf(inst) { return !!(FL && FL.pastReview && FL.pastReview(inst)); }
  var flock = { on: false, v1: false, cleared: {}, introDone: false, state: FL ? FL.start() : null, history: false, popping: false, deepDone: false, fromCard: "", cardAfterPop: "" };
  // The session list's reachability. `listLoaded` flips on the first good
  // answer from /api/instances (until then the header says "Loading
  // sessions…", not "no sessions"); `pollFails` counts failed polls in a row,
  // and two of them put UNREACHABLE where the status line is. A failed poll
  // (server down, a 401, a 5xx, any non-list body) KEEPS the last list: it is
  // never read as "no sessions", which would drop the open terminal.
  var listLoaded = false;
  var pollFails = 0;
  var UNREACHABLE = "Couldn't reach MindFlock. Is it still running?";
  var pollOkAt = 0;   // the last poll that answered: Home offline says how old its cards are
  // Title whose terminal we are deliberately NOT attaching to yet because the
  // server is still provisioning it (status "loading"), or because it is
  // PAUSED and this is its agent tab (the server refuses that socket with
  // 4423 rather than relaunch an agent Pause stopped). See select() and
  // attachWhenReady().
  var awaitingReady = "";
  var PAUSED_CLOSE = 4423;
  var PAUSED_LINE = "Paused · the agent is stopped; your worktree and " +
    "conversation are kept. ⋯ → Resume session starts it again.";
  // Asleep (core/sleep.py): opening it to read must not spend the memory it
  // gave back, so its agent tab does not attach (an attach is a wake). Your
  // next message wakes it — the desktop pane's words — and the poll tick
  // attaches once it is awake (attachWhenReady). The shell tab still attaches.
  var ASLEEP_LINE = "Asleep. Wakes on your next message";

  // --- terminal bootstrap --------------------------------------------------
  function buildTerm() {
    term = new window.Terminal({
      cursorBlink: true,
      fontSize: 13,
      theme: termTheme(),
      // The terminal's own type: the desktop's terminals' list (mobile-terminal.js).
      fontFamily: TERM ? TERM.FONT_FAMILY : 'ui-monospace, "Cascadia Code", Menlo, Consolas, monospace',
      scrollback: 10000,
    });
    fit = FitAddon ? new FitAddon() : null;
    if (fit) term.loadAddon(fit);
    term.open(termHost);
    holdTermDraws(term);

    // Keystrokes -> ws. When the sticky Ctrl is armed, fold the next printable
    // char into its control code (e.g. "c" -> 0x03) the way a real Ctrl would.
    term.onData(function (data) {
      // The key bar's held Ctrl / Alt (mobile-keys.js) fold into what is typed.
      if (KEYS) { send(KEYS.onTyped(data)); return; }
      if (ctrlActive && data.length === 1) {
        var c = data.toUpperCase().charCodeAt(0);
        if (c >= 64 && c <= 95) data = String.fromCharCode(c & 0x1f);
        setCtrl(false);
      }
      send(data);
    });
  }

  // xterm (the vendored 5.x) queues a viewport refresh on an animation frame
  // and does not cancel it on dispose(); the frame then throws ("reading
  // 'dimensions'"). The refresh of a term being thrown away has nothing to
  // draw, so it becomes a no-op first.
  function disposeTerm(t) {
    try {
      var vp = t._core && t._core.viewport;
      if (vp && typeof vp._innerRefresh === "function") vp._innerRefresh = function () {};
    } catch (e) {}
    try { t.dispose(); } catch (e) {}
  }

  function send(data) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(data);
  }

  var fitTimer = null;
  function fitSoon() {
    if (fitTimer) clearTimeout(fitTimer);
    fitTimer = setTimeout(doFit, 60);
  }
  function doFit() {
    if (!fit || !term) return;
    if (!termHost.clientWidth || !termHost.clientHeight) return;
    // Flock: an agent that is gone has no terminal to size (Live shows a
    // note); xterm's viewport refresh throws on a never-written term.
    if (appEl.classList.contains("fl-dead") && tab !== "shell") return;
    try { fit.fit(); } catch (e) { return; }
    if (ws && ws.readyState === WebSocket.OPEN)
      ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
  }

  // --- websocket lifecycle -------------------------------------------------
  function disconnect() {
    closedByUs = true;
    if (ws) { try { ws.close(); } catch (e) {} }
    ws = null;
    termHeld = [];
    scrolledBack(false);
  }

  // A press is never lost to a redraw (mobile-press.js): live output drawn
  // while a finger is down on the keys row (^C while the agent prints) made
  // WebKit drop the tap. Output that comes during a press is kept, in order,
  // and written when the press ends; so is the scrolled-back bar.
  var termHeld = [];
  function termLater(name, again) {
    return !!(window.MindFlockPress && window.MindFlockPress.hold(name, again));
  }
  // Output written just before the finger went down is drawn by xterm on a
  // later animation frame: its rows change during the press all the same (a
  // loaded phone, 36 ms after the finger went down). So xterm's row drawing
  // waits for the press too, and the whole screen is drawn once it ends. The
  // vendored xterm draws rows through its render service's _renderRows,
  // called through `this` from the frame it queued
  // (tests/unit/test_mobile_press.py holds that); an xterm without it draws
  // as before.
  // Rows are also drawn past _renderRows: every scroll asks the selection
  // layer to redraw (xterm's onScroll → selection refresh, a frame later),
  // and the DOM renderer draws every row for it; focus draws the cursor's
  // row, clear() empties them. Output parsed during the press (xterm parses
  // what came just before it in timed chunks) scrolled, and those drew all
  // the same: one tap in 50 lost on a slow runner, 15 in 15 at 6× CPU. So
  // those wait for the press too, the last of each, and run when it ends.
  function holdTermDraws(t) {
    var rs = t && t._core && t._core._renderService;
    if (!rs || typeof rs._renderRows !== "function") return;
    var draw = rs._renderRows;
    rs._renderRows = function (start, end) {
      if (termLater("term-draw", function () { if (t === term) t.refresh(0, t.rows - 1); })) return;
      return draw.call(rs, start, end);
    };
    [
      ["handleSelectionChanged", "term-selection"],
      ["handleFocus", "term-focus"],
      ["handleBlur", "term-focus"],
      ["clear", "term-clear"],
    ].forEach(function (m) {
      var own = rs[m[0]];
      if (typeof own !== "function") return;
      rs[m[0]] = function () {
        var args = arguments;
        if (termLater(m[1], function () { own.apply(rs, args); })) return;
        return own.apply(rs, args);
      };
    });
  }
  function termWrite(sock, data) {
    if (sock !== ws || !term) return;
    if (termHeld.length || termLater("term-output", termFlush)) { termHeld.push(data); return; }
    term.write(data);
  }
  function termFlush() {
    var held = termHeld;
    termHeld = [];
    if (term) held.forEach(function (d) { term.write(d); });
  }

  // The terminal is on screen: a session's Terminal or Shell tab, the page
  // in front (mobile-terminal.js onScreen). Only then does it hold a socket:
  // Home, a card, Reader, Diff and a page in the background hold none.
  function termOnScreen() {
    if (!current) return false;
    var rd = typeof reader !== "undefined" && reader && reader.open;
    var s = {
      title: current,
      hidden: !!document.hidden,
      screen: flock.on ? flock.state.screen : "session",
      view: flock.on ? flock.state.view : (rd ? "chat" : view),
    };
    if (TERM) return TERM.onScreen(s);
    return !s.hidden && s.screen === "session" && (s.view === "agent" || s.view === "shell");
  }
  // Attach or let go as the terminal comes on screen or leaves it. Coming
  // back, the screen is drawn afresh from the pane.
  function termSocketSync() {
    if (termOnScreen()) {
      if (ws || !term || awaitingReady === current) return;
      try { term.reset(); } catch (e) {}
      connect();
    } else if (ws) {
      disconnect();
    }
  }
  document.addEventListener("visibilitychange", termSocketSync);

  // Scrolled back (mobile-terminal.js): the bar over the terminal, and its
  // Back to live.
  function scrolledBack(back) {
    if (!TERM) return;
    TERM.setScrolledBack(termWrap, back, function () {
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(TERM.LIVE_FRAME);
    });
  }

  // One key for a session whose terminal is not on screen (Chat's Stop): a
  // socket for the moment it takes, closed again.
  function pressOnce(title, bytes) {
    if (title === current && tab === "agent" && ws && ws.readyState === WebSocket.OPEN) { send(bytes); return true; }
    try {
      var proto = location.protocol === "https:" ? "wss" : "ws";
      var once = new WebSocket(proto + "://" + location.host + "/api/instances/" + encodeURIComponent(title) + "/terminal");
      once.onopen = function () {
        try { once.send(bytes); } catch (e) {}
        setTimeout(function () { try { once.close(); } catch (e) {} }, 400);
      };
      once.onerror = function () { try { once.close(); } catch (e) {} };
      return true;
    } catch (e) { return false; }
  }

  function connect() {
    if (!current) return;
    if (!termOnScreen()) return;
    if (agentAsleep(current)) { awaitingReady = current; setStatus(ASLEEP_LINE); return; }
    // Flock: the socket goes only to the session on screen (socketFor), never
    // from Home — the rule verify/check_flock_nav.mjs checks.
    if (flock.on && FL.socketFor(flock.state, flockList()) !== current) return;
    closedByUs = false;
    var path = tab === "shell" ? "/shell" : "/terminal";
    var proto = location.protocol === "https:" ? "wss" : "ws";
    var sock = new WebSocket(
      proto + "://" + location.host +
      "/api/instances/" + encodeURIComponent(current) + path
    );
    sock.binaryType = "arraybuffer";
    ws = sock;

    sock.onopen = function () { setStatus(""); doFit(); };
    sock.onmessage = function (ev) {
      if (typeof ev.data === "string") {
        try {
          var j = JSON.parse(ev.data);
          if (j && j.type === "error") { setStatus(j.message || "error"); return; }
          // Scrolled back in tmux (core/scroll_back.py): say so, with the way back.
          var back = TERM ? TERM.scrollFrame(j) : null;
          if (back !== null) {
            var bar = function () { if (sock === ws) scrolledBack(back); };
            if (sock === ws && !termLater("scrolled-back", bar)) bar();
            return;
          }
        } catch (e) { termWrite(sock, ev.data); }
      } else {
        termWrite(sock, new Uint8Array(ev.data));
      }
    };
    sock.onclose = function (ev) {
      if (closedByUs || sock !== ws) return;
      scrolledBack(false);
      // Auth gate rejected us (cookie expired) — reload to the sign-in page.
      if (ev && ev.code === 4401) { location.reload(); return; }
      // Backend reboots a dead agent session on reconnect, so retry — except
      // when the instance / workspace is truly gone.
      if (ev && (ev.code === 4404 || ev.code === 4409)) {
        // A peer's row: they withdrew it — said plainly, not as an error.
        setStatus(ev.code === 4404 ? (isPeerRow(currentInst()) ? "no longer shared" : "session gone") : "workspace gone");
        return;
      }
      // Paused (the pause just landed, or the list is a tick behind): no
      // retry loop — wait for Resume; the poll tick attaches after it.
      if (ev && ev.code === PAUSED_CLOSE) {
        awaitingReady = current;
        setStatus(PAUSED_LINE);
        return;
      }
      setStatus(pollFails >= 2 ? UNREACHABLE : "reconnecting…");
      setTimeout(function () { if (!closedByUs && sock === ws) connect(); }, 2500);
    };
    sock.onerror = function () { setStatus(pollFails >= 2 ? UNREACHABLE : "connection error"); };
  }

  // Switch the displayed session (or tab) without leaking the old terminal.
  function select(title) {
    flockFollow(title);
    // A session's page: Home, if it had stepped aside, stays aside.
    if (window.MindFlockThread && window.MindFlockThread.forget) window.MindFlockThread.forget();
    if (title === current && term) return;
    disconnect();
    flock.fromCard = "";
    if (fileIsOpen()) fileClose();   // the whole file was this session's
    if (current && title && title !== current) previousSel = current;
    current = title;
    awaitingReady = "";          // a new selection supersedes a provisioning wait
    setCtrl(false);
    if (term) { disposeTerm(term); term = null; }
    termHost.innerHTML = "";
    updateDot();
    readerSyncBtn();
    if (!title) { emptyEl.classList.remove("hidden"); setStatus(""); return; }
    emptyEl.classList.add("hidden");
    try { localStorage.setItem("cs_mobile_last", title); } catch (e) {}
    // A peer's row has only its agent: no Terminal (an unsandboxed shell on
    // their machine) and no Diff (their machine answers 409 for it).
    if (isPeerRow(instByTitle(title)) && view !== "agent") {
      view = tab = "agent";
      document.querySelectorAll(".tab").forEach(function (b) {
        b.classList.toggle("active", b.dataset.tab === "agent");
      });
      diffWrap.classList.add("hidden");
      termWrap.classList.remove("hidden");
      document.getElementById("composer").classList.remove("hidden");
      document.getElementById("keys").classList.remove("hidden");
    }
    buildTerm();
    fitSoon();
    // THE LOADING GUARD. Attaching to an instance whose workspace is still
    // being made gets the socket closed with 4409, which onclose treats as
    // terminal ("workspace gone", no reconnect) — and nothing ever retried it:
    // select() early-returns on the same title, re-picking the current option
    // fires no `change` event, and renderPicker only re-selects when poll's
    // signature moves (attnRank does not move when a status leaves "loading").
    // The phone was left on a permanently blank terminal for the session it had
    // just created. So wait, visibly, and let a poll tick attach.
    if (isLoading(title)) {
      awaitingReady = title;
      setStatus("starting " + nameOf(title) + " — setting up the workspace…");
    } else if (agentPaused(title)) {
      // The shell tab still attaches: Pause stops only the agent.
      awaitingReady = title;
      setStatus(PAUSED_LINE);
    } else {
      connect();
    }
    updateActions();
    updatePlanCard();
    updateFlightCard();
    updateVerifyCard();
    updateSetupCard();
    voiceOnSelect(title);
    if (view === "diff") loadDiff();
    flockSelected(title);
    smartKeysSync();
  }

  function switchTab(next) {
    if (next === "chat") { flockTab("chat"); return; }
    if (flock.on && reader.open && reader.embedded) readerClose(true);
    if (next === view) { flockMark(); return; }
    view = next;
    document.querySelectorAll(".tab").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === next);
    });
    // The Diff panel takes the terminal's place; the compose box and key bar go
    // with it (there is nothing to type at) but the git action bar stays — the
    // whole point of reading the diff on a phone is deciding whether to push it.
    var isDiff = next === "diff";
    if (!isDiff && fileIsOpen()) fileClose();
    diffWrap.classList.toggle("hidden", !isDiff);
    termWrap.classList.toggle("hidden", isDiff);
    document.getElementById("composer").classList.toggle("hidden", isDiff);
    document.getElementById("keys").classList.toggle("hidden", isDiff);
    smartKeysSync();
    if (isDiff) { termSocketSync(); loadDiff(); return; }
    // Coming back from Diff to the terminal it was showing: attach again
    // (it let go behind Diff) and re-fit into the space it got back.
    if (next === tab) { termSocketSync(); fitSoon(); return; }
    tab = next;
    // Rebuild the terminal against the other tmux session of the same instance.
    var t = current; current = null; select(t);
  }

  function setStatus(msg) {
    // An explicit status supersedes a pending flashStatus clear. Without this,
    // the "starting X…" flash fired at create time wiped (at +2500ms) the
    // provisioning line select() puts up a second later for that same session,
    // and the phone was left on a blank black terminal with no message at all.
    if (statusFlashTimer) { clearTimeout(statusFlashTimer); statusFlashTimer = null; }
    if (flock.on && flock.state.screen === "session") flockToast(msg);
    if (!msg) { statusEl.classList.add("hidden"); statusEl.textContent = ""; return; }
    // The toast lives inside whichever panel is on screen — parked in the
    // terminal wrap it would be display:none along with it under the Diff tab,
    // which is exactly where "pushed" / "merge failed" needs to be readable.
    // Flock's Home has no terminal to carry it: the line is Home's note.
    if (flock.on && flock.state.screen === "home") flockNote(msg);
    var host = view === "diff" ? diffWrap : termWrap;
    if (statusEl.parentNode !== host) host.appendChild(statusEl);
    statusEl.textContent = msg;
    statusEl.classList.remove("hidden");
  }

  function setCtrl(on) {
    ctrlActive = on;
    if (KEYS) { if (on) KEYS.setCtrl(true); else KEYS.resetMods(); return; }
    if (ctrlBtn) ctrlBtn.classList.toggle("on", on);
  }

  // --- session list polling ------------------------------------------------
  // POST /api/instances registers the instance as Loading and answers 202
  // BEFORE the worktree exists; GET /api/instances lists it on the very next
  // poll. So "is there a row" is not "is there a PTY" — this is how select()
  // tells the two apart.
  function statusOf(title) {
    for (var i = 0; i < instances.length; i++)
      if (instances[i].title === title) return instances[i].status || "";
    return "";
  }
  function isLoading(title) {
    return statusOf(title) === "loading";
  }
  // A paused session's AGENT tab has nothing to attach to until Resume.
  function agentPaused(title) {
    return tab !== "shell" && statusOf(title) === "paused";
  }
  // A sleeping session's AGENT tab waits for your next message (ASLEEP_LINE).
  function agentAsleep(title) {
    var inst = tab !== "shell" ? instByTitle(title) : null;
    return !!(inst && inst.sleeping && inst.status !== "paused");
  }
  // What a session is CALLED: the server's `name` (the rename, else the label
  // the desktop rail shows), else the title. Display only — every route below
  // is still addressed by `title`.
  // When another computer has a session of the same name, the computer
  // goes beside it ("acme-api on mac-mini", "acme-api on this computer"):
  // a toast or a card must say which one it means.
  function nameOf(title) {
    for (var i = 0; i < instances.length; i++)
      if (instances[i].title === title) {
        var inst = instances[i];
        return rowName(inst) + (nameShared(inst, instances) ? " on " + computerOf(inst) : "");
      }
    return title;
  }
  // (pure: tests run it under node)
  function computerOf(inst) {
    return inst && inst.device ? (inst.device_label || inst.device) : "this computer";
  }
  // Whether a row on another computer is called what `inst` is called.
  function nameShared(inst, rows) {
    var name = rowName(inst), dev = (inst && inst.device) || "";
    for (var i = 0; i < (rows || []).length; i++) {
      var r = rows[i];
      if (r === inst || r.title === inst.title || ((r.device || "") === dev)) continue;
      if (rowName(r) === name) return true;
    }
    return false;
  }
  // A row's name: the rename, else (a peer's row) the sharer's own name for
  // it — never the raw "<peer>::<title>".
  function rowName(inst) {
    return inst.name || inst.display_title || inst.title;
  }

  // A session someone shared with you over a peer link (docs/peer-link.md
  // "Shared sessions"): "<peer>::<title>", listed like another device's row
  // and opened the same way — its terminal is the usual
  // /api/instances/<row>/terminal, bridged over the link by this server.
  // Everything else on it (commit, push, the Terminal tab, close, delete…)
  // is the sharer's: hidden here as the rail hides it (`peer_share`).
  function isPeerRow(inst) {
    return !!(inst && inst.remote_peer);
  }
  function peerWho(inst) {
    return inst.device_label || inst.device || "them";
  }
  function peerModeWords(inst) {
    return inst.peer_mode === "gated" ? "gated to its folder" : "full join";
  }

  // The `?s=` deep link a notification taps through to. On the shared phone
  // link (one URL that whichever of your devices is up answers) it names the
  // session as "<device>::<title>" — how every OTHER device lists it — so
  // the device that owns it has to strip its own prefix back off, which needs
  // to know which device it is: the public hello says.
  var deepLink = new URLSearchParams(location.search).get("s");
  // &no=1 on that link: the push's No… button (mobile_announce.click_for).
  var deepNote = !!deepLink && new URLSearchParams(location.search).get("no") === "1";
  // The same address is where a session open here is said (flockAddress):
  // a reload of it (a phone waking a tab) finds its own entry, marked, and
  // reopens on that session and tab, with no ask sheet and no new entry.
  var flockRestore = deepLink && !deepNote && history.state && history.state.mfFlock === "session" ? history.state : null;
  var selfDevice = null; // null = not known yet
  function resolveDeepLink(s, titles) {
    if (!s) return null;
    if (titles.indexOf(s) >= 0) return s;
    var i = s.indexOf("::");
    if (i > 0 && selfDevice && s.slice(0, i) === selfDevice) {
      var bare = s.slice(i + 2);
      if (titles.indexOf(bare) >= 0) return bare;
    }
    return null;
  }
  if (deepLink && deepLink.indexOf("::") > 0) {
    fetch("/api/remote/hello")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        selfDevice = (j && j.device) || "";
        // The first render may have beaten us here and fallen back to another
        // session — the link names THIS device's, so take it now.
        var titles = instances.map(function (x) { return x.title; });
        var t = resolveDeepLink(deepLink, titles);
        if (t && t !== current && !(deepNote && flock.v1 && window.MindFlockStack)) select(t);
      })
      .catch(function () { selfDevice = ""; });
  }

  // The Sessions sheet's rows, rebuilt whenever poll's signature moves (a
  // title, its attention rank or its state word changed). Each row reads like
  // the rail's: a tone dot, the name, the state word, the repo — and a ⋯ (or a
  // long press) for that session's actions.
  function renderPicker() {
    if (window.MindFlockPress && window.MindFlockPress.hold("picker", renderPicker)) return;
    var prev = current;
    renderRows();
    if (!instances.length) {
      // UNCONDITIONALLY, not `if (prev)`. The placeholder starts hidden in the
      // markup and select(null) is the only thing that reveals it, so guarding
      // this on a previous selection meant a phone that opened /m with no
      // sessions at all — the first-run case — showed a blank black rectangle
      // and never the "No sessions yet" line. It only ever appeared after the
      // LAST session was closed while you were looking at it. Harmless to
      // repeat: with no websocket and no terminal, select(null) is three
      // no-ops and a classList change. Now that the placeholder is the button
      // that starts a session, this is the difference between a usable
      // first-run phone and a dead end.
      select(null);
      return;
    }
    // O1: attention-first — sessions that need the human sort to the top, the
    // same order the bell lists them in, so triage works without a sidebar.
    renderRows();
    // Flock: Home is the landing. Nothing opens by itself except the ?s= link
    // a notification tapped through; a session that went away while open
    // sends its screen Home (flockPolled).
    if (flock.on) { flockPolled(); return; }
    // Keep the current selection if it still exists; else pick a sensible one.
    var titles = instances.map(function (i) { return i.title; });
    var want = prev && titles.indexOf(prev) >= 0 ? prev : null;
    if (!want) {
      var saved = null;
      try { saved = localStorage.getItem("cs_mobile_last"); } catch (e) {}
      var qs = resolveDeepLink(deepLink, titles);
      want = qs ? qs
           : (saved && titles.indexOf(saved) >= 0) ? saved
           : titles[0];
    }
    if (want !== current) select(want);
  }

  // The rows are numbered 1, 2, … top to bottom, and rowOrder is that order:
  // what "session two" means by voice. While the sheet is open the order
  // holds (a row that changes state does not jump under the finger or the
  // number just read); a new session goes to the end, a closed one drops
  // out. Closed, the next render sorts afresh.
  var rowOrder = [];
  function renderRows() {
    // A Not verified… note being typed under a row keeps its focus across the
    // redraw (its words are kept in verifyDrafts).
    var typing = document.activeElement;
    var typingPlan = typing && typing.classList && typing.classList.contains("vc-note")
      ? typing.getAttribute("data-plan") : null;
    sessionListEl.innerHTML = "";
    var ranked = instances.slice().sort(function (a, b) {
      return attnRank(a) - attnRank(b);
    });
    // A peer's shared rows go last, one group per peer (first seen first),
    // under their name — the rail's grouping.
    var peerDevs = [];
    ranked.forEach(function (inst) {
      if (isPeerRow(inst) && peerDevs.indexOf(inst.device) < 0) peerDevs.push(inst.device);
    });
    var sorted = ranked.filter(function (inst) { return !isPeerRow(inst); });
    peerDevs.forEach(function (dev) {
      sorted = sorted.concat(ranked.filter(function (inst) { return isPeerRow(inst) && inst.device === dev; }));
    });
    sorted = sorted.map(function (inst) { return inst.title; });
    var open = !!sessionsSheet && !sessionsSheet.classList.contains("hidden");
    if (open && rowOrder.length) {
      var kept = rowOrder.filter(function (t) { return sorted.indexOf(t) >= 0; });
      rowOrder = kept.concat(sorted.filter(function (t) { return kept.indexOf(t) < 0; }));
    } else {
      rowOrder = sorted;
    }
    if (!instances.length) {
      sessionListEl.appendChild(folderNote("No open sessions."));
      return;
    }
    var lastGroup = "";
    rowOrder.forEach(function (title, i) {
      var row = sessionRow(instByTitle(title));
      var inst = instByTitle(title);
      var group = isPeerRow(inst) ? inst.device : "";
      if (group && group !== lastGroup) sessionListEl.appendChild(peerGroupHead(inst));
      lastGroup = group;
      var main = row.querySelector(".sess-main");
      var num = document.createElement("span");
      num.className = "sess-num";
      num.textContent = String(i + 1);
      num.setAttribute("aria-hidden", "true");
      main.insertBefore(num, main.firstChild);
      sessionListEl.appendChild(row);
      // A verify waiting on you: your steps and the two answers, right under
      // its row — the bell's Confirm verified row, on the phone.
      var vc = isPeerRow(inst) ? null : verifyConfirmEl(inst);
      if (vc) {
        var wrap = document.createElement("div");
        wrap.className = "approve-card sess-verify";
        wrap.appendChild(vc);
        sessionListEl.appendChild(wrap);
      }
    });
    if (typingPlan !== null) {
      sessionListEl.querySelectorAll(".vc-note").forEach(function (el) {
        if (el.getAttribute("data-plan") === typingPlan) el.focus();
      });
    }
  }

  // "Erik · shared with you" over a peer's rows.
  function peerGroupHead(inst) {
    var h = document.createElement("div");
    h.className = "sess-group sess-group-peer";
    h.textContent = peerWho(inst) + " · shared with you";
    h.title = "Sessions " + peerWho(inst) + " shares with you over a peer link — they run on their machine";
    return h;
  }

  // How long a press must be held to count as a long press (and not a tap).
  var LONG_PRESS_MS = 500;

  // "from tripwire-send on EthanLaptop2026 · closes in 9 min", or "".
  function originRowText(inst) {
    var o = inst && inst.origin;
    if (!o || !o.label) return "";
    var ac = inst.auto_close;
    var out = "↳ " + o.label;
    if (o.by === "agent" && ac && !ac.keep_open && ac.closes_at) {
      var mins = Math.max(0, Math.ceil((ac.closes_at * 1000 - Date.now()) / 60000));
      out += " · " + (mins ? "closes in " + mins + " min" : "closes now");
    }
    return out;
  }

  function sessionRow(inst) {
    var title = inst.title;
    var ss = sessionState(inst);
    var row = document.createElement("div");
    row.className = "sess-row" + (title === current ? " current" : "") + (isPeerRow(inst) ? " sess-peer" : "");
    row.setAttribute("data-title", title);
    var main = document.createElement("button");
    main.type = "button";
    main.className = "sess-main";
    var dot = document.createElement("span");
    dot.className = "dot " + attnMark(inst) + " st-" + ss.state;
    var text = document.createElement("span");
    text.className = "sess-text";
    // textContent throughout: titles and repo names are the user's own strings.
    var name = document.createElement("span");
    name.className = "sess-name";
    name.textContent = inst.name || title;
    // A peer's row carries no rename here: the sharer's own name for it.
    if (isPeerRow(inst)) name.textContent = rowName(inst);
    var sub = document.createElement("span");
    sub.className = "sess-sub";
    var word = document.createElement("span");
    word.className = "sess-state tone-" + ss.tone;
    // A halted route's word names its stop here ("Halted at CI checks"); the
    // full reason is its tooltip.
    // A route paused at its halt point says so, and what moves it on.
    var haltPoint = ss.reason === "flight_paused";
    word.textContent = ss.reason === "flight_halted" ? haltedWords(inst) : haltPoint ? pausedAtWords(inst) : ss.label;
    if (ss.reason === "flight_halted" || haltPoint) word.title = ss.hint;
    sub.appendChild(word);
    var lastTurn = turnEndWords(inst);
    if (lastTurn) {
      // Stop all (or a Pause) waits for this turn to end: said, never a bare
      // "Working" (newcomer judge 10, finding 3); ⋯ offers Stop it now.
      var te = document.createElement("span");
      te.className = "sess-turn-end";
      te.textContent = " · " + lastTurn;
      sub.appendChild(te);
    }
    if (needsYouKind(inst) === "halted" && ss.reason !== "flight_halted") {
      // A halted route needs you whatever the agent does (lib/needsYou.ts) —
      // said beside a state that outranks it (a failed setup).
      var halt = document.createElement("span");
      halt.className = "sess-state sess-halted tone-broken";
      halt.textContent = haltedWords(inst);
      sub.appendChild(document.createTextNode(" "));
      sub.appendChild(halt);
    }
    var heldW = heldWords(inst, ss);
    if (heldW) {
      // The route runs but its stop waits on this agent (offline / at its
      // limit): said beside the state, never as work going on (round 5,
      // lib/flightDiagram.ts heldMark).
      var held = document.createElement("span");
      held.className = "sess-state sess-held tone-waiting";
      held.textContent = heldW;
      sub.appendChild(document.createTextNode(" "));
      sub.appendChild(held);
    }
    var rz = rzChip(inst);
    if (rz) {
      var chip = document.createElement("span");
      chip.className = "rz-chip " + rz.cls;
      chip.textContent = rz.label;
      chip.title = rz.title;
      chip.setAttribute("aria-label", rz.title);
      sub.appendChild(document.createTextNode(" "));
      sub.appendChild(chip);
    }
    // A peer's row says how you are in it (the mode), not their folder.
    if (isPeerRow(inst)) sub.appendChild(document.createTextNode("  ·  " + peerModeWords(inst)));
    else if (inst.repo) sub.appendChild(document.createTextNode("  ·  " + inst.repo));
    text.appendChild(name);
    text.appendChild(sub);
    // What it asks, under the state word: the Question chip says THAT it
    // asks, this line says what (a tap opens the ask sheet over it).
    var askLine = askRowText(inst);
    if (askLine) {
      var q = document.createElement("span");
      q.className = "sess-ask";
      q.textContent = askLine;
      text.appendChild(q);
    }
    // Started from another of your devices (core.remote_origin): where from
    // — "from tripwire-send on EthanLaptop2026" — and when it closes itself.
    var originLine = originRowText(inst);
    if (originLine) {
      var o = document.createElement("span");
      o.className = "sess-origin";
      o.textContent = originLine;
      text.appendChild(o);
    }
    main.appendChild(dot);
    main.appendChild(text);
    var more = document.createElement("button");
    more.type = "button";
    more.className = "sess-more";
    more.textContent = "⋯";
    more.setAttribute("aria-label", "Actions for " + nameOf(title));
    more.addEventListener("click", function () { openActSheet(title); });
    // Long press = ⋯. A timer rather than `contextmenu` alone: iOS Safari never
    // fires contextmenu for a touch, Android Chrome does — both are wired, and
    // `pressed` stops the click that follows the release from also opening the
    // session.
    var timer = null, pressed = false, x0 = 0, y0 = 0;
    function cancelPress() { if (timer) { clearTimeout(timer); timer = null; } }
    main.addEventListener("pointerdown", function (ev) {
      pressed = false;
      x0 = ev.clientX; y0 = ev.clientY;
      cancelPress();
      timer = setTimeout(function () {
        timer = null;
        pressed = true;
        openActSheet(title);
      }, LONG_PRESS_MS);
    });
    main.addEventListener("pointermove", function (ev) {
      if (Math.abs(ev.clientX - x0) > 10 || Math.abs(ev.clientY - y0) > 10) cancelPress();
    });
    main.addEventListener("pointerup", cancelPress);
    main.addEventListener("pointercancel", cancelPress);
    main.addEventListener("contextmenu", function (ev) {
      ev.preventDefault();
      cancelPress();
      if (!pressed) { pressed = true; openActSheet(title); }
    });
    main.addEventListener("click", function () {
      if (pressed) { pressed = false; return; }
      closeSheet(sessionsSheet);
      select(title);
      askOpenFor(title, "row");   // asking → its sheet, over the session
    });
    row.appendChild(main);
    row.appendChild(more);
    return row;
  }

  // The header: the dot and the chip are painted from the SAME state object,
  // the way the rail paints a row's dot and chip (sessionState.ts).
  function updateDot() {
    var inst = currentInst();
    pickerTitleEl.textContent = current ? nameOf(current)
      : instances.length ? "Sessions" : listLoaded ? "no sessions" : "Loading sessions…";
    if (!inst) {
      dotEl.className = "dot tone-muted";
      stateChipEl.classList.add("hidden");
      pickerLineSync(null);
      return;
    }
    var ss = sessionState(inst);
    dotEl.className = "dot tone-" + ss.tone + " st-" + ss.state;
    dotEl.title = ss.hint || ss.label;
    stateChipEl.textContent = flock.on ? flockLabelOf(inst, ss) : ss.label;
    stateChipEl.className = "state-chip tone-" + ss.tone;
    stateChipEl.title = ss.hint || "";
    pickerLineSync(inst);
  }
  // Under the name: where the session runs when that is not this computer
  // ("on OtherBox", or whose a peer's session is), and what it is for — the
  // row's `purpose` (written by the server from its task: purpose_source
  // "model" or "prompt"). A row without either shows the state word alone.
  var pickerWhereEl = document.getElementById("picker-where");
  var pickerPurposeEl = document.getElementById("picker-purpose");
  function pickerLineSync(inst) {
    if (!pickerWhereEl || !pickerPurposeEl) return;
    var t = pickerLine(inst);
    pickerWhereEl.textContent = t.where;
    pickerWhereEl.classList.toggle("hidden", !t.where);
    pickerPurposeEl.textContent = t.purpose;
    pickerPurposeEl.classList.toggle("hidden", !t.purpose);
    pickerPurposeEl.title = t.purpose;
  }
  // (pure: tests run it under node)
  function pickerLine(inst) {
    if (!inst) return { where: "", purpose: "" };
    var where = isPeerRow(inst) ? peerWho(inst) + "'s session"
      : inst.device ? "on " + (inst.device_label || inst.device)
      : (typeof instances !== "undefined" && nameShared(inst, instances)) ? "on this computer" : "";
    var purpose = typeof inst.purpose === "string" ? inst.purpose.replace(/\s+/g, " ").trim() : "";
    return { where: where, purpose: purpose };
  }

  // --- git workflow actions (Commit / Push / PR / Merge) --------------------
  // The same guided flow the desktop pane header offers (lib/stage.ts
  // nextStep): each button hits the identical /api/instances/<title>/<action>
  // endpoint app.js uses, and the step recommended for the current stage is
  // highlighted so triage works from a phone.
  function currentInst() {
    for (var i = 0; i < instances.length; i++)
      if (instances[i].title === current) return instances[i];
    return null;
  }

  // Which button is the recommended next step for this stage (mirrors
  // stage.ts nextStep). null = no clear next step (busy / provisioning).
  function nextAct(inst) {
    if (!inst || inst.status === "loading" || inst.status === "paused") return null;
    if (inst.workspace_missing) return null;
    // "Back to idle" pin: the owner has said this branch's cycle is finished and
    // they are still working on it, so the recommended step is the start of the
    // ladder again — not Push/PR/Merge. Server-side (stage_reset.py), which is
    // what makes the phone and the desktop agree about it.
    if (inst.stage_reset) return "commit";
    switch (inst.stage || "agent") {
      case "agent": return "commit";
      case "interrupt": return "commit";     // re-commit after a pre-commit ✗
      case "committed": return inst.has_origin === false ? null : "push";
      case "pushed": return "pr";
      case "pr": return "merge";
      default: return null;                  // precommit (running) / provisioning
    }
  }

  function updateActions() {
    var inst = currentInst();
    // Commit / Push / PR / Merge and the Terminal / Diff tabs are the
    // owner's: none of them on a peer's shared session.
    var peer = isPeerRow(inst);
    actionsEl.classList.toggle("hidden", peer);
    document.querySelectorAll('.tab[data-tab="shell"], .tab[data-tab="diff"]').forEach(function (b) {
      b.classList.toggle("hidden", peer);
    });
    var next = peer ? null : nextAct(inst);
    actionsEl.querySelectorAll(".act").forEach(function (btn) {
      var act = btn.dataset.act;
      btn.classList.toggle("is-next", act === next);
      btn.disabled = !inst || gitBusy;
    });
    flockShipSync(inst, next);
  }

  // One git request at a time: a Push, PR, Merge or Commit turns the action
  // bar off until the server answers, so a second tap can't send it twice.
  var gitBusy = false;
  function gitInFlight(p) {
    gitBusy = true;
    updateActions();
    function settle() { gitBusy = false; updateActions(); }
    return p.then(function (v) { settle(); return v; }, function (e) { settle(); throw e; });
  }

  // POST an action endpoint, resolving the parsed JSON and rejecting with the
  // server's {error} message (same contract app.js's api() speaks). The error
  // also carries the HTTP status and the parsed body: a 409 here is a QUESTION
  // more often than a failure (a red zone, failing checks, a shared folder),
  // and the body is what says which.
  function postFor(title, action, body) {
    return fetch("/api/instances/" + encodeURIComponent(title) + "/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw apiError((j && j.error) || "request failed (" + r.status + ")", r.status, j);
        return j;
      });
    }, function () { throw unreachableError(); });
  }
  // fetch() rejects only when nothing answered, and with the browser's own
  // words ("Load failed" on iOS, "Failed to fetch" in Chrome): said instead
  // the way the desktop says it.
  function unreachableError() {
    return apiError(UNREACHABLE, 0);
  }
  // An error's line for the status bar. A bare fetch() that got no answer
  // rejects with a TypeError carrying the browser's words; say UNREACHABLE.
  function errText(err, fallback) {
    if (err && err.name === "TypeError") return UNREACHABLE;
    return (err && err.message) || fallback;
  }
  // "Couldn't answer: why" — except when nothing answered at all, where the
  // UNREACHABLE line says it whole and a prefix would only stutter.
  function failLine(prefix, why) {
    return why === UNREACHABLE ? why : prefix + ": " + why;
  }
  function postAction(action, body) {
    return postFor(current, action, body);
  }
  function apiError(msg, status, body) {
    var e = new Error(msg);
    e.status = status;
    e.body = body || {};
    return e;
  }

  // The red-zone gate's 409 (sessionActions.ts redZoneBreaches): the body's
  // `red_zone_breaches` list, or null for any other error.
  function redZoneBreaches(err) {
    if (!err || err.status !== 409) return null;
    var list = err.body && err.body.red_zone_breaches;
    return Array.isArray(list) && list.length ? list : null;
  }

  // A push / PR / merge the red-zone gate blocked, explained in the desktop's
  // words (sessionActions.ts offerRedZoneOverride), with the same "<verb>
  // anyway" that re-sends past the gate for this one action.
  function explainRedZone(title, verb, breaches, retry) {
    var n = breaches.length;
    var shown = breaches.slice(0, 5).map(function (b) {
      return b.path + (b.pattern && b.pattern !== b.path ? " (" + b.pattern + ")" : "");
    }).join(" · ");
    var green = breaches.every(function (b) { return b.kind === "green"; });
    askSheet(
      green ? verb + " blocked — changes outside the green zone" : verb + " blocked — red zone changed",
      nameOf(title) + " changed " + n + " " +
        (green ? "file" + (n === 1 ? "" : "s") + " outside its scope" : "protected file" + (n === 1 ? "" : "s")) +
        ": " + shown + (n > 5 ? " · and " + (n - 5) + " more" : "") +
        ". Revert them (the agent can: “revert your changes to …”), or " +
        verb.toLowerCase() + " anyway — this once.",
      retry ? verb + " anyway" : "", retry || null);
  }

  // `title` is captured at the tap and carried through every retry: a "Push
  // anyway" answered after the picker moved must push the session it was
  // asked about, not whichever one is on screen by then.
  // Push sends the work off this computer: like Merge, it asks once first
  // (T-168: "Merge and Push keep their confirming tap"). The question's
  // second tap is the push; a red zone or failing checks still ask theirs.
  function confirmPush(title) {
    title = title || current;
    if (!title || gitBusy) return;
    askSheet(
      "Push this branch?",
      nameOf(title) + "'s branch goes to its remote, off this computer.",
      "Push",
      function () { doPush(false, title); });
  }
  function doPush(force, title, overrideRz) {
    title = title || current;
    if (!title || gitBusy) return;
    flashStatus("pushing…");
    var pushBody = force ? { force: true } : {};
    if (overrideRz) pushBody.override_red_zones = true;
    gitInFlight(postFor(title, "push-branch", pushBody))
      .then(function () { flashStatus("pushed"); setTimeout(poll, 800); })
      .catch(function (err) {
        var rz = redZoneBreaches(err);
        if (rz) {
          setStatus("");
          explainRedZone(title, "Push", rz, function () { doPush(force, title, true); });
          return;
        }
        // O3 soft gate: checks haven't passed — offer an explicit override on
        // the ask sheet, exactly like the desktop pushSession flow.
        if (err.message === "checks haven't passed for this commit") {
          setStatus("");
          askSheet(
            "Push blocked — checks haven't passed",
            nameOf(title) + "'s commit has no passing check run (its state reads Checks failing). Override for this push only?",
            "Push anyway",
            function () { doPush(true, title, overrideRz); });
          return;
        }
        // An error stays up until the next action: 2.5 s is too short to
        // read git's message on a phone.
        setStatus("push failed: " + err.message);
      });
  }

  // The GitHub CLI is optional everywhere, including here. Pushing is plain
  // `git push` over whatever remote the user configured (SSH or HTTPS); only
  // opening/merging a PR needs credentials, and when the server has none it
  // answers 200 with ok:false plus a prefilled GitHub URL. So the phone shows a
  // link and a remedy, never a raw "gh is not installed" bounced back at it.
  var PR_REMEDY = "add a GitHub token in Settings → Connections → GitHub → Connect, or install the GitHub CLI";

  function doMakePr(title, overrideRz) {
    title = title || current;
    if (!title || gitBusy) return;
    flashStatus("opening PR…");
    gitInFlight(postFor(title, "make-pr", overrideRz ? { override_red_zones: true } : {}))
      .then(function (j) {
        if (j && j.ok === false) {
          if (j.compare_url) {
            window.open(j.compare_url, "_blank");
            setStatus("opened GitHub’s compare page — " + (j.message || PR_REMEDY));
          } else {
            setStatus(j.message || PR_REMEDY);
          }
          setTimeout(poll, 800);
          return;
        }
        flashStatus(j && j.note ? j.note : "PR opened");
        if (j && j.url) window.open(j.url, "_blank");
        // PR is open — restart the guided cycle, as the desktop does after
        // make-pr: the stage goes back to idle so Commit is the next step
        // again. Server-side (the ↺ route), so both screens agree.
        return postFor(title, "reset-stage", {})
          .catch(function () { /* the next push re-derives the stage anyway */ })
          .then(function () { setTimeout(poll, 800); });
      })
      .catch(function (err) {
        var rz = redZoneBreaches(err);
        if (rz) {
          setStatus("");
          explainRedZone(title, "Open PR", rz, function () { doMakePr(title, true); });
          return;
        }
        setStatus("Open PR failed: " + err.message);
      });
  }

  // Asked first on the ask sheet — a merge can't be undone from MindFlock.
  function doMerge(confirmed, title, overrideRz) {
    title = title || current;
    if (!title || gitBusy) return;
    if (!confirmed) {
      askSheet(
        "Merge this PR?",
        nameOf(title) + "'s pull request merges on GitHub — this can't be undone from MindFlock.",
        "Merge PR",
        function () { doMerge(true, title); });
      return;
    }
    flashStatus("merging…");
    gitInFlight(postFor(title, "merge-pr", overrideRz ? { override_red_zones: true } : {}))
      .then(function (j) {
        if (j && j.ok === false) {
          if (j.pr_url) {
            window.open(j.pr_url, "_blank");
            setStatus("opened the PR to merge on GitHub — " + (j.message || PR_REMEDY));
          } else {
            setStatus(j.message || PR_REMEDY);
          }
        } else {
          flashStatus("merged");
        }
        setTimeout(poll, 800);
      })
      .catch(function (err) {
        var rz = redZoneBreaches(err);
        if (rz) {
          setStatus("");
          explainRedZone(title, "Merge", rz, function () { doMerge(true, title, true); });
          return;
        }
        setStatus("merge failed: " + err.message);
      });
  }

  function openCommitSheet() {
    if (!current) return;
    commitSheet.classList.remove("hidden");
    commitText.focus();
  }
  function closeCommitSheet() {
    commitSheet.classList.add("hidden");
  }
  function submitCommit() {
    var msg = commitText.value.trim();
    if (!msg) { commitText.focus(); return; }
    if (gitBusy) return;
    closeCommitSheet();
    // The box keeps the message until the server takes the commit (doCommit):
    // a failed commit no longer loses it.
    // Watch the pre-commit hooks run: flip to the shell tab (same as the
    // desktop CommitDialog switching to the terminal before submitting).
    switchTab("shell");
    flashStatus("committing…");
    doCommit(msg, false);
  }

  // A zone breach on your OWN window is a warning with "Commit anyway", like
  // the desktop's commit card — never a block.
  function doCommit(msg, proceed) {
    var body = proceed ? { message: msg, proceed_anyway: true } : { message: msg };
    gitInFlight(postAction("commit", body))
      .then(function () {
        if (commitText.value.trim() === msg) commitText.value = "";
        flashStatus("commit started — watch the shell");
        setTimeout(poll, 800);
      })
      .catch(function (err) {
        if (err && err.status === 409 && err.body && err.body.zone_warning) {
          var hits = err.body.red_zone_breaches || [];
          setStatus("");
          askSheet(
            "Commit touches a zone",
            hits.slice(0, 5).map(function (h) { return h.path || h; }).join(" · ") +
              (hits.length > 5 ? " · and " + (hits.length - 5) + " more" : "") +
              ". Commit anyway?",
            "Commit anyway",
            function () { doCommit(msg, true); });
          return;
        }
        setStatus("commit failed: " + err.message);
      });
  }

  // --- diff panel ------------------------------------------------------------
  // The desktop Diff tab, narrowed to what a phone can show: unified only (a
  // split view needs width that isn't there) and colorized the same way
  // (lib/diff.ts parseUnifiedDiff — "@@" cyan, "+" green, "-" red). Same
  // endpoint and same two baselines the desktop offers, so the numbers here
  // match the badge over there:
  //   base=fork  everything vs the branch's fork point (committed + not)
  //   base=head  uncommitted only
  var diffBase = "fork";
  // Same localStorage key as the desktop's diff base (lib/diff.ts) — a phone is
  // a different browser, so this is just one name for one preference.
  try { diffBase = localStorage.getItem("mf_diffbase") === "head" ? "head" : "fork"; } catch (e) {}
  var diffSeq = 0;             // guards against a slow load overwriting a newer one

  // Diff text is repo content: build every line with textContent, never HTML.
  function diffNode(cls, text) {
    var d = document.createElement("div");
    d.className = cls;
    d.textContent = text;
    return d;
  }

  function diffNote(msg) {
    diffBody.innerHTML = "";
    diffBody.appendChild(diffNode("note", msg));
  }

  // One file at a time (mobile-diff.js): the head says which file, how many
  // there are and what it adds and removes; ‹ and › step; the name opens
  // the files sheet. The lines wrap, so nothing scrolls sideways.
  var diffFiles = [], diffAt = 0, diffPath = "", diffFor = "";
  var diffNameEl = document.getElementById("diff-name");
  var diffFileBtn = document.getElementById("diff-file");
  var diffPrevBtn = document.getElementById("diff-prev");
  var diffNextBtn = document.getElementById("diff-next");
  var diffSheet = document.getElementById("diff-sheet");
  var diffFilesEl = document.getElementById("diff-files");

  function diffCounts(box, added, removed) {
    box.appendChild(diffNode("add", "+" + (added || 0)));
    box.appendChild(document.createTextNode(" "));
    box.appendChild(diffNode("del", "\u2212" + (removed || 0)));
    Array.prototype.forEach.call(box.querySelectorAll(".add, .del"), function (n) { n.style.display = "inline"; });
  }
  function diffHead(empty) {
    var n = diffFiles.length, f = diffFiles[diffAt] || null;
    diffNameEl.textContent = f ? (DF.baseName(f.path) || "Changes") : (empty || "");
    diffStat.innerHTML = "";
    var of = f ? DF.counter(diffAt, n) : "";
    if (f) {
      if (of) diffStat.appendChild(diffNode("df-of", of + " \u00b7 "));
      diffCounts(diffStat, f.added, f.removed);
      diffStat.firstChild.style.display = "inline";
    }
    diffFileBtn.title = f ? f.path : "";
    diffFileBtn.setAttribute("aria-label", f
      ? f.path + (of ? ", file " + of : "") + ", " + f.added + " added, " + f.removed + " removed: all files"
      : "Files");
    diffPrevBtn.disabled = !f || diffAt <= 0;
    diffNextBtn.disabled = !f || diffAt >= n - 1;
    diffPrevBtn.classList.toggle("mt-none", n <= 1);
    diffNextBtn.classList.toggle("mt-none", n <= 1);
  }
  function showDiffFile(i) {
    diffAt = DF.step(i, diffFiles.length, 0);
    var f = diffFiles[diffAt];
    diffPath = f ? f.path : "";
    var frag = document.createDocumentFragment();
    if (f && f.path && !f.deleted && fileEls.view) {
      // One tap to the whole file, at this file's first change (a deleted
      // file has none to read).
      var open = document.createElement("button");
      open.type = "button";
      open.className = "df-open";
      open.textContent = "Read the whole file";
      var at = DF.firstLine(f);
      open.addEventListener("click", function () { phoneFile(f.path, at); });
      frag.appendChild(open);
    }
    if (f) {
      f.lines.forEach(function (ln) { frag.appendChild(diffNode("dl " + ln.cls, ln.text)); });
      if (f.more) frag.appendChild(diffNode("note", "\u2026 " + f.more + " more lines in this file. Read the rest on your computer."));
    }
    diffBody.innerHTML = "";
    diffBody.appendChild(frag);
    diffBody.scrollTop = 0;
    diffHead();
  }
  function renderDiff(content) {
    diffFiles = DF.parse(content);
    showDiffFile(DF.keep(diffFiles, diffPath, diffAt));
  }
  function diffNoteHead(msg, head) {
    diffFiles = [];
    diffHead(head || "");
    diffNote(msg);
  }
  function openDiffFiles() {
    diffFilesEl.innerHTML = "";
    var title = diffSheet.querySelector(".sheet-title");
    var add = 0, del = 0;
    diffFiles.forEach(function (f) { add += f.added; del += f.removed; });
    title.textContent = diffFiles.length === 1 ? "1 file" : diffFiles.length + " files";
    if (diffFiles.length) {
      title.appendChild(document.createTextNode(" \u00b7 "));
      var tot = document.createElement("span");
      tot.className = "df-n";
      diffCounts(tot, add, del);
      title.appendChild(tot);
    }
    title.appendChild(document.createTextNode(diffBase === "head" ? " \u00b7 uncommitted" : ""));
    if (!diffFiles.length) diffFilesEl.appendChild(diffNode("note", diffBase === "head" ? "No uncommitted changes." : "No changes on this branch yet."));
    diffFiles.forEach(function (f, i) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "df-row";
      if (i === diffAt) b.setAttribute("aria-current", "true");
      var name = document.createElement("span");
      name.className = "df-path";
      name.textContent = f.path || "Changes";
      var nums = document.createElement("span");
      nums.className = "df-n";
      diffCounts(nums, f.added, f.removed);
      b.appendChild(name);
      b.appendChild(nums);
      b.addEventListener("click", function () { closeSheet(diffSheet); showDiffFile(i); });
      diffFilesEl.appendChild(b);
    });
    setDiffBaseLabel();
    openSheet(diffSheet);
  }

  function loadDiff() {
    if (view !== "diff") return;
    if (fileIsOpen()) fileClose();
    if (!current) { diffNoteHead("No session selected."); return; }
    var seq = ++diffSeq;
    var title = current;
    // Another session's diff starts at its first file.
    if (title !== diffFor) { diffFor = title; diffAt = 0; diffPath = ""; }
    // Clears the last diff too: a new session or base must not show the old
    // one under its heading while this loads.
    diffNoteHead("Loading diff…");
    fetch("/api/instances/" + encodeURIComponent(title) + "/diff?base=" + diffBase)
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.error) || "diff failed (" + r.status + ")");
          return j;
        });
      })
      .then(function (j) {
        if (seq !== diffSeq) return;   // a newer load (or session) won
        // Landing while a finger is down (on ‹ ›, the name, a Files row):
        // drawn when the press ends (mobile-press.js).
        if (window.MindFlockPress && window.MindFlockPress.hold("diff", function () { landDiff(seq, j); })) return;
        landDiff(seq, j);
      })
      .catch(function (err) {
        if (seq !== diffSeq) return;
        if (window.MindFlockPress && window.MindFlockPress.hold("diff", function () { landDiff(seq, null, err); })) return;
        landDiff(seq, null, err);
      });
  }
  function landDiff(seq, j, err) {
    if (seq !== diffSeq) return;
    if (!j) { diffNoteHead(errText(err, "could not load the diff")); return; }
    if (j.error) { diffNoteHead(j.error); return; }
    if (!(j.content || "").trim()) {
      diffNoteHead(diffBase === "head"
        ? "No uncommitted changes."
        : "No changes on this branch yet.", "No changes");
      return;
    }
    renderDiff(j.content);
  }

  // --- the whole file, read and found in (from the diff) --------------------
  // The desktop's file view (components/files/FileView) on a phone: a file's
  // whole text, found in, gone to a line, and found across the workspace —
  // no edit (a small screen is no place to change code; the desktop and
  // "Open in my editor" are). One tap on a diff file's "Read the whole
  // file" opens it at that file's first change, over the diff (#file-view,
  // a layer like a sheet: the phone's Back or its ‹ closes it, and the diff
  // under it, the same file, was never redrawn). Each line wraps under its
  // own number, so nothing scrolls sideways; a long file is drawn a block of
  // lines at a time as it nears the screen. Repo text is set with
  // textContent only.
  var FILE_CHUNK = 400;
  var FILE_LINE_PX = 18;
  var fileSeq = 0;
  var fileEls = {
    view: document.getElementById("file-view"), back: document.getElementById("file-back"),
    name: document.getElementById("file-name"), find: document.getElementById("file-find"),
    count: document.getElementById("file-count"), next: document.getElementById("file-next"),
    go: document.getElementById("file-goto"), ws: document.getElementById("file-ws"),
    results: document.getElementById("file-results"), body: document.getElementById("file-body"),
  };
  var fileNow = { title: "", lines: [], chunks: [], hits: [], at: -1, io: null };

  function phoneFetch(url) {
    return fetch(url).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error((j && j.error) || "failed (" + r.status + ")");
        return j;
      });
    });
  }
  // What lands while a finger is down waits for the press (mobile-press.js).
  function fileLater(name, draw) {
    if (window.MindFlockPress && window.MindFlockPress.hold(name, draw)) return;
    draw();
  }
  function fileIsOpen() {
    // (select() may run before this part of the page has been read)
    return !!(fileEls && fileEls.view) && !fileEls.view.classList.contains("hidden");
  }

  function phoneFile(path, line) {
    if (!current || !path || !fileEls.view) return;
    var title = current;
    var seq = ++fileSeq;
    fileOpen(path);
    fileNote("Opening " + path + "\u2026");
    phoneFetch("/api/instances/" + encodeURIComponent(title) + "/file?path=" + encodeURIComponent(path))
      .then(function (d) {
        fileLater("file", function () {
          if (seq === fileSeq && title === current && fileIsOpen()) fileRender(title, d, line || 1);
        });
      })
      .catch(function (err) {
        fileLater("file", function () {
          if (seq === fileSeq && fileIsOpen()) fileNote(errText(err, "could not open the file"));
        });
      });
  }
  function fileOpen(path) {
    fileEls.name.textContent = path;
    fileEls.find.value = "";
    fileEls.count.textContent = "";
    fileEls.go.value = "";
    fileEls.results.innerHTML = "";
    diffWrap.classList.add("file-open");
    fileEls.view.classList.remove("hidden");
  }
  function fileClose() {
    if (!fileEls.view) return;
    fileSeq++;
    if (fileNow.io) fileNow.io.disconnect();
    fileNow = { title: "", lines: [], chunks: [], hits: [], at: -1, io: null };
    fileEls.body.innerHTML = "";
    fileEls.results.innerHTML = "";
    fileEls.view.classList.add("hidden");
    diffWrap.classList.remove("file-open");
  }
  function fileNote(msg) {
    if (fileNow.io) fileNow.io.disconnect();
    fileNow = { title: "", lines: [], chunks: [], hits: [], at: -1, io: null };
    fileEls.body.innerHTML = "";
    fileEls.body.appendChild(diffNode("note", msg));
  }
  function fileRender(title, d, line) {
    fileEls.name.textContent = d.path;
    if (d.text == null) { fileNote(d.binary ? "This is not a text file." : "This file is too big to show here."); return; }
    var lines = d.text.replace(/\r\n/g, "\n").split("\n");
    if (lines.length && lines[lines.length - 1] === "") lines.pop();
    if (!lines.length) { fileNote("This file is empty."); return; }
    fileEls.body.innerHTML = "";
    var io = typeof IntersectionObserver === "function"
      ? new IntersectionObserver(function (seen) {
          seen.forEach(function (e) { if (e.isIntersecting) fileFill(e.target); });
        }, { root: fileEls.body, rootMargin: "1500px 0px" })
      : null;
    fileNow = { title: title, lines: lines, chunks: [], hits: [], at: -1, io: io };
    fileEls.body.style.setProperty("--gut", String(lines.length).length + 1 + "ch");
    for (var from = 0; from < lines.length; from += FILE_CHUNK) {
      var c = document.createElement("div");
      c.className = "fl-chunk";
      c.dataset.from = String(from);
      c.style.minHeight = Math.min(FILE_CHUNK, lines.length - from) * FILE_LINE_PX + "px";
      fileEls.body.appendChild(c);
      fileNow.chunks.push(c);
      if (io) io.observe(c); else fileFill(c);
    }
    fileEls.body.scrollTop = 0;
    if (line > 1) fileShow(line);
  }
  // A block of lines, drawn the first time it nears the screen.
  function fileFill(c) {
    if (c.dataset.done) return;
    c.dataset.done = "1";
    var from = +c.dataset.from, to = Math.min(from + FILE_CHUNK, fileNow.lines.length);
    var frag = document.createDocumentFragment();
    for (var i = from; i < to; i++) {
      var l = document.createElement("div");
      l.className = "fl";
      l.dataset.n = String(i + 1);
      l.textContent = fileNow.lines[i] || " ";
      frag.appendChild(l);
    }
    c.appendChild(frag);
    c.style.minHeight = "";
    if (fileNow.io) fileNow.io.unobserve(c);
  }
  function fileShow(n) {
    if (!fileNow.lines.length) return;
    n = Math.max(1, Math.min(fileNow.lines.length, n | 0));
    var c = fileNow.chunks[Math.floor((n - 1) / FILE_CHUNK)];
    fileFill(c);
    var el = c.children[(n - 1) % FILE_CHUNK];
    var was = fileEls.body.querySelector(".fl.is-at");
    if (was) was.classList.remove("is-at");
    el.classList.add("is-at");
    fileEls.body.scrollTop = Math.max(0, el.offsetTop - fileEls.body.clientHeight / 3);
  }
  function fileFind() {
    var q = fileEls.find.value.toLowerCase();
    fileNow.hits = [];
    fileNow.at = -1;
    if (q) {
      for (var j = 0; j < fileNow.lines.length && fileNow.hits.length < 5000; j++) {
        if (fileNow.lines[j].toLowerCase().indexOf(q) >= 0) fileNow.hits.push(j + 1);
      }
    }
    fileEls.count.textContent = q ? (fileNow.hits.length ? fileNow.hits.length + " lines" : "none") : "";
  }
  function fileStep() {
    if (!fileNow.hits.length) return;
    fileNow.at = (fileNow.at + 1) % fileNow.hits.length;
    fileEls.count.textContent = (fileNow.at + 1) + " of " + fileNow.hits.length;
    fileShow(fileNow.hits[fileNow.at]);
  }
  function fileSearchAll() {
    var title = current, q = fileEls.ws.value.trim();
    if (!title || !q) return;
    var seq = fileSeq;
    fileEls.results.innerHTML = "";
    fileEls.results.appendChild(diffNode("note", "Searching\u2026"));
    var done = function (paint) {
      fileLater("file-search", function () { if (seq === fileSeq && fileIsOpen()) { fileEls.results.innerHTML = ""; paint(); } });
    };
    phoneFetch("/api/instances/" + encodeURIComponent(title) + "/search?q=" + encodeURIComponent(q))
      .then(function (r) {
        done(function () {
          if (r.error) { fileEls.results.appendChild(diffNode("note", r.error)); return; }
          if (!(r.hits || []).length && !(r.files || []).length) { fileEls.results.appendChild(diffNode("note", "Nothing found.")); return; }
          (r.files || []).forEach(function (f) { fileEls.results.appendChild(fileHit(f, f, 1)); });
          (r.hits || []).forEach(function (h) {
            fileEls.results.appendChild(fileHit(h.path + ":" + h.line + "  " + String(h.text || "").trim(), h.path, h.line));
          });
        });
      })
      .catch(function (err) {
        done(function () { fileEls.results.appendChild(diffNode("note", errText(err, "search failed"))); });
      });
  }
  function fileHit(words, path, line) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "file-hit";
    b.textContent = words;
    b.dataset.hit = path + ":" + line;
    b.addEventListener("click", function () { phoneFile(path, line); });
    return b;
  }
  if (fileEls.view) {
    fileEls.back.addEventListener("click", fileClose);
    fileEls.find.addEventListener("input", fileFind);
    fileEls.find.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); fileStep(); } });
    fileEls.next.addEventListener("click", fileStep);
    fileEls.go.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); fileShow(parseInt(fileEls.go.value || "1", 10)); }
    });
    fileEls.ws.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); fileSearchAll(); } });
  }

  // The files sheet's button says what a press shows.
  function setDiffBaseLabel() {
    diffBaseBtn.textContent = diffBase === "head" ? "All changes" : "Only uncommitted";
  }
  setDiffBaseLabel();

  // --- one session state ----------------------------------------------------
  // The rail's table (frontend/src/lib/sessionState.ts deriveSessionState),
  // copied word for word so the phone and the desktop say the same thing about
  // the same session. Six states, six tones; the tone names are the CSS classes
  // (tone-muted … tone-broken) the dot, the chip and the row words are painted
  // with.
  //
  //   state      tone       label
  //   starting   muted      Starting
  //   working    working    Working
  //   needs_you  attention  Asks you · Asks you: <stop> (a route that waits
  //                         for you at a stop, docs/flights.md) ·
  //                         Paused before <stop> (a route at its halt point) ·
  //                         Failed (a route stopped until you Run it again or
  //                         Skip — in the broken tone, red) · Pre-commit failed ·
  //                         Checks failing · Setup failed
  //   idle       neutral    Idle
  //   idle       writing    Writing… (a prompt typed and left unsent, `draft`)
  //   limit      waiting    Waits · account limit[, resumes HH:MM]
  //   offline    broken     Agent closed (actions: Restart)
  //
  // Three rows sit outside the table, as on the rail: "Paused", "Missing" and
  // the table's "Asleep" (an agent stopped on purpose, idle, to free memory — your
  // next message wakes it; opening it to read does not) — none is a state of a running AGENT. No debounce here: the phone reads one
  // 4s poll, not the desktop's event stream.
  var SESSION_STATES = {
    starting:  { tone: "muted",     label: "Starting" },
    working:   { tone: "working",   label: "Working" /*w:state.working*/ },
    needs_you: { tone: "attention", label: "Asks you" /*w:state.asks*/ },
    idle:      { tone: "neutral",   label: "Idle" /*w:state.idle*/ },
    limit:     { tone: "waiting",   label: "Waits · account limit" /*w:wait.limit*/ },
    offline:   { tone: "broken",    label: "Agent closed" /*w:state.offline*/ },
  };
  var REASON_LABEL = {
    question: "Asks you" /*w:state.asks*/,
    // A session's words, never the stop kind's ("Wait for me"): lib/sessionState.ts.
    // The shared words table: Asks you (desktop and phone alike).
    flight_you: "Asks you" /*w:state.asks*/,
    flight_paused: "Paused before its halt point",
    flight_halted: "Failed" /*w:state.failed*/,
    precommit_failed: "Pre-commit failed",
    checks_failing: "Checks failing",
    setup_failed: "Setup failed",
    verify_confirm: "Confirm verified",
    verify_failed: "Verify failed",
    verify_blocked: "Verify blocked",
    // MindFlock held something back here and asks (lib/sessionState.ts the same).
    approval: "Waits for your approval" /*w:wait.approval*/,
  };
  // Idle this long on uncommitted changes and the row says so — calmly, out
  // of the bell (sessionState.ts UNCOMMITTED_IDLE_S).
  var UNCOMMITTED_IDLE_S = 20 * 60;
  // "3 files uncommitted · idle 25m" (sessionState.ts idleUncommittedText).
  function uncommittedText(un, idleS) {
    var files = Number(un.files) || 0;
    var what = files > 0
      ? files + (files === 1 ? " file" : " files") + " uncommitted"
      : "+" + (Number(un.additions) || 0) + " \u2212" + (Number(un.deletions) || 0) + " uncommitted";
    var span = idleS < 3600 ? Math.max(1, Math.round(idleS / 60)) + "m"
      : idleS < 86400 ? Math.round(idleS / 3600) + "h" : Math.round(idleS / 86400) + "d";
    return what + " · idle " + span;
  }

  function fmtClock(epochS) {
    var d = new Date(epochS * 1000);
    return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  function st(state, extra) {
    var o = { state: state, tone: SESSION_STATES[state].tone, label: SESSION_STATES[state].label,
              inBell: false, restartable: false, hint: "" };
    for (var k in extra) o[k] = extra[k];
    return o;
  }
  function needsYou(reason, hint) {
    return st("needs_you", { reason: reason, label: REASON_LABEL[reason], inBell: true, hint: hint });
  }
  // The row's `verify` — the session's own agent checking its work
  // (sessionState.ts verifyOf / verifyHint): null on an older server.
  function verifyOf(inst) {
    var v = inst && inst.verify;
    return v && typeof v === "object" && typeof v.state === "string" ? v : null;
  }
  function verifyLines(steps, key) {
    return (steps || []).map(function (s) {
      var tail = String(s[key] || "").trim();
      return "• " + String(s.text || "").trim() + (tail ? " — " + tail : "");
    }).join("\n");
  }
  function verifyProgress(v) {
    var total = Number(v.steps && v.steps.total) || 0, human = Number(v.steps && v.steps.human) || 0;
    var done = Number(v.steps && v.steps.agent_done) || 0, mine = Math.max(0, total - human);
    if (!total) return "writing its steps";
    if (!mine) return "every step needs a person";
    return Math.min(done, mine) + " of " + mine + (mine === 1 ? " step" : " steps") + " done";
  }
  // Waits on a person, failed or blocked: a needs-you state (null otherwise).
  // Confirm verified / Not verified… are on the session's card and under its
  // row in the Sessions sheet (verifyConfirmEl).
  function verifyNeedsYou(v) {
    // Open work's live check (`live`): the row's work speaks (sessionState.ts).
    if (v.live) return null;
    if (v.state === "needs_you") {
      var list = verifyLines(v.human_steps, "expect");
      var n = (v.human_steps || []).length || Number(v.steps && v.steps.human) || 0;
      return needsYou("verify_confirm", "The agent checked what it can. Do " + (n === 1 ? "this step" : "these steps") +
                                        ", then press Confirm verified (or Not verified…) under ⋯:" + (list ? "\n" + list : ""));
    }
    if (v.state === "failed") {
      var failed = verifyLines(v.failed_steps, "note");
      return st("needs_you", { reason: "verify_failed", label: REASON_LABEL.verify_failed, tone: "broken", inBell: true,
                               hint: "Verify failed" + (failed ? ":\n" + failed : v.detail ? " — " + v.detail : "") });
    }
    if (v.state === "blocked")
      return st("needs_you", { reason: "verify_blocked", label: REASON_LABEL.verify_blocked, tone: "broken", inBell: true,
                               hint: "Verify couldn't go on" + (v.detail ? " — " + v.detail : "") + ". Verify again is under ⋯" });
    return null;
  }
  // Whether "Verify" is offered in a session's ⋯ sheet (sidebar/verifyMenu.ts
  // canStartVerify): never for a remote, peer, provisioning, paused or
  // workspace-missing session, and only while no verify runs or waits on you
  // — the pill says those.
  function canStartVerify(inst) {
    if (!inst || !inst.title || inst.workspace_missing || inst.peer_share || inst.device || inst.pending) return false;
    if (inst.status === "paused") return false;
    var v = verifyOf(inst);
    return !v || v.state === "passed" || v.state === "failed" || v.state === "blocked";
  }
  // POST /api/test-plans/{plan}/confirm (verifyActions.ts requestVerifyConfirm):
  // {verified: true}, or {verified: false, note} — the note only when there is
  // one, and never with a yes.
  function verifyConfirmBody(verified, note) {
    var n = verified ? "" : String(note || "").trim();
    return n ? { verified: false, note: n } : { verified: !!verified };
  }
  function postVerifyConfirm(plan, verified, note) {
    return fetch("/api/test-plans/" + encodeURIComponent(plan) + "/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(verifyConfirmBody(verified, note)),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw apiError((j && (j.error || j.detail)) || "request failed (" + r.status + ")", r.status, j);
        return j;
      });
    });
  }
  // What the page says about an answer: the desktop's toast words, and on a
  // refusal its error card's title — a 409 means it stopped waiting.
  function verifyConfirmWords(verified, err) {
    if (!err) return verified ? "Confirmed verified" : "Marked not verified — the agent gets your note";
    var head = verified ? "Couldn't confirm verified" : "Couldn't mark it not verified";
    if (err.status === 409) return head + " — it isn't waiting for you any more (someone already answered)";
    return head + ": " + (err.message || "couldn't reach MindFlock");
  }

  // "Asks you: Approve the merge" — once: a stop already titled "Wait for
  // me: …" (or the old "Perch: …" / "You: …") is read without it
  // (lib/sessionState.ts flightYouLabel).
  function youStepLabel(title) {
    var t = String(title || "").trim().replace(/^(you|perch|wait for me):\s*/i, "");
    return t ? REASON_LABEL.flight_you + ": " + t : REASON_LABEL.flight_you;
  }
  // The row's `flight` is perched on you (lib/flights.ts rowWaitsOnYou).
  function flightWaitsOnYou(inst) {
    var fl = inst && inst.flight;
    if (fl && !fl.id) fl = null; // a worker's branch-only dto: not a flight of its own
    return !!fl && fl.state === "waiting_you" && !!fl.step && fl.step.actor === "you";
  }

  // Why a route halted, without the stop's own name in front
  // (sessionState.ts haltedWhy): "CI checks failed: 2 red" at "CI checks"
  // says "Failed: 2 red".
  function haltedWhy(stopTitle, reason) {
    var r = String(reason || "").trim(), t = String(stopTitle || "").trim();
    if (t && r.toLowerCase().indexOf(t.toLowerCase() + " ") === 0) {
      var rest = r.slice(t.length).trim();
      return rest ? rest.charAt(0).toUpperCase() + rest.slice(1) : r;
    }
    return r;
  }
  // The row's route is halted at a stop until you Retry or Skip it.
  function flightHalted(inst) {
    var fl = inst && inst.flight;
    return !!fl && !!fl.id && fl.state === "halted";
  }

  // Why an automatic start waits (backend core/launch_gate.py `why`), in the
  // desktop's words (lib/waitWhy waitChip): the table's state word first,
  // then why. An older server sends no why: memory, as there.
  var WAIT_CHIP = {
    memory: "Waits · memory" /*w:wait.memory*/,
    warming: "Waits · agents starting" /*w:wait.warming*/,
    spacing: "Waits · a few seconds" /*w:wait.spacing*/,
    cap: "Waits · free slot" /*w:wait.slot*/,
    queue: "Waits its turn" /*w:wait.queue*/,
    restart: "Waits its turn" /*w:wait.queue*/,
    drive: "Waits · the drive" /*w:wait.drive*/,
  };
  function waitChip(w) {
    var why = w && WAIT_CHIP[w.why] ? w.why : "memory";
    var ahead = Math.max(0, (Number(w && w.position) || 1) - 1);
    if (why === "queue" && ahead) return "Waits its turn" /*w:wait.queue*/ + " · " + ahead + " ahead";
    return WAIT_CHIP[why];
  }

  function sessionState(inst) {
    if (inst.workspace_missing)
      return st("offline", { label: "Missing", hint: "Workspace directory no longer exists — delete this session" });
    if (inst.status === "paused")
      return st("idle", { label: "Paused", tone: "muted", hint: "Session paused" });
    // Its automatic start waits in the launch gate's queue (backend
    // core/launch_gate.py): it starts by itself once memory allows.
    // A queued start that failed (core.pending `start_failed`): no session,
    // a Needs you card (Try again / Dismiss). Never "Starting": the
    // desktop's word (sessionState.ts START_FAILED_LABEL), in Needs you.
    if (inst.pending && inst.start_failed && inst.start_failed.error)
      return st("needs_you", { label: "Couldn't start", inBell: true,
                               hint: "Couldn't start: " + String(inst.start_failed.error) +
                                 ". Needs you has its card: Try again or Dismiss." });
    if (inst.waiting_for_memory) {
      var wchip = waitChip(inst.waiting_for_memory);
      return st("starting", { label: wchip, tone: "muted",
                              hint: wchip +
                                (inst.waiting_for_memory.reason ? " — " + inst.waiting_for_memory.reason : "") +
                                ". It starts by itself when its turn comes." });
    }
    if (inst.pending || inst.status === "loading")
      return st("starting", { hint: "Provisioning workspace" });
    // Its agent isn't signed in, or isn't installed here (the row's
    // `agent_block`, backend core/agent_block.py): the desktop's words
    // (sessionState.ts agentBlockedState), and a card in Needs you.
    var blk = inst.agent_block;
    if (blk && blk.why === "signed_out" && !inst.device)
      return st("needs_you", { label: "Waits for sign-in" /*w:wait.signin*/, inBell: true, signIn: true,
                               hint: String(blk.name || "Its agent") + " isn't signed in, so this session can't " +
                                     (blk.exited ? "go on" : "start on its task") + ". Sign in on the computer: Needs you has its card." });
    if (blk && blk.why === "missing" && !inst.device)
      return st("offline", { label: "Failed: " + String(blk.name || "its agent") + " isn't installed", tone: "broken", inBell: true,
                             hint: String(blk.name || "Its agent") + " isn't installed on that computer, so this session's agent couldn't start." });
    // Its agent could not START (backend core/start_guard; the rail's
    // sessionState.ts agentStartState): "Trying again" while the server
    // retries, "Couldn't start" with Restart once it gave up — never "Agent
    // closed" or a Question over the error the CLI left.
    if (inst.agent_start) {
      var as = inst.agent_start;
      var ashint = [as.text || "Couldn't start.", as.detail || "",
                    as.state === "gave_up" ? "Try again starts it again. Its task is kept until the agent starts."
                                           : "Its task is kept and goes to the agent once it starts."]
                   .filter(Boolean).join("\n");
      if (as.state === "gave_up")
        return st("offline", { label: "Couldn't start", restartable: !inst.remote_peer, restartLabel: "Try again", hint: ashint });
      return st("starting", { label: "Trying again", tone: "muted", hint: ashint });
    }
    // Asleep with work to check: the review first, "asleep" second (judge 9,
    // finding 3; the desktop's lib/tileState the same).
    if (inst.sleeping && inst.ready_to_check && inst.ready_to_check.card && !(typeof pastReviewOf === "function" && pastReviewOf(inst)))
      return st("idle", { label: "Ready to review · asleep", tone: "neutral",
                          hint: "Finished: its work waits in Needs you › To check — your next message wakes it" });
    if (inst.sleeping)
      return st("idle", { label: "Asleep" /*w:state.asleep*/, tone: "muted",
                          hint: (inst.sleeping.reason === "shutdown"
                                  ? "Asleep since the computer was turned off"
                                  : "Asleep to free memory") +
                                " — your next message wakes it" });
    // Held back until its card in Needs you is answered (backend
    // core/setup_trust; lib/sessionState.ts approvalOf the same).
    var asked = (inst.approval && inst.approval.id) ||
      (inst.setup && inst.setup.state === "approval") ||
      (inst.check && inst.check.state === "approval");
    if (asked)
      return needsYou("approval", "Read what would run and answer it in Needs you");
    if (inst.setup && inst.setup.state === "running")
      return st("starting", { hint: "Worktree setup running" });
    if (inst.setup && inst.setup.state === "failed")
      return needsYou("setup_failed", "Worktree setup failed — prompts are held");
    var act = inst.activity || "idle";
    // The server's `asking` (a dialog, or a question in prose nobody has
    // typed to since) is a Question whatever the activity reads — a prose
    // question sits on an idle agent and is not "waiting for input".
    var asking = inst.asking;
    var verify = verifyOf(inst);
    // A verify waiting on a person: the agent's reply IS the person's steps,
    // so a question in it reads Confirm verified (sessionState.ts), not Question.
    var verifyWaits = !!verify && !verify.live && (verify.state === "needs_you" || verify.state === "failed" || verify.state === "blocked");
    // A tool-approval dialog and a prose question both say "Asks you": the
    // desktop's words (lib/stateWords.ts), the Sessions sheet, the header
    // chip and Home alike; the hint says which.
    if (asking && asking.kind === "dialog")
      return st("needs_you", { reason: "question", label: "Asks you" /*w:state.asks*/, inBell: true,
                               hint: "The agent asks permission" + (asking.text ? ": " + String(asking.text) : "") });
    if (asking && asking.kind === "question" && !verifyWaits)
      return needsYou("question", "The agent asked you a question" + (asking.text ? ": " + String(asking.text) : ""));
    if (act === "clarify") return needsYou("question", "The agent asked you a question");
    // A flight perched on you waits for Done, whatever the agent does.
    if (flightWaitsOnYou(inst)) {
      var you = youStepLabel(inst.flight.step.title);
      var flHint = you + " — route “" + (inst.flight.plan_name || "") + "” needs you; press Done";
      return st("needs_you", { reason: "flight_you", label: you, inBell: true, hint: flHint });
    }
    // A route at a halt point a person set: it waits on their Carry on, so it
    // needs you — amber, in the bell (sessionState.ts flight_paused).
    if (atHaltPoint(inst)) {
      var pat = inst.flight.step ? String(inst.flight.step.title || "").trim() : "";
      return st("needs_you", { reason: "flight_paused", label: pat ? "Paused before " + pat : REASON_LABEL.flight_paused, inBell: true,
                               hint: "Route “" + (inst.flight.plan_name || "") + "” reached its halt point before " +
                                     (pat || "its next stop") + " — Carry on is under ⋯" });
    }
    // A halted route: the same rank as a Wait for me stop, in red (sessionState.ts).
    if (flightHalted(inst)) {
      var hfl = inst.flight, at = hfl.step ? String(hfl.step.title || "").trim() : "";
      var why = haltedWhy(at, hfl.reason);
      return st("needs_you", { reason: "flight_halted", label: REASON_LABEL.flight_halted, tone: "broken", inBell: true,
                               hint: (at ? "Stopped at " + at : REASON_LABEL.flight_halted) + (why ? " — " + why : "") +
                                     " — route “" + (hfl.plan_name || "") + "” waits for Run it again or Skip under ⋯" });
    }
    // The agent checking its own work: its own pill, mid-turn or between
    // steps — a usage limit and a dead terminal still say so below.
    if (verify && verify.state === "verifying" && act !== "limit" && act !== "offline")
      // The desktop's violet (mobile.css --tone-verifying), out of the bell.
      return st("working", { label: "Verifying", tone: "verifying", hint: "Checking its work: " + verifyProgress(verify) });
    if (act === "working") return st("working", { hint: "Agent is working" });
    if (act === "limit") {
      var until = Number(inst.queue && inst.queue.limited_until) || 0;
      var resumeAt = until > Date.now() / 1000 ? until : 0;
      return st("limit", {
        label: SESSION_STATES.limit.label + (resumeAt ? ", resumes " + fmtClock(resumeAt) : ""),
        hint: "Usage limit reached — resumes on its own when the window resets",
      });
    }
    if (act === "offline")
      // Restartable here or on another of your devices (the server forwards
      // the call); a peer's shared session is theirs to restart.
      return st("offline", { inBell: true, restartable: !inst.remote_peer,
                             hint: inst.held_offline
                               // Held after a crash (backend core/held.py): only a Start brings it back.
                               ? "Offline since " + (String(inst.held_reason || "").trim().replace(/[.\s]+$/, "") || "a crash") +
                                 " — it won't start by itself; Start brings it back"
                               : "The agent's terminal is gone — Restart relaunches it" });
    var verifyYou = verify && verifyNeedsYou(verify);
    if (verifyYou) return verifyYou;
    if (inst.stage === "interrupt")
      return needsYou("precommit_failed", inst.failed_step ? "Pre-commit failed at: " + inst.failed_step : "Pre-commit failed");
    if (inst.check && inst.check.state === "failed" && !inst.check.stale)
      return needsYou("checks_failing", "Checks failed — push is gated until they pass (or push anyway)");
    // Text typed into the agent's box and left unsent (the row's `draft`,
    // backend core/draft.py, set after 5 s untouched): "Writing…", unless it
    // is the session open here (sessionState.ts showsDraft).
    if (act === "idle" && inst.draft && Number(inst.draft.at) > 0 && inst.title !== current)
      return st("idle", { label: "Writing…", tone: "writing", hint: "Unsent text in the prompt box" });
    var since = Number(inst.activity_since) || 0;
    var idleFor = since > 0 ? Date.now() / 1000 - since : 0;
    var un = inst.diff_stat && inst.diff_stat.uncommitted;
    var dirty = un && (Number(un.files) || 0) + (Number(un.additions) || 0) + (Number(un.deletions) || 0) > 0;
    // Where it would say nothing about the session's own work
    // (sessionState.ts idleUncommittedOf): in place on a person's checkout,
    // a background job that will wake the agent, a route in flight.
    var jobWakes = (inst.background || []).some(function (j) { return j && j.state !== "stuck"; });
    var ownWork = !inst.in_place && !jobWakes && !(inst.flight && inst.flight.state === "running");
    // A paused flight: calm and out of the bell (sessionState.ts) — "Paused
    // by you" when a person paused it, "Paused route" when the server did. A
    // halt point is above (amber).
    if (inst.flight && inst.flight.id && inst.flight.state === "paused") {
      var pwhy = String(inst.flight.reason || "").trim();
      return st("idle", { label: pwhy ? "Paused route" : "Paused by you",
                          hint: "Route “" + (inst.flight.plan_name || "") + "” " + (pwhy ? "is paused at " : "was paused by you at ") +
                                (inst.flight.step && inst.flight.step.title || "its current stop") +
                                (pwhy ? " (" + pwhy + ")" : "") + " — Carry on is under ⋯" });
    }
    if (verify && verify.state === "passed")
      return st("idle", { label: "Verified", tone: "verified", hint: "Verified" + (verify.detail ? " — " + verify.detail : "") });
    if (idleFor > UNCOMMITTED_IDLE_S && dirty && ownWork)
      return st("idle", { uncommitted: true,
                          hint: uncommittedText(un, idleFor) + " — nothing is waiting on you; commit it, or tell the agent to carry on" });
    return st("idle", { hint: "Agent is idle — waiting for input" });
  }

  // --- Needs you: THE one list, mirrored --------------------------------------
  // The source of truth is frontend/src/lib/needsYou.ts (`needsYouRows`): the
  // desktop's bell, the Sky's Needs you strip and every badge read it. This
  // page can't import TS, so the same rule is copied here — the same kinds,
  // in the same order (tests/unit/test_mobile_needs_you.py keeps the two lists
  // in step). The phone reads the session rows only, so "approval" (the
  // server's waiting rows) and "behaviors" have no row to come from here;
  // they keep their place in the order all the same.
  var NEEDS_YOU_KINDS = [
    "asking",
    "approval",
    "wait_for_me",
    "halted",
    "plan",
    "broken",
    "checks",
    "behaviors",
    "ready",
  ];
  // The session's route, when the row carries one of its own (a worker's
  // branch-only dto has no id).
  function rowFlight(inst) {
    var fl = inst && inst.flight;
    return fl && fl.id ? fl : null;
  }
  // Which kind of Needs-you row a session is, or "" when nothing about it
  // needs you — lib/needsYou.ts `kindOf`, one row per session, its most
  // pressing reason first.
  function needsYouKind(inst) {
    if (!inst || inst.workspace_missing || inst.status === "paused") return "";
    var ss = sessionState(inst);
    // A verify checker: only its verify waits on you (checkerQuiet).
    var quiet = checkerQuiet(inst, ss);
    if (ss.reason === "question" && !quiet) return "asking";
    var fl = rowFlight(inst);
    if (fl && fl.state === "waiting_you") return "wait_for_me";
    // A route paused at its halt point waits on the person's Carry on
    // (lib/needsYou.ts FLIGHT_PAUSED, under Wait for me); one a person
    // paused by hand stays calm.
    if (atHaltPoint(inst)) return "wait_for_me";
    if (fl && fl.state === "halted") return "halted";
    if (planPending(inst)) return "plan";
    if (quiet) return "";
    // Offline or crashed is NOT needs-you (the shared rule, .100x common.md):
    // nothing is stopped on the person's answer. The row stays red with its
    // Restart (mobile-flock.js words), but no count, header or badge counts it.
    if (ss.state === "offline") return "";
    if (ss.inBell) return ss.reason === "checks_failing" ? "checks" : "broken";
    // A lane that STOPS at push is finished there (sidebar/ordering.ts).
    var lane = inst.lane && inst.lane.target ? inst.lane.target : inst.autopilot && inst.autopilot.depth;
    // Not one whose PR already merged by squash (`pr_merged`: the branch is
    // exactly the commit that PR merged) — ordering.ts attentionItems.
    // Past review once the server follows the work past the merge
    // (mobile-flock.js pastReview: the desktop's lib/pastReview).
    var pastMerge = !!(inst.work && inst.work.id && inst.work.stage && inst.work.stage !== "building");
    if (inst.stage === "pushed" && lane !== "push" && !inst.pr_merged && !pastMerge) return "ready";
    return "";
  }
  // A verify checker (`hidden_by: "verify"`; a row without the flag goes by
  // its "verify-" title — dialogs/verifySession.ts isVerifySession) is off
  // the rail and the ask pop-up: only its verify waits on you. Its agent's
  // own states (offline, a dialog, a question) were "needs you"
  // about a window nowhere to be seen (sidebar/ordering.ts attentionItems).
  var VERIFY_REASONS = { verify_confirm: true, verify_failed: true, verify_blocked: true };
  function isVerifyChecker(inst) {
    var by = inst && inst.hidden_by;
    if (by !== undefined && by !== null) return by === "verify";
    return String((inst && inst.title) || "").indexOf("verify-") === 0;
  }
  function checkerQuiet(inst, ss) {
    return isVerifyChecker(inst) && !VERIFY_REASONS[String(ss.reason || "")];
  }
  // A route paused at a halt point a person set (flightDiagram.ts
  // HALT_POINT_REASON) — not one paused by hand.
  function atHaltPoint(inst) {
    var fl = rowFlight(inst);
    return !!fl && fl.state === "paused" && fl.reason === "halt point";
  }
  // "Paused before Push — Carry on" (lib/needsYou.ts pausedAtLine): a halt
  // point stops the route BEFORE its stop runs.
  function pausedAtWords(inst) {
    var fl = rowFlight(inst);
    var at = fl && fl.step ? String(fl.step.title || "").trim() : "";
    return at ? "Paused before " + at + " — Carry on" : "Paused at its halt point — Carry on";
  }
  // "Failed at CI checks" — what a halted route's row says beside its state.
  function haltedWords(inst) {
    var fl = rowFlight(inst);
    var at = fl && fl.step ? String(fl.step.title || "") : "";
    return REASON_LABEL.flight_halted + (at ? " at " + at : "");
  }
  // Kinds that wait on the session's agent (lib/flightDiagram.ts AGENT_STOP_KINDS).
  var AGENT_STOP_KINDS = { agent: true, reviews: true, verify: true };
  // "Held at Agent works" — a running route whose current stop waits on an
  // agent that is offline or at its usage limit (lib/flightDiagram.ts
  // heldMark): "" otherwise.
  function heldWords(inst, ss) {
    var fl = rowFlight(inst);
    if (!fl || fl.state !== "running" || !fl.step || !AGENT_STOP_KINDS[fl.step.kind]) return "";
    if (!ss || (ss.state !== "offline" && ss.state !== "limit")) return "";
    var at = String(fl.step.title || "").trim();
    return "Held" + (at ? " at " + at : "") + (ss.state === "limit" ? " · usage limit" : " · agent offline");
  }

  // Copy `text` → a promise of whether it worked: the Clipboard API where the
  // page may use it (https), else a hidden textarea and execCommand (http on
  // a LAN address, an older WebView).
  function copyPlain(text) {
    function legacy() {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      ta.remove();
      return ok;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }, legacy);
    }
    return Promise.resolve(legacy());
  }
  // A Verify step's `paste` (the exact text a person pastes — a chat command,
  // a URL, a value) in a monospace box with a Copy button that reads "Copied"
  // for a moment; null without one. A press stops at the box, so it never
  // toggles or drags whatever row it sits in.
  function pasteBoxEl(text) {
    var value = String(text || "").trim();
    if (!value) return null;
    var box = document.createElement("span");
    box.className = "vc-paste";
    var code = document.createElement("code");
    code.className = "vc-paste-text";
    code.textContent = value;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "vc-paste-copy";
    btn.textContent = "Copy";
    btn.setAttribute("aria-label", "Copy: " + value);
    var reset = 0;
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      ev.preventDefault();
      copyPlain(value).then(function (ok) {
        btn.textContent = ok ? "Copied" : "Copy failed";
        clearTimeout(reset);
        reset = setTimeout(function () { btn.textContent = "Copy"; }, 1500);
      });
    });
    ["mousedown", "pointerdown", "touchstart"].forEach(function (k) {
      box.addEventListener(k, function (ev) { ev.stopPropagation(); }, { passive: true });
    });
    box.appendChild(code);
    box.appendChild(btn);
    return box;
  }
  // --- what a session's Verify and route wait on, and the taps that answer
  // them (the session sheet, renderActSheet). Pure: rows in, words and action
  // keys out — tests/unit/test_flowpolish_phone.py runs them under node.
  // Each answers null when there is nothing to show, else
  // {waits, head, detail, steps: [{text, expect, why, paste?}], stepsLabel, acts: [{key, label, hint}]}
  // (`paste`: the exact text a person pastes for that step — only when set).
  // (`waits`: a Verify under way or waiting on someone — drawn first).
  //
  // Verify (lib/verifyActions.ts, components/behaviors/VerifyConfirm.tsx,
  // grid/PaneVerifyStrip.tsx): Needs you → Confirm verified / Not verified…
  // (the note typed in the ask sheet); Verifying → Stop verifying; Verify
  // failed → Verify again / Let its agent fix it; Verify blocked → Verify
  // again; nothing running (or Verified) → Verify.
  function verifyModel(inst) {
    var v = verifyOf(inst);
    var plan = v ? String(v.plan || "") : "";
    var detail = v ? String(v.detail || "").trim() : "";
    var VERIFY = { key: "verify_start", label: "Verify",
                   hint: "its agent works out steps to check its work and does them" };
    var AGAIN = { key: "verify_start", label: "Verify again", hint: "its agent checks its work again" };
    if (!v) return { waits: false, head: "", detail: "", steps: [], stepsLabel: "", acts: [VERIFY] };
    var steps = function (list, key) {
      return (list || []).map(function (s) {
        var out = { text: String(s.text || "").trim(), expect: String(s[key] || "").trim(),
                    why: String(s.why || "").trim() };
        var paste = String(s.paste || "").trim();
        if (paste) out.paste = paste;
        return out;
      }).filter(function (s) { return s.text; });
    };
    if (v.state === "needs_you") {
      var mine = steps(v.human_steps, "expect");
      return {
        waits: true,
        head: REASON_LABEL.verify_confirm + " — the agent did its steps; do yours, then confirm",
        detail: detail, steps: mine,
        stepsLabel: mine.length === 1 ? "Your step" : mine.length ? "Your steps" : "",
        acts: plan ? [
          { key: "verify_yes", label: "Confirm verified",
            hint: "you did the steps and they behaved as expected" },
          { key: "verify_no", label: "Not verified…",
            hint: "say what you saw — its agent gets your note" },
        ] : [],
      };
    }
    if (v.state === "verifying")
      return {
        waits: true,
        head: "Verifying — " + verifyProgress(v), detail: detail, steps: [], stepsLabel: "",
        acts: plan ? [{ key: "verify_stop", label: "Stop verifying",
                        hint: "its agent stops checking; what it found so far is kept" }] : [],
      };
    if (v.state === "failed") {
      var bad = steps(v.failed_steps, "note");
      var fa = [AGAIN];
      if (plan) fa.push({ key: "verify_fix", label: "Let its agent fix it",
                          hint: "what failed goes to this session's agent" });
      return {
        waits: true,
        head: REASON_LABEL.verify_failed + (bad.length ? " — " + bad.length + (bad.length === 1 ? " step" : " steps") : ""),
        detail: detail, steps: bad, stepsLabel: bad.length ? "What failed" : "", acts: fa,
      };
    }
    if (v.state === "blocked")
      return { waits: true, head: REASON_LABEL.verify_blocked, detail: detail, steps: [], stepsLabel: "", acts: [AGAIN] };
    // Verified: it can be verified again.
    return { waits: false, head: "Verified", detail: detail, steps: [], stepsLabel: "", acts: [AGAIN] };
  }

  // The words the server wrote for the stop the route waits at: the stop's
  // own note when the row carries it, else the flight's reason.
  function routeWhy(fl) {
    // A run that started by itself says why in plain words, and the fix
    // (backend core/unattended; lib/unattended.ts failureLine).
    if (fl.failure && fl.failure.text) return failureLine(fl.failure);
    var s = fl.step || {};
    return String(s.note || s.failed_reason || fl.note || fl.reason || "").trim();
  }
  function failureLine(f) {
    return String(f.text || "") + (f.fix ? " — " + f.fix : "");
  }
  // A route on another of your devices (not a peer's shared session): its
  // stop's buttons go to that device, addressed by the session
  // (POST /api/instances/<device>::<title>/route/<verb>, core/session_route.py).
  // Another device's row is told by its `device` or its namespaced title,
  // as the desktop reads it (lib/needsYou.ts `elsewhere`): its route id
  // means nothing here.
  function remoteRoute(inst) {
    return !!(inst && (inst.device || String(inst.title || "").indexOf("::") >= 0) && !isPeerRow(inst));
  }
  function routeVerbPath(inst, fl, verb) {
    if (remoteRoute(inst)) return "/api/instances/" + encodeURIComponent(inst.title) + "/route/" + verb;
    if (verb === "resume") return "/api/flights/" + encodeURIComponent(fl.id) + "/resume";
    return "/api/flights/" + encodeURIComponent(fl.id) + "/steps/" + encodeURIComponent(fl.step.id) + "/" + verb;
  }
  // What a route action that didn't land on another device says.
  function routeFailWords(inst, status, j) {
    var dev = String(inst && (inst.device_label || inst.device) || "that computer");
    if (status === 502 || status === 504 || status === 0) return "Couldn't reach " + dev + ": it isn't answering. Try again when it's back";
    if (status === 404 && !(j && j.error)) return dev + " needs updating before it can be moved on from here — open the session there for now";
    return (j && (j.detail || j.error)) || "request failed (" + status + ")";
  }
  // The route id the row showed is gone from this server (404
  // unknown_flight / not_found, "no such route"): the route was replaced or
  // cleared since the phone's list was read (a page woken from the
  // background acts on its last list).
  function routeIdGone(status, j) {
    return status === 404 && !!j && (j.error === "unknown_flight" || j.error === "not_found");
  }
  function routePost(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j }; });
    });
  }
  // A route stop's Done / Skip / Retry / Carry on → {r, j}. By the route's
  // id here, as the desktop does; by the session on another device
  // (routeVerbPath). When the id is gone here, ask again by the session
  // (POST /api/instances/<title>/route/<verb>, core/session_route.py): the
  // session's route NOW takes it if it still waits at the stop the card
  // showed (409 moved_on if not), 404 no_route if it has none.
  function routeFetch(inst, fl, verb) {
    var step = fl && fl.step ? String(fl.step.id || "") : "";
    var far = remoteRoute(inst);
    return routePost(routeVerbPath(inst, fl, verb), far && step ? { step: step } : {}).then(function (x) {
      if (far || !step || !routeIdGone(x.r.status, x.j)) return x;
      return routePost("/api/instances/" + encodeURIComponent(inst.title) + "/route/" + verb, { step: step });
    });
  }
  // What a route action that failed says — never "no such route".
  function routeErrWords(inst, verb, status, j) {
    if (routeIdGone(status, j) || (status === 404 && j && j.error === "no_route" && !remoteRoute(inst))) {
      var what = verb === "done" ? "mark done" : verb === "skip" ? "skip" : verb === "retry" ? "retry" : "carry on";
      return nameOf(inst.title) + " isn't on that route any more: it finished or was replaced. Nothing is left to " + what + " there.";
    }
    if (remoteRoute(inst)) return routeFailWords(inst, status, j);
    return (j && (j.detail || j.error)) || "request failed (" + status + ")";
  }
  // The route waits because its stop finished but its result could not be
  // read (the row's flight.step.ask, backend flights.py unread_ask).
  function routeUnread(fl) {
    return !!(fl && fl.id && fl.state === "waiting_you" && fl.step && fl.step.ask === "unread");
  }
  // Kinds whose failure re-running alone rarely mends (lib/flights.ts FIX_LEADS).
  var FIX_LEADS = { test: true, checks: true, verify: true };
  // The route (lib/flightsApi.ts stepRetry / stepFix / stepSkip / stepDone /
  // controlFlight): Halted → Retry · Let the agent fix it · Skip (the fix
  // first on a test / CI / Verify failure); Paused → Carry on; Wait for me →
  // Done (Skip). A Verify stop waiting on you is answered by its Verify (Done
  // there is refused until it is), so it offers Skip only.
  function routeModel(inst) {
    var fl = rowFlight(inst);
    if (!fl) return null;
    var at = fl.step ? String(fl.step.title || "").trim() : "";
    var route = "Route “" + (fl.plan_name || "") + "”";
    var why = routeWhy(fl);
    var SKIP = { key: "route_skip", label: "Skip", hint: "leaves this stop and the route goes on" };
    if (fl.state === "halted") {
      // The remedy that usually works leads (lib/flights.ts haltedRemedies):
      // Let the agent fix it on a test, CI or Verify failure, else Retry.
      var RETRY = { key: "route_retry", label: "Run it again", hint: at ? "\u201c" + at + "\u201d runs again" : "runs this stop again" };
      var FIX = { key: "route_fix", label: "Let the agent fix it", hint: "the agent gets the failure, then " + (at || "the stop") + " runs again" };
      var fixLeads = !!fl.step && FIX_LEADS[fl.step.kind] === true;
      var failed = fl.failure && fl.failure.text ? fl.failure : null;
      if (failed && failed.retry) RETRY.hint = failed.retry;
      // A push that failed for want of a remote or a sign-in (the row's
      // flight.step.gap, judge 7 daily 2): no agent can fix that, so the
      // agent fix is not offered and the sheet says what a person can do.
      var gap = fl.step && fl.step.gap ? fl.step.gap : null;
      if (gap)
        return {
          head: route + " · " + haltedWords(inst), detail: gap.why + ". " + gap.how + ".",
          steps: [], stepsLabel: "",
          acts: gap.kind === "no_remote" ? [SKIP, RETRY] : [RETRY, SKIP],
        };
      return {
        head: route + " · " + haltedWords(inst), detail: (failed ? why : haltedWhy(at, why)) || "The stop failed.",
        steps: [], stepsLabel: "",
        // Another device's route: Retry and Skip go there; the agent fix
        // stays on that device.
        acts: !fl.step ? [] : remoteRoute(inst) ? [RETRY, SKIP] : fixLeads ? [FIX, RETRY, SKIP] : [RETRY, FIX, SKIP],
      };
    }
    if (fl.state === "paused") {
      var point = fl.reason === "halt point";
      return {
        head: route + " · Paused" + (at ? (point ? " before " : " at ") + at : ""),
        detail: point ? "It reached a halt point." : why && why !== "paused" ? why : "Paused by hand.",
        steps: [], stepsLabel: "",
        acts: [{ key: "route_resume", label: "Carry on",
                 hint: point ? (at || "the next stop") + " runs, and the route goes on" : "the route picks up where it stopped" }],
      };
    }
    if (routeUnread(fl)) {
      // The desktop's four answers (lib/stopAsks.ts `unread`), Run it again
      // first. Sending it to the agent and stopping the route stay on the
      // device that holds the route.
      var said = String(fl.step.said || "").trim();
      var here = !remoteRoute(inst);
      var unreadActs = [
        { key: "route_retry", label: "Run it again", hint: (at || "the stop") + " runs again from the start" },
        { key: "route_done", label: "Count it as passed", hint: "the route goes on, recorded as passed by you" },
      ];
      if (here && said) unreadActs.push({ key: "route_fix", label: "Send it to the agent", hint: "the agent gets what it said as findings to fix; that counts as a round" });
      if (here) unreadActs.push({ key: "route_stop", label: "Stop the route", hint: "the route ends here; its session stays" });
      return {
        head: route + " · " + youStepLabel(at),
        detail: (why || (at || "The stop") + " finished but its result could not be read") + (said ? "\n\nWhat it said:\n" + said : ""),
        steps: [], stepsLabel: "",
        acts: unreadActs,
      };
    }
    if (fl.state === "waiting_you" && fl.step) {
      var verifyStop = fl.step.kind === "verify";
      return {
        head: route + " · " + (verifyStop ? REASON_LABEL.flight_you + ": " + (at || "Verify") : youStepLabel(at)),
        detail: why || (verifyStop ? "Answer its Verify above, then the route goes on."
                                   : "Do this stop yourself, then press Done."),
        steps: [], stepsLabel: "",
        acts: verifyStop ? [SKIP]
                         : [{ key: "route_done", label: "Done", hint: "you did it — the route goes on" }, SKIP],
      };
    }
    return null;
  }

  // O1: attention rank (lower = more urgent), by the session's Needs-you
  // kind — THE one urgency order (lib/needsYou.ts `urgencyRank`, which the
  // desktop's Decisions, its list and the bell read): an agent asking, then a
  // step that is yours (an approval, a Wait for me stop, a plan's Go — in that
  // order), then a halted route, then a route paused at its halt point (attnRank below);
  // after them what doesn't count, in NEEDS_YOU_KINDS order, and 9 for
  // everything that doesn't need you. The whole numbers are the rail's old
  // ranks (a question 0, broken 1, failing checks 2, ready for its PR 3).
  var NEEDS_YOU_RANK = {
    asking: 0, approval: 0.2, wait_for_me: 0.3, plan: 0.4, halted: 0.5,
    broken: 1, checks: 2, behaviors: 2.5, ready: 3,
  };
  // A route paused at its own halt point stopped on purpose: after a halted
  // one (lib/needsYou.ts urgencyRank's 3).
  var PAUSED_RANK = 0.75;
  function attnRank(inst) {
    var k = needsYouKind(inst);
    if (k === "wait_for_me" && atHaltPoint(inst) && !(rowFlight(inst) && rowFlight(inst).state === "waiting_you")) return PAUSED_RANK;
    return k ? NEEDS_YOU_RANK[k] : 9;
  }
  // The row's marker: its tone class — the same colour the rail's dot wears.
  function attnMark(inst) {
    return "tone-" + sessionState(inst).tone;
  }

  // --- the rail's zone chip (lib/codemapSeen.ts redZoneChip), ported --------
  // Loudest first: breaches, a block since you last looked, a guard that isn't
  // holding, a plan waiting for Go, then the quiet shield / green check.
  // "Last looked" is the desktop's Map (mf_codemap_seen, when this browser has
  // one) or opening the session here (cs_mobile_rz_seen, stamped with the
  // block's own server time, so no clock skew). Tones match the rail's.
  function planPending(inst) {
    return Number(inst && inst.redzone && inst.redzone.plan_pending) || 0;
  }
  function rzSeenMap(key) {
    try {
      var v = JSON.parse(localStorage.getItem(key) || "{}");
      return v && typeof v === "object" ? v : {};
    } catch (e) { return {}; }
  }
  function rzSeenAt(title) {
    return Math.max(Number(rzSeenMap("mf_codemap_seen")[title]) || 0,
                    Number(rzSeenMap("cs_mobile_rz_seen")[title]) || 0);
  }
  function markRzSeen(inst) {
    var ts = Number(inst && inst.redzone && inst.redzone.last_block_ts) || 0;
    if (!ts || rzSeenAt(inst.title) >= ts) return;
    var seen = rzSeenMap("cs_mobile_rz_seen");
    seen[inst.title] = ts;
    try { localStorage.setItem("cs_mobile_rz_seen", JSON.stringify(seen)); } catch (e) {}
  }
  function rzChip(inst) {
    var rz = inst && inst.redzone;
    if (!rz || inst.pending) return null;
    var zones = rz.zones || 0, breaches = rz.breaches || 0, planned = planPending(inst);
    if (breaches > 0)
      return { cls: "rz-breach", label: "⛔" + breaches,
               title: breaches + " red-zone file" + (breaches === 1 ? "" : "s") +
                      " changed on this branch — pushing is blocked until reverted." };
    if ((rz.last_block_ts || 0) > rzSeenAt(inst.title))
      return { cls: "rz-breach", label: "⛔", title: "A red zone blocked an edit since you last looked." };
    if (zones > 0 && (rz.guard === "off" || rz.guard === "arming"))
      return { cls: "rz-warn", label: "!",
               title: rz.guard === "off"
                 ? "Red-zone guard is off — MindFlock is re-arming it. Edits are detected, not blocked, until then."
                 : "Red-zone guard is arming — it takes effect on the agent's next tool call." };
    if (planned > 0)
      return { cls: "rz-warn rz-plan", label: "plan · " + planned, title: "Plan ready — review & Go" };
    if (zones > 0 && rz.guard === "guarded" && rz.mode === "green")
      return { cls: "rz-ok", label: "✓", title: "Scoped to its green zones — edits outside them are blocked." };
    if (zones > 0 && rz.guard === "guarded")
      return { cls: "rz-ok", label: "🛡",
               title: zones + " red zone" + (zones === 1 ? "" : "s") + " guarded — edits there are blocked." };
    return null;
  }

  // One failed poll is a blip; the second in a row says so where the status
  // line is (the desktop's words), and keeps saying it until a poll answers.
  function pollFailed() {
    pollFails += 1;
    if (pollFails >= 2) setStatus(UNREACHABLE);
    if (pollFails >= 2 && flock.on) { appEl.classList.add("fl-offline"); flockOfflineNote(); }
  }
  function pollAnswered() {
    if (pollFails >= 2 && statusEl.textContent === UNREACHABLE) setStatus("");
    if (pollFails >= 2 && flock.on) { appEl.classList.remove("fl-offline"); if (flock.state.screen === "home") flockNote(""); }
    pollFails = 0;
    pollOkAt = Date.now();
    listLoaded = true;
  }

  function poll() {
    // ?marks=1: the answer's X-MindFlock-Marks header says which of the
    // other reads moved (window.MindFlockMarks, mobile-home.js); an older
    // server ignores the query and sends none.
    return fetch("/api/instances?marks=1")
      // Only a 2xx list replaces `instances`: a 401, a 5xx or an error body
      // used to become [] here, and renderPicker then closed the open
      // terminal to show "No sessions yet".
      .then(function (r) {
        if (!r.ok) return null;
        return r.json().then(function (list) {
          var M = typeof window !== "undefined" ? window.MindFlockMarks : null;
          if (Array.isArray(list) && M) M.take(r);
          return list;
        });
      })
      .catch(function () { return null; })
      .then(function drawn(list) {
        if (!Array.isArray(list)) { pollFailed(); return; }
        // Everything below draws: while a finger is down it waits for the
        // press (mobile-press.js) and runs right after it, with this list.
        var press = typeof window !== "undefined" ? window.MindFlockPress : null;
        if (press && press.hold("poll", function () { drawn(list); })) return;
        pollAnswered();
        // A guest link's crossed-out rows (`locked`, backend.web.core.guests)
        // have no terminal to open: the phone lists only what it can show.
        // ...and a session being closed or deleted stays off the list until
        // the server has answered (withoutEnding).
        instances = withoutEnding(list.filter(function (i) { return !i.locked; }));
        voiceDialogRows(instances);
        // Re-render when the title set OR any attention state changes, so
        // markers move without a session being added/removed.
        var sig = instances.map(function (i) {
          var rz = rzChip(i);
          return attnRank(i) + i.title + "\u0000" + (i.name || "") + "\u0000" + sessionState(i).label +
            "\u0000" + (rz ? rz.label : "") + "\u0000" + (i.asking ? String(i.asking.ts) + String(i.asking.text || "") : "") +
            "\u0000" + verifyKey(i);
        }).join("|");
        if (sig !== poll._sig) { poll._sig = sig; renderPicker(); }
        // After renderPicker, before the dot: a session created from the "+"
        // sheet is selected the tick it shows up, and both of those read the
        // selection.
        claimPending();
        var marks = typeof window !== "undefined" ? window.MindFlockMarks : null;
        if (!marks || marks.due("fleet", approveAt, 0)) pollApprovals();
        // ...and after claimPending, because the session it just selected is
        // exactly the one that is still provisioning.
        attachWhenReady();
        updateDot();
        restartOnPoll();
        updateActions();
        updatePlanCard();
        updateFlightCard();
        updateVerifyCard();
        updateSetupCard();
        voiceOnPoll();
        askOnPoll();
        flockHome();
        workSync();
        smartKeysSync();
      })
      .catch(function () { /* transient; next tick retries */ });
  }

  // --- your devices: approve a join from the phone --------------------------
  // GET /api/fleet lists the requests waiting on this device and the copies
  // it holds for your other devices (`via`): approving one here answers it
  // there (the server relays it under the devices' key, with the code shown
  // here). Only a phone signed in to this device sees them — the server
  // leaves them out for anyone else. A push's tap opens /m#approve=<id>,
  // which flashes that card (or says it's gone).
  var approveEl = document.getElementById("approve-cards");
  var approveWanted = (/(?:^|[#&])approve=([0-9a-f]{16})/.exec(location.hash) || [])[1] || "";
  var approveSig = "";
  var approveBusy = false;
  function renderApprovals(reqs) {
    if (!approveEl || approveBusy) return;
    var sig = reqs.map(function (r) { return r.id; }).join(",") + "|" + approveWanted;
    if (sig === approveSig) return;
    approveSig = sig;
    approveEl.innerHTML = "";
    var missing = approveWanted && !reqs.some(function (r) { return r.id === approveWanted; });
    if (!reqs.length && !missing) {
      approveEl.classList.add("hidden");
      fitSoon();
      return;
    }
    reqs.forEach(function (r) {
      var card = document.createElement("div");
      card.className = "approve-card" + (r.id === approveWanted ? " flash" : "");
      card.setAttribute("data-approve", r.id);
      var who = r.host || r.device;
      var line = document.createElement("div");
      line.textContent = who + " wants to join your computers";
      var code = document.createElement("div");
      code.className = "approve-code";
      code.textContent = r.code || "";
      var note = document.createElement("div");
      note.className = "approve-note";
      note.textContent = "Check " + who + " shows the same code." +
        (r.via ? " It asked " + (r.via_host || r.via) + "." : "");
      var btns = document.createElement("div");
      btns.className = "approve-btns";
      [["approve", "Approve"], ["deny", "Deny"]].forEach(function (b) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "act" + (b[0] === "approve" ? " is-next" : "");
        btn.textContent = b[1];
        btn.addEventListener("click", function () { answerRequest(r, b[0]); });
        btns.appendChild(btn);
      });
      card.appendChild(line);
      card.appendChild(code);
      card.appendChild(note);
      card.appendChild(btns);
      approveEl.appendChild(card);
    });
    if (missing) {
      var gone = document.createElement("div");
      gone.className = "approve-card approve-note";
      gone.textContent = "That join request is gone — it was answered, or it expired.";
      approveEl.appendChild(gone);
    }
    approveEl.classList.remove("hidden");
    fitSoon();
  }
  function answerRequest(r, decision) {
    approveBusy = true;
    fetch("/api/fleet/requests/" + encodeURIComponent(r.id) + "/" + decision, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ via: r.via || "", code: r.code || "" }),
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (j) {
          setStatus(res.ok
            ? (decision === "approve" ? (r.host || r.device) + " is joining your computers" : "Denied " + (r.host || r.device))
            : (j && j.error) || "Couldn't answer (HTTP " + res.status + ")");
          setTimeout(function () { setStatus(""); }, 4000);
        });
      })
      .catch(function () { setStatus(UNREACHABLE); })
      .then(function () {
        approveBusy = false;
        if (r.id === approveWanted) approveWanted = "";
        approveSig = "";
        pollApprovals();
      });
  }
  var approveAt = 0;   // the last answered GET /api/fleet (MindFlockMarks "fleet")
  function pollApprovals() {
    if (!approveEl) return;
    var M = window.MindFlockMarks;
    var under = M ? M.mark("fleet") : undefined;
    fetch("/api/fleet")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (j) { approveAt = Date.now(); if (M) M.saw("fleet", under); }
        var reqs = (j && Array.isArray(j.requests)) ? j.requests : [];
        renderApprovals(reqs.filter(function (r) { return r && r.id; }));
      })
      .catch(function () { /* transient */ });
  }
  window.addEventListener("hashchange", function () {
    approveWanted = (/(?:^|[#&])approve=([0-9a-f]{16})/.exec(location.hash) || [])[1] || "";
    approveSig = "";
    pollApprovals();
  });

  // --- a plan waiting for Go (the Map's plan loop, from the phone) ----------
  // The row's `redzone.plan_pending` says the current session's agent wrote
  // its plan and waits; the card lists the plan (GET …/code-map/live, the
  // Map's own read) and gives the Map's two buttons: Go (naming the zones
  // added since the plan, as the Map's Go does) and Go — only the planned
  // files (POST …/code-map/go {scope_to_plan: true}). Built here, not in
  // mobile.html: it sits right under the approve cards.
  var PLAN_SHOWN = 8;
  var planEl = document.createElement("div");
  planEl.id = "plan-card";
  planEl.className = "hidden";
  planEl.setAttribute("aria-live", "polite");
  if (approveEl && approveEl.parentNode) approveEl.parentNode.insertBefore(planEl, approveEl.nextSibling);
  var planKey = "";
  var planBusy = false;
  // The plan a Go just answered: kept hidden while a poll still carries it.
  var planGone = { key: "", at: 0 };
  function hidePlanCard() {
    if (planEl.classList.contains("hidden")) return;
    planEl.classList.add("hidden");
    planEl.innerHTML = "";
    fitSoon();
  }
  function updatePlanCard() {
    if (!planEl) return;
    var inst = currentInst();
    if (inst) markRzSeen(inst);
    var n = inst && inst.status !== "paused" ? planPending(inst) : 0;
    if (!n) { planKey = ""; hidePlanCard(); return; }
    var key = inst.title + "|" + n;
    if (key === planGone.key && Date.now() - planGone.at < 15000) { hidePlanCard(); return; }
    if (key === planKey) { planButtons(); return; }
    planKey = key;
    var title = inst.title;
    // A `since` past any record keeps the feed out of the answer.
    fetch("/api/instances/" + encodeURIComponent(title) + "/code-map/live?since=1e12")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (planKey !== key) return;
        var plan = (j && j.plan) || {};
        var items = Array.isArray(plan.items) ? plan.items.filter(function (it) { return it && it.path; }) : [];
        var planTs = Number(plan.ts) || 0;
        var zones = (j && Array.isArray(j.zones)) ? j.zones : [];
        var goZones = zones.filter(function (z) {
          return z && z.id && !z.waived && (Number(z.created) || 0) > planTs;
        });
        renderPlanCard(title, n, items, goZones);
      })
      .catch(function () { if (planKey === key) planKey = ""; /* the next tick retries */ });
  }
  function renderPlanCard(title, n, items, goZones) {
    planEl.innerHTML = "";
    var card = document.createElement("div");
    card.className = "approve-card plan-card";
    var head = document.createElement("div");
    head.className = "plan-head";
    head.textContent = "Plan ready — review & Go";
    card.appendChild(head);
    var list = document.createElement("ul");
    list.className = "plan-items";
    items.slice(0, PLAN_SHOWN).forEach(function (it) {
      var li = document.createElement("li");
      var p = document.createElement("span");
      p.className = "plan-path";
      p.textContent = it.path + (it.new ? " (new)" : "");
      li.appendChild(p);
      if (it.intent) {
        var why = document.createElement("span");
        why.className = "plan-intent";
        why.textContent = " — " + it.intent;
        li.appendChild(why);
      }
      if (it.blocked || it.outside) {
        li.className = "plan-flag";
        li.title = it.blocked ? "In a red zone" : "Outside the green zones";
      }
      list.appendChild(li);
    });
    card.appendChild(list);
    var more = items.length - PLAN_SHOWN;
    var note = document.createElement("div");
    note.className = "approve-note";
    note.textContent = (items.length ? (more > 0 ? "+" + more + " more. " : "") : n + " planned file" + (n === 1 ? "" : "s") + ". ") +
      "Only the planned files also keeps the agent to them (green zones).";
    card.appendChild(note);
    var btns = document.createElement("div");
    btns.className = "approve-btns";
    var nz = goZones.length;
    var ids = goZones.map(function (z) { return z.id; });
    [[false, nz ? "Go — with " + nz + " zone" + (nz === 1 ? "" : "s") : "Go"],
     [true, "Go — only the planned files"]].forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "act plan-go" + (b[0] ? "" : " is-next");
      btn.textContent = b[1];
      btn.addEventListener("click", function () { goPlan(title, ids, b[0]); });
      btns.appendChild(btn);
    });
    card.appendChild(btns);
    planEl.appendChild(card);
    planEl.classList.remove("hidden");
    planButtons();
    fitSoon();
  }
  // --- a flight perched on you (docs/flights.md) -----------------------------
  // The row's `flight` says the session's flight is perched on you (a `you`
  // stop): a card under the plan card names it (the bird, "Ticket to merge ·
  // Perch: Approve the merge") with the desktop strip's two buttons, Done and
  // Skip (POST
  // /api/flights/<id>/steps/<step>/done | /skip). Built here, like the plan
  // card; the checklist ticks stay on the desktop.
  var flightEl = document.createElement("div");
  flightEl.id = "flight-card";
  flightEl.className = "hidden";
  flightEl.setAttribute("aria-live", "polite");
  if (planEl.parentNode) planEl.parentNode.insertBefore(flightEl, planEl.nextSibling);
  var flightKey = "";
  var flightBusy = false;
  function updateFlightCard() {
    var inst = currentInst();
    if (!flightWaitsOnYou(inst)) {
      flightKey = "";
      if (!flightEl.classList.contains("hidden")) {
        flightEl.classList.add("hidden");
        flightEl.innerHTML = "";
        fitSoon();
      }
      return;
    }
    var fl = inst.flight;
    var key = inst.title + "|" + fl.id + "|" + fl.step.id;
    if (key === flightKey) return;
    flightKey = key;
    flightEl.innerHTML = "";
    var card = document.createElement("div");
    card.className = "approve-card flight-card";
    var head = document.createElement("div");
    head.className = "flight-head";
    // The bird (the desktop's glyph, lib Bird.tsx), never a plane.
    head.innerHTML =
      '<svg class="flight-bird" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M2 9.5c3.4-2.8 6.8-2.3 10 2 3.2-4.3 6.6-4.8 10-2"/></svg>';
    var words = document.createElement("span");
    words.textContent = typeof flock !== "undefined" && flock.on ? flockRouteAt(inst, String(fl.step.title || "your step"))
                                 : (fl.plan_name || "Route") + " · " + youStepLabel(fl.step.title);
    head.appendChild(words);
    card.appendChild(head);
    var btns = document.createElement("div");
    btns.className = "approve-btns";
    [["done", "Done"], ["skip", "Skip"]].forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "act flight-act" + (b[0] === "done" ? " is-next" : "");
      btn.textContent = b[1];
      btn.addEventListener("click", function () { flightStep(fl.id, fl.step.id, b[0], inst); });
      btns.appendChild(btn);
    });
    card.appendChild(btns);
    flightEl.appendChild(card);
    flightEl.classList.remove("hidden");
    fitSoon();
  }
  // --- a repository's commands waiting for your approval ----------------------
  // A repository's .mindflock.toml names commands MindFlock runs by itself
  // (setup_commands in each new worktree, check_command before a push); they
  // run only once a person approved their exact text (core/setup_trust.py).
  // Until then the row's setup (or check) reads state "approval" with
  // {id, repo, kind, hash, text, summary}: this card says what waits, shows
  // the exact text, and answers it (POST /api/setup-trust/approve | decline
  // {id, hash}), as the desktop pane's card does. A server without setup
  // approvals never sends that state, and the card never shows.
  var setupEl = document.createElement("div");
  setupEl.id = "setup-card";
  setupEl.className = "hidden";
  setupEl.setAttribute("aria-live", "polite");
  if (flightEl.parentNode) flightEl.parentNode.insertBefore(setupEl, flightEl.nextSibling);
  var setupKey = "";
  var setupBusy = false;
  var SETUP_WHAT = { setup: "setup commands", check: "check command", script: "script" };
  function setupWaiting(inst) {
    if (!inst) return null;
    var s = inst.setup, c = inst.check;
    if (s && s.state === "approval" && s.approval && s.approval.id) return s.approval;
    if (c && c.state === "approval" && c.approval && c.approval.id) return c.approval;
    return null;
  }
  function setupLead(r) {
    var when = r.kind === "setup" ? "Nothing of it has run; this session's queued prompts wait for your answer."
      : r.kind === "check" ? "It has not run; pushing waits until it runs and passes."
      : "It has not run.";
    return (r.repo || "This repository") + " asks MindFlock to run new or changed " + (SETUP_WHAT[r.kind] || "commands") + ". " + when;
  }
  function updateSetupCard() {
    var inst = currentInst();
    var r = setupWaiting(inst);
    if (!r) {
      setupKey = "";
      if (!setupEl.classList.contains("hidden")) {
        setupEl.classList.add("hidden");
        setupEl.innerHTML = "";
        fitSoon();
      }
      return;
    }
    var key = inst.title + "|" + r.id + "|" + r.hash;
    if (key === setupKey) return;
    setupKey = key;
    setupEl.innerHTML = "";
    var card = document.createElement("div");
    card.className = "approve-card setup-card";
    var head = document.createElement("div");
    head.className = "setup-head";
    var strong = document.createElement("strong");
    strong.textContent = "Waiting for your approval. ";
    head.appendChild(strong);
    head.appendChild(document.createTextNode(setupLead(r)));
    card.appendChild(head);
    var pre = document.createElement("pre");
    pre.className = "setup-text";
    pre.setAttribute("aria-label", "The exact text that would run");
    pre.textContent = String(r.text || "");
    card.appendChild(pre);
    var err = document.createElement("div");
    err.className = "new-error hidden";
    var btns = document.createElement("div");
    btns.className = "approve-btns";
    [["approve", "Approve and run"], ["decline", "Don't run"]].forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "act setup-act" + (b[0] === "approve" ? " is-next" : "");
      btn.textContent = b[1];
      btn.addEventListener("click", function () { setupAnswer(r, b[0], err); });
      btns.appendChild(btn);
    });
    card.appendChild(btns);
    var hash = document.createElement("div");
    hash.className = "approve-note";
    hash.textContent = "SHA-256 " + String(r.hash || "").slice(0, 12);
    card.appendChild(hash);
    card.appendChild(err);
    setupEl.appendChild(card);
    setupEl.classList.remove("hidden");
    fitSoon();
  }
  function setupAnswer(r, how, errEl) {
    if (setupBusy) return;
    setupBusy = true;
    setupEl.querySelectorAll(".setup-act").forEach(function (b) { b.disabled = true; });
    fetch("/api/setup-trust/" + how, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: r.id, hash: r.hash }),
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (j) {
        if (!res.ok) throw new Error((j && j.error) || ("HTTP " + res.status));
        flashStatus(how === "approve" ? "Approved: running it now." : "Not run. The same text will ask again next time.");
        setupKey = "";
        setTimeout(poll, 600);
      });
    }).catch(function (e) {
      errEl.textContent = (how === "approve" ? "Couldn't approve: " : "Couldn't decline: ") + errText(e, "error");
      errEl.classList.remove("hidden");
    }).then(function () {
      setupBusy = false;
      setupEl.querySelectorAll(".setup-act").forEach(function (b) { b.disabled = false; });
    });
  }

  function flightStep(id, step, verb, inst) {
    if (flightBusy) return;
    flightBusy = true;
    flightEl.querySelectorAll(".flight-act").forEach(function (b) { b.disabled = true; });
    // Another device's route moves on there, by its session; an id gone
    // here is asked again by the session (routeFetch).
    var act = routeAction(inst, { id: id, step: { id: step } }, verb);
    act.send()
      .then(function (x) {
        if (!x.r.ok) throw new Error(act.words(x.r.status, x.j));
        flashStatus(verb === "done" ? "done — the route carries on" : "skipped — the route carries on");
        setTimeout(poll, 600);
      }, function (e) {
        var w = act.words(0, null);
        throw w ? new Error(w) : e;
      })
      .catch(function (err) { setStatus((verb === "done" ? "Done" : "Skip") + " failed: " + errText(err, "error")); })
      .then(function () {
        flightBusy = false;
        flightKey = "";
        flightEl.querySelectorAll(".flight-act").forEach(function (b) { b.disabled = false; });
      });
  }

  // --- a verify waiting on you (components/behaviors/VerifyConfirm.tsx) ----
  // The session's own agent checked what it can (`verify.state ===
  // "needs_you"`); the steps only a person can do are listed — each with what
  // should happen — over the desktop's two answers: Confirm verified, and
  // Not verified…, which opens an inline note the agent gets (never
  // window.prompt: Electron has none, and the phone keeps the one rule).
  // Drawn on the current session's card (under the flight card) and under the
  // session's row in the Sessions sheet; both post
  // POST /api/test-plans/{plan}/confirm (postVerifyConfirm).
  //
  // The open note and what is typed in it are kept per plan, so a poll that
  // redraws the Sessions sheet (or the card) doesn't lose them; a press in
  // flight is per plan too, so the card and the sheet can't answer twice.
  var verifyDrafts = {};   // plan → { open: bool, note: string }
  var verifyBusy = {};     // plan → "yes" | "no" while its request is out
  function verifyStepsEl(steps) {
    var ol = document.createElement("ol");
    ol.className = "vc-steps";
    ol.setAttribute("aria-label", "Steps for you");
    (steps || []).forEach(function (s) {
      var li = document.createElement("li");
      li.className = "vc-step";
      var t = document.createElement("span");
      t.className = "vc-step-text";
      t.textContent = String(s.text || "").trim();
      li.appendChild(t);
      var paste = pasteBoxEl(s.paste);
      if (paste) li.appendChild(paste);
      var expect = String(s.expect || "").trim();
      if (expect) {
        var e = document.createElement("span");
        e.className = "vc-step-expect";
        e.textContent = "Expect: " + expect;
        li.appendChild(e);
      }
      ol.appendChild(li);
    });
    return ol;
  }
  // The steps and the two answers for one session's verify, or null when it
  // isn't waiting on a person.
  function verifyConfirmEl(inst) {
    var v = verifyOf(inst);
    if (!v || v.state !== "needs_you" || !v.plan) return null;
    var plan = String(v.plan);
    var draft = verifyDrafts[plan] || (verifyDrafts[plan] = { open: false, note: "" });
    var box = document.createElement("div");
    box.className = "vc-confirm";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", "Confirm verified");
    box.setAttribute("data-plan", plan);
    if ((v.human_steps || []).length) box.appendChild(verifyStepsEl(v.human_steps));
    var acts = document.createElement("div");
    acts.className = "vc-acts";
    box.appendChild(acts);
    var msg = document.createElement("div");
    msg.className = "vc-msg";
    msg.setAttribute("role", "status");
    box.appendChild(msg);
    function button(cls, label, title, run) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "act " + cls;
      b.textContent = label;
      if (title) b.title = title;
      b.disabled = !!verifyBusy[plan];
      b.addEventListener("click", run);
      acts.appendChild(b);
      return b;
    }
    function paint() {
      acts.innerHTML = "";
      var busy = verifyBusy[plan] || "";
      if (!draft.open) {
        button("is-next vc-yes", busy === "yes" ? "…" : "Confirm verified",
          "You did the steps above and they behaved as expected — verification is complete",
          function () { send(true); });
        button("vc-no", "Not verified…", "Something didn't behave — say what, and the agent gets it",
          function () { draft.open = true; msg.textContent = ""; paint(); focusNote(); });
        return;
      }
      var input = document.createElement("input");
      input.type = "text";
      input.className = "vc-note";
      input.placeholder = "What did you see? The agent gets this";
      input.setAttribute("aria-label", "What wasn't verified");
      input.setAttribute("autocomplete", "off");
      input.setAttribute("data-plan", plan);
      input.value = draft.note;
      input.disabled = !!busy;
      input.addEventListener("input", function () { draft.note = input.value; });
      input.addEventListener("keydown", function (ev) {
        ev.stopPropagation();
        if (ev.key === "Enter") { ev.preventDefault(); send(false); }
        else if (ev.key === "Escape") { ev.preventDefault(); draft.open = false; paint(); }
      });
      acts.appendChild(input);
      button("is-next vc-send", busy === "no" ? "…" : "Not verified", "", function () { send(false); });
      button("vc-cancel", "Cancel", "", function () { draft.open = false; paint(); });
    }
    function focusNote() {
      var el = acts.querySelector ? acts.querySelector(".vc-note") : null;
      if (el && el.focus) el.focus();
    }
    function send(verified) {
      if (verifyBusy[plan]) return;
      verifyBusy[plan] = verified ? "yes" : "no";
      msg.textContent = "";
      paint();
      postVerifyConfirm(plan, verified, verified ? "" : draft.note)
        .then(function () {
          delete verifyDrafts[plan];
          flashStatus(verifyConfirmWords(verified, null));
        }, function (err) {
          // Said where it was pressed (the card or the sheet, which stays up)
          // and in the status line, as the flight card's Done says it.
          var words = verifyConfirmWords(verified, err);
          msg.textContent = words;
          flashStatus(words);
        })
        .then(function () {
          delete verifyBusy[plan];
          paint();
          setTimeout(poll, 600);
        });
    }
    paint();
    return box;
  }
  // The current session's card: under the flight card, built here like it.
  var verifyEl = document.createElement("div");
  verifyEl.id = "verify-card";
  verifyEl.className = "hidden";
  verifyEl.setAttribute("aria-live", "polite");
  if (flightEl.parentNode) flightEl.parentNode.insertBefore(verifyEl, flightEl.nextSibling);
  var verifyCardKey = "";
  // What the card shows — a new key redraws it; the same key leaves it (and
  // a note being typed) alone.
  function verifyKey(inst) {
    var v = verifyOf(inst);
    if (!v || v.state !== "needs_you" || !v.plan) return "";
    return [inst.title, v.plan, v.at || "", (v.human_steps || []).map(function (s) {
      return String(s.id) + ":" + String(s.text || "") + ":" + String(s.expect || "");
    }).join(",")].join("|");
  }
  function updateVerifyCard() {
    var inst = currentInst();
    var key = inst ? verifyKey(inst) : "";
    if (!key) {
      verifyCardKey = "";
      if (!verifyEl.classList.contains("hidden")) {
        verifyEl.classList.add("hidden");
        verifyEl.innerHTML = "";
        fitSoon();
      }
      return;
    }
    if (key === verifyCardKey) return;
    verifyCardKey = key;
    verifyEl.innerHTML = "";
    var card = document.createElement("div");
    card.className = "approve-card verify-card";
    var head = document.createElement("div");
    head.className = "vc-head";
    head.textContent = REASON_LABEL.verify_confirm + " — the agent did its steps; do yours, then confirm";
    card.appendChild(head);
    card.appendChild(verifyConfirmEl(inst));
    verifyEl.appendChild(card);
    verifyEl.classList.remove("hidden");
    fitSoon();
  }

  // Like the Map's: no Go while the agent waits on a question in the terminal.
  function planButtons() {
    var inst = currentInst();
    var asking = !!inst && inst.activity === "clarify";
    planEl.querySelectorAll(".plan-go").forEach(function (btn) {
      btn.disabled = planBusy || asking;
      btn.title = asking ? "The agent is asking something in the terminal — answer it first" : "";
    });
  }
  function goPlan(title, zoneIds, scopeToPlan) {
    planBusy = true;
    planButtons();
    postFor(title, "code-map/go", { zone_ids: zoneIds, scope_to_plan: scopeToPlan })
      .then(function (j) {
        var told = j && j.told;
        flashStatus(told === "sent" ? "Sent to the agent."
          : told === "queued" ? "Queued — it goes to the agent when this turn ends."
          : "Couldn't reach the agent" + (j && j.reason ? ": " + j.reason : "."));
        if (told) {
          planGone = { key: planKey, at: Date.now() };
          hidePlanCard();
        }
      })
      .catch(function (err) { setStatus(errText(err, UNREACHABLE)); })
      .then(function () {
        planBusy = false;
        planKey = "";
        planButtons();
        setTimeout(poll, 800);
      });
  }

  // --- touch scrollback ------------------------------------------------------
  // The agent TUI runs on tmux's alt screen, so xterm's local scrollback is
  // empty — the history lives on the tmux side. Same trick as the desktop
  // grid's attachWheelScroll (app.js): translate a vertical one-finger drag
  // into SGR mouse-wheel ticks sent straight down the PTY; tmux (`mouse on`)
  // turns them into copy-mode scrolling. Natural direction — content follows
  // the finger. A drag only becomes a scroll once it is clearly vertical, so
  // a tap still focuses the terminal (and pops the soft keyboard) and
  // multi-touch gestures are left alone.
  function sendWheelTicks(clientX, clientY, up, count) {
    if (!term || !ws || ws.readyState !== WebSocket.OPEN) return false;
    var rect = termHost.getBoundingClientRect();
    var cols = term.cols || 80, rows = term.rows || 24;
    var cellW = rect.width / cols || 8, cellH = rect.height / rows || 16;
    var col = Math.max(1, Math.min(cols, Math.floor((clientX - rect.left) / cellW) + 1));
    var row = Math.max(1, Math.min(rows, Math.floor((clientY - rect.top) / cellH) + 1));
    var btn = up ? 64 : 65;
    var seq = "";
    for (var i = 0; i < count; i++) seq += "\x1b[<" + btn + ";" + col + ";" + row + "M";
    ws.send(seq);
    return true;
  }
  // The phone's own scroll speed (⋯ → Scroll speed; synced setting
  // ui.mobile_scroll_speed): `speed` lines per terminal row the finger drags.
  // Each wheel tick scrolls `perTick` lines — the desktop's wheel speed,
  // bound globally in tmux — so a drag sends speed / perTick ticks per row
  // and the desktop setting no longer moves the phone. Defaults are today's
  // feel: 3 lines a row at the desktop's default of 1 line a tick.
  var TOUCH_SPEED_STEPS = [1, 2, 3, 4, 6, 8];
  var TOUCH_SCROLL_MAX_TICKS = 48;      // per move event: a flick, not a flood
  var TOUCH_SPEED_STALE_MS = 60000;     // re-read the speeds once a minute of use
  var touchSpeed = { speed: 3, def: 3, min: 1, max: 8, perTick: 1, at: 0 };
  // Lines tmux scrolls per wheel tick at desktop speed `desktop` (pure; the
  // server's terminal.scroll_lines_per_tick): the whole-line part, never
  // below one — the sub-line part is the desktop browser eating ticks, which
  // the phone's ticks never pass through.
  function tmuxLinesPerTick(desktop) {
    var n = Number(desktop);
    if (!isFinite(n) || n <= 0) return 1;
    return Math.max(1, Math.round(n));
  }
  // Ticks to send for a drag of `cells` rows at `speed` lines a row when one
  // tick scrolls `perTick` lines (pure). `carry` is the part of a tick the
  // earlier moves owed, so a slow drag (or speed < perTick) still moves.
  function touchScrollTicks(cells, speed, perTick, carry) {
    var want = cells * speed / (perTick > 0 ? perTick : 1) + (carry > 0 ? carry : 0);
    var ticks = Math.floor(want + 1e-9);
    return { ticks: ticks, carry: Math.max(0, want - ticks) };
  }
  // "3 lines per row dragged (default)" — the sheet row's hint (pure).
  function touchSpeedHint(speed, def) {
    return speed + (speed === 1 ? " line" : " lines") + " per row dragged" +
      (speed === def ? " (default)" : "");
  }
  // The server's answer (GET/POST /api/mobile-scroll-speed) into touchSpeed.
  function applyTouchSpeed(j) {
    if (!j) return;
    var n = Number(j.speed);
    if (isFinite(n) && n > 0) touchSpeed.speed = n;
    if (isFinite(Number(j["default"]))) touchSpeed.def = Number(j["default"]);
    if (isFinite(Number(j.min))) touchSpeed.min = Number(j.min);
    if (isFinite(Number(j.max))) touchSpeed.max = Number(j.max);
    touchSpeed.perTick = isFinite(Number(j.lines_per_tick)) && Number(j.lines_per_tick) >= 1
      ? Number(j.lines_per_tick) : tmuxLinesPerTick(j.desktop);
    touchSpeed.at = Date.now();
  }
  function loadTouchSpeed() {
    touchSpeed.at = Date.now();   // one read in flight at a time
    return fetch("/api/mobile-scroll-speed")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(applyTouchSpeed)
      .catch(function () { /* offline — keep the last speeds */ });
  }
  loadTouchSpeed();

  var touchLast = null, touchScrolling = false, touchCarry = 0, touchUp = null;
  termHost.addEventListener("touchstart", function (ev) {
    if (ev.touches.length !== 1) { touchLast = null; return; }  // pinch etc.
    touchLast = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
    touchScrolling = false;
    touchCarry = 0; touchUp = null;
    // The desktop speed can change under us (Settings, sync): re-read it now
    // and then; this drag uses the speeds we have.
    if (Date.now() - touchSpeed.at > TOUCH_SPEED_STALE_MS) loadTouchSpeed();
  }, { capture: true, passive: true });
  termHost.addEventListener("touchmove", function (ev) {
    if (!touchLast || ev.touches.length !== 1) return;
    var t = ev.touches[0];
    var dy = t.clientY - touchLast.y, dx = t.clientX - touchLast.x;
    if (!touchScrolling) {
      if (Math.abs(dy) < 8 || Math.abs(dy) <= Math.abs(dx)) return;  // not (yet) a vertical drag
      touchScrolling = true;
    }
    var cellH = termHost.getBoundingClientRect().height / ((term && term.rows) || 24) || 16;
    // touchSpeed.speed lines per row dragged (default 3: a 1:1 finger-to-line
    // mapping feels glacial on a phone, ~40 rows to a full swipe), whatever
    // the desktop's lines per tick. A turn of direction drops what was owed.
    var up = dy > 0;   // finger moving down reveals earlier output = wheel up
    if (touchUp !== up) { touchCarry = 0; touchUp = up; }
    var step = touchScrollTicks(Math.abs(dy) / cellH, touchSpeed.speed, touchSpeed.perTick, touchCarry);
    if (step.ticks > 0 &&
        !sendWheelTicks(t.clientX, t.clientY, up, Math.min(TOUCH_SCROLL_MAX_TICKS, step.ticks))) return;
    touchCarry = step.carry;
    touchLast = { x: t.clientX, y: t.clientY };  // the distance is in ticks + carry now
    ev.preventDefault();   // no page bounce, no synthetic tap after the drag
    ev.stopPropagation();
  }, { capture: true, passive: false });
  termHost.addEventListener("touchend", function () {
    touchLast = null; touchScrolling = false;
  }, { capture: true, passive: true });

  // --- compose box -----------------------------------------------------------
  // A normal phone text field: native paste / autocorrect / cursor handling,
  // then the whole line goes down the PTY at once, followed by Enter. Raw
  // keystroke mode (tap the terminal) and the soft-key bar keep working —
  // arrows/ctrl always act on the PTY directly, even while composing.
  var composeEl = document.getElementById("compose");
  var sendBtn = document.getElementById("send");
  // Where Send takes the draft (pure: tests run it under node). "new" — no
  // session yet: what you typed is what to work on, so it opens the new-
  // session sheet with it filled in; "hold" — the terminal isn't connected
  // (reconnecting, paused): the draft stays in the box; "send" — down the PTY.
  // Both used to clear the box with nothing sent, so the words just vanished.
  function composeTarget(hasSession, connected) {
    if (!hasSession) return "new";
    return connected ? "send" : "hold";
  }
  function sendCompose() {
    var text = composeEl.value;
    // Flock: what you type goes where composeTo says — a new session from
    // Home, the session on screen from its screen, and nowhere else. This is
    // decided first, so voice mode and Everything (which send to their own
    // session) never take a draft typed on Home.
    var flockTo = flock.on ? FL.composeTo(flock.state) : null;
    var flockOff = !!flockTo && (flockTo.kind === "new" || flockTo.title !== current);
    if (!flockOff) {
      if (voiceTakesSend()) { readerAfterSend(); return; }   // voice mode: the draft goes through POST /send
      if (everythingTakesSend()) { readerAfterSend(); return; }   // Everything: so does a typed one (say:true)
    }
    // The terminal off screen (Reader) holds no socket by design: what is
    // typed there goes through the server (POST /send), not "not connected".
    // So does a draft for a sleeping session, whose agent terminal is not
    // attached while it sleeps: the server wakes it and types it once it is
    // up ("Wakes on your next message", ASLEEP_LINE).
    var sockOpen = !!(ws && ws.readyState === WebSocket.OPEN);
    var target = composeTarget(!!current, sockOpen || (!!current && (!termOnScreen() || agentAsleep(current))));
    if (flockTo) {
      if (flockTo.kind === "new") target = "new";
      else if (flockTo.title !== current) target = "hold";
    }
    if (target === "new") {
      openNewSheet();
      newTextEl.value = text.trim();
      composeEl.value = "";
      autosizeCompose();
      // From Flock Home the words are already the answer to "what should it
      // work on?": read them now, straight to "Start this session?".
      if (flockTo && newTextEl.value) describeIt();
      return;
    }
    if (target === "hold") {
      if (text && statusEl.classList.contains("hidden"))
        setStatus("not connected — your message is still here; Send again once it's back");
      return;
    }
    if (text) {
      // Type the draft, then press Enter as a SEPARATE keystroke a beat
      // later: a TUI like claude treats a rapid burst as a paste, and a \r
      // inside a paste becomes a newline in its input box instead of a
      // submit. The gap ends the paste burst so the Enter actually sends.
      // A shared-file code (file:k7m2, or an old hub:k7m2) goes in
      // expanded: the agent gets the item's path, name and kind (HUB section).
      hubAttached = {};
      // The socket at the moment of Send: a later step (the hub lookup, the
      // Enter a beat after) goes to it or nowhere, never to a session opened since.
      var sock = ws;
      var sendHere = function (d) { if (ws === sock) send(d); };
      if (looksLikePaths(text) || !sockOpen) {
        // A path (or no socket: Reader is on screen): through the server, which carries a file named by a path
        // here to the session's computer (and types its path there), and
        // never types into a question that opened meanwhile. If that fails,
        // nothing is sent and the words come back to the box.
        var pathTo = current, draft = text;
        setStatus("sending…");
        fetch("/api/instances/" + encodeURIComponent(pathTo) + "/send", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: draft, dialog_safe: true }),
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (!r.ok) throw new Error((j && j.error) || "HTTP " + r.status);
            flashStatus((j && j.paste_note) || "sent to " + nameOf(pathTo), j && j.paste_note ? 5000 : 2500);
          });
        }).catch(function (err) {
          if (!composeEl.value) { composeEl.value = draft; autosizeCompose(); }
          flashStatus(errText(err, "not sent"), 6000);
        });
      } else if (HUB_REF_RE.test(text) && hubHere()) {
        hubExpand(text).then(function (typed) {
          sendHere(typed);
          setTimeout(function () { sendHere("\r"); }, 150);
        });
      } else {
        send(text);
        setTimeout(function () { sendHere("\r"); }, 150);
      }
    } else if (!sockOpen) {
      // Bare Enter with no socket: the server presses it on what is typed.
      var enterTo = current;
      fetch("/api/instances/" + encodeURIComponent(enterTo) + "/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enter: true }),
      }).then(function (r) {
        if (!r.ok) return r.json().catch(function () { return {}; }).then(function (j) { throw new Error((j && j.error) || "HTTP " + r.status); });
      }).catch(function (err) { flashStatus(errText(err, "not sent"), 6000); });
    } else {
      send("\r");        // empty Send = bare Enter — confirms TUI prompts
    }
    readerAfterSend();
    composeEl.value = "";
    autosizeCompose();
    hubRenderChips();
    composeEl.focus();   // keep the keyboard up for the next message
  }
  // Grow with the draft (paste a paragraph and still see it) up to ~5 rows.
  function autosizeCompose() {
    composeEl.style.height = "auto";
    composeEl.style.height = Math.min(composeEl.scrollHeight, 120) + "px";
    fitSoon();           // the terminal shrinks/grows with the composer
  }
  composeEl.addEventListener("input", autosizeCompose);
  composeEl.addEventListener("keydown", function (ev) {
    // Enter sends (like a chat box); Shift+Enter inserts a newline in the
    // draft (hardware keyboards / multiline pastes).
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); sendCompose(); }
  });
  // pointerdown + preventDefault so tapping Send never blurs the compose box
  // (a blur would dismiss the soft keyboard between messages).
  sendBtn.addEventListener("pointerdown", function (ev) {
    ev.preventDefault();
    sendCompose();
  });

  // --- HUB -----------------------------------------------------------------
  // Shared files (internally "the hub": backend core/hub.py; docs/web-ui.md
  // "Shared files"): one shared place per MindFlock home for files, pictures
  // and snippets every session can use. 📎 beside the compose box: pick a
  // photo or file (the phone's own picker: library, camera or files) → it
  // goes into Shared files (source=phone) and its code (file:k7m2) into the
  // message → Send. A message holding a code (file:, or the first hub:) is
  // expanded (POST /api/hub/expand) before it goes down the PTY, so the agent
  // gets the item's path, name and kind. They are THIS computer's: a session
  // on another device gets nothing from them. The sheet ticks several items
  // (a checkbox per row) and adds them all to the message at once.
  var hubAttachBtn = document.getElementById("hub-attach");
  var hubFileEl = document.getElementById("hub-file");
  var hubSheet = document.getElementById("hub-sheet");
  var hubListEl = document.getElementById("hub-list");
  var hubErrEl = document.getElementById("hub-error");
  var hubChipsEl = document.getElementById("hub-chips");
  // What the message carries from Shared files: ref -> item, shown as chips
  // (thumbnail, name, ✕) above the box — the confirmation a status line
  // drawn over the terminal never was.
  var hubAttached = {};
  // A picture's thumbnail: this device's item, or another device's small
  // one (its checked thumbnail — a bigger one is never pulled just to draw).
  function hubThumbUrl(it) {
    if (it.remote) {
      return it.size <= 512 * 1024
        ? "/api/hub/devices/" + encodeURIComponent(it.remote.device) + "/items/" + encodeURIComponent(it.remote.id) + "/thumb"
        : "";
    }
    return "/api/hub/items/" + encodeURIComponent(it.id) + "/raw";
  }
  function hubChipThumb(it) {
    var t;
    if (it.kind === "image" && hubThumbUrl(it)) {
      t = document.createElement("img");
      t.src = hubThumbUrl(it);
      t.alt = "";
    } else {
      t = document.createElement("span");
      var m = /\.([A-Za-z0-9]{1,4})$/.exec(it.name || "");
      t.textContent = m ? m[1] : (it.kind === "text" ? "txt" : "file");
    }
    t.className = "hub-chip-thumb";
    return t;
  }
  function hubRenderChips() {
    var text = composeEl.value || "";
    hubChipsEl.innerHTML = "";
    var shown = 0;
    Object.keys(hubAttached).forEach(function (ref) {
      if (text.toLowerCase().indexOf(ref) < 0) { delete hubAttached[ref]; return; }
      var it = hubAttached[ref];
      var chip = document.createElement("span");
      chip.className = "hub-chip";
      chip.appendChild(hubChipThumb(it));
      var nm = document.createElement("span");
      nm.className = "hub-chip-name";
      nm.textContent = it.name;
      chip.appendChild(nm);
      var x = document.createElement("button");
      x.type = "button";
      x.className = "hub-chip-x";
      x.textContent = "✕";
      x.setAttribute("aria-label", "Take " + it.name + " out of the message");
      x.addEventListener("click", function () {
        var re = new RegExp("(^|[^A-Za-z0-9_./:@-])" + ref + "(?![A-Za-z0-9_]) ?", "gi");
        composeEl.value = composeEl.value.replace(re, "$1").replace(/ {2,}/g, " ");
        delete hubAttached[ref];
        hubRenderChips();
        autosizeCompose();
        composeEl.focus();
      });
      chip.appendChild(x);
      hubChipsEl.appendChild(chip);
      shown++;
    });
    hubChipsEl.classList.toggle("hidden", !shown);
    fitSoon();
  }
  function hubAttach(it) {
    hubAttached[it.ref] = it;
    insertIntoCompose((composeEl.value && !/\s$/.test(composeEl.value) ? " " : "") + it.ref + " ");
    hubRenderChips();
  }
  composeEl.addEventListener("input", hubRenderChips);
  // A reference, not glued to a word or path before it (the server's rule).
  // (It may name the device holding the item: file@mac-mini:k7m2.)
  var HUB_REF_RE = /(^|[^A-Za-z0-9_./:@-])(?:file|hub)(?:@[A-Za-z0-9][A-Za-z0-9-]{0,62})?:[A-Za-z0-9]{4,8}(?![A-Za-z0-9_])/i;
  function hubHere() { return !current || String(current).indexOf("::") < 0; }
  function hubSize(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + " bytes";
    if (n < 1048576) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }
  function hubWho(it) {
    if (it.origin && it.origin.device) return "from " + (it.origin.name || it.origin.device);
    if (it.by === "session") return "session " + (it.by_name || "?");
    if (it.by === "device") return "device " + (it.by_name || "?");
    return it.by === "phone" ? "your phone" : "you";
  }
  function hubUpload(file) {
    var q = "?source=phone&name=" + encodeURIComponent(file.name || "photo");
    return fetch("/api/hub/items" + q, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error((j && j.error) || "couldn't add it (" + r.status + ")");
        return j;
      });
    });
  }
  function hubAddFiles(files, intoCompose) {
    var list = Array.prototype.slice.call(files || []);
    if (!list.length) return Promise.resolve([]);
    flashStatus("adding " + (list.length === 1 ? (list[0].name || "the photo") : list.length + " files") + " to Shared files…");
    var refs = [];
    var chain = Promise.resolve();
    list.forEach(function (f) {
      chain = chain.then(function () {
        return hubUpload(f).then(function (it) { refs.push(it); });
      });
    });
    return chain.then(function () {
      if (intoCompose && refs.length) {
        // The chips above the box say what is attached: no status line.
        refs.forEach(hubAttach);
        setStatus("");
      } else if (refs.length) {
        flashStatus("added " + (refs.length === 1 ? refs[0].name + " — " + refs[0].ref : refs.length + " files"));
      }
      return refs;
    }).catch(function (err) {
      setStatus("couldn't add it to Shared files: " + errText(err, "error"));
      hubErr(errText(err, "couldn't add it to Shared files"));
      return refs;
    });
  }
  function hubErr(msg) {
    hubErrEl.textContent = msg || "";
    hubErrEl.classList.toggle("hidden", !msg);
  }
  // A message's references, expanded the way a send through MindFlock does;
  // the text as it is when there are none (or the server can't).
  function hubExpand(text) {
    if (!HUB_REF_RE.test(text) || !hubHere()) return Promise.resolve(text);
    return fetch("/api/hub/expand", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text }),
    })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (j && j.note) flashStatus(j.note);
        return j && typeof j.text === "string" ? j.text : text;
      })
      .catch(function () { return text; });
  }
  hubAttachBtn.addEventListener("click", function () {
    if (!hubHere()) {
      flashStatus("Shared files are on this computer — this session runs on another computer");
      return;
    }
    hubFileEl.click();
  });
  hubFileEl.addEventListener("change", function () {
    var files = hubFileEl.files;
    var fromSheet = !hubSheet.classList.contains("hidden");
    hubAddFiles(files, !fromSheet).then(function () {
      hubFileEl.value = "";
      if (fromSheet) loadHubSheet();
      else composeEl.focus();
    });
  });
  // The sheet's selection: id -> item, in the order ticked. The bar under
  // the list adds them all to the message (one chip each) or copies their
  // codes; a tick never sends anything by itself.
  var hubPicked = {};
  var hubPickedOrder = [];
  var hubSelBar = document.getElementById("hub-selbar");
  var hubSelCount = document.getElementById("hub-sel-count");
  function hubPickedItems() {
    return hubPickedOrder.map(function (id) { return hubPicked[id]; }).filter(Boolean);
  }
  function hubRenderSel() {
    var n = hubPickedItems().length;
    hubSelBar.classList.toggle("hidden", !n);
    hubSelCount.textContent = n + " selected";
    document.getElementById("hub-sel-add").textContent = n === 1 ? "Add to message" : "Add " + n + " to message";
    document.getElementById("hub-sel-copy").textContent = n === 1 ? "Copy code" : "Copy codes";
  }
  function hubClearSel() {
    hubPicked = {};
    hubPickedOrder = [];
    Array.prototype.forEach.call(hubListEl.querySelectorAll(".hub-row-check"), function (c) {
      c.checked = false;
      c.closest(".hub-row").classList.remove("is-picked");
    });
    hubRenderSel();
  }
  document.getElementById("hub-sel-add").addEventListener("click", function () {
    var items = hubPickedItems();
    if (!items.length) return;
    closeSheet(hubSheet);
    items.forEach(hubAttach);
    hubClearSel();
    composeEl.focus();
  });
  document.getElementById("hub-sel-copy").addEventListener("click", function () {
    var items = hubPickedItems();
    if (!items.length) return;
    var codes = items.map(function (it) { return it.ref; }).join(" ");
    copyPlain(codes).then(function (ok) {
      flashStatus(ok ? (items.length === 1 ? "code" : items.length + " codes") + " copied to clipboard — paste in any message" : "the codes are " + codes);
    });
  });
  document.getElementById("hub-sel-clear").addEventListener("click", hubClearSel);
  function hubRow(it) {
    var row = document.createElement("div");
    row.className = "hub-row";
    // A tick per row (a label: the whole box is the tap target).
    var tickWrap = document.createElement("label");
    tickWrap.className = "hub-row-tick";
    var tick = document.createElement("input");
    tick.type = "checkbox";
    tick.className = "hub-row-check";
    tick.checked = !!hubPicked[it.id];
    tick.setAttribute("aria-label", "Select " + it.name);
    row.classList.toggle("is-picked", tick.checked);
    tick.addEventListener("change", function () {
      if (tick.checked) {
        hubPicked[it.id] = it;
        if (hubPickedOrder.indexOf(it.id) < 0) hubPickedOrder.push(it.id);
      } else {
        delete hubPicked[it.id];
        hubPickedOrder = hubPickedOrder.filter(function (x) { return x !== it.id; });
      }
      row.classList.toggle("is-picked", tick.checked);
      hubRenderSel();
    });
    tickWrap.appendChild(tick);
    row.appendChild(tickWrap);
    var thumb;
    if (it.kind === "image" && hubThumbUrl(it)) {
      thumb = document.createElement("img");
      thumb.src = hubThumbUrl(it);
      thumb.alt = "";
      thumb.loading = "lazy";
    } else {
      thumb = document.createElement("span");
      var m = /\.([A-Za-z0-9]{1,4})$/.exec(it.name || "");
      thumb.textContent = m ? m[1] : (it.kind === "text" ? "txt" : "file");
    }
    thumb.className = "hub-row-thumb";
    var main = document.createElement("div");
    main.className = "hub-row-main";
    var name = document.createElement("span");
    name.className = "hub-row-name";
    name.textContent = it.name;
    var meta = document.createElement("span");
    meta.className = "hub-row-meta";
    meta.textContent =
      hubSize(it.size) + " · " + (it.remote ? "on " + it.remote.deviceName : hubWho(it));
    if (it.remote) row.classList.add("is-remote");
    var ref = document.createElement("span");
    ref.className = "hub-row-ref";
    ref.textContent = it.ref;
    main.appendChild(name);
    main.appendChild(meta);
    main.appendChild(ref);
    var btns = document.createElement("div");
    btns.className = "hub-row-btns";
    var use = document.createElement("button");
    use.type = "button";
    use.className = "primary";
    use.textContent = "Add to message";
    use.setAttribute("aria-label", "Add " + it.name + " (" + it.ref + ") to the message");
    use.addEventListener("click", function () {
      closeSheet(hubSheet);
      hubAttach(it);
      composeEl.focus();
    });
    var copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy code";
    copy.setAttribute("aria-label", "Copy the code " + it.ref);
    copy.addEventListener("click", function () {
      copyPlain(it.ref).then(function (ok) {
        flashStatus(ok ? "code copied to clipboard — paste " + it.ref + " in any message" : "the code is " + it.ref);
      });
    });
    var dl = document.createElement("button");
    dl.type = "button";
    dl.className = "hub-row-dl";
    dl.textContent = "Download";
    dl.setAttribute("aria-label", "Download " + it.name + " to this phone");
    dl.addEventListener("click", function () { hubDownload(it, dl, dl.dataset.secret === "1"); });
    btns.appendChild(use);
    btns.appendChild(copy);
    btns.appendChild(dl);
    row.appendChild(thumb);
    row.appendChild(main);
    row.appendChild(btns);
    return row;
  }
  // Download: the item's bytes to this phone (GET /api/hub/items/<id>/raw
  // ?download=1 — always an attachment, so the phone's own save / Files
  // sheet takes it). Another device's item comes to this computer first
  // (POST /api/hub/devices/fetch, as the desktop's Download does); one that
  // looks like a secret asks once, on the button itself ("Download anyway"),
  // never in a native dialog.
  function hubSave(id, name) {
    var a = document.createElement("a");
    a.href = "/api/hub/items/" + encodeURIComponent(id) + "/raw?download=1";
    a.download = name || "";
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
    flashStatus("downloading " + (name || "the file") + "…");
  }
  function hubDownload(it, btn, secretOk) {
    hubErr("");
    if (!it.remote) { hubSave(it.id, it.name); return; }
    btn.disabled = true;
    btn.textContent = "Getting it…";
    fetch("/api/hub/devices/fetch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: it.id, device: it.remote.device, secret_ok: !!secretOk }),
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) {
            var e = new Error((j && j.error) || "couldn't bring it from " + it.remote.deviceName + " (" + r.status + ")");
            e.code = j && j.code;
            throw e;
          }
          return j;
        });
      })
      .then(function (rec) {
        btn.disabled = false;
        btn.textContent = "Download";
        delete btn.dataset.secret;
        hubSave(rec.id, rec.name || it.name);
      })
      .catch(function (err) {
        btn.disabled = false;
        if (err && err.code === "secret" && !secretOk) {
          btn.textContent = "Download anyway";
          btn.dataset.secret = "1";
          hubErr(err.message + ". Tap Download anyway to bring it here.");
          return;
        }
        btn.textContent = "Download";
        hubErr(failLine("Couldn't download " + it.name, errText(err, String(err))));
      });
  }
  function loadHubSheet() {
    hubErr("");
    hubListEl.innerHTML = "";
    hubListEl.appendChild(folderNote("Loading shared files…"));
    fetch("/api/hub")
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.error) || "couldn't read shared files (" + r.status + ")");
          return j;
        });
      })
      .then(function (j) {
        hubListEl.innerHTML = "";
        var items = (j && j.items) || [];
        // A ticked item gone meanwhile (removed elsewhere) drops out.
        var live = {};
        items.forEach(function (it) { live[it.id] = it; });
        hubPickedOrder = hubPickedOrder.filter(function (id) { return !!live[id]; });
        Object.keys(hubPicked).forEach(function (id) { if (!live[id]) delete hubPicked[id]; else hubPicked[id] = live[id]; });
        hubRenderSel();
        if (!items.length) {
          hubListEl.appendChild(folderNote("Nothing in Shared files yet. Add a photo or file above — or on the computer, drop or paste one in Shared files (in the sidebar)."));
          return;
        }
        items.slice(0, 60).forEach(function (it) { hubListEl.appendChild(hubRow(it)); });
      })
      .then(loadHubDevices)
      .catch(function (err) {
        hubListEl.innerHTML = "";
        hubErr(errText(err, "couldn't read shared files"));
      });
  }
  // The person's OTHER devices (GET /api/hub/devices; core/hub_remote.py):
  // their items after this device's, each "on <device>". Adding one to the
  // message puts its code in; the server brings it to this computer when
  // the message is expanded. A device that can't be asked says why.
  function loadHubDevices() {
    return fetch("/api/hub/devices")
      .then(function (r) { return r.ok ? r.json() : { devices: [] }; })
      .then(function (j) {
        var shown = 0;
        ((j && j.devices) || []).forEach(function (d) {
          if (d.state !== "ok") {
            hubListEl.appendChild(folderNote(String(d.note || (d.name + " can't be asked right now"))));
            return;
          }
          (d.items || []).forEach(function (r) {
            if (r.copy || shown >= 60) return;
            shown++;
            var it = {
              id: "file@" + d.device + ":" + r.id,
              ref: r.ref,
              name: r.name,
              kind: r.kind,
              size: r.size,
              by: r.by,
              by_name: r.by_name,
              remote: { device: d.device, deviceName: d.name, id: r.id },
            };
            hubListEl.appendChild(hubRow(it));
          });
        });
      })
      .catch(function () {});
  }
  function openHubSheet() {
    closeSheet(sessionsSheet);
    openSheet(hubSheet);
    loadHubSheet();
  }
  document.getElementById("hub-add").addEventListener("click", function () { hubFileEl.click(); });
  document.getElementById("hub-done").addEventListener("click", function () { hubClearSel(); closeSheet(hubSheet); });

  // --- image paste -----------------------------------------------------------
  // A pasted image can't go down the PTY as keystrokes, and the agent CLI runs
  // on the server so it can't see this phone's clipboard either (same problem
  // the desktop grid solves in app.js). So the image bytes are uploaded to
  // /api/paste-image — saved inside the session's workspace — and the returned
  // PATH is what gets pasted: into the compose draft while composing, straight
  // down the PTY otherwise.
  function insertIntoCompose(text) {
    var s = composeEl.selectionStart == null ? composeEl.value.length : composeEl.selectionStart;
    var e = composeEl.selectionEnd == null ? s : composeEl.selectionEnd;
    composeEl.value = composeEl.value.slice(0, s) + text + composeEl.value.slice(e);
    composeEl.selectionStart = composeEl.selectionEnd = s + text.length;
    autosizeCompose();
  }
  var statusFlashTimer = null;
  // `ms`: how long it stays (2.5 s; a failure is given longer to be read).
  function flashStatus(msg, ms) {
    setStatus(msg);
    if (statusFlashTimer) clearTimeout(statusFlashTimer);
    statusFlashTimer = setTimeout(function () { setStatus(""); }, ms || 2500);
  }
  function uploadPastedFile(file, composing) {
    flashStatus("uploading " + (file.name || "image") + "…");
    var q = current ? "?session=" + encodeURIComponent(current) : "";
    if (file.name) q += (q ? "&" : "?") + "name=" + encodeURIComponent(file.name);
    fetch("/api/paste-image" + q, {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    })
      .then(function (r) {
        if (!r.ok) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            throw new Error((j && j.error) || "upload failed (" + r.status + ")");
          });
        }
        return r.json();
      })
      .then(function (j) {
        if (composing) { insertIntoCompose(j.path + " "); composeEl.focus(); }
        else send(j.path);
        // For a session on another computer the server carried it there
        // and says so (paste_note); j.path is its path there.
        flashStatus(j.paste_note || (file.name || "image") + " → " + j.path, j.paste_note ? 5000 : 2500);
      })
      .catch(function (err) {
        setStatus("file paste failed: " + errText(err, "error"));
      });
  }
  // Capture phase so this wins over xterm's own paste handling when the
  // clipboard holds a file (screenshot, or a file copied in a file manager);
  // plain-text pastes are left alone and take the native path (compose box)
  // or xterm's (terminal focused).
  document.addEventListener("paste", function (ev) {
    // Home's field (mobile-thread.js) attaches a pasted picture itself.
    if (ev.target && ev.target.closest && ev.target.closest("#hth")) return;
    var items = ev.clipboardData && ev.clipboardData.items;
    if (!items) return;
    var file = null;
    for (var i = 0; i < items.length; i++) {
      if (items[i].kind === "file") {
        file = items[i].getAsFile();
        if (file) break;
      }
    }
    if (!file) return;
    ev.preventDefault();
    ev.stopPropagation();
    uploadPastedFile(file, document.activeElement === composeEl);
  }, true);
  // iPadOS/Android split-screen drag-drop: a file dragged from Files/Photos
  // uploads the same way; its saved path lands in the compose box so the
  // user sees what they're sending before it goes to the agent.
  document.addEventListener("dragover", function (ev) {
    var t = ev.dataTransfer && ev.dataTransfer.types;
    if (t && Array.prototype.indexOf.call(t, "Files") !== -1) ev.preventDefault();
  });
  document.addEventListener("drop", function (ev) {
    var files = ev.dataTransfer && ev.dataTransfer.files;
    if (!files || !files.length) return;
    ev.preventDefault();
    ev.stopPropagation();
    for (var i = 0; i < files.length; i++) uploadPastedFile(files[i], true);
  });

  // --- new session ("+") -----------------------------------------------------
  // Starting work from the phone. Until this, /m said "No sessions yet. Create
  // one from the desktop view." — the mobile head could drive every session on
  // the flock and start none of them.
  //
  // Two questions, one input each. Step 1 is a sentence; POST /api/session-plan
  // reads it and answers with the same form fields the desktop New Session
  // dialog owns. Step 2 is the review, where the editable things are the
  // name, the first prompt and the model. That is the whole feature, and the
  // omissions are the design: templates, the folder combobox, Browse,
  // provisioning, workspace strategy, launch flags and the account picker all
  // stay on the desktop, because every one of them has a working default and
  // the way to inherit a default is to send no key at all. The model is the
  // same bargain: "Default" sends no `profile_model`, and the agent runs on
  // whatever it normally uses; only a model actually picked rides along.
  //
  // NO FOLDER NAME EVER REACHES POST /api/instances. Every folder on this page
  // is either a plan's `repo_path` (which the server resolved itself — the model
  // answers with the NUMBER of a row in a menu the server built by walking the
  // filesystem, never a path) or a row of GET /api/repos/suggest. There is
  // deliberately no free-text folder field: `_prepare_plain_repo` realpaths
  // whatever it is handed against the SERVER's cwd and then makedirs it, which
  // is how typing "api" into the desktop dialog once created a MindFlock/api
  // directory, and the only guard against that lives in the desktop's
  // TypeScript (isNameQuery). A page with no text field cannot reach it at all.
  //
  // The one text box near a folder is "New folder…"'s NAME, and it cannot
  // reach that trap either: it takes a single path segment (validated by
  // folderNameError — no "/", no "\\", not "." or "..", no leading "-"), and the
  // folder it lives in is PICKED from folders the target device itself reported
  // ($HOME and the parents of its suggested rows, all absolute). The path sent
  // is parent + "/" + name, so it is absolute by construction and
  // startBlockReason's check still holds. It reaches create as folder_exists:
  // false, so the confirm gate names it before anything is made.
  var PLAN_MAX_CHARS = 2000;   // session_plan.MAX_SENTENCE; the box caps it too
  // 8s, the same moment the desktop's Describe button relabels itself. The plan
  // is a real model turn (~10-25s), which is long enough that a button which
  // never changes reads as a page that has hung.
  var NEW_SLOW_MS = 8000;
  // The desktop New dialog's own words (newSession/FooterActions.tsx): page 1's
  // "Start" has the agent read the sentence and pick the folder, name and
  // options, and shows the review, whose own "Start" is what starts it (the
  // desktop also starts at once when the sentence names one known git repo;
  // this page always reads). Same words here: step 1's button and step 2's
  // are both "Start".
  var NEW_GO_LABEL = "Start";
  // How long a 202 has to turn into a row in the session list before we stop
  // claiming it is starting. A create answers 202 immediately and does the
  // worktree/provisioning/tmux work in a background task, so the row is usually
  // one 4s poll away — but a create that fails after its 202 emits
  // session.create_failed and NEVER joins the list, and nothing on this page
  // listens for that event. Bounded, so a failure ends in a sentence rather
  // than in a "starting…" that was never true.
  var PENDING_NEW_MS = 120000;

  var newSheet = document.getElementById("new-sheet");
  var newStep1 = document.getElementById("new-step1");
  var newStep2 = document.getElementById("new-step2");
  var newFolders = document.getElementById("new-folders");
  var newTextEl = document.getElementById("new-text");
  var newGoBtn = document.getElementById("new-go");
  var newTitleEl = document.getElementById("new-title");
  var newPromptEl = document.getElementById("new-prompt");
  var newFolderBtn = document.getElementById("new-folder");
  var newFolderNameEl = document.getElementById("new-folder-name");
  var newModeEl = document.getElementById("new-mode");
  var newInplaceRow = document.getElementById("new-inplace-row");
  var newInplaceEl = document.getElementById("new-inplace");
  var newNoteEl = document.getElementById("new-note");
  var newConfirmRow = document.getElementById("new-confirm-row");
  var newConfirmEl = document.getElementById("new-confirm");
  var newConfirmLabel = document.getElementById("new-confirm-label");
  var newStartBtn = document.getElementById("new-start");
  var newListEl = document.getElementById("new-folder-list");
  var newFoldersMsg = document.getElementById("new-folders-msg");
  var newErrEl = document.getElementById("new-error");
  var newDeviceRow = document.getElementById("new-device-row");
  var newDeviceEl = document.getElementById("new-device");
  var newFolderLabel = document.getElementById("new-folder-label");
  var newConfirmWhere = document.getElementById("new-confirm-where");
  var newSkipBtn = document.getElementById("new-skip");
  var newModelRow = document.getElementById("new-model-row");
  var newAgentNoteEl = document.getElementById("new-agent-note");
  var newModelEl = document.getElementById("new-model");
  var newMkdir = document.getElementById("new-mkdir");
  var newMkdirName = document.getElementById("new-mkdir-name");
  var newMkdirParent = document.getElementById("new-mkdir-parent");
  var newMkdirPath = document.getElementById("new-mkdir-path");
  var newMkdirGo = document.getElementById("new-mkdir-go");

  var newPlan = null;          // the answer being reviewed (model's or hand-picked)
  var planSeq = 0;             // cancels an in-flight plan; see closeNewSheet
  var planBusy = false;
  var planSlowTimer = null;
  var startBusy = false;
  // Cancels an in-flight CREATE the way planSeq cancels an in-flight plan. The
  // create POST is unsettled for as long as the network makes it (a phone that
  // lost signal can leave a fetch pending for a minute), and its answer must not
  // reach a sheet the user has since dismissed and reopened. See startSession.
  var startSeq = 0;
  var foldersBack = 1;         // screen the folder list was entered FROM
  var suggestHome = "";        // $HOME as /api/repos/suggest reported it
  // Where "New folder…" may put a folder: $HOME and the parents of the
  // suggested rows, exactly as the TARGET device's /api/repos/suggest reported
  // them (absolute, and known to exist there). Rebuilt with every folder list.
  var mkdirParents = [];
  // The models the agent that will launch can start on, per device ("" = this
  // one), from that device's GET /api/providers: [] = no picker. modelsSeq
  // drops an answer for a device the review has since moved off.
  var modelsFor = {};
  var modelsSeq = 0;
  var modelPick = "";          // the Model select's pick this opening, "" = Default
  var pendingNew = "";         // title we are waiting to see in the session list
  var pendingNewUntil = 0;
  // WHERE the session runs. "" is this device; anything else is the MagicDNS
  // key of a connected tailnet device, reached through the server's
  // /api/devices/<device>/fwd/ allow-list (backend/web/core/remote.py) — the
  // plan, the folder list and the create itself are all answered over THERE,
  // so the folders on offer are that device's and the session is born on it.
  // devicePick is the user's choice and survives the sheet closing (the same
  // way the desktop dialog keeps it), so a phone that always starts work on
  // the desktop tower does not have to say so every time.
  var devicePick = "";
  // Runs on = Auto (docs/placement.md): offered while GET /api/placement/
  // devices says more than one device answers. The plan and folders are read
  // HERE; the server places the session at Start, mapping the repo to the
  // picked device's own checkout, and the status line says where and why.
  var AUTO = ":auto";
  var autoActive = false;
  var autoTouched = false;
  var newDevices = [];         // startable devices: connected, from GET /api/devices
  var selfHost = "";           // this server's own hostname, for the "(this device)" row
  // The device the CURRENT plan, folder list and create aim at. Captured when
  // Review details first is pressed, not read off the select later: the folder list and the
  // review screen both have to talk about the device the plan was read on.
  var newTarget = "";

  function newError(msg) {
    newErrEl.textContent = msg || "";
    newErrEl.classList.toggle("hidden", !msg);
  }

  function newStep(which) {
    newError("");
    newStep1.classList.toggle("hidden", which !== 1);
    newStep2.classList.toggle("hidden", which !== 2);
    newFolders.classList.toggle("hidden", which !== 3);
    newMkdir.classList.toggle("hidden", which !== 4);
  }

  // The path that reaches `path` on `device` ("" = here, unchanged). Mirrors
  // frontend/src/lib/devices.ts devicePath.
  function devicePath(device, path) {
    return device ? "/api/devices/" + encodeURIComponent(device) + "/fwd" + path : path;
  }

  // A session's title as THIS server lists it: another device's sessions are
  // namespaced <device>::<title> in GET /api/instances.
  function deviceTitle(device, title) {
    return device ? device + "::" + title : title;
  }

  // What to call a device: its hostname, unless that is ambiguous (another
  // device, or this one, shares it) — then the unique MagicDNS key. Mirrors
  // the desktop's deviceLabel.
  function deviceLabel(key) {
    if (!key) return selfHost || "this computer";
    var d = null, clash = 0;
    for (var i = 0; i < newDevices.length; i++) {
      if (newDevices[i].device === key) d = newDevices[i];
    }
    if (!d || !d.host) return key;
    for (var j = 0; j < newDevices.length; j++) {
      if ((newDevices[j].host || "") === d.host) clash += 1;
    }
    return (clash > 1 || d.host === selfHost) ? key : d.host;
  }

  // The device the select is pointing at right now, "" whenever the pick is no
  // longer startable (it went offline, or was disconnected): a session aimed at
  // a device that can't answer would only fail at Start.
  function pickedDevice() {
    if (devicePick === AUTO) return "";
    for (var i = 0; i < newDevices.length; i++) {
      if (newDevices[i].device === devicePick) return devicePick;
    }
    return "";
  }

  function autoPicked() {
    return autoActive && (devicePick === AUTO || (!autoTouched && !devicePick));
  }

  function renderDevices() {
    newDeviceEl.innerHTML = "";
    if (autoActive) {
      var auto = document.createElement("option");
      auto.value = AUTO;
      auto.textContent = "Auto — the computer that fits best";
      newDeviceEl.appendChild(auto);
    }
    var here = document.createElement("option");
    here.value = "";
    here.textContent = (selfHost || "This computer") + " (this computer)";
    newDeviceEl.appendChild(here);
    for (var i = 0; i < newDevices.length; i++) {
      var o = document.createElement("option");
      o.value = newDevices[i].device;
      // textContent: hostnames come off the network.
      o.textContent = deviceLabel(newDevices[i].device);
      newDeviceEl.appendChild(o);
    }
    newDeviceEl.value = autoPicked() ? AUTO : pickedDevice();
    // Only once a second device is there to pick.
    newDeviceRow.classList.toggle("hidden", !newDevices.length && !autoActive);
  }

  // Refreshed on every opening — devices come and go (a laptop lid closes) and
  // the list is a cheap in-memory read on the server. Failure just leaves the
  // picker hidden, which is the single-device sheet this page always had.
  function loadDevices() {
    return fetch("/api/devices")
      .then(function (r) { return r.json(); })
      .then(function (j) {
        selfHost = (j && j.self && j.self.host) || "";
        var all = (j && j.devices) || [];
        newDevices = [];
        for (var i = 0; i < all.length; i++) {
          if (all[i] && all[i].connected && all[i].device) newDevices.push(all[i]);
        }
        renderDevices();
      })
      .catch(function () { newDevices = []; renderDevices(); });
    fetch("/api/placement/devices")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { autoActive = !!(j && j.active); renderDevices(); })
      .catch(function () { autoActive = false; renderDevices(); });
  }

  function openNewSheet() {
    // A fresh sheet every time. A half-reviewed plan left over from the last
    // opening is indistinguishable from this one's, and the folder it names is
    // almost certainly not the folder this sentence is about.
    newPlan = null;
    newTextEl.value = "";
    // Re-asked every opening: the default agent may have changed on the
    // desktop since, and a stale list would offer the wrong agent's models.
    modelsFor = {};
    modelsSeq += 1;
    // And the pick goes back to Default: a model is chosen per session, never
    // remembered into the next one where nobody chose it.
    modelPick = "";
    setPlanBusy(false, NEW_GO_LABEL);
    // The Start button too. Nothing the create's answer does resets it when
    // that answer is stale, so a sheet dismissed mid-create used to reopen with
    // "Starting…" disabled forever (startSession returns at
    // `if (startBusy) return;`) and no way out but reloading the page.
    resetStartBtn();
    renderDevices();
    loadDevices();
    newSheet.classList.remove("hidden");
    newStep(1);
    newTextEl.focus();
  }

  function closeNewSheet() {
    // The seq bump is what actually cancels an in-flight plan: it makes the
    // answer a no-op whenever it lands. The subprocess on the far side is not
    // killed by this and runs to its own timeout — it is a read-only one-shot
    // with stdin closed, so that is bounded and harmless rather than something
    // worth building a kill channel for.
    planSeq += 1;
    foldersSeq += 1;
    // Same for the create: bumping this is what makes a 202 (or a failure) that
    // lands after the dismissal a no-op instead of closing — or writing the
    // previous session's error into — a sheet the user has reopened and is
    // typing in. The session itself is still created; only the sheet is off
    // limits.
    startSeq += 1;
    if (planSlowTimer) { clearTimeout(planSlowTimer); planSlowTimer = null; }
    setPlanBusy(false, NEW_GO_LABEL);
    resetStartBtn();
    newSheet.classList.add("hidden");
    newPlan = null;
    newError("");
  }

  function setPlanBusy(on, label) {
    planBusy = on;
    newGoBtn.disabled = on;
    if (!on) newSkipBtn.classList.add("hidden");
    // The plan in flight is being read on the device picked when Review was
    // pressed; a select that still moved would be pointing somewhere else.
    newDeviceEl.disabled = on;
    newGoBtn.textContent = label;
  }

  function resetStartBtn() {
    startBusy = false;
    newStartBtn.disabled = false;
    newStartBtn.textContent = "Start";
  }

  // The ~-relative spelling, for DISPLAY only — mirrors session_plan._tilde and
  // the frontend's homeRelative, boundary-safe so /home/ann-old is never
  // shortened against /home/ann. Unlike the server's version this falls back to
  // the path as-is for a folder outside home: that rule exists because the
  // server's spelling goes into a model's prompt, and nothing here does.
  function homeRel(path) {
    var p = String(path || "");
    var h = String(suggestHome || "");
    if (!h) return p;
    if (p === h) return "~";
    if (p.indexOf(h + "/") === 0) return "~/" + p.slice(h.length + 1);
    return p;
  }

  // ONE muted line, composed here from the resolved fields rather than lifted
  // out of the server's note. The note is a paragraph about the whole plan; this
  // is the single fact both screens are really asking about — where the work
  // lands — and it has to be readable without reading the paragraph.
  //
  // Every start is on its own branch, as on the desktop (SPEC §9, §10: "It
  // starts on its own branch. Your folder stays as it is."). The two ways a
  // session works in the folder itself are said in as many words BEFORE
  // Start: the person ticked "Work in the folder itself", or the folder is
  // not a git project (no HEAD to make a branch from; the create route forces
  // it in place). A brand-new folder is the third: it is made for this
  // session, so there is nothing of the person's in it to keep apart.
  function modeLine(p) {
    if (!p.folder_exists) {
      return "A new folder" +
        (p.init_repo ? ", with a git repo created inside it" : "") +
        ". The agent works in it directly.";
    }
    if (!p.is_git) return NOT_GIT_LINE;
    return p.in_place
      ? "It works in your folder itself, on its current branch."
      : "It starts on its own branch. Your folder stays as it is.";
  }
  var NOT_GIT_LINE = "This folder is not a git project. The agent would change your files directly.";

  // Whether the review offers "Work in the folder itself": only over a git
  // project that is already there. Anywhere else the answer is fixed and the
  // mode line says which.
  function canChooseMode(p) {
    return !!(p && p.folder_exists && p.is_git);
  }

  // The name a session gets when nobody named it: from the words of its task,
  // else from its folder. The server's own ladder (session_create:
  // title_from_prompt, title_from_place), which is also the desktop's
  // (newSession.ts: titleFromPrompt, titleFromFolder). Shown as the Name
  // field's placeholder and never typed into it: an empty Name is sent empty,
  // so the server names it and numbers it ("-2") when the name is taken,
  // where a typed name that is taken is a 409.
  var TITLE_FILLER = ("a an the to of in on at for and or with by from into please can could " +
    "you we i my our your this that it is be some").split(" ");
  // Small words a name never ends on (the server's _TITLE_DANGLING).
  var TITLE_DANGLING = TITLE_FILLER.concat(("about after before so if when then than as but not up via per vs also " +
    "just only which who how why what more very while until without through over under").split(" "));
  var TITLE_FROM_PROMPT_MAX = 32;
  function titleFromPrompt(prompt) {
    var lines = String(prompt || "").split(/\r?\n/);
    var first = "";
    for (var i = 0; i < lines.length; i++) { if (lines[i].trim()) { first = lines[i]; break; } }
    // A pasted picture's code ("file:rmbw") is not a word of the task.
    first = first.replace(/(^|[^A-Za-z0-9_./:@-])(?:file|hub)(?:@[A-Za-z0-9-]{1,63})?:[A-Za-z0-9]{4,8}(?![A-Za-z0-9_])/gi, "$1 ");
    // A hyphenated word stays whole: "to-do", never "do".
    var words = first.toLowerCase().match(/[a-z0-9]+(?:-[a-z0-9]+)*/g) || [];
    var kept = [];
    for (var k = 0; k < words.length; k++) if (TITLE_FILLER.indexOf(words[k]) < 0) kept.push(words[k]);
    var filtered = kept.length > 0;
    var use = filtered ? kept : words;
    var out = [];
    for (var j = 0; j < use.length && j < 6; j++) {
      if (out.concat([use[j]]).join("-").length > TITLE_FROM_PROMPT_MAX) break;
      out.push(use[j]);
    }
    while (filtered && out.length > 1 && TITLE_DANGLING.indexOf(out[out.length - 1]) >= 0) out.pop();
    if (!out.length && use.length) return use[0].slice(0, TITLE_FROM_PROMPT_MAX).replace(/^-+|-+$/g, "");
    return out.join("-");
  }
  function titleFromFolder(folder) {
    var name = String(folder || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";
    var words = name.toLowerCase().match(/[a-z0-9]+/g) || [];
    return words.join("-").slice(0, TITLE_FROM_PROMPT_MAX).replace(/^-+|-+$/g, "");
  }
  function namePlaceholder() {
    var p = newPlan || {};
    return titleFromPrompt(newPromptEl.value) || titleFromFolder(p.repo_path) || "untitled";
  }

  // The note's first sentence is the desktop dialog's preamble, and it names a
  // button that does not exist on this page ("press Create" — here it says
  // Create session, under a heading that already asks the question). Everything
  // AFTER it is the resolved facts — which folder, which mode, the "I wasn't
  // certain" clause, the cut-short search — which is the whole reason to show
  // the note. Dropped by EXACT prefix, so the day note_for's wording changes
  // the sentence simply reappears instead of this quietly eating a different
  // one. The server owns that sentence and is right to: the note is composed
  // from resolved facts precisely so no client can rewrite it.
  var NOTE_PREAMBLE = "Filled in from what you typed — check it and press Create. ";
  function planNote(note) {
    var t = String(note || "");
    return t.indexOf(NOTE_PREAMBLE) === 0 ? t.slice(NOTE_PREAMBLE.length) : t;
  }

  // Whatever is in the two editable boxes is what the plan IS from here on.
  // Called before every screen change out of step 2, so correcting the folder
  // (or going Back and re-describing) never quietly reverts a name the user
  // had already fixed.
  function harvestPlan() {
    if (!newPlan) return;
    newPlan.title = newTitleEl.value.trim();
    newPlan.prompt = newPromptEl.value;
    if (canChooseMode(newPlan)) newPlan.in_place = newPlan.asked_in_place = !!newInplaceEl.checked;
  }

  // A family name capitalised for the row only; the value sent is the
  // server's own spelling.
  function modelLabel(m) {
    var t = String(m || "");
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : t;
  }

  // The model to send for plan `p`: the pick, but only one the agent on p's
  // device actually offers — "" (send nothing) otherwise, so a pick made for
  // one device never pins a model on another.
  function planModel(p) {
    var list = (p && modelsFor[p.device || ""]) || [];
    return modelPick && list.indexOf(modelPick) >= 0 ? modelPick : "";
  }

  // The Model select for the plan on screen. "" (Default) first and selected
  // unless a model was picked in this opening; hidden when the agent that
  // will launch has nothing to pick.
  function renderModels(p) {
    var list = modelsFor[p.device || ""] || [];
    newModelEl.innerHTML = "";
    var def = document.createElement("option");
    def.value = "";
    def.textContent = "Default (agent's own)";
    newModelEl.appendChild(def);
    for (var i = 0; i < list.length; i++) {
      var o = document.createElement("option");
      o.value = list[i];
      // textContent: the names come off the network.
      o.textContent = modelLabel(list[i]);
      newModelEl.appendChild(o);
    }
    newModelEl.value = planModel(p);
    newModelRow.classList.toggle("hidden", !list.length);
  }

  // The models the TARGET device's default agent can start on. The phone's
  // create sends no `program`, so the session launches that device's default
  // agent; GET /api/providers names it (`default_name`) and lists each
  // agent's `models`, already empty when the device's default account names
  // its own. Fetched once per device per opening; failure (or a server older
  // than the field) just leaves the picker hidden — Default is what the phone
  // always did.
  // "Codex · needs sign-in": the agent that will launch, when its device's
  // setup check (GET /api/setup `logins`) knows it isn't signed in — the
  // desktop's New says the same beside it in its picker. Still startable.
  var agentNoteFor = {};
  function renderAgentNote(p) {
    if (!newAgentNoteEl) return;
    var line = agentNoteFor[p.device || ""] || "";
    newAgentNoteEl.textContent = line;
    newAgentNoteEl.classList.toggle("hidden", !line);
  }
  function loadAgentNote(p, name, label) {
    var dev = p.device || "";
    if (!name) return;
    fetch(devicePath(dev, "/api/setup"))
      .then(function (r) { return r.json(); })
      .then(function (st) {
        var logins = (st && st.logins) || [];
        var line = "";
        for (var i = 0; i < logins.length; i++) {
          if (logins[i] && logins[i].name === name && logins[i].installed && logins[i].logged_in === false)
            line = (label || name) + " · needs sign-in. It starts, then waits for you to sign in.";
        }
        agentNoteFor[dev] = line;
        if (newPlan && (newPlan.device || "") === dev) renderAgentNote(newPlan);
      })
      .catch(function () { /* no line: as before */ });
  }

  function loadModels(p) {
    var dev = p.device || "";
    renderModels(p);
    renderAgentNote(p);
    if (modelsFor[dev]) return;
    var seq = ++modelsSeq;
    fetch(devicePath(dev, "/api/providers"))
      .then(function (r) { return r.json(); })
      .then(function (j) {
        var name = (j && j.default_name) || "";
        var all = (j && j.providers) || [];
        var list = [];
        var label = "";
        for (var a = 0; a < all.length; a++) if (all[a] && all[a].name === name) label = String(all[a].label || "");
        loadAgentNote(p, name, label);
        for (var i = 0; i < all.length; i++) {
          if (all[i] && all[i].name === name && all[i].models && all[i].models.length) {
            for (var k = 0; k < all[i].models.length; k++) {
              if (typeof all[i].models[k] === "string" && all[i].models[k]) list.push(all[i].models[k]);
            }
          }
        }
        if (seq !== modelsSeq) return;
        modelsFor[dev] = list;
        if (newPlan && (newPlan.device || "") === dev) renderModels(newPlan);
      })
      .catch(function () { /* no picker: Default, as before */ });
  }

  // The project's name, as the folder picker and the desktop say it
  // ("acme-web"): the folder's last part. A trailing slash or a Windows
  // separator is no part of it.
  function folderNameOf(path) {
    var full = String(path || "").replace(/[\\/]+$/, "");
    var parts = full.split(/[\\/]/);
    return parts[parts.length - 1] || full;
  }

  // The confirm sheet's folder: the project's name, the path small under it
  // (judge 7 daily 8: the raw path filled the sheet). textContent only:
  // directory names are the person's.
  function paintFolderName(el, path, shown) {
    var name = folderNameOf(path || shown);
    var small = String(shown || path || "");
    var n = document.createElement("span");
    n.className = "new-folder-proj";
    n.textContent = name;
    el.textContent = "";
    el.appendChild(n);
    if (small && small !== name) {
      var s = document.createElement("span");
      s.className = "new-folder-path";
      s.textContent = small;
      el.appendChild(s);
    }
  }

  function showPlan(p) {
    newPlan = p;
    newFolderLabel.textContent = p.device ? "Folder on " + deviceLabel(p.device) : "Folder";
    newConfirmWhere.textContent = p.device ? deviceLabel(p.device) : "this machine";
    newTitleEl.value = p.title || "";
    newPromptEl.value = p.prompt || "";
    newTitleEl.placeholder = namePlaceholder();
    paintFolderName(newFolderNameEl, p.repo_path, p.folder_display);
    // What the PERSON asked for (the tick, or a sentence that asked to work in
    // the folder itself), kept apart from in_place: a folder with no git
    // forces in_place, and that must not follow them to the next folder
    // they pick. A non-git folder in place is not something they chose, so it
    // reads as a warning, not as a quiet muted fact.
    if (p.asked_in_place === undefined) p.asked_in_place = canChooseMode(p) && !!p.in_place;
    if (!canChooseMode(p) && p.folder_exists) p.in_place = true;
    newInplaceRow.classList.toggle("hidden", !canChooseMode(p));
    newInplaceEl.checked = !!p.in_place;
    newModeEl.textContent = modeLine(p);
    newModeEl.classList.toggle("new-warn", p.folder_exists && !p.is_git);
    loadModels(p);
    newNoteEl.textContent = planNote(p.note);
    newNoteEl.classList.toggle("hidden", !newNoteEl.textContent);
    // THE CONFIRM GATE, re-armed. Unticked for every plan that lands, including
    // a second plan naming the same folder: the tick has to mean "I read THIS
    // folder name and said yes", and a tick that survives a re-describe is the
    // previous sentence's yes standing in for this one's.
    newConfirmEl.checked = false;
    newConfirmLabel.textContent =
      "Create the folder " + (p.folder_display || p.repo_path || "");
    newConfirmRow.classList.toggle("hidden", !!p.folder_exists);
    newStep(2);
  }

  // Ask the server to read the sentence. Failure is not an error state here —
  // /api/session-plan answers 502 with one human sentence when there is no CLI
  // to ask, when it times out, or when the answer can't be read, and on a phone
  // that cannot be a dead end, so the failure IS the folder list.
  function describeIt() {
    var text = newTextEl.value.trim();
    if (!text) { newTextEl.focus(); return; }
    if (planBusy) return;
    // The previous plan goes NOW, not when the new one lands. Keeping it meant a
    // plan that FAILED (502 → the folder list) left the previous one reviewable
    // behind a single Back tap: step 2 showing the first sentence's name, folder
    // and prompt — showPlan never ran on that path — and Start creating THAT
    // session while the sentence just typed was silently discarded. The tick
    // goes with it: a confirm box still ticked over a plan the user did not
    // review is a confirm-gate failure, not merely a navigation one.
    newPlan = null;
    newConfirmEl.checked = false;
    newTarget = pickedDevice();
    var dev = newTarget;
    var seq = ++planSeq;
    newError("");
    setPlanBusy(true, "Reading…");
    planSlowTimer = setTimeout(function () {
      if (seq !== planSeq) return;
      newGoBtn.textContent = "Still reading…";
      // A read can take as long as the target's model turn — over a minute on
      // a slow device. Never leave the phone with nothing to do but wait.
      newSkipBtn.classList.remove("hidden");
    }, NEW_SLOW_MS);
    fetch(devicePath(dev, "/api/session-plan"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text.slice(0, PLAN_MAX_CHARS) }),
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.error) || "couldn't read that (" + r.status + ")");
          return j;
        });
      })
      .then(function (j) {
        if (seq !== planSeq) return;
        planDone(seq);
        showPlan({
          device: dev,
          title: j.title || "",
          repo_path: j.repo_path || "",
          // The sentence is the session's first prompt when the model didn't
          // write one — it is already an instruction, and silently starting an
          // agent with nothing to do is worse than starting it with the words
          // that asked for it.
          prompt: j.prompt || text,
          // An absent key means in-place, at both ends: of the two ways to be
          // wrong about a missing value, only `false` opens a worktree and
          // writes a branch into somebody's repo.
          in_place: j.in_place !== false,
          // Older servers send no is_git; only an explicit false says "not a
          // git project", so the warning is never shown over a repo.
          is_git: j.is_git !== false,
          init_repo: !!j.init_repo,
          // And an absent key here means the folder is NOT there — the fail-safe
          // direction, because the cost of being wrong is one extra tick on a
          // folder that already exists, while the other way round is a directory
          // created on the user's disk without anyone confirming it. The wire
          // contract always sends this key; this only fires against a server
          // older than the gate.
          folder_exists: j.folder_exists === true,
          folder_display: j.folder_display || j.repo_path || "",
          note: j.note || "",
        });
      })
      .catch(function (err) {
        if (seq !== planSeq) return;
        planDone(seq);
        var why = errText(err, "couldn't read that");
        // The server's reason is for a log; the phone says it plainly.
        if (/newsession|answered without|nothing to read|timed out|no cli/i.test(why)) why = "Couldn't work out the folder from that";
        // Naming failed, the start does not. When a project is obvious (the
        // one used last, or the only one) the review comes up on it at once,
        // named from the words of the task and on its own branch; otherwise
        // the folder list asks, one tap.
        loadFolders(why + " — pick the folder yourself.", 1, true);
      });
  }

  function planDone(seq) {
    if (seq !== planSeq) return;
    if (planSlowTimer) { clearTimeout(planSlowTimer); planSlowTimer = null; }
    setPlanBusy(false, NEW_GO_LABEL);
  }

  // "Pick the folder myself": abandon the read in flight (its answer, if it
  // ever comes, is dropped by the planSeq check) and go to the folder list on
  // the device the read was aimed at.
  function skipPlan() {
    if (!planBusy) return;
    var seq = ++planSeq;
    planDone(seq);
    loadFolders("", 1);
  }

  function folderNote(msg) {
    var d = document.createElement("div");
    d.className = "new-muted";
    d.textContent = msg;
    return d;
  }

  function folderRow(row) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "new-row new-folder-row";
    var name = document.createElement("span");
    // textContent, never innerHTML — these are directory names off the user's
    // own disk, the same rule the diff panel holds for repo content.
    name.textContent = row.name || row.path || "";
    var hint = document.createElement("span");
    hint.className = "new-row-hint";
    hint.textContent = homeRel(row.path) + (row.is_git ? "  ·  git" : "");
    b.appendChild(name);
    b.appendChild(hint);
    b.addEventListener("click", function () { pickFolder(row); });
    return b;
  }

  // The folder list: the no-model fallback AND the correction path. Every row
  // came out of a walk of the filesystem the SERVER did (the same suggestions
  // the desktop dialog's chips show), which is exactly what makes tapping one
  // safe to hand straight to create as a path.
  // Bumped by every list load: an answer for a list the person has since
  // left (Back, another load, the sheet closed) changes nothing.
  var foldersSeq = 0;
  function loadFolders(msg, from, auto) {
    var fseq = ++foldersSeq;
    // Where Back goes, TRACKED rather than inferred. It used to be
    // `newStep(newPlan ? 2 : 1)` — "is there a plan" standing in for "which
    // screen did I come from" — which is how the fallback list (entered from
    // step 1, after a failed plan) sent the user "back" to a review screen for a
    // plan they had already replaced.
    foldersBack = from === 2 ? 2 : 1;
    newStep(3);
    newFoldersMsg.textContent = msg || "";
    newListEl.innerHTML = "";
    newListEl.appendChild(folderNote("loading…"));
    // The TARGET device's folders: a path off this disk names nothing there.
    fetch(devicePath(newTarget, "/api/repos/suggest"))
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (fseq !== foldersSeq) return;
        suggestHome = (j && j.home) || "";
        var rows = (j && j.suggestions) || [];
        mkdirParents = mkdirParentsFrom(suggestHome, rows);
        var obvious = auto ? obviousFolder(rows) : null;
        if (obvious && !newFolders.classList.contains("hidden") && !newSheet.classList.contains("hidden")) {
          pickFolder(obvious, obvious.source === "recent"
            ? "Couldn't work out the folder from that, so it is " + (obvious.name || homeRel(obvious.path)) +
              ", the one you used last. Tap it to change."
            : "Couldn't work out the folder from that, so it is " + (obvious.name || homeRel(obvious.path)) +
              ", the only one here. Tap it to change.");
          return;
        }
        newListEl.innerHTML = "";
        if (!rows.length) {
          newListEl.appendChild(folderNote(
            "No folders found on " + (newTarget ? deviceLabel(newTarget) : "this machine") +
            (mkdirParents.length ? " — make a new one:" : ".")));
        }
        // First, so it is never scrolled out of reach under a dozen repos.
        if (mkdirParents.length) newListEl.appendChild(mkdirRow());
        for (var i = 0; i < rows.length; i++)
          newListEl.appendChild(folderRow(rows[i]));
      })
      .catch(function () {
        if (fseq !== foldersSeq) return;
        newListEl.innerHTML = "";
        newListEl.appendChild(folderNote("couldn't read the folder list"));
      });
  }

  // Where a new folder may go: the device's $HOME, then the folder each
  // suggested row sits in, each once. ONLY absolute paths the device reported
  // — a row's parent is cut from its own path, never typed — so whatever is
  // picked here exists on that device and parent + "/" + name is absolute.
  function mkdirParentsFrom(home, rows) {
    var out = [];
    function add(dir) {
      var d = String(dir || "");
      while (d.length > 1 && d.charAt(d.length - 1) === "/") d = d.slice(0, -1);
      if (!d || d.charAt(0) !== "/" || out.indexOf(d) >= 0) return;
      out.push(d);
    }
    add(home);
    for (var i = 0; i < rows.length; i++) {
      var path = String((rows[i] && rows[i].path) || "");
      var cut = path.lastIndexOf("/");
      if (cut > 0) add(path.slice(0, cut));
      else if (cut === 0 && path.length > 1) add("/");
    }
    return out;
  }

  function mkdirRow() {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "new-row new-mkdir-row";
    b.textContent = "+ New folder…";
    b.addEventListener("click", openMkdir);
    return b;
  }

  // Why `name` can't be a new folder's name, or "" when it can. ONE path
  // segment and nothing that resolves anywhere but directly under the parent:
  // the server's own mkdir route refuses the same separators, and a leading "-"
  // reads as a flag to the git and shell commands that will run in it.
  function folderNameError(name) {
    var n = String(name || "");
    if (!n.trim()) return "Type a name for the folder.";
    if (n !== n.trim()) return "The name can't start or end with a space.";
    if (n === "." || n === "..") return "That name isn't a folder.";
    if (n.indexOf("/") >= 0 || n.indexOf("\\") >= 0)
      return "Just the folder's name — no / or \\ in it. Pick where it goes below.";
    if (n.charAt(0) === "-") return "The name can't start with -.";
    if (/[\u0000-\u001f\u007f]/.test(n)) return "The name has a character a folder can't have.";
    if (n.length > 100) return "That name is too long (100 characters at most).";
    return "";
  }

  function mkdirJoin(parent, name) {
    return (parent === "/" ? "" : parent) + "/" + name;
  }

  function mkdirPreview() {
    var n = newMkdirName.value.trim();
    var parent = newMkdirParent.value || "";
    newMkdirPath.textContent = parent
      ? "Will be " + homeRel(mkdirJoin(parent, n || "…")) +
        " on " + (newTarget ? deviceLabel(newTarget) : "this machine") +
        ", with a git repo inside. Nothing is made until you press Start."
      : "";
  }

  function openMkdir() {
    newStep(4);
    newMkdirParent.innerHTML = "";
    for (var i = 0; i < mkdirParents.length; i++) {
      var o = document.createElement("option");
      o.value = mkdirParents[i];
      // textContent: directory names off the device's own disk.
      o.textContent = homeRel(mkdirParents[i]);
      newMkdirParent.appendChild(o);
    }
    newMkdirName.value = "";
    newMkdirGo.disabled = false;
    mkdirPreview();
    newMkdirName.focus();
  }

  // Continue: name checked, then the device asked whether that folder is
  // already there (GET /api/repos/check — the desktop's own keystroke probe,
  // forwarded to the target). Only a folder that is NOT there goes on, as a
  // plan with folder_exists: false, so the review's confirm tick names it
  // and Start makes it. Nothing is created on this screen.
  var mkdirSeq = 0;
  function mkdirContinue() {
    var name = newMkdirName.value;
    var bad = folderNameError(name);
    if (bad) { newError(bad); newMkdirName.focus(); return; }
    var parent = newMkdirParent.value || "";
    if (!parent || parent.charAt(0) !== "/" || mkdirParents.indexOf(parent) < 0) {
      newError("Pick where the folder goes.");
      return;
    }
    var path = mkdirJoin(parent, name);
    var dev = newTarget;
    var seq = ++mkdirSeq;
    newError("");
    newMkdirGo.disabled = true;
    fetch(devicePath(dev, "/api/repos/check?path=" + encodeURIComponent(path)))
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.error) || "couldn't check that folder (" + r.status + ")");
          return j;
        });
      })
      .then(function (j) {
        if (seq !== mkdirSeq || newMkdir.classList.contains("hidden")) return;
        newMkdirGo.disabled = false;
        if (j.exists !== false) {
          newError(homeRel(path) + " is already there — pick it from the list, or choose another name.");
          return;
        }
        showPlan({
          device: dev,
          title: (newPlan && newPlan.title) || "",
          repo_path: path,
          prompt: (newPlan && newPlan.prompt) || newTextEl.value.trim(),
          // A brand-new project: the server's own `new:` plan shape —
          // in place, with a git repo made inside (init + first commit), so
          // the session has git features from its first turn.
          in_place: true,
          is_git: true,
          init_repo: true,
          folder_exists: false,
          folder_display: homeRel(path),
          note: "",
        });
      })
      .catch(function (err) {
        if (seq !== mkdirSeq) return;
        newMkdirGo.disabled = false;
        newError(errText(err, "couldn't check that folder") + " — try again.");
      });
  }

  // The folder a start goes to without asking, or null: the one used last
  // (the suggestions list them first, as "recent"), else the only one there
  // is. Several equally likely: null, and the list asks.
  function obviousFolder(rows) {
    rows = rows || [];
    if (rows.length && rows[0] && rows[0].source === "recent" && rows[0].path) return rows[0];
    if (rows.length === 1 && rows[0] && rows[0].path) return rows[0];
    return null;
  }

  // A hand-picked folder becomes the same shape a plan has, so step 2 and Start
  // have exactly one kind of thing to read.
  function pickFolder(row, note) {
    var git = !!row.is_git;
    showPlan({
      device: newTarget,
      // Never the folder's name: an empty Name is named by the server from
      // the task (the placeholder shows it), as the desktop does.
      title: (newPlan && newPlan.title) || "",
      repo_path: row.path || "",
      prompt: (newPlan && newPlan.prompt) || newTextEl.value.trim(),
      // Mirrors the create route's own clamp instead of hoping: a non-git folder
      // has no HEAD to fork a worktree from, so the server forces in-place, and
      // a review screen that said "worktree" over it would be promising
      // something the 202 quietly does not do. A plan's worktree choice survives
      // a folder correction; a bare pick defaults in-place for the same reason
      // the absent key does.
      in_place: !git || !!(newPlan && newPlan.asked_in_place),
      asked_in_place: !!(newPlan && newPlan.asked_in_place),
      is_git: git,
      // Never ticked for a folder the user chose off a list of folders that
      // already exist: git init here is a decision nobody made.
      init_repo: false,
      // Every row of this list is a directory the server found by walking the
      // disk, so there is nothing here to confirm the creation of.
      folder_exists: true,
      folder_display: homeRel(row.path),
      note: note || "",
    });
  }

  // Why Start can't run yet, or "" when it can. A sentence rather than a
  // disabled button: a greyed-out control with no explanation is the version of
  // a safety gate that people learn to ignore, and the gate's whole job is to be
  // read.
  function startBlockReason(p) {
    if (!p) return "say what you want to work on first";
    // A folder NAME must never reach POST /api/instances (see this section's
    // header). Unreachable by construction — a plan's repo_path is absolute by
    // contract and every list row came from the server's own walk — and checked
    // anyway, because the failure it guards is a directory created in whatever
    // the server's cwd happens to be.
    if (!p.repo_path || p.repo_path.charAt(0) !== "/")
      return "that folder didn't come back as a real path — pick one from the list";
    // THE CONFIRM GATE. Creating a directory is the one thing a plan proposes
    // that outlives the session and that no later undo reaches: closing a
    // session removes its worktree, but nobody ever comes back for the folder.
    // So a folder that is not there yet has to be agreed to in as many words,
    // and the refusal names the folder the same way the tick does.
    if (!p.folder_exists && !newConfirmEl.checked)
      return "This would create " + (p.folder_display || p.repo_path) +
        ", which isn't there yet — tick the box to confirm that folder first.";
    return "";
  }

  function startSession(startAnyway) {
    if (startBusy) return;
    harvestPlan();
    var blocked = startBlockReason(newPlan);
    if (blocked) { newError(blocked); return; }
    var p = newPlan;
    var model = planModel(p);
    var seq = ++startSeq;
    startBusy = true;
    newStartBtn.disabled = true;
    newStartBtn.textContent = "Starting…";
    newError("");
    fetch(devicePath(p.device, "/api/instances"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // FIVE KEYS, and three that ride along only when they mean something.
      // `program`, `launch_args`, `profile_id`, `provisioned` and
      // `workspace_strategy` are absent on purpose: an absent key inherits
      // whatever the user configured on the desktop, which is the entire
      // reason the phone never has to ask about any of them.
      //  - create_folder, only for a folder that is not there yet, which
      //    startBlockReason has just made the user tick for by name. Without
      //    it the server refuses a missing folder ("No folder at …") — a typo
      //    must never become a directory — so a plan's new folder, or "New
      //    folder…", could never start from here.
      //  - profile_model, only for a model actually picked. Default sends no key,
      //    and the agent runs on whatever it normally uses.
      //  - start_anyway, only when the memory confirm said so.
      body: JSON.stringify(Object.assign({
        title: p.title,
        repo_path: p.repo_path,
        prompt: p.prompt,
        in_place: !!p.in_place,
        init_repo: !!p.init_repo,
        from_main: true,
      }, p.folder_exists ? {} : { create_folder: true },
        model ? { profile_model: model } : {},
        !p.device && autoPicked() ? { place: "auto" } : {},
        startAnyway === true ? { start_anyway: true } : {})),
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw apiError((j && j.error) || "create failed (" + r.status + ")", r.status, j);
          return j;
        });
      })
      .then(function (j) {
        // 202: the instance registers as Loading and its real start (worktree,
        // provisioning, tmux) runs in a background task, so the row arrives in
        // the list a poll later. The TITLE comes back from the server because an
        // auto-named session can be re-numbered under the engine lock, and
        // waiting for a name we invented would be waiting for a row that never
        // appears.
        var title = (j && j.title) || p.title;
        // The session exists whatever the sheet is doing now, so it is still
        // tracked and selected when it lands. On another device the 202 names
        // the session the way THAT device knows it; this server lists it
        // namespaced, and that is the row to wait for.
        pendingNew = deviceTitle(p.device, title);
        pendingNewUntil = Date.now() + PENDING_NEW_MS;
        // Auto sent it elsewhere: the 202 already names it the way THIS
        // server lists it (<device>::<title>), and says why.
        var placed = j && j.placement;
        if (placed && !placed.here && j.device) pendingNew = title;
        flashStatus(placed && placed.reason && (!placed.here || placed.fell_back)
          ? placed.reason.replace(/^Auto → /, placed.here ? "Started here: " : "Starting on ")
          : "starting " + title + (p.device ? " on " + deviceLabel(p.device) : "") + "…");
        setTimeout(poll, 800);
        // But the SHEET belongs to whoever is using it. Tap Start, dismiss the
        // sheet while the POST is in flight, tap "+" and start typing: without
        // this guard the 202 closed the sheet under the user and threw away the
        // sentence they were writing. closeNewSheet already reset the button.
        if (seq !== startSeq) return;
        resetStartBtn();
        closeNewSheet();
      })
      .catch(function (err) {
        // The sheet STAYS OPEN. A 409 on a name that already exists is fixed by
        // editing the name that is on screen, and #status lives behind this
        // sheet where nobody could read it anyway. Unless it is not this
        // create's sheet any more — the mirror image of the .then guard above,
        // and without it the PREVIOUS session's create failure is written into
        // the freshly reopened sheet.
        if (seq !== startSeq) return;
        resetStartBtn();
        if (memoryConfirm(err, function () { startSession(true); })) {
          newError("Not started yet: memory is low.");
          return;
        }
        newError(errText(err, "could not start the session"));
      });
  }

  // Select the session we just created, once it exists. Done from the poll tick
  // rather than from the create's own .then because the 202 is an acceptance,
  // not an arrival — selecting a title that isn't in the picker yet would
  // connect a websocket to a session tmux hasn't been told about.
  function claimPending() {
    if (!pendingNew) return;
    for (var i = 0; i < instances.length; i++) {
      if (instances[i].title === pendingNew) {
        var title = pendingNew;
        pendingNew = "";
        // renderPicker has already run for this tick (a new title always moves
        // the signature), so the row exists to be selected.
        select(title);
        return;
      }
    }
    if (Date.now() > pendingNewUntil) {
      var gone = pendingNew;
      pendingNew = "";
      flashStatus(gone + " didn't start — open it on the desktop to see why");
    }
  }

  // The other half of the loading guard. A poll tick is the only thing on this
  // page that re-fires by itself, so it is what notices provisioning finished
  // and attaches the terminal — the picker cannot, for all the reasons select()
  // lists. Bounded by nothing on purpose: the row leaves "loading" either way
  // (it starts, it fails and disappears, and claimPending's own deadline covers
  // the create that never joins the list at all).
  function attachWhenReady() {
    if (!awaitingReady) return;
    // Selection moved on; that select() already decided whether to connect.
    if (awaitingReady !== current) { awaitingReady = ""; return; }
    if (isLoading(current)) return;
    // Paused: the Paused line stays up; attach once Resume flips the status.
    if (agentPaused(current)) return;
    // Asleep: the Asleep line stays up; attach once a message woke it.
    if (agentAsleep(current)) return;
    awaitingReady = "";
    connect();                 // onopen clears the provisioning line
  }

  document.getElementById("new-btn").addEventListener("click", openNewSheet);
  emptyEl.addEventListener("click", openNewSheet);
  newGoBtn.addEventListener("click", describeIt);
  newSkipBtn.addEventListener("click", skipPlan);
  document.getElementById("new-cancel").addEventListener("click", closeNewSheet);
  newStartBtn.addEventListener("click", startSession);
  document.getElementById("new-back").addEventListener("click", function () {
    harvestPlan();
    newStep(1);
  });
  newDeviceEl.addEventListener("change", function () {
    devicePick = newDeviceEl.value || "";
    autoTouched = true;
  });
  newModelEl.addEventListener("change", function () {
    modelPick = newModelEl.value || "";
  });
  newInplaceEl.addEventListener("change", function () {
    if (!newPlan || !canChooseMode(newPlan)) return;
    newPlan.in_place = newPlan.asked_in_place = !!newInplaceEl.checked;
    newModeEl.textContent = modeLine(newPlan);
  });
  newPromptEl.addEventListener("input", function () {
    newTitleEl.placeholder = namePlaceholder();
  });
  newFolderBtn.addEventListener("click", function () {
    harvestPlan();
    loadFolders("Pick the folder this session should work in.", 2);
  });
  document.getElementById("new-folders-back").addEventListener("click", function () {
    newStep(foldersBack);
  });
  document.getElementById("new-mkdir-back").addEventListener("click", function () {
    mkdirSeq += 1;
    newStep(3);
  });
  newMkdirGo.addEventListener("click", mkdirContinue);
  newMkdirName.addEventListener("input", function () { newError(""); mkdirPreview(); });
  newMkdirParent.addEventListener("change", mkdirPreview);
  newMkdirName.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") { ev.preventDefault(); mkdirContinue(); }
  });
  // Ticking the gate clears the refusal it caused — leaving "tick the box
  // first" on screen under a ticked box is the sheet arguing with itself.
  newConfirmEl.addEventListener("change", function () {
    if (newConfirmEl.checked) newError("");
  });
  // Enter continues, Shift+Enter keeps editing — the same bargain the compose
  // box strikes, because this is the same kind of box on the same keyboard.
  newTextEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); describeIt(); }
  });
  // Tap the dimmed backdrop to dismiss, like the commit sheet.
  newSheet.addEventListener("click", function (ev) {
    if (ev.target === newSheet) closeNewSheet();
  });
  // Every field in here is one the soft keyboard can bury; focusin/focusout
  // bubble, so one pair of listeners covers all of them.
  newSheet.addEventListener("focusin", nudgeViewport);
  newSheet.addEventListener("focusout", nudgeViewport);

  // --- sessions, session actions, recently closed, questions ------------------
  // What the rail's row menu does, on a phone: open a session, Close it (keeps
  // the worktree), Delete it (asked first, inline), Resume it if paused, Restart
  // it when it is offline, and bring a closed one back. Every question is a
  // sheet on this page — confirm() and friends are a silent "no" in the
  // desktop app and in some phone shells.
  var sessionsSheet = document.getElementById("sessions-sheet");
  var actSheet = document.getElementById("act-sheet");
  var actTitleEl = document.getElementById("act-title");
  var actStateEl = document.getElementById("act-state");
  var actListEl = document.getElementById("act-list");
  var actErrEl = document.getElementById("act-error");
  var recentSheet = document.getElementById("recent-sheet");
  var recentListEl = document.getElementById("recent-list");
  var recentErrEl = document.getElementById("recent-error");
  var askSheetEl = document.getElementById("ask-sheet");
  var askTitleEl = document.getElementById("ask-title");
  var askDetailEl = document.getElementById("ask-detail");
  var askOkBtn = document.getElementById("ask-ok");
  var askCancelBtn = document.getElementById("ask-cancel");
  var askFieldEl = document.getElementById("ask-field");

  function openSheet(el) { el.classList.remove("hidden"); }
  function closeSheet(el) { el.classList.add("hidden"); }

  function openSessionsSheet() {
    renderRows();   // closed: a fresh sort, then held while open
    document.getElementById("sessions-voice-note").classList.toggle("hidden", voice.state === "off");
    askNotifyRender();
    openSheet(sessionsSheet);
  }

  // --- the ask sheet: one question, or one gate explained ---
  var askRun = null;
  // `field` ({placeholder, label}) adds one line of text to the question —
  // Not verified…'s note: onOk then gets what was typed.
  function askSheet(title, detail, okLabel, onOk, field) {
    askTitleEl.textContent = title;
    askDetailEl.textContent = detail || "";
    askRun = okLabel ? onOk : null;
    askOkBtn.textContent = okLabel || "";
    askOkBtn.classList.toggle("hidden", !okLabel);
    // With nothing to do but read it, the one button is an acknowledgement.
    askCancelBtn.textContent = okLabel ? "Cancel" : "OK";
    askFieldEl.value = "";
    askFieldEl.placeholder = (field && field.placeholder) || "";
    askFieldEl.setAttribute("aria-label", (field && field.label) || "");
    askFieldEl.classList.toggle("hidden", !field);
    openSheet(askSheetEl);
    // Focus lands on Cancel, as on the desktop's Delete strip: a second tap of
    // whatever opened this never answers it. A question with a field is
    // opened to be typed in, so the field takes it.
    if (field) askFieldEl.focus();
    else askCancelBtn.focus();
  }
  function closeAsk() {
    askRun = null;
    closeSheet(askSheetEl);
  }

  // --- one session's actions ---
  var actFor = "";            // the title the open actions sheet is about
  var actBusy = false;
  // A long press opens this sheet while the finger is still down; the release
  // that follows must not land as a tap on whatever row is now under it.
  var actOpenedAt = 0;
  var ACT_SETTLE_MS = 400;
  function actSettled() { return Date.now() - actOpenedAt > ACT_SETTLE_MS; }

  function instByTitle(title) {
    for (var i = 0; i < instances.length; i++)
      if (instances[i].title === title) return instances[i];
    return null;
  }

  function actError(msg) {
    actErrEl.textContent = msg || "";
    actErrEl.classList.toggle("hidden", !msg);
  }

  // "Folder in use by a, b. Close those first." — the rail's sentence
  // (sessionActions.ts folderInUseText) for the 409 Delete answers while a
  // copy of the session still works in the same folder.
  function folderInUseText(titles) {
    return "Folder in use by " + (titles.length ? titles.join(", ") : "another session") + ". Close those first.";
  }
  function folderInUse(err) {
    if (!err || err.status !== 409 || !err.body || err.body.error !== "folder in use") return null;
    return Array.isArray(err.body.sessions) ? err.body.sessions.map(String) : [];
  }
  function keptRunningText(j) {
    var n = (j && Array.isArray(j.children)) ? j.children.length : 0;
    if (!n) return "";
    return " · " + (n === 1 ? "1 worker session kept running" : n + " worker sessions kept running");
  }

  // The key bar's editor on ⋯: "Edit keys…" on the 1.0 page (SPEC §12.2
  // PH8), 0.24's "Keys" on the classic one.
  function KEYS_ROW_WORD() {
    return typeof flock !== "undefined" && flock.v1 ? "Edit keys…" : "Keys";
  }
  // A small heading between a sheet's groups ("This phone", "Experimental").
  function flockSubHead(text) {
    var sub = document.createElement("div");
    sub.className = "act-sub";
    sub.textContent = text;
    return sub;
  }
  // Told to pause at the end of its turn (Stop all, Running by itself's
  // Pause) and still in it (core/unattended stops_at_turn_end): its line.
  function turnEndWords(inst) {
    return inst && inst.stops_at_turn_end && inst.status !== "paused" ? "stops when its turn ends" : "";
  }
  // Stop it now: the marked session pauses at once, mid-turn; its work
  // stays (POST /api/unattended/running/agent:<title>/now, the desktop's).
  function stopNowRow(title) {
    return actRow("Stop it now", "pauses it at once, mid-turn; its work stays", function () {
      closeActSheet();
      fetch("/api/unattended/running/" + encodeURIComponent("agent:" + title) + "/now", { method: "POST" })
        .then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (!r.ok) throw apiError(String(j.detail || j.error || "it didn't pause"), r.status, j);
            flashStatus(nameOf(title) + " is paused now. Its work stays");
            poll();
          });
        }, function () { throw unreachableError(); })
        .catch(function (err) { flashStatus("Couldn't stop " + nameOf(title) + ": " + errText(err, "it didn't pause"), 5000); });
    }, "act-danger");
  }
  function actRow(label, hint, run, extraCls) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "new-row act-row" + (extraCls ? " " + extraCls : "");
    var main = document.createElement("span");
    main.className = "act-label";
    main.textContent = label;
    b.appendChild(main);
    if (hint && typeof flock !== "undefined" && flock.on) hint = flockHint(hint);
    if (hint) {
      var h = document.createElement("span");
      h.className = "act-hint";
      h.textContent = hint;
      b.appendChild(h);
    }
    b.addEventListener("click", function () { if (!actBusy && actSettled()) run(b); });
    return b;
  }

  // Flock: a Home pill opens the sheet FOCUSED on what the session needs —
  // the route stop's Done / Skip, a Restart — with "All actions" one row down.
  var actFocus = false;
  function openActSheet(title, focus) {
    actFocus = focus === true;
    actFor = title || "";
    actBusy = false;
    actSpeedOpen = false;
    loadTouchSpeed().then(refreshSpeedHint);   // the desktop's speed may have moved since
    actOpenedAt = Date.now();
    actError("");
    renderActSheet();
    closeSheet(sessionsSheet);
    openSheet(actSheet);
  }
  function closeActSheet() {
    actFor = "";
    closeSheet(actSheet);
  }

  // ⋯ → Stop: on the session on screen, while its agent works, through the
  // agent's own socket (Chat keeps it on the agent; Terminal's is a shell).
  function stopOffered(title, inst, ss) {
    return !!inst && !isPeerRow(inst) && ss.state === "working" && title === current && tab === "agent";
  }
  // The key is the provider's (GET /keys → stop: Esc for Claude Code, …),
  // written to the agent's terminal like the agent keys' Stop.
  function stopRow(title) {
    return actRow("Stop", "stops what it is doing now; the session stays open", function () {
      closeActSheet();
      stopAgent(title);
    });
  }
  function stopAgent(title) {
    var name = nameOf(title);
    fetch("/api/instances/" + encodeURIComponent(title) + "/keys?dialog=0", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (map) {
        var k = map && map.stop && map.stop.bytes ? map.stop : null;
        if (!k) { flashStatus("Couldn't stop " + name + ": its agent has no stop key here."); return; }
        // Chat holds no socket (its terminal is not on screen): the key goes
        // through one for the moment it takes.
        if (title !== current || tab !== "agent" || !pressOnce(title, k.bytes)) {
          flashStatus("Couldn't stop " + name + ": its terminal isn't connected. Open its Agent tab and press Stop.");
          return;
        }
        flashStatus("Stopping " + name + " (" + (k.hint || "its stop key") + ")…");
      });
  }
  // Chat's Stop (mobile.html #chat-stop-row): the ⋯ → Stop row on the screen
  // itself while the agent works. In the first-click test only 10 of 20
  // simulated people opened ⋯ to stop an agent, no non-programmer did.
  // Its elements are looked up on the first sync, not at load.
  var chatStop = { row: null, btn: null, sentAt: 0, wired: false };
  function chatStopEls() {
    if (!chatStop.wired) {
      chatStop.wired = true;
      chatStop.row = document.getElementById("chat-stop-row");
      chatStop.btn = document.getElementById("chat-stop");
      if (chatStop.btn) chatStop.btn.addEventListener("click", function () {
        if (!current || chatStop.btn.disabled) return;
        chatStop.sentAt = Date.now();
        stopAgent(current);
        chatStopSync();
        setTimeout(function () { chatStopSync(); }, 6100);
      });
    }
    return chatStop.row && chatStop.btn ? chatStop : null;
  }
  function chatStopShown(inst) {
    if (typeof flock === "undefined" || !flock.on || flock.state.screen !== "session" || flock.state.view !== "chat") return false;
    if (!inst || inst.title !== current) return false;
    return stopOffered(current, inst, sessionState(inst));
  }
  function chatStopSync(inst) {
    if (typeof chatStop === "undefined" || !chatStopEls()) return;
    var on = chatStopShown(inst === undefined ? instByTitle(current) : inst);
    if (!on) chatStop.sentAt = 0;
    var was = !chatStop.row.classList.contains("hidden");
    chatStop.row.classList.toggle("hidden", !on);
    // A tap is answered at once; the next poll says whether it stopped.
    var busy = on && chatStop.sentAt && Date.now() - chatStop.sentAt < 6000;
    chatStop.btn.disabled = !!busy;
    chatStop.btn.textContent = busy ? "Stopping…" : "Stop";
    if (was !== on) fitSoon();
  }
  function renderActSheet() {
    actListEl.innerHTML = "";
    var title = actFor;
    var inst = title ? instByTitle(title) : null;
    actTitleEl.textContent = title ? nameOf(title) : "No session open";
    actStateEl.innerHTML = "";
    if (inst) {
      var ss = sessionState(inst);
      var chip = document.createElement("span");
      chip.className = "state-chip tone-" + ss.tone;
      chip.textContent = typeof flock !== "undefined" && flock.on ? flockLabelOf(inst, ss) : ss.label;
      actStateEl.appendChild(chip);
      var peer = isPeerRow(inst);
      var vm = peer ? null : verifyModel(inst);
      // Starting a Verify follows the desktop's rule (canStartVerify): never
      // for a remote, peer, provisioning, paused or workspace-missing session.
      if (vm && !canStartVerify(inst)) {
        vm.acts = vm.acts.filter(function (a) { return a.key !== "verify_start"; });
        if (!vm.waits && !vm.acts.length) vm = null;
      }
      var rm = peer ? null : routeModel(inst);
      // The Verify / route block below says the same thing, step by step.
      var told = (vm && vm.head && /^verify_/.test(ss.reason || "")) ||
                 (vm && vm.head && (ss.label === "Verifying" || ss.label === "Verified")) ||
                 (rm && (ss.reason === "flight_you" || ss.reason === "flight_halted" || ss.reason === "flight_paused" ||
                         ss.label === "Paused route" || ss.label === "Paused by you"));
      // Flock: "Working" needs no sentence after it; a hint that says more stays.
      if (typeof flock !== "undefined" && flock.on && (ss.state === "working" || ss.state === "idle")) told = true;
      if (ss.hint && !told) {
        var h = document.createElement("span");
        h.className = "act-hint";
        h.textContent = "  " + (typeof flock !== "undefined" && flock.on ? flockHint(ss.hint) : ss.hint);
        actStateEl.appendChild(h);
      }
      // A phone that may only answer (core/phone_gate.py refuses every
      // session action to it): the head and a line, no button. Until the
      // phone's rights are known it is treated the same way.
      var MW = typeof window !== "undefined" ? window.MindFlockWork : null;
      if (typeof flock !== "undefined" && flock.v1 && MW && MW.answerOnly && MW.answerOnly() !== false) {
        actListEl.appendChild(folderNote("This phone can only answer: act on " + nameOf(title) + " on your computer."));
        return;
      }
      // What the route and Verify wait on, and the taps that answer them —
      // first, so the one thing to do is one tap away. A Verify that waits on
      // nothing (Verify, or Verify again once verified) comes after Restart /
      // Wake / Resume, and not at all while the agent is gone or starting.
      if (vm && (inst.status === "paused" || inst.workspace_missing)) vm = null;
      if (rm && typeof flock !== "undefined" && flock.on) rm = flockWaitWords(inst, rm);
      if (rm) actListEl.appendChild(waitBlock(title, rm, "act-route"));
      if (vm && vm.waits) actListEl.appendChild(waitBlock(title, vm, "act-verify"));
      if (actFocus && typeof flock !== "undefined" && flock.on && !isPeerRow(inst)) {
        if (ss.restartable)
          actListEl.appendChild(restartRow(title, inst, "act-next"));
        flockFocusRows(title).forEach(function (r) { actListEl.appendChild(r); });
        return;
      }
      if (isPeerRow(inst)) {
        // Theirs: say whose it is; Restart, Close, Delete… are the sharer's.
        actListEl.appendChild(folderNote(peerWho(inst) + "'s session · " + peerModeWords(inst) +
          " — it runs on their machine; closing it, pushing and the rest are theirs."));
      } else {
        // Restart (offline) or Start (held offline), and Wake (asleep) —
        // here and on another of your devices alike (restartSession).
        if (ss.restartable)
          actListEl.appendChild(restartRow(title, inst, "", inst.held_offline ? "Start" : ss.restartLabel || "Restart"));
        if (inst.sleeping && inst.status !== "paused")
          actListEl.appendChild(restartRow(title, inst, "", "Wake"));
        // Stop: interrupt the turn, keep the session (the agent keys' Stop,
        // which Chat does not show). Without it the only stop-like row was
        // Close session, and the usability sweep (2026-12-14) found all 20
        // personas would tap that to stop a working agent; with it, Stop.
        if (turnEndWords(inst)) actListEl.appendChild(stopNowRow(title));
        if (stopOffered(title, inst, ss)) actListEl.appendChild(stopRow(title));
        // No Pause here, as on the desktop's menus (the palette, the CLI and the
        // API still pause); a paused session is resumed from this sheet.
        if (inst.status === "paused")
          actListEl.appendChild(actRow("Resume session", "starts the agent again in the same worktree",
            function () { sessionCall(title, "resume", "Resuming " + nameOf(title) + "…", "Resume failed"); }));
        if (vm && !vm.waits)
          actListEl.appendChild(waitBlock(title, vm, "act-verify"));
        // Flock: the git bar is one next-step button in the header; every
        // step is still here, the next one marked.
        if (typeof flock !== "undefined" && flock.on) flockGitRows(title, inst).forEach(function (r) { actListEl.appendChild(r); });
        // Move to › (SPEC §13.1.1, T-154): the desktop's list of computers,
        // for a phone that may do more than answer.
        var MC = typeof window !== "undefined" ? window.MindFlockComputers : null;
        var moveRow = MC && typeof flock !== "undefined" && flock.v1 ? MC.moveRow(title, inst, function (label, hint, run) {
          return actRow(label, hint, function () { closeActSheet(); run(); });
        }) : null;
        if (moveRow) actListEl.appendChild(moveRow);
        // On the Lock Screen: only the iPhone app can (mobile-bridge.js cap
        // "follow"); the page's own notifications stay either way.
        var BR = typeof window !== "undefined" ? window.MindFlockBridge : null;
        if (BR && BR.can("follow") && typeof flock !== "undefined" && flock.v1 && v1MayAct()) {
          // One session at a time (docs/ios-bridge.md "follow"). The app has
          // no call that says which one it follows, so the page keeps the one
          // it asked for (BR.followed): that session's sheet offers to stop.
          if (BR.followed() === title)
            actListEl.appendChild(actRow("Stop following on the Lock Screen", "its route step leaves the Lock Screen", function () {
              closeActSheet();
              BR.unfollow().then(function (r) { if (!r.ok && r.error !== "cancelled") flockNote(r.message || "The Lock Screen did not take it."); });
            }));
          else
            actListEl.appendChild(actRow("Follow on the Lock Screen", "its route step on the Lock Screen until it stops", function () {
              closeActSheet();
              BR.follow(title).then(function (r) { if (!r.ok && r.error !== "cancelled") flockNote(r.message || "The Lock Screen did not take it."); });
            }));
        }
        actListEl.appendChild(actRow(typeof flock !== "undefined" && flock.on ? "Close session" : "Close", "stops the agent and moves it to Recently closed",
          function () { closeSession(title); }));
        // A peer (sandboxed shared-folder) session is unshared, never deleted —
        // the rail hides Delete for it too.
        if (!inst.peer_share)
          actListEl.appendChild(actRow("Delete…", "", function (btn) { askDelete(title, btn); }, "act-danger"));
      }
    } else if (title) {
      actListEl.appendChild(folderNote("This session is no longer open."));
    }
    if (typeof flock !== "undefined" && flock.on) {
      var sub = document.createElement("div");
      sub.className = "act-sub";
      sub.textContent = "This phone";
      actListEl.appendChild(sub);
    }
    // Flock: Shared files is here, where people look for it from a session
    // (first-click 2026-12-14: 14 of 20 opened this ⋯, none the Sessions
    // sheet, which drops it in the Flock). Home ⋯ keeps it too.
    if (typeof flock !== "undefined" && flock.on)
      actListEl.appendChild(actRow("Shared files", "files and pictures every session can use",
        function () { closeActSheet(); openHubSheet(); }));
    actListEl.appendChild(actRow("Recently closed", "reopen a session you closed",
      function () { closeActSheet(); openRecentSheet(); }));
    if (typeof KEYS !== "undefined" && KEYS) actListEl.appendChild(actRow(KEYS_ROW_WORD(), "the key bar on this phone: order, hide, add your own",
      function () { closeActSheet(); KEYS.openEditor(); }));
    actListEl.appendChild(actRow("Paired phones", "each phone's sign-in: rename it, or sign one out",
      function () { closeActSheet(); openPhonesSheet(); }));
    actSpeedRow = actListEl.appendChild(actRow("Scroll speed", touchSpeedHint(touchSpeed.speed, touchSpeed.def),
      function () { actSpeedOpen = !actSpeedOpen; renderActSheet(); }, "act-speed-row"));
    if (actSpeedOpen) actListEl.appendChild(touchSpeedPicker());
    // (typeof: tests run this function alone, without the FLOCK section.)
    if (typeof flock !== "undefined") {
      if (flock.on && title && current === title) actListEl.appendChild(flockSizeRow());
      if (flock.v1) actListEl.appendChild(flockSubHead("Experimental"));
      actListEl.appendChild(flockLayoutRow());
    }
  }

  // ⋯ → Scroll speed: the phone's own speed, a few steps; the tapped one
  // applies to the next drag and saves as the synced ui.mobile_scroll_speed.
  var actSpeedOpen = false, actSpeedRow = null;
  // A fresh read landed: say it on the row, leaving the rest of the sheet
  // (a Delete strip, a note being typed) as it is.
  function refreshSpeedHint() {
    var h = actSpeedRow && actSpeedRow.querySelector(".act-hint");
    if (h) h.textContent = touchSpeedHint(touchSpeed.speed, touchSpeed.def);
  }
  function touchSpeedPicker() {
    var box = document.createElement("div");
    box.className = "act-speed";
    var note = document.createElement("div");
    note.className = "act-hint";
    note.textContent = "Lines per row your finger drags on the phone, separate from the desktop's wheel speed.";
    box.appendChild(note);
    var row = document.createElement("div");
    row.className = "act-speed-steps";
    TOUCH_SPEED_STEPS.forEach(function (n) {
      if (n < touchSpeed.min || n > touchSpeed.max) return;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "act-speed-step" + (n === touchSpeed.speed ? " on" : "");
      b.textContent = String(n);
      b.addEventListener("click", function () { setTouchSpeed(n); });
      row.appendChild(b);
    });
    box.appendChild(row);
    return box;
  }
  function setTouchSpeed(n) {
    var was = touchSpeed.speed;
    touchSpeed.speed = n;   // the next drag uses it, saved or not yet
    actError("");
    renderActSheet();
    fetch("/api/mobile-scroll-speed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ speed: n })
    })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (j) { applyTouchSpeed(j); refreshSpeedHint(); })
      .catch(function () {
        touchSpeed.speed = was;
        actError("Couldn't save the scroll speed");
        renderActSheet();
      });
  }

  // One Verify or route block (verifyModel / routeModel): what it waits on in
  // the server's words, the person's steps, then its buttons.
  function waitBlock(title, m, cls) {
    var box = document.createElement("div");
    box.className = "act-wait " + cls;
    if (m.head) {
      var head = document.createElement("div");
      head.className = "act-wait-head";
      head.textContent = m.head;
      box.appendChild(head);
    }
    if (m.detail) {
      var d = document.createElement("div");
      d.className = "act-wait-detail";
      d.textContent = m.detail;
      box.appendChild(d);
    }
    if (m.steps.length) {
      if (m.stepsLabel) {
        var lab = document.createElement("div");
        lab.className = "act-wait-label";
        lab.textContent = m.stepsLabel;
        box.appendChild(lab);
      }
      var ol = document.createElement("ol");
      ol.className = "act-wait-steps";
      m.steps.forEach(function (s) {
        var li = document.createElement("li");
        var t = document.createElement("span");
        t.className = "act-step-text";
        t.textContent = s.text;
        li.appendChild(t);
        var pasteEl = pasteBoxEl(s.paste);
        if (pasteEl) li.appendChild(pasteEl);
        // Your steps say what to look for; failed ones what the agent saw.
        var lines = cls === "act-verify" && m.stepsLabel !== "What failed"
          ? [s.expect ? "Look for: " + s.expect : "", s.why ? "Why it's yours: " + s.why : ""]
          : [s.expect];
        lines.forEach(function (x) {
          if (!x) return;
          var e = document.createElement("span");
          e.className = "act-step-expect";
          e.textContent = x;
          li.appendChild(e);
        });
        ol.appendChild(li);
      });
      box.appendChild(ol);
    }
    m.acts.forEach(function (a, i) {
      box.appendChild(actRow(a.label, a.hint, function () { waitAct(title, a.key); },
                             i === 0 ? "act-primary" : ""));
    });
    return box;
  }

  // A Verify or route tap. Read off the row as it is NOW (the sheet may have
  // been open a while): a stop that moved on is not the one to answer.
  function waitAct(title, key) {
    var inst = instByTitle(title);
    var v = inst && verifyOf(inst);
    var plan = v ? String(v.plan || "") : "";
    var fl = inst && rowFlight(inst);
    var name = nameOf(title);
    if (key === "verify_start") {
      // One start for the phone: the sheet closes and the session opens on
      // its Agent tab, where its agent works the steps (startVerify).
      startVerify(title);
    } else if (key === "verify_yes" && plan) {
      actPost(planApi(plan, "confirm"), { verified: true }, "Couldn't confirm verified", function () {
        return "Confirmed verified";
      });
    } else if (key === "verify_no" && plan) {
      askSheet("Not verified — what did you see?",
        "Say what didn't behave. " + name + "'s agent gets your note, and the verify reads failed.",
        "Not verified",
        function (note) {
          var body = note ? { verified: false, note: note } : { verified: false };
          actPost(planApi(plan, "confirm"), body, "Couldn't mark it not verified", function (j) {
            return "Marked not verified — " +
                   (j && j.delivered === false ? "your note is saved; the agent hasn't got it yet" : "the agent gets your note");
          });
        },
        { placeholder: "What did you see? The agent gets this", label: "What wasn't verified" });
    } else if (key === "verify_fix" && plan) {
      actPost(planApi(plan, "fix"), { in_session: true }, "Fix didn't start", function (j) {
        var to = j && j.session ? String(j.session) : "";
        return !to || to === title ? "Handed what failed to " + name + "'s agent"
                                   : "Opened " + nameOf(to) + " to fix what failed";
      });
    } else if (key === "verify_stop" && plan) {
      actPost(planApi(plan, "cancel"), {}, "Couldn't stop verifying", function () {
        return "Stopped verifying " + name + " — what it found so far is kept";
      });
    } else if (fl && fl.step && key === "route_fix") {
      actPost("/api/flights/" + encodeURIComponent(fl.id) + "/steps/" + encodeURIComponent(fl.step.id) + "/op/fix", {},
        routeUnread(fl) ? "Couldn't send it to the agent" : "Let the agent fix it failed", function () {
          return "Handed to the agent — " + (fl.step.title || "the stop") + " runs again after its fix";
        });
    } else if (fl && key === "route_stop") {
      // The desktop's question (FlightStrip useCancelAsk), in the ask sheet.
      askSheet("Stop this route?", "It stops where it is. Its session, branch and work are kept.", "Stop the route", function () {
        actPost("/api/flights/" + encodeURIComponent(fl.id) + "/cancel", {}, "Couldn't stop the route", function () {
          return "Route stopped — its session is kept";
        });
      });
    } else if (fl && fl.step && (key === "route_retry" || key === "route_skip" || key === "route_done")) {
      var verb = key.slice(6);
      actPost(routeAction(inst, fl, verb),
        verb === "retry" ? "Running it again failed" : verb === "skip" ? "Skip failed" : "Done failed", function () {
          if (verb === "done" && routeUnread(fl)) return "Counted as passed — the route carries on";
          return verb === "retry" ? (routeUnread(fl) ? "Running " : "Retrying ") + (fl.step.title || "the stop") + (routeUnread(fl) ? " again" : "")
               : verb === "skip" ? "Skipped — the route carries on" : "Done — the route carries on";
        });
    } else if (fl && key === "route_resume") {
      actPost(routeAction(inst, fl, "resume"), "Carry on failed", function () {
        return "Route carrying on";
      });
    } else {
      actError("That has moved on — close this and look again.");
    }
  }
  function planApi(plan, verb) {
    return "/api/test-plans/" + encodeURIComponent(plan) + "/" + verb;
  }
  // One POST from the sheet: it closes on success with `said(json)`, and stays
  // open with the server's own sentence on a refusal (`detail` — the fix
  // route's plain sentence — else `error`).
  // `remoteOf`: the row of another device's route this moves on — a failure
  // then says the device isn't answering, or needs updating, in words.
  // A route stop's action for actPost: the request (routeFetch) and the
  // words its failure says (routeErrWords) — a route that moved on or is
  // gone gets the list read again, so its card shows what is true now.
  function routeAction(inst, fl, verb) {
    return {
      send: function () { return routeFetch(inst, fl, verb); },
      words: function (status, j) {
        if (status === 404 || status === 409) setTimeout(poll, 300);
        return status ? routeErrWords(inst, verb, status, j) : remoteRoute(inst) ? routeFailWords(inst, 0, null) : "";
      },
    };
  }
  function actPost(path, body, failWord, said) {
    // (route, failWord, said): a routeAction — no body, its own words.
    var route = typeof path === "object" ? path : null;
    if (route) { said = failWord; failWord = body; }
    actBusy = true;
    actError("");
    (route ? route.send() : routePost(path, body))
      .then(function (x) {
        if (!x.r.ok && !route && routeIdGone(x.r.status, x.j)) {
          setTimeout(poll, 300);
          throw new Error("That route isn't here any more: it finished or was replaced");
        }
        if (!x.r.ok) throw new Error(route ? route.words(x.r.status, x.j) : (x.j && (x.j.detail || x.j.error)) || "request failed (" + x.r.status + ")");
        return x.j;
      }, function (e) {
        var w = route && route.words(0, null);
        throw w ? new Error(w) : e;
      })
      .then(function (j) {
        actBusy = false;
        closeActSheet();
        flashStatus(said(j));
        setTimeout(poll, 600);
      })
      .catch(function (err) {
        actBusy = false;
        if (actFor) actError(failWord + ": " + err.message);
        else flashStatus(failWord + ": " + err.message);
      });
  }

  // Resume / Restart / Wake: one POST each, the sheet closes on success and
  // stays open (with the server's sentence) on a refusal.
  function sessionCall(title, route, okMsg, failWord, body) {
    actBusy = true;
    actError("");
    postFor(title, route, body || {})
      .then(function () {
        actBusy = false;
        closeActSheet();
        flashStatus(okMsg);
        poll();
      })
      .catch(function (err) {
        actBusy = false;
        // Memory is low: a start of yours asks first (the ask sheet), and
        // Start anyway sends it again.
        if (memoryConfirm(err, function () {
          sessionCall(title, route, okMsg, failWord, { start_anyway: true });
        })) return;
        actError(failWord + ": " + err.message);
      });
  }

  // ---- Restart from the phone -------------------------------------------------
  // Every Restart / Wake / Start button on the phone (the open session's
  // header, its ⋯ sheet, a Home card's sheet) goes through restartSession: an
  // offline agent (POST …/revive: a dead terminal, or one held offline after
  // a crash), a sleeping one (POST …/wake), and either on ANOTHER of your
  // devices — its row's title is "<device>::<title>", and the server forwards
  // /api/instances/<device>::<title>/… to that device (core.remote's proxy).
  // It says "Restarting…" at once, then how it went without a refresh: back
  // (and working, when it is), or why not, in plain words. `restarting` holds
  // the ones under way; restartOnPoll reads each poll's rows for the outcome.
  var RESTART_WATCH_MS = 45000;   // how long a restarted agent has to show up
  var restarting = {};            // title -> {how, phase: "sending"|"waiting", at, sent, continued, warning}

  // What a Restart button offers for this row: {how: "revive"|"wake", label}
  // or null. Never a peer's row (theirs to restart), a paused one (Resume is
  // under ⋯) or one whose folder is gone.
  function restartOffer(inst) {
    if (!inst || isPeerRow(inst) || inst.status === "paused" || inst.workspace_missing) return null;
    var r = restarting[inst.title];
    if (r) return { how: r.how, label: restartWords(r.how, inst).ing + "…", busy: true };
    if (inst.sleeping) return { how: "wake", label: "Wake" };
    var ss = sessionState(inst);
    if (ss.state === "offline" && ss.restartable)
      return { how: "revive", label: inst.held_offline ? "Start" : "Restart" };
    return null;
  }
  // (A line never starts with the session's name: the toast capitalises
  // its first letter.)
  // The ⋯ sheet's row for it: Restart / Start / Wake (`label`, else what
  // restartOffer says), or, while one is under way, "Restarting…" that does
  // nothing more.
  function restartRow(title, inst, cls, label) {
    var ro = restartOffer(inst) || { how: inst.sleeping ? "wake" : "revive", label: inst.sleeping ? "Wake" : "Restart" };
    var hint = ro.busy ? "" : ro.how === "wake" ? "relaunches the sleeping agent, resuming the conversation"
                                                : "relaunches the agent, resuming the conversation";
    return actRow(ro.busy || !label ? ro.label : label, hint, function () {
      if (ro.busy) return;
      closeActSheet();
      restartSession(title, ro.how);
    }, cls);
  }
  function restartWords(how, inst) {
    if (how === "wake") return { ing: "Waking", verb: "wake", did: "Woke", back: "It is awake" };
    if (inst && inst.held_offline) return { ing: "Starting", verb: "start", did: "Started", back: "It is back" };
    return { ing: "Restarting", verb: "restart", did: "Restarted", back: "It is back" };
  }
  // The server's refusal in plain words (pure: tests run it under node).
  // `dev`: the device the session is on ("" for this one).
  function restartWhy(msg, status, dev) {
    var m = String(msg || "").trim();
    var where = dev || "That computer";
    if (!m && !status) m = UNREACHABLE;
    if (m === UNREACHABLE) return m;
    if (/remote control is disabled/i.test(m) || /allow remote control is off/i.test(m))
      return where + " doesn't take control from your other computers. Turn on Allow remote control there (Settings → Your computers → Advanced).";
    if (/did not accept the sender's credential|not_linked/i.test(m))
      return where + " no longer knows this one. Pair them again in Settings → Your computers.";
    if (/^(?:device|computer) '[^']*' (is not connected|unreachable)/i.test(m))
      return where + " can't be reached right now. Is it on and online?";
    if (/^instance not found/i.test(m) || status === 404)
      return "It is no longer open" + (dev ? " on " + dev : "") + ".";
    if (/paused/i.test(m)) return "It is paused. Resume it from ⋯.";
    if (/workspace no longer exists|workspace (is )?gone/i.test(m)) return "Its folder is gone. Delete it from ⋯.";
    m = m.replace(/\s+[—–]\s+/g, ". ");
    m = m.charAt(0).toUpperCase() + m.slice(1);
    return /[.!?)…]$/.test(m) ? m : m + ".";
  }
  // How a restart under way stands, given the row as the last poll read it
  // (pure). → null while it is still coming back, else {ok, msg}.
  function restartVerdict(r, inst, now) {
    var w = restartWords(r.how, r.inst || inst);
    var name = inst ? rowName(inst) : (r.name || "It");
    if (!inst) return { ok: false, msg: "Couldn't " + w.verb + " " + name + ": it is no longer open." };
    if (inst.waiting_for_memory)
      return { ok: true, msg: waitChip(inst.waiting_for_memory) + ": " + name + " starts by itself when its turn comes." };
    var down = inst.activity === "offline" || !!inst.sleeping || inst.status === "loading";
    if (!down) {
      var msg = w.did + " " + name + ". " + w.back + (inst.activity === "working" ? " and working" : "");
      if (r.continued) msg += ". It carries on where it left off";
      if (r.warning) msg += " (" + r.warning + ")";
      return { ok: true, msg: msg + "." };
    }
    if (now - (r.sent || r.at) < RESTART_WATCH_MS) return null;
    var dev = inst.device ? (inst.device_label || inst.device) : "";
    return { ok: false, msg: "Couldn't " + w.verb + " " + name + ": it didn't come back within " +
                             Math.round(RESTART_WATCH_MS / 1000) + " seconds. " +
                             (inst.sleeping ? "It is still asleep." : "Its terminal closed again.") +
                             " Try once more, or look at it on " + (dev || "the computer") + "." };
  }
  function restartSay(msg, fail) {
    setStatus(msg);
    // A good outcome goes by itself; a failure stays until it is tapped away.
    if (!fail && msg) statusFlashTimer = setTimeout(function () { setStatus(""); }, 5000);
  }
  function restartSession(title, how, anyway) {
    var inst = instByTitle(title);
    if (!title || (restarting[title] && restarting[title].phase === "sending")) return;
    var w = restartWords(how, inst);
    restarting[title] = { how: how, phase: "sending", at: Date.now(), name: inst ? rowName(inst) : title, inst: inst };
    restartSay(w.ing + " " + nameOf(title) + "…", true);
    restartSync();
    postFor(title, how === "wake" ? "wake" : "revive", anyway ? { start_anyway: true } : {})
      .then(function (j) {
        var r = restarting[title];
        if (!r) return;
        r.phase = "waiting";
        r.sent = Date.now();
        r.continued = !!(j && j.continued);
        r.warning = (j && j.memory_warning) || "";
        poll();
      })
      .catch(function (err) {
        delete restarting[title];
        restartSync();
        // Memory is low: the ask sheet, and Start anyway sends it again.
        if (memoryConfirm(err, function () { restartSession(title, how, true); })) { setStatus(""); return; }
        var dev = inst && inst.device ? (inst.device_label || inst.device) : "";
        restartSay("Couldn't " + w.verb + " " + nameOf(title) + ": " +
                   restartWhy(err && err.message, err && err.status, dev), true);
      });
  }
  function restartOnPoll() {
    var now = Date.now();
    for (var t in restarting) {
      var r = restarting[t];
      if (r.phase !== "waiting") continue;
      var v = restartVerdict(r, instByTitle(t), now);
      if (!v) continue;
      delete restarting[t];
      restartSay(v.msg, !v.ok);
    }
    restartSync();
  }
  // Redraw what shows a restart: the open session's header button.
  function restartSync() {
    updateActions();
  }

  // POST /api/instances/{title}/verify (verifyActions.ts startSessionVerify):
  // the sheet closes, the session opens on its Agent tab — the terminal where
  // its agent works the steps and you talk to it — and the status line says
  // so; a refusal stays on the sheet in the server's words.
  function startVerify(title) {
    actBusy = true;
    actError("");
    postFor(title, "verify", {})
      .then(function (j) {
        actBusy = false;
        closeActSheet();
        if (title !== current) select(title);
        if (view !== "agent") switchTab("agent");
        flashStatus("Verifying " + nameOf(title) + " — its agent writes its steps and works them in its terminal" +
                    (j && j.queued ? ", once its current turn ends" : ""));
        poll();
      })
      .catch(function (err) {
        actBusy = false;
        actError("Couldn't start verifying " + nameOf(title) + ": " + err.message);
      });
  }

  // "Memory is low" (backend core/launch_gate.py): the server answers a
  // person's start (Restart, Wake, Resume, New session) 409
  // {memory_confirm: true, level, message} while the machine is short of
  // memory. Asked in the ask sheet — confirm() is a silent "no" here — with
  // Start anyway as its one action. True when it asked.
  function memoryConfirm(err, again) {
    var b = err && err.status === 409 ? err.body : null;
    if (!b || b.memory_confirm !== true) return false;
    askSheet(
      b.level === "critical" ? "Memory is critically low" : "Memory is low",
      (b.message || "") +
        " Putting idle agents to sleep (on the desktop) frees memory and keeps their conversations.",
      "Start anyway",
      again
    );
    return true;
  }

  // --- ending a session: the row goes at the tap ---------------------------
  // Close and Delete take the session off the list before the request is
  // sent (the server answers in a few milliseconds and stops the agent
  // behind its answer). poll() leaves it out (withoutEnding) until the
  // server has answered — or for a minute at most, so a request that never
  // comes back cannot hide a row for good. A refusal puts the row back.
  var endingSince = {};            // title -> when its end was sent
  var ENDING_TTL_MS = 60000;
  function withoutEnding(list) {
    var now = Date.now(), any = false;
    Object.keys(endingSince).forEach(function (t) {
      if (now - endingSince[t] > ENDING_TTL_MS) delete endingSince[t];
      else any = true;
    });
    if (!any) return list;
    return list.filter(function (i) { return !endingSince[i.title]; });
  }
  function beginEnd(title) {
    endingSince[title] = Date.now();
    instances = withoutEnding(instances);
    closeActSheet();
    renderPicker();
    updateActions();
  }
  // The server ended it: one more read, started after its answer, then the
  // filter lets go of the name (a reopened session may take it again).
  function endSettled(title) {
    poll().then(function () { delete endingSince[title]; });
  }
  // The server refused, or nothing answered: the row comes back.
  function endRefused(title) {
    delete endingSince[title];
    poll();
  }

  function closeSession(title) {
    actError("");
    var name = nameOf(title);
    beginEnd(title);
    flashStatus("Closed — reopen from Recently closed");
    postFor(title, "close", {})
      .then(function (j) {
        var kept = keptRunningText(j);
        if (kept) flashStatus("Closed" + kept, 5000);
        endSettled(title);
      })
      .catch(function (err) {
        endRefused(title);
        flashStatus("Couldn't close " + name + " — it is still open: " + err.message, 6000);
      });
  }

  // Delete… turns its own row into the rail's inline strip: what it does, and
  // Cancel / Delete — focus on Cancel, so a second tap never deletes.
  function askDelete(title, btn) {
    actError("");
    var strip = document.createElement("div");
    strip.className = "delete-strip";
    var msg = document.createElement("div");
    // The branch goes only when nothing on it is lost (judge 10 daily 5):
    // GET /api/delete-check says whether its commits are nowhere else, and
    // then it stays unless the box is ticked (the server keeps it anyway).
    msg.textContent = DELETE_CHECKING;
    var box = document.createElement("label");
    box.className = "delete-strip-branch";
    box.hidden = true;
    var tick = document.createElement("input");
    tick.type = "checkbox";
    var tickWords = document.createElement("span");
    box.appendChild(tick);
    box.appendChild(tickWords);
    var risk = null;
    if (title.indexOf("::") < 0) {
      fetch("/api/delete-check?titles=" + encodeURIComponent(title))
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          risk = (j && j.sessions && j.sessions[0]) || null;
          msg.textContent = deleteStripText(risk);
          if (risk) { tickWords.textContent = onlyLoose(risk) ? " Also delete its branch" : " Also delete its branch (" + nowhereElse(risk.commits) + ")"; box.hidden = false; }
        })
        .catch(function () {});
    }
    var btns = document.createElement("div");
    btns.className = "delete-strip-btns";
    var cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Cancel";
    var del = document.createElement("button");
    del.type = "button";
    del.className = "act-danger";
    del.textContent = "Delete";
    cancel.addEventListener("click", function () { renderActSheet(); });
    del.addEventListener("click", function () {
      if (actBusy) return;
      // Asked and answered: from here it is Close's road — the row goes at
      // the tap, the folder and branch are removed behind the answer.
      var name = nameOf(title);
      var dropBranch = !!(risk && tick.checked);
      beginEnd(title);
      flashStatus("Deleted " + name + (onlyLoose(risk) ? " \u2014 " + looseKept(risk.commits) : risk && !dropBranch ? " \u2014 its branch stays (" + nowhereElse(risk.commits) + ")" : " — removing its worktree and branch"));
      postFor(title, "cleanup", dropBranch ? { delete_branch: true } : {})
        .then(function (j) {
          var kept = keptRunningText(j);
          if (kept) flashStatus("Deleted " + name + kept, 5000);
          endSettled(title);
        })
        .catch(function (err) {
          endRefused(title);
          var held = folderInUse(err);
          flashStatus(
            held ? "Couldn't delete " + name + ". " + folderInUseText(held)
                 : "Couldn't delete " + name + " — it is still open: " + err.message,
            6000
          );
        });
    });
    btns.appendChild(cancel);
    btns.appendChild(del);
    strip.appendChild(msg);
    strip.appendChild(box);
    strip.appendChild(btns);
    btn.parentNode.replaceChild(strip, btn);
    cancel.focus();
  }
  var DELETE_CHECKING = "Deletes the folder, including uncommitted changes. Its branch goes too, unless it has commits that are not merged or pushed. This can't be undone \u2014 use Close to keep it.";
  // "2 commits are nowhere else" (the desktop's lib/deleteCheck nowhereElse).
  function nowhereElse(n) {
    if (!(n > 0)) return "its commits may be nowhere else";
    return n + (n === 1 ? " commit is" : " commits are") + " nowhere else";
  }
  // Only commits made off the branch: Delete keeps each on a branch of its
  // own, ticked or not (the desktop's lib/deleteCheck onlyLoose).
  function onlyLoose(r) { return !!(r && r.loose && r.branch_commits === 0); }
  function looseKept(n) { return n + (n === 1 ? " commit" : " commits") + " made off its branch " + (n === 1 ? "is kept on a branch of its own" : "are kept on a branch of their own"); }
  // The strip's words once the check is back (the desktop's deleteConfirmText).
  function deleteStripText(r) {
    if (!r) return "Deletes the folder and branch, including uncommitted changes. This can't be undone \u2014 use Close to keep it.";
    if (onlyLoose(r)) return "Deletes the folder and branch, including uncommitted changes. " + looseKept(r.commits).replace(/^./, function (c) { return c.toUpperCase(); }) + ". This can't be undone \u2014 use Close to keep it.";
    var has = r.commits > 0 ? "has " + r.commits + (r.commits === 1 ? " commit that is" : " commits that are") + " not merged or pushed" : "may have commits that are not merged or pushed";
    return "Deletes the folder, including uncommitted changes. Its branch \u201c" + r.branch + "\u201d " + has + ", so it stays unless you tick the box. This can't be undone \u2014 use Close to keep it.";
  }

  // --- recently closed ---
  var recentSeq = 0;

  // closed_at arrives as epoch seconds, epoch ms or an ISO string.
  function closedMs(x) {
    var v = x && x.closed_at;
    if (typeof v === "number") return v < 1e12 ? v * 1000 : v;
    var n = Date.parse(v);
    return isNaN(n) ? 0 : n;
  }
  function agoWord(ms) {
    if (!ms) return "";
    var s = Math.max(0, (Date.now() - ms) / 1000);
    if (s < 3600) return Math.max(1, Math.round(s / 60)) + "m ago";
    if (s < 86400) return Math.round(s / 3600) + "h ago";
    return Math.round(s / 86400) + "d ago";
  }

  function recentError(msg) {
    recentErrEl.textContent = msg || "";
    recentErrEl.classList.toggle("hidden", !msg);
  }

  // How long one other device may take to answer before its rows are given up
  // on (the rest are shown; it gets a "couldn't reach" line).
  var RECENT_DEVICE_MS = 8000;

  // One source's list: this server's ("") or a connected device's, through
  // the fwd relay. A device that is slow or fails rejects; this one waits.
  function recentFetch(device) {
    var got = fetch(devicePath(device, "/api/recently-closed")).then(function (r) {
      if (!r.ok) throw new Error("couldn't read the list (" + r.status + ")");
      return r.json();
    });
    if (!device) return got;
    return Promise.race([got, new Promise(function (_, reject) {
      setTimeout(function () { reject(new Error("timed out")); }, RECENT_DEVICE_MS);
    })]);
  }

  // Every source's list, this device first. Single-device: just this one —
  // the sheet it always was.
  function openRecentSheet() {
    closeSheet(sessionsSheet);
    recentError("");
    recentListEl.innerHTML = "";
    recentListEl.appendChild(folderNote("Loading…"));
    openSheet(recentSheet);
    var seq = ++recentSeq;
    loadDevices()
      .then(function () {
        if (seq !== recentSeq) return null;
        var sources = [""];
        for (var i = 0; i < newDevices.length; i++) sources.push(newDevices[i].device);
        return Promise.all(sources.map(function (device) {
          return recentFetch(device).then(
            function (list) { return { device: device, list: Array.isArray(list) ? list : [] }; },
            function (err) { return { device: device, err: err }; });
        }));
      })
      .then(function (answers) {
        if (!answers || seq !== recentSeq) return;
        renderRecent(answers);
      });
  }

  // answers: [{device, list} | {device, err}], this device first.
  function renderRecent(answers) {
    recentListEl.innerHTML = "";
    if (answers.length === 1) {
      // One source: exactly today's sheet, error and all.
      if (answers[0].err) {
        recentError(errText(answers[0].err, "couldn't read the list"));
        return;
      }
    }
    var many = answers.length > 1;
    var rows = [], missed = [];
    answers.forEach(function (a) {
      if (a.err) { missed.push(deviceLabel(a.device)); return; }
      a.list.forEach(function (ent) { rows.push({ ent: ent, device: a.device }); });
    });
    // Newest first across every device.
    rows.sort(function (a, b) { return closedMs(b.ent) - closedMs(a.ent); });
    if (!rows.length) recentListEl.appendChild(folderNote("Nothing closed recently."));
    rows.forEach(function (r) {
      recentListEl.appendChild(recentRow(r.ent, r.device, many));
    });
    if (missed.length) recentListEl.appendChild(folderNote("couldn't reach " + missed.join(", ")));
  }

  // `device`: where it was closed ("" = here); `labelled`: name the device in
  // the sub line (only once there is more than one source; this one unnamed).
  function recentRow(ent, device, labelled) {
    var row = document.createElement("div");
    row.className = "recent-row";
    var text = document.createElement("span");
    text.className = "sess-text";
    var name = document.createElement("span");
    name.className = "sess-name";
    name.textContent = ent.title || "session";
    var sub = document.createElement("span");
    sub.className = "sess-sub";
    sub.textContent = [
      ent.branch || "",
      labelled && device ? deviceLabel(device) : "",
      agoWord(closedMs(ent)),
    ].filter(Boolean).join("  ·  ");
    text.appendChild(name);
    text.appendChild(sub);
    row.appendChild(text);
    if (ent.exists === false) {
      var gone = document.createElement("span");
      gone.className = "act-hint";
      gone.textContent = "worktree gone";
      row.appendChild(gone);
      return row;
    }
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "act recent-reopen";
    btn.textContent = "Reopen";
    btn.addEventListener("click", function () { reopenClosed(ent, btn, device || ""); });
    row.appendChild(btn);
    return row;
  }

  // Reopened where it was closed: another device's goes through the fwd relay
  // and comes back listed as <device>::<title>.
  function reopenClosed(ent, btn, device) {
    btn.disabled = true;
    // The agent can take seconds to boot: say so on the button meanwhile.
    btn.textContent = "Reopening…";
    recentError("");
    fetch(devicePath(device, "/api/recently-closed/" + encodeURIComponent(ent.id) + "/reopen"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.error) || "reopen failed (" + r.status + ")");
          return j;
        });
      })
      .then(function (j) {
        closeSheet(recentSheet);
        // Selected once it shows up in the list — the same wait a new session
        // gets (claimPending).
        pendingNew = deviceTitle(device, (j && j.title) || ent.title || "");
        pendingNewUntil = Date.now() + PENDING_NEW_MS;
        flashStatus("Reopened " + (ent.title || "session") + (device ? " on " + deviceLabel(device) : ""));
        poll();
      })
      .catch(function (err) {
        btn.disabled = false;
        btn.textContent = "Reopen";
        recentError(errText(err, "reopen failed"));
      });
  }

  document.getElementById("more-btn").addEventListener("click", function () { openActSheet(current); });
  document.getElementById("sessions-recent").addEventListener("click", openRecentSheet);
  document.getElementById("sessions-hub").addEventListener("click", openHubSheet);
  document.getElementById("sessions-new").addEventListener("click", function () {
    closeSheet(sessionsSheet);
    openNewSheet();
  });
  document.getElementById("act-done").addEventListener("click", closeActSheet);
  document.getElementById("recent-done").addEventListener("click", function () { closeSheet(recentSheet); });
  askOkBtn.addEventListener("click", function () {
    var run = askRun;
    var typed = askFieldEl.classList.contains("hidden") ? "" : askFieldEl.value.trim();
    closeAsk();
    if (run) run(typed);
  });
  askCancelBtn.addEventListener("click", closeAsk);
  // Tap the dimmed backdrop to dismiss, like the commit and new sheets.
  // Escape does the same for the topmost open one (a phone with a keyboard,
  // an iPad, a screen reader's dismiss gesture); before, it did nothing.
  var dismissable = [sessionsSheet, actSheet, recentSheet, askSheetEl];
  function dismissSheet(el) {
    if (el === actSheet) { if (actSettled()) closeActSheet(); }
    else if (el === askSheetEl) closeAsk();
    else closeSheet(el);
  }
  dismissable.forEach(function (el) {
    el.addEventListener("click", function (ev) {
      if (ev.target === el) dismissSheet(el);
    });
  });
  document.getElementById("sessions-done").addEventListener("click", function () { closeSheet(sessionsSheet); });
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape" || ev.defaultPrevented) return;
    if (typeof ask !== "undefined" && ask.open) return;  // the asking sheet's own Escape (Later)
    var open = dismissable.filter(function (el) { return !el.classList.contains("hidden"); });
    if (!open.length) return;
    // The last one in the page is drawn on top.
    open.sort(function (a, b) {
      return a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
    });
    ev.preventDefault();
    dismissSheet(open[open.length - 1]);
  });

  // --- wiring --------------------------------------------------------------
  pickerEl.addEventListener("click", openSessionsSheet);

  document.querySelectorAll(".tab").forEach(function (b) {
    b.addEventListener("click", function () {
      if (flock.on) flockTab(b.dataset.tab); else switchTab(b.dataset.tab);
    });
  });

  // Git workflow bar. Commit opens the message sheet; the rest POST straight
  // to their endpoints (with the desktop's questions and gates, asked on the
  // ask sheet).
  actionsEl.querySelectorAll(".act").forEach(function (b) {
    b.addEventListener("click", function () {
      if (b.disabled || gitBusy || !current) return;
      switch (b.dataset.act) {
        case "commit": openCommitSheet(); break;
        case "push": confirmPush(current); break;
        case "pr": doMakePr(current); break;
        case "merge": doMerge(false, current); break;
      }
    });
  });
  // Diff panel controls: flip the baseline (persisted), or re-read the diff.
  diffBaseBtn.addEventListener("click", function () {
    diffBase = diffBase === "head" ? "fork" : "head";
    try { localStorage.setItem("mf_diffbase", diffBase); } catch (e) {}
    setDiffBaseLabel();
    closeSheet(diffSheet);
    loadDiff();
  });
  document.getElementById("diff-refresh").addEventListener("click", function () {
    closeSheet(diffSheet);
    loadDiff();
  });
  document.getElementById("diff-done").addEventListener("click", function () { closeSheet(diffSheet); });
  diffFileBtn.addEventListener("click", openDiffFiles);
  diffPrevBtn.addEventListener("click", function () { showDiffFile(diffAt - 1); });
  diffNextBtn.addEventListener("click", function () { showDiffFile(diffAt + 1); });

  document.getElementById("commit-ok").addEventListener("click", submitCommit);
  document.getElementById("commit-cancel").addEventListener("click", closeCommitSheet);
  // Tap the dimmed backdrop (outside the sheet box) to dismiss.
  commitSheet.addEventListener("click", function (ev) {
    if (ev.target === commitSheet) closeCommitSheet();
  });
  // Ctrl/Cmd+Enter commits from the message box (hardware keyboards); plain
  // Enter inserts a newline since the message is multiline.
  commitText.addEventListener("keydown", function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") { ev.preventDefault(); submitCommit(); }
  });

  // Soft-key bar. Use pointerdown + preventDefault so tapping a key never blurs
  // the terminal's hidden textarea — otherwise the phone keyboard would dismiss
  // on every Esc/arrow tap. The keys themselves are this browser's layout
  // (mobile-keys.js, ⋯ → Keys), drawn into #keys, so one listener on the bar
  // serves every key, the ones added later included.
  var KEY_SEQ = {
    esc: "\x1b", tab: "\t", enter: "\r", "ctrl-c": "\x03",
    up: "\x1b[A", down: "\x1b[B", right: "\x1b[C", left: "\x1b[D",
  };
  var keysBar = document.getElementById("keys");
  if (KEYS) KEYS.mount(keysBar, { openSheet: function (el) { openSheet(el); }, closeSheet: function (el) { closeSheet(el); } });
  keysBar.addEventListener("pointerdown", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest(".key") : null;
    if (!btn || !keysBar.contains(btn)) return;
    ev.preventDefault();
    // Compose-aware: preventDefault SHOULD keep focus where it was, but
    // some mobile engines blur the field anyway, dismissing the keyboard —
    // so explicitly restore focus to the compose box after handling.
    var composing = document.activeElement === composeEl;
    var key = btn.dataset.key || (btn.id === "ctrl" ? "ctrl" : "");
    if (composing && key === "enter") {
      // ⏎ under an open draft means "send it" — same as the Send button.
      sendCompose();
      return;
    }
    if (KEYS) {
      var out = KEYS.press(key);
      if (out) send(out);
      if (composing) composeEl.focus();
      return;
    }
    if (btn.id === "ctrl") {
      setCtrl(!ctrlActive);
      if (composing) composeEl.focus();
      return;
    }
    var seq0 = KEY_SEQ[key];
    if (seq0) send(seq0);
    if (composing) composeEl.focus();
  });
  // The agent's keys above the bar (mobile-keys.js smartMount): the dialog's
  // own options while it asks; its Stop while a turn runs only when no bar
  // key sends it already (not Claude Code's Esc: the bar's esc is it). Only on the
  // agent's terminal (not Chat, Terminal or Diff, not Home, not a peer's).
  // --- FULL: full screen for the session on screen --------------------------
  // #full-btn (the session's bar) puts #app.full on: the bar, the tabs, the
  // git row and the cards leave (mobile.css), so the agent's output and the
  // box take the whole screen; #full-exit over the output's corner brings
  // them back. Where the browser has full screen for a page (Android Chrome,
  // desktop) it is asked for too, so its own bars go; iPhone Safari has none
  // for a page, and the in-page mode stands alone there. Leaving the
  // browser's full screen (its gesture, a keyboard's Esc) leaves ours. Kept
  // for this visit (sessionStorage): a reload or the next session opens full.
  var FULL_STORE = "mf_m_full";
  var fullBtn = document.getElementById("full-btn");
  var fullExitBtn = document.getElementById("full-exit");
  var fullNativeHeld = false;   // the browser's full screen is ours, now
  var fullApp = document.getElementById("app");
  function fullOn() { return fullApp.classList.contains("full"); }
  function fullNative() { return document.fullscreenElement || document.webkitFullscreenElement || null; }
  function fullSet(on, quiet) {
    on = !!on;
    fullApp.classList.toggle("full", on);
    if (fullBtn) fullBtn.setAttribute("aria-pressed", on ? "true" : "false");
    try { if (on) sessionStorage.setItem(FULL_STORE, "1"); else sessionStorage.removeItem(FULL_STORE); } catch (e) {}
    if (!quiet) {
      try {
        var el = document.documentElement;
        var go = on ? !fullNative() && (el.requestFullscreen || el.webkitRequestFullscreen)
                    : fullNative() && (document.exitFullscreen || document.webkitExitFullscreen);
        var p = go ? (on ? go.call(el) : go.call(document)) : null;
        if (p && p.catch) p.catch(function () {});   // refused: the in-page mode stands
      } catch (e) {}
    }
    fitSoon();
  }
  if (fullBtn) fullBtn.addEventListener("click", function () { fullSet(!fullOn()); });
  if (fullExitBtn) fullExitBtn.addEventListener("click", function () { fullSet(false); });
  ["fullscreenchange", "webkitfullscreenchange"].forEach(function (name) {
    document.addEventListener(name, function () {
      if (fullNative()) { fullNativeHeld = true; return; }
      if (fullNativeHeld && fullOn()) fullSet(false, true);
      fullNativeHeld = false;
    });
  });
  try { if (sessionStorage.getItem(FULL_STORE) === "1") fullSet(true, true); } catch (e) {}

  var smartKeysEl = document.getElementById("smart-keys");
  function smartOnTerminal() {
    if (!current || view !== "agent" || tab !== "agent") return false;
    if (typeof reader !== "undefined" && reader.open) return false;
    if (typeof flock !== "undefined" && flock.on && flock.state.screen !== "session") return false;
    if (appEl.classList.contains("fl-dead")) return false;
    return !isPeerRow(instByTitle(current));
  }
  function smartKeysSync(force) {
    if (KEYS && smartKeysEl) KEYS.smartSync(force === true);
  }
  if (KEYS && smartKeysEl) KEYS.smartMount(smartKeysEl, {
    title: function () { return current; },
    row: function (t) { return instByTitle(t) || {}; },
    onTerminal: smartOnTerminal,
    send: function (bytes) { send(bytes); },
    layout: function () { fitSoon(); },
    note: function (msg) { flashStatus(msg); },
    // POST /answer pinned to the dialog the keys were read from (and its
    // ask's number, when the server gave one), by the person.
    answer: function (title, dialogId, keys, seq) {
      var body = { keys: keys, dialog_id: dialogId, by: "user" };
      if (typeof seq === "number") body.seq = seq;
      return fetch("/api/instances/" + encodeURIComponent(title) + "/answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (r.ok) return { ok: true };
          if (r.status === 409 && j && j.dialog_answered) return { ok: true };
          return { ok: false, error: j && j.dialog_changed ? "The prompt changed: these are its answers now." : (j && j.error) || ("HTTP " + r.status) };
        });
      }, function () { return { ok: false, error: "Couldn't reach MindFlock." }; });
    },
  });

  // --- Paired phones (⋯ → Paired phones) --------------------------------------
  // Each phone signed in by a one-time link has a sign-in of its own
  // (core/mobile_access.py): listed with its name and when it was last seen,
  // renamed or signed out one at a time (GET /api/mobile/phones, POST
  // …/rename, …/revoke). Rename and Sign out ask on the row itself, never a
  // native dialog. A phone that came in on an old link (the shared token in
  // the URL) is moved onto its own sign-in once, on load (phonesAdopt).
  var phonesSheet = document.getElementById("phones-sheet");
  var phonesList = document.getElementById("phones-list");
  var phonesNote = document.getElementById("phones-note");
  var phonesErr = document.getElementById("phones-error");
  var phones = { data: null, editing: "", confirming: "", busy: false };
  function phonesError(msg) {
    phonesErr.textContent = msg || "";
    phonesErr.classList.toggle("hidden", !msg);
  }
  function phonesLoad() {
    return fetch("/api/mobile/phones", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status)); })
      .then(function (j) { phones.data = j; phonesRender(); }, function (err) {
        phonesError(failLine("Couldn't load the phones", errText(err, String(err))));
      });
  }
  function phonesPost(path, body) {
    phones.busy = true;
    phonesError("");
    return fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        phones.busy = false;
        if (!r.ok) { phonesError((j && j.error) || ("HTTP " + r.status)); return false; }
        return true;
      });
    }, function () { phones.busy = false; phonesError("Couldn't reach MindFlock."); return false; });
  }
  function phonesBtn(text, cls, run) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "ph-btn" + (cls ? " " + cls : "");
    b.textContent = text;
    b.addEventListener("click", function () { if (!phones.busy) run(); });
    return b;
  }
  function phonesRender() {
    var j = phones.data || { phones: [] };
    phonesList.textContent = "";
    phonesNote.textContent = j.pairing
      ? "A phone link from MindFlock's Settings, then Your phone, signs in one phone, once, within 10 minutes. Signing one out leaves the others signed in."
      : "This computer's phone links carry its access token, so phones share one sign-in. To give each phone its own, turn on Settings, then Your phone, then Each phone signs in on its own.";
    if (j.old_link) phonesNote.textContent += " This phone signs in with the shared access token.";
    if (!j.phones.length) {
      var none = document.createElement("div");
      none.className = "act-hint ph-none";
      none.textContent = "No phone has paired with a one-time link yet.";
      phonesList.appendChild(none);
      return;
    }
    j.phones.forEach(function (p) {
      var row = document.createElement("div");
      row.className = "ph-row" + (p.this ? " ph-this" : "");
      var head = document.createElement("div");
      head.className = "ph-head";
      if (phones.editing === p.id) {
        var input = document.createElement("input");
        input.type = "text";
        input.maxLength = 40;
        input.value = p.name;
        input.className = "ph-name-input";
        input.setAttribute("aria-label", "Phone name");
        head.appendChild(input);
        var save = function () {
          var name = input.value.trim();
          if (!name) { phonesError("Give it a name."); return; }
          phonesPost("/api/mobile/phones/" + encodeURIComponent(p.id) + "/rename", { name: name }).then(function (ok) {
            if (ok) { phones.editing = ""; phonesLoad(); }
          });
        };
        input.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); save(); } });
        row.appendChild(head);
        var acts = document.createElement("div");
        acts.className = "ph-acts";
        acts.appendChild(phonesBtn("Save", "primary", save));
        acts.appendChild(phonesBtn("Cancel", "", function () { phones.editing = ""; phonesRender(); }));
        row.appendChild(acts);
        phonesList.appendChild(row);
        setTimeout(function () { input.focus(); }, 0);
        return;
      }
      var name = document.createElement("span");
      name.className = "act-label";
      name.textContent = p.name + (p.this ? " (this phone)" : "");
      head.appendChild(name);
      var meta = document.createElement("span");
      meta.className = "act-hint";
      var seen = p.last_seen ? agoWord(p.last_seen * 1000) : "";
      meta.textContent = (p.this ? "in use now" : seen ? "last seen " + seen : "not seen yet") +
        (p.via === "old-link" ? " · moved from an old link" : "");
      head.appendChild(meta);
      row.appendChild(head);
      var acts2 = document.createElement("div");
      acts2.className = "ph-acts";
      if (phones.confirming === p.id) {
        var q = document.createElement("span");
        q.className = "act-hint ph-ask";
        q.textContent = p.this ? "Sign this phone out? You'll need a new link to come back." : "Sign " + p.name + " out?";
        acts2.appendChild(q);
        acts2.appendChild(phonesBtn("Sign out", "danger", function () {
          phonesPost("/api/mobile/phones/" + encodeURIComponent(p.id) + "/revoke").then(function (ok) {
            phones.confirming = "";
            if (ok && p.this) { location.reload(); return; }
            if (ok) phonesLoad();
          });
        }));
        acts2.appendChild(phonesBtn("Keep", "", function () { phones.confirming = ""; phonesRender(); }));
      } else {
        // A phone that may only answer may sign itself out, nothing more
        // (the gate refuses a rename; the revoke route takes only its own id).
        var ro = typeof flock !== "undefined" && flock.v1 && !v1MayAct();
        if (!ro) acts2.appendChild(phonesBtn("Rename", "", function () { phones.editing = p.id; phones.confirming = ""; phonesRender(); }));
        if (!ro || p.this) acts2.appendChild(phonesBtn("Sign out", "", function () { phones.confirming = p.id; phones.editing = ""; phonesRender(); }));
      }
      row.appendChild(acts2);
      phonesList.appendChild(row);
    });
  }
  function openPhonesSheet() {
    phones.editing = phones.confirming = "";
    phonesError("");
    if (!phones.data) phonesNote.textContent = "Loading…";
    openSheet(phonesSheet);
    phonesLoad();
  }
  document.getElementById("phones-done").addEventListener("click", function () { closeSheet(phonesSheet); });
  phonesSheet.addEventListener("click", function (ev) { if (ev.target === phonesSheet) closeSheet(phonesSheet); });
  // A phone still signed in with the shared access token (it came in on an
  // old /m?token= link, or a bookmark of one) gets a sign-in of its own the
  // first time it loads a server that takes phone sign-ins; the server
  // refuses (409) when there is nothing to move, which is every other load.
  function phonesAdopt() {
    fetch("/api/mobile/phones", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j || !j.pairing || !j.old_link) return;
        return fetch("/api/mobile/phones/adopt", { method: "POST", credentials: "same-origin" })
          .then(function (r) {
            if (r.ok) flashStatus("This phone now has its own sign-in. ⋯ → Paired phones lists it.");
          });
      })
      .catch(function () {});
  }
  phonesAdopt();

  // Keep the layout pinned to the *visual* viewport so the key bar floats just
  // above the soft keyboard (which shrinks visualViewport but not innerHeight).
  // The app must be sized to the area the keyboard actually leaves visible,
  // or the bottommost bar ends up buried behind the keyboard. A single
  // visualViewport reading is not trustworthy: values arrive mid-keyboard-
  // animation and stay stale if no further event fires. So (a) clamp to
  // window.innerHeight — authoritative when interactive-widget=resizes-content
  // is honored and the keyboard resizes the layout viewport — and (b) poll
  // until the height stops moving instead of trusting one event.
  // visualViewport.height is taken at its word. iOS Safari (a tab) once got a
  // fixed 60px allowance here for the compact address-bar strip it kept above
  // the keyboard (?debug=1, 2026-07-09: vvH 458 with ~400px visible). On the
  // owner's phone today that strip is gone and the same overlay read
  // "inner 650 · vvH 417 · applied 357": the allowance WAS the band between
  // the keys and the keyboard (2026-10-28). If a Safari layout brings the
  // strip back, the answer is a measured allowance, never a fixed one.
  var IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
            (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var STANDALONE = !!(navigator.standalone ||
      (window.matchMedia && matchMedia("(display-mode: standalone)").matches));
  function visibleHeight() {
    var vv = window.visualViewport;
    return vv ? Math.min(vv.height, window.innerHeight) : window.innerHeight;
  }
  function viewportTop() {
    var vv = window.visualViewport;
    return vv ? Math.max(0, vv.offsetTop) : 0;
  }
  var appliedH = 0, appliedTop = 0;
  // The tallest the viewport has been since the last turn of the phone: the
  // keyboard is up when the viewport has lost more than 150px to it (the
  // browser chrome coming and going is less). innerHeight can't be the
  // yardstick — under interactive-widget=resizes-content it shrinks too.
  var KB_UP_PX = 150;
  var tallestH = 0;
  function applyViewport() {
    var h = visibleHeight();
    var top = viewportTop();
    appliedH = h;
    appliedTop = top;
    if (h > tallestH) tallestH = h;
    var app = document.getElementById("app");
    app.style.height = h + "px";
    // #app.kb: the keyboard covers the home bar, so the key bar drops its
    // safe-area inset (mobile.css) — iOS keeps reporting it, which left a
    // band of panel between the keys and the keyboard.
    app.classList.toggle("kb", tallestH - h > KB_UP_PX);
    // Browsers that PAN the visual viewport toward the focused compose box
    // (iOS always; Android when interactive-widget=resizes-content is not
    // honored) slide the layout viewport partly out of view — offsetTop is
    // exactly how far, and without compensation the key bar sits that many
    // pixels under the keyboard. A single event-time reading is mid-animation
    // garbage, but the settle loop below re-applies until BOTH height and
    // offset stop moving, so a stale transform corrects itself within a tick.
    app.style.transform = top > 1 ? "translateY(" + top + "px)" : "";
    if (window.scrollY || window.scrollX) window.scrollTo(0, 0);
    fitSoon();
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", applyViewport);
    window.visualViewport.addEventListener("scroll", applyViewport);
  }
  window.addEventListener("resize", applyViewport);
  // Settle loop: catches keyboard-animation endpoints (and browser-chrome
  // show/hide) that never fire a viewport event. Cheap — reapplies only on
  // an actual change.
  setInterval(function () {
    if (Math.abs(visibleHeight() - appliedH) > 1 ||
        Math.abs(viewportTop() - appliedTop) > 1) applyViewport();
  }, 250);
  // The pan happens on focus/blur of a text field; the viewport events for it
  // can arrive before the keyboard finishes animating, so nudge a couple of
  // re-applies behind the settle loop's back. One definition, shared by the
  // compose box and the new-session sheet's fields — two copies of this is how
  // one of them keeps its 400ms and the other quietly loses it.
  function nudgeViewport() {
    setTimeout(applyViewport, 100);
    setTimeout(applyViewport, 400);
  }
  composeEl.addEventListener("focus", nudgeViewport);
  composeEl.addEventListener("blur", nudgeViewport);
  // #app.typing while the compose box has focus: the voice strip (its
  // "Tap to hear …" block included) leaves the screen to the terminal and
  // the keyboard (mobile.css), and the terminal refits around it.
  function setTyping(on) {
    document.getElementById("app").classList.toggle("typing", on);
    fitSoon();
  }
  composeEl.addEventListener("focus", function () { setTyping(true); });
  composeEl.addEventListener("blur", function () { setTyping(false); });
  window.addEventListener("orientationchange", function () {
    tallestH = 0;   // portrait and landscape have their own tallest
    setTimeout(applyViewport, 200);
  });

  // --- viewport debug overlay (?debug=1) -------------------------------------
  // iOS Safari can't be remote-inspected from the server box, so when the
  // keyboard geometry goes wrong the only way to see WHICH number is lying
  // (vv.height including Safari's bottom-bar strip is the usual suspect) is
  // to print the live values on the page and read them off a screenshot.
  var dbgEl = null;
  if (/[?&#]debug/.test(location.search + location.hash)) {
    dbgEl = document.createElement("div");
    dbgEl.id = "vv-debug";
    document.getElementById("app").appendChild(dbgEl);
    setInterval(updateDebug, 300);
  }
  function updateDebug() {
    if (!dbgEl) return;
    var vv = window.visualViewport;
    dbgEl.textContent =
      "inner " + window.innerHeight +
      " · vvH " + (vv ? Math.round(vv.height) : "n/a") +
      " · vvTop " + (vv ? Math.round(vv.offsetTop) : "n/a") +
      " · scale " + (vv ? vv.scale.toFixed(2) : "n/a") +
      " · scrollY " + Math.round(window.scrollY) +
      " · applied " + Math.round(appliedH) + "/" + Math.round(appliedTop) +
      " · " + (STANDALONE ? "app" : "tab") +
      (document.getElementById("app").classList.contains("kb") ? " · kb" : "");
  }

  // --- appearance sync -------------------------------------------------------
  // The look is chosen in the desktop's Settings → Appearance and persisted
  // server-side (ui.accent / ui.surface). The inline <head> script already
  // applied this browser's cached copy before first paint; here we fetch the
  // server value, reconcile, and restyle the live terminal + browser chrome.
  function applyAppearance(accent, surface) {
    accent = accent || "";
    surface = surface || "";
    try {
      if (accent) document.documentElement.setAttribute("data-accent", accent);
      else document.documentElement.removeAttribute("data-accent");
      if (surface) document.documentElement.setAttribute("data-surface", surface);
      else document.documentElement.removeAttribute("data-surface");
      if (accent) localStorage.setItem("cs_accent", accent);
      else localStorage.removeItem("cs_accent");
      if (surface) localStorage.setItem("cs_surface", surface);
      else localStorage.removeItem("cs_surface");
    } catch (e) {}
    if (term) term.options.theme = termTheme();
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", cssVar("--bg", "#0f1117"));
  }
  function syncAppearance() {
    fetch("/api/settings")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        var ui = (j && j.settings && j.settings.ui) || {};
        applyAppearance(
          typeof ui.accent === "string" ? ui.accent : "",
          typeof ui.surface === "string" ? ui.surface : "");
      })
      .catch(function () { /* offline — keep the cached look */ });
  }
  // Light or dark: the server's prefs.theme ("light" / "dark", set in
  // Settings → Appearance on any of your devices) wins and is cached as
  // cs_theme for the next first paint (mobile.html); unset ("") goes by
  // cs_theme_default, as the desktop opens: dark on a new phone (judge 3: it
  // opened light beside a dark desktop), the phone's own setting on one
  // MindFlock already used.
  function applyTheme(choice) {
    var byOs = false;
    try { byOs = !choice && localStorage.getItem("cs_theme_default") === "os"; } catch (e) {}
    var light = choice === "light" ||
      (byOs && !!window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches);
    if (light === isLight()) return;
    document.documentElement.classList.toggle("light", light);
    if (term) term.options.theme = termTheme();
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute("content", cssVar("--bg", light ? "#f4f5f8" : "#0f1117"));
  }
  // Reduce motion: the desktop's switch (prefs.reduce_motion) does here what
  // the system setting does. html.reduce-motion is set before first paint
  // from the cached copy (mobile.html) and here from the server; one rule in
  // mobile.css stills every animation and transition under it.
  var motionOs = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  var motionPref = false;
  try { motionPref = localStorage.getItem("mf_reduce_motion") === "true"; } catch (e) {}
  function applyReduceMotion(on) {
    motionPref = on === true;
    try { localStorage.setItem("mf_reduce_motion", motionPref ? "true" : "false"); } catch (e) {}
    document.documentElement.classList.toggle("reduce-motion", motionPref || !!(motionOs && motionOs.matches));
  }
  if (motionOs) {
    var onMotionOs = function () { applyReduceMotion(motionPref); };
    if (motionOs.addEventListener) motionOs.addEventListener("change", onMotionOs);
    else if (motionOs.addListener) motionOs.addListener(onMotionOs);
  }
  function syncTheme() {
    fetch("/api/prefs")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (j && typeof j.reduce_motion === "boolean") applyReduceMotion(j.reduce_motion);
        if (!j || typeof j.theme !== "string") return;   // an older server: keep this browser's
        var t = j.theme === "light" || j.theme === "dark" ? j.theme : "";
        try { if (t) localStorage.setItem("cs_theme", t); else localStorage.removeItem("cs_theme"); } catch (e) {}
        applyTheme(t);
      })
      .catch(function () { /* offline — keep the cached look */ });
  }
  // Back on the page (a tab switch, the PWA brought to the front): a theme
  // chosen on another device meanwhile is picked up.
  window.addEventListener("focus", syncTheme);
  window.addEventListener("pageshow", function (ev) { if (ev.persisted) syncTheme(); });
  // Restyle the chrome for the cached attributes now, then reconcile.
  var meta0 = document.querySelector('meta[name="theme-color"]');
  if (meta0) meta0.setAttribute("content", cssVar("--bg", "#0f1117"));
  syncAppearance();
  syncTheme();

  // =========================================================================
  // VOICE — talking to the selected session from the phone
  // =========================================================================
  // One state machine, `voice.state`:
  //   off        voice mode is off (strip hidden, mic reads "off")
  //   idle       on; nothing happening — "Your turn", tap to talk
  //   listening  the recognizer is up for a prompt. Radio rules: every
  //              phrase heard lands in the compose box and it keeps listening
  //              across pauses. A trailing "over" sends the box (with that
  //              phrase's words) and listening goes on — a listen the owner
  //              started (a tap, the wake word, the ask sheet's mic: L.cont)
  //              has no window at all and runs until "over and out", which
  //              sends what is in the box (nothing: nothing is sent) and
  //              stops. A trailing "disregard" empties the box and listens
  //              on. Push to talk stops it with the words kept (prefs.ptt
  //              "toggle": the second tap on the mic or the strip; "hold":
  //              letting go of the mic — both wait for the words still on
  //              their way, and never send; a hold is never continuous, and
  //              its "over" sends and ends it), Cancel stops and drops them,
  //              and a listen that is not continuous (a reply's question,
  //              hands-free) ends after VOICE_DICT_IDLE_MS without a word
  //              (kept, not sent). Only "over" and the Send button send;
  //              "submit" is a word (a dialog's answer aside). The first phrase said
  //              into an empty box goes to POST /api/voice/route, which says
  //              whether it is a prompt or a command ("switch to…", "session
  //              two", "next session", "new session…", "session three yes");
  //              what it asks back ("Which one?", "In which project?") rides
  //              with the next phrase (voicePendingTake); the local VOICE_CMD
  //              table answers when the server cannot.
  //              At the END of any phrase (and of every streamed run of
  //              words) a stop phrase ("stop recording"; "that's all" only
  //              as the whole phrase) stops listening with the box kept, and while the session is asking
  //              (voiceAsks) an answer ("yes", "no thanks", "option two")
  //              answers it — neither ever lands in the box
  //   sending    POST /send (or /answer) in flight
  //   working    the agent has the prompt; a 3 s poll of last_reply waits for
  //              its first sentence and speaks it ONCE as the "what it is
  //              doing" ack, then the reply event/poll takes over
  //   speaking   a line of the conversation is queued or being spoken
  //              (speakLine); recognition is stopped meanwhile so the phone
  //              does not hear itself; the flow that asked decides what comes
  //              next
  //   awaiting   the agent asked a question (has_question): listening for the
  //              answer, 12 s, one "Still there?" re-prompt, then idle
  //   dialog     a permission dialog was read out; listening for yes / no /
  //              always / a number — free text is NEVER typed into a dialog
  //
  // Voice is for the SELECTED session (`current`): picking another session
  // moves voice to it (POST /voice {on:true} there), "switch to <name>",
  // "session two" (the Sessions sheet's second row, as numbered there) and
  // "next session" do the same by voice. The flag of the session you left
  // stays on. An answer for ANOTHER session ("session three yes", "tell
  // parser no") answers it there without moving voice.
  //
  // Spoken replies (prefs.replies: "off" | "mine", the default | "all"):
  // "mine" asks for the Say: line PER PROMPT — POST /send carries say:true
  // only for a prompt that was dictated (voice.dictated), so a typed prompt
  // costs no Say tokens, and its reply (no Say line) is never read out
  // (voice.expectSay). "all" (Everything) reads every session's finished
  // turn (voiceTurnLine), voice on or off — the events socket stays open
  // for it — and every prompt the phone sends, typed too, asks for a Say
  // line. Prompts typed anywhere else ask for it through the server's
  // say-all marker (POST /api/voice/say-all {on}): switching TO Everything
  // turns it on, switching away turns it off; on load, a GET /api/voice
  // `say_all` that disagrees with the pref is set to the pref, once; a 403
  // (not the owner) is said once and the pref stays (voiceSayAll*). An
  // older page's boolean loads as "mine" (true) / "off" (false).
  //
  // One voice at a time: everything the phone says — replies, dialog
  // read-outs, another session's ask or turn, router lines — goes through
  // ONE queue (speakLine → voiceQueueStep), strictly in arrival order. A
  // line about another session than the one the phone is on starts with
  // that session's name; the phone's own session is spoken bare
  // (voiceLineText). The queue holds while the mic listens, and a listen
  // after a read-out starts once it has drained (voiceListenAfter).
  //
  // Phone rules this code exists for (research-notes.md, verified 2026-10-22):
  //   * iOS speaks NOTHING unless the first speechSynthesis.speak() ran
  //     synchronously inside a tap (click, not touchstart, no await before
  //     it) — voicePrime() is the first statement of every gesture handler,
  //     the hold-to-talk pointerdown / pointerup ones included (a touch
  //     activates on pointerup, so speech is unlocked by the release or the
  //     click that turned voice on).
  //     Chrome Android errors "not-allowed" before a tap: the same prime.
  //   * iOS has recognition only in a Safari TAB (WebKit 225298): a
  //     home-screen app or any other iOS browser has no SpeechRecognition at
  //     all → the Safari banner with this page's URL to carry over.
  //   * iOS speaks only through compact built-in voices, `onend` is
  //     unreliable and long utterances get cut (Google network voices stop at
  //     ~15 s): text is chunked by sentence, every chunk has a timeout
  //     fallback, and utterance objects stay referenced until they end (a
  //     GC'd utterance never fires onend).
  //   * Nothing runs while the page is hidden or the phone is locked (iOS
  //     suspends the page in seconds, the socket dies in ~30 s): hidden →
  //     stop everything; visible → re-request the wake lock, reconnect, and
  //     ask GET /voice for a say that arrived meanwhile.
  //   * An <audio> element finishing kills iOS recognition: every prompt is
  //     speechSynthesis, never <audio>.
  //   * navigator.audioSession.type = "playback" (Safari 17+) inside the first
  //     tap, so the silent switch does not mute the page.
  //   * navigator.vibrate(30) on Android marks "listening" (iOS ignores it).
  //
  // Adapters, reachable as window.mfVoice.stt / .tts, all with one surface:
  //   stt {name, available(), start({onInterim, onFinal, onError, onEnd,
  //        onLevel?, onSpeech?, onStatus?, onGuess?, until?}), stop(), active(), release()} —
  //        onFinal fires once per PHRASE (one start may deliver several),
  //        onFinal(text, spokeAt?): spokeAt = when the phrase began (ms, this
  //        page's clock; ServerSTT's first loud block — PhoneSTT has none);
  //        onInterim(text, tail?): tail = the end of text still settling;
  //        onStatus carries a caption that is not words ("Transcribing…").
  //        PhoneSTT over webkitSpeechRecognition (continuous), adding end()
  //        (stop gracefully: what was heard still arrives); ServerSTT
  //        records a clip (WAV, off the AudioContext) per phrase — its silence detector
  //        ends the clip — and POSTs it to /api/voice/transcribe, adding
  //        finish() (end the clip now: the tap) and pending() (on its way);
  //        on a server that streams it sends the phrase in chunks and
  //        onGuess(text) fires after each with the phrase so far (typed into
  //        the box as a guess; true when characters went in), onFinal once
  //        with the whole phrase at its end — a stop phrase the moment it
  //        settles
  //   tts {name, available(), prime(), speak(text) → Promise, cancel(),
  //        voices()} — PhoneTTS over speechSynthesis; ServerTTS POSTs
  //        /api/voice/speak and plays the audio through one AudioContext,
  //        falling back to PhoneTTS for any line the server cannot say
  // voiceApplyAdapters picks per GET /api/voice (on voice start and whenever
  // the page comes back): the server's when Settings say "server" AND the
  // server reports ready, else the phone's. The state machine never asks
  // which one is active; it only uses the surface above.
  // The events socket (WS /api/events) is open only while voice is on; the
  // page's 4 s /api/instances poll is the fallback so a dead socket never
  // loses a reply (voiceOnPoll).
  var voiceBtn = document.getElementById("voice-btn");
  var voiceStrip = document.getElementById("voice-strip");
  var voiceCaptionEl = document.getElementById("voice-caption");
  var voiceCancelBtn = document.getElementById("voice-cancel");
  var voiceHushBtn = document.getElementById("voice-hush");
  var voiceGearBtn = document.getElementById("voice-gear");
  var voiceLevelEl = document.getElementById("voice-level");
  var voiceLevelBar = document.getElementById("voice-level-bar");
  var voiceHearBtn = document.getElementById("voice-hear");
  var voiceErrEl = document.getElementById("voice-error");
  var voiceSheet = document.getElementById("voice-sheet");
  var voiceTutEl = document.getElementById("voice-tut");
  var voiceTutList = document.getElementById("voice-tut-list");
  var voiceOnToggle = document.getElementById("voice-on-toggle");
  var voiceSheetSession = document.getElementById("voice-sheet-session");
  var voiceHandsEl = document.getElementById("voice-handsfree");
  var voicePttEl = document.getElementById("voice-ptt");
  var voiceRepliesEl = document.getElementById("voice-replies");
  var voiceNodEl = document.getElementById("voice-confirm");
  var voiceSoundsEl = document.getElementById("voice-sounds");
  var voiceWakeEl = document.getElementById("voice-wake");
  var voiceWakeNote = document.getElementById("voice-wake-note");
  var voiceRateEl = document.getElementById("voice-rate");
  var voiceRateVal = document.getElementById("voice-rate-val");
  var voiceVoiceEl = document.getElementById("voice-voice");
  var voiceApproveLine = document.getElementById("voice-approve-line");
  var voiceDiagEl = document.getElementById("voice-diag");
  var voiceDoneBtn = document.getElementById("voice-done");
  var safariBanner = document.getElementById("voice-safari-banner");
  var safariUrlEl = document.getElementById("voice-safari-url");
  var safariCopyBtn = document.getElementById("voice-safari-copy");
  var safariCloseBtn = document.getElementById("voice-safari-close");
  var safariAltEl = document.getElementById("voice-safari-alt");

  var ANDROID = /Android/i.test(navigator.userAgent);
  var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  // Browsers whose Web Speech API has no service behind it: the constructor
  // is there (the same Blink), but start() fails "not-allowed" /
  // "service-not-allowed" whatever the microphone permission says —
  // DuckDuckGo and every other Android WebView browser, Firefox. (iOS
  // browsers other than Safari have no constructor at all: "unavailable",
  // the Safari banner.) The page used to call that a refused microphone.
  var VOICE_NO_SPEECH_SERVICE_RE = /DuckDuckGo|Firefox|FxiOS|; wv\)/;
  function voiceNoSpeechService() { return VOICE_NO_SPEECH_SERVICE_RE.test(navigator.userAgent || ""); }
  var VOICE_NO_SERVICE_TEXT = "This browser has no speech recognition service (DuckDuckGo, Firefox and in-app browsers don't). Use recognition on this computer — Settings → Voice → On the phone page — or open this page in Chrome.";
  var VOICE_MIC_DENIED_TEXT = "Microphone permission denied — allow the mic for this site.";
  var VOICE_INSECURE_TEXT = "The microphone needs an https page: open the phone page by its https link (Settings → Your phone), not an http:// address.";
  // What the phone recognizer's "not-allowed" means: the microphone — unless
  // the code says the service, or this browser is known to have none.
  function voiceSttDeniedText(code) {
    if (code === "service-not-allowed" || voiceNoSpeechService()) return VOICE_NO_SERVICE_TEXT;
    return VOICE_MIC_DENIED_TEXT;
  }
  var VOICE_STORE = "cs_voice";          // localStorage: session, on, rate, voiceName, handsFree, ptt, replies, wake, nods, sounds
  var VOICE_TUT_STORE = "cs_voice_tutorial";   // localStorage: "1" once How to talk's Got it was tapped
  var VOICE_LINE_MAX_AGE_MS = 60000;     // a queued line this old when its turn comes is dropped, not said late
  var VOICE_NOD_MAX_AGE_MS = 5000;   // ...and a spoken confirmation ("Sent.") this old
  var VOICE_NOD_MUTE_MS = 150;       // the recorder stays deaf this long after a confirmation ends
  var VOICE_NOD_ECHO_MS = 4000;      // a phrase this soon after one that is just its words is its echo
  var VOICE_MID_WORDS_MS = 1500;         // continuous listening: words this recent mean mid-sentence...
  var VOICE_MID_QUIET_MS = 250;          // ...until the voice has been quiet this long — then a line may play
  var VOICE_HOLD_POLL_MS = 50;           // a line's sound held for the owner's pause (voiceSpeakWhenQuiet): asked this often...
  var VOICE_HOLD_MAX_MS = 10000;         // ...for at most this long per sentence...
  var VOICE_HOLD_REPLY_MS = 3000;        // ...and this long in all per line (a reply): a noisy room never holds it longer
  var VOICE_MID_QUIET_PHONE_MS = 800;    // ...the phone's recognizer: this long since its last word (it has no level)
  // The spoken confirmations (prefs.confirm): what was done, said short. A
  // stop phrase has none — the falling chime is its answer (the owner heard
  // "Stopped." as the phone saying stop back, every time; 2026-10-28).
  var VOICE_NOD_LINES = ["Sent.", "Sent. Over and out.", "Over and out.", "Cleared."];
  var VOICE_DICT_IDLE_MS = 120000;       // listening ends after this long without a word (the words stay)
  var VOICE_RAPID_RESTART_MAX = 8;       // recognizers that die within a second of starting, in a row
  var VOICE_OVER_WAIT_MS = 1500;         // push to talk: how long the last phrase may take to arrive
  var VOICE_ROUTE_TIMEOUT_MS = 2000;     // POST /api/voice/route; past it the local table decides
  var VOICE_TAP_MS = 15000;              // listening window after a deliberate tap
  var VOICE_ANSWER_MS = 12000;           // ...after the agent asked a question
  var VOICE_HANDSFREE_MS = 8000;         // ...after a plain reply, hands-free only
  var VOICE_DIALOG_MS = 12000;           // ...after a dialog was read out
  var VOICE_ACK_POLL_MS = 3000;          // last_reply poll while working
  var VOICE_ACK_MAX_MS = 10 * 60 * 1000; // give up on the ack after this long
  var VOICE_WORD_MS = 400;               // onend fallback: per word...
  var VOICE_CHUNK_GRACE_MS = 1500;       // ...plus this per chunk
  var VOICE_REC_WAIT_MS = 50;            // the phone's recognizer waiting for a line said over the listen: checked this often
  var VOICE_BARGE_MUTE_MS = 150;         // barge-in: the mic opens this long after the speaker is cut (its tail is not heard)
  var VOICE_QUIET_CAPTION_MS = 1500;     // "Quiet." stays on the strip this long
  var VOICE_MISSED_CAPTION_MS = 3000;    // "Recognition didn't finish — say it again" this long

  // --- PhoneSTT: SpeechRecognition / webkitSpeechRecognition ----------------
  // The state machine restarts it while its listening window is open; the
  // adapter never restarts itself. stop() detaches the handlers first, so a
  // stop never reports an end; end() (push to talk letting go) is the
  // graceful one: the recognizer delivers what it still has, then onEnd.
  function PhoneSTT() {
    var rec = null;
    function available() { return !!SpeechRec; }
    function start(h) {
      stop();
      if (!SpeechRec) { if (h.onError) h.onError("unavailable"); return false; }
      // A plain-http page: the recognizer would fail "not-allowed" whatever
      // the permission says — the same words as a refused microphone.
      if (window.isSecureContext === false) { if (h.onError) h.onError("insecure"); return false; }
      var r;
      try { r = new SpeechRec(); } catch (e) { if (h.onError) h.onError("unavailable"); return false; }
      // continuous: Chrome keeps one session up across pauses and delivers
      // a final per phrase (no restart, no Android beep per phrase); iOS
      // ignores it and ends after each phrase — the state machine restarts.
      r.continuous = true;
      r.interimResults = true;
      r.maxAlternatives = 1;
      r.lang = navigator.language || "en-US";
      var interim = "";
      r.onresult = function (ev) {
        var finals = "";
        interim = "";
        for (var i = ev.resultIndex; i < ev.results.length; i++) {
          var res = ev.results[i];
          var txt = (res[0] && res[0].transcript) || "";
          if (res.isFinal) finals += txt; else interim += txt;
        }
        if (finals.trim()) {
          if (h.onFinal) h.onFinal(finals.trim());   // one phrase; the recognizer stays up
        } else if (h.onInterim) {
          h.onInterim(interim.trim());
        }
      };
      r.onerror = function (ev) {
        if (h.onError) h.onError((ev && ev.error) || "error");
      };
      r.onend = function () {
        if (rec === r) rec = null;
        // iOS: a final can stall and never arrive — the last interim reading
        // is what was said, and better than losing the words.
        var tail = interim.trim();
        interim = "";
        if (tail && h.onFinal) h.onFinal(tail);
        if (h.onEnd) h.onEnd();
      };
      rec = r;
      try { r.start(); } catch (e) {
        rec = null;
        if (h.onError) h.onError("start-failed");
        return false;
      }
      return true;
    }
    function stop() {
      var r = rec;
      rec = null;
      if (!r) return;
      r.onresult = r.onerror = r.onend = null;
      try { if (r.abort) r.abort(); else r.stop(); } catch (e) {}
    }
    function end() {
      var r = rec;
      if (!r) return false;
      try { r.stop(); } catch (e) { stop(); return false; }
      return true;
    }
    function active() { return !!rec; }
    return { name: "phone", available: available, start: start, stop: stop, end: end, active: active, release: stop };
  }

  // The text as the phone's own voice should read it: /spoken-text.js
  // (window.MindFlockSpokenText, the twin of lib/spokenText.ts) with the
  // owner's pronunciations (GET /api/voice `pronounce`). Server audio is
  // shaped by the server; a missing script leaves the text as written.
  function voiceShapeSpoken(text) {
    var S = window.MindFlockSpokenText;
    if (!S || typeof S.shape !== "function") return String(text || "");
    try { return S.shape(text, (voice.cfg && voice.cfg.pronounce) || []) || ""; } catch (e) { return String(text || ""); }
  }
  // --- PhoneTTS: speechSynthesis --------------------------------------------
  function PhoneTTS() {
    var synth = window.speechSynthesis || null;
    var keep = [];     // utterances alive until they end (a GC'd one never fires onend)
    var gen = 0;       // cancel() bumps it: an older speak()'s chain stops
    var sounding = null;   // the utterance being said (audible()): from speak() to its end
    function available() { return !!(synth && window.SpeechSynthesisUtterance); }
    function unkeep(u) { var i = keep.indexOf(u); if (i >= 0) keep.splice(i, 1); }
    // SYNCHRONOUS, from inside the tap handler, before any await: the page's
    // first speak() unlocks speech on iOS (and Chrome Android) only when it
    // runs in the gesture. An empty utterance is enough and says nothing.
    function prime() {
      if (!available()) return;
      try {
        var u = new SpeechSynthesisUtterance("");
        u.volume = 0;
        u.onend = u.onerror = function () { unkeep(u); };
        keep.push(u);
        synth.speak(u);
      } catch (e) {}
    }
    function voices() {
      try { return (synth && synth.getVoices()) || []; } catch (e) { return []; }
    }
    function pick() {
      var want = voice.prefs.voiceName;
      if (!want) return null;
      var vs = voices();
      for (var i = 0; i < vs.length; i++) if (vs[i].name === want) return vs[i];
      return null;
    }
    // Sentence-chunked; each chunk resolves on onend OR a timeout of
    // ~400 ms/word + 1.5 s, because onend is unreliable on phones.
    function speak(text) {
      return new Promise(function (resolve) {
        // Shaped for the voice only here (spoken-text.js; a caption shows
        // the text as written); without the script the text goes as is.
        var parts = sentenceChunks(voiceShapeSpoken(text));
        if (!available() || !parts.length) { resolve(); return; }
        var g = gen, i = 0;
        // Each sentence waits for the owner's pause when they are talking
        // over the listen it is said over (voiceSpeakWhenQuiet).
        function next() {
          if (g !== gen || i >= parts.length) { resolve(); return; }
          voiceSpeakWhenQuiet(function () { return g === gen; }, function (go) { if (go) say(); else resolve(); });
        }
        function say() {
          var part = parts[i++];
          var u = new SpeechSynthesisUtterance(part);
          var v = pick();
          if (v) u.voice = v; else u.lang = navigator.language || "en-US";
          var rate = voice.prefs.rate || 1;
          u.rate = rate;
          var done = false, timer = null;
          function finish() {
            if (done) return;
            done = true;
            clearTimeout(timer);
            unkeep(u);
            if (sounding === u) { sounding = null; voiceClipEnded(); }
            next();
          }
          u.onend = finish;
          u.onerror = finish;
          var words = part.split(/\s+/).length;
          timer = setTimeout(finish, (words * VOICE_WORD_MS + VOICE_CHUNK_GRACE_MS) / rate);
          keep.push(u);
          sounding = u;
          try { synth.speak(u); } catch (e) { finish(); }
        }
        next();
      });
    }
    function cancel() {
      gen++;
      sounding = null;
      if (synth) { try { synth.cancel(); } catch (e) {} }
    }
    function audible() { return !!sounding; }
    return { name: "phone", available: available, prime: prime, speak: speak, cancel: cancel, voices: voices, audible: audible };
  }

  // --- ServerSTT: WAV recorder → POST /api/voice/transcribe ------------------
  // The phone records ONE clip and the server recognises it (Settings →
  // Voice, recognition "server"; GET /api/voice says when the server is
  // ready). This is the recognizer an iOS home-screen app has — Web Speech
  // exists only in a Safari tab — and the one that keeps the audio off
  // Google's and Apple's servers. The clip is 16-bit PCM mono WAV at 16 kHz,
  // whatever the browser: the server's built-in recognizers (Windows'
  // System.Speech, macOS' Speech framework) need plain PCM, and faster-whisper
  // and OpenAI take WAV too. The browser's own recorder cannot make it
  // (webm/opus on Chrome, mp4/AAC on Safari), so the samples come straight off the shared
  // AudioContext (voiceAudioCtx, made inside the tap): the mic stream → the
  // capture worklet (mobile-capture-worklet.js: 16 kHz blocks, downsampled on
  // the audio thread, so a busy page never loses them; capFor) — or, without
  // AudioWorklet, ScriptProcessorNode(4096, 1, 1) — → a muted GainNode → the
  // destination (Chrome does not run a node that reaches nothing). Each block's
  // channel 0 is copied into a list; finish() joins them, resamples to
  // VOICE_WAV_RATE (voiceResampleClip: the browser's own anti-aliased
  // resampler, else voiceResample's low-pass decimator) and encodes
  // (voiceWavEncode) — the same clip as the desktop app's lib/wavRecorder.ts. The mic stream is
  // asked for once and kept warm across turns — VOICE_KEEP_STREAM_MS after
  // the last phrase (longer while a reply is on its way, VOICE_KEEP_HIDDEN_MS
  // once the page hides; keep()) — its tracks stopped then and when voice
  // goes off (release()). There are no interim words: onStatus says
  // "Hearing you…" while the detector hears speech, else "Listening… <n> s"
  // (the machine adds the radio hint); onLevel feeds the mic's ring and the
  // strip's meter (voiceLevelOf: floor-relative, 0..1) from the RMS of the
  // same blocks, and onSpeech fires on a phrase's first loud block.
  // The clip is one phrase: it ends on VOICE_SILENCE_MS of quiet after speech
  // was heard, on a tap (finish()), or at the cap (VOICE_CLIP_MAX_MS, or the listening window if
  // that is shorter); stop() discards it and never reports, like PhoneSTT's.
  // While the clip is on its way (pending()) the state machine's window
  // waits instead of expiring. Errors reach onError with PhoneSTT's codes
  // plus "server" (detail = the line to show; a 409 is the one-line hint to
  // turn recognition on) and "nothing-recorded".
  //
  // Streaming (GET /api/voice → server_ready.stt_stream: the local whisper
  // backend): the words appear WHILE the phrase is spoken. start() opens a
  // stream (POST /api/voice/stream {lang} → {id}) at once, alongside
  // getUserMedia; nothing is sent before the first loud block (only the
  // last VOICE_LEAD_MS before it is kept, the word's soft start); the first
  // chunk goes once VOICE_FIRST_CHUNK_MS of speech is in (the lead-in rides
  // along), and from then, whenever the previous request has returned and
  // voiceChunkMinMs(the last pass's `ms`) of new audio is in, the samples
  // since the last cut go out as one more 16 kHz WAV (POST …/chunk →
  // {committed, partial, ms}) — one request at a time, so a slow server
  // gets fewer, longer chunks instead of a queue. After every answer the
  // phrase so far — its committed words, then `partial`, the unstable tail —
  // goes to onGuess (the state machine types it into the box as a guess and
  // corrects it with the next answer) and to the caption (onInterim, the
  // tail greyed). The phrase reaches onFinal ONCE, whole, at its end — so
  // "over" / "over and out" / "disregard", a command, a dialog's answer are all
  // decided on the final words — except a stop phrase, handed over the
  // moment its words settle. The phrase ends as a clip does (silence, the
  // tap, the cap): the unsent audio, then POST …/end → {committed} → onFinal
  // of all of it, and the state machine's restart opens the next phrase's
  // stream. stop() DELETEs the stream. A 409 on the open (the server does
  // not stream after all: clip per phrase until GET /api/voice says
  // otherwise) or any failed chunk turns the phrase into a clip: the words
  // so far stay, the audio not yet answered is transcribed in one piece.
  // This page's own id for POST /api/voice/stream {client}: random once per
  // page load, so the server's per-client stream cap (CLIENT_STREAMS) counts
  // THIS page — two tabs of one browser (one address, one user agent) never
  // evict each other's streams.
  var VOICE_CLIENT_ID = (function () {
    try { if (window.crypto && crypto.randomUUID) return "m-" + crypto.randomUUID(); } catch (e) {}
    return "m-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12);
  })();
  var VOICE_WAV_RATE = 16000;            // the rate of the uploaded clip
  // The capture (ServerSTT capFor): the warm stream → an AudioWorklet that
  // downsamples to VOICE_WAV_RATE on the audio thread and posts fixed blocks
  // (mobile-capture-worklet.js) — a busy main thread delays them, never drops
  // them. ScriptProcessor is the fallback (no AudioWorklet: iOS Safari before
  // 14.5; the module failed to load; localStorage cs_voice_worklet = "0").
  var VOICE_CAP_URL = "/mobile-capture-worklet.js";
  var VOICE_CAP_BLOCK = 680;             // the worklet's block: 42.5 ms at 16 kHz (the standby's; VOICE_WAKE_BLOCK at 48 kHz)...
  var VOICE_CAP_REC_PER = 2;             // ...the recorder takes two at a time: 85 ms, its ScriptProcessor(4096)'s at 48 kHz
  var VOICE_CAP_LOAD_MS = 1500;          // a start waits this long at most for the worklet's module; then ScriptProcessor
  var VOICE_CAP_IDLE_MS = 1000;          // nothing tapping the capture this long: the worklet stops posting
  var VOICE_SILENCE_MS = 1100;           // quiet after speech that ends the clip (a streamed phrase: the server's verdict, voiceTurnHoldMs)
  var VOICE_TURN_MIN_MS = 300;           // the server's end-of-turn hold (a chunk's turn.hold_ms) is never shorter than this...
  var VOICE_TURN_MAX_MS = 3000;          // ...nor longer
  var VOICE_CONTROL_TAIL_MS = 250;      // ...or this, after a streamed guess that ends in a control phrase (voiceGuessControl)
  var VOICE_CONTROL_END_MS = 1500;       // "over": the MOST /end's accurate final is waited for; then the fast words go (voiceEndBudgetMs)
  var VOICE_CONTROL_END_MIN_MS = 300;    // ...and the least (a plain /end flush, no accurate pass)
  var VOICE_END_SAMPLES = 7;             // /end's round trip is the median of the last this many finals that CAME (voiceEndTypicalMs; a timeout is no sample)
  var VOICE_FAST_TRUST_MIN = 3;          // "over" sends the settled fast words without the final's wait (voiceFastStands) after at least this many finals...
  var VOICE_FAST_TRUST_WINDOW = 12;      // ...of the last this many...
  var VOICE_FAST_TRUST_MAX_CHANGED = 1 / 3;   // ...at most this share of which changed a word
  var VOICE_STT_WARM_EVERY_MS = 60000;  // at most one recognition warm-up this often (voiceSttWarm)
  var VOICE_SETTLED_HOLD_MS = 600;       // a sentence's end once its words all settled (voiceTurnHoldMs), with words in the box already
  var VOICE_CLIP_MAX_MS = 12000;         // the hard cap on one clip
  var VOICE_FIRST_CHUNK_MS = 150;        // a stream's first chunk: this much speech (the lead-in rides along)
  var VOICE_STREAM_CHUNK_MS = 300;       // later chunks' least new audio while no pass has said its time; the first chunk is padded to it
  var VOICE_CHUNK_MIN_MS = 150;          // voiceChunkMinMs: the least new audio once the server reports `ms`...
  var VOICE_CHUNK_MAX_MS = 600;          // ...and the most it waits for
  var VOICE_STREAM_MAX_MS = 30000;       // a streamed phrase's cap (its words arrive as it goes)
  var VOICE_LEVEL_MS = 100;              // the caption clock's period
  var VOICE_RMS_SPEECH = 0.02;           // RMS (0..1) above which the clip has speech
  var VOICE_KEEP_STREAM_MS = 90000;      // the microphone stays warm this long after its last phrase (keep())
  var VOICE_KEEP_HIDDEN_MS = 15000;      // ...but only this long once the page is hidden
  var VOICE_LEAD_MS = 300;               // a stream's audio kept from before the first loud block (the soft start of the word)
  var VOICE_BARGE_LEARN_MS = 300;       // barge-in (recBarge): the line's own level is learnt this long first...
  var VOICE_BARGE_RMS = 0.04;            // ...a voice over it must be above this RMS...
  var VOICE_BARGE_X = 3;                 // ...and this many times the line's level...
  var VOICE_BARGE_BLOCKS = 3;            // ...for this many blocks running (~250 ms)
  // Barge-in by voice is opt-in while the phone's own speaker bleed is
  // unmeasured on real phones (a loud speaker could cut its own line):
  // localStorage cs_voice_barge = "1".
  function voiceBargeOn() {
    try { var f = localStorage.getItem("cs_voice_barge"); return !!f && f !== "0" && f !== "false"; } catch (e) { return false; }
  }
  // The capture worklet is on unless localStorage cs_voice_worklet says "0"
  // / "false" (the way back to ScriptProcessor on a phone where it misbehaves).
  function voiceWorkletOn() {
    try { var f = localStorage.getItem("cs_voice_worklet"); return !(f === "0" || f === "false"); } catch (e) { return true; }
  }
  // Pure: the quiet that ends a streamed phrase, from the latest chunk's
  // end-of-turn verdict (turn {hold_ms, reason}: 350 ms after a radio word
  // or a lone command, 900 after a sentence, 1500 after "and…"); none (an
  // older server, no chunk back yet): VOICE_SILENCE_MS. Held to
  // [VOICE_TURN_MIN_MS, VOICE_TURN_MAX_MS], and never SHORTER than
  // VOICE_SILENCE_MS when the verdict did not hear the latest speech
  // (fresh false: loud audio came in after the chunk it answered was cut)
  // or is a whole-phrase "command" with words already in the box (boxEmpty
  // false: the server cannot see the box — "repeat" there is dictation).
  // A sentence or question whose words all SETTLED (settled: no unstable
  // tail — two passes agreed on every word — the verdict fresh) ends after
  // VOICE_SETTLED_HOLD_MS once the box holds words (the first phrase into an
  // empty box is routed alone: it keeps the verdict's own).
  function voiceTurnHoldMs(turn, fresh, boxEmpty, settled) {
    var ms = turn && typeof turn === "object" ? Number(turn.hold_ms) : NaN;
    if (!(ms > 0) || !isFinite(ms)) return VOICE_SILENCE_MS;
    ms = Math.min(VOICE_TURN_MAX_MS, Math.max(VOICE_TURN_MIN_MS, Math.round(ms)));
    if (settled && fresh && !boxEmpty && (turn.reason === "sentence" || turn.reason === "question")) ms = Math.min(ms, VOICE_SETTLED_HOLD_MS);
    if (!fresh || (turn.reason === "command" && !boxEmpty)) ms = Math.max(ms, VOICE_SILENCE_MS);
    return ms;
  }
  var VOICE_CARRY_MAX_MS = 10000;        // the next phrase records from the moment one ends (carryFrom); untaken this long, it goes
  var VOICE_MIC_PAUSE_REASK_MS = 5000;   // a start finds the mic muted longer than this (or since before we knew): asked for anew (getStream)
  var VOICE_MIC_PAUSED_TEXT = "Mic paused — another app or a call has it. Listening resumes when it's back.";
  var VOICE_STREAM_DELETE_WAIT_MS = 400; // a stream's open waits this long at most for the DELETEs on their way (deletesSettled)
  var VOICE_STREAM_FULL_RETRY_MS = 300;  // the server's stream cap answered 409: the open is asked again this far apart...
  var VOICE_STREAM_FULL_MAX_MS = 1500;   // ...for this long; still full, the phrase goes as a clip (the next one streams)
  var VOICE_HEARING_MS = 400;            // "Hearing you…" holds this long after the last loud block
  var VOICE_RING_ATTACK_MS = 80;         // the mic's ring: the level's time constant going UP (up with the first syllable)...
  var VOICE_RING_RELEASE_MS = 300;       // ...and coming down (no flicker between words)
  var VOICE_UPLOAD_TIMEOUT_MS = 45000;   // the transcribe request's own cap
  var VOICE_RESAMPLE_TIMEOUT_MS = 5000;  // OfflineAudioContext's render; past it, voiceResample
  var VOICE_SINC_HALF = 16;              // voiceResample's kernel half-width, in output samples
  var VOICE_SINC_CUTOFF = 0.45;          // ...its cutoff, as a fraction of the output rate (0.5 = Nyquist)
  var VOICE_SINC_STEPS = 64;             // ...its table: entries per input sample
  // The clip at VOICE_WAV_RATE, resolved: the browser's own resampler
  // (OfflineAudioContext(1, n * 16000 / rate, 16000) playing the clip — a
  // proper anti-aliased one), else voiceResample (no OfflineAudioContext, a
  // rate it refuses, a render that fails or never ends). voice.rec.resampler
  // names the one that ran (Diagnostics).
  function voiceResampleClip(samples, from) {
    var to = VOICE_WAV_RATE;
    if (!from || from === to) {
      voice.rec.resampler = voice.rec.cap === "worklet" ? "the capture worklet (16 kHz as it records)" : "none (the microphone runs at 16 kHz)";
      return Promise.resolve(samples);
    }
    var OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    return new Promise(function (resolve) {
      var done = false;
      var timer = setTimeout(function () { settle(null, "the browser's render timed out"); }, VOICE_RESAMPLE_TIMEOUT_MS);
      function settle(out, why) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (out) { voice.rec.resampler = "OfflineAudioContext (the browser's)"; resolve(out); return; }
        voice.rec.resampler = "low-pass decimator (" + why + ")";
        resolve(voiceResample(samples, from, to));
      }
      function rendered(b) {
        try { settle(b.getChannelData(0)); } catch (e) { settle(null, "the browser's render failed"); }
      }
      if (!OAC) { settle(null, "no OfflineAudioContext"); return; }
      try {
        var octx = new OAC(1, Math.ceil((samples.length * to) / from), to);
        var buf = octx.createBuffer(1, samples.length, from);
        buf.getChannelData(0).set(samples);
        var src = octx.createBufferSource();
        src.buffer = buf;
        src.connect(octx.destination);
        src.start(0);
        // Older WebKit has only the event; the rest return a promise too.
        octx.oncomplete = function (ev) { rendered(ev.renderedBuffer); };
        var p = octx.startRendering();
        if (p && p.then) p.then(rendered, function () { settle(null, "the browser's render failed"); });
      } catch (e) {
        settle(null, "the browser refused " + from + " → " + to + " Hz");
      }
    });
  }
  // From `from` Hz to `to` Hz (mono), the fallback: down (the usual 48 or
  // 44.1 kHz mic → 16 kHz), a low-pass decimator — every output sample is
  // the windowed-sinc (Blackman) weighted average of the input samples
  // around it, cut off at VOICE_SINC_CUTOFF of the output rate, so what the
  // 16 kHz clip cannot hold is filtered out instead of folding back into
  // the speech band as noise (picking or interpolating samples aliases it,
  // and a plain average of the span barely dents it). Up (an 8 kHz
  // headset), linear interpolation: nothing above the new Nyquist to fold.
  // The input itself when the rates match.
  function voiceResample(samples, from, to) {
    if (!from || !to || from === to || !samples.length) return samples;
    var n = samples.length;
    var out = new Float32Array(Math.floor((n * to) / from));
    var step = from / to, i;
    if (step < 1) {
      for (i = 0; i < out.length; i++) {
        var pos = i * step, i0 = Math.floor(pos), i1 = i0 + 1 < n ? i0 + 1 : n - 1;
        out[i] = samples[i0] + (samples[i1] - samples[i0]) * (pos - i0);
      }
      return out;
    }
    // The kernel, tabled VOICE_SINC_STEPS per input sample over
    // [-half, half]: fc in cycles per input sample.
    var fc = VOICE_SINC_CUTOFF / step, half = VOICE_SINC_HALF * step;
    var size = Math.ceil(2 * half * VOICE_SINC_STEPS) + 1, kern = new Float32Array(size);
    for (i = 0; i < size; i++) {
      var x = i / VOICE_SINC_STEPS - half, u = i / (size - 1);
      var sinc = x === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * x) / (Math.PI * x);
      kern[i] = sinc * (0.42 - 0.5 * Math.cos(2 * Math.PI * u) + 0.08 * Math.cos(4 * Math.PI * u));
    }
    for (i = 0; i < out.length; i++) {
      var c = i * step, lo = Math.max(0, Math.ceil(c - half)), hi = Math.min(n - 1, Math.floor(c + half));
      var acc = 0, wsum = 0;
      for (var k = lo; k <= hi; k++) {
        var w = kern[Math.round((k - c + half) * VOICE_SINC_STEPS)];
        acc += samples[k] * w;
        wsum += w;
      }
      // Normalised by the weights it used: a level is kept, at the edges too.
      out[i] = wsum ? acc / wsum : 0;
    }
    return out;
  }
  // 16-bit PCM mono WAV: the 44-byte RIFF header, little-endian, then the
  // samples clamped to [-1, 1]. An ArrayBuffer (the caller makes the Blob).
  function voiceWavEncode(samples, rate) {
    var size = samples.length * 2;
    var buf = new ArrayBuffer(44 + size), v = new DataView(buf);
    function ascii(at, s) { for (var i = 0; i < s.length; i++) v.setUint8(at + i, s.charCodeAt(i)); }
    ascii(0, "RIFF");
    v.setUint32(4, 36 + size, true);
    ascii(8, "WAVE");
    ascii(12, "fmt ");
    v.setUint32(16, 16, true);         // fmt chunk size
    v.setUint16(20, 1, true);          // PCM
    v.setUint16(22, 1, true);          // mono
    v.setUint32(24, rate, true);
    v.setUint32(28, rate * 2, true);   // byte rate = rate * block align
    v.setUint16(32, 2, true);          // block align = channels * 2 bytes
    v.setUint16(34, 16, true);         // bits per sample
    ascii(36, "data");
    v.setUint32(40, size, true);
    for (var i = 0, at = 44; i < samples.length; i++, at += 2) {
      var s = samples[i];
      var c = s > 1 ? 1 : s < -1 ? -1 : s === s ? s : 0;
      v.setInt16(at, c < 0 ? Math.round(c * 32768) : Math.round(c * 32767), true);
    }
    return buf;
  }
  // The keys that turn `before` (typed) into `after`: `erase` — the tail of
  // `before` past the start they share — then `type`, the tail of `after`.
  // By code point, so "café" or an emoji is one. "fix the bu" → "fix the
  // bag": erase "u", type "ag" (the desktop's retype, lib/voiceDesktop.ts).
  function voiceRetype(before, after) {
    var x = Array.from(String(before || "")), y = Array.from(String(after || ""));
    var i = 0;
    while (i < x.length && i < y.length && x[i] === y[i]) i++;
    return { erase: x.slice(i).join(""), type: y.slice(i).join("") };
  }
  // A box's `value` whose end, `typed`, is the guess at the phrase under
  // way, with that guess corrected to `words` → {value, typed, erase, type}:
  // only the differing tail changes, the words before the guess never.
  // `typed` comes back as the new guess as it now ends the value — with the
  // space that joins it to the words before (a phrase's end adds none: the
  // box joins phrases with one space, as voiceAppend does). A value that no
  // longer ends with the guess (edited by hand) keeps all it has; the guess
  // goes after it.
  function voiceGuessPut(value, typed, words) {
    value = String(value || "");
    typed = String(typed || "");
    if (value.slice(value.length - typed.length) !== typed) typed = "";
    var base = value.slice(0, value.length - typed.length);
    words = String(words || "").trim();
    var want = words ? (base && !/\s$/.test(base) ? " " : "") + words : "";
    var fix = voiceRetype(typed, want);
    return { value: value.slice(0, value.length - fix.erase.length) + fix.type, typed: want,
             erase: fix.erase, type: fix.type };
  }
  // The least new audio (ms) for a stream's next chunk: about as long as the
  // last pass took (`passMs`, the server's `ms`) × 0.8, held to
  // VOICE_CHUNK_MIN_MS..VOICE_CHUNK_MAX_MS — a fast server is fed small
  // chunks often, a slow one no slivers; VOICE_STREAM_CHUNK_MS while no pass
  // has said (the desktop's chunkMinS).
  function voiceChunkMinMs(passMs) {
    var ms = Number(passMs);
    if (!(ms > 0)) return VOICE_STREAM_CHUNK_MS;
    return Math.min(VOICE_CHUNK_MAX_MS, Math.max(VOICE_CHUNK_MIN_MS, ms * 0.8));
  }
  // How long "over" waits for /end's accurate final before the fast words
  // go (controlFire): the MOST, VOICE_CONTROL_END_MS, while nothing is
  // known of this server; once /end has been timed here (endMs: the round
  // trip's running mean, voice.rec.endMs — seeded by the server's advisory
  // `final_ms` when GET /api/voice carries one) 1.5× that plus 100 ms,
  // held to VOICE_CONTROL_END_MIN_MS..VOICE_CONTROL_END_MS — the desktop
  // app's rule, so both surfaces feel the same. Pure.
  function voiceEndBudgetMs(endMs) {
    var ms = Number(endMs) || 0;
    if (!(ms > 0)) return VOICE_CONTROL_END_MS;
    return Math.min(VOICE_CONTROL_END_MS, Math.max(VOICE_CONTROL_END_MIN_MS, Math.round(ms * 1.5 + 100)));
  }
  // /end's typical round trip here: the median of `samples` (the last
  // VOICE_END_SAMPLES finals that came — one slow /end moves it not at all,
  // where a 50/50 running mean moved the next budget by half its excess);
  // `seed` (the server's advisory) while there are none; 0: unknown. Pure.
  function voiceEndTypicalMs(samples, seed) {
    var a = (samples || []).filter(function (x) { return x >= 0 && x <= 60000; }).sort(function (x, y) { return x - y; });
    var n = a.length;
    if (!n) return Number(seed) > 0 ? Number(seed) : 0;
    return Math.round(n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2);
  }
  // `list` with `v` on the end, the oldest dropped past `max`. Pure.
  function voiceKeepLast(list, v, max) {
    var a = (list || []).concat([v]);
    return a.length > max ? a.slice(a.length - max) : a;
  }
  // The finals lately seldom changed the fast words (`changes`: one boolean
  // per final that came, true when it heard other words): at least
  // VOICE_FAST_TRUST_MIN, at most VOICE_FAST_TRUST_MAX_CHANGED of them
  // changed — then a phrase whose fast words all settled sends without
  // waiting for its final (controlFire). Pure.
  function voiceFastStands(changes) {
    var a = changes || [], n = a.length;
    if (n < VOICE_FAST_TRUST_MIN) return false;
    return a.filter(Boolean).length / n <= VOICE_FAST_TRUST_MAX_CHANGED;
  }
  // The words a final is compared on: case, punctuation and spacing aside
  // (the server's `same`). Pure.
  function voicePlainWords(t) {
    return String(t || "").toLowerCase().replace(/[^a-z0-9' ]+/g, " ").replace(/\s+/g, " ").trim();
  }
  // A 409 on POST /api/voice/stream that is the server's stream CAP ("4 voice
  // streams are already open: end one first") — passing, asked again — and
  // not "this backend does not stream" (streaming off until GET /api/voice).
  // Pure.
  function voiceStreamFull(j) {
    return /already open|end one first/i.test(String((j && j.error) || ""));
  }
  // The phrase an /end answer leaves → {text, fixed, ms}: its `final` (the
  // accurate model's, the whole phrase) when it sent one and `same` is not
  // true — `fixed` then says the typed words change — else the fast words.
  // ms: the final pass's time (`final_ms`), 0 when there was none.
  function voiceStreamFinal(fast, j) {
    j = j || {};
    var fin = typeof j.final === "string" ? j.final.trim() : "";
    var ms = typeof j.final === "string" ? Number(j.final_ms) || 0 : 0;
    fast = String(fast || "").trim();
    if (!fin || j.same === true || fin === fast) return { text: fast, fixed: false, ms: ms };
    return { text: fin, fixed: true, ms: ms };
  }
  // Whether an /end answer's final is the accurate pass's (a sample for
  // the "over" budget and the fast-trust window): it has one, and not
  // Moonshine's own text (`final_by: "moonshine"` — a control-only phrase,
  // answered at once: it says nothing of how long the accurate pass takes
  // nor whether it changes words; a timed-out pass has no final at all).
  function voiceTimedFinal(j) {
    j = j || {};
    return typeof j.final === "string" && j.final_by !== "moonshine";
  }
  // What the strip says when a phrase ended without its text (/end
  // `final_missed`; lib/voiceDesktop missedLine says the same): say it
  // again — and, when a send waited on it, nothing was sent. "off" is the
  // setting (voice.stt_final), and says where to turn it back on. Pure.
  function voiceMissedLine(why, sending) {
    if (why === "off") return (sending ? "Nothing sent" : "Nothing typed") + " — whisper's accurate pass is off: Settings → Voice";
    return sending ? "Recognition didn't finish — nothing sent; say it again" : "Recognition didn't finish — say it again";
  }
  function voiceJoin(a, b) {
    a = String(a || "").trim();
    b = String(b || "").trim();
    return a && b ? a + " " + b : a || b;
  }
  // The level the mic's ring and the meter show (0..1) for a block's RMS:
  // relative to the noise floor, so a room's hum sits at zero, on a square
  // root so a quiet voice still moves it well.
  function voiceLevelOf(rms, floor) {
    var over = (Number(rms) || 0) - Math.max((Number(floor) || 0) * 2, 0.003);
    return over > 0 ? Math.min(1, Math.sqrt(over * 8)) : 0;
  }
  // One step (dtMs later) of the shown level toward the latest block's: a
  // fast attack (VOICE_RING_ATTACK_MS: the ring is up with the first
  // syllable) and a slower release (VOICE_RING_RELEASE_MS: no flicker
  // between words, no per-block jitter). Pure: the rAF loop calls it per frame.
  function voiceLevelStep(shown, target, dtMs) {
    var dt = Math.max(0, Number(dtMs) || 0);
    var tau = target > shown ? VOICE_RING_ATTACK_MS : VOICE_RING_RELEASE_MS;
    return target + (shown - target) * Math.exp(-dt / tau);
  }
  // The smoothed level as one of three steps the ring shows: 0 quiet,
  // 1 hearing you, 2 loud. Pure.
  function voicePickup(v) {
    v = Number(v) || 0;
    return v < 0.1 ? 0 : v < 0.5 ? 1 : 2;
  }
  // The start-up trace of a phrase: ms from start() (for the first phrase,
  // the tap itself) to the microphone ready, the stream open, the first loud
  // block, the first words shown (the caption), the first characters
  // typed into the box (the guess) and the first settled ones; `passes`
  // lists each chunk's pass time (the server's `ms`). The last one is in
  // Diagnostics; with localStorage cs_voice_debug set, the console gets
  // every mark and every pass.
  function voiceTraceMark(g, what) {
    if (!g.trace || what in g.trace) return;
    g.trace[what] = Date.now() - g.t00;
    voice.rec.trace = g.trace;
    if (g.debug) { try { console.log("[voice] " + what + " +" + g.trace[what] + " ms"); } catch (e) {} }
  }
  function voiceDebugOn() {
    try { var f = localStorage.getItem("cs_voice_debug"); return !!f && f !== "0" && f !== "false"; } catch (e) { return false; }
  }
  // The wake word's lone-utterance detector (ServerSTT.standby feeds it; see
  // "the wake word" in the state machine): the RMS of each block and its
  // length in ms. A wake is a word or two ON ITS OWN — VOICE_WAKE_QUIET_MS
  // of quiet before it, VOICE_WAKE_MIN_MS..VOICE_WAKE_MAX_MS from its first
  // loud block to its last, VOICE_WAKE_TAIL_MS of quiet after (dips shorter
  // than that, the stop in "mind·flock", are inside the word) — short, so
  // the clip goes the moment the word is over; after it the detector waits
  // for VOICE_WAKE_QUIET_MS of quiet again. Shorter is a
  // click or a cough, longer a sentence: both dropped, nothing sent. A pause
  // inside a lone utterance ("Hey, | MindFlock", "Mind… | flock" said slowly)
  // is longer than the tail, so its first part goes alone — and speech that
  // resumes within VOICE_WAKE_QUIET_MS of a stretch that started after quiet
  // (and was not a sentence) carries that stretch on (d.prev): the next clip
  // holds both parts, under the same VOICE_WAKE_MAX_MS. The
  // noise floor and "loud" are the recorder's (scaled to the block's length:
  // its rule is per 85 ms block).
  var VOICE_WAKE_BLOCK = 2048;           // the standby's ScriptProcessor block (~43 ms at 48 kHz)
  var VOICE_WAKE_QUIET_MS = 350;         // quiet that must come before a lone utterance
  var VOICE_WAKE_TAIL_MS = 200;          // quiet after it that ends it (the clip goes then)
  var VOICE_WAKE_MIN_MS = 250;           // its sound lasts at least this long...
  var VOICE_WAKE_MAX_MS = 4000;          // ...and at most this (longer is a sentence: never a wake) — the
                                         // word and a command in one breath ("MindFlock, next session") fit
  var VOICE_WAKE_LEAD_MS = 100;          // audio kept from before its first loud block (the word's soft start)
  function voiceWakeNew() {
    return { t: 0, floor: 0, phase: "wait", quiet: 0, from: 0, last: 0, tail: 0, prev: -1 };
  }
  // One block: d's clock moves on by ms. → null, or what just ended:
  // {kind: "clip", from, to, ms, end} — from..to on d's clock (ms), the
  // lead-in and the quiet tail included; ms = the sound's length, end = its
  // last loud block's end (to - end: how long ago the word ended) — or {kind:
  // "short" | "long"}. phase: "wait" (no quiet before yet: the start, or
  // speech that went on), "ready" (quiet enough), "word" (sounding).
  function voiceWakeStep(d, rms, ms) {
    var at = d.t, k = ms / 85;
    rms = Number(rms) || 0;
    d.t += ms;
    // The floor creeps up in the quiet only: inside a word it may only go
    // down — a voice held for seconds (the word and a command in one
    // breath, a sentence) never turns "quiet" and ends early.
    d.floor = d.floor === 0 ? rms : d.phase === "word" ? Math.min(rms, d.floor)
      : Math.min(rms, d.floor * (1 + 0.05 * k) + 0.001 * k);
    var loud = rms > Math.max(VOICE_RMS_SPEECH, d.floor * 3);
    if (d.phase === "word") {
      if (loud) {
        d.last = d.t;
        d.tail = 0;
        if (d.last - d.from > VOICE_WAKE_MAX_MS) { d.phase = "wait"; d.quiet = 0; d.prev = -1; return { kind: "long" }; }
        return null;
      }
      d.tail += ms;
      if (d.tail < VOICE_WAKE_TAIL_MS) return null;
      // Its quiet tail counts toward the quiet before the next one.
      d.phase = d.tail >= VOICE_WAKE_QUIET_MS ? "ready" : "wait";
      d.quiet = d.tail;
      d.prev = d.from;   // speech resuming before the quiet is over carries it on
      var span = d.last - d.from;
      if (span < VOICE_WAKE_MIN_MS) return { kind: "short", ms: span };
      return { kind: "clip", from: Math.max(0, d.from - VOICE_WAKE_LEAD_MS), to: d.t, ms: span, end: d.last };
    }
    if (loud) {
      if (d.phase === "ready") { d.phase = "word"; d.from = at; d.last = d.t; d.tail = 0; d.prev = -1; }
      else if (d.prev >= 0) {   // straight on from a lone stretch: its second part
        d.phase = "word"; d.from = d.prev; d.last = d.t; d.tail = 0; d.prev = -1;
        if (d.last - d.from > VOICE_WAKE_MAX_MS) { d.phase = "wait"; d.quiet = 0; return { kind: "long" }; }
      }
      else d.quiet = 0;   // no quiet before it: part of something longer
      return null;
    }
    d.quiet += ms;
    if (d.phase === "wait" && d.quiet >= VOICE_WAKE_QUIET_MS) d.phase = "ready";
    return null;
  }
  // The samples of the blocks ({at: ms on the detector's clock, x}) that
  // overlap from..to, joined.
  function voiceWakeSlice(blocks, from, to, rate) {
    var keep = blocks.filter(function (b) { return b.at < to && b.at + (b.x.length * 1000) / rate > from; });
    var n = 0, at = 0;
    keep.forEach(function (b) { n += b.x.length; });
    var out = new Float32Array(n);
    keep.forEach(function (b) { out.set(b.x, at); at += b.x.length; });
    return out;
  }
  // A wake's lead-in: the standby's blocks that start at or after `from` (the
  // word's clip's end, the detector's clock) — what was said after the word
  // while the server checked it — joined, the last VOICE_WAKE_HANDOFF_MS at
  // most: {pcm, rate, floor, ms}, or null (nothing yet).
  var VOICE_WAKE_HANDOFF_MS = 3000;
  function voiceWakeLead(blocks, from, rate, floor) {
    var keep = (blocks || []).filter(function (b) { return b.at >= from; });
    var n = 0;
    keep.forEach(function (b) { n += b.x.length; });
    if (!n || !rate) return null;
    var pcm = new Float32Array(n), at = 0;
    keep.forEach(function (b) { pcm.set(b.x, at); at += b.x.length; });
    var max = Math.round(rate * VOICE_WAKE_HANDOFF_MS / 1000);
    if (pcm.length > max) pcm = pcm.subarray(pcm.length - max);
    return { pcm: pcm, rate: rate, floor: Number(floor) || 0, ms: Math.round(pcm.length * 1000 / rate) };
  }
  function ServerSTT() {
    var stream = null;        // the microphone, kept across turns
    var token = null;         // one object per start(); null = not active
    var rec = null;           // the recording of the current clip (recStart)
    var uploading = false;    // the clip (or the stream's rest) is on its way to the server
    var aborter = null;       // AbortController of that upload
    var live = null;          // the streamed phrase (recStart's g) until its words are in
    var clockTimer = null, capTimer = null;
    var keepTimer = null, keepHidden = false;   // keep(): when the warm microphone goes back
    var standing = null;      // the wake word's standby (standby()); null = not running
    var passMs = 0;           // the stream's last pass, as the server timed it (`ms`; 0 = not yet): the pacing
    var holding = false;      // hold(): the standby wants the microphone kept (it may be paused)
    var carry = null;         // between phrases: the next one, already recording (carryFrom); start() takes it
    var carryTimer = null;
    function available() {
      return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia &&
                (window.AudioContext || window.webkitAudioContext));
    }
    // A stream that is still there: active, no track ended. A MUTED track is
    // not gone — iOS mutes it during a call or Siri, another app may hold the
    // mic for a moment, a Bluetooth route change mutes it briefly: that is a
    // pause (micMuted: the phrase waits, the strip says so, 'unmute' resumes
    // it), never a loss — only 'ended' / the device gone is (micLost).
    function micLive(s) {
      if (!s || s.active === false) return false;
      try {
        return s.getAudioTracks().every(function (t) { return t.readyState !== "ended"; });
      } catch (e) { return true; }
    }
    function micMuted(s) {
      if (!s) return false;
      try { return s.getAudioTracks().some(function (t) { return !!t.muted; }); } catch (e) { return false; }
    }
    function micStop(s) {
      if (cap && cap.stream === s) capClose();
      if (s) { try { s.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {} }
    }
    // --- the capture: ONE graph per microphone stream, shared ---
    // The warm stream → MediaStreamSource → AudioWorkletNode "voice-capture"
    // (mobile-capture-worklet.js: 16 kHz blocks of VOICE_CAP_BLOCK over its
    // port) → a muted gain → the destination. Built once per stream (capFor)
    // and kept while the stream is: the recorder, its carried phrase, the
    // meter and the wake word's standby each TAP it (capTap) — no graph made
    // or torn down between a standby and a listen, a phrase and the next.
    // A tap looks like the ScriptProcessor it stands in for (onaudioprocess
    // gets {inputBuffer}, disconnect() lets go), at the tap's own block
    // (per × VOICE_CAP_BLOCK), so everything downstream of a block is the
    // same on either path. No worklet (capLoad false) → each consumer builds
    // its own ScriptProcessor graph, as it always did.
    var cap = null;           // the shared capture graph (capFor); null = none (or the fallback)
    var capMod = null;        // the worklet module of one AudioContext: {ctx, ok: null|true|false, p, why}
    function capLoad() {
      var ctx = voiceAudioCtx();
      if (!ctx || !voiceWorkletOn() || !ctx.audioWorklet || !window.AudioWorkletNode) return Promise.resolve(false);
      if (!capMod || capMod.ctx !== ctx) {
        var m = capMod = { ctx: ctx, ok: null, p: null, why: "" };
        try {
          m.p = Promise.resolve(ctx.audioWorklet.addModule(VOICE_CAP_URL)).then(
            function () { m.ok = true; return true; },
            function (e) { m.ok = false; m.why = errDetail(e) || "addModule failed"; voice.rec.capWhy = m.why; return false; });
        } catch (e) { m.ok = false; m.why = errDetail(e); voice.rec.capWhy = m.why; m.p = Promise.resolve(false); }
      }
      if (capMod.ok !== null) return Promise.resolve(capMod.ok);
      // Still loading: this start waits a bounded time (the next one gets it).
      var p = capMod.p;
      return new Promise(function (resolve) {
        var timer = setTimeout(function () { resolve(false); }, VOICE_CAP_LOAD_MS);
        p.then(function (ok) { clearTimeout(timer); resolve(ok); });
      });
    }
    // The microphone, once the capture module is in (or given up on).
    function capAfter(s) { return capLoad().then(function () { return s; }); }
    function capFor(s, ctx) {
      if (cap && cap.stream === s && cap.ctx === ctx && !cap.dead) return cap;
      capClose();
      if (!capMod || capMod.ctx !== ctx || capMod.ok !== true) return null;
      var c = { ctx: ctx, stream: s, rate: VOICE_WAV_RATE, source: null, node: null, mute: null,
                taps: [], blocks: 0, frames: 0, running: true, idle: null, dead: false };
      try {
        c.source = ctx.createMediaStreamSource(s);
        c.node = new AudioWorkletNode(ctx, "voice-capture", {
          numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1],
          channelCount: 1, channelCountMode: "explicit", channelInterpretation: "speakers",
          processorOptions: { rate: VOICE_WAV_RATE, block: VOICE_CAP_BLOCK },
        });
        c.mute = ctx.createGain();
        c.mute.gain.value = 0;
        c.source.connect(c.node);
        c.node.connect(c.mute);
        c.mute.connect(ctx.destination);
      } catch (e) {
        capDown(c);
        capMod.ok = false;
        capMod.why = voice.rec.capWhy = errDetail(e) || "AudioWorkletNode failed";
        return null;
      }
      c.node.port.onmessage = function (ev) { capBlock(c, ev.data); };
      // A processor that threw outputs silence and posts nothing: this
      // stream's next start builds the fallback.
      c.node.onprocessorerror = function () {
        c.dead = true;
        capMod.ok = false;
        capMod.why = voice.rec.capWhy = "the capture worklet failed";
      };
      cap = c;
      voice.rec.capStat = { blocks: 0, frames: 0, rate: c.rate };
      return c;
    }
    function capBlock(c, d) {
      var x = d && d.x;
      if (cap !== c || !x || !x.length) return;
      c.blocks++;
      c.frames += x.length;
      voice.rec.capStat = { blocks: c.blocks, frames: c.frames, rate: c.rate };
      c.taps.slice().forEach(function (t) { t.feed(x, d.t); });
    }
    function capTap(c, per) {
      var t = { per: per, parts: [], onaudioprocess: null };
      t.feed = function (x, at) {
        t.parts.push(x);
        if (t.parts.length < t.per) return;
        var b = x;
        if (t.parts.length > 1) {
          var n = 0, o = 0;
          t.parts.forEach(function (p) { n += p.length; });
          b = new Float32Array(n);
          t.parts.forEach(function (p) { b.set(p, o); o += p.length; });
        }
        t.parts = [];
        if (t.onaudioprocess) {
          t.onaudioprocess({ playbackTime: at, inputBuffer: { length: b.length, numberOfChannels: 1, sampleRate: c.rate, getChannelData: function () { return b; } } });
        }
      };
      t.disconnect = function () {
        var i = c.taps.indexOf(t);
        if (i < 0) return;
        c.taps.splice(i, 1);
        if (c.taps.length) return;
        clearTimeout(c.idle);
        c.idle = setTimeout(function () { capRun(c, false); }, VOICE_CAP_IDLE_MS);
      };
      c.taps.push(t);
      clearTimeout(c.idle);
      capRun(c, true);
      return t;
    }
    function capRun(c, on) {
      if (c.running === on || cap !== c) return;
      c.running = on;
      try { c.node.port.postMessage({ run: on }); } catch (e) {}
    }
    function capDown(c) {
      clearTimeout(c.idle);
      c.taps = [];
      if (c.node) { try { c.node.port.onmessage = null; c.node.port.postMessage({ stop: true }); } catch (e) {} }
      [c.source, c.node, c.mute].forEach(function (n) { if (n) { try { n.disconnect(); } catch (e) {} } });
      c.source = c.node = c.mute = null;
    }
    function capClose() {
      var c = cap;
      cap = null;
      if (c) capDown(c);
    }
    // One ask at a time: the standby and a tap's recording asking together
    // share it (two streams would leave one open, the mic indicator on).
    var asking = null;
    function getStream() {
      clearTimeout(keepTimer);
      // A muted one is reused while its pause is recent (it comes back by
      // itself); one muted since before we knew, or for longer than
      // VOICE_MIC_PAUSE_REASK_MS (a page iOS suspended), is asked for anew.
      if (micLive(stream) && (!micMuted(stream) || Date.now() - (stream.__mutedAt || 0) < VOICE_MIC_PAUSE_REASK_MS)) {
        return Promise.resolve(stream);
      }
      if (asking) return asking;
      micStop(stream);
      stream = null;
      // A plain-http page (the Local URL on a phone) has no getUserMedia at
      // all: say that, instead of the TypeError it would throw.
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        var ins = new Error(window.isSecureContext === false ? "this page is not https" : "no getUserMedia in this browser");
        ins.name = "InsecureContext";
        return (asking = Promise.reject(ins).catch(function (e) { asking = null; throw e; }));
      }
      voiceAudioSession(true);   // iOS: a playback-only session refuses capture
      asking = navigator.mediaDevices.getUserMedia({ audio: true }).then(
        function (s) {
          asking = null;
          stream = s;
          try {
            s.getAudioTracks().forEach(function (t) {
              t.addEventListener("ended", function () { micLost(s); });
              t.addEventListener("mute", function () { micPause(s, true); });
              t.addEventListener("unmute", function () { micPause(s, false); });
            });
          } catch (e) {}
          return s;
        },
        function (err) { asking = null; throw err; });
      return asking;
    }
    // The microphone went away (unplugged, a call took it, the system ended
    // it): never "Listening…" over a dead mic. A phrase being recorded ends
    // now — what it heard still goes (finish); one that heard nothing ends
    // empty (onEnd) — and the machine's next start asks for a microphone
    // again: a new one listens on, none says why (onError). The carried
    // phrase and the standby go with it.
    function micLost(s) {
      if (!s || s !== stream) return;
      stream = null;
      micStop(s);
      voice.rec.micLost = Date.now();
      carryDrop();
      if (standing) standbyStop();
      var g = rec, mine = token;
      if (!g || !mine) return;
      if (g.heard || g.words) { finish(); return; }
      discard();
      if (mine.h.onEnd) mine.h.onEnd();
    }
    // The microphone paused (a track's 'mute') or back ('unmute'): the
    // phrase being recorded neither ends nor records meanwhile (recBlock),
    // and the strip says so (recStatus) — the words it had come back after.
    function micPause(s, on) {
      if (!s || s !== stream) return;
      s.__mutedAt = on ? Date.now() : 0;
      voice.rec.micPaused = on ? Date.now() : 0;
      if (on) voice.rec.micPauses = (voice.rec.micPauses || 0) + 1;
      voiceStripPaint();
      var g = rec, mine = token;
      if (!g || !mine || g.mic !== s) return;
      // The silence clock stands still by the wall clock, not by the blocks
      // that come in meanwhile: a muted track sends fewer of them, or none
      // (iOS during a call), and the phrase would end on the first block
      // after 'unmute' — its words after the pause a phrase of their own.
      if (on && g.heard) g.pauseGap = Math.max(0, Date.now() - g.lastLoud);
      else if (!on && g.pauseGap != null) { g.lastLoud = Date.now() - g.pauseGap; g.pauseGap = null; }
      g.said = "";
      if (!on && g.words && mine.h.onInterim) mine.h.onInterim(voiceJoin(g.pend, g.partial), g.partial);
      else recStatus(g, mine.h);
    }
    if (navigator.mediaDevices && navigator.mediaDevices.addEventListener) {
      try {
        navigator.mediaDevices.addEventListener("devicechange", function () { if (stream && !micLive(stream)) micLost(stream); });
      } catch (e) {}
    }
    // The microphone stays warm VOICE_KEEP_STREAM_MS after its last phrase,
    // so the next tap starts at once (no getUserMedia: on a phone that is
    // 100 ms to a second). The browser shows its mic-in-use indicator for
    // that long. While a turn is on its way back (sending / working /
    // speaking: the reply opens listening by itself, with no tap to ask for
    // the mic again) the grace starts over; once the page is hidden it is
    // VOICE_KEEP_HIDDEN_MS (release(ms)) and never starts over.
    // voice.keepMs is VOICE_KEEP_STREAM_MS (tests shorten it). While the
    // wake word's standby runs or wants the microphone (hold()), the page in
    // front, the grace only starts over: the stream is never given back.
    function keep(ms, hidden) {
      clearTimeout(keepTimer);
      keepHidden = !!hidden;
      if (!stream) return;
      keepTimer = setTimeout(function () {
        if (token) return;   // in use again (start() clears the timer; this is a belt)
        if (!document.hidden && (standing || holding)) { keep(); return; }
        if (!document.hidden && (keepHidden || /^(sending|working|speaking)$/.test(voice.state))) {
          keep();
          return;
        }
        release();
      }, ms || voice.keepMs);
    }
    function errCode(err) {
      var n = (err && err.name) || "";
      if (n === "InsecureContext") return "insecure";
      if (n === "NotAllowedError" || n === "SecurityError" || n === "PermissionDeniedError") return "not-allowed";
      if (n === "NotFoundError" || n === "DevicesNotFoundError" || n === "OverconstrainedError") return "audio-capture";
      if (n === "NotReadableError" || n === "TrackStartError" || n === "AbortError") return "mic-busy";
      return "start-failed";
    }
    // The reason behind a code, for the strip: "NotReadableError: Could not start audio source".
    function errDetail(err) {
      if (!err) return "";
      var n = err.name || "", m = String(err.message || err) || "";
      return n && m && m !== n ? n + ": " + m : n || m;
    }
    function lang() { return String(navigator.language || "en").split(";")[0]; }
    // The server streams (GET /api/voice: the local whisper backend).
    function streams() { return !!(voice.cfg.server_ready && voice.cfg.server_ready.stt_stream); }
    // The recording graph of one clip, and its silence detector: the RMS of
    // every block drives the level meter and ends the clip after a phrase.
    // A context that is not running (made outside a tap) delivers no blocks:
    // then the cap decides, and the clip says so.
    // The phrase, made in start() before the microphone is there: its
    // stream opens alongside getUserMedia (recStart wires the audio in).
    function recNew() {
      return { ctx: null, rate: 0, blocks: [], frames: 0,
               source: null, proc: null, mute: null,
               heard: false, lastLoud: 0, floor: 0, t0: Date.now(), said: "", spokeAt: 0,
               t00: Date.now(), trace: {}, debug: voiceDebugOn(),
               // The stream: mode "clip" (none, or it broke) / "opening" /
               // "stream"; blocks + queued = the audio it has not answered
               // yet; speechAt = the frames of it before the first loud
               // block (the lead-in); busy = a request in flight (never
               // two); pend = the phrase's committed words; partial = its
               // unstable tail; lead = the words before a clip that took
               // over; words = the caption shows words; turn = the latest
               // chunk's end-of-turn verdict (recHoldMs).
               mode: "clip", sid: "", queued: 0, speechAt: 0, loudQueued: false, busy: false, opening: false, chunks: 0,
               req: null, ending: false, dead: false, pend: "", partial: "", lead: "", words: false, turn: null };
    }
    // The caption while nothing has come back: "Hearing you…" while the
    // detector hears speech (and VOICE_HEARING_MS after), else
    // "Listening… <n> s". Once the stream shows words, the caption is theirs.
    function recStatus(g, h) {
      if (!h.onStatus) return;
      var paused = micMuted(g.mic);
      if (g.words && !paused) return;
      var now = Date.now();
      var t = paused ? VOICE_MIC_PAUSED_TEXT
        : g.heard && now - g.lastLoud < VOICE_HEARING_MS ? "Hearing you…"
        : "Listening… " + Math.round((now - g.t0) / 1000) + " s";
      if (t !== g.said) { g.said = t; h.onStatus(t); }
    }
    // The phrase's audio: a tap on the stream's shared capture (16 kHz
    // blocks from the worklet; g.source / g.mute stay null — the graph is
    // the capture's), else its own ScriptProcessor graph at the context's rate.
    function recStart(g, s, mine, h) {
      var ctx = voiceAudioCtx();
      if (!ctx || !ctx.createMediaStreamSource) return false;
      g.ctx = ctx;
      g.t0 = Date.now();
      var c = capFor(s, ctx);
      if (c) {
        g.rate = c.rate;
        g.proc = capTap(c, VOICE_CAP_REC_PER);
        voice.rec.cap = "worklet";
      } else {
        if (!ctx.createScriptProcessor) return false;
        g.rate = ctx.sampleRate;
        try {
          g.source = ctx.createMediaStreamSource(s);
          g.proc = ctx.createScriptProcessor(4096, 1, 1);
          g.mute = ctx.createGain();
          g.mute.gain.value = 0;
          g.source.connect(g.proc);
          g.proc.connect(g.mute);
          g.mute.connect(ctx.destination);
        } catch (e) { recStop(g); return false; }
        voice.rec.cap = "script";
      }
      g.mic = s;
      g.proc.onaudioprocess = function (ev) { recBlock(g, mine, h, ev); };
      return true;
    }
    // One block of the graph's: to the phrase being listened to (mine), or —
    // between phrases (mine null, h {}) — to the next one, carried (carryFrom):
    // recorded, its first word found, nothing reported or sent until start()
    // takes it.
    function recBlock(g, mine, h, ev) {
      if (mine ? token !== mine || rec !== g : carry !== g) return;
      var now = Date.now();
      // A line AUDIBLE over the listen (voiceMicDeaf): not recorded — it
      // would be transcribed. Its blocks are not wasted: the floor only goes
      // DOWN in them (the line's own voice must not raise it, or the first
      // word after it would not count as speech), the line's level is learned
      // (g.bleed, voice.rec.bleed: what a voice talking over it must beat —
      // the ring shows only that), and the silence clock stands still (a
      // phrase paused for the line does not end the moment the line does).
      if (voiceMicDeaf()) {
        var d = ev.inputBuffer.getChannelData(0), q = 0;
        for (var k = 0; k < d.length; k++) q += d[k] * d[k];
        q = d.length ? Math.sqrt(q / d.length) : 0;
        if (g.floor === 0 || q < g.floor) g.floor = q;
        g.bleed = Math.max(q, (g.bleed || 0) * 0.97);
        voice.rec.bleed = g.bleed;
        if (g.heard && g.rate) g.lastLoud = Math.min(now, g.lastLoud + (d.length * 1000) / g.rate);
        if (h.onLevel) h.onLevel(voiceLevelOf(q, Math.max(g.floor, g.bleed)));
        if (mine && h.onBarge) recBarge(g, mine, h, d, q, now);
        return;
      }
      // The microphone is paused (micMuted, and no line sounding: a call, Siri, another app): its
      // blocks are silence, not the owner's quiet — nothing recorded, and the
      // silence clock stands still (the phrase does not end on the pause).
      if (micMuted(g.mic)) {
        var n = ev.inputBuffer.length || 0;
        if (g.heard && g.pauseGap != null) g.lastLoud = now - g.pauseGap;   // micPause: by the wall clock
        else if (g.heard && g.rate) g.lastLoud = Math.min(now, g.lastLoud + (n * 1000) / g.rate);
        if (mine && h.onLevel) h.onLevel(0);
        return;
      }
      g.barge = null;
      // A chime (the start's; the wake word's, h.skipUntil), the speaker's
      // tail after a barge-in or a clip, a confirmation's (voiceMicMuted):
      // recorded still — a word that starts under it loses nothing, its soft
      // start rides in the lead-in — but no word starts in it: the detector
      // and the ring sit it out, so a chime never counts as speech and never
      // delays the first word.
      var muted = (h.skipUntil && Date.now() < h.skipUntil) || voiceMicMuted();
      if (g.handing) muted = false;   // a wake's lead-in (recLead): said before the chime, it may start a word
      // The engine reuses the input buffer between callbacks: copy it.
      var block = new Float32Array(ev.inputBuffer.getChannelData(0));
      if (!block.length) return;
      g.blocks.push(block);
      g.frames += block.length;
      g.queued += block.length;
      var sum = 0;
      for (var i = 0; i < block.length; i++) sum += block[i] * block[i];
      var rms = Math.sqrt(sum / block.length);
      // The noise floor follows the quiet moments (and may creep up);
      // speech is well above it.
      g.floor = g.floor === 0 ? rms : Math.min(rms, g.floor * 1.05 + 0.001);
      var loud = !muted && rms > Math.max(VOICE_RMS_SPEECH, g.floor * 3);
      if (loud && !g.heard) {
        // The phrase's first word: the trace, and the tick (h.onSpeech) —
        // a carried phrase's once start() takes it. spokeAt: when it
        // began (the block's start, the clock's), handed over with the
        // phrase — an answer is pressed only when that was after its
        // dialog was there (voiceAnswerInTime).
        g.speechAt = g.queued - block.length;
        g.spokeAt = Date.now() - Math.round(block.length * 1000 / (g.rate || VOICE_WAV_RATE));
        if (mine) {
          voiceTraceMark(g, "speech");
          if (h.onSpeech) h.onSpeech();
          if (token !== mine || rec !== g) return;
        }
      }
      if (loud) { g.heard = true; g.lastLoud = now; g.loudQueued = true; }
      // Before the first word a stream holds only the last VOICE_LEAD_MS
      // (the word's soft start, under the detector): no quiet is uploaded,
      // and the first chunk goes the moment speech starts. A carried phrase
      // holds no more either, whatever it turns out to be.
      while (!g.heard && (g.mode !== "clip" || !mine) && g.blocks.length > 1 &&
             (g.queued - g.blocks[0].length) * 1000 >= g.rate * VOICE_LEAD_MS) {
        g.queued -= g.blocks.shift().length;
      }
      if (!mine) return;
      if (h.onLevel) h.onLevel(muted ? 0 : voiceLevelOf(rms, g.floor));
      recStatus(g, h);
      // The guess ends in a control phrase and the voice has been quiet
      // VOICE_CONTROL_TAIL_MS since: it acts now, not after the silence stop.
      // Else it ends on the quiet the latest chunk's verdict asks for (recHoldMs).
      if (g.ctl && g.heard && !loud && now - g.lastLoud >= VOICE_CONTROL_TAIL_MS) controlFire(g, mine);
      else if (g.heard && now - g.lastLoud > recHoldMs(g, h)) finish();
      else if (g.mode === "stream") streamPump(g, mine);
    }
    // The quiet that ends this phrase: a stream's latest end-of-turn verdict
    // (g.turn, from the last chunk answered: fresh while no loud block came
    // in after that chunk was cut — g.turn.loud, the last loud block in it),
    // else VOICE_SILENCE_MS (a clip, a stream that broke into one, no
    // verdict yet). h.boxEmpty: the box holds no words of its own.
    function recHoldMs(g, h) {
      if (g.mode !== "stream" || !g.turn) return VOICE_SILENCE_MS;
      return voiceTurnHoldMs(g.turn, g.lastLoud <= g.turn.loud, !h.boxEmpty || h.boxEmpty(), !!g.pend && !g.partial);
    }
    // Barge-in (voiceBargeOn: cs_voice_barge): a voice talking OVER the line
    // — every block of VOICE_BARGE_BLOCKS in a row above max(VOICE_BARGE_RMS,
    // VOICE_BARGE_X × the line's own level, learnt over its first
    // VOICE_BARGE_LEARN_MS and then from every block below the bar) — cuts
    // the line (h.onBarge) and those blocks start the phrase: the first
    // word is kept, not thrown away with the echo. True when it barged.
    function recBarge(g, mine, h, d, q, now) {
      var B = g.barge || (g.barge = { from: now, peak: 0, run: [] });
      if (now - B.from < VOICE_BARGE_LEARN_MS || q <= Math.max(VOICE_BARGE_RMS, B.peak * VOICE_BARGE_X)) {
        B.peak = Math.max(B.peak, q);
        B.run = [];
        return false;
      }
      B.run.push(new Float32Array(d));
      if (B.run.length < VOICE_BARGE_BLOCKS || !voiceBargeOn()) return false;
      var run = B.run;
      g.barge = null;
      voice.rec.barge = { at: now, peak: B.peak, rms: q };
      h.onBarge();
      if (token !== mine || rec !== g) return true;
      var n = 0;
      run.forEach(function (b) { g.blocks.push(b); g.frames += b.length; g.queued += b.length; n += b.length; });
      if (!g.heard) {
        g.speechAt = g.queued - n;
        voiceTraceMark(g, "speech");
        if (h.onSpeech) h.onSpeech();
        if (token !== mine || rec !== g) return true;
      }
      g.heard = true;
      g.lastLoud = now;
      g.loudQueued = true;
      if (g.mode === "stream") streamPump(g, mine);
      return true;
    }
    // A phrase is over: its graph goes on recording the NEXT phrase (carry)
    // when the state machine will listen on (h.carry(the guess)) — the mic is
    // never deaf between phrases, and the next stream opens now, alongside
    // this one's /end and the router — else it comes down.
    // The carried phrase is bound to the listen it was recorded in
    // (h.carryKey): none (a dialog's, an answer's) → never carried.
    function recEnd(g, mine, text) {
      var key = mine.h.carryKey || "";
      if (key && g.proc && g.frames && micLive(g.mic) && mine.h.carry && mine.h.carry(text || "")) {
        clearInterval(clockTimer);
        clockTimer = null;
        // The next phrase opens now, before this one's final is typed: its
        // context counts this phrase as heard so far — the stream's words,
        // a control phrase at their end included (`text` has it cut off when
        // it fired: "over and out" must start the next one afresh), else
        // `text`.
        g.nextContext = contextOf(mine.h, voiceJoin(g.pend, g.partial) || text || "");
        carryFrom(g, key);
        return;
      }
      recStop(g);
    }
    // Sentence context (POST /api/voice/stream {context, session}): each
    // phrase's stream opens with the message's words already said ahead of
    // it — start()'s h.context(prev) ({context, session} or null; `prev`:
    // the phrase that just ended, its final not typed yet, "" for none) —
    // the server's accurate model's prompt, so a word is heard in its
    // sentence. Never throws; null: none.
    function contextOf(h, prev) {
      try { return h && h.context ? h.context(prev) || null : null; } catch (e) { return null; }
    }
    // At most VOICE_CONTEXT_MAX characters (the server keeps ~300): the last
    // ones, cut at a word boundary — a word the cut falls in is left out
    // whole; whitespace runs are one space.
    var VOICE_CONTEXT_MAX = 400;
    function contextTail(text) {
      var t = String(text || "").replace(/\s+/g, " ").trim();
      if (t.length <= VOICE_CONTEXT_MAX) return t;
      var cut = t.slice(t.length - VOICE_CONTEXT_MAX);
      return (t.charAt(t.length - VOICE_CONTEXT_MAX - 1) === " " ? cut : cut.replace(/^\S*/, "")).trim();
    }
    // g's open: `context` and `session` only when there are any.
    function streamBody(g) {
      var body = { lang: lang(), client: VOICE_CLIENT_ID }, at = g.context;
      var ctx = contextTail(at && at.context);
      if (ctx) body.context = ctx;
      if (at && at.session) body.session = String(at.session);
      return body;
    }
    function carryFrom(g, key) {
      carryDrop();
      var c = recNew();
      c.key = key;
      c.context = g.nextContext || null;
      c.ctx = g.ctx;
      c.rate = g.rate;
      c.floor = g.floor;
      c.source = g.source;
      c.proc = g.proc;
      c.mute = g.mute;
      c.mic = g.mic;
      g.source = g.proc = g.mute = null;
      carry = c;
      c.proc.onaudioprocess = function (ev) { recBlock(c, null, {}, ev); };
      if (streams()) streamOpen(c, null);
      carryTimer = setTimeout(function () { if (carry === c) carryDrop(); }, VOICE_CARRY_MAX_MS);
    }
    // The carried phrase goes: its graph down, its stream DELETEd.
    function carryDrop() {
      var g = carry;
      carry = null;
      clearTimeout(carryTimer);
      if (!g) return;
      recStop(g);
      streamDrop(g);
    }
    // start() takes the carried phrase: the audio since the last phrase
    // ended is this one's start, its stream (open, or opening) this one's.
    function carryTake(g, mine, h, capMs) {
      clearTimeout(keepTimer);
      g.mine = mine;
      live = g;
      g.t0 = g.t00 = Date.now();
      voiceTraceMark(g, "mic");
      if (g.sid) voiceTraceMark(g, "open");
      g.proc.onaudioprocess = function (ev) { recBlock(g, mine, h, ev); };
      recRun(g, mine, h, capMs);
      if (g.heard) {
        voiceTraceMark(g, "speech");
        if (h.onSpeech) h.onSpeech();
      }
      if (token === mine && rec === g && g.mode === "stream") streamPump(g, mine);
    }
    // A wake's lead-in (voiceWoke: the standby's audio after the word, before
    // the chime) goes first into the new recording, block by block through
    // recBlock — as if heard now: a word said while the server checked the
    // word starts the phrase (its first chunk, its tick), the chime's skip
    // not applied to it (g.handing). The standby's floor is the room's.
    function recLead(g, mine, h, lead) {
      if (!lead || !lead.pcm || !lead.pcm.length || !g.rate) return;
      var pcm = lead.rate === g.rate ? lead.pcm : voiceResample(lead.pcm, lead.rate, g.rate);
      if (lead.floor > 0 && (g.floor === 0 || lead.floor < g.floor)) g.floor = lead.floor;
      var n = Math.max(1, Math.round(g.rate * VOICE_CAP_BLOCK / VOICE_WAV_RATE));
      voice.rec.lead = { ms: Math.round(pcm.length * 1000 / g.rate), at: Date.now() };
      g.handing = true;
      try {
        for (var at = 0; at < pcm.length && token === mine && rec === g; at += n) {
          var x = pcm.subarray(at, Math.min(pcm.length, at + n));
          recBlock(g, mine, h, { inputBuffer: { length: x.length, getChannelData: function () { return x; } } });
        }
      } finally { g.handing = false; }
    }
    function recStop(g) {
      clearInterval(clockTimer);
      clockTimer = null;
      if (!g) return;
      if (g.proc) g.proc.onaudioprocess = null;
      [g.source, g.proc, g.mute].forEach(function (n) { if (n) { try { n.disconnect(); } catch (e) {} } });
      g.source = g.proc = g.mute = null;
    }
    function start(h) {
      // The phrase recorded since the last one ended (carryFrom): taken
      // before stop(), which would drop it.
      var c = carry;
      carry = null;
      clearTimeout(carryTimer);
      stop();
      standbyStop();   // a belt: the state machine pauses the standby before it listens
      if (!available()) { carry = c; carryDrop(); if (h.onError) h.onError("unavailable"); return false; }
      var mine = { h: h };
      token = mine;
      var remaining = h.until ? h.until - Date.now() : VOICE_CLIP_MAX_MS;
      if (remaining < 1500) {
        carry = c;
        carryDrop();
        // The window is about to close: let it (the machine decides what is next).
        setTimeout(function () { if (token === mine) { token = null; if (h.onEnd) h.onEnd(); } }, Math.max(0, remaining));
        return true;
      }
      var capMs = Math.min(streams() ? VOICE_STREAM_MAX_MS : VOICE_CLIP_MAX_MS, remaining);
      // The next phrase is already recording on a live microphone: it is
      // this one, at once — no getUserMedia, no new graph, no new stream —
      // but ONLY for the listen it was recorded in (the same key: mode,
      // generation, box). Any other start (a dialog's or an answer's has no
      // key) begins clean: what was said before it began never reaches it.
      if (c && c.key && c.key === h.carryKey && c.proc && !c.dead && c.mic === stream && micLive(stream)) {
        carryTake(c, mine, h, capMs);
        return true;
      }
      if (c) {
        voice.rec.carryRefused = { at: Date.now(), had: c.key || "", want: h.carryKey || "", heard: !!c.heard };
        carry = c;
        carryDrop();
      }
      // The stream opens now, alongside getUserMedia: its round trip
      // overlaps the microphone's start-up and the first syllable.
      var g = recNew();
      g.mine = mine;
      // Woken by the word: how long from its end to this start (the trace
      // and Diagnostics: "wake 0.6 s").
      if (h.wakeMs >= 0) {
        g.trace.wake = h.wakeMs;
        voice.rec.trace = g.trace;
        if (g.debug) { try { console.log("[voice] wake: the word's end → listening " + h.wakeMs + " ms"); } catch (e) {} }
      }
      // The message's words ahead of this phrase (h.context: the box).
      g.context = contextOf(h, "");
      if (streams()) streamOpen(g, mine);
      capLoad();   // the capture module loads alongside getUserMedia (capAfter waits for it, bounded)
      getStream().then(capAfter).then(function (s) {
        if (token !== mine) { if (!token) keep(); return; }   // stopped while the mic came up: its grace starts now
        voiceTraceMark(g, "mic");
        if (!recStart(g, s, mine, h)) {
          token = null;
          streamDrop(g);
          live = null;
          if (h.onError) h.onError("start-failed", "this browser's audio graph could not start (AudioContext)");
          return;
        }
        recRun(g, mine, h, capMs);
        if (h.lead) recLead(g, mine, h, h.lead);
      }).catch(function (err) {
        if (token !== mine) return;
        token = null;
        streamDrop(g);
        live = null;
        if (h.onError) h.onError(errCode(err), errDetail(err));
      });
      return true;
    }
    // The phrase is the one listened to: its caption clock and its cap.
    function recRun(g, mine, h, capMs) {
      rec = g;
      voice.rec.mime = "audio/wav";
      if (h.onStatus) { g.said = "Listening…"; h.onStatus(g.said); }
      clearInterval(clockTimer);
      clockTimer = setInterval(function () {
        if (token !== mine || rec !== g) { clearInterval(clockTimer); return; }
        recStatus(g, h);
      }, VOICE_LEVEL_MS);
      clearTimeout(capTimer);
      capTimer = setTimeout(function () {
        if (token !== mine) return;
        // A detector that heard nothing has no words to send (the window
        // may listen again) — unless the stream has shown some.
        if (g.frames && !g.heard && !g.words) { discard(); if (h.onEnd) h.onEnd(); return; }
        finish();
      }, capMs);
    }
    // End the clip and send it: the silence detector after a phrase, the tap
    // on the mic or the strip, the cap. The words (or the error) reach
    // start()'s handlers. A streamed phrase sends its rest and ends the
    // stream instead (streamPump).
    function finish() {
      var g = rec, mine = token;
      if (!g || !mine) return false;
      rec = null;
      clearTimeout(capTimer);
      recEnd(g, mine, g.fast);
      keep();
      if (mine.h.onLevel) mine.h.onLevel(null);
      if (!g.frames) {
        token = null;
        streamDrop(g);
        if (mine.h.onError) {
          mine.h.onError("nothing-recorded", g.ctx.state === "running" ? "Nothing recorded"
            : "Nothing recorded: AudioContext " + g.ctx.state + " — tap the mic once");
        }
        return true;
      }
      uploading = true;   // on its way from here: the resample and the upload, or the stream's rest
      g.ending = true;
      if (g.mode === "clip") clipSend(g, mine);
      else streamPump(g, mine);   // once the open / the chunk in flight is back
      return true;
    }
    // The phrase as one clip — or, after a stream broke, the audio it had not
    // answered, behind the words it had (g.lead).
    function clipSend(g, mine) {
      if (!g.queued) { streamDone(g, mine, g.lead); return; }
      if (mine.h.onStatus && !g.words) mine.h.onStatus("Transcribing…");
      var all = new Float32Array(g.queued), at = 0;
      g.blocks.forEach(function (b) { all.set(b, at); at += b.length; });
      g.blocks = [];
      g.queued = 0;
      voiceResampleClip(all, g.rate).then(function (pcm) {
        if (token !== mine) return;   // stopped meanwhile (discard() cleared uploading)
        var wav = voiceWavEncode(pcm, VOICE_WAV_RATE);
        upload(new Blob([wav], { type: "audio/wav" }), "audio/wav", mine, g.lead, g.spokeAt);
      });
    }
    function upload(blob, mime, mine, lead, spokeAt) {
      var h = mine.h;
      uploading = true;
      // This upload's own controller: its timer never aborts a later
      // upload's (a stop drops this one and the next phrase's starts).
      var a = aborter = window.AbortController ? new AbortController() : null;
      var t0 = Date.now();
      var timer = a ? setTimeout(function () { try { a.abort(); } catch (e) {} }, VOICE_UPLOAD_TIMEOUT_MS) : null;
      function settle() { token = null; uploading = false; aborter = null; clearTimeout(timer); }
      fetch("/api/voice/transcribe?lang=" + encodeURIComponent(lang()), {
        method: "POST",
        headers: { "Content-Type": mime },
        body: blob,
        signal: a ? a.signal : undefined,
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j || {} }; });
      }).then(function (x) {
        clearTimeout(timer);
        if (token !== mine) return;
        settle();
        if (x.r.ok) {
          voice.rec.last = { ms: Number(x.j.ms) || (Date.now() - t0), backend: String(x.j.backend || "server"), error: "", at: Date.now() };
          var text = voiceJoin(lead, x.j.text);
          if (text) { if (h.onFinal) h.onFinal(text, spokeAt); }
          else if (h.onEnd) h.onEnd();     // a clip with no words: the window decides
          return;
        }
        var why = String(x.j.error || ("HTTP " + x.r.status));
        voice.rec.last = { ms: Date.now() - t0, backend: "", error: why, at: Date.now() };
        if (h.onError) {
          h.onError("server", x.r.status === 409
            ? "Server recognition is off: Settings → Voice"
            : "Couldn't transcribe: " + why);
        }
      }).catch(function (err) {
        clearTimeout(timer);
        if (token !== mine) return;
        settle();
        var why = err && err.name === "AbortError" ? "the server took too long" : String((err && err.message) || err);
        voice.rec.last = { ms: Date.now() - t0, backend: "", error: why, at: Date.now() };
        if (h.onError) h.onError("server", "Couldn't reach the server: " + why);
      });
    }
    // --- the stream (see "Streaming" above) ---
    // One request of g's stream, cancellable by streamDrop: {r, j} (j = the
    // JSON body, {} when there is none).
    function streamReq(g, url, opts) {
      var a = window.AbortController ? new AbortController() : null;
      var timer = a ? setTimeout(function () { try { a.abort(); } catch (e) {} }, VOICE_UPLOAD_TIMEOUT_MS) : null;
      g.req = a;
      if (a) opts.signal = a.signal;
      return fetch(url, opts).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j || {} }; });
      }).then(function (x) { clearTimeout(timer); g.req = null; return x; },
              function (err) { clearTimeout(timer); g.req = null; throw err; });
    }
    function streamWhy(x, err) {
      if (x) return String(x.j.error || ("HTTP " + x.r.status));
      return err && err.name === "AbortError" ? "the server took too long" : String((err && err.message) || err);
    }
    function streamUrl(sid, tail) { return "/api/voice/stream/" + encodeURIComponent(sid) + (tail ? "/" + tail : ""); }
    // The DELETEs on their way: a stream opened next waits for them
    // (deletesSettled), so the slot one frees is free when the open lands.
    var deleting = [];
    function streamDelete(sid) {
      if (!sid) return;
      var p;
      try { p = fetch(streamUrl(sid, ""), { method: "DELETE" }).catch(function () {}); } catch (e) { return; }
      deleting.push(p);
      var gone = function () { var i = deleting.indexOf(p); if (i >= 0) deleting.splice(i, 1); };
      p.then(gone, gone);
    }
    function deletesSettled() {
      if (!deleting.length) return Promise.resolve();
      return Promise.race([Promise.all(deleting.slice()),
                           new Promise(function (r) { setTimeout(r, VOICE_STREAM_DELETE_WAIT_MS); })]);
    }
    // mine null: a carried phrase's (carryFrom) — whoever takes it by the
    // time the open is back (g.mine) gets the stream. It goes once the
    // DELETEs on their way have landed (a carried phrase's open follows the
    // drop of the stream before it). A 409 for the server's stream cap
    // (voiceStreamFull: MAX_STREAMS open — a stream ending, another tab) is
    // passing: asked again, VOICE_STREAM_FULL_RETRY_MS apart, for up to
    // VOICE_STREAM_FULL_MAX_MS; still full, this phrase goes as a clip and the
    // next one streams again — never a downgrade that sticks. Only a 409 that
    // says the server does not stream turns streaming off.
    function streamOpen(g, mine) {
      if (mine) live = g;
      g.mode = "opening";
      g.busy = g.opening = true;
      var t0 = Date.now();
      function ask() {
        if (g.dead) { g.busy = g.opening = false; return; }
        streamReq(g, "/api/voice/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          // With the message's words ahead of the phrase when it has any
          // (g.context: contextOf), else the plain open.
          body: JSON.stringify(g.context ? streamBody(g) : { lang: lang(), client: VOICE_CLIENT_ID }),
        }).then(function (x) {
          g.busy = g.opening = false;
          mine = mine || g.mine || null;
          var id = x.r.ok && x.j.id ? String(x.j.id) : "";
          if (g.dead) { streamDelete(id); return; }
          // loading: nobody was listening, so the server's recognition is
          // loading now — the first words wait for it ("Starting the mic…").
          // moon: Moonshine streams it — its words are a preview, never the
          // phrase's text (only /end's whisper final is: streamEnd).
          if (id) { g.sid = id; g.mode = "stream"; g.moon = x.j.engine === "moonshine"; voiceSttLoading(x.j.loading === true); if (mine) { voiceTraceMark(g, "open"); streamPump(g, mine); } return; }
          if (x.r.status === 409 && voiceStreamFull(x.j)) {
            voice.rec.streamFull = { at: Date.now(), n: ((voice.rec.streamFull && voice.rec.streamFull.n) || 0) + 1 };
            if (Date.now() - t0 + VOICE_STREAM_FULL_RETRY_MS <= VOICE_STREAM_FULL_MAX_MS) {
              g.busy = g.opening = true;
              setTimeout(function () { deletesSettled().then(ask); }, VOICE_STREAM_FULL_RETRY_MS);
              return;
            }
            streamFail(g, mine, streamWhy(x));
            return;
          }
          // 409: this server does not stream after all — a clip per phrase
          // until GET /api/voice says otherwise.
          if (x.r.status === 409 && voice.cfg.server_ready) voice.cfg.server_ready.stt_stream = false;
          streamFail(g, mine, streamWhy(x));
        }, function (err) {
          g.busy = g.opening = false;
          mine = mine || g.mine || null;
          if (!g.dead) streamFail(g, mine, streamWhy(null, err));
        });
      }
      if (deleting.length) deletesSettled().then(ask); else ask();
    }
    // The next request, when one is due and none is in flight: a chunk once
    // enough new audio is in; once the phrase has ended, the rest (when it
    // holds speech — after the silence stop it is the quiet), then /end.
    // Nothing goes before the first word; the first chunk goes after
    // VOICE_FIRST_CHUNK_MS of it (with the lead-in recStart kept,
    // VOICE_LEAD_MS), so the first words show one pass later; then each
    // waits for voiceChunkMinMs(passMs) of new audio — what came in while a
    // pass ran goes together the moment it is back.
    function streamPump(g, mine) {
      if (!mine || g.dead || token !== mine || g.mode !== "stream" || g.busy) return;
      if (g.ending) {
        if (g.queued && g.loudQueued) streamChunk(g, mine); else streamEnd(g, mine);
        return;
      }
      if (!g.heard) return;
      var due = g.chunks ? g.queued * 1000 >= g.rate * voiceChunkMinMs(passMs)
        : (g.queued - g.speechAt) * 1000 >= g.rate * VOICE_FIRST_CHUNK_MS;
      if (due) streamChunk(g, mine);
    }
    // The samples since the last cut, as a 16 kHz WAV (resampled as a clip
    // is; a first chunk shorter than VOICE_STREAM_CHUNK_MS padded with
    // silence BEFORE its audio, where the quiet was — never a later one: the
    // stream's audio is one piece). Its answer times the pass (passMs).
    function streamChunk(g, mine) {
      var n = g.blocks.length, frames = g.queued, all = new Float32Array(frames), at = 0, t0 = Date.now(), loudAt = g.lastLoud;
      for (var i = 0; i < n; i++) { all.set(g.blocks[i], at); at += g.blocks[i].length; }
      var first = !g.chunks;
      g.chunks++;
      g.busy = true;
      g.loudQueued = false;
      voiceResampleClip(all, g.rate).then(function (pcm) {
        if (g.dead) return null;
        var min = Math.ceil((VOICE_WAV_RATE * VOICE_STREAM_CHUNK_MS) / 1000);
        if (first && pcm.length < min) { var pad = new Float32Array(min); pad.set(pcm, min - pcm.length); pcm = pad; }
        return streamReq(g, streamUrl(g.sid, "chunk"), {
          method: "POST",
          headers: { "Content-Type": "audio/wav" },
          body: new Blob([voiceWavEncode(pcm, VOICE_WAV_RATE)], { type: "audio/wav" }),
        });
      }).then(function (x) {
        if (!x || g.dead) return;
        g.busy = false;
        if (!x.r.ok) { streamFail(g, mine, streamWhy(x)); return; }
        voiceSttLoading(false);   // a pass came back: the model is up
        g.blocks.splice(0, n);
        g.queued -= frames;
        var ms = Number(x.j.ms) || 0;   // 0: a quiet chunk ran no pass
        if (ms > 0) passMs = voice.rec.passMs = ms;
        voice.rec.chunk = { ms: ms || (Date.now() - t0), audio: Number(x.j.audio_s) || 0, error: "", at: Date.now() };
        // The server's end-of-turn verdict for the words so far (recHoldMs);
        // a chunk without one (an older server, a verdict that failed) puts
        // the fixed quiet back.
        var turn = x.j.turn;
        g.turn = turn && typeof turn === "object" ? { hold_ms: turn.hold_ms, reason: String(turn.reason || ""), loud: loudAt } : null;
        if (g.turn) voice.rec.turn = { hold: voiceTurnHoldMs(g.turn, true, true), reason: g.turn.reason, at: Date.now() };
        if (g.trace) {
          (g.trace.passes = g.trace.passes || []).push(ms);
          if (g.debug) { try { console.log("[voice] pass " + ms + " ms (" + (Date.now() - t0) + " ms round trip, " + (frames / g.rate).toFixed(2) + " s sent)"); } catch (e) {} }
        }
        streamWords(g, mine, x.j.committed, x.j.partial);
        // "Over" waiting for its final: this chunk settled the last of its
        // words, and the finals here seldom change them — it goes now.
        if (g.endFire && !g.moon && !g.partial && voiceFastStands(voice.rec.finals)) { g.endFire(); return; }
        streamPump(g, mine);
      }, function (err) {
        if (g.dead) return;
        g.busy = false;
        streamFail(g, mine, streamWhy(null, err));
      });
    }
    // A chunk's words: the phrase so far (its committed words, then the
    // unstable tail) to onGuess — typed into the box as a guess, corrected
    // by the next answer — and to the caption (onInterim, the tail greyed).
    // The phrase reaches onFinal whole at its end (streamEnd) — but a stop
    // phrase acts the moment it settles ("stop listening"; never "that's
    // all", which waits for the phrase's end: voiceTail's inFlight).
    function streamWords(g, mine, committed, partial) {
      var h = mine.h;
      if (String(committed || "").trim()) voiceTraceMark(g, "settled");
      g.pend = voiceJoin(g.pend, committed);
      g.partial = String(partial || "").trim();
      var tail = voiceTail(g.pend, false, true);
      // (Moonshine's words before a stop phrase are no text: the phrase's
      // end — whisper's words — decides, controlFire.)
      if (tail && tail.kind === "stop" && !(g.moon && String(tail.text || "").trim())) {
        var all = g.pend;
        g.pend = g.partial = "";
        if (h.onFinal) h.onFinal(all, g.spokeAt);
        return;
      }
      var shown = voiceJoin(g.pend, g.partial);
      if (!shown) return;
      g.ctl = voiceGuessControl(shown);   // the next guess may rule it out ("over the bridge")
      g.words = true;
      voiceTraceMark(g, "words");
      if (h.onInterim) h.onInterim(shown, g.partial);
      if (g.dead || token !== mine) return;
      if (h.onGuess && h.onGuess(shown)) voiceTraceMark(g, "typed");
    }
    // A control phrase at the guess's end, quiet after it (onaudioprocess):
    // the phrase ends now. Those that need no accurate words — "disregard",
    // a stop phrase, "stop talking" — act on the guess at once (the stream
    // dropped, onFinal with the guess); a send ("over", "over and out")
    // ends the stream (/end) and goes with its accurate final, or with the
    // guess once its budget has passed (voiceEndBudgetMs: as long as /end
    // has been taking here, 1.5× plus 100 ms; a later final ignored).
    // voice.rec.ctl times it: the word's end (its last loud block) → the
    // send (voiceCtlSent), and keeps the budget.
    // On Moonshine (g.moon) the guess is a preview, never the text: a send,
    // and a stop phrase with words before it, wait for /end however long it
    // takes (no budget, no fast-stands) — whisper's words then send or stop,
    // or none come (onMissed): nothing of the phrase is typed or sent.
    function controlFire(g, mine) {
      var c = g.ctl;
      g.ctl = null;
      voice.rec.ctl = { word: c.word, wordEnd: g.lastLoud || Date.now(), at: Date.now() };
      voiceTraceMark(g, "control");
      var stopWords = c.word === "stop" && String((voiceTail(c.text, false) || {}).text || "").trim();
      if (!c.send && !(g.moon && stopWords)) {
        rec = null;
        clearTimeout(capTimer);
        // Its stream goes FIRST (DELETE on its way), then the carried
        // phrase's opens behind it (streamOpen waits for the DELETE): one
        // phone never holds two of the server's MAX_STREAMS for one phrase.
        streamDrop(g);
        recEnd(g, mine, c.text);
        keep();
        if (mine.h.onLevel) mine.h.onLevel(null);
        streamDone(g, mine, c.text);
        return;
      }
      g.fast = c.text;
      // The send is coming: the state machine says so on the strip now and
      // asks the router about the phrase WHILE /end makes the final
      // (voiceRouteEarly) — the two waits overlap instead of stacking.
      if (mine.h.onEarly) mine.h.onEarly(c.text, g.spokeAt);
      if (token !== mine) return;
      // The fast words all settled (no unstable tail) and the finals here
      // seldom change them (voiceFastStands): no wait for this one's.
      var budget = g.moon ? 0 : !g.partial && voiceFastStands(voice.rec.finals) ? 0 : voiceEndBudgetMs(voice.rec.endMs);
      voice.rec.ctl.budget = budget;
      g.endFire = function () {
        clearTimeout(g.endTimer);
        g.endFire = null;
        if (g.dead || token !== mine) return;
        // The words as they stand now (the phrase's last chunk may have
        // settled them), while they still end in the radio word.
        var now = voiceGuessControl(voiceJoin(g.pend, g.partial));
        if (now && now.send) g.fast = now.text;
        // Its /end on its way — or sent now, nothing else being in flight:
        // it still comes back, to be measured (never typed: g.late). A
        // chunk still in flight: the stream goes.
        if (g.endSent) g.late = true;
        else if (!g.busy && g.sid) { g.late = true; streamEnd(g, mine); }
        else streamDrop(g);
        voice.rec.last = { ms: budget, backend: "stream", error: "", at: Date.now(), finalMs: 0, fixed: false, late: true };
        streamDone(g, mine, g.fast);
      };
      if (!g.moon) g.endTimer = setTimeout(g.endFire, budget);
      finish();
    }
    // The phrase is over: /end flushes the words the stream still holds —
    // and, from a server that has an accurate model besides the fast one,
    // `final`: the whole phrase transcribed again (`same`: no different).
    // A different final replaces the phrase typed so far in the box (onGuess
    // with the whole of it: the guess is the phrase, bounded at its start)
    // BEFORE onFinal, so the radio words, the router and a dialog's answer
    // all read the accurate words. No `final`: the fast words stand.
    function streamEnd(g, mine) {
      var t0 = Date.now();
      g.busy = true;
      g.endSent = true;
      streamReq(g, streamUrl(g.sid, "end"), { method: "POST" }).then(function (x) {
        voiceSttLoading(false);
        if (g.dead) return;
        var waited = !!g.endFire;   // "over" waited on it (controlFire)
        clearTimeout(g.endTimer);
        g.endFire = null;
        g.busy = false;
        if (!x.r.ok) { if (!g.late) streamFail(g, mine, streamWhy(x)); return; }
        g.sid = "";   // ended: nothing to DELETE
        var text = voiceJoin(g.pend, x.j.committed), fin = voiceStreamFinal(text, x.j);
        // An accurate final came (absent — off, skipped, failed, timed out —
        // or Moonshine's own for a control-only phrase: that says nothing of
        // how long one takes; voiceTimedFinal): its round trip, late or not,
        // is a sample for the next "over"'s budget (voiceEndBudgetMs of the
        // median, voiceEndTypicalMs); and whether it changed a word.
        if (voiceTimedFinal(x.j)) {
          voice.rec.ends = voiceKeepLast(voice.rec.ends, Date.now() - t0, VOICE_END_SAMPLES);
          voice.rec.endMs = voiceEndTypicalMs(voice.rec.ends, voice.rec.endMs);
          voice.rec.finals = voiceKeepLast(voice.rec.finals, x.j.same !== true && voicePlainWords(x.j.final) !== voicePlainWords(text), VOICE_FAST_TRUST_WINDOW);
        }
        if (g.late) return;   // "over" went with the fast words already
        // Moonshine heard words whisper did not write (`final_missed`; no
        // final anyway: "failed"): nothing of the phrase is text — its guess
        // comes out of the box (onMissed, then onEnd), nothing is sent.
        var missed = g.moon && typeof x.j.final !== "string"
          ? String(x.j.final_missed || "") || (voiceJoin(text, g.partial) ? "failed" : "") : "";
        if (missed) {
          voice.heardEnd = null;
          voice.rec.last = { ms: Number(x.j.ms) || (Date.now() - t0), backend: "stream", error: "", at: Date.now(), finalMs: 0, fixed: false, missed: missed };
          if (token === mine && mine.h.onMissed) mine.h.onMissed(missed, waited);
          streamDone(g, mine, "");
          return;
        }
        // Moonshine's own text of the phrase: the router decides the
        // control words on it (voiceRouteBody's `heard`).
        voice.heardEnd = typeof x.j.heard === "string" && x.j.heard.trim() ? { final: fin.text, heard: x.j.heard, at: Date.now() } : null;
        
        voice.rec.last = { ms: Number(x.j.ms) || (Date.now() - t0), backend: String(x.j.backend || "stream"), error: "", at: Date.now(),
                           finalMs: fin.ms, fixed: fin.fixed };
        if (fin.fixed && token === mine && mine.h.onGuess) mine.h.onGuess(fin.text);
        streamDone(g, mine, fin.text);
      }, function (err) {
        if (g.dead) return;
        g.busy = false;
        if (!g.late) streamFail(g, mine, streamWhy(null, err));
      });
    }
    // The stream broke (or never opened): the phrase goes on as a clip. The
    // words it settled stay (in the box, or g.lead with the unstable tail);
    // the audio it had not answered is the clip.
    function streamFail(g, mine, why) {
      voiceSttLoading(false);
      voice.rec.chunk = { ms: 0, audio: 0, error: why, at: Date.now() };
      var sid = g.sid;
      g.sid = "";
      g.mode = "clip";
      streamDelete(sid);
      // Moonshine's words are no text: none of them lead the clip — the
      // guess comes out of the box, and the strip says so.
      var said = voiceJoin(g.pend, g.partial);
      g.lead = g.moon && said ? "" : said;
      g.pend = g.partial = "";
      if (g.moon && said && mine && token === mine && mine.h.onMissed) mine.h.onMissed("failed", !!g.endFire);
      if (g.ending && token === mine) clipSend(g, mine);
    }
    // The phrase's last words (none: the window decides, as for a clip).
    function streamDone(g, mine, text) {
      if (token !== mine) return;
      var h = mine.h;
      live = null;
      token = null;
      uploading = false;
      if (text) { if (h.onFinal) h.onFinal(text, g.spokeAt); }
      else if (h.onEnd) h.onEnd();
    }
    // Abandoned (stop()): DELETE the stream — an open still on its way
    // deletes the id it gets — and drop the request in flight.
    function streamDrop(g) {
      if (!g || g.dead) return;
      g.dead = true;
      if (g.req && !g.opening) { try { g.req.abort(); } catch (e) {} }
      streamDelete(g.sid);
      g.sid = "";
    }
    function discard() {
      token = null;
      clearTimeout(capTimer);
      var g = rec;
      rec = null;
      recStop(g);
      streamDrop(live);
      live = null;
      carryDrop();
      if (uploading) { uploading = false; if (aborter) { try { aborter.abort(); } catch (e) {} } aborter = null; }
      keep();
    }
    // stop(): drop whatever is going on — the clip, the upload, the stream —
    // and report nothing. The microphone stays warm for the next turn (keep()).
    function stop() { discard(); }
    // release(): stop() and give the microphone back (voice off); with ms
    // (the page hid), give it back that long from now unless it is used again.
    function release(ms) {
      discard();
      standbyStop();
      if (ms > 0) { keep(ms, true); return; }
      clearTimeout(keepTimer);
      var s = stream;
      stream = null;
      micStop(s);
    }
    // --- the wake word's standby (voiceWakeSync drives it) ---
    // The warm stream → a tap on the shared capture (capTap: 42.5 ms blocks;
    // without the worklet, its own ScriptProcessor(VOICE_WAKE_BLOCK)) → the
    // lone-utterance detector (voiceWakeStep), on the phone: nothing leaves
    // it until a lone utterance ends, and then only that clip (+ its
    // lead-in), resampled and encoded as a recording's clip is, handed to
    // h.onClip(blob) — if h.wanted() still says a check may go (the rate
    // limit, one in flight). h.onLevel feeds the mic's ring; h.onReady(ctx)
    // once the audio flows (or not: a context that is not running delivers
    // no blocks); h.onError(code) with start()'s codes. The blocks a clip
    // can reach are all it keeps.
    function standby(h) {
      if (standing) { standing.h = h; return true; }
      if (token || !available()) return false;
      var w = standing = { h: h, d: voiceWakeNew(), blocks: [], rate: 0, source: null, proc: null, mute: null };
      capLoad();
      getStream().then(capAfter).then(function (s) {
        if (standing !== w) { if (!token && !standing) keep(); return; }
        var ctx = voiceAudioCtx();
        try {
          // A tap on the shared capture (its 42.5 ms blocks at 16 kHz), else its own ScriptProcessor.
          var c = capFor(s, ctx);
          if (c) {
            w.rate = c.rate;
            w.proc = capTap(c, 1);
          } else {
            w.rate = ctx.sampleRate;
            w.source = ctx.createMediaStreamSource(s);
            w.proc = ctx.createScriptProcessor(VOICE_WAKE_BLOCK, 1, 1);
            w.mute = ctx.createGain();
            w.mute.gain.value = 0;
            w.source.connect(w.proc);
            w.proc.connect(w.mute);
            w.mute.connect(ctx.destination);
          }
        } catch (e) {
          standbyDrop(w);
          standing = null;
          if (h.onError) h.onError("start-failed");
          return;
        }
        w.proc.onaudioprocess = function (ev) { if (standing === w) standbyBlock(w, ev.inputBuffer.getChannelData(0)); };
        if (w.h.onReady) w.h.onReady(ctx);
      }).catch(function (err) {
        if (standing !== w) return;
        standing = null;
        if (w.h.onError) w.h.onError(errCode(err), errDetail(err));
      });
      return true;
    }
    function standbyBlock(w, data) {
      var block = new Float32Array(data);   // the engine reuses the buffer
      if (!block.length) return;
      var sum = 0;
      for (var i = 0; i < block.length; i++) sum += block[i] * block[i];
      var rms = Math.sqrt(sum / block.length), h = w.h;
      w.blocks.push({ at: w.d.t, x: block });
      var r = voiceWakeStep(w.d, rms, (block.length * 1000) / w.rate);
      var reach = VOICE_WAKE_MAX_MS + VOICE_WAKE_TAIL_MS + VOICE_WAKE_LEAD_MS + 500;
      while (w.blocks.length && w.blocks[0].at < w.d.t - reach) w.blocks.shift();
      if (h.onLevel) h.onLevel(voiceLevelOf(rms, w.d.floor));
      if (!r || r.kind !== "clip" || (h.wanted && !h.wanted())) return;
      // Out in this very block: the page's own decimator (synchronous — no
      // render to wait for; a second of audio takes a few ms), then onClip.
      // r.endAt: when the word's sound ended, on the wall clock.
      r.endAt = Math.round(Date.now() - (r.to - r.end));
      var pcm = voiceResample(voiceWakeSlice(w.blocks, r.from, r.to, w.rate), w.rate, VOICE_WAV_RATE);
      if (h.onClip) h.onClip(new Blob([voiceWavEncode(pcm, VOICE_WAV_RATE)], { type: "audio/wav" }), r);
    }
    function standbyDrop(w) {
      if (w.proc) w.proc.onaudioprocess = null;
      [w.source, w.proc, w.mute].forEach(function (n) { if (n) { try { n.disconnect(); } catch (e) {} } });
      w.source = w.proc = w.mute = null;
    }
    // Pause / stop the standby: the stream stays warm (keep()'s grace; hold()
    // keeps it while the standby wants it back).
    function standbyStop() {
      var w = standing;
      standing = null;
      if (!w) return;
      standbyDrop(w);
      if (!token) keep();
    }
    function standbyOn() { return !!standing; }
    // The standby's audio after `t` (its clock: a clip's `to`), joined, with
    // its noise floor — a wake's lead-in (voiceWakeLead); null when none.
    function standbyAfter(t) {
      var w = standing;
      return w && w.rate ? voiceWakeLead(w.blocks, t, w.rate, w.d.floor) : null;
    }
    // The standby wants the microphone (on, the page in front), running or
    // paused: the grace never gives it back meanwhile. Off: the grace that
    // is already running (keep() re-arms it while held; a hidden page's is
    // VOICE_KEEP_HIDDEN_MS) gives it back when it ends.
    function hold(on) { holding = !!on; }
    // Recognition warmed ahead of the press (voiceSttWarm): a stream opened
    // and dropped at once — opening one is what loads it on the server, in
    // the background. Never throws.
    function warmStt() {
      try {
        fetch("/api/voice/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lang: lang(), client: VOICE_CLIENT_ID }),
        }).then(function (r) { return r.ok ? r.json() : null; })
          .then(function (j) { if (j && j.id) streamDelete(String(j.id)); }, function () {});
      } catch (e) {}
    }
    // The capture worklet's module, loaded in the gesture that made the
    // context (voicePrime): the first press never waits VOICE_CAP_LOAD_MS
    // for it, nor records that phrase through ScriptProcessor.
    function preload() { capLoad(); }
    function active() { return !!token; }
    function pending() { return uploading; }
    function warm() { return !!stream; }
    // Listening on a microphone that is muted now (micPause): the strip says so.
    function paused() { return !!(token || carry) && micMuted(stream); }
    return { name: "server", available: available, start: start, stop: stop, finish: finish,
             active: active, pending: pending, release: release, warm: warm, paused: paused,
             standby: standby, standbyStop: standbyStop, standbyOn: standbyOn, standbyAfter: standbyAfter, hold: hold,
             warmStt: warmStt, preload: preload };
  }

  // --- ServerTTS: POST /api/voice/speak → Web Audio --------------------------
  // The server's voice (piper, an OpenAI-compatible host…) played through ONE
  // AudioContext — never an <audio> element, which kills iOS recognition when
  // it finishes. prime() creates/resumes that context synchronously inside
  // the tap (iOS and Chrome keep a context made outside a gesture suspended)
  // and primes the phone's voice too: it is the fallback for every utterance
  // the server cannot say (409/502, network, a suspended context), and what
  // went wrong shows in Diagnostics. A line goes sentence by sentence
  // (voiceSpeakSentences): a slow voice (the owner's own, ~8 s for a 5 s
  // line on a CPU) starts after the first sentence is made, not the whole
  // line — sentence 1 is asked for at once and plays as it arrives; the
  // next is asked for as one starts playing (one ahead, so a busy server
  // makes one at a time) and plays the moment the one before ends. Each
  // clip resolves on `ended` or its own duration plus a grace, like
  // PhoneTTS; speak() resolves once the whole line is said, so the
  // speaking state spans it. cancel() stops the current clip, drops the
  // rest and aborts the request on its way. speak(text, {cache: true}) (a
  // spoken confirmation) keeps each clip in memory per voice (the backend
  // and its detail, voiceTtsKey) — said again, it plays without a request;
  // prefetch(texts) makes them ahead (voiceNodPrefetch).
  // The one AudioContext of the page, made (or resumed) inside a gesture:
  // the server adapters play and meter through it. Synchronous on purpose.
  function voiceAudioCtx() {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!voice.audioCtx) { try { voice.audioCtx = new AC(); } catch (e) { return null; } }
    if (voice.audioCtx.state === "suspended") { try { voice.audioCtx.resume(); } catch (e) {} }
    return voice.audioCtx;
  }
  function ServerTTS(phone) {
    var gen = 0;          // cancel() bumps it: an older speak()'s chain stops
    var playing = null;   // the BufferSource being played — ONE at a time (play() stops any other first)
    var owner = null;     // the speak() whose line is being said: a second one cuts it, never plays over it
    var cache = new Map();   // voiceTtsKey() + "|" + sentence → AudioBuffer (confirmations only)
    // The last VOICE_SPEAK_KEEP clips made, whatever happened to them —
    // played, cut, timed out while being waited for, or failed to play: a
    // line said again (re-queued after a cut, "say that again", a retry)
    // plays from memory instead of being made again.
    var recent = new Map();
    function available() { return !!(window.AudioContext || window.webkitAudioContext) && !!window.fetch; }
    // SYNCHRONOUS, inside the tap: the context first, then the phone's voice
    // (the fallback must be unlocked by the same gesture).
    function prime() {
      voiceAudioCtx();
      phone.prime();
      setTimeout(function () { voiceNodPrefetch(false); }, 300);   // once the context runs
    }
    function decode(ctx, buf) {
      return new Promise(function (resolve, reject) {
        try {
          var p = ctx.decodeAudioData(buf, resolve, reject);   // callback form: older Safari
          if (p && p.then) p.then(resolve, reject);
        } catch (e) { reject(e); }
      });
    }
    // One clip → true once it has played (ended, cut, or its duration plus
    // a grace passed), false when it could not start (the caller has the
    // phone's voice say it). Any clip still sounding is stopped first.
    function play(ctx, audio) {
      return new Promise(function (resolve) {
        hush();
        var src;
        try { src = ctx.createBufferSource(); src.buffer = audio; } catch (e) { resolve(false); return; }
        var rate = voice.prefs.rate || 1;
        try { src.playbackRate.value = rate; } catch (e) {}
        try { src.connect(ctx.destination); } catch (e) {}
        var done = false, timer = null;
        function finish(ok, late) {
          if (done) return;
          done = true;
          clearTimeout(timer);
          if (playing === src) {
            playing = null;
            // Past its time with no `ended` (a context that stalled): it stops now, never under the next.
            if (late) { try { src.onended = null; src.stop(0); } catch (e) {} }
            voiceClipEnded();
          }
          resolve(ok !== false);
        }
        src.onended = function () { finish(true); };
        src.__finish = finish;
        timer = setTimeout(function () { finish(true, true); }, ((Number(audio && audio.duration) || 1) * 1000) / rate + VOICE_CHUNK_GRACE_MS);
        playing = src;
        try { src.start(0); } catch (e) { playing = null; finish(false); }
      });
    }
    // The clip being played stops (its play() resolves at once).
    function hush() {
      var s = playing;
      playing = null;
      if (!s) return;
      try { s.onended = null; s.stop(0); } catch (e) {}
      voiceClipEnded();
      if (s.__finish) s.__finish(true);
    }
    function note(ms, backend, error, extra) {
      voice.rec.lastSpeak = Object.assign({ ms: ms, backend: backend || "", error: error || "", at: Date.now() }, extra || {});
    }
    function remember(key, audio) {
      recent.delete(key);
      recent.set(key, audio);
      while (recent.size > VOICE_SPEAK_KEEP) recent.delete(recent.keys().next().value);
    }
    var aborts = [];      // the requests on their way (cancel() aborts them)
    // One sentence's clip → {audio, backend, ms} or {error}; never rejects,
    // never waits past maxMs (default VOICE_SPEAK_FETCH_MAX_MS; aborted:
    // {error, timeout}).
    // keep: from the cache when it is there, into it when it is made. A clip
    // made lately comes from memory (recent).
    function fetchClip(ctx, part, keep, maxMs) {
      var cap = maxMs || VOICE_SPEAK_FETCH_MAX_MS;
      var key = voiceTtsKey() + "|" + part;
      if (keep && cache.has(key)) return Promise.resolve({ audio: cache.get(key), backend: "cache", ms: 0, cached: true });
      if (recent.has(key)) return Promise.resolve({ audio: recent.get(key), backend: "memory", ms: 0, cached: true });
      var t0 = Date.now(), backend = "server", late = false;
      var a = window.AbortController ? new AbortController() : null;
      if (a) aborts.push(a);
      var timer = a ? setTimeout(function () { late = true; try { a.abort(); } catch (e) {} }, cap) : null;
      function done(x) { clearTimeout(timer); var i = aborts.indexOf(a); if (i >= 0) aborts.splice(i, 1); x.ms = Date.now() - t0; return x; }
      return fetch("/api/voice/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: part, client: VOICE_CLIENT_ID }),   // this page's own reply slot (the server's listener key)
        signal: a ? a.signal : undefined,
      }).then(function (r) {
        if (!r.ok) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            throw new Error((j && j.error) || ("HTTP " + r.status));
          });
        }
        backend = r.headers.get("X-Voice-Backend") || "server";
        return r.arrayBuffer();
      }).then(function (buf) {
        return decode(ctx, buf);
      }).then(function (audio) {
        if (keep && audio) cache.set(key, audio);
        if (audio) remember(key, audio);
        if (audio) voice.rec.speakOkAt = Date.now();   // the voice is up (voiceTtsMayBeCold)
        var x = done({ audio: audio, backend: backend });
        // How long this voice takes per character: the next wait's budget (voiceSpeakWaitMs).
        if (audio && part.length) {
          var k = x.ms / part.length;
          voice.rec.speakMsPerChar = voice.rec.speakMsPerChar ? (voice.rec.speakMsPerChar + k) / 2 : k;
        }
        return x;
      }, function (err) {
        return done(late ? { error: "the server's voice took over " + cap / 1000 + " s", timeout: true }
                         : { error: String((err && err.message) || err) });
      });
    }
    // The context running → true; suspended or iOS-"interrupted" (another
    // app, a call, the recognizer had the mic): asked to resume, and waited
    // for up to VOICE_SPEAK_RESUME_MS — then false (the phone's voice).
    function running(ctx) {
      if (!ctx) return Promise.resolve(false);
      if (ctx.state === "running") return Promise.resolve(true);
      return new Promise(function (resolve) {
        var t = setTimeout(function () { resolve(ctx.state === "running"); }, VOICE_SPEAK_RESUME_MS);
        try {
          ctx.resume().then(function () { clearTimeout(t); resolve(ctx.state === "running"); },
                            function () { clearTimeout(t); resolve(false); });
        } catch (e) { clearTimeout(t); resolve(false); }
      });
    }
    function speak(text, opts) {
      var parts = voiceSpeakSentences(text), keep = !!(opts && opts.cache);
      if (!available() || !parts.length) return Promise.resolve();
      // One audio owner: a line still being said is cut, never talked over.
      if (owner) cancel();
      var ctx = voiceAudioCtx(), g = gen, mine = owner = {};
      function free() { if (owner === mine) owner = null; }
      return running(ctx).then(function (ok) {
        if (g !== gen) return;   // cancelled while the context woke
        if (!ok) {
          note(0, "", "AudioContext " + (ctx ? ctx.state : "missing") + " — tap the mic once; the phone's voice spoke");
          return phone.speak(text);
        }
        return said(ctx, parts, keep, g);
      }).then(free, free);
    }
    // The line's sentences, in order: each clip waited for at most
    // voiceSpeakWaitMs (learned per voice); past it — or after any clip that
    // timed out — the phone's voice says the rest of the line, at once and
    // in one go (no second wait, no voice flip-flopping). The clips still on
    // their way are not aborted: they land in memory (recent).
    function said(ctx, parts, keep, g) {
      var i = 0, t0 = Date.now(), first = 0, ahead = [], asked = 0;
      var cold = voiceTtsMayBeCold(voice.rec.speakOkAt, t0);
      var cap = cold ? VOICE_SPEAK_COLD_MAX_MS : VOICE_SPEAK_FETCH_MAX_MS;   // every clip of a cold line queues behind the start
      // The clips are asked for VOICE_SPEAK_AHEAD ahead of the one playing:
      // a voice that makes one at a time (the owner's Voice Lab: ~1.1 s a
      // request before the words) is never idle between sentences — the
      // next is made while this one plays, the one after queues behind it —
      // and a cancel wastes at most that many.
      function fill() { while (asked < parts.length && ahead.length < VOICE_SPEAK_AHEAD) ahead.push(fetchClip(ctx, parts[asked++], keep, cap)); }
      fill();
      return new Promise(function (resolve) {
        function next() {
          if (g !== gen || i >= parts.length) { resolve(); return; }
          var part = parts[i++], got = ahead.shift(), waitT = null;
          // A voice that may be cold (Voice Lab stopped while idle) starts on
          // this first clip: it is waited for as long as the request may
          // take, and past VOICE_STARTING_MS the strip says so.
          var starting = cold && i === 1;
          var wait = new Promise(function (res) {
            waitT = setTimeout(function () { res({ error: "the server's voice took too long", late: true }); },
                               starting ? cap : voiceSpeakWaitMs(part.length, voice.rec.speakMsPerChar));
          });
          if (starting) startingSoon(g);
          Promise.race([got, wait]).then(function (x) {
            clearTimeout(waitT);
            if (starting) startingEnd();
            if (g !== gen) { resolve(); return; }
            if (!first) first = Date.now() - t0;
            // 409 (turned off meanwhile), 502 (the backend), the network, a
            // clip that would not decode: the phone's voice says this one.
            note(x.ms || 0, x.backend, x.error, { first: first, parts: parts.length });
            if (x.late || x.timeout) {
              var rest = parts.slice(i - 1).join(" ");
              i = parts.length;
              phone.speak(rest).then(next, next);
              return;
            }
            fill();   // the next sentences are made while this one plays
            if (x.audio && !x.cached) voiceNodPrefetch(true);   // this voice works: make the confirmations
            // A clip that arrives while the owner is talking over the listen
            // waits for the pause (the phone's voice holds itself: PhoneTTS).
            var sound = function (go) {
              if (!go) { resolve(); return; }
              (x.audio ? play(ctx, x.audio) : phone.speak(part)).then(function (ok) {
                if (ok === false && g === gen) { phone.speak(part).then(next, next); return; }   // could not start: said all the same
                next();
              }, next);
            };
            if (x.audio) voiceSpeakWhenQuiet(function () { return g === gen; }, sound); else sound(true);
          });
        }
        next();
      });
    }
    // "Starting voice…" on the strip once the first clip of line `g` has
    // waited VOICE_STARTING_MS (a cached clip is back before then).
    var startT = null;
    function startingSoon(g) {
      clearTimeout(startT);
      startT = setTimeout(function () {
        if (g !== gen) return;
        voice.ttsStarting = true;
        voiceStripPaint();
      }, VOICE_STARTING_MS);
    }
    function startingEnd() {
      clearTimeout(startT);
      startT = null;
      if (!voice.ttsStarting) return;
      voice.ttsStarting = false;
      voiceStripPaint();
    }
    function cancel() {
      gen++;
      owner = null;
      startingEnd();
      aborts.splice(0).forEach(function (a) { try { a.abort(); } catch (e) {} });
      hush();
      phone.cancel();
    }
    // The texts' clips into the cache, one request at a time, quietly.
    function prefetch(texts) {
      var ctx = voiceAudioCtx();
      if (!ctx || ctx.state !== "running") return Promise.resolve(false);
      var parts = [];
      (texts || []).forEach(function (t) { voiceSpeakSentences(t).forEach(function (x) { if (parts.indexOf(x) < 0) parts.push(x); }); });
      return parts.reduce(function (p, part) {
        return p.then(function () { return fetchClip(ctx, part, true); });
      }, Promise.resolve()).then(function () { return true; });
    }
    // Sound is coming out now: a clip, or the phone's voice saying one.
    function audible() { return !!playing || (!!phone.audible && phone.audible()); }
    return { name: "server", available: available, prime: prime, speak: speak, cancel: cancel, voices: phone.voices,
             prefetch: prefetch, cached: function () { return cache.size; }, audible: audible };
  }
  // The voice a cached clip belongs to: the server's speech backend and
  // what it says of itself (its voice / model).
  function voiceTtsKey() {
    var r = (voice.cfg && voice.cfg.server_ready) || {};
    return String(r.tts_backend || "") + "|" + String(r.tts_detail || "");
  }
  // The confirmations made ahead, once, so the first "Sent." is as quick
  // as the rest: right after the gesture that unlocks audio for a voice
  // made on this machine or nearby (voiceTtsNearby); for any other host (it
  // may cost per line) only once a line it made has played.
  var voiceNodPre = { done: false };
  function voiceNodPrefetch(spoke) {
    var t = voice.tts;
    if (voiceNodPre.done || voice.prefs.confirm === false || !t || t.name !== "server" || !t.prefetch) return;
    if (!voice.audioCtx || voice.audioCtx.state !== "running") return;
    if (!spoke && !voiceTtsNearby()) return;
    voiceNodPre.done = true;
    t.prefetch(VOICE_NOD_LINES);
  }
  // A server voice that costs nothing per line: `local` / `system`, or any
  // host whose detail names a loopback or private address — "tts-1 (Donna)
  // at 127.0.0.1:8770", the owner's Voice Lab; a LAN or tailnet box. Pure.
  var VOICE_NEARBY_RE = /(?:^|[\s@\/])(?:127\.\d+\.\d+\.\d+|localhost|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+|\[::1\]|[\w-]+\.local|[\w.-]+\.ts\.net)(?=[\s:\/,;)]|$)/i;
  function voiceTtsNearby(ready) {
    var r = ready || (voice.cfg && voice.cfg.server_ready) || {};
    var b = String(r.tts_backend || "");
    return b === "local" || b === "system" || VOICE_NEARBY_RE.test(String(r.tts_detail || ""));
  }

  // Split for speaking: one chunk per sentence, long sentences cut at commas
  // past ~180 chars (some engines stop mid-way on long utterances).
  function sentenceChunks(text) {
    var s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s) return [];
    var out = [];
    // A sentence ends at . ! or ? (plus closing quotes) followed by a space
    // or the end — never inside a token: "note.txt", "v2.1" and "e.g." are
    // said whole, not as "note." "txt.".
    var pieces = [], start = 0;
    for (var i = 0; i < s.length; i++) {
      if (".!?".indexOf(s.charAt(i)) < 0) continue;
      var j = i + 1;
      while (j < s.length && ".!?\"')]".indexOf(s.charAt(j)) >= 0) j++;
      if (j >= s.length || s.charAt(j) === " ") { pieces.push(s.slice(start, j)); start = j; i = j - 1; }
    }
    if (start < s.length) pieces.push(s.slice(start));
    pieces.forEach(function (sent) { sentenceCut(sent, out); });
    return out;
  }
  // One sentence onto `out`, cut at a comma (else a space) past 180 chars.
  function sentenceCut(sent, out) {
    sent = String(sent || "").trim();
    while (sent.length > 180) {
      var cut = Math.max(sent.lastIndexOf(", ", 180), sent.lastIndexOf("; ", 180));
      if (cut < 40) cut = sent.lastIndexOf(" ", 180);
      if (cut < 40) cut = 180;
      out.push(sent.slice(0, cut + 1).trim());
      sent = sent.slice(cut + 1).trim();
    }
    if (sent) out.push(sent);
  }
  // Split for the server's voice, one request per piece so the first
  // sentence plays while the rest are made (ServerTTS.speak): a sentence
  // ends at . ? ! or ; (plus closing quotes) before a space or the end —
  // never inside a token ("3.5", "note.txt") nor after an abbreviation
  // ("e.g.", "i.e.", "U.S.", "Dr.", "etc."); a piece under
  // VOICE_SPEAK_MIN_CHARS joins the next (the last one, the one before) —
  // a two-word clip is all seams, and each request costs a voice its fixed
  // time (~1.1 s on Voice Lab) however short the words; one past 180
  // characters is cut at a comma as sentenceChunks cuts it.
  var VOICE_SPEAK_MIN_CHARS = 20;
  var VOICE_SPEAK_AHEAD = 2;      // ServerTTS: clips asked for ahead of the one playing
  var VOICE_SPEAK_KEEP = 8;       // ServerTTS: the last clips made, kept in memory (a line said again is not made again)
  var VOICE_SPEAK_FETCH_MAX_MS = 30000;   // one /api/voice/speak request's own cap
  var VOICE_SPEAK_RESUME_MS = 400;        // a suspended / interrupted AudioContext: waited for this long to resume
  var VOICE_SPEAK_WAIT_MIN_MS = 4000;     // voiceSpeakWaitMs: the silence a clip may cost while it is waited for, at least...
  var VOICE_SPEAK_WAIT_MAX_MS = 20000;    // ...and at most
  var VOICE_STARTING_MS = 1000;           // a cold voice's first clip not back in this: "Starting voice…" on the strip
  var VOICE_COLD_MS = 10 * 60 * 1000;     // a local voice host (Voice Lab) stops after this long without a request
  var VOICE_SPEAK_COLD_MAX_MS = 100000;   // a cold line's request cap: the server waits up to 90 s for a starting host (COLD_START_TIMEOUT)
  // Whether the server's voice may have to start for the next line: none made
  // on this page yet (lastOk 0), or the last one VOICE_COLD_MS ago or more —
  // then its clips may take VOICE_SPEAK_COLD_MAX_MS (Voice Lab starting and
  // loading its model: the server waits for it) and the first is waited
  // for that long, not voiceSpeakWaitMs. Pure.
  function voiceTtsMayBeCold(lastOk, now) {
    return !lastOk || now - lastOk >= VOICE_COLD_MS;
  }
  // How long a sentence's clip may be waited for (ms) before the phone's
  // voice says the rest of the line: 3× what this voice has taken per
  // character (msPerChar: ServerTTS learns it) plus a second, or — nothing
  // known yet — 4 s plus 0.1 s a character; held to 4..20 s. Pure.
  function voiceSpeakWaitMs(chars, msPerChar) {
    var n = Math.max(1, Number(chars) || 0), k = Number(msPerChar) || 0;
    var want = k > 0 ? 3 * k * n + 1000 : 4000 + 100 * n;
    return Math.min(VOICE_SPEAK_WAIT_MAX_MS, Math.max(VOICE_SPEAK_WAIT_MIN_MS, Math.round(want)));
  }
  var VOICE_ABBREV = /^(?:(?:[a-z]\.){2,}|(?:mr|mrs|ms|dr|st|vs|etc|approx|cf|jr|sr|no|fig)\.)$/i;
  function voiceSpeakSentences(text) {
    var s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s) return [];
    var pieces = [], start = 0;
    for (var i = 0; i < s.length; i++) {
      var c = s.charAt(i);
      if (".!?;".indexOf(c) < 0) continue;
      var j = i + 1;
      while (j < s.length && ".!?;\"')]".indexOf(s.charAt(j)) >= 0) j++;
      if (j < s.length && s.charAt(j) !== " ") continue;
      if (c === "." && VOICE_ABBREV.test(s.slice(s.lastIndexOf(" ", i) + 1, i + 1))) continue;
      pieces.push(s.slice(start, j).trim());
      start = j;
      i = j - 1;
    }
    if (start < s.length) pieces.push(s.slice(start).trim());
    var out = [], acc = "";
    pieces.forEach(function (p) {
      if (!p) return;
      acc = acc ? acc + " " + p : p;
      if (acc.length >= VOICE_SPEAK_MIN_CHARS) { sentenceCut(acc, out); acc = ""; }
    });
    if (acc) {
      if (out.length) { var last = out.pop(); sentenceCut(last + " " + acc, out); }
      else out.push(acc);
    }
    return out;
  }
  // Markdown → words a voice can say: no code, links, headings, bullets,
  // tables or emphasis marks.
  function stripMarkdown(text) {
    var s = String(text || "");
    s = s.replace(/```[\s\S]*?```/g, " ");
    s = s.replace(/`[^`\n]*`/g, " ");
    s = s.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");
    s = s.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
    s = s.replace(/https?:\/\/\S+/g, " ");
    s = s.replace(/^\s{0,3}#{1,6}\s+/gm, "");
    s = s.replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, "");
    s = s.replace(/^\s*>\s?/gm, "");
    s = s.replace(/^\s*\|.*\|\s*$/gm, " ");
    s = s.replace(/(\*{1,3}|_{1,3}|~~)(\S[^*_~]*?)\1/g, "$2");
    s = s.replace(/[*_#>|]+/g, " ");
    return s.replace(/\s+/g, " ").trim();
  }
  function endSentence(text) {
    var s = String(text || "").trim();
    return !s || /[.!?]$/.test(s) ? s : s + ".";
  }
  // sessionState's label as a voice says it ("Question" is a chip, not a sentence).
  function voiceStateWord(ss) {
    // A chip word that reads badly after "is" (voice_router.py _SPOKEN_LABEL).
    var says = { "Idle" /*w:state.idle*/: "idle", "Agent closed" /*w:state.offline*/: "closed", "Failed" /*w:state.failed*/: "stopped on a failed step" };
    if (ss.reason === "question") return "waiting on a question";
    if (ss.reason === "flight_you") {
      var yt = String(ss.label || "").replace(/^(asks you|needs you|wait for me|your turn|your step|you)(:\s*|$)/i, "");
      return "needs you" + (yt ? ": " + yt : "");
    }
    if (ss.reason === "flight_paused") return "p" + String(ss.label || "").slice(1) + ": you asked it to stop there";
    if (ss.reason === "precommit_failed") return "stuck on a failed pre-commit";
    if (ss.reason === "checks_failing") return "waiting on failing checks";
    if (ss.reason === "setup_failed") return "stuck on a failed setup";
    if (says[ss.label]) return says[ss.label];
    return String(ss.label || "").toLowerCase();
  }
  // "<name> is <state word>", or a Verify state's own sentence: its pills
  // ("Confirm verified", "Verify failed") are chips, not words after "is".
  // The router's _state_clause says the same.
  function voiceStateLine(name, ss, inst) {
    var hw = inst ? heldWords(inst, ss) : "";
    if (hw) return name + " is " + voiceStateWord(ss) + ", so its route is h" + hw.replace(/ · .*$/, "").slice(1);
    // "Login fix needs you: Approve the merge" — not "is needs you".
    if (ss.reason === "flight_you") return name + " " + voiceStateWord(ss);
    if (ss.reason === "verify_confirm") return name + " needs you to confirm it's verified";
    if (ss.reason === "verify_failed") return name + " failed its verify";
    if (ss.reason === "verify_blocked") return name + "'s verify is blocked";
    if (ss.tone === "verifying") return name + " is verifying its work";
    if (ss.tone === "verified") return name + " is verified";
    return name + " is " + voiceStateWord(ss);
  }
  function firstSentence(text) {
    var s = stripMarkdown(text);
    var m = /^(.*?[.!?])(?:\s|$)/.exec(s);
    var out = m ? m[1] : s;
    if (out.length > 220) out = out.slice(0, 217).replace(/\s+\S*$/, "") + "…";
    return out;
  }

  var voice = {
    state: "off",
    session: "",                 // the title voice is on for (== current while on)
    stt: null,
    tts: null,
    prefs: { rate: 1, voiceName: "", handsFree: false, ptt: "toggle", replies: "mine", wake: false, confirm: false, sounds: true },   // replies: off | mine | all; wake: listen for "MindFlock"; confirm: spoken confirmations (off: the owner heard them as echoes, 2026-10-28); sounds: the chimes
    dictated: false,             // a dictated phrase is in the box (since it was last emptied / sent)
    expectSay: null,             // the last prompt sent asked for a Say line (null: none sent here yet)
    lastPrompt: null,            // Diagnostics: {dictated, say} of that prompt
    lastRoute: "",               // Diagnostics: what /api/voice/route last said (or why it did not)
    dialogSeen: {},              // title → {id, at}: when this page first had that session's dialog (voiceDialogNote)
    dialogDone: {},              // title → the dialog id last answered there, while its rows may still carry it (voiceDialogAnswered)
    early: 0,                    // answers begun before their dialog was there, refused (voiceEarly)
    cfg: { stt: "phone", tts: "phone", approve_dialogs: true, loaded: false,
           server_ready: {}, backends: { stt: [], tts: [] }, system: null, say_all: null },
    sayAll: { synced: false, denied: false },   // the say-all marker: set from the pref once this load; a 403 said once
    audioCtx: null,              // the page's one AudioContext (voiceAudioCtx)
    rec: { mime: "", last: null, lastSpeak: null, speakOkAt: 0, resampler: "", chunk: null, trace: null, passMs: 0, endMs: 0, ends: [], finals: [] },   // Diagnostics: recorder type, last transcribe / speak, resampler, last stream chunk, last start-up trace, the stream's last pass (ms), /end's typical round trip (ms: the median of `ends`, the "over" budget), whether the last finals changed a word (`finals`: voiceFastStands)
    keepMs: VOICE_KEEP_STREAM_MS,   // how long the server recognizer keeps the microphone warm (tests shorten it)
    buzzAt: 0,                   // the last haptic cue (the listening buzz, the first-word tick)
    sttHinted: false,            // "server recognition isn't ready" said once
    sttFallback: false,          // the phone's recognizer failed for good: the server's for this page
    saved: null,                 // {session, on} from localStorage, for "Tap to resume voice"
    lastSay: { text: "", ts: 0 }, // never speak the same say twice
    asked: false,                // that say asked a question: "yes" / "no" answer it (voiceAsks)
    lastLine: "",                // "say that again": the last line said, as said
    heard: {},                   // Everything: title → the Say line read for its last turn (voiceTurnLine)
    heardAt: {},                 // title → when the listener last heard from / looked at it (ms): news is what ended after (voiceHeardAt)
    awaitAt: {},                 // title → when a prompt sent from here went to it, until its reply is read: that reply is news whatever came between
    newsFrom: Date.now(),        // the page loaded, voice turned on / the page came back (ms): nothing that ended before is news
    lastError: "",
    caption: "",                 // the loop's caption (voiceCaption): the ask sheet's mirror and Diagnostics read it; the strip shows one word
    quietUntil: 0,               // a moment's word on the strip until then (voiceStripNote: "Quiet.", "Heard nothing.")
    quietWord: "",
    quietTimer: null,
    pendingSay: null,            // a reply that arrived mid-dictation, spoken when idle
    box: null,                   // where dictation goes: null = the compose box; the ask sheet's field while it listens (vbox)
    guess: { box: null, typed: "" },   // the streamed phrase's guess: the box it is in and the end of that box's value it is (voiceGuessShow)
    dialog: null,
    dialogKey: "",               // the dialog id read out (or "none"), so a poll never re-reads it
    dialogTries: 0,
    dialogBusy: false,
    wake: null,
    wakeAsked: false,            // a screen wake lock is being granted (voiceWakeLock)
    events: null,
    eventsState: "off",
    eventsSeq: 0,
    bootId: "",                  // the server's boot id from hello: a change means "forget eventsSeq"
    eventsBackoff: 1000,
    eventsTimer: null,
    diagTimer: null,
    primed: false,
    armed: false,                // the ?voice=1 "Tap to hear" was offered
    resumeOffered: false,
    hearPending: null,
    deepLink: new URLSearchParams(location.search).get("voice") === "1",
    onEvent: null,               // set below; tests drive it with a frame
  };
  voice.stt = PhoneSTT();
  voice.tts = PhoneTTS();
  var voiceAdapters = { phoneStt: voice.stt, phoneTts: voice.tts, serverStt: null, serverTts: null };
  voiceAdapters.serverStt = ServerSTT();
  voiceAdapters.serverTts = ServerTTS(voice.tts);
  voice.levelOf = voiceLevelOf;       // the ring's math, pure (tests call it)
  voice.levelStep = voiceLevelStep;
  window.mfVoice = voice;

  // --- persistence (per browser; nothing else is stored) --------------------
  function voiceLoadPrefs() {
    try {
      var j = JSON.parse(localStorage.getItem(VOICE_STORE) || "{}");
      if (!j || typeof j !== "object") return;
      if (j.rate) voice.prefs.rate = Math.min(2, Math.max(0.5, Number(j.rate) || 1));
      if (typeof j.voiceName === "string") voice.prefs.voiceName = j.voiceName;
      voice.prefs.handsFree = !!j.handsFree;
      voice.prefs.ptt = j.ptt === "hold" ? "hold" : "toggle";
      voice.prefs.replies = voiceRepliesPref(j.replies);
      voice.prefs.wake = j.wake === true;
      // Stored as `nods` (was `confirm`, on by default, and every saved
      // copy carried true): the spoken confirmations are off unless
      // chosen since — the owner heard "Sent." after "over and out" as
      // an echo (2026-10-28).
      voice.prefs.confirm = j.nods === true;
      voice.prefs.sounds = j.sounds !== false;
      voice.saved = { session: String(j.session || ""), on: !!j.on };
    } catch (e) {}
  }
  // The Spoken replies setting from storage: an older page stored a boolean.
  function voiceRepliesPref(v) {
    if (v === false || v === "off") return "off";
    return v === "all" ? "all" : "mine";
  }
  function voicePersist() {
    try {
      localStorage.setItem(VOICE_STORE, JSON.stringify({
        session: voice.session,
        on: voice.state !== "off",
        rate: voice.prefs.rate,
        voiceName: voice.prefs.voiceName,
        handsFree: voice.prefs.handsFree,
        ptt: voice.prefs.ptt,
        replies: voice.prefs.replies,
        wake: voice.prefs.wake,
        nods: voice.prefs.confirm,
        sounds: voice.prefs.sounds,
      }));
    } catch (e) {}
  }

  // --- the strip, the mic, captions -----------------------------------------
  // The strip says ONE word and nothing else (the owner: "Listening or
  // Speaking and really nothing else"): "Listening…" while the mic listens,
  // "Speaking…" while a line is said, "Quiet." for VOICE_QUIET_CAPTION_MS
  // after a hush, else nothing (voiceStripWord). Never the words heard —
  // they are in the box already — nor the line being said, so nothing on
  // the strip grows or pops up as words are typed or a line plays. The
  // caption the voice loop keeps (voiceCaption: hints, the words so far,
  // the line) lives on in voice.caption for the ask sheet and Diagnostics.
  // VOICE_WORDS names the states for the ask sheet's mirror.
  var VOICE_WORDS = {
    idle: "Your turn", listening: "Listening…", sending: "Sending…",
    working: "Working…", speaking: "Speaking…", awaiting: "Listening…", dialog: "Needs you",
  };
  function voiceBtnState(s) {
    if (s === "off") return "off";
    if (s === "listening" || s === "awaiting" || s === "dialog") return "listening";
    if (s === "speaking") return "speaking";
    if (s === "working" || s === "sending") return "working";
    return "idle";
  }
  function voiceSetState(s, caption) {
    // Out of listening, however it ended (but "over", which listens on):
    // the stop chime. A line said over the listen (a stop's own
    // confirmation, queued just before) is over none now: no recorder to
    // deafen, no echo to take off the next listen's words.
    if (voiceIsListening() && s !== "listening" && s !== "awaiting" && s !== "dialog") {
      var p = voiceSpeech.playing;
      if (p && p.over) { p.over = false; voice.nodEcho = null; }
      voiceChime("stop");
    }
    voice.state = s;
    voiceBtn.dataset.state = voiceBtnState(s);
    voiceBtn.setAttribute("aria-label",
      s === "off" ? "Talk to this session" : s === "dialog" ? "Stop listening"
      : voiceIsListening() ? (voiceListen_.held ? "Release to keep it" : "Tap to keep it") : voiceTalkHint());
    if (caption !== undefined) voiceCaption(caption);
    voiceStripPaint();
    if (!voiceIsListening()) { voiceLevel(null); voiceGuessKeep(); }
    voiceCancelBtn.classList.toggle("hidden", s === "off" || s === "idle");
    if (!voiceSheet.classList.contains("hidden")) voiceOnToggle.checked = s !== "off";
    voiceStripSync();   // the strip takes terminal rows only when it has something
    askVoiceMirror();
    // Out of listening: the lines that waited for the mic go on.
    if (voiceSpeech.q.length && !voiceSpeech.playing && !voiceIsListening()) {
      clearTimeout(voiceSpeech.timer);
      voiceSpeech.timer = setTimeout(voiceSpeechPump, 0);
    }
    voiceWakeSync();   // the wake word's standby follows the state
  }
  // The loop's caption (a hint, the words so far, the line being said):
  // kept in voice.caption for the ask sheet's mirror and Diagnostics —
  // never drawn on the strip (voiceStripPaint draws its one word).
  function voiceCaption(text) {
    voice.caption = String(text || "");
    voiceStripPaint();
    askVoiceMirror();
  }
  // The strip's one word, pure: a moment's note first ("Quiet." after a
  // hush, "Heard nothing." after a listen that heard none), then
  // "Speaking…" while a line is said, "Listening…" while the mic listens,
  // "Sending…" for the moment a prompt is on its way (the radio word was
  // heard), else "". `paused`: the microphone is muted under the listen (a
  // call, Siri, another app: ServerSTT's paused()) — "Mic paused…", never
  // "Listening…" over a mic that hears nothing.
  function voiceStripWord(state, speaking, note, paused, holding, starting, warming) {
    if (note) return String(note);
    if (holding) return "Waiting for you…";   // a line held for the owner's pause (voiceSpeakWhenQuiet)
    if (speaking) return starting ? "Starting voice…" : "Speaking…";   // starting: a cold voice host on its first clip
    // warming: the server's recognition is loading for this phrase (nobody was listening: voiceSttLoading)
    if (state === "listening" || state === "awaiting" || state === "dialog") return paused ? "Mic paused…" : warming ? "Starting the mic…" : "Listening…";
    if (state === "sending") return "Sending…";
    return "";
  }
  // The server's recognition loading for the phrase being heard (its stream
  // opened with `loading`) — until a pass, the end, or a failure answers.
  function voiceSttLoading(on) {
    on = !!on;
    if (!!voice.sttLoading === on) return;
    voice.sttLoading = on;
    voiceStripPaint();
  }
  function voiceStripPaint() {
    var w = voiceStripWord(voice.state, !!voiceSpeech.playing || voice.state === "speaking", Date.now() < voice.quietUntil ? voice.quietWord : "",
                           !!(voice.stt && voice.stt.paused && voice.stt.paused()), !!voice.holding && !!voiceSpeech.playing,
                           !!voice.ttsStarting, !!voice.sttLoading);
    // Flock Home has no session on screen: name the one voice is with.
    if (w && flock.on && flock.state && flock.state.screen === "home" && voice.session) w = "Voice \u2192 " + nameOf(voice.session) + " \u00b7 " + w;
    if (voiceCaptionEl.textContent !== w) voiceCaptionEl.textContent = w;
    voiceStripSync();
  }
  // The strip is a row only while it has something to say: its one word,
  // Stop talking, Cancel, the "Tap to hear" button, an error. Voice on and
  // quiet ("Your turn"), it has nothing, and takes no row: a whole row for
  // the ⚙ alone was most of the time what voice cost the screen. The ⚙ is on
  // the key bar instead, shown while voice is on. The terminal re-fits only
  // when the strip actually comes or goes.
  function voiceStripSync() {
    var off = voice.state === "off";
    voiceGearBtn.classList.toggle("hidden", off);
    // "Tap to hear …" is not the strip's: it is a chip in the message row
    // (moved there below), so a reply waiting to be heard takes no row
    // from the output — the strip comes only with something to say.
    var show = !(off && !voice.hearPending && !voiceSpeech.playing) && !!(
      voiceCaptionEl.textContent ||
      !voiceHushBtn.classList.contains("hidden") ||
      !voiceCancelBtn.classList.contains("hidden") ||
      !voiceErrEl.classList.contains("hidden"));
    if (voiceStrip.classList.contains("hidden") === !show) return;
    voiceStrip.classList.toggle("hidden", !show);
    fitSoon();   // the strip takes terminal rows
  }
  // A moment's word on the strip, VOICE_QUIET_CAPTION_MS long: the cue
  // that something ended — "Quiet." after a hush, "Heard nothing." when a
  // listening window closed without a word.
  function voiceStripNote(word, ms) {
    ms = ms > 0 ? ms : VOICE_QUIET_CAPTION_MS;
    voice.quietWord = String(word || "");
    voice.quietUntil = Date.now() + ms;
    voiceCaption(voice.quietWord);
    clearTimeout(voice.quietTimer);
    voice.quietTimer = setTimeout(voiceStripPaint, ms + 20);
  }
  function voiceQuiet() { voiceStripNote("Quiet."); }
  function voiceError(msg) {
    voice.lastError = msg || "";
    voiceErrEl.textContent = msg || "";
    if (voiceErrEl.classList.contains("hidden") === !msg) return;
    voiceErrEl.classList.toggle("hidden", !msg);
    voiceStripSync();
    fitSoon();   // the line takes terminal rows, as the strip does
  }
  function voiceIsListening() {
    return voice.state === "listening" || voice.state === "awaiting" || voice.state === "dialog";
  }
  // The box dictation fills: the compose box, or the ask sheet's answer
  // field while its mic listens (voice.box). Only the compose box autosizes.
  function vbox() { return voice.box || composeEl; }
  function vboxSized() { if (vbox() === composeEl) autosizeCompose(); }
  // The gesture, named: what starts talking, and what ends it (keeping the words).
  function voiceTalkHint() { return voice.prefs.ptt === "hold" ? "Hold the mic to talk" : "Tap to talk"; }
  function voiceDictHint() { return voiceListen_.held ? voiceHintHold() : voiceHintTap(); }
  // The hints name the radio words the owner has (voiceSaid: the first of
  // each kind, as GET /api/voice says them).
  function voiceHintTap() {
    return "Say " + voiceSaid("send") + " to send, " + voiceSaid("end") + " to stop, " + voiceSaid("clear") + " to start over";
  }
  function voiceHintHold() { return "Release to keep it; say " + voiceSaid("send") + " to send"; }
  function voiceKept() { return "In the box — say " + voiceSaid("send") + ", or tap Send"; }
  // The level meter under the strip and the ring round the mic (the ask
  // sheet's too) while the server adapter records: v is the latest block's
  // level (voiceLevelOf, 0..1); null hides the meter and drops the ring.
  // A requestAnimationFrame loop eases the shown level toward it
  // (voiceLevelStep: up fast, down slower) and writes ONE value, --pick
  // (voicePickup's step: 0 / 0.5 / 1), only when the step changes: the
  // ring is still — a thin ring whose opacity alone eases between three
  // steps (the CSS's 150 ms transition), never a scale or a halo that bounces with the voice. The
  // meter shows only while the ⚙ sheet is open (Diagnostics). It runs only
  // while there is a level to show. ring: the ring alone, never the meter
  // (the wake word's standby).
  var voiceRing = { shown: 0, target: 0, at: 0, raf: 0, painted: "", hearing: false };
  function voiceLevel(v, ring) {
    var R = voiceRing;
    if (v === null || v === undefined || v < 0) {
      if (!voiceLevelEl.classList.contains("hidden")) { voiceLevelEl.classList.add("hidden"); fitSoon(); }
      if (R.raf) { cancelAnimationFrame(R.raf); R.raf = 0; }
      R.shown = R.target = 0;
      voiceRingPaint(0);
      return;
    }
    if (!ring && voiceLevelEl.classList.contains("hidden") && !voiceSheet.classList.contains("hidden")) voiceLevelEl.classList.remove("hidden");
    R.target = Math.min(1, Math.max(0, Number(v) || 0));
    if (!R.raf && window.requestAnimationFrame) { R.at = Date.now(); R.raf = requestAnimationFrame(voiceRingFrame); }
  }
  function voiceRingFrame() {
    var R = voiceRing, now = Date.now();
    R.raf = 0;
    R.shown = voiceLevelStep(R.shown, R.target, now - R.at);
    R.at = now;
    if (R.shown < 0.005 && R.target === 0) R.shown = 0;
    voiceRingPaint(R.shown);
    if (R.shown > 0 || R.target > 0) R.raf = requestAnimationFrame(voiceRingFrame);
  }
  // --pick on the mic, the ask sheet's mic and the meter (the bar inherits
  // it); data-hearing while it hears a voice (step 1 or 2). Written only
  // when the step changes.
  function voiceRingPaint(v) {
    var R = voiceRing, step = voicePickup(v), s = ["0", "0.5", "1"][step], hearing = step > 0;
    if (s !== R.painted) {
      R.painted = s;
      [voiceBtn, voiceLevelEl, askMicBtn].forEach(function (el) { if (el) el.style.setProperty("--pick", s); });
    }
    if (hearing !== R.hearing) {
      R.hearing = hearing;
      [voiceBtn, askMicBtn].forEach(function (el) { if (el) el.toggleAttribute("data-hearing", hearing); });
    }
  }
  // A phrase's first word (the server adapter's onSpeech): a short tick on
  // Android — not when the listening buzz has just gone (two in a row read
  // as one long buzz, and that one already said "go").
  var VOICE_TICK_GAP_MS = 700;
  function voiceSpeechTick() {
    if (!ANDROID || !navigator.vibrate || Date.now() - voice.buzzAt < VOICE_TICK_GAP_MS) return;
    voice.buzzAt = Date.now();
    try { navigator.vibrate(12); } catch (e) {}
  }
  // The tap on the mic or the strip while a DIALOG is listening: a clip being
  // recorded is finished and transcribed first (its words count), then
  // listening stops.
  function voiceListenDone() {
    var s = voice.stt;
    voiceListen_.cont = false;
    // stopAfter first: the recorder carries no next phrase for a listen that ends.
    if (s.finish && s.active() && !(s.pending && s.pending())) {
      voiceListen_.stopAfter = true;
      if (s.finish()) return;
      voiceListen_.stopAfter = false;
    }
    voiceListenStop();
  }
  // Listening ends with words in the box but no "over" (the silence stop):
  // nothing is sent, nothing is lost — Send sends them, the mic goes on
  // adding to them.
  function voiceListenStop() {
    voiceListen_.until = 0;
    voiceListen_.cont = false;
    voiceListen_.stopAfter = false;
    voiceListen_.overAfter = false;
    voiceListen_.sendTapped = false;
    voiceIdle(vbox().value.trim() ? "Kept, not sent — Send sends it, or tap the mic to go on" : undefined);
  }
  // A stop phrase or the push-to-talk gesture: listening stops, the words
  // stay in the box, nothing is sent — "over" or the Send button sends.
  function voiceListenKept() {
    voiceListen_.until = 0;
    voiceListen_.cont = false;
    voiceListen_.stopAfter = false;
    voiceListen_.overAfter = false;
    voiceListen_.sendTapped = false;
    voiceIdle(vbox().value.trim() ? voiceKept() : undefined);
  }
  // Push to talk ends a prompt, the words kept: the second tap (toggle),
  // letting go (hold). What was said is still on its way — the phone's last
  // phrase (end(): the recognizer hands it over, VOICE_OVER_WAIT_MS at
  // most), a server clip being transcribed (pending(), however long it
  // takes), a route answer — so listening stops once nothing more is
  // coming, the words in the box, unsent (a late "over" still sends).
  function voiceListenOver() {
    var L = voiceListen_, s = voice.stt;
    if (L.mode === "dialog") { voiceListenDone(); return; }
    L.overAfter = true;
    L.missed = "";               // only a phrase that ends from here on counts (voiceListenFlush)
    L.cont = false;
    L.until = 0;                 // no more restarts
    L.overBy = Date.now() + VOICE_OVER_WAIT_MS;
    if (s.active() && !(s.pending && s.pending())) {
      if (s.finish) s.finish(); else if (s.end) s.end();
    }
    voiceListenFlushSoon();
  }
  function voiceListenFlushSoon() {
    var L = voiceListen_, s = voice.stt;
    clearTimeout(L.timer);
    if (!voiceIsListening() || !L.overAfter) return;
    if (L.routing || (s.pending && s.pending()) || (s.active() && Date.now() < L.overBy)) {
      L.timer = setTimeout(voiceListenFlushSoon, 100);
      return;
    }
    voiceListenFlush();
  }
  // The words are in: stop, keep them. Never a send — unless Send was
  // tapped while they were on their way (voiceTakesSend): then they go.
  // Unless they never came (whisper did not write the last phrase,
  // voiceMissed): nothing is sent — what is in the box stays — and the
  // strip says why.
  function voiceListenFlush() {
    var L = voiceListen_, send = L.sendTapped, missed = L.missed;
    L.overAfter = false;
    L.sendTapped = false;
    L.missed = "";
    clearTimeout(L.timer);
    voice.stt.stop();
    if (missed) { voiceListenKept(); voiceMissedNote(missed, send); return; }
    if (send && vbox().value.trim()) { voiceSend(vbox().value); return; }
    voiceListenKept();
  }
  // A phrase whisper did not write (the server's `final_missed`: "off",
  // "skipped", "failed", "timeout", "empty"): Moonshine detects, whisper
  // writes — its words are never typed — so the person is told to say it
  // again (voiceMissedLine); the reason is kept for voiceListenFlush.
  // "off" is a setting, not a miss: it stays on the error line.
  function voiceMissed(why, sending) {
    voiceListen_.missed = String(why || "failed");
    voiceMissedNote(why, sending);
  }
  function voiceMissedNote(why, sending) {
    var line = voiceMissedLine(why, sending);
    if (why === "off") voiceError(line);
    voiceStripNote(line, VOICE_MISSED_CAPTION_MS);
  }
  function voiceIdle(caption) {
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    if (voice.state === "off") return;
    voiceSetState("idle", caption === undefined ? voiceTalkHint() : caption);
    if (voice.pendingSay) {
      var p = voice.pendingSay;
      voice.pendingSay = null;
      voiceReply(p);
    }
  }

  // --- speaking: one voice at a time ------------------------------------------
  // speakLine QUEUES a line; the queue says one at a time, in arrival
  // order, so two sessions never talk over each other. The promise resolves
  // true once the line has been said — false when it never was (then the
  // caller does nothing): Cancel, voice off and the hidden page drop every
  // line (voiceSpeechStop(true)); a tap on the mic or a move to another
  // session stops the line being said and drops the conversation's queued
  // lines, while the lines beside it wait (voiceSpeechStop(false)); a hand
  // on the ask sheet drops the lines about the ask shown, others wait
  // (voiceSpeechStopFor); the mic while a line is said cuts it before it
  // listens (voiceBargeIn); "stop talking" drops them all, the mic going
  // on (voiceHush); a line older than VOICE_LINE_MAX_AGE_MS when its turn
  // comes is dropped.
  //   keepState  a line BESIDE the conversation ("Sent to X.", the ack,
  //              another session's ask or turn): the strip keeps its state
  //   title      the session the line is about: its name goes first when
  //              the phone is on another one (voiceLineText)
  //   reply      a session's reply: it opens with where it is from when that
  //              is not obvious (voiceReplyText), and once said the listener
  //              has heard that session (voiceHeardNow)
  // Recognition is stopped while a line is said (the phone must not
  // transcribe its own voice) and the queue holds while the mic listens.
  var voiceSpeakSeq = 0;   // bumped by every stop: a conversation line queued before it is not said
  var voiceSpeech = { q: [], playing: null, drained: [], timer: null };
  voice.speech = voiceSpeech;   // tests read the queue
  // at: when the line came to be (default now) — a turn replayed after a
  // reconnect is as old as its frame, so the age rule can drop it.
  function speakLine(text, keepState, title, at, reply) {
    text = String(text || "").trim();
    if (!text) return Promise.resolve(true);
    var bg = !!keepState || voice.state === "off";
    if (!bg && !(voiceIsListening() && voiceListen_.cont)) {   // continuous: said over the listen
      clearTimeout(voiceListen_.timer);
      voice.stt.stop();
      voiceSetState("speaking");
    }
    return new Promise(function (resolve) {
      voiceSpeech.q.push({ text: text, title: String(title || ""), at: Math.min(Date.now(), Number(at) || Date.now()), bg: bg, seq: voiceSpeakSeq, reply: !!reply && !!title, resolve: resolve });
      voiceSpeechPump();
    });
  }
  // The queue's next step, pure: {next: the line to say now (or null),
  // drop: the lines too old to say}. Strict arrival order; nothing while a
  // line is playing; while the mic listens (o.hold) only a confirmation
  // (line.nod — they queue at the front, voiceNod); a line older
  // than o.maxAge (a confirmation: o.nodAge) when its turn comes is
  // dropped, never said late.
  function voiceQueueStep(q, now, o) {
    var drop = [];
    if (o.playing) return { next: null, drop: drop };
    for (var i = 0; i < q.length; i++) {
      if (o.hold && !q[i].nod) break;
      if (now - q[i].at > (q[i].nod ? o.nodAge || VOICE_NOD_MAX_AGE_MS : o.maxAge)) { drop.push(q[i]); continue; }
      return { next: q[i], drop: drop };
    }
    return { next: null, drop: drop };
  }
  // A queued line as said, pure: the session's name first when the line is
  // about another session than `here` (and does not start with the name
  // already); the phone's own session, and a line about none, bare.
  function voiceLineText(line, here, name) {
    var text = String(line.text || "").trim();
    if (!line.title || line.title === here) return text;
    var n = String(name(line.title) || line.title);
    return voiceNorm(text).indexOf(voiceNorm(n)) === 0 ? text : n + ": " + text;
  }
  function voiceSpeechTake(line) {
    var i = voiceSpeech.q.indexOf(line);
    if (i >= 0) voiceSpeech.q.splice(i, 1);
  }
  function voiceSpeechPump() {
    var S = voiceSpeech;
    clearTimeout(S.timer);
    // Continuous listening holds the queue only mid-sentence (voiceMidPhrase):
    // a line plays in the quiet, over the listen, the recorder deaf for it.
    var mid = voiceIsListening() && voiceListen_.cont && voiceMidPhrase();
    var hold = voiceIsListening() && (!voiceListen_.cont || mid);
    var step = voiceQueueStep(S.q, Date.now(), { playing: !!S.playing, hold: hold, maxAge: VOICE_LINE_MAX_AGE_MS, nodAge: VOICE_NOD_MAX_AGE_MS });
    if (mid && S.q.length && !S.playing) S.timer = setTimeout(voiceSpeechPump, VOICE_MID_QUIET_MS);
    step.drop.forEach(function (x) {
      voiceSpeechTake(x);
      try { console.debug("mindflock voice: dropped a line older than " + VOICE_LINE_MAX_AGE_MS / 1000 + " s:", x.text); } catch (e) {}
      x.resolve(false);
    });
    var line = step.next;
    // A chime held for the lines said (voiceChime): after the last
    // confirmation in a row, and the next line waits for it to be over.
    if (!S.playing && voice.chimeWait && !(line && line.nod) && voiceChimeFlush() && line) {
      clearTimeout(S.timer);
      S.timer = setTimeout(voiceSpeechPump, VOICE_CHIME_MS);
      return;
    }
    if (!line) {
      if (!S.playing && !S.q.length) voiceSpeechDrained();
      return;
    }
    voiceSpeechTake(line);
    if (!line.bg && line.seq !== voiceSpeakSeq) { line.resolve(false); voiceSpeechPump(); return; }
    S.playing = line;
    voiceHushShow();
    var tok = line.tok = (line.tok || 0) + 1;   // a line stopped and said again: the old play's end is not this one's
    line.sounded = false;   // not yet (voiceClipEnded): a line said again starts unsounded
    var said = line.reply ? voiceReplyText(line) : voiceLineText(line, current, nameOf);
    if (line.reply) voiceHeardNow(line.title);
    voice.lastLine = said;
    if ((line.over = voiceIsListening())) {
      // A confirmation, or any line in continuous listening, is said over a
      // listen that goes on: the recorder is deaf meanwhile (voiceMicMuted),
      // never stopped, the caption kept.
      voice.nodEcho = { text: voiceNorm(said), until: 0 };
    } else {
      clearTimeout(voiceListen_.timer);
      voice.stt.stop();
      if (!line.nod) voiceCaption(said);   // a nod keeps the caption it confirms ("In the box — …")
    }
    // Chrome swallows a speak() issued in the same tick as a cancel().
    setTimeout(function () {
      if (S.playing !== line || line.tok !== tok) return;
      var end = function () { voiceSpeechEnd(line, tok); };
      voice.tts.speak(said, line.nod ? { cache: true } : undefined).then(end, end);
    }, 60);
  }
  function voiceSpeechEnd(line, tok) {
    var S = voiceSpeech;
    if (S.playing !== line || line.tok !== tok) return;
    S.playing = null;
    if (line.over) {
      voice.lineEndAt = Date.now();
      voice.micMuteUntil = Date.now() + VOICE_NOD_MUTE_MS;
      if (voice.nodEcho) voice.nodEcho.until = Date.now() + VOICE_NOD_ECHO_MS;
    }
    voiceHushShow();
    line.resolve(true);
    // After the caller's own next step (a listen, idle), which runs first;
    // a held chime goes then (voiceSpeechPump).
    clearTimeout(S.timer);
    S.timer = setTimeout(voiceSpeechPump, 0);
  }
  // all: every line goes. Else the line being said stops and the
  // conversation's queued lines go; a line beside it (one that was being
  // said too) waits for its turn again.
  function voiceSpeechStop(all) {
    var S = voiceSpeech, p = S.playing;
    voiceSpeakSeq++;
    S.playing = null;
    S.drained = [];
    voice.chimeWait = "";   // the line it waited for is cut: never a chime later, out of place
    voice.tts.cancel();
    var keep = [];
    S.q.forEach(function (x) { if (all || !x.bg) x.resolve(false); else keep.push(x); });
    if (p && p.bg && !all) keep.unshift(p); else if (p) p.resolve(false);
    S.q = keep;
    clearTimeout(S.timer);
    if (keep.length) S.timer = setTimeout(voiceSpeechPump, 0);
    voiceHushShow();
  }
  // Pure: is this queued line about `title`? Its own lines, and the
  // conversation's (not beside it) while voice is on that session.
  function voiceLineAbout(line, title, session) {
    return !!title && (line.title === title || (!line.bg && session === title));
  }
  // The lines about one session go — the one being said stops, the queued
  // ones are dropped; every other line keeps its place. True when a line
  // was being said (and was cut).
  function voiceSpeechStopFor(title) {
    var S = voiceSpeech, p = S.playing, cut = false;
    if (title && title === voice.session) voiceSpeakSeq++;   // a listen waiting on the queue is not this one's now
    var keep = [];
    S.q.forEach(function (x) { if (voiceLineAbout(x, title, voice.session)) x.resolve(false); else keep.push(x); });
    S.q = keep;
    if (p && voiceLineAbout(p, title, voice.session)) {
      cut = true;
      S.playing = null;
      voice.tts.cancel();
      p.resolve(false);
      clearTimeout(S.timer);
      S.timer = setTimeout(voiceSpeechPump, 0);
    }
    voiceHushShow();
    return cut;
  }
  // "Stop talking" in the strip while a line is being said — with voice
  // off too (Everything reads every session): then the strip shows for it.
  function voiceHushShow() {
    var on = !!voiceSpeech.playing;
    voiceWakeSpeaking(on);
    voiceStripPaint();
    if (voiceHushBtn.classList.contains("hidden") === !on) return;
    voiceHushBtn.classList.toggle("hidden", !on);
    voiceStripSync();
  }
  // "Stop talking" (said — the router's kind hush, or the local table — or
  // the strip's button, or a tap on the strip while it talks): what is
  // being said stops and every queued line goes, nothing is said instead,
  // and a mic that is listening goes on listening. The ack waits no more.
  function voiceHush() {
    voiceSpeechStop(true);
    voiceAckStop();
    if (voice.state === "off") return;
    if (voice.state === "speaking") voiceIdle();
    voiceQuiet();
  }
  // Barge-in: the mic (or a hold) while a line is being said. The speaker
  // is cut BEFORE the mic opens, the lines about that line's session (or
  // `title`'s: the ask sheet's) go, and the listen that follows opens
  // VOICE_BARGE_MUTE_MS later, so the phone does not hear its own voice's
  // tail. False when nothing was being said.
  function voiceBargeIn(title) {
    var p = voiceSpeech.playing;
    if (!p) return false;
    voice.chimeWait = "";   // the mic opens next: its own chime, not a held stop's
    voiceSpeechStopFor(title || p.title || voice.session);
    if (voiceSpeech.playing === p) {   // a line about something else: cut too, not said again
      voiceSpeech.playing = null;
      voice.tts.cancel();
      p.resolve(false);
    }
    voiceListen_.muteUntil = Date.now() + VOICE_BARGE_MUTE_MS;
    voiceHushShow();
    return true;
  }
  // The chimes, from the page's AudioContext (no asset), under prefs.sounds
  // (on by default): "start" — two rising tones, ~120 ms — whenever the
  // mic starts listening; "stop" — two falling, ~140 ms, softer — whenever
  // it stops (voiceSetState). The recorder skips them (voiceMicMuted). A
  // reply being said holds a chime until it is over; the stop chime waits
  // for a confirmation too ("Over and out." is queued first, the chime after
  // it, never over it) — the queue plays it once the last one is said
  // (voiceSpeechPump), the next line VOICE_CHIME_MS after it.
  var VOICE_CHIMES = {
    start: { tones: [[660, 0], [990, 0.06]], gain: 0.25, len: 0.06 },
    stop: { tones: [[880, 0], [660, 0.07]], gain: 0.16, len: 0.07 },
    done: { tones: [[990, 0]], gain: 0.12, len: 0.05 },   // a voice action done (a scroll, an interrupt): no words
  };
  var VOICE_CHIME_MS = 230;   // a chime and the audio engine's latency: the recorder skips this long
  // A context not running yet (the tap's resume() is still on its way; iOS
  // "interrupted" while its recognizer held the mic): the chime waits for the
  // resume, up to this long — later than that it would sound like a stray beep.
  var VOICE_CHIME_LATE_MS = 400;
  // The stop chime on the phone's own recognizer waits this long (s): Android
  // hands the audio back a beat after the recognizer ends, and a tone started
  // inside that beat is swallowed.
  var VOICE_CHIME_STOP_GAP_S = 0.12;
  function voiceChime(kind) {
    var c = VOICE_CHIMES[kind];
    if (!c || voice.prefs.sounds === false) return false;
    var p = voiceSpeech.playing;
    if (p && (!p.nod || kind === "stop")) { voice.chimeWait = kind; return false; }
    var ctx = voice.audioCtx;
    if (!ctx) return false;
    var gap = kind === "stop" && voice.stt && voice.stt.name === "phone" ? VOICE_CHIME_STOP_GAP_S : 0;
    var last = c.tones[c.tones.length - 1][1] + c.len;
    function play() {
      var t = ctx.currentTime + gap;
      c.tones.forEach(function (n) {
        var o = ctx.createOscillator(), g = ctx.createGain(), at = t + n[1];
        o.type = "sine";
        o.frequency.value = n[0];
        g.gain.setValueAtTime(0.0001, at);
        g.gain.exponentialRampToValueAtTime(c.gain, at + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, at + c.len);
        o.connect(g);
        g.connect(ctx.destination);
        o.start(at);
        o.stop(at + c.len + 0.005);
      });
      voice.micMuteUntil = Math.max(voice.micMuteUntil || 0, Date.now() + VOICE_CHIME_MS);
      voice.chimes = voice.chimes || { start: 0, stop: 0 };
      voice.chimes[kind] = (voice.chimes[kind] || 0) + 1;
    }
    try {
      if (ctx.state === "running") {
        play();
        // When the tones are out: the phone's recognizer starts after it (voiceListen).
        voice.chimeEnd = Date.now() + Math.round((gap + last) * 1000) + 40;
        return true;
      }
      var asked = Date.now();
      voice.chimeEnd = asked + VOICE_CHIME_LATE_MS + Math.round((gap + last) * 1000);
      ctx.resume().then(function () {
        if (ctx.state === "running" && Date.now() - asked <= VOICE_CHIME_LATE_MS) {
          try { play(); } catch (e) {}
        }
      }, function () {});
      return true;
    } catch (e) { return false; }
  }
  voice.nod = function (t) { return voiceNod(t); };          // tests drive these
  voice.nodPre = voiceNodPre;
  voice.nodPrefetch = function (spoke) { voiceNodPrefetch(spoke); };
  voice.micMuted = function () { return voiceMicMuted(); };
  voice.chime = function (k) { return voiceChime(k); };
  voice.speakLine = function (t) { return speakLine(t); };
  // A listen of `mode` NOW, over whatever is going on — as the ask sheet's
  // mic starts a dialog's (askListenFor); `d`: the dialog it answers.
  voice.listenFor = function (mode, ms, d) {
    if (d) { voice.dialog = d; voice.dialogKey = String(d.id); voice.dialogTries = 0; }
    voiceListen(mode, ms || VOICE_DIALOG_MS);
  };
  // A chime held while a line was said: now. True when it played.
  function voiceChimeFlush() {
    var k = voice.chimeWait;
    voice.chimeWait = "";
    return !!k && voiceChime(k);
  }
  // A nod: the spoken confirmation of what the owner just did by voice — "Sent.",
  // "Sent. Over and out.", "Cleared." — under prefs.confirm
  // (on by default; Spoken replies off does not silence it: it is about
  // the owner's action, not the agent's reply). One voice still: it goes
  // through the queue, but at its FRONT (after the confirmations already
  // there), said even while the mic listens — the recorder deaf for it
  // (voiceMicMuted), the listen going on — and dropped once
  // VOICE_NOD_MAX_AGE_MS old. The server voice's clip is cached per
  // voice (ServerTTS: cache), so a slow voice says the second one at once.
  function voiceNod(text) {
    if (voice.prefs.confirm === false || voice.state === "off" || !text) return Promise.resolve(false);
    var S = voiceSpeech;
    return new Promise(function (resolve) {
      var line = { text: text, title: "", at: Date.now(), bg: true, nod: true, seq: voiceSpeakSeq, resolve: resolve };
      var i = 0;
      while (i < S.q.length && S.q[i].nod) i++;
      S.q.splice(i, 0, line);
      voiceSpeechPump();
    });
  }
  // The recorder is deaf while a confirmation plays over the listen
  // (voiceMicDeaf: its blocks are skipped — a phrase in progress is not
  // ended, nothing of the phone's own voice is uploaded), and for
  // VOICE_NOD_MUTE_MS after it, a chime's VOICE_CHIME_MS, a barge-in's
  // VOICE_BARGE_MUTE_MS, no word may START (voiceMicMuted: the audio is
  // kept, the detector sits it out — ServerSTT's onaudioprocess).
  // Deaf only while the line is AUDIBLE (voiceTtsAudible): the server
  // voice's fetch before its first sound, and the gap while the next
  // sentence is made, are heard as any other moment.
  function voiceMicDeaf() {
    var p = voiceSpeech.playing;
    return !!(p && p.over) && voiceTtsAudible();
  }
  // A clip (a sentence) stopped sounding: its echo's tail is no word's start
  // (the audio is kept: voiceMicMuted), for VOICE_NOD_MUTE_MS.
  function voiceClipEnded() {
    voice.micMuteUntil = Math.max(voice.micMuteUntil || 0, Date.now() + VOICE_NOD_MUTE_MS);
    if (voiceSpeech.playing) voiceSpeech.playing.sounded = true;
  }
  // Is the page's voice making sound now? An adapter that cannot say: yes.
  function voiceTtsAudible() {
    var t = voice.tts;
    return !t || typeof t.audible !== "function" || !!t.audible();
  }
  function voiceMicMuted(grace) {
    return voiceMicDeaf() || Date.now() < (voice.micMuteUntil || 0) + (grace || 0);
  }
  // The phone's own recognizer cannot be deafened: what it reports while a
  // line plays over the listen (and VOICE_NOD_MUTE_MS after) is the line —
  // dropped; a nod heard a little later still is voiceEchoStrip's.
  function voiceEchoing() {
    var p = voiceSpeech.playing;
    if (voice.stt.name !== "phone") return false;
    // Once it has SOUNDED (its first clip or sentence; the gaps between its
    // sentences carry their echo): a line still being made, or held for the
    // owner's pause (voiceSpeakWhenQuiet), is silent — what the recognizer
    // hears before its first sound is the owner.
    if (p && p.over && (p.sounded || voiceTtsAudible() || Date.now() < (voice.micMuteUntil || 0))) return true;
    return Date.now() < (voice.lineEndAt || 0) + VOICE_NOD_MUTE_MS;
  }
  // Continuous listening: is the owner mid-sentence? Words in the last
  // VOICE_MID_WORDS_MS and a voice in the last VOICE_MID_QUIET_MS (the
  // server recorder's level; the phone's recognizer has only its words).
  // The phone's recognizer has no level, only its words — and they come in
  // bursts with gaps of a few hundred ms mid-sentence: its quiet is
  // VOICE_MID_QUIET_PHONE_MS since the last word, so a breath is not a pause.
  function voiceMidPhrase() {
    var now = Date.now(), w = voice.wordAt || 0;
    if (now - w >= VOICE_MID_WORDS_MS) return false;
    var phone = voice.stt.name === "phone";
    var loud = phone ? w : Math.max(voice.loudAt || 0, 0);
    return now - loud < (phone ? VOICE_MID_QUIET_PHONE_MS : VOICE_MID_QUIET_MS);
  }
  // A line said over the listen is about to make SOUND (a clip back from
  // the server's voice — 1.4 to 20 s after its turn began — or the phone's
  // voice starting a sentence) while the owner is talking: the server
  // recorder's voice in the last VOICE_MID_QUIET_MS (its level: the first
  // syllable counts, before any word is transcribed), or the phone
  // recognizer's word in the last VOICE_MID_QUIET_PHONE_MS. Sound now would
  // deafen the recorder mid-word (voiceMicDeaf), so it waits for the pause.
  function voiceSpeakHeld() {
    var p = voiceSpeech.playing;
    if (!p || !p.over || !voiceIsListening()) return false;
    var now = Date.now();
    if (voice.stt.name === "phone") return now - (voice.wordAt || 0) < VOICE_MID_QUIET_PHONE_MS;
    return now - (voice.loudAt || 0) < VOICE_MID_QUIET_MS;
  }
  // go(true) the moment the line may sound (at once, synchronously, when
  // nobody is talking over it); held, it is asked every VOICE_HOLD_POLL_MS
  // until the pause — at most VOICE_HOLD_MAX_MS for one sentence and
  // VOICE_HOLD_REPLY_MS for all of the line's sentences together (the
  // line's holdLeft): a room that never goes quiet (traffic, a TV the level
  // reads as a voice) gets the reply three seconds late, not ten seconds
  // per sentence. While it holds the strip says "Waiting for you…", not
  // "Speaking…" (voice.holding). go(false) when alive() says the line was
  // cut meanwhile. voice.rec.held: how many sounds waited, the last wait,
  // and how many waits ran out (capped).
  function voiceSpeakWhenQuiet(alive, go) {
    var line = voiceSpeech.playing;
    if (line && line.holdLeft === undefined) line.holdLeft = VOICE_HOLD_REPLY_MS;
    var left = line ? Math.min(VOICE_HOLD_MAX_MS, line.holdLeft) : VOICE_HOLD_MAX_MS;
    if (left <= 0 || !voiceSpeakHeld()) { go(true); return; }
    var t0 = Date.now();
    var R = voice.rec.held = voice.rec.held || { n: 0, ms: 0, at: 0, capped: 0 };
    R.n++;
    R.at = t0;
    R.waiting = true;
    voice.holding = true;
    voiceStripPaint();
    function over() {
      R.waiting = false;
      R.ms = Date.now() - t0;
      if (line) line.holdLeft = Math.max(0, line.holdLeft - R.ms);
      voice.holding = false;
      voiceStripPaint();
    }
    (function poll() {
      setTimeout(function () {
        if (!alive()) { over(); go(false); return; }
        var waited = Date.now() - t0;
        if (voiceSpeakHeld() && waited < left) { poll(); return; }
        if (waited >= left) R.capped = (R.capped || 0) + 1;
        over();
        go(true);
      }, VOICE_HOLD_POLL_MS);
    })();
  }
  // A recognizer the page cannot deafen (the phone's own) may still hear a
  // confirmation: a phrase that is its words, or starts with them, while
  // it plays or just after, has them taken off ("Sent." heard after "Sent."
  // is nothing; "sent fix the bug" is "fix the bug").
  function voiceEchoStrip(text) {
    var E = voice.nodEcho;
    if (!E || !E.text || (!(voiceSpeech.playing && voiceSpeech.playing.nod) && Date.now() > E.until)) return text;
    var t = voiceNorm(text);
    if (t === E.text) return "";
    if (t.indexOf(E.text + " ") === 0) return String(text).trim().split(/\s+/).slice(E.text.split(" ").length).join(" ");
    return text;
  }
  // fn once nothing is queued or being said (now, if so).
  function voiceSpeechDrain(fn) {
    if (!voiceSpeech.playing && !voiceSpeech.q.length) { fn(); return; }
    voiceSpeech.drained.push(fn);
  }
  function voiceSpeechDrained() {
    var fns = voiceSpeech.drained;
    voiceSpeech.drained = [];
    fns.forEach(function (fn) { fn(); });
  }
  // A listen that follows a read-out (a reply's question, a dialog, the
  // retry, hands-free): once the queue has drained — a line still to come
  // would otherwise wait for this listen to end — and only if nothing took
  // over meanwhile.
  function voiceListenAfter(mode, windowMs) {
    var seq = voiceSpeakSeq;
    voiceSpeechDrain(function () {
      if (seq !== voiceSpeakSeq || (voice.state !== "speaking" && voice.state !== "idle")) return;
      voiceListen(mode, windowMs);
    });
  }

  // --- listening ----------------------------------------------------------------
  // held: a hold-to-talk press is what is listening (letting go stops);
  // cont: continuous — the owner started it (a tap, the wake word, the ask
  // sheet's mic): no window, "over" sends and listens on, "over and out"
  // ends it (voiceListenUntil);
  // overAfter/overBy: push to talk ended it, listening stops once the words
  // are in (sendTapped: Send was tapped meanwhile — then they are sent);
  // routing/routeQ/gen: a phrase is with /api/voice/route, the
  // phrases heard meanwhile wait their turn, and an answer for an older
  // listen is dropped.
  var voiceListen_ = { netErrs: 0, mode: "", until: 0, restarts: 0, timer: null, reprompted: false,
                       heard: false, startedAt: 0, rapid: 0, stopAfter: false, held: false,
                       overAfter: false, sendTapped: false, overBy: 0, routing: false, routeQ: [], draining: false, gen: 0,
                       muteUntil: 0, woke: null, cont: false, restartTok: 0, early: null, lastFinalAt: 0, listenAt: 0,
                       addressed: "" };
  voice.listen = voiceListen_;   // tests age the window with it
  function voiceListen(mode, windowMs, held, cont) {
    var L = voiceListen_;
    // Every start chimes (voiceChime) — the wake word's already has.
    if (!voiceIsListening() && !L.woke) voiceChime("start");
    // The phone's own recognizer takes the audio the moment it starts (Android
    // cuts the chime, iOS sends it to the earpiece): it starts once the chime
    // is out, through the same wait a barge-in's tail uses below.
    if (voice.stt.name === "phone" && voice.chimeEnd > Date.now()) L.muteUntil = Math.max(L.muteUntil || 0, voice.chimeEnd);
    L.mode = mode;
    L.until = Date.now() + windowMs;   // to the first word; every word moves it VOICE_DICT_IDLE_MS out
    L.cont = !!cont && !held && mode === "prompt";
    L.restarts = 0;
    L.rapid = 0;
    L.netErrs = 0;
    L.heard = false;
    L.stopAfter = false;
    L.held = !!held;
    L.overAfter = false;
    L.sendTapped = false;
    L.missed = "";
    L.routing = false;
    L.routeQ = [];
    L.draining = false;
    L.early = null;
    // The listen that follows the assistant's question takes its answer;
    // voiceWoke marks the wake word's listen after this (voiceAddressed).
    L.addressed = Date.now() - (voice.assistListen || 0) < VOICE_ASSIST_LISTEN_MS && voiceAssistWaiting() ? "answer" : "";
    voice.assistListen = 0;
    L.listenAt = Date.now();   // this listen's start: a dialog listen opened after its dialog was had (voiceAnswerInTime)
    L.gen++;
    L.restartTok++;
    clearTimeout(L.timer);
    voiceSpeechStop(false);   // the line being said stops; the queue holds while the mic listens
    voiceSetState(mode === "dialog" ? "dialog" : mode === "answer" ? "awaiting" : "listening",
                  mode === "dialog" && voice.dialog ? (voice.dialog.question || "") : voiceDictHint());
    voiceError("");
    if (!voice.stt.available()) {
      voiceError("No speech recognition in this browser.");
      if (IOS) voiceShowSafariBanner();
      voiceIdle();
      return;
    }
    if (ANDROID && navigator.vibrate) { voice.buzzAt = Date.now(); try { navigator.vibrate(30); } catch (e) {} }
    // A barge-in cut the speaker a moment ago: the phone's own recognizer
    // (which cannot be deafened) starts once its tail has died away (a hold
    // let go meanwhile has ended this listen); the server's recorder starts
    // NOW — its stream opens and the microphone comes up under the tail —
    // and no word may start until it is gone (voiceMicMuted).
    var mute = L.muteUntil - Date.now(), gen = L.gen;
    L.muteUntil = 0;
    if (mute > 0 && voice.stt.name === "phone") {
      setTimeout(function () { if (voiceListen_.gen === gen && voiceIsListening() && !voice.stt.active()) voiceRecStart(); }, mute);
    } else {
      if (mute > 0) voice.micMuteUntil = Math.max(voice.micMuteUntil || 0, Date.now() + mute);
      voiceRecStart();
    }
    // A recognizer that never ends is still bound by the window — but a clip
    // on its way to the server is not expired: its words are coming. The
    // window moves out with every word, so the clock re-arms until it is due.
    L.timer = setTimeout(function expire() {
      if (voiceListen_.mode !== mode || !voiceIsListening()) return;
      var left = voiceListenUntil() - Date.now();
      if (left > 0) { voiceListen_.timer = setTimeout(expire, left + 500); return; }
      if ((voice.stt.pending && voice.stt.pending()) || voiceListen_.routing) { voiceListen_.timer = setTimeout(expire, 500); return; }
      voiceListenExpired();
    }, windowMs + 500);
  }
  // The listen's window end; a continuous one has none — its end is moved
  // out every time it is read, so the clock, a restart and a clip's cap
  // never close it.
  function voiceListenUntil() {
    var L = voiceListen_;
    if (L.cont) L.until = Math.max(L.until, Date.now() + VOICE_DICT_IDLE_MS);
    return L.until;
  }
  // Pure: the key a phrase carried between phrases is bound to — dictation
  // ("prompt") only: listen generation `gen`, into `box` (null: the compose
  // box). "" (dialog, answer): never carried, never taking a carried one.
  function voiceCarryKey(mode, gen, box) {
    if (mode !== "prompt") return "";
    return mode + "#" + gen + "#" + (box ? box.id || "box" : "compose");
  }
  function voiceRecStart() {
    var mode = voiceListen_.mode;
    // The phone's own recognizer is not started under a confirmation said
    // over the listen ("Cleared." after "disregard"): on Android its start
    // takes the audio and cuts the line, and all it would hear is the line
    // (voiceEchoing). It starts the moment the line is over.
    var p = voiceSpeech.playing;
    if (voice.stt.name === "phone" && p && p.nod && p.over) {
      var gen = voiceListen_.gen;
      setTimeout(function () {
        if (voiceListen_.gen === gen && voiceIsListening() && !voice.stt.active()) voiceRecStart();
      }, VOICE_REC_WAIT_MS);
      return;
    }
    voiceListen_.startedAt = Date.now();
    voiceListen_.restartTok++;   // a restart still on its way is stale now (onEnd)
    voiceGuessKeep();   // a new phrase: an old guess is text now
    var woke = voiceListen_.woke;   // the wake word opened this listen: {skipUntil, wakeMs, lead}
    voiceListen_.woke = null;
    // THIS listen, for the phrase carried between its phrases (ServerSTT's
    // carryFrom): a carried phrase is taken only by a start with the same
    // key — the same dictation listen (mode, gen) into the same box. A
    // dialog's or an answer's listen has none: it never carries and never
    // takes one, so audio from before it began (a "yes" said while
    // dictating) can never answer a permission dialog.
    var carryKey = voiceCarryKey(mode, voiceListen_.gen, voice.box);
    voice.stt.start({
      carryKey: carryKey,
      until: voiceListenUntil(),
      skipUntil: woke ? woke.skipUntil : 0,
      wakeMs: woke ? woke.wakeMs : -1,
      lead: woke ? woke.lead : null,   // what was said after the wake word, before the chime
      onInterim: function (t, tail) { if (voiceIsListening() && !voiceEchoing()) { voiceHeardSome(); voiceCaption(t || voiceDictHint(), t ? tail : ""); } },
      // A streamed phrase so far: into the box as a guess (voiceGuessShow).
      onGuess: function (t) { if (!voiceIsListening()) return false; voiceHeardSome(); return voiceGuessShow(t); },
      // The box holds no words but this phrase's guess: a lone command's
      // short end-of-turn hold applies (voiceTurnHoldMs).
      boxEmpty: function () { return !voice.box && !voiceGuessBase(vbox()).trim(); },
      // Each phrase's stream opens with the message's words ahead of it and
      // the session they go to (voiceStreamContext).
      context: function (prev) { return voiceStreamContext(mode, prev); },
      onStatus: function (t) { if (voiceIsListening()) voiceCaption(mode === "dialog" ? t : t + " · " + voiceDictHint()); },
      onLevel: function (v) { if (voiceIsListening() && voicePickup(v) > 0) voice.loudAt = Date.now(); voiceLevel(voiceIsListening() ? v : null); },
      onSpeech: function () { if (voiceIsListening()) voiceSpeechTick(); },
      // The phrase ended: the recorder goes on recording the next one when
      // this listen goes on after it — not for a dialog's answer, a stop
      // phrase, "over and out", nor once a stop or push to talk's end is asked
      // — and only while it is still the listen it began in (carryKey).
      carry: function (t) {
        var L = voiceListen_;
        if (!carryKey || carryKey !== voiceCarryKey(L.mode, L.gen, voice.box)) return false;
        if (!voiceIsListening() || L.mode !== mode || L.mode === "dialog" || L.stopAfter || L.overAfter) return false;
        return !t || (voiceDictParse(t).kind !== "out" && !voiceTail(t, false));
      },
      // A voice over the line being said (ServerSTT's barge-in): the line
      // is cut, the listen goes on with those words.
      onBarge: function () { if (voiceIsListening()) voiceBargeIn(); },
      // "over" heard in the guess: the send is on its way (voiceRouteEarly).
      onEarly: function (t, at) { if (voiceIsListening()) voiceRouteEarly(t, mode, voiceSpokeAt(at)); },
      // A Moonshine phrase whisper did not write (ServerSTT's streamEnd): its
      // guess comes out of the box — nothing of it is typed or sent — and
      // the strip says to say it again (voiceMissed).
      onMissed: function (why, sending) {
        if (!voiceIsListening()) return;
        voiceGuessDrop();
        voiceListen_.early = null;
        voiceMissed(why, !!sending || voiceListen_.sendTapped);
      },
      // The phrase's final: its guess is taken back first, so every rule
      // reads the box as it was before the phrase (and only final words).
      // (While the router has the phrase before it, the guess in the box is
      // that phrase's: it stays.)
      onFinal: function (t, at) {
        if (voiceIsListening() && !voiceEchoing()) {
          var spoke = voiceSpokeAt(at);
          voiceListen_.lastFinalAt = Date.now();
          voiceHeardSome();
          voiceHeard(t, mode, voiceListen_.routing ? "" : voiceGuessDrop(), spoke);
        }
      },
      onError: function (code, detail) {
        if (!voiceIsListening()) return;
        if (code === "not-allowed" || code === "service-not-allowed") {
          // The phone's recognizer has no service in this browser (DuckDuckGo,
          // a WebView) or the microphone is refused: recognition on the
          // server takes over for this page when it is ready; else say which.
          if (voice.stt.name === "phone" && voiceSttFallbackToServer()) {
            voiceCaption("This browser's recognizer isn't available — using recognition on this computer.");
            if (voiceIsListening() && !voice.stt.active()) voiceRecStart();
          } else {
            // The server recognizer's "not-allowed" IS the microphone.
            voiceError(voice.stt.name === "phone" ? voiceSttDeniedText(code) : VOICE_MIC_DENIED_TEXT);
            voiceListen_.until = 0;
            voiceIdle();
          }
        } else if (code === "audio-capture") {
          voiceError("No microphone found.");
          voiceListen_.until = 0;
          voiceIdle();
        } else if (code === "insecure") {
          // Neither recognizer can hear on a plain-http page; no fallback helps.
          voiceError(VOICE_INSECURE_TEXT);
          voiceListen_.until = 0;
          voiceIdle();
        } else if (code === "mic-busy") {
          voiceError("The microphone is busy or unavailable — another app or tab is using it" + (detail ? " (" + detail + ")" : "") + ".");
          voiceListen_.until = 0;
          voiceIdle();
        } else if (code === "unavailable" || code === "start-failed") {
          if (voice.stt.name === "phone" && voiceSttFallbackToServer()) {
            voiceCaption("This browser has no recognizer — using recognition on this computer.");
            if (voiceIsListening() && !voice.stt.active()) voiceRecStart();
          } else {
            voiceError(voice.stt.name === "phone" && voiceNoSpeechService()
              ? VOICE_NO_SERVICE_TEXT
              : "Speech recognition did not start (" + code + (detail ? ": " + detail : "") + ").");
            voiceListen_.until = 0;
            voiceIdle();
          }
        } else if (code === "network") {
          // A Chromium without Google's speech key (Arc, Brave, Vivaldi,
          // Opera…) fails EVERY start this way and hears nothing: the first
          // is retried like a blip (onEnd restarts), the second in a window
          // stops the loop and says why, instead of eight silent restarts.
          if (++voiceListen_.netErrs >= 2) {
            voiceError("Speech recognition failed (network): this browser cannot reach its speech service. Use Chrome, Edge or Safari, or turn on server recognition (Settings → Voice).");
            voiceListen_.until = 0;
            voiceIdle();
          }
        } else if (code === "server" || code === "nothing-recorded") {
          // The server adapter: the clip went nowhere and its words are
          // gone — say why (a 409 is the hint to turn recognition on) and
          // wait for the next tap.
          voiceError(detail || "Couldn't transcribe.");
          voiceListen_.until = 0;
          voiceIdle();
        }
        // no-speech / aborted / a first network: onEnd follows and the window decides.
      },
      onEnd: function () {
        if (!voiceIsListening()) return;
        voiceGuessDrop();   // the phrase ended with no words: its guess was wrong
        if (voice.stt.active()) return;   // already up again (voiceListenContinue)
        var L = voiceListen_;
        if (L.stopAfter) { voiceListenStop(); return; }
        if (L.overAfter) { voiceListenFlushSoon(); return; }
        // Phones end the recognizer after every phrase: start it again for
        // as long as the window is open. One that dies within a second of
        // starting, VOICE_RAPID_RESTART_MAX times running, is broken, not
        // quiet — say so instead of looping.
        L.rapid = Date.now() - L.startedAt < 1000 ? L.rapid + 1 : 0;
        if (L.rapid >= VOICE_RAPID_RESTART_MAX) {
          voiceError("Speech recognition keeps stopping — try again, or another browser.");
          L.until = 0;
          voiceIdle();
          return;
        }
        if (Date.now() < voiceListenUntil()) {
          L.restarts++;
          // One restart per end, for THIS listen only: a stop, a new listen
          // (gen) or any other start meanwhile (restartTok) makes it stale —
          // never a second recognizer, never one after a stop.
          var gen = L.gen, tok = ++L.restartTok;
          setTimeout(function () {
            var M = voiceListen_;
            if (M.gen !== gen || M.restartTok !== tok || !voiceIsListening() || M.mode !== mode || voice.stt.active()) return;
            voiceRecStart();
          }, 250);
        } else {
          voiceListenExpired();
        }
      },
    });
  }
  // A word (interim or final) moves the window out: dictation ends only on
  // "over and out", a stop phrase, the mic, Cancel, or (not continuous)
  // VOICE_DICT_IDLE_MS of silence.
  function voiceHeardSome() {
    var L = voiceListen_;
    L.heard = true;
    voice.wordAt = Date.now();
    L.until = Math.max(L.until, Date.now() + VOICE_DICT_IDLE_MS);
  }
  // After a phrase: keep listening. An adapter that ended with the phrase (a
  // clip, iOS) is started again; Chrome's continuous session is still up.
  function voiceListenContinue() {
    if (!voiceIsListening() || voiceListen_.draining) return;
    if (voiceListen_.stopAfter) { voiceListenStop(); return; }
    if (voiceListen_.overAfter) { voiceListenFlushSoon(); return; }
    if (!voice.stt.active()) voiceRecStart();
  }
  function voiceListenExpired() {
    var mode = voiceListen_.mode;
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    // Words but no "over" and then silence: kept in the box, never sent.
    if (mode !== "dialog" && vbox().value.trim()) { voiceListenStop(); return; }
    // The ask sheet read its question and nothing came back: once more.
    if (mode === "prompt" && voice.box && !voiceListen_.reprompted && askVoiceLine()) {
      voiceListen_.reprompted = true;
      speakLine("Still there? " + askVoiceLine()).then(function (ok) {
        if (ok && voice.box) voiceListenAfter("prompt", VOICE_ANSWER_MS);
      });
      return;
    }
    if (mode === "answer" && !voiceListen_.reprompted && voice.lastSay.text) {
      voiceListen_.reprompted = true;
      speakLine("Still there? " + voice.lastSay.text).then(function (ok) {
        if (ok) voiceListenAfter("answer", VOICE_ANSWER_MS);
      });
      return;
    }
    if (mode === "dialog") { voiceDialogRetry(); return; }
    var heard = voiceListen_.heard;
    voiceIdle();
    if (!heard) voiceStripNote("Heard nothing.");   // the window closed: a cue, not a blank
  }
  // One phrase. Radio rules: a trailing "over" sends the box (with the
  // phrase's words) and listens on, "over and out" sends it and stops, a
  // trailing "disregard" empties it and listens on ("submit" is a word like
  // any other), anything else is appended and
  // listening goes on. A command ("switch to…", "new session…", "voice
  // off"…) is one only while the box is empty — the server's router says
  // which (voiceRoute), the local table when it cannot; mid-message those
  // are words. A dialog answer ("yes", "two") needs no "over"; an "over" (and
  // out) is stripped when said. `typed`: the phrase's guess, taken
  // back from the box just now ("" when there was none).
  function voiceHeard(text, mode, typed, spokeAt) {
    var L = voiceListen_;
    if (L.routing) { L.routeQ.push([text, mode, spokeAt]); return; }   // after the phrase being routed
    text = voiceEchoStrip(text);
    if (!String(text).trim()) { voiceListenContinue(); return; }
    // "Stop talking", in any mode and into any box: the voice stops, the
    // mic listens on — never typed, never a dialog's "no".
    if (voiceIsHush(voiceDictParse(text).text || text)) { voiceHush(); voiceListenContinue(); return; }
    // A stop phrase at the end, in any mode (before a dialog's "no" can
    // read "stop" as a refusal): the words before it kept, listening over.
    var stop = voiceTail(text, false);
    if (stop) { voiceStopPhrase(stop.text, mode); return; }
    // A select question the ask sheet shows: its words, its buttons.
    if (mode === "dialog" && askSelVoiceOn()) { askSelVoice(text, spokeAt); return; }
    // "Scratch that" (the undo words) at the end: the words said before it
    // in this phrase never go in; said alone, the last phrase typed and not
    // yet sent comes back out of the box.
    if (mode !== "dialog" && voiceUndoParse(text)) { voiceUndo(voiceUndoParse(text)); return; }
    var p = voiceDictParse(text);
    p.spokeAt = spokeAt;
    if (mode === "dialog") {
      if (p.kind === "disregard" || !p.text) { voiceListenContinue(); return; }
      clearTimeout(L.timer);
      voice.stt.stop();
      voiceDialogHeard(p.text, spokeAt);
      return;
    }
    if (p.kind === "disregard") {
      vbox().value = "";
      vboxSized();
      voice.dictated = false;
      voiceCaption("Disregarded — go on");
      voiceListenContinue();
      voiceNod("Cleared.");
      return;
    }
    // Into the ask sheet's field every phrase is the answer's words: no
    // router, no commands — "over" sends it, "over and out" too and stops.
    if (voice.box) { voiceHeardWords(p); return; }
    // Said TO MindFlock (voiceAddressed): routed even mid-message.
    var how = p.text ? voiceAddressed(p.text) : null;
    if (how) {
      if (how.alone) { voiceStripNote("Yes?"); voiceListenContinue(); return; }   // the word alone: the next phrase is said to it
      if (how.mode === "answer") { voiceStopForCommand(); voiceAssistTurn(how.text); return; }   // the assistant's question answered
      var q = { text: how.text, kind: p.kind, spokeAt: p.spokeAt };
      voiceRouteThen(how.text, p.spokeAt, typed, function (res) { return voiceAddressedRouted(res, q, how.mode); });
      return;
    }
    if (p.text && !composeEl.value.trim()) {
      voiceRouteThen(p.text, p.spokeAt, typed, function (res) { return voiceRouted(res, p); });
      return;
    }
    voiceHeardRest(p);
  }
  // One phrase to the router, then handle(res) — true when it was a command
  // (listening is over). Its guess stays in the box while the router
  // answers, and goes the moment the answer is in — for the final words, or
  // for a command — so the words never blink out.
  function voiceRouteThen(text, spokeAt, typed, handle) {
    var L = voiceListen_, gen = L.gen;
    L.routing = true;
    if (typed) voiceGuessHold(typed);
    voiceRoute(text, "", false, spokeAt).then(function (res) {
      if (L.gen !== gen) return;      // a newer listen (or none): this answer is for nobody
      L.routing = false;
      voiceGuessDrop();
      if (!voiceIsListening()) { L.routeQ = []; return; }
      L.draining = true;            // the queued phrases first, then listen on / send
      if (handle(res)) { L.draining = false; L.routeQ = []; return; }   // a command: listening is over
      voiceRouteDrain();
    });
  }
  // Is this phrase said to MindFlock? → {mode, text, alone?} or null:
  //  "rest"   — it starts with the wake word ("MindFlock, open intake";
  //             a form vc-words' wake_at twin accepts: "Mine flock, …"),
  //             or it is the words said after the wake word in one breath
  //             (voiceWoke's `rest`): the router's command, else the
  //             assistant — never typed;
  //  "answer" — the assistant asked something (ask / confirm): its answer;
  //  "first"  — the first phrase of a listen the wake word started: a
  //             command the router knows, or one it nearly knows (a
  //             `near` switch / status / read / question: the assistant's),
  //             else dictation as any phrase.
  // `alone`: the wake word and nothing after it.
  function voiceAddressed(text) {
    var L = voiceListen_, A = L.addressed || "";
    L.addressed = "";
    if (A === "rest") return { mode: "rest", text: text };
    var rest = voiceWakeRestOf(text);
    if (rest !== null) {
      if (!rest.trim()) { L.addressed = "first"; return { mode: "first", text: "", alone: true }; }
      // "MindFlock should restart the server …": the name as the sentence's
      // subject is dictation, not said to it (voiceWakeAddressed).
      if (voiceWakeAddressed(text, rest)) return { mode: "rest", text: rest };
    }
    if (A === "answer" && voiceAssistWaiting()) return { mode: "answer", text: text };
    if (A === "first") return { mode: "first", text: text };
    return null;
  }
  // A wake-started listen's first phrase that nearly was one of these is the
  // assistant's: a help guess (a question about MindFlock) included.
  var VOICE_NEAR_ASSIST = ["switch", "status", "read", "question", "help"];
  function voiceAddressedRouted(res, p, mode) {
    if (res && res.kind !== "prompt") return voiceRouted(res, p);   // a command (or the assistant)
    if (!res) {
      // No router: the phone's own commands; an addressed request it can't
      // do is not typed into the agent — the strip says so.
      var cmd = voiceCommand(p.text);
      if (mode === "rest" && (!cmd || (cmd.kind === "focus" && !voiceStrictMatch(cmd.arg)))) {
        voice.routeWhy = "";
        voiceStopForCommand();
        voiceIdle("Couldn't reach MindFlock — nothing done");
        return true;
      }
      return voiceRouted(null, p);
    }
    var near = res.near && typeof res.near === "object" ? String(res.near.kind || "") : "";
    if (mode === "rest" || VOICE_NEAR_ASSIST.indexOf(near) >= 0) {
      voiceStopForCommand();
      voiceAssistTurn(p.text);
      return true;
    }
    return voiceRouted(res, p);   // dictation, as any phrase
  }
  // A phrase that is not a command: a whole-phrase answer to ANOTHER
  // session ("session three yes") answers it, voice staying here; while
  // this session is asking, an answer at the end answers it (the words
  // before it join the box); else it is dictation. True when it acted.
  function voiceHeardRest(p) {
    if (p.text && voiceAnswerOther(p.text, p.spokeAt)) return true;
    var a = p.text && voiceAsks(voice.session) ? voiceTail(p.text, true) : null;
    if (a && a.kind === "answer") {
      if (a.text) voiceAppend(a.text);
      voiceStopForCommand();
      voiceAnswerLocal(voice.session, a, p.spokeAt);
      return true;
    }
    voiceHeardWords(p);
    return false;
  }
  function voiceAppend(text) {
    var box = vbox();
    var cur = box.value.trim();
    box.value = cur ? cur + " " + text : text;
    vboxSized();
    voice.dictated = true;
    voice.lastAppend = { box: box, text: String(text) };   // what "scratch that" alone takes back
  }
  // A phrase ending in an undo phrase ("…, scratch that") → {before: the
  // words before it, normalized ("" when it was said alone)}, else null.
  function voiceUndoParse(text) {
    var m = VOICE_W.undo.exec(voiceNorm(text));
    if (m) return { before: m[1] || "" };
    // Heard a little off ("scratched that"): only as the WHOLE utterance and
    // from the phrase's first letter (core.voice_words.control_kind) — Moonshine
    // writes "and do that" for dictation too.
    var said = voiceNorm(text), first = voiceLetters(said).charAt(0);
    var undo = (VOICE_W.words && VOICE_W.words.undo) || [];
    for (var i = 0; i < undo.length; i++) {
      if (first && voiceLetters(undo[i]).charAt(0) === first && voiceSoundsLike(said, undo[i])) return { before: "" };
    }
    return null;
  }
  // Undo: the phrase's own words are dropped (never typed); alone, the last
  // phrase voiceAppend put in the box goes back out — while it is still the
  // box's tail (sent or edited since: nothing to take back).
  function voiceUndo(u) {
    var took = !!u.before;
    if (!took) {
      var last = voice.lastAppend, box = last && last.box;
      var cur = box ? box.value.replace(/\s+$/, "") : "";
      if (box && last.text && cur.slice(cur.length - last.text.length) === last.text) {
        box.value = cur.slice(0, cur.length - last.text.length).replace(/\s+$/, "");
        if (box === composeEl) autosizeCompose();
        took = true;
      }
      voice.lastAppend = null;
    }
    voiceStripNote(took ? "Taken back" : "Nothing to take back");
    voiceListenContinue();
  }
  // --- the guess: a streamed phrase in the box while it is said -------------
  // Like a phone keyboard's dictation: after every chunk ServerSTT hands
  // over the phrase so far (onGuess) and it goes into the box at once, after
  // what is there; each new answer corrects it from where it differs
  // (voiceGuessPut: one value per answer, the caret at the end). The
  // phrase's end takes the guess back (voiceGuessDrop, in the same tick) and
  // puts the final words in by the rules above — so the radio words, a
  // command, an answer are decided on final words only. Never typed, not
  // even as a guess: a trailing control phrase or its start (voiceHoldBack:
  // "over" (…and out), "disregard that", "stop" …recording, "quiet", and
  // while the session is asking "yes", "option" …two) until the next word
  // rules it out; a first phrase into an empty box while it may be a
  // command (voiceMayBeCommand: it waits whole for the router — one that
  // cannot be is typed, and stays in the box while the router reads its
  // final words, voiceGuessHold); anything in a dialog (its answer is the
  // final words, never a guess); anything while an earlier phrase is with
  // the router. Listening that stops before the phrase's end leaves the
  // guess in the box as text (voiceGuessKeep).
  function voiceGuessShow(all) {
    var L = voiceListen_, box = vbox(), G = voice.guess;
    if (L.mode === "dialog" || L.routing) return false;
    if (G.box !== box) { voiceGuessDrop(); G.box = box; }
    var cur = box.value, base = voiceGuessBase(box);
    var words = !voice.box && !base.trim() && voiceMayBeCommand(all) ? ""
      : !voice.box && voiceWakeLed(all, true) ? ""   // said to MindFlock mid-message: held whole for the router
      : voiceHoldBack(all, !voice.box && !!voiceAsks(voice.session))[0];
    var put = voiceGuessPut(cur, G.typed, words);
    G.typed = put.typed;
    if (!put.erase && !put.type) return false;
    box.value = put.value;
    try { if (document.activeElement === box) box.setSelectionRange(put.value.length, put.value.length); } catch (e) {}
    vboxSized();
    if (put.typed) voice.dictated = true;
    return !!put.type;
  }
  // The box's text without the guess typed into it: what was there before the phrase.
  function voiceGuessBase(box) {
    var G = voice.guess, cur = box.value;
    return G.box === box && G.typed && cur.slice(cur.length - G.typed.length) === G.typed ? cur.slice(0, cur.length - G.typed.length) : cur;
  }
  // A phrase's stream context — {context, session}, or null — for a
  // dictation ("prompt") only: the box's text, which is the message so far
  // (a guess in it included: the words go in after it). `prev`: the phrase
  // that just ended, its final not in yet (the next phrase's stream opens
  // at once, ServerSTT's carry) — it counts as heard, its guess in the box
  // swapped for its words, never its control words: one that sends ("over",
  // "over and out") or clears ("disregard") starts the next afresh (""),
  // "scratch that" takes it back. After a send or a clear the box is what
  // is left: empty. `session`: where the words go (voice.session).
  function voiceStreamContext(mode, prev) {
    if (mode !== "prompt") return null;
    // A send on its way (voiceSend): the box still holds the message until
    // /send answers, but those words are gone — the next ones start afresh.
    if (voice.state === "sending") return { context: "", session: voice.session || "" };
    var box = vbox(), text = box.value;
    prev = String(prev || "").trim();
    if (prev) {
      var base = voiceGuessBase(box), p = voiceDictParse(prev);
      if (p.kind) text = "";
      else if (voiceUndoParse(prev) || voiceTail(prev, false)) text = base;
      else text = voiceJoin(base, voiceHoldBack(prev, false)[0]);
    }
    // (ServerSTT caps it: contextTail.)
    return { context: String(text || "").trim(), session: voice.session || "" };
  }
  // Take the guess back (the phrase's final is here, or it heard nothing):
  // the box as it was before the phrase. Returns what was taken back.
  function voiceGuessDrop() {
    var G = voice.guess, box = G.box, t = G.typed;
    G.box = null;
    G.typed = "";
    if (!box || !t || box.value.slice(box.value.length - t.length) !== t) return "";
    box.value = box.value.slice(0, box.value.length - t.length);
    if (box === composeEl) autosizeCompose();
    return t;
  }
  // A routed phrase's guess, taken back with its final, back in the empty
  // box while the router answers (voiceHeard drops it with the answer).
  function voiceGuessHold(typed) {
    composeEl.value += typed;
    autosizeCompose();
    voice.guess.box = composeEl;
    voice.guess.typed = typed;
  }
  // The guess stays as it is, the box's own text now.
  function voiceGuessKeep() {
    voice.guess.box = null;
    voice.guess.typed = "";
  }
  // A stop phrase: listening ends, the words said before it join the box,
  // kept — unless an "over" (and out) came first: "fix it over and out,
  // that's all" sends "fix it", as "over and out" would. No spoken
  // confirmation: the falling stop chime is the answer ("Stopped." was
  // heard as the phone saying stop back). A nod already queued ("Sent.")
  // still plays whole before the chime (voiceChime holds it), and a reply
  // that waited for the mic comes after. Nothing queued is dropped.
  function voiceStopPhrase(before, mode) {
    var p = voiceDictParse(before);
    if (mode !== "dialog" && (p.kind === "over" || p.kind === "out")) { voiceHeardWords({ kind: "out", text: p.text }); return; }
    voiceStopForCommand();
    if (mode !== "dialog" && p.kind !== "disregard" && p.text) voiceAppend(p.text);
    if (mode === "dialog") { voiceIdle(nameOf(voice.session) + " needs you"); return; }
    voiceListenKept();
  }
  // The words of a phrase that is not a command: into the box, then
  // "over" sends it — listening on while the listen is continuous
  // (voiceSendOn), else as a send ends a listen (voiceSend) — and "over
  // and out" sends it (nothing in the box: nothing is sent) and stops.
  function voiceHeardWords(p) {
    if (p.text) voiceAppend(p.text);
    var out = p.kind === "out";
    if (p.kind !== "over" && !out) { voiceCaption(voiceDictHint()); voiceListenContinue(); return; }
    if (out) voiceListen_.cont = false;
    if (!vbox().value.trim()) {
      if (out) { voiceStopForCommand(); voiceNod("Over and out."); voiceListenKept(); return; }   // the line first, as a stop phrase's
      voiceCaption("Nothing to send yet");
      voiceListenContinue();
      return;
    }
    // A select question's "Type something" / "Chat about this": the sheet
    // sends it (the option's digit first) and moves on, reading the next step.
    if (voice.box === askTextEl && ask.sel.input && askIsSelect(ask.dialog)) {
      voice.box = null;
      voiceStopForCommand();
      ask.sel.voice = true;
      voiceSetState("sending", askTextEl.value.trim());
      askSelSendText();
      return;
    }
    if (voiceListen_.cont) { voiceSendOn(vbox().value); voiceListenContinue(); return; }
    voiceSend(vbox().value, undefined, out ? "Sent. Over and out." : "Sent.");
  }
  // The phrases heard while one was being routed, in order; listening goes
  // on (or push to talk sends) after the last.
  function voiceRouteDrain() {
    var L = voiceListen_;
    L.draining = true;
    while (L.routeQ.length && !L.routing && voiceIsListening()) {
      var x = L.routeQ.shift();
      voiceHeard(x[0], x[1], undefined, x[2]);
    }
    L.draining = false;
    if (!voiceIsListening()) { L.routeQ = []; return; }
    if (!L.routing) voiceListenContinue();
  }
  // "fix the bug over" → {kind: "over", text: "fix the bug"}; "… over and
  // out" (or "over, out") → {kind: "out", text} — the longer phrase wins;
  // "… disregard" (or "disregard that") → {kind: "disregard"}; else {kind:
  // "", text} — "… submit" too, a word. Case and punctuation do not matter
  // ("Over." from iOS); only the LAST words count — an "over" in the middle
  // of a sentence is a word. The words are the owner's (VOICE_W.dict: send,
  // end, clear — as written and as the recogniser writes them), or the last
  // words SOUND like one of them (voiceSoundTail: "rodger" for roger, whole,
  // at the end); the kinds keep their names.
  function voiceDictParse(text) {
    var t = String(text || "").trim();
    var m = VOICE_W.dict.exec(t);
    if (m) return { kind: m[3] ? "disregard" : m[2] ? "out" : "over", text: m[1].trim() };
    var W = VOICE_W.words, hit;
    if ((hit = voiceSoundTail(t, W.end))) return { kind: "out", text: hit.before };
    if ((hit = voiceSoundTail(t, W.send))) return { kind: "over", text: hit.before };
    if ((hit = voiceSoundTail(t, W.clear, VOICE_CLEAR_TAILS, true))) return { kind: "disregard", text: hit.before };
    return { kind: "", text: t };
  }

  // --- control phrases: they act at the END of any phrase -------------------
  // A stop phrase ("stop recording", "mic off"…) ends listening wherever it
  // is said, the words before it kept in the box; a conversational one
  // ("that's all", "done talking") only said on its own (voiceTail). While the
  // session is asking (voiceAsks: a dialog, or a Say line with a question),
  // an answer ("yes", "no thanks", "always", "option two") at the end of a
  // phrase answers it. Both are matched on the last VOICE_TAIL_MAX words
  // ("yes and don't ask me again" is six), and a streamed phrase's guess
  // holds back the words that may start one, or a radio word, or "stop
  // talking" (voiceHoldBack), so a control phrase never lands in the box.
  // A number answers only as the whole phrase or with its marker ("option
  // two"): "add two" is words.
  var VOICE_TAIL_MAX = 6;
  var VOICE_ANS_YES = /^(?:yes|yeah|yep|yup|sure|ok|okay|allow|approve|go ahead|do it)(?: (?:it|that|please))?$/;
  var VOICE_ANS_NO = /^(?:no|nope|nah|deny|reject|don'?t|skip)(?: (?:it|that|thanks|thank you))?$/;
  var VOICE_ANS_NUM = /^(?:option|number|choice) (\S+)$|^(?:the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)(?: one| option)?$/;
  // What the held-back words may be the start of (voiceMayStart): the stop
  // phrases (VOICE_W.holdStop), the answers, and for a guess always the
  // radio words and the hush phrases (VOICE_W.holdAlways).
  var VOICE_HOLD_ANSWER = ["yes always", "yes and always", "yeah always", "ok always", "always allow", "don't ask again",
                           "do not ask again", "never ask again", "no thanks", "no thank you", "go ahead", "do it",
                           "option", "number", "choice", "the first", "the second", "the third", "answer", "reply"];
  var VOICE_NUM_WORDS = { ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16,
                          seventeen: 17, eighteen: 18, nineteen: 19 };
  var VOICE_NUM_TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
  // "two" / "2" / "second" → 2, "twenty one" / "twenty-one" → 21 (to 99,
  // as the router reads a row); 0 when it is not a number.
  function voiceNumber(word) {
    var w = String(word || "").toLowerCase().trim().replace(/-/g, " ");
    if (/^\d+$/.test(w)) return parseInt(w, 10);
    var two = w.split(/\s+/);
    if (two.length === 2 && VOICE_NUM_TENS[two[0]] && /^(?:one|two|three|four|five|six|seven|eight|nine)$/.test(two[1])) {
      return VOICE_NUM_TENS[two[0]] + VOICE_NUM_VALUE[two[1]];
    }
    return VOICE_NUM_VALUE[w] || VOICE_NUM_WORDS[w] || VOICE_NUM_TENS[w] || 0;
  }
  // Could these (normalized) words be the start of a control phrase?
  function voiceMayStart(words, answers) {
    var t = voiceNorm(words);
    if (!t) return false;
    var lists = VOICE_W.holdStop.concat(VOICE_W.holdAlways, answers ? VOICE_HOLD_ANSWER : []);
    for (var i = 0; i < lists.length; i++) if ((lists[i] + " ").indexOf(t + " ") === 0) return true;
    return answers ? !!voiceAnswerWords(t, true) : false;
  }
  // A phrase in flight → [what may be typed now, what waits]: its last words
  // (up to VOICE_TAIL_MAX) while they are, or could still become, a control
  // phrase (voiceMayStart: "over" …and out, "disregard that", "stop" …recording,
  // "that is" …all, "quiet"; with `answers`, "yes", "option" …two) — the
  // longest such tail. Any other last word goes in at once; a held one once
  // the next word rules the phrase out ("stop the server"), or at the end.
  function voiceHoldBack(text, answers) {
    var words = String(text || "").trim().split(/\s+/).filter(Boolean);
    var n = words.length;
    for (var k = 1; k <= Math.min(VOICE_TAIL_MAX, words.length); k++) {
      if (voiceMayStart(words.slice(words.length - k).join(" "), answers)) n = words.length - k;
    }
    return [words.slice(0, n).join(" "), words.slice(n).join(" ")];
  }
  // Could the phrase that starts with `text` be one of the router's commands
  // (backend/web/core/voice_router.py) or VOICE_CMD's? Each pattern is
  // matched word by word as a PREFIX: a slot lists the words it takes, a
  // final "*" takes the rest; a phrase made only of answer words ("yes",
  // "no thanks", "ok do it") may be an answer. The router's lead word
  // ("okay", "hey"…) and trailing "please" are dropped as it drops them. A
  // first phrase into an empty box that may be a command is never guessed
  // into the box (it waits whole for the router); one that cannot be — most
  // prompts — is typed as it comes (the router still reads its final words).
  // The stop and hush phrases are the owner's (VOICE_W.mayCmd).
  // Numbers to 99 (a tens word takes its unit in the "*" after it), digits,
  // and what a recognizer writes for a number said alone ("session to").
  var VOICE_NUMS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|first|second|third|fourth|" +
                   "fifth|sixth|seventh|eighth|ninth|1|2|3|4|5|6|7|8|9|thirteen|fourteen|fifteen|sixteen|" +
                   "seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|to|too|for|won|" +
                   "10|11|12|13|14|15|16|17|18|19|20|21|22|23|24|25|30|40|50|60|70|80|90|99";
  var VOICE_VERBS = "switch|go|change|jump|move|focus|open|show|select";
  var VOICE_LEADS = ["ok", "okay", "hey", "please"];
  // Said before a command and never part of it — the router drops them as
  // it reads (voice_router _FILLER_RE / _FILL_LEAD_RE): "um, switch to
  // docs", "so scroll up", "can you go back". Two-word ones as one entry.
  var VOICE_FILLERS = ["um", "umm", "uh", "uhh", "uhm", "er", "erm", "hmm", "so", "alright", "all right", "right",
                       "well", "now", "then", "actually", "anyway", "just", "can you", "could you", "would you",
                       "ok", "okay", "hey", "please"];
  // The wake word said first, as written for it — the router's assistant
  // path (voice_router._assistant_command): its own word, "mind flock",
  // and the forms a recognizer writes for it. A phrase that starts so is
  // held whole for the router.
  var VOICE_WAKE_SAID = ["mindflock", "mind flock", "mine flock", "my flock", "mind block", "mindful", "mindfulout",
                          "mindlock", "line flock", "flock", "hey mindflock", "hey mind flock"];
  // ...of which these are the word itself: a request even with no pause
  // written after them; the others are ordinary words ("my flock", "mindful")
  // and address MindFlock only with the pause ("My flock, open settings").
  var VOICE_WAKE_HARD = ["mindflock", "mind flock", "mindlock", "hey mindflock", "hey mind flock"];
  var VOICE_ANSWER_WORDS = ("yes yeah yep yup sure ok okay approve approved allow allowed go ahead do it that this all " +
                            "no nope nah deny denied reject don't dont not skip cancel stop always and ask me again never " +
                            "thanks thank you please").split(" ");
  var VOICE_MAY_CMD = [
    "cancel", "never mind", "nevermind", "forget it",
    VOICE_VERBS + " to *", VOICE_VERBS + " over to *", "focus|open|show|select *", "go|switch|take back *", "back",
    "the one before", "scroll *", "page up|down *", "half page *", "jump|go|scroll back to *", "back to the *",
    "show me the *", "show the *", "more", "keep going|scrolling", "scroll more", "further", "again", "a bit|little more",
    "some more", "once more", "interrupt *", "press|hit|send escape *", "press|hit|send the escape *", "escape", "escape key",
    "where am|are *", "which|what session *", "what can i say *", "help", "voice commands", "list|show the|voice commands",
    "bring|pull *",
    "what|which sessions *", "list sessions", "list the|my sessions",
    "what's|whats *", "what is|was *", "what does *", "what did it say", "what|who needs *",
    "status", "summarize|summarise", "summarize|summarise that|it", "summary",
    "read the|its|it's question *", "read me the|its|it's question *", "read that|it again",
    "say that again", "repeat", "repeat that",
    "voice off", "turn voice|mic|microphone off", "turn off voice", "turn off the mic|microphone", "turn the mic|microphone off",
    "session|window|number|row " + VOICE_NUMS + " *", "session|window number " + VOICE_NUMS + " *", "the " + VOICE_NUMS + " one|session|window|option|choice",
    VOICE_NUMS + " one|option|choice", "next|previous|prev|last session|one|window",
    "the next|previous|prev|last session|one|window",
    "option|choice " + VOICE_NUMS, "always allow *", "answer|tell|reply *",
    "new session *", "a|another new session *", "start|create|make new session *",
    "start|create|make a|another new session *", "spin up new session *", "spin up a|another new session *",
    // The router's wider phrasings (tests/unit/data/voice_gate_phrases.json
    // `route`, pinned by test_mobile_voice_polish.py).
    "take me *", "hop to|back|over *", "put me on|in *", "talk to *", "let me see|look *",
    "how is|are|was|'s|s *", "how's|hows *", "what did|do|am|are|voice *", "which one *", "the other one",
    "voice help|commands", "list commands|sessions *", "one more time", "esc", "go up|down|top|bottom *",
    "up", "down", "top", "bottom", "to the top|bottom *", "next|previous|prev|last page",
    "create|launch|make|start|open a|an|another|new session|agent *", "create|launch|start *",
    "spin one|a|it|another up *", "spin up *", "new agent *", "i want|need|wanna to start|create|make|launch|open *",
    "i want|need|wanna a new session|agent *", "i'd|id like a|to *",
    "yes|no|yeah|nope to *", "session|window|row number *",
  ].map(function (p) { return p.split(" ").map(function (slot) { return slot.split("|"); }); });
  // The phrase's words with the fillers said before a command dropped (as
  // the router reads it), and a doubled word said once.
  function voiceGateWords(text) {
    var w = voiceNorm(text).split(" ").filter(function (x, i, a) { return x && (i === 0 || x !== a[i - 1]); });
    for (var go = true; go && w.length > 1;) {
      go = false;
      for (var i = 0; i < VOICE_FILLERS.length; i++) {
        var f = VOICE_FILLERS[i].split(" ");
        if (w.length > f.length && w.slice(0, f.length).join(" ") === VOICE_FILLERS[i]) { w = w.slice(f.length); go = true; break; }
      }
    }
    return w;
  }
  // Does the phrase (so far) start with the wake word — said to MindFlock?
  // vc-words' wake_at twin (voiceWakeRest: the misheard forms it accepts)
  // when the page has it, else the written forms (VOICE_WAKE_SAID); a
  // prefix of one of them ("mind", "my") may still become one.
  function voiceWakeLed(text, prefix) {
    try { if (typeof voiceWakeRest === "function" && voiceWakeRest(text) !== null) return true; } catch (e) {}
    var t = voiceNorm(text).replace(/^(?:hey|ok|okay) /, "");
    if (!t) return false;
    var own = voiceNorm((VOICE_W && VOICE_W.words && VOICE_W.words.wake) || "");
    var leads = own ? VOICE_WAKE_SAID.concat([own]) : VOICE_WAKE_SAID;
    for (var i = 0; i < leads.length; i++) {
      if (t === leads[i] || t.indexOf(leads[i] + " ") === 0) return true;
      if (prefix && (leads[i] + " ").indexOf(t + " ") === 0) return true;
    }
    return false;
  }
  // The words after a leading wake word ("MindFlock, next session" → "next
  // session"), "" for the word alone, null when the phrase is not said to
  // MindFlock — vc-words' twin when the page has it, else the written forms.
  function voiceWakeRestOf(text) {
    try { if (typeof voiceWakeRest === "function") return voiceWakeRest(text); } catch (e) {}
    var toks = String(text || "").trim().split(/\s+/).filter(Boolean);
    var own = voiceNorm((VOICE_W && VOICE_W.words && VOICE_W.words.wake) || "");
    var leads = (own ? VOICE_WAKE_SAID.concat([own]) : VOICE_WAKE_SAID).slice().sort(function (a, b) { return b.length - a.length; });
    for (var k = 3; k >= 1; k--) {
      if (toks.length < k) continue;
      var said = voiceNorm(toks.slice(0, k).join(" "));
      if (leads.indexOf(said) < 0) continue;
      var paused = k === toks.length || /[,:;.!?—–-]$/.test(toks[k - 1]);
      if (VOICE_WAKE_HARD.indexOf(said) < 0 && said !== own && !paused) continue;
      return toks.slice(k).join(" ").replace(/^[\s:;,.!?—–-]+/, "").trim();
    }
    return null;
  }
  // "docs yes", "docs, no": a session's name said first (the page's list),
  // then only answer words.
  function voiceGateNamed(w, bare) {
    var list = typeof instances !== "undefined" && instances ? instances : [];
    var t = w.join(" ");
    for (var i = 0; i < list.length; i++) {
      var title = String((list[i] && list[i].title) || "");
      var names = [voiceNorm(typeof nameOf === "function" ? nameOf(title) : title), voiceNorm(title.replace(/[-_]+/g, " "))];
      for (var k = 0; k < names.length; k++) {
        var n = names[k];
        if (!n) continue;
        // The name alone — or its first words — is not held: a prompt that
        // starts with a word of a session's name types as it comes, and
        // "docs yes" is taken back from the box when its answer word lands.
        // (`bare`, after "switch the": the name, or its first words, is enough.)
        if (bare && (n + " ").indexOf(t + " ") === 0) return true;
        if (t.indexOf(n + " ") === 0 && t.slice(n.length + 1).split(" ").every(function (x) {
          return VOICE_ANSWER_WORDS.indexOf(x) >= 0;
        })) return true;
      }
    }
    return false;
  }
  function voiceMayBeCommand(text) {
    if (voiceWakeLed(text, true)) return true;   // said to MindFlock: the router's (assistant) path
    var w = voiceGateWords(text);
    if (w.length > 1 && w[w.length - 1] === "please") w = w.slice(0, -1);
    if (!w.length || w.every(function (x) { return VOICE_ANSWER_WORDS.indexOf(x) >= 0 || VOICE_LEADS.indexOf(x) >= 0; })) return true;
    // "docs yes": a session's name, then (maybe) an answer to it.
    if (voiceGateNamed(w)) return true;
    // "switch the docs": only a session's name after it ("switch the bug" is words).
    if (w[0] === "switch" && w[1] === "the") return w.length === 2 || voiceGateNamed(w.slice(2), true);
    return VOICE_MAY_CMD.concat(VOICE_W.mayCmd).some(function (p) {
      for (var i = 0; i < w.length; i++) {
        if (i >= p.length) return false;
        if (p[i][0] === "*") return true;
        if (p[i].indexOf(w[i]) < 0) return false;
      }
      return true;
    });
  }
  // An answer phrase (normalized, the whole of `t`) → {choice, number?}, or
  // null. "answer yes" / "reply no" are answers too. `whole`: t is the whole
  // phrase, so a bare number counts.
  function voiceAnswerWords(t, whole) {
    t = String(t || "").replace(/^(?:answer|reply|say|pick|choose|select) /, "").replace(/ please$/, "");
    if (VOICE_ALWAYS.test(t)) return { choice: "always" };
    if (VOICE_ANS_NO.test(t)) return { choice: "no" };
    if (VOICE_ANS_YES.test(t)) return { choice: "yes" };
    var m = VOICE_ANS_NUM.exec(t) || (whole ? /^(\S+)$/.exec(t) : null);
    var n = m ? voiceNumber(m[1] || m[2]) : 0;
    return n ? { choice: "number", number: n } : null;
  }
  // The control phrase a phrase ENDS with: {kind: "stop"} or (answers: the
  // session is asking) {kind: "answer", choice, number?}, plus `text` (the
  // words before it, as said) and `said` (the phrase itself, as said).
  // The longest match wins: "no thanks" over "thanks". A conversational
  // stop phrase ("that's all") only as the whole phrase (voiceStopBefore),
  // and never while `inFlight` (a stream's committed words so far: the
  // phrase may go on, "that's all I need").
  function voiceTail(text, answers, inFlight) {
    var words = String(text || "").trim().split(/\s+/).filter(Boolean);
    for (var k = Math.min(VOICE_TAIL_MAX, words.length); k >= 1; k--) {
      var t = voiceNorm(words.slice(words.length - k).join(" "));
      var hit = VOICE_W.stop.test(t) ? { kind: "stop" } : null;
      if (!hit && !inFlight && VOICE_W.stopAlone.test(t)) {
        var alone = voiceStopBefore(words.slice(0, words.length - k).join(" "));
        if (alone !== null) {
          return { kind: "stop", text: alone.replace(/[\s,;:.!?-]+$/, ""), said: words.slice(words.length - k).join(" ").replace(/[.!?]+$/, "") };
        }
      }
      if (!hit && answers) {
        hit = voiceAnswerWords(t, k === words.length);
        if (hit) hit.kind = "answer";
      }
      if (hit) {
        hit.text = words.slice(0, words.length - k).join(" ").replace(/[\s,;:.!?-]+$/, "");
        hit.said = words.slice(words.length - k).join(" ").replace(/[.!?]+$/, "");
        return hit;
      }
    }
    // Last, a stop phrase heard a little off at the end ("Dop recording",
    // "stop lisening"; core.voice_words.control_kind reads it the same).
    // Each phrase against its own number of words first ("fix it, top
    // listening" keeps "it"), then voiceSoundTail's split forms.
    var near = null;
    for (var s = 0; s < VOICE_W.stopSaid.length && !near; s++) {
      var n = voiceNorm(VOICE_W.stopSaid[s]).split(" ").length;
      if (words.length >= n && voiceSoundsLike(words.slice(words.length - n).join(" "), VOICE_W.stopSaid[s])) {
        near = { before: words.slice(0, words.length - n).join(" ") };
      }
    }
    near = near || voiceSoundTail(text, VOICE_W.stopSaid);
    // ...and a conversational one heard a letter off, on its own only.
    for (var a = 0; a < VOICE_W.stopAloneSaid.length && !near && !inFlight; a++) {
      var m = voiceNorm(VOICE_W.stopAloneSaid[a]).split(" ").length;
      if (words.length >= m && voiceSoundsLike(words.slice(words.length - m).join(" "), VOICE_W.stopAloneSaid[a])) {
        var ok = voiceStopBefore(words.slice(0, words.length - m).join(" "));
        if (ok !== null) near = { before: ok };
      }
    }
    if (near) {
      var said = voiceNorm(text).split(" ").slice(voiceNorm(near.before).split(" ").filter(Boolean).length).join(" ");
      return { kind: "stop", text: near.before.replace(/[\s,;:.!?-]+$/, ""), said: said };
    }
    return null;
  }
  // A whole phrase that answers ANOTHER session: "session three yes",
  // "session 2, option one", "tell parser no", "answer the login fix
  // always" → {index | name, choice, number?, said}, or null. The name is
  // resolved by the caller (voiceMatchSession).
  function voiceTargetAnswer(text) {
    var t = voiceNorm(text);
    var m = /^session (?:number )?(\S+) (.+)$/.exec(t);
    if (m) {
      var n = voiceNumber(m[1]), a = n ? voiceAnswerWords(m[2], true) : null;
      if (a) { a.index = n; a.said = m[2]; return a; }
      return null;
    }
    m = /^(?:tell|answer|reply to) (.+)$/.exec(t);
    if (!m) return null;
    var words = m[1].split(" ");
    // The longest answer at the end, so "tell parser no thanks" is "no thanks".
    for (var k = Math.min(VOICE_TAIL_MAX, words.length - 1); k >= 1; k--) {
      var said = words.slice(words.length - k).join(" ");
      var hit = voiceAnswerWords(said, true);
      if (hit) {
        hit.name = words.slice(0, words.length - k).join(" ").replace(/ (?:to|with)$/, "");
        hit.said = said;
        return hit;
      }
    }
    return null;
  }

  // --- voice commands (matched on the WHOLE transcript, case- and
  // punctuation-insensitive; anything else is a prompt) -------------------
  function voiceNorm(text) {
    return String(text || "").toLowerCase().replace(/[’`]/g, "'")
      .replace(/[^a-z0-9' ]+/g, " ").replace(/\s+/g, " ").trim();
  }
  // --- the voice words: GET /api/voice → words (Settings → Voice) ----------
  // send ("over": the box goes, listening on), end ("over and out": sent,
  // listening over), clear ("disregard", and "… that / it / all /
  // everything"), stop (a phrase of two words or more ends ANY phrase —
  // "fix it, stop listening"; a one-word one, "stop", and a conversational
  // one, "that's all" / "done talking" (VOICE_STOP_ALONE), only on its own),
  // hush (on
  // its own: the voice stops, the mic listens on) and the wake word (the
  // server hears it; the page only names it). Ours until GET /api/voice says
  // otherwise; the desktop's Settings → Voice changes them (synced), the
  // phone only reads (voiceLoadCfg, on every refetch). A default phrase keeps
  // the spoken variants the router keeps while it is in the list
  // (VOICE_WORD_VARIANTS); a phrase the owner adds is matched whole.
  // voiceWordsApply builds every matcher from them — voiceDictParse,
  // voiceTail's stop, voiceHoldBack, voiceMayBeCommand, VOICE_CMD's hush and
  // stop — longest first, escaped, an apostrophe optional. Two more hearings
  // make them tolerant of the recogniser, both the server's
  // (core.voice_words; tests/unit/data/voice_sounds.json pins all three
  // clients): `words.heard` lists what whisper writes for each default
  // phrase ("ova", "this regard" — folded in beside the variants), and
  // voiceSoundsLike (a small phonetic key with an edit-distance margin) lets
  // a phrase the owner added be heard a letter off ("rodger") — whole, at
  // the end of a phrase (voiceDictParse) or as the whole phrase
  // (voiceIsHush); the stop tail (voiceTail) takes a stop phrase heard a
  // letter off only after every exact reading (as the server and desktop).
  var VOICE_WORDS_DEFAULT = {
    send: ["over"], end: ["over and out", "over, out"], clear: ["disregard"], undo: ["scratch that"],   // not "undo that": "can you undo that" is words for the agent
    stop: ["stop", "stop listening", "mic off", "pause listening", "that's all", "done talking"],
    hush: ["stop talking", "be quiet", "quiet", "hush", "shut up", "enough"],
    wake: "mindflock",
  };
  var VOICE_WORD_KINDS = ["send", "end", "clear", "stop", "hush", "undo"];
  // The stop forms that are also ordinary English endings ("…so make sure
  // that that's all"): they stop only said on their own, a filler before
  // them allowed (VOICE_STOP_FILLERS) or an end phrase ("over and out,
  // that's all"). The defaults "that's all" and "done talking", their
  // variants and heard forms — core.voice_words STOP_ALONE and
  // lib/voiceWords STOP_ALONE, the same list (test_voice_stop_alone.py).
  // A one-word stop phrase is whole-only too (voiceStopAlone).
  var VOICE_STOP_ALONE = [
    "stop",
    "that's all", "that is all", "that's al", "that's hall",
    "done talking", "i'm done talking", "i am done talking", "done talkin", "dun talking", "done torking", "then talking",
  ];
  var VOICE_STOP_FILLERS = ["ok", "okay", "um", "umm", "uh", "uhm", "er", "erm", "ah", "hmm", "oh", "so", "well", "alright"];
  function voiceStopAlone(p) {
    var k = voiceNorm(p).replace(/'/g, "");
    return k.indexOf(" ") < 0 || VOICE_STOP_ALONE.some(function (a) { return a.replace(/'/g, "") === k; });
  }
  // The words before a lone stop phrase that leave it alone: fillers only
  // ("Okay, that's all.") → "" (never typed), an end phrase at their end →
  // them (voiceStopPhrase sends, then stops); else null: it is dictation.
  function voiceStopBefore(before) {
    var ws = voiceNorm(before).replace(/'/g, "").split(" ").filter(Boolean);
    if (ws.every(function (w) { return VOICE_STOP_FILLERS.indexOf(w) >= 0; })) return "";
    return voiceDictParse(before).kind === "out" ? before : null;
  }
  var VOICE_WORD_VARIANTS = {
    "stop listening": ["stop recording", "stop dictating", "stop the mic", "stop the microphone"],
    "mic off": ["microphone off"],
    "that's all": ["that is all"],
    "done talking": ["i'm done talking", "i am done talking"],
    "stop talking": ["stop speaking", "stop reading", "stop saying that", "ok stop", "okay stop"],
    "enough": ["that's enough", "that is enough", "enough talking", "enough of that"],
  };
  // ...and, said on its own only (the stop command, never a phrase's end:
  // "turn the mic" may be words), the router's "turn off the mic".
  var VOICE_WORD_CMD_VARIANTS = {
    "mic off": ["turn off the mic", "turn off the microphone", "turn the mic off", "turn the microphone off"],
  };
  var VOICE_CLEAR_TAILS = ["that", "it", "all", "everything"];
  var VOICE_W = null;   // {words, dict, stop, stopCmd, hush, holdStop, holdAlways, mayCmd}
  // The words as GET /api/voice sends them → every kind present: a kind
  // missing, empty or not a list of phrases is ours.
  function voiceWordsClean(raw) {
    var src = raw && typeof raw === "object" ? raw : {}, w = {};
    VOICE_WORD_KINDS.forEach(function (k) {
      var got = [];
      (Array.isArray(src[k]) ? src[k] : []).forEach(function (p) {
        p = typeof p === "string" ? p.toLowerCase().replace(/[’`]/g, "'").replace(/\s+/g, " ").trim() : "";
        if (voiceNorm(p) && got.indexOf(p) < 0) got.push(p);
      });
      w[k] = got.length ? got : VOICE_WORDS_DEFAULT[k].slice();
    });
    var wake = typeof src.wake === "string" ? src.wake.toLowerCase().replace(/\s+/g, " ").trim() : "";
    w.wake = /^[a-z]+(?: [a-z]+)?$/.test(wake) ? wake : VOICE_WORDS_DEFAULT.wake;
    // What the recogniser writes for them (the server's `heard`): every
    // kind a list, empty when the server sent none (an older one, or the
    // owner's own phrases); never a phrase itself; at most VOICE_HEARD_MAX.
    var heard = src.heard && typeof src.heard === "object" ? src.heard : {};
    w.heard = {};
    VOICE_WORD_KINDS.concat("wake").forEach(function (k) {
      var own = k === "wake" ? [w.wake] : w[k], got = [];
      (Array.isArray(heard[k]) ? heard[k] : []).forEach(function (p) {
        p = typeof p === "string" ? p.toLowerCase().replace(/[’`]/g, "'").replace(/\s+/g, " ").trim() : "";
        if (voiceNorm(p) && own.indexOf(p) < 0 && got.indexOf(p) < 0 && got.length < VOICE_HEARD_MAX) got.push(p);
      });
      w.heard[k] = got;
    });
    return w;
  }
  var VOICE_HEARD_MAX = 24;
  // --- the sound of a phrase (core.voice_words sound_key / sounds_like, kept identical) ---
  // The key's rewrites, in order, on the lower-cased letters and digits of a
  // phrase run together — the server's _SOUND_RULES, pattern for pattern.
  var VOICE_SOUND_RULES = [
    [/^[kgp]n/g, "n"], [/^wr/g, "r"], [/^x/g, "s"], [/^wh/g, "w"], [/mb$/g, "m"],
    [/x/g, "ks"], [/ph/g, "f"], [/sch/g, "sk"], [/ch/g, "X"], [/sh/g, "X"], [/th/g, "0"],
    [/gh$/g, "f"], [/gh/g, ""], [/ck/g, "k"], [/q/g, "k"], [/c(?=[eiy])/g, "s"], [/c/g, "k"],
    [/dg(?=[eiy])/g, "j"], [/g(?=[eiy])/g, "j"], [/b/g, "p"], [/d/g, "t"], [/v/g, "f"], [/z/g, "s"], [/g/g, "k"],
  ];
  function voiceLetters(text) { return String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, ""); }
  // A compact phonetic key: "over" → "ofr", "roger" and "rodger" → "rjr".
  function voiceSoundKey(text) {
    var s = voiceLetters(text);
    if (!s) return "";
    for (var i = 0; i < VOICE_SOUND_RULES.length; i++) s = s.replace(VOICE_SOUND_RULES[i][0], VOICE_SOUND_RULES[i][1]);
    if (!s) return "";
    return (s[0] + s.slice(1).replace(/[aeiouhwy]/g, "")).replace(/(.)\1+/g, "$1");
  }
  // Damerau–Levenshtein distance (two letters swapped count one).
  function voiceEdits(a, b) {
    var d = [], i, j;
    for (i = 0; i <= a.length; i++) { d.push([i]); for (j = 1; j <= b.length; j++) d[i].push(i ? 0 : j); }
    for (i = 1; i <= a.length; i++) {
      for (j = 1; j <= b.length; j++) {
        var cost = a[i - 1] === b[j - 1] ? 0 : 1;
        d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
      }
    }
    return d[a.length][b.length];
  }
  // How many letters may differ for a phrase of n letters: two from eight
  // up, one from five, none below — a four-letter word is only ever itself.
  function voiceSlack(n) { return n >= 8 ? 2 : n >= 5 ? 1 : 0; }
  // Is `said` `phrase` heard a little off? Their letters within voiceSlack
  // edits AND one key (one key edit from five key letters); a phrase of
  // eight letters or more also takes a same-key homophone one letter
  // further off, about as long. "rodger" is "roger"; "hover" and "ever" are
  // not "over"; "over and" is not "over and out".
  function voiceSoundsLike(said, phrase) {
    var a = voiceLetters(said), b = voiceLetters(phrase);
    if (!a || !b) return false;
    if (a === b) return true;
    var d = voiceEdits(a, b), n = voiceSlack(b.length), ka = voiceSoundKey(a), kb = voiceSoundKey(b);
    if (d <= n) return ka === kb || (kb.length >= 5 && voiceEdits(ka, kb) <= 1);
    return b.length >= 8 && d === n + 1 && Math.abs(a.length - b.length) <= 1 && ka === kb;
  }
  // The last words of `text` that sound like one of `phrases` (the longest
  // first, one word more than it has allowed for a split like "rod ger") →
  // {before, phrase} (the words before it, trailing punctuation dropped;
  // the phrase as the owner set it), else null. `tails`: words that may
  // follow a phrase and still count ("… that").
  // `lead`: a tail that is not the whole utterance must also start with the
  // phrase's first letter (the clear words — a false clear throws the draft
  // away: "in this regard" is dictation, "dis regards" clears).
  function voiceSoundTail(text, phrases, tails, lead) {
    var toks = String(text || "").trim().split(/\s+/).filter(Boolean), idx = [];
    toks.forEach(function (t, i) { if (voiceLetters(t)) idx.push(i); });
    if (!idx.length) return null;
    var ordered = phrases.filter(voiceLetters).sort(function (a, b) { return voiceLetters(b).length - voiceLetters(a).length; });
    if (!ordered.length) return null;
    var most = Math.max.apply(null, ordered.map(function (p) { return voiceNorm(p).split(" ").length; })) + 1;
    var ends = [idx.length];
    if (idx.length > 1 && (tails || []).indexOf(voiceLetters(toks[idx[idx.length - 1]])) >= 0) ends.push(idx.length - 1);
    for (var e = 0; e < ends.length; e++) {
      for (var k = Math.min(most, ends[e]); k >= 1; k--) {
        var said = idx.slice(ends[e] - k, ends[e]).map(function (i) { return voiceLetters(toks[i]); }).join("");
        for (var j = 0; j < ordered.length; j++) {
          if (lead && k < ends[e] && said.charAt(0) !== voiceLetters(ordered[j]).charAt(0)) continue;
          if (voiceSoundsLike(said, ordered[j])) {
            return { before: toks.slice(0, idx[ends[e] - k]).join(" ").replace(/[\s,.!?]+$/, ""), phrase: ordered[j] };
          }
        }
      }
    }
    return null;
  }
  // --- a phrase said TO MindFlock: it starts with the wake word (core.voice_words
  // wake_at / wake_rest, kept identical; tests/unit/data/voice_sounds.json `wake`) ---
  var VOICE_WAKE_LEADS = ["hey", "ok", "okay", "please", "ask"];
  // The default's forms that address MindFlock with no pause after them.
  var VOICE_WAKE_PLAIN = ["mindflock", "mind flock", "mine flock", "minflock", "min flock",
                          "mindlock", "mind lock", "mindflog", "mind flog", "minh flock"];
  // The default as it SOUNDS (the server's WAKE_SOUND, pattern for pattern):
  // first+second ("mind fog", "mindful", "mindfulout") or my+my_second ("my clock").
  var VOICE_WAKE_SOUND = {
    first: "(?:mind|mined|mine|mynd|min|minh|mint|mend|men|myn)",
    second: "(?:(?:[fcbpkg]l|fr|ph)[aeiouy]|f[aou])[a-z]{0,5}",
    my: "(?:my|mi|mai)",
    my_second: "(?:[fck]l|fr|f)[ou][a-z]{0,4}",
  };
  var VOICE_WAKE_RX = (function (S) {
    return {
      one: new RegExp("^(?:" + S.first + S.second + "|" + S.my + S.my_second + ")$"),
      first: new RegExp("^" + S.first + "$"), second: new RegExp("^" + S.second + "$"),
      my: new RegExp("^" + S.my + "$"), mySecond: new RegExp("^" + S.my_second + "$"),
    };
  })(VOICE_WAKE_SOUND);
  // "Mindful" and the word's last sound as a word ("Mindful, I'll", "Mindful luck").
  var VOICE_WAKE_TAILS = ["ill", "ive", "luck", "lock", "look", "out"];
  var VOICE_WAKE_NEAR = 2;
  var VOICE_WAKE_MINE = ["my", "mi", "mai", "me"];   // a "my"-led two-word form wants a pause after it
  // What a request to MindFlock starts with: the gate a misheard wake word
  // must pass mid-dictation (navigation and questions; nothing that sends).
  var VOICE_WAKE_ASKS = ["open", "opened", "go", "show", "tell me", "which", "what", "whats", "where", "who", "how",
    "list", "start", "new", "create", "spin", "switch", "next", "previous", "session", "scroll",
    "page", "read", "summarize", "summarise", "status", "help", "turn", "focus", "jump"];
  var VOICE_WAKE_ASK_FILLERS = ["please", "um", "uh", "so", "now", "ok", "okay"];
  var VOICE_WAKE_ASK_YOU = ["can", "could", "would", "will"];
  var VOICE_WAKE_PAUSE = /[,.:;!?—–-]$/;
  // After a wake word said with no pause, the rest of what makes it a request
  // TO MindFlock (beside VOICE_WAKE_ASKS and the page's own commands): a
  // question word, an inverted question, an imperative the assistant does —
  // "MindFlock should restart the server" is about it, typed
  // (core.voice_router _ADDRESS_RE: the same rule).
  var VOICE_ADDRESS_RE = new RegExp("^(?:(?:please|um|uh|so|now|ok|okay) ){0,2}" +
    "(?:(?:can|could|would|will) you (?:please )?)?" +
    "(?:why|when|hows|whos" +
    "|(?:can|could|should|do|does|would|will) (?:i|we|you)" +
    "|(?:is|are) there|is it" +
    "|close|hide|toggle|enable|disable|mute|unmute|set|change|send|tell|type" +
    "|approve|deny|pause|resume|ship|merge|delete|remove|kill|explain" +
    "|describe|find|search|give me|remind me)\\b");
  // Is a phrase that starts with the wake word (`rest`: the words after it,
  // voiceWakeRestOf) said TO MindFlock? The wake word alone, or with the pause
  // the recogniser writes after a name said to it ("MindFlock, …"), or before
  // a request (voiceWakeAsks, VOICE_ADDRESS_RE, a command of the page's).
  function voiceWakeAddressed(text, rest) {
    rest = String(rest || "").trim();
    if (!rest) return true;
    var toks = String(text || "").trim().split(/\s+/).filter(Boolean);
    var wake = toks[toks.length - rest.split(/\s+/).length - 1] || "";
    if (VOICE_WAKE_PAUSE.test(wake)) return true;
    if (voiceWakeAsks(rest)) return true;
    if (VOICE_ADDRESS_RE.test(voiceNorm(rest).replace(/'/g, ""))) return true;
    return voiceCommand(rest) !== null;
  }
  // A token's matcher words: lower case, apostrophes dropped, the rest a break.
  function voiceWakeWords(t) {
    return String(t || "").toLowerCase().replace(/['’]/g, "").split(/[^a-z0-9]+/).filter(Boolean);
  }
  function voiceWakeApos(toks) { return /['’]/.test(toks.join("")); }
  // The words (cleaned, voiceWordsClean) the wake checks read: the page's.
  function voiceWakeOf(w) { return w || (VOICE_W ? VOICE_W.words : voiceWordsClean(null)); }
  // Whether `ws` (one or two matcher words) are the DEFAULT wake word as heard:
  // "word" | "form" | "sound" | "near", else "" (core.voice_words.wake_like).
  function voiceWakeLike(ws, w) {
    ws = ws.filter(Boolean);
    if (!ws.length || ws.length > 2) return "";
    var heard = ws.join(""), word = VOICE_WORDS_DEFAULT.wake, R = VOICE_WAKE_RX;
    if (heard === word) return "word";
    if ((voiceWakeOf(w).heard.wake || []).map(voiceLetters).indexOf(heard) >= 0) return "form";
    if (ws.length === 1 && R.one.test(heard)) return "sound";
    if (ws.length === 2 && ((R.first.test(ws[0]) && R.second.test(ws[1])) || (R.my.test(ws[0]) && R.mySecond.test(ws[1])) ||
        (ws[0] === "mindful" && VOICE_WAKE_TAILS.indexOf(ws[1]) >= 0))) return "sound";
    if (Math.abs(heard.length - word.length) <= VOICE_WAKE_NEAR && voiceEdits(heard, word) <= VOICE_WAKE_NEAR) return "near";
    return "";
  }
  // The words after a leading wake form are a request (or nothing).
  function voiceWakeAsks(text) {
    var ws = voiceWakeWords(text), i = 0;
    if (!ws.length) return true;
    while (i < ws.length && i < 2 && VOICE_WAKE_ASK_FILLERS.indexOf(ws[i]) >= 0) i++;
    if (i + 1 < ws.length && VOICE_WAKE_ASK_YOU.indexOf(ws[i]) >= 0 && ws[i + 1] === "you") i += 2;
    if (i >= ws.length) return false;
    return VOICE_WAKE_ASKS.indexOf(ws[i]) >= 0 || VOICE_WAKE_ASKS.indexOf(ws.slice(i, i + 2).join(" ")) >= 0;
  }
  function voiceWakeSpan(span, w) {
    var ws = [];
    span.forEach(function (t) { ws = ws.concat(voiceWakeWords(t)); });
    if (voiceWakeApos(span)) {
      var tail = span.length === 2 && !voiceWakeApos(span.slice(0, 1)) && ws[0] === "mindful";
      if (!tail || ["ill", "ive"].indexOf(ws[ws.length - 1]) < 0) return "";
    }
    return voiceWakeLike(ws, w);
  }
  // The index of the whitespace token after a LEADING wake word, else null
  // (core.voice_words.wake_at): a lead word may come first; the word, a
  // WAKE_PLAIN form, a heard form or a sound-alike with a pause after it, or
  // the default as it sounds before a request ("Mindful, I'll open settings").
  function voiceWakeAt(text, w) {
    w = voiceWakeOf(w);
    var toks = String(text || "").trim().split(/\s+/).filter(Boolean);
    var own = (w.wake || "").toLowerCase().replace(/\s+/g, " ").trim() || VOICE_WORDS_DEFAULT.wake;
    var names = own === VOICE_WORDS_DEFAULT.wake ? [own] : [own, VOICE_WORDS_DEFAULT.wake];
    var plain = VOICE_WAKE_PLAIN.concat([own]).map(voiceLetters), heard = (w.heard.wake || []).map(voiceLetters);
    var start = toks.length > 1 && VOICE_WAKE_LEADS.indexOf(voiceWakeWords(toks[0]).join(" ")) >= 0 ? 1 : 0;
    for (var k = 1; k <= 2; k++) {
      var span = toks.slice(start, start + k);
      if (span.length < k) continue;
      var said = span.map(function (t) { return voiceWakeWords(t).join(""); }).join("");
      if (!said) continue;
      var paused = VOICE_WAKE_PAUSE.test(span[span.length - 1]);
      if (!voiceWakeApos(span)) {
        if (plain.indexOf(said) >= 0) return start + k;
        if (paused && (heard.indexOf(said) >= 0 || names.some(function (n) { return voiceSoundsLike(said, n); }))) return start + k;
      }
      // "my flock open settings" is about one's flock: a "my"-led form wants the pause.
      var mine = k === 2 && VOICE_WAKE_MINE.indexOf(voiceWakeWords(span[0]).join(" ")) >= 0;
      if (voiceWakeSpan(span, w) && (paused || !mine) && voiceWakeAsks(toks.slice(start + k).join(" "))) return start + k;
    }
    return null;
  }
  // The words after the leading wake word ("" when none), else null; a first
  // "opened" after "Mindful, I've" read as "open" (core.voice_words.wake_rest).
  function voiceWakeRest(text, w) {
    var at = voiceWakeAt(text, w);
    if (at === null) return null;
    var toks = String(text || "").trim().split(/\s+/).filter(Boolean);
    var rest = toks.slice(at).join(" ").replace(/^[\s:;,.!?—–-]+/, "").trim();
    if (at >= 1 && voiceWakeWords(toks[at - 1]).join(" ") === "ive") rest = rest.replace(/^opened\b/i, "open");
    return rest;
  }
  // The phrases with their variants and (`heard`: the server's forms for
  // that kind) what is heard for them, normalized, each once.
  function voiceWordsWide(list, heard) {
    var out = [];
    list.forEach(function (p) {
      [p].concat(VOICE_WORD_VARIANTS[p] || []).forEach(function (q) {
        q = voiceNorm(q);
        if (q && out.indexOf(q) < 0) out.push(q);
      });
    });
    (heard || []).forEach(function (q) { q = voiceNorm(q); if (q && out.indexOf(q) < 0) out.push(q); });
    return out;
  }
  // ...and once more without their apostrophes ("thats all"): what a
  // held-back guess may be the start of.
  function voiceWordsBare(list) {
    var out = list.slice();
    list.forEach(function (p) { var q = p.replace(/'/g, ""); if (out.indexOf(q) < 0) out.push(q); });
    return out;
  }
  // One alternation, longest first: each word escaped, its apostrophe
  // optional (`apos`: what an apostrophe may be), the words joined by `sep`.
  // No phrases → a group that never matches.
  function voiceWordsAlt(list, sep, apos) {
    var alts = list.map(voiceNorm).filter(function (p, i, a) { return p && a.indexOf(p) === i; })
      .sort(function (a, b) { return b.length - a.length; })
      .map(function (p) {
        return p.split(" ").map(function (t) {
          return t.replace(/[\\^$.*+?()[\]{}|\/-]/g, "\\$&").replace(/'/g, apos + "?");
        }).join(sep);
      });
    return alts.length ? "(?:" + alts.join("|") + ")" : "(?!)";
  }
  function voiceWordsApply(raw) {
    var w = voiceWordsClean(raw), R = "[\\s,.!?]+", H = w.heard;
    var stop = voiceWordsWide(w.stop, H.stop), hush = voiceWordsWide(w.hush, H.hush);
    var clear = voiceWordsWide(w.clear, H.clear), tails = [];
    var send = voiceWordsWide(w.send, H.send), end = voiceWordsWide(w.end, H.end);
    var undo = voiceWordsWide(w.undo, H.undo);
    clear.forEach(function (p) { VOICE_CLEAR_TAILS.forEach(function (t) { tails.push(p + " " + t); }); });
    VOICE_W = {
      words: w,
      // voiceDictParse, on the text as said: (before)(end)|(clear …that)|send
      // — each the owner's phrases and what is heard for them.
      dict: new RegExp("^(.*?)[\\s,.!?]*\\b(?:(" + voiceWordsAlt(w.end.concat(H.end), R, "['’]") + ")|(" + voiceWordsAlt(w.clear.concat(H.clear), R, "['’]") +
        "(?:\\s+(?:" + VOICE_CLEAR_TAILS.join("|") + "))?)|" + voiceWordsAlt(w.send.concat(H.send), R, "['’]") + ")[.!?\\s]*$", "i"),
      // On normalized words: a stop phrase at the end (two words or more,
      // not a conversational one), a conversational one (the whole phrase:
      // voiceTail), the stop command and the hush phrase (the whole phrase).
      stop: new RegExp("^" + voiceWordsAlt(stop.filter(function (p) { return p.indexOf(" ") > 0 && !voiceStopAlone(p); }), " ", "'") + "$"),
      stopAlone: new RegExp("^" + voiceWordsAlt(stop.filter(function (p) { return p.indexOf(" ") > 0 && voiceStopAlone(p); }), " ", "'") + "$"),
      // ...and those phrases as said, for voiceTail's sound-alike stop.
      stopSaid: stop.filter(function (p) { return p.indexOf(" ") > 0 && !voiceStopAlone(p); }),
      stopAloneSaid: stop.filter(function (p) { return p.indexOf(" ") > 0 && voiceStopAlone(p); }),
      stopCmd: new RegExp("^" + voiceWordsAlt(stop.concat(w.stop.indexOf("mic off") >= 0 ? VOICE_WORD_CMD_VARIANTS["mic off"] : []), " ", "'") + "$"),
      hush: new RegExp("^" + voiceWordsAlt(hush, " ", "'") + "$"),
      // voiceUndoParse, on normalized words: an undo phrase at the END.
      undo: new RegExp("^(?:(.*) )?" + voiceWordsAlt(undo, " ", "'") + "$"),
      holdStop: voiceWordsBare(stop),
      holdAlways: voiceWordsBare(send.concat(end, clear, tails, hush, undo)),
      // voiceMayBeCommand's patterns: one slot per word ("that's|thats").
      mayCmd: voiceWordsBare(stop.concat(hush)).map(function (p) { return p.split(" ").map(function (x) { return [x]; }); }),
    };
    return w;
  }
  voiceWordsApply(null);   // ours, until GET /api/voice says
  // The first phrase of a kind, quoted, for a hint: “over”.
  function voiceSaid(kind) { return "“" + VOICE_W.words[kind][0] + "”"; }
  // The wake word as the page names it: “MindFlock”, “Hey Jarvis”.
  function voiceWakeName() {
    var w = VOICE_W.words.wake;
    return w === VOICE_WORDS_DEFAULT.wake ? "MindFlock" : w.replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); });
  }
  // By number and by step before by name: "go to session two" is row two.
  // focus / open / show / select <name> switch only on a session whose
  // name starts so (voiceRouted) — "open the readme" stays a prompt.
  // hush ("stop talking") is not "stop": it cuts the voice, the mic goes on.
  var VOICE_CMD = [
    { kind: "hush",     words: "hush" },   // the owner's (VOICE_W)
    { kind: "cancel",   re: /^(?:cancel|never ?mind|forget it)$/ },   // "scratch that" is the undo radio word (voiceUndoParse)
    { kind: "switch_back", re: /^(?:(?:go|switch|take me) back|back|go back to the (?:last|previous) one|(?:the )?last session|the one before)$/ },
    { kind: "where",    re: /^(?:where am i|(?:which|what) session is this|what session am i (?:in|on))$/ },
    { kind: "switch_index", re: /^(?:(?:switch|go|change|jump|move) (?:over )?to |focus (?:on )?|open |show |select )?session (?:number )?(\S+|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[ -](?:one|two|three|four|five|six|seven|eight|nine))$/ },
    { kind: "switch_rel", re: /^(?:(?:switch|go|change|jump|move) (?:over )?to |focus (?:on )?|open |show |select )?(?:the )?(next|previous|prev) (?:session|one)$/ },
    { kind: "switch",   re: /^(?:switch|go|change|jump) (?:over )?to (.+)$/ },
    { kind: "focus",    re: /^(?:focus(?: on)?|open|show|select) (.+)$/ },
    { kind: "question", re: /^(?:what(?: is|'s| was) (?:it|that) asking(?: me)?(?: for)?|what does it (?:want|need)(?: from me)?|what(?: is|'s| was) the question)$/ },
    { kind: "needs",    re: /^(?:what|who) needs (?:me|attention|my attention)$/ },
    { kind: "status",   re: /^(?:what'?s it doing|what is it doing|status|what'?s happening|what'?s going on)$/ },
    { kind: "read",     re: /^(?:what did it (?:say|reply|answer)|read (?:me )?(?:it|that|the (?:last )?reply|its (?:last )?reply))$/ },
    { kind: "condense", re: /^(?:summari[sz]e(?: that| it)?|summary)$/ },
    { kind: "repeat",   re: /^(?:say that again|repeat(?: that)?)$/ },
    { kind: "off",      re: /^(?:voice off|turn voice off|turn off voice)$/ },
    { kind: "stop",     words: "stopCmd" },
  ];
  function voiceCommand(text) {
    var n = voiceNorm(text);
    if (VOICE_W.hush.test(n)) return { kind: "hush", arg: "" };   // before the "okay" goes: "okay stop" is not "stop"
    var t = n.replace(/^(?:ok|okay|hey|please) /, "").replace(/ please$/, "");
    for (var i = 0; i < VOICE_CMD.length; i++) {
      var m = (VOICE_CMD[i].re || VOICE_W[VOICE_CMD[i].words]).exec(t);
      if (m) return { kind: VOICE_CMD[i].kind, arg: (m[1] || "").trim() };
    }
    return null;
  }
  // "Stop talking" is the one command matched here before the router: it
  // must act in every mode (a dialog, the ask sheet's field) and never wait.
  // The whole phrase: the owner's hush words, their variants and what is
  // heard for them (VOICE_W.hush), an "ok" / "okay" / "hey" / "please"
  // before and a "please" / "now" after allowed — or a letter off one of
  // the owner's (voiceSoundsLike: "pipe town").
  function voiceIsHush(text) {
    var c = voiceCommand(text);
    if (c && c.kind === "hush") return true;
    var t = voiceNorm(text).replace(/^(?:ok|okay|hey|please) /, "").replace(/ (?:please|now)$/, "");
    if (!t) return false;
    if (VOICE_W.hush.test(t)) return true;
    return VOICE_W.words.hush.some(function (p) { return voiceSoundsLike(t, p); });
  }
  // A streamed guess that ENDS in a control phrase → {word, send, text}
  // (null: none): "over" / "over and out" send (the longer one first, as
  // voiceDictParse reads them), "disregard", a stop phrase and "stop
  // talking" do not need the accurate words. ServerSTT acts on it once the
  // voice has been quiet VOICE_CONTROL_TAIL_MS (controlFire).
  function voiceGuessControl(text) {
    var t = String(text || "").trim();
    if (!t) return null;
    var p = voiceDictParse(t);
    var W = VOICE_W.words;   // the word, as Diagnostics names it: the owner's
    if (p.kind === "over" || p.kind === "out") return { word: p.kind === "out" ? W.end[0] : W.send[0], send: true, text: t };
    if (p.kind === "disregard") return { word: W.clear[0], send: false, text: t };
    if (voiceTail(t, false)) return { word: "stop", send: false, text: t };
    if (voiceIsHush(p.text || t)) return { word: "stop talking", send: false, text: t };
    return null;
  }
  // The send a control word made is going out (POST /send — the Enter):
  // how long from the word's end, for the trace and Diagnostics
  // (*over → sent 0.9 s*).
  function voiceCtlSent() {
    var c = voice.rec.ctl;
    if (!c || !c.word || c.sentMs !== undefined || Date.now() - c.at > VOICE_CONTROL_END_MS + 5000) return;
    c.sentMs = Date.now() - c.wordEnd;
    if (voice.rec.trace) { voice.rec.trace.sent = c.sentMs; voice.rec.trace.sentWord = c.word; }
    if (voiceDebugOn()) { try { console.log("[voice] " + c.word + " → sent " + (c.sentMs / 1000).toFixed(1) + " s"); } catch (e) {} }
  }
  function voiceRunCommand(cmd) {
    switch (cmd.kind) {
      case "hush": voiceHush(); return;
      case "cancel": voiceIdle("Dropped"); return;
      case "switch":
      case "focus": voiceSwitch(cmd.arg); return;
      case "switch_index":
        if (voiceNumber(cmd.arg)) voiceSwitchIndex(voiceNumber(cmd.arg)); else voiceSwitch(cmd.arg);
        return;
      case "switch_rel": voiceSwitchRel(cmd.arg === "next" ? 1 : -1); return;
      case "switch_back": voiceSwitchBack(); return;
      case "where": voiceWhere(); return;
      case "question": voiceQuestion(voice.session); return;
      case "stop": voiceIdle(vbox().value.trim() ? voiceKept() : undefined); return;
      case "needs": voiceNeedsMe(); return;
      case "status": voiceStatus(); return;
      case "condense": voiceCondense(); return;
      case "read": voiceReadLast(); return;
      case "repeat":
        speakLine(voice.lastLine || "Nothing to repeat yet.").then(function (ok) { if (ok) voiceIdle(); });
        return;
      case "off":
        if (voice.session) voiceSetFlag(voice.session, false);
        voiceOff();
        return;
      default: voiceIdle(); return;
    }
  }

  // --- the router: POST /api/voice/route --------------------------------------
  // The server says what a phrase said into an empty box is: a prompt (the
  // words stay for the current session), a switch, a new session it has
  // already created, a line to say, or one of the bare commands. Anything
  // else — a non-200, the network, VOICE_ROUTE_TIMEOUT_MS, an older server
  // that answers {} — is null, and the local VOICE_CMD table decides, so
  // the page works offline too. A kind this page does not know (a newer
  // server) is a prompt: the words stay words. `session`: the session the
  // phrase is about (an answer by row number asks again with its title).
  var VOICE_ROUTE_KINDS = ["prompt", "switch", "new", "ambiguous", "no-session", "new-failed", "list",
                           "needs", "status", "cancel", "stop", "off", "repeat", "condense",
                           "switch_index", "switch_rel", "answer", "question", "hush"];
  VOICE_ROUTE_KINDS.push("ask", "read", "early");
  VOICE_ROUTE_KINDS.push("scroll", "interrupt", "switch_back", "where", "commands");
  // What the router last asked back ("Which one: a or b?", "In which
  // project?"): its answer's `pending`, sent with the next phrase so the
  // router reads that phrase as the pick, the project or the task — for
  // VOICE_PENDING_MS, then the question is forgotten. Any answer without a
  // `pending` drops it.
  var VOICE_PENDING_MS = 30000;
  function voicePendingTake() {
    var p = voice.routePending;
    if (!p || Date.now() - p.at > VOICE_PENDING_MS) { voice.routePending = null; return null; }
    return p.data;
  }
  function voicePendingKeep(res) {
    voice.routePending = res && res.pending && typeof res.pending === "object" ? { data: res.pending, at: Date.now() } : null;
  }
  // A phrase asked about already, on its guess, while /end made the final
  // (voiceRouteEarly): that answer, when the final words are the same
  // (fresh: always ask).
  function voiceRoute(text, session, fresh, spokeAt) {
    var L = voiceListen_, early = L.early;
    if (!fresh) L.early = null;
    if (!fresh && early && !session && early.gen === L.gen && early.norm === voiceNorm(text) && Date.now() - early.at < VOICE_EARLY_MAX_MS) {
      voice.routeEarlyUsed = (voice.routeEarlyUsed || 0) + 1;
      return early.answer;
    }
    var aborter = window.AbortController ? new AbortController() : null;
    var timer = null;
    var late = new Promise(function (resolve) {
      timer = setTimeout(function () {
        if (aborter) { try { aborter.abort(); } catch (e) {} }
        voice.lastRoute = "timed out — the local table";
        voice.routeWhy = "timeout";
        resolve(null);
      }, VOICE_ROUTE_TIMEOUT_MS);
    });
    var asked = fetch("/api/voice/route", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(voiceRouteBody(text, session || voice.session || current, spokeAt)),
      signal: aborter ? aborter.signal : undefined,
    }).then(function (r) {
      if (!r.ok) { voice.lastRoute = "HTTP " + r.status + " — the local table"; voice.routeWhy = "http"; return null; }
      return r.json().catch(function () { return null; }).then(function (j) {
        if (!j || typeof j !== "object" || !j.kind) {
          voice.lastRoute = "no answer — the local table";
          voice.routeWhy = "empty";
          return null;
        }
        voicePendingKeep(j);
        voice.routeWhy = "";
        if (VOICE_ROUTE_KINDS.indexOf(j.kind) < 0) {
          // A newer server's kind: typed as words, and the strip says so.
          voice.lastRoute = String(j.kind) + " (unknown here: a prompt)";
          return { kind: "unknown", said: String(j.kind) };
        }
        voice.lastRoute = String(j.kind) + (j.kind === "switch_index" || (j.kind === "answer" && j.index) ? " " + j.index
                        : j.kind === "switch_rel" ? " " + (Number(j.delta) > 0 ? "+" : "") + j.delta
                        : j.kind === "answer" ? " " + (j.choice || "") + (j.dialog_id ? " (dialog)" : j.no_dialog ? " (no dialog)" : "") : "");
        return j;
      });
    }).catch(function () {
      if (!voice.lastRoute || voice.lastRoute.indexOf("timed out") < 0) { voice.lastRoute = "unreachable — the local table"; voice.routeWhy = "net"; }
      return null;
    });
    return Promise.race([asked, late]).then(function (j) { clearTimeout(timer); return j; });
  }
  // "over" (or "over and out") heard at the end of the streamed guess
  // (ServerSTT's controlFire), before /end's final: the strip says
  // "Sending…" at once, and a first phrase into the empty box goes to the
  // router NOW, so its answer is in hand when the final comes (voiceHeard
  // takes it when the final's words are the guess's; else it asks again).
  // Routing only — nothing acts before the final — and never a phrase whose
  // routing could act by itself (voiceRouteSafe).
  var VOICE_EARLY_MAX_MS = 10000;   // an early answer this old is not used
  function voiceRouteEarly(text, mode, spokeAt) {
    var L = voiceListen_;
    L.early = null;
    if (mode === "dialog") return;
    var p = voiceDictParse(voiceEchoStrip(text));
    if (p.kind !== "over" && p.kind !== "out") return;
    // The box as it was before the phrase (its guess is in it now).
    var G = voice.guess, cur = composeEl.value;
    var base = G.box === composeEl && G.typed && cur.slice(cur.length - G.typed.length) === G.typed ? cur.slice(0, cur.length - G.typed.length) : cur;
    var routed = !voice.box && !!p.text && !base.trim() && !L.routing;
    if (!routed || !voiceMayBeCommand(p.text)) voiceStripNote("Sending…");
    if (!routed || !voiceRouteSafe(p.text)) return;
    L.early = { norm: voiceNorm(p.text), gen: L.gen, at: Date.now(), answer: voiceRoute(p.text, "", true, spokeAt) };
  }
  // Moonshine's text of the phrase being routed (the last /end's `heard`,
  // its radio word off as the final's is), when that /end's final is this
  // phrase — else "".
  var VOICE_HEARD_MAX_MS = 15000;
  function voiceHeardFor(text) {
    var h = voice.heardEnd;
    if (!h || Date.now() - h.at > VOICE_HEARD_MAX_MS) return "";
    var t = voiceNorm(text), fin = voiceNorm(h.final), cut = voiceNorm(voiceDictParse(h.final).text);
    if (!t || (t !== fin && t !== cut)) return "";
    return voiceDictParse(String(h.heard)).text.trim();
  }
  // May this phrase go to the router before its final words? Not while the
  // router waits for an answer to its own question (`pending`: the pick, a
  // new session's project or task), and not when it may start a session
  // (the router's "new": any "session", "agent" or "spin" in it) — those
  // act on the server, so they are asked once, with the final words.
  function voiceRouteSafe(text) {
    var p = voice.routePending;
    if (p && Date.now() - p.at <= VOICE_PENDING_MS) return false;
    return !/(?:^| )(?:sessions?|agents?|spin)(?: |$)/.test(voiceNorm(text));
  }
  function voiceRouteBody(text, session, spokeAt) {
    var body = { text: text, session: session }, pending = voicePendingTake();
    if (pending) body.pending = pending;
    var heard = voiceHeardFor(text);
    if (heard) body.heard = heard;
    // When the phrase began — as an age at send time, so the server reads
    // it on its own clock (spoke_at, this page's clock, is for the record)
    // — and when this page first had each session's dialog: the server
    // presses an answer only when the phrase began after its dialog was
    // there (voice_router.answer_in_time).
    var now = Date.now();
    if (spokeAt > 0) { body.spoke_ms_ago = Math.max(0, now - spokeAt); body.spoke_at = spokeAt; }
    body.dialog_seen = voiceDialogSeenBody(now);
    return body;
  }
  // The router's answer for phrase p (null: ask the local table). True when
  // the phrase was a command — listening is over, whatever it does next
  // (a switch may still be fetching the list); false when it was words.
  function voiceRouted(res, p) {
    if (!res) {
      // The router did not answer (voiceRoute: why in voice.routeWhy — ""
      // when it did and said nothing to say): the strip says the page fell
      // back, for a phrase that may have been a command.
      var why = voice.routeWhy || "";
      voice.routeWhy = "";
      var cmd = voiceCommand(p.text);
      if (cmd && cmd.kind === "hush") { voiceHush(); return false; }   // the mic goes on, nothing typed
      // "open the readme" is a prompt: open / show / select / focus switch
      // only to a session named so.
      if (cmd && cmd.kind === "focus" && !voiceStrictMatch(cmd.arg)) cmd = null;
      if (!cmd) {
        var acted = voiceHeardRest(p);   // an answer, or the words
        if (why && (acted || voiceMayBeCommand(p.text))) voiceStripNote(voiceRouteMissNote(why, acted));
        return acted;
      }
      voiceStopForCommand();
      voiceRunCommand(cmd);
      if (why) voiceStripNote(voiceRouteMissNote(why, true));
      return true;
    }
    var say = String(res.say || "").trim();
    switch (res.kind) {
      case "prompt": {
        var did = voiceHeardRest(p);
        var near = did ? "" : voiceNearNote(res.near);
        if (near) voiceStripNote(near);
        return did;
      }
      case "assistant":
        voiceStopForCommand();
        voiceAssistTurn(String(res.text || "").trim() || voiceWakeRestOf(p.text) || p.text);
        return true;
      case "unknown": {
        // A newer server's kind: the words stay words (in the box, as the
        // desktop keeps them) and the strip says why nothing was done.
        var kept = voiceHeardRest(p);
        voiceStripNote("Typed — this page doesn't know “" + String(res.said || "?") + "” yet (reload it)");
        return kept;
      }
      case "hush": voiceHush(); return false;   // the mic goes on, nothing typed or said
      case "switch":
      case "new":
        voiceStopForCommand();
        voiceRouteSelect(String(res.title || ""), res.kind === "new").then(function (title) {
          if (!title) { speakLine(say || "Couldn't find that session.").then(function (ok) { if (ok) voiceIdle(); }); return; }
          var inst = instByTitle(title) || {};
          speakLine(say || endSentence(res.name || nameOf(title))).then(function (ok) {
            if (!ok) return;
            if (inst.activity === "clarify") { voice.dialogKey = ""; voiceDialog(); } else voiceIdle();
          });
        });
        return true;
      case "switch_index":
        voiceStopForCommand();
        voiceSwitchIndex(Number(res.index) || 0);
        return true;
      case "switch_rel":
        voiceStopForCommand();
        voiceSwitchRel(Number(res.delta) || 1);
        return true;
      case "answer":
        voiceStopForCommand();
        voiceRoutedAnswer(res, p, false);
        return true;
      case "early":   // an answer begun before its dialog was there: nothing pressed
        voiceStopForCommand();
        voiceEarly(String(res.title || "") || voice.session, String(res.dialog_id || ""), say);
        return true;
      case "question":
        voiceStopForCommand();
        if (!say) { voiceQuestion(String(res.title || "") || voice.session); return true; }
        voiceSayThenIdle(voiceNameFirst(String(res.title || "") || voice.session, say));
        return true;
      case "help":
        voiceStopForCommand();
        voiceHelp(res);
        return true;
      // Done on the server (a scroll, Escape): the strip says what, a chime,
      // no words (the owner hears an echo of their own action as noise) —
      // and the mic listens on, so "more" can follow.
      case "scroll":
      case "interrupt":
        voiceActed(res);
        return false;
      case "commands":
        voiceStopForCommand();
        voiceCommandsShow(res);
        return true;
      case "needs":
      case "status":
        voiceStopForCommand();
        if (!say) { if (res.kind === "needs") voiceNeedsMe(); else voiceStatus(); return true; }
        speakLine(say).then(function (ok) { if (ok) voiceIdle(); });
        return true;
      case "ask":   // "In which project?", "What should it do?": the answer is the next phrase
      case "ambiguous":
      case "no-session":
      case "new-failed":
      case "list":
      case "read":
        if (!say) return voiceRouted(null, p);   // nothing to say: the local table
        voiceStopForCommand();
        voiceSayThenListen(say, !!res.pending);
        return true;
      default:   // cancel, stop, off, repeat, condense
        voiceStopForCommand();
        voiceRunCommand({ kind: res.kind, arg: "" });
        return true;
    }
  }
  // --- help: a question about MindFlock, answered from its docs -----------------
  // The router's {kind: "help", text}: "Looking that up…" while POST
  // /api/voice/help ranks the docs and a quick model words the answer, then
  // the answer said (captioned, and kept for "say that again").
  VOICE_ROUTE_KINDS.push("help");
  function voiceHelp(res) {
    var text = String(res.text || "").trim();
    voiceSetState("working", "Looking that up…");
    fetch("/api/voice/help", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text }),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (voice.state === "off") return;
        var line = r.ok && j && j.say ? String(j.say) : "Couldn't look that up.";
        speakLine(line).then(function (ok) { if (ok) voiceIdle(); });
      });
    }).catch(function () {
      if (voice.state === "off") return;
      speakLine("Couldn't look that up.").then(function (ok) { if (ok) voiceIdle(); });
    });
  }
  // --- the assistant: a phrase said TO MindFlock ----------------------------------
  // The router's {kind: "assistant", text} ("MindFlock, open intake", "Hey
  // MindFlock, what needs me?"): the words go to POST /api/voice/assistant
  // (docs/voice-assistant.md) with this page's conversation and what it shows
  // (the focused session), and its NDJSON events are done in order: `say`
  // spoken (an answer, never an echo), `did` (the server did it) captioned with
  // the done chime — a new session it started is selected —, `ask` / `confirm`
  // spoken and the mic opens for the answer (the next phrase goes back to the
  // assistant: a yes / no as the confirm's), `error` captioned and spoken.
  // An `act` is the page's to do: focusing a session and typing words are
  // the phone's too; a dialog, a Settings screen, the sky, a command or a
  // click are not here — the strip says so, nothing is typed.
  VOICE_ROUTE_KINDS.push("assistant");
  var VOICE_ASSIST_CONV_MS = 120000;     // a new conversation after this long without a turn (the desktop's)
  var VOICE_ASSIST_WAIT_MS = 60000;      // an ask / confirm waits this long for its answer (the server holds a confirm so long)
  var VOICE_ASSIST_TIMEOUT_MS = 20000;   // a turn's own cap
  var VOICE_ASSIST_FAILED = "MindFlock couldn't answer that.";
  var voiceAssist_ = { conv: "", at: 0, pending: null, turns: 0, last: "" };
  voice.assist = voiceAssist_;   // tests and Diagnostics read it
  function voiceAssistConv(now) {
    var A = voiceAssist_;
    if (!A.conv || now - A.at > VOICE_ASSIST_CONV_MS) A.conv = "m" + now.toString(36) + Math.random().toString(36).slice(2, 10);
    A.at = now;
    return A.conv;
  }
  // The assistant asked something and the answer is still awaited.
  function voiceAssistWaiting(now) {
    var P = voiceAssist_.pending;
    return !!P && (now || Date.now()) - P.at <= VOICE_ASSIST_WAIT_MS;
  }
  // A confirm's answer: true (yes), false (no), null (anything else: sent as
  // words, and the confirm drops) — the desktop's yesNo.
  var VOICE_ASSIST_YES = ["yes", "yeah", "yep", "yup", "sure", "do it", "go ahead", "ok", "okay", "yes please", "please do", "confirm"];
  var VOICE_ASSIST_NO = ["no", "nope", "cancel", "never mind", "nevermind", "don't", "do not", "no thanks"];
  function voiceAssistYesNo(text) {
    var t = voiceNorm(text), rest = voiceWakeRestOf(t);
    if (rest) t = voiceNorm(rest);
    t = t.replace(/ (?:please|thanks|thank you)$/, "");
    if (VOICE_ASSIST_YES.indexOf(t) >= 0) return true;
    if (VOICE_ASSIST_NO.indexOf(t) >= 0) return false;
    return null;
  }
  // The body of one turn (the pending question answered, or dropped).
  function voiceAssistBody(text, now) {
    var body = { text: String(text || "").trim(), conversation: voiceAssistConv(now),
                 snapshot: { focused: voice.session || current || null } };
    var P = voiceAssistWaiting(now) ? voiceAssist_.pending : null;
    if (P && P.kind === "confirm") {
      var yn = voiceAssistYesNo(text);
      if (yn !== null) body.confirm = { id: P.id, yes: yn };
    }
    voiceAssist_.pending = null;
    return body;
  }
  // The NDJSON answer → its events (lines that are not one: skipped).
  function voiceAssistEvents(text) {
    var out = [];
    String(text || "").split("\n").forEach(function (line) {
      line = line.trim();
      if (!line) return;
      try {
        var e = JSON.parse(line);
        if (e && typeof e === "object" && typeof e.type === "string") out.push(e);
      } catch (err) {}
    });
    return out;
  }
  // "settings:voice" / "command_palette" → "Settings voice" / "Command palette".
  function voiceAssistName(v) {
    var t = String(v || "").replace(/[_:.-]+/g, " ").replace(/\s+/g, " ").trim();
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : "That";
  }
  // What the phone does for an `act`: {focus} a session, {type} words, or
  // {note}: it is not on the phone (said in the strip, nothing typed).
  function voiceAssistAct(a) {
    a = a && typeof a === "object" ? a : {};
    switch (a["do"]) {
      case "focus": return a.session ? { focus: String(a.session) } : { note: "No session to go to" };
      case "type": return a.text ? { type: String(a.text) } : { note: "Nothing to type" };
      case "open": return { note: voiceAssistName(a.target) + " isn't on the phone — open it on the desktop" };
      case "view": return { note: "The " + (a.mode === "sky" ? "sky" : "grid") + " isn't on the phone" };
      case "close": return { note: "Nothing to close on the phone" };
      case "command":
      case "click": return { note: "“" + String(a.label || "That") + "” isn't on the phone" };
      case "session_action": return { note: "“" + voiceAssistName(a.action) + "” isn't on the phone — use the desktop" };
      case "pref": return { note: "That setting isn't on the phone" };
    }
    return { note: "That isn't on the phone" };
  }
  // The events of one turn → what the page does (pure): {speak: [lines],
  // notes: [strip lines], focus, type, select (a new session's title),
  // pending: {kind, id} | null, chime, failed}.
  function voiceAssistPlan(events) {
    var plan = { speak: [], notes: [], focus: "", type: "", select: "", pending: null, chime: false, failed: false };
    (events || []).forEach(function (e) {
      var text = String(e.text || "").trim();
      switch (e.type) {
        case "act": {
          var r = voiceAssistAct(e.action);
          if (r.focus) { plan.focus = r.focus; plan.chime = true; }
          else if (r.type) { plan.type = plan.type ? plan.type + " " + r.type : r.type; plan.chime = true; }
          else plan.notes.push(r.note);
          return;
        }
        case "did": {
          var d = e.detail && typeof e.detail === "object" ? e.detail : {};
          if (e.ok === false) { if (text) plan.notes.push(text); return; }   // its `error` follows: said there
          if (e.action && e.action["do"] === "new_session" && d.title) plan.select = String(d.title);
          if (text) plan.notes.push(text);
          plan.chime = true;
          return;
        }
        case "say":
          if (text) plan.speak.push(text);
          return;
        case "ask":
        case "confirm":
          if (text) plan.speak.push(text);
          plan.pending = { kind: e.type, id: String(e.id || "") };
          return;
        case "error":
          plan.failed = true;
          if (text) { plan.speak.push(text); plan.notes.push(text); }
          return;
      }
    });
    return plan;
  }
  // One phrase to the assistant (the listen is over: a command's end).
  function voiceAssistTurn(text) {
    var words = String(text || "").trim();
    if (!words) { voiceIdle(); return; }
    var A = voiceAssist_, my = ++A.turns;
    var body = voiceAssistBody(words, Date.now());
    voiceSetState("working", "Asking MindFlock…");
    var a = window.AbortController ? new AbortController() : null;
    var timer = a ? setTimeout(function () { try { a.abort(); } catch (e) {} }, VOICE_ASSIST_TIMEOUT_MS) : null;
    fetch("/api/voice/assistant", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      signal: a ? a.signal : undefined,
    }).then(function (r) {
      return r.text().catch(function () { return ""; }).then(function (t) {
        if (r.ok) return voiceAssistEvents(t);
        var j = null;
        try { j = JSON.parse(t); } catch (e) {}
        return [{ type: "error", text: (j && typeof j.error === "string" && j.error) || VOICE_ASSIST_FAILED }];
      });
    }).catch(function () {
      return [{ type: "error", text: VOICE_ASSIST_FAILED }];
    }).then(function (events) {
      clearTimeout(timer);
      if (A.turns !== my || voice.state === "off") return;
      voiceAssistDo(voiceAssistPlan(events), words);
    });
  }
  function voiceAssistDo(plan, words) {
    var A = voiceAssist_;
    A.at = Date.now();
    A.last = plan.failed ? "error" : plan.pending ? plan.pending.kind : plan.focus ? "focus" : plan.speak.length ? "say" : plan.notes.length ? "note" : "done";
    if (plan.pending) A.pending = { kind: plan.pending.kind, id: plan.pending.id, at: Date.now() };
    if (plan.type) voiceAppend(plan.type);
    if (plan.chime) voiceChime("done");
    var note = plan.notes.length ? plan.notes[plan.notes.length - 1] : "";
    if (note) voiceStripNote(note);
    if (plan.select) {
      voiceRouteSelect(plan.select, true);
      if (!plan.speak.length && !plan.pending) { voiceIdle(note || undefined); return; }
    }
    if (plan.focus && !plan.speak.length && !plan.pending) { voiceSwitch(plan.focus); return; }
    if (plan.focus) voiceSwitch(plan.focus);
    if (!plan.speak.length) {
      if (plan.pending) voiceAssistListen();
      else voiceIdle(note || (plan.chime ? undefined : "Nothing came back for “" + words + "”"));
      return;
    }
    speakLine(plan.speak.join(" ")).then(function (ok) {
      if (!ok) return;
      if (plan.pending) voiceAssistListen(); else voiceIdle(note || undefined);
    });
  }
  // The mic opens for the assistant's question; that listen's first phrase
  // is its answer (voiceListen → voiceAddressed "answer").
  var VOICE_ASSIST_LISTEN_MS = 15000;
  function voiceAssistListen() {
    voice.assistListen = Date.now();
    voiceListenAfter("prompt", VOICE_TAP_MS);
  }
  // The router's reply named a kind this page does not know (a newer
  // server): never typed — the words may be a command it can't do here.
  // A phrase typed because the router read it as a near miss of a command
  // ({kind: "prompt", near: {kind, why, arg?, suggest?}}): the strip says why.
  function voiceNearNote(near) {
    if (!near || typeof near !== "object") return "";
    var why = String(near.why || ""), arg = String(near.arg || "").trim(), sug = String(near.suggest || "").trim();
    if (why === "no_session") {
      var line = arg ? "Typed — no session called " + arg : "Typed — no such session";
      return sug ? line + " (did you mean " + sug + "?)" : line;
    }
    if (why === "no_dialog") return "Typed — nothing is being asked";
    if (why === "no_focus") return "Typed — no session is open";
    // A question about MindFlock said to the session (not to MindFlock): typed,
    // captioned with how to ask MindFlock — never spoken (no echoes).
    if (why === "unaddressed") return "Typed — say “" + voiceWakeName() + ", …” to ask " + voiceWakeName() + " instead";
    return "";
  }
  // Why the router did not answer (voiceRoute's null) → the strip line for
  // what the page did instead: the phone's own commands, or the words typed.
  function voiceRouteMissNote(why, acted) {
    var what = why === "timeout" ? "The server was slow" : why === "http" ? "The server failed" : "The server didn't answer";
    return acted ? what + " — done with the phone's own commands" : what + " — typed";
  }
  // The router's answer to a question or a dialog: {choice, number?,
  // index?, title?, dialog_id?, keys?, no_dialog?, say?}. With dialog_id +
  // keys it is POSTed as is (only with Approve dialogs by voice on —
  // "always" is the router's call); with only a row number (index) the
  // page names that row's session and asks again; no_dialog is said; and
  // an answer to a question is a prompt to that session. `again`: this is
  // the second ask, never a third.
  function voiceRoutedAnswer(res, p, again) {
    var say = String(res.say || "").trim();
    var title = String(res.title || "");
    if (!title && res.index) {
      title = voiceRowTitle(Number(res.index));
      if (!title) { voiceSayThenIdle("There is no session " + res.index + "."); return; }
      if (!again && !res.dialog_id && !res.no_dialog) {
        voiceSetState("sending", p.text);
        voiceRoute(p.text, title, false, p.spokeAt).then(function (r2) {
          if (voice.state !== "sending") return;
          if (r2 && r2.kind === "answer") { r2.title = r2.title || title; voiceRoutedAnswer(r2, p, true); return; }
          if (r2 && r2.kind === "early") { voiceEarly(String(r2.title || "") || title, String(r2.dialog_id || ""), String(r2.say || "")); return; }
          var ta = voiceTargetAnswer(p.text);
          voiceAnswerLocal(title, ta || { choice: String(res.choice || ""), said: voiceAnswerText(p.text) }, p.spokeAt);
        });
        return;
      }
    }
    title = title || voice.session;
    if (res.no_dialog) { voiceSayThenIdle(say ? voiceNameFirst(title, say) : nameOf(title) + " isn't asking anything."); return; }
    if (res.dialog_id && res.keys && res.keys.length) {
      if (!voice.cfg.loaded || !voice.cfg.approve_dialogs) { voiceSayThenIdle("Answer it on the screen."); return; }
      voiceAnswerPost(title, String(res.dialog_id), res.keys.map(String),
                      res.text ? String(res.text) : res.choice === "number" ? String(res.number || res.keys[0]) : String(res.choice || "that"),
                      say, res.text, p.spokeAt);
      return;
    }
    voiceAnswerSend(title, voiceAnswerText(p.text));
  }
  // What `title` is waiting on: "dialog" (a permission prompt / clarify),
  // "question" (its last Say line asked one), or "" — what makes "yes" an
  // answer rather than a word. A clarify reading right after a voice
  // answer is the row lagging, not a new dialog.
  function voiceAsks(title) {
    var inst = instByTitle(title);
    if (!inst) return "";
    var mine = title === voice.session;
    if (mine && voice.dialog) return "dialog";
    if (inst.activity === "clarify" && !(mine && Date.now() - (voice.answeredAt || 0) < VOICE_ANSWERED_GRACE_MS)) return "dialog";
    if (inst.asking && inst.asking.kind === "dialog") return "dialog";
    if (mine && voice.asked) return "question";
    if (inst.asking && inst.asking.kind === "question") return "question";
    if (inst.activity === "idle" && /\?["')\]\s]*$/.test(String(inst.last_say || ""))) return "question";
    return "";
  }
  // A whole phrase answering ANOTHER session ("session three yes", "tell
  // parser no"): answered there, voice stays here. False when the phrase is
  // not one, or names this session (then it is this one's answer).
  function voiceAnswerOther(text, spokeAt) {
    var ta = voiceTargetAnswer(text);
    if (!ta) return false;
    var title = ta.index ? voiceRowTitle(ta.index) : "";
    if (ta.name) { var m = voiceMatchSession(ta.name); title = m.hit ? m.hit.title : ""; }
    if (ta.index && !title) { voiceStopForCommand(); voiceSayThenIdle("There is no session " + ta.index + "."); return true; }
    if (!title || title === voice.session) return false;
    voiceStopForCommand();
    voiceAnswerLocal(title, ta, spokeAt);
    return true;
  }
  // "session two yes" / "tell parser no thanks" → "yes" / "no thanks": what
  // the session is told; any other phrase is told as said.
  function voiceAnswerText(text) {
    var ta = voiceTargetAnswer(text);
    return ta ? ta.said : String(text || "").trim();
  }
  // An answer the page decides ({choice, said}: the router was not asked,
  // or could not say): a question's answer is a prompt; a dialog's is the
  // option voiceParseAnswer picks from GET /dialog — "always" only when
  // said, a number never on a permission prompt, as when it is read out.
  function voiceAnswerLocal(title, a, spokeAt) {
    var asks = voiceAsks(title), name = nameOf(title);
    if (asks === "question") { voiceAnswerSend(title, a.said); return; }
    voiceSetState("sending", a.said);
    fetch("/api/instances/" + encodeURIComponent(title) + "/dialog?quiet=1")
      .then(function (r) { if (r.status === 204) voiceDialogNote(title, ""); return r.status === 204 ? null : r.ok ? r.json() : null; })   // 204: nothing on screen
      .catch(function () { return null; })
      .then(function (d) {
        if (voice.state !== "sending") return;
        if (!d || !d.parsed || !(d.options || []).length) {
          voiceSayThenIdle(asks ? name + " needs you: open the screen." : name + " isn't asking anything.");
          return;
        }
        if (!voice.cfg.loaded || !voice.cfg.approve_dialogs) { voiceSayThenIdle("Answer it on the screen."); return; }
        var opt = voiceParseAnswer(a.said, d.options);
        if (!opt) { voiceSayThenIdle("I didn't catch that: " + voiceDialogChoices(d).replace(/^.*\bSay /, "say ")); return; }
        if (title === voice.session) { voice.dialog = d; voice.dialogKey = String(d.id); }
        voiceDialogNote(title, String(d.id));
        voiceAnswerPost(title, String(d.id), askOptKeys(opt), voiceKindWord(opt), "", undefined, spokeAt);
      });
  }
  // A question's answer goes as a prompt: to this session with the words
  // already in the box before it (one reply), to another session without
  // touching the box.
  function voiceAnswerSend(title, words) {
    voice.dictated = true;
    if (title === voice.session) voiceSend(voiceJoin(composeEl.value, words));
    else voiceSend(words, title);
  }
  // "Answered yes." from the router, said with the session's name first.
  function voiceNameFirst(title, say) {
    var name = nameOf(title);
    return voiceNorm(say).indexOf(voiceNorm(name)) === 0 ? say : name + ": " + say;
  }
  function voiceSayThenIdle(line) {
    speakLine(line).then(function (ok) { if (ok) voiceIdle(vbox().value.trim() ? voiceKept() : undefined); });
  }
  // A line the router said; when it asked something back ("Which one?"),
  // the mic opens for the answer, as after a tap.
  function voiceSayThenListen(line, asked) {
    speakLine(line).then(function (ok) {
      if (!ok) return;
      if (asked) voiceListenAfter("prompt", VOICE_TAP_MS); else voiceIdle();
    });
  }
  // A command ends the listen: the recognizer, its clock, the window.
  function voiceStopForCommand() {
    clearTimeout(voiceListen_.timer);
    voiceListen_.until = 0;
    voiceListen_.cont = false;
    voice.stt.stop();
  }
  // Select the session the router named — voiceOnSelect moves voice along.
  // A session it has just created may not be in the list yet: fetch the list
  // once, and if it still is not there, claimPending selects it the tick it
  // shows up. Resolves the title ("" when there is no such session).
  function voiceRouteSelect(title, fresh) {
    if (!title) return Promise.resolve("");
    if (instByTitle(title)) { select(title); return Promise.resolve(title); }
    return poll().then(function () {
      if (instByTitle(title)) { select(title); return title; }
      if (!fresh) return "";
      pendingNew = title;
      pendingNewUntil = Date.now() + PENDING_NEW_MS;
      return title;
    });
  }

  // The Send button while voice is on: the draft goes through POST /send so
  // the ack + working + reply loop runs (an empty box stays a bare Enter
  // down the PTY, as before).
  function voiceTakesSend() {
    if (voice.state === "off" || !composeEl.value.trim()) return false;
    voice.box = null;   // the compose box's Send
    if (voice.state === "sending") return true;   // one tap, one prompt
    // A phrase still on its way (its live guess in the box — the fast
    // recognizer's words — a clip with the server, a phrase with the
    // router): its accurate words go in first, then the box is sent —
    // push to talk's end (voiceListenOver), sending (sendTapped).
    var L = voiceListen_, s = voice.stt;
    if (voiceIsListening() && L.mode !== "dialog" &&
        (voice.guess.typed || L.routing || (s.pending && s.pending()))) {
      L.sendTapped = true;
      if (!L.overAfter) voiceListenOver();
      return true;
    }
    voiceSend(composeEl.value);
    return true;
  }

  // --- send + the "what it is doing" ack --------------------------------------
  // `to`: another session's question answered by voice ("tell parser use
  // the old schema"…): sent there, the box and voice stay here, and its
  // reply is that session's — no ack, no "working" here. `nod`: the
  // spoken confirmation of a radio word's send ("Sent.", "Sent. Over and
  // out.") said instead of *Sent to X.* while confirmations are on.
  var voiceSendSeq = 0;   // the ack's baseline belongs to the send it was read for
  function voiceSend(text, to, nod) {
    text = String(text || "").trim();
    if (!text) { voiceIdle(); return; }
    var here = voice.session || current;
    var title = to || here;
    var other = title !== here;
    var name = nameOf(title);
    // The Say line is asked for per prompt: a dictated one with Spoken
    // replies on — a typed prompt costs no Say tokens — or any with
    // Everything.
    var dictated = !!voice.dictated;
    var say = voice.prefs.replies === "all" || (voice.prefs.replies === "mine" && dictated);
    var box = vbox();            // the ask sheet's field, or the compose box
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    // The nod as Enter is pressed — queued before listening ends, so the
    // stop chime comes after it ("Sent. Over and out." whole, then the chime).
    if (nod) voiceNod(nod);
    voiceSetState("sending", text);
    voiceError("");
    // The baseline: what last_reply said BEFORE this prompt, so the ack poll
    // can tell the new turn's first words from the old turn's last ones. It
    // is read alongside the send, never before it (the Enter waits for no
    // round trip; the agent's new words are seconds away, not milliseconds).
    var baseline = voiceLastReply(title), seq = ++voiceSendSeq;
    voiceCtlSent();
    Promise.resolve().then(function () {
      return fetch("/api/instances/" + encodeURIComponent(title) + "/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text, dialog_safe: true, say: say }),
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          // Sent: its words leave the box whatever happened meanwhile (the
          // page hid, Cancel, a stop) — never left there to be sent again.
          if (r.ok && !other) voiceSentTake(box, text);
          if (voice.state !== "sending") return;
          if (r.ok && other) {
            voiceHeardNow(title, true);
            // On the strip, never spoken: "Sent to X." in the voice is an
            // echo of what you just did (the owner's rule, 2026-10-28).
            voiceIdle(j && j.queued ? "Queued for " + name + "." : "Sent to " + name + ".");
            return;
          }
          if (r.ok) {
            // (Its words left the box above; what was typed since stays.)
            if (box !== composeEl) { voice.box = null; askSentByVoice(title); }
            voice.dictated = false;
            voice.expectSay = say;     // its reply is read out only if it was asked for
            voice.lastPrompt = { dictated: dictated, say: say };
            voice.pendingSay = null;   // anything that arrived before this prompt is old news
            voice.asked = false;       // answered
            // A new turn: its reply is news even when it repeats the last
            // one word for word ("All tests pass." twice). The dedupe below
            // only has to stop idle + turn_ended speaking ONE reply twice.
            voice.lastSay = { text: "", ts: 0 };
            voiceHeardNow(title, true);   // its reply is news, whatever comes between
            voiceSetState("working", "");
            // No baseline (the read failed): no ack poll, or the first poll
            // would read out the PREVIOUS reply's opening sentence.
            // Spoken replies off: the strip says it, the phone stays quiet.
            var talk = voice.prefs.replies !== "off";
            if (talk) baseline.then(function (base) { if (base !== null && seq === voiceSendSeq && voice.state === "working") voiceAckStart(title, base); });
            var sent = j && j.queued ? "Queued for " + name + " — it is on a prompt." : "Sent to " + name + ".";
            // On the strip, never spoken: "Sent to X." in the reply voice was
            // one more echo (2026-10-28); a nod says "Sent." when the
            // spoken confirmations are on.
            voiceCaption(sent);
            return;
          }
          var why = (j && j.error) || ("HTTP " + r.status);
          var line = "Couldn't send.";
          if (r.status === 409 && j && j.waking) line = name + " is waking up, try again in a moment.";
          else if (r.status === 409 && j && j.paused) line = name + " is paused. Resume it first.";
          else if (r.status === 409 && j && j.in_dialog) { line = name + " is showing a prompt now — answer that first."; askInDialog(title); }
          else if (r.status === 409) line = "Couldn't send: " + why;
          voiceError(why);
          speakLine(line).then(function (ok) { if (ok) voiceIdle("Edit it, then Send"); });
        });
      });
    }).catch(function (err) {
      if (voice.state !== "sending") return;
      voiceError(String((err && err.message) || err));
      speakLine("Couldn't send.").then(function (ok) { if (ok) voiceIdle("Edit it, then Send"); });
    });
  }
  // The words a send took, out of the box they were in: all of it when it
  // is still just them, else their start (words said since stay after).
  function voiceSentTake(box, text) {
    var v = box.value, t = String(text || "").trim();
    if (!t) return;
    if (v.trim() === t) box.value = "";
    else if (v.replace(/^\s+/, "").indexOf(t) === 0) box.value = v.replace(/^\s+/, "").slice(t.length).replace(/^\s+/, "");
    else return;
    if (box === composeEl) autosizeCompose();
  }
  // "over" while a continuous listen goes on: the box's words go through
  // POST /send as voiceSend's do, but the mic never stops — the box is
  // emptied at once (the next phrase may be typing into it already), the
  // strip's caption says *Sent to X.* (a spoken line would stop the mic),
  // there is no ack, and the reply waits until listening ends (voiceReply:
  // busy). A failure puts the words back, before whatever was said since.
  function voiceSendOn(text) {
    text = String(text || "").trim();
    var title = voice.session || current;
    var name = nameOf(title);
    var dictated = !!voice.dictated;
    var say = voice.prefs.replies === "all" || (voice.prefs.replies === "mine" && dictated);
    var box = vbox();
    box.value = "";
    vboxSized();
    voice.dictated = false;
    voiceCaption("Sending…");
    voiceError("");
    voiceCtlSent();
    voiceNod("Sent.");   // as Enter is pressed, not once the server has answered
    function back(why, line) {
      voiceError(why);
      var since = box.value.replace(/^\s+/, "");
      box.value = since ? text + " " + since : text;
      if (box === composeEl) autosizeCompose();
      voice.dictated = true;
      voiceCaption(line);
    }
    fetch("/api/instances/" + encodeURIComponent(title) + "/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, dialog_safe: true, say: say }),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.ok) {
          if (box !== composeEl) { if (voice.box === box) voice.box = null; askSentByVoice(title); }
          voice.expectSay = say;
          voice.lastPrompt = { dictated: dictated, say: say };
          voice.pendingSay = null;
          voice.asked = false;
          voice.lastSay = { text: "", ts: 0 };
          voiceHeardNow(title, true);
          voiceCaption(
            j && j.moving ? "Queued for " + name + " — it is moving to another computer; it goes once that is done." :
            j && j.queued ? "Queued for " + name + " — it is on a prompt." : "Sent to " + name + ".");
          return;
        }
        var why = (j && j.error) || ("HTTP " + r.status);
        var line = "Couldn't send.";
        if (r.status === 409 && j && j.waking) line = name + " is waking up, try again in a moment.";
        else if (r.status === 409 && j && j.paused) line = name + " is paused. Resume it first.";
        else if (r.status === 409 && j && j.in_dialog) { line = name + " is showing a prompt now — answer that first."; askInDialog(title); }
        else if (r.status === 409) line = "Couldn't send: " + why;
        back(why, line);
      });
    }).catch(function (err) { back(String((err && err.message) || err), "Couldn't send."); });
  }
  function voiceLastReply(title) {
    return fetch("/api/instances/" + encodeURIComponent(title) + "/output?view=last_reply&max_chars=600")
      .then(function (r) { return r.ok ? r.json() : null; })
      // Codex has no reply view and falls back to the screen, which changes
      // constantly — not something to read a "first sentence" from.
      .then(function (j) { return j && !j.fallback ? String(j.text || "") : ""; })
      .catch(function () { return null; });
  }
  var voiceAck = { timer: null, title: "", base: "", t0: 0 };
  function voiceAckStart(title, base) {
    voiceAckStop();
    voiceAck.title = title;
    voiceAck.base = base || "";
    voiceAck.t0 = Date.now();
    voiceAck.timer = setInterval(voiceAckTick, VOICE_ACK_POLL_MS);
  }
  function voiceAckStop() {
    clearInterval(voiceAck.timer);
    voiceAck.timer = null;
  }
  function voiceAckTick() {
    if (voice.state !== "working" || document.hidden || Date.now() - voiceAck.t0 > VOICE_ACK_MAX_MS) {
      voiceAckStop();
      return;
    }
    var title = voiceAck.title;
    voiceLastReply(title).then(function (text) {
      if (voice.state !== "working" || voiceAck.title !== title || !voiceAck.timer) return;
      if (!text || text === voiceAck.base) return;
      voiceAckStop();
      var line = firstSentence(text);
      if (line) speakLine(line, true, title);
    });
  }

  // --- news: nothing is said by itself unless the listener hasn't heard it --------
  // A reply is NEWS only when it ended after the listener could have heard
  // it — after voice was turned on or the page came back (voice.newsFrom),
  // after they last switched to, sent to or heard that session
  // (voice.heardAt) — and no more than VOICE_NEWS_MS ago. A prompt sent from
  // here and still waiting (voice.awaitAt) moves the line back to its send:
  // its reply is news even across a hidden page. Every path that speaks a
  // reply by itself — voice on, the poll, the events (and their replay),
  // the page coming back, a switch, Everything — asks voiceIsNews; asking
  // ("what did it say", voiceSayLast) does not.
  var VOICE_NEWS_MS = 10 * 60000;          // a reply older than this is never news
  var VOICE_CONTEXT_GAP_MS = 10 * 60000;   // not heard from this long: the reply opens with where it is from
  var VOICE_AWAIT_MAX_MS = 30 * 60000;     // a prompt's reply is waited on this long
  var VOICE_STAMP_SLACK_MS = 5000;         // the server's stamps and this phone's clock may disagree a little
  // Pure: a reply that ended at `endedAt` (ms, this phone's clock; 0 =
  // unknown) is news to a listener who could last have heard its session at
  // `heardAt` (ms) — it ended after that, and within VOICE_NEWS_MS of `now`.
  // An unknown end is never news.
  function voiceIsNews(endedAt, heardAt, now) {
    var e = Number(endedAt) || 0;
    return e > 0 && e > (Number(heardAt) || 0) && now - e <= VOICE_NEWS_MS;
  }
  // When the listener could last have heard `title` (ms): voice on / the page
  // back, or the session's own mark, whichever is later — or, while a prompt
  // sent from here waits on its reply, that send.
  function voiceHeardAt(title) {
    var sent = voice.awaitAt[title] || 0;
    if (sent && Date.now() - sent < VOICE_AWAIT_MAX_MS) return sent - VOICE_STAMP_SLACK_MS;
    return Math.max(voice.heardAt[title] || 0, voice.newsFrom || 0);
  }
  // Pure: when a turn ended (unix seconds) from an "it finished" frame — its
  // stamp less the dwell session.turn_ended carries (idle_for); 0 unknown.
  function voiceTurnEnded(ts, idleFor) {
    var t = Number(ts) || 0;
    return t ? t - Math.max(0, Number(idleFor) || 0) : 0;
  }
  // A server stamp (unix seconds) on this phone's clock (ms); 0 when unknown.
  function voicePhoneMs(serverSec) {
    var t = Number(serverSec) || 0;
    if (!t) return 0;
    return (t + (typeof voice.serverSkew === "number" ? voice.serverSkew : 0)) * 1000;
  }
  // The listener heard from / looked at `title` now. `sent`: a prompt went
  // to it from here — its reply is awaited.
  function voiceHeardNow(title, sent) {
    if (!title) return;
    var now = Date.now();
    voice.heardAt[title] = now;
    if (sent) voice.awaitAt[title] = now; else delete voice.awaitAt[title];
  }
  // Pure: what a reply opens with so the listener knows where it is from —
  // "In Login fix, on fix the pin bar: " — when it is about another session
  // than `here`, or one not heard from in VOICE_CONTEXT_GAP_MS (`lastAt` 0:
  // never); "" for the session being talked to right along, a line already
  // naming it, or no name. o: {title, here, name, headline, lastAt, now, text}.
  function voiceContextLead(o) {
    var name = String(o.name || "").trim();
    if (!name || !o.title) return "";
    var away = !o.lastAt || o.now - o.lastAt > VOICE_CONTEXT_GAP_MS;
    if (o.title === o.here && !away) return "";
    var t = voiceNorm(o.text);
    if (t.indexOf(voiceNorm(name)) === 0 || t.indexOf(voiceNorm("In " + name)) === 0) return "";
    var task = String(o.headline || "").replace(/\s+/g, " ").trim().replace(/[\s.,;:!?]+$/, "");
    // "Fix pin bar" → "fix pin bar" (said mid-sentence); "API docs" stays.
    if (task && !/^.[A-Z]/.test(task)) task = task.charAt(0).toLowerCase() + task.slice(1);
    return "In " + name + (task ? ", on " + task : "") + ": ";
  }
  // A reply line as said (voiceSpeechPump, line.reply): the context lead,
  // then the words. Read when its turn comes, so `here` is the screen then.
  function voiceReplyText(line) {
    var inst = instByTitle(line.title) || {};
    var text = String(line.text || "").trim();
    return voiceContextLead({
      title: line.title, here: current, name: nameOf(line.title), headline: inst.task_headline,
      lastAt: voice.heardAt[line.title] || 0, now: Date.now(), text: text,
    }) + text;
  }
  // The switch line's news (voiceSwitchTo): " " + the session's last Say line
  // when it ended unheard and recent, else "". A row stamps no reply: an idle
  // session's activity_since is when its turn ended.
  function voiceSwitchNews(title) {
    var inst = instByTitle(title) || {};
    if (inst.activity !== "idle" || !inst.last_say) return "";
    if (!voiceIsNews(voicePhoneMs(inst.activity_since), voiceHeardAt(title), Date.now())) return "";
    return " " + endSentence(stripMarkdown(String(inst.last_say)));
  }
  // On demand ("what did it say", "read it", "repeat it" — the router's
  // answer calls this): `title`'s newest reply, said whatever its age, with
  // where it is from when that is not obvious. Resolves true once said;
  // false when there was nothing to say or it was cut off.
  function voiceSayLast(title) {
    title = title || voice.session || current;
    if (!title) return Promise.resolve(false);
    return voiceFetchSay(title).then(function (j) {
      var say = String((j && j.say) || "").trim();
      if (!say) return speakLine(nameOf(title) + " has nothing to say yet.").then(function () { return false; });
      return speakLine(say, false, title, 0, true);
    });
  }
  voice.sayLast = voiceSayLast;

  // --- the reply: the session's Say: line ---------------------------------------
  function voiceFetchSay(title) {
    return fetch("/api/instances/" + encodeURIComponent(title) + "/voice")
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }
  // `ts` is the say's own stamp when known (GET /voice); events carry none
  // and compare by text alone, so turn_ended after idle never repeats it.
  function voiceSaidAlready(say, ts) {
    return say === voice.lastSay.text && (!ts || ts <= voice.lastSay.ts);
  }
  function voiceReply(data) {
    if (voice.state === "off") return;
    var say = String((data && data.say) || "").trim();
    if (say && voiceSaidAlready(say, Number(data.ts) || 0)) return;
    // Not news (it ended before the listener could have heard it, or long
    // ago): noted, so the poll does not bring it back — never read by itself
    // (data.demand: asked for — the deep link's "Tap to hear").
    if (!(data && data.demand) && !voiceIsNews(voiceReplyEnded(data), voiceHeardAt(voice.session), Date.now())) {
      if (say) voice.lastSay = { text: say, ts: Number(data.at) || Number(data.ts) || Infinity };
      return;
    }
    var busy = (voice.state === "listening" && !voiceListen_.cont) || voice.state === "sending" ||
               voice.state === "awaiting" || voice.state === "dialog";
    if (busy) { voice.pendingSay = data; return; }
    voiceAckStop();
    var name = nameOf(voice.session);
    if (voice.expectSay === false) {
      // The prompt asked for no Say line (typed, or Spoken replies off): its
      // reply is not read out — the turn's end is just "Your turn". Noted,
      // so the poll does not bring it back.
      if (say) voice.lastSay = { text: say, ts: Number(data.at) || Number(data.ts) || Infinity };
      if (voice.state === "working") voiceIdle("Your turn");
      return;
    }
    if (!say) {
      // The turn ended with no Say: line (no hook, no reply text): one word
      // so the owner knows — only when the page was waiting on it.
      if (voice.state !== "working") return;
      speakLine(name + " finished.").then(function (ok) { if (ok) voiceAfterReply(false); });
      return;
    }
    // Server stamps only (frame ts, GET /voice ts); none known → the text
    // alone dedupes until the next send clears it.
    voice.lastSay = { text: say, ts: Number(data.at) || Number(data.ts) || Infinity };
    var q = !!(data && data.has_question);
    voice.asked = q;
    speakLine(say, false, voice.session, 0, true).then(function (ok) { if (ok) voiceAfterReply(q); });
  }
  // When the reply `data` describes ended, on this phone's clock (ms): its
  // frame's or its file's server stamp; none known while a prompt from here
  // is being worked on → now (it is that prompt's); else 0 (never news).
  function voiceReplyEnded(data) {
    var t = voicePhoneMs((data && (Number(data.at) || Number(data.ts))) || 0);
    return t || (voice.state === "working" ? Date.now() : 0);
  }
  function voiceAfterReply(hasQuestion) {
    if (voice.state === "off") return;
    if (voiceIsListening() && voiceListen_.cont) return;   // it never stopped listening
    if (hasQuestion) {
      voiceListen_.reprompted = false;
      voiceListenAfter("answer", VOICE_ANSWER_MS);
    } else if (voice.prefs.handsFree) {
      voiceListenAfter("prompt", VOICE_HANDSFREE_MS);
    } else {
      voiceIdle();
    }
  }
  function voiceGotIdle(data, frameTs) {
    var title = voice.session;
    if (data && data.say) {
      voiceReply({ say: data.say, has_question: data.has_question, ts: 0, at: voiceTurnEnded(frameTs, data.idle_for) });
      return;
    }
    voiceFetchSay(title).then(function (j) {
      if (voice.session !== title) return;
      voiceReply(j ? { say: j.say, has_question: j.has_question, ts: j.ts, at: j.ts } : null);
    });
  }

  // --- the events socket: /api/events while voice is on ---------------------------
  // The socket is open while voice is on, and with Everything whatever voice is.
  // The socket is open while the page shows, voice or not: an ask answered
  // anywhere (session.answered) and a new one (activity_changed → clarify)
  // reach the list now, not at the next 4 s poll. Speech stays Everything's
  // and voice's alone (voiceTurnLine, voice.onEvent).
  function voiceEventsWanted() {
    return !document.hidden;
  }
  function voiceEventsOpen() {
    if (voice.events || !voiceEventsWanted()) return;
    var proto = location.protocol === "https:" ? "wss" : "ws";
    var url = proto + "://" + location.host + "/api/events" +
              (voice.eventsSeq ? "?since=" + voice.eventsSeq : "");
    var sock;
    try { sock = new WebSocket(url); } catch (e) { voiceEventsRetry(); return; }
    voice.events = sock;
    voice.eventsState = "connecting";
    var serverTime = 0, fresh = !voice.eventsSeq;
    sock.onopen = function () { voice.eventsState = "open"; voice.eventsBackoff = 1000; };
    sock.onmessage = function (ev) {
      var f;
      try { f = JSON.parse(ev.data); } catch (e) { return; }
      if (!f || typeof f !== "object") return;
      if (f.event === "hello") {
        serverTime = Number(f.server_time) || 0;
        if (serverTime) voice.serverSkew = Date.now() / 1000 - serverTime;   // a frame's ts on this phone's clock
        // A restarted server numbers frames from 1 again: with the old
        // ?since= it would skip every live frame until its counter caught
        // up (server.py documents this for the desktop client). Reconnect
        // without one.
        if (f.boot_id) {
          if (voice.bootId && voice.bootId !== f.boot_id && voice.eventsSeq) {
            voice.bootId = String(f.boot_id);
            voice.eventsSeq = 0;
            try { sock.close(); } catch (e) {}
            return;
          }
          voice.bootId = String(f.boot_id);
        }
        return;
      }
      if (f.seq) voice.eventsSeq = Math.max(voice.eventsSeq, Number(f.seq) || 0);
      // A first connect replays the ring buffer; the past is not news (a
      // reconnect with ?since= gets only what it missed, which is).
      if (fresh && serverTime && Number(f.ts) < serverTime - 1) return;
      voice.onEvent(f);
    };
    sock.onclose = function () {
      if (voice.events !== sock) return;
      voice.events = null;
      voice.eventsState = "closed";
      voiceEventsRetry();
    };
    sock.onerror = function () {};
  }
  // Exponential backoff, 1 s .. 30 s; the 4 s poll covers the gap.
  function voiceEventsRetry() {
    if (!voiceEventsWanted()) return;
    clearTimeout(voice.eventsTimer);
    var wait = voice.eventsBackoff;
    voice.eventsBackoff = Math.min(30000, wait * 2);
    voice.eventsTimer = setTimeout(voiceEventsOpen, wait);
  }
  function voiceEventsClose() {
    clearTimeout(voice.eventsTimer);
    var s = voice.events;
    voice.events = null;
    voice.eventsState = "off";
    if (s) { try { s.onclose = null; s.close(); } catch (e) {} }
  }
  // A check card added or changed: Ready to check refetches now (the socket
  // is open while the page shows; a hidden page catches up on its poll).
  function reviewOnEvent(f) {
    if (f && f.event === "todo.review" && window.MindFlockHomeReview) window.MindFlockHomeReview.refresh(true);
  }
  // ---- links to a place (/m#projects[/<id>], /m#home) ------------------------------
  // "#projects/p-3" → {view: "projects", id: "p-3"}; "#home" → {view: "home"};
  // anything else (#card=…, #approve=…, nothing) → null.
  function placeOf(hash) {
    var m = /^#projects(?:\/([^/?#&]+))?\/?$/.exec(hash || "");
    if (m) {
      var id = "";
      try { id = m[1] ? decodeURIComponent(m[1]) : ""; } catch (x) { id = m[1] || ""; }
      return { view: "projects", id: id };
    }
    return /^#home\/?$/.test(hash || "") ? { view: "home" } : null;
  }
  // The link has done its job once the place is open: the address goes back
  // to /m, so the same link works again and a reload starts on Home. Home
  // (mobile-thread.js) shows itself on start only when there is no address,
  // so for a project the address is kept until Home has made that choice.
  function placeDone(keepForHome) {
    var clear = function () {
      try { history.replaceState(history.state, "", location.pathname + location.search); } catch (x) {}
    };
    var T = window.MindFlockThread;
    if (!keepForHome || !T || typeof T.ready !== "function" || T.ready()) return clear();
    var tries = 0;
    var wait = setInterval(function () {
      if (T.ready() || ++tries > 50) { clearInterval(wait); clear(); }
    }, 200);
  }
  function placeLink() {
    var at = placeOf(location.hash);
    if (!at) return;
    var T = window.MindFlockThread, H = window.MindFlockHome, PJ = window.MindFlockProjects;
    if (at.view === "home") {
      placeDone(false);
      if (H && typeof H.show === "function") H.show("home");
      if (T && typeof T.ready === "function" && T.ready()) T.show();
      return;
    }
    if (!H || !PJ) return;
    // Home steps aside the way ‹ Sessions does, so the pills' page shows.
    if (T && typeof T.forget === "function") { T.forget(); T.hide(); }
    H.show("projects");
    if (at.id) PJ.open(at.id);
    placeDone(true);
  }
  window.MindFlockPlaceOf = placeOf;

  // A project changed (its state, a point, who was told): the pill and an
  // open project read again now (mobile-projects.js).
  function projectsOnEvent(f) {
    if (f && f.event === "projects.changed" && window.MindFlockProjects) window.MindFlockProjects.onEvent(f);
  }
  // The list changed on the server: the Home's count reads it now, not at
  // the next mark, and the Needs you stack not at its next 4 s read.
  function decisionsChanged() {
    if (window.MindFlockHome && window.MindFlockHome.readDecisions) window.MindFlockHome.readDecisions(true);
    if (window.MindFlockStack && window.MindFlockStack.refresh) window.MindFlockStack.refresh();
  }

  voice.onEvent = function (f) {
    // The list changed: Home's count and the Needs you stack read it now.
    if (f && f.event === "decisions.changed") decisionsChanged();
    askOnEvent(f);   // every session's asks, whichever one voice is on
    voiceOnTurn(f);  // Everything: every session's finished turn
    reviewOnEvent(f);
    projectsOnEvent(f);
    if (voice.state === "off" || !f || f.session !== voice.session) return;
    var data = f.data || {};
    if (f.event === "session.activity_changed") {
      if (f.new === "idle") voiceGotIdle(data, f.ts);
      else if (f.new === "clarify") voiceDialog();
      else if (f.new === "working") voice.dialogKey = "";
    } else if (f.event === "session.turn_ended") {
      voiceGotIdle(data, f.ts);
    }
  };
  // Everything (prefs.replies "all"): the line a frame says should be read
  // aloud, pure — {title, say} or null. A finished turn (activity_changed
  // new="idle", turn_ended) with a Say line, from ANY session, once per
  // reply: idle and turn_ended carry the same one, so `heard` (title → the
  // say last read) stops the second; a new turn ("working") clears it.
  // Voice's own session while voice is on is voiceReply's (its question is
  // listened for), never this. voiceLineText names it unless the phone is
  // on it.
  function voiceTurnLine(f, mode, voiceOn, heard) {
    if (mode !== "all" || !f || typeof f !== "object") return null;
    var title = String(f.session || ""), d = f.data || {};
    var ended = f.event === "session.turn_ended" || (f.event === "session.activity_changed" && f.new === "idle");
    var say = String(d.say || "").trim();
    if (!title || !ended || !say || title === voiceOn || heard[title] === say) return null;
    return { title: title, say: say };
  }
  function voiceOnTurn(f) {
    if (!f) return;
    var t = String(f.session || "");
    if (f.event === "session.activity_changed" && f.new === "working" && t) delete voice.heard[t];
    var line = voiceTurnLine(f, voice.prefs.replies, voice.state !== "off" ? voice.session : "", voice.heard);
    if (!line) return;
    if (!voiceIsNews(voicePhoneMs(voiceTurnEnded(f.ts, (f.data || {}).idle_for)), voiceHeardAt(line.title), Date.now())) return;
    voice.heard[line.title] = line.say;
    var at = Number(f.ts) && typeof voice.serverSkew === "number" ? (Number(f.ts) + voice.serverSkew) * 1000 : 0;
    speakLine(line.say, true, line.title, at, true);
  }
  // Everything with voice off: a page speaks only after a tap — the first
  // one anywhere unlocks it.
  document.addEventListener("click", function () {
    if (!voice.primed && voice.prefs.replies === "all") voicePrime();
  }, true);
  // Everything with voice off: a typed prompt goes through POST /send too,
  // so it can ask for a Say line. A dialog on screen (409 in_dialog) or a
  // failed send types it into the terminal as before.
  function everythingTakesSend() {
    var text = composeEl.value.trim();
    if (voice.prefs.replies !== "all" || voice.state !== "off" || !current || !text) return false;
    var title = current, raw = composeEl.value;
    composeEl.value = "";
    autosizeCompose();
    fetch("/api/instances/" + encodeURIComponent(title) + "/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, dialog_safe: true, say: true }),
    }).then(function (r) {
      if (r.ok) { flashStatus("sent to " + nameOf(title)); return; }
      throw new Error("HTTP " + r.status);
    }).catch(function () {
      if (current !== title) { composeEl.value = raw; autosizeCompose(); return; }
      send(raw);
      setTimeout(function () { send("\r"); }, 150);
    });
    return true;
  }

  // The 4 s /api/instances poll: the fallback for a dead socket, and the
  // "Tap to resume voice" offer while voice is off.
  function voiceOnPoll() {
    if (voice.state === "off") return;
    var inst = instByTitle(voice.session);
    if (!inst) return;
    if (inst.activity !== "clarify") voice.dialogKey = "";
    if (voice.state !== "idle" && voice.state !== "working") return;
    if (inst.activity === "clarify") { voiceDialog(); return; }
    if (inst.activity === "idle" && inst.last_say && !voiceSaidAlready(String(inst.last_say), 0)) {
      var title = voice.session;
      voiceFetchSay(title).then(function (j) {
        if (voice.session !== title || !j) return;
        voiceReply({ say: j.say, has_question: j.has_question, ts: j.ts, at: j.ts });
      });
    }
  }

  // --- permission dialogs ---------------------------------------------------------
  var VOICE_ORD = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  var VOICE_ANSWERED_GRACE_MS = 8000;   // a stale clarify reading after a voice answer is not a new dialog
  // --- an answer said before its dialog was there (R8-bis) -------------------------
  // A phrase answers a dialog only when the person BEGAN saying it at least
  // VOICE_ANSWER_AFTER_MS after this page first had that dialog — under the
  // fastest human reaction to something appearing, so a "yes" said into a
  // dictation 300 ms before a permission prompt came up never answers it.
  // The server applies the same rule with its own stamp as well
  // (voice_router.answer_in_time, ANSWER_AFTER_S); this is the page's half,
  // and the only one when the router is not reachable (voiceAnswerLocal).
  var VOICE_ANSWER_AFTER_MS = 300;
  // A phrase from a recognizer that does not say when it began (PhoneSTT):
  // no later than its recognizer's start, nor than this long before the
  // previous phrase came in — an early estimate is the safe one.
  var VOICE_SPOKE_LEAD_MS = 2000;
  // A sighting's age in a route body is capped here (the server's own cap,
  // voice_router._TIMING_MAX_S): an older one reads as this old. A capped
  // age makes the dialog look newer than it is, so the check only gets
  // stricter — and a prompt waiting half an hour stays answerable (MF1).
  var VOICE_SEEN_MAX_MS = 600000;
  function voiceSpokeAt(at) {
    if (Number(at) > 0) return Number(at);
    var L = voiceListen_;
    return Math.max(L.startedAt || 0, (L.lastFinalAt || 0) - VOICE_SPOKE_LEAD_MS);
  }
  // This page has `title`'s dialog `id` now ("" — it has none): the first
  // sighting of an id is kept until another id, or none, is seen.
  function voiceDialogNote(title, id) {
    if (!title || typeof voice === "undefined" || !voice || !voice.dialogSeen) return;   // a poll before voice is set up
    var cur = voice.dialogSeen[title];
    if (!id) { if (cur) delete voice.dialogSeen[title]; return; }
    if (!cur || cur.id !== String(id)) voice.dialogSeen[title] = { id: String(id), at: Date.now() };
  }
  // `title`'s dialog `id` was answered (here: by voice, on the sheet; or
  // the server says it already was): its sighting goes — the same prompt
  // asked again (the same id: ids hash the dialog's text) is a new
  // sighting, so a "yes" begun before it came back never answers it. The
  // rows lag the answer by a poll or two: one still carrying that id is
  // not a new sighting (dialogDone) until a row shows no dialog there.
  function voiceDialogAnswered(title, id) {
    if (!title || typeof voice === "undefined" || !voice || !voice.dialogSeen) return;
    delete voice.dialogSeen[title];
    if (voice.dialogDone && id) voice.dialogDone[title] = String(id);
  }
  // The rows: a dialog's id when the row carries it (not the one just
  // answered, a row behind: voiceDialogAnswered). A row that asks
  // nothing clears only a sighting the rows themselves confirmed — a row
  // lags (a sub-agent's prompt reads "working" while GET /dialog serves it),
  // and clearing a fresh sighting would only make the next one later.
  function voiceDialogRows(list) {
    (list || []).forEach(function (i) {
      var a = i && i.asking;
      var done = i && voice.dialogDone ? voice.dialogDone[i.title] : undefined;
      if (done !== undefined && !(a && a.kind === "dialog")) delete voice.dialogDone[i.title];
      if (a && a.kind === "dialog") {
        if (!a.dialog_id || done === String(a.dialog_id)) return;
        voiceDialogNote(i.title, String(a.dialog_id));
        var x = voice.dialogSeen && voice.dialogSeen[i.title];
        if (x) x.rows = true;
        return;
      }
      var cur = i && voice.dialogSeen && voice.dialogSeen[i.title];
      if (cur && cur.rows && i.activity !== "clarify") voiceDialogNote(i.title, "");
    });
  }
  // POST /api/voice/route's dialog_seen: {title: {id, ms_ago}}.
  function voiceDialogSeenBody(now) {
    var out = {};
    Object.keys(voice.dialogSeen).slice(0, 64).forEach(function (t) {
      var x = voice.dialogSeen[t];
      out[t] = { id: x.id, ms_ago: Math.min(VOICE_SEEN_MAX_MS, Math.max(0, now - x.at)) };
    });
    return out;
  }
  // Pure but for voice.dialogSeen: may a phrase begun at spokeAt (ms) answer
  // `title`'s dialog `dialogId`? Not without knowing when it began.
  // listenAt: the phrase came in a dialog listen opened at that time FOR
  // this dialog (voiceReadDialog reads it out, then listens; a carried
  // phrase never reaches a dialog listen) — no word in it predates the
  // listen, so one opened once the page had the dialog is in time.
  function voiceAnswerInTime(title, dialogId, spokeAt, listenAt) {
    var x = voice.dialogSeen[title];
    if (!x || x.id !== String(dialogId)) return false;
    if (Number(listenAt) > 0 && Number(listenAt) >= x.at) return true;
    return Number(spokeAt) > 0 && Number(spokeAt) >= x.at + VOICE_ANSWER_AFTER_MS;
  }
  // An answer begun before its dialog was there: nothing is pressed. This
  // session's dialog is read out (its answer listened for, as when it comes
  // up); another's is said — "say your answer again".
  function voiceEarly(title, dialogId, say) {
    if (dialogId) voiceDialogNote(title, dialogId);
    voice.early++;
    voice.lastRoute = "early" + (dialogId ? " (" + dialogId + ")" : "") + ": nothing pressed";
    if (voice.state === "off") return;
    if (title === voice.session) {
      voice.dialogKey = "";
      voiceSetState("idle", "");
      voiceDialog();
      return;
    }
    voiceSayThenIdle(say || nameOf(title) + " asked just now: say your answer again.");
  }
  var VOICE_YES = /\b(?:yes|yeah|yep|yup|allow|approve|okay|ok|go ahead|do it|sure)\b/;
  var VOICE_NO = /\b(?:no|nope|deny|reject|don'?t|cancel|skip|stop)\b/;
  // "always" must be SAID, and said as the whole answer: "always", "yes,
  // always", "always allow that", "yes and don't ask again". A word inside
  // something else never counts ("no, not always" is a no; "I always forget
  // which" is nothing), and an enthusiastic yes never widens to always.
  var VOICE_ALWAYS = /^(?:(?:yes|yeah|yep|yup|ok|okay) ?)?(?:and )?(?:always(?: allow(?: (?:this|it|that|all))?)?|don'?t ask(?: me)? again|do not ask(?: me)? again|never ask(?: me)? again)$/;
  var VOICE_NUM = /\b(one|first|1|two|second|2|three|third|3|four|fourth|4|five|fifth|5|six|sixth|6|seven|seventh|7|eight|eighth|8|nine|ninth|9)\b/;
  var VOICE_NUM_VALUE = { one: 1, first: 1, "1": 1, two: 2, second: 2, "2": 2, three: 3, third: 3, "3": 3,
    four: 4, fourth: 4, "4": 4, five: 5, fifth: 5, "5": 5, six: 6, sixth: 6, "6": 6,
    seven: 7, seventh: 7, "7": 7, eight: 8, eighth: 8, "8": 8, nine: 9, ninth: 9, "9": 9 };
  // The option an utterance picks, or null (→ "I didn't catch that").
  // Permission dialogs (any yes/no option) take WORDS only: the whole-answer
  // always forms first (they cannot contain a refusal), then any no — a no
  // anywhere is a no, whatever else was said — then a yes. Numbers never
  // pick a permission (recognisers turn "too"/"to" into "2", and "2" is the
  // standing-permission option of Claude's dialog). Dialogs made only of
  // `other` options take a number, matched to the option's own key.
  function voiceParseAnswer(text, options) {
    var t = voiceNorm(text);
    var opts = options || [];
    // A plan waiting for a go (core/plan_card.py): voice never picks a
    // standing way to start (edit without asking, never ask); its yes is the
    // careful one, and an "always" is that yes.
    var planned = /\bplan(?:s|ning|ned)?\b|\bauto-?accept(?:ing)? edits\b|\bmanually approve edits\b/i;
    if (opts.some(function (o) { return planned.test(o.label || ""); })) opts = opts.filter(function (o) { return o.kind !== "always"; });
    function byKind(k) { for (var i = 0; i < opts.length; i++) if (opts[i].kind === k) return opts[i]; return null; }
    var permission = opts.some(function (o) { return o.kind === "yes" || o.kind === "no" || o.kind === "always"; });
    if (permission) {
      if (VOICE_ALWAYS.test(t)) return byKind("always") || byKind("yes");
      if (VOICE_NO.test(t)) return byKind("no");
      if (VOICE_YES.test(t)) return byKind("yes");
      return null;
    }
    var n = VOICE_NUM.exec(t);
    if (n) {
      var key = String(VOICE_NUM_VALUE[n[1]]);
      for (var i = 0; i < opts.length; i++) if (String(opts[i].key) === key) return opts[i];
    }
    return null;
  }
  function voiceDialogChoices(d) {
    var opts = d.options || [];
    if (d.plan) {
      // A plan: what yes and no do, said once (voice_router.plan_choices).
      var yes = opts.some(function (o) { return o.kind === "yes"; }), no = opts.some(function (o) { return o.kind === "no"; });
      return yes && no ? "Say yes to start, asking before each edit, or no to keep planning."
        : no ? "Say no to keep planning, or answer it on the screen." : "Answer it on the screen.";
    }
    var kinds = {};
    opts.forEach(function (o) { kinds[o.kind] = true; });
    if (kinds.yes || kinds.no) return kinds.always ? "Say yes, no, or always." : "Say yes or no.";
    var n = Math.min(opts.length, 9);
    var names = [], nums = [];
    for (var i = 0; i < n; i++) { names.push(VOICE_ORD[i] + ": " + stripMarkdown(opts[i].label || "")); nums.push(VOICE_ORD[i]); }
    var list = nums.length === 1 ? nums[0] : nums.length === 2 ? nums[0] + " or " + nums[1]
             : nums.slice(0, -1).join(", ") + ", or " + nums[nums.length - 1];
    return names.join(". ") + ". Say " + list + ".";
  }
  function voiceDialogSpeech(d) {
    // A plan waiting for a go: what it wants, never "permission".
    if (d.plan) return "Wants to start on its plan" + (d.plan.title ? ": " + stripMarkdown(d.plan.title) : "") + ". " + voiceDialogChoices(d);
    var parts = [stripMarkdown(d.question || "a permission prompt")];
    if (d.command) parts.push("It wants to run: " + String(d.command).slice(0, 200) + ".");
    parts.push(voiceDialogChoices(d));
    if (d.kind === "select" && d.multi && !askSelReview(d)) parts.push("Pick any, then say next.");
    return parts.join(" ");
  }
  function voiceDialog() {
    var title = voice.session;
    if (!title || voice.state === "off" || voice.dialogBusy) return;
    voice.dialogBusy = true;
    fetch("/api/instances/" + encodeURIComponent(title) + "/dialog?quiet=1")
      .then(function (r) { return r.status === 204 ? null : r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (d) {
        voice.dialogBusy = false;
        if (d && d.id && d.kind !== "question") voiceDialogNote(title, String(d.id));
        else if (!d) voiceDialogNote(title, "");   // 204: nothing on screen
        if (voice.session !== title || voice.state === "off") return;
        if (voiceIsListening() || voice.state === "sending") return;
        // A question in prose (the newer server answers it here too): its
        // Say line (or the ask sheet) asks it — "open the screen" would be wrong.
        if (d && d.kind === "question") return;
        var key = d && d.parsed && (d.options || []).length ? String(d.id) : "none";
        // The row reads clarify for a poll or two after a voice answer; the
        // dialog is gone (204) and "waiting on you" would be wrong.
        if (key === "none" && Date.now() - (voice.answeredAt || 0) < VOICE_ANSWERED_GRACE_MS) return;
        if (key === voice.dialogKey) return;
        voice.dialogKey = key;
        // The sheet moved to it under a hand a moment ago: it is on the
        // screen, not read (askHandsOn).
        if (ask.open && !askMayNarrate()) return;
        voiceAckStop();
        var name = nameOf(title);
        if (key === "none") {
          voice.dialog = null;
          speakLine(name + " needs you: open the screen.").then(function (ok) {
            if (ok) voiceIdle(name + " needs you");
          });
          return;
        }
        voice.dialog = d;
        voice.dialogTries = 0;
        voiceReadDialog(d);
      });
  }
  function voiceReadDialog(d) {
    if (askIsSelect(d)) askShowSelect(voice.session, d);   // its steps live in the sheet
    voiceSetState("dialog", d.question || "");
    speakLine(voiceDialogSpeech(d), false, voice.session).then(function (ok) {
      if (!ok || voice.state === "off") return;
      // Off, or not yet known (GET /api/voice still in flight): read it,
      // never answer it — this is the one safety setting the page enforces.
      if (!voice.cfg.loaded || !voice.cfg.approve_dialogs) {
        speakLine("Answer it on the screen.").then(function (ok2) {
          if (ok2) voiceIdle(nameOf(voice.session) + " needs you");
        });
        return;
      }
      voiceListenAfter("dialog", VOICE_DIALOG_MS);
    });
  }
  function voiceDialogRetry() {
    var d = voice.dialog;
    if (!d || voice.dialogTries >= 2) {
      voiceIdle(nameOf(voice.session) + " needs you");
      return;
    }
    voice.dialogTries++;
    var choices = voiceDialogChoices(d);
    var line = /^Say yes/.test(choices) ? "I didn't catch that: say yes, no, or always."
                                        : "I didn't catch that: " + choices.replace(/^.*\bSay /, "say ");
    speakLine(line).then(function (ok) { if (ok) voiceListenAfter("dialog", VOICE_DIALOG_MS); });
  }
  function voiceKindWord(opt) {
    return opt.kind === "yes" ? "yes" : opt.kind === "no" ? "no" : opt.kind === "always" ? "always"
         : stripMarkdown(opt.label || "that");
  }
  // A phrase while a dialog listens: "session two yes" answers THAT one
  // (voice stays), "what is it asking" / "say that again" reads this one
  // again, anything else is this dialog's answer.
  function voiceDialogHeard(text, spokeAt) {
    if (voiceAnswerOther(text, spokeAt)) return;
    var c = voiceCommand(text);
    if (c && (c.kind === "question" || c.kind === "repeat") && voice.dialog) { voiceReadDialog(voice.dialog); return; }
    voiceDialogAnswer(text, spokeAt);
  }
  function voiceDialogAnswer(text, spokeAt) {
    var d = voice.dialog;
    if (!d) { voiceIdle(); return; }
    var opt = voiceParseAnswer(text, d.options);
    if (!opt) { voiceDialogRetry(); return; }
    voiceAnswerPost(voice.session, d.id, askOptKeys(opt), voiceKindWord(opt), "", undefined, spokeAt, voiceListen_.listenAt);
  }
  // POST /answer, pinned to the dialog it was read from, by the person.
  // This session's: "Answered yes." and it is working again. Another's
  // ("session two yes"): said with its name first, and voice stays here.
  // text: the router's free-text answer (a select question's "Type
  // something"), typed with the keys.
  //
  // spokeAt: when the phrase began (ms). Nothing is posted unless that was
  // VOICE_ANSWER_AFTER_MS after this page first had the dialog
  // (voiceAnswerInTime) — a "yes" said before a prompt came up never
  // answers it (voiceEarly reads the prompt instead).
  function voiceAnswerPost(title, dialogId, keys, word, say, text, spokeAt, listenAt) {
    var mine = title === voice.session, name = nameOf(title);
    if (!voiceAnswerInTime(title, dialogId, spokeAt, listenAt)) { voiceEarly(title, String(dialogId), ""); return; }
    voiceSetState("sending", word);
    var body = { keys: keys, dialog_id: dialogId, by: "user" };
    if (text) body.text = String(text);
    fetch("/api/instances/" + encodeURIComponent(title) + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (voice.state === "off" || (mine && voice.session !== title)) return;
        if (r.ok) {
          voiceDialogAnswered(title, dialogId);   // answered: the next prompt (even an identical one) is new
          if (mine) {
            voice.dialog = null;
            voice.asked = false;
            voice.lastSay = { text: "", ts: 0 };   // the agent carries on: a new turn
            voice.answeredAt = Date.now();         // the row reads clarify for a poll or two yet
          }
          askAnsweredByVoice(title, dialogId);
          var line = say ? voiceNameFirst(title, say) : mine ? "Answered " + word + "." : name + ": answered " + word + ".";
          speakLine(line).then(function (ok) {
            if (!ok) return;
            if (mine) voiceSetState("working", ""); else voiceIdle(vbox().value.trim() ? voiceKept() : undefined);
          });
          return;
        }
        if (r.status === 409 && j && j.dialog_changed) {
          askDialogChanged(title);
          if (!mine) { voiceSayThenIdle(name + " is asking something else now."); return; }
          voice.dialog = null;
          voice.dialogKey = "";
          voiceSetState("idle", "");
          voiceDialog();
          return;
        }
        if (r.status === 409 && j && j.dialog_answered) {
          voiceDialogAnswered(title, dialogId);   // answered (elsewhere): the next prompt is new
          if (mine) voice.dialog = null;
          askDialogAnswered(title);
          voiceSayThenIdle("Already answered.");
          return;
        }
        voiceError((j && j.error) || ("HTTP " + r.status));
        voiceSayThenIdle("Couldn't answer that.");
      });
    }).catch(function (err) {
      if (voice.state === "off") return;
      voiceError(String((err && err.message) || err));
      voiceSayThenIdle("Couldn't answer that.");
    });
  }

  // --- switching, "what needs me", status, summarize ------------------------------
  // Display names (nameOf) and titles: a prefix match, then word overlap,
  // then loose containment; a tie or no match reads the candidates.
  function voiceMatchSession(query) {
    var q = voiceNorm(query);
    var rows = instances.map(function (i) {
      return { title: i.title, name: nameOf(i.title), n: voiceNorm(nameOf(i.title)), t: voiceNorm(i.title) };
    });
    if (!q) return { hit: null, cands: rows };
    var pre = rows.filter(function (r) { return r.n.indexOf(q) === 0 || r.t.indexOf(q) === 0; });
    if (pre.length === 1) return { hit: pre[0], cands: [] };
    if (pre.length > 1) return { hit: null, cands: pre };
    var qw = q.split(" ");
    var scored = rows.map(function (r) {
      var words = (r.n + " " + r.t).split(" ");
      return { r: r, n: qw.filter(function (w) { return words.indexOf(w) >= 0; }).length };
    }).filter(function (x) { return x.n > 0; }).sort(function (a, b) { return b.n - a.n; });
    if (scored.length === 1 || (scored.length > 1 && scored[0].n > scored[1].n)) return { hit: scored[0].r, cands: [] };
    if (scored.length > 1) return { hit: null, cands: scored.map(function (x) { return x.r; }) };
    var loose = rows.filter(function (r) {
      return r.n.indexOf(q) >= 0 || r.t.indexOf(q) >= 0 || (r.n && q.indexOf(r.n) >= 0);
    });
    if (loose.length === 1) return { hit: loose[0], cands: [] };
    return { hit: null, cands: loose };
  }
  function voiceSwitch(query) {
    var m = voiceFindSessions(query);
    if (!m.hit && !m.cands.length) m = voiceMatchSession(query);
    if (!m.hit) {
      var cands = m.cands.length ? m.cands : voiceMatchSession("").cands;
      var names = cands.slice(0, 5).map(function (r) { return r.name; });
      var line = m.cands.length ? "Which one: " + voiceOr(names) + "?"
               : names.length ? "No session called " + query + ". Sessions: " + names.join(", ") + "." : "There are no sessions.";
      // The router's pick works once it answers again: the choice rides along.
      if (m.cands.length) voicePendingKeep({ pending: { kind: "pick", candidates: cands.slice(0, 6).map(function (r) { return { title: r.title, name: r.name }; }) } });
      voiceSayThenListen(line, m.cands.length > 0);
      return;
    }
    voiceSwitchTo(m.hit.title);
  }
  function voiceOr(names) {
    return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " or " + names[names.length - 1];
  }
  // The router's find_sessions (voice_router.py), for the offline table: a
  // name said in plain speech — "the sitecheck session", "bot seven", "the
  // settings one". Every word but the/my/session/one… names a word of a
  // session's name or title, across hyphens and digits (a plural or its
  // start, three letters, allowed); the whole name said wins. {hit, cands}
  // like voiceMatchSession.
  var VOICE_AROUND = /^(?:the|my|a|an|our|this|that|session|sessions|window|windows|one|ones|called|named)$/;
  function voiceToks(text) {
    var out = [];
    voiceNorm(text).replace(/'/g, "").split(" ").forEach(function (w) {
      (w.match(/[a-z]+|[0-9]+/g) || []).forEach(function (part) {
        var n = /^(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)$/.test(part) ? voiceNumber(part) : 0;
        out.push(n ? String(n) : part);
      });
    });
    return out;
  }
  function voiceWordHit(q, n) {
    if (q === n) return true;
    if (/^[0-9]+$/.test(q) || /^[0-9]+$/.test(n)) return false;
    return q + "s" === n || n + "s" === q || q + "es" === n || n + "es" === q || (q.length >= 3 && n.indexOf(q) === 0);
  }
  function voiceFindSessions(query) {
    var said = voiceNorm(query).replace(/'/g, "").split(" ").filter(function (w) { return w && !VOICE_AROUND.test(w); });
    said = voiceToks(said.join(" "));
    var core = said.filter(function (w) { return w !== "bot" && w !== "agent"; });
    if (!core.length) return { hit: null, cands: [] };
    var hits = [];
    instances.forEach(function (i) {
      var labels = [voiceToks(nameOf(i.title)), voiceToks(i.title)];
      for (var k = 0; k < labels.length; k++) {
        var lt = labels[k], joined = lt.join("");
        var ok = core.every(function (w) { return lt.some(function (t) { return voiceWordHit(w, t); }) || joined.indexOf(w) >= 0 && w.length >= 4; });
        if (ok) {
          hits.push({ r: { title: i.title, name: nameOf(i.title), n: voiceNorm(nameOf(i.title)), t: voiceNorm(i.title) }, exact: said.join("") === joined });
          return;
        }
      }
    });
    var exact = hits.filter(function (h) { return h.exact; });
    if (exact.length === 1) return { hit: exact[0].r, cands: [] };
    if (hits.length === 1) return { hit: hits[0].r, cands: [] };
    return { hit: null, cands: hits.map(function (h) { return h.r; }) };
  }
  // "focus parser" / "open login fix": only a session whose name (or
  // title) is said, or starts so — a looser match is a prompt's words.
  function voiceStrictMatch(query) {
    var q = voiceNorm(query).replace(/^the /, "");
    var m = voiceMatchSession(q);
    return !!(q && m.hit && (m.hit.n.indexOf(q) === 0 || m.hit.t.indexOf(q) === 0));
  }
  // The Nth row of the Sessions sheet as it is shown (rowOrder), 1-based.
  function voiceRowTitle(n) {
    return n >= 1 && n <= rowOrder.length ? rowOrder[n - 1] : "";
  }
  // "session two": the second row shown.
  function voiceSwitchIndex(n) {
    var title = voiceRowTitle(n);
    if (!title) { voiceSayThenIdle("There is no session " + n + "."); return; }
    voiceSwitchTo(title);
  }
  // "next session" / "previous session": a step from this session's row,
  // round the ends.
  function voiceSwitchRel(delta) {
    var n = rowOrder.length;
    if (!n) { voiceSayThenIdle("There are no sessions."); return; }
    var i = rowOrder.indexOf(voice.session || current);
    voiceSwitchTo(rowOrder[i < 0 ? 0 : (((i + delta) % n) + n) % n]);
  }
  // Voice follows the selection (voiceOnSelect), as a tap on the row would
  // — the sheet closes the same way.
  function voiceSwitchTo(title) {
    var inst = instByTitle(title) || {}, news = voiceSwitchNews(title);   // before select() marks it heard
    closeSheet(sessionsSheet);
    select(title);
    speakLine(voiceSwitchLine(title, news)).then(function (ok) {
      if (!ok) return;
      if (inst.activity === "clarify") { voice.dialogKey = ""; voiceDialog(); } else voiceIdle();
    });
  }
  // What a switch says (voice_router.switch_line): its state and task, and
  // its last reply only when it is news. The page's own switch passes
  // `news` (voiceSwitchNews: the reply ended after the listener last heard
  // that session, and within the news window — "" when it is not news);
  // without it (a line built for the rows) the reply counts as news when
  // the turn ended in the last VOICE_FRESH_REPLY_S (an idle row's
  // activity_since). A session done a while ago is not read out again:
  // "what did it say" reads it.
  var VOICE_FRESH_REPLY_S = 120;
  // The line is the session's NAME alone (it said the state word and the
  // task headline too — "Now on hackathon-2, idle: explain how to add …" —
  // which the owner heard as the whole thing on every switch, 2026-10-28).
  function voiceSwitchLine(title, news) {
    var inst = instByTitle(title) || {};
    var line = endSentence(nameOf(title));
    if (typeof news === "string") return news ? line + news : line;
    var since = Number(inst.activity_since) || 0, age = Date.now() / 1000 - since;
    if (inst.last_say && inst.activity === "idle" && since > 0 && age >= 0 && age <= VOICE_FRESH_REPLY_S) {
      line += " " + endSentence(stripMarkdown(inst.last_say));
    }
    return line;
  }
  // "What did it say?" with the router out of reach: the Say line the row
  // carries, whatever its age.
  function voiceReadLast() {
    var inst = instByTitle(voice.session), name = nameOf(voice.session);
    var said = inst && inst.last_say ? endSentence(stripMarkdown(inst.last_say)) : "";
    voiceSayThenIdle(!inst ? name + " is not listed." : said ? name + " said: " + said : name + " hasn't said anything yet.");
  }
  // "What is it asking?": this session's dialog is read out again (and
  // listened for); else the question its Say line asked.
  function voiceQuestion(title) {
    var inst = instByTitle(title), name = nameOf(title);
    if (title === voice.session && inst && inst.activity === "clarify") {
      voice.dialogKey = "";
      voiceSetState("idle", "");
      voiceDialog();
      return;
    }
    var q = voiceAsks(title) === "question"
      ? String((inst && inst.last_say) || (title === voice.session ? voice.lastSay.text : "")) : "";
    voiceSayThenIdle(q ? name + ": " + endSentence(stripMarkdown(q))
                     : inst && inst.activity === "clarify" ? name + " needs you: open the screen."
                     : name + " isn't asking anything.");
  }
  function voiceNeedsMe() {
    // The one Needs-you list (needsYouKind), in its order.
    // (Every sessionState(i).inBell row has a kind; the kind adds halted
    // routes, a plan waiting for Go and a branch ready for its PR.)
    var rows = instances.filter(function (i) {
      return !!needsYouKind(i) || (sessionState(i).inBell && !checkerQuiet(i, sessionState(i)));
    })
      .sort(function (a, b) { return attnRank(a) - attnRank(b); }).slice(0, 3);
    var line = rows.length ? rows.map(function (i) {
      var ss = sessionState(i), name = nameOf(i.title), kind = needsYouKind(i);
      if (ss.reason === "question") return endSentence(name + " is asking: " + (i.last_say || "a question"));
      if (kind === "halted") return endSentence(name + "'s route is " + haltedWords(i).toLowerCase());
      if (atHaltPoint(i)) {
        var hp = rowFlight(i), hpAt = hp && hp.step ? String(hp.step.title || "").trim() : "";
        return endSentence(name + "'s route is paused " + (hpAt ? "before " + hpAt : "at its halt point") + ", waiting for Carry on");
      }
      if (kind === "plan") return endSentence(name + " has a plan waiting for Go");
      if (kind === "ready") return endSentence(name + " is pushed and ready for its PR");
      return endSentence(voiceStateLine(name, ss, i));
    }).join(" ") : "Nothing needs you.";
    speakLine(line).then(function (ok) { if (ok) voiceIdle(); });
  }
  // "go back": the session selected before this one (select() keeps it).
  function voiceSwitchBack() {
    if (!previousSel || !instByTitle(previousSel) || previousSel === current) {
      voiceSayThenIdle("There's no session to go back to.");
      return;
    }
    voiceSwitchTo(previousSel);
  }
  // "where am I": the focused session's name — an answer, not an echo.
  function voiceWhere() {
    var title = voice.session || current;
    voiceSayThenIdle(title ? endSentence(nameOf(title)) : "No session is open.");
  }
  // A scroll / interrupt the router carried out → the strip's word.
  function voiceActedWord(res) {
    var other = res.title && res.title !== (voice.session || current) ? " " + nameOf(String(res.title)) : "";
    if (res.kind === "interrupt") return res.ok ? "Interrupted" + other : "Couldn't interrupt";
    if (!res.ok) return "Couldn't scroll";
    if (res.amount === "top") return "At the top";
    if (res.amount === "bottom") return "At the bottom";
    return res.dir === "down" ? "Scrolled down" : "Scrolled up";
  }
  function voiceActed(res) {
    voiceStripNote(voiceActedWord(res));
    voiceChime("done");
  }
  // "what can I say": its sentence said, the whole list on a sheet (built
  // here once; the page's sheets share .sheet / .sheet-box).
  var voiceCmdSheet = null;
  function voiceCommandsShow(res) {
    var items = Array.isArray(res.items) ? res.items : [];
    if (items.length) {
      if (!voiceCmdSheet) {
        voiceCmdSheet = document.createElement("div");
        voiceCmdSheet.id = "voice-commands-sheet";
        voiceCmdSheet.className = "sheet hidden";
        voiceCmdSheet.setAttribute("role", "dialog");
        voiceCmdSheet.setAttribute("aria-label", "Voice commands");
        voiceCmdSheet.innerHTML = '<div class="sheet-box"><div class="sheet-title">Say…</div>' +
          '<div class="sheet-list voice-cmd-list"></div><div class="sheet-actions">' +
          '<button type="button" class="voice-cmd-close">Done</button></div></div>';
        voiceCmdSheet.addEventListener("click", function (e) {
          if (e.target === voiceCmdSheet || (e.target.classList && e.target.classList.contains("voice-cmd-close"))) closeSheet(voiceCmdSheet);
        });
        (sessionsSheet.parentNode || document.body).appendChild(voiceCmdSheet);
      }
      var list = voiceCmdSheet.querySelector(".voice-cmd-list");
      list.textContent = "";
      items.forEach(function (it) {
        var row = document.createElement("div");
        row.className = "voice-cmd";
        var say = document.createElement("div");
        say.className = "voice-cmd-say";
        say.textContent = "“" + String(it.say || "") + "”";
        var does = document.createElement("div");
        does.className = "voice-cmd-does";
        does.textContent = String(it.does || "");
        row.appendChild(say);
        row.appendChild(does);
        list.appendChild(row);
      });
      openSheet(voiceCmdSheet);
    }
    voiceSayThenIdle(String(res.say || "") || "Every command is on the screen.");
  }
  function voiceStatus() {
    var inst = instByTitle(voice.session);
    var name = nameOf(voice.session);
    var line;
    if (!inst) {
      line = name + " is not listed.";
    } else {
      var ss = sessionState(inst);
      var since = Number(inst.activity_since) || 0;
      var mins = since ? Math.round((Date.now() / 1000 - since) / 60) : 0;
      var dur = inst.activity === "working" && mins >= 1 ? " for " + mins + " minute" + (mins === 1 ? "" : "s") : "";
      line = voiceStateLine(name, ss, inst) + dur + "." +
             (inst.last_turn ? " " + endSentence(stripMarkdown(inst.last_turn)) : "");
    }
    speakLine(line).then(function (ok) { if (ok) voiceIdle(); });
  }
  // One model call on the server (10–45 s): the newest reply in two sentences.
  function voiceCondense() {
    var title = voice.session;
    voiceSetState("working", "Summarizing…");
    fetch("/api/instances/" + encodeURIComponent(title) + "/voice/condense", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (voice.state === "off" || voice.session !== title) return;
        var line = r.ok && j && j.text ? j.text
                 : r.status === 504 ? "That took too long."
                 : (j && j.error) || "Nothing to summarize.";
        speakLine(line).then(function (ok) { if (ok) voiceIdle(); });
      });
    }).catch(function () {
      if (voice.state === "off") return;
      speakLine("Couldn't summarize.").then(function (ok) { if (ok) voiceIdle(); });
    });
  }

  // --- on / off, the flag, the wake lock, config --------------------------------
  function voiceSetFlag(title, on) {
    return fetch("/api/instances/" + encodeURIComponent(title) + "/voice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on: !!on }),
    }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }
  // Whether this page will SAY something with the server's voice soon: voice
  // on with replies (or spoken confirmations), Everything, or the wake-word
  // standby (its switch says the session's name). Only then may reading the
  // config ready that voice: a local host (Voice Lab, gigabytes) stops when
  // idle and must not be woken by a page load, a refocus or the sheet —
  // nor by dictation alone (recognition runs in the server itself).
  function voiceWantsVoice() {
    var p = voice.prefs;
    return p.replies === "all" || !!p.wake || (voice.state !== "off" && (p.replies !== "off" || !!p.confirm));
  }
  // Whether to warm the server's recognition now (voiceSttWarm): speech
  // runs there, it streams, it says it is NOT in memory (an older server
  // says nothing: never), voice is on here (`on`), and the last warm-up was
  // VOICE_STT_WARM_EVERY_MS ago. Pure.
  function voiceSttWarmWanted(cfg, on, lastWarm, now) {
    var r = (cfg && cfg.server_ready) || {};
    return !!on && cfg.stt === "server" && r.stt_stream === true && r.stt_loaded === false &&
      now - (lastWarm || 0) >= VOICE_STT_WARM_EVERY_MS;
  }
  // Voice is on and the config was read (voice turned on, a refocus, the
  // page's load): local recognition — unloaded after idle minutes, 1–7 s to
  // load again — starts loading while the person reaches for the mic.
  function voiceSttWarm() {
    var now = Date.now();
    if (!voiceSttWarmWanted(voice.cfg, voice.state !== "off", voice.sttWarmedAt, now)) return;
    voice.sttWarmedAt = now;
    var stt = voiceAdapters.serverStt;
    if (stt && stt.warmStt) stt.warmStt();
  }
  function voiceLoadCfg() {
    return fetch(voiceWantsVoice() ? "/api/voice" : "/api/voice?warm=0")
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (j) {
        // 404 / unreachable: the defaults the first time, else what we had
        // (a blink of the network must not swap adapters mid-conversation).
        if (j && typeof j === "object") {
          voice.cfg.stt = j.stt === "server" ? "server" : "phone";
          voice.cfg.tts = j.tts === "server" ? "server" : "phone";
          voice.cfg.approve_dialogs = j.approve_dialogs !== false;
          voice.cfg.server_ready = j.server_ready && typeof j.server_ready === "object" ? j.server_ready : {};
          // The server's word on how long /end's accurate final takes
          // (`final_ms`, an advisory a newer server may send): the "over"
          // budget's seed until /end has been timed here (voiceEndBudgetMs).
          var adv = Number(voice.cfg.server_ready.final_ms || voice.cfg.server_ready.stt_final_ms || j.final_ms) || 0;
          if (adv > 0 && !voice.rec.endMs) voice.rec.endMs = adv;
          voice.cfg.backends = j.backends && typeof j.backends === "object" ? j.backends : { stt: [], tts: [] };
          voice.cfg.system = j.system && typeof j.system === "object" ? j.system : null;
          if (typeof j.say_all === "boolean") voiceSayAllSync(j.say_all);
          // The owner's words (Settings → Voice); an older server has none: ours.
          var hint = voiceDictHint();
          voiceWordsApply(j.words);
          voiceWordsShow(hint);
          // The owner's pronunciations: the phone's own voice shapes with them.
          voice.cfg.pronounce = Array.isArray(j.pronounce) ? j.pronounce : [];
        } else if (!voice.cfg.loaded) {
          voice.cfg.server_ready = {};
        }
        voice.cfg.loaded = true;
        voiceSttWarm();
        voiceApplyAdapters();
        voiceSheetCfg();
        voiceNodPrefetch(false);
        return voice.cfg;
      });
  }
  // The server's say-all marker against the Spoken replies pref: on load
  // (the first GET that carries it) a phone on Everything turns the marker
  // ON when it is off, once. It never turns it off on load — another
  // device may be the one listening to everything; off is only ever an
  // explicit switch away. An older server (no say_all) is left alone.
  function voiceSayAllSync(serverOn) {
    voice.cfg.say_all = serverOn;
    if (voice.sayAll.synced) return;
    voice.sayAll.synced = true;
    if (voice.prefs.replies === "all" && !serverOn) voiceSayAllPost(true);
  }
  function voiceSayAllPost(on) {
    voice.sayAll.synced = true;
    return fetch("/api/voice/say-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on: !!on }),
    }).then(function (r) {
      if (r.status === 403) {
        if (!voice.sayAll.denied) {
          voice.sayAll.denied = true;
          flashStatus("This computer can't change whether every prompt asks for a Say line — Everything still reads what this phone sends");
        }
        return null;
      }
      return r.ok ? r.json().catch(function () { return null; }) : null;
    }).then(function (j) {
      if (j && typeof j.say_all === "boolean") voice.cfg.say_all = j.say_all;
    }).catch(function () {});
  }
  // Which adapter does what, from GET /api/voice: the server's when Settings
  // say "server" AND the server reports ready (and this browser can record /
  // play), else the phone's. A swap mid-listen restarts the recognizer; a
  // server that is asked for but not ready is said once, in the strip.
  function voiceApplyAdapters() {
    var A = voiceAdapters, ready = voice.cfg.server_ready || {};
    var stt = (voice.cfg.stt === "server" || voice.sttFallback) && ready.stt && A.serverStt.available() ? A.serverStt : A.phoneStt;
    var tts = voice.cfg.tts === "server" && ready.tts && A.serverTts.available() ? A.serverTts : A.phoneTts;
    if (voice.tts !== tts) {
      voice.tts.cancel();
      voice.tts = tts;
    }
    if (voice.stt !== stt) {
      var was = voice.stt.active();
      voice.stt.stop();
      voice.stt = stt;
      if (was && voiceIsListening()) voiceRecStart();
      if (stt === A.serverStt) {
        // The home-screen app can listen after all: no Safari needed.
        safariBanner.classList.add("hidden");
        if (voice.state === "idle" && !voiceIsListening()) voiceCaption(voiceTalkHint());
        fitSoon();
      }
    }
    if (voice.cfg.stt === "server" && !ready.stt && !voice.sttHinted && voice.state !== "off") {
      voice.sttHinted = true;
      voiceError("Server recognition isn't ready — " +
        (ready.stt_detail || ready.detail || "see Settings → Voice") + ". Using the phone's.");
    }
    safariAltEl.classList.toggle("hidden", voice.cfg.stt === "server");
  }
  // The phone's recognizer failed for good (no speech service in this
  // browser): the server's takes over for the rest of this page when it is
  // ready, whatever Settings say → whether it did.
  function voiceSttFallbackToServer() {
    var A = voiceAdapters, ready = voice.cfg.server_ready || {};
    if (!ready.stt || !A.serverStt.available()) return false;
    voice.sttFallback = true;
    voiceApplyAdapters();
    return voice.stt === A.serverStt;
  }
  // Give the microphone back: every adapter that may hold it — now, or (ms:
  // the page hid) the server recognizer's warm stream in ms unless it is
  // used again first.
  function voiceSttRelease(ms) {
    var A = voiceAdapters;
    [A.phoneStt, A.serverStt].forEach(function (a) { if (a && a.release) a.release(ms); });
  }
  function voiceWakeLock() {
    if (!navigator.wakeLock || voice.wake || voice.wakeAsked || document.hidden) return;
    voice.wakeAsked = true;   // one request at a time: never two locks held
    try {
      navigator.wakeLock.request("screen").then(function (lock) {
        voice.wakeAsked = false;
        // Voice went off (or the page hid) while it was being granted.
        if (voice.state === "off" || document.hidden) { try { lock.release(); } catch (e) {} return; }
        voice.wake = lock;
        lock.addEventListener("release", function () { if (voice.wake === lock) voice.wake = null; });
      }).catch(function () { voice.wakeAsked = false; });
    } catch (e) { voice.wakeAsked = false; }
  }
  function voiceWakeRelease() {
    var l = voice.wake;
    voice.wake = null;
    if (l) { try { l.release(); } catch (e) {} }
  }
  // Inside the gesture, before anything async: the empty utterance that
  // unlocks speech, then the audio session so the silent switch is ignored.
  function voicePrime() {
    voice.tts.prime();
    // The server adapters play and meter through one AudioContext, which
    // iOS and Chrome run only when it was made (or resumed) in a gesture;
    // the chimes (voiceChime) play through it too.
    if (voice.cfg.stt === "server" || voice.cfg.tts === "server" || voice.prefs.wake || voice.prefs.sounds !== false) voiceAudioCtx();
    voice.primed = true;
    voiceAudioSession(voiceMayCapture());
    // The page may record: its capture module loads now, not at the press.
    var stt = voiceAdapters.serverStt;
    if (voiceMayCapture() && stt && stt.preload) stt.preload();
  }
  // Whether this page may open the microphone itself (the server's
  // recognizer, by choice or as the fallback; the wake word's standby) —
  // the phone's own recognizer captures through the OS, not the page.
  function voiceMayCapture() {
    return voice.cfg.stt === "server" || !!voice.sttFallback || !!voice.prefs.wake;
  }
  // iOS's audio session (Safari 17+, navigator.audioSession): "playback" so
  // the silent switch does not mute the page — but that category refuses
  // audio CAPTURE (getUserMedia: InvalidStateError "audio session category
  // is not compatible with audio capture"), so a page that may open the
  // microphone takes "play-and-record" (also unmuted by the switch).
  function voiceAudioSession(capture) {
    try {
      if (!navigator.audioSession) return;
      var want = capture ? "play-and-record" : "playback";
      if (navigator.audioSession.type !== want) navigator.audioSession.type = want;
    } catch (e) {}
  }
  function voiceTurnOn(title, listenAfter) {
    voice.session = title;
    var inst = instByTitle(title) || {};
    // What the session last said is on the screen already: heard, not news,
    // whatever its stamp (a phone clock is not the server's): until the
    // first send, that text is never spoken.
    voice.lastSay = { text: String(inst.last_say || ""), ts: Infinity };
    voice.newsFrom = Date.now();   // nothing that ended before this is news (voiceIsNews)
    voiceHeardNow(title);
    voice.pendingSay = null;
    voice.expectSay = null;
    voice.dialogKey = "";
    voiceHearHide();
    voiceSetState("idle", voiceTalkHint());
    voicePersist();
    voiceWakeLock();
    voiceEventsOpen();
    voiceLoadCfg();
    if (!inst.voice) voiceSetFlag(title, true);
    // The first time in this browser: How to talk first — the listen this
    // tap would have started waits for Got it (a tap too: the mic starts there).
    if (voiceTutFirst(listenAfter)) return;
    if (listenAfter) voiceListen("prompt", VOICE_TAP_MS, false, true);
  }
  function voiceMoveTo(title) {
    var inst = instByTitle(title) || {};
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    voiceSpeechStop(false);
    voiceAckStop();
    if (voice.session) voice.heardAt[voice.session] = Date.now();   // looked at until now
    voiceHeardNow(title);
    voice.session = title;
    voice.lastSay = { text: String(inst.last_say || ""), ts: Infinity };
    voice.pendingSay = null;
    voice.expectSay = null;      // the last prompt went to another session
    voice.asked = false;
    voice.dialog = null;
    voice.dialogKey = "";
    voiceSetState("idle", voiceTalkHint());
    voicePersist();
    if (!inst.voice) voiceSetFlag(title, true);
    if (!voiceSheet.classList.contains("hidden")) voiceSheetSession.textContent = nameOf(title);
  }
  function voiceOff() {
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    voiceSttRelease();
    voiceSpeechStop(true);
    voiceAckStop();
    // The socket stays while the page shows (voiceEventsWanted): asks and
    // answers are pushed, and Everything still reads other sessions' turns.
    voiceWakeRelease();
    voice.pendingSay = null;
    voice.dialog = null;
    voice.box = null;
    voiceSetState("off", "");
    voiceError("");
    voicePersist();
  }

  // --- the wake word: "MindFlock" on its own starts listening --------------------
  // prefs.wake (the sheet's "Listen for “MindFlock”", off by default). While
  // voice is on, the page is in front and nothing else has the mic or the
  // speaker — not listening, nothing being recorded or on its way, no line
  // being said nor VOICE_WAKE_AFTER_SPEECH_MS after one (voiceWakeGate) — the
  // server recognizer's warm stream feeds the standby (ServerSTT.standby): a
  // level detector on the phone (voiceWakeStep), no server traffic. A lone
  // utterance — quiet before it, VOICE_WAKE_MIN_MS..VOICE_WAKE_MAX_MS of
  // sound, quiet after — is cut out (+VOICE_WAKE_LEAD_MS of lead-in) and sent
  // as a 16 kHz WAV to POST /api/voice/wake: one in flight, one per
  // VOICE_WAKE_GAP_MS — one that comes meanwhile is KEPT (the newest) and
  // goes the moment that check says no, if its word ended at most
  // VOICE_WAKE_PENDING_MS before (voiceWakeFlush): a cough or a key click
  // checked just before the word never swallows the word. The server says
  // whether it was the word alone (a
  // sentence never is). wake → the chime (voiceWakeChime), "Yes?", a tick,
  // then listening exactly as a tap does (toggle); anything else → nothing.
  // 409 (no recognizer) / 404 (an older server) / the mic refused → the pref
  // goes off and the strip says why. The mic's ring shows the standby
  // (data-standby) and still moves with the room. Hidden → the standby stops
  // and the stream goes back as for any hidden page; visible → it starts
  // again (a new getUserMedia when the browser cut the stream); a context the
  // browser will not resume outside a gesture (iOS) waits for one tap
  // anywhere. While the phone's own recognizer listens, the stream is given
  // back: that recognizer needs the mic to itself.
  var VOICE_WAKE_GAP_MS = 400;            // one check per this long (the detector needs ~0.8 s between two anyway)
  var VOICE_WAKE_PENDING_MS = 2500;       // a word kept while a check was in flight still goes this long after it ended
  var VOICE_WAKE_AFTER_SPEECH_MS = 500;   // no standby while the page speaks and this long after
  var VOICE_WAKE_CHIME_MS = 130;          // the chime's length: the recorder skips it
  var VOICE_WAKE_SKIP_PAD_MS = 100;       // ...and this much more (the audio engine's latency)
  var VOICE_WAKE_TIMEOUT_MS = 10000;      // a check's own cap
  var VOICE_WAKE_GESTURE_MS = 5000;       // a refused mic this long after a tap is a refusal, else "tap once"
  var voiceWake_ = { inflight: false, at: 0, speaking: false, spokeAt: 0, timer: null, needTap: false,
                     tapArmed: false, gestureAt: 0, checks: 0, wakes: 0, chimes: 0, last: null, note: "",
                     endAt: 0, wakeMs: -1,     // the last word's end (wall clock), and its end → listening (ms)
                     pending: null, pendTimer: null };   // the word kept while a check was in flight: {blob, r}
  voice.wakeState = voiceWake_;   // tests read it
  // Any tap: a refused microphone right after one is the person's answer.
  document.addEventListener("click", function () { voiceWake_.gestureAt = Date.now(); }, true);
  // Pure: why a lone utterance is not checked now ("" = it is). g: on,
  // hidden, listening, recording, speaking, spokeAgo, inflight, sinceCheck.
  function voiceWakeGate(g) {
    if (!g.on) return "off";
    if (g.hidden) return "hidden";
    if (g.listening) return "listening";
    if (g.recording) return "recording";
    if (g.speaking || g.spokeAgo < VOICE_WAKE_AFTER_SPEECH_MS) return "speaking";
    if (g.inflight) return "inflight";
    if (g.sinceCheck < VOICE_WAKE_GAP_MS) return "rate";
    return "";
  }
  voice.wakeGate = voiceWakeGate;
  function voiceWakeLive() {
    var A = voiceAdapters, W = voiceWake_, now = Date.now();
    return voiceWakeGate({
      on: !!voice.prefs.wake && voice.state !== "off" && !W.needTap,
      hidden: document.hidden,
      listening: voiceIsListening(),
      recording: A.serverStt.active() || A.serverStt.pending() || A.phoneStt.active(),
      speaking: !!voiceSpeech.playing,
      spokeAgo: now - W.spokeAt,
      inflight: W.inflight,
      sinceCheck: now - W.at,
    });
  }
  // The standby follows the gate: it runs unless the gate is shut for more
  // than the check itself (in flight, the rate limit: the detector goes on).
  // This page's listening lease (POST /api/voice/listen {on, client}): the
  // server keeps its recognition in memory only while some page listens, so
  // the standby holds one — renewed every VOICE_LISTEN_RENEW_MS, well inside
  // the server's 180 s — and gives it back the moment it stops.
  var VOICE_LISTEN_RENEW_MS = 60000;
  var voiceLease = { on: false, timer: null };
  function voiceListenLease(on) {
    on = !!on;
    if (voiceLease.on === on) return;
    voiceLease.on = on;
    clearInterval(voiceLease.timer);
    voiceLease.timer = null;
    function post(v) {
      try {
        fetch("/api/voice/listen", { method: "POST", headers: { "Content-Type": "application/json" },
                                     body: JSON.stringify({ on: v, client: VOICE_CLIENT_ID }) }).catch(function () {});
      } catch (e) {}
    }
    post(on);
    if (on) voiceLease.timer = setInterval(function () { post(true); }, VOICE_LISTEN_RENEW_MS);
  }
  function voiceWakeSync() {
    var A = voiceAdapters.serverStt, W = voiceWake_;
    var want = !!voice.prefs.wake && voice.state !== "off" && !document.hidden;
    voiceListenLease(want && A.available() && (voice.cfg.server_ready || {}).stt !== false);
    if (want && !A.available()) { voiceWakeOff("No microphone for a web page here — listening for “" + voiceWakeName() + "” is off."); return; }
    var ready = voice.cfg.server_ready || {};
    if (want && ready.stt === false) {
      voiceWakeOff("Listening for “" + voiceWakeName() + "” is off: the server has no speech recognition ready (Settings → Voice).");
      return;
    }
    A.hold(want);
    var why = want ? voiceWakeLive() : "off";
    var run = why === "" || why === "inflight" || why === "rate";
    clearTimeout(W.timer);
    if (why === "speaking" && !voiceSpeech.playing) {
      W.timer = setTimeout(voiceWakeSync, Math.max(0, VOICE_WAKE_AFTER_SPEECH_MS - (Date.now() - W.spokeAt)) + 20);
    }
    if (run && !A.standbyOn()) A.standby(voiceWakeHandlers);
    else if (!run && A.standbyOn()) {
      A.standbyStop();
      if (!voiceIsListening()) voiceLevel(null);
    }
    if (want && why === "listening" && voice.stt !== A && A.warm()) A.release();
    if (voiceBtn.hasAttribute("data-standby") !== run) voiceBtn.toggleAttribute("data-standby", run);
    voiceWakeNoteShow();
  }
  var voiceWakeHandlers = {
    onLevel: function (v) { if (!voiceIsListening()) voiceLevel(v, true); },
    // A clip is cut while a check is in flight too: voiceWakeCheck keeps it.
    wanted: function () { var why = voiceWakeLive(); return why === "" || why === "inflight" || why === "rate"; },
    onClip: function (blob, r) { voiceWakeCheck(blob, r); },
    onReady: function (ctx) { voiceWakeCtxCheck(ctx); },
    onError: function (code) {
      // Refused right after a tap: refused. Long after (the page came back,
      // no gesture): the browser wants one — a tap anywhere tries again.
      if (code === "not-allowed" && Date.now() - voiceWake_.gestureAt > VOICE_WAKE_GESTURE_MS) { voiceWakeNeedTap(); return; }
      voiceWakeOff(code === "not-allowed" ? "Microphone permission denied — listening for “" + voiceWakeName() + "” is off."
        : code === "audio-capture" ? "No microphone found — listening for “" + voiceWakeName() + "” is off."
        : "The microphone did not start (" + code + ") — listening for “" + voiceWakeName() + "” is off.");
    },
  };
  // The audio flows only through a running context: one the browser keeps
  // suspended (iOS, back from the background, no gesture) waits for a tap.
  function voiceWakeCtxCheck(ctx) {
    if (!ctx || ctx.state === "running") return;
    var done = false;
    function check() {
      if (done) return;
      done = true;
      if (ctx.state !== "running" && voice.prefs.wake && voice.state !== "off") voiceWakeNeedTap();
    }
    try { ctx.resume().then(check, check); } catch (e) {}
    setTimeout(check, 600);
  }
  function voiceWakeNeedTap() {
    var W = voiceWake_;
    W.needTap = true;
    voiceWakeSync();
    if (voice.state === "idle") voiceCaption("Tap anywhere to listen for “" + voiceWakeName() + "” again");
    if (W.tapArmed) return;
    W.tapArmed = true;
    document.addEventListener("click", function once() {
      document.removeEventListener("click", once, true);
      W.tapArmed = false;
      voiceAudioCtx();   // inside the gesture
      W.gestureAt = Date.now();
      W.needTap = false;
      voiceWakeSync();
    }, true);
  }
  // Pref off, with the reason in the strip and the sheet.
  function voiceWakeOff(msg) {
    voice.prefs.wake = false;
    voiceWake_.note = msg || "";
    voiceWake_.needTap = false;
    voicePersist();
    voiceWakeEl.checked = false;
    if (msg && voice.state !== "off") voiceError(msg);
    voiceWakeSync();
  }
  function voiceWakeSpeaking(on) {
    var W = voiceWake_;
    if (W.speaking === on) return;
    if (!on) W.spokeAt = Date.now();
    W.speaking = on;
    voiceWakeSync();
  }
  function voiceWakeCheck(blob, r) {
    var W = voiceWake_, why = voiceWakeLive();
    if (why === "inflight" || why === "rate") {
      W.pending = { blob: blob, r: r };   // the newest; it goes on the no (voiceWakeFlush)
      clearTimeout(W.pendTimer);
      if (why === "rate") W.pendTimer = setTimeout(voiceWakeFlush, Math.max(0, VOICE_WAKE_GAP_MS - (Date.now() - W.at)) + 5);
      return;
    }
    if (why) return;   // something took over while the clip was encoded
    W.endAt = r && r.endAt ? r.endAt : Date.now();
    W.inflight = true;
    W.at = Date.now();
    W.checks++;
    var t0 = W.at, a = window.AbortController ? new AbortController() : null;
    var timer = a ? setTimeout(function () { try { a.abort(); } catch (e) {} }, VOICE_WAKE_TIMEOUT_MS) : null;
    fetch("/api/voice/wake?lang=" + encodeURIComponent(String(navigator.language || "en").split(";")[0]), {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: blob,
      signal: a ? a.signal : undefined,
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j || {} }; });
    }).then(function (x) {
      clearTimeout(timer);
      W.inflight = false;
      if (x.r.status === 409 || x.r.status === 404 || x.r.status === 405) {
        W.last = { error: String(x.j.error || ("HTTP " + x.r.status)), at: Date.now() };
        voiceWakeOff(x.r.status === 409
          ? "Listening for “" + voiceWakeName() + "” is off: the server has no speech recognition ready (Settings → Voice)."
          : "Listening for “" + voiceWakeName() + "” is off: this server is too old for it.");
        return;
      }
      if (!x.r.ok) { W.last = { error: String(x.j.error || ("HTTP " + x.r.status)), at: Date.now() }; return; }
      W.last = { text: String(x.j.text || ""), wake: !!x.j.wake, ms: Number(x.j.ms) || (Date.now() - t0), error: "", at: Date.now() };
      // {wake, rest}: the word and a command in one breath — `rest` is
      // that command, said to MindFlock (voiceWoke); absent / "" alone.
      if (x.j.wake) { W.pending = null; voiceWoke(typeof x.j.rest === "string" ? x.j.rest.trim() : "", r); }
      else voiceWakeFlush();
    }).catch(function (err) {
      clearTimeout(timer);
      W.inflight = false;
      W.last = { error: err && err.name === "AbortError" ? "the server took too long" : String((err && err.message) || err), at: Date.now() };
      voiceWakeFlush();
    });
  }
  // The kept word goes once the gate opens again — if it is still fresh and
  // nothing (listening, a line said, a hidden page) shut the gate meanwhile.
  function voiceWakeFlush() {
    var W = voiceWake_, p = W.pending, why = voiceWakeLive();
    if (!p || why === "inflight" || why === "rate") return;
    W.pending = null;
    clearTimeout(W.pendTimer);
    if (why || Date.now() - ((p.r && p.r.endAt) || 0) > VOICE_WAKE_PENDING_MS) return;
    voiceWakeCheck(p.blob, p.r);
  }
  // The word: listening at once, as a tap in toggle mode (a line being
  // said is cut first; the microphone is warm, so the dictation's stream
  // opens now) — and the chime, "Yes?", a tick in the same moment. The
  // recorder skips the audio while the chime plays (skipUntil: its length
  // and one block of the engine's latency), so the chime is never
  // transcribed. W.wakeMs: the word's end → listening (Diagnostics, the
  // trace). A tap or a send that came first wins.
  // `rest`: the words said after the word in the same breath (POST
  // /api/voice/wake's `rest`): the listen's first phrase, said to MindFlock
  // (voiceAddressed "rest") — handled at once, never repeated. Else the
  // listen's first phrase is addressed ("first"). `clip`: the word's clip
  // (its `to` on the standby's clock): what was said after it, before the
  // chime, is the new recording's lead-in (voiceWakeLead) — the words said
  // while the server checked the word are not lost.
  function voiceWoke(rest, clip) {
    var W = voiceWake_;
    if (voice.state === "off" || voice.state === "sending" || voiceIsListening() || document.hidden) return;
    W.wakes++;
    var now = Date.now();
    W.wakeMs = Math.max(0, now - (W.endAt || now));
    // Before the chime sounds: the standby's audio after the word.
    var lead = !rest && clip && voiceAdapters.serverStt.standbyAfter ? voiceAdapters.serverStt.standbyAfter(clip.to) : null;
    voiceWakeChime();
    voice.buzzAt = now;
    if (navigator.vibrate) { try { navigator.vibrate(12); } catch (e) {} }
    voiceCaption("Yes?");
    voiceBargeIn();
    voice.box = null;
    voiceListen_.woke = { skipUntil: now + VOICE_WAKE_CHIME_MS + VOICE_WAKE_SKIP_PAD_MS, wakeMs: W.wakeMs, lead: lead };
    voiceListen("prompt", VOICE_TAP_MS, false, true);
    voiceListen_.woke = null;   // a listen that did not start now (a barge-in's mute) is a plain one
    if (!voiceIsListening()) return;
    voiceListen_.addressed = rest ? "rest" : "first";
    if (rest) voiceHeard(rest, "prompt", "", W.endAt || now);
  }
  // The wake word's chime is the start chime (voiceChime).
  function voiceWakeChime() {
    var ok = voiceChime("start");
    if (ok) voiceWake_.chimes++;
    return ok;
  }
  // The line under the sheet's switch: what the standby is doing, or why it
  // went off.
  function voiceWakeNoteText() {
    var W = voiceWake_;
    if (!voice.prefs.wake) return W.note;
    if (W.needTap) return "Paused — tap anywhere to listen again";
    if (voice.state === "off") return "Starts with voice mode";
    return voiceBtn.hasAttribute("data-standby") ? "Listening for “" + voiceWakeName() + "” — the mic is open" : "Paused while the phone listens or speaks";
  }
  function voiceWakeNoteShow() {
    var t = voiceWakeNoteText();
    if (voiceWakeNote.textContent !== t) voiceWakeNote.textContent = t;
    voiceWakeNote.classList.toggle("hidden", !t);
  }

  // --- the gestures -------------------------------------------------------------------
  // click (a real activation on iOS and Android), never touchstart. Push to
  // talk, prefs.ptt: "toggle" — a tap starts listening, the next one (on the
  // mic or the strip) stops it, the words kept; "hold" —
  // pointerdown on the mic starts, letting go stops (voiceHoldStart /
  // voiceHoldEnd), and the click that release
  // fires is swallowed. The click still does everything a hold does not:
  // voice off → on, and a tap from a keyboard or a screen reader.
  var voiceHold = { on: false, swallowUntil: 0 };
  function voiceTap() {
    voicePrime();   // FIRST, synchronously — see the header
    if (voiceHold.swallowUntil > Date.now()) { voiceHold.swallowUntil = 0; return; }   // a hold's own click
    if (!current) { flashStatus("no session to talk to — pick one"); return; }
    var s = voice.state;
    if (!voice.stt.available()) {
      // No recognizer (an iPhone home-screen app, Firefox…): speech OUT still
      // works, so voice mode turns on as read-aloud — replies and dialogs
      // are spoken, the sheet's Diagnostics say why nothing listens — and
      // iOS gets the Safari banner with the address to carry over.
      if (IOS) voiceShowSafariBanner();
      if (s === "off") {
        voiceTurnOn(current, false);
        voiceCaption("No speech recognition here — replies are still read aloud");
      } else {
        voiceError("No speech recognition in this browser" + (IOS ? " — open the page in a Safari tab." : "."));
      }
      return;
    }
    // Hold to talk: the first tap turns voice on; the next press talks.
    if (s === "off") { voiceBargeIn(); voice.box = null; voiceTurnOn(current, voice.prefs.ptt !== "hold"); return; }
    // A line said over a continuous listen: the tap cuts it, the listen goes on.
    if (voiceIsListening() && voiceSpeech.playing && voiceSpeech.playing.over) {
      voiceBargeIn();
      voiceListen_.muteUntil = 0;
      voice.micMuteUntil = Date.now() + VOICE_BARGE_MUTE_MS;   // its tail is not heard
      return;
    }
    if (voiceIsListening()) { voiceListenOver(); return; }
    if (s === "sending") return;
    // idle, working or speaking: talk — a line being said is cut first (barge-in)
    voiceBargeIn();
    voice.box = null;
    voiceListen("prompt", VOICE_TAP_MS, false, true);
  }
  function voiceHoldStart(ev) {
    voicePrime();   // FIRST, synchronously — see the header
    voiceHold.swallowUntil = 0;   // a new press: the last release's click came (or never will)
    if (voice.prefs.ptt !== "hold" || (ev && ev.button)) return;
    var s = voice.state;
    if (s === "off" || s === "sending" || voiceIsListening() || !current || !voice.stt.available()) return;   // the click handles these
    voiceHold.on = true;
    try { voiceBtn.setPointerCapture(ev.pointerId); } catch (e) {}   // the release lands here even off the button
    voiceBargeIn();
    voice.box = null;
    voiceListen("prompt", VOICE_DICT_IDLE_MS, true);   // the finger says when it ends
  }
  function voiceHoldEnd(ev) {
    voicePrime();   // FIRST, synchronously: a touch activates on the release
    if (!voiceHold.on) return;
    voiceHold.on = false;
    // pointerup is followed by a click that is not a tap; pointercancel is not.
    if (!ev || ev.type !== "pointercancel") voiceHold.swallowUntil = Date.now() + 1000;
    if (voiceIsListening() && voiceListen_.held) voiceListenOver();
  }
  // Cancel: while dictating the words go too; otherwise whatever is being
  // said or awaited stops.
  function voiceCancelTap() {
    voiceSpeechStop(true);
    voiceAckStop();
    if (voiceIsListening()) { vbox().value = ""; vboxSized(); voice.dictated = false; }
    voiceListen_.until = 0;
    voiceListen_.overAfter = false;
    voiceListen_.sendTapped = false;
    voiceListen_.gen++;   // a route answer on its way is for nobody now
    voiceIdle();
  }
  // A box emptied by hand holds nothing dictated.
  composeEl.addEventListener("input", function () { if (!composeEl.value.trim()) voice.dictated = false; });
  voiceBtn.addEventListener("click", voiceTap);
  voiceBtn.addEventListener("pointerdown", voiceHoldStart);
  voiceBtn.addEventListener("pointerup", voiceHoldEnd);
  voiceBtn.addEventListener("pointercancel", voiceHoldEnd);
  // A long press is a hold, not the phone's context menu.
  voiceBtn.addEventListener("contextmenu", function (ev) { if (voice.prefs.ptt === "hold") ev.preventDefault(); });
  voiceCancelBtn.addEventListener("click", voiceCancelTap);
  voiceHushBtn.addEventListener("click", voiceHush);
  // The strip is the mic's big twin: a tap there while listening stops
  // too; while it talks ("Speaking…", the line), it stops talking.
  voiceStrip.addEventListener("click", function (ev) {
    if (ev.target === voiceStrip || voiceCaptionEl.contains(ev.target) ||
        ev.target === voiceLevelEl || ev.target === voiceLevelBar) {
      if (voiceIsListening()) voiceListenOver();
      else if (voiceSpeech.playing) voiceHush();
    }
  });

  // The button a deep link / a resume needs: a page cannot speak until it
  // has been tapped once. A small 🔊 chip in the message row, beside the mic
  // (mobile.css #composer > #voice-hear): it was a full-width block in the
  // strip, two lines tall for a long name, and pushed the output up for a
  // button (the owner: "takes up too much space").
  var composerRow = document.getElementById("composer");
  if (composerRow && voiceBtn && voiceBtn.parentNode === composerRow) composerRow.insertBefore(voiceHearBtn, voiceBtn);
  function voiceHearShow(label, run) {
    voice.hearPending = run;
    // The chip says 🔊 and whose reply (the CSS puts the 🔊); the whole
    // sentence is its name and its tooltip.
    voiceHearBtn.textContent = String(label).replace(/^Tap to hear /, "").replace(/^Tap to resume voice$/, "Resume");
    voiceHearBtn.title = label;
    voiceHearBtn.setAttribute("aria-label", label);
    voiceHearBtn.classList.remove("hidden");
    voiceStripSync();
    fitSoon();
  }
  function voiceHearHide() {
    voice.hearPending = null;
    voiceHearBtn.classList.add("hidden");
    voiceStripSync();
    fitSoon();
  }
  voiceHearBtn.addEventListener("click", function () {
    voicePrime();   // in the gesture, first
    var run = voice.hearPending;
    voiceHearHide();
    if (run) run();
  });
  // newsOnly (resuming voice, not the deep link's "Tap to hear"): an old
  // reply is not read — the same as nothing to hear (voiceIsNews).
  function voiceHearNow(title, newsOnly) {
    var inst = instByTitle(title) || {};
    if (inst.activity === "clarify") { voice.dialogKey = ""; voiceDialog(); return; }
    voiceFetchSay(title).then(function (j) {
      if (voice.session !== title || voice.state === "off") return;
      if (j && j.say && (!newsOnly || voiceIsNews(voicePhoneMs(j.ts), voiceHeardAt(title), Date.now()))) {
        voice.lastSay = { text: "", ts: 0 };   // the deep link's whole point is hearing it
        voiceReply({ say: j.say, has_question: j.has_question, ts: j.ts, at: j.ts, demand: true });
      } else {
        // Nothing to hear (no turn yet, or no words came out of it): say so
        // rather than go quiet, and listen — the tap was for a conversation.
        var line = inst.activity === "working" ? nameOf(title) + " is still working."
                 : nameOf(title) + " has nothing new to say.";
        speakLine(line).then(function (ok) { if (ok) voiceListenAfter("prompt", VOICE_TAP_MS); });
      }
    });
  }
  // select() calls this: voice follows the selected session; ?voice=1 and a
  // remembered voice session get their one-tap offer on the first selection.
  function voiceOnSelect(title) {
    if (!title) return;
    voice.heardAt[title] = Date.now();   // on screen: what ended before is not news, and its replies need no "In …:"
    if (voice.state !== "off") {
      if (title !== voice.session) voiceMoveTo(title);
      return;
    }
    if (voice.deepLink && !voice.armed) {
      voice.armed = true;
      if (IOS && !voice.stt.available()) voiceShowSafariBanner();
      voiceHearShow("Tap to hear " + nameOf(title), function () {
        voiceTurnOn(title, false);
        voiceHearNow(title);
      });
      return;
    }
    if (voice.saved && voice.saved.on && !voice.resumeOffered) {
      voice.resumeOffered = true;
      voiceHearShow("Tap to resume voice", function () {
        voiceTurnOn(title, false);
        voiceHearNow(title, true);
      });
    }
  }

  // --- hidden / visible -----------------------------------------------------------------
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) voice.newsFrom = Date.now();   // the page is back: what ended meanwhile is not news (voiceHeardAt)
    if (voice.state === "off") {
      // Everything with voice off: the socket and the queue follow the page.
      if (document.hidden) { voiceSpeechStop(true); voiceEventsClose(); }
      else { voice.eventsBackoff = 1000; voiceEventsOpen(); }
      return;
    }
    if (document.hidden) {
      clearTimeout(voiceListen_.timer);
      voice.stt.stop();
      // A quick look elsewhere comes back to a warm mic; a long one does not.
      voiceSttRelease(VOICE_KEEP_HIDDEN_MS);
      voiceSpeechStop(true);
      voiceAckStop();
      voiceEventsClose();
      voiceWakeRelease();
      if (voice.state !== "working") voiceSetState("idle", voiceTalkHint());
      voiceWakeSync();   // the standby stops; its stream went back with the rest
      return;
    }
    voiceWakeLock();
    voiceWakeSync();   // the standby again (the stream re-asked for if the browser cut it)
    voice.eventsBackoff = 1000;
    voiceEventsOpen();
    voiceLoadCfg();   // Settings may have moved speech to the server meanwhile
    var title = voice.session;
    voiceFetchSay(title).then(function (j) {
      if (!j || voice.session !== title || voice.state === "off") return;
      if (j.say && !voiceSaidAlready(String(j.say), Number(j.ts)))
        voiceReply({ say: j.say, has_question: j.has_question, ts: j.ts, at: j.ts });
    });
  });

  // --- the Safari banner (iOS without a recognizer) -------------------------------
  function voiceShowSafariBanner() {
    safariUrlEl.value = current
      ? location.origin + "/m?s=" + encodeURIComponent(current) + "&voice=1"
      : location.href;
    // The other way out: server recognition works in the home-screen app.
    safariAltEl.classList.toggle("hidden", voice.cfg.stt === "server");
    safariBanner.classList.remove("hidden");
    fitSoon();
  }
  safariCopyBtn.addEventListener("click", function () {
    var url = safariUrlEl.value;
    function fallback() { safariUrlEl.focus(); safariUrlEl.select(); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () { flashStatus("copied — paste it into Safari"); }, fallback);
    } else {
      fallback();
    }
  });
  safariCloseBtn.addEventListener("click", function () { safariBanner.classList.add("hidden"); fitSoon(); });

  // --- the tutorial: How to talk ------------------------------------------------------
  // A short card in the page's sheet style: the gesture, the words in the
  // box, the radio words, stopping, switching, answering, the wake word and
  // Spoken replies. It opens by itself the first time voice is turned on in
  // this browser (VOICE_TUT_STORE; storage that throws: once per page) — the
  // listen that turn-on would start waits for Got it — and from the voice
  // sheet's "How to talk". Got it closes it and remembers. Its lines name
  // the owner's words (voiceSaid, voiceWakeName) and are refilled whenever
  // GET /api/voice brings them (voiceWordsShow).
  var voiceTut_ = { shown: false, then: null };
  voice.tut = voiceTut_;   // tests read it
  voice.wordsNow = function () { return VOICE_W.words; };
  function voiceTutSeen() {
    try { return localStorage.getItem(VOICE_TUT_STORE) === "1"; } catch (e) { return voiceTut_.shown; }
  }
  // The lines: [what, how], every word quoted from VOICE_W.
  function voiceTutLines() {
    var W = VOICE_W.words;
    var stops = W.stop.slice(0, 2).map(function (p) { return "“" + p + "”"; }).join(" or ");
    return [
      ["Talk", voice.prefs.ptt === "hold"
        ? "Hold the mic while you speak; let go and the words stay in the box."
        : "Tap the mic and talk — it keeps listening until you stop it. Push to talk in ⚙ makes it hold to talk."],
      ["Your words", "They appear in the box as you speak. Fix them by hand any time."],
      ["Send", "Say " + voiceSaid("send") + " at the end to send — listening stays on."],
      ["Finish", voiceSaid("end") + " sends and stops listening. " + voiceSaid("clear") + " empties the box and starts over."],
      ["Stop", "Say " + stops + " to stop listening; the words stay in the box. " +
        voiceSaid("hush") + " cuts a spoken reply and the mic stays on."],
      ["Switch", "“switch to the login fix”, “session three” or “next session” moves you to another session. Two match? It asks which — say “the second one” or more of the name."],
      ["New session", "“Start a new session”: it asks which project and what it should do, then starts it. “What did it say?” reads a session's last reply."],
      ["Answer", "When a session asks you something a sheet opens: say “yes”, “no” or “option two”, or tap."],
      ["Wake word", "Turn on Listen for “" + voiceWakeName() + "” in ⚙, then say it on its own to start listening."],
      ["Spoken replies", "In ⚙: Off, Mine (replies to what you said by voice) or Everything (every session's finished turn)."],
    ];
  }
  function voiceTutFill() {
    voiceTutList.innerHTML = "";
    voiceTutLines().forEach(function (x) {
      var li = document.createElement("li"), b = document.createElement("b");
      b.textContent = x[0];
      li.appendChild(b);
      li.appendChild(document.createTextNode(x[1]));
      voiceTutList.appendChild(li);
    });
  }
  // then: what Got it does after closing (the first turn-on's listen).
  function voiceTutOpen(then) {
    voiceTut_.shown = true;
    voiceTut_.then = then || null;
    voiceTutFill();
    voiceTutEl.querySelector(".sheet-box").scrollTop = 0;
    openSheet(voiceTutEl);
  }
  // Voice just turned on: the card, the first time — true when it opened
  // (the caller's listen is Got it's). Never over the asking sheet (its mic
  // is listening for the answer).
  function voiceTutFirst(listenAfter) {
    if (voiceTutSeen() || voiceTut_.shown || (ask && ask.open)) return false;
    voiceTutOpen(listenAfter ? function () { if (voice.state === "idle") voiceListen("prompt", VOICE_TAP_MS, false, true); } : null);
    return true;
  }
  function voiceTutDone() {
    try { localStorage.setItem(VOICE_TUT_STORE, "1"); } catch (e) {}
    closeSheet(voiceTutEl);
    var then = voiceTut_.then;
    voiceTut_.then = null;
    if (then) { voicePrime(); then(); }
  }
  // GET /api/voice brought the words: everything on screen that names one
  // (`was`: the hint before them — a caption still saying it says the new).
  function voiceWordsShow(was) {
    var wake = voiceWakeName();
    document.querySelectorAll(".voice-wake-word").forEach(function (el) { el.textContent = wake; });
    if (!voiceTutEl.classList.contains("hidden")) voiceTutFill();
    if (was && voice.caption === was) voiceCaption(voiceDictHint());
  }

  // --- the voice sheet ------------------------------------------------------------------
  function voiceSheetOpen() {
    voiceOnToggle.checked = voice.state !== "off";
    voiceSheetSession.textContent = current ? nameOf(current) : "this session";
    voiceHandsEl.checked = !!voice.prefs.handsFree;
    voicePttEl.value = voice.prefs.ptt;
    voiceRepliesEl.value = voice.prefs.replies;
    voiceNodEl.checked = voice.prefs.confirm !== false;
    voiceSoundsEl.checked = voice.prefs.sounds !== false;
    voiceWakeEl.checked = !!voice.prefs.wake;
    voiceWakeNoteShow();
    voiceRateEl.value = String(voice.prefs.rate);
    voiceRateVal.textContent = voice.prefs.rate.toFixed(1) + "×";
    voiceFillVoices();
    voiceSheetCfg();
    voiceLoadCfg();
    voiceDiag();
    clearInterval(voice.diagTimer);
    voice.diagTimer = setInterval(voiceDiag, 1000);
    openSheet(voiceSheet);
  }
  function voiceSheetClose() {
    clearInterval(voice.diagTimer);
    voice.diagTimer = null;
    voiceLevelEl.classList.add("hidden");   // the meter is the sheet's only
    closeSheet(voiceSheet);
  }
  function voiceSheetCfg() {
    voiceApproveLine.textContent = "Approve dialogs by voice: " +
      (voice.cfg.approve_dialogs ? "on" : "off") + " (Settings → Your phone)";
  }
  // The voices this phone offers a web page (iOS: the compact built-in ones),
  // this language first.
  function voiceFillVoices() {
    var vs = (voice.tts.voices ? voice.tts.voices() : []).slice();
    var lang = (navigator.language || "en").toLowerCase();
    var primary = lang.split("-")[0];
    function rank(v) {
      var l = (v.lang || "").toLowerCase().replace("_", "-");
      return l === lang ? 0 : l.indexOf(primary) === 0 ? 1 : 2;
    }
    vs.sort(function (a, b) { return rank(a) - rank(b) || String(a.name).localeCompare(String(b.name)); });
    voiceVoiceEl.innerHTML = "";
    var def = document.createElement("option");
    def.value = "";
    def.textContent = "Default voice";
    voiceVoiceEl.appendChild(def);
    vs.forEach(function (v) {
      var o = document.createElement("option");
      o.value = v.name;
      o.textContent = v.name + " (" + v.lang + ")";
      voiceVoiceEl.appendChild(o);
    });
    voiceVoiceEl.value = voice.prefs.voiceName || "";
    if (voiceVoiceEl.value !== (voice.prefs.voiceName || "")) voiceVoiceEl.value = "";
  }
  if (window.speechSynthesis && window.speechSynthesis.addEventListener) {
    try {
      window.speechSynthesis.addEventListener("voiceschanged", function () {
        if (!voiceSheet.classList.contains("hidden")) voiceFillVoices();
      });
    } catch (e) {}
  }
  // Diagnostics: what THIS phone can do, stated plainly, so a silent failure
  // has a name (the owner's Phase-0 spike surface).
  function voiceDiag() {
    var vs = voice.tts.voices ? voice.tts.voices() : [];
    // The server's built-in recognizer / voice (Windows, macOS): an older
    // server sends no `system`, and then the line is left out.
    var sys = voice.cfg.system;
    var lines = [
      "Page: " + (window.isSecureContext === false ? "http — the microphone needs https (the Local URL cannot hear you)" : location.protocol.replace(":", "") + " (secure)"),
      "Recognition: " + (voice.stt.available()
        ? "available (" + (window.SpeechRecognition ? "SpeechRecognition" : "webkitSpeechRecognition") + ")" + (voiceNoSpeechService() ? " — but this browser has no speech service behind it" : "")
        : "NOT available" + (IOS ? " — iOS has it only in a Safari tab" : "")),
      "Speech: " + (voice.tts.available()
        ? "available, " + vs.length + " voice" + (vs.length === 1 ? "" : "s") + " loaded"
        : "NOT available"),
      "Mode: " + (STANDALONE ? "home-screen app (standalone)" : "browser tab") +
        (IOS ? ", iOS" : ANDROID ? ", Android" : ""),
      "Wake lock: " + (navigator.wakeLock ? (voice.wake ? "held" : "supported") : "not supported"),
      "Audio session: " + (navigator.audioSession ? String(navigator.audioSession.type) : "not supported"),
      "Events socket: " + voice.eventsState + (voice.eventsSeq ? " (seq " + voice.eventsSeq + ")" : ""),
      "Adapters: recognition " + voice.stt.name + ", voice " + voice.tts.name,
      "Backends: recognition " + voiceDiagBackend("stt") + ", voice " + voiceDiagBackend("tts"),
      sys && sys.platform ? "Built-in engine: " + sys.platform + (sys.detail ? " — " + sys.detail : "") : "",
      "Recorder: " + (voiceAdapters.serverStt.available()
        ? (voice.rec.cap === "worklet" || (!voice.rec.cap && window.AudioWorkletNode && voiceWorkletOn())
            ? "WAV 16 kHz (AudioWorklet, off the main thread)" : "WAV 16 kHz (ScriptProcessor)") +
          (voice.rec.mime ? "" : ", no clip yet") +
          (voice.rec.cap === "script" && voice.rec.capWhy ? " — the worklet: " + voice.rec.capWhy : "")
        : "not supported (no Web Audio or microphone)"),
      "Resampler: " + (voice.rec.resampler ||
        ((window.OfflineAudioContext || window.webkitOfflineAudioContext)
          ? "OfflineAudioContext (the browser's), no clip yet" : "low-pass decimator (no OfflineAudioContext)")),
      "Silence stop: " + VOICE_SILENCE_MS + " ms after speech (clip cap " + VOICE_CLIP_MAX_MS / 1000 + " s)",
      voice.rec.turn ? "End of turn: the server's verdict — last " + voice.rec.turn.reason + ", " + voice.rec.turn.hold + " ms of quiet" : "",
      voice.cfg.stt === "server" ? "Recognition stream: " + voiceDiagStream() : "",
      voice.cfg.stt === "server" ? "Microphone: " + (voiceAdapters.serverStt.warm()
        ? "warm (kept " + Math.round(voice.keepMs / 1000) + " s after the last phrase)" : "not held") : "",
      voice.rec.trace ? "Last start: " + voiceDiagTrace(voice.rec.trace) : "",
      "AudioContext: " + (voice.audioCtx ? String(voice.audioCtx.state)
        : (window.AudioContext || window.webkitAudioContext) ? "not created — the server adapters make it on a tap" : "not supported"),
      "Last transcribe: " + voiceDiagLast(voice.rec.last),
      voice.rec.ctl && voice.rec.ctl.sentMs !== undefined
        ? "Last control: " + voice.rec.ctl.word + " → sent " + (voice.rec.ctl.sentMs / 1000).toFixed(1) + " s" +
          (voice.rec.ctl.budget ? " (waited for /end up to " + (voice.rec.ctl.budget / 1000).toFixed(1) + " s" +
           (voice.rec.endMs ? "; /end takes ~" + (voice.rec.endMs / 1000).toFixed(1) + " s here" : "") + ")" : "") : "",
      "Last speak: " + voiceDiagLast(voice.rec.lastSpeak),
      "Primed: " + (voice.primed ? "yes" : "no — tap the mic once"),
      "Push to talk: " + (voice.prefs.ptt === "hold" ? "hold" : "tap"),
      "Replies: " + ({ off: "off", mine: "to what you said by voice", all: "everything" })[voice.prefs.replies],
      "Wake word: " + voiceDiagWake(),
      "Last prompt: " + (voice.lastPrompt
        ? (voice.lastPrompt.dictated ? "dictated" : "typed") + ", say " + (voice.lastPrompt.say ? "yes" : "no")
        : "none yet"),
      "Router: " + (voice.lastRoute || "not asked yet"),
      "Session numbers: " + (rowOrder.length
        ? rowOrder.map(function (t, i) { return (i + 1) + " " + nameOf(t); }).join(", ") +
          " — the Sessions sheet's order, held while it is open"
        : "none yet"),
      "State: " + voice.state + (voice.session ? " · " + nameOf(voice.session) : ""),
    ].filter(Boolean);
    if (voice.lastError) lines.push("Last error: " + voice.lastError);
    voiceDiagEl.textContent = lines.join("\n");
  }
  // "server (ready: openai)" / "server (not ready: openai: no API key)" / "phone"
  function voiceDiagBackend(kind) {
    var where = voice.cfg[kind], ready = voice.cfg.server_ready || {};
    if (where !== "server") return where;
    return ready[kind] ? "server (ready: " + (ready[kind + "_backend"] || "?") + ")"
                       : "server (not ready: " + (ready[kind + "_detail"] || ready.detail || "?") + ")";
  }
  // "words as you speak (last chunk 180 ms, 0.6 s of audio)" / "one clip per phrase"
  function voiceDiagStream() {
    var ready = voice.cfg.server_ready || {}, c = voice.rec.chunk;
    var last = !c ? "no chunk yet"
      : c.error ? "last chunk failed — " + c.error
      : "last chunk " + c.ms + " ms" + (c.audio ? ", " + c.audio.toFixed(1) + " s of audio" : "");
    var pass = voice.rec.passMs > 0 ? "~" + voicePassSeconds(voice.rec.passMs) + " s/pass, " : "";
    return ready.stt_stream ? "words as you speak (" + pass + last + ")" : "one clip per phrase" + (c ? " (" + last + ")" : "");
  }
  // A pass's time as the diagnostics say it: 0.4, or 0.04 under a tenth.
  function voicePassSeconds(ms) {
    var sec = ms / 1000;
    return sec < 0.1 ? sec.toFixed(2) : sec.toFixed(1);
  }
  // "mic 3 ms, stream open 41 ms, speech 420 ms, words 610 ms, typed 611 ms, settled 905 ms after the start"
  function voiceDiagTrace(t) {
    var names = { mic: "mic", open: "stream open", speech: "speech", words: "words", typed: "typed", settled: "settled", control: "control word" };
    var parts = ["mic", "open", "speech", "words", "typed", "settled", "control"].filter(function (k) { return k in t; })
      .map(function (k) { return names[k] + " " + t[k] + " ms"; });
    var wake = "wake" in t ? "wake " + (t.wake / 1000).toFixed(1) + " s (the word's end → listening)" : "";
    var sent = "sent" in t ? "; " + (t.sentWord || "over") + " → sent " + (t.sent / 1000).toFixed(1) + " s" : "";
    if (!parts.length) return (wake || "nothing yet") + sent;
    return (wake ? wake + "; " : "") + parts.join(", ") + " after the start" + sent;
  }
  // "standby, mic open (3 checks; last “Mindflock.” → wake, 240 ms)" / "off"
  function voiceDiagWake() {
    var W = voiceWake_, x = W.last;
    if (!voice.prefs.wake) return "off" + (W.note ? " — " + W.note : "");
    var now = voiceBtn.hasAttribute("data-standby") ? "standby, mic open" : W.needTap ? "waiting for a tap" : "paused";
    var last = !x ? "no check yet" : x.error ? "last check failed — " + x.error
      : "last “" + x.text + "” → " + (x.wake ? "wake" : "not the word") + ", " + x.ms + " ms" +
        (x.wake && W.wakeMs >= 0 ? ", wake " + (W.wakeMs / 1000).toFixed(1) + " s (the word's end → listening)" : "");
    return now + " (" + W.checks + " check" + (W.checks === 1 ? "" : "s") + ", " + W.wakes + " wake" + (W.wakes === 1 ? "" : "s") + "; " + last + ")";
  }
  function voiceDiagLast(x) {
    if (!x) return "none yet";
    if (x.error) return "failed — " + x.error;
    return x.ms + " ms via " + x.backend +
      (x.finalMs ? ", final " + (x.finalMs / 1000).toFixed(1) + " s" + (x.fixed ? " (corrected)" : "") : "") +
      (x.first ? ", first sound " + (x.first / 1000).toFixed(1) + " s" + (x.parts > 1 ? " (" + x.parts + " sentences)" : "") : "");
  }
  voiceGearBtn.addEventListener("click", voiceSheetOpen);
  document.getElementById("voice-tut-open").addEventListener("click", function () { voiceTutOpen(null); });
  document.getElementById("voice-tut-ok").addEventListener("click", voiceTutDone);
  voiceDoneBtn.addEventListener("click", voiceSheetClose);
  voiceOnToggle.addEventListener("change", function () {
    voicePrime();   // a tap on the checkbox is a gesture too
    if (voiceOnToggle.checked) {
      if (current) voiceTurnOn(current, false); else voiceOnToggle.checked = false;
    } else {
      if (voice.session) voiceSetFlag(voice.session, false);
      voiceOff();
    }
  });
  voiceHandsEl.addEventListener("change", function () {
    voice.prefs.handsFree = voiceHandsEl.checked;
    voicePersist();
  });
  voiceNodEl.addEventListener("change", function () {
    voice.prefs.confirm = voiceNodEl.checked;
    voicePersist();
  });
  voiceSoundsEl.addEventListener("change", function () {
    voicePrime();   // the context the chimes play through, made in this tap
    voice.prefs.sounds = voiceSoundsEl.checked;
    voicePersist();
  });
  voicePttEl.addEventListener("change", function () {
    voice.prefs.ptt = voicePttEl.value === "hold" ? "hold" : "toggle";
    voicePersist();
    if (voice.state === "idle") voiceSetState("idle", voiceTalkHint());
  });
  voiceRepliesEl.addEventListener("change", function () {
    var was = voice.prefs.replies;
    voice.prefs.replies = voiceRepliesPref(voiceRepliesEl.value);
    voicePersist();
    // Every prompt anywhere asks for a Say line while Everything is on.
    if ((was === "all") !== (voice.prefs.replies === "all")) voiceSayAllPost(voice.prefs.replies === "all");
    // Everything listens to every session, voice on or off.
    voiceEventsOpen();
  });
  // Listen for "MindFlock": this tap makes (or resumes) the AudioContext the
  // standby records through and the chime plays through.
  voiceWakeEl.addEventListener("change", function () {
    voice.prefs.wake = voiceWakeEl.checked;
    voicePrime();   // a tap on the checkbox is a gesture too: the context now
    voiceWake_.note = "";
    voiceWake_.needTap = false;
    voicePersist();
    if (!voice.prefs.wake) voiceError("");
    voiceWakeSync();
  });
  voiceRateEl.addEventListener("input", function () {
    voice.prefs.rate = Number(voiceRateEl.value) || 1;
    voiceRateVal.textContent = voice.prefs.rate.toFixed(1) + "×";
    voicePersist();
  });
  voiceVoiceEl.addEventListener("change", function () {
    voice.prefs.voiceName = voiceVoiceEl.value;
    voicePersist();
  });
  voiceLoadPrefs();
  voiceLoadCfg();   // before the first tap: voicePrime needs to know about the server
  voiceEventsOpen();   // Everything: every session's turns, voice on or off
  voiceBtn.dataset.state = "off";

  // =========================================================================
  // ASK — a session is asking you something
  // =========================================================================
  // The rows' `asking` — {kind: "dialog" | "question", text, ts, dialog_id,
  // parsed, source}, null when nothing is asked; from an older server, a
  // clarify activity — feed one sheet in the middle of the screen: whose ask
  // (the Sessions sheet's number and name), what kind (Permission /
  // Question / Plan approval), the question and its command, and the way
  // to answer it right there:
  //   a parsed dialog   → its options; a tap posts /answer {keys,
  //                       dialog_id, by: "user"} (409 dialog_changed →
  //                       the new prompt; dialog_answered → "Already
  //                       answered"), as the desktop's answer strip does
  //   a select question → Claude's AskUserQuestion, step by step in the
  //   (kind "select")     SAME sheet (askSel*): the step row like Claude's
  //                       tabs, single-select buttons (a tap posts the
  //                       digit and reads the next step), multi-select
  //                       checkboxes toggled here + Next (the digits whose
  //                       state differs from the server's `checked`, then
  //                       nav.next, in one /answer), Back (nav.prev), the
  //                       review's answers + Submit answers / Cancel, "Type
  //                       something" (digit, then {text, keys: ["Enter"]})
  //                       and "Chat about this" (digit, then /send). The
  //                       question over (204) is answered; a 409
  //                       dialog_changed is just the next step. The
  //                       review's Submit answers (primary) / Cancel and
  //                       a multi-select's Next / Submit (its `button`)
  //                       sit in the step's row, Back on the left
  //   an unparsed one   → "Open the session": only the terminal answers it
  //   a prose question  → a field + Send: POST /send {text, dialog_safe}
  //                       (409 in_dialog → the dialog it is showing now)
  // The mic answers the one shown: a dialog by the voice dialog mode
  // (words only, approve_dialogs respected), a question by dictating into
  // the field with the radio words (vbox); while it reads, the mic cuts
  // the reading and listens (barge-in). A hand on the sheet (askHandsOn)
  // stops what is being read about the ask shown and voice's listen for
  // its answer, and for ASK_HAND_QUIET_MS the step it moves to is not read
  // aloud. Later — the button, a tap
  // outside, Back, Esc — puts the one shown off: a question is dismissed
  // on the server (POST /asking/dismiss), a dialog snoozed here by its id.
  //
  // It never opens by itself (SPEC §6.6.1: nothing opens over your work;
  // the phone has push). It opens when tapped: the session's Answer, its
  // row, a Needs-you card, a notification or the push's link. A new ask
  // buzzes, notifies and shows on its row and the ‹ badge instead.
  // It stays with the session it opened for: once that ask is answered or
  // put off it closes (the same session asking again stays), and it never
  // goes on to another session's ask by itself. Several dialogs → "1 of N",
  // oldest first, to step through by hand (a prose question is in the
  // stepper only while it is the one shown). Voice reading a select
  // question shows it here too. A push's tap (/m?s=<title>&voice=1) opens it
  // for that session whatever the setting, with "Hear it and answer" (a page
  // cannot speak before a tap). The count of asking sessions is in the
  // tab's title; a new ask buzzes a visible phone and, hidden, raises a
  // notification when this browser allows one ("Notify me when a session
  // asks", in the Sessions sheet).
  var askEl = document.getElementById("asking-sheet");
  var askNumEl = document.getElementById("asking-num");
  var askNameEl = document.getElementById("asking-name");
  var askNavEl = document.getElementById("asking-nav");
  var askStepEl = document.getElementById("asking-step");
  var askPrevBtn = document.getElementById("asking-prev");
  var askNextBtn = document.getElementById("asking-next");
  var askKindEl = document.getElementById("asking-kind");
  var askQuestionEl = document.getElementById("asking-question");
  var askCommandEl = document.getElementById("asking-command");
  var askNoteEl = document.getElementById("asking-note");
  var askOptionsEl = document.getElementById("asking-options");
  var askStepsEl = document.getElementById("asking-steps");
  var askReviewEl = document.getElementById("asking-review");
  var askSelEl = document.getElementById("asking-sel");
  var askSelPrevBtn = document.getElementById("asking-sel-prev");
  var askSelNextBtn = document.getElementById("asking-sel-next");
  var askSelActsEl = document.getElementById("asking-sel-acts");
  var askReplyEl = document.getElementById("asking-reply");
  var askTextEl = document.getElementById("asking-text");
  var askVoiceEl = document.getElementById("asking-voice");
  var askHearBtn = document.getElementById("asking-hear");
  var askErrEl = document.getElementById("asking-error");
  var askNotifyInline = document.getElementById("asking-notify");
  var askMicBtn = document.getElementById("asking-mic");
  var askLaterBtn = document.getElementById("asking-later");
  var askOpenBtn = document.getElementById("asking-open");
  var askSendBtn = document.getElementById("asking-send");
  var askNotifyBtn = document.getElementById("ask-notify-btn");
  var askNotifyNote = document.getElementById("ask-notify-note");

  var ASK_HIDDEN_POLL_MS = 10000;        // the hidden page's poll while notifications are on
  var ASK_HINT_MS = 15000;               // an event's question waits this long for the rows to agree
  var ASK_NOTIFY_STORE = "cs_ask_notify"; // localStorage: "off" mutes this page's notifications
  var ASK_SW = "/mobile-sw.js";          // the service worker Android Chrome needs to show one
  var ASK_BUZZ = [70, 60, 70];           // a new ask on a visible phone (the listening cue is one 30 ms tick)
  var ASK_HAND_QUIET_MS = 3000;          // a step (or ask) the sheet moves to this soon after a tap is not read aloud
  var ask = {
    // The answer guard (guard:begin at the top): the dialog on the sheet and
    // since when, the ones answered here, and the clock a No's reason began on.
    shown: NOTHING_SHOWN, mine: {}, whyAt: 0, holdTimer: null,
    popup: true,         // notifications.ask_popup (GET /api/notify/ntfy)
    ntfyActive: false,   // ntfy pushes already reach a phone (said next to the notify button)
    all: [],             // every ask the rows (and events) show, in sheet order
    open: false,
    entry: null,         // the ask shown (a copy: it stays readable when the row lets go of it)
    why: "",             // the key of the ask just answered No, while its reason is being written
    origin: "",          // what opened it: auto | row | push | link | notification
    gone: false,         // the shown ask is not asking any more
    dialog: null,        // GET /dialog for the shown dialog: null = not read yet, false = nothing (204)
    dialogSeq: 0,
    // A select question's state here: the step it is for (id:step), the
    // multi-select boxes as ticked here, the free option being filled in
    // ("Type something" / "Chat about this"), the dialog ids it went
    // through (all answered when it is over), and whether voice made the
    // last move (then voice reads the next step).
    sel: { id: "", checked: {}, input: null, ids: {}, voice: false },
    busy: false,
    note: "",
    handAt: 0,           // the last tap / keystroke on the sheet (askHandsOn)
    hints: {},           // title → {text, ts, kind, at}: a session.question ahead of the rows
    later: {}, answered: {}, seen: {}, notified: {}, spoken: {},
    polls: 0,
    lastPollAt: 0,
    deepDone: !deepLink || !!flockRestore, // the ?s= link's sheet: opened (or given up on); not for a reload
    deepTries: 0,
    pollAsked: 0,        // when an event last fetched the rows (one per second at most)
    history: false, popping: false,
    notifyErr: "",
    notifications: [],   // Diagnostics / tests: what was raised
    baseTitle: document.title,
  };
  window.mfAsk = ask;
  ask.notifyOn = (function () { try { return localStorage.getItem(ASK_NOTIFY_STORE) !== "off"; } catch (e) { return true; } })();

  // --- what is asking --------------------------------------------------------
  function askHas(o, k) { return !!o && Object.prototype.hasOwnProperty.call(o, k); }
  function askOptKeys(opt) {
    return opt.keys && opt.keys.length ? opt.keys.map(String) : [String(opt.key)];
  }
  // A row's ask, or null. The server's `asking` is the truth once the row
  // carries the field (even null); a session.question event stands in for
  // it until the next poll; an older server's clarify is a dialog.
  function askEntryOf(inst) {
    // A verify checker (any hidden_by) is nowhere on screen: its agent asks
    // nobody (lib/ask.ts askingOf).
    if (inst.hidden_by) return null;
    var t = inst.title, a = inst.asking, h = ask.hints[t];
    if (a && (a.kind === "dialog" || a.kind === "question")) {
      var ts = Number(a.ts) || 0;
      // The ask's own number keys a dialog (the server counts them per
      // session): the same prompt asked again is a new entry, never hidden
      // as the one just answered. `pushed` is the prompt the row carried.
      var seq = typeof a.seq === "number" ? a.seq : null;
      return { title: t, kind: a.kind, text: String(a.text || ""), ts: ts, dialogId: String(a.dialog_id || ""),
               parsed: a.parsed !== false, source: String(a.source || ""), seq: seq,
               pushed: a.kind === "dialog" && a.dialog && a.dialog.parsed && a.dialog.kind !== "select" ? a.dialog : null,
               key: a.kind === "dialog" ? "d:" + t + ":" + (seq !== null ? "#" + seq : (a.dialog_id || ts)) : "q:" + t + ":" + ts };
    }
    if (h && (!askHas(inst, "asking") || h.at > ask.lastPollAt) && Date.now() - h.at < ASK_HINT_MS && inst.activity !== "working")
      return { title: t, kind: "question", text: h.text, ts: h.ts, dialogId: "", parsed: false, source: "",
               key: "q:" + t + ":" + h.ts };
    if (!askHas(inst, "asking") && inst.activity === "clarify") {
      var since = Number(inst.activity_since) || 0;
      return { title: t, kind: "dialog", text: "", ts: since, dialogId: "", parsed: false, source: "",
               key: "c:" + t + ":" + since };
    }
    return null;
  }
  function askOrder(a, b) {
    if (a.kind !== b.kind) return a.kind === "dialog" ? -1 : 1;
    return (a.ts - b.ts) || (rowOrder.indexOf(a.title) - rowOrder.indexOf(b.title));
  }
  // The sheet's list: the dialogs — a question in prose only while it is
  // the one shown (first, then) —, answered ones out, put-off ones out (except the one on
  // screen, so the counter does not jump under the thumb).
  function askList() {
    var list = ask.all.filter(function (e) {
      var shown = !!ask.entry && e.key === ask.entry.key;
      return !ask.answered[e.key] && (e.kind === "dialog" || shown) && (!ask.later[e.key] || shown);
    });
    // The prose question you opened leads: the dialogs come after it.
    list.sort(function (a, b) { return (a.kind === "question" ? 0 : 1) - (b.kind === "question" ? 0 : 1); });
    return list;
  }
  // The line an ask reads as: the question, else the dialog's command,
  // else what it is.
  function askLineText(e) {
    var d = ask.entry && ask.entry.key === e.key && ask.dialog ? ask.dialog : null;
    // A plan waiting for a go: what it wants, as its card says it.
    if (d && d.plan) return "Wants to start on this plan" + (d.plan.title ? ": " + String(d.plan.title) : "");
    var q = String((d && d.question) || e.text || "").trim();
    if (q) return q;
    return e.kind === "dialog" ? "It's waiting on a prompt." : "It asked you something.";
  }
  function askRowText(inst) {
    var a = inst && inst.asking;
    return a && (a.kind === "dialog" || a.kind === "question") && a.text ? String(a.text) : "";
  }
  // Typing into that session's compose box: its ask waits.
  function askTypingInto(title) {
    return document.activeElement === composeEl && title === current && !!composeEl.value.trim();
  }

  // --- the rows → asks -------------------------------------------------------
  function askOnPoll() {
    ask.polls++;
    ask.lastPollAt = Date.now();
    askRefresh();
  }
  function askRefresh() {
    var all = [], live = {};
    instances.forEach(function (inst) {
      var e = askEntryOf(inst);
      if (e) { all.push(e); live[e.key] = true; }
    });
    all.sort(askOrder);
    ask.all = all;
    [ask.later, ask.answered, ask.seen, ask.notified, ask.spoken].forEach(function (m) {
      for (var k in m) if (!live[k] && !(ask.entry && k === ask.entry.key)) delete m[k];
    });
    for (var t in ask.hints) if (Date.now() - ask.hints[t].at >= ASK_HINT_MS) delete ask.hints[t];
    askTitleCount(all.length);
    var first = ask.polls <= 1;   // the asks already there at load: shown, not announced
    all.forEach(function (e) {
      if (ask.answered[e.key] || ask.later[e.key] || ask.notified[e.key]) return;
      ask.notified[e.key] = true;
      // The sheet stepping through this session's select question: its
      // next step is not news.
      if (first || (ask.open && ask.entry && ask.entry.title === e.title && ask.entry.kind === e.kind)) return;
      askAnnounce(e);
      askMaybeSpeak(e);
    });
    if (ask.open) { askRelist(); return; }
    // The push's link: the person tapped it, so its sheet opens.
    if (!ask.deepDone) askDeepLink();
    // Nothing else opens it by itself (SPEC §6.6.1): the ask is the
    // session's Answer, its row and the ‹ badge, one tap away.
  }
  // The push's /m?s=<title>[&voice=1]: that session's sheet, whatever the
  // pop-up setting or a Later — the tap asked for it. A link that does not
  // resolve yet (the device prefix waits on /api/remote/hello) gets a few
  // polls; an ask answered meanwhile opens nothing.
  function askDeepLink() {
    // The push's No… link opens the stack's note sheet instead (flockPolled).
    if (deepNote && flock.v1 && window.MindFlockStack) { ask.deepDone = true; return; }
    var titles = instances.map(function (x) { return x.title; });
    var t = resolveDeepLink(deepLink, titles);
    if (!t) { if (++ask.deepTries > 3) ask.deepDone = true; return; }
    ask.deepDone = true;
    var e = ask.all.filter(function (x) { return x.title === t; })[0];
    if (e) askShow(e, voice.deepLink ? "push" : "link");
  }
  function askTitleCount(n) {
    var want = n ? "(" + n + ") " + ask.baseTitle : ask.baseTitle;
    if (document.title !== want) document.title = want;
  }
  // A new ask: a buzz on a visible phone (not while the mic listens — its
  // own tick says "listening"), a notification on a hidden one.
  function askAnnounce(e) {
    if (document.visibilityState !== "visible") { askNotify(e); return; }
    if (voiceIsListening() || !navigator.vibrate) return;
    try { navigator.vibrate(ASK_BUZZ); } catch (x) {}
  }

  // --- events (the voice socket, while voice is on) ----------------------------
  // session.question: a hint until the rows agree (they carry it on the
  // next poll, fetched now); clarify, or an idle / turn_ended with a
  // question: fetch the rows now rather than at the next 4 s tick.
  function askOnEvent(f) {
    if (!f || typeof f !== "object") return;
    var d = f.data || {};
    var title = String(f.session || d.title || f.title || "");
    if (!title) return;
    var ev = f.event, q = null;
    if (ev === "session.question") q = { text: d.text || f.text, ts: d.ts || f.ts, kind: d.kind || f.kind };
    else if ((ev === "session.activity_changed" && f.new === "idle") || ev === "session.turn_ended") {
      if (d.question) q = typeof d.question === "object" ? d.question : { text: d.question, ts: f.ts };
    } else if (ev === "session.activity_changed" && f.new === "working") {
      delete ask.hints[title];
      return;
    } else if (ev === "session.answered") {
      // Answered somewhere (this phone, the desktop, its terminal, an
      // agent): its ask is off the list now, and the rows are read at once
      // — never held back by a poll a moment ago (measured: 2.7 s).
      (ask.all || []).forEach(function (e) { if (e.title === title) ask.answered[e.key] = true; });
      if (window.MindFlockHome && window.MindFlockHome.answered) window.MindFlockHome.answered(title);
      // The Needs you stack too (F3: the server's list lags the answer).
      if (window.MindFlockStack && window.MindFlockStack.answered) window.MindFlockStack.answered(title);
      askRefresh();
      ask.pollAsked = Date.now();
      poll();
      return;
    } else if (!(ev === "session.activity_changed" && f.new === "clarify")) {
      return;
    }
    if (q && q.text && (q.kind || "question") === "question")
      ask.hints[title] = { text: String(q.text), ts: Number(q.ts) || Number(f.ts) || 0, at: Date.now() };
    askRefresh();
    if (Date.now() - ask.pollAsked > 1000) { ask.pollAsked = Date.now(); poll(); }
  }

  // --- the sheet ------------------------------------------------------------------
  function askShow(e, origin) {
    var wasOpen = ask.open;
    ask.shown = NOTHING_SHOWN;   // opened or moved by hand: what comes up is new, not "changed"
    ask.open = true;
    ask.origin = origin;
    askSetEntry(e);
    askRelist();
    if (!wasOpen) {
      openSheet(askEl);
      askHistoryPush();
      askEl.querySelector(".sheet-box").scrollTop = 0;
    }
    askMaybeSpeak(ask.entry);
  }
  // Show this ask (fresh state for it): its dialog is read, the field kept
  // only for the same session's question.
  function askSetEntry(e) {
    var prev = ask.entry;
    if (prev && prev.key === e.key) return;
    askVoiceRelease();
    // Voice listening for the dialog stepped away from: not its answer now.
    if (prev && voice.session === prev.title && voice.state === "dialog") voiceIdle(nameOf(prev.title) + " needs you");
    ask.entry = { title: e.title, kind: e.kind, text: e.text, ts: e.ts, dialogId: e.dialogId,
                  parsed: e.parsed, source: e.source, key: e.key, seq: e.seq, pushed: e.pushed || null };
    ask.gone = false;
    ask.why = "";
    ask.dialog = null;
    ask.sel = { id: "", checked: {}, input: null, ids: {}, voice: false };
    ask.busy = false;
    ask.note = "";
    askErr("");
    if (!prev || prev.title !== e.title) askTextEl.value = "";
    if (e.kind === "dialog") askFetchDialog();
  }
  // The list moved under the open sheet (a poll, an answer): the ask shown
  // stays if it can; gone, the next one; none left, the sheet closes — unless
  // words are waiting in the field (they still go, as a prompt).
  function askRelist() {
    if (!ask.open) return;
    var list = askList();
    list.forEach(function (x) { ask.seen[x.key] = true; });
    var e = ask.entry;
    var at = e ? askIndex(list, e.key) : -1;
    if (e && at < 0) {
      // The same session still asking the same kind (a dialog's id arrived)
      // is the same ask.
      var same = list.filter(function (x) { return x.title === e.title && x.kind === e.kind; })[0];
      if (same && !ask.answered[e.key]) { ask.entry.key = same.key; ask.entry.dialogId = same.dialogId; at = askIndex(list, same.key); }
    }
    // A select question the rows have let go of (they lag a step, or it
    // was answered elsewhere): the screen says which.
    if (e && at < 0 && askIsSelect(ask.dialog) && !ask.answered[e.key]) {
      if (!ask.busy) askSelRefetch("");
      return;
    }
    if (e && at < 0 && !ask.answered[e.key] && e.kind === "question" && askTextEl.value.trim()) {
      ask.gone = true;
      askRender();
      return;
    }
    // Answered No a moment ago and saying why: the sheet stays on it.
    if (e && ask.why === e.key) { askRender(); return; }
    if (e && at < 0) {
      // Gone: the same session's next ask, never another session's.
      var next = askSameSession(list, e);
      if (!next) { askClose(); return; }
      askSetEntry(next);
      askMaybeSpeak(ask.entry);
    } else if (!e) {
      if (!list.length) { askClose(); return; }
      askSetEntry(list[0]);
    } else {
      ask.entry.text = list[at].text || ask.entry.text;
    }
    askRender();
  }
  function askIndex(list, key) {
    for (var i = 0; i < list.length; i++) if (list[i].key === key) return i;
    return -1;
  }
  function askStep(delta) {
    var list = askList();
    if (!ask.entry || list.length < 2) return;
    var at = askIndex(list, ask.entry.key);
    var next = list[(Math.max(0, at) + delta + list.length) % list.length];
    askSetEntry(next);
    askRender();
  }
  function askClose() {
    askVoiceRelease();
    ask.open = false;
    ask.why = "";
    ask.entry = null;
    ask.dialog = null;
    ask.busy = false;
    closeSheet(askEl);
    askHistoryPop();
    // Opened from Home's card (Answer here): back to Home.
    if (window.MindFlockThread && window.MindFlockThread.back) window.MindFlockThread.back();
  }
  // Answered (or sent): out of the list, the next ask if there is one.
  function askDone(e, msg) {
    ask.answered[e.key] = true;
    if (typeof flock !== "undefined" && flock.on) flockCleared(e.title);
    if (msg) flashStatus(nameOf(e.title) + ": " + msg);
    if (!ask.open || !ask.entry || ask.entry.key !== e.key) return;
    askAdvance();
  }
  function askAdvance() {
    var e = ask.entry;
    var next = e ? askSameSession(askList().filter(function (x) { return x.key !== e.key; }), e) : null;
    if (!next) { askClose(); return; }
    askSetEntry(next);
    askRender();
    askMaybeSpeak(ask.entry);
  }
  // The sheet stays with the session it shows (SPEC §6.6.1): after an
  // answer or a Later, that session's next ask, else nothing (it closes).
  function askSameSession(list, e) {
    return list.filter(function (x) { return x.title === e.title; })[0] || null;
  }
  // The decision card's words for a permission prompt, as the desktop says
  // them (frontend lib/cardFace CARD_WORDS.permission; the same browser
  // setting, `mf-card-words`). [Yes, No] per set; Friendly is the default.
  var ASK_PAIR_WORDS = {
    plain: ["Allow once", "Don't allow\u2026"],
    friendly: ["Sure, just this once", "No thanks\u2026"],
    casual: ["Sure, once", "Nah\u2026"]
  };
  // A prompt with a plain Yes and a plain No: those two, and the rest. A
  // plan (core/plan_card.py's reading, on d.plan): Yes is its careful start
  // (ask before each edit, else a plain start, never a standing one) and No
  // is Keep planning; a plan with no careful start keeps its own rows.
  function askYesNoPair(d) {
    var opts = (d && d.options) || [], yes = null, no = null;
    var plan = d && d.plan && Array.isArray(d.plan.choices) ? d.plan.choices : null;
    if (plan) {
      var first = null, keep = null;
      ["manual", "start"].forEach(function (role) {
        if (first) return;
        var same = plan.filter(function (c) { return c.role === role; });
        first = same.filter(function (c) { return !c.fresh; })[0] || same[0] || null;
      });
      plan.forEach(function (c) { if (!keep && c.role === "keep") keep = c; });
      opts.forEach(function (o) {
        if (first && !yes && String(o.key) === String(first.key)) yes = o;
        if (keep && !no && String(o.key) === String(keep.key)) no = o;
      });
      if (!yes || !no) return null;
      return { yes: yes, no: no, rest: opts.filter(function (o) { return o !== yes && o !== no; }), plan: first };
    }
    opts.forEach(function (o) {
      if (!yes && o.kind === "yes") yes = o;
      if (!no && o.kind === "no") no = o;
    });
    if (!yes || !no) return null;
    return { yes: yes, no: no, rest: opts.filter(function (o) { return o !== yes && o !== no; }) };
  }
  // "Answers “3. Yes, manually approve edits”" (core/prompt_truth.py).
  function askQuote(o) {
    var label = String((o && o.label) || "").replace(/\s+/g, " ").trim();
    return "Answers \u201c" + (/^\d+$/.test(String(o && o.key)) ? o.key + ". " + label : label) + "\u201d";
  }
  // A No that ends the agent ("No, exit", "Quit"): it takes no reason.
  function askNoQuits(o) { return /\b(exit|quit|close|leave)\b/i.test(String((o && o.label) || "")); }
  var ASK_PLAN_YES = {
    manual: ["Start, and ask before each edit", "It starts on this plan and asks you before it changes each file"],
    start: ["Start on this plan", "It starts on this plan"],
  };
  function askPairWords(d, pair) {
    pair = pair || askYesNoPair(d);
    if (pair && pair.plan) {
      // A plan: the plan card's words (core/plan_card.py), its note after.
      var py = ASK_PLAN_YES[pair.plan.role] || ASK_PLAN_YES.start;
      return { yes: py[0], no: "Keep planning\u2026", quits: false,
               yesDoes: py[1] + ". " + askQuote(pair.yes),
               noDoes: "Asks what should change first. Nothing is sent yet" };
    }
    if (pair && /\btrust\b/i.test(String(d.question || "") + " " + String(pair.yes.label || ""))) {
      // A folder-trust gate: its Yes lasts; a No that quits says so.
      var quits = askNoQuits(pair.no);
      return { yes: "Trust this folder", quits: quits,
               yesDoes: "It works in this folder and won't ask about it again. " + askQuote(pair.yes),
               no: quits ? "Quit" : "Don't trust it\u2026",
               noDoes: quits ? "The agent quits. The session and its work stay. " + askQuote(pair.no) : "Asks why first. Nothing is sent yet" };
    }
    var set = "friendly";
    try { set = localStorage.getItem("mf-card-words") || "friendly"; } catch (x) {}
    var w = ASK_PAIR_WORDS[set] || ASK_PAIR_WORDS.friendly;
    return { yes: w[0], no: w[1], quits: false,
             yesDoes: d && d.command ? "Runs this one command" : "Answers Yes, this once",
             noDoes: "Asks why first. Nothing is sent yet" };
  }

  function askErr(msg) {
    askErrEl.textContent = msg || "";
    askErrEl.classList.toggle("hidden", !msg);
  }

  // GET /dialog for the dialog shown: its options (or 204: nothing any
  // more; or, from the newer server, a question in prose after all).
  function askFetchDialog(note) {
    var e = ask.entry;
    if (!e) return;
    var seq = ++ask.dialogSeq;
    // The prompt the row carried (the push) is shown at once, buttons and
    // all; the read below confirms it.
    ask.dialog = !note && e.pushed && String(e.pushed.id || "") === e.dialogId ? e.pushed : null;
    if (ask.dialog) { askSelSync(); askRender(); }
    if (note) ask.note = note;
    fetch("/api/instances/" + encodeURIComponent(e.title) + "/dialog?quiet=1")
      .then(function (r) { if (r.status === 204) voiceDialogNote(e.title, ""); return r.status === 204 ? false : r.ok ? r.json() : false; })   // 204: nothing on screen
      .catch(function () { return "unreachable"; })
      .then(function (d) {
        if (seq !== ask.dialogSeq || !ask.entry || ask.entry.key !== e.key) return;
        // No answer at all is not "it stopped asking": the prompt may well
        // still wait. Say what is true.
        if (d === "unreachable") {
          ask.dialog = null;
          ask.note = "Can't reach MindFlock. Try again when you're back online.";
          askSelSync();
          askRender();
          return;
        }
        if (d && d.kind === "question") {
          ask.entry.kind = "question";
          ask.entry.text = String(d.question || ask.entry.text || "");
          ask.dialog = null;
        } else {
          ask.dialog = d && typeof d === "object" ? d : false;
        }
        askSelSync();
        askRender();
      });
    askRender();
  }

  // What kind of ask, in a word: a dialog with yes/no options or a command
  // is a Permission, a heading about a plan is Plan approval, the rest are
  // Questions.
  function askKindWord(e, d) {
    if (e.kind !== "dialog" || askIsSelect(d)) return "Question";
    if (!d) return "Permission";   // not read yet (or no server): the word Home's card uses
    if (d && /\bplan\b/i.test(String(d.heading || ""))) return "Plan approval";
    var opts = (d && d.options) || [];
    if ((d && d.command) || opts.some(function (o) { return o.kind === "yes" || o.kind === "no" || o.kind === "always"; }))
      return "Permission";
    return "Question";
  }
  function askRender() {
    var e = ask.entry;
    if (!e) return;
    var d = e.kind === "dialog" ? ask.dialog : null;
    if (d && d.id) voiceDialogNote(e.title, String(d.id));   // on the sheet: seen
    ask.shown = nextShowing(ask.shown, d ? guardDialogFace(e.title, d) : null, { acted: function (k) { return !!ask.mine[k]; } });
    askHold();
    var list = askList();
    var at = askIndex(list, e.key);
    var n = rowOrder.indexOf(e.title);
    askNumEl.textContent = n >= 0 ? String(n + 1) : "";
    // The Sessions number is for voice ("session two"): in the Flock it shows
    // only while voice is on, so two numbers (③ and "1 of 3") never sit
    // side by side for a hand that taps.
    if (flock.on) askNumEl.classList.toggle("hidden", ask.all.length < 2 || voice.state === "off");
    askNameEl.textContent = nameOf(e.title);
    askNavEl.classList.toggle("hidden", list.length < 2 && !(ask.gone && list.length));
    askStepEl.textContent = (at >= 0 ? at + 1 : "–") + " of " + list.length;
    askKindEl.textContent = askKindWord(e, d);
    var src = String((d && d.source) || e.source || "");
    if (src) {
      var s = document.createElement("span");
      s.className = "asking-source";
      s.textContent = " · from " + src;
      askKindEl.appendChild(s);
    }
    var why = ask.why === e.key;
    var reading = e.kind === "dialog" && ask.dialog === null;
    var planWhy = why && d && d.plan;
    askQuestionEl.textContent = planWhy ? "What should change? Nothing is sent yet. Send keeps it planning: " + nameOf(e.title) + " plans again with your note."
      : why ? "Why not? Nothing is sent yet. Send answers No with your reason: " + nameOf(e.title) + " reads it and carries on without this."
      : reading && !e.text ? "Reading the prompt…" : askLineText(e);
    if (why) { askKindEl.textContent = planWhy ? "Plan approval" : "Permission"; askNavEl.classList.add("hidden"); }
    askCommandEl.textContent = d && d.command ? String(d.command) : "";
    askCommandEl.classList.toggle("hidden", !(d && d.command));
    // The way to answer.
    askOptionsEl.innerHTML = "";
    var parsed = !!(d && d.parsed && (d.options || []).length);
    var nothing = e.kind === "dialog" && ask.dialog === false;
    var note = ask.note;
    if (why) note = "";
    else if (ask.gone) note = "It isn't asking any more — Send still sends this to it.";
    else if (nothing && !note) note = "It isn't waiting on that prompt any more.";
    else if (d && !parsed) note = note || "This prompt needs the terminal — open the session to answer it.";
    var sel = !why && parsed && askIsSelect(d);
    askStepsEl.classList.toggle("hidden", !sel);
    askReviewEl.classList.toggle("hidden", !sel);
    askSelEl.classList.toggle("hidden", !sel);
    if (sel) {
      askRenderSelect(d);
    } else if (parsed && !why) {
      var row = function (opt, i) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "asking-opt";
        b.dataset.kind = opt.kind || "other";
        b.disabled = ask.busy;
        var k = document.createElement("span");
        k.className = "asking-opt-key";
        k.textContent = String(opt.key || i + 1);
        var l = document.createElement("span");
        l.className = "asking-opt-label";
        l.textContent = String(opt.label || opt.key || "").replace(/\s*\(esc\)\s*$/i, "");
        b.appendChild(k);
        b.appendChild(l);
        b.addEventListener("click", function () { askHandsOn(); askAnswer(opt); });
        return b;
      };
      var pair = askYesNoPair(d);
      if (pair) {
        // The one card shape: exactly two buttons — No at the left (an
        // outline, with the pencil: you say why next), Yes at the right and
        // the only filled one — each with what it does under it. Every
        // other answer the prompt offers is under "More answers".
        var w = askPairWords(d, pair);
        var two = document.createElement("div");
        two.className = "asking-two";
        [[pair.no, "no", w.quits ? w.no : "\u270e " + w.no, w.noDoes], [pair.yes, "yes", w.yes, w.yesDoes]].forEach(function (x) {
          var b = document.createElement("button");
          b.type = "button";
          b.className = "asking-opt asking-" + x[1];
          b.dataset.kind = x[1];
          b.disabled = ask.busy;
          var body = document.createElement("span");
          body.className = "asking-opt-body";
          var l = document.createElement("span");
          l.className = "asking-opt-label";
          l.textContent = x[2];
          var e2 = document.createElement("span");
          e2.className = "asking-opt-desc";
          e2.textContent = x[3];
          body.appendChild(l);
          body.appendChild(e2);
          b.appendChild(body);
          b.addEventListener("click", function () {
            askHandsOn();
            // A No that quits the agent is answered at once: no reason box
            // (nobody would read it).
            if (x[1] === "no" && !w.quits) askWhyStart(x[0]); else askAnswer(x[0]);
          });
          two.appendChild(b);
        });
        askOptionsEl.appendChild(two);
        if (pair.rest.length) {
          var more = document.createElement("details");
          more.className = "asking-more";
          var sum = document.createElement("summary");
          sum.textContent = "More answers";
          more.appendChild(sum);
          pair.rest.forEach(function (opt, i) { more.appendChild(row(opt, i)); });
          askOptionsEl.appendChild(more);
        }
      } else {
        d.options.forEach(function (opt, i) { askOptionsEl.appendChild(row(opt, i)); });
      }
    }
    askNoteEl.textContent = note || "";
    askNoteEl.classList.toggle("hidden", !note);
    var free = sel && ask.sel.input;
    var prose = e.kind === "question" || !!free || why;
    askReplyEl.classList.toggle("hidden", !prose);
    askTextEl.placeholder = why ? "Say why" : free ? (free.kind === "chat" ? "What to tell it" : "Your answer") : "Your answer";
    askSendBtn.disabled = ask.busy;
    askOpenBtn.classList.toggle("primary", !why && (!!(d && !parsed) || nothing));
    askLaterBtn.textContent = why ? (d && d.plan ? "Keep planning without a note" : "Send No without a reason") : nothing || (ask.gone && !askTextEl.value.trim()) ? "Close" : "Later";
    askMicBtn.classList.toggle("hidden", !(parsed || prose));
    // A push's sheet: the page has not been tapped yet, so it cannot speak —
    // one big button hears it and listens for the answer.
    var hear = ask.origin === "push" && voice.state === "off" && (parsed || prose);
    askHearBtn.textContent = "🔊 Hear it and answer by voice";
    askHearBtn.classList.toggle("hidden", !hear);
    askNotifyInline.classList.toggle("hidden", !(askNotifySupported() && Notification.permission === "default"));
    askVoiceMirror();
  }
  askPrevBtn.addEventListener("click", function () { askHandsOn(); askStep(-1); });
  askNextBtn.addEventListener("click", function () { askHandsOn(); askStep(1); });

  // --- Claude's select questions ---------------------------------------------------
  // GET /dialog's kind "select" (AskUserQuestion): {id, heading, question,
  // multi, steps: [{label, done, submit?}], step, options: [{key, label,
  // desc, kind: other | text | chat | yes | no, checked, keys}], review?:
  // [{question, answer}], nav: {next, prev, submit}}. Answered a step at a
  // time in this sheet; it never closes mid-way.
  function askIsSelect(d) {
    return !!d && typeof d === "object" && d.kind === "select" && !!d.parsed && !!(d.options || []).length;
  }
  function askSelReview(d) {
    var st = (d && d.steps || [])[Number(d && d.step) || 0];
    return !!(st && st.submit);
  }
  // The local state follows the step shown: a new step starts from the
  // server's boxes; the same one (a toggle keeps the id) keeps the taps.
  function askSelSync() {
    var d = ask.dialog;
    if (!askIsSelect(d)) return;
    ask.sel.ids[String(d.id)] = true;
    var id = String(d.id) + ":" + (Number(d.step) || 0);
    if (ask.sel.id === id) return;
    if (ask.sel.input) askTextEl.value = "";
    ask.sel.id = id;
    ask.sel.checked = {};
    ask.sel.input = null;
    (d.options || []).forEach(function (o) { if (o.checked === true) ask.sel.checked[o.key] = true; });
  }
  function askSelFree(opt) { return opt.kind === "text" || opt.kind === "chat"; }
  function askRenderSelect(d) {
    var steps = d.steps || [], at = Number(d.step) || 0, review = askSelReview(d);
    var multi = !!d.multi && !review;
    askStepsEl.innerHTML = "";
    steps.forEach(function (st, i) {
      var t = document.createElement("span");
      t.className = "asking-step-tab" + (st.done ? " done" : "") + (i === at ? " active" : "");
      t.textContent = String(st.label || (st.submit ? "Submit" : "Question " + (i + 1)));
      if (i === at) t.setAttribute("aria-current", "step");
      askStepsEl.appendChild(t);
    });
    askStepsEl.classList.toggle("hidden", steps.length < 2);
    askReviewEl.innerHTML = "";
    (review ? d.review || [] : []).forEach(function (r) {
      var dt = document.createElement("dt");
      dt.textContent = String(r.question || "");
      var dd = document.createElement("dd");
      dd.textContent = String(r.answer || "—");
      askReviewEl.appendChild(dt);
      askReviewEl.appendChild(dd);
    });
    askReviewEl.classList.toggle("hidden", !askReviewEl.firstChild);
    // The review: its answers, then ONE primary Submit answers with a
    // plain Cancel beside it in the step's row — buttons, not numbered rows.
    askSelActsEl.innerHTML = "";
    if (review) askSelActs(d.options).forEach(function (b) { askSelActsEl.appendChild(b); });
    askSelActsEl.classList.toggle("hidden", !review);
    (review ? [] : d.options).forEach(function (opt, i) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "asking-opt";
      b.dataset.kind = opt.kind || "other";
      b.dataset.key = String(opt.key);
      b.disabled = ask.busy;
      var box = multi && !askSelFree(opt);
      if (box) {
        b.setAttribute("role", "checkbox");
        b.setAttribute("aria-checked", ask.sel.checked[opt.key] ? "true" : "false");
        var c = document.createElement("span");
        c.className = "asking-opt-box";
        c.textContent = ask.sel.checked[opt.key] ? "✓" : "";
        b.appendChild(c);
      } else if (askSelFree(opt)) {
        b.setAttribute("aria-pressed", ask.sel.input && ask.sel.input.key === opt.key ? "true" : "false");
      }
      var k = document.createElement("span");
      k.className = "asking-opt-key";
      k.textContent = String(opt.key || i + 1);
      var body = document.createElement("span");
      body.className = "asking-opt-body";
      var l = document.createElement("span");
      l.className = "asking-opt-label";
      l.textContent = String(opt.label || opt.key || "");
      body.appendChild(l);
      if (opt.desc) {
        var ds = document.createElement("span");
        ds.className = "asking-opt-desc";
        ds.textContent = String(opt.desc);
        body.appendChild(ds);
      }
      b.appendChild(k);
      b.appendChild(body);
      b.addEventListener("click", function () { askHandsOn(); askSelTap(opt); });
      askOptionsEl.appendChild(b);
    });
    var nav = d.nav || {};
    askSelPrevBtn.classList.toggle("hidden", !(at > 0 && (nav.prev || []).length));
    askSelNextBtn.classList.toggle("hidden", !multi);
    // The multi-select's own row says what it does: "Next" or "Submit".
    askSelNextBtn.textContent = String(d.button || "Next") + " ›";
    // Beside Cancel + Submit answers, Back is just its arrow (a narrow phone fits all three).
    askSelPrevBtn.textContent = review ? "‹" : "‹ Back";
    askSelPrevBtn.setAttribute("aria-label", "Back");
    askSelPrevBtn.disabled = askSelNextBtn.disabled = ask.busy;
    askSelEl.classList.toggle("hidden", askSelPrevBtn.classList.contains("hidden") && askSelNextBtn.classList.contains("hidden") && !review);
  }
  // The review's options as the row's buttons: the yes one (Submit
  // answers; else the first) primary and last, on the right.
  function askSelActs(options) {
    var primary = options.filter(function (o) { return o.kind === "yes"; })[0] || options[0];
    return options.filter(function (o) { return o !== primary; }).concat(primary ? [primary] : []).map(function (opt) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "asking-act" + (opt === primary ? " asking-act-primary" : "");
      b.dataset.kind = opt.kind || "other";
      b.dataset.key = String(opt.key);
      b.disabled = ask.busy;
      b.textContent = stripMarkdown(String(opt.label || opt.key || ""));
      b.addEventListener("click", function () { askHandsOn(); askSelTap(opt); });
      return b;
    });
  }
  // A tap: a free option opens the field (its words go with it); a
  // multi-select box toggles HERE (Next sends them); anything else — a
  // single-select pick, the review's Submit answers / Cancel — is posted.
  function askSelTap(opt) {
    var d = ask.dialog;
    if (!askIsSelect(d) || ask.busy) return;
    if (askSelFree(opt)) {
      ask.sel.input = opt;
      askRender();
      try { askTextEl.focus(); } catch (e) {}
      return;
    }
    if (d.multi && !askSelReview(d)) {
      ask.sel.checked[opt.key] = !ask.sel.checked[opt.key];
      askRender();
      return;
    }
    ask.sel.input = null;
    askSelPost(askOptKeys(opt));
  }
  // Next: the boxes ticked here that differ from the server's, then
  // nav.next — one /answer, so the toggles and the move land together.
  // toReview: nav.next as many times as it takes to reach the review tab
  // ("submit" said before it).
  function askSelNext(toReview) {
    var d = ask.dialog;
    if (!askIsSelect(d)) return;
    var keys = [];
    if (d.multi && !askSelReview(d)) {
      d.options.forEach(function (o) {
        if ((o.checked === true || o.checked === false) && !!ask.sel.checked[o.key] !== o.checked) keys = keys.concat(askOptKeys(o));
      });
    }
    var nav = d.nav || {}, next = (nav.next || []).length ? nav.next.map(String) : ["Right"];
    var steps = d.steps || [], at = Number(d.step) || 0, n = 1;
    if (toReview) for (var i = at + 1; i < steps.length; i++) if (steps[i].submit) { n = Math.max(1, i - at); break; }
    for (var j = 0; j < n; j++) keys = keys.concat(next);
    askSelPost(keys);
  }
  function askSelPrev() {
    var d = ask.dialog;
    if (!askIsSelect(d)) return;
    var nav = d.nav || {};
    askSelPost((nav.prev || []).length ? nav.prev.map(String) : ["Left"]);
  }
  askSelPrevBtn.addEventListener("click", function () { askHandsOn(); askSelPrev(); });
  askSelNextBtn.addEventListener("click", function () { askHandsOn(); askSelNext(); });
  // POST /answer → {r, j}; the network failing reads as status 0.
  function askPostAnswer(title, body) {
    // The ask's own number rides with its id, so a tap meant for one prompt
    // never lands in the same-looking one asked after it. keepalive: the
    // answer outlives the page being closed or put in the background.
    var d = ask.dialog;
    if (d && typeof d === "object" && body && body.dialog_id === String(d.id) && typeof d.seq === "number") body.seq = d.seq;
    return fetch("/api/instances/" + encodeURIComponent(title) + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      keepalive: true,
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j || {} }; });
    }).catch(function (err) {
      return { r: { ok: false, status: 0 }, j: { error: errText(err, String(err)) } };
    });
  }
  // One move in a select question, pinned to the step shown; then the step
  // after it is read into the same sheet. A 409 dialog_changed (or a
  // dialog_answered: a second move inside the server's hold) is the flow
  // moving on, not an error.
  function askSelPost(keys, text) {
    var e = ask.entry, d = ask.dialog;
    if (!e || !askIsSelect(d) || ask.busy) return;
    // Typed words and voice (which keeps its own clock) are past the guard.
    if (!ask.sel.voice && !text && askGuardRefuses()) return;
    askMarkMine();
    ask.busy = true;
    askErr("");
    if (!ask.sel.voice) askSelVoiceStop(e.title);
    askRender();
    var body = { keys: keys, dialog_id: String(d.id), by: "user" };
    if (text) body.text = String(text);
    askPostAnswer(e.title, body).then(function (x) {
      if (ask.entry !== e) return;
      var moved = x.r.status === 409 && (x.j.dialog_changed || x.j.dialog_answered);
      if (x.r.ok || moved) voiceDialogAnswered(e.title, d.id);   // the next step (even the same id) is a new sighting
      if (x.r.ok || moved) { askSelRefetch(x.r.ok ? String(d.id) : ""); return; }
      ask.busy = false;
      askErr(failLine("Couldn't answer", x.j.error || "HTTP " + x.r.status));
      askRender();
      askSelVoiceFailed(e);
    });
  }
  // After a move: read the dialog again. The same id a moment later is the
  // screen not redrawn yet (a few more tries); nothing (204) is the
  // question over — answered; a select is the next step, here; anything
  // else is shown as it is.
  function askSelRefetch(was, tries) {
    var e = ask.entry;
    if (!e) return;
    var seq = ++ask.dialogSeq;
    ask.busy = true;
    fetch("/api/instances/" + encodeURIComponent(e.title) + "/dialog?quiet=1")
      .then(function (r) { return r.status === 204 ? false : r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (d) {
        if (seq !== ask.dialogSeq || ask.entry !== e) return;
        tries = tries || 0;
        if (((d && was && String(d.id) === was) || d === null) && tries < 4) {
          setTimeout(function () { if (seq === ask.dialogSeq && ask.entry === e) askSelRefetch(was, tries + 1); }, 350);
          return;
        }
        ask.busy = false;
        ask.note = "";
        if (d === null) {
          askErr("Couldn't read the next step — try again, or open the session.");
          askRender();
          askSelVoiceFailed(e);
          return;
        }
        if (!d || typeof d !== "object") { voiceDialogNote(e.title, ""); askSelDone(e, "answered"); return; }   // 204: nothing on screen
        if (d.kind === "question") {
          ask.entry.kind = "question";
          ask.entry.text = String(d.question || ask.entry.text || "");
          ask.dialog = null;
          askRender();
          return;
        }
        ask.dialog = d;
        askSelSync();
        askRender();
        // A step reached by hand is on the screen: the poll never reads it later.
        if (!askMayNarrate() && voice.session === e.title) voice.dialogKey = String(d.id);
        if (askIsSelect(d)) askSelVoiceNext(e, d);
      });
    askRender();
  }
  // The select question is over: every step it showed is answered (the
  // rows may still carry one for a poll or two), and the sheet moves on.
  function askSelDone(e, msg) {
    for (var id in ask.sel.ids) ask.answered["d:" + e.title + ":" + id] = true;
    var byVoice = ask.sel.voice;
    askSelVoiceNext(e, null);
    if (!byVoice) askVoiceAnsweredHere(e.title);
    askDone(e, msg);
  }
  // "Type something": its keys, then the words + Enter, both pinned to the
  // step (its id holds while the row is typed into). "Chat about this":
  // its keys, then the words
  // as a prompt (/send, dialog-safe — a dialog still up a moment after the
  // digit is waited out).
  function askSelSendText() {
    var e = ask.entry, d = ask.dialog, opt = ask.sel.input;
    var text = askTextEl.value.trim();
    if (!e || !askIsSelect(d) || !opt || ask.busy) return;
    if (!text) { askTextEl.focus(); return; }
    ask.busy = true;
    askErr("");
    if (!ask.sel.voice) askSelVoiceStop(e.title);
    askRender();
    askPostAnswer(e.title, { keys: askOptKeys(opt), dialog_id: String(d.id), by: "user" }).then(function (x) {
      if (ask.entry !== e) return;
      if (!x.r.ok) {
        if (x.r.status === 409 && x.j.dialog_changed) { askSelRefetch(""); return; }
        ask.busy = false;
        askErr(failLine("Couldn't answer", x.j.error || "HTTP " + x.r.status));
        askRender();
        askSelVoiceFailed(e);
        return;
      }
      if (opt.kind === "chat") { askSelChat(e, text, 0); return; }
      askPostAnswer(e.title, { text: text, keys: ["Enter"], dialog_id: String(d.id), by: "user" }).then(function (y) {
        if (ask.entry !== e) return;
        if (!y.r.ok) {
          ask.busy = false;
          askErr("Couldn't type it: " + (y.j.error || "HTTP " + y.r.status));
          askRender();
          askSelVoiceFailed(e);
          return;
        }
        askTextEl.value = "";
        ask.sel.input = null;
        askSelRefetch(String(d.id));
      });
    });
  }
  function askSelChat(e, text, tries) {
    fetch("/api/instances/" + encodeURIComponent(e.title) + "/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(askSendBody(text)),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { r: r, j: j || {} }; });
    }, function (err) {
      return { r: { ok: false, status: 0 }, j: { error: errText(err, String(err)) } };
    }).then(function (x) {
      if (ask.entry !== e) return;
      if (x.r.status === 409 && x.j.in_dialog && tries < 4) {
        setTimeout(function () { if (ask.entry === e) askSelChat(e, text, tries + 1); }, 600);
        return;
      }
      ask.busy = false;
      if (!x.r.ok) {
        askErr(failLine("Couldn't send", x.j.error || "HTTP " + x.r.status));
        askRender();
        askSelVoiceFailed(e);
        return;
      }
      askTextEl.value = "";
      ask.sel.input = null;
      askSelDone(e, x.j.queued ? "queued" : "sent");
    });
  }

  // Open the sheet for one session (a row's tap, a notification's): its
  // ask, put off or not; nothing when it is not asking.
  function askOpenFor(title, origin) {
    var e = ask.all.filter(function (x) { return x.title === title && !ask.answered[x.key]; })[0];
    if (!e) return false;
    delete ask.later[e.key];
    askShow(e, origin);
    return true;
  }

  // --- answering ------------------------------------------------------------------
  // The pair's No ("No thanks…") sends NOTHING at the tap: it used to answer
  // No at once and only then ask why, and the "…" read as "opens something
  // first". The sheet now asks why first (askWhyStart); No goes out with
  // the reason (Send) or by the explicit "Send No without a reason".
  // Closing the sheet sends nothing and the prompt is as it was.
  function askWhyStart(opt) {
    var e = ask.entry, d = ask.dialog;
    if (!e || !d || ask.busy) return;
    if (askGuardRefuses()) return;
    ask.whyAt = ask.shown.at;
    ask.why = e.key;
    ask.whyOpt = opt;
    askErr("");
    askTextEl.value = "";
    askRender();
    try { askTextEl.focus(); } catch (x) {}
  }
  // The sheet's answers dim for the guard's half second (the desktop's
  // [data-not-yet]).
  function askHold() {
    var left = ask.shown.face ? ANSWER_GUARD_MS - (Date.now() - ask.shown.at) : 0;
    clearTimeout(ask.holdTimer);
    if (left <= 0) { askEl.removeAttribute("data-not-yet"); return; }
    askEl.setAttribute("data-not-yet", "");
    ask.holdTimer = setTimeout(function () { askEl.removeAttribute("data-not-yet"); }, left);
  }
  // CHANGED_NOW on the sheet, for CHANGED_SIGN_MS.
  function askSayChanged() {
    askErr(CHANGED_NOW);
    setTimeout(function () { if (askErrEl.textContent === CHANGED_NOW) askErr(""); }, CHANGED_SIGN_MS);
  }
  // Whether a tap lands in the guard: nothing is sent; when the dialog
  // replaced one not answered here, the sheet says so.
  function askGuardRefuses() {
    var v = pressVerdict(ask.shown);
    if (v === "take") return false;
    if (v === "changed") askSayChanged();
    return true;
  }
  // The prompt a No's reason was written for became another one: the reason
  // is put down (its words stay in the box) and the new prompt is shown.
  function askWhyMoved() {
    if (ask.shown.face && ask.shown.at === ask.whyAt) return false;
    ask.why = "";
    ask.whyOpt = null;
    askRender();
    askSayChanged();
    return true;
  }
  function askMarkMine() { if (ask.shown.face) ask.mine[ask.shown.face.key] = true; }
  // `after`: called once the answer is in, instead of the usual "answered"
  // line and moving on — the No that carries a reason behind it.
  function askAnswer(opt, after) {
    var e = ask.entry, d = ask.dialog;
    if (!e || !d || ask.busy) return;
    // A tap in the guard's half second answers nothing; a No whose reason
    // was being written answers nothing once the prompt became another one.
    if (after ? askWhyMoved() : askGuardRefuses()) return;
    askMarkMine();
    ask.busy = true;
    askErr("");
    askRender();
    fetch("/api/instances/" + encodeURIComponent(e.title) + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keys: askOptKeys(opt), dialog_id: String(d.id), by: "user" }),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        ask.busy = false;
        if (!ask.entry || ask.entry.key !== e.key) return;
        if (r.ok) {
          voiceDialogAnswered(e.title, d.id);   // answered by hand: the next prompt (even an identical one) is new
          askVoiceAnsweredHere(e.title);
          if (after) {
            ask.answered[e.key] = true;
            if (typeof flock !== "undefined" && flock.on) flockCleared(e.title);
            after();
            return;
          }
          askDone(e, "answered " + stripMarkdown(String(opt.label || opt.key)));
          return;
        }
        // Not answered: the why step ends and the sheet shows what is true
        // now. What was typed stays in the field.
        if (after && r.status === 409) ask.why = "";
        if (r.status === 409 && j && j.dialog_changed) { askFetchDialog("It changed — this is the prompt it shows now."); return; }
        if (r.status === 409 && j && j.dialog_answered) {
          voiceDialogAnswered(e.title, d.id);
          ask.answered[e.key] = true;
          ask.dialog = false;
          ask.note = "Already answered.";
          askRender();
          return;
        }
        if (r.status === 409 && j && j.no_dialog) { askFetchDialog(); return; }
        askErr((j && j.error) || ("Couldn't answer (HTTP " + r.status + ")"));
        askRender();
      });
    }).catch(function (err) {
      ask.busy = false;
      askErr(failLine("Couldn't answer", errText(err, String(err))));
      askRender();
    });
  }
  // Send: the field's words, as a prompt. With voice on for this session
  // the voice loop sends it (its reply is then read out, and words that came
  // from the mic ask for a Say line); otherwise straight to /send.
  // /send's body for words from the sheet: a Say line asked for with
  // Everything (every prompt the phone sends, typed too).
  function askSendBody(text) {
    var body = { text: text, dialog_safe: true };
    if (voice.prefs.replies === "all") body.say = true;
    return body;
  }
  function askSend() {
    var e = ask.entry;
    var text = askTextEl.value.trim();
    if (!e || ask.busy) return;
    if (ask.sel.input && askIsSelect(ask.dialog)) { askSelSendText(); return; }
    if (!text) { askTextEl.focus(); return; }
    if (ask.why === e.key) { askSendWhy(e, text); return; }
    if (voice.state !== "off" && voice.session === e.title && voice.state !== "sending") {
      voice.box = askTextEl;
      voiceSend(text);
      return;
    }
    ask.busy = true;
    askErr("");
    askRender();
    fetch("/api/instances/" + encodeURIComponent(e.title) + "/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(askSendBody(text)),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        ask.busy = false;
        if (r.ok) {
          if (ask.entry && ask.entry.key === e.key) askTextEl.value = "";
          askDone(e, j && j.queued ? "queued" : "sent");
          if (ask.gone) askClose();
          return;
        }
        if (r.status === 409 && j && j.in_dialog) { askInDialog(e.title); return; }
        var why = (j && j.error) || ("HTTP " + r.status);
        if (r.status === 409 && j && j.waking) why = nameOf(e.title) + " is waking up — try again in a moment.";
        else if (r.status === 409 && j && j.paused) why = nameOf(e.title) + " is paused — resume it first.";
        askErr("Couldn't send: " + why);
        askRender();
      });
    }).catch(function (err) {
      ask.busy = false;
      askErr(failLine("Couldn't send", errText(err, String(err))));
      askRender();
    });
  }
  // No with its reason: the prompt is answered No first (nothing was sent
  // until now); once that is in, the sheet moves on and the words go to the
  // agent behind it (the server waits for the CLI to take them). A failure
  // is said on Home, with the words, so they are not lost. The prompt may
  // still be closing: an in_dialog refusal is tried again, as the desktop
  // does. `text` empty: "Send No without a reason".
  function askSendWhy(e, text) {
    var title = e.title, tries = 0, opt = ask.whyOpt;
    if (!opt) { ask.why = ""; askRender(); return; }
    askAnswer(opt, function () {
      ask.why = "";
      ask.whyOpt = null;
      askTextEl.value = "";
      flashStatus(nameOf(title) + (text ? ": answered No, with your reason" : ": answered No"));
      askAdvance();
      if (!text) return;
      var post = function () {
        fetch("/api/instances/" + encodeURIComponent(title) + "/send", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(askSendBody(text)),
        }).then(function (r) {
          if (r.ok) return;
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (r.status === 409 && j && j.in_dialog && tries++ < 3) { setTimeout(post, 500); return; }
            flockNote(failLine("Couldn't send your reason to " + nameOf(title), ((j && j.error) || "HTTP " + r.status) + " \u2014 it was: " + text));
          });
        }).catch(function (err) {
          flockNote(failLine("Couldn't send your reason to " + nameOf(title), errText(err, String(err)) + " \u2014 it was: " + text));
        });
      };
      setTimeout(post, 400);   // a beat for the CLI to take the No
    });
  }
  // /send said a dialog is up (409 in_dialog): the sheet shows THAT, the
  // words kept in the field for after.
  function askInDialog(title) {
    var e = ask.entry;
    if (!ask.open || !e || e.title !== title) return;
    e.kind = "dialog";
    ask.gone = false;
    askFetchDialog("It's showing a prompt now — answer that first; your words are kept.");
  }
  function askLater(close) {
    var e = ask.entry;
    if (!e) { askClose(); return; }
    if (ask.why === e.key) {
      // Closed (backdrop, Esc): nothing was sent, the prompt is as it was.
      if (close) { ask.why = ""; ask.whyOpt = null; askClose(); return; }
      askSendWhy(e, "");   // "Send No without a reason": No, said so on the button
      return;
    }
    ask.later[e.key] = true;
    if (e.kind === "question" && !ask.gone && !ask.answered[e.key]) {
      fetch("/api/instances/" + encodeURIComponent(e.title) + "/asking/dismiss", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      }).catch(function () {});
    }
    // Voice listening for this one stops: "not now" is not "yes".
    if (voice.session === e.title && voice.state === "dialog") voiceIdle(nameOf(e.title) + " needs you");
    if (close) { askClose(); return; }
    askAdvance();
  }
  function askOpenSession() {
    var e = ask.entry;
    if (!e) return;
    closeSheet(sessionsSheet);
    // Flock: the sheet's history entry becomes the session's. Going back
    // (async) and then pushing would have that back pop the session right off.
    if (typeof flock !== "undefined" && flock.on && ask.history) {
      ask.history = false;
      try { history.replaceState({ mfFlock: "session" }, ""); flock.history = true; } catch (x) {}
    }
    // To the session, not back to Home.
    if (window.MindFlockThread && window.MindFlockThread.forget) window.MindFlockThread.forget();
    askClose();
    select(e.title);
  }
  askLaterBtn.addEventListener("click", function () { askHandsOn(); askLater(false); });
  askOpenBtn.addEventListener("click", askOpenSession);
  askSendBtn.addEventListener("click", function () { askHandsOn(); askSend(); });
  askTextEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); askHandsOn(); askSend(); }
  });
  // Typing is a hand on the sheet (the mic's words land without an input event).
  askTextEl.addEventListener("input", askHandsOn);
  askEl.addEventListener("click", function (ev) { if (ev.target === askEl) askLater(true); });
  document.addEventListener("keydown", function (ev) { if (ask.open && ev.key === "Escape") askLater(true); });
  // Back = Later: opening pushes a history entry, Back pops it; closing any
  // other way pops it ourselves (and ignores the popstate that follows).
  function askHistoryPush() {
    if (ask.history || !ask.open) return;
    // A Back of our own still on its way would pop this entry: after it.
    if (ask.popping || sheetBackPending()) { setTimeout(askHistoryPush, 80); return; }
    try { history.pushState({ mfAsk: true }, ""); ask.history = true; } catch (e) {}
  }
  function askHistoryPop() {
    if (!ask.history) return;
    ask.history = false;
    ask.popping = true;
    try { history.back(); } catch (e) { ask.popping = false; }
  }
  window.addEventListener("popstate", function () {
    if (ask.popping) { ask.popping = false; return; }
    if (!ask.history) return;
    ask.history = false;
    if (ask.open) askLater(true);
  });

  // --- the voice side ---------------------------------------------------------------
  // A hand on the sheet — an option, a box, Back / Next / Submit, Send,
  // Later, the stepper, a keystroke in the field: what is being read about
  // the ask shown stops and its queued lines go (other sessions' lines
  // stay), and voice stops listening for its answer (words in the field
  // stay). For ASK_HAND_QUIET_MS after it the sheet reads nothing new
  // aloud: the step it moves to is on the screen, under the hand.
  function askHandsOn() {
    var e = ask.entry;
    ask.handAt = Date.now();
    ask.sel.voice = false;
    if (!e) return;
    voiceSpeechStopFor(e.title);
    if (voice.state === "off" || voice.session !== e.title) return;
    if (voice.state === "dialog" || voice.state === "awaiting" || voice.state === "speaking" ||
        (voiceIsListening() && voice.box === askTextEl)) {
      voiceStopForCommand();
      voiceListen_.gen++;   // a route answer on its way is for nobody now
      voiceIdle("");
    }
  }
  // Pure: may the sheet read a step aloud now, `handAt` the last hand on it?
  function askHandQuiet(handAt, now, quietMs) {
    return !handAt || now - handAt >= quietMs;
  }
  function askMayNarrate() { return askHandQuiet(ask.handAt, Date.now(), ASK_HAND_QUIET_MS); }
  // The voice loop answered (or met) this session's dialog: the sheet follows.
  function askAnsweredByVoice(title, dialogId) {
    // A select question shown here: that was a step — the next one shows.
    if (ask.open && ask.entry && ask.entry.title === title && askIsSelect(ask.dialog)) { askSelRefetch(""); return; }
    ask.all.forEach(function (x) {
      if (x.title === title && x.kind === "dialog" && (!dialogId || !x.dialogId || x.dialogId === String(dialogId))) ask.answered[x.key] = true;
    });
    if (ask.open && ask.entry && ask.entry.title === title && ask.entry.kind === "dialog") askDone(ask.entry, "");
  }
  function askDialogChanged(title) {
    if (ask.open && ask.entry && ask.entry.title === title && askIsSelect(ask.dialog)) { askSelRefetch(""); return; }
    if (ask.open && ask.entry && ask.entry.title === title && ask.entry.kind === "dialog")
      askFetchDialog("It changed — this is the prompt it shows now.");
  }
  function askDialogAnswered(title) {
    if (!ask.open || !ask.entry || ask.entry.title !== title) return;
    ask.answered[ask.entry.key] = true;
    ask.dialog = false;
    ask.note = "Already answered.";
    askRender();
  }
  // The field's words went out through the voice loop.
  function askSentByVoice(title) {
    ask.all.forEach(function (x) { if (x.title === title && x.kind === "question") ask.answered[x.key] = true; });
    if (ask.open && ask.entry && ask.entry.title === title) {
      var gone = ask.gone;
      askDone(ask.entry, "sent");
      if (gone && ask.open) askClose();
    }
  }
  // A tap answered the dialog voice was listening for: voice stops
  // listening and waits for the agent, as after a spoken answer.
  function askVoiceAnsweredHere(title) {
    if (voice.state === "off" || voice.session !== title) return;
    voice.dialog = null;
    voice.answeredAt = Date.now();
    if (voiceIsListening() || voice.state === "speaking" || voice.state === "idle") {
      voiceStopForCommand();
      voiceSpeechStop(false);
      voiceSetState("working", "");
    }
  }
  // The question the sheet reads aloud, name first — the retry's line too.
  function askVoiceLine() {
    var e = ask.entry;
    return ask.open && e && e.kind === "question" ? nameOf(e.title) + " asks: " + askLineText(e) : "";
  }
  // The sheet is not the dictation target any more (closed, another ask):
  // a listen that was filling its field stops, the words dropped with it.
  function askVoiceRelease() {
    if (voice.box !== askTextEl) return;
    voice.box = null;
    if (voiceIsListening()) {
      voiceListen_.until = 0;
      voiceListen_.overAfter = false;
      voiceListen_.sendTapped = false;
      voiceListen_.gen++;
      voiceIdle();
    }
  }
  // The strip is under the backdrop: its state and caption, mirrored on
  // the sheet while voice is on for the session shown; the mic wears it.
  function askVoiceMirror() {
    if (!askEl || !ask.open || !ask.entry) return;
    var mine = voice.state !== "off" && voice.session === ask.entry.title;
    var st8 = mine ? voiceBtnState(voice.state) : "idle";
    askMicBtn.dataset.state = st8;
    askMicBtn.setAttribute("aria-label", mine && voiceIsListening() ? "Stop listening" : "Answer by voice");
    var cap = mine ? String(voice.caption || "") : "";
    var word = mine ? VOICE_WORDS[voice.state] || "" : "";
    var show = mine && voice.state !== "idle" && (word || cap);
    askVoiceEl.innerHTML = "";
    if (show) {
      var b = document.createElement("b");
      b.textContent = word;
      askVoiceEl.appendChild(b);
      if (cap) askVoiceEl.appendChild(document.createTextNode((word ? " — " : "") + cap));
    }
    askVoiceEl.classList.toggle("hidden", !show);
  }
  // Voice on for the shown session, selecting it first (voice follows the
  // selection). False when this phone cannot listen.
  function askVoiceOn(title) {
    if (current !== title) select(title);
    if (voice.state === "off") voiceTurnOn(title, false);
    else if (voice.session !== title) voiceMoveTo(title);
    if (!voice.stt.available()) {
      if (IOS) voiceShowSafariBanner();
      ask.note = "No speech recognition here" + (IOS ? " — open the page in a Safari tab." : ".");
      askRender();
      return false;
    }
    return true;
  }
  // The sheet's mic: listening for this ask → stop (the words stay);
  // else listen for its answer — a dialog's words, or a question's
  // dictation into the field.
  function askMicTap() {
    voicePrime();   // FIRST, synchronously: the gesture that lets the page speak
    var e = ask.entry;
    if (!e) return;
    if (voice.state !== "off" && voice.session === e.title && voiceIsListening()) { voiceListenOver(); return; }
    if (voice.state === "sending") return;
    voiceHearHide();
    voiceBargeIn(e.title);   // reading it (or anything): cut first, then the mic
    if (!askVoiceOn(e.title)) return;
    // The hand has gone to the mic: the step voice moves the sheet to is
    // what the person asked for — read it, however soon after a tap on the
    // sheet (askHandsOn's quiet window is for what the HAND moved).
    ask.handAt = 0;
    askListenFor(e, false);
  }
  // `read`: say it first (name first), as the push's button does; a tap
  // on the mic just listens — the question is on the screen.
  function askListenFor(e, read) {
    ask.spoken[e.key] = true;
    var d = ask.dialog;
    // A select question's free option is open: the mic fills its field.
    if (e.kind === "dialog" && ask.sel.input && askIsSelect(d) && !read) {
      voice.box = askTextEl;
      voiceListen_.reprompted = true;
      voiceListen("prompt", VOICE_ANSWER_MS, false, true);
      return;
    }
    if (e.kind === "dialog") {
      if (!d || !d.parsed || !(d.options || []).length) {
        if (read) voiceSayThenIdle(nameOf(e.title) + " needs you: open the screen.");
        return;
      }
      voice.dialog = d;
      voice.dialogKey = String(d.id);   // the poll never reads it again
      voice.dialogTries = 0;
      if (read) { voiceReadDialog(d); return; }   // reads, then listens (or "Answer it on the screen.")
      if (!voice.cfg.loaded || !voice.cfg.approve_dialogs) {
        ask.note = "Answering prompts by voice is off (Settings → Your phone) — tap an answer.";
        askRender();
        return;
      }
      voiceListen("dialog", VOICE_DIALOG_MS);
      return;
    }
    voice.box = askTextEl;
    voiceListen_.reprompted = false;
    if (read) {
      speakLine(askVoiceLine()).then(function (ok) {
        if (ok && voice.box === askTextEl) voiceListenAfter("prompt", VOICE_ANSWER_MS);
      });
      return;
    }
    voiceListen("prompt", VOICE_ANSWER_MS, false, true);
  }
  askMicBtn.addEventListener("click", askMicTap);
  askHearBtn.addEventListener("click", function () {
    voicePrime();   // in the gesture, first
    var e = ask.entry;
    if (!e) return;
    voiceHearHide();   // the strip's "Tap to hear" is this
    if (!askVoiceOn(e.title)) return;
    askRender();
    askListenFor(e, true);
  });
  // Spoken replies on (and voice on, or Everything): a new ask from
  // ANOTHER session is read, name first, once, in the one speech queue —
  // listening for it would change what "yes" means mid-conversation, so
  // its answer is the sheet's mic. Voice's own session reads its own (the
  // dialog read-out, the Say line): never twice; with Everything a
  // question in prose is its turn's Say line, read already.
  function askMaybeSpeak(e) {
    var mode = voice.prefs.replies;
    if (!e || ask.spoken[e.key] || mode === "off" || (voice.state === "off" && mode !== "all")) return;
    if (voice.state !== "off" && e.title === voice.session) return;
    if (mode === "all" && e.kind === "question") return;
    ask.spoken[e.key] = true;
    if (!askMayNarrate()) return;   // the sheet moved under a hand: it is on the screen
    speakLine(nameOf(e.title) + " asks: " + askLineText(e), true, e.title);
  }

  // --- a select question by voice ---------------------------------------------------
  // Voice reading a select question shows it in the sheet (whatever the
  // pop-up setting: voice is reading it), so a pick, Next and the free
  // field have one place to live; the dialog voice read is what it shows.
  function askShowSelect(title, d) {
    if (ask.open && ask.entry && ask.entry.title === title && ask.entry.kind === "dialog") {
      if (!ask.busy) { ask.dialogSeq++; ask.dialog = d; askSelSync(); askRender(); }
      return;
    }
    var e = ask.all.filter(function (x) { return x.title === title && x.kind === "dialog" && !ask.answered[x.key]; })[0];
    if (!e) {
      e = { title: title, kind: "dialog", text: String(d.question || ""), ts: Date.now() / 1000, dialogId: String(d.id),
            parsed: true, source: "", key: "d:" + title + ":" + d.id };
      ask.all.push(e);
      ask.all.sort(askOrder);
    }
    delete ask.later[e.key];
    ask.spoken[e.key] = true;
    askShow(e, "voice");
    ask.dialogSeq++;   // the read askSetEntry started is older than this one
    ask.dialog = d;
    askSelSync();
    askRender();
  }
  function askSelVoiceOn() {
    return ask.open && !!ask.entry && ask.entry.title === voice.session && askIsSelect(ask.dialog);
  }
  // A phrase while voice listens on the select question shown: "next",
  // "back", "submit" are its buttons ("submit" on the review is Submit
  // answers); "type something" / "chat about this" open the field and
  // dictate into it; "what is it asking" reads it again; anything else
  // picks an option — the router first (it knows the dialog), then the
  // number or yes / no, then an option's own words.
  var ASK_SEL_NEXT = /^(?:next|next question|go on|continue|done|that's it|thats it)$/;
  var ASK_SEL_BACK = /^(?:back|go back|previous|previous question)$/;
  var ASK_SEL_TEXT = /^(?:type something|type it|something else|other)$/;
  var ASK_SEL_CHAT = /^(?:chat about (?:this|it|that)|chat)$/;
  function askSelVoice(text, spokeAt) {
    var e = ask.entry, d = ask.dialog;
    var p = voiceDictParse(text);
    var said = p.kind === "disregard" ? "" : p.text;
    var t = voiceNorm(said);
    if (!t) { voiceListenContinue(); return; }
    clearTimeout(voiceListen_.timer);
    voice.stt.stop();
    var review = askSelReview(d);
    var c = voiceCommand(said);
    if (c && (c.kind === "question" || c.kind === "repeat")) { voiceReadDialog(d); return; }
    // Begun before this step was there: no key for it (the step is read).
    if (!voiceAnswerInTime(e.title, d.id, spokeAt, voiceListen_.listenAt)) { voiceEarly(e.title, String(d.id), ""); return; }
    if (ASK_SEL_BACK.test(t)) { ask.sel.voice = true; voiceSetState("sending", "Back"); askSelPrev(); return; }
    if (ASK_SEL_NEXT.test(t) || (t === "submit" && !review)) {
      ask.sel.voice = true;
      voiceSetState("sending", "Next");
      askSelNext(t === "submit" || t === "done");
      return;
    }
    var free = ASK_SEL_TEXT.test(t) ? "text" : ASK_SEL_CHAT.test(t) ? "chat" : "";
    if (free) {
      var fo = d.options.filter(function (o) { return o.kind === free; })[0];
      if (fo) { askSelVoicePick(fo); return; }
    }
    if (t === "submit" && review) {
      var yes = d.options.filter(function (o) { return o.kind === "yes"; })[0];
      if (yes) { askSelVoicePick(yes); return; }
    }
    voiceSetState("sending", said);
    voiceRoute(said, e.title, false, spokeAt).then(function (res) {
      if (voice.state !== "sending" || ask.entry !== e || ask.dialog !== d) return;
      if (res && res.kind === "early") { voiceEarly(e.title, String(d.id), ""); return; }
      // A free-text answer the router made of it: its keys and words, as said.
      if (res && res.kind === "answer" && res.text && (res.keys || []).length) {
        ask.sel.voice = true;
        askSelPost(res.keys.map(String), res.text);
        return;
      }
      var opt = askSelRouted(res, d.options) || voiceParseAnswer(said, d.options) || askSelByWords(said, d.options);
      if (!opt) { voice.dialog = d; voiceDialogRetry(); return; }
      askSelVoicePick(opt);
    });
  }
  // The router's answer as one of the step's options (by its keys, or its
  // number), or null.
  function askSelRouted(res, options) {
    if (!res || res.kind !== "answer") return null;
    var keys = (res.keys || []).map(String).join(" ");
    var hit = options.filter(function (o) { return keys && askOptKeys(o).join(" ") === keys; })[0];
    if (hit) return hit;
    var n = Number(res.number) || 0;
    return n ? options.filter(function (o) { return String(o.key) === String(n); })[0] || null : null;
  }
  // An option named by its own words ("postgres", "the redis one"): the
  // one whose label is said whole, when exactly one is.
  function askSelByWords(text, options) {
    var t = " " + voiceNorm(text) + " ";
    var hits = options.filter(function (o) {
      var l = voiceNorm(stripMarkdown(o.label || ""));
      return l.length >= 3 && t.indexOf(" " + l + " ") >= 0;
    });
    return hits.length === 1 ? hits[0] : null;
  }
  // What a spoken pick does: a free option opens the field and listens
  // into it ("over" sends it); a multi-select box toggles here and says
  // so; anything else is posted, and the next step read.
  function askSelVoicePick(opt) {
    var d = ask.dialog;
    if (askSelFree(opt)) {
      ask.sel.input = opt;
      askRender();
      voice.box = askTextEl;
      voiceListen_.reprompted = true;
      voiceListen("prompt", VOICE_ANSWER_MS);
      return;
    }
    if (d.multi && !askSelReview(d)) {
      ask.sel.checked[opt.key] = !ask.sel.checked[opt.key];
      askRender();
      var word = stripMarkdown(opt.label || opt.key);
      speakLine((ask.sel.checked[opt.key] ? "Ticked " : "Unticked ") + word + ".").then(function (ok) {
        if (ok) voiceListenAfter("dialog", VOICE_DIALOG_MS);
      });
      return;
    }
    ask.sel.voice = true;
    voiceSetState("sending", stripMarkdown(opt.label || opt.key));
    askSelPost(askOptKeys(opt));
  }
  // After a move voice made: the next step is read (and listened for);
  // the question over is "Answered." and the agent works on.
  function askSelVoiceNext(e, d) {
    if (!ask.sel.voice) return;
    ask.sel.voice = false;
    if (voice.state === "off" || voice.session !== e.title || !askMayNarrate()) return;
    if (!d) {
      voice.dialog = null;
      voice.answeredAt = Date.now();
      speakLine("Answered.").then(function (ok) { if (ok) voiceSetState("working", ""); });
      return;
    }
    voice.dialog = d;
    voice.dialogKey = String(d.id);
    voice.dialogTries = 0;
    voiceReadDialog(d);
  }
  function askSelVoiceFailed(e) {
    if (!ask.sel.voice) return;
    ask.sel.voice = false;
    if (voice.state !== "off" && voice.session === e.title) voiceSayThenIdle("Couldn't answer that.");
  }
  // A tap moved the question on: voice listening for the old step stops.
  function askSelVoiceStop(title) {
    if (voice.session !== title || voice.state !== "dialog") return;
    voiceStopForCommand();
    voiceIdle("");
  }

  // --- the pop-up setting -------------------------------------------------------------
  // notifications.ask_popup on GET /api/notify/ntfy (on when absent: an
  // older server); re-read when the page comes back. Kept for Diagnostics:
  // the phone's sheet never opens by itself whatever it says (§6.6.1).
  function askLoadSettings() {
    fetch("/api/notify/ntfy")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j || typeof j !== "object") return;
        if (typeof j.ask_popup === "boolean") ask.popup = j.ask_popup;
        ask.ntfyActive = !!j.active;
      })
      .catch(function () {});
  }
  askLoadSettings();
  document.addEventListener("visibilitychange", function () { if (!document.hidden) askLoadSettings(); });

  // --- notifications ------------------------------------------------------------------
  // The Web Notification API while this page is open but hidden. Android
  // Chrome shows one only through a service worker (`new Notification`
  // throws there), so the page registers ASK_SW when allowed and uses its
  // registration, else the constructor (desktop browsers, Firefox). An
  // iPhone lets only a Home Screen web app notify, and a closed page
  // notifies nobody — the server's ntfy pushes cover both.
  function askNotifySupported() { return typeof window.Notification === "function"; }
  function askNotifyAllowed() {
    return askNotifySupported() && Notification.permission === "granted" && ask.notifyOn;
  }
  function askSwReg() {
    if (!("serviceWorker" in navigator)) return Promise.resolve(null);
    return navigator.serviceWorker.getRegistration().catch(function () { return null; });
  }
  function askSwRegister() {
    if (!("serviceWorker" in navigator) || !askNotifyAllowed()) return;
    navigator.serviceWorker.register(ASK_SW, { scope: "/m" }).catch(function (err) {
      ask.swError = String((err && err.message) || err);
    });
  }
  function askNotify(e) {
    if (!askNotifyAllowed()) return;
    var title = nameOf(e.title) + (e.kind === "dialog" ? " needs you" : " asked you a question");
    var opts = { body: askLineText(e).slice(0, 240), tag: "mf-ask-" + e.title, renotify: true,
                 icon: "/apple-touch-icon.png", data: { title: e.title, key: e.key } };
    ask.notifications.push({ title: title, body: opts.body, session: e.title, key: e.key });
    if (ask.notifications.length > 20) ask.notifications.shift();
    askSwReg().then(function (reg) {
      if (reg && reg.showNotification) return reg.showNotification(title, opts);
      var n = new Notification(title, opts);
      n.onclick = function () {
        try { window.focus(); } catch (x) {}
        try { n.close(); } catch (x) {}
        askOpenFor(e.title, "notification");
      };
    }).catch(function (err) {
      ask.notifyErr = String((err && err.message) || err);
      askNotifyRender();
    });
  }
  // The service worker's notificationclick focuses this page and says which.
  if ("serviceWorker" in navigator && navigator.serviceWorker.addEventListener) {
    navigator.serviceWorker.addEventListener("message", function (ev) {
      var m = ev.data;
      if (m && m.type === "mf-ask-open" && m.title) askOpenFor(String(m.title), "notification");
    });
  }
  // The Sessions sheet's line: a button while there is something to ask
  // for or toggle, and what this browser can and cannot do.
  function askNotifyRender() {
    var btn = askNotifyBtn, note = "", label = "";
    if (!askNotifySupported()) {
      note = IOS && !STANDALONE
        ? "On an iPhone only a Home Screen web app can notify: Share → Add to Home Screen, then open it from there. ntfy pushes reach you either way."
        : IOS ? "This iOS version cannot notify from a web app (iOS 16.4 or newer can). ntfy pushes reach you either way."
        : "This browser cannot notify from a page. ntfy pushes reach you either way.";
    } else if (Notification.permission === "denied") {
      note = "Notifications are blocked for this site — allow them in the browser's site settings.";
    } else if (Notification.permission === "default") {
      label = "Notify me when a session asks";
      note = "While this page is open in the background.";
    } else {
      label = ask.notifyOn ? "Notifications on — tap to turn off" : "Notifications off — tap to turn on";
      note = ask.notifyOn ? "Shown while this page is open in the background; a closed page relies on ntfy pushes." : "";
      if (ask.notifyErr) note = "Couldn't show one: " + ask.notifyErr + (ANDROID ? " — Android needs the page's service worker." : "");
    }
    if (ask.ntfyActive && label) note += (note ? " " : "") + "ntfy already pushes asks; both would arrive.";
    btn.textContent = label;
    btn.classList.toggle("hidden", !label);
    askNotifyNote.textContent = note;
  }
  function askNotifyTap() {
    if (!askNotifySupported()) { askNotifyRender(); return; }
    if (Notification.permission === "granted") {
      ask.notifyOn = !ask.notifyOn;
      try { localStorage.setItem(ASK_NOTIFY_STORE, ask.notifyOn ? "on" : "off"); } catch (e) {}
      ask.notifyErr = "";
      askNotifyRender();
      askSwRegister();
      return;
    }
    var asked = false;
    var done = function () {
      if (asked) return;
      asked = true;
      ask.notifyOn = true;
      try { localStorage.setItem(ASK_NOTIFY_STORE, "on"); } catch (e) {}
      askNotifyRender();
      if (ask.open) askRender();
      askSwRegister();
    };
    try {
      var p = Notification.requestPermission(done);   // old Safari: the callback; the rest: a promise
      if (p && p.then) p.then(done, done);
    } catch (e) { done(); }
  }
  askNotifyBtn.addEventListener("click", askNotifyTap);
  askNotifyInline.addEventListener("click", askNotifyTap);
  askSwRegister();

  // ---- Reader: the session's text, full screen, for reading ----
  // The live terminal is the agent's TUI at 13px on a phone: tiny, and its
  // scroll is tmux's, one wheel tick at a time. The "Aa" button at the
  // terminal's top right opens the same text as a page — the agent's whole
  // conversation (GET /history?pane=agent serves the provider transcript as
  // "## User" / "## Claude" turns, else the pane's tmux scrollback), or the
  // Terminal tab's scrollback — wrapped to the screen, in a size the reader
  // picks (A− / A+, remembered), scrolled natively. It tails live every few
  // seconds while open (never under a selection or while scrolled up:
  // "↓ Latest" goes back down). Back (a history entry), Done or Esc closes it.
  // When the server has no history for the row (a peer's), it reads what
  // this phone's terminal holds. The compose box stays under it (#app.reading
  // hides the bars, the terminal and the key bar instead of covering the whole
  // app): type, Send, and the reply comes in below what you were reading.
  var READER_FONT_STORE = "cs_reader_font";
  var READER_SIZES = [13, 14, 15, 16, 17, 18, 20, 22, 24, 27];
  var READER_TURNS = 60;      // turns drawn on open; "Show earlier" adds more
  var READER_LINES = 1500;    // the same for plain scrollback, in lines
  var READER_POLL_MS = 3000;
  var readerEl = document.getElementById("reader");
  var readerBody = document.getElementById("reader-body");
  var readerTitleEl = document.getElementById("reader-title");
  var readerLatestBtn = document.getElementById("reader-latest");
  var reader = {
    open: false, title: "", pane: "agent", text: null, from: -1, seq: 0,
    busy: false, timer: null, history: false, popping: false, size: 16,
    stick: true, after: null,
  };
  var appEl = document.getElementById("app");
  try {
    var _rs = parseInt(localStorage.getItem(READER_FONT_STORE), 10);
    if (READER_SIZES.indexOf(_rs) >= 0) reader.size = _rs;
  } catch (e) {}

  function readerSyncBtn() {
    readBtn.classList.toggle("hidden", !current);
  }
  function readerApplySize() {
    readerBody.style.setProperty("--rd-size", reader.size + "px");
  }
  function readerStep(dir) {
    var i = READER_SIZES.indexOf(reader.size);
    if (i < 0) i = 3;
    i = Math.max(0, Math.min(READER_SIZES.length - 1, i + dir));
    if (READER_SIZES[i] === reader.size) return;
    // Keep the line under the top of the screen where it is: a bigger font
    // moves everything, and the reader would lose their place.
    var frac = readerBody.scrollHeight ? readerBody.scrollTop / readerBody.scrollHeight : 0;
    var bottom = readerAtBottom();
    reader.size = READER_SIZES[i];
    try { localStorage.setItem(READER_FONT_STORE, String(reader.size)); } catch (e) {}
    readerApplySize();
    readerBody.scrollTop = bottom ? readerBody.scrollHeight : frac * readerBody.scrollHeight;
  }
  function readerAtBottom() {
    return readerBody.scrollHeight - readerBody.scrollTop - readerBody.clientHeight < 48;
  }
  function readerLatestSync() {
    readerLatestBtn.classList.toggle("hidden",
      readerBody.scrollHeight - readerBody.scrollTop - readerBody.clientHeight < readerBody.clientHeight);
  }

  // What this phone's terminal holds (wrapped rows joined): the fallback when
  // the server has no history for the row.
  function readerLocalText() {
    if (!term || reader.title !== current || (reader.pane === "shell") !== (tab === "shell")) return "";
    var b = term.buffer && term.buffer.active;
    if (!b) return "";
    var out = [];
    for (var i = 0; i < b.length; i++) {
      var line = b.getLine(i);
      if (!line) continue;
      var t = line.translateToString(true);
      if (line.isWrapped && out.length) out[out.length - 1] += t;
      else out.push(t);
    }
    return out.join("\n");
  }

  // The transcript's turns ("## User\n…" / "## Claude\n…"), or null when the
  // text is a plain capture.
  function readerTurns(text) {
    if (!/^## (User|Claude)\n/.test(text)) return null;
    return text.replace(/\n+$/, "").split(/\n\n(?=## (?:User|Claude)\n)/).map(function (chunk) {
      var nl = chunk.indexOf("\n");
      return { who: chunk.slice(3, nl < 0 ? chunk.length : nl), text: nl < 0 ? "" : chunk.slice(nl + 1) };
    });
  }
  function readerPlainLines(text) {
    var lines = String(text).replace(/\r/g, "").split("\n").map(function (l) {
      l = l.replace(/\s+$/, "");
      // A TUI's chrome, which wraps into stubs on a narrow page: a rule (a
      // line of box-drawing only) goes; a box's │ sides come off its text.
      if (/^[\s\u2500-\u257f]*$/.test(l)) return "";
      return l.replace(/^\s*[\u2502\u2503]\s?/, "").replace(/\s?[\u2502\u2503]$/, "").replace(/\s+$/, "");
    });
    // Runs of blank lines (a TUI's empty frame) fold to one.
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      if (!lines[i] && out.length && !out[out.length - 1]) continue;
      out.push(lines[i]);
    }
    while (out.length && !out[out.length - 1]) out.pop();
    return out;
  }

  // Inline markdown, built as DOM (never innerHTML: this is the agent's
  // text): `code` and **bold**.
  function readerInline(el, text) {
    var re = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g, last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
      var span = document.createElement(m[0][0] === "`" ? "code" : "strong");
      span.textContent = m[0][0] === "`" ? m[0].slice(1, -1) : m[0].slice(2, -2);
      el.appendChild(span);
      last = m.index + m[0].length;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }
  // A message's markdown, light: fenced code keeps its shape (a block that
  // scrolls sideways), a pipe table is a real table (scrolling sideways in
  // its own box), headings and list items get their own lines, everything
  // else wraps as prose.
  function readerMarkdown(box, text) {
    var lines = String(text).split("\n"), para = [];
    var tR = typeof RD !== "undefined" ? RD : (typeof MindFlockReader !== "undefined" ? MindFlockReader : null);
    function flush() {
      if (!para.length) return;
      var p = document.createElement("p");
      readerInline(p, para.join("\n"));
      box.appendChild(p);
      para = [];
    }
    function pre(rows, cls) {
      var el = document.createElement("pre");
      el.className = cls;
      el.textContent = rows.join("\n");
      box.appendChild(el);
    }
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i];
      if (/^\s*```/.test(ln)) {
        flush();
        var code = [];
        for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
        pre(code, "rd-code");
        continue;
      }
      // A GitHub-style pipe table (mobile-reader.js parseTable): a real
      // <table> that scrolls sideways in its own box. Anything that is not
      // a table a person could read as one stays the monospace block below.
      var tEnd = tR && tR.tableAt ? tR.tableAt(lines, i) : -1;
      var tbl = tEnd > i ? tR.parseTable(lines.slice(i, tEnd)) : null;
      if (tbl) {
        flush();
        tR.renderTable(box, tbl, readerInline);
        i = tEnd - 1;
        continue;
      }
      if (/^\s*\|.*\|\s*$/.test(ln)) {
        flush();
        var rows = [ln];
        while (i + 1 < lines.length && /^\s*\|.*\|\s*$/.test(lines[i + 1])) rows.push(lines[++i]);
        pre(rows, "rd-code");
        continue;
      }
      if (!ln.trim()) { flush(); continue; }
      var h = /^(#{1,6})\s+(.*)$/.exec(ln);
      if (h) {
        flush();
        var hd = document.createElement("div");
        hd.className = "rd-h";
        readerInline(hd, h[2]);
        box.appendChild(hd);
        continue;
      }
      var li = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(ln);
      if (li) {
        flush();
        var item = document.createElement("div");
        item.className = "rd-li";
        item.style.paddingLeft = (1.2 + Math.min(4, Math.floor(li[1].length / 2)) * 1.1) + "em";
        var mark = document.createElement("span");
        mark.className = "rd-mark";
        mark.textContent = /^\d/.test(li[2]) ? li[2] : "•";
        item.appendChild(mark);
        readerInline(item, li[3]);
        box.appendChild(item);
        continue;
      }
      para.push(ln);
    }
    flush();
  }

  var READER_BANNER = /^\s*[*\u273b\u2733]\s+(Welcome to\s+)?Claude Code\b/;
  var READER_YOU = /^\s*[>\u276f]\s+/;
  var READER_SAID = /^\s*\u25cf\s+/;
  function readerRender(text) {
    var turns = readerTurns(text);
    var items = turns || readerPlainLines(text);
    var prose = !turns && reader.embedded && reader.pane === "agent" && typeof flock !== "undefined" && flock.on;
    if (prose) items = FL.chatLines(items);
    var page = turns ? READER_TURNS : READER_LINES;
    // `from` is fixed when the reader opens (and moved only by "Show
    // earlier"): new output appends below, so what is above never shifts
    // under a reader who scrolled up.
    if (prose) {
      // Chat reads a screen that redraws: its lines are not stable indexes,
      // so the window is counted from the end (the newest line is always the
      // last shown, and nothing above it can come from later in the list).
      if (reader.from < 0 || !reader.back) reader.back = page;
      reader.from = Math.max(0, items.length - reader.back);
    } else if (reader.from < 0 || reader.from > items.length) reader.from = Math.max(0, items.length - page);
    var frag = document.createDocumentFragment();
    if (reader.from > 0) {
      var more = document.createElement("button");
      more.type = "button";
      more.className = "rd-more";
      var n = Math.min(page, reader.from);
      more.textContent = "Show " + n + " earlier " + (turns ? (n === 1 ? "message" : "messages") : (n === 1 ? "line" : "lines"));
      more.addEventListener("click", function () {
        var h0 = readerBody.scrollHeight, t0 = readerBody.scrollTop;
        reader.from = Math.max(0, reader.from - page);
        if (prose) reader.back = items.length - reader.from;
        readerRender(reader.text);
        readerBody.scrollTop = t0 + (readerBody.scrollHeight - h0);   // stay on the same line
      });
      frag.appendChild(more);
    }
    if (turns) {
      for (var i = reader.from; i < turns.length; i++) {
        var sec = document.createElement("section");
        var mine = turns[i].who === "User";
        sec.className = "rd-turn " + (mine ? "rd-user" : "rd-agent");
        var who = document.createElement("div");
        who.className = "rd-who";
        who.textContent = mine ? "You" : turns[i].who;
        sec.appendChild(who);
        var body = document.createElement("div");
        body.className = "rd-text";
        readerMarkdown(body, turns[i].text);
        sec.appendChild(body);
        frag.appendChild(sec);
      }
    } else {
      if (prose) {
        // Chat: each paragraph its own block, in the body face. What you
        // typed ("> …") is set apart from what the agent said ("● …"),
        // and the CLI's own banner is not part of the conversation.
        items.slice(reader.from).join("\n").split(/\n\s*\n/).forEach(function (para) {
          if (!para.trim() || READER_BANNER.test(para)) return;
          var you = READER_YOU.test(para), agent = READER_SAID.test(para);
          var pp = document.createElement("div");
          pp.className = "rd-plain rd-prose" + (you ? " rd-you" : agent ? " rd-said" : "");
          pp.textContent = you ? para.replace(READER_YOU, "") : agent ? para.replace(READER_SAID, "") : para;
          frag.appendChild(pp);
        });
      } else {
        var pl = document.createElement("pre");
        pl.className = "rd-plain";
        pl.textContent = items.slice(reader.from).join("\n");
        frag.appendChild(pl);
      }
    }
    if (!items.length) {
      var none = document.createElement("div");
      none.className = "rd-note";
      none.textContent = "Nothing to read yet.";
      frag.appendChild(none);
    }
    if (reader.embedded && typeof flock !== "undefined" && flock.on) {
      if (prose && items.length && !frag.querySelector(".rd-prose")) {
        // Only the CLI's banner so far: say so, with what it was asked.
        var ci = currentInst() || {};
        // Its task as the session holds it (the planner may have reworded
        // what you typed), so no quote marks.
        var asked = String(ci.task || ci.prompt || ci.task_headline || "").trim();
        var nn = document.createElement("div");
        nn.className = "rd-note";
        nn.textContent = (ci.activity === "working" || ci.status === "loading" ? "Starting\u2026" : "Nothing said yet.") +
          (asked ? " Its task: " + flockClip(asked, 120) : "");
        frag.appendChild(nn);
      }
      flockChatFrame(frag);
    }
    readerBody.textContent = "";
    readerBody.appendChild(frag);
  }
  function readerNote(msg) {
    readerBody.textContent = "";
    var el = document.createElement("div");
    el.className = "rd-note";
    el.textContent = msg;
    readerBody.appendChild(el);
  }

  // ---- The structured reader (mobile-reader.js) ----
  // The agent's conversation as rows — what you sent, one collapsed row per
  // run of tool calls (edits open to a compact diff), the checklist, what it
  // said — from GET /conversation (core/transcript_blocks.py), read by byte
  // offset so a refresh fetches only what is new. The flattened text above
  // stays the fallback: an older server without the endpoint (remembered
  // for the page: readerConvOk), a CLI with no decoder (provider ""), a
  // peer's row, or any failure (reader.flat, for this open).
  var RD = window.MindFlockReader || null;
  var readerConvOk = true;
  var READER_ROWS = 80;          // rows drawn on open; "Show earlier" adds more
  var READER_MORE_PAGES = 20;    // /conversation pages read in one refresh at most
  function readerStructured() {
    return !!RD && readerConvOk && reader.pane === "agent" && !reader.flat;
  }
  function readerLive() {
    var ci = instByTitle(reader.title) || {};
    return ci.activity === "working" || ci.activity === "clarify";
  }
  function readerFetchBlocks(title, conv, pages) {
    var url = "/api/instances/" + encodeURIComponent(title) + "/conversation?after=" +
      encodeURIComponent(conv ? conv.offset : 0) + "&conversation=" + encodeURIComponent(conv ? conv.cid : "");
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) {
        if (r.status === 404 && !(j && j.error)) { readerConvOk = false; throw new Error("no endpoint"); }
        if (!r.ok || !j || !Array.isArray(j.blocks)) throw new Error((j && j.error) || ("HTTP " + r.status));
        // No decoder for this CLI (provider ""), or no transcript file yet
        // (no conversation id, nothing read, nothing held): the flat text.
        if (!j.provider) throw new Error("no decoder");
        if (!j.conversation_id && !j.blocks.length && !(conv && conv.blocks.length)) throw new Error("no transcript");
        var next = RD.merge(conv, j);
        if (j.more && pages > 1 && next.offset > (conv ? conv.offset : -1)) return readerFetchBlocks(title, next, pages - 1);
        return next;
      });
    });
  }
  function readerLoadBlocks(first) {
    var seq = ++reader.seq, title = reader.title;
    reader.busy = true;
    readerFetchBlocks(title, reader.conv, READER_MORE_PAGES).then(function (conv) {
      reader.busy = false;
      if (seq !== reader.seq || !reader.open) return;
      var live = readerLive();
      var sig = conv.cid + ":" + conv.blocks.length + ":" + live;
      reader.conv = conv;
      if (!first && sig === reader.convSig) return;
      reader.convSig = sig;
      var stick = first || readerAtBottom(), top = readerBody.scrollTop;
      readerRenderBlocks();
      readerBody.scrollTop = stick ? readerBody.scrollHeight : top;
      if (first) readerPlaceApply();
      readerLatestSync();
    }, function () {
      reader.busy = false;
      if (seq !== reader.seq || !reader.open) return;
      // Rows already on screen: a failed refresh keeps them (the next tick
      // tries again). Nothing yet: the flattened text, for this open.
      if (reader.conv && readerConvOk) return;
      reader.flat = true;
      readerLoad(first);
    });
  }
  function readerRenderBlocks() {
    var conv = reader.conv;
    var rows = RD.rows(conv.blocks, readerLive());
    if (reader.from < 0 || reader.from > rows.length) reader.from = Math.max(0, rows.length - READER_ROWS);
    var frag = document.createDocumentFragment();
    if (reader.from > 0) {
      var more = document.createElement("button");
      more.type = "button";
      more.className = "rd-more";
      var n = Math.min(READER_ROWS, reader.from);
      more.textContent = "Show " + n + " earlier";
      more.addEventListener("click", function () {
        var h0 = readerBody.scrollHeight, t0 = readerBody.scrollTop;
        reader.from = Math.max(0, reader.from - READER_ROWS);
        readerRenderBlocks();
        readerBody.scrollTop = t0 + (readerBody.scrollHeight - h0);   // stay on the same line
      });
      frag.appendChild(more);
    }
    var prov = conv.provider || "";
    RD.render(frag, rows.slice(reader.from), {
      markdown: readerMarkdown,
      open: reader.openWork,
      agent: prov ? prov.charAt(0).toUpperCase() + prov.slice(1) : "Agent",
    });
    if (!rows.length) {
      var none = document.createElement("div");
      none.className = "rd-note";
      none.textContent = "Nothing said yet.";
      frag.appendChild(none);
    }
    if (reader.embedded && typeof flock !== "undefined" && flock.on) flockChatFrame(frag);
    readerBody.textContent = "";
    readerBody.appendChild(frag);
  }

  function readerLoad(first) {
    if (!reader.open || reader.busy) return;
    if (!first) {
      // Never under a selection (a refresh would move the text under it).
      var sel = window.getSelection && window.getSelection();
      if (sel && !sel.isCollapsed && readerBody.contains(sel.anchorNode)) return;
    }
    if (readerStructured()) { readerLoadBlocks(first); return; }
    var seq = ++reader.seq, title = reader.title, pane = reader.pane;
    reader.busy = true;
    fetch("/api/instances/" + encodeURIComponent(title) + "/history?pane=" + pane, { credentials: "same-origin" })
      .then(function (r) {
        return r.text().then(function (t) {
          if (!r.ok) throw new Error(t || ("HTTP " + r.status));
          return t;
        });
      })
      .catch(function (err) {
        var local = readerLocalText();
        if (local.trim()) return local;
        throw err;
      })
      .then(function (text) {
        reader.busy = false;
        if (seq !== reader.seq || !reader.open) return;
        if (!first && text === reader.text) return;
        var stick = first || readerAtBottom(), top = readerBody.scrollTop;
        reader.text = text;
        readerRender(text);
        readerBody.scrollTop = stick ? readerBody.scrollHeight : top;
        if (first) readerPlaceApply();
        readerLatestSync();
      }, function (err) {
        reader.busy = false;
        if (seq !== reader.seq || !reader.open) return;
        if (reader.text == null) readerNote(failLine("Couldn't load this session's text", errText(err, String(err))));
      });
  }

  // Switching sessions closes Chat's reader and opens it on the next one:
  // where each session was being read is kept here (mobile-reader.js
  // keepPlace / openPlace), so coming back to one you had scrolled up in is
  // not a jump to its newest line, and one you were following stays at the
  // bottom. Only what was really drawn is kept (not "Loading…", not a note),
  // and only while it is on screen: kept on every scroll, because going Home
  // hides the reader before it closes, and a hidden box reads scrollTop 0.
  var readerPlaces = {};
  function readerPlaceKeep() {
    if (!reader.open || !reader.embedded || !RD || !RD.keepPlace || !reader.title) return;
    if (reader.dead || (reader.text == null && !reader.conv) || reader.place || !readerBody.clientHeight) return;
    RD.keepPlace(readerPlaces, RD.placeKey(reader.title, reader.pane), {
      atBottom: readerAtBottom(), from: reader.from, back: reader.back, top: readerBody.scrollTop,
    });
  }
  function readerPlaceApply() {
    var p = reader.place;
    reader.place = null;
    if (!p) return;
    readerBody.scrollTop = Math.min(p.top, Math.max(0, readerBody.scrollHeight - readerBody.clientHeight));
    reader.stick = readerAtBottom();
  }
  function readerOpen(embedded) {
    if (!current || reader.open) return;
    reader.open = true;
    reader.embedded = embedded === true;
    reader.title = current;
    reader.pane = tab === "shell" ? "shell" : "agent";
    reader.text = null;
    reader.from = -1;
    reader.back = 0;
    reader.busy = false;
    reader.conv = null;        // the structured reader's blocks (readerLoadBlocks)
    reader.convSig = "";
    reader.flat = false;
    reader.openWork = {};      // the work rows opened, kept across refreshes
    // Chat on a session you left scrolled up: the same rows, and (once they
    // are drawn, readerPlaceApply) the same place in them.
    reader.place = reader.embedded && RD && RD.openPlace ? RD.openPlace(readerPlaces, RD.placeKey(reader.title, reader.pane)) : null;
    if (reader.place) { reader.from = reader.place.from; reader.back = reader.place.back; }
    readerTitleEl.textContent = nameOf(current) + (reader.pane === "shell" ? " · Terminal" : "");
    readerApplySize();
    readerNote("Loading…");
    readerLatestBtn.classList.add("hidden");
    reader.stick = true;
    readerEl.classList.remove("hidden");
    appEl.classList.add("reading");
    smartKeysSync();
    composeEl.blur();
    // The Chat tab of a session with no terminal: its history went with it.
    reader.dead = reader.embedded && typeof flock !== "undefined" ? flockDeadNote(currentInst()) : "";
    if (reader.dead) { readerNote(reader.dead); return; }
    readerLoad(true);
    clearInterval(reader.timer);
    reader.timer = setInterval(function () {
      if (!document.hidden && readerAtBottom()) readerLoad(false);
    }, READER_POLL_MS);
    // Back closes it (Android's back gesture, a browser's Back).
    if (reader.embedded) return;   // the Chat tab: back is the Flock's, not the reader's
    try { history.pushState({ mfReader: true }, ""); reader.history = true; } catch (e) {}
  }
  function readerClose(fromBack) {
    if (!reader.open) return;
    readerPlaceKeep();
    reader.open = false;
    reader.embedded = false;
    reader.seq++;
    clearInterval(reader.timer);
    reader.timer = null;
    clearTimeout(reader.after);
    readerEl.classList.add("hidden");
    appEl.classList.remove("reading");
    readerBody.textContent = "";
    reader.text = null;
    smartKeysSync();
    fitSoon();   // the terminal is back: fit it to the room it has now
    if (reader.history && !fromBack) {
      reader.history = false;
      reader.popping = true;
      try { history.back(); } catch (e) { reader.popping = false; }
    }
    reader.history = false;
  }
  window.addEventListener("popstate", function () {
    if (reader.popping) { reader.popping = false; return; }
    // Another layer's entry (an ask opened over the reader) popped: ours is
    // the one now current, and the reader stays.
    if (!reader.open || !reader.history || (history.state && history.state.mfReader)) return;
    reader.history = false;
    readerClose(true);
  });
  readBtn.addEventListener("click", function () { readerOpen(false); });
  document.getElementById("reader-done").addEventListener("click", function () { readerClose(false); });
  document.getElementById("reader-smaller").addEventListener("click", function () { readerStep(-1); });
  document.getElementById("reader-bigger").addEventListener("click", function () { readerStep(1); });
  readerLatestBtn.addEventListener("click", function () {
    readerBody.scrollTop = readerBody.scrollHeight;
    readerLoad(false);   // and catch up now
  });
  readerBody.addEventListener("scroll", function () {
    reader.stick = readerAtBottom();
    readerPlaceKeep();
    readerLatestSync();
  }, { passive: true });
  // The keyboard coming up (or the compose box growing) shrinks the page from
  // below: a reader at the bottom stays at the bottom, on the newest line.
  if (window.ResizeObserver) {
    new ResizeObserver(function () {
      if (reader.open && reader.stick) readerBody.scrollTop = readerBody.scrollHeight;
      if (reader.open) readerLatestSync();
    }).observe(readerBody);
  }
  // Sent from the compose box while reading: down to the newest line, and
  // read again a beat later, when the agent has the message in its transcript
  // (the 3 s tail carries on from there).
  function readerAfterSend() {
    if (!reader.open) return;
    reader.stick = true;
    readerBody.scrollTop = readerBody.scrollHeight;
    clearTimeout(reader.after);
    reader.after = setTimeout(function () { readerLoad(false); }, 1200);
  }
  document.addEventListener("keydown", function (ev) {
    if (reader.open && ev.key === "Escape" && !ask.open && !reader.embedded) readerClose(false);   // Flock Chat is a tab, not a sheet
  });
  readerSyncBtn();

  applyViewport();
  poll();
  // --- FLOCK: Home of every session, then one session's screen ---------------
  // The page in two screens (docs/web-ui.md "Phone"):
  //   Home     every session in three groups — Needs you, Working, Quiet —
  //            with what each is doing; no terminal attached, and the box at
  //            the bottom starts a new session (composeTarget "new").
  //   Session  one session: ‹ back, its name and state, the ONE next git
  //            step, ⋯, and Chat (the reader) · Agent (the agent's terminal) ·
  //            Terminal (the worktree's shell) · Diff — the desktop pane's names.
  // What is on screen and where typing may go is MindFlockFlock.nav /
  // socketFor / composeTo (mobile-flock.js), applied here; select() stays the
  // one way a session gets on screen, so voice, the ask sheet's "Open the
  // session", a new session's attach and the ?s= link all land right.
  var FLOCK_LAYOUT_STORE = "mf_m_layout";    // "classic" | "flock" (default)
  var FLOCK_VIEW_STORE = "mf_m_view";        // the first tab a session opens on: "chat" | "agent"
  var flockEls = {};

  // Which page: "v1" (the 1.0 Home), "flock" (0.24's Home) or "one" (one
  // session on screen). A link's ?layout= is for this visit; ⋯ → layout is
  // what is remembered.
  function flockMode() {
    var q = new URLSearchParams(location.search).get("layout"), stored = null;
    try { stored = localStorage.getItem(FLOCK_LAYOUT_STORE); } catch (e) {}
    return FL && FL.layoutOf ? FL.layoutOf(q, stored) : "one";
  }
  function flockWanted() { return flockMode() !== "one"; }
  // The 1.0 page's session tabs (OD-76): their order, words and titles.
  var V1_TABS = {
    order: ["agent", "chat", "shell", "diff"],
    words: { agent: "Terminal", chat: "Reader", shell: "Shell", diff: "Diff" },
    titles: {
      agent: "Terminal: the agent's own terminal, live",
      chat: "Reader: the conversation set as text, easier to read on a phone",
      shell: "Shell: a shell in the session's folder",
      diff: "Diff: what changed, as on the desktop's Diff tab",
    },
  };
  // The tab a session opens on. 0.24's page opened on Chat unless the person
  // chose the terminal first; the 1.0 page opens on Terminal unless the
  // person chose the Reader first (OD-76).
  function flockPref() {
    var v = null;
    try { v = localStorage.getItem(FLOCK_VIEW_STORE); } catch (e) {}
    if (flock.v1) return v === "chat" ? "chat" : "agent";
    return v === "agent" ? "agent" : "chat";
  }
  function flockList() {
    return instances.map(function (inst) {
      return { title: inst.title, peer: isPeerRow(inst),
               // Paused still attaches: its Shell works, and the agent socket's
               // 4423 refusal is connect()'s to explain (PAUSED_LINE).
               ready: !isLoading(inst.title) && !inst.workspace_missing,
               gone: !isPeerRow(inst) && inst.activity === "offline" };
    });
  }
  // What you type belongs to the screen you typed it on: each session keeps
  // its own draft, and Home its own, so nothing follows you to another.
  var flockDrafts = {};
  function flockDraftSwap(was, next) {
    var from = was.screen === "session" ? was.current : "";
    var to = next.screen === "session" ? next.current : "";
    if (from === to) return;
    flockDrafts[from || ""] = composeEl.value;
    var toText = flockDrafts[to || ""] || "";
    // A file attached on Home (⋯ › Shared files › Add to message) has no
    // session yet: it goes with you into the one you open. Its chip showed
    // there while its code stayed in Home's draft, so Send sent the words
    // without the file.
    if (!from && to) {
      var moved = flockCarryRefs(flockDrafts[""], toText, Object.keys(hubAttached));
      flockDrafts[""] = moved.from;
      toText = moved.to;
    }
    composeEl.value = toText;
    if (typeof autosizeCompose === "function") autosizeCompose();
    hubRenderChips();   // the chips are this draft's, not the last screen's
  }
  // The attached files' codes (`refs`) that are in `fromText` leave it and
  // join `toText` (once each) → {from, to}.
  function flockCarryRefs(fromText, toText, refs) {
    var from = String(fromText || ""), to = String(toText || "");
    (refs || []).forEach(function (ref) {
      var at = from.toLowerCase().indexOf(String(ref).toLowerCase());
      if (!ref || at < 0) return;
      from = (from.slice(0, at) + from.slice(at + ref.length)).replace(/ {2,}/g, " ");
      if (to.toLowerCase().indexOf(String(ref).toLowerCase()) < 0) to += (to && !/\s$/.test(to) ? " " : "") + ref + " ";
    });
    return { from: from.replace(/^\s+$/, ""), to: to };
  }
  function flockApply(next) {
    if (!flock.on || next === flock.state) return;
    var was = flock.state;
    flockDraftSwap(was, next);
    flock.state = next;
    flockPaint();
    if (was.screen !== next.screen) flockHistory(next.screen);
    else flockAddress();   // another session from the picker: its address
  }

  // select(title) — before the selection moves: the screen follows it.
  function flockFollow(title) {
    if (!flock.on) return;
    if (!title) { flockApply(FL.nav(flock.state, { type: "back" }, flockList())); return; }
    if (flock.state.screen === "session" && flock.state.current === title) return;
    flockApply(FL.nav(flock.state, { type: "open", title: title, pref: flockPref() }, flockList()));
  }
  // select(title) — after: the Chat tab reads the session now on screen.
  function flockSelected(title) {
    if (!flock.on || flock.state.screen !== "session") return;
    flockSeen(title);
    flockBadge();   // "others need you" leaves this one out from the first paint
    flockShipSync(currentInst(), nextAct(currentInst() || {}));
    if (reader.open && reader.embedded && reader.title !== title) readerClose(true);
    flockShowView(flock.state.view);
  }
  // A poll: a session that went away while open sends its screen Home; the
  // ?s= link opens its session once, the first time the list has it.
  function flockPolled() {
    if (!flock.on) return;
    if (!flock.deepDone && deepLink) {
      var t = resolveDeepLink(deepLink, instances.map(function (x) { return x.title; }));
      // The push's No… (/m?s=<title>&no=1): that session's card on the
      // stack with its note sheet open, never a bare No (SPEC §11).
      if (deepNote && flock.v1 && window.MindFlockStack) {
        flock.deepDone = true;
        try { var un = new URL(location.href); un.searchParams.delete("s"); un.searchParams.delete("no"); history.replaceState(history.state, "", un.toString()); } catch (x) {}
        window.MindFlockStack.open({ session: t || deepLink, note: true });
        return;
      }
      if (t && flockRestore) {
        // A reload of a session's own address: its entry is here already.
        flock.deepDone = true;
        flock.history = true;
        select(t);
        if (flockRestore.view && flock.state.screen === "session") flockTab(flockRestore.view);
        return;
      }
      if (t) {
        flock.deepDone = true;
        // A notification's link: the list goes under it, so Back from the
        // session is the list, and only the next Back leaves the page.
        try { history.replaceState(null, "", flockUrl(null)); } catch (x) {}
        select(t);
        return;
      }
      if (selfDevice !== null || deepLink.indexOf("::") < 0) flock.deepDone = true;
    }
    var next = FL.nav(flock.state, { type: "poll" }, flockList());
    if (next !== flock.state) {
      var gone = flock.state.current;
      select(null);
      // What you were typing to it comes Home with you, said plainly.
      var kept = flockDrafts[gone || ""] || "";
      delete flockDrafts[gone || ""];
      if (kept.trim() && !composeEl.value.trim()) {
        composeEl.value = kept;
        if (typeof autosizeCompose === "function") autosizeCompose();
        flockNote(nameOfGone(gone) + " was closed. Your draft is in the box below.", 12000);
      } else flockNote(nameOfGone(gone) + " was closed.");
    }
  }
  function nameOfGone(title) {
    return flockEls.lastNames && flockEls.lastNames[title] || title || "That session";
  }

  // When each session was last on screen here (seconds), for "New".
  var FLOCK_SEEN_STORE = "mf_m_seen";
  function flockSeenMap() {
    try { return JSON.parse(localStorage.getItem(FLOCK_SEEN_STORE) || "{}") || {}; } catch (e) { return {}; }
  }
  function flockSeen(title) {
    if (!title) return;
    var m = flockSeenMap();
    m[title] = Date.now() / 1000;
    var keep = {};
    instances.forEach(function (i) { if (m[i.title]) keep[i.title] = m[i.title]; });
    keep[title] = m[title];
    try { localStorage.setItem(FLOCK_SEEN_STORE, JSON.stringify(keep)); } catch (e) {}
  }

  function flockBack() {
    if (!flock.on || flock.state.screen !== "session") return;
    flockSeen(current);
    var card = flock.fromCard;
    if (flock.history) {
      flock.history = false;
      flock.popping = true;
      // The card goes back on top once this Back has landed (its entry
      // would otherwise be the one the Back takes).
      flock.cardAfterPop = card;
      try { history.back(); } catch (e) { flock.popping = false; flock.cardAfterPop = ""; }
    }
    select(null);
    if (!flock.popping) flockToCard(card);
  }
  // Back from a session opened from a card: the person was at that card, so
  // it is on top again (the stack moves to the next one if it was answered).
  function flockToCard(id) {
    var S = window.MindFlockStack;
    if (!id || !S || typeof S.open !== "function" || (S.isOpen && S.isOpen())) return;
    S.open(id);
  }
  function flockHistory(screen) {
    if (screen === "session" && !flock.history) {
      if (sheetBackPending()) { setTimeout(function () { flockHistory(flock.state.screen); }, 80); return; }
      try { history.pushState(flockEntry(), "", flockUrl(flock.state)); flock.history = true; } catch (e) {}
      return;
    }
    if (screen === "home") flock.history = false;
    flockAddress();
  }
  // Every place on the phone has an address: a session is /m?s=<title>
  // (&tab=<tab> past Chat), the link a notification taps through to; Home
  // and the list are /m. A reload shows what was on screen
  // (docs/qa/1.0-leaving-and-returning.md, rule 5).
  function flockEntry() {
    return { mfFlock: "session", title: flock.state.current, view: flock.state.view };
  }
  function flockUrl(st) {
    var u = new URL(location.href);
    ["s", "no", "tab"].forEach(function (k) { u.searchParams.delete(k); });
    if (st && st.screen === "session" && st.current) {
      u.searchParams.set("s", st.current);
      if (st.view && st.view !== "chat") u.searchParams.set("tab", st.view);
    }
    return u.pathname + u.search + u.hash;
  }
  // Said in place: a tab, or the list after a session went away. Not while
  // a Back of ours is on its way (it lands on the list's own entry), nor
  // over a sheet's entry (the sheet keeps the address it opened on).
  function flockAddress() {
    if (!flock.on || flock.popping) return;
    var st = history.state;
    if (st && (st.mfSheet || st.mfAsk || st.mfReader)) return;
    try {
      var url = flockUrl(flock.state);
      if (url === location.pathname + location.search + location.hash) return;
      // A session's entry left for the list (the session went away) is the
      // list's from now on: Back onto it is not a session to reopen.
      var keep = st && st.mfFlock ? (flock.state.screen === "session" ? flockEntry() : null) : st;
      history.replaceState(keep, "", url);
    } catch (e) {}
  }
  window.addEventListener("popstate", function () {
    if (!flock.on) return;
    if (sheetBackPopstate()) return;   // a sheet's entry: Back closed it
    if (flock.popping) {
      flock.popping = false;
      var after = flock.cardAfterPop;
      flock.cardAfterPop = "";
      flockToCard(after);
      return;
    }
    if (history.state && history.state.mfFlock) {
      // Forward after Back: the entry names its session; open it again.
      var t = history.state.title, v = history.state.view;
      if (flock.state.screen === "home" && t && instByTitle(t)) {
        flock.history = true;
        select(t);
        if (v && flock.state.screen === "session") flockTab(v);
      }
      return;
    }
    if (history.state && (history.state.mfReader || history.state.mfAsk)) return;
    if (flock.state.screen !== "session") return;
    if (typeof ask !== "undefined" && ask.open) return;   // the asking sheet's own back
    flock.history = false;
    var card = flock.fromCard;
    select(null);
    flockToCard(card);
  });

  // A session straight on its Diff tab (the diff hook).
  function flockOpenDiff(t) {
    if (!instByTitle(t)) return;
    select(t);
    if (flock.state.screen === "session" && !isPeerRow(instByTitle(t))) flockTab("diff");
  }

  // The tab bar: Chat is the reader on the agent's conversation; Agent and
  // Terminal are the two terminals; Diff the changes. Behind Chat and Diff the
  // terminal holds no socket (termSocketSync): it attaches again on the way
  // back, the xterm kept.
  function flockTab(v) {
    if (!flock.on) { if (v !== "chat") switchTab(v); return; }
    // A phone that may only answer has no Shell (the gate refuses its socket).
    if (v === "shell" && flock.v1 && !v1MayAct()) return;
    var next = FL.nav(flock.state, { type: "tab", view: v }, flockList());
    if (next === flock.state && flock.state.view !== v) return;   // refused (a peer's Shell / Diff)
    flock.state = next;
    // A tab tap is for this visit (and its address); only Home ⋯ → terminal
    // first is remembered.
    flockShowView(v);
    flockPaint();
    flockAddress();
  }
  function flockShowView(v) {
    if (v === "chat") {
      if (view !== "agent" || tab !== "agent") switchTab("agent");
      if (!reader.open && current) readerOpen(true);
      flockMark();
      return;
    }
    if (reader.open && reader.embedded) readerClose(true);
    if (v !== view) switchTab(v);
    flockMark();
    fitSoon();
  }
  // Paint the tab bar from the Flock's state (the one place the visible tab
  // is decided); switchTab's own toggling is the classic layout's.
  function flockMark() {
    if (!flock.on || flock.state.screen !== "session") return;
    var v = flock.state.view;
    document.querySelectorAll(".tab").forEach(function (b) {
      var on = b.dataset.tab === v;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    appEl.setAttribute("data-view", v);
    smartKeysSync();
    chatStopSync();
    termSocketSync();
  }

  function flockPaint() {
    var st = flock.state;
    appEl.setAttribute("data-screen", st.screen);
    if (typeof voiceStripPaint === "function" && voice.state !== "off") voiceStripPaint();   // Home names voice's session
    if (st.screen === "home") {
      appEl.removeAttribute("data-view");
      chatStopSync(null);
      if (reader.open && reader.embedded) readerClose(true);   // Chat's reader belongs to the session screen
      if (flockEls.toast) flockEls.toast.className = "hidden";
      appEl.classList.remove("fl-dead");
      // The box starts a session from Home: it says so, and its button is Start.
      composeEl.placeholder = voice.state !== "off" ? "New session…" : "Start something new…";
      if (sendBtn) { sendBtn.textContent = "Start"; sendBtn.setAttribute("aria-label", "Start a session"); }
      flockHome(true);
    } else {
      appEl.setAttribute("data-view", st.view);
      if (sendBtn) { sendBtn.textContent = "Send"; sendBtn.setAttribute("aria-label", "Send"); }
      flockPlaceholder(currentInst());
      flockNote("");
    }
    workSync();
  }
  // The 1.0 session page (mobile-work.js, T-092): the session on screen and
  // its Home row (its state), or null on Home, after every poll and screen
  // change.
  function workSync() {
    var W = window.MindFlockWork;
    if (!flock.v1 || !W) return;
    var inst = flock.state.screen === "session" ? currentInst() : null;
    var row = null;
    if (inst) {
      var r = flockRows().filter(function (x) { return x.inst.title === inst.title; })[0];
      row = r ? v1RowOf(r) : null;
    }
    W.session(inst, row);
  }

  // A session screen's status (pushed, push failed, reconnecting…) floats
  // over Chat, Diff and the terminals alike, where it can be read. A failure
  // stays until it is tapped away or another line replaces it.
  var FLOCK_FAIL = /\b(fail|failed|couldn't|could not|error|rejected|refused|denied)\b/i;
  function flockPlainStatus(msg) {
    msg = String(msg || "");
    if (/no origin remote/i.test(msg)) return "Couldn't push: this folder has no remote.";
    msg = msg.replace(/^(push|commit|merge|pr|pull request) failed:\s*/i, function (m, what) {
      return "Couldn't " + (/^pr|pull/i.test(what) ? "open the PR" : what.toLowerCase()) + ": ";
    });
    return msg.charAt(0).toUpperCase() + msg.slice(1);
  }
  function flockToast(msg) {
    var el = flockEls.toast;
    if (!el) return;
    if (!msg) {
      if (!el.classList.contains("fl-toast-fail")) el.classList.add("hidden");
      return;
    }
    var fail = FLOCK_FAIL.test(msg) && msg !== UNREACHABLE;
    el.textContent = flockPlainStatus(msg);
    el.classList.toggle("fl-toast-fail", fail);
    // Just under the header, whatever its height (one row in landscape).
    var bar = document.getElementById("bar");
    if (bar) el.style.top = Math.round(bar.getBoundingClientRect().bottom - appEl.getBoundingClientRect().top + 8) + "px";
    el.classList.remove("hidden");
    el.setAttribute("role", fail ? "alert" : "status");
  }
  function flockOfflineNote() {
    if (flock.state.screen !== "home") return;
    var ago = pollOkAt ? flockAgo(pollOkAt / 1000) : "";
    flockNote(UNREACHABLE + (ago && ago !== "now" ? " Showing what was true " + ago + " ago." : " Showing what was true a moment ago."));
  }
  function flockNote(msg, ms) {
    var el = flockEls.note;
    if (!el) return;
    el.textContent = msg || "";
    el.classList.toggle("hidden", !msg);
    // A passing note floats over the list (it never pushes the cards); a
    // lost server stays in the flow, where it stays until it is back.
    var lost = !!msg && msg.indexOf(UNREACHABLE) === 0;
    el.classList.toggle("fl-toast", !!msg && !lost);
    clearTimeout(flockNote._t);
    if (msg && !lost) flockNote._t = setTimeout(function () { el.classList.add("hidden"); }, ms || 6000);
  }

  // --- the next-step button --------------------------------------------------
  // The header's one button: what the session needs from you when it needs
  // something (the card's verb: Answer, Mark done, Retry, Restart…), else the
  // next git step. The other git steps are always under ⋯.
  function flockShipSync(inst, next) {
    var b = flockEls.ship;
    if (!b) return;
    flockPlaceholder(inst);
    chatStopSync(inst || null);
    b.classList.remove("fl-busy");
    // Offline, held or asleep: the button IS the restart — one tap, then
    // "Restarting…" until the session is back or says why not
    // (restartSession). Here or on another of your devices alike.
    var ro = restartOffer(inst);
    if (ro) {
      b.classList.remove("hidden");
      b.textContent = ro.label;
      b.setAttribute("aria-label", ro.label.replace("…", "") + " " + rowName(inst));
      b.setAttribute("data-act", "restart:" + ro.how);
      b.disabled = !!ro.busy;
      b.classList.toggle("fl-busy", !!ro.busy);
      return;
    }
    var needs = inst && !isPeerRow(inst) ? needsYouKind(inst) : "";
    if (needs && needs !== "ready") {
      b.classList.remove("hidden");
      var verb = flockVerb(inst, needs, sessionState(inst));
      b.textContent = verb;
      b.setAttribute("aria-label", verb.replace("…", "") + " " + rowName(inst));
      b.setAttribute("data-act", "needs:" + needs);
      b.disabled = false;
      return;
    }
    var step = !inst || isPeerRow(inst) ? null : FL.shipStep(inst, next);
    // Mid-turn work is not the next step: commit waits for the agent to stop.
    var busy = inst && (inst.activity === "working" || /^(starting|verifying)$/.test(sessionState(inst).state));
    if (busy) step = null;
    b.classList.toggle("hidden", !step);
    if (!step) { b.removeAttribute("data-act"); return; }
    b.textContent = window.innerWidth < 376 ? step.label.replace(/ (\d+) files?$/, " ($1)") : step.label;   // "Commit (12)": a count of files, not of commits
    b.setAttribute("data-act", step.act);
    b.disabled = gitBusy;
  }
  // The route block in ⋯, in the Flock's words: "Docs review, stop 1 of 2:
  // Look over the new guide", and hints as sentences without dashes.
  var FLOCK_ACT_HINTS = {
    route_done: "You did it. The route goes on.",
    route_skip: "Leave this stop. The route goes on.",
  };
  function flockWaitWords(inst, m) {
    var fl = inst.flight || {};
    var step = fl.step && fl.step.title ? String(fl.step.title).trim() : "";
    var out = {};
    for (var k in m) out[k] = m[k];
    var where = flockRouteWhere(inst);
    if (fl.state === "waiting_you" && step) out.head = flockRouteAt(inst, step);
    else if (fl.state === "paused") out.head = where + ": paused" + (step ? " before " + step : "");
    else if (fl.state === "halted") out.head = where + ": " + flockRouteLine(inst, sessionState(inst));
    if (fl.state === "paused" && fl.reason === "halt point") out.detail = "It stopped where the route said to wait for you.";
    out.acts = (m.acts || []).map(function (a) {
      // An unread stop's answers keep their own words ("recorded as passed
      // by you" is not "You did it").
      var h = routeUnread(fl) ? "" : FLOCK_ACT_HINTS[a.key];
      if (!h) return a;
      var b = {}; for (var j in a) b[j] = a[j];
      b.hint = h;
      return b;
    });
    return out;
  }
  // A ⋯ hint as a sentence: a capital, no dash, a full stop.
  var FLOCK_HINT_WORDS = {
    "its agent works out steps to check its work and does them": "Checks its own work, step by step.",
  };
  function flockHint(h) {
    h = String(h).trim();
    if (FLOCK_HINT_WORDS[h]) return FLOCK_HINT_WORDS[h];
    h = h.replace(/\s+[\u2014\u2013]\s+/g, ". ").replace(/\.\s+([a-z])/g, function (m, c) { return ". " + c.toUpperCase(); });
    h = h.charAt(0).toUpperCase() + h.slice(1);
    return /[.!?)…]$/.test(h) ? h : h + ".";
  }
  // Chat, framed by the session's state: why it stopped at the top (the Home
  // card's line, for a halt, a broken or an offline session), and while the
  // agent works, a quiet "Working…" at the end.
  function flockChatFrame(frag) {
    var inst = currentInst();
    if (!inst) return;
    var r = { inst: inst, ss: sessionState(inst), needs: needsYouKind(inst) };
    if (r.needs === "halted" || r.needs === "broken" || r.needs === "checks" || r.needs === "wait_for_me") {
      var top = document.createElement("div");
      top.className = "rd-status tone-" + r.ss.tone;
      top.textContent = flockLabelOf(inst, r.ss) + ": " + flockLine(r);
      frag.insertBefore(top, frag.firstChild);
    }
    if (r.needs === "asking" && inst.asking) {
      // A waiting dialog is one row with its way to answer, not the CLI's
      // keyboard menu (chatLines leaves that out).
      var wait = document.createElement("div");
      wait.className = "rd-waiting";
      var wt = document.createElement("span");
      var ynd = flockYesNo(flockDialogFor(inst));
      wt.textContent = "Waiting on you: " + flockClip(ynd && ynd.d.command ? String(ynd.d.command) : String(inst.asking.text || "a question"), 90);
      wait.appendChild(wt);
      var wb = document.createElement("button");
      wb.type = "button";
      wb.className = "rd-waiting-go";
      wb.textContent = "Answer";
      wb.addEventListener("click", function () { flockNeeds(inst.title, "asking"); });
      wait.appendChild(wb);
      frag.appendChild(wait);
    }
    if (inst.activity === "working") {
      var w = document.createElement("div");
      w.className = "rd-working";
      var ago = flockAgo(Number(inst.activity_since) || 0);
      w.textContent = "Working" + (ago && ago !== "now" ? " · " + ago : "") + "…";
      frag.appendChild(w);
    }
  }
  // What Chat says for a session with nothing to read, or "" when it has.
  function flockDeadNote(inst) {
    if (!inst || isPeerRow(inst)) return "";
    if (inst.workspace_missing) return "This session's folder is gone. Delete it from ⋯.";
    // Asleep is not gone: its agent was stopped to free memory and your next
    // message wakes it (ASLEEP_LINE), so the box sends as it always does.
    if (inst.sleeping) return "";
    if (inst.activity === "offline")
      return "The agent's terminal is gone. " + (inst.held_offline ? "Start" : "Restart") + " (above) brings it back with its conversation.";
    return "";
  }
  // The box says where it sends: "Message api-auth…", or that it can't yet.
  // Chat that showed a dead session reads again once it is back.
  function flockPlaceholder(inst) {
    if (!flock.on || flock.state.screen !== "session" || !inst) return;
    var dead = flockDeadNote(inst);
    // "Tap Restart to send": the button's own word, said as what to do.
    var want = dead ? (window.innerWidth < 376 ? "" : "Tap ") + (inst.held_offline ? "Start" : "Restart") + (window.innerWidth < 376 ? " first" : " to send")
      : flock.v1 ? (window.innerWidth < 340 ? "Tell it…" : "Tell it something…") : window.innerWidth < 376 ? "Message" : "Message " + rowName(inst) + "…";
    if (composeEl.placeholder !== want) composeEl.placeholder = want;
    appEl.classList.toggle("fl-dead", !!dead);
    var tw = document.getElementById("term-wrap");
    if (tw) { if (dead) tw.setAttribute("data-dead", dead.replace(" (above)", " above")); else tw.removeAttribute("data-dead"); }
    if (reader.open && reader.embedded && reader.dead && !dead && reader.title === inst.title) {
      readerClose(true);
      readerOpen(true);
    }
  }
  function flockShipRun(act, title) {
    if (act && act.indexOf("needs:") === 0) { if (title) flockNeeds(title, act.slice(6)); return; }
    if (act && act.indexOf("restart:") === 0) { if (title) restartSession(title, act.slice(8)); return; }
    if (gitBusy || !title) return;
    switch (act) {
      case "commit": openCommitSheet(); break;
      case "push": confirmPush(title); break;
      case "pr": doMakePr(title); break;
      case "merge": doMerge(false, title); break;
    }
  }
  function flockGitRows(title, inst) {
    // "The next step" is the header's own rule (FL.shipStep): a clean tree
    // has no commit to make, so Commit is never marked next there.
    var st = FL.shipStep(inst, nextAct(inst));
    var next = st ? st.act : null;
    var rows = [
      ["commit", "Commit…", "write a message and commit the changes"],
      ["push", "Push", "send the branch to its remote"],
      ["pr", "Open PR", "open a pull request for the branch"],
      ["merge", "Merge", "merge its pull request"],
    ];
    // A folder with no remote has nowhere to push: say so, don't offer it.
    if (inst && inst.has_origin === false) {
      var off = actRow("Push, Open PR, Merge", "this folder has no remote", function () {}, "act-off");
      off.disabled = true;
      return [rows[0]].map(gitRow).concat([off]);
    }
    return rows.map(gitRow);
    function gitRow(r) {
      var row = actRow(r[1], r[0] === next ? "the next step · " + r[2] : r[2], function () {
        closeActSheet();
        if (title !== current) select(title);
        flockShipRun(r[0], title);
      }, r[0] === next ? "act-next" : "");
      return row;
    }
  }
  // Chat's text size (the reader's A− / A+), on ⋯ so the chat has no
  // buttons floating over its words.
  function flockSizeRow() {
    var row = document.createElement("div");
    row.className = "new-row act-row fl-size-row";
    var l = document.createElement("span");
    l.className = "act-label";
    l.textContent = flock.v1 ? "Reader text" : "Chat text";
    row.appendChild(l);
    var val = document.createElement("span");
    val.className = "act-hint";
    val.textContent = reader.size + " px";
    row.appendChild(val);
    var what = flock.v1 ? "Reader" : "chat";
    [["A−", -1, "Smaller " + what + " text"], ["A+", 1, "Larger " + what + " text"]].forEach(function (d) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "fl-size-btn";
      b.textContent = d[0];
      b.setAttribute("aria-label", d[2]);
      b.addEventListener("click", function () { readerStep(d[1]); val.textContent = reader.size + " px"; });
      row.appendChild(b);
    });
    return row;
  }
  // ⋯ → the page's layout. From the 1.0 Home: Classic layout (0.24's Home,
  // Experimental for one release). From the classic pages: back to the
  // standard one. 0.24's one-session page stays one row away on 0.24's Home.
  function flockLayoutGo(mode, tries) {
    tries = tries || 0;
    // The sheet closed by the same tap (Home ⋯ closes after the row's own
    // handler) gives its history entry back a moment later; a reload started
    // before that pop is cancelled by it (the layout was stored, the page
    // stayed as it was): a tick for the sheet to close, then wait for the
    // pop, as flockLeaveTo does.
    if (!tries) {
      try { localStorage.setItem(FLOCK_LAYOUT_STORE, FL && FL.layoutStored ? FL.layoutStored(mode) : mode); } catch (e) {}
      setTimeout(function () { flockLayoutGo(mode, 1); }, 0);
      return;
    }
    if (sheetBackPending() && tries < 25) { setTimeout(function () { flockLayoutGo(mode, tries + 1); }, 80); return; }
    var u = new URL(location.href);
    u.searchParams.delete("layout");
    location.replace(u.toString());
  }
  function flockLayoutRow() {
    if (flock.on && flock.v1)
      return actRow("Classic layout", "the 0.24 phone page, kept for one release",
        function () { flockLayoutGo("flock"); });
    return actRow("Standard layout", "what needs you first, then every session",
      function () { flockLayoutGo("v1"); });
  }
  function flockOneRow() {
    return actRow("One session at a time", "one session on screen, the others behind its name (the old phone page)",
      function () { flockLayoutGo("one"); });
  }

  // --- Home ----------------------------------------------------------------
  var FLOCK_GROUP_HEAD = { needs: "Needs you", working: "Working", quiet: "Quiet" };
  var FLOCK_QUIET_SHOWN = 5;
  // The pill on a Needs-you card says what pressing it does. An ask opens its
  // question; a route's stop, a halt, a plan or a broken agent opens that
  // session's ⋯, where Done / Retry / Skip / Restart already are; work
  // that is ready opens the session, whose header holds the next git step.
  // A pill that opens a choice ends in "…" (Mark done… opens Done / Skip);
  // the same words at every width.
  var FLOCK_NEEDS_WORDS = {
    asking: "Answer", approval: "Approve", wait_for_me: "Done", halted: "Run it again",
    plan: "Review", broken: "Fix…", checks: "Fix…", behaviors: "Review", ready: "Ship",
  };
  // The session as mobile-flock.js words() reads it: the shared words table
  // (chip + button) for the needs-you states and Offline.
  function flockWordsOf(inst, ss, needs) {
    var fl = inst && inst.flight;
    return FL.words({
      needs: needs, reason: ss.reason || "",
      // A dialog of choices to pick from (asking.select) is a Question.
      dialog: !!(inst && inst.asking && inst.asking.kind === "dialog" && !inst.asking.select),
      offline: ss.state === "offline" && !inst.workspace_missing,
      verifyStop: !!(fl && fl.step && fl.step.kind === "verify"),
      unread: routeUnread(fl),
      checkable: !!(inst && flockToCheck()[inst.title]), state: ss.state,
    });
  }
  // The sessions an open check card is about (mobile-review.js sessions):
  // each one's chip reads "Ready to check", the summary line's "N to check".
  function flockToCheck() {
    var R = window.MindFlockHomeReview, out = {};
    if (R && R.sessions) R.sessions().forEach(function (t) { out[t] = true; });
    // Merged work is never to review: drop what the server follows past the
    // merge (the desktop's readyToCheckOf the same).
    Object.keys(out).forEach(function (t) {
      var i = typeof instByTitle === "function" ? instByTitle(t) : null;
      if (i && typeof pastReviewOf === "function" && pastReviewOf(i)) delete out[t];
    });
    return out;
  }
  // The verb for what a session needs, the same on its card and its header.
  function flockVerb(inst, needs, ss) {
    var w = flockWordsOf(inst, ss, needs);
    // Restart's word is the header's: Start for one held offline after a
    // crash (the desktop's word), Wake for a sleeping one — one session,
    // one word on its card and its screen.
    if (w && w.act === "restart") { var ro = restartOffer(inst); if (ro) return ro.label; }
    if (w) return w.verb;
    if (needs === "ready") { var st = FL.shipStep(inst, nextAct(inst)); if (st) return st.label; }
    return FLOCK_NEEDS_WORDS[needs] || "Open";
  }
  // One short state word per state, for the card, the header and the ⋯ sheet.
  function flockLabelOf(inst, ss) {
    var w = flockWordsOf(inst, ss, needsYouKind(inst));
    if (w) return w.chip;
    if (needsYouKind(inst) === "ready") {
      var st = FL.shipStep(inst, nextAct(inst));
      var READY = { commit: "Ready to commit", push: "Ready to push", pr: "Ready for a PR", merge: "Ready to merge" };
      if (st && READY[st.act]) return READY[st.act];
    }
    return ss.label;
  }
  function flockAgo(sec) {
    if (!(sec > 0)) return "";
    var d = Date.now() / 1000 - sec;
    if (d < 60) return "now";
    if (d < 3600) return Math.floor(d / 60) + "m";
    if (d < 86400) return Math.floor(d / 3600) + "h";
    return Math.floor(d / 86400) + "d";
  }
  // Home's order: what needs you first (the rail's rank), then an Offline
  // session (red, not counted, but the next thing worth a look), then the rest.
  function flockRank(inst) {
    var r = attnRank(inst);
    return r === 9 && sessionState(inst).state === "offline" && !inst.workspace_missing ? 1.5 : r;
  }
  function flockRows() {
    var ranked = instances.slice().sort(function (a, b) { return flockRank(a) - flockRank(b); });
    var own = ranked.filter(function (i) { return !isPeerRow(i); });
    var peers = ranked.filter(function (i) { return isPeerRow(i); });
    var now = Date.now();
    return own.concat(peers).map(function (inst) {
      var ss = sessionState(inst);
      var needs = needsYouKind(inst), state = ss.state;
      // Answered here a moment ago: it is back at work, whatever the last
      // poll said, until the next polls catch up (10 s at most).
      var at = flock.cleared[inst.title];
      if (at && now - at < FLOCK_CLEARED_MS && needs === "asking") { needs = ""; state = "working"; }
      // parent: the session that started it, while it is still listed
      // (Home folds a worker under it: mobile-flock.js fold).
      return { title: inst.title, needs: needs, state: state, inst: inst, ss: ss,
               offline: ss.state === "offline" && !inst.workspace_missing,
               device: inst.device || "", deviceLabel: inst.device ? peerWho(inst) : "",
               parent: inst.parent ? String(inst.parent) : "" };
    });
  }
  // A route stop that waits on you, in Home's words: "Look over the new
  // guide · Docs review, stop 1 of 2". The rail's hint says the same with
  // "press Done", which on Home is the pill.
  // "Docs review · stop 1 of 2": where a route is, for a card's meta line.
  // "Docs review · Step 1 of 2": the desktop's words for where a route is
  // (SPEC "Step N of M"; judge 7 newcomer: the phone said "stop 1 of 2").
  function flockRouteWhere(inst) {
    var fl = inst.flight || {};
    return (fl.plan_name || "Route") + (fl.total ? " · Step\u00a0" + Math.min((Number(fl.cursor) || 0) + 1, fl.total) + "\u00a0of\u00a0" + fl.total : "");
  }
  // …and its stop's name after it, as the desktop's strip says it:
  // "Docs review · Step 1 of 2 · Look over the guide".
  function flockRouteAt(inst, step) {
    return flockRouteWhere(inst) + (step ? " · " + step : "");
  }
  // The card's line for a route that waits on you: the stop's own words, or
  // why it halted, or for a halt point what to do. The route goes in the meta.
  function flockRouteLine(inst, ss) {
    var fl = inst.flight || {};
    var step = fl.step && fl.step.title ? String(fl.step.title).trim() : "";
    if (fl.state === "halted") {
      var why = String(fl.reason || "").trim();
      // A test run's tally reads as people say it; the raw output is in Chat.
      var t = /(\d+) failed,? (\d+) passed/.exec(why);
      if (t) why = t[1] + " of " + (Number(t[1]) + Number(t[2])) + " tests failed";
      return why ? (step ? step + ": " : "") + why : (step ? step + " stopped" : "It stopped");
    }
    if (ss && ss.reason === "flight_paused") return step ? step + " runs when you say so" : "The next stop waits for you";
    // The card must say why Run it again is its answer.
    if (routeUnread(fl)) return String(fl.step.note || "").trim() || (step || "The stop") + " finished but its result could not be read";
    return step || "Its next stop waits on you";
  }
  function flockLine(r) {
    var inst = r.inst;
    if (r.needs === "asking" && inst.asking && inst.asking.text) return String(inst.asking.text);
    if ((r.needs === "wait_for_me" || r.needs === "halted") && inst.flight && inst.flight.id) return flockRouteLine(inst, r.ss);
    if (r.needs === "broken" && flockDeadNote(inst)) return flockDeadNote(inst).replace(" (above)", "").replace(" from ⋯", "");
    if (r.needs && r.ss.hint && r.needs !== "ready") {
      // The state word already says the first half of most hints.
      var h = String(r.ss.hint), lab = String(r.ss.label || "");
      if (lab && h.indexOf(lab) === 0) h = h.slice(lab.length).replace(/^[\s—:-]+/, "");
      return h || flockPurpose(inst) || inst.task_headline || "";
    }
    return flockPurpose(inst) || inst.task_headline || inst.task || r.ss.hint || "";
  }
  // What the session is for, in a line (the row's purpose, when the server
  // sends one: the model's summary or the prompt's own words).
  function flockPurpose(inst) {
    return inst && typeof inst.purpose === "string" ? inst.purpose.trim() : "";
  }
  // Cut in words, not by the box: a card stays the same height whatever the
  // agent wrote, and the whole text is one tap away.
  function flockClip(text, max) {
    text = String(text || "").replace(/\s+/g, " ").trim();
    if (text.length <= max) return text;
    var cut = text.slice(0, max - 1);
    var sp = cut.lastIndexOf(" ");
    return (sp > max * 0.6 ? cut.slice(0, sp) : cut).replace(/[\s,.;:—-]+$/, "") + "…";
  }
  function flockMeta(inst, needs, compact) {
    var bits = [];
    var fl = inst.flight;
    var ago = flockAgo(Number(inst.activity_since) || 0);
    if (ago && ago !== "now" && !compact) bits.push(ago + " ago");   // "just now" on every card says nothing
    var routeSaid = (needs === "wait_for_me" || needs === "halted") && fl && fl.id;
    if (routeSaid) bits.push(flockRouteWhere(inst));
    // A one-line row is its purpose: a route glued on after it is noise (the
    // session's own screen says where its route is).
    if (fl && fl.id && fl.state !== "done" && !routeSaid && !compact) {
      var stepName = fl.step && fl.step.title ? String(fl.step.title) : "";
      bits.push(flockRouteAt(inst, stepName));
    }
    var ds = inst.diff_stat || {};
    var un = ds.uncommitted || {};
    var add = Number(un.additions) || 0, del = Number(un.deletions) || 0;
    // One unbreakable count: "+4 −0" never splits across lines.
    if (add || del) bits.push("+" + add + "\u00a0\u2212" + del + (compact ? "" : " uncommitted"));
    else if ((Number(ds.additions) || 0) || (Number(ds.deletions) || 0)) bits.push("+" + (Number(ds.additions) || 0) + "\u00a0\u2212" + (Number(ds.deletions) || 0));
    var where = inst.device ? peerWho(inst) : (inst.repo || inst.folder_label || "");
    if (where && !compact) bits.push(where);
    return bits.join("  ·  ");
  }
  // The card's state word, short: the line under it carries the detail.
  function flockLabel(r) { return flockLabelOf(r.inst, r.ss); }
  function flockCard(r, seen, slim) {
    var inst = r.inst, ss = r.ss;
    var isNew = FL.fresh(r, Number(inst.activity_since) || 0, seen && seen[inst.title]);
    // Working and Quiet are rows to glance down: name and state on one line,
    // then a short line of what it is on with its route and change count.
    // Needs-you cards after the first are the same two lines, with their pill:
    // the first is the one to do now, in full.
    var compact = !r.needs || !!slim;
    // A compact card with a button (a needs-you card after the first, an
    // Offline one): the button sits on the name's row, small, so what it
    // waits on gets the whole width below, two lines of it.
    var actTop = compact && !!(r.needs || r.offline);
    var card = document.createElement("div");
    card.className = "fl-card tone-" + ss.tone + (r.needs ? " fl-needs" : "") + (compact ? " fl-compact" : "") + (isPeerRow(inst) ? " fl-peer" : "") +
      (isNew ? " fl-fresh" : "") + (actTop ? " fl-act-top" : "") + (r.needs && compact ? " fl-why2" : "");
    card.setAttribute("data-title", inst.title);
    var main = document.createElement("button");
    main.type = "button";
    main.className = "fl-main";
    // Read whole: name, state, the question or line, then the meta.
    card.appendChild(main);
    var dot = document.createElement("span");
    dot.className = "dot tone-" + ss.tone + " st-" + ss.state;
    dot.setAttribute("aria-hidden", "true");
    main.appendChild(dot);
    var body = document.createElement("span");
    body.className = "fl-body";
    var top = document.createElement("span");
    top.className = "fl-top";
    var name = document.createElement("span");
    name.className = "fl-name";
    name.textContent = rowName(inst);
    top.appendChild(name);
    body.appendChild(top);
    // The chip on the name's line, on every card (one chip, the words table).
    var state = document.createElement("span");
    state.className = "fl-state";
    state.textContent = flockLabel(r);
    top.appendChild(state);
    if (isNew) {
      var nw = document.createElement("span");
      nw.className = "fl-new";
      nw.textContent = compact ? "New" : "New since you looked";
      top.appendChild(nw);
    }
    // A needs-you card: what the session is for (its purpose), then what it
    // waits on (the question, the stop, why it halted), then on another
    // device which one (flockDeviceTag). Working and Quiet: one short line.
    var line;
    if (r.needs) {
      var said = FL.lines({ needs: r.needs, offline: r.offline, purpose: flockPurpose(inst), headline: inst.task_headline, why: flockLine(r) });
      if (said.purpose) {
        var pp = document.createElement("span");
        pp.className = "fl-purpose";
        pp.textContent = flockClip(said.purpose, 140);
        body.appendChild(pp);
      }
      line = flockClip(said.why, compact ? 110 : 200);
    } else line = flockClip(flockLine(r), 44);
    if (line) {
      var l = document.createElement("span");
      l.className = "fl-line" + (r.needs ? " fl-why" : "") + (r.needs === "asking" ? " fl-ask" : "");
      l.textContent = line;
      body.appendChild(l);
    }
    var meta = r.needs && compact ? "" : flockMeta(inst, r.needs, compact);
    if (meta && compact && line) {
      // one row under the name: what it is on · its route · its changes
      body.lastChild.textContent = line + "  \u00b7  " + meta;
    } else if (meta) {
      var m = document.createElement("span");
      m.className = "fl-meta";
      m.textContent = meta;
      body.appendChild(m);
    }
    main.appendChild(body);
    // A permission prompt has its two buttons on every card, the first and
    // the ones after it (smaller there, the command still shown).
    var yn = r.needs === "asking" ? flockYesNo(flockDialogFor(inst)) : null;
    if (yn) {
      // A permission answers itself on Home: what it would run, then Yes in
      // one tap; No… opens the sheet (a reason, "don't ask again").
      if (yn.d.command) {
        var cmd = document.createElement("code");
        cmd.className = "fl-cmd";
        cmd.textContent = flockClip(String(yn.d.command), 140);
        body.insertBefore(cmd, body.querySelector(".fl-meta"));
      }
      card.classList.add("fl-has-yn");
      card.classList.remove("fl-act-top");
      var row = document.createElement("div");
      row.className = "fl-yn" + (compact ? " fl-yn-sm" : "");
      var yes = document.createElement("button");
      yes.type = "button";
      yes.className = "fl-go fl-yes" + (compact ? " fl-go-sm" : "");
      // The card's own words (askPairWords), No at the left and Yes at the
      // right, the only filled one: the same card as the desktop's.
      var pw = askPairWords(yn.d);
      // Each says what it does, as every other card's two buttons do.
      var twoLines = function (el, label, does) {
        var lab = document.createElement("span");
        lab.className = "fl-go-label";
        lab.textContent = label;
        el.appendChild(lab);
        el.title = does;
        if (compact) return;
        var sub = document.createElement("span");
        sub.className = "fl-go-does";
        sub.textContent = does;
        el.appendChild(sub);
        el.title = does;
      };
      twoLines(yes, pw.yes, pw.yesDoes);
      yes.setAttribute("aria-label", pw.yes + ": " + rowName(inst) + " may " + flockClip(String(yn.d.command || inst.asking.text || "go ahead"), 80));
      yes.addEventListener("click", function () { flockAnswerYes(inst.title, yn, yes); });
      var no = document.createElement("button");
      no.type = "button";
      no.className = "fl-go fl-no" + (compact ? " fl-go-sm" : "");
      // The same No as the sheet's, in the same words: it answers No, then
      // asks why. (A tap on the card opens every other answer.)
      twoLines(no, "\u270e " + pw.no, pw.noDoes);
      no.setAttribute("aria-label", pw.no.replace("\u2026", "") + ": " + rowName(inst) + ". " + pw.noDoes);
      no.addEventListener("click", function () { flockAnswerNo(inst.title, yn); });
      row.appendChild(no);
      row.appendChild(yes);
      card.appendChild(row);
    } else if (r.needs || r.offline) {
      // Every other kind: the same two buttons, No at the left and Yes at
      // the right, each saying what it does (mobile-flock.js pair). A kind
      // with one answer (a question to open, a Verify to read) has one.
      var pr = flockLeft(inst) ? null : flockPairOf(r);
      if (pr && pr.no) {
        card.classList.remove("fl-act-top");
        card.classList.add("fl-has-yn");
        var row2 = document.createElement("div");
        row2.className = "fl-yn" + (compact ? " fl-yn-sm" : "");
        row2.appendChild(flockPairBtn(inst, r, pr.no, false, compact));
        row2.appendChild(flockPairBtn(inst, r, pr.yes, true, compact));
        card.appendChild(row2);
      } else if (pr) {
        var go = flockPairBtn(inst, r, pr.yes, true, true);
        go.className = "fl-go" + (actTop ? " fl-go-sm" : "");
        card.appendChild(go);
      } else card.classList.remove("fl-act-top");
    }
    flockPress(main, inst.title, r.needs);
    return card;
  }

  // --- the two buttons of every other card ------------------------------------
  // What this card's Yes and No are (mobile-flock.js pair), in the browser's
  // word set.
  function flockPairOf(r) {
    var inst = r.inst, ss = r.ss, fl = rowFlight(inst);
    var set = "friendly";
    try { set = localStorage.getItem("mf-card-words") || "friendly"; } catch (x) {}
    var st = r.needs === "ready" ? FL.shipStep(inst, nextAct(inst)) : null;
    var ro = r.offline ? restartOffer(inst) : null;
    if (r.offline && !r.needs && (!ro || ro.busy)) return ro ? { yes: { label: ro.label, does: "", act: "restart" }, no: null } : null;
    return FL.pair({
      needs: r.needs, reason: ss.reason || "", offline: r.offline,
      verifyStop: !!(fl && fl.step && fl.step.kind === "verify"),
      unread: routeUnread(fl),
      canFix: !!(fl && fl.step && !fl.step.gap && !remoteRoute(inst)),
      gap: fl && fl.step && fl.step.gap ? String(fl.step.gap.kind || "") : "",
      restart: ro ? ro.label : "",
      ship: st ? st.label : "", shipAct: st ? st.act : "",
    }, set);
  }
  function flockPairBtn(inst, r, b, yes, small) {
    var el = document.createElement("button");
    el.type = "button";
    el.className = "fl-go " + (yes ? "fl-yes" : "fl-no") + (small ? " fl-go-sm" : "");
    el.setAttribute("data-act", b.act);
    var lab = document.createElement("span");
    lab.className = "fl-go-label";
    lab.textContent = (!yes && /\u2026$/.test(b.label) && b.act === "say" ? "\u270e " : "") + b.label;
    el.appendChild(lab);
    if (b.does && !small) {
      var does = document.createElement("span");
      does.className = "fl-go-does";
      does.textContent = b.does;
      el.appendChild(does);
    }
    el.title = b.does || "";
    el.setAttribute("aria-label", b.label.replace("\u2026", "") + ": " + rowName(inst) + (b.does ? ". " + b.does : ""));
    el.addEventListener("click", function () { flockPairRun(inst.title, r.needs, b, el); });
    return el;
  }
  // "Leave it": the buttons go from this card, in this browser, until the
  // session's state changes (the same rule as the desktop's Leave it).
  var FLOCK_LEFT_KEY = "mf-phone-left";
  function flockLeftMap() {
    try { return JSON.parse(localStorage.getItem(FLOCK_LEFT_KEY) || "{}") || {}; } catch (x) { return {}; }
  }
  function flockLeftMark(inst) { return String(inst.activity_since || 0) + "|" + (sessionState(inst).reason || sessionState(inst).state || ""); }
  function flockLeft(inst) { return flockLeftMap()[inst.title] === flockLeftMark(inst); }
  // A note to the agent from a card's No: nothing is sent without words.
  function flockSay(title, head, detail) {
    var name = nameOf(title);
    askSheet(head, detail, "Send", function (note) {
      note = String(note || "").trim();
      if (!note) { flashStatus("Nothing sent. Say why first."); return; }
      postFor(title, "send", { text: note }).then(function (j) {
        flashStatus(j && j.queued ? "Queued for " + name : "Sent to " + name);
        setTimeout(poll, 600);
      }).catch(function (err) { flashStatus("Couldn't send to " + name + ": " + err.message); });
    }, { placeholder: "What should it know?", label: "Your note to " + name });
  }
  function flockPairRun(title, needs, b, btn) {
    var inst = instByTitle(title);
    if (!inst || btn.disabled) return;
    var name = nameOf(title);
    var KEY = { done: "route_done", carry_on: "route_resume", retry: "route_retry", fix: "route_fix", skip: "route_skip",
                verify_yes: "verify_yes", verify_no: "verify_no", verify_fix: "verify_fix" };
    if (KEY[b.act]) {
      waitAct(title, KEY[b.act]);
      if (b.act !== "verify_no") flockBusy(title, b.label);
      return;
    }
    if (b.act === "restart") {
      var ro = restartOffer(inst);
      if (ro && !ro.busy) { restartSession(title, ro.how); flockBusy(title, ro.label); }
      return;
    }
    if (b.act === "checks_fix") {
      var pre = sessionState(inst).reason === "precommit_failed";
      btn.disabled = true;
      postFor(title, "send", { text: "The " + (pre ? "pre-commit" : "checks") + " failed. Find out why, fix it, and run " + (pre ? "the commit" : "the checks") + " again." })
        .then(function () { flashStatus("Asked " + name + " to fix it"); flockBusy(title, b.label); setTimeout(poll, 600); })
        .catch(function (err) { btn.disabled = false; flashStatus("Couldn't ask " + name + ": " + err.message); });
      return;
    }
    if (b.act === "leave") {
      var m = flockLeftMap();
      m[title] = flockLeftMark(inst);
      try { localStorage.setItem(FLOCK_LEFT_KEY, JSON.stringify(m)); } catch (x) {}
      flockHome(true);
      return;
    }
    if (b.act === "say") {
      flockSay(title, b.label.replace("\u2026", "") + ": what should " + name + " know?", b.does + ". Nothing is sent without words.");
      return;
    }
    // "More answers…": the sheet with every answer, never the one-tap act.
    if (b.act === "sheet") { openActSheet(title, true); return; }
    // answer, open, ship: what the card's one button always did.
    flockNeeds(title, needs);
  }

  // --- a permission's Yes, on its card -------------------------------------
  // The card reads the prompt's options once per ask (GET /dialog?quiet=1):
  // with a plain Yes and No it shows them; anything richer keeps Answer.
  var flockDialogs = {};
  function flockDialogFor(inst) {
    var a = inst && inst.asking;
    if (!a || a.kind !== "dialog") return null;
    // The row already carries the prompt it is asking (the same read the
    // desktop's cards use): the two buttons are there with the card, with
    // no request of their own.
    if (a.dialog && a.dialog.parsed && a.dialog.id && String(a.dialog.id) === String(a.dialog_id || "")) return a.dialog;
    var key = [a.ts || 0, a.dialog_id || "", a.text || ""].join("|");
    var c = flockDialogs[inst.title];
    if (c && c.key === key) return c.d;
    flockDialogs[inst.title] = { key: key, d: null };
    var title = inst.title;
    fetch("/api/instances/" + encodeURIComponent(title) + "/dialog?quiet=1")
      .then(function (r) { return r.ok && r.status !== 204 ? r.json() : false; })
      .catch(function () { return false; })
      .then(function (d) {
        var c2 = flockDialogs[title];
        if (!c2 || c2.key !== key) return;
        c2.d = d && typeof d === "object" ? d : false;
        if (flock.state.screen === "home") flockHome(true);
      });
    return null;
  }
  function flockYesNo(d) {
    if (!d || !d.id || !d.parsed || askIsSelect(d)) return null;
    var opts = d.options || [];
    var yes = opts.filter(function (o) { return o.kind === "yes"; })[0];
    var no = opts.filter(function (o) { return o.kind === "no"; })[0];
    return yes && no ? { d: d, yes: yes, no: no } : null;
  }
  // Yes, at the tap: the card checks off and leaves Needs you now; the
  // answer follows. One that fails brings the card back and says why.
  function flockAnswerYes(title, yn, btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    var e = ask.all.filter(function (q) { return q.title === title; })[0];
    if (e) ask.answered[e.key] = true;
    flockCleared(title, true);
    askPostAnswer(title, { keys: askOptKeys(yn.yes), dialog_id: String(yn.d.id), by: "user" }).then(function (x) {
      if (x.r.ok || (x.r.status === 409 && x.j.dialog_answered)) {
        voiceDialogAnswered(title, yn.d.id);
        flashStatus(nameOf(title) + ": answered Yes");
        if (e && ask.open && ask.entry && ask.entry.key === e.key) askAdvance();
        return;
      }
      // Not answered: the card is back, as it was.
      flockUncleared(title);
      if (e) delete ask.answered[e.key];
      delete flockDialogs[title];
      // The prompt moved on, or no answer came back: the sheet shows what is true now.
      if (x.r.status === 409) { askOpenFor(title, "row"); return; }
      flockNote(failLine("Couldn't answer " + nameOf(title), x.j.error || (x.r.status ? "HTTP " + x.r.status : UNREACHABLE)));
    });
  }
  // No, from the card: the sheet's own No (askWhyStart). The sheet asks why
  // first; No is sent with the reason, or by "Send No without a reason". A prompt that changed since the card was
  // drawn is shown as it is now, unanswered.
  function flockAnswerNo(title, yn) {
    if (!askOpenFor(title, "row")) { flockNeeds(title, "asking"); return; }
    var go = function (tries) {
      if (!ask.open || !ask.entry || ask.entry.title !== title || ask.busy) return;
      var d = ask.dialog;
      if (d && typeof d === "object") {
        var p = String(d.id) === String(yn.d.id) ? askYesNoPair(d) : null;
        if (p) askWhyStart(p.no);
        return;
      }
      if (d === null && tries < 40) setTimeout(function () { go(tries + 1); }, 50);   // still being read
    };
    go(0);
  }
  // A Needs-you card's pill: answer it from Home where the page already can.
  // Done, Carry on, Retry and Restart do just that, in one tap (no ellipsis,
  // no sheet); the rest open the sheet focused on what it needs.
  function flockNeeds(title, needs) {
    var inst = instByTitle(title);
    var w = inst ? flockWordsOf(inst, sessionState(inst), needs) : null;
    var KEY = { done: "route_done", carry_on: "route_resume", retry: "route_retry" };
    if (w && KEY[w.act] && rowFlight(inst)) { waitAct(title, KEY[w.act]); flockBusy(title, w.verb); return; }
    if (w && w.act === "restart") {
      var ro = restartOffer(inst);
      if (ro && !ro.busy) { restartSession(title, ro.how); flockBusy(title, ro.label); return; }
      if (ro && ro.busy) return;
    }
    if (w && w.act === "open") { select(title); return; }
    if (needs === "asking" && askOpenFor(title, "row")) return;
    if (needs === "ready") {
      // The pill says the header's step (Push, Open PR…) and does it.
      var st = FL.shipStep(instByTitle(title), nextAct(instByTitle(title)));
      if (title !== current) select(title);
      if (st) flockShipRun(st.act, title);
      return;
    }
    if (needs === "asking") { select(title); return; }
    openActSheet(title, true);
  }
  // A one-tap button, pressed: it shows a check and stays dimmed until the
  // next poll redraws the card with what is true then.
  function flockBusy(title, verb) {
    var card = flockEls.list && flockEls.list.querySelector('.fl-card[data-title="' + cssEscape(title) + '"]');
    // The Yes of a two-button card (its No is dimmed with it), else its one.
    var go = card && (card.querySelector(".fl-yn .fl-yes") || card.querySelector(".fl-go"));
    if (!go) return;
    Array.prototype.forEach.call(card.querySelectorAll(".fl-go"), function (b) { b.disabled = true; });
    go.classList.add("fl-busy");
    go.textContent = verb + " \u2713";
  }
  // The focused sheet's way on: the session itself, or every action.
  function flockFocusRows(title) {
    var open = actRow("Open the session", "", function () { closeActSheet(); select(title); });
    var all = actRow("All actions", "commit, push, close, verify…", function () { actFocus = false; renderActSheet(); });
    return title === current ? [all] : [open, all];
  }
  // Tap: an ask opens its sheet over Home (answer without the terminal);
  // anything else opens the session. Long press: its ⋯.
  function flockPress(card, title, needs) {
    var timer = null, pressed = false, x0 = 0, y0 = 0;
    function cancel() { if (timer) { clearTimeout(timer); timer = null; } }
    card.addEventListener("pointerdown", function (ev) {
      pressed = false; x0 = ev.clientX; y0 = ev.clientY; cancel();
      timer = setTimeout(function () { timer = null; pressed = true; openActSheet(title); }, LONG_PRESS_MS);
    });
    card.addEventListener("pointermove", function (ev) {
      if (Math.abs(ev.clientX - x0) > 10 || Math.abs(ev.clientY - y0) > 10) cancel();
    });
    card.addEventListener("pointerup", cancel);
    card.addEventListener("pointercancel", cancel);
    card.addEventListener("contextmenu", function (ev) {
      ev.preventDefault(); cancel();
      if (!pressed) { pressed = true; openActSheet(title); }
    });
    card.addEventListener("click", function () {
      if (pressed) { pressed = false; return; }
      if (needs === "asking" && askOpenFor(title, "row")) return;
      select(title);
    });
  }

  function flockHome(force) {
    if (window.MindFlockPress && window.MindFlockPress.hold("flock-home", function () { flockHome(force); })) return;
    if (!flock.on || !flockEls.list) return;
    var names = {};
    instances.forEach(function (i) { names[i.title] = rowName(i); });
    flockEls.lastNames = names;
    if (flock.state.screen !== "home" && !force) { flockBadge(); return; }
    if (flockEls.holdUntil && Date.now() < flockEls.holdUntil) return;
    // A Send back note being typed in Ready to check: a redraw would drop the keyboard.
    if (window.MindFlockHomeReview && window.MindFlockHomeReview.holding()) return;
    var rows = flockRows();
    // The header and the tab's badge count every session; the list is the
    // fold (mobile-flock.js fold): Needs you on top, never folded, then each
    // device's other sessions with their workers folded under them.
    var all = FL.home(rows);
    var folds = flockFolds();
    var f = FL.fold(rows, { closed: folds.devices, open: folds.workers });
    var seen = flockSeenMap();
    // To-do, Ready to check, and what needs you that is about no session
    // (otherNeeds: counted and listed with the sessions, so the phone's
    // number is the desktop's), each when its mark moved.
    flockSideReads();
    var others = flockOther.rows;
    var needCount = all.count + others.length;
    if (flock.v1) { flockBadge(all); v1Paint(rows, all, others); return; }
    var sig = rows.map(function (r) {
      return [r.title, r.needs, r.ss.label, flockLabel(r), flockLine(r), flockMeta(r.inst, r.needs), rowName(r.inst),
              flockAgo(Number(r.inst.activity_since) || 0), r.parent, r.device, r.deviceLabel,
              FL.fresh(r, Number(r.inst.activity_since) || 0, seen[r.title]),
              flockDialogs[r.title] && flockDialogs[r.title].d ? "d" : ""].join("\u0001");
    }).join("\u0002") + "|" + listLoaded + "|" + JSON.stringify(folds) + "|" + JSON.stringify(flock.open || {}) + "|" + flockWide() +
      "|" + others.map(function (w) { return [w.key, w.reason, w.text].join("\u0001"); }).join("\u0002");
    flockBadge(all);
    if (sig === flockEls.sig && !force) return;
    flockEls.sig = sig;
    var list = flockEls.list;
    list.textContent = "";
    var intro = listLoaded && all.total && !flock.introDone;
    if (intro) flock.introDone = true;
    list.classList.toggle("fl-intro", !!intro);
    if (flockEls.lastCount != null && needCount < flockEls.lastCount) flockPop(flockEls.sub);
    flockEls.lastCount = listLoaded ? needCount : null;
    flockWideSync();
    // "N quiet" keeps its word (E08); a tap on the line, or its tooltip,
    // breaks it down by each session's own word for experts.
    var quietWhy = listLoaded && all.quiet.length && FL.quietBreakdown ? FL.quietBreakdown(all.quiet) : "";
    if (!quietWhy) flock.quietOpen = false;
    flockEls.sub.title = quietWhy ? all.quiet.length + " quiet: " + quietWhy + " (tap to show)" : "";
    flockEls.sub.textContent = !listLoaded ? "Loading sessions…"
      : !all.total && !others.length ? "No sessions yet"
      : flock.quietOpen ? all.quiet.length + " quiet: " + quietWhy
      : [needCount ? needCount + " need" + (needCount === 1 ? "s" : "") + " you" : "",
         all.working.length ? all.working.length + " working" : "",
         all.quiet.length ? all.quiet.length + " quiet" : ""].filter(Boolean).slice(0, window.innerWidth < 375 && needCount ? 1 : 3).join(" · ");
    // The first count must be the true one: until every session of yours has
    // a known activity (the server's first scan), keep the skeleton (6 s max).
    if (!flockEls.bootAt) flockEls.bootAt = Date.now();
    var settling = listLoaded && !flock.introDone && Date.now() - flockEls.bootAt < 6000 &&
      instances.some(function (i) { return !isPeerRow(i) && !i.activity; });
    if (settling) flockEls.sig = "";
    if (!listLoaded || settling) {
      for (var sk = 0; sk < 3; sk++) {
        var ghost = document.createElement("div");
        ghost.className = "fl-card fl-ghost";
        ghost.setAttribute("aria-hidden", "true");
        ghost.innerHTML = "<i></i><i></i><i></i>";
        list.appendChild(ghost);
      }
      return;
    }
    // To-do and Ready to check: one line at the top, their lists one tap away.
    if (flockEls.digest) { list.appendChild(flockEls.digest); flockDigestPaint(); }
    if (listLoaded && !all.total && !others.length) {
      list.appendChild(flockEmpty());
      return;
    }
    var nth = 0;
    function placed(card) {
      if (intro) card.style.setProperty("--i", String(Math.min(nth++, 8)));
      return card;
    }
    // Landscape (mobile-flock.js layout): a column per device, one line a session.
    if (flockWide()) { flockColumns(rows, list, seen, placed, all); return; }
    // Needs you: every one of them, on every device. No fold reaches here.
    if (!f.needs.length && !others.length) list.appendChild(flockAllClear(all));
    else {
      var needSec = flockSection("needs", FLOCK_GROUP_HEAD.needs, f.needs.length + others.length);
      f.needs.forEach(function (e, k) {
        var card = flockCard(e.row, seen, k > 0);
        if (k === 0) card.classList.add("fl-first");   // the one filled pill: do this first
        if (f.multi && e.row.device) flockDeviceTag(card, e.row);
        needSec.appendChild(flockFamily(e, placed(card), seen));
      });
      others.forEach(function (w) { needSec.appendChild(placed(flockOtherCard(w))); });
      list.appendChild(needSec);
    }
    // The rest. One device: Working, then Quiet. More than one: a header per
    // device (this one first) that folds, saying what is under it.
    if (!f.multi) {
      var only = f.sections[0] || { entries: [] };
      ["working", "quiet"].forEach(function (g) {
        var entries = only.entries.filter(function (e) { return FL.group(e.row) === g; });
        if (!entries.length) return;
        var sec = flockSection(g, FLOCK_GROUP_HEAD[g], entries.length);
        flockEntries(sec, entries, g, seen, placed);
        list.appendChild(sec);
      });
      return;
    }
    f.sections.forEach(function (s) {
      var sec = document.createElement("section");
      sec.className = "fl-group fl-dev-group" + (s.open ? "" : " fl-shut") + (s.needs ? " fl-dev-needs" : "");
      sec.setAttribute("data-device", s.key);
      sec.appendChild(flockDeviceHead(s));
      if (s.open) {
        if (s.entries.length) flockEntries(sec, s.entries, "dev:" + s.key, seen, placed);
        else {
          var none = document.createElement("p");
          none.className = "fl-dev-empty";
          none.textContent = s.needs ? "Each one needs you: they are at the top." : "Nothing here.";
          sec.appendChild(none);
        }
      }
      list.appendChild(sec);
    });
  }
  // No session yet: what MindFlock is, and the way to start one. The 0.24
  // Home and the 1.0 Home say the same.
  function flockEmpty() {
    var empty = document.createElement("div");
    empty.className = "fl-empty";
    // The picture in one breath (docs/vocabulary.md): a plain line for
    // anyone first, then the precise model, quieter, for a programmer.
    // Someone may open the phone before ever seeing the desktop (sweep
    // 2026-12-14: preferred in every group of the usability study, 62 /
    // 72 / 75, over the one line "Nothing running…" it replaces).
    [["fl-empty-lead", "MindFlock runs AI agents for you, several at once."],
     ["", "Tell one what to do in the box below and it starts working. You can answer it, steer it and see its work from this phone."],
     ["fl-empty-more", "Each session is one agent on one task, on its own branch (its own copy of the code)."]].forEach(function (l) {
      var p = document.createElement("p");
      if (l[0]) p.className = l[0];
      p.textContent = l[1];
      empty.appendChild(p);
    });
    var b = document.createElement("button");
    b.type = "button";
    b.className = "fl-empty-go";
    b.textContent = "Start a session";
    b.addEventListener("click", openNewSheet);
    empty.appendChild(b);
    return empty;
  }

  // --- the 1.0 Home (mobile-home.js) ----------------------------------------
  // The same rows as 0.24's Home, handed over as plain words: which group,
  // which state (mobile-flock.js stateOf: the icon and its word), the task
  // line, the route dots. mobile-home.js draws them and reads the count.
  function v1RowOf(r) {
    var inst = r.inst, fl = rowFlight(inst);
    // What its Needs you card decided its line says (judge 8 daily 5):
    // "PR didn't open", "Landed" — never calmer than the card.
    var Home = window.MindFlockHome;
    var card = FL.cardLineOf && Home && Home.decisions ? FL.cardLineOf(Home.decisions(), inst.title) : null;
    // Its piece of work (wave 1.28, mobile-flock.js workSays: the desktop's
    // one rule): merged is not done; its line is the server's, as it is.
    var work = FL.workSays ? FL.workSays(inst) : null;
    var state = FL.stateOf({
      needs: r.needs, reason: r.ss.reason || "", state: r.state, offline: r.offline,
      asleep: !!inst.sleeping, landed: !!inst.pr_merged || inst.stage === "merged",
      checkable: !!flockToCheck()[inst.title], card: card, work: work,
    });
    var workSaid = !!(work && work.line && state === work.state && !r.needs);
    var cardSaid = card && state === card.state && !workSaid;
    // Asleep with work to check (judge 9, finding 3): what Needs you says
    // leads, "asleep" the quieter second word; its Wake stays.
    var asleepSaid = !!inst.sleeping && state !== "asleep" && (cardSaid || state === "review");
    var cardWord = asleepSaid ? (cardSaid ? card.word : "Ready to review") + " · asleep" : cardSaid ? card.word : "";
    if (asleepSaid) cardSaid = true;
    var step = fl && fl.step && fl.step.title ? String(fl.step.title).trim() : "";
    // The desktop bottom bar's rule (mobile-flock.js homeGroup / bucket):
    // Working is what that bar counts as working; a queued or held start,
    // an account's limit and a start under way wait, in their own group.
    var group = FL.homeGroup(r);
    var moveFailed = !!(window.MindFlockComputers && window.MindFlockComputers.failedFor && window.MindFlockComputers.failedFor(inst.title));
    // Its computer did not answer its last ask: what it does now is not
    // known, so no Working; its line says when it was last heard from.
    var quiet = FL.quietRow(inst) && !r.needs;
    if (quiet) state = "idle";
    return {
      title: inst.title,
      group: group,
      state: state,
      quiet: quiet,
      // The icon's label after its word: what it needs from you, or why it
      // stopped. Never a running time.
      detail: workSaid ? flockClip(work.line, 90) : cardSaid ? flockClip(cardWord, 90) : r.needs ? flockClip(flockLine(r), 90) : "",
      // The card's words take the task line's place, as on the desktop's
      // row (rowStatus `line`): what it waits on comes first.
      line: quiet ? FL.heardLine(inst) : workSaid ? flockClip(work.line + (inst.sleeping ? " · asleep" : ""), 90) : cardSaid ? flockClip(cardWord, 90) : flockClip((window.MindFlockComputers && window.MindFlockComputers.lineFor(inst.title)) || flockPurpose(inst) || inst.task_headline || inst.task || "", moveFailed ? 240 : 90),
      // A move or Bring back that failed: the row wraps its whole reason.
      moveFailed: moveFailed,
      dots: FL.dots(fl),
      route: FL.onRoute(fl) ? flockRouteAt(inst, step).replace(/\u00a0/g, " ") : FL.laneWords ? FL.laneWords(inst) : "",
      // On a route now, the desktop's rule: what the Routes pill counts.
      onRoute: FL.onRouteNow ? FL.onRouteNow(inst) : !!(FL.dots(fl) || []).length,
    };
  }
  function v1Paint(rows, all, others) {
    if (window.MindFlockPress && window.MindFlockPress.hold("v1-paint", function () { v1Paint(rows, all, others); })) return;
    var H = window.MindFlockHome;
    if (!H) return;
    H.refresh();
    readIncoming(false);
    // The first count must be the true one (as 0.24's Home): until every
    // session of yours has a known activity, the skeleton (6 s at most).
    if (!flockEls.bootAt) flockEls.bootAt = Date.now();
    var settling = listLoaded && !flock.introDone && Date.now() - flockEls.bootAt < 6000 &&
      instances.some(function (i) { return !isPeerRow(i) && !i.activity; });
    if (listLoaded && !settling) flock.introDone = true;
    var seen = {};
    var v1rows = rows.filter(function (r) { if (seen[r.title]) return false; seen[r.title] = true; return true; }).map(v1RowOf);
    // The Needs you list draws 0.24's cards: a change in any of them paints it again.
    var needsSig = H.view() === "needs" ? rows.filter(function (r) { return r.needs; }).map(function (r) {
      return [r.title, r.needs, flockLabel(r), flockLine(r), rowName(r.inst),
              flockDialogs[r.title] && flockDialogs[r.title].d ? "d" : ""].join("\u0001");
    }).join("\u0002") + "|" + others.map(function (w) { return [w.key, w.reason, w.text].join("\u0001"); }).join("\u0002") : "";
    H.paint({
      loaded: listLoaded, settling: settling, rows: v1rows,
      needsSig: needsSig,
      // The head's counts and its usage read every row, by the desktop's
      // rules (mobile-flock.js fleetCounts, usageTop).
      counts: FL.fleetCounts(instances, window.MindFlockComputers && window.MindFlockComputers.gateNow ? window.MindFlockComputers.gateNow() : null), insts: instances,
    });
  }
  // The Needs you list, until the stack (T-091): 0.24's cards, each with its
  // own answers, and the To-do / Ready to check line above them.
  function flockNeedsInto(box) {
    var rows = flockRows();
    var f = FL.fold(rows, {});
    var seen = flockSeenMap();
    var others = flockOther.rows;
    if (flockEls.todo && flockEls.digestBody && flockEls.todo.parentNode !== flockEls.digestBody) flockEls.digestBody.appendChild(flockEls.todo);
    if (flockEls.digest) { box.appendChild(flockEls.digest); flockDigestPaint(); }
    // An agent that closed is in the server's count (Stopped or failing),
    // so it is here too, with its Restart; 0.24's Home listed it lower down.
    var closed = rows.filter(function (r) { return r.offline && !r.needs; });
    if (!f.needs.length && !others.length && !closed.length) { box.appendChild(flockAllClear(FL.home(rows))); return; }
    f.needs.forEach(function (e, k) {
      var card = flockCard(e.row, seen, k > 0);
      if (k === 0) card.classList.add("fl-first");
      if (f.multi && e.row.device) flockDeviceTag(card, e.row);
      box.appendChild(flockFamily(e, card, seen));
    });
    others.forEach(function (w) { box.appendChild(flockOtherCard(w)); });
    closed.forEach(function (r) { box.appendChild(flockCard(r, seen, true)); });
  }

  // --- landscape: one column per device ------------------------------------
  // The phone turned sideways (mobile-flock.js layout: wider than tall, 560 px
  // or more): each device's sessions in a column of its own, this device
  // first, one line a session (name, chip, purpose). What needs you stays in
  // its device's column, on top, lit, with its button on the row. Workers
  // stay folded under their parent with a count; one that needs you is a row
  // of its own as well (mobile-flock.js columns). The To-do / Ready to check
  // line is in the header and the box to start one is behind its +.
  function flockWide() {
    return FL.layout(window.innerWidth, window.innerHeight) === "columns";
  }
  function flockWideSync() {
    var wide = flockWide();
    appEl.classList.toggle("fl-wide", wide);
    // The summary line's button lives in the header when wide, on top of the
    // list when not; its open lists stay at the top of the list either way.
    var btn = flockEls.digestBtn, head = document.querySelector("#home-bar .home-head");
    if (!btn || !head) return;
    if (wide && btn.parentNode !== head) head.appendChild(btn);
    if (!wide && flockEls.digest && btn.parentNode !== flockEls.digest) flockEls.digest.insertBefore(btn, flockEls.digest.firstChild);
  }
  function flockColumns(rows, list, seen, placed, all) {
    var c = FL.columns(rows, { open: flockFolds().workers });
    var wrap = document.createElement("div");
    wrap.className = "fl-cols" + (c.cols.length > 1 ? " fl-cols-multi" : "");
    if (!all.count) {
      var clear = flockAllClear(all);
      clear.classList.add("fl-clear-row");
      list.appendChild(clear);
    }
    c.cols.forEach(function (col) {
      var sec = document.createElement("section");
      sec.className = "fl-col" + (col.needs ? " fl-dev-needs" : "");
      sec.setAttribute("data-device", col.key);
      // A device with more sessions gets the wider column (mobile-flock.js
      // colWeight: at most 5:3 to a small one, so every purpose reads).
      sec.style.setProperty("--fl-n", String(col.weight));
      var head = document.createElement("h2");
      head.className = "fl-col-head";
      var name = document.createElement("span");
      name.className = "fl-dev-label";
      name.textContent = col.label;
      head.appendChild(name);
      var n = document.createElement("span");
      n.className = "fl-count";
      n.textContent = String(col.total);
      head.appendChild(n);
      if (col.needs) {
        var need = document.createElement("span");
        need.className = "fl-need-mark";
        need.textContent = col.needs + (col.needs === 1 ? " needs you" : " need you");
        head.appendChild(need);
      }
      head.setAttribute("aria-label", col.label + ": " + FL.deviceWords(col));
      sec.appendChild(head);
      var body = document.createElement("div");
      body.className = "fl-col-rows";
      col.entries.forEach(function (e) {
        var row = placed(flockLineRow(e.row, seen));
        // A needs-you worker is its own row: its parent's fold keeps the count.
        body.appendChild(flockFamily(e, row, seen, function (r) { return flockLineRow(r, seen); }));
      });
      if (!col.entries.length) {
        var none = document.createElement("p");
        none.className = "fl-dev-empty";
        none.textContent = "Nothing here.";
        body.appendChild(none);
      }
      sec.appendChild(body);
      wrap.appendChild(sec);
    });
    list.appendChild(wrap);
  }
  // Landscape's row. Quiet (no button): name, chip and purpose on one line,
  // the purpose taking whatever the name and chip leave. Lit (it needs you,
  // or it is Offline: mobile-flock.js lines): name, chip and its button(s)
  // on the first line; the purpose on a line of its own, the full width, up
  // to two lines; then what it waits on (the command you would approve, the
  // question, the stop) on a third. The plain sentence is never the part cut.
  function flockLineRow(r, seen) {
    var inst = r.inst, ss = r.ss;
    // Another device's prompt is answered in its sheet (Answer), as in portrait.
    var yn = r.needs === "asking" && !inst.device && !isPeerRow(inst) ? flockYesNo(flockDialogFor(inst)) : null;
    var cmd = yn && yn.d.command ? String(yn.d.command) : "";
    var said = FL.lines({ needs: r.needs, offline: r.offline, purpose: flockPurpose(inst), headline: inst.task_headline,
                          why: cmd || (r.needs ? flockLine(r) : "") });
    var card = document.createElement("div");
    card.className = "fl-card fl-row tone-" + ss.tone + (r.needs ? " fl-needs" : "") + (r.offline ? " fl-off" : "") +
      (said.lit ? " fl-lit" : "") + (isPeerRow(inst) ? " fl-peer" : "") +
      (FL.fresh(r, Number(inst.activity_since) || 0, seen && seen[inst.title]) ? " fl-fresh" : "");
    card.setAttribute("data-title", inst.title);
    var main = document.createElement("button");
    main.type = "button";
    main.className = "fl-main";
    var body = document.createElement("span");
    body.className = "fl-body";
    var top = document.createElement("span");
    top.className = "fl-top";
    var name = document.createElement("span");
    name.className = "fl-name";
    name.textContent = rowName(inst);
    top.appendChild(name);
    var state = document.createElement("span");
    state.className = "fl-state";
    state.textContent = flockLabel(r);
    top.appendChild(state);
    body.appendChild(top);
    if (said.purpose) {
      var p = document.createElement("span");
      p.className = "fl-purpose";
      p.textContent = said.purpose;
      (said.lit ? body : top).appendChild(p);
    }
    if (yn) card.classList.add("fl-acts2");
    if (said.why) {
      var l = document.createElement(cmd ? "code" : "span");
      l.className = "fl-line fl-why" + (cmd ? " fl-cmd-line" : "");
      l.textContent = flockClip(said.why, 160);
      body.appendChild(l);
    }
    main.appendChild(body);
    main.setAttribute("aria-label", rowName(inst) + ", " + flockLabel(r) + (said.purpose ? ", " + said.purpose : "") + (said.why ? ", " + said.why : ""));
    card.appendChild(main);
    if (yn) {
      var acts = document.createElement("span");
      acts.className = "fl-row-acts";
      var yes = document.createElement("button");
      yes.type = "button";
      yes.className = "fl-go fl-go-sm fl-yes";
      yes.textContent = "Yes";
      yes.setAttribute("aria-label", "Yes, " + rowName(inst) + " may " + flockClip(String(yn.d.command || inst.asking.text || "go ahead"), 80));
      yes.addEventListener("click", function () { flockAnswerYes(inst.title, yn, yes); });
      var no = document.createElement("button");
      no.type = "button";
      no.className = "fl-go fl-go-sm fl-no";
      no.textContent = "No\u2026";
      no.setAttribute("aria-label", "No, or other answers for " + rowName(inst));
      no.addEventListener("click", function () { flockNeeds(inst.title, r.needs); });
      // No at the left, Yes at the right: the card's order everywhere. The
      // row is one line tall, so it keeps the two short words.
      acts.appendChild(no);
      acts.appendChild(yes);
      card.appendChild(acts);
    } else if (r.needs || r.offline) {
      var go = document.createElement("button");
      go.type = "button";
      go.className = "fl-go fl-go-sm";
      var verb = flockVerb(inst, r.needs, ss);
      go.textContent = verb;
      go.setAttribute("aria-label", verb.replace("\u2026", "") + " " + rowName(inst));
      if (said.why) go.title = said.why;
      go.addEventListener("click", function () { flockNeeds(inst.title, r.needs); });
      card.appendChild(go);
    }
    flockPress(main, inst.title, r.needs);
    return card;
  }

  // A group's section and its heading: "WORKING 4".
  function flockSection(g, title, count) {
    var sec = document.createElement("section");
    sec.className = "fl-group fl-g-" + g;
    var head = document.createElement("h2");
    head.className = "fl-head";
    head.textContent = title;
    var c = document.createElement("span");
    c.className = "fl-count";
    c.textContent = String(count);
    head.appendChild(c);
    sec.appendChild(head);
    return sec;
  }
  // A list of families that is long folds after a handful, so the whole
  // flock is a glance: the rest are one tap away. Never used for Needs you.
  function flockEntries(sec, entries, key, seen, placed) {
    var opened = !!(flock.open && flock.open[key]);
    var long = entries.length > FLOCK_QUIET_SHOWN + 1;
    var fold = long && !opened;
    entries.forEach(function (e, k) {
      if (fold && k >= FLOCK_QUIET_SHOWN) return;
      sec.appendChild(flockFamily(e, placed(flockCard(e.row, seen)), seen));
    });
    if (!long) return;
    var more = document.createElement("button");
    more.type = "button";
    more.className = "fl-more";
    more.textContent = opened ? "Show fewer" : "Show " + (entries.length - FLOCK_QUIET_SHOWN) + " more";
    more.addEventListener("click", function () {
      flock.open = flock.open || {};
      flock.open[key] = !opened;
      flockHome(true);
    });
    sec.appendChild(more);
  }

  // --- Home's folds: workers, devices, the summary line ----------------------
  // What the person folded, kept for the next visit: a device header shut
  // (devices[key]) and a parent's workers shown (workers[title]).
  var FLOCK_FOLDS_KEY = "mindflock.mobile.homeFolds";
  function flockFolds() {
    if (flock.folds) return flock.folds;
    var got = null;
    try { got = JSON.parse(window.localStorage.getItem(FLOCK_FOLDS_KEY) || "null"); } catch (e) { got = null; }
    got = got && typeof got === "object" ? got : {};
    flock.folds = {
      devices: got.devices && typeof got.devices === "object" ? got.devices : {},
      workers: got.workers && typeof got.workers === "object" ? got.workers : {},
    };
    return flock.folds;
  }
  function flockFoldSet(kind, key, on) {
    var folds = flockFolds();
    if (on) folds[kind][key] = true; else delete folds[kind][key];
    // A parent that is gone forgets its fold.
    if (kind === "workers" && listLoaded) {
      Object.keys(folds.workers).forEach(function (t) { if (!instByTitle(t)) delete folds.workers[t]; });
    }
    try { window.localStorage.setItem(FLOCK_FOLDS_KEY, JSON.stringify(folds)); } catch (e) { /* private mode: not kept */ }
    flockHome(true);
  }
  // A card and its workers: "3 workers · 1 needs you" under the card opens
  // them. A worker that needs you is in Needs you as well, so a shut fold
  // only ever hides workers that can wait.
  function flockFamily(e, card, seen, make) {
    if (!e.kids || !e.kids.length) return card;
    var fam = document.createElement("div");
    fam.className = "fl-family" + (e.open ? " fl-open" : "") + (e.kidsNeed ? " fl-kids-needs" : "");
    fam.appendChild(card);
    var t = document.createElement("button");
    t.type = "button";
    t.className = "fl-kids";
    t.setAttribute("aria-expanded", e.open ? "true" : "false");
    t.setAttribute("aria-label", (e.open ? "Hide " : "Show ") + FL.kidsWords(e) + ", under " + rowName(e.row.inst));
    var chev = document.createElement("span");
    chev.className = "fl-chev";
    chev.setAttribute("aria-hidden", "true");
    t.appendChild(chev);
    var words = document.createElement("span");
    words.className = "fl-kids-words";
    words.textContent = e.kids.length + (e.kids.length === 1 ? " worker" : " workers");
    t.appendChild(words);
    if (e.kidsNeed) {
      var need = document.createElement("span");
      need.className = "fl-need-mark";
      need.textContent = e.kidsNeed + (e.kidsNeed === 1 ? " needs you" : " need you");
      t.appendChild(need);
    }
    t.addEventListener("click", function () { flockFoldSet("workers", e.row.title, !e.open); });
    fam.appendChild(t);
    if (e.open) {
      var kids = document.createElement("div");
      kids.className = "fl-kids-list";
      e.kids.forEach(function (r) {
        var c = make ? make(r) : flockCard(r, seen, true);
        c.classList.add("fl-kid");
        kids.appendChild(c);
      });
      fam.appendChild(kids);
    }
    return fam;
  }
  // A device's header: its name, how many sessions, how many need you. A tap
  // folds it; folded, it still says all three.
  function flockDeviceHead(s) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "fl-dev-head";
    b.setAttribute("aria-expanded", s.open ? "true" : "false");
    b.setAttribute("aria-label", s.label + ": " + FL.deviceWords(s) + (s.open ? "" : ", folded"));
    var chev = document.createElement("span");
    chev.className = "fl-chev";
    chev.setAttribute("aria-hidden", "true");
    b.appendChild(chev);
    var name = document.createElement("span");
    name.className = "fl-dev-label";
    name.textContent = s.label;
    b.appendChild(name);
    var n = document.createElement("span");
    n.className = "fl-count";
    n.textContent = String(s.total);
    b.appendChild(n);
    if (s.needs) {
      var need = document.createElement("span");
      need.className = "fl-need-mark";
      need.textContent = s.needs + (s.needs === 1 ? " needs you" : " need you");
      b.appendChild(need);
    }
    b.addEventListener("click", function () { flockFoldSet("devices", s.key, s.open); });
    return b;
  }
  // On a Needs you card of another device's session: which device, right
  // after its name, so the line below stays whole for what it waits on (what
  // you would approve). A card without one is on this device.
  function flockDeviceTag(card, r) {
    var tag = document.createElement("span");
    tag.className = "fl-dev-tag";
    tag.textContent = r.deviceLabel || r.device;
    // Its own line, last before the meta, and whole: the name of the device
    // is how you know where to go, so it is never cut to "ethans-ma…".
    var body = card.querySelector(".fl-body");
    if (!body) return;
    var line = document.createElement("span");
    line.className = "fl-dev-line";
    line.appendChild(tag);
    body.insertBefore(line, body.querySelector(".fl-meta"));
  }
  // The summary line: "2 to check · 3 to-dos  • 1 needs you". A tap opens the
  // To-do and Ready to check lists under it. Painted whenever either list
  // changes (their hooks' changed), without redrawing Home.
  function flockDigestPaint() {
    var d = flockEls.digest;
    if (!d) return;
    var c = { you: 0, check: 0, todo: 0 };
    var T = window.MindFlockHomeTodo, R = window.MindFlockHomeReview;
    if (T && T.counts) { var tc = T.counts(); c.you = tc.you; c.todo = tc.open; }
    if (R && R.count) c.check = R.count();
    var dg = FL.digest(c), parts = dg.parts;
    d.classList.toggle("hidden", !parts.length);
    var btn = flockEls.digestBtn, open = !!flock.digestOpen && parts.length > 0;
    btn.classList.toggle("hidden", !parts.length);   // in the header when wide: nothing to say, nothing shown
    btn.textContent = "";
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    var chev = document.createElement("span");
    chev.className = "fl-chev";
    chev.setAttribute("aria-hidden", "true");
    btn.appendChild(chev);
    parts.forEach(function (p, k) {
      if (k) btn.appendChild(document.createTextNode(" · "));
      var s = document.createElement("span");
      s.className = "fl-digest-" + p.key;
      s.textContent = p.text;
      btn.appendChild(s);
    });
    if (dg.mark) {
      var mark = document.createElement("span");
      mark.className = "fl-todo-mark";
      mark.textContent = dg.mark;
      btn.appendChild(mark);
    }
    btn.setAttribute("aria-label", parts.map(function (p) { return p.text; }).concat(dg.mark ? [dg.mark] : []).join(", ") +
      (open ? ", hide the list" : ", show the list"));
    d.classList.toggle("fl-open", open);
    flockEls.digestBody.classList.toggle("hidden", !open);
  }
  // Answered from the phone: the card checks off and leaves, the count ticks
  // down, and the session reads as working until the server says otherwise.
  var FLOCK_CLEARED_MS = 10000;
  // `now`: answered on the card itself (no sheet to close first): the card
  // checks off and folds away from the tap.
  function flockCleared(title, now) {
    flock.cleared[title] = Date.now();
    var card = flockEls.list && flockEls.list.querySelector('.fl-card[data-title="' + cssEscape(title) + '"]');
    if (!card || flock.state.screen !== "home") { flockHome(true); flockBadge(); return; }
    var leave = function (ms) {
      card.style.setProperty("--fl-h", card.offsetHeight + "px");   // fold from its true height
      card.classList.add("fl-leaving");
      setTimeout(function () {
        flockEls.holdUntil = 0;
        if (flock.cleared[title]) flockHome(true);
      }, ms);
    };
    if (now) {
      flockEls.holdUntil = Date.now() + FLOCK_LEAVE_NOW_MS + 40;   // no redraw may cut the exit short
      card.classList.add("fl-leaving-now");
      leave(FLOCK_LEAVE_NOW_MS);
      flockBadge();
      return;
    }
    // The sheet closes first (askAdvance, right after this), then the card
    // checks off where the person can see it.
    flockEls.holdUntil = Date.now() + 760;   // no redraw may cut the exit short
    setTimeout(function () { leave(540); }, 180);
  }
  // How long a card answered at the tap takes to fold away (mobile.css
  // .fl-leaving-now).
  var FLOCK_LEAVE_NOW_MS = 240;
  // The answer did not land: the card is back in Needs you.
  function flockUncleared(title) {
    delete flock.cleared[title];
    flockEls.holdUntil = 0;
    flockHome(true);
    flockBadge();
  }
  function cssEscape(v) { return window.CSS && CSS.escape ? CSS.escape(v) : String(v).replace(/["\\]/g, "\\$&"); }
  function flockPop(el) {
    if (!el) return;
    el.classList.remove("fl-pop");
    void el.offsetWidth;   // restart the animation
    el.classList.add("fl-pop");
  }
  // Nothing needs you: say so, plainly, where the cards were.
  function flockAllClear(h) {
    var box = document.createElement("div");
    box.className = "fl-clear";
    box.innerHTML = '<svg class="fl-ico" viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.7 2.7L16 9.8"/></svg>';
    var t = document.createElement("div");
    t.className = "fl-clear-text";
    var a = document.createElement("strong");
    a.textContent = "Nothing needs you";
    t.appendChild(a);
    var b = document.createElement("span");
    b.textContent = h.working.length ? h.working.length + " working on their own" : "Everything is quiet";
    t.appendChild(b);
    box.appendChild(t);
    return box;
  }
  // --- What needs you that is about no session -------------------------------
  // The desktop's Needs you counts the server's waiting rows about no
  // session (GET /api/outbox): a run that started by itself and failed or
  // never started (`unattended`), a to-do of Your list that waits for your
  // approval or came back to you (`todo`), one of MindFlock's own processes
  // (`helper_memory`). Home listed sessions only, so the phone said 2 where
  // the desktop said 3. `otherNeeds` is the one rule for which rows those
  // are; Home's count, its list and the back badge all add them.
  var OTHER_NEED_KINDS = ["unattended", "todo", "helper_memory"];
  function otherNeeds(waiting) {
    return (Array.isArray(waiting) ? waiting : []).filter(function (w) {
      return !!w && !w.title && OTHER_NEED_KINDS.indexOf(String(w.kind || "")) >= 0;
    });
  }
  function otherNeedWords(w) {
    var u = w.unattended || {};
    if (w.kind === "unattended") return { head: String(w.text || u.name || "A run that started by itself"), sub: String(w.reason || "It did not succeed") };
    if (w.kind === "todo") return { head: String(w.text || "A to-do"), sub: String(w.reason || "Waits on you") };
    return { head: String((w.helper && w.helper.label) || "A MindFlock helper"), sub: String(w.reason || "Holds too much memory — see the desktop") };
  }
  var flockOther = { rows: [], at: 0, busy: false };
  var FLOCK_OTHER_MS = 10000;
  function flockOtherRefresh(force) {
    var M = window.MindFlockMarks;
    if (flockOther.busy) return;
    if (!force && (M ? !M.due("outbox", flockOther.at, FLOCK_OTHER_MS) : Date.now() - flockOther.at < FLOCK_OTHER_MS)) return;
    var under = M ? M.mark("outbox") : undefined;
    flockOther.busy = true;
    fetch("/api/outbox")
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (body) {
        flockOther.busy = false;
        flockOther.at = Date.now();
        if (!body) return;
        if (M) M.saw("outbox", under);
        var next = otherNeeds(body.groups && body.groups.waiting);
        var changed = JSON.stringify(next.map(function (w) { return [w.key, w.reason, w.text]; })) !==
          JSON.stringify(flockOther.rows.map(function (w) { return [w.key, w.reason, w.text]; }));
        flockOther.rows = next;
        if (changed && flock.on && flock.state.screen === "home") flockHome(true);
      });
  }
  // The Home's reads beside the session list, after every poll (flockHome):
  // the To-do list, Ready to check and the outbox's waiting rows, each when
  // its mark moved (window.MindFlockMarks) or on its own clock from a server
  // without marks. mobile-todo.js reads at most every 15 s whatever it is
  // asked, so a moved mark keeps asking it for FLOCK_TODO_CHASE_MS.
  var FLOCK_TODO_CHASE_MS = 20000;
  var flockTodoMark = { seen: undefined, until: 0, at: 0 };
  function flockSideReads() {
    var M = window.MindFlockMarks, T = window.MindFlockHomeTodo;
    if (T) {
      if (!M || !M.on("todo")) T.refresh();
      else if (!document.hidden) {
        var now = Date.now(), m = M.mark("todo");
        if (m !== flockTodoMark.seen) { flockTodoMark.seen = m; flockTodoMark.until = now + FLOCK_TODO_CHASE_MS; }
        if (now < flockTodoMark.until || now - flockTodoMark.at > M.SAFETY_MS) { flockTodoMark.at = now; T.refresh(); }
      }
    }
    if (window.MindFlockHomeReview) window.MindFlockHomeReview.refresh();
    flockOtherRefresh();
  }
  function flockOtherAct(w, what, btn) {
    var u = w.unattended || {};
    if (!u.key) return;
    btn.disabled = true;
    fetch("/api/unattended/" + encodeURIComponent(u.key) + "/" + what, { method: "POST" })
      .then(function (r) { return r.ok; })
      .catch(function () { return false; })
      .then(function (ok) {
        if (!ok) { btn.disabled = false; flockNote("That did not go through. Try again."); return; }
        flockOther.rows = flockOther.rows.filter(function (x) { return x.key !== w.key; });
        flockHome(true);
        flockOtherRefresh(true);
      });
  }
  // One card for a row about no session: what it is, why, and its answers.
  function flockOtherCard(w) {
    var words = otherNeedWords(w), acts = Array.isArray(w.actions) ? w.actions : [];
    var card = document.createElement("div");
    card.className = "fl-card fl-other";
    card.setAttribute("data-other", String(w.key || ""));
    var body = document.createElement("div");
    body.className = "fl-other-body";
    var head = document.createElement("div");
    head.className = "fl-other-head";
    head.textContent = words.head;
    var sub = document.createElement("div");
    sub.className = "fl-other-sub";
    sub.textContent = words.sub;
    body.appendChild(head);
    body.appendChild(sub);
    var row = document.createElement("div");
    row.className = "fl-other-acts";
    function add(label, fn, primary) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "fl-other-btn" + (primary ? " primary" : "");
      b.textContent = label;
      b.addEventListener("click", function () { fn(b); });
      row.appendChild(b);
    }
    if (w.kind === "unattended") {
      if (acts.indexOf("run_now") >= 0) add("Run it now", function (b) { flockOtherAct(w, "run", b); }, true);
      if (acts.indexOf("dismiss") >= 0) add("Dismiss", function (b) { flockOtherAct(w, "dismiss", b); }, false);
    } else if (w.kind === "todo") {
      add("Open your list", function () {
        flock.digestOpen = true;
        flockDigestPaint();
        if (flockEls.digest && flockEls.digest.scrollIntoView) flockEls.digest.scrollIntoView({ block: "start" });
      }, true);
    }
    if (row.childNodes.length) body.appendChild(row);
    card.appendChild(body);
    return card;
  }

  // The back button's badge: how many need you, the server's one count
  // (GET /api/decisions, read by mobile-home.js needsYouCount): the same
  // number as the pill and the block, nothing counted here (T-091).
  function flockBadge() {
    var b = flockEls.badge;
    var H = window.MindFlockHome;
    if (!b || !H) return;
    H.refresh();
    var n = H.needsYouCount(H.decisions()) || 0;
    b.textContent = n ? String(n) : "";
    b.classList.toggle("hidden", !n);
    var back = document.getElementById("back-btn");
    if (back) back.setAttribute("aria-label", "All sessions" + (n ? ", " + n + (n === 1 ? " needs" : " need") + " you" : ""));
    b.title = n ? n + (n === 1 ? " needs" : " need") + " you" : "";
  }

  // Leave the phone page for `url`, once the sheet that was just closed has
  // given its history entry back (sheetBackWatch pops it with history.go a
  // moment after the tap). A navigation started before that pop was
  // cancelled by it: ⋯ › Decisions closed the sheet and stayed on Home.
  function flockLeaveTo(url, tries) {
    tries = tries || 0;
    if (sheetBackPending() && tries < 25) { setTimeout(function () { flockLeaveTo(url, tries + 1); }, 80); return; }
    location.href = url;
  }

  // The 1.0 Home's state id of one session (mobile-flock.js stateOf), "" when
  // it is not listed.
  function v1StateOf(title) {
    var r = flockRows().filter(function (x) { return x.title === title; })[0];
    return r ? v1RowOf(r).state : "";
  }
  // fn(true | false) once this phone's rights are known: true when it may
  // only answer (mobile-work.js reads its row of the Paired phones list).
  function v1AnswerOnly(fn) {
    if (window.MindFlockWork && window.MindFlockWork.whenPhone) window.MindFlockWork.whenPhone(fn);
    else fn(true);
  }
  // Known now: false only when this phone may do more than answer.
  function v1MayAct() {
    return !!(window.MindFlockWork && window.MindFlockWork.answerOnly && window.MindFlockWork.answerOnly() === false);
  }
  // Your list on the phone (T-168, SPEC §12.2 PH4): Home's "list" view holds
  // the To-do group (mobile-todo.js), moved out of the summary line's body.
  function v1ListInto(box) {
    var T = window.MindFlockHomeTodo;
    if (!flockEls.todo || !T) { box.appendChild(Object.assign(document.createElement("p"), { className: "v1-empty", textContent: "Nothing for you to do right now." })); return; }
    box.appendChild(flockEls.todo);
    T.render();
    T.refresh();
    if (flockEls.todo.classList.contains("hidden"))
      box.appendChild(Object.assign(document.createElement("p"), { className: "v1-empty", textContent: "Nothing for you to do right now." }));
  }
  function v1OpenList() {
    if (flock.state.screen !== "home") flockBack();
    if (window.MindFlockHome) window.MindFlockHome.show("list");
  }
  // Home's ⋯: the page-wide things that used to hide in the Sessions sheet.
  // Incoming's arrived count, the desktop's rule (IntakeDialog
  // useIncomingCounts): tickets not in a done column, pull requests and
  // issues, each with no session yet. Read once a minute while Home shows;
  // a source that is not set up answers an error and counts none.
  var incomingArrived = 0, incomingAt = 0, incomingBusy = false;
  var INCOMING_MS = 60000;
  function readIncoming(force) {
    if (incomingBusy || !flock.v1 || document.hidden) return;
    if (!force && Date.now() - incomingAt < INCOMING_MS) return;
    incomingBusy = true;
    var one = function (url, key) {
      return fetch(url).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(function (b) {
        var rows = (b && Array.isArray(b[key])) ? b[key] : [];
        var done = {};
        ((b && b.done_buckets) || []).forEach(function (d) { done[d] = true; });
        return rows.filter(function (r) { return r && !r.has_session && !(r.bucket && done[r.bucket]); }).length;
      });
    };
    Promise.all([one("/api/tickets", "tickets"), one("/api/github/prs", "prs"), one("/api/github/issues", "issues")]).then(function (ns) {
      incomingBusy = false;
      incomingAt = Date.now();
      incomingArrived = ns[0] + ns[1] + ns[2];
      var m = document.getElementById("home-menu");
      if (m) {
        m.classList.toggle("v1-has-dot", incomingArrived > 0);
        m.setAttribute("aria-label", incomingArrived > 0 ? "More: " + incomingArrived + " arrived in Incoming" : "More");
      }
    });
  }

  function flockMenu() {
    var sheet = flockEls.menu;
    var listEl = flockEls.menuList;
    listEl.textContent = "";
    function row(label, hint, run) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "new-row act-row";
      var l = document.createElement("span"); l.className = "act-label"; l.textContent = label; b.appendChild(l);
      if (hint) { var hh = document.createElement("span"); hh.className = "act-hint"; hh.textContent = flockHint(hint); b.appendChild(hh); }
      b.addEventListener("click", function () { closeSheet(sheet); run(); });
      listEl.appendChild(b);
    }
    // ⋯ More (SPEC §11, T-154): the desktop's names, in its order — Your
    // list · Recently closed · Extensions · Reports · Settings — for a phone
    // that may do more than answer (the gate refuses the rest to one that
    // may only answer, the desktop page included). Then the phone's own.
    var mayAct = !flock.v1 || v1MayAct();
    // Your list is the phone's own (Home's "Your list · 9", T-168): every
    // phone reads it (GET /api/todo); only one that may type ticks it.
    if (flock.v1 && window.MindFlockHomeTodo) row("Your list", "what the agents left for you to do", function () { v1OpenList(); });
    // Incoming left the head for Projects (update 3): here, with how many
    // arrived and wait for a start, the same count as the desktop's
    // "Arrived · N"; the ⋯ carries a dot while that is more than none.
    // Not for a phone that may only answer: the gate refuses it the
    // computer's page, as it does Extensions, Numbers and Settings below.
    if (flock.v1 && mayAct) row(incomingArrived ? "Incoming \u00b7 " + incomingArrived : "Incoming",
      incomingArrived ? "tickets and pull requests that arrived and wait for a start, on your computer's page"
        : "tickets and pull requests that arrive by themselves, on your computer's page",
      function () { flockLeaveTo("/#incoming"); });
    if (flock.v1 && mayAct) {
      row("Recently closed", "reopen a session you closed", openRecentSheet);
      row("Extensions", "turn add-ons on or off, on your computer's page", function () { flockLeaveTo("/#settings/extensions"); });
      row("Numbers", "merged, sent back, usage, on your computer's page", function () { flockLeaveTo("/#reports"); });
      row("Settings", "on your computer's page", function () { flockLeaveTo("/#settings"); });
    }
    if (flock.v1) listEl.appendChild(flockSubHead("This phone"));
    if (mayAct) row("New session", "say what you want done; it picks the folder", openNewSheet);
    if (mayAct) row("Shared files", "files and pictures every session can use", openHubSheet);
    if (!flock.v1) row("Recently closed", "reopen a session you closed", openRecentSheet);
    // Needs you on the web app: everything waiting on you, one card at a
    // time. The 1.0 home has its own ("Go through them"), so only the classic
    // layout lists it.
    if (mayAct && !flock.v1) row("Needs you", "everything waiting on you, one card at a time: Yes, No, or say what to do instead", function () {
      flockLeaveTo("/#decisions");
    });
    // A phone that may only answer has no box to talk into and no key bar
    // (core/phone_gate.py refuses voice and saving keys to it): no row.
    if (mayAct) row("Voice", "talk to your sessions, and its settings", voiceSheetOpen);
    if (mayAct && typeof KEYS !== "undefined" && KEYS) row(KEYS_ROW_WORD(), "the key bar on this phone: order, hide, add your own", function () { KEYS.openEditor(); });
    row("Paired phones", flock.v1 && !v1MayAct() ? "each phone's sign-in; this one can sign itself out"
      : "each phone's sign-in: rename it, or sign one out", openPhonesSheet);
    if (flock.v1) {
      // OD-76: sessions open on Terminal; the Reader first is the choice.
      // The line says where they open now and what the Reader is (newcomer
      // judge 3: "Off: sessions open on Terminal" read twice).
      row("Open sessions on the Reader", flockPref() === "chat" ? "now on the Reader; tap to open them on Terminal again" : "now on Terminal; the Reader shows the conversation as plain text", function () {
        try { localStorage.setItem(FLOCK_VIEW_STORE, flockPref() === "chat" ? "agent" : "chat"); } catch (e) {}
      });
    } else {
      row("Open a session's terminal first", flockPref() === "agent" ? "on: sessions open on Agent" : "off: sessions open on Chat", function () {
        try { localStorage.setItem(FLOCK_VIEW_STORE, flockPref() === "agent" ? "chat" : "agent"); } catch (e) {}
      });
    }
    // Page notifications live with the page-wide things now.
    var notify = document.getElementById("ask-notify-row");
    if (notify) listEl.appendChild(notify);
    askNotifyRender();
    // The classic layout is kept for one release, under Experimental (SPEC §11).
    if (flock.v1) listEl.appendChild(flockSubHead("Experimental"));
    var lay = flockLayoutRow();
    lay.addEventListener("click", function () { closeSheet(sheet); });
    listEl.appendChild(lay);
    if (!flock.v1) {
      var one = flockOneRow();
      one.addEventListener("click", function () { closeSheet(sheet); });
      listEl.appendChild(one);
    }
    openSheet(sheet);
  }

  // Swipe in from the left edge of a session's screen: back Home.
  function flockEdgeSwipe() {
    var x0 = -1, y0 = 0;
    document.addEventListener("touchstart", function (ev) {
      if (!flock.on || flock.state.screen !== "session" || ev.touches.length !== 1) { x0 = -1; return; }
      var t = ev.touches[0];
      x0 = t.clientX <= 24 ? t.clientX : -1; y0 = t.clientY;
    }, { passive: true, capture: true });
    document.addEventListener("touchend", function (ev) {
      if (x0 < 0) return;
      var t = ev.changedTouches[0];
      var dx = t.clientX - x0, dy = Math.abs(t.clientY - y0);
      x0 = -1;
      if (dx > 72 && dy < 48) flockBack();
    }, { passive: true, capture: true });
  }

  // One icon family (24-grid, 1.75 stroke, round caps) for the Flock's
  // controls, in place of the emoji and type glyphs the classic page uses.
  var FLOCK_ICONS = {
    "hub-attach": '<path d="M21 11.5 12.3 20.2a5.5 5.5 0 0 1-7.8-7.8l8.7-8.7a3.7 3.7 0 0 1 5.2 5.2l-8.7 8.7a1.8 1.8 0 0 1-2.6-2.6l8-8"/>',
    "voice-btn": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
    "voice-gear": '<circle cx="12" cy="12" r="3"/><path d="M10.3 2.6h3.4l.5 2.6 1.8.8 2.2-1.5 2.4 2.4-1.5 2.2.8 1.8 2.6.5v3.4l-2.6.5-.8 1.8 1.5 2.2-2.4 2.4-2.2-1.5-1.8.8-.5 2.6h-3.4l-.5-2.6-1.8-.8-2.2 1.5-2.4-2.4 1.5-2.2-.8-1.8-2.6-.5v-3.4l2.6-.5.8-1.8-1.5-2.2 2.4-2.4 2.2 1.5 1.8-.8z"/>',
    "home-menu": '<circle cx="5" cy="12" r="1.3" fill="currentColor"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/><circle cx="19" cy="12" r="1.3" fill="currentColor"/>',
    "more-btn": '<circle cx="5" cy="12" r="1.3" fill="currentColor"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/><circle cx="19" cy="12" r="1.3" fill="currentColor"/>',
    "home-new": '<path d="M12 5v14M5 12h14"/>',
    "asking-mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  };
  function flockIcon(path) {
    return '<svg class="fl-ico" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + "</svg>";
  }
  function flockIcons() {
    Object.keys(FLOCK_ICONS).forEach(function (id) {
      var el = document.getElementById(id);
      if (el && !el.querySelector(".fl-ico")) el.innerHTML = flockIcon(FLOCK_ICONS[id]);
    });
    var chev = document.querySelector("#back-btn .back-chev");
    if (chev) chev.innerHTML = flockIcon('<path d="M15 5l-7 7 7 7"/>');
  }

  // Back closes the top sheet (Android's back gesture, a browser's Back), in
  // the Flock. Each sheet that opens holds one history entry; Back pops it and
  // the sheet closes the way its own Close / Cancel does. A sheet closed any
  // other way pops its entry itself, and a push that lands while one of those
  // pops is on its way waits for it, or the pop would take the new entry.
  // The asking sheet keeps its own entry (askHistoryPush).
  var FLOCK_SHEET_CLOSE = {
    "act-sheet": "act-done", "home-sheet": "home-sheet-done", "commit-sheet": "commit-cancel",
    "sessions-sheet": "sessions-done", "recent-sheet": "recent-done", "hub-sheet": "hub-done",
    "new-sheet": "new-cancel", "ask-sheet": "ask-cancel", "voice-sheet": "voice-done",
    "voice-tut": "voice-tut-ok", "keys-sheet": "keys-done", "phones-sheet": "phones-done",
    "diff-sheet": "diff-done",
  };
  // The whole file over the diff (not a sheet: a layer in the Diff panel).
  // Back closes it too, onto the same diff file.
  FLOCK_SHEET_CLOSE["file-view"] = "file-back";
  // Sheets built by script the first time they open, not in mobile.html:
  // Tell your agents (mobile-dispatch.js). Back closes it too.
  FLOCK_SHEET_CLOSE["dsp-full"] = "dsp-back";
  var sheetBack = { held: [], popping: 0 };
  // A Back of ours on its way, or one about to start: a held sheet already
  // closed whose entry the observer has not popped yet (it runs after the
  // click that closed it). A push now would land above that entry and the
  // pop would take it instead — a row in Sessions that opens its ask sheet
  // lost the sheet that way.
  function sheetBackPending() {
    if (typeof sheetBack === "undefined" || !sheetBack) return false;
    if (sheetBack.popping) return true;
    return sheetBack.held.some(function (id) {
      var el = document.getElementById(id);
      return !el || el.classList.contains("hidden");
    });
  }
  function sheetBackPush(id) {
    if (sheetBackPending()) { setTimeout(function () { sheetBackPush(id); }, 80); return; }
    var el = document.getElementById(id);
    if (!el || el.classList.contains("hidden") || sheetBack.held.indexOf(id) >= 0) return;
    try { history.pushState({ mfSheet: id }, ""); sheetBack.held.push(id); } catch (e) {}
  }
  function sheetBackWatch() {
    var mo = new MutationObserver(function (records) {
      // Closed first, then opened: a sheet that opens as another closes
      // (one tap) pushes its entry after the closed one's is popped.
      var gone = 0, opened = [];
      records.forEach(function (r) {
        var id = r.target.id, open = !r.target.classList.contains("hidden");
        var at = sheetBack.held.indexOf(id);
        if (open && at < 0) { if (opened.indexOf(id) < 0) opened.push(id); }
        else if (!open && at >= 0) { sheetBack.held.splice(at, 1); gone++; }
      });
      if (gone) {
        sheetBack.popping += 1;   // one traversal, one popstate
        try { history.go(-gone); } catch (e) { sheetBack.popping = 0; }
      }
      opened.forEach(sheetBackPush);
    });
    var watched = [];
    function watch(el) {
      if (!el || watched.indexOf(el) >= 0) return;
      watched.push(el);
      mo.observe(el, { attributes: true, attributeFilter: ["class"] });
    }
    Object.keys(FLOCK_SHEET_CLOSE).forEach(function (id) { watch(document.getElementById(id)); });
    // A sheet built the first time it opens (Tell your agents): watched once
    // it is in the page, and given its entry when it came in open — Back
    // then closes it instead of leaving the phone page.
    var app = document.getElementById("app");
    if (app) new MutationObserver(function () {
      Object.keys(FLOCK_SHEET_CLOSE).forEach(function (id) {
        var el = document.getElementById(id);
        if (!el || watched.indexOf(el) >= 0) return;
        watch(el);
        if (!el.classList.contains("hidden")) sheetBackPush(id);
      });
    }).observe(app, { childList: true });
  }
  // From the Flock's popstate: true when the entry was a sheet's.
  function sheetBackPopstate() {
    if (sheetBack.popping) { sheetBack.popping = Math.max(0, sheetBack.popping - 1); return true; }
    var top = sheetBack.held[sheetBack.held.length - 1];
    if (!top) return false;
    // A layer above the sheet (the asking sheet) took this Back: ours is current.
    if (history.state && history.state.mfSheet === top) return true;
    var id = sheetBack.held.pop();
    var el = document.getElementById(id);
    if (!el || el.classList.contains("hidden")) return true;
    var btn = document.getElementById(FLOCK_SHEET_CLOSE[id]);
    if (btn && !btn.disabled) btn.click(); else closeSheet(el);
    // A sheet that would not close (a commit on its way) keeps its entry.
    if (!el.classList.contains("hidden")) sheetBackPush(id);
    return true;
  }
  function flockInit() {
    var mode = flockMode();
    flock.on = !!FL && mode !== "one";
    flock.v1 = flock.on && mode === "v1" && !!window.MindFlockHome;
    appEl.classList.toggle("flock", flock.on);
    document.documentElement.classList.toggle("v1", flock.v1);
    if (!flock.on) return;
    flockIcons();
    flockEls.home = document.getElementById("home");
    flockEls.list = document.getElementById("home-list");
    flockEls.sub = document.getElementById("home-sub");
    flockEls.sub.addEventListener("click", function () {
      if (!flock.quietOpen && !flockEls.sub.title) return;
      flock.quietOpen = !flock.quietOpen;
      flockHome(true);
    });
    flockEls.note = document.getElementById("home-note");
    flockEls.ship = document.getElementById("ship-btn");
    flockEls.badge = document.getElementById("back-badge");
    // The tab words are the desktop tile's (Agent, Terminal, Diff) and mean
    // the same there; Chat is the phone's extra. A long press or hover says which is which.
    var TAB_TITLES = {
      chat: "Chat: the conversation, set as text to read",
      agent: "Agent: the agent's live screen, as on the desktop's Agent tab",
      shell: "Terminal: a shell in the session's worktree",
      diff: "Diff: what changed, as on the desktop's Diff tab",
    };
    // The 1.0 page (OD-76, T-168): the real terminal is the first tab and
    // the one a session opens on; the conversation set as text is the second
    // tab, Reader (the phone's only re-rendered view); the shell is the
    // desktop tile's Shell; then Diff.
    if (flock.v1) {
      TAB_TITLES = V1_TABS.titles;
      var tabsEl = document.getElementById("tabs");
      V1_TABS.order.forEach(function (id) {
        var b = tabsEl && tabsEl.querySelector('.tab[data-tab="' + id + '"]');
        if (!b) return;
        b.textContent = V1_TABS.words[id];
        tabsEl.appendChild(b);
      });
    }
    Array.prototype.forEach.call(document.querySelectorAll("#tabs .tab[data-tab]"), function (b) {
      var t = TAB_TITLES[b.getAttribute("data-tab")];
      if (t) b.title = t;
    });
    flockEls.toast = document.createElement("div");
    flockEls.toast.id = "fl-session-toast";
    flockEls.toast.className = "hidden";
    flockEls.toast.addEventListener("click", function () { flockEls.toast.className = "hidden"; });
    appEl.appendChild(flockEls.toast);
    flockEls.menu = document.getElementById("home-sheet");
    flockEls.menuList = document.getElementById("home-sheet-list");
    composeEl.setAttribute("data-ph", composeEl.placeholder);
    var actDone = document.getElementById("act-done");
    if (actDone) actDone.textContent = "Close";
    // Voice's ⚙ rides the key bar, which Chat, Diff and Home do not show:
    // in the Flock it sits beside the mic it belongs to.
    var gear = document.getElementById("voice-gear");
    var mic = document.getElementById("voice-btn");
    if (gear && mic && mic.parentNode) mic.parentNode.insertBefore(gear, mic.nextSibling);
    document.getElementById("back-btn").addEventListener("click", flockBack);
    // "+": on the 1.0 Home the box (mobile-work.js: several lines, @name,
    // Save as an idea), whose Start opens this step-by-step sheet.
    document.getElementById("home-new").addEventListener("click", function () {
      if (flock.v1 && window.MindFlockWork) window.MindFlockWork.openNew(); else openNewSheet();
    });
    // Turned sideways (or back): Home redraws in the other layout.
    var wasWide = flockWide();
    window.addEventListener("resize", function () {
      var wide = flockWide();
      if (wide === wasWide) return;
      wasWide = wide;
      flockHome(true);
    });
    document.getElementById("home-menu").addEventListener("click", flockMenu);
    document.getElementById("home-sheet-done").addEventListener("click", function () { closeSheet(flockEls.menu); });
    flockEls.menu.addEventListener("click", function (ev) { if (ev.target === flockEls.menu) closeSheet(flockEls.menu); });
    flockEls.ship.addEventListener("click", function () { flockShipRun(flockEls.ship.getAttribute("data-act"), current); });
    flockEdgeSwipe();
    sheetBackWatch();
    // Ready to check and To-do sit folded in one summary line at the top of
    // Home (flockDigestPaint): "2 to check · 3 to-dos  • 1 needs you", a tap
    // opens both lists under it. Neither holds a session that needs you.
    if (window.MindFlockHomeReview || window.MindFlockHomeTodo) {
      flockEls.digest = document.createElement("section");
      flockEls.digest.className = "fl-digest hidden";
      flockEls.digestBtn = document.createElement("button");
      flockEls.digestBtn.type = "button";
      flockEls.digestBtn.className = "fl-digest-btn";
      flockEls.digestBtn.addEventListener("click", function () {
        flock.digestOpen = !flock.digestOpen;
        flockDigestPaint();
      });
      flockEls.digest.appendChild(flockEls.digestBtn);
      flockEls.digestBody = document.createElement("div");
      flockEls.digestBody.className = "fl-digest-body hidden";
      flockEls.digest.appendChild(flockEls.digestBody);
    }
    // The Ready to check group (mobile-review.js): a seam — no script, no group.
    if (window.MindFlockHomeReview) {
      flockEls.review = document.createElement("section");
      flockEls.review.className = "fl-group fl-g-review hidden";
      flockEls.digestBody.appendChild(flockEls.review);
      window.MindFlockHomeReview.mount(flockEls.review, {
        has: function (t) { return !!instByTitle(t); },
        name: function (t) { return nameOf(t); },
        open: function (t) { select(t); },
        // The list changed: the summary line's count, and each row's "Ready
        // to check" chip (flockHome redraws only if a row changed).
        changed: function () { flockDigestPaint(); flockHome(); },
      });
    }
    // The To-do group (mobile-todo.js): a seam — no script, no group.
    if (window.MindFlockHomeTodo) {
      flockEls.todo = document.createElement("section");
      flockEls.todo.className = "fl-group fl-g-todo hidden";
      flockEls.digestBody.appendChild(flockEls.todo);
      window.MindFlockHomeTodo.mount(flockEls.todo, {
        has: function (t) { return !!instByTitle(t); },
        name: function (t) { return nameOf(t); },
        open: function (t) { select(t); },
        // The list changed: the summary line's count, and each row's "Ready
        // to check" chip (flockHome redraws only if a row changed).
        changed: function () { flockDigestPaint(); flockHome(); },
        // A phone that may only answer reads the list, ticks nothing (T-168).
        readOnly: function () { return flock.v1 && !v1MayAct(); },
      });
      if (flock.v1) v1AnswerOnly(function (ro) {
        window.MindFlockHomeTodo.render();
        // No Shell on a phone that may only answer (its socket is refused).
        if (ro && flock.state.screen === "session" && flock.state.view === "shell") flockTab("agent");
      });
    }
    if (flock.v1) {
      window.MindFlockHome.mount({
        loop: document.getElementById("home-loop"),
        status: document.getElementById("home-status"),
        list: flockEls.list,
      }, {
        name: function (t) { return nameOf(t); },
        open: function (t) { select(t); },
        // One tap to a session's diff (a row or a card's own button).
        diff: function (t) { flockOpenDiff(t); },
        press: function (t) { openActSheet(t); },
        // Several at once (mobile-select.js, T-174).
        selectable: function () { return !!(window.MindFlockSelect && window.MindFlockSelect.selectable()); },
        selecting: function () { return !!(window.MindFlockSelect && window.MindFlockSelect.selecting()); },
        picked: function (t) { return !!(window.MindFlockSelect && window.MindFlockSelect.picked(t)); },
        pick: function (t) { if (window.MindFlockSelect) window.MindFlockSelect.pick(t); },
        pickSig: function () { return window.MindFlockSelect ? window.MindFlockSelect.pickSig() : ""; },
        needs: flockNeedsInto,
        // Your list · 9 (T-168): its open items, and the list itself.
        listCount: function () { var T = window.MindFlockHomeTodo; return T && T.counts ? T.counts().open : 0; },
        listInto: v1ListInto,
        empty: flockEmpty,
        // Incoming has no list on the phone yet: the computer's page has it.
        incoming: function () { flockLeaveTo("/#incoming"); },
        // A project's "In the way" Answer: the card in the stack, else the
        // computer's page at the card.
        card: function (id, hash) {
          if (id && window.MindFlockStack && typeof window.MindFlockStack.open === "function") window.MindFlockStack.open(id);
          else flockLeaveTo("/" + (hash || "#needs-you"));
        },
        changed: function () { if (flock.state.screen === "home") flockHome(true); else flockBadge(); },
      });
      // The stack (mobile-stack.js, T-091): Go through them and the pill.
      if (window.MindFlockStack) {
        window.MindFlockStack.mount(document.getElementById("home"), {
          name: function (t) { return nameOf(t); },
          // A session opened from a card: Back puts the card on top again.
          open: function (t) {
            if (!instByTitle(t)) return;
            var c = document.querySelector("#v1-stack .v1s-card[data-card]");
            var id = c ? c.getAttribute("data-card") : "";
            select(t);
            flock.fromCard = id || "";
          },
          diff: function (t) {
            if (!instByTitle(t)) return;
            var c = document.querySelector("#v1-stack .v1s-card[data-card]");
            var id = c ? c.getAttribute("data-card") : "";
            flockOpenDiff(t);
            flock.fromCard = id || "";
          },
          // A question with steps or boxes: the phone's question sheet
          // (askRenderSelect), over the stack (w138). → whether it opened.
          ask: function (t) { return askOpenFor(t, "row"); },
          // A view the phone does not have: the computer's page has it.
          view: function (v) {
            var hash = { scheduled: "incoming/scheduled", "your-list": "your-list" }[String(v)];
            flockLeaveTo("/#" + (hash || "needs-you"));
          },
        });
        // A link to one card (/m#card=<card id>: the iPhone app's notes,
        // widgets and mindflock:// links). It only opens the card. The link
        // has then done its job: a reload starts on Home.
        var cardLink = function () {
          var id = window.MindFlockStack.linkCard(location.hash);
          if (!id) return;
          try { history.replaceState(history.state, "", location.pathname + location.search); } catch (x) {}
          // Home steps aside for the card (mobile-thread.js covers the
          // page), and is there again when the card closes.
          if (window.MindFlockThread) window.MindFlockThread.stepAside();
          // `link`: it ends on top, whatever the card before it does next.
          // A session's name finds its card too (#needs-you/<name>).
          window.MindFlockStack.open({ id: id, session: id, link: true });
        };
        window.addEventListener("hashchange", cardLink);
        cardLink();
      }
      // Links to a place (/m#projects, /m#projects/<id>, /m#home: the iPhone
      // app sends mindflock://projects/<id> as /m#projects/<id>).
      placeLink();
      window.addEventListener("hashchange", placeLink);
      // The session page's card and route line, "+", Home's notices
      // (mobile-work.js, T-092).
      if (window.MindFlockWork) {
        window.MindFlockWork.mount({
          name: function (t) { return nameOf(t); },
          open: function (t) { if (instByTitle(t)) select(t); },
          rows: function () { return instances; },
          stepByStep: function (text) {
            openNewSheet();
            newTextEl.value = String(text || "");
            describeIt();
          },
          toast: function (msg) { flockNote(msg); },
          status: function (msg) { flockToast(msg); },
        });
      }
      // The iPhone app's bridge and the install basics (mobile-bridge.js,
      // T-154): the "Open in the app" banner, and text shared to the page
      // (the manifest's share_target, or the app's share sheet) in Dispatch.
      // Dispatch's "close add-health" question: the rows with their names,
      // and its button opens the session (judge 6 daily 2). "restart
      // flaky-ci" restarts a downed agent (`offer`: Restart, Start, Wake),
      // and a session "reopen …" brought back is selected once listed
      // (judge 7 daily 1).
      // Home's thread (mobile-thread.js): a part's Open and a question's
      // Answer open the session here.
      if (window.MindFlockThread && window.MindFlockThread.hooks) {
        window.MindFlockThread.hooks({ open: function (t) { if (instByTitle(t)) select(t); } });
      }
      if (window.MindFlockDispatch && window.MindFlockDispatch.hooks) {
        window.MindFlockDispatch.hooks({
          rows: function () {
            return instances.map(function (i) {
              var ro = restartOffer(i);
              return { title: i.title, name: nameOf(i.title), offer: ro && !ro.busy ? ro.label : "" };
            });
          },
          open: function (t) { if (instByTitle(t)) select(t); },
          restart: function (t) { var ro = restartOffer(instByTitle(t)); if (ro && !ro.busy) restartSession(t, ro.how); },
          reopened: function (t) { pendingNew = t; pendingNewUntil = Date.now() + PENDING_NEW_MS; poll(); },
        });
      }
      if (window.MindFlockBridge) {
        window.MindFlockBridge.mount();
        window.MindFlockBridge.shared(function (text, note) {
          if (window.MindFlockDispatch && window.MindFlockDispatch.prefill) window.MindFlockDispatch.prefill(text, note);
        });
      }
      // Your computers, the head's chip and Move to (mobile-computers.js, T-154).
      if (window.MindFlockComputers) {
        window.MindFlockComputers.mount({
          name: function (t) { return nameOf(t); },
          inst: function (t) { return instByTitle(t); },
          rows: function () { return instances; },
          state: function (t) { return v1StateOf(t); },
          changed: function () { if (flock.state.screen === "home") flockHome(true); },
          leave: function (url) { flockLeaveTo(url); },
          answerOnly: v1AnswerOnly,
        });
      }
      // Several at once: long-press a row, tap others, the bottom bar
      // (mobile-select.js, T-174's phone half).
      if (window.MindFlockSelect) {
        window.MindFlockSelect.mount({
          name: function (t) { return nameOf(t); },
          inst: function (t) { return instByTitle(t); },
          state: function (t) { return v1StateOf(t); },
          answerOnly: v1AnswerOnly,
          redraw: function () { if (window.MindFlockHome) window.MindFlockHome.redraw(); },
          begin: function (t) { beginEnd(t); if (flock.state.screen === "home") flockHome(true); },
          settled: function (t) { endSettled(t); },
          refused: function (t) { endRefused(t); },
          poll: function () { poll(); },
          move: function (titles) { if (window.MindFlockComputers) window.MindFlockComputers.openMove(titles); },
        });
      }
    }
    flockPaint();
  }
  flockInit();

  // Visibility-aware cadence: 4s while visible, nothing at all while the
  // page is hidden (a backgrounded phone doesn't need a fresh session list;
  // the iPhone app and ntfy push what needs you) — except every 10s while
  // this page's own notifications are on, or an ask would never show.
  // Self-rescheduling timeout re-reads the cadence every cycle; returning to
  // the page polls once at once and re-arms at 4s.
  var POLL_MS = 4000;
  var _pollTimer = null;
  function schedulePoll() {
    clearTimeout(_pollTimer);
    _pollTimer = null;
    var wait = !document.hidden ? POLL_MS : askNotifyAllowed() ? ASK_HIDDEN_POLL_MS : 0;
    if (!wait) return;
    _pollTimer = setTimeout(function () { poll(); schedulePoll(); }, wait);
  }
  schedulePoll();
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) poll();
    schedulePoll();
  });
})();
