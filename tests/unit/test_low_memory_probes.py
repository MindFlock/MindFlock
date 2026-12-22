"""The instances tick's stage probe (server._session_stage_for_tick): an
unwatched session reuses its stage for up to 20 s while memory is low or
once its agent has read idle for a minute, a sleeping one for five minutes;
the watched one, and every session whose agent is busy, is recomputed each
tick."""

from __future__ import annotations

import time

import pytest

from backend.web import server


class _Inst:
    def __init__(self, title):
        self.Title = title


@pytest.fixture
def probe(monkeypatch):
    calls = []

    def fresh(inst):
        calls.append(inst.Title)
        return {"stage": "agent", "n": len(calls)}

    monkeypatch.setattr(server, "_session_stage_fresh", fresh)
    monkeypatch.setattr(server, "_STAGE_LOW_MEMO", {})
    monkeypatch.setattr(server._ownership, "terminals", lambda t: 0)
    monkeypatch.setattr(server, "_HUMAN_INPUT_AT", {})
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    monkeypatch.setattr(server._agent_state, "_ACTIVITY_CACHE", {})
    return calls


def _reads(title, value, for_seconds):
    server._agent_state._ACTIVITY_CACHE[title] = {
        "reported": value,
        "state_since": time.time() - for_seconds,
    }


def test_normal_memory_recomputes_every_tick(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    inst = _Inst("bg")
    for _ in range(3):
        server._session_stage_for_tick(inst)
    assert probe == ["bg"] * 3


def test_normal_memory_reuses_a_quiet_unwatched_sessions_stage(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    inst = _Inst("bg")
    _reads("bg", "idle", server._STAGE_QUIET_S + 5)
    first = server._session_stage_for_tick(inst)
    assert server._session_stage_for_tick(inst) == first
    assert server._session_stage_for_tick(inst) == first
    assert probe == ["bg"]
    # Past the TTL it is computed again.
    t, ref, val = server._STAGE_LOW_MEMO["bg"]
    server._STAGE_LOW_MEMO["bg"] = (t - server._STAGE_LOW_TTL - 1, ref, val)
    server._session_stage_for_tick(inst)
    assert probe == ["bg", "bg"]
    # A workflow verb (commit / push / PR) shows on the next tick.
    server._forget_probes("bg")
    server._session_stage_for_tick(inst)
    assert probe == ["bg"] * 3


@pytest.mark.parametrize(
    "value,secs",
    [("working", 600), ("clarify", 600), ("limit", 600), ("idle", 10)],
)
def test_normal_memory_keeps_a_busy_or_just_idle_session_fresh(
    probe, monkeypatch, value, secs
):
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    inst = _Inst("s")
    _reads("s", value, secs)
    for _ in range(3):
        server._session_stage_for_tick(inst)
    assert probe == ["s"] * 3


def test_normal_memory_keeps_a_quiet_but_open_session_fresh(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    monkeypatch.setattr(server._ownership, "terminals", lambda t: 1)
    inst = _Inst("open")
    _reads("open", "idle", 600)
    for _ in range(3):
        server._session_stage_for_tick(inst)
    assert probe == ["open"] * 3


def test_a_sleeping_session_is_not_probed(probe, monkeypatch):
    """Asleep: no agent and no tmux session, so nothing in MindFlock moves
    its git state. One probe, then the kept stage — open in a pane or not."""
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: t == "zzz")
    monkeypatch.setattr(server._ownership, "terminals", lambda t: 1)
    inst = _Inst("zzz")
    first = server._session_stage_for_tick(inst)
    for _ in range(5):
        assert server._session_stage_for_tick(inst) == first
    assert probe == ["zzz"]
    t, ref, val = server._STAGE_LOW_MEMO["zzz"]
    server._STAGE_LOW_MEMO["zzz"] = (t - server._STAGE_LOW_TTL - 1, ref, val)
    server._session_stage_for_tick(inst)
    assert probe == ["zzz"]  # 20 s is not its TTL
    server._STAGE_LOW_MEMO["zzz"] = (t - server._STAGE_SLEEP_TTL - 1, ref, val)
    server._session_stage_for_tick(inst)
    assert probe == ["zzz", "zzz"]
    # Awake again: the ordinary rules.
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    server._session_stage_for_tick(inst)
    assert probe == ["zzz"] * 3


def test_quiet_seconds():
    st = server._agent_state
    now = 1000.0
    assert st.quiet_seconds("none", now) == 0.0
    st._ACTIVITY_CACHE["q"] = {"reported": "idle", "state_since": 900.0}
    try:
        assert st.quiet_seconds("q", now) == 100.0
        st._ACTIVITY_CACHE["q"]["reported"] = "offline"
        assert st.quiet_seconds("q", now) == 100.0
        st._ACTIVITY_CACHE["q"]["reported"] = "working"
        assert st.quiet_seconds("q", now) == 0.0
        st._ACTIVITY_CACHE["q"] = {"reported": "idle"}
        assert st.quiet_seconds("q", now) == 0.0
    finally:
        st._ACTIVITY_CACHE.pop("q", None)


def test_low_memory_reuses_an_unwatched_sessions_stage(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    inst = _Inst("bg")
    first = server._session_stage_for_tick(inst)
    assert server._session_stage_for_tick(inst) == first
    assert server._session_stage_for_tick(inst) == first
    assert probe == ["bg"]
    # Past the TTL it is computed again.
    t, ref, val = server._STAGE_LOW_MEMO["bg"]
    server._STAGE_LOW_MEMO["bg"] = (t - server._STAGE_LOW_TTL - 1, ref, val)
    server._session_stage_for_tick(inst)
    assert probe == ["bg", "bg"]


def test_low_memory_keeps_an_open_terminal_fresh(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    monkeypatch.setattr(
        server._ownership, "terminals", lambda t: 1 if t == "open" else 0
    )
    inst = _Inst("open")
    for _ in range(3):
        server._session_stage_for_tick(inst)
    assert probe == ["open"] * 3


def test_low_memory_keeps_a_session_typed_into_fresh(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    server._HUMAN_INPUT_AT["typed"] = time.time() - 5
    inst = _Inst("typed")
    for _ in range(3):
        server._session_stage_for_tick(inst)
    assert probe == ["typed"] * 3
    # A minute after the last keystroke it may wait like the rest: the stage
    # the last tick computed is reused.
    server._HUMAN_INPUT_AT["typed"] = time.time() - server._STAGE_HANDS_ON_S - 1
    server._session_stage_for_tick(inst)
    server._session_stage_for_tick(inst)
    assert probe == ["typed"] * 3


def test_a_namesake_never_inherits_the_kept_stage(probe, monkeypatch):
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    server._session_stage_for_tick(_Inst("s"))
    server._session_stage_for_tick(_Inst("s"))  # a recreated session, same title
    assert probe == ["s", "s"]


def test_a_workflow_verb_forgets_the_kept_stage(probe, monkeypatch):
    """Commit / push / PR call _forget_probes: the next tick must show the
    stage they produced, memory low or not."""
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    inst = _Inst("w")
    server._session_stage_for_tick(inst)
    server._forget_probes("w")
    server._session_stage_for_tick(inst)
    assert probe == ["w", "w"]


def test_unknown_presence_reads_as_watched(probe, monkeypatch):
    def boom(t):
        raise RuntimeError("ownership store broken")

    monkeypatch.setattr(server._ownership, "terminals", boom)
    assert server._session_watched("x") is True


def test_the_snapshot_publisher_uses_it():
    import inspect

    src = inspect.getsource(server._session_snapshot)
    assert "_session_stage_for_tick(i)" in src
    assert "_session_stage_fresh(i)" not in src


def test_a_reused_stage_is_donated_to_the_memo(probe, monkeypatch):
    """The other reader (the /api/events ticker) goes through the 2.5 s memo:
    the stage reused while memory is low must be there, or that reader
    recomputes every background session's stage each pass."""
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    monkeypatch.setattr(server, "_PROBE_CACHE", {})

    def no_probe(inst):
        raise AssertionError("the memo should have served this")

    inst = _Inst("bg")
    first = server._session_stage_for_tick(inst)
    server._PROBE_CACHE.clear()  # whatever the first pass left, gone
    assert server._session_stage_for_tick(inst) == first  # reused...
    monkeypatch.setattr(server, "_session_stage", no_probe)
    assert server._session_stage_cached(inst) == first  # ...and donated
    assert probe == ["bg"]


def test_the_diff_stat_recheck_backs_off_for_a_quiet_session(probe, monkeypatch):
    """With the stage reused, the +/- re-check (rev-parse + merge-base +
    status every 10 s) was the largest thing an idle session still cost."""
    from backend.web.core import snapshot as snap

    monkeypatch.setattr(server, "_memory_low", lambda: False)
    assert snap._diff_stat_ttl("bg") == snap._DIFF_STAT_TTL  # no reading yet
    _reads("bg", "working", 600)
    assert snap._diff_stat_ttl("bg") == snap._DIFF_STAT_TTL
    _reads("bg", "idle", server._STAGE_QUIET_S + 5)
    assert snap._diff_stat_ttl("bg") == snap._DIFF_STAT_TTL_QUIET
    assert snap._DIFF_STAT_TTL < snap._DIFF_STAT_TTL_QUIET < snap._DIFF_STAT_TTL_LOW
    # Open in a pane: back to 10 s. Low memory: a minute, as before.
    monkeypatch.setattr(server._ownership, "terminals", lambda t: 1)
    assert snap._diff_stat_ttl("bg") == snap._DIFF_STAT_TTL
    monkeypatch.setattr(server, "_memory_low", lambda: True)
    assert snap._diff_stat_ttl("bg") == snap._DIFF_STAT_TTL_LOW
    assert snap._diff_stat_ttl() == snap._DIFF_STAT_TTL_LOW
