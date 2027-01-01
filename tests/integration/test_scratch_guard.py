"""mfpreview.guard: a scratch MindFlock ends with the process that started it,
even when that process is killed (SIGKILL) before its own stop() runs.

Every test runs a real owner process and its own tmux server on a socket of
its own under the short temp root (tests/short_tmp; never the default server)."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests import short_tmp

REPO = Path(__file__).resolve().parents[2]
TMUX = shutil.which("tmux")

pytestmark = pytest.mark.skipif(TMUX is None, reason="needs tmux")

OWNER = r"""
import json, os, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from mfpreview.guard import Guard

sock, scratch, tmux, pid_file, how = sys.argv[2:7]
g = Guard(sock, dirs=[scratch], preview_id="guardtest%d" % os.getpid(), tmux=tmux)
server = subprocess.Popen(["sleep", "600"], start_new_session=True)
g.watch(server.pid)
subprocess.run([tmux, "-S", sock, "new-session", "-d", "-s", "t", "sleep 600"],
               check=True, env={"PATH": os.environ["PATH"], "HOME": scratch})
# Python, not /bin/sleep: macOS shows no environment of its own binaries
# to ps -E, so a tagged /bin/sleep could not be found by its tag.
tagged = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(600)"], start_new_session=True,
    env={"PATH": os.environ["PATH"], "MFPREVIEW_ID": "guardtest%d" % os.getpid()},
)
with open(pid_file, "w") as f:
    json.dump({"server": server.pid, "tagged": tagged.pid}, f)
if how == "done":
    g.done()
    sys.exit(0)
time.sleep(600)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _tmux_up(sock: str) -> bool:
    return (
        subprocess.run(
            [TMUX, "-S", sock, "has-session"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
        == 0
    )


@pytest.fixture()
def world():
    root = Path(short_tmp.mkdtemp("mfg-"))
    scratch = root / "scratch"
    scratch.mkdir()
    sock = str(root / "sock")
    pids = root / "pids.json"
    yield root, scratch, sock, pids
    # Whatever a failed test left: by its own socket and pids only.
    subprocess.run(
        [TMUX, "-S", sock, "kill-server"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if pids.exists():
        for pid in json.loads(pids.read_text()).values():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    shutil.rmtree(root, ignore_errors=True)


def _owner(world, how):
    root, scratch, sock, pids = world
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            OWNER,
            str(REPO / "scripts"),
            sock,
            str(scratch),
            TMUX,
            str(pids),
            how,
        ]
    )
    deadline = time.time() + 20
    while not pids.exists() or not pids.read_text().strip():
        assert time.time() < deadline, "the owner never started its processes"
        assert proc.poll() is None or how == "done", "the owner exited early"
        time.sleep(0.1)
    time.sleep(0.2)
    return proc, json.loads(pids.read_text())


def test_a_killed_owner_leaves_nothing_behind(world):
    root, scratch, sock, _ = world
    owner, pids = _owner(world, "kill")
    assert _tmux_up(sock) and _alive(pids["server"]) and _alive(pids["tagged"])
    os.kill(owner.pid, signal.SIGKILL)
    owner.wait()
    deadline = time.time() + 20
    while time.time() < deadline:
        left = {
            "server": _alive(pids["server"]),
            "tagged": _alive(pids["tagged"]),
            "tmux": _tmux_up(sock),
            "scratch": scratch.exists(),
        }
        if not any(left.values()):
            break
        time.sleep(0.2)
    assert not any(left.values()), left


def test_an_owner_that_stopped_itself_is_left_alone(world):
    """done(): the owner's stop() did the work; the guard touches nothing."""
    root, scratch, sock, _ = world
    owner, pids = _owner(world, "done")
    owner.wait(timeout=20)
    time.sleep(2)
    assert scratch.exists()
    assert _tmux_up(sock)
    assert _alive(pids["server"]) and _alive(pids["tagged"])
