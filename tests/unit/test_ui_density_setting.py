"""Density (``ui.density``, SPEC §4.2, OD-14, T-028).

Comfortable (the default) or Compact. The browser applies it
(frontend/src/state/density.ts sets ``data-density`` on <html>,
frontend/src/styles/density.css holds the Compact sizes); the server only
stores it, cleans it, syncs it and lists it in the settings registry under
Appearance → Density.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as store
from backend.config import settings_schema
from backend.web import server
from backend.web.core import settings_sync

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"


def test_default_is_unset_and_omitted():
    ui = store.UiSettings()
    assert ui.density == ""
    assert "density" not in ui.to_dict()
    assert store.DENSITIES == ("comfortable", "compact")


@pytest.mark.parametrize(
    "raw, want",
    [
        ("compact", "compact"),
        ("comfortable", "comfortable"),
        (" Compact ", "compact"),
        ("COMFORTABLE", "comfortable"),
        ("cozy", ""),
        ("", ""),
        (None, ""),
        (30, ""),
    ],
)
def test_cleaned_to_one_of_the_two_words(raw, want):
    assert store.UiSettings.from_dict({"density": raw}).density == want


def test_round_trips():
    ui = store.UiSettings(density="compact")
    assert ui.to_dict() == {"density": "compact"}
    assert store.UiSettings.from_dict(ui.to_dict()) == ui


def test_it_syncs_with_its_own_label():
    assert "density" in settings_sync.SYNCED["ui"]
    assert settings_sync.LABELS["ui.density"] == "Density"


def test_the_registry_places_it_under_appearance_density():
    d = settings_schema.get_def("ui.density")
    assert d is not None
    assert (d.section, d.card, d.label) == ("appearance", "Density", "Row height")
    assert d.control == "select"
    assert d.default == "comfortable"
    assert tuple(d.options or ()) == store.DENSITIES
    assert d.scope == "synced"
    assert not d.file_only


def test_the_browser_keeps_the_same_words_and_sizes():
    ts = (FRONTEND / "state" / "density.ts").read_text()
    for word in store.DENSITIES:
        assert f'"{word}"' in ts
    css = (FRONTEND / "styles" / "density.css").read_text()
    # SPEC §4.2: Compact = 30 px rows, 12 px body, 24 px tile head.
    assert "--row-h: 30px;" in css
    assert "--fs-md: 12px;" in css
    assert "--tile-head-h: 24px;" in css
    index = (FRONTEND / "styles" / "index.css").read_text()
    assert '@import "./density.css" layer(components);' in index
    main = (FRONTEND / "main.tsx").read_text()
    assert "installDensity();" in main


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    return TestClient(server.app)


def test_post_settings_saves_it_and_get_reads_it_back(client):
    r = client.post("/api/settings", json={"ui": {"density": "compact"}})
    assert r.status_code == 200, r.text
    store.invalidate()
    assert store.load_settings().ui.density == "compact"
    got = client.get("/api/settings").json()["settings"]["ui"]
    assert got["density"] == "compact"

    client.post("/api/settings", json={"ui": {"density": "comfortable"}})
    store.invalidate()
    assert store.load_settings().ui.density == "comfortable"

    client.post("/api/settings", json={"ui": {"density": "huge"}})
    store.invalidate()
    assert store.load_settings().ui.density == ""
