"""Moving work off an overloaded machine (docs/placement.md "Offload").

Two ways in, one decision:

* fair-share (the local scheduler) calls :func:`placement.offer_offload`
  with its ``heavy`` sessions that are background AND at a turn boundary,
  when this machine stays overloaded;
* without fair-share, :func:`tick` watches the headroom itself: CPU
  ``overloaded`` (or no room for another session) for :data:`SUSTAIN` s.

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
from typing import Any, Dict, List, Optional

SUSTAIN = 180.0
COOLDOWN = 1800.0
TICK = 30.0
#: One automatic move per this many seconds, machine-wide.
PACE = 300.0

_LOCK = threading.Lock()
_STATE: Dict[str, Any] = {"over_since": 0.0, "last_move": 0.0}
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
    }


def _fallback_candidates() -> List[Dict[str, Any]]:
    """Without fair-share's measurements: idle sessions nobody has open,
    agent-started ones first."""
    from backend.web.core import placement_handoff as _h

    out = []
    for r in _rows():
        t = str(r.get("title") or "")
        if not t or "::" in t or r.get("viewers") or _h.turn_boundary(r):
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
    return out[:5]


def proposals() -> List[Dict[str, Any]]:
    with _LOCK:
        return sorted((dict(p) for p in _PROPOSALS.values()), key=lambda p: -p["at"])


def dismiss(pid: str) -> bool:
    with _LOCK:
        p = _PROPOSALS.pop(pid, None)
    if p:
        from backend.web.core import placement_log as _log

        _log.record("move.dismissed", p["title"], p["device"], "you said no", id=pid)
    return p is not None


def accept(pid: str, *, unchecked_ok: bool = False) -> Optional[Dict[str, Any]]:
    """The person said Move it. What couldn't be checked (a prompt box this
    agent's CLI can't read, a fence) is asked first — the same question as
    the Move dialog: ``{code: "unchecked", ask: true, …}``, and the proposal
    stays, so "Move anyway" (``unchecked_ok``) accepts it again."""
    from backend.web.core import placement_handoff as _h

    with _LOCK:
        p = _PROPOSALS.get(pid)
    if not p:
        return None
    try:
        _h.checks(p["title"], unchecked_ok=unchecked_ok)
    except _h.Refusal as r:
        if r.code == "unchecked":
            return dict(r.body(), ask=True, refused=True)
        # Any other refusal: the move below says it (and logs it).
    with _LOCK:
        p = _PROPOSALS.pop(pid, None)
    if not p:
        return None
    _STATE["last_move"] = time.time()
    return _h.start_background(
        p["title"],
        p["device"],
        auto=False,
        reason=p["reason"] + " (you confirmed)",
        unchecked_ok=unchecked_ok,
    )


def consider(
    heavy: List[Dict[str, Any]], *, mode: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Decide for each candidate (see the module docstring). Returns the
    proposals/moves made: ``[{title, device, reason, mode, id?}]``."""
    from backend.web.core import placement as _placement
    from backend.web.core import placement_log as _log
    from backend.web.core import placement_store as _store

    mode = mode or _store.load().get("auto_move") or "ask"
    now = time.time()
    made: List[Dict[str, Any]] = []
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
        reason = "%s is overloaded; %s" % ("this machine", decision["reason"])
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
                    "reason": reason,
                    "mode": "on",
                }
            )
            break  # one at a time
        pid = uuid.uuid4().hex[:10]
        prop = {
            "id": pid,
            "title": title,
            "device": decision["device"],
            "label": decision["label"],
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
        made.append(dict(prop, mode="ask"))
        break  # one proposal at a time
    return made


def overloaded(h: Dict[str, Any]) -> bool:
    cpu = (h.get("cpu") or {}).get("level")
    return cpu == "overloaded" or h.get("room_for") == 0


def _fair_share_drives() -> bool:
    try:
        from backend.web.core import fair_share as _fs  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return False
    return callable(getattr(_fs, "offload_candidates", None)) or callable(
        getattr(_fs, "headroom", None)
    )


def tick(now: Optional[float] = None) -> List[Dict[str, Any]]:
    """One look at this machine (the loop calls it every :data:`TICK` s)."""
    from backend.web.core import placement_headroom as _hr
    from backend.web.core import placement_store as _store

    now = time.time() if now is None else now
    if _fair_share_drives():
        # fair-share watches this machine and calls placement.offer_offload
        # itself (docs/placement.md "The seam"): never both.
        _STATE["over_since"] = 0.0
        return []
    if _store.load().get("auto_move") == "off":
        _STATE["over_since"] = 0.0
        return []
    h = _hr.headroom()
    if not overloaded(h):
        _STATE["over_since"] = 0.0
        return []
    if not _STATE["over_since"]:
        _STATE["over_since"] = now
        return []
    if now - _STATE["over_since"] < SUSTAIN:
        return []
    heavy = [
        x for x in h.get("heavy") or [] if x.get("background") and x.get("turn_idle")
    ]
    return consider(heavy or _fallback_candidates())


async def loop() -> None:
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
    _STATE.update(over_since=0.0, last_move=0.0)
