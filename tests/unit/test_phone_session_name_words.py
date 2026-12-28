"""The phone's session header never breaks a name inside a word (judge 4,
daily 12: with Answer showing, the name had 57 px and read "worker / - /
schem / a" on four lines).

The header's name breaks only between words (a space, or after a "-"); in
a column under 96 px wide it is a size smaller so "worker-" and "schema"
each fit their line, and a word that still doesn't fit ends in "…".
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CSS = ROOT / "backend" / "web" / "static" / "mobile.css"
SESSION = '#app.flock[data-screen="session"] #picker-title'


def _rules(css: str, selector: str):
    pat = re.escape(selector) + r"\s*\{([^}]*)\}"
    return [m.group(1) for m in re.finditer(pat, css)]


def test_the_name_breaks_only_between_words():
    css = CSS.read_text()
    main, *_rest = [r for r in _rules(css, SESSION) if "white-space" in r]
    assert "overflow-wrap: normal" in main and "word-break: normal" in main
    assert "text-overflow: ellipsis" in main
    # Nothing on the phone lets the header's name break inside a word.
    for body in _rules(css, SESSION) + _rules(css, "#picker-title"):
        assert "break-word" not in body and "anywhere" not in body
        assert "break-all" not in body
    assert (
        '#app.flock[data-screen="session"] #picker { container-type: inline-size; }'
        in css
    )
    assert re.search(r"@container \(max-width: 96px\) \{\s*" + re.escape(SESSION), css)


def _chrome() -> str:
    env = os.environ.get("MF_CHROME", "")
    if env and Path(env).exists():
        return env
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from mfpreview.shots import chrome_binary

        return chrome_binary() or ""
    except Exception:  # noqa: BLE001 — no Chrome here
        return ""
    finally:
        sys.path.remove(str(ROOT / "scripts"))


PAGE = """<!doctype html><html class="v1"><head><meta charset="utf-8">
<link rel="stylesheet" href="%s"></head><body>
<div id="app" class="flock" data-screen="session"><div id="bar" style="display:flex">
<button id="picker" style="flex:none;width:%dpx;padding:0;border:0">
<span id="picker-title">%s</span></button></div></div></body></html>"""

LINES = """() => {
  const t = document.querySelector('#picker-title').firstChild, out = [];
  let top = null, cur = '';
  for (let i = 0; i < t.length; i++) {
    const r = document.createRange(); r.setStart(t, i); r.setEnd(t, i + 1);
    const y = Math.round(r.getBoundingClientRect().top);
    if (top !== null && y !== top) { out.push(cur); cur = ''; }
    top = y; cur += t.data[i];
  }
  out.push(cur);
  const el = document.querySelector('#picker-title');
  const cs = getComputedStyle(el), ctx = document.createElement('canvas').getContext('2d');
  ctx.font = cs.fontWeight + ' ' + cs.fontSize + ' ' + cs.fontFamily;
  ctx.letterSpacing = cs.letterSpacing;
  const words = t.data.match(/[^ -]+-?/g);
  const widest = Math.max(...words.map((w) => ctx.measureText(w).width));
  return {lines: out, fits: el.scrollWidth <= el.clientWidth, widest, room: el.clientWidth};
}"""


@pytest.mark.skipif(not _chrome(), reason="no Chrome (set MF_CHROME)")
@pytest.mark.parametrize(
    "width, name, lines",
    [
        (57, "worker-schema", 2),  # judge 4's header, Answer beside it
        (57, "release notes draft", 0),
        (57, "fix-login-page-redirect", 0),
        (159, "worker-schema", 1),  # no Answer beside it
    ],
)
def test_in_chrome_each_line_is_whole_words(tmp_path, width, name, lines):
    from playwright.sync_api import sync_playwright

    page_file = tmp_path / "bar.html"
    page_file.write_text(PAGE % (CSS.as_uri(), width, name))
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=_chrome())
        try:
            pg = b.new_page(viewport={"width": 390, "height": 844})
            pg.goto(page_file.as_uri())
            got = pg.evaluate(LINES)
        finally:
            b.close()
    assert "".join(got["lines"]) == name
    # Each line ends between words: after a space or a "-", never inside one.
    for line in got["lines"][:-1]:
        assert line[-1] in " -", got
    if lines:
        assert len(got["lines"]) == lines, got
    # A word ends in "…" only when that one word is wider than the room: with
    # the phone's own font (this Mac has it) none here is; the font a bare
    # Linux machine falls back to is wider.
    if sys.platform == "darwin":
        assert got["fits"], got
    else:
        assert got["fits"] or got["widest"] > got["room"] - 1, got
