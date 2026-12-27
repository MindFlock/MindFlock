"""A computer whose memory can't be read has room "not known", never 0.

fair-share writes ``room_for: 0`` when the launch gate could not read memory
(no budget to count room in). Read as full, every move a person asked for to
such a computer failed with "it has no room" (found moving a session between
two real MindFlocks, scripts/qa/move_pair.py), while the launch gate itself
never holds anything back on unknown memory.
"""

from __future__ import annotations

from backend.web.core import move_wait
from backend.web.core import placement_exchange as ex
from backend.web.core import placement_headroom as H


def _raw(level, room):
    return {"memory": {"level": level, "free_mb": None}, "room_for": room}


def test_zero_room_on_unknown_memory_is_not_known():
    assert H.normalize(_raw("unknown", 0))["room_for"] is None
    assert H.normalize(_raw(None, 0))["room_for"] is None
    assert H.normalize(_raw("weird", 0.0))["room_for"] is None


def test_room_read_from_memory_is_kept():
    assert H.normalize(_raw("low", 0))["room_for"] == 0
    assert H.normalize(_raw("critical", 0))["room_for"] == 0
    assert H.normalize(_raw("ok", 3))["room_for"] == 3
    assert H.normalize(_raw("unknown", 2))["room_for"] == 2
    assert H.normalize(_raw("unknown", None))["room_for"] is None
    # Memory read (an older reading with no level): its 0 stands.
    old = {"memory": {"free_mb": 900, "reserve_mb": 512}, "room_for": 0}
    assert H.normalize(old)["room_for"] == 0


def test_a_move_to_a_computer_whose_memory_cant_be_read_is_not_refused(monkeypatch):
    rep = {"headroom": H.normalize(_raw("unknown", 0)), "agents": []}
    monkeypatch.setattr(ex, "is_linked_key", lambda key: True)
    monkeypatch.setattr(ex, "peers", lambda: {"mac-mini": {"report": rep}})
    assert move_wait.target_why("mac-mini", "") == ""
    full = {"headroom": H.normalize(_raw("low", 0)), "agents": []}
    monkeypatch.setattr(ex, "peers", lambda: {"mac-mini": {"report": full}})
    assert move_wait.target_why("mac-mini", "") == "it has no room"
