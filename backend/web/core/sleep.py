"""Sleeping agents: give an idle agent's memory back, wake it on demand.

An open agent window holds its CLI and one copy of every MCP server the user
configured (measured 2026-10-14: ~250 MB of Claude plus ~500 MB of MCP
servers, per window) for as long as the window exists — idle for hours
included. Nothing used to offload it. Sleeping does:

* **Sleep** — kill the session's *agent* tmux session (the CLI, its MCP
  servers, everything in that pane; the shell pane is left alone), then
  reap whatever of that process tree outlived the hangup. The session row,
  worktree, branch and conversation all stay. A sleep record
  (``<config dir>/sleeping.json``, ``title -> {since, reason, freed_mb}``)
  says the agent is ASLEEP, not dead, which every reader of a dead agent
  checks:

  - :func:`backend.web.core.agent_sessions._ensure_agent_session` relaunches
    it RESUMING the conversation (the per-window id from thread markers),
    whatever exit code the hangup left — and clears the record;
  - the revive sweep skips it (``sleeping``), so a reboot doesn't wake
    every sleeper, and :func:`backend.web.core.revive.died_mid_turn` never
    reads it as a crash (no "continue" prompt — it was not mid-turn);
  - the state emitter swallows its ``offline`` (no "agent offline" bell,
    toast or push), and the rail paints it Sleeping, outside the Offline
    count and "Restart all".

  Killing the whole tmux session rather than the pane's process is what
  makes the wake path the ordinary one: a dead agent session is exactly what
  ``_ensure_agent_session`` already knows how to bring back.

* **When** — :func:`tick`, every :data:`TICK_SECONDS`, puts to sleep (at most
  :data:`MAX_PER_PASS` per pass, longest-idle first) every session for which
  :func:`veto` finds nothing: an agent that can resume, in a workspace it
  owns, whose turn ENDED and has stayed ended for ``general.sleep_idle_
  minutes`` (default :data:`DEFAULT_IDLE_MINUTES`; 0 = off), with no
  background job, nothing queued, no message waiting, no team run or
  fast-track chain or working children depending on it, nobody's terminal
  attached and nobody typing. While memory reads low (``memory_pressure``
  low/critical) the wait drops to ``general.memory_sleep_minutes`` (default
  :data:`PRESSURE_IDLE_MINUTES`; 0 = never for memory) — even with everyday
  sleeping off — and the pass that sleeps any for memory emits ONE
  ``system.sessions_slept`` event (the notify addon's calm notice: what was
  put to sleep and why). An agent mid-turn is never a candidate (the
  ``turn not ended`` / ``not idle`` vetoes hold at every level).

* **Wake** — :func:`ensure_awake`, the one helper every path that types into
  a session goes through when the session is asleep (a terminal attaching,
  ``/send``, the queue's Send now, the mailbox lane and ``delivery: "now"``,
  MindFlock's own composed messages, ``POST /api/instances/{title}/wake``).
  It relaunches through ``_ensure_agent_session`` and opens the prompt
  queue's post-boot grace, so whatever triggered it is typed only once the
  CLI has drawn its prompt (a prompt is put on the queue rather than typed
  into a booting CLI). The prompt queue's own drain wakes a sleeper simply
  by relaunching it (its ``offline`` path). The story a person is told, in
  every place (the row menu, the pane, the phone, the docs): *Wakes on your
  next message*. So the web pane and the phone do NOT open a sleeper's agent
  terminal when it is opened to read (that attach would be a wake and spend
  the memory it gave back); they show the Asleep line, a box for that
  message and Wake it now, and attach once it is awake.

* **After a shutdown** — the computer was turned off (or WSL restarted)
  while agents ran: at the next server start
  :func:`backend.web.core.revive.hold_on_boot` puts every session whose
  agent was running, and whose stop shows no sign of a crash, to sleep with
  :data:`REASON_SHUTDOWN` (a crash is held offline instead —
  :mod:`backend.web.core.held`). Such a "boot-sleeper" differs from the
  others in two ways:

  - only a PERSON wakes it (``ensure_awake(person=True)``: a terminal
    attaching, ``/send``, Send now, the Wake chip). Automatic wakes — its
    prompt queue's drain, the mailbox lane, a flight step, a launch saved
    from before the shutdown — leave it asleep and keep their items parked
    (:data:`BOOT_WAITS`), so a boot never starts agents by the back door
    (that is ``general.revive_on_start``'s job, off by default). Once a
    person woke it, it is an ordinary session again;
  - it may have been cut off MID-TURN (``mid_turn`` in its record: its CLI's
    hooks last said ``working``). Its wake then puts revive's "continue
    where you left off" at the front of its prompt queue
    (:func:`backend.web.core.revive.queue_continue`), so the interrupted
    task is not silently dropped. An idle one gets nothing.

  A terminal attaching is gated like an automatic start
  (``ensure_awake(auto=True, person=True)`` — core.launch_gate): opening a
  grid of nine sleepers starts them one at a time as memory allows, not all
  at once; a wait closes the socket with 4410 and the pane says "Waiting for
  memory" with Start anyway.

Keyed by session title throughout (``foo`` and ``foo-copy`` share a folder
and a branch, never a sleep record); remote rows (``device::title``) are
never here — only this server's ENGINE sessions are swept.

**Two servers, one config dir** (the service and a dev server on one
``~/.mindflock`` and one tmux server): the records are a
:class:`title_store.SharedMap` (each server sees the other's sleeps at once,
and a save merges rather than overwrites); a title is never both asleep and
held offline — the hold wins (:func:`reconcile`); and the sweep runs in one
of them only (:func:`hold_lease`).
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

from backend import compat
from backend import config, log, memory_pressure, providers, session
from backend.fsutil import atomic_write_json, read_json
from backend.session import tmux
from backend.web.core import title_store

#: ``general.sleep_idle_minutes`` when unset.
DEFAULT_IDLE_MINUTES = 45
#: ``general.memory_sleep_minutes`` when unset: the wait while memory reads
#: low/critical (never longer than the everyday wait when that is on).
PRESSURE_IDLE_MINUTES = 5
#: How often the sweep looks.
TICK_SECONDS = 60.0
#: A session a PERSON woke is not slept for memory again this soon, wherever
#: they look meanwhile: with the pressure wait (five minutes) alone, it was
#: asleep again before they came back to it. At critical memory the pressure
#: wait still holds.
PERSON_WAKE_KEEP_S = 30 * 60.0
#: At most this many sessions put to sleep per pass (each kill + reap takes a
#: few seconds, and the next pass is a minute away).
MAX_PER_PASS = 3
#: After the hangup, how long the pane's process tree gets to exit on its
#: own before survivors are sent SIGTERM, then SIGKILL as long again later.
REAP_WAIT_SECONDS = 3.0
#: A sleep record whose agent tmux is alive again this long after it was
#: written is healed away by the sweep (something relaunched the agent
#: without going through the wake path).
HEAL_AFTER_S = 60.0

# Why a session went to sleep (the record's ``reason``).
REASON_IDLE = "idle"
REASON_MEMORY = "memory"
REASON_MANUAL = "manual"
#: Found down at server start with no sign of a crash: the computer was
#: turned off or restarted while its agent ran (core.revive.hold_on_boot).
REASON_SHUTDOWN = "shutdown"

#: What an automatic wake of a boot-sleeper (:data:`REASON_SHUTDOWN`)
#: answers: it waits for a person, and whatever asked stays queued.
BOOT_WAITS = (
    "asleep since the computer was turned off — it waits for someone to open it"
)
#: :func:`ensure_awake`'s answer when the session wakes on another device
#: instead (:func:`wake_elsewhere`); ``%s`` is that device.
WAKING_THERE = "waking on %s, where there is memory — what was sent to it goes with it"
#: The wakes asked because something sent to the session already WAITS for
#: it (a message in its inbox, a prompt in its queue): only these may wake
#: it on another device instead, because what waits travels with the move
#: (core.placement_handoff.carried_input). A path that sends its text only
#: after the wake (a flight step, a PR note, ``_deliver_to_sleeper``) never
#: does: its text would arrive after the move took what was waiting.
THERE_WHYS = frozenset({"a message arrived", "a queued prompt"})

# Vetoes (stable strings: the route's 409 and the tests name them).
V_ASLEEP = "already asleep"
V_STATUS = "not running"  # not started, paused, provisioning
V_PEER = "peer-shared"
V_IN_PLACE = "in place"
V_NO_RESUME = "its CLI can't resume"
V_WORKSPACE = "workspace missing"
V_NOT_IDLE = "not idle"
V_BACKGROUND = "background jobs running"
V_QUEUE = "prompts queued"
V_MAIL = "messages waiting"
V_SETUP = "setup running"
V_TEAM = "in a team run"
V_AUTOPILOT = "shipping by itself"
V_WORKERS = "its workers are running"
V_RECENT = "idle too briefly"
V_TYPED = "typed in recently"
V_WOKE = "woken recently"
V_NO_AGENT = "agent not running"
V_VIEWED = "open in a terminal"
V_TURN = "turn not ended"
V_DIALOG = "dialog on screen"
V_THREAD = "its conversation id is unknown and its folder is shared"

#: Vetoes an explicit sleep (route / CLI) skips: they are about WHEN the
#: sweep may decide on its own, not about whether sleeping is safe.
_TIME_VETOES = frozenset({V_RECENT, V_TYPED, V_WOKE})

#: A child in one of these makes its parent an active orchestrator
#: ("starting": listed before its agent was read, server.UNREAD_ACTIVITY).
_BUSY_ACTIVITIES = ("working", "clarify", "limit", "starting")

_LOCK = threading.Lock()
#: Epoch of each title's last wake (the "woken recently" veto). In memory:
#: a restart has no recent wakes worth honouring.
_WOKE_AT: Dict[str, float] = {}
#: title → when a person woke it (:data:`PERSON_WAKE_KEEP_S`).
_PERSON_WOKE_AT: Dict[str, float] = {}
#: Why the pending wake of a title happened, for the log line (set by
#: :func:`ensure_awake` just before it relaunches).
_WAKE_WHY: Dict[str, str] = {}


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        logger.Printf(fmt, *args)


# --------------------------------------------------------------------------- #
# the sleep records
# --------------------------------------------------------------------------- #
def _path() -> str:
    env = os.environ.get("MINDFLOCK_SLEEP_FILE", "")
    if env:
        return env
    return os.path.join(config.GetConfigDir(), "sleeping.json")


def _clean(d: dict) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for k, v in (d or {}).items():
        if not isinstance(v, dict):
            continue
        try:
            since = float(v.get("since") or 0.0)
        except (TypeError, ValueError):
            continue
        rec = {
            "since": since,
            "reason": str(v.get("reason") or REASON_IDLE),
            "freed_mb": max(0, int(v.get("freed_mb") or 0)),
        }
        if v.get("mid_turn"):
            rec["mid_turn"] = True
        out[str(k)] = rec
    return out


#: The records, shared with every other server on this config dir
#: (:class:`title_store.SharedMap`: re-read when the file changes, saved
#: read-merge-write under ``sleeping.json.lock``). Before, each server loaded
#: the file once and rewrote it whole: a sleep one server recorded was an
#: unexplained Offline (and an "agent offline" alarm) on the other, and each
#: save dropped the other's records.
_STORE = title_store.SharedMap(_path, _clean, "sleeping sessions")


def _load() -> Dict[str, dict]:
    """The live records (under :data:`_LOCK`). Unreconciled: a record of a
    held title is still here until :func:`reconcile` drops it."""
    return _STORE.data()


def _persist() -> None:
    """Save what was changed in :func:`_load`'s dict (merged onto the file's
    current content; ``core.rename_stores`` mutates it directly)."""
    _STORE.persist()


def _raw(title: str) -> Optional[dict]:
    """``title``'s record as stored (held or not), or None."""
    with _LOCK:
        rec = _load().get(str(title or ""))
        return dict(rec) if rec else None


def _held_titles(titles: Iterable[str]) -> List[str]:
    """Which of ``titles`` are held offline (``core.held``). Never raises."""
    try:
        from backend.web.core import held as _held

        holds = _held.held()
    except Exception:  # noqa: BLE001
        return []
    return [t for t in titles if t in holds]


def reconcile(titles: Optional[Iterable[str]] = None) -> List[str]:
    """Enforce "never both asleep and held": drop the sleep record of every
    held title (of ``titles``, or all) → the titles dropped.

    A hold outranks a sleep: the agent is down and stays down until a
    person's Start, and a row that read "Sleeping, opening it wakes it" over
    a wake that is refused (held) misled. The pair is what two servers on one
    config dir left on disk when each rewrote the other's file from a stale
    copy. Takes the holds first and :data:`_LOCK` after (never inside
    ``core.held``'s lock). Never raises."""
    try:
        with _LOCK:
            have = (
                list(_load())
                if titles is None
                else [str(t) for t in titles if str(t) in _load()]
            )
        if not have:
            return []
        losers = _held_titles(have)
        if not losers:
            return []
        with _LOCK, _STORE.transaction() as recs:
            gone = [t for t in losers if recs.pop(t, None) is not None]
        for t in gone:
            _info(
                "sleep %s: record dropped — it is held offline (a hold outranks a sleep)",
                t,
            )
        return gone
    except Exception:  # noqa: BLE001
        return []


def info(title: str) -> Optional[dict]:
    """``{"since", "reason", "freed_mb"}`` while ``title`` is asleep, else
    None. A held title is never asleep (its record is dropped here: a hold
    outranks a sleep). Never raises — a row must never fail to build over
    this."""
    try:
        rec = _raw(title)
        if rec is not None and reconcile([str(title or "")]):
            return None
        return rec
    except Exception:  # noqa: BLE001
        return None


def overlay(rows: List[dict]) -> None:
    """Clear ``sleeping`` on each of this device's rows whose agent has
    woken, in place: the listing serves the tick's snapshot, and a wake
    (a terminal opened, a prompt sent, the Wake chip) must show on the next
    read, not up to a tick later. Falling asleep needs no overlay
    (:func:`put_to_sleep` republishes the row itself). One dict read; never
    raises."""
    try:
        with _LOCK:
            asleep = set(_load())
    except Exception:  # noqa: BLE001
        return
    for r in rows:
        if (
            isinstance(r, dict)
            and r.get("sleeping")
            and not r.get("device")
            and str(r.get("title") or "") not in asleep
        ):
            r["sleeping"] = None


def is_sleeping(title: str) -> bool:
    """Whether ``title``'s agent is asleep (not dead). A dict read (plus a
    stat: another server's sleep is seen at once)."""
    return info(title) is not None


def mark(title: str, reason: str, freed_mb: int = 0, *, mid_turn: bool = False) -> None:
    """Record ``title`` as asleep (before its agent is stopped, so no reader
    ever sees the dead agent without the record). ``mid_turn``: its agent was
    cut off in the middle of a turn (a boot-sleeper only), so its wake queues
    the continue prompt."""
    rec = {
        "since": time.time(),
        "reason": reason,
        "freed_mb": max(0, int(freed_mb or 0)),
    }
    if mid_turn:
        rec["mid_turn"] = True
    with _LOCK, _STORE.transaction() as recs:
        recs[str(title)] = rec
    forget_offer()


def boot_asleep(title: str) -> bool:
    """Whether ``title`` is asleep since a shutdown (:data:`REASON_SHUTDOWN`):
    only a person wakes it. Never raises."""
    rec = info(title)
    return bool(rec) and rec.get("reason") == REASON_SHUTDOWN


def drop_boot_sleeps() -> int:
    """Forget every :data:`REASON_SHUTDOWN` record (``general.revive_on_start``
    turned on: the boot sweep revives those agents instead) → how many.
    Never raises."""
    try:
        with _LOCK:
            if not any(r.get("reason") == REASON_SHUTDOWN for r in _load().values()):
                return 0
            with _STORE.transaction() as recs:
                gone = [
                    t for t, r in recs.items() if r.get("reason") == REASON_SHUTDOWN
                ]
                for t in gone:
                    recs.pop(t, None)
        return len(gone)
    except Exception:  # noqa: BLE001
        return 0


def woke(title: str) -> None:
    """``title``'s agent was just relaunched: forget the record and log the
    wake (with what woke it), stamp the "woken recently" clock, and open the
    prompt queue's post-boot grace so the queue drain and the mailbox lane
    type nothing into the CLI before it has drawn its prompt. Called by
    ``_ensure_agent_session`` on every launch of a sleeping session, whoever
    asked for it. Never raises."""
    try:
        rec = None
        with _LOCK:
            if str(title) in _load():
                with _STORE.transaction() as recs:
                    rec = recs.pop(str(title), None)
        why = _WAKE_WHY.pop(title, "") or "relaunched"
        if rec is None:
            return
        now = time.time()
        _WOKE_AT[title] = now
        forget_offer()
        if rec.get("mid_turn"):
            _continue_after_wake(title)
        _info(
            "wake %s: %s (asleep %s)",
            title,
            why,
            _span(now - float(rec.get("since") or now)),
        )
        _announce(title, False, str(rec.get("reason") or ""))
        try:
            q = _server()._QUEUE_STATE.setdefault(
                title,
                {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None},
            )
            q["rebooted_at"] = now
            q["armed"] = True
            q["idle_since"] = None
            # Its first queued prompt goes once its box is drawn, not at the
            # drain's next 5 s pass (core.queue_driver.watch_wake).
            from backend.web.core import queue_driver as _queue_driver

            _queue_driver.watch_wake(title)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001 — a wake must never fail over bookkeeping
        pass


def _announce(title: str, sleeping: bool, reason: str) -> None:
    """``session.sleep_changed``: open pages re-read the row now instead of
    at their next poll (its activity did not change). Never raises."""
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "session.sleep_changed",
            session=title,
            old="awake" if sleeping else "asleep",
            new="asleep" if sleeping else "awake",
            data={"sleeping": bool(sleeping), "reason": reason},
        )
    except Exception:  # noqa: BLE001 — an event never costs a sleep or a wake
        pass


def _continue_after_wake(title: str) -> None:
    """A boot-sleeper cut off mid-turn just woke: put revive's "continue where
    you left off" at the front of its queue (sent once the CLI has drawn its
    prompt and settled idle; visible and removable before it goes). Never
    raises."""
    try:
        from backend.web.core import revive as _revive

        if _revive.queue_continue(_server(), title):
            _info("wake %s: it was cut off mid-turn — a continue is queued", title)
    except Exception:  # noqa: BLE001
        pass


def drop(title: str) -> None:
    """Forget a removed session (missing is fine): titles are reused, and a
    namesake must not come back asleep."""
    _WOKE_AT.pop(title, None)
    _PERSON_WOKE_AT.pop(title, None)
    _WAKE_WHY.pop(title, None)
    try:
        with _LOCK:
            if str(title) in _load():
                with _STORE.transaction() as recs:
                    recs.pop(str(title), None)
    except Exception:  # noqa: BLE001
        pass


def prune(live_titles: Iterable[str]) -> None:
    """Drop the records of sessions no longer in the engine — nor in the
    shared ``state.json``: a session another server on this config dir just
    renamed reaches this server's engine only on its next state sync."""
    live = set(live_titles or ())
    try:
        with _LOCK:
            gone = [t for t in _load() if t not in live]
            if gone:
                on_disk = title_store.state_titles(_STORE.path())
                gone = [t for t in gone if t not in on_disk]
            if gone:
                with _STORE.transaction() as recs:
                    for t in gone:
                        recs.pop(t, None)
    except Exception:  # noqa: BLE001
        pass
    for d in (_WOKE_AT, _PERSON_WOKE_AT, _WAKE_WHY):
        for t in [t for t in d if t not in live]:
            d.pop(t, None)


def _span(secs: float) -> str:
    secs = max(0.0, float(secs))
    if secs < 90:
        return "%ds" % int(secs)
    if secs < 5400:
        return "%dm" % int(round(secs / 60))
    return "%.1fh" % (secs / 3600)


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def idle_minutes() -> int:
    """``general.sleep_idle_minutes`` (unset = :data:`DEFAULT_IDLE_MINUTES`,
    0 = sleeping off). Never raises. A LOCAL import, read per call: the
    store caches by mtime, and a module-level name would NameError into the
    fallback forever."""
    try:
        from backend.config import settings as _settings

        val = _settings.load_settings().general.sleep_idle_minutes
    except Exception:  # noqa: BLE001 — an unreadable store keeps the default
        return DEFAULT_IDLE_MINUTES
    if val is None:
        return DEFAULT_IDLE_MINUTES
    return max(0, int(val))


def memory_sleep_minutes() -> int:
    """``general.memory_sleep_minutes`` (unset = :data:`PRESSURE_IDLE_MINUTES`,
    0 = never sleep an agent for memory). Never raises; a LOCAL import, like
    :func:`idle_minutes`."""
    try:
        from backend.config import settings as _settings

        val = _settings.load_settings().general.memory_sleep_minutes
    except Exception:  # noqa: BLE001 — an unreadable store keeps the default
        return PRESSURE_IDLE_MINUTES
    if val is None:
        return PRESSURE_IDLE_MINUTES
    return max(0, int(val))


def threshold_seconds(level: Optional[str] = None) -> Optional[float]:
    """How long an agent must have sat idle before the sweep may sleep it,
    or None when nothing may be slept. While memory reads low/critical the
    wait is :func:`memory_sleep_minutes` (capped by the everyday wait when that
    is on), so a machine running out sheds idle agents even with everyday
    sleeping off; ``memory_sleep_minutes`` 0 leaves pressure to the everyday
    wait alone."""
    mins = idle_minutes()
    if level is None:
        level = memory_pressure.level()
    if level in ("low", "critical"):
        pressure = memory_sleep_minutes()
        if pressure > 0:
            mins = min(mins, pressure) if mins > 0 else pressure
    if mins <= 0:
        return None
    return mins * 60.0


# --------------------------------------------------------------------------- #
# eligibility
# --------------------------------------------------------------------------- #
def _ppid(pid: int) -> Optional[int]:
    """``pid``'s parent pid (``/proc``, else ``ps``), or None."""
    st = _proc_stat(pid)
    if st is not None:
        return st[0]
    try:
        from backend.web.core import proc as _proc

        out = _proc.run_capped(
            ["ps", "-o", "ppid=", "-p", str(pid)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return int((out.stdout or b"").strip()) if out.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


#: What tmux says when the session (or its whole server) does not exist:
#: nobody is attached, for certain.
_TMUX_GONE = (
    "can't find session",
    "no server running",
    "no such file or directory",
)


def _outside_clients(name: str) -> int:
    """How many tmux clients are attached to session ``name`` from OUTSIDE
    this server — ``mindflock attach``, a raw ``tmux attach``, SSH, a Windows
    Terminal tab: people the web layer cannot see. This server's own clients
    (its children) are left out: the web terminals are counted by
    ``ownership.terminals`` already, and the engine keeps a PTY attached to
    every session it STARTED in this process (``TmuxSession.restore``), which
    is nobody looking. Unknown reads as 1: when in doubt, someone is.

    A session tmux says does not exist (an agent put to sleep, its session
    gone), or no tmux server at all, is NOT unknown: nobody can be attached,
    so 0. Reading that as 1 held every sleeping finished worker open as
    "open in a terminal" forever (core.auto_close)."""
    try:
        from backend.web.core import proc as _proc

        out = _proc.run_capped(
            ["tmux", "list-clients", "-t", "=" + name, "-F", "#{client_pid}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        if out.returncode != 0:
            err = (out.stderr or b"").decode("utf-8", "replace").lower()
            return 0 if any(p in err for p in _TMUX_GONE) else 1
        pids = [
            int(x)
            for x in (out.stdout or b"").decode("ascii", "replace").split()
            if x.isdigit()
        ]
    except Exception:  # noqa: BLE001
        return 1
    me = os.getpid()
    # (a session-host client runs inside this process: its pid is ours)
    return sum(1 for pid in pids if pid != me and _ppid(pid) != me)


def _child_pending(r: dict) -> bool:
    """A child that has not begun yet or has work handed to it: still being
    created or waiting at the launch gate (not started, provisioning), or
    idle with prompts queued. Its parent is waiting on it as much as on a
    working one. (2026-12-11: two orchestrators were put to sleep while
    their reviewers waited 12 minutes to start.)"""
    if r.get("sleeping"):
        return False
    if r.get("started") is False or r.get("status") == "loading":
        return True
    queue = r.get("queue")
    try:
        return bool(isinstance(queue, dict) and int(queue.get("pending") or 0) > 0)
    except (TypeError, ValueError):
        return False


def _busy_parents(rows: Iterable[dict]) -> set:
    """Titles with at least one child whose agent is busy (working, on a
    prompt, or on a limit screen) or about to be (:func:`_child_pending`):
    orchestrators whose workers are at it or on their way."""
    out = set()
    for r in rows or ():
        if not isinstance(r, dict) or r.get("device"):
            continue
        parent = str(r.get("parent") or "")
        if not parent:
            continue
        if (
            r.get("activity") in _BUSY_ACTIVITIES and not r.get("sleeping")
        ) or _child_pending(r):
            out.add(parent)
    return out


def _shares_folder(srv, inst, title: str) -> bool:
    """Whether another session works in ``title``'s folder (a copy window)."""
    try:
        wt = os.path.realpath(inst.GetWorktreePath())
    except Exception:  # noqa: BLE001
        return True
    with srv.ENGINE.lock:
        others = [i for t, i in srv.ENGINE.instances.items() if t != title]
    for other in others:
        try:
            if os.path.realpath(other.GetWorktreePath()) == wt:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _thread_known(inst, title: str) -> bool:
    """Whether the wake can name THIS window's conversation (the id its hooks
    recorded), rather than resuming the folder's newest one. A provisioned
    launcher resumes with the CLI's bulk flag (``--continue``) whatever id is
    recorded, so it never can."""
    try:
        from backend.session import provisioned as _provisioned

        wt = inst.GetWorktreePath()
        if os.path.isfile(_provisioned.launcher_path(wt)):
            return False
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        return bool(provider.resume_thread_id(tmux.to_mindflock_tmux_name(title)))
    except Exception:  # noqa: BLE001
        return False


def _quiet_since(srv, title: str, row: dict) -> Tuple[float, str]:
    """The newest of the clocks that say something happened in ``title``,
    with the veto each one stands for."""
    clocks = [
        (float(row.get("activity_since") or 0.0), V_RECENT),
        (float(srv._HUMAN_INPUT_AT.get(title, 0.0) or 0.0), V_TYPED),
        (float(_WOKE_AT.get(title, 0.0) or 0.0), V_WOKE),
        (float((srv._QUEUE_STATE.get(title) or {}).get("sent_at") or 0.0), V_RECENT),
        (float((srv._MAIL_STATE.get(title) or {}).get("sent_at") or 0.0), V_RECENT),
    ]
    return max(clocks, key=lambda c: c[0])


def veto(
    srv,
    inst,
    title: str,
    row: Optional[dict],
    now: float,
    idle_s: float,
    *,
    rows: Iterable[dict] = (),
    manual: bool = False,
    web_terminals: bool = True,
) -> Optional[str]:
    """Why ``title``'s agent must NOT be put to sleep now (None = sleep it).

    ``row`` is the session's published ``/api/instances`` row (activity,
    background jobs, queue, setup — read, never re-probed); ``rows`` the
    whole listing (for working children); ``idle_s`` the idle threshold.
    Cheap checks first; the probes that shell out (tmux, the screen) last,
    and they re-read live what the row could have gone stale on.
    ``manual`` (the route / CLI) skips the timing vetoes only.
    ``web_terminals=False`` leaves out the app's own terminals on it (only
    :func:`offer` asks so, to find the agents a window could let go of); a
    terminal attached from outside still vetoes, and :func:`put_to_sleep`
    looks at both again before it acts."""
    if is_sleeping(title):
        return V_ASLEEP
    try:
        if not inst.Started() or inst.Status in (session.Paused, session.Loading):
            return V_STATUS
    except Exception:  # noqa: BLE001
        return V_STATUS
    if getattr(inst, "PeerShare", "") or "":
        return V_PEER
    if getattr(inst, "InPlace", False):
        return V_IN_PLACE
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if not provider.launcher_spec().resume_flag:
            return V_NO_RESUME
    except Exception:  # noqa: BLE001
        return V_NO_RESUME
    row = row or {}
    if row.get("workspace_missing"):
        return V_WORKSPACE
    if (row.get("activity") or "") != "idle":
        return V_NOT_IDLE
    if row.get("background"):
        return V_BACKGROUND
    if (row.get("setup") or {}).get("state") == "running":
        return V_SETUP
    try:
        from backend.web.core import prompt_queue as _prompt_queue

        if _prompt_queue.get_state(title)["items"]:
            return V_QUEUE
    except Exception:  # noqa: BLE001
        return V_QUEUE
    try:
        from backend.web.core import mailbox as _mailbox

        if _mailbox.next_pending(title) is not None:
            return V_MAIL
    except Exception:  # noqa: BLE001
        return V_MAIL
    if not manual:
        # An unknown reading age (a row the tick has not probed yet) is not
        # "idle for ages".
        if float(row.get("activity_since") or 0.0) <= 0:
            return V_RECENT
        at, why = _quiet_since(srv, title, row)
        if now - at < idle_s:
            return why
        if now - _PERSON_WOKE_AT.get(title, 0.0) < PERSON_WAKE_KEEP_S:
            if memory_pressure.level() == "low":
                return V_WOKE
    try:
        from backend.web.core import team_runs as _team_runs

        if _team_runs.owner_of_title(title) is not None:
            return V_TEAM
    except Exception:  # noqa: BLE001
        return V_TEAM
    if title in _busy_parents(rows):
        return V_WORKERS
    if _shares_folder(srv, inst, title) and not _thread_known(inst, title):
        # The wake would resume "the folder's newest conversation", which may
        # be a sibling window's: only sleep what comes back as itself.
        return V_THREAD
    try:
        if srv._autopilot_running(title):
            return V_AUTOPILOT
    except Exception:  # noqa: BLE001
        return V_AUTOPILOT
    # --- probes (shell out) ------------------------------------------------ #
    from backend.web.core import ownership as _ownership

    name = tmux.to_mindflock_tmux_name(title)
    if web_terminals and _ownership.terminals(title) > 0:
        return V_VIEWED
    if srv._live_session_name(name) is None:
        return V_NO_AGENT
    if _outside_clients(name) > 0:
        return V_VIEWED
    if not manual and srv._tmux_client_input_recent(title, idle_s):
        return V_TYPED
    try:
        from backend.providers import activity_markers

        if activity_markers.read_activity_marker(name) in ("working", "clarify"):
            return V_TURN
    except Exception:  # noqa: BLE001
        pass
    # Deliberately UNCACHED: the row is up to a tick old, and a turn that
    # started since must not be cut off.
    if srv._agent_activity(inst, title) != "idle":
        return V_NOT_IDLE
    if srv._background_jobs(inst, title):
        return V_BACKGROUND
    if not srv._pane_holds_agent(name, getattr(inst, "Program", "") or ""):
        return V_NO_AGENT  # the user quit it: a bare shell is not a sleeper
    if srv._dialog_on_screen(inst, name):
        return V_DIALOG
    return None


# --------------------------------------------------------------------------- #
# sleeping
# --------------------------------------------------------------------------- #
def _proc_stat(pid: int) -> Optional[Tuple[int, int]]:
    """``(ppid, starttime)`` of ``pid`` from ``/proc`` (psutil on Windows,
    the start time in the same 1/100 s ticks), or None."""
    if compat.IS_WINDOWS:  # pragma: no cover - no /proc there
        try:
            import psutil

            p = psutil.Process(pid)
            return p.ppid(), int(p.create_time() * 100)
        except Exception:  # noqa: BLE001 — gone, or not ours to read
            return None
    try:
        with open("/proc/%d/stat" % pid, "rb") as fh:
            raw = fh.read().decode("ascii", "replace")
        rest = raw.rsplit(")", 1)[1].split()
        return int(rest[1]), int(rest[19])
    except (OSError, IndexError, ValueError):
        return None


def _pane_tree(name: str) -> List[Tuple[int, int]]:
    """``[(pid, starttime)]`` of every process in tmux session ``name``'s
    panes and all their descendants. ``[]`` when unreadable (non-Linux)."""
    try:
        from backend.web.core import proc as _proc

        out = _proc.run_capped(
            ["tmux", "list-panes", "-s", "-t", "=" + name, "-F", "#{pane_pid}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        if out.returncode != 0:
            return []
        roots = {
            int(x)
            for x in (out.stdout or b"").decode("ascii", "replace").split()
            if x.isdigit()
        }
    except Exception:  # noqa: BLE001
        return []
    if not roots:
        return []
    children: Dict[int, List[int]] = {}
    starts: Dict[int, int] = {}
    try:
        if compat.IS_WINDOWS:  # pragma: no cover - no /proc there
            import psutil

            pids = psutil.pids()
        else:
            pids = [int(p) for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return []
    for pid in pids:
        st = _proc_stat(pid)
        if st is None:
            continue
        children.setdefault(st[0], []).append(pid)
        starts[pid] = st[1]
    out_list: List[Tuple[int, int]] = []
    todo = [p for p in roots if p in starts]
    seen = set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        out_list.append((pid, starts[pid]))
        todo.extend(children.get(pid, ()))
    return out_list


def _tree_mb(tree: List[Tuple[int, int]]) -> int:
    """The memory ``tree`` holds, in MB: proportional set size (shared pages
    split between their users) where the kernel reports it, else RSS."""
    total = 0
    page = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    for pid, _start in tree:
        kb = 0
        if compat.IS_WINDOWS:  # pragma: no cover - no /proc there: RSS
            try:
                import psutil

                kb = psutil.Process(pid).memory_info().rss // 1024
            except Exception:  # noqa: BLE001
                kb = 0
            total += kb
            continue
        try:
            with open("/proc/%d/smaps_rollup" % pid, encoding="ascii") as fh:
                for line in fh:
                    if line.startswith("Pss:"):
                        kb = int(line.split()[1])
                        break
        except (OSError, ValueError, IndexError):
            try:
                with open("/proc/%d/statm" % pid, encoding="ascii") as fh:
                    kb = int(fh.read().split()[1]) * page // 1024
            except (OSError, ValueError, IndexError):
                kb = 0
        total += kb
    return int(total // 1024)


def _alive(pid: int, start: int) -> bool:
    st = _proc_stat(pid)
    return st is not None and st[1] == start


#: Why a straggler of a sleep nobody pressed is left running (Tidy up).
W_SLEPT = "the session went to sleep by itself, so nothing it left is ended without you"


def _reap(
    tree: List[Tuple[int, int]],
    wait: float = REAP_WAIT_SECONDS,
    *,
    pressed: bool = True,
    title: str = "",
    folder: str = "",
) -> int:
    """After the hangup: SIGTERM whatever of ``tree`` still runs ``wait``
    seconds later (an MCP server that ignores a closed stdin), SIGKILL what
    survives that — never a program that serves a port or socket (or may),
    a MindFlock server or what one started (:func:`session_reap.never_ended`). A pid is only
    signalled while its start time still matches (never a recycled pid).
    ``pressed`` False (a sleep nobody asked for: idle, memory): nothing is
    signalled; what still runs is listed in Tidy up with End it
    (:data:`W_SLEPT`). Returns how many needed a signal."""
    deadline = time.monotonic() + wait
    left = list(tree)
    while left and time.monotonic() < deadline:
        left = [(p, s) for p, s in left if _alive(p, s)]
        if left:
            time.sleep(0.25)
    left = [(p, s) for p, s in left if _alive(p, s)]
    if left:
        # Never a program that serves a port or socket (a database, a dev
        # server, tmux), nor a MindFlock server or what one started: left.
        try:
            from backend.web.core import session_reap

            keep = session_reap.never_ended([p for p, _s in left])
        except Exception:  # noqa: BLE001 — unsure: end nothing
            return 0
        left = [(p, s) for p, s in left if p not in keep]
    if not left:
        return 0
    if not pressed:
        try:
            from backend.web.core import session_reap

            rows = []
            for p, _ticks in left:
                # Tidy up's rows carry the start as session_reap reads it
                # (epoch seconds), not /proc's clock ticks: End it checks it.
                st = session_reap._start_now(p)
                if st is not None:
                    rows.append(
                        {
                            "pid": p,
                            "start": st,
                            "why": W_SLEPT,
                            "serves": [],
                            "command": session_reap.command(p),
                        }
                    )
            session_reap.note_left(title, folder, rows)
        except Exception:  # noqa: BLE001 — listing is best-effort; nothing ends
            pass
        return 0
    from backend.web.core import removals

    for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        for pid, start in left:
            if _alive(pid, start):
                removals.end(
                    pid, sig, "left by a session put to sleep (its own pane's tree)"
                )
        end = time.monotonic() + wait
        while time.monotonic() < end and any(_alive(p, s) for p, s in left):
            time.sleep(0.25)
    return len(left)


def put_to_sleep(
    srv, inst, title: str, reason: str, idle_for: float = 0.0
) -> Optional[str]:
    """Stop ``title``'s agent and record it as asleep. None on success, else
    why not. Blocking (tmux) — off the loop. Returns once the agent's tmux
    session is confirmed gone and the row republished; stragglers of its
    process tree are reaped on a thread behind the return."""
    from backend.web.core import ownership as _ownership

    name = tmux.to_mindflock_tmux_name(title)
    if srv._live_session_name(name) is None:
        return V_NO_AGENT
    # Last look before the kill: a terminal that attached since the veto
    # would be cut off under the person who just opened it.
    if _ownership.terminals(title) > 0 or _outside_clients(name) > 0:
        return V_VIEWED
    tree = _pane_tree(name)
    freed = _tree_mb(tree)
    try:
        folder = str(inst.GetWorktreePath() or "")
    except Exception:  # noqa: BLE001
        folder = ""
    # Its agent is running, so a hold left on it is stale (the rule
    # _ensure_agent_session applies on attach) — and would outrank the
    # record written next.
    try:
        from backend.web.core import held as _held

        _held.release(title)
    except Exception:  # noqa: BLE001
        pass
    mark(title, reason, freed)
    srv._kill_agent_session(title)
    if srv._live_session_name(name) is not None:
        drop(title)
        return "the agent did not stop"
    # The hangup may have left an exit code behind; the record, not the code,
    # says what happened (and the wake resumes either way).
    try:
        srv._clear_exit_marker(name)
    except Exception:  # noqa: BLE001
        pass
    # Asleep: the kill is confirmed, so the row says so now. What is left of
    # its process tree (an MCP server that ignores the hangup) is reaped
    # behind the answer: up to 9 s of waiting nobody should sit through.
    try:
        srv._republish_session(title)
    except Exception:  # noqa: BLE001
        pass
    _announce(title, True, reason)

    def _finish() -> None:
        try:
            signalled = (
                _reap(tree, pressed=reason == REASON_MANUAL, title=title, folder=folder)
                if tree
                else 0
            )
        except Exception:  # noqa: BLE001 — reaping is best-effort
            signalled = 0
        _info(
            "sleep %s: %s%s — freed ~%d MB%s",
            title,
            reason,
            (" after %s idle" % _span(idle_for)) if idle_for > 0 else "",
            freed,
            (" (%d stragglers signalled)" % signalled) if signalled else "",
        )

    if not tree or _reap_inline():
        _finish()
    else:
        threading.Thread(target=_finish, name="sleep-reap", daemon=True).start()
    return None


def _reap_inline() -> bool:
    """Whether a sleep's reaping runs before :func:`put_to_sleep` returns:
    under pytest only (``session_teardown.INLINE``, set by tests/conftest)."""
    try:
        from backend.web.core import session_teardown as _teardown

        return bool(_teardown.INLINE)
    except Exception:  # noqa: BLE001
        return False


def sleep_now(inst, title: str, srv=None) -> Optional[str]:
    """An explicit sleep (the route, ``mindflock sleep``): :func:`veto` with
    ``manual`` — every safety rule, none of the timing ones — then
    :func:`put_to_sleep`. None on success, else the veto. Blocking."""
    if srv is None:
        srv = _server()
    from backend.web.core import events as _events

    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    row = next(
        (r for r in rows if r.get("title") == title and not r.get("device")), None
    )
    if row is None:
        row = srv._republish_session(title) or {}
    why = veto(srv, inst, title, row, time.time(), 0.0, rows=rows, manual=True)
    if why is not None:
        return why
    return put_to_sleep(srv, inst, title, REASON_MANUAL)


def ensure_awake(
    inst,
    title: str,
    why: str,
    srv=None,
    *,
    auto: bool = False,
    person: Optional[bool] = None,
) -> Tuple[bool, Optional[str]]:
    """Wake ``title`` if it is asleep → ``(woke, error)``. Every path that
    types into a session calls this first (or relaunches through
    ``_ensure_agent_session``, which ends the sleep the same way). ``why`` is
    what the log line says woke it. Blocking — off the loop.

    ``auto``: nobody asked for this wake (a queued prompt, a mailbox
    delivery), so it goes through the launch gate (core.launch_gate). When
    the gate says wait, the wake joins its queue instead (the row shows
    "Waiting for memory") and the answer is ``(False,
    launch_gate.WAITING_FOR_MEMORY)``. The queue wakes it when memory allows.

    ``person``: a person asked (default: ``not auto``). A boot-sleeper
    (:data:`REASON_SHUTDOWN`) wakes only for a person; anything else gets
    ``(False, BOOT_WAITS)`` and the caller keeps what it wanted to send
    queued. A terminal attaching is both: ``auto=True`` (gated: a grid of
    sleepers must not start all at once) and ``person=True``.

    A PAUSED session is never woken: Pause outranks a sleep (the pause route
    drops the record), so a leftover one is dropped here and the wake is
    refused with ``PAUSED_REFUSED`` — only Resume starts its agent again.

    A HELD session is never woken either: a hold outranks a sleep, so a
    sleep record left on a held title is dropped and the wake is refused
    with ``HELD_REFUSED`` — only Start brings it back. Nor one being moved
    (core.input_hold): ``MOVING_REFUSED``.

    **Wake it there** (T-102): a wake asked because something sent to it
    waits (:data:`THERE_WHYS`), with no person at its terminal, may move it
    instead while memory is tight here (:func:`wake_elsewhere`) →
    ``(False, WAKING_THERE % device)``: it wakes on that device with what
    waited; what waits stays in its inbox or queue for the move to take."""
    if _raw(title) is None:
        return False, None
    if reconcile([title]):
        from backend.web.core.agent_sessions import HELD_REFUSED

        _info("wake %s: refused — the session is held offline", title)
        return False, HELD_REFUSED
    try:
        paused = inst.Status == session.Paused
    except Exception:  # noqa: BLE001
        paused = False
    if paused:
        from backend.web.core.agent_sessions import PAUSED_REFUSED

        drop(title)
        _info("wake %s: refused — the session is paused", title)
        return False, PAUSED_REFUSED
    if person is None:
        person = not auto
    if not person and boot_asleep(title):
        # Nothing but a person wakes a boot-sleeper: a queued prompt, a
        # message or a flight step from before the shutdown starting it
        # would be revive-on-start by the back door.
        return False, BOOT_WAITS
    from backend.web.core import input_hold as _input_hold

    if _input_hold.reason(title):
        # Being moved (perhaps to wake there): it starts once the move is
        # done, there or, if the move fails, here on the next wake.
        from backend.web.core.agent_sessions import MOVING_REFUSED

        return False, MOVING_REFUSED
    if not person and why in THERE_WHYS:
        there = wake_elsewhere(title, why)
        if there:
            return False, WAKING_THERE % (there.get("label") or there["device"])
    if srv is None:
        srv = _server()
    gated = False
    if auto:
        from backend.web.core import launch_gate as _gate

        def _later() -> Optional[str]:
            cur = srv.ENGINE.instances.get(title)
            if cur is None:
                return "the session was closed"
            return ensure_awake(cur, title, why, srv, person=person)[1]

        try:
            queued = _gate.gate_auto(
                title,
                _later,
                kind="wake",
                source=why,
                args={"why": why, "person": bool(person)},
            )
        except _gate.QueueFull as err:
            _info("wake %s: not started (%s)", title, err)
            return False, str(err)
        if queued is not None:
            return False, _gate.WAITING_FOR_MEMORY
        gated = True
    _WAKE_WHY[title] = why
    _name, err = srv._ensure_agent_session(inst, title)
    if err is None and person:
        _PERSON_WOKE_AT[title] = time.time()
    if err is not None:
        _WAKE_WHY.pop(title, None)
        if gated:
            # The gate noted it as starting: take that back, or it reads as
            # an agent warming up (and holds the stagger) for nothing.
            _gate.unnote_start(title)
        _info("wake %s: not started (%s)", title, err)
        return False, err
    # _ensure_agent_session ended the sleep (woke()); a relaunch that found
    # the agent already running (someone started it meanwhile) did too.
    woke(title)
    try:
        srv._republish_session(title)
    except Exception:  # noqa: BLE001
        pass
    return True, None


def _waiting_for(title: str) -> bool:
    """Whether a queued prompt or an unread message waits for ``title``."""
    try:
        from backend.web.core import prompt_queue as _pq

        if _pq.list_queue(title):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import mailbox as _mailbox

        return _mailbox.unread_count(title) > 0
    except Exception:  # noqa: BLE001
        return False


def wake_elsewhere(title: str, why: str) -> Optional[dict]:
    """ "Wake it there" (SPEC §13.1, T-102): ``title`` is asleep and what was
    sent to it waits; while memory is tight here and a device you opted in
    can take it, it is moved, still asleep, and wakes THERE with what waits
    (core.placement_offload.wake_there decides, by the placement setting and
    the target rules) → that move ``{device, label, state, reason}``, or None
    to wake it here as before (memory ok, no device opted in, a never-move
    rule, the cooldown, placement off or ask). Never raises."""
    if not _waiting_for(title):
        return None
    try:
        from backend.web.core import placement_offload as _offload

        got = _offload.wake_there(title, why)
    except Exception as err:  # noqa: BLE001 — waking here is the safe answer
        _info("wake %s: not moved instead (%s)", title, err)
        return None
    if got:
        _info(
            "wake %s: %s — it wakes on %s instead (memory is tight here)",
            title,
            why,
            got.get("label") or got.get("device"),
        )
    return got


def _restore_wake(rec: dict):
    """A saved wake after a restart (core.launch_gate): its launch, or None
    (dropped) when the session is gone or no longer asleep."""
    title = str(rec.get("title") or "")
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is None or not is_sleeping(title):
        return None
    why = str((rec.get("args") or {}).get("why") or "a queued wake")
    # Saved by another run: a person who opened it then is not here now, so
    # it never wakes a boot-sleeper (only a person does).
    person = bool((rec.get("args") or {}).get("person")) and not boot_asleep(title)

    def _later() -> Optional[str]:
        cur = srv.ENGINE.instances.get(title)
        if cur is None:
            return "the session was closed"
        return ensure_awake(cur, title, why, srv, person=person)[1]

    return _later


def _register_wake() -> None:
    from backend.web.core import launch_gate as _gate

    _gate.register_kind("wake", _restore_wake)


_register_wake()


#: How many agents one "Put idle agents to sleep" press puts to sleep at most
#: (the route's default ``limit``): :func:`offer` counts no more than this.
SLEEP_IDLE_LIMIT = 8

#: How long :func:`offer`'s answer is reused: the memory notice polls every
#: 15 s from every open window, and each look shells out per idle agent.
OFFER_TTL_SECONDS = 5.0
_OFFER_LOCK = threading.Lock()
_OFFER: Dict[str, object] = {"at": 0.0, "value": None}


def _press_candidates(
    srv, *, web_terminals: bool = True
) -> Tuple[List[Tuple[float, str, object]], Dict[str, str]]:
    """The one rule behind a person's "Put idle agents to sleep", for both
    the press (:func:`sleep_idle_now`) and its count (:func:`offer`): every
    session of this computer :func:`veto` allows with ``manual`` (every
    safety rule, none of the timing ones) → ``([(idle since, title, inst)],
    {title: veto})``, longest-idle first. The vetoes are only those of
    sessions that are idle and awake (a working or asleep one is no news)."""
    from backend.web.core import events as _events

    now = time.time()
    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    by_title = {r.get("title"): r for r in rows if not r.get("device")}
    with srv.ENGINE.lock:
        items = list(srv.ENGINE.instances.items())
    out: List[Tuple[float, str, object]] = []
    stays: Dict[str, str] = {}
    for title, inst in items:
        row = by_title.get(title)
        if row is None:
            continue
        try:
            why = veto(
                srv,
                inst,
                title,
                row,
                now,
                0.0,
                rows=rows,
                manual=True,
                web_terminals=web_terminals,
            )
        except Exception:  # noqa: BLE001
            continue
        if why is None:
            out.append((float(row.get("activity_since") or now), title, inst))
        elif (row.get("activity") or "") == "idle" and not row.get("sleeping"):
            stays[title] = why
    out.sort(key=lambda c: c[0])
    return out, stays


def offer(srv=None) -> dict:
    """What a person's "Put idle agents to sleep" would do now, by the rule
    the press itself applies (:func:`_press_candidates`) — so the memory
    notice offers exactly what the press does, never what it then refuses
    (judge 2, D3 / N11). → ``{"titles": [would sleep now, longest idle
    first, at most SLEEP_IDLE_LIMIT], "held": [would sleep, but a terminal
    in the app is attached to it], "stays": {title: veto}}``.

    ``held``: the app keeps a session's terminal attached for a while after
    you switch away from it (frontend lib/terminals, "parked"), and the
    server cannot tell that from one on screen. A window that holds one off
    screen lets it go before it presses; one on screen stays awake (SPEC
    §13.1: "stays: it's the one you're looking at"). Blocking (tmux probes),
    reused for :data:`OFFER_TTL_SECONDS`. Never raises."""
    if srv is None:
        srv = _server()
    now = time.time()
    with _OFFER_LOCK:
        if (
            _OFFER["value"] is not None
            and now - float(_OFFER["at"]) < OFFER_TTL_SECONDS
        ):
            return dict(_OFFER["value"])  # type: ignore[arg-type]
    titles: List[str] = []
    held: List[str] = []
    stays: Dict[str, str] = {}
    try:
        from backend.web.core import ownership as _ownership

        found, stays = _press_candidates(srv, web_terminals=False)
        for _since, title, _inst in found:
            try:
                viewed = _ownership.terminals(title) > 0
            except Exception:  # noqa: BLE001
                viewed = True
            (held if viewed else titles).append(title)
        titles = titles[:SLEEP_IDLE_LIMIT]
    except Exception:  # noqa: BLE001
        pass
    value = {"titles": titles, "held": held, "stays": stays}
    with _OFFER_LOCK:
        _OFFER["at"], _OFFER["value"] = now, value
    return dict(value)


def forget_offer() -> None:
    """Drop :func:`offer`'s kept answer (a sleep or a wake changed it)."""
    with _OFFER_LOCK:
        _OFFER["at"], _OFFER["value"] = 0.0, None


def sleep_idle_now(srv=None, limit: int = SLEEP_IDLE_LIMIT) -> dict:
    """A person's "Put idle agents to sleep" (the memory notice's button, the
    memory confirm's second choice): every session :func:`_press_candidates`
    allows, longest-idle first, at most ``limit`` → ``{"slept": [titles],
    "freed_mb": n, "stays": {title: veto}}`` — ``stays``: the idle, awake
    ones that were not, and why, so "nothing was put to sleep" can say what
    held each. Blocking — off the loop. Never raises.

    They are recorded with :data:`REASON_MEMORY`, not ``manual``: the person
    chose this BECAUSE memory was low (the dialog only offers it then), and
    the row's tooltip should say so ("— memory was low")."""
    if srv is None:
        srv = _server()
    slept: List[str] = []
    freed = 0
    stays: Dict[str, str] = {}
    try:
        now = time.time()
        candidates, stays = _press_candidates(srv)
        for since, title, inst in candidates[: max(0, int(limit))]:
            try:
                why = put_to_sleep(srv, inst, title, REASON_MEMORY, now - since)
                if why is None:
                    slept.append(title)
                    freed += int((info(title) or {}).get("freed_mb") or 0)
                else:
                    stays[title] = why
            except Exception as err:  # noqa: BLE001
                _info("sleep %s: failed (%s)", title, err)
    except Exception:  # noqa: BLE001
        pass
    forget_offer()
    return {"slept": slept, "freed_mb": freed, "stays": stays}


# --------------------------------------------------------------------------- #
# one sweeper per config dir
# --------------------------------------------------------------------------- #
#: The lease the idle-sleep sweep runs under (:func:`hold_lease`).
SWEEP_LEASE = "sleep-sweep"
#: The sweep renews its lease every :data:`TICK_SECONDS`; a dead owner's
#: lease is taken over at once (its pid is gone) or, at worst, after this.
SWEEP_LEASE_TTL_S = 3 * TICK_SECONDS
#: The lease file, next to ``sleeping.json`` (JSON inside; keyed by job, not
#: by session — nothing for a rename to move).
LEASE_FILE = "sweep.leases"
#: ``(pid, token)`` naming this process in a lease (a pid alone could be a
#: restarted server that got the same pid).
_ME: Tuple[int, str] = (0, "")
#: Last answer per lease, so a change of owner is logged once.
_LEASE_HELD: Dict[str, bool] = {}


def _lease_path() -> str:
    return os.path.join(os.path.dirname(_path()) or ".", LEASE_FILE)


def _me() -> str:
    global _ME
    if _ME[0] != os.getpid():  # a fork is someone else
        import uuid

        _ME = (os.getpid(), "%d-%s" % (os.getpid(), uuid.uuid4().hex[:12]))
    return _ME[1]


def _pid_alive(pid: int) -> bool:
    """Whether ``pid`` runs (POSIX). Unknowable on Windows (``os.kill(pid,
    0)`` is not a probe there): True, and the lease's expiry decides."""
    if compat.IS_WINDOWS or pid <= 0:  # pragma: no cover - Windows
        return pid > 0
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # EPERM: alive, someone else's
        return True
    return True


def hold_lease(name: str, ttl: float, now: Optional[float] = None) -> bool:
    """Whether THIS process may run the singleton job ``name`` now — taking
    or renewing its lease when so.

    Every server on one config dir runs the same background loops over the
    same sessions (one ``~/.mindflock``, one tmux server); a job that acts on
    them — the idle-sleep sweep here, the memory shield's shedding — must run
    in ONE of them. The lease (``<config dir>/sweep.leases``, ``name ->
    {owner, pid, until}``, written under its file lock) is held by whoever
    renewed it last within ``ttl`` seconds; another process gets it once it
    expires or its owner's pid is gone. The owner renews it each pass (a
    write only once half the ttl has passed), so it stays put while that
    server lives. When the file can't be read or written, every process
    answers True — as before leases existed — rather than none.

    ``memory_shield`` should guard its shedding the same way:
    ``sleep.hold_lease("memory-shield", 3 * <its tick>)``."""
    now = time.time() if now is None else now
    me = _me()
    try:
        p = _lease_path()
        with title_store.file_lock(p):
            d = read_json(p, {}, expect=dict) or {}
            cur = d.get(name)
            if isinstance(cur, dict):
                try:
                    until = float(cur.get("until") or 0.0)
                    pid = int(cur.get("pid") or 0)
                except (TypeError, ValueError):
                    until, pid = 0.0, 0
                owner = str(cur.get("owner") or "")
                if owner == me:
                    if until - now > ttl / 2.0:
                        return True  # fresh enough: no write
                elif until > now and pid != os.getpid() and _pid_alive(pid):
                    return False
            d[name] = {"owner": me, "pid": os.getpid(), "until": now + float(ttl)}
            atomic_write_json(p, d, indent=None, newline=False, ensure_ascii=True)
        return True
    except Exception:  # noqa: BLE001 — no coordination beats no sweep
        return True


def release_lease(name: str) -> None:
    """Give up ``name``'s lease if this process holds it (a clean shutdown
    hands it over at once). Never raises."""
    try:
        p = _lease_path()
        with title_store.file_lock(p):
            d = read_json(p, {}, expect=dict) or {}
            cur = d.get(name)
            if isinstance(cur, dict) and cur.get("owner") == _me():
                d.pop(name, None)
                atomic_write_json(p, d, indent=None, newline=False, ensure_ascii=True)
    except Exception:  # noqa: BLE001
        pass


def _lease_note(name: str, held_now: bool) -> bool:
    """Log a change of hands of ``name`` once → ``held_now``."""
    if _LEASE_HELD.get(name) != held_now:
        _LEASE_HELD[name] = held_now
        _info(
            "%s: %s",
            name,
            (
                "this server runs it"
                if held_now
                else "another MindFlock server on this config dir runs it; skipping here"
            ),
        )
    return held_now


# --------------------------------------------------------------------------- #
# the sweep
# --------------------------------------------------------------------------- #
def tick(srv=None, now: Optional[float] = None) -> List[str]:
    """One pass: put to sleep up to :data:`MAX_PER_PASS` eligible sessions,
    longest-idle first → their titles. Also heals a record whose agent is
    running again (relaunched by something that bypassed the wake path).
    Blocking — off the loop. Never raises."""
    if srv is None:
        srv = _server()
    if now is None:
        now = time.time()
    slept: List[str] = []
    try:
        # A record whose agent runs again is not asleep. (Not a brand-new
        # one: put_to_sleep writes the record a moment BEFORE the kill.)
        reconcile()  # a held title is not asleep (a hold outranks a sleep)
        with _LOCK:
            asleep = [
                t for t, r in _load().items() if now - float(r["since"]) > HEAL_AFTER_S
            ]
        for title in asleep:
            if srv._live_session_name(tmux.to_mindflock_tmux_name(title)) is not None:
                _WAKE_WHY.setdefault(title, "found running")
                woke(title)
        level = memory_pressure.level()
        idle_s = threshold_seconds(level)
        if idle_s is None:
            return slept
        # One sweeper per config dir: two servers on one ~/.mindflock (and one
        # tmux server) would each pick the same idle agents, shedding double.
        if not _lease_note(SWEEP_LEASE, hold_lease(SWEEP_LEASE, SWEEP_LEASE_TTL_S)):
            return slept
        everyday = idle_minutes() * 60.0
        reason = (
            REASON_MEMORY
            if level in ("low", "critical") and (everyday <= 0 or idle_s < everyday)
            else REASON_IDLE
        )
        from backend.web.core import events as _events

        rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
        by_title = {r.get("title"): r for r in rows if not r.get("device")}
        with srv.ENGINE.lock:
            items = list(srv.ENGINE.instances.items())
        candidates: List[Tuple[float, str, object]] = []
        for title, inst in items:
            row = by_title.get(title)
            if row is None:
                continue
            try:
                why = veto(srv, inst, title, row, now, idle_s, rows=rows)
            except Exception:  # noqa: BLE001 — one bad session can't stop the pass
                continue
            if why is None:
                candidates.append(
                    (float(row.get("activity_since") or now), title, inst)
                )
        candidates.sort(key=lambda c: c[0])
        for i, (since, title, inst) in enumerate(candidates[:MAX_PER_PASS]):
            try:
                # The ones after the first waited out an earlier kill + reap:
                # ask again (the live probes re-read the agent) before acting.
                if i and veto(
                    srv, inst, title, by_title[title], now, idle_s, rows=rows
                ):
                    continue
                if put_to_sleep(srv, inst, title, reason, now - since) is None:
                    slept.append(title)
            except Exception as err:  # noqa: BLE001
                _info("sleep %s: failed (%s)", title, err)
        if slept and reason == REASON_MEMORY:
            announce_memory_sleep(slept)
    except Exception:  # noqa: BLE001 — the sweep must never die
        pass
    return slept


def memory_notice_text(titles: List[str], why: str = "") -> str:
    """The one calm sentence for a memory sleep: ``Memory is low (2.1 GB free
    of 20.0 GB), so 2 idle agents were put to sleep: a, b. They wake on your
    next message.``"""
    names = ", ".join(titles[:5]) + (
        " and %d more" % (len(titles) - 5) if len(titles) > 5 else ""
    )
    lead = why[:1].upper() + why[1:] if why else "Memory is low"
    count = (
        "1 idle agent was" if len(titles) == 1 else "%d idle agents were" % len(titles)
    )
    return "%s, so %s put to sleep: %s. %s on your next message." % (
        lead,
        count,
        names,
        "It wakes" if len(titles) == 1 else "They wake",
    )


def announce_memory_sleep(titles: List[str]) -> Optional[dict]:
    """ONE ``system.sessions_slept`` event for a pass that slept agents for
    memory (the notify addon's ``sessions_slept`` rule), rather than a notice
    per agent. → the envelope, or None. Never raises."""
    try:
        from backend.web.core import events as _events

        snap = memory_pressure.snapshot()
        why = memory_pressure.describe(snap)
        return _events.BUS.emit(
            "system.sessions_slept",
            new=str(len(titles)),
            data={
                "count": len(titles),
                "titles": list(titles),
                "reason": REASON_MEMORY,
                "memory": snap,
                "detail": memory_notice_text(titles, why),
            },
        )
    except Exception:  # noqa: BLE001 — a notice must never break the sweep
        return None


async def run_loop(srv=None) -> None:
    """Drive :func:`tick` forever (started by the server lifespan). Waits out
    the boot quiet window first: the rows it reads are not settled before."""
    if srv is None:
        srv = _server()
    try:
        left = srv._BOOT_QUIET_SECONDS - (time.monotonic() - srv._BOOT_MONO)
    except Exception:  # noqa: BLE001
        left = 0.0
    if left > 0:
        await asyncio.sleep(left + 1.0)
    try:
        while True:
            try:
                runner = getattr(srv, "_in_bg_pool", None)  # the ticks' own pool
                await (runner(tick, srv) if runner else asyncio.to_thread(tick, srv))
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(TICK_SECONDS)
    finally:
        # Shutting down: hand the sweep to the other server now, not in
        # SWEEP_LEASE_TTL_S.
        release_lease(SWEEP_LEASE)
