"""``Engine.save`` asks tmux about another server's session whose folder is
gone while it holds the cross-process state lock. A session that is alive was
asked about again by every save — a tmux process each time, with every other
save waiting behind it. A live answer is now remembered for a short while;
"gone" never is (that session is dropped from the file and not asked about
again)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.web.core import engine as engine_mod


@pytest.fixture(autouse=True)
def _fresh():
    engine_mod._TMUX_ALIVE.clear()
    yield
    engine_mod._TMUX_ALIVE.clear()


def _probe(monkeypatch, codes):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(returncode=codes.pop(0) if codes else 1)

    monkeypatch.setattr(engine_mod.mux, "run", run)
    return calls


def test_a_live_session_is_asked_about_once_not_on_every_save(monkeypatch):
    calls = _probe(monkeypatch, [0])
    assert all(engine_mod._tmux_session_exists("other") for _ in range(10))
    assert len(calls) == 1
    assert calls[0][:2] == ["tmux", "has-session"]


def test_the_answer_lapses(monkeypatch):
    calls = _probe(monkeypatch, [0, 1])
    clock = [100.0]
    monkeypatch.setattr(engine_mod.time, "monotonic", lambda: clock[0])
    assert engine_mod._tmux_session_exists("other") is True
    clock[0] += engine_mod._TMUX_ALIVE_S + 0.1
    assert engine_mod._tmux_session_exists("other") is False
    assert len(calls) == 2


def test_gone_is_never_remembered(monkeypatch):
    calls = _probe(monkeypatch, [1, 0])
    assert engine_mod._tmux_session_exists("other") is False
    assert engine_mod._tmux_session_exists("other") is True  # asked again
    assert len(calls) == 2


def test_each_title_has_its_own_answer_and_the_memo_is_bounded(monkeypatch):
    calls = _probe(monkeypatch, [0] * 600)
    for i in range(300):
        assert engine_mod._tmux_session_exists("s%d" % i)
    assert len(calls) == 300
    assert len(engine_mod._TMUX_ALIVE) <= 257


def test_no_tmux_reads_as_gone(monkeypatch):
    def boom(argv, **kw):
        raise FileNotFoundError("tmux")

    monkeypatch.setattr(engine_mod.mux, "run", boom)
    assert engine_mod._tmux_session_exists("other") is False
    assert engine_mod._TMUX_ALIVE == {}
