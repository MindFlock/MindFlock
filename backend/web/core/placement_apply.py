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
            "%s is on your tailnet but is not one of your devices — nothing "
            "is started there" % dev.get("key", "that device"),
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
            reason="Auto → this device: %s went offline" % decision.get("label"),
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
            reason="Auto → this device: %s could not take it (%s)"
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
            reason="Auto → this device: %s %s" % (decision.get("label"), _NEVER_SAW),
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
                "Auto → this device: %s could not take it (%s)"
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
        return "only automatic starts go to another device"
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
    started nothing, so the start goes on here. The create carries a
    request id written here first (:func:`_send_once`); a device that does
    not answer it is asked about that id a few times
    (:func:`_after_no_answer`): started = placed there; never seen after
    every probe and a confirmed cancel = it goes on here; anything else =
    202 ``unknown: true`` with ``waiting`` ("Waiting to hear from mac-mini
    whether it started this"): not started here, kept on disk, settled when
    the device answers (:func:`settle_once`) or a person says Start it here
    (:func:`start_here`). With one computer nothing is asked (no
    network)."""
    from backend.web.core import placement_log as _log
    from backend.web.core import send_session as _send

    if _STAY_HERE.get():
        # A start settled HERE (its device never saw it, or a person said
        # Start it here): never offered to a device again.
        return None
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
                "Auto → this device: %s (it waits here for room)" % stays,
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
            "Auto → this device: %s is not answering (it waits here for room)"
            % decision.get("label"),
            fell_back=True,
            held=True,
        )
        return None
    body["title"] = name
    try:
        got, val = await _send_once(
            dev, body, decision, name=name, how="held", kind=kind, here=payload
        )
    except _send.Refusal as err:
        _log.record(
            "place",
            title,
            "",
            "Auto → this device: %s could not take it (%s); it waits here for "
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
            "Auto → this device: %s could not take it (%s); it waits here for "
            "room" % (decision.get("label"), (str(err) or type(err).__name__)[:200]),
            fell_back=True,
            held=True,
        )
        return None
    if got == "there":
        return _placed_answer(dev, val, decision, title, unanswered=True)
    if got == "unknown":
        return _unknown_answer(dev, val, decision)
    if got == "here":
        _log.record(
            "place",
            title,
            "",
            "Auto → this device: %s %s (it waits here for room)"
            % (decision.get("label"), _NEVER_SAW),
            fell_back=True,
            held=True,
        )
        return None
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
    return JSONResponse(out, status_code=status)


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
        if rec is not None:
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
    try:
        with open(unsettled_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def _u_save(data: Dict[str, dict]) -> None:
    path = unsettled_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, default=str)
    os.replace(tmp, path)


def _unsettled_put(rec: Dict[str, Any]) -> None:
    with _U_LOCK:
        data = _u_load()
        data[str(rec["id"])] = dict(data.get(str(rec["id"])) or {}, **rec)
        _u_save(data)


def _unsettled_update(rid: str, **kw: Any) -> Optional[dict]:
    with _U_LOCK:
        data = _u_load()
        if rid not in data:
            return None
        data[rid].update(kw)
        _u_save(data)
        return dict(data[rid])


def _unsettled_drop(rid: str) -> None:
    with _U_LOCK:
        data = _u_load()
        if data.pop(rid, None) is not None:
            _u_save(data)


def _is_open(rec: Dict[str, Any]) -> bool:
    if rec.get("id") in _SENDING:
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
    return WAITING % (rec.get("label") or rec.get("device") or "that device")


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
        return str(body.get("state") or ""), str(body.get("title") or "")
    if status in (404, 405):
        return "old", ""
    return "", ""


async def _cancel(dev: dict, rid: str) -> Tuple[str, str]:
    """Cancel ``rid`` on ``dev`` → ``(state, title)`` as :func:`_ask`;
    ``cancelled`` = confirmed: a create with that id is refused there."""
    from backend.web.core import remote as _remote

    status, body = await _remote.post_json(
        dev, "/api/placement/requests/%s/cancel" % rid, {}, LIST_TIMEOUT
    )
    if status == 200 and isinstance(body, dict):
        return str(body.get("state") or ""), str(body.get("title") or "")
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
) -> Tuple[str, str]:
    """Settle a create ``dev`` did not answer → ``("there", its name)``,
    ``("here", "")`` (never seen after every probe, and the cancel is
    confirmed) or ``("unknown", last answer)``. An older device (no request
    route) is asked for its list: listed = there; not listed can't be
    cancelled, so it stays unknown. ``listing=False``: an older device is
    not asked for its list (a send's name may be one it already had), so it
    stays unknown."""
    last = ""
    for i in range(probes):
        if i:
            await asyncio.sleep(NO_ANSWER_GAP_S)
        state, title = await _ask(dev, rid)
        if state == "started":
            return "there", title or name
        if state == "old" and listing:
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
) -> Tuple[str, Any]:
    """:func:`forward` with a request id written here first →
    ``("ok", (status, body))``, ``("there", name)`` (no answer, but it
    started there), ``("unknown", name)`` (kept on disk, waiting) or
    ``("here", None)`` (never seen there and cancelled: go on here). A
    refusal (or any other error) raises, as :func:`forward` does: it started
    nothing. ``here``: the create to run here should it settle here later
    (default ``body``); ``how``/``kind``/``person``: how to run it then."""
    from backend.web.core import send_session as _send
    from backend.web.core import spawn_intent as _spawn_intent

    rid = _spawn_intent.new_place_id()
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
    }
    _SENDING.add(rid)
    try:
        await asyncio.to_thread(_unsettled_put, rec)
        try:
            status, out = await forward(
                dev, dict(body, title=name, request_id=rid), decision
            )
        except _send.Refusal as err:
            if err.code not in _NO_ANSWER:
                raise
            name = str(err.extra.get("name") or name)
            got, val = await _after_no_answer(dev, rid, name)
            if got == "unknown":
                await asyncio.to_thread(
                    _unsettled_update, rid, state="unknown", name=name
                )
                return "unknown", name
            await asyncio.to_thread(_unsettled_drop, rid)
            if got == "there":
                await _note_there(dev, val)
                return "there", val
            return "here", None
        await asyncio.to_thread(_unsettled_drop, rid)
        return "ok", (status, out)
    except Exception:
        # A refusal or an error: it started nothing there.
        await asyncio.to_thread(_unsettled_drop, rid)
        raise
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

    key = dev["key"]
    with _U_LOCK:
        data = _u_load()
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
    _SENDING.add(rid)
    try:
        await asyncio.to_thread(_unsettled_put, rec)
        try:
            name, resp = await _send._create(
                dev, title, dict(body, request_id=rid), after
            )
        except _send.Refusal as err:
            if err.code not in _NO_ANSWER:
                raise
            name = str(err.extra.get("name") or title)
            got, val = await _after_no_answer(dev, rid, name, listing=False)
            if got == "there":
                await asyncio.to_thread(_unsettled_drop, rid)
                return val, {"title": val, "settled": True}
            if got == "here":
                await asyncio.to_thread(_unsettled_drop, rid)
                raise _send._unreachable(key, after)
            await asyncio.to_thread(_unsettled_update, rid, state="unknown", name=name)
            raise _send.Refusal(
                502, "maybe_started", MAYBE_STARTED % (key, key, after), device=key
            )
        await asyncio.to_thread(_unsettled_drop, rid)
        return name, resp
    except _send.Refusal as err:
        if err.code not in ("maybe_started",):
            await asyncio.to_thread(_unsettled_drop, rid)
        raise
    except Exception:
        await asyncio.to_thread(_unsettled_drop, rid)
        raise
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
    started twice), then ``started`` with the local title."""
    from backend.web.core import placement_log as _log
    from backend.web.core import session_create as _sc

    rid = str(rec["id"])
    await asyncio.to_thread(
        _unsettled_update,
        rid,
        state="here",
        started=False,
        cancel_owed=cancel_owed,
        settled_at=time.time(),
    )
    payload = dict(rec.get("payload") or {})
    how = rec.get("how") or "held"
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
        "Auto → this device: %s" % reason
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
    got, val = await _after_no_answer(dev, rid, name, probes=1, listing=not send)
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
        await asyncio.to_thread(_unsettled_drop, rid)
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
            "Auto → this device: %s never started it; its late start there is "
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
    for rid, rec in data.items():
        if rid in _SENDING:
            continue
        rec = dict(rec, id=rid)
        _SENDING.add(rid)
        try:
            if rec.get("state") in _OPEN:
                n += bool(await _settle_open(rec))
            elif rec.get("state") == "here" and rec.get("cancel_owed"):
                n += bool(await _settle_owed(rec))
            elif (
                rec.get("state") == "here"
                and rec.get("started")
                and now - float(rec.get("settled_at") or 0) > SETTLED_KEEP_S
            ):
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
    with _U_LOCK:
        rec = _u_load().get(rid)
    if rec is None:
        return 404, {"error": "no start waiting with that id", "code": "unknown"}
    rec = dict(rec, id=rid)
    if rid in _SENDING:
        return 409, {
            "error": "it is being settled right now: look again in a moment",
            "code": "busy",
        }
    if not _is_open(rec):
        return 409, {"error": "it is not waiting any more", "code": "settled"}
    if rec.get("how") in _SENDS:
        return 409, {
            "error": "a session sent from here runs here already",
            "code": "send",
        }
    label = rec.get("label") or rec.get("device") or "that device"
    _SENDING.add(rid)
    try:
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
    return 202, {"id": rid, "title": got["title"], "cancel_owed": True}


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
    """Whether this device has a session named ``title`` now."""
    if not title:
        return False
    try:
        from backend.web import server as _server

        return _server.ENGINE.instances.get(title) is not None
    except Exception:  # noqa: BLE001
        return False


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
        # Its create ran in an earlier run of this server: it started only
        # if its session is here.
        title = str(rec.get("title") or "")
        if title and (exists or _local_exists)(title):
            rec = _spawn_intent.place_mark_done(rid, title)
    return rec, None


def _received_body(rid: str, rec: Optional[dict]) -> dict:
    if rec is None or rec.get("orphaned"):
        return {"request_id": rid, "state": "never_seen"}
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
    rec, refused = _received(rid, who, exists)
    if refused is not None:
        return refused
    return 200, _received_body(rid, rec)


def received_cancel(
    rid: str, who: Optional[dict] = None, *, exists: Optional[Callable] = None
) -> Tuple[int, dict]:
    """``POST /api/placement/requests/{rid}/cancel`` (receiver): a request
    never seen (or whose create died with an earlier run of this server and
    left no session) is ``cancelled``: a create with that id arriving later
    is refused. One that started answers ``started`` (nothing is cancelled);
    one being created now ``in_progress``."""
    from backend.web.core import spawn_intent as _spawn_intent

    rec, refused = _received(rid, who, exists)
    if refused is not None:
        return refused
    if rec is not None and rec.get("state") == "done":
        return 200, _received_body(rid, rec)
    was = (rec or {}).get("state")
    got = _spawn_intent.place_cancel(
        rid,
        device=str((who or {}).get("device") or ""),
        verified=bool((who or {}).get("verified")),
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
