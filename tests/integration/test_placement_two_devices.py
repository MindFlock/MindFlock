"""End-to-end placement across two REAL MindFlock servers (docs/placement.md).

Runs ``scripts/placement_pair.py``: two sealed preview sandboxes as two
devices — laptop on 127.0.0.1, mac-mini on 127.0.0.2, one port — each with
its own home, tmux socket and stub agent, linked by tailnet discovery and a
pasted token, sharing one repository. It checks, through the HTTP API only:

1. the capability reports are exchanged;
2. Auto starts a heavy task on the other device, in its own checkout;
3. a session placement put there is steerable (message, status), not closable;
4. a live handoff there and back keeps uncommitted + untracked files, and the
   secret ``.env`` never leaves;
5. killing the target mid-handoff rolls back with nothing lost.

Linux only (127.0.0.x aliases), needs tmux and git; slow (two servers, real
sessions). ``MINDFLOCK_SKIP_E2E=1`` skips.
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
from tests import short_tmp

pytestmark = pytest.mark.skipif(
    sys.platform != "linux"
    or os.environ.get("MINDFLOCK_SKIP_E2E") == "1"
    or not shutil.which("tmux")
    or not shutil.which("git"),
    reason="needs Linux loopback aliases, tmux and git (MINDFLOCK_SKIP_E2E=1 skips)",
)

ROOT = Path(__file__).resolve().parents[2]


def test_two_devices_place_steer_hand_off_and_roll_back(tmp_path):
    out = tmp_path / "transcript.json"
    # A short folder: pytest's tmp_path is too long for a tmux socket path.
    run = Path(short_tmp.mkdtemp("mfpp-"))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("CS_WEB_MODE", "TMUX", "TMUX_PANE")
    }
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "placement_pair.py"),
                "--run-dir",
                str(run),
                "--json",
                str(out),
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=1500,
        )
    finally:
        shutil.rmtree(run, ignore_errors=True)
    steps = json.loads(out.read_text()) if out.exists() else []
    failed = [s for s in steps if not s["ok"]]
    assert proc.returncode == 0 and steps and not failed, (
        proc.stdout[-6000:] + proc.stderr[-3000:]
    )
    names = [s["step"] for s in steps]
    for want in (
        "1.",
        "2.",
        "3.",
        "4a.",
        "4b.",
        "4c.",
        "4d.",
        "4e.",
        "4f.",
        "4g.",
        "4h.",
        "5.",
    ):
        assert any(n.startswith(want) for n in names), names
