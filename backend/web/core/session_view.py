"""How urgent a session row is, and since when (SPEC §5.2, OD-88, T-182).

The sidebar is the fleet view: inside each computer's group the rows are
ordered by what waits on you, longest wait first. Every row of
``GET /api/instances`` carries two fields for that:

* ``urgency`` — the row's place in that order, ``0`` most urgent:

  ====  ====================  ===========================================
  0     waiting on you        asks you, paused on its route
  1     stopped or failing    failed, agent closed
  2     to check              review it
  3     working               working
  4     waiting to start      waits (memory, account limit, starting), moving
  5     idle                  idle
  6     finished              landed, asleep
  ====  ====================  ===========================================

  The first three are the Needs you groups (the words table's ``group`` of
  the row's state); the rest follow the row's state alone. The state is the
  one ``backend/words.py row_status`` reads, the same id the sidebar's
  status icon and ``mindflock ls`` show.

* ``since`` — when the row entered the state it is in (epoch seconds), or
  ``None`` when that is not known: the agent's last activity change, or
  when it was put to sleep.

The web reads the Needs you groups from the server's one list
(``GET /api/decisions``, frontend ``lib/oneList.ts``), never from
``urgency`` 0–2: a card's band and ``since`` win for a session on the list,
and a row that is not on it ranks no higher than working. ``urgency`` is for
readers with no list in hand (the CLI, a remote device's mirror).
"""

from __future__ import annotations

from typing import Iterable, Optional

from backend import words as _words

#: The order's names, index = urgency.
ORDER = (
    "waiting",
    "stopped",
    "check",
    "working",
    "starting",
    "idle",
    "finished",
)

#: A Needs you group (the words table) → its urgency.
_GROUP_URGENCY = {"waiting": 0, "stopped": 1, "check": 2}

#: A state with no Needs you group → its urgency.
_STATE_URGENCY = {
    "working": 3,
    "waiting": 4,
    "moving": 4,
    "idle": 5,
    "landed": 6,
    "asleep": 6,
}


def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def urgency_of(row: dict, state: Optional[str] = None) -> int:
    """The row's urgency (see the module table). ``state``: its state id
    when the caller already has it."""
    state = state or _words.state_of(row)
    group = (_words.STATES.get(state) or {}).get("group")
    if group in _GROUP_URGENCY:
        return _GROUP_URGENCY[group]
    return _STATE_URGENCY.get(state, 5)


def since_of(row: dict, state: Optional[str] = None) -> Optional[float]:
    """When the row entered its state (epoch seconds), or None."""
    state = state or _words.state_of(row)
    if state == "asleep":
        sleeping = row.get("sleeping")
        at = _num(sleeping.get("since")) if isinstance(sleeping, dict) else 0.0
        if at > 0:
            return at
    at = _num(row.get("activity_since"))
    return at if at > 0 else None


def fields(row: dict) -> dict:
    """``{"urgency", "since"}`` of one row."""
    try:
        state = _words.state_of(row)
    except Exception:  # noqa: BLE001 — a half-built row ranks as idle
        return {"urgency": 5, "since": None}
    return {"urgency": urgency_of(row, state), "since": since_of(row, state)}


def overlay(rows: Iterable[dict]) -> None:
    """Stamp ``urgency`` and ``since`` on this device's rows, in place.

    Run last in the listing, after the overlays that change a row's state
    (asleep, quiet), so the two fields read the row as it is served. A
    remote device's or a peer's row keeps what its own server stamped."""
    for row in rows:
        if not isinstance(row, dict) or row.get("device"):
            continue
        row.update(fields(row))
