"""A usage-limit hold's REAL reset time survives a server restart
(core.limit_holds: ``queue_driver._LIMIT_RESET`` is kept in the same file as
the holds).

Pinned here: after a restart the account switch still knows when the spent
account comes back and marks it cooling until then (not the 5-hour guess);
the saved reset is valid only while it equals the title's hold; it goes with
the hold (popped, changed, pruned, renamed); a file from before this change
restores as before, and the file an older MindFlock reads keeps its holds;
damaged values are ignored; an unchanged hold is not written again; and a
hold the live meter re-arms keeps the meter's time as its real reset.

Every test runs on a temp store (tests/conftest.py) and fakes: no tmux, no
real CLI, no login read or changed.
"""

from __future__ import annotations

import json
import os
import types

import pytest

from backend.providers import profile_home as ph
from backend.web import server
from backend.web.core import limit_holds as LH
from backend.web.core import limit_switch as ls
from backend.web.core import queue_driver as qd
from backend.web.core import rename as _rename
from tests.unit.test_limit_switch import NOW, RESET, _accounts, srv  # noqa: F401


def _restart(now):
    """A server restart: every in-memory piece is gone, the files stay; the
    drain loop then restores the holds."""
    ls._reset_for_tests()
    LH._reset_for_tests()
    qd._LIMIT_STATE.clear()
    qd._LIMIT_RESET.clear()
    qd._QUEUE_STATE.clear()
    assert not qd._LIMIT_STATE and not qd._LIMIT_RESET
    LH.restore(now)


def _saved():
    with open(LH.store_path(), encoding="utf-8") as fh:
        return json.load(fh)


def _write(doc):
    os.makedirs(os.path.dirname(LH.store_path()), exist_ok=True)
    with open(LH.store_path(), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


# --------------------------------------------------------------------------- #
# The restart, end to end
# --------------------------------------------------------------------------- #
def test_after_a_restart_the_spent_account_cools_until_its_real_reset(
    srv,
):  # noqa: F811
    LH.restore(NOW - 60)  # the drain loop of the server before the restart
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")  # the hold read a real reset time

    _restart(NOW)
    assert qd._LIMIT_STATE["api-auth"] == RESET
    assert ls._known_reset("api-auth") == RESET

    assert ls.tick(srv, NOW) == ["api-auth"]
    # Not the 5-hour guess: the time the limit really resets.
    assert ph.cooling_until("claude", "personal", NOW) == RESET
    assert ph.cooling_until("claude", "personal", RESET + 1) is None


def test_a_fallback_hold_is_still_no_known_reset_after_a_restart():
    now = 1_000_000.0
    LH.restore(now)
    qd._LIMIT_STATE["guess"] = now + qd._LIMIT_FALLBACK
    _restart(now + 1)
    assert qd._LIMIT_STATE["guess"] == now + qd._LIMIT_FALLBACK
    assert ls._known_reset("guess") is None
    assert "resets" not in _saved() or "guess" not in _saved()["resets"]


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_the_reset_is_saved_with_its_hold_in_the_same_file():
    now = 1_000_000.0
    LH.restore(now)
    until = now + 7200.123456789  # survives the JSON round trip exactly
    qd._LIMIT_RESET["a"] = until
    qd._LIMIT_STATE["a"] = until
    doc = _saved()
    assert doc["holds"] == {"a": until}
    assert doc["resets"] == {"a": until}
    _restart(now + 1)
    assert qd._LIMIT_RESET["a"] == qd._LIMIT_STATE["a"] == until
    assert ls._known_reset("a") == until


def test_a_file_from_before_this_change_restores_as_before():
    now = 1_000_000.0
    _write({"holds": {"a": now + 600}, "owed": {}, "turns": {}})
    assert LH.restore(now) == 1
    assert qd._LIMIT_STATE["a"] == now + 600
    assert dict(qd._LIMIT_RESET) == {}
    assert ls._known_reset("a") is None


def test_the_holds_an_older_mindflock_reads_are_unchanged():
    """An older MindFlock reads ``holds``, ``owed`` and ``turns`` by key and
    ignores any other: the new part is a key of its own, and ``holds`` keeps
    its shape (title -> number)."""
    now = 1_000_000.0
    LH.restore(now)
    qd._LIMIT_RESET["a"] = now + 100
    qd._LIMIT_STATE["a"] = now + 100
    qd._LIMIT_STATE["b"] = now + 600
    doc = _saved()
    assert doc["holds"] == {"a": now + 100, "b": now + 600}
    assert set(doc) == {"holds", "owed", "turns", "resets"}
    assert isinstance(doc["owed"], dict) and isinstance(doc["turns"], dict)


@pytest.mark.parametrize(
    "resets",
    [
        "garbage",
        ["a"],
        {"a": "soon"},
        {"a": -5},
        {"a": None},
        {"a": True},
        {"": 1_000_100.0},
        {"a": 1_000_099.0},  # not the hold's time: not valid
        {"nohold": 1_000_100.0},  # no hold: not valid
    ],
)
def test_damaged_or_stale_resets_are_ignored(resets):
    now = 1_000_000.0
    _write({"holds": {"a": now + 100}, "resets": resets})
    assert LH.restore(now) == 1
    assert qd._LIMIT_STATE["a"] == now + 100
    assert dict(qd._LIMIT_RESET) == {}
    assert ls._known_reset("a") is None


def test_the_reset_goes_when_its_hold_goes_or_changes():
    now = 1_000_000.0
    LH.restore(now)
    for t in ("popped", "deleted", "changed"):
        qd._LIMIT_RESET[t] = now + 100
        qd._LIMIT_STATE[t] = now + 100
    qd._LIMIT_STATE.pop("popped")
    del qd._LIMIT_STATE["deleted"]
    qd._LIMIT_STATE["changed"] = now + 600  # a fallback re-armed it
    assert dict(qd._LIMIT_RESET) == {}
    assert _saved()["resets"] == {}
    assert ls._known_reset("changed") is None


def test_a_reset_is_pruned_with_its_long_ended_hold():
    now = 1_000_000.0
    LH.restore(now)
    old = now - LH.KEEP_EXPIRED_S - 1
    qd._LIMIT_RESET["ancient"] = old
    qd._LIMIT_STATE["ancient"] = old
    _restart(now)
    assert "ancient" not in qd._LIMIT_STATE
    assert "ancient" not in qd._LIMIT_RESET


def test_the_drain_drops_the_reset_of_a_session_that_is_gone(monkeypatch):
    now = 1_000_000.0
    LH.restore(now)
    qd._LIMIT_RESET["gone"] = now + 100
    qd._LIMIT_STATE["gone"] = now + 100
    fake = types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={}),
        _budget_overrides=lambda: {},
    )
    monkeypatch.setattr(qd, "_server", lambda: fake)
    for name in dir(qd):
        if name in ("_watch_limited_sessions", "_drain_mailboxes"):
            monkeypatch.setattr(qd, name, lambda *a, **k: None)
    monkeypatch.setattr(qd._limit_switch, "tick", lambda *a, **k: None)
    qd._drain_prompt_queues()
    assert "gone" not in qd._LIMIT_STATE and "gone" not in qd._LIMIT_RESET
    assert _saved()["holds"] == {} and _saved()["resets"] == {}


def test_a_rename_moves_the_reset_with_its_hold_once():
    now = 1_000_000.0
    LH.restore(now)
    qd._LIMIT_RESET["old"] = now + 100
    qd._LIMIT_STATE["old"] = now + 100
    _rename._rename_stores("old", "new")
    assert dict(qd._LIMIT_STATE) == {"new": now + 100}
    assert dict(qd._LIMIT_RESET) == {"new": now + 100}
    assert ls._known_reset("new") == now + 100
    assert _saved()["resets"] == {"new": now + 100}
    # Neither title is owed a paced start: the hold did not end.
    assert not LH.owed("old", now) and not LH.owed("new", now)
    _restart(now + 1)
    assert ls._known_reset("new") == now + 100


def test_an_unchanged_hold_is_not_written_again(monkeypatch):
    now = 1_000_000.0
    LH.restore(now)
    qd._LIMIT_RESET["a"] = now + 100
    qd._LIMIT_STATE["a"] = now + 100
    writes = []
    real = LH.atomic_write_json
    monkeypatch.setattr(
        LH, "atomic_write_json", lambda *a, **k: (writes.append(a), real(*a, **k))
    )
    for _ in range(5):  # five passes that re-read the same times
        qd._LIMIT_RESET["a"] = now + 100
        qd._LIMIT_STATE["a"] = now + 100
    assert writes == []


# --------------------------------------------------------------------------- #
# The live meter's time is a real reset time
# --------------------------------------------------------------------------- #
@pytest.fixture()
def pane(monkeypatch):
    clock = {"t": 1000.0}
    state = {"v": {"limited": True, "reset_at": None}, "live": None}
    monkeypatch.setattr(server.time, "time", lambda: clock["t"])
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda *a, **k: types.SimpleNamespace(
            returncode=0, stdout=b"usage limit reached"
        ),
    )

    class _Prov:
        def usage_limit_state(self, text, now=None, session_name=""):
            return state["v"]

        def usage_live(self):
            return state["live"]

    monkeypatch.setattr(server.providers, "resolve", lambda prog: _Prov())
    monkeypatch.setattr(
        server, "_live_limit_reset", lambda prov, now, inst=None: state["live"]
    )
    inst = types.SimpleNamespace(Program="claude")
    return clock, state, lambda: server._refresh_limit_state(inst, "t", "sess")


def test_a_hold_the_live_meter_re_arms_keeps_the_meters_time(pane):
    clock, state, refresh = pane
    qd._LIMIT_STATE["t"] = clock["t"] - 1  # our hold just ended
    state["live"] = clock["t"] + 5400  # the meter: still spent, resets then
    assert refresh() == clock["t"] + 5400
    assert ls._known_reset("t") == clock["t"] + 5400


def test_a_hold_the_meter_arms_with_no_banner_keeps_the_meters_time(pane):
    clock, state, refresh = pane
    state["v"] = {"limited": False, "reset_at": None}
    state["live"] = clock["t"] + 5400
    assert refresh() == clock["t"] + 5400
    assert ls._known_reset("t") == clock["t"] + 5400


def test_a_fallback_hold_is_no_known_reset(pane):
    clock, state, refresh = pane
    assert refresh() == clock["t"] + qd._LIMIT_FALLBACK
    assert ls._known_reset("t") is None
