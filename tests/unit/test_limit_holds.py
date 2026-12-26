"""Usage-limit holds that survive a restart, and paced starts when a limit
resets (core.limit_holds, SPEC §13.2, T-116).

Pinned here: a hold set before a restart comes back after it (the row still
reads its reset time), a store that was never restored never writes, a reset
that frees many sessions lets them carry on at most two per ten seconds, and
a "continue" typed just before a restart is not typed again after it.
"""

from __future__ import annotations

import asyncio
import json
import types

import pytest

from backend.web import server
from backend.web.core import events
from backend.web.core import limit_holds as LH
from backend.web.core import prompt_queue as _pq
from backend.web.core import queue_driver


def _restart():
    """What a server restart does to this module: memory gone, file kept."""
    LH._reset_for_tests()


def _saved():
    with open(LH.store_path(), encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def test_the_queue_driver_keeps_its_holds_here():
    assert queue_driver._LIMIT_STATE is LH.HOLDS
    assert server._LIMIT_STATE is LH.HOLDS


def test_nothing_is_written_before_the_store_is_restored(tmp_path):
    queue_driver._LIMIT_STATE["api-auth"] = 9_999_999_999.0
    queue_driver._LIMIT_STATE.pop("api-auth")
    assert not (tmp_path / "mindflock" / "limit_holds.json").exists()


def test_a_hold_survives_a_restart_and_keeps_its_reset_time(monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(LH.time, "time", lambda: now)
    LH.restore(now)
    until = now + 3 * 3600  # "Waits · 3:40 pm"
    queue_driver._LIMIT_STATE["api-auth"] = until
    assert _saved()["holds"] == {"api-auth": until}

    _restart()
    assert server._session_limited_until("api-auth") == 0.0  # memory is gone
    assert LH.restore(now + 60) == 1
    assert server._session_limited_until("api-auth") == until
    # Restored once per process: a second call reads nothing again.
    assert LH.restore(now + 61) == 0


def test_an_ended_hold_comes_back_for_a_while_then_not():
    """An ended hold is what tells the gate "the window reopened" apart from
    "a new limit"; one long past is dropped."""
    now = 1_000_000.0
    LH.restore(now)
    queue_driver._LIMIT_STATE["recent"] = now - 60
    queue_driver._LIMIT_STATE["ancient"] = now - LH.KEEP_EXPIRED_S - 1
    _restart()
    LH.restore(now)
    assert dict(queue_driver._LIMIT_STATE) == {"recent": now - 60}
    assert server._session_limited_until("recent") == 0.0  # ended: no countdown


def test_a_hold_set_in_memory_before_the_restore_wins():
    now = 1_000_000.0
    LH.restore(now)
    queue_driver._LIMIT_STATE["t"] = now + 100
    _restart()
    queue_driver._LIMIT_STATE["t"] = now + 999  # a pass that beat the loop
    LH.restore(now)
    assert queue_driver._LIMIT_STATE["t"] == now + 999
    assert _saved()["holds"]["t"] == now + 999


def test_an_unreadable_file_starts_empty(tmp_path):
    path = tmp_path / "mindflock" / "limit_holds.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert LH.restore(1_000.0) == 0
    assert dict(queue_driver._LIMIT_STATE) == {}


def test_the_file_holds_titles_and_times_only():
    now = 1_000_000.0
    LH.restore(now)
    queue_driver._LIMIT_STATE["api-auth"] = now + 10
    doc = _saved()
    assert set(doc) == {"holds", "owed", "turns", "resets"}
    assert all(isinstance(v, float) for part in doc.values() for v in part.values())


def test_the_drain_loop_restores_the_holds_before_its_first_pass(monkeypatch):
    calls = []
    monkeypatch.setattr(LH, "restore", lambda: calls.append("restore"))

    def _pass():
        calls.append("pass")
        raise asyncio.CancelledError

    monkeypatch.setattr(queue_driver, "_drain_prompt_queues", _pass)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(queue_driver._prompt_queue_drain_loop())
    assert calls == ["restore", "pass"]


def test_a_rename_keeps_an_owed_start_and_the_last_turn(monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(LH.time, "time", lambda: now)
    LH.restore(now)
    queue_driver._LIMIT_STATE["old"] = now - 1
    queue_driver._LIMIT_STATE.pop("old")  # hold ended: owed a paced start
    LH.started("other", now, after_limit=True)
    LH.started("old2", now, after_limit=True)
    LH.rename_session("old", "new")
    LH.rename_session("old2", "new2")
    assert LH.owed("new", now) and not LH.owed("old", now)
    assert not LH.may_start("new2", now + 1, after_limit=True)


# --------------------------------------------------------------------------- #
# Pacing
# --------------------------------------------------------------------------- #
def test_a_send_that_follows_no_hold_is_never_paced():
    now = 1_000.0
    LH.started("a", now, after_limit=True)
    LH.started("b", now, after_limit=True)
    assert LH.may_start("c", now)  # bucket full, but c had no hold
    LH.started("c", now)
    assert LH._PACE == [now, now]


def test_sessions_freed_by_one_reset_go_two_per_ten_seconds(monkeypatch):
    now = 1_000.0
    monkeypatch.setattr(LH.time, "time", lambda: now)
    titles = ["s%d" % i for i in range(5)]
    for t in titles:
        dict.__setitem__(LH.HOLDS, t, now - 1)
        LH.HOLDS.pop(t)  # the gate released each hold
    went = []
    for clock in (now, now + 5, now + 10, now + 15, now + 20):
        for t in titles:
            if t not in went and LH.may_start(t, clock):
                LH.started(t, clock)
                went.append(t)
    # Two at once, none 5 s later, two at 10 s, one at 20 s.
    assert LH._TURNS == {
        "s0": now,
        "s1": now,
        "s2": now + 10,
        "s3": now + 10,
        "s4": now + 20,
    }


def test_after_a_continue_on_the_limit_screen_none_follows_for_five_minutes():
    now = 1_000.0
    LH.restore(now)
    assert LH.may_start("t", now, after_limit=True)
    LH.started("t", now, after_limit=True)
    assert not LH.may_start("t", now + 60, after_limit=True)
    _restart()  # and not after a restart either
    LH.restore(now + 61)
    assert not LH.may_start("t", now + 61, after_limit=True)
    assert LH.may_start("t", now + LH.REPEAT_S, after_limit=True)


def test_an_owed_start_is_forgotten_after_an_hour(monkeypatch):
    now = 1_000.0
    monkeypatch.setattr(LH.time, "time", lambda: now)
    dict.__setitem__(LH.HOLDS, "t", now)
    LH.HOLDS.pop("t")
    assert LH.owed("t", now + 10)
    assert not LH.owed("t", now + LH.OWED_S + 1)


def test_a_new_hold_cancels_an_owed_start():
    dict.__setitem__(LH.HOLDS, "t", 1.0)
    LH.HOLDS.pop("t")
    LH.HOLDS["t"] = 9_999_999_999.0
    assert not LH.owed("t")


# --------------------------------------------------------------------------- #
# The reset watch, end to end (queue_driver._watch_one_limited)
# --------------------------------------------------------------------------- #
@pytest.fixture
def fleet(monkeypatch, isolate_settings_store):
    """Five live sessions parked on the limit screen of one account whose
    window just reopened; every shell-out replaced."""
    titles = ["w%d" % i for i in range(5)]
    h = types.SimpleNamespace(now=10_000.0, sent=[], titles=titles)
    inst = types.SimpleNamespace(Program="claude", Started=lambda: True, Status="")
    monkeypatch.setattr(server.time, "time", lambda: h.now)
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    monkeypatch.setattr(server.ENGINE, "instances", {t: inst for t in titles})
    monkeypatch.setattr(server, "_ensure_agent_session", lambda i, t: (t, None))
    monkeypatch.setattr(server, "_refresh_limit_state", lambda i, t, n: 0.0)
    monkeypatch.setattr(queue_driver, "_dialog_on_screen", lambda i, n: False)
    monkeypatch.setattr(server, "_send_escape_to_agent", lambda n: True)
    monkeypatch.setattr(
        server,
        "_send_to_agent",
        lambda n, text, submit=True: h.sent.append((n, h.now)) is None,
    )
    monkeypatch.setattr(events.BUS, "emit", lambda name, **kw: None)
    monkeypatch.setattr(
        server,
        "_EVENT_SNAPSHOT",
        {t: {"activity": "limit"} for t in titles},
        raising=False,
    )
    monkeypatch.setattr(queue_driver, "_LAST_RESTORE_EMIT", 0.0)
    for t in titles:
        server._QUEUE_STATE.pop(t, None)
        _pq.clear(t)
    yield h
    for t in titles:
        server._QUEUE_STATE.pop(t, None)
        _pq.clear(t)


def test_a_reset_does_not_continue_every_session_at_once(fleet):
    LH.restore(fleet.now)
    server._watch_limited_sessions()
    assert [n for n, _ in fleet.sent] == ["w0", "w1"]
    fleet.now += 5
    server._watch_limited_sessions()
    assert len(fleet.sent) == 2
    fleet.now += 5
    server._watch_limited_sessions()
    fleet.now += 10
    server._watch_limited_sessions()
    assert [n for n, _ in fleet.sent] == ["w0", "w1", "w2", "w3", "w4"]
    # Each continued exactly once.
    assert len({n for n, _ in fleet.sent}) == 5


def test_a_continue_is_not_typed_again_after_a_restart(fleet):
    LH.restore(fleet.now)
    server._watch_limited_sessions()
    assert [n for n, _ in fleet.sent] == ["w0", "w1"]
    _restart()
    for t in fleet.titles:
        server._QUEUE_STATE.pop(t, None)  # the drain's memory is gone too
    fleet.now += 30
    LH.restore(fleet.now)
    server._watch_limited_sessions()
    # w0 and w1 were continued 30 s ago, before the restart: not again.
    assert [n for n, _ in fleet.sent] == ["w0", "w1", "w2", "w3"]


def test_a_switch_and_a_turn_after_a_reset_share_one_pace():
    """Account switches (core.limit_switch) take from the same two starts per
    ten seconds as the turns that follow a reset."""
    from backend.web.core import limit_holds as lh
    from backend.web.core import limit_switch

    lh._reset_for_tests()
    try:
        now = 1_800_000_000.0
        limit_switch._paced(now)
        assert lh.may_start("a", now, after_limit=True)
        lh.started("a", now, after_limit=True)
        assert not limit_switch._pace_ok(now + 1)
        assert not lh.may_start("b", now + 1, after_limit=True)
        assert limit_switch._pace_ok(now + lh.PACE_S)
    finally:
        lh._reset_for_tests()
