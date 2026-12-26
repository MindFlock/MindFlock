"""A save that lands while another thread is reading settings.json must win:
the reader may use what it read, but never keep it as the process's copy."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.config import settings as S


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    S.invalidate()
    yield
    S.invalidate()


def test_a_save_during_a_read_is_not_undone(monkeypatch):
    S.update_settings(general={"serve_mode": "local"})
    S.invalidate()
    real = Path.read_text
    saved = []

    def read_then_someone_saves(self, *a, **k):
        text = real(self, *a, **k)
        if self.name == "settings.json" and not saved:
            saved.append(1)
            S.update_settings(general={"serve_mode": "tailscale"})
        return text

    monkeypatch.setattr(Path, "read_text", read_then_someone_saves)
    S.load_settings()  # read the old file just before the save
    assert saved
    assert S.load_settings().general.serve_mode == "tailscale"
