"""Held offline: a session whose agent died stays down until a person starts it.

After a crash (a WSL restart under memory pressure, the OOM killer taking an
agent) every way MindFlock used to bring an agent back by itself — the boot
revive sweep, the auto-revive of a killed agent, a pane attaching, a queued
prompt — refilled the memory that had just run out, and the machine went down
again. So, while ``general.revive_on_start`` is off (the default), a session
whose agent DIED is **held**: nothing starts it but a person's explicit Start.

* **When** — at server start, a session whose persisted state says its agent
  was running but whose agent tmux is gone AND whose stop looks like a crash
  (:func:`backend.web.core.revive.hold_on_boot`): its exit marker says the
  OOM killer took it or it crashed, or the memory history the previous run
  wrote ends in distress (:func:`backend.web.core.revive.stop_evidence` —
  an abrupt WSL/VM death under memory pressure leaves no marker, just like a
  laptop being switched off). Every other such session — the computer was
  simply turned off or restarted — comes back ASLEEP instead
  (:mod:`backend.web.core.sleep`, reason ``shutdown``): no hold, no bell,
  and opening it wakes it. While the server runs: an agent it saw running
  that dies uncleanly (:func:`backend.web.core.revive.observe`). A clean
  quit, a pause and a sleep are never held.
* **What it does** — :func:`backend.web.core.agent_sessions.
  _ensure_agent_session` refuses a held session with ``HELD_REFUSED`` (the
  terminal socket closes 4424, ``/send`` queues the prompt and answers 409
  ``{"held": true}``, the queue drain keeps its items), and the sweeps skip it.
* **Release** — ``POST /api/instances/{title}/revive`` and ``POST
  /api/server/revive-all`` (the person's Start / Start all), removing or
  closing the session, pausing it, moving it, and seeing its agent alive again
  (something outside MindFlock started it).

The records live in ``<config dir>/held.json`` (``title -> {since, reason}``),
so a hold survives the next crash. ``MINDFLOCK_HELD_FILE`` points it elsewhere
(the test suite does). Keyed by title like :mod:`backend.web.core.sleep`.
Two servers on one config dir share the file (:class:`title_store.SharedMap`):
each sees the other's holds without a restart and never drops them on save.

A hold outranks a sleep: a title is never both held and asleep. :func:`hold`
drops the sleep record, and ``core.sleep`` drops any it finds on a held title
(the pair two servers' lost updates used to leave on disk).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Dict, Iterable, Optional

from backend import config
from backend.web.core import title_store

#: Why a session is held (the record's ``reason``; the row's ``held_reason``).
REASON_RESTART = "the server restarted"
REASON_KILLED = "out of memory (killed)"
REASON_CRASH = "the agent crashed"
#: A boot found it down and its exit marker says nothing about why. (Since
#: boot-sleep a boot never holds with it — such a session is put to sleep, or
#: held with :data:`REASON_MEMORY_STOP` — but holds on disk still carry it.)
REASON_NOT_RUNNING = "it was not running when the server started"
#: A boot found it down with no exit marker to explain it, and the memory
#: history the previous run wrote ends in distress (low/critical, OOM kills):
#: the machine most likely went down for want of memory.
REASON_MEMORY_STOP = "memory was running out when it stopped"
#: An AUTOMATIC restore of it (the revive sweep after a restart — spawn
#: intent ``restore``, core.spawn_intent) was refused by the launch gate: the
#: queue of starts waiting for memory was full. Never dropped silently: it is
#: held with its resume command, and only a person's Start brings it back.
REASON_RESTORE_REFUSED = (
    "its automatic restore was refused (too many starts waiting for memory)"
)
REASONS = (
    REASON_RESTART,
    REASON_KILLED,
    REASON_CRASH,
    REASON_NOT_RUNNING,
    REASON_MEMORY_STOP,
    REASON_RESTORE_REFUSED,
)

_LOCK = threading.Lock()


def _path() -> str:
    env = os.environ.get("MINDFLOCK_HELD_FILE", "")
    if env:
        return env
    return os.path.join(config.GetConfigDir(), "held.json")


def _clean(d: dict) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for k, v in (d or {}).items():
        if not isinstance(v, dict):
            continue
        try:
            since = float(v.get("since") or 0.0)
        except (TypeError, ValueError):
            continue
        reason = str(v.get("reason") or "")
        rec = {
            "since": since,
            "reason": reason if reason in REASONS else REASON_CRASH,
        }
        # Optional (a refused automatic restore): the session's own resume
        # command and who the refused start was for.
        for extra in ("resume", "intent"):
            val = v.get(extra)
            if isinstance(val, str) and val:
                rec[extra] = val[:500]
        out[str(k)] = rec
    return out


#: The records, shared with every other server on this config dir
#: (:class:`title_store.SharedMap`: re-read when the file changes, saved
#: read-merge-write under ``held.json.lock``, so one server's save never
#: drops another's hold).
_STORE = title_store.SharedMap(_path, _clean, "held sessions")


def _load() -> Dict[str, dict]:
    return _STORE.data()


def _persist() -> None:
    _STORE.persist()


def _sleep_yields(title: str) -> None:
    """A hold outranks a sleep (the agent is down and stays down until a
    person's Start): drop ``title``'s sleep record, if any, so the pair —
    "Sleeping, opening it wakes it" over a wake that is refused — never
    stands. Called outside :data:`_LOCK`: ``core.sleep`` reads the holds
    under its own lock, never the other way round."""
    try:
        from backend.web.core import sleep as _sleep

        _sleep.reconcile([title])
    except Exception:  # noqa: BLE001
        pass


def hold(title: str, reason: str, *, resume: str = "", intent: str = "") -> bool:
    """Hold ``title`` offline. A session already held keeps its first record
    (when and why it went down); a sleep record it had is dropped (a hold
    outranks a sleep). ``resume`` (the session's resume command) and
    ``intent`` (core.spawn_intent: who the refused start was for) ride along
    when given. True when this call made the hold. Never raises."""
    if reason not in REASONS:
        reason = REASON_CRASH
    try:
        with _LOCK, _STORE.transaction() as recs:
            made = str(title) not in recs
            if made:
                rec = {"since": time.time(), "reason": reason}
                if resume:
                    rec["resume"] = str(resume)[:500]
                if intent:
                    rec["intent"] = str(intent)
                recs[str(title)] = rec
    except Exception:  # noqa: BLE001
        return False
    _sleep_yields(str(title))
    return made


def release(title: str) -> bool:
    """Drop ``title``'s hold (missing is fine). True when there was one.
    Never raises."""
    try:
        t = str(title or "")
        with _LOCK:
            if t not in _load():
                return False
            with _STORE.transaction() as recs:
                rec = recs.pop(t, None)
    except Exception:  # noqa: BLE001
        return False
    if rec is not None and rec.get("reason") == REASON_RESTORE_REFUSED:
        _close_restore_todo(t)
    return rec is not None


def rename(old: str, new: str) -> None:
    """Move ``old``'s hold to ``new`` (``core.rename_stores`` calls this)."""
    with _LOCK:
        if str(old) not in _load():
            return
        with _STORE.transaction() as recs:
            if str(old) in recs:
                recs[str(new)] = recs.pop(str(old))


def info(title: str) -> Optional[dict]:
    """``{"since", "reason"}`` while ``title`` is held, else None. Never
    raises — a row must never fail to build over this."""
    try:
        with _LOCK:
            rec = _load().get(str(title or ""))
            return dict(rec) if rec else None
    except Exception:  # noqa: BLE001
        return None


def is_held(title: str) -> bool:
    """Whether ``title`` is held offline. A dict read."""
    return info(title) is not None


def held() -> Dict[str, dict]:
    """Every hold: ``{title: {"since": epoch, "reason": str}}`` (a copy)."""
    try:
        with _LOCK:
            return {t: dict(r) for t, r in _load().items()}
    except Exception:  # noqa: BLE001
        return {}


def release_all() -> int:
    """Drop every hold (``general.revive_on_start`` on: nothing is held).
    Returns how many there were."""
    try:
        with _LOCK:
            if not _load():
                return 0
            with _STORE.transaction() as recs:
                n = len(recs)
                recs.clear()
        return n
    except Exception:  # noqa: BLE001
        return 0


def row_fields(title: str) -> dict:
    """The instance row's hold fields: ``{"held_offline": True, "held_since",
    "held_reason"}`` while held, else ``{}`` (omitted)."""
    rec = info(title)
    if rec is None:
        return {}
    out = {
        "held_offline": True,
        "held_since": rec["since"],
        "held_reason": rec["reason"],
    }
    if rec.get("resume"):
        # A refused automatic restore: how to bring it back by hand.
        out["held_resume"] = rec["resume"]
    return out


def drop(title: str) -> None:
    """Forget a removed session: titles are reused, and a namesake must not
    come back held."""
    release(title)


def prune(live_titles: Iterable[str]) -> None:
    """Drop the holds of sessions no longer in the engine — nor in the shared
    ``state.json``: a session another server on this config dir just created
    or renamed reaches this server's engine only on its next state sync."""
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


def notice_text(n: int) -> str:
    """The one boot notice: ``N sessions stayed offline after the restart —
    press Start on the ones you need.``"""
    return "%d %s offline after the restart — press Start on the ones you need." % (
        n,
        "session stayed" if n == 1 else "sessions stayed",
    )


def resume_command(inst) -> str:
    """The command that resumes ``inst``'s agent conversation by hand, in its
    own folder: ``cd <worktree> && <program> <resume flag>`` from its
    provider's launch vocabulary (``LauncherSpec.resume_flag``; Claude's
    ``--continue``). "" when it can't be told. Never raises."""
    try:
        import shlex

        from backend import providers

        wt = inst.GetWorktreePath() or ""
        program = (getattr(inst, "Program", "") or "").strip()
        if not wt or not program:
            return ""
        spec = providers.resolve(program).launcher_spec()
        cmd = (getattr(spec, "command", "") or "").strip() or program
        flag = (getattr(spec, "resume_flag", "") or "").strip()
        return "cd %s && %s%s" % (shlex.quote(wt), cmd, (" " + flag) if flag else "")
    except Exception:  # noqa: BLE001
        return ""


def hold_refused_restore(title: str, intent: str = "restore") -> bool:
    """Hold ``title`` offline because its automatic restore was refused
    (:data:`REASON_RESTORE_REFUSED`), with its resume command, so it is
    never silently dropped. True when this call made the hold. Never
    raises."""
    resume = ""
    try:
        from backend.web.core.engine import get_engine

        inst = get_engine().instances.get(title)
        if inst is not None:
            resume = resume_command(inst)
    except Exception:  # noqa: BLE001
        pass
    made = hold(title, REASON_RESTORE_REFUSED, resume=resume, intent=intent)
    _raise_restore_todo(title, resume)
    return made


#: The To-do key of a refused automatic restore (one open item per session:
#: a second refusal updates it, core To-do dedupe by ``key``).
RESTORE_TODO_KEY = "restore-refused:"


def _raise_restore_todo(title: str, resume: str) -> None:
    """ONE To-do per session whose automatic restore was refused, naming it
    and how to bring it back. Never raises (the hold above still stands)."""
    try:
        from backend.web.addons.todo import store as _todos

        how = (
            "Press Start on its card (or Start all), or resume it by hand:"
            "\n\n```\n%s\n```" % resume
            if resume
            else "Press Start on its card (or Start all)."
        )
        _todos.add_items(
            [
                {
                    "text": "Start %s: its automatic restore was refused" % title,
                    "details": (
                        "After the restart too many starts were waiting for "
                        "memory, so MindFlock left %s offline rather than drop "
                        "it. Nothing restarts it by itself. %s" % (title, how)
                    ),
                    "kind": "needs_you",
                    "session": str(title),
                    "source": "restore",
                    "key": RESTORE_TODO_KEY + str(title),
                }
            ]
        )
    except Exception:  # noqa: BLE001
        pass


def _close_restore_todo(title: str) -> None:
    """Check off the session's refused-restore To-do (it came back, or went)."""
    try:
        from backend.web.addons.todo import store as _todos

        for item in _todos.list_items():
            if (
                isinstance(item, dict)
                and not item.get("done")
                and item.get("key") == RESTORE_TODO_KEY + str(title)
            ):
                _todos.patch_item(item["id"], {"done": True})
    except Exception:  # noqa: BLE001
        pass
