"""The holding folder (1.0, the owner's ruling after judge 8).

No press and no pass in MindFlock deletes the person's bytes in place. A
folder that "goes" is MOVED whole, by one rename on the same volume, into
MindFlock's holding folder (``core/holding.py``); Put back moves it back
exactly as it was; Empty, pressed by the owner, is the one real delete,
and it deletes only what sits in the holding folder.

These tests prove it on throwaway repositories in a scratch MindFlock home
(the ``env`` fixture of test_finished_tidy); nothing reaches tmux.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import holding
from backend.web.core import removals
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import (  # noqa: F401
    closed,
    commit,
    env,
    git,
    ignore,
    stored,
    usage,
    write,
)

ROOT = Path(__file__).resolve().parents[2]


def snapshot(path):
    """Every file and folder under ``path``: kind, mode and bytes."""
    out = {}
    for d, dirs, files in os.walk(path):
        for name in dirs + files:
            p = os.path.join(d, name)
            st = os.lstat(p)
            rel = os.path.relpath(p, path)
            if stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", stat.S_IMODE(st.st_mode))
            elif stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(p))
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", stat.S_IMODE(st.st_mode), f.read())
    return out


def busy_folder(env, name="w1"):
    """A closed worker's folder holding everything a person could lose: an
    uncommitted edit, a staged file, an untracked file, ignored files (an
    ``.env.local`` and a node_modules) and a commit on no branch (HEAD
    detached) → (entry, path, loose sha)."""
    ignore(env, ".env*")
    ignore(env, "node_modules/")
    entry, path = closed(env, name)
    git(path, "checkout", "-q", "--detach")
    loose = commit(path, "loose.txt", "a commit no branch has\n")
    write(os.path.join(path, name + ".txt"), "an edit nobody committed\n")
    write(os.path.join(path, "staged.txt"), "staged, never committed\n")
    git(path, "add", "staged.txt")
    write(os.path.join(path, "notes", "untracked.md"), "untracked\n")
    write(os.path.join(path, ".env.local"), "TOKEN=only-here\n")
    write(os.path.join(path, "node_modules", "pkg", "index.js"), "built\n")
    return entry, path, loose


def git_state(path):
    return (
        git(path, "rev-parse", "HEAD"),
        git(path, "status", "--porcelain", "--ignored"),
        git(path, "diff", "--cached"),
    )


# ------------------------------------------------------------ the round trip


def test_put_back_restores_every_byte_ignored_files_and_a_detached_head(env):
    entry, path, loose = busy_folder(env)
    before, state = snapshot(path), git_state(path)
    r = ft.tidy(entry, usage(env), person=True)
    assert r["ok"], r
    assert not os.path.exists(path)
    # The loose commit is held by a pin while the folder is away.
    assert loose in git(
        env["repo"], "for-each-ref", "--format=%(objectname)", holding.PIN_PREFIX
    )
    rec = holding.find(path)
    assert rec and rec["kind"] == "put_away" and rec["loose"] is True
    back, _note = holding.put_back(rec["id"])
    assert back == path
    assert snapshot(path) == before, "Put back did not bring back every byte"
    assert git_state(path) == state
    assert (
        subprocess.run(
            ["git", "-C", path, "symbolic-ref", "-q", "HEAD"], capture_output=True
        ).returncode
        == 1
    ), "HEAD should still be detached"
    # The only thing holding the loose commit apart from HEAD: the pin stays.
    assert loose in git(
        env["repo"], "for-each-ref", "--format=%(objectname)", holding.PIN_PREFIX
    )
    assert holding.held() == []


def test_a_folder_on_its_branch_comes_back_on_its_branch(env):
    entry, path = closed(env, "w1")
    write(os.path.join(path, "draft.txt"), "draft\n")
    r = ft.tidy(entry, usage(env), person=True)
    assert r["ok"], r
    # While held the branch is free: HEAD of the held folder is detached.
    rec = holding.find(path)
    assert rec["detached_from"] == "u/w1"
    listed = git(env["repo"], "worktree", "list", "--porcelain").splitlines()
    assert "branch refs/heads/u/w1" not in listed
    _back, note = holding.put_back(rec["id"])
    assert git(path, "symbolic-ref", "HEAD") == "refs/heads/u/w1"
    assert note == "On its branch u/w1 again."
    assert open(os.path.join(path, "draft.txt")).read() == "draft\n"


def test_reopen_puts_a_held_folder_back(env):
    entry, path, _loose = busy_folder(env)
    before = snapshot(path)
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    e = stored("w1-1")
    assert e[ft.MARK]["state"] == "held" and e[ft.MARK]["held"]
    assert ft.bring_back(e, prepare=False) is True
    assert snapshot(path) == before
    assert ft.MARK not in stored("w1-1")


# ------------------------------------------------------- a failed move costs nothing


@pytest.mark.parametrize("person", [True, False])
def test_a_rename_that_fails_leaves_everything_as_it_was(env, monkeypatch, person):
    if person:
        entry, path, _loose = busy_folder(env)
    else:
        entry, path = closed(env, "w1")
    before, state = snapshot(path), git_state(path)
    refs = git(env["repo"], "for-each-ref")
    listed = git(env["repo"], "worktree", "list", "--porcelain")
    real = os.rename

    def no_rename(src, dst, *a, **kw):
        if os.path.abspath(src) == path:
            raise OSError(18, "Cross-device link")
        return real(src, dst, *a, **kw)

    monkeypatch.setattr(os, "rename", no_rename)
    r = ft.tidy(entry, usage(env), person=person)
    assert not r["ok"] and "stays" in r["why"], r
    assert snapshot(path) == before
    assert git_state(path) == state
    assert git(env["repo"], "for-each-ref") == refs
    assert git(env["repo"], "worktree", "list", "--porcelain") == listed
    assert holding.held() == []
    hroot = holding.root()
    # Only the holding folder's own lock file (Put, Put back and Empty take
    # turns on it): nothing of the folder's.
    assert not os.path.isdir(hroot) or set(os.listdir(hroot)) <= {holding.LOCKFILE}
    assert ft.MARK not in stored("w1-1")


def test_a_folder_on_another_volume_is_not_copied_it_stays(env, monkeypatch):
    entry, path = closed(env, "w1")
    real_stat = os.stat

    class _Other:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, k):
            return self._st.st_dev + 1 if k == "st_dev" else getattr(self._st, k)

    monkeypatch.setattr(
        holding.os,
        "stat",
        lambda p, *a, **kw: (
            _Other(real_stat(p, *a, **kw))
            if os.path.abspath(p) == holding.root()
            else real_stat(p, *a, **kw)
        ),
    )
    rec, err = holding.put(path, "test")
    assert rec is None and "disk" in err
    assert os.path.isdir(path) and holding.held() == []


def test_git_not_told_where_it_went_moves_it_back(env, monkeypatch):
    entry, path, _loose = busy_folder(env)
    before = snapshot(path)
    # git lists it where it was, and never where it went (repair "failed").
    monkeypatch.setattr(holding, "_listed", lambda repo, p: gc.norm(p) == gc.norm(path))
    rec, err = holding.put(path, "test", repo=env["repo"])
    assert rec is None and "stays" in err
    assert snapshot(path) == before
    assert path in git(env["repo"], "worktree", "list")
    assert holding.held() == []


# ------------------------------------------------- every removal is one rename


@pytest.fixture
def trace(monkeypatch):
    """Every rename, and every delete of a file or folder, recorded (and
    done); every git call too."""
    calls = []
    real = {
        "rename": os.rename,
        "unlink": os.unlink,
        "remove": os.remove,
        "rmdir": os.rmdir,
        "rmtree": shutil.rmtree,
    }

    def wrap(name):
        def f(p, *a, **kw):
            calls.append(
                (name, os.path.abspath(str(p)), a[0] if a and name == "rename" else "")
            )
            return real[name](p, *a, **kw)

        return f

    for name in ("rename", "unlink", "remove", "rmdir"):
        monkeypatch.setattr(os, name, wrap(name))
    monkeypatch.setattr(shutil, "rmtree", wrap("rmtree"))
    real_run = subprocess.run

    def run(args, *a, **kw):
        if isinstance(args, (list, tuple)) and args and args[0] == "git":
            calls.append(("git", " ".join(map(str, args)), ""))
        return real_run(args, *a, **kw)

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def _only_one_rename(calls, path):
    moves = [c for c in calls if c[0] == "rename" and c[1] == path]
    inside = [
        c
        for c in calls
        if c[0] in ("unlink", "remove", "rmdir", "rmtree")
        and (c[1] == path or c[1].startswith(path + os.sep))
    ]
    worktree_remove = [c for c in calls if c[0] == "git" and " worktree remove" in c[1]]
    assert len(moves) == 1, moves
    assert inside == [], "deleted in place: %s" % inside
    assert worktree_remove == [], worktree_remove
    assert os.path.isdir(
        os.path.join(os.path.dirname(moves[0][2]), os.path.basename(path))
    )


def test_remove_is_one_rename(env, trace):
    entry, path = closed(env, "w1")
    r = ft.tidy(entry, usage(env), kind="removed")
    assert r["ok"], r
    _only_one_rename(trace, path)
    assert holding.find(path)["kind"] == "removed"


def test_put_it_away_is_one_rename(env, trace):
    entry, path, _loose = busy_folder(env)
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    _only_one_rename(trace, path)


def test_disk_cleanup_clear_is_one_rename(env, trace):
    entry, path = closed(env, "w1")
    write(os.path.join(path, "draft.txt"), "uncommitted\n")
    item = {
        "path": path,
        "repo": env["repo"],
        "kind": gc.KIND_WORKTREE,
        "size_bytes": 10,
    }
    err = gc._remove(item, env["root"], usage(env), force=True, pressed_by_person=True)
    assert err == "", err
    _only_one_rename(trace, path)
    assert holding.find(path)["kind"] == "cleared"


def test_a_launch_that_needs_the_branch_moves_the_folder(env, trace):
    from backend.web.core import worktree_reclaim

    entry, path = closed(env, "w1")
    # Pushed: the reclaim takes only a folder with nothing its remote lacks.
    bare = os.path.join(os.path.dirname(env["repo"]), "origin.git")
    git(os.path.dirname(env["repo"]), "init", "-q", "--bare", bare)
    git(env["repo"], "remote", "add", "origin", bare)
    git(path, "push", "-q", "-u", "origin", "u/w1")
    got = worktree_reclaim.reclaim_for_branch(env["repo"], "u/w1", lambda p: False)
    assert got == path
    _only_one_rename(trace, path)
    assert holding.find(path)["kind"] == "launch"
    # The branch is free for the launch: no worktree has it checked out.
    assert "refs/heads/u/w1" not in git(env["repo"], "worktree", "list", "--porcelain")


def test_delete_session_moves_the_folder_before_kill(env, trace, monkeypatch):
    from backend.web.core import session_teardown as st

    entry, path = closed(env, "w1")
    write(os.path.join(path, "draft.txt"), "uncommitted\n")
    seen = []

    class _Inst:
        def Kill(self):  # noqa: N802 — the engine's spelling
            seen.append(os.path.exists(path))

    class _Zones:
        def forget(self, *a, **kw):
            pass

        def after_kill(self, *a, **kw):
            pass

    class _Srv:
        _red_zone_monitor = _Zones()

        def _kill_agent_session(self, t):
            pass

    rec = st.Teardown(title="w1", worktree=path, wipe=True, delete_branch=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    st._wipe(rec, _Srv(), False)
    assert seen == [False], "Kill ran while the folder was still in its place"
    _only_one_rename(trace, path)
    assert holding.find(path)["kind"] == "deleted"


def test_a_kept_copy_deleted_is_one_rename(env, trace, monkeypatch):
    from backend.web.core import kept_work

    copy = os.path.join(gc.kept_root(), ft.KEPT_SUBDIR, "w1-copy")
    write(os.path.join(copy, ".env.local"), "TOKEN=kept\n")
    monkeypatch.setattr(
        kept_work,
        "_copies",
        lambda entries: [{"id": kept_work.COPY + "c1", "folder": copy}],
    )
    monkeypatch.setattr(kept_work, "_entries", lambda srv: [])
    r = kept_work._discard_copy("c1")
    assert r.get("ok"), r
    _only_one_rename(trace, copy)


# ------------------------------------------------------------ Move to Trash


def test_move_to_trash_takes_the_held_folder_whole_and_nothing_else(env):
    """Judge 12: the held folder goes whole into the Trash (the test's own,
    MINDFLOCK_TRASH_DIR) by one rename, with every byte a person could lose;
    the other held folder, a file beside the holding folder, its branch and
    its pin stay (the pin listed under Commits kept)."""
    _e1, p1, loose = busy_folder(env, "w1")
    _e2, p2 = closed(env, "w2")
    r1, _ = holding.put(p1, "t", repo=env["repo"])
    before = git_state(r1["folder"])
    r2, _ = holding.put(p2, "t", repo=env["repo"])
    outside = os.path.join(os.path.dirname(holding.root()), "keep-me.txt")
    write(outside, "not held\n")
    trace = []
    real = os.rename
    with mock.patch.object(
        os, "rename", lambda a, b: trace.append((a, b)) or real(a, b)
    ):
        n, err = holding.empty(r1["id"])
    assert err == "" and n > 0
    trash = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files", "w1")
    assert trace == [(r1["folder"], trash)]  # one rename, nothing else moved
    assert not os.path.exists(r1["folder"]) and os.path.isdir(trash)
    assert open(os.path.join(trash, ".env.local")).read() == "TOKEN=only-here\n"
    assert open(os.path.join(trash, "node_modules", "pkg", "index.js")).read()
    assert os.path.isdir(r2["folder"]) and open(outside).read() == "not held\n"
    pins = git(env["repo"], "for-each-ref", "--format=%(refname)", holding.PIN_PREFIX)
    assert r1["pin"] in pins and r2["pin"] in pins
    kept = {p["ref"]: p for p in holding.kept_pins()}
    assert kept[r1["pin"]]["sha"] == loose and "Trash" in kept[r1["pin"]]["why"]
    assert [i["id"] for i in holding.summary()["items"]] == [r2["id"]]
    assert git(env["repo"], "rev-parse", "--verify", "refs/heads/u/w1")
    # Put Back from the Trash: the same checkout, every byte, git working,
    # and the row is back in Left over with its pin its own again.
    assert removals.move(trash, r1["folder"], "a test's Put Back") == ""
    assert git_state(r1["folder"]) == before
    assert sorted(i["id"] for i in holding.summary()["items"]) == sorted(
        [r1["id"], r2["id"]]
    )
    assert r1["pin"] not in {p["ref"] for p in holding.kept_pins()}
    # Into the Trash again (its first note still there: another name), then
    # the Trash is emptied: nothing of it stays.
    assert holding.empty(r1["id"])[1] == ""
    rec = holding._read_file(
        os.path.join(os.path.dirname(r1["folder"]), holding.RECORD)
    )
    assert rec["state"] == "trashed" and rec["trash_path"] == trash + ".2"
    os.rename(rec["trash_path"], os.path.join(str(env["tmp"]), "the-trash-was-emptied"))
    # MindFlock can't tell an emptied Trash from a folder dragged out of it
    # (judge 14): a row until the person presses Forget it.
    lost = [r for r in holding.summary()["lost"] if r["id"] == r1["id"]]
    assert lost and os.path.exists(os.path.dirname(r1["folder"]))
    assert holding.forget(r1["id"], lost[0]["name"]) == ""
    assert not os.path.exists(os.path.dirname(r1["folder"]))


def test_empty_refuses_what_is_not_in_the_holding_folder(env, tmp_path):
    import json

    os.makedirs(holding.root(), exist_ok=True)
    victim = os.path.join(os.path.dirname(holding.root()), "person")
    os.makedirs(victim)
    write(os.path.join(victim, "f.txt"), "mine\n")
    # A record that would steer Empty out of the holding folder if an id
    # with a slash were read.
    with open(os.path.join(victim, holding.RECORD), "w") as f:
        json.dump({"folder": victim, "path": victim}, f)
    rel = os.path.relpath(victim, holding.root())
    os.makedirs(os.path.join(holding.root(), "x"))
    climb = "x" + os.sep + os.path.join("..", "..", "person")
    for hid in (rel, victim, ".", "..", "", "nope", climb):
        n, err = holding.empty(hid)
        assert n == 0 and err, hid
    assert open(os.path.join(victim, "f.txt")).read() == "mine\n"
    assert not os.path.exists(os.environ["MINDFLOCK_TRASH_DIR"])


def test_no_pass_deletes_a_pin(env):
    """Every pin the tidy or the holding folder writes outlives every pass:
    the settle, the tidy pass and a refused tidy."""
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    loose = commit(path, "loose.txt")
    pin = ft._pin_detached(path)
    assert pin
    write(os.path.join(path, "draft.txt"), "x")  # refused now: unsaved work
    r = ft.tidy(entry, usage(env))
    assert not r["ok"]
    ft.settle([stored("w1-1")], usage(env), finish=False)
    assert git(env["repo"], "rev-parse", pin) == loose


# ------------------------------------------------- who may really delete


def _pressed_deletes():
    """Every ``removals.<kind>(..., pressed_by_person=True)`` in backend/."""
    out = set()
    for p in (ROOT / "backend").rglob("*.py"):
        rel = p.relative_to(ROOT).as_posix()
        src = p.read_text(encoding="utf-8")
        if "pressed_by_person" not in src or rel == "backend/web/core/removals.py":
            continue

        def visit(node, stack):
            for ch in ast.iter_child_nodes(node):
                if isinstance(
                    ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(ch, stack + [ch.name])
                    continue
                f = getattr(ch, "func", None)
                # removals' two deleting doors, remove() and git() (its
                # "worktree remove"), under any module name or imported bare.
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                if (
                    isinstance(ch, ast.Call)
                    and name in ("remove", "git")
                    and any(
                        k.arg == "pressed_by_person"
                        and isinstance(k.value, ast.Constant)
                        and k.value.value is True
                        for k in ch.keywords
                    )
                ):
                    out.add("%s::%s" % (rel, ".".join(stack)))
                visit(ch, stack)

        visit(ast.parse(src), [])
    return out


def test_nothing_deletes_a_persons_folder_and_trash_is_owner_gated():
    # Judge 12: no press deletes in the holding folder (Move to Trash moves).
    assert _pressed_deletes() == set()
    # Move to Trash is reached only from the owner's route.
    callers = set()
    for p in (ROOT / "backend").rglob("*.py"):
        src = p.read_text(encoding="utf-8")
        if "holding" in src and ("empty_many(" in src or "holding.empty(" in src):
            callers.add(p.relative_to(ROOT).as_posix())
    assert callers == {
        "backend/web/core/holding.py",
        "backend/web/core/finished_tidy_driver.py",
    }, callers
    route = (ROOT / "backend" / "web" / "routes" / "cleanup.py").read_text()
    body = route.split('@router.post("/api/leftovers/empty")', 1)[1].split(
        "@router.", 1
    )[0]
    assert "await _owner(request)" in body and "_tidy.empty" in body
    drv = (ROOT / "backend" / "web" / "core" / "finished_tidy_driver.py").read_text()
    assert drv.count("holding.empty_many(") == 1
    users = [
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "backend").rglob("*.py")
        if re.search(r"\b(_tidy|ftd)\.empty\b", p.read_text(encoding="utf-8"))
    ]
    assert users == ["backend/web/routes/cleanup.py"], users


def test_the_empty_route_is_the_owners(env, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.core import finished_tidy_driver as ftd
    from backend.web.routes import cleanup as routes

    calls = []
    monkeypatch.setattr(
        ftd, "empty", lambda srv, ids, seen=None: calls.append(ids) or {"emptied": []}
    )
    monkeypatch.setattr(
        ftd, "put_back", lambda srv, ids: calls.append(("back", ids)) or {"back": []}
    )
    c = TestClient(
        server.app, client=("127.0.0.1", 50000), headers={"host": "127.0.0.1"}
    )
    for url, body in (
        ("/api/leftovers/empty", {"ids": ["a"]}),
        ("/api/leftovers/empty", {"all": True}),
        ("/api/leftovers/put-back", {"ids": ["a"]}),
    ):
        assert TestClient(server.app).post(url, json=body).status_code == 403
    assert calls == []
    assert c.post("/api/leftovers/empty", json={}).status_code == 400
    assert c.post("/api/leftovers/empty", json={"all": "yes"}).status_code == 400
    # The rows must be ones the dialog listed (judge 11): no seen, no Empty.
    assert c.post("/api/leftovers/empty", json={"ids": ["a"]}).status_code == 400
    assert c.post(
        "/api/leftovers/empty", json={"ids": ["a"], "seen": {"a": 0}}
    ).json() == {"emptied": []}
    assert c.post("/api/leftovers/put-back", json={"ids": ["a"]}).json() == {"back": []}
    assert calls == [["a"], ("back", ["a"])]

    async def no(_r):
        return False

    monkeypatch.setattr(routes, "_owner", no)
    assert c.post("/api/leftovers/empty", json={"all": True}).status_code == 403
    assert len(calls) == 2


def test_the_list_says_what_is_held(env):
    from fastapi.testclient import TestClient

    from backend.web import server

    _e, path = closed(env, "w1")
    rec, _ = holding.put(path, "t", repo=env["repo"], title="w1", kind="removed")
    c = TestClient(
        server.app, client=("127.0.0.1", 50000), headers={"host": "127.0.0.1"}
    )
    got = c.get("/api/leftovers").json()["held"]
    assert got["count"] == 1 and got["items"][0]["id"] == rec["id"]
    assert got["items"][0]["why"] == holding.WHY["removed"]
    assert got["items"][0]["path"] == path


def test_a_branch_checked_out_elsewhere_meanwhile_stays_detached_on_put_back(env):
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    rec = holding.find(path)
    other = os.path.join(env["root"], "u", "other")
    git(env["repo"], "worktree", "add", "-q", other, "u/w1")  # the branch is free
    _back, note = holding.put_back(rec["id"])
    assert "checked out" in note
    assert (
        subprocess.run(
            ["git", "-C", path, "symbolic-ref", "-q", "HEAD"], capture_output=True
        ).returncode
        == 1
    )
    assert git(path, "rev-parse", "HEAD") == head
    # ... and the note says what to do next, with a name no branch has.
    assert note.endswith(
        "To carry on there on a branch of its own: git switch -c u/w1-2"
    )


def _detached(path):
    return (
        subprocess.run(
            ["git", "-C", path, "symbolic-ref", "-q", "HEAD"], capture_output=True
        ).returncode
        == 1
    )


def test_a_branch_deleted_meanwhile_is_made_again_on_put_back(env):
    # Delete drops a merged or pushed branch (its commit stays pinned): Put
    # back makes it again at the same commit, so the folder is as it was.
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    rec = holding.find(path)
    git(env["repo"], "branch", "-D", "u/w1")
    _back, note = holding.put_back(rec["id"])
    assert git(path, "symbolic-ref", "HEAD") == "refs/heads/u/w1"
    assert git(env["repo"], "rev-parse", "refs/heads/u/w1") == head
    assert note == "Its branch u/w1 was gone, so it is made again at the same commit."


def test_a_branch_that_moved_on_is_left_alone_and_a_free_name_offered(env):
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    rec = holding.find(path)
    # Someone carried on on the branch meanwhile; -2 is taken too.
    other = os.path.join(env["root"], "u", "other")
    git(env["repo"], "worktree", "add", "-q", other, "u/w1")
    git(other, "commit", "-q", "--allow-empty", "-m", "more")
    git(env["repo"], "worktree", "remove", other)
    moved = git(env["repo"], "rev-parse", "refs/heads/u/w1")
    git(env["repo"], "branch", "u/w1-2", head)
    _back, note = holding.put_back(rec["id"])
    assert _detached(path) and git(path, "rev-parse", "HEAD") == head
    assert git(env["repo"], "rev-parse", "refs/heads/u/w1") == moved  # untouched
    assert note == (
        "It is back on its commit, not on a branch: its branch u/w1 has moved "
        "on. To carry on there on a branch of its own: git switch -c u/w1-3"
    )


def test_the_row_says_what_put_back_will_do_with_its_branch(env):
    # Delete's question and the row say the same: the commits stay in the
    # repository, and Put back brings the branch back, unless it can't.
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env), person=True)["ok"]
    rec = holding.find(path)
    repo = os.path.basename(env["repo"].rstrip(os.sep))

    def row():
        return {i["id"]: i for i in holding.summary()["items"]}[rec["id"]]["commits"]

    back = "Its commits stay in the %s repository; Put back puts it on its branch u/w1 again"
    assert row() == back % repo
    git(env["repo"], "branch", "-D", "u/w1")  # deleted: Put back makes it again
    assert row() == (
        "Its commits stay in the %s repository; its branch u/w1 is gone, and Put "
        "back makes it again at the same commit" % repo
    )
    git(env["repo"], "branch", "u/w1", head + "~1")
    assert row().endswith(
        "its branch u/w1 has moved on since, so Put back leaves it on its commit"
    )
    git(env["repo"], "branch", "-f", "u/w1", head)
    other = os.path.join(env["root"], "u", "other")
    git(env["repo"], "worktree", "add", "-q", other, "u/w1")
    assert row().endswith(
        "its branch u/w1 is checked out in another folder, so Put back leaves it on its commit"
    )


# ------------------------------------------------------------- the readings


def test_a_reading_of_my_programs_only_cant_tell_where_another_user_owns_a_file(
    tmp_path, monkeypatch
):
    from backend.web.core import disk_ledger as dl

    (tmp_path / "f.txt").write_text("x")
    procs = dl.Procs([])
    procs.blind = dl.OTHERS
    assert procs.using(str(tmp_path)) == ""  # every file is mine
    me = os.getuid()
    monkeypatch.setattr(dl.os, "getuid", lambda: me + 1)
    procs = dl.Procs([])
    procs.blind = dl.OTHERS
    why = procs.using(str(tmp_path))
    assert why and dl.cant_tell(why) and "another user" in why
    assert not dl.fully_blind(procs)


def test_the_orchestrators_prune_reads_a_0_24_auto_through_the_switch(env, tmp_path):
    from backend.config import settings as st
    from backend.ticket_ingestion import workspace_cleanup as wc
    from backend.web.core import worktree_gc_driver as drv

    st.update_settings(cleanup={"mode": "auto"})
    assert "tidy_switched" not in drv._state()  # the server never ran
    ws = tmp_path / "ws"
    old = ws / "old-empty"
    old.mkdir(parents=True)
    os.utime(old, (1, 1))
    assert wc.prune_stale_workspaces(ws, max_age_seconds=10) == 0
    assert old.is_dir()
    assert st.load_settings().cleanup.mode == "off"


def test_under_off_a_pressed_close_ends_nothing_and_lists_what_is_left(
    env, monkeypatch
):
    """Off is the least MindFlock does by itself: a pressed Close under off
    ends none of what its agent left running, and lists every one of them
    (with the reason) under Programs still running."""
    from backend.config.settings import update_settings
    from backend.web.core import session_reap, session_teardown as st

    update_settings(cleanup={"mode": "off"})
    me = os.getpid()
    ended, listed = [], []
    monkeypatch.setattr(session_reap, "find", lambda caps, since=0: [(me, 1.0)])
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, f, rows: listed.extend(rows)
    )
    monkeypatch.setattr(
        session_reap, "end", lambda procs, *a, **k: ended.extend(procs) or []
    )
    cap = {"tree": [{"pid": me, "exe": "/bin/sleep"}]}
    pressed = st.Teardown(
        id="y", title="w", worktree="/f", panes={"agent": cap}, pressed=True
    )
    st._reap_marked(pressed, "agent")
    assert ended == []
    assert [r["why"] for r in listed] == [st.W_OFF], listed


def test_reopen_of_an_older_versions_tidy_keeps_its_pin_and_moves_its_copies(env):
    """An older version tidied the folder: its own pin under
    refs/mindflock/tidied/ and the folder's .env kept aside under
    kept-work/. Reopen rebuilds it and puts the .env back; then the pin
    stays (a pin goes only with an Empty) and the copies move whole to the
    holding folder (only Empty deletes them)."""
    import time as _time

    from backend.web.core import recently_closed as rc

    ignore(env, ".env")
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    ref = ft.REF_PREFIX + "old-w1"
    git(env["repo"], "update-ref", ref, head)
    kept = os.path.join(gc.kept_root(), ft.KEPT_SUBDIR, "old-w1")
    write(os.path.join(kept, "ignored", ".env"), "KEY=only-here\n")
    git(env["repo"], "worktree", "remove", path)
    mark = {
        "at": _time.time(),
        "head": head,
        "branch": "u/w1",
        "repo": env["repo"],
        "kept": kept,
        "ref": ref,
        "state": "gone",
    }

    def marked(items):
        for e in items:
            if e.get("id") == "w1-1":
                e[ft.MARK] = mark
        return items

    rc.update(marked)
    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    assert open(os.path.join(path, ".env")).read() == "KEY=only-here\n"
    assert git(env["repo"], "rev-parse", ref) == head, "Reopen deleted the old pin"
    assert not os.path.exists(kept)
    (rec,) = [r for r in holding.held() if r["kind"] == "copy"]
    assert (
        open(os.path.join(rec["folder"], "ignored", ".env")).read() == "KEY=only-here\n"
    )


def test_a_reopen_that_waited_while_the_folder_moved_puts_it_back(env, monkeypatch):
    """A Reopen reads the entry (not tidied, its folder there), then waits
    for the tidy's lock while a Put it away moves the folder to the holding
    folder. It puts that folder back, exactly as it was, never rebuilds a
    bare one from the branch beside it."""
    entry, path, _loose = busy_folder(env)
    before = snapshot(path)
    real = ft._lock

    class MovesFirst:
        n = 0

        def __enter__(self):
            if not MovesFirst.n:
                MovesFirst.n = 1
                assert ft.tidy(stored("w1-1"), usage(env), person=True)["ok"]
            return real.__enter__()

        def __exit__(self, *a):
            return real.__exit__(*a)

    monkeypatch.setattr(ft, "_lock", MovesFirst())
    assert ft.bring_back(entry, prepare=False) is True
    assert snapshot(path) == before
    assert holding.held() == []


# ------------------------------------------------ Put back and its Delete


def _a_delete_running(monkeypatch, title):
    """A Delete's teardown of ``title`` still running (session_teardown keeps
    it in ENDING until it is done, its ``finished`` event then set)."""
    import threading
    from types import SimpleNamespace

    from backend.session import tmux
    from backend.web.core import session_teardown as td

    rec = SimpleNamespace(finished=threading.Event())
    name = tmux.to_mindflock_tmux_name(title)
    monkeypatch.setitem(td.ENDING, name, rec)

    def done():
        td.ENDING.pop(name, None)
        rec.finished.set()

    return done


def test_put_back_waits_for_the_delete_that_put_the_folder_away(env, monkeypatch):
    # The Delete put the folder away and is still stopping the session: a
    # Put back now would be moved away again by the rest of the teardown.
    import threading

    entry, path = closed(env, "w1")
    write(os.path.join(path, "notes.txt"), "half a thought\n")
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="deleted")
    assert rec and not err, err
    done = _a_delete_running(monkeypatch, "w1")
    timer = threading.Timer(0.5, done)
    timer.start()
    try:
        back, _note = holding.put_back(rec["id"])
    finally:
        timer.cancel()
    assert back == path and os.path.isfile(os.path.join(path, "notes.txt"))


def test_put_back_refuses_while_the_delete_is_still_running(env, monkeypatch):
    entry, path = closed(env, "w1")
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="deleted")
    assert rec and not err, err
    _a_delete_running(monkeypatch, "w1")
    monkeypatch.setattr(holding, "DELETE_WAIT_S", 0.2)
    with pytest.raises(ValueError, match="still being deleted"):
        holding.put_back(rec["id"])
    assert holding.find(path) and not os.path.exists(path)  # nothing changed


def test_only_a_deleted_sessions_folder_waits(env, monkeypatch):
    # Another session called w1 being deleted says nothing about a folder
    # the person put away themselves.
    entry, path = closed(env, "w1")
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="put_away")
    assert rec and not err, err
    _a_delete_running(monkeypatch, "w1")
    monkeypatch.setattr(holding, "DELETE_WAIT_S", 0.2)
    assert holding.put_back(rec["id"])[0] == path


def _wipe_with_kill(monkeypatch, path, during_kill):
    """session_teardown._wipe of a /cleanup Delete (scrub) of ``path``, with
    ``during_kill()`` run while Kill runs."""
    from backend.web.core import session_teardown as st

    class _Inst:
        def Kill(self):  # noqa: N802 — the engine's spelling
            during_kill()

    class _Zones:
        def forget(self, *a, **kw):
            pass

        def after_kill(self, *a, **kw):
            pass

    class _Srv:
        _red_zone_monitor = _Zones()

        def _kill_agent_session(self, t):
            pass

    rec = st.Teardown(title="w1", worktree=path, wipe=True, scrub=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    st._wipe(rec, _Srv(), False)


def test_the_deletes_last_step_leaves_a_folder_put_back_meanwhile(env, monkeypatch):
    # The wait in Put back is one guard; the teardown's own last step is the
    # other: it moves whatever is at the path, but never the very folder it
    # put away and the person put back while Kill ran.
    entry, path = closed(env, "w1")
    write(os.path.join(path, "draft.txt"), "uncommitted\n")

    def put_back_now():
        holding.put_back(holding.find(path)["id"])

    _wipe_with_kill(monkeypatch, path, put_back_now)
    assert open(os.path.join(path, "draft.txt")).read() == "uncommitted\n"
    assert holding.find(path) is None


def test_the_deletes_last_step_still_moves_a_different_folder(env, monkeypatch):
    entry, path = closed(env, "w1")

    def something_new_there():
        write(os.path.join(path, "stray.txt"), "made while Kill ran\n")

    _wipe_with_kill(monkeypatch, path, something_new_there)
    assert not os.path.exists(path)
    # Two held from that path now: the Delete's and the stray one.
    held = [r for r in holding.held() if r.get("path") == path]
    assert len(held) == 2
    assert [r for r in held if os.path.isfile(os.path.join(r["folder"], "stray.txt"))]


def test_reopen_during_a_running_delete_waits_or_refuses(env, monkeypatch):
    import threading

    entry, path = closed(env, "w1")
    write(os.path.join(path, "notes.txt"), "half a thought\n")
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="deleted")
    assert rec and not err, err
    done = _a_delete_running(monkeypatch, "w1")
    monkeypatch.setattr(holding, "DELETE_WAIT_S", 0.2)
    with pytest.raises(ft.BringBackError, match="still being deleted"):
        ft.bring_back(entry, prepare=False)
    assert holding.find(path) and not os.path.exists(path)  # nothing changed
    # Once the Delete is done (within the wait), Reopen brings it back. It
    # waits holding no lock of its own: the Delete's end takes the tidy
    # lock here, and would wait out the Reopen if Reopen held it.
    monkeypatch.setattr(holding, "DELETE_WAIT_S", 5.0)

    def finish():
        with ft._lock:
            pass
        done()

    timer = threading.Timer(0.5, finish)
    timer.start()
    try:
        assert ft.bring_back(entry, prepare=False) is True
    finally:
        timer.cancel()
    assert open(os.path.join(path, "notes.txt")).read() == "half a thought\n"


def test_put_back_of_a_deleted_sessions_folder_offers_a_start_there(env, monkeypatch):
    # The result line's one next step (Start a session here) and the path as
    # every surface says it: the server's "~" spelling.
    from backend.web.core import finished_tidy_driver as ftd

    monkeypatch.setattr(ftd, "_entries", lambda srv: [])
    monkeypatch.setattr(ftd, "_log", lambda *a, **kw: None)
    entry, path = closed(env, "w1")
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="deleted")
    assert rec and not err, err
    monkeypatch.setenv("HOME", os.path.dirname(os.path.dirname(path)))
    (b,) = ftd.put_back(None, [rec["id"]])["back"]
    assert b["start"] is True and b["title"] == "w1"
    assert b["shown"] == "~/" + os.path.join(
        os.path.basename(os.path.dirname(path)), os.path.basename(path)
    )
    # A folder put away any other way: no start offered.
    rec, err = holding.put(path, "t", repo=env["repo"], title="w1", kind="put_away")
    assert rec and not err, err
    (b,) = ftd.put_back(None, [rec["id"]])["back"]
    assert b["start"] is False
    assert b["reopen"] is None  # no Recently closed row names it


def test_put_back_names_the_recently_closed_row_reopen_needs(env, monkeypatch):
    """The lead's cleanup story, T2-1: after Put back, Reopen when a
    Recently closed row still names the folder (the newest of them)."""
    from backend.web.core import finished_tidy_driver as ftd

    entry, path = closed(env, "w2")
    older = dict(
        entry, id="w2-old", title="w2 old", closed_at="2026-01-01T00:00:00+00:00"
    )
    newer = dict(entry, id="w2-new", title="w2", closed_at="2026-12-01T00:00:00+00:00")
    elsewhere = path + "-elsewhere"
    other = dict(entry, id="x", title="x", folder=elsewhere, data={"path": elsewhere})
    monkeypatch.setattr(ftd, "_entries", lambda srv: [older, other, newer])
    monkeypatch.setattr(ftd, "_log", lambda *a, **kw: None)
    rec, err = holding.put(path, "t", repo=env["repo"], title="w2", kind="deleted")
    assert rec and not err, err
    (b,) = ftd.put_back(None, [rec["id"]])["back"]
    assert b["reopen"] == {"id": "w2-new", "title": "w2"}


def test_left_over_names_the_reopen_a_move_to_trash_ends(env, monkeypatch):
    """The walk's F3: each Left over item names the Recently closed row that
    still needs its folder (the Move to Trash question says Reopen ends),
    and once in the Trash the folder is found as trashed, not held."""
    from backend.web.core import finished_tidy_driver as ftd

    entry, path = closed(env, "w3")
    monkeypatch.setattr(ftd, "_entries", lambda srv: [dict(entry, id="w3", title="w3")])
    rec, err = holding.put(path, "t", repo=env["repo"], title="w3", kind="deleted")
    assert rec and not err, err
    (it,) = [i for i in ftd.held(object())["items"] if i["id"] == rec["id"]]
    assert it["reopen"] == {"id": "w3", "title": "w3"}
    assert "reopen" not in ftd.held()["items"][0]  # no server: as before
    assert holding.find(path) and holding.trashed(path) is None
    n, err = holding.empty(rec["id"])
    assert err == "" and n > 0
    assert holding.find(path) is None and holding.trashed(path)["id"] == rec["id"]


def test_shown_spells_the_home_folder_as_tilde_through_links(tmp_path, monkeypatch):
    real = tmp_path / "real-home"
    (real / "w").mkdir(parents=True)
    link = tmp_path / "home-link"
    link.symlink_to(real)
    monkeypatch.setenv("HOME", str(link))
    assert holding.shown(str(link / "w")) == "~/w"
    assert holding.shown(str(real / "w")) == "~/w"  # /private/var vs /var
    assert holding.shown(str(link)) == "~"
    assert holding.shown(str(tmp_path / "elsewhere")) == str(tmp_path / "elsewhere")
    assert holding.shown("") == ""
