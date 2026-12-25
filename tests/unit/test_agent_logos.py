"""Agent logos (SPEC §4.6, tickets T-004 and T-013): the optional ``[provider] label`` and
``logo`` keys, their validation, the bundled agents' values against the files
in ``frontend/public/agents/``, and ``GET /api/providers`` serving them."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import providers
from backend.providers import config as pconfig
from backend.providers.config import (
    BUILTIN_CONFIGS,
    LABEL_MAX,
    ProviderConfig,
    _config_from_toml,
    load_user_configs,
    provider_identity,
    validate_label,
    validate_logo,
)

AGENTS_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public" / "agents"


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "providers"))
    providers.rebuild_registry()
    yield
    # Drop this test's providers dir first: a rebuild while it still holds
    # mycli.toml would leave a "mycli" provider for the next test.
    monkeypatch.undo()
    providers.rebuild_registry()


def _logo_files() -> set:
    return {p.name for p in AGENTS_DIR.iterdir() if p.suffix in (".svg", ".png")}


def _toml(tmp_path: Path, body: str) -> None:
    d = tmp_path / "providers"
    d.mkdir(exist_ok=True)
    (d / "mycli.toml").write_text(body, encoding="utf-8")


class TestBundledAgents:
    def test_every_built_in_has_a_label(self):
        for cfg in BUILTIN_CONFIGS:
            assert cfg.label, cfg.name
        assert provider_identity(providers.get("claude")) == {
            "label": "Claude Code",
            "logo": "claude.svg",
        }

    def test_every_logo_key_names_a_file_and_every_file_is_used(self):
        named = {c.logo for c in BUILTIN_CONFIGS if c.logo} | {"claude.svg"}
        assert named == _logo_files()
        assert len(named) == 40

    def test_a_logo_file_is_named_by_its_provider_id(self):
        for p in providers.all_providers():
            logo = provider_identity(p)["logo"]
            if logo:
                assert logo.rsplit(".", 1)[0] == p.name

    def test_the_rest_of_the_catalogue_has_no_logo(self):
        no_logo = [c.name for c in BUILTIN_CONFIGS if not c.logo]
        # T-013 found no logo file of the vendor's own for these four.
        assert sorted(no_logo) == ["mimo-code", "minimax-code", "muse", "rovo"]
        assert len(no_logo) == len(BUILTIN_CONFIGS) - 39

    def test_the_provenance_file_has_a_row_per_logo(self):
        text = (AGENTS_DIR / "PROVENANCE.md").read_text(encoding="utf-8")
        for f in _logo_files():
            assert "| %s |" % f in text, f


class TestToml:
    def test_label_and_logo_are_read(self):
        cfg = _config_from_toml(
            {"provider": {"name": "mycli", "label": " My CLI ", "logo": "mycli.svg"}}
        )
        assert (cfg.label, cfg.logo) == ("My CLI", "mycli.svg")

    def test_both_are_optional(self):
        cfg = _config_from_toml({"provider": {"name": "mycli"}})
        assert (cfg.label, cfg.logo) == ("", "")
        assert provider_identity(type("P", (), {"cfg": cfg})()) == {
            "label": "",
            "logo": "",
        }

    @pytest.mark.parametrize(
        "logo",
        ["../x.svg", "a/b.svg", "x.gif", "/abs.png", ".hidden.svg", "x.svg\n", 3],
    )
    def test_a_logo_that_is_not_a_bare_svg_or_png_is_refused(self, logo):
        if isinstance(logo, str) and logo.strip() != logo:
            # Surrounding whitespace is trimmed, not an error.
            assert validate_logo(logo) == logo.strip()
            return
        with pytest.raises(ValueError):
            validate_logo(logo)

    @pytest.mark.parametrize("label", ["two\nlines", "x" * (LABEL_MAX + 1), 7])
    def test_a_bad_label_is_refused(self, label):
        with pytest.raises(ValueError):
            validate_label(label)

    def test_a_bad_key_lists_the_file_as_an_error_not_a_crash(self, tmp_path):
        _toml(tmp_path, '[provider]\nname = "mycli"\nlogo = "../../etc/x.svg"\n')
        assert load_user_configs() == []
        assert any("logo" in e["error"] for e in pconfig.load_errors())

    def test_a_missing_file_is_kept_for_the_ui_to_draw_a_monogram(self, tmp_path):
        _toml(tmp_path, '[provider]\nname = "mycli"\nlogo = "not-shipped.png"\n')
        (cfg,) = load_user_configs()
        assert cfg.logo == "not-shipped.png"

    def test_keys_do_not_change_the_launch_command(self):
        plain = ProviderConfig(name="mycli", program_aliases=("mycli",))
        named = ProviderConfig(
            name="mycli", program_aliases=("mycli",), label="My", logo="mycli.svg"
        )
        from backend.providers.generic import GenericProvider
        from backend.providers.base import LaunchContext

        ctx = LaunchContext(program="mycli")
        a, b = GenericProvider(plain), GenericProvider(named)
        assert a.build_launch_command(ctx) == b.build_launch_command(ctx)
        assert a.launcher_spec() == b.launcher_spec()


class TestApi:
    def test_providers_carry_label_and_logo(self, tmp_path):
        from fastapi.testclient import TestClient

        from backend.web.server import app

        _toml(tmp_path, '[provider]\nname = "mycli"\n')
        providers.rebuild_registry()
        rows = {
            r["name"]: r
            for r in TestClient(app).get("/api/providers").json()["providers"]
        }
        assert (rows["claude"]["label"], rows["claude"]["logo"]) == (
            "Claude Code",
            "claude.svg",
        )
        assert (rows["codex"]["label"], rows["codex"]["logo"]) == (
            "Codex",
            "codex.svg",
        )
        assert (rows["devin"]["label"], rows["devin"]["logo"]) == ("Devin", "devin.png")
        assert (rows["rovo"]["label"], rows["rovo"]["logo"]) == ("Rovo Dev", "")
        assert (rows["mycli"]["label"], rows["mycli"]["logo"]) == ("", "")
