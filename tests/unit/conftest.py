"""Unit-test fixtures shared by this folder only (the rest are tests/conftest.py)."""

from __future__ import annotations

import sys

import pytest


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
