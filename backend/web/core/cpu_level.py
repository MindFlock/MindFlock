"""The ladder's CPU level: is this computer busy on CPU? (SPEC §13.1 "When
this computer runs short (memory or CPU)", OWNER-DECISIONS 63;
docs/placement.md "CPU: the same ladder").

A computer that is busy on CPU is eased by the same ladder as one short on
memory. This module is the CPU half of "this computer runs short": one level
per device, ``ok`` / ``busy`` / ``unknown``, published next to the memory
level (``GET /api/system/memory`` → ``gate.cpu``, the capability report's
``headroom.cpu.ladder``), and the per-session CPU use step 3 ranks by.

**The rule** (read from :mod:`backend.cpu_pressure`'s raw readings: this
module never measures the machine a second way):

* Where the OS reports CPU pressure (Linux PSI, ``/proc/pressure/cpu``):
  ``busy`` at ``some avg60`` ≥ :data:`PSI_BUSY` (40 %). ``avg60`` is already
  a one-minute average, so a 15-second build burst moves it ~20 points, not
  over the line. A busy level clears once it reads under
  :data:`PSI_CLEAR` (25 %).
* Elsewhere (macOS; Linux without PSI): the one-minute load average above
  the core count (:data:`LOAD_BUSY_PER_CORE`) without a break for
  :data:`LOAD_SUSTAIN` s (60 s). It clears once the load reads at or under
  :data:`LOAD_CLEAR_PER_CORE` × cores. With PSI present the load is not
  used: on Linux it also counts tasks blocked on I/O (a ``find`` over WSL's
  9p raises it with no CPU use).
* Native Windows has neither (no ``os.getloadavg``, no PSI): the level is
  ``unknown``. Inside WSL the reading is the guest's own (its PSI or load).
* ``unknown`` (nothing to read, ``MINDFLOCK_CPU_GUARD=0``) behaves as ``ok``
  everywhere: no step ever acts on it.

**How long busy must last before each step** (the false alarm a laptop
compiling or running tests for minutes on purpose would raise):

* step 1, automatic starts wait ("Waits for CPU"): busy for
  :data:`STARTS_WAIT_AFTER` s (30 s, as memory's step 1);
* step 2, idle sessions sleep: NEVER for CPU (sleeping an idle session frees
  memory, not CPU);
* step 3, propose moving one session to an opted-in device: busy for
  :data:`placement_offload.SUSTAIN` s (180 s);
* step 4, pause new turns: busy for :data:`PAUSE_AFTER` s (300 s) and 2 min
  after step 3 last started a move (core.turn_pause). A person typing is
  never held.

Every step releases at the first reading that is not busy.

**Per-session CPU** (:func:`session_cpu`): cores each session's process tree
used since the last sample (``/proc/<pid>/stat`` utime + stime, children
reaped included; psutil off ``/proc``), sampled by step 3's watch while the
level is busy. Tests replace it with :func:`set_session_cpu_source`.

Under pytest the level is ``unknown`` unless a test forces one
(:func:`_force`) or passes a reading: a test never reads the real load.
Stdlib only at import. Never raises out of a public call.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

__all__ = [
    "EVENT",
    "LABEL",
    "LEVELS",
    "PAUSE_AFTER",
    "PSI_BUSY",
    "REASON",
    "STARTS_WAIT_AFTER",
    "busy_for",
    "classify",
    "level",
    "observe",
    "read",
    "session_cpu",
    "starts_wait",
    "status",
]

LEVELS = ("ok", "busy", "unknown")

#: PSI ``some avg60`` (percent): busy at or over, clear under.
PSI_BUSY = 40.0
PSI_CLEAR = 25.0
#: One-minute load per core: over this (for LOAD_SUSTAIN s) is busy; at or
#: under the clear line ends it.
LOAD_BUSY_PER_CORE = 1.0
LOAD_CLEAR_PER_CORE = 0.8
LOAD_SUSTAIN = 60.0

#: Step 1: busy this long (s) before automatic starts wait.
STARTS_WAIT_AFTER = 30.0
#: Step 4: busy this long (s) before new turns pause (and 2 min after step
#: 3's last move: core.turn_pause.PAUSE_AFTER).
PAUSE_AFTER = 300.0
#: The level is read at most this often (s) by :func:`read`.
OBSERVE_EVERY = 5.0

#: The hold reason and the words a waiting session or start shows.
REASON = "cpu"
LABEL = "Waits for CPU"
#: Bus event: the level turned busy, or stopped being busy.
EVENT = "system.cpu_changed"

_LOCK = threading.RLock()
_ST: Dict[str, Any] = {
    "level": "unknown",
    "since": None,  # when it turned busy
    "over_since": None,  # load over the line since (load source only)
    "source": "",
    "why": "",
    "psi_some_avg60": None,
    "load1": None,
    "cores": None,
    "checked": None,
    "changed": None,
}
#: Tests: {"level": forced level or None, "since": when it turned busy}.
_FORCED: Dict[str, Any] = {"level": None, "since": None}
#: title -> (cpu seconds of its tree, when read); title -> cores.
_SAMPLES: Dict[str, tuple] = {}
_USE: Dict[str, float] = {}
_SOURCE: Dict[str, Optional[Callable[[], Dict[str, float]]]] = {"fn": None}


def _info(fmt: str, *args) -> None:
    try:
        from backend import log as _log

        logger = _log.InfoLog or _log.ErrorLog
        if logger is not None:
            logger.Printf("cpu level: " + fmt, *args)
    except Exception:  # noqa: BLE001 — a log line never breaks the reading
        pass


def _under_pytest() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST"))


def _emit(old: str, new: str, data: dict) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(EVENT, old=old, new=new, data=data)
    except Exception:  # noqa: BLE001 — a notice never breaks the reading
        pass


# --------------------------------------------------------------------------- #
# The rule (pure apart from the state dict it is given)
# --------------------------------------------------------------------------- #
def classify(state: Dict[str, Any], snap: Optional[dict], now: float) -> tuple:
    """One reading → ``(level, source, why)``; updates ``state`` (``level``,
    ``since``, ``over_since``). ``snap`` is :func:`cpu_pressure.snapshot`'s
    shape (``psi``, ``load``, ``cores``); None or empty is ``unknown``."""
    snap = snap if isinstance(snap, dict) else {}
    prev = state.get("level")
    psi = snap.get("psi") if isinstance(snap.get("psi"), dict) else None
    load = snap.get("load") or None
    try:
        cores = max(1, int(snap.get("cores") or 0))
    except (TypeError, ValueError):
        cores = 1
    level, source, why = "unknown", "", ""
    if psi is not None and isinstance(psi.get("some_avg60"), (int, float)):
        v = float(psi["some_avg60"])
        line = PSI_CLEAR if prev == "busy" else PSI_BUSY
        busy = v >= line
        source = "psi"
        state["over_since"] = None
        level = "busy" if busy else "ok"
        if busy:
            why = "processes waited for a CPU %d%% of the last minute" % int(round(v))
    elif load:
        try:
            load1 = float(load[0])
        except (TypeError, ValueError, IndexError):
            load1 = None
        if load1 is not None:
            source = "load"
            per = load1 / float(cores)
            if prev == "busy":
                busy = per > LOAD_CLEAR_PER_CORE
                if not busy:
                    state["over_since"] = None
            else:
                if per > LOAD_BUSY_PER_CORE:
                    if state.get("over_since") is None:
                        state["over_since"] = now
                    busy = now - float(state["over_since"]) >= LOAD_SUSTAIN
                else:
                    state["over_since"] = None
                    busy = False
            level = "busy" if busy else "ok"
            if busy:
                why = "%.1f jobs want a CPU on %d cores for over %ds" % (
                    load1,
                    cores,
                    int(LOAD_SUSTAIN),
                )
    if level == "unknown":
        state["over_since"] = None
    if level != "busy":
        state["since"] = None
    elif prev != "busy" or state.get("since") is None:
        state["since"] = now
    state["level"] = level
    return level, source, why


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def _snapshot() -> Optional[dict]:
    """cpu_pressure's raw reading; never the real machine under pytest."""
    if _under_pytest():
        return None
    from backend import cpu_pressure

    return cpu_pressure.snapshot()


def _public_locked() -> Dict[str, Any]:
    return {
        "level": _ST["level"],
        "since": _ST["since"],
        "source": _ST["source"],
        "why": _ST["why"],
        "psi_some_avg60": _ST["psi_some_avg60"],
        "load1": _ST["load1"],
        "cores": _ST["cores"],
        "at": _ST["checked"],
    }


def observe(now: Optional[float] = None, snap: Optional[dict] = None) -> dict:
    """Take one reading (``snap``: a test's cpu_pressure-shaped reading) →
    :func:`read`'s dict. Emits :data:`EVENT` when busy starts or ends.
    Never raises (``unknown`` when nothing can be read)."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        forced = _FORCED.get("level")
    if forced and snap is None:
        with _LOCK:
            prev = _ST["level"]
            _ST["level"] = forced
            _ST["source"] = "forced"
            if forced == "busy":
                since = _FORCED.get("since")
                if since is not None:
                    _ST["since"] = float(since)
                elif prev != "busy" or _ST["since"] is None:
                    _ST["since"] = now
                _ST["why"] = "forced busy"
            else:
                _ST["since"] = None
                _ST["why"] = ""
            _ST["checked"] = now
            out = _public_locked()
        _changed(prev, forced, out)
        return out
    try:
        snap = _snapshot() if snap is None else snap
    except Exception as err:  # noqa: BLE001
        _info("the CPU can't be read (%s)", err)
        snap = None
    with _LOCK:
        prev = _ST["level"]
        level, source, why = classify(_ST, snap, now)
        psi = (snap or {}).get("psi") if isinstance(snap, dict) else None
        load = (snap or {}).get("load") if isinstance(snap, dict) else None
        _ST["source"] = source
        _ST["why"] = why
        _ST["psi_some_avg60"] = psi.get("some_avg60") if isinstance(psi, dict) else None
        _ST["load1"] = load[0] if load else None
        _ST["cores"] = (snap or {}).get("cores") if isinstance(snap, dict) else None
        _ST["checked"] = now
        out = _public_locked()
    _changed(prev, level, out)
    return out


def _changed(prev: str, level: str, out: dict) -> None:
    """Log and announce a change of busy-ness (``unknown`` counts as ok)."""
    was, now_busy = prev == "busy", level == "busy"
    if was == now_busy:
        return
    with _LOCK:
        _ST["changed"] = out.get("at")
    if now_busy:
        _info("CPU is busy: %s", out.get("why") or "?")
    else:
        _info("CPU reads %s: no longer busy", level)
    _emit(
        prev or "unknown",
        level,
        {"level": level, "why": out.get("why") or "", "cpu": dict(out)},
    )


def read(now: Optional[float] = None) -> dict:
    """``{"level", "since", "source", "why", "psi_some_avg60", "load1",
    "cores", "at"}``, read at most every :data:`OBSERVE_EVERY` s. A fake
    clock (``now``) older than the last reading reads again."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        checked = _ST["checked"]
        if checked is not None and 0 <= now - float(checked) < OBSERVE_EVERY:
            return _public_locked()
    return observe(now)


def level(now: Optional[float] = None) -> str:
    """``ok`` / ``busy`` / ``unknown``."""
    try:
        return str(read(now).get("level") or "unknown")
    except Exception:  # noqa: BLE001
        return "unknown"


def busy_for(now: Optional[float] = None) -> float:
    """Seconds the level has read busy without a break (0.0 when not)."""
    try:
        now = time.time() if now is None else float(now)
        r = read(now)
        if r.get("level") != "busy" or r.get("since") is None:
            return 0.0
        return max(0.0, now - float(r["since"]))
    except Exception:  # noqa: BLE001
        return 0.0


def starts_wait(now: Optional[float] = None) -> str:
    """Step 1: the reason an automatic start waits for CPU ("Waits for CPU:
    …"), or "" when it need not (busy for less than
    :data:`STARTS_WAIT_AFTER`, ok, or unknown)."""
    try:
        now = time.time() if now is None else float(now)
        held = busy_for(now)
        if held < STARTS_WAIT_AFTER:
            return ""
        with _LOCK:
            why = _ST["why"]
        return "%s: the CPU has been busy for %ds%s" % (
            LABEL,
            int(held),
            " (%s)" % why if why and why != "forced busy" else "",
        )
    except Exception:  # noqa: BLE001
        return ""


def status(now: Optional[float] = None) -> dict:
    """For ``GET /api/system/memory`` → ``gate.cpu``: :func:`read`'s dict
    plus ``busy_for`` (s), the step timings, and ``sessions``: the top
    sessions by CPU use (``[{title, cores}]``, the last sample)."""
    try:
        now = time.time() if now is None else float(now)
        out = dict(read(now))
        out["busy_for"] = (
            round(max(0.0, now - float(out["since"])), 1)
            if out.get("level") == "busy" and out.get("since") is not None
            else 0.0
        )
        out["label"] = LABEL if out.get("level") == "busy" else ""
        out["steps"] = {
            "starts_wait_after": STARTS_WAIT_AFTER,
            "move_after": _move_after(),
            "pause_after": PAUSE_AFTER,
        }
        with _LOCK:
            use = sorted(_USE.items(), key=lambda kv: -kv[1])[:5]
        out["sessions"] = [{"title": t, "cores": round(c, 2)} for t, c in use]
        return out
    except Exception:  # noqa: BLE001
        return {"level": "unknown", "since": None, "busy_for": 0.0, "sessions": []}


def _move_after() -> float:
    try:
        from backend.web.core import placement_offload as _off

        return float(_off.SUSTAIN)
    except Exception:  # noqa: BLE001
        return 180.0


# --------------------------------------------------------------------------- #
# Per-session CPU (step 3's ranking)
# --------------------------------------------------------------------------- #
def set_session_cpu_source(fn: Optional[Callable[[], Dict[str, float]]]) -> None:
    """Tests: ``fn()`` → ``{title: cores}`` replaces the measurement."""
    _SOURCE["fn"] = fn


def _tick_hz() -> float:
    try:
        return float(os.sysconf("SC_CLK_TCK"))  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        return 100.0


def _proc_cpu_s(root: str, pid: int, hz: float) -> Optional[float]:
    """utime + stime + cutime + cstime of ``pid`` in seconds (``/proc``)."""
    try:
        with open(os.path.join(root, str(pid), "stat"), "rb") as fh:
            text = fh.read().decode("ascii", "replace")
        rest = text[text.rindex(")") + 1 :].split()
        return sum(float(rest[i]) for i in (11, 12, 13, 14)) / hz
    except (OSError, ValueError, IndexError):
        return None


def _psutil_cpu_s(pid: int) -> Optional[float]:
    try:
        import psutil  # type: ignore[import-not-found]

        t = psutil.Process(pid).cpu_times()
        return (
            float(t.user)
            + float(t.system)
            + float(getattr(t, "children_user", 0.0) or 0.0)
            + float(getattr(t, "children_system", 0.0) or 0.0)
        )
    except Exception:  # noqa: BLE001
        return None


def _measure(srv: Any = None) -> Dict[str, float]:
    """{title: cpu seconds of its tmux session's whole process tree}."""
    from backend.web.core import memory_watch as _mw

    if srv is None:
        from backend.web import server as srv  # type: ignore[no-redef]
    table, _src = _mw.scan()
    if not table:
        return {}
    kids = _mw._children_map(table)
    panes = _mw.pane_pids()
    root = _mw.PROC_ROOT
    use_proc = os.path.isdir(root)
    hz = _tick_hz()
    out: Dict[str, float] = {}
    for title, name in _mw._sessions(srv):
        stack = [p for p in panes.get(name, ()) if p in table]
        seen: set = set()
        total = 0.0
        while stack:
            pid = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            got = _proc_cpu_s(root, pid, hz) if use_proc else _psutil_cpu_s(pid)
            total += got or 0.0
            stack.extend(k for k in kids.get(pid, ()) if k in table)
        if seen:
            out[title] = total
    return out


def sample(now: Optional[float] = None, srv: Any = None) -> Dict[str, float]:
    """Take one per-session sample → ``{title: cores}`` used since the
    previous one (a session's first sample only primes). Never raises."""
    now = time.time() if now is None else float(now)
    fn = _SOURCE.get("fn")
    try:
        if fn is not None:
            got = {str(k): max(0.0, float(v)) for k, v in (fn() or {}).items()}
            with _LOCK:
                _USE.clear()
                _USE.update(got)
            return dict(got)
        if _under_pytest():
            return {}
        secs = _measure(srv)
    except Exception as err:  # noqa: BLE001
        _info("can't measure per-session CPU (%s)", err)
        return session_cpu()
    with _LOCK:
        for title, s in secs.items():
            prev = _SAMPLES.get(title)
            _SAMPLES[title] = (s, now)
            if prev is None or now <= prev[1]:
                continue
            _USE[title] = max(0.0, (s - prev[0]) / (now - prev[1]))
        for gone in [t for t in _SAMPLES if t not in secs]:
            _SAMPLES.pop(gone, None)
            _USE.pop(gone, None)
        return dict(_USE)


def session_cpu() -> Dict[str, float]:
    """The last sample's ``{title: cores}`` (no new reading)."""
    with _LOCK:
        return dict(_USE)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
def _force(level: Optional[str], since: Optional[float] = None) -> None:
    """Tests: read ``level`` from now on (None: back to the real reading);
    ``since``: when it turned busy (default: the next reading)."""
    with _LOCK:
        _FORCED["level"] = level
        _FORCED["since"] = since
        _ST["checked"] = None


def _reset_for_tests() -> None:
    with _LOCK:
        _FORCED.update(level=None, since=None)
        _ST.update(
            level="unknown",
            since=None,
            over_since=None,
            source="",
            why="",
            psi_some_avg60=None,
            load1=None,
            cores=None,
            checked=None,
            changed=None,
        )
        _SAMPLES.clear()
        _USE.clear()
    _SOURCE["fn"] = None
