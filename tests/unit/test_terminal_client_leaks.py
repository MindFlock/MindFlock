"""No tmux attach client outlives its terminal socket (core.terminal_ws).

A server up 13 days held 27 ``tmux attach-session`` children for 6 open
connections. Every client a socket takes is tracked from spawn to reap; a
handler that ends without detaching its client — an error before its
``try``, a teardown step that raised — has it reaped when the handler's
task finishes; ``sweep`` catches one whose websocket disconnected under a
stuck handler; and the counts are on ``GET /api/system/memory``."""

from __future__ import annotations

import asyncio
import threading
import time
import types

import pytest

from backend.web import server
from backend.web.core import ownership
from backend.web.core import terminal_ws as tw

from tests.unit.test_terminal_attach_off_loop import (  # noqa: F401 — fixtures
    _FakeProc,
    _within,
    one_loop,
    spawner,
)


@pytest.fixture(autouse=True)
def clean_registry(monkeypatch):
    monkeypatch.setattr(tw, "_CLIENTS", {})
    monkeypatch.setattr(tw, "_COUNTS", {"attached": 0, "late": 0, "swept": 0})


def _settled(pred, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


@pytest.mark.parametrize("pane", ["terminal", "shell"])
def test_fifty_sockets_opened_and_closed_leave_no_client(spawner, one_loop, pane):
    spawner["release"].set()
    for i in range(50):
        with one_loop.websocket_connect("/api/instances/w/" + pane) as ws:
            assert _within(ws.receive_text)  # attached
            if i % 2:
                ws.close()  # a clean close; the others just drop
    assert len(spawner["procs"]) == 50
    assert _settled(lambda: all(p.terminated.is_set() for p in spawner["procs"]))
    assert _settled(lambda: tw.stats(os_count=False)["clients"] == 0)
    st = tw.stats(os_count=False)
    assert (st["sockets"], st["attached"]) == (0, 50)
    assert (st["reaped_late"], st["swept"]) == (0, 0)  # each by its own handler


def test_an_open_socket_counts_as_one_socket_and_one_client(spawner, one_loop):
    spawner["release"].set()
    with one_loop.websocket_connect("/api/instances/w/terminal") as ws:
        assert _within(ws.receive_text)
        st = tw.stats(os_count=False)
        assert (st["sockets"], st["clients"]) == (1, 1)
    assert _settled(lambda: tw.stats(os_count=False)["clients"] == 0)


@pytest.mark.parametrize("pane", ["terminal", "shell"])
def test_a_teardown_step_that_raises_still_detaches_the_client(
    spawner, one_loop, monkeypatch, pane
):
    """ownership.detach writes a file: when it raised, everything after it in
    the handler's ``finally`` — the detach of the tmux client — was skipped."""

    def boom(conn):
        raise OSError("disk full")

    monkeypatch.setattr(ownership, "detach", boom)
    spawner["release"].set()
    try:
        with one_loop.websocket_connect("/api/instances/w/" + pane) as ws:
            assert _within(ws.receive_text)
    except Exception:  # noqa: BLE001 — the shell handler lets it out
        pass
    assert spawner["procs"][0].terminated.wait(5)
    assert _settled(lambda: tw.stats(os_count=False)["clients"] == 0)


@pytest.mark.parametrize("pane", ["terminal", "shell"])
def test_a_handler_that_fails_before_its_try_still_detaches_the_client(
    spawner, one_loop, monkeypatch, pane
):
    """Between the attach and the handler's ``try`` there is setup that can
    raise (the ownership registry): the client was left attached for good."""

    def boom(*a, **k):
        raise RuntimeError("ownership store broken")

    monkeypatch.setattr(ownership, "attach", boom)
    spawner["release"].set()
    try:
        with one_loop.websocket_connect("/api/instances/w/" + pane) as ws:
            _within(ws.receive_text)
    except Exception:  # noqa: BLE001 — the socket dies with the handler
        pass
    assert _settled(lambda: bool(spawner["procs"]))
    assert spawner["procs"][0].terminated.wait(5)
    assert _settled(lambda: tw.stats(os_count=False)["clients"] == 0)
    assert tw.stats(os_count=False)["reaped_late"] == 1


def test_system_memory_reports_the_terminal_counts(one_loop, monkeypatch):
    monkeypatch.setattr(tw, "_attach_children", lambda: 3)
    body = one_loop.get("/api/system/memory").json()
    assert body["terminals"] == {
        "sockets": 0,
        "clients": 0,
        "attach_children": 3,
        "untracked": 3,
        "attached": 0,
        "reaped_late": 0,
        "swept": 0,
    }


# ---- the sweep ---------------------------------------------------------------- #


def _tracked(task=None, ws=None, since=None):
    proc = _FakeProc()
    tw._track(proc)
    entry = tw._CLIENTS[id(proc)]
    entry["task"], entry["ws"] = task, ws
    if since is not None:
        entry["since"] = since
    return proc


def _state(name):
    return types.SimpleNamespace(name=name)


def test_sweep_reaps_a_client_whose_handler_is_done_on_the_second_pass():
    done = types.SimpleNamespace(done=lambda: True)
    live = types.SimpleNamespace(done=lambda: False)
    gone, kept = _tracked(task=done), _tracked(task=live)
    assert tw.sweep() == 0  # one pass is not enough: it may be mid-teardown
    assert tw.sweep() == 1
    assert gone.terminated.wait(5) and not kept.terminated.is_set()
    st = tw.stats(os_count=False)
    assert (st["clients"], st["sockets"], st["swept"]) == (1, 1, 1)


def test_sweep_reaps_a_client_whose_websocket_disconnected_under_a_stuck_handler():
    live = types.SimpleNamespace(done=lambda: False)
    ws = types.SimpleNamespace(
        client_state=_state("DISCONNECTED"), application_state=_state("CONNECTED")
    )
    open_ws = types.SimpleNamespace(
        client_state=_state("CONNECTED"), application_state=_state("CONNECTED")
    )
    stuck, fine = _tracked(task=live, ws=ws), _tracked(task=live, ws=open_ws)
    tw.sweep()
    assert tw.sweep() == 1
    assert stuck.terminated.wait(5) and not fine.terminated.is_set()


def test_sweep_forgives_a_socket_that_reads_connected_again():
    live = types.SimpleNamespace(done=lambda: False)
    ws = types.SimpleNamespace(
        client_state=_state("DISCONNECTED"), application_state=_state("CONNECTED")
    )
    proc = _tracked(task=live, ws=ws)
    tw.sweep()
    ws.client_state = _state("CONNECTED")
    assert tw.sweep() == 0 and tw.sweep() == 0
    assert not proc.terminated.is_set()


def test_sweep_reaps_a_client_no_handler_ever_took():
    fresh = _tracked()
    stray = _tracked(since=time.time() - 10 * tw.ATTACH_TIMEOUT_S)
    tw.sweep()
    assert tw.sweep() == 1
    assert stray.terminated.wait(5) and not fresh.terminated.is_set()


def test_a_reaped_client_is_untracked_at_once_and_never_reaped_twice():
    proc = _tracked(task=types.SimpleNamespace(done=lambda: True))
    tw.reap(proc)
    assert tw.stats(os_count=False)["clients"] == 0
    assert tw.sweep() == 0 and tw.sweep() == 0
    assert proc.terminated.wait(5)


def test_the_late_reap_waits_for_the_handlers_writer():
    """The handler's PtyWriter registers itself with its client, so a reap
    that the handler did not ask for still closes the fd after the writer."""

    async def handler():
        proc = await tw.attach_off_loop(_FakeProc, owned=True)
        writer = tw.PtyWriter(proc)
        assert tw._CLIENTS[id(proc)]["writer"] is writer
        return proc  # ...and ends without detaching it

    proc = asyncio.run(handler())
    assert proc.terminated.wait(5) and proc.closed.wait(5)
    assert tw.stats(os_count=False)["reaped_late"] == 1


def test_an_attach_nobody_owns_is_left_to_its_caller():
    async def caller():
        return await tw.attach_off_loop(_FakeProc)

    proc = asyncio.run(caller())
    time.sleep(0.1)
    assert not proc.terminated.is_set()
    assert tw.stats(os_count=False)["clients"] == 1
    tw.reap(proc)
    assert proc.terminated.wait(5)
