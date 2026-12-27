"""Move a session to the other computer and Bring it back, between two REAL
MindFlock servers on this one machine (judge 4, daily 3).

Runs ``scripts/qa/move_pair.py``: two sealed preview sandboxes as laptop and
mac-mini, each with its own home, tmux socket, port and stub agent, both on
127.0.0.1 (so it runs on macOS too, unlike tests/integration/
test_placement_two_devices.py), linked as two computers of one person. A
session with a commit, an uncommitted edit and an untracked file moves
through the app's own Move to and Bring back calls in five cases — idle,
working (it waits for the pause), cancelled, the mac-mini stopped halfway,
the laptop stopped halfway through Bring back — and must keep its branch,
commits, edit and file, and lose nothing when a move fails.

Needs tmux and git; slow (two servers, real sessions, about six minutes).
``MINDFLOCK_SKIP_E2E=1`` skips. Windows: no tmux, skipped.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform == "win32"
    or os.environ.get("MINDFLOCK_SKIP_E2E") == "1"
    or not shutil.which("tmux")
    or not shutil.which("git"),
    reason="needs tmux and git (MINDFLOCK_SKIP_E2E=1 skips)",
)

ROOT = Path(__file__).resolve().parents[2]
CASES = (
    "linked",
    "idle",
    "working",
    "cancel",
    "stopped",
    "stopped-late",
    "back-stopped",
)


def test_move_and_bring_back_in_every_case(tmp_path):
    out = tmp_path / "transcript.json"
    # A short folder: pytest's tmp_path is too long for a tmux socket path.
    run = Path(tempfile.mkdtemp(prefix="mfmp-", dir="/tmp"))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("CS_WEB_MODE", "TMUX", "TMUX_PANE")
    }
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "qa" / "move_pair.py"),
                "--run-dir",
                str(run),
                "--json",
                str(out),
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=1800,
        )
    finally:
        shutil.rmtree(run, ignore_errors=True)
    steps = json.loads(out.read_text()) if out.exists() else []
    failed = [s for s in steps if not s["ok"]]
    assert proc.returncode == 0 and steps and not failed, (
        proc.stdout[-6000:] + proc.stderr[-3000:]
    )
    names = [s["step"] for s in steps]
    for want in CASES:
        assert any(n.startswith(want + ":") for n in names), names
    assert len(steps) == 12, names
