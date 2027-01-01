"""Updating a real 0.24.0 install to this checkout, going back and forward
again, and a 0.24 computer paired with a 1.0 one (docs/development.md
"Update rehearsal", docs/moving-to-1.0.md).

Runs ``scripts/update_rehearsal.py``, one part per test, each in its own
scratch homes on its own port: ``home`` (update a full 0.24 home, compare
everything, nothing starts by itself), ``back`` (1.0 → 0.24 → 1.0 on one
home) and ``mixed`` (0.24 and 1.0 computers paired both ways). What each step
checks is in the script.

Linux only (127.0.0.x aliases); needs git, tmux, uv and the ``v0.24.0`` tag
(a shallow clone has none: the test then skips and says so); slow.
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

ROOT = Path(__file__).resolve().parents[2]
OLD_TAG = "v0.24.0"


def _has_old_tag() -> bool:
    try:
        return (
            subprocess.run(
                ["git", "rev-parse", "--verify", "-q", OLD_TAG + "^{commit}"],
                cwd=str(ROOT),
                capture_output=True,
                timeout=30,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


pytestmark = [
    pytest.mark.skipif(
        sys.platform != "linux"
        or os.environ.get("MINDFLOCK_SKIP_E2E") == "1"
        or not shutil.which("tmux")
        or not shutil.which("git")
        or not shutil.which("uv"),
        reason="needs Linux loopback aliases, git, tmux and uv "
        "(MINDFLOCK_SKIP_E2E=1 skips)",
    ),
    pytest.mark.skipif(
        shutil.which("git") is not None and not _has_old_tag(),
        reason="the %s tag is not in this clone (a shallow clone?): "
        "`git fetch --tags` to run the update rehearsal" % OLD_TAG,
    ),
    pytest.mark.timeout(900),
]


@pytest.mark.parametrize(
    "part, steps",
    [
        (
            "home",
            [
                "after: sessions kept",
                "after: templates and schedules kept, none ran",
                "the schedule due during the update ran exactly once",
                "no existing session's agent was started again",
                "nothing was typed into any agent",
                "every private (0600) file is still 0600",
                "control:",
            ],
        ),
        ("back", ["back on 0.24: sessions kept", "on 1.0 again", "0.24's first save"]),
        ("mixed", ["kept pairing", "new pairing", "placement:", "move "]),
    ],
)
def test_update_rehearsal(tmp_path, part, steps):
    out = tmp_path / "transcript.json"
    # A short folder: pytest's tmp_path is too long for a tmux socket path.
    run = Path(short_tmp.mkdtemp("mfup-"))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("CS_WEB_MODE", "TMUX", "TMUX_PANE")
    }
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "update_rehearsal.py"),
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
        assert any(want in n for n in names), (want, names)
