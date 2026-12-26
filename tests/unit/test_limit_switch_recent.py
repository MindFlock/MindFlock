"""``limit_switch.recent``: the last day's switches at a limit, one entry per
batch, as ``GET /api/usage`` serves them (``switches``) to the Usage
popover's Today, the bottom bar's ``⇄ Work`` flash and the tile's chip."""

from __future__ import annotations

import json

import pytest

from backend.web.core import limit_switch as ls

NOW = 1_800_000_000.0


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    ls._reset_for_tests()

    def write(switches):
        (tmp_path / "limit_switch.json").write_text(
            json.dumps({"switches": switches, "batches": {}, "pins": {}})
        )
        ls._reset_for_tests()

    yield write
    ls._reset_for_tests()


def _rec(batch, at, stage="done", **extra):
    rec = {
        "id": batch + "-x",
        "agent": "claude",
        "from": "personal",
        "from_label": "Personal",
        "to": "work",
        "to_label": "Work",
        "reset_at": NOW + 3600,
        "batch": batch,
        "at": at,
        "stage": stage,
    }
    rec.update(extra)
    return rec


def test_one_entry_per_batch_newest_first_with_its_sessions(journal):
    journal(
        {
            "api-auth": _rec("b1", NOW - 60),
            "flaky-ci": _rec("b1", NOW - 58, stage="typing"),
            "search-index": _rec("b2", NOW - 5, to="spare", to_label="Spare"),
        }
    )
    rows = ls.recent(NOW)
    assert [r["batch"] for r in rows] == ["b2", "b1"]
    assert rows[1]["titles"] == ["api-auth", "flaky-ci"]
    assert rows[1]["at"] == NOW - 58
    assert rows[1]["from_label"] == "Personal" and rows[1]["to_label"] == "Work"
    assert rows[1]["reset_at"] == NOW + 3600
    assert rows[0]["to_label"] == "Spare"


def test_only_switches_that_went_ahead_and_only_the_last_day(journal):
    journal(
        {
            "decided": _rec("b1", NOW - 10, stage="decided"),
            "given-up": _rec("b2", NOW - 10, gave_up=True, worked=False),
            "old": _rec("b3", NOW - ls.RECENT_S - 1),
            "relaunched": _rec("b4", NOW - 10, stage="relaunched"),
        }
    )
    assert [r["titles"] for r in ls.recent(NOW)] == [["relaunched"]]


def test_an_unknown_reset_is_none_never_zero(journal):
    journal({"api-auth": _rec("b1", NOW - 10, reset_at=None)})
    assert ls.recent(NOW)[0]["reset_at"] is None


def test_never_raises_on_a_broken_journal(journal, tmp_path):
    (tmp_path / "limit_switch.json").write_text("{not json")
    ls._reset_for_tests()
    assert ls.recent(NOW) == []
    journal({"x": "not a record", "y": _rec("b1", "soon")})
    assert ls.recent(NOW) == []


def test_api_usage_serves_them_as_switches(journal, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    journal({"api-auth": _rec("b1", NOW - 10)})
    monkeypatch.setattr(ls.time, "time", lambda: NOW)
    body = TestClient(server.app).get("/api/usage").json()
    assert [r["titles"] for r in body["switches"]] == [["api-auth"]]
