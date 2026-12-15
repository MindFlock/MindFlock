"""A CLI's prompt box read as data (``ProviderConfig.input_prompt``,
``providers.dialogs.box_draft``): what decides whether a session can move
between devices by itself (core.placement_handoff) and shows "Writing…".

The screens under ``tests/unit/data/input_box`` are captured from the real
CLIs (aider 0.86, goose 1.41) in a scratch tmux, ``capture-pane -e``: an
empty box, and "fix the parser" typed and not sent."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import providers
from backend.providers import dialogs

DATA = Path(__file__).parent / "data" / "input_box"


def screen(name: str) -> str:
    return (DATA / (name + ".ansi")).read_text()


@pytest.mark.parametrize("cli", ["aider", "goose"])
def test_the_real_box_empty_and_typed(cli):
    p = providers.resolve(cli)
    assert p.reads_input_box()
    assert p.input_draft(screen(cli + "_empty")) is False
    assert p.input_draft(screen(cli + "_typed")) is True


def test_a_dim_placeholder_is_not_a_draft():
    """goose's empty box shows "Enter to send · Ctrl+J newline", dim."""
    raw = screen("goose_empty")
    assert "Enter to send" in dialogs.strip_ansi(raw)
    assert providers.resolve("goose").input_draft(raw) is False


def test_dim_text_under_the_prompt_line_is_not_a_draft():
    """A dim hint on the lines under an empty prompt is the CLI's, not typed."""
    rule = "─" * 30
    dim = "\x1b[2mshift+enter for a newline\x1b[0m"
    assert dialogs.box_draft("\n".join([rule, "> ", dim, ""]), r"> ") is False
    assert (
        dialogs.box_draft("\n".join([rule, "> ", "typed on line 2", ""]), r"> ") is True
    )


def test_an_older_prompt_in_the_scrollback_never_counts():
    """Only the line under the LAST rule is the box: a sent prompt above an
    older rule is history."""
    rule = "─" * 30
    s = "\n".join([rule, "> fix the parser", "the model's reply", rule, "> ", ""])
    assert dialogs.box_draft(s, r"[\w-]*> ") is False
    assert dialogs.box_draft(s.replace("> \n", "> also lint\n"), r"[\w-]*> ") is True


def test_no_box_on_screen_is_unknown():
    assert dialogs.box_draft("just output\n> not after a rule\n", r"> ") is None
    rule = "─" * 30
    assert dialogs.box_draft(rule + "\nno prompt here\n", r"> ") is None


def test_a_cli_without_input_prompt_cant_be_read():
    for cli in ("codex", "opencode", "cline"):
        p = providers.resolve(cli)
        assert not p.reads_input_box()
        assert p.input_draft(screen("aider_typed")) is None
    assert providers.resolve("claude").reads_input_box()


def test_a_toml_provider_sets_its_box(tmp_path):
    """``[classify] input_prompt`` in a provider TOML; a bad regex leaves the
    box unread instead of breaking the provider."""
    from backend.providers.config import _config_from_toml
    from backend.providers.generic import GenericProvider

    base = {"provider": {"name": "mycli", "command": "mycli"}}
    cfg = _config_from_toml(dict(base, classify={"input_prompt": "> "}))
    p = GenericProvider(cfg)
    assert p.reads_input_box()
    assert p.input_draft(screen("goose_typed")) is True
    bad = _config_from_toml(dict(base, classify={"input_prompt": "["}))
    assert not GenericProvider(bad).reads_input_box()
