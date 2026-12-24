"""The one Terminal font size (``ui.terminal_font_size``, SPEC §4.1, T-002).

Every xterm the web UI makes reads it (frontend/src/lib/terminalFont.ts); the
server only stores it, clamps it, syncs it and lists it in the settings
registry under Appearance → Terminal.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as store
from backend.config import settings_schema
from backend.web import server
from backend.web.core import settings_sync


def test_default_is_unset_and_omitted():
    ui = store.UiSettings()
    assert ui.terminal_font_size is None
    assert "terminal_font_size" not in ui.to_dict()
    assert store.TERMINAL_FONT_SIZE_DEFAULT == 13


@pytest.mark.parametrize(
    "raw, want",
    [
        (15, 15),
        ("15", 15),
        (14.6, 15),
        (3, store.TERMINAL_FONT_SIZE_MIN),
        (99, store.TERMINAL_FONT_SIZE_MAX),
        (float("inf"), None),
        ("nan", None),
        ("big", None),
        ("", None),
        (None, None),
        (True, None),
    ],
)
def test_clamped_to_whole_px(raw, want):
    got = store.UiSettings.from_dict({"terminal_font_size": raw}).terminal_font_size
    assert got == want
    if want is not None:
        assert isinstance(got, int)


def test_round_trips():
    ui = store.UiSettings(terminal_font_size=15)
    assert ui.to_dict() == {"terminal_font_size": 15}
    assert store.UiSettings.from_dict(ui.to_dict()) == ui


def test_it_syncs_with_its_own_label():
    assert "terminal_font_size" in settings_sync.SYNCED["ui"]
    assert settings_sync.LABELS["ui.terminal_font_size"] == "Terminal font size"


def test_the_registry_places_it_under_appearance_terminal():
    d = settings_schema.get_def("ui.terminal_font_size")
    assert d is not None
    assert (d.section, d.card, d.label) == ("appearance", "Terminal", "Font size")
    assert d.default == 13
    assert (d.min, d.max, d.unit) == (
        store.TERMINAL_FONT_SIZE_MIN,
        store.TERMINAL_FONT_SIZE_MAX,
        "px",
    )
    assert d.scope == "synced"
    assert not d.file_only


def test_the_browser_keeps_the_same_range():
    from pathlib import Path

    src = (
        Path(__file__).resolve().parents[2]
        / "frontend"
        / "src"
        / "lib"
        / "terminalFont.ts"
    ).read_text()
    assert f"TERM_FONT_SIZE_DEFAULT = {store.TERMINAL_FONT_SIZE_DEFAULT};" in src
    assert f"TERM_FONT_SIZE_MIN = {store.TERMINAL_FONT_SIZE_MIN};" in src
    assert f"TERM_FONT_SIZE_MAX = {store.TERMINAL_FONT_SIZE_MAX};" in src


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    return TestClient(server.app)


def test_post_settings_saves_it_clamped_and_get_reads_it_back(client):
    r = client.post("/api/settings", json={"ui": {"terminal_font_size": 15}})
    assert r.status_code == 200, r.text
    store.invalidate()
    assert store.load_settings().ui.terminal_font_size == 15
    got = client.get("/api/settings").json()["settings"]["ui"]
    assert got["terminal_font_size"] == 15

    client.post("/api/settings", json={"ui": {"terminal_font_size": 400}})
    store.invalidate()
    assert store.load_settings().ui.terminal_font_size == store.TERMINAL_FONT_SIZE_MAX
