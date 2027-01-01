"""How the first prompt reaches a CLI, made reliable.

opencode and cline now take it as an argument; aider, which has no
interactive prompt flag, has it typed in only once its input line shows.

``[launch] ready_pattern``: the keystroke seeder (a CLI with no
``prompt_arg``) waits for the CLI's input box instead of the first quiet
second, and still types the prompt when the box never shows.

The seeder is RUN here, in bash, against a fake ``tmux`` that plays back a
list of screens, one per ``capture-pane`` — the same function text the
provisioned launcher embeds. ``sleep`` is a no-op so a 60-tick wait takes
milliseconds.

Why it exists (captured 2026-12-09, aider 0.86.2 against a mock model, 3 of 3
runs): aider sat still while loading, the quiet-pane wait typed the ticket
into the raw terminal, and each of its lines went to the model as a separate
turn. With ``ready_pattern`` the ticket went in as one message (3 of 3).
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from backend import providers
from backend.providers import launch_script
from backend.providers.config import (
    _config_from_toml,
    validate_ready_pattern,
)
from backend.providers.generic import GenericProvider

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

AIDER_READY = providers.get("aider").launcher_spec().ready_pattern

_FAKE_TMUX = r"""#!/bin/bash
# capture-pane prints the next screen (the last one repeats); every call is logged.
echo "$*" >> "$LOG"
case "$1" in
  capture-pane)
    n=$(cat "$DIR/n" 2>/dev/null || echo 0)
    last=$(ls "$DIR"/screen.* | wc -l)
    i=$(( n < last ? n : last - 1 ))
    cat "$DIR/screen.$i"
    echo $((n+1)) > "$DIR/n"
    ;;
esac
exit 0
"""


def _run_seeder(tmp_path, screens, ready_pattern=""):
    """Run the generated seeder over ``screens``; return (pasted?, how many
    captures happened before the paste)."""
    d = tmp_path / "pane"
    d.mkdir()
    for i, s in enumerate(screens):
        (d / f"screen.{i}").write_text(s, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    tmux = bindir / "tmux"
    tmux.write_text(_FAKE_TMUX, encoding="utf-8")
    tmux.chmod(0o755)
    (tmp_path / "prompt.md").write_text("line one\nline two", encoding="utf-8")
    fn = launch_script.seed_by_keys_function(
        str(tmp_path / "prompt.md"), ready_pattern=ready_pattern
    )
    script = "sleep() { :; }\n" + fn + "mf_seed_prompt\n"
    log = tmp_path / "tmux.log"
    subprocess.run(
        ["bash", "-c", script],
        env={
            "PATH": f"{bindir}:/usr/bin:/bin",
            "TMUX_PANE": "%1",
            "LOG": str(log),
            "DIR": str(d),
        },
        check=True,
        timeout=30,
    )
    calls = log.read_text(encoding="utf-8").splitlines()
    pasted = [i for i, c in enumerate(calls) if c.startswith("paste-buffer")]
    if not pasted:
        return False, None
    before = sum(1 for c in calls[: pasted[0]] if c.startswith("capture-pane"))
    return True, before


_LOADING = (
    "Aider v0.86.2\nModel: openai/mock with whole edit format\nRepo-map: disabled\n"
)
_READY = _LOADING + "─" * 40 + "\n>\n"


def test_quiet_wait_types_into_a_loading_cli(tmp_path):
    """Today's default: two equal captures read as ready — while it loads."""
    pasted, captures = _run_seeder(tmp_path, [_LOADING, _LOADING, _LOADING, _READY])
    assert pasted and captures == 2


def test_ready_pattern_waits_for_the_input_box(tmp_path):
    screens = [_LOADING] * 5 + [_READY]
    pasted, captures = _run_seeder(tmp_path, screens, AIDER_READY)
    assert pasted and captures == 6


def test_ready_pattern_still_types_when_the_box_never_shows(tmp_path):
    """A redrawn input box (new CLI version) costs a wait, never the prompt."""
    pasted, captures = _run_seeder(tmp_path, [_LOADING], "^NEVER$")
    assert pasted
    assert captures == launch_script._SEED_READY_QUIET_TICKS + 1


def test_ready_pattern_types_through_a_banner_that_never_goes_quiet(tmp_path):
    """An animated banner never settles; the marker is what says ready."""
    screens = [f"spinner {i}\n" for i in range(8)] + ["spinner 9\n> \n"]
    assert _run_seeder(tmp_path, screens, AIDER_READY) == (True, 9)
    # Without the marker it is typed only at the 60 s cap.
    tmp2 = tmp_path / "plain"
    tmp2.mkdir()
    spin = [f"spinner {i}\n" for i in range(70)]
    assert _run_seeder(tmp2, spin) == (True, launch_script._SEED_WAIT_TICKS)


def test_aider_pattern_matches_its_input_line_only(tmp_path):
    """grep -E itself on aider's lines: ">" and "<mode>> " are the input box;
    a quoted line or its yes/no question are not."""

    def hit(line: str) -> bool:
        return (
            subprocess.run(
                ["grep", "-Eq", "-e", AIDER_READY], input=line, text=True
            ).returncode
            == 0
        )

    for line in (">", "> ", "ask> ", "architect> ", "multi> "):
        assert hit(line), line
    for line in (
        "> third line of a quoted message",
        "Create new file? (Y)es/(N)o [Yes]:",
        "Aider v0.86.2",
        "",
    ):
        assert not hit(line), line


def test_absent_leaves_the_seeder_unchanged():
    path = "p.md"
    assert launch_script.seed_by_keys_function(path) == (
        launch_script.seed_by_keys_function(path, ready_pattern="")
    )
    assert "grep" not in launch_script.seed_by_keys_function(path)
    cfg = _config_from_toml({"provider": {"name": "mycli"}})
    assert cfg.ready_pattern == ""
    assert GenericProvider(cfg).launcher_spec().ready_pattern == ""


def test_toml_reaches_the_launcher_spec_and_the_standalone_launcher(tmp_path):
    raw = {"provider": {"name": "mycli"}, "launch": {"ready_pattern": "^❯ $"}}
    p = GenericProvider(_config_from_toml(raw))
    spec = p.launcher_spec()
    assert spec.ready_pattern == "^❯ $"
    preamble, cmd = launch_script.launch_command(
        "mycli", spec=spec, prompt_path=str(tmp_path / "p.md")
    )
    assert 'grep -Eq -e "^❯ \\$"' in preamble and cmd.startswith("mf_seed_prompt &")


def test_shell_specials_are_escaped(tmp_path):
    """$ ` \\ " reach grep literally — no expansion inside the double quotes."""
    pat = r'^\$x`y"z\\$'
    fn = launch_script.seed_by_keys_function("p.md", ready_pattern=pat)
    line = next(ln for ln in fn.splitlines() if "grep -Eq" in ln)
    got = subprocess.run(
        [
            "bash",
            "-c",
            'f() { printf "%s" "$2"; }; '
            + line.replace('printf "%s\\n" "$cur" | grep -Eq', "f").split(" && ")[0],
        ],
        capture_output=True,
        text=True,
    ).stdout
    assert got == pat


@pytest.mark.parametrize(
    "bad",
    ["it's", "ready!", "a\nb", "x" * 201, "(unclosed", 5],
)
def test_validation_refuses(bad):
    with pytest.raises(ValueError):
        validate_ready_pattern(bad)


def test_validation_accepts():
    assert validate_ready_pattern(None) == ""
    assert validate_ready_pattern("") == ""
    assert validate_ready_pattern("^[[:alnum:]_-]*> ?$") == "^[[:alnum:]_-]*> ?$"


def test_provisioned_launcher_carries_it(tmp_path):
    from backend.session import provisioned

    path = provisioned.write_launcher(str(tmp_path), "do it", program="aider")
    text = open(path, encoding="utf-8").read()
    assert "grep -Eq -e" in text and "mf_seed_prompt &" in text
    for shell in ("bash", "zsh"):
        if shutil.which(shell):
            r = subprocess.run([shell, "-n", path], capture_output=True, text=True)
            assert r.returncode == 0, r.stderr


# --------------------------------------------------------------------------- #
# opencode and cline: the first prompt as an argument (verified live,
# 2026-12-09, opencode 1.17.15 and cline 3.0.76 against a mock model: one
# message, multi-line intact, the TUI stays open)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def _seed_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    for var in ("MINDFLOCK_PROVIDER_BIN_OPENCODE", "MINDFLOCK_PROVIDER_BIN_CLINE"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path / "seed"


def _first_launch(program: str) -> str:
    from backend.providers import LaunchContext

    p = providers.resolve(program)
    return p.build_launch_command(
        LaunchContext(program=program, prompt="- [ ] a ticket", session_name="s1")
    )


def test_opencode_prompt_is_one_option_token(_seed_dir):
    """`--prompt <text>`: its parser read a ticket starting "- [ ]" as an
    option and exited with its usage text; `--prompt=<text>` cannot be."""
    got = _first_launch("opencode")
    assert got.startswith("OPENCODE_DISABLE_AUTOUPDATE=true opencode --prompt=")
    assert '--prompt="$(cat ' in got


def test_opencode_never_shows_its_update_dialog():
    """The dialog took the typed Enter as "update now"; the env rides every
    launch — fresh, resume and the provisioned launcher."""
    spec = providers.get("opencode").launcher_spec()
    assert ("OPENCODE_DISABLE_AUTOUPDATE", "true") in tuple(spec.env)
    assert spec.prompt_arg == "--prompt={prompt}" and not spec.ready_pattern


def test_cline_prompt_follows_a_dashdash(_seed_dir):
    got = _first_launch("cline")
    # A session that asks turns cline's default tool auto-approve off.
    assert got.startswith('cline -i --auto-approve false -- "$(cat ')
    assert providers.get("cline").launcher_spec().prompt_arg == "-- {prompt}"


def test_provisioned_launchers_pass_the_prompt_as_an_argument(tmp_path):
    from backend.session import provisioned

    for program, seed in (
        ("opencode", '--prompt="$(cat .mindflock_prompt.md)"'),
        ("cline", '-- "$(cat .mindflock_prompt.md)"'),
    ):
        d = tmp_path / program
        d.mkdir()
        text = open(
            provisioned.write_launcher(str(d), "- [ ] x", program=program),
            encoding="utf-8",
        ).read()
        assert seed in text, program
        assert "mf_seed_prompt" not in text, program
