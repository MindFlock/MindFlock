"""The Needs you list looks again when a published row changes state or asks
something else, not only when an event says so.

The bus says nothing about a new ask while the server starts (the quiet
window for notifications), nor when one question follows another (the
activity reads ``clarify`` throughout). An open page then kept its first list
until some other event came, up to a minute."""

from __future__ import annotations

import pytest

from backend.web.core import decisions as d
from backend.web.core import events


def _row(title="api", activity="idle", **over):
    row = {"title": title, "status": "running", "activity": activity, "stage": "agent"}
    row.update(over)
    return row


def _ask(dialog_id, question):
    return {
        "dialog_id": dialog_id,
        "dialog": {"id": dialog_id, "question": question},
    }


@pytest.fixture
def pokes(monkeypatch):
    got = []
    monkeypatch.setattr(events, "_SESSIONS_SNAPSHOT", [])
    monkeypatch.setattr(events, "_ROW_WATCHERS", [])
    d.unwatch()
    monkeypatch.setattr(d, "poke", lambda: got.append(1))
    d.watch()
    yield got
    d.unwatch()


def test_a_new_ask_is_looked_at_with_no_event_on_the_bus(pokes):
    events.set_sessions_snapshot([_row()])
    pokes.clear()
    events.patch_session_snapshot(
        "api", _row(activity="clarify", asking=_ask("a", "Run it?"))
    )
    assert pokes == [1]


def test_one_question_after_another_is_looked_at(pokes):
    events.set_sessions_snapshot(
        [_row(activity="clarify", asking=_ask("a", "Run it?"))]
    )
    pokes.clear()
    events.set_sessions_snapshot(
        [_row(activity="clarify", asking=_ask("b", "Delete it?"))]
    )
    assert pokes == [1]


def test_a_tick_that_changes_nothing_that_counts_is_quiet(pokes):
    events.set_sessions_snapshot([_row(), _row("web")])
    pokes.clear()
    # Another order, another clock, other numbers: the same states.
    events.set_sessions_snapshot([_row("web", activity_since=9), _row(cpu=40)])
    events.patch_session_snapshot("api", _row(cpu=80))
    assert pokes == []


def test_a_session_that_comes_or_goes_is_looked_at(pokes):
    events.set_sessions_snapshot([_row()])
    events.patch_session_snapshot("web", _row("web"))
    events.set_sessions_snapshot([_row()])
    assert len(pokes) == 3


def test_unwatch_leaves_the_rows_too(pokes):
    d.unwatch()
    pokes.clear()
    events.set_sessions_snapshot([_row("other")])
    assert pokes == []


def test_a_watcher_that_fails_never_breaks_a_publish(pokes):
    def bad():
        raise RuntimeError("no")

    events.on_rows_changed(bad)
    events.set_sessions_snapshot([_row("other")])
    assert [r["title"] for r in events.sessions_snapshot()] == ["other"]
