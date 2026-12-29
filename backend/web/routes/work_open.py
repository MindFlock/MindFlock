"""Open work: everything not really done (``core.work_open``, wave 1.28;
docs/web-api.md "Open work").

* ``GET /api/work-open`` → ``{"items": [...], "counts": {building, you,
  deploy, checking, failed}, "ask_project": [{slug, project, times,
  suggest?}]}``. Done work
  (kept 7 days) only with ``?done=1``.
* ``POST /api/work-open/{id}/{action}`` ``{"note"?}`` → ``{"ok": true,
  "item": <the item as listed>}``. ``action``: ``check_now``, ``works``,
  ``wrong`` (needs a note; the note goes to the session, reopening it when it
  was closed), ``set_aside`` (ends it without a check), ``reopen`` (undoes
  ``set_aside``), ``keep_waiting`` (a late deploy, or a check that has not
  answered, gets more time), ``send_back`` (a failed check or deploy: what
  it saw goes to the session, with the note if any, reopening it when
  closed), ``open`` (``{"ok", "title", "device"}``: where to go).
  400 a bad action or a ``wrong`` with no note, 404 no such work, 409 an
  action that does not fit (``check_now`` before the merge, work on another
  computer).
* ``POST /api/work-open/set_aside`` / ``/reopen`` ``{"ids": [...]}`` →
  ``{"ok", "done": [ids], "refused": {id: why}, "undo"?}``: several at once
  (the folded "older, not merged" line); ``undo`` is the reopen call that
  takes it back.
* ``PUT /api/projects/production`` ``{"slug", "kind": "runs"|"nothing"|
  "later", "where", "ready": "minutes"|"github"|"url", "minutes",
  "version_url", "deploy_name"?}`` → ``{"ok": true, "slug", "production":
  {...}}``. ``slug`` may be a repository's path: it is made into the one
  project key (GitHub ``owner/name``, else the real path), which ``slug``
  answers.
* ``GET /api/projects/production?repo=<path>`` (or ``?slug=<key>``) →
  ``{"key", "project", "production", "suggest"}``: the key the server
  stores under, the stored answer and a suggestion from GitHub (or null).
  Stored in the project's Verify settings (environment ``live``). A setting:
  the device owner only (403 otherwise), except ``later``, which only puts
  the question off; 400 with the sentence for a bad body.

Every route is 403 for a guest link. Routes only translate HTTP into core
calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import auth as _auth
from backend.web.core import guests as _guests
from backend.web.core import work_open as _work_open

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — an empty body is fine
        body = {}
    return body if isinstance(body, dict) else {}


@router.get("/api/work-open")
async def work_open_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    done = str(request.query_params.get("done") or "") in ("1", "true", "yes")
    try:  # The person is looking: open pull requests are asked now.
        from backend.web.core import work_open_driver as _driver

        _driver.look_now()
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(
        await asyncio.to_thread(lambda: _work_open.listing(with_done=done))
    )


@router.get("/api/projects/production")
async def projects_production_read(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    q = request.query_params
    text = str(q.get("repo") or q.get("slug") or "").strip()
    if not text:
        return JSONResponse({"error": "say which project (repo or slug)"}, 400)
    return JSONResponse(await asyncio.to_thread(_work_open.project_view, text))


@router.put("/api/projects/production")
async def projects_production(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        answer = _work_open.check_production(await _body(request))
    except _work_open.BadProduction as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    # "Not now" writes no setting (it only puts the question off), so any
    # card answer may say it; the others change the project's settings.
    if answer["kind"] != "later" and not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        prod = await asyncio.to_thread(_work_open.set_production, answer)
    except Exception as err:  # noqa: BLE001 — the settings could not be saved
        return JSONResponse({"error": "couldn't save it: %s" % err}, status_code=500)
    _wake_driver()
    return JSONResponse({"ok": True, "slug": answer["slug"], "production": prod})


@router.post("/api/work-open/{action}")
async def work_open_many(action: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = await _body(request)
    ids = body.get("ids")
    if not isinstance(ids, list):
        return JSONResponse({"error": "ids is a list of work ids"}, status_code=400)
    try:
        got = await asyncio.to_thread(_work_open.act_many, ids, action)
    except _work_open.ActionError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status)
    out = {"ok": True, **got}
    if action == "set_aside" and got["done"]:
        out["undo"] = {
            "method": "POST",
            "path": "/api/work-open/reopen",
            "json": {"ids": got["done"]},
        }
    _wake_driver()
    return JSONResponse(out)


@router.post("/api/work-open/{item_id}/{action}")
async def work_open_action(item_id: str, action: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = await _body(request)
    note = body.get("note")
    note = note if isinstance(note, str) else ""
    try:
        item = await asyncio.to_thread(_work_open.act, item_id, action, note)
    except _work_open.ActionError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status)
    if action == "open":
        return JSONResponse(
            {
                "ok": True,
                "title": item.get("title") or "",
                "device": item.get("device") or "",
                "session_open": bool(item.get("session_open")),
            }
        )
    delivered = await _deliver(item_id, action)
    listed = await asyncio.to_thread(_one, item_id)
    # What it did, with the work's name: a card's answer prints it.
    said = _work_open.said_line(action, item, note)
    failed = _note_failed(action, item, delivered)
    if failed:
        # The note did not go: no tick, and the toast says why (judge 11,
        # finding 5: "Send it back ✓" over a note that could not be given).
        return JSONResponse(
            {
                "ok": False,
                "error": failed,
                "said": failed,
                "code": "not_delivered",
                "item": listed,
                "delivered": delivered,
            },
            status_code=409,
        )
    out = {"ok": True, "item": listed, "said": said}
    if delivered:
        if delivered.get("carried_to"):
            out["said"] = "%s is closed: a new session, %s, takes your note" % (
                _name(item),
                delivered["carried_to"],
            )
        elif delivered.get("reason") and not delivered.get("told"):
            out["said"] = "Your note for %s waits: %s. It is tried again soon" % (
                _name(item),
                str(delivered["reason"]).rstrip("."),
            )
        out["delivered"] = delivered
    return JSONResponse(out)


def _name(item: dict) -> str:
    title = str(item.get("title") or "")
    return title.split("::", 1)[-1] or str(item.get("branch") or "") or "the work"


def _note_failed(action: str, item: dict, delivered: dict) -> str:
    """Why a note-carrying action's note could not be given ("" = it went,
    waits for a retry, or the action carries no note)."""
    if action not in ("wrong", "send_back", "resend"):
        return ""
    stuck = str((delivered or {}).get("stuck") or "")
    if not stuck and (delivered or {}).get("error"):
        stuck = str(delivered["error"])
    if not stuck:
        return ""
    return "Couldn't give the note to %s: %s" % (_name(item), stuck.rstrip("."))


def _one(item_id: str) -> Optional[dict]:
    got = _work_open.listing(with_done=True)
    return next((i for i in got["items"] if i["id"] == item_id), None)


async def _deliver(item_id: str, action: str) -> dict:
    """The half of an action that reaches a session (``wrong``) or the check
    (``check_now``), done now rather than at the next pass. Never raises."""
    try:
        from backend.web.core import work_open_driver as _driver
    except Exception:  # noqa: BLE001 — the driver is not there yet
        return {}
    try:
        return await _driver.after_action(item_id, action) or {}
    except Exception as err:  # noqa: BLE001
        return {"error": str(err)}


def _wake_driver() -> None:
    try:
        from backend.web.core import work_open_driver as _driver

        _driver.wake()
    except Exception:  # noqa: BLE001
        pass
