"""Start guard: an agent that fails to START for a reason outside its task is
noticed within a tick, named in plain words, retried by itself when the cause
is transient, and never loses the task it was given.

**Why.** Under WSL, Claude Code reads the administrator's policy file on the
Windows drive (``/mnt/c/…/managed-settings.json``). When that 9p mount stalls
— heavy memory pressure, a Windows host that slept — the ``stat`` returns EIO
and Claude Code refuses to start (exit 1). Before this module the session sat
there: "Agent closed" (or held offline as a crash), the worker never got its
task, and a relaunch through any path resumed with no prompt — the first
launch had already used the task as its command-line argument
(2026-12-15: a spawned worker came up at an empty prompt in the same hour).

**Detect** (:func:`observe`, the instances tick, per row, before
``core.revive`` judges a death). A launch is *young* for
:data:`START_WINDOW_S` after :func:`note_launch` (every launch goes through
``core.terminal._wrap_launch_cmd``, which calls it) and until a reading
proves it started (working / idle / limit). A young launch read ``offline``
or ``clarify`` has its screen matched against the provider's declared
start-failure patterns (``BaseProvider.start_failure``): the screen the
wrapper captured at a non-zero exit (``<exit marker>.screen``; a plain
session's tmux is gone by then), else the live pane (a provisioned launcher
dropped to its shell; a CLI that stays up on an error dialog). No pattern is
CLI-specific here.

**Retry** (:func:`auto_tick`). A retryable cause (EIO, ETIMEDOUT, ESTALE,
ENOTCONN, EAGAIN, EBUSY, too many open files) is relaunched after
:data:`RETRY_DELAYS` — up to :data:`MAX_TRIES` relaunches over about two
minutes. Before each one the failing path is probed with a ``stat`` on a
worker thread under :data:`PROBE_TIMEOUT_S` (a stalled 9p ``stat`` can hang
for minutes, and a thread stuck in the kernel cannot be killed, so the tick
never waits on it and at most one probe per path is in flight). A probe that
still fails does not spend a try: the relaunch waits for the next probe,
until :data:`GIVE_UP_S` after the first failure. A cause a retry cannot fix
(permission, a missing file, a full disk) is handed to the person at once.

**Repair** (WSL). A Windows drive mount can go bad for good: after a long
uptime every path under it answers EIO until the mount is replaced, so
waiting never helps. :func:`before_launch` checks the drives before every
launch, and a failing probe of a path on one (:func:`probe`) asks
:mod:`backend.wsl_drvfs` to remount it; ``core.drive_watch`` does the same
once a minute. When the repair helper is not installed, or the remount
fails, the To-do says so.

**Never lose the task.** A seeded first prompt (passed to the CLI as its
argument, or typed by the provisioned launcher from ``.mindflock_prompt.md``)
is recorded by :func:`note_seed` when the session is created and kept until
a reading proves the agent started. While it is pending, EVERY relaunch —
this module's, a person's Start, a terminal attach, a queued prompt's reboot
— starts the agent fresh with that same prompt
(``core.agent_sessions._ensure_agent_session``). Prompts held elsewhere (the
prompt queue: a held worker's task, a route step's brief, a moved session's
brief, a revive's continue) are only consumed when typed into an idle agent,
which a failed launch never is.

**Say what is happening.** The row carries ``agent_start``
(:func:`row_state`): "Couldn't start: Windows drive not answering. Trying
again…" while it retries; the Offline / Question it would otherwise read is
not announced (:func:`holds_quiet`). When the tries run out, or the cause is
not retryable, ONE needs-you To-do names the file, says what it means and the
fix, and says when the machine is short of memory; a person's Start (the
row's Restart, ``core.revive.relaunch(release=True)``) is the Try again.

**Don't walk into it.** :func:`drive_hold` is the launch gate's short hold:
while a retryable failure on a path was seen in the last
:data:`HOLD_WINDOW_S` seconds and the newest probe of that path still fails,
automatic starts wait (``why`` ``"drive"``), so ten workers do not all fail
the same way. ``mindflock doctor`` stats the same paths (:func:`probe_once`).

State is in memory except the pending seeds (``<config dir>/start_seeds.json``,
``MINDFLOCK_START_SEEDS_FILE``), which must outlive a restart.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from typing import Dict, Optional, Tuple

from backend import compat, log, providers, wsl_drvfs
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json
from backend.providers import start_failures as _sf

#: A launch is judged for a start failure this long after it began.
START_WINDOW_S = 120.0
#: Seconds before each automatic relaunch (one entry per try).
RETRY_DELAYS = (10.0, 20.0, 30.0, 45.0)
MAX_TRIES = len(RETRY_DELAYS)
#: No relaunch is attempted past this long after the first failure; the
#: tries left are given up (the person is asked).
GIVE_UP_S = 150.0
#: The probe of the failing path: its timeout, how long its answer counts,
#: and how soon a still-failing path is probed again.
PROBE_TIMEOUT_S = 3.0
PROBE_FRESH_S = 15.0
PROBE_RECHECK_S = 8.0
#: The launch gate holds automatic starts while a retryable failure on a
#: probed path was seen this recently and the path still fails its probe.
HOLD_WINDOW_S = 60.0
#: A non-zero exit whose screen the wrapper has not written yet is waited
#: for this long before the death is left to core.revive.
SCREEN_WAIT_S = 6.0
#: An "idle" reading proves a launch started only this long after it began
#: (a first frame can read idle before the CLI has drawn anything); a
#: "working" reading proves it at once.
IDLE_PROOF_S = 15.0

RETRYING = "retrying"
LAUNCHING = "launching"
GAVE_UP = "gave_up"

#: The To-do key of a session that couldn't start (one open item per session).
TODO_KEY = "start-failed:"

_LOCK = threading.RLock()
#: tmux name -> epoch the newest launch began.
_LAUNCHED: Dict[str, float] = {}
#: tmux names whose newest launch was proven started.
_STARTED: set = set()
#: title -> the guard's record (see :func:`_record`).
_RECORDS: Dict[str, dict] = {}
#: path -> {"at", "ok", "error", "pending"}: the newest probe.
_PROBES: Dict[str, dict] = {}
#: path -> epoch a retryable failure last named it.
_SEEN: Dict[str, float] = {}
#: titles with a retry launch in flight (on its thread).
_INFLIGHT: set = set()


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        logger.Printf(fmt, *args)


def _reset_for_tests() -> None:
    global _SEED_TITLES, _SEED_MTIME
    _SEED_TITLES = None
    _SEED_MTIME = None
    wsl_drvfs._reset_for_tests()
    with _LOCK:
        _LAUNCHED.clear()
        _STARTED.clear()
        _RECORDS.clear()
        _PROBES.clear()
        _SEEN.clear()
        _INFLIGHT.clear()


def _tmux_name(title: str) -> str:
    from backend.session import tmux

    return tmux.to_mindflock_tmux_name(title)


# --------------------------------------------------------------------------- #
# Launches
# --------------------------------------------------------------------------- #
def note_launch(name: str, now: Optional[float] = None) -> None:
    """A launch of tmux session ``name`` begins (``_wrap_launch_cmd``)."""
    with _LOCK:
        _LAUNCHED[name] = time.time() if now is None else now
        _STARTED.discard(name)


def launched_at(name: str) -> Optional[float]:
    with _LOCK:
        return _LAUNCHED.get(name)


def _pane_live(title: str) -> bool:
    """Whether this tick's probe found ``title``'s tmux session up
    (``agent_state.last_probe``: the classifier already asked tmux; nothing
    is asked again here)."""
    try:
        from backend.web.core import agent_state

        return agent_state.last_probe(title) == "live"
    except Exception:  # noqa: BLE001
        return False


def _evidence_at(title: str, name: str) -> Optional[float]:
    """When ``name``'s current incarnation began, for a launch this server
    did not note (another process launched it — the ticket pipeline — or it
    predates a restart): the tmux ``session_created`` the classifier recorded
    for its live pane, else when its exit screen was saved. None = no
    evidence. Asks tmux nothing (one ``stat`` at most)."""
    if _pane_live(title):
        try:
            from backend.web.core import agent_state

            created = (agent_state._ACTIVITY_CACHE.get(title) or {}).get("created")
            return float(created) if created else None
        except Exception:  # noqa: BLE001
            return None
    from backend.web.core import terminal

    try:
        return terminal._exit_screen_path(name).stat().st_mtime
    except OSError:
        return None


def _young(title: str, name: str, now: float) -> bool:
    """Whether ``name``'s newest launch may still fail to START: not proven
    started, and begun less than :data:`START_WINDOW_S` ago. A launch this
    server did not note is judged by :func:`_evidence_at` — never by an old
    screen alone (a week-old failure is no reason to relaunch at boot)."""
    with _LOCK:
        if name in _STARTED:
            return False
        at = _LAUNCHED.get(name)
    if at is None:
        at = _evidence_at(title, name)
    return at is not None and now - at < START_WINDOW_S


def _hooked_since(name: str, at: Optional[float]) -> bool:
    """Whether the CLI's own hooks reported a TURN since launch ``at`` (a
    prompt taken, a tool call, a reply finished —
    ``activity_markers.marker_proves_turn``): proof it started and has its
    prompt, and the marker outlives a burst of work too short for a 4 s tick
    to see.

    Any marker at all used to count, "a CLI that fails to start never runs a
    hook". It does: a CLI closed on its error dialog fires ``SessionEnd`` as
    it goes, and that marker — written a moment after the relaunch was noted
    — read as proof that the relaunch had started. The kept first prompt was
    dropped, and the next start resumed at an empty prompt (2026-12-22). The
    marker's time is in whole seconds, so ``at`` is compared rounded down."""
    if at is None:
        return False
    try:
        from backend.providers import activity_markers

        age = activity_markers.marker_proves_turn(name)
    except Exception:  # noqa: BLE001
        return False
    return age is not None and time.time() - age >= int(at)


def _foreground_is_shell(srv, name: str) -> bool:
    """Whether ``name``'s pane runs a bare shell (a provisioned launcher that
    dropped to ``exec bash -i``): its idle prompt is no agent. Unknown reads
    as a shell (no proof)."""
    try:
        from backend.web.core import agent_state

        fg = srv._pane_meta(name)[0] if srv is not None else None
        return not fg or os.path.basename(str(fg)) in agent_state._BARE_SHELLS
    except Exception:  # noqa: BLE001
        return True


# --------------------------------------------------------------------------- #
# Pending seeds: the first prompt, until the agent is proven started
# --------------------------------------------------------------------------- #
_SEEDS_FILE = "start_seeds.json"
_SEEDS_LOCK = threading.RLock()
#: A seed no reading proved delivered is dropped after this long, whatever
#: else happens (a session nobody started again in a week).
SEED_MAX_AGE_S = 7 * 24 * 3600.0
#: A seed whose session is not in the engine is dropped after this long (the
#: ticket pipeline notes a seed before this server has loaded its session).
PRUNE_GRACE_S = 600.0
#: The titles with a pending seed — a cache of the file's keys, so the tick
#: reads no file for a live row — and the file's mtime it was read at (the
#: ticket pipeline, another process, writes seeds too). None until read.
_SEED_TITLES: Optional[set] = None
_SEED_MTIME: Optional[float] = None


def seeds_path() -> str:
    env = os.environ.get("MINDFLOCK_START_SEEDS_FILE")
    if env:
        return guard(env, "start seeds")
    return os.path.join(GetConfigDir(), _SEEDS_FILE)


@contextlib.contextmanager
def _seeds_locked():
    """The seed store's lock: this process's, then a ``flock`` on
    ``<store>.lock`` — the ticket pipeline (another process) writes the same
    file, and a read-modify-write each made could bring back a seed the other
    had just cleared. Best effort across processes (no lock file: thread lock
    only)."""
    with _SEEDS_LOCK:
        path = seeds_path() + ".lock"
        fh = None
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fh = open(path, "a+")
            try:
                compat.flock(fh, compat.LOCK_EX)
            except OSError:
                pass
        except OSError:
            fh = None
        try:
            yield
        finally:
            if fh is not None:
                try:
                    compat.flock(fh, compat.LOCK_UN)
                except OSError:
                    pass
                fh.close()


def _load_seeds() -> dict:
    global _SEED_TITLES
    data = read_json(seeds_path(), {}, expect=dict)
    _SEED_TITLES = set(data)
    return data


def _save_seeds(data: dict) -> None:
    global _SEED_TITLES, _SEED_MTIME
    atomic_write_json(seeds_path(), data, prefix=".seeds.")
    _SEED_TITLES = set(data)
    _SEED_MTIME = _seeds_mtime()
    try:
        os.chmod(seeds_path(), 0o600)
    except OSError:
        pass


def seed_ident(inst) -> str:
    """The identity a seed is bound to: when ``inst`` was created (a NEW
    session reusing a title is another session, and never gets an old one's
    first prompt). ``""`` when unknown."""
    created = getattr(inst, "CreatedAt", None)
    try:
        return str(int(created.timestamp())) if created is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def carries_prompt(provider) -> bool:
    """Whether ``provider``'s launch command carries a seed prompt as its
    argument (``launcher_spec().prompt_arg``). A CLI without one gets its
    first prompt through the prompt queue."""
    try:
        return bool(getattr(provider.launcher_spec(), "prompt_arg", ""))
    except Exception:  # noqa: BLE001
        return False


def note_seed(title: str, prompt: str, ident: str = "") -> None:
    """``title``'s first launch carries ``prompt`` as its seed (a CLI
    argument, or the provisioned launcher's ``.mindflock_prompt.md``): keep
    it until the agent is proven started. ``ident``: :func:`seed_ident` of
    the session. Never raises."""
    if not prompt:
        return
    try:
        with _seeds_locked():
            data = _load_seeds()
            data[str(title)] = {"prompt": prompt, "at": time.time(), "ident": ident}
            _save_seeds(data)
    except Exception as err:  # noqa: BLE001
        _info("start guard: could not keep %s's first prompt: %v", title, err)


def _seed_stale(rec: dict, ident: Optional[str], now: float) -> bool:
    try:
        at = float(rec.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    if now - at > SEED_MAX_AGE_S:
        return True
    kept = str(rec.get("ident") or "")
    return bool(ident and kept and ident != kept)


def pending_seed(title: str, ident: Optional[str] = None) -> str:
    """The first prompt ``title``'s agent has not been proven to have
    received, or ``""``. ``ident`` (:func:`seed_ident`): a seed kept for
    another session of the same title, or older than
    :data:`SEED_MAX_AGE_S`, is dropped, never returned. Never raises."""
    try:
        with _seeds_locked():
            data = _load_seeds()
            rec = data.get(str(title))
            if not isinstance(rec, dict):
                return ""
            if _seed_stale(rec, ident, time.time()):
                data.pop(str(title), None)
                _save_seeds(data)
                return ""
            return str(rec.get("prompt") or "")
    except Exception:  # noqa: BLE001
        return ""


def _seeds_mtime() -> Optional[float]:
    try:
        return os.stat(seeds_path()).st_mtime
    except OSError:
        return None


def _seed_titles() -> set:
    """The titles with a seed (one ``stat``; the file is read again only when
    it changed)."""
    global _SEED_MTIME
    with _SEEDS_LOCK:
        mtime = _seeds_mtime()
        if _SEED_TITLES is None or mtime != _SEED_MTIME:
            if mtime is None:
                return set()
            _load_seeds()
            _SEED_MTIME = mtime
        return set(_SEED_TITLES or ())


def has_seed(title: str) -> bool:
    """Whether ``title`` has a pending seed. Cheap: see :func:`_seed_titles`."""
    try:
        return str(title) in _seed_titles()
    except Exception:  # noqa: BLE001
        return False


def clear_seed(title: str) -> None:
    try:
        with _seeds_locked():
            data = _load_seeds()
            if data.pop(str(title), None) is not None:
                _save_seeds(data)
    except Exception:  # noqa: BLE001
        pass


def prune(live_titles, now: Optional[float] = None) -> None:
    """Drop what is kept for sessions no longer in the engine (the removals
    that never reach :func:`forget`: a workspace deleted from Settings, a
    tombstone from another MindFlock, a create that failed) and seeds past
    :data:`SEED_MAX_AGE_S`. A seed of a title not (yet) in the engine is kept
    :data:`PRUNE_GRACE_S` — the pipeline notes it before this server loads
    the session. Cheap when nothing is stale (one ``stat``). Never raises."""
    now = time.time() if now is None else now
    live = set(live_titles or ())
    try:
        live_names = {_tmux_name(t) for t in live}
        with _LOCK:
            for t in [t for t in _RECORDS if t not in live]:
                _RECORDS.pop(t, None)
                _INFLIGHT.discard(t)
            for n in [n for n in _LAUNCHED if n not in live_names]:
                _LAUNCHED.pop(n, None)
            _STARTED.intersection_update(live_names)
        titles = _seed_titles()
        if not titles:
            return
        with _seeds_locked():
            data = _load_seeds()
            drop = []
            for t, rec in data.items():
                rec = rec if isinstance(rec, dict) else {}
                try:
                    age = now - float(rec.get("at") or 0)
                except (TypeError, ValueError):
                    age = SEED_MAX_AGE_S + 1
                if age > SEED_MAX_AGE_S or (t not in live and age > PRUNE_GRACE_S):
                    drop.append(t)
            if drop:
                for t in drop:
                    data.pop(t, None)
                _save_seeds(data)
    except Exception:  # noqa: BLE001
        pass


def forget(title: str) -> None:
    """``title`` was deleted: drop everything kept for it."""
    clear_seed(title)
    with _LOCK:
        _RECORDS.pop(title, None)
        _INFLIGHT.discard(title)
        name = _tmux_name(title)
        _LAUNCHED.pop(name, None)
        _STARTED.discard(name)
    _close_todo(title)


def rename(old: str, new: str) -> None:
    """Session ``old`` is now ``new`` (core.rename_stores): its kept first
    prompt and its retry record move with it, and a raised todo is raised
    again under the new name."""
    with _seeds_locked():
        data = _load_seeds()
        if old in data:
            data[new] = data.pop(old)
            _save_seeds(data)
    with _LOCK:
        rec = _RECORDS.pop(old, None)
        if rec is not None:
            _RECORDS[new] = rec
        if old in _INFLIGHT:
            _INFLIGHT.discard(old)
            _INFLIGHT.add(new)
        on, nn = _tmux_name(old), _tmux_name(new)
        if on in _LAUNCHED:
            _LAUNCHED[nn] = _LAUNCHED.pop(on)
        if on in _STARTED:
            _STARTED.discard(on)
            _STARTED.add(nn)
    if rec is not None and rec.get("state") == GAVE_UP:
        _close_todo(old)
        _raise_todo(new, rec)


# --------------------------------------------------------------------------- #
# Probes
# --------------------------------------------------------------------------- #
def probe_once(path: str, timeout: float = PROBE_TIMEOUT_S) -> Tuple[str, str]:
    """``stat`` ``path`` under ``timeout`` → ``(state, detail)``
    (:func:`backend.providers.start_failures.probe_paths`). Blocks the caller
    up to ``timeout``; the server's tick uses :func:`probe`."""
    return _sf.probe_paths([path], timeout).get(path) or (_sf.PROBE_STALLED, "")


def _probe_failing(state: str, detail: str) -> bool:
    return _sf.probe_failing(state, detail)


def probe(path: str, now: Optional[float] = None) -> Optional[dict]:
    """The newest probe of ``path`` when fresh (``{"at", "ok", "state",
    "detail"}``), else None — and a probe is started on a DAEMON thread (one
    per path at a time) for a later call to read. Never blocks; a thread
    stuck in a hung ``stat`` never holds up the process's exit."""
    now = time.time() if now is None else now
    with _LOCK:
        rec = _PROBES.get(path)
        if rec and not rec.get("pending") and now - rec["at"] < PROBE_FRESH_S:
            return dict(rec)
        if rec and rec.get("pending"):
            # Still running: past the timeout it reads as stalled.
            if now - rec["started"] > PROBE_TIMEOUT_S:
                return {
                    "at": now,
                    "ok": False,
                    "state": "stalled",
                    "detail": "",
                    "pending": True,
                }
            return None
        _PROBES[path] = {"pending": True, "started": now, "at": now, "ok": False}

    def run() -> None:
        state, detail = probe_once(path, timeout=60.0)
        if _probe_failing(state, detail) and _repair_drive(path):
            # The mount was replaced: the path may answer now.
            state, detail = probe_once(path, timeout=PROBE_TIMEOUT_S)
        with _LOCK:
            _PROBES[path] = {
                "at": time.time(),
                "ok": not _probe_failing(state, detail),
                "state": state,
                "detail": detail,
                "pending": False,
            }

    threading.Thread(target=run, daemon=True, name="start-probe").start()
    return None


def _repair_drive(path: str) -> bool:
    """WSL: when ``path`` is on a Windows drive that answers with an I/O
    error, remount it (:mod:`backend.wsl_drvfs`) → whether a drive was
    remounted. Blocking; False everywhere else. Never raises."""
    try:
        if not _sf.windows_drive(path) or not wsl_drvfs.applies():
            return False
        drives = wsl_drvfs.ensure(force=True)
        done = [d for d in drives if d.state == wsl_drvfs.REMOUNTED]
        for d in done:
            _info("start guard: %s stopped answering; remounted", d.mount)
        return bool(done)
    except Exception as err:  # noqa: BLE001
        _info("start guard: drive repair failed: %v", err)
        return False


def before_launch() -> None:
    """Called before every agent launch (``core.terminal._wrap_launch_cmd``).
    WSL: check that the Windows drives answer and remount one that has gone
    bad, so the CLI about to start can read what it reads there. Costs one
    ``stat`` per drive (none when a launch just checked); blocks for the
    remount only when a drive is broken. A no-op off WSL. Never raises."""
    try:
        for d in wsl_drvfs.ensure():
            if d.state == wsl_drvfs.REMOUNTED:
                _info("start guard: %s stopped answering; remounted", d.mount)
            elif not d.ok:
                _info(
                    "start guard: %s is not answering before a launch (%s %s)",
                    d.mount,
                    d.state,
                    d.why or d.detail,
                )
    except Exception:  # noqa: BLE001
        pass


def _set_probe_for_tests(
    path: str, ok: bool, state: str = "", detail: str = "", at: Optional[float] = None
) -> None:
    with _LOCK:
        _PROBES[path] = {
            "at": time.time() if at is None else at,
            "ok": ok,
            "state": state or ("ok" if ok else "error"),
            "detail": detail,
            "pending": False,
        }


# --------------------------------------------------------------------------- #
# Reading the failure
# --------------------------------------------------------------------------- #
def _screen(title: str, name: str, activity: str) -> Tuple[Optional[str], bool, bool]:
    """``(text, final, live)`` for a young launch read ``activity``.

    ``live`` True: the CLI is UP (a ``clarify`` reading): its pane, for the
    provider's dialog patterns only. ``live`` False: the CLI's process is
    gone (an ``offline`` reading): the pane a provisioned launcher's shell
    took over, else the screen the launch wrapper saved at a NON-ZERO exit
    (none is saved at exit 0), for the exit patterns only. ``final`` False =
    no text yet but some may come (the wrapper writes it just after the
    marker)."""
    live = activity == "clarify"
    if _pane_live(title):
        try:
            from backend.web.core import agent_io

            text, _err = agent_io.capture_screen(name, back=120)
        except Exception:  # noqa: BLE001
            text = None
        return text, True, live
    if live:
        return None, True, True
    from backend.web.core import terminal

    code = terminal._read_exit_marker(name)
    if code is None or code == 0:
        return None, True, False  # no failing exit: no screen to read
    text = terminal._read_exit_screen(name)
    if text is not None:
        return text, True, False
    try:
        age = time.time() - terminal._exit_marker_path(name).stat().st_mtime
    except OSError:
        return None, True, False
    return None, age > SCREEN_WAIT_S, False


# --------------------------------------------------------------------------- #
# The records
# --------------------------------------------------------------------------- #
def _record(title: str) -> Optional[dict]:
    with _LOCK:
        rec = _RECORDS.get(title)
        return dict(rec) if rec else None


def owns(title: str) -> bool:
    """Whether the guard is handling ``title``'s start (core.revive must not
    judge its death, the queue must not relaunch it)."""
    with _LOCK:
        return title in _RECORDS


def holds_quiet(title: str) -> bool:
    """Whether ``title``'s Offline / Question reading is the guard's to tell
    (not announced: no bell, toast or push — the row and, when it gives up,
    one To-do say it). Only while a failure is on record: a retry that came
    up into a real question is not the guard's (its record is dropped)."""
    with _LOCK:
        rec = _RECORDS.get(title)
        return rec is not None and rec.get("state") in (RETRYING, GAVE_UP)


def _judge(title: str, name: str, program: str, failure, now: float) -> None:
    """Record a start failure of ``name``'s newest launch: schedule the next
    try, or give up."""
    give_up = False
    with _LOCK:
        rec = _RECORDS.get(title)
        launch = _LAUNCHED.get(name)
        if (
            rec is not None
            and rec.get("launch") == launch
            and rec["state"] != LAUNCHING
        ):
            return  # this launch was judged already
        if rec is None:
            rec = {"first_at": now, "tries": 0}
            _RECORDS[title] = rec
        rec.update(
            failure=failure.to_dict(),
            program=program,
            launch=launch,
            last_at=now,
        )
        if failure.retry and failure.path:
            _SEEN[failure.path] = now
        tries = int(rec.get("tries") or 0)
        if not failure.retry or tries >= MAX_TRIES or now - rec["first_at"] > GIVE_UP_S:
            rec["state"] = GAVE_UP
            rec["next_at"] = None
            give_up = True
        else:
            rec["state"] = RETRYING
            rec["next_at"] = now + RETRY_DELAYS[tries]
        snapshot = dict(rec)
    if give_up:
        _info(
            "start guard %s: couldn't start (%s %s) — gave up after %d tries",
            title,
            failure.errno or failure.cause,
            failure.path,
            snapshot.get("tries") or 0,
        )
        _raise_todo(title, snapshot)
    else:
        _info(
            "start guard %s: couldn't start (%s %s) — trying again in %ds",
            title,
            failure.errno or failure.cause,
            failure.path,
            int(snapshot["next_at"] - now),
        )


def _started(srv, title: str, name: str, activity: str, now: float) -> bool:
    """A reading of ``name`` that may prove its launch started — its seed
    delivered, any record over. Proof: a ``working`` reading; the CLI's own
    hooks having reported since the launch (any reading); or ``idle`` /
    ``limit`` at least :data:`IDLE_PROOF_S` after the launch with an agent,
    not a launcher's bare shell, in the pane. A seed is cleared on EVERY
    proving reading, not only the first (the pipeline may write one late).
    → whether it was proven."""
    with _LOCK:
        known = name in _STARTED
        had_rec = title in _RECORDS
        at = _LAUNCHED.get(name)
    seeded = has_seed(title)
    if known and not had_rec and not seeded:
        return True
    proven = activity == "working" or _hooked_since(name, at)
    if not proven and activity in ("idle", "limit"):
        old_enough = at is None or now - at >= IDLE_PROOF_S
        proven = old_enough and (
            not (seeded or had_rec) or not _foreground_is_shell(srv, name)
        )
    if not proven:
        return False
    with _LOCK:
        _STARTED.add(name)
        had = _RECORDS.pop(title, None)
        _INFLIGHT.discard(title)
    if seeded:
        clear_seed(title)
    if had is not None:
        _info("start guard %s: started", title)
        _close_todo(title)
    return True


def observe(srv, title: str, inst, activity: str, now: Optional[float] = None) -> bool:
    """Report one session's activity reading (the instances tick, per row,
    BEFORE ``core.revive.observe``). True when the guard owns this reading —
    the caller then leaves the death to it. Asks tmux nothing for a row whose
    CLI declares no start failures or whose launch is not young; for a young
    one read offline / clarify, a file read or one capture. Never raises."""
    now = time.time() if now is None else now
    try:
        name = _tmux_name(title)
        if activity in ("working", "idle", "limit"):
            _started(srv, title, name, activity, now)
            return False
        if activity not in ("offline", "clarify"):
            return owns(title)
        with _LOCK:
            inflight = title in _INFLIGHT
        if inflight:
            return True  # its retry launch is on its way
        program = getattr(inst, "Program", "") or ""
        provider = providers.resolve(program)
        if not provider.start_failure_patterns():
            return owns(title)
        if activity == "clarify" and _started(srv, title, name, activity, now):
            return False  # its hooks prove it started: a real question
        if not _young(title, name, now):
            return holds_quiet(title) and activity == "offline"
        text, final, live = _screen(title, name, activity)
        if text is None:
            if not final:
                return True  # its exit screen is still being written
            return _drop_unless_waiting(title, activity)
        failure = provider.start_failure(text, live=live)
        if failure is None:
            return _drop_unless_waiting(title, activity)
        _judge(title, name, program, failure, now)
        return True
    except Exception:  # noqa: BLE001 — a reading must never break the tick
        return owns(title)


def _drop_unless_waiting(title: str, activity: str) -> bool:
    """A young launch with no start failure on screen. A retry launch
    (LAUNCHING) that ended some other way, or came up into a real question,
    is over: its record goes, so core.revive judges the death and the
    question is announced. A failure still waiting for its retry keeps the
    reading."""
    with _LOCK:
        rec = _RECORDS.get(title)
        if rec is None:
            return False
        if rec["state"] == LAUNCHING:
            _RECORDS.pop(title, None)
            dropped = True
        else:
            dropped = False
    if dropped:
        _close_todo(title)
        return False
    return True


# --------------------------------------------------------------------------- #
# Relaunching
# --------------------------------------------------------------------------- #
def refusal(title: str) -> Optional[str]:
    """Why an automatic relaunch of ``title`` must wait (the guard owns its
    start), or None. A person's Start goes through :func:`person_retry`."""
    rec = _record(title)
    if rec is None:
        return None
    if rec["state"] == GAVE_UP:
        return GAVE_UP_REFUSED
    if rec["state"] == RETRYING:
        return RETRYING_REFUSED
    return None


RETRYING_REFUSED = "couldn't start — trying again by itself"
GAVE_UP_REFUSED = "couldn't start — press Try again"


def person_retry(title: str) -> None:
    """A person pressed Start (Try again): the tries start over, now."""
    with _LOCK:
        rec = _RECORDS.get(title)
        if rec is None:
            return
        rec.update(state=LAUNCHING, tries=0, first_at=time.time(), next_at=None)


def _due(now: float) -> list:
    with _LOCK:
        due = [
            (t, dict(r))
            for t, r in _RECORDS.items()
            if r["state"] == RETRYING
            and t not in _INFLIGHT
            and (r.get("next_at") or 0) <= now
        ]
    due.sort(key=lambda x: x[1].get("next_at") or 0)
    return due


def _wait(title: str, now: float, delay: float, why: dict) -> None:
    """Push ``title``'s retry back ``delay`` seconds without spending a try,
    or give up once :data:`GIVE_UP_S` has passed since its first failure."""
    with _LOCK:
        r = _RECORDS.get(title)
        if r is None:
            return
        if now - r["first_at"] > GIVE_UP_S:
            give_up = True
        else:
            give_up = False
            r["next_at"] = now + delay
            r.update(why)
    if give_up:
        _give_up(title)


def auto_tick(srv=None, now: Optional[float] = None, start=None) -> list:
    """Relaunch at most ONE session whose retry is due (the earliest), as
    ``core.revive.auto_tick`` does: workers that failed together never
    relaunch together. A retry waits — without spending a try — while
    memory reads low or critical (being short of memory is the likely cause,
    and every relaunch costs a session's worth), and while its failing path
    still fails its probe; past :data:`GIVE_UP_S` it gives up. The launch
    runs on its own thread (``start`` replaces ``threading.Thread`` in
    tests). → the titles relaunched. Never raises."""
    now = time.time() if now is None else now
    launched = []
    try:
        due = _due(now)
        if due and _memory_short():
            for title, _rec in due:
                _wait(title, now, PROBE_RECHECK_S, {"waiting": "memory"})
            return launched
        for title, rec in due:
            path = ((rec.get("failure") or {}).get("path")) or ""
            if path:
                answer = probe(path, now=now)
                if answer is None or not answer.get("ok"):
                    why = {"waiting": "drive"}
                    if answer is not None:
                        why["probe"] = {
                            "state": answer.get("state"),
                            "detail": answer.get("detail"),
                        }
                    _wait(
                        title,
                        now,
                        PROBE_RECHECK_S if answer is not None else 2.0,
                        why,
                    )
                    continue
            with _LOCK:
                r = _RECORDS.get(title)
                if r is None or r["state"] != RETRYING:
                    continue
                r["tries"] = int(r.get("tries") or 0) + 1
                r["state"] = LAUNCHING
                r["next_at"] = None
                r.pop("waiting", None)
                _INFLIGHT.add(title)
            launched.append(title)
            run = start or _start_thread
            run(_retry_one, srv, title)
            break  # one relaunch per tick
    except Exception as err:  # noqa: BLE001
        _info("start guard: tick failed: %v", err)
    return launched


def _start_thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name="start-retry").start()


def _give_up(title: str) -> None:
    with _LOCK:
        rec = _RECORDS.get(title)
        if rec is None:
            return
        rec["state"] = GAVE_UP
        rec["next_at"] = None
        snapshot = dict(rec)
    _info("start guard %s: gave up — its failing file still can't be read", title)
    _raise_todo(title, snapshot)


def _drop(title: str) -> None:
    with _LOCK:
        _RECORDS.pop(title, None)
    _close_todo(title)


def _retry_one(srv, title: str) -> None:
    """One retry launch: close what the failed launch left (its launcher's
    shell, the CLI's error dialog), then relaunch through the one relaunch
    path, which re-delivers a pending seed. Nothing is launched for a session
    deleted meanwhile (:func:`forget` clears the in-flight mark). A retry that
    could not be launched leaves the session to core.revive (the record goes,
    never stuck "Trying again"). Blocking (its own thread)."""
    if srv is None:
        from backend.web import server as srv  # noqa: PLW0127
    try:
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            forget(title)
            return
        name = _tmux_name(title)
        live = srv._live_session_name(name)
        if live is not None:
            srv._kill_named_session(live)
        with _LOCK:
            gone = title not in _INFLIGHT or title not in _RECORDS
        if gone or srv.ENGINE.instances.get(title) is not inst:
            return
        _name, err = srv._ensure_agent_session(inst, title, start_retry=True)
        if err is not None:
            _info("start guard %s: retry not launched: %s", title, err)
            _drop(title)
    except Exception as err:  # noqa: BLE001
        _info("start guard %s: retry failed: %v", title, err)
        _drop(title)
    finally:
        with _LOCK:
            _INFLIGHT.discard(title)


# --------------------------------------------------------------------------- #
# The launch gate's hold
# --------------------------------------------------------------------------- #
def drive_hold(now: Optional[float] = None) -> Optional[str]:
    """Why automatic starts should wait a moment, or None: a retryable start
    failure named a path in the last :data:`HOLD_WINDOW_S` seconds and the
    newest probe of that path still fails (a probe is started when none is
    fresh). Never blocks, never raises."""
    now = time.time() if now is None else now
    try:
        with _LOCK:
            recent = [p for p, at in _SEEN.items() if now - at < HOLD_WINDOW_S]
        for path in recent:
            answer = probe(path, now=now)
            if answer is not None and answer.get("ok"):
                continue
            if _sf.windows_drive(path):
                return "the Windows drive isn't answering inside WSL (%s)" % path
            return "the drive holding %s isn't answering" % path
    except Exception:  # noqa: BLE001
        return None
    return None


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #
def _failure(rec: dict):
    f = rec.get("failure") or {}
    return _sf.StartFailure(
        cause=str(f.get("cause") or _sf.OTHER),
        retry=bool(f.get("retry")),
        errno=str(f.get("errno") or ""),
        path=str(f.get("path") or ""),
        kind=str(f.get("kind") or ""),
        excerpt=str(f.get("excerpt") or ""),
    )


def _memory_short() -> bool:
    try:
        from backend import memory_pressure

        return memory_pressure.level() in ("low", "critical")
    except Exception:  # noqa: BLE001
        return False


MEMORY_SENTENCE = (
    "The machine is almost out of memory, which is the likely cause: close "
    "programs or sessions you don't need."
)


def row_state(title: str, now: Optional[float] = None) -> Optional[dict]:
    """The row's ``agent_start``, or None: ``{"state": "retrying"|"gave_up",
    "text", "detail", "cause", "retry", "errno", "path", "tries",
    "max_tries", "next_at", "memory"}``."""
    rec = _record(title)
    if rec is None or not rec.get("failure"):
        return None
    f = _failure(rec)
    memory = f.cause == _sf.IO_ERROR and _memory_short()
    gave_up = rec["state"] == GAVE_UP
    text = "Couldn't start: %s." % _sf.short_reason(f)
    if not gave_up:
        text += " Trying again…"
    detail = _sf.meaning(f)
    if gave_up:
        detail += " " + _sf.fix(f)
    if memory:
        detail += " " + MEMORY_SENTENCE
    return {
        "state": GAVE_UP if gave_up else RETRYING,
        "text": text,
        "detail": detail,
        "cause": f.cause,
        "retry": f.retry,
        "errno": f.errno,
        "path": f.path,
        "tries": int(rec.get("tries") or 0),
        "max_tries": MAX_TRIES,
        "next_at": rec.get("next_at"),
        "memory": memory,
    }


def _agent_name(program: str) -> str:
    word = (program or "").strip().split()[0] if (program or "").strip() else ""
    base = os.path.basename(word)
    return {
        "claude": "Claude Code",
        "codex": "Codex",
        "aider": "aider",
        "opencode": "opencode",
    }.get(base, base or "The agent")


def _drive_sentence(f) -> str:
    """For a failure on a Windows drive under WSL: what MindFlock did about
    the mount, or the one command that lets it (``""`` otherwise)."""
    try:
        if f.cause != _sf.IO_ERROR or not wsl_drvfs.applies():
            return ""
        letter = wsl_drvfs.drive_of(f.path) or _sf.windows_drive(f.path).lower()
        return wsl_drvfs.repair_sentence(wsl_drvfs.last(letter))
    except Exception:  # noqa: BLE001
        return ""


def todo_item(title: str, rec: dict) -> dict:
    """The needs-you To-do for a session that couldn't start."""
    f = _failure(rec)
    agent = _agent_name(rec.get("program") or "")
    tries = int(rec.get("tries") or 0)
    parts = [
        "%s couldn't start in %s. %s" % (agent, title, _sf.meaning(f)),
        _drive_sentence(f) or _sf.fix(f),
    ]
    if f.cause == _sf.IO_ERROR and _memory_short():
        parts.append(MEMORY_SENTENCE)
    if f.retry:
        parts.append(
            "MindFlock tried again %d time%s by itself."
            % (tries, "" if tries == 1 else "s")
            if tries
            else "MindFlock stopped trying: the file still can't be read."
        )
    parts.append(
        "Its task is kept and goes to the agent once it starts. Press **Start** "
        "on its card to try again."
    )
    if f.excerpt:
        parts.append("What it said:\n\n```\n%s\n```" % f.excerpt)
    return {
        "text": "%s couldn't start: %s" % (title, _sf.short_reason(f)),
        "details": "\n\n".join(parts),
        "kind": "needs_you",
        "session": str(title),
        "source": "restore",
        "key": TODO_KEY + str(title),
    }


def _raise_todo(title: str, rec: dict) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        _todos.add_items([todo_item(title, rec)])
    except Exception as err:  # noqa: BLE001
        _info("start guard %s: could not raise its To-do: %v", title, err)


def _close_todo(title: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        for item in _todos.list_items():
            if (
                isinstance(item, dict)
                and not item.get("done")
                and item.get("key") == TODO_KEY + str(title)
            ):
                _todos.patch_item(item["id"], {"done": True})
    except Exception:  # noqa: BLE001
        pass
