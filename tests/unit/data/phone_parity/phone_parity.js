// Tap paths for the 0.24 phone features on the 1.0 phone page (T-168, SPEC
// §12.2 PH4–PH16), at 390 px in headless Chrome. The page is served from
// backend/web/static as it is (no server: every request is answered here),
// every /api route is mocked, and an answer-only phone is held to the gate's
// own allow-list (core/phone_gate.py ANSWER_ONLY_ALLOWED, passed in MF_GATE
// by tests/unit/test_phone_parity_taps.py). Prints PASS / FAIL lines.
// MF_ROOT, MF_CHROME override the repo root and the browser binary.
const path = require("path");
const fs = require("fs");

const ROOT = process.env.MF_ROOT || path.resolve(__dirname, "..", "..", "..", "..");
const { chromium } = require(path.join(ROOT, "frontend", "node_modules", "playwright-core"));
const STATIC = path.join(ROOT, "backend", "web", "static");
const CHROME = process.env.MF_CHROME || "/usr/bin/google-chrome";
const GATE = JSON.parse(process.env.MF_GATE || "[]").map(([m, p]) => [m, new RegExp("^(?:" + p + ")$")]);
const BASE = "http://mf.test";

const results = [];
function check(name, ok, detail) {
  results.push({ name, ok: !!ok });
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || detail === undefined ? "" : " :: " + JSON.stringify(detail)));
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- the computer, as the mock answers it ---------------------------------
const NOW = Date.now() / 1000;
function freshState() {
  return {
    rows: [
      {
        title: "api-auth", name: "", branch: "me/api-auth", repo: "acme-api", program: "claude", provider: "claude",
        status: "running", started: true, git_repo: true, has_origin: true, stage: "committed", pr_url: null,
        diff_stat: { files: 2, additions: 4, deletions: 0, uncommitted: { files: 0, additions: 0, deletions: 0 } },
        activity: "working", activity_since: NOW - 120, last_turn: "Writing the reset endpoints", workspace_missing: false,
        flight: null, verify: null, peer_share: false, parent: "",
      },
      {
        title: "docs-site", name: "", branch: "me/docs-site", repo: "docs", program: "claude", provider: "claude",
        status: "running", started: true, git_repo: true, has_origin: true, stage: "working", pr_url: null,
        diff_stat: { files: 0, additions: 0, deletions: 0, uncommitted: { files: 0, additions: 0, deletions: 0 } },
        activity: "idle", activity_since: NOW - 900, last_turn: "", workspace_missing: false,
        flight: null, verify: null, peer_share: false, parent: "",
      },
    ],
    decisions: {
      count: 1, counts: { blocked: 1 }, parts: "1 waiting",
      groups: [{ id: "waiting", band: "blocked", heading: "Waiting on you", short: "waiting", count: 1 }],
      cards: [{
        id: "permission-1", kind: "permission", glyph: "k-permission", band: "blocked",
        session: { title: "docs-site", agent: "claude", agent_logo: "/agents/claude.svg", device: "" },
        subject: "docs-site", since: NOW - 60, age_text: "1 min ago", headline: "Wants to run a command: npm run build",
        look_at: { text: "npm run build" }, folds: [],
        yes: { label: "Sure, just this once", effect: "Runs this one command", op: "yes", outward: false, careful: false },
        no: { label: "No thanks…", effect: "Answers No and tells it why", op: "no", note_required: true },
        extras: [], short: "Wants to run a command", ref: "session:docs-site",
      }],
    },
    todos: [
      { id: "t1", text: "Try the password reset email on <b>Safari</b>", done: false, priority: "high", kind: "manual_test", session: "api-auth", source: "agent", created_at: NOW - 300 },
      { id: "t2", text: "Decide which invoice columns the export keeps", done: false, kind: "needs_you", session: "docs-site", source: "agent", created_at: NOW - 200 },
    ],
    canType: true,
    posts: [],      // every non-GET request: {method, path, body}
    refused: [],    // what the gate refused an answer-only phone: {method, path}
    hubItems: [],
  };
}
let S = freshState();

function gateAllows(method, p) {
  const want = method === "GET" || method === "HEAD" ? "GET" : method;
  return GATE.some(([m, rx]) => m === want && rx.test(p));
}
const TYPES = { ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" };
async function answer(route, opts) {
  const req = route.request();
  const url = new URL(req.url());
  const p = url.pathname, m = req.method();
  const json = (body, status) => route.fulfill({ status: status || 200, contentType: "application/json", body: JSON.stringify(body) });
  // A server without Home (an older one, a guest link): the phone's bar
  // opens Dispatch full screen and + the New session box, as in 0.24.
  if (opts && opts.noHome && /^\/api\/home(\/|$)/.test(p)) return json({ detail: "Not Found" }, 404);
  if (!p.startsWith("/api/")) {
    const file = p === "/m" || p === "/m/" ? "mobile.html" : p.replace(/^\/+/, "");
    const full = path.join(STATIC, file);
    if (!full.startsWith(STATIC) || !fs.existsSync(full) || fs.statSync(full).isDirectory()) return route.fulfill({ status: 404, body: "" });
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(full)] || "application/octet-stream", body: fs.readFileSync(full) });
  }
  let body = null;
  if (m !== "GET" && m !== "HEAD") {
    const raw = req.postData();
    try { body = raw ? JSON.parse(raw) : null; } catch (e) { body = raw ? "(bytes)" : null; }
    S.posts.push({ method: m, path: p, body });
  }
  // The gate's answer-only branch, as phone_gate.answer_only_allowed rules.
  if (!S.canType && !gateAllows(m, p)) {
    S.refused.push({ method: m, path: p });
    return json({ error: "This phone can only answer the agents' questions.", code: "answer_only" }, 403);
  }
  if (p === "/api/instances") return json(S.rows);
  if (p === "/api/decisions") return json(S.decisions);
  if (p === "/api/todo") return json({ todos: S.todos, counts: { open: S.todos.length } });
  if (/^\/api\/todo\/items\/[^/]+$/.test(p)) return json({ ok: true });
  if (p === "/api/todo/review") return json({ items: [] });
  if (p === "/api/mobile/phones") return json({ phones: [
    { id: "p1", name: "Ethan's iPhone", this: true, can_type: S.canType, last_seen: NOW },
    { id: "p2", name: "iPad", this: false, can_type: true, last_seen: NOW - 86400 },
  ] });
  if (p === "/api/prefs") return json({});
  if (p === "/api/settings") return json({ settings: { ui: {} } });
  if (p === "/api/notify/ntfy") return json({ ask_popup: false, active: false });
  if (p === "/api/remote/hello") return json({ version: "1.0.0" });
  if (p === "/api/away") return json({ away: null });
  if (p === "/api/usage") return json({});
  if (p === "/api/dispatch/settings") return json({ on: true });
  if (p === "/api/dispatch" && m === "GET") return json({ batches: [] });
  if (p === "/api/dispatch" && m === "POST") return json({ batch: { id: "b1", head: "1 thought · sent", pieces: [{ id: "x1", quote: String(body && body.text || ""), state: "sent", to: { kind: "session", title: "api-auth" } }] } });
  if (p === "/api/hub/items" && m === "POST") {
    const it = { id: "ab12", ref: "file:ab12", name: url.searchParams.get("name") || "photo", kind: "text", size: 20, by: "phone" };
    S.hubItems.push(it);
    return json(it);
  }
  if (p === "/api/hub/items" || p === "/api/hub") return json({ items: S.hubItems });
  if (p === "/api/hub/expand") return json({ text: String(body && body.text || "").replace(/file:ab12/g, "file:ab12 (/home/me/.mindflock/hub/ab12/note.txt)"), unknown: [] });
  if (p === "/api/recently-closed") return json({ items: [] });
  let mm;
  if ((mm = /^\/api\/instances\/([^/]+)\/conversation$/.exec(p))) return json({ provider: "", blocks: [], offset: 0, size: 0, more: false });
  if ((mm = /^\/api\/instances\/([^/]+)\/history$/.exec(p))) return route.fulfill({ status: 200, contentType: "text/plain", body: "> Add a password reset flow\n\nI'll add a reset token model and two endpoints.\n" });
  if ((mm = /^\/api\/instances\/([^/]+)\/diff$/.exec(p))) return json({ content: "diff --git a/app/reset.py b/app/reset.py\n--- a/app/reset.py\n+++ b/app/reset.py\n@@ -0,0 +1,2 @@\n+def request_reset(email):\n+    ...\n", added: 2, removed: 0 });
  if ((mm = /^\/api\/instances\/([^/]+)\/keys$/.exec(p))) return json({ keys: [], dialog: false });
  if ((mm = /^\/api\/instances\/([^/]+)\/(push-branch|merge-pr|create-pr|commit)$/.exec(p))) return json({ ok: true });
  return json({});
}

// The iPhone app's shell, for the Follow paths (docs/ios-bridge.md).
const SHELL = `
  window.__follows = [];
  window.mfshell = Object.freeze({
    kind: "ios", platform: "ios", v: 1, app: { version: "1.0 (1)" },
    computer: { name: "laptop", computers: 1 },
    caps: Object.freeze({ follow: true }),
    follow: function (s) { window.__follows.push(["follow", s]); return Promise.resolve({ ok: true }); },
    unfollow: function () { window.__follows.push(["unfollow"]); return Promise.resolve({ ok: true }); },
    on: function () { return function () {}; },
  });
`;

async function newPage(browser, opts) {
  opts = opts || {};
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    colorScheme: opts.theme || "dark",
  });
  await ctx.addInitScript("try { localStorage.setItem('cs_theme', '" + (opts.theme || "dark") + "'); } catch (e) {}" + (opts.shell ? SHELL : ""));
  await ctx.route("**/*", (route) => answer(route, opts));
  const page = await ctx.newPage();
  page.__errors = [];
  page.on("pageerror", (e) => page.__errors.push(String(e)));
  await page.goto(BASE + "/m", { waitUntil: "load" });
  await page.waitForSelector(".v1-row[data-title='api-auth']", { state: "attached", timeout: 15000 });
  // The phone opens on Home (its thread, mobile-thread.js), and these paths
  // walk the list: one press away, Home's own "‹ Sessions", as a person
  // does. A phone Home refuses (answer only) opens on the list.
  if (await waitFor(page, () => document.getElementById("app").classList.contains("hth-open"), null, 4000)) {
    await page.click(".hth-back");
    await waitFor(page, () => !document.getElementById("app").classList.contains("hth-open"));
  }
  await page.waitForSelector(".v1-row[data-title='api-auth']", { timeout: 15000 });
  await sleep(600);
  return { ctx, page };
}
async function waitFor(page, fn, arg, ms) {
  try { await page.waitForFunction(fn, arg, { timeout: ms || 5000, polling: 50 }); return true; } catch (e) { return false; }
}
const visible = (page, sel) => page.evaluate((s) => { const e = document.querySelector(s); return !!(e && e.offsetParent !== null && getComputedStyle(e).visibility !== "hidden"); }, sel);
const texts = (page, sel) => page.evaluate((s) => Array.from(document.querySelectorAll(s)).filter((e) => e.offsetParent !== null).map((e) => e.textContent.trim()), sel);
async function tapText(page, scope, text) {
  const loc = page.locator(scope).getByText(text, { exact: true }).first();
  await loc.click({ timeout: 4000 });
  await sleep(350);
}
async function openHomeMore(page) { await page.click("#home-menu"); await waitFor(page, () => !document.getElementById("home-sheet").classList.contains("hidden")); }
async function closeSheets(page) {
  for (const id of ["home-sheet-done", "act-done", "phones-done", "hub-done", "recent-done", "keys-done", "ask-cancel", "voice-done", "commit-cancel"]) {
    const el = await page.$("#" + id);
    if (el && (await el.isVisible())) { await el.click().catch(() => {}); await sleep(250); }
  }
}
async function openSession(page, title) {
  await page.click(".v1-row[data-title='" + title + "']");
  await waitFor(page, () => document.getElementById("app").getAttribute("data-screen") === "session");
  await sleep(500);
}
// The sheet takes no tap in its first 400 ms (a long press's release must not
// land on a row): wait that out, as a finger does.
async function openActs(page) { await page.click("#more-btn"); await waitFor(page, () => !document.getElementById("act-sheet").classList.contains("hidden")); await sleep(500); }
// The box of every visible element matching sel: [w, h, label].
const boxes = (page, sel) => page.evaluate((s) => Array.from(document.querySelectorAll(s)).filter((e) => e.offsetParent !== null).map((e) => {
  const r = e.getBoundingClientRect();
  return [Math.round(r.width), Math.round(r.height), (e.getAttribute("aria-label") || e.textContent || "").trim().slice(0, 30)];
}), sel);
const small = (bx) => bx.filter((b) => b[0] < 44 || b[1] < 44);
// Nothing wider than the screen, and no tab or row label cut.
const overflow = (page) => page.evaluate(() => {
  const out = [];
  const de = document.documentElement;
  if (de.scrollWidth > de.clientWidth + 1) out.push("page " + de.scrollWidth + " > " + de.clientWidth);
  document.querySelectorAll("#tabs .tab, .act-label, .v1-list-row .v1-name, #home-sheet-list .act-sub, .dsp-row > *").forEach((e) => {
    if (e.offsetParent === null) return;
    const r = e.getBoundingClientRect();
    if (r.right > window.innerWidth + 1) out.push("off screen: " + e.textContent.trim().slice(0, 30));
    if (e.matches("#tabs .tab") && e.scrollWidth > e.clientWidth + 1) out.push("cut: " + e.textContent.trim());
  });
  return out;
});

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
  try {
    // ================= a phone that may type ================================
    S = freshState();
    let { ctx, page } = await newPage(browser);

    // PH4: Your list · 2 on Home, a tap opens it.
    const listRow = (await texts(page, ".v1-list-row .v1-name"))[0] || "";
    check("PH4 Home shows Your list · 2 under the Needs you block", listRow === "Your list · 2", listRow);
    check("PH4 the Your list row sits right after the block", await page.evaluate(() => {
      const b = document.querySelector(".v1-block"); return !!(b && b.nextElementSibling && b.nextElementSibling.classList.contains("v1-list-row"));
    }));
    await page.click(".v1-list-row");
    await waitFor(page, () => document.querySelectorAll(".v1-your-list .fl-todo").length === 2);
    const items = await texts(page, ".v1-your-list .fl-todo-text");
    check("PH4 the list opens on the phone with both items", items.length === 2, items);
    check("PH4 an item's text is text, never markup", items.indexOf("Try the password reset email on <b>Safari</b>") >= 0 && !(await page.$(".v1-your-list .fl-todo-text b")), items);
    check("PH4 each item has its 44 px tick", small(await boxes(page, ".v1-your-list button.fl-todo-check")).length === 0 && (await boxes(page, ".v1-your-list button.fl-todo-check")).length === 2);
    await page.click(".v1-your-list button.fl-todo-check >> nth=0");
    check("PH4 a tick offers Undo", await waitFor(page, () => !!document.querySelector(".v1-your-list .fl-todo-undo")));
    check("PH4 Home's back is 44 px", small(await boxes(page, ".v1-back")).length === 0);
    await page.click(".v1-back");
    await waitFor(page, () => !!document.querySelector(".v1-block"));

    // PH13 / PH14 / PH15 / PH16: ⋯ More.
    await openHomeMore(page);
    const more = await texts(page, "#home-sheet-list .act-label, #home-sheet-list .act-sub");
    const want = ["Your list", "Incoming", "Recently closed", "Extensions", "Numbers", "Settings", "This phone", "New session", "Shared files", "Voice", "Edit keys…", "Paired phones", "Open sessions on the Reader", "Experimental", "Classic layout"];
    check("PH13 ⋯ More holds the desktop's names, then this phone's, then Experimental", want.every((w) => more.indexOf(w) >= 0) && more.indexOf("Experimental") === more.indexOf("Classic layout") - 1, more);
    check("PH14 ⋯ More holds page notifications", await page.evaluate(() => !!document.querySelector("#home-sheet-list #ask-notify-row")));
    check("PH13 ⋯ More's rows are 44 px", small(await boxes(page, "#home-sheet-list .act-row")).length === 0, small(await boxes(page, "#home-sheet-list .act-row")));
    await tapText(page, "#home-sheet-list", "Your list");
    check("PH4 ⋯ More › Your list opens the phone's list", await waitFor(page, () => !!document.querySelector(".v1-your-list")));
    await page.click(".v1-back");
    for (const [row, sheet] of [["Shared files", "#hub-sheet"], ["Recently closed", "#recent-sheet"], ["Paired phones", "#phones-sheet"], ["Voice", "#voice-sheet"], ["Edit keys…", "#keys-sheet"]]) {
      await openHomeMore(page);
      await tapText(page, "#home-sheet-list", row);
      check("PH13 ⋯ More › " + row + " opens its sheet", await waitFor(page, (s) => { const e = document.querySelector(s); return !!e && !e.classList.contains("hidden"); }, sheet));
      await closeSheets(page);
    }
    // PH5 with Home (1.0): the bar's + is Home's field on New session, and
    // Home's "‹ Sessions" is back on the list.
    await page.click(".dsp-bar [aria-label='New session']");
    check("PH5 the + opens Home's field on New session", await waitFor(page, () => {
      const on = document.querySelector("#app.hth-open .hth-mode.is-on"); return !!on && on.textContent.trim() === "New session";
    }));
    await page.click(".hth-back");
    await waitFor(page, () => !document.getElementById("app").classList.contains("hth-open"));
    await sleep(300);

    // PH5 and PH11 as 0.24 had them, on a server without Home (the bar's
    // Dispatch and + New's box are what such a phone gets).
    const main = { ctx, page };
    ({ ctx, page } = await newPage(browser, { noHome: true }));
    // PH5: + opens the New session box.
    await page.click(".dsp-bar [aria-label='New session']");
    check("PH5 the + opens New session", await waitFor(page, () => { const n = document.getElementById("wk-new"); return !!n && !n.hidden; }));
    await page.keyboard.press("Escape");
    await page.evaluate(() => window.MindFlockWork && window.MindFlockWork.closeNew && window.MindFlockWork.closeNew());
    await sleep(300);

    // PH11: Dispatch's paperclip.
    await page.click(".dsp-bar-open");
    await waitFor(page, () => !!document.querySelector("#dsp-full:not(.hidden)"));
    check("PH11 Dispatch has a 44 px paperclip", (await boxes(page, ".dsp-attach")).length === 1 && small(await boxes(page, ".dsp-attach")).length === 0);
    await page.setInputFiles(".dsp-box input[type=file]", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("hello from the phone") });
    const field = await waitFor(page, () => /file:ab12/.test(document.querySelector(".dsp-field").value)) ? await page.$eval(".dsp-field", (e) => e.value) : "";
    check("PH11 a picked file goes to Shared files and its code into Dispatch's box", /^file:ab12 $/.test(field) && S.posts.some((x) => x.path === "/api/hub/items"), field);
    await page.fill(".dsp-field", "tell api-auth to look at file:ab12");
    await page.click(".dsp-send");
    await waitFor(page, () => !!document.querySelector(".dsp-piece"));
    const sent = S.posts.filter((x) => x.path === "/api/dispatch").pop();
    check("PH11 Send expands the code before Dispatch places it", !!sent && /file:ab12 \(\/home\/me\/\.mindflock\/hub\/ab12\/note\.txt\)/.test(sent.body.text) && S.posts.some((x) => x.path === "/api/hub/expand"), sent);
    check("PH11 nothing in Dispatch's box is cut at 390 px", (await overflow(page)).length === 0, await overflow(page));
    await page.click(".dsp-back");
    await sleep(300);
    check("no page errors (a phone on a server without Home)", page.__errors.length === 0, page.__errors);
    await ctx.close();
    ({ ctx, page } = main);

    // PH6: the session opens on Terminal; Reader is the second tab.
    await openSession(page, "api-auth");
    const tabs = await page.evaluate(() => Array.from(document.querySelectorAll("#tabs .tab")).filter((b) => b.offsetParent !== null).map((b) => b.textContent + (b.classList.contains("active") ? "*" : "")));
    check("PH6 tabs: Terminal (open) · Reader · Shell · Diff", JSON.stringify(tabs) === JSON.stringify(["Terminal*", "Reader", "Shell", "Diff"]), tabs);
    check("PH6 the tabs are 44 px and none is cut", small(await boxes(page, "#tabs .tab")).length === 0 && (await overflow(page)).length === 0, [await boxes(page, "#tabs .tab"), await overflow(page)]);
    // PH8: the key bar under the terminal.
    check("PH8 the key bar is under the terminal", await visible(page, "#keys") && (await boxes(page, "#keys button")).length >= 5);
    // PH10: full screen in the head.
    await page.click("#full-btn");
    check("PH10 full screen from the head", await waitFor(page, () => document.getElementById("app").classList.contains("full")));
    await page.click("#full-exit");
    check("PH10 …and back", await waitFor(page, () => !document.getElementById("app").classList.contains("full")));
    await page.click("#tabs .tab[data-tab='chat']");
    check("PH6 Reader shows the conversation as text", await waitFor(page, () => /reset token model/.test((document.getElementById("reader-body") || {}).textContent || "")));
    check("PH10 Stop is one tap away while it works", await visible(page, "#chat-stop"));
    // PH7: the Reader's text size and full screen.
    await openActs(page);
    const actRows = await texts(page, "#act-list .act-label, #act-list .act-sub");
    check("PH9 ⋯: Commit… · Push · Open PR · Merge", ["Commit…", "Push", "Open PR", "Merge"].every((w) => actRows.indexOf(w) >= 0), actRows);
    check("PH10 ⋯ holds Stop", actRows.indexOf("Stop") >= 0, actRows);
    check("PH12 ⋯ holds Verify", actRows.indexOf("Verify") >= 0, actRows);
    check("PH8 ⋯ holds Edit keys…", actRows.indexOf("Edit keys…") >= 0, actRows);
    check("PH16 ⋯ holds Classic layout under Experimental", actRows.indexOf("Experimental") === actRows.indexOf("Classic layout") - 1, actRows);
    check("PH13 ⋯ holds Shared files, Recently closed, Paired phones", ["Shared files", "Recently closed", "Paired phones"].every((w) => actRows.indexOf(w) >= 0), actRows);
    check("PH7 ⋯ holds Reader text", actRows.indexOf("Reader text") >= 0, actRows);
    check("PH9 ⋯'s rows are 44 px", small(await boxes(page, "#act-list .act-row")).length === 0, small(await boxes(page, "#act-list .act-row")));
    const size0 = await page.evaluate(() => getComputedStyle(document.getElementById("reader-body")).getPropertyValue("--rd-size"));
    await page.click("#act-list .fl-size-btn[aria-label='Larger Reader text']");
    const size1 = await page.evaluate(() => getComputedStyle(document.getElementById("reader-body")).getPropertyValue("--rd-size"));
    check("PH7 A+ makes the Reader's text larger", parseInt(size1, 10) > parseInt(size0, 10), [size0, size1]);
    // PH9: Push asks first.
    const pushes0 = S.posts.filter((x) => /push-branch$/.test(x.path)).length;
    await tapText(page, "#act-list", "Push");
    const askT = await page.evaluate(() => (document.getElementById("ask-title") || {}).textContent || "");
    check("PH9 Push asks once before it pushes", /Push this branch\?/.test(askT) && S.posts.filter((x) => /push-branch$/.test(x.path)).length === pushes0, askT);
    await page.click("#ask-ok");
    check("PH9 …and the confirming tap pushes", await waitFor(page, () => true) && (await (async () => { for (let i = 0; i < 20 && !S.posts.some((x) => /push-branch$/.test(x.path)); i++) await sleep(100); return S.posts.some((x) => /push-branch$/.test(x.path)); })()));
    await sleep(500);
    await openActs(page);
    await tapText(page, "#act-list", "Merge");
    const askM = await page.evaluate(() => (document.getElementById("ask-title") || {}).textContent || "");
    check("PH9 Merge asks once before it merges", /Merge this PR\?/.test(askM) && !S.posts.some((x) => /merge-pr$/.test(x.path)), askM);
    await page.click("#ask-cancel");
    await sleep(300);
    await openActs(page);
    await tapText(page, "#act-list", "Commit…");
    check("PH9 Commit… opens the commit sheet", await waitFor(page, () => !document.getElementById("commit-sheet").classList.contains("hidden")));
    await closeSheets(page);
    await openActs(page);
    await tapText(page, "#act-list", "Edit keys…");
    check("PH8 ⋯ › Edit keys… opens the keys editor", await waitFor(page, () => !document.getElementById("keys-sheet").classList.contains("hidden")));
    await closeSheets(page);
    // PH9: the Diff tab.
    await page.click("#tabs .tab[data-tab='diff']");
    check("PH9 the Diff tab shows the diff", await waitFor(page, () => /request_reset/.test(document.getElementById("diff-body").textContent)));
    // PH11: the paperclip in Tell it something….
    await page.click("#tabs .tab[data-tab='agent']");
    await sleep(300);
    check("PH11 Tell it something… has a 44 px paperclip", (await boxes(page, "#hub-attach")).length === 1 && small(await boxes(page, "#hub-attach")).length === 0, await boxes(page, "#hub-attach"));
    await page.setInputFiles("#hub-file", { name: "shot.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
    check("PH11 a picked file goes into the message as its code, with a chip", await waitFor(page, () => /file:ab12/.test(document.getElementById("compose").value) && !document.getElementById("hub-chips").classList.contains("hidden")));
    // OD-76: the open-on choice is kept.
    await page.click("#back-btn");
    await waitFor(page, () => document.getElementById("app").getAttribute("data-screen") === "home");
    await openHomeMore(page);
    await tapText(page, "#home-sheet-list", "Open sessions on the Reader");
    // One at work: docs-site needs you, so it is under Go through them, not a row.
    await openSession(page, "api-auth");
    check("PH6 Open sessions on the Reader: a session opens on Reader", await page.evaluate(() => (document.querySelector("#tabs .tab.active") || {}).textContent) === "Reader");
    await page.click("#back-btn");
    await sleep(300);
    // PH16: Classic layout, under Experimental.
    await openHomeMore(page);
    await Promise.all([page.waitForNavigation({ timeout: 8000 }).catch(() => null), tapText(page, "#home-sheet-list", "Classic layout")]);
    await page.waitForLoadState("load").catch(() => null);
    await waitFor(page, () => !document.documentElement.classList.contains("v1") && !!document.getElementById("app") && document.getElementById("app").classList.contains("flock"), null, 8000);
    const classic = await page.evaluate(() => ({ v1: document.documentElement.classList.contains("v1"), flock: document.getElementById("app").classList.contains("flock"), stored: localStorage.getItem("mf_m_layout") }));
    check("PH16 Classic layout opens 0.24's page", !classic.v1 && classic.flock && /classic/.test(classic.stored || ""), classic);
    check("no page errors (a phone that may type)", page.__errors.length === 0, page.__errors);
    await ctx.close();

    // ================= the iPhone app's Follow ==============================
    S = freshState();
    ({ ctx, page } = await newPage(browser, { shell: true }));
    await openSession(page, "api-auth");
    await openActs(page);
    check("Follow: ⋯ offers Follow on the Lock Screen", (await texts(page, "#act-list .act-label")).indexOf("Follow on the Lock Screen") >= 0);
    await tapText(page, "#act-list", "Follow on the Lock Screen");
    await sleep(300);
    await openActs(page);
    const f1 = await texts(page, "#act-list .act-label");
    check("Follow: the followed session's ⋯ offers Stop following", f1.indexOf("Stop following on the Lock Screen") >= 0 && f1.indexOf("Follow on the Lock Screen") < 0, f1);
    await tapText(page, "#act-list", "Stop following on the Lock Screen");
    await sleep(300);
    await openActs(page);
    const f2 = await texts(page, "#act-list .act-label");
    const calls = await page.evaluate(() => window.__follows);
    check("Follow: Stop following calls the app's unfollow, and Follow comes back", JSON.stringify(calls) === JSON.stringify([["follow", "api-auth"], ["unfollow"]]) && f2.indexOf("Follow on the Lock Screen") >= 0, [calls, f2]);
    await ctx.close();

    // ================= a phone that may only answer =========================
    S = freshState();
    S.canType = false;
    ({ ctx, page } = await newPage(browser));
    await sleep(800);
    check("answer-only: Home shows Your list · 2", ((await texts(page, ".v1-list-row .v1-name"))[0] || "") === "Your list · 2");
    check("answer-only: no Dispatch bar (the gate refuses dispatch)", !(await visible(page, ".dsp-bar")));
    await page.click(".v1-list-row");
    await waitFor(page, () => document.querySelectorAll(".v1-your-list .fl-todo").length === 2);
    check("answer-only: the list reads, with no tick and no button", (await page.$$(".v1-your-list button.fl-todo-check, .v1-your-list .fl-todo-btn, .v1-your-list .fl-todo-undo")).length === 0 && (await page.$$(".v1-your-list .fl-todo")).length === 2);
    await page.click(".v1-back");
    await openHomeMore(page);
    const roMore = await texts(page, "#home-sheet-list .act-label");
    check("answer-only: ⋯ More has only what the gate lets it do", JSON.stringify(roMore) === JSON.stringify(["Your list", "Paired phones", "Open sessions on the Reader", "Classic layout"]), roMore);
    await tapText(page, "#home-sheet-list", "Paired phones");
    await waitFor(page, () => document.querySelectorAll("#phones-list .ph-row").length === 2);
    const phoneBtns = await page.evaluate(() => Array.from(document.querySelectorAll("#phones-list .ph-row")).map((r) => Array.from(r.querySelectorAll("button")).map((b) => b.textContent)));
    check("answer-only: Paired phones offers only signing this phone out", JSON.stringify(phoneBtns) === JSON.stringify([["Sign out"], []]), phoneBtns);
    await closeSheets(page);
    await openSession(page, "api-auth");
    const roTabs = await page.evaluate(() => Array.from(document.querySelectorAll("#tabs .tab")).filter((b) => b.offsetParent !== null).map((b) => b.textContent));
    check("answer-only: tabs Terminal · Reader · Diff (no Shell: the gate refuses its socket)", JSON.stringify(roTabs) === JSON.stringify(["Terminal", "Reader", "Diff"]), roTabs);
    await page.click("#tabs .tab[data-tab='chat']");
    check("answer-only: Reader leaves Loading… for the conversation", await waitFor(page, () => /reset token model/.test(document.getElementById("reader-body").textContent), null, 6000), await page.$eval("#reader-body", (e) => e.textContent.slice(0, 80)));
    await page.click("#tabs .tab[data-tab='diff']");
    check("answer-only: Diff leaves Loading… for the diff", await waitFor(page, () => /request_reset/.test(document.getElementById("diff-body").textContent), null, 6000), await page.$eval("#diff-body", (e) => e.textContent.slice(0, 80)));
    await openActs(page);
    check("answer-only: the session's ⋯ has no button but Close", (await page.$$("#act-list button")).length === 0);
    await closeSheets(page);
    const acts = S.refused.filter((r) => r.method !== "GET");
    check("answer-only: no tap sent anything the gate refuses", acts.length === 0, acts);
    check("no page errors (a phone that may only answer)", page.__errors.length === 0, page.__errors);
    await ctx.close();

    // ================= light, and large text ================================
    for (const theme of ["light", "dark"]) {
      S = freshState();
      ({ ctx, page } = await newPage(browser, { theme }));
      // Large text: everything 1.3 times its size, as at the largest text
      // setting short of the accessibility sizes. The page's px sizes do not
      // follow the browser's text size, so the same thing is done the way a
      // zoom does it: 390 / 1.3 = 300 CSS px of width for the same layout.
      await page.setViewportSize({ width: 300, height: 650 });
      await sleep(600);
      check("390 px at 1.3× text, " + theme + ": Home fits", (await overflow(page)).length === 0, await overflow(page));
      await openHomeMore(page);
      check("390 px at 1.3× text, " + theme + ": ⋯ More fits", (await overflow(page)).length === 0, await overflow(page));
      await closeSheets(page);
      await openSession(page, "api-auth");
      check("390 px at 1.3× text, " + theme + ": the session's head and tabs fit", (await overflow(page)).length === 0, await overflow(page));
      await openActs(page);
      check("390 px at 1.3× text, " + theme + ": the session's ⋯ fits", (await overflow(page)).length === 0, await overflow(page));
      await ctx.close();
    }
  } catch (e) {
    check("harness ran to the end", false, String(e && e.stack || e));
  } finally {
    await browser.close();
  }
  const bad = results.filter((r) => !r.ok).length;
  console.log("\n" + (results.length - bad) + "/" + results.length + " checks passed");
  process.exit(bad ? 1 : 0);
})();
