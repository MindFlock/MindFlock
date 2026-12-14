"""The row field ``ready_to_check`` (backend/web/core/ready_to_check.py).

"3 to check" was counted, but no session said "Ready to check" (pass-2 judge
M2): the count came from the open check cards, and the rows carried nothing
about them. Each row now names its session's open card, from the same cards
the count counts.
"""

from __future__ import annotations

import pytest

from backend.web.addons.todo import review
from backend.web.core import ready_to_check as rtc


def _card(session, cid, finished, state="open", closed=None):
    return {
        "id": cid,
        "session": session,
        "finished_at": finished,
        "verdict": {"state": state},
        "closed": closed,
    }


@pytest.fixture(autouse=True)
def _fresh():
    rtc.forget()
    yield
    rtc.forget()


def test_an_open_card_marks_its_session_and_nothing_else(monkeypatch):
    cards = [
        _card("release-notes", "rv_release-notes-aaaaaa", 100.0),
        _card("api-auth", "rv_api-auth-bbbbbb", 90.0, state="looks_good"),
        _card("docs", "rv_docs-cccccc", 80.0, state="sent_back"),
        _card("old", "rv_old-dddddd", 70.0, closed="merged"),
    ]
    monkeypatch.setattr(review, "list_cards", lambda include_closed=False: cards)
    assert rtc.row_field("release-notes") == {
        "card": "rv_release-notes-aaaaaa",
        "since": 100.0,
    }
    for title in ("api-auth", "docs", "old", "nobody"):
        assert rtc.row_field(title) is None


def test_the_newest_open_card_of_a_session_wins(monkeypatch):
    cards = [_card("s", "rv_s-old", 10.0), _card("s", "rv_s-new", 20.0)]
    monkeypatch.setattr(review, "list_cards", lambda include_closed=False: cards)
    assert rtc.row_field("s")["card"] == "rv_s-new"


def test_one_read_serves_a_snapshot_and_a_broken_store_reads_empty(monkeypatch):
    calls = []

    def cards(include_closed=False):
        calls.append(1)
        return [_card("s", "rv_s-1", 1.0)]

    monkeypatch.setattr(review, "list_cards", cards)
    for _ in range(5):
        assert rtc.row_field("s")
    assert len(calls) == 1
    rtc.forget()

    def boom(include_closed=False):
        raise OSError("review.json unreadable")

    monkeypatch.setattr(review, "list_cards", boom)
    assert rtc.row_field("s") is None


def test_the_count_and_the_rows_agree(monkeypatch, tmp_path):
    """The badge's ``ready`` (review.open_count) and the rows count the SAME
    cards: every open card names a session, so N to check = N rows (one card
    per session — cards are keyed by session + branch)."""
    cards = {
        "rv_a-1": _card("a", "rv_a-1", 3.0),
        "rv_b-1": _card("b", "rv_b-1", 2.0),
        "rv_c-1": _card("c", "rv_c-1", 1.0, state="dismissed"),
    }
    monkeypatch.setattr(review, "_load", lambda: {"cards": cards, "checkers": {}})
    monkeypatch.setattr(review, "_public", lambda c: dict(c, verdict=c["verdict"]))
    assert review.open_count() == 2
    marked = [t for t in ("a", "b", "c") if rtc.row_field(t)]
    assert marked == ["a", "b"]
