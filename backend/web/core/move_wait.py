"""A move a person asked for, kept by the server until the session's next
pause, and "Never move this one" (T-188; SPEC §13.1.1, OD-66).

"To mac-mini at its next pause" is a promise the SERVER keeps, not the
browser window: Move to (the session menu, the tile chip, a drag, the
selection's Move to, the memory popover, the phone's ⋯ sheet) writes a
waiting move here — session, target, who asked, when — and this module
starts it when the session reaches its next pause. It survives a closed
window and a restart, and every window and the phone read the same line
from the session's row (``row["move"]``, :func:`row`).

The rules a waiting move keeps:

* **Only at a pause.** It starts only when :func:`placement_handoff.checks`
  passes (idle, not asking anything, nothing queued, no background job, the
  account not being switched, no text left typed in its box) AND nobody has
  typed into the session for :data:`TYPING_S`. Each of those refusals keeps
  it waiting (:data:`WAIT_CODES`); a refusal of any other kind ends it with
  one line saying why ("Couldn't move to mac-mini: it has a fence. Still
  here."). What couldn't be checked asks first (Move anyway), as before.
* **Never in two places, never lost.** The move itself is the server's safe
  handoff (:func:`placement_handoff.move`): the session here closes only
  after the copy there proved it holds the same work, and any failure —
  the other computer not answering included — rolls back: it stays here and
  the line says so.
* **Cancel** drops a move that has not started (nothing was sent). Once it
  is under way, Cancel is offered only while the session here can still be
  kept: cancelling then stops the move and its own rollback closes the
  half-made copy there. From the moment the session here starts closing it
  is too late, and the row says so instead of offering Cancel.
* **A restart in the middle resumes or cancels, never repeats.** A move
  still waiting waits again after the restart. One that had started is not
  started again: the handoff's own recovery settles it (the session stays
  here, or lives there if it had closed here), and the line says the move
  was cut short.
* **The target must still be able to take it.** A waiting move whose target
  is unlinked, not connected, on battery, out of room or without the agent
  signed in for :data:`UNFIT_GRACE_S` is dropped, with the line saying why.
* At most :data:`MAX_RUNNING` moves run at once; the rest wait their turn.

**The pin** (``pins``): "Never move this one", saved with the session (bound
to its creation time, so a later session of the same name is not pinned),
kept through rename (core.rename_stores), sleep and restart (a file).
:func:`refuse` makes :func:`placement_handoff.checks` refuse every move of a
pinned session — a person's, the memory and CPU ladder's, every automatic
placement — with ``stays: "you pinned it"``. Pinning drops a waiting move.

**Coming back** (T-110, SPEC §13.1 "Coming back"): what happens to the
sessions the ladder moved away for memory or CPU once this computer has been
fine (memory and CPU ok) for :data:`OK_FOR_S`: ``auto`` brings them back by
itself, one at a time (the handoff's own undo, which waits for each one's
pause there); ``ask`` (the default) puts a quiet "↩ Bring back" on each
one's row; ``never`` leaves them. A session a person moved by hand is never
brought back by itself (only an automatic move counts), and a person's own
move is left alone for an hour by the handoff's "moved in the last hour".

The store: ``<config dir>/move_wait.json`` (``$MINDFLOCK_MOVE_WAIT_FILE``):
``{"v": 1, "waits": {title: {...}}, "pins": {title: {"at", "created"}},
"come_back": "auto" | "ask" | "never"}``.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from backend.web.core.send_session import Refusal

#: Somebody typed into the session this recently: a move does not start.
TYPING_S = 20.0
#: How often the loop looks for pauses (a session's row changes every ~4 s).
TICK_S = 3.0
#: The target can't take the session for this long: the waiting move ends.
UNFIT_GRACE_S = 60.0
#: Moves started from here that may run at the same time.
MAX_RUNNING = 2
#: A failed move's line goes at the session's next change, or after this.
FAILED_TTL = 6 * 3600.0
#: Coming back: this computer has been fine this long first.
OK_FOR_S = 15 * 60.0
COME_BACK_MODES = ("auto", "ask", "never")
COME_BACK_DEFAULT = "ask"
#: An automatic bring-back that did not happen is tried again after this.
COME_BACK_RETRY_S = 30 * 60.0

#: Refusals that mean "not now" (a turn, a question, a switch, typed text,
#: another move or a restart's settling, a running stop, its agent not up
#: yet): the move keeps waiting for the next pause.
WAIT_CODES = frozenset(
    {
        "not_at_turn_boundary",
        "switching",
        "draft",
        "moving",
        "recovering",
        "in_flight",
        "not_running",
    }
)

#: What a waiting move's ``stage`` is: waiting for the pause; moving (the
#: handoff runs); failed (it ended here: ``error``, or ``ask`` = the server
#: couldn't check something and asks, with Move anyway).
STAGES = ("waiting", "moving", "failed")

_LOCK = threading.RLock()
_STATE: Dict[str, Any] = {}
_LOADED = False
#: title → the running move's task (only in this process).
_TASKS: Dict[str, "asyncio.Task[Any]"] = {}
#: titles whose running move a person cancelled (the task's end says so).
_CANCELLED: set = set()


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
def path() -> str:
    env = os.environ.get("MINDFLOCK_MOVE_WAIT_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "move_wait.json"), "waiting moves"
    )


def _load() -> Dict[str, Any]:
    """The state, read once. A move that was under way when the server
    stopped is never started again: it becomes a line saying it was cut
    short (the handoff's recovery settles the move itself)."""
    global _LOADED
    with _LOCK:
        if _LOADED:
            return _STATE
        _LOADED = True
        got: Any = {}
        try:
            with open(path(), encoding="utf-8") as f:
                got = json.load(f)
        except Exception:  # noqa: BLE001 — none yet, unreadable, or guarded
            got = {}
        waits = got.get("waits") if isinstance(got, dict) else None
        pins = got.get("pins") if isinstance(got, dict) else None
        _STATE.clear()
        _STATE["waits"] = {
            str(t): dict(r)
            for t, r in (waits.items() if isinstance(waits, dict) else [])
            if isinstance(r, dict) and r.get("device")
        }
        _STATE["pins"] = {
            str(t): dict(r)
            for t, r in (pins.items() if isinstance(pins, dict) else [])
            if isinstance(r, dict)
        }
        mode = str(got.get("come_back") or "") if isinstance(got, dict) else ""
        if mode in COME_BACK_MODES:
            _STATE["come_back"] = mode
        cut = False
        for rec in _STATE["waits"].values():
            if rec.get("stage") == "moving":
                rec.update(
                    stage="failed",
                    error="MindFlock restarted in the middle of the move",
                    seen=None,
                    failed_at=time.time(),
                )
                cut = True
            elif rec.get("stage") not in STAGES:
                rec["stage"] = "waiting"
        if cut:
            _persist()
        return _STATE


def _persist() -> None:
    """Write the state (atomic). Never raises."""
    try:
        p = path()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            doc = {
                "v": 1,
                "waits": _STATE.get("waits", {}),
                "pins": _STATE.get("pins", {}),
            }
            if _STATE.get("come_back"):
                doc["come_back"] = _STATE["come_back"]
            json.dump(doc, f, indent=1)
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001
        pass


def _waits() -> Dict[str, Dict[str, Any]]:
    return _load().setdefault("waits", {})


def _pins() -> Dict[str, Dict[str, Any]]:
    return _load().setdefault("pins", {})


def _srv():
    from backend.web import server

    return server


def _hd():
    from backend.web.core import placement_handoff as _handoff

    return _handoff


def _inst(title: str):
    try:
        return _srv().ENGINE.instances.get(title)
    except Exception:  # noqa: BLE001
        return None


def _created(inst) -> Optional[float]:
    return _hd()._created(inst)


def _same(rec: Dict[str, Any], inst) -> bool:
    """``inst`` is the session ``rec`` was written for (same creation time)."""
    return inst is not None and _hd()._is_copy(rec, inst)


def rename(old: str, new: str) -> None:
    """A rename carries the pin and a waiting move (core.rename_stores)."""
    with _LOCK:
        changed = False
        for d in (_waits(), _pins()):
            if old in d and new not in d:
                d[new] = d.pop(old)
                changed = True
        if old in _TASKS:
            _TASKS[new] = _TASKS.pop(old)
        if old in _CANCELLED:
            _CANCELLED.discard(old)
            _CANCELLED.add(new)
        if changed:
            _persist()


def _publish(title: str) -> None:
    """Put the session's row through now (every window and the phone read
    the line from it), off the caller's thread. Never raises."""

    def _go() -> None:
        try:
            _srv()._republish_session(title)
        except Exception:  # noqa: BLE001
            pass

    try:
        asyncio.get_running_loop().run_in_executor(None, _go)
    except RuntimeError:
        threading.Thread(target=_go, daemon=True).start()


# --------------------------------------------------------------------------- #
# the pin
# --------------------------------------------------------------------------- #
def pinned(title: str, inst=None) -> bool:
    """Whether ``title`` is pinned to this computer ("Never move this one").
    A dict read; never raises."""
    try:
        with _LOCK:
            rec = _pins().get(title)
        if not rec:
            return False
        inst = _inst(title) if inst is None else inst
        return inst is None or _same(rec, inst)
    except Exception:  # noqa: BLE001
        return False


def set_pin(title: str, on: bool) -> Dict[str, Any]:
    """Pin ``title`` to this computer (``on``) or unpin it → its row's
    ``move``. Pinning drops a move that waits for it (and stops one under
    way while that can still keep it here). Raises :class:`Refusal` for a
    session that is not here."""
    inst = _session_here(title)
    with _LOCK:
        if on:
            _pins()[title] = {"at": time.time(), "created": _created(inst)}
        else:
            _pins().pop(title, None)
        _persist()
    if on:
        rec = waiting(title)
        if rec and rec.get("stage") != "moving":
            _drop(title)
        elif rec:
            try:
                cancel(title)
            except Refusal:
                pass  # too late: it is closing here; the pin goes with it
    _publish(title)
    return row(title) or {"pinned": False, "wait": None}


def refuse(title: str, inst, *, auto: bool) -> None:
    """The pin's (and a person's waiting move's) part of every move check
    (:func:`placement_handoff.checks`): a pinned session never moves; an
    automatic move leaves alone a session a person already asked to move."""
    if pinned(title, inst):
        raise Refusal(
            409,
            "pinned",
            "%s stays on this computer: you pinned it (Never move this one). "
            "Unpin it in its Move to menu to move it" % title,
            stays="you pinned it",
        )
    if auto:
        rec = waiting(title)
        if rec and _same(rec, inst):
            raise Refusal(
                409,
                "move_asked",
                "%s waits to move to %s, as you asked"
                % (title, rec.get("label") or rec.get("device")),
                stays="you asked to move it",
            )


# --------------------------------------------------------------------------- #
# the waiting move
# --------------------------------------------------------------------------- #
def waiting(title: str) -> Optional[Dict[str, Any]]:
    """The move kept for ``title`` (a copy), or None."""
    with _LOCK:
        rec = _waits().get(title)
        return dict(rec) if rec else None


def waits() -> Dict[str, Dict[str, Any]]:
    """Every session's row ``move.wait`` that has one (GET)."""
    with _LOCK:
        titles = list(_waits())
    out = {}
    for t in titles:
        w = _wait_row(t)
        if w:
            out[t] = w
    return out


def _session_here(title: str):
    if "::" in title:
        raise Refusal(
            409, "remote", "%s runs on another computer: move it from there" % title
        )
    inst = _inst(title)
    if inst is None:
        raise Refusal(404, "unknown_session", "no session %s here" % title)
    return inst


def _label(device: str, dev: Optional[dict] = None) -> str:
    if dev:
        return str(dev.get("host") or dev.get("key") or device)
    return device


def request(
    title: str,
    device: str,
    *,
    label: str = "",
    by: str = "",
    unchecked_ok: bool = False,
) -> Dict[str, Any]:
    """Keep a move of ``title`` to ``device`` until its next pause → the
    row's ``move``. Refuses (:class:`Refusal`) only what can never go: a
    session not here, a pinned one, a device that isn't one of yours (or is
    this one). Asking again replaces the move it had, unless that one is
    already under way."""
    from backend.web.core import send_session as _send

    inst = _session_here(title)
    if pinned(title, inst):
        raise Refusal(
            409,
            "pinned",
            "%s stays on this computer: you pinned it. Unpin it first" % title,
            stays="you pinned it",
        )
    dev = _send.resolve_device(device)
    key = str(dev.get("key") or device)
    with _LOCK:
        cur = _waits().get(title)
        if cur and cur.get("stage") == "moving":
            raise Refusal(
                409,
                "moving",
                "%s is already moving to %s"
                % (title, cur.get("label") or cur.get("device")),
            )
        _waits()[title] = {
            "device": key,
            "label": str(label or _label(key, dev))[:80],
            "by": str(by or "you")[:40],
            "at": time.time(),
            "created": _created(inst),
            "unchecked_ok": bool(unchecked_ok),
            "stage": "waiting",
        }
        _persist()
    _publish(title)
    kick()
    return row(title) or {}


class TooLate(Refusal):
    pass


def cancel(title: str) -> Dict[str, Any]:
    """Cancel ``title``'s move → its row's ``move``. Before it starts it is
    dropped (nothing was sent). Under way, it is stopped while the session
    here can still be kept (the handoff rolls the copy there back); once the
    session here is closing it is too late (:class:`TooLate`, 409)."""
    rec = waiting(title)
    if not rec:
        return row(title) or {"pinned": pinned(title), "wait": None}
    if rec.get("stage") != "moving":
        _drop(title)
        _publish(title)
        return row(title) or {"pinned": pinned(title), "wait": None}
    live = _live_move(title)
    if live and (live.get("closing") or live.get("closed_here")):
        raise TooLate(
            409,
            "too_late",
            "Too late to cancel: %s is closing here and starting on %s. "
            "Bring it back from there once it is."
            % (title, rec.get("label") or rec.get("device")),
        )
    task = _TASKS.get(title)
    if task is None or task.done():
        # Under way in no task of ours (a restart in between): the handoff's
        # recovery settles it; nothing here to stop.
        raise TooLate(
            409,
            "too_late",
            "%s's move is being settled after a restart: it stays here unless "
            "it had already closed here" % title,
        )
    with _LOCK:
        _CANCELLED.add(title)
    task.cancel()
    return row(title) or {"pinned": pinned(title), "wait": None}


def anyway(title: str) -> Dict[str, Any]:
    """Move anyway: the server asked about what it couldn't check, and the
    person here said go. The move waits for the pause again, allowed."""
    with _LOCK:
        rec = _waits().get(title)
        if not rec or not rec.get("ask"):
            raise Refusal(409, "no_ask", "nothing to say Move anyway to for %s" % title)
        rec.update(stage="waiting", unchecked_ok=True)
        rec.pop("ask", None)
        rec.pop("error", None)
        _persist()
    _publish(title)
    kick()
    return row(title) or {}


def _drop(title: str) -> None:
    _HELD.pop(title, None)
    with _LOCK:
        if _waits().pop(title, None) is not None:
            _persist()


def _update(title: str, **kw: Any) -> None:
    with _LOCK:
        rec = _waits().get(title)
        if rec is None:
            return
        for k, v in kw.items():
            if v is None and k in ("error", "ask"):
                rec.pop(k, None)
            else:
                rec[k] = v
        _persist()


def _fail(title: str, error: str = "", ask: str = "") -> None:
    _update(
        title,
        stage="failed",
        error=error or None,
        ask=ask or None,
        seen=None,
        failed_at=time.time(),
        unfit_since=None,
    )
    # A failure is said where the person is (a toast with Try again), not
    # only on the row's grey line (judge 1.0, first time). A question the
    # server could not check (``ask``) is asked on the row: no toast.
    if error and not ask:
        rec = waiting(title) or {}
        try:
            from backend.web.core import events as _events

            _events.BUS.emit(
                "placement.move_failed",
                session=title,
                data={
                    "title": title,
                    "device": str(rec.get("device") or ""),
                    "label": str(rec.get("label") or rec.get("device") or ""),
                    "error": error,
                },
            )
        except Exception:  # noqa: BLE001 — the toast never breaks the move
            pass


def _live_move(title: str) -> Optional[Dict[str, Any]]:
    """The handoff's record of ``title``'s move under way, or None."""
    try:
        for m in _hd().moves():
            if m.get("title") == title and m.get("state") == "running":
                return m
    except Exception:  # noqa: BLE001
        pass
    return None


def _wait_row(title: str) -> Optional[Dict[str, Any]]:
    rec = waiting(title)
    if not rec:
        return None
    stage = str(rec.get("stage") or "waiting")
    out: Dict[str, Any] = {
        "device": rec.get("device"),
        "label": rec.get("label") or rec.get("device"),
        "stage": stage,
        "at": rec.get("at"),
        "by": rec.get("by") or "you",
    }
    if rec.get("error"):
        out["error"] = rec["error"]
    if rec.get("ask"):
        out["ask"] = rec["ask"]
    if stage == "waiting":
        out["cancel"] = True
        if _HELD.get(title):
            out["held"] = _HELD[title]
    elif stage == "moving":
        live = _live_move(title) or {}
        late = bool(live.get("closing") or live.get("closed_here"))
        out["cancel"] = not late
        if late:
            out["cancel_why"] = (
                "It is closing here and starting on %s: too late to cancel."
                % out["label"]
            )
        if live.get("step"):
            out["step"] = live["step"]
    else:
        out["cancel"] = bool(rec.get("ask"))
    return out


def row(title: str) -> Optional[Dict[str, Any]]:
    """The session row's ``move``: ``{"pinned": bool, "wait": {device, label,
    stage, at, by, cancel, cancel_why?, error?, ask?, step?} | null}``, or None
    when it has neither. Dict reads; never raises."""
    try:
        pin = pinned(title)
        wait = _wait_row(title)
        if not pin and not wait:
            return None
        return {"pinned": pin, "wait": wait}
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# the target
# --------------------------------------------------------------------------- #
def target_why(device: str, program: str = "") -> str:
    """Why ``device`` can't take a session of ``program`` now ("" = it can),
    as a Move to row greys it: no longer one of your computers, not
    connected, the agent not signed in or not installed there, on battery,
    no room. A peer with no report yet is not held against it."""
    try:
        from backend.web.core import placement as _placement
        from backend.web.core import placement_exchange as _ex

        if not _ex.is_linked_key(device):
            return "it is no longer one of your computers"
        e = _ex.peers().get(device)
        if e is None:
            return ""
        if e.get("stale"):
            return "it is not connected"
        rep = e.get("report") or {}
        if program and rep.get("agents"):
            ok, _why = _placement._agent_ok(rep, program)
            if not ok:
                name = _placement._AGENT_WORDS.get(program, program)
                signed = any(a.get("name") == program for a in rep.get("agents") or [])
                return (
                    "%s isn't signed in there" % name
                    if signed
                    else "%s isn't installed there" % name
                )
        if (rep.get("power") or {}).get("on_battery"):
            return "it is on battery"
        h = rep.get("headroom") or {}
        if h.get("room_for") == 0:
            why = str(h.get("room_words") or "").strip()
            return "it has no room" + (": " + why if why else "")
    except Exception:  # noqa: BLE001
        return ""
    return ""


# --------------------------------------------------------------------------- #
# the loop
# --------------------------------------------------------------------------- #
_WAKE: Dict[str, Any] = {"ev": None, "loop": None}
#: title → why its move still waits (the line's tooltip), in memory only.
_HELD: Dict[str, str] = {}


def kick() -> None:
    """Look again now (a move was asked for, or allowed). Callable from any
    thread; never raises."""
    ev, loop = _WAKE.get("ev"), _WAKE.get("loop")
    if ev is None or loop is None:
        return
    try:
        loop.call_soon_threadsafe(ev.set)
    except Exception:  # noqa: BLE001 — a closed loop: the next tick looks
        pass


def _typing(title: str, now: float) -> bool:
    try:
        at = float(_srv()._HUMAN_INPUT_AT.get(title, 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        at = 0.0
    return now - at < TYPING_S


def _running() -> int:
    return sum(1 for t in _TASKS.values() if not t.done())


def _short(msg: str, title: str) -> str:
    """The server's reason without the session's name in front, nor the
    advice the line doesn't need ("— try again when it is idle")."""
    m = str(msg or "").strip()
    for lead in (title + ": ", title + " "):
        if m.startswith(lead):
            m = m[len(lead) :]
            break
    if m.startswith("can't move now: "):
        m = m[len("can't move now: ") :]
    for cut in (" — ", " - try", "; move it by hand"):
        i = m.find(cut)
        if i > 0:
            m = m[:i]
    return m.strip().rstrip(".") or "it could not be moved"


async def tick(now: Optional[float] = None) -> List[str]:
    """One look at every kept move → the titles whose move started. Never
    raises."""
    now = time.time() if now is None else now
    started: List[str] = []
    with _LOCK:
        titles = list(_waits())
    for title in titles:
        try:
            if await _tick_one(title, now):
                started.append(title)
        except Exception:  # noqa: BLE001 — one move never stops the others
            continue
    return started


async def _tick_one(title: str, now: float) -> bool:
    rec = waiting(title)
    if not rec:
        return False
    inst = _inst(title)
    stage = rec.get("stage")
    if stage == "moving":
        return False
    if inst is None or not _same(rec, inst):
        # Gone from here (closed, or it lives elsewhere now): nothing to keep.
        _drop(title)
        return False
    if stage == "failed":
        if rec.get("ask"):
            return False
        act = str(_hd()._row(title).get("activity") or "")
        if rec.get("seen") is None:
            _update(title, seen=act)
        elif (
            act != rec.get("seen")
            or now - float(rec.get("failed_at") or now) > FAILED_TTL
        ):
            _drop(title)
            _publish(title)
        return False
    if pinned(title, inst):
        _drop(title)
        _publish(title)
        return False
    device = str(rec.get("device") or "")
    why = await asyncio.to_thread(
        target_why, device, str(getattr(inst, "Program", "") or "")
    )
    if why:
        since = rec.get("unfit_since")
        if since is None:
            _update(title, unfit_since=now)
        elif now - float(since) >= UNFIT_GRACE_S:
            _fail(title, error=why)
            _publish(title)
        return False
    if rec.get("unfit_since") is not None:
        _update(title, unfit_since=None)
    if _typing(title, now) or _running() >= MAX_RUNNING:
        return False
    hd = _hd()
    try:
        await asyncio.to_thread(
            hd.checks, title, unchecked_ok=bool(rec.get("unchecked_ok"))
        )
    except Refusal as r:
        if r.code in WAIT_CODES:
            _HELD[title] = str(
                (r.extra or {}).get("stays")
                or hd.STAYS_WORDS.get(r.code)
                or _short(r.message, title)
            )
            return False
        _HELD.pop(title, None)
        if (r.extra or {}).get("ask"):
            _fail(title, ask=r.message)
        else:
            _fail(title, error=_short(r.message, title))
        _publish(title)
        return False
    _start(title, rec)
    return True


def _last_reply(title: str):
    def _read() -> str:
        try:
            srv = _srv()
            inst = srv.ENGINE.instances.get(title)
            view, text, fallback, oerr, _st = srv._agent_output(
                inst, title, "last_reply"
            )
        except Exception:  # noqa: BLE001
            return ""
        if oerr is not None or fallback or view != "last_reply":
            return ""
        return text or ""

    return _read


def _start(title: str, rec: Dict[str, Any]) -> None:
    """Start the move now (its pause has come)."""
    _HELD.pop(title, None)
    _update(title, stage="moving", started=time.time(), error=None, ask=None)
    _publish(title)
    task = asyncio.get_running_loop().create_task(_run(title, rec))
    with _LOCK:
        _TASKS[title] = task

    def _ended(t: "asyncio.Task[Any]") -> None:
        # Cancelled before its body ran (Cancel right after the start): no
        # handoff began, so nothing to roll back — the move is just dropped.
        if not t.cancelled():
            return
        with _LOCK:
            mine = title in _CANCELLED
            _CANCELLED.discard(title)
            if _TASKS.get(title) is t:
                _TASKS.pop(title, None)
        if mine:
            _drop(title)
            _publish(title)

    task.add_done_callback(_ended)


async def _run(title: str, rec: Dict[str, Any]) -> None:
    hd = _hd()
    device = str(rec.get("device") or "")
    try:
        res = await hd.move(
            title,
            device,
            reason="moved by hand",
            last_reply=_last_reply(title),
            unchecked_ok=bool(rec.get("unchecked_ok")),
        )
    except asyncio.CancelledError:
        with _LOCK:
            mine = title in _CANCELLED
            _CANCELLED.discard(title)
            _TASKS.pop(title, None)
        if not mine:
            raise  # a shutdown: the file keeps "moving"; the next start says so
        # The person cancelled it: the handoff rolls the copy there back and
        # the session stays here.
        _drop(title)
        _publish(title)
        return
    except Exception as err:  # noqa: BLE001 — move() raises nothing else
        res = {"state": "rolled_back", "error": str(err) or type(err).__name__}
    with _LOCK:
        _TASKS.pop(title, None)
        _CANCELLED.discard(title)
    state = str(res.get("state") or "")
    if state == "done":
        _drop(title)
    elif state == "refused" and str(res.get("code") or "") in WAIT_CODES:
        # Its pause ended between the look and the start: wait for the next.
        _update(title, stage="waiting")
    elif res.get("ask"):
        _fail(title, ask=str(res.get("error") or ""))
    else:
        _fail(title, error=_short(str(res.get("error") or ""), title))
    _publish(title)
    kick()


async def loop() -> None:
    """The server's task: look every :data:`TICK_S`, or at once on
    :func:`kick`."""
    ev = asyncio.Event()
    _WAKE["ev"], _WAKE["loop"] = ev, asyncio.get_running_loop()
    _load()
    try:
        _hd().remember_loop()
    except Exception:  # noqa: BLE001
        pass
    while True:
        try:
            await tick()
        except Exception:  # noqa: BLE001
            pass
        try:
            come_back_tick()
        except Exception:  # noqa: BLE001
            pass
        try:
            await asyncio.wait_for(ev.wait(), timeout=TICK_S)
        except asyncio.TimeoutError:
            pass
        ev.clear()


# --------------------------------------------------------------------------- #
# coming back
# --------------------------------------------------------------------------- #
#: move id → when an automatic bring-back of it was last tried.
_CAME_TRIED: Dict[str, float] = {}
_COMING: Dict[str, Any] = {"task": None}


def come_back_mode() -> str:
    """``auto`` / ``ask`` (unset) / ``never``."""
    with _LOCK:
        mode = str(_load().get("come_back") or "")
    return mode if mode in COME_BACK_MODES else COME_BACK_DEFAULT


def set_come_back(mode: str) -> str:
    """Set Coming back → the mode now. Raises :class:`Refusal` for another
    word."""
    mode = str(mode or "").strip().lower()
    if mode not in COME_BACK_MODES:
        raise Refusal(
            400, "bad_mode", "Coming back is one of %s" % ", ".join(COME_BACK_MODES)
        )
    with _LOCK:
        _load()["come_back"] = mode
        _persist()
    if mode == "auto":
        kick()
    return mode


def ok_seconds(now: Optional[float] = None) -> Optional[float]:
    """How long this computer has been fine (memory and CPU ok), from the
    episode tracker (core.memory_episode): 0 while it is short; the time
    since the last episode ended when none is open; None when it never ran
    short (nothing was moved for it). Never raises."""
    now = time.time() if now is None else now
    try:
        from backend.web.core import memory_episode as _ep

        eps = _ep.EPISODES
        eps.load()
        with eps._lock:
            open_ = eps.open
            since = eps.ok_since
            short = any(eps.short.values())
            ended = [
                float(c.get("ended") or 0)
                for c in (eps.closed or [])
                if isinstance(c, dict) and c.get("ended")
            ]
        if open_ is not None:
            if since is None or short:
                return 0.0
            return max(0.0, now - float(since))
        if not ended:
            return None
        return max(0.0, now - max(ended))
    except Exception:  # noqa: BLE001
        return 0.0


def _remote_titles() -> set:
    try:
        from backend.web.core import remote as _remote

        return {str(r.get("title") or "") for r in _remote.merged_instances()}
    except Exception:  # noqa: BLE001
        return set()


def come_back_moves() -> List[Dict[str, Any]]:
    """The sessions the ladder moved away from here (an automatic move,
    done) that still live on the other computer, newest first."""
    there = _remote_titles()
    out: List[Dict[str, Any]] = []
    seen = set()
    try:
        moves = _hd().moves()
    except Exception:  # noqa: BLE001
        moves = []
    for m in moves:
        if m.get("state") != "done" or not m.get("auto") or not m.get("id"):
            continue
        ns = str(m.get("namespaced") or "")
        if not ns or ns not in there or ns in seen:
            continue
        seen.add(ns)
        out.append(
            {
                "id": m["id"],
                "title": m.get("title"),
                "device": m.get("device"),
                "namespaced": ns,
                "remote_title": m.get("remote_title"),
                "finished": m.get("finished"),
            }
        )
    return out


def come_back_state(now: Optional[float] = None) -> Dict[str, Any]:
    """``{mode, ok, ok_for, moves}``: Coming back's mode, whether this
    computer has been fine for :data:`OK_FOR_S` (``ok_for`` seconds, null =
    it never ran short), and the sessions moved away for it that may come
    back (only while ``ok``)."""
    now = time.time() if now is None else now
    ok_for = ok_seconds(now)
    ok = ok_for is None or ok_for >= OK_FOR_S
    return {
        "mode": come_back_mode(),
        "ok": ok,
        "ok_for": ok_for,
        "moves": come_back_moves() if ok else [],
    }


def come_back_tick(now: Optional[float] = None) -> Optional[str]:
    """Coming back: Automatically. Once this computer has been fine for
    :data:`OK_FOR_S`, start bringing back ONE session the ladder moved away
    (the handoff's undo; the next waits until it ended) → its move id, or
    None. A try that did not bring it back is tried again after
    :data:`COME_BACK_RETRY_S`."""
    now = time.time() if now is None else now
    if come_back_mode() != "auto":
        return None
    task = _COMING.get("task")
    if task is not None and not task.done():
        return None
    st = come_back_state(now)
    if not st["ok"]:
        return None
    for m in reversed(st["moves"]):  # the oldest first
        mid = str(m["id"])
        if now - _CAME_TRIED.get(mid, 0.0) < COME_BACK_RETRY_S:
            continue
        _CAME_TRIED[mid] = now
        _COMING["task"] = asyncio.get_running_loop().create_task(_bring_back(mid))
        return mid
    return None


async def _bring_back(mid: str) -> None:
    try:
        await _hd().undo(mid)
    except Exception:  # noqa: BLE001 — tried again later
        pass


def _reset_for_tests() -> None:
    global _LOADED
    _CAME_TRIED.clear()
    _COMING["task"] = None
    with _LOCK:
        _STATE.clear()
        _LOADED = False
        _TASKS.clear()
        _CANCELLED.clear()
    _WAKE["ev"] = _WAKE["loop"] = None
    _HELD.clear()
