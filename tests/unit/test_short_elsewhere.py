"""A person's start while this computer is short (SPEC §13.1 step 1, round 5
OD-64, T-110): the 409 names a computer of theirs with room
(``launch_gate.elsewhere``), held to the target rules of a move made unasked,
so New presets its Where chip there instead of asking."""

import asyncio
import json

import pytest

from backend.web.core import launch_gate as LG
from backend.web.core import placement as P
from backend.web.core import session_create as SC


def _cands(takes=True, level="ok", battery=False):
    agents = [{"name": "claude", "signed_in": True}]
    here = {
        "device": "",
        "here": True,
        "supported": True,
        "report": {"agents": agents, "headroom": {"memory": {"level": "low"}}},
    }
    mini = {
        "device": "mini",
        "here": False,
        "takes": takes,
        "supported": True,
        "stale": False,
        "report": {
            "label": "mac-mini",
            "agents": agents,
            "headroom": {"memory": {"level": level}, "room_for": 3},
            "power": {"on_battery": battery},
        },
    }
    return [here, mini]


@pytest.fixture
def world(monkeypatch):
    st = {"cands": _cands(), "decided": []}
    monkeypatch.setattr(P, "candidates", lambda: st["cands"])
    monkeypatch.setattr(P, "reachable_count", lambda c=None: len(st["cands"]))
    monkeypatch.setattr(
        P, "task_for", lambda payload, cands=None: {"program": "claude"}
    )
    real = P.decide

    def decide(task, cands):
        st["decided"].append(task)
        return real(task, cands)

    monkeypatch.setattr(P, "decide", decide)
    return st


def test_names_the_computer_that_takes_sessions(world):
    got = LG.elsewhere({"repo_path": "/x", "program": "claude"})
    assert got and got["device"] == "mini"
    # Held to the unasked-move rules: switched on, memory ok, not on battery.
    assert world["decided"][0]["automatic"] is True


@pytest.mark.parametrize(
    "cands",
    [
        _cands(takes=False),
        _cands(level="low"),
        _cands(battery=True),
        _cands()[:1],
    ],
    ids=["not-switched-on", "short-there-too", "on-battery", "one-computer"],
)
def test_none_when_nothing_qualifies(world, cands):
    world["cands"] = cands
    assert LG.elsewhere({}) is None


def test_never_raises(monkeypatch):
    def boom():
        raise RuntimeError("no reports")

    monkeypatch.setattr(P, "candidates", boom)
    assert LG.elsewhere({}) is None


def _refused(monkeypatch, there):
    monkeypatch.setattr(LG, "decide", lambda kind: {"decision": "ask"})
    monkeypatch.setattr(
        LG, "person_refusal", lambda v: {"memory_confirm": True, "level": "low"}
    )
    asked = []

    def elsewhere(payload):
        asked.append(payload)
        return there

    monkeypatch.setattr(LG, "elsewhere", elsewhere)
    return asked


def test_a_persons_409_carries_it(monkeypatch):
    _refused(monkeypatch, {"device": "mini", "label": "mac-mini"})
    resp = asyncio.run(SC.create_requested({"prompt": "x", "repo_path": "/r"}))
    assert resp.status_code == 409
    body = json.loads(resp.body)
    assert body["memory_confirm"] is True
    assert body["elsewhere"] == {"device": "mini", "label": "mac-mini"}


def test_without_one_the_409_is_as_before(monkeypatch):
    _refused(monkeypatch, None)
    body = json.loads(asyncio.run(SC.create_requested({"prompt": "x"})).body)
    assert "elsewhere" not in body


def test_a_handed_over_session_is_not_offered_elsewhere(monkeypatch):
    asked = _refused(monkeypatch, {"device": "mini", "label": "mac-mini"})
    resp = asyncio.run(SC.create_requested({"prompt": "x", "handoff": {"id": "m1"}}))
    assert resp.status_code == 409
    assert "elsewhere" not in json.loads(resp.body)
    assert asked == []
