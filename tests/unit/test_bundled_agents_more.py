"""Launch lines of the agent CLIs bundled as data in 2026-12 (gemini, cursor,
kiro, …): one first-launch line, one resume line, and the provisioned
launcher's vocabulary per provider. The flags come from each CLI's own
``--help`` or official docs (see the "verified how" table in
docs/providers.md); these tests pin what MindFlock sends, so a flag change is
a deliberate edit here.
"""

from __future__ import annotations

import re

import pytest

from backend import providers
from backend.providers import LaunchContext, launch_script

KILL = "if [ $? -eq 137 ]; then (exit 137); else %s; fi"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "threads"))
    for name in NEW:
        monkeypatch.delenv(
            "MINDFLOCK_PROVIDER_BIN_" + name.upper().replace("-", "_"), raising=False
        )
    monkeypatch.setattr(
        "backend.providers.config.settings_binary_path", lambda name: ""
    )


def _seeded(p, program, **kw):
    """First launch with a seed prompt; the seed file path is normalised."""
    cmd = p.build_launch_command(
        LaunchContext(program=program, prompt="fix it", session_name="s", **kw)
    )
    cmd = cmd.replace(cmd[cmd.index('"$(cat ') : cmd.index('.md)"') + 5], "<P>")
    # A CLI MindFlock names at launch: the marker write and the fresh UUID.
    cmd = re.sub(r"^\{ mkdir -p .*? 2>/dev/null; ", "<REC>; ", cmd)
    return re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "<ID>", cmd)


#: name -> (program alias, first launch with prompt + skip-perms, resume line)
NEW = {
    "gemini": (
        "gemini",
        "<REC>; gemini --skip-trust --approval-mode yolo --session-id <ID>"
        " --prompt-interactive <P>",
        "gemini --skip-trust --resume latest || " + KILL % "gemini --skip-trust",
    ),
    "cursor": (
        "cursor-agent",
        "cursor-agent --force <P>",
        "cursor-agent resume || " + KILL % "cursor-agent",
    ),
    "kiro": (
        "kiro-cli",
        "kiro-cli chat --tui --trust-all-tools",
        "kiro-cli chat --tui --resume || " + KILL % "kiro-cli chat --tui",
    ),
    "grok": (
        "grok",
        "<REC>; GROK_DISABLE_AUTOUPDATER=1 grok --always-approve --session-id <ID>"
        " -- <P>",
        "GROK_DISABLE_AUTOUPDATER=1 grok --continue || "
        + KILL % "GROK_DISABLE_AUTOUPDATER=1 grok",
    ),
    "devin": (
        "devin",
        "devin --permission-mode bypass --respect-workspace-trust false -- <P>",
        "devin --continue || " + KILL % "devin",
    ),
    "droid": (
        "droid",
        "FACTORY_DROID_AUTO_UPDATE_ENABLED=false droid --auto high <P>",
        "FACTORY_DROID_AUTO_UPDATE_ENABLED=false droid --resume || "
        + KILL % "FACTORY_DROID_AUTO_UPDATE_ENABLED=false droid",
    ),
    "qoder": (
        "qodercli",
        "<REC>; qoder --dangerously-skip-permissions --session-id <ID>"
        " --prompt-interactive <P>",
        "qoder --continue || " + KILL % "qoder",
    ),
    "codebuddy": (
        "codebuddy",
        "<REC>; codebuddy --dangerously-skip-permissions --session-id <ID> <P>",
        "codebuddy --continue || " + KILL % "codebuddy",
    ),
    "qwen": (
        "qwen",
        "<REC>; qwen --approval-mode yolo --session-id <ID> --prompt-interactive <P>",
        "qwen --continue || " + KILL % "qwen",
    ),
    "kimi": (
        "kimi",
        "KIMI_CODE_NO_AUTO_UPDATE=1 kimi --auto",
        "KIMI_CODE_NO_AUTO_UPDATE=1 kimi --continue || "
        + KILL % "KIMI_CODE_NO_AUTO_UPDATE=1 kimi",
    ),
    "minimax-code": (
        "mcode",
        "mcode -- <P>",
        "mcode --continue || " + KILL % "mcode",
    ),
}


@pytest.mark.parametrize("name", sorted(NEW))
def test_first_launch_line(name):
    program, fresh, _ = NEW[name]
    p = providers.resolve(program)
    assert p.name == name
    if "<P>" in fresh:
        assert _seeded(p, program, skip_permissions=True) == fresh
    else:
        # No prompt argument: the provisioned launcher types it in instead.
        assert p.launcher_spec().prompt_arg == ""
        assert (
            p.build_launch_command(
                LaunchContext(program=program, skip_permissions=True)
            )
            == fresh
        )


@pytest.mark.parametrize("name", sorted(NEW))
def test_resume_line(name):
    program, _, resume = NEW[name]
    p = providers.resolve(program)
    assert p.build_launch_command(LaunchContext(program=program, resume=True)) == resume


@pytest.mark.parametrize("name", sorted(NEW))
def test_provisioned_launcher_speaks_its_flags(name, tmp_path):
    from backend.session import provisioned

    program = NEW[name][0]
    path = provisioned.write_launcher(
        tmp_path,
        "do the ticket",
        program=program,
        skip_permissions=True,
        cache_env={},
    )
    script = open(path, encoding="utf-8").read()
    spec = providers.resolve(program).launcher_spec()
    assert spec.command in script
    assert spec.skip_perms_flag in script
    for k, v in spec.env:
        assert "%s=%s" % (k, v) in script
    if spec.skip_perms_flag != "--dangerously-skip-permissions":
        assert "--dangerously-skip-permissions" not in script  # not Claude's
    if spec.prompt_arg:
        assert spec.prompt_arg.format(prompt='"$(cat .mindflock_prompt.md)"') in script
    else:
        assert launch_script.SEED_FN in script


@pytest.mark.parametrize("name", sorted(NEW))
def test_connect_hints(name):
    p = providers.get(name)
    assert p.install_hint()
    assert p.login_command()
    assert p.trust_prompt() is None  # no captured trust gate (see docs)


@pytest.mark.parametrize(
    "name,flag",
    [
        ("gemini", "--model"),
        ("cursor", "--model"),
        ("kiro", "--model"),
        ("grok", "--model"),
        ("devin", "--model"),
        ("droid", "--model"),
        ("qoder", "-m"),
        ("codebuddy", "--model"),
        ("qwen", "--model"),
    ],
)
def test_model_flags(name, flag):
    assert providers.get(name).session_model_args("some-model") == (flag, "some-model")


@pytest.mark.parametrize("name", ["kimi", "minimax-code"])
def test_no_model_flag_where_none_is_documented(name):
    assert providers.get(name).session_model_args("some-model") == ()


def test_grok_effort_ladder():
    spec = providers.get("grok").effort_spec()
    assert tuple(spec.args) == ("--effort", "{level}")
    assert tuple(spec.levels) == ("low", "medium", "high", "xhigh", "max")


def test_new_providers_come_after_the_original_eight():
    # installed_fallback walks registration order: a machine with claude
    # missing still prefers the original agents over the new ones.
    order = [p.name for p in providers.all_providers()]
    assert order[:9] == [
        "claude",
        "codex",
        "antigravity",
        "aider",
        "opencode",
        "cline",
        "goose",
        "copilot",
        "gemini",
    ]
    assert order[-1] == "generic"
    assert set(NEW) <= set(order)


def test_cursor_never_claims_the_editor():
    assert providers.resolve("cursor-agent").name == "cursor"
    assert (
        providers.normalize_program("/usr/local/bin/cursor") == "/usr/local/bin/cursor"
    )


def test_gemini_oneshot_is_read_only():
    argv = providers.get("gemini").oneshot_argv("why?")
    assert argv == ["gemini", "--skip-trust", "--approval-mode", "plan", "-p", "why?"]
