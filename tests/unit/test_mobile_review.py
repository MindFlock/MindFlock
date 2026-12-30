"""The phone page's Ready to check group (backend/web/static/mobile-review.js).

Check cards (docs/vision/todo.md "Check cards", GET /api/todo/review) as a
group on the Flock Home, right after Needs you and before To-do. The wiring
is read as text; the counting rules run under node; the group itself is
driven in a headless Chrome with fetch stubbed (a 404, no cards, a card's
row, expanding it, Works / Doesn't, Looks good, Send back with a note, Have
an agent check, an error said in the card, the session link).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
REVIEW = STATIC / "mobile-review.js"
MOBILE = STATIC / "mobile.js"
HTML = STATIC / "mobile.html"
CSS = STATIC / "mobile.css"
PLAYWRIGHT = ROOT / "frontend" / "node_modules" / "playwright-core" / "package.json"


def _chrome() -> str:
    return os.environ.get("MF_CHROME") or "/usr/bin/google-chrome"


# --- wiring -----------------------------------------------------------------


def test_loaded_before_mobile_js_as_a_seam():
    html = HTML.read_text()
    assert '<script src="/mobile-review.js"></script>' in html
    assert html.index("/mobile-review.js") < html.index('<script src="/mobile.js">')


def test_home_folds_it_with_todo_into_the_summary_line():
    js = MOBILE.read_text()
    init = js[js.index("  function flockInit() {") :]
    # Ready to check, then To-do, inside the one summary line's list, which
    # Home puts first.
    review = init.index("flockEls.digestBody.appendChild(flockEls.review);")
    todo = init.index("flockEls.digestBody.appendChild(flockEls.todo);")
    assert review < todo
    home = js[js.index("  function flockHome(") : js.index("  var FLOCK_CLEARED_MS")]
    assert "list.appendChild(flockEls.digest)" in home
    assert home.index("list.appendChild(flockEls.digest)") < home.index(
        "f.needs.forEach"
    )
    # The line's counts come from the list itself, and it hears every redraw;
    # so does Home, whose rows read "Ready to check" from the same list.
    assert "changed: function () { flockDigestPaint(); flockHome(); }," in init
    assert "R.count()" in js
    assert "window.MindFlockHomeReview.mount(flockEls.review, {" in js
    assert 'flockEls.review.className = "fl-group fl-g-review hidden";' in js


def test_refreshes_with_home_and_on_the_event():
    js = MOBILE.read_text()
    home = js[js.index("  function flockHome(") : js.index("  var FLOCK_CLEARED_MS")]
    # Read after every poll of the list, beside Home's other parts.
    side = js[js.index("  function flockSideReads(") :][:900]
    assert "window.MindFlockHomeReview.refresh();" in side
    poll = js[js.index("  function poll(") :]
    assert "    flockSideReads();" in poll[: poll.index("  function schedulePoll(")]
    # A note being typed holds Home's redraw.
    assert "window.MindFlockHomeReview.holding()" in home
    on_event = js[js.index("  voice.onEvent = function (f) {") :][:1200]
    assert "reviewOnEvent(f);" in on_event
    handler = js[js.index("  function reviewOnEvent(f) {") :][:300]
    assert 'f.event === "todo.review"' in handler
    assert "window.MindFlockHomeReview.refresh(true)" in handler


def test_no_blocking_dialogs_and_the_contract_routes():
    src = REVIEW.read_text()
    for banned in ("prompt(", "alert(", "confirm("):
        assert banned not in src
    assert '"/api/todo/review"' in src
    for path in ('"/step"', '"/verdict"', '"/check"'):
        assert path in src
    css = CSS.read_text()
    assert ".fl-g-review" in css and ".fl-rv-pill" in css
    # Thumb-sized buttons, like the rest of Home.
    pill = css[css.index("#app .fl-rv-pill {") :]
    assert "min-height: 44px;" in pill[: pill.index("}")]


# --- the counting rules, under node ------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_proof_diff_and_open_rules():
    cards = [
        {
            "id": "rv_a",
            "finished_at": 10,
            "verdict": {"state": "open"},
            "claims": [
                {"text": "a", "evidence": {"result": "pass"}},
                {"text": "b", "evidence": {"result": "fail"}},
                {"text": "c", "evidence": {"result": "pass"}},
                {"text": "d", "evidence": {"result": "none"}},
            ],
            "diff": {"files": 4, "added": 120, "removed": 8},
        },
        {
            "id": "rv_b",
            "finished_at": 20,
            "verdict": {"state": "open"},
            "claims": [{"text": "x", "evidence": {"result": "none"}}],
            "diff": {"files": 1, "added": 0, "removed": 3},
        },
        {"id": "rv_c", "finished_at": 30, "verdict": {"state": "looks_good"}},
        {"id": "rv_d", "finished_at": 5, "claims": []},
    ]
    script = (
        "var R = require(%s);\n"
        "var cards = %s;\n"
        "console.log(JSON.stringify({\n"
        "  open: R._open(cards).map(function (c) { return c.id; }),\n"
        "  proof: cards.map(R._proof),\n"
        "  diff: cards.slice(0, 2).map(R._diff),\n"
        "}));\n"
    ) % (json.dumps(str(REVIEW)), json.dumps(cards))
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    # Open ones only, newest first; a card with no verdict yet is open.
    assert out["open"] == ["rv_b", "rv_a", "rv_d"]
    assert out["proof"] == ["3 of 4 checked", "claims, no proof", "", ""]
    assert out["diff"] == ["+120 −8 · 4 files", "+0 −3 · 1 file"]


# --- the group in a real browser ----------------------------------------------

HARNESS = r"""
const path = require("path");
const fs = require("fs");
const ROOT = process.env.MF_ROOT;
const { chromium } = require(path.join(ROOT, "frontend", "node_modules", "playwright-core"));
const STATIC = path.join(ROOT, "backend", "web", "static");
const css = fs.readFileSync(path.join(STATIC, "mobile.css"), "utf8");
const src = fs.readFileSync(path.join(STATIC, "mobile-review.js"), "utf8");

const CARD = {
  id: "rv_auth", session: "auth-fix", title: "Fix the login redirect loop",
  branch: "emandel2630/auth-fix", base: "main", ahead: 3,
  diff: { files: 4, added: 120, removed: 8 },
  pr: { number: 512, url: "https://example.invalid/pr/512", state: "open" },
  finished_at: 100,
  claims: [
    { text: "Login no longer loops", evidence: { result: "pass", how: "pytest tests/test_login.py", by: "agent" } },
    { text: "Old sessions still work", evidence: { result: "fail", how: "ran the e2e", by: "independent" } },
    { text: "Docs updated", evidence: { result: "none" } },
  ],
  steps: [
    { text: "Sign in on the phone", expect: "You land on Home", result: null },
    { text: "Sign out and back in", expect: "No loop", result: null },
  ],
  verdict: { state: "open" },
  check: null,
};

const out = [];
function check(name, ok, info) { out.push((ok ? "PASS " : "FAIL ") + name + (ok ? "" : " :: " + JSON.stringify(info))); }

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.MF_CHROME, args: ["--no-sandbox"] });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.on("pageerror", (e) => out.push("FAIL pageerror :: " + e.message));
  await page.setContent(
    "<!doctype html><html><head><style>" + css + "</style></head><body>" +
    "<div id='app' class='flock'><div id='home-list'><section id='rv' class='fl-group fl-g-review hidden'></section></div></div>" +
    "</body></html>");
  await page.evaluate(() => {
    window.calls = [];
    window.opened = [];
    window.reply = { "GET /api/todo/review": { status: 404, body: { detail: "Not Found" } } };
    window.fetch = (url, opts) => {
      const method = (opts && opts.method) || "GET";
      const body = opts && opts.body ? JSON.parse(opts.body) : null;
      window.calls.push({ method, url, body });
      const r = window.reply[method + " " + url] || { status: 200, body: {} };
      return Promise.resolve({ ok: r.status < 400, status: r.status, json: () => Promise.resolve(r.body) });
    };
    window.prompt = window.alert = window.confirm = () => { window.blocked = true; };
  });
  await page.addScriptTag({ content: src });
  const settle = () => page.waitForTimeout(60);

  // 404: no group at all.
  await page.evaluate(() => MindFlockHomeReview.mount(document.getElementById("rv"), {
    has: (t) => t === "auth-fix", name: (t) => "Auth fix", open: (t) => window.opened.push(t),
  }));
  await settle();
  let s = await page.evaluate(() => ({ hidden: document.getElementById("rv").classList.contains("hidden"), html: document.getElementById("rv").innerHTML }));
  check("404 draws nothing", s.hidden && s.html === "", s);

  // No cards: nothing either.
  await page.evaluate(() => { window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [] } }; MindFlockHomeReview.refresh(true); });
  await settle();
  s = await page.evaluate(() => document.getElementById("rv").classList.contains("hidden"));
  check("no cards draws nothing", s, s);

  // A card: the row.
  await page.evaluate((c) => {
    window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [c, Object.assign({}, c, { id: "rv_done", verdict: { state: "looks_good" } })] } };
    MindFlockHomeReview.refresh(true);
  }, CARD);
  await settle();
  s = await page.evaluate(() => {
    const host = document.getElementById("rv");
    return {
      hidden: host.classList.contains("hidden"),
      head: host.querySelector(".fl-head").textContent,
      rows: host.querySelectorAll(".fl-rv").length,
      meta: host.querySelector(".fl-rv-meta").textContent,
      title: host.querySelector(".fl-rv-title").textContent,
      expanded: host.querySelector(".fl-rv-title").getAttribute("aria-expanded"),
    };
  });
  check("group shows with its header and count", !s.hidden && s.head === "To check1" && s.rows === 1, s);
  check("row: title", s.title === "Fix the login redirect loop", s);
  check("row: session, diff, PR, proof", s.meta.includes("Auth fix") && s.meta.includes("+120 −8 · 4 files") &&
        s.meta.includes("PR #512") && s.meta.includes("2 of 3 checked") && s.meta.includes("1 failed"), s);
  check("row starts folded", s.expanded === "false", s);

  // The session name opens the session and does not fold/unfold.
  await page.click(".fl-rv-session");
  s = await page.evaluate(() => ({ opened: window.opened, exp: document.querySelector(".fl-rv-title").getAttribute("aria-expanded") }));
  check("session name opens it", s.opened.length === 1 && s.opened[0] === "auth-fix" && s.exp === "false", s);

  // Expand.
  await page.click(".fl-rv-title");
  s = await page.evaluate(() => ({
    marks: [...document.querySelectorAll(".fl-rv-mark")].map((m) => m.textContent),
    hows: [...document.querySelectorAll(".fl-rv-claim .fl-rv-how")].map((m) => m.textContent),
    steps: [...document.querySelectorAll(".fl-rv-step-text")].map((m) => m.textContent),
    pills: [...document.querySelectorAll(".fl-rv-actions .fl-rv-pill")].map((m) => m.textContent),
    h: Math.min(...[...document.querySelectorAll(".fl-rv-pill")].map((b) => b.getBoundingClientRect().height)),
  }));
  check("claims with marks", JSON.stringify(s.marks) === JSON.stringify(["✓", "✗", "?"]), s);
  check("claims say how", s.hows[0].includes("pytest") && s.hows[1].includes("another agent") && s.hows[2] === "the agent says so; not checked", s);
  check("steps listed", s.steps.length === 2, s);
  check("three buttons", JSON.stringify(s.pills) === JSON.stringify(["Looks good", "Send back", "Have an agent check"]), s);
  check("thumb-sized buttons", s.h >= 44, s);

  // Works on step 1.
  await page.click(".fl-rv-step:nth-child(1) .fl-rv-works");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    pressed: document.querySelector(".fl-rv-step:nth-child(1) .fl-rv-works").getAttribute("aria-pressed"),
  }));
  check("Works posts the step", s.call && s.call.url === "/api/todo/review/rv_auth/step" && s.call.body.index === 0 && s.call.body.result === "works" && s.pressed === "true", s);

  // Doesn't fails on the server: it rolls back and says so in the card.
  await page.evaluate(() => { window.reply["POST /api/todo/review/rv_auth/step"] = { status: 500, body: { detail: "disk full" } }; });
  await page.click(".fl-rv-step:nth-child(2) .fl-rv-doesnt");
  await settle();
  s = await page.evaluate(() => ({
    err: (document.querySelector(".fl-rv-err") || {}).textContent,
    pressed: document.querySelector(".fl-rv-step:nth-child(2) .fl-rv-doesnt").getAttribute("aria-pressed"),
  }));
  check("an error is said in the card", s.err && s.err.includes("disk full") && s.pressed === "false", s);
  await page.evaluate(() => { delete window.reply["POST /api/todo/review/rv_auth/step"]; });

  // Have an agent check.
  await page.evaluate((c) => {
    window.reply["POST /api/todo/review/rv_auth/check"] = { status: 200, body: { ok: true, session: "check-auth" } };
    window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [Object.assign({}, c, { check: { session: "check-auth", state: "running" } })] } };
  }, CARD);
  await page.click("text=Have an agent check");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    label: [...document.querySelectorAll(".fl-rv-actions .fl-rv-pill")].map((m) => [m.textContent, m.disabled]),
    err: document.querySelector(".fl-rv-err"),
  }));
  check("Have an agent check posts /check", s.call.url === "/api/todo/review/rv_auth/check" && !s.err, s);
  check("…and the button says it is checking", JSON.stringify(s.label[2]) === JSON.stringify(["Agent checking…", true]), s);

  // Send back: the note box opens inline; Send posts the verdict with it.
  await page.click(".fl-rv-actions >> text=Send back");
  s = await page.evaluate(() => ({ box: !!document.querySelector(".fl-rv-note-box"), focused: document.activeElement && document.activeElement.className }));
  check("Send back opens a note box", s.box && s.focused === "fl-rv-note-box", s);
  await page.fill(".fl-rv-note-box", "Old sessions still break");
  // A refresh while typing must not redraw under the thumb.
  await page.evaluate(() => MindFlockHomeReview.refresh(true));
  await settle();
  s = await page.evaluate(() => ({ holding: MindFlockHomeReview.holding(), v: document.querySelector(".fl-rv-note-box").value, focused: document.activeElement.className }));
  check("typing holds redraws", s.holding && s.v === "Old sessions still break" && s.focused === "fl-rv-note-box", s);
  await page.evaluate(() => {
    window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [] } };
  });
  await page.click(".fl-rv-note >> text=Send back");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    hidden: document.getElementById("rv").classList.contains("hidden"),
  }));
  check("Send back posts the verdict and note", s.call.url === "/api/todo/review/rv_auth/verdict" &&
        s.call.body.verdict === "send_back" && s.call.body.note === "Old sessions still break", s);
  check("…and the card leaves", s.hidden, s);

  // Looks good.
  await page.evaluate((c) => {
    window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [c] } };
    MindFlockHomeReview.refresh(true);
  }, CARD);
  await settle();
  await page.click(".fl-rv-title");
  await page.evaluate(() => { window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [] } }; });
  await page.click("text=Looks good");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    cards: document.querySelectorAll("#rv .fl-rv-title").length,
    undo: (document.querySelector("#rv .fl-rv-undo-text") || {}).textContent,
    undoBtn: !!document.querySelector("#rv .fl-rv-undo-btn"),
  }));
  check("Looks good posts the verdict", s.call.url === "/api/todo/review/rv_auth/verdict" && s.call.body.verdict === "looks_good" && !("note" in s.call.body), s);
  // Nothing shipped, so the server can reopen it: the card leaves and an
  // Undo line takes its place for a while (the group stays until it goes).
  check("…and the card leaves, with Undo in its place", s.cards === 0 && s.undo === "Marked as checked: Fix the login redirect loop" && s.undoBtn, s);

  // A card with no proof at all.
  await page.evaluate((c) => {
    const bare = Object.assign({}, c, { claims: [{ text: "Did it", evidence: { result: "none" } }], steps: [], pr: null });
    window.reply["GET /api/todo/review"] = { status: 200, body: { cards: [bare] } };
    MindFlockHomeReview.refresh(true);
  }, CARD);
  await settle();
  s = await page.evaluate(() => document.querySelector(".fl-rv-meta").textContent);
  check("claims, no proof", s.includes("claims, no proof") && !s.includes("PR #"), s);

  check("no prompt/alert/confirm", !(await page.evaluate(() => window.blocked)), null);
  await browser.close();
  console.log(out.join("\n"));
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.skipif(
    not PLAYWRIGHT.exists(), reason="frontend/node_modules has no playwright-core"
)
@pytest.mark.skipif(
    not Path(_chrome()).exists(), reason="no Chrome binary (set MF_CHROME)"
)
def test_ready_to_check_in_headless_chrome(tmp_path):
    script = tmp_path / "review_browser.js"
    script.write_text(HARNESS)
    env = dict(os.environ, MF_ROOT=str(ROOT), MF_CHROME=_chrome())
    res = subprocess.run(
        ["node", str(script)],
        capture_output=True,
        text=True,
        timeout=180,
        env=env,
        cwd=str(ROOT),
    )
    lines = res.stdout.splitlines()
    failed = [ln for ln in lines if ln.startswith("FAIL ")]
    passed = [ln for ln in lines if ln.startswith("PASS ")]
    assert res.returncode == 0, "harness exit %d\n%s\n%s" % (
        res.returncode,
        res.stdout[-3000:],
        res.stderr[-2000:],
    )
    assert not failed, "\n".join(failed)
    assert len(passed) >= 20, res.stdout
