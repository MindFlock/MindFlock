"""Launch lines of the rest of Orca's agent catalog, bundled as data in
2026-12 (openclaude, pi, hermes, dsh, …): one first-launch line and one resume
line per provider, the provisioned launcher's vocabulary, the connect hints,
the two aliases (codebuff → freebuff, opencode2 → opencode), and the doctor and
provider listing with the full registry.

None of these CLIs is installed on the dev machine: every flag comes from the
vendor's docs or, where marked, from Orca's source only (see the catalog table
in docs/providers.md). These tests pin what MindFlock sends, so a flag change
is a deliberate edit here.
"""

from __future__ import annotations

import re

import pytest

from backend import doctor, providers
from backend.providers import LaunchContext, launch_script

KILL = "if [ $? -eq 137 ]; then (exit 137); else %s; fi"


def _resume(cmd: str, flag: str) -> str:
    return "%s %s || %s" % (cmd, flag, KILL % cmd)


#: name -> (program, first launch with prompt + skip-perms, resume line).
#: A first line without <P> is a CLI whose task is typed in after start.
LONG_TAIL = {
    "openclaude": (
        "openclaude",
        "<REC>; DISABLE_AUTOUPDATER=1 openclaude --dangerously-skip-permissions"
        " --session-id <ID> -- <P>",
        _resume("DISABLE_AUTOUPDATER=1 openclaude", "--continue"),
    ),
    "autohand": (
        "autohand",
        "AUTOHAND_SKIP_UPDATE_CHECK=1 autohand --unrestricted",
        _resume("AUTOHAND_SKIP_UPDATE_CHECK=1 autohand", "--continue"),
    ),
    "ante": ("ante", "ante --yolo", "ante"),
    "mimo-code": (
        "mimo",
        "MIMOCODE_DANGEROUSLY_SKIP_PERMISSIONS=1 mimo --prompt=<P>",
        _resume("mimo", "--continue"),
    ),
    "pi": (
        "pi",
        "<REC>; PI_SKIP_VERSION_CHECK=1 pi --session-id <ID> -- <P>",
        _resume("PI_SKIP_VERSION_CHECK=1 pi", "--continue"),
    ),
    "omp": (
        "omp",
        "<REC>; omp --yolo --session-id <ID> -- <P>",
        _resume("omp", "--continue"),
    ),
    "prime-agent": ("prime-agent", "prime-agent -- <P>", "prime-agent"),
    "qoder-cn": (
        "qoderclicn",
        "<REC>; qoderclicn --dangerously-skip-permissions --session-id <ID>"
        " --prompt-interactive <P>",
        _resume("qoderclicn", "-c"),
    ),
    "amp": ("amp", "AMP_SKIP_UPDATE_CHECK=1 amp", "AMP_SKIP_UPDATE_CHECK=1 amp"),
    "auggie": (
        "auggie",
        "AUGMENT_DISABLE_AUTO_UPDATE=1 auggie -- <P>",
        _resume("AUGMENT_DISABLE_AUTO_UPDATE=1 auggie", "--continue"),
    ),
    "kilo": ("kilo", "kilo --auto --prompt=<P>", _resume("kilo", "--continue")),
    "crush": ("crush", "crush --yolo", _resume("crush", "--continue")),
    "freebuff": ("freebuff", "freebuff", _resume("freebuff", "--continue")),
    "continue": ("cn", "cn --auto -- <P>", _resume("cn", "--resume")),
    "mistral-vibe": (
        "vibe",
        "vibe --auto-approve -- <P>",
        _resume("vibe", "--continue"),
    ),
    "rovo": (
        "acli",
        "acli rovodev run --yolo",
        _resume("acli rovodev run", "--restore"),
    ),
    # The task rides on `chat --query=` (chat-only); resumes stay `hermes --tui`.
    "hermes": (
        "hermes",
        "hermes chat --tui --yolo --query=<P>",
        _resume("hermes --tui", "--continue"),
    ),
    "openclaw": ("openclaw", "openclaw tui --message=<P>", "openclaw tui"),
    "muse": (
        "muse",
        "muse --trust-workspace --yolo",
        _resume("muse --trust-workspace", "--continue"),
    ),
    "dsh": (
        "dsh-tui",
        "DSH_PERMISSION_MODE=danger-full-access dsh-tui . -- <P>",
        _resume("dsh-tui .", "--continue"),
    ),
    "zcode": ("zcode", "zcode --mode yolo", _resume("zcode", "--continue")),
    # Its own daemon per session: the session's name fills the runtime dir,
    # by the shell when the launch context does not name the session.
    "jcode": (
        "jcode",
        "JCODE_RUNTIME_DIR=/tmp/mf-jcode-s jcode --no-update",
        'JCODE_RUNTIME_DIR="/tmp/mf-jcode-$(tmux display-message -p -t'
        ' "$TMUX_PANE" "#S" 2>/dev/null)" jcode --no-update',
    ),
    "reasonix": ("reasonix", "reasonix --yolo", _resume("reasonix", "--continue")),
    "command-code": (
        "command-code",
        "COMMANDCODE_SKIP_UPDATES=1 command-code --trust --yolo -- <P>",
        _resume("COMMANDCODE_SKIP_UPDATES=1 command-code --trust", "--continue"),
    ),
    "trae": ("traecli", "traecli --yolo -- <P>", _resume("traecli", "--resume")),
}

#: Every agent in Orca's catalog (src/shared/agent-launch/catalog/
#: tui-agent-config.ts, 47 entries) → the MindFlock provider that runs it, or
#: None for the one that is not an agent CLI (Orca's own claude wrapper).
ORCA_CATALOG = {
    "claude": "claude",
    "claude-agent-teams": None,
    "codebuddy": "codebuddy",
    "openclaude": "openclaude",
    "codex": "codex",
    "autohand": "autohand",
    "ante": "ante",
    "trae": "trae",
    "opencode": "opencode",
    "opencode2": "opencode",
    "mimo-code": "mimo-code",
    "minimax-code": "minimax-code",
    "pi": "pi",
    "omp": "omp",
    "prime-agent": "prime-agent",
    "qoder": "qoder",
    "qoder-cn": "qoder-cn",
    "gemini": "gemini",
    "antigravity": "antigravity",
    "aider": "aider",
    "goose": "goose",
    "amp": "amp",
    "kilo": "kilo",
    "kiro": "kiro",
    "crush": "crush",
    "aug": "auggie",
    "cline": "cline",
    "freebuff": "freebuff",
    "codebuff": "freebuff",
    "command-code": "command-code",
    "continue": "continue",
    "cursor": "cursor",
    "droid": "droid",
    "kimi": "kimi",
    "mistral-vibe": "mistral-vibe",
    "qwen-code": "qwen",
    "rovo": "rovo",
    "hermes": "hermes",
    "openclaw": "openclaw",
    "copilot": "copilot",
    "grok": "grok",
    "muse": "muse",
    "dsh": "dsh",
    "zcode": "zcode",
    "devin": "devin",
    "jcode": "jcode",
    "reasonix": "reasonix",
}

#: The binary Orca detects each one by (its detectCmd).
ORCA_BINARY = {
    "openclaude": "openclaude",
    "autohand": "autohand",
    "ante": "ante",
    "trae": "traecli",
    "opencode2": "opencode2",
    "mimo-code": "mimo",
    "pi": "pi",
    "omp": "omp",
    "prime-agent": "prime-agent",
    "qoder-cn": "qoderclicn",
    "amp": "amp",
    "kilo": "kilo",
    "crush": "crush",
    "aug": "auggie",
    "freebuff": "freebuff",
    "codebuff": "codebuff",
    "command-code": "command-code",
    "continue": "cn",
    "mistral-vibe": "vibe",
    "rovo": "acli",
    "hermes": "hermes",
    "openclaw": "openclaw",
    "muse": "muse",
    "dsh": "dsh-tui",
    "zcode": "zcode",
    "jcode": "jcode",
    "reasonix": "reasonix",
}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "threads"))
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "providers"))
    for name in LONG_TAIL:
        monkeypatch.delenv(
            "MINDFLOCK_PROVIDER_BIN_" + name.upper().replace("-", "_"), raising=False
        )
    monkeypatch.setattr(
        "backend.providers.config.settings_binary_path", lambda name: ""
    )
    providers.rebuild_registry()
    yield
    providers.rebuild_registry()


def _seeded(p, program, **kw):
    """First launch with a seed prompt; the seed file path is normalised."""
    cmd = p.build_launch_command(
        LaunchContext(program=program, prompt="fix it", session_name="s", **kw)
    )
    if '"$(cat ' not in cmd:
        return cmd
    cmd = cmd.replace(cmd[cmd.index('"$(cat ') : cmd.index('.md)"') + 5], "<P>")
    # A CLI MindFlock names at launch: the marker write and the fresh UUID.
    cmd = re.sub(r"^\{ mkdir -p .*? 2>/dev/null; ", "<REC>; ", cmd)
    return re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "<ID>", cmd)


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_first_launch_line(name):
    program, fresh, _ = LONG_TAIL[name]
    p = providers.resolve(program)
    assert p.name == name
    assert _seeded(p, program, skip_permissions=True) == fresh
    # No <P>: no prompt argument, so the provisioned launcher types it in.
    assert bool(p.launcher_spec().prompt_arg) == ("<P>" in fresh)


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_resume_line(name):
    program, _, resume = LONG_TAIL[name]
    p = providers.resolve(program)
    assert p.build_launch_command(LaunchContext(program=program, resume=True)) == resume


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_provisioned_launcher_speaks_its_flags(name, tmp_path):
    from backend.session import provisioned

    program = LONG_TAIL[name][0]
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
    for k, v in tuple(spec.env) + tuple(spec.skip_perms_env):
        assert launch_script.runtime_env_assignments({k: v}) in script
    if spec.skip_perms_flag != "--dangerously-skip-permissions":
        assert "--dangerously-skip-permissions" not in script  # not Claude's
    if spec.prompt_arg:
        assert spec.prompt_arg.format(prompt='"$(cat .mindflock_prompt.md)"') in script
        assert launch_script.SEED_FN not in script
    else:
        assert launch_script.SEED_FN in script


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_connect_hints(name):
    p = providers.get(name)
    assert p.login_command()
    assert p.trust_prompt() is None  # no captured trust gate (see docs)
    # rovo (acli via apt/yum + sudo) and zcode (desktop app / release
    # package) have no one-line installer to run.
    assert bool(p.install_hint()) == (name not in ("rovo", "zcode"))


@pytest.mark.parametrize(
    "name,flag",
    [
        ("openclaude", "--model"),
        ("autohand", "--model"),
        ("ante", "--model"),
        ("mimo-code", "--model"),
        ("pi", "--model"),
        ("omp", "--model"),
        ("auggie", "--model"),
        ("kilo", "--model"),
        ("mistral-vibe", "--model"),
        ("hermes", "--model"),
        ("muse", "--model"),
        ("jcode", "--model"),
        ("reasonix", "--model"),
        ("command-code", "--model"),
        ("trae", "--model"),
    ],
)
def test_model_flags(name, flag):
    assert providers.get(name).session_model_args("some-model") == (flag, "some-model")


@pytest.mark.parametrize(
    "name",
    [
        "prime-agent",
        "qoder-cn",
        "amp",
        "crush",
        "freebuff",
        "continue",
        "rovo",
        "openclaw",
        "dsh",
        "zcode",
    ],
)
def test_no_model_flag_where_none_is_documented(name):
    assert providers.get(name).session_model_args("some-model") == ()


def test_every_orca_catalog_agent_has_a_provider():
    order = [p.name for p in providers.all_providers()]
    assert len(ORCA_CATALOG) == 47
    for agent, provider in ORCA_CATALOG.items():
        if provider is not None:
            assert provider in order, agent
    # ...and each one's Orca binary resolves to it.
    for agent, binary in ORCA_BINARY.items():
        assert providers.resolve(binary).name == ORCA_CATALOG[agent], agent


def test_aliases_not_providers():
    # codebuff shut down (2026-12-01) and now offers freebuff; opencode2 is
    # the v2 build's second name for the opencode binary.
    names = {p.name for p in providers.all_providers()}
    assert "codebuff" not in names and "opencode2" not in names
    assert providers.resolve("codebuff").launcher_spec().command == "freebuff"
    assert providers.resolve("opencode2").name == "opencode"
    # qoder-cn is a provider of its own: another binary, installer and account.
    assert providers.resolve("qoderclicn").name == "qoder-cn"
    assert providers.resolve("qoder").name == "qoder"


def test_long_tail_registers_after_every_earlier_agent():
    order = [p.name for p in providers.all_providers()]
    assert order[:19] == [
        "claude",
        "codex",
        "antigravity",
        "aider",
        "opencode",
        "cline",
        "goose",
        "copilot",
        "gemini",
        "cursor",
        "kiro",
        "grok",
        "devin",
        "droid",
        "qoder",
        "codebuddy",
        "qwen",
        "kimi",
        "minimax-code",
    ]
    assert order[19:-1] == list(LONG_TAIL)
    assert order[-1] == "generic"


def test_hermes_version_probe_is_off():
    # From Orca's source: a bare `hermes --version` checks for updates online.
    assert tuple(providers.get("hermes").version_args()) == ()


def test_agent_process_names_include_the_engine_titles():
    from backend.web.core import agent_state

    names = agent_state.agent_process_names("")
    # zcode runs as zcode-cli; dsh-tui drives the dsh engine.
    assert {"zcode-cli", "dsh", "dsh-tui", "cn", "vibe", "traecli"} <= names
    assert "cmd" not in names and "agent" not in names


# --- doctor + provider listing over the full registry ---------------------- #


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_doctor_row_when_missing(name, monkeypatch):
    monkeypatch.setattr(doctor.osenv, "os_kind", lambda: "linux")
    monkeypatch.setattr(doctor.shutil, "which", lambda b: None)
    check = doctor.check_agent_cli_for(name)
    binary = providers.get(name).cfg.resolved_binary().split()[0]
    assert check.status == "fail"
    assert check.provider == name
    assert f"`{binary}` not found" in check.detail
    hint = providers.get(name).install_hint()
    assert check.cmd == hint and check.install == bool(hint)


@pytest.mark.parametrize("name", sorted(LONG_TAIL))
def test_doctor_row_when_installed(name, monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda b: "/usr/local/bin/" + b)
    calls = []

    def run(argv, *a, **kw):
        calls.append(argv)
        return 0, "%s 1.2.3" % argv[0]

    monkeypatch.setattr(doctor, "_run", run)
    check = doctor.check_agent_cli_for(name)
    assert check.status == "ok"
    if name == "hermes":
        assert calls == []  # never probed
    else:
        assert calls and calls[0][1:] == ["--version"]


def test_provider_listings_carry_the_full_registry(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.config import settings as S

    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    S.invalidate()
    from backend.web.server import app

    bundled = [p.name for p in providers.all_providers() if p.name != "generic"]
    assert len(bundled) == 44
    with TestClient(app) as c:
        listed = [p["name"] for p in c.get("/api/providers").json()["providers"]]
        managed = {
            p["name"]: p for p in c.get("/api/providers/manage").json()["providers"]
        }
    S.invalidate()
    assert listed == bundled
    for name in LONG_TAIL:
        assert managed[name]["source"] == "builtin"
        assert managed[name]["editable"] is False
