"""Picking a model when starting a session: the providers API's ``models``.

The New dialog and the phone's review screen offer a Model choice (Fable,
Opus, Sonnet, Haiku for Claude) whose default, "Default", sends nothing. The
choices are the PROVIDER's (``BaseProvider.model_choices``), never a list of
Claude names in the web UI or server, and a CLI with nothing to pick gets no
picker. The pick reaches the CLI as ``profile_model`` through
``auth_profiles.launch_overlay`` even with no account.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import providers
from backend.providers import auth_profiles
from backend.providers.auth_profiles import AuthProfileConfig
from backend.web import server

client = TestClient(server.app)


@pytest.fixture
def no_default_account(monkeypatch):
    """A session with no account pick runs on the CLI's own login — whatever
    the machine running the tests has configured."""
    monkeypatch.setattr(auth_profiles, "default_profile_id", lambda: "")


def _row(body: dict, name: str) -> dict:
    return next(p for p in body["providers"] if p["name"] == name)


# --------------------------------------------------------------------------- #
# The provider decides
# --------------------------------------------------------------------------- #
def test_claude_offers_its_model_families_best_first():
    claude = providers.get("claude")
    assert tuple(claude.model_choices()) == ("fable", "opus", "sonnet", "haiku")
    assert tuple(claude.model_choices()) == tuple(claude.model_ladder())


def test_a_cli_without_a_ladder_offers_nothing():
    assert tuple(providers.get("codex").model_choices()) == ()


def test_a_ladder_with_no_model_route_offers_nothing(monkeypatch):
    """A generic TOML provider can declare ``usage_model_ladder`` for the
    downshift, but a bare model has no way to reach a CLI that has no route —
    a pick the launch would quietly drop is worse than no picker."""
    claude = providers.get("claude")
    monkeypatch.setattr(auth_profiles, "model_route", lambda program: False)
    assert tuple(claude.model_choices()) == ()


# --------------------------------------------------------------------------- #
# GET /api/providers (the phone) and /api/providers/manage (the New dialog)
# --------------------------------------------------------------------------- #
def test_providers_api_lists_models_per_provider(no_default_account):
    body = client.get("/api/providers").json()
    assert _row(body, "claude")["models"] == ["fable", "opus", "sonnet", "haiku"]
    assert _row(body, "codex")["models"] == []
    for row in body["providers"]:
        assert isinstance(row["models"], list)


def test_providers_api_names_the_default_agent(monkeypatch, no_default_account):
    """The phone sends no ``program``, so the session launches the device's
    default agent; ``default_name`` is that agent's provider NAME even when the
    default is spelled as an alias or a full command."""
    monkeypatch.setattr(
        server.ENGINE, "default_program", lambda: "/usr/local/bin/claude"
    )
    body = client.get("/api/providers").json()
    assert body["default"] == "/usr/local/bin/claude"
    assert body["default_name"] == "claude"


def test_manage_view_carries_models_too(no_default_account):
    body = client.get("/api/providers/manage").json()
    assert _row(body, "claude")["models"] == ["fable", "opus", "sonnet", "haiku"]
    assert _row(body, "codex")["models"] == []


def test_phone_gets_no_picker_under_a_key_default_account(monkeypatch):
    """A session with no account pick (the phone's) that runs as an OpenRouter
    / API-key account: that account names its own models, and ``opus`` sent
    through a gateway is not one of them."""
    prof = AuthProfileConfig(id="or", kind="openrouter", api_key="sk-or-x")
    monkeypatch.setattr(auth_profiles, "default_profile_id", lambda: "or")
    monkeypatch.setattr(
        auth_profiles, "get_profile", lambda pid: prof if pid == "or" else None
    )
    assert auth_profiles.default_account_names_model("claude") is True
    body = client.get("/api/providers").json()
    assert _row(body, "claude")["models"] == []


def test_a_login_account_default_keeps_the_picker(monkeypatch):
    prof = AuthProfileConfig(id="work", kind="account")
    monkeypatch.setattr(auth_profiles, "default_profile_id", lambda: "work")
    monkeypatch.setattr(
        auth_profiles, "get_profile", lambda pid: prof if pid == "work" else None
    )
    assert auth_profiles.default_account_names_model("claude") is False
    body = client.get("/api/providers").json()
    assert _row(body, "claude")["models"] == ["fable", "opus", "sonnet", "haiku"]


def test_no_default_account_keeps_the_picker(no_default_account):
    assert auth_profiles.default_account_names_model("claude") is False


# --------------------------------------------------------------------------- #
# The pick reaches the CLI; Default reaches nothing
# --------------------------------------------------------------------------- #
def test_a_picked_family_reaches_claude_without_an_account(no_default_account):
    env, args = auth_profiles.launch_overlay("claude", "", "opus")
    assert env == {"ANTHROPIC_MODEL": "opus"} and args == ()


def test_default_sends_nothing_to_the_cli(no_default_account):
    assert auth_profiles.launch_overlay("claude", "", "") == ({}, ())
