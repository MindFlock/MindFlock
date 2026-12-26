"""Contract tests for the Settings addon (/api/settings + /api/providers*)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import providers
from backend.config import settings as S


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


class TestSettingsEndpoint:
    def test_addon_in_manifest(self, client):
        ids = [a["id"] for a in client.get("/api/addons").json()["addons"]]
        assert "settings" in ids

    def test_get_empty(self, client):
        s = client.get("/api/settings").json()["settings"]
        # secret groups always present (masked), others absent when empty
        assert s["github"]["token"] == ""

    def test_post_and_readback(self, client):
        client.post(
            "/api/settings",
            json={
                "repository": {"url": "git@x:me/r.git"},
                "github": {"base_branch": "main"},
            },
        )
        s = client.get("/api/settings").json()["settings"]
        assert s["repository"]["url"] == "git@x:me/r.git"
        assert s["github"]["base_branch"] == "main"

    def test_secret_masked_on_read(self, client):
        client.post("/api/settings", json={"github": {"token": "gh_secret"}})
        s = client.get("/api/settings").json()["settings"]
        assert s["github"]["token"] == "•••set"  # never the raw value
        assert "gh_secret" not in str(s)

    def test_empty_secret_keeps_existing(self, client):
        client.post("/api/settings", json={"github": {"token": "gh_secret"}})
        # A form re-save sends the mask/"" back — must not wipe the token.
        client.post("/api/settings", json={"github": {"token": ""}})
        assert S.load_settings().github.token == "gh_secret"
        client.post("/api/settings", json={"github": {"token": "•••set"}})
        assert S.load_settings().github.token == "gh_secret"

    def test_partial_update_isolation(self, client):
        client.post("/api/settings", json={"repository": {"url": "u"}})
        client.post("/api/settings", json={"github": {"repos": ["o/r"]}})
        s = client.get("/api/settings").json()["settings"]
        assert s["repository"]["url"] == "u"  # untouched by the github POST
        assert s["github"]["repos"] == ["o/r"]

    def test_uninstalled_default_provider_rejected(self, client, monkeypatch):
        # The default agent provider must be an installed CLI; setting a missing
        # one is a clean 4xx error, not a 500, and never mutates the store.
        import backend.web.addons.settings as settings_addon

        monkeypatch.setattr(settings_addon, "_provider_installed", lambda name: False)
        r = client.post(
            "/api/settings", json={"coding_cli": {"default_provider": "codex"}}
        )
        assert r.status_code == 400
        assert "codex" in r.json()["error"]
        assert S.load_settings().coding_cli.default_provider == ""  # settings unchanged

    def test_installed_default_provider_accepted(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        monkeypatch.setattr(settings_addon, "_provider_installed", lambda name: True)
        r = client.post(
            "/api/settings", json={"coding_cli": {"default_provider": "codex"}}
        )
        assert r.status_code == 200
        assert S.load_settings().coding_cli.default_provider == "codex"


class TestProviderCrudApi:
    def test_list_excludes_generic(self, client):
        names = [
            p["name"] for p in client.get("/api/providers/manage").json()["providers"]
        ]
        assert "claude" in names and "aider" in names
        assert "generic" not in names

    def test_builtins_marked_readonly(self, client):
        provs = {
            p["name"]: p
            for p in client.get("/api/providers/manage").json()["providers"]
        }
        assert provs["claude"]["editable"] is False
        assert provs["aider"]["source"] == "builtin"

    def test_create_then_appears(self, client):
        r = client.post(
            "/api/providers",
            json={"name": "mycli", "program": "mycli", "binary_path": "/opt/mycli"},
        )
        assert r.status_code == 200
        names = [
            p["name"] for p in client.get("/api/providers/manage").json()["providers"]
        ]
        assert "mycli" in names

    def test_create_with_saved_launch_args(self, client):
        r = client.post(
            "/api/providers",
            json={
                "name": "autocli",
                "program": "autocli",
                "launch_args": ["--dangerously-skip-permissions"],
            },
        )
        assert r.status_code == 200
        assert r.json()["provider"]["launch_args"] == ["--dangerously-skip-permissions"]
        p = providers.get("autocli")
        assert p.build_launch_command(providers.LaunchContext(program="autocli")) == (
            "autocli --dangerously-skip-permissions"
        )

    def test_create_rejects_invalid_launch_args(self, client):
        r = client.post(
            "/api/providers",
            json={
                "name": "badargs",
                "program": "badargs",
                "launch_args": "--not-a-list",
            },
        )
        assert r.status_code == 400
        assert "launch args" in r.json()["error"]

    def test_provider_toml_escapes_embedded_quotes(self, client):
        # Regression: hand-rolled `"%s"` interpolation produced invalid TOML when
        # a value contained a double-quote (TOML-injection/escaping bug). The
        # rendered doc must parse and preserve the quote-bearing values verbatim.
        try:
            import tomllib
        except ModuleNotFoundError:  # pragma: no cover — py<3.11
            import tomli as tomllib
        from backend.web.addons.settings import _provider_toml

        body = {
            "name": "quotecli",
            "program": 'my "quoted" cli',
            "skip_perms_flag": '--say="hi"',
            "launch_args": ['--label="a b"'],
            "trust_patterns": ['do you "trust"?'],
            "idle_pattern": 'press "enter"',
        }
        doc = _provider_toml(body)
        parsed = tomllib.loads(doc)  # must not raise on the embedded quotes
        assert parsed["provider"]["program"] == 'my "quoted" cli'
        assert parsed["launch"]["skip_perms_flag"] == '--say="hi"'
        assert parsed["launch"]["args"] == ['--label="a b"']
        assert parsed["classify"]["trust_patterns"] == ['do you "trust"?']
        assert parsed["classify"]["idle_pattern"] == 'press "enter"'

    def test_provider_toml_omits_args_when_empty(self, client):
        from backend.web.addons.settings import _provider_toml

        doc = _provider_toml({"name": "noargs", "program": "noargs"})
        assert "args = [" not in doc

    def test_create_rejects_builtin_name(self, client):
        assert client.post("/api/providers", json={"name": "claude"}).status_code == 400

    def test_create_rejects_bad_name(self, client):
        assert (
            client.post("/api/providers", json={"name": "Bad Name!"}).status_code == 400
        )

    def test_create_duplicate_conflict(self, client):
        client.post("/api/providers", json={"name": "dup", "program": "dup"})
        assert client.post("/api/providers", json={"name": "dup"}).status_code == 409

    def test_update_user_provider(self, client):
        client.post("/api/providers", json={"name": "edit", "program": "edit"})
        r = client.put("/api/providers/edit", json={"binary_path": "/new/edit"})
        assert r.status_code == 200
        assert r.json()["provider"]["binary_path"] == "/new/edit"

    def test_update_rejects_builtin(self, client):
        assert (
            client.put("/api/providers/claude", json={"binary_path": "/x"}).status_code
            == 400
        )

    def test_delete_user_provider(self, client):
        client.post("/api/providers", json={"name": "gone", "program": "gone"})
        assert client.delete("/api/providers/gone").json()["deleted"] is True
        names = [
            p["name"] for p in client.get("/api/providers/manage").json()["providers"]
        ]
        assert "gone" not in names

    def test_delete_rejects_builtin(self, client):
        assert client.delete("/api/providers/codex").status_code == 400

    def test_user_toml_over_a_bundled_name_stays_editable(self, client, tmp_path):
        """A custom ``gemini.toml`` written before MindFlock bundled gemini is
        still the user's file: listed as theirs, editable, and deletable —
        which brings the bundled config back."""
        d = tmp_path / "providers"
        d.mkdir(parents=True, exist_ok=True)
        (d / "gemini.toml").write_text(
            '[provider]\nname = "gemini"\nprogram = ["gemini"]\n'
            '[launch]\nskip_perms_flag = "--yolo"\n',
            encoding="utf-8",
        )
        providers.rebuild_registry()
        view = next(
            p
            for p in client.get("/api/providers/manage").json()["providers"]
            if p["name"] == "gemini"
        )
        assert view["source"] == "user" and view["editable"] is True
        assert view["overrides_builtin"] is True
        r = client.put("/api/providers/gemini", json={"binary_path": "/opt/gemini"})
        assert r.status_code == 200, r.text
        assert "--yolo" in (d / "gemini.toml").read_text(encoding="utf-8")
        assert client.delete("/api/providers/gemini").json()["deleted"] is True
        # The bundled config is back, and locked again.
        assert providers.get("gemini").cfg.skip_perms_flag == "--approval-mode yolo"
        assert client.delete("/api/providers/gemini").status_code == 400
        view = next(
            p
            for p in client.get("/api/providers/manage").json()["providers"]
            if p["name"] == "gemini"
        )
        assert view["source"] == "builtin" and view["overrides_builtin"] is False

    def test_update_round_trips_the_manage_view(self, client):
        """The Edit form reopens a provider from /manage and PUTs it back, so
        every field it shows has to survive the round trip — an edit that
        silently dropped saved args would relaunch the CLI the wrong way."""
        body = {
            "name": "rt",
            "program": "rt",
            "binary_path": "/opt/rt",
            "launch_args": ["--one", "--two"],
            "resume_flag": "--continue",
            "skip_perms_flag": "--yolo",
        }
        assert client.post("/api/providers", json=body).status_code == 200
        view = {
            p["name"]: p
            for p in client.get("/api/providers/manage").json()["providers"]
        }["rt"]
        again = client.put(
            "/api/providers/rt",
            json={
                "name": "rt",
                "program": " ".join(view["aliases"]),
                "binary_path": view["binary_path"],
                "launch_args": view["launch_args"] + ["--three"],
                "resume_flag": view["resume_flag"],
                "skip_perms_flag": view["skip_perms_flag"],
            },
        )
        assert again.status_code == 200
        got = again.json()["provider"]
        assert got["binary_path"] == "/opt/rt"
        assert got["resume_flag"] == "--continue"
        assert got["skip_perms_flag"] == "--yolo"
        assert got["launch_args"] == ["--one", "--two", "--three"]
        assert got["aliases"] == ["rt"]


class TestProviderLaunchWarning:
    """A saved provider whose executable can't be resolved is accepted but dead:
    the pane dies with "command not found" far from the form that caused it. The
    usual cause is a SHELL ALIAS, which the non-interactive launch shell cannot
    see (`claudekiro` -> `ccc`)."""

    def test_create_warns_when_the_program_is_not_on_path(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        monkeypatch.setattr(settings_addon, "_installed_path", lambda b: "")
        r = client.post(
            "/api/providers",
            json={"name": "aliascli", "program": "aliascli", "launch_args": ["--kiro"]},
        )
        assert r.status_code == 200  # saved — the warning is advice, not an error
        warning = r.json()["warning"]
        assert "aliascli" in warning
        assert "aliases" in warning and "binary-path" in warning

    def test_no_warning_once_a_real_binary_is_given(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        monkeypatch.setattr(
            settings_addon, "_installed_path", lambda b: b if b.startswith("/") else ""
        )
        r = client.post(
            "/api/providers",
            json={
                "name": "pathcli",
                "program": "pathcli",
                "binary_path": "/home/me/bin/ccc",
            },
        )
        assert r.json()["warning"] == ""

    def test_a_wrong_explicit_path_says_so_instead(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        monkeypatch.setattr(settings_addon, "_installed_path", lambda b: "")
        r = client.post(
            "/api/providers",
            json={"name": "badpath", "program": "badpath", "binary_path": "/nope/x"},
        )
        # An explicit path that doesn't resolve is a typo, not a missing alias.
        assert "binary path" in r.json()["warning"]
        assert "aliases" not in r.json()["warning"]

    def test_update_warns_too(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        client.post("/api/providers", json={"name": "upd", "program": "upd"})
        monkeypatch.setattr(settings_addon, "_installed_path", lambda b: "")
        r = client.put("/api/providers/upd", json={"program": "upd"})
        assert r.status_code == 200
        assert "upd" in r.json()["warning"]

    def test_status_row_explains_a_missing_custom_cli(self, client, monkeypatch):
        import backend.web.addons.settings as settings_addon

        client.post("/api/providers", json={"name": "ghostcli", "program": "ghostcli"})
        monkeypatch.setattr(settings_addon, "_installed_path", lambda b: "")
        rows = {
            p["name"]: p
            for p in client.get("/api/providers/status").json()["providers"]
        }
        assert rows["ghostcli"]["installed"] is False
        assert "aliases" in rows["ghostcli"]["launch_hint"]
        # Built-ins carry an install command instead — that's the useful answer
        # for them, and two competing hints on one row is noise.
        assert rows["claude"]["launch_hint"] == ""


def test_the_manage_view_carries_an_agents_doesnt_ask_flag():
    """Claude Code is written in Python (no TOML): the first run's "doesn't
    ask" switch still needs its flag; an agent without one sends none."""
    from backend import providers
    from backend.web.addons.settings import _provider_view

    claude = _provider_view(providers.get("claude"))
    assert claude["skip_perms_flag"] == "--dangerously-skip-permissions"
    assert "command" not in claude  # still not an editable config
    assert not _provider_view(providers.get("goose")).get("skip_perms_flag")
