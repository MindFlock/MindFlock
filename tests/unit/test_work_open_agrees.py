"""Every place that speaks about a piece of work says the same true thing
(judge 10, daily 1): whenever ``GET /api/work-open`` says a piece of work
waits for the person (stage ``you`` or ``failed``) there is exactly one card
for it in ``GET /api/decisions``; and a failed live check reads "Live check
failed" on its card and its row, never "Verify failed".

The rows are what the server publishes for a session whose live check ran
in it (seen in the scratch app, scenario really-done-trip): its ``verify``
is the live check's own plan, failed."""

from __future__ import annotations

import time

import pytest

from backend import words as W
from backend.config import settings as settings_mod
from backend.web.core import decisions as D
from backend.web.core import work_open as wo
from backend.web.core import work_open_cards as cards_mod

NOW = float(int(time.time()))
TITLE = "trip-export"
LID = "211795c126464364ad76c38a0fe32345"


@pytest.fixture(autouse=True)
def _clean():
    settings_mod.invalidate()
    yield
    settings_mod.invalidate()


VERIFY_FAILED = {
    "state": "failed",
    "plan": TITLE,
    "steps": {"total": 2, "agent_done": 2, "human": 0},
    "human_steps": [],
    "failed_steps": [
        {
            "id": "s1",
            "text": "GET https://api.acme.test/audit.csv",
            "note": "The endpoint answered 500: KeyError 'actor' in audit_csv",
        }
    ],
    "detail": "1 step failed: GET https://api.acme.test/audit.csv.",
    "at": NOW - 30,
    "progress_at": NOW - 30,
    "current": None,
    "queued": False,
}


def _row(**more) -> dict:
    out = {
        "title": TITLE,
        "lineage_id": LID,
        "repo": "acme-api",
        "branch": "crustacean/" + TITLE,
        "program": "claude",
        "provider": "claude",
        "status": "running",
        "started": True,
        "git_repo": True,
        "activity": "idle",
        "activity_since": NOW - 600,
        "verify": dict(VERIFY_FAILED),
        "pr_merged": False,
    }
    out.update(more)
    return out


def _item(**more) -> None:
    item = {
        "id": LID,
        "title": TITLE,
        "task": "Add a CSV export of the audit log",
        "repo": "acme-api",
        "project": "acme-api",
        "slug": "acme-api",
        "branch": "crustacean/" + TITLE,
        "created_at": NOW - 3600,
        "merged_at": NOW - 300,
        "has_work": True,
        "session_open": True,
        "head_sha": "a" * 40,
        "deploy": {"seen_at": NOW - 290},
        "check": {
            "plan": TITLE,
            "state": "failed",
            "detail": "1 step failed: GET https://api.acme.test/audit.csv.",
            "evidence": "Failed: GET https://api.acme.test/audit.csv. 500",
            "at": NOW - 20,
            "started_at": NOW - 200,
            "asked_at": NOW - 200,  # checked whatever the project's set-up
            "session": TITLE,
            "in_session": True,
        },
        "answer": {},
    }
    item.update(more)
    wo.mutate(lambda d: d["items"].__setitem__(LID, item))


def _server_rows(rows):
    """The rows as the server publishes them: ``work`` and the live mark
    stamped by the overlay."""
    return wo.overlay([dict(r) for r in rows])


def _cards(rows, reviews=()):
    rows = _server_rows(rows)
    got = D.build(
        rows,
        [],
        now=NOW,
        reviews=list(reviews),
        cards_in=cards_mod.cards(NOW, rows=rows),
        narrow=cards_mod.one_card_per_work,
    )
    # The project's own question (nothing set up here) is about no work.
    return [c for c in got if c["kind"] != cards_mod.KIND_PROJECT]


def _for_item(cards, item):
    out = []
    for c in cards:
        sess = c.get("session") or {}
        if (
            (c.get("work") or {}).get("id") == item["id"]
            or sess.get("lineage_id") == item["id"]
            or sess.get("title") == item["title"]
        ):
            out.append(c)
    return out


def _agree(rows, reviews=()):
    """The invariant: one card per waiting item, no live card otherwise.
    Returns the listing and the cards."""
    listed = wo.listing(rows=_server_rows(rows), now=NOW)
    cards = _cards(rows, reviews)
    for item in listed["items"]:
        mine = _for_item(cards, item)
        if item["stage"] in ("you", "failed"):
            assert len(mine) == 1, (item["stage"], item["line"], cards)
        else:
            assert not [c for c in mine if c["kind"] == "live_check"], item
    return listed, cards


def _review():
    return {
        "id": "c_trip",
        "session": TITLE,
        "title": "Add CSV export of audit log",
        "branch": "crustacean/" + TITLE,
        "base": "main",
        "diff": {"files": 2, "added": 10, "removed": 0},
        "finished_at": NOW - 900,
        "summary": "GET /audit.csv",
        "claims": [],
        "steps": [],
        "verdict": {"state": "open"},
        "closed": None,
        "live": True,
    }


# --------------------------------------------------------------------------- #
# The reviewer's moment: a failed live check, before Send it back
# --------------------------------------------------------------------------- #
def test_a_failed_live_check_is_one_card_first_in_needs_you():
    _item()
    listed, cards = _agree([_row()])
    assert listed["items"][0]["stage"] == "failed"
    (card,) = cards
    assert card["kind"] == "live_check" and card["band"] == "trouble"
    assert card["line"] == {"state": "failed", "word": "Live check failed"}
    assert "Verify" not in card["headline"]


def test_its_row_says_live_check_failed_never_verify_failed():
    _item()
    (row,) = _server_rows([_row()])
    assert row["verify"]["live"] is True
    said = W.row_status(row)
    assert said["state"] == "failed"
    assert said["line"].startswith("Live check failed")
    assert "Verify" not in said["line"]


def test_a_branch_verify_before_the_merge_keeps_its_own_words():
    """Not the live check's plan: the row's Verify speaks as before."""
    _item(merged_at=0.0, check={}, deploy={})
    (row,) = _server_rows([_row()])
    assert not row["verify"].get("live")
    assert W.row_status(row)["line"] == "Verify failed"


# --------------------------------------------------------------------------- #
# After Send it back, and every other stage
# --------------------------------------------------------------------------- #
def test_send_it_back_pressed_is_sent_back_with_no_card_not_verify_failed():
    _item(answer={"op": "wrong", "how": "send_back", "saw": "500", "at": NOW - 5})
    listed, cards = _agree([_row()])
    item = listed["items"][0]
    assert item["stage"] == "building" and item["line"].startswith("Sent back")
    assert not _for_item(cards, item)


def test_sent_back_and_handed_over_then_idle_with_nothing_new_comes_back():
    """SPEC 6.10: it returns to the person when the agent finished without a
    fix, also while the row still carries the failed live check."""
    _item(
        answer={
            "op": "wrong",
            "how": "send_back",
            "saw": "500",
            "at": NOW - 200,
            "sent": True,
            "sent_at": NOW - 200,
            "sent_head": "a" * 40,
        }
    )
    listed, cards = _agree([_row(activity_since=NOW - 100)])
    item = listed["items"][0]
    assert (item["stage"], item["line"]) == (
        "you",
        "trip-export answered without a fix",
    )
    (card,) = _for_item(cards, item)
    assert card["kind"] == "live_check"


def test_sent_back_while_the_row_keeps_its_review_from_before_the_merge():
    """Seen in the scratch app: merged by hand without answering the review,
    then the failed live check sent back. The row still had ready_to_check,
    which Needs you drops for merged work, so the list said "you · Ready to
    review" with no card at all."""
    answer = {
        "op": "wrong",
        "how": "send_back",
        "saw": "500",
        "at": NOW - 10,
        "sent": True,
        "sent_at": NOW - 10,
        "sent_head": "a" * 40,
        "told": "sent",
    }
    _item(answer=answer)
    review = {"card": "rv_trip", "since": NOW - 400}  # before merged_at
    listed, cards = _agree([_row(activity_since=NOW - 3, ready_to_check=review)])
    item = listed["items"][0]
    assert item["stage"] == "building" and item["line"].startswith("Sent back")
    assert "Ready to review" not in item["line"] and not cards
    # Idle with nothing new for a while: back to you, with its one card.
    _item(answer=dict(answer, sent_at=NOW - 200, at=NOW - 200))
    listed, cards = _agree(
        [_row(activity_since=NOW - 100, ready_to_check=review)], reviews=[_review()]
    )
    item = listed["items"][0]
    assert item["stage"] == "you" and "Ready to review" not in item["line"]
    (card,) = _for_item(cards, item)
    assert card["kind"] == "live_check"


def test_sent_back_while_its_agent_works_is_being_fixed_with_no_card():
    _item(
        answer={
            "op": "wrong",
            "saw": "500",
            "at": NOW - 200,
            "sent": True,
            "sent_at": NOW - 200,
            "sent_head": "a" * 40,
        }
    )
    listed, cards = _agree([_row(activity="working", activity_since=NOW - 100)])
    assert listed["items"][0]["line"].startswith("Being fixed")
    assert not cards


@pytest.mark.parametrize(
    "check,deploy,stage",
    [
        ({"plan": TITLE, "state": "needs_you", "at": NOW - 5}, None, "you"),
        ({"plan": TITLE, "state": "unchecked", "detail": "no reach"}, None, "you"),
        ({"plan": TITLE, "state": "running", "started_at": NOW - 9}, None, "checking"),
        ({}, {"failed": "the workflow failed", "at": NOW - 9}, "failed"),
        ({}, {}, "deploy"),
        ({"plan": TITLE, "state": "passed", "at": NOW - 5}, None, "done"),
    ],
)
def test_every_merged_stage_has_one_card_exactly_when_it_waits(check, deploy, stage):
    more = {"check": dict(check, asked_at=NOW - 200)}
    if deploy is not None:
        more["deploy"] = deploy
    _item(**more)
    verify = dict(VERIFY_FAILED, state=check.get("state") or "failed")
    listed = wo.listing(
        rows=_server_rows([_row(verify=verify)]), now=NOW, with_done=True
    )
    assert listed["items"][0]["stage"] == stage
    _agree([_row(verify=verify)])


def test_a_note_that_cant_go_and_a_closed_pr_are_cards():
    _item(answer={"op": "wrong", "note": "x", "at": NOW - 9, "stuck": "gone"})
    _agree([_row()])
    _item(merged_at=0.0, check={}, deploy={}, pr_state="closed", pr_url="u")
    listed, _cards_ = _agree([_row(verify=None)])
    assert listed["items"][0]["stage"] == "you"


def test_ready_to_review_not_merged_is_its_review_card():
    _item(merged_at=0.0, check={}, deploy={})
    row = _row(verify=None, ready_to_check={"card": "c_trip"})
    listed, cards = _agree([row], reviews=[_review()])
    assert listed["items"][0]["stage"] == "you"
    (card,) = cards
    assert card["kind"] == "review"


def test_build_keeps_the_live_card_when_the_rows_verify_card_is_older():
    """The cause: one card per session was kept BEFORE the cards another
    card speaks for were dropped, so the row's older Verify card won the
    session's place and then went, leaving none."""
    _item()
    rows = [_row()]  # NOT overlaid: the row's own Verify card is built
    live = [c for c in cards_mod.cards(NOW, rows=rows) if c["kind"] == "live_check"]
    assert len(live) == 1
    without = D.build(rows, [], now=NOW, cards_in=live)
    assert [c["kind"] for c in without] == ["verify"]  # the row's own, older
    got = D.build(rows, [], now=NOW, cards_in=live, narrow=cards_mod.one_card_per_work)
    assert [c["kind"] for c in got] == ["live_check"]


def test_the_finished_live_check_is_announced_live_not_on_the_branch(monkeypatch):
    """The bottom bar said "trip-export checked on the branch — 1 behavior
    failed" for the live check after the merge: the plan had not noticed the
    merge, so the run was marked before-merge."""
    from backend.web.core import events as ev
    from backend.web.core import test_plans_driver as tpd

    said = []
    monkeypatch.setattr(ev.BUS, "emit", lambda name, **kw: said.append((name, kw)))
    plan = {
        "id": TITLE,
        "title": TITLE,
        "steps": [{"id": "s1", "text": "GET /audit.csv", "actor": "agent"}],
        "runs": [
            {
                "prelive": True,  # what start_run stamps while merged_at is 0
                "where": "live",  # open work's live check
                "outcome": "failed",
                "results": {"s1": {"result": "fail", "note": "500"}},
            }
        ],
    }
    tpd._announce_test_plan_checked(plan)
    name, kw = said[-1]
    assert name == "session.test_plan_checked" and kw["new"] == "failed"
    assert kw["data"]["live"] is True and kw["data"]["before_merge"] is False
    plan["runs"][0]["where"] = ""  # a check of the branch stays one
    tpd._announce_test_plan_checked(plan)
    assert said[-1][1]["data"]["before_merge"] is True
    assert said[-1][1]["data"]["live"] is False


# --------------------------------------------------------------------------- #
# Sent back to an agent that sits idle with nothing new (judge 10, daily 8)
# --------------------------------------------------------------------------- #
def _sent(t, **more):
    _item(
        answer=dict(
            {
                "op": "wrong",
                "how": "send_back",
                "saw": "500",
                "at": t,
                "sent": True,
                "sent_at": t,
                "sent_head": "a" * 40,
                "told": "sent",
                "reopened": False,
                "worked_at": 0.0,
                "finished_at": 0.0,
            },
            **more,
        )
    )


def _sync_at(t, since, activity="idle"):
    from backend.web.core import work_open_driver as drv

    drv.sync(
        [_row(activity=activity, activity_since=since)],
        t,
        roots={},
        heads={TITLE: ("", "a" * 40)},
        signals={TITLE: {"own": 0, "dirty": False, "base": "main"}},
        closed={},
        dirty_of={},
        owns={},
    )


def test_a_short_turn_no_pass_saw_then_idle_with_nothing_new_comes_back():
    """Seen in the scratch app: the agent took the note and was idle again
    ten seconds later; no pass saw it working and its idle began inside the
    settle window, so the work said "Sent back" for good."""
    t = NOW - 300
    _sent(t)
    _sync_at(t + 30, since=t + 10)  # idle again ten seconds after the note
    assert not wo.get(LID)["answer"]["finished_at"]
    got = wo.decide(wo.get(LID), {"kind": "runs"}, _row(activity_since=t + 10), t + 30)
    assert got["stage"] == "building" and got["line"].startswith("Sent back")
    _sync_at(t + 10 + wo.ANSWER_IDLE_S + 1, since=t + 10)  # a minute idle since
    item = wo.get(LID)
    assert item["answer"]["finished_at"]
    got = wo.decide(item, {"kind": "runs"}, _row(activity_since=t + 10), NOW)
    assert (got["stage"], got["code"]) == ("you", "no_fix")
    _agree([_row(activity_since=t + 10)])


def test_an_agent_that_never_reacted_or_a_reopened_session_keeps_waiting():
    t = NOW - 300
    _sent(t)
    _sync_at(t + 200, since=t - 50)  # idle since before the note: not a turn
    assert not wo.get(LID)["answer"]["finished_at"]
    _sent(t, reopened=True)  # reopened for the note: its start is no answer
    _sync_at(t + 200, since=t + 5)
    assert not wo.get(LID)["answer"]["finished_at"]


def test_being_fixed_while_the_live_check_reruns_is_not_its_agent_working():
    """The row's live check re-running in the session (verify "verifying")
    read as its agent working: "Being fixed" stayed while the agent sat
    idle."""
    t = NOW - 300
    _sent(t)
    verifying = dict(VERIFY_FAILED, state="verifying")
    row = _row(verify=verifying, activity_since=t + 40)
    got = wo.decide(wo.get(LID), {"kind": "runs"}, row, NOW)
    assert not got["line"].startswith("Being fixed")
    assert (got["stage"], got["code"]) == ("you", "no_fix")


# --------------------------------------------------------------------------- #
# One fact for merged; a PR that failed to open (judge 10, daily 7 and 8)
# --------------------------------------------------------------------------- #
def test_merged_is_the_works_fact_on_the_row_and_the_card():
    not_merged = {
        "id": LID,
        "stage": "building",
        "line": "Not merged yet",
        "merged": False,
    }
    row = _row(
        verify=None, pr_merged=True, work=not_merged, pr_url="https://x/pull/312"
    )
    assert D.merged(row) is False
    assert W.row_status(row)["state"] != "landed"
    done = dict(not_merged, stage="done", line="Merged", merged=True)
    assert D.merged(dict(row, pr_merged=False, work=done)) is True
    assert W.row_status(dict(row, pr_merged=False, work=done))["state"] == "landed"
    assert D.merged(_row(verify=None, pr_merged=True, work=None)) is True


def test_a_pr_that_failed_to_open_says_so_not_ready_to_review():
    _item(merged_at=0.0, check={}, deploy={})
    row = _row(
        verify=None,
        stage="pushed",
        ready_to_check={"card": "c_trip"},
        autopilot={
            "depth": "pr",
            "state": "halted",
            "step": "push",
            "reason": "gh isn't installed",
            "at": NOW - 60,
        },
    )
    got = wo.decide(wo.get(LID), {}, row, NOW)
    assert (got["stage"], got["line"]) == ("you", "PR didn't open")
    assert got["why"] == "Pushed, but couldn't open the PR: gh isn't installed"
    # One rule with the card's headline: the PR route's lead-in is left out.
    row["autopilot"]["reason"] = "failed to open a pull request: gh isn't installed"
    again = wo.decide(wo.get(LID), {}, row, NOW)
    assert again["why"] == "Pushed, but couldn't open the PR: gh isn't installed"
    listed = wo.listing(rows=_server_rows([row]), now=NOW)
    assert listed["items"][0]["line"] == "PR didn't open"


# --------------------------------------------------------------------------- #
# Open card opens that work's card (judge 10, newcomer 4)
# --------------------------------------------------------------------------- #
def test_each_waiting_item_names_its_own_card_also_when_its_session_is_closed():
    _item(
        session_open=False,
        check={"plan": TITLE, "state": "needs_you", "at": NOW - 5, "asked_at": NOW - 9},
    )
    listed = wo.listing(rows=[], now=NOW)
    (item,) = listed["items"]
    assert item["stage"] == "you" and not item["session_open"]
    cards = _cards([])
    (card,) = _for_item(cards, item)
    assert card["session"] is None  # a closed session's card: by name, not found
    assert item["card_id"] == card["id"]
    # Work on its way has no card of its own.
    _item(
        check={
            "plan": TITLE,
            "state": "running",
            "started_at": NOW - 9,
            "asked_at": NOW - 9,
        }
    )
    (item,) = wo.listing(rows=[], now=NOW)["items"]
    assert item["stage"] == "checking" and item["card_id"] == ""


# --------------------------------------------------------------------------- #
# Set aside work can come back after its Undo is gone (judge 10, newcomer 5)
# --------------------------------------------------------------------------- #
def test_set_aside_work_is_listed_apart_newest_first_with_reopen():
    _item()
    wo.act(LID, "set_aside", now=NOW)
    listed = wo.listing(rows=[], now=NOW + 3600)
    assert [i["id"] for i in listed["items"]] == []
    (aside,) = listed["set_aside"]
    assert aside["id"] == LID and aside["stage"] == "done"
    assert aside["actions"][0] == "reopen" and aside["set_aside_at"] == NOW
    wo.act(LID, "reopen", now=NOW + 3601)
    listed = wo.listing(rows=[], now=NOW + 3602)
    assert listed["set_aside"] == [] and [i["id"] for i in listed["items"]] == [LID]


def test_work_said_to_work_is_not_in_the_set_aside_fold():
    _item(merged_at=NOW - 60, check={"plan": TITLE, "state": "needs_you", "at": NOW})
    wo.act(LID, "works", now=NOW)
    assert wo.listing(rows=[], now=NOW + 1)["set_aside"] == []


# --------------------------------------------------------------------------- #
# Failed work with nowhere to go offers Set it aside (judge 10, newcomer 9)
# --------------------------------------------------------------------------- #
def _stuck(root: str) -> dict:
    _item(
        session_open=False,
        repo_root=root,
        answer={
            "op": "wrong",
            "note": "The CSV is empty",
            "at": NOW - 60,
            "sent": False,
            "stuck": "its session can't be reopened, and its repository is "
            "not on this computer any more",
        },
    )
    listed = wo.listing(rows=[], now=NOW)
    (item,) = listed["items"]
    (card,) = _for_item(_cards([]), item)
    return {"item": item, "card": card}


def test_a_stuck_note_whose_repository_is_gone_offers_set_it_aside(tmp_path):
    got = _stuck(str(tmp_path / "deleted-clone"))
    card, item = got["card"], got["item"]
    assert card["headline"] == "Couldn't give your note to %s" % TITLE
    assert card["yes"]["label"] == "Set it aside"
    assert card["_acts"]["yes"][0]["path"].endswith("/set_aside")
    labels = [x["label"] for x in card["extras"]]
    assert "Try again" not in labels and labels.count("Set it aside") == 0
    assert "resend" not in item["actions"] and "set_aside" in item["actions"]
    # "It works" is a quiet answer, never the No (drawn with a cross).
    assert card["no"] is None and labels[0] == "It works"


def test_a_stuck_note_whose_repository_is_here_can_be_tried_again(tmp_path):
    got = _stuck(str(tmp_path))
    assert got["card"]["yes"]["label"] == "Try again"
    assert "resend" in got["item"]["actions"]
    assert got["card"]["no"] is None
    assert [x["label"] for x in got["card"]["extras"]] == ["It works", "Set it aside"]


# --------------------------------------------------------------------------- #
# A work toast says what happened, with the name (judge 10, newcomer 11)
# --------------------------------------------------------------------------- #
def test_each_action_says_what_it_did_with_the_name():
    item = {"title": "mac-mini::rate-limits", "branch": "x/rate-limits"}
    assert wo.said_line("set_aside", item) == "Set aside: rate-limits"
    assert wo.said_line("works", item) == "rate-limits is done: you said it works"
    assert wo.said_line("check_now", item) == "Checking rate-limits live now"
    assert wo.said_line("send_back", item) == (
        "Sent back to rate-limits with what the check saw"
    )
    assert wo.said_line("send_back", item, "The CSV is empty") == (
        "Sent back to rate-limits: The CSV is empty"
    )
    for action in wo.ACTIONS:
        said = wo.said_line(action, item)
        assert "rate-limits" in said and "..." not in said and "…" not in said


def test_a_cards_answer_carries_what_the_work_action_said(monkeypatch):
    """POST /api/decisions/<id>/<op> runs the card's calls; open work's
    action answers with `said`, and the card's answer passes it on, so the
    web's toast prints it rather than the button's words."""
    import asyncio

    from backend.web.core import needs_you
    from backend.web.routes import decisions as routes

    async def call(request, method, path, body):
        return 200, {"ok": True, "item": {}, "said": "Set aside: rate-limits"}

    monkeypatch.setattr(routes, "_call", call)
    monkeypatch.setattr(needs_you, "record_card", lambda *a, **k: None)
    card = {"id": "live_check-1", "kind": "live_check"}
    calls = [{"method": "POST", "path": "/api/work-open/L/set_aside", "json": {}}]
    request = type("Req", (), {"scope": {}})()
    status, out = asyncio.run(
        routes._run(
            request, card, "live_check-1", "set_aside", calls, "", "Ends it", {}
        )
    )
    assert status == 200
    assert out["said"] == "Set aside: rate-limits" and out["effect"] == "Ends it"


def test_the_work_action_route_answers_with_said(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.core import auth, guests
    from backend.web.routes import work_open as routes

    async def yes(scope):
        return True

    async def nothing(item_id, action):
        return {}

    monkeypatch.setattr(guests, "scope_guest", lambda req: None)
    monkeypatch.setattr(auth, "may_configure", yes)
    monkeypatch.setattr(routes, "_deliver", nothing)
    app = FastAPI()
    app.include_router(routes.router)
    _item()
    r = TestClient(app).post("/api/work-open/%s/set_aside" % LID, json={})
    assert r.status_code == 200, r.text
    assert r.json()["said"] == "Set aside: %s" % TITLE


@pytest.mark.parametrize(
    "delivered,status,said",
    [
        ({"told": "sent"}, 200, "Sent back to %s with what the check saw"),
        (
            {"stuck": "its repository is gone, and no new session could start"},
            409,
            "Couldn't give the note to %s: its repository is gone, and no new "
            "session could start",
        ),
        (
            {"told": "", "reason": "its agent is busy"},
            200,
            "Your note for %s waits: its agent is busy. It is tried again soon",
        ),
        (
            {"carried_to": "rate-limits-fix", "told": "new_session"},
            200,
            "%s is closed: a new session, rate-limits-fix, takes your note",
        ),
    ],
)
def test_send_it_back_says_what_happened_to_the_note(
    monkeypatch, delivered, status, said
):
    """Judge 11, finding 5: "Send it back ✓" showed when the note could not be
    given (the repository was gone). A tick only for what worked: a note
    that can't go is a 409 with why, one that waits says so."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.core import auth, guests
    from backend.web.routes import work_open as routes

    async def yes(scope):
        return True

    async def deliver(item_id, action):
        return dict(delivered)

    monkeypatch.setattr(guests, "scope_guest", lambda req: None)
    monkeypatch.setattr(auth, "may_configure", yes)
    monkeypatch.setattr(routes, "_deliver", deliver)
    app = FastAPI()
    app.include_router(routes.router)
    _item(merged_at=NOW - 3600, check={"state": "failed", "detail": "1 step failed"})
    r = TestClient(app).post("/api/work-open/%s/send_back" % LID, json={})
    assert r.status_code == status, r.text
    assert r.json()["said"] == said % TITLE
    assert (r.json().get("ok") is True) == (status == 200)


def test_no_action_line_says_not_done():
    """A toast reads "not done" as a failure (frontend lib/toast
    looksLikeError): an action that worked never says it."""
    import re

    item = {"title": "rate-limits"}
    for action in wo.ACTIONS:
        said = wo.said_line(action, item, "a note")
        assert not re.search(r"\bnot done\b|\bfailed\b|^couldn", said, re.I), said


# --------------------------------------------------------------------------- #
# A live check run in the work's own session leaves it work (seen in the
# scratch app: the item read closed, and "Sent back" never ended)
# --------------------------------------------------------------------------- #
def test_the_works_own_session_stays_work_after_a_check_ran_in_it(monkeypatch):
    from backend.web.core import test_plans as tp
    from backend.web.core import work_open_driver as drv

    # test_plans.json after the check: {"id": "trip-export", "run_session":
    # "trip-export", "state": "failed"}; a checker of its own runs another's.
    runs = {TITLE: TITLE, "trip-export-check": TITLE}
    monkeypatch.setattr(tp, "find_by_run_session", lambda t: runs.get(t, ""))
    assert drv._is_work_row(_row()) is True
    assert drv._is_work_row(_row(title="trip-export-check")) is False


def test_a_note_to_its_own_checked_session_ends_when_the_agent_stays_idle(
    monkeypatch,
):
    from backend.web.core import test_plans as tp
    from backend.web.core import work_open_driver as drv

    monkeypatch.setattr(tp, "find_by_run_session", lambda t: t)
    sent = NOW - 200
    _item(
        session_open=True,
        head_sha="a" * 40,
        answer={
            "op": "wrong",
            "note": "The CSV has no header row",
            "at": sent,
            "sent": True,
            "sent_at": sent,
            "told": "sent",
            "reopened": False,
            "sent_head": "a" * 40,
        },
    )
    row = _row(activity="idle", activity_since=sent + 7, verify=None)
    drv.sync(
        [row],
        now=NOW,
        roots=lambda t: "",
        heads=lambda t: ("", "a" * 40),
        signals=lambda t: {"own": 1},
        closed=lambda i: {},
        dirty_of=lambda wt: False,
        owns={},
    )
    item = wo.read()["items"][LID]
    assert item["session_open"] is True
    assert item["answer"]["finished_at"] == NOW
    got = wo.decide(item, {"kind": "runs"}, row, NOW)
    assert got["stage"] == "you" and got["code"] == "no_fix"
