"""Why a computer has no room, said where the person looks (u10 finding 10).

A computer with 6 GB available could read "has no room for another session"
and nothing more: the reason (the reserve, the margins, the agents still
starting) was only in that computer's own GET /api/launch-gate. Its peer
report now carries one plain sentence (``headroom.room_words``), and the
placement refusal and a waiting move say it.
"""

from __future__ import annotations

import pytest

from backend.web.core import fair_share as FS
from backend.web.core import launch_gate as LG
from backend.web.core import move_wait as MW
from backend.web.core import placement as P

G = 1024


def _b(**kw):
    out = dict(room=0, level="ok", reserve_mb=0, penalty_mb=0, to_come_mb=0)
    out.update(kw)
    return out


@pytest.mark.parametrize(
    "budget, said",
    [
        (
            _b(
                available_mb=6 * G,
                reserve_mb=3 * G,
                to_come_mb=2 * G,
                session_mb=2 * G,
                free_mb=G,
            ),
            "one more agent needs about 2 GB; 6 GB is free, but 5 GB is held back: "
            "3 GB kept free for the system, 2 GB for agents still starting",
        ),
        (
            _b(
                available_mb=6226,
                reserve_mb=2048,
                penalty_mb=1300,
                to_come_mb=2900,
                session_mb=700,
                free_mb=-22,
            ),
            "one more agent needs about 0.7 GB; 6 GB is free, but all of it is held "
            "back: 2 GB kept free for the system, 1.3 GB as a margin while memory is "
            "under strain, 3 GB for agents still starting",
        ),
        (
            _b(available_mb=6 * G, reserve_mb=G, session_mb=700, free_mb=300),
            "one more agent needs about 0.7 GB; 6 GB is free here, but Windows has "
            "too little to spare",
        ),
        (
            _b(available_mb=20 * G, session_mb=700, live=8, cap=8),
            "8 agents are already running, the most it starts by itself",
        ),
        (
            _b(level="critical", available_mb=300, session_mb=700),
            "its memory is critically low, so it starts nothing new by itself",
        ),
        (_b(level="unknown", available_mb=None, session_mb=700, live=2, cap=8), ""),
        (_b(room=2, available_mb=20 * G, session_mb=700), ""),
        (_b(room=None, level="unknown", available_mb=None), ""),
    ],
)
def test_the_sentence_is_plain_and_rounded(budget, said):
    got = LG.room_words(budget)
    assert got == said
    for word in ("reserve", "penalty", "psi", "swap", "MB", "cap"):
        assert word not in got


def test_the_report_carries_it_only_while_there_is_no_room(monkeypatch):
    full = _b(
        available_mb=6 * G,
        reserve_mb=3 * G,
        to_come_mb=2 * G,
        session_mb=2 * G,
        free_mb=G,
    )
    monkeypatch.setattr(
        LG, "assess", lambda **_k: {"level": "ok", "budget": full, "cost": {}}
    )
    h = FS.headroom(fresh=True)
    assert h["room_for"] == 0
    assert h["room_words"].startswith("one more agent needs about 2 GB; 6 GB is free")
    roomy = dict(full, room=3)
    monkeypatch.setattr(
        LG, "assess", lambda **_k: {"level": "ok", "budget": roomy, "cost": {}}
    )
    h = FS.headroom(fresh=True)
    assert h["room_for"] == 3 and h["room_words"] == ""


def _cand(headroom):
    return {
        "takes": True,
        "report": {"headroom": dict({"memory": {"level": "ok"}}, **headroom)},
    }


def test_the_refusal_says_why_after_no_room():
    words = "one more agent needs about 2 GB; only 1.2 GB is free"
    got = P.auto_target_refusal({}, _cand({"room_for": 0, "room_words": words}))
    assert got == "has no room for another session: " + words
    # An older computer's report has no sentence: the words stay as they were.
    assert (
        P.auto_target_refusal({}, _cand({"room_for": 0}))
        == "has no room for another session"
    )


def test_a_waiting_move_says_why_too(monkeypatch):
    from backend.web.core import placement_exchange as Ex

    words = "8 agents are already running, the most it starts by itself"
    monkeypatch.setattr(Ex, "is_linked_key", lambda _k: True)
    monkeypatch.setattr(
        Ex,
        "peers",
        lambda: {
            "full": {
                "stale": False,
                "report": {"headroom": {"room_for": 0, "room_words": words}},
            },
            "old": {"stale": False, "report": {"headroom": {"room_for": 0}}},
        },
    )
    assert MW.target_why("full", "claude") == "it has no room: " + words
    assert MW.target_why("old", "claude") == "it has no room"


def test_a_peers_sentence_crosses_the_link_as_one_line():
    from backend.web.core import placement_headroom as H

    mem = {"level": "ok", "free_mb": 100, "available_mb": 6000}
    words = "one more agent needs about 2 GB; only 1.2 GB is free"
    got = H.normalize({"memory": mem, "room_for": 0, "room_words": words})
    assert got["room_words"] == words
    bad = H.normalize(
        {"memory": mem, "room_for": 0, "room_words": "a\nb\u2028c\x1b[31m" + "x" * 900}
    )
    assert "\n" not in bad["room_words"] and "\x1b" not in bad["room_words"]
    assert bad["room_words"].startswith("a b c") and len(bad["room_words"]) == 300
    # With room, or from an older MindFlock, there is nothing to say.
    assert (
        H.normalize({"memory": mem, "room_for": 2, "room_words": words})["room_words"]
        == ""
    )
    assert H.normalize({"memory": mem, "room_for": 0})["room_words"] == ""
    assert (
        H.normalize({"memory": mem, "room_for": 0, "room_words": 7})["room_words"] == ""
    )
