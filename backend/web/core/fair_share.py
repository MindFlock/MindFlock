"""Fair share of the CPU between sessions: heavy work steps back, new and
small work gets room, nothing is killed or capped.

Incident 2026-12-14 (8 cores, WSL2): long agent commands piled up until the
load average read 34 and every agent crawled. The CPU gauge
(:mod:`backend.cpu_pressure`) and the long-command watch
(:mod:`backend.web.core.long_commands`) now say so; this module acts on it,
the way the owner asked: serve work in the order it came, but when long,
CPU-heavy jobs hold the machine and a small new job comes in, make room for
it without destroying anything. Measurements and the full design:
docs/scheduling.md.

**How.** Every agent runs in its own systemd user scope
(``mindflock-<tmux name>-<ms>.scope`` in ``app-mindflock.slice``,
:mod:`backend.providers.agent_limits`), and on cgroup v2 the scope's
``CPUWeight`` can be changed live with ``systemctl --user set-property
--runtime``. A weight is a share, not a cap: a scope at weight 20 still gets
every cycle nobody else wants (measured: a demoted job alone used 1.85 of 2
CPUs, 1.87 at the default), and loses only when others are waiting. Nothing
here ever sets ``CPUQuota``, ``MemoryMax`` or anything else that throttles
an idle machine or kills.

Every :data:`TICK_SECONDS` (:func:`tick`, on a thread):

* **Measure.** Each scope's CPU use (``cpu.stat`` ``usage_usec``, smoothed
  over :data:`EWMA_S`), the long-command watch's rows, the machine's CPU
  level, and when a person last typed into the session.
* **Heavy** (with hysteresis, :func:`update_heavy`): a scope that kept
  :data:`HEAVY_CORES` busy for :data:`HEAVY_AFTER_S`, or at once when one of
  its long commands is CPU-bound (it has already run past
  ``general.long_command_minutes``). It stops being heavy only after
  :data:`CALM_AFTER_S` under :data:`CALM_CORES`.
* **Decide** (:func:`plan`, pure). Only while the CPU reads busy or
  overloaded (and until it has read ok for :data:`RESTORE_AFTER_S`): heavy
  scopes step back — the one that started first to :data:`FIRST_HEAVY_WEIGHT`,
  later ones to :data:`HEAVY_WEIGHT` (first come, first served among the
  heavy too) — and a scope younger than :data:`NEW_GRACE_S` gets
  :data:`BOOST_WEIGHT`. A session a person typed into in the last
  :data:`TOUCH_GRACE_S`, a pinned one ("never slow down") and one given
  "full speed" keep the default. Otherwise every weight is the default.
* **Agent first in its own scope** (:func:`ensure_agent_first`). A split
  scope (``agent/`` + ``jobs/``, agent_limits) gets the cpu controller on
  its split with ``agent/`` at :data:`AGENT_WEIGHT`: the CLI that draws the
  terminal is served before its own heavy jobs (measured: the probe's p50
  went 7.3 → 2.5 ms beside four burners). Also work-conserving.

**Never touched:** the MindFlock server (a scope holding it is skipped),
anything outside ``mindflock-*.scope`` (a person's own terminal, the tmux
server, every other process), a scope whose session this server does not
know, and memory: the memory guard
(:mod:`backend.web.core.agent_cgroups`, :mod:`backend.web.core.memory_shield`)
already owns ``memory.high``.

**Reversible.** :func:`reset_all` puts every agent scope back to the
default weight and takes the cpu controller off the splits; it runs when the
loop starts (clearing whatever a crashed server left), when it stops, and
when the setting is turned off. Only this module sets ``CPUWeight`` on agent
scopes, so any other value found there is its own.

**Fallback** (Linux without a systemd user manager): ``MINDFLOCK_FAIR_SHARE_RENICE=1``
renices a heavy session's long commands to nice :data:`RENICE_TO`. Off by
default, because an unprivileged process cannot lower a nice value again
(``RLIMIT_NICE`` 0 here): "full speed" could not undo it. macOS and native
Windows: nothing yet (docs/scheduling.md, phase 2).

``general.fair_share`` (``None`` = on) turns it off;
``MINDFLOCK_FAIR_SHARE=0`` too. Off under pytest; a test builds a
:class:`Scheduler` with a fake cgroup root and a fake ``systemctl``.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from backend import log

__all__ = [
    "AGENT_WEIGHT",
    "BOOST_WEIGHT",
    "DEFAULT_WEIGHT",
    "FIRST_HEAVY_WEIGHT",
    "HEAVY_WEIGHT",
    "SCHED",
    "Scheduler",
    "Unit",
    "enabled",
    "ask_placement",
    "for_session",
    "full_speed",
    "headroom",
    "log_decision",
    "offload_candidates",
    "read_decisions",
    "set_placement_hook",
    "plan",
    "reset_all",
    "run_loop",
    "set_pinned",
    "status",
    "tick",
    "update_heavy",
]

#: How often the scheduler looks.
TICK_SECONDS = 5.0

#: Weights (systemd's CPUWeight: 1..10000, default 100). Relative shares.
DEFAULT_WEIGHT = 100
BOOST_WEIGHT = 200
FIRST_HEAVY_WEIGHT = 50
HEAVY_WEIGHT = 20
#: ``agent/`` inside a split scope, against ``jobs/`` at the default.
AGENT_WEIGHT = 1000

#: A scope is heavy after keeping this many cores busy for HEAVY_AFTER_S…
HEAVY_CORES = 1.0
HEAVY_AFTER_S = 120.0
#: …and calm again after CALM_AFTER_S under CALM_CORES.
CALM_CORES = 0.5
CALM_AFTER_S = 60.0
#: A long command at or over this CPU share makes its session heavy at once.
LONG_BUSY_PCT = 50.0
#: Smoothing of the per-scope CPU rate (seconds).
EWMA_S = 20.0
#: A new scope is boosted this long after it started.
NEW_GRACE_S = 300.0
#: A session a person typed into keeps the default weight this long.
TOUCH_GRACE_S = 120.0
#: Weights go back to the default once the CPU has read ok this long.
RESTORE_AFTER_S = 60.0

#: The renice fallback's nice value.
RENICE_TO = 10

#: Memory soft caps (``MemoryHigh`` on a split scope: the kernel reclaims
#: above it — moves cold pages to swap — and never kills). Put on at most
#: MEM_CAP_MAX sessions, biggest first, each holding at least
#: MEM_CAP_MIN_BYTES, at MEM_CAP_SHARE of what it holds (never under
#: MEM_CAP_FLOOR); lifted once memory has read ok for MEM_RESTORE_AFTER_S.
MEM_CAP_MAX = 3
MEM_CAP_MIN_BYTES = 512 * 1024 * 1024
MEM_CAP_SHARE = 0.8
MEM_CAP_FLOOR = 256 * 1024 * 1024
MEM_RESTORE_AFTER_S = 60.0

#: A heavy session becomes an offload candidate (for device placement) once
#: the CPU has read overloaded this long despite the demotion.
OFFLOAD_AFTER_S = 180.0

#: Offload candidates are offered to device placement at most this often.
OFFER_EVERY_S = 60.0

#: The shared decision log rotates past this size.
LOG_MAX_BYTES = 2 * 1024 * 1024

CGROUP_ROOT = "/sys/fs/cgroup"
_SCOPE_RE = re.compile(r"^mindflock-(.+)-(\d+)\.scope$")
_AGENT, _JOBS = "agent", "jobs"


def _info(fmt: str, *args) -> None:
    if log.InfoLog is not None:
        try:
            log.InfoLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def _env_off(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("0", "off", "false", "no")


def enabled() -> bool:
    """Whether the server runs the loop at all: Linux, not under pytest,
    ``MINDFLOCK_FAIR_SHARE`` not 0. The setting is read every tick."""
    if not sys.platform.startswith("linux"):
        return False
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return not _env_off("MINDFLOCK_FAIR_SHARE")


_SETTING: Dict[str, object] = {"at": -1e18, "val": True}


def setting_on() -> bool:
    """``general.fair_share``: ``None`` (never set) reads as ON. Re-read at
    most every 10 s. Never raises (a LOCAL import)."""
    now = time.monotonic()
    if now - float(_SETTING["at"]) >= 10.0:  # type: ignore[arg-type]
        val = True
        try:
            from backend.config.settings import load_settings

            v = getattr(load_settings().general, "fair_share", None)
            val = v is not False
        except Exception:  # noqa: BLE001 — the default stands
            val = True
        _SETTING.update({"at": now, "val": val})
    return bool(_SETTING["val"])


# --------------------------------------------------------------------------- #
# cgroup files
# --------------------------------------------------------------------------- #
def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="ascii", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _write(path: str, value: str) -> bool:
    try:
        with open(path, "w", encoding="ascii") as fh:
            fh.write(value)
        return True
    except OSError:
        return False


def usage_usec(cdir: str) -> Optional[int]:
    """CPU time the cgroup's tasks used since it was made (``cpu.stat``)."""
    raw = _read(os.path.join(cdir, "cpu.stat"))
    if not raw:
        return None
    for line in raw.splitlines():
        if line.startswith("usage_usec "):
            try:
                return int(line.split()[1])
            except ValueError:
                return None
    return None


def read_weight(cdir: str) -> Optional[int]:
    raw = _read(os.path.join(cdir, "cpu.weight"))
    try:
        return int(raw.strip()) if raw else None
    except ValueError:
        return None


def _words(path: str) -> List[str]:
    return (_read(path) or "").split()


# --------------------------------------------------------------------------- #
# the decision (pure)
# --------------------------------------------------------------------------- #
@dataclass
class Unit:
    """One agent scope as the scheduler tracks it."""

    name: str  # the scope directory's name, also the systemd unit
    path: str  # its cgroup directory
    title: str  # the session's title
    born: float  # epoch seconds, from the unit name
    rate: float = 0.0  # smoothed cores used
    last_usage: Optional[int] = None
    last_at: Optional[float] = None
    heavy: bool = False
    over_since: Optional[float] = None
    calm_since: Optional[float] = None
    heavy_since: Optional[float] = None
    long_busy: bool = False
    weight: int = DEFAULT_WEIGHT  # what this module last set
    why: str = ""
    full_speed: bool = False  # "Give it full speed": for this launch
    mem_cap: int = 0  # the MemoryHigh this module put on the scope (0 = none)
    mem_why: str = ""
    rss_mb: Optional[int] = None  # what it holds, less file cache
    turn_idle: bool = False  # its agent is between turns
    background: bool = True  # nobody typed into it for TOUCH_GRACE_S

    def public(self) -> dict:
        """The shape device placement reads (``heavy`` / ``offload``)."""
        return {
            "title": self.title,
            "cpu_pct": round(self.rate * 100.0, 1),
            "rss_mb": self.rss_mb,
            "background": self.background,
            "turn_idle": self.turn_idle,
            "cores": round(self.rate, 2),
            "weight": self.weight,
            "since": self.heavy_since,
        }


def update_heavy(u: Unit, rate: float, long_busy: bool, now: float) -> bool:
    """Move ``u``'s heavy flag with hysteresis. Heavy: ``rate`` ≥
    :data:`HEAVY_CORES` for :data:`HEAVY_AFTER_S`, or at once with a
    CPU-bound long command (and at least :data:`CALM_CORES`). Calm again:
    under :data:`CALM_CORES` for :data:`CALM_AFTER_S`. Between the lines the
    flag holds. → the flag."""
    u.long_busy = long_busy
    if rate >= HEAVY_CORES or (long_busy and rate >= CALM_CORES):
        u.calm_since = None
        if u.over_since is None:
            u.over_since = now
        if not u.heavy and (long_busy or now - u.over_since >= HEAVY_AFTER_S):
            u.heavy, u.heavy_since = True, now
    elif rate < CALM_CORES:
        u.over_since = None
        if u.heavy:
            if u.calm_since is None:
                u.calm_since = now
            if now - u.calm_since >= CALM_AFTER_S:
                u.heavy, u.calm_since, u.heavy_since = False, None, None
    else:
        u.over_since = None
        u.calm_since = None
    return u.heavy


def _span(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    if m < 1:
        return "%ds" % int(max(0, seconds))
    if m < 90:
        return "%d min" % m
    return "%dh %02dm" % (m // 60, m % 60)


def plan(
    units: Sequence[Unit],
    *,
    active: bool,
    level: str,
    now: float,
    pinned: Sequence[str] = (),
    touched: Optional[Dict[str, float]] = None,
) -> Dict[str, Tuple[int, str]]:
    """``{unit name: (CPUWeight, why)}`` for every unit. ``why`` is non-empty
    only for a slowed one: the tooltip's words. Pure.

    ``active``: the CPU is (or was, within :data:`RESTORE_AFTER_S`) busy or
    overloaded. Inactive: everything at the default."""
    touched = touched or {}
    pins = set(pinned)
    out: Dict[str, Tuple[int, str]] = {}
    if not active:
        return {u.name: (DEFAULT_WEIGHT, "") for u in units}

    def exempt(u: Unit) -> bool:
        t = touched.get(u.title)
        return (
            u.title in pins
            or u.full_speed
            or (t is not None and now - t < TOUCH_GRACE_S)
        )

    heavy = sorted(
        (u for u in units if u.heavy and not exempt(u)), key=lambda u: (u.born, u.name)
    )
    for rank, u in enumerate(heavy):
        w = FIRST_HEAVY_WEIGHT if rank == 0 else HEAVY_WEIGHT
        what = "a long command" if u.long_busy else "its commands"
        # how long it has been over the line: a long command already ran
        # past the watch's threshold; otherwise it was heavy for HEAVY_AFTER_S
        # before it was marked
        lead = 0.0 if u.long_busy else HEAVY_AFTER_S
        busy_for = lead + max(0.0, now - (u.heavy_since or now))
        why = (
            "Slowed to make room: %s kept %.1f CPU cores busy for %s while the "
            "machine was %s. Other sessions get the CPU first; this one still "
            "uses every cycle they leave idle. Nothing was stopped."
            % (
                what,
                max(u.rate, CALM_CORES),
                _span(busy_for),
                level if level in ("busy", "overloaded") else "busy",
            )
        )
        if rank > 0:
            why += " It started after another heavy session, which goes first."
        out[u.name] = (w, why)
    for u in units:
        if u.name in out:
            continue
        if not exempt(u) and not u.heavy and now - u.born < NEW_GRACE_S:
            out[u.name] = (BOOST_WEIGHT, "")
        else:
            out[u.name] = (DEFAULT_WEIGHT, "")
    return out


# --------------------------------------------------------------------------- #
# the scheduler
# --------------------------------------------------------------------------- #
def _default_run(argv: List[str]) -> int:
    try:
        return subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        ).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def store_path() -> str:
    """``$MINDFLOCK_FAIR_SHARE_FILE``, else ``<config dir>/fair_share.json``
    (the pinned sessions)."""
    env = os.environ.get("MINDFLOCK_FAIR_SHARE_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "fair_share.json"), "fair share"
    )


class Scheduler:
    """The fair-share scheduler. One per server (:data:`SCHED`); a test makes
    its own with a fake slice directory and a fake ``run`` (systemctl)."""

    def __init__(
        self,
        *,
        slice_dir: Optional[Callable[[], Optional[str]]] = None,
        run: Optional[Callable[[List[str]], int]] = None,
        clock: Callable[[], float] = time.time,
        own_cgroup: Optional[str] = None,
        store: Optional[Callable[[], str]] = None,
        logger: Optional[Callable[..., None]] = None,
        offer: Optional[Callable[[List[dict]], None]] = None,
    ) -> None:
        self._slice_dir = slice_dir or _agent_slice_dir
        self._run = run or _default_run
        self._clock = clock
        self._own = own_cgroup if own_cgroup is not None else _own_cgroup()
        self._store = store or store_path
        self._lock = threading.Lock()
        self.units: Dict[str, Unit] = {}
        self.active = False
        self.ok_since: Optional[float] = None
        self.level = "unknown"
        self.mode = "off"
        self.reniced: Dict[int, int] = {}  # pid → nice it had
        self.reniced_titles: Dict[str, str] = {}  # title → why (fallback)
        self.full_speed_titles: set = set()
        self._pins: Optional[List[str]] = None
        self.last_tick: Optional[float] = None
        self.mem_active = False
        self.mem_ok_since: Optional[float] = None
        self.overloaded_since: Optional[float] = None
        self._idle: Callable[[str], bool] = lambda title: False
        self._touched: Dict[str, float] = {}
        self._logger = logger or log_decision
        self._offer = offer
        self.offered_at: Optional[float] = None

    # -- pins ---------------------------------------------------------------
    def pins(self) -> List[str]:
        if self._pins is None:
            try:
                with open(self._store(), encoding="utf-8") as fh:
                    data = json.load(fh)
                got = data.get("pinned") if isinstance(data, dict) else None
                self._pins = [str(t) for t in got] if isinstance(got, list) else []
            except (OSError, ValueError):
                self._pins = []
        return list(self._pins)

    def set_pinned(self, title: str, pinned: bool) -> bool:
        with self._lock:
            cur = self.pins()
            if pinned and title not in cur:
                cur.append(title)
            if not pinned:
                cur = [t for t in cur if t != title]
            path = self._store()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, "pinned": sorted(cur)}, fh, indent=1)
            os.replace(tmp, path)
            self._pins = cur
            self._log(
                "pin" if pinned else "unpin",
                title,
                (
                    "a person asked never to slow it down"
                    if pinned
                    else "a person allowed slowing it again"
                ),
            )
            if pinned:
                for u in self.units.values():
                    if u.title == title:
                        self._apply(u, DEFAULT_WEIGHT, "")
                        if u.mem_cap and self._set_mem_high(u, None):
                            u.mem_cap, u.mem_why = 0, ""
        return pinned

    def rename(self, old: str, new: str) -> None:
        """A session rename (core.rename): its pin and its tracked scopes
        follow the new title."""
        with self._lock:
            if old in self.pins():
                cur = [new if t == old else t for t in self.pins()]
                path = self._store()
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"version": 1, "pinned": sorted(set(cur))}, fh, indent=1)
                os.replace(tmp, path)
                self._pins = sorted(set(cur))
            for u in self.units.values():
                if u.title == old:
                    u.title = new
            if old in self.reniced_titles:
                self.reniced_titles[new] = self.reniced_titles.pop(old)
            if old in self.full_speed_titles:
                self.full_speed_titles.discard(old)
                self.full_speed_titles.add(new)

    # -- discovery -------------------------------------------------------------
    def _protected(self, path: str) -> bool:
        """The server's own cgroup is (inside) this scope."""
        own = self._own or ""
        return bool(own) and (own == path or own.startswith(path.rstrip("/") + "/"))

    def scan(self, titles: Dict[str, str]) -> List[Unit]:
        """The agent scopes in the slice whose session this server knows
        (``titles``: ``{scope-safe name: title}``), the server's own never."""
        sdir = self._slice_dir()
        if not sdir:
            return []
        try:
            names = sorted(os.listdir(sdir))
        except OSError:
            return []
        seen = set()
        out = []
        for name in names:
            m = _SCOPE_RE.match(name)
            path = os.path.join(sdir, name)
            if not m or not os.path.isdir(path) or self._protected(path):
                continue
            title = titles.get(m.group(1))
            if not title:
                continue  # not a session of this server: never touched
            seen.add(name)
            u = self.units.get(name)
            if u is None:
                u = Unit(
                    name=name, path=path, title=title, born=int(m.group(2)) / 1000.0
                )
                cur = read_weight(path)
                if cur is not None:
                    u.weight = cur
                self.units[name] = u
            out.append(u)
        for name in list(self.units):
            if name not in seen:
                del self.units[name]
        return out

    # -- acting ---------------------------------------------------------------
    def _set_weight(self, u: Unit, weight: int) -> bool:
        """Put ``weight`` on the scope: ``systemctl --user set-property
        --runtime`` (IOWeight too where the io controller is there), else
        the file. → whether it is there now."""
        if read_weight(u.path) == weight:
            return True
        props = ["CPUWeight=%d" % weight]
        if "io" in _words(os.path.join(u.path, "cgroup.controllers")):
            props.append("IOWeight=%d" % weight)
        rc = self._run(
            ["systemctl", "--user", "set-property", "--runtime", u.name, *props]
        )
        if rc == 0:
            return True
        return _write(os.path.join(u.path, "cpu.weight"), str(weight))

    def ensure_agent_first(self, u: Unit) -> bool:
        """A split scope: the cpu controller on its split, ``agent/`` at
        :data:`AGENT_WEIGHT`. → whether it holds."""
        agent = os.path.join(u.path, _AGENT)
        if not os.path.isdir(agent) or not os.path.isdir(os.path.join(u.path, _JOBS)):
            return False
        if "cpu" not in _words(os.path.join(u.path, "cgroup.controllers")):
            return False
        sub = os.path.join(u.path, "cgroup.subtree_control")
        if "cpu" not in _words(sub) and not _write(sub, "+cpu"):
            return False
        if read_weight(agent) != AGENT_WEIGHT:
            return _write(os.path.join(agent, "cpu.weight"), str(AGENT_WEIGHT))
        return True

    def _apply(self, u: Unit, weight: int, why: str) -> None:
        if self._set_weight(u, weight):
            if weight != u.weight:
                _info(
                    "fair share: %s → CPU weight %d%s",
                    u.title,
                    weight,
                    (" (" + why.split(":")[0] + ")") if why else "",
                )
                action = (
                    "demote"
                    if weight < DEFAULT_WEIGHT
                    else "boost" if weight > DEFAULT_WEIGHT else "restore"
                )
                reason = (
                    why.split(" Other sessions")[0]
                    if why
                    else (
                        "a new session gets room for its first minutes"
                        if action == "boost"
                        else "the CPU is calm again, or the session is no longer heavy"
                    )
                )
                self._log(action, u.title, reason, weight=weight, scope=u.name)
            u.weight = weight
        u.why = why

    def _log(self, action: str, title: str, reason: str, **extra) -> None:
        try:
            self._logger("fair_share", action, title, reason, **extra)
        except Exception:  # noqa: BLE001 — a log line never breaks a decision
            pass

    # -- memory soft caps --------------------------------------------------------
    def _set_mem_high(self, u: Unit, value: Optional[int]) -> bool:
        """``MemoryHigh=<bytes>`` (or ``infinity`` for None) on a split
        scope, by ``systemctl set-property --runtime``. → whether it took."""
        prop = "MemoryHigh=%s" % ("infinity" if value is None else int(value))
        return (
            self._run(
                ["systemctl", "--user", "set-property", "--runtime", u.name, prop]
            )
            == 0
        )

    def memory_caps(
        self,
        units: Sequence[Unit],
        mem_level: str,
        *,
        now: float,
        idle: Callable[[str], bool],
        touched: Dict[str, float],
        held: Callable[[str], Optional[int]],
    ) -> None:
        """Under memory distress, a soft ``MemoryHigh`` on the biggest
        demoted or idle split scopes; lifted once memory reads ok again.
        Never on a pinned session, one given full speed, or one a person
        typed into lately."""
        distress = mem_level in ("low", "critical")
        if distress:
            self.mem_active, self.mem_ok_since = True, None
        elif self.mem_active:
            if self.mem_ok_since is None:
                self.mem_ok_since = now
            if now - self.mem_ok_since >= MEM_RESTORE_AFTER_S:
                self.mem_active, self.mem_ok_since = False, None
        pins = set(self.pins())

        def exempt(u: Unit) -> bool:
            t = touched.get(u.title)
            return (
                u.title in pins
                or u.full_speed
                or (t is not None and now - t < TOUCH_GRACE_S)
                or not _is_split(u.path)
            )

        if not self.mem_active:
            for u in units:
                if u.mem_cap:
                    if self._set_mem_high(u, None):
                        self._log("memory_lift", u.title, "memory is no longer short")
                        u.mem_cap, u.mem_why = 0, ""
            return
        for u in units:
            if u.mem_cap and exempt(u) and self._set_mem_high(u, None):
                self._log(
                    "memory_lift",
                    u.title,
                    "pinned, given full speed or in use by a person",
                )
                u.mem_cap, u.mem_why = 0, ""
        capped = sum(1 for u in units if u.mem_cap)
        if not distress or capped >= MEM_CAP_MAX:
            return
        sized = []
        for u in units:
            if u.mem_cap or exempt(u):
                continue
            if not (u.why or idle(u.title)):
                continue  # only the demoted and the idle
            b = held(u.path)
            if b is not None and b >= MEM_CAP_MIN_BYTES:
                sized.append((b, u))
        sized.sort(key=lambda x: -x[0])
        for b, u in sized[: MEM_CAP_MAX - capped]:
            cap = max(MEM_CAP_FLOOR, int(b * MEM_CAP_SHARE))
            if self._set_mem_high(u, cap):
                u.mem_cap = cap
                u.mem_why = (
                    "Memory held near %d MB while the machine is short of memory: "
                    "the kernel moves what it has not used lately to swap. "
                    "Nothing is killed." % (cap >> 20)
                )
                self._log(
                    "memory_cap",
                    u.title,
                    "memory is %s; it is the biggest %s session (%d MB)"
                    % (mem_level, "slowed" if u.why else "idle", b >> 20),
                    bytes=cap,
                )

    # -- offload candidates (for device placement) -----------------------------
    def _offer_offload(self, now: float) -> None:
        """Hand the candidates to device placement (it decides and moves),
        at most every :data:`OFFER_EVERY_S`. A no-op without placement."""
        if self.offered_at is not None and now - self.offered_at < OFFER_EVERY_S:
            return
        cands = self.offload_candidates(now=now)
        if not cands:
            return
        self.offered_at = now
        fn = self._offer
        if fn is None:
            try:
                from backend.web.core import placement  # device placement's

                fn = getattr(placement, "offer_offload", None)
            except Exception:  # noqa: BLE001 — no placement: nobody to offer to
                fn = None
        if fn is None:
            return
        for c in cands:
            self._log("offload_offer", c["title"], c["why"], cpu_pct=c["cpu_pct"])
        try:
            fn(cands)
        except Exception as e:  # noqa: BLE001
            _info("fair share: offer_offload failed: %s", e)

    def offload_candidates(
        self,
        *,
        now: Optional[float] = None,
        idle: Optional[Callable[[str], bool]] = None,
        touched: Optional[Dict[str, float]] = None,
    ) -> List[dict]:
        """Heavy, slowed sessions at a turn boundary that nobody is typing
        into, while the CPU has read overloaded for :data:`OFFLOAD_AFTER_S`
        despite the demotion. Biggest first. Nothing is moved here."""
        now = self._clock() if now is None else now
        idle = idle or self._idle
        touched = self._touched if touched is None else touched
        if (
            self.overloaded_since is None
            or now - self.overloaded_since < OFFLOAD_AFTER_S
        ):
            return []
        pins = set(self.pins())
        out = []
        for u in list(self.units.values()):
            if not (u.heavy and u.why) or u.title in pins or u.full_speed:
                continue
            t = touched.get(u.title)
            if t is not None and now - t < TOUCH_GRACE_S:
                continue
            if not idle(u.title):
                continue  # mid-turn: not a boundary
            out.append(
                dict(
                    u.public(),
                    background=True,
                    turn_idle=True,
                    why="the CPU has been overloaded for %s although this "
                    "session was slowed; its agent is between turns and "
                    "nobody is typing into it" % _span(now - self.overloaded_since),
                )
            )
        out.sort(key=lambda r: -r["cores"])
        return out

    def clear_scope(self, path: str, name: str) -> bool:
        """One scope back to how the launch left it: default weight, no cpu
        controller on its split. → whether anything changed."""
        changed = False
        w = read_weight(path)
        if w is not None and w != DEFAULT_WEIGHT:
            rc = self._run(
                [
                    "systemctl",
                    "--user",
                    "set-property",
                    "--runtime",
                    name,
                    "CPUWeight=%d" % DEFAULT_WEIGHT,
                ]
            )
            if rc != 0:
                _write(os.path.join(path, "cpu.weight"), str(DEFAULT_WEIGHT))
            changed = True
        sub = os.path.join(path, "cgroup.subtree_control")
        if "cpu" in _words(sub):
            _write(sub, "-cpu")
            changed = True
        # A split scope's launch leaves MemoryHigh to its two groups (none on
        # the scope): any value there is a soft cap of this module's.
        if _is_split(path):
            raw = (_read(os.path.join(path, "memory.high")) or "").strip()
            if raw and raw != "max":
                rc = self._run(
                    [
                        "systemctl",
                        "--user",
                        "set-property",
                        "--runtime",
                        name,
                        "MemoryHigh=infinity",
                    ]
                )
                if rc != 0:
                    _write(os.path.join(path, "memory.high"), "max")
                changed = True
        return changed

    def reset_all(self) -> int:
        """Every agent scope in the slice back to the default (start, stop,
        setting off, and after a crash). → how many changed."""
        sdir = self._slice_dir()
        n = 0
        if sdir:
            try:
                names = sorted(os.listdir(sdir))
            except OSError:
                names = []
            for name in names:
                path = os.path.join(sdir, name)
                if (
                    _SCOPE_RE.match(name)
                    and os.path.isdir(path)
                    and not self._protected(path)
                ):
                    if self.clear_scope(path, name):
                        n += 1
        for u in self.units.values():
            u.weight, u.why, u.mem_cap, u.mem_why = DEFAULT_WEIGHT, "", 0, ""
        self.mem_active, self.mem_ok_since = False, None
        self._restore_nice()
        self.reniced_titles.clear()
        return n

    # -- the fallback ------------------------------------------------------------
    def _renice(self, pids: Sequence[int]) -> None:
        for pid in pids:
            if pid in self.reniced:
                continue
            try:
                was = os.getpriority(os.PRIO_PROCESS, pid)
                if was < RENICE_TO:
                    os.setpriority(os.PRIO_PROCESS, pid, RENICE_TO)
                    self.reniced[pid] = was
            except OSError:
                continue

    def _restore_nice(self, pids: Optional[Sequence[int]] = None) -> None:
        for pid in list(self.reniced if pids is None else pids):
            was = self.reniced.pop(pid, None)
            if was is None:
                continue
            try:
                os.setpriority(os.PRIO_PROCESS, pid, was)
            except OSError:
                pass  # unprivileged: a nice value only goes up

    # -- one pass ----------------------------------------------------------------
    def tick(
        self,
        titles: Dict[str, str],
        *,
        level: str,
        long_rows: Optional[Dict[str, List[dict]]] = None,
        touched: Optional[Dict[str, float]] = None,
        on: bool = True,
        mem_level: str = "unknown",
        idle: Optional[Callable[[str], bool]] = None,
        held: Optional[Callable[[str], Optional[int]]] = None,
    ) -> dict:
        """Measure, decide, act. ``titles``: ``{scope-safe name: title}``;
        ``level``: the CPU level; ``long_rows``: ``{title: long-command
        rows}``; ``touched``: ``{title: epoch of the last human input}``."""
        with self._lock:
            now = self._clock()
            self.last_tick = now
            self.level = level
            if not on:
                if self.mode != "off":
                    self.reset_all()
                self.mode, self.active = "off", False
                return self.summary()
            self._idle = idle or (lambda title: False)
            self._touched = dict(touched or {})
            units = self.scan(titles)
            self.mode = (
                "cgroup"
                if self._slice_dir()
                else (
                    "renice"
                    if (os.environ.get("MINDFLOCK_FAIR_SHARE_RENICE") or "").strip()
                    == "1"
                    else "unavailable"
                )
            )
            long_rows = long_rows or {}
            for u in units:
                cur = usage_usec(u.path)
                if (
                    cur is not None
                    and u.last_usage is not None
                    and u.last_at is not None
                ):
                    dt = max(1e-3, now - u.last_at)
                    inst = max(0.0, (cur - u.last_usage) / 1e6 / dt)
                    a = 1.0 - math.exp(-dt / EWMA_S)
                    u.rate = u.rate + a * (inst - u.rate)
                if cur is not None:
                    u.last_usage, u.last_at = cur, now
                busy = any(
                    float(r.get("cpu_pct") or 0) >= LONG_BUSY_PCT
                    for r in long_rows.get(u.title, [])
                )
                update_heavy(u, u.rate, busy, now)
                t = (touched or {}).get(u.title)
                u.background = t is None or now - t >= TOUCH_GRACE_S
                if u.heavy:  # the probe and the read only where they matter
                    u.turn_idle = bool(self._idle(u.title))
                    b = (held or _held_bytes)(u.path)
                    u.rss_mb = (b >> 20) if isinstance(b, int) else None
            if level == "overloaded":
                if self.overloaded_since is None:
                    self.overloaded_since = now
            else:
                self.overloaded_since = None
            pressured = level in ("busy", "overloaded")
            if pressured:
                self.active, self.ok_since = True, None
            elif self.active:
                if self.ok_since is None:
                    self.ok_since = now
                if now - self.ok_since >= RESTORE_AFTER_S:
                    self.active, self.ok_since = False, None
            decided = plan(
                units,
                active=self.active,
                level=level,
                now=now,
                pinned=self.pins(),
                touched=touched,
            )
            for u in units:
                self.ensure_agent_first(u)
                w, why = decided.get(u.name, (DEFAULT_WEIGHT, ""))
                if self.mode == "cgroup":
                    self._apply(u, w, why)
                else:
                    u.why = why
            if self.mode == "cgroup":
                self.memory_caps(
                    units,
                    mem_level,
                    now=now,
                    idle=self._idle,
                    touched=self._touched,
                    held=held or _held_bytes,
                )
            self._offer_offload(now)
            if self.mode == "renice":
                # a reniced command keeps its nice until it ends (it cannot
                # be raised back unprivileged): the marker lasts as long
                for title in list(self.reniced_titles):
                    if not long_rows.get(title):
                        self.reniced_titles.pop(title, None)
                if self.active:
                    self._renice_heavy(long_rows, touched or {}, now)
            return self.summary()

    def _renice_heavy(
        self, long_rows: Dict[str, List[dict]], touched: Dict[str, float], now: float
    ) -> None:
        """The fallback (no scopes to weigh): renice the CPU-bound long
        commands of sessions not pinned, not touched, not given full speed."""
        pins = set(self.pins())
        for title, rows in long_rows.items():
            t = touched.get(title)
            if title in pins or title in self.full_speed_titles:
                continue
            if t is not None and now - t < TOUCH_GRACE_S:
                continue
            pids = [
                int(r["pid"])
                for r in rows
                if isinstance(r.get("pid"), int)
                and float(r.get("cpu_pct") or 0) >= LONG_BUSY_PCT
            ]
            if pids:
                self._renice(pids)
                self.reniced_titles[title] = (
                    "Slowed to make room: a long command kept a CPU busy while the "
                    "machine was busy, so it runs at a lower priority (nice %d). "
                    "Nothing was stopped. This system cannot raise it back while "
                    "it runs." % RENICE_TO
                )

    # -- reading -------------------------------------------------------------------
    def summary(self) -> dict:
        return {
            "mode": self.mode,
            "active": self.active,
            "memory_active": self.mem_active,
            "level": self.level,
            "units": len(self.units),
            "slowed": sum(1 for u in self.units.values() if u.why or u.mem_cap),
        }

    def full_speed(self, title: str) -> bool:
        """ "Give it full speed": the session's current launch(es) back to the
        default weight, exempt until they end. → whether one was found."""
        with self._lock:
            found = title in self.reniced_titles
            if found:
                self.full_speed_titles.add(title)
                self.reniced_titles.pop(title, None)
                self._restore_nice()
            for u in self.units.values():
                if u.title == title:
                    u.full_speed = True
                    self._apply(u, DEFAULT_WEIGHT, "")
                    if u.mem_cap and self._set_mem_high(u, None):
                        u.mem_cap, u.mem_why = 0, ""
                    found = True
            if found:
                self._log("full_speed", title, "a person asked for full speed")
            return found

    def for_session(self, title: str) -> Optional[dict]:
        """What a session's row shows: None when there is nothing to say."""
        pinned = title in self.pins()
        if title in self.reniced_titles:
            return {
                "slowed": True,
                "weight": DEFAULT_WEIGHT,
                "why": self.reniced_titles[title],
                "since": None,
                "pinned": pinned,
                "full_speed": False,
            }
        best: Optional[Unit] = None
        for u in list(self.units.values()):
            if u.title == title and (best is None or u.born > best.born):
                best = u
        if best is None and not pinned:
            return None
        slowed = bool(best and (best.why or best.mem_cap))
        if not slowed and not pinned and not (best and best.full_speed):
            return None
        why = " ".join(w for w in ((best.why, best.mem_why) if best else ()) if w)
        return {
            "slowed": slowed,
            "weight": best.weight if best else DEFAULT_WEIGHT,
            "memory_cap_mb": (best.mem_cap >> 20) if best and best.mem_cap else None,
            "why": why,
            "since": best.heavy_since if slowed and best else None,
            "pinned": pinned,
            "full_speed": bool(best and best.full_speed),
        }

    def status(self) -> dict:
        rows = []
        for u in sorted(list(self.units.values()), key=lambda u: u.born):
            rows.append(
                {
                    "title": u.title,
                    "scope": u.name,
                    "started": u.born,
                    "weight": u.weight,
                    "cores": round(u.rate, 2),
                    "heavy": u.heavy,
                    "slowed": bool(u.why or u.mem_cap),
                    "why": " ".join(w for w in (u.why, u.mem_why) if w),
                    "memory_cap_mb": (u.mem_cap >> 20) if u.mem_cap else None,
                    "full_speed": u.full_speed,
                }
            )
        return dict(
            self.summary(),
            on=setting_on(),
            pinned=self.pins(),
            sessions=rows,
            at=self.last_tick,
        )


def _is_split(path: str) -> bool:
    return os.path.isdir(os.path.join(path, _AGENT)) and os.path.isdir(
        os.path.join(path, _JOBS)
    )


def _held_bytes(path: str) -> Optional[int]:
    """What a scope holds that it cannot just drop (agent_cgroups.working_bytes)."""
    try:
        from backend.web.core import agent_cgroups

        return agent_cgroups.working_bytes(path)
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# the shared decision log (fair share and device placement)
# --------------------------------------------------------------------------- #
_LOG_LOCK = threading.Lock()


def log_path() -> str:
    """``$MINDFLOCK_SCHEDULER_LOG``, else ``<config dir>/logs/scheduler.jsonl``."""
    env = os.environ.get("MINDFLOCK_SCHEDULER_LOG", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "logs", "scheduler.jsonl"), "scheduler log"
    )


def log_decision(source: str, action: str, title: str, reason: str, **extra) -> None:
    """One line in the scheduler's decision log: ``{"at", "source",
    "action", "title", "reason", …extra}``. Shared with device placement
    (``source="placement"``). Rotated to ``.1`` past :data:`LOG_MAX_BYTES`.
    Never raises."""
    row = {
        "at": round(time.time(), 3),
        "source": source,
        "action": action,
        "title": title,
        "reason": reason,
    }
    row.update(extra)
    try:
        path = log_path()
        with _LOG_LOCK:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            try:
                if os.path.getsize(path) > LOG_MAX_BYTES:
                    os.replace(path, path + ".1")
            except OSError:
                pass
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
    except Exception:  # noqa: BLE001
        pass


def read_decisions(limit: int = 100) -> List[dict]:
    """The newest ``limit`` decisions, oldest first."""
    limit = max(1, min(int(limit), 2000))
    out: List[dict] = []
    try:
        path = log_path()
    except Exception:  # noqa: BLE001
        return out
    for p in (path + ".1", path):
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        out.append(row)
        except OSError:
            continue
    return out[-limit:]


def _agent_slice_dir() -> Optional[str]:
    try:
        from backend.web.core import agent_cgroups

        return agent_cgroups.slice_dir()
    except Exception:  # noqa: BLE001
        return None


def _own_cgroup() -> str:
    raw = _read("/proc/self/cgroup") or ""
    for line in raw.splitlines():
        if line.startswith("0::"):
            return CGROUP_ROOT + line[3:].strip()
    return ""


SCHED = Scheduler()


def for_session(title: str) -> Optional[dict]:
    try:
        return SCHED.for_session(title)
    except Exception:  # noqa: BLE001 — a row never fails over this
        return None


def status() -> dict:
    return SCHED.status()


def full_speed(title: str) -> bool:
    return SCHED.full_speed(title)


def set_pinned(title: str, pinned: bool) -> bool:
    return SCHED.set_pinned(title, pinned)


def reset_all() -> int:
    return SCHED.reset_all()


def offload_candidates() -> List[dict]:
    """The sessions device placement may move (see
    :meth:`Scheduler.offload_candidates`). Never raises."""
    try:
        return SCHED.offload_candidates()
    except Exception:  # noqa: BLE001
        return []


# --------------------------------------------------------------------------- #
# headroom, and the "where?" hook (device placement)
# --------------------------------------------------------------------------- #
_HEADROOM: Dict[str, object] = {"at": -1e18, "val": None}
_HEADROOM_TTL_S = 5.0
_HEADROOM_LOCK = threading.Lock()


def headroom(*, fresh: bool = False) -> dict:
    """This machine's room for more work, one dict (docs/scheduling.md,
    *Placement seam*)::

        {"cpu": {"level", "cores", "free_cores", "psi_some_avg60", "util_pct"},
         "memory": {"level", "free_mb", "reserve_mb", "available_mb"},
         "room_for": int, "session_mb": int | None,
         "heavy": [{"title", "cores", "weight", "since"}],
         "offload": [offload candidates],
         "scheduler": {"on", "mode", "active", "memory_active"}, "at": epoch}

    Cached :data:`_HEADROOM_TTL_S`. Blocking (the launch gate's reading): off
    the event loop. Never raises: what cannot be read is None/"unknown"."""
    with _HEADROOM_LOCK:
        now = time.monotonic()
        if not fresh and _HEADROOM["val"] is not None and now - float(_HEADROOM["at"]) < _HEADROOM_TTL_S:  # type: ignore[arg-type]
            return dict(_HEADROOM["val"])  # type: ignore[arg-type]
        out: dict = {
            "cpu": {
                "level": "unknown",
                "cores": None,
                "free_cores": None,
                "psi_some_avg60": None,
                "util_pct": None,
            },
            "memory": {
                "level": "unknown",
                "free_mb": None,
                "reserve_mb": None,
                "available_mb": None,
            },
            "room_for": 0,
            "room_words": "",
            "session_mb": None,
            "heavy": [],
            "offload": [],
            "scheduler": {},
            "at": time.time(),
        }
        try:
            from backend import cpu_pressure

            snap = cpu_pressure.snapshot()
            n = int(snap.get("cores") or cpu_pressure.cores())
            util = snap.get("util")
            out["cpu"] = {
                "level": str(snap.get("level") or "unknown"),
                "cores": n,
                "free_cores": (
                    round(n * (100 - int(util)) / 100.0, 2)
                    if isinstance(util, (int, float))
                    else None
                ),
                "psi_some_avg60": (snap.get("psi") or {}).get("some_avg60"),
                "util_pct": util if isinstance(util, (int, float)) else None,
            }
        except Exception:  # noqa: BLE001
            pass
        try:
            from backend.web.core import launch_gate

            a = launch_gate.assess()
            b = a.get("budget") or {}
            out["memory"] = {
                "level": str(a.get("level") or "unknown"),
                "free_mb": b.get("free_mb"),
                "reserve_mb": b.get("reserve_mb"),
                "available_mb": b.get("available_mb"),
            }
            room = b.get("room")
            out["room_for"] = int(room) if isinstance(room, int) else 0
            # Why there is none, said plainly for the computer that asks.
            out["room_words"] = launch_gate.room_words(b) if room == 0 else ""
            cost = a.get("cost") or {}
            out["session_mb"] = (
                cost.get("mb") if isinstance(cost.get("mb"), int) else None
            )
        except Exception:  # noqa: BLE001
            pass
        try:
            out["heavy"] = [u.public() for u in list(SCHED.units.values()) if u.heavy]
            out["offload"] = SCHED.offload_candidates()
            out["scheduler"] = {
                "on": setting_on(),
                "mode": SCHED.mode,
                "active": SCHED.active,
                "memory_active": SCHED.mem_active,
            }
        except Exception:  # noqa: BLE001
            pass
        _HEADROOM.update({"at": now, "val": out})
        return dict(out)


#: Device placement's "where?" (None = no placement: everything starts here).
_PLACEMENT: Dict[str, Optional[Callable[[dict], Optional[dict]]]] = {"hook": None}


def set_placement_hook(fn: Optional[Callable[[dict], Optional[dict]]]) -> None:
    """Put a "where?" in front of ``backend.web.core.placement.where`` (a
    test, or a placement that prefers registering; None takes it away).
    ``fn(task)`` → None (start it here) or ``{"device", "reason"}``: placement
    has taken the start and launches it on that device itself."""
    _PLACEMENT["hook"] = fn


def ask_placement(task: dict) -> Optional[dict]:
    """Ask device placement where a start that cannot run here now should
    go. Called by the launch gate only when it would queue an automatic
    start, never under its lock. → ``{"device", "reason"}`` when placement
    took it, else None (no hook, it said here, or it failed). Logged."""
    fn = _PLACEMENT.get("hook")
    if fn is None:
        try:
            from backend.web.core import placement  # device placement's

            fn = getattr(placement, "where", None)
        except Exception:  # noqa: BLE001 — no placement: everything starts here
            fn = None
    if fn is None:
        return None
    title = str(task.get("title") or "")
    try:
        ans = fn(dict(task, headroom=headroom()))
    except Exception as e:  # noqa: BLE001 — placement failing never loses a start
        log_decision(
            "fair_share", "placed_ask", title, "placement failed (%s): queued here" % e
        )
        return None
    if isinstance(ans, dict) and ans.get("device"):
        log_decision(
            "fair_share",
            "placed_ask",
            title,
            "no room here; placement took it to %s" % ans["device"],
            device=str(ans["device"]),
        )
        return {"device": str(ans["device"]), "reason": str(ans.get("reason") or "")}
    log_decision(
        "fair_share", "placed_ask", title, "no room here; placement said here: queued"
    )
    return None


def _inputs(srv) -> Tuple[Dict[str, str], Dict[str, List[dict]], Dict[str, float]]:
    """``(titles, long rows, touched)`` from the live server."""
    from backend.providers import agent_limits
    from backend.web.core import long_commands
    from backend.web.core import memory_watch

    titles: Dict[str, str] = {}
    for title, tmux_name in memory_watch._sessions(srv):
        safe = agent_limits._UNIT_SAFE.sub("_", tmux_name or "agent")[:80] or "agent"
        titles[safe] = title
    rows: Dict[str, List[dict]] = {}
    try:
        for r in long_commands.current():
            rows.setdefault(str(r.get("title") or ""), []).append(r)
    except Exception:  # noqa: BLE001
        pass
    touched = dict(getattr(srv, "_HUMAN_INPUT_AT", {}) or {})
    return titles, rows, touched


def _idle_reader(srv) -> Callable[[str], bool]:
    """``idle(title)``: the session's agent is between turns (its activity
    is not ``working``), from the server's own cached probe."""

    def idle(title: str) -> bool:
        try:
            inst = srv.ENGINE.instances.get(title)
            if inst is None:
                return False
            return srv._agent_activity_cached(inst, title) not in ("working", "clarify")
        except Exception:  # noqa: BLE001
            return False

    return idle


def tick(srv) -> dict:
    """One pass against the live server. Blocking: off the event loop.
    Never raises."""
    try:
        from backend import cpu_pressure

        titles, rows, touched = _inputs(srv)
        try:
            from backend import memory_pressure

            mem_level = memory_pressure.level()
        except Exception:  # noqa: BLE001
            mem_level = "unknown"
        return SCHED.tick(
            titles,
            level=cpu_pressure.level(),
            long_rows=rows,
            touched=touched,
            on=setting_on(),
            mem_level=mem_level,
            idle=_idle_reader(srv),
        )
    except Exception as e:  # noqa: BLE001 — a scheduler never takes the server down
        _info("fair share: tick failed: %s", e)
        return {}


async def run_loop(srv, interval: Optional[float] = None) -> None:
    """The server's background task: clear whatever an earlier server left,
    then :func:`tick` every :data:`TICK_SECONDS`; clear again on the way out."""
    try:
        n = await asyncio.to_thread(SCHED.reset_all)
        if n:
            _info("fair share: cleared %d scope(s) left slowed by an earlier server", n)
    except Exception:  # noqa: BLE001
        pass
    try:
        while True:
            await asyncio.to_thread(tick, srv)
            await asyncio.sleep(TICK_SECONDS if interval is None else interval)
    finally:
        try:
            SCHED.reset_all()
        except Exception:  # noqa: BLE001
            pass
