"""Follow-ups — the built-in extension (id ``followup``) that finds out
whether something you made worked.

The owner kicks off long tests, training runs, deploys and config changes in
many sessions at once, and the results show hours or days later — exactly the
ones nobody comes back to. A follow-up records what was made, the question,
the baseline, how to measure and when; at that time the server checks (an
agent investigates, a command runs, or you are reminded), records a verdict,
and puts what needs your call on the To-do list and the phone.

This package is the backend half (the contract is docs/followups.md):
``when.py`` parses the when text, ``store.py`` is the one file and the state
machine, ``runner.py`` the scheduler and the check runners, and this module
the manifest and the ``/api/followups`` routes. The frontend is the static
extension under ``backend/web/static/extensions/followup/``; the MCP tools
(``add_followup`` … ``report_check``) speak these same routes.

Errors are ``{"error": "…"}`` with 400 (bad input), 404 (no such follow-up),
409 (wrong state) or 500 (the file could not be read or written).
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..base import (
    Addon,
    AppContext,
    ExtensionButton,
    ExtensionCommand,
    ExtensionSpec,
    ExtensionSurface,
)
from . import runner, store, when as _when


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request):
    try:
        return await request.json()
    except Exception:  # noqa: BLE001 — empty or not JSON
        return None


async def _run(fn, *args):
    """``fn(*args)`` off the loop → ``(result, error response)``: a bad
    input is a 400, a wrong state a 409, a broken file a 500."""
    try:
        return await asyncio.to_thread(fn, *args), None
    except ValueError as err:
        return None, _error(400, str(err))
    except store.StateError as err:
        return None, _error(409, str(err))
    except store.StoreError as err:
        return None, _error(500, str(err))
    except OSError as err:
        return None, _error(500, "couldn't save the follow-ups: %s" % err)


def _one(row) -> JSONResponse:
    if row is None:
        return _error(404, "no such follow-up")
    return JSONResponse({"followup": row})


def _where_problem(fields: dict, creating: bool) -> str:
    """Catch a check that could never start now, while the person (or agent)
    who made it is still here, not hours later as a stalled check. Expands
    ``~`` in the paths. ``""`` when it's fine."""
    for key in ("repo_path", "cwd"):
        val = fields.get(key)
        if val:
            val = os.path.expanduser(str(val))
            fields[key] = val
            if not os.path.isdir(val):
                return "the folder %s doesn't exist (%s)" % (val, key)
    if not creating:
        return ""
    mode = fields.get("mode", "agent")
    if mode == "agent" and not fields.get("repo_path"):
        if fields.get("session"):
            return (
                "there's no session named %r here: name one that exists, or "
                "give a repo_path for the check to run in" % fields["session"]
            )
        return (
            "an agent check needs a session or a repo_path to run in "
            "(or use mode you / command)"
        )
    return ""


async def _fill_from_session(fields: dict) -> None:
    """``session`` names a local session: fill ``repo_path`` / ``branch`` /
    ``pr_url`` from it where they were not given."""
    title = fields.get("session") or ""
    if not title:
        return
    ctx = await asyncio.to_thread(runner.session_context, title)
    for key, val in ctx.items():
        if val and not fields.get(key):
            fields[key] = val


class FollowupAddon(Addon):
    id = "followup"
    label = "Follow-ups"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()

    # --- manifest --------------------------------------------------------- #
    def extension(self) -> ExtensionSpec:
        return ExtensionSpec(
            module="/extensions/followup/index.js",
            bar_label="Follow-ups",
            buttons=[
                ExtensionButton(
                    command="followup.open",
                    label="Open",
                    title="Open the follow-ups",
                ),
                ExtensionButton(
                    command="followup.add", label="Add", title="Add a follow-up"
                ),
            ],
            commands=[
                ExtensionCommand(
                    id="followup.open", title="Follow-ups: Open", surface="list"
                ),
                ExtensionCommand(
                    id="followup.add", title="Follow-ups: Add one", surface="add"
                ),
                # Code-backed: the module opens Add prefilled from the focused
                # session.
                ExtensionCommand(
                    id="followup.for-session",
                    title="Follow-ups: Follow up on this session",
                ),
            ],
            surfaces=[
                ExtensionSurface(id="list", kind="pane", title="Follow-ups"),
                ExtensionSurface(id="add", kind="dialog", title="Add a follow-up"),
            ],
            stylesheet=True,
            api_version=1,
            badge="/api/followups/badge",
        )

    # --- lifecycle -------------------------------------------------------- #
    async def on_startup(self, ctx: AppContext) -> None:
        # The scheduler. Off under pytest: tests drive runner.tick with a
        # fixed clock and fakes, and the engine there is the developer's own.
        from backend.web.core import restart as _restart

        if _restart._under_pytest():
            return
        ctx.register_task(runner.run_loop())

    # --- routes ----------------------------------------------------------- #
    @property
    def router(self) -> APIRouter:
        return self._router

    def _build_router(self) -> APIRouter:
        router = APIRouter(prefix="/api/followups")

        @router.get("")
        async def list_followups(closed: str = "0", limit: str = "500") -> JSONResponse:
            try:
                n = int(limit)
            except ValueError:
                return _error(400, "limit must be a number")
            if n < 1:
                return _error(400, "limit must be at least 1")
            show_closed = closed.strip().lower() in ("1", "true", "yes")
            return JSONResponse(await asyncio.to_thread(store.snapshot, show_closed, n))

        # /when and /badge before /{fid}: a path parameter would swallow them.
        @router.get("/when")
        async def preview_when(text: str = "", every: str = "") -> JSONResponse:
            now = time.time()
            try:
                times = _when.parse_when(text, now) if text.strip() else []
                every_min = _when.parse_every(every) if every.strip() else None
            except ValueError as err:
                return JSONResponse({"ok": False, "error": str(err)})
            if not times and every_min is None:
                return JSONResponse(
                    {"ok": False, "error": "say when (for example: tomorrow 9am)"}
                )
            return JSONResponse(
                {
                    "ok": True,
                    "times": times,
                    "labels": [_when.label(t, now) for t in times],
                    "every_min": every_min,
                }
            )

        @router.get("/badge")
        async def badge() -> JSONResponse:
            return JSONResponse(await asyncio.to_thread(store.badge))

        @router.get("/{fid}")
        async def get_one(fid: str) -> JSONResponse:
            return _one(await asyncio.to_thread(store.get, fid))

        @router.post("")
        async def create(request: Request) -> JSONResponse:
            try:
                clean = store.clean_new(await _body(request), time.time())
            except ValueError as err:
                return _error(400, str(err))
            fields = clean["fields"]
            await _fill_from_session(fields)
            problem = _where_problem(fields, creating=True)
            if problem:
                return _error(400, problem)
            row, err = await _run(store.create, clean)
            if err is not None:
                return err
            return JSONResponse({"followup": row}, status_code=201)

        @router.patch("/{fid}")
        async def patch(fid: str, request: Request) -> JSONResponse:
            try:
                clean = store.clean_patch(await _body(request), time.time())
            except ValueError as err:
                return _error(400, str(err))
            if clean["fields"].get("session"):
                await _fill_from_session(clean["fields"])
            problem = _where_problem(clean["fields"], creating=False)
            if problem:
                return _error(400, problem)
            row, err = await _run(store.patch, fid, clean)
            return err or _one(row)

        @router.delete("/{fid}")
        async def delete(fid: str) -> JSONResponse:
            ok, err = await _run(store.delete, fid)
            if err is not None:
                return err
            if not ok:
                return _error(404, "no such follow-up")
            return JSONResponse({"ok": True})

        @router.post("/{fid}/check-now")
        async def check_now(fid: str) -> JSONResponse:
            row, err = await _run(store.check_now, fid)
            if err is not None:
                return err
            if row is not None:
                runner.kick()
            return _one(row)

        @router.post("/{fid}/snooze")
        async def snooze(fid: str, request: Request) -> JSONResponse:
            body = await _body(request)
            text = body.get("when") if isinstance(body, dict) else None
            if not isinstance(text, str) or not text.strip():
                return _error(400, "say when to check again")
            try:
                times = _when.parse_when(text, time.time())
            except ValueError as err:
                return _error(400, str(err))
            row, err = await _run(store.snooze, fid, times)
            return err or _one(row)

        @router.post("/{fid}/close")
        async def close(fid: str, request: Request) -> JSONResponse:
            body = await _body(request)
            if not isinstance(body, dict):
                return _error(400, "send {outcome, note}")
            outcome = str(body.get("outcome") or "").strip().lower()
            if outcome not in store.OUTCOMES:
                return _error(
                    400, "outcome must be one of %s" % ", ".join(store.OUTCOMES)
                )
            note = body.get("note") or ""
            if not isinstance(note, str):
                return _error(400, "note must be a string")
            if len(note) > store.MAX_NOTE:
                return _error(400, "note is too long (max %d)" % store.MAX_NOTE)
            row, err = await _run(store.close, fid, outcome, note.strip())
            return err or _one(row)

        @router.post("/{fid}/reopen")
        async def reopen(fid: str, request: Request) -> JSONResponse:
            body = await _body(request)
            text = body.get("when") if isinstance(body, dict) else None
            if text is None or (isinstance(text, str) and not text.strip()):
                text = store.DEFAULT_WHEN
            if not isinstance(text, str):
                return _error(400, "when must be text like 'tomorrow 9am'")
            try:
                times = _when.parse_when(text, time.time())
            except ValueError as err:
                return _error(400, str(err))
            row, err = await _run(store.reopen, fid, times)
            return err or _one(row)

        @router.post("/{fid}/checks")
        async def report_check(fid: str, request: Request) -> JSONResponse:
            try:
                check = store.clean_check(await _body(request))
            except ValueError as err:
                return _error(400, str(err))
            row, err = await _run(store.record_check, fid, check)
            return err or _one(row)

        return router
