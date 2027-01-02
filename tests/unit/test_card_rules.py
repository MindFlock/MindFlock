"""What becomes a Needs you card (core.card_rules, w200): housekeeping is
never a card, and finished work that passed is a deliverable, not a card."""

from __future__ import annotations

import json

import pytest

from backend.web.core import card_rules as R
from backend.web.core import decisions as D
from backend.web.core import deliverables as V

NOW = 1_900_000_000.0


def _row(title="csv-export", **kw):
    r = {"title": title, "status": "running", "activity": "idle", "program": "claude"}
    r.update(kw)
    return r


def _review(session="csv-export", **kw):
    c = {
        "id": "c_csv",
        "session": session,
        "title": "Add CSV export in src/export.py",
        "branch": "feat/csv-export",
        "base": "main",
        "diff": {"files": 2, "added": 71, "removed": 4},
        "finished_at": NOW - 360,
        "claims": [
            {
                "text": "Its tests pass",
                "evidence": {"result": "pass", "how": "14 passed"},
            },
            {"text": "Amounts keep two decimals", "evidence": {"result": "pass"}},
        ],
        "verdict": {"state": "open"},
        "closed": None,
        "live": True,
    }
    c.update(kw)
    return c


def _build(reviews=(), cards_in=(), rows=None, rules=True):
    delivered: list = []
    cards = D.build(
        rows if rows is not None else [_row()],
        [],
        now=NOW,
        reviews=list(reviews),
        cards_in=list(cards_in),
        delivered=delivered,
        rules=rules,
    )
    return cards, delivered


# --------------------------------------------------------------------------- #
# Finished work
# --------------------------------------------------------------------------- #
def test_finished_work_that_passed_is_a_deliverable_not_a_card():
    cards, delivered = _build([_review()])
    assert cards == []
    (d,) = delivered
    assert d["session"] == "csv-export"
    assert d["words"] == "Add CSV export in src/export.py: all 2 passed"
    assert d["at"] == NOW - 360
    assert d["key"].startswith("c_csv")


def test_the_link_is_its_pull_request():
    _c, (d,) = _build([_review(pr={"url": "https://github.com/acme/api/pull/9"})])
    assert d["link"] == "https://github.com/acme/api/pull/9"


@pytest.mark.parametrize(
    "change, why",
    [
        ({"claims": []}, "no check ran"),
        (
            {"claims": [{"text": "Tests pass", "evidence": {"result": "fail"}}]},
            "a check failed",
        ),
        (
            {"claims": [{"text": "Tests pass", "evidence": {"result": "none"}}]},
            "a check did not run or has no proof",
        ),
        ({"check": {"state": "working", "session": "checker"}}, "a check still runs"),
        ({"check": {"state": "stopped"}}, "the reviewing agent was stopped"),
        (
            {"check": {"state": "done", "status": "failed"}},
            "the reviewing agent found a problem or could not tell",
        ),
        (
            {"check": {"state": "done", "status": "unsure"}},
            "the reviewing agent found a problem or could not tell",
        ),
        ({"report": {"status": "blocked"}}, "the worker reported it did not finish"),
        (
            {"diff": {"files": 4, "added": 10, "removed": 0}},
            "it changed far more than was asked",
        ),
        (
            {
                "title": "Tidy the wording",
                "diff": {"files": 1, "added": 1400, "removed": 200},
            },
            "it changed far more than was asked",
        ),
        (
            {"verdict": {"state": "open", "half": {"far": "push"}}},
            "it stopped half way",
        ),
    ],
)
def test_unsure_finished_work_is_still_a_card(change, why):
    c = _review(**change)
    checks = D._review_checks(c, None)
    assert R.review_passed(c, checks) == (False, why)
    cards, delivered = _build([c])
    assert [x["kind"] for x in cards] == ["review"] and delivered == []


def test_a_reviewer_that_said_done_keeps_it_passed():
    c = _review(check={"state": "done", "status": "done", "summary": "all good"})
    cards, delivered = _build([c])
    assert cards == [] and len(delivered) == 1


def test_changed_not_committed_work_stays_a_card():
    """It has no checks at all: not run is unsure."""
    row = _row(
        activity="idle",
        uncommitted={"files": 3, "additions": 10, "deletions": 1},
    )
    cards, delivered = _build(rows=[row])
    assert delivered == []
    assert all(c["kind"] != "review" for c in cards)


def test_a_builder_without_the_rules_still_makes_every_card():
    cards, delivered = _build([_review()], rules=False)
    assert [c["kind"] for c in cards] == ["review"] and delivered == []


@pytest.mark.parametrize(
    "task, diff, big",
    [
        ("Fix src/a.py", {"files": 3}, False),
        ("Fix src/a.py", {"files": 4}, True),
        ("Fix src/a.py and README.md", {"files": 6}, False),
        ("Fix src/a.py and README.md", {"files": 7}, True),
        (
            "Make the page friendlier",
            {"files": 30, "added": 900, "removed": 600},
            False,
        ),
        ("Make the page friendlier", {"files": 30, "added": 900, "removed": 601}, True),
        ("Bump to 1.2.3 per https://x.io/a.b", {"added": 10}, False),
    ],
)
def test_far_more_than_asked(task, diff, big):
    assert R.too_big(task, diff) is big


def test_named_files():
    assert R.named_files("Fix src/a.py, then README.md and src/a.py.") == [
        "src/a.py",
        "README.md",
    ]
    assert R.named_files("Bump 1.2.3; see https://x.io/p.html") == []


# --------------------------------------------------------------------------- #
# Housekeeping
# --------------------------------------------------------------------------- #
def _ask(kind, cid=None, **kw):
    c = {
        "id": cid or "%s-1" % kind,
        "kind": kind,
        "band": "yours",
        "session": None,
        "since": NOW - 60,
        "headline": "a question about MindFlock",
        "yes": None,
        "no": None,
        "extras": [],
        "_acts": {},
    }
    c.update(kw)
    return c


@pytest.mark.parametrize("kind", sorted(R.HOUSEKEEPING))
def test_housekeeping_is_never_a_card(kind):
    cards, _ = _build(cards_in=[_ask(kind)], rows=[])
    assert cards == []
    cards, _ = _build(cards_in=[_ask(kind)], rows=[], rules=False)
    assert [c["kind"] for c in cards] == [kind]


@pytest.mark.parametrize(
    "kind",
    ["account_switch", "memory_move", "approval", "setup", "budget", "home_confirm"],
)
def test_other_asks_stay_cards(kind):
    cards, _ = _build(cards_in=[_ask(kind)], rows=[])
    assert [c["kind"] for c in cards] == [kind]


#: Where each housekeeping ask is answered instead of Needs you: the place
#: in words, the route that answers it, and the page of the app that calls
#: that route. Nothing a person must answer is left with no place.
PLACES = {
    "device_takes": (
        "the computer's own row: Add a computer, May it take sessions",
        "post",
        "/api/placement/takes/{device}",
        "frontend/src/components/devices/AddComputer.tsx",
        "/api/placement/takes/",
    ),
    "memory": (
        "MindFlock's own memory, under Usage and the memory bar item",
        "post",
        "/api/self/restart/{component}",
        "frontend/src/lib/selfMemory.ts",
        "/api/self/restart/",
    ),
    "share_history": (
        "Settings, Accounts: the pool's Share conversation history switch",
        "put",
        "/api/settings/auth-profiles/pools/{agent}",
        "frontend/src/components/settings/screens/Accounts.tsx",
        "/api/settings/auth-profiles/pools/",
    ),
    "finish_line": (
        "the project's page: its finish line, Sounds good",
        "post",
        "/api/project/{pid}/statements",
        "frontend/src/components/projects/projectsApi.ts",
        '"/statements", { agree: true }',
    ),
}


def test_every_housekeeping_ask_has_a_place_outside_needs_you():
    import pathlib

    from backend.web import server

    assert set(PLACES) == set(R.HOUSEKEEPING)
    paths = server.app.openapi()["paths"]
    root = pathlib.Path(__file__).resolve().parents[2]
    for kind, (words, method, route, page, call) in PLACES.items():
        assert words, kind
        assert method in paths.get(route, {}), (kind, route)
        assert call in (root / page).read_text(encoding="utf-8"), (kind, page)


def test_a_housekeeping_ask_does_not_hide_its_sessions_real_card():
    """One card per session: the housekeeping ask is left out before that
    rule, so the session's other card shows."""
    hk = _ask("memory", session={"title": "csv-export"}, band="blocked")
    c = _review(claims=[{"text": "Tests pass", "evidence": {"result": "fail"}}])
    cards, _ = _build([c], cards_in=[hk])
    assert [x["kind"] for x in cards] == ["review"]


# --------------------------------------------------------------------------- #
# The deliverables store
# --------------------------------------------------------------------------- #
@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    V._reset_for_tests()
    yield tmp_path
    V._reset_for_tests()


def _entry(key="k1", at=NOW - 100, **kw):
    e = {
        "key": key,
        "lineage_id": "lin-1",
        "session": "csv-export",
        "words": "Add CSV export: all 2 passed",
        "at": at,
        "link": "",
    }
    e.update(kw)
    return e


def test_a_deliverable_is_recorded_once(store, monkeypatch):
    monkeypatch.setattr(V, "_project_of", lambda lid, rows: "acme")
    assert V.record([_entry()]) == 1
    assert V.record([_entry()]) == 0  # the list's next read writes nothing
    V._reset_for_tests()
    assert V.record([_entry()]) == 0  # known from the file after a restart
    (got,) = V.since(0)
    assert got == {
        "lineage_id": "lin-1",
        "session": "csv-export",
        "project": "acme",
        "words": "Add CSV export: all 2 passed",
        "at": NOW - 100,
        "link": "",
    }


def test_since_is_newest_first_and_after_the_mark(store):
    V.record([_entry("a", NOW - 300), _entry("b", NOW - 100), _entry("c", NOW - 200)])
    assert [d["at"] for d in V.since(NOW - 250)] == [NOW - 100, NOW - 200]


def test_the_project_comes_from_projects_read_only(store, monkeypatch):
    from backend.web.core import projects

    monkeypatch.setattr(
        projects, "memberships", lambda rows: {"p-acme": {"lin-1": {}}, "p-x": {}}
    )
    V.record([_entry()])
    assert V.since(0)[0]["project"] == "p-acme"


def test_a_session_in_no_project_has_an_empty_project(store, monkeypatch):
    from backend.web.core import projects

    monkeypatch.setattr(projects, "memberships", lambda rows: {})
    V.record([_entry()])
    assert V.since(0)[0]["project"] == ""


def test_the_store_is_bounded(store, monkeypatch):
    monkeypatch.setattr(V, "MAX_KEPT", 3)
    monkeypatch.setattr(V.time, "time", lambda: NOW)
    V.record([_entry("k%d" % i, NOW - 1000 + i) for i in range(5)])
    assert len(V.since(0)) == 3
    V.record([_entry("old", NOW - V.KEEP_S - 5)])
    assert "old" not in json.dumps(json.loads((store / V.STORE).read_text()))


def test_a_renamed_session_keeps_its_deliverables(store):
    V.record([_entry()])
    from backend.web.core import rename_stores

    rename_stores._deliverables("csv-export", "csv-export-2")
    assert [d["session"] for d in V.since(0)] == ["csv-export-2"]


def test_the_live_list_records_what_passed(store, monkeypatch):
    """decisions() hands build's deliverables to the store."""
    from backend.web.core import events

    monkeypatch.setattr(events, "sessions_snapshot", lambda: [_row()])
    from backend.web.addons.todo import review

    monkeypatch.setattr(review, "list_cards", lambda *a, **k: [_review()])
    monkeypatch.setattr(V, "_project_of", lambda lid, rows: "")
    cards = D.decisions()
    assert all(c["kind"] != "review" for c in cards)
    assert [d["session"] for d in V.since(0)] == ["csv-export"]


def test_the_contract_projects_clear_reads():
    """backend.web.core.deliverables.since(at: float) → list of dicts with
    exactly these keys."""
    import inspect

    assert list(inspect.signature(V.since).parameters) == ["at"]
