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
