"""Per-session memory that used to grow for the life of the server.

``agent_state`` kept every session's last screen (a pane of text), probe
answer and miss run after the session was gone; ``session.git.diff`` kept the
whole text of the last diff of every worktree it ever diffed."""

from __future__ import annotations

import pytest

from backend.session.git import diff as diff_mod
from backend.web.core import agent_state, session_removal


@pytest.fixture()
def clean():
    dicts = (
        agent_state._LAST_PROBE,
        agent_state._MISSES,
        agent_state._PROBE_LOGGED_AT,
        agent_state._LAST_SCREEN,
    )
    saved = [dict(d) for d in dicts]
    for d in dicts:
        d.clear()
    yield
    for d, s in zip(dicts, saved):
        d.clear()
        d.update(s)


def _remember(title):
    agent_state.note_screen(title, "screen of " + title)
    agent_state._LAST_PROBE[title] = "live"
    agent_state._MISSES[title] = {"first": 1.0, "count": 1, "confirmed": False}
    agent_state._PROBE_LOGGED_AT[title] = 1.0


def _held(title):
    return [
        title in d
        for d in (
            agent_state._LAST_PROBE,
            agent_state._MISSES,
            agent_state._PROBE_LOGGED_AT,
            agent_state._LAST_SCREEN,
        )
    ]


def test_forget_drops_one_sessions_screen_and_probe_memory(clean):
    _remember("gone")
    _remember("stays")
    agent_state.forget("gone")
    assert _held("gone") == [False] * 4
    assert _held("stays") == [True] * 4
    assert agent_state.last_screen("stays", 60) == "screen of stays"
    agent_state.forget("never-seen")  # no error


def test_prune_keeps_only_live_sessions(clean):
    for i in range(40):
        _remember("s%d" % i)
    agent_state.prune(["s3", "s7"])
    assert sorted(agent_state._LAST_SCREEN) == ["s3", "s7"]
    assert sorted(agent_state._LAST_PROBE) == ["s3", "s7"]
    assert sorted(agent_state._MISSES) == ["s3", "s7"]
    assert sorted(agent_state._PROBE_LOGGED_AT) == ["s3", "s7"]


def test_the_pull_request_memory_survives_a_close(clean):
    # A session closed and reopened must still announce a merge that
    # happened in between, so what it last saw is kept.
    agent_state._LAST_PR_STATE["pr-s"] = ("b", "OPEN")
    try:
        agent_state.forget("pr-s")
        agent_state.prune([])
        assert agent_state._LAST_PR_STATE["pr-s"] == ("b", "OPEN")
    finally:
        agent_state._LAST_PR_STATE.pop("pr-s", None)


def test_the_removal_paths_call_it(clean, monkeypatch):
    seen = []
    monkeypatch.setattr(agent_state, "forget", lambda t: seen.append(("forget", t)))
    monkeypatch.setattr(
        agent_state, "prune", lambda live: seen.append(("prune", sorted(live)))
    )
    session_removal._forget_session_state("psm-x")
    session_removal._prune_session_state(["psm-a"])
    assert ("forget", "psm-x") in seen
    assert ("prune", ["psm-a"]) in seen


def test_diff_cache_drops_lapsed_entries_on_the_next_write(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(diff_mod.time, "monotonic", lambda: clock["t"])
    saved = dict(diff_mod._DIFF_CACHE)
    diff_mod._DIFF_CACHE.clear()
    try:
        for i in range(50):
            diff_mod._diff_cache_put(("/wt/%d" % i, "full"), object())
        assert len(diff_mod._DIFF_CACHE) == 50  # all inside their TTL
        assert diff_mod._diff_cache_get(("/wt/3", "full")) is not None
        clock["t"] += diff_mod._DIFF_TTL + 0.1
        fresh = object()
        diff_mod._diff_cache_put(("/wt/new", "full"), fresh)
        assert list(diff_mod._DIFF_CACHE) == [("/wt/new", "full")]
        assert diff_mod._diff_cache_get(("/wt/new", "full")) is fresh
    finally:
        diff_mod._DIFF_CACHE.clear()
        diff_mod._DIFF_CACHE.update(saved)
