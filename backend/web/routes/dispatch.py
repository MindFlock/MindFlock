"""Dispatch: one message, split into thoughts, each sent where it belongs
(SPEC §8.3; ``core.prompt_router.split`` and its batches; docs/web-api.md
"Dispatch").

* ``POST /api/dispatch`` ``{text, tickets?: [{source, id, title}]}`` →
  ``{"batch"}``: the message split and placed. Each placed piece waits the
  grace (Settings › New work › Dispatch, 5 s by default), then goes through
  the door that already does the job: a session's ``/send`` (dialog-safe,
  queued when it is busy), a new session (``POST /api/instances``'s path), an
  idea (Your list), a schedule (a template with a timer) or a ticket's start.
  A held piece waits for a pick. ``tickets``: the Incoming items a piece may
  start (the caller already has them).
* ``GET /api/dispatch`` → ``{"batches": [oldest … newest], "settings"}``;
  ``GET /api/dispatch/{batch}`` → ``{"batch"}``.
* ``POST /api/dispatch/{batch}/{piece}/undo`` → ``{"batch", "piece"}``.
  Inside the grace it reaches nobody. After it: a new session (or a
  ticket's) is stopped and removed, an idea or schedule removed, a prompt
  still in a session's queue taken out. A prompt already typed into an agent
  cannot be taken back: 409 ``{"error", "cannot_undo": true}`` saying so.
* ``POST /api/dispatch/{batch}/{piece}/move`` ``{to?: place, start_anyway?}``
  → ``{"batch", "piece"}``: the old place loses it (as Undo would; a typed
  prompt stays where it was, and the piece says so in ``kept_by``) and the
  new place gets it after the grace. No ``to``: the same place again ("Send
  it again" after an Undo, "Start anyway" after a low-memory refusal).
* ``POST /api/dispatch/{batch}/{piece}/pick`` ``{choice: 0 | 1}`` or ``{to}``
  → a held piece given one of its places (or any place).
* ``GET`` / ``POST /api/dispatch/settings`` ``{grace_s?, start_new?,
  ask_if_working?, model?}`` → the settings. ``DELETE /api/dispatch`` → clears
  the history (batches still going stay).

A dispatch never reaches further than the person who typed it: a guest link
is 403 here, an answer-only phone is 403 at the gate (``core.phone_gate``,
deny by default) and here, every piece goes through a door that checks the
caller again (``/send``, the session start, the template save's
``may_configure``), and only the person who sent a message may undo or move
its pieces. Routes translate HTTP into core calls, and run the grace timers.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import guests as _guests
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import prompt_router as _pr
from backend.web.routes import _server
from backend.web.routes import router as _router_routes

router = APIRouter()

#: Tickets a message may offer, at most.
TICKETS_MAX = 50

#: The grace timers running in this process, one per batch.
_TIMERS: Dict[str, asyncio.Task] = {}
#: How often each batch's timer was asked to look again (see _run_batch).
_POKES: Dict[str, int] = {}


# --------------------------------------------------------------------------- #
# Who may
# --------------------------------------------------------------------------- #
def _refused(request: Request) -> Optional[JSONResponse]:
    """A guest link or an answer-only phone may not dispatch (the gate also
    refuses the phone; this holds even if a path slips past it)."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _phone_gate.is_answer_only(request.scope):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _err(err: _pr.DispatchError) -> JSONResponse:
    return JSONResponse(dict({"error": str(err)}, **err.extra), status_code=err.status)


def _person(request: Request) -> str:
    return _auth.request_person(request)


# --------------------------------------------------------------------------- #
# The doors each piece goes through (module-level: tests replace them)
# --------------------------------------------------------------------------- #
def _session_rows(request) -> list:
    return _router_routes._session_rows(request)


def _guess(text: str) -> Optional[dict]:
    return _router_routes._guess(text)


def _split(text: str, rows: list, tickets: list, settings: dict) -> list:
    """:func:`core.prompt_router.split` with the real model."""
    return _pr.split(text, rows, tickets=tickets, settings=settings, guess=_guess)


async def _send_session(title: str, text: str, request) -> Tuple[int, dict]:
    return await _router_routes._send_to(title, text, request)


async def _start_new(
    text: str, repo_path: str, start_anyway: bool, request
) -> Tuple[int, dict]:
    return await _router_routes._start_new(text, repo_path, start_anyway, request)


def _queue_ids(title: str) -> List[str]:
    from backend.web.core import prompt_queue as _pq

    try:
        return [str(i.get("id")) for i in _pq.list_queue(title) if i.get("id")]
    except Exception:  # noqa: BLE001 — no queue: nothing waits
        return []


def _unqueue(title: str, item_id: str) -> bool:
    """Take a prompt out of a session's queue → whether it was still there
    (not typed yet)."""
    from backend.web.core import prompt_queue as _pq

    if item_id not in _queue_ids(title):
        return False
    _pq.remove_item(title, item_id)
    try:
        _server()._emit_queue_changed(title)
    except Exception:  # noqa: BLE001 — the list redraws on its next read
        pass
    return True


async def _remove_session(title: str) -> Tuple[int, dict]:
    resp = await _server().delete_instance(title)
    return resp.status_code, _body(resp)


def _add_idea(text: str, repo: str) -> dict:
    from backend.web.core import idea_backlog as _ib

    return _ib.add(text, repo=repo)


def _remove_idea(idea_id: str) -> Optional[str]:
    """Take an idea off Your list → None, or why not (it started)."""
    from backend.web.core import idea_backlog as _ib

    idea = _ib.get(idea_id)
    if idea is None:
        return None  # already gone: nothing to take back
    if idea.get("status") != "waiting":
        return "It already started as %s." % (idea.get("session") or "a session")
    _ib.delete(idea_id)
    return None


async def _add_schedule(place: dict, request) -> Tuple[bool, dict]:
    """A template with the piece's timer, saved the way ``POST
    /api/templates`` saves one (the same checks, ``may_configure`` first)."""
    from backend.web.addons import templates as _tpl
    from backend.web.core import template_schedule as _ts

    if not await _auth.may_configure(request.scope):
        return False, {"error": _auth.CONFIGURE_REFUSED}
    prompt = str(place.get("prompt") or "")
    base = prompt if len(prompt) <= 60 else prompt[:59].rstrip() + "…"
    taken = {str(t.get("name") or "").lower() for t in _tpl.list_templates()}
    name, n = base or "Scheduled task", 2
    while name.lower() in taken:
        name, n = "%s %d" % (base, n), n + 1
    body = {
        "name": name,
        "prompt": prompt,
        "repo_path": str(place.get("repo_path") or ""),
        "schedule": place.get("schedule"),
    }
    try:
        body["schedule"] = _ts.normalize_schedule(body["schedule"])
    except ValueError as err:
        return False, {"error": str(err)}
    problem = _ts.run_problem(body) if body["schedule"] else "it says no time"
    if problem:
        return False, {"error": "can't schedule it: " + problem}
    refusal = _tpl.save_refusal(body)
    if refusal is not None:
        return False, refusal
    saved = await asyncio.to_thread(_tpl.save_template, body)
    return True, {"template": saved["name"]}


async def _remove_schedule(name: str, request) -> Optional[str]:
    from backend.web.addons import templates as _tpl

    if not await _auth.may_configure(request.scope):
        return _auth.CONFIGURE_REFUSED
    await asyncio.to_thread(_tpl.delete_template, name)
    return None


async def _start_ticket(place: dict, request) -> Tuple[int, dict]:
    resp = await _server().ticket_force_start(
        {"source": place.get("source"), "id": place.get("id")}, request
    )
    return resp.status_code, _body(resp)


def _body(resp) -> dict:
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    return body if isinstance(body, dict) else {}


def _record(piece: dict, target: str, new: bool, status: str) -> None:
    """A line in the send history (Recently sent), as the router keeps one."""
    try:
        _pr.record(
            {
                "text": piece.get("text"),
                "target": target,
                "new": new,
                "how": "dispatch",
                "reason": piece.get("why"),
                "confidence": piece.get("confidence"),
                "status": status,
            }
        )
    except Exception:  # noqa: BLE001 — the history is a nicety
        pass


# --------------------------------------------------------------------------- #
# Landing and taking back
# --------------------------------------------------------------------------- #
async def _land(piece: dict, request) -> Tuple[str, dict]:
    """Send one claimed piece to its place → ``(state, fields)`` for
    :func:`core.prompt_router.settle`."""
    to = piece.get("to") or {}
    kind = to.get("kind")
    text = str(piece.get("text") or "")
    if kind == "session":
        titles = [to.get("title")] + list(to.get("also") or [])
        queued: Dict[str, str] = {}
        typed: List[str] = []
        errors: List[str] = []
        for title in titles:
            before = set(_queue_ids(title))
            status, body = await _send_session(title, text, request)
            if status >= 300:
                errors.append("%s: %s" % (title, body.get("error") or status))
                continue
            if body.get("queued"):
                new_ids = [i for i in _queue_ids(title) if i not in before]
                queued[title] = new_ids[-1] if new_ids else ""
            else:
                typed.append(title)
            _record(piece, title, False, "queued" if body.get("queued") else "sent")
        if not typed and not queued:
            return "failed", {"error": "; ".join(errors)}
        result = {"typed": typed, "queued": queued}
        if errors:
            result["errors"] = errors
        state = "queued" if queued and not typed else "sent"
        return state, {"result": result}
    if kind in ("new", "ticket"):
        if kind == "new":
            status, body = await _start_new(
                text,
                str(to.get("repo_path") or ""),
                piece.get("start_anyway") is True,
                request,
            )
        else:
            status, body = await _start_ticket(to, request)
        if status >= 300:
            fields = {"error": str(body.get("error") or "HTTP %d" % status)}
            if body.get("memory_confirm"):
                fields["error"] = str(
                    body.get("message") or "This computer is short of memory"
                )
                fields["memory_confirm"] = True
            return "failed", fields
        title = str(body.get("title") or body.get("session") or "")
        if kind == "new":
            _record(piece, title, True, "started")
        return "sent", {"result": {"session": title}, "memory_confirm": None}
    if kind == "idea":
        try:
            idea = await asyncio.to_thread(
                _add_idea, text, str(to.get("repo_path") or "")
            )
        except Exception as err:  # noqa: BLE001 — a full list says so
            return "failed", {"error": str(err)}
        return "sent", {"result": {"idea": idea.get("id")}}
    if kind == "schedule":
        ok, body = await _add_schedule(to, request)
        if not ok:
            return "failed", {"error": str(body.get("error") or "not saved")}
        return "sent", {"result": body}
    return "failed", {"error": "no place to go"}


async def _reverse(piece: dict, request) -> Tuple[Optional[str], List[str]]:
    """Take a piece back from where it landed → ``(None, [])``, or ``(why
    not, typed)``: ``typed`` names the sessions that typed a queued prompt
    in before Undo reached it (it cannot be taken back from them)."""
    to = piece.get("to") or {}
    res = piece.get("result") or {}
    kind = to.get("kind")
    if kind == "session":
        if res.get("typed"):
            return "%s already has it." % ", ".join(res["typed"]), []
        missed = []
        for title, item in (res.get("queued") or {}).items():
            if not item or not await asyncio.to_thread(_unqueue, title, item):
                missed.append(title)
        if missed:
            return (
                "%s typed it in before Undo: a prompt typed into an agent can't "
                "be taken back. Send a correction instead." % ", ".join(missed)
            ), missed
        return None, []
    if kind in ("new", "ticket"):
        title = res.get("session")
        if not title:
            return None, []
        status, body = await _remove_session(title)
        if status >= 300 and status != 404:
            why = str(body.get("detail") or body.get("error") or "HTTP %d" % status)
            return "%s was not removed: %s" % (title, why), []
        return None, []
    if kind == "idea" and res.get("idea"):
        return await asyncio.to_thread(_remove_idea, res["idea"]), []
    if kind == "schedule" and res.get("template"):
        return await _remove_schedule(res["template"], request), []
    return None, []


async def _reverse_safely(piece: dict, request) -> Tuple[Optional[str], List[str]]:
    try:
        return await _reverse(piece, request)
    except Exception as err:  # noqa: BLE001 — said, never a stuck piece
        return "It could not be taken back: %s" % (err or type(err).__name__), []


def _typed_now(result: dict, typed: List[str]) -> dict:
    """``result`` with the sessions in ``typed`` moved from queued to typed."""
    res = dict(result or {})
    queued = dict(res.get("queued") or {})
    for t in typed:
        queued.pop(t, None)
    res["queued"] = queued
    res["typed"] = list(res.get("typed") or []) + [
        t for t in typed if t not in (res.get("typed") or [])
    ]
    return res


async def _go(batch_id: str, piece_id: str, request, now=None) -> None:
    """Send one piece if its grace is over and nobody else took it."""
    piece = await asyncio.to_thread(_pr.claim, batch_id, piece_id, now)
    if piece is None:
        return
    try:
        state, fields = await _land(piece, request)
    except Exception as err:  # noqa: BLE001 — a crash is a failed piece, said
        state, fields = "failed", {"error": str(err) or type(err).__name__}
    if state != "failed":
        fields.setdefault("error", None)
    await asyncio.to_thread(_pr.settle, batch_id, piece_id, state, **fields)


def _later_request(request: Request) -> Request:
    """The request as a piece sent after the grace carries it: the same
    caller (its scope: who, from where), no body."""
    return Request(dict(request.scope))


#: Seconds a batch's timer sleeps at most before it looks again (a move may
#: have given a piece a new grace meanwhile).
_LOOK_S = 0.5


async def _run_batch(batch_id: str, request) -> None:
    """A batch's grace timer: send its due pieces in the order they were
    written (two thoughts for one session reach it in order), sleep until
    the next one is due, stop when none waits and nothing poked it."""
    me = asyncio.current_task()
    try:
        while True:
            seen = _POKES.get(batch_id, 0)
            try:
                batch = await asyncio.to_thread(_pr.get_batch, batch_id)
            except _pr.DispatchError:
                break
            now = time.time()
            waiting = [p for p in batch["pieces"] if p.get("state") == "waiting"]
            due = [p for p in waiting if float(p.get("goes_at") or 0) <= now]
            for p in due:
                await _go(batch_id, p["id"], request)
            if due:
                continue
            if not waiting:
                if _POKES.get(batch_id, 0) == seen:
                    break
                continue
            nxt = min(float(p.get("goes_at") or 0) for p in waiting) - now
            await asyncio.sleep(max(0.05, min(nxt, _LOOK_S)))
    finally:
        if _TIMERS.get(batch_id) is me:
            _TIMERS.pop(batch_id, None)
            _POKES.pop(batch_id, None)


def _arm(batch_id: str, request) -> None:
    """Make sure the batch's timer runs (it picks up every waiting piece,
    a moved one too). Module-level: tests replace it."""
    _POKES[batch_id] = _POKES.get(batch_id, 0) + 1
    task = _TIMERS.get(batch_id)
    if task is None or task.done():
        _TIMERS[batch_id] = asyncio.create_task(
            _run_batch(batch_id, _later_request(request))
        )


async def flush_due(request, now: Optional[float] = None) -> None:
    """Send every piece whose grace is over (each still claimed once)."""
    for batch_id, piece_id in await asyncio.to_thread(_pr.due, now):
        await _go(batch_id, piece_id, request, now)


async def _start(batch: dict, request, grace: float) -> None:
    """Send what is due now (in order), or arm the batch's timer."""
    waiting = [p for p in batch["pieces"] if p.get("state") == "waiting"]
    if not waiting:
        return
    if grace > 0:
        _arm(batch["id"], request)
        return
    for p in waiting:
        await _go(batch["id"], p["id"], request)


# --------------------------------------------------------------------------- #
# Reading a request
# --------------------------------------------------------------------------- #
def _tickets(raw) -> Optional[list]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    out = []
    for t in raw[:TICKETS_MAX]:
        if not isinstance(t, dict):
            return None
        tid = str(t.get("id") or "").strip()
        if not tid:
            continue
        out.append(
            {
                "source": str(t.get("source") or "")[:100],
                "id": tid[:100],
                "title": str(t.get("title") or "")[:300],
            }
        )
    return out


def _place(raw, piece: dict, rows: list) -> Tuple[Optional[dict], str]:
    """A place a person gave (move, pick) → ``(place, "")`` or ``(None,
    why)``."""
    if not isinstance(raw, dict) or raw.get("kind") not in _pr.PLACE_KINDS:
        return None, "to must be a place: kind session, new, idea, schedule or ticket"
    kind = raw["kind"]
    text = str(piece.get("text") or "")
    if kind == "session":
        titles = {_pr._name(r) for r in _pr.candidates(rows)}
        title = str(raw.get("title") or "")
        if title not in titles:
            return None, "No session is called %s." % (title or "that")
        return _pr.place_session(title), ""
    if kind == "new":
        place = _pr.place_new(text, _guess(text))
        if raw.get("repo_path"):
            place["repo_path"] = str(raw["repo_path"])
        return place, ""
    if kind == "idea":
        return _pr.place_idea(), ""
    if kind == "ticket":
        if not raw.get("source") or not raw.get("id"):
            return None, "a ticket needs its source and id"
        return _pr.place_ticket(raw), ""
    # A schedule: its words say when ("every Friday at 9").
    cue = _pr.schedule_cue(str(raw.get("when") or "")) or _pr.schedule_cue(text)
    if cue is None:
        return None, "Say when it runs, e.g. “every Friday at 9:00”."
    prompt = str(raw.get("prompt") or "") or (
        (_pr.schedule_cue(text) or {}).get("prompt") or text
    )
    place = {"kind": "schedule", "when": cue["when"], "schedule": cue["schedule"]}
    place["prompt"] = prompt
    folder = str(raw.get("repo_path") or "") or _pr._folder_for(prompt, rows, _guess)
    if not folder:
        folder, _name = _pr._usual_folder(_pr.candidates(rows))
    if not folder:
        return None, "A schedule needs a folder to run in: give repo_path."
    place["repo_path"] = folder
    return place, ""


def _mine(batch: dict, request) -> None:
    """Only the person who sent a message changes its pieces."""
    if str(batch.get("person") or "") != _person(request):
        raise _pr.DispatchError("Someone else sent this.", status=403)


def _answer(out: dict) -> JSONResponse:
    piece_id = out["piece"]["id"]
    batch = _pr.view_batch(out["batch"])
    piece = next(p for p in batch["pieces"] if p["id"] == piece_id)
    return JSONResponse({"batch": batch, "piece": piece})


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@router.get("/api/dispatch/settings")
async def dispatch_settings_get(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_pr.dispatch_settings))


@router.post("/api/dispatch/settings")
async def dispatch_settings_set(payload: dict, request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    patch = payload if isinstance(payload, dict) else {}
    if "grace_s" in patch and (
        isinstance(patch["grace_s"], bool)
        or not isinstance(patch["grace_s"], (int, float))
        or not 0 <= patch["grace_s"] <= _pr.GRACE_MAX_S
    ):
        return _bad("grace_s must be 0 to %d seconds" % _pr.GRACE_MAX_S)
    for k in ("start_new", "ask_if_working"):
        if k in patch and not isinstance(patch[k], bool):
            return _bad("%s must be true or false" % k)
    if "model" in patch and patch["model"] not in ("auto", "words"):
        return _bad("model must be auto or words")
    return JSONResponse(await asyncio.to_thread(_pr.set_dispatch_settings, patch))


@router.post("/api/dispatch")
async def dispatch(payload: dict, request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    text = str(payload.get("text") or "").strip()[: _pr.TEXT_MAX]
    if not text:
        return _bad("empty message")
    tickets = _tickets(payload.get("tickets"))
    if tickets is None:
        return _bad("tickets must be a list of {source, id, title}")
    settings = await asyncio.to_thread(_pr.dispatch_settings)
    rows = await asyncio.to_thread(_session_rows, request)
    pieces = await asyncio.to_thread(_split, text, rows, tickets, settings)
    if not pieces:
        return _bad("nothing to send")
    try:
        batch = await asyncio.to_thread(
            _pr.new_batch, text, pieces, settings["grace_s"], _person(request)
        )
    except _pr.DispatchError as err:
        return _err(err)
    await _start(batch, request, float(settings["grace_s"]))
    batch = await asyncio.to_thread(_pr.get_batch, batch["id"])
    return JSONResponse({"batch": _pr.view_batch(batch)})


@router.get("/api/dispatch")
async def dispatch_list(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    got = await asyncio.to_thread(_pr.batches)
    now = time.time()
    return JSONResponse(
        {
            "batches": [_pr.view_batch(b, now) for b in got],
            "settings": await asyncio.to_thread(_pr.dispatch_settings),
        }
    )


@router.delete("/api/dispatch")
async def dispatch_clear(request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    await asyncio.to_thread(_pr.clear_batches)
    return JSONResponse({"batches": [_pr.view_batch(b) for b in _pr.batches()]})


@router.get("/api/dispatch/{batch_id}")
async def dispatch_get(batch_id: str, request: Request) -> JSONResponse:
    refused = _refused(request)
    if refused is not None:
        return refused
    try:
        batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    except _pr.DispatchError as err:
        return _err(err)
    return JSONResponse({"batch": _pr.view_batch(batch)})


@router.post("/api/dispatch/{batch_id}/{piece_id}/undo")
async def dispatch_undo(batch_id: str, piece_id: str, request: Request):
    refused = _refused(request)
    if refused is not None:
        return refused
    took = {}

    def claim_undo(p, b):
        _mine(b, request)
        state = p.get("state")
        if state == "waiting":
            p["state"], p["goes_at"], p["reached"] = "undone", None, False
            return
        undo = _pr.undo_words(p)
        if state in ("sent", "queued") and undo["can"]:
            took["was"] = state
            p["state"] = "undoing"
            return
        raise _pr.DispatchError(undo["words"], cannot_undo=True)

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, claim_undo)
    except _pr.DispatchError as err:
        return _err(err)
    if not took:
        return _answer(out)
    why, typed = await _reverse_safely(out["piece"], request)
    if why is None:
        piece = await asyncio.to_thread(
            _pr.settle, batch_id, piece_id, "undone", reached=True
        )
    else:
        # It stays where it went; a queued prompt typed in meanwhile is sent.
        res = _typed_now(out["piece"].get("result") or {}, typed)
        back = took["was"]
        if typed and not res.get("queued"):
            back = "sent"
        await asyncio.to_thread(
            _pr.settle, batch_id, piece_id, back, undo_error=why, result=res
        )
        return JSONResponse({"error": why, "cannot_undo": True}, status_code=409)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    return _answer({"batch": batch, "piece": piece})


async def _move(batch_id, piece_id, request, to_raw, start_anyway, held_only):
    """Give a piece a new place (or its own again): the old place loses it
    first, then it waits the grace and goes."""
    rows = await asyncio.to_thread(_session_rows, request)
    settings = await asyncio.to_thread(_pr.dispatch_settings)
    grace = float(settings["grace_s"])
    try:
        current = await asyncio.to_thread(_pr.get_batch, batch_id)
        _mine(current, request)
        piece = next((p for p in current["pieces"] if p["id"] == piece_id), None)
        if piece is None:
            raise _pr.DispatchError("No such piece: %s" % piece_id, status=404)
    except _pr.DispatchError as err:
        return _err(err)
    if to_raw is None:
        place = piece.get("to")
        if not place:
            return _bad("This piece has no place yet: give to.")
    else:
        place, why = _place(to_raw, piece, rows)
        if place is None:
            return _bad(why)
    took = {}

    def claim_move(p, b):
        state = p.get("state")
        if held_only and state != "held":
            raise _pr.DispatchError("Only a held piece is picked; move this one.")
        if state in ("sending", "undoing"):
            raise _pr.DispatchError("It is on its way; try again in a moment.")
        if state in ("sent", "queued"):
            took["was"] = state
            p["state"] = "undoing"
            return
        p["state"] = "undoing"

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, claim_move)
    except _pr.DispatchError as err:
        return _err(err)
    kept_by = None
    if took:
        old = out["piece"]
        typed: List[str] = []
        if _pr.undo_words(dict(old, state=took["was"]))["can"]:
            why, typed = await _reverse_safely(old, request)
        else:
            why = "typed"
        if why is not None:
            # The old place keeps it (a typed-in prompt always does): said.
            where = _pr.place_words(old.get("to"))
            if why == "typed" or typed:
                words = "%s keeps it: it was already typed in." % where
            else:
                words = "%s keeps it: %s" % (where, why)
            kept_by = {"place": old.get("to"), "words": words}
    same = _pr._same_place(place, piece.get("to"))
    how = piece.get("how") if same and to_raw is None else "moved"
    why_words = piece.get("why") if same and to_raw is None else "You moved it."
    if held_only:
        how, why_words = "picked", "You picked it."
    goes = time.time() + grace

    def place_it(p, _b):
        p.update(
            to=place,
            state="waiting",
            goes_at=goes,
            how=how,
            why=why_words,
            confidence="high",
            choices=[],
        )
        for k in ("result", "error", "undo_error", "memory_confirm", "reached"):
            p.pop(k, None)
        if kept_by:
            p["kept_by"] = kept_by
        if start_anyway:
            p["start_anyway"] = True

    try:
        out = await asyncio.to_thread(_pr.change_piece, batch_id, piece_id, place_it)
    except _pr.DispatchError as err:  # the history was cleared meanwhile
        return _err(err)
    if grace <= 0:
        await _go(batch_id, piece_id, request)
    else:
        _arm(batch_id, request)
    batch = await asyncio.to_thread(_pr.get_batch, batch_id)
    piece = next(p for p in batch["pieces"] if p["id"] == piece_id)
    return _answer({"batch": batch, "piece": piece})


@router.post("/api/dispatch/{batch_id}/{piece_id}/move")
async def dispatch_move(
    batch_id: str, piece_id: str, request: Request, payload: Optional[dict] = None
):
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    return await _move(
        batch_id,
        piece_id,
        request,
        payload.get("to"),
        payload.get("start_anyway") is True,
        held_only=False,
    )


@router.post("/api/dispatch/{batch_id}/{piece_id}/pick")
async def dispatch_pick(
    batch_id: str, piece_id: str, request: Request, payload: Optional[dict] = None
):
    refused = _refused(request)
    if refused is not None:
        return refused
    payload = payload if isinstance(payload, dict) else {}
    to = payload.get("to")
    if to is None:
        choice = payload.get("choice")
        try:
            batch = await asyncio.to_thread(_pr.get_batch, batch_id)
        except _pr.DispatchError as err:
            return _err(err)
        piece = next((p for p in batch["pieces"] if p["id"] == piece_id), None)
        if piece is None:
            return _err(_pr.DispatchError("No such piece: %s" % piece_id, status=404))
        if piece.get("state") != "held":
            return _err(
                _pr.DispatchError("Only a held piece is picked; move this one.")
            )
        choices = piece.get("choices") or []
        if isinstance(choice, bool) or not isinstance(choice, int):
            return _bad("give choice (0 or 1) or to")
        if not 0 <= choice < len(choices):
            return _bad("this piece has %d choices" % len(choices))
        to = choices[choice]
    return await _move(batch_id, piece_id, request, to, False, held_only=True)
