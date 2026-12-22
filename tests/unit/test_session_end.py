"""The commit half of ending a session (``core.session_end``): what must be
true the moment Close or Delete answers, before any teardown has run."""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from backend.web import server
from backend.web.core import recently_closed as rc
from backend.web.core import session_end
from backend.web.core import session_teardown as td

from tests.unit._ending import add, names, world


@pytest.fixture
def w(monkeypatch, tmp_path):
    eng, calls = world(monkeypatch, tmp_path)
    # Hold every teardown back: these tests look at the commit alone.
    started = []
    monkeypatch.setattr(td, "start", lambda record, wait=False: started.append((record, wait)))
    calls.started = started
    return eng, calls


def _journal():
    path = os.environ["MINDFLOCK_TEARDOWNS_FILE"]
    return json.load(open(path)) if os.path.exists(path) else []


def test_the_commit_runs_no_subprocess_and_touches_no_tmux(w, tmp_path, monkeypatch):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    add(eng, calls, "a", wt)

    def _no(*a, **k):
        raise AssertionError("the commit started a subprocess: %r" % (a,))

    monkeypatch.setattr(subprocess, "Popen", _no)
    monkeypatch.setattr(subprocess, "run", _no)
    out = session_end.end_session(eng, "a", wipe=False, wait=False)
    assert out == {"title": "a", "wiped": False, "children": []}
    # Nothing slow happened: no kill, no store drop, no hook.
    assert names(calls) == []
    assert wt.is_dir()
    # Everything that makes it "closed" did.
    assert "a" not in eng.instances
    assert eng.saves == [{"a"}]
    assert [e["title"] for e in rc._load_recently_closed()] == ["a"]
    assert calls.events == [("session.deleted", "a", {"closed": True})]
    # The teardown was handed its record, not run.
    ((record, wait),) = calls.started
    assert wait is False and record.title == "a" and record.worktree == str(wt)


def test_the_undo_record_is_on_disk_before_the_answer(w, tmp_path):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    seen = []
    real = eng.save
    eng.save = lambda **k: (seen.append([e["title"] for e in rc._load_recently_closed()]), real(**k))
    session_end.end_session(eng, "a", wipe=False, wait=False)
    assert seen == [["a"]]  # recorded before the registry change was saved


def test_the_journal_holds_the_record_before_the_session_leaves(w, tmp_path):
    eng, calls = w
    inst = add(eng, calls, "a", tmp_path)
    seen = []
    real = eng.save
    eng.save = lambda **k: (seen.append(_journal()), real(**k))
    session_end.end_session(eng, "a", wipe=True, scrub=True, wait=False)
    ((rec,),) = seen
    assert rec["title"] == "a" and rec["wipe"] is True and rec["scrub"] is True
    assert rec["agent_tmux"] == td.tmux.to_mindflock_tmux_name("a")
    assert rec["shell_tmux"] == server._shell_tmux_name("a")
    assert rec["worktree"] == str(tmp_path)
    assert rec["created"] == inst.CreatedAt.isoformat()
    assert rec["data"] == {"title": "a", "status": int(server.session.Running)}
    assert rec["entry_id"] == rc._load_recently_closed()[0]["id"]
    # While it is pending the name is marked as ending.
    assert td.pending("a") and td.is_ending(rec["agent_tmux"])


def test_folder_in_use_changes_nothing(w, tmp_path):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    add(eng, calls, "origin", wt)
    add(eng, calls, "copy", wt, in_place=True)
    with pytest.raises(session_end.FolderInUse) as err:
        session_end.end_session(eng, "origin", wipe=True, wait=False)
    assert err.value.sessions == ["copy"]
    assert sorted(eng.instances) == ["copy", "origin"]
    assert eng.saves == [] and calls.events == [] and calls.started == []
    assert rc._load_recently_closed() == [] and _journal() == []
    assert not td.pending("origin")


def test_unknown_title_raises_and_changes_nothing(w):
    eng, calls = w
    with pytest.raises(session_end.SessionNotFound):
        session_end.end_session(eng, "nope", wipe=False, wait=False)
    assert eng.saves == [] and _journal() == []


def test_children_move_up_at_the_commit(w, tmp_path):
    eng, calls = w
    add(eng, calls, "top", tmp_path / "t")
    add(eng, calls, "mid", tmp_path / "m", parent="top")
    kid = add(eng, calls, "kid", tmp_path / "k", parent="mid")
    out = session_end.end_session(eng, "mid", wipe=False, wait=False)
    assert out["children"] == ["kid"] and kid.Parent == "top"
    assert calls.events == [
        ("session.deleted", "mid", {"closed": True, "children": ["kid"]})
    ]


def test_wait_runs_the_teardown_before_returning(monkeypatch, tmp_path):
    eng, calls = world(monkeypatch, tmp_path)
    add(eng, calls, "a", tmp_path)
    session_end.end_session(eng, "a", wipe=False)  # wait is the default
    assert names(calls) == [
        "kill_agent",
        "kill_shell",
        "window",
        "alias",
        "forget",
        "ports",
        "removed",
    ]
    assert not td.pending("a") and _journal() == []


# --- the bulk commit ---------------------------------------------------------


def test_bulk_is_one_record_write_one_journal_write_one_save(w, tmp_path, monkeypatch):
    eng, calls = w
    for i in range(10):
        add(eng, calls, "s%d" % i, tmp_path / ("wt%d" % i))
    writes = []
    real = td.atomic_write_json
    monkeypatch.setattr(td, "atomic_write_json", lambda p, d: (writes.append(len(d)), real(p, d)))
    out = session_end.end_sessions(
        eng, ["s%d" % i for i in range(10)] + ["ghost"], wipe=False
    )
    assert [e["title"] for e in out["ended"]] == ["s%d" % i for i in range(10)]
    assert out["in_use"] == {} and list(out["failed"]) == ["ghost"]
    assert calls.rc_saves == [10]  # ONE Recently closed write
    assert writes == [10]  # ONE journal write
    assert eng.saves == [{"s%d" % i for i in range(10)}]  # ONE save
    assert eng.instances == {}
    assert len(calls.started) == 10 and names(calls) == []
    # Newest first, like ten closes in a row; all there.
    assert [e["title"] for e in rc._load_recently_closed()] == [
        "s%d" % i for i in reversed(range(10))
    ]
    assert [e[0] for e in calls.events] == ["session.deleted"] * 10


def test_bulk_wipe_refuses_like_single_ends_in_a_row(w, tmp_path):
    eng, calls = w
    shared = tmp_path / "shared"
    shared.mkdir()
    own = tmp_path / "own"
    own.mkdir()
    add(eng, calls, "origin", shared)
    add(eng, calls, "copy", shared, in_place=True)
    add(eng, calls, "solo", own)
    # origin first: its copy is still live, so it is refused and untouched.
    out = session_end.end_sessions(eng, ["origin", "copy", "solo"], wipe=True)
    assert out["in_use"] == {"origin": ["copy"]}
    assert [e["title"] for e in out["ended"]] == ["copy", "solo"]
    assert list(eng.instances) == ["origin"]
    # copy first: by the time origin is judged, the copy has ended.
    add(eng, calls, "copy", shared, in_place=True)
    out = session_end.end_sessions(eng, ["copy", "origin"], wipe=True)
    assert out["in_use"] == {} and [e["title"] for e in out["ended"]] == ["copy", "origin"]


def test_bulk_with_nothing_to_end_writes_nothing(w):
    eng, calls = w
    out = session_end.end_sessions(eng, ["x", "y"], wipe=False)
    assert out["ended"] == [] and sorted(out["failed"]) == ["x", "y"]
    assert eng.saves == [] and calls.rc_saves == [] and _journal() == []


# --- POST /api/instances/end -------------------------------------------------


@pytest.fixture
def api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    eng, calls = world(monkeypatch, tmp_path)
    return eng, calls, TestClient(server.app)


def test_bulk_route_closes_all_with_one_write_each(api, tmp_path):
    eng, calls, client = api
    for i in range(10):
        add(eng, calls, "s%d" % i, tmp_path / ("wt%d" % i))
    r = client.post(
        "/api/instances/end", json={"titles": ["s%d" % i for i in range(10)]}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["in_use"] == {} and body["failed"] == {}
    assert [e["title"] for e in body["ended"]] == ["s%d" % i for i in range(10)]
    assert all(e["wiped"] is False for e in body["ended"])
    assert calls.rc_saves == [10] and len(eng.saves) == 1
    assert eng.instances == {} and calls.live == set()
    assert len(rc._load_recently_closed()) == 10


def test_bulk_route_delete_reports_folders_in_use_and_unknown_titles(api, tmp_path):
    eng, calls, client = api
    shared = tmp_path / "shared"
    shared.mkdir()
    own = tmp_path / "own"
    own.mkdir()
    add(eng, calls, "origin", shared)
    add(eng, calls, "copy", shared, in_place=True)
    solo = add(eng, calls, "solo", own)
    r = client.post(
        "/api/instances/end",
        json={"titles": ["origin", "solo", "ghost"], "wipe": True, "scrub": True},
    )
    body = r.json()
    assert body["in_use"] == {"origin": ["copy"]}
    assert body["failed"] == {"ghost": server.SESSION_GONE_DETAIL}
    assert body["ended"] == [{"title": "solo", "wiped": True, "children": []}]
    assert solo.kills == 1 and not own.exists()
    assert sorted(eng.instances) == ["copy", "origin"] and shared.is_dir()


def test_bulk_route_applies_the_single_routes_refusals(api, tmp_path, monkeypatch):
    eng, calls, client = api
    add(eng, calls, "moving", tmp_path / "m")
    add(eng, calls, "peer", tmp_path / "p")
    add(eng, calls, "plain", tmp_path / "x")
    monkeypatch.setattr(
        server._input_hold, "reason", lambda t: "moving to laptop" if t == "moving" else ""
    )
    monkeypatch.setattr(
        server._peer_guard, "is_peer_session", lambda inst: inst.Title == "peer"
    )
    # Close: a session moving between devices waits, as on /close.
    body = client.post(
        "/api/instances/end", json={"titles": ["moving", "plain"]}
    ).json()
    assert [e["title"] for e in body["ended"]] == ["plain"]
    assert "moving to laptop" in body["failed"]["moving"]
    # Delete: a shared-folder session is refused, as on /cleanup.
    body = client.post(
        "/api/instances/end", json={"titles": ["peer"], "wipe": True, "scrub": True}
    ).json()
    assert body["ended"] == [] and "shared-folder" in body["failed"]["peer"]
    assert sorted(eng.instances) == ["moving", "peer"]


def test_bulk_route_rejects_a_bad_body(api):
    _eng, _calls, client = api
    for bad in ({}, {"titles": "a"}, {"titles": [""]}, {"titles": [1]}):
        assert client.post("/api/instances/end", json=bad).status_code == 400
    assert client.post("/api/instances/end", json={"titles": []}).json()["ended"] == []


def test_single_routes_answer_from_the_commit(api, tmp_path, monkeypatch):
    eng, calls, client = api
    add(eng, calls, "a", tmp_path / "a")
    waits = []
    real = session_end.end_session
    monkeypatch.setattr(
        session_end,
        "end_session",
        lambda *a, **k: (waits.append(k.get("wait")), real(*a, **k))[1],
    )
    r = client.post("/api/instances/a/close")
    assert r.json() == {"ok": True, "title": "a", "wiped": False, "children": []}
    assert waits == [False]
