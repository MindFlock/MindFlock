"""The settings registry (backend/config/settings_schema.py, SPEC §9.1–9.5).

One list of every setting drives settings search, the scope chips, Changed
from default and ``mindflock settings``. These tests keep it complete (every
settings.json field is placed or named as not a setting), keep its entries
well-formed (sections from the 1.0 tree, labels and help within the row
grammar), keep its scopes in step with settings sync, and check what
``GET /api/settings/schema`` reports as ``changed``.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from backend import providers
from backend.config import settings as S
from backend.config import settings_schema as R
from backend.web.addons import notify
from backend.web.core import settings_sync

HAND_WRITTEN = [d for d in R.registry() if not d.id.startswith("notifications.rule.")]


def _all_field_ids():
    return [
        "%s.%s" % (g, f.name)
        for g, obj in S.Settings()._groups().items()
        for f in dataclasses.fields(obj)
    ]


# --------------------------------------------------------------------------- #
# Complete
# --------------------------------------------------------------------------- #


def test_every_settings_field_is_placed_or_named_as_not_a_setting():
    assert R.unplaced_fields() == []


def test_not_settings_names_real_fields_and_says_why():
    ids = set(_all_field_ids())
    for sid, why in R.NOT_SETTINGS.items():
        assert sid in ids, sid
        assert why.strip(), sid
    assert not set(R.NOT_SETTINGS) & set(R._PLACED)


def test_placed_names_only_real_fields():
    assert set(R._PLACED) <= set(_all_field_ids())


def test_every_placed_field_is_in_the_registry():
    ids = {d.id for d in R.registry()}
    assert set(R._PLACED) <= ids


def test_one_entry_per_notification_rule():
    ids = {d.id for d in R.registry()}
    for rule in notify.NOTIFY_RULES:
        assert "notifications.rule." + rule["id"] in ids


def test_ids_are_unique():
    ids = [d.id for d in R.registry()]
    assert len(ids) == len(set(ids))


# --------------------------------------------------------------------------- #
# Well-formed
# --------------------------------------------------------------------------- #


def test_the_tree_is_twenty_one_sections_plus_projects():
    groups = {g for g, _ in R.SECTION_GROUPS}
    assert all(s.group in groups for s in R.SECTIONS)
    # Twenty, and Connections on its own page since newcomer judge 5
    # (finding 7: nobody looked for Connect GitHub under Health).
    assert len([s for s in R.SECTIONS if s.id != "projects"]) == 21
    conn = next(s for s in R.SECTIONS if s.id == "connections")
    assert (conn.group, conn.label) == ("work", "Connections")
    assert {d.id for d in R.registry() if d.section == "connections"} == {
        "github.token",
        "github.oauth_client_id",
    }
    assert all(s.norm in R.SCOPES for s in R.SECTIONS)
    assert len({s.id for s in R.SECTIONS}) == len(R.SECTIONS)


def test_every_section_has_a_setting():
    used = {d.section for d in R.registry()}
    assert {s.id for s in R.SECTIONS} <= used


@pytest.mark.parametrize("d", R.registry(), ids=lambda d: d.id)
def test_entry_fields_are_from_their_lists(d):
    assert d.section in {s.id for s in R.SECTIONS}
    assert d.card.strip()
    assert d.label.strip()
    assert d.control in R.CONTROLS
    assert d.scope in R.SCOPES
    assert d.editor_surface in R.EDITOR_SURFACES
    assert d.storage in ("settings.json", "localStorage", "ideas.json", "router.json")
    if d.options is not None:
        assert d.default in d.options, (d.default, d.options)
    if isinstance(d.default, (int, float)) and not isinstance(d.default, bool):
        if d.min is not None:
            assert d.default >= d.min
        if d.max is not None:
            assert d.default <= d.max
    json.dumps(d.to_dict())  # the wire format is plain JSON


@pytest.mark.parametrize("d", HAND_WRITTEN, ids=lambda d: d.id)
def test_row_grammar(d):
    # SPEC §9.1: label in sentence case, at most 6 words; one line of help of
    # at most 80 characters.
    assert len(d.label.split()) <= 6, d.label
    # A label may open on a number ("5-hour window under", SPEC §8.6).
    assert (
        d.label[0].isupper() or d.label[0].isdigit() or d.label.split()[0] in ("ntfy",)
    ), d.label
    assert d.help.strip() and "\n" not in d.help
    assert len(d.help) <= 80, (len(d.help), d.help)


def test_browser_entries_are_browser_scoped_and_keyed():
    browser = [d for d in R.registry() if d.storage == "localStorage"]
    assert browser
    for d in browser:
        assert d.id.startswith("browser.")
        assert d.scope == "browser"
        assert d.storage_key
        assert d.storage_format in ("text", "flag", "json")


def test_secrets_match_the_settings_addon():
    from backend.web.addons.settings import _SECRET_FIELDS

    assert R.SECRET_IDS == {"%s.%s" % gf for gf in _SECRET_FIELDS}
    for sid in R.SECRET_IDS - set(R.NOT_SETTINGS):
        d = R.get_def(sid)
        assert d is not None and d.secret and d.control == "secret"


def test_scopes_follow_settings_sync():
    for d in R.registry():
        if d.storage != "settings.json" or d.id.startswith("notifications.rule."):
            continue
        group, _, fld = d.id.partition(".")
        synced = fld in settings_sync.SYNCED.get(group, ())
        local = fld in settings_sync.LOCAL.get(group, ())
        assert synced or local, d.id
        assert d.scope == ("synced" if synced else "computer"), d.id


def test_the_registry_document_is_committed_and_current():
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "docs/schemas/settings.registry.json"
    committed = json.loads(path.read_text(encoding="utf-8"))
    current = R.registry_document()
    assert committed["settings"] == json.loads(json.dumps(current["settings"]))
    assert committed["sections"] == current["sections"]


# --------------------------------------------------------------------------- #
# Values and changed
# --------------------------------------------------------------------------- #


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    S.invalidate()
    yield tmp_path
    S.invalidate()


def _row(payload, sid):
    return next(r for r in payload["settings"] if r["id"] == sid)


def test_nothing_is_changed_on_an_empty_store(home):
    p = R.schema_payload()
    assert p["changed"] == 0
    assert all(r["changed"] in (False, None) for r in p["settings"])


def test_an_empty_experiments_record_is_not_a_change(home):
    """A new install writes ui.experimental as {"items": {}, "kept": []} on
    first load: "Changed from default" said 1 with nothing changed (newcomer
    judge 4). A record that holds a choice still counts."""
    S.update_settings(ui={"experimental": {"items": {}, "kept": []}})
    p = R.schema_payload()
    assert _row(p, "ui.experimental")["changed"] is False
    assert p["changed"] == 0
    S.update_settings(ui={"experimental": {"items": {"canvas": True}, "kept": []}})
    assert _row(R.schema_payload(), "ui.experimental")["changed"] is True


def test_a_saved_value_is_changed_and_a_value_equal_to_default_is_not(home):
    S.update_settings(general={"long_command_minutes": 25, "revive_on_start": False})
    p = R.schema_payload()
    assert _row(p, "general.long_command_minutes")["changed"] is True
    assert _row(p, "general.long_command_minutes")["value"] == 25
    # Saved, but the same as the default (off): not a change.
    assert _row(p, "general.revive_on_start")["changed"] is False
    assert p["changed"] == 1


def test_the_default_agent_the_app_would_pick_anyway_is_not_a_change(home, monkeypatch):
    """Judge 7 daily 7: picking Claude Code again on Agents saved "claude"
    against a blank default, and "Default agent" stayed listed as changed.
    A saved agent equal to what blank picks is not a change; another is."""
    from backend.config import program

    monkeypatch.setattr(program, "installed_fallback", lambda default: "claude")
    S.update_settings(coding_cli={"default_provider": "claude"})
    assert _row(R.schema_payload(), "coding_cli.default_provider")["changed"] is False
    S.update_settings(coding_cli={"default_provider": "codex"})
    assert _row(R.schema_payload(), "coding_cli.default_provider")["changed"] is True
    # On a computer where blank picks another agent, "claude" is a choice.
    monkeypatch.setattr(program, "installed_fallback", lambda default: "copilot")
    S.update_settings(coding_cli={"default_provider": "claude"})
    assert _row(R.schema_payload(), "coding_cli.default_provider")["changed"] is True


def test_secrets_are_masked(home):
    S.update_settings(github={"token": "gh_secret_value"})
    p = R.schema_payload()
    row = _row(p, "github.token")
    assert row["value"] == "\u2022\u2022\u2022set"
    assert row["changed"] is True
    assert "gh_secret_value" not in json.dumps(p)


def test_a_muted_rule_is_changed(home):
    rule = next(r for r in notify.NOTIFY_RULES if r.get("default_enabled", True))
    S.update_settings(notifications={"muted_rules": [rule["id"]]})
    row = _row(R.schema_payload(), "notifications.rule." + rule["id"])
    assert row["value"] is False
    assert row["changed"] is True


def test_browser_entries_carry_no_value(home):
    row = _row(R.schema_payload(), "browser.card_words")
    assert row["value"] is None and row["changed"] is None


def test_set_by_env(home, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_KEEP_AWAKE", "on")
    assert _row(R.schema_payload(), "general.keep_awake")["set_by_env"] is True
    monkeypatch.delenv("MINDFLOCK_KEEP_AWAKE")
    assert _row(R.schema_payload(), "general.keep_awake")["set_by_env"] is False


def test_filters(home):
    S.update_settings(cleanup={"after_days": 30})
    p = R.schema_payload(changed_only=True)
    assert [r["id"] for r in p["settings"]] == ["cleanup.after_days"]
    p = R.schema_payload(section="voice")
    assert p["settings"] and all(r["section"] == "voice" for r in p["settings"])


# --------------------------------------------------------------------------- #
# GET /api/settings/schema
# --------------------------------------------------------------------------- #


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "providers"))
    S.invalidate()
    providers.rebuild_registry()
    from backend.web.server import app

    with TestClient(app) as c:
        yield c
    S.invalidate()
    providers.rebuild_registry()


def test_route_lists_every_setting_with_a_section(client):
    r = client.get("/api/settings/schema")
    assert r.status_code == 200
    body = r.json()
    sections = {s["id"] for s in body["sections"]}
    assert len(body["settings"]) == len(R.registry())
    assert all(row["section"] in sections for row in body["settings"])


def test_saving_a_setting_flips_changed(client):
    def changed(sid):
        rows = client.get("/api/settings/schema").json()["settings"]
        return next(r for r in rows if r["id"] == sid)["changed"]

    assert changed("cleanup.after_days") is False
    assert (
        client.post("/api/settings", json={"cleanup": {"after_days": 30}}).status_code
        == 200
    )
    assert changed("cleanup.after_days") is True
    # A synced pref saved through /api/prefs flips too.
    assert changed("prefs.reduce_motion") is False
    assert client.post("/api/prefs", json={"reduce_motion": True}).status_code == 200
    assert changed("prefs.reduce_motion") is True


def test_route_filters(client):
    client.post("/api/settings", json={"cleanup": {"after_days": 30}})
    body = client.get("/api/settings/schema?changed=1").json()
    assert [r["id"] for r in body["settings"]] == ["cleanup.after_days"]
    assert body["changed"] == 1
    assert client.get("/api/settings/schema?section=nope").status_code == 404


def test_route_refuses_an_unreadable_store(client, tmp_path):
    (tmp_path / "settings.json").write_text("{not json", encoding="utf-8")
    S.invalidate()
    assert client.get("/api/settings/schema").status_code == 409


def test_saved_accounts_and_ticket_sources_are_written_with_their_secrets_masked(home):
    """The lists hold records, not plain dicts: the schema used to fail (500)
    on any computer with a saved account. Their own secrets are masked."""
    S.set_auth_profiles(
        [
            {
                "id": "work",
                "label": "Work",
                "kind": "api_key",
                "provider": "claude",
                "api_key": "sk-secret-key-value",
                "env": {"EXTRA_TOKEN": "env-secret-value"},
            }
        ]
    )
    S.set_ticketing_sources(
        [{"id": "sc", "provider": "shortcut", "api_token": "sc-secret-token"}]
    )
    p = R.schema_payload()
    text = json.dumps(p)  # writes: nothing in it is a record any more
    for secret in ("sk-secret-key-value", "env-secret-value", "sc-secret-token"):
        assert secret not in text
    profile = _row(p, "auth_profiles.profiles")["value"][0]
    assert profile["id"] == "work"
    assert profile["api_key"] == "\u2022\u2022\u2022set"
    assert profile["env"] == {"EXTRA_TOKEN": "\u2022\u2022\u2022set"}
    source = _row(p, "ticketing.sources")["value"][0]
    assert source["provider"] == "shortcut"
    assert source["api_token"] == "\u2022\u2022\u2022set"
    assert _row(p, "auth_profiles.profiles")["changed"] is True


def test_routes_and_checks_has_no_two_rows_of_one_name():
    """Judge 6 newcomer 4: "Check work after it ships" was two rows of
    Settings › Routes & checks, a list of repos and an on/off switch. Each
    has its own plain name now; search still finds both by the old words."""
    from collections import Counter

    from backend.config import settings_schema as ss

    labels = Counter(d.label for d in ss.registry() if d.section == "routes")
    assert [k for k, n in labels.items() if n > 1] == []
    repos = ss.get_def("repository.verify_repos")
    switch = ss.get_def("repository.verify_enabled")
    assert repos.label == "Repos checked after they ship"
    assert switch.label == "Run checks after shipping"
    for d in (repos, switch):
        assert "check work after it ships" in d.aliases
