"""Keep slow readings off the server's event loop.

core.turn_pause and core.cpu_level read the memory level, the CPU level, a
file and every session's process tree. Their callers in the drain, the
memory watch and the routes' worker threads may wait for that; a caller on
the event loop (a route's pass, autopilot's step, an ``async def`` route)
must not: one slow ``/proc`` read there stalls every request and every loop
of the server. Such a caller gets the last reading at once, and the new
reading is taken on a thread of its own (:func:`soon`), ready for the next
ask.

Stdlib only. Never raises.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Callable, Dict

__all__ = ["on_loop", "soon"]

_LOCK = threading.Lock()
#: key -> a background reading is under way.
_BUSY: Dict[str, bool] = {}


def on_loop() -> bool:
    """Whether the caller runs on a thread that is running an event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def soon(key: str, fn: Callable[[], object]) -> bool:
    """Run ``fn()`` on a daemon thread, at most one at a time per ``key``
    → whether this call started one (False: one is already under way)."""
    with _LOCK:
        if _BUSY.get(key):
            return False
        _BUSY[key] = True

    def _run() -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001 — a background reading never raises
            pass
        finally:
            with _LOCK:
                _BUSY.pop(key, None)

    try:
        threading.Thread(target=_run, name="read-" + key, daemon=True).start()
    except RuntimeError:  # no thread can start (shutdown): nothing read
        with _LOCK:
            _BUSY.pop(key, None)
        return False
    return True


def _reset_for_tests() -> None:
    with _LOCK:
        _BUSY.clear()
