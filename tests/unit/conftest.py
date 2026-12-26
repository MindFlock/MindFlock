"""Unit-test fixtures shared by this folder only (the rest are tests/conftest.py)."""

from __future__ import annotations

import sys

import pytest


@pytest.fixture(autouse=True)
def _placement_request_stores(tmp_path, monkeypatch):
    """Placement's request ids (core.placement_apply / core.spawn_intent):
    the starts waiting to hear from another device and the receipts of
    creates other devices placed here live under the MindFlock home; every
    unit test gets its own."""
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_UNSETTLED_FILE",
        str(tmp_path / "mindflock" / "placement_unsettled.json"),
    )
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_REQUESTS_FILE",
        str(tmp_path / "mindflock" / "placement_requests.json"),
    )


@pytest.fixture(autouse=True)
def _cards_answered_forget():
    """A card answered in one test is not held off in the next
    (routes/decisions.py keeps the questions answered in the last seconds).
    Touches the module only when a test imported it."""
    yield
    routes = sys.modules.get("backend.web.routes.decisions")
    if routes is not None:
        with routes._GUARD:
            routes._ANSWERED.clear()
            routes._BUSY.clear()
