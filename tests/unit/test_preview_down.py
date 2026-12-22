"""``preview.py down`` recognises its supervisor without ``/proc``.

macOS has no ``/proc``: the check read ``/proc/<pid>/cmdline``, failed, and
``down`` answered "the lock is held by a process that is not a preview", so
a preview could only be stopped by signalling its PID by hand.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def cli():
    p = str(ROOT / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("mfpreview.cli")


def _spawn(tmp_path, name, *args):
    script = tmp_path / name
    script.write_text("import time\ntime.sleep(60)\n")
    return subprocess.Popen([sys.executable, str(script), *args])


@pytest.mark.skipif(os.name == "nt", reason="POSIX process listing")
def test_a_supervisor_is_recognised_by_its_command_line(cli, tmp_path):
    sup = _spawn(tmp_path, "preview.py", "up", "--scenario", "sky")
    other = _spawn(tmp_path, "preview.py", "status")
    stranger = _spawn(tmp_path, "something_else.py", "up")
    try:
        deadline = time.time() + 10
        while time.time() < deadline and not cli._cmdline(sup.pid):
            time.sleep(0.05)
        assert cli._is_supervisor(sup.pid)
        assert not cli._is_supervisor(other.pid)
        assert not cli._is_supervisor(stranger.pid)
    finally:
        for p in (sup, other, stranger):
            p.kill()
            p.wait()
    assert not cli._is_supervisor(sup.pid)  # gone: not a supervisor


def test_no_proc_filesystem_falls_back_to_ps(cli, tmp_path, monkeypatch):
    real = cli.Path.read_bytes

    def _no_proc(self):
        if str(self).startswith("/proc/"):
            raise FileNotFoundError(str(self))
        return real(self)

    monkeypatch.setattr(cli.Path, "read_bytes", _no_proc)
    sup = _spawn(tmp_path, "preview.py", "up")
    try:
        deadline = time.time() + 10
        while time.time() < deadline and not cli._cmdline(sup.pid):
            time.sleep(0.05)
        assert cli._is_supervisor(sup.pid)
    finally:
        sup.kill()
        sup.wait()
