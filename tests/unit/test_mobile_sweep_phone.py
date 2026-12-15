"""The phone page after the page-by-page usability sweep (2026-12-14).

- ⋯ → **Stop** interrupts a working agent and keeps the session. Before it,
  the only stop-like row was Close session, and in the usability study every
  persona (20/20) said they would tap Close session to stop an agent doing
  the wrong thing; with a Stop row all 20 chose Stop.
- Home with no sessions says what MindFlock is (a plain line, then the
  precise model), not only "Nothing running".
- The new-session box's example is the desktop's, word for word.
- The ask sheet shows the Sessions number (voice's "session two") only while
  voice is on, so ③ and "1 of 3" never sit side by side for a hand.
- A closed agent's box says what to tap: "Tap Restart to send".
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
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _whole(js: str, name: str) -> str:
    start = js.index("  function " + name + "(")
    end = js.index("\n  }\n", start) + len("\n  }\n")
    return js[start:end]


def _node(script: str):
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@needs_node
def test_stop_is_offered_on_the_working_session_on_screen():
    js = (STATIC / "mobile.js").read_text()
    script = (
        "var current = 'a', tab = 'agent';\n"
        "function isPeerRow(i) { return !!(i && i.remote_peer); }\n"
        + _whole(js, "stopOffered")
        + "var W = {state: 'working'}, I = {state: 'idle'};\n"
        "var out = [stopOffered('a', {title: 'a'}, W),"
        " stopOffered('b', {title: 'b'}, W),"
        " stopOffered('a', {title: 'a'}, I),"
        " stopOffered('a', {title: 'a', remote_peer: true}, W)];\n"
        "tab = 'shell'; out.push(stopOffered('a', {title: 'a'}, W));\n"
        "process.stdout.write(JSON.stringify(out));"
    )
    # Only the session on screen (its socket), only while it works, never a
    # peer's, never through the Terminal tab's shell.
    assert _node(script) == [True, False, False, False, False]


def test_stop_sends_the_providers_key_and_sits_above_close_session():
    js = (STATIC / "mobile.js").read_text()
    sheet = _whole(js, "renderActSheet")
    stop_at = sheet.index(
        "if (stopOffered(title, inst, ss)) actListEl.appendChild(stopRow(title));"
    )
    assert stop_at < sheet.index('"Close session"')
    row = _whole(js, "stopRow")
    assert 'actRow("Stop", "stops what it is doing now; the session stays open"' in row
    stop = _whole(js, "stopAgent")
    # The key is the provider's (GET /keys → stop), never a hardcoded Esc.
    assert '"/keys?dialog=0"' in stop and "map.stop.bytes" in stop
    assert "send(k.bytes);" in stop
    assert '"\\x1b"' not in stop and "\\u001b" not in stop
    # A socket that is not this agent's says so rather than sending.
    assert 'tab !== "agent"' in stop and "ws.readyState !== WebSocket.OPEN" in stop


def test_home_with_no_sessions_says_what_mindflock_is():
    js = (STATIC / "mobile.js").read_text()
    assert "MindFlock runs AI agents for you, several at once." in js
    assert (
        "Each session is one agent on one task, on its own branch (its own copy of the code)."
        in js
    )
    assert "Nothing running. Type what you want done" not in js
    css = (STATIC / "mobile.css").read_text()
    assert ".fl-empty .fl-empty-lead" in css and ".fl-empty .fl-empty-more" in css


def test_the_new_session_example_is_the_desktops():
    tsx = (
        ROOT
        / "frontend"
        / "src"
        / "components"
        / "dialogs"
        / "newSession"
        / "DescribeSection.tsx"
    ).read_text()
    desktop = re.search(r'placeholder="(e\.g\.[^"]*)"', tsx).group(1)
    html = (STATIC / "mobile.html").read_text()
    phone = re.search(r'id="new-text"[^>]*placeholder="([^"]*)"', html, re.S).group(1)
    assert phone == desktop
    assert "worktree" not in phone


def test_the_ask_sheets_voice_number_shows_only_with_voice_on():
    render = _whole((STATIC / "mobile.js").read_text(), "askRender")
    assert (
        'if (flock.on) askNumEl.classList.toggle("hidden", ask.all.length < 2 || voice.state === "off");'
        in render
    )


def test_a_closed_agents_box_says_what_to_tap():
    js = (STATIC / "mobile.js").read_text()
    assert (
        '(window.innerWidth < 376 ? "" : "Tap ") + (inst.held_offline ? "Start" : "Restart")'
        in js
    )
