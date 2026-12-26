"""core/session_view (T-182): each row's ``urgency`` and ``since``, the
sidebar's fleet order (SPEC §5.2, OD-88).

The urgency of every state is pinned over the same fixture rows the sidebar
and ``mindflock ls`` are pinned on (frontend/src/words/states.fixture.json),
and the same table is pinned on the web's side (fleetOrder.test.ts reads the
fixture too), so the server and the sidebar rank a row alike."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.web.core import session_view

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads(
    (ROOT / "frontend" / "src" / "words" / "states.fixture.json").read_text("utf-8")
)

#: The order (SPEC §5.2): waiting on you, stopped or failing, to check,
#: working, waiting to start, idle, finished.
STATE_URGENCY = {
    "asks": 0,
    "paused": 0,
    "failed": 1,
    "offline": 1,
    "review": 2,
    "working": 3,
    "waiting": 4,
    "moving": 4,
    "idle": 5,
    "landed": 6,
    "asleep": 6,
}


@pytest.mark.parametrize(
    "case", FIXTURE["rows"], ids=[c["row"]["title"] for c in FIXTURE["rows"]]
)
def test_every_state_has_its_urgency(case):
    assert session_view.fields(case["row"])["urgency"] == STATE_URGENCY[case["expect"]]


def test_the_order_names_seven_groups():
    assert session_view.ORDER == (
        "waiting",
        "stopped",
        "check",
        "working",
        "starting",
        "idle",
        "finished",
    )
    assert set(STATE_URGENCY.values()) == set(range(7))


def test_since_is_activity_since_or_none():
    assert (
        session_view.since_of({"activity": "idle", "activity_since": 1700.5}) == 1700.5
    )
    assert session_view.since_of({"activity": "idle", "activity_since": 0}) is None
    assert session_view.since_of({"activity": "idle"}) is None


def test_an_asleep_row_waits_since_it_was_put_to_sleep():
    row = {
        "activity": "idle",
        "activity_since": 100.0,
        "sleeping": {"since": 250.0, "why": "you"},
    }
    assert session_view.fields(row) == {"urgency": 6, "since": 250.0}


def test_overlay_stamps_this_devices_rows_only():
    rows = [
        {
            "title": "a",
            "activity": "clarify",
            "activity_since": 10.0,
            "asking": {"kind": "question", "text": "Which?"},
        },
        {
            "title": "mini::b",
            "device": "mini",
            "activity": "working",
            "urgency": 3,
            "since": 7.0,
        },
        "not a row",
    ]
    session_view.overlay(rows)
    assert rows[0]["urgency"] == 0
    assert rows[0]["since"] == 10.0
    # Another device's row keeps what its own server stamped.
    assert rows[1]["urgency"] == 3 and rows[1]["since"] == 7.0


def test_a_half_built_row_ranks_as_idle(monkeypatch):
    def boom(_row):
        raise RuntimeError("half built")

    monkeypatch.setattr(session_view._words, "state_of", boom)
    assert session_view.fields({"title": "x"}) == {"urgency": 5, "since": None}


def test_the_listing_stamps_both_paths():
    src = (ROOT / "backend" / "web" / "server.py").read_text("utf-8")
    start = src.index('@app.get("/api/instances")')
    body = src[start : src.index("\ndef _guest_rows", start)]
    assert body.count("_session_view.overlay(") == 2
    # Last, after the overlays that change a row's state.
    assert body.index("_sleep.overlay(cached)") < body.index(
        "_session_view.overlay(cached)"
    )
    assert body.index("_sleep.overlay(snap)") < body.index(
        "_session_view.overlay(snap)"
    )
