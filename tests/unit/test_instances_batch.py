"""``POST /api/instances/batch`` (core.session_create.start_batch, SPEC
§8.4.1): the New box's several lines start several sessions, each through
the one start path, with the same choices; the launch gate is asked once;
what does not fit now waits its turn; pressing Start twice starts nothing
twice.

In-process: a fresh registry and pending list, the create's side effects
stubbed (test_webui._stub_create). Nothing touches tmux or the live engine.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import launch_gate as gate
from backend.web.core import session_create as sc
from tests.unit.test_create_queue import _FOLDER, _GO, _WAIT, env  # noqa: F401
from tests.unit.test_webui import _stub_create

client = TestClient(server.app)

LINES = [
    "add a /health endpoint that returns the build version",
    "rate-limit the password reset endpoint",
    "show the plan name on the billing page",
]


def _body(**kw):
    body = {"tasks": list(LINES), "program": "bash", "repo_path": _FOLDER}
    body.update(kw)
    return body


def _batch(payload):
    resp = asyncio.run(sc.start_batch(payload))
    return sc._json_result(resp)


def _go(monkeypatch):
    monkeypatch.setattr(gate, "decide", lambda *a, **k: dict(_GO))


def test_three_lines_start_three_sessions_named_from_their_lines(env, monkeypatch):
    _go(monkeypatch)
    seen = []
    _stub_create(monkeypatch, captured=seen)
    status, body = _batch(_body())
    assert status == 202, body
    assert body["titles"] == [
        "add-health-endpoint-returns",
        "rate-limit-password-reset",
        "show-plan-name-billing-page",
    ]
    assert body["waiting"] == 0 and body["failed"] == [] and body["count"] == 3
    assert set(body["titles"]) <= set(env.instances)
    # Each session got its own line as its task, and only that line.
    assert [o.prompt for o in seen] == LINES


def test_every_session_takes_the_same_choices_and_its_route(env, monkeypatch):
    _go(monkeypatch)
    calls = []

    async def _now(payload, *, person="", link=None):
        calls.append(("now", dict(payload)))
        return sc.JSONResponse({"title": payload["title"]}, status_code=202)

    async def _gated(payload, *, person="", auto="", peer_share=""):
        calls.append((auto, dict(payload)))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(sc, "create_requested", _now)
    monkeypatch.setattr(sc, "create_result", _gated)
    status, body = _batch(_body(plan="ship-it", place="auto", title="ignored"))
    assert status == 202
    kinds = [k for k, _p in calls]
    # The first is a person's start (the gate was asked once, above); each
    # other asks the gate as an automatic start that may wait its turn.
    assert kinds == ["now", "new", "new"]
    for _k, p in calls:
        assert p["plan"] == "ship-it" and p["program"] == "bash"
        assert p["repo_path"] == _FOLDER and p["from"] == "new"
    assert calls[0][1]["start_anyway"] is True and calls[0][1]["place"] == "auto"
    assert all("place" not in p and "start_anyway" not in p for _k, p in calls[1:])
    assert [p["prompt"] for _k, p in calls] == LINES
    assert [p["title"] for _k, p in calls] == body["titles"]
    assert "ignored" not in body["titles"]


def test_low_memory_asks_once_and_starts_nothing(env, monkeypatch):
    # env's gate says memory is low for every start.
    seen = []
    _stub_create(monkeypatch, captured=seen)
    status, body = _batch(_body())
    assert status == 409
    assert body["memory_confirm"] is True and body["count"] == 3
    assert seen == [] and gate.items() == []


def test_start_anyway_starts_one_now_and_the_rest_wait_their_turn(env, monkeypatch):
    seen = []
    _stub_create(monkeypatch, captured=seen)
    status, body = _batch(_body(start_anyway=True))
    assert status == 202, body
    assert len(seen) == 1 and seen[0].prompt == LINES[0]
    assert body["waiting"] == 2
    assert [s.get("queued", False) for s in body["started"]] == [False, True, True]
    assert [i["title"] for i in gate.items()] == body["titles"][1:]
    # Said as what they are, not as an agent's spawn.
    assert {i["intent_label"] for i in gate.items()} == {"the rest of your list"}


def test_names_within_one_batch_never_collide(env, monkeypatch):
    _go(monkeypatch)
    _stub_create(monkeypatch)
    status, body = _batch(_body(tasks=["fix the login bug", "fix the login bug"]))
    assert status == 202
    assert body["titles"] == ["fix-login-bug", "fix-login-bug-2"]


def test_one_task_or_no_list_or_too_many_is_400(env):
    assert _batch(_body(tasks=["only one", "   "]))[0] == 400
    assert _batch(_body(tasks="a\nb"))[0] == 400
    many = ["task %d" % i for i in range(sc.BATCH_MAX + 1)]
    status, body = _batch(_body(tasks=many))
    assert status == 400 and str(sc.BATCH_MAX) in body["error"]


def test_a_refused_task_does_not_stop_the_others(env, monkeypatch):
    _go(monkeypatch)

    async def _gated(payload, *, person="", auto="", peer_share=""):
        if "password" in payload["prompt"]:
            return 409, {"error": "instance x already exists", "detail": "Taken."}
        return 202, {"title": payload["title"]}

    async def _now(payload, *, person="", link=None):
        return sc.JSONResponse({"title": payload["title"]}, status_code=202)

    monkeypatch.setattr(sc, "create_requested", _now)
    monkeypatch.setattr(sc, "create_result", _gated)
    status, body = _batch(_body())
    assert status == 202
    assert len(body["titles"]) == 2
    assert body["failed"] == [{"task": LINES[1], "error": "Taken.", "status": 409}]


def test_pressing_start_twice_starts_the_batch_once(env, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    _go(monkeypatch)
    runs = []

    async def _once(payload, *, person="", link=None):
        runs.append(payload)
        return sc.JSONResponse({"titles": ["a", "b"], "started": []}, status_code=202)

    monkeypatch.setattr(sc, "start_batch", _once)
    first = client.post("/api/instances/batch", json=_body(request_id="new-1"))
    again = client.post("/api/instances/batch", json=_body(request_id="new-1"))
    assert first.status_code == again.status_code == 202
    assert again.json()["replayed"] is True and again.json()["titles"] == ["a", "b"]
    assert len(runs) == 1


def test_a_line_with_its_own_project_starts_there_and_only_that_line(env, monkeypatch):
    """Daily 1 (judge 4): three tasks in two repositories is one trip
    through New. A line the person put in another project goes as
    {task, repo_path}; the others keep the folder the chip has."""
    _go(monkeypatch)
    calls = []

    async def _now(payload, *, person="", link=None):
        calls.append(dict(payload))
        return sc.JSONResponse({"title": payload["title"]}, status_code=202)

    async def _gated(payload, *, person="", auto="", peer_share=""):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(sc, "create_requested", _now)
    monkeypatch.setattr(sc, "create_result", _gated)
    tasks = [LINES[0], {"task": LINES[1], "repo_path": "/work/acme-api"}, LINES[2]]
    status, body = _batch(_body(tasks=tasks, general=True))
    assert status == 202, body
    assert [c["prompt"] for c in calls] == LINES
    assert [c["repo_path"] for c in calls] == [_FOLDER, "/work/acme-api", _FOLDER]
    # Its own project is a repository, so that line is never General.
    assert [c.get("general") for c in calls] == [True, None, True]


def test_the_base_branch_picked_for_one_project_is_not_the_others(env, monkeypatch):
    calls = []

    async def _any(payload, **kw):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    async def _first(payload, **kw):
        _status, out = await _any(payload)
        return sc.JSONResponse(out, status_code=202)

    _go(monkeypatch)
    monkeypatch.setattr(sc, "create_requested", _first)
    monkeypatch.setattr(sc, "create_result", _any)
    status, _body_out = _batch(
        _body(
            tasks=[LINES[0], {"task": LINES[1], "repo_path": "/other/repo"}],
            base_ref="develop",
            base_branch="develop",
        )
    )
    assert status == 202
    assert calls[0]["base_ref"] == "develop"
    assert calls[1]["repo_path"] == "/other/repo"
    assert "base_ref" not in calls[1] and "base_branch" not in calls[1]
