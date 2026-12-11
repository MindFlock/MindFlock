"""The agents' cgroups, kept by the server: jobs out of the agent's group,
the fleet's memory cap put on the jobs, and "is this agent stalled".

Incident 2026-12-10 (WSL2, 26 GB): 44 experiment processes started by the
lab sessions held ~20 GB, swap was full, and every terminal froze for
minutes — a keystroke took six minutes to show. The server answered in
milliseconds the whole time; what could not run was each session's agent
CLI, which draws the terminal. Idle agents are the coldest memory on the
box, so they were swapped out first, and the slice's ``MemoryHigh`` slowed
every process under it, agents and jobs alike.

:mod:`backend.providers.agent_limits` now splits each new agent's scope into
``agent/`` (the CLI, with ``memory.low``) and ``jobs/``. Three things are
left for a running server, all here, all on one background thread tick
(:func:`tick`, every :data:`TICK_SECONDS`, never the event loop):

* **The sweep** (:func:`sweep_scope`). A process starts in its parent's
  cgroup, so everything the CLI runs is born in ``agent/``. A process there
  with no controlling terminal is a job (agent CLIs start their commands in
  a new session; the CLI and its stdio MCP servers keep the pane's
  terminal) and is moved to ``jobs/``; its children are born there. A
  command that keeps the terminal stays — and is still under ``agent/``'s
  own ``memory.high``.

* **The governor** (:func:`govern`, :func:`plan`). ``fleet_high`` — the
  memory all agents together may use before being slowed — used to be the
  slice's ``MemoryHigh``, which throttles whoever allocates under it. Now
  the server reads the slice's usage and narrows ``memory.high`` on the
  ``jobs/`` groups to one common level — the biggest give, a small one is
  not touched — until the total fits, and widens them again when it does. A scope that is not split (launched
  before this, or the split failed) is governed whole, as it always was.
  When the server stops, every cap goes back to the per-agent ``high``
  (:func:`release`).

* **Stalled?** (:class:`StallWatch`). The kernel counts, per cgroup, the
  time its tasks spent waiting on memory (``memory.pressure``). After a
  keystroke the terminal websocket compares that counter over
  :data:`STALL_WINDOW_S`: an agent that spent most of it waiting gets a
  ``{"type": "stalled", "stalled": true, "message"}`` frame, which the pane
  draws over the terminal until a later window reads clear — instead of a
  prompt that looks dead while the keys are in fact queued.

Linux with cgroup v2 and a systemd user manager only; everything is a no-op
elsewhere. Off under pytest and with ``MINDFLOCK_AGENT_GOVERNOR=0``.
"""

from __future__ import annotations

import asyncio
import glob
import os
import shutil
import subprocess
import sys
import time
from typing import Callable, Dict, List, Optional, Tuple

from backend import log
from backend.providers import agent_limits

__all__ = [
    "TICK_SECONDS",
    "MIN_UNIT_BYTES",
    "WIDEN_AFTER_S",
    "working_bytes",
    "STALL_WINDOW_S",
    "STALL_SHARE",
    "STALL_MESSAGE",
    "StallWatch",
    "enabled",
    "govern",
    "is_split",
    "plan",
    "release",
    "run_loop",
    "scopes",
    "session_group",
    "slice_dir",
    "stall_micros",
    "sweep_scope",
    "tick",
]

#: How often jobs are moved and the caps recomputed.
TICK_SECONDS = 2.0

#: A governed group is never narrowed below this: enough for a shell and a
#: small tool to keep running, so a squeezed session still answers.
MIN_UNIT_BYTES = 256 * 1024 * 1024

#: Below this share of the budget the groups get the per-agent cap back.
RELAX_SHARE = 0.9
#: Narrowed groups are widened again only after the plan asked for no cap
#: this long in a row.
WIDEN_AFTER_S = 30.0

#: A cap is rewritten only when it moves by more than this share.
REWRITE_SHARE = 0.02

#: How long after a keystroke the agent's stall time is compared over, and
#: the share of that window spent waiting on memory that reads as stalled.
STALL_WINDOW_S = 2.0
STALL_SHARE = 0.3

STALL_MESSAGE = (
    "This agent is stalled on memory — your keys were received and will "
    "show when it catches up"
)

PROC_ROOT = "/proc"

_SLICE: Dict[str, object] = {"at": 0.0, "dir": None}
_SLICE_TTL_S = 300.0


def _info(fmt: str, *args) -> None:
    if log.InfoLog is not None:
        try:
            log.InfoLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def enabled() -> bool:
    """Linux, not under pytest, not switched off."""
    if not sys.platform.startswith("linux"):
        return False
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    off = (os.environ.get("MINDFLOCK_AGENT_GOVERNOR") or "").strip().lower()
    return off not in ("0", "off", "false", "no")


# --- reading and writing cgroup files ---------------------------------------


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="ascii", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _read_int(path: str) -> Optional[int]:
    """A cgroup byte value: an int, ``0`` for ``max``, ``None`` unreadable."""
    raw = _read(path)
    if raw is None:
        return None
    raw = raw.strip()
    if raw == "max":
        return 0
    try:
        return int(raw)
    except ValueError:
        return None


def _write(path: str, value: str) -> bool:
    try:
        with open(path, "w", encoding="ascii") as fh:
            fh.write(value)
        return True
    except OSError:
        return False


def slice_dir(*, refresh: bool = False) -> Optional[str]:
    """The cgroup directory of the agents' slice, or None (no cgroup v2, no
    user manager, no agent launched yet). Asked of systemd once and cached;
    the conventional path is the fallback."""
    now = time.monotonic()
    if (
        not refresh
        and _SLICE["dir"] is not None
        and now - float(_SLICE["at"]) < _SLICE_TTL_S
    ):
        return str(_SLICE["dir"]) if os.path.isdir(str(_SLICE["dir"])) else None
    root = agent_limits.CGROUP_ROOT
    found: Optional[str] = None
    systemctl = shutil.which("systemctl")
    if systemctl:
        try:
            out = subprocess.run(
                [
                    systemctl,
                    "--user",
                    "show",
                    "-p",
                    "ControlGroup",
                    "--value",
                    agent_limits.FLEET_SLICE,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            ).stdout.strip()
            if out.startswith("/") and os.path.isdir(root + out):
                found = root + out
        except (OSError, subprocess.SubprocessError):
            found = None
    if found is None:
        uid = os.getuid()
        guess = os.path.join(
            root,
            "user.slice",
            "user-%d.slice" % uid,
            "user@%d.service" % uid,
            "app.slice",
            agent_limits.FLEET_SLICE,
        )
        if os.path.isdir(guess):
            found = guess
    _SLICE["at"], _SLICE["dir"] = now, found
    return found


def scopes(sdir: str) -> List[str]:
    """Every agent scope directory under the slice."""
    try:
        names = sorted(os.listdir(sdir))
    except OSError:
        return []
    return [
        os.path.join(sdir, n)
        for n in names
        if n.endswith(".scope") and os.path.isdir(os.path.join(sdir, n))
    ]


def is_split(scope: str) -> bool:
    """Whether a scope has its agent and jobs groups, with memory accounted
    in each (the launch's split ran to the end)."""
    if not os.path.isdir(os.path.join(scope, agent_limits.JOBS_GROUP)):
        return False
    if not os.path.isdir(os.path.join(scope, agent_limits.AGENT_GROUP)):
        return False
    sub = _read(os.path.join(scope, "cgroup.subtree_control")) or ""
    return "memory" in sub.split()


# --- the sweep ----------------------------------------------------------------


def _tty_nr(pid: int, proc_root: str = PROC_ROOT) -> Optional[int]:
    """A process's controlling terminal (``0`` = none), None if it is gone.
    ``/proc/<pid>/stat``: the fields after the last ``)`` are state, ppid,
    pgrp, session, tty_nr…"""
    raw = _read(os.path.join(proc_root, str(pid), "stat"))
    if not raw:
        return None
    tail = raw.rpartition(")")[2].split()
    if len(tail) < 5:
        return None
    try:
        return int(tail[4])
    except ValueError:
        return None


def sweep_scope(scope: str, proc_root: str = PROC_ROOT) -> int:
    """Move the jobs of one split scope out of its agent group: every
    process there with no controlling terminal. → how many moved."""
    raw = _read(os.path.join(scope, agent_limits.AGENT_GROUP, "cgroup.procs"))
    if not raw:
        return 0
    dest = os.path.join(scope, agent_limits.JOBS_GROUP, "cgroup.procs")
    moved = 0
    for word in raw.split():
        try:
            pid = int(word)
        except ValueError:
            continue
        if _tty_nr(pid, proc_root) != 0:
            continue  # the CLI's own (it holds the pane's terminal), or gone
        if _write(dest, str(pid)):
            moved += 1
    return moved


# --- the governor -------------------------------------------------------------


def plan(
    usage: Dict[str, int], current: int, fleet_high: int, static: int
) -> Dict[str, int]:
    """The ``memory.high`` each governed group should have, bytes (``0`` =
    no cap). Pure.

    ``usage``: what each governed group holds now. ``current``: what the
    whole slice holds (the agents' own groups included). ``fleet_high``: the
    most the slice should hold before something slows (``0`` = no fleet
    cap). ``static``: the per-agent cap no group ever exceeds (``0`` =
    none).

    The governed groups' budget is ``fleet_high`` less everything else in
    the slice. Comfortably under it (:data:`RELAX_SHARE`), every group has
    the per-agent cap. Otherwise every group gets the SAME cap: the level
    at which, with each group cut down to it, they fit the budget — so the
    big ones give and a small one (an idle agent in an unsplit scope, a
    session running nothing) is not touched. Under the budget that level is
    the biggest group plus an equal share of what is left, so no group can
    take the rest in one tick. Never below :data:`MIN_UNIT_BYTES`."""
    if not usage:
        return {}
    held = sum(usage.values())
    budget = fleet_high - max(0, current - held)
    if fleet_high <= 0 or held <= budget * RELAX_SHARE:
        return {name: static for name in usage}
    sizes = sorted(usage.values())
    if held <= budget:
        level = sizes[-1] + (budget - held) // len(sizes)
    else:
        # Fill from the smallest: groups under the level keep what they hold,
        # the rest share what is left of the budget equally.
        level, left = 0, max(0, budget)
        for i, size in enumerate(sizes):
            level = left // (len(sizes) - i)
            if size > level:
                break
            left -= size
    level = max(MIN_UNIT_BYTES, level)
    if static > 0:
        level = min(level, static)
    return {name: level for name in usage}


def _units(sdir: str) -> List[str]:
    """What the governor caps: a split scope's jobs group, else the scope."""
    out = []
    for scope in scopes(sdir):
        out.append(
            os.path.join(scope, agent_limits.JOBS_GROUP) if is_split(scope) else scope
        )
    return out


def _set_high(unit: str, target: int) -> bool:
    """Write a unit's ``memory.high`` when it differs enough from what is
    there (``target`` 0 = ``max``). → whether it wrote."""
    path = os.path.join(unit, "memory.high")
    now = _read_int(path)
    if now is None:
        return False
    if target <= 0:
        return now != 0 and _write(path, "max")
    if now > 0 and abs(now - target) <= target * REWRITE_SHARE:
        return False
    return _write(path, str(target))


def working_bytes(cdir: str) -> Optional[int]:
    """What the cgroup at ``cdir`` holds that it cannot simply drop:
    ``memory.current`` less its file cache (``active_file`` +
    ``inactive_file`` in ``memory.stat``; shared memory is not on those
    lists and stays counted). None when unreadable; ``memory.current``
    itself when the stat file is.

    The budget is judged on this, not on ``memory.current``: the kernel
    charges every file a job reads to its cgroup, so on 2026-12-11 the
    agents "held 16,000 MB of a 16,932 MB budget" while 7.1 GB of it was
    file cache and 5.2 GB program memory, and the jobs were narrowed 64
    times in 95 minutes with 8-14 GB of the machine available."""
    current = _read_int(os.path.join(cdir, "memory.current"))
    if current is None:
        return None
    cache = 0
    try:
        with open(os.path.join(cdir, "memory.stat"), "r", encoding="ascii") as fh:
            for line in fh:
                key, _, val = line.partition(" ")
                if key in ("active_file", "inactive_file"):
                    cache += int(val)
    except (OSError, ValueError):
        return current
    return max(0, current - cache)


def govern(
    sdir: str,
    limits: Dict[str, int],
    *,
    now: Optional[float] = None,
    state: Optional[dict] = None,
) -> Dict[str, int]:
    """One pass of the governor over the slice at ``sdir``. → ``{"units",
    "current", "held", "narrowed", "wrote"}`` (bytes and counts; ``current``
    and ``held`` are :func:`working_bytes`).

    ``state`` (the tick's): once groups are narrowed they stay narrowed
    until the plan has asked for no cap for :data:`WIDEN_AFTER_S` in a row,
    so a fleet sitting at the line is not capped and uncapped every tick."""
    static = int(limits.get("high", 0))
    usage: Dict[str, int] = {}
    for unit in _units(sdir):
        held = working_bytes(unit)
        if held is not None:
            usage[unit] = held
    current = working_bytes(sdir) or 0
    targets = plan(usage, current, int(limits.get("fleet_high", 0)), static)
    wants = sum(1 for t in targets.values() if t != static)
    if state is not None:
        now = time.monotonic() if now is None else now
        if wants:
            state["narrowed_at"] = now
            state["held_narrow"] = True
        elif state.get("held_narrow"):
            if now - float(state.get("narrowed_at") or 0.0) < WIDEN_AFTER_S:
                # Leave the caps as they are: not widened yet.
                return {
                    "units": len(usage),
                    "current": current,
                    "held": sum(usage.values()),
                    "narrowed": int(state.get("narrowed_n") or 1),
                    "wrote": 0,
                }
            state["held_narrow"] = False
        state["narrowed_n"] = wants
    wrote = sum(1 for unit, target in targets.items() if _set_high(unit, target))
    return {
        "units": len(usage),
        "current": current,
        "held": sum(usage.values()),
        "narrowed": wants,
        "wrote": wrote,
    }


def release(sdir: Optional[str] = None, limits: Optional[Dict[str, int]] = None) -> int:
    """Server stop: put the per-agent cap back on every governed group, so
    nothing stays narrowed with nobody left to widen it. → how many."""
    sdir = slice_dir() if sdir is None else sdir
    if not sdir:
        return 0
    limits = agent_limits.resolved_limits() if limits is None else limits
    static = int(limits.get("high", 0))
    return sum(1 for unit in _units(sdir) if _set_high(unit, static))


_STATE = {"narrowed": False}


def tick(sdir: Optional[str] = None, limits: Optional[Dict[str, int]] = None) -> dict:
    """One pass: sweep every split scope, then govern. Blocking (file reads
    and writes under ``/sys/fs/cgroup`` and ``/proc``): off the event loop.
    Never raises."""
    try:
        sdir = slice_dir() if sdir is None else sdir
        if not sdir:
            return {}
        moved = 0
        for scope in scopes(sdir):
            if is_split(scope):
                moved += sweep_scope(scope)
        cfg = agent_limits.config()
        if not cfg.get("enabled", True):
            return {"moved": moved}
        limits = agent_limits.resolved_limits(cfg) if limits is None else limits
        res = govern(sdir, limits, state=_STATE)
        res["moved"] = moved
        narrowed = res["narrowed"] > 0
        if narrowed != _STATE["narrowed"]:
            _STATE["narrowed"] = narrowed
            _info(
                "agent memory: %s (agents hold %d MB of a %d MB budget, %d groups narrowed)",
                "slowing jobs" if narrowed else "jobs back to their own caps",
                res["current"] >> 20,
                int(limits.get("fleet_high", 0)) >> 20,
                res["narrowed"],
            )
        return res
    except Exception:  # noqa: BLE001 — a guard never takes the server down
        return {}


async def run_loop(interval: Optional[float] = None) -> None:
    """The server's background task: :func:`tick` on a thread every
    :data:`TICK_SECONDS`; :func:`release` when the server stops."""
    try:
        while True:
            await asyncio.to_thread(tick)
            await asyncio.sleep(TICK_SECONDS if interval is None else interval)
    finally:
        try:
            release()
        except Exception:  # noqa: BLE001
            pass


# --- stalled on memory? -------------------------------------------------------


def session_group(session_name: str, sdir: Optional[str] = None) -> Optional[str]:
    """The cgroup whose stall time speaks for a session's agent: the agent
    group of its newest scope that still has processes, else that scope."""
    sdir = slice_dir() if sdir is None else sdir
    if not sdir:
        return None
    safe = agent_limits._UNIT_SAFE.sub("_", session_name or "agent")[:80] or "agent"
    best: Tuple[int, Optional[str]] = (-1, None)
    for scope in glob.glob(
        os.path.join(glob.escape(sdir), "mindflock-%s-*.scope" % glob.escape(safe))
    ):
        stamp = os.path.basename(scope)[len("mindflock-%s-" % safe) : -len(".scope")]
        if not stamp.isdigit():
            continue  # a longer session name that starts the same
        if int(stamp) > best[0]:
            best = (int(stamp), scope)
    scope = best[1]
    if scope is None:
        return None
    return os.path.join(scope, agent_limits.AGENT_GROUP) if is_split(scope) else scope


def stall_micros(group: Optional[str]) -> Optional[int]:
    """Microseconds the group's tasks have spent waiting on memory since it
    was made (``memory.pressure``, the ``some`` line's ``total``), or None
    (no group, no pressure accounting in this kernel)."""
    if not group:
        return None
    raw = _read(os.path.join(group, "memory.pressure"))
    if not raw:
        return None
    for line in raw.splitlines():
        if line.startswith("some "):
            for word in line.split():
                if word.startswith("total="):
                    try:
                        return int(word[6:])
                    except ValueError:
                        return None
    return None


class StallWatch:
    """One terminal websocket's "is the agent stalled on memory" check.

    :meth:`note_input` (on the event loop, for every human input frame)
    starts a check when none runs: read the agent's stall counter now and
    again each :data:`STALL_WINDOW_S`; a window in which it spent at least
    :data:`STALL_SHARE` waiting tells the client so (``tell`` gets the
    frame), and the first window after that reads clear tells it that.
    The check ends once the agent is clear and nothing has been typed for a
    window. Reads run off the loop. A session with no cgroup to read (macOS,
    no user manager) never says anything."""

    def __init__(
        self,
        session_name: str,
        tell: Callable[[dict], None],
        *,
        read: Optional[Callable[[], Optional[int]]] = None,
        window: float = STALL_WINDOW_S,
    ) -> None:
        self._session = session_name
        self._tell = tell
        self._read = read or (lambda: stall_micros(session_group(self._session)))
        self._window = window
        self._task: Optional[asyncio.Task] = None
        self._typed = 0.0
        self._stalled = False
        self._unreadable = not enabled() and read is None

    def note_input(self) -> None:
        if self._unreadable:
            return
        self._typed = time.monotonic()
        if self._task is None or self._task.done():
            try:
                self._task = asyncio.get_running_loop().create_task(self._run())
            except RuntimeError:
                self._task = None

    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _say(self, stalled: bool) -> None:
        if stalled == self._stalled:
            return
        self._stalled = stalled
        frame = {"type": "stalled", "stalled": stalled}
        if stalled:
            frame["message"] = STALL_MESSAGE
        try:
            self._tell(frame)
        except Exception:  # noqa: BLE001 — the socket is going away
            pass

    async def _run(self) -> None:
        at, was = time.monotonic(), await asyncio.to_thread(self._read)
        if was is None:
            self._unreadable = True
            return
        while True:
            await asyncio.sleep(self._window)
            now, total = time.monotonic(), await asyncio.to_thread(self._read)
            if total is None:
                self._say(False)
                return
            share = (total - was) / 1e6 / max(1e-3, now - at)
            self._say(share >= STALL_SHARE)
            if not self._stalled and now - self._typed >= self._window:
                return
            at, was = now, total
