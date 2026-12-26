"""Unit-test isolation for stores tests/conftest.py does not redirect yet.

Placement's request ids (core.placement_apply / core.spawn_intent): the
starts waiting to hear from another device (placement_unsettled.json) and
the receipts of creates other devices placed here (placement_requests.json)
live under the MindFlock home; every unit test gets its own.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _placement_request_stores(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_UNSETTLED_FILE",
        str(tmp_path / "mindflock" / "placement_unsettled.json"),
    )
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_REQUESTS_FILE",
        str(tmp_path / "mindflock" / "placement_requests.json"),
    )
