"""The phone (/m) says why a scheduled run failed, and moves a route on that
runs on another of your devices by its session — the same as the desktop's
Decisions card (lib/unattended.ts, lib/routeRemote.ts). Runs the page's own
functions under node over sample rows."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"


def _run(body: str) -> dict:
    js = (STATIC / "mobile.js").read_text()
    peer = js[
        js.index("  function isPeerRow(inst) {") : js.index(
            "  function peerWho(inst) {"
        )
    ]
    src = js[js.index("  var SESSION_STATES = {") : js.index("  // O1: attention rank")]
    res = subprocess.run(
        [shutil.which("node"), "-e", peer + src + body],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


FAILURE = {
    "code": "signed_out",
    "text": "Couldn't start: Claude is logged out on ethans-mac-mini",
    "fix": "Log in there, then Run it again",
    "retry": "Run it again starts the agent again with the same task",
    "step": "Draft the post",
    "at": 1765800000,
    "device": "ethans-mac-mini",
}
ROW = {
    "title": "ethans-mac-mini::are-drafting-week-s-post",
    "device": "ethans-mac-mini",
    "activity": "idle",
    "flight": {
        "id": "f1",
        "plan_name": "Weekly blog post",
        "state": "halted",
        "reason": "Halted at Draft the post",
        "step": {
            "id": "s1",
            "title": "Draft the post",
            "kind": "agent",
            "actor": "robot",
        },
        "failure": FAILURE,
    },
}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def test_a_failed_scheduled_route_says_why_and_the_fix_on_the_phone():
    out = _run(
        "var row = %s; var m = routeModel(row);"
        "console.log(JSON.stringify({detail: m.detail, acts: m.acts.map(function (a) { return [a.key, a.hint]; })}));"
        % json.dumps(ROW)
    )
    assert (
        out["detail"]
        == "Couldn't start: Claude is logged out on ethans-mac-mini — Log in there, then Run it again"
    )
    # Another device's route: Retry (saying what it does) and Skip — no agent
    # fix, which only that device can hand over.
    assert out["acts"] == [
        ["route_retry", "Run it again starts the agent again with the same task"],
        ["route_skip", "leaves this stop and the route goes on"],
    ]


def test_a_remote_route_is_moved_on_by_its_session_and_failures_are_words():
    local = dict(ROW, title="post", device="")
    peer = dict(ROW, remote_peer=True)
    out = _run(
        "var row = %s, local = %s, peer = %s, fl = row.flight;"
        "console.log(JSON.stringify({"
        " remote: routeVerbPath(row, fl, 'retry'), here: routeVerbPath(local, fl, 'retry'),"
        " resume: routeVerbPath(row, fl, 'resume'), peer: remoteRoute(peer),"
        " offline: routeFailWords(row, 502, {error: 'unreachable'}),"
        " old: routeFailWords(row, 404, {detail: 'Not Found'}),"
        " moved: routeFailWords(row, 409, {error: 'moved_on', detail: 'That stop has moved on — showing where the route is now'})"
        "}));" % (json.dumps(ROW), json.dumps(local), json.dumps(peer))
    )
    assert (
        out["remote"]
        == "/api/instances/ethans-mac-mini%3A%3Aare-drafting-week-s-post/route/retry"
    )
    assert out["here"] == "/api/flights/f1/steps/s1/retry"
    assert out["resume"].endswith("/route/resume")
    assert out["peer"] is False  # a peer's shared session stays read-only
    assert (
        out["offline"]
        == "Couldn't reach ethans-mac-mini: it isn't answering. Try again when it's back"
    )
    assert out["old"].startswith(
        "ethans-mac-mini needs updating before it can be moved on from here"
    )
    assert out["moved"] == "That stop has moved on — showing where the route is now"
