"""The open-work tool: ``list_work_open`` (wave 1.28).

A mixin of :class:`backend.mcp.tools.Toolbox` (kept apart only for size). A
thin read of ``GET /api/work-open`` (``backend.web.core.work_open``): every
piece of work that is not really done, and what each waits for. Read-only,
in every scope: acting on work (works, wrong, set aside) is the person's.
"""

from __future__ import annotations

from typing import Any, Dict

from backend import client
from backend.mcp.protocol import ToolContext, ToolError

__all__ = ["WorkOpenTools", "D_LIST_WORK_OPEN", "S_LIST_WORK_OPEN"]

STAGES = ("building", "you", "deploy", "checking", "failed", "done")

D_LIST_WORK_OPEN = (
    "List open work: every session's branch that is not really done, kept "
    "even when its session closed, sleeps or moved computer. Merged is not "
    "done: in a project that runs somewhere, work is done once an agent "
    "checked it live and it works. Each item: {id, title, task, project, "
    "branch, device, pr_url, stage, since, line, why, session_open, "
    "evidence, check_id}. stage: building (an agent works or it is not "
    "merged), you (a Needs you card about it is open), deploy (merged, "
    "waiting for the deploy), checking (an agent checks it live), failed "
    "(the live check found something wrong), done (only with "
    "include_done). line is what the person sees; why is what it waits "
    "for. Also counts per stage and ask_project (projects whose place to "
    "run was never set). stage= filters; title= one session's work. "
    "Read-only: the person answers the cards."
)

S_LIST_WORK_OPEN: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "stage": {"type": "string", "enum": list(STAGES)},
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "include_done": {"type": "boolean", "default": False},
    },
    "additionalProperties": False,
}


class WorkOpenTools:
    """``list_work_open`` (needs ``self.api``)."""

    def list_work_open(self, args: dict, ctx: ToolContext) -> dict:
        done = bool(args.get("include_done")) or args.get("stage") == "done"
        try:
            resp = self.api.get("/api/work-open?done=%d" % (1 if done else 0))
        except client.ApiError as err:
            if err.status == 404 and "Not Found" in (err.message or ""):
                raise ToolError(
                    "list_work_open failed: this MindFlock server has no open "
                    "work list (/api/work-open); upgrade the server"
                ) from None
            raise ToolError("list_work_open failed: %s" % err.message) from None
        resp = resp if isinstance(resp, dict) else {}
        items = [i for i in resp.get("items") or [] if isinstance(i, dict)]
        stage = str(args.get("stage") or "")
        if stage:
            items = [i for i in items if i.get("stage") == stage]
        title = str(args.get("title") or "").strip()
        if title:
            items = [i for i in items if str(i.get("title") or "") == title]
        for i in items:
            i.pop("actions", None)
        return {
            "items": items,
            "counts": resp.get("counts") or {},
            "ask_project": resp.get("ask_project") or [],
        }
