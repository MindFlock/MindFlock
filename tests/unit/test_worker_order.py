"""Worker order + orchestrator fences (``core.worker_order``,
``core.worker_order_driver``, the per-session fence in ``red_zones``).

The planner is pure and tested on its own; the driver runs against a fake
server namespace with the REAL prompt queue, zone store and guard files
(``conftest`` points every store at tmp), and the hook end-to-end through the
generated command, as ``test_tool_hook`` does.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.config import red_zones as rz
from backend.providers import activity_markers as am
from backend.web import server
from backend.web.core import mailbox, prompt_queue, team_runs, thread
from backend.web.core import worker_order as wo
from backend.web.core.engine import DiskView
from backend.web.core import worker_order_driver as drv


# --------------------------------------------------------------------------- #
# The planner (pure)
# --------------------------------------------------------------------------- #
def _rec(**kw):
    rec = wo._blank_parent(1.0)
    rec.update(kw)
    return rec


def _alive(*titles, report=None, fenced=True):
    return {
        t: {"exists": True, "report": (report or {}).get(t), "fenced": fenced}
        for t in titles
    }


def _apply(rec, acts):
    for kind, t, _d in acts:
        w = rec["workers"][t]
        if kind == "release":
            w["state"] = "running"
            w.pop("start_now", None)
        elif kind in ("done", "stopped"):
            w["state"] = kind
        elif kind == "forget":
            rec["workers"].pop(t)


def test_unordered_workers_release_at_once():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0)
    wo.add_worker(rec, "w2", created=1.0)
    acts = wo.plan(rec, _alive("w1", "w2"))
    assert [(k, t) for k, t, _ in acts] == [("release", "w1"), ("release", "w2")]


def test_after_holds_until_the_predecessor_reports_done():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0)
    w2 = wo.add_worker(rec, "w2", created=1.0, after=["w1"])
    assert w2["after"] == ["w1"] and w2["why"] == {"w1": "asked"}
    _apply(rec, wo.plan(rec, _alive("w1", "w2")))
    assert rec["workers"]["w1"]["state"] == "running"
    assert rec["workers"]["w2"]["state"] == "held"
    # Still working: nothing moves.
    assert wo.plan(rec, _alive("w1", "w2")) == []
    acts = wo.plan(rec, _alive("w1", "w2", report={"w1": "done"}))
    assert ("done", "w1", "reported done") in acts
    assert ("release", "w2", "") in acts


def test_blocked_frees_its_slot_but_keeps_dependents_held():
    rec = _rec(mode="serial")
    wo.add_worker(rec, "w1", created=1.0)
    wo.add_worker(rec, "w2", created=1.0)  # serial: after w1
    wo.add_worker(rec, "w3", created=1.0, overlaps={})
    assert rec["workers"]["w2"]["after"] == ["w1"]
    assert rec["workers"]["w3"]["after"] == ["w2"]
    _apply(rec, wo.plan(rec, _alive("w1", "w2", "w3")))
    _apply(rec, wo.plan(rec, _alive("w1", "w2", "w3", report={"w1": "blocked"})))
    assert rec["workers"]["w1"]["state"] == "stopped"
    assert rec["workers"]["w2"]["state"] == "held"
    view = wo.view(rec, _alive("w1", "w2", "w3"))
    w2 = view["steps"][1]["workers"][0]
    assert w2["word"] == "waiting" and "w1 (stopped" in w2["detail"]
    # The orchestrator starts it anyway.
    assert wo.set_policy(rec, start_now=["w2"]) == []
    acts = wo.plan(rec, _alive("w1", "w2", "w3"))
    assert ("release", "w2", "started by hand") in acts


def test_cap_releases_oldest_first_as_slots_free():
    rec = _rec(max_parallel=2)
    for t in ("a", "b", "c", "d"):
        wo.add_worker(rec, t, created=1.0)
    _apply(rec, wo.plan(rec, _alive("a", "b", "c", "d")))
    assert [t for t, w in rec["workers"].items() if w["state"] == "running"] == [
        "a",
        "b",
    ]
    view = wo.view(rec, _alive("a", "b", "c", "d"))
    c = [w for w in view["steps"][0]["workers"] if w["title"] == "c"][0]
    assert c["detail"] == "for a free slot (2 at a time)"
    _apply(rec, wo.plan(rec, _alive("a", "b", "c", "d", report={"b": "failed"})))
    assert rec["workers"]["c"]["state"] == "running"
    assert rec["workers"]["d"]["state"] == "held"


def test_a_pending_fence_holds_the_release():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0, fence={"only": ["a/**"]})
    assert wo.plan(rec, _alive("w1", fenced=False)) == []
    assert wo.plan(rec, _alive("w1")) == [("release", "w1", "")]


def test_gone_workers():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0)
    wo.add_worker(rec, "w2", created=1.0, after=["w1"])
    _apply(rec, wo.plan(rec, _alive("w1", "w2")))
    # w1 deleted (merged and removed): done, and w2 goes.
    acts = wo.plan(rec, {"w1": {"exists": False}, **_alive("w2")})
    assert ("done", "w1", "gone") in acts and ("release", "w2", "") in acts
    # A held worker deleted before it started is forgotten.
    rec2 = _rec()
    wo.add_worker(rec2, "x", created=1.0, after=["y"])
    assert wo.plan(rec2, {"x": {"exists": False}}) == [
        ("forget", "x", "deleted before it started")
    ]


def test_steps_order_spawned_and_planned_workers():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0)
    assert wo.set_policy(rec, steps=[["w1", "w2"], ["w3"]]) == []
    # w3 is not spawned yet: it picks the step up when it is.
    w3 = wo.add_worker(rec, "w3", created=1.0)
    assert set(w3["after"]) == {"w1", "w2"} and w3["why"]["w2"] == "step"
    view = wo.view(rec, _alive("w1", "w3"))
    assert [[w["title"] for w in s["workers"]] for s in view["steps"]] == [
        ["w1", "w2"],
        ["w3"],
    ]
    planned = view["steps"][0]["workers"][1]
    assert planned["planned"] and planned["word"] == "not started"
    # w2 not spawned → "missing" → w3 waits.
    _apply(rec, wo.plan(rec, _alive("w1", "w3", report={"w1": "done"})))
    assert rec["workers"]["w3"]["state"] == "held"
    assert (
        "w2 (not started yet)"
        in wo.view(rec, _alive("w1", "w3"))["steps"][1]["workers"][0]["detail"]
    )


def test_set_policy_refuses_cycles_and_bad_input_whole():
    rec = _rec()
    wo.add_worker(rec, "a", created=1.0)
    wo.add_worker(rec, "b", created=1.0, after=["a"])
    probs = wo.set_policy(rec, after={"a": ["b"]}, mode="serial")
    assert any("cycle" in p for p in probs)
    assert rec["mode"] == "parallel"  # nothing half-applied
    assert wo.set_policy(rec, mode="sideways")
    assert wo.set_policy(rec, max_parallel=99)
    assert wo.set_policy(rec, after={"nobody": []})
    assert wo.set_policy(rec, steps=[["a"], ["a"]])


def test_would_cycle_and_steps_of():
    assert wo.would_cycle({"a": ["b"], "b": ["c"], "c": ["a"]}) == ["a", "b", "c", "a"]
    assert wo.would_cycle({"a": ["b"], "b": []}) == []
    rec = _rec(planned={"d": ["c"]})
    for t, after in (("a", []), ("b", ["a"]), ("c", ["a", "b"])):
        wo.add_worker(rec, t, created=1.0, after=after)
    assert wo.steps_of(rec) == {"a": 1, "b": 2, "c": 3, "d": 4}


def test_overlap_reason_and_fence_text():
    rec = _rec()
    wo.add_worker(rec, "w1", created=1.0)
    w = wo.add_worker(rec, "w2", created=1.0, overlaps={"w1": "src/api.py"})
    assert w["after"] == ["w1"] and w["why"]["w1"] == "overlap: src/api.py"
    text = wo.fence_text(
        {"only": ["src/**"], "keep_out": ["db/"], "reason": "x"}, "orch"
    )
    assert "set by orch" in text and "ONLY: src/**" in text and "OUT" in text
    assert wo.fence_text(None) == "" and wo.fence_text({"only": []}) == ""


def test_paths_overlap_is_the_split_rule():
    files = ["src/api.py", "src/db.py", "tests/test_api.py"]
    assert team_runs.paths_overlap(["src/**"], ["src/api.py"], files)
    assert team_runs.paths_overlap(["src/*.py"], ["src/api.py"], files)
    assert team_runs.paths_overlap(["**/*.py"], ["tests/**"], [])
    assert not team_runs.paths_overlap(["src/api.py"], ["src/db.py"], files)
    assert not team_runs.paths_overlap(["src/**"], [], files)


def test_store_keys_by_parent_creation_time():
    with wo.edit() as data:
        rec = wo.parent_rec(data, "orch", 10.0, make=True)
        wo.add_worker(rec, "w1", created=11.0)
    assert wo.parent_rec(wo.load(), "orch", 10.0)["workers"]
    # A namesake orchestrator (another creation time) starts clean.
    assert wo.parent_rec(wo.load(), "orch", 99.0) is None
    with wo.edit() as data:
        assert wo.parent_rec(data, "orch", 99.0, make=True)["workers"] == {}


# --------------------------------------------------------------------------- #
# The prompt queue's held flag
# --------------------------------------------------------------------------- #
def test_held_queue_stays_off_when_something_is_enqueued():
    prompt_queue.enqueue("w", "the task")
    prompt_queue.set_flags("w", enabled=False, held=True)
    prompt_queue.enqueue("w", "a message queued mid-hold")
    st = prompt_queue.get_state("w")
    assert st["enabled"] is False and st["held"] is True
    prompt_queue.set_flags("w", enabled=True, held=False)
    st = prompt_queue.get_state("w")
    assert st["enabled"] is True and "held" not in st


# --------------------------------------------------------------------------- #
# The driver, against a fake server
# --------------------------------------------------------------------------- #
def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _repo(path):
    os.makedirs(path)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "t@t")
    _git(path, "config", "user.name", "t")
    for rel in ("a/x.py", "b/y.py"):
        os.makedirs(os.path.join(path, os.path.dirname(rel)), exist_ok=True)
        with open(os.path.join(path, rel), "w") as fh:
            fh.write("1\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-qm", "base")
    return path


class _WT:
    def __init__(self, sha):
        self.baseCommitSHA = sha

    def GetBaseCommitSHA(self):  # noqa: N802
        return self.baseCommitSHA


class _Inst:
    def __init__(self, title, wt, parent="", created=100.0, branch="", in_place=False):
        self.Title = title
        self.Parent = parent
        self.Branch = branch
        self.InPlace = in_place
        self.created = created
        self._wt = wt
        self.gw = _WT("")

    def GetWorktreePath(self):  # noqa: N802
        return self._wt

    def GetGitWorktree(self):  # noqa: N802
        return self.gw


@pytest.fixture
def fake(monkeypatch, tmp_path):
    instances: dict = {}
    told: list = []
    events: list = []
    srv = SimpleNamespace(
        ENGINE=SimpleNamespace(instances=instances),
        _prompt_queue=prompt_queue,
        _red_zones=rz,
        _team_runs=team_runs,
        _created_epoch=lambda inst: getattr(inst, "created", None),
        _deliver_to_agent=lambda inst, title, msg, **kw: (
            told.append((title, msg)),
            ("sent", None),
        )[1],
        _events=SimpleNamespace(
            BUS=SimpleNamespace(emit=lambda *a, **k: events.append((a, k)))
        ),
        _row_run=lambda t: runs.get(t),
        _agent_activity_cached=lambda inst, t: "idle",
        # These stand-ins run their agents already (no deferred launch): a
        # release has nothing to start. test_held_workers_lazy_start covers
        # the agent a held worker starts on its turn.
        _live_session_name=lambda name: name,
    )
    srv.ENGINE.save = lambda: None
    runs: dict = {}
    monkeypatch.setattr(drv, "_server", lambda: srv)
    reports: dict = {}
    monkeypatch.setattr(thread, "last_report", lambda inst, t: reports.get(t))
    monkeypatch.setattr(
        mailbox, "last_result", lambda parent, t, since=None: reports.get(t)
    )
    monkeypatch.setattr(thread, "report_json", lambda m: m)
    srv.runs = runs
    srv.told, srv.events, srv.reports, srv.tmp = told, events, reports, tmp_path
    # Live titles on disk (every server's): never the real state.json.
    srv.disk, srv.tombs, srv.dead = set(), {}, set()
    monkeypatch.setattr(drv, "_looks_dead", lambda t: t in srv.dead)
    monkeypatch.setattr(
        drv,
        "_live_elsewhere",
        lambda: DiskView(frozenset(srv.disk), dict(srv.tombs)),
    )
    return srv


def _spawn(srv, title, parent, wt, payload, **kw):
    inst = _Inst(title, wt, parent=parent, **kw)
    srv.ENGINE.instances[title] = inst
    return drv.on_create(parent, title, inst, payload, None, "TASK " + title)


def test_unordered_spawn_is_untouched(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    order, err = _spawn(fake, "w1", "orch", repo, {})
    assert (order, err) == (None, None)
    assert wo.load()["parents"] == {}


def test_after_holds_then_releases_with_the_task(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    o1, _ = _spawn(fake, "w1", "orch", repo, {"after": []})
    assert o1 is None  # an empty after is no order
    _spawn(fake, "w1b", "orch", repo, {"fence": {"only": ["a/**"]}})
    o2, err = _spawn(fake, "w2", "orch", repo, {"after": ["w1b"]})
    assert err is None and o2["after"] == ["w1b"]
    drv.tick()
    # w1b: fenced + released; w2: held.
    assert prompt_queue.get_state("w1b")["enabled"] is True
    first = prompt_queue.list_queue("w1b")[0]["text"]
    assert first.startswith("MindFlock fence") and first.endswith("TASK w1b")
    assert prompt_queue.get_state("w2")["enabled"] is False
    row = drv.row_order("w2", "orch")
    assert row["state"] == "held" and row["detail"] == "after w1b"
    fake.reports["w1b"] = {"status": "done", "ts": 9e9}
    drv.tick()
    st = prompt_queue.get_state("w2")
    assert st["enabled"] is True and "held" not in st
    assert (
        "held this task until w1b finished" in prompt_queue.list_queue("w2")[0]["text"]
    )
    view = drv.order_view("orch")
    assert [[w["title"] for w in s["workers"]] for s in view["steps"]] == [
        ["w1b"],
        ["w2"],
    ]


def test_a_run_member_is_never_ordered_and_unordered_spawns_never_write(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    drv.set_order("orch", {"mode": "serial"})
    _spawn(fake, "w1", "orch", repo, {})
    o, err = _spawn(fake, "piece", "orch", repo, {"run_member": True})
    assert (o, err) == (None, None)
    assert "piece" not in wo.load()["parents"]["orch"]["workers"]
    fake.ENGINE.instances["solo"] = _Inst("solo", repo)
    before = os.stat(wo.store_path()).st_mtime_ns
    assert _spawn(fake, "x", "solo", repo, {}) == (None, None)
    assert os.stat(wo.store_path()).st_mtime_ns == before


def test_a_fenced_session_without_a_parent_is_held_until_fenced(fake):
    repo = _repo(str(fake.tmp / "r"))
    o, err = _spawn(fake, "lone", "", repo, {"fence": {"keep_out": ["b/"]}})
    assert err is None and o["held"] and o["after"] == []
    assert prompt_queue.get_state("lone")["enabled"] is False
    drv.tick()
    assert prompt_queue.get_state("lone")["enabled"] is True
    assert list(rz.session_fences(repo)) == ["mindflock_lone"]
    del fake.ENGINE.instances["lone"]
    drv.tick()
    assert wo.load()["parents"] == {}
    assert rz.session_fences(repo) == {}


def test_another_servers_new_worker_is_not_forgotten(fake, monkeypatch):
    """Two servers share the order store; the one that did not create a
    worker has not adopted it yet. Its pass must not read that as "deleted":
    that forgot a fenced worker (task parked for ever) and finished a running
    one a second after spawn."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    now = time.time()
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=now)
    _spawn(fake, "w2", "orch", repo, {"after": ["w1"]}, created=now)
    # This server does not know them yet (created elsewhere, a moment ago).
    other = {t: fake.ENGINE.instances.pop(t) for t in ("w1", "w2")}
    drv.tick()
    workers = wo.load()["parents"]["orch"]["workers"]
    assert workers["w1"]["state"] == "held" and workers["w2"]["state"] == "held"
    # Past the grace it is still alive on disk: still kept.
    monkeypatch.setattr(drv, "ELSEWHERE_GRACE_S", -1.0)
    fake.disk.update(other)
    drv.tick()
    assert set(wo.load()["parents"]["orch"]["workers"]) == {"w1", "w2"}
    # Adopted: released as usual, the task arrives.
    fake.ENGINE.instances.update(other)
    drv.tick()
    assert prompt_queue.get_state("w1")["enabled"] is True
    assert prompt_queue.list_queue("w1")[0]["text"].endswith("TASK w1")
    # A running worker missing here (but on disk) is not "done".
    fake.ENGINE.instances.pop("w1")
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "running"
    assert prompt_queue.get_state("w2")["enabled"] is False
    # Really gone (not on disk either, past the grace): done, w2 goes.
    fake.disk.discard("w1")
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "done"
    assert prompt_queue.get_state("w2")["enabled"] is True


def test_a_slow_start_elsewhere_is_not_gone_but_a_tombstone_is(fake):
    """A session reaches state.json only once it has STARTED — minutes for a
    provisioned workspace. Past a short grace, a worker the other server was
    still provisioning read as gone; only a tombstone (delete/close) proves
    that, and it does at once."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    ten_min_ago = time.time() - 600
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=ten_min_ago)
    _spawn(fake, "w2", "orch", repo, {"after": ["w1"]}, created=ten_min_ago)
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "running"
    fake.ENGINE.instances.pop("w1")  # not here, not on disk, 10 min old
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "running"
    assert prompt_queue.get_state("w2")["enabled"] is False
    fake.tombs["w1"] = time.time()  # deleted
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "done"
    assert prompt_queue.get_state("w2")["enabled"] is True


def test_a_namesakes_old_tombstone_says_nothing_about_a_new_worker(fake):
    """review-1 / review-2 are deleted and spawned again every pass: a
    tombstone from before this worker was created is its namesake's."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    now = time.time()
    fake.tombs["w1"] = now - 300  # the last w1, deleted 5 min ago
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=now)
    fake.ENGINE.instances.pop("w1")  # the other server's, not saved yet
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "held"
    assert "w1" in drv.alive_anywhere(())
    fake.tombs["w1"] = now + 1  # this one deleted
    drv.tick()
    assert "w1" not in wo.load()["parents"]["orch"]["workers"]
    assert "w1" not in drv.alive_anywhere(())


def test_a_failed_start_settles_its_own_order_record_at_once(fake, monkeypatch):
    """A failed start never reaches the disk, so no tombstone says it is gone:
    _drop_failed_start settles THAT instance's record (by creation time)
    instead of an hour's grace holding its slot — and never a newer
    namesake's (titles like review-2 are re-spawned every pass)."""
    from backend.web.core import session_removal

    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.lock = __import__("threading").RLock()
    monkeypatch.setattr(session_removal, "_server", lambda: fake)
    monkeypatch.setattr(session_removal, "_on_session_removed", lambda t: None)
    drv.set_order("orch", {"mode": "serial"})
    now = time.time()
    _spawn(fake, "w1", "orch", repo, {}, created=now)
    _spawn(fake, "w2", "orch", repo, {}, created=now)
    _spawn(fake, "w3", "orch", repo, {}, created=now)
    drv.tick()
    workers = wo.load()["parents"]["orch"]["workers"]
    assert (workers["w1"]["state"], workers["w2"]["state"]) == ("running", "held")
    # An OLDER w3 instance's failed start: the record is a newer namesake's.
    old_w3 = _Inst("w3", repo, parent="orch", created=now - 600)
    drv.on_failed_start("w3", drv._created(old_w3))
    assert "w3" in wo.load()["parents"]["orch"]["workers"]
    # w1's own start failed (running → done), w3's (held → forgotten).
    assert session_removal._drop_failed_start("w1", fake.ENGINE.instances["w1"])
    assert session_removal._drop_failed_start("w3", fake.ENGINE.instances["w3"])
    workers = wo.load()["parents"]["orch"]["workers"]
    assert workers["w1"]["state"] == "done" and workers["w1"]["how"] == "gone"
    assert "w3" not in workers
    drv.tick()
    assert prompt_queue.get_state("w2")["enabled"] is True  # its slot freed


def test_a_writer_waiting_on_the_other_server_never_blocks_reads(fake):
    """While another server holds the store's flock, this server's writer
    waits — but its row builds (load) must not wait with it."""
    import sys
    import threading

    lock = wo.store_path() + ".lock"
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl, os, sys, time\n"
            "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR)\n"
            "fcntl.flock(fd, fcntl.LOCK_EX)\n"
            "print('held', flush=True)\n"
            "time.sleep(30)\n",
            lock,
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        entered = threading.Event()

        def writer():
            with wo.edit():
                entered.set()

        t = threading.Thread(target=writer, daemon=True)
        t.start()
        time.sleep(0.3)
        assert not entered.is_set()  # waiting on the other server
        done = threading.Event()
        threading.Thread(target=lambda: (wo.load(), done.set()), daemon=True).start()
        assert done.wait(5), "load() blocked behind a writer waiting on the flock"
    finally:
        holder.kill()
        holder.wait()
    t.join(10)
    assert entered.is_set()


def test_two_servers_planning_one_release_release_it_once(fake, monkeypatch):
    """Both servers plan from their own snapshot; the claim under the store
    lock lets only one release a worker (one preface, one fast-forward)."""
    import copy as _copy

    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}})
    drv.tick()  # lands the fence (released on this pass or the next)
    stale = _copy.deepcopy(wo.load())  # the other server's snapshot: held
    stale["parents"]["orch"]["workers"]["w1"]["state"] = "held"
    stale["parents"]["orch"]["workers"]["w1"]["fence"]["applied"] = True
    drv.tick()
    text = prompt_queue.list_queue("w1")[0]["text"]
    assert text.count("MindFlock fence") == 1
    prompt_queue.set_flags("w1", held=True)  # as if parked again
    real_load = wo.load
    calls = {"n": 0}

    def load_once_stale():
        calls["n"] += 1
        return _copy.deepcopy(stale) if calls["n"] == 1 else real_load()

    monkeypatch.setattr(drv._order, "load", load_once_stale)
    drv.tick()  # the other server: plans a release, loses the claim
    assert prompt_queue.list_queue("w1")[0]["text"].count("MindFlock fence") == 1
    # ...and a release claimed moments ago is not "healed" behind its back.
    assert prompt_queue.get_state("w1")["held"]
    monkeypatch.setattr(drv._order, "load", real_load)
    with wo.edit() as data:
        data["parents"]["orch"]["workers"]["w1"]["released_at"] = time.time() - 600
    drv.tick()
    assert not prompt_queue.get_state("w1").get("held")


def test_a_newer_record_than_the_local_copy_is_not_its_namesake(fake):
    """review-2 deleted and spawned again on the other server: until this
    engine's next sync it still holds the OLD instance. The new record must
    not be forgotten as "its namesake", nor its fence landed on the old
    copy's worktree."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    now = time.time()
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=now)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", created=now - 600)
    drv.tick()
    w = wo.load()["parents"]["orch"]["workers"]["w1"]
    assert w["state"] == "held" and not w["fence"].get("applied")
    assert rz.session_fences(repo) == {}
    # The opposite (the record is the OLD one): its namesake, as before.
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", created=now + 600)
    drv.tick()
    assert "w1" not in wo.load()["parents"]["orch"]["workers"]


def test_a_claim_skips_a_namesake_registered_since_the_plan(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    now = time.time()
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=now)
    assert drv._claim_releases("orch", {"w1": now - 600}, now) == set()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "held"
    assert drv._claim_releases("orch", {"w1": now}, now) == {"w1"}


def test_the_dead_check_runs_outside_the_store_lock(fake, monkeypatch):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}})
    drv.tick()
    fake.ENGINE.instances.clear()
    fake.disk.update({"w1"})
    depths = []

    def looks_dead(t):
        depths.append(wo._FLOCK["depth"])
        return True

    monkeypatch.setattr(drv, "_looks_dead", looks_dead)
    drv.tick()
    assert depths and all(d == 0 for d in depths)
    assert wo.load()["parents"] == {}


def test_a_dead_entry_still_on_disk_frees_its_slot(fake):
    """state.json keeps listing a session whose workspace and tmux are gone
    until some server saves again; no server adopts it, so it must not hold
    its order slot as "the other server's"."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    drv.set_order("orch", {"mode": "serial"})
    _spawn(fake, "w1", "orch", repo, {}, created=time.time())
    _spawn(fake, "w2", "orch", repo, {}, created=time.time())
    drv.tick()
    fake.ENGINE.instances.pop("w1")
    fake.disk.add("w1")
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "running"
    fake.dead.add("w1")
    drv.tick()
    assert wo.load()["parents"]["orch"]["workers"]["w1"]["state"] == "done"
    assert prompt_queue.get_state("w2")["enabled"] is True


def test_looks_dead_on_disk_reads_the_entry(monkeypatch):
    from backend.web.core import engine as eng

    items = [{"title": "a", "created_at": "2026-11-07T18:00:00-05:00"}]
    st = SimpleNamespace(GetInstances=lambda: json.dumps(items), tombstones={})
    monkeypatch.setattr(eng.config, "LoadState", lambda: st)
    seen = []
    monkeypatch.setattr(
        eng, "_data_looks_dead", lambda data, now: seen.append(data.title) or True
    )
    assert eng.looks_dead_on_disk("a") is True and seen == ["a"]
    assert eng.looks_dead_on_disk("zz") is False
    monkeypatch.setattr(eng.config, "LoadState", lambda: 1 / 0)
    assert eng.looks_dead_on_disk("a") is False


def test_a_wedged_holder_never_freezes_a_writer(fake, monkeypatch):
    """A spawn edits the store on the event loop: if the other server holds
    the store's lock for ever, this one goes on unlocked after a bound."""
    import sys

    monkeypatch.setattr(wo, "FLOCK_WAIT_S", 0.3)
    lock = wo.store_path() + ".lock"
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl, os, sys, time\n"
            "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR)\n"
            "fcntl.flock(fd, fcntl.LOCK_EX)\n"
            "print('held', flush=True)\n"
            "time.sleep(30)\n",
            lock,
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        t0 = time.monotonic()
        with wo.edit() as data:
            data.setdefault("parents", {})
        assert time.monotonic() - t0 < 3
    finally:
        holder.kill()
        holder.wait()


def test_set_order_starts_no_orphan_when_the_rest_is_refused(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", created=9e18)
    prompt_queue.set_flags("w1", enabled=False, held=True)
    prompt_queue.enqueue("w1", "TASK w1")
    code, body = drv.set_order("orch", {"start_now": ["w1"], "steps": [["a"], ["a"]]})
    assert code == 400 and "started" not in body
    assert prompt_queue.get_state("w1")["held"]


def test_a_fence_of_a_worker_still_being_created_elsewhere_stays(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}}, created=time.time())
    drv.tick()
    assert list(rz.session_fences(repo)) == ["mindflock_w1"]
    fake.ENGINE.instances.pop("w1")  # the other server's, not saved yet
    drv.tick()
    assert list(rz.session_fences(repo)) == ["mindflock_w1"]
    assert drv.alive_anywhere(["orch"]) == {"orch", "w1"}
    fake.tombs["w1"] = time.time()
    assert drv.alive_anywhere(["orch"]) == {"orch"}


def test_the_store_lock_is_shared_with_other_processes(fake):
    """Two servers rewrite the order store every few seconds: its edits hold
    an flock another process can't take meanwhile (reentrant here)."""
    import sys

    probe = (
        "import fcntl, os, sys\n"
        "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR)\n"
        "try:\n"
        "    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "    print('free')\n"
        "except OSError:\n"
        "    print('held')\n"
    )
    lock = wo.store_path() + ".lock"

    def other():
        return subprocess.run(
            [sys.executable, "-c", probe, lock], capture_output=True, text=True
        ).stdout.strip()

    with wo.edit():
        with wo.edit():  # reentrant
            assert other() == "held"
        assert other() == "held"
    assert other() == "free"


def test_an_orchestrator_another_server_owns_keeps_its_order(fake, monkeypatch):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {"after": [], "fence": {"only": ["a/**"]}})
    monkeypatch.setattr(drv, "ELSEWHERE_GRACE_S", -1.0)
    fake.disk.update({"orch", "w1"})
    fake.ENGINE.instances.clear()
    drv.tick()
    assert "w1" in wo.load()["parents"]["orch"]["workers"]
    fake.disk.clear()
    drv.tick()
    assert wo.load()["parents"] == {}


def test_an_orphaned_held_task_is_handed_over(fake):
    """A task parked for an order record that no longer exists (lost before
    this fix, or a hand-edited store) is released, after a short grace."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", created=9e18)
    prompt_queue.set_flags("w1", enabled=False, held=True)
    prompt_queue.enqueue("w1", "TASK w1")
    drv.tick()
    assert prompt_queue.get_state("w1")["held"]  # just created: on_create's gap
    fake.ENGINE.instances["w1"].created = 100.0
    drv.tick()
    st = prompt_queue.get_state("w1")
    assert st["enabled"] is True and not st.get("held")
    assert prompt_queue.list_queue("w1")[0]["text"] == "TASK w1"


def test_start_now_releases_a_worker_with_no_order_record(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", created=9e18)
    fake.ENGINE.instances["x"] = _Inst("x", repo, parent="someone", created=9e18)
    for t in ("w1", "x"):
        prompt_queue.set_flags(t, enabled=False, held=True)
        prompt_queue.enqueue(t, "TASK " + t)
    code, body = drv.set_order("orch", {"start_now": ["w1"]})
    assert code == 200 and body["started"] == ["w1"]
    assert prompt_queue.get_state("w1")["enabled"] is True
    # Not its worker: still refused, its task untouched.
    code, body = drv.set_order("orch", {"start_now": ["x"]})
    assert code == 400 and "not one of your workers" in body["error"]
    assert prompt_queue.get_state("x")["held"]


def test_disk_view_splits_live_and_tombstoned(monkeypatch):
    from backend.web.core import engine as eng

    items = [
        {"title": "a", "created_at": "2026-11-07T18:00:00-05:00"},
        {"title": "b", "created_at": "2026-11-07T18:00:00-05:00"},
        {"title": "c", "created_at": "2026-11-07T18:00:00-05:00"},
    ]
    st = SimpleNamespace(
        GetInstances=lambda: json.dumps(items),
        # b deleted after it was made; c's tombstone predates it (re-created).
        tombstones={"b": 1794092500.0, "c": 1794000000.0},
    )
    monkeypatch.setattr(eng.config, "LoadState", lambda: st)
    monkeypatch.setattr(eng.time, "time", lambda: 1794092600.0)
    assert eng.disk_view() == eng.DiskView(frozenset({"a", "c"}), {"b": 1794092500.0})
    monkeypatch.setattr(eng.config, "LoadState", lambda: 1 / 0)
    assert eng.disk_view() == eng.DiskView(frozenset(), {})


def test_a_spawn_held_by_a_full_cap_says_so(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    drv.set_order("orch", {"max_parallel": 1})
    o1, _ = _spawn(fake, "w1", "orch", repo, {})
    assert "waits_for_slot" not in o1  # a slot is free
    drv.tick()
    o2, _ = _spawn(fake, "w2", "orch", repo, {})
    assert o2["waits_for_slot"] == {"cap": 1, "mode": "parallel", "running": 1}


def test_unknown_after_and_cycles_are_refused(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _o, err = _spawn(fake, "w1", "orch", repo, {"after": ["ghost"]})
    assert "ghost" in err
    _o, err = drv.on_create("", "x", _Inst("x", repo), {"after": ["orch"]})
    assert "parent" in err


def test_overlapping_fences_serialize_unless_parallel(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {"fence": {"only": ["a/**"]}})
    o2, _ = _spawn(fake, "w2", "orch", repo, {"fence": {"only": ["a/x.py"]}})
    assert o2["after"] == ["w1"] and o2["why"]["w1"].startswith("overlap: a/x.py")
    o3, _ = _spawn(fake, "w3", "orch", repo, {"fence": {"only": ["b/**"]}})
    assert o3["after"] == []
    o4, _ = _spawn(
        fake, "w4", "orch", repo, {"fence": {"only": ["a/**"]}, "overlap": "parallel"}
    )
    assert o4["after"] == []


def test_set_order_serial_and_steps_via_driver(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    code, body = drv.set_order("orch", {"mode": "serial"})
    assert code == 200 and body["order"] is None  # nothing spawned yet
    _spawn(fake, "w1", "orch", repo, {})
    o2, _ = _spawn(fake, "w2", "orch", repo, {})
    assert o2["after"] == ["w1"] and o2["why"] == {"w1": "one at a time"}
    code, body = drv.set_order("orch", {"steps": "nope"})
    assert code == 400
    code, body = drv.set_order("ghost", {})
    assert code == 404


def test_fence_route_logic_per_session_only(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    # An in-place worker in the orchestrator's own folder.
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", in_place=True)
    code, body = drv.set_fence(
        "w1", {"only": ["a/**"], "keep_out": ["b/"], "reason": "api only", "by": "orch"}
    )
    assert code == 200 and body["applied"] and body["shared_folder"] is True
    fences = rz.session_fences(repo)
    ((key, f),) = fences.items()
    assert key.endswith("w1") and f["by"] == "orch" and f["owner"] == "orch:orch"
    assert [z["pattern"] for z in f["red"]] == ["b/"]
    assert not f.get("companions") and f["no_commit"] is False
    # A running worker is told.
    assert fake.told and "ONLY: a/**" in fake.told[-1][1]
    # Shown as locked session zones on the Map.
    zones = rz.session_fence_zones(f)
    assert {(z["kind"], z["scope"], z["locked"], z["by"]) for z in zones} == {
        ("green", "session", True, "orch"),
        ("red", "session", True, "orch"),
    }
    # The guard carries it for that session only.
    with open(rz.guard_path(os.path.realpath(repo))) as fh:
        g = json.load(fh)
    entry = g["sessions"][key]
    assert entry["red_rules"][0]["pattern"] == "b/" and entry["red_files"] == ["b/y.py"]
    # Clear.
    code, body = drv.set_fence("w1", {"clear": True, "by": "orch"})
    assert code == 200 and rz.session_fences(repo) == {}
    assert drv.set_fence("w1", {"only": []})[0] == 400
    assert drv.set_fence("nobody", {"only": ["a"]})[0] == 404


def test_sweep_drops_fences_of_sessions_gone(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", in_place=True)
    drv.set_fence("w1", {"keep_out": ["b/"], "by": "orch"})
    rz.set_session_fence(repo, "mindflock_piece", ["a/**"], owner="run:r1")
    # Not in this server's engine, but alive on disk (another server's): kept.
    del fake.ENGINE.instances["w1"]
    fake.disk.add("w1")
    drv.tick()
    assert sorted(rz.session_fences(repo)) == ["mindflock_piece", "mindflock_w1"]
    fake.disk.clear()
    drv.tick()
    # Only the orchestrator's fence goes; a split's is the run's to drop.
    assert list(rz.session_fences(repo)) == ["mindflock_piece"]


def test_a_lift_is_logged_with_who_and_why_and_an_ending_as_ended(fake):
    """Zones stick: the Map tells a lift (by whom, why) from a fence that
    simply ended with its session."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    fake.ENGINE.instances["w1"] = _Inst("w1", repo, parent="orch", in_place=True)
    fake.ENGINE.instances["w2"] = _Inst("w2", repo, parent="orch", in_place=True)
    drv.set_fence("w1", {"only": ["a/**"], "by": "orch"})
    drv.set_fence("w2", {"only": ["b/**"], "by": "orch"})
    code, _ = drv.set_fence(
        "w1", {"clear": True, "by": "orch", "reason": "the task now spans b too"}
    )
    assert code == 200
    assert "lifted by orch: the task now spans b too" in fake.told[-1][1]
    del fake.ENGINE.instances["w2"]
    drv.tick()
    ev = {(r["session"][-2:], r["event"]): r for r in rz.fence_log(repo)}
    assert ev[("w1", "lifted")]["reason"] == "the task now spans b too"
    assert ev[("w1", "lifted")]["by"] == "orch"
    assert ("w2", "ended") in ev and ("w2", "lifted") not in ev


def test_the_task_header_is_the_contract():
    text = wo.fence_text({"only": ["src/**"], "keep_out": ["db/"]}, "orch")
    assert "your task's contract" in text
    assert "read outside only to understand callers; never edit outside" in text
    assert 'report_result with status "blocked"' in text
    assert "ask for a wider one" in text


def test_release_catches_up_to_the_orchestrator_and_names_unmerged_work(fake):
    repo = _repo(str(fake.tmp / "r"))
    orch = fake.ENGINE.instances["orch"] = _Inst("orch", repo, branch="main")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()
    _git(repo, "branch", "w1-branch")
    _git(repo, "branch", "w3-branch")
    w1wt, w2wt, w3wt, w4wt = (str(fake.tmp / n) for n in ("w1", "w2", "w3", "w4"))
    _git(repo, "worktree", "add", "-q", w1wt, "w1-branch")
    _git(repo, "worktree", "add", "-q", "-b", "w2-branch", w2wt, head)
    _git(repo, "worktree", "add", "-q", w3wt, "w3-branch")
    _git(repo, "worktree", "add", "-q", "-b", "w4-branch", w4wt, head)
    with open(os.path.join(w1wt, "a", "x.py"), "w") as fh:
        fh.write("2\n")
    _git(w1wt, "commit", "-qam", "w1 work")
    _spawn(fake, "w1", "orch", w1wt, {}, branch="w1-branch")
    _spawn(fake, "w2", "orch", w2wt, {"after": ["w1"]}, branch="w2-branch")
    fake.ENGINE.instances["w2"].gw.baseCommitSHA = head
    drv.tick()
    # w1 done, NOT merged by the orchestrator: w2 is not moved; told instead.
    fake.reports["w1"] = {"status": "done", "ts": 9e9}
    drv.tick()
    task = prompt_queue.list_queue("w2")[0]["text"]
    assert "Not in your tree yet: w1 (branch w1-branch)" in task
    assert fake.ENGINE.instances["w2"].gw.baseCommitSHA == head
    # The orchestrator merges w3's work, then w4 (after w3) starts from it.
    with open(os.path.join(w3wt, "b", "y.py"), "w") as fh:
        fh.write("3\n")
    _git(w3wt, "commit", "-qam", "w3 work")
    _spawn(fake, "w3", "orch", w3wt, {}, branch="w3-branch")
    _spawn(fake, "w4", "orch", w4wt, {"after": ["w3"]}, branch="w4-branch")
    fake.ENGINE.instances["w4"].gw.baseCommitSHA = head
    drv.tick()
    _git(repo, "merge", "-q", "--ff-only", "w3-branch")
    fake.reports["w3"] = {"status": "done", "ts": 9e9}
    drv.tick()
    with open(os.path.join(w4wt, "b", "y.py")) as fh:
        assert fh.read() == "3\n"
    merged = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()
    assert fake.ENGINE.instances["w4"].gw.baseCommitSHA == merged
    assert (
        "fast-forwarded to orch's current HEAD"
        in prompt_queue.list_queue("w4")[0]["text"]
    )
    assert orch is fake.ENGINE.instances["orch"]


def test_a_held_worker_is_parked_before_it_is_registered(fake):
    """The review's race: a pass between registration and parking used to
    "release" an empty queue and leave the task stuck behind a held flag."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    seen = {}
    real_edit = wo.edit

    def spying_edit():
        seen["queue"] = prompt_queue.get_state("w2")
        return real_edit()

    _spawn(fake, "w1", "orch", repo, {})
    import backend.web.core.worker_order as wo_mod

    wo_mod.edit, saved = spying_edit, wo_mod.edit
    try:
        _spawn(fake, "w2", "orch", repo, {"after": ["w1"]})
    finally:
        wo_mod.edit = saved
    assert seen["queue"]["held"] is True and seen["queue"]["items"]
    # A queue switched on WITHOUT the held flag (a namesake's leftover) is not
    # read as "start now"; only the user's toggle on a parked queue is.
    drv.tick()
    assert drv.row_order("w2", "orch")["state"] == "held"
    prompt_queue.set_flags("w2", enabled=True)
    drv.tick()
    assert drv.row_order("w2", "orch")["state"] == "running"
    st = prompt_queue.get_state("w2")
    assert st["enabled"] and "held" not in st


def test_no_task_means_nothing_to_hold(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {})
    inst = _Inst("w2", repo, parent="orch")
    fake.ENGINE.instances["w2"] = inst
    order, err = drv.on_create("orch", "w2", inst, {"after": ["w1"]}, None, "")
    assert err is None and order["held"] is False
    assert drv.row_order("w2", "orch")["state"] == "running"


def test_review_refusals(fake):
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _o, err = _spawn(fake, "w1", "orch", repo, {"after": ["orch"]})
    assert "own orchestrator" in err
    fake.ENGINE.instances["piece"] = _Inst("piece", repo, parent="orch")
    fake.runs["piece"] = {"id": "r1"}
    code, body = drv.set_fence("piece", {"only": ["a/**"], "by": "orch"})
    assert code == 409 and "team run" in body["error"]


def test_a_held_workers_task_carries_its_context(fake):
    """Third read of #584: the parked first task is marked ``carries``, so a
    turn pause sends it before a person's text queued for that worker."""
    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    _spawn(fake, "w1", "orch", repo, {})
    _spawn(fake, "w2", "orch", repo, {"after": ["w1"]})
    [task] = prompt_queue.get_state("w2")["items"]
    assert task["carries"] is True


def test_enqueue_many_respects_held():
    prompt_queue.enqueue("w", "task")
    prompt_queue.set_flags("w", enabled=False, held=True)
    prompt_queue.enqueue_many("w", ["a", "b"])
    assert prompt_queue.get_state("w")["enabled"] is False


# --------------------------------------------------------------------------- #
# The guard hook: a session's keep-out, for that session only
# --------------------------------------------------------------------------- #
def _hook(payload, env, session):
    cmd = am.hook_command("working", tool_hook="pre")
    cp = subprocess.run(
        ["sh", "-c", cmd],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=dict(env, MINDFLOCK_SESSION_NAME=session),
    )
    out = cp.stdout.decode().strip()
    return json.loads(out) if out else None


def _write(repo, rel):
    return {
        "session_id": "sid",
        "cwd": repo,
        "tool_name": "Write",
        "tool_input": {"file_path": os.path.join(repo, rel)},
        "tool_use_id": "tu",
    }


def _denied(out):
    return (
        bool(out)
        and (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    )


def test_hook_enforces_a_session_keep_out_for_that_session_only(tmp_path):
    repo = _repo(str(tmp_path / "shared"))
    rz.set_session_fence(
        repo, "mindflock_w1", [], red=["b/"], name="kept out by orch", owner="orch:orch"
    )
    rz.sync_guard(os.path.realpath(repo), lroot=repo)
    env = {
        **os.environ,
        "MINDFLOCK_ACTIVITY_MARKER_DIR": str(tmp_path / "markers"),
        "MINDFLOCK_THREAD_MARKER_DIR": str(tmp_path / "threads"),
    }
    env.pop("TMUX_PANE", None)
    out = _hook(_write(repo, "b/y.py"), env, "mindflock_w1")
    assert _denied(out)
    # The fence's own wording: whose fence, and report blocked — not the
    # user's red zone.
    assert out["hookSpecificOutput"]["permissionDecisionReason"].startswith(
        "MindFlock fence: b/y.py is in your fence's keep-out (`b/`), set by orch."
    )
    assert not _denied(_hook(_write(repo, "a/x.py"), env, "mindflock_w1"))
    # The orchestrator sharing the folder is not fenced.
    assert not _denied(_hook(_write(repo, "b/y.py"), env, "mindflock_orch"))


def test_hook_only_here_with_companions_in_its_own_worktree(tmp_path):
    repo = _repo(str(tmp_path / "own"))
    rz.set_session_fence(
        repo,
        "mindflock_w1",
        ["a/**"],
        owner="orch:orch",
        no_commit=False,
        companions=True,
    )
    rz.sync_guard(os.path.realpath(repo), lroot=repo)
    env = {
        **os.environ,
        "MINDFLOCK_ACTIVITY_MARKER_DIR": str(tmp_path / "markers"),
        "MINDFLOCK_THREAD_MARKER_DIR": str(tmp_path / "threads"),
    }
    env.pop("TMUX_PANE", None)
    assert _denied(_hook(_write(repo, "b/y.py"), env, "mindflock_w1"))
    assert not _denied(_hook(_write(repo, "a/x.py"), env, "mindflock_w1"))
    # A lockfile is a companion: writable beside its paths.
    assert not _denied(_hook(_write(repo, "uv.lock"), env, "mindflock_w1"))


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
client = TestClient(server.app)


def test_routes_404_and_validation(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    assert (
        client.post("/api/instances/nope/fence", json={"only": ["a"]}).status_code
        == 404
    )
    assert client.get("/api/instances/nope/order").status_code == 404
    assert client.post("/api/instances/nope/order", json={}).status_code == 404


def test_order_route_reads_and_sets(monkeypatch, tmp_path):
    inst = _Inst("orch", str(tmp_path))
    monkeypatch.setattr(server.ENGINE, "instances", {"orch": inst})
    monkeypatch.setattr(server, "_created_epoch", lambda i: 100.0)
    assert client.get("/api/instances/orch/order").json() == {"order": None}
    r = client.post(
        "/api/instances/orch/order",
        json={"steps": [["w1", "w2"], ["w3"]], "max_parallel": 2},
    )
    assert r.status_code == 200
    steps = r.json()["order"]["steps"]
    assert [[w["title"] for w in s["workers"]] for s in steps] == [["w1", "w2"], ["w3"]]
    assert r.json()["order"]["cap"] == 2
    bad = client.post("/api/instances/orch/order", json={"steps": [["a"], ["a"]]})
    assert bad.status_code == 400 and bad.json()["problems"]


def test_a_held_worker_stops_waiting_on_a_queued_create_that_failed(fake, monkeypatch):
    """Stability sweep: w2 was spawned ``after`` w0 while w0's create still
    waited in the launch gate (a step not spawned yet). w0's create then
    FAILED before on_create ever registered it — the launch gate records it
    as a failed start row (core.pending, session_create.note_start_failed;
    an abandoned queued start of a stopped server ends the same way). w2
    waited for ever, shown "after w0 (not started yet)". Now the rule
    on_failed_start applies to a registered held worker applies: w0 is
    forgotten, w2 runs after what w0 ran after (nothing here), and its task
    says why."""
    from backend.web.core import pending

    repo = _repo(str(fake.tmp / "r"))
    fake.ENGINE.instances["orch"] = _Inst("orch", repo)
    monkeypatch.setattr(pending, "_PENDING", {})
    pending.add("w0", "spawn", parent="orch")  # queued in the launch gate
    o2, err = _spawn(fake, "w2", "orch", repo, {"after": ["w0"]})
    assert err is None and o2["held"] and o2["after"] == ["w0"]
    drv.tick()
    rec = wo.load()["parents"]["orch"]
    assert rec["workers"]["w2"]["state"] == "held"  # w0 is still on its way
    pending.fail("w0", "not enough memory to start it", parent="orch")
    drv.tick()
    rec = wo.load()["parents"]["orch"]
    w2 = rec["workers"]["w2"]
    assert w2["state"] == "running" and w2["after"] == []
    assert prompt_queue.get_state("w2")["enabled"] is True
    task = prompt_queue.list_queue("w2")[0]["text"]
    assert "w0" in task and "not enough memory to start it" in task
    assert "w0" in (w2.get("note") or "")


def test_forgetting_a_planned_step_keeps_its_successors_behind_its_own(fake):
    """forget_worker on a declared step that was never spawned (``planned``):
    a worker that ran after it now runs after what IT was declared to run
    after — not straight away, overtaking that step's own predecessor."""
    rec = {
        "workers": {
            "x": {"seq": 1, "state": "running", "after": [], "why": {}},
            "b": {"seq": 2, "state": "held", "after": ["a"], "why": {"a": "asked"}},
        },
        "planned": {"a": ["x"]},
    }
    wo.forget_worker(rec, "a")
    assert rec["workers"]["b"]["after"] == ["x"]
    assert "a" not in rec["planned"]
