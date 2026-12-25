"""A terminal websocket's PTY client, kept off the event loop.

Incident 2026-11-10: opening a session's terminal ran ``mux.attach`` →
ptyprocess → ``pty.fork()`` ON the event loop. Forking a 1.7 GB, ~50-thread
server under WSL memory pressure never returned, and every request hung
until the server was SIGKILLed; an app reload reconnects every pane, so it
forked once per pane, back to back.

Everything here that touches the PTY client blocks, so none of it runs on
the loop:

* :func:`attach_off_loop` — the spawn, on a daemon thread, at most
  :data:`MAX_CONCURRENT_ATTACHES` at a time (a reload's ten panes queue
  instead of ten forks at once), within :data:`ATTACH_TIMEOUT_S` including
  the wait for a slot. Past it the caller gets :class:`AttachTimeout` and
  closes the socket with its reason; a client that turns up after that is
  reaped, never leaked. A spawn that never returns keeps its slot (and its
  thread) — so at most :data:`MAX_CONCURRENT_ATTACHES` threads can be
  stuck, and later attaches time out cleanly instead of piling up more.
  :func:`attach_or_close` is it for a socket that closes on failure: every
  PTY a websocket opens (session terminals, the Assistant pane, the ticket
  log stream, the onboarding/settings/doctor helper terminals) comes
  through here.
* :class:`PtyWriter` — keystrokes to the client in order on one thread per
  connection: a blocking write to a PTY whose client is not reading (a
  stopped or wedged ``tmux attach``, a long paste) would otherwise hold the
  loop.
* :func:`reap` — the detach: ``ptyprocess``'s ``terminate`` sleeps 0.1 s per
  signal it tries and ``close`` another 0.1 s, so a reload closing ten panes
  stalled the loop for seconds. :func:`detaching` wraps a client for code
  that terminates it itself (``core.terminal.pump_pty``).
* **No client outlives its socket.** A server up 13 days was found holding
  27 ``tmux attach-session`` children for 6 open connections, 20 of them on
  one session and idle for days: each a process, a PTY, a reader on the
  loop and one more screen tmux redraws that session to. Every client a
  socket takes is therefore tracked here from the spawn to the reap
  (:func:`stats`); a socket handler that ends, however it ends (an error
  before its ``try``, a teardown step that raised ahead of the detach, a
  cancellation), has its client reaped by a done-callback on the handler's
  task; and :func:`sweep` (every :data:`SWEEP_EVERY_S`) reaps one whose
  handler is done or whose websocket has been disconnected for two passes.

Reads stay on the loop: ``add_reader`` fires only when the fd is readable,
so its ``os.read`` returns at once. A resize is one ``ioctl``.

A fork itself holds the GIL, so a thread alone does not stop a slow fork
stalling the loop: the spawn's own cost is :func:`backend.session.mux.spawn_pty`
(``posix_spawn``, no page-table copy).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
import time
from typing import Any, Callable, Dict, Optional

from backend.web.core.terminal import pty_write

__all__ = [
    "ATTACH_TIMEOUT_S",
    "AttachTimeout",
    "MAX_CONCURRENT_ATTACHES",
    "PtyWriter",
    "attach_off_loop",
    "attach_or_close",
    "detaching",
    "initial_dims",
    "reap",
    "run_sweep_loop",
    "stats",
    "sweep",
]

_log = logging.getLogger("mindflock.terminal")

#: How long an attach may take — queueing for a slot included — before the
#: socket closes with :class:`AttachTimeout`'s reason.
ATTACH_TIMEOUT_S = 15.0
#: PTY clients being spawned at once, server-wide.
MAX_CONCURRENT_ATTACHES = 2
#: The slots (module-level so a test can swap in its own).
_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_ATTACHES)
#: Close code for a timed-out attach: RFC 6455 "try again later". The web
#: terminal retries a first-time close once, then shows the reason.
TIMEOUT_CLOSE = 1013


#: The size a new PTY client starts at when the page gives none (rows, cols).
DEFAULT_DIMS = (24, 80)
#: What a page may ask for: anything outside is ignored for the default.
_ROWS_RANGE = (4, 500)
_COLS_RANGE = (10, 1000)


def bounded_dims(frame: dict) -> "tuple[int, int]":
    """A resize frame's ``(rows, cols)`` held to the same ranges a socket may
    start at (:func:`initial_dims`): a client can't make the shared window
    absurdly large or small. Raises on a frame without numbers."""
    rows = int(frame["rows"])
    cols = int(frame["cols"])
    return (
        min(max(rows, _ROWS_RANGE[0]), _ROWS_RANGE[1]),
        min(max(cols, _COLS_RANGE[0]), _COLS_RANGE[1]),
    )


def initial_dims(ws: Any) -> "tuple[int, int]":
    """The (rows, cols) a terminal websocket's PTY client starts at: the
    page's own fitted size (``?rows=&cols=`` on the socket URL, both or
    neither), else :data:`DEFAULT_DIMS`.

    A client that attaches at 24x80 and resizes a moment later is, for that
    moment, the most recent client of a ``window-size latest`` session: tmux
    reflows the window to 80 columns and drops the pane's copy-mode place, so
    a terminal opened in a second window (a pop-out taking a session over)
    lost the spot its person had scrolled to. Starting at the real size
    leaves nothing to reflow."""
    try:
        q = ws.query_params
        rows = int(q.get("rows") or 0)
        cols = int(q.get("cols") or 0)
    except Exception:  # noqa: BLE001 — no query, or not numbers: the default
        return DEFAULT_DIMS
    if (
        _ROWS_RANGE[0] <= rows <= _ROWS_RANGE[1]
        and _COLS_RANGE[0] <= cols <= _COLS_RANGE[1]
    ):
        return (rows, cols)
    return DEFAULT_DIMS


# ---- Every client a socket holds, from spawn to reap ----------------------- #
#: How often :func:`sweep` looks for a client whose socket is gone.
SWEEP_EVERY_S = 60.0
_CLIENTS_LOCK = threading.Lock()
#: id(client) -> {"proc", "pid", "since", "task", "ws", "writer", "gone"}.
_CLIENTS: Dict[int, dict] = {}
#: Clients reaped because their socket ended without detaching them
#: ("late": the handler's task finished; "swept": found by :func:`sweep`).
_COUNTS = {"attached": 0, "late": 0, "swept": 0}


def _raw(proc: Any) -> Any:
    return proc._proc if isinstance(proc, detaching) else proc


def _track(proc: Any) -> None:
    with _CLIENTS_LOCK:
        _COUNTS["attached"] += 1
        _CLIENTS[id(proc)] = {
            "proc": proc,
            "pid": getattr(proc, "pid", None),
            "since": time.time(),
            "task": None,
            "ws": None,
            "writer": None,
            "gone": 0,
        }


def _untrack(proc: Any) -> Optional[dict]:
    with _CLIENTS_LOCK:
        return _CLIENTS.pop(id(_raw(proc)), None)


def _owned(proc: Any, ws: Any = None) -> None:
    """The running task (a websocket handler) took ``proc``: when that task
    ends with the client still tracked, the client is reaped."""
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    with _CLIENTS_LOCK:
        entry = _CLIENTS.get(id(proc))
        if entry is None:
            return
        entry["task"], entry["ws"] = task, ws
    if task is not None:
        task.add_done_callback(lambda _t, key=id(proc): _owner_done(key))


def _owner_done(key: int) -> None:
    with _CLIENTS_LOCK:
        entry = _CLIENTS.get(key)
    if entry is None:
        return  # detached by its handler, as it should be
    _COUNTS["late"] += 1
    _log.warning(
        "terminal: a socket ended without detaching its tmux client (pid %s); reaped",
        entry.get("pid"),
    )
    reap(entry["proc"], entry.get("writer"))


def _ws_gone(ws: Any) -> bool:
    """Whether a Starlette websocket has seen its disconnect (either side)."""
    if ws is None:
        return False
    for attr in ("client_state", "application_state"):
        state = getattr(ws, attr, None)
        if getattr(state, "name", "") == "DISCONNECTED":
            return True
    return False


def sweep() -> int:
    """Reap every tracked client whose socket is gone: its handler's task is
    done, or its websocket has read as disconnected on two passes in a row
    (a handler stuck on its way out). Returns how many. Never raises."""
    doomed = []
    with _CLIENTS_LOCK:
        for entry in _CLIENTS.values():
            task = entry.get("task")
            if task is None:
                # Not handed to a handler (yet): attach_off_loop reaps a
                # client nobody took. One long past any attach is a stray.
                gone = time.time() - entry["since"] > 4 * ATTACH_TIMEOUT_S
            else:
                gone = task.done() or _ws_gone(entry.get("ws"))
            entry["gone"] = entry["gone"] + 1 if gone else 0
            if entry["gone"] >= 2:
                doomed.append(entry)
    for entry in doomed:
        _COUNTS["swept"] += 1
        _log.warning(
            "terminal: tmux client pid %s outlived its socket; swept",
            entry.get("pid"),
        )
        reap(entry["proc"], entry.get("writer"))
    return len(doomed)


def _attach_children() -> Optional[int]:
    """How many ``tmux attach-session`` processes are children of this
    server, asked of the OS; None when it cannot say."""
    try:
        import psutil

        n = 0
        for child in psutil.Process(os.getpid()).children():
            try:
                argv = child.cmdline()
            except Exception:  # noqa: BLE001 — gone, or a zombie
                continue
            if any(a in ("attach-session", "attach") for a in argv[:6]):
                n += 1
        return n
    except Exception:  # noqa: BLE001
        return None


def stats(os_count: bool = True) -> dict:
    """The diagnostics line (``GET /api/system/memory`` → ``terminals``):

    * ``sockets`` — terminal sockets open now that hold a tmux client;
    * ``clients`` — tmux clients tracked (``sockets`` plus any being started);
    * ``attach_children`` — ``tmux attach-session`` children of the server
      by the OS's count (None: unknown). More than ``clients`` for longer
      than a moment is a client nothing tracks;
    * ``untracked`` — that difference, never below 0 (None: unknown);
    * ``attached`` / ``reaped_late`` / ``swept`` — since the server started:
      clients handed to a socket, clients reaped because their handler ended
      without detaching them, and clients :func:`sweep` found."""
    with _CLIENTS_LOCK:
        clients = len(_CLIENTS)
        sockets = sum(
            1
            for e in _CLIENTS.values()
            if e.get("task") is not None and not e["task"].done()
        )
    children = _attach_children() if os_count else None
    return {
        "sockets": sockets,
        "clients": clients,
        "attach_children": children,
        "untracked": None if children is None else max(0, children - clients),
        "attached": _COUNTS["attached"],
        "reaped_late": _COUNTS["late"],
        "swept": _COUNTS["swept"],
    }


async def run_sweep_loop(interval: Optional[float] = None) -> None:
    """Drive :func:`sweep` forever (started by the server's lifespan)."""
    while True:
        await asyncio.sleep(SWEEP_EVERY_S if interval is None else interval)
        try:
            sweep()
        except Exception:  # noqa: BLE001 — the loop must never die
            pass


class AttachTimeout(Exception):
    """The PTY client did not start in time; ``str()`` is the reason the
    socket closes with."""


async def attach_off_loop(
    spawn: Callable[[], Any],
    *,
    timeout: Optional[float] = None,
    socket: Any = None,
    owned: bool = False,
) -> Any:
    """``spawn()`` (a ``mux.attach`` call) on a daemon thread, at most
    :data:`MAX_CONCURRENT_ATTACHES` at once, within ``timeout`` seconds
    (default :data:`ATTACH_TIMEOUT_S`) from now — waiting for a slot
    included. Returns the client; re-raises the spawn's own error; raises
    :class:`AttachTimeout` past the deadline. Cancelled or timed out, the
    client is reaped whenever the spawn returns (never handed to anyone).

    ``owned`` (or a ``socket``): the calling task is the websocket handler
    the client is for. When that task ends, the client is reaped if its
    handler did not detach it; ``socket`` (the websocket) also lets
    :func:`sweep` see a disconnect the handler never acted on. Await it from
    the handler itself, never through ``create_task`` / ``gather``."""
    limit = ATTACH_TIMEOUT_S if timeout is None else float(timeout)
    loop = asyncio.get_running_loop()
    fut: "asyncio.Future" = loop.create_future()
    slots = _SLOTS
    lock = threading.Lock()
    # phase: queued → spawning → done; gave_up: the waiter left; proc: a
    # client the thread produced (reaped by whichever side sees gave_up).
    state: dict = {"phase": "queued", "gave_up": False, "proc": None}
    deadline = time.monotonic() + limit

    def _settle(ok: bool, value: Any) -> None:
        if fut.done():
            return
        if ok:
            fut.set_result(value)
        else:
            fut.set_exception(value)

    def _post(ok: bool, value: Any) -> bool:
        try:
            loop.call_soon_threadsafe(_settle, ok, value)
            return True
        except RuntimeError:  # the loop closed under us
            return False

    def _work() -> None:
        if not slots.acquire(timeout=max(0.0, deadline - time.monotonic())):
            return  # the waiter's own timeout reports it
        try:
            with lock:
                if state["gave_up"]:
                    return
                state["phase"] = "spawning"
            try:
                proc = spawn()
            except BaseException as err:  # noqa: BLE001 — handed to the waiter
                _post(False, err)
                return
            _track(proc)
            with lock:
                state["phase"] = "done"
                late = state["gave_up"]
                if not late:
                    state["proc"] = proc
            if late or not _post(True, proc):
                _log.warning(
                    "terminal: a PTY client started after its socket gave up; reaped"
                )
                _terminate(proc)
        finally:
            slots.release()

    threading.Thread(target=_work, name="pty-attach", daemon=True).start()
    try:
        proc = await asyncio.wait_for(fut, max(0.0, deadline - time.monotonic()))
        if owned or socket is not None:
            _owned(proc, socket)
        return proc
    except BaseException as err:
        with lock:
            state["gave_up"] = True
            phase = state["phase"]
            orphan, state["proc"] = state["proc"], None
        if orphan is not None:  # started, but this waiter never took it
            reap(orphan)
        if isinstance(err, asyncio.TimeoutError):
            if phase == "queued":
                why = "the server is busy starting other terminals"
            else:
                why = "the terminal client did not start"
            _log.warning("terminal: attach timed out after %.0f s (%s)", limit, phase)
            raise AttachTimeout(
                "terminal attach timed out after %.0f s: %s — try again" % (limit, why)
            ) from None
        raise


async def attach_or_close(
    ws: Any, spawn: Callable[[], Any], *, timeout: Optional[float] = None
) -> Any:
    """:func:`attach_off_loop` for a websocket: the client, or ``None`` once
    ``ws`` got an ``{"type": "error"}`` frame and was closed — code
    :data:`TIMEOUT_CLOSE` for a timeout, 4500 for the spawn's own error."""
    try:
        return await attach_off_loop(spawn, timeout=timeout, socket=ws)
    except AttachTimeout as err:
        frame, code = {"type": "error", "message": str(err)}, TIMEOUT_CLOSE
    except Exception as err:  # noqa: BLE001
        frame, code = {"type": "error", "message": str(err)}, 4500
    try:
        await ws.send_text(json.dumps(frame))
        await ws.close(code=code)
    except Exception:  # noqa: BLE001 — the browser already left
        pass
    return None


def _terminate(proc: Any, writer: "Optional[PtyWriter]" = None) -> None:
    """Detach ``proc`` (blocking): terminate the client, let ``writer``
    finish (a write blocked on a dead client ends with it), then close the
    PTY so ``PtyProcess.__del__`` has nothing left to do — its ``close``
    sleeps, on whichever thread drops the last reference (often the loop).
    The fd is closed only once the writer is done with it: a closed fd
    number can be reused, and a late write would land in someone else's
    file."""
    _untrack(proc)
    try:
        proc.terminate(force=True)
    except Exception:  # noqa: BLE001
        pass
    if writer is not None:
        writer.close()
        if not writer.join(2.0):
            _log.warning("terminal: PTY writer still blocked; leaving its fd open")
            return
    close = getattr(proc, "close", None)
    if close is not None:
        try:
            close(force=True)
        except Exception:  # noqa: BLE001
            pass


def reap(proc: Any, writer: "Optional[PtyWriter]" = None) -> None:
    """:func:`_terminate` on a daemon thread: returns at once. The client
    stops counting as attached here and now (not when the thread gets to
    it), so nothing reaps it a second time."""
    proc = _raw(proc)
    _untrack(proc)
    threading.Thread(
        target=_terminate, args=(proc, writer), name="pty-reap", daemon=True
    ).start()


class detaching:
    """``proc`` for code that detaches it itself (``pump_pty``'s
    ``proc.terminate(force=True)``): everything passes through except
    ``terminate``, which :func:`reap`\\ s off the loop and returns."""

    def __init__(self, proc: Any) -> None:
        self._proc = proc

    def __getattr__(self, name: str) -> Any:
        return getattr(self._proc, name)

    def terminate(self, force: bool = False) -> bool:
        reap(self._proc)
        return True


class PtyWriter:
    """Writes to a PTY client, in order, on one daemon thread (started on
    the first write). :meth:`write` never blocks. A client that is gone
    ends the thread; later writes are dropped."""

    def __init__(self, proc: Any) -> None:
        self._proc = proc
        # Whoever reaps this client for a socket that never detached it must
        # let this writer finish before the fd closes.
        with _CLIENTS_LOCK:
            entry = _CLIENTS.get(id(_raw(proc)))
            if entry is not None:
                entry["writer"] = self
        self._q: "queue.SimpleQueue[Optional[bytes]]" = queue.SimpleQueue()
        self._thread: Optional[threading.Thread] = None
        self._closed = False
        self._lock = threading.Lock()

    def write(self, data: bytes) -> None:
        with self._lock:
            if self._closed:
                return
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="pty-writer", daemon=True
                )
                self._thread.start()
            self._q.put(data)

    def _run(self) -> None:
        while True:
            data = self._q.get()
            if data is None:
                return
            try:
                pty_write(self._proc, data)
            except OSError:  # EIO/EBADF: the client is gone
                with self._lock:
                    self._closed = True
                return

    def close(self) -> None:
        """No more writes; the thread ends after what is queued."""
        with self._lock:
            self._closed = True
            if self._thread is not None:
                self._q.put(None)

    def join(self, timeout: float) -> bool:
        """Whether the thread is done (or never started) within ``timeout``."""
        t = self._thread
        if t is None:
            return True
        t.join(timeout)
        return not t.is_alive()
