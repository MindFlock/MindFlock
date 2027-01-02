// The phone page's reads on a fake clock, against a fake server
// (tests/unit/test_phone_requests.py). Runs the page's own code: poll,
// schedulePoll, pollApprovals, flockOtherRefresh and flockSideReads are cut
// out of mobile.js as they are; mobile-home.js (the decisions, away and
// usage reads, MindFlockMarks), mobile-review.js and mobile-todo.js are
// loaded whole. What flockHome does after a poll is stood in for by the
// calls it makes (pinned by the Python test), and mobile-work.js's Home
// reads (the moves and the starts) by its own two clocks, read from its
// source. A page from before the marks (no flockSideReads) runs too: its
// flockHome called the three reads one by one.
//
//   node phone_requests_harness.js <static dir> <scenario>
//
// prints one JSON object: what the scenario measured.
"use strict";
const fs = require("fs");
const path = require("path");

const STATIC = path.resolve(process.argv[2]);
const SCENARIO = process.argv[3];
const src = (f) => fs.readFileSync(path.join(STATIC, f), "utf8");

// ---- the clock ---------------------------------------------------------------
let NOW = 1700000000000;
let seq = 0;
const timers = [];
Date.now = () => NOW;
global.setTimeout = (fn, ms) => { const id = ++seq; timers.push({ id, at: NOW + (Number(ms) || 0), fn }); return id; };
global.clearTimeout = (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); };
global.setInterval = (fn, ms) => { const id = ++seq; const t = { id, at: NOW + ms, fn: null }; t.fn = () => { t.at = NOW + ms; timers.push(t); fn(); }; timers.push(t); return id; };
global.clearInterval = global.clearTimeout;
const flush = async () => { for (let k = 0; k < 12; k++) await new Promise((r) => setImmediate(r)); };
async function advance(ms) {
  const end = NOW + ms;
  for (;;) {
    timers.sort((a, b) => a.at - b.at || a.id - b.id);
    const t = timers[0];
    if (!t || t.at > end) break;
    timers.shift();
    NOW = Math.max(NOW, t.at);
    t.fn();
    await flush();
  }
  NOW = end;
  await flush();
}

// ---- the server --------------------------------------------------------------
const server = {
  up: true,
  marks: true,          // a server with change marks
  v: { fleet: 1, decisions: 1, outbox: 1, todo: 1, review: 1 },
  fleetReqs: [],
  cards: [],
};
const log = [];   // {t, path}
function marksHeader() {
  return Object.keys(server.v).map((k) => k + "=" + k.slice(0, 2) + server.v[k]).join(",");
}
function body(p) {
  switch (p) {
    case "/api/instances": return [{ title: "a", status: "running", activity: "idle" }];
    case "/api/fleet": return { requests: server.fleetReqs };
    case "/api/decisions": return { count: server.cards.length, counts: {}, cards: server.cards };
    case "/api/outbox": return { groups: { waiting: [] } };
    case "/api/todo": return { todos: [] };
    case "/api/todo/review": return { cards: [] };
    case "/api/away": return { away: false };
    case "/api/usage": return {};
    default: return {};
  }
}
global.fetch = function (url) {
  const u = String(url);
  const p = u.split("?")[0];
  log.push({ t: NOW, path: p });
  if (!server.up) return Promise.reject(new TypeError("Failed to fetch"));
  const headers = {
    get: (h) => (String(h).toLowerCase() === "x-mindflock-marks" && p === "/api/instances" &&
                 server.marks && /[?&]marks=1/.test(u) ? marksHeader() : null),
  };
  const b = JSON.parse(JSON.stringify(body(p)));
  return Promise.resolve({ ok: true, status: 200, headers, json: () => Promise.resolve(b) });
};

// ---- the page ----------------------------------------------------------------
const listeners = {};
global.window = global;
global.document = {
  hidden: false,
  activeElement: null,
  addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
  createElement() { return { style: {}, setAttribute() {}, appendChild() {}, classList: { add() {}, remove() {}, toggle() {} } }; },
  getElementById() { return null; },
};
function setHidden(h) { document.hidden = h; (listeners.visibilitychange || []).forEach((f) => f()); }
global.location = { hash: "", search: "", host: "x", protocol: "http:" };

for (const f of ["mobile-flock.js", "mobile-home.js", "mobile-review.js", "mobile-todo.js"]) require(path.join(STATIC, f));

// A function of mobile.js, cut out whole (two-space indent, braces matched).
const MJS = src("mobile.js");
function cut(name) {
  const at = MJS.indexOf("\n  function " + name + "(");
  if (at < 0) return "";
  let i = MJS.indexOf("{", at), depth = 0;
  for (; i < MJS.length; i++) {
    const c = MJS[i];
    if (c === "{") depth++;
    else if (c === "}" && --depth === 0) break;
    else if (c === '"' || c === "'") { const q = c; for (i++; i < MJS.length && MJS[i] !== q; i++) if (MJS[i] === "\\") i++; }
    else if (c === "/" && MJS[i + 1] === "/") { while (MJS[i] !== "\n") i++; }
  }
  return MJS.slice(at, i + 1);
}
function line(re) { const m = MJS.match(re); return m ? m[0] : ""; }
const WORK = src("mobile-work.js");
const MOVES_MS = Number((WORK.match(/var MOVES_MS = (\d+)/) || [])[1]);
const STARTS_MS = Number((WORK.match(/var STARTS_MS = (\d+)/) || [])[1]);

const page = { notify: false };
const code = [
  line(/  var ASK_HIDDEN_POLL_MS = \d+;/),
  line(/  var FLOCK_OTHER_MS = \d+;/),
  line(/  var flockOther = \{[^\n]*\};/),
  line(/  var approveAt = 0;/),
  line(/  var FLOCK_TODO_CHASE_MS = \d+;/),
  line(/  var flockTodoMark = \{[^\n]*\};/),
  line(/  var POLL_MS = \d+;/),
  "  var _pollTimer = null;",
  cut("poll"), cut("pollApprovals"), cut("flockOtherRefresh"), cut("flockSideReads"), cut("schedulePoll"),
].join("\n");
const stubs = `
  var instances = [], approveEl = {}, flock = { on: true, state: { screen: "home" } };
  var work = { movesAt: 0, startsAt: 0 };
  function askNotifyAllowed() { return page.notify; }
  function withoutEnding(l) { return l; }
  function noop() {}
  var voiceDialogRows = noop, renderPicker = noop, claimPending = noop, attachWhenReady = noop, shellAsleepLineSync = noop,
      updateDot = noop, restartOnPoll = noop, updateActions = noop, updatePlanCard = noop,
      updateFlightCard = noop, updateVerifyCard = noop, updateSetupCard = noop, voiceOnPoll = noop,
      askOnPoll = noop, computersOnPoll = noop, smartKeysSync = noop, renderApprovals = noop, pollFailed = noop, pollAnswered = noop;
  function rzChip() { return null; }
  function attnRank() { return 0; }
  function sessionState() { return { label: "" }; }
  function verifyKey() { return ""; }
  function otherNeeds() { return []; }
  // flockHome after a poll: its side reads, then the Home's (v1Paint and
  // flockBadge call MindFlockHome.refresh()).
  function flockHome() {
    if (typeof flockSideReads === "function") flockSideReads();
    else { MindFlockHomeTodo.refresh(); MindFlockHomeReview.refresh(); flockOtherRefresh(); }
    MindFlockHome.refresh();
    workSync();
  }
  // mobile-work.js tick() on Home: the moves and the starts, on its clocks.
  function workSync() {
    if (document.hidden) return;
    var now = Date.now();
    if (now - work.movesAt > MOVES_MS) { work.movesAt = now; fetch("/api/placement/moves"); }
    if (now - work.startsAt > STARTS_MS) { work.startsAt = now; fetch("/api/placement/unsettled"); }
  }
`;
const boot = `
  schedulePoll();
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) poll();
    schedulePoll();
  });
  poll();
`;
// eslint-disable-next-line no-new-func
new Function("page", "MOVES_MS", "STARTS_MS", stubs + code + boot)(page, MOVES_MS, STARTS_MS);

// ---- measures ----------------------------------------------------------------
function count(from, to) {
  const out = { total: 0, paths: {} };
  log.forEach((r) => { if (r.t >= from && r.t < to) { out.total++; out.paths[r.path] = (out.paths[r.path] || 0) + 1; } });
  return out;
}
// The first read of p after t0 (a read at t0 itself went out before the change).
function firstAfter(p, t0) { const r = log.find((x) => x.path === p && x.t > t0); return r ? r.t - t0 : null; }

const scenarios = {
  // One idle minute on Home, after 15 s of boot (perf.py polls' window).
  async idle() { await advance(15000); const t0 = NOW; await advance(60000); return count(t0, NOW); },
  async idle_old_server() { server.marks = false; return scenarios.idle(); },
  // Two hidden minutes, then the page comes back.
  async hidden() {
    await advance(15000);
    setHidden(true);
    const t0 = NOW;
    await advance(120000);
    const hidden = count(t0, NOW);
    const t1 = NOW;
    setHidden(false);
    await advance(1);
    const back = count(t1, NOW);
    await advance(3998);
    const firstTick = count(t1, NOW);
    return { hidden, back, firstTick };
  },
  async hidden_notify() {
    page.notify = true;
    await advance(15000);
    setHidden(true);
    const t0 = NOW;
    await advance(60000);
    return count(t0, NOW);
  },
  // Something new in each part at a time `at` ms after a poll: how long
  // until the page reads that part.
  async new_card() {
    const out = {};
    for (const at of [0, 1000, 2500, 3999]) {
      await advance(30000);
      // to the next poll, then `at` ms past it
      const last = log.filter((r) => r.path === "/api/instances").slice(-1)[0].t;
      await advance(last + 4000 - NOW);
      await advance(at);
      const t0 = NOW;
      Object.keys(server.v).forEach((k) => { server.v[k]++; });
      server.cards.push({ id: "c" + t0, headline: "new" });
      server.fleetReqs.push({ id: "r" + t0, code: "1234" });
      await advance(20000);
      for (const [part, p] of [["decisions", "/api/decisions"], ["fleet", "/api/fleet"], ["outbox", "/api/outbox"],
                               ["review", "/api/todo/review"], ["todo", "/api/todo"]]) {
        const d = firstAfter(p, t0);
        out[part] = Math.max(out[part] || 0, d === null ? 1e9 : d);
      }
    }
    return out;
  },
  // The server goes away for 30 s and comes back (a restart: new marks).
  async restart() {
    await advance(15000);
    server.up = false;
    const t0 = NOW;
    await advance(30000);
    const down = count(t0, NOW);
    server.up = true;
    Object.keys(server.v).forEach((k) => { server.v[k] += 10; });
    server.cards.push({ id: "after-restart", headline: "new" });
    const t1 = NOW;
    await advance(4000);
    const back = count(t1, NOW);
    return { down, back, decisions: firstAfter("/api/decisions", t1) };
  },
};

scenarios[SCENARIO]().then((r) => { process.stdout.write(JSON.stringify(r)); process.exit(0); },
  (e) => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
