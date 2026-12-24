"""The bars' optional items (``ui.bars``, SPEC §5.1 "All three bars", T-009).

The browser decides which items exist and which are optional
(frontend/src/components/bars/registry.ts); the server only stores the
person's ticks as ``{"items": {id: bool}}``, cleans them, syncs them and lists
the setting under Appearance › Layout. Round 1's ``ui.statusbar`` is never
created.
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as store
from backend.config import settings_schema
from backend.web import server
from backend.web.core import settings_sync


def test_default_is_unset_and_omitted():
    ui = store.UiSettings()
    assert ui.bars is None
    assert "bars" not in ui.to_dict()


def test_there_is_no_statusbar_field():
    names = {f.name for f in dataclasses.fields(store.UiSettings)}
    assert "statusbar" not in names
    assert "bars" in names


@pytest.mark.parametrize(
    "raw, want",
    [
        ({"items": {"upper.mic": False}}, {"items": {"upper.mic": False}}),
        ({"items": {"a": True, "b": False}}, {"items": {"a": True, "b": False}}),
        ({"items": {" a ": True}}, {"items": {"a": True}}),
        # Only real booleans: "false" or 0 would read the wrong way round.
        ({"items": {"a": "false", "b": 0, "c": None}}, {"items": {}}),
        ({"items": {"": True, "x" * 65: True}}, {"items": {}}),
        ({"items": []}, {"items": {}}),
        ({}, {"items": {}}),
        (None, None),
        ("upper.mic", None),
        ([], None),
    ],
)
def test_it_keeps_only_string_ids_and_booleans(raw, want):
    assert store.UiSettings.from_dict({"bars": raw}).bars == want


def test_it_caps_the_number_of_items():
    raw = {"items": {"i%d" % n: True for n in range(store.BARS_ITEMS_MAX + 50)}}
    got = store.UiSettings.from_dict({"bars": raw}).bars
    assert len(got["items"]) == store.BARS_ITEMS_MAX


def test_round_trips():
    ui = store.UiSettings(bars={"items": {"upper.mic": False, "bottom.usage": True}})
    assert ui.to_dict() == {
        "bars": {"items": {"upper.mic": False, "bottom.usage": True}}
    }
    assert store.UiSettings.from_dict(ui.to_dict()) == ui


def test_it_syncs_with_its_own_label():
    assert "bars" in settings_sync.SYNCED["ui"]
    assert "bars" not in settings_sync.LOCAL["ui"]
    assert settings_sync.LABELS["ui.bars"] == "Items shown in the bars"


def test_the_registry_places_it_under_appearance_layout():
    d = settings_schema.get_def("ui.bars")
    assert d is not None
    assert (d.section, d.card, d.label) == ("appearance", "Layout", "Bars")
    assert d.scope == "synced"
    assert d.editor_surface == "layout"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    return TestClient(server.app)


def test_post_settings_saves_it_and_get_reads_it_back(client):
    r = client.post(
        "/api/settings", json={"ui": {"bars": {"items": {"upper.mic": False}}}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["ui"]["bars"] == {"items": {"upper.mic": False}}
    store.invalidate()
    assert store.load_settings().ui.bars == {"items": {"upper.mic": False}}
    got = client.get("/api/settings").json()["settings"]["ui"]
    assert got["bars"] == {"items": {"upper.mic": False}}

    # A save of the whole object replaces it (the browser always sends it all).
    client.post("/api/settings", json={"ui": {"bars": {"items": {"upper.help": True}}}})
    store.invalidate()
    assert store.load_settings().ui.bars == {"items": {"upper.help": True}}
