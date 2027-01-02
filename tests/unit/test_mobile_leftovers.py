"""Left over on the phone (the owner's pick, "Everything"): the folders deleted
sessions left, with Put back and Move to Trash, in the desktop's words.

- The words twin (backend/web/static/mobile-tidy-words.js) is generated from
  frontend/src/components/tidy/tidyPhone.ts: a stale twin fails here.
- mobile-leftovers.js's rules run under node; the page's wiring is read as
  text (the ⋯ row, the Delete line's Open Left over, a session working in
  place keeps its folder, the script tags, the gate).
- The sheet itself runs in headless Chrome against a stand-in server
  (MF_CHROME and frontend/node_modules, else skipped).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
LO = STATIC / "mobile-leftovers.js"
TWIN = STATIC / "mobile-tidy-words.js"
MOBILE = STATIC / "mobile.js"
HTML = STATIC / "mobile.html"
FRONT = ROOT / "frontend"
ACTIONS = FRONT / "src" / "lib" / "sessionActions.ts"
VITE = FRONT / "node_modules" / "vite" / "package.json"
PLAYWRIGHT = FRONT / "node_modules" / "playwright-core" / "package.json"

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _chrome() -> str:
    return os.environ.get("MF_CHROME") or "/usr/bin/google-chrome"


def node(expr: str):
    code = (
        "const fs=require('fs');"
        f"new Function(fs.readFileSync({json.dumps(str(TWIN))},'utf8')"
        "+';globalThis.T=MindFlockTidyWords;')();"
        f"const L=require({json.dumps(str(LO))});"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# --------------------------------------------------------------------------- #
# The words twin
# --------------------------------------------------------------------------- #
@needs_node
@pytest.mark.skipif(not VITE.exists(), reason="frontend/node_modules has no vite")
def test_the_words_twin_is_generated_from_the_desktop_model():
    out = subprocess.run(
        ["node", "scripts/build-tidy-words.mjs", "--stdout"],
        cwd=str(FRONT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout == TWIN.read_text(encoding="utf-8"), (
        "mobile-tidy-words.js is stale: in frontend/, "
        "node scripts/build-tidy-words.mjs"
    )


def test_the_twin_says_where_it_comes_from_and_names_no_local_path():
    text = TWIN.read_text(encoding="utf-8")
    assert "GENERATED from it" in text and "tidyPhone.ts" in text
    assert "/Users/" not in text and "/home/" not in text


@needs_node
def test_the_twin_says_the_desktops_sentences():
    got = node("""{
        why: T.heldLine({why: "Its session was deleted.", trash: true}),
        ask: T.emptyBody({bytes: 1258291}),
        moved: T.emptiedLine({emptied: [{id: "a", bytes: 1258291}], kept: {}, bytes: 1258291}, () => "flaky-ci"),
        back: T.putBackLine({back: [{id: "h", path: "/x/w", shown: "~/w", note: "", title: "w", start: true}], kept: {}}, () => "w"),
        start: T.startHere({back: [{id: "h", path: "/x/w", note: "", title: "w", start: true}], kept: {}}),
        // Its Recently closed row is still there: Reopen, never Start.
        rback: T.putBackLine({back: [{id: "h", path: "/x/w", shown: "~/w", note: "", title: "w", start: true, reopen: {id: "c1", title: "w"}}], kept: {}}, () => "w"),
        rstart: T.startHere({back: [{id: "h", path: "/x/w", note: "", title: "w", start: true, reopen: {id: "c1", title: "w"}}], kept: {}}),
        reopen: T.reopenHere({back: [{id: "h", path: "/x/w", note: "", title: "w", start: true, reopen: {id: "c1", title: "w"}}], kept: {}}),
        label: T.START_HERE,
        empty: T.HELD_EMPTY,
        others: T.othersText(["vim"]),
        seen: T.seenOf([{id: "a"}, {id: "b", trash: false}]),
    }""")
    assert got["why"].startswith("Its session was deleted.")
    assert got["ask"] == (
        "Moves it to the Trash. It leaves your disk when you empty the Trash."
    )
    assert got["moved"] == (
        "Moved flaky-ci to the Trash (1.2 MB). It leaves your disk when you "
        "empty the Trash."
    )
    assert (
        got["back"] == "w is back in ~/w. Its session is no longer in Recently closed."
    )
    assert got["start"] == {"path": "/x/w", "title": "w"}
    assert got["rback"] == "w is back in ~/w."
    assert got["rstart"] is None
    assert got["reopen"] == {"id": "c1", "title": "w"}
    assert got["label"] == "Start a session here"
    assert got["empty"].startswith("Nothing put away.")
    assert got["others"].startswith(
        "Also in use by programs MindFlock didn't start: vim."
    )
    assert got["seen"] == {"a": 0}


# --------------------------------------------------------------------------- #
# The sheet's rules
# --------------------------------------------------------------------------- #
@needs_node
def test_rows_names_and_sizes():
    got = node("""[
        L.heldRows({held: {items: [{id: "a"}]}}).length,
        L.heldRows({}).length,
        L.heldRows(null).length,
        L.rowName({title: "flaky-ci", path: "/p/flaky-ci_18f6"}),
        L.rowName({path: "/p/flaky-ci_18f6/"}),
        L.rowName({path: "C:\\\\w\\\\api_1"}),
        L.rowName({id: "h1"}),
        L.sizeAge({bytes: 1258291}, T),
        L.sizeAge({bytes: 1258291, at: Date.now() / 1000 - 7200}, T),
    ]""")
    assert got == [
        1,
        0,
        0,
        "flaky-ci",
        "flaky-ci_18f6",
        "api_1",
        "h1",
        "1.2 MB",
        "1.2 MB \u00b7 2h ago",
    ]


# --------------------------------------------------------------------------- #
# The page's wiring
# --------------------------------------------------------------------------- #
def test_loaded_before_mobile_js_words_first():
    html = HTML.read_text()
    words = html.index('<script src="/mobile-tidy-words.js"></script>')
    sheet = html.index('<script src="/mobile-leftovers.js"></script>')
    assert words < sheet < html.index('<script src="/mobile.js">')


def test_an_answer_only_phone_may_load_the_files_but_gets_no_row():
    for path in ("/mobile-tidy-words.js", "/mobile-leftovers.js"):
        assert phone_gate.answer_only_allowed("http", "GET", path), path
    # The routes stay the owner's: the gate never opens them to such a phone.
    for path in ("/api/leftovers/put-back", "/api/leftovers/empty"):
        assert not phone_gate.answer_only_allowed("http", "POST", path), path
    src = MOBILE.read_text()
    assert (
        'if (flock.v1 && mayAct) {\n      row("Recently closed", "reopen a session '
        'you closed", openRecentSheet);\n      if (window.MindFlockLeftovers) '
        'row("Left over",' in src
    )
    assert '!flock.v1 && mayAct && window.MindFlockLeftovers) row("Left over",' in src


def test_a_delete_says_the_desktops_words_and_opens_left_over():
    src = MOBILE.read_text()
    desk = ACTIONS.read_text()
    # In place: the desktop's question, and the folder and branch are kept.
    in_place = re.search(r'return "(Removes this session\. [^"]+)";', desk).group(1)
    assert 'var DELETE_IN_PLACE = "%s";' % in_place in src
    assert "msg.textContent = inPlace ? DELETE_IN_PLACE : DELETE_CHECKING;" in src
    assert 'if (title.indexOf("::") < 0 && !inPlace) {' in src
    assert '" \u2014 its folder and branch were kept", 6000);' in src
    # A branch that went says so, as the desktop's toast does.
    went = re.search(r'export const BRANCH_WENT = "([^"]+)";', desk).group(1)
    assert 'var BRANCH_WENT = "%s";' % went in src
    # This computer's folder: the line opens Left over.
    assert '"Open Left over", openLeftOver, 6000);' in src
    assert 'OPEN_LEFT_OVER = "Open Left over"' in desk


def test_start_a_session_here_is_the_existing_start_in_place():
    src = MOBILE.read_text()
    assert (
        "body: JSON.stringify({ title: title, repo_path: path, in_place: true }),"
        in src
    )
    assert "start: startInFolder," in src


# --------------------------------------------------------------------------- #
# The sheet in a browser
# --------------------------------------------------------------------------- #
HARNESS = r"""
const path = require("path");
const fs = require("fs");
const ROOT = process.env.MF_ROOT;
const { chromium } = require(path.join(ROOT, "frontend", "node_modules", "playwright-core"));
const STATIC = path.join(ROOT, "backend", "web", "static");
const css = fs.readFileSync(path.join(STATIC, "mobile.css"), "utf8");
const words = fs.readFileSync(path.join(STATIC, "mobile-tidy-words.js"), "utf8");
const src = fs.readFileSync(path.join(STATIC, "mobile-leftovers.js"), "utf8");

const now = Date.now() / 1000;
const ROWS = [
  { id: "h1", title: "flaky-ci", path: "/home/sam/.mindflock/worktrees/a/flaky-ci_1", bytes: 417792, at: now - 60,
    why: "Its session was deleted. Its commits stay in the acme-web repository.", trash: true },
  { id: "h2", title: "docs-refresh", path: "/home/sam/.mindflock/worktrees/a/docs-refresh_2", bytes: 1258291, at: now - 7200,
    why: "Its session was deleted.", trash: true },
];

const out = [];
function check(name, ok, info) { out.push((ok ? "PASS " : "FAIL ") + name + (ok ? "" : " :: " + JSON.stringify(info))); }

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.MF_CHROME, args: ["--no-sandbox"] });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.on("pageerror", (e) => out.push("FAIL pageerror :: " + e.message));
  await page.setContent("<!doctype html><html class='v1'><head><style>" + css + "</style></head><body><div id='app'></div></body></html>");
  await page.evaluate((rows) => {
    window.calls = [];
    window.started = [];
    window.reopened = [];
    window.reply = { "GET /api/leftovers": { status: 200, body: { held: { items: rows } } } };
    window.fetch = (url, opts) => {
      const method = (opts && opts.method) || "GET";
      const body = opts && opts.body ? JSON.parse(opts.body) : null;
      window.calls.push({ method, url, body });
      const r = window.reply[method + " " + url] || { status: 200, body: {} };
      return Promise.resolve({ ok: r.status < 400, status: r.status, json: () => Promise.resolve(r.body) });
    };
    window.prompt = window.alert = window.confirm = () => { window.blocked = true; };
  }, ROWS);
  await page.addScriptTag({ content: words });
  await page.addScriptTag({ content: src });
  const settle = () => page.waitForTimeout(80);
  // A tap straight on the element: these checks are about words and
  // requests, and Playwright's "stable" wait can stall under a loaded CI.
  const tap = (sel) => page.evaluate((q) => document.querySelector(q).click(), sel);
  await page.evaluate(() => MindFlockLeftovers.mount({
    name: (t) => t,
    start: (title, p) => { window.started.push([title, p]); return Promise.resolve(title); },
    reopen: (id, title) => { window.reopened.push([id, title]); return Promise.resolve(title); },
  }));
  await page.evaluate(() => MindFlockLeftovers.open());
  await settle();

  let s = await page.evaluate(() => ({
    open: !document.getElementById("lo-sheet").classList.contains("hidden"),
    title: document.querySelector("#lo-sheet .sheet-title").textContent,
    rows: [...document.querySelectorAll("#lo-list .lo-row")].map((r) => [...r.querySelectorAll(".sess-name,.sess-sub")].map((x) => x.textContent)),
    btns: [...document.querySelectorAll("#lo-list .lo-row:first-child button")].map((b) => b.textContent),
    h: Math.min(...[...document.querySelectorAll("#lo-list button")].map((b) => b.getBoundingClientRect().height)),
    wide: document.getElementById("lo-sheet").scrollWidth <= 390,
  }));
  check("opens as Left over", s.open && s.title === "Left over", s);
  check("rows: name, size and age, why", s.rows.length === 2 && s.rows[0][0] === "flaky-ci" && /KB · \d+m ago|KB · now|KB · 1m ago/.test(s.rows[0][1]) && s.rows[0][2].startsWith("Its session was deleted. Its commits stay in the acme-web repository."), s);
  check("each row: Move to Trash and Put back", JSON.stringify(s.btns) === JSON.stringify(["Move to Trash", "Put back"]), s);
  check("fits the phone", s.wide, s);

  // Move to Trash asks first, in the desktop's words; Cancel has focus.
  await tap("#lo-list .lo-row:first-child .lo-trash");
  await settle();
  s = await page.evaluate(() => ({
    q: [...document.querySelectorAll(".lo-ask > div")].slice(0, 2).map((d) => d.textContent),
    focus: document.activeElement && document.activeElement.textContent,
    posts: window.calls.filter((c) => c.method === "POST").length,
  }));
  check("asks before moving", s.q[0] === "Move flaky-ci to the Trash?" && s.q[1] === "Moves it to the Trash. It leaves your disk when you empty the Trash." && s.posts === 0, s);
  check("Cancel has the focus", s.focus === "Cancel", s);

  // A program MindFlock didn't start works there: asked once more, named.
  await page.evaluate(() => { window.reply["POST /api/leftovers/empty"] = { status: 409, body: { error: "in use", others: ["vim"], in_use: { h1: ["vim"] } } }; });
  await tap(".lo-trash-go");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    q: [...document.querySelectorAll(".lo-ask > div")].slice(0, 2).map((d) => d.textContent),
    go: (document.querySelector(".lo-trash-go") || {}).textContent,
  }));
  check("posts the row it showed", s.call.url === "/api/leftovers/empty" && JSON.stringify(s.call.body) === JSON.stringify({ ids: ["h1"], seen: { h1: 0 } }), s);
  check("in use: named, Move anyway", s.q[1].startsWith("Also in use by programs MindFlock didn't start: vim.") && s.go === "Move anyway", s);
  await page.evaluate((rows) => {
    window.reply["POST /api/leftovers/empty"] = { status: 200, body: { emptied: [{ id: "h1", bytes: 417792 }], kept: {}, bytes: 417792 } };
    window.reply["GET /api/leftovers"] = { status: 200, body: { held: { items: rows.slice(1) } } };
  }, ROWS);
  await tap(".lo-trash-go");
  await settle();
  s = await page.evaluate(() => ({
    call: window.calls.filter((c) => c.method === "POST").slice(-1)[0],
    result: document.getElementById("lo-result").textContent,
    rows: document.querySelectorAll("#lo-list .lo-row").length,
  }));
  check("Move anyway says anyway", s.call.body.anyway === true, s);
  check("says what moved, the row goes", s.result.startsWith("Moved flaky-ci to the Trash (408") && s.rows === 1, s);

  // Put back: where it is now, and the one next step.
  await page.evaluate(() => {
    window.reply["POST /api/leftovers/put-back"] = { status: 200, body: { back: [{ id: "h2", path: "/home/sam/.mindflock/worktrees/a/docs-refresh_2",
      shown: "~/.mindflock/worktrees/a/docs-refresh_2", note: "On its branch a/docs-refresh again.", title: "docs-refresh", start: true }], kept: {} } };
    window.reply["GET /api/leftovers"] = { status: 200, body: { held: { items: [] } } };
  });
  await tap("#lo-list .lo-put-back");
  await settle();
  s = await page.evaluate(() => ({
    result: document.getElementById("lo-result").firstChild.textContent,
    go: (document.getElementById("lo-start-here") || {}).textContent,
    empty: (document.querySelector(".lo-empty") || {}).textContent,
  }));
  check("Put back says where, and that the session is no longer in Recently closed",
    s.result === "docs-refresh is back in ~/.mindflock/worktrees/a/docs-refresh_2. On its branch a/docs-refresh again. Its session is no longer in Recently closed.", s);
  check("one button: Start a session here", s.go === "Start a session here", s);
  check("then nothing put away", (s.empty || "").startsWith("Nothing put away."), s);
  await tap("#lo-start-here");
  await settle();
  s = await page.evaluate(() => ({ started: window.started, open: !document.getElementById("lo-sheet").classList.contains("hidden") }));
  check("starts there, in place, and closes", JSON.stringify(s.started) === JSON.stringify([["docs-refresh", "/home/sam/.mindflock/worktrees/a/docs-refresh_2"]]) && !s.open, s);

  // Put back of a folder whose session is still in Recently closed: Reopen
  // (the session, its folder and its agent), and no Start a session here.
  await page.evaluate((rows) => {
    window.reply["GET /api/leftovers"] = { status: 200, body: { held: { items: rows.slice(1) } } };
    window.reply["POST /api/leftovers/put-back"] = { status: 200, body: { back: [{ id: "h2", path: "/home/sam/.mindflock/worktrees/a/docs-refresh_2",
      shown: "~/.mindflock/worktrees/a/docs-refresh_2", note: "", title: "docs-refresh", start: true, reopen: { id: "c2", title: "docs-refresh" } }], kept: {} } };
  }, ROWS);
  await page.evaluate(() => MindFlockLeftovers.open());
  await settle();
  await tap("#lo-list .lo-put-back");
  await settle();
  s = await page.evaluate(() => ({
    result: document.getElementById("lo-result").firstChild.textContent,
    reopen: (document.getElementById("lo-reopen") || {}).textContent,
    start: !!document.getElementById("lo-start-here"),
  }));
  check("Put back with its row: Reopen, not Start", s.result === "docs-refresh is back in ~/.mindflock/worktrees/a/docs-refresh_2." && s.reopen === "Reopen" && !s.start, s);
  await tap("#lo-reopen");
  await settle();
  s = await page.evaluate(() => ({ reopened: window.reopened, open: !document.getElementById("lo-sheet").classList.contains("hidden") }));
  check("reopens its row, and closes", JSON.stringify(s.reopened) === JSON.stringify([["c2", "docs-refresh"]]) && !s.open, s);

  check("no prompt/alert/confirm", !(await page.evaluate(() => window.blocked)), null);
  await browser.close();
  console.log(out.join("\n"));
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
"""


@needs_node
@pytest.mark.skipif(
    not PLAYWRIGHT.exists(), reason="frontend/node_modules has no playwright-core"
)
@pytest.mark.skipif(
    not Path(_chrome()).exists(), reason="no Chrome binary (set MF_CHROME)"
)
def test_left_over_in_headless_chrome(tmp_path):
    script = tmp_path / "leftovers_browser.js"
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
        res.stdout,
        res.stderr,
    )
    assert not failed, "\n".join(failed)
    assert len(passed) >= 14, res.stdout
