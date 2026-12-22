"""Terminal output backpressure (core.terminal.start_pty_reader): a client
that does not read cannot grow the server's queue past OUT_Q_HIGH; the PTY is
left unread until the queue drains, and every byte still arrives, in order."""

from __future__ import annotations

import asyncio
import os
import sys
import threading

import pytest

from backend.web.core import terminal

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX fd path")


class _Fd:
    def __init__(self, fd):
        self.fd = fd


def _payload(n_bytes: int) -> bytes:
    # Numbered lines: any loss or reordering changes the bytes.
    out, i = [], 0
    size = 0
    while size < n_bytes:
        line = b"%09d\n" % i
        out.append(line)
        size += len(line)
        i += 1
    return b"".join(out)


def _writer(fd, data, done):
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view[:4096]) :]
    except OSError:  # the reading end closed (a test that stops early)
        pass
    finally:
        os.close(fd)
        done.set()


async def _settle(pred, timeout=5.0):
    for _ in range(int(timeout / 0.01)):
        if pred():
            return True
        await asyncio.sleep(0.01)
    return False


async def test_a_sink_that_never_reads_stays_under_the_cap_and_loses_nothing(
    monkeypatch,
):
    monkeypatch.setattr(terminal, "OUT_Q_HIGH", 8)
    monkeypatch.setattr(terminal, "OUT_Q_LOW", 2)
    monkeypatch.setattr(terminal, "OUT_Q_RECHECK_S", 0.005)
    loop = asyncio.get_running_loop()
    r, w = os.pipe()
    data = _payload(3 * 1024 * 1024)
    done = threading.Event()
    threading.Thread(target=_writer, args=(w, data, done), daemon=True).start()
    q: "asyncio.Queue" = asyncio.Queue()
    stop = terminal.start_pty_reader(loop, _Fd(r), q)
    try:
        # Nobody reads the queue: it fills to the cap and the reader pauses.
        assert await _settle(lambda: q.qsize() >= 8)
        high = 0
        for _ in range(30):
            await asyncio.sleep(0.01)
            high = max(high, q.qsize())
        assert high == 8
        assert not done.is_set()  # the producer is blocked, not buffered here
        # The sink wakes up: everything arrives, in order, then the end mark.
        got = []
        peak = 0
        while True:
            item = await asyncio.wait_for(q.get(), 10)
            if item is None:
                break
            got.append(item)
            peak = max(peak, q.qsize())
        assert b"".join(got) == data
        assert peak <= 8
        assert done.is_set()
    finally:
        stop()
        os.close(r)


async def test_a_reader_that_keeps_up_is_never_paused(monkeypatch):
    monkeypatch.setattr(terminal, "OUT_Q_HIGH", 8)
    monkeypatch.setattr(terminal, "OUT_Q_LOW", 2)
    loop = asyncio.get_running_loop()
    r, w = os.pipe()
    data = _payload(512 * 1024)
    done = threading.Event()
    threading.Thread(target=_writer, args=(w, data, done), daemon=True).start()
    q: "asyncio.Queue" = asyncio.Queue()
    stop = terminal.start_pty_reader(loop, _Fd(r), q)
    try:
        got = []
        while True:
            item = await asyncio.wait_for(q.get(), 10)
            if item is None:
                break
            got.append(item)
        assert b"".join(got) == data
    finally:
        stop()
        os.close(r)


async def test_stop_while_paused_cancels_the_recheck_and_reads_no_more(monkeypatch):
    monkeypatch.setattr(terminal, "OUT_Q_HIGH", 4)
    monkeypatch.setattr(terminal, "OUT_Q_LOW", 1)
    monkeypatch.setattr(terminal, "OUT_Q_RECHECK_S", 0.005)
    loop = asyncio.get_running_loop()
    r, w = os.pipe()
    done = threading.Event()
    threading.Thread(
        target=_writer, args=(w, _payload(2 * 1024 * 1024), done), daemon=True
    ).start()
    q: "asyncio.Queue" = asyncio.Queue()
    stop = terminal.start_pty_reader(loop, _Fd(r), q)
    try:
        assert await _settle(lambda: q.qsize() >= 4)
        stop()
        while not q.empty():  # drained after the stop: must not resume
            q.get_nowait()
        await asyncio.sleep(0.05)
        assert q.empty()
    finally:
        os.close(r)  # the writer thread ends on EPIPE
        done.wait(5)


def test_the_cap_is_a_few_megabytes_at_most():
    assert terminal.OUT_Q_LOW < terminal.OUT_Q_HIGH
    assert terminal.OUT_Q_HIGH * 65536 <= 8 * 1024 * 1024
