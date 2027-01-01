"""A path or a picture pasted for a session on the other computer, between
two REAL MindFlock servers on this one machine (core.paste_paths).

Runs ``scripts/qa/paste_pair.py``: two sealed preview sandboxes as laptop
and mac-mini (scripts/qa/move_pair.py's pair, on 127.0.0.1, so it runs on
macOS too), linked as two computers of one person. The owner's case — the
laptop's own shared file, its path pasted for an agent on the mac-mini —
then a file named in a sentence, a pasted picture, a secret / a folder / a
missing path, the other way round (the mac-mini's shared file for a session
on the laptop), and the mac-mini stopped.

With ``MINDFLOCK_OLD_CHECKOUT`` (a v0.24.2 tree with its own .venv, or
plain: ``git archive v0.24.2``) the mac-mini runs that older MindFlock: the
file still arrives over its inbox transfer.

Needs tmux and git; about a minute. ``MINDFLOCK_SKIP_E2E=1`` skips.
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
    pytest.mark.timeout(600),
    pytest.mark.skipif(
        sys.platform == "win32"
        or os.environ.get("MINDFLOCK_SKIP_E2E") == "1"
        or not shutil.which("tmux")
        or not shutil.which("git"),
        reason="needs tmux and git (MINDFLOCK_SKIP_E2E=1 skips)",
    ),
]

ROOT = Path(__file__).resolve().parents[2]
CHECKS = 16
OLD = os.environ.get("MINDFLOCK_OLD_CHECKOUT", "")


def _run(tmp_path: Path, *extra: str) -> list:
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
                str(ROOT / "scripts" / "qa" / "paste_pair.py"),
                "--run-dir",
                str(run),
                "--json",
                str(out),
                *extra,
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=560,
        )
    finally:
        shutil.rmtree(run, ignore_errors=True)
    steps = json.loads(out.read_text()) if out.exists() else []
    failed = [s for s in steps if not s["ok"]]
    assert proc.returncode == 0 and steps and not failed, (
        proc.stdout[-6000:] + proc.stderr[-3000:]
    )
    assert len(steps) == CHECKS, [s["step"] for s in steps]
    return steps


def test_paste_for_the_other_computer(tmp_path):
    steps = _run(tmp_path)
    linked = steps[0]
    assert linked["v1_route"] == {"laptop": 200, "mac-mini": 200}


@pytest.mark.skipif(
    not OLD or not Path(OLD, "backend", "web", "server.py").exists(),
    reason="MINDFLOCK_OLD_CHECKOUT names no older checkout",
)
def test_paste_for_a_computer_on_0_24_2(tmp_path):
    steps = _run(tmp_path, "--b-repo", OLD)
    # The mac-mini really runs the old MindFlock (a v1 route is 404 there).
    assert steps[0]["v1_route"] == {"laptop": 200, "mac-mini": 404}
