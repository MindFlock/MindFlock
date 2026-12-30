"""The phone's live terminal rules (backend/web/static/mobile-terminal.js), under node.

When a terminal holds a socket (only on screen), the scroll frame the server
sends a terminal scrolled back, the frame Back to live sends, and the type:
the desktop terminals' own font list.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
TERM = STATIC / "mobile-terminal.js"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = f"const T = require({json.dumps(str(TERM))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_loads_the_terminal_rules_and_styles_before_mobile_js():
    html = (STATIC / "mobile.html").read_text()
    assert html.index("/mobile-terminal.js") < html.index('<script src="/mobile.js">')
    assert html.index("/mobile.css") < html.index("/mobile-terminal.css")
    assert html.index("/mobile.css") < html.index("/mobile-diff.css")


@pytest.mark.parametrize(
    "state, on",
    [
        ({"title": "a", "screen": "session", "view": "agent"}, True),
        ({"title": "a", "screen": "session", "view": "shell"}, True),
        ({"title": "a", "screen": "session", "view": "diff"}, False),
        ({"title": "a", "screen": "session", "view": "chat"}, False),
        ({"title": "a", "screen": "home", "view": "agent"}, False),
        ({"title": "a", "screen": "session", "view": "agent", "hidden": True}, False),
        ({"title": "a", "screen": "session", "view": "agent", "covered": True}, False),
        ({"title": "", "screen": "session", "view": "agent"}, False),
    ],
)
def test_a_terminal_holds_a_socket_only_while_it_is_on_screen(state, on):
    assert run(f"T.onScreen({json.dumps(state)})") is on


def test_the_scroll_frame_and_back_to_live():
    assert run('T.scrollFrame({type: "scroll", back: true})') is True
    assert run('T.scrollFrame({type: "scroll", back: false})') is False
    assert run('T.scrollFrame({type: "error", message: "x"})') is None
    assert run("T.scrollFrame(null)") is None
    assert json.loads(run("T.LIVE_FRAME")) == {"type": "live"}
    # The desktop's words (frontend/src/lib/scrolledBack.ts).
    desk = (ROOT / "frontend" / "src" / "lib" / "scrolledBack.ts").read_text()
    assert 'SCROLLED_BACK = "%s"' % run("T.SCROLLED_BACK") in desk
    assert 'BACK_TO_LIVE = "%s"' % run("T.BACK_TO_LIVE") in desk


def test_the_terminal_type_is_the_desktop_terminals_own():
    src = (ROOT / "frontend" / "src" / "lib" / "terminalFont.ts").read_text()
    desk = re.search(r"TERM_FONT_FAMILY = '([^']+)'", src).group(1)
    assert run("T.FONT_FAMILY") == desk
    # mobile.js builds its xterm with it.
    assert "TERM ? TERM.FONT_FAMILY" in (STATIC / "mobile.js").read_text()
