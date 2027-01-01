"""Judge 17's rulings Z1(b) and Z2, by their premises.

Z1(b): a submodule whose working tree has uncommitted or untracked files is
kept like a nested clone (its files as real blobs) before a Rewind, a PR
refresh or a clone's resume overwrites the checkout, so the keep never
depends on MindFlock's pinned ``submodule.recurse=false`` (Z1(a), which
``test_git_pins`` covers). Each test here turns the pins OFF and gives the
person ``submodule.recurse=true``: the worst case.

Z2: Delete and Move to Trash look once for any process of this user working
inside the folder; one that isn't the session's is named, never signalled.

Each test has its own MindFlock home and Trash (``env``).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from backend import gitutil
from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401
from tests.unit.test_leftovers_r17 import _clone_snapshot, _lib, _pr, _worktree

SUBMOD = ("-c", "protocol.file.allow=always")


@pytest.fixture
def no_pins(monkeypatch):
    """MindFlock's pinned git settings off: the keep alone must hold."""
    monkeypatch.setattr(gitutil, "SAFE_CONFIG", ())


def _add_sub(cwd, lib):
    git(cwd, *SUBMOD, "submodule", "add", "-q", lib, "sub")
    git(cwd, "commit", "-qm", "the library as a submodule")


def _rewind(env, monkeypatch, recurse=True, edit=True, untracked=False):
    from backend.web.core import flight_driver, flights
    from backend.web.core.flight_kinds import checkpoint

    lib = _lib(env)
    w = _worktree(env, "wr")
    _add_sub(w, lib)
    sha = git(w, "rev-parse", "HEAD")
    if edit:
        write(os.path.join(w, "sub", "x.c"), "the agent's fix\n")
    if untracked:
        write(os.path.join(w, "sub", "new.h"), "a header it added\n")
    if recurse:
        git(env["repo"], "config", "submodule.recurse", "true")
    monkeypatch.setattr(flights, "_airborne", lambda f: None)
    monkeypatch.setattr(flights, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(
        flight_driver,
        "_session_obs",
        lambda f, now, x: {"folder": w, "activity": "idle"},
    )
    step = {"id": "s1"}
    flight = {
        "id": "f1",
        "session": "wr",
        "steps": [step],
        "step_states": {"s1": {"detail": {"sha": sha, "repo": env["repo"]}}},
    }
    return w, checkpoint.rewind(flight, step, {})


def test_z1b_rewind_keeps_a_dirty_submodules_files_without_the_pin(
    env, monkeypatch, no_pins
):
    w, out = _rewind(env, monkeypatch, untracked=True)
    kept = out["kept"]
    tree = git(env["repo"], "ls-tree", "-r", kept, "sub")
    assert "160000" not in tree
    blob = git(env["repo"], "rev-parse", kept + ":sub/x.c")
    assert git(env["repo"], "cat-file", "-p", blob) == "the agent's fix"
    assert git(env["repo"], "show", kept + ":sub/new.h") == "a header it added"
    assert out["clones"] == [
        "kept 2 files of sub, another git clone inside this folder"
    ]


def test_z1b_with_the_pin_the_file_stays_and_is_kept_too(env, monkeypatch):
    w, out = _rewind(env, monkeypatch)
    assert open(os.path.join(w, "sub", "x.c")).read() == "the agent's fix\n"
    assert git(env["repo"], "show", out["kept"] + ":sub/x.c") == "the agent's fix"


def test_z1b_only_untracked_files_in_the_submodule_are_kept(env, monkeypatch, no_pins):
    w, out = _rewind(env, monkeypatch, edit=False, untracked=True)
    assert git(env["repo"], "show", out["kept"] + ":sub/new.h") == "a header it added"


def test_z1b_a_clean_submodule_stays_a_gitlink(env, monkeypatch, no_pins):
    """Nothing of its own to lose: no clone words, the gitlink as it was."""
    w, out = _rewind(env, monkeypatch, edit=False)
    assert not out.get("clones")
    assert not holding._touched_clones(w, [git(w, "rev-parse", "HEAD")])[0]


def test_z1b_a_submodule_git_cant_read_counts_as_dirty(env, monkeypatch):
    lib = _lib(env)
    w = _worktree(env, "wq")
    _add_sub(w, lib)
    from backend.web.core import worktree_gc as gc

    real = gc._git

    def broken(cwd, *args, **kw):
        if args[:1] == ("status",):
            return subprocess.CompletedProcess(args, 128, "", "no")
        return real(cwd, *args, **kw)

    monkeypatch.setattr(gc, "_git", broken)
    assert holding._touched_clones(w, ["HEAD"])[0] == ["sub"]


def _pr_sub_setup(env):
    """A PR whose head has ``sub`` as a submodule; the checkout from the last
    run has it checked out with an uncommitted fix, and the person's
    ``submodule.recurse=true``."""
    from backend.ticket_ingestion.config import PipelineConfig
    from backend.ticket_ingestion.pr_provisioner import PRProvisioner

    lib = _lib(env)
    _add_sub(env["repo"], lib)
    old = git(env["repo"], "rev-parse", "HEAD")
    head = commit(env["repo"], "feature.txt", "the PR's change\n")
    origin = os.path.join(str(env["tmp"]), "origin.git")
    subprocess.run(["git", "clone", "-q", "--bare", env["repo"], origin], check=True)
    git(origin, "update-ref", "refs/pull/9/head", head)
    d = os.path.join(str(env["tmp"]), "pr-9")
    subprocess.run(["git", "clone", "-q", origin, d], check=True)
    git(d, "checkout", "-q", "-b", "feat", old)
    git(d, *SUBMOD, "submodule", "update", "--init", "-q")
    write(os.path.join(d, "sub", "x.c"), "the agent's fix\n")
    git(d, "config", "submodule.recurse", "true")
    prov = PRProvisioner(
        PipelineConfig(repo_url=origin, workspace_dir=Path(env["tmp"]))
    )
    return prov, _pr(origin, head), d


def test_z1b_a_pr_refresh_keeps_a_dirty_submodule_first(env, no_pins):
    from backend.ticket_ingestion.pr_provisioner import PRProvisioningError

    prov, pr, d = _pr_sub_setup(env)
    fix = git(d, "hash-object", "sub/x.c")
    try:
        asyncio.run(prov._checkout_pr_head(pr, Path(d)))
    except PRProvisioningError:
        pass  # git's own recursive checkout may refuse: kept either way
    kept = [p for p in holding.kept_pins(flat=True) if p["from"] == "pr-refresh"]
    assert len(kept) == 1
    assert git(d, "rev-parse", kept[0]["sha"] + ":sub/x.c") == fix
    assert "kept 1 file of sub" in kept[0]["why"]


def _resume_sub_setup(env, monkeypatch):
    from backend.session import provisioned as pv

    lib = _lib(env)
    _add_sub(env["repo"], lib)
    clone = os.path.join(str(env["tmp"]), "resume")
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    git(clone, *SUBMOD, "submodule", "update", "--init", "-q")
    git(clone, "branch", "other")
    git(clone, "checkout", "-q", "-b", "u/s1")
    commit(clone, "work.txt", "the session's work\n")
    git(clone, "checkout", "-q", "other")
    write(os.path.join(clone, "sub", "x.c"), "the agent's fix\n")
    git(clone, "config", "submodule.recurse", "true")
    w = pv.ProvisionedCloneWorktree.__new__(pv.ProvisionedCloneWorktree)
    w.worktreePath, w.branchName, w.sessionName = clone, "u/s1", "s1"
    w._provision_settings = None
    w.baseCommitSHA = "x"
    monkeypatch.setattr(w, "_no_tree_hooks", lambda d: (), raising=False)
    return w, clone


def test_z1b_a_clone_resume_keeps_a_dirty_submodule_first(env, monkeypatch, no_pins):
    w, clone = _resume_sub_setup(env, monkeypatch)
    fix = git(clone, "hash-object", "sub/x.c")
    try:
        w.Setup()
    except Exception:  # noqa: BLE001 — git may refuse the checkout itself
        pass
    kept = [p for p in holding.kept_pins(flat=True) if p["from"] == "resume"]
    assert len(kept) == 1
    assert git(clone, "rev-parse", kept[0]["sha"] + ":sub/x.c") == fix


# --- Z2: programs MindFlock didn't start, in a folder that moves ---------------


@pytest.fixture
def procs():
    """Start ``sleep`` with its working folder somewhere; every one is ended
    at the test's end (they are the test's own)."""
    started = []

    def start(cwd):
        os.makedirs(cwd, exist_ok=True)
        p = subprocess.Popen(["sleep", "120"], cwd=cwd, start_new_session=True)
        started.append(p)
        return p

    yield start
    for p in started:
        if p.poll() is None:
            p.kill()
        p.wait()


def _settle(pids, timeout=3.0):
    """Wait until each pid's working folder is readable (a fresh process)."""
    from backend.web.core import session_reap

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if set(pids) <= set(session_reap.cwds(pids)):
            return
        time.sleep(0.05)


def test_z2_one_look_finds_whoever_works_inside_the_folder(tmp_path, procs):
    from backend.web.core import session_reap

    folder = str(tmp_path / "wt")
    inside = procs(os.path.join(folder, "src"))
    outside = procs(str(tmp_path / "elsewhere"))
    _settle([inside.pid, outside.pid])
    found, looked = session_reap.cwd_users([folder])
    assert looked
    pids = {r["pid"] for r in found.get(folder) or ()}
    assert inside.pid in pids and outside.pid not in pids
    assert os.getpid() not in pids
    assert {r["command"] for r in found[folder]} == {"sleep"}


def test_z2_sixty_sessions_one_look_under_a_second(tmp_path, procs):
    """The bulk Delete's case: 60 folders, a stranger in each, ONE look."""
    from backend.web.core import session_reap

    folders = [str(tmp_path / ("s%02d" % i)) for i in range(60)]
    ps = [procs(f) for f in folders]
    _settle([p.pid for p in ps], timeout=10)
    t0 = time.monotonic()
    found, looked = session_reap.cwd_users(folders)
    took = time.monotonic() - t0
    assert looked
    assert took < session_reap.CWD_LOOK_S, took
    assert all(found.get(f) for f in folders)


def _no_proc(monkeypatch):
    """The lsof path, even on Linux."""
    real = os.path.isdir
    monkeypatch.setattr(
        os.path, "isdir", lambda p: False if p == "/proc/self" else real(p)
    )


@pytest.mark.skipif(sys.platform == "win32", reason="posix")
def test_z2_no_lsof_promises_nothing(tmp_path, monkeypatch, procs):
    import shutil

    from backend.web.core import session_reap

    folder = str(tmp_path / "wt")
    procs(folder)
    _no_proc(monkeypatch)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert session_reap.cwd_users([folder]) == ({}, False)


@pytest.mark.skipif(sys.platform == "win32", reason="posix")
def test_z2_a_look_past_its_cap_promises_nothing(tmp_path, monkeypatch):
    from backend.web.core import session_reap

    _no_proc(monkeypatch)

    def slow(*a, **kw):
        raise subprocess.TimeoutExpired(a[0], kw.get("timeout"))

    monkeypatch.setattr(session_reap.subprocess, "run", slow)
    assert session_reap.cwd_users([str(tmp_path)]) == ({}, False)


def _inst(folder, in_place=False):
    return type(
        "I",
        (),
        {
            "GetWorktreePath": lambda self: folder,
            "InPlace": in_place,
            "TmuxName": "mindflock_wd",
        },
    )()


@pytest.fixture
def quiet_reap(monkeypatch):
    """No tmux: the session's panes run nothing."""
    from backend.web.core import session_reap

    monkeypatch.setattr(
        session_reap, "shell_programs", lambda name: {"running": [], "detached": []}
    )
    monkeypatch.setattr(session_reap, "panes", lambda name, jobs=False: {})


@pytest.fixture
def quiet_panes(monkeypatch, quiet_reap):
    from backend.web.core import session_end

    monkeypatch.setattr(
        session_end,
        "_server",
        lambda: type(
            "S", (), {"_shell_tmux_name": staticmethod(lambda t: t + "_sh")}
        )(),
    )


def test_z2_a_stranger_is_named_in_use_and_never_signalled(
    tmp_path, procs, quiet_panes
):
    from backend.web.core import session_end

    folder = str(tmp_path / "wt")
    p = procs(os.path.join(folder, "src"))
    _settle([p.pid])
    busy = session_end.shell_busy("wd", _inst(folder))
    assert busy is not None
    j = busy.to_json()
    assert j["error"] == "in use"
    assert j["others"] == ["sleep"] and j["here"] == ["sleep"]
    assert j["programs"] == []
    # "Delete anyway": nothing to ask about; the stranger runs on.
    assert session_end.shell_busy("wd", _inst(folder), others_ok=True) is None
    assert p.poll() is None


def test_z2_the_sessions_own_and_a_siblings_are_no_strangers(
    tmp_path, procs, quiet_panes, monkeypatch
):
    from backend.web.core import session_end, session_reap

    folder = str(tmp_path / "wt")
    own = procs(folder)
    sib = procs(folder)
    _settle([own.pid, sib.pid])
    monkeypatch.setattr(
        session_reap,
        "session_pids",
        lambda agent, shell: {own.pid} if agent.endswith("wd") else {sib.pid},
    )
    assert session_end.shell_busy("wd", _inst(folder), siblings=["copy"]) is None
    busy = session_end.shell_busy("wd", _inst(folder))
    assert busy.to_json()["others"] == ["sleep"]
    assert [r["pid"] for r in busy.others] == [sib.pid]


def test_z2_an_in_place_session_looks_at_nothing(tmp_path, procs, quiet_panes):
    from backend.web.core import session_end

    folder = str(tmp_path / "wt")
    procs(folder)
    assert session_end.shell_busy("wd", _inst(folder, in_place=True)) is None


def test_z2_a_look_that_couldnt_run_names_no_one(
    tmp_path, procs, quiet_panes, monkeypatch
):
    from backend.web.core import session_end, session_reap

    folder = str(tmp_path / "wt")
    procs(folder)
    monkeypatch.setattr(
        session_reap, "cwd_users", lambda folders, timeout=1.0: ({}, False)
    )
    assert session_end.shell_busy("wd", _inst(folder)) is None


def test_z2_delete_refuses_then_goes_on_anyway_and_the_stranger_runs_on(
    tmp_path, monkeypatch, procs, quiet_reap
):
    from backend.web.core import session_end
    from tests.unit._ending import Inst, world

    eng, _calls = world(monkeypatch, tmp_path)
    folder = tmp_path / "wt"
    p = procs(str(folder / "src"))
    _settle([p.pid])
    inst = Inst("wd", folder)
    inst.kill_mode = "leave"
    eng.instances["wd"] = inst
    with pytest.raises(session_end.ShellBusy) as exc:
        session_end.end_session(eng, "wd", wipe=True, pressed=True)
    assert exc.value.to_json()["error"] == "in use"
    assert "wd" in eng.instances and inst.kills == 0  # nothing changed
    session_end.end_session(eng, "wd", wipe=True, pressed=True, anyway=True)
    assert "wd" not in eng.instances
    assert p.poll() is None  # never signalled


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


def test_z2_every_delete_door_passes_anyway(tmp_path, monkeypatch, client):
    from backend.web import server
    from backend.web.core import session_end
    from tests.unit._ending import Inst, world

    eng, _ = world(monkeypatch, tmp_path)
    seen = []

    def fake_one(engine, title, **kw):
        seen.append(kw.get("anyway"))
        return {"title": title, "wiped": True, "children": []}

    monkeypatch.setattr(session_end, "end_session", fake_one)
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server._peer_guard, "refusal", lambda *a: None)
    eng.instances["a"] = Inst("a", tmp_path)
    assert client.delete("/api/instances/a").status_code == 200
    assert client.delete("/api/instances/a?anyway=1").status_code == 200
    assert (
        client.post("/api/instances/a/cleanup", json={"anyway": True}).status_code
        == 200
    )
    assert seen == [False, True, True]


def test_z2_a_bulk_delete_of_sixty_looks_once(tmp_path, monkeypatch, client):
    from backend.web import server
    from backend.web.core import session_end, session_reap
    from tests.unit._ending import Inst, world

    eng, _ = world(monkeypatch, tmp_path)
    looks, asked = [], []
    monkeypatch.setattr(
        session_reap,
        "cwd_users",
        lambda folders, timeout=1.0: looks.append(list(folders)) or ({}, True),
    )

    def fake_busy(title, inst=None, others_ok=False, users=None, siblings=()):
        asked.append((title, others_ok, users))
        return None

    monkeypatch.setattr(session_end, "shell_busy", fake_busy)
    monkeypatch.setattr(
        session_end,
        "end_sessions",
        lambda engine, titles, **kw: {"ended": [], "in_use": {}, "failed": {}},
    )
    titles = ["s%02d" % i for i in range(60)]
    for t in titles:
        eng.instances[t] = Inst(t, tmp_path / t)
    body = {"titles": titles, "wipe": True, "scrub": True, "anyway": True}
    assert client.post("/api/instances/end", json=body).status_code == 200
    assert len(looks) == 1 and len(looks[0]) == 60
    assert all(a[1] is True and a[2] == ({}, True) for a in asked)


def _trash_route(monkeypatch):
    from backend.web.core import finished_tidy_driver as drv
    from backend.web.routes import cleanup

    async def owner(_request):
        return True

    monkeypatch.setattr(cleanup, "_owner", owner)
    monkeypatch.setattr(cleanup, "_server", lambda: None)
    monkeypatch.setattr(drv, "_entries", lambda srv: [])
    monkeypatch.setattr(drv, "_log", lambda *a, **k: None)
    return cleanup


def test_z2_move_to_trash_names_them_then_moves_anyway(env, monkeypatch, procs):
    import json

    cleanup = _trash_route(monkeypatch)
    w = _worktree(env, "wt-trash")
    rec, err = holding.put(w, "judge 17: put away", repo=env["repo"], kind="put_away")
    assert rec and not err, err
    p = procs(os.path.join(rec["folder"]))
    _settle([p.pid])
    seen = {rec["id"]: 0}
    res = asyncio.run(
        cleanup.post_leftovers_empty(None, {"ids": [rec["id"]], "seen": seen})
    )
    assert res.status_code == 409
    body = json.loads(res.body)
    assert body == {
        "error": "in use",
        "others": ["sleep"],
        "in_use": {rec["id"]: ["sleep"]},
    }
    assert os.path.isdir(rec["folder"])  # nothing moved
    res = asyncio.run(
        cleanup.post_leftovers_empty(
            None, {"ids": [rec["id"]], "seen": seen, "anyway": True}
        )
    )
    body = json.loads(res.body)
    assert res.status_code == 200 and [e["id"] for e in body["emptied"]] == [rec["id"]]
    assert not os.path.exists(rec["folder"])
    assert p.poll() is None  # never signalled: it moved with the folder


def test_z2_a_stray_folders_move_to_trash_names_them_too(env, monkeypatch, procs):
    import json

    cleanup = _trash_route(monkeypatch)
    w = _worktree(env, "wt-stray")
    rec, err = holding.put(w, "judge 17", repo=env["repo"], kind="put_away")
    assert rec and not err
    os.remove(os.path.join(os.path.dirname(rec["folder"]), holding.RECORD))
    row = next(r for r in holding.strays() if r["folder"] == rec["folder"])
    p = procs(rec["folder"])
    _settle([p.pid])
    res = asyncio.run(
        cleanup.post_leftovers_stray_trash(None, {"id": row["id"], "seen": row["name"]})
    )
    assert res.status_code == 409 and json.loads(res.body)["others"] == ["sleep"]
    assert os.path.isdir(rec["folder"])
    res = asyncio.run(
        cleanup.post_leftovers_stray_trash(
            None, {"id": row["id"], "seen": row["name"], "anyway": True}
        )
    )
    assert json.loads(res.body)["ok"] is True
    assert p.poll() is None
