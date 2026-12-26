"""Turn guard: a RUNNING agent whose turns end on an error outside its task
is noticed at the first one, the cause repaired when MindFlock can, the
agent told to carry on, and a person asked at once when it cannot.

**Why.** The start guard (:mod:`backend.web.core.start_guard`) covers a
launch that fails: the first two minutes. On 2026-12-22 a Windows drive
mount went dead under WSL while an agent that had run for days was in the
middle of its work. Its CLI reads a policy file on that drive on every turn,
so every turn from then on ended at once with "API Error: Unable to read
managed policy settings …". The session read idle, nothing looked wrong on
its row, and it stayed silent for seventeen hours.

**Detect** (:func:`observe`, the instances tick, per row). The row already
says when the session's last turn ended on an error the CLI reported itself
(``turn_failure``). For such a row the provider is asked whether the cause
is outside the task (``BaseProvider.turn_fault``: its declared
``turn_fault_patterns``, matched against what the turn said). Nothing
CLI-specific lives here, and nothing is read for a row with no failure.

**Repair, then continue** (:func:`_handle`, on its own thread). Under WSL
the Windows drives are checked and a dead mount is replaced
(:func:`backend.wsl_drvfs.ensure`). Then the file the CLI named is probed
(the CLI's declared ``start_paths`` when it named none). When it answers,
the agent is told to carry on: one fixed prompt at the front of its queue
(``send_outcome.CONTINUE_AFTER_FAULT``), typed when it is idle at its
prompt.

**Ask a person, at once**, when the drive could not be repaired or the file
still cannot be read: ONE needs-you To-do (key ``turn-fault:<title>``) says
which file, what that means, what MindFlock did and what to do. It closes by
itself when a turn ends well. While it is open the file is probed again
every :data:`RECHECK_S`; once it answers the agent is told to carry on, so a
drive fixed overnight does not leave the agent waiting for someone to
notice.

**Never loop.** At most :data:`MAX_CONTINUES` continues are sent per session
in any :data:`WINDOW_S`. A turn that fails the same way after the last of
them goes to the person, and nothing more is sent until a turn ends well. A
continue that is not taken within :data:`UNDELIVERED_S` goes to the person
too.

State is in memory: after a restart the next reading of a still-current
failure starts over, with a fresh budget.
"""

from __future__ import annotations

import threading
import time
from typing import Dict, List, Optional

from backend import log, providers, wsl_drvfs
from backend.providers import start_failures as _sf

#: Continues sent per session in any :data:`WINDOW_S`, at most.
MAX_CONTINUES = 3
WINDOW_S = 3600.0
#: A file that could not be read is probed again this often while the
#: person is being asked.
RECHECK_S = 60.0
#: A continue still waiting in the queue this long after it was put there
#: (the agent still stopped on the same failed turn) goes to a person.
UNDELIVERED_S = 600.0
#: The probe of the failing file.
PROBE_TIMEOUT_S = 3.0

HANDLING = "handling"
CONTINUED = "continued"
ASKED = "asked"

#: The To-do key of a session whose turns fail for a reason outside its task.
TODO_KEY = "turn-fault:"

_LOCK = threading.RLock()
#: title -> {"ts", "state", "failure", "program", "sent": [epochs], "why",
#: "checked_at", "drive"}.
_RECORDS: Dict[str, dict] = {}
#: titles with a handler on its thread.
_INFLIGHT: set = set()


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        logger.Printf(fmt, *args)


def _reset_for_tests() -> None:
    with _LOCK:
        _RECORDS.clear()
        _INFLIGHT.clear()


def _tmux_name(title: str) -> str:
    from backend.session import tmux

    return tmux.to_mindflock_tmux_name(title)


def _start_thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name="turn-guard").start()


# --------------------------------------------------------------------------- #
# Detect
# --------------------------------------------------------------------------- #
def observe(
    srv,
    title: str,
    inst,
    activity: str,
    turn_failure: Optional[dict] = None,
    now: Optional[float] = None,
    start=None,
) -> None:
    """Report one row's reading (the instances tick). ``turn_failure`` is the
    row's own field: None for almost every row, and then nothing is read.
    The work runs on its own thread (``start`` replaces it in tests). Never
    raises."""
    now = time.time() if now is None else now
    try:
        with _LOCK:
            rec = dict(_RECORDS.get(title) or {}) or None
        failed = isinstance(turn_failure, dict) and turn_failure.get("kind") == "error"
        if not failed and rec is None:
            return
        name = _tmux_name(title)
        program = getattr(inst, "Program", "") or ""
        fault = providers.resolve(program).turn_fault(name) if failed else None
        if fault is not None:
            failure, ts = fault[0].to_dict(), fault[1]
        elif rec is None:
            return
        elif failed:
            _over(title)  # it failed another way: not ours to tell
            return
        elif activity not in ("idle", "limit"):
            return  # a turn is running: its end says which way this goes
        elif _moved_on(name, rec):
            _over(title)  # its newest turn ended without the fault
            return
        elif rec.get("state") != ASKED:
            return
        else:
            # Still stopped where it failed; the failure is only too old to
            # be read as current. The person is still asked, the file still
            # looked at.
            failure, ts = rec.get("failure") or {}, rec.get("ts")
        with _LOCK:
            rec = _RECORDS.get(title)
            if title in _INFLIGHT:
                return
            if rec is not None and rec.get("ts") == ts:
                state = rec.get("state")
                if state == CONTINUED:
                    # Told to carry on, and still stopped on the same turn:
                    # the continue waits in its queue. Past UNDELIVERED_S a
                    # person is asked (once).
                    last = max(rec.get("sent") or [now])
                    if now - last < UNDELIVERED_S:
                        return
                elif state != ASKED:
                    return
                # While a person is asked, the file is looked at again now
                # and then.
                elif now - float(rec.get("checked_at") or 0) < RECHECK_S:
                    return
            if rec is None:
                rec = {"sent": []}
                _RECORDS[title] = rec
            if rec.get("ts") != ts and rec.get("state") != ASKED:
                rec["state"] = HANDLING
            rec.update(ts=ts, failure=failure, program=program, checked_at=now)
            _INFLIGHT.add(title)
        (start or _start_thread)(_handle, srv, title, now)
    except Exception as err:  # noqa: BLE001 — a reading never breaks the tick
        _info("turn guard %s: %v", title, err)


def _moved_on(name: str, rec: dict) -> bool:
    """Whether the session's hooks reported anything after the failed turn
    on record (a prompt taken, a turn ended): it is no longer stopped where
    it failed. No marker, or a stale one: nothing new."""
    try:
        from backend.providers import activity_markers

        entry = activity_markers.read_activity_marker_event(name)
        if entry is None:
            return False
        return time.time() - entry[1] > float(rec.get("ts") or 0) + 1.0
    except Exception:  # noqa: BLE001
        return False


def _over(title: str) -> None:
    with _LOCK:
        had = _RECORDS.pop(title, None)
        _INFLIGHT.discard(title)
    if had is not None:
        if had.get("state") == ASKED:
            _info("turn guard %s: its turns end well again", title)
        _close_todo(title)


# --------------------------------------------------------------------------- #
# Repair, then continue or ask
# --------------------------------------------------------------------------- #
def _paths(rec: dict) -> List[str]:
    """The file the CLI named, else the ones its provider says it reads."""
    path = str((rec.get("failure") or {}).get("path") or "")
    if path:
        return [path]
    try:
        return list(providers.resolve(rec.get("program") or "").start_paths())
    except Exception:  # noqa: BLE001
        return []


def _check(rec: dict) -> dict:
    """Repair what can be repaired and look at the file → ``{"ok": bool,
    "why": str, "path": str, "detail": str}``. ``why``: ``"drive"`` (a
    Windows drive is not answering and was not repaired), ``"file"`` (the
    file still cannot be read), ``""`` (nothing is known to be wrong).
    Blocking: a ``stat`` per drive and per file, plus a remount when one is
    needed."""
    paths = _paths(rec)
    try:
        if wsl_drvfs.applies():
            drives = wsl_drvfs.ensure(force=True)
            letters = {wsl_drvfs.drive_of(p) for p in paths} - {""}
            for d in drives:
                if d.state == wsl_drvfs.REMOUNTED:
                    _info("turn guard: %s stopped answering; remounted", d.mount)
                if not d.ok and (not letters or d.letter in letters):
                    return {
                        "ok": False,
                        "why": "drive",
                        "path": next(
                            (p for p in paths if wsl_drvfs.drive_of(p) == d.letter),
                            d.mount,
                        ),
                        "detail": d.detail,
                        "drive": d.letter,
                    }
    except Exception as err:  # noqa: BLE001
        _info("turn guard: drive check failed: %v", err)
    if paths:
        answers = _sf.probe_paths(paths, PROBE_TIMEOUT_S)
        for p in paths:
            state, detail = answers.get(p) or (_sf.PROBE_STALLED, "")
            if _sf.probe_failing(state, detail):
                return {"ok": False, "why": "file", "path": p, "detail": detail}
    return {"ok": True, "why": "", "path": paths[0] if paths else "", "detail": ""}


def _budget_left(rec: dict, now: float) -> bool:
    rec["sent"] = [t for t in rec.get("sent") or [] if now - t < WINDOW_S]
    return len(rec["sent"]) < MAX_CONTINUES


def _handle(srv, title: str, now: Optional[float] = None) -> None:
    """One failed turn: repair, then tell the agent to carry on, or ask a
    person. Blocking (its own thread). Never raises."""
    now = time.time() if now is None else now
    try:
        with _LOCK:
            rec = dict(_RECORDS.get(title) or {})
        if not rec:
            return
        if srv is None:
            from backend.web import server as srv  # noqa: PLW0127
        answer = _check(rec)
        with _LOCK:
            live = _RECORDS.get(title)
            if live is None or live.get("ts") != rec.get("ts"):
                return  # it moved on while we looked
            live["check"] = answer
            if not answer["ok"]:
                ask, why = True, answer["why"]
            elif live.get("state") == CONTINUED:
                ask, why = True, "undelivered"
            elif live.get("why") in ("again", "undelivered", "queue"):
                # Asked for a reason a readable file does not answer: nothing
                # more is sent until a turn ends well.
                ask, why = True, live["why"]
            elif not _budget_left(live, now):
                ask, why = True, "again"
            else:
                ask, why = False, ""
            if not ask:
                live["sent"].append(now)
                live["state"] = CONTINUED
                live.pop("why", None)
            else:
                first = live.get("state") != ASKED or live.get("why") != why
                live["state"] = ASKED
                live["why"] = why
            snapshot = dict(live)
        if ask:
            if first:
                _info(
                    "turn guard %s: its turns fail outside the task (%s); asked "
                    "a person",
                    title,
                    why,
                )
                _raise_todo(title, snapshot)
            return
        if _queue_continue(srv, title):
            _info(
                "turn guard %s: the file answers again; told it to carry on "
                "(%d of %d)",
                title,
                len(snapshot["sent"]),
                MAX_CONTINUES,
            )
            _close_todo(title)
        else:
            # Its queue is paused with prompts in it: a person decides.
            with _LOCK:
                live = _RECORDS.get(title)
                if live is not None:
                    if live["sent"]:
                        live["sent"].pop()
                    live["state"] = ASKED
                    live["why"] = "queue"
                    snapshot = dict(live)
            _raise_todo(title, snapshot)
    except Exception as err:  # noqa: BLE001
        _info("turn guard %s: %v", title, err)
    finally:
        with _LOCK:
            _INFLIGHT.discard(title)


def _queue_continue(srv, title: str) -> bool:
    """Put the continue at the FRONT of ``title``'s prompt queue (typed once
    the agent is idle at its prompt). False when a person paused a queue
    that holds prompts (enqueueing would switch it on and release them).
    One waiting already counts as queued. Never raises."""
    try:
        from backend.web.core import prompt_queue
        from backend.web.core.send_outcome import CONTINUE_AFTER_FAULT

        st = prompt_queue.get_state(title)
        if any(it.get("text") == CONTINUE_AFTER_FAULT for it in st["items"]):
            return True
        if st["items"] and not st["enabled"]:
            return False
        prompt_queue.enqueue(title, CONTINUE_AFTER_FAULT, index=0, carries=True)
    except Exception as err:  # noqa: BLE001
        _info("turn guard %s: could not queue the continue: %v", title, err)
        return False
    try:
        srv._emit_queue_changed(title)
    except Exception:  # noqa: BLE001
        pass
    return True


# --------------------------------------------------------------------------- #
# Housekeeping
# --------------------------------------------------------------------------- #
def prune(live_titles) -> None:
    """Drop what is kept for sessions no longer in the engine."""
    live = set(live_titles or ())
    with _LOCK:
        gone = [t for t in _RECORDS if t not in live]
    for t in gone:
        _over(t)


def forget(title: str) -> None:
    _over(title)


def rename(old: str, new: str) -> None:
    """Session ``old`` is now ``new``: its record moves, and a raised To-do
    is raised again under the new name."""
    with _LOCK:
        rec = _RECORDS.pop(old, None)
        if rec is not None:
            _RECORDS[new] = rec
        if old in _INFLIGHT:
            _INFLIGHT.discard(old)
            _INFLIGHT.add(new)
    if rec is not None and rec.get("state") == ASKED:
        _close_todo(old)
        _raise_todo(new, dict(rec))


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #
def _failure(rec: dict):
    f = dict(rec.get("failure") or {})
    check = rec.get("check") or {}
    # The file the check found unreadable, when the CLI named none.
    path = str(f.get("path") or check.get("path") or "")
    return _sf.StartFailure(
        cause=str(f.get("cause") or _sf.OTHER),
        retry=bool(f.get("retry")),
        errno=str(f.get("errno") or check.get("detail") or ""),
        path=path,
        kind=str(f.get("kind") or ""),
        excerpt=str(f.get("excerpt") or ""),
    )


def _agent_name(program: str) -> str:
    try:
        from backend.web.core import start_guard

        return start_guard._agent_name(program)
    except Exception:  # noqa: BLE001
        return "The agent"


def _drive_sentence(rec: dict, f) -> str:
    """What MindFlock did about the Windows drive, or the one command that
    lets it (``""`` off WSL or when the drive is fine)."""
    try:
        if not wsl_drvfs.applies():
            return ""
        letter = (
            str((rec.get("check") or {}).get("drive") or "")
            or wsl_drvfs.drive_of(f.path)
            or _sf.windows_drive(f.path).lower()
        )
        return wsl_drvfs.repair_sentence(wsl_drvfs.last(letter))
    except Exception:  # noqa: BLE001
        return ""


def row_state(title: str) -> Optional[dict]:
    """The row's ``turn_fault``, or None: ``{"state": "handling" |
    "continued" | "asked", "text", "detail", "cause", "errno", "path",
    "continues", "max_continues"}``."""
    with _LOCK:
        rec = dict(_RECORDS.get(title) or {})
    if not rec.get("failure"):
        return None
    f = _failure(rec)
    asked = rec.get("state") == ASKED
    text = "Stopped: %s." % _sf.short_reason(f)
    if not asked:
        text += " Fixing it…" if rec.get("state") == HANDLING else " Told to carry on."
    return {
        "state": rec.get("state"),
        "text": text,
        "detail": _sf.meaning(f) + ((" " + _sf.fix(f)) if asked else ""),
        "cause": f.cause,
        "errno": f.errno,
        "path": f.path,
        "continues": len(rec.get("sent") or []),
        "max_continues": MAX_CONTINUES,
    }


def todo_item(title: str, rec: dict) -> dict:
    """The needs-you To-do for a session whose turns fail for a reason
    outside its task."""
    f = _failure(rec)
    agent = _agent_name(rec.get("program") or "")
    why = str(rec.get("why") or "")
    sent = len(rec.get("sent") or [])
    parts = [
        "%s in %s stops at once on every turn, and its task is not the "
        "reason. %s" % (agent, title, _sf.meaning(f))
    ]
    if why == "again":
        parts.append(
            "The file can be read now, and MindFlock told the agent to carry "
            "on %d time%s in the last hour; it failed the same way each time, "
            "so MindFlock stopped asking it." % (sent, "" if sent == 1 else "s")
        )
        parts.append(
            "Open the session to see what it says. When it is fixed, send it "
            "`continue`."
        )
    elif why == "undelivered":
        parts.append(
            "The file can be read again and MindFlock queued a note telling "
            "the agent to carry on, but the note has not been taken. Open the "
            "session to see why, or send it `continue`."
        )
    elif why == "queue":
        parts.append(
            "The file can be read again, but this session's prompt queue is "
            "paused with prompts in it, so MindFlock did not tell the agent to "
            "carry on. Resume its queue, or send it `continue`."
        )
    else:
        parts.append(_drive_sentence(rec, f) or _sf.fix(f))
        parts.append(
            "Nothing is lost: the conversation is as it was. MindFlock checks "
            "the file again every minute and tells the agent to carry on once "
            "it can be read."
        )
    if f.excerpt:
        parts.append("What it said:\n\n```\n%s\n```" % f.excerpt)
    return {
        "text": "%s can't carry on: %s" % (title, _sf.short_reason(f)),
        "details": "\n\n".join(p for p in parts if p),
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
        _info("turn guard %s: could not raise its To-do: %v", title, err)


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


__all__ = [
    "ASKED",
    "CONTINUED",
    "HANDLING",
    "MAX_CONTINUES",
    "TODO_KEY",
    "forget",
    "observe",
    "prune",
    "rename",
    "row_state",
    "todo_item",
]
