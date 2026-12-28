"""What a person asked for goes first in the launch gate (judge 7 daily 4).

A two-line New started its first line at once; the second waited more than
6 minutes behind an agent's automatic start that the live-agent cap held
("1 launch ahead of it; the first waits: 11 agents are running; automatic
starts stop at 1"). The cap is for automatic starts. So: the rest of New's
lines (intent ``list``) wait only behind other starts a person asked for,
go ahead of every automatic start in the queue, and the cap never holds
them; automatic starts keep their order; the cap itself is unchanged.
"""

from __future__ import annotations

import time

import pytest

from backend import cpu_pressure, memory_pressure
from backend.web.core import launch_gate as gate
from backend.web.core import spawn_intent

GiB = 1024**3


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    gate._reset_for_tests()
    monkeypatch.setattr(gate, "AUTO_DRAIN", False)
    for k in (
        "MINDFLOCK_AGENT_WARMUP_MB",
        "MINDFLOCK_AUTO_LAUNCH_SPACING",
        "MINDFLOCK_AUTO_SPACING_FAST",
        "MINDFLOCK_LAUNCH_QUEUE_MAX",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(
        cpu_pressure,
        "snapshot",
        lambda fresh=False, proc_root=None: {
            "level": "ok",
            "psi": {"some_avg60": 30.0},
        },
    )
    snap = {
        "level": "ok",
        "available": 15 * GiB,
        "total": 20 * GiB,
        "available_pct": 75.0,
        "psi": None,
    }
    monkeypatch.setattr(memory_pressure, "snapshot", lambda fresh=False: dict(snap))
    monkeypatch.setattr(
        memory_pressure,
        "thresholds",
        lambda: {
            "low": (0.15, 2 * GiB, 20.0, 5.0),
            "critical": (0.07, 1 * GiB, 40.0, 15.0),
        },
    )
    # The scenario's cap: 1 live agent, and 2 already running (long since
    # warm), so every automatic start waits for the cap.
    monkeypatch.setenv("MINDFLOCK_MAX_LIVE_AGENTS", "1")
    gate.set_probe(lambda: [("mindflock_a%d" % i, 0.0) for i in range(2)])
    yield
    gate.set_probe(None)
    gate._reset_for_tests()


def _titles():
    return [it["title"] for it in gate.status()["queued"]]


def test_the_rest_of_news_lines_are_a_persons_ask():
    assert spawn_intent.of("new", "new") == spawn_intent.LIST
    assert spawn_intent.asked(spawn_intent.LIST)
    assert spawn_intent.asked(spawn_intent.PERSON)
    assert not spawn_intent.asked(spawn_intent.AGENT)


def test_a_new_line_starts_while_an_automatic_start_waits_for_the_cap():
    held = gate.gate_auto("worker-api", lambda: None, kind="spawn")
    assert held["why"] == "cap"
    # The person's second line: nothing they asked for is ahead, and the cap
    # is not theirs. It goes now (None = go), it does not queue behind.
    assert gate.gate_auto("fix-typo-signup-page", lambda: None, kind="new") is None
    go, _reason, _why = gate.admit("fix-typo-2", spawn_intent.LIST)
    assert go is False and _why == "spacing"  # the stagger still paces it
    # The automatic one still waits for the cap: the cap is as it was.
    assert _titles() == ["worker-api"]
    assert gate.decide("auto", fresh=True)["why"] == "cap"


def test_a_waiting_new_line_goes_ahead_of_automatic_starts_and_starts_first():
    started = []
    gate.gate_auto("auto-1", lambda: started.append("auto-1"), kind="spawn")
    gate.gate_auto("auto-2", lambda: started.append("auto-2"), kind="flight")
    # A start just noted: the stagger holds the next one, so the New lines
    # wait their turn — ahead of the automatic ones, in their own order.
    gate.note_start("first-line", auto=True)
    for t in ("line-2", "line-3"):
        rec = gate.gate_auto(t, lambda t=t: started.append(t), kind="new")
        assert rec is not None and rec["intent"] == spawn_intent.LIST
    assert _titles() == ["line-2", "line-3", "auto-1", "auto-2"]
    assert gate.status()["queued"][0]["position"] == 1
    later = time.time() + 600
    assert gate.drain_once(now=later) == "line-2"
    assert gate.drain_once(now=later + 600) == "line-3"
    # Then the automatic ones, still held by the cap, in their order.
    assert gate.drain_once(now=later + 1200) is None
    assert _titles() == ["auto-1", "auto-2"]
    assert gate.status()["queued"][0]["why"] == "cap"
    assert started == ["line-2", "line-3"]


def test_automatic_starts_keep_their_order_and_their_cap():
    for t in ("a", "b", "c"):
        assert gate.gate_auto(t, lambda: None, kind="spawn")["why"] in ("cap", "queue")
    assert _titles() == ["a", "b", "c"]
    assert gate.drain_once(now=time.time() + 600) is None
    assert _titles() == ["a", "b", "c"]
    # A person's paced start (Start all) also goes ahead of them.
    gate.enqueue("restart-me", lambda: None, kind="revive", intent="person", paced=True)
    assert _titles() == ["restart-me", "a", "b", "c"]
