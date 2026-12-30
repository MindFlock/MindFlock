"""Projects: the list, one project's page, the line on a card, and the
person's actions (``core.projects``; docs/web-api.md "Projects"; the
contract the page builds against is PROJECTS-API.md).

* ``GET /api/projects`` → the list, slipping first, with offers.
* ``GET /api/project/{id}`` → one project's page (404 ``no_project``).
* ``GET /api/projects/line?for=<lineage_id>[,…]`` → ``{"lines"}``.
* ``POST /api/projects/make`` ``{offer_id}`` | ``{name, sessions,
  from_prompt?}`` → the project, 201.
* ``POST /api/projects/not-one`` ``{offer_id}`` → the list.
* ``POST /api/project/{id}/move`` ``{lineage_id, to}`` → the project.
* ``POST /api/project/{id}/statements`` ``{agree: true}`` | ``{edit,
  remove}`` → the project (400 ``no_proof_kind``).
* ``POST /api/project/{id}/rename`` ``{name}`` → the project.
* ``POST /api/project/{id}/people`` ``{set}`` → the project.
* ``GET /api/project/{id}/tell?person=`` → ``{person, told_at, told_words,
  items: [{text, proof?, new, on, statement?}], draft}`` (404
  ``no_person``).
* ``POST /api/project/{id}/told`` ``{person, undo?}`` → ``{told_at,
  undo}`` (409 ``moved_on`` when an undo comes after another told).
* ``POST /api/project/{id}/delete`` → the list.
* ``POST /api/project/{id}/limit`` ``{to: "ask"|"merge"|"all", check?,
  rollback?, track?}`` → the project: how far it goes by itself (a person
  only; 400 ``locked`` / ``no_production_check`` with ``missing`` while
  "All the way" lacks anything it needs).
* ``POST /api/project/{id}/go`` ``{key}`` → the project: go ahead, once, at
  a route stop the limit held (409 ``not_held``).
* ``POST /api/project/{id}/undo`` ``{key}`` → the project: take back a merge
  started without asking, while it has not landed (409 ``cant_undo``).

Who may call (as ``routes/home.py``): a guest link is 403 ``guest``
everywhere; an answer-only phone reads but every POST is 403
``answer_only``; an agent's MindFlock tools read, and may propose
statements (``{edit, remove, session}``, ``session`` its own title) for a
project that holds its own session; anything else from an agent is 403
``person_only``, agreeing included.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import home_agent as _home_agent
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import projects as _projects

router = APIRouter()


def _guest_refused(scope) -> Optional[JSONResponse]:
    if _guests.scope_guest(scope) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _send_refused(request: Request) -> Optional[JSONResponse]:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    if _phone_gate.is_answer_only(request.scope):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    return None


def _from_agent(request: Request) -> bool:
    return _home_agent.from_agent(request)


def _person_only(request: Request) -> Optional[JSONResponse]:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    if _from_agent(request):
        return JSONResponse(
            {"error": "Only a person can do this.", "code": "person_only"},
            status_code=403,
        )
    return None


def _err(err: _projects.ProjectError) -> JSONResponse:
    body = {"error": str(err)}
    if err.code:
        body["code"] = err.code
    body.update(err.extra)
    return JSONResponse(body, status_code=err.status)


async def _body(request: Request) -> dict:
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — an empty or broken body is {}
        return {}
    return payload if isinstance(payload, dict) else {}


async def _view(pid: str, status: int = 200) -> JSONResponse:
    try:
        view = await asyncio.to_thread(_projects.project_view, pid)
    except _projects.ProjectError as err:
        return _err(err)
    return JSONResponse(view, status_code=status)


async def _list() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_projects.board_list))


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
@router.get("/api/projects")
async def projects_list(request: Request) -> JSONResponse:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    return await _list()


@router.get("/api/projects/line")
async def projects_line(request: Request) -> JSONResponse:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    want = str(request.query_params.get("for") or "")
    ids = [x.strip() for x in want.split(",") if x.strip()]
    lines = await asyncio.to_thread(_projects.lines_for, ids)
    return JSONResponse({"lines": lines})


@router.get("/api/project/{pid}")
async def project_get(pid: str, request: Request) -> JSONResponse:
    refused = _guest_refused(request)
    if refused is not None:
        return refused
    return await _view(pid)


# --------------------------------------------------------------------------- #
# Acting
# --------------------------------------------------------------------------- #
@router.post("/api/projects/make")
async def projects_make(request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        pid = await asyncio.to_thread(
            lambda: _projects.make(
                offer_id=str(payload.get("offer_id") or ""),
                name=str(payload.get("name") or ""),
                sessions=payload.get("sessions"),
                from_prompt=str(payload.get("from_prompt") or ""),
            )
        )
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid, 201)


@router.post("/api/projects/not-one")
async def projects_not_one(request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        await asyncio.to_thread(_projects.not_one, str(payload.get("offer_id") or ""))
    except _projects.ProjectError as err:
        return _err(err)
    return await _list()


@router.post("/api/project/{pid}/move")
async def project_move(pid: str, request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        await asyncio.to_thread(
            _projects.move,
            pid,
            str(payload.get("lineage_id") or ""),
            payload.get("to") or None,
        )
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid)


@router.post("/api/project/{pid}/statements")
async def project_statements(pid: str, request: Request) -> JSONResponse:
    refused = _send_refused(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    agent = _from_agent(request)
    try:
        await asyncio.to_thread(
            lambda: _projects.edit_statements(
                pid,
                payload,
                person=not agent,
                agent_session=str(payload.get("session") or "") if agent else "",
            )
        )
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid)


@router.post("/api/project/{pid}/rename")
async def project_rename(pid: str, request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        await asyncio.to_thread(_projects.rename, pid, str(payload.get("name") or ""))
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid)


@router.post("/api/project/{pid}/people")
async def project_people(pid: str, request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        await asyncio.to_thread(_projects.set_people, pid, payload.get("set"))
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid)


@router.get("/api/project/{pid}/tell")
async def project_tell(pid: str, request: Request) -> JSONResponse:
    """What changed since a person was told, and a draft to copy. A
    person's own sheet: an agent is refused (``person_only``)."""
    refused = _guest_refused(request)
    if refused is None and _from_agent(request):
        refused = _person_only(request)
    if refused is not None:
        return refused
    person = str(request.query_params.get("person") or "")
    try:
        body = await asyncio.to_thread(_projects.tell, pid, person)
    except _projects.ProjectError as err:
        return _err(err)
    return JSONResponse(body)


@router.post("/api/project/{pid}/told")
async def project_told(pid: str, request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        body = await asyncio.to_thread(
            _projects.told, pid, payload.get("person"), payload.get("undo")
        )
    except _projects.ProjectError as err:
        return _err(err)
    return JSONResponse(body)


@router.post("/api/project/{pid}/delete")
async def project_delete(pid: str, request: Request) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    try:
        await asyncio.to_thread(_projects.delete, pid)
    except _projects.ProjectError as err:
        return _err(err)
    return await _list()


# Recomputed on every event, never polled (off under pytest: a test that
# wants it calls ``watch()``).
try:
    from backend.web.core import restart as _restart

    if not _restart._under_pytest():
        _projects.watch()
except Exception:  # noqa: BLE001
    pass


async def _act(request: Request, pid: str, fn, *args) -> JSONResponse:
    refused = _person_only(request)
    if refused is not None:
        return refused
    payload = await _body(request)
    try:
        await asyncio.to_thread(fn, pid, *[a(payload) for a in args])
    except _projects.ProjectError as err:
        return _err(err)
    return await _view(pid)


def _whole(payload: dict) -> dict:
    return payload


def _key(payload: dict) -> str:
    return str(payload.get("key") or "")


@router.post("/api/project/{pid}/limit")
async def project_limit(pid: str, request: Request) -> JSONResponse:
    return await _act(request, pid, _projects.set_limit, _whole)


@router.post("/api/project/{pid}/go")
async def project_go(pid: str, request: Request) -> JSONResponse:
    return await _act(request, pid, _projects.go_ahead, _key)


@router.post("/api/project/{pid}/undo")
async def project_undo(pid: str, request: Request) -> JSONResponse:
    return await _act(request, pid, _projects.undo_route, _key)
