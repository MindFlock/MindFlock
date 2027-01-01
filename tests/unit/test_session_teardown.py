"""The teardown half of ending a session (``core.session_teardown``): what
runs behind the answer, its retries, the failure report, the journal replay,
and what keeps a reused title safe."""

from __future__ import annotations

import datetime
import json
import os
import threading
import time

import pytest

from backend.web import server
from backend.web.core import agent_sessions
from backend.web.core import recently_closed as rc
from backend.web.core import rename
from backend.web.core import session_end
from backend.web.core import session_teardown as td

from tests.unit._ending import Inst, add, names, world


@pytest.fixture
def w(monkeypatch, tmp_path):
    return world(monkeypatch, tmp_path)


def _journal():
    path = os.environ["MINDFLOCK_TEARDOWNS_FILE"]
    return json.load(open(path)) if os.path.exists(path) else []


def _failures(calls):
    return [e for e in calls.events if e[0] == "session.teardown_failed"]


# --- the steps ---------------------------------------------------------------


def test_close_stops_both_tmux_sessions_and_keeps_the_folder(w, tmp_path):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    inst = add(eng, calls, "a", wt)
    session_end.end_session(eng, "a", wipe=False)
    assert calls.live == set() and inst.kills == 0 and wt.is_dir()
    assert ("removed", "a") in calls and ("forget", "a") in calls
    assert _journal() == [] and td.failed() == [] and not td.pending("a")


def test_delete_removes_the_folder_through_the_instance(w, tmp_path):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    inst = add(eng, calls, "a", wt)
    session_end.end_session(eng, "a", wipe=True, scrub=True)
    assert inst.kills == 1 and not wt.exists()
    # The agent's tmux session ends FIRST (judge 10), then its shell (judge
    # 13: everything the session runs ends before its folder moves), then
    # the folder moves and the instance's Kill runs.
    assert names(calls)[:3] == [
        "kill_agent",
        "kill_shell",
        "rz_forget",
    ] and "rz_after" in names(calls)
    assert ("outline", str(wt)) in calls and ("trust", str(wt)) in calls
    assert _failures(calls) == []


def test_a_step_is_tried_again_and_then_succeeds(w, tmp_path, monkeypatch):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    left = [2]
    real = server._kill_shell_session

    def _flaky(title):
        if left[0]:
            left[0] -= 1
            raise OSError("tmux busy")
        real(title)

    monkeypatch.setattr(server, "_kill_shell_session", _flaky)
    session_end.end_session(eng, "a", wipe=False)
    assert left == [0] and calls.live == set()
    assert _failures(calls) == [] and _journal() == [] and td.failed() == []


def test_a_teardown_that_keeps_failing_says_so_and_stays_listed(w, tmp_path):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    agent = td.tmux.to_mindflock_tmux_name("a")
    calls.stuck.add(agent)
    session_end.end_session(eng, "a", wipe=False)
    # Tried TRIES times, then reported once.
    assert names(calls).count("kill_agent") == td.TRIES
    ((_, title, data),) = _failures(calls)
    assert title == "a" and data["step"] == "agent" and data["title"] == "a"
    assert "still running" in data["error"]
    # The other steps ran all the same.
    assert ("kill_shell", "a") in calls and ("removed", "a") in calls
    # Listed, journalled with what is left, and no longer "pending".
    (listed,) = td.failed()
    assert listed["id"] == data["id"] and listed["step"] == "agent"
    (rec,) = _journal()
    assert rec["failed"]["step"] == "agent"
    assert rec["done"] == ["shell", "window", "state"]
    assert not td.pending("a")

    # Retry: only the failed step runs again; then it is gone.
    calls.stuck.clear()
    del calls[:]
    assert td.retry(listed["id"]) is True
    assert names(calls) == ["kill_agent"]
    assert td.failed() == [] and _journal() == []
    assert td.retry(listed["id"]) is False


def test_dismiss_forgets_a_failed_teardown(w, tmp_path):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    calls.stuck.add(server._shell_tmux_name("a"))
    session_end.end_session(eng, "a", wipe=False)
    (listed,) = td.failed()
    assert listed["step"] == "shell"
    assert td.dismiss(listed["id"]) is True
    assert td.failed() == [] and _journal() == []
    assert td.dismiss(listed["id"]) is False


def test_a_folder_that_will_not_go_is_a_failure(w, tmp_path):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    inst = add(eng, calls, "a", wt)
    inst.kill_mode = "leave"
    session_end.end_session(eng, "a", wipe=True)
    ((_, _t, data),) = _failures(calls)
    assert data["step"] == "agent" and str(wt) in data["error"] and data["wipe"] is True
    assert td.failed()[0]["folder"] == str(wt)


def test_delete_keeps_a_folder_another_session_moved_into(w, tmp_path):
    # The refusal at the commit was true then; the teardown asks again.
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    inst = add(eng, calls, "a", wt)
    held = []
    monkeypatch_start = td.start
    td.start = lambda record, wait=False: held.append(record)
    try:
        session_end.end_session(eng, "a", wipe=True, wait=False)
    finally:
        td.start = monkeypatch_start
    add(eng, calls, "late", wt, in_place=True)
    td.start(held[0], wait=True)
    assert inst.kills == 0 and wt.is_dir()
    assert ("kill_agent", "a") in calls  # the agent still stops
    assert ("outline", str(wt)) not in calls and ("window", str(wt)) not in calls
    assert _failures(calls) == []


# --- behind the answer -------------------------------------------------------


@pytest.fixture
def background(monkeypatch):
    """Teardowns on the real pool, as in a server."""
    monkeypatch.setattr(td, "INLINE", False)
    yield
    assert td.drain(10)


def test_the_answer_does_not_wait_for_the_teardown(
    w, tmp_path, background, monkeypatch
):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    gate = threading.Event()
    real = server._kill_agent_session
    monkeypatch.setattr(
        server, "_kill_agent_session", lambda t: (gate.wait(60), real(t))
    )
    t0 = time.monotonic()
    session_end.end_session(eng, "a", wipe=False, wait=False)
    assert time.monotonic() - t0 < 10  # waiting for the kill is a minute
    assert "a" not in eng.instances and td.pending("a")
    assert td.tmux.to_mindflock_tmux_name("a") in calls.live  # not killed yet
    gate.set()
    assert td.wait("a", 10) is True
    assert calls.live == set() and not td.pending("a")


def test_a_namesake_waits_for_the_pending_teardown(
    w, tmp_path, background, monkeypatch
):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    gate = threading.Event()
    real = server._kill_agent_session
    monkeypatch.setattr(
        server, "_kill_agent_session", lambda t: (gate.wait(10), real(t))
    )
    session_end.end_session(eng, "a", wipe=False, wait=False)
    # The title pickers step past it; a join on it times out while it runs.
    assert server._unique_title("a") == "a-2"
    assert td.wait("a", 0.05) is False
    order = []

    def _create():
        assert td.wait("a", 10) is True
        # Only now does the new session take the name and start its tmux.
        order.append(("created", sorted(c[0] for c in calls if c[1] == "a")))
        add(eng, calls, "a", tmp_path)

    t = threading.Thread(target=_create)
    t.start()
    time.sleep(0.1)
    assert order == []  # still waiting
    gate.set()
    t.join(10)
    ((_, done),) = order
    assert "kill_agent" in done and "removed" in done  # the old one finished first
    # ...and nothing of the old teardown ran after the namesake started.
    assert td.tmux.to_mindflock_tmux_name("a") in calls.live
    assert server._unique_title("a") == "a-2"  # taken by the live one now


def test_a_title_taken_without_waiting_keeps_its_tmux_and_state(w, tmp_path):
    # The backstop for a creator that did not join: the teardown acts on the
    # instance it captured, and sees that the title is somebody else's.
    eng, calls = w
    wt = tmp_path / "old"
    wt.mkdir()
    old = add(eng, calls, "a", wt)
    held = []
    real_start = td.start
    td.start = lambda record, wait=False: held.append(record)
    try:
        session_end.end_session(eng, "a", wipe=False, wait=False)
    finally:
        td.start = real_start
    new_wt = tmp_path / "new"
    new_wt.mkdir()
    new = add(eng, calls, "a", new_wt)
    assert new is not old
    td.start(held[0], wait=True)
    assert [c for c in names(calls) if c.startswith("kill")] == []
    assert "forget" not in names(calls) and "removed" not in names(calls)
    assert td.tmux.to_mindflock_tmux_name("a") in calls.live
    assert eng.instances["a"] is new


def test_ensure_agent_session_refuses_a_name_that_is_ending(w, tmp_path, monkeypatch):
    eng, calls = w
    inst = add(eng, calls, "a", tmp_path)
    held = []
    monkeypatch.setattr(td, "start", lambda record, wait=False: held.append(record))
    session_end.end_session(eng, "a", wipe=False, wait=False)
    probed = []
    monkeypatch.setattr(server, "_live_session_name", lambda n: probed.append(n))
    # A terminal socket reconnecting with the instance it already held.
    name, err = agent_sessions._ensure_agent_session(inst, "a")
    assert err == td.ENDING_REFUSED and name == td.tmux.to_mindflock_tmux_name("a")
    assert probed == []  # refused before it even looked for a session to attach


def test_rename_to_a_name_that_is_still_closing_is_refused(w, tmp_path, monkeypatch):
    eng, calls = w
    add(eng, calls, "a", tmp_path / "a")
    add(eng, calls, "b", tmp_path / "b")
    monkeypatch.setattr(td, "start", lambda record, wait=False: None)
    monkeypatch.setattr(td, "JOIN_TIMEOUT_S", 0.05)
    session_end.end_session(eng, "a", wipe=False, wait=False)
    res = rename.rename_session(server, "b", "a")
    assert res.status == 409 and res.body.get("closing") is True
    assert "b" in eng.instances


# --- after a restart ---------------------------------------------------------


def _crash():
    """Forget everything in memory, as a new server process would."""
    td.ENDING.clear()
    td._FAILED.clear()


def _commit_then_crash(eng, calls, title, wt, **kw):
    real_start = td.start
    td.start = lambda record, wait=False: None
    try:
        session_end.end_session(eng, title, wait=False, **kw)
    finally:
        td.start = real_start
    _crash()


def test_replay_finishes_a_close_the_crash_interrupted(w, tmp_path):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    _commit_then_crash(eng, calls, "a", tmp_path, wipe=False)
    assert len(_journal()) == 1 and len(calls.live) == 2
    assert td.replay(eng, wait=True) == 1
    assert calls.live == set()
    assert ("removed", "a") in calls and _journal() == []


def test_replay_finishes_a_delete_from_the_journal_alone(w, tmp_path, monkeypatch):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    add(eng, calls, "a", wt)
    _commit_then_crash(eng, calls, "a", wt, wipe=True, scrub=True)
    rebuilt = []

    def _from_data(data, attach=True):
        assert attach is False
        inst = Inst(data.title, wt)
        rebuilt.append(inst)
        return inst

    import backend.session.instance as _instance
    import backend.session.storage as _storage

    monkeypatch.setattr(_instance, "FromInstanceData", _from_data)
    monkeypatch.setattr(
        _storage.InstanceData,
        "from_dict",
        staticmethod(lambda d: type("D", (), {"title": d["title"]})()),
    )
    assert td.replay(eng, wait=True) == 1
    assert len(rebuilt) == 1 and rebuilt[0].kills == 1 and not wt.exists()
    assert calls.live == set() and _journal() == []


def test_replay_leaves_a_session_whose_close_never_saved(w, tmp_path):
    # The crash came between the journal write and the save: on boot the
    # session is still in state.json. It was never closed.
    eng, calls = w
    inst = add(eng, calls, "a", tmp_path)
    _commit_then_crash(eng, calls, "a", tmp_path, wipe=False)
    assert [e["title"] for e in rc._load_recently_closed()] == ["a"]
    eng.instances["a"] = inst  # what loading state.json gives back
    assert td.replay(eng, wait=True) == 0
    assert names(calls) == [] and len(calls.live) == 2
    assert _journal() == [] and rc._load_recently_closed() == []


def test_replay_never_touches_a_later_session_of_the_same_name(w, tmp_path):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    add(eng, calls, "a", wt)
    _commit_then_crash(eng, calls, "a", wt, wipe=True)
    later = add(eng, calls, "a", wt)
    later.CreatedAt = datetime.datetime(2026, 12, 2)
    td.replay(eng, wait=True)
    assert [c for c in names(calls) if c.startswith("kill")] == []
    assert later.kills == 0 and wt.is_dir() and len(calls.live) == 2
    # Its folder is in use by that session: kept, and nothing to report.
    assert _failures(calls) == []


def test_replay_keeps_a_folder_a_closed_session_can_reopen(w, tmp_path, monkeypatch):
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    add(eng, calls, "a", wt)
    _commit_then_crash(eng, calls, "a", wt, wipe=True)
    # Since then another session used the folder and was closed (not deleted).
    rc._record_closed(Inst("b", wt), wiped=False)
    td.replay(eng, wait=True)
    assert wt.is_dir()
    assert _failures(calls) == []


def test_a_bad_journal_is_not_fatal(w):
    eng, calls = w
    path = os.environ["MINDFLOCK_TEARDOWNS_FILE"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("{not json")
    assert td.replay(eng, wait=True) == 0
    with open(path, "w") as f:
        json.dump([{"id": "x"}, "junk", {"id": "y", "title": "t", "agent_tmux": ""}], f)
    assert td.replay(eng, wait=True) == 0
    assert _journal() == []


def test_no_kill_for_a_shell_session_that_is_not_there(w, tmp_path):
    """Most sessions never opened a shell: the second tmux kill is skipped
    when tmux says there is no such session."""
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    calls.live.discard(server._shell_tmux_name("a"))
    session_end.end_session(eng, "a", wipe=False)
    assert ("kill_agent", "a") in calls and ("kill_shell", "a") not in calls
    assert _failures(calls) == [] and td.failed() == []


def test_a_shell_probe_with_no_answer_still_kills(w, tmp_path, monkeypatch):
    eng, calls = w
    add(eng, calls, "a", tmp_path)
    monkeypatch.setattr(td, "_tmux_gone", lambda name: False)
    session_end.end_session(eng, "a", wipe=False)
    assert ("kill_shell", "a") in calls and calls.live == set()


def test_delete_moves_nothing_while_the_agent_wont_end(w, tmp_path):
    """Judge 10: the agent and its tmux session end before the folder
    moves. One that won't end keeps the folder where it is, and the
    teardown says why (listed, retried)."""
    eng, calls = w
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / "notes.md").write_text("mine\n")
    inst = add(eng, calls, "a", wt)
    calls.stuck.add(td.tmux.to_mindflock_tmux_name("a"))
    session_end.end_session(eng, "a", wipe=True, scrub=True)
    assert inst.kills == 0 and (wt / "notes.md").read_text() == "mine\n"
    assert any("still running" in str(e) for e in _failures(calls)), calls.events
