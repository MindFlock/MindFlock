"""The card list says when it is incomplete (``decisions.decisions(gaps=…)``).

Every source the list is built from is stubbed here (no real store, no real
engine): each one that fails names itself in ``gaps``, a builder that raises
names its part, and the session rows count as missing until the server's
instances tick has published them. An empty ``gaps`` is a complete list.
"""

from __future__ import annotations

import pytest

from backend.web import server
from backend.web.core import decisions as D

from .test_decisions import _row

#: (dotted attribute, the gap it names when it raises)
SOURCES = [
    ("backend.web.core.outbox.outbox", "waiting"),
    ("backend.web.core.flights.list_flights", "flights"),
    ("backend.web.addons.todo.review.list_cards", "reviews"),
    ("backend.web.addons.followup.store.list_rows", "followups"),
    ("backend.web.core.autopilot.snapshot", "autopilot"),
    ("backend.web.core.placement.takes_cards", "placement"),
    ("backend.web.core.memory_episode.cards", "memory"),
    ("backend.providers.profile_home._history_cards", "history"),
    ("backend.web.core.limit_switch.cards", "limit_switch"),
    ("backend.web.core.test_plans.list_plans", "plans"),
    ("backend.web.core.overlap.current", "overlap"),
    ("backend.web.core.decisions_home.cards", "home"),
]


@pytest.fixture
def sources(monkeypatch):
    """Every source answers, empty; the rows are published."""
    rows = [_row("api", activity="working")]
    monkeypatch.setattr("backend.web.core.events.sessions_snapshot", lambda: list(rows))
    monkeypatch.setattr(
        "backend.web.core.outbox.outbox",
        lambda which, gaps=None: {"groups": {"waiting": []}},
    )
    monkeypatch.setattr(
        "backend.web.core.flights.list_flights", lambda include_finished=False: []
    )
    monkeypatch.setattr("backend.web.addons.todo.review.list_cards", lambda: [])
    monkeypatch.setattr("backend.web.addons.followup.store.list_rows", lambda: [])
    monkeypatch.setattr("backend.web.core.autopilot.snapshot", lambda: {})
    monkeypatch.setattr("backend.web.core.placement.takes_cards", lambda: [])
    monkeypatch.setattr("backend.web.core.memory_episode.cards", lambda: [])
    monkeypatch.setattr("backend.providers.profile_home._history_cards", lambda now: [])
    monkeypatch.setattr("backend.web.core.limit_switch.cards", lambda gaps=None: [])
    monkeypatch.setattr("backend.web.core.test_plans.list_plans", lambda: [])
    monkeypatch.setattr("backend.web.core.overlap.current", lambda rows: [])
    monkeypatch.setattr("backend.web.core.decisions_home.cards", lambda now=None: [])
    monkeypatch.setattr(
        "backend.web.core.overlap.cards", lambda ctx, overlaps, dismissed=(): []
    )
    monkeypatch.setattr(D, "dismissed", lambda: [])
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(server, "_SNAPSHOT_AT", 1000.0)
    return rows


def _boom(*_a, **_kw):
    raise OSError("can't read it")


def test_a_list_from_every_source_is_complete(sources):
    gaps = []
    D.decisions(gaps=gaps)
    assert gaps == []


@pytest.mark.parametrize("attr,name", SOURCES)
def test_a_source_that_fails_names_itself(sources, monkeypatch, attr, name):
    monkeypatch.setattr(attr, _boom)
    gaps = []
    assert isinstance(D.decisions(gaps=gaps), list)  # the list never fails
    assert gaps == [name]


def test_the_rows_count_as_missing_until_the_tick_publishes_them(sources, monkeypatch):
    monkeypatch.setattr(server, "_SNAPSHOT_AT", 0.0)
    gaps = []
    D.decisions(gaps=gaps)
    assert gaps == ["sessions"]


def test_without_gaps_the_call_is_as_before(sources, monkeypatch):
    monkeypatch.setattr("backend.web.core.outbox.outbox", _boom)
    assert D.decisions() == D.decisions(gaps=[])


def test_a_builder_that_raises_names_its_part(monkeypatch):
    def bad(ctx, w):
        raise ValueError("odd row")

    monkeypatch.setitem(D._WAITING_BUILDERS, "prompt", bad)
    gaps = []
    D.build([], [{"kind": "prompt", "title": "api"}], now=1.0, gaps=gaps)
    assert gaps == ["waiting"]
    gaps = []
    rows = [_row("api", activity="working")]
    monkeypatch.setattr(
        "backend.web.core.decisions_extra.row_cards", lambda ctx, r: _boom()
    )
    D.build(rows, [], now=1.0, gaps=gaps)
    assert gaps == ["sessions"]
    monkeypatch.setattr(D, "_halted_card", lambda ctx, f: _boom())
    gaps = []
    D.build([], [], now=1.0, flights=[{"id": "f1", "state": "halted"}], gaps=gaps)
    assert gaps == ["flights"]


def test_a_session_row_that_cant_be_built_is_a_gap_of_the_list(sources, monkeypatch):
    monkeypatch.setattr(
        "backend.web.core.decisions_extra.row_cards", lambda ctx, r: _boom()
    )
    gaps = []
    D.decisions(gaps=gaps)
    assert gaps == ["sessions"]


# --- sources that used to hide their own error (N2) --------------------------------


@pytest.mark.parametrize(
    "attr,name",
    [
        ("backend.web.core.self_watch.asks", "helpers"),
        ("backend.web.addons.todo.store.for_person", "todos"),
        ("backend.web.core.unattended.items", "unattended"),
        ("backend.web.core.flights.list_flights", "flights"),
    ],
)
def test_a_source_the_outbox_reads_names_itself_when_it_fails(monkeypatch, attr, name):
    from backend.web.core import outbox as O

    monkeypatch.setattr("backend.web.core.events.sessions_snapshot", lambda: [])
    monkeypatch.setattr("backend.web.core.team_runs.list_runs", lambda *a, **k: [])
    monkeypatch.setattr("backend.web.server._pending_rows", lambda: [])
    monkeypatch.setattr("backend.web.core.autopilot.snapshot", lambda: {})
    for other in (
        "backend.web.core.self_watch.asks",
        "backend.web.addons.todo.store.for_person",
        "backend.web.core.unattended.items",
    ):
        monkeypatch.setattr(other, lambda: [])
    monkeypatch.setattr(
        "backend.web.core.flights.list_flights", lambda include_finished=False: []
    )
    monkeypatch.setattr(attr, _boom)
    gaps = []
    assert O.outbox("all", gaps=gaps)["groups"]["waiting"] == []
    assert gaps == [name]
    assert O.outbox("all")["groups"]["waiting"] == []  # without gaps: as before


def test_the_outbox_s_gaps_reach_the_list(sources, monkeypatch):
    def outbox(which, gaps=None):
        gaps.append("todos")
        return {"groups": {"waiting": []}}

    monkeypatch.setattr("backend.web.core.outbox.outbox", outbox)
    gaps = []
    D.decisions(gaps=gaps)
    assert gaps == ["todos"]


def test_the_history_cards_that_cant_be_built_are_a_gap(sources, monkeypatch):
    import backend.providers.profile_home as ph

    monkeypatch.setattr(ph, "_history_cards", _boom)
    assert ph.history_cards() == []  # the public one still never raises
    gaps = []
    D.decisions(gaps=gaps)
    assert gaps == ["history"]


def test_the_limit_switch_names_itself_when_its_cards_or_store_fail(
    tmp_path, monkeypatch
):
    from backend.web.core import limit_switch as LS

    LS._reset_for_tests()
    monkeypatch.setattr(LS, "_cards", _boom)
    gaps = []
    assert LS.cards(gaps=gaps) == [] and gaps == ["limit_switch"]
    assert LS.cards() == []
    monkeypatch.undo()
    store = tmp_path / "limit_switch.json"
    store.write_text("{not json", "utf-8")
    monkeypatch.setattr(LS, "_store_path", lambda: store)
    LS._reset_for_tests()
    gaps = []
    assert LS.cards(gaps=gaps) == [] and gaps == ["limit_switch"]
    store.write_text('{"batches": {}}', "utf-8")
    gaps = []
    assert LS.cards(gaps=gaps) == [] and gaps == []  # read again: whole
    store.unlink()
    LS._reset_for_tests()
    gaps = []
    assert LS.cards(gaps=gaps) == [] and gaps == []  # missing is empty, not a gap
    LS._reset_for_tests()


def test_every_gap_name_says_which_kinds_it_holds_back():
    names = {name for _a, name in SOURCES} | {
        "sessions",
        "helpers",
        "todos",
        "unattended",
    }
    assert names <= set(D.GAP_KINDS)
    assert D.gap_kinds("sessions") is None and D.gap_kinds("no such") is None
    assert D.gap_kinds("reviews") == {"review"}
    assert D.gap_kinds("autopilot") == frozenset()
