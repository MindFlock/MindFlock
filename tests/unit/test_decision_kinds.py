"""The asks 0.24 put somewhere other than a card, as decision cards
(``backend.web.core.decision_kinds``, SPEC §12.2, ticket T-165): a project's
setup waiting for approval, a session at its budget, an edit outside the
zone, the branch moved, the PR's checks failed — and the helper memory
card's 0.24 answers. Each from its 0.24 trigger, each answer through the
endpoint the 0.24 button used."""

from __future__ import annotations

import pytest

from backend.web.core import decision_kinds as K
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import phone_gate as pg
from backend.web.core import red_zone_monitor as rzm

NOW = 500_000.0


def _row(title="api-auth", **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def _one(cards, kind):
    got = [c for c in cards if c["kind"] == kind]
    assert len(got) == 1, [c["kind"] for c in cards]
    return got[0]


def _post(path, body=None):
    return {"method": "POST", "path": path, "json": body or {}, "if_note": False}


# --------------------------------------------------------------------------- #
# Wants to run this project's setup
# --------------------------------------------------------------------------- #
APPROVAL = {
    "id": "r1",
    "repo": "acme/api",
    "kind": "setup",
    "hash": "h" * 64,
    "text": "npm ci\nmake db",
    "first_seen": NOW - 120,
    "sessions": ["api-auth"],
    "summary": "acme/api asks MindFlock to run setup commands you haven't approved",
}


def test_setup_waiting_for_approval_is_a_card_with_approve_and_run():
    row = _row(setup={"state": "approval", "approval": APPROVAL})
    card = _one(D.build([row], [], now=NOW), "setup")
    assert card["headline"] == "acme/api wants to run its setup commands"
    assert card["band"] == "blocked" and card["since"] == NOW - 120
    assert card["session"]["title"] == "api-auth"
    assert card["yes"]["label"] == "Approve and run" and card["yes"]["careful"]
    assert card["no"]["label"] == "Don't run" and not card["no"]["note_required"]
    assert card["look_at"]["text"].startswith("From the project's .mindflock.toml")
    text = next(f for f in card["folds"] if f["id"] == "text")
    assert text["title"] == "What would run" and text["body"] == "npm ci\nmake db"
    assert card["trust"]["id"] == "r1" and card["trust"]["hash"] == "h" * 64
    # The endpoints, with the hash the person was shown.
    assert card["_acts"]["yes"] == [
        _post("/api/setup-trust/approve", {"id": "r1", "hash": "h" * 64})
    ]
    assert card["_acts"]["no"] == [_post("/api/setup-trust/decline", {"id": "r1"})]
    # Approved or declined: the status moves on and the card is gone.
    assert D.build([_row(setup={"state": "running"})], [], now=NOW) == []


def test_a_check_command_waiting_for_approval_says_its_check():
    row = _row(
        check={
            "state": "approval",
            "approval": dict(APPROVAL, kind="check", text="make test"),
        }
    )
    card = _one(D.build([row], [], now=NOW), "setup")
    assert card["headline"] == "acme/api wants to run its check"
    assert "push gate stays shut" in card["no"]["effect"]


# --------------------------------------------------------------------------- #
# Reached its budget
# --------------------------------------------------------------------------- #
def test_a_session_at_its_budget_raises_for_1_4_24_hours_or_for_good():
    row = _row(
        budget={"cost": 5.2, "base": 5.0, "limit": 5.0, "expires": None, "locked": True}
    )
    card = _one(D.build([row], [], now=NOW), "budget")
    assert card["headline"] == "Reached its budget: $5.20 of $5.00. Typing is paused"
    assert card["band"] == "blocked"
    assert card["yes"]["label"] == "Raise for 1 hour"
    assert card["no"]["label"] == "Leave it stopped"
    # MindFlock's own question: no note.
    assert card["no"]["note_required"] is False
    assert [x["label"] for x in card["extras"]] == [
        "Raise for 4 hours",
        "Raise for 24 hours",
        "Raise for good",
        "Open session",
    ]
    path = "/api/instances/api-auth/budget/raise"
    new = K.budget_suggestion(5.2, 5.0)
    assert new == 6.5 and card["raise_to"] == 6.5
    assert card["_acts"]["yes"] == [_post(path, {"limit": 6.5, "hours": 1})]
    assert card["_acts"]["raise_4h"] == [_post(path, {"limit": 6.5, "hours": 4})]
    assert card["_acts"]["raise_24h"] == [_post(path, {"limit": 6.5, "hours": 24})]
    assert card["_acts"]["raise_always"] == [_post(path, {"limit": 6.5, "hours": 0})]
    assert card["_acts"]["no"] == [D._local("dismiss")]
    unlocked = dict(row, budget=dict(row["budget"], locked=False))
    assert D.build([unlocked], [], now=NOW) == []


def test_the_raise_is_past_the_spend_and_past_the_old_limit():
    assert K.budget_suggestion(0.0, 10.0) == 11.0
    assert K.budget_suggestion(12.3, 10.0) == 13.5


# --------------------------------------------------------------------------- #
# Wants to edit outside its zone
# --------------------------------------------------------------------------- #
def test_an_edit_the_green_zone_stopped_is_a_card_with_allow_this_file():
    reqs = [
        {"path": "src/db.py", "ts": NOW - 10, "reason": "outside green"},
        {"path": "README.md", "ts": NOW - 50, "reason": ""},
    ]
    row = _row(
        redzone={
            "zones": 1,
            "breaches": 0,
            "last_block_ts": NOW - 10,
            "guard": "guarded",
            "mode": "green",
            "scope_requests": reqs,
        }
    )
    # One card a file; the session's oldest ask comes first.
    first = _one(D.build([row], [], now=NOW), "scope")
    assert first["look_at"] == {"text": "README.md"}
    # No… takes it off the list (a dismissal), and the next file's card
    # comes up in its place.
    card = _one(D.build([row], [], now=NOW, dismissed=[first["id"]]), "scope")
    assert card["headline"] == "Wants to edit outside its zone"
    assert card["look_at"] == {"text": "src/db.py"}
    assert card["yes"]["label"] == "Allow this file"
    assert card["no"]["label"] == "No…" and card["no"]["note_required"] is True
    assert card["_acts"]["yes"] == [
        _post("/api/instances/api-auth/red-zones/allow", {"path": "src/db.py"})
    ]
    no = card["_acts"]["no"]
    assert no[0]["path"] == "/api/instances/api-auth/revive-send"
    assert "src/db.py" in no[0]["json"]["text"] and D.NOTE in no[0]["json"]["text"]
    assert no[1] == D._local("dismiss")
    assert {"label": "Show its zones", "op": "map"} in card["extras"]
    assert "Also asked: 1 more file" in card["folds"][-1]["body"]


def test_the_monitor_keeps_a_green_deny_until_the_path_is_inside():
    """The zone monitor's side: a green deny becomes a scope request on the
    row's ``redzone``; allowing the file (a green zone covers it) drops it."""
    ss = {"summary": None}
    rzm._note_scope_request(ss, {"path": "src/db.py", "reason": "r"}, NOW - 5, NOW)
    rzm._note_scope_request(ss, {"path": "a.md"}, None, NOW)
    outside = {"green": [{"id": "g", "re": "^src/api/"}], "red": []}

    def verdict(doc, rel, ci=False):
        covered = any(rel.startswith(z["re"][1:]) for z in doc["green"])
        return None if covered else {"kind": "green", "pattern": "x", "zone_id": None}

    real = rzm._verdict
    rzm._verdict = verdict
    try:
        got = rzm._scope_requests(ss, outside, False)
        assert [r["path"] for r in got] == ["a.md", "src/db.py"]
        allowed = {"green": [{"id": "g", "re": "^src/"}], "red": []}
        assert [r["path"] for r in rzm._scope_requests(ss, allowed, False)] == ["a.md"]
        # No green zone any more: nothing to allow.
        assert rzm._scope_requests(ss, {"green": [], "red": []}, False) == []
    finally:
        rzm._verdict = real


# --------------------------------------------------------------------------- #
# The branch moved
# --------------------------------------------------------------------------- #
def test_a_branch_that_moved_offers_rebase_and_push_outward():
    row = _row(shared_branch=True, behind=3, branch="feat/x")
    card = _one(D.build([row], [], now=NOW), "branch_moved")
    assert card["headline"] == "The branch moved: 3 new commits on origin/feat/x"
    assert card["band"] == "trouble"
    # It pushes: outward, so no key presses it.
    assert card["yes"]["label"] == "Rebase and push" and card["yes"]["outward"]
    assert card["no"]["label"] == "Don't rebase…" and not card["no"]["note_required"]
    assert card["_acts"]["yes"] == [
        _post("/api/instances/api-auth/rebase-remote", {"remote": "origin"}),
        _post("/api/instances/api-auth/push-branch"),
    ]
    assert card["_acts"]["no"][0]["if_note"] and card["_acts"]["no"][1] == D._local(
        "dismiss"
    )
    # Caught up: no card. Moved again: a new card (a new id).
    assert D.build([dict(row, behind=0)], [], now=NOW) == []
    again = _one(D.build([dict(row, behind=4)], [], now=NOW), "branch_moved")
    assert again["id"] != card["id"]


# --------------------------------------------------------------------------- #
# The PR's checks failed
# --------------------------------------------------------------------------- #
def test_failed_pr_checks_are_a_card_with_please_fix_it():
    ms = {
        "number": 42,
        "url": "https://github.com/acme/api/pull/42",
        "state": "unstable",
        "mergeable": True,
        "checks": "failed",
        "can_merge": False,
        "blockers": [],
    }
    row = _row(stage="pr_open", merge_state=ms)
    card = _one(D.build([row], [], now=NOW), "pr_checks")
    assert card["headline"] == "PR #42's checks failed"
    assert card["band"] == "trouble"
    assert card["yes"]["label"] == "Please fix it" and card["no"]["label"] == "Leave it"
    assert card["_acts"]["yes"] == [_post("/api/instances/api-auth/pr-checks/fix")]
    assert card["_acts"]["no"] == [D._local("dismiss")]
    passing = dict(row, merge_state=dict(ms, checks="ok"))
    assert D.build([passing], [], now=NOW) == []


def test_leave_it_on_failed_pr_checks_holds_until_a_new_push():
    """Keyed on the commit the checks ran on: the session working (its
    activity changing) does not bring a left card back; a new head does."""
    ms = {"number": 7, "url": "", "checks": "failed", "head": "a" * 40}
    row = _row(stage="pr_open", merge_state=ms)
    card = _one(D.build([row], [], now=NOW), "pr_checks")
    busy = dict(row, activity="running", activity_since=NOW - 5)
    assert D.build([busy], [], now=NOW, dismissed=[card["id"]]) == []
    pushed = dict(row, merge_state=dict(ms, head="b" * 40))
    again = _one(D.build([pushed], [], now=NOW, dismissed=[card["id"]]), "pr_checks")
    assert again["id"] != card["id"]


def test_a_nan_time_never_takes_the_list_down():
    """A NaN or an infinity from the feed or a row: the monitor keeps no
    such time, the cards read 0, and the list is still valid JSON."""
    import json
    import math

    ss = {}
    rzm._note_scope_request(ss, {"path": "a.py"}, float("nan"), NOW)
    rzm._note_scope_request(ss, {"path": "b.py"}, float("inf"), NOW)
    assert all(math.isfinite(r["ts"]) for r in ss["scope_reqs"].values())
    assert D._num(float("nan")) == 0.0 and D._num(float("-inf")) == 0.0
    reqs = [{"path": "a.py", "ts": float("nan"), "reason": ""}]
    rows = [
        _row("one", redzone={"mode": "green", "scope_requests": reqs}),
        _row("two", activity_since=float("nan"), behind=2, shared_branch=True),
    ]
    cards = D.build(rows, [], now=NOW)
    assert sorted(c["kind"] for c in cards) == ["branch_moved", "scope"]
    json.dumps([D.public(c) for c in cards], allow_nan=False)


def test_a_note_never_fills_a_path_an_agent_chose():
    """``{note}`` in an agent's path is shown as written and allowed as
    written; only the note slot that ends the words is filled."""
    path = "src/{note}x.py"
    reqs = [{"path": path, "ts": NOW - 5, "reason": ""}]
    row = _row(redzone={"mode": "green", "scope_requests": reqs})
    card = _one(D.build([row], [], now=NOW), "scope")
    yes = D.fill_note(card["_acts"]["yes"][0], "because")
    assert yes["json"] == {"path": path}
    no = D.fill_note(card["_acts"]["no"][0], "because")
    assert no["json"]["text"] == (
        "Leave src/{note}x.py alone: it stays outside your zone. because"
    )
    # A step with no note slot is left exactly as it was.
    step = _post("/api/x", {"text": "{note} first", "id": "{note}"})
    assert D.fill_note(step, "n") == step


# --------------------------------------------------------------------------- #
# Helper memory: the 0.24 answers
# --------------------------------------------------------------------------- #
def test_the_helper_memory_card_keeps_allow_and_keep_restarting():
    helpers = [
        {
            "key": "helper::shared:aws",
            "id": "shared:aws",
            "kind": "shared",
            "label": "aws MCP server",
            "reason": "aws MCP server holds 2.1 GB; its kind needs 300 MB",
            "since": NOW - 60,
            "actions": [
                "restart_helper",
                "leave_helper",
                "allow_helper",
                "keep_helper",
            ],
            "mb": 2100,
            "budget_mb": 300,
        }
    ]
    waiting = outbox.build(
        [], [], {}, now=NOW, today_start=NOW - 3600, helpers=helpers
    )["groups"]["waiting"]
    card = _one(D.build([], waiting, now=NOW), "memory")
    assert card["yes"]["label"] == "Restart it"
    assert card["no"]["label"] == "Leave it alone" and not card["no"]["note_required"]
    assert card["extras"] == [
        {"label": "Allow it", "op": "allow"},
        {"label": "Keep restarting it", "op": "keep"},
    ]
    assert card["_acts"]["allow"] == [_post("/api/self/allow/shared%3Aaws")]
    assert card["_acts"]["keep"] == [_post("/api/self/keep/shared%3Aaws")]


# --------------------------------------------------------------------------- #
# Every new kind: a glyph, and a line in the phone gate
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", K.KINDS)
def test_every_new_kind_has_a_glyph_and_is_classified_for_an_answer_only_phone(kind):
    assert kind in D.GLYPHS
    assert kind in pg.ANSWER_ONLY_CARD_OPS


def test_an_answer_only_phone_says_no_and_opens_but_changes_nothing_lasting():
    assert not pg.answer_only_card_op("setup", "yes")
    for op in ("no", "open"):
        assert pg.answer_only_card_op("setup", op)
        assert pg.answer_only_card_op("budget", op)
    for op in ("yes", "raise_4h", "raise_24h", "raise_always"):
        assert not pg.answer_only_card_op("budget", op)
    # Conservative until the owner decides: a lasting zone, a push.
    for kind in ("scope", "branch_moved"):
        assert not pg.answer_only_card_op(kind, "yes")
        assert pg.answer_only_card_op(kind, "no") and pg.answer_only_card_op(
            kind, "open"
        )
    assert not pg.answer_only_card_op("scope", "map")
    # The memory allowance is a setting.
    assert pg.answer_only_card_op("memory", "yes") and pg.answer_only_card_op(
        "memory", "no"
    )
    for op in ("allow", "keep"):
        assert not pg.answer_only_card_op("memory", op)
    for kind in ("pr_checks", "permission"):
        assert pg.answer_only_card_op(kind, "yes")


# --------------------------------------------------------------------------- #
# Every step a card can take is a real route of the app
# --------------------------------------------------------------------------- #
def _every_card():
    from tests.unit import test_decisions as TD

    ms = {"number": 7, "url": "u", "checks": "failed", "head": "a" * 40}
    budget = {"cost": 5.2, "base": 5.0, "limit": 5.0, "expires": None, "locked": True}
    rows = [
        _row("setup", setup={"state": "approval", "approval": APPROVAL}),
        _row("budget", budget=budget),
        _row(
            "scope",
            redzone={"mode": "green", "scope_requests": [{"path": "a.py", "ts": NOW}]},
        ),
        _row("moved", behind=1, shared_branch=True),
        _row("checks", stage="pr_open", merge_state=ms),
    ]
    helpers = [
        {
            "key": "helper::shared:aws",
            "id": "shared:aws",
            "kind": "shared",
            "label": "aws MCP server",
            "reason": "it holds too much",
            "since": NOW - 60,
            "actions": [
                "restart_helper",
                "leave_helper",
                "allow_helper",
                "keep_helper",
            ],
            "mb": 2100,
            "budget_mb": 300,
        }
    ]
    waiting = outbox.build(
        [], [], {}, now=NOW, today_start=NOW - 3600, helpers=helpers
    )["groups"]["waiting"]
    from backend.web.core import overlap as OV

    ctx = D._Ctx({}, {}, {}, "friendly", NOW)
    ov = {
        "repo": "r",
        "project": "acme-api",
        "path": "a.py",
        "sessions": ["csv-export", "billing-export"],
        "counts": {},
        "since": NOW,
    }
    return (
        TD._seven() + D.build(rows, waiting, now=NOW) + OV.cards(ctx, [ov], ordered=[])
    )


def test_every_post_a_card_can_make_is_a_route_of_the_app():
    """A step whose path is no route would answer 404 after the steps
    before it ran (a rebase with no push). Every card of every kind built
    here, every op, every POST: the app has that route."""
    from urllib.parse import unquote

    from starlette.routing import Match, Route

    from backend.web import server

    def flat(items, prefix=""):
        # Real routes only: the static files' mount at "/" matches any path.
        # An included router (FastAPI wraps it) is walked for its own.
        for r in items:
            if isinstance(r, Route):
                yield r, prefix
            elif getattr(r, "original_router", None) is not None:
                ctx = getattr(r, "include_context", None)
                yield from flat(
                    r.original_router.routes,
                    prefix + (getattr(ctx, "prefix", "") or ""),
                )
            elif getattr(r, "routes", None) and not getattr(r, "path", ""):
                yield from flat(r.routes, prefix)

    pairs = list(flat(server.app.router.routes))
    assert all(p == "" for _r, p in pairs)  # no prefixed router to strip
    routes = [r for r, _p in pairs]
    assert any(r.path == "/api/unattended/{key:path}/dismiss" for r in routes)
    gone = {"type": "http", "path": "/api/instances/x/push", "method": "POST"}
    assert not any(r.matches(gone)[0] == Match.FULL for r in routes)
    cards = _every_card()
    kinds = {c["kind"] for c in cards}
    assert set(K.KINDS) | {"memory", "overlap"} <= kinds, kinds
    checked = 0
    for card in cards:
        for op, calls in (card.get("_acts") or {}).items():
            for call in calls:
                if call["method"] not in ("POST", "GET", "APPROVE"):
                    continue
                if call["method"] == "APPROVE":
                    continue  # built by the route itself from /api/todo
                path = unquote(call["path"].partition("?")[0])
                scope = {"type": "http", "path": path, "method": call["method"]}
                assert any(r.matches(scope)[0] == Match.FULL for r in routes), (
                    card["kind"],
                    op,
                    call["path"],
                )
                checked += 1
    assert checked > 20
