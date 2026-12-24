"""Everything else that waits on the person, as cards
(``backend.web.core.decisions_extra``, SPEC §6.2 / §6.4, ticket T-035):
follow-ups, approvals from Your list, Verify (the session's own and
standalone), a plan waiting for Go, a scheduled run that failed, failing
checks."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest

from backend.web.core import decisions as D
from backend.web.core import decisions_extra as X
from backend.web.core import outbox

NOW = 500_000.0
TS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "buttonWords.ts"


def _row(title, **kw):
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


# --------------------------------------------------------------------------- #
# Follow-up due
# --------------------------------------------------------------------------- #
def _followup(**kw):
    base = {
        "id": "fu1",
        "title": "Deploy fixed the login loop",
        "question": "Can you sign in on the phone without a loop?",
        "session": "api-auth",
        "status": "needs_you",
        "updated_at": NOW - 200,
        "checks": [
            {
                "n": 1,
                "at": NOW - 200,
                "verdict": "due",
                "summary": "Time to check this yourself.",
            }
        ],
    }
    base.update(kw)
    return base


def test_a_due_follow_up_is_a_card_with_it_worked_and_didnt_work():
    card = _one(
        D.build([_row("api-auth")], [], now=NOW, followups=[_followup()]), "followup"
    )
    assert card["band"] == "to_check" and card["glyph"] == "k-followup"
    assert card["headline"] == "Time to check: Deploy fixed the login loop"
    assert card["look_at"] == {"text": "Can you sign in on the phone without a loop?"}
    assert card["yes"]["label"] == "It worked"
    assert card["yes"]["effect"] == "Closes the follow-up"
    assert card["no"]["label"] == "Didn't work…" and card["no"]["note_required"]
    assert [x["label"] for x in card["extras"]] == [
        "Check again later",
        "Drop",
        "Open session",
    ]
    assert card["_acts"]["yes"] == [
        {
            "method": "POST",
            "path": "/api/followups/fu1/close",
            "json": {"outcome": "worked"},
            "if_note": False,
        }
    ]
    # No sends the why to its session as well as closing it.
    assert [c["path"] for c in card["_acts"]["no"]] == [
        "/api/followups/fu1/close",
        "/api/instances/api-auth/revive-send",
    ]


def test_a_follow_up_an_agent_checked_says_what_it_found():
    f = _followup(
        checks=[{"at": NOW - 50, "verdict": "didnt_work", "summary": "p95 is 900 ms"}]
    )
    card = _one(D.build([], [], now=NOW, followups=[f]), "followup")
    assert card["headline"] == "p95 is 900 ms"
    # Its session is gone: no session block, the follow-up names itself.
    assert card["session"] is None
    assert card["subject"] == "“Deploy fixed the login loop”"
    assert card["no"]["effect"] == "Closes it as not working, with your why"
    assert [c["path"] for c in card["_acts"]["no"]] == ["/api/followups/fu1/close"]


@pytest.fixture
def followup_env(tmp_path, monkeypatch):
    from backend.web.addons import assistant as A
    from backend.web.addons.followup import runner

    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MINDFLOCK_FOLLOWUPS_FILE", str(tmp_path / "followups.json"))
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")
    monkeypatch.setattr(runner, "kick", lambda: None)
    monkeypatch.setattr(D, "poke", lambda: None)


def test_deciding_a_due_follow_up_closes_it(followup_env, monkeypatch):
    """Acceptance: a due follow-up appears in the stack; It worked closes it
    (through the follow-up's own endpoint, on the real app)."""
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.addons.followup import store as S

    client = TestClient(server.app)
    r = client.post(
        "/api/followups",
        json={
            "title": "Deploy fixed the login loop",
            "question": "Can you sign in without a loop?",
            "repo_path": tempfile.gettempdir(),
            "when": "in 1h",
            "mode": "you",
        },
    )
    assert r.status_code == 201, r.text
    fid = r.json()["followup"]["id"]
    S.record_server_verdict(fid, "due", "Time to check this yourself.")
    assert S.get(fid)["status"] == "needs_you"

    def live(session=""):
        rows = [f for f in S.list_rows() if f["status"] == "needs_you"]
        return D.build([], [], now=NOW, followups=rows)

    monkeypatch.setattr(D, "decisions", live)
    body = client.get("/api/decisions").json()
    (card,) = body["cards"]
    assert card["kind"] == "followup" and body["counts"]["to_check"] == 1
    assert card["headline"] == "Time to check: Deploy fixed the login loop"
    r = client.post("/api/decisions/%s/yes" % card["id"], json={})
    assert r.status_code == 200, r.text
    row = S.get(fid)
    assert row["status"] == "closed" and row["outcome"] == "worked"
    assert client.get("/api/decisions").json()["count"] == 0


def test_didnt_work_needs_a_note_and_records_it(followup_env, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.addons.followup import store as S

    client = TestClient(server.app)
    fid = client.post(
        "/api/followups",
        json={
            "title": "Cache warmed",
            "question": "Is the first load fast?",
            "repo_path": tempfile.gettempdir(),
            "when": "in 1h",
            "mode": "you",
        },
    ).json()["followup"]["id"]
    S.record_server_verdict(fid, "due", "Time to check this yourself.")
    monkeypatch.setattr(
        D,
        "decisions",
        lambda session="": D.build(
            [],
            [],
            now=NOW,
            followups=[f for f in S.list_rows() if f["status"] == "needs_you"],
        ),
    )
    (card,) = client.get("/api/decisions").json()["cards"]
    r = client.post("/api/decisions/%s/no" % card["id"], json={})
    assert r.status_code == 400 and r.json()["code"] == "note_required"
    r = client.post(
        "/api/decisions/%s/no" % card["id"], json={"note": "Still 4 s on 3G"}
    )
    assert r.status_code == 200, r.text
    row = S.get(fid)
    assert row["outcome"] == "didnt_work" and "Still 4 s on 3G" in row["outcome_note"]


# --------------------------------------------------------------------------- #
# Approval from Your list
# --------------------------------------------------------------------------- #
def _approval_card(**todo):
    t = {
        "id": "t9",
        "text": "Publish 2.4 to customers",
        "why": "approval",
        "what": "publish 2.4",
        "since": NOW - 7200,
    }
    t.update(todo)
    return _one(D.build([], [outbox._todo_row(t)], now=NOW), "approval")


def test_an_approval_says_the_act_and_offers_not_needed_and_ill_do_it():
    card = _approval_card()
    assert card["band"] == "yours" and card["glyph"] == "check"
    assert card["yes"]["label"] == "Approve: publish 2.4"
    assert card["yes"]["outward"] is True and card["yes"]["careful"] is True
    assert card["no"] == {
        "label": "Not needed…",
        "effect": "Closes it with your why",
        "op": "no",
        "note_required": True,
    }
    assert [x["label"] for x in card["extras"]] == [
        "I'll do it myself",
        "Open Your list",
    ]
    assert card["_acts"]["no"][0]["path"] == "/api/todo/items/t9/decline"
    assert card["_acts"]["no"][0]["json"] == {"close": True, "note": D.NOTE}
    assert card["_acts"]["mine"][0]["json"] == {}
    assert card["_acts"]["list"][0]["method"] == "VIEW"


def test_a_to_do_whose_check_came_back_is_a_card_too():
    card = _approval_card(why="trouble", what="")
    assert card["yes"]["label"] == "Check again" and card["no"] is None
    assert card["headline"] == "Publish 2.4 to customers"
    assert card["look_at"] == {"text": "Its check could not finish. It is yours again"}


@pytest.fixture
def todo_store(tmp_path, monkeypatch):
    from backend.web.addons import assistant as A

    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    from backend.web.addons.todo import store

    return store


def test_your_list_keeps_your_own_to_dos_and_notes(todo_store):
    """A plain to-do of the person's own, or a note, is never a card:
    nothing is stopped on it. Only an approval (or a check that came back)
    waits on them."""
    store = todo_store
    store.add_items(
        [
            store.clean_new({"text": "Buy the domain"}),
            store.clean_new({"text": "Remember: the staging key rotates Fridays"}),
        ]
    )
    assert store.for_person() == []
    waiting = outbox.build(
        [], [], {}, now=NOW, today_start=NOW - 3600, todos=store.for_person()
    )["groups"]["waiting"]
    assert D.build([], waiting, now=NOW) == []


def _asks_approval(store):
    """A to-do whose wait happened and whose one action waits for Approve."""
    import json

    from backend.web.addons import assistant as A

    Path(A.ASSIST_TODOS).write_text(
        json.dumps(
            [
                {
                    "id": "t1",
                    "text": "Publish 2.4",
                    "done": False,
                    "source": "agent",
                    "wait": {
                        "on": "pr_merged",
                        "pr_url": "https://github.com/acme/widgets/pull/3931",
                        "state": "met",
                        "since": NOW - 900,
                        "met_at": NOW - 60,
                        "seen": "PR #3931 merged",
                    },
                    "approval": {"what": "publish 2.4"},
                }
            ]
        ),
        encoding="utf-8",
    )
    (item,) = store.list_items()
    assert store.waits_on_person(item) == "approval"
    return item


def test_not_needed_checks_it_off_with_the_why(todo_store):
    store = todo_store
    item = _asks_approval(store)
    done = store.decline(item["id"], note="We ship 2.5 instead", close=True)
    assert done["done"] is True
    assert done["approval"]["note"] == "We ship 2.5 instead"
    again = next(i for i in store.list_items() if i["id"] == item["id"])
    assert again["approval"]["note"] == "We ship 2.5 instead"
    assert store.waits_on_person(again) == ""


def test_ill_do_it_myself_leaves_it_open_and_yours(todo_store):
    store = todo_store
    item = _asks_approval(store)
    mine = store.decline(item["id"])
    assert not mine["done"] and "note" not in mine["approval"]
    assert mine["approval"]["declined_at"]


def test_the_decline_route_takes_close_and_note(todo_store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.addons.todo import TodoAddon

    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    app = FastAPI()
    app.include_router(TodoAddon().router)
    client = TestClient(app)
    store = todo_store
    item = _asks_approval(store)
    person = {"Sec-Fetch-Site": "same-origin"}
    r = client.post(
        "/api/todo/items/%s/decline" % item["id"], json={"note": 3}, headers=person
    )
    assert r.status_code == 400
    r = client.post(
        "/api/todo/items/%s/decline" % item["id"],
        json={"close": True, "note": "Not this week"},
        headers=person,
    )
    assert r.status_code == 200, r.text
    todo = r.json()["todo"]
    assert todo["done"] is True and todo["approval"]["note"] == "Not this week"


# --------------------------------------------------------------------------- #
# Verify: the session's own, and standalone
# --------------------------------------------------------------------------- #
def test_a_sessions_verify_offers_verify_again():
    row = _row(
        "csv-export",
        verify={
            "state": "needs_you",
            "plan": "csv-export",
            "at": NOW - 100,
            "human_steps": [
                {"id": "s1", "text": "Open Invoices", "expect": "Two decimals"}
            ],
            "detail": "1 step needs you — check it, then confirm.",
        },
    )
    card = _one(D.build([row], [], now=NOW), "verify")
    assert card["yes"]["label"] == "Verified" and card["no"]["label"] == "Not verified…"
    assert [x["label"] for x in card["extras"]] == ["Verify again", "Open session"]
    assert card["_acts"]["again"][0]["path"] == "/api/test-plans/csv-export/run"


def _plan(pid="feat-search", **kw):
    base = {
        "id": pid,
        "title": "Search keeps archived projects out",
        "branch": "feat/search",
        "state": "due",
        "live_at": NOW - 3000,
        "steps": [
            {"id": "s1", "text": "Search for an archived project", "actor": "human"},
            {"id": "s2", "text": "Search for a live one", "actor": "agent"},
        ],
        "runs": [],
    }
    base.update(kw)
    return base


def _status(by_id):
    return lambda plan, now: by_id.get(plan["id"])


def _standalone(plans, rows=(), status=None):
    ctx = D._Ctx({r["title"]: r for r in rows}, {}, {}, "friendly", NOW)
    return X.standalone_verify_cards(ctx, plans, rows, status=status or _status({}))


def test_a_standalone_verify_that_waits_on_you():
    v = {
        "state": "needs_you",
        "plan": "feat-search",
        "at": NOW - 500,
        "human_steps": [
            {"id": "s1", "text": "Search for an archived project", "expect": "None"}
        ],
    }
    (card,) = _standalone([_plan()], status=_status({"feat-search": v}))
    assert card["kind"] == "verify" and card["band"] == "to_check"
    assert card["session"] is None
    assert card["subject"] == "“Search keeps archived projects out”"
    assert card["yes"]["label"] == "Verified"
    assert card["no"]["label"] == "Not verified…" and card["no"]["note_required"]
    assert card["extras"] == [{"label": "Verify again", "op": "again"}]
    assert card["_acts"]["yes"][0]["json"] == {"verified": True}
    assert card["_acts"]["no"][0]["json"] == {"verified": False, "note": D.NOTE}
    assert (
        card["headline"]
        == "Search keeps archived projects out waits on you: 1 step to try"
    )


def test_a_standalone_verify_that_failed_runs_again_or_leaves():
    v = {
        "state": "failed",
        "plan": "feat-search",
        "at": NOW - 500,
        "failed_steps": [
            {"id": "s2", "text": "Search for a live one", "note": "0 hits"}
        ],
    }
    (card,) = _standalone([_plan()], status=_status({"feat-search": v}))
    assert card["band"] == "trouble"
    assert card["headline"] == (
        "Verify of Search keeps archived projects out failed: Search for a live one: 0 hits"
    )
    assert card["yes"]["label"] == "Verify again"
    assert card["yes"]["effect"] == "Starts a session that walks its 2 steps"
    assert card["no"]["label"] == "Leave it" and not card["no"]["note_required"]
    assert card["_acts"]["no"][0]["path"] == "/api/test-plans/feat-search/dismiss"


def test_a_failed_standalone_verify_with_nothing_to_run_has_no_yes():
    v = {"state": "blocked", "plan": "p", "at": NOW - 5, "detail": "No steps."}
    (card,) = _standalone([_plan("p", steps=[])], status=_status({"p": v}))
    assert card["yes"] is None and "again" not in card["_acts"]


def test_shipped_and_unchecked_is_a_card_to_check():
    (card,) = _standalone([_plan()])
    assert (
        card["headline"]
        == "Search keeps archived projects out is live: time to check it works"
    )
    assert card["yes"]["label"] == "Verify it" and card["band"] == "to_check"
    assert card["_acts"]["no"] == [D._local("dismiss")]


def test_a_verify_a_session_row_already_carries_is_not_twice():
    row = _row(
        "feat-search",
        verify={"state": "failed", "plan": "feat-search", "at": NOW - 9},
    )
    cards = D.build([row], [], now=NOW, plans=[_plan()])
    assert [c["kind"] for c in cards] == ["verify"]
    assert cards[0]["session"]["title"] == "feat-search"


def test_an_unshipped_verify_with_its_sessions_closed_asks_nobody():
    plan = _plan(state="generated", live_at=0)
    v = {"state": "failed", "plan": "feat-search", "at": NOW - 5}
    assert _standalone([plan], status=_status({"feat-search": v})) == []
    # …but with its session open (and the row not showing it), it is a card
    # on that session.
    (card,) = _standalone(
        [plan], rows=[_row("feat-search")], status=_status({"feat-search": v})
    )
    assert card["session"]["title"] == "feat-search"
    assert card["yes"]["effect"] == "Its session's agent checks its work again"


def test_a_running_verify_is_not_a_card():
    assert _standalone([_plan(state="running")]) == []


# --------------------------------------------------------------------------- #
# A plan waiting for Go
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "words,yes,no",
    [
        ("plain", "Go", "Change the plan…"),
        ("friendly", "Sounds good", "Let's change it…"),
        ("casual", "Go for it", "Nah, re-plan…"),
    ],
)
def test_a_plan_waiting_for_go_in_every_word_set(words, yes, no):
    row = _row("search-index", redzone={"zones": 0, "plan_pending": 6})
    card = _one(D.build([row], [], now=NOW, words=words), "plan")
    assert card["band"] == "blocked" and card["glyph"] == "k-plan"
    assert card["yes"]["label"] == yes and card["no"]["label"] == no
    assert card["yes"]["effect"] == "Starts; only these 6 files"
    assert card["yes"]["outward"] is False
    assert card["no"]["effect"] == "It re-plans with your note"
    assert card["no"]["note_required"] is True
    assert card["headline"] == "Has a plan for 6 files and waits for your Go"
    assert card["_acts"]["yes"][0] == {
        "method": "POST",
        "path": "/api/instances/search-index/code-map/go",
        "json": {"scope_to_plan": True},
        "if_note": False,
    }
    assert card["extras"][0] == {"label": "Go with zones…", "op": "zones"}
    assert card["_acts"]["zones"][0]["json"] == {"session": "search-index"}


def test_no_plan_card_once_it_moved_on():
    assert D.build([_row("a", redzone={"plan_pending": 0})], [], now=NOW) == []
    assert (
        D.build(
            [_row("a", activity="working", redzone={"plan_pending": 3})], [], now=NOW
        )
        == []
    )


# --------------------------------------------------------------------------- #
# Scheduled run failed
# --------------------------------------------------------------------------- #
def _unattended_item(**kw):
    base = {
        "key": "u1",
        "state": "open",
        "kind": "template",
        "name": "Nightly docs sweep",
        "at": NOW - 4000,
        "reason": {
            "code": "refused",
            "text": "The nightly docs sweep did not start: the folder is gone",
            "fix": "Pick its folder again in Schedule",
            "at": NOW - 4000,
        },
        "action": {"kind": "run_template", "template": "docs"},
    }
    base.update(kw)
    return base


@pytest.mark.parametrize(
    "words,yes", [("plain", "Run it again"), ("friendly", "Try again")]
)
def test_a_failed_scheduled_run_is_try_again_or_leave_it(words, yes):
    w = outbox._unattended_row(_unattended_item())
    card = _one(D.build([], [w], now=NOW, words=words), "scheduled_failure")
    assert card["band"] == "trouble" and card["glyph"] == "k-failed"
    assert card["yes"]["label"] == yes and card["no"]["label"] == "Leave it"
    assert card["no"]["note_required"] is False
    assert card["extras"][0] == {
        "label": "Open in Incoming › Scheduled",
        "op": "scheduled",
    }
    assert card["_acts"]["scheduled"][0]["method"] == "VIEW"


@pytest.fixture
def unattended_env(tmp_path, monkeypatch):
    from backend.web.core import unattended as U

    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setattr(U, "this_device", lambda: "laptop")
    monkeypatch.setattr(U, "_row_for", lambda title: None)
    U._CACHE.update(sig=None, data=None)
    monkeypatch.setattr(D, "poke", lambda: None)

    def live(session=""):
        waiting = outbox.build(
            [], [], {}, now=NOW, today_start=NOW - 3600, unattended=U.items()
        )["groups"]["waiting"]
        return D.build([], waiting, now=NOW)

    monkeypatch.setattr(D, "decisions", live)
    U.report(
        "missed:template:docs sweep",
        kind="missed",
        name="Docs sweep",
        reason=U.make_reason("missed", "The docs sweep did not start"),
        template="Docs sweep",
        action={"kind": "run_template", "template": "Docs sweep"},
        push=False,
    )
    return U


def test_leaving_it_in_the_scheduled_tab_clears_the_card(unattended_env):
    """Acceptance: deciding it where Incoming › Scheduled does (its item's
    own dismiss) takes the card off the stack."""
    from fastapi.testclient import TestClient

    from backend.web import server

    client = TestClient(server.app)
    (card,) = client.get("/api/decisions").json()["cards"]
    assert card["kind"] == "scheduled_failure" and card["yes"]["label"] == "Try again"
    r = client.post("/api/unattended/missed:template:docs sweep/dismiss")
    assert r.status_code == 200, r.text
    assert client.get("/api/decisions").json()["count"] == 0


def test_leave_it_on_the_card_clears_it_in_the_scheduled_tab(unattended_env):
    from fastapi.testclient import TestClient

    from backend.web import server

    U = unattended_env
    client = TestClient(server.app)
    (card,) = client.get("/api/decisions").json()["cards"]
    r = client.post("/api/decisions/%s/no" % card["id"], json={})
    assert r.status_code == 200, r.text
    assert U.get("missed:template:docs sweep")["state"] == "cleared"
    assert client.get("/api/unattended").json()["items"] == []
    assert client.get("/api/decisions").json()["count"] == 0


def test_the_scheduled_extra_opens_the_view_and_does_nothing_else(unattended_env):
    from fastapi.testclient import TestClient

    from backend.web import server

    U = unattended_env
    client = TestClient(server.app)
    (card,) = client.get("/api/decisions").json()["cards"]
    r = client.post("/api/decisions/%s/scheduled" % card["id"], json={})
    assert r.json() == {
        "ok": True,
        "id": card["id"],
        "op": "scheduled",
        "view": "scheduled",
    }
    assert U.get("missed:template:docs sweep")["state"] == "open"


# --------------------------------------------------------------------------- #
# Failing checks; a usage limit is not a card
# --------------------------------------------------------------------------- #
def test_failing_checks_are_a_card_until_they_pass():
    row = _row(
        "billing-export",
        check={
            "state": "failed",
            "rc": 1,
            "sha": "abc",
            "command": "make test",
            "finished": NOW - 60,
            "stale": False,
        },
    )
    card = _one(D.build([row], [], now=NOW), "checks")
    assert card["band"] == "trouble"
    assert card["headline"] == (
        "Its checks failed (make test exited with 1); pushing waits until they pass"
    )
    assert card["yes"]["label"] == "Please fix it" and card["no"]["label"] == "Leave it"
    assert (
        card["_acts"]["yes"][0]["path"] == "/api/instances/billing-export/revive-send"
    )
    assert card["_acts"]["no"] == [D._local("dismiss")]
    assert card["extras"][0] == {"label": "Run the checks again", "op": "rerun"}
    stale = dict(row, check=dict(row["check"], stale=True))
    assert D.build([stale], [], now=NOW) == []


def test_a_pre_commit_that_stopped_a_commit():
    row = _row("billing-export", stage="interrupt", failed_step="ruff")
    card = _one(D.build([row], [], now=NOW), "checks")
    assert card["headline"] == (
        "Its pre-commit failed at “ruff”, so the commit did not happen"
    )
    assert "rerun" not in card["_acts"]
    assert "pre-commit failed at “ruff”" in card["_acts"]["yes"][0]["json"]["text"]


def test_a_failing_check_comes_before_its_review_on_one_session():
    row = _row(
        "csv-export",
        check={"state": "failed", "rc": 2, "sha": "a", "command": "pytest"},
    )
    review = {
        "id": "c1",
        "session": "csv-export",
        "summary": "Adds CSV export",
        "finished_at": NOW - 30,
        "verdict": {"state": "open"},
        "live": True,
    }
    cards = D.build([row], [], now=NOW, reviews=[review])
    assert [c["kind"] for c in cards] == ["checks"]


def test_a_usage_limit_waits_by_itself_and_is_not_a_card():
    row = _row("api-auth", activity="limit", limit={"resume_at": NOW + 600})
    assert D.build([row], [], now=NOW) == []


# --------------------------------------------------------------------------- #
# One word table
# --------------------------------------------------------------------------- #
def test_the_one_wording_kinds_say_the_web_uis_words():
    src = TS.read_text(encoding="utf-8")
    m = re.search(r"export const ONE_WORDING = \{(.*?)\n\} as const;", src, re.S)
    assert m
    table = {
        kind: dict(re.findall(r'(yes|no):\s*"([^"]*)"', inner))
        for kind, inner in re.findall(r"(\w+):\s*\{([^{}]*)\}", m.group(1))
    }
    for kind, words in X.ONE_WORDING.items():
        assert table[kind] == words, kind


def test_every_card_here_has_a_real_headline_and_an_age():
    rows = [
        _row("search-index", redzone={"plan_pending": 2}),
        _row("billing-export", stage="interrupt"),
    ]
    waiting = [
        outbox._unattended_row(_unattended_item()),
        outbox._todo_row(
            {
                "id": "t1",
                "text": "Publish 2.4",
                "why": "approval",
                "what": "publish 2.4",
                "since": NOW - 10,
            }
        ),
    ]
    cards = D.build(
        rows, waiting, now=NOW, followups=[_followup(session="gone")], plans=[_plan()]
    )
    assert {c["kind"] for c in cards} == {
        "plan",
        "checks",
        "scheduled_failure",
        "approval",
        "followup",
        "verify",
    }
    for c in cards:
        assert c["headline"] and "Ready to check" not in c["headline"]
        assert c["band"] in D.BANDS
        assert c["id"] == D.find(cards, c["id"])["id"]
