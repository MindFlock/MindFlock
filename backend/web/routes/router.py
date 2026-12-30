"""Sending to a session: the engine behind the top box's and the work box's
sends (``core.prompt_router``; docs/web-api.md "Sending to a session"). The
paths keep their 0.x ``/api/router`` names (the CLI, the phone and saved
links call them); the window they once served is gone (T-056).

* ``GET /api/router`` → ``{"items": [line, …], "ask_first"}``: the history
  (oldest first, the last 200) and the "Always ask before sending" switch.
* ``POST /api/router/route`` ``{text}`` → the pick, nothing sent:
  ``{"target", "new", "confidence", "reason", "choices", "how", "text",
  "repo"?}``. ``repo`` (a low-confidence or new pick only) is where a new
  session would start: ``core.repo_guess``'s guess.
* ``POST /api/router/send`` ``{text, target? | new: true, repo_path?, how?,
  reason?, confidence?, corrects?, start_anyway?}`` → ``{"item", "result"}``.
  A target gets the text through ``POST /api/instances/{title}/send``
  (``dialog_safe``: a session showing a dialog or the usage-limit menu gets
  it queued, never typed over); ``new`` starts a session through ``POST
  /api/instances`` (the same launch gate: 409 ``memory_confirm`` until
  resent with ``start_anyway``). ``corrects: <id>`` marks that line wrong.
  A send that fails is recorded with its error and answered with the
  instance route's own status.
* ``POST /api/router/move`` ``{from, text, to: {"kind": "session", "title"}
  | {"kind": "new", "repo_path"?} | {"kind": "idea"}, sent_at?, anyway?}``
  → ``{"plan", "words", "to", "result"}``: what was sent to ``from`` goes
  to ``to`` instead ("Move it…" on a tile, wave 1.28; "Keep it as an idea"
  saves it in Your list, ``to`` empty). Still in
  ``from``'s queue: taken out, it never reached it (``plan: "unqueued"``).
  Typed in and its agent still on it: ``from`` is told to disregard it
  (``"tell"``). Its agent already finished with it: 409 ``{"acted": true,
  "error"}`` saying so, and with ``anyway: true`` it is sent to ``to`` as
  well, nothing undone (``"acted"``). Files are never undone by MindFlock.
* ``POST /api/router/elsewhere`` ``{text, here}`` → ``{"hint": {"title",
  "line", "how"} | null}``: the quiet line under a session's message box
  when the words clearly belong to another session
  (``core.prompt_router.elsewhere``; words only, nothing sent).
* ``POST /api/router/fits`` ``{text, here?, repo?, want: "place" | "new" |
  "tile"}`` → ``{"fits": [{"title", "name", "computer", "state", "sure",
  "why", "score"}], "here_fits", "new"}``: the sessions the words fit, at
  most 3, best first, each with a fact from its record
  (``core.session_topics.fits``; no model, no network, nothing written).
* ``POST /api/router/learn`` ``{text, away?, to?}``: a correction the person
  made where no other route sees it (a hint closed, "start new anyway"):
  the words count less for ``away`` and more for ``to`` next time.
* ``POST /api/router/settings`` ``{ask_first}`` → the state.
* ``DELETE /api/router`` → the state, history and corrections emptied.

403 for a guest link. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
import json
from typing import Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import guests as _guests
from backend.web.core import prompt_router as _router
from backend.web.core import repo_guess as _repo_guess
from backend.web.core import session_create as _session_create
from backend.web.core import session_topics as _topics
from backend.web.routes import _server

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _bad(msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=400)


def _session_rows(request) -> list:
    """``GET /api/instances``'s rows as it serves them. Blocking;
    module-level so tests replace it."""
    resp = _server().list_instances(request)
    try:
        rows = json.loads(resp.body)
    except Exception:  # noqa: BLE001 — the listing always answers a JSON list
        rows = []
    return rows if isinstance(rows, list) else []


def _route(text: str, rows: list) -> dict:
    """:func:`core.prompt_router.route` by names and shared words. The top
    box, New and the work box ask at every pause in typing, so no agent is
    started to decide. Module-level so tests replace it."""
    return _router.route(text, rows, _router.words_only)


def _guess(text: str) -> Optional[dict]:
    """Where a new session for ``text`` would run (``repo_guess.guess_now``),
    or None. Module-level so tests replace it."""
    try:
        g = _repo_guess.guess_now(text)
    except Exception:  # noqa: BLE001 — the dialog still starts in General
        return None
    if not isinstance(g, dict):
        return None
    out = {k: g.get(k) for k in ("kind", "path", "name", "why")}
    # Whether the guess is sure (the project is named in the text): only a
    # sure guess beats the project you are in (core.work_place).
    out["confident"] = g.get("confident") is True
    return out


def _text(payload) -> str:
    return str((payload or {}).get("text") or "").strip()[: _router.TEXT_MAX]


@router.get("/api/router")
async def router_state(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_router.state))


@router.post("/api/router/route")
async def router_route(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    text = _text(payload)
    if not text:
        return _bad("empty message")
    rows = await asyncio.to_thread(_session_rows, request)
    out = await asyncio.to_thread(_route, text, rows)
    if out.get("new") or out.get("confidence") != "high":
        guess = await asyncio.to_thread(_guess, out.get("text") or text)
        if guess is not None:
            out["repo"] = guess
    return JSONResponse(out)


async def _send_to(title: str, text: str, request: Request):
    """``POST /api/instances/{title}/send`` in process → ``(status, body)``.
    A session on another computer (``<device>::<title>``, picked when the
    person answered "which one?") gets it over the link, the way the
    browser's own request for that title would go."""
    if "::" in title:
        return await _send_elsewhere(title, text, request)
    resp = await _server().instance_send(
        title, {"text": text, "dialog_safe": True}, request
    )
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    return resp.status_code, body if isinstance(body, dict) else {}


async def _send_elsewhere(title: str, text: str, request: Request):
    """``POST /api/instances/<title>/send`` on the computer ``title`` names
    (``<device>::<title>``) → ``(status, body)``; 502 when it is not
    connected."""
    from urllib.parse import quote

    from backend.web.core import remote as _remote

    device, _, bare = title.partition("::")
    dev = _remote._device_by_name(device)
    if dev is None or not _remote.is_connected(dev):
        return 502, {"error": "%s is not connected" % device}
    status, body = await _remote.post_json(
        dev,
        "/api/instances/%s/send" % quote(bare, safe=""),
        {"text": text, "dialog_safe": True},
        timeout=30.0,
        auth=await _remote.may_lend_credential(request.scope),
    )
    if not status:
        return 502, {"error": "%s did not answer" % device}
    return status, body if isinstance(body, dict) else {}


def _queue_to(title: str, text: str) -> Tuple[int, dict]:
    """Put ``text`` on ``title``'s prompt queue, behind its turn or its
    question: the drain types it once the agent is free (adding always
    turns the drain back on) → ``(status, {"queued": True, "id"})``."""
    from backend.web.core import prompt_queue as _pq

    try:
        entry = _pq.enqueue(title, text, person=True)
    except ValueError as err:
        return 409, {"error": str(err)}
    try:
        _server()._emit_queue_changed(title)
    except Exception:  # noqa: BLE001 — the queue holds it either way
        pass
    return 200, {"queued": True, "id": str(entry.get("id") or "")}


async def _answer_choice(title: str, choice: str, request: Request):
    """Pick ``choice`` on the question-tool menu ``title`` is showing, the
    way the answer buttons do (``GET /dialog`` then ``POST /answer`` with
    that option's keys, pinned to the menu's id) → ``(status, body)``.
    Nothing is pressed unless the menu up now is a one-question pick with
    exactly that option: a permission, a plan or a changed menu is 409."""
    srv = _server()
    resp = await srv.instance_dialog(title)
    try:
        dialog = json.loads(resp.body) if resp.body else {}
    except Exception:  # noqa: BLE001
        dialog = {}
    if resp.status_code != 200 or not isinstance(dialog, dict):
        return 409, {"error": "%s is not asking any more" % title}
    if dialog.get("kind") != "select" or dialog.get("multi") or not dialog.get("id"):
        return 409, {"error": "%s is not asking you to pick from a list" % title}
    want = " ".join(str(choice or "").split()).lower()
    opts = [
        o
        for o in dialog.get("options") or []
        if isinstance(o, dict)
        and " ".join(str(o.get("label") or "").split()).lower() == want
    ]
    if len(opts) != 1:
        return 409, {"error": "%s has no option “%s” now" % (title, choice)}
    keys = [str(k) for k in opts[0].get("keys") or [opts[0].get("key")] if k]
    resp = await srv.instance_answer(
        title, request, {"keys": keys, "dialog_id": dialog["id"], "by": "user"}
    )
    try:
        body = json.loads(resp.body) if resp.body else {}
    except Exception:  # noqa: BLE001
        body = {}
    return resp.status_code, body if isinstance(body, dict) else {}


async def _answer_no(title: str, note: str, request: Request):
    """Answer No on the permission ``title`` is showing, then leave ``note``
    (the person's why) on its prompt queue, as the card's "No…" does
    (``core.decisions``: press its No, then the note) → ``(status, body)``.
    Nothing is pressed unless the prompt up now has exactly one No: a menu,
    a plan or a prompt that went away is 409."""
    srv = _server()
    resp = await srv.instance_dialog(title)
    try:
        dialog = json.loads(resp.body) if resp.body else {}
    except Exception:  # noqa: BLE001
        dialog = {}
    if resp.status_code != 200 or not isinstance(dialog, dict) or not dialog.get("id"):
        return 409, {"error": "%s is not asking any more" % title}
    nos = [
        o
        for o in dialog.get("options") or []
        if isinstance(o, dict) and o.get("kind") == "no"
    ]
    if dialog.get("kind") == "select" or len(nos) != 1:
        return 409, {"error": "%s has no plain No to press now" % title}
    keys = [str(k) for k in nos[0].get("keys") or [nos[0].get("key")] if k]
    resp = await srv.instance_answer(
        title, request, {"keys": keys, "dialog_id": dialog["id"], "by": "user"}
    )
    try:
        body = json.loads(resp.body) if resp.body else {}
    except Exception:  # noqa: BLE001
        body = {}
    body = body if isinstance(body, dict) else {}
    if resp.status_code >= 300 or not note.strip():
        return resp.status_code, body
    status, queued = await asyncio.to_thread(_queue_to, title, note)
    if status >= 300:
        return status, queued
    return 200, dict(body, queued=True, id=queued.get("id") or "")


async def _start_new(
    text: str,
    repo_path: str,
    start_anyway: bool,
    request: Request,
    *,
    name: str = "",
    plan: str = "",
):
    """``POST /api/instances`` in process → ``(status, body)``: a session
    named from the task (or ``name``, when the person chose one), in ``repo_path`` (else the guess the New dialog
    pre-selects), the text as its first prompt, on route ``plan`` when one
    is given."""
    # A shared file on another of your computers, named by its code: fetched
    # before the session starts (it expands the codes as it starts).
    await _server()._hub_prefetch(request, None, text)
    base = name or _session_create.title_from_prompt(text) or "untitled"
    title = await asyncio.to_thread(_session_create.free_title, base)
    payload = {"title": title, "prompt": text, "from_main": True}
    if plan:
        # A route the session flies (Start right's, core.start_right).
        payload["plan"] = plan
    if repo_path:
        payload["repo_path"] = repo_path
    else:
        payload["guess_place"] = True
    if start_anyway:
        payload["start_anyway"] = True
    resp = await _session_create.create_requested(
        payload, person=_auth.request_person(request)
    )
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    body = body if isinstance(body, dict) else {}
    body.setdefault("title", title)
    return resp.status_code, body


@router.post("/api/router/send")
async def router_send(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = _text(payload)
    if not text:
        return _bad("empty message")
    target = str(payload.get("target") or "").strip()
    new = payload.get("new") is True
    if bool(target) == new:
        return _bad("give a target or new: true")
    if new:
        status, body = await _start_new(
            text,
            str(payload.get("repo_path") or "").strip(),
            payload.get("start_anyway") is True,
            request,
        )
        target = str(body.get("title") or "")
    else:
        status, body = await _send_to(target, text, request)
    ok = status < 300
    entry = {
        "text": text,
        "target": target,
        "new": new,
        "how": str(payload.get("how") or "picked")[:20],
        "reason": str(payload.get("reason") or "")[:200],
        "confidence": str(payload.get("confidence") or "")[:10],
        "corrects": str(payload.get("corrects") or "")[:40],
        "repo": str(payload.get("repo_path") or "")[:1000] if new else "",
    }
    if ok:
        entry["status"] = (
            "started" if new else ("queued" if body.get("queued") else "sent")
        )
    else:
        entry["status"] = "failed"
        entry["error"] = str(body.get("error") or "HTTP %d" % status)[:300]
    if not ok and body.get("memory_confirm"):
        # Nothing happened yet: the caller asks "Start anyway?" and resends.
        return JSONResponse({"result": body}, status_code=status)
    if ok and entry["corrects"]:
        was = next(
            (
                i
                for i in (await asyncio.to_thread(_router.state)).get("items") or []
                if i.get("id") == entry["corrects"]
            ),
            None,
        )
        if was and was.get("target") and was.get("target") != target:
            await asyncio.to_thread(
                _topics.learn, text, str(was["target"]), "" if new else target
            )
    item = await asyncio.to_thread(_router.record, entry)
    return JSONResponse(
        {"item": item, "result": body}, status_code=200 if ok else status
    )


async def _revive_send(title: str, text: str, request: Request):
    """``POST /api/instances/{title}/revive-send`` in process → ``(status,
    body)``: the path Steer uses to bring a session back however it is
    (reopened from Recently closed, woken, resumed, restarted), the text
    left on its prompt queue. ``body["title"]``: the session's name after
    (a reopen may rename it)."""
    payload = json.dumps({"text": text}).encode("utf-8")

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    scope = dict(request.scope, method="POST")
    resp = await _server().instance_revive_send(title, Request(scope, receive))
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001
        body = {}
    return resp.status_code, body if isinstance(body, dict) else {}


def _keep_idea(text: str) -> Tuple[int, dict]:
    """``text`` saved as an idea in Your list (Move it… › Keep it as an
    idea): ``(200, {"idea"})``, or the refusal as a status."""
    from backend.web.core import idea_backlog as _ib

    try:
        return 200, {"idea": _ib.add(text)}
    except Exception as err:  # noqa: BLE001 — said, and the move undone
        return 500, {"error": "Couldn't keep it as an idea: %s" % err}


def _queued_items(title: str) -> list:
    """``title``'s prompt queue (``[{id, text}]``); [] when it has none."""
    from backend.web.core import prompt_queue as _pq

    try:
        return list(_pq.list_queue(title))
    except Exception:  # noqa: BLE001
        return []


def _unqueue_item(title: str, item_id: str) -> None:
    from backend.web.core import prompt_queue as _pq

    _pq.remove_item(title, item_id)
    try:
        _server()._emit_queue_changed(title)
    except Exception:  # noqa: BLE001 — the list redraws on its next read
        pass


def _move_to(raw) -> Optional[dict]:
    """The ``to`` of a move: a session by title, a new session, or an idea."""
    if not isinstance(raw, dict):
        return None
    if raw.get("kind") == "idea":
        return {"kind": "idea"}
    if raw.get("kind") == "session" and str(raw.get("title") or "").strip():
        return {"kind": "session", "title": str(raw["title"]).strip()}
    if raw.get("kind") == "new":
        return {"kind": "new", "repo_path": str(raw.get("repo_path") or "").strip()}
    return None


@router.post("/api/router/move")
async def router_move(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = _text(payload)
    frm = str(payload.get("from") or "").strip()
    to = _move_to(payload.get("to"))
    if not text or not frm:
        return _bad("give from and text")
    if to is None:
        return _bad("give to: a session, a new session or an idea")
    if to["kind"] == "session" and to["title"] == frm:
        return _bad("it is already there")
    try:
        sent_at = float(payload.get("sent_at") or 0)
    except (TypeError, ValueError):
        sent_at = 0.0
    await asyncio.to_thread(
        _topics.learn, text, frm, to["title"] if to["kind"] == "session" else ""
    )
    rows = await asyncio.to_thread(_session_rows, request)
    by_title = {str(r.get("title") or ""): r for r in rows if isinstance(r, dict)}
    to_words = (
        to["title"]
        if to["kind"] == "session"
        else "Your list" if to["kind"] == "idea" else "a new session"
    )
    # 1. Not typed in yet: it leaves the queue and never reaches from.
    plan = ""
    want = " ".join(text.split())
    for item in await asyncio.to_thread(_queued_items, frm):
        if " ".join(str(item.get("text") or "").split()) == want and item.get("id"):
            await asyncio.to_thread(_unqueue_item, frm, str(item["id"]))
            plan = "unqueued"
            break
    if not plan:
        plan = _router.move_plan(by_title.get(frm), sent_at)
        if plan == "acted" and payload.get("anyway") is not True:
            return JSONResponse(
                {
                    "acted": True,
                    "plan": plan,
                    "error": _router.acted_words(frm, to_words),
                },
                status_code=409,
            )
    # 2. It goes to its new place.
    if to["kind"] == "idea":
        status, body = await asyncio.to_thread(_keep_idea, text)
        landed = ""
    elif to["kind"] == "new":
        status, body = await _start_new(
            text, to["repo_path"], payload.get("start_anyway") is True, request
        )
        landed = str(body.get("title") or "")
    else:
        target = to["title"]
        if target in by_title:  # a live session: its own /send
            status, body = await _send_to(target, text, request)
            if status == 404 and body.get("code") == "closed":
                status, body = await _revive_send(target, text, request)
        else:  # closed lately: reopened (404 "gone" when it can't be)
            status, body = await _revive_send(target, text, request)
        landed = str(body.get("title") or target)
    if status >= 300:
        out = {"error": str(body.get("error") or "HTTP %d" % status), "plan": plan}
        if body.get("memory_confirm"):
            out["memory_confirm"] = True
        if plan == "unqueued":
            # Put it back where it was: nothing is lost on a failed move.
            from backend.web.core import prompt_queue as _pq

            try:
                await asyncio.to_thread(_pq.enqueue, frm, text)
            except Exception:  # noqa: BLE001
                pass
        return JSONResponse(out, status_code=status)
    # 3. The first agent: told to disregard it while it is still on it.
    if plan == "tell":
        tstatus, tbody = await _send_to(frm, _router.disregard_words(text), request)
        if tstatus >= 300 or tbody.get("unconfirmed"):
            # Refused, or typed but never seen in its box (core.send_outcome):
            # never claimed as told.
            plan = "tell_failed"
    if to["kind"] != "idea":  # the Router's log is of sends
        entry = {
            "text": text,
            "target": landed,
            "new": to["kind"] == "new",
            "how": "moved",
            "reason": "Moved from %s." % frm,
            "status": (
                "started"
                if to["kind"] == "new"
                else ("queued" if body.get("queued") else "sent")
            ),
        }
        await asyncio.to_thread(_router.record, entry)
    words = _router.moved_words(
        frm, plan if plan != "tell_failed" else "", landed or to_words
    )
    if plan == "tell_failed":
        words += (
            " %s may not have seen the note to disregard it: check it, and "
            "tell it yourself if it is still on it." % frm
        )
    return JSONResponse(
        {"plan": plan, "words": words, "to": landed, "result": body}, status_code=200
    )


@router.post("/api/router/elsewhere")
async def router_elsewhere(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    text = _text(payload)
    here = str((payload or {}).get("here") or "").strip()
    if not text or not here:
        return JSONResponse({"hint": None})
    rows = await asyncio.to_thread(_session_rows, request)
    hint = await asyncio.to_thread(_router.elsewhere, text, here, rows)
    return JSONResponse({"hint": hint})


@router.post("/api/router/fits")
async def router_fits(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = _text(payload)
    want = str(payload.get("want") or "place")
    if want not in ("place", "new", "tile"):
        return _bad("want is place, new or tile")
    here = str(payload.get("here") or "").strip()
    if not text:
        return JSONResponse(
            {"fits": [], "here_fits": None if not here else False, "new": False}
        )
    from backend.web.routes import dispatch as _dispatch

    rows = await asyncio.to_thread(_dispatch._session_rows, request)
    rows = _router.candidates(rows)
    return JSONResponse(await asyncio.to_thread(_topics.fits, text, rows, here, want))


@router.post("/api/router/learn")
async def router_learn(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    payload = payload or {}
    text = _text(payload)
    away = str(payload.get("away") or "").strip()
    to = str(payload.get("to") or "").strip()
    if not text or not (away or to):
        return _bad("give text and away or to")
    await asyncio.to_thread(_topics.learn, text, away, to)
    return JSONResponse({"ok": True})


@router.post("/api/router/settings")
async def router_settings(payload: dict, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    if not isinstance((payload or {}).get("ask_first"), bool):
        return _bad("ask_first must be true or false")
    return JSONResponse(
        await asyncio.to_thread(_router.set_ask_first, payload["ask_first"])
    )


@router.delete("/api/router")
async def router_clear(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    await asyncio.to_thread(_topics.clear_signals)
    return JSONResponse(await asyncio.to_thread(_router.clear))
