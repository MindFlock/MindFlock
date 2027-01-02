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
commits, edit and file, and lose nothing when a move fails. A project with
no remote (``noremote``) travels as a bundle both ways and must come back
into its own repository, on a new branch ``<branch>-back``, in a new folder
beside the one it left from; that folder and its branch are not changed.

Needs tmux and git; slow (two servers, real sessions, about six minutes).
``MINDFLOCK_SKIP_E2E=1`` skips. Windows: no tmux, skipped.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from tests import short_tmp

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


def _start_of(pid: int) -> str:
    """When ``pid`` started ("" when it is gone): with the pid, which
    process it is, so a recycled pid is never signalled."""
    out = subprocess.run(
        ["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True
    )
    return out.stdout.strip()


def _started_in(run: Path) -> dict:
    """Every process of this user the run started → ``{pid: start}``: one
    whose command line names the run folder (a tmux server's ``-S`` socket,
    the stub ``claude`` script) or whose working folder is in it (the two
    servers), and everything descended from one of those — every sandbox
    lives in the run folder."""
    marks = tuple({str(run), os.path.realpath(str(run))})

    def ours(text: str) -> bool:
        return any(m in text for m in marks)

    parent: dict = {}
    seeds: set = set()
    out = subprocess.run(
        ["ps", "-axww", "-o", "pid=,ppid=,command="], capture_output=True, text=True
    ).stdout
    for line in out.splitlines():
        bits = line.split(None, 2)
        if len(bits) < 2 or not bits[0].isdigit() or not bits[1].isdigit():
            continue
        pid = int(bits[0])
        parent[pid] = int(bits[1])
        if len(bits) == 3 and ours(bits[2]):
            seeds.add(pid)
    if sys.platform.startswith("linux"):
        for pid in parent:
            try:
                if ours(os.readlink("/proc/%d/cwd" % pid)):
                    seeds.add(pid)
            except OSError:
                pass
    else:
        cwd = subprocess.run(
            ["lsof", "-nP", "-a", "-u", str(os.getuid()), "-d", "cwd", "-Fpn"],
            capture_output=True,
            text=True,
        ).stdout
        pid = 0
        for line in cwd.splitlines():
            if line.startswith("p") and line[1:].isdigit():
                pid = int(line[1:])
            elif line.startswith("n") and pid and ours(line[1:]):
                seeds.add(pid)
    found = set(seeds)
    grew = True
    while grew:
        kids = {p for p, pp in parent.items() if pp in found and p not in found}
        found |= kids
        grew = bool(kids)
    found.discard(os.getpid())
    starts = {pid: _start_of(pid) for pid in found}
    return {pid: s for pid, s in starts.items() if s}


def _end_what_it_started(run: Path) -> dict:
    """End, by pid, every process the run started that is still running
    (SIGTERM, then SIGKILL; each only while it is still that process) →
    what is still running after that (none, or the test fails)."""
    found = _started_in(run)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid, start in found.items():
            if _start_of(pid) == start:
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and any(
            _start_of(p) == s for p, s in found.items()
        ):
            time.sleep(0.2)
    return _started_in(run)


#: The cases, in groups that need nothing from each other: each its own pair
#: of computers, so they can run side by side. → (cases, checks it makes)
GROUPS = [
    (("idle", "working", "cancel"), 6),
    (("stopped",), 3),
    (("stopped-late",), 3),
    (("back-stopped",), 3),
    (("sent-stopped",), 4),
    (("twice",), 5),
    (("two", "asking"), 5),
    (("asleep",), 3),
    (("cut",), 2),
    (("noproject", "gone-home"), 4),
    (("conversation", "reopen"), 3),
    (("noremote",), 3),
    (("same-name",), 5),
]


@pytest.mark.parametrize(
    "cases, checks", GROUPS, ids=lambda v: str(v[0]) if isinstance(v, tuple) else ""
)
def test_move_and_bring_back(tmp_path, cases, checks):
    out = tmp_path / "transcript.json"
    # A short folder: pytest's tmp_path is too long for a tmux socket path.
    run = Path(short_tmp.mkdtemp("mfmp-"))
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
        still = _end_what_it_started(run)
        shutil.rmtree(run, ignore_errors=True)
    assert not still, "the run left processes running: %r" % still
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
    run = Path(short_tmp.mkdtemp("mfmx-"))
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
        still = _end_what_it_started(run)
        shutil.rmtree(run, ignore_errors=True)
    assert not still, "the run left processes running: %r" % still
    steps = json.loads(out.read_text()) if out.exists() else []
    failed = [s for s in steps if not s["ok"]]
    assert proc.returncode == 0 and steps and not failed, (
        proc.stdout[-6000:] + proc.stderr[-3000:]
    )
    versions = steps[0].get("versions") or {}
    assert len(set(versions.values())) == 2, versions  # two checkouts, really


def test_the_teardown_ends_every_process_naming_its_run_folder():
    """The teardown's own check: a process whose working folder is in the
    run folder, one whose command line names it, and what that one started
    are found and ended by pid; a process that is none of these is never
    touched."""
    run = Path(short_tmp.mkdtemp("mfmp-"))
    other = subprocess.Popen(["sleep", "60"])
    # Like a server (its working folder in the run) and a stub agent (its
    # script in the run), and what one of them started.
    in_cwd = subprocess.Popen(["sleep", "60"], cwd=str(run))
    named = subprocess.Popen(
        ["sh", "-c", "sleep 60 & wait", str(run / "bin" / "claude")]
    )
    time.sleep(0.5)
    kid = [
        p
        for p, pp in (
            map(int, ln.split())
            for ln in subprocess.run(
                ["ps", "-axo", "pid=,ppid="], capture_output=True, text=True
            ).stdout.splitlines()
        )
        if pp == named.pid
    ]
    try:
        assert set(_started_in(run)) == {in_cwd.pid, named.pid, *kid}, kid
        assert _end_what_it_started(run) == {}
        assert in_cwd.wait(10) is not None and named.wait(10) is not None
        assert other.poll() is None  # never one that isn't the run's
    finally:
        for p in (in_cwd, named, other):
            if p.poll() is None:
                p.kill()
            p.wait(10)
        shutil.rmtree(run, ignore_errors=True)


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
