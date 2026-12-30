"""Wrong session, one click (wave 1.28): ``POST /api/router/move`` moves what
was sent to a session somewhere else; ``POST /api/router/elsewhere`` is the
quiet hint under one session's message box; Dispatch reopens a closed
session for a follow-up. No agent, tmux or real queue: every door is faked.
"""

from __future__ import annotations

import time

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.web.core import prompt_router as pr

from . import dispatch_corpus as dc

NOW = time.time()


def _rows(**over):
    rows = [dict(r) for r in dc.FLEET]
    for r in rows:
        r.update(over.get(r["title"], {}))
    return rows


@pytest.fixture
def client(monkeypatch, tmp_path):
    from backend.web import server
    from backend.web.routes import router as rt

    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    state = {"rows": _rows(), "queues": {}, "sent": [], "revived": [], "created": []}
    monkeypatch.setattr(rt, "_session_rows", lambda request: state["rows"])

    async def fake_send(title, text, request):
        state["sent"].append((title, text))
        return 200, {"sent": True, "submitted": True}

    async def fake_revive(title, text, request):
        state["revived"].append((title, text))
        if title == "gone-one":
            return 404, {"error": "gone-one is gone", "code": "gone"}
        return 200, {"title": title + "-2", "how": "reopened", "queued": True}

    async def fake_start(text, repo_path, start_anyway, request):
        state["created"].append((text, repo_path))
        return 202, {"title": "new-one"}

    monkeypatch.setattr(rt, "_send_to", fake_send)
    monkeypatch.setattr(rt, "_revive_send", fake_revive)
    monkeypatch.setattr(rt, "_start_new", fake_start)
    monkeypatch.setattr(
        rt,
        "_queued_items",
        lambda title: [dict(i) for i in state["queues"].get(title, [])],
    )

    def unqueue(title, item_id):
        state["queues"][title] = [
            i for i in state["queues"].get(title, []) if i["id"] != item_id
        ]

    monkeypatch.setattr(rt, "_unqueue_item", unqueue)
    c = TestClient(server.app)
    c.state = state
    return c


def _move(c, **kw):
    body = dict({"from": "docs-refresh", "text": "Rebuild the search index"}, **kw)
    return c.post("/api/router/move", json=body)


def test_a_prompt_still_in_the_queue_leaves_it_and_never_reaches_the_first(client):
    client.state["queues"]["docs-refresh"] = [
        {"id": "q1", "text": "Rebuild the  search index"}
    ]
    r = _move(client, to={"kind": "session", "title": "search-index"})
    assert r.status_code == 200, r.text
    assert r.json()["plan"] == "unqueued"
    assert client.state["queues"]["docs-refresh"] == []
    assert client.state["sent"] == [("search-index", "Rebuild the search index")]
    assert r.json()["words"] == (
        "Moved to search-index. It never reached docs-refresh."
    )


def test_an_agent_still_on_it_is_told_to_disregard_it(client):
    client.state["rows"] = _rows(**{"docs-refresh": {"activity": "working"}})
    r = _move(client, to={"kind": "session", "title": "search-index"}, sent_at=NOW)
    assert r.status_code == 200, r.text
    assert r.json()["plan"] == "tell"
    assert client.state["sent"][0] == ("search-index", "Rebuild the search index")
    title, told = client.state["sent"][1]
    assert title == "docs-refresh"
    assert told.startswith(
        "Please disregard my last message (“Rebuild the search index”)"
    )
    assert "Don't undo anything" in told
    assert r.json()["words"] == (
        "Moved to search-index. docs-refresh was told to disregard it."
    )


def test_an_agent_that_finished_with_it_is_said_and_asked_first(client):
    client.state["rows"] = _rows(
        **{"docs-refresh": {"activity": "idle", "activity_since": NOW + 30}}
    )
    r = _move(client, to={"kind": "session", "title": "search-index"}, sent_at=NOW)
    assert r.status_code == 409
    assert r.json()["acted"] is True
    assert r.json()["error"] == (
        "docs-refresh already acted on it. Nothing there is undone. "
        "Send it to search-index anyway?"
    )
    assert client.state["sent"] == []  # nothing went anywhere yet
    r = _move(
        client,
        to={"kind": "session", "title": "search-index"},
        sent_at=NOW,
        anyway=True,
    )
    assert r.status_code == 200, r.text
    assert client.state["sent"] == [("search-index", "Rebuild the search index")]
    assert r.json()["words"] == (
        "Sent to search-index too. docs-refresh already acted on it; nothing "
        "there is undone."
    )


def test_a_move_to_a_new_session_starts_one(client):
    client.state["rows"] = _rows(**{"docs-refresh": {"activity": "working"}})
    r = _move(client, to={"kind": "new"}, sent_at=NOW)
    assert r.status_code == 200, r.text
    assert client.state["created"] == [("Rebuild the search index", "")]
    assert r.json()["to"] == "new-one"
    item = client.get("/api/router").json()["items"][-1]
    assert item["how"] == "moved" and item["target"] == "new-one"


def test_a_move_to_a_closed_session_reopens_it(client):
    client.state["rows"] = _rows(**{"docs-refresh": {"activity": "working"}})
    r = _move(client, to={"kind": "session", "title": "pdf-receipts"}, sent_at=NOW)
    assert r.status_code == 200, r.text
    assert client.state["revived"] == [("pdf-receipts", "Rebuild the search index")]
    assert r.json()["to"] == "pdf-receipts-2"


def test_a_failed_move_puts_a_queued_prompt_back(client, monkeypatch):
    from backend.web.core import prompt_queue

    back = []
    monkeypatch.setattr(prompt_queue, "enqueue", lambda t, x, **k: back.append((t, x)))
    client.state["queues"]["docs-refresh"] = [
        {"id": "q1", "text": "Rebuild the search index"}
    ]
    r = _move(client, to={"kind": "session", "title": "gone-one"})
    assert r.status_code == 404
    assert back == [("docs-refresh", "Rebuild the search index")]


def test_a_move_needs_a_place_and_not_the_same_one(client):
    assert _move(client).status_code == 400
    assert (
        _move(client, to={"kind": "session", "title": "docs-refresh"}).status_code
        == 400
    )


# --------------------------------------------------------------------------- #
# The quiet hint
# --------------------------------------------------------------------------- #
def _hint(client, text, here):
    r = client.post("/api/router/elsewhere", json={"text": text, "here": here})
    assert r.status_code == 200, r.text
    return r.json()["hint"]


def test_words_that_plainly_belong_elsewhere_get_the_quiet_line(client):
    h = _hint(
        client,
        "The password reset tokens should expire after 15 minutes",
        "docs-refresh",
    )
    assert h == {
        "title": "api-auth",
        "line": "This looks like api-auth's work. Send it there instead",
        "how": "words",
        "why": "It works on “Add a password reset flow to the auth API”",
    }
    h = _hint(client, "@flaky-ci run it 50 times", "docs-refresh")
    assert h["title"] == "flaky-ci" and h["how"] == "name"


def test_no_line_for_a_guess_or_for_words_this_session_shares(client):
    # One word two sessions share is a guess ("dashboard"). So is one word
    # only api-auth has (wave 1.36): on the replay of real use, hinting on
    # one rare word made 3 more false hints for 1 more catch. Two telling
    # words hint (above).
    assert _hint(client, "the dashboard is slow", "docs-refresh") is None
    assert _hint(client, "the reset link", "docs-refresh") is None
    # This session shares a telling word: it may well be its work.
    assert (
        _hint(
            client,
            "the getting-started guide should mention password reset",
            "docs-refresh",
        )
        is None
    )
    # Vague, or its own name.
    assert _hint(client, "go ahead", "docs-refresh") is None
    assert _hint(client, "@docs-refresh add a FAQ", "docs-refresh") is None
    # Nothing matches.
    assert _hint(client, "Translate the UI into Spanish", "docs-refresh") is None


def test_elsewhere_is_pure_and_names_win():
    rows = dc.rows_for(pr)
    assert pr.elsewhere("tell billing-export to go ahead", "api-auth", rows)[
        "title"
    ] == ("billing-export")
    assert pr.elsewhere("", "api-auth", rows) is None
    assert pr.elsewhere("anything", "no-such", rows) is None


# --------------------------------------------------------------------------- #
# Dispatch: a follow-up on closed work reopens it
# --------------------------------------------------------------------------- #
def test_dispatch_reopens_a_closed_session_for_its_follow_up(monkeypatch, tmp_path):
    import asyncio

    from starlette.requests import Request

    from backend.web.routes import dispatch as rt

    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    revived, sent = [], []

    async def fake_revive(title, text, request):
        revived.append((title, text))
        return 200, {"title": title, "how": "reopened", "queued": True}

    async def fake_send(title, text, request):
        sent.append((title, text))
        return 200, {"sent": True}

    monkeypatch.setattr(rt, "_revive_send", fake_revive)
    monkeypatch.setattr(rt, "_send_session", fake_send)
    monkeypatch.setattr(rt, "_is_live", lambda title: False)
    monkeypatch.setattr(rt, "_queue_ids", lambda title: ["q9"])
    [piece] = pr.split(
        "The PDF receipt shows the wrong currency symbol.",
        dc.rows_for(pr),
        settings={"model": "words"},
    )
    scope = {"type": "http", "headers": [], "state": {}, "app": None}
    state, fields = asyncio.run(rt._land(piece, Request(scope)))
    assert revived == [
        ("pdf-receipts", "The PDF receipt shows the wrong currency symbol.")
    ]
    assert sent == []
    assert state == "queued"
    assert fields["result"]["reopened"] == {"pdf-receipts": "pdf-receipts"}
    assert fields["result"]["queued"] == {"pdf-receipts": "q9"}


def test_dispatch_rows_carry_the_recently_closed(monkeypatch, tmp_path):
    from backend.web.routes import dispatch as rt
    from backend.web.routes import router as router_rt

    monkeypatch.setattr(
        router_rt, "_session_rows", lambda request: [dict(r) for r in dc.FLEET]
    )
    from backend.web.core import recently_closed

    entries = [dict(e, folder=str(tmp_path)) for e in dc.CLOSED]
    entries.append(
        dict(dc.CLOSED[0], id="gone-1", title="gone-folder")
    )  # no such folder
    monkeypatch.setattr(recently_closed, "_load_recently_closed", lambda: entries)
    rows = rt._session_rows(None)
    assert [r["title"] for r in rows if r.get("closed")] == ["pdf-receipts"]


def test_revive_send_in_process_reaches_the_steer_path(monkeypatch):
    """The in-process call builds a real POST body the revive-send route
    reads: the words reach its queue."""
    import asyncio

    from starlette.requests import Request

    from backend.web import server
    from backend.web.routes import router as rt

    class _Inst:
        Status = None
        Program = "claude"

    monkeypatch.setattr(server.ENGINE, "instances", {"api-docs": _Inst()})
    queued = []
    monkeypatch.setattr(
        server._prompt_queue, "enqueue", lambda t, x, **k: queued.append((t, x))
    )
    monkeypatch.setattr(server._prompt_queue, "set_flags", lambda t, **k: None)
    monkeypatch.setattr(server, "_emit_queue_changed", lambda t: None)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    monkeypatch.setattr(server, "_agent_down", lambda t: False)
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server, "_driven_elsewhere", lambda req, t, body: None)
    scope = {
        "type": "http",
        "headers": [],
        "state": {},
        "app": server.app,
        "method": "GET",
    }
    status, body = asyncio.run(
        rt._revive_send("api-docs", "add the error codes", Request(scope))
    )
    assert status == 200, body
    assert body == {"title": "api-docs", "how": "up", "queued": True}
    assert queued == [("api-docs", "add the error codes")]


def test_a_note_never_seen_in_the_box_is_not_claimed_as_told(client, monkeypatch):
    """Seen in the preview: text typed while the agent is mid-turn can be
    dropped; the server marks that send ``unconfirmed``."""
    from backend.web.routes import router as rt

    async def send(title, text, request):
        client.state["sent"].append((title, text))
        if title == "docs-refresh":
            return 200, {"sent": True, "submitted": True, "unconfirmed": True}
        return 200, {"sent": True}

    monkeypatch.setattr(rt, "_send_to", send)
    client.state["rows"] = _rows(**{"docs-refresh": {"activity": "working"}})
    r = _move(client, to={"kind": "session", "title": "search-index"}, sent_at=NOW)
    assert r.status_code == 200, r.text
    assert r.json()["plan"] == "tell_failed"
    assert "was told" not in r.json()["words"]
    assert r.json()["words"] == (
        "Moved to search-index. docs-refresh may not have seen the note to "
        "disregard it: check it, and tell it yourself if it is still on it."
    )


def test_keep_it_as_an_idea_saves_it_and_the_first_session_lets_go(client, monkeypatch):
    """Judge 10 D3: Move it… offers Keep it as an idea beside the sessions.
    The words leave the first session as a move to a session would (here:
    still in its queue, so they never reached it) and land in Your list;
    nothing is started or sent."""
    from backend.web.routes import router as rt

    kept = []
    monkeypatch.setattr(
        rt, "_keep_idea", lambda text: (kept.append(text), (200, {"idea": {}}))[1]
    )
    client.state["queues"]["docs-refresh"] = [
        {"id": "q1", "text": "Rebuild the search index"}
    ]
    r = _move(client, to={"kind": "idea"})
    assert r.status_code == 200, r.text
    assert kept == ["Rebuild the search index"]
    assert client.state["queues"]["docs-refresh"] == []
    assert client.state["sent"] == [] and client.state["created"] == []
    assert r.json()["to"] == ""
    assert r.json()["words"] == "Moved to Your list. It never reached docs-refresh."


def test_keep_it_as_an_idea_really_saves_an_idea(client, monkeypatch, tmp_path):
    from backend.web.core import idea_backlog as ib
    from backend.web.routes import router as rt

    monkeypatch.setattr(ib, "add", lambda text, **kw: {"id": "i1", "text": text})
    assert rt._keep_idea("Try a dark login page") == (
        200,
        {"idea": {"id": "i1", "text": "Try a dark login page"}},
    )


# --------------------------------------------------------------------------- #
# A session that moved to another computer gets its words there
# --------------------------------------------------------------------------- #
def _moved_rows():
    away = {"title": "mac-mini::pdf-receipts", "where": "Mac mini"}
    return [
        dict(r, away=away) if r["title"] == "pdf-receipts" else r
        for r in dc.rows_for(pr)
    ]


@pytest.mark.parametrize("answer", [200, 0, 409])
def test_words_for_a_moved_session_go_to_where_it_lives(monkeypatch, tmp_path, answer):
    import asyncio

    from starlette.requests import Request

    from backend.web.core import remote
    from backend.web.routes import dispatch as rt

    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    posted = []

    async def fake_post(dev, path, body, **_kw):
        posted.append((dev["key"], path, body["text"]))
        return answer, {"error": "it is paused"} if answer == 409 else {"sent": True}

    async def never(*a):
        raise AssertionError("reopened or typed here")

    monkeypatch.setattr(remote, "find_device", lambda name: {"key": name})
    monkeypatch.setattr(remote, "post_json", fake_post)
    monkeypatch.setattr(rt, "_revive_send", never)
    monkeypatch.setattr(rt, "_send_session", never)
    monkeypatch.setattr(rt, "_is_live", lambda title: False)
    [piece] = pr.split(
        "tell pdf-receipts to use the euro sign",
        _moved_rows(),
        settings={"model": "words"},
    )
    assert "revive" not in piece["to"], piece
    assert piece["to"]["away"] == {"pdf-receipts": "mac-mini::pdf-receipts"}
    assert "pdf-receipts is on Mac mini now" in piece["why"]
    scope = {"type": "http", "headers": [], "state": {}, "app": None}
    state, fields = asyncio.run(rt._land(piece, Request(scope)))
    assert posted[0][:2] == ("mac-mini", "/api/instances/pdf-receipts/queue")
    if answer == 200:
        assert state == "sent" and fields["result"]["typed"] == ["pdf-receipts"]
        words, _ = asyncio.run(rt._reverse(dict(piece, **fields), Request(scope)))
        assert "in its queue there" in words
    else:
        assert state == "failed" and "pdf-receipts" in fields["error"]


def test_a_moved_session_picked_by_hand_goes_there_too():
    from backend.web.routes import dispatch as rt

    place, why = rt._place(
        {"kind": "session", "title": "pdf-receipts"}, {"text": "x"}, _moved_rows()
    )
    assert not why and "revive" not in place
    assert place["away"] == {"pdf-receipts": "mac-mini::pdf-receipts"}
    closed, _ = rt._place(
        {"kind": "session", "title": "pdf-receipts"}, {"text": "x"}, dc.rows_for(pr)
    )
    assert closed["revive"] == "reopen"
