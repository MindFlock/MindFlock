"""The idea backlog tool: ``add_idea``.

A mixin of :class:`backend.mcp.tools.Toolbox` over ``POST /api/ideas``
(core.idea_backlog): the person's list of things worth building some day.
MindFlock starts the top one as a session by itself when there are free
cycles (usage headroom, room on the machine); the person sees and orders
the list in the Ideas window.

Putting something on the person's backlog is talking to the PERSON, not
steering a session, so it works in every scope (like ``add_todo``) and from
an external client. Stamped with the caller's session. Peer mode
(:mod:`backend.mcp.peer_tools`) never serves it.
"""

from __future__ import annotations

from typing import Any, Dict

from backend import client
from backend.mcp.protocol import ToolContext, ToolError

__all__ = ["IdeaTools", "D_ADD_IDEA", "S_ADD_IDEA", "MAX_TEXT"]

MAX_TEXT = 4000

D_ADD_IDEA = (
    "Put an idea on your person's backlog: worth doing later, not now "
    '("idea for later", or a side idea you must not chase). text: what '
    "and why, enough for a fresh agent; repo: its folder (omit to guess)."
    " One per call. Hands-on steps for the person: add_todo."
)
S_ADD_IDEA = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "minLength": 1, "maxLength": MAX_TEXT},
        "repo": {
            "type": "string",
            "maxLength": 4096,
            "description": "absolute folder path; omit to guess from the text",
        },
    },
    "required": ["text"],
    "additionalProperties": False,
}


class IdeaTools:
    """The ``add_idea`` handler; mixed into ``Toolbox``."""

    def add_idea(self, args: dict, ctx: ToolContext) -> dict:
        text = str(args.get("text") or "").strip()
        if not text:
            raise ToolError("add_idea needs text: the idea, in a few sentences")
        body: Dict[str, Any] = {"text": text}
        repo = str(args.get("repo") or "").strip()
        if repo:
            body["repo"] = repo
        # Talking to the person, not steering a session: no scope check.
        session = self.flock().self_title
        if session:
            body["session"] = session
        try:
            resp = self.api.post("/api/ideas", body)
        except client.ApiError as err:
            if err.status == 404 and "Not Found" in (err.message or ""):
                raise ToolError(
                    "add_idea failed: this MindFlock server has no idea "
                    "backlog (/api/ideas); upgrade the server"
                ) from None
            raise ToolError("add_idea failed: %s" % err.message) from None
        ideas = (resp or {}).get("ideas") if isinstance(resp, dict) else None
        idea = ideas[0] if isinstance(ideas, list) and ideas else {}
        out: Dict[str, Any] = {
            "id": idea.get("id"),
            "status": idea.get("status") or "waiting",
            "note": "On the backlog; MindFlock starts it when there are free "
            "cycles (the person can also press Start now in Ideas).",
        }
        if idea.get("repo"):
            out["repo"] = idea["repo"]
        if session:
            out["session"] = session
        return out
