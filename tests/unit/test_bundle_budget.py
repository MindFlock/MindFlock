"""The 1.0 performance budget (SPEC §16), the lines a test can hold cheaply.

Sizes only, never timings (a busy machine must not fail the suite). The
measured run, with heap, clicks and server numbers, is scripts/qa/perf.py;
the report is docs/qa/1.0-performance.md.

* app.js no bigger than 0.24.0's (6,473,551 bytes at 316c92d4);
* the first screen loads app.js and at most a few KB of other chunks: the
  pages that load on first open are ONE lazy chunk, and nothing big hides
  in a common chunk that every start fetches anyway;
* style.css no bigger than 0.24.0's, and carrying none of our comments
  (frontend/vite.config.ts strips them, as the JS build drops JSDoc);
* fonts ≤ 250 KB of woff2, with ``font-display: swap``;
* no new runtime dependency over 0.24.

These read the built bundle in ``backend/web/static``: rebuild it
(``npm run build`` in ``frontend/``) before reading a failure here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
FRONTEND = ROOT / "frontend"

#: backend/web/static/app.js in the 0.24.0 release (316c92d4), in bytes.
APP_JS_024 = 6_473_551
#: backend/web/static/style.css in the 0.24.0 release, in bytes.
STYLE_CSS_024 = 1_261_087
#: What the first screen may load besides app.js (Rolldown's ~1 KB runtime).
FIRST_SCREEN_EXTRA = 16 * 1024
FONTS_MAX = 250 * 1024
RUNTIME_DEPS_024 = {
    "@tanstack/react-query",
    "@xterm/addon-fit",
    "@xterm/addon-web-links",
    "@xterm/xterm",
    "react",
    "react-dom",
    "zustand",
}


def _app() -> str:
    return (STATIC / "app.js").read_text(encoding="utf-8")


def test_app_js_is_no_bigger_than_0_24():
    size = (STATIC / "app.js").stat().st_size
    assert size <= APP_JS_024, (
        "app.js is %d bytes, %+.1f%% over 0.24.0's %d (SPEC §16: no growth). "
        "Pay for new code with deletions, or move a page that opens on demand "
        "into frontend/src/lazyPages.ts."
        % (size, 100.0 * (size - APP_JS_024) / APP_JS_024, APP_JS_024)
    )


def test_the_first_screen_loads_no_big_chunk_besides_app_js():
    """app.js's static imports are what every start fetches before the first
    screen. A second lazy entry makes the bundler hoist what the pages share
    with the app into such chunks (frontend/src/lazyPages.ts says why)."""
    head = _app().split("\n//#region", 1)[0]
    statics = re.findall(
        r'^import\s[^;]*?from\s+"\./js/chunks/([\w.-]+\.js)"', head, re.M
    )
    statics += re.findall(r'^import\s+"\./js/chunks/([\w.-]+\.js)"', head, re.M)
    extra = {n: (STATIC / "js" / "chunks" / n).stat().st_size for n in set(statics)}
    assert sum(extra.values()) <= FIRST_SCREEN_EXTRA, extra


def test_the_pages_that_open_on_demand_are_one_lazy_chunk():
    lazy = set(re.findall(r'import\("\./js/chunks/([\w.-]+\.js)"\)', _app()))
    assert lazy == {"lazyPages.js"}, lazy
    chunk = (STATIC / "js" / "chunks" / "lazyPages.js").read_text(encoding="utf-8")
    for page in (
        "src/components/settings/SettingsPage.tsx",
        "src/components/flights/SkyView.tsx",
        "src/components/grid/CodeMapTab.tsx",
        "src/components/firstrun/FirstRun.tsx",
    ):
        assert "//#region " + page + "\n" in chunk, page
        assert "//#region " + page + "\n" not in _app(), page


def test_style_css_is_no_bigger_than_0_24_and_has_no_comments():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    size = len(css.encode("utf-8"))
    assert size <= STYLE_CSS_024, (size, STYLE_CSS_024)
    # Quoted strings first, so a "/*" inside one is not taken for a comment.
    bare = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', css)
    notes = re.findall(r"/\*(?!!)[\s\S]*?\*/", bare)
    assert not notes, notes[:3]


def test_fonts_stay_under_250_kb_and_swap():
    fonts = sorted((FRONTEND / "public" / "fonts").glob("*.woff2"))
    total = sum(f.stat().st_size for f in fonts)
    assert fonts and total <= FONTS_MAX, (total, [f.name for f in fonts])
    base = (FRONTEND / "src" / "styles" / "base.css").read_text(encoding="utf-8")
    faces = re.findall(r"@font-face\s*\{[^}]*\}", base)
    assert faces and all("font-display: swap" in f for f in faces)


def test_no_new_runtime_dependency():
    deps = set(json.loads((FRONTEND / "package.json").read_text())["dependencies"])
    assert deps <= RUNTIME_DEPS_024, sorted(deps - RUNTIME_DEPS_024)
