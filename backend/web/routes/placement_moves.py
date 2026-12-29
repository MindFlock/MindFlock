"""Moving running sessions between your devices: the handoff route, the
moves, the offload proposals (docs/placement.md "Moving a running
session", "Offload").

* ``POST /api/instances/{title}/handoff`` — ``{device | "auto", reason?,
  note?, wait?, unchecked_ok?}``: move the session (core.placement_handoff).
  202 with the move running, or 200 with the finished move when ``wait``.
* ``POST /api/instances/{title}/handoff/cancel`` — (receiving side) Cancel
  move on a copy still held for its sender: the person here only.
* ``GET  /api/placement/handoff/{id}`` · ``POST …/release`` · ``…/abort`` —
  (receiving side) the sender's status read, release and rollback.
* ``GET  /api/placement/moves`` · ``POST /api/placement/moves/{id}/undo``.
* ``GET  /api/placement/proposals`` · ``POST …/{id}/accept`` · ``…/dismiss``.
* ``GET  /api/placement/stays?title=…`` — why each named session stays put
  (the never-move rules' short words; "" = it may move by itself).

``unchecked_ok`` (Move anyway: what couldn't be checked is allowed) counts
only from the person at this device (``_person_here``), and over a link
only for a verified move back to the device the session came from.

Background (off under pytest): the overload watch (core.placement_offload).
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import placement as _placement
from backend.web.core import placement_handoff as _handoff
from backend.web.core import placement_offload as _offload
from backend.web.routes import _server


@contextlib.asynccontextmanager
async def _lifespan(_app):
    from backend.web.core import restart as _restart

    tasks = []
    if not _restart._under_pytest():
        tasks.append(asyncio.create_task(_offload.loop()))
        tasks.append(asyncio.create_task(_recover_later()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()


async def _recover_later() -> None:
    """A move cut short by a restart resolves once the devices are known
    again (discovery runs at boot): the source stays, the copy is cancelled."""
    await asyncio.sleep(20.0)
    await asyncio.to_thread(_handoff.settle_left_over)
    try:
        await _handoff.recover()
    except Exception:  # noqa: BLE001
        pass


router = APIRouter(lifespan=_lifespan)


def _refusal(request: Request, msg: str = "") -> "JSONResponse | None":
    """This device's own UI and agents only: never a guest link, never a
    request over the device link (another device acts through its OWN
    placement, which asks this one only for :func:`post_handoff`'s move
    back)."""
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote

    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {"error": msg or "act from this computer", "code": "remote"},
            status_code=403,
        )
    return None


async def _start_refusal(request: Request) -> "JSONResponse | None":
    """:func:`_refusal`, and a stranger may not start a move either: it acts
    on another computer with this one's key, so on a computer that asks for
    no sign-in the caller must be the owner's (``auth.may_configure``)."""
    refused = _refusal(request)
    if refused is None and not await _auth.may_configure(request.scope):
        refused = _auth.configure_refused()
    return refused


def _verified_move_back(request: Request, title: str, inst, device: str) -> bool:
    """A move back asked by the device that placed ``title`` here, over a
    VERIFIED (pinned-key) link, to itself."""
    from backend.web.core import remote_origin as _remote_origin

    who = _remote_origin.caller(request)
    rec = _remote_origin.placed_from(title, inst)
    return bool(
        rec is not None
        and rec.get("verified")
        and who.get("verified")
        and who.get("device")
        and str(who.get("device")) == str(rec.get("device") or "")
        and device == str(who.get("device"))
    )


def _move_back_refusal(request: Request, title: str, inst, device: str):
    """A move asked over the device link: allowed only to send ``title`` BACK
    to the asking device, and only when that device's placement put it here
    (remote_origin.note_placed — the link's identity, as surely as then)."""
    from backend.web.core import remote_origin as _remote_origin

    who = _remote_origin.caller(request)
    rec = _remote_origin.placed_from(title, inst)
    ok = (
        rec is not None
        and who.get("device")
        and str(who.get("device")) == str(rec.get("device") or "")
        and device == str(who.get("device"))
        and not (rec.get("verified") and not who.get("verified"))
    )
    if ok:
        return None
    return JSONResponse(
        {
            "error": "another computer may only move a session back to itself, "
            "and only one its placement put here",
            "code": "not_origin",
        },
        status_code=403,
    )


@router.get("/api/placement/moves")
async def get_moves() -> JSONResponse:
    return JSONResponse({"moves": _handoff.moves()})


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    return body if isinstance(body, dict) else {}


async def _person_here(request: Request) -> bool:
    """The person at THIS device (core.auth.privileged: not relayed, not a
    guest link; a local browser, the desktop app, a credential): the only
    caller whose "Move anyway" counts."""
    from backend.web.core import auth as _auth
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote

    if _guests.scope_guest(request) is not None or _remote.from_remote(request):
        return False
    return bool(await _auth.privileged(request.scope))


def _ask(res: dict) -> "JSONResponse | None":
    """A move refused with what couldn't be checked: the same question the
    Move dialog shows (409 ``{code: "unchecked", ask: true}``)."""
    if res.get("code") == "unchecked" and res.get("ask"):
        return JSONResponse(
            {
                "error": str(res.get("error") or ""),
                "code": "unchecked",
                "ask": True,
                "unchecked": res.get("unchecked") or [],
            },
            status_code=409,
        )
    return None


@router.post("/api/placement/moves/{mid}/undo")
async def post_undo(mid: str, request: Request) -> JSONResponse:
    """Move it back. ``{unchecked_ok}`` — the person here said move anyway
    to what the other device couldn't check — counts only from the person at
    this device."""
    refused = await _start_refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    ok_anyway = body.get("unchecked_ok") is True and await _person_here(request)
    res = await _handoff.undo(mid, unchecked_ok=ok_anyway)
    move = res.get("move") if isinstance(res.get("move"), dict) else {}
    asked = _ask(move)
    if asked is not None and not res.get("ok"):
        return asked
    if not res.get("ok") and not res.get("error"):
        # What the other device said (or why it can't be asked again), for
        # the toast.
        res = dict(res, error=str(move.get("error") or "could not move it back"))
    return JSONResponse(res, status_code=200 if res.get("ok") else 409)


#: The most sessions one ``GET /api/placement/stays`` checks (each reads git
#: and the ports).
STAYS_MAX = 8


@router.get("/api/placement/stays")
async def get_stays(request: Request) -> JSONResponse:
    """Why each named session stays put (This computer's "Biggest sessions
    here", SPEC §13.1): ``?title=a&title=b`` → ``{"stays": {title: words}}``,
    words "" when it may move by itself now, else the short reason
    (core.placement_handoff.stays: "dev server on :5173", "you pinned it").
    At most :data:`STAYS_MAX` titles; the checks run off the event loop."""
    refused = _refusal(request)
    if refused is not None:
        return refused
    titles = []
    for t in request.query_params.getlist("title"):
        if t and t not in titles:
            titles.append(t)
    titles = titles[:STAYS_MAX]
    out = {}
    for t in titles:
        out[t] = await asyncio.to_thread(_offload._stays, t)
    return JSONResponse({"stays": out})


@router.get("/api/placement/proposals")
async def get_proposals() -> JSONResponse:
    return JSONResponse({"proposals": _offload.proposals()})


@router.post("/api/placement/proposals/{pid}/accept")
async def post_accept(pid: str, request: Request) -> JSONResponse:
    refused = await _start_refusal(request)
    if refused is not None:
        return refused
    body = await _body(request)
    ok_anyway = body.get("unchecked_ok") is True and await _person_here(request)
    res = await asyncio.to_thread(_offload.accept, pid, unchecked_ok=ok_anyway)
    if res is None:
        return JSONResponse(
            {"error": "no such proposal (already handled?)"}, status_code=404
        )
    asked = _ask(res)
    if asked is not None:
        return asked  # the proposal stays: Move anyway accepts it again
    if res.get("code") == "target_refused":
        # The device it named no longer takes it (re-checked on accept).
        return JSONResponse(res, status_code=409)
    return JSONResponse(res, status_code=202)


@router.post("/api/placement/proposals/{pid}/dismiss")
async def post_dismiss(pid: str, request: Request) -> JSONResponse:
    refused = _refusal(request)
    if refused is not None:
        return refused
    # Off the loop: it reads the CPU level (core.cpu_level) and writes files.
    return JSONResponse({"ok": await asyncio.to_thread(_offload.dismiss, pid)})


def _sender_refusal(request: Request, title: str) -> "JSONResponse | None":
    """A handoff's status and release: this device's own UI and agents, or
    the device whose placement created ``title`` here (the link's identity,
    as surely as then). Never a guest link."""
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote
    from backend.web.core import remote_origin as _remote_origin
    from backend.web import server as _srv

    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if not _remote.from_remote(request):
        return None
    inst = _srv.ENGINE.instances.get(title)
    who = _remote_origin.caller(request)
    rec = _remote_origin.placed_from(title, inst) if inst is not None else None
    if (
        rec is not None
        and who.get("device")
        and str(who.get("device")) == str(rec.get("device") or "")
        and not (rec.get("verified") and not who.get("verified"))
    ):
        return None
    return JSONResponse(
        {"error": "only the computer that sent it may ask", "code": "not_origin"},
        status_code=403,
    )


@router.get("/api/placement/handoff/{hid}")
async def get_received(hid: str, request: Request) -> JSONResponse:
    # Off the event loop: the proof that a carried conversation resumed asks
    # the agent's CLI (session_handoff.decide; TTL-cached, but a probe can run
    # for seconds).
    r = await asyncio.to_thread(_handoff.status_of, hid)
    if r is None:
        why = _start_failed_for(hid, request)
        if why:
            return JSONResponse({"state": "failed", "error": why})
        return JSONResponse({"error": "no handoff %s here" % hid}, status_code=404)
    refused = _sender_refusal(request, str(r.get("title") or ""))
    if refused is not None:
        return refused
    return JSONResponse(r)


def _start_failed_for(hid: str, request: Request) -> str:
    """Why this move's copy could not start here, for this computer's own UI
    or the computer that sent it (its session is gone, so its sender is the
    one written down when it came); anyone else hears nothing."""
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote
    from backend.web.core import remote_origin as _remote_origin

    rec = _handoff.start_failed(hid)
    if rec is None or _guests.scope_guest(request) is not None:
        return ""
    if _remote.from_remote(request):
        who = _remote_origin.caller(request)
        device = str(who.get("device") or "")[:63]
        if not device or device != rec.get("from"):
            return ""
        if rec.get("from_verified") and not who.get("verified"):
            return ""
    return str(rec.get("error") or "")


@router.post("/api/placement/handoff/{hid}/release")
async def post_release(hid: str, request: Request) -> JSONResponse:
    """The sender closed its copy: the agent here may start on its brief."""
    r = _handoff.received(hid)
    if r is None:
        return JSONResponse({"error": "no handoff %s here" % hid}, status_code=404)
    refused = _sender_refusal(request, str(r.get("title") or ""))
    if refused is not None:
        return refused
    res = await asyncio.to_thread(_handoff.release, hid)
    return JSONResponse(res, status_code=200 if res.get("ok") else 409)


async def _discard_for_sender(hid: str, request: Request) -> dict:
    """The answer to an abort for a move that made nothing here: what that
    device sent for it is dropped. Only over the device link (the caller's
    own identity decides whose transfers), never for a guest link."""
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote
    from backend.web.core import remote_origin as _remote_origin

    out: dict = {"ok": True, "gone": True}
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — no body: nothing named
        body = None
    sent = body.get("transfers") if isinstance(body, dict) else None
    if not isinstance(sent, list) or not sent:
        return out
    if _guests.scope_guest(request) is not None or not _remote.from_remote(request):
        out["discarded"] = []
        return out
    who = _remote_origin.caller(request)
    out["discarded"] = await asyncio.to_thread(
        _handoff.discard_sent,
        hid,
        sent,
        str(who.get("device") or ""),
        bool(who.get("verified")),
    )
    return out


@router.post("/api/placement/handoff/{hid}/abort")
async def post_abort(hid: str, request: Request) -> JSONResponse:
    """The sender rolled back (or restarted mid-move): the copy made here for
    this move closes, and what a person queued on it goes back in the
    answer (``queued``) so the sender keeps it. Unknown id = already gone;
    then the inbox transfers the body names (``{transfers: [id]}``: what
    the sender sent for this move before it stopped) leave the inbox when
    that device sent them (``discarded``, core.placement_handoff.discard_sent)."""
    r = _handoff.received(hid)
    if r is None:
        return JSONResponse(await _discard_for_sender(hid, request))
    title = str(r.get("title") or "")
    refused = _sender_refusal(request, title)
    if refused is not None:
        return refused
    res = await asyncio.to_thread(_handoff.abort, hid)
    if not res.get("ok"):
        # Taken over here (core.placement_handoff._in_use): nothing closes.
        return JSONResponse(res, status_code=409)
    from backend.web import server as _srv

    # The conversation placed for the copy is undone only AFTER its agent
    # is closed (core.placement_handoff.finish_abort): read its record now,
    # the close drops it.
    conv = (_handoff.received(hid) or r).get("conversation")
    # Closed while held (abort re-took the hold of a copy whose hold had
    # ended, and looked again under it) — only the copy made for THIS move
    # (pinned by its creation time), never a later session of the same
    # name — then the record and its hold go.
    inst = _srv.ENGINE.instances.get(title) if title else None
    if inst is None:
        # No session here: settled as an orphan (its tmux session ends only
        # when it is certainly the copy's), never dropped blind.
        await asyncio.to_thread(_handoff.settle_missing, hid)
        return JSONResponse(res)
    if _handoff.is_copy(hid, inst):
        try:
            resp = await _srv._end_session_response(title, wipe=False)
            failed = getattr(resp, "status_code", 500) >= 400
        except Exception:  # noqa: BLE001
            failed = True
        if failed:
            # Nothing undone: the copy keeps running on its conversation,
            # and its record keeps what undoes it (a later abort, the
            # orphan settle at the next start).
            _handoff.abort_failed(hid)
            return JSONResponse(
                {
                    "ok": False,
                    "code": "close_failed",
                    "title": title,
                    "error": "the copy of %s here could not be closed: it keeps "
                    "running, with its conversation" % title,
                },
                status_code=409,
            )
        # The close answers once it is recorded; the agent's tmux session
        # is killed later, on the teardown pool. The conversation is undone
        # only once that agent has really stopped — waited for here, off
        # the event loop, inside the sender's own wait for this answer.
        if not await asyncio.to_thread(
            _handoff.copy_stopped, title, _handoff.ABORT_STOP_WAIT_S
        ):
            # Still stopping, or its stop failed: nothing is undone now and
            # the placement's record stays; the undo runs once the agent is
            # really gone.
            _handoff.abort_failed(hid)
            _handoff.undo_when_stopped(hid, conv, title)
            return JSONResponse(
                {
                    "ok": False,
                    "code": "close_failed",
                    "closing": True,
                    "title": title,
                    # The close cleared the copy's queue: what a person
                    # queued on it goes back now, as in a finished abort.
                    "queued": res.get("queued") or [],
                    "error": "the copy of %s here was closed, but its agent has "
                    "not stopped yet: its conversation is put back once it has" % title,
                },
                status_code=409,
            )
    await asyncio.to_thread(
        _handoff.finish_abort, hid, conv, title, _handoff.ABORT_LOCK_WAIT_S
    )
    _handoff.drop_received(hid)
    return JSONResponse(res)


@router.post("/api/instances/{title}/handoff/cancel")
async def post_cancel_arrival(title: str, request: Request) -> JSONResponse:
    """Cancel this move (the person here, on a copy still held for its
    sender): its brief is parked, its input freed, a To-do says the original
    may still be running on the sender, and the sender learns it when it
    next asks. The person at this device only."""
    if not await _person_here(request):
        return JSONResponse(
            {
                "error": "only you, on this computer, can cancel a move into it",
                "code": "person",
            },
            status_code=403,
        )
    res = await asyncio.to_thread(_handoff.cancel_receiving, title)
    return JSONResponse(res, status_code=200 if res.get("ok") else 409)


@router.post("/api/instances/{title}/handoff")
async def post_handoff(title: str, request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    body = body if isinstance(body, dict) else {}
    device = str(body.get("device") or "").strip()
    reason = str(body.get("reason") or "")[:300]
    note = str(body.get("note") or "")[:1500]
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return JSONResponse(
            {"error": "no session %s here" % title, "code": "unknown_session"},
            status_code=404,
        )
    from backend.web.core import guests as _guests
    from backend.web.core import remote as _remote

    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _remote.from_remote(request):
        refused = _move_back_refusal(request, title, inst, device)
        if refused is None:
            _auth.caller_vouched()
    else:
        refused = await _start_refusal(request)
    if refused is not None:
        return refused
    # The person saw what couldn't be checked (409 "unchecked") and said
    # move anyway — counted only from the person at this device, or from the
    # verified device asking to have its own session back (Move it back:
    # that device sends it only after ITS person said move anyway there).
    unchecked_ok = body.get("unchecked_ok") is True and (
        await _person_here(request)
        or (
            _remote.from_remote(request)
            and _verified_move_back(request, title, inst, device)
        )
    )
    if device in ("", "auto"):
        row = _handoff._row(title)
        task = {
            "prompt": str(row.get("task") or row.get("last_prompt_full") or ""),
            "repo_path": str(getattr(inst, "Path", "") or ""),
            "program": str(getattr(inst, "Program", "") or ""),
            "background": True,
        }
        d = await asyncio.to_thread(_placement.advise, task)
        if not d or d.get("here"):
            why = (d or {}).get("reason") or "there is no other computer to move it to"
            return JSONResponse(
                {"error": why, "code": "stays", "placement": d}, status_code=409
            )
        device = d["device"]
        reason = reason or d["reason"]

    def _last_reply() -> str:
        try:
            view, text, fallback, oerr, _st = srv._agent_output(
                inst, title, "last_reply"
            )
        except Exception:  # noqa: BLE001
            return ""
        if oerr is not None or fallback or view != "last_reply":
            return ""
        return text or ""

    # A session that was just created (or just moved here) is in the sessions
    # snapshot a tick later: wait for its row rather than refuse "not listed".
    for _ in range(30):
        if await asyncio.to_thread(_handoff._row, title):
            break
        await asyncio.sleep(0.5)
    if body.get("wait"):
        res = await _handoff.move(
            title,
            device,
            reason=reason,
            note=note,
            last_reply=_last_reply,
            unchecked_ok=unchecked_ok,
        )
        code = {"done": 200, "refused": 409}.get(res.get("state"), 502)
        return JSONResponse(res, status_code=code)
    try:
        _handoff.checks(title, unchecked_ok=unchecked_ok)
    except _handoff.Refusal as r:
        return JSONResponse(r.body(), status_code=r.status)
    started = _handoff.start_background(
        title,
        device,
        reason=reason,
        note=note,
        last_reply=_last_reply,
        unchecked_ok=unchecked_ok,
    )
    return JSONResponse(started, status_code=202)
