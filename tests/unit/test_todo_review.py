"""Ready to check — the To-do dialog's check cards (addons/todo/review.py;
docs/vision/todo.md "Check cards").

Harness like test_todo_check: the store in a tmp dir (review.json lands
next to todos.json), the mailbox redirected by the root conftest, fake rows
in the live engine under titles no real session uses, and the session
create / the Fast-track arm replaced. The git probe is faked per test
(:func:`_work`) except in the one test that runs it on a real repository."""

from __future__ import annotations

import asyncio
import subprocess

import pytest
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse

from backend.web import server
from backend.web.addons import assistant as A
from backend.web.addons.todo import review as R
from backend.web.core import autopilot as _autopilot
from backend.web.core import decisions as D
from backend.web.core import events as E
from backend.web.core import mailbox
from backend.web.core import session_create
from backend.web.core import test_plans

LIVE = "zz-review-live"
CHILD = "zz-review-child"


class _Inst:
    def __init__(self, title: str, program: str = "claude", wt: str = "") -> None:
        self.Title = title
        self.Program = program
        self.Status = 0
        self.Parent = ""
        self.Branch = "mindflock/" + title
        self.BaseBranch = "main"
        self.InPlace = False
        self._wt = wt

    def GetWorktreePath(self):
        return self._wt

    def GetGitWorktree(self):
        raise RuntimeError("no git worktree in tests")


@pytest.fixture()
def files(tmp_path, monkeypatch):
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setitem(server.ENGINE.instances, LIVE, _Inst(LIVE))
    monkeypatch.setattr(test_plans, "get", lambda pid: None)
    monkeypatch.setattr(test_plans, "find_by_run_session", lambda t: "")
    monkeypatch.setattr(_autopilot, "get", lambda t: None)
    # The Needs you list reads every record at once; here it is whatever
    # the test's ``get`` says for each session.
    monkeypatch.setattr(
        _autopilot,
        "snapshot",
        lambda: {
            t: r
            for t in list(server.ENGINE.instances)
            if (r := _autopilot.get(t)) is not None
        },
    )
    R._SEEN.clear()
    repo = tmp_path / "repo"
    repo.mkdir()

    class F:
        review = d / "review.json"
        folder = str(repo)

    return F


@pytest.fixture()
def work(monkeypatch, files):
    """The fake probe: ``work[title] = {...}`` overrides per session."""
    state = {}

    def fake(title):
        if title not in server.ENGINE.instances:
            return None
        base = {
            "session": title,
            "parent": "",
            "branch": "mindflock/" + title,
            "base": "main",
            "ahead": 2,
            "head": "a" * 40,
            "diff": {"files": 3, "added": 40, "removed": 5},
            "pr": None,
            "merged": False,
            "title": "Add the export button",
            "say": "Added the export button and its tests.",
            "repo": files.folder,
            "folder": files.folder,
        }
        base.update(state.get(title) or {})
        return base

    monkeypatch.setattr(R, "probe", fake)
    return state


@pytest.fixture()
def client(files):
    return TestClient(server.app)


@pytest.fixture()
def bus():
    seen = []
    unsub = E.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    unsub()


def _reviews(bus):
    return [e for e in bus if e.get("event") == "todo.review"]


def _report(client, **kw):
    body = {"session": LIVE, "status": "done", "summary": "Export works"}
    body.update(kw)
    return client.post("/api/todo/review/report", json=body)


def _cards(client, all_=False):
    r = client.get("/api/todo/review" + ("?all=1" if all_ else ""))
    assert r.status_code == 200, r.text
    return r.json()["cards"]


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def test_clean_claims_evidence_and_claim_only():
    out = R.clean_claims(
        [
            {"text": "tests pass", "evidence": "12 passed", "how": "pytest -q"},
            {"text": "  docs   updated "},
            {"text": "export fails on empty", "result": "fail", "evidence": "trace"},
            {"text": "x", "evidence": {"result": "pass", "output": "ok", "link": "u"}},
            "plain string claim",
        ],
        at=5.0,
    )
    assert out[0]["evidence"] == {
        "result": "pass",
        "how": "pytest -q",
        "by": "agent",
        "at": 5.0,
        "output": "12 passed",
    }
    assert out[1]["text"] == "docs updated"
    assert out[1]["evidence"]["result"] == "none"  # a claim only
    assert out[2]["evidence"]["result"] == "fail"
    assert out[3]["evidence"]["link"] == "u"
    assert out[4]["text"] == "plain string claim"
    with pytest.raises(ValueError):
        R.clean_claims("nope")
    with pytest.raises(ValueError):
        R.clean_claims([{"text": ""}])
    with pytest.raises(ValueError):
        R.clean_claims([{"text": "a", "evidence": 3}])


def test_clean_steps():
    out = R.clean_steps(
        [{"text": "Open /export", "expect": "a CSV downloads"}, "Log in"]
    )
    assert out == [
        {"text": "Open /export", "expect": "a CSV downloads", "result": None},
        {"text": "Log in", "expect": "", "result": None},
    ]
    with pytest.raises(ValueError):
        R.clean_steps({"text": "x"})


# --------------------------------------------------------------------------- #
# report_result from a top-level session
# --------------------------------------------------------------------------- #
def test_report_files_a_card_with_claims_and_steps(client, work, bus):
    r = _report(
        client,
        claims=[
            {"text": "Export button added", "evidence": "3 passed", "how": "pytest"}
        ],
        how_to_check=[{"text": "Click Export", "expect": "a CSV downloads"}],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "card"
    card = body["card"]
    assert card["id"] == R.card_id(LIVE, "mindflock/" + LIVE)
    assert card["id"].startswith("rv_" + LIVE)
    assert card["session"] == LIVE and card["branch"] == "mindflock/" + LIVE
    assert card["base"] == "main" and card["ahead"] == 2
    assert card["diff"] == {"files": 3, "added": 40, "removed": 5}
    assert card["title"] == "Add the export button"
    assert card["claims"][0]["evidence"]["result"] == "pass"
    assert card["claims"][0]["evidence"]["by"] == "agent"
    assert card["steps"] == [
        {"text": "Click Export", "expect": "a CSV downloads", "result": None}
    ]
    assert card["verdict"]["state"] == "open" and card["check"] is None
    assert card["source"] == "report" and card["status"] == "done"
    assert card["finished_at"] > 0 and card["pr"] is None
    cards = _cards(client)
    assert [c["id"] for c in cards] == [card["id"]]
    assert cards[0]["live"] is True
    assert R.open_count() == 1
    ev = _reviews(bus)
    assert ev and ev[-1]["new"] == "ready" and ev[-1]["session"] == LIVE
    assert (
        ev[-1]["data"]["open"] == 1
        and "ready for you to check" in ev[-1]["data"]["detail"]
    )


def test_report_with_nothing_unshipped_files_no_card(client, work):
    work[LIVE] = {"ahead": 0}
    body = _report(client).json()
    assert body["kind"] == "none" and body["card"] is None
    assert "no card" in body["detail"]
    assert _cards(client) == []


def test_a_session_on_its_base_branch_gets_no_card(client, work):
    # An in-place session on main: nothing to check before it ships, and
    # Looks good would fast-track straight onto main.
    work[LIVE] = {"branch": "main", "base": "origin/main", "ahead": 3}
    body = _report(client).json()
    assert body["kind"] == "none" and body["card"] is None
    assert "base branch" in body["detail"]
    assert _cards(client) == []
    assert R.on_base({"branch": "main", "base": "main"})
    assert not R.on_base({"branch": "feat", "base": "origin/main"})
    assert not R.on_base({"branch": "", "base": ""})


def test_report_from_a_worker_or_a_stranger_is_refused(client, work, monkeypatch):
    monkeypatch.setitem(server.ENGINE.instances, CHILD, _Inst(CHILD))
    work[CHILD] = {"parent": LIVE}
    r = _report(client, session=CHILD)
    assert r.status_code == 409 and r.json()["code"] == "has_parent"
    r = _report(client, session="zz-review-nobody")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    r = _report(client, session="", summary="x")
    assert r.status_code == 400
    r = _report(client, claims="nope")
    assert r.status_code == 400


def test_a_refresh_with_the_same_report_is_quiet(client, work, bus):
    _report(client, claims=[{"text": "a", "evidence": "ok"}])
    n = len(_reviews(bus))
    R.on_turn_end(LIVE)  # same head, the report still speaks for it
    assert len(_reviews(bus)) == n


# --------------------------------------------------------------------------- #
# Turn ends + the other claim sources
# --------------------------------------------------------------------------- #
def test_turn_end_files_a_claim_only_card_from_the_last_turn(client, work):
    R.on_turn_end(LIVE, at=123.0)
    (card,) = _cards(client)
    assert card["source"] == "turn" and card["finished_at"] == 123.0
    assert card["claims"] == [
        {
            "text": "Added the export button and its tests.",
            "evidence": {"result": "none", "how": "", "by": "agent", "at": 0.0},
        }
    ]
    assert card["steps"] == []


def test_turn_end_of_a_worker_or_checker_or_verify_run_files_nothing(
    client, work, monkeypatch
):
    monkeypatch.setitem(server.ENGINE.instances, CHILD, _Inst(CHILD))
    work[CHILD] = {"parent": LIVE}
    R.on_turn_end(CHILD)
    monkeypatch.setattr(test_plans, "find_by_run_session", lambda t: "plan")
    R.on_turn_end(LIVE)
    assert _cards(client) == []


def test_verify_plan_is_the_second_source(client, work, monkeypatch):
    plan = {
        "id": LIVE,
        "branch": "mindflock/" + LIVE,
        "live_at": 0,
        "steps": [
            {"id": "s1", "text": "pytest passes", "expect": "green", "actor": "agent"},
            {"id": "s2", "text": "Click Export", "expect": "CSV", "actor": "human"},
        ],
        "runs": [
            {
                "at": 50.0,
                "results": {
                    "s1": {"result": "pass", "note": "14 passed", "at": 49.0},
                    "s2": {"result": "fail", "note": "", "at": 49.0},
                },
            }
        ],
    }
    monkeypatch.setattr(test_plans, "get", lambda pid: plan if pid == LIVE else None)
    monkeypatch.setattr(test_plans, "_current_run", lambda p: p["runs"][0])
    R.on_turn_end(LIVE)
    (card,) = _cards(client)
    assert card["source"] == "verify"
    assert card["claims"] == [
        {
            "text": "pytest passes — expect: green",
            "evidence": {
                "result": "pass",
                "how": "14 passed",
                "by": "agent",
                "at": 49.0,
            },
        }
    ]
    assert card["steps"] == [
        {"text": "Click Export", "expect": "CSV", "result": "doesnt"}
    ]
    # A plan about another branch is not this card's.
    plan["branch"] = "other"
    assert R._verify_source(LIVE, "mindflock/" + LIVE) == ([], [])


def test_merged_or_shipped_work_closes_the_card(client, work):
    R.on_turn_end(LIVE)
    assert R.open_count() == 1
    work[LIVE] = {"ahead": 0}
    R.on_turn_end(LIVE)
    assert R.open_count() == 0
    (card,) = _cards(client, all_=True)
    assert card["closed"] == "shipped"
    # New unshipped commits reopen it.
    work[LIVE] = {"ahead": 1, "head": "b" * 40}
    R.on_turn_end(LIVE)
    assert R.open_count() == 1
    R.on_pr_state(LIVE, "MERGED", "https://github.com/o/r/pull/77")
    (card,) = _cards(client, all_=True)
    assert card["closed"] == "merged"
    assert card["pr"] == {
        "number": 77,
        "url": "https://github.com/o/r/pull/77",
        "state": "MERGED",
    }


# --------------------------------------------------------------------------- #
# The person's actions
# --------------------------------------------------------------------------- #
def test_step_works_and_doesnt(client, work):
    cid = _report(client, how_to_check=[{"text": "a"}, {"text": "b"}]).json()["card"][
        "id"
    ]
    r = client.post(
        "/api/todo/review/%s/step" % cid, json={"index": 1, "result": "doesnt"}
    )
    assert r.status_code == 200, r.text
    assert [s["result"] for s in r.json()["card"]["steps"]] == [None, "doesnt"]
    r = client.post("/api/todo/review/%s/step" % cid, json={"index": 1, "result": None})
    assert r.json()["card"]["steps"][1]["result"] is None
    assert (
        client.post(
            "/api/todo/review/%s/step" % cid, json={"index": 5, "result": "works"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/todo/review/%s/step" % cid, json={"index": 0, "result": "meh"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/todo/review/rv_nope/step", json={"index": 0, "result": "works"}
        ).status_code
        == 404
    )


def test_step_answers_survive_a_refresh_on_the_same_head(client, work):
    cid = _report(client, how_to_check=[{"text": "a"}]).json()["card"]["id"]
    client.post("/api/todo/review/%s/step" % cid, json={"index": 0, "result": "works"})
    _report(client, summary="again", how_to_check=[{"text": "a"}])
    assert _cards(client)[0]["steps"][0]["result"] == "works"
    work[LIVE] = {"head": "c" * 40}
    _report(client, summary="new work", how_to_check=[{"text": "a"}])
    assert _cards(client)[0]["steps"][0]["result"] is None


def test_dismiss_hides_it_until_new_commits(client, work, bus):
    cid = _report(client).json()["card"]["id"]
    r = client.post("/api/todo/review/%s/verdict" % cid, json={"verdict": "dismiss"})
    assert r.status_code == 200, r.text
    assert r.json()["card"]["verdict"]["state"] == "dismissed"
    assert _cards(client) == [] and R.open_count() == 0
    assert _cards(client, all_=True)[0]["id"] == cid
    R.on_turn_end(LIVE)  # same head: stays dismissed
    assert R.open_count() == 0
    work[LIVE] = {"head": "d" * 40}
    R.on_turn_end(LIVE)
    assert R.open_count() == 1
    assert _reviews(bus)[-1]["new"] == "ready"


def test_verdict_validation(client, work):
    cid = _report(client).json()["card"]["id"]
    url = "/api/todo/review/%s/verdict" % cid
    assert client.post(url, json={"verdict": "merge it"}).status_code == 400
    assert client.post(url, json={"verdict": "dismiss", "note": 4}).status_code == 400
    assert (
        client.post(
            "/api/todo/review/rv_x/verdict", json={"verdict": "dismiss"}
        ).status_code
        == 404
    )


def test_looks_good_without_fast_track_only_marks_it(client, work, monkeypatch):
    calls = []

    async def arm(title, payload=None):
        calls.append((title, payload))
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    cid = _report(client).json()["card"]["id"]
    body = client.post(
        "/api/todo/review/%s/verdict" % cid, json={"verdict": "looks_good"}
    ).json()
    assert body["shipping"] is None and calls == []
    assert body["card"]["verdict"]["state"] == "looks_good"
    # SPEC §6.3 / OD-52: it says nothing ships, never "is on its way".
    assert body["detail"] == R.NOTHING_SHIPS == "Marked reviewed — nothing ships"
    assert body["card"]["verdict"]["outcome"] == R.NOTHING_SHIPS
    assert R.open_count() == 0
    # A turn end (a ship's commit) does not bring it back; a new report does.
    work[LIVE] = {"head": "e" * 40}
    R.on_turn_end(LIVE)
    assert R.open_count() == 0
    _report(client, summary="more")
    assert R.open_count() == 1


@pytest.mark.parametrize("depth", ["pr", "merge"])
def test_looks_good_carries_it_as_far_as_fast_track_says(
    client, work, monkeypatch, depth
):
    calls = []

    async def arm(title, payload=None):
        calls.append((title, payload))
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    monkeypatch.setattr(
        _autopilot, "get", lambda t: {"depth": depth, "state": "finished"}
    )
    cid = _report(client).json()["card"]["id"]
    body = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "note": "nice", "far": depth},
    ).json()
    assert calls == [(LIVE, {"lane": depth})]
    assert body["shipping"] == depth
    assert body["card"]["verdict"]["note"] == "nice"


def _armed(monkeypatch, depth):
    async def arm(title, payload=None):
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    monkeypatch.setattr(_autopilot, "get", lambda t: {"depth": depth})


def _outcomes(bus):
    return [
        (e["data"]["outcome"], e["data"]["final"])
        for e in _reviews(bus)
        if e["data"].get("reason") == "outcome"
    ]


def _step(**data):
    R.handle({"event": "session.autopilot_changed", "session": LIVE, "data": data})


def test_the_effect_line_follows_the_fast_track_rung(client, work, monkeypatch):
    _report(client)
    ship = _cards(client)[0]["ship"]
    assert ship["far"] == "" and ship["effect"] == "Marks it reviewed — nothing ships"
    assert ship["label"] == "Looks great: mark it reviewed"
    monkeypatch.setattr(_autopilot, "get", lambda t: {"depth": "pr"})
    ship = _cards(client)[0]["ship"]
    assert ship["far"] == "pr"
    assert ship["effect"] == "Commits, pushes and opens a PR into main"
    # The words the Needs you card's button says (core.carry, one place).
    assert ship["label"] == "Looks great: commit, push, open PR"
    assert ship["rule"] == "this session's route, as before 1.0"
    # A closed session ships nothing, whatever its old record says.
    monkeypatch.delitem(server.ENGINE.instances, LIVE)
    assert _cards(client)[0]["ship"]["far"] == ""


@pytest.mark.parametrize(
    "depth, said",
    [
        ("commit", "Marked reviewed. Committing it on mindflock/zz-review-live"),
        ("push", "Marked reviewed. Committing and pushing mindflock/zz-review-live"),
        ("pr", "Marked reviewed. Committing, pushing and opening a PR into main"),
        (
            "merge",
            "Marked reviewed. Committing, pushing and opening a PR into main; "
            "it merges when checks pass",
        ),
    ],
)
def test_a_ship_says_what_it_starts(client, work, monkeypatch, depth, said):
    _armed(monkeypatch, depth)
    cid = _report(client).json()["card"]["id"]
    body = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "far": depth},
    ).json()
    assert body["detail"] == said and "nothing ships" not in said
    assert body["card"]["verdict"]["shipping"] == depth
    assert body["card"]["verdict"]["outcome"] == ""


def test_the_outcome_lands_step_by_step(client, work, monkeypatch, bus):
    _armed(monkeypatch, "pr")
    cid = _report(client).json()["card"]["id"]
    client.post(
        "/api/todo/review/%s/verdict" % cid, json={"verdict": "looks_good", "far": "pr"}
    )
    _step(state="running", step="")  # armed: nothing to say yet
    _step(state="running", step="commit")  # started in the shell, not landed
    _step(state="running", step="push")
    _step(state="running", step="push")  # the same step again: quiet
    _step(state="running", step="pr", url="https://github.com/o/r/pull/412")
    _step(state="done", step="pr", url="https://github.com/o/r/pull/412")
    assert _outcomes(bus) == [
        ("Pushed mindflock/zz-review-live to origin", False),
        ("PR #412 opened into main", True),
    ]
    card = _cards(client, all_=True)[0]
    assert card["verdict"]["outcome"] == "PR #412 opened into main"
    assert LIVE not in R._FOLLOWING
    # A later run of the same session is not this card's outcome.
    _step(state="done", step="merge")
    assert len(_outcomes(bus)) == 2


def test_the_outcome_of_a_merge_into_an_open_pr(client, work, monkeypatch, bus):
    _armed(monkeypatch, "merge")
    work[LIVE] = {"pr": {"number": 9, "url": "https://x/pull/9", "state": "OPEN"}}
    cid = _report(client).json()["card"]["id"]
    client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "far": "merge"},
    )
    _step(state="running", step="pr", url="https://x/pull/9")
    _step(state="done", step="merge")
    assert _outcomes(bus) == [
        ("PR #9 is open into main", False),
        ("PR #9 merged into main", True),
    ]


def test_a_ship_that_stops_says_why(client, work, monkeypatch, bus):
    _armed(monkeypatch, "pr")
    cid = _report(client).json()["card"]["id"]
    client.post(
        "/api/todo/review/%s/verdict" % cid, json={"verdict": "looks_good", "far": "pr"}
    )
    _step(state="halted", step="push", reason="needs gh or a GitHub token")
    # Half done: which steps happened, and the card is back offering the rest.
    assert _outcomes(bus) == [
        (
            "Committed and pushed. Not done: open the PR "
            "(needs gh or a GitHub token).",
            True,
        )
    ]
    (card,) = _cards(client)
    assert card["id"] == cid and card["verdict"]["state"] == "open"
    half = card["verdict"]["half"]
    assert half["far"] == "pr" and half["done"] == ["commit", "push"]
    assert half["rest"] == ["pr"]


def test_a_ship_that_already_finished_says_so_at_once(client, work, monkeypatch, bus):
    async def arm(title, payload=None):
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    monkeypatch.setattr(
        _autopilot, "get", lambda t: {"depth": "commit", "state": "done", "step": ""}
    )
    cid = _report(client).json()["card"]["id"]
    client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "far": "commit"},
    )
    assert _outcomes(bus) == [("Committed on mindflock/zz-review-live", True)]


def test_looks_good_refuses_when_the_ship_cant_start(client, work, monkeypatch):
    async def arm(title, payload=None):
        return JSONResponse({"error": "workspace not ready"}, status_code=409)

    monkeypatch.setattr(server, "instance_ship_now", arm)
    monkeypatch.setattr(_autopilot, "get", lambda t: {"depth": "push"})
    cid = _report(client).json()["card"]["id"]
    r = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "far": "push"},
    )
    assert r.status_code == 409 and "workspace not ready" in r.json()["error"]
    assert R.open_count() == 1


def test_send_back_leaves_a_note_with_the_failures(client, work, bus):
    cid = _report(
        client,
        claims=[
            {"text": "Export handles empty", "result": "fail", "evidence": "KeyError"}
        ],
        how_to_check=[{"text": "Click Export", "expect": "a CSV"}, {"text": "ok one"}],
    ).json()["card"]["id"]
    client.post("/api/todo/review/%s/step" % cid, json={"index": 0, "result": "doesnt"})
    r = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "send_back", "note": "the button is grey"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["card"]["verdict"]["state"] == "sent_back"
    msgs = mailbox.fetch(LIVE, unread_only=False, limit=10)["messages"]
    assert len(msgs) == 1 and msgs[0]["kind"] == mailbox.NOTE_KIND
    text = msgs[0]["text"]
    assert "sent it back" in text and "the button is grey" in text
    assert "Click Export (expected: a CSV)" in text and "ok one" not in text
    assert "Export handles empty (KeyError)" in text
    assert "mcp__mindflock__report_result" in text
    assert R.open_count() == 0
    # The agent's next turn is its answer: the card is back.
    R.on_turn_end(LIVE)
    assert R.open_count() == 1


def test_send_back_says_when_a_sleeping_or_queued_session_gets_the_note(
    client, work, monkeypatch
):
    """Judge 8 daily, finding 6: "Sent back to api-docs." while api-docs
    slept behind a full slot, so the note waited in line. The line says when
    the note gets there; the note is left once, whatever the line says."""
    from backend.web.core import launch_gate as G
    from backend.web.core import sleep as S

    state = {"asleep": False, "waiting": None, "queued": [], "room": 3}
    monkeypatch.setattr(S, "is_sleeping", lambda t: state["asleep"])
    monkeypatch.setattr(G, "waiting", lambda t: state["waiting"])
    monkeypatch.setattr(G, "items", lambda: list(state["queued"]))
    monkeypatch.setattr(G, "room", lambda now=None: state["room"])

    def send_back():
        cid = _report(client).json()["card"]["id"]
        r = client.post(
            "/api/todo/review/%s/verdict" % cid,
            json={"verdict": "send_back", "note": "the button is grey"},
        )
        assert r.status_code == 200, r.text
        return r.json()["detail"]

    assert send_back() == "Sent back to %s." % LIVE
    state.update(asleep=True)
    assert (
        send_back() == "Sent back. %s is asleep: it wakes and reads your note." % LIVE
    )
    # Asleep, and every slot is taken: one waits ahead of it.
    state.update(room=0, queued=[{"title": "other"}])
    assert send_back() == (
        "Sent back. %s is asleep and waits for a free slot (1 ahead): it gets "
        "your note as soon as it has one." % LIVE
    )
    state.update(queued=[])
    assert "(next)" in send_back()
    # Already in the launch gate's queue, second in line.
    state.update(waiting={"title": LIVE, "position": 2})
    assert send_back() == (
        "Sent back. %s waits for a free slot (1 ahead): it gets your note as "
        "soon as it has one." % LIVE
    )
    # Nothing is sent twice: one note per Send back, none extra for a wake.
    msgs = mailbox.fetch(LIVE, unread_only=False, limit=20)["messages"]
    assert len(msgs) == 5 and all(m["kind"] == mailbox.NOTE_KIND for m in msgs)


def test_send_back_to_a_closed_session_is_refused(client, work, monkeypatch):
    cid = _report(client).json()["card"]["id"]
    monkeypatch.delitem(server.ENGINE.instances, LIVE)
    r = client.post("/api/todo/review/%s/verdict" % cid, json={"verdict": "send_back"})
    assert r.status_code == 409 and r.json()["code"] == "gone"


def test_send_back_without_a_note_is_refused_with_a_readable_line(client, work):
    # SPEC §6.3: a No that sends work back always carries a why, on every
    # surface (the card, the phone, the CLI) — the server says so.
    cid = _report(client).json()["card"]["id"]
    for body in ({"verdict": "send_back"}, {"verdict": "send_back", "note": "  "}):
        r = client.post("/api/todo/review/%s/verdict" % cid, json=body)
        assert r.status_code == 400 and r.json()["code"] == "note_required"
        assert r.json()["error"] == (
            "Say why: %s reads your note, fixes it, and the card comes back" % LIVE
        )
    assert mailbox.fetch(LIVE, unread_only=False, limit=10)["messages"] == []
    assert R.open_count() == 1
    r = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "send_back", "note": "I don't like it, try again"},
    )
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------- #
# Have an agent check (independent)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def created(monkeypatch):
    calls = []

    async def fake(payload, **kw):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", fake)
    return calls


def test_independent_check_end_to_end(client, files, work, created, monkeypatch):
    cid = _report(
        client,
        claims=[
            {"text": "tests pass", "evidence": "3 passed"},
            {"text": "docs updated"},
        ],
        how_to_check=[{"text": "Click Export", "expect": "a CSV"}],
    ).json()["card"]["id"]
    r = client.post("/api/todo/review/%s/check" % cid)
    assert r.status_code == 200, r.text
    body = r.json()
    checker = body["session"]
    assert checker.startswith("check-review-")
    assert body["card"]["check"]["state"] == "working"
    (payload,) = created
    assert payload["repo_path"] == files.folder
    assert payload["base_ref"] == "a" * 40 and payload["base_branch"] == "main"
    task = payload["prompt"]
    assert "1. tests pass — its evidence: 3 passed" in task
    assert "2. docs updated — its evidence: none (claim only)" in task
    assert "Click Export → expect: a CSV" in task
    assert "Do not commit, push or open a pull request" in task
    assert "report_result" in task and cid in task
    # A second check while it's working is refused.
    monkeypatch.setitem(server.ENGINE.instances, checker, _Inst(checker))
    r = client.post("/api/todo/review/%s/check" % cid)
    assert r.status_code == 409 and r.json()["code"] == "busy"
    # The checker's own turn end files no card of its own.
    R.on_turn_end(checker)
    assert len(_cards(client)) == 1
    # Its report lands on the card as independent evidence.
    r = _report(
        client,
        session=checker,
        summary="One claim holds, one doesn't.",
        claims=[
            {
                "text": "tests pass",
                "result": "pass",
                "evidence": "3 passed",
                "how": "pytest",
            },
            {"text": "docs updated", "result": "fail", "evidence": "README unchanged"},
            {"text": "lint fails", "result": "fail", "evidence": "E501"},
        ],
    )
    assert r.status_code == 200 and r.json()["kind"] == "check"
    (card,) = _cards(client)
    assert [c["evidence"]["by"] for c in card["claims"]] == ["independent"] * 3
    assert card["claims"][1]["evidence"]["result"] == "fail"
    assert card["claims"][0]["agent_evidence"]["by"] == "agent"
    assert card["claims"][2]["text"] == "lint fails"  # found by the checker
    assert card["check"]["state"] == "done" and card["check"]["session"] == checker


def test_a_checker_that_goes_away_leaves_the_check_stopped(client, work, created):
    cid = _report(client).json()["card"]["id"]
    checker = client.post("/api/todo/review/%s/check" % cid).json()["session"]
    R.on_deleted(checker)
    assert _cards(client)[0]["check"]["state"] == "stopped"
    assert R.checker_card(checker) == ""


def test_check_failures(client, work, monkeypatch):
    cid = _report(client).json()["card"]["id"]

    async def boom(payload, **kw):
        return 500, {"error": "no slots"}

    monkeypatch.setattr(session_create, "create_result", boom)
    r = client.post("/api/todo/review/%s/check" % cid)
    assert r.status_code == 502 and "no slots" in r.json()["error"]
    assert client.post("/api/todo/review/rv_none/check").status_code == 404


# --------------------------------------------------------------------------- #
# Session close, the slow scan, the event worker
# --------------------------------------------------------------------------- #
def test_session_close_keeps_unshipped_work(client, work):
    _report(client)
    R.on_deleted(LIVE)
    (card,) = _cards(client)
    assert card["closed"] is None


def test_a_session_moved_away_takes_its_card_with_it(client, work):
    """Its unshipped work went to the other computer: the card here closes
    (a plain close keeps it, above), saying where the session went."""
    _report(client)
    R.on_moved(LIVE, "mac-mini")
    assert _cards(client) == []
    assert _cards(client, all_=True)[0]["closed"] == "moved to mac-mini"


def test_session_close_with_nothing_unshipped_closes(client, work):
    R.on_turn_end(LIVE)
    with R._LOCK:
        data = R._load()
        for c in data["cards"].values():
            c["ahead"] = 0
        R._save(data)
    R.on_deleted(LIVE)
    assert _cards(client) == []
    assert _cards(client, all_=True)[0]["closed"] == "session_closed"


def test_a_deleted_session_takes_its_card_and_reopen_brings_it_back(client, work, bus):
    """The lead's ruling: Delete means the person is done with it, so its
    "does it look right?" leaves Needs you, unshipped work or not (a Yes
    there had nothing left to act on); Reopen brings it back as it was. A
    plain Close keeps it (above). core.session_end says which it was: a
    Close's event carries {"closed": true}, a Delete's does not."""
    _report(client)
    R.handle({"event": "session.deleted", "session": LIVE, "data": {"closed": True}})
    (card,) = _cards(client)
    assert card["closed"] is None
    R.handle({"event": "session.deleted", "session": LIVE, "data": None})
    assert _cards(client) == []
    assert _cards(client, all_=True)[0]["closed"] == R.DELETED
    # Moved to Trash, then forgotten: nothing brings it back but Reopen.
    R.handle({"event": "session.deleted", "session": LIVE, "data": {"cleaned": True}})
    assert _cards(client) == []
    del bus[:]
    R.on_reopened(LIVE)
    (card,) = _cards(client)
    assert card["closed"] is None and card["verdict"]["state"] == "open"
    # Back without a "ready for you to check" notice: the person reopened it.
    assert [e["new"] for e in bus if e["event"] == "todo.review"] == ["changed"]


def test_reopen_brings_back_only_what_a_delete_closed(client, work):
    R.on_turn_end(LIVE)
    with R._LOCK:
        data = R._load()
        for c in data["cards"].values():
            c["ahead"] = 0
        R._save(data)
    R.on_deleted(LIVE)  # a Close with nothing unshipped: it closes for good
    R.on_reopened(LIVE)
    assert _cards(client) == []
    assert _cards(client, all_=True)[0]["closed"] == "session_closed"


def test_reconcile_files_idle_unseen_work_once(client, work, monkeypatch):
    rows = [
        {
            "title": LIVE,
            "parent": "",
            "activity": "idle",
            "branch": "b",
            "diff_stat": {"files": 2, "additions": 3, "deletions": 1},
            "pr_merged": False,
        },
        {"title": "zz-busy", "activity": "running", "diff_stat": {"files": 1}},
        {"title": "zz-clean", "activity": "idle", "diff_stat": {"files": 0}},
    ]
    monkeypatch.setattr(E, "sessions_snapshot", lambda: [dict(r) for r in rows])
    probes = []
    real = R.probe
    monkeypatch.setattr(R, "probe", lambda t: probes.append(t) or real(t))
    assert R.reconcile() == 1
    assert probes == [LIVE] and R.open_count() == 1
    assert R.reconcile() == 0  # nothing moved: no second probe


def test_event_handler_routes(client, work):
    R.handle({"event": "session.turn_ended", "session": LIVE, "ts": 77.0})
    assert _cards(client)[0]["finished_at"] == 77.0
    R.handle(
        {
            "event": "session.pr_state_changed",
            "session": LIVE,
            "new": "OPEN",
            "data": {"url": "https://x/pull/3"},
        }
    )
    assert _cards(client)[0]["pr"] == {
        "number": 3,
        "url": "https://x/pull/3",
        "state": "OPEN",
    }
    R.handle({"event": "session.turn_ended", "session": "dev::far"})  # remote: ignored


def test_unreadable_file_reads_as_empty(client, files, work):
    files.review.write_text("{not json", encoding="utf-8")
    assert _cards(client) == [] and R.open_count() == 0
    R.on_turn_end(LIVE)
    assert R.open_count() == 1


# --------------------------------------------------------------------------- #
# The real git probe
# --------------------------------------------------------------------------- #
def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd)] + list(args), check=True, capture_output=True, text=True
    ).stdout.strip()


def test_probe_counts_commits_beyond_base(files, tmp_path, monkeypatch):
    repo = tmp_path / "wt"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("one\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "a.txt").write_text("one\ntwo\nthree\n")
    (repo / "b.txt").write_text("new\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "work 1")
    (repo / "b.txt").write_text("newer\n")
    _git(repo, "commit", "-qam", "work 2")
    inst = _Inst(LIVE, wt=str(repo))
    monkeypatch.setitem(server.ENGINE.instances, LIVE, inst)
    monkeypatch.setattr(
        E,
        "sessions_snapshot",
        lambda: [
            {
                "title": LIVE,
                "task_headline": "Do the thing",
                "last_say": "Did it.",
                "pr_url": "https://github.com/o/r/pull/9",
            }
        ],
    )
    p = R.probe(LIVE)
    assert p["branch"] == "feature" and p["base"] == "main"
    assert p["ahead"] == 2 and p["head"] == _git(repo, "rev-parse", "HEAD")
    assert p["diff"] == {"files": 2, "added": 3, "removed": 0}
    assert p["title"] == "Do the thing" and p["say"] == "Did it."
    assert p["pr"] == {
        "number": 9,
        "url": "https://github.com/o/r/pull/9",
        "state": "OPEN",
    }
    assert p["parent"] == "" and p["repo"] == str(repo)
    assert R.probe("zz-review-nobody") is None


def test_a_rename_moves_the_card_its_id_and_its_check(client, work):
    card = _report(client, claims=[{"text": "a", "evidence": "ok"}]).json()["card"]
    with R._LOCK:
        data = R._load()
        data["cards"][card["id"]]["check"] = {"session": LIVE, "state": "working"}
        data["checkers"][LIVE] = card["id"]
        R._save(data)
    R.rename_session(LIVE, "renamed-" + LIVE)
    data = R._load()
    nid = R.card_id("renamed-" + LIVE, card["branch"])
    assert card["id"] not in data["cards"] and nid in data["cards"]
    moved = data["cards"][nid]
    assert moved["id"] == nid and moved["session"] == "renamed-" + LIVE
    assert moved["check"]["session"] == "renamed-" + LIVE
    assert data["checkers"] == {"renamed-" + LIVE: nid}


# --------------------------------------------------------------------------- #
# Undo: only what changed nothing outside the card can be reopened
# --------------------------------------------------------------------------- #
def test_reopen_takes_back_a_looks_good_that_shipped_nothing(client, work, bus):
    cid = _report(client).json()["card"]["id"]
    url = "/api/todo/review/%s/verdict" % cid
    assert client.post(url, json={"verdict": "looks_good"}).json()["shipping"] is None
    assert R.open_count() == 0
    r = client.post(url, json={"verdict": "reopen"})
    assert r.status_code == 200, r.text
    assert r.json()["card"]["verdict"]["state"] == "open"
    assert R.open_count() == 1
    assert [c["id"] for c in _cards(client)] == [cid]
    # Reopening an open card changes nothing and is not an error.
    assert client.post(url, json={"verdict": "reopen"}).status_code == 200


def test_reopen_takes_back_a_dismiss(client, work):
    cid = _report(client).json()["card"]["id"]
    url = "/api/todo/review/%s/verdict" % cid
    client.post(url, json={"verdict": "dismiss"})
    assert R.open_count() == 0
    assert client.post(url, json={"verdict": "reopen"}).status_code == 200
    assert R.open_count() == 1


def test_reopen_refuses_what_already_left_the_card(client, work, monkeypatch):
    async def arm(title, payload=None):
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    # A Send back typed its note into the agent.
    cid = _report(client).json()["card"]["id"]
    url = "/api/todo/review/%s/verdict" % cid
    client.post(url, json={"verdict": "send_back", "note": "grey button"})
    r = client.post(url, json={"verdict": "reopen"})
    assert r.status_code == 409 and r.json()["code"] == "not_reversible"
    # A Looks good with Fast-track on has started shipping.
    R.on_turn_end(LIVE)
    monkeypatch.setattr(_autopilot, "get", lambda t: {"depth": "pr"})
    got = client.post(url, json={"verdict": "looks_good", "far": "pr"}).json()
    assert got["shipping"] == "pr"
    r = client.post(url, json={"verdict": "reopen"})
    assert r.status_code == 409 and r.json()["code"] == "not_reversible"
    assert R.open_count() == 0


# --------------------------------------------------------------------------- #
# T-177: the one button carries the work only as far as it said
# --------------------------------------------------------------------------- #
def _route(monkeypatch, fn):
    """The session's autopilot record (both readers: ``files`` makes
    ``snapshot`` read ``get``)."""
    monkeypatch.setattr(_autopilot, "get", fn)


def _shipper(monkeypatch, calls, delay=0.0):
    async def ship_now(title, payload=None):
        if delay:
            await asyncio.sleep(delay)
        calls.append((title, dict(payload or {})))
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", ship_now)


def _needs_you_card(client):
    cards = client.get("/api/decisions").json()["cards"]
    (card,) = [c for c in cards if c["kind"] == "review"]
    return card


def _press(client, card, **over):
    body = {
        "far": card["review"]["far"],
        "words": {"label": card["yes"]["label"], "effect": card["yes"]["effect"]},
    }
    body.update(over)
    return client.post(
        "/api/decisions/%s/%s" % (card["id"], card["yes"]["op"]), json=body
    )


def test_the_card_carries_it_as_far_as_its_button_said(client, work, monkeypatch):
    calls = []
    _shipper(monkeypatch, calls)
    _route(monkeypatch, lambda t: {"depth": "pr", "base": "main"})
    _report(client)
    card = _needs_you_card(client)
    assert card["yes"]["label"] == "Looks great: commit, push, open PR"
    r = _press(client, card)
    assert r.status_code == 200, r.text
    assert calls == [(LIVE, {"lane": "pr"})]
    assert "opening a PR into main" in r.json()["outcome"]


def test_a_route_changed_between_showing_and_pressing_asks_again(
    client, work, monkeypatch
):
    calls = []
    _shipper(monkeypatch, calls)
    depth = {"d": "pr"}
    _route(monkeypatch, lambda t: {"depth": depth["d"]})
    _report(client)
    card = _needs_you_card(client)
    depth["d"] = "merge"  # changed in another window after the card was drawn
    r = _press(client, card)
    assert r.status_code == 409 and r.json()["code"] == "changed"
    assert r.json()["far"] == "merge"
    assert "merge when green" in r.json()["error"]
    assert calls == [] and R.open_count() == 1  # nothing sent, still asks
    # Read again and pressed again: it goes, as far as it now says.
    card = _needs_you_card(client)
    assert card["yes"]["label"].endswith("merge when green")
    assert _press(client, card).status_code == 200
    assert calls == [(LIVE, {"lane": "merge"})]


def test_a_chip_changed_elsewhere_asks_again(client, work, monkeypatch):
    calls = []
    _shipper(monkeypatch, calls)
    _route(monkeypatch, lambda t: {"depth": "commit"})
    _report(client)
    card = _needs_you_card(client)
    r = client.post("/api/carry/cards/%s" % card["id"], json={"far": "pr"})
    assert r.status_code == 200
    assert r.json()["card"]["yes"]["label"] == "Looks great: commit, push, open PR"
    assert r.json()["card"]["review"]["far_rule"] == "this card only"
    # The window that still shows "commit" presses: nothing goes further.
    r = _press(client, card)
    assert r.status_code == 409 and r.json()["code"] == "changed"
    assert calls == []


def test_a_press_that_does_not_say_how_far_is_refused_when_it_would_ship(
    client, work, monkeypatch
):
    calls = []
    _shipper(monkeypatch, calls)
    _route(monkeypatch, lambda t: {"depth": "push"})
    _report(client)
    card = _needs_you_card(client)
    r = client.post("/api/decisions/%s/yes" % card["id"], json={})
    assert r.status_code == 409 and r.json()["code"] == "say_far"
    assert calls == []


def test_mark_it_reviewed_on_the_chip_ships_nothing(client, work, monkeypatch):
    calls = []
    _shipper(monkeypatch, calls)
    _route(monkeypatch, lambda t: {"depth": "pr"})
    _report(client)
    card = _needs_you_card(client)
    card = client.post("/api/carry/cards/%s" % card["id"], json={"far": ""}).json()[
        "card"
    ]
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["outward"] is False
    r = _press(client, card)
    assert r.status_code == 200
    assert calls == []
    assert r.json()["outcome"] == R.NOTHING_SHIPS


def test_pressed_twice_it_is_done_once(client, work, monkeypatch):
    calls = []
    _shipper(monkeypatch, calls, delay=0.05)
    _route(monkeypatch, lambda t: {"depth": "pr"})
    cid = _report(client).json()["card"]["id"]

    async def both():
        return await asyncio.gather(
            R.set_verdict(cid, "looks_good", far="pr"),
            R.set_verdict(cid, "looks_good", far="pr"),
        )

    first, second = asyncio.run(both())
    assert calls == [(LIVE, {"lane": "pr"})]
    assert first["shipping"] == "pr" and not first.get("already")
    assert second["already"] is True
    # And a press after it landed: answered once, said so.
    assert not [c for c in D.decisions() if c["kind"] == "review"]
    r = client.post(
        "/api/todo/review/%s/verdict" % cid, json={"verdict": "looks_good", "far": "pr"}
    )
    assert r.status_code == 200 and r.json()["already"] is True
    assert len(calls) == 1


def test_half_done_offers_only_the_rest(client, work, monkeypatch, bus):
    calls = []
    _shipper(monkeypatch, calls)
    rec = {"depth": "pr"}
    _route(monkeypatch, lambda t: dict(rec))
    _report(client)
    card = _needs_you_card(client)
    assert _press(client, card).status_code == 200
    # It committed and pushed, then the PR could not be opened.
    rec.update(state="halted", step="push", commits=1, reason="gh refused")
    _step(state="halted", step="push", reason="gh refused")
    rest = _needs_you_card(client)
    assert rest["id"] != card["id"]
    assert (
        rest["headline"] == "Committed and pushed. Not done: open the PR (gh refused)."
    )
    assert rest["yes"]["label"] == "Do the rest: open PR"
    assert rest["no"]["label"] == "Leave it here"
    r = _press(client, rest)
    assert r.status_code == 200, r.text
    assert calls == [(LIVE, {"lane": "pr"}), (LIVE, {"lane": "pr"})]
    assert r.json()["outcome"] == "Doing the rest: open PR"


def test_a_yes_after_a_merge_by_hand_says_already_merged_and_ships_nothing(
    client, work, monkeypatch
):
    """Judge 11, finding 2: merged in a terminal, then Yes on the card that
    still said "Looks great: commit" → "Shipping failed … the agent finished
    without changing anything". Now nothing is shipped and the Yes says
    "Already merged", with where the work goes on to."""
    from backend.web.core import work_open_driver as wod

    calls = []

    async def arm(title, payload=None):
        calls.append((title, payload))
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", arm)
    monkeypatch.setattr(_autopilot, "get", lambda t: {"depth": "commit"})
    cid = _report(client).json()["card"]["id"]
    monkeypatch.setattr(wod, "merged_here", lambda title: title == LIVE)
    monkeypatch.setattr(
        wod,
        "already_merged_line",
        lambda title, item=None: "Already merged: %s goes on to its live check" % title,
    )
    r = client.post(
        "/api/todo/review/%s/verdict" % cid,
        json={"verdict": "looks_good", "far": "commit"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert calls == [] and body["shipping"] is None
    assert body["detail"] == "Already merged: %s goes on to its live check" % LIVE
    assert body["card"]["verdict"]["state"] == "looks_good"
    assert R.open_count() == 0


def test_the_claim_is_the_agents_words_as_they_read(monkeypatch):
    """The card's claim keeps code and commit ids (core.spoken.written_for);
    the row's ``last_say`` (for the ear) only when nothing else is known."""
    from backend.web.core import spoken

    row = {"last_say": "I committed the changes as on ."}
    monkeypatch.setattr(
        spoken, "written_for", lambda t, i: "I committed it as af57b29."
    )
    assert R._said(LIVE, _Inst(LIVE), row) == "I committed it as af57b29."
    monkeypatch.setattr(spoken, "written_for", lambda t, i: None)
    assert R._said(LIVE, _Inst(LIVE), row) == "I committed the changes as on ."
    assert R._said(LIVE, _Inst(LIVE), {}) == ""


def test_a_top_level_report_reaches_its_project(client, work, monkeypatch):
    """A session with no parent reports here, not through the message
    route: its report still reaches core.projects (a first report proposes
    the finish line)."""
    from backend.web.core import projects as _projects

    got = []
    monkeypatch.setattr(_projects, "note_report", lambda *a, **k: got.append((a, k)))
    work[LIVE] = {"ahead": 0}
    _report(client, claims=[{"text": "Export button added", "evidence": "3 passed"}])
    assert len(got) == 1
    (title, data, summary), _ = got[0]
    assert title == LIVE and data["claims"][0]["text"] == "Export button added"


# --------------------------------------------------------------------------- #
# The card at once on the agent's own finish (newcomer walk, N4)
# --------------------------------------------------------------------------- #
def _finishing(withdrawn=False):
    R.handle(
        {
            "event": "session.turn_finishing",
            "session": LIVE,
            "data": {"withdrawn": withdrawn},
        }
    )


def test_the_early_finish_files_the_card_at_once_and_the_push_waits(client, work, bus):
    _finishing()
    (card,) = _cards(client)
    assert card["session"] == LIVE
    news = _reviews(bus)
    assert [e["new"] for e in news] == ["changed"], "no push before it is confirmed"
    assert news[0]["data"]["reason"] == "early"
    # The dwell confirms it: now it is news (the push rule keys on "ready").
    R.handle({"event": "session.turn_ended", "session": LIVE})
    assert [e["new"] for e in _reviews(bus)] == ["changed", "ready"]
    (card,) = _cards(client)
    # Confirmed, a working reading no longer takes it back.
    _finishing(withdrawn=True)
    assert len(_cards(client)) == 1


def test_working_again_takes_the_early_card_back(client, work, bus):
    _finishing()
    assert len(_cards(client)) == 1
    _finishing(withdrawn=True)
    assert _cards(client) == []
    assert not any(e["new"] == "ready" for e in _reviews(bus))


def test_the_early_finish_never_touches_a_card_already_there(client, work, bus):
    R.on_turn_end(LIVE)
    before = _reviews(bus)[:]
    _finishing()
    _finishing(withdrawn=True)
    assert len(_cards(client)) == 1, "a card from a confirmed end stays"
    assert _reviews(bus) == before
