"""The heavy-job gate: an agent's test runs and builds go through
``mindflock slot --pool heavy`` with pytest's ``-n`` capped.

Three pieces, each pinned here:

* the rewrite itself (:func:`backend.heavy_gate.rewrite`): which commands
  count as heavy, where the slot goes (after ``NAME=value``, before
  ``timeout``), ``timeout`` getting a ``-k``, ``-n`` lowered, and what is
  left alone;
* the gate file and the ``mindflock-slot`` shim the launch writes
  (``agent_limits.write_heavy_gate``), and reading them back;
* end to end: the real generated hook command under ``sh -c`` answering a
  ``pre-gate`` PreToolUse with ``updatedInput``, and the rewritten command
  running through the real shim and slot.

Every file lives under a per-test ``MINDFLOCK_RUN_DIR``; the suite-wide
``MINDFLOCK_HEAVY_GATE=0`` and pytest's own ``PYTEST_CURRENT_TEST`` are
dropped only for the processes that need the gate on.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend import heavy_gate as hg
from backend.providers import activity_markers as am
from backend.providers import agent_limits as al

SLOT = "/run/bin/mindflock-slot"
CFG = {"slot": SLOT, "workers": 2, "timeout": 1800}
PREFIX = SLOT + " --pool heavy --timeout 1800 --on-timeout fail -- "


def rw(cmd, cfg=CFG):
    res = hg.rewrite(cmd, cfg)
    return None if res is None else res[0]


# --------------------------------------------------------------------------- #
# The rewrite
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "cmd, want",
    [
        # pytest, however it is reached, with -n capped at the machine's 2
        ("pytest -q", PREFIX + "pytest -q"),
        ("uv run pytest -n 8 tests", PREFIX + "uv run pytest -n 2 tests"),
        (
            "uv run --group test pytest -n auto -q",
            PREFIX + "uv run --group test pytest -n 2 -q",
        ),
        ("python -m pytest -n8", PREFIX + "python -m pytest -n2"),
        (
            "python3 -X dev -m pytest --numprocesses=6",
            PREFIX + "python3 -X dev -m pytest --numprocesses=2",
        ),
        ("poetry run pytest -n logical", PREFIX + "poetry run pytest -n 2"),
        # at or under the cap: untouched
        ("pytest -n 2 -x", PREFIX + "pytest -n 2 -x"),
        ("pytest -n 1", PREFIX + "pytest -n 1"),
        # the env assignments stay in front (they reach the slot's child)
        (
            "MINDFLOCK_AUTH=0 CS_WEB_MODE= uv run pytest -q -n 8 tests/unit/x.py 2>&1 | tail -30",
            "MINDFLOCK_AUTH=0 CS_WEB_MODE= "
            + PREFIX
            + "uv run pytest -q -n 2 tests/unit/x.py 2>&1 | tail -30",
        ),
        # the builds and other test runners
        ("npx tsc --noEmit", PREFIX + "npx tsc --noEmit"),
        ("cd frontend && npm ci", "cd frontend && " + PREFIX + "npm ci"),
        ("npm run build", PREFIX + "npm run build"),
        ("npm test", PREFIX + "npm test"),
        ("npm run test:unit", PREFIX + "npm run test:unit"),
        ("npx vitest run", PREFIX + "npx vitest run"),
        ("pnpm build", PREFIX + "pnpm build"),
        # the slot goes before `timeout` (the wait must not eat the limit),
        # and the timeout gets a kill-after
        (
            "timeout 900 uv run pytest -n 8",
            PREFIX + "timeout -k 30 900 uv run pytest -n 2",
        ),
        ("timeout -k 10 600 pytest", PREFIX + "timeout -k 10 600 pytest"),
        ("timeout -s KILL 600 pytest", PREFIX + "timeout -s KILL 600 pytest"),
        # quoting survives: only offsets are edited
        ("pytest -k 'a and not b' -n 4", PREFIX + "pytest -k 'a and not b' -n 2"),
        # two heavy runs, two slots (each takes its own turn)
        (
            "pytest -q && npm run build",
            PREFIX + "pytest -q && " + PREFIX + "npm run build",
        ),
    ],
)
def test_heavy_commands_go_through_the_slot(cmd, want):
    assert rw(cmd) == want


@pytest.mark.parametrize(
    "cmd",
    [
        "git status",
        "ls -la && cat README.md",
        "npm install left-pad",
        "npm run lint",
        "grep -rn pytest backend/",
        "echo pytest",
        # already gated, or opted out
        "mindflock slot -- pytest",
        SLOT + " -- pytest",
        "MINDFLOCK_SLOT=0 pytest -n 8",
        "MINDFLOCK_HEAVY_GATE=0 pytest -n 8",
        # what this lexer will not rewrite safely
        "pytest $(git diff --name-only)",
        "pytest `cat list`",
        "cat <<EOF | sh\npytest\nEOF",
        "pytest 'unbalanced",
        "sudo pytest",
        "",
    ],
)
def test_other_commands_are_left_alone(cmd):
    assert rw(cmd) is None


def test_the_cap_follows_the_gate_file():
    assert rw("pytest -n 8", dict(CFG, workers=4)) == PREFIX + "pytest -n 4"
    assert rw("pytest -n 3", dict(CFG, workers=4)) == PREFIX + "pytest -n 3"


def test_the_notes_name_the_run_and_the_cap():
    _cmd, notes = hg.rewrite("uv run pytest -n 8", CFG)
    assert notes == ["`uv run pytest -n 8`", "capped pytest -n at 2"]


# --------------------------------------------------------------------------- #
# The gate file and the shim
# --------------------------------------------------------------------------- #
@pytest.fixture
def gate_env(tmp_path, monkeypatch):
    run = tmp_path / "run"
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(run))
    monkeypatch.delenv("MINDFLOCK_HEAVY_GATE", raising=False)
    monkeypatch.delenv("MINDFLOCK_SLOT", raising=False)
    return run


def test_the_launch_writes_the_gate_file_and_shim(gate_env):
    path = al.write_heavy_gate(al.config({"test_workers": 3}))
    assert path == str(gate_env / "heavy_gate.json")
    doc = json.loads(Path(path).read_text())
    shim = gate_env / "bin" / "mindflock-slot"
    assert doc == {
        "v": 1,
        "slot": str(shim),
        "workers": 3,
        "timeout": 1800,
        "python": sys.executable,
        "root": str(Path(hg.__file__).resolve().parents[1]),
    }
    assert os.access(shim, os.X_OK)
    assert shim.read_text().startswith("#!/bin/sh\n" + al.HEAVY_SHIM_MARKER)
    # The default worker cap comes from the CPU count.
    al.write_heavy_gate(al.config({}))
    assert json.loads(Path(path).read_text())["workers"] == al.default_test_workers()
    # Turned off: the file goes, so every agent's hook stops rewriting.
    assert al.write_heavy_gate(al.config({"heavy_gate": False})) is None
    assert not Path(path).exists()
    al.write_heavy_gate(al.config({}))
    assert al.write_heavy_gate(al.config({"enabled": False})) is None
    assert not Path(path).exists()


def test_the_env_switch_writes_nothing(gate_env, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_HEAVY_GATE", "0")
    assert al.write_heavy_gate(al.config({})) is None
    assert not gate_env.exists()


def test_the_settings_keys_are_cleaned():
    assert al.DEFAULTS["heavy_gate"] is True and al.DEFAULTS["test_workers"] == 0
    assert al.clean_config({"heavy_gate": False, "test_workers": 4}) == {
        "heavy_gate": False,
        "test_workers": 4,
    }
    assert al.clean_config({"heavy_gate": "no", "test_workers": -1}) == {}


def test_default_test_workers():
    assert [al.default_test_workers(n) for n in (1, 4, 8, 12, 16, 64)] == [
        1,
        1,
        2,
        3,
        4,
        4,
    ]


def test_the_gate_file_reads_back(gate_env):
    path = str(gate_env / "heavy_gate.json")
    assert hg.read_config(path) is None  # no file: off
    al.write_heavy_gate(al.config({"test_workers": 3}))
    cfg = hg.read_config(path)
    assert cfg == {
        "slot": str(gate_env / "bin" / "mindflock-slot"),
        "workers": 3,
        "timeout": 1800,
    }
    # A shim that is gone: off, not a broken command.
    os.unlink(cfg["slot"])
    assert hg.read_config(path) is None


# --------------------------------------------------------------------------- #
# End to end
# --------------------------------------------------------------------------- #
def _hook_env(tmp_path, run):
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    env.pop("MINDFLOCK_HEAVY_GATE", None)
    env.update(
        {
            "MINDFLOCK_RUN_DIR": str(run),
            "MINDFLOCK_SESSION_NAME": "mindflock_t1",
            "MINDFLOCK_ACTIVITY_MARKER_DIR": str(tmp_path / "markers"),
            "MINDFLOCK_THREAD_MARKER_DIR": str(tmp_path / "threads"),
        }
    )
    return env


def _fire(phase, payload, env):
    cmd = am.hook_command("working", tool_hook=phase)
    return subprocess.run(
        ["sh", "-c", cmd],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
        timeout=60,
    )


def test_the_real_hook_rewrites_a_test_run(gate_env, tmp_path):
    al.write_heavy_gate(al.config({"test_workers": 2}))
    env = _hook_env(tmp_path, gate_env)
    ti = {
        "command": "uv run pytest -n 8 -q",
        "description": "Run the tests",
        "timeout": 600000,
    }
    payload = {
        "session_id": "sid",
        "cwd": str(tmp_path),
        "tool_name": "Bash",
        "tool_input": ti,
        "tool_use_id": "tu1",
        "hook_event_name": "PreToolUse",
    }
    cp = _fire("pre-gate", payload, env)
    out = json.loads(cp.stdout.decode())["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    # No permission decision: the user's own rules still apply.
    assert "permissionDecision" not in out
    shim = str(gate_env / "bin" / "mindflock-slot")
    # The whole input comes back (updatedInput replaces it), only the
    # command changed.
    assert out["updatedInput"] == dict(
        ti,
        command=shim
        + " --pool heavy --timeout 1800 --on-timeout fail -- uv run pytest -n 2 -q",
    )
    assert "capped pytest -n at 2" in out["additionalContext"]
    # A CLI whose provider maps PreToolUse to plain "pre": no rewrite.
    assert _fire("pre", payload, env).stdout.strip() == b""
    # Switched off in the agent's environment, or inside a pytest run.
    for name, value in (
        ("MINDFLOCK_HEAVY_GATE", "0"),
        ("MINDFLOCK_SLOT", "0"),
        ("PYTEST_CURRENT_TEST", "t.py::x"),
    ):
        assert (
            _fire("pre-gate", payload, dict(env, **{name: value})).stdout.strip() == b""
        ), name
    # Not a heavy command: nothing printed.
    payload["tool_input"] = {"command": "git status"}
    assert _fire("pre-gate", payload, env).stdout.strip() == b""


def test_a_rewritten_command_runs_through_the_real_slot(gate_env, tmp_path):
    """The shim the launch wrote runs ``backend.slot`` with this package, and
    the command it gates runs with the pool held and -n lowered."""
    al.write_heavy_gate(al.config({"test_workers": 2}))
    doc = hg.read_config(str(gate_env / "heavy_gate.json"))
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    fake = bindir / "pytest"
    fake.write_text(
        "#!/bin/sh\n"
        'echo "argv: $*"\n'
        'echo "held: $MINDFLOCK_SLOT_HELD"\n'
        'echo "pp: ${PYTHONPATH-unset}"\n'
    )
    fake.chmod(0o755)
    new, _notes = hg.rewrite("FOO=1 pytest -n 8 -q", doc)
    env = _hook_env(tmp_path, gate_env)
    env["PATH"] = str(bindir) + os.pathsep + env["PATH"]
    env.pop("PYTHONPATH", None)
    env.pop("MINDFLOCK_SLOT_HELD", None)
    cp = subprocess.run(
        ["sh", "-c", new], capture_output=True, text=True, env=env, timeout=60
    )
    assert cp.returncode == 0, cp.stderr
    assert "argv: -n 2 -q" in cp.stdout
    assert "held: heavy" in cp.stdout
    # MindFlock's package never leaks into the gated run's PYTHONPATH.
    assert "pp: unset" in cp.stdout


@pytest.mark.parametrize(
    "cmd, hit",
    [
        ("uv run pytest -q", True),
        ("python -m pytest", True),
        ("node_modules/.bin/tsc --noEmit", True),
        ("npx vue-tsc", True),
        ("npm ci", True),
        ("bunx vitest", True),
        # every other Bash call stays free of the extra interpreter
        ("sudo apt update ubuntu", False),
        ("cat bundle.js", False),
        ("echo tscfg", False),
        ("git status", False),
    ],
)
def test_the_hook_prefilter_only_wakes_for_heavy_words(cmd, hit):
    import re

    from backend.providers import _tool_hook_src as th

    assert bool(re.search(th._MF_HEAVY_WORDS, cmd)) is hit
