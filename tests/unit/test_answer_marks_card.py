"""An answered card leaves the Needs you list with the answer itself
(``agent_io.mark_ask_answered``), not when the session's row is next read.

The row keeps reading ``clarify`` until the agent's next hook fires or the
screen is read again: a moment after the answer, or seconds while a tool
runs. The laptop saw the list hold an answered card for 0.5 to 7 s."""

from __future__ import annotations

import time

import pytest

from backend.web.core import agent_io
from backend.web.core import decisions as D

from .test_decisions import DIALOG, NOW, _row
from .test_decisions_gaps import sources  # noqa: F401 — the fixture

from backend.web.core import outbox as _outbox  # noqa: E402

REAL_OUTBOX = _outbox.outbox

ASKING = {
    "kind": "dialog",
    "ts": NOW - 120,
    "seq": 4,
    "dialog": DIALOG,
    "dialog_id": "d1",
    "parsed": True,
}


@pytest.fixture(autouse=True)
def marks(monkeypatch):
    monkeypatch.setattr(agent_io, "_ASK_MARKS", {})
    monkeypatch.setattr(agent_io, "_ASKS", {})


def _asks(cards):
    return [c for c in cards if (c.get("session") or {}).get("title") == "api-auth"]


def test_the_mark_holds_while_the_row_shows_that_prompt():
    agent_io.mark_ask_answered("w", "d1", 4)
    assert agent_io.ask_is_answered("w", {"dialog_id": "d1", "seq": 4})
    assert agent_io.ask_is_answered("w", {"dialog_id": None, "seq": None})
    assert not agent_io.ask_is_answered("other", {"dialog_id": "d1", "seq": 4})


def test_another_prompt_drops_the_mark():
    agent_io.mark_ask_answered("w", "d1", 4)
    assert not agent_io.ask_is_answered("w", {"dialog_id": "d2", "seq": 5})
    # dropped: the first prompt asked again later is a card again
    assert not agent_io.ask_is_answered("w", {"dialog_id": "d1", "seq": 4})
    agent_io.mark_ask_answered("w", "d1", 4)
    assert not agent_io.ask_is_answered("w", {"dialog_id": "d1", "seq": 5})


def test_the_mark_ends_on_its_own(monkeypatch):
    agent_io.mark_ask_answered("w", "d1", 4)
    later = time.monotonic() + agent_io.ASK_MARK_S + 1
    monkeypatch.setattr(agent_io.time, "monotonic", lambda: later)
    assert not agent_io.ask_is_answered("w", {"dialog_id": "d1", "seq": 4})


def test_the_list_leaves_an_answered_card_out_at_once(
    sources, monkeypatch  # noqa: F811
):
    # The real Waiting group over the same rows (the fixture stubs it).
    monkeypatch.setattr("backend.web.core.outbox.outbox", REAL_OUTBOX)
    sources[:] = [_row("api-auth", activity="clarify", asking=dict(ASKING))]
    assert len(_asks(D.decisions())) == 1
    t0 = time.perf_counter()
    agent_io.mark_ask_answered("api-auth", "d1", 4)
    assert _asks(D.decisions()) == []  # the row itself still says clarify
    took = time.perf_counter() - t0
    assert took < 1.0, took
    assert sources[0]["activity"] == "clarify"  # the rows are never changed
    # the next prompt is a card at once
    nxt = dict(ASKING, dialog_id="d2", seq=5, dialog=dict(DIALOG, id="d2"))
    sources[:] = [_row("api-auth", activity="clarify", asking=nxt)]
    assert len(_asks(D.decisions())) == 1
