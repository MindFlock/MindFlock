"""``POST /api/instances/{title}/revive-send`` — the Decisions deck's Steer
on a session that is not up (docs/web-ui.md "Steer never dead-ends").

It brings the agent back the way the session's own button would (resume a
paused one, wake a sleeper, restart an offline or crashed one, reopen a
closed one from Recently closed), then puts the words on the prompt queue,
which the drain types once the agent is idle. A session that cannot be
brought back is a 404 ``gone``. Every start helper is monkeypatched, so
nothing here touches tmux or the real queue file.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.session.storage import Paused, Status
from backend.web import server


class _Inst:
    def __init__(self, status=Status.Running):
        self.Status = status
        self.Program = "claude"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    # A registry of our own: the live ENGINE may hold the owner's sessions.
    monkeypatch.setattr(server.ENGINE, "instances", {})
    queued, flags, started = [], [], []
    monkeypatch.setattr(
        server._prompt_queue, "enqueue", lambda t, x, **k: queued.append((t, x))
    )
    monkeypatch.setattr(
        server._prompt_queue, "set_flags", lambda t, **k: flags.append((t, k))
    )
    monkeypatch.setattr(server, "_emit_queue_changed", lambda t: None)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    _closed(monkeypatch, [])

    def starter(name):
        async def fake(title, request):
            started.append((name, title))
            return server.JSONResponse({"title": title})

        return fake

    monkeypatch.setattr(server, "instance_resume", starter("resume"))
    monkeypatch.setattr(server, "instance_wake", starter("wake"))
    monkeypatch.setattr(server, "instance_revive", starter("revive"))
    c = TestClient(server.app)
    c.queued, c.flags, c.started = queued, flags, started
    return c


def _closed(monkeypatch, entries):
    from backend.web.core import recently_closed as rc

    monkeypatch.setattr(rc, "_load_recently_closed", lambda: entries)


def test_offline_session_is_restarted_then_the_words_wait_on_its_queue(
    client, monkeypatch
):
    server.ENGINE.instances["api"] = _Inst()
    monkeypatch.setattr(server, "_agent_down", lambda t: True)
    r = client.post("/api/instances/api/revive-send", json={"text": "use pnpm"})
    assert r.status_code == 200
    assert r.json() == {"title": "api", "how": "restarted", "queued": True}
    # Restart first, then queued — never typed into the booting CLI.
    assert client.started == [("revive", "api")]
    assert client.queued == [("api", "use pnpm")]
    # The queue drains (a held or disabled queue would keep the words back).
    assert client.flags == [("api", {"enabled": True, "held": False})]


def test_paused_session_is_resumed_and_a_sleeper_woken(client, monkeypatch):
    server.ENGINE.instances["p"] = _Inst(status=Paused)
    server.ENGINE.instances["s"] = _Inst()
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: t == "s")
    monkeypatch.setattr(server, "_agent_down", lambda t: True)
    assert (
        client.post("/api/instances/p/revive-send", json={"text": "go"}).json()["how"]
        == "resumed"
    )
    assert (
        client.post("/api/instances/s/revive-send", json={"text": "go"}).json()["how"]
        == "woke"
    )
    assert client.started == [("resume", "p"), ("wake", "s")]


def test_a_running_agent_is_left_alone_and_only_queued(client, monkeypatch):
    server.ENGINE.instances["up"] = _Inst()
    monkeypatch.setattr(server, "_agent_down", lambda t: False)
    r = client.post("/api/instances/up/revive-send", json={"text": "next"})
    assert r.json() == {"title": "up", "how": "up", "queued": True}
    assert client.started == []
    assert client.queued == [("up", "next")]


def test_a_refused_start_queues_nothing(client, monkeypatch):
    server.ENGINE.instances["mem"] = _Inst()
    monkeypatch.setattr(server, "_agent_down", lambda t: True)

    async def refused(title, request):
        return server.JSONResponse(
            {"memory_confirm": True, "message": "Memory is low"}, status_code=409
        )

    monkeypatch.setattr(server, "instance_revive", refused)
    r = client.post("/api/instances/mem/revive-send", json={"text": "x"})
    assert r.status_code == 409 and r.json()["memory_confirm"] is True
    assert client.queued == []


def test_a_closed_session_is_reopened_and_given_the_words(client, monkeypatch):
    _closed(
        monkeypatch,
        [
            {"id": "old", "title": "docs", "closed_at": "2026-12-01T10:00:00"},
            {"id": "new", "title": "docs", "closed_at": "2026-12-10T10:00:00"},
        ],
    )
    opened = []

    async def reopen(entry_id):
        opened.append(entry_id)
        return server.JSONResponse({"title": "docs"})

    monkeypatch.setattr(server, "_reopen_closed_entry", reopen)
    monkeypatch.setattr(
        server, "_person_memory_refusal", lambda body=None: _none_async()
    )
    r = client.post("/api/instances/docs/revive-send", json={"text": "README too"})
    assert r.json() == {"title": "docs", "how": "reopened", "queued": True}
    assert opened == ["new"]  # the newest entry for that title
    assert client.queued == [("docs", "README too")]


async def _none_async():
    return None


def test_a_session_with_no_way_back_is_gone(client, monkeypatch):
    _closed(monkeypatch, [])
    r = client.post("/api/instances/nobody/revive-send", json={"text": "x"})
    assert r.status_code == 404
    assert r.json()["code"] == "gone"
    assert client.queued == []


def test_a_closed_session_whose_folder_was_deleted_is_gone(client, monkeypatch):
    _closed(monkeypatch, [{"id": "w", "title": "wiped", "closed_at": "2026-12-10"}])

    async def reopen(entry_id):
        return server.JSONResponse(
            {"error": "workspace directory no longer exists: /x"}, status_code=410
        )

    monkeypatch.setattr(server, "_reopen_closed_entry", reopen)
    monkeypatch.setattr(
        server, "_person_memory_refusal", lambda body=None: _none_async()
    )
    r = client.post("/api/instances/wiped/revive-send", json={"text": "x"})
    assert r.status_code == 404 and r.json()["code"] == "gone"
    assert client.queued == []


def test_no_text_brings_it_back_and_queues_nothing(client, monkeypatch):
    server.ENGINE.instances["bare"] = _Inst()
    monkeypatch.setattr(server, "_agent_down", lambda t: True)
    r = client.post("/api/instances/bare/revive-send", json={})
    assert r.json() == {"title": "bare", "how": "restarted", "queued": False}
    assert client.started == [("revive", "bare")] and client.queued == []


def test_recently_closed_says_where_each_session_worked(client, monkeypatch):
    """A gone session's "Start a new session with this" lands in the same
    repo, with the same agent: the list carries both (and General)."""
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [
            {
                "id": "a",
                "title": "w",
                "folder": "/nope/w",
                "data": {
                    "path": "/src/acme",
                    "program": "codex",
                    "worktree": {"repo_path": "/src/acme-api"},
                },
            },
            {"id": "g", "title": "chat", "data": {"general": True, "path": "/g"}},
        ],
    )
    rows = {r["id"]: r for r in client.get("/api/recently-closed").json()}
    assert rows["a"]["repo"] == "/src/acme-api" and rows["a"]["program"] == "codex"
    assert rows["a"]["exists"] is False
    assert rows["g"]["repo"] == "" and rows["g"]["general"] is True
