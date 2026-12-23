"""The phone's answers to a stop whose result could not be read.

A route stop that finished with a result nobody could read parks on the
person (``detail.ask`` "unread", backend flights.py ``unread_ask``). The
desktop offers Run it again, Count it as passed, Send it to the agent and
Stop the route. The phone showed its generic Done and Skip: Done there
counted the stop as passed in one tap, with nothing saying so.

The session's row now carries the ask (``flight.step.ask`` and ``said``) and
the phone words it the desktop's way: Run it again leads on the Home card,
and the sheet lists the four named answers, each with what it does."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import flights as F

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
FLOCK = STATIC / "mobile-flock.js"
NOW = 1_800_000_000.0
SAID = "The token is logged in plain text in auth.py; hash it first."

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "autopilot.json"))


def _unread(said=SAID):
    plan = F.save_plan(
        {
            "name": "Ticket to merge",
            "steps": [
                {"kind": "review", "config": {"mode": "security"}, "on_fail": "agent"},
                {"kind": "notify"},
            ],
        },
        now=NOW,
    )
    f = F.take_off(plan, session="s", now=NOW)
    sess = {"present": True, "status": "running", "activity": "idle"}
    a = F.next_action(f, {"session": sess}, NOW)
    F.apply(f, dict(a, detail=dict(a.get("detail") or {}, children=["review-1"])), NOW)
    step = f["steps"][0]
    F.apply(f, F.unread_ask(step, {"said": said}), NOW + 10)
    return f


# --------------------------------------------------------------------------- #
# The row
# --------------------------------------------------------------------------- #
def test_the_row_says_the_stop_could_not_be_read_and_what_it_said():
    f = _unread()
    step = F._row_step(f, F.step_view(f))
    assert step["ask"] == "unread" and step["said"] == SAID
    assert step["note"] == "Security review finished but its result could not be read"


def test_the_row_carries_a_bounded_amount_of_what_it_said():
    f = _unread("x" * 5000)
    said = F._row_step(f, F.step_view(f))["said"]
    assert len(said) == F.ROW_SAID_CHARS and said.endswith("…")


def test_a_plain_stop_and_an_answered_one_carry_no_ask():
    f = _unread()
    F.op_retry(f, f["steps"][0]["id"], now=NOW + 20)
    step = F._row_step(f, F.step_view(f))
    assert "ask" not in step and "said" not in step


# --------------------------------------------------------------------------- #
# Home's card (mobile-flock.js)
# --------------------------------------------------------------------------- #
def _flock(expr: str):
    code = "const F = require(%s);\nprocess.stdout.write(JSON.stringify((%s)));" % (
        json.dumps(str(FLOCK)),
        expr,
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_the_home_card_leads_with_run_it_again_never_done():
    got = _flock("F.pair({needs: 'wait_for_me', unread: true}, 'friendly')")
    assert got["yes"] == {
        "label": "Run it again",
        "does": "Runs the stop again from the start",
        "act": "retry",
    }
    assert got["no"]["label"] == "More answers\u2026" and got["no"]["act"] == "sheet"
    assert "Count it as passed" in got["no"]["does"]
    assert "send it to the agent" in got["no"]["does"]
    # The same in every set of words: these are not the card's Yes and No.
    for words in ("plain", "casual"):
        assert (
            _flock("F.pair({needs: 'wait_for_me', unread: true}, '%s')" % words) == got
        )
    w = _flock("F.words({needs: 'wait_for_me', unread: true})")
    assert w["act"] == "retry" and w["verb"] == "Run it again"


@needs_node
def test_an_ordinary_stop_keeps_its_done():
    got = _flock("F.pair({needs: 'wait_for_me'}, 'plain')")
    assert got["yes"]["act"] == "done" and got["yes"]["label"] == "Done"
    assert _flock("F.words({needs: 'wait_for_me'})")["act"] == "done"


# --------------------------------------------------------------------------- #
# The sheet (mobile.js routeModel)
# --------------------------------------------------------------------------- #
def _model(row: dict) -> dict:
    js = (STATIC / "mobile.js").read_text()
    peer = js[
        js.index("  function isPeerRow(inst) {") : js.index(
            "  function peerWho(inst) {"
        )
    ]
    src = js[js.index("  var SESSION_STATES = {") : js.index("  // O1: attention rank")]
    body = (
        "function nameOf(t) { return t; }\nconsole.log(JSON.stringify(routeModel(%s)));"
        % json.dumps(row)
    )
    res = subprocess.run(
        [shutil.which("node"), "-e", peer + src + body],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _row(**step):
    return {
        "title": "lead",
        "activity": "idle",
        "flight": {
            "id": "f1",
            "plan_name": "Ticket to merge",
            "state": "waiting_you",
            "step": dict(
                {
                    "id": "s1",
                    "title": "Security review",
                    "kind": "review",
                    "actor": "robot",
                    "note": "Security review finished but its result could not be read",
                },
                **step,
            ),
        },
    }


@needs_node
def test_the_sheet_lists_the_four_named_answers_each_with_what_it_does():
    m = _model(_row(ask="unread", said=SAID))
    assert [a["label"] for a in m["acts"]] == [
        "Run it again",
        "Count it as passed",
        "Send it to the agent",
        "Stop the route",
    ]
    assert [a["key"] for a in m["acts"]] == [
        "route_retry",
        "route_done",
        "route_fix",
        "route_stop",
    ]
    assert all(a["hint"] for a in m["acts"])
    assert "Done" not in [a["label"] for a in m["acts"]]
    assert "Skip" not in [a["label"] for a in m["acts"]]
    assert m["detail"].startswith(
        "Security review finished but its result could not be read"
    )
    assert "What it said:\n" + SAID in m["detail"]


@needs_node
def test_nothing_said_means_nothing_to_send():
    m = _model(_row(ask="unread", said=""))
    assert [a["key"] for a in m["acts"]] == ["route_retry", "route_done", "route_stop"]


@needs_node
def test_another_devices_route_keeps_to_what_can_be_sent_there():
    row = _row(ask="unread", said=SAID)
    row["title"] = "mini::lead"
    row["device"] = "mini"
    m = _model(row)
    assert [a["key"] for a in m["acts"]] == ["route_retry", "route_done"]


@needs_node
def test_a_plain_wait_for_me_stop_still_says_done_and_skip():
    m = _model(_row(kind="you", actor="you", note="Approve the merge"))
    assert [a["label"] for a in m["acts"]] == ["Done", "Skip"]


def test_the_taps_go_where_the_desktops_do():
    js = (STATIC / "mobile.js").read_text()
    # Stop the route asks first, in the ask sheet, then POSTs the cancel.
    stop = js[
        js.index('key === "route_stop"') : js.index('key === "route_retry" || key')
    ]
    assert 'askSheet("Stop this route?"' in stop
    assert '"/cancel"' in stop
    # Both card builders pass the ask to the words table.
    assert js.count("unread: routeUnread(fl),") == 2
    # The Home card says why: the stop's own sentence, not just its name.
    line = js[js.index("function flockRouteLine") : js.index("function flockLine")]
    assert "if (routeUnread(fl)) return String(fl.step.note" in line
    # Count it as passed keeps its own hint in the sheet, not Done's.
    assert 'var h = routeUnread(fl) ? "" : FLOCK_ACT_HINTS[a.key];' in js
    # "More answers…" opens the sheet; it never runs the one-tap answer.
    assert 'if (b.act === "sheet") { openActSheet(title, true); return; }' in js
