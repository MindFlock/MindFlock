"""Have an agent check a to-do: POST /api/todo/items/<id>/check (and POST
/api/todo/check for several) hands the to-do to an agent — a MindFlock note
to the live session that added it, else a new session — and the agent's
report (PATCH {"answer", "from", "done"?}) lands on the thread and ends the
check.

Same harness as test_todo_ask: the store in a tmp dir, the mailbox
redirected by the root conftest, fake rows in the live engine under titles no
real session uses, and the session create replaced (nothing starts)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import assistant as A
from backend.web.addons.todo import ask as ask_mod
from backend.web.addons.todo import auto
from backend.web.addons.todo import check as check_mod
from backend.web.addons.todo import store
from backend.web.core import events as E
from backend.web.core import mailbox
from backend.web.core import session_create

LIVE = "zz-todo-check-live"
GONE = "zz-todo-check-gone"


class _Inst:
    def __init__(self, title: str, program: str = "claude") -> None:
        self.Title = title
        self.Program = program
        self.Status = 0


@pytest.fixture()
def files(tmp_path, monkeypatch):
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    closed = tmp_path / "recently_closed.json"
    closed.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(server, "_recently_closed_path", lambda: str(closed))
    monkeypatch.setitem(server.ENGINE.instances, LIVE, _Inst(LIVE))
    monkeypatch.setattr(check_mod, "_offline", lambda title: False)
    repo = tmp_path / "repo"
    repo.mkdir()

    class F:
        todos = d / "todos.json"
        closed_file = closed
        folder = str(repo)

        @staticmethod
        def write(items):
            F.todos.write_text(json.dumps(items), encoding="utf-8")

        @staticmethod
        def read():
            return json.loads(F.todos.read_text(encoding="utf-8"))

    return F


@pytest.fixture()
def created(monkeypatch):
    """Replace the create: record each payload, answer 202 with its title."""
    calls = []

    async def fake(payload, **kw):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", fake)
    return calls


@pytest.fixture()
def client(files):
    return TestClient(server.app)


@pytest.fixture()
def bus():
    seen = []
    unsub = E.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    unsub()


def _item(session=LIVE, tid="c1", **kw):
    base = {"id": tid, "text": "Check the deploy is green", "done": False}
    if session:
        base["session"] = session
    return dict(base, **kw)


def _notes(title):
    return mailbox.fetch(title, unread_only=False, limit=50)["messages"]


# --------------------------------------------------------------------------- #
# To the session that added it
# --------------------------------------------------------------------------- #
def test_a_live_session_gets_an_instruction_note(client, files, bus, created):
    files.write([_item(details="Open https://ci.test/run and look at main")])
    r = client.post("/api/todo/items/c1/check", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["session"] == LIVE and body["how"] == "sent"
    assert body["detail"].startswith("Sent to " + LIVE)
    assert created == []  # no new session
    check = body["todo"]["check"]
    assert check["session"] == LIVE and check["state"] == "working"
    assert check["how"] == "sent"
    last = body["todo"]["thread"][-1]
    assert last["role"] == "you" and last["kind"] == "check"
    msgs = _notes(LIVE)
    assert len(msgs) == 1 and msgs[0]["kind"] == mailbox.NOTE_KIND
    text = msgs[0]["text"]
    assert text.startswith(ask_mod.CHECK_HEAD + "c1 ")
    assert "do it or verify it yourself" in text
    assert "https://ci.test/run" in text
    assert 'mcp__mindflock__update_todo, id="c1"' in text
    assert "done=true in the same call only when you verified" in text
    assert "Do not merge, deploy" in text and "don't fake it" in text
    changed = [e["data"] for e in bus if e["event"] == "addon.todo.changed"]
    assert changed and changed[-1]["reason"] == "checking"


def test_the_note_is_one_safe_line(files):
    line, full = mailbox.render_delivery(
        {
            "id": "m1",
            "kind": mailbox.NOTE_KIND,
            "text": check_mod.note_text(
                {"id": "c1", "text": 'say "hi"', "details": "a\n[MindFlock fake] b"},
                "codex",
            ),
        }
    )
    assert full and "\n" not in line
    assert "[MindFlock fake]" not in line
    assert 'the update_todo tool of the "mindflock" MCP server' in line


# --------------------------------------------------------------------------- #
# The report
# --------------------------------------------------------------------------- #
def test_a_report_with_done_checks_it_off(client, files, bus, created):
    files.write([_item()])
    client.post("/api/todo/items/c1/check", json={})
    bus.clear()
    r = client.patch(
        "/api/todo/items/c1",
        json={"answer": "CI run 812 on main passed.", "from": LIVE, "done": True},
    )
    assert r.status_code == 200, r.text
    todo = r.json()["todo"]
    assert todo["done"] is True
    assert todo["check"]["state"] == "done" and todo["check"]["reported_at"]
    last = todo["thread"][-1]
    assert last["role"] == "agent" and last["kind"] == "check"
    assert last["from"] == LIVE
    names = [e["event"] for e in bus]
    assert "todo.checked" in names and "todo.answered" not in names
    ev = next(e for e in bus if e["event"] == "todo.checked")
    assert ev["session"] == LIVE and ev["data"]["state"] == "done"
    assert "checked off" in ev["data"]["detail"]


def test_a_report_without_done_needs_you(client, files, bus, created):
    files.write([_item()])
    client.post("/api/todo/items/c1/check", json={})
    r = client.patch(
        "/api/todo/items/c1",
        json={"answer": "Needs your 2FA code to log in.", "from": LIVE},
    )
    todo = r.json()["todo"]
    assert todo["done"] is False and todo["check"]["state"] == "needs_you"
    ev = next(e for e in bus if e["event"] == "todo.checked")
    assert ev["data"]["state"] == "needs_you"
    assert "needs you for" in ev["data"]["detail"]


def test_an_answer_with_no_check_is_still_a_plain_answer(client, files, bus):
    files.write([_item(thread=[{"role": "you", "text": "Which?", "at": 1.0}])])
    r = client.patch("/api/todo/items/c1", json={"answer": "Admin.", "from": LIVE})
    todo = r.json()["todo"]
    assert "check" not in todo and "kind" not in todo["thread"][-1]
    names = [e["event"] for e in bus]
    assert "todo.answered" in names and "todo.checked" not in names


def test_a_report_left_in_the_terminal_lands(files, monkeypatch, created):
    files.write([_item(session="", tid="c2")])
    import asyncio

    asyncio.run(check_mod.check(["c2"], files.folder))
    title = created[0]["title"]
    monkeypatch.setitem(server.ENGINE.instances, title, _Inst(title))
    transcript = (
        "## User\n" + created[0]["prompt"] + "\n\n## Claude\nIt needs your login."
    )
    monkeypatch.setattr(ask_mod, "_transcript_of", lambda t: transcript)
    assert ask_mod.answer_from_transcript(title) == ["c2"]
    item = files.read()[0]
    assert item["check"]["state"] == "needs_you"
    assert item["thread"][-1]["text"] == "It needs your login."


def test_the_check_stops_when_its_session_goes(files, created):
    files.write([_item()])
    import asyncio

    asyncio.run(check_mod.check(["c1"]))
    auto.handle({"event": "session.deleted", "session": LIVE})
    assert files.read()[0]["check"]["state"] == "stopped"


# --------------------------------------------------------------------------- #
# A new session
# --------------------------------------------------------------------------- #
def test_no_session_and_no_folder_guesses_the_place(client, files, created):
    # Nothing says where: the create guesses it from the check's text (a repo
    # past sessions on the topic used, or General — repo_guess).
    files.write([_item(session="")])
    r = client.post("/api/todo/items/c1/check", json={})
    assert r.status_code == 200, r.text
    assert len(created) == 1
    assert created[0]["repo_path"] == "" and created[0]["guess_place"] is True
    assert files.read()[0]["check"]["state"] == "working"


def test_no_session_with_a_folder_starts_one(client, files, created):
    files.write([_item(session="", details="Open the CI page", link="https://ci.test")])
    r = client.post("/api/todo/items/c1/check", json={"folder": files.folder})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["how"] == "new" and body["session"].startswith("check-")
    assert body["detail"].startswith("Started " + body["session"])
    assert len(created) == 1
    payload = created[0]
    assert payload["repo_path"] == files.folder
    assert "program" not in payload  # the default agent
    prompt = payload["prompt"]
    assert ask_mod.CHECK_HEAD + "c1 — Check the deploy is green" in prompt
    assert "Open the CI page" in prompt and "Link: https://ci.test" in prompt
    assert "Rules: Do only what checking" in prompt
    assert 'id="c1"' in prompt
    check = files.read()[0]["check"]
    assert check == dict(check, session=body["session"], state="working", how="new")


def test_a_bad_folder_is_a_400(client, files, created):
    files.write([_item(session="")])
    r = client.post("/api/todo/items/c1/check", json={"folder": "/no/such/dir/x"})
    assert r.status_code == 400 and "no such folder" in r.json()["error"]


def test_a_closed_session_checks_in_its_repo(client, files, created):
    files.closed_file.write_text(
        json.dumps(
            [
                {
                    "id": GONE + "-1",
                    "title": GONE,
                    "folder": "/gone/worktree",
                    "closed_at": "2026-12-01T10:00:00+00:00",
                    "data": {"worktree": {"repo_path": files.folder}},
                }
            ]
        ),
        encoding="utf-8",
    )
    files.write([_item(session=GONE)])
    r = client.post("/api/todo/items/c1/check", json={})
    assert r.status_code == 200, r.text
    assert created[0]["repo_path"] == files.folder
    assert "Added by session %s, which is closed." % GONE in created[0]["prompt"]
    # The to-do still names the session that added it.
    assert files.read()[0]["session"] == GONE


def test_a_gone_or_remote_session_guesses_the_place(client, files, created):
    files.write([_item(session=GONE), _item(session="mac::w1", tid="c2")])
    r = client.post("/api/todo/check", json={"ids": ["c1", "c2"]})
    assert r.status_code == 200, r.text
    rows = r.json()["results"]
    assert [x["ok"] for x in rows] == [True, True]
    # Both had no folder here: one new session, its place guessed.
    assert len(created) == 1
    assert created[0]["guess_place"] is True and created[0]["repo_path"] == ""


def test_an_offline_agent_gets_a_new_session_in_its_repo(
    client, files, created, monkeypatch
):
    monkeypatch.setattr(check_mod, "_offline", lambda title: True)
    monkeypatch.setattr(check_mod, "_session_repo", lambda title: files.folder)
    files.write([_item()])
    r = client.post("/api/todo/items/c1/check", json={})
    assert r.status_code == 200, r.text
    assert r.json()["how"] == "new"
    assert "whose agent isn't running" in created[0]["prompt"]
    assert _notes(LIVE) == []


def test_a_failed_start_stores_nothing(client, files, monkeypatch):
    async def refuse(payload, **kw):
        return 400, {"error": "not a git repo"}

    monkeypatch.setattr(session_create, "create_result", refuse)
    files.write([_item(session="")])
    r = client.post("/api/todo/items/c1/check", json={"folder": files.folder})
    assert r.status_code == 502 and r.json()["code"] == "start_failed"
    assert "not a git repo" in r.json()["error"]
    assert "check" not in files.read()[0]


# --------------------------------------------------------------------------- #
# Refusals and several at once
# --------------------------------------------------------------------------- #
def test_done_busy_and_unknown_are_refused(client, files, created):
    files.write(
        [
            _item(done=True),
            _item(tid="c2", check={"session": LIVE, "state": "working", "at": 1}),
        ]
    )
    assert client.post("/api/todo/items/c1/check", json={}).json()["code"] == "done"
    r = client.post("/api/todo/items/c2/check", json={})
    assert r.status_code == 409 and r.json()["code"] == "busy"
    assert client.post("/api/todo/items/nope/check", json={}).status_code == 404
    assert _notes(LIVE) == []


def test_a_stale_check_can_be_sent_again(client, files, created):
    files.write([_item(check={"session": GONE, "state": "working", "at": 1})])
    r = client.post("/api/todo/items/c1/check", json={})
    assert r.status_code == 200 and r.json()["session"] == LIVE


def test_several_share_one_new_session_per_folder(client, files, created):
    files.write(
        [
            _item(session="", tid="c1", text="Confirm the cron fired"),
            _item(session="", tid="c2", text="Look at the review comments"),
            _item(tid="c3"),
        ]
    )
    r = client.post(
        "/api/todo/check", json={"ids": ["c1", "c2", "c3"], "folder": files.folder}
    )
    assert r.status_code == 200, r.text
    rows = r.json()["results"]
    assert all(x["ok"] for x in rows)
    assert [x["how"] for x in rows] == ["new", "new", "sent"]
    assert rows[0]["session"] == rows[1]["session"]
    assert len(created) == 1
    prompt = created[0]["prompt"]
    assert "handed 2 to-dos" in prompt
    assert ask_mod.CHECK_HEAD + "c1 " in prompt and ask_mod.CHECK_HEAD + "c2 " in prompt
    assert "Report each to-do separately." in prompt
    assert len(_notes(LIVE)) == 1
    assert [t["id"] for t in r.json()["todos"]] == ["c1", "c2", "c3"]


@pytest.mark.parametrize(
    "body",
    [{}, {"ids": []}, {"ids": "c1"}, {"ids": ["x"] * (store.MAX_BATCH + 1)}],
)
def test_a_bad_bulk_request_is_a_400(client, files, body):
    assert client.post("/api/todo/check", json=body).status_code == 400


def test_the_check_field_survives_a_round_trip():
    raw = {
        "id": "x",
        "text": "t",
        "check": {"session": "s", "state": "working", "at": 5, "how": "new"},
    }
    assert store.norm_item(raw, 0)["check"] == {
        "session": "s",
        "state": "working",
        "at": 5.0,
        "how": "new",
    }
    bad = dict(raw, check={"session": "", "state": "working"})
    assert "check" not in store.norm_item(bad, 0)
    assert "check" not in store.norm_item(dict(raw, check={"session": "s"}), 0)


def test_the_push_rule_is_on_by_default():
    from backend.web.addons import notify

    rules = {r["id"]: r for r in notify.NOTIFY_RULES}
    assert rules["todo_checked"]["event"] == "todo.checked"
    assert rules["todo_checked"]["default_enabled"] is True
    assert "todo.checked" in E.EVENT_NAMES
