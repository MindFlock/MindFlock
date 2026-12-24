"""Ladder step 4: pause new turns (SPEC §13.1; docs/placement.md "Pause
new turns").

When this computer stays critically short of memory and the gentler steps
did not end it (1 new starts wait, 2 idle sessions sleep, 3 move a session
to another device), working sessions finish the turn they are in and then
WAIT: MindFlock starts no next turn by itself. A person typing into a
session is never held: only turns MindFlock would start on its own wait.

**When it engages.** The machine the agents run on (the guest inside WSL,
:func:`placement_offload.guest_level`) has read ``critical`` without a break
for :data:`PAUSE_AFTER` seconds, counted from the later of when it turned
critical and when step 3 last started a move (``placement_offload._STATE
["last_move"]``): "still critical 2 min after step 3 had nothing to move".
Never at ``low``, never for a level on the Windows host's side alone (the
same rule as step 3: pausing work inside the VM does not give Windows its
memory back).

**When it releases.** At the first reading that is not ``critical`` (``low``,
``ok`` or unreadable): everything that waited goes on by itself, in order.
The stores it waits in (the prompt queue, the mailbox, a route's record, the
autopilot record) are the same as always, so nothing is lost and nothing is
sent twice: each is consumed exactly once when it is finally sent.

**Who waits** (each asks :func:`hold` right before it would start a turn):

* the prompt-queue drain (core.queue_driver), except the queue's head item
  when a person sent it (``person``: a ``/send`` that was queued because
  the agent was asleep, in a dialog or held);
* the mailbox lane (agent-to-agent messages, autopilot's fix notes);
* the usage-reset nudge (the limit watch's "continue");
* a route's next step (core.flight_driver: its ``run`` waits);
* autopilot's next action (core.autopilot_driver).

A session that holds shows ``Waits for memory`` (:func:`waiting`, the row's
``queue.waiting`` / ``queue.waits``); a hold not renewed for :data:`FRESH`
seconds no longer shows (whatever held it stopped asking).

**The episode.** The first time a session is held in a pause,
``system.turns_paused`` (``{"reason": "memory", "titles": [...]}``) goes on
the bus; core.memory_episode counts it ("paused new turns in 2 sessions").

**Restarts.** ``turn_pause.json`` under the MindFlock home
(``$MINDFLOCK_TURN_PAUSE_FILE``) keeps ``engaged_at`` while a pause stands.
A server that starts while it stands and still reads ``critical`` keeps the
pause at once (no new 2-minute count during which queues would drain into a
critical machine); any other first reading releases it. Which sessions were
held is not kept: they ask again on their next pass.

Stdlib only at import. Never raises out of a public call.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

__all__ = [
    "EVENT_PAUSED",
    "EVENT_RESUMED",
    "LABEL",
    "PAUSE_AFTER",
    "REASON",
    "engaged",
    "hold",
    "observe",
    "status",
    "waiting",
]

#: Critical this long (s) after step 3's last move before turns pause.
PAUSE_AFTER = 120.0
#: The level is read at most this often (s) by :func:`engaged`.
OBSERVE_EVERY = 5.0
#: A hold not renewed this long (s) no longer shows on the session.
FRESH = 30.0
#: The wait's reason and the words a session shows.
REASON = "memory"
LABEL = "Waits for memory"
#: Bus events: a session's first hold in a pause; the pause ended.
EVENT_PAUSED = "system.turns_paused"
EVENT_RESUMED = "system.turns_resumed"

_LOCK = threading.RLock()
_ST: Dict[str, Any] = {
    "critical_since": None,
    "engaged_at": None,
    "checked": None,
    "level": "",
    "loaded": False,
}
#: title -> {"since", "seen", "what": [kinds]} while a pause stands.
_HELD: Dict[str, dict] = {}
#: Tests: a forced guest level ("ok" / "low" / "critical"), else None.
_FORCED: Dict[str, Optional[str]] = {"level": None}


def _info(fmt: str, *args) -> None:
    try:
        from backend import log as _log

        logger = _log.InfoLog or _log.ErrorLog
        if logger is not None:
            logger.Printf("pause new turns: " + fmt, *args)
    except Exception:  # noqa: BLE001 — a log line never breaks the pause
        pass


def _under_pytest() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST"))


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
def path() -> Optional[str]:
    """``$MINDFLOCK_TURN_PAUSE_FILE``, else ``<config dir>/turn_pause.json``
    (None under pytest without the variable: a test never writes a home)."""
    env = os.environ.get("MINDFLOCK_TURN_PAUSE_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    if _under_pytest():
        return None
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "turn_pause.json"), "pause new turns"
    )


def _read() -> dict:
    try:
        p = path()
    except Exception:  # noqa: BLE001 — no home: memory only
        return {}
    if not p:
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _write() -> None:
    try:
        p = path()
    except Exception:  # noqa: BLE001
        return
    if not p:
        return
    doc = {"version": 1, "engaged_at": _ST["engaged_at"]}
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        os.replace(tmp, p)
    except OSError as err:
        _info("can't write %s (%s)", p, err)


def _load_locked() -> None:
    if _ST["loaded"]:
        return
    _ST["loaded"] = True
    try:
        at = float(_read().get("engaged_at") or 0.0)
    except (TypeError, ValueError):
        at = 0.0
    # Kept only until the first reading decides (see _observe_locked).
    _ST["engaged_at"] = at or None
    _ST["restored"] = bool(at)


# --------------------------------------------------------------------------- #
# The level
# --------------------------------------------------------------------------- #
def _snapshot() -> Dict[str, Any]:
    """The memory reading. Under pytest only a forced level (``unknown``
    otherwise): a test never pauses on the real machine's memory."""
    forced = _FORCED.get("level")
    if forced:
        return {"level": forced}
    if _under_pytest():
        return {"level": "unknown"}
    from backend import memory_pressure

    return memory_pressure.snapshot()


def _guest_level(snap: Dict[str, Any]) -> str:
    try:
        from backend.web.core import placement_offload as _off

        return _off.guest_level(snap)
    except Exception:  # noqa: BLE001
        return str(snap.get("guest_level") or snap.get("level") or "unknown")


def _last_move() -> float:
    """When step 3 last started an automatic move (0.0 = never/unknown)."""
    try:
        from backend.web.core import placement_offload as _off

        return float(_off._STATE.get("last_move") or 0.0)
    except Exception:  # noqa: BLE001
        return 0.0


def _emit(event: str, **kw) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(event, **kw)
    except Exception as err:  # noqa: BLE001 — a notice never breaks the pause
        _info("can't emit %s (%s)", event, err)


def observe(now: Optional[float] = None, snap: Optional[dict] = None) -> bool:
    """Take one reading (``snap``: tests) and engage or release → whether
    turns are paused now. Never raises."""
    now = time.time() if now is None else float(now)
    try:
        snap = _snapshot() if snap is None else snap
        level = _guest_level(snap)
    except Exception as err:  # noqa: BLE001 — unreadable is not critical
        _info("memory can't be read (%s)", err)
        level = "unknown"
    released: List[str] = []
    with _LOCK:
        _load_locked()
        _ST["checked"] = now
        _ST["level"] = level
        restored = _ST.pop("restored", False)
        if level != "critical":
            _ST["critical_since"] = None
            if _ST["engaged_at"] is not None:
                since = float(_ST["engaged_at"])
                _ST["engaged_at"] = None
                released = sorted(_HELD)
                _HELD.clear()
                _write()
                _info(
                    "memory reads %s: new turns go on (paused since %s, %d "
                    "session(s) waited)",
                    level,
                    time.strftime("%H:%M:%S", time.localtime(since)),
                    len(released),
                )
                _emit(
                    EVENT_RESUMED,
                    data={"reason": REASON, "titles": released, "since": since},
                )
            return False
        if _ST["critical_since"] is None:
            _ST["critical_since"] = now
        if _ST["engaged_at"] is not None:
            if restored:
                _info("still critical after a restart: new turns stay paused")
            return True
        start = max(float(_ST["critical_since"]), _last_move())
        if now - start < PAUSE_AFTER:
            return False
        _ST["engaged_at"] = now
        _write()
    _info(
        "memory has been critical for %ds and moving sessions did not end it: "
        "working sessions finish their turn, then wait",
        int(now - start),
    )
    return True


def engaged(now: Optional[float] = None) -> bool:
    """Whether new turns are paused now; reads the level at most every
    :data:`OBSERVE_EVERY` s. Never raises."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        checked = _ST["checked"]
        fresh = checked is not None and 0 <= now - float(checked) < OBSERVE_EVERY
        if fresh:
            return _ST["engaged_at"] is not None
    return observe(now)


# --------------------------------------------------------------------------- #
# Holds
# --------------------------------------------------------------------------- #
def hold(title: str, what: str, now: Optional[float] = None) -> bool:
    """Called by a caller about to start a turn in ``title`` by itself
    (``what``: ``queue``, ``mail``, ``resume``, ``route``, ``autopilot``) →
    True when it must wait instead. Records the hold for :func:`waiting`
    and, the first time in this pause, announces it (``system.turns_paused``).
    Never raises (False when unsure)."""
    try:
        now = time.time() if now is None else float(now)
        if not title or not engaged(now):
            return False
        first = False
        with _LOCK:
            rec = _HELD.get(title)
            if rec is None:
                rec = _HELD[title] = {"since": now, "seen": now, "what": []}
                first = True
            rec["seen"] = now
            if what and what not in rec["what"]:
                rec["what"].append(what)
        if first:
            _info("%s waits (%s)", title, what or "a new turn")
            _emit(
                EVENT_PAUSED,
                session=title,
                data={"reason": REASON, "titles": [title], "what": what},
            )
        return True
    except Exception as err:  # noqa: BLE001
        _info("hold check failed for %s (%s)", title, err)
        return False


def waiting(title: str, now: Optional[float] = None) -> Optional[dict]:
    """``{"why": "memory", "label": "Waits for memory", "since", "what"}``
    while ``title`` holds in a standing pause (renewed in the last
    :data:`FRESH` s), else None. A dict read; never raises."""
    try:
        now = time.time() if now is None else float(now)
        with _LOCK:
            if _ST["engaged_at"] is None:
                return None
            rec = _HELD.get(title)
            if rec is None or now - float(rec["seen"]) > FRESH:
                return None
            return {
                "why": REASON,
                "label": LABEL,
                "since": float(rec["since"]),
                "what": list(rec["what"]),
            }
    except Exception:  # noqa: BLE001
        return None


def forget(title: str, what: str = "") -> None:
    """``title``'s ``what`` no longer waits (all of it, or it is gone, with
    ``what`` empty)."""
    with _LOCK:
        rec = _HELD.get(title)
        if rec is None:
            return
        if what:
            rec["what"] = [w for w in rec["what"] if w != what]
        if not what or not rec["what"]:
            _HELD.pop(title, None)


def status(now: Optional[float] = None) -> dict:
    """For ``GET /api/system/memory`` → ``gate.turns``: ``{"paused",
    "since", "critical_since", "level", "waiting": [titles]}``."""
    try:
        now = time.time() if now is None else float(now)
        with _LOCK:
            on = _ST["engaged_at"] is not None
            return {
                "paused": on,
                "since": _ST["engaged_at"],
                "critical_since": _ST["critical_since"],
                "level": _ST["level"],
                "waiting": (
                    sorted(
                        t for t, r in _HELD.items() if now - float(r["seen"]) <= FRESH
                    )
                    if on
                    else []
                ),
            }
    except Exception:  # noqa: BLE001
        return {"paused": False, "since": None, "waiting": []}


def _force_level(level: Optional[str]) -> None:
    """Tests: read ``level`` as the guest's level from now on (None: back to
    the real reading), and take a fresh reading at the next ask."""
    with _LOCK:
        _FORCED["level"] = level
        _ST["checked"] = None


def _reset_for_tests() -> None:
    with _LOCK:
        _FORCED["level"] = None
        _ST.update(
            critical_since=None,
            engaged_at=None,
            checked=None,
            level="",
            loaded=False,
        )
        _ST.pop("restored", None)
        _HELD.clear()
