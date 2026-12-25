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
    assert card["headline"] == "Wants to run this project's setup"
    assert card["band"] == "blocked" and card["since"] == NOW - 120
    assert card["yes"]["label"] == "Approve and run"
    assert card["no"]["label"] == "Don't run…" and not card["no"]["note_required"]
    assert card["look_at"] == {"text": "2 commands"}
    assert {
        "id": "commands",
        "title": "What it runs",
        "body": "npm ci\nmake db",
    } in card["folds"]
    # The 0.24 buttons' endpoints, with the hash the person was shown.
    assert card["_acts"]["yes"] == [
        _post("/api/setup-trust/approve", {"id": "r1", "hash": "h" * 64})
    ]
    no = card["_acts"]["no"]
    assert no[0] == _post("/api/setup-trust/decline", {"id": "r1"})
    assert no[1]["path"] == "/api/instances/api-auth/revive-send" and no[1]["if_note"]
    # Approved or declined: the status moves on and the card is gone.
    assert D.build([_row(setup={"state": "running"})], [], now=NOW) == []


def test_a_check_command_waiting_for_approval_says_checks():
    row = _row(
        check={
            "state": "approval",
            "approval": dict(APPROVAL, kind="check", text="make test"),
        }
    )
    card = _one(D.build([row], [], now=NOW), "setup")
    assert card["headline"] == "Wants to run this project's checks"
    assert card["look_at"] == {"text": "make test"}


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
    card = _one(D.build([row], [], now=NOW), "scope")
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
    assert card["no"]["label"] == "Not now…" and not card["no"]["note_required"]
    assert card["_acts"]["yes"] == [
        _post("/api/instances/api-auth/rebase-remote", {"remote": "origin"}),
        _post("/api/instances/api-auth/push"),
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


def test_an_answer_only_phone_declines_setup_and_budget_and_answers_the_rest():
    assert not pg.answer_only_card_op("setup", "yes")
    assert pg.answer_only_card_op("setup", "no")
    for op in ("yes", "raise_4h", "raise_24h", "raise_always"):
        assert not pg.answer_only_card_op("budget", op)
    assert pg.answer_only_card_op("budget", "no")
    for kind in ("scope", "branch_moved", "pr_checks", "memory", "permission"):
        assert pg.answer_only_card_op(kind, "yes")
