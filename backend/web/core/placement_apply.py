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
import json
from typing import Any, Dict, Optional, Tuple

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
        status, body = await forward(dev, payload, decision)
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
            _status, body = await forward(dev, dict(payload), decision)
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
#: picker started, a scheduled start, an Incoming start. A start an agent
#: made (``agent``), a person's own (``new``) and a route's session
#: (``route``) never are.
OFFER_FROM = ("idea", "schedule", "incoming")
#: After a create got no answer at all: how many times the device is asked
#: whether the session exists there, and how long apart, before the start
#: runs here instead.
NO_ANSWER_PROBES = 3
NO_ANSWER_GAP_S = 5.0
#: How long one listing of the device's sessions may take.
LIST_TIMEOUT = 5.0


def held_stays(payload: Dict[str, Any], kind: str) -> str:
    """Why an automatic create that would wait here is NOT offered to
    another device ("" = it may be). A route's session stays because this
    computer's driver flies it; a worker stays with its lead; a start aimed
    at a computer (``place`` other than ``auto``, a ``device``) stays there."""
    if kind == "flight":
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
    return ""


def _alone() -> bool:
    """No linked device is connected: one computer, nothing to ask (an
    in-memory read; no probe, no network)."""
    from backend.web.core import placement_exchange as _x

    return not _x.linked()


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


def choose_held(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The device for an automatic start that has no room here, or None
    (wait here). Held to the target rules (only a device switched on to take
    sessions, memory ok, room, not on battery, an account with room:
    ``placement.auto_target_refusal``) and to everything ``task_for`` keeps
    here. When the score still says this computer (it does not know the
    start would wait here), the best device that passes is taken: waiting
    is never better than a device with room. Blocking, no network; None
    with one computer (``advise`` answers None there)."""
    from backend.web.core import placement as _placement

    decision = _placement.advise(dict(payload, spawned=True, automatic_move=True))
    if not decision or decision.get("blocked"):
        return None
    if not decision.get("here"):
        return decision
    rows = [
        r
        for r in decision.get("candidates") or []
        if not r.get("here") and r.get("eligible")
    ]
    if not rows:
        return None
    best = sorted(rows, key=lambda r: (-(r.get("score") or 0), r.get("device") or ""))[
        0
    ]
    why = (
        "this computer has no room for it now; %s can take sessions and has room"
        % best["label"]
    )
    return dict(
        decision,
        here=False,
        device=best["device"],
        label=best["label"],
        why=why,
        reason="Auto → %s: %s" % (best["label"], why),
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
    (Ideas, a scheduled start, an Incoming start; :func:`held_stays` says
    which) starts on a device with room instead → that device's 202
    (``title`` ``<device>::<name>``, ``device``, ``placement``,
    ``placed: true``), or None: create or queue it here as before.

    Never twice, never lost: a device that refuses (any answer but a 2xx)
    started nothing, so the start goes on here. A device that does not
    answer the create is asked whether the session exists there (its own
    list, by the name it was given) a few times; listed = it started
    there; not listed, or still no answer = it goes on here, and the
    decision log says so. With one computer nothing is asked (no
    network)."""
    from backend.web.core import placement_log as _log
    from backend.web.core import send_session as _send

    title = str(payload.get("title") or "").strip()
    stays = held_stays(payload, kind)
    if (stays and kind != "flight") or _alone():
        return None
    if not await asyncio.to_thread(would_wait):
        return None
    if stays:
        # A route's own session: decided here, with its reason, once it
        # would wait (a route on another device needs that device's driver).
        decision = await asyncio.to_thread(choose_held, payload)
        if decision is not None:
            _log.record(
                "place",
                title,
                "",
                "Auto → this computer: %s (it waits here for room)" % stays,
                held=True,
            )
        return None
    decision = await asyncio.to_thread(choose_held, payload)
    if decision is None:
        return None
    dev = _device(decision["device"])
    if dev is None:
        return None
    body = dict(payload)
    if not title:
        from backend.web.core.session_create import title_from_prompt

        title = title_from_prompt(str(payload.get("prompt") or "")) or "untitled"
    name, answered = await _free_name(dev, title)
    if answered is None:
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s is not answering (it waits here for room)"
            % decision.get("label"),
            fell_back=True,
            held=True,
        )
        return None
    body["title"] = name
    try:
        status, out = await forward(dev, body, decision)
    except _send.Refusal as err:
        if err.code == "device_offline":
            started = await _probe_after_no_answer(dev, name)
            if started:
                from backend.web.core import remote as _remote
                from backend.web.core import remote_origin as _remote_origin

                await asyncio.to_thread(
                    _remote_origin.note_placed_out, dev["key"], name
                )
                await _remote.refresh_instances(dev["key"])
                return _placed_answer(dev, name, decision, title, unanswered=True)
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s could not take it (%s); it waits here for "
            "room" % (decision.get("label"), (err.message or err.code)[:200]),
            fell_back=True,
            held=True,
        )
        return None
    except Exception as err:  # noqa: BLE001 — never lose the start: here
        _log.record(
            "place",
            title,
            "",
            "Auto → this computer: %s could not take it (%s); it waits here for "
            "room" % (decision.get("label"), (str(err) or type(err).__name__)[:200]),
            fell_back=True,
            held=True,
        )
        return None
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
    return JSONResponse(out, status_code=status)


async def _probe_after_no_answer(dev: dict, name: str) -> bool:
    """Whether the create that got no answer did start ``name`` on ``dev``:
    True only when the device lists it. A device that answers without it
    started nothing; one that never answers is taken as nothing started
    (the start then runs here, and the log says the device went quiet)."""
    for i in range(NO_ANSWER_PROBES):
        if i:
            await asyncio.sleep(NO_ANSWER_GAP_S)
        there = await _listed_there(dev, name)
        if there is not None:
            return there
    return False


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
