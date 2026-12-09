"""The ``list_review_notes`` tool: pull the notes the person left on the diff.

A mixin of :class:`backend.mcp.tools.Toolbox` over the review-notes routes
(``/api/instances/{title}/review-notes``, docs/web-api.md "Review notes").
The person reads a session's diff in the web UI's Diff tab and leaves notes
on lines, ranges and whole files; they can send them as one prompt, or just
tell the agent "I left notes on the diff" — this is the agent's side of that.

It returns the UNSENT notes as the same one-prompt text the Send button
types (``core.review_notes.format_notes``: per note ``File:``, ``Line:`` /
``Lines:`` / ``Scope: whole file``, the quoted code, ``Comment:`` as a JSON
string; ``Status: outdated`` when the code there changed since). ``take``
marks the returned notes sent ("pulled"), so the person sees the agent has
them and a later Send does not repeat them.

Scope: your own session's notes — any scope (``take`` needs one that may
write: not ``readonly``); another session's needs it to be yours to manage
(a descendant, or scope ``all``). Peer mode never serves it.
"""

from __future__ import annotations

from typing import Any, Dict

from backend import client
from backend.mcp.policy import Flock
from backend.mcp.protocol import ToolContext, ToolError

__all__ = ["ReviewNoteTools", "D_LIST_REVIEW_NOTES", "S_LIST_REVIEW_NOTES"]

D_LIST_REVIEW_NOTES = (
    "The person's unsent review notes on a session's diff (left in "
    "MindFlock's Diff tab on lines, ranges or whole files). Use it when they "
    "say they left notes or comments on the diff. Returns text: one prompt "
    "with per note File:, Line: or Lines: (or Scope: whole file), the code "
    "quoted as it was when the note was left, and Comment: the person's "
    "words as a JSON string; a note marked Status: outdated sits on code "
    "that has changed since, so find the spot by its quoted code. take=true "
    "marks the returned notes as received, so the person sees you have them "
    "and they are not sent to you again; left > 0 means more remain: call "
    "again after these. title: default your own session; another must be "
    "yours to manage."
)

S_LIST_REVIEW_NOTES: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "maxLength": 200},
        "take": {"type": "boolean"},
    },
    "additionalProperties": False,
}


class ReviewNoteTools:
    """The ``list_review_notes`` handler; mixed into ``Toolbox``."""

    def list_review_notes(self, args: dict, ctx: ToolContext) -> dict:
        flock: Flock = self.flock()
        title = str(args.get("title") or "").strip() or (flock.self_title or "")
        if not title:
            raise ToolError(
                "list_review_notes needs title: you are not inside a MindFlock "
                "session"
            )
        take = bool(args.get("take"))
        what = "list_review_notes(%s)" % title
        if title == flock.self_title:
            self.policy.require_local(flock, title)
            if take:
                self.policy.require_write(flock, "list_review_notes(take)")
        elif take:
            self.policy.require_managed(flock, title, "list_review_notes(take)")
        else:
            # A read: any scope, but only a session you manage — the notes
            # are the person's words to THAT session's agent.
            self.policy.require_local(flock, title)
            if not self.policy.is_managed(flock, title):
                raise ToolError(
                    self.policy._unmanaged_message(flock, title, "list_review_notes")
                )
        try:
            resp = self.api.get(
                self.api.inst_path(title, "/review-notes?unsent=1&text=1")
            )
        except client.ApiError as err:
            if err.status == 404 and "Not Found" in (err.message or ""):
                raise ToolError(
                    "this MindFlock server has no review notes; upgrade it"
                ) from None
            raise self._api_error(err, what) from None
        resp = resp if isinstance(resp, dict) else {}
        notes = [n for n in resp.get("notes") or [] if isinstance(n, dict)]
        ids = [str(i) for i in resp.get("ids") or []]
        out: Dict[str, Any] = {"title": title, "unsent": len(notes)}
        if not notes:
            out["hint"] = "no unsent review notes on this session's diff"
            return out
        out["text"] = str(resp.get("text") or "")
        out["left"] = int(resp.get("left") or 0)
        out["outdated"] = sum(
            1 for n in notes if n.get("id") in ids and n.get("status") == "outdated"
        )
        if take and ids:
            try:
                got = self.api.post(
                    self.api.inst_path(title, "/review-notes/take"), {"ids": ids}
                )
            except client.ApiError as err:
                raise self._api_error(err, what) from None
            taken = (got or {}).get("taken") if isinstance(got, dict) else None
            out["taken"] = len(taken or [])
        else:
            out["hint"] = (
                "take=true marks these received so they are not sent to you again"
            )
        return out
