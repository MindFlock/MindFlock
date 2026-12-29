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
    "Open work: every session's branch not really done (merged is not "
    "done: an agent must check it live), kept when its session closed or "
    "moved. Items {id, title, task, project, branch, device, pr_url, "
    "stage: building | you | deploy | checking | failed | done, since, "
    "line, why, evidence}; counts per stage. stage= or title= filter. "
    "Read-only."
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
