"""The work box's four destinations (routes/work.py, SPEC §8.2). Never a real
model: the router's pick runs with an ``ask`` that refuses, so only names and
word overlap answer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.web.core import idea_backlog as ib
from backend.web.core import prompt_router as pr

ROWS = [
    {
        "title": "flaky-ci",
        "program": "claude",
        "repo": "acme-web",
        "branch": "fix/flaky-date-picker",
        "task_headline": "Fix the flaky date picker test",
        "activity": "limit",
        "queue": {"limited_until": 1798150800.0},
    },
    {
        "title": "api-auth",
        "program": "/usr/local/bin/codex --full-auto",
        "repo": "acme-api",
        "task_headline": "Password reset tokens",
        "activity": "working",
    },
    {"title": "docs", "program": "claude", "repo": "acme", "task_headline": "Docs"},
]


def no_model(prompt):
    raise RuntimeError("no model in tests")


@pytest.fixture
def client(monkeypatch):
    from backend.web import server
    from backend.web.routes import work

    monkeypatch.setattr(work, "_session_rows", lambda request: ROWS)
    monkeypatch.setattr(
        work, "_route", lambda text, rows: pr.route(text, rows, ask=no_model)
    )
    monkeypatch.setattr(work, "_default_agent", lambda: "claude")
    monkeypatch.setattr(work, "_projects", lambda: [])
    monkeypatch.setattr(work, "_likely", lambda rows, projects: None)
    monkeypatch.setattr(
        work,
        "_guess",
        lambda text: {"kind": "repo", "path": "/r/acme", "name": "acme", "why": "x"},
    )
    return TestClient(server.app)


def test_a_task_matched_on_its_words_offers_that_session_first(client):
    r = client.post(
        "/api/work/destinations", json={"text": "fix the flaky date picker test"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    m = body["match"]
    assert m["title"] == "flaky-ci"
    assert m["why"] == "Matched on its task's words"
    assert m["agent"] == "claude"
    # stopped at its limit: the box asks "flaky-ci waits until …" before sending
    assert m["activity"] == "limit" and m["limited_until"] == 1798150800.0
    assert [o["title"] for o in body["others"]] and "flaky-ci" not in [
        o["title"] for o in body["others"]
    ]
    assert body["lines"] == 1


def test_a_named_session_says_you_named_it_and_is_preselected(client):
    body = client.post(
        "/api/work/destinations", json={"text": "@api-auth use the new error format"}
    ).json()
    assert body["match"]["title"] == "api-auth"
    assert body["match"]["why"] == "You named it"
    assert body["match"]["confidence"] == "high"
    assert body["match"]["agent"] == "codex"  # the program's name, not its path
    assert body["preselect"] == "send"
    assert body["text"] == "Use the new error format"  # the name taken off
    assert "repo" not in body  # a sure pick needs no place guess


def test_new_always_starts_a_new_session(client):
    body = client.post(
        "/api/work/destinations",
        json={"text": "@api-auth use the new error format", "place": "new"},
    ).json()
    assert body["match"]["title"] == "api-auth"  # still shown as a hint
    assert body["preselect"] == "new"


def test_always_ask_before_sending_never_preselects_a_send(client):
    pr.set_ask_first(True)
    body = client.post(
        "/api/work/destinations", json={"text": "@api-auth use the new error format"}
    ).json()
    assert body["ask_first"] is True
    assert body["preselect"] == "new"


def test_no_match_offers_a_new_session_where_it_would_start(client):
    body = client.post(
        "/api/work/destinations", json={"text": "build a weather station dashboard"}
    ).json()
    assert body["match"] is None
    assert body["preselect"] == "new"
    assert body["repo"]["path"] == "/r/acme"
    assert body["agent"] == "claude"
    assert {o["title"] for o in body["others"]} == {"flaky-ci", "api-auth", "docs"}


def test_the_ideas_rule_follows_the_switch(client):
    ib.put_settings({"auto": False})
    off = client.post("/api/work/destinations", json={"text": "someday: dark mode"})
    assert off.json()["idea"] == {
        "auto": False,
        "rule": "Kept in Your list until you start it",
    }
    ib.put_settings({"auto": True, "session_limit": 50})
    on = client.post("/api/work/destinations", json={"text": "someday: dark mode"})
    assert on.json()["idea"] == {
        "auto": True,
        "rule": "Starts by itself when Claude is under 50%",
    }


def test_several_lines_are_counted(client):
    body = client.post(
        "/api/work/destinations",
        json={"text": "dark mode\n\n  export to CSV\nrefund emails\n"},
    ).json()
    assert body["lines"] == 3


def test_bad_bodies(client):
    assert client.post("/api/work/destinations", json={"text": "  "}).status_code == 400
    r = client.post("/api/work/destinations", json={"text": "x", "place": "phone"})
    assert r.status_code == 400 and r.json()["field"] == "place"


# --------------------------------------------------------------------------- #
# The project you are in (core.work_place; newcomer judge N1 and N3)
# --------------------------------------------------------------------------- #
PLACED = [
    {
        "title": "write-tests-delete-button",
        "program": "claude",
        "repo": "todo-app",
        "path": "/w/todo-app",
        "task_headline": "Write tests for delete button",
    },
    {
        "title": "add-footer-year",
        "program": "claude",
        "repo": "site",
        "path": "/w/site",
        "task_headline": "Add footer with year",
    },
    {"title": "ask", "program": "claude", "path": "/g/ask", "general": True},
]
GENERAL = {"kind": "general", "path": "", "name": "General", "why": "x"}
TWO = [{"path": "/w/todo-app", "name": "todo-app"}, {"path": "/w/site", "name": "site"}]


@pytest.fixture
def placed(monkeypatch):
    from backend.web import server
    from backend.web.routes import work

    monkeypatch.setattr(work, "_session_rows", lambda request: PLACED)
    monkeypatch.setattr(
        work, "_route", lambda text, rows: pr.route(text, rows, ask=no_model)
    )
    monkeypatch.setattr(work, "_default_agent", lambda: "claude")
    state = {"guess": dict(GENERAL, confident=False), "projects": TWO}
    monkeypatch.setattr(work, "_guess", lambda text: state["guess"])
    monkeypatch.setattr(work, "_projects", lambda: state["projects"])
    monkeypatch.setattr(work._place, "last_used_path", lambda: state.get("last", ""))
    c = TestClient(server.app)
    c.state = state
    return c


def _ask(c, text, **extra):
    r = c.post("/api/work/destinations", json=dict(text=text, **extra))
    assert r.status_code == 200, r.text
    return r.json()


def test_a_weak_word_match_starts_a_new_session_in_the_project_you_are_in(placed):
    body = _ask(
        placed, "Update the dependencies and run the tests", here="add-footer-year"
    )
    # "tests" is a word every task says (D4): it matches no session; the
    # session can still be picked under "Wrong one?".
    assert body["match"] is None
    assert "write-tests-delete-button" in [o["title"] for o in body["others"]]
    assert body["preselect"] == "new"
    assert body["repo"]["path"] == "/w/site"
    assert body["repo"]["why"] == "the project you are in"


def test_a_schedule_runs_in_the_project_you_are_in(placed):
    body = _ask(placed, "Clean out old log files", here="write-tests-delete-button")
    assert body["schedule"]["repo"]["path"] == "/w/todo-app"
    assert body["schedule"]["folders"] == TWO


def test_a_schedule_with_two_projects_and_none_in_focus_asks_for_the_folder(placed):
    body = _ask(placed, "Clean out old log files")
    assert body["schedule"]["repo"] is None  # the box asks, on the spot
    assert [f["name"] for f in body["schedule"]["folders"]] == ["todo-app", "site"]


def test_a_general_session_in_focus_is_no_project(placed):
    body = _ask(placed, "Clean out old log files", here="ask")
    assert body["schedule"]["repo"] is None
    assert body["repo"]["kind"] == "general"


def test_a_schedule_with_one_project_runs_there(placed):
    placed.state["projects"] = TWO[:1]
    body = _ask(placed, "Clean out old log files")
    assert body["schedule"]["repo"]["path"] == "/w/todo-app"
    assert body["schedule"]["repo"]["why"] == "your only project"


def test_a_project_named_in_the_task_beats_the_one_you_are_in(placed):
    placed.state["guess"] = {
        "kind": "repo",
        "path": "/w/todo-app",
        "name": "todo-app",
        "why": "named in the prompt",
        "confident": True,
    }
    body = _ask(placed, "cut a release", here="add-footer-year")
    assert body["repo"]["path"] == "/w/todo-app"
    assert body["schedule"]["repo"]["path"] == "/w/todo-app"


# --------------------------------------------------------------------------- #
# Nothing in focus: the likely project (your only one, or clearly the last)
# --------------------------------------------------------------------------- #
def test_likely_project_is_the_only_one_or_the_one_clearly_used_last():
    from backend.web.core import work_place as wp

    assert wp.likely_project([]) is None
    assert wp.likely_project(TWO[:1])["why"] == "your only project"
    # Two projects: the last folder used, with no live session elsewhere.
    last = wp.likely_project(TWO, "/w/site/", ["/w/site"])
    assert last["path"] == "/w/site" and last["why"] == "the project you used last"
    assert wp.likely_project(TWO, "/w/site", ["/w/todo-app"]) is None  # not clear
    assert wp.likely_project(TWO, "/elsewhere", []) is None  # not a project
    assert wp.likely_project(TWO, "", []) is None


def test_live_paths_leave_general_sessions_out():
    from backend.web.core import work_place as wp

    assert wp.live_paths(PLACED) == ["/w/todo-app", "/w/site"]


def test_with_nothing_in_focus_new_work_with_no_clue_starts_in_the_last_project(
    placed, monkeypatch
):
    from backend.web.core.repo_guess import NOTHING_WHY
    from backend.web.routes import work

    placed.state["guess"] = dict(GENERAL, why=NOTHING_WHY, confident=False)
    placed.state["last"] = "/w/site"
    # Live sessions work in both projects: nothing is clearly last.
    body = _ask(placed, "Clean out old log files")
    assert body["repo"]["kind"] == "general"
    assert body["schedule"]["repo"] is None
    # Only the site's session is live: the last project is clear.
    only_site = [r for r in PLACED if r.get("path") != "/w/todo-app"]
    monkeypatch.setattr(work, "_session_rows", lambda request: only_site)
    body = _ask(placed, "Clean out old log files")
    assert body["repo"]["path"] == "/w/site"
    assert body["repo"]["why"] == "the project you used last"
    assert body["schedule"]["repo"]["path"] == "/w/site"


def test_with_nothing_in_focus_a_plainly_general_task_stays_general(placed):
    placed.state["projects"] = TWO[:1]
    placed.state["guess"] = dict(
        GENERAL, why="about the computer (“disk”)", confident=True
    )
    body = _ask(placed, "free up disk space")
    assert body["repo"]["kind"] == "general"
    # A schedule still needs a folder: your only project.
    assert body["schedule"]["repo"]["path"] == "/w/todo-app"


def test_shared_words_sure_of_a_working_session_go_there(client):
    # Judge 5 daily 2 once started a new session here because api-auth was
    # mid-turn. Busy is a note, not a reason for a second session for its
    # work (wave 1.36): sure words preselect it (the send is dialog-safe and
    # queues), and its row says what it is doing.
    body = client.post(
        "/api/work/destinations", json={"text": "password reset tokens expire too soon"}
    ).json()
    assert body["match"]["title"] == "api-auth"
    assert body["match"]["confidence"] == "high"
    assert body["preselect"] == "send"
    why = body["match"]["why"]
    assert why.endswith("api-auth is in the middle of a turn.")
    assert "starts a new session" not in why
