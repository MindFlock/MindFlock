"""The asks 0.24 put somewhere other than a card, as decision cards (T-165).

Nothing from 0.24 goes missing (SPEC §12.0): each question it asked in a
strip, an overlay or a map panel is a two-answer card here, on the same
contract and with the same helpers as :mod:`backend.web.core.decisions`
(the ledger rows of SPEC §12.2 in brackets):

* **Wants to run this project's setup** (``setup``, Waiting on you) [P20]:
  the repository's ``.mindflock.toml`` names commands nobody approved yet
  (the row's ``setup`` or ``check`` status reads ``state: "approval"``).
  *Approve and run* is ``POST /api/setup-trust/approve`` with the hash the
  person read; *Don't run…* is ``/decline`` (an optional note goes to the
  agent).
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
from typing import Dict, List, Optional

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
    "setup_card",
]

#: The kinds this module builds.
KINDS = ("setup", "budget", "scope", "branch_moved", "pr_checks")

#: The headline of a repository's commands waiting for approval, by the
#: request's kind (core.setup_trust ``kind``).
SETUP_WANTS = {
    "setup": "Wants to run this project's setup",
    "check": "Wants to run this project's checks",
    "script": "Wants to run this project's pre-commit script",
}
#: What the commands are, in the effect lines.
_SETUP_WHAT = {
    "setup": "its setup",
    "check": "its checks",
    "script": "its pre-commit script",
}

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
# Wants to run this project's setup
# --------------------------------------------------------------------------- #
def setup_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """The repository's commands wait for the person's approval."""
    title = str(row.get("title") or "")
    req = None
    for which in ("setup", "check"):
        st = row.get(which) if isinstance(row.get(which), dict) else {}
        appr = st.get("approval") if isinstance(st.get("approval"), dict) else None
        if st.get("state") == "approval" and appr and appr.get("id"):
            req = appr
            break
    if req is None:
        return None
    kind = str(req.get("kind") or "setup")
    rid, digest = str(req.get("id") or ""), str(req.get("hash") or "")
    text = str(req.get("text") or "").strip()
    repo = str(req.get("repo") or "") or "this project"
    what = _SETUP_WHAT.get(kind, "its commands")
    acts: Dict[str, List[dict]] = {
        "yes": [D._post("/api/setup-trust/approve", {"id": rid, "hash": digest})],
        "no": [
            D._post("/api/setup-trust/decline", {"id": rid}),
            D._send(
                title,
                "MindFlock did not run the project's %s: %s"
                % (what.replace("its ", ""), D.NOTE),
                if_note=True,
            ),
        ],
        "open": [D._open(title)],
    }
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return D._card(
        ctx,
        "setup",
        "setup:%s@%s" % (rid, digest),
        title,
        D._num(req.get("first_seen")) or D._num(row.get("activity_since")),
        SETUP_WANTS.get(kind, SETUP_WANTS["setup"]),
        "blocked",
        yes=D._yes(
            "Approve and run",
            "Runs %s now; this exact text never asks again in %s" % (what, repo),
        ),
        no=D._no(
            "Don't run…",
            "Nothing of it runs; the session goes on without %s" % what,
        ),
        acts=acts,
        look_at={"text": lines[0] if len(lines) == 1 else "%d commands" % len(lines)},
        folds=[
            (
                {"id": "commands", "title": "What it runs", "body": text}
                if text
                else None
            ),
            D._details(row, [("From", str(req.get("repo") or ""))]),
        ],
        extras=[{"label": "Open session", "op": "open"}],
    )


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


#: The row builders, in the order a session's cards are raised (one card a
#: session reaches the list: the band, then the age, decide which).
ROW_BUILDERS = (setup_card, budget_card, scope_card, branch_moved_card, pr_checks_card)
