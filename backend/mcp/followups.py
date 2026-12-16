"""The Follow-up tools: ``add_followup``, ``list_followups``,
``update_followup`` and ``report_check``.

A mixin of :class:`backend.mcp.tools.Toolbox` (kept apart for size) over the
Follow-ups REST API (``/api/followups``…, docs/followups.md). A follow-up is
something an agent started whose result only shows later — a training or
eval run, a long test, a deploy, a config change — plus the question to
answer about it then. Agents are the ones starting those jobs, so the agent
registers the follow-up the moment it starts one, with the baseline it can
see NOW and how to measure; at the time chosen the server asks an agent to
check, and that agent answers with ``report_check``.

Scope mirrors the To-do tools (:mod:`backend.mcp.todos`): adding one, reading
them and reporting a check are talking to the PERSON (and their scheduler),
not steering a session, so they work in every scope, ``readonly`` included —
a fresh check session is started read-only and has no parent, and an
external client has no session at all. ``update_followup`` changes what the
caller answers for (its own, its descendants' and ones with no session; any
under scope ``all``) and, with ``person_asked=true``, any.

Peer mode (:mod:`backend.mcp.peer_tools`) never serves these.
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional

from backend import client
from backend.mcp.policy import Flock
from backend.mcp.protocol import ToolContext, ToolError

_log = logging.getLogger(__name__)

__all__ = [
    "FollowupTools",
    "MODES",
    "VERDICTS",
    "OUTCOMES",
    "PRIORITIES",
    "QUESTION_PREVIEW",
    "when_label",
]

MODES = ("agent", "you", "command")
#: What a check agent may answer; ``stalled`` and ``due`` are server-set.
VERDICTS = ("worked", "didnt_work", "inconclusive", "not_yet")
OUTCOMES = ("worked", "didnt_work", "dropped")
PRIORITIES = ("high", "normal", "low")
#: Field caps from the spec's data model.
MAX_TITLE = 200
MAX_QUESTION = 2000
MAX_SUCCESS = 2000
MAX_BASELINE = 4000
MAX_HOW = 8000
MAX_LINKS = 20
MAX_WHEN = 200
MAX_SUMMARY = 2000
MAX_EVIDENCE = 20000
#: How much of a question a list_followups row shows.
QUESTION_PREVIEW = 160
DEFAULT_LIST_LIMIT = 50
MAX_LIST_LIMIT = 500
#: Fields a plain update_followup edit may PATCH.
EDIT_FIELDS = ("title", "question", "success", "baseline", "how", "every", "priority")

D_ADD = (
    "Register a follow-up: something you started whose result only shows "
    "LATER, plus the question to answer then. Call it the moment you start a "
    "training/eval run, a long test or benchmark, a deploy, an infra/config/"
    "scaling change, a perf or flakiness fix, a data backfill, or when the "
    'person says "let\'s see if this helps". Otherwise nobody comes back to '
    "check: the person runs many sessions and forgets. At the time you choose "
    "MindFlock asks an agent (this session if it is still around, else a "
    "fresh read-only one) to check and record a verdict, and puts anything "
    "that needs the person on their To-do list. title: what you made/changed. "
    'question: what must be true ("Did 4xx stay flat while traffic halved?"). '
    "baseline: the numbers you can see NOW. how: the exact commands, "
    "dashboards, files or logs to read. success: the bar to call it worked. "
    "These three make the later check good; the checker has none of your "
    'context. when: "in 6h", "tomorrow 9am", "fri 4pm", several with ","; '
    'default "tomorrow". every: "6h"/"1d" to repeat; max_checks caps it. '
    "mode: agent (default) | you (only remind the person) | command (run "
    "command; exit 0 = worked). One follow-up per question; list_followups "
    "first to avoid duplicates."
)
D_LIST = (
    "Read follow-ups (things to check on later). Compact rows: id, title, "
    "status (watching | checking | needs_you | closed), the last check's "
    "verdict, next check, session, a question preview. mine (default true "
    "inside a session): only ones made in your session. closed: also closed "
    "ones. id: one follow-up in full, with every check. Check it before "
    "add_followup so the same question is not added twice."
)
D_UPDATE = (
    "Change a follow-up by id, ONE action per call: when (reschedule: "
    '"in 2d", "mon 9am"; reopens a closed one), close (worked | didnt_work | '
    "dropped, optional note: the person decided, or the question is moot), "
    "check_now=true (check it right away), remove=true (delete it), or edits "
    "of title, question, success, baseline, how, every, priority. You may "
    "change your own session's follow-ups, your descendants' and ones with no "
    "session (any with scope all). The person asked you to change another "
    "session's? list_followups(mine=false) for the id, then person_asked=true; "
    "never set it on your own initiative. To answer a check, use report_check."
)
D_REPORT = (
    "Answer a follow-up check: this is how a check reports. When a message "
    "asks you to check follow-up <id>, investigate WITHOUT changing files "
    "(read the logs, dashboards, commands its `how` names; compare with its "
    "baseline and success bar), then call this exactly once. verdict: worked "
    "(the bar is met) | didnt_work (measured, and it did not) | inconclusive "
    "(could not tell) | not_yet (too early: job still running, not enough "
    'data — pass next_check, e.g. "in 6h", or it falls back to the schedule '
    "and goes to the person if none is left). summary: 1-3 sentences with "
    "the numbers. evidence: what you read (commands + output excerpts, "
    "links). Works from any session, with or without a parent."
)


def _obj(props: dict, required: tuple = ()) -> dict:
    out: Dict[str, Any] = {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }
    if required:
        out["required"] = list(required)
    return out


def _str(cap: int, desc: str = "", min_len: int = 0) -> dict:
    out: Dict[str, Any] = {"type": "string", "maxLength": cap}
    if min_len:
        out["minLength"] = min_len
    if desc:
        out["description"] = desc
    return out


_ID = _str(64, min_len=1)
_WHEN = _str(MAX_WHEN, 'natural language, local time: "in 6h", "tomorrow 9am"')
_EVERY = _str(16, 'repeat interval: "30m", "6h", "1d", "1w" (min 15m)')
_PRIORITY = {"type": "string", "enum": list(PRIORITIES)}
S_ADD = _obj(
    {
        "title": _str(MAX_TITLE, "what you made or changed", 1),
        "question": _str(MAX_QUESTION, "what to find out later", 1),
        "when": _WHEN,
        "every": _EVERY,
        "max_checks": {"type": "integer", "minimum": 1, "maximum": 1000},
        "success": _str(MAX_SUCCESS, "the bar to call it worked"),
        "baseline": _str(MAX_BASELINE, "the numbers you can see now"),
        "how": _str(MAX_HOW, "exact commands, dashboards, files to read"),
        "mode": {"type": "string", "enum": list(MODES)},
        "command": _str(4000, "mode command: run with sh -c; exit 0 = worked"),
        "links": {
            "type": "array",
            "items": _str(2000, min_len=1),
            "maxItems": MAX_LINKS,
        },
        "pr_url": _str(2000),
        "priority": _PRIORITY,
        "auto_close": {
            "type": "boolean",
            "description": "a worked verdict closes it outright (default true)",
        },
    },
    ("title", "question"),
)
S_LIST = _obj(
    {
        "closed": {"type": "boolean"},
        "mine": {"type": "boolean"},
        "id": _ID,
        "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIST_LIMIT},
    }
)
S_UPDATE = _obj(
    {
        "id": _ID,
        "when": _WHEN,
        "close": {"type": "string", "enum": list(OUTCOMES)},
        "note": _str(2000, "with close: why"),
        "check_now": {"type": "boolean"},
        "remove": {"type": "boolean"},
        "title": _str(MAX_TITLE, min_len=1),
        "question": _str(MAX_QUESTION, min_len=1),
        "success": _str(MAX_SUCCESS),
        "baseline": _str(MAX_BASELINE),
        "how": _str(MAX_HOW),
        "every": _str(16, '"6h", "1d"; "" stops repeating'),
        "priority": _PRIORITY,
        "person_asked": {"type": "boolean"},
    },
    ("id",),
)
S_REPORT = _obj(
    {
        "id": _ID,
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "summary": _str(MAX_SUMMARY, "1-3 sentences, with the numbers", 1),
        "evidence": _str(MAX_EVIDENCE, "what you read: commands, output, links"),
        "next_check": _str(MAX_WHEN, 'for not_yet: when to look again ("in 6h")'),
    },
    ("id", "verdict", "summary"),
)


# --------------------------------------------------------------------------- #
# Pure shaping helpers
# --------------------------------------------------------------------------- #
def _ago_or_in(delta: float) -> str:
    """``"in 5h"`` / ``"2d ago"`` / ``"now"`` for a delta in seconds."""
    span = abs(delta)
    if span < 60:
        return "now"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if span >= size:
            n = int(span // size)
            break
    text = "%d%s" % (n, unit)
    return "in " + text if delta > 0 else text + " ago"


def when_label(ts: Any, now: float, localtime: Callable = time.localtime) -> str:
    """An epoch (the server's ``schedule.next_at``) as readable local time:
    ``"Mon 2026-12-07 09:00 (in 17h)"``; ``""`` for none."""
    if not isinstance(ts, (int, float)) or isinstance(ts, bool) or ts <= 0:
        return ""
    stamp = time.strftime("%a %Y-%m-%d %H:%M", localtime(float(ts)))
    return "%s (%s)" % (stamp, _ago_or_in(float(ts) - now))


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _one_line(value: Any) -> str:
    return " ".join(str(value or "").split())


def _schedule(item: dict) -> dict:
    sched = item.get("schedule")
    return sched if isinstance(sched, dict) else {}


def _checks(item: dict) -> List[dict]:
    return [c for c in item.get("checks") or [] if isinstance(c, dict)]


def _brief(item: dict, now: float) -> Dict[str, Any]:
    """What a write returns: id, title, status and the next check."""
    out: Dict[str, Any] = {
        "id": str(item.get("id") or ""),
        "title": str(item.get("title") or ""),
        "status": str(item.get("status") or ""),
    }
    nxt = when_label(_schedule(item).get("next_at"), now)
    if nxt:
        out["next_check"] = nxt
    later = [when_label(t, now) for t in _schedule(item).get("queue") or [] if t]
    if any(later):
        out["later_checks"] = [t for t in later if t]
    if item.get("needs_you_reason"):
        out["needs_you_reason"] = str(item["needs_you_reason"])
    if item.get("outcome"):
        out["outcome"] = str(item["outcome"])
    return out


def _row(item: dict, now: float) -> Dict[str, Any]:
    """A compact list_followups row."""
    out = _brief(item, now)
    out.pop("later_checks", None)
    checks = _checks(item)
    if checks:
        out["verdict"] = str(checks[-1].get("verdict") or "")
        out["checks"] = len(checks)
    checking = item.get("checking")
    if isinstance(checking, dict) and checking:
        out["checking_via"] = str(checking.get("via") or "")
    if item.get("session"):
        out["session"] = str(item["session"])
    question = _one_line(item.get("question"))
    if len(question) > QUESTION_PREVIEW:
        question = question[:QUESTION_PREVIEW].rstrip() + "…"
    out["question"] = question
    return out


def _full(item: dict, now: float) -> Dict[str, Any]:
    """One follow-up in full: the stored record plus readable times."""
    out = dict(item)
    out["next_check"] = when_label(_schedule(item).get("next_at"), now)
    out["checks"] = [
        dict(c, at_label=when_label(c.get("at"), now)) for c in _checks(item)
    ]
    return out


def _path(fid: str, *rest: str) -> str:
    return "/".join(["/api/followups", urllib.parse.quote(fid, safe="")] + list(rest))


def _require_text(args: dict, key: str, cap: int, what: str) -> str:
    text = _clean(args.get(key))
    if not text:
        raise ToolError("%s needs %s" % (what, key))
    if len(text) > cap:
        raise ToolError("%s is %d characters; the limit is %d" % (key, len(text), cap))
    return text


class FollowupTools:
    """The four handlers; mixed into ``Toolbox``."""

    # -- helpers ---------------------------------------------------------------- #
    def _followup_error(self, err: client.ApiError, what: str) -> ToolError:
        # FastAPI's own 404 (no such route) — not the store's {"error": …}.
        if err.status == 404 and "Not Found" in (err.message or ""):
            return ToolError(
                "%s failed: this MindFlock server has no follow-ups "
                "(/api/followups); upgrade the server" % what
            )
        return ToolError("%s failed: %s" % (what, err.message))

    def _followup(self, fid: str, what: str) -> dict:
        """``GET /api/followups/{id}`` → the record (ToolError when missing)."""
        try:
            resp = self.api.get(_path(fid))
        except client.ApiError as err:
            if err.status == 404 and "Not Found" not in (err.message or ""):
                raise ToolError(
                    "no follow-up %r (call list_followups for the ids)" % fid
                ) from None
            raise self._followup_error(err, what) from None
        item = resp.get("followup") if isinstance(resp, dict) else None
        if not isinstance(item, dict):
            raise ToolError("no follow-up %r (call list_followups for the ids)" % fid)
        return item

    def _may_update_followup(self, flock: Flock, item: dict) -> None:
        """Refuse a change to a follow-up the caller does not answer for (the
        same rule as the To-do list's ``_may_update_todo``)."""
        me = flock.self_title
        if self.policy.scope(me) == "all":
            return
        owner = str(item.get("session") or "")
        if not owner:
            return
        if me and (owner == me or flock.is_descendant(owner, me)):
            return
        if not me and self.policy.is_managed(flock, owner):
            return
        raise ToolError(
            "follow-up %r belongs to session %r, which is not %s; leave it to "
            "that session — or, when the person asked you for this change, "
            "pass person_asked=true"
            % (
                str(item.get("id") or ""),
                owner,
                "you or one of your descendants" if me else "a session you spawned",
            )
        )

    def _followup_result(self, resp: Any, fallback: dict) -> Dict[str, Any]:
        item = resp.get("followup") if isinstance(resp, dict) else None
        return _brief(item if isinstance(item, dict) else fallback, self.clock())

    # -- handlers --------------------------------------------------------------- #
    def add_followup(self, args: dict, ctx: ToolContext) -> dict:
        body: Dict[str, Any] = {
            "title": _one_line(_require_text(args, "title", MAX_TITLE, "add_followup")),
            "question": _require_text(args, "question", MAX_QUESTION, "add_followup"),
            "when": _clean(args.get("when")) or "tomorrow",
        }
        for key in ("every", "success", "baseline", "how", "pr_url"):
            text = _clean(args.get(key))
            if text:
                body[key] = text
        if args.get("max_checks") is not None:
            body["max_checks"] = int(args["max_checks"])
        mode = _clean(args.get("mode")) or "agent"
        if mode not in MODES:
            raise ToolError("mode must be one of %s" % ", ".join(MODES))
        command = _clean(args.get("command"))
        if mode == "command" and not command:
            raise ToolError(
                'mode "command" needs command: what to run (exit 0 = worked)'
            )
        if command and mode != "command":
            raise ToolError('command is only for mode "command"')
        if mode != "agent":
            body["mode"] = mode
        if command:
            body["command"] = command
        links = args.get("links")
        if links:
            if not isinstance(links, list):
                raise ToolError("links must be a list of URLs")
            links = [_clean(u) for u in links if _clean(u)]
            if len(links) > MAX_LINKS:
                raise ToolError("at most %d links" % MAX_LINKS)
            if links:
                body["links"] = links
        priority = _clean(args.get("priority")) or "normal"
        if priority not in PRIORITIES:
            raise ToolError("priority must be one of %s" % ", ".join(PRIORITIES))
        if priority != "normal":
            body["priority"] = priority
        if isinstance(args.get("auto_close"), bool):
            body["auto_close"] = args["auto_close"]
        # Registering a check for later is talking to the person, not steering
        # a session: no scope check (readonly sessions add them too).
        session = self.flock().self_title
        if session:
            body["session"] = session
        body["created_by"] = "agent"
        try:
            resp = self.api.post("/api/followups", body)
        except client.ApiError as err:
            raise self._followup_error(err, "add_followup") from None
        out = self._followup_result(resp, body)
        if session:
            out["session"] = session
        return out

    def list_followups(self, args: dict, ctx: ToolContext) -> dict:
        now = self.clock()
        want = _clean(args.get("id"))
        if want:
            return {"followup": _full(self._followup(want, "list_followups"), now)}
        me = self.flock().self_title
        query = "/api/followups?closed=%d" % (1 if args.get("closed") else 0)
        try:
            resp = self.api.get(query)
        except client.ApiError as err:
            raise self._followup_error(err, "list_followups") from None
        resp = resp if isinstance(resp, dict) else {}
        items = [i for i in resp.get("followups") or [] if isinstance(i, dict)]
        mine_arg = args.get("mine")
        mine = bool(me) if mine_arg is None else bool(mine_arg)
        out: Dict[str, Any] = {}
        if mine and not me:
            mine = False
            out["note"] = "mine needs a session identity; showing everyone's"
        if mine:
            items = [i for i in items if str(i.get("session") or "") == me]
        # The limit is applied here, after the mine filter: sent to the server
        # it would cut the list before the filter and hide your own.
        limit = int(args.get("limit") or DEFAULT_LIST_LIMIT)
        out.update(
            {
                "mine": mine,
                "followups": [_row(i, now) for i in items[:limit]],
                "more": max(0, len(items) - limit),
            }
        )
        counts = resp.get("counts")
        if isinstance(counts, dict) and counts:
            out["counts"] = counts
        return out

    def update_followup(self, args: dict, ctx: ToolContext) -> dict:
        fid = _clean(args.get("id"))
        if not fid:
            raise ToolError("update_followup needs id (from list_followups)")
        edits: Dict[str, Any] = {}
        for key in EDIT_FIELDS:
            if args.get(key) is None:
                continue
            value = _clean(args[key])
            if key in ("title", "question") and not value:
                raise ToolError("%s must not be empty" % key)
            if key == "priority" and value not in PRIORITIES:
                raise ToolError("priority must be one of %s" % ", ".join(PRIORITIES))
            edits[key] = _one_line(value) if key == "title" else value
        when = _clean(args.get("when"))
        close = _clean(args.get("close"))
        if close and close not in OUTCOMES:
            raise ToolError("close must be one of %s" % ", ".join(OUTCOMES))
        if args.get("note") is not None and not close:
            raise ToolError("note goes with close (the outcome); pass close too")
        actions = [
            name
            for name, on in (
                ("when", bool(when)),
                ("close", bool(close)),
                ("check_now", bool(args.get("check_now"))),
                ("remove", bool(args.get("remove"))),
                ("field edits", bool(edits)),
            )
            if on
        ]
        if not actions:
            raise ToolError(
                "nothing to change: pass when, close, check_now, remove, or a "
                "field (%s)" % ", ".join(EDIT_FIELDS)
            )
        if len(actions) > 1:
            raise ToolError(
                "one action per call, got %s: make separate update_followup "
                "calls" % " + ".join(actions)
            )
        what = "update_followup(%s)" % fid
        item = self._followup(fid, what)
        if not args.get("person_asked"):
            self._may_update_followup(self.flock(), item)
        try:
            if args.get("remove"):
                self.api.delete(_path(fid))
                return {"removed": fid, "followup": _brief(item, self.clock())}
            if when:
                # A closed one is reopened at that time; an open one snoozed.
                if str(item.get("status") or "") == "closed":
                    resp = self.api.post(_path(fid, "reopen"), {"when": when})
                else:
                    resp = self.api.post(_path(fid, "snooze"), {"when": when})
            elif close:
                body: Dict[str, Any] = {"outcome": close}
                note = _clean(args.get("note"))
                if note:
                    body["note"] = note
                resp = self.api.post(_path(fid, "close"), body)
            elif args.get("check_now"):
                resp = self.api.post(_path(fid, "check-now"), {})
            else:
                resp = self.api.patch(_path(fid), edits)
        except client.ApiError as err:
            raise self._followup_error(err, what) from None
        return {"followup": self._followup_result(resp, dict(item, **edits))}

    def report_check(self, args: dict, ctx: ToolContext) -> dict:
        fid = _clean(args.get("id"))
        if not fid:
            raise ToolError("report_check needs id (the follow-up you checked)")
        verdict = _clean(args.get("verdict"))
        if verdict not in VERDICTS:
            raise ToolError("verdict must be one of %s" % ", ".join(VERDICTS))
        body: Dict[str, Any] = {
            "verdict": verdict,
            "summary": _require_text(args, "summary", MAX_SUMMARY, "report_check"),
        }
        evidence = _clean(args.get("evidence"))
        if evidence:
            body["evidence"] = evidence[:MAX_EVIDENCE]
        next_check = _clean(args.get("next_check"))
        if next_check:
            body["next_check"] = next_check
        body["by"] = "agent"
        # No parent needed (unlike report_result): a check is often a fresh
        # session, or an external client, answering the follow-up directly.
        session = self.flock().self_title
        if session:
            body["session"] = session
        try:
            resp = self.api.post(_path(fid, "checks"), body)
        except client.ApiError as err:
            if err.status == 404 and "Not Found" not in (err.message or ""):
                raise ToolError(
                    "no follow-up %r (check the id in your check prompt, or "
                    "list_followups(mine=false))" % fid
                ) from None
            raise self._followup_error(err, "report_check(%s)" % fid) from None
        out = self._followup_result(resp, {"id": fid})
        out["verdict"] = verdict
        return out
