"""Quiet sessions: a to-do's or a follow-up's agent check runs in a session
the grid and the rail leave out (``quiet: true`` on its row) until "Open as
session" un-quiets it, and it closes itself once its check is over.

Covers the store (:mod:`backend.web.core.quiet_sessions`), the create route's
``quiet`` field, the row and the list route, ``POST /api/instances/{title}/
unquiet``, the delete/close and rename paths, both creators (the to-do check
and the follow-up runner), the to-do item's ``check.quiet`` and the close
sweep (:func:`quiet_sessions.tick`)."""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import session
from backend.session.instance import InstanceOptions, new_instance
from backend.session.storage import Status
from backend.web import server
from backend.web.core import quiet_sessions as Q
from backend.web.core import snapshot as snapshot_mod
from backend.web.core import thread
from backend.web.server import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    """A per-test store file (the root conftest points the env var at one;
    this makes the test's own file explicit) and no remembered sweep state."""
    monkeypatch.setenv("MINDFLOCK_QUIET_SESSIONS_FILE", str(tmp_path / "q.json"))
    Q._DONE_AT.clear()
    yield
    Q._DONE_AT.clear()


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_mark_roundtrips_and_persists(tmp_path):
    assert not Q.is_quiet("check-x")
    assert Q.mark("check-x", "todo_check", todo_ids=["t1"], now=100.0)
    assert Q.is_quiet("check-x")
    assert Q.info("check-x") == {
        "since": 100.0,
        "why": "todo_check",
        "todo_ids": ["t1"],
    }
    # On disk, as JSON (another server reads the same file).
    on_disk = json.loads((tmp_path / "q.json").read_text())
    assert on_disk == {
        "check-x": {"since": 100.0, "why": "todo_check", "todo_ids": ["t1"]}
    }
    # A second mark of the same kind merges ids and keeps ``since``.
    Q.mark("check-x", "todo_check", todo_ids=["t1", "t2"], now=200.0)
    assert Q.info("check-x")["todo_ids"] == ["t1", "t2"]
    assert Q.info("check-x")["since"] == 100.0


def test_unknown_kind_is_refused_and_never_stored():
    assert Q.validate(None) is None
    assert Q.validate("") is None
    assert Q.validate(False) is None
    assert Q.validate("todo_check") is None
    assert Q.validate("followup_check") is None
    assert "quiet must be one of" in Q.validate("verify")
    assert "quiet must be one of" in Q.validate(True)
    assert not Q.mark("x", "verify")
    assert not Q.mark("", "todo_check")
    assert Q.all_quiet() == {}


def test_corrupt_records_on_disk_are_dropped(tmp_path):
    (tmp_path / "q.json").write_text(
        json.dumps(
            {
                "a": {"since": 1, "why": "followup_check", "followup_id": "f1"},
                "b": {"since": 1, "why": "nope"},
                "c": "todo_check",
            }
        )
    )
    assert Q.all_quiet() == {
        "a": {"since": 1.0, "why": "followup_check", "followup_id": "f1"}
    }


def test_unquiet_forgets_and_emits(monkeypatch):
    seen = []
    monkeypatch.setattr(
        server._events.BUS, "emit", lambda name, **kw: seen.append((name, kw))
    )
    Q.mark("check-x", "todo_check")
    assert Q.unquiet("check-x") is True
    assert not Q.is_quiet("check-x")
    assert seen == [
        ("session.quiet_changed", {"session": "check-x", "data": {"quiet": False}})
    ]
    # Not quiet: nothing to say.
    assert Q.unquiet("check-x") is False
    assert len(seen) == 1


def test_overlay_sets_the_field_on_local_rows_only():
    Q.mark("check-x", "todo_check")
    rows = [
        {"title": "check-x"},
        {"title": "mine", "quiet": True},  # stale: the overlay corrects it
        {"title": "check-x", "device": "mac", "quiet": False},  # another device's
    ]
    Q.overlay(rows)
    assert [r["quiet"] for r in rows] == [True, False, False]


def test_close_and_delete_drop_the_mark():
    """``_forget_session_state`` runs on every end (close and delete): a
    namesake must not come back quiet."""
    Q.mark("check-x", "todo_check")
    server._forget_session_state("check-x")
    assert not Q.is_quiet("check-x")


def test_rename_moves_the_mark():
    from backend.web.core import rename_stores

    Q.mark("old", "followup_check", followup_id="f1")
    rename_stores._title_map(Q)("old", "new")
    assert not Q.is_quiet("old")
    assert Q.info("new")["followup_id"] == "f1"
    assert (
        "quiet_sessions.json"
        in __import__(
            "backend.web.core.rename", fromlist=["registered_files"]
        ).registered_files()
    )


# --------------------------------------------------------------------------- #
# The create route
# --------------------------------------------------------------------------- #
class _NewInst:
    def __init__(self, opts):
        self.opts = opts
        self.Title = opts.title
        self.Branch = ""
        self.Program = opts.program
        self.Path = opts.path
        self.Prompt = opts.prompt
        self.Parent = opts.parent
        self.Spawned = opts.spawned
        self.Status = Status.Loading
        self.ExtraEnv = {}
        self.CreatedAt = None

    def SetStatus(self, s):  # noqa: N802
        self.Status = s

    def Started(self):  # noqa: N802
        return False

    def GetWorktreePath(self):  # noqa: N802
        return ""


@pytest.fixture
def create(monkeypatch, tmp_path):
    """``POST /api/instances`` with every side effect stubbed (the
    test_hidden_sessions fixture); the route's checks and the mark run."""
    instances: dict = {}
    events: list = []
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    monkeypatch.setattr(server.ENGINE, "save", lambda **kw: None)
    monkeypatch.setattr(
        server._events.BUS, "emit", lambda name, **kw: events.append((name, kw))
    )
    monkeypatch.setattr(server, "_register_task", lambda coro: coro.close())
    monkeypatch.setattr(thread, "_SEEDS", {})
    monkeypatch.setattr(session, "NewInstance", _NewInst)
    monkeypatch.setattr(
        server,
        "_instance_json",
        lambda i, **k: {"title": i.Title, "quiet": Q.is_quiet(i.Title)},
    )
    monkeypatch.setattr(server, "_mark_onboarded", lambda: None)
    monkeypatch.setattr(server._ports, "env_for", lambda t: {})
    monkeypatch.setattr(server, "_budget_locked", lambda t: False)
    monkeypatch.setattr(
        server, "_prepare_plain_repo", lambda repo, init: (str(tmp_path), True)
    )
    monkeypatch.setattr(
        server, "_agent_mcp_caps", lambda: {"enabled": True, "providers": ["claude"]}
    )
    monkeypatch.setattr(server, "_red_zone_prompt", lambda p, *a, **k: p)

    def post(**body):
        body.setdefault("program", "claude")
        body.setdefault("repo_path", str(tmp_path))
        return client.post("/api/instances", json=body)

    return SimpleNamespace(post=post, events=events, instances=instances)


def test_create_marks_a_quiet_session_and_says_so_on_the_event(create):
    r = create.post(title="check-deploy", prompt="check it", quiet="todo_check")
    assert r.status_code == 202, r.text
    assert r.json()["quiet"] is True
    assert Q.info("check-deploy")["why"] == "todo_check"
    created = [kw for name, kw in create.events if name == "session.created"]
    assert created and created[0]["data"].get("quiet") is True


def test_create_without_the_field_is_ordinary(create):
    r = create.post(title="mine", prompt="x")
    assert r.status_code == 202, r.text
    assert r.json()["quiet"] is False
    created = [kw for name, kw in create.events if name == "session.created"]
    assert "quiet" not in created[0]["data"]
    assert Q.all_quiet() == {}


@pytest.mark.parametrize("bad", ["verify", True, ["todo_check"], 1])
def test_create_refuses_an_unknown_kind(create, bad):
    r = create.post(title="x", quiet=bad)
    assert r.status_code == 400, r.text
    assert "quiet" in r.json()["error"]
    assert create.instances == {}
    assert Q.all_quiet() == {}


# --------------------------------------------------------------------------- #
# The row and the list route
# --------------------------------------------------------------------------- #
def test_row_carries_the_field(monkeypatch, tmp_path):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    chk = new_instance(
        InstanceOptions(title="check-a", path=str(tmp_path), program="bash")
    )
    mine = new_instance(
        InstanceOptions(title="mine", path=str(tmp_path), program="bash")
    )
    Q.mark("check-a", "todo_check")
    assert snapshot_mod._instance_json(chk, cheap=True)["quiet"] is True
    assert snapshot_mod._instance_json(mine, cheap=True)["quiet"] is False


def _list_with(monkeypatch, tmp_path, fresh_snapshot: bool):
    chk = new_instance(
        InstanceOptions(title="check-a", path=str(tmp_path), program="bash")
    )
    mine = new_instance(
        InstanceOptions(title="mine", path=str(tmp_path), program="bash")
    )
    monkeypatch.setattr(server.ENGINE, "instances", {"check-a": chk, "mine": mine})
    monkeypatch.setattr(server._remote, "merged_instances", lambda: [])
    monkeypatch.setattr(server, "_pending_rows", lambda: [])
    if fresh_snapshot:
        import time

        # The tick's cached rows, published BEFORE the mark changed: the
        # overlay must still serve the live value.
        cached = [
            {"title": "check-a", "quiet": False},
            {"title": "mine", "quiet": True},
        ]
        monkeypatch.setattr(server._events, "sessions_snapshot", lambda: cached)
        monkeypatch.setattr(server, "_SNAPSHOT_AT", time.time())
        monkeypatch.setattr(server, "_flock_overlay", lambda rows: None)
    else:
        monkeypatch.setattr(server, "_SNAPSHOT_AT", 0.0)


@pytest.mark.parametrize("fresh_snapshot", [False, True])
def test_list_route_returns_the_field(monkeypatch, tmp_path, fresh_snapshot):
    _list_with(monkeypatch, tmp_path, fresh_snapshot)
    Q.mark("check-a", "followup_check")
    r = client.get("/api/instances")
    assert r.status_code == 200, r.text
    by_title = {row["title"]: row for row in r.json()}
    assert by_title["check-a"]["quiet"] is True
    assert by_title["mine"]["quiet"] is False


# --------------------------------------------------------------------------- #
# POST /api/instances/{title}/unquiet
# --------------------------------------------------------------------------- #
def test_unquiet_route(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(
        server._events.BUS, "emit", lambda name, **kw: seen.append((name, kw))
    )
    _list_with(monkeypatch, tmp_path, fresh_snapshot=False)
    Q.mark("check-a", "todo_check")
    r = client.post("/api/instances/check-a/unquiet")
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "title": "check-a", "was_quiet": True}
    assert not Q.is_quiet("check-a")
    assert (
        "session.quiet_changed",
        {"session": "check-a", "data": {"quiet": False}},
    ) in seen
    # The very next listing has it loud.
    rows = {row["title"]: row for row in client.get("/api/instances").json()}
    assert rows["check-a"]["quiet"] is False
    # Again: fine, nothing changes.
    r = client.post("/api/instances/check-a/unquiet")
    assert r.json() == {"ok": True, "title": "check-a", "was_quiet": False}


def test_unquiet_route_404s_an_unknown_session(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    r = client.post("/api/instances/nope/unquiet")
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# The creators
# --------------------------------------------------------------------------- #
def test_todo_check_starts_a_quiet_session(monkeypatch, tmp_path):
    from backend.web.addons.todo import check as check_mod
    from backend.web.core import session_create

    calls = []

    async def fake(payload, **kw):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", fake)
    monkeypatch.setattr(server.ENGINE, "instances", {})
    entries = [
        ({"id": "t1", "text": "deploy is green"}, "none"),
        ({"id": "t2", "text": "cron"}, "none"),
    ]
    title, err = asyncio.run(check_mod._start(str(tmp_path), entries))
    assert err == ""
    assert calls[0]["quiet"] == "todo_check"
    rec = Q.info(title)
    assert rec["why"] == "todo_check" and rec["todo_ids"] == ["t1", "t2"]


def test_todo_check_failure_marks_nothing(monkeypatch, tmp_path):
    from backend.web.addons.todo import check as check_mod
    from backend.web.core import session_create

    async def refuse(payload, **kw):
        return 409, {"error": "no"}

    monkeypatch.setattr(session_create, "create_result", refuse)
    monkeypatch.setattr(server.ENGINE, "instances", {})
    title, err = asyncio.run(
        check_mod._start(str(tmp_path), [({"id": "t1", "text": "x"}, "none")])
    )
    assert title == "" and err == "no"
    assert Q.all_quiet() == {}


def test_followup_check_starts_a_quiet_session(monkeypatch, tmp_path):
    from backend.web.addons.followup import runner as R
    from backend.web.addons.followup import store as fu_store

    calls = []

    async def start(payload):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    checking = []
    monkeypatch.setattr(R, "start_session", start)
    monkeypatch.setattr(R, "title_taken", lambda t: False)
    monkeypatch.setattr(R, "origin_state", lambda t: "gone")
    monkeypatch.setattr(R, "port", lambda: 8765)
    monkeypatch.setattr(
        fu_store,
        "set_checking",
        lambda fid, via, s, now=None: checking.append((fid, via, s)),
    )
    row = {
        "id": "f1",
        "title": "Nightly job",
        "question": "did it run?",
        "repo_path": str(tmp_path),
    }
    asyncio.run(R.run_agent(row))
    assert calls[0]["quiet"] == "followup_check"
    assert checking == [("f1", "new", "check-nightly-job")]
    assert Q.info("check-nightly-job") == {
        "since": Q.info("check-nightly-job")["since"],
        "why": "followup_check",
        "followup_id": "f1",
    }


def test_todo_items_say_their_check_is_quiet():
    Q.mark("check-a", "todo_check", todo_ids=["t1"])
    items = [
        {"id": "t1", "check": {"session": "check-a", "state": "working"}},
        {"id": "t2", "check": {"session": "lead", "state": "working"}},
        {"id": "t3"},
    ]
    Q.overlay_todos(items)
    assert items[0]["check"]["quiet"] is True
    assert "quiet" not in items[1]["check"]
    assert "check" not in items[2]


# --------------------------------------------------------------------------- #
# The close sweep
# --------------------------------------------------------------------------- #
class _Engine:
    def __init__(self, *titles):
        self.instances = {t: SimpleNamespace(Title=t) for t in titles}
        self.lock = threading.RLock()


def _srv(*titles):
    return SimpleNamespace(ENGINE=_Engine(*titles))


@pytest.fixture
def sweep(monkeypatch):
    """:func:`Q.tick` over a fake engine: the to-do items, the follow-up rows
    and "is it idle" are the test's; a close drops the session the way
    ``end_session`` would (its removal drops the mark)."""
    state = SimpleNamespace(items={}, followups={}, idle=set(), closed=[], srv=_srv())
    monkeypatch.setattr(Q, "_todo_items", lambda: state.items)
    monkeypatch.setattr(Q, "_followup", lambda fid: state.followups.get(fid))
    monkeypatch.setattr(Q, "_idle", lambda srv, inst, title, row: title in state.idle)
    monkeypatch.setattr(server._events, "sessions_snapshot", lambda: [])

    def close(srv, title):
        state.closed.append(title)
        srv.ENGINE.instances.pop(title, None)
        Q.drop(title)
        return True

    monkeypatch.setattr(Q, "_close", close)
    return state


def test_todo_check_closes_once_reported_idle_and_past_grace(sweep):
    sweep.srv = _srv("check-a")
    Q.mark("check-a", "todo_check", todo_ids=["t1"], now=1000.0)
    sweep.items = {
        "t1": {
            "id": "t1",
            "check": {"session": "check-a", "state": "working", "at": 1001.0},
        }
    }
    sweep.idle.add("check-a")
    assert Q.tick(sweep.srv, now=1100.0) == []  # still working on it
    sweep.items["t1"]["check"]["state"] = "needs_you"  # the report landed
    assert Q.tick(sweep.srv, now=1200.0) == []  # grace starts now
    assert Q.tick(sweep.srv, now=1200.0 + Q.GRACE_S) == ["check-a"]
    assert sweep.closed == ["check-a"]
    assert not Q.is_quiet("check-a")


def test_a_busy_agent_is_not_closed(sweep):
    sweep.srv = _srv("check-a")
    Q.mark("check-a", "todo_check", todo_ids=["t1"], now=1000.0)
    sweep.items = {
        "t1": {
            "id": "t1",
            "check": {"session": "check-a", "state": "done", "at": 1001.0},
        }
    }
    Q.tick(sweep.srv, now=1100.0)
    assert Q.tick(sweep.srv, now=1200.0) == []  # not idle
    sweep.idle.add("check-a")
    assert Q.tick(sweep.srv, now=1201.0) == ["check-a"]


def test_an_unquieted_session_is_never_closed(sweep):
    sweep.srv = _srv("check-a")
    Q.mark("check-a", "todo_check", todo_ids=["t1"], now=1000.0)
    sweep.items = {
        "t1": {
            "id": "t1",
            "check": {"session": "check-a", "state": "done", "at": 1001.0},
        }
    }
    sweep.idle.add("check-a")
    Q.tick(sweep.srv, now=1100.0)
    Q.unquiet("check-a")
    assert Q.tick(sweep.srv, now=2000.0) == []
    assert "check-a" in sweep.srv.ENGINE.instances


def test_an_unstamped_todo_check_waits(sweep):
    """Between the create and ``store.start_check`` the item still holds its
    old check (or none): that is a check starting, not one that is over."""
    sweep.srv = _srv("check-a")
    Q.mark("check-a", "todo_check", todo_ids=["t1", "t2"], now=1000.0)
    sweep.items = {
        "t1": {
            "id": "t1",
            "check": {"session": "lead", "state": "stopped", "at": 500.0},
        },
        "t2": {"id": "t2"},
    }
    sweep.idle.add("check-a")
    assert Q.tick(sweep.srv, now=1010.0) == []
    assert Q.tick(sweep.srv, now=1100.0) == []
    # A to-do deleted, another checked elsewhere since: over.
    del sweep.items["t2"]
    sweep.items["t1"]["check"] = {"session": "other", "state": "working", "at": 1050.0}
    Q.tick(sweep.srv, now=1200.0)
    assert Q.tick(sweep.srv, now=1200.0 + Q.GRACE_S) == ["check-a"]


def test_followup_check_closes_once_its_result_is_recorded(sweep):
    sweep.srv = _srv("check-n")
    Q.mark("check-n", "followup_check", followup_id="f1", now=1000.0)
    sweep.followups = {
        "f1": {"id": "f1", "status": "checking", "checking": {"session": ""}}
    }
    sweep.idle.add("check-n")
    assert Q.tick(sweep.srv, now=1100.0) == []  # claimed, runner not done
    sweep.followups["f1"]["checking"]["session"] = "check-n"
    assert Q.tick(sweep.srv, now=1200.0) == []  # checking with it
    sweep.followups["f1"] = {"id": "f1", "status": "watching", "checking": None}
    Q.tick(sweep.srv, now=1300.0)
    assert Q.tick(sweep.srv, now=1300.0 + Q.GRACE_S) == ["check-n"]


def test_a_job_that_starts_again_resets_the_grace(sweep):
    sweep.srv = _srv("check-a")
    Q.mark("check-a", "todo_check", todo_ids=["t1"], now=1000.0)
    sweep.items = {
        "t1": {
            "id": "t1",
            "check": {"session": "check-a", "state": "done", "at": 1001.0},
        }
    }
    sweep.idle.add("check-a")
    Q.tick(sweep.srv, now=1100.0)
    sweep.items["t1"]["check"]["state"] = "working"  # checked again, same session
    assert Q.tick(sweep.srv, now=1100.0 + Q.GRACE_S) == []
    sweep.items["t1"]["check"]["state"] = "done"
    assert Q.tick(sweep.srv, now=1100.0 + Q.GRACE_S + 1) == []
    assert Q.tick(sweep.srv, now=1100.0 + 2 * Q.GRACE_S + 1) == ["check-a"]


def test_ordinary_sessions_are_never_touched(sweep):
    sweep.srv = _srv("mine")
    sweep.idle.add("mine")
    assert Q.tick(sweep.srv, now=1e9) == []
    assert sweep.closed == []


def test_the_real_close_is_the_keep_the_worktree_close(monkeypatch):
    """The sweep ends a session the way ✕ does: ``end_session(wipe=False)``
    — worktree and branch kept, Recently closed — never a delete."""
    from backend.web.core import session_end

    seen = []
    monkeypatch.setattr(
        session_end,
        "end_session",
        lambda engine, title, **kw: seen.append((title, kw)),
    )
    srv = SimpleNamespace(ENGINE=_Engine("check-a"))
    assert Q._close(srv, "check-a") is True
    assert seen == [("check-a", {"wipe": False})]


def test_idle_means_no_turn_no_question_no_queue(monkeypatch):
    """The row says idle and nothing waits; the live re-read
    (``auto_close._live_check``: a turn started since, a background job, a
    dialog) has the last word."""
    from backend.web.core import auto_close

    live = {"why": None}
    monkeypatch.setattr(
        auto_close, "_live_check", lambda srv, inst, t, row: live["why"]
    )
    srv, inst = object(), object()
    assert Q._idle(srv, inst, "t", {"activity": "idle", "asking": None})
    assert Q._idle(srv, inst, "t", {"activity": "offline"})
    assert Q._idle(srv, inst, "t", None)
    assert not Q._idle(srv, inst, "t", {"activity": "running"})
    assert not Q._idle(srv, inst, "t", {"activity": "idle", "asking": {"p": 0}})
    assert not Q._idle(srv, inst, "t", {"activity": "idle", "queue": {"pending": 2}})
    live["why"] = auto_close.R_BACKGROUND
    assert not Q._idle(srv, inst, "t", {"activity": "idle"})
