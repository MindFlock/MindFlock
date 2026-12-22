"""Closing a PTY waits for its child, not for a fixed tenth of a second.

``ptyprocess.close`` sleeps ``delayafterclose`` (0.1s) after closing the
master whether or not the child has gone; it was 38% of a Delete. PtyFile
closes the master, waits for the hangup to take the child in short steps,
and escalates as before only if it is still there.
"""

import os
import sys
import time

import pytest

from backend import cmd as cmd_pkg
from backend.session.tmux import pty as tmux_pty

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX PTYs")


def _spawn(argv):
    handle, err = tmux_pty.Pty().start(cmd_pkg.Cmd(args=argv))
    assert err is None, err
    return handle


def test_close_does_not_wait_out_a_fixed_delay():
    # `cat` on a PTY exits on the hangup the close delivers, like a tmux client.
    took = []
    for _ in range(3):
        handle = _spawn(["cat"])
        proc = handle._proc
        time.sleep(0.05)
        t0 = time.monotonic()
        handle.close()
        took.append(time.monotonic() - t0)
        assert not proc.isalive()
        assert proc.closed and handle.closed
    assert min(took) < 0.08, took


def test_close_still_kills_a_child_that_ignores_the_hangup():
    code = "import signal, time; signal.signal(signal.SIGHUP, signal.SIG_IGN); signal.signal(signal.SIGINT, signal.SIG_IGN); print('up', flush=True); time.sleep(60)"
    handle = _spawn([sys.executable, "-c", code])
    proc = handle._proc
    assert b"up" in handle.read(64)
    handle.close()
    assert not proc.isalive()
    handle.close()  # twice is fine


def test_close_of_a_child_already_gone():
    handle = _spawn(["true"])
    proc = handle._proc
    deadline = time.monotonic() + 5
    while proc.isalive() and time.monotonic() < deadline:
        time.sleep(0.01)
    handle.close()
    assert handle.closed
