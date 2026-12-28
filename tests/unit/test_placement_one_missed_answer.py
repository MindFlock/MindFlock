"""One slow answer is not a computer that went away (core.placement_exchange),
and a start that stays here says why (core.placement_apply.choose_held).

Caught by the two-computer tests under load: one exchange over its four
seconds marked the other computer gone, so every automatic start stayed on
the sender, with an empty reason. Fake devices only: no network.
"""

from __future__ import annotations

import asyncio

import pytest

from backend.web.core import placement as P
from backend.web.core import placement_apply as A
from backend.web.core import placement_exchange as X
from backend.web.core import placement_store as S
from tests.unit.test_placement_held_starts import (  # noqa: F401 — a fixture
    HERE,
    _isolated,
    cand,
    idea_payload,
    rep,
)


@pytest.fixture
def answers(monkeypatch):
    """What the mini says to each exchange: set ``answers["mini"]``."""
    said = {"mini": (200, {"host": "mini"})}

    async def fake(dev, path, timeout):
        return said[dev["key"]]

    monkeypatch.setitem(X.FETCH, "fn", fake)
    monkeypatch.setattr(X, "_connected", lambda: [{"key": "mini", "host": "mini"}])
    return said


def tick():
    asyncio.run(X.refresh_all())
    return X.peers()["mini"]


def test_one_missed_answer_keeps_a_young_report_and_two_do_not(answers):
    assert not tick()["stale"]
    answers["mini"] = (0, None)
    e = tick()
    assert not e["stale"] and e["error"] == "not answering" and e["offline_since"] > 0
    assert tick()["stale"]
    answers["mini"] = (200, {"host": "mini"})
    e = tick()
    assert not e["stale"] and e["misses"] == 0
    answers["mini"] = (0, None)
    assert not tick()["stale"]  # counted afresh


def test_one_missed_answer_on_an_old_report_is_gone(answers):
    tick()
    X._PEERS["mini"]["fetched_at"] -= X.STALE_AFTER + 1
    answers["mini"] = (0, None)
    assert tick()["stale"]


def test_a_computer_never_heard_from_is_gone_at_once(answers):
    answers["mini"] = (0, None)
    assert tick()["stale"]


def test_a_miss_and_then_disconnected_is_gone_at_once(answers, monkeypatch):
    tick()
    answers["mini"] = (0, None)
    assert not tick()["stale"]
    monkeypatch.setattr(X, "_connected", lambda: [])
    e = tick()
    assert e["stale"] and e["error"] == "not connected"


def refused(monkeypatch, *cands):
    monkeypatch.setattr(P, "candidates", lambda: [HERE, *cands])
    why = []
    assert A.choose_held(idea_payload(), why) is None
    return why


@pytest.mark.parametrize(
    "kw, more, said",
    [
        ({"battery": True}, {"takes": True}, "is on battery"),
        ({"room": 0}, {"takes": True}, "has no room for another session"),
        ({"level": "low"}, {"takes": True}, "its memory is low"),
        ({}, {"takes": False}, "is not switched on to take sessions"),
        ({}, {"takes": True, "stale": True}, "is offline or not answering"),
        ({}, {"takes": True, "supported": False}, "runs an older MindFlock"),
    ],
)
def test_a_start_that_stays_says_why(monkeypatch, kw, more, said):
    why = refused(monkeypatch, cand("mini", rep(host="mini", **kw), **more))
    assert len(why) == 1 and why[0].startswith("mini ") and said in why[0]


def test_every_other_computer_is_named(monkeypatch):
    why = refused(
        monkeypatch,
        cand("mini", rep(host="mini", battery=True), takes=True),
        cand("rig", rep(host="rig", room=0), takes=True),
    )
    assert "mini is on battery" in why[0] and "rig has no room" in why[0]


def test_auto_off_says_so_and_one_computer_says_nothing(monkeypatch):
    assert refused(monkeypatch) == []
    S.update({"auto": "off"})
    assert refused(monkeypatch, cand("mini", rep(host="mini"), takes=True)) == [
        "automatic placement is off on this computer"
    ]


def test_the_same_wait_is_noted_once():
    A._NOTED.clear()
    assert A._worth_a_note("t", "mini is on battery")
    assert not A._worth_a_note("t", "mini is on battery")
    assert A._worth_a_note("t", "mini has no room for another session")
