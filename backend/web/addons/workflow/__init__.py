"""Workflow Optimizer — an Addon API v3 extension (id ``workflow``).

Where does the time go between starting a piece of work and the commit that
finishes it? The extension records every session's phase — setup, agent
working, waiting on your answer, your turn, pre-commit hooks, recovering from
failed hooks, usage limit, and after the commit: committed-not-pushed,
pushed-no-PR, PR open — plus each branch's commits, and turns that into a
per-unit breakdown (first real work → the commit), the median time to
commit, which phase is the bottleneck and what to change about it.
By default the person's own time (questions, your turn, idle while away) is
left out of the clock — "Include my time" in the dashboard puts it back
(:data:`analysis.PERSON_PHASES`; the setting is :func:`store.load_settings`).

Three parts, the same shape as the Usage Optimizer: :mod:`recorder` samples
the session rows (plus the bus's exact stage / merge moments) into
:mod:`store`, the extension's own JSONL file, and :mod:`analysis` (pure)
builds the report. This module is the manifest and the routes under
``/api/workflow``; the UI is the ES module under
``backend/web/static/extensions/workflow/``.

The report's "Sent back" card reads :mod:`backend.web.core.rework` (``GET
/api/workflow/sent-back``): how often the person sent an agent's finished
work back against how often they took it. The extension records the merges
that card counts (``session.pr_state_changed`` → MERGED); the person's own
verdicts are recorded where they are given.
"""

from __future__ import annotations

import asyncio
import time
from typing import List, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..base import (
    Addon,
    AppContext,
    ExtensionButton,
    ExtensionCommand,
    ExtensionSpec,
    ExtensionSurface,
)
from . import analysis, recorder, store

__all__ = ["WorkflowAddon", "build_summary", "build_item", "build_sent_back"]

RANGES = {"7d": 7 * 86400.0, "30d": 30 * 86400.0, "90d": 90 * 86400.0}


def _live_titles() -> List[str]:
    try:
        from backend.web.core import events

        return [
            str(r.get("title") or "")
            for r in events.sessions_snapshot() or []
            if isinstance(r, dict)
        ]
    except Exception:  # noqa: BLE001
        return []


def _rows(period: float, now: float) -> List[dict]:
    # A work item can start well before the range it ends in: read a margin.
    return store.read(since=now - period - 30 * 86400.0)


def _include_me(override: Optional[bool]) -> bool:
    """The explicit override when given, else the saved setting."""
    if override is not None:
        return bool(override)
    return bool(store.load_settings()["include_me"])


def _hidden(override: Optional[List[str]]) -> List[str]:
    """The explicit override when given, else the saved setting; known phase
    ids only, in the catalog's order."""
    raw = store.load_settings()["hidden"] if override is None else override
    keep = analysis.hidden_phases(raw)
    return [p for p in analysis.PHASE_IDS if p in keep]


def _count_after(override: Optional[List[str]]) -> List[str]:
    """The after-commit handoffs counted toward the headline: the explicit
    override when given, else the saved setting; in their order."""
    raw = store.load_settings()["count_after"] if override is None else override
    keep = analysis.after_phases(raw)
    return [p for p in analysis.AFTER_PHASES if p in keep]


def _ids(raw: Optional[str]) -> Optional[List[str]]:
    """A query-string id list (``a,b``; empty = none); absent = no override."""
    if raw is None:
        return None
    return [x for x in (s.strip() for s in str(raw).split(",")) if x]


def _flag(raw: Optional[str]) -> Optional[bool]:
    """A query-string bool (``1``/``true``/``on``, ``0``/``false``/``off``);
    anything else is no override."""
    v = str(raw or "").strip().lower()
    if v in ("1", "true", "on", "yes"):
        return True
    if v in ("0", "false", "off", "no"):
        return False
    return None


def build_summary(
    range_key: str = "7d",
    now: Optional[float] = None,
    include_me: Optional[bool] = None,
    hidden: Optional[List[str]] = None,
    count_after: Optional[List[str]] = None,
) -> dict:
    """The dashboard payload (items without their timelines — those come one
    at a time from :func:`build_item`). ``include_me`` / ``hidden`` /
    ``count_after`` ``None`` = the saved setting; the answer says which it
    used (``include_me``, ``hide``, ``count_after``)."""
    now = time.time() if now is None else now
    range_key = range_key if range_key in RANGES else "7d"
    period = RANGES[range_key]
    mine = _include_me(include_me)
    hide = _hidden(hidden)
    add = _count_after(count_after)
    rep = analysis.report(
        _rows(period, now), now, period, _live_titles(), mine, hide, add
    )
    rep["range"] = range_key
    rep["include_me"] = mine
    rep["hide"] = hide
    rep["count_after"] = add
    rep["items"] = [
        {k: v for k, v in it.items() if k != "timeline"} for it in rep["items"]
    ]
    rep["store"] = store.path()
    return rep


def build_item(
    item_id: str,
    now: Optional[float] = None,
    include_me: Optional[bool] = None,
    hidden: Optional[List[str]] = None,
    count_after: Optional[List[str]] = None,
) -> Optional[dict]:
    """One work item with its phase timeline (``None`` when unknown) —
    compressed, without the person's phases unless their time counts, and
    without the hidden ones."""
    now = time.time() if now is None else now
    rows = store.read(since=now - store.RETENTION_S)
    mine = _include_me(include_me)
    hide = _hidden(hidden)
    add = _count_after(count_after)
    for it in analysis.build_items(rows, now, _live_titles(), mine, hide, add):
        if it["id"] == item_id:
            return it
    return None


def build_sent_back(now: Optional[float] = None, weeks: int = 8) -> dict:
    """The "Sent back" card: :func:`rework.summary` over the stored records."""
    from backend.web.core import rework

    now = time.time() if now is None else now
    weeks = max(1, min(26, int(weeks)))
    rows = rework.read(since=now - (weeks + 1) * rework.WEEK_S - rework.ROUND_S)
    out = rework.summary(rows, now, weeks)
    out["since"] = rows[0]["ts"] if rows else None
    return out


class WorkflowAddon(Addon):
    id = "workflow"
    label = "Workflow Optimizer"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()
        self._unsub = None
        self._unsub_merge = None

    # --- manifest --------------------------------------------------------- #
    def extension(self) -> ExtensionSpec:
        return ExtensionSpec(
            module="/extensions/workflow/index.js",
            bar_label="Workflow",
            buttons=[
                ExtensionButton(
                    command="workflow.open",
                    label="Where time goes",
                    title="Where each unit of work's time goes, start to commit",
                ),
            ],
            commands=[
                ExtensionCommand(
                    id="workflow.open", title="Workflow: Optimizer", surface="main"
                ),
                ExtensionCommand(
                    id="workflow.window",
                    title="Workflow: Optimizer as a window",
                    surface="board",
                ),
            ],
            surfaces=[
                ExtensionSurface(id="main", kind="dialog", title="Workflow Optimizer"),
                ExtensionSurface(id="board", kind="pane", title="Workflow Optimizer"),
            ],
            stylesheet=True,
            api_version=1,
        )

    # --- lifecycle -------------------------------------------------------- #
    async def on_startup(self, ctx: AppContext) -> None:
        # Recording is off under pytest: tests drive Recorder.observe /
        # on_event directly, and the engine there is the developer's own.
        from backend.web.core import restart as _restart

        if _restart._under_pytest():
            return
        self._unsub = ctx.subscribe("*", recorder.RECORDER.on_event)
        from backend.web.core import rework

        self._unsub_merge = ctx.subscribe("session.pr_state_changed", rework.on_event)
        ctx.register_task(recorder.loop())

    async def on_shutdown(self, ctx: AppContext) -> None:
        for attr in ("_unsub", "_unsub_merge"):
            unsub = getattr(self, attr)
            if unsub is not None:
                try:
                    unsub()
                except Exception:  # noqa: BLE001
                    pass
                setattr(self, attr, None)

    # --- routes ----------------------------------------------------------- #
    @property
    def router(self) -> APIRouter:
        return self._router

    def _build_router(self) -> APIRouter:
        router = APIRouter(prefix="/api/workflow")

        @router.get("/summary")
        async def summary(
            range: str = "7d",  # noqa: A002
            include_me: Optional[str] = None,
            hide: Optional[str] = None,
            count_after: Optional[str] = None,
        ) -> JSONResponse:
            try:
                return JSONResponse(
                    await asyncio.to_thread(
                        build_summary,
                        range,
                        None,
                        _flag(include_me),
                        _ids(hide),
                        _ids(count_after),
                    )
                )
            except Exception as err:  # noqa: BLE001 — never 500 the dashboard
                return JSONResponse({"error": str(err), "items": []}, status_code=200)

        @router.get("/item")
        async def item(
            id: str = "",  # noqa: A002
            include_me: Optional[str] = None,
            hide: Optional[str] = None,
            count_after: Optional[str] = None,
        ) -> JSONResponse:
            it = await asyncio.to_thread(
                build_item,
                id,
                None,
                _flag(include_me),
                _ids(hide),
                _ids(count_after),
            )
            if it is None:
                return JSONResponse({"error": "no such work item"}, status_code=404)
            return JSONResponse(it)

        @router.get("/sent-back")
        async def sent_back(weeks: int = 8) -> JSONResponse:
            """The "Sent back" card (:func:`build_sent_back`)."""
            try:
                return JSONResponse(
                    await asyncio.to_thread(build_sent_back, None, weeks)
                )
            except Exception as err:  # noqa: BLE001 — never 500 the dashboard
                return JSONResponse({"error": str(err)}, status_code=200)

        @router.get("/settings")
        async def get_settings() -> JSONResponse:
            return JSONResponse(await asyncio.to_thread(store.load_settings))

        @router.post("/settings")
        async def post_settings(body: dict) -> JSONResponse:
            """Merge ``{include_me: bool, hidden: [phase id], count_after:
            [phase id]}``; other keys / types are ignored."""
            try:
                return JSONResponse(await asyncio.to_thread(store.save_settings, body))
            except OSError as err:
                return JSONResponse({"error": str(err)}, status_code=500)

        return router
