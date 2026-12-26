"""The preview finds its own processes without ``/proc``.

macOS has no ``/proc``: ``sweep`` did nothing there and ``cleanup_stale``
raised, so a preview killed mid-run left its server, tmux and stub agents
running (round 8 found three such servers). ``preview_pids`` now reads
``ps -E`` there.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from mfpreview import sandbox  # noqa: E402

PS = (
    "  101 /usr/bin/python3 -m backend.web.run local PATH=/bin MFPREVIEW_ID=abc123 HOME=/x\n"
    "  102 python3 stub_agent.py MFPREVIEW_ID=abc1234 HOME=/y\n"
    "  103 tmux -S sock MFPREVIEW_ID=abc123\n"
    "  104 zsh HOME=/z\n"
)


def _no_proc(monkeypatch, out=PS):
    real_isdir = os.path.isdir
    monkeypatch.setattr(
        sandbox.os.path, "isdir", lambda p: False if p == "/proc" else real_isdir(p)
    )
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    monkeypatch.setattr(sandbox.subprocess, "run", run)
    return calls


def test_preview_pids_reads_ps_where_there_is_no_proc(monkeypatch):
    calls = _no_proc(monkeypatch)
    assert sandbox.preview_pids("abc123") == [101, 103]
    assert calls and calls[0][:2] == ["ps", "-E"]


def test_preview_pids_skips_this_process_and_the_excluded(monkeypatch):
    _no_proc(monkeypatch, PS.replace("  101 ", "  %d " % os.getpid()))
    assert sandbox.preview_pids("abc123", exclude=[103]) == []


def test_sweep_kills_what_ps_finds(monkeypatch):
    _no_proc(monkeypatch)
    killed = []
    monkeypatch.setattr(sandbox.os, "kill", lambda pid, sig: killed.append(pid))
    assert sandbox.sweep("abc123") == 2
    assert killed == [101, 103]
