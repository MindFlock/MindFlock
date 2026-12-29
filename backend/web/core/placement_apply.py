"""Auto placement applied to a create (``POST /api/instances`` with
``place: "auto"``; docs/placement.md "Zero friction").

:func:`place_create` runs at the top of
:func:`backend.web.core.session_create.create_requested`, before the launch
gate (a start the other device takes never queues for THIS machine's
memory). It asks :func:`placement.where`; when the pick is another device
it forwards the create there — the same ``POST /api/instances`` a session
sent with ``send_session`` rides, title stepped past a name taken there —
with the folder translated to THAT device's checkout of the same repository
(matched by remote URL through its ``GET /api/repos/find``). Everything that
names this device's own state is dropped from the forwarded body: an
account (``profile_id`` — the other device signs in with its own; a login
is never copied), a local parent, launch args.

The answer is the device's 202 with the title namespaced
(``<device>::<title>``) and ``placement`` — the decision with its one
sentence — so every caller (the New dialog, the phone, an agent) shows
where it went and why. A create that stays here gets the same
``placement`` block added to its own 202. Every decision is one row of the
decision log (:mod:`placement_log`).

Never in the way: any failure (no decision, the device refusing or not
answering) falls back to starting the session HERE, and says so in the
reason (``fell_back``).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi.responses import JSONResponse

#: Create keys that name THIS device's own state; never forwarded.
_LOCAL_ONLY = (
    "repo_path",
    "profile_id",
    "profile_model",
    "launch_args",
    "extra_launch_args",
    "parent",
    "fence",
    "playbook",
    "place",
    "placement_hints",
    "start_anyway",
    "base_ref",
    "base_branch",
    "continue_branch",
    "in_place",
    "init_repo",
    "provisioned",
)

FIND_TIMEOUT = 15.0


def _summary(decision: Dict[str, Any]) -> Dict[str, Any]:
    """The decision as callers show it (no per-factor detail)."""
    return {
        "device": decision.get("device") or "",
        "here": bool(decision.get("here")),
        "label": decision.get("label") or "",
        "reason": decision.get("reason") or "",
        "why": decision.get("why") or "",
        "blocked": bool(decision.get("blocked")),
        "candidates": [
            {
                k: c.get(k)
                for k in ("device", "label", "here", "eligible", "excluded", "score")
            }
            for c in decision.get("candidates") or []
        ],
    }


def with_decision(
    resp: JSONResponse, decision: Optional[Dict[str, Any]]
) -> JSONResponse:
    """``resp`` with ``placement`` added to its JSON body (2xx only)."""
    if decision is None or not (200 <= resp.status_code < 300):
        return resp
    try:
        body = json.loads(bytes(resp.body).decode("utf-8"))
    except Exception:  # noqa: BLE001 — not JSON: leave it
        return resp
    if not isinstance(body, dict):
        return resp
    body["placement"] = _summary(decision)
    return JSONResponse(body, status_code=resp.status_code)


def _device(key: str) -> Optional[dict]:
    """``key`` when it is one of the person's own linked devices (never a
    node that merely shares the tailnet), else None."""
    from backend.web.core import placement_exchange as _x

    for d in _x.linked():
        if d.get("key") == key:
            return d
    return None


async def _target_path(dev: dict, repo_key: str) -> str:
    """The device's checkout of ``repo_key`` (``host/owner/repo``), or ""."""
    from urllib.parse import quote

    from backend.web.core import remote as _remote

    url = "https://" + repo_key
    status, body = await _remote.get_json(
        dev, "/api/repos/find?url=" + quote(url, safe=""), FIND_TIMEOUT
    )
    if status != 200 or not isinstance(body, dict):
        return ""
    for m in body.get("matches") or []:
        if isinstance(m, dict) and m.get("path"):
            return str(m["path"])
    return ""


async def forward(
    dev: dict, payload: Dict[str, Any], decision: Dict[str, Any]
) -> Tuple[int, Dict[str, Any]]:
    """Start ``payload`` on ``dev`` → ``(status, body)``. Raises
    :class:`send_session.Refusal` when it cannot."""
    from backend.web.core import remote as _remote
    from backend.web.core import send_session as _send

    if not _remote.is_linked(dev):
        raise _send.Refusal(
            409,
            "not_linked",
            "%s is on your tailnet but is not one of your computers — nothing "
            "is started there" % dev.get("key", "that computer"),
        )
    needs = decision.get("needs") or {}
    body = {
        k: v
        for k, v in payload.items()
        if k not in _LOCAL_ONLY and not k.startswith("_")
    }
    if needs.get("repo") and not needs.get("general"):
        path = await _target_path(dev, needs["repo"])
        if not path:
            raise _send.Refusal(
                409,
                "repo_missing",
                "%s has no checkout of %s any more"
                % (dev["key"], needs.get("repo_name") or needs["repo"]),
            )
        body["repo_path"] = path
    elif payload.get("general") or not payload.get("repo_path"):
        body["general"] = True
    if isinstance(payload.get("route_start"), dict):
        # The route travels with its start (T-111). ``plan`` names no saved
        # route: a MindFlock that knows ``plan`` but not ``route_start``
        # refuses the create (no such route) instead of starting the
        # session without its route; one that knows it arms the route.
        body["plan"] = ROUTE_CARRIED
        body.pop("start_at", None)
    body["placed_by"] = {
        "from": _remote.self_identity().get("key", ""),
        "reason": decision.get("reason", "")[:300],
    }
    title = str(payload.get("title") or "").strip()
    if not title:
        from backend.web.core.session_create import title_from_prompt

        title = title_from_prompt(str(payload.get("prompt") or "")) or "untitled"
    name, resp = await _send._create(dev, title, body, "Nothing was started here")
    from backend.web.core import remote_origin as _remote_origin

    await asyncio.to_thread(_remote_origin.note_placed_out, dev["key"], name)
    await _remote.refresh_instances(dev["key"])
    out = dict(resp)
    out["title"] = _remote.join_title(dev["key"], name)
    out["device"] = dev["key"]
    out["remote_title"] = name
    return 202, out


async def place_create(
    payload: Dict[str, Any], *, person: str = ""
) -> Tuple[Optional[JSONResponse], Optional[Dict[str, Any]]]:
    """``(response, decision)``. ``response`` is set when the create went to
    another device (or was refused for a pin); None = continue here, adding
    ``decision`` (may be None) to the 202. Pops ``place``."""
    from backend.web.core import placement as _placement
    from backend.web.core import placement_log as _log

    place = str(payload.pop("place", "") or "").strip().lower()
    if place not in ("auto",):
        return None, None
    title = str(payload.get("title") or "")
    if payload.get("parent"):
        # A worker belongs with its lead (its branch is merged there).
        return None, None
    decision = await asyncio.to_thread(_placement.advise, dict(payload))
    if decision is None:
        return None, None
    if decision.get("here"):
        _log.record(
            "place", title, "", decision.get("reason", ""), needs=_needs_line(decision)
        )
        return None, decision
    dev = _device(decision["device"])
    if dev is None:
        decision = dict(
            decision,
            here=True,
            device="",
            reason="Auto → this computer: %s went offline" % decision.get("label"),
        )
        _log.record("place", title, "", decision["reason"], fell_back=True)
        return None, decision
    try:
        got, val = await _send_once(
            dev,
            payload,
            decision,
            name=_title_for(payload),
            how="create",
            kind="",
            person=person,
        )
    except Exception as err:  # noqa: BLE001 — never lose the start: run it here
        msg = getattr(err, "message", "") or str(err) or type(err).__name__
        decision = dict(
            decision,
            here=True,
            device="",
            reason="Auto → this computer: %s could not take it (%s)"
            % (decision.get("label"), msg[:200]),
            fell_back=True,
        )
        _log.record("place", title, "", decision["reason"], fell_back=True)
        return None, decision
    if got == "there":
        return _placed_answer(dev, val, decision, title, unanswered=True), decision
    if got == "unknown":
        return _unknown_answer(dev, val, decision), decision
    if got == "here":
        decision = dict(
            decision,
            here=True,
            device="",
            reason="Auto → this computer: %s %s" % (decision.get("label"), _NEVER_SAW),
            fell_back=True,
        )
        _log.record("place", title, "", decision["reason"], fell_back=True)
        return None, decision
    status, body = val
    body["placement"] = _summary(decision)
    _log.record(
        "place",
        body.get("title", title),
        dev["key"],
        decision.get("reason", ""),
        needs=_needs_line(decision),
    )
    return JSONResponse(body, status_code=status), decision


def _needs_line(decision: Dict[str, Any]) -> str:
    n = decision.get("needs") or {}
    bits = []
    if n.get("repo_name"):
        bits.append(n["repo_name"])
    if n.get("gpu"):
        bits.append("GPU")
    if n.get("heavy"):
        bits.append("heavy")
    bits += list(n.get("creds") or [])
    return ", ".join(bits)


# --------------------------------------------------------------------------- #
# Starts fair-share's gate hands over (placement.where)
# --------------------------------------------------------------------------- #
_LOOP: Dict[str, Any] = {"loop": None}


def set_loop(loop) -> None:
    """The server's event loop (routes.placement's lifespan sets it)."""
    _LOOP["loop"] = loop


def launch_elsewhere(
    payload: Dict[str, Any], decision: Dict[str, Any], *, on_fail=None
) -> bool:
    """Schedule ``payload``'s start on the decided device (from any thread).
    False = it cannot be scheduled (no loop): the caller keeps the start.
    A forward that fails later starts the session HERE instead, after
    ``on_fail()`` (which keeps the gate from handing it over again)."""
    loop = _LOOP.get("loop")
    if loop is None or loop.is_closed():
        return False

    async def _go() -> None:
        from backend.web.core import placement_log as _log
        from backend.web.core import session_create as _sc

        title = str(payload.get("title") or "")
        dev = _device(decision["device"])
        try:
            if dev is None:
                raise RuntimeError("%s went offline" % decision.get("label"))
            got, val = await _send_once(
                dev,
                dict(payload),
                decision,
                name=_title_for(payload),
                how="gate",
                kind="schedule",
            )
            if got == "there":
                _placed_answer(dev, val, decision, title, unanswered=True)
                return
            if got == "unknown":
                # Neither here nor lost: it waits for that device's answer
                # (settle_once) or a person's Start it here.
                _unknown_answer(dev, val, decision)
                return
            if got == "here":
                raise RuntimeError(_NEVER_SAW)
            _status, body = val
            _log.record(
                "place",
                body.get("title", title),
                dev["key"],
                decision.get("reason", ""),
                source_gate=True,
            )
        except Exception as err:  # noqa: BLE001 — never lose the start
            if on_fail is not None:
                try:
                    on_fail()
                except Exception:  # noqa: BLE001
                    pass
            msg = getattr(err, "message", "") or str(err) or type(err).__name__
            _log.record(
                "place",
                title,
                "",
                "Auto → this computer: %s could not take it (%s)"
                % (decision.get("label"), msg[:200]),
                fell_back=True,
            )
            try:
                # Back through the gate as the automatic start it was: it
                # starts or waits here (a person's create would be refused
                # for the low memory that sent it away, and lost).
                await _sc.create_result(dict(payload), auto="schedule")
            except Exception:  # noqa: BLE001
                pass

    try:
        asyncio.run_coroutine_threadsafe(_go(), loop)
    except Exception:  # noqa: BLE001
        return False
    return True


# --------------------------------------------------------------------------- #
# Automatic starts that would wait here (SPEC §13.1 step 1, T-111)
# --------------------------------------------------------------------------- #
#: The automatic starts (session.started's ``from``) that may start on
#: another device when this computer has no room for them now: an idea the
#: picker started, a scheduled start, an Incoming start, and a route's own
#: session when its route travels with it (``route_start``, T-111). A start
#: an agent made (``agent``) and a person's own (``new``) never are.
OFFER_FROM = ("idea", "schedule", "incoming", "route")
#: After a create got no answer at all: how many times the device is asked
#: whether the session exists there, and how long apart, before the start
#: runs here instead.
NO_ANSWER_PROBES = 3
NO_ANSWER_GAP_S = 5.0
#: How long one listing of the device's sessions may take.
LIST_TIMEOUT = 5.0


def held_stays(payload: Dict[str, Any], kind: str) -> str:
    """Why an automatic create that would wait here is NOT offered to
    another device ("" = it may be). A route's session stays unless its
    route travels with it (``route_start``) and needs nothing only this
    computer has (:func:`route_stays`); a worker stays with its lead; a
    start aimed at a computer (``place`` other than ``auto``, a ``device``)
    stays there; a ticket's start stays for what :func:`ticket_stays`
    names."""
    carried = payload.get("route_start")
    if kind == "flight" and not isinstance(carried, dict):
        return "its route is flown on this computer"
    if payload.get("parent"):
        return "a worker stays with its lead"
    place = str(payload.get("place") or "").strip().lower()
    if (place and place != "auto") or payload.get("device"):
        return "it was started for this computer"
    if payload.get("handoff") is not None or payload.get("run_member"):
        return "it starts here or not at all"
    if str(payload.get("from") or "") not in OFFER_FROM:
        return "only automatic starts go to another computer"
    if str(payload.get("from") or "") == "route" and not isinstance(carried, dict):
        return "its route is flown on this computer"
    if isinstance(carried, dict):
        plan = carried.get("plan") if isinstance(carried.get("plan"), dict) else {}
        why = route_stays(plan.get("steps") or [], carried.get("subject"))
        if why:
            return why
    if isinstance(payload.get("ticket"), dict):
        why = ticket_stays(payload["ticket"])
        if why:
            return why
    # Its effort level or launch flags can't travel (place_ticket or
    # checked_start decided): never forwarded, as every ``_`` key.
    why = str(payload.get("_launch_stays") or "")
    if why:
        return why
    return ""


def _needs_of(payload: Dict[str, Any]) -> Tuple[str, ...]:
    """What a receiving computer must say it can take for ``payload``
    (its report's ``starts``): ``route`` for a start carrying its route,
    ``ticket`` for a ticket's start, ``launch`` for one carrying its effort
    level and launch flags (``carried_launch``)."""
    out = []
    if isinstance(payload.get("route_start"), dict):
        out.append("route")
    if isinstance(payload.get("ticket"), dict):
        out.append("ticket")
    if isinstance(payload.get("carried_launch"), dict):
        out.append("launch")
    return tuple(out)


def _takes_starts(device: str) -> Tuple[str, ...]:
    """The ``starts`` a computer's last report lists (an older MindFlock
    lists none). Reads the exchanged reports: no network."""
    from backend.web.core import placement as _placement

    for c in _placement.candidates():
        if str(c.get("device") or "") == device and not c.get("here"):
            got = (c.get("report") or {}).get("starts")
            return tuple(str(x) for x in got) if isinstance(got, list) else ()
    return ()


def _alone() -> bool:
    """No linked device is connected: one computer, nothing to ask (an
    in-memory read; no probe, no network)."""
    from backend.web.core import placement_exchange as _x

    return not _x.linked()


#: title → the last "why it waits here" noted: a start that asks again on
#: every tick is one line in the log, not one per tick.
_NOTED: Dict[str, str] = {}


def _worth_a_note(title: str, why: str) -> bool:
    if _NOTED.get(title) == why:
        return False
    if len(_NOTED) > 500:
        _NOTED.clear()
    _NOTED[title] = why
    return True


def would_wait() -> bool:
    """Whether an automatic start would wait in the launch gate now (others
    already wait, or the gate says wait). Never raises (unknown = no)."""
    try:
        from backend.web.core import launch_gate as _gate

        if _gate.items():
            return True
        return _gate.decide("auto").get("decision") != "go"
    except Exception:  # noqa: BLE001
        return False


def _say_why_not(decision: Optional[Dict[str, Any]], why: Optional[List[str]]) -> None:
    """Puts one sentence in ``why``: what kept each other linked computer
    from taking a start ("mac-mini is on battery"). A start never stays here
    in silence while another computer is linked. Never raises."""
    if why is None or why:
        return
    try:
        from backend.web.core import placement as _placement

        rows = (decision or {}).get("candidates")
        if rows is None:
            # Not weighed at all: Auto is off here, or no other computer
            # that can take a start is answering.
            if _placement_auto_off():
                why.append("automatic placement is off on this computer")
                return
            rows = [
                {
                    "label": _placement.name_of(c),
                    "excluded": _placement.constraints({}, c),
                }
                for c in _placement.candidates()
                if not c.get("here")
            ]
        said = [
            "%s %s" % (r.get("label") or r.get("device"), r["excluded"])
            for r in rows
            if not r.get("here") and r.get("excluded")
        ]
        if said:
            why.append("; ".join(said))
    except Exception:  # noqa: BLE001 — a missing sentence never blocks a start
        return


def _placement_auto_off() -> bool:
    from backend.web.core import placement_store as _store

    return _store.load().get("auto") == "off"


def choose_held(
    payload: Dict[str, Any], why: Optional[List[str]] = None
) -> Optional[Dict[str, Any]]:
    """The device for an automatic start that has no room here, or None
    (wait here). Held to the target rules (only a device switched on to take
    sessions, memory ok, room, not on battery, an account with room:
    ``placement.auto_target_refusal``) and to everything ``task_for`` keeps
    here. When the score still says this computer (it does not know the
    start would wait here), the best device that passes is taken: waiting
    is never better than a device with room. A start carrying its route or
    a ticket goes only to a computer whose report says it can take one
    (``starts``, core.placement_caps): an older MindFlock is skipped, and
    ``why`` (when given) gets the sentence. Blocking, no network; None with
    one computer (``advise`` answers None there)."""
    from backend.web.core import placement as _placement

    decision = _placement.advise(dict(payload, spawned=True, automatic_move=True))
    if not decision or decision.get("blocked"):
        _say_why_not(decision, why)
        return None
    need = _needs_of(payload)
    old: List[str] = []
    lacks: List[str] = []

    def able(row: Dict[str, Any]) -> bool:
        if not need:
            return True
        have = _takes_starts(str(row.get("device") or ""))
        if all(n in have for n in need):
            return True
        old.append(str(row.get("label") or row.get("device") or ""))
        lacks.extend(n for n in need if n not in have)
        return False

    if not decision.get("here"):
        row = {"device": decision.get("device"), "label": decision.get("label")}
        if able(row):
            return decision
    rows = [
        r
        for r in decision.get("candidates") or []
        if not r.get("here")
        and r.get("eligible")
        and r.get("device") != decision.get("device")
        and able(r)
    ]
    if not rows:
        if old and why is not None:
            if "route" in lacks:
                what = "a start with its route"
            elif "ticket" in lacks:
                what = "a ticket's start"
            else:
                what = "a start's effort level and launch flags"
            why.append(
                "%s runs an older MindFlock that can't take %s yet"
                % (" and ".join(dict.fromkeys(old)), what)
            )
        else:
            _say_why_not(decision, why)
        return None
    best = sorted(rows, key=lambda r: (-(r.get("score") or 0), r.get("device") or ""))[
        0
    ]
    words = (
        "this computer has no room for it now; %s can take sessions and has room"
        % best["label"]
    )
    return dict(
        decision,
        here=False,
        device=best["device"],
        label=best["label"],
        why=words,
        reason="Auto → %s: %s" % (best["label"], words),
    )


def room_elsewhere() -> str:
    """The name of a device that could take an automatic start now (the
    Ideas picker asks before it waits for room here), or "". Blocking, no
    network, never raises; "" with one computer."""
    try:
        if _alone():
            return ""
        d = choose_held({"general": True, "prompt": "", "from": "idea"})
    except Exception:  # noqa: BLE001
        return ""
    return str(d.get("label") or d.get("device") or "") if d else ""


async def _listed_there(dev: dict, name: str) -> Optional[bool]:
    """Whether ``dev`` lists a session named ``name`` (its own sessions:
    another device asking gets only those): True / False, None when it does
    not answer."""
    from backend.web.core import remote as _remote

    status, body = await _remote.get_json(dev, "/api/instances", LIST_TIMEOUT)
    if status != 200:
        return None
    rows = body.get("instances") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        return None
    return any(isinstance(r, dict) and r.get("title") == name for r in rows)


async def _titles_there(dev: dict) -> Optional[List[str]]:
    """The names ``dev`` lists now, or None when it does not answer (or the
    read fails: the start goes on, settled without its list)."""
    from backend.web.core import remote as _remote

    try:
        status, body = await _remote.get_json(dev, "/api/instances", LIST_TIMEOUT)
    except Exception:  # noqa: BLE001
        return None
    if status != 200:
        return None
    rows = body.get("instances") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        return None
    return [str(r.get("title")) for r in rows if isinstance(r, dict) and r.get("title")]


def _near(names: Optional[List[str]], name: str) -> Optional[List[str]]:
    """Of ``names``, those a create of ``name`` could end up as (``name``,
    ``name-2``…): what an older device had before the create."""
    if names is None:
        return None
    return sorted(n for n in names if n == name or n.startswith(name + "-"))


async def _free_name(dev: dict, title: str) -> Tuple[str, Optional[bool]]:
    """``title``, stepped past a name ``dev`` already uses, so a create that
    then gets no answer can be looked for by its name → ``(name, answered)``."""
    from backend.web.core import send_session as _send

    name = title
    for n in range(_send.TITLE_TRIES):
        name = title if n == 0 else "%s-%d" % (title, n + 1)
        there = await _listed_there(dev, name)
        if there is None:
            return title, None
        if not there:
            return name, True
    return name, True


async def place_held(payload: Dict[str, Any], *, kind: str) -> Optional[JSONResponse]:
    """An automatic create that would wait in this computer's launch gate
    (Ideas, a scheduled start, an Incoming start, a route's own session
    carrying its route; :func:`held_stays` says which) starts on a device
    with room instead → that device's 202 (``title`` ``<device>::<name>``,
    ``device``, ``placement``, ``placed: true``), or None: create or queue
    it here as before.

    Never twice, never lost: a device that refuses (any answer but a 2xx)
    started nothing, so the start goes on here. The create carries a
    request id written here first (:func:`_send_once`); a device that does
    not answer it is asked about that id a few times
    (:func:`_after_no_answer`): started = placed there; never seen after
    every probe and a confirmed cancel = it goes on here; anything else =
    202 ``unknown: true`` with ``waiting`` ("Waiting to hear from mac-mini
    whether it started this"): not started here, kept on disk, settled when
    the device answers (:func:`settle_once`) or a person says Start it here
    (:func:`start_here`). With one computer nothing is asked (no
    network).

    ``route_start`` is taken out of ``payload`` here, whatever happens: a
    create that goes on here never carries it (its caller arms the route
    here itself), and only the copy sent to a device, or kept on disk for
    a start settled here later (:func:`_run_here`), holds it."""
    resp, _why = await place_held_why(payload, kind=kind)
    return resp


async def place_held_why(
    payload: Dict[str, Any], *, kind: str
) -> Tuple[Optional[JSONResponse], str]:
    """:func:`place_held` → ``(response, why)``: ``why`` says in words why
    a start that stays here stays ("" when nothing was asked: one
    computer, room here, a start settled here)."""
    from backend.web.core import placement_log as _log
    from backend.web.core import send_session as _send

    carried = payload.pop("route_start", None)
    if _STAY_HERE.get():
        # A start settled HERE (its device never saw it, or a person said
        # Start it here): never offered to a device again.
        return None, ""
    full = dict(payload)
    if isinstance(carried, dict):
        full["route_start"] = carried
    # ``sent`` is what may leave; ``full`` keeps the person's own agent
    # command for a start that ends up here.
    sent, cant = checked_start(full)
    if cant:
        full["_launch_stays"] = cant
    title = str(payload.get("title") or "").strip()
    stays = held_stays(full, kind)
    told = kind in ("flight", "ticket") or isinstance(carried, dict)
    if (stays and not told) or _alone():
        return None, ""
    if not await asyncio.to_thread(would_wait):
        return None, ""
    if not title:
        # A route's start has no name yet: every line about it says which.
        from backend.web.core.session_create import title_from_prompt

        title = title_from_prompt(str(payload.get("prompt") or "")) or "untitled"
    if stays:
        # Decided here, with its reason, once it would wait: a route flown
        # here, or a start that needs what only this computer has.
        decision = await asyncio.to_thread(choose_held, full)
        if decision is not None:
            _log.record(
                "place",
                title,
                "",
                "Auto → this computer: %s (it waits here for room)" % stays,
                held=True,
            )
        return None, stays
    old: List[str] = []
    decision = await asyncio.to_thread(choose_held, sent, old)
    if decision is None:
        if old and _worth_a_note(title, old[0]):
            _log.record(
                "place",
                title,
                "",
                "Auto → this computer: %s (it waits here for room)" % old[0],
                held=True,
            )
        return None, old[0] if old else ""
    dev = _device(decision["device"])
    if dev is None:
        return None, "%s went offline" % decision.get("label")
    body = dict(sent)
    name, answered = await _free_name(dev, title)
    if answered is None:
        why = "%s is not answering" % decision.get("label")
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s (it waits here for room)" % why,
            fell_back=True,
            held=True,
        )
        return None, why
    body["title"] = name
    try:
        got, val = await _send_once(
            dev,
            body,
            decision,
            name=name,
            how="held",
            kind=kind,
            here=full,
            before=[],  # _free_name: the device did not list this name
        )
    except Exception as err:  # noqa: BLE001 — never lose the start: here
        msg = (
            (err.message or err.code)
            if isinstance(err, _send.Refusal)
            else (str(err) or type(err).__name__)
        )
        why = "%s could not take it (%s)" % (decision.get("label"), msg[:200])
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s; it waits here for room" % why,
            fell_back=True,
            held=True,
        )
        return None, why
    if got == "there":
        return _placed_answer(dev, val, decision, title, unanswered=True), ""
    if got == "unknown":
        return _unknown_answer(dev, val, decision), ""
    if got == "here":
        why = "%s %s" % (decision.get("label"), _NEVER_SAW)
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s (it waits here for room)" % why,
            fell_back=True,
            held=True,
        )
        return None, why
    status, out = val
    out["placement"] = _summary(decision)
    out["placed"] = True
    _log.record(
        "place",
        out.get("title", title),
        dev["key"],
        decision.get("reason", ""),
        needs=_needs_line(decision),
        held=True,
    )
    return JSONResponse(out, status_code=status), ""


def _placed_answer(
    dev: dict, name: str, decision: Dict[str, Any], title: str, *, unanswered: bool
) -> JSONResponse:
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote

    out = {
        "title": _remote.join_title(dev["key"], name),
        "device": dev["key"],
        "remote_title": name,
        "placement": _summary(decision),
        "placed": True,
    }
    _log.record(
        "place",
        out["title"],
        dev["key"],
        decision.get("reason", "")
        + (" (it did not answer the start, then listed it)" if unanswered else ""),
        needs=_needs_line(decision),
        held=True,
    )
    return JSONResponse(out, status_code=202)


def placed_alive(title: str) -> Optional[bool]:
    """For a ``<device>::<name>`` session (one a start put on another
    device): True when that device lists it, False when the device's list
    is read and it is not there, None when that can't be told (not a
    device's title, the device not connected or not linked any more).
    Reads the mirror's cache: no network. Never raises."""
    try:
        from backend.web.core import remote as _remote

        if not _remote.is_remote_title(title):
            return None
        rec = _record_for_title(title)
        if rec is not None and rec.get("state") != "there":
            # A start whose device has not said whether it started it: can't
            # be told. Settled here: whether its session here still runs.
            if rec.get("state") == "here" and rec.get("started"):
                return _local_exists(str(rec.get("local_title") or ""))
            return None
        key, _sep, name = title.partition(_remote.NS)
        dev = _remote._DEVICES.get(key)
        if dev is None or not _remote._connected(dev) or not dev.get("instances_ok"):
            return None
        return any(
            isinstance(r, dict) and r.get("title") == name
            for r in dev.get("instances") or []
        )
    except Exception:  # noqa: BLE001
        return None


def placed_record(title: str, rid: str = "") -> Optional[dict]:
    """The start record behind a placed ``<device>::<name>`` (with ``id``):
    by its request id ``rid`` when known — a start settled there under
    another name keeps its id, not its name — else the newest start under
    that title (an older one of the same name may still be kept). None when
    none is kept (it started there over a week ago, or was never placed).
    Raises spawn_intent.StoreUnreadable when the file can't be read."""
    from backend.web.core import remote as _remote

    rec = _unsettled_get(rid) if rid else None
    if rec is not None:
        return rec
    key, _sep, name = title.partition(_remote.NS)
    with _U_LOCK:
        data = _u_load()
    hits = [
        dict(r, id=i)
        for i, r in data.items()
        if r.get("device") == key and r.get("name") == name
    ]
    return max(hits, key=lambda r: float(r.get("since") or 0)) if hits else None


# --------------------------------------------------------------------------- #
# A start that carries its route and its ticket (T-111, SPEC §13.1 step 1)
# --------------------------------------------------------------------------- #
# A route's own session (core.flight_driver.start, a timer's or a trigger's
# route) and an Incoming ticket's session (the ticket pipeline) may start on
# another computer when this one has no room, as ideas do: the same
# :func:`place_held`, the same rules, the same request id and settling.
#
# The create sent there carries the route as plain data (``route_start``:
# the plan's stops and where the flight starts) and the ticket's few facts
# (``ticket``: its source, id, name, link; never a credential: the prompt
# was built here, from the ticket). The receiving computer arms the route on
# the new session's title BEFORE it creates the session
# (:func:`receive_carried`), inside the create's own receipt, so:
#
# * a repeat of the create (same request id) replays its answer and arms
#   nothing again;
# * a restart there after the route is armed but before the session exists
#   leaves a receipt that answers "never seen": the sending computer cancels
#   it, which cancels that route too (:func:`received_cancel`), and the
#   start goes on here with its route armed here (:func:`_run_here`);
# * a restart there after the session exists answers "started": it flies
#   there, and this computer never arms it.
#
# The sending computer arms nothing until it knows the start stayed: exactly
# one computer flies the route. An older MindFlock never gets one: it is
# skipped (its report lists no ``starts``), and the create's ``plan`` names
# no saved route, so one that knows ``plan`` but not ``route_start``
# refuses it rather than start the session without its route.
#: What a computer says it can receive with a forwarded start (its
#: capability report's ``starts``, core.placement_caps): its route, a
#: ticket, a ticket's effort level and launch flags (``carried_launch``).
STARTS = ("route", "ticket", "launch")
#: The shape of ``carried_launch``: ``{v, effort, flags}``.
LAUNCH_V = 1
#: The ``plan`` a forwarded start with a route carries (see above).
ROUTE_CARRIED = "carried:route"
#: The shape of ``route_start``.
CARRY_V = 1
#: Who started a route whose session may start on another computer: a timer,
#: Incoming, a push to main, red checks on main, a hook. A person's
#: (``user``) and an agent's (``agent:…``) stay here.
CARRY_BY = ("schedule", "intake", "main_push", "main_red", "hook")
#: Stops that need this computer: what they would need there never leaves
#: it (a tracker's sign-in, a secret header, a call to this computer).
_LISTENING_KINDS = ("listen", "someone")


def route_stays(steps: List[dict], subject: Optional[dict] = None) -> str:
    """Why a route with ``steps`` must be flown on this computer ("" = it
    may be flown on another): it needs something only this computer has,
    and that is never sent (SPEC §13.1; a tracker's or an account's
    credential never leaves). Pure."""
    kind = str((subject or {}).get("kind") or "")
    for st in steps or []:
        if not isinstance(st, dict):
            continue
        k = str(st.get("kind") or "")
        cfg = st.get("config") if isinstance(st.get("config"), dict) else {}
        title = str(st.get("title") or k)
        if k == "ticket" and kind in ("ticket", "issue"):
            return (
                "its route updates the ticket (%s), and only this computer "
                "signs in to the tracker" % title
            )
        if k == "call" and str(cfg.get("headers") or "").strip():
            return (
                "its route's %s call sends headers that may hold a secret, and "
                "those never leave this computer" % title
            )
        if k in _LISTENING_KINDS:
            return "its route waits at %s for a call to this computer" % title
    return ""


def ticket_stays(ticket: Dict[str, Any]) -> str:
    """Why a ticket's start must stay on this computer ("" = it may start
    on another), from what the pipeline knows here: files attached to it
    (downloaded here, after the start), a repository with no remote address,
    its branch already holding work here, red zones set here for its
    repository. Pure."""
    n = ticket.get("attachments")
    if isinstance(n, int) and n > 0:
        return (
            "its ticket has %d attached file%s, and they are downloaded only on "
            "this computer" % (n, "" if n == 1 else "s")
        )
    if not str(ticket.get("repo_url") or "").strip():
        return "its repository has no remote address, so only this computer has it"
    if ticket.get("branch_here"):
        return "its branch %s already has work on this computer" % (
            ticket.get("branch") or "for it"
        )
    if ticket.get("follows"):
        return "it follows up on %s, on this computer" % ticket["follows"]
    if ticket.get("red_zones"):
        return "its repository has red zones or Plan first set on this computer"
    return ""


def route_block(
    plan: Dict[str, Any],
    *,
    by: str,
    start_at: str = "",
    subject: Optional[dict] = None,
    start_on: str = "now",
    seeded: bool = False,
    no_prompt: bool = False,
    note: str = "",
    auto: bool = False,
) -> Dict[str, Any]:
    """``route_start``: the route a start carries to another computer, as
    plain data — the plan's stops (and its name), where the flight starts,
    who started it, what it is about. No credential, no path of this
    computer (the session's folder is translated by :func:`forward`)."""
    import copy

    return {
        "v": CARRY_V,
        "plan": {
            "id": str(plan.get("id") or ""),
            "name": str(plan.get("name") or ""),
            "steps": copy.deepcopy(list(plan.get("steps") or [])),
        },
        "start_at": str(start_at or ""),
        "subject": dict(subject or {}),
        "by": str(by or ""),
        "start_on": str(start_on or "now"),
        "seeded": bool(seeded),
        "no_prompt": bool(no_prompt),
        "note": str(note or "")[:1000],
        "auto": bool(auto),
    }


def placed_out(title: str) -> bool:
    """Whether a create answered with ``title`` started (or may have
    started) on another computer: ``<device>::<name>``."""
    from backend.web.core import remote as _remote

    return bool(title) and _remote.is_remote_title(title)


def _bad_carried(error: str, code: str = "bad_route", status: int = 400):
    return JSONResponse(
        {"error": error, "code": code, "field": "route_start"}, status_code=status
    )


def _carried_plan(block: Dict[str, Any]) -> Tuple[Optional[dict], str]:
    """The plan inside ``block`` checked as a saved route is → ``(plan,
    "")`` or ``(None, why)``. Its trigger is not carried: the start is."""
    from backend.web.core import flights as _flights

    raw = block.get("plan") if isinstance(block.get("plan"), dict) else None
    if raw is None:
        return None, "it carries no route"
    try:
        plan = _flights.normalize_plan(
            {
                "name": str(raw.get("name") or "") or "Carried route",
                "steps": raw.get("steps"),
                "trigger": {"kind": "manual"},
            },
            strict=True,
        )
    except _flights.PlanError as err:
        return None, "its route can't be flown here (%s)" % (
            getattr(err, "detail", "") or str(err)
        )
    plan["id"] = str(raw.get("id") or "")[:64]
    return plan, ""


def arm_carried(
    title: str, block: Dict[str, Any], *, repo: str = "", check: bool = True
) -> Tuple[Optional[dict], str, int]:
    """Arm the route ``block`` carries on ``title`` BEFORE that session
    exists (as Incoming arms its route: the session, when it is made, flies
    it; one that never comes is cancelled by the driver's gone clock) →
    ``(flight, "", 0)`` or ``(None, why, status)``. ``check``: the route's
    own pre-checks against ``repo`` first (a stop this computer can't fly
    refuses the start: nothing is armed). Blocking."""
    from backend.web.core import flights as _flights

    if not isinstance(block, dict) or block.get("v") != CARRY_V:
        return None, "it carries a route in a shape this MindFlock can't read", 400
    if not title:
        return None, "a start with its route needs a session name", 400
    plan, why = _carried_plan(block)
    if plan is None:
        return None, why, 400
    start_at = str(block.get("start_at") or "")
    try:
        _flights.start_cursor(plan, start_at)
    except _flights.FlightError as err:
        return None, err.detail or err.error, 400
    if check:
        from backend.web.core import flight_driver as _driver

        try:
            problems = _driver._preflight_safe(
                plan, repo=repo, session=None, attach=False, start_at=start_at
            )
        except _flights.FlightError as err:
            return None, err.detail or err.error, 400
        if problems:
            return (
                None,
                "its route can't be flown here: %s"
                % (problems[0].get("detail") or "a stop can't start"),
                400,
            )
    held = _flights.for_session(title)
    if held is not None:
        # The sender steps past a name taken here (send_session._title_taken).
        return (
            None,
            "a session named %s already exists (a route waits for it)" % title,
            409,
        )
    by = str(block.get("by") or "")
    if by not in CARRY_BY:
        by = "hook"  # an automatic start, whatever an odd sender says
    try:
        flight = _flights.take_off(
            plan,
            session=title,
            subject=(
                block.get("subject") if isinstance(block.get("subject"), dict) else None
            ),
            by=by,
            start_at=start_at,
            seeded=bool(block.get("seeded")),
            start_on=_flights.normalize_start_on(block.get("start_on")),
            note=str(block.get("note") or ""),
            auto=bool(block.get("auto")),
        )
    except _flights.FlightError as err:
        return None, err.detail or err.error, int(err.status or 409)
    if block.get("no_prompt") and flight.get("steps"):
        first = flight["steps"][0]["id"]
        after = _flights.mutate(
            flight["id"],
            lambda x: x["step_states"][first]["detail"].update(no_prompt=True),
        )
        flight = after or flight
    return flight, "", 0


def disarm_carried(flight_id: str, reason: str) -> None:
    """Cancel a route armed for a start that did not happen (its create
    was refused, or the computer that sent it cancelled it). One whose
    session exists here is left alone: that session flies it. Never
    raises."""
    try:
        from backend.web.core import flights as _flights

        f = _flights.get(flight_id)
        if f is None or f.get("state") in _flights.FINAL:
            return
        if _local_exists(str(f.get("session") or "")):
            return
        _flights.mutate(flight_id, lambda x: _flights.op_cancel(x, reason[:300]))
    except Exception:  # noqa: BLE001
        pass


def receive_carried(
    payload: Dict[str, Any], sender: Optional[dict]
) -> Tuple[Optional[dict], Optional[JSONResponse]]:
    """(receiver) A create another computer of yours placed here, carrying
    its route (``route_start``) and its ticket (``ticket``): both are taken
    out of ``payload``, the route armed on the title now →
    ``(flight | None, refusal | None)``. A refusal (4xx) armed nothing and
    starts nothing: the sender starts it at home. ``sender``: the link that
    placed it (``{device, verified}``), None when the create did not come
    from one of your computers — then a route is refused. Blocking."""
    from backend.web.core import placement_log as _log
    from backend.web.core import spawn_intent as _spawn_intent

    block = payload.pop("route_start", None)
    ticket = payload.pop("ticket", None)
    launch = payload.pop("carried_launch", None)
    marker = payload.get("plan") == ROUTE_CARRIED
    if marker:
        payload.pop("plan", None)
        payload.pop("start_at", None)
    if block is None and marker:
        return None, _bad_carried("it says it carries a route, but none came")
    if not sender and (
        block is not None or isinstance(ticket, dict) or launch is not None
    ):
        return None, _bad_carried(
            "a route or a ticket travels with a start only from one of your "
            "computers",
            "not_placed",
        )
    if launch is not None or block is not None or isinstance(ticket, dict):
        # Checked again here, with this computer's own provider data, before
        # anything is armed: the sender is not trusted with the allow-list.
        refused = apply_launch(payload, launch)
        if refused is not None:
            return None, refused
    if block is None:
        return None, None
    block, why = checked_steps(block)
    if why:
        return None, _bad_carried(why)
    title = str(payload.get("title") or "").strip()
    flight, why, status = arm_carried(
        title, block, repo=str(payload.get("repo_path") or "")
    )
    if flight is None:
        if status == 409:
            return None, JSONResponse({"error": why}, status_code=409)
        return None, _bad_carried(why)
    _spawn_intent.place_note(flight=str(flight["id"]))
    what = ""
    if isinstance(ticket, dict) and ticket.get("id"):
        what = " for ticket %s %s" % (ticket.get("source") or "", ticket.get("id"))
    _log.record(
        "place.received",
        title,
        str(sender.get("device") or "")[:63],
        "Its route came with it%s: %s armed here" % (what, flight.get("plan_name")),
    )
    try:
        from backend.web.core import flight_driver as _driver

        _driver.wake()
    except Exception:  # noqa: BLE001
        pass
    return flight, None


def _bad_launch(error: str) -> JSONResponse:
    return JSONResponse(
        {"error": error, "code": "bad_launch", "field": "carried_launch"},
        status_code=400,
    )


def checked_steps(block: Any) -> Tuple[Any, str]:
    """A route's own agent commands (an agent stop may name one) held to the
    allow-list → ``(the block to use, "")`` or ``(block, why)``: a path, a
    setting or a flag MindFlock does not know is refused, a
    permission-lowering flag is left out (the computer that flies it uses its
    own default). The given block is not changed. Pure."""
    import shlex

    from backend.web.core import placement_flags as _flags

    plan = block.get("plan") if isinstance(block, dict) else None
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return block, ""
    out = []
    for st in steps:
        cfg = st.get("config") if isinstance(st, dict) else None
        program = cfg.get("program") if isinstance(cfg, dict) else None
        if not program:
            out.append(st)
            continue
        exe, argv, why = _flags.split_agent(str(program))
        flags: Tuple[str, ...] = ()
        if not why:
            flags, why = _flags.check(exe, argv)
        if why:
            where = str(st.get("title") or st.get("kind") or "agent")[:80]
            return block, "at its route's stop %s, %s" % (where, why)
        if argv:
            st = dict(st, config=dict(cfg, program=shlex.join([exe, *flags])))
        out.append(st)
    return dict(block, plan=dict(plan, steps=out)), ""


def checked_start(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """(sender) An automatic start as it may be sent → ``(copy, "")`` or
    ``(payload, why it stays)``: its agent command goes bare with the flags
    that may travel in ``carried_launch``, and its route's stops through
    :func:`checked_steps`. A ticket's command was checked by its own door
    (:func:`place_ticket`). ``payload`` is not changed. Pure."""
    if payload.get("_launch_stays"):
        return payload, str(payload["_launch_stays"])
    out = dict(payload)
    if payload.get("carried_launch") is None and payload.get("program"):
        program, launch, why = launch_for(str(payload["program"]), "")
        if why:
            return payload, why
        out["program"] = program
        if launch is not None:
            out["carried_launch"] = launch
    if payload.get("route_start") is not None:
        out["route_start"], why = checked_steps(payload["route_start"])
        if why:
            return payload, why
    return out, ""


def _receiver_program() -> str:
    """This computer's own default agent (as a create with no ``program``
    runs it). Never raises."""
    try:
        from backend.web import server as _server

        return str(_server.ENGINE.default_program() or "")
    except Exception:  # noqa: BLE001
        try:
            from backend.config.program import resolve_default_program

            return resolve_default_program()
        except Exception:  # noqa: BLE001
            return ""


def launch_for(program: str, effort: Any) -> Tuple[str, Optional[dict], str]:
    """(sender) A ticket's agent command and effort rung → ``(program to
    send, carried_launch or None, reason it stays)``. The program goes bare;
    the flags in it go through the allow-list (core.placement_flags) and the
    rung as the rung, translated where the session runs, once. None when
    there is neither: the start is what an older MindFlock already takes.
    Pure."""
    from backend.providers import effort as _effort
    from backend.web.core import placement_flags as _flags

    exe, argv, why = _flags.split_agent(program)
    if why:
        return program, None, why
    flags, why = _flags.check(exe, argv)
    if why:
        return program, None, why
    if effort not in (None, "") and not isinstance(effort, str):
        return program, None, "its effort level is not one MindFlock knows"
    try:
        rung = _effort.validate(effort or "")
    except ValueError:
        return program, None, "its effort level is not one MindFlock knows"
    if not rung and not flags:
        return exe, None, ""
    return exe, {"v": LAUNCH_V, "effort": rung, "flags": list(flags)}, ""


def apply_launch(payload: Dict[str, Any], launch: Any) -> Optional[JSONResponse]:
    """(receiver) A placed ticket's or route's start, or one carrying
    ``carried_launch``:
    its agent command and carried flags are checked with this computer's own
    provider data (core.placement_flags) and its rung validated → a 400
    refusal (nothing is made; the sender starts it at home), or None with
    ``payload`` ready for the create: the program bare, the flags that may
    travel and this CLI's own translation of the rung in
    ``extra_launch_args`` (after this computer's default launch flags), the
    prompt decorated for the rung here, once. Permission-lowering flags are
    left out: this computer's own default decides. Blocking, no network."""
    from backend.providers import effort as _effort
    from backend.web.core import placement_flags as _flags

    if launch is not None and (
        not isinstance(launch, dict) or launch.get("v") != LAUNCH_V
    ):
        return _bad_launch(
            "it carries an effort level and launch flags in a shape this "
            "MindFlock can't read"
        )
    for key in ("launch_args", "extra_launch_args"):
        if key in payload:
            return _bad_launch(
                "a start's launch flags travel only in carried_launch, where "
                "they are checked"
            )
    launch = launch or {}
    exe, argv, why = _flags.split_agent(str(payload.get("program") or ""))
    if why:
        return _bad_launch(why)
    flags = launch.get("flags", [])
    effort = launch.get("effort", "")
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        return _bad_launch("its launch flags can't be read")
    if effort is None:
        effort = ""
    if not isinstance(effort, str):
        return _bad_launch("its effort level is not one this MindFlock knows")
    try:
        rung = _effort.validate(effort)
    except ValueError:
        return _bad_launch("its effort level is not one this MindFlock knows")
    if not argv and not flags and not rung:
        return None  # nothing to apply: the create is as it came
    if not exe:
        exe = _receiver_program()
    allowed, why = _flags.check(exe, argv + flags)
    if why:
        return _bad_launch(why)
    extra = list(allowed) + list(_effort.launch_args(exe, rung))
    payload["program"] = exe
    if rung:
        payload["prompt"] = _effort.decorate_prompt(
            str(payload.get("prompt") or ""), exe, rung
        )
    if extra:
        payload["extra_launch_args"] = extra
    return None


def finish_carried(flight: Optional[dict], resp: JSONResponse) -> JSONResponse:
    """(receiver) After the create of a start that carried its route: a
    refusal (4xx: nothing was made) cancels the route armed for it; a
    success says so in ``route`` (``{flight, carried: true}``). A 5xx
    keeps it: the create may have made the session (the receipt then
    answers by whether it exists, and a cancel takes the route away)."""
    if flight is None:
        return resp
    code = int(getattr(resp, "status_code", 0) or 0)
    if 400 <= code < 500:
        disarm_carried(str(flight["id"]), "its session was not started here")
        return resp
    if not (200 <= code < 300):
        return resp
    try:
        body = json.loads(bytes(resp.body).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return resp
    if not isinstance(body, dict):
        return resp
    body["route"] = {
        "plan": flight.get("plan_id") or "",
        "flight": flight["id"],
        "carried": True,
    }
    return JSONResponse(body, status_code=code)


# --------------------------------------------------------------------------- #
# An Incoming ticket's start asks placement (the ticket pipeline, T-111)
# --------------------------------------------------------------------------- #
#: One ask per ticket at a time (a retry while the first still runs waits
#: for it, then reads its record).
_TICKET_LOCKS: Dict[str, asyncio.Lock] = {}


def _ticket_record(title: str) -> Optional[dict]:
    """The newest record of a ticket start sent from here under ``title``
    that still counts (not spent: started back here, or its session there
    closed). Blocking."""
    with _U_LOCK:
        data = _u_load()
    best = None
    for rid, rec in data.items():
        if rec.get("kind") != "ticket" or rec.get("task") != title:
            continue
        if rec.get("told"):
            # Spent: started back here, or its session there was closed.
            continue
        if best is None or float(rec.get("since") or 0) > float(best.get("since") or 0):
            best = dict(rec, id=rid)
    return best


def _ticket_answer(rec: Dict[str, Any]) -> Optional[dict]:
    """What the pipeline is told about an earlier ask's record, or None (no
    earlier start counts: ask again). Blocking."""
    from backend.web.core import remote as _remote

    state = rec.get("state")
    label = rec.get("label") or rec.get("device") or "that computer"
    remote_title = _remote.join_title(
        str(rec.get("device") or ""), str(rec.get("name") or "")
    )
    if _is_open(rec):
        return {
            "placed": False,
            "unknown": True,
            "title": remote_title,
            "device": rec.get("device") or "",
            "waiting": WAITING % label,
            "reason": WAITING % label,
        }
    if state == "there":
        if placed_alive(remote_title) is False:
            # Its session there was closed: a new start of the ticket is a
            # new start.
            _unsettled_update(str(rec["id"]), told=True)
            return None
        # Told every time it is asked while that session may be there: an
        # answer the pipeline lost must never become a second start.
        return {
            "placed": True,
            "title": remote_title,
            "device": rec.get("device") or "",
            "remote_title": rec.get("name") or "",
            "reason": "it started on %s (it had not answered at first)" % label,
        }
    if state == "here" and rec.get("returned"):
        # Settled here (never started there, cancelled there): the
        # pipeline starts it now; this record is spent.
        _unsettled_update(str(rec["id"]), told=True)
        return None
    return None


async def place_ticket(ask: Dict[str, Any]) -> Dict[str, Any]:
    """``POST /api/placement/ticket-start`` (the ticket pipeline, on this
    computer, before it waits for room): may this Incoming ticket's session
    start on another computer? → ``{placed: true, title (<device>::<name>),
    device, placement}`` (it started there: the pipeline starts nothing,
    records the ticket as started and does the tracker's write-back itself,
    once, here), ``{placed: false, unknown: true, waiting}`` (the other
    computer has not said whether it started it: start nothing now, ask
    again later), or ``{placed: false, reason}`` (start it here, as before;
    ``reason`` says why in words when one was asked).

    ``ask``: ``{title, prompt, repo_url, program, effort, branch,
    attachments, branch_here, red_zones, plan_id, subject, source, id, name,
    url}``. The session there gets the prompt built here (undecorated), the
    route the ticket's plan resolves to, and its effort rung and checked
    launch flags (``carried_launch``, :func:`launch_for`); never a
    credential."""
    from backend.web.core import flights as _flights
    from backend.web.core import placement_store as _store

    title = str(ask.get("title") or "").strip()
    if not title:
        return {"placed": False, "reason": "a ticket's start needs its name"}
    lock = _TICKET_LOCKS.setdefault(title, asyncio.Lock())
    async with lock:
        rec = await asyncio.to_thread(_ticket_record, title)
        if rec is not None:
            told = await asyncio.to_thread(_ticket_answer, rec)
            if told is not None:
                return told
        ticket = {
            "source": str(ask.get("source") or "")[:80],
            "id": str(ask.get("id") or "")[:80],
            "name": str(ask.get("name") or "")[:300],
            "url": str(ask.get("url") or "")[:1000],
            "repo_url": str(ask.get("repo_url") or ""),
            "branch": str(ask.get("branch") or "")[:300],
            "attachments": int(ask.get("attachments") or 0),
            "branch_here": bool(ask.get("branch_here")),
            "red_zones": bool(ask.get("red_zones")),
            "follows": str(ask.get("follows") or "")[:300],
        }
        payload: Dict[str, Any] = {
            "title": title,
            "prompt": str(ask.get("prompt") or ""),
            "program": str(ask.get("program") or ""),
            "from": "incoming",
            "ticket": ticket,
        }
        key = _store.repo_key_for_url(ticket["repo_url"]) if ticket["repo_url"] else ""
        if key:
            payload["repo"] = key
        plan_id = str(ask.get("plan_id") or "")
        plan = _flights.get_plan(plan_id) if plan_id else None
        if plan_id and plan is None:
            return {"placed": False, "reason": "its route %s is not here" % plan_id}
        if plan is not None:
            payload["route_start"] = route_block(
                plan,
                by="intake",
                subject=(
                    ask.get("subject") if isinstance(ask.get("subject"), dict) else None
                ),
                seeded=True,
                auto=True,
            )
        # Its effort level and the flags in its agent command travel through
        # the allow-list, or it stays here and says why (held_stays).
        program, launch, stays = launch_for(payload["program"], ask.get("effort"))
        if stays:
            payload["_launch_stays"] = stays
        else:
            payload["program"] = program
            if launch is not None:
                payload["carried_launch"] = launch
        resp, why = await place_held_why(payload, kind="ticket")
        if resp is None:
            return {"placed": False, "reason": why}
        try:
            body = json.loads(bytes(resp.body).decode("utf-8"))
        except Exception:  # noqa: BLE001
            body = {}
        if body.get("unknown"):
            return dict(body, placed=False, reason=body.get("waiting") or "")
        return dict(body, placed=True)


def ticket_outcome(title: str) -> Optional[str]:
    """For the ticket pipeline when its ask got no answer (this computer's
    server did not answer in time): ``<device>::<name>`` when the ticket's
    session started on another computer, None when that is not known yet
    (or an ask is still running), "" when no ask of it was ever recorded
    here. Reads the store directly (the pipeline is its own process).
    Never raises (an unreadable store is None: start nothing)."""
    from backend.web.core import remote as _remote

    try:
        rec = _ticket_record(title)
    except Exception:  # noqa: BLE001
        return None
    if rec is None:
        return ""
    state = rec.get("state")
    if state == "there":
        return _remote.join_title(
            str(rec.get("device") or ""), str(rec.get("name") or "")
        )
    if state == "here" and rec.get("returned"):
        return ""
    return None


# --------------------------------------------------------------------------- #
# One start, never twice: the request id, and starts whose answer was lost
# --------------------------------------------------------------------------- #
# Every create placement forwards carries a ``request_id`` made here
# (core.spawn_intent.new_place_id), written to placement_unsettled.json
# BEFORE it is sent. The receiving device keeps that id's receipt on disk
# and answers about it (GET /api/placement/requests/{id}: started with its
# title, in_progress, never_seen, cancelled) and cancels it (POST
# …/cancel: a create with that id arriving later is refused there).
#
# A create that got no answer is settled by that id (:func:`_after_no_answer`):
# started there → placed there; never seen after every probe AND a confirmed
# cancel → it goes on here; anything else → "unknown": the record stays on
# disk, the caller gets a 202 that says so (:func:`_unknown_answer`), and
# :func:`settle_once` (every :data:`SETTLE_EVERY_S`) asks the device again
# until it answers, or a person says Start it here (:func:`start_here`).
#: The one sentence an unknown start shows, naming the device.
WAITING = "Waiting to hear from %s whether it started this"
_NEVER_SAW = (
    "did not answer the start, then said it never saw it; it is cancelled there"
)
SETTLE_EVERY_S = 30.0
#: How long a start settled here is remembered (placed_alive follows it).
SETTLED_KEEP_S = 7 * 86400.0
#: Request ids whose send or settling runs in this process now.
_SENDING: set = set()
#: Set while a settled start is created here (place_held then stays out).
_STAY_HERE: "contextvars.ContextVar[bool]" = contextvars.ContextVar(
    "placement_stay_here", default=False
)
_U_LOCK = threading.Lock()
_OPEN = ("sending", "unknown")
#: A device that answered "not known" (its receipts can't be read there):
#: its sentence, shown with the starts waiting on it until it answers again.
_DEVICE_TROUBLE: Dict[str, str] = {}
#: send_session's codes for a create whose answer proves nothing: settled by
#: the request id (send_session._create raises ``no_answer`` when the body
#: carries one: no answer, a 5xx, a 2xx with no title, "still being
#: handled"). A 4xx refusal is never one of them.
_NO_ANSWER = ("device_offline", "no_answer")
#: Sends (send_session, send_files' start): their record is only for the id
#: (no Start it here: the session is here already).
_SENDS = ("send", "files")


def unsettled_path() -> str:
    env = os.environ.get("MINDFLOCK_PLACEMENT_UNSETTLED_FILE", "").strip()
    if env:
        return env
    from backend.config import config

    return os.path.join(config.GetConfigDir(), "placement_unsettled.json")


def _u_load() -> Dict[str, dict]:
    """The records. A missing file is none; any other read error raises
    spawn_intent.StoreUnreadable: writing over it would forget starts that
    may run there, and nothing then stops a second one."""
    from backend.web.core import spawn_intent as _spawn_intent

    # A damaged file heals once older than any record in it can matter: the
    # receiving devices keep a request's receipt that long
    # (spawn_intent.load_store).
    data = _spawn_intent.load_store(unsettled_path(), _spawn_intent.PLACE_KEEP_S)
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def store_check() -> None:
    """Raise send_session.Refusal (503, ``placement_store``) with the plain
    sentence naming the file when placement_unsettled.json can't be read:
    a send checks this BEFORE it pushes anything."""
    from backend.web.core import send_session as _send
    from backend.web.core.spawn_intent import StoreUnreadable

    try:
        with _U_LOCK:
            _u_load()
    except StoreUnreadable as err:
        raise _send.Refusal(503, "placement_store", str(err)) from err


def _u_save(data: Dict[str, dict]) -> None:
    """On the disk before it replaces the old one: a power cut must not
    leave a half-written file, which :func:`_u_load` refuses."""
    from backend.fsutil import atomic_write_json

    path = unsettled_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, data, indent=None, default=str)


def _unsettled_put(rec: Dict[str, Any]) -> None:
    with _U_LOCK:
        data = _u_load()
        data[str(rec["id"])] = dict(data.get(str(rec["id"])) or {}, **rec)
        _u_save(data)


def _unsettled_update(
    rid: str, _expect: Optional[Tuple[str, ...]] = None, **kw: Any
) -> Optional[dict]:
    """Change record ``rid`` → the record after, or None when it is gone or
    (``_expect``) its state is no longer one of those: someone else settled
    it meanwhile, and the caller must not act on what it read before."""
    with _U_LOCK:
        data = _u_load()
        if rid not in data:
            return None
        if _expect is not None and data[rid].get("state") not in _expect:
            return None
        data[rid].update(kw)
        _u_save(data)
        return dict(data[rid])


def _unsettled_drop(rid: str) -> None:
    with _U_LOCK:
        data = _u_load()
        if data.pop(rid, None) is not None:
            _u_save(data)


def _unsettled_get(rid: str) -> Optional[dict]:
    with _U_LOCK:
        rec = _u_load().get(rid)
    return dict(rec, id=rid) if rec is not None else None


async def _take(rid: str) -> Optional[dict]:
    """Claim record ``rid`` for this task and read it NOW → the record, or
    None when another task holds it or it is gone. A record read before an
    await is stale: a person's Start it here, a send's own ending or another
    round may have settled it meanwhile. When a record is returned, the
    caller discards ``rid`` from :data:`_SENDING` when it is done."""
    if rid in _SENDING:
        return None
    _SENDING.add(rid)
    try:
        rec = await asyncio.to_thread(_unsettled_get, rid)
    except BaseException:
        _SENDING.discard(rid)
        raise
    if rec is None:
        _SENDING.discard(rid)
    return rec


async def _forget(rid: str) -> bool:
    """Drop ``rid`` after its create was answered → whether it is gone. A
    disk error here is bookkeeping: it never decides where the start runs."""
    try:
        await asyncio.to_thread(_unsettled_drop, rid)
        return True
    except Exception:  # noqa: BLE001
        return False


async def _mark_there(rid: str, name: str) -> None:
    """Record that ``rid`` runs there as ``name`` (kept a week: the start's
    owner finds it after a restart, core.idea_backlog.reconcile)."""
    await _keep(rid, state="there", name=name, settled_at=time.time())


async def _keep(rid: str, **kw: Any) -> None:
    """Note ``kw`` on ``rid``; a disk error leaves the record as it was
    (still open: settle_once asks again)."""
    try:
        await asyncio.to_thread(_unsettled_update, rid, **kw)
    except Exception:  # noqa: BLE001
        pass


def _is_open(rec: Dict[str, Any], held: bool = False) -> bool:
    """Whether ``rec`` waits for an answer or a person. ``held``: the caller
    holds its id in :data:`_SENDING` (else a held id reads as not open)."""
    if not held and rec.get("id") in _SENDING:
        return False
    if rec.get("state") in _OPEN:
        return True
    # A start here the server died in the middle of, or that failed here: a
    # person decides (Start it here again).
    return rec.get("state") == "here" and (
        not rec.get("started") or int(rec.get("status") or 0) >= 400
    )


def _sentence(rec: Dict[str, Any]) -> str:
    if rec.get("state") == "here" and rec.get("started"):
        return "It could not start here: %s" % (rec.get("error") or "it was refused")
    if rec.get("state") == "here":
        return "Not started yet: MindFlock restarted while starting it here"
    out = WAITING % (rec.get("label") or rec.get("device") or "that computer")
    trouble = _DEVICE_TROUBLE.get(str(rec.get("device") or ""))
    return "%s. %s" % (out, trouble) if trouble else out


def unsettled(open_only: bool = True) -> List[dict]:
    """The starts waiting to hear whether another device started them, for
    the screens: ``{id, device, label, title (<device>::<name>), name, task,
    since, state, sentence, actions}``; ``actions`` holds ``"here"`` (POST
    /api/placement/unsettled/{id}/here) while it waits. ``open_only=False``
    lists every record (settled-here ones included)."""
    from backend.web.core import remote as _remote

    with _U_LOCK:
        data = _u_load()
    out = []
    for rid, rec in sorted(data.items(), key=lambda kv: kv[1].get("since") or 0):
        is_open = _is_open(rec)
        if open_only and not is_open:
            continue
        out.append(
            {
                "id": rid,
                "device": rec.get("device") or "",
                "label": rec.get("label") or rec.get("device") or "",
                "title": _remote.join_title(
                    rec.get("device") or "", rec.get("name") or ""
                ),
                "name": rec.get("name") or "",
                "task": rec.get("task") or "",
                "since": rec.get("since") or 0,
                "state": rec.get("state") or "",
                "sentence": _sentence(rec) if is_open else "",
                "actions": (
                    ["here"] if is_open and rec.get("how") not in _SENDS else []
                ),
                "local_title": rec.get("local_title") or "",
                "cancel_owed": bool(rec.get("cancel_owed")),
            }
        )
    return out


def _title_for(payload: Dict[str, Any]) -> str:
    """The name :func:`forward` gives the create (a blank title is named
    from its prompt)."""
    title = str(payload.get("title") or "").strip()
    if title:
        return title
    from backend.web.core.session_create import title_from_prompt

    return title_from_prompt(str(payload.get("prompt") or "")) or "untitled"


async def _ask(dev: dict, rid: str) -> Tuple[str, str]:
    """What ``dev`` says about request ``rid`` → ``(state, title)``: state
    ``started``, ``in_progress``, ``never_seen``, ``cancelled``; ``old`` (a
    MindFlock without the request route); "" (no answer)."""
    from backend.web.core import remote as _remote

    status, body = await _remote.get_json(
        dev, "/api/placement/requests/" + rid, LIST_TIMEOUT
    )
    if status == 200 and isinstance(body, dict):
        return _heard(dev, body)
    if status in (404, 405):
        return "old", ""
    return "", ""


def _heard(dev: dict, body: dict) -> Tuple[str, str]:
    """A device's answer about a request → ``(state, title)``; a
    ``not_known`` answer (its receipts can't be read there) keeps its
    sentence for the starts waiting on it (:func:`_sentence`)."""
    state = str(body.get("state") or "")
    key = str(dev.get("key") or "")
    if state == "not_known":
        _DEVICE_TROUBLE[key] = str(body.get("error") or "")
    else:
        _DEVICE_TROUBLE.pop(key, None)
    return state, str(body.get("title") or "")


async def _cancel(dev: dict, rid: str) -> Tuple[str, str]:
    """Cancel ``rid`` on ``dev`` → ``(state, title)`` as :func:`_ask`;
    ``cancelled`` = confirmed: a create with that id is refused there."""
    from backend.web.core import remote as _remote

    status, body = await _remote.post_json(
        dev, "/api/placement/requests/%s/cancel" % rid, {}, LIST_TIMEOUT
    )
    if status == 200 and isinstance(body, dict):
        return _heard(dev, body)
    if status in (404, 405):
        return "old", ""
    return "", ""


async def _after_no_answer(
    dev: dict,
    rid: str,
    name: str,
    probes: int = NO_ANSWER_PROBES,
    *,
    listing: bool = True,
    before: Optional[List[str]] = None,
) -> Tuple[str, str]:
    """Settle a create ``dev`` did not answer → ``("there", its name)``,
    ``("here", "")`` (never seen after every probe, and the cancel is
    confirmed) or ``("unknown", last answer)``. An older device (no request
    route) is asked for its list: listed = there; not listed can't be
    cancelled, so it stays unknown. ``listing=False``: an older device is
    not asked for its list (a send's name may be one it already had), so it
    stays unknown. ``before``: the names it listed before the create
    (:func:`_near`); a name it had then is never taken for this start, and
    with no list from before the list is not trusted at all."""
    last = ""
    for i in range(probes):
        if i:
            await asyncio.sleep(NO_ANSWER_GAP_S)
        state, title = await _ask(dev, rid)
        if state == "started":
            return "there", title or name
        if state == "old" and listing and before is not None and name not in before:
            if await _listed_there(dev, name):
                return "there", name
        last = state
    if last in ("never_seen", "cancelled"):
        state, title = await _cancel(dev, rid)
        if state == "cancelled":
            return "here", ""
        if state == "started":
            return "there", title or name
    return "unknown", last


async def _note_there(dev: dict, name: str) -> None:
    from backend.web.core import remote as _remote
    from backend.web.core import remote_origin as _remote_origin

    await asyncio.to_thread(_remote_origin.note_placed_out, dev["key"], name)
    await _remote.refresh_instances(dev["key"])


async def _send_once(
    dev: dict,
    body: Dict[str, Any],
    decision: Dict[str, Any],
    *,
    name: str,
    how: str,
    kind: str,
    here: Optional[Dict[str, Any]] = None,
    person: str = "",
    before: Optional[List[str]] = None,
) -> Tuple[str, Any]:
    """:func:`forward` with a request id written here first →
    ``("ok", (status, body))``, ``("there", name)`` (no answer, but it
    started there), ``("unknown", name)`` (kept on disk, waiting) or
    ``("here", None)`` (never seen there and cancelled: go on here). A
    refusal (or any other error) raises, as :func:`forward` does: it started
    nothing. ``here``: the create to run here should it settle here later
    (default ``body``); ``how``/``kind``/``person``: how to run it then.
    ``before``: the names near ``name`` the device listed before (read here
    when None; :func:`_near`)."""
    from backend.web.core import send_session as _send
    from backend.web.core import spawn_intent as _spawn_intent

    rid = _spawn_intent.new_place_id()
    # An older device (no request route) is settled by its list: what it had
    # before, so an older session of the same name is never taken for this.
    if before is None:
        before = _near(await _titles_there(dev), name)
    rec = {
        "id": rid,
        "device": dev["key"],
        "label": decision.get("label") or dev.get("host") or dev["key"],
        "name": name,
        "task": str((here or body).get("title") or name),
        "payload": dict(here if here is not None else body),
        "kind": kind,
        "how": how,
        "person": person,
        "decision": _summary(decision),
        "state": "sending",
        "since": time.time(),
        "before": before,
    }
    _SENDING.add(rid)
    try:
        # Nothing is sent when this fails: the caller goes on here.
        await asyncio.to_thread(_unsettled_put, rec)
        try:
            status, out = await forward(
                dev, dict(body, title=name, request_id=rid), decision
            )
        except _send.Refusal as err:
            if err.code not in _NO_ANSWER:
                # A refusal: the device made nothing. Its caller starts it
                # here; a record that can't be cleared would make a round
                # start it here AGAIN, so then it waits as unknown instead
                # (a round runs it here once).
                if await _forget(rid):
                    raise
                await _keep(rid, state="unknown", name=name)
                return "unknown", name
            name = str(err.extra.get("name") or name)
        except Exception:  # noqa: BLE001 — it may have been sent: ask by the id
            pass
        else:
            # Started there: recorded as such before anything else (a
            # restart then still finds it: start_outcome). The bookkeeping
            # never leads to a second start: a record it can't change is
            # settled "there" by a round.
            await _mark_there(rid, str((out or {}).get("remote_title") or name))
            return "ok", (status, out)
        got, val = await _after_no_answer(dev, rid, name, before=before)
        if got == "there":
            await _mark_there(rid, val)
            try:
                await _note_there(dev, val)
            except Exception:  # noqa: BLE001
                pass
            return "there", val
        if got == "here" and await _forget(rid):
            return "here", None
        # Unknown, or settled here but its record can't be cleared: it waits
        # on disk, and settle_once starts it here once if that is the answer.
        await _keep(rid, state="unknown", name=name)
        return "unknown", name
    # A cancelled task (the server stopping mid-send) keeps the record: the
    # next server settles it by its id.
    finally:
        _SENDING.discard(rid)


#: A send whose device did not say whether it started it.
MAYBE_STARTED = (
    "%s stopped answering while it was starting the session, so it may have "
    "started there. Look on %s first (its session list); sending this "
    "session again asks for the same start and never makes a second one. %s"
)


async def send_once(
    dev: dict, title: str, body: Dict[str, Any], after: str, *, how: str = "send"
) -> Tuple[str, Dict[str, Any]]:
    """send_session's create on ``dev`` with a request id → ``(name,
    answer)``, raising its Refusal. The id is kept here until the start is
    settled; a repeat of the same send (same device, same session) reuses it
    while the first is unsettled, so the device replays the first answer
    instead of making a second session. A lost answer is settled by the id:
    started = the answer; never seen after every probe and a confirmed
    cancel = :func:`send_session._unreachable` ("send again", now true);
    anything else = ``maybe_started`` (:data:`MAYBE_STARTED`)."""
    from backend.web.core import send_session as _send
    from backend.web.core import spawn_intent as _spawn_intent

    from backend.web.core.spawn_intent import StoreUnreadable

    key = dev["key"]
    try:
        with _U_LOCK:
            data = _u_load()
    except StoreUnreadable as err:
        raise _send.Refusal(503, "placement_store", str(err)) from err
    rid = next(
        (
            k
            for k, r in data.items()
            if r.get("how") == how
            and r.get("device") == key
            and r.get("task") == title
            and r.get("state") in _OPEN
        ),
        "",
    )
    if rid and rid in _SENDING:
        raise _send.Refusal(
            409,
            "in_progress",
            "this session is being sent to %s right now — wait for that" % key,
        )
    # A repeat of a send that is not settled asks for the same start. Its
    # own refusal says nothing about the first try: the record is kept.
    repeat = bool(rid)
    rid = rid or _spawn_intent.new_place_id()
    old = data.get(rid) or {}
    rec = {
        "id": rid,
        "device": key,
        "label": dev.get("host") or key,
        "name": old.get("name") or title,
        "task": title,
        "how": how,
        "state": "sending",
        "since": old.get("since") or time.time(),
    }
    maybe = _send.Refusal(
        502, "maybe_started", MAYBE_STARTED % (key, key, after), device=key
    )
    _SENDING.add(rid)
    try:
        try:
            await asyncio.to_thread(_unsettled_put, rec)
        except StoreUnreadable as err:
            raise _send.Refusal(503, "placement_store", str(err)) from err
        name = title
        try:
            name, resp = await _send._create(
                dev, title, dict(body, request_id=rid), after, repeat=repeat
            )
        except _send.Refusal as err:
            if err.code not in _NO_ANSWER:
                if repeat:
                    await _keep(rid, state="unknown")
                else:
                    await _forget(rid)
                raise
            name = str(err.extra.get("name") or title)
        except Exception:  # noqa: BLE001 — it may have been sent: ask by the id
            pass
        else:
            await _forget(rid)
            return name, resp
        got, val = await _after_no_answer(dev, rid, name, listing=False)
        if got == "there":
            await _forget(rid)
            return val, {"title": val, "settled": True}
        if got == "here" and await _forget(rid):
            raise _send._unreachable(key, after)
        await _keep(rid, state="unknown", name=name)
        raise maybe
    finally:
        _SENDING.discard(rid)


def _unknown_answer(dev: dict, name: str, decision: Dict[str, Any]) -> JSONResponse:
    """The 202 of a start whose device did not say whether it started it:
    not started here, not lost, waiting (every caller takes a 2xx with a
    title as started, so none of them starts it again)."""
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote

    label = decision.get("label") or dev.get("host") or dev["key"]
    sentence = WAITING % label
    out = {
        "title": _remote.join_title(dev["key"], name),
        "device": dev["key"],
        "remote_title": name,
        "placement": _summary(decision),
        "placed": False,
        "unknown": True,
        "waiting": sentence,
        "status": sentence,
    }
    _log.record(
        "place",
        out["title"],
        dev["key"],
        "Auto → %s: %s (it did not answer the start)" % (label, sentence),
        held=True,
        unknown=True,
    )
    return JSONResponse(out, status_code=202)


async def _run_here(rec: Dict[str, Any], reason: str, *, cancel_owed: bool) -> dict:
    """Create ``rec``'s start HERE, once: the record says ``here`` before
    the create runs (a restart in between leaves it for a person, never
    started twice), then ``started`` with the local title. Nothing runs (a
    409) when the record is gone or no longer in the state ``rec`` holds."""
    from backend.web.core import placement_log as _log
    from backend.web.core import session_create as _sc

    rid = str(rec["id"])
    # Only from the state the caller just read: had anyone settled it since
    # (or dropped it), it is not started here again.
    claimed = await asyncio.to_thread(
        _unsettled_update,
        rid,
        (str(rec.get("state") or ""),),
        state="here",
        started=False,
        cancel_owed=cancel_owed,
        settled_at=time.time(),
    )
    if claimed is None:
        return {
            "status": 409,
            "body": {"error": "it is not waiting any more", "code": "settled"},
            "title": "",
        }
    payload = dict(rec.get("payload") or {})
    how = rec.get("how") or "held"
    if rec.get("kind") == "ticket":
        # A ticket's session is made by the ticket pipeline, never by this
        # server: the start goes back to it (ticket_outcome / place_ticket
        # say "start it here" from now on), once.
        await asyncio.to_thread(
            _unsettled_update,
            rid,
            started=True,
            returned=True,
            local_title="",
            status=202,
            error="",
        )
        _log.record(
            "place",
            str(rec.get("task") or ""),
            "",
            "Auto → this computer: %s; the ticket pipeline starts it here when "
            "it picks the ticket up again" % reason,
            fell_back=True,
            held=True,
        )
        return {"status": 202, "body": {"returned": True}, "title": ""}
    carried = payload.pop("route_start", None)
    flight = None
    if isinstance(carried, dict):
        # Its route is armed here first, on the name it is created under,
        # as the computer it was sent to would have (receive_carried).
        title = str(payload.get("title") or "").strip()
        if not title:
            title = await asyncio.to_thread(
                _sc.free_title,
                _sc.title_from_prompt(str(payload.get("prompt") or "")) or "untitled",
            )
        payload["title"] = title
        try:
            flight, why, code = await asyncio.to_thread(
                arm_carried, title, carried, check=False
            )
        except Exception as err:  # noqa: BLE001
            flight, why, code = None, str(err) or type(err).__name__, 500
        if flight is None:
            error = "its route could not be armed here: %s" % why
            await asyncio.to_thread(
                _unsettled_update,
                rid,
                started=True,
                local_title="",
                status=int(code or 409),
                error=error[:300],
            )
            _log.record(
                "place",
                str(rec.get("task") or ""),
                "",
                "Auto → this computer: %s (%s)" % (reason, error),
                fell_back=True,
                held=how == "held",
            )
            return {"status": int(code or 409), "body": {"error": error}, "title": ""}
    token = _STAY_HERE.set(True)
    try:
        if how == "create":
            status, body = await _sc.create_result(
                payload, person=str(rec.get("person") or "")
            )
        else:
            status, body = await _sc.create_result(
                payload, auto=str(rec.get("kind") or "schedule")
            )
    except Exception as err:  # noqa: BLE001
        status, body = 500, {"error": str(err) or type(err).__name__}
    finally:
        _STAY_HERE.reset(token)
    if flight is not None and status >= 400:
        await asyncio.to_thread(
            disarm_carried, str(flight["id"]), "its session could not start here"
        )
    local = str((body or {}).get("title") or "")
    await asyncio.to_thread(
        _unsettled_update,
        rid,
        started=True,
        local_title=local,
        status=int(status),
        error="" if status < 400 else str((body or {}).get("error") or "")[:300],
    )
    _log.record(
        "place",
        local or str(rec.get("task") or ""),
        "",
        "Auto → this computer: %s" % reason
        + (
            ""
            if status < 400
            else " (it could not start here: %s)" % (body or {}).get("error")
        ),
        fell_back=True,
        held=how == "held",
    )
    return {"status": int(status), "body": body or {}, "title": local}


async def _settle_open(rec: Dict[str, Any]) -> bool:
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote

    dev = _device(str(rec.get("device") or ""))
    if dev is None:
        return False
    rid, name = str(rec["id"]), str(rec.get("name") or "")
    label = rec.get("label") or dev["key"]
    send = rec.get("how") in _SENDS
    got, val = await _after_no_answer(
        dev, rid, name, probes=1, listing=not send, before=rec.get("before")
    )
    if send and got in ("there", "here"):
        await asyncio.to_thread(_unsettled_drop, rid)
        _log.record(
            "send",
            _remote.join_title(dev["key"], val if got == "there" else name),
            dev["key"],
            (
                "%s started the session sent to it (it had not answered)" % label
                if got == "there"
                else "%s never started the session sent to it; it is cancelled there: "
                "send it again" % label
            ),
        )
        return True
    if got == "there":
        await _note_there(dev, val)
        # Kept a while as settled there: the start's owner (an idea that
        # lost its answer in a restart) finds its session by it.
        await asyncio.to_thread(
            _unsettled_update,
            rid,
            ("sending", "unknown"),
            state="there",
            name=val,
            settled_at=time.time(),
        )
        _log.record(
            "place",
            _remote.join_title(dev["key"], val),
            dev["key"],
            "Auto → %s: it started there (it had not answered the start)" % label,
            held=rec.get("how") == "held",
        )
        return True
    if got == "here":
        await _run_here(
            rec,
            "%s answered again and never started it; it is cancelled there" % label,
            cancel_owed=False,
        )
        return True
    return False


async def _settle_owed(rec: Dict[str, Any]) -> bool:
    """A start a person moved here: tell its device to cancel the create it
    may still get. Had it started there after all, both run: say so."""
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote

    dev = _device(str(rec.get("device") or ""))
    if dev is None:
        return False
    rid, name = str(rec["id"]), str(rec.get("name") or "")
    label = rec.get("label") or dev["key"]
    state, title = await _cancel(dev, rid)
    if state == "old":
        listed = await _listed_there(dev, name)
        if listed is None:
            return False
        state = "started" if listed else "cancelled"
        title = name
    if state == "cancelled":
        await asyncio.to_thread(_unsettled_update, rid, cancel_owed=False)
        _log.record(
            "place",
            str(rec.get("local_title") or rec.get("task") or ""),
            "",
            "Auto → this computer: %s never started it; its late start there is "
            "cancelled" % label,
            held=rec.get("how") == "held",
        )
        return True
    if state == "started":
        await asyncio.to_thread(_unsettled_update, rid, cancel_owed=False, both=True)
        _log.record(
            "place",
            _remote.join_title(dev["key"], title or name),
            dev["key"],
            "It had started on %s after all: it runs there and here (%s); close "
            "one" % (label, rec.get("local_title") or "started here"),
            fell_back=True,
            both=True,
        )
        return True
    return False


async def settle_once() -> int:
    """Ask each device about the starts waiting on it (one ask each; the
    loop comes back). Settles every record it can; → how many. With nothing
    waiting: nothing is read from the network."""
    data = await asyncio.to_thread(_u_load)
    if not data:
        return 0
    now = time.time()
    n = 0
    for rid in list(data):
        # Each record is read again once claimed: the first read is from
        # before this round's awaits.
        rec = await _take(rid)
        if rec is None:
            continue
        try:
            state = rec.get("state")
            if state in _OPEN:
                n += bool(await _settle_open(rec))
            elif state == "here" and rec.get("cancel_owed"):
                n += bool(await _settle_owed(rec))
            elif (
                state == "there" or (state == "here" and rec.get("started"))
            ) and now - float(rec.get("settled_at") or 0) > SETTLED_KEEP_S:
                await asyncio.to_thread(_unsettled_drop, rid)
        except Exception:  # noqa: BLE001 — the next round asks again
            pass
        finally:
            _SENDING.discard(rid)
    return n


async def settle_loop() -> None:
    """The background settling (routes.placement's lifespan)."""
    while True:
        await asyncio.sleep(SETTLE_EVERY_S)
        try:
            await settle_once()
        except Exception:  # noqa: BLE001
            pass


async def start_here(rid: str) -> Tuple[int, dict]:
    """A person's Start it here for a waiting start → ``(202, {title, id,
    cancel_owed: true})``; its device is told to cancel the create when it
    answers again. 404 for an unknown id, 409 when it is no longer waiting
    (settled, or being settled right now)."""
    if rid in _SENDING:
        return 409, {
            "error": "it is being settled right now: look again in a moment",
            "code": "busy",
        }
    rec = await _take(rid)
    if rec is None:
        return 404, {"error": "no start waiting with that id", "code": "unknown"}
    try:
        if not _is_open(rec, held=True):
            return 409, {"error": "it is not waiting any more", "code": "settled"}
        if rec.get("how") in _SENDS:
            return 409, {
                "error": "a session sent from here runs here already",
                "code": "send",
            }
        label = rec.get("label") or rec.get("device") or "that computer"
        got = await _run_here(
            rec,
            "you chose to start it here; %s is told to cancel it when it answers"
            % label,
            cancel_owed=True,
        )
    finally:
        _SENDING.discard(rid)
    if got["status"] >= 400:
        return got["status"], dict(got["body"], id=rid)
    out = {"id": rid, "title": got["title"], "cancel_owed": True}
    if (got.get("body") or {}).get("returned"):
        out["returned"] = True
        out["status"] = (
            "The ticket pipeline starts it on this computer when it picks the "
            "ticket up again"
        )
    return 202, out


def rename_local(old: str, new: str) -> None:
    """A session here was renamed: a start settled here follows it
    (core.rename_stores)."""
    with _U_LOCK:
        data = _u_load()
        hit = False
        for rec in data.values():
            if rec.get("local_title") == old:
                rec["local_title"] = new
                hit = True
        if hit:
            _u_save(data)


def _local_exists(title: str) -> bool:
    """Whether this device has a session named ``title`` now, or one waiting
    in (or starting from) its launch gate's queue: a queued create starts
    by itself later."""
    if not title:
        return False
    try:
        from backend.web import server as _server

        if _server.ENGINE.instances.get(title) is not None:
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import launch_gate as _gate

        if _gate.waiting(title) is not None:
            return True
        with _gate._LOCK:
            return _gate._in_flight(title) is not None
    except Exception:  # noqa: BLE001
        return False


def _queued_for(rid: str) -> Tuple[str, bool]:
    """The launch-gate start a placed create with request ``rid`` queued
    here (session_create puts the id in its args) → ``(title, starting)``;
    ``("", False)`` when there is none."""
    try:
        from backend.web.core import launch_gate as _gate

        with _gate._LOCK:
            for it, starting in [(i, False) for i in _gate._QUEUE] + [
                (i, True) for i in _gate._INFLIGHT
            ]:
                args = it.get("args") if isinstance(it.get("args"), dict) else {}
                if args.get("place_request") == rid:
                    return str(it.get("title") or ""), starting
    except Exception:  # noqa: BLE001
        pass
    return "", False


def start_outcome(
    task: str, live: Optional[set] = None, since: float = 0.0
) -> Optional[str]:
    """What became of an automatic start sent on its way as ``task`` (its
    payload's title) whose owner never heard back (this server restarted in
    the middle of the send) → the session's title (``<device>::<name>`` when
    it runs there, its title here when it runs here), "" when nothing
    started anywhere, None while that is not known yet (still waiting on its
    device, or the store can't be read): the owner must not start it again
    then. ``live``: the titles here now (a start that ran here before the
    restart). ``since``: when the owner's start began (an idea's
    ``started_at``): a record from before it is another start of the same
    title (settled ones are kept a week), never this one's."""
    from backend.web.core import remote as _remote

    if not task:
        return ""
    try:
        with _U_LOCK:
            data = _u_load()
    except Exception:  # noqa: BLE001
        return None
    best = None
    for rec in data.values():
        if rec.get("how") in _SENDS or rec.get("task") != task:
            continue
        if float(rec.get("since") or 0) < since:
            continue
        if best is None or float(rec.get("since") or 0) > float(best.get("since") or 0):
            best = rec
    if best is not None:
        state = best.get("state")
        if state == "there":
            return _remote.join_title(
                str(best.get("device") or ""), str(best.get("name") or "")
            )
        if (
            state == "here"
            and best.get("started")
            and int(best.get("status") or 0) < 400
        ):
            return str(best.get("local_title") or "")
        return None
    if live is not None and task in live:
        return task
    return ""


def _record_for_title(title: str) -> Optional[dict]:
    from backend.web.core import remote as _remote

    key, _sep, name = title.partition(_remote.NS)
    with _U_LOCK:
        data = _u_load()
    for rid, rec in data.items():
        if rec.get("device") == key and rec.get("name") == name:
            return dict(rec, id=rid)
    return None


# --------------------------------------------------------------------------- #
# The receiving side: what this device says about a request id
# --------------------------------------------------------------------------- #
_STATE_WORD = {"done": "started", "running": "in_progress", "cancelled": "cancelled"}


def _not_theirs(rec: Dict[str, Any], who: Optional[dict]) -> bool:
    """A request another device asks about: only the device that sent it
    (as surely as it was then). ``who`` None = this device's own UI/CLI."""
    if who is None:
        return False
    owner = str(rec.get("device") or "")
    if owner and str(who.get("device") or "") != owner:
        return True
    return bool(rec.get("verified")) and not who.get("verified")


def _sessions_known() -> None:
    """Raises StoreUnreadable while this server hasn't read its saved
    sessions: which ones it has can't be told, so nor what became of a
    start."""
    from backend.web import server as _server
    from backend.web.core.spawn_intent import StoreUnreadable

    if not getattr(_server.ENGINE, "instances_loaded", True):
        raise StoreUnreadable("MindFlock there couldn't read its saved sessions")


def _received(rid: str, who: Optional[dict], exists) -> Tuple[Optional[dict], Any]:
    from backend.web.core import spawn_intent as _spawn_intent

    if not _spawn_intent.is_place_id(rid):
        return None, (400, {"error": "not a placement request id"})
    rec = _spawn_intent.place_record(rid)
    if rec is None:
        return None, None
    if _not_theirs(rec, who):
        return None, (
            403,
            {"error": "only the device that sent it may ask", "code": "not_origin"},
        )
    if rec.get("orphaned"):
        if exists is None:
            _sessions_known()
        # Nothing creates it any more (an earlier run of this server, a
        # create that raised): it started only if the session it made is
        # here, by the title it was made under (spawn_intent.place_made) —
        # never by the name it asked for, which may be an older session's.
        made = str(rec.get("made") or "")
        if made and (exists or _local_exists)(made):
            if rec.get("state") == "done":
                # Lost before it was on disk, and what is here now was not
                # brought back by the restart: another one of that name.
                rec.update(orphaned=False, starting=True)
            else:
                rec = _spawn_intent.place_mark_done(rid, made)
    elif _spawn_intent.place_starting(rec):
        # Answered, but its session is still starting: a restart here would
        # lose it, so it is not "started" yet. Gone already (its start
        # failed, or it was closed): the answer it was given stands.
        made = str(rec.get("made") or "")
        rec["starting"] = bool(made) and bool((exists or _local_exists)(made))
    return rec, None


def _not_known(rid: str, err: Exception) -> Tuple[int, dict]:
    """A request whose receipt store can't be read: ``not_known`` (the
    sender keeps waiting, never reads it as never seen), with the sentence
    that names the file. A 200, so the sender's device link (which drops
    the body of any other status) can show that sentence."""
    return 200, {"request_id": rid, "state": "not_known", "error": str(err)}


def _received_body(rid: str, rec: Optional[dict]) -> dict:
    if rec is None or rec.get("orphaned"):
        return {"request_id": rid, "state": "never_seen"}
    if rec.get("starting"):
        return {"request_id": rid, "state": "in_progress"}
    out = {"request_id": rid, "state": _STATE_WORD.get(rec.get("state"), "never_seen")}
    if out["state"] == "started":
        body = rec.get("body") if isinstance(rec.get("body"), dict) else {}
        out["title"] = str(body.get("title") or rec.get("title") or "")
        if body.get("queued"):
            out["queued"] = True
    return out


def received_status(
    rid: str, who: Optional[dict] = None, *, exists: Optional[Callable] = None
) -> Tuple[int, dict]:
    """``GET /api/placement/requests/{rid}`` (receiver): ``{request_id,
    state}`` with state ``started`` (and ``title``), ``in_progress``,
    ``never_seen`` or ``cancelled``. 400 for an id placement did not make,
    403 for a device other than the one that sent it."""
    from backend.web.core.spawn_intent import StoreUnreadable

    try:
        rec, refused = _received(rid, who, exists)
    except StoreUnreadable as err:
        return _not_known(rid, err)
    if refused is not None:
        return refused
    return 200, _received_body(rid, rec)


def _lost_agent_ended(rec: Dict[str, Any]) -> bool:
    """Whether nothing runs any more of a placed start this server lost in a
    restart before its session was on disk (``rec``, its receipt). Its agent
    may still run in tmux, where nothing shows it; the start goes on
    elsewhere once cancelled, and two agents never work on one task, so that
    one is ended here. Only when it is certainly that start's: no session in
    memory or saved has its tmux name (two titles can share one), and the
    tmux session was made after the request began, in a folder MindFlock
    makes. (``x_sh`` is the shell of ``x``.) Anything else is left alone and answers False: the sender keeps
    waiting, and a person decides."""
    from backend import config as _config
    from backend.session import mux
    from backend.session import tmux as _tmux
    from backend.web import server as _server
    from backend.web.core import placement_handoff as _handoff
    from backend.web.core import setup_trust as _setup_trust

    try:
        name = _tmux.to_mindflock_tmux_name(str(rec.get("made") or ""))
        got = _handoff._tmux_identity(name)
        if got is None:
            return True
        # Read as it is: LoadState answers "none" for a damaged file.
        state = os.path.join(_config.GetConfigDir(), "state.json")
        saved: Any = []
        if os.path.exists(state):
            with open(state, encoding="utf-8") as fh:
                saved = json.load(fh).get("instances") or []
        if isinstance(saved, str):
            saved = json.loads(saved) or []
        titles = [str(x["title"]) for x in saved]
        titles += list(_server.ENGINE.instances)
        # tmux tells whole seconds.
        began = float(rec.get("began") or 0)
        after = began > 0 and got["created"] >= int(began)
        theirs = [_tmux.to_mindflock_tmux_name(t) for t in titles]
        if name in theirs or name in [t + "_sh" for t in theirs]:
            # That session's own agent. It was there before, so the lost
            # start never got one; made since, whose it is can't be told.
            return began > 0 and not after
        path = os.path.realpath(got["path"])
        roots = [os.path.realpath(_config.GetConfigDir())]
        roots += _setup_trust.provisioning_roots()
        if not after or not any(path.startswith(r + os.sep) for r in roots):
            return False
        mux.run(
            ["tmux", "kill-session", "-t", "=" + name], capture_output=True, timeout=15
        )
        return _handoff._tmux_identity(name) is None
    except Exception:  # noqa: BLE001 — can't tell: it may still run
        return False


def received_cancel(
    rid: str, who: Optional[dict] = None, *, exists: Optional[Callable] = None
) -> Tuple[int, dict]:
    """``POST /api/placement/requests/{rid}/cancel`` (receiver): a request
    never seen (or whose create died with an earlier run of this server and
    left no session) is ``cancelled``: a create with that id arriving later
    is refused. One that started answers ``started`` (nothing is cancelled);
    one being created now ``in_progress``."""
    from backend.web.core import spawn_intent as _spawn_intent

    try:
        rec, refused = _received(rid, who, exists)
        if refused is not None:
            return refused
        orphaned = bool(rec and rec.get("orphaned"))
        if rec is not None and rec.get("state") == "done" and not orphaned:
            return 200, _received_body(rid, rec)
        # (One still queued has no agent: it is taken out of the queue below.)
        lost = orphaned and rec.get("made") and not _queued_for(rid)[0]
        if lost and not _lost_agent_ended(rec):
            return 200, {"request_id": rid, "state": "in_progress"}
        queued, starting = _queued_for(rid)
        if starting:
            # Its queued create is being made right now: ask again.
            return 200, {"request_id": rid, "state": "in_progress"}
        if queued and (rec is None or rec.get("orphaned")):
            # (A create still running in this server finishes its receipt
            # itself: place_cancel answers "ask again" then.)
            # Its create waits in this device's launch-gate queue: take it
            # out (and its placeholder row), so it is never made.
            from backend.web.core import launch_gate as _gate
            from backend.web.core import pending as _pending

            if not _gate.cancel(queued):
                return 200, {"request_id": rid, "state": "in_progress"}
            _pending.drop(queued)
        was = (rec or {}).get("state")
        got = _spawn_intent.place_cancel(
            rid,
            device=str((who or {}).get("device") or ""),
            verified=bool((who or {}).get("verified")),
        )
    except _spawn_intent.StoreUnreadable as err:
        return _not_known(rid, err)
    if got.get("state") == "cancelled" and (rec or {}).get("flight"):
        # The route it carried was armed here before its session: that
        # session will never come, so the route never flies here.
        disarm_carried(
            str(rec["flight"]),
            "the computer that sent it cancelled it before it started here",
        )
    if got.get("state") == "cancelled" and was != "cancelled":
        from backend.web.core import placement_log as _log

        _log.record(
            "place.cancelled",
            str(got.get("title") or ""),
            str((who or {}).get("device") or ""),
            "The device that sent this start found nothing started here and "
            "cancelled it: a late create with its id is refused",
        )
    return 200, _received_body(rid, dict(got, orphaned=False))
