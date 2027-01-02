"""To-do — the built-in extension (id ``todo``) for everything a PERSON has
to do by hand.

The owner runs many agent sessions at once; the small manual jobs they leave
behind (a thing an agent asks of them, a manual test, a note to self) land in
ONE list, each entry saying which session it came from. What blocks an agent
(a question, a Wait for me stop, a Verify step on you) is NOT copied in: the
To-do dialog's Blocking group shows the real thing (docs/vision/todo.md). This
package is the backend half: ``store.py`` is the one store
(``~/.mindflock-assistant/todos.json`` + ``todos-history.json``, shared with
the Assistant, which edits the list by hand), ``auto.py`` keeps follow-up
items in step and retires the old auto copies, ``review.py`` is Ready to check
(check cards), and this module is the manifest and the ``/api/todo`` routes. The frontend is the plain ES module tree under
``backend/web/static/extensions/todo/``; the MCP tools (``add_todo`` …) speak
these same routes.

Each to-do has a small chat (``ask.py``): ``POST /api/todo/items/<id>/ask``
sends the person's question to the session that added it, and that agent
answers with ``PATCH`` ``{"answer", "from"}`` (the MCP ``update_todo(answer=…)``),
which also emits ``todo.answered`` (the "An agent answered your to-do
question" push).

"Have an agent check" (``check.py``): ``POST /api/todo/items/<id>/check``
(and ``POST /api/todo/check`` for several) hands the to-do to an agent — the
session that added it when it is live, else a new session — which does or
verifies it and reports with the same ``update_todo(answer=…)``; that report
emits ``todo.checked`` (the "An agent checked a to-do" push) instead.

A to-do can WAIT on an event and check itself (``waits.py``): ``POST
/api/todo/items/<id>/wait`` ``{on: pr_merged | live | time, pr_url?, at?,
delay_min?, approval?: {what}}`` (or ``{cancel: true}``) arms it; the
watcher starts the agent check once it happened, or — when the to-do's one
action needs an approval — asks the person first: ``…/approve`` (``{now:
true}`` before it happened) starts the check for exactly that action,
``…/decline`` leaves the to-do the person's (``{close: true, note?}``:
"Not needed", it is checked off too and the note kept as their why). ``GET /api/todo`` adds a
computed ``suggest`` (``suggest.py``) to an open item whose words read like
it waits on a merge or a deploy.

A to-do's ``steps`` (``[{text, expect, done}]``: what the person does by
hand, in order) are checked off one at a time with ``PATCH`` ``{"step":
{"index", "text", "done"}}`` — ``text`` is the step as the client saw it, and
a step that no longer matches (the list was replaced meanwhile) is a 409.

Every change, whoever made it, emits ``addon.todo.changed`` (``data:
{"reason", "id", "open", "needs_you"}``); clients refetch on it. Errors are
``{"error": "…"}`` with 400 (bad input), 404 (no such item), 409 (a step
toggle that no longer matches; a wait or approval in the wrong state) or 500 (the file could not be read or
written).
"""

from __future__ import annotations

import asyncio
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
from . import ask as _ask
from . import auto, store
from . import check as _check
from . import review as _review
from . import suggest as _suggest
from . import waits


def _emit_answered(item: dict, answer) -> None:
    """``todo.answered``: an agent answered the person's question about a
    to-do (the ``todo_answered`` push names who and quotes the start). When
    the answer was an agent check's report (its thread message is
    ``kind: "check"``) it is ``todo.checked`` instead (the ``todo_checked``
    push), with ``state``: ``done`` or ``needs_you``."""
    try:
        from backend.web.core import events as _events

        text, sender = answer
        who = sender or "The agent"
        preview = " ".join(text.split())
        if len(preview) > 160:
            preview = preview[:159].rstrip() + "…"
        thread = item.get("thread") or []
        last = thread[-1] if thread and isinstance(thread[-1], dict) else {}
        data = {
            "id": item.get("id", ""),
            "text": item.get("text", ""),
            "session": sender,
        }
        if last.get("kind") == "check":
            state = str((item.get("check") or {}).get("state") or "needs_you")
            data["state"] = state
            data["detail"] = "%s %s “%s”: %s" % (
                who,
                "checked off" if state == "done" else "needs you for",
                item.get("text", ""),
                preview,
            )
            _events.BUS.emit("todo.checked", session=sender, data=data)
            return
        data["detail"] = "%s answered about “%s”: %s" % (
            who,
            item.get("text", ""),
            preview,
        )
        _events.BUS.emit("todo.answered", session=sender, data=data)
    except Exception:  # noqa: BLE001 — the list still shows it on refetch
        pass


def _quiet_todos(items) -> None:
    """``check.quiet: true`` on each item whose check runs in a quiet session
    (:func:`backend.web.core.quiet_sessions.overlay_todos`). Never raises."""
    try:
        from backend.web.core import quiet_sessions as _quiet

        _quiet.overlay_todos(items or [])
    except Exception:  # noqa: BLE001 — a display flag never fails the list
        pass


def _from_agent(request: Request) -> bool:
    """An agent's MindFlock tools made the request (``X-MindFlock-Agent``,
    ``core.home_agent``)."""
    try:
        from backend.web.core import home_agent as _home_agent

        return _home_agent.from_agent(request.scope)
    except Exception:  # noqa: BLE001
        return False


async def _is_person(request: Request) -> bool:
    """The request looks like the person's own page (the same advisory test
    as :func:`_agent_refused`)."""
    try:
        from backend.web.core import schedules as _sched

        return not await asyncio.to_thread(_sched.precheck_caller, request.scope)
    except Exception:  # noqa: BLE001 — can't tell = not the person
        return False


async def _agent_refused(request: Request, what: str) -> Optional[JSONResponse]:
    """403 ``{"error", "reason": "person_only"}`` unless the request looks
    like the page itself: the same test that keeps a schedule's precheck the
    person's (``core.schedules.precheck_caller``: no bearer token, not
    relayed by another device, a browser's same-origin fetch header, and —
    on Linux — not a process under one of this server's sessions). That
    stops an agent's MCP tool, the CLI and ordinary scripts; a local
    process that forges a browser's headers gets past it. The real guard is
    that a check the watcher starts on its own is told to verify only
    (``check.UNASKED_RULES``)."""
    try:
        from backend.web.core import schedules as _sched

        caller = await asyncio.to_thread(_sched.precheck_caller, request.scope)
    except Exception:  # noqa: BLE001 — can't tell = not the person's browser
        caller = "a caller MindFlock couldn't identify"
    if not caller:
        return None
    return JSONResponse(
        {
            "error": "Only you can %s this, from the MindFlock window: %s can't."
            % (what, caller),
            "reason": "person_only",
        },
        status_code=403,
    )


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request):
    try:
        return await request.json()
    except Exception:  # noqa: BLE001 — empty or not JSON
        return None


async def _run(fn, *args):
    """``fn(*args)`` off the loop; a broken file is a 500 with its reason."""
    try:
        return await asyncio.to_thread(fn, *args), None
    except store.StoreError as err:
        return None, _error(500, str(err))
    except OSError as err:
        return None, _error(500, "couldn't save the to-do list: %s" % err)


class TodoAddon(Addon):
    id = "todo"
    label = "To-do"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self.auto = auto.AutoSources()
        self.review = _review.ReviewSources()
        self._router = self._build_router()

    # --- manifest --------------------------------------------------------- #
    def extension(self) -> ExtensionSpec:
        return ExtensionSpec(
            module="/extensions/todo/index.js",
            bar_label="To-do",
            buttons=[
                ExtensionButton(
                    command="todo.open", label="Open", title="Open the to-do list"
                ),
                ExtensionButton(command="todo.add", label="Add", title="Add a to-do"),
            ],
            commands=[
                ExtensionCommand(
                    id="todo.open", title="To-do: Open the list", surface="list"
                ),
                ExtensionCommand(
                    id="todo.add", title="To-do: Add an item", surface="add"
                ),
                # Code-backed: the module opens the list on its history view.
                ExtensionCommand(id="todo.history", title="To-do: History"),
                # The follow-ups live in the To-do window (addons/followup
                # serves their API only).
                ExtensionCommand(
                    id="todo.followups",
                    title="Follow-ups: Open",
                ),
                ExtensionCommand(
                    id="todo.followup-add",
                    title="Follow-ups: Add one",
                    surface="followup-add",
                ),
                ExtensionCommand(
                    id="todo.followup-session",
                    title="Follow-ups: Follow up on this session",
                ),
            ],
            surfaces=[
                ExtensionSurface(id="list", kind="pane", title="To-do"),
                ExtensionSurface(id="add", kind="dialog", title="Add a to-do"),
                ExtensionSurface(
                    id="followup-add", kind="dialog", title="Add a follow-up"
                ),
            ],
            stylesheet=True,
            api_version=1,
            badge="/api/todo/badge",
        )

    # --- lifecycle -------------------------------------------------------- #
    async def on_startup(self, ctx: AppContext) -> None:
        try:
            await asyncio.to_thread(store.archive_now)
        except Exception:  # noqa: BLE001 — a broken file must not stop the server
            pass
        self.auto.start(ctx.subscribe)
        self.review.start(ctx.subscribe)
        # The waits watcher. Off under pytest (tests drive waits.tick with a
        # fixed clock and a fake PR read) and with MINDFLOCK_TODO_WAITS=0
        # (the UI preview: its sample PRs are invented).
        from backend.web.core import restart as _restart

        if not _restart._under_pytest() and waits.enabled():
            ctx.register_task(waits.run_loop())

    async def on_shutdown(self, ctx: AppContext) -> None:
        self.auto.stop()
        self.review.stop()

    # --- routes ----------------------------------------------------------- #
    @property
    def router(self) -> APIRouter:
        return self._router

    def _build_router(self) -> APIRouter:
        router = APIRouter(prefix="/api/todo")

        @router.get("")
        async def get_todos() -> JSONResponse:
            snap = await asyncio.to_thread(store.snapshot)
            # A check running in a quiet session (core.quiet_sessions: no
            # pane, no rail row) says so: ``check.quiet: true``, read live.
            await asyncio.to_thread(_quiet_todos, snap.get("todos"))
            # ``suggest``: a computed "wait for it" hint (suggest.py).
            _suggest.overlay(snap.get("todos"))
            # ``approval.token``: what /approve must send back as ``seen``.
            for todo in snap.get("todos") or []:
                store.with_token(todo)
            return JSONResponse(snap)

        @router.post("/items")
        async def add_items(request: Request) -> JSONResponse:
            body = await _body(request)
            if not isinstance(body, dict):
                return _error(400, 'send an item, or {"items": [...]}')
            raw = body.get("items") if "items" in body else [body]
            if not isinstance(raw, list) or not raw:
                return _error(400, "items must be a non-empty list")
            if len(raw) > store.MAX_BATCH:
                return _error(400, "at most %d items at once" % store.MAX_BATCH)
            try:
                entries = [store.clean_new(r) for r in raw]
            except ValueError as err:
                return _error(400, str(err))
            try:
                out, err = await _run(store.add_items, entries)
            except ValueError as bad:  # a PR wait with no PR to read
                return _error(400, str(bad))
            if err is not None:
                return err
            added, updated = out
            counts = store.counts(await asyncio.to_thread(store.list_items))
            return JSONResponse({"added": added, "updated": updated, "counts": counts})

        @router.patch("/items/{todo_id}")
        async def patch_item(todo_id: str, request: Request) -> JSONResponse:
            body = await _body(request)
            try:
                changes = store.clean_patch(body)
                answer = store.clean_answer(body)
            except ValueError as err:
                return _error(400, str(err))
            # An agent's MindFlock tools (the MCP update_todo; they mark
            # every request): it can't check off what only the person can
            # do. A positive mark, so the person's own page on plain http
            # (a phone on the LAN, no Sec-Fetch-Site) still ticks it off.
            agent = None
            if changes.get("done") is True and _from_agent(request):
                agent = str(body.get("from") or "") if isinstance(body, dict) else ""
            try:
                item, err = await _run(
                    store.patch_item, todo_id, changes, answer, agent
                )
            except store.StepConflict as conflict:
                return _error(409, str(conflict))
            except ValueError as bad:  # a PR wait with no PR to read
                return _error(400, str(bad))
            if err is not None:
                return err
            if item is None:
                return _error(404, "no such to-do")
            if answer is not None:
                _emit_answered(item, answer)
            return JSONResponse({"todo": store.with_token(item)})

        @router.post("/items/{todo_id}/ask")
        async def ask_item(todo_id: str, request: Request) -> JSONResponse:
            body = await _body(request)
            if not isinstance(body, dict):
                return _error(400, 'send {"text": "your question"}')
            try:
                out = await _ask.ask(
                    todo_id, body.get("text"), reopen=bool(body.get("reopen"))
                )
            except ValueError as err:
                return _error(400, str(err))
            except _ask.AskError as err:
                return JSONResponse(err.body(), status_code=err.status)
            except store.StoreError as err:
                return _error(500, str(err))
            except OSError as err:
                return _error(500, "couldn't save the question: %s" % err)
            return JSONResponse(out)

        @router.post("/items/{todo_id}/check")
        async def check_item(todo_id: str, request: Request) -> JSONResponse:
            body = await _body(request)
            folder = body.get("folder") if isinstance(body, dict) else None
            try:
                # Not the person's page: a to-do with a wait gets the
                # verify-only rules, never "the person's click".
                out = await _check.check_one(
                    todo_id, folder, person=await _is_person(request)
                )
            except ValueError as err:
                return _error(400, str(err))
            except _ask.AskError as err:
                return JSONResponse(err.body(), status_code=err.status)
            except store.StoreError as err:
                return _error(500, str(err))
            except OSError as err:
                return _error(500, "couldn't save the check: %s" % err)
            return JSONResponse(out)

        @router.post("/check")
        async def check_items(request: Request) -> JSONResponse:
            body = await _body(request)
            if not isinstance(body, dict):
                return _error(400, 'send {"ids": [...], "folder"?: "..."}')
            try:
                out = await _check.check(
                    body.get("ids"),
                    body.get("folder"),
                    person=await _is_person(request),
                )
            except ValueError as err:
                return _error(400, str(err))
            except store.StoreError as err:
                return _error(500, str(err))
            except OSError as err:
                return _error(500, "couldn't save the check: %s" % err)
            return JSONResponse(out)

        @router.post("/items/{todo_id}/wait")
        async def wait_item(todo_id: str, request: Request) -> JSONResponse:
            body = await _body(request)
            if not isinstance(body, dict):
                return _error(
                    400,
                    'send {"on": "pr_merged" | "live" | "time", "pr_url"?, '
                    '"at"?, "delay_min"?, "approval"?: {"what"}} or {"cancel": true}',
                )
            try:
                if body.get("cancel") is True:
                    item, err = await _run(store.cancel_wait, todo_id)
                else:
                    spec = store.clean_wait(
                        {k: body.get(k) for k in ("on", "pr_url", "at", "delay_min")}
                    )
                    if spec == "":
                        raise ValueError("wait.on must be pr_merged, live or time")
                    approval = None
                    if "approval" in body and body["approval"] is not None:
                        approval = store.clean_approval(body["approval"])
                    if approval == "" and not await _is_person(request):
                        # Only the person takes an approval off (and only
                        # when the to-do only looks: store._gate).
                        approval = None
                    item, err = await _run(store.set_wait, todo_id, spec, approval)
            except store.WaitConflict as conflict:
                return _error(409, str(conflict))
            except ValueError as bad:
                return _error(400, str(bad))
            if err is not None:
                return err
            if item is None:
                return _error(404, "no such to-do")
            return JSONResponse({"todo": store.with_token(item)})

        @router.post("/items/{todo_id}/approve")
        async def approve_item(todo_id: str, request: Request) -> JSONResponse:
            refused = await _agent_refused(request, "approve")
            if refused is not None:
                return refused
            body = await _body(request)
            body = body if isinstance(body, dict) else {}
            early = body.get("now") is True
            try:
                item, err = await _run(
                    store.approve_check,
                    todo_id,
                    body.get("what"),
                    body.get("seen"),
                    early,
                )
            except store.ApprovalChanged as changed:
                return JSONResponse(
                    {
                        "error": str(changed),
                        "code": "changed",
                        "what": changed.what,
                        "token": changed.token,
                    },
                    status_code=409,
                )
            except store.WaitConflict as conflict:
                return _error(409, str(conflict))
            if err is not None:
                return err
            if item is None:
                return _error(404, "no such to-do")
            row = await waits.start_approved(item, early)
            after = store.with_token(
                next(
                    (
                        i
                        for i in await asyncio.to_thread(store.list_items)
                        if i["id"] == todo_id
                    ),
                    item,
                )
            )
            if not row.get("ok"):
                # Nothing approved, the wait untouched: approve it again.
                # (needs_approval here: it changed between the check and the
                # claim.)
                status = 409 if row.get("code") in ("busy", "needs_approval") else 502
                return JSONResponse(
                    {
                        "error": "Couldn't start the check: %s" % row.get("error", ""),
                        "code": row.get("code", "start_failed"),
                        "todo": after,
                    },
                    status_code=status,
                )
            return JSONResponse(
                {
                    "todo": after,
                    "session": row.get("session", ""),
                    "how": row.get("how", ""),
                    "detail": row.get("detail", ""),
                    # False: the check started, but the to-do changed while
                    # it did, so nothing was approved (a thread line says so).
                    "approved": bool(row.get("approved")),
                }
            )

        @router.post("/items/{todo_id}/decline")
        async def decline_item(todo_id: str, request: Request) -> JSONResponse:
            refused = await _agent_refused(request, "decline")
            if refused is not None:
                return refused
            body = await _body(request)
            body = body if isinstance(body, dict) else {}
            note = body.get("note", "")
            if note is not None and not isinstance(note, str):
                return _error(400, "note must be a string")
            close = body.get("close") is True
            try:
                item, err = await _run(store.decline, todo_id, note or "", close)
            except store.WaitConflict as conflict:
                return _error(409, str(conflict))
            if err is not None:
                return err
            if item is None:
                return _error(404, "no such to-do")
            return JSONResponse({"todo": store.with_token(item)})

        @router.delete("/items/{todo_id}")
        async def delete_item(todo_id: str) -> JSONResponse:
            ok, err = await _run(store.delete_item, todo_id)
            if err is not None:
                return err
            if not ok:
                return _error(404, "no such to-do")
            return JSONResponse({"ok": True})

        @router.post("/order")
        async def set_order(request: Request) -> JSONResponse:
            body = await _body(request)
            ids = body.get("ids") if isinstance(body, dict) else None
            if not isinstance(ids, list):
                return _error(400, "ids must be a list")
            todos, err = await _run(store.set_order, ids)
            if err is not None:
                return err
            return JSONResponse({"todos": todos})

        @router.get("/history")
        async def get_history(limit: str = "200", q: str = "") -> JSONResponse:
            try:
                n = int(limit)
            except ValueError:
                return _error(400, "limit must be a number")
            if n < 1:
                return _error(400, "limit must be at least 1")
            rows = await asyncio.to_thread(store.history, n, q)
            return JSONResponse({"history": rows})

        @router.post("/history/{todo_id}/restore")
        async def restore(todo_id: str) -> JSONResponse:
            item, err = await _run(store.restore, todo_id)
            if err is not None:
                return err
            if item is None:
                return _error(404, "no such history entry")
            return JSONResponse({"todo": item})

        @router.delete("/history/{todo_id}")
        async def forget(todo_id: str) -> JSONResponse:
            ok, err = await _run(store.forget, todo_id)
            if err is not None:
                return err
            if not ok:
                return _error(404, "no such history entry")
            return JSONResponse({"ok": True})

        @router.get("/badge")
        async def badge() -> JSONResponse:
            return JSONResponse(await asyncio.to_thread(store.badge))

        # Ready to check: GET /review, POST /review/report, /review/{id}/
        # step | verdict | check (review.py).
        _review.register(router)
        return router
