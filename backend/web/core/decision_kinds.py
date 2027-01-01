"""The asks 0.24 put somewhere other than a card, as decision cards (T-165).

Nothing from 0.24 goes missing (SPEC §12.0): each question it asked in a
strip, an overlay or a map panel is a two-answer card here, on the same
contract and with the same helpers as :mod:`backend.web.core.decisions`
(the ledger rows of SPEC §12.2 in brackets):

* **What MindFlock held back** (``setup``, Waiting on you) [P20]: one card
  per open request of ``core/setup_trust`` (:func:`trust_card`, every kind:
  a project's setup, check or script, an install, an agent, a folder, a
  command), its exact text folded under "What would run". Yes is
  ``POST /api/setup-trust/approve`` with the hash shown, No ``/decline``;
  a route stop parked on a command is this card, with *Skip this stop*.
* **Reached its budget** (``budget``, Waiting on you) [P25]: the session
  spent its cost budget and typing is paused (the row's ``budget.locked``).
  *Raise for 1 hour* raises it (``POST …/budget/raise``); the extras raise it
  for 4 or 24 hours or for good — the 0.24 lock's four buttons; *Leave it
  stopped* takes the card off the list.
* **Wants to edit outside its zone** (``scope``, Waiting on you) [P35]: the
  guard refused an edit outside the green zone (the row's
  ``redzone.scope_requests``, newest first). *Allow this file* is
  ``POST …/red-zones/allow``; *No…* sends the agent the why.
* **The branch moved** (``branch_moved``, Stopped or failing) [DV21]: the
  remote branch has commits this one lacks (the row's ``behind``: a shared
  branch someone pushed to, or a push refused as diverged). *Rebase and
  push* is ``POST …/rebase-remote`` then ``POST …/push-branch`` — outward, so no
  key presses it; *Not now…* takes it off the list until it moves again.
* **The PR's checks failed** (``pr_checks``, Stopped or failing) [P19]: its
  pull request's checks failed on GitHub (the row's ``merge_state.checks``).
  *Please fix it* queues the Fix checks prompt (``POST …/pr-checks/fix``);
  *Leave it* takes it off the list.

MindFlock's helper memory card (``memory``) is built in
:func:`backend.web.core.decisions._helper_card`; its extras (*Allow it*,
*Keep restarting it*) are added there [Q12].

What an answer-only phone may do on each kind is classified in
:data:`backend.web.core.phone_gate.ANSWER_ONLY_CARD_OPS` (every kind here is
named there; ``tests/unit/test_decision_kinds.py`` pins it).

PURE: each builder turns one instance row into a card, or None.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from backend.web.core import decisions as D
from backend.web.core import decisions_extra as X

__all__ = [
    "KINDS",
    "ROW_BUILDERS",
    "branch_moved_card",
    "budget_card",
    "budget_suggestion",
    "pr_checks_card",
    "scope_card",
    "trust_card",
    "unreadable_stop_card",
]

#: The kinds this module builds.
KINDS = ("setup", "budget", "scope", "branch_moved", "pr_checks")


#: The budget raises the 0.24 lock offered: op → (hours, label). ``yes`` is
#: the card's own Yes; the rest are its extras (the Yes's ▾ on the web).
BUDGET_RAISES = (
    ("yes", 1, "Raise for 1 hour"),
    ("raise_4h", 4, "Raise for 4 hours"),
    ("raise_24h", 24, "Raise for 24 hours"),
    ("raise_always", 0, "Raise for good"),
)


def _usd(x: float) -> str:
    return "$%.2f" % float(x or 0.0)


# --------------------------------------------------------------------------- #
# MindFlock holds something back and asks (core.setup_trust)
# --------------------------------------------------------------------------- #
#: What a ``setup`` / ``check`` / ``script`` request wants to run, in the
#: headline ("acme/api wants to run its setup commands").
SETUP_WANTS = {
    "setup": "its setup commands",
    "check": "its check",
    "script": "its script",
}
#: The fold that holds the exact text (always there, openable in full before
#: answering).
TEXT_FOLD = "What would run"
#: The card's head when the exact text changed under the person's eyes (the
#: web and the phone draw it; the server answers 409 ``changed``).
CHANGED_WHILE_SHOWN = "This changed while you looked: read it again"
#: Why a request with no id has no Approve: the folder couldn't be read, so
#: there is no exact text an approval could cover.
NO_TEXT = (
    "MindFlock couldn't read the code in this folder, so there is no exact "
    "text to approve. Skip this stop, or stop the route."
)


def _base(path: str) -> str:
    """The last part of a folder, as a card names it."""
    p = str(path or "").rstrip("/\\")
    return p.replace("\\", "/").rsplit("/", 1)[-1] or p


def _command_of(text: str) -> Tuple[str, int]:
    """The command a ``command`` request names and how many lines it has:
    the text's lines before the line that pins the folder's content."""
    lines = []
    for ln in str(text or "").splitlines():
        if ln.startswith("with exactly this code in the folder") or ln.startswith(
            "run in: "
        ):
            break
        if ln.strip():
            lines.append(ln.strip())
    return (lines[0] if lines else ""), len(lines)


def _session_of(ctx: "D._Ctx", req: dict) -> str:
    """The session the card is about: the request's first, when it is still
    a session here; "" when only a folder waits on it."""
    first = str(req.get("session") or "")
    if first and first in ctx.by_title:
        return first
    for t in req.get("sessions") or []:
        if t in ctx.by_title:
            return str(t)
    return first if first and not first.startswith("path:") else ""


def _parked_route(ctx: "D._Ctx", req: dict) -> Optional[Tuple[str, str]]:
    """``(flight id, stop id)`` of a route stop parked on this request now,
    or None."""
    for r in req.get("routes") or []:
        if not isinstance(r, dict):
            continue
        fid, sid = str(r.get("flight") or ""), str(r.get("step") or "")
        if parked_on(ctx.flights.get(fid), sid) is not None:
            return fid, sid
    return None


def parked_on(flight: Optional[dict], sid: str = "") -> Optional[str]:
    """The request id the current stop of ``flight`` waits on for a
    person's approval (core.flight_driver ``ASK_APPROVAL``), "" when the
    stop waits on one that has no id (its folder couldn't be read), None
    when it doesn't wait on one. ``sid`` set: only when that is the stop."""
    if not isinstance(flight, dict) or flight.get("state") in ("done", "cancelled"):
        return None
    steps = flight.get("steps") or []
    try:
        cur = steps[int(flight.get("cursor") or 0)]
    except (IndexError, TypeError, ValueError):
        return None
    if not isinstance(cur, dict) or (sid and cur.get("id") != sid):
        return None
    ss = (flight.get("step_states") or {}).get(cur.get("id")) or {}
    d = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
    if ss.get("state") != "waiting_you" or d.get("ask") != "approval":
        return None
    return str(d.get("approval") or "")


def trust_card(ctx: "D._Ctx", req: dict) -> Optional[dict]:
    """One open request (``GET /api/setup-trust`` ``pending``) as its card.

    The words say what would happen in plain terms, the server's ``why`` is
    the Look at line, and the exact text is the "What would run" fold. Yes
    carries the id AND the hash of that text (``trust``); the decisions route
    refuses an answer whose hash isn't the one on screen. The Yes is
    ``careful`` (no key presses it), the No is one click (MindFlock's own
    question). A route stop parked on it is this card too: its No stops the
    route and Skip this stop is one of its extras."""
    rid, digest = str(req.get("id") or ""), str(req.get("hash") or "")
    if not rid or not digest:
        return None
    kind = str(req.get("kind") or "setup")
    text = str(req.get("text") or "")
    title = _session_of(ctx, req)
    who = title or "this session"
    repo = str(req.get("repo") or "") or "This project"
    folder = str(req.get("folder") or "")
    place = _base(folder) or repo
    why = str(req.get("why") or "").strip()
    whose = str(req.get("whose") or "").strip()
    route = _parked_route(ctx, req) if kind == "command" else None
    acts: Dict[str, List[dict]] = {
        "yes": [D._post("/api/setup-trust/approve", {"id": rid, "hash": digest})],
        "no": [D._post("/api/setup-trust/decline", {"id": rid})],
    }
    extras: List[dict] = []
    if kind in SETUP_WANTS:
        headline = "%s wants to run %s" % (repo, SETUP_WANTS[kind])
        source = "auto_fix_precommit_hook.py" if kind == "script" else ".mindflock.toml"
        look = why or "From the project's %s. Nothing of it has run." % source
        yes = D._yes(
            "Approve and run",
            "Runs it now; this exact text never asks again for %s" % repo,
        )
        no = D._no(
            "Don't run",
            {
                "setup": "Nothing of it runs; %s goes on without its setup. "
                "A new session of %s asks again" % (who, repo),
                "check": "It doesn't run, so the push gate stays shut for %s. "
                "The next check asks again" % who,
                "script": "It doesn't run; the workspace stays as it is. "
                "The next workspace made with it asks again",
            }[kind],
        )
    elif kind == "install":
        headline = "Install dependencies for %s?" % who
        look = why or "Its dependency files differ from the ones you installed from."
        yes = D._yes(
            "Install",
            "Runs the full install under %s, in %s's folder" % (TEXT_FOLD, who),
        )
        no = D._no(
            "Don't install",
            "Only the safe install stays: no build or install scripts run. "
            "A new session there asks again",
        )
    elif kind == "agent":
        agent = str(req.get("program") or "") or "the agent"
        headline = "Start %s in %s?" % (agent, place)
        look = why or "It follows the settings files found in that folder."
        yes = D._yes(
            "Start",
            "Starts %s; it follows the settings files found there" % agent,
        )
        no = D._no(
            "Don't start",
            "The agent stays unstarted; the folder is kept. It asks again "
            "when the folder's settings files change",
        )
    elif kind == "folder":
        headline = "Is the code in %s yours?" % place
        look = why or "MindFlock can't tell whether you or someone else wrote it."
        yes = D._yes(
            "Yes, it's mine",
            "Agents and installs run there as they do for your own work",
        )
        no = D._no(
            "No",
            "Agents and installs stay off in that folder. The next start "
            "there asks again",
        )
    else:
        command, lines = _command_of(text)
        what = command if lines <= 1 else "%d commands" % lines
        headline = "Run %s in %s?" % (what or "a command", who)
        look = why or "The folder holds code that isn't yours."
        if route:
            fid, sid = route
            spath = "/api/flights/%s/steps/%s" % (D._enc(fid), D._enc(sid))
            acts["skip"] = [
                D._post(spath + "/skip"),
                D._post(
                    "/api/setup-trust/decline", {"id": rid, "session": title or ""}
                ),
            ]
            extras.append({"label": "Skip this stop", "op": "skip"})
            yes = D._yes(
                "Run", "Runs it with exactly the code there now; the route goes on"
            )
            no = D._no(
                "Don't run",
                "Stops the route here; the work and the branch stay. Start "
                "the route again to be asked again",
            )
        else:
            yes = D._yes("Run", "Runs it once, with exactly the code there now")
            no = D._no(
                "Don't run", "Nothing runs; it asks again the next time it is due"
            )
    if whose and whose not in look:
        look = "%s. Its code: %s." % (look.rstrip("."), whose)
    if title:
        acts["open"] = [D._open(title)]
        extras.append({"label": "Open session", "op": "open"})
    row = ctx.by_title.get(title) if title else None
    return D._card(
        ctx,
        "setup",
        "setup:%s@%s" % (rid, digest),
        title,
        D._num(req.get("first_seen")) or D._num((row or {}).get("activity_since")),
        headline,
        "blocked",
        yes=yes,
        no=no,
        acts=acts,
        look_at={"text": look},
        folds=[
            {"id": "text", "title": TEXT_FOLD, "body": text, "exact": True},
            D._details(
                row,
                [
                    ("From", repo),
                    ("Folder", folder),
                    ("Whose code", whose),
                    ("Text hash", digest[:12]),
                ],
            ),
        ],
        extras=extras,
        subject=title or place,
        trust={
            "id": rid,
            "hash": digest,
            "kind": kind,
            "changed_line": CHANGED_WHILE_SHOWN,
        },
        _trust_route=route,
    )


def unreadable_stop_card(ctx: "D._Ctx", flight: dict, why: str = "") -> Optional[dict]:
    """A route stop parked on a command whose folder couldn't be read (its
    request has no id, or it is gone from the store): there is no exact text
    to approve, so the card has no Approve and says why. Skip this stop or
    stop the route."""
    steps = flight.get("steps") or []
    try:
        cur = steps[int(flight.get("cursor") or 0)]
    except (IndexError, TypeError, ValueError):
        return None
    fid, sid = str(flight.get("id") or ""), str(cur.get("id") or "")
    if not fid or not sid:
        return None
    title = str(flight.get("session") or "")
    ss = (flight.get("step_states") or {}).get(sid) or {}
    note = why or str(ss.get("note") or "")
    spath = "/api/flights/%s/steps/%s" % (D._enc(fid), D._enc(sid))
    acts: Dict[str, List[dict]] = {
        "no": [D._post("/api/flights/%s/cancel" % D._enc(fid))],
        "skip": [D._post(spath + "/skip")],
    }
    extras = [{"label": "Skip this stop", "op": "skip"}]
    if title:
        acts["open"] = [D._open(title)]
        extras.append({"label": "Open session", "op": "open"})
    step_title = str(cur.get("title") or cur.get("kind") or "its stop")
    return D._card(
        ctx,
        "setup",
        "setup-unread:%s:%s" % (fid, sid),
        title,
        D._num(ss.get("since")) or D._num(flight.get("updated")),
        "Run the command of %s in %s?" % (step_title, title or "this route"),
        "blocked",
        yes=None,
        no=D._no("Stop the route", "Ends the route here; the work and the branch stay"),
        acts=acts,
        look_at={"text": NO_TEXT},
        folds=[
            ({"id": "why", "title": "Why it waits", "body": note} if note else None),
            D._details(
                ctx.by_title.get(title), [("Route", str(flight.get("plan_name") or ""))]
            ),
        ],
        extras=extras,
        subject=title or str(flight.get("plan_name") or ""),
        trust={"id": "", "hash": "", "kind": "command", "no_approve": NO_TEXT},
    )


def row_requests(rows) -> List[dict]:
    """The open requests the session rows carry (their ``setup`` / ``check``
    status reads ``approval``): the fallback when the store's list couldn't
    be read, and the first sight of one before the list catches up."""
    out: List[dict] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        for which in ("setup", "check"):
            st = row.get(which) if isinstance(row.get(which), dict) else {}
            appr = st.get("approval") if isinstance(st.get("approval"), dict) else None
            if st.get("state") == "approval" and appr and appr.get("id"):
                req = dict(appr)
                if not req.get("session"):
                    req["session"] = str(row.get("title") or "")
                out.append(req)
    return out


# --------------------------------------------------------------------------- #
# Reached its budget
# --------------------------------------------------------------------------- #
def budget_suggestion(cost: float, limit: float) -> float:
    """The new budget a raise sets: the 0.24 lock's suggestion — the next
    half dollar past the spend plus one, and at least a dollar past the old
    limit."""
    return max(
        math.ceil((float(cost) + 1.0) * 2.0) / 2.0, math.ceil(float(limit) + 1.0)
    )


def budget_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """The session spent its budget: typing is paused until it is raised."""
    b = row.get("budget") if isinstance(row.get("budget"), dict) else {}
    if not b.get("locked"):
        return None
    title = str(row.get("title") or "")
    cost, limit = D._num(b.get("cost")), D._num(b.get("limit"))
    new = budget_suggestion(cost, limit)
    path = "/api/instances/%s/budget/raise" % D._enc(title)
    acts: Dict[str, List[dict]] = {
        op: [D._post(path, {"limit": new, "hours": hours})]
        for op, hours, _label in BUDGET_RAISES
    }
    acts["no"] = [D._local("dismiss")]
    acts["open"] = [D._open(title)]
    extras = [{"label": label, "op": op} for op, _hours, label in BUDGET_RAISES[1:]] + [
        {"label": "Open session", "op": "open"}
    ]
    return D._card(
        ctx,
        "budget",
        "budget:%s@%s" % (title, limit),
        title,
        D._num(row.get("activity_since")),
        "Reached its budget: %s of %s. Typing is paused" % (_usd(cost), _usd(limit)),
        "blocked",
        yes=D._yes(
            BUDGET_RAISES[0][2],
            "Its budget goes to %s for an hour; typing works again" % _usd(new),
        ),
        no=D._no(
            "Leave it stopped",
            "The budget stays %s; typing stays paused" % _usd(limit),
        ),
        acts=acts,
        folds=[D._details(row, [("Spent", _usd(cost)), ("Budget", _usd(limit))])],
        extras=extras,
        raise_to=new,
    )


# --------------------------------------------------------------------------- #
# Wants to edit outside its zone
# --------------------------------------------------------------------------- #
def scope_card(ctx: "D._Ctx", row: dict) -> List[dict]:
    """The guard stopped edits outside the green zone: one card a file. One
    card a session reaches the list at a time, so once one is answered
    (allowed, or No… takes it off the list) the next file's comes up."""
    rz = row.get("redzone") if isinstance(row.get("redzone"), dict) else {}
    reqs = [
        r
        for r in rz.get("scope_requests") or []
        if isinstance(r, dict) and r.get("path")
    ]
    return [_scope_card(ctx, row, req, len(reqs) - 1) for req in reqs]


def _scope_card(ctx: "D._Ctx", row: dict, req: dict, more: int) -> dict:
    title = str(row.get("title") or "")
    path = str(req["path"])
    acts: Dict[str, List[dict]] = {
        "yes": [
            D._post("/api/instances/%s/red-zones/allow" % D._enc(title), {"path": path})
        ],
        "no": [
            D._send(
                title,
                "Leave %s alone: it stays outside your zone. %s" % (path, D.NOTE),
            ),
            D._local("dismiss"),
        ],
        "open": [D._open(title)],
        "map": [X._view(X.VIEW_MAP, title)],
    }
    return D._card(
        ctx,
        "scope",
        "scope:%s@%s:%s" % (title, path, req.get("ts") or ""),
        title,
        D._num(req.get("ts")),
        "Wants to edit outside its zone",
        "blocked",
        yes=D._yes("Allow this file", "Adds %s to its zone and tells it so" % path),
        no=D._no("No…", "It stays outside; the agent gets your why", note=True),
        acts=acts,
        look_at={"text": path},
        folds=[
            D._details(
                row,
                [
                    ("Why it was stopped", str(req.get("reason") or "")),
                    (
                        "Also asked",
                        (
                            "%d more file%s" % (more, "" if more == 1 else "s")
                            if more > 0
                            else ""
                        ),
                    ),
                ],
            )
        ],
        extras=[
            {"label": "Show its zones", "op": "map"},
            {"label": "Open session", "op": "open"},
        ],
    )


# --------------------------------------------------------------------------- #
# The branch moved
# --------------------------------------------------------------------------- #
def branch_moved_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """The remote branch has commits this one lacks."""
    behind = int(D._num(row.get("behind")))
    branch = str(row.get("branch") or "")
    if behind <= 0 or not branch:
        return None
    title = str(row.get("title") or "")
    acts: Dict[str, List[dict]] = {
        "yes": [
            D._post(
                "/api/instances/%s/rebase-remote" % D._enc(title), {"remote": "origin"}
            ),
            D._post("/api/instances/%s/push-branch" % D._enc(title)),
        ],
        "no": [
            D._send(title, "Not now: " + D.NOTE, if_note=True),
            D._local("dismiss"),
        ],
        "open": [D._open(title)],
    }
    n = "%d new commit%s" % (behind, "" if behind == 1 else "s")
    return D._card(
        ctx,
        "branch_moved",
        "moved:%s@%s:%d" % (title, branch, behind),
        title,
        D._num(row.get("activity_since")),
        "The branch moved: %s on origin/%s" % (n, branch),
        "trouble",
        yes=D._yes(
            "Rebase and push",
            "Puts its commits on top of origin/%s, then pushes. Never a force-push"
            % branch,
            outward=True,
        ),
        no=D._no(
            "Don't rebase…", "Nothing changes; it asks again when the branch moves"
        ),
        acts=acts,
        folds=[D._details(row, [("Behind", n)])],
        extras=[{"label": "Open session", "op": "open"}],
    )


# --------------------------------------------------------------------------- #
# The PR's checks failed
# --------------------------------------------------------------------------- #
def pr_checks_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """Its pull request's checks failed on GitHub."""
    ms = row.get("merge_state") if isinstance(row.get("merge_state"), dict) else {}
    if ms.get("checks") != "failed" or row.get("pr_merged"):
        return None
    title = str(row.get("title") or "")
    number = ms.get("number") or ""
    since = D._num(row.get("activity_since"))
    # Keyed on the commit the checks ran on: "Leave it" holds until a new
    # push brings new checks, whatever the session does meanwhile.
    head = str(ms.get("head") or "")
    acts: Dict[str, List[dict]] = {
        "yes": [D._post("/api/instances/%s/pr-checks/fix" % D._enc(title))],
        "no": [D._local("dismiss")],
        "open": [D._open(title)],
    }
    pr = ("PR #%s" % number) if number else "Its PR"
    return D._card(
        ctx,
        "pr_checks",
        "prchecks:%s#%s@%s" % (title, number, head),
        title,
        since,
        "%s's checks failed" % pr,
        "trouble",
        yes=D._yes(
            "Please fix it",
            "The agent gets the failed checks and their logs, fixes them and pushes",
        ),
        no=D._no("Leave it", "Off the list; the PR stays as it is"),
        acts=acts,
        look_at={"text": str(ms.get("url") or "")} if ms.get("url") else None,
        folds=[D._details(row, [("Pull request", str(ms.get("url") or ""))])],
        extras=[{"label": "Open session", "op": "open"}],
    )


# --------------------------------------------------------------------------- #
# A sentence that may not have reached the agent (core.send_outcome)
# --------------------------------------------------------------------------- #
def unsent_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """A sentence a person sent that MindFlock could not confirm reached the
    agent, or could not queue: the row's ``queue.unsure`` (a queue item held,
    never typed again by itself) or ``queue.kept`` (in no queue). Send again
    / It arrived (``POST /api/instances/{title}/unsure/{op}``)."""
    q = row.get("queue") if isinstance(row.get("queue"), dict) else {}
    unsure = q.get("unsure") if isinstance(q.get("unsure"), dict) else None
    kept = [k for k in q.get("kept") or () if isinstance(k, dict) and k.get("id")]
    if unsure:
        what, ref = unsure, {"item_id": str(unsure.get("item_id") or "")}
        key = "unsent:%s#%s" % (row.get("title"), ref["item_id"])
    elif kept:
        what, ref = kept[0], {"kept_id": str(kept[0]["id"])}
        key = "unsent:%s#%s" % (row.get("title"), ref["kept_id"])
    else:
        return None
    title = str(row.get("title") or "")
    base = "/api/instances/%s/unsure/" % D._enc(title)
    acts: Dict[str, List[dict]] = {
        "yes": [D._post(base + "again", dict(ref))],
        "no": [D._post(base + "arrived", dict(ref))],
        "open": [D._open(title)],
    }
    text = str(what.get("text") or "")
    labels = {
        str(a.get("op")): str(a.get("label") or "")
        for a in what.get("actions") or ()
        if isinstance(a, dict)
    }
    return D._card(
        ctx,
        "unsent",
        key,
        title,
        D._num(what.get("at")),
        str(what.get("words") or "Sent? MindFlock couldn't confirm it arrived"),
        "blocked",
        yes=D._yes(
            "Send again",
            "MindFlock types it into the agent once more, when it is ready",
        ),
        no=D._no(
            labels.get("arrived") or "It arrived", "Off the list; nothing is typed"
        ),
        acts=acts,
        look_at={"text": D._one_line(text, 400)} if text.strip() else None,
        folds=[D._details(row, [("Message", text[:4000])])],
        extras=[{"label": "Open session", "op": "open"}],
    )


#: The row builders, in the order a session's cards are raised (one card a
#: session reaches the list: the band, then the age, decide which).
ROW_BUILDERS = (
    unsent_card,
    budget_card,
    scope_card,
    branch_moved_card,
    pr_checks_card,
)
