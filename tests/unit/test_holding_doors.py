"""The holding folder at the doors that delete (the owner's ruling after
judge 9).

The move belongs at the door that deletes, not at its callers: the engine's
Cleanup (Kill), Remove and Setup, the provisioned clone, ``removals.remove``
for any working folder (a temp clone too) and ``cleanup_worktrees`` all
MOVE a folder whole into the holding folder, whatever root it sits under;
when the move can't happen nothing is deleted instead. Put, Put back and
Empty take turns; Empty acts only on a folder that is there and counts, at
the press, the commits only it has. A branch is deleted only once a ref
other than it holds its tip. Worktrees nested in a folder go along.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy); nothing reaches tmux.
"""

from __future__ import annotations

import ast
import os
import random
import subprocess
import threading
import time
from pathlib import Path

import pytest

from backend.web.core import holding
from backend.web.core import removals
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import (  # noqa: F401
    closed,
    commit,
    env,
    git,
    usage,
    write,
)
from tests.unit.test_holding import snapshot, trace  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def _refs_holding(repo, sha):
    return git(repo, "for-each-ref", "--contains", sha, "--format=%(refname)").split()


def _deleted_in_place(calls, path):
    """Every delete of ``path`` or of anything in it, and every git command
    that deletes a worktree or cleans files, in the trace."""
    bad = [
        c
        for c in calls
        if c[0] in ("unlink", "remove", "rmdir", "rmtree", "tree")
        and (c[1] == path or c[1].startswith(path + os.sep))
    ]
    bad += [
        c
        for c in calls
        if c[0] == "git" and (" worktree remove" in c[1] or " clean " in c[1] + " ")
    ]
    return bad


@pytest.fixture
def deep_trace(trace, monkeypatch):
    """``trace`` plus every folder ``removals`` deletes (it works by file
    descriptor, under the folder's own name)."""
    real = removals._tree

    def tree(path, st):
        trace.append(("tree", os.path.abspath(path), ""))
        return real(path, st)

    monkeypatch.setattr(removals, "_tree", tree)
    return trace


class _Zones:
    def forget(self, *a, **kw):
        pass

    def after_kill(self, *a, **kw):
        pass


def _srv(roots):
    class _Srv:
        _red_zone_monitor = _Zones()

        def _kill_agent_session(self, t):
            pass

        def _kill_named_session(self, t):
            pass

        def _workspace_roots(self):
            return list(roots)

        def _strictly_under(self, p, r):
            return gc.strictly_under(p, r)

    return _Srv()


def _a_worktree(env, where, name="w1", branch=None):
    """A real worktree at ``<where>/<name>`` on its own branch with a commit
    and an uncommitted file → (path, branch, its commit)."""
    branch = branch or "u/" + name
    path = os.path.join(where, name)
    os.makedirs(where, exist_ok=True)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path, "main")
    sha = commit(path, name + ".txt", "work of " + name + "\n")
    write(os.path.join(path, "draft.txt"), "an afternoon of work, not committed\n")
    return path, branch, sha


def _a_clone(env, where, name="c1"):
    path = os.path.join(where, name)
    os.makedirs(where, exist_ok=True)
    git(env["tmp"], "clone", "-q", env["repo"], path)
    sha = commit(path, "mine.txt", "a commit only this clone has\n")
    write(os.path.join(path, "draft.txt"), "not committed\n")
    return path, sha


def _held_intact(path, before):
    rec = holding.find(path)
    assert rec, "nothing in the holding folder for %s" % path
    assert not os.path.exists(path)
    assert snapshot(rec["folder"]) == before
    return rec


# ------------------------------------------------------------ the doors


WHERE = ["under-todays-roots", "outside-todays-roots"]


def _where(env, which):
    return (
        env["root"] if which == WHERE[0] else os.path.join(str(env["tmp"]), "old-dir")
    )


@pytest.mark.parametrize("which", WHERE)
def test_delete_moves_a_worktree_wherever_it_is(env, deep_trace, monkeypatch, which):
    """Delete with "delete the branch": the folder is moved whole (by the
    pre-move under today's roots, by Kill's own door elsewhere), the branch
    goes, and its commit is still held (the pin)."""
    from backend.session.git.worktree import GitWorktree
    from backend.web.core import session_teardown as st

    path, branch, sha = _a_worktree(env, _where(env, which))
    before = snapshot(path)
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=path, sessionName="w1", branchName=branch
    )

    class _Inst:
        Branch = branch

        def Kill(self):  # noqa: N802
            wt.Cleanup()

    rec = st.Teardown(title="w1", worktree=path, wipe=True, delete_branch=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    st._wipe(rec, _srv([env["root"]]), False)
    assert _deleted_in_place(deep_trace, path) == []
    held = _held_intact(path, before)
    assert held["title"] == "w1"
    assert not git(env["repo"], "branch", "--list", branch)
    assert _refs_holding(env["repo"], sha), "the branch went with its commit"


@pytest.mark.parametrize("which", WHERE)
def test_kill_of_a_clone_moves_it_wherever_it_is(env, deep_trace, which):
    from backend.session.provisioned import ProvisionedCloneWorktree

    path, sha = _a_clone(env, _where(env, which))
    before = snapshot(path)
    wt = ProvisionedCloneWorktree(
        settings=None,
        repoPath=path,
        worktreePath=path,
        sessionName="c1",
        branchName="main",
        isExistingBranch=True,
    )
    wt.Cleanup()
    assert _deleted_in_place(deep_trace, path) == []
    rec = _held_intact(path, before)
    assert git(rec["folder"], "rev-parse", "HEAD") == sha


def test_a_clone_that_cant_be_moved_stays_and_kill_says_why(env, monkeypatch):
    from backend.session.provisioned import ProvisionedCloneWorktree

    path, _sha = _a_clone(env, os.path.join(str(env["tmp"]), "old-dir"))
    before = snapshot(path)
    monkeypatch.setattr(
        holding, "put", lambda *a, **kw: (None, "another disk: it stays")
    )
    wt = ProvisionedCloneWorktree(
        settings=None,
        repoPath=path,
        worktreePath=path,
        sessionName="c1",
        branchName="main",
        isExistingBranch=True,
    )
    with pytest.raises(RuntimeError, match="another disk"):
        wt.Cleanup()
    assert snapshot(path) == before


def test_a_worktree_that_cant_be_moved_keeps_its_folder_and_branch(env, monkeypatch):
    from backend.session.git.worktree import GitWorktree

    path, branch, sha = _a_worktree(env, os.path.join(str(env["tmp"]), "old-dir"))
    before = snapshot(path)
    monkeypatch.setattr(
        holding, "put", lambda *a, **kw: (None, "another disk: it stays")
    )
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=path, sessionName="w1", branchName=branch
    )
    with pytest.raises(RuntimeError, match="another disk"):
        wt.Cleanup()
    assert snapshot(path) == before
    assert git(env["repo"], "rev-parse", branch) == sha


def test_close_keeps_the_folder_where_it_is(env, deep_trace, monkeypatch):
    from backend.web.core import session_teardown as st
    from backend.web.core import sleep as _sleep

    path, _branch, _sha = _a_worktree(env, env["root"])
    before = snapshot(path)
    rec = st.Teardown(title="w1", worktree=path, wipe=False)
    monkeypatch.setattr(st, "_namesake", lambda r: False)
    monkeypatch.setattr(st, "_capture_panes", lambda r: None)
    monkeypatch.setattr(st, "_tmux_live", lambda n: False)
    monkeypatch.setattr(st, "_reap_marked", lambda r, w: None)
    monkeypatch.setattr(_sleep, "_pane_tree", lambda n: [])
    st._step_agent(rec, _srv([env["root"]]))
    assert _deleted_in_place(deep_trace, path) == []
    assert snapshot(path) == before
    assert holding.held() == []


@pytest.mark.parametrize("which", WHERE)
def test_a_launch_onto_a_folder_at_its_path_moves_that_folder(env, deep_trace, which):
    """Setup finds a folder at the new session's path (an old checkout, a
    person's folder): it is moved to the holding folder, never deleted."""
    from backend.session.git.worktree import GitWorktree

    where = _where(env, which)
    path = os.path.join(where, "w9")
    write(os.path.join(path, "mine.txt"), "a person's file\n")
    before = snapshot(path)
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=path, sessionName="w9", branchName="u/w9"
    )
    wt.Setup()
    assert _deleted_in_place(deep_trace, path) == []
    rec = holding.find(path)
    assert rec and snapshot(rec["folder"]) == before
    assert os.path.isfile(os.path.join(path, "README"))  # the new checkout


def test_cleanup_worktrees_moves_each_and_pins_each_tip(env, deep_trace, monkeypatch):
    from backend.session.git import worktree as wt_mod
    from backend.session.git.worktree_ops import cleanup_worktrees

    root = os.path.join(str(env["tmp"]), "wts")
    a, ba, sa = _a_worktree(env, root, "a")
    b, bb, sb = _a_worktree(env, root, "b")
    snaps = {a: snapshot(a), b: snapshot(b)}
    monkeypatch.setattr(wt_mod, "get_worktree_directory", lambda: root)
    cleanup_worktrees(env["repo"])
    for p in (a, b):
        assert _deleted_in_place(deep_trace, p) == []
        _held_intact(p, snaps[p])
    for br, sha in ((ba, sa), (bb, sb)):
        assert not git(env["repo"], "branch", "--list", br)
        assert _refs_holding(env["repo"], sha)


def test_disk_cleanup_moves_a_temp_clone_from_the_button_and_the_pass(
    env, deep_trace, monkeypatch
):
    """A temp clone judged safe (nothing ignored, nothing hidden, all
    pushed) is MOVED by Disk cleanup, from the button and from the
    background pass: Put back brings it back."""
    from backend.web.core import disk_ledger as dl
    from backend.web.core import worktree_gc_driver as wgd

    tmp = os.path.join(str(env["tmp"]), "TMPDIR")
    bare = os.path.join(str(env["tmp"]), "origin.git")
    git(env["tmp"], "init", "-q", "--bare", "-b", "main", bare)
    git(env["repo"], "push", "-q", bare, "main")
    clones = []
    for name in ("by-button", "by-pass"):
        c = os.path.join(tmp, name)
        os.makedirs(tmp, exist_ok=True)
        git(env["tmp"], "clone", "-q", bare, c)
        clones.append(c)
    snaps = {c: snapshot(c) for c in clones}
    monkeypatch.setattr(
        dl, "ROOTS", {"claude": [], "tmp": [tmp], "runs": [], "gitnexus_registry": ""}
    )
    later = time.time() + 15 * 86400
    items = {
        gc.norm(i["path"]): i
        for i in dl.classify_all(
            dl.discover(), usage(env), dl.Procs([]), after_days=14, now=later
        )
    }
    by_button = items[gc.norm(clones[0])]
    assert by_button["safe"], by_button
    assert dl.remove(by_button) == ""
    by_pass = items[gc.norm(clones[1])]
    monkeypatch.setattr(wgd, "build_usage", lambda srv, after_days: usage(env))
    monkeypatch.setattr(dl, "refresh_one", lambda it, u, d: dict(it))
    res = wgd._collect_ledger(None, [by_pass], {"after_days": 14}, 5)
    assert [gc.norm(r["path"]) for r in res["removed"]] == [gc.norm(clones[1])], res
    for c in clones:
        assert _deleted_in_place(deep_trace, c) == []
        rec = _held_intact(c, snaps[c])
        holding.put_back(rec["id"])
        assert snapshot(c) == snaps[c]


@pytest.mark.parametrize("hidden", ["ignored", "skip-worktree"])
def test_a_temp_clone_with_a_file_git_status_doesnt_show_is_not_safe(
    env, monkeypatch, hidden
):
    from backend.web.core import disk_ledger as dl

    tmp = os.path.join(str(env["tmp"]), "TMPDIR")
    bare = os.path.join(str(env["tmp"]), "origin.git")
    git(env["tmp"], "init", "-q", "--bare", "-b", "main", bare)
    git(env["repo"], "push", "-q", bare, "main")
    c = os.path.join(tmp, "c")
    os.makedirs(tmp)
    git(env["tmp"], "clone", "-q", bare, c)
    if hidden == "ignored":
        with open(os.path.join(c, ".git", "info", "exclude"), "a") as f:
            f.write("*.local\n")
        write(os.path.join(c, "keys.local"), "the only copy\n")
    else:
        git(c, "update-index", "--skip-worktree", "README")
        write(os.path.join(c, "README"), "an edit git hides\n")
    assert git(c, "status", "--porcelain") == ""
    monkeypatch.setattr(
        dl, "ROOTS", {"claude": [], "tmp": [tmp], "runs": [], "gitnexus_registry": ""}
    )
    item = dl.classify_all(
        [r for r in dl.discover() if gc.norm(r["path"]) == gc.norm(c)],
        usage(env),
        dl.Procs([]),
        after_days=14,
        now=time.time() + 15 * 86400,
    )[0]
    assert not item["safe"], item


def test_the_workspaces_sweep_moves(env, deep_trace, monkeypatch):
    from backend.web.core import workspaces as ws

    path, _b, _s = _a_worktree(env, env["root"], "sw")
    before = snapshot(path)
    srv = _srv([env["root"]])
    monkeypatch.setattr(ws, "_server", lambda: srv)
    monkeypatch.setattr(ws, "_close_cursor_window", lambda p: None)
    monkeypatch.setattr(ws, "_remove_trust_entry", lambda p: None)
    assert ws._remove_worktree_path(path, env["repo"])
    assert _deleted_in_place(deep_trace, path) == []
    rec = _held_intact(path, before)
    # Left over says where it was put away from.
    assert holding.WHY[rec["kind"]] == "Put away from Recently closed"


def test_the_door_moves_anything_and_deletes_only_what_it_proves_its_own(
    env, deep_trace
):
    """``removals.remove`` (judge 10): a worktree, a plain folder and a file
    are all MOVED, whoever asks; nothing in the holding folder is deleted,
    whoever says they pressed (judge 12: Move to Trash moves it); in place only with proof that this call made it and nothing has
    touched it since (``removals.mkdtemp``, ``removals.made``)."""
    path, _b, _s = _a_worktree(env, os.path.join(str(env["tmp"]), "x"), "mine")
    before = snapshot(path)
    assert removals.remove(path, "a test") == ""
    rec = _held_intact(path, before)
    assert removals.remove(rec["folder"], "a test") == removals.ONLY_EMPTY
    assert (
        removals.remove(rec["folder"], "a test", pressed_by_person=True)
        == removals.ONLY_EMPTY
    )
    assert os.path.isdir(rec["folder"])
    plain = os.path.join(str(env["tmp"]), "notes")
    write(os.path.join(plain, "report.md"), "for you\n")
    lone = os.path.join(str(env["tmp"]), "data.csv")
    write(lone, "a,b\n")
    for p in (plain, lone):
        assert removals.remove(p, "a test", kind="cleared") == ""
        held = holding.find(p)
        assert held and os.path.exists(held["folder"]), p
    assert _deleted_in_place(deep_trace, plain) == []
    # A private folder this call made: deleted in place, whatever it holds.
    d, proof = removals.mkdtemp(prefix="mf-test-", dir=str(env["tmp"]))
    write(os.path.join(d, "index"), "scratch\n")
    assert removals.remove(d, "a test", proof=proof) == ""
    assert not os.path.exists(d) and holding.find(d) is None
    # A file this call wrote, then touched by someone else: moved, not deleted.
    tmp = os.path.join(str(env["tmp"]), "ours.tmp")
    write(tmp, "ours\n")
    proof = removals.made(tmp)
    time.sleep(0.01)
    write(tmp, "someone else's now\n")
    assert removals.remove(tmp, "a test", proof=proof) == ""
    held = holding.find(tmp)
    assert held and open(held["folder"]).read() == "someone else's now\n"
    # A proof of one path is no proof of another.
    other = os.path.join(str(env["tmp"]), "other.tmp")
    write(other, "x\n")
    assert removals.remove(other, "a test", proof=proof) == ""
    assert holding.find(other)


#: The only functions that delete in place with a proof (each made the path
#: in the same call; :class:`removals.Made` says what was proven).
PROVEN = {
    ("backend/web/core/holding.py", "keep_worktree"),
    # its own private folder a gone worktree's note is pointed into (judge 13)
    ("backend/web/core/holding.py", "_forget_note"),
    # its own copy of a note's index, written as a tree (judge 15, X2)
    ("backend/web/core/holding.py", "_pin_staged"),
    # its own private index for comparing a tree with its keep (judge 18, A2-1)
    ("backend/web/core/holding.py", "put_back_kept"),
    ("backend/web/core/os_trash.py", "_move_fd"),
    ("backend/session/git/worktree_ops.py", "_rollback_partial_worktree"),
    ("backend/session/provisioned.py", "_clone_and_branch"),
    ("backend/web/core/finished_tidy.py", "_place_new"),
    ("backend/web/core/work_pin.py", "snapshot"),
    ("backend/web/core/worktree_gc.py", "_scratch_index"),
}


def test_only_named_callers_delete_with_a_proof():
    said = set()

    def visit(node, rel, fn):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(ch, rel, ch.name)
                continue
            f = getattr(ch, "func", None)
            if (
                isinstance(ch, ast.Call)
                and isinstance(f, ast.Attribute)
                and isinstance(f.value, ast.Name)
                and f.value.id == "removals"
                and f.attr == "remove"
                and any(k.arg in ("proof", "scratch") for k in ch.keywords)
            ):
                said.add((rel, fn))
            visit(ch, rel, fn)

    for p in (ROOT / "backend").rglob("*.py"):
        if p.name == "removals.py":
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        visit(tree, str(p.relative_to(ROOT)), "")
    assert said == PROVEN, sorted(said ^ PROVEN)


# ------------------------------------------------------------ the lock


def _detached_busy(env, name):
    entry, path = closed(env, name)
    git(path, "checkout", "-q", "--detach")
    loose = commit(path, "loose.txt", "a commit no branch has\n")
    write(os.path.join(path, "staged.txt"), "staged, never committed\n")
    git(path, "add", "staged.txt")
    return path, loose


def test_put_back_and_empty_hammered_on_one_id_lose_nothing(env, monkeypatch):
    """200 rounds of Put back and Empty pressed at the same moment on the
    same held folder (git's commands jittered to shake the order): each
    round exactly one of them acts. Put back first: the folder is back
    whole, its git too (HEAD, the staged file, its lone commit held).
    Move to Trash first (judge 12): the folder is in the Trash whole, its
    pin stays (listed under Commits kept), and nothing else changed."""
    real = holding._git
    rnd = random.Random(9)

    def jitter(cwd, *args):
        time.sleep(rnd.random() * 0.002)
        return real(cwd, *args)

    monkeypatch.setattr(holding, "_git", jitter)
    path, loose = _detached_busy(env, "w1")
    before = snapshot(path)
    wins = {"back": 0, "empty": 0}
    for i in range(200):
        rec, err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
        assert rec and not err, (i, err)
        hid, folder = rec["id"], rec["folder"]
        out = {}
        gate = threading.Barrier(2)

        pause = [rnd.random() * 0.004, rnd.random() * 0.004]

        def back():
            gate.wait()
            time.sleep(pause[0])
            try:
                out["back"] = holding.put_back(hid)
            except ValueError as exc:
                out["back_err"] = str(exc)

        def empty():
            gate.wait()
            time.sleep(pause[1])
            out["empty"] = holding.empty(hid)

        ts = [threading.Thread(target=back), threading.Thread(target=empty)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(30)
        assert ("back" in out) != (out["empty"][1] == ""), (i, out)
        listing = git(env["repo"], "worktree", "list", "--porcelain")
        if "back" in out:
            wins["back"] += 1
            assert out["empty"] == (0, holding.K_GONE), (i, out)
            assert snapshot(path) == before, i
            assert git(path, "rev-parse", "HEAD") == loose
            assert "staged.txt" in git(path, "diff", "--cached", "--name-only")
            assert _refs_holding(env["repo"], loose), i
            assert "worktree " + path in listing
        else:
            wins["empty"] += 1
            assert out["back_err"] == holding.K_GONE, (i, out)
            assert not os.path.exists(path) and not os.path.exists(folder)
            assert "worktree " + path not in listing, (i, listing)
            assert git(env["repo"], "rev-parse", holding.PIN_PREFIX + hid) == loose
            assert holding.PIN_PREFIX + hid in {p["ref"] for p in holding.kept_pins()}
            path, loose = _detached_busy(env, "w%d" % (i + 2))
            before = snapshot(path)
        assert holding.held() == [], i
    assert wins["back"] and wins["empty"], wins


def test_empty_never_acts_on_a_folder_that_is_not_there(env):
    path, _loose = _detached_busy(env, "w1")
    rec, _err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    os.rename(rec["folder"], rec["folder"] + "-away")  # gone, by hand
    calls = []
    real = removals.git
    try:
        removals.git = lambda *a, **kw: calls.append(a) or real(*a, **kw)
        assert holding.empty(rec["id"]) == (0, holding.K_GONE)
    finally:
        removals.git = real
    assert calls == []
    assert git(env["repo"], "for-each-ref", holding.PIN_PREFIX + rec["id"])


# ------------------------------------------------- what only it holds


def test_a_commit_only_the_held_folder_has_stays_pinned_after_the_trash(env):
    """Judge 12: Move to Trash counts nothing and deletes nothing. A commit
    only the held folder's pin has stays pinned, listed under Commits kept;
    Drop says what it takes and deletes the ref only (the object stays
    until git's own gc)."""
    entry, path = closed(env, "w1")
    work = commit(path, "more.txt", "a second commit\n")
    rec, _err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    git(env["repo"], "update-ref", "-d", "refs/heads/u/w1")  # the branch goes
    assert holding.empty(rec["id"], seen=0)[1] == ""
    assert not os.path.exists(rec["folder"])
    row = next(p for p in holding.kept_pins() if p["sha"] == work)
    assert row["ref"] == holding.PIN_PREFIX + rec["id"]
    assert row["only"] == 2 and "only this pin holds" in row["words"]
    assert "git deletes them at its own next clean-up" in row["words"]
    assert holding.drop_kept_pin(row["ref"], seen=row["only"]) == ""
    assert not git(env["repo"], "for-each-ref", "--contains", work)
    assert git(env["repo"], "cat-file", "-t", work) == "commit"  # still there


def test_a_branch_whose_tip_only_the_held_folder_has_goes_only_once_pinned(env):
    """The folder's HEAD is not its branch's tip (detached on an older
    commit): before ``branch -D`` the held folder pins the tip too, and
    Empty takes that pin with the rest."""
    from backend.session.git.worktree import GitWorktree

    path, branch, tip = _a_worktree(env, os.path.join(str(env["tmp"]), "d"))
    git(path, "checkout", "-q", "--detach", "HEAD~1")
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=path, sessionName="w1", branchName=branch
    )
    wt.Cleanup()
    assert not git(env["repo"], "branch", "--list", branch)
    pins = _refs_holding(env["repo"], tip)
    assert pins and all(p.startswith(holding.PIN_PREFIX) for p in pins), pins
    rec = holding.find(path)
    assert holding.empty(rec["id"])[1] == ""
    # The pins stay after the Trash, each listed under Commits kept.
    assert _refs_holding(env["repo"], tip) == pins
    assert set(pins) <= {p["ref"] for p in holding.kept_pins()}


# ------------------------------------------------------- nested


def _with_nested(env):
    entry, path = closed(env, "w1")
    inner = os.path.join(path, ".claude", "worktrees", "inner")
    git(path, "worktree", "add", "-q", "-b", "u/inner", inner)
    on_branch = commit(inner, "inner.txt", "the agent's work\n")
    write(os.path.join(inner, "staged.txt"), "staged in the inner worktree\n")
    git(inner, "add", "staged.txt")
    return path, inner, on_branch


def test_a_nested_worktree_goes_along_and_comes_back_on_its_branch(env):
    path, inner, sha = _with_nested(env)
    before = snapshot(path)
    rec, err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    assert rec and not err, err
    held_inner = os.path.join(rec["folder"], ".claude", "worktrees", "inner")
    listing = git(env["repo"], "worktree", "list", "--porcelain")
    assert "worktree " + held_inner in listing and "prunable" not in listing
    git(env["repo"], "worktree", "prune")
    assert any(p.endswith("-n1") for p in _refs_holding(env["repo"], sha))
    # Its branch is free meanwhile (HEAD detached on the same commit).
    assert not git(held_inner, "symbolic-ref", "-q", "HEAD", check=False)
    holding.put_back(rec["id"])
    assert snapshot(path) == before
    listing = git(env["repo"], "worktree", "list", "--porcelain")
    assert "worktree " + inner in listing and "prunable" not in listing, listing
    assert git(inner, "symbolic-ref", "HEAD") == "refs/heads/u/inner"
    assert "staged.txt" in git(inner, "diff", "--cached", "--name-only")
    assert not git(env["repo"], "for-each-ref", holding.PIN_PREFIX)


def test_the_trash_keeps_git_s_notes_so_put_back_from_it_works(env):
    """Judge 12: git's notes of the held worktree and of one nested in it
    stay when they go to the Trash; the Trash's Put Back (one rename back
    into the holding folder) gives working checkouts, the staged file
    staged, and the row is back."""
    path, inner, sha = _with_nested(env)
    rec, _err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    held_inner = os.path.join(rec["folder"], ".claude", "worktrees", "inner")
    assert holding.empty(rec["id"])[1] == ""
    listing = git(env["repo"], "worktree", "list", "--porcelain")
    assert "worktree " + rec["folder"] in listing, listing
    assert "worktree " + held_inner in listing, listing
    trash = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files", "w1")
    assert removals.move(trash, rec["folder"], "the Trash's Put Back") == ""
    assert git(held_inner, "rev-parse", "HEAD") == sha
    assert "staged.txt" in git(held_inner, "diff", "--cached", "--name-only")
    assert git(rec["folder"], "status", "--porcelain") == "?? .claude/"
    assert [i["id"] for i in holding.summary()["items"]] == [rec["id"]]
    assert holding.put_back(rec["id"])[0] == path
    assert git(inner, "symbolic-ref", "HEAD") == "refs/heads/u/inner"


def test_a_submodule_of_a_held_worktree_works_after_put_back(env, monkeypatch):
    # Held one level deeper than the worktrees: git's relative gitdir note
    # resolves there only once it is rewritten (same depth, it would anyway).
    deeper = os.path.join(holding.root(), "one-level-deeper")
    monkeypatch.setattr(holding, "root", lambda: deeper)
    sub = os.path.join(str(env["tmp"]), "sub-origin")
    git(env["tmp"], "init", "-q", "-b", "main", sub)
    commit(sub, "lib.txt", "a library\n")
    git(
        env["repo"],
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        sub,
        "lib",
    )
    git(env["repo"], "commit", "-qm", "add lib")
    entry, path = closed(env, "w1")
    git(path, "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init")
    lib = os.path.join(path, "lib")
    write(os.path.join(lib, "edit.txt"), "an edit in the submodule\n")
    git(lib, "add", "edit.txt")
    before = snapshot(path)
    rec, err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    assert rec and not err, err
    held_lib = os.path.join(rec["folder"], "lib")
    assert "edit.txt" in git(held_lib, "diff", "--cached", "--name-only")
    holding.put_back(rec["id"])
    assert snapshot(path) == before
    assert "edit.txt" in git(lib, "diff", "--cached", "--name-only")
    assert (
        git(lib, "rev-parse", "--show-toplevel") == os.path.realpath(lib)
        or git(lib, "rev-parse", "--show-toplevel") == lib
    )


def test_a_kept_file_never_lands_over_one_written_in_the_gap(
    env, monkeypatch, tmp_path
):
    """Settle's (and a Reopen's) write-back of kept files looks first, then
    copies: a file the person writes at that path in between stays, and
    the kept one waits where it is."""
    from backend.web.core import finished_tidy as ft

    kept = tmp_path / "kept"
    write(str(kept / "ignored" / ".env.local"), "TOKEN=kept\n")
    folder = tmp_path / "folder"
    folder.mkdir()
    real = os.makedirs

    def person_writes_meanwhile(p, *a, **kw):
        real(p, *a, **kw)
        dst = folder / ".env.local"
        if not dst.exists():
            dst.write_text("TOKEN=written-just-now\n")

    monkeypatch.setattr(os, "makedirs", person_writes_meanwhile)
    left = ft._put_back_files(str(kept), str(folder))
    assert (folder / ".env.local").read_text() == "TOKEN=written-just-now\n"
    assert left == [".env.local"]
    assert (kept / "ignored" / ".env.local").read_text() == "TOKEN=kept\n"
    assert sorted(os.listdir(folder)) == [".env.local"]  # no temp copy left


def test_a_put_back_pressed_while_empty_runs_waits_for_it(env, monkeypatch):
    """Move to Trash has looked (its folder is there) and is moving it when
    a Put back of the same row arrives from another request: the Put back
    waits for its turn, and finds the folder gone; it never moves the
    folder back between the look and the move."""
    from backend.web.core import os_trash

    path, loose = _detached_busy(env, "w1")
    rec, _err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    real = os_trash.move
    out = {}

    def measuring(p, *a, **kw):
        def back():
            try:
                out["back"] = holding.put_back(rec["id"])
            except ValueError as exc:
                out["back_err"] = str(exc)

        t = threading.Thread(target=back, daemon=True)
        t.start()
        t.join(2)  # a Put back that waits for its turn is fine
        # They take turns (one lock): while Empty runs, nothing came back.
        out["came_back_during_empty"] = os.path.lexists(path)
        return real(p, *a, **kw)

    monkeypatch.setattr(os_trash, "move", measuring)
    n, err = holding.empty(rec["id"])
    assert out["came_back_during_empty"] is False, out
    time.sleep(0.5)
    if err:
        assert os.path.isdir(path) and _refs_holding(env["repo"], loose), (err, out)
    else:
        deadline = time.time() + 5
        while "back" not in out and "back_err" not in out and time.time() < deadline:
            time.sleep(0.05)
        assert out.get("back_err") == holding.K_GONE, out
        assert not os.path.exists(path)
        assert git(env["repo"], "rev-parse", holding.PIN_PREFIX + rec["id"]) == loose


@pytest.mark.parametrize("touched", ["", "notes.md", "ignored"])
def test_a_failed_starts_rollback_deletes_only_its_own_untouched_checkout(
    tmp_path, touched, monkeypatch
):
    """A start that fails right after ``worktree add`` takes back what that
    step made: the checkout, untouched, goes and the repo is as it was. A
    checkout with anything more in it (a new file, an ignored one) is moved
    to the holding folder whole, and its branch stays."""
    from backend.session.git.worktree import GitWorktree

    repo = tmp_path / "r"
    repo.mkdir()
    for a in (
        ["init", "-q", "-b", "main"],
        ["config", "user.email", "t@example.invalid"],
        ["config", "user.name", "t"],
    ):
        subprocess.run(["git", "-C", str(repo), *a], check=True)
    (repo / ".gitignore").write_text("*.log\n")
    (repo / "README.md").write_text("x\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "x"], check=True)
    wt = GitWorktree(
        repoPath=str(repo),
        worktreePath=str(tmp_path / "wt" / "session_x"),
        sessionName="x",
        branchName="session/x",
    )
    orig = wt.run_git_command

    def interrupting(path, *args):
        out = orig(path, *args)
        if args[:2] == ("worktree", "add"):
            if touched == "notes.md":
                Path(wt.worktreePath, "notes.md").write_text("mine\n")
            elif touched == "ignored":
                Path(wt.worktreePath, "run.log").write_text("mine\n")
            raise KeyboardInterrupt()
        return out

    monkeypatch.setattr(wt, "run_git_command", interrupting)
    with pytest.raises(KeyboardInterrupt):
        wt.setup_new_worktree()
    assert not Path(wt.worktreePath).exists()
    rec = holding.find(wt.worktreePath)
    has_branch = (
        subprocess.run(
            ["git", "-C", str(repo), "show-ref", "--verify", "refs/heads/session/x"],
            capture_output=True,
        ).returncode
        == 0
    )
    if not touched:
        assert rec is None
        assert not has_branch
        listed = subprocess.run(
            ["git", "-C", str(repo), "worktree", "list"], capture_output=True, text=True
        ).stdout
        assert "session_x" not in listed
    else:
        assert rec is not None, "the checkout with work in it was deleted"
        name = "notes.md" if touched == "notes.md" else "run.log"
        assert Path(rec["folder"], name).read_text() == "mine\n"
        assert has_branch
