"""A woken session's first queued prompt goes the moment its box is drawn,
not at the drain loop's next 5 s pass (1.6 s later in a real run: box drawn
5.37 s, typed 6.97 s after placing). The loop stays the one typer: a wake
watcher only reads the screen and kicks the loop awake, and every pass holds
one lock, so two passes never type the same prompt twice.

Invented session, recorded claude screens, never real tmux."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from backend.web.core import prompt_queue as pq
from backend.web.core import queue_driver as qd
from tests.unit.test_prompt_queue import drain, qfile  # noqa: F401
from tests.unit.test_queue_wake_ready import CLAUDE_EMPTY, CLAUDE_RESUMING


@pytest.fixture
def claude_d1(drain, monkeypatch):
    """d1 runs claude, reads idle, and was woken ``woke_ago`` seconds ago;
    ``screen[0]`` is what its pane shows."""
    server, sent = drain
    inst = server.ENGINE.instances["d1"]
    monkeypatch.setattr(inst, "Program", "claude")
    monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
    screen = [CLAUDE_RESUMING]
    monkeypatch.setattr(
        server._agent_io,
        "capture_screen",
        lambda n, colors=False, back=0: (screen[0], None),
    )
    server._QUEUE_STATE["d1"] = {
        "armed": True,
        "sent_at": 0.0,
        "rebooted_at": time.time() - 1.0,
        "idle_since": None,
    }
    monkeypatch.setattr(qd, "_KICK", {"loop": None, "event": None})
    monkeypatch.setattr(qd, "_WAKE_WATCHING", set())
    return server, sent, screen


# ---------------------------------------------------------------- one lock


def test_two_passes_at_once_never_type_the_same_prompt_twice(claude_d1, monkeypatch):
    server, sent, screen = claude_d1
    screen[0] = CLAUDE_EMPTY
    pq.enqueue("d1", "the queued words")
    inside, most = [0], [0]
    real_one = qd._drain_one_queue

    def slow_one(title):
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        time.sleep(0.2)  # both passes reach here together without the lock
        try:
            real_one(title)
        finally:
            inside[0] -= 1

    monkeypatch.setattr(qd, "_drain_one_queue", slow_one)
    go = threading.Barrier(2)

    def a_pass():
        go.wait()
        qd._drain_prompt_queues()

    passes = [threading.Thread(target=a_pass) for _ in range(2)]
    for t in passes:
        t.start()
    for t in passes:
        t.join(10)
    assert most[0] == 1  # one pass at a time
    assert sent == ["the queued words"]  # typed once
    assert pq.list_queue("d1") == []


def test_without_the_lock_the_same_two_passes_would_both_type_it(
    claude_d1, monkeypatch
):
    """What the lock is for: the same two passes, unlocked, read the same
    head item and both type it."""
    server, sent, screen = claude_d1
    screen[0] = CLAUDE_EMPTY
    pq.enqueue("d1", "the queued words")
    go = threading.Barrier(2)
    real_peek = pq.peek_next

    def peek_together(title):
        item = real_peek(title)
        go.wait(5)  # both passes hold the head item before either sends
        return item

    monkeypatch.setattr(qd._prompt_queue, "peek_next", peek_together)
    passes = [threading.Thread(target=qd._drain_pass) for _ in range(2)]
    for t in passes:
        t.start()
    for t in passes:
        t.join(10)
    assert sent == ["the queued words", "the queued words"]


# ---------------------------------------------------------------- the kick


def _until_cancelled(loop, task):
    try:
        loop.run_until_complete(task)
    except asyncio.CancelledError:
        pass


def _run_loop(monkeypatch, on_pass):
    """The real drain loop on its own thread, each pass → ``on_pass()`` →
    a stop function."""
    monkeypatch.setattr(qd._limit_holds, "restore", lambda: None)
    monkeypatch.setattr(qd, "_drain_prompt_queues", on_pass)
    loop = asyncio.new_event_loop()
    task = loop.create_task(qd._prompt_queue_drain_loop())
    runner = threading.Thread(target=_until_cancelled, args=(loop, task))
    runner.start()
    deadline = time.time() + 5
    while qd._KICK.get("loop") is None and time.time() < deadline:
        time.sleep(0.01)

    def stop():
        loop.call_soon_threadsafe(task.cancel)
        runner.join(5)
        loop.close()

    return stop


def test_a_kick_ends_the_loops_sleep(monkeypatch):
    monkeypatch.setattr(qd, "_KICK", {"loop": None, "event": None})
    passes = []
    stop = _run_loop(monkeypatch, lambda: passes.append(time.time()))
    try:
        time.sleep(0.3)
        assert len(passes) == 1  # the first pass; the loop now sleeps 5 s
        kicked = time.time()
        assert qd.kick() is True
        deadline = time.time() + 2
        while len(passes) < 2 and time.time() < deadline:
            time.sleep(0.01)
        assert len(passes) == 2
        assert passes[1] - kicked < 0.5
    finally:
        stop()
    assert qd._KICK == {"loop": None, "event": None}
    assert qd.kick() is False  # no loop: nothing to wake


def test_a_kick_during_a_pass_brings_one_more_pass_right_after(monkeypatch):
    monkeypatch.setattr(qd, "_KICK", {"loop": None, "event": None})
    passes = []

    def a_pass():
        passes.append(time.time())
        if len(passes) == 1:
            qd.kick()  # arrives while this pass runs
            time.sleep(0.2)

    stop = _run_loop(monkeypatch, a_pass)
    try:
        time.sleep(0.6)
    finally:
        stop()
    assert len(passes) == 2
    assert passes[1] - passes[0] < 0.5


# ---------------------------------------------------------------- the watcher


class _Clock:
    """Fake time for the watcher: ``sleep`` moves it on."""

    def __init__(self, start):
        self.now = start

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


def _watch(monkeypatch, server, screen_at, queued=True, typed_on_kick=True):
    """Run the watcher on a fake clock from the wake → the kick times
    (seconds after the wake)."""
    clock = _Clock(1_900_000_000.0)
    woke = clock.now
    server._QUEUE_STATE["d1"].update(rebooted_at=woke, sent_at=0.0)
    monkeypatch.setattr(qd.time, "time", clock.time)
    monkeypatch.setattr(
        server._agent_io,
        "capture_screen",
        lambda n, colors=False, back=0: (screen_at(clock.now - woke), None),
    )
    if queued:
        pq.enqueue("d1", "the queued words")
    kicks = []

    def kick():
        kicks.append(round(clock.now - woke, 2))
        if typed_on_kick:
            server._QUEUE_STATE["d1"]["sent_at"] = clock.now
        return True

    monkeypatch.setattr(qd, "kick", kick)
    qd._watch_wake("d1", sleep=clock.sleep)
    return kicks, round(clock.now - woke, 2)


def test_the_watcher_kicks_the_moment_the_box_is_drawn(claude_d1, monkeypatch):
    server, sent, screen = claude_d1
    kicks, ended = _watch(
        monkeypatch,
        server,
        lambda t: CLAUDE_EMPTY if t >= 1.3 else CLAUDE_RESUMING,
    )
    assert kicks == [1.4]  # the first read after the box: one poll at most
    assert ended == 1.6  # it sees the prompt typed at its next read, and stops
    assert sent == []  # the watcher never types


def test_the_watcher_waits_for_this_runs_box_not_the_replayed_one(
    claude_d1, monkeypatch
):
    """A relaunch prints the last run's output, its empty box included,
    above a divider: that box is no sign this run's CLI is up (a stub agent
    was typed into while it started, before this was read)."""
    from tests.unit.test_queue_wake_ready import _relaunched

    server, sent, screen = claude_d1
    kicks, ended = _watch(
        monkeypatch,
        server,
        lambda t: _relaunched(CLAUDE_EMPTY, CLAUDE_EMPTY if t >= 0.9 else ""),
    )
    assert kicks == [1.0]


def test_the_watcher_kicks_again_while_the_pass_has_not_typed_it(
    claude_d1, monkeypatch
):
    """A pass that found the agent not idle yet: kicked again a second
    later, never faster, and only inside the boot grace."""
    server, sent, screen = claude_d1
    kicks, ended = _watch(
        monkeypatch, server, lambda t: CLAUDE_EMPTY, typed_on_kick=False
    )
    assert kicks[:3] == [0.0, 1.0, 2.0]
    assert all(b - a >= qd._WAKE_REKICK - 1e-6 for a, b in zip(kicks, kicks[1:]))
    assert ended >= qd._QUEUE_BOOT_GRACE
    assert max(kicks) < qd._QUEUE_BOOT_GRACE


def test_the_watcher_never_kicks_for_a_box_that_is_not_drawn(claude_d1, monkeypatch):
    server, sent, screen = claude_d1
    kicks, ended = _watch(monkeypatch, server, lambda t: CLAUDE_RESUMING)
    assert kicks == []
    assert ended >= qd._QUEUE_BOOT_GRACE  # gave up with the grace: the 5 s pass


def test_the_watcher_waits_for_a_prompt_to_be_queued(claude_d1, monkeypatch):
    """A wake comes before its words reach the queue (/send wakes, then
    queues): a drawn box with nothing queued kicks nothing."""
    server, sent, screen = claude_d1
    kicks, ended = _watch(monkeypatch, server, lambda t: CLAUDE_EMPTY, queued=False)
    assert kicks == []


def test_one_watcher_a_session_and_none_without_a_loop(claude_d1, monkeypatch):
    server, sent, screen = claude_d1
    started = []
    monkeypatch.setattr(qd, "_start_thread", lambda fn, *a: started.append(a))
    assert qd.watch_wake("d1") is False  # no loop runs
    monkeypatch.setattr(qd, "_KICK", {"loop": object(), "event": object()})
    assert qd.watch_wake("d1") is True
    assert qd.watch_wake("d1") is False  # one already watches it
    assert started == [("d1",)]


def test_every_wake_starts_a_watcher(claude_d1, monkeypatch, tmp_path):
    """A sleeper woken (core.sleep.woke), a relaunch by the queue, and a
    launch by another path (note_launched) all start one."""
    server, sent, screen = claude_d1
    watched = []
    monkeypatch.setattr(qd, "watch_wake", lambda t: watched.append(t) or True)
    qd.note_launched("d1")
    from backend.web.core import sleep as sl

    monkeypatch.setattr(sl, "_load", lambda: {"d1": {"since": 1.0}})

    class _Txn:
        def __enter__(self):
            return {"d1": {"since": 1.0}}

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(sl._STORE, "transaction", lambda: _Txn())
    monkeypatch.setattr(sl, "_announce", lambda *a: None)
    sl.woke("d1")
    assert watched == ["d1", "d1"]


# ---------------------------------------------------------------- end to end


def test_a_woken_claude_is_typed_into_soon_after_its_box_not_at_the_next_pass(
    claude_d1, monkeypatch
):
    """The real loop, the real watcher thread, the real lock: the box is
    drawn 0.5 s after the wake and the prompt is typed within a second of
    it, though the loop's next timed pass is 5 s away."""
    server, sent, screen = claude_d1
    monkeypatch.setattr(qd._limit_holds, "restore", lambda: None)
    monkeypatch.setattr(qd, "_WAKE_WATCH_POLL", 0.05)
    server._QUEUE_STATE["d1"].update(rebooted_at=time.time(), sent_at=0.0)
    pq.enqueue("d1", "the queued words")
    typed_at = []
    real_send = server._send_to_agent
    monkeypatch.setattr(
        server,
        "_send_to_agent",
        lambda name, text, submit=True: typed_at.append(time.time())
        or real_send(name, text, submit),
    )
    loop = asyncio.new_event_loop()
    task = loop.create_task(qd._prompt_queue_drain_loop())
    runner = threading.Thread(target=_until_cancelled, args=(loop, task))
    runner.start()
    try:
        deadline = time.time() + 5
        while qd._KICK.get("loop") is None and time.time() < deadline:
            time.sleep(0.01)
        time.sleep(0.3)  # the first pass ran: box not drawn, nothing typed
        assert sent == []
        woke = time.time()
        server._QUEUE_STATE["d1"].update(rebooted_at=woke, sent_at=0.0)
        assert qd.watch_wake("d1") is True
        time.sleep(0.5)
        drawn = time.time()
        screen[0] = CLAUDE_EMPTY
        deadline = time.time() + 4
        while not sent and time.time() < deadline:
            time.sleep(0.02)
    finally:
        loop.call_soon_threadsafe(task.cancel)
        runner.join(10)
        loop.close()
    assert sent == ["the queued words"]
    assert typed_at[0] - drawn < 1.0
