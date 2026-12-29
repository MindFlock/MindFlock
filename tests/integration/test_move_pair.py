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

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = [
    # Real waits (a stopped computer is given a minute): on a busy machine a
    # group can pass the 300 s CI gives a test.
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
#: The cases, in groups that need nothing from each other: each its own pair
#: of computers, so they can run side by side. → (cases, checks it makes)
GROUPS = [
    (("idle", "working", "cancel"), 6),
    (("stopped",), 3),
    (("stopped-late",), 3),
    (("back-stopped",), 3),
    (("twice",), 5),
    (("two", "asking"), 5),
    (("asleep",), 3),
    pytest.param(
        ("cut",),
        2,
        marks=pytest.mark.xfail(
            reason="found 2026-12-28: woken after the link went mid-move, the "
            "mac-mini drops its copy's row but its agent keeps running for "
            "minutes (the copy's launch outruns the close); not fixed yet",
            strict=False,
        ),
    ),
    (("noproject", "gone-home"), 4),
    (("conversation", "reopen"), 3),
]


@pytest.mark.parametrize(
    "cases, checks", GROUPS, ids=lambda v: str(v[0]) if isinstance(v, tuple) else ""
)
def test_move_and_bring_back(tmp_path, cases, checks):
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
                "--only",
                ",".join(cases),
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
    names = [s["step"] for s in steps]
    for want in ("linked",) + cases:
        assert any(n.startswith(want + ":") for n in names), names
    assert len(steps) == checks, names


#: An older MindFlock checkout with its own .venv (a clone of tag v0.24.2:
#: ``git clone -b v0.24.2 … && uv sync --group web``), to move sessions
#: between two versions the way a person upgrades one computer first.
OLD = os.environ.get("MINDFLOCK_OLD_CHECKOUT", "")
MIXED = ("idle", "working", "cancel", "conversation", "asking")


@pytest.mark.skipif(
    not OLD or not Path(OLD, ".venv", "bin", "python").exists(),
    reason="MINDFLOCK_OLD_CHECKOUT names no older checkout with a .venv",
)
@pytest.mark.parametrize("side", ["--b-repo", "--a-repo"], ids=["to-old", "from-old"])
def test_move_between_versions(tmp_path, side):
    out = tmp_path / "transcript.json"
    run = Path(tempfile.mkdtemp(prefix="mfmx-", dir="/tmp"))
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
                "--only",
                ",".join(MIXED),
                side,
                OLD,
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
    versions = steps[0].get("versions") or {}
    assert len(set(versions.values())) == 2, versions  # two checkouts, really


def test_every_case_is_in_a_group():
    tree = ast.parse((ROOT / "scripts" / "qa" / "move_pair.py").read_text())
    node = next(
        n
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "CASES" for t in n.targets)
    )
    groups = [g.values[0] if hasattr(g, "values") else g[0] for g in GROUPS]
    assert sorted(ast.literal_eval(node.value)) == sorted(
        c for cases in groups for c in cases
    )
