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
  :data:`STARTS_WAIT_AFTER` s (30 s, as memory's step 1), at most
  :data:`PAUSE_MAX` s per busy stretch (core.turn_pause.cpu_starts_hold, the
  turn pause's own clock): then they go on, spaced and capped as always;
* step 2, idle sessions sleep: NEVER for CPU (sleeping an idle session frees
  memory, not CPU);
* step 3, propose moving one session to an opted-in device: busy for
  :data:`placement_offload.SUSTAIN` s (180 s), and only while MindFlock's
  own sessions are a meaningful part of the load (:func:`ours`), and only
  for a session measured at :data:`CANDIDATE_MIN_CORES` or more;
* step 4, pause new turns: busy for :data:`PAUSE_AFTER` s (300 s), 2 min
  after step 3 last started a move, and only while MindFlock's own
  sessions are a meaningful part of the load (core.turn_pause). It lasts at
  most :data:`PAUSE_MAX` s per busy stretch. A person typing is never held.

Every step releases at the first reading that is not busy.

**MindFlock's share** (:func:`ours`). A laptop that runs a build or a test
suite in a person's own terminal reads busy for minutes, and moving or
pausing MindFlock's sessions cannot ease load MindFlock did not create. So
steps 3 and 4 act for CPU only when the cores MindFlock's sessions used
(the last per-session sample, summed) are at least :data:`OURS_MIN_CORES`
(1 core) AND at least :data:`OURS_MIN_SHARE` (a quarter) of the cores in use
on the machine (cpu_pressure's ``util`` × cores; the core count when the use
can't be read). Nothing measured means not meaningful: no step acts.

**Per-session CPU** (:func:`session_cpu`): cores each session's process tree
used since the last sample (``/proc/<pid>/stat`` utime + stime, children
reaped included; psutil off ``/proc``), sampled by step 3's watch while the
level is busy. Tests replace it with :func:`set_session_cpu_source`.

Under pytest the level is ``unknown`` unless a test forces one
(:func:`_force`) or passes a reading: a test never reads the real load.
On the event loop nothing here reads the machine: :func:`read` answers from
the last reading and :func:`sample` from the last sample, and the new one
is taken on a thread of its own (core.loop_guard).
Stdlib only at import. Never raises out of a public call.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from backend.web.core import loop_guard as _loop_guard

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
    "ours",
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
#: Step 4: a CPU pause lasts at most this long (s); then turns go on and the
#: CPU does not pause them again until it has read not busy for
#: :data:`NOT_BUSY_CLEAR` s. Every turn
#: running when it began has finished well within it, so a CPU still busy
#: after it, with MindFlock starting nothing, is busy with work that is not
#: MindFlock's.
PAUSE_MAX = 600.0
#: The 10-minute limit's stretch (and its spent mark) ends only once the CPU
#: has read not busy for this long (s) without a break: a short dip is not
#: the end of a busy stretch, and after a restart a machine that measures
#: the load reads ``ok`` for its first :data:`LOAD_SUSTAIN` s however busy
#: it is (core.turn_pause._cpu_limit). ``unknown`` never counts.
NOT_BUSY_CLEAR = 2 * LOAD_SUSTAIN
#: Step 3: a session is a CPU candidate only with a measured use of at
#: least this many cores. An agent between turns (a CLI waiting on the
#: network) uses a few hundredths of a core; anything compiling or testing
#: uses one or more. Half a core is clear of the first and under the second,
#: and moving less could not ease a busy machine.
CANDIDATE_MIN_CORES = 0.5
#: Steps 3 and 4 act for CPU only while MindFlock's sessions together use at
#: least this many cores and this share of the cores in use (:func:`ours`):
#: under a quarter, stopping every one of them still leaves three quarters
#: of the load, which is not MindFlock's to ease.
OURS_MIN_CORES = 1.0
OURS_MIN_SHARE = 0.25
#: :func:`ours` takes a new per-session sample when the last is this old (s).
SAMPLE_EVERY = 25.0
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
    "util": None,
    "checked": None,
    "changed": None,
}
#: Tests: {"level": forced level or None, "since": when it turned busy,
#: "cores", "util": the machine a forced reading describes}.
_FORCED: Dict[str, Any] = {"level": None, "since": None, "cores": 8, "util": None}
#: title -> (cpu seconds of its tree, when read); title -> cores.
_SAMPLES: Dict[str, tuple] = {}
_USE: Dict[str, float] = {}
#: When :func:`sample` last ran (None: never).
_SAMPLED: Dict[str, Optional[float]] = {"at": None}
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
        "util": _ST["util"],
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
            _ST["cores"] = _FORCED.get("cores")
            _ST["util"] = _FORCED.get("util")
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
        _ST["util"] = (snap or {}).get("util") if isinstance(snap, dict) else None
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
    "cores", "util", "at"}``, read at most every :data:`OBSERVE_EVERY` s. A fake
    clock (``now``) older than the last reading reads again."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        checked = _ST["checked"]
        if checked is not None and 0 <= now - float(checked) < OBSERVE_EVERY:
            return _public_locked()
        if _loop_guard.on_loop() and _FORCED.get("level") is None:
            # Never a reading on the event loop: the last one, and the next
            # on a thread (a forced test reading costs nothing).
            out = _public_locked()
        else:
            out = None
    if out is not None:
        _loop_guard.soon("cpu-level", lambda: observe(now))
        return out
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
    :data:`STARTS_WAIT_AFTER`, ok, or unknown; or the CPU has held starts
    for :data:`PAUSE_MAX` s in this busy stretch already:
    core.turn_pause.cpu_starts_hold)."""
    try:
        now = time.time() if now is None else float(now)
        r = read(now)
        busy = r.get("level") == "busy" and r.get("since") is not None
        held = max(0.0, now - float(r["since"])) if busy else 0.0
        from backend.web.core import turn_pause as _tp

        if not _tp.cpu_starts_hold(
            held >= STARTS_WAIT_AFTER,
            busy,
            r.get("since"),
            now,
            # An unknown reading changes nothing on the clock.
            level="unknown" if r.get("level") in (None, "", "unknown") else None,
        ):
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
            "pause_max": PAUSE_MAX,
            "candidate_min_cores": CANDIDATE_MIN_CORES,
        }
        out["ours"] = ours(now, fresh=False)
        # Step 1's 10 minutes (core.turn_pause.starts_status).
        try:
            from backend.web.core import turn_pause as _tp

            out["starts"] = _tp.starts_status(now)
        except Exception:  # noqa: BLE001
            out["starts"] = {"since": None, "spent": False}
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
    if fn is None and _loop_guard.on_loop():
        # Walking every session's process tree never runs on the event loop.
        _loop_guard.soon("cpu-sample", lambda: sample(now, srv))
        return session_cpu()
    with _LOCK:
        _SAMPLED["at"] = now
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


def ours(
    now: Optional[float] = None,
    *,
    fresh: bool = True,
    extra: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """How much of the load is MindFlock's own: ``{"cores"`` (its sessions'
    measured cores, summed), ``"in_use"`` (cores in use on the machine),
    ``"share"`` (cores / in_use, at most 1; None when nothing is measured),
    ``"measured"`` (sessions measured), ``"meaningful"`` (at least
    :data:`OURS_MIN_CORES` and :data:`OURS_MIN_SHARE`), ``"words"}``.

    ``fresh``: take a new per-session sample first when the last one is
    older than :data:`SAMPLE_EVERY` s (a first sample only primes, so it
    measures nothing yet). ``extra``: ``{title: cores}`` measured elsewhere
    (fair-share's rates) for sessions this sample has not measured. Never
    raises: anything unreadable is "not
    meaningful", and no step acts on it."""
    now = time.time() if now is None else float(now)
    try:
        if fresh:
            with _LOCK:
                at = _SAMPLED["at"]
            if at is None or not 0 <= now - float(at) < SAMPLE_EVERY:
                sample(now)
        r = read(now)
        with _LOCK:
            use = dict(_USE)
        for t, c in (extra or {}).items():
            use.setdefault(str(t), max(0.0, float(c)))
        total = round(sum(use.values()), 2)
        try:
            cores = float(r.get("cores") or 0) or None
        except (TypeError, ValueError):
            cores = None
        util = r.get("util")
        in_use = None
        if cores:
            in_use = (
                cores * max(0.0, min(100.0, float(util))) / 100.0
                if isinstance(util, (int, float))
                else cores
            )
        share = None
        if use and in_use:
            share = round(min(1.0, total / in_use), 2)
        ok = bool(
            share is not None and total >= OURS_MIN_CORES and share >= OURS_MIN_SHARE
        )
        if not use:
            words = "MindFlock's sessions are not measured yet"
        else:
            words = "MindFlock's sessions use %.1f of %s cores in use" % (
                total,
                "%.1f" % in_use if in_use else "?",
            )
        return {
            "cores": total,
            "in_use": None if in_use is None else round(in_use, 2),
            "share": share,
            "measured": len(use),
            "meaningful": ok,
            "words": words,
        }
    except Exception as err:  # noqa: BLE001
        return {
            "cores": 0.0,
            "in_use": None,
            "share": None,
            "measured": 0,
            "meaningful": False,
            "words": "MindFlock's share can't be read (%s)" % err,
        }


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
def _force(
    level: Optional[str],
    since: Optional[float] = None,
    *,
    cores: Optional[int] = 8,
    util: Optional[float] = None,
) -> None:
    """Tests: read ``level`` from now on (None: back to the real reading);
    ``since``: when it turned busy (default: the next reading); ``cores`` /
    ``util``: the machine the reading describes (8 cores, use unread)."""
    with _LOCK:
        _FORCED.update(level=level, since=since, cores=cores, util=util)
        _ST["checked"] = None


def _reset_for_tests() -> None:
    with _LOCK:
        _FORCED.update(level=None, since=None, cores=8, util=None)
        _ST.update(
            level="unknown",
            since=None,
            over_since=None,
            source="",
            why="",
            psi_some_avg60=None,
            load1=None,
            cores=None,
            util=None,
            checked=None,
            changed=None,
        )
        _SAMPLES.clear()
        _USE.clear()
        _SAMPLED["at"] = None
    _SOURCE["fn"] = None
