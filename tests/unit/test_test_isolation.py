"""Tests that start agents leave nothing running, and no launch names the
person's real folders.

A real ``claude`` started by tests/integration/test_agent_tree_trust.py
outlived its run for 21 hours on its scratch tmux server, and its launch line
ran ``rm -f ~/.mindflock-assistant/.exit-markers/mindflock_rv.code`` in the
person's real home: the exit-marker folder was fixed at import from the real
home and no test moved it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from backend.web.core import terminal
from tests import conftest, scratch_tmux
from tests.conftest import _REAL_HOME, names_real_folder


def test_the_exit_marker_folder_is_the_tests_own(tmp_path):
    assert terminal._EXIT_MARKER_DIR == tmp_path / "assistant" / ".exit-markers"
    assert os.environ["MINDFLOCK_EXIT_MARKER_DIR"] == str(terminal._EXIT_MARKER_DIR)
    line = terminal._wrap_launch_cmd("true", "mindflock_rv")
    assert str(tmp_path / "assistant" / ".exit-markers" / "mindflock_rv.code") in line
    assert names_real_folder(line) == ""


def test_the_guard_sees_the_real_folders():
    real = os.path.join(_REAL_HOME, ".mindflock-assistant", ".exit-markers", "x.code")
    assert names_real_folder("rm -f %s; claude" % real).endswith(".mindflock-assistant")
    assert names_real_folder("cd '%s/MindFlock/p'" % _REAL_HOME).endswith("MindFlock")
    assert names_real_folder("x %s/.claude.json" % _REAL_HOME).endswith(".claude.json")
    # A name that only starts the same is another folder.
    assert names_real_folder("%s/.mindflock-other/x" % _REAL_HOME) == ""
    # The checkout under test and its interpreter may sit under ~/.mindflock.
    here = str(Path(__file__).resolve().parents[2])
    assert names_real_folder("%s/backend/x.py %s" % (here, sys.executable)) == ""


def _real(monkeypatch, tmp_path):
    """A stand-in for the person's real assistant folder, named by the
    exit markers: every launch line then names it."""
    real = tmp_path / "home" / ".mindflock-assistant"
    monkeypatch.setattr(conftest, "_REAL_STATE", (str(real),))
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", real / ".exit-markers")
    return real


def _taken_hits():
    hits = list(conftest._LAUNCH_HITS)
    conftest._LAUNCH_HITS.clear()  # else this test fails at its teardown
    return hits


def test_the_guard_refuses_such_a_line_at_the_tmux_door(tmp_path, monkeypatch):
    """Built under any name (the module's, the one agent_sessions bound at
    import), a line naming a real folder is stopped at mux's door, before
    tmux runs: through mux.run, mux.popen and proc.run_capped alike."""
    import subprocess as _sp

    from backend.session import mux
    from backend.web.core import agent_sessions
    from backend.web.core import proc

    real = _real(monkeypatch, tmp_path)
    ran = []
    monkeypatch.setattr(_sp, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(_sp, "Popen", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(mux, "uses_host", lambda: False)
    one = terminal._wrap_launch_cmd("true", "mindflock_one")
    two = agent_sessions._wrap_launch_cmd("true", "mindflock_two")
    for door, line in (
        (mux.run, one),
        (mux.popen, two),
        (lambda argv: proc.run_capped(argv, timeout=5), one),
    ):
        with pytest.raises(RuntimeError, match="test isolation"):
            door(["tmux", "new-session", "-d", "-s", "x", line])
    hits = _taken_hits()
    assert ran == [], "tmux ran it"
    assert len(hits) == 3, hits
    assert all(str(real) in h for h in hits)
    assert "mindflock_one" in hits[0] and "mindflock_two" in hits[1]


def test_the_guard_refuses_it_where_tmux_runs_without_the_engine(tmp_path, monkeypatch):
    """osflags.tmux_run and tmux_exec run tmux on POSIX without mux (the
    heavy slot, the PR runner's new-session): the same check, before."""
    import asyncio
    import subprocess as _sp

    from backend import osflags

    real = _real(monkeypatch, tmp_path)
    ran = []
    monkeypatch.setattr(_sp, "run", lambda *a, **k: ran.append(a))

    async def _exec(*a, **k):
        ran.append(a)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _exec)
    line = terminal._wrap_launch_cmd("true", "mindflock_three")
    with pytest.raises(RuntimeError, match="test isolation"):
        osflags.tmux_run(["tmux", "new-session", "-d", "-s", "x", line])
    with pytest.raises(RuntimeError, match="test isolation"):
        asyncio.run(osflags.tmux_exec("tmux", "new-session", "-d", "-s", "y", line))
    hits = _taken_hits()
    assert ran == [] and len(hits) == 2 and all(str(real) in h for h in hits)
    # A line of the test's own runs as before.
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "own")
    osflags.tmux_run(["tmux", "new-session", "-d", "-s", "z", "true"])
    assert len(ran) == 1 and conftest._LAUNCH_HITS == []


def test_the_guard_leaves_a_line_of_the_tests_own(monkeypatch):
    import subprocess as _sp

    from backend.session import mux

    ran = []
    monkeypatch.setattr(_sp, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(mux, "uses_host", lambda: False)
    line = terminal._wrap_launch_cmd("true", "mindflock_own")
    mux.run(["tmux", "new-session", "-d", "-s", "x", line])
    assert len(ran) == 1 and conftest._LAUNCH_HITS == []


def test_the_guard_refuses_a_launcher_naming_a_real_folder(tmp_path, monkeypatch):
    """The script a provisioned launch writes, stopped at its one write:
    nothing is written."""
    from backend.session import provisioned, scratch

    real = _real(monkeypatch, tmp_path)
    keep = tmp_path / "keep"
    keep.mkdir()
    path = keep / provisioned.LAUNCHER_BASENAME
    with pytest.raises(RuntimeError, match="test isolation"):
        scratch.write(path, "#!/bin/sh\nrm -f %s/.exit-markers/x.code\n" % real)
    assert not path.exists()
    # Another scratch file may name it (a prompt quoting a path).
    scratch.write(keep / "prompt.md", "see %s" % real)
    hits = _taken_hits()
    assert len(hits) == 1 and str(real) in hits[0], hits


def _tmux_env():
    return {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}


needs_tmux = pytest.mark.skipif(not shutil.which("tmux"), reason="needs tmux")


@needs_tmux
def test_end_kills_every_server_in_the_folder_and_removes_it():
    box = scratch_tmux.ScratchTmux("mfti")
    try:
        env = dict(_tmux_env(), **box.env())
        subprocess.run(["tmux", "new-session", "-d", "-s", "a", "sleep 120"], env=env)
        other = str(box.dir / "s")
        subprocess.run(
            ["tmux", "-S", other, "new-session", "-d", "-s", "b", "sleep 120"], env=env
        )
        assert set(scratch_tmux.sockets(box.dir)) == {str(box.default_socket), other}
    finally:
        found = box.close()
    assert len(found) == 2
    assert not box.dir.exists()
    for sock in found:
        r = subprocess.run(
            ["tmux", "-S", sock, "has-session"], env=_tmux_env(), capture_output=True
        )
        assert r.returncode != 0


@needs_tmux
def test_a_run_killed_outright_leaves_no_server(tmp_path):
    """The owner is SIGKILLed with a session running (no teardown runs): the
    guard kills the server and the agent, and removes the folder."""
    out = tmp_path / "box.txt"
    script = textwrap.dedent("""
        import os, signal, subprocess, sys
        sys.path.insert(0, %r)
        from tests import conftest, scratch_tmux
        box = scratch_tmux.ScratchTmux("mftk")
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        env.update(box.env())
        subprocess.run(["tmux", "new-session", "-d", "-s", "k", "sleep 300"], env=env)
        open(%r, "w").write("%%s\\n%%s\\n" %% (box.dir, box.tag))
        os.kill(os.getpid(), signal.SIGKILL)
        """ % (str(Path(__file__).resolve().parents[2]), str(out)))
    subprocess.run([sys.executable, "-c", script], timeout=60)
    scratch_tmux.ScratchTmux("mftk").close()  # puts scripts/ on sys.path here too
    folder, tag = out.read_text().split()
    sock = os.path.join(folder, "tmux-%d" % os.getuid(), "default")
    deadline = time.time() + 20
    while time.time() < deadline and os.path.exists(folder):
        time.sleep(0.2)
    assert not os.path.exists(folder), "the guard never removed the folder"
    r = subprocess.run(
        ["tmux", "-S", sock, "has-session"], env=_tmux_env(), capture_output=True
    )
    assert r.returncode != 0
    from mfpreview.guard import tagged  # on sys.path once scratch_tmux armed one

    assert tagged(tag) == [], "a process of the killed run is still alive"
