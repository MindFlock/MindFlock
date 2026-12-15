"""The phone's small controls take a 44 px tap (page-by-page sweep, 2026-12-14).

Measured on the phone (scripts/preview.py, 390 × 844 and 844 × 390), these
were under 44 px: a compact Needs-you card's pill (36), a landscape row's
Yes / No… / Done / Retry (26–28), the ask sheet's ‹ › (34 × 30), landscape
Home's + and ⋯ (36), every sheet's Done / Cancel (41) and the ask sheet's
"Notify me…" line (28–31). Each now has a 44 px box but is drawn the size it
was (a transparent border outside the painted pill, a negative margin), so
nothing on screen moves. Also: ⋯ → Chat text's A− and A+ sit side by side
(they stood on top of each other in the middle of the sheet).

Runs mobile.css in headless Chrome on stand-in elements with the page's ids
and classes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PLAYWRIGHT = ROOT / "frontend" / "node_modules" / "playwright-core" / "package.json"


def _chrome() -> str:
    return os.environ.get("MF_CHROME") or "/usr/bin/google-chrome"


HARNESS = r"""
const path = require("path");
const fs = require("fs");
const ROOT = process.env.MF_ROOT;
const { chromium } = require(path.join(ROOT, "frontend", "node_modules", "playwright-core"));
const css = fs.readFileSync(path.join(ROOT, "backend", "web", "static", "mobile.css"), "utf8");

const PORTRAIT = `
<div id="app" class="flock">
  <div class="fl-card fl-act-top"><div class="fl-main"><div class="fl-top"><span class="fl-name">mobile-push</span></div></div>
    <button type="button" class="fl-go fl-go-sm" id="sm">Answer</button></div>
  <div class="fl-card fl-first"><div class="fl-main"><div class="fl-top"><span class="fl-name">billing-export</span></div><div class="fl-why">Bash command</div></div>
    <div class="fl-yn"><button type="button" class="fl-go fl-go-sm fl-yes" id="yes">Yes</button><button type="button" class="fl-go fl-go-sm fl-no" id="no">No…</button></div></div>
  <div class="asking-nav"><button type="button" id="prev">‹</button><span>1 of 3</span><button type="button" id="next">›</button></div>
  <div class="sheet-actions"><button type="button" id="done">Done</button></div>
  <button type="button" id="asking-notify" class="new-skip">Notify me when a session asks</button>
  <div id="act-list" class="sheet-list"><div class="new-row act-row fl-size-row" id="size">
    <span class="act-label">Chat text</span><span class="act-hint">16 px</span>
    <button type="button" class="fl-size-btn" id="smaller">A−</button><button type="button" class="fl-size-btn" id="bigger">A+</button></div></div>
</div>`;
// Chat's Stop over the message box, as mobile.html has them.
const CHAT = `
<div id="app" class="flock" data-screen="session" data-view="chat" style="width:342px">
  <div id="chat-stop-row"><button type="button" id="chat-stop">Stop</button><span id="chat-stop-hint">Stops what it's doing now. The session stays.</span></div>
  <div id="composer"><button type="button" id="hub-attach">📎</button><textarea id="compose" rows="1"></textarea>
    <button type="button" id="send">Send</button><button type="button" id="voice-btn">🎙</button></div>
</div>`;
const LANDSCAPE = `
<div id="app" class="flock fl-wide" data-screen="home">
  <section id="home"><header id="home-bar"><span class="home-bird"></span><div class="home-head"><h1 id="home-title">MindFlock</h1><div id="home-sub">6 need you</div></div>
    <button type="button" id="home-new"><span>+</span></button><button type="button" id="home-menu">⋯</button></header>
  <div id="home-list">
  <div class="fl-card fl-row fl-lit fl-needs"><div class="fl-main"><div class="fl-body"><div class="fl-top"><span class="fl-name">billing-export</span></div>
    <div class="fl-purpose">Export invoices as CSV with background</div><code class="fl-why">uv add redis</code></div></div>
    <button type="button" class="fl-go fl-go-sm fl-yes" id="lit">Yes</button></div>
  <div class="fl-card fl-row"><div class="fl-main"><div class="fl-body"><div class="fl-top"><span class="fl-name">db-migration</span></div>
    <div class="fl-why">The agent's terminal is gone</div></div></div><button type="button" class="fl-go" id="row">Restart</button></div>
  </div></section>
</div>`;

const out = [];
function check(name, ok, info) { out.push((ok ? "PASS " : "FAIL ") + name + (ok ? "" : " :: " + JSON.stringify(info))); }
// Each control: its box, what is painted (the box less its borders), and
// what a finger really gets: tapH / tapW count the px down its centre column
// (and along its centre row) where elementFromPoint lands on it, so a card's
// overflow: hidden clipping the box shows (a box is not a tap).
const measure = (ids) => ids.reduce((o, id) => {
  const e = document.getElementById(id), r = e.getBoundingClientRect(), s = getComputedStyle(e);
  const bt = parseFloat(s.borderTopWidth), bb = parseFloat(s.borderBottomWidth), bl = parseFloat(s.borderLeftWidth), br = parseFloat(s.borderRightWidth);
  const on = (x, y) => { const h = document.elementFromPoint(x, y); return !!h && (h === e || e.contains(h)); };
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  let tapH = 0, tapW = 0;
  for (let y = Math.floor(r.top) - 10; y <= Math.ceil(r.bottom) + 10; y++) if (on(cx, y)) tapH++;
  for (let x = Math.floor(r.left) - 10; x <= Math.ceil(r.right) + 10; x++) if (on(x, cy)) tapW++;
  o[id] = { w: Math.round(r.width), h: Math.round(r.height), paintH: Math.round(r.height - bt - bb), paintW: Math.round(r.width - bl - br),
            mt: parseFloat(s.marginTop), clip: s.backgroundClip, tapH, tapW };
  return o;
}, {});
// Room round the stand-ins, so the window's own edge clips nothing.
const PAGE = (body) => "<!doctype html><html><head><style>" + css + "</style></head><body style='padding:24px'>" + body + "</body></html>";

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.MF_CHROME, args: ["--no-sandbox"] });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.on("pageerror", (e) => out.push("FAIL pageerror :: " + e.message));
  await page.setContent(PAGE(PORTRAIT));
  let m = await page.evaluate(measure, ["sm", "yes", "prev", "next", "done", "asking-notify"]);
  check("a compact card's pill: 44 px to tap, drawn 36", m.sm.tapH >= 44 && m.sm.paintH === 36 && m.sm.clip === "padding-box", m.sm);
  check("…its box overhangs by its border, so the card keeps its height", m.sm.mt === -4, m.sm);
  check("the first card's Yes keeps its 44 px", m.yes.tapH >= 44, m.yes);
  check("the ask sheet's ‹ ›: 44 × 44 to tap, drawn 34 × 30", m.prev.tapH >= 44 && m.prev.tapW >= 43 && m.prev.paintH === 30 && m.prev.paintW === 34 && m.next.tapH >= 44, [m.prev, m.next]);
  check("a sheet's Done: 44 px", m.done.tapH >= 44, m.done);
  check("the ask sheet's Notify me…: 44 px", m["asking-notify"].tapH >= 44, m["asking-notify"]);
  const size = await page.evaluate(() => {
    const a = document.getElementById("smaller"), b = document.getElementById("bigger");
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
    return { dir: getComputedStyle(document.getElementById("size")).flexDirection, sameRow: Math.abs(ra.top - rb.top) < 2, aLeftOfB: ra.right <= rb.left };
  });
  check("⋯ → Chat text: A− and A+ side by side", size.dir === "row" && size.sameRow && size.aLeftOfB, size);

  await page.setContent(PAGE(CHAT));
  m = await page.evaluate(measure, ["chat-stop", "send"]);
  const apart = await page.evaluate(() => {
    const s = document.getElementById("chat-stop"), b = document.getElementById("send").getBoundingClientRect();
    let hits = 0;   // no point of Send's box is Stop's
    for (let x = Math.floor(b.left); x <= b.right; x += 2) for (let y = Math.floor(b.top); y <= b.bottom; y += 2) { const h = document.elementFromPoint(x, y); if (h && (h === s || s.contains(h))) hits++; }
    const r = s.getBoundingClientRect();
    return { hits, dx: Math.round(b.left - r.right), stopLeft: Math.round(r.left), stopBottom: Math.round(r.bottom), sendTop: Math.round(b.top) };
  });
  check("Chat's Stop: 44 px to tap, on the left above the box", m["chat-stop"].tapH >= 44 && apart.stopBottom <= apart.sendTop && apart.stopLeft < 40, [m["chat-stop"], apart]);
  check("…never under a tap on Send", apart.hits === 0 && apart.dx > 100, apart);

  await page.setViewportSize({ width: 844, height: 390 });
  await page.setContent(PAGE(LANDSCAPE));
  m = await page.evaluate(measure, ["home-new", "home-menu", "lit", "row"]);
  check("landscape Home's + and ⋯: 44 × 44 to tap each, side by side, drawn 36", m["home-new"].tapH >= 43 && m["home-new"].tapW >= 43 && m["home-menu"].tapH >= 43 && m["home-menu"].tapW >= 43 && m["home-new"].paintH === 36 && m["home-menu"].paintW === 36, [m["home-new"], m["home-menu"]]);
  // A landscape row's pill sits 4 px under its card's top, and the card
  // clips (overflow: hidden): 40 px is what fits. Growing it down instead
  // would put Yes over the row's own text (which opens the session).
  check("a lit landscape row's Yes: 40 px to tap (the card's edge), drawn 28", m.lit.tapH >= 40 && m.lit.paintH === 28, m.lit);
  check("a landscape row's pill: 40 px to tap, drawn 26", m.row.tapH >= 40 && m.row.paintH === 26, m.row);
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
def test_small_controls_take_a_44px_tap_and_look_the_same(tmp_path):
    script = tmp_path / "targets_browser.js"
    script.write_text(HARNESS)
    env = dict(os.environ, MF_ROOT=str(ROOT), MF_CHROME=_chrome())
    res = subprocess.run(
        ["node", str(script)],
        capture_output=True,
        text=True,
        timeout=120,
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
    assert not failed and len(passed) == 12, json.dumps(lines, indent=1)
