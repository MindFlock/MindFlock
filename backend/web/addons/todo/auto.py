"""The To-do list's server-side worker: no more copies of live asks.

Until phase 2 of the To-do redesign (docs/vision/todo.md "Dedupe") this
module COPIED needs-you things into the list: a ``manual_test`` item per
Verify step waiting on the person, a ``needs_you`` item for a route parked at
a Wait-for-me stop, one per team-run escalation. The To-do dialog's
"Blocking an agent" group now shows those things live (the same rows the
bell's Needs you had), so a copy would only be the same ask twice. The copies
stopped; what is left here:

1. **Retiring the old copies.** The slow pass (:data:`RECONCILE_EVERY_S`)
   closes every still-open item whose ``source`` is one of
   :data:`store.AUTO_SOURCES` (``verify`` / ``flight`` / ``run``), stamped
   ``auto_closed`` — so it reads as the server's close, not the person's, and
   History still lists it. Once closed nothing brings it back, so in practice
   this runs once per install; agent- and person-added to-dos (any other
   source) are never touched.
2. **A deleted session** stops any agent check in flight with it
   (``store.stop_checks``).
3. **A turn that ended** may have answered a to-do question in the terminal
   (``ask.answer_from_transcript``, ask.py's fallback).
4. Archiving: the pass also moves old done items to history
   (``store.archive_now``).

Threading: bus callbacks run on the EMITTER's thread, so :meth:`AutoSources.
on_event` does nothing but hand the envelope to a queue; one daemon thread
does the reading and writing.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable, List, Optional

from backend import log

from . import store

#: How often the slow pass runs (retire leftovers, archive).
RECONCILE_EVERY_S = 60.0
#: The first pass after startup (lets the other stores settle).
FIRST_RECONCILE_S = 10.0

WATCHED = frozenset(
    {
        "session.deleted",
        # A to-do question the agent answered in its terminal (ask.py's fallback).
        "session.turn_ended",
    }
)


def _log(fmt: str, *args) -> None:
    try:
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


def retire() -> List[str]:
    """Close every open item an old auto source added → their ids."""
    return [i["id"] for i in store.close_sources(store.AUTO_SOURCES)]


def reconcile() -> None:
    """The slow pass."""
    retire()


# --------------------------------------------------------------------------- #
# Events
# --------------------------------------------------------------------------- #
def handle(env: dict) -> None:
    """React to one bus envelope (on the worker thread; tests call it)."""
    name = str(env.get("event") or "")
    if name == "session.deleted":
        # An agent check in flight with it can't report any more.
        store.stop_checks(str(env.get("session") or ""))
        return
    if name == "session.turn_ended":
        title = str(env.get("session") or "")
        if title:
            from . import ask

            ask.answer_from_transcript(title)


# --------------------------------------------------------------------------- #
# The worker
# --------------------------------------------------------------------------- #
_STOP = object()


class AutoSources:
    """Bus subscription + one daemon thread (events, then the slow pass)."""

    def __init__(self) -> None:
        self._q: "queue.Queue" = queue.Queue(maxsize=2000)
        self._thread: Optional[threading.Thread] = None
        self._unsub: Optional[Callable[[], None]] = None

    def on_event(self, env: dict) -> None:
        """The bus callback — runs on the emitter's thread: queue and return."""
        try:
            if isinstance(env, dict) and env.get("event") in WATCHED:
                self._q.put_nowait(env)
        except Exception:  # noqa: BLE001 — a full queue: the slow pass catches up
            pass

    def start(self, subscribe: Callable) -> None:
        if self._thread is not None:
            return
        self._unsub = subscribe("*", self.on_event)
        self._thread = threading.Thread(
            target=self._run, name="mf-todo-auto", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        if self._unsub is not None:
            try:
                self._unsub()
            except Exception:  # noqa: BLE001
                pass
            self._unsub = None
        try:
            self._q.put_nowait(_STOP)
        except Exception:  # noqa: BLE001
            pass

    def _run(self) -> None:
        due = time.time() + FIRST_RECONCILE_S
        while True:
            try:
                env = self._q.get(timeout=max(0.1, due - time.time()))
            except queue.Empty:
                env = None
            if env is _STOP:
                return
            if env is not None:
                try:
                    handle(env)
                except Exception as err:  # noqa: BLE001 — never stop the worker
                    _log("todo auto: %s failed: %v", env.get("event"), err)
            if time.time() >= due:
                try:
                    reconcile()
                    store.archive_now()
                except Exception as err:  # noqa: BLE001
                    _log("todo auto: reconcile failed: %v", err)
                due = time.time() + RECONCILE_EVERY_S
