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

import os
import threading
import time
from typing import Dict, Optional, Tuple

from backend import log, providers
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


def _evidence_at(srv, name: str) -> Optional[float]:
    """When ``name``'s current incarnation began, for a launch this server
    did not note (another process launched it — the ticket pipeline — or it
    predates a restart): its live pane's creation time, else when its exit
    screen was saved. None = no evidence."""
    try:
        live = srv._live_session_name(name)
        if live is not None:
            created = srv._pane_meta(live)[1]
            return float(created) if created else None
    except Exception:  # noqa: BLE001
        return None
    from backend.web.core import terminal

    try:
        return terminal._exit_screen_path(name).stat().st_mtime
    except OSError:
        return None


def _young(srv, name: str, now: float) -> bool:
    """Whether ``name``'s newest launch may still fail to START: not proven
    started, and begun less than :data:`START_WINDOW_S` ago. A launch this
    server did not note is judged by :func:`_evidence_at` — never by an old
    screen alone (a week-old failure is no reason to relaunch at boot)."""
    with _LOCK:
        if name in _STARTED:
            return False
        at = _LAUNCHED.get(name)
    if at is None:
        at = _evidence_at(srv, name)
    return at is not None and now - at < START_WINDOW_S


# --------------------------------------------------------------------------- #
# Pending seeds: the first prompt, until the agent is proven started
# --------------------------------------------------------------------------- #
_SEEDS_FILE = "start_seeds.json"
_SEEDS_LOCK = threading.Lock()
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


def _load_seeds() -> dict:
    global _SEED_TITLES
    data = read_json(seeds_path(), {}, expect=dict)
    _SEED_TITLES = set(data)
    return data


def _save_seeds(data: dict) -> None:
    global _SEED_TITLES
    atomic_write_json(seeds_path(), data, prefix=".seeds.")
    _SEED_TITLES = set(data)
    try:
        os.chmod(seeds_path(), 0o600)
    except OSError:
        pass


def note_seed(title: str, prompt: str) -> None:
    """``title``'s first launch carries ``prompt`` as its seed (a CLI
    argument, or the provisioned launcher's ``.mindflock_prompt.md``): keep
    it until the agent is proven started. Never raises."""
    if not prompt:
        return
    try:
        with _SEEDS_LOCK:
            data = _load_seeds()
            data[str(title)] = {"prompt": prompt, "at": time.time()}
            _save_seeds(data)
    except Exception as err:  # noqa: BLE001
        _info("start guard: could not keep %s's first prompt: %v", title, err)


def pending_seed(title: str) -> str:
    """The first prompt ``title``'s agent has not been proven to have
    received, or ``""``. Never raises."""
    try:
        with _SEEDS_LOCK:
            rec = _load_seeds().get(str(title)) or {}
        return str(rec.get("prompt") or "")
    except Exception:  # noqa: BLE001
        return ""


def _seeds_mtime() -> Optional[float]:
    try:
        return os.stat(seeds_path()).st_mtime
    except OSError:
        return None


def has_seed(title: str) -> bool:
    """Whether ``title`` has a pending seed (one ``stat`` per call; the file
    is read again only when it changed)."""
    global _SEED_MTIME
    try:
        with _SEEDS_LOCK:
            mtime = _seeds_mtime()
            if _SEED_TITLES is None or mtime != _SEED_MTIME:
                _load_seeds()
                _SEED_MTIME = mtime
            return str(title) in (_SEED_TITLES or ())
    except Exception:  # noqa: BLE001
        return False


def clear_seed(title: str) -> None:
    try:
        with _SEEDS_LOCK:
            data = _load_seeds()
            if data.pop(str(title), None) is not None:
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
    with _SEEDS_LOCK:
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
    "detail"}``), else None — and a probe is started on a thread (one per
    path at a time) for a later call to read. Never blocks."""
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
def _screen(srv, name: str, activity: str) -> Tuple[Optional[str], bool]:
    """``(text, final)`` for a young launch read ``activity``: the live pane
    when its tmux is up (a launcher's shell, an error dialog), else the screen
    the launch wrapper saved at a non-zero exit. ``final`` False = no text
    yet but some may come (the wrapper writes it just after the marker)."""
    live = None
    try:
        live = srv._live_session_name(name)
    except Exception:  # noqa: BLE001
        live = None
    if live is not None:
        try:
            from backend.web.core import agent_io

            text, _err = agent_io.capture_screen(live, back=120)
        except Exception:  # noqa: BLE001
            text = None
        return text, True
    if activity != "offline":
        return None, True
    from backend.web.core import terminal

    text = terminal._read_exit_screen(name)
    if text is not None:
        return text, True
    code = terminal._read_exit_marker(name)
    if code is None or code == 0:
        return None, True
    try:
        age = time.time() - terminal._exit_marker_path(name).stat().st_mtime
    except OSError:
        return None, True
    return None, age > SCREEN_WAIT_S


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
    one To-do say it)."""
    return owns(title)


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


def _started(title: str, name: str, activity: str, now: float) -> None:
    """A live reading of ``name``. It proves the launch started — its seed
    was delivered, and any record is over — when it reads working, or idle
    / limit at least :data:`IDLE_PROOF_S` after a launch this server noted
    (a launch it did not note: at once)."""
    with _LOCK:
        if name in _STARTED and title not in _RECORDS:
            return
        at = _LAUNCHED.get(name)
        if activity != "working" and at is not None and now - at < IDLE_PROOF_S:
            return
        _STARTED.add(name)
        had = _RECORDS.pop(title, None)
        _INFLIGHT.discard(title)
    if has_seed(title):
        clear_seed(title)
    if had is not None:
        _info("start guard %s: started", title)
        _close_todo(title)


def observe(srv, title: str, inst, activity: str, now: Optional[float] = None) -> bool:
    """Report one session's activity reading (the instances tick, per row,
    BEFORE ``core.revive.observe``). True when the guard owns this reading —
    the caller then leaves the death to it. Blocking only for a young launch
    read offline / clarify (a file read or one capture). Never raises."""
    now = time.time() if now is None else now
    try:
        name = _tmux_name(title)
        if activity in ("working", "idle", "limit"):
            _started(title, name, activity, now)
            return False
        if activity not in ("offline", "clarify"):
            return owns(title)
        with _LOCK:
            inflight = title in _INFLIGHT
        if inflight:
            return True  # its retry launch is on its way
        if not _young(srv, name, now):
            return owns(title) and activity == "offline"
        program = getattr(inst, "Program", "") or ""
        provider = providers.resolve(program)
        if not provider.start_failure_patterns():
            return owns(title)
        text, final = _screen(srv, name, activity)
        if text is None:
            if not final:
                return True  # its exit screen is still being written
            return _drop_unless_waiting(title, activity)
        failure = provider.start_failure(text)
        if failure is None:
            return _drop_unless_waiting(title, activity)
        _judge(title, name, program, failure, now)
        return True
    except Exception:  # noqa: BLE001 — a reading must never break the tick
        return owns(title)


def _drop_unless_waiting(title: str, activity: str) -> bool:
    """A young launch with no start failure on screen: a record whose retry
    launch ended some other way is over (core.revive judges that death)."""
    with _LOCK:
        rec = _RECORDS.get(title)
        if rec is None:
            return False
        if rec["state"] == LAUNCHING and activity == "offline":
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
GAVE_UP_REFUSED = "couldn't start — press Start to try again"


def person_retry(title: str) -> None:
    """A person pressed Start (Try again): the tries start over, now."""
    with _LOCK:
        rec = _RECORDS.get(title)
        if rec is None:
            return
        rec.update(state=LAUNCHING, tries=0, first_at=time.time(), next_at=None)


def _due(now: float) -> list:
    with _LOCK:
        return [
            (t, dict(r))
            for t, r in _RECORDS.items()
            if r["state"] == RETRYING
            and t not in _INFLIGHT
            and (r.get("next_at") or 0) <= now
        ]


def auto_tick(srv=None, now: Optional[float] = None, start=None) -> list:
    """Relaunch each session whose retry is due and whose failing path now
    answers its probe; push back (without spending a try) one whose path
    still fails, and give up past :data:`GIVE_UP_S`. The launches run on
    their own threads (``start`` replaces ``threading.Thread`` in tests).
    → the titles relaunched. Never raises."""
    now = time.time() if now is None else now
    launched = []
    try:
        for title, rec in _due(now):
            path = ((rec.get("failure") or {}).get("path")) or ""
            if path:
                answer = probe(path, now=now)
                if answer is None or not answer.get("ok"):
                    if now - rec["first_at"] > GIVE_UP_S:
                        _give_up(title)
                    else:
                        with _LOCK:
                            r = _RECORDS.get(title)
                            if r is not None:
                                r["next_at"] = now + (
                                    PROBE_RECHECK_S if answer is not None else 2.0
                                )
                                if answer is not None:
                                    r["probe"] = {
                                        "state": answer.get("state"),
                                        "detail": answer.get("detail"),
                                    }
                    continue
            with _LOCK:
                r = _RECORDS.get(title)
                if r is None or r["state"] != RETRYING:
                    continue
                r["tries"] = int(r.get("tries") or 0) + 1
                r["state"] = LAUNCHING
                r["next_at"] = None
                _INFLIGHT.add(title)
            launched.append(title)
            run = start or _start_thread
            run(_retry_one, srv, title)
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


def _retry_one(srv, title: str) -> None:
    """One retry launch: close what the failed launch left (its launcher's
    shell, the CLI's error dialog), then relaunch through the one relaunch
    path, which re-delivers a pending seed. Blocking (its own thread)."""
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
        _name, err = srv._ensure_agent_session(inst, title, start_retry=True)
        if err is not None:
            _info("start guard %s: retry not launched: %s", title, err)
            with _LOCK:
                _RECORDS.pop(title, None)
            _close_todo(title)
    except Exception as err:  # noqa: BLE001
        _info("start guard %s: retry failed: %v", title, err)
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


def todo_item(title: str, rec: dict) -> dict:
    """The needs-you To-do for a session that couldn't start."""
    f = _failure(rec)
    agent = _agent_name(rec.get("program") or "")
    tries = int(rec.get("tries") or 0)
    parts = [
        "%s couldn't start in %s. %s" % (agent, title, _sf.meaning(f)),
        _sf.fix(f),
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
