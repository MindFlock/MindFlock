"""Moving work off a computer that runs short (docs/placement.md "Offload").

This is step 3 of the ladder (SPEC §13.1: 1 new starts wait, 2 idle
sessions sleep, 3 move sessions to another device, 4 pause new turns). Two
ways in, one decision:

* **CPU** (T-146, SPEC §13.1 "CPU uses the same ladder"), on every OS, by
  :func:`tick`: the ladder's CPU level (core.cpu_level) has read ``busy``
  for :data:`SUSTAIN` s. Candidates are the same as memory's (idle sessions
  nobody has open, sessions waiting to start, asleep ones with something
  waiting) plus fair-share's heavy sessions at a turn boundary, ranked by
  the CPU each one's process tree used (:func:`cpu_level.sample`; fair-share's
  measured rate where it has one), the most first. Only a session measured
  at :data:`cpu_level.CANDIDATE_MIN_CORES` (half a core) or more is a
  candidate; an unmeasured one never is. It acts only while MindFlock's own
  sessions are a meaningful part of the load (:func:`cpu_level.ours`), and
  once the person says no to a CPU proposal, proposes nothing more for CPU
  in that episode. Step 2 (sleep) is never taken for CPU. fair-share, when
  it runs (Linux, ``general.fair_share`` on), still calls
  :func:`placement.offer_offload` with its heavy sessions when the CPU stays
  overloaded; a session either way offered is not offered again within
  :data:`COOLDOWN` s.
* **Memory**, on every OS, by :func:`tick` alone (fair-share never moves a
  session for memory): the GUEST's level (the machine the agents run on),
  through :func:`memory_due`. Step 3 is due when memory has read ``low``
  for :data:`LOW_SUSTAIN` s and putting idle sessions to sleep (step 2)
  cannot free what it takes to get back over the low line
  (:func:`memory_shield.shed_need_mb`), or at once when it reads
  ``critical``. Never for a critical (or low) that rests on the Windows
  host alone (:func:`memory_shield.host_only_critical`): a moved session
  frees memory inside the VM, which WSL hands back to Windows late if at
  all — the same reason the shield sheds nothing there. Every change of
  decision is one line in the server log (``offload ladder: …``).

Before the 1.0 fix the memory check stood down whenever ``fair_share``
imported, which is always: fair-share's own offer covers CPU only, so no
session ever left for memory.

:func:`consider` then asks placement where each candidate would run best.
Only a candidate a remote device clearly does better (the scoring margin)
is acted on, and by ``placement.auto_move``:

* ``off`` — nothing (logged as ``offload.skipped``);
* ``ask`` (default) — a proposal: ``placement.move_proposed`` and a card,
  one click (``POST /api/placement/proposals/<id>/accept``) moves it;
* ``on`` — moved at once (:func:`placement_handoff.move` with ``auto``),
  announced with "Move it back".

Never more than one move at a time, never the same session twice within
:data:`COOLDOWN` s, never a session someone has open on screen (handoff's
own ``auto`` check), never one that asks or works.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

#: CPU: the ladder's CPU level (core.cpu_level) reads busy this long (s)
#: before step 3 may act for CPU.
SUSTAIN = 180.0
#: Memory: the guest's level reads ``low`` this long (s) before step 3 may
#: act (SPEC §13.1: "low for 2 min and step 2 can't free enough").
LOW_SUSTAIN = 120.0
COOLDOWN = 1800.0
TICK = 30.0
#: One automatic move per this many seconds, machine-wide.
PACE = 300.0

_LOCK = threading.Lock()
_STATE: Dict[str, Any] = {"last_move": 0.0}
#: The memory side (:func:`memory_due`, :func:`memory_status`).
_MEM: Dict[str, Any] = {
    "low_since": None,
    "decision": "",
    "kind": "",
    "step": None,
    "logged": "",
}
#: The CPU side (:func:`cpu_status`).
#: ``declined``: the episode (:func:`_cpu_episode_key`) in which the person
#: said no to a CPU proposal: no other CPU proposal for the rest of it.
_CPU: Dict[str, Any] = {
    "decision": "",
    "kind": "",
    "step": None,
    "logged": "",
    "declined": "",
}
_RECENT: Dict[str, float] = {}  # title → when last proposed/moved
_PROPOSALS: Dict[str, Dict[str, Any]] = {}


def _rows() -> List[Dict[str, Any]]:
    try:
        from backend.web.core import events as _events

        return [dict(r) for r in _events.sessions_snapshot()]
    except Exception:  # noqa: BLE001
        return []


def _task_for_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "prompt": str(
            row.get("task")
            or row.get("last_prompt_full")
            or row.get("last_prompt")
            or ""
        ),
        "repo_path": str(row.get("path") or ""),
        "program": str(row.get("program") or ""),
        "spawned": True,
        "background": True,
        "placement_hints": {"heavy": True},
        # Step 3 picks the target itself: held to the target rules
        # (placement.auto_target_refusal: opted in, memory ok, room, pool).
        "automatic_move": True,
    }


def _has_work(row: Dict[str, Any], title: str) -> bool:
    """Something waits for ``title``: a queued prompt or an unread message."""
    from backend.web.core import placement_handoff as _h

    q = row.get("queue") or {}
    if isinstance(q, dict) and int(q.get("pending") or 0) > 0:
        return True
    return _h._unread(title) > 0


def _fallback_candidates(limit: int = 5) -> List[Dict[str, Any]]:
    """Without fair-share's measurements: idle sessions nobody has open,
    agent-started ones first (``limit`` 0 = all). A session waiting for
    memory is one too, and so is an asleep one with something waiting for
    it (SPEC §13.1 step 3, T-102): both would take memory here as soon as
    they start. An asleep one with nothing waiting is left alone: moving it
    frees nothing."""
    from backend.web.core import placement_handoff as _h

    out = []
    for r in _rows():
        t = str(r.get("title") or "")
        if not t or "::" in t or r.get("viewers"):
            continue
        dorm = _h.dormant(t)
        if dorm == _h.DORMANT_ASLEEP and not _has_work(r, t):
            continue
        if not dorm and _h.turn_boundary(r):
            continue
        out.append(
            {
                "title": t,
                "background": True,
                "turn_idle": True,
                "spawned": bool(r.get("spawned")),
            }
        )
    out.sort(key=lambda c: not c["spawned"])
    return out[:limit] if limit else out


def _moves():
    """core.placement_moves: where the proposals and cooldowns are written
    down, so a restart keeps them."""
    from backend.web.core import placement_moves

    return placement_moves


#: Whether this process has seen its session list loaded with a session in
#: it. Until then an empty list is "not known yet" (a boot whose state.json
#: could not be read, or not read yet), never "every session is gone".
_SEEN: Dict[str, bool] = {"sessions": False}


def _instances_known(engine: Any) -> bool:
    """Whether ``engine``'s session list can say a session is gone: it was
    read from disk (``Engine.instances_loaded``; a stand-in without the flag
    counts as read), and it is not the empty list of a boot — once it has
    held a session, an empty list is real (every session closed)."""
    if not getattr(engine, "instances_loaded", True):
        return False
    if engine.instances:
        _SEEN["sessions"] = True
        return True
    return _SEEN["sessions"]


def _sessions_known() -> bool:
    """:func:`_instances_known` for this server's engine; False when it
    can't be read (the server not imported yet, or mid-import)."""
    try:
        from backend.web.core import placement_handoff as _h

        return _instances_known(_h._srv().ENGINE)
    except Exception:  # noqa: BLE001
        return False


def _session_gone(title: str) -> bool:
    """Whether ``title`` is no longer a session here (closed, renamed away,
    moved by another route). Unreadable is not gone, and neither is a
    session list not known yet (:func:`_instances_known`): the move's own
    checks still refuse a session that isn't there, and the age rule still
    drops the proposal after :data:`COOLDOWN`."""
    try:
        from backend.web.core import placement_handoff as _h

        if not _sessions_known():
            return False
        return _h._srv().ENGINE.instances.get(title) is None
    except Exception:  # noqa: BLE001
        return False


def _drop(pids: List[str], why: str) -> int:
    """Take these proposals away (logged as ``move.expired``, written down)
    → how many there were. Must not be called with :data:`_LOCK` held."""
    with _LOCK:
        gone = [p for p in (_PROPOSALS.pop(pid, None) for pid in pids) if p]
    if not gone:
        return 0
    _moves().save_offload()
    from backend.web.core import placement_log as _log

    for p in gone:
        _log.record(
            "move.expired",
            p["title"],
            p["device"],
            "not asked any more: " + why,
            id=p["id"],
        )
    return len(gone)


def expire(now: Optional[float] = None) -> int:
    """Drop the proposals that no longer stand (T-105) → how many: one
    older than :data:`COOLDOWN` (memory and devices have changed since; the
    session may be proposed again by then), and one whose session is gone
    from here — known only once this server's session list was read and,
    since this process began, has held a session (:func:`_instances_known`):
    an empty list at boot drops nothing but the old ones. One made for a
    memory episode also goes when that episode closes
    (:func:`episode_closed`). Never raises."""
    now = time.time() if now is None else now
    try:
        _moves().ensure_loaded()
        _sessions_known()  # notes a session list that has held a session
        with _LOCK:
            items = [dict(p) for p in _PROPOSALS.values()]
        old = [p["id"] for p in items if now - float(p.get("at") or 0) >= COOLDOWN]
        gone = [
            p["id"] for p in items if p["id"] not in old and _session_gone(p["title"])
        ]
        return _drop(old, "it was made %d min ago" % (COOLDOWN // 60)) + _drop(
            gone, "the session is no longer here"
        )
    except Exception:  # noqa: BLE001
        return 0


#: A proposal made by the ladder for CPU says this first (core.cpu_level).
CPU_CAUSE = "this computer's CPU is busy"


def episode_closed(ids: List[str], ended: float) -> int:
    """An easing episode closed (core.memory_episode, for memory or CPU):
    its proposals go — those it recorded (``ids``) and any other made for
    memory or for a busy CPU up to its end (the reason no longer holds) →
    how many. Never raises."""
    try:
        _moves().ensure_loaded()
        want = set(i for i in ids or [] if i)
        with _LOCK:
            pids = [
                p["id"]
                for p in _PROPOSALS.values()
                if p["id"] in want
                or (
                    _for_shortage(str(p.get("reason") or ""))
                    and float(p.get("at") or 0) <= ended
                )
            ]
        return _drop(pids, "this computer reads fine again")
    except Exception:  # noqa: BLE001
        return 0


def memory_eased(ids: List[str], ended: float) -> int:
    """Memory has eased while an episode stays open for the CPU alone
    (core.memory_episode): the proposals made to free memory no longer
    stand — those the episode recorded for memory (``ids``) and any other
    whose reason is memory's, made up to ``ended``. CPU proposals stay → how
    many went. Never raises."""
    try:
        _moves().ensure_loaded()
        want = set(i for i in ids or [] if i)
        with _LOCK:
            pids = [
                p["id"]
                for p in _PROPOSALS.values()
                if p["id"] in want
                or (
                    _for_memory(str(p.get("reason") or ""))
                    and float(p.get("at") or 0) <= ended
                )
            ]
        return _drop(pids, "memory reads fine again")
    except Exception:  # noqa: BLE001
        return 0


def _for_memory(reason: str) -> bool:
    """Whether a proposal's reason is memory's (a CPU one never is)."""
    low = reason.lower()
    return "memory" in low and not low.startswith(CPU_CAUSE.lower())


def _for_shortage(reason: str) -> bool:
    """Whether a proposal's reason is the ladder's: memory, or a busy CPU."""
    low = reason.lower()
    return "memory" in low or low.startswith(CPU_CAUSE.lower())


def proposals() -> List[Dict[str, Any]]:
    _moves().ensure_loaded()
    expire()
    with _LOCK:
        return sorted((dict(p) for p in _PROPOSALS.values()), key=lambda p: -p["at"])


def dismiss(pid: str) -> bool:
    _moves().ensure_loaded()
    with _LOCK:
        p = _PROPOSALS.pop(pid, None)
    if p:
        if str(p.get("reason") or "").lower().startswith(CPU_CAUSE.lower()):
            # The person said no to moving for CPU: no other CPU proposal
            # for the rest of this episode.
            key = _cpu_episode_key()
            with _LOCK:
                _CPU["declined"] = key
        _moves().save_offload()
        from backend.web.core import placement_log as _log

        _log.record("move.dismissed", p["title"], p["device"], "you said no", id=pid)
    return p is not None


def accept(pid: str, *, unchecked_ok: bool = False) -> Optional[Dict[str, Any]]:
    """The person said Move it. What couldn't be checked (a prompt box this
    agent's CLI can't read, a fence) is asked first — the same question as
    the Move dialog: ``{code: "unchecked", ask: true, …}``, and the proposal
    stays, so "Move anyway" (``unchecked_ok``) accepts it again. A session
    that works in the person's own folder is asked about the same way
    (``{code: "in_place", ask: true, …}``)."""
    from backend.web.core import placement_handoff as _h

    _moves().ensure_loaded()
    expire()
    with _LOCK:
        p = _PROPOSALS.get(pid)
    if not p:
        return None
    inst = None
    try:
        inst, _row = _h.checks(p["title"], unchecked_ok=unchecked_ok)
    except _h.Refusal as r:
        # A question, not a refusal: what couldn't be checked, or a session
        # in the person's own folder (``in_place``) — "Move it anyway?".
        if r.code in ("unchecked", "in_place") or r.extra.get("ask"):
            return dict(r.body(), ask=True, refused=True)
        # Any other refusal: the move below says it (and logs it).
    if inst is not None:
        refused = _target_refused(inst, p)
        if refused is not None:
            return refused
    with _LOCK:
        p = _PROPOSALS.pop(pid, None)
    if not p:
        return None
    _STATE["last_move"] = time.time()
    _moves().save_offload()
    return _h.start_background(
        p["title"],
        p["device"],
        auto=False,
        reason=p["reason"] + " (you confirmed)",
        unchecked_ok=unchecked_ok,
    )


def _target_refused(inst: Any, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Accepting re-checks the device the proposal named against the target
    rules (placement_handoff._refuse_target: linked, answering, Can take
    sessions on, memory ok, room, not on battery, the agent's pool has
    room): it may have changed since. A device that fails them now refuses
    the accept with the plain reason, and the proposal goes (it named a
    device that no longer takes the session; Move picks one by hand) →
    that refusal, or None when it still takes it."""
    from backend.web.core import placement_handoff as _h
    from backend.web.core import placement_log as _log

    title, device = p["title"], p["device"]
    try:
        dev = {"key": device, "host": p.get("label") or device}
        _h._refuse_target(inst, title, dev, None)
        return None
    except _h.Refusal as r:
        label = str(r.extra.get("label") or p.get("label") or device)
        why = str(r.extra.get("why") or r.message)
        msg = "Not moved: %s %s, so %s stays here" % (label, why, title)
    except Exception as err:  # noqa: BLE001 — can't tell: fail closed
        msg = "Not moved: %s couldn't be checked (%s), so %s stays here" % (
            p.get("label") or device,
            err,
            title,
        )
    with _LOCK:
        _PROPOSALS.pop(p["id"], None)
    _moves().save_offload()
    _log.record("move.refused", title, device, msg, id=p["id"])
    return {
        "title": title,
        "device": device,
        "state": "refused",
        "code": "target_refused",
        "error": msg,
        "refused": True,
    }


def consider(
    heavy: List[Dict[str, Any]],
    *,
    mode: Optional[str] = None,
    cause: str = "this machine is overloaded",
) -> List[Dict[str, Any]]:
    """Decide for each candidate (see the module docstring). ``cause`` leads
    each reason ("this computer is short on memory"). Returns the
    proposals/moves made: ``[{title, device, reason, mode, id?}]``. The
    proposals and cooldowns it sets are written down (core.placement_moves)."""
    from backend.web.core import placement_store as _store

    mode = mode or _store.load().get("auto_move") or "ask"
    _moves().ensure_loaded()
    now = time.time()
    expire(now)
    made: List[Dict[str, Any]] = []
    try:
        _consider(heavy, mode, cause, now, made)
    finally:
        touched = any(
            _RECENT.get(str(c.get("title") or "")) == now for c in heavy or []
        )
        if made or touched:
            _moves().save_offload()
    return made


def _consider(
    heavy: List[Dict[str, Any]],
    mode: str,
    cause: str,
    now: float,
    made: List[Dict[str, Any]],
) -> None:
    """:func:`consider`'s loop: appends to ``made``."""
    from backend.web.core import placement as _placement
    from backend.web.core import placement_log as _log

    rows = {str(r.get("title")): r for r in _rows()}
    for c in heavy or []:
        title = str(c.get("title") or "")
        if not title or not c.get("background") or not c.get("turn_idle"):
            continue
        if now - _RECENT.get(title, 0.0) < COOLDOWN:
            continue
        with _LOCK:
            if any(p["title"] == title for p in _PROPOSALS.values()):
                continue
        row = rows.get(title) or {"title": title}
        if row.get("viewers"):
            continue
        decision = _placement.advise(_task_for_row(row))
        if not decision or decision.get("here") or decision.get("blocked"):
            continue
        if _stays(title):
            # Never moves by itself (T-101: in place, serving a port, …):
            # never proposed either. Asked again next time; it may change.
            continue
        reason = "%s; %s" % (cause, decision["reason"])
        _RECENT[title] = now
        if mode == "off":
            _log.record(
                "offload.skipped",
                title,
                decision["device"],
                reason + " (moving is off)",
            )
            continue
        if mode == "on":
            if now - _STATE["last_move"] < PACE:
                continue
            from backend.web.core import placement_handoff as _h

            _STATE["last_move"] = now
            _h.start_background(title, decision["device"], auto=True, reason=reason)
            made.append(
                {
                    "title": title,
                    "device": decision["device"],
                    "label": decision.get("label") or decision["device"],
                    "reason": reason,
                    "mode": "on",
                }
            )
            break  # one at a time
        prop = _propose(title, decision, reason, now)
        made.append(dict(prop, mode="ask"))
        break  # one proposal at a time


def _stays(title: str) -> str:
    """placement_handoff.stays, failing closed: "" only when ``title`` may
    move by itself now."""
    from backend.web.core import placement_handoff as _h

    try:
        return _h.stays(title)
    except Exception as err:  # noqa: BLE001
        return "couldn't check it (%s)" % err


# --------------------------------------------------------------------------- #
# Wake it there (T-102)
# --------------------------------------------------------------------------- #
def memory_tight(snap: Optional[Dict[str, Any]] = None) -> bool:
    """Whether the machine the agents run on reads ``low`` or ``critical``
    (a level on the Windows host's side alone is not: moving a session would
    not give Windows its memory back). Never raises: unreadable is not
    tight."""
    try:
        snap = _memory_snapshot() if snap is None else snap
        return guest_level(snap) in ("low", "critical")
    except Exception:  # noqa: BLE001
        return False


def wake_there(title: str, why: str = "a message arrived") -> Optional[Dict[str, Any]]:
    """An asleep ``title`` is about to be woken by something sent to it
    (core.sleep.ensure_awake: automatic, no person at its terminal). While
    memory is tight here, step 1 of the ladder ("new starts wait, or launch
    on a device with room", SPEC §13.1) applies to that wake too:

    * ``auto_move`` **on**: it is moved, asleep, to the device placement
      picks among those that pass the target rules (opted in, memory ok,
      room, not on battery, pool room), and wakes THERE with what was sent
      to it (placement_handoff.start_wake_there) → that move
      ``{title, device, state: "running", reason, mode: "on"}``; the caller
      does not wake it here;
    * **ask**: one proposal (the same card as step 3) → None, and it wakes
      here through the launch gate, where it waits for memory; accepting
      the card moves it from there;
    * **off**, memory ok, no device that takes it, a never-move rule, the
      cooldown, or a move already under way → None: it wakes here.

    Blocking (it reads git and the ports through the never-move rules)."""
    from backend.web.core import placement_store as _store

    if not title or "::" in title:
        return None
    mode = _store.load().get("auto_move") or "ask"
    if mode == "off" or not memory_tight():
        return None
    _moves().ensure_loaded()
    now = time.time()
    expire(now)
    if now - _RECENT.get(title, 0.0) < COOLDOWN:
        return None
    with _LOCK:
        if any(p["title"] == title for p in _PROPOSALS.values()):
            return None
    from backend.web.core import placement as _placement

    rows = {str(r.get("title")): r for r in _rows()}
    row = rows.get(title) or {"title": title}
    decision = _placement.advise(_task_for_row(row))
    if not decision or decision.get("here") or decision.get("blocked"):
        return None
    if _stays(title):
        return None
    reason = "this computer is short on memory and %s; %s" % (
        why,
        decision["reason"],
    )
    _RECENT[title] = now
    try:
        if mode == "on":
            if now - _STATE["last_move"] < PACE:
                return None
            from backend.web.core import placement_handoff as _h

            got = _h.start_wake_there(title, decision["device"], reason)
            if got.get("state") != "running":
                return None
            _STATE["last_move"] = now
            return dict(
                got,
                label=decision.get("label") or decision["device"],
                reason=reason,
                mode="on",
            )
        _propose(title, decision, reason, now)
        return None
    finally:
        _moves().save_offload()


def _propose(
    title: str, decision: Dict[str, Any], reason: str, now: float
) -> Dict[str, Any]:
    """One proposal (``ask``): kept, logged and announced → it."""
    from backend.web.core import placement_log as _log

    pid = uuid.uuid4().hex[:10]
    prop = {
        "id": pid,
        "title": title,
        "device": decision["device"],
        "label": decision.get("label") or decision["device"],
        "reason": reason,
        "at": now,
    }
    with _LOCK:
        _PROPOSALS[pid] = prop
    _log.record("move.proposed", title, decision["device"], reason, id=pid)
    try:
        from backend.web.core import events as _events

        _events.BUS.emit("placement.move_proposed", session=title, data=dict(prop))
    except Exception:  # noqa: BLE001
        pass
    return prop


def _fair_share_handles_cpu() -> bool:
    """Whether fair-share is running here (its loop runs,
    :func:`fair_share.enabled`, and its setting is on): it then measures the
    heavy sessions step 3 for CPU also considers, and offers CPU offloads
    itself (``placement.offer_offload``). It never offers for memory. Never
    raises."""
    try:
        from backend.web.core import fair_share as _fs
    except Exception:  # noqa: BLE001
        return False
    try:
        return bool(_fs.enabled() and _fs.setting_on())
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- #
# memory: when step 3 is due (guest distress only)
# --------------------------------------------------------------------------- #
_RANK = {"ok": 0, "low": 1, "critical": 2}


def _info(fmt: str, *args) -> None:
    try:
        from backend import log as _log

        logger = _log.InfoLog or _log.ErrorLog
        if logger is not None:
            logger.Printf("offload ladder: " + fmt, *args)
    except Exception:  # noqa: BLE001 — a log line never breaks the watch
        pass


def _under_pytest() -> bool:
    import os

    return bool(os.environ.get("PYTEST_CURRENT_TEST"))


def _signals(snap: Dict[str, Any]) -> str:
    return "; ".join(str(w) for w in (snap.get("why") or []) if w)


def guest_level(snap: Dict[str, Any]) -> str:
    """The level of the machine the agents run on: ``guest_level`` inside
    WSL, else ``level`` (a snapshot without ``guest_level`` is the guest's)."""
    lvl = str(snap.get("level") or "unknown")
    return str(snap.get("guest_level") or lvl)


def guest_need_mb(snap: Dict[str, Any]) -> int:
    """MB to free to bring the GUEST's available memory back over the low
    line (:func:`memory_shield.shed_need_mb` without the Windows host's
    shortfall: moving a session does not give Windows its memory back)."""
    from backend.web.core import memory_shield as _shield

    return _shield.shed_need_mb(dict(snap, host=None))


def memory_due(
    state: Dict[str, Any],
    snap: Dict[str, Any],
    now: float,
    sleepable_mb: Callable[[], int],
) -> Tuple[bool, str, str]:
    """Whether step 3 is due for memory → ``(due, why, kind)``; updates
    ``state["low_since"]`` (pure apart from that; ``sleepable_mb`` is only
    called once low has held for :data:`LOW_SUSTAIN`). ``kind`` names the
    decision for the log: ``ok``, ``host_only``, ``waiting``, ``covered``,
    ``low``, ``critical``, ``unknown``.

    * guest ``critical`` → due at once;
    * guest ``low`` for :data:`LOW_SUSTAIN` s → due unless putting idle
      sessions to sleep (``sleepable_mb()``, what step 2 can still free)
      covers :func:`guest_need_mb`. A low with nothing to free in bytes (a
      stall or swap-in) that held two minutes is not something sleep covers:
      due;
    * a level that rests on the Windows host alone → never (``host_only``).
    """
    lvl = str(snap.get("level") or "unknown")
    guest = guest_level(snap)
    host_only = _RANK.get(lvl, 0) > _RANK.get(guest, 0)
    if guest not in ("low", "critical"):
        state["low_since"] = None
        if host_only:
            return (
                False,
                "memory is %s on Windows' side only (%s): no session is moved, "
                "which would not give Windows its memory back"
                % (lvl, _signals(snap) or "host"),
                "host_only",
            )
        if guest == "ok":
            return False, "memory is ok", "ok"
        return False, "memory can't be read", "unknown"
    if state.get("low_since") is None:
        state["low_since"] = now
    sig = _signals(snap)
    if guest == "critical":
        return (
            True,
            "memory is critical%s" % (" (%s)" % sig if sig else ""),
            "critical",
        )
    held = now - float(state["low_since"])
    extra = (
        "; Windows' side reads %s, which moving does not fix" % lvl if host_only else ""
    )
    if held < LOW_SUSTAIN:
        return (
            False,
            "memory is low for %ds%s: step 3 waits until it has been low for "
            "%ds" % (int(held), " (%s)" % sig if sig else "", int(LOW_SUSTAIN)),
            "waiting",
        )
    need = guest_need_mb(snap)
    free = max(0, int(sleepable_mb() or 0))
    if need > 0 and free >= need:
        return (
            False,
            "memory has been low for %ds, but putting idle sessions to sleep "
            "can free ~%d MB of the ~%d MB needed: step 2 covers it"
            % (int(held), free, need),
            "covered",
        )
    if need > 0:
        short = (
            "putting idle sessions to sleep frees only ~%d MB of the ~%d MB needed"
            % (
                free,
                need,
            )
        )
    else:
        short = "nothing step 2 frees ends it (%s)" % (sig or "a stall, not bytes")
    return (
        True,
        "memory has been low for %ds and %s%s" % (int(held), short, extra),
        "low",
    )


def _sleepable_mb(now: float, srv: Any = None) -> int:
    """MB that putting idle sessions to sleep for memory (step 2, the sleep
    sweep's own rules: :func:`sleep.veto` at the low-memory idle window) can
    still free: each eligible session at its measured size, else the
    learned cost of one. 0 when sleeping for memory is off or nothing reads
    (step 2 then frees nothing to count on). Never raises."""
    try:
        from backend.web.core import events as _events
        from backend.web.core import launch_gate as _gate
        from backend.web.core import sleep as _sleep

        idle_s = _sleep.threshold_seconds("low")
        if idle_s is None:
            return 0
        if srv is None:
            if _under_pytest():
                return 0
            srv = _sleep._server()
        rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
        by_title = {r.get("title"): r for r in rows if not r.get("device")}
        mb, peak = _gate.session_sizes()
        cost = int(_gate.learned_cost(mb, peak)["session_mb"])
        with srv.ENGINE.lock:
            items = list(srv.ENGINE.instances.items())
        total = 0
        for title, inst in items:
            row = by_title.get(title)
            if row is None:
                continue
            try:
                why = _sleep.veto(srv, inst, title, row, now, idle_s, rows=rows)
            except Exception:  # noqa: BLE001 — one bad session can't stop it
                continue
            if why is None:
                total += int(mb.get(title) or cost)
        return total
    except Exception as err:  # noqa: BLE001
        _info("can't count what sleep would free (%s); counting 0", err)
        return 0


def _memory_snapshot() -> Dict[str, Any]:
    from backend import memory_pressure

    return memory_pressure.snapshot()


def _memory_candidates() -> List[Dict[str, Any]]:
    """:func:`_fallback_candidates`, the biggest by memory first."""
    try:
        from backend.web.core import launch_gate as _gate

        mb, _peak = _gate.session_sizes()
    except Exception:  # noqa: BLE001
        mb = {}
    cands = _fallback_candidates(limit=0)
    cands.sort(key=lambda c: (-int(mb.get(c["title"]) or 0), not c["spawned"]))
    return cands[:5]


def _note(kind: str, text: str, key: str = "") -> None:
    """Keep the decision for :func:`memory_status`; log it when it changes
    (its ``kind`` + ``key``, so a ticking second count is not a new line)."""
    with _LOCK:
        _MEM["decision"], _MEM["kind"] = text, kind
        _MEM["step"] = 3 if kind in ("low", "critical") else None
        prev = _MEM["logged"]
        first = prev != kind + "|" + key
        _MEM["logged"] = kind + "|" + key
    # "ok" is news only after something else (the server starting calm is not)
    if first and kind != "unknown" and (kind != "ok" or prev):
        _info("%s", text)


def memory_tick(
    now: float,
    *,
    snap: Optional[Dict[str, Any]] = None,
    sleepable_mb: Optional[Callable[[], int]] = None,
    srv: Any = None,
) -> List[Dict[str, Any]]:
    """The memory side of one look: step 3 when :func:`memory_due` says so,
    on the biggest movable sessions → the proposals/moves made."""
    try:
        snap = _memory_snapshot() if snap is None else snap
    except Exception as err:  # noqa: BLE001
        _note("unknown", "memory can't be read (%s)" % err)
        return []
    count = sleepable_mb or (lambda: _sleepable_mb(now, srv))
    with _LOCK:
        due, why, kind = memory_due(_MEM, snap, now, count)
    if not due:
        _note(kind, why)
        return []
    cands = _memory_candidates()
    made = consider(cands, cause="this computer is short on memory")
    if made:
        m = made[0]
        result = "%s %s to %s" % (
            "moving" if m.get("mode") == "on" else "proposed moving",
            m["title"],
            m.get("label") or m["device"],
        )
        _note(
            kind,
            "step 3 (move sessions to another computer): %s; %s" % (why, result),
            result,
        )
    else:
        _note(
            kind,
            "step 3 (move sessions to another computer): %s; nothing moves now "
            "(%s)"
            % (
                why,
                (
                    "%d session(s) between turns, but none has a computer that "
                    "takes it and does it clearly better, or each was "
                    "considered in the last %d min" % (len(cands), COOLDOWN // 60)
                    if cands
                    else "no session may move: each is working, asking, open on "
                    "screen or shared from a peer"
                ),
            ),
            "none" if cands else "no-candidates",
        )
    return made


def memory_status() -> Dict[str, Any]:
    """The memory side's last decision: ``{"step": 3 | None, "kind",
    "decision", "low_since"}`` (``step`` 3 while step 3 is due)."""
    with _LOCK:
        return {
            "step": _MEM["step"],
            "kind": _MEM["kind"],
            "decision": _MEM["decision"],
            "low_since": _MEM["low_since"],
        }


# --------------------------------------------------------------------------- #
# the watch
# --------------------------------------------------------------------------- #
def _cpu_note(kind: str, text: str, key: str = "") -> None:
    """:func:`_note` for the CPU side (its own state and log key)."""
    with _LOCK:
        _CPU["decision"], _CPU["kind"] = text, kind
        _CPU["step"] = 3 if kind == "busy" else None
        prev = _CPU["logged"]
        first = prev != kind + "|" + key
        _CPU["logged"] = kind + "|" + key
    if first and kind != "unknown" and (kind != "ok" or prev):
        _info("%s", text)


def _cpu_episode_key(now: Optional[float] = None) -> str:
    """Which easing episode a CPU decision belongs to: the open episode's id
    (core.memory_episode: it lasts until memory and CPU have both read fine
    for a minute), else the busy stretch (when the CPU turned busy). ""
    when neither is known."""
    try:
        from backend.web.core import memory_episode as _ep

        with _ep.EPISODES._lock:
            op = _ep.EPISODES.open
            if op and op.get("id"):
                return "episode:%s" % op["id"]
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import cpu_level as _cpu

        since = _cpu.read(now).get("since")
        return "" if since is None else "busy:%.3f" % float(since)
    except Exception:  # noqa: BLE001
        return ""


def _cpu_declined(now: float) -> bool:
    """Whether the person said no to a CPU proposal in this episode."""
    with _LOCK:
        got = _CPU.get("declined") or ""
    return bool(got) and got == _cpu_episode_key(now)


def _cpu_candidates(heavy: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Step 3's candidates for CPU: :func:`_fallback_candidates` plus
    fair-share's heavy sessions at a turn boundary, the most CPU first
    (core.cpu_level's sample, else fair-share's rate), agent-started ones
    first among equals. Only a session MEASURED at
    :data:`cpu_level.CANDIDATE_MIN_CORES` or more is one: an unmeasured one,
    or one using less, could not ease the CPU by moving. Each carries
    ``cores``."""
    from backend.web.core import cpu_level as _cpu

    use = _cpu.session_cpu()
    out: Dict[str, Dict[str, Any]] = {}
    for c in _fallback_candidates(limit=0):
        out[c["title"]] = dict(c)
    for h in heavy or []:
        t = str(h.get("title") or "")
        if not t or "::" in t or not h.get("background") or not h.get("turn_idle"):
            continue
        rec = out.setdefault(
            t, {"title": t, "background": True, "turn_idle": True, "spawned": False}
        )
        if isinstance(h.get("cores"), (int, float)):
            rec.setdefault("fs_cores", float(h["cores"]))
    cands = []
    for t, c in out.items():
        cores = use.get(t)
        if cores is None:
            cores = c.pop("fs_cores", None)
        else:
            c.pop("fs_cores", None)
        if cores is None or float(cores) < _cpu.CANDIDATE_MIN_CORES:
            continue
        c["cores"] = round(float(cores), 2)
        cands.append(c)
    cands.sort(key=lambda c: (-c["cores"], not c.get("spawned")))
    return cands[:5]


def _cpu_tick(now: float) -> List[Dict[str, Any]]:
    """The CPU side of one look (T-146): step 3 for CPU once the ladder's CPU
    level has read busy for :data:`SUSTAIN` s, on the movable session using
    the most CPU. A shorter busy only primes the per-session sample.

    It proposes nothing while MindFlock's own sessions are not a meaningful
    part of the load (:func:`cpu_level.ours`: a build in the person's own
    terminal is not eased by moving a session), and nothing more in an
    episode where the person already said no to a CPU proposal."""
    from backend.web.core import cpu_level as _cpu

    r = _cpu.read(now)
    lvl = str(r.get("level") or "unknown")
    if lvl != "busy":
        _cpu_note(
            "ok" if lvl == "ok" else "unknown",
            "the CPU is ok" if lvl == "ok" else "the CPU can't be read",
        )
        return []
    _cpu.sample(now)
    since = r.get("since")
    held = now - float(since) if since is not None else 0.0
    why = r.get("why") or "busy"
    if held < SUSTAIN:
        _cpu_note(
            "waiting",
            "the CPU is busy for %ds (%s): step 3 waits until it has been busy "
            "for %ds" % (int(held), why, int(SUSTAIN)),
        )
        return []
    lead = (
        "step 3 (move sessions to another device): the CPU has been busy for %ds (%s)"
        % (
            int(held),
            why,
        )
    )
    heavy: List[Dict[str, Any]] = []
    if _fair_share_handles_cpu():
        try:
            from backend.web.core import placement_headroom as _hr

            heavy = list(_hr.headroom().get("heavy") or [])
        except Exception:  # noqa: BLE001 — fair-share's list is a bonus
            heavy = []
    share = _cpu.ours(
        now,
        extra={
            str(h.get("title")): float(h["cores"])
            for h in heavy
            if h.get("title") and isinstance(h.get("cores"), (int, float))
        },
    )
    if not share.get("meaningful"):
        _cpu_note(
            "outside",
            "%s; nothing proposed: %s, so the load is not MindFlock's to ease"
            % (lead, share.get("words") or "MindFlock's share is unknown"),
            "outside",
        )
        return []
    if _cpu_declined(now):
        _cpu_note(
            "declined",
            "%s; nothing proposed: you said no to moving a session for the CPU "
            "in this episode" % lead,
            "declined",
        )
        return []
    cands = _cpu_candidates(heavy)
    made = consider(cands, cause=CPU_CAUSE)
    if made:
        m = made[0]
        result = "%s %s to %s" % (
            "moving" if m.get("mode") == "on" else "proposed moving",
            m["title"],
            m.get("label") or m["device"],
        )
        _cpu_note("busy", "%s; %s" % (lead, result), result)
    else:
        _cpu_note(
            "busy",
            "%s; nothing moves now (%s)"
            % (
                lead,
                (
                    "%d session(s) between turns, but none has a device that "
                    "takes it and does it clearly better, or each was "
                    "considered in the last %d min" % (len(cands), COOLDOWN // 60)
                    if cands
                    else "no session between turns uses %.1f core or more, "
                    "or each is working, asking, open on screen or shared "
                    "from a peer" % _cpu.CANDIDATE_MIN_CORES
                ),
            ),
            "none" if cands else "no-candidates",
        )
    return made


def cpu_status() -> Dict[str, Any]:
    """The CPU side's last decision: ``{"step": 3 | None, "kind",
    "decision"}`` (``step`` 3 while step 3 is due for CPU)."""
    with _LOCK:
        return {
            "step": _CPU["step"],
            "kind": _CPU["kind"],
            "decision": _CPU["decision"],
        }


def tick(
    now: Optional[float] = None,
    *,
    snap: Optional[Dict[str, Any]] = None,
    sleepable_mb: Optional[Callable[[], int]] = None,
) -> List[Dict[str, Any]]:
    """One look at this machine (the loop calls it every :data:`TICK` s):
    memory first, then the CPU (both on every OS). One move or proposal per
    look at most: memory's goes first. ``snap``/``sleepable_mb``: tests."""
    from backend.web.core import placement_store as _store

    now = time.time() if now is None else now
    expire()
    if _store.load().get("auto_move") == "off":
        with _LOCK:
            _MEM["low_since"] = None
        return []
    made = memory_tick(now, snap=snap, sleepable_mb=sleepable_mb)
    if made:
        return made
    return _cpu_tick(now)


async def loop() -> None:
    from backend.web.core import placement_handoff as _h

    # A wake that moves the session (wake_there) starts its move from a
    # worker thread: on this, the server's loop.
    _h.remember_loop()
    while True:
        try:
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(TICK)


def _reset_for_tests() -> None:
    with _LOCK:
        _PROPOSALS.clear()
    _RECENT.clear()
    _STATE.update(last_move=0.0)
    _MEM.update(low_since=None, decision="", kind="", step=None, logged="")
    _CPU.update(decision="", kind="", step=None, logged="", declined="")
    _SEEN.update(sessions=False)
    _moves()._reset_for_tests()
