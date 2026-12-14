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
        status, body = await forward(dev, payload, decision)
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
                "Auto → this device: %s could not take it (%s)"
                % (decision.get("label"), msg[:200]),
                fell_back=True,
            )
            try:
                await _sc.create_requested(dict(payload))
            except Exception:  # noqa: BLE001
                pass

    try:
        asyncio.run_coroutine_threadsafe(_go(), loop)
    except Exception:  # noqa: BLE001
        return False
    return True
