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
    assert "pressOnce(title, k.bytes)" in stop
    assert '"\\x1b"' not in stop and "\\u001b" not in stop
    # Only the agent's own terminal: never through the Terminal tab's shell.
    assert 'tab !== "agent"' in stop
    # The agent's open socket when its terminal is on screen; behind Chat
    # (no socket there) one for the moment it takes, closed again.
    once = _whole(js, "pressOnce")
    assert "ws.readyState === WebSocket.OPEN) { send(bytes); return true; }" in once
    assert '"/terminal"' in once and "once.close()" in once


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


@needs_node
def test_chats_stop_shows_on_the_working_session_on_chat_only():
    """Chat's own Stop (follow-up 2026-12-14): in the first-click test only
    10 of 20 simulated people opened ⋯ to stop an agent, and no non-programmer
    did. It shows on Chat, on the session on screen, while it works."""
    js = (STATIC / "mobile.js").read_text()
    script = (
        "var current = 'a', tab = 'agent';\n"
        "var flock = {on: true, state: {screen: 'session', view: 'chat'}};\n"
        "function isPeerRow(i) { return !!(i && i.remote_peer); }\n"
        "function sessionState(i) { return {state: i.activity}; }\n"
        + _whole(js, "stopOffered")
        + _whole(js, "chatStopShown")
        + "var W = {title: 'a', activity: 'working'};\n"
        "var out = [chatStopShown(W), chatStopShown({title: 'a', activity: 'idle'}),"
        " chatStopShown({title: 'b', activity: 'working'}), chatStopShown({title: 'a', activity: 'working', remote_peer: true}), chatStopShown(null)];\n"
        "flock.state.view = 'agent'; out.push(chatStopShown(W));\n"
        "flock.state.view = 'chat'; flock.state.screen = 'home'; out.push(chatStopShown(W));\n"
        "flock.state.screen = 'session'; flock.on = false; out.push(chatStopShown(W));\n"
        "process.stdout.write(JSON.stringify(out));"
    )
    # Agent has its own Stop key; Home and the classic layout have no Chat.
    assert _node(script) == [True, False, False, False, False, False, False, False]


def test_chats_stop_sits_above_the_box_away_from_send():
    html = (STATIC / "mobile.html").read_text()
    row = html.index('id="chat-stop-row"')
    assert html.index('id="hub-chips"') < row < html.index('<div id="composer">')
    # The same Stop as ⋯ → Stop: one path to the agent's stop key.
    js = (STATIC / "mobile.js").read_text()
    assert "stopAgent(current);" in js[js.index("chatStop.btn.addEventListener") :]
    # Synced where the view and the session change.
    assert "chatStopSync();" in _whole(js, "flockMark")
    assert "chatStopSync(inst || null);" in _whole(js, "flockShipSync")


def test_shared_files_is_in_the_sessions_menu_not_the_flock_sessions_sheet():
    """Duplicates, by where people look (first-click 2026-12-14, from a
    session's screen): Shared files 14/20 opened the session's ⋯ (where it
    was missing), 0/20 the Sessions sheet; a new task 17/20 went Home (its
    + and box), 0/20 the Sessions sheet. So the Flock's Sessions sheet drops
    both, the session's ⋯ gains Shared files; the classic layout, whose hub
    that sheet is, keeps both."""
    js = (STATIC / "mobile.js").read_text()
    sheet = _whole(js, "renderActSheet")
    at = sheet.index(
        'actRow("Shared files", "files and pictures every session can use"'
    )
    assert "flock.on" in sheet[at - 200 : at]
    assert at < sheet.index('actRow("Recently closed"')
    css = (STATIC / "mobile.css").read_text()
    assert (
        "#app.flock #sessions-new, #app.flock #sessions-hub { display: none; }" in css
    )
    html = (STATIC / "mobile.html").read_text()
    # Still in the page (classic) and still wired.
    for el in ('id="sessions-new"', 'id="sessions-hub"', 'id="sessions-recent"'):
        assert el in html
    assert (
        'getElementById("sessions-hub").addEventListener("click", openHubSheet)' in js
    )
