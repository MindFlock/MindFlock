"""The follow-ups REST API (/api/followups…) and the manifest.

Routes are exercised over a bare FastAPI app holding the addon's router (no
lifespan: no scheduler), plus the real ``server.app`` for registration. The
store file and the To-do list live in tmp (see test_followup_store.py);
``runner.kick`` and ``runner.session_context`` are replaced so no route
reaches the engine."""

from __future__ import annotations

import json
import tempfile
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import RESERVED_EXTENSION_IDS
from backend.web.addons import assistant as A
from backend.web.addons.followup import FollowupAddon, runner
from backend.web.addons.followup import store as S
from backend.web.core import events as E


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FOLLOWUPS_FILE", str(tmp_path / "followups.json"))
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")
    kicks = []
    monkeypatch.setattr(runner, "kick", lambda: kicks.append(1))
    sessions = {}
    monkeypatch.setattr(runner, "session_context", lambda t: dict(sessions.get(t, {})))

    class Env:
        pass

    Env.kicks = kicks
    Env.sessions = sessions
    Env.path = tmp_path / "followups.json"
    return Env


@pytest.fixture()
def client(env):
    app = FastAPI()
    app.include_router(FollowupAddon().router)
    return TestClient(app)


@pytest.fixture()
def changed():
    seen = []

    def cb(e):
        if e["event"] == "addon.followup.changed":
            seen.append(e["data"])

    unsub = E.BUS.subscribe(cb)
    yield seen
    unsub()


def add(client, **body):
    body.setdefault("title", "Deploy v2")
    body.setdefault("question", "Did p95 drop?")
    body.setdefault("repo_path", tempfile.gettempdir())
    body.setdefault("when", "in 1h")
    r = client.post("/api/followups", json=body)
    assert r.status_code == 201, r.text
    return r.json()["followup"]


# --------------------------------------------------------------------------- #
# Manifest + registration
# --------------------------------------------------------------------------- #
def test_no_window_of_its_own_but_registered():
    """The To-do window holds the follow-ups: this addon adds no bar, pane or
    module of its own, only the API (and the To-do manifest declares the
    follow-up commands and the Add dialog: test_todo_api)."""
    assert FollowupAddon().extension() is None
    assert "followup" in RESERVED_EXTENSION_IDS
    addons = {
        a["id"]: a for a in TestClient(server.app).get("/api/addons").json()["addons"]
    }
    assert "followup" in addons and addons["followup"]["extension"] is None


def test_routes_are_on_the_real_app(env):
    r = TestClient(server.app).get("/api/followups/badge")
    assert r.status_code == 200 and r.json() == {"count": 0, "title": ""}


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #
def test_create_list_get(client, changed):
    row = add(client, tags=["perf"], links=["https://g/x"])
    assert row["status"] == "watching" and row["tags"] == ["perf"]
    assert changed[-1] == {"reason": "added", "id": row["id"], "status": "watching"}
    body = client.get("/api/followups").json()
    assert [f["id"] for f in body["followups"]] == [row["id"]]
    assert body["counts"] == {
        "watching": 1,
        "checking": 0,
        "needs_you": 0,
        "closed": 0,
        "due_24h": 1,
    }
    assert client.get("/api/followups/" + row["id"]).json()["followup"] == row
    assert client.get("/api/followups/nope").status_code == 404


def test_list_closed_and_limit(client):
    a = add(client, title="a")
    add(client, title="b", when="in 2h")
    client.post("/api/followups/%s/close" % a["id"], json={"outcome": "dropped"})
    assert [f["title"] for f in client.get("/api/followups").json()["followups"]] == [
        "b"
    ]
    rows = client.get("/api/followups?closed=1").json()["followups"]
    assert [f["title"] for f in rows] == ["b", "a"]
    assert len(client.get("/api/followups?closed=1&limit=1").json()["followups"]) == 1
    assert client.get("/api/followups?limit=x").status_code == 400
    assert client.get("/api/followups?limit=0").status_code == 400


@pytest.mark.parametrize(
    "body,needle",
    [
        ({"question": "q", "repo_path": "/r"}, "title is required"),
        (
            {"title": "t", "question": "q", "when": "someday", "repo_path": "/r"},
            "someday",
        ),
        ({"title": "t", "question": "q"}, "a session or a repo_path"),
        ({"title": "t", "question": "q", "mode": "command"}, "needs a command"),
    ],
)
def test_create_400(client, body, needle):
    r = client.post("/api/followups", json=body)
    assert r.status_code == 400 and needle in r.json()["error"]


def test_create_not_json_is_400(client):
    r = client.post("/api/followups", content=b"nope")
    assert r.status_code == 400 and "error" in r.json()


def test_you_and_command_modes_need_no_folder(client):
    assert add(client, mode="you", repo_path="")["mode"] == "you"
    row = add(client, mode="command", command="true", repo_path="")
    assert row["command"] == "true"


def test_session_fills_repo_branch_pr(client, env, tmp_path):
    env.sessions["api-worker"] = {
        "repo_path": str(tmp_path),
        "branch": "u/fix",
        "pr_url": "https://github.com/o/r/pull/7",
    }
    row = add(client, session="api-worker", repo_path="", branch="mine")
    assert row["repo_path"] == str(tmp_path)
    assert row["branch"] == "mine"  # given wins
    assert row["pr_url"] == "https://github.com/o/r/pull/7"
    # An agent check made in a session that isn't here, with no folder,
    # could never start: say so now, not hours later as a stalled check.
    r = client.post(
        "/api/followups", json={"title": "t", "question": "q", "session": "gone"}
    )
    assert r.status_code == 400 and "no session named 'gone'" in r.json()["error"]
    # With a folder it is fine: the session is kept as the origin.
    r = client.post(
        "/api/followups",
        json={
            "title": "t",
            "question": "q",
            "session": "gone",
            "repo_path": str(tmp_path),
        },
    )
    assert r.status_code == 201 and r.json()["followup"]["session"] == "gone"


def test_a_folder_that_doesnt_exist_is_refused_at_once(client, tmp_path):
    for body in (
        {"mode": "agent", "repo_path": str(tmp_path / "nope")},
        {"mode": "command", "command": "true", "cwd": str(tmp_path / "nope")},
    ):
        r = client.post("/api/followups", json={"title": "t", "question": "q", **body})
        assert r.status_code == 400 and "doesn't exist" in r.json()["error"], body
    row = add(client)
    r = client.patch(
        "/api/followups/" + row["id"], json={"cwd": str(tmp_path / "nope")}
    )
    assert r.status_code == 400


def test_a_tilde_folder_is_expanded(client, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "proj").mkdir()
    row = add(client, repo_path="~/proj")
    assert row["repo_path"] == str(tmp_path / "proj")


def test_patch(client):
    row = add(client)
    r = client.patch(
        "/api/followups/" + row["id"], json={"how": "grafana", "when": "in 3h"}
    )
    assert r.status_code == 200 and r.json()["followup"]["how"] == "grafana"
    assert client.patch("/api/followups/nope", json={}).status_code == 404
    r = client.patch("/api/followups/" + row["id"], json={"created_by": "agent"})
    assert r.status_code == 400
    client.post("/api/followups/%s/close" % row["id"], json={"outcome": "dropped"})
    r = client.patch("/api/followups/" + row["id"], json={"when": "in 1h"})
    assert r.status_code == 409


def test_delete(client):
    row = add(client)
    assert client.delete("/api/followups/" + row["id"]).json() == {"ok": True}
    assert client.delete("/api/followups/" + row["id"]).status_code == 404


# --------------------------------------------------------------------------- #
# Actions
# --------------------------------------------------------------------------- #
def test_check_now_kicks_and_409s(client, env):
    row = add(client, when="in 5h")
    r = client.post("/api/followups/%s/check-now" % row["id"])
    assert r.status_code == 200 and env.kicks == [1]
    assert (
        r.json()["followup"]["schedule"]["next_at"]
        <= r.json()["followup"]["updated_at"]
    )
    S.claim_due()
    r = client.post("/api/followups/%s/check-now" % row["id"])
    assert r.status_code == 409 and "already running" in r.json()["error"]
    assert client.post("/api/followups/nope/check-now").status_code == 404


def test_snooze(client):
    row = add(client)
    r = client.post(
        "/api/followups/%s/snooze" % row["id"], json={"when": "in 2h, in 4h"}
    )
    f = r.json()["followup"]
    assert r.status_code == 200 and len(f["schedule"]["queue"]) == 1
    assert (
        client.post("/api/followups/%s/snooze" % row["id"], json={}).status_code == 400
    )
    r = client.post("/api/followups/%s/snooze" % row["id"], json={"when": "nah"})
    assert r.status_code == 400 and "'nah'" in r.json()["error"]
    assert (
        client.post("/api/followups/nope/snooze", json={"when": "in 1h"}).status_code
        == 404
    )


def test_close_and_reopen(client):
    row = add(client)
    fid = row["id"]
    r = client.post("/api/followups/%s/close" % fid, json={"outcome": "maybe"})
    assert r.status_code == 400
    r = client.post(
        "/api/followups/%s/close" % fid, json={"outcome": "worked", "note": "yes"}
    )
    assert r.json()["followup"]["outcome"] == "worked"
    assert (
        client.post(
            "/api/followups/%s/close" % fid, json={"outcome": "worked"}
        ).status_code
        == 409
    )
    r = client.post("/api/followups/%s/reopen" % fid, json={})
    f = r.json()["followup"]
    assert r.status_code == 200 and f["status"] == "watching" and f["outcome"] is None
    assert client.post("/api/followups/%s/reopen" % fid).status_code == 409
    assert client.post("/api/followups/nope/reopen").status_code == 404


def test_report_check(client):
    row = add(client, auto_close=False)  # worked closes it by default
    url = "/api/followups/%s/checks" % row["id"]
    r = client.post(
        url, json={"verdict": "worked", "summary": "p95 -30%", "evidence": "x"}
    )
    f = r.json()["followup"]
    assert r.status_code == 200 and f["status"] == "needs_you"
    assert f["checks"][0]["summary"] == "p95 -30%"
    assert (
        client.post(url, json={"verdict": "bogus", "summary": "s"}).status_code == 400
    )
    r = client.post(
        url, json={"verdict": "not_yet", "summary": "s", "next_check": "??"}
    )
    assert r.status_code == 400
    client.post("/api/followups/%s/close" % row["id"], json={"outcome": "worked"})
    assert (
        client.post(url, json={"verdict": "worked", "summary": "s"}).status_code == 409
    )
    assert (
        client.post(
            "/api/followups/nope/checks", json={"verdict": "worked", "summary": "s"}
        ).status_code
        == 404
    )


def test_when_preview(client):
    body = client.get(
        "/api/followups/when", params={"text": "in 1h, in 2h", "every": "6h"}
    ).json()
    assert body["ok"] is True and len(body["times"]) == 2
    assert len(body["labels"]) == 2 and body["every_min"] == 360
    body = client.get("/api/followups/when", params={"text": "blah"}).json()
    assert body == {"ok": False, "error": "couldn't read 'blah' as a time"}
    assert client.get("/api/followups/when").json()["ok"] is False
    body = client.get("/api/followups/when", params={"every": "5m"}).json()
    assert body["ok"] is False and "15" in body["error"]


def test_badge(client):
    row = add(client)
    client.post(
        "/api/followups/%s/checks" % row["id"],
        json={"verdict": "didnt_work", "summary": "s"},
    )
    assert client.get("/api/followups/badge").json() == {
        "count": 1,
        "title": "1 follow-up needs you",
    }


def test_broken_file_is_500(client, env):
    env.path.write_text("{nope")
    r = client.post(
        "/api/followups",
        json={"title": "t", "question": "q", "repo_path": tempfile.gettempdir()},
    )
    assert r.status_code == 500 and "not valid JSON" in r.json()["error"]


def test_the_notify_rule_pushes_needs_you():
    from backend.web.addons import notify as N

    rule = {r["id"]: r for r in N.NOTIFY_RULES}["followup_needs_you"]
    assert rule["event"] == "followup.needs_you" and rule["event"] in E.EVENT_NAMES
    assert rule["default_enabled"] is True
    env = {
        "event": "followup.needs_you",
        "session": "",
        "data": {"detail": "Deploy v2 — it worked: p95 -30%"},
    }
    assert N._fill(rule["title"], env) == "Follow-up"
    assert N._fill(rule["body"], env) == "Deploy v2 — it worked: p95 -30%"


def _todo_of(fid):
    items = json.loads(A.ASSIST_TODOS.read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("items") or []
    return next(i for i in items if i.get("key") == "followup:%s" % fid)


def test_only_the_persons_answer_closes_a_followups_todo(client):
    """Day-two audit: a follow-up leaving needs_you closed the person's
    to-do whatever moved it (an agent's close, its own next check). Now
    only the person's answer closes it; otherwise it stays, marked "the
    agent thinks this is done"."""
    agent = {"X-MindFlock-Agent": "session"}
    worked = {"verdict": "worked", "summary": "p95 -30%", "evidence": "x"}
    rows = [add(client, auto_close=False, title="T%d" % i) for i in range(3)]
    for row in rows:
        r = client.post("/api/followups/%s/checks" % row["id"], json=worked)
        assert r.json()["followup"]["status"] == "needs_you"
        assert _todo_of(row["id"])["done"] is False
    a, b, c = (row["id"] for row in rows)
    # An agent closes one: the to-do stays, marked.
    r = client.post(
        "/api/followups/%s/close" % a, json={"outcome": "worked"}, headers=agent
    )
    assert r.status_code == 200 and r.json()["followup"]["status"] == "closed"
    todo = _todo_of(a)
    assert todo["done"] is False and isinstance(todo["agent_done"], dict)
    # A later check moves one on: the same.
    later = {"verdict": "not_yet", "summary": "rolling out", "next_check": "in 2h"}
    r = client.post("/api/followups/%s/checks" % b, json=later)
    assert r.json()["followup"]["status"] != "needs_you"
    assert _todo_of(b)["done"] is False and _todo_of(b)["agent_done"]
    # The person closes one from their page: its to-do closes.
    r = client.post("/api/followups/%s/close" % c, json={"outcome": "worked"})
    assert r.status_code == 200 and _todo_of(c)["done"] is True
