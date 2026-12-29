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


def test_only_a_mode_that_never_asks_is_rewritten(gate_env, tmp_path):
    """Walk F32: the rewrite came back in the permission question — "Yes, and
    don't ask again for: …/mindflock-slot *", one rule allowing every wrapped
    command — because Claude Code judges the REWRITTEN input. The hook payload
    carries ``permission_mode`` (checked on 2.1.358: manual reads "default",
    the others their own names). Only bypassPermissions asks nobody, so only
    there is the command rewritten; in every other mode it runs as written
    (dontAsk too: a rewritten command no longer matches the person's own
    allow rules), and is counted."""
    al.write_heavy_gate(al.config({"test_workers": 2}))
    env = _hook_env(tmp_path, gate_env)
    payload = {
        "session_id": "sid",
        "cwd": str(tmp_path),
        "tool_name": "Bash",
        "tool_input": {"command": "npm test"},
        "tool_use_id": "tu1",
        "hook_event_name": "PreToolUse",
    }
    for mode in ("default", "acceptEdits", "auto", "dontAsk", "plan"):
        cp = _fire("pre-gate", dict(payload, permission_mode=mode), env)
        assert cp.stdout.strip() == b"", mode
    cp = _fire("pre-gate", dict(payload, permission_mode="bypassPermissions"), env)
    out = json.loads(cp.stdout.decode())["hookSpecificOutput"]
    assert "mindflock-slot --pool heavy" in out["updatedInput"]["command"]
    # An older CLI that sends no mode: as before, rewritten.
    assert b"mindflock-slot" in _fire("pre-gate", payload, env).stdout
    # Each run left as written is counted per day and mode — numbers only.
    seen = hg.ungated_summary(str(gate_env))
    assert seen["count"] == 5 and seen["busy"] == 0
    assert sorted(r["mode"] for r in seen["days"]) == sorted(
        ["default", "acceptEdits", "auto", "dontAsk", "plan"]
    )
    assert all(r["n"] == 1 and r["busy"] == 0 for r in seen["days"])
    assert "npm" not in (gate_env / hg.UNGATED_FILE).read_text()
    # Another heavy job holding a slot (a live pid in the heavy pool): counted
    # as such. A dead holder's file is not.
    pool = gate_env / "slots" / "heavy"
    pool.mkdir(parents=True)
    (pool / "slot-1.json").write_text(json.dumps({"pid": 2**22 + 12345}))
    _fire("pre-gate", dict(payload, permission_mode="default"), env)
    (pool / "slot-0.json").write_text(json.dumps({"pid": os.getpid()}))
    _fire("pre-gate", dict(payload, permission_mode="default"), env)
    seen = hg.ungated_summary(str(gate_env))
    assert seen["count"] == 7 and seen["busy"] == 1
    assert [r for r in seen["days"] if r["mode"] == "default"][0] == dict(
        seen["days"][0], mode="default", n=3, busy=1
    )
    # Not a heavy command: nothing counted.
    _fire(
        "pre-gate",
        dict(payload, permission_mode="default", tool_input={"command": "git status"}),
        env,
    )
    assert hg.ungated_summary(str(gate_env))["count"] == 7


def test_the_ungated_count_is_per_day_and_kept_small(tmp_path):
    import time

    day0 = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
    for i in range(90):
        for _ in range(3):
            hg.note_ungated(str(tmp_path), "default", i % 3 == 0, now=day0 + i * 86400)
        hg.note_ungated(str(tmp_path), "acceptEdits", False, now=day0 + i * 86400)
    seen = hg.ungated_summary(str(tmp_path))
    days = sorted({r["day"] for r in seen["days"]})
    assert len(days) == hg.UNGATED_DAYS
    assert days[-1] == time.strftime("%Y-%m-%d", time.localtime(day0 + 89 * 86400))
    assert seen["days"][0]["mode"] == "default" and seen["days"][0]["n"] == 3
    assert seen["count"] == 4 * hg.UNGATED_DAYS
    assert seen["last"] == day0 + 89 * 86400
    assert hg.ungated_summary(str(tmp_path / "none"))["count"] == 0


def test_slot_status_says_how_many_did_not_take_turns(gate_env, capsys):
    from backend import slot

    slot._print_status(sys.stdout)
    assert "did not take turns" not in capsys.readouterr().out
    gate_env.mkdir(parents=True, exist_ok=True)
    for mode, busy in (("default", True), ("default", False), ("acceptEdits", False)):
        hg.note_ungated(str(gate_env), mode, busy)
    slot._print_status(sys.stdout)
    out = capsys.readouterr().out
    assert (
        "heavy commands that did not take turns (the session asks for "
        "permission): 3, 1 of them while another heavy job ran" in out
    )
    lines = [x.split() for x in out.splitlines() if x.startswith("  20")]
    assert [x[1:3] + x[4:5] for x in lines] == [
        ["default", "2", "1"],
        ["acceptEdits", "1", "0"],
    ]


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


def test_a_saved_allow_rule_for_the_wrapper_is_found_never_edited(tmp_path):
    """Before 1.35 the permission question showed the wrapper, and "Yes, and
    don't ask again" saved ``Bash(…/mindflock-slot *)``: one rule that lets
    any command behind the wrapper run unasked. MindFlock never edits a
    person's settings; it finds the rule, says what it allows, once."""
    home = tmp_path / "home"
    proj = tmp_path / "acme-api"
    (home / ".claude").mkdir(parents=True)
    (proj / ".claude").mkdir(parents=True)
    shim = "/Users/me/.mindflock/run/bin/mindflock-slot"
    user = home / ".claude" / "settings.json"
    user.write_text(
        json.dumps(
            {"permissions": {"allow": ["Bash(git status)", "Bash(%s *)" % shim]}}
        )
    )
    local = proj / ".claude" / ("settings" + ".local.json")
    local.write_text(
        json.dumps({"permissions": {"allow": ["Bash(%s:*)" % shim, "Read(**)"]}})
    )
    (proj / ".claude" / "settings.json").write_text("{not json")
    before = {p: p.read_bytes() for p in (user, local)}
    rules = hg.saved_slot_rules([str(proj), str(proj)], home=str(home))
    assert [(r["file"], r["rule"]) for r in rules] == [
        (str(user), "Bash(%s *)" % shim),
        (str(local), "Bash(%s:*)" % shim),
    ]
    for r in rules:
        assert "any command" in r["allows"] and "without asking" in r["allows"]
    assert rules[0]["scope"] == "everywhere" and rules[1]["scope"] == "acme-api"
    # Never edited.
    assert {p: p.read_bytes() for p in (user, local)} == before
    # Shown once: a rule already shown is not new again; a new one is.
    run = tmp_path / "run"
    run.mkdir()
    assert len(hg.new_slot_rules(str(run), rules)) == 2
    assert hg.new_slot_rules(str(run), rules) == []
    more = rules + [dict(rules[0], rule="Bash(%s pytest *)" % shim)]
    assert [r["rule"] for r in hg.new_slot_rules(str(run), more)] == [
        "Bash(%s pytest *)" % shim
    ]
