"""Automatic starts that go to another computer with their route or ticket,
across REAL MindFlock servers over a faulty network (docs/placement.md).

Runs ``scripts/placement_carried.py``, one part per test (each starts its own
sealed servers on its own port): a lost answer, a lost request, a restart of
either computer, the other computer full, two computers sending to a third,
Move to and Bring back. What each step checks is in the script.

Linux (an address per device) and macOS (a port per device); needs tmux and
git; slow.
``MINDFLOCK_SKIP_E2E=1`` skips.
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

pytestmark = [
    pytest.mark.skipif(
        sys.platform not in ("linux", "darwin")
        or os.environ.get("MINDFLOCK_SKIP_E2E") == "1"
        or not shutil.which("tmux")
        or not shutil.which("git"),
        reason="needs Linux or macOS, tmux and git " "(MINDFLOCK_SKIP_E2E=1 skips)",
    ),
    # Up to ~4 min a part: CI's own limit is 5 min a test.
    pytest.mark.timeout(900),
]

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "part, steps",
    [
        ("routes", ["R%d." % n for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)]),
        ("tickets", ["T%d." % n for n in range(1, 10)]),
        ("three", ["W%d." % n for n in range(1, 6)]),
    ],
)
def test_starts_between_real_computers(tmp_path, part, steps):
    out = tmp_path / "transcript.json"
    # A short folder: pytest's tmp_path is too long for a tmux socket path.
    run = Path(short_tmp.mkdtemp("mfca-"))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("CS_WEB_MODE", "TMUX", "TMUX_PANE")
    }
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "placement_carried.py"),
                "--run-dir",
                str(run),
                "--part",
                part,
                "--json",
                str(out),
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=840,
        )
    finally:
        shutil.rmtree(run, ignore_errors=True)
    got = json.loads(out.read_text()) if out.exists() else []
    failed = [s for s in got if not s["ok"]]
    assert proc.returncode == 0 and got and not failed, (
        proc.stdout[-6000:] + proc.stderr[-3000:]
    )
    names = [s["step"] for s in got]
    for want in steps:
        assert any(n.startswith(want) for n in names), names
