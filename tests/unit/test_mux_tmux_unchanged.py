"""With tmux, herdr support changes nothing (docs/herdr.md, backend/muxchoice.py).

* The same argv reaches the same ``tmux`` binary.
* Nothing of the session host or of herdr is imported, and asking "tmux or
  herdr?" loads no provider module (the MCP server and the hooks ask it too;
  the settings store itself is loaded by ``import backend``, as before).
* After the first question no environment, file or ``PATH`` lookup is made
  per tmux command.
* Someone updating with tmux installed keeps it, also with herdr installed.

Each check runs in a fresh interpreter: the test process itself has imported
everything already.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap

import pytest

from backend import muxchoice
from backend.session import mux

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytestmark = pytest.mark.skipif(os.name == "nt", reason="tmux is POSIX")


def _fake_bin(tmp_path, *names):
    """A PATH folder holding stand-ins that log their argv."""
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    for n in names:
        p = d / n
        p.write_text(
            '#!/bin/sh\necho "%s $*" >> "%s"\necho "%s 3.4"\n'
            % (n, tmp_path / "calls.log", n)
        )
        p.chmod(0o755)
    return str(d)


def _run(tmp_path, code, *bins, settings=None):
    home = tmp_path / "home"
    (home / ".mindflock").mkdir(parents=True, exist_ok=True)
    if settings is not None:
        (home / ".mindflock" / "settings.json").write_text(json.dumps(settings))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("MINDFLOCK_MULTIPLEXER", "MINDFLOCK_HOME", "TMUX")
        and not k.startswith("HERDR_")
    }
    env.update(
        HOME=str(home),
        PATH=_fake_bin(tmp_path, *bins) + os.pathsep + "/usr/bin:/bin",
        PYTHONPATH=ROOT,
        MINDFLOCK_AUTH="0",
    )
    out = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr
    log = tmp_path / "calls.log"
    return json.loads(out.stdout.strip().splitlines()[-1]), (
        log.read_text().splitlines() if log.exists() else []
    )


_USE_TMUX = """
    import json, sys
    from backend import osflags
    from backend.session import mux
    mux.run(["tmux", "has-session", "-t", "=x"], capture_output=True)
    mux.popen(["tmux", "list-sessions"]).wait()
    osflags.tmux_run(["tmux", "kill-session", "-t", "=x"], capture_output=True)
    print(json.dumps({
        "backend": mux.backend(),
        "uses_host": mux.uses_host(),
        "available": mux.available(),
        "loaded": sorted(
            m for m in sys.modules
            if m.startswith(("backend.session.winmux", "backend.session.herdr",
                             "backend.config.settings_schema", "backend.providers"))
        ),
    }))
"""


def test_tmux_gets_the_same_argv_and_nothing_else_is_loaded(tmp_path):
    got, calls = _run(tmp_path, _USE_TMUX, "tmux")
    assert got == {
        "backend": "tmux",
        "uses_host": False,
        "available": True,
        "loaded": [],
    }
    assert calls == [
        "tmux has-session -t =x",
        "tmux list-sessions",
        "tmux kill-session -t =x",
    ]


def test_an_update_with_both_installed_keeps_tmux(tmp_path):
    # A settings.json from 0.24 has no general.multiplexer.
    got, calls = _run(
        tmp_path,
        _USE_TMUX,
        "tmux",
        "herdr",
        settings={"general": {"keep_awake": "auto"}},
    )
    assert got["backend"] == "tmux" and not got["uses_host"] and not got["loaded"]
    assert not [c for c in calls if c.startswith("herdr")]


def test_an_explicit_tmux_setting_wins_over_an_installed_herdr(tmp_path):
    got, _ = _run(
        tmp_path,
        _USE_TMUX,
        "tmux",
        "herdr",
        settings={"general": {"multiplexer": "tmux"}},
    )
    assert got["backend"] == "tmux" and not got["loaded"]


def test_the_server_imports_no_session_host_code(tmp_path):
    got, _ = _run(
        tmp_path,
        """
        import json, sys
        import backend.web.server, backend.mcp.tools, backend.mcp.agent_cli, backend.cli
        print(json.dumps([m for m in sys.modules
                          if "winmux" in m or "herdr" in m]))
        """,
        "tmux",
    )
    assert got == []


def test_no_lookup_per_command_once_settled(monkeypatch):
    """After the first question the answer is a module global: a broken
    environment, settings file or PATH is never consulted again."""
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    monkeypatch.setattr(muxchoice.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(muxchoice, "_settings_choice", lambda: "")
    assert not mux.uses_host()

    def boom(*a, **k):
        raise AssertionError("looked up again")

    monkeypatch.setattr(muxchoice.shutil, "which", boom)
    monkeypatch.setattr(muxchoice, "_settings_choice", boom)
    monkeypatch.setattr(muxchoice, "configured", boom)
    seen = []
    monkeypatch.setattr(mux.subprocess, "run", lambda argv, **kw: seen.append(argv))
    for _ in range(1000):
        assert not mux.uses_host() and mux.backend() == "tmux"
    mux.run(["tmux", "ls"])
    assert seen == [["tmux", "ls"]]
