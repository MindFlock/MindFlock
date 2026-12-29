"""A session moved to a computer on an older MindFlock (0.24.x, the other
computer not yet updated): what that side can't take is said before the
move and never half sent (scripts/qa/move_pair.py --b-repo proves it live).

The older side has no reader for a carried conversation: it starts the copy
from the summary brief and leaves the transcript in its inbox. So the newer
side asks its hello (``moves``) and sends no conversation to one that can't
take it, with the reason in plain words, and ``GET /api/devices`` carries the
same words for the Move to row.
"""

from __future__ import annotations

import asyncio

from backend.web.core import remote as R
from backend.web.core import session_handoff as SH


def test_this_build_says_how_a_session_moves_in():
    hello = R.hello_json()
    assert hello["moves"] == R.MOVE_PROTO >= 2


def test_a_hello_without_moves_is_an_older_mindflock():
    old = {"key": "mac-mini", "host": "mac-mini", "moves": 0}
    new = {"key": "rig", "host": "rig", "moves": R.MOVE_PROTO}
    assert not R.takes_conversation(old)
    assert not R.takes_conversation({"key": "x"})
    assert not R.takes_conversation({"moves": "garbage"})
    assert R.takes_conversation(new)
    assert R.older_move_words(new) == ""
    words = R.older_move_words(old)
    assert words.startswith("mac-mini runs an older MindFlock")
    assert "conversation goes as a summary" in words


def test_the_probe_keeps_the_peers_move_protocol():
    dev = {"key": "mac-mini", "moves": 0}
    old = {"app": "mindflock", "version": "0.24.2", "remote_control": True}
    R._apply_probe(dev, ("http://127.0.0.1:1", old), 1.0)
    assert dev["moves"] == 0 and dev["reachable"]
    R._apply_probe(dev, ("http://127.0.0.1:1", dict(old, moves=2)), 2.0)
    assert dev["moves"] == 2
    R._apply_probe(dev, ("http://127.0.0.1:1", dict(old, moves="x")), 3.0)
    assert dev["moves"] == 0
    assert R._device_state("never-seen-before")["moves"] == 0
    R._DEVICES.pop("never-seen-before", None)


def test_no_conversation_is_sent_to_an_older_mindflock(monkeypatch):
    """The conversation could travel (collect says ok), but the receiver is
    older: nothing is sent, and the reason says why in plain words."""
    sent = []
    monkeypatch.setattr(
        SH,
        "collect_conversation",
        lambda inst: {"ok": True, "agent": "claude", "id": "x", "files": []},
    )

    async def snapshot(*a, **k):  # pragma: no cover — must not be reached
        sent.append("snapshot")
        raise AssertionError("a conversation was sent to an older MindFlock")

    monkeypatch.setattr(SH, "_snapshot", snapshot)

    async def run(fn, *a):
        return fn(*a)

    old = {"key": "mac-mini", "host": "mac-mini", "moves": 0}
    res = asyncio.run(SH.send_conversation(old, object(), "billing-export", run))
    assert res["ok"] is False and res["handoff"] is None and not sent
    assert res["reason"] == R.older_move_words(old)


# --------------------------------------------------------------------------- #
# Reopen of a session that moved away: never a second live copy
# --------------------------------------------------------------------------- #
def _moved(monkeypatch, tmp_path, *, listed=True, reachable=True):
    from backend.web.core import placement_handoff as Hd
    from backend.web.core import placement_moves as PM

    monkeypatch.setattr(PM, "ensure_loaded", lambda: None)
    folder = tmp_path / "billing-export"
    folder.mkdir()
    rec = {
        "id": "abc123",
        "state": "done",
        "title": "billing-export",
        "device": "mac-mini",
        "remote_title": "billing-export",
        "left_folder": str(folder),
        "finished": 10.0,
    }
    monkeypatch.setattr(Hd, "_DONE", {"abc123": rec})
    monkeypatch.setitem(
        R._DEVICES,
        "mac-mini",
        {
            "key": "mac-mini",
            "host": "mac-mini",
            "reachable": reachable,
            "instances_ok": reachable,
            "instances": [{"title": "billing-export"}] if listed else [],
        },
    )
    return Hd, str(folder)


def test_a_session_still_on_the_other_computer_is_still_away(monkeypatch, tmp_path):
    Hd, folder = _moved(monkeypatch, tmp_path)
    m = Hd.still_away("billing-export", folder)
    assert m and m["id"] == "abc123"
    assert Hd.still_away_words(m) == (
        "billing-export moved to mac-mini and runs there now: open it there, "
        "or Bring it back to work on it here"
    )
    # Another folder of that name (a later session) is not that move's.
    assert Hd.still_away("billing-export", str(tmp_path)) is None


def test_reopen_is_the_way_out_when_the_other_copy_is_gone(monkeypatch, tmp_path):
    Hd, folder = _moved(monkeypatch, tmp_path, listed=False)
    assert Hd.still_away("billing-export", folder) is None
    (tmp_path / "x").mkdir()
    Hd, folder = _moved(monkeypatch, tmp_path / "x", reachable=False)
    assert Hd.still_away("billing-export", folder) is None
