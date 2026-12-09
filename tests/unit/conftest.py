"""Fixtures for tests/unit only (the suite-wide ones live in tests/conftest.py)."""

import pytest


@pytest.fixture(autouse=True)
def _redirect_setup_trust(tmp_path, monkeypatch):
    """The setup-trust store (``backend.web.core.setup_trust``: approvals of
    the commands a repository asks MindFlock to run) starts empty in every
    test, under ``tmp_path`` — never the developer's real home."""
    monkeypatch.setenv(
        "MINDFLOCK_SETUP_TRUST_FILE", str(tmp_path / "mindflock" / "setup_trust.json")
    )


@pytest.fixture
def trust_all(monkeypatch):
    """Every repository command counts as approved — for tests about what
    happens AFTER approval (the gate itself is tested in test_setup_trust)."""
    from backend.web.core import setup_trust

    monkeypatch.setattr(setup_trust, "gate", lambda *a, **k: None)
