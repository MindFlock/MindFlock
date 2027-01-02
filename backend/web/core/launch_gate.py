"""The one admission gate every agent launch asks before it starts an agent CLI.

Why it exists: on 2026-11-04 the machine (WSL, 20 GB) ran out of memory
several times. The kernel OOM killer took agents down mid-turn and WSL wedged.
Each time, many agents had been started within a minute: a "Start all" over 18
sessions, an orchestrator fanning out a dozen workers, the ticket pipeline
draining a queue. A memory reading taken right after a launch says nothing
about that launch. An agent CLI reads near zero the second it starts and
~350-800 MB a minute later (its MCP servers, its first turn). So every launch
passed its check on numbers that no longer held.

The gate answers **go / wait / refuse** from three things:

* **Memory** (:mod:`backend.memory_pressure`): the level (available share,
  absolute floor, PSI stall time, with hysteresis).
* **Agents still warming up.** These are agent tmux sessions created in the
  last :data:`WARMUP_SECONDS`, read from tmux's own ``session_created``, so a
  launch from ANY path counts: the ticket pipeline (another process), a
  flight, a schedule, a terminal attach. Launches this process admitted that
  have no tmux session yet are counted too. Each one is assumed to still grow
  to the learned agent peak (below) from the size it reads now, all of it
  when unmeasured; with fewer than :data:`MIN_SAMPLES` peaks that peak is
  :func:`warmup_bytes` (``MINDFLOCK_AGENT_WARMUP_MB``, default 700), never
  under the steady cost. The gate works out what memory would read once
  they have grown.
* **What one more session costs** (:func:`learned_cost`): the 75th
  percentile of the steady size of each session's AGENT the memory sampler
  measures (the agent CLI plus the MCP servers it started, ``agent_mb +
  mcp_mb`` in ``core.memory_watch``, through :func:`set_agent_sizes_source`'s
  seam), and of those agents' peaks for agents still warming. Not what else
  runs in a session's panes (``other_mb``: a test run, a build, a dev
  server): that memory is already gone from what the machine reads as
  available, and counting it again as the cost of every FUTURE session
  moved the estimate 637 → 1,780 → 709 MB in three minutes on 2026-11-12
  while one session ran its tests, holding back sessions there was room
  for. With fewer than :data:`MIN_SAMPLES` readings the cost is
  :func:`warmup_bytes`. The
  admission **budget** (:func:`budget`) is ``room = (available - reserve -
  penalties - growth still to come of the warming agents) / session cost``:
  the reserve is the low line (``max(2 GB, general.memory_low_pct`` of RAM,
  8% by default)), the penalties are swap in use while it is being swapped
  back in, and a rising PSI stall. An automatic start waits while the room
  is 0, and while memory reads ``low`` or ``critical``
  (:mod:`backend.memory_pressure`: real distress, sustained); a person's
  start asks only on the latter.
* **How many agents are live**, against a machine-wide cap
  (``MINDFLOCK_MAX_LIVE_AGENTS``; by default one agent per
  :data:`GB_PER_AGENT` GB of RAM, so 16 on 20 GB; ``0`` turns the cap off).
  The cap applies to automatic starts only.

Two kinds of caller:

* **Automatic** (:func:`decide` ``kind="auto"``): an agent-spawned worker
  (MCP ``spawn_session``), a revive sweep, a queued prompt relaunching or
  waking its agent, the ticket pipeline. On *wait* the launch goes into the
  FIFO queue here (:func:`enqueue` / :func:`gate_auto`) instead of starting.
  The session row says "Waiting for memory" and has a Start-anyway action.
  The queue drains by itself, one admission at a time, as memory allows.
  What a person asked for that waits its turn (the rest of New's lines,
  intent ``list``; a paced Start all) goes ahead of every automatic start,
  after the others a person asked for, and the live-agent cap does not hold
  it (:func:`spawn_intent.asked`; ``decide(capped=False)``).
  Past :func:`queue_max` queued launches a new one is refused
  (:class:`QueueFull`).

  **Spacing** (:func:`spacing_for`): two automatic starts are at most
  :func:`auto_spacing` apart (``MINDFLOCK_AUTO_LAUNCH_SPACING``, 20 s), the
  stagger that lets a reading catch up with a launch. The budget already
  subtracts what the warming agents still have to grow, so while it shows
  plenty of room the full stagger only holds launches back for nothing (a
  burst of spawns "not spawning with memory free"). So: while the budget has
  room for :data:`FAST_SPACING_ROOM` or more sessions AND the level and the
  projected level both read ok, the stagger is the short one
  (:data:`AUTO_SPACING_FAST_SECONDS`, ``MINDFLOCK_AUTO_SPACING_FAST``; never
  over the ceiling). With room for 1-2 the full stagger stands.

  **Why it waits.** Every queued record carries ``why``, the one thing
  holding it: ``"memory"`` (the level is low/critical now, or the budget has
  no room), ``"warming"`` (it would read low once the agents still starting
  have grown), ``"cap"`` (the live-agent cap), ``"spacing"`` (the stagger),
  ``"queue"`` (others are ahead of it), ``"restart"`` (it came back after
  a restart and has not been judged again yet), ``"cpu"`` (the ladder's CPU
  level, core.cpu_level, has read busy for 30 s: "Waits for CPU"; checked
  right after memory, so memory wins when both are short) or ``"drive"`` (a drive agent
  CLIs read at start is not answering: :func:`backend.web.core.start_guard.
  drive_hold`, at most a minute). ``reason`` is the sentence.

  **Starting.** An admitted launch leaves the queue for the in-flight list
  and runs in its own daemon thread, so one slow create (provisioning can
  take minutes) never holds up the launches behind it; the spacing and the
  budget still pace admissions. It stays on disk until its launch returns,
  so a restart in between brings it back through its factory. A launch that
  fails takes its admission back (:func:`unnote_start`): no phantom warming
  agent, no stagger after it.

  **Two servers, one file.** Both servers (say :8765 and :9000) save to the
  same ``launch_queue.json``. Each saved item names its owner (pid, a
  per-boot id, the process start time). A save rewrites only its own items
  and keeps every other one. Items whose owner is gone (no such pid, or the
  pid now names another process; and untagged ones from an older version)
  are adopted at boot and, by a running server, every
  :data:`ORPHAN_POLL_SECONDS` (:func:`adopt_orphans`): a dev server that
  stops and never comes back loses no queued start. The claim is one
  read-modify-write under the file lock, so two servers never both take
  one.
* **A person** (``kind="person"``): New session, Duplicate, Start, Start all,
  Resume, Wake. A person is never queued or capped, and is asked only on the
  level NOW (since 0.14.3): the projection of agents still warming and the
  room estimate pace automatic starts only. *Confirm* (memory reads low) and
  *refuse* (critical) mean the route answers 409 ``{"memory_confirm": true,
  ...}`` whose message leads with the signals behind the level
  (:func:`person_refusal`). The app then shows
  its own dialog (Start anyway / Put idle agents to sleep first), and its
  Start anyway resends the request with ``start_anyway: true``.

**Spawn intent** (:mod:`backend.web.core.spawn_intent`): every queued
record also says WHO the start was for (``intent``: ``restore``,
``schedule``, ``route``, ``pipeline``, ``agent``, ``queue``; read from its
kind and source when the caller does not say). A caller that passes a
person's intent (``person`` / ``command``) is never queued: :func:`gate_auto`
answers go and :func:`enqueue` starts it at once. A start the queue REFUSES
(:class:`QueueFull`) is recorded (:func:`refused`, on ``status()``), and a
refused automatic restore holds its session offline with its resume command
(:func:`backend.web.core.held.hold_refused_restore`) — never dropped
silently.

Unknown memory (non-Linux, ``MINDFLOCK_MEMORY_GUARD=0``) never holds anything
back on memory grounds. The live cap still applies where tmux can be read.

Stdlib only at import: the ticket pipeline (a separate process) imports it
for :func:`decide`. That process has no server queue; it waits in its own
loop (``ticket_ingestion.session_runner``).
"""

from __future__ import annotations

import contextlib
import itertools
import os
import threading
import time
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from backend import memory_pressure
from backend.session import mux
from backend.web.core import spawn_intent

__all__ = [
    "WAITING_FOR_MEMORY",
    "WARMUP_SECONDS",
    "AUTO_SPACING_SECONDS",
    "AUTO_SPACING_FAST_SECONDS",
    "WHYS",
    "QueueFull",
    "assess",
    "decide",
    "note_start",
    "unnote_start",
    "spacing_for",
    "enqueue",
    "gate_auto",
    "admit",
    "admit_auto",
    "room",
    "register_kind",
    "restore",
    "adopt_orphans",
    "waiting",
    "items",
    "cancel",
    "start_now",
    "drain_once",
    "status",
    "person_refusal",
    "elsewhere",
    "budget",
    "learned_cost",
    "capacity",
    "set_sizes_source",
    "session_sizes",
    "set_agent_sizes_source",
    "agent_sizes",
    "refused",
]

#: The ``error`` a relaunch path answers when its launch was queued here
#: instead of started (not a failure: the queue starts it later).
WAITING_FOR_MEMORY = "waiting for memory"

_GiB = 1024**3
_MiB = 1024**2

#: How long a just-started agent counts as still warming up (growing towards
#: its working size).
WARMUP_SECONDS = 90.0
#: What one warming agent is assumed to still take (``MINDFLOCK_AGENT_WARMUP_MB``).
DEFAULT_WARMUP_MB = 700
#: The default live-agent cap is ``total RAM / GB_PER_AGENT`` (``MINDFLOCK_MAX_LIVE_AGENTS``).
GB_PER_AGENT = 1.2
#: Minimum gap between two automatic launches the gate lets through
#: (``MINDFLOCK_AUTO_LAUNCH_SPACING`` seconds).
AUTO_SPACING_SECONDS = 20.0
#: The short stagger used while the budget has plenty of room
#: (``MINDFLOCK_AUTO_SPACING_FAST`` seconds; see :func:`spacing_for`).
AUTO_SPACING_FAST_SECONDS = 5.0
#: Room (in sessions, after the warming agents' growth) from which the short
#: stagger applies.
FAST_SPACING_ROOM = 3
#: CPU pressure (``/proc/pressure/cpu`` some avg60, percent) under which the
#: CPU reads IDLE: with room for :data:`FAST_SPACING_ROOM` and memory ok, an
#: automatic start keeps no stagger at all (:func:`spacing_for`).
CPU_IDLE_PSI = 10.0
#: While memory reads ``low``, automatic starts continue (at the full
#: stagger) only with room for at least this many sessions in the budget.
LOW_ADMIT_ROOM = 3
#: What can hold a queued automatic start (a record's ``why``).
WHYS = (
    "memory",
    "warming",
    "cap",
    "spacing",
    "queue",
    "restart",
    "placed",
    "drive",
    "cpu",
)
#: What a queued start's row says for each ``why`` that has words of its own.
WHY_LABELS = {
    "memory": "Waits for memory",
    "warming": "Waits for memory",
    "cpu": "Waits for CPU",
}
#: Queued launches past which a new automatic one is refused (``MINDFLOCK_LAUNCH_QUEUE_MAX``).
DEFAULT_QUEUE_MAX = 32
#: How often the drainer re-reads while something waits.
DRAIN_POLL_SECONDS = 5.0
#: The tmux probe is reused this long. The UI poll, the drainer and every
#: route may ask freely.
_PROBE_SECONDS = 2.0

_TMUX_PREFIX = "mindflock_"
#: A session's shell tab (``agent_sessions._shell_name``), not an agent.
_SHELL_SUFFIX = "_sh"


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


#: How long a settings read is reused.
_SETTINGS_SECONDS = 30.0
_SETTINGS_CACHE: Dict[str, object] = {"at": -1e18, "val": {}}


def _setting(name: str) -> Optional[int]:
    """``general.<name>`` (``max_live_agents`` / ``agent_warmup_mb``), None
    when unset. Re-read at most every :data:`_SETTINGS_SECONDS`. Never
    raises: a LOCAL import, so a process without the settings module (or an
    unreadable store) reads None."""
    now = time.monotonic()
    if now - float(_SETTINGS_CACHE["at"]) >= _SETTINGS_SECONDS:  # type: ignore[arg-type]
        val: Dict[str, Optional[int]] = {}
        try:
            from backend.config.settings import load_settings

            g = load_settings().general
            for k in ("max_live_agents", "agent_warmup_mb"):
                v = getattr(g, k, None)
                val[k] = (
                    int(v) if isinstance(v, int) and not isinstance(v, bool) else None
                )
        except Exception:  # noqa: BLE001 — advisory: the defaults stand
            val = {}
        _SETTINGS_CACHE.update({"at": now, "val": val})
    return (_SETTINGS_CACHE["val"] or {}).get(name)  # type: ignore[union-attr]


def warmup_bytes() -> int:
    """What one warming agent is still expected to take, in bytes:
    ``MINDFLOCK_AGENT_WARMUP_MB``, else ``general.agent_warmup_mb``, else 700."""
    mb = _setting("agent_warmup_mb")
    default = float(mb) if mb is not None else float(DEFAULT_WARMUP_MB)
    return int(_env_float("MINDFLOCK_AGENT_WARMUP_MB", default) * _MiB)


def auto_spacing() -> float:
    """The full stagger between automatic starts, and the ceiling of
    :func:`spacing_for` (``MINDFLOCK_AUTO_LAUNCH_SPACING``)."""
    return _env_float("MINDFLOCK_AUTO_LAUNCH_SPACING", AUTO_SPACING_SECONDS)


def fast_spacing() -> float:
    """The short stagger (``MINDFLOCK_AUTO_SPACING_FAST``), never over
    :func:`auto_spacing`."""
    return min(
        auto_spacing(),
        _env_float("MINDFLOCK_AUTO_SPACING_FAST", AUTO_SPACING_FAST_SECONDS),
    )


def spacing_for(a: dict) -> float:
    """The stagger an automatic start keeps from the previous one, given an
    :func:`assess` ``a``: :func:`fast_spacing` while the budget has room for
    :data:`FAST_SPACING_ROOM` or more (that room already counts what the
    warming agents still have to grow) and both the level and the projected
    level read ok; the full :func:`auto_spacing` otherwise (room for 1-2,
    memory not measured, anything not ok), and while the CPU reads
    ``overloaded`` (:mod:`backend.cpu_pressure`). CPU never HOLDS a start:
    an agent CLI costs ~0.1 core while it starts and 0.3-9% of one after
    (measured 2026-12-14 on 11 live agents), so holding starts frees almost
    nothing, and CPU starvation slows everything but kills nothing — the
    fix for a machine at load 34 is stopping what loads it
    (core.long_commands). The full stagger only keeps a burst of starts
    from piling onto a box that is already choking.

    With that same room and the CPU IDLE (``cpu_idle``: CPU pressure under
    :data:`CPU_IDLE_PSI`), no stagger at all: the budget already counts the
    warming agents' growth, so the next queued start goes at the drainer's
    next look instead of waiting behind a fixed gap on an idle machine."""
    room = (a.get("budget") or {}).get("room")
    if (
        isinstance(room, int)
        and room >= FAST_SPACING_ROOM
        and a.get("level") == "ok"
        and a.get("projected_level") == "ok"
        and a.get("cpu") != "overloaded"
    ):
        if a.get("cpu_idle") is True:
            return 0.0
        return fast_spacing()
    return auto_spacing()


def queue_max() -> int:
    return int(_env_float("MINDFLOCK_LAUNCH_QUEUE_MAX", DEFAULT_QUEUE_MAX))


def live_cap(total_bytes: float) -> int:
    """The most live agents automatic starts may bring the machine to; 0 =
    no cap. ``MINDFLOCK_MAX_LIVE_AGENTS`` wins, then
    ``general.max_live_agents``; otherwise one per :data:`GB_PER_AGENT` GB of
    RAM (at least 2), and none when RAM is unknown."""
    raw = os.environ.get("MINDFLOCK_MAX_LIVE_AGENTS", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    setting = _setting("max_live_agents")
    if setting is not None:
        return max(0, setting)
    if not total_bytes:
        return 0
    return max(2, int(float(total_bytes) / _GiB / GB_PER_AGENT))


# --------------------------------------------------------------------------- #
# What one session costs (learned), and how many more fit (the budget)
# --------------------------------------------------------------------------- #
#: Readings needed before the measured cost replaces :func:`warmup_bytes`.
MIN_SAMPLES = 3
#: An agent reading under this (MB) is a session whose agent is not running
#: (asleep, exited, just closed), not a sample of what one costs.
SAMPLE_FLOOR_MB = 50
#: The learned cost never reads under this (MB): a few small readings (a
#: light CLI, an agent mid-restart) must not make room look unlimited.
COST_FLOOR_MB = 200
#: A warming agent's learned peak is capped at this multiple of the steady
#: cost: an agent's peak is its whole-incarnation peak, and one that once
#: held a huge conversation says little about a CLI starting. (Before
#: 2026-11-12 the peaks were whole sessions, test runs included, and this
#: cap was routinely the binding figure.)
PEAK_CAP_RATIO = 2.5
#: The reserve never reads under this, whatever ``general.memory_low_pct``.
RESERVE_FLOOR_BYTES = 2 * _GiB
#: Swap in use counts against the room (pages the running agents will fault
#: back in; on WSL a disk-backed swap that drags the whole Windows host
#: down), up to this share of RAM — but only while they ARE being faulted
#: back (the snapshot's ``swap_in_mb_s`` at :data:`SWAP_PENALTY_FROM_MB_S` or
#: more). Cold pages parked in swap cost nothing; a snapshot without the
#: rate (not measured yet, or an older shape) keeps the penalty.
SWAP_PENALTY_SHARE = 0.10
SWAP_PENALTY_FROM_MB_S = 1.0
#: A RISING PSI stall (``some`` avg10 above avg60, and at least
#: :data:`PSI_PENALTY_FROM` %) counts ``avg10 / PSI_PENALTY_DIVISOR`` of RAM
#: against the room, up to :data:`PSI_PENALTY_MAX` (20% stalled → 10% of RAM).
PSI_PENALTY_FROM = 5.0
PSI_PENALTY_DIVISOR = 200.0
PSI_PENALTY_MAX = 0.15

#: ``() -> ({title: mb}, {title: peak_mb})``: per-session memory readings
#: (whole sessions for :func:`session_sizes`, agents for
#: :func:`agent_sizes`).
SizesSource = Callable[[], Tuple[Dict[str, int], Dict[str, int]]]


def _int_map(raw) -> Dict[str, int]:
    out: Dict[str, int] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if isinstance(v, bool):
            continue
        try:
            n = int(float(v))
        except (TypeError, ValueError):
            continue
        if n >= 0:
            out[str(k)] = n
    return out


def _default_sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    """The memory sampler's readings: ``core.memory_watch.session_mb()`` /
    ``session_peak_mb()`` when that module has them, else the ``memory``
    field (``{mb, peak_mb, ...}``) of this server's published rows, else
    nothing. Only in the server process (the ticket pipeline has no
    sampler: it keeps the default cost). Never raises."""
    import sys

    if "backend.web.server" not in sys.modules:
        return {}, {}
    try:
        from backend.web.core import memory_watch as _mw  # type: ignore[attr-defined]

        fn_mb = getattr(_mw, "session_mb", None)
        fn_peak = getattr(_mw, "session_peak_mb", None)
        if callable(fn_mb):
            mb = _int_map(fn_mb())
            peak = _int_map(fn_peak()) if callable(fn_peak) else {}
            if mb or peak:
                return mb, peak
    except Exception:  # noqa: BLE001 — no sampler (yet): the rows, or nothing
        pass
    mb: Dict[str, int] = {}
    peak: Dict[str, int] = {}
    for title, m in _row_memory():
        got = _int_map({"mb": m.get("mb"), "peak_mb": m.get("peak_mb")})
        if "mb" in got:
            mb[title] = got["mb"]
        if "peak_mb" in got:
            peak[title] = got["peak_mb"]
    return mb, peak


def _row_memory() -> List[Tuple[str, dict]]:
    """``[(title, row["memory"])]`` of this server's published rows that are
    neither asleep nor another device's. Never raises."""
    try:
        from backend.web.core import events as _events

        rows = _events.sessions_snapshot()
    except Exception:  # noqa: BLE001
        return []
    out: List[Tuple[str, dict]] = []
    for r in rows or ():
        if not isinstance(r, dict) or r.get("device") or r.get("sleeping"):
            continue
        m = r.get("memory")
        title = r.get("title")
        if isinstance(m, dict) and isinstance(title, str):
            out.append((title, m))
    return out


def _default_agent_sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    """Each session's AGENT: ``core.memory_watch.session_agent_mb()`` /
    ``session_agent_peak_mb()`` (agent CLI + its MCP servers, never what
    else runs in the panes), else the rows' ``memory.agent_mb + mcp_mb``
    (no peak there: a warming agent then counts at :func:`warmup_bytes`),
    else nothing. Only in the server process. Never raises."""
    import sys

    if "backend.web.server" not in sys.modules:
        return {}, {}
    try:
        from backend.web.core import memory_watch as _mw  # type: ignore[attr-defined]

        fn_mb = getattr(_mw, "session_agent_mb", None)
        fn_peak = getattr(_mw, "session_agent_peak_mb", None)
        if callable(fn_mb):
            mb = _int_map(fn_mb())
            peak = _int_map(fn_peak()) if callable(fn_peak) else {}
            if mb or peak:
                return mb, peak
    except Exception:  # noqa: BLE001 — no sampler (yet): the rows, or nothing
        pass
    mb: Dict[str, int] = {}
    for title, m in _row_memory():
        got = _int_map({"agent_mb": m.get("agent_mb"), "mcp_mb": m.get("mcp_mb")})
        if got.get("agent_mb"):
            mb[title] = got["agent_mb"] + got.get("mcp_mb", 0)
    return mb, {}


_SIZES: SizesSource = _default_sizes
_SIZES_CACHE: Dict[str, object] = {"at": -1e18, "val": ({}, {})}
_AGENT_SIZES: SizesSource = _default_agent_sizes
_AGENT_SIZES_CACHE: Dict[str, object] = {"at": -1e18, "val": ({}, {})}


def set_sizes_source(fn: Optional[SizesSource]) -> None:
    """Replace where per-session readings come from (None restores the
    sampler). The seam the memory sampler plugs into; tests feed it."""
    global _SIZES
    _SIZES = fn or _default_sizes
    _SIZES_CACHE.update({"at": -1e18, "val": ({}, {})})


def set_agent_sizes_source(fn: Optional[SizesSource]) -> None:
    """Replace where per-session AGENT readings come from (the launch cost;
    None restores the sampler). Tests feed it."""
    global _AGENT_SIZES
    _AGENT_SIZES = fn or _default_agent_sizes
    _AGENT_SIZES_CACHE.update({"at": -1e18, "val": ({}, {})})


def _cached(
    fn: SizesSource, cache: Dict[str, object]
) -> Tuple[Dict[str, int], Dict[str, int]]:
    now = time.monotonic()
    if now - float(cache["at"]) < _PROBE_SECONDS:  # type: ignore[arg-type]
        return cache["val"]  # type: ignore[return-value]
    try:
        mb, peak = fn()
        val = (_int_map(mb), _int_map(peak))
    except Exception:  # noqa: BLE001 — a reading never fails a launch
        val = ({}, {})
    cache.update({"at": now, "val": val})
    return val


def _sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    return _cached(_SIZES, _SIZES_CACHE)


def _agent_sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    return _cached(_AGENT_SIZES, _AGENT_SIZES_CACHE)


def session_sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    """``({title: mb}, {title: peak_mb})`` from the sizes source (cached
    :data:`_PROBE_SECONDS`). Whole sessions: what putting one to sleep
    frees (the memory shield). Never raises."""
    return _sizes()


def agent_sizes() -> Tuple[Dict[str, int], Dict[str, int]]:
    """``({title: agent mb}, {title: agent peak mb})``: each session's agent
    CLI and MCP servers, the launch cost (cached :data:`_PROBE_SECONDS`).
    Never raises."""
    return _agent_sizes()


def _p75(values: List[int]) -> float:
    vals = sorted(values)
    if not vals:
        return 0.0
    pos = 0.75 * (len(vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def learned_cost(
    mb: Dict[str, int],
    peak: Dict[str, int],
    warming: Iterable[str] = (),
    default_mb: int = DEFAULT_WARMUP_MB,
) -> dict:
    """What one session costs, from the sampler's readings (pure)::

        {"session_mb": steady cost, "peak_mb": what a warming one grows to,
         "samples": n, "source": "measured" | "default"}

    Steady = the 75th percentile of the sessions NOT still warming (titles
    in ``warming``) that read at least :data:`SAMPLE_FLOOR_MB`; peak = the
    75th percentile of every peak reading, never under the steady cost nor
    over :data:`PEAK_CAP_RATIO` times it. Fewer than :data:`MIN_SAMPLES`
    readings: ``default_mb`` for both (``source: "default"``)."""
    warm = set(warming or ())
    steady = [v for t, v in mb.items() if t not in warm and v >= SAMPLE_FLOOR_MB]
    peaks = [v for v in peak.values() if v >= SAMPLE_FLOOR_MB]
    default_mb = max(1, int(default_mb))
    if len(steady) >= MIN_SAMPLES:
        session = max(float(COST_FLOOR_MB), _p75(steady))
        source = "measured"
    else:
        session = float(default_mb)
        source = "default"
    if len(peaks) >= MIN_SAMPLES:
        top = _p75(peaks)
    else:
        top = float(default_mb)
    top = min(max(top, session), session * PEAK_CAP_RATIO)
    return {
        "session_mb": int(round(session)),
        "peak_mb": int(round(top)),
        "samples": len(steady) if source == "measured" else 0,
        "source": source,
    }


def reserve_bytes(total: float) -> int:
    """What the machine always keeps: the low line (``max(share of RAM,
    absolute floor)`` from :func:`memory_pressure.thresholds`), never under
    :data:`RESERVE_FLOOR_BYTES`."""
    try:
        th = memory_pressure.thresholds()["low"]
        line = max(float(th[0]) * float(total), float(th[1]))
    except Exception:  # noqa: BLE001
        line = 0.0
    return int(max(float(RESERVE_FLOOR_BYTES), line))


def _penalties(snap: dict) -> Tuple[int, int]:
    """``(swap penalty, PSI penalty)`` in bytes for a memory snapshot."""
    total = float(snap.get("total") or 0)
    swap_used = max(
        0.0, float(snap.get("swap_total") or 0) - float(snap.get("swap_free") or 0)
    )
    swap_pen = min(swap_used, SWAP_PENALTY_SHARE * total)
    swap_in = snap.get("swap_in_mb_s")
    if snap.get("kernel_pressure") in (1, 2) and swap_in is None:
        # macOS with its kernel at normal or warn pressure and no swap-in
        # rate yet (the first seconds after boot, or the counter unreadable):
        # it parks idle compressed memory in swap routinely, so swap in use
        # alone says nothing (warn is routine on a busy Mac: memory_pressure's
        # module docstring). With a rate, the rule below is the same as on
        # Linux: swap in use counts only while pages are coming back. A Mac's
        # ``available`` is its kernel's generous estimate, which does not
        # fall as it starts to swap; this is what makes the budget see it.
        swap_pen = 0.0
    if swap_in is not None:
        try:
            if float(swap_in) < SWAP_PENALTY_FROM_MB_S:
                swap_pen = 0.0
        except (TypeError, ValueError):
            pass
    if swap_pen and swap_in is not None and "swap_in_steady_mb_s" in snap:
        # macOS: the rate is a one-minute average, so a single burst (an
        # idle app brought back from swap) reads 1 MB/s for the next minute.
        # The swap counts only while both halves of that minute swapped in
        # (memory_pressure._swapin_steady); unknown yet reads as a burst.
        try:
            steady = snap.get("swap_in_steady_mb_s")
            if steady is None or float(steady) < SWAP_PENALTY_FROM_MB_S / 4.0:
                swap_pen = 0.0
        except (TypeError, ValueError):
            pass
    psi = snap.get("psi") or {}
    try:
        a10 = float(psi.get("some_avg10") or 0.0)
        a60 = float(psi.get("some_avg60") or 0.0)
    except (TypeError, ValueError, AttributeError):
        a10 = a60 = 0.0
    psi_pen = 0.0
    if a10 >= PSI_PENALTY_FROM and a10 > a60:
        psi_pen = total * min(PSI_PENALTY_MAX, a10 / PSI_PENALTY_DIVISOR)
    return int(swap_pen), int(psi_pen)


def _mb(n) -> int:
    return int(round(float(n or 0) / _MiB))


def budget(
    snap: dict,
    cost: dict,
    warming_mb: Iterable[Optional[int]] = (),
    *,
    reserve: Optional[int] = None,
    live: Optional[int] = None,
    cap: int = 0,
) -> dict:
    """How many more sessions fit now (pure; ``snap`` a
    :func:`memory_pressure.snapshot`, ``cost`` a :func:`learned_cost`,
    ``warming_mb`` the current size of each agent still warming, None when
    unmeasured)::

        {"room": n | None, "session_mb", "peak_mb", "available_mb",
         "reserve_mb", "penalty_mb", "to_come_mb", "free_mb", "short_mb",
         "level", "source", "samples", "live", "cap", "why"}

    ``free = available - reserve - penalties - to_come``, where each warming
    agent still has ``peak - its size now`` to come (all of ``peak`` when
    unmeasured); ``room = floor(free / session)``, 0 while the level is low
    or critical, never past the live cap. ``room`` None: memory unknown and
    no cap. ``short_mb``: what one more session is missing (0 when it fits).
    """
    lvl = str(snap.get("level") or "unknown")
    total = float(snap.get("total") or 0)
    session_b = max(1, int(cost.get("session_mb") or DEFAULT_WARMUP_MB)) * _MiB
    peak_b = max(session_b, int(cost.get("peak_mb") or 0) * _MiB)
    out = {
        "room": None,
        "session_mb": _mb(session_b),
        "peak_mb": _mb(peak_b),
        "available_mb": None,
        "reserve_mb": None,
        "penalty_mb": 0,
        "to_come_mb": 0,
        "free_mb": None,
        "short_mb": 0,
        "level": lvl,
        "source": cost.get("source") or "default",
        "samples": int(cost.get("samples") or 0),
        "live": live,
        "cap": int(cap or 0),
        "why": "",
    }
    left_by_cap: Optional[int] = None
    if cap and live is not None:
        left_by_cap = max(0, int(cap) - int(live))
    if total <= 0 or lvl not in ("ok", "low", "critical"):
        out["room"] = left_by_cap
        out["why"] = (
            "memory is not measured here; %d agents are running and automatic "
            "starts stop at %d" % (live or 0, cap)
            if left_by_cap is not None
            else "memory is not measured on this machine: nothing is held for it"
        )
        return out
    avail = float(snap.get("available") or 0)
    res = float(reserve_bytes(total) if reserve is None else reserve)
    swap_pen, psi_pen = _penalties(snap)
    to_come = 0.0
    for cur in warming_mb or ():
        if cur is None:
            to_come += peak_b
        else:
            to_come += max(0.0, peak_b - float(cur) * _MiB)
    free = avail - res - swap_pen - psi_pen - to_come
    # Inside WSL: Windows has to hold the new agent too (the VM grows into
    # host memory), so the host's headroom over its own low line caps it.
    # The headroom counts the guest memory the VM already holds and can
    # reuse (memory_pressure.host_headroom): that costs Windows nothing.
    host = snap.get("host") or {}
    host_free: Optional[float] = None
    if host.get("total"):
        host_free = (
            memory_pressure.host_headroom(host)
            - memory_pressure.host_low_line(float(host["total"]))
            - to_come
        )
        free = min(free, host_free)
    room = max(0, int(free // session_b)) if free > 0 else 0
    # ``critical`` holds every automatic start. ``low`` holds them unless
    # there is still clear room after the reserve, the swap and stall
    # penalties and the agents still starting (:data:`LOW_ADMIT_ROOM`): a
    # low that rests on a mild stall or on swap-in with GBs free then paces
    # starts (the full stagger, :func:`spacing_for`) instead of stopping
    # them. A low on the available floor never has that room: the reserve
    # IS that floor.
    if lvl == "critical" or (lvl == "low" and room < LOW_ADMIT_ROOM):
        room = 0
    out.update(
        available_mb=_mb(avail),
        reserve_mb=_mb(res),
        penalty_mb=_mb(swap_pen + psi_pen),
        to_come_mb=_mb(to_come),
        free_mb=_mb(free),
        short_mb=max(0, _mb(session_b - max(0.0, free))),
    )
    each = "each agent ~%s (%s)" % (
        _gb(session_b),
        (
            "measured over %d sessions" % out["samples"]
            if out["source"] == "measured"
            else "no measurements yet"
        ),
    )
    parts = ["%s available" % _gb(avail), "%s reserve" % _gb(res)]
    if swap_pen:
        parts.append("%s for swap in use" % _gb(swap_pen))
    if psi_pen:
        parts.append("%s for a rising memory stall" % _gb(psi_pen))
    if to_come:
        parts.append("%s still to come for agents starting" % _gb(to_come))
    sums = " − ".join(parts)
    if host_free is not None and free == host_free:
        sums = "Windows has %s available over its own reserve of %s" % (
            _gb(memory_pressure.host_headroom(host)),
            _gb(memory_pressure.host_low_line(float(host["total"]))),
        )
    if lvl in ("low", "critical") and room == 0:
        out["why"] = memory_pressure.describe(snap) or "memory is %s" % lvl
    elif room == 0:
        out["why"] = (
            "one more agent needs ~%s; only %s is free above the reserve (%s)"
            % (_gb(session_b), _gb(max(0.0, free)), sums)
        )
    else:
        out["why"] = "room for %d more session%s: %s, %s" % (
            room,
            "" if room == 1 else "s",
            sums,
            each,
        )
    if left_by_cap is not None and left_by_cap < room:
        room = left_by_cap
        out["why"] = "%d agents are running; automatic starts stop at %d" % (
            live,
            cap,
        )
    out["room"] = room
    return out


def capacity(now: Optional[float] = None) -> dict:
    """The budget for an orchestrator or the UI (``GET /api/memory/capacity``,
    MCP ``whoami`` / ``spawn_session`` / ``start_team_run``): :func:`budget`'s
    fields plus ``warming`` and ``hint``, one line to plan a worker count
    from. Never raises."""
    try:
        a = assess(now=now)
        b = dict(a["budget"])
        b["warming"] = a["warming"]
        b["hint"] = capacity_hint(b)
        return b
    except Exception as err:  # noqa: BLE001
        return {
            "room": None,
            "session_mb": DEFAULT_WARMUP_MB,
            "why": str(err),
            "hint": "",
        }


def capacity_hint(b: dict) -> str:
    """``"room for 2 more sessions now; more will queue"`` and its kin."""
    room = b.get("room")
    if room is None:
        return "memory is not measured here: spawns are not held back for it"
    if room > 0:
        return (
            "room for %d more session%s now (~%d MB per agent, plus what it "
            "runs); more will queue"
        ) % (
            room,
            "" if room == 1 else "s",
            int(b.get("session_mb") or 0),
        )
    if b.get("level") in ("low", "critical"):
        return "no room now (%s); a spawn will queue until memory allows" % (
            b.get("why") or "memory is low"
        )
    if b.get("short_mb"):
        return (
            "no room for another session now: its agent needs ~%d MB, %d MB more "
            "than is free above the reserve; a spawn will queue until memory allows"
            % (int(b.get("session_mb") or 0), int(b.get("short_mb") or 0))
        )
    return "no room for another session now (%s); a spawn will queue" % (
        b.get("why") or "the live-agent cap"
    )


# --------------------------------------------------------------------------- #
# Which agents are live, and which are still warming up
# --------------------------------------------------------------------------- #
def _tmux_agents() -> Optional[List[Tuple[str, float]]]:
    """``[(tmux session name, created epoch)]`` for every MindFlock agent tmux
    session, ``[]`` with no tmux server, None when tmux can't be asked."""
    try:
        out = mux.run(
            ["tmux", "list-sessions", "-F", "#{session_name} #{session_created}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:  # noqa: BLE001
        # Any failure to ask (not only OSError / SubprocessError: the native
        # Windows session host's client can raise others) is "can't be
        # asked" — assess()/decide() promise never to raise, and every
        # person's create runs through them first.
        return None
    if out.returncode != 0:
        return []  # "no server running": no agents at all
    agents: List[Tuple[str, float]] = []
    for line in out.stdout.splitlines():
        name, _, created = line.strip().rpartition(" ")
        if not name.startswith(_TMUX_PREFIX) or name.endswith(_SHELL_SUFFIX):
            continue
        try:
            agents.append((name, float(created)))
        except ValueError:
            agents.append((name, 0.0))
    return agents


#: The probe :func:`assess` uses. Tests replace it (``set_probe``).
_PROBE: Callable[[], Optional[List[Tuple[str, float]]]] = _tmux_agents
_PROBE_CACHE: Dict[str, object] = {"at": -1e18, "val": None}
_LOCK = threading.RLock()
#: Launches admitted by this process: ``{key: epoch}``. The key is the
#: session's tmux name when known (deduped against the probe), else its title.
_ADMITTED: Dict[str, float] = {}
#: The last automatic launch the gate let through (epoch), for the spacing.
_LAST_AUTO = {"at": 0.0}
#: What each noted start replaced, so a launch that fails can take its
#: admission back (:func:`unnote_start`): ``{key: (its stamp, the key's
#: previous admitted stamp or None, the previous _LAST_AUTO or None when the
#: start was not automatic)}``.
_UNDO: Dict[str, Tuple[float, Optional[float], Optional[float]]] = {}


def set_probe(fn: Optional[Callable[[], Optional[List[Tuple[str, float]]]]]) -> None:
    """Replace the agent probe (None restores tmux). Test hook."""
    global _PROBE
    _PROBE = fn or _tmux_agents
    _PROBE_CACHE.update({"at": -1e18, "val": None})


def _agents(fresh: bool = False) -> Optional[List[Tuple[str, float]]]:
    now = time.monotonic()
    if not fresh and now - float(_PROBE_CACHE["at"]) < _PROBE_SECONDS:  # type: ignore[arg-type]
        return _PROBE_CACHE["val"]  # type: ignore[return-value]
    try:
        val = _PROBE()
    except Exception:  # noqa: BLE001 — a probe never fails a launch
        val = None
    _PROBE_CACHE.update({"at": now, "val": val})
    return val


def _tmux_name(title: str) -> str:
    try:
        from backend.session.tmux import tmux as _tmux

        return _tmux.to_mindflock_tmux_name(title)
    except Exception:  # noqa: BLE001 — the pipeline may lack the engine path
        return _TMUX_PREFIX + "".join(title.split()).replace(".", "_").replace(":", "_")


def note_start(title: str, *, auto: bool = False, now: Optional[float] = None) -> None:
    """Record that ``title``'s agent is being launched now, so it counts as
    warming before its tmux session exists. ``auto``: the start was
    automatic, so the next automatic one is spaced from it."""
    now = time.time() if now is None else now
    key = _tmux_name(title)
    with _LOCK:
        prev = _ADMITTED.get(key)
        _ADMITTED[key] = now
        for k, t in list(_ADMITTED.items()):
            if now - t >= WARMUP_SECONDS:
                _ADMITTED.pop(k, None)
        for k, rec in list(_UNDO.items()):
            if now - rec[0] >= WARMUP_SECONDS:
                _UNDO.pop(k, None)
        prev_auto: Optional[float] = None
        if auto:
            prev_auto = _LAST_AUTO["at"]
            _LAST_AUTO["at"] = now
        _UNDO[key] = (now, prev, prev_auto)
    _PROBE_CACHE.update({"at": -1e18})


def unnote_start(title: str) -> bool:
    """Take back :func:`note_start` for a launch that failed → True when it
    was taken back. Without this a failed launch read as an agent warming up
    for :data:`WARMUP_SECONDS` (memory "to come" that never comes) and held
    the next automatic start a whole stagger. Its admitted entry goes (or
    goes back to the one it replaced), and the stagger goes back to the
    previous automatic start unless another start was noted since. Nothing
    is taken back when a tmux session for ``title`` exists after all: then
    an agent did start and it counts. Never raises."""
    key = _tmux_name(title)
    agents = _agents(fresh=True)
    if agents and any(n == key for n, _c in agents):
        return False
    now = time.time()
    with _LOCK:
        rec = _UNDO.pop(key, None)
        if rec is None:
            return False
        stamp, prev, prev_auto = rec
        if _ADMITTED.get(key) == stamp:
            if prev is None or now - prev >= WARMUP_SECONDS:
                _ADMITTED.pop(key, None)
            else:
                _ADMITTED[key] = prev
        if prev_auto is not None and _LAST_AUTO["at"] == stamp:
            _LAST_AUTO["at"] = prev_auto
    _PROBE_CACHE.update({"at": -1e18})
    return True


def assess(*, fresh: bool = False, now: Optional[float] = None) -> dict:
    """The numbers behind a decision::

        {"memory": <memory_pressure.snapshot()>, "level": str,
         "cpu": <cpu_pressure.level()>,
         "live": int | None, "warming": int, "cap": int,
         "warmup_bytes": int, "projected_available": bytes | None,
         "projected_level": "ok"|"low"|"critical"|"unknown",
         "cost": <learned_cost()>, "to_come": bytes, "budget": <budget()>}

    ``projected_*``: what memory would read once the warming agents have
    grown — each to the learned peak (``cost["peak_mb"]``) from the size it
    reads now (all of it when unmeasured); ``warmup_bytes`` is that peak in
    bytes. ``live`` is None when tmux can't be read. Never raises."""
    now = time.time() if now is None else now
    snap = memory_pressure.snapshot(fresh=fresh)
    agents = _agents(fresh=fresh)
    with _LOCK:
        admitted = {k: t for k, t in _ADMITTED.items() if now - t < WARMUP_SECONDS}
        # A launch still in flight counts as warming whatever its age: a
        # create can provision for minutes before its agent even starts.
        for it in _INFLIGHT:
            admitted.setdefault(it.get("tmux") or _tmux_name(it["title"]), now)
    names = {n for n, _c in agents or []}
    warming_names = {n for n, c in agents or [] if c and now - c < WARMUP_SECONDS}
    warming_names |= set(admitted)
    live = None if agents is None else len(names | set(admitted))
    total = float(snap.get("total") or 0)
    # The cost of one MORE session is its agent's: what else runs in the
    # sessions' panes is already out of ``available`` (2026-11-12).
    mb, peak = _agent_sizes()
    by_tmux = {_tmux_name(t): t for t in set(mb) | set(peak)}
    warming_titles = {by_tmux[n] for n in warming_names if n in by_tmux}
    cost = learned_cost(mb, peak, warming_titles, _mb(warmup_bytes()))
    warming_mb: List[Optional[int]] = [
        mb.get(by_tmux[n]) if n in by_tmux else None for n in sorted(warming_names)
    ]
    peak_b = int(cost["peak_mb"]) * _MiB
    to_come = sum(
        peak_b if cur is None else max(0, peak_b - int(cur) * _MiB)
        for cur in warming_mb
    )
    cap = live_cap(total)
    try:
        from backend import cpu_pressure

        cpu_snap = cpu_pressure.snapshot(fresh=fresh)
        cpu = str(cpu_snap.get("level") or "unknown")
        psi60 = (cpu_snap.get("psi") or {}).get("some_avg60")
        cpu_idle = (
            cpu == "ok" and isinstance(psi60, (int, float)) and psi60 < CPU_IDLE_PSI
        )
    except Exception:  # noqa: BLE001 — CPU is a hint, never a failure
        cpu, cpu_idle = "unknown", False
    out = {
        "cpu": cpu,
        "cpu_idle": cpu_idle,
        "memory": snap,
        "level": str(snap.get("level") or "unknown"),
        "live": live,
        "warming": len(warming_names),
        "cap": cap,
        "warmup_bytes": peak_b,
        "projected_available": None,
        "projected_level": "unknown",
        "cost": cost,
        "to_come": int(to_come),
        "budget": budget(snap, cost, warming_mb, live=live, cap=cap),
    }
    if snap.get("level") in ("ok", "low", "critical") and not warming_names:
        # Nothing warming: the projection IS the reading (its hysteresis and
        # settings included).
        out["projected_available"] = snap.get("available")
        out["projected_level"] = out["level"]
    elif total and snap.get("level") in ("ok", "low", "critical"):
        projected = float(snap.get("available") or 0) - to_come
        out["projected_available"] = int(max(0.0, projected))
        th = memory_pressure.thresholds()
        share = projected / total

        def _past(line) -> bool:
            return (line[0] > 0 and share <= line[0]) or projected <= line[1]

        if _past(th["critical"]):
            out["projected_level"] = "critical"
        elif _past(th["low"]):
            out["projected_level"] = "low"
        else:
            out["projected_level"] = "ok"
    return out


def _gb(n) -> str:
    return "%.1f GB" % (float(n or 0) / _GiB)


def _about(mb) -> str:
    """Megabytes as a person reads them: whole GB from 1.5 GB up, one
    decimal below ("0.7 GB"), never "0 GB"."""
    gb = max(0.0, float(mb or 0)) / 1024.0
    if gb >= 1.5:
        return "%d GB" % int(round(gb))
    return "%.1f GB" % max(0.1, round(gb, 1))


def room_words(b: dict) -> str:
    """Why a computer has no room for another session, in one plain
    sentence for the person ("" while it has room, or when memory is not
    measured and no cap is reached): the :func:`budget` it was read from,
    numbers rounded, no gate words. The peer report carries it (fair_share
    ``headroom.room_words``) so the sending computer can say it after "<computer>
    has no room for another session" (u10 finding 10: the reason was only
    in that computer's own GET /api/launch-gate)::

        one more agent needs about 2 GB; 6 GB is free, but 5 GB is held
        back: 3 GB kept free for the system, 2 GB for agents still starting
    """
    b = b or {}
    if b.get("room") != 0:
        return ""
    live, cap = b.get("live"), int(b.get("cap") or 0)
    if cap and isinstance(live, int) and live >= cap:
        return "%d agents are already running, the most it starts by itself" % live
    lvl = str(b.get("level") or "")
    if lvl == "critical":
        return "its memory is critically low, so it starts nothing new by itself"
    avail, need = b.get("available_mb"), b.get("session_mb")
    if not isinstance(avail, (int, float)) or not isinstance(need, (int, float)):
        return (
            "its memory is low, so it starts nothing new by itself"
            if lvl == "low"
            else ""
        )
    held = [
        (b.get("reserve_mb") or 0, "kept free for the system"),
        (b.get("penalty_mb") or 0, "as a margin while memory is under strain"),
        (b.get("to_come_mb") or 0, "for agents still starting"),
    ]
    head = "one more agent needs about %s; " % _about(need)
    usable = b.get("free_mb")
    if (
        isinstance(usable, (int, float))
        and avail - sum(mb for mb, _w in held) - usable > 256
    ):
        # Inside WSL the host's own headroom capped it (:func:`budget`).
        return head + "%s is free here, but Windows has too little to spare" % _about(
            avail
        )
    held = [(mb, words) for mb, words in held if mb >= 100]
    if not held:
        return head + "only %s is free" % _about(avail)
    total = sum(mb for mb, _w in held)
    return head + "%s is free, but %s held back: %s" % (
        _about(avail),
        "all of it is" if total >= avail else "%s is" % _about(total),
        ", ".join("%s %s" % (_about(mb), words) for mb, words in held),
    )


def _worst(a: dict) -> str:
    """The worse of the level now and the projected level."""
    rank = {"unknown": 0, "ok": 0, "low": 1, "critical": 2}
    lvl, proj = a["level"], a["projected_level"]
    return lvl if rank.get(lvl, 0) >= rank.get(proj, 0) else proj


def _memory_reason(a: dict) -> str:
    snap = a["memory"]
    lvl = a["level"]
    if lvl in ("low", "critical"):
        return memory_pressure.describe(snap)
    # Ok now, but not once the warming agents have grown.
    return "%d agent%s still starting (~%s to come): only %s would be left" % (
        a["warming"],
        "" if a["warming"] == 1 else "s",
        _gb(a.get("to_come", a["warming"] * a["warmup_bytes"])),
        _gb(a["projected_available"]),
    )


def _budget_full(a: dict) -> bool:
    """Whether the budget has no room for one more session while the level
    itself reads ok (one more would take the machine past its reserve)."""
    b = a.get("budget") or {}
    return b.get("room") == 0 and b.get("level") == "ok" and bool(b.get("short_mb"))


def _low_with_room(a: dict) -> bool:
    """Memory reads ``low`` now (not critical, now or projected) and the
    budget still has room for :data:`LOW_ADMIT_ROOM` sessions: automatic
    starts go on, one per full stagger. On 2026-12-11, 27 automatic starts
    waited 6 minutes on average (15 at most) behind a level held by swap-in
    with 8-14 GB available, and routes parked on "couldn't start the
    reviewer"."""
    if a.get("level") != "low" or a.get("projected_level") == "critical":
        return False
    room = (a.get("budget") or {}).get("room")
    return isinstance(room, int) and room >= LOW_ADMIT_ROOM


def decide(
    kind: str = "auto",
    *,
    now: Optional[float] = None,
    fresh: bool = False,
    capped: bool = True,
) -> dict:
    """Whether a launch may start now → ``{"decision", "reason", "why",
    "level", "assess"}``. ``why`` names what holds an automatic start:
    ``"memory"`` (the level now), ``"warming"`` (the level once the agents
    still starting have grown), ``"cpu"`` (ladder step 1 for CPU:
    core.cpu_level busy for :data:`cpu_level.STARTS_WAIT_AFTER`; after the
    memory check, so memory wins), ``"cap"``, ``"spacing"``; ``""`` on go.

    ``kind="auto"``: ``"go"`` or ``"wait"`` (memory low/critical now or once
    the warming agents grow; the live cap reached; or within
    :func:`spacing_for` of the previous automatic launch).
    ``kind="person"``: ``"go"``, ``"confirm"`` (low now) or ``"refuse"``
    (critical now). Both need the person's Start anyway; they differ only in
    wording. A person is never asked over the projection of agents still
    warming or the room estimate — those pace automatic starts only.
    ``level`` is the level now for a person, else the worse of now and
    projected. Never raises.

    The budget (:func:`budget`): an automatic start also waits (``why``
    ``"memory"``) while the level reads ok but one more session would not
    fit above the reserve — checked after the cap.

    ``capped=False``: a start a person asked for that waits its turn (the
    rest of New's lines, :func:`spawn_intent.asked`): paced like an automatic
    start, but the live-agent cap, which is for automatic starts, does not
    hold it (judge 7 daily 4)."""
    now = time.time() if now is None else now
    a = assess(fresh=fresh, now=now)
    worst = _worst(a)
    out = {"decision": "go", "reason": "", "why": "", "level": worst, "assess": a}
    if kind == "person":
        # A person's start asks only on memory that is in trouble NOW (the
        # level: sustained stalls, swap-in, OOM kills, a truly small floor,
        # Windows' commit charge). The projection of agents still warming
        # and the room estimate are guesses that pace AUTOMATIC starts; a
        # person asked "are you sure?" with 13 GB free over them read as
        # arbitrary (owner, 2026-11-10).
        now_level = str(a.get("level") or "ok")
        out["level"] = now_level
        if now_level == "critical":
            out.update(decision="refuse", reason=_memory_reason(a))
        elif now_level == "low":
            out.update(decision="confirm", reason=_memory_reason(a))
        return out
    if worst in ("low", "critical") and not _low_with_room(a):
        out.update(
            decision="wait",
            reason=_memory_reason(a),
            why="memory" if a["level"] in ("low", "critical") else "warming",
        )
        return out
    # Ladder step 1 for CPU (SPEC §13.1, T-146): busy for 30 s holds
    # automatic starts ("Waits for CPU"). Never a person's (returned above).
    cpu_wait = _cpu_wait(now)
    if cpu_wait:
        out.update(decision="wait", why="cpu", reason=cpu_wait)
        return out
    # A drive an agent CLI reads at start is not answering (core.start_guard
    # saw a retryable start failure on it in the last minute, and its newest
    # probe still fails): starting more agents now only fails each the same
    # way. A short hold — it lifts as soon as the file answers its probe, and
    # a minute after the last failure at most. Every automatic start waits,
    # not only one of the CLI that failed: the gate is asked before a create
    # has an instance, and the stall is a machine-wide state.
    try:
        from backend.web.core import start_guard as _start_guard

        drive = _start_guard.drive_hold(now)
    except Exception:  # noqa: BLE001 — a hint, never a reason to refuse
        drive = None
    if drive:
        out.update(decision="wait", why="drive", reason="waiting: " + drive)
        return out
    cap, live = a["cap"], a["live"]
    if capped and cap and live is not None and live >= cap:
        out.update(
            decision="wait",
            why="cap",
            reason="%d agents are running; automatic starts stop at %d on this "
            "machine" % (live, cap),
        )
        return out
    if _budget_full(a):
        out.update(decision="wait", why="memory", reason=a["budget"]["why"])
        return out
    spacing = spacing_for(a)
    with _LOCK:
        last = _LAST_AUTO["at"]
    if spacing and last and now - last < spacing:
        reason = "the last agent started %ds ago; automatic starts are %ds apart" % (
            int(now - last),
            int(spacing),
        )
        if spacing < auto_spacing():
            reason += " while there is room for %d more" % a["budget"]["room"]
        elif a.get("cpu") == "overloaded":
            reason += " while the CPU is overloaded"
        out.update(decision="wait", why="spacing", reason=reason)
    return out


def _cpu_wait(now: float) -> str:
    """core.cpu_level.starts_wait: "" unless the CPU has read busy long
    enough for automatic starts to wait. Never raises (unknown = go)."""
    try:
        from backend.web.core import cpu_level as _cpu_level

        return _cpu_level.starts_wait(now)
    except Exception:  # noqa: BLE001 — a hint, never a reason to refuse
        return ""


def room(now: Optional[float] = None) -> Optional[int]:
    """How many more agents automatic starts may begin now (:func:`budget`):
    the room above the reserve at the learned per-session cost, after the
    growth still to come of the agents warming, never past the live cap.
    None = no limit known (memory unknown, no cap). For a caller that starts
    several at once (a team run's pass). Never raises."""
    try:
        return assess(now=now)["budget"]["room"]
    except Exception:  # noqa: BLE001 — advisory
        return None


def person_refusal(verdict: dict) -> Optional[dict]:
    """The 409 body for a person's start that needs their Start anyway, or
    None when ``verdict`` (from :func:`decide` ``kind="person"``) is go.
    ``{"error", "memory_confirm": true, "level", "reason", "message", "free",
    "memory", "warming", "live"}``. ``message`` is the dialog's own line.

    It leads with the verdict's reason, the signals that set the level
    (:func:`memory_pressure.describe`): ``"Memory is critical: processes
    stalled on memory 34% of the last minute."``. A person is asked only on
    the level now (since 0.14.3), so the level is always the cause: the
    line never adds the room estimate, which once read "No room for another
    session" under a PSI refusal with 13 GB available. A snapshot without
    ``why`` (an older shape) falls back to the free amount."""
    if verdict.get("decision") == "go":
        return None
    a = verdict.get("assess") or {}
    snap = a.get("memory") or {}
    critical = verdict.get("decision") == "refuse"
    reason = str(verdict.get("reason") or "").strip().rstrip(".")
    if reason and any(snap.get("why") or []):
        head = reason[:1].upper() + reason[1:] + "."
    else:
        head = "Memory is %s: %s free." % (
            "critically low" if critical else "low",
            _gb(snap.get("available")),
        )
    if a.get("warming"):
        head += " %d agent%s still starting will take ~%s more." % (
            a["warming"],
            "" if a["warming"] == 1 else "s",
            _gb(a.get("to_come", a["warming"] * a.get("warmup_bytes", 0))),
        )
    tail = (
        " Starting another agent will likely freeze the machine."
        if critical
        else " Starting another agent may freeze the machine."
    )
    b = a.get("budget") or {}
    return {
        "capacity": {
            "room": b.get("room"),
            "session_mb": b.get("session_mb"),
            "reserve_mb": b.get("reserve_mb"),
        },
        # What a client without the app's dialog shows (the phone, the CLI).
        "error": "%s%s (send it again with start_anyway: true to start it "
        "regardless)" % (head, tail),
        "memory_confirm": True,
        "level": "critical" if critical else "low",
        "reason": reason,
        "message": head + tail,
        "free": snap.get("available"),
        "total": snap.get("total"),
        "warming": a.get("warming", 0),
        "live": a.get("live"),
        "memory": snap,
    }


def elsewhere(payload: Optional[dict] = None) -> Optional[dict]:
    """Where a person's new session could start instead while this computer
    is short (SPEC §13.1 step 1, round 5 OD-64): the computer placement picks
    for it among those that take sessions, held to the same target rules as
    a move made unasked (switched on under Can take sessions, memory ok,
    room, not on battery, an account with room) → ``{"device", "label"}``,
    or None (one computer, or none qualifies). The New
    session dialog presets its Where chip to it instead of asking. Blocking
    (a git config read for the repo key); never raises."""
    try:
        from backend.web.core import placement as _placement

        cands = _placement.candidates()
        if _placement.reachable_count(cands) < 2:
            return None
        needs = dict(_placement.task_for(dict(payload or {}), cands), automatic=True)
        # Among the others only: the gate has just said this one is short,
        # and placement's score would keep it here for "no transfer needed".
        others = [c for c in cands if not c.get("here")]
        d = _placement.decide(needs, others)
        if not d or d.get("here") or d.get("blocked") or not d.get("device"):
            return None
        return {"device": str(d["device"]), "label": str(d.get("label") or d["device"])}
    except Exception:  # noqa: BLE001 — a suggestion never blocks the answer
        return None


# --------------------------------------------------------------------------- #
# The FIFO queue of automatic launches waiting for memory
# --------------------------------------------------------------------------- #
class QueueFull(Exception):
    """More launches are already waiting than :func:`queue_max` allows."""


#: A queued launch: called with no arguments, in its own thread (the
#: background drainer) or the caller's (:func:`drain_once`,
#: :func:`start_now`). It returns an error string ("" / None = started) or
#: raises.
Launch = Callable[[], Optional[str]]

_IDS = itertools.count(1)
#: FIFO. Each item is ``{"id", "title", "kind", "source", "since", "reason",
#: "why", "launch", "parent", "creates", "args"}``. ``launch`` stays
#: server-side.
_QUEUE: List[dict] = []
#: Admitted launches that have not returned yet, oldest first. They have
#: left the queue (no row says "Waiting for memory" any more) but are still
#: saved (``inflight: true``): a create can provision for minutes, and a
#: restart in that window must not lose it. Each also carries ``tmux`` (its
#: tmux name, counted as warming by :func:`assess`), ``done`` (an Event set
#: once the launch returned) and ``error`` (its outcome).
_INFLIGHT: List[dict] = []
#: The most recent outcome per title (``{"title", "at", "started", "error"}``),
#: so a caller can tell "started" from "failed" once an item has left the queue.
_DONE: Dict[str, dict] = {}
_DONE_MAX = 64
_DRAINER: Dict[str, object] = {"thread": None}
#: Whether :func:`enqueue` starts the background drainer. Never under pytest
#: (tests call :func:`drain_once`).
AUTO_DRAIN = True
#: Called (no args) whenever the queue changes, so the server can republish
#: rows and the memory reading. Set by the server.
on_change: Optional[Callable[[], None]] = None
#: How long Start anyway on a launch that is already starting waits for its
#: outcome (a queued create's own wait is 600 s).
START_NOW_WAIT_SECONDS = 660.0


def _public(it: dict, position: int) -> dict:
    intent = it.get("intent") or spawn_intent.of(
        it.get("kind", ""), it.get("source", "")
    )
    return {
        "id": it["id"],
        "title": it["title"],
        "kind": it["kind"],
        "source": it.get("source", ""),
        "intent": intent,
        "intent_label": spawn_intent.label(intent),
        "parent": it.get("parent", ""),
        "since": it["since"],
        "reason": it.get("reason", ""),
        "why": it.get("why", ""),
        "label": WHY_LABELS.get(it.get("why", ""), ""),
        "position": position,
        "creates": bool(it.get("creates")),
    }


def _changed() -> None:
    cb = on_change
    if cb is None:
        return
    try:
        cb()
    except Exception:  # noqa: BLE001 — a UI nudge never breaks the gate
        pass


def _log(fmt: str, *args) -> None:
    try:
        from backend import log as _mlog

        if _mlog.InfoLog is not None:
            _mlog.InfoLog.Printf("launch gate: " + fmt, *args)
    except Exception:  # noqa: BLE001
        pass


def _wait_line(title: str, kind: str, why: str, reason: str) -> str:
    """The log line for a launch that waits. It says "waits for memory" only
    when memory is what holds it (the level, or the growth of the agents
    still starting); one held by the stagger, the cap or the queue says
    that instead (the old line blamed memory for a 20 s stagger)."""
    reason = reason or "queued"
    if why == "memory":
        return "%s waits for memory (%s): %s" % (title, kind, reason)
    if why == "warming":
        return "%s waits for memory (warming, %s): %s" % (title, kind, reason)
    if why == "cpu":
        return "%s waits for CPU (%s): %s" % (title, kind, reason)
    return "%s waits (%s, %s): %s" % (title, why or "queue", kind, reason)


def _behind(n: int, head: dict) -> str:
    """The reason on a launch with ``n`` others ahead of it in the queue."""
    ahead = "%d launch%s ahead of it" % (n, "" if n == 1 else "es")
    first = head.get("reason") or ""
    return "%s; the first waits: %s" % (ahead, first) if first else ahead


def _put(
    title: str,
    launch: Launch,
    *,
    kind: str,
    source: str,
    reason: str,
    why: str,
    parent: str,
    creates: bool,
    args: Optional[dict],
    since: Optional[float],
    force: bool,
    intent: str = "",
) -> Tuple[dict, bool]:
    """Queue ``title`` or update its queued record (the caller holds
    ``_LOCK``) → ``(public record, whether it is new)``. An update keeps the
    place and replaces the launch AND what describes it (``kind``,
    ``source``, ``creates``, ``args``), so the saved record always rebuilds
    the launch that is really queued. ``force``: past :func:`queue_max`
    (a restore never drops what was saved)."""
    intent = spawn_intent.of(kind, source, intent)
    for i, it in enumerate(_QUEUE):
        if it["title"] == title:
            it.update(
                launch=launch,
                kind=kind,
                source=source,
                creates=creates,
                args=args,
                intent=intent,
            )
            if reason:
                it["reason"] = reason
            if why in WHYS:
                it["why"] = why
            if parent:
                it["parent"] = parent
            return _public(it, i + 1), False
    cap = queue_max()
    if not force and cap and len(_QUEUE) >= cap:
        full = QueueFull(
            "%d launches are already waiting for memory (the most is %d)"
            % (len(_QUEUE), cap)
        )
        _note_refused(title, kind, source, intent, str(full))
        raise full
    # What a person asked for goes ahead of every automatic start, after the
    # others a person asked for; automatic starts keep their order (judge 7
    # daily 4: a line typed in New waited 6 minutes behind an agent's start
    # that the live-agent cap held).
    at = len(_QUEUE)
    if spawn_intent.asked(intent):
        at = next(
            (
                i
                for i, x in enumerate(_QUEUE)
                if not spawn_intent.asked(x.get("intent"))
            ),
            len(_QUEUE),
        )
    if why not in WHYS:
        why = "queue" if at else "memory"
    it = {
        "id": "lq%d" % next(_IDS),
        "title": title,
        "kind": kind,
        "source": source,
        "parent": parent,
        "since": time.time() if since is None else since,
        "reason": reason,
        "why": why,
        "launch": launch,
        "creates": creates,
        "args": args,
        "intent": intent,
    }
    _QUEUE.insert(at, it)
    return _public(it, at + 1), True


def _after_put(pub: dict, added: bool, kind: str) -> None:
    if added:
        _log("%s", _wait_line(pub["title"], kind, pub["why"], pub["reason"]))
    _save()
    _ensure_drainer()
    _changed()


def enqueue(
    title: str,
    launch: Launch,
    *,
    kind: str,
    source: str = "",
    reason: str = "",
    why: str = "",
    parent: str = "",
    creates: bool = False,
    args: Optional[dict] = None,
    since: Optional[float] = None,
    intent: str = "",
    paced: bool = False,
) -> dict:
    """Queue ``title``'s launch (FIFO) → its public record (``position`` 1 =
    next). ``intent`` (core.spawn_intent) says who asked; a PERSON's intent is
    never queued — the launch starts at once in its own thread and the
    record comes back with ``position`` 0 and ``started: true`` — unless
    ``paced``: one of a person's many starts at once (Start all), which waits
    its turn for memory like any start but is NEVER refused (no
    :class:`QueueFull`; the person was already asked before it began). A title
    already queued keeps its place; the newer ``launch`` replaces the older (with its ``kind``, ``source``, ``creates``,
    ``args``), so two relaunch paths don't double-launch.
    ``why``: what holds it (:data:`WHYS`); left out, ``"queue"`` when others
    wait ahead of it, else ``"memory"``.
    ``creates``: the launch creates the session (no row exists yet).
    ``args``: what a restart needs to rebuild the launch (JSON); an item with
    ``args`` is saved to disk and comes back on the next boot through its
    kind's factory (:func:`register_kind`), one without is not.
    Raises :class:`QueueFull` past :func:`queue_max` (the refusal is
    recorded first: :func:`refused`)."""
    if spawn_intent.is_person(intent) and not paced:
        return _start_for_person(title, launch, kind=kind, source=source, intent=intent)
    with _LOCK:
        pub, added = _put(
            title,
            launch,
            kind=kind,
            source=source,
            reason=reason,
            why=why,
            parent=parent,
            creates=creates,
            args=args,
            since=since,
            force=bool(paced and spawn_intent.is_person(intent)),
            intent=intent,
        )
    _after_put(pub, added, kind)
    return pub


def _start_for_person(
    title: str, launch: "Launch", *, kind: str, source: str, intent: str
) -> dict:
    """A person's start handed to :func:`enqueue`: never queued. It flies at
    once (noted as a person's start — no stagger after it) in its own daemon
    thread, like an admitted launch."""
    it = {
        "id": "lq%d" % next(_IDS),
        "title": title,
        "kind": kind,
        "source": source,
        "parent": "",
        "since": time.time(),
        "reason": "",
        "why": "",
        "launch": launch,
        "creates": False,
        "args": None,
        "intent": intent,
    }
    with _LOCK:
        _fly(it, auto=False)
    threading.Thread(target=_finish, args=(it,), daemon=True).start()
    _log("%s starts now: %s asked (never queued)", title, spawn_intent.label(intent))
    pub = _public(it, 0)
    pub["started"] = True
    return pub


def _warm() -> None:
    """Warm the two cached reads, so ``_LOCK`` is never held across a tmux
    call or a /proc read (every row's :func:`waiting` takes it too)."""
    _agents()
    memory_pressure.snapshot()


def _ahead(intent: str = "") -> List[dict]:
    """The queued launches a new one of ``intent`` waits behind (the caller
    holds ``_LOCK``): every one, but for a start a person asked for
    (:func:`spawn_intent.asked`), which waits only behind the others a
    person asked for."""
    if spawn_intent.asked(intent):
        return [x for x in _QUEUE if spawn_intent.asked(x.get("intent"))]
    return list(_QUEUE)


def _admit_locked(key: str, intent: str = "") -> Tuple[bool, str, str]:
    ahead = _ahead(intent)
    if ahead:
        return False, _behind(len(ahead), ahead[0]), "queue"
    verdict = decide("auto", capped=not spawn_intent.asked(intent))
    if verdict["decision"] != "go":
        return False, verdict["reason"], verdict.get("why") or "memory"
    note_start(key, auto=True)
    return True, "", ""


def admit(key: str, intent: str = "") -> Tuple[bool, str, str]:
    """Check and note in one step → ``(go, reason, why)`` (``why`` from
    :data:`WHYS`, ``""`` on go). Go only when nothing waits ahead (FIFO) and
    :func:`decide` says go; the start is then noted (``key``: the title, or
    a placeholder) before the lock is let go, so two concurrent automatic
    starts can't both pass on the same reading. A caller whose launch then
    fails calls :func:`unnote_start`. ``intent``: a start a person asked for
    (the rest of New's lines) waits only behind other such starts, and the
    live-agent cap does not hold it."""
    _warm()
    with _LOCK:
        return _admit_locked(key, intent)


def admit_auto(key: str) -> Tuple[bool, str]:
    """:func:`admit` without the ``why``: ``(go, reason)``."""
    go, reason, _why = admit(key)
    return go, reason


def _placed(title: str, **task) -> Optional[dict]:
    """Device placement's answer for an automatic start that would queue
    here (core.fair_share.ask_placement): a queue-shaped record with
    ``why="placed"`` and the ``device`` when it took the start — so a caller
    launches nothing here — else None (queue it here). Never raises."""
    try:
        from backend.web.core import fair_share as _fair_share

        ans = _fair_share.ask_placement(dict(task, title=title))
    except Exception:  # noqa: BLE001 — placement never loses a start
        return None
    if not ans:
        return None
    return {
        "id": "placed-%s-%d" % (title, int(time.time() * 1000)),
        "title": title,
        "kind": task.get("kind", ""),
        "source": task.get("source", ""),
        "intent": task.get("intent", ""),
        "intent_label": "",
        "parent": task.get("parent", ""),
        "since": time.time(),
        "reason": ans.get("reason") or ("starting on " + ans["device"]),
        "why": "placed",
        "device": ans["device"],
        "position": 0,
        "creates": bool(task.get("creates")),
    }


def gate_auto(
    title: str,
    launch: Launch,
    *,
    kind: str,
    source: str = "",
    parent: str = "",
    creates: bool = False,
    args: Optional[dict] = None,
    intent: str = "",
) -> Optional[dict]:
    """An automatic start's one call: None means go (the start is noted and
    the caller launches inline now; on failure it calls
    :func:`unnote_start`), else the queued record. Someone already waiting
    goes first (FIFO): a launch never jumps the queue, and one already
    queued keeps its place. A PERSON's ``intent`` (core.spawn_intent) always
    goes: it is noted and never queued."""
    if spawn_intent.is_person(intent):
        note_start(title)
        return None
    _warm()
    with _LOCK:
        queued = next((it for it in _QUEUE if it["title"] == title), None)
        if queued is None:
            go, reason, why = _admit_locked(
                title, spawn_intent.of(kind, source, intent)
            )
            if go:
                return None
    if queued is None and creates:
        # No room here now for a NEW session: ask device placement
        # (core.fair_share.ask_placement, a no-op without it) before
        # queueing — outside the lock. A wake, a turn or a queued prompt of
        # an existing session is never offered: it lives here.
        placed = _placed(
            title,
            kind=kind,
            source=source,
            intent=intent,
            parent=parent,
            creates=creates,
            args=args,
            why=why,
            reason=reason,
        )
        if placed is not None:
            # A caller waiting for its turn (ticket_start._await_turn) reads
            # this outcome and stands down: the start runs on that device.
            _record(title, False, "placed")
            return placed
    with _LOCK:
        queued = next((it for it in _QUEUE if it["title"] == title), None)
        if queued is not None:
            reason, why = queued.get("reason") or "", queued.get("why") or ""
        pub, added = _put(
            title,
            launch,
            kind=kind,
            source=source,
            reason=reason,
            why=why,
            parent=parent,
            creates=creates,
            args=args,
            since=None,
            force=False,
            intent=intent,
        )
    _after_put(pub, added, kind)
    return pub


#: Starts the queue refused (QueueFull), newest last — so nothing an
#: automatic start was for is lost without a trace.
_REFUSED: List[dict] = []
_REFUSED_MAX = 64


def _note_refused(title: str, kind: str, source: str, intent: str, error: str) -> None:
    """Record a refused start (the caller may hold ``_LOCK``: no tmux, no
    disk under it — the hold is written by :func:`_hold_refused` in a thread).
    A refused automatic RESTORE also holds its session offline with its
    resume command (core.held), the one place a person already looks for
    sessions that did not come back."""
    rec = {
        "title": title,
        "kind": kind,
        "source": source,
        "intent": intent,
        "intent_label": spawn_intent.label(intent),
        "at": time.time(),
        "error": error,
    }
    _REFUSED.append(rec)
    del _REFUSED[:-_REFUSED_MAX]
    _log("%s refused (%s, %s): %s", title, kind, spawn_intent.label(intent), error)
    # A person's Start all (POST /api/server/revive-all) is paced through
    # here as kind "revive" with source "on demand": it is not an AUTOMATIC
    # restore, so it is listed above but not held under that reason.
    if intent == spawn_intent.RESTORE and "on demand" not in str(source or ""):
        threading.Thread(
            target=_hold_refused, args=(title, intent), daemon=True
        ).start()


def _hold_refused(title: str, intent: str) -> None:
    try:
        from backend.web.core import held as _held

        if _held.hold_refused_restore(title, intent):
            _log("%s held offline: its automatic restore was refused", title)
        _changed()
    except Exception:  # noqa: BLE001 — the record above still stands
        pass


def refused(since: float = 0.0) -> List[dict]:
    """The starts the queue refused since ``since`` (epoch), oldest first:
    ``{"title", "kind", "source", "intent", "intent_label", "at", "error"}``."""
    with _LOCK:
        return [dict(r) for r in _REFUSED if r["at"] >= since]


def waiting(title: str) -> Optional[dict]:
    """``title``'s queued record, or None (also once it is starting)."""
    with _LOCK:
        for i, it in enumerate(_QUEUE):
            if it["title"] == title:
                return _public(it, i + 1)
    return None


def items() -> List[dict]:
    """Every queued record, first first (not the ones already starting)."""
    with _LOCK:
        return [_public(it, i + 1) for i, it in enumerate(_QUEUE)]


def last_outcome(title: str) -> Optional[dict]:
    with _LOCK:
        rec = _DONE.get(title)
        return dict(rec) if rec else None


def _in_flight(title: str) -> Optional[dict]:
    """The in-flight item by title or id (the caller holds ``_LOCK``)."""
    for it in _INFLIGHT:
        if it["title"] == title or it["id"] == title:
            return it
    return None


def _take(title: str) -> Optional[dict]:
    with _LOCK:
        for i, it in enumerate(_QUEUE):
            if it["title"] == title or it["id"] == title:
                it = _QUEUE.pop(i)
                break
        else:
            return None
    _save()
    return it


def cancel(title: str) -> bool:
    """Drop ``title`` (or an item id) from the queue. True if it was there.
    A launch already starting can't be called back: False (its outcome
    lands in :func:`last_outcome`)."""
    it = _take(title)
    if it is None:
        with _LOCK:
            flying = _in_flight(title)
            if flying is not None:
                # Its outcome still lands; it is just never put back
                # (:func:`_finish` on ``MOVING_REFUSED``).
                flying["cancelled"] = True
        if flying is not None:
            _log("%s: not cancelled, it is already starting", title)
        return False
    _log("%s no longer waits (cancelled)", it["title"])
    _record(it["title"], False, "cancelled")
    _changed()
    return True


#: Launches a Close took out of the queue (judge 6 daily 5), kept a while so
#: the Close's Undo can put each back where it stood: ``{title: {"item",
#: "position", "at"}}``. The launch callable stays in memory with it.
_CLOSED: Dict[str, dict] = {}
#: How long a closed launch can still be put back.
CLOSE_UNDO_SECONDS = 120.0


def take_for_close(title: str) -> Optional[dict]:
    """A Close on a session that waits for a slot: take its launch out of
    the queue (it never starts by itself) and keep it for :func:`put_back`
    → its public record, or None when nothing by that name waits."""
    with _LOCK:
        for i, it in enumerate(_QUEUE):
            if it["title"] == title:
                pub = _public(it, i + 1)
                _QUEUE.pop(i)
                _CLOSED[title] = {"item": it, "position": i, "at": time.time()}
                break
        else:
            return None
    _save()
    _log("%s no longer waits (closed)", title)
    _changed()
    return pub


def put_back(title: str, now: Optional[float] = None) -> Optional[dict]:
    """The Close's Undo: put a launch :func:`take_for_close` took back at
    its old place → its public record, or None (none kept, kept too long,
    or the title waits again already)."""
    now = time.time() if now is None else now
    with _LOCK:
        for t in [t for t, k in _CLOSED.items() if now - k["at"] > CLOSE_UNDO_SECONDS]:
            _CLOSED.pop(t, None)
        kept = _CLOSED.pop(title, None)
        if kept is None or any(it["title"] == title for it in _QUEUE):
            return None
        pos = min(int(kept["position"]), len(_QUEUE))
        _QUEUE.insert(pos, kept["item"])
        pub = _public(kept["item"], pos + 1)
    _save()
    _log("%s waits again (the close was undone)", title)
    _ensure_drainer()
    _changed()
    return pub


def _moved_out(title: str) -> bool:
    """Whether ``title``'s input is held for a move between devices
    (core.input_hold) — the ONE predicate the gate uses on both sides:
    :func:`drain_once` never admits such a start, and :func:`_finish` puts a
    start refused with ``MOVING_REFUSED`` back at the head only while it
    still holds (else behind the others). Every launch path that answers
    ``MOVING_REFUSED`` does so only while the input is held
    (``agent_sessions`` for a hold that is not a received copy's empty
    launch, ``sleep.ensure_awake`` for any hold), so a held start is
    skipped, not tried; a received copy whose empty launch would pass waits
    too, until its release — the gate never starts a copy that is still
    being received. A move that is done takes it off
    (``placement_handoff._consume_carried`` cancels it); one that rolls back
    finds it still waiting. False when the hold can't be read: the launch
    then reads the same hold (and fails the same way, or not at all)."""
    try:
        from backend.web.core import input_hold as _input_hold

        return bool(_input_hold.reason(title))
    except (
        Exception
    ):  # noqa: BLE001 — fail open; _finish never re-queues it at the head
        return False


def _moving_refused(err: Optional[str]) -> bool:
    try:
        from backend.web.core.agent_sessions import MOVING_REFUSED
    except Exception:  # noqa: BLE001
        return False
    return bool(err) and MOVING_REFUSED in str(err)


def _record(title: str, started: bool, error: str) -> None:
    with _LOCK:
        _DONE[title] = {
            "title": title,
            "at": time.time(),
            "started": started,
            "error": error,
        }
        while len(_DONE) > _DONE_MAX:
            _DONE.pop(next(iter(_DONE)))


def _fly(it: dict, *, auto: bool) -> None:
    """``it`` (already out of the queue; the caller holds ``_LOCK``) becomes
    in flight: its start is noted (``auto``: the next automatic start is
    spaced from it), and it stays saved until its launch returns."""
    note_start(it["title"], auto=auto)
    it.update(
        inflight=True,
        tmux=_tmux_name(it["title"]),
        done=threading.Event(),
        error=None,
    )
    _INFLIGHT.append(it)


def _finish(it: dict) -> Optional[str]:
    """Run an in-flight launch and settle it → its error, or None. A failed
    launch takes its admission back (:func:`unnote_start`), then the item
    leaves the in-flight list and the disk — or, refused only because its
    session is being moved out, goes back to the queue: at the head while
    :func:`_moved_out` holds (so it is skipped, not retried), else behind
    the others."""
    try:
        err = it["launch"]() or None
    except Exception as exc:  # noqa: BLE001 — one bad launch never stops the queue
        err = str(exc) or exc.__class__.__name__
    if err:
        unnote_start(it["title"])
    moving = _moving_refused(err)
    # Read outside _LOCK (the hold's sweepers reach the handoff module,
    # which cancels starts under _LOCK). The same predicate drain_once skips
    # by: while it holds, the start keeps its place at the head and is never
    # tried; if it does not (the hold just ended, or a launch path refused
    # for a reason the predicate does not see) it goes behind the others,
    # so a start that keeps being refused can never block the ones behind.
    held = moving and _moved_out(it["title"])
    done = it.get("done")
    with _LOCK:
        # Refused because a move began between its admission and its launch
        # (core.input_hold): it goes back to the queue, not away — unless it
        # was cancelled meanwhile (the move is done; it lives there). Read
        # under the lock :func:`cancel` sets it under, so a cancel lands
        # either before this (not put back) or after it (finds it queued and
        # takes it off).
        back = moving and not it.get("cancelled")
        if not back:
            _record(it["title"], err is None, err or "")
        for i, x in enumerate(_INFLIGHT):
            if x is it:
                _INFLIGHT.pop(i)
                break
        it["error"] = err
        if back and not any(x["title"] == it["title"] for x in _QUEUE):
            # A copy: whoever waits on this in-flight one still reads its
            # outcome (``done``, ``error``).
            skip = ("inflight", "tmux", "done", "error", "cancelled")
            copy = {k: v for k, v in it.items() if k not in skip}
            if held:
                _QUEUE.insert(0, copy)
            else:
                _QUEUE.append(copy)
    if back:
        _log("%s waits: %s", it["title"], err)
    elif err:
        _log("%s could not start: %s", it["title"], err)
    else:
        _log("%s started (waited %ds)", it["title"], int(time.time() - it["since"]))
    if done is not None:
        done.set()
    _save()
    _changed()
    return err


def start_now(title: str) -> Tuple[bool, Optional[str]]:
    """Start anyway: launch ``title`` (or an item id) now, past the gate →
    ``(was_queued, error)``. Blocking (the launch runs in this thread). One
    already starting is not launched twice: this waits for its outcome
    (up to :data:`START_NOW_WAIT_SECONDS`)."""
    with _LOCK:
        it: Optional[dict] = None
        for i, x in enumerate(_QUEUE):
            if x["title"] == title or x["id"] == title:
                it = _QUEUE.pop(i)
                break
        flying = None
        if it is None:
            flying = _in_flight(title)
        else:
            _fly(it, auto=False)
    if it is None:
        if flying is None:
            return False, None
        if not flying["done"].wait(START_NOW_WAIT_SECONDS):
            return True, "still starting"
        return True, flying.get("error")
    _save()
    _log("%s: started anyway by a person", it["title"])
    return True, _finish(it)


def _rejudge(why: str, reason: str) -> bool:
    """Bring every waiting record up to date (the caller holds ``_LOCK``):
    the head gets the gate's verdict, each one behind it ``"queue"``. →
    whether anything shown changed."""
    head = _QUEUE[0]
    changed = head.get("why") != why or head.get("reason") != reason
    head["why"], head["reason"] = why, reason
    for i, it in enumerate(_QUEUE[1:], 1):
        r = _behind(i, head)
        if it.get("why") != "queue" or it.get("reason") != r:
            changed = True
        it["why"], it["reason"] = "queue", r
    return changed


def drain_once(now: Optional[float] = None, *, wait: bool = True) -> Optional[str]:
    """One drain step: when the gate says go for the head of the queue, admit
    it → its title, else None (and the waiting records' ``why``/``reason``
    are brought up to date: the head's own verdict, ``"queue"`` behind it).
    The admitted launch leaves the queue for the in-flight list (still
    saved) and runs in this thread (``wait``, the default: tests, and
    callers that rely on it having run) or in its own daemon thread (the
    background drainer, so one slow create never stalls the rest). One
    admission per step; the stagger keeps the next one :func:`spacing_for`
    away."""
    with _LOCK:
        if not _QUEUE:
            return None
        last = _LAST_AUTO["at"]
        titles = [x["title"] for x in _QUEUE]
        # A start a person asked for leads the queue (:func:`_put`): the
        # live-agent cap, which is for automatic starts, does not hold it.
        asked = spawn_intent.asked(_QUEUE[0].get("intent"))
    verdict = decide("auto", now=now, fresh=True, capped=not asked)
    # Read outside _LOCK (core.input_hold's sweepers reach the handoff module).
    away = (
        {t for t in titles if _moved_out(t)} if verdict["decision"] == "go" else set()
    )
    line = ""
    changed = False
    it: Optional[dict] = None
    with _LOCK:
        if not _QUEUE:
            return None
        if _LAST_AUTO["at"] != last:
            # Another automatic start was admitted while this step read
            # memory: its verdict is stale. The next step judges again.
            return None
        if verdict["decision"] != "go":
            head = _QUEUE[0]
            why = verdict.get("why") or "memory"
            if head.get("why") != why:
                line = _wait_line(head["title"], head["kind"], why, verdict["reason"])
            changed = _rejudge(why, verdict["reason"])
        else:
            # The first one not being moved out (:func:`_moved_out`); one
            # that is keeps its place until its move is done or rolled back.
            for i, x in enumerate(_QUEUE):
                if asked and not spawn_intent.asked(x.get("intent")):
                    # Judged without the cap: only a start a person asked
                    # for may go on this verdict.
                    break
                if x["title"] not in away:
                    it = _QUEUE.pop(i)
                    _fly(it, auto=True)
                    break
    if it is None:
        if line:
            _log("%s", line)
        if changed:
            _changed()
        return None
    _save()
    _changed()
    if wait:
        _finish(it)
    else:
        threading.Thread(
            target=_finish, args=(it,), name="launch-gate-start", daemon=True
        ).start()
    return it["title"]


def _drain_loop() -> None:
    try:
        while True:
            with _LOCK:
                if not _QUEUE:
                    return
            try:
                drain_once(wait=False)
            except Exception:  # noqa: BLE001 — the loop outlives one bad step
                pass
            time.sleep(DRAIN_POLL_SECONDS)
    finally:
        with _LOCK:
            _DRAINER["thread"] = None
            again = bool(_QUEUE)
        if again:
            _ensure_drainer()


def _ensure_drainer() -> None:
    if not AUTO_DRAIN or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    with _LOCK:
        th = _DRAINER.get("thread")
        if th is not None and th.is_alive():  # type: ignore[union-attr]
            return
        th = threading.Thread(target=_drain_loop, name="launch-gate", daemon=True)
        _DRAINER["thread"] = th
    th.start()


# --------------------------------------------------------------------------- #
# Persistence: the queue survives a server restart
# --------------------------------------------------------------------------- #
#: Whether the queue is saved to disk. The server turns it on at boot
#: (:func:`restore`); the ticket pipeline (another process, no queue) and the
#: test suite leave it off.
PERSIST = False
#: ``kind -> factory(record) -> launch | None``: how a saved item becomes a
#: launch again after a restart. Each module that queues a kind registers it.
_FACTORIES: Dict[str, Callable[[dict], Optional[Launch]]] = {}
_SAVE_LOCK = threading.Lock()
#: Saves are numbered when their snapshot is taken; one older than the last
#: written is skipped, so two threads saving at once never leave the older
#: picture on disk.
_SAVE_GEN = itertools.count(1)
_SAVE_STATE: Dict[str, int] = {"written": 0}
#: This process's boot. ``id`` is new on every boot: a restart is an
#: ``execv`` that keeps the pid, so the pid alone can't tell this server
#: from the one before it. ``owner`` caches :func:`_owner`.
_BOOT: Dict[str, object] = {"id": os.urandom(6).hex(), "owner": None}
#: Saved items of other owners this process adopted (or dropped)
#: (:func:`_rec_key`), so its saves stop carrying the old copies.
_HANDLED: set = set()
#: Orphans this process has claimed (:func:`_claim_orphans`) and not yet
#: turned back into launches: every save carries them as this process's
#: own, so a claim is never lost between the claim and the queue.
_CLAIMED: List[dict] = []
#: How often a running server looks for orphans (:func:`adopt_orphans`):
#: items whose server stopped and did not come back as the same process.
ORPHAN_POLL_SECONDS = 15.0
_WATCHER: Dict[str, object] = {"thread": None}
#: Called with ``(saved record, sentence)`` for an orphan this process
#: claimed but cannot carry out (no factory for its kind here, or its
#: factory raised), so the failure shows where a person looks (a create's
#: row). Set by core.session_create. A factory that answers None has made
#: its own failure visible.
on_orphan_failed: Optional[Callable[[dict, str], None]] = None


def register_kind(kind: str, factory: Callable[[dict], Optional[Launch]]) -> None:
    """How a saved ``kind`` comes back: ``factory(record)`` gets the saved
    record (``title``, ``kind``, ``source``, ``parent``, ``since``,
    ``creates``, ``args``) and returns its launch, or None to drop it (the
    session is gone, say)."""
    _FACTORIES[kind] = factory


def queue_path() -> str:
    """``$MINDFLOCK_LAUNCH_QUEUE_FILE``, else ``<config dir>/launch_queue.json``."""
    env = os.environ.get("MINDFLOCK_LAUNCH_QUEUE_FILE", "")
    if env:
        return env
    from backend import config

    return os.path.join(config.GetConfigDir(), "launch_queue.json")


def _saved(it: dict) -> dict:
    out = {
        k: it.get(k)
        for k in (
            "title",
            "kind",
            "source",
            "parent",
            "since",
            "reason",
            "why",
            "creates",
            "args",
            "intent",
        )
    }
    out["inflight"] = bool(it.get("inflight"))
    return out


def _proc_start(pid: int) -> Optional[int]:
    """When ``pid`` started (clock ticks since boot, ``/proc/<pid>/stat``
    field 22; without ``/proc`` — native Windows, macOS — psutil's creation
    time in 1/100 s), None where unreadable. Tells a live owner from a
    process that reused its pid."""
    if not os.path.isdir("/proc"):
        try:
            import psutil

            return int(psutil.Process(int(pid)).create_time() * 100)
        except Exception:  # noqa: BLE001 — unknown: the pid alone decides
            return None
    try:
        with open("/proc/%d/stat" % int(pid), "rb") as f:
            raw = f.read().decode("ascii", "replace")
        return int(raw[raw.rindex(")") + 2 :].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _owner() -> dict:
    """``{"pid", "boot", "start"}``: who saved an item (this process)."""
    pid = os.getpid()
    cur = _BOOT.get("owner")
    if (
        not isinstance(cur, dict)
        or cur.get("pid") != pid
        or cur.get("boot") != _BOOT["id"]
    ):
        cur = {"pid": pid, "boot": _BOOT["id"], "start": _proc_start(pid)}
        _BOOT["owner"] = cur
    return dict(cur)


def _pid_alive(pid: int) -> bool:
    """Whether a process ``pid`` exists. On Windows ``os.kill(pid, 0)``
    would TERMINATE it, so there it asks the kernel instead."""
    if os.name == "nt":
        try:
            import ctypes

            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            h = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = ctypes.c_ulong()
                ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
                return bool(ok) and code.value == 259  # STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001 — unknown: adopt it, as before owners
            return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError, OverflowError):
        return False
    return True


def _owner_alive(owner) -> bool:
    """Whether the server that saved an item still runs. Untagged (an older
    version) or unreadable: no. This pid: only under this boot (the same pid
    with another boot id is the server before an ``execv`` restart). Another
    pid: it exists and is still the same process (its start time matches
    when both are known; a reused pid is not the owner)."""
    if not isinstance(owner, dict):
        return False
    try:
        pid = int(owner.get("pid"))
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return owner.get("boot") == _BOOT["id"]
    if not _pid_alive(pid):
        return False
    start = owner.get("start")
    if isinstance(start, int) and not isinstance(start, bool):
        now_start = _proc_start(pid)
        if now_start is not None and now_start != start:
            return False
    return True


def _is_mine(rec: dict) -> bool:
    o = rec.get("owner")
    return (
        isinstance(o, dict)
        and o.get("pid") == os.getpid()
        and o.get("boot") == _BOOT["id"]
    )


def _rec_key(rec: dict) -> str:
    o = rec.get("owner") if isinstance(rec.get("owner"), dict) else {}
    return "%s|%s|%s|%s" % (
        o.get("pid"),
        o.get("boot"),
        rec.get("title"),
        rec.get("since"),
    )


@contextlib.contextmanager
def _file_lock(path: str) -> Iterator[None]:
    """An exclusive lock on ``<path>.lock`` across processes (``flock``),
    for the read-merge-write of a save. Where it can't be had (no fcntl,
    no directory yet) the save goes ahead unlocked."""
    fd: Optional[int] = None
    try:
        import fcntl

        fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
    except (ImportError, OSError):
        if fd is not None:
            os.close(fd)
        fd = None
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)  # closing the descriptor lets the lock go


def _save() -> None:
    """Rewrite the saved queue atomically: this process's items with
    ``args`` (in flight first, then waiting), and every item another owner
    saved, kept as it is (a second server on the same file; a stopped one's
    items wait there for the next boot to adopt), except the ones this
    process adopted. Merged under a file lock. Never raises."""
    if not PERSIST:
        return
    with _LOCK:
        gen = next(_SAVE_GEN)
        mine = [_saved(it) for it in _INFLIGHT + _QUEUE if it.get("args") is not None]
        mine += [dict(rec) for rec in _CLAIMED]
        handled = set(_HANDLED)
    owner = _owner()
    for rec in mine:
        rec["owner"] = owner
    try:
        from backend.web.core import title_store

        with _SAVE_LOCK:
            if gen < _SAVE_STATE["written"]:
                return
            path = queue_path()
            with _file_lock(path):
                on_disk = title_store.load(lambda: path, _clean).get("items") or []
                theirs = [
                    rec
                    for rec in on_disk
                    if isinstance(rec.get("owner"), dict)
                    and not _is_mine(rec)
                    and _rec_key(rec) not in handled
                ]
                title_store.persist(
                    lambda: path, {"v": 1, "items": mine + theirs}, "the launch queue"
                )
            _SAVE_STATE["written"] = gen
    except Exception:  # noqa: BLE001 — a failed save never breaks a launch
        pass


def _clean(doc: dict) -> Dict:
    items = doc.get("items") if isinstance(doc, dict) else None
    out = []
    for it in items if isinstance(items, list) else []:
        if (
            isinstance(it, dict)
            and isinstance(it.get("title"), str)
            and it["title"]
            and isinstance(it.get("kind"), str)
            and isinstance(it.get("args"), dict)
        ):
            out.append(it)
    return {"items": out}


def _claim_orphans() -> List[dict]:
    """Claim every saved item whose owner is gone (:func:`_owner_alive`: no
    such pid, or a pid now held by another process, told apart by its start
    time or this process's boot id — never the pid alone) → the claimed
    records, oldest-starting first. One read-modify-write under the queue's
    file lock: the claimed items are rewritten with this process as their
    owner before the lock is let go, so a second server looking next sees a
    live owner and leaves them be; items a live server owns are never
    touched. They wait in :data:`_CLAIMED` (saved as this process's) until
    :func:`_adopt` turns them into launches. Never raises."""
    if not PERSIST:
        return []
    try:
        from backend.web.core import title_store

        with _SAVE_LOCK:
            path = queue_path()
            with _file_lock(path):
                on_disk = title_store.load(lambda: path, _clean).get("items") or []
                with _LOCK:
                    handled = set(_HANDLED)
                gone = [
                    i
                    for i, rec in enumerate(on_disk)
                    if not _is_mine(rec)
                    and _rec_key(rec) not in handled
                    and not _owner_alive(rec.get("owner"))
                ]
                if not gone:
                    return []
                owner = _owner()
                claimed = []
                out = list(on_disk)
                for i in gone:
                    rec = {k: v for k, v in on_disk[i].items() if k != "owner"}
                    claimed.append(rec)
                    out[i] = dict(rec, owner=owner)
                with _LOCK:
                    for i in gone:
                        _HANDLED.add(_rec_key(on_disk[i]))
                    _CLAIMED.extend(claimed)
                    # A save that took its picture before this claim would
                    # write the file without the claimed items: skipped
                    # (the adoption's own save follows).
                    gen = next(_SAVE_GEN)
                title_store.persist(
                    lambda: path, {"v": 1, "items": out}, "the launch queue"
                )
                _SAVE_STATE["written"] = gen
    except Exception:  # noqa: BLE001 — nothing claimed: the next pass tries again
        return []
    claimed.sort(key=lambda r: not r.get("inflight"))  # stable: old order kept
    return claimed


def _orphan_failed(rec: dict, sentence: str) -> None:
    """A claimed orphan this process cannot carry out: its outcome, a log
    line and :data:`on_orphan_failed` (a create's failed row)."""
    _record(rec["title"], False, sentence)
    _log("%s could not start: %s", rec["title"], sentence)
    cb = on_orphan_failed
    if cb is not None:
        try:
            cb(dict(rec), sentence)
        except Exception:  # noqa: BLE001
            pass


def _adopt(claimed: List[dict], *, boot: bool) -> int:
    """Turn claimed orphans into queued launches through their kinds'
    factories (:func:`register_kind`) → how many joined the queue. Each
    leaves :data:`_CLAIMED` as it joins the queue (one step under
    ``_LOCK``, so every save has it in one place or the other) or ends:
    already queued here (the newer launch stands), dropped by its factory
    (which made that visible), or failed (:func:`_orphan_failed`: no
    factory for its kind in this process, or the factory raised)."""
    back = 0
    for rec in claimed:
        title = rec["title"]

        def _unclaim() -> None:
            with _LOCK:
                for i, x in enumerate(_CLAIMED):
                    if x is rec:
                        _CLAIMED.pop(i)
                        break

        with _LOCK:
            have = any(it["title"] == title for it in _QUEUE + _INFLIGHT)
        if have:
            _unclaim()
            continue  # queued again here meanwhile: the newer launch stands
        factory = _FACTORIES.get(rec["kind"])
        err = ""
        launch = None
        if factory is None:
            err = (
                "it waited for memory on a server that stopped, and this "
                "server cannot start a %s launch" % rec["kind"]
            )
        else:
            try:
                launch = factory(dict(rec))
            except Exception as exc:  # noqa: BLE001 — one bad record never stops it
                err = (
                    "it waited for memory on a server that stopped, and could "
                    "not be taken over: %s" % (str(exc) or exc.__class__.__name__)
                )
        if launch is None:
            _unclaim()
            if err:
                _orphan_failed(rec, err)
            else:
                _log(
                    "%s: dropped from the launch queue %s (%s)",
                    title,
                    "at boot" if boot else "after its server stopped",
                    rec["kind"],
                )
            continue
        before = str(rec.get("reason") or "")
        head = (
            "back after a server restart"
            if boot
            else "taken over by this server after the one it waited on stopped"
        )
        reason = head + (
            "; it was starting when the server stopped"
            if rec.get("inflight")
            else ("; before it: %s" % before if before else "")
        )
        with _LOCK:
            _unclaim()
            _put(
                title,
                launch,
                kind=rec["kind"],
                source=str(rec.get("source") or ""),
                reason=reason,
                why="restart",
                parent=str(rec.get("parent") or ""),
                creates=bool(rec.get("creates")),
                args=rec["args"],
                since=float(rec.get("since") or time.time()),
                force=True,
                intent=str(rec.get("intent") or ""),
            )
        if not boot:
            _log("%s: taken over from a server that stopped", title)
        back += 1
    return back


def adopt_orphans() -> int:
    """A running server's pass (every :data:`ORPHAN_POLL_SECONDS`): adopt
    the saved items whose server stopped and did not come back as the same
    process (:func:`_claim_orphans`), so a start queued on a server that is
    gone still starts, or fails with a reason, here — not only after that
    server's next boot. → how many joined the queue. Never raises."""
    claimed = _claim_orphans()
    if not claimed:
        return 0
    back = _adopt(claimed, boot=False)
    _save()
    if back:
        _ensure_drainer()
        _changed()
    return back


def _watch_loop() -> None:
    while True:
        time.sleep(ORPHAN_POLL_SECONDS)
        try:
            adopt_orphans()
        except Exception:  # noqa: BLE001 — the watch outlives one bad pass
            pass


def _ensure_watcher() -> None:
    if not AUTO_DRAIN or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    with _LOCK:
        th = _WATCHER.get("thread")
        if th is not None and th.is_alive():  # type: ignore[union-attr]
            return
        th = threading.Thread(
            target=_watch_loop, name="launch-gate-orphans", daemon=True
        )
        _WATCHER["thread"] = th
    th.start()


def restore() -> int:
    """Boot: adopt every saved item whose owner is gone (an earlier boot of
    this server, a stopped second server, or untagged from an older
    version) and put it back in the queue through its kind's factory (a
    factory answering None drops it; an unknown kind, or a factory that
    raises, fails it with a reason: :func:`_adopt`). Items a running
    server owns stay where they are, its own. Ones that were starting when
    their server stopped come first, then the rest in their old order. All
    come back with ``why: "restart"`` until the drainer judges them again;
    they are automatic starts, so they wait for the gate like any other.
    The queue cap does not apply: a restore never drops what was saved.
    Turns saving on, and the watch that adopts what a server stopping
    later leaves behind (:func:`adopt_orphans`). → how many came back.
    Never raises."""
    global PERSIST
    PERSIST = True
    back = _adopt(_claim_orphans(), boot=True)
    _save()
    if back:
        _ensure_drainer()
        _changed()
    _ensure_watcher()
    return back


def rename(old: str, new: str) -> None:
    """A session was renamed ``old`` → ``new`` (core.rename_stores): its
    queued launch keeps its place under the new title, a worker waiting to be
    created keeps ``new`` as its parent, and the in-memory outcome and warming
    entries move. A renamed item's launch is rebuilt through its kind's
    factory (:func:`register_kind`), since a launch closes over the title it
    was queued with and would look up a session that no longer has that name;
    one with no factory, or whose factory declines, keeps the launch it had.
    A launch already starting keeps its launch (it is running) but is saved
    under the new name. A create's own title is left alone: no session has
    it yet to rename. Then the saved queue is rewritten."""
    if not old or not new or old == new:
        return
    rebuild: List[dict] = []
    changed = False
    with _LOCK:
        for it in _INFLIGHT + _QUEUE:
            if it.get("parent") == old:
                it["parent"] = new
                changed = True
            payload = (it.get("args") or {}).get("payload")
            if isinstance(payload, dict) and payload.get("parent") == old:
                # In place: a queued create's launch reads this same dict.
                payload["parent"] = new
                changed = True
            if it["title"] == old and not it.get("creates"):
                it["title"] = new
                if it.get("inflight"):
                    it["tmux"] = _tmux_name(new)
                else:
                    rebuild.append(it)
                changed = True
        if old in _DONE:
            rec = _DONE.pop(old)
            _DONE[new] = dict(rec, title=new)
        old_n, new_n = _tmux_name(old), _tmux_name(new)
        if old_n in _ADMITTED:
            _ADMITTED[new_n] = _ADMITTED.pop(old_n)
        if old_n in _UNDO:
            _UNDO[new_n] = _UNDO.pop(old_n)
    for it in rebuild:
        factory = _FACTORIES.get(it["kind"])
        try:
            launch = factory(_saved(it)) if factory else None
        except Exception:  # noqa: BLE001 — keep the old launch, and its place
            launch = None
        if launch is not None:
            with _LOCK:
                it["launch"] = launch
    if changed:
        _save()
        _changed()


def status() -> dict:
    """For the UI (``GET /api/system/memory`` → ``gate``): ``{"holding",
    "queued": [...], "reason", "why", "starting", "live", "cap", "warming",
    "projected_available", "projected_level", "room", "session_mb",
    "turns", "cpu"}`` (``turns``: core.turn_pause.status, ladder step 4;
    ``cpu``: core.cpu_level.status, the ladder's CPU level).
    ``holding`` is true while anything waits; ``reason`` / ``why`` are the
    head's; ``starting`` the titles admitted and still launching. Never
    raises."""
    a = assess()
    q = items()
    with _LOCK:
        starting = [it["title"] for it in _INFLIGHT]
    b = a.get("budget") or {}
    return {
        "room": b.get("room"),
        "session_mb": b.get("session_mb"),
        "holding": bool(q),
        "queued": q,
        "reason": q[0]["reason"] if q else "",
        "why": q[0]["why"] if q else "",
        "starting": starting,
        "live": a["live"],
        "cap": a["cap"],
        "warming": a["warming"],
        "projected_available": a["projected_available"],
        "projected_level": a["projected_level"],
        # Starts the queue refused in the last hour (core.spawn_intent):
        # nothing an automatic start was for is dropped without a trace.
        "refused": refused(time.time() - 3600.0),
        # Ladder step 4 (core.turn_pause): whether new turns are paused for
        # memory or CPU, since when, and which sessions wait.
        "turns": _turns_status(),
        # The ladder's CPU level (core.cpu_level), next to memory's.
        "cpu": _cpu_status(),
    }


def _turns_status() -> dict:
    try:
        from backend.web.core import turn_pause as _turn_pause

        return _turn_pause.status()
    except Exception:  # noqa: BLE001 — a status read never raises
        return {"paused": False, "since": None, "waiting": []}


def _cpu_status() -> dict:
    try:
        from backend.web.core import cpu_level as _cpu_level

        return _cpu_level.status()
    except Exception:  # noqa: BLE001 — a status read never raises
        return {"level": "unknown", "since": None, "busy_for": 0.0, "sessions": []}


def _reset_for_tests() -> None:
    global PERSIST
    PERSIST = False
    _SETTINGS_CACHE.update({"at": -1e18, "val": {}})
    with _LOCK:
        _QUEUE.clear()
        _INFLIGHT.clear()
        _DONE.clear()
        _ADMITTED.clear()
        _UNDO.clear()
        _CLOSED.clear()
        _HANDLED.clear()
        _CLAIMED.clear()
        _REFUSED.clear()
        _LAST_AUTO["at"] = 0.0
    # A new boot: what this process saved before now reads as an earlier
    # server's (the same pid after an execv restart).
    _BOOT.update(id=os.urandom(6).hex(), owner=None)
    _SAVE_STATE["written"] = 0
    _PROBE_CACHE.update({"at": -1e18, "val": None})
    set_sizes_source(lambda: ({}, {}))
    set_agent_sizes_source(lambda: ({}, {}))
