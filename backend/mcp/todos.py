"""The To-do tools: ``add_todo``, ``list_todos`` and ``update_todo``.

A mixin of :class:`backend.mcp.tools.Toolbox` (kept apart for size) over the
To-do extension's REST API (``/api/todo``…): ONE list per person of what they
must do by hand — a manual test step, a click, a login, a decision — across
every session they run, each entry naming the session it came from.

Adding to the person's list is talking to the PERSON, not steering a
session, so ``add_todo`` (and the read ``list_todos``) work in every scope,
``readonly`` included, and from an external client (no session to stamp).
``update_todo`` edits what the caller answers for (its own items, its
descendants' and items with no session; any item under scope ``all``) and,
with ``person_asked=true``, any item: the list is the person's, so "mark the
staging login done" works from whichever session they say it in.

The person can ask about a to-do from the To-do window; the question reaches
the session that added it as a MindFlock note, and that agent replies with
``update_todo(id, answer=…)`` — shown under the to-do, optionally with
``text`` / ``details`` / ``steps`` rewriting it in the same call
(web/addons/todo/ask.py). ``steps`` are the person's hands-on actions, one
each with what to expect; the To-do window draws a checkbox per step.

The person can also hand a to-do to an agent ("Have an agent check",
web/addons/todo/check.py): the session that added it, or a new session, is
told to do or verify it and report with ``update_todo(id, answer=…)`` —
``done=true`` too when it verified it. The checking session may update that
to-do (``check.session``) even when another session added it.

A to-do can wait on an event and check itself: ``add_todo(when="merged" |
"live" | "YYYY-MM-DDTHH:MM", pr_url=…, approve="the one action")`` sends a
``wait`` (and an ``approval``) with the item; MindFlock starts that agent
check once it happened (web/addons/todo/waits.py), asking the person first
when ``approve`` is set.

Peer mode (:mod:`backend.mcp.peer_tools`) never serves these: a peer's agent
does not reach the owner's list.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from backend import client
from backend.mcp.policy import Flock
from backend.mcp.protocol import ToolContext, ToolError

_log = logging.getLogger(__name__)

__all__ = [
    "TodoTools",
    "KINDS",
    "PRIORITIES",
    "MAX_ADD",
    "DETAILS_PREVIEW",
]

KINDS = ("task", "manual_test", "needs_you")
PRIORITIES = ("high", "normal", "low")
#: Items one add_todo call may carry (the REST route takes 50).
MAX_ADD = 20
MAX_TEXT = 500
MAX_DETAILS = 20000
#: How-to-check steps one to-do may carry.
MAX_STEPS = 30
#: One answer to the person's question about a to-do (the store's limit).
MAX_ANSWER = 4000
#: How much of an item's details a list_todos row shows.
DETAILS_PREVIEW = 300
DEFAULT_LIST_LIMIT = 100
MAX_LIST_LIMIT = 500
_DUE_RE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?")
#: A GitHub pull request link (the same test as the server's
#: ``todo.store.PR_URL_RE``: an issue or another host is never a merge).
_PR_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/[^/\s?#]+/[^/\s?#]+/pulls?/\d+(?:[/?#].*)?$",
    re.I,
)

D_ADD = (
    "Put an item on your person's To-do list: the ONE place they collect "
    "what they must do by hand across all their sessions. A line in chat "
    "scrolls away, so saying it in chat is NOT enough. Call this whenever the "
    "person has to act themselves: a manual test, a click in a product, a "
    "login or credential, a decision, asking someone. Something to verify or "
    "run after a merge, a deploy or a time? Do not hand it to the person: "
    'add_todo(when=…, pr_url=…) and an agent checks it then (approve="…" '
    "when it changes production: the person approves once). when: "
    '"merged" | "live" (deployed) | "YYYY-MM-DDTHH:MM". One item per '
    'action. text: the one-line action ("Check the reset email on '
    'staging"). steps: [{text, expect}] the hands-on clicks it takes, in '
    "order, ONE action each (a click, a command, a value to type), expect = "
    "what they should see; the person gets a checkbox per step, so put them "
    "here, not only in prose. details: the rest (context, exact commands and "
    'URLs, copy-paste ready). kind: "manual_test" for a test, "needs_you" '
    "only for what a person must do themselves (a decision, a login, asking "
    'someone), "task" (default) otherwise. '
    'priority: high | normal (default) | low. due: "YYYY-MM-DDTHH:MM" local '
    "time (a reminder). link: a URL to open. branch / pr_url: the work it is "
    "about. Several at once: items=[{text, steps, ...}] (max 20). Stamped "
    "with your session; every scope. Returns the ids: "
    "update_todo(id, done=true) once done or moot; list_todos first to avoid "
    "adding the same thing twice."
)
D_LIST = (
    "Read your person's To-do list. Compact rows: id, text, done, kind, "
    "priority, session (where it came from), due, a details preview "
    "(has_more_details: it was cut; pass id= for the full item), "
    'steps_done ("2/4": steps the person ticked; id= lists them). mine '
    "(default true inside a session): only items your session added; false: "
    "everyone's. include_done: also checked-off items (default false). Check "
    "it before add_todo so the same step is not added twice."
)
D_UPDATE = (
    'Change a To-do item by id: answer="…" replies to the person\'s '
    "question about it (asked in the To-do window; it reaches you as a "
    "MindFlock note naming the id): plain words, the exact steps, commands "
    "or values; shown under the to-do, so never answer only in your terminal. "
    "The person handed you a to-do to check (a MindFlock note or your task "
    'says "Agent check of to-do <id>")? Report the same way: answer= what '
    "you did and the evidence, plus done=true only when you verified it is "
    "done; when they still have to act, leave done off and say exactly what "
    "and why, with steps=[{text, expect}] (one hands-on action each; it "
    "replaces the list and the person ticks them off). "
    "If the answer changes what they must do, pass text, details and/or "
    "steps in the same call. done=true checks it off (false reopens it), "
    'text, details, priority (high | normal | low), due ("YYYY-MM-DDTHH:MM", '
    '"" clears), link ("" clears); remove=true takes it off the list (it '
    "stays in History). You may change your own items, your descendants', "
    "items with no session and items handed to you to check (any item with "
    "scope all). The person asked you "
    'to change another session\'s item ("mark the staging login done")? '
    "list_todos(mine=false) for the id, then pass person_asked=true; never "
    "set it on your own initiative. Check off an item you added once it is "
    "done or no longer applies; never one the person still has to do."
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


_TEXT = {"type": "string", "minLength": 1, "maxLength": MAX_TEXT}
_DETAILS = {"type": "string", "maxLength": MAX_DETAILS}
_PRIORITY = {"type": "string", "enum": list(PRIORITIES)}
_ITEM_PROPS = {
    "text": dict(_TEXT, description="the one-line action"),
    "details": dict(
        _DETAILS,
        description="everything needed to do it: commands, URLs, values, "
        "what to expect",
    ),
    "kind": {"type": "string", "enum": list(KINDS)},
    "priority": _PRIORITY,
    "due": {
        "type": "string",
        "maxLength": 16,
        "description": "YYYY-MM-DDTHH:MM, local time",
    },
    "link": {"type": "string", "maxLength": 2000},
    "steps": {
        "type": "array",
        "maxItems": MAX_STEPS,
        "items": _obj(
            {
                "text": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": MAX_TEXT,
                    "description": "one hands-on action",
                },
                "expect": {
                    "type": "string",
                    "maxLength": MAX_TEXT,
                    "description": "what they should see",
                },
                "done": {"type": "boolean"},
            },
            ("text",),
        ),
        "description": "the person's hands-on steps, in order: [{text, "
        "expect}], one action each; each gets a checkbox",
    },
    "branch": {
        "type": "string",
        "maxLength": 250,
        "description": "the branch the to-do is about",
    },
    "pr_url": {"type": "string", "maxLength": 2000},
    "when": {
        "type": "string",
        "maxLength": 16,
        "description": 'wait, then an agent checks it: "merged" | "live" '
        "(both need pr_url) | YYYY-MM-DDTHH:MM local time",
    },
    "approve": {
        "type": "string",
        "maxLength": 300,
        "description": "the one outward action the check takes, in plain "
        "words (the person approves it once first)",
    },
}
S_ADD = _obj(
    dict(
        _ITEM_PROPS,
        items={
            "type": "array",
            "items": _obj(_ITEM_PROPS, ("text",)),
            "minItems": 1,
            "maxItems": MAX_ADD,
            "description": "several items in one call",
        },
    )
)
S_LIST = _obj(
    {
        "mine": {"type": "boolean"},
        "include_done": {"type": "boolean"},
        "id": {"type": "string", "minLength": 1, "maxLength": 64},
        "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIST_LIMIT},
    }
)
S_UPDATE = _obj(
    {
        "id": {"type": "string", "minLength": 1, "maxLength": 64},
        "done": {"type": "boolean"},
        "text": _TEXT,
        "details": _DETAILS,
        "priority": _PRIORITY,
        "due": {"type": "string", "maxLength": 16},
        "link": {"type": "string", "maxLength": 2000},
        "steps": dict(
            _ITEM_PROPS["steps"],
            description="replace the person's steps: [{text, expect}], one "
            "hands-on action each ([] clears)",
        ),
        "remove": {"type": "boolean"},
        "person_asked": {"type": "boolean"},
        "answer": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_ANSWER,
            "description": "your reply to the person's question about it",
        },
    },
    ("id",),
)


def _item_payload(raw: Any, where: str, session: Optional[str]) -> dict:
    """One add_todo item → the POST body fields: defaults sent as absent,
    the caller's session and ``source: "agent"`` stamped."""
    if not isinstance(raw, dict):
        raise ToolError("%s must be an object with text" % where)
    text = " ".join(str(raw.get("text") or "").split())
    if not text:
        raise ToolError("%s needs text: the one-line action" % where)
    if len(text) > MAX_TEXT:
        raise ToolError(
            "%s text is %d characters; keep it to one line (limit %d) and put "
            "the rest in details" % (where, len(text), MAX_TEXT)
        )
    out: Dict[str, Any] = {"text": text}
    details = str(raw.get("details") or "").strip()
    if details:
        if len(details) > MAX_DETAILS:
            raise ToolError(
                "%s details is %d characters; the limit is %d"
                % (where, len(details), MAX_DETAILS)
            )
        out["details"] = details
    kind = str(raw.get("kind") or "task")
    if kind not in KINDS:
        raise ToolError("%s kind must be one of %s" % (where, ", ".join(KINDS)))
    if kind != "task":
        out["kind"] = kind
    priority = str(raw.get("priority") or "normal")
    if priority not in PRIORITIES:
        raise ToolError(
            "%s priority must be one of %s" % (where, ", ".join(PRIORITIES))
        )
    if priority != "normal":
        out["priority"] = priority
    due = str(raw.get("due") or "").strip()
    if due:
        if not _DUE_RE.fullmatch(due):
            raise ToolError(
                '%s due must be "YYYY-MM-DDTHH:MM" (local time), got %r' % (where, due)
            )
        out["due"] = due
    link = str(raw.get("link") or "").strip()
    pr_url = str(raw.get("pr_url") or "").strip()
    if pr_url:
        out["pr_url"] = pr_url
        link = link or pr_url  # opens where the item's link does
    if link:
        out["link"] = link
    branch = str(raw.get("branch") or "").strip()
    if branch:
        out["branch"] = branch
    steps = _steps(raw.get("steps"), where)
    if steps:
        out["steps"] = steps
    wait = _wait(raw, where, pr_url)
    if wait:
        out["wait"] = wait
        approve = " ".join(str(raw.get("approve") or "").split())
        if approve:
            out["approval"] = {"what": approve[:300]}
    elif str(raw.get("approve") or "").strip():
        raise ToolError(
            "%s approve= goes with when=: the action runs after what it waits "
            "for, once the person approves it" % where
        )
    if session:
        out["session"] = session
    out["source"] = "agent"
    return out


def _wait(raw: dict, where: str, pr_url: str) -> Dict[str, Any]:
    """``when=`` → the item's ``wait`` (``{}`` when not given)."""
    when = str(raw.get("when") or "").strip()
    if not when:
        return {}
    low = when.lower()
    if low in ("merged", "merge", "pr_merged"):
        on = "pr_merged"
    elif low in ("live", "deployed", "deploy"):
        on = "live"
    elif _DUE_RE.fullmatch(when) and "T" in when:
        return {"on": "time", "at": when}
    else:
        raise ToolError(
            '%s when must be "merged", "live" or "YYYY-MM-DDTHH:MM" (local '
            "time), got %r" % (where, when)
        )
    if not pr_url:
        raise ToolError(
            '%s when="%s" waits on a PR: pass pr_url (the PR\'s GitHub URL)'
            % (where, low)
        )
    if not _PR_URL_RE.match(pr_url.strip()):
        raise ToolError(
            "%s pr_url must be a GitHub pull request link like "
            "https://github.com/<owner>/<repo>/pull/<number>, got %r"
            % (where, pr_url[:200])
        )
    return {"on": on, "pr_url": pr_url.strip()}


def _steps(raw: Any, where: str) -> List[Dict[str, Any]]:
    """``steps=[{text, expect, done?}]`` → the POST / PATCH field (one line
    each; ``done`` only when true)."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list):
        raise ToolError("%s steps must be a list of {text, expect}" % where)
    if len(raw) > MAX_STEPS:
        raise ToolError(
            "%s has %d steps; the limit is %d" % (where, len(raw), MAX_STEPS)
        )
    out: List[Dict[str, Any]] = []
    for i, step in enumerate(raw):
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict):
            raise ToolError("%s steps[%d] must be {text, expect}" % (where, i))
        text = " ".join(str(step.get("text") or "").split())
        if not text:
            raise ToolError("%s steps[%d] needs text" % (where, i))
        row = {"text": text[:MAX_TEXT]}
        expect = " ".join(str(step.get("expect") or "").split())
        if expect:
            row["expect"] = expect[:MAX_TEXT]
        if step.get("done") is True:
            row["done"] = True
        out.append(row)
    return out


def _step_rows(item: dict) -> List[Dict[str, Any]]:
    """The item's steps as ``{text, expect?, done}`` (an old step without
    ``done`` is not done)."""
    raw = item.get("steps") if isinstance(item.get("steps"), list) else []
    out: List[Dict[str, Any]] = []
    for step in raw:
        if isinstance(step, str):
            step = {"text": step}
        if not isinstance(step, dict) or not step.get("text"):
            continue
        row: Dict[str, Any] = {"text": str(step["text"])}
        if step.get("expect"):
            row["expect"] = str(step["expect"])
        row["done"] = step.get("done") is True
        out.append(row)
    return out


def _brief(item: Any) -> Dict[str, Any]:
    item = item if isinstance(item, dict) else {}
    return {"id": str(item.get("id") or ""), "text": str(item.get("text") or "")}


def _row(item: dict, full: bool = False) -> Dict[str, Any]:
    """A compact list_todos row (``full``: details uncut)."""
    out: Dict[str, Any] = {
        "id": str(item.get("id") or ""),
        "text": str(item.get("text") or ""),
        "done": bool(item.get("done")),
        "kind": str(item.get("kind") or "task"),
        "priority": str(item.get("priority") or "normal"),
    }
    for key in ("session", "due"):
        if item.get(key):
            out[key] = str(item[key])
    details = str(item.get("details") or "")
    if details:
        if full or len(details) <= DETAILS_PREVIEW:
            out["details"] = details
            out["has_more_details"] = False
        else:
            out["details"] = details[:DETAILS_PREVIEW].rstrip() + "…"
            out["has_more_details"] = True
    thread = item.get("thread") if isinstance(item.get("thread"), list) else []
    last = thread[-1] if thread and isinstance(thread[-1], dict) else {}
    if last.get("role") == "you" and last.get("text") and last.get("kind") != "check":
        # Unanswered: the person is waiting on this (answer=… replies).
        out["question"] = str(last["text"])
    check = item.get("check") if isinstance(item.get("check"), dict) else {}
    if check.get("session") and check.get("state"):
        # An agent check: who has it and where it stands.
        out["check"] = {"session": check["session"], "state": check["state"]}
    wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
    if wait.get("on") and wait.get("state"):
        # Waiting on an event: MindFlock checks it then (no need to chase).
        out["wait"] = {
            k: wait[k]
            for k in ("on", "state", "pr_url", "at", "seen", "error")
            if wait.get(k)
        }
    steps = _step_rows(item)
    if steps:
        if full:
            out["steps"] = steps
        else:
            # How far the person got: "2/4" (list_todos(id=…) has them all).
            out["steps_done"] = "%d/%d" % (sum(s["done"] for s in steps), len(steps))
    if full:
        for key in ("source", "link", "created_at", "done_at"):
            if item.get(key):
                out[key] = item[key]
        if thread:
            out["thread"] = [
                {
                    k: m[k]
                    for k in ("role", "text", "at", "from", "amended", "kind")
                    if k in m
                }
                for m in thread
                if isinstance(m, dict)
            ]
    return out


class TodoTools:
    """The three handlers; mixed into ``Toolbox``."""

    # -- helpers ---------------------------------------------------------------- #
    def _todo_items(self) -> tuple:
        """``(items, counts)`` from ``GET /api/todo``."""
        try:
            resp = self.api.get("/api/todo")
        except client.ApiError as err:
            raise self._todo_error(err, "reading the To-do list") from None
        if not isinstance(resp, dict):
            return [], {}
        items = [i for i in resp.get("todos") or [] if isinstance(i, dict)]
        counts = resp.get("counts") if isinstance(resp.get("counts"), dict) else {}
        return items, counts

    def _todo_error(self, err: client.ApiError, what: str) -> ToolError:
        # FastAPI's own 404 (no such route) — not the store's {"error": …}.
        if err.status == 404 and "Not Found" in (err.message or ""):
            return ToolError(
                "%s failed: this MindFlock server has no To-do list (/api/todo); "
                "turn on the To-do extension or upgrade the server" % what
            )
        return ToolError("%s failed: %s" % (what, err.message))

    def _may_update_todo(self, flock: Flock, item: dict) -> None:
        """Refuse an update of an item the caller does not answer for."""
        me = flock.self_title
        if self.policy.scope(me) == "all":
            return
        owner = str(item.get("session") or "")
        if not owner:
            return
        if me and (owner == me or flock.is_descendant(owner, me)):
            return
        check = item.get("check") if isinstance(item.get("check"), dict) else {}
        if me and check.get("session") == me:
            return  # the person handed this to-do to the caller to check
        if not me and self.policy.is_managed(flock, owner):
            return
        raise ToolError(
            "to-do %r belongs to session %r, which is not %s; leave it to that "
            "session — or, when the person asked you for this change, pass "
            "person_asked=true"
            % (
                str(item.get("id") or ""),
                owner,
                "you or one of your descendants" if me else "a session you spawned",
            )
        )

    # -- handlers --------------------------------------------------------------- #
    def add_todo(self, args: dict, ctx: ToolContext) -> dict:
        raws: List[Any] = []
        top = {
            k: args[k]
            for k in (
                "text",
                "details",
                "kind",
                "priority",
                "due",
                "link",
                "steps",
                "branch",
                "pr_url",
                "when",
                "approve",
            )
            if args.get(k) not in (None, "")
        }
        if top:
            raws.append(top)
        extra = args.get("items") or []
        if not isinstance(extra, list):
            raise ToolError("items must be a list of {text, details, ...}")
        raws.extend(extra)
        if not raws:
            raise ToolError(
                "add_todo needs text (one item) or items=[{text, ...}] (several)"
            )
        if len(raws) > MAX_ADD:
            raise ToolError(
                "%d items in one call; the limit is %d: split them"
                % (len(raws), MAX_ADD)
            )
        # Talking to the person, not steering a session: no scope check.
        session = self.flock().self_title
        many = len(raws) > 1
        items = [
            _item_payload(r, "items[%d]" % i if many else "the item", session)
            for i, r in enumerate(raws)
        ]
        body = {"items": items} if many else items[0]
        try:
            resp = self.api.post("/api/todo/items", body)
        except client.ApiError as err:
            raise self._todo_error(err, "add_todo") from None
        resp = resp if isinstance(resp, dict) else {}
        out: Dict[str, Any] = {
            "added": [_brief(i) for i in resp.get("added") or []],
            "updated": [_brief(i) for i in resp.get("updated") or []],
        }
        if session:
            out["session"] = session
        counts = resp.get("counts")
        if isinstance(counts, dict) and counts:
            out["counts"] = counts
        return out

    def list_todos(self, args: dict, ctx: ToolContext) -> dict:
        flock = self.flock()
        me = flock.self_title
        items, counts = self._todo_items()
        want = str(args.get("id") or "").strip()
        if want:
            for item in items:
                if str(item.get("id") or "") == want:
                    return {"todo": _row(item, full=True)}
            raise ToolError(
                "no to-do %r on the list (it may be in the history: checked off "
                "long ago or removed)" % want
            )
        mine_arg = args.get("mine")
        mine = bool(me) if mine_arg is None else bool(mine_arg)
        out: Dict[str, Any] = {}
        if mine and not me:
            mine = False
            out["note"] = "mine needs a session identity; showing everyone's"
        if not args.get("include_done"):
            items = [i for i in items if not i.get("done")]
        if mine:
            items = [i for i in items if str(i.get("session") or "") == me]
        limit = int(args.get("limit") or DEFAULT_LIST_LIMIT)
        out.update(
            {
                "mine": mine,
                "todos": [_row(i) for i in items[:limit]],
                "more": max(0, len(items) - limit),
            }
        )
        if counts:
            out["counts"] = counts
        return out

    def update_todo(self, args: dict, ctx: ToolContext) -> dict:
        todo_id = str(args.get("id") or "").strip()
        if not todo_id:
            raise ToolError("update_todo needs id (from add_todo or list_todos)")
        change: Dict[str, Any] = {}
        if args.get("done") is not None:
            change["done"] = bool(args["done"])
        if args.get("text") is not None:
            text = " ".join(str(args["text"]).split())
            if not text:
                raise ToolError("text must not be empty")
            change["text"] = text
        if args.get("details") is not None:
            change["details"] = str(args["details"]).strip()
        if args.get("priority") is not None:
            priority = str(args["priority"])
            if priority not in PRIORITIES:
                raise ToolError("priority must be one of %s" % ", ".join(PRIORITIES))
            change["priority"] = priority
        if args.get("due") is not None:
            due = str(args["due"]).strip()
            if due and not _DUE_RE.fullmatch(due):
                raise ToolError('due must be "YYYY-MM-DDTHH:MM" (or "" to clear)')
            change["due"] = due
        if args.get("link") is not None:
            change["link"] = str(args["link"]).strip()
        if args.get("steps") is not None:
            # The whole list (the person's ticks start over); [] clears it.
            change["steps"] = _steps(args["steps"], "update_todo")
        answer = str(args.get("answer") or "").strip()
        if len(answer) > MAX_ANSWER:
            raise ToolError(
                "answer is %d characters; the limit is %d — keep it short and "
                "put long steps in details" % (len(answer), MAX_ANSWER)
            )
        remove = bool(args.get("remove"))
        if remove and answer:
            raise ToolError("answer and remove don't go together: answer first")
        if not change and not remove and not answer:
            raise ToolError(
                "nothing to change: pass answer, done, text, details, steps, "
                "priority, due, link or remove"
            )
        flock = self.flock()
        items, _ = self._todo_items()
        item = next((i for i in items if str(i.get("id") or "") == todo_id), None)
        if item is None:
            raise ToolError(
                "no to-do %r on the list (call list_todos for the ids)" % todo_id
            )
        if not args.get("person_asked"):
            self._may_update_todo(flock, item)
        path = "/api/todo/items/" + urllib.parse.quote(todo_id, safe="")
        try:
            if remove:
                self.api.delete(path)
                return {"removed": todo_id, "todo": _row(item)}
            body = dict(change)
            if answer:
                body["answer"] = answer
                if flock.self_title:
                    body["from"] = flock.self_title
            resp = self.api.patch(path, body)
        except client.ApiError as err:
            raise self._todo_error(err, "update_todo(%s)" % todo_id) from None
        todo = resp.get("todo") if isinstance(resp, dict) else None
        out = {"todo": _row(todo if isinstance(todo, dict) else dict(item, **change))}
        if answer:
            out["answered"] = True
        return out
