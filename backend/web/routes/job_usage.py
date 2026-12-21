"""What scheduled jobs cost (``core.job_usage``; docs/web-api.md "Job
usage").

* ``GET /api/job-usage`` → ``{"jobs": [Summary], "open"}``: every scheduled
  template and route, and every job with a measured run — its run count,
  average and median duration, average tokens and cost, average percent of
  Claude's 5-hour window and of the week per run, how many runs a week its
  schedule makes (``runs_per_week``) and so the share of a week it eats
  (``week_share_pct``), its last run and its ``recent`` runs.
* ``GET /api/job-usage/{id}`` → ``{"id", "kind", "key", "name", "runs",
  "open", "summary"}``: one job's every kept run (``id`` is
  ``template:<name>`` or ``route:<plan id>``); 404 for an id that names
  nothing.

A guest link gets 403. Routes only translate HTTP into core calls.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import guests as _guests
from backend.web.core import job_usage as _ju

router = APIRouter()


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


@router.get("/api/job-usage")
async def job_usage_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    return JSONResponse(await asyncio.to_thread(_ju.summaries))


@router.get("/api/job-usage/{job:path}")
async def job_usage_runs(job: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    body = await asyncio.to_thread(_ju.runs_of, job)
    if body is None:
        return JSONResponse({"error": "no such job: %s" % job}, status_code=404)
    return JSONResponse(body)
