"""Move a session's route on, addressed by the SESSION (docs/web-api.md
"A session's route"): ``POST /api/instances/{title}/route/{verb}``.

Route control is otherwise addressed by flight and stop id
(``/api/flights/{id}/steps/{sid}/retry`` …), which only ever reaches THIS
server — so a route that runs on another of the person's devices showed its
card here with every button off ("open it there"). This is the narrow way
across: it rides the namespaced title like every other per-session action
(``/api/instances/<device>::<title>/route/retry`` → the device proxy, one
hop, the person's own paired devices only; a peer's shared session answers
409 there, its rows middleware never forwards it). No flight or stop id
crosses devices as an ADDRESS: the owning device resolves the session's own
unfinished route and its CURRENT stop itself. The stop the card showed rides
along only as a guard (``step``): when the route has moved on since, the
answer is 409 ``moved_on`` and nothing happens.

The verbs are a fixed set — the Decisions card's: ``retry`` / ``skip`` a
failed stop, ``done`` (your step, a Verify confirm), ``resume`` (Carry on a
paused route), ``skip_paused`` (Skip the stop a paused route waits before,
then carry on). Editing a route's stops, its plan, start, jump, again, group
and attach stay local-only.
"""

from __future__ import annotations

from typing import Optional, Tuple

from backend.web.core import flights as _flights

#: What a card may ask of a session's route from another device.
VERBS = ("retry", "skip", "done", "resume", "skip_paused")


def _stop_of(flight: dict, verb: str) -> Tuple[Optional[dict], str]:
    """The stop ``verb`` acts on, now: ``(stop, refusal)`` — the refusal a
    sentence when the route is not where ``verb`` makes sense."""
    state = flight.get("state")
    steps = flight.get("steps") or []
    if verb in ("retry", "skip"):
        if state not in ("halted", "waiting_you"):
            return None, "its route isn't stopped on a failure now"
        lo, hi = _flights.current_group(flight)
        for k in range(lo, min(hi, len(steps))):
            ss = flight["step_states"][steps[k]["id"]]
            if ss.get("state") == "failed" or (ss.get("detail") or {}).get(
                "failed_reason"
            ):
                return steps[k], ""
        return _flights.waiting_step(flight), ""
    if verb == "done":
        if state != "waiting_you":
            return None, "its route isn't waiting for you now"
        return _flights.waiting_step(flight), ""
    if verb in ("resume", "skip_paused"):
        if state != "paused":
            return None, "its route isn't paused now"
        cur = int(flight.get("cursor") or 0)
        return (steps[cur] if 0 <= cur < len(steps) else None), ""
    return None, "unknown action"


def _carries_on(flight: dict) -> bool:
    """After a Skip on a paused route: whether it should carry on — a stop is
    left ahead and the next one is not a halt point (lib/flights
    ``skipCarriesOn``'s rule, here so the far device decides it)."""
    if flight.get("state") != "paused":
        return False
    steps = flight.get("steps") or []
    for k in range(int(flight.get("cursor") or 0), len(steps)):
        s = steps[k]
        ss = flight["step_states"].get(s["id"]) or {}
        if ss.get("state") in ("done", "skipped"):
            continue
        return not (s.get("halt") and not (ss.get("detail") or {}).get("halt_hit"))
    return False


def act(title: str, verb: str, seen_step: str = "", note: str = "") -> Tuple[int, dict]:
    """``verb`` on ``title``'s own route → ``(status, body)``: 200 ``{"ok",
    "flight"}`` (the session row's ``flight``, fresh), 400 ``bad_verb``, 404
    ``no_route``, 400 ``needs_step`` (no ``seen_step``: the guard is
    required), 409 ``moved_on`` (``seen_step`` is no longer the stop it
    would act on) / ``not_now`` / the route's own refusals. Blocking."""
    from backend.web.core import flight_driver as _driver

    if verb not in VERBS:
        return 400, {
            "error": "bad_verb",
            "detail": "a route can be moved on with %s" % ", ".join(VERBS),
        }
    if not seen_step:
        # The guard is not optional: an action always says which stop the
        # card showed, so a route that moved on is never moved twice.
        return 400, {
            "error": "needs_step",
            "detail": "Say which stop you saw (step) — the route may have moved on",
        }
    flight = _flights.for_session(title, unfinished_only=True)
    if flight is None:
        return 404, {"error": "no_route", "detail": "%s isn't on a route now" % title}
    stop, refusal = _stop_of(flight, verb)
    if refusal:
        return 409, {"error": "not_now", "detail": refusal.capitalize()}
    sid = str((stop or {}).get("id") or "")
    if sid != seen_step:
        return 409, {
            "error": "moved_on",
            "detail": "That stop has moved on — showing where the route is now",
            "step": sid,
        }
    try:
        if verb == "resume":
            _driver.operate(flight["id"], "resume")
        elif verb == "skip_paused":
            after = _driver.operate(flight["id"], "skip", sid)
            if _carries_on(after):
                _driver.operate(flight["id"], "resume")
        else:
            _driver.operate(flight["id"], verb, sid, note)
    except _flights.FlightError as err:
        return err.status, {"error": err.error, "detail": err.detail}
    return 200, {"ok": True, "flight": _flights.row_dto(title)}
