"""Which key may press each card's Yes (SPEC §6.3, OD-85, OD-99, T-179).

The server says it, once, for every kind (``decisions.YES_KEYS``): ``plain``
(it stays on this computer: Y), ``outward`` (it sends work out: never plain
Y, Shift+Y on a clean card), ``careful`` (no key at all: a click) or
``by_card`` (the builder decides per card). The client reads ``yes.outward``
and ``yes.careful`` from the card; it keeps no list of its own.

The table is pinned here, so a new kind has to choose: a kind a builder
makes that the table does not name fails
:func:`test_every_kind_a_builder_makes_is_in_the_table`."""

from __future__ import annotations

import re
from pathlib import Path

from backend.web.core import decision_kinds as K
from backend.web.core import decisions as D

NOW = 500_000.0
CORE = Path(D.__file__).parent

#: Every kind, how its Yes is pressed, and what the Yes does (the op is
#: ``yes`` on every kind; a choice has no Yes, its answers are 1-n).
PINNED = {
    # Stay on this computer: Y.
    "permission": "plain",  # runs this one command here
    "choice": "plain",  # no Yes; an answer is a key 1-n
    "question": "plain",  # types "Yes" to the agent
    "stop": "plain",  # marks the stop done; the route goes on
    "verify_stop": "plain",  # marks the stop verified
    "failed_stop": "plain",  # the agent fixes it, the stop runs again
    "plan": "plain",  # starts the workers / the agent's plan
    "scheduled_failure": "plain",  # starts the run again here
    "agent_closed": "plain",  # restarts the agent
    "sign_in": "plain",  # opens the session (or the agent's sign-in window)
    "couldnt_start": "plain",  # starts the agent again here
    "followup": "plain",  # closes the follow-up
    "verify": "plain",  # runs Verify again
    "checks": "plain",  # the agent fixes the failed checks
    "memory": "plain",  # restarts MindFlock's own helper
    "finished": "plain",  # commits here; nothing is pushed
    # Code MindFlock held back (core.setup_trust): a click on the card only.
    "setup": "careful",
    "scope": "plain",  # adds a file to the agent's zone
    "pr_checks": "plain",  # queues the Fix checks prompt
    "overlap": "plain",  # writes down who goes first, merges nothing
    "finish_line": "plain",  # agrees to a project's points; nothing runs
    "home_held": "plain",  # picks where Home's send goes; nothing leaves
    "home_interview": "plain",  # starts the feature with its notes, here
    "home_confirm": "careful",  # Home's agent closes, deletes, merges or pushes
    # Send work out of this computer: never plain Y.
    "ready_for_pr": "outward",  # opens the PR
    "branch_moved": "outward",  # rebases and pushes
    # No key at all.
    "approval": "careful",  # a to-do approval: an agent does it once (publishes)
    "budget": "careful",  # raises the budget: spends money (owner asked)
    "unsent": "careful",  # Send again: may type a sentence that arrived already
    # Per card.
    "review": "by_card",  # outward when it ships push or further; careful when a check failed
    "ship": "by_card",  # outward for push / pr / merge; commit stays here
    "paused": "by_card",  # outward before a Ship (push+) or a Ticket stop
    "team_step": "by_card",  # Push / Open the PR outward; a halted ship's Retry outward; Raise the budget careful
}


def test_the_table_is_the_pinned_one():
    assert D.YES_KEYS == PINNED


def test_raise_for_1_hour_is_careful_in_one_place():
    # Until the owner answers whether spending money may sit under a key.
    assert D.SPENDS_MONEY == "careful"
    assert D.YES_KEYS["budget"] is D.SPENDS_MONEY
    src = (CORE / "decisions.py").read_text()
    assert len(re.findall(r'^# .+\nSPENDS_MONEY = "careful"$', src, re.M)) == 1


def _built_kinds() -> set:
    """Every kind literal a builder passes to ``_card`` (directly, or as
    ``kind`` / ``cardkind`` first)."""
    kinds = set()
    for name in (
        "decisions.py",
        "decisions_extra.py",
        "decision_kinds.py",
        "decisions_start.py",
        "overlap.py",
        "decisions_home.py",
    ):
        src = (CORE / name).read_text()
        kinds |= set(re.findall(r'_card\(\s*ctx,\s*"([a-z_]+)"', src))
        kinds |= set(re.findall(r'_base\(\s*"([a-z_]+)"', src))
        kinds |= set(
            re.findall(r'^\s*(?:(?:card)?kind|KIND) = "([a-z_]+)"$', src, re.M)
        )
    return kinds


def test_every_kind_a_builder_makes_is_in_the_table():
    built = _built_kinds()
    assert len(built) >= 20, built
    assert built - set(D.YES_KEYS) == set(), "name it in decisions.YES_KEYS"
    # And the table names no kind nobody builds.
    assert set(D.YES_KEYS) - built == set()


def test_a_kind_nobody_named_gets_no_key():
    yes = D._yes("Do it", "It does it")
    assert D._yes_keys("brand_new", yes)["careful"] is True


def test_every_kind_of_card_carries_both_flags():
    yes = D._yes("Yes", "It does it")
    for kind, rule in D.YES_KEYS.items():
        got = D._yes_keys(kind, yes)
        assert got["outward"] is (rule == "outward"), kind
        assert got["careful"] is (rule == "careful"), kind
    # A builder's own flags are never taken away.
    assert D._yes_keys("ship", D._yes("Push", "", outward=True))["outward"] is True


def _row(title="api-auth", **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def _only(cards, kind):
    got = [c for c in cards if c["kind"] == kind]
    assert len(got) == 1, [c["kind"] for c in cards]
    return got[0]


def test_raise_for_1_hour_has_no_key():
    row = _row(budget={"cost": 5.2, "limit": 5.0, "locked": True})
    yes = _only(D.build([row], [], now=NOW), "budget")["yes"]
    assert yes["label"] == "Raise for 1 hour"
    assert yes["careful"] is True and yes["outward"] is False
    # The budget card is still built by its own module.
    assert "budget" in K.KINDS


def test_rebase_and_push_is_outward_not_careful():
    row = _row(shared_branch=True, behind=3, branch="feat/x")
    yes = _only(D.build([row], [], now=NOW), "branch_moved")["yes"]
    assert yes["outward"] is True and yes["careful"] is False


def _team(kind, **kw):
    w = {
        "kind": kind,
        "title": "lead",
        "since": NOW - 60,
        "run": {"id": "r1", "task": "t1", "name": "Docs"},
        "reason": "",
        "preview": {},
    }
    w.update(kw)
    return w


def test_a_team_runs_budget_raise_spends_money_so_it_has_no_key():
    w = _team("budget", reason="Docs hit $5.00")
    card = _only(D.build([_row("lead")], [w], now=NOW), "team_step")
    assert card["yes"]["label"] == "Raise the budget"
    assert card["yes"]["careful"] is True


def test_retrying_a_halted_ship_is_outward_other_retries_are_not():
    halted = _only(
        D.build([_row("lead")], [_team("ship_halted")], now=NOW), "team_step"
    )
    assert halted["yes"]["outward"] is True and halted["yes"]["careful"] is False
    stuck = _only(D.build([_row("lead")], [_team("stuck")], now=NOW), "team_step")
    assert stuck["yes"]["outward"] is False and stuck["yes"]["careful"] is False


def test_the_team_runs_one_pr_is_outward():
    w = _team("release", preview={"lane": "pr", "base": "main"})
    card = _only(D.build([_row("lead")], [w], now=NOW), "ready_for_pr")
    assert card["yes"]["label"] == "Open the PR" and card["yes"]["outward"] is True


def _paused(step):
    return {
        "id": "f1",
        "session": "docs",
        "state": "paused",
        "reason": "halt point",
        "plan_name": "Ship",
        "cursor": 1,
        "updated": NOW - 60,
        "steps": [{"id": "s1", "kind": "agent", "title": "Work", "config": {}}, step],
        "step_states": {},
    }


def test_paused_before_a_stop_that_sends_work_out_is_outward():
    def yes(step):
        (card,) = D.build([_row("docs")], [], now=NOW, flights=[_paused(step)])
        assert card["kind"] == "paused"
        return card["yes"]["outward"]

    assert yes({"id": "s2", "kind": "ship", "title": "Push", "config": {"lane": "pr"}})
    # A Ship stop with no lane saved pushes (flights' default).
    assert yes({"id": "s2", "kind": "ship", "title": "Push", "config": {}})
    assert yes({"id": "s2", "kind": "ticket", "title": "Tell the ticket"})
    assert not yes(
        {"id": "s2", "kind": "ship", "title": "Commit", "config": {"lane": "commit"}}
    )
    assert not yes({"id": "s2", "kind": "agent", "title": "Write the tests"})


def test_an_extra_carries_a_key_only_for_the_diff_and_running_a_stop_again():
    # Extras are clicked; the two that show a key are the card's own D for
    # the diff and R on a failed stop. No is N everywhere and never sends
    # work out.
    for name in ("decisions.py", "decisions_extra.py", "decision_kinds.py"):
        src = (CORE / name).read_text()
        for key in re.findall(r'\{"label": [^{}]*"key": "([^"]+)"', src):
            assert key in ("D", "R"), (name, key)


def _failed(step):
    return {
        "id": "f1",
        "session": "docs",
        "state": "halted",
        "reason": "it failed",
        "plan_name": "Ship",
        "cursor": 1,
        "updated": NOW - 60,
        "steps": [{"id": "s1", "kind": "agent", "title": "Work", "config": {}}, step],
        "step_states": {"s2": {"state": "failed", "since": NOW - 60, "detail": {}}},
    }


def test_r_never_runs_a_failed_stop_again_that_sends_work_out():
    def again(step):
        (card,) = D.build([_row("docs")], [], now=NOW, flights=[_failed(step)])
        assert card["kind"] == "failed_stop"
        return next(x for x in card["extras"] if x["op"] == "run_again")

    push = again({"id": "s2", "kind": "ship", "title": "Push", "config": {}})
    assert "key" not in push and push["outward"] is True
    check = again({"id": "s2", "kind": "check", "title": "Run the tests"})
    assert check["key"] == "R" and not check.get("outward")
