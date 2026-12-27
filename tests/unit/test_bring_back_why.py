"""A Bring back that fails says why in plain words, and can be tried again
(judge 4, daily 3: "Couldn't bring it back: could not move it back", from a
stand-in computer that answered 501 with no words).

``placement_handoff.undo`` names the reason itself when the other computer
gives none (it did not answer, its MindFlock has no way to send sessions
back, another error), passes the other computer's own words through, and
leaves the move it undoes as it was: done, so Bring back is offered again.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import placement_handoff as Hd
from backend.web.core import remote as R
from backend.web.core import send_session as SS

MOVE = {
    "id": "m1",
    "state": "done",
    "device": "mac-mini",
    "remote_title": "docs-search",
    "title": "docs-search",
}


@pytest.fixture
def other(monkeypatch):
    """The other computer answers what ``answer`` holds."""
    answer = {"v": (0, None)}
    monkeypatch.setattr(Hd, "move_by_id", lambda mid: dict(MOVE))
    monkeypatch.setattr(
        SS, "resolve_device", lambda d: {"key": "mac-mini", "host": "mac-mini"}
    )

    async def post_json(dev, path, body, timeout=0):
        return answer["v"]

    monkeypatch.setattr(R, "post_json", post_json)
    return answer


@pytest.mark.parametrize(
    "answer, words",
    [
        ((0, None), "mac-mini isn't answering: it may be off or asleep"),
        ((501, None), "mac-mini's MindFlock is too old to send it back"),
        ((404, {"detail": "Not Found"}), "is too old to send it back"),
        ((500, {}), "mac-mini couldn't do it (error 500)"),
        (
            (502, {"state": "rolled_back"}),
            "it could not be moved and stays on mac-mini, untouched",
        ),
    ],
)
def test_a_failed_bring_back_names_its_reason(other, answer, words):
    other["v"] = answer
    got = asyncio.run(Hd.undo("m1"))
    assert got["ok"] is False
    assert words in got["error"]
    assert "could not move it back" not in got["error"]


def test_the_other_computers_own_words_come_through(other):
    said = "docs-search can't move now: its agent is mid-turn (working) — try again when it is idle"
    other["v"] = (
        409,
        {"state": "refused", "code": "not_at_turn_boundary", "error": said},
    )
    got = asyncio.run(Hd.undo("m1"))
    assert got["error"] == said and got["move"]["code"] == "not_at_turn_boundary"


def test_with_no_record_it_says_so():
    got = asyncio.run(Hd.undo("nope"))
    assert got == {
        "ok": False,
        "code": "no_move",
        "error": "this computer has no record of moving it there",
    }


def test_the_route_gives_the_reason_and_bring_back_stays_offered(other, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    other["v"] = (501, None)
    with TestClient(server.app) as c:
        r = c.post("/api/placement/moves/m1/undo", json={})
    assert r.status_code == 409
    assert r.json()["error"] == "mac-mini's MindFlock is too old to send it back"
    # The move it undoes is untouched: still done, so Bring back is offered
    # again (MoveToMenu moveOf, mobile-computers moveOf read state "done").
    assert Hd.move_by_id("m1")["state"] == "done"


def test_waiting_messages_are_said_in_plain_words():
    row = {"activity": "idle", "status": "running", "queue": {"pending": 1}}
    assert Hd.turn_boundary(row) == "it has messages waiting for its agent"


# -- the phone: the whole reason, and Bring back offered again ---------------
STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"


def test_the_phone_row_shows_the_whole_reason():
    comp = (STATIC / "mobile-computers.js").read_text()
    mobile = (STATIC / "mobile.js").read_text()
    home = (STATIC / "mobile-home.js").read_text()
    css = (STATIC / "mobile.css").read_text()
    assert 'return !!(l && l.stage === "failed")' in comp
    assert "failedFor: failedFor" in comp
    # The row's line is not cut at 90 characters when it is a failed move...
    assert "moveFailed ? 240 : 90" in mobile and "moveFailed: moveFailed" in mobile
    # ...and it wraps instead of ending in "…".
    assert 'b.classList.add("v1-move-failed")' in home
    rule = re.search(r"\.v1-move-failed \.v1-line \{([^}]*)\}", css)
    assert rule and "white-space: normal" in rule.group(1)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_phone_says_why_and_where_it_still_is():
    comp = STATIC / "mobile-computers.js"
    code = (
        "const C = require(%s);" % json.dumps(str(comp))
        + "process.stdout.write(JSON.stringify(C.moveWords({stage: 'failed', back: true,"
        " from: 'mac-mini', error: \"mac-mini isn't answering: it may be off or asleep\"})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == (
        "Couldn't bring it back: mac-mini isn't answering: it may be off or asleep. "
        "Still on mac-mini."
    )
