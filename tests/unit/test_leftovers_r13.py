"""The owner's ruling after judge 13, on real repositories, a real git gc
and real renames. Each test has its own MindFlock home and its own Trash
folder (``MINDFLOCK_TRASH_DIR``, tests/conftest.py): never the owner's.

* V1 — git's note of a held worktree (``.git/worktrees/<id>``: index,
  HEAD, refs/worktree, submodule repositories) is locked from Put until its
  record goes; what it names is pinned at Move to Trash and again when the
  record goes; then the note goes, or stays as its own row when it holds
  submodule repositories.
* V2 — Delete ends the session's shell before its folder moves; a shell
  that won't end keeps the folder where it is.
* V3 — a clone's resume pins its branch's tip first and never moves the
  branch over a commit its HEAD doesn't have.
* V4 — a record is honoured only when its folder is its own, in the
  holding folder.

The three faults the judges found by premise (judge 10's test 4, judge
11's tests 2 and 7) are proven gone here through the person's own git gc
three months on, AND after the Trash was emptied (the record gone), with
``--prune=now`` so an unreachable object can't survive as a loose one; the
control shows the same aged gc does prune a note nobody locked.
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import subprocess
import time

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401
from tests import short_tmp


def _worktree(env, name, branch=""):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch or "u/" + name, path)
    return path


def _admin(repo, name):
    return os.path.join(repo, ".git", "worktrees", name)


def _aged_gc(repo):
    """Three months on: every note's files are 100 days old, then the
    person's own ``git gc`` (gc.worktreePruneExpire = 3 months) with
    ``--prune=now``, so nothing unreachable is left even as a loose object."""
    old = time.time() - 100 * 86400
    top_dir = os.path.join(repo, ".git", "worktrees")
    for top, dirs, files in os.walk(top_dir):
        for n in dirs + files:
            os.utime(os.path.join(top, n), (old, old), follow_symlinks=False)
        os.utime(top, (old, old))
    # Stricter than the person's gc: no reflog (the main repository's or
    # a note's) is left to hold a commit, so only a ref or a note can.
    git(repo, "reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all")
    git(repo, "gc", "--quiet", "--prune=now")


def _has(git_dir, sha):
    return (
        subprocess.run(
            # --work-tree: a submodule's repository names its checkout,
            # which is gone (in the Trash, or emptied).
            [
                "git",
                "--git-dir",
                git_dir,
                "--work-tree",
                os.path.dirname(git_dir),
                "cat-file",
                "-e",
                sha + "^{commit}",
            ],
            capture_output=True,
        ).returncode
        == 0
    )


def _prunable(repo):
    out = git(repo, "worktree", "list", "--porcelain")
    return [ln for ln in out.splitlines() if ln.startswith("prunable")]


def _empty_the_trash(hid):
    """The person empties their Trash (the test's own Trash folder), and,
    seeing the row "No longer in the Trash", presses Forget it: the record
    goes only then (judge 14, W1)."""
    rec = holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))
    trash = os.environ["MINDFLOCK_TRASH_DIR"]
    assert rec and rec["trash_path"].startswith(trash), rec
    shutil.rmtree(rec["trash_path"])
    rows = [r for r in holding.summary()["lost"] if r["id"] == hid]
    assert rows, "the emptied folder is a row"
    assert holding.forget(hid, rows[0]["name"]) == ""


# --- the control ---------------------------------------------------------------


def test_control_the_aged_gc_prunes_a_note_nobody_locked(env):
    """Without MindFlock: a worktree whose folder went (renamed away, as a
    Trash does) loses its note, its per-worktree ref and the commit only
    that ref held to the same aged gc the tests below survive."""
    repo = env["repo"]
    w = _worktree(env, "w-ctl")
    keep = commit(w, "k.txt", "only a per-worktree ref has this\n")
    git(w, "update-ref", "refs/worktree/keep", keep)
    git(w, "reset", "-q", "--hard", "HEAD~1")
    os.rename(w, os.path.join(str(env["tmp"]), "elsewhere"))
    assert _prunable(repo)
    _aged_gc(repo)
    assert not os.path.isdir(_admin(repo, "w-ctl"))
    assert not _has(os.path.join(repo, ".git"), keep)


# --- V1 (a): locked from Put until the record goes --------------------------------


def test_put_locks_the_note_and_put_back_unlocks_it(env):
    repo = env["repo"]
    w = _worktree(env, "w-lock")
    rec, err = holding.put(w, "t", repo=repo)
    assert rec and not err, err
    locked = os.path.join(_admin(repo, "w-lock"), "locked")
    assert open(locked).read().strip() == holding.LOCK_REASON
    assert holding.read(rec["id"])["git_notes"][0]["locked"] is True
    holding.put_back(rec["id"])
    assert not os.path.exists(locked)
    assert git(repo, "worktree", "list", "--porcelain").count("locked") == 0


def test_a_persons_own_lock_is_never_taken_off(env):
    """MindFlock unlocks only its own lock: one the person set (another
    reason) stays through Put back and through the record going."""
    repo = env["repo"]
    w = _worktree(env, "w-theirs")
    rec, _ = holding.put(w, "t", repo=repo)
    admin = _admin(repo, "w-theirs")
    with open(os.path.join(admin, "locked"), "w") as f:
        f.write("on a USB disk\n")
    holding.put_back(rec["id"])
    assert open(os.path.join(admin, "locked")).read().strip() == "on a USB disk"


def test_an_older_records_note_is_locked_at_move_to_trash(env):
    """A record put away before judge 13 names no notes and its note is
    not locked: Move to Trash reads them from the folder and locks them."""
    repo = env["repo"]
    w = _worktree(env, "w-old")
    rec, _ = holding.put(w, "t", repo=repo)
    note = holding.read(rec["id"])["git_notes"][0]
    holding._unlock_note(note)
    old = holding.read(rec["id"])
    old.pop("git_notes")
    holding._write(os.path.dirname(rec["folder"]), old)
    assert not os.path.exists(os.path.join(note["admin"], "locked"))
    assert holding.empty(rec["id"])[1] == ""
    assert open(os.path.join(note["admin"], "locked")).read().strip() == (
        holding.LOCK_REASON
    )
    assert _prunable(repo) == []


def test_move_all_of_sixty_leaves_nothing_prunable(env):
    repo = env["repo"]
    ids = []
    for i in range(60):
        w = _worktree(env, "w%02d" % i)
        commit(w, "f.txt", "work %d\n" % i)
        rec, err = holding.put(w, "t", repo=repo)
        assert rec and not err, err
        ids.append(rec["id"])
    t0 = time.monotonic()
    res = holding.empty_many(ids)
    took = time.monotonic() - t0
    assert not res["kept"] and len(res["emptied"]) == 60, res["kept"]
    assert _prunable(repo) == []  # every note locked while in the Trash
    _aged_gc(repo)
    assert len(os.listdir(os.path.join(repo, ".git", "worktrees"))) == 60
    for hid in ids:
        _empty_the_trash(hid)
    # The records went: each note pinned and unlocked, left to git (judge 15,
    # X2): its own aged gc takes them all.
    assert not [
        n
        for n in os.listdir(os.path.join(repo, ".git", "worktrees"))
        if os.path.exists(os.path.join(repo, ".git", "worktrees", n, "locked"))
    ]
    _aged_gc(repo)
    assert _prunable(repo) == []
    assert not os.path.isdir(os.path.join(repo, ".git", "worktrees")) or not (
        os.listdir(os.path.join(repo, ".git", "worktrees"))
    )
    assert took < 30, took


# --- V1 (b) and the by-premise faults, proven gone ------------------------------


def test_judge10_t4_a_late_commit_outlives_the_emptied_trash_and_the_gc(env):
    """Judge 10's test 4 by premise: a commit made in the held folder after
    the Put (an agent finishing as Delete moved it) is pinned at Move to
    Trash from HEAD as it is then, and that pin outlives the Trash being
    emptied and an aged gc with --prune=now."""
    repo = env["repo"]
    w = _worktree(env, "w-late")
    commit(w, "a.txt", "work\n")
    rec, _ = holding.put(w, "t", repo=repo)
    late = commit(rec["folder"], "late.txt", "the agent's last commit\n")
    assert holding.empty(rec["id"])[1] == ""
    kept = {p["sha"]: p for p in holding.kept_pins()}
    assert late in kept and kept[late]["from"] == "trashed"
    _aged_gc(repo)
    _empty_the_trash(rec["id"])
    assert holding.read(rec["id"]) is None
    _aged_gc(repo)
    assert _has(os.path.join(repo, ".git"), late)
    assert git(repo, "for-each-ref", "--contains", late, "--format=%(refname)")
    assert late in {p["sha"] for p in holding.kept_pins()}


def test_a_commit_made_in_the_trash_is_pinned_when_the_record_goes(env):
    """The folder is a working checkout in the Trash too (its note is
    locked): a commit made there is pinned again when the record goes."""
    repo = env["repo"]
    w = _worktree(env, "w-intrash")
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    where = holding._read_file(os.path.join(holding.root(), rec["id"], holding.RECORD))[
        "trash_path"
    ]
    there = commit(where, "t.txt", "made in the Trash\n")
    _empty_the_trash(rec["id"])
    _aged_gc(repo)
    assert _has(os.path.join(repo, ".git"), there)
    assert there in {p["sha"] for p in holding.kept_pins()}


def test_the_scan_sees_what_moves_a_branch():
    from tests.unit import test_one_delete as one

    assert one._git_kind(["branch", "-f", "b", "x"]) == "git branch -f/-M"
    assert one._git_kind(["branch", "-M", "a", "b"]) == "git branch -f/-M"
    assert one._git_kind(["update-ref", "refs/heads/b", "x"]) == (
        "git update-ref refs/heads"
    )
    assert one._git_kind(["reset", "--soft", "HEAD~1"], True) == (
        "git reset (moves a branch)"
    )
    assert not one._git_kind(["reset", "-q", "--", "a.py"], True)
    assert not one._git_kind(["branch", "b"])


def test_judge11_t7_a_per_worktree_ref_outlives_the_emptied_trash_and_the_gc(env):
    repo = env["repo"]
    w = _worktree(env, "w-wt")
    keep = commit(w, "k.txt", "only a per-worktree ref has this\n")
    git(w, "update-ref", "refs/worktree/keep", keep)
    git(w, "reset", "-q", "--hard", "HEAD~1")
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    pins = [p for p in holding.kept_pins() if p["sha"] == keep]
    assert pins and pins[0]["ref"].endswith("/worktree/keep"), pins
    _aged_gc(repo)
    assert os.path.isdir(_admin(repo, "w-wt"))  # locked: never pruned
    _empty_the_trash(rec["id"])
    # Forgotten: unlocked, left to git's own prune (judge 15, X2).
    assert not os.path.exists(os.path.join(_admin(repo, "w-wt"), "locked"))
    _aged_gc(repo)
    assert not os.path.isdir(_admin(repo, "w-wt")) and _prunable(repo) == []
    assert _has(os.path.join(repo, ".git"), keep)


def _with_a_submodule(env, name):
    repo = env["repo"]
    lib = os.path.join(str(env["tmp"]), "lib-" + name)
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "lib.txt", "library\n")
    git(
        repo,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        lib,
        "lib-" + name,
    )
    git(repo, "commit", "-q", "-m", "add lib")
    w = _worktree(env, name)
    git(w, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q")
    sub = os.path.join(w, "lib-" + name)
    sub_git = git(sub, "rev-parse", "--path-format=absolute", "--git-dir")
    git(sub, "checkout", "-q", "-b", "fix")
    fix = commit(sub, "fix.txt", "a fix only this branch has\n")
    git(sub, "checkout", "-q", "--detach", "HEAD~1")
    return w, sub_git, fix


def test_judge11_t2_a_submodules_branch_outlives_the_emptied_trash_and_the_gc(env):
    """Judge 11's test 2 by premise: the note holds the submodule's whole
    repository (modules/). When the record goes it stays locked and is its
    own row; an aged gc leaves it; Drop asks for its name, then removes it."""
    repo = env["repo"]
    w, sub_git, fix = _with_a_submodule(env, "w-sub")
    admin = _admin(repo, "w-sub")
    assert sub_git.startswith(admin + os.sep)
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    _aged_gc(repo)
    _empty_the_trash(rec["id"])
    rows = holding.summary()["kept_notes"]
    assert [r["admin"] for r in rows] == [admin]
    assert rows[0]["words"].startswith("History of w-sub's submodules, ")
    assert open(os.path.join(admin, "locked")).read().strip() == holding.LOCK_REASON
    assert _prunable(repo) == []
    _aged_gc(repo)
    assert _has(sub_git, fix)
    # Drop: only with the name the dialog named.
    assert holding.drop_kept_note(admin, "something else") == holding.K_NO_NOTE
    assert os.path.isdir(admin)
    assert holding.drop_kept_note(admin, "w-sub") == ""
    assert not os.path.isdir(admin) and _prunable(repo) == []
    assert holding.summary()["kept_notes"] == []


def test_a_note_is_never_forgotten_while_a_folder_is_at_its_path(env):
    """The removal only ever takes a note whose folder is gone: a folder
    the Trash put back to its path keeps its note."""
    repo = env["repo"]
    w = _worktree(env, "w-there")
    rec, _ = holding.put(w, "t", repo=repo)
    note = holding.read(rec["id"])["git_notes"][0]
    holding._unlock_note(note)
    assert holding._forget_note(note, "a test") is False
    assert os.path.isdir(note["admin"]) and os.path.isdir(rec["folder"])


def test_the_drop_note_route_is_owner_only_and_needs_the_name(env, monkeypatch):
    import asyncio

    from backend.web.routes import cleanup

    async def _yes(request):
        return True

    async def _no(request):
        return False

    monkeypatch.setattr(cleanup, "_owner", _no)
    r = asyncio.run(cleanup.post_leftovers_drop_note(None, {"note": "x", "seen": "y"}))
    assert r.status_code == 403
    monkeypatch.setattr(cleanup, "_owner", _yes)
    r = asyncio.run(cleanup.post_leftovers_drop_note(None, {"note": "x"}))
    assert r.status_code == 400
    r = asyncio.run(cleanup.post_leftovers_drop_note(None, {"note": "x", "seen": "y"}))
    assert r.status_code == 409


# --- V2 ---------------------------------------------------------------------------


def test_a_shell_that_wont_end_keeps_the_folder_where_it_is(env, monkeypatch):
    from backend.web.core import session_teardown as st

    path = _worktree(env, "w-shell")
    killed = []

    class _Srv:
        def _kill_agent_session(self, t):
            killed.append("agent")

        def _kill_shell_session(self, t):
            killed.append("shell")  # ... and it keeps running

        def _workspace_roots(self):
            return [env["root"]]

    rec = st.Teardown(
        title="w-shell",
        worktree=path,
        wipe=True,
        agent_tmux="mf-w-shell",
        shell_tmux="mf-w-shell-shell",
    )
    monkeypatch.setattr(st, "_namesake", lambda r: False)
    monkeypatch.setattr(st, "_capture_panes", lambda r: None)
    monkeypatch.setattr(st, "_reap_marked", lambda r, w, end=False: None)
    from backend.web.core import session_reap

    monkeypatch.setattr(
        session_reap, "shell_programs", lambda n: {"running": [], "detached": []}
    )
    monkeypatch.setattr(st, "_tmux_gone", lambda name: False)
    monkeypatch.setattr(st, "_tmux_live", lambda name: name == rec.shell_tmux)
    from backend.web.core import sleep as _sleep

    monkeypatch.setattr(_sleep, "_pane_tree", lambda name: [])
    with pytest.raises(RuntimeError) as exc:
        st._step_agent(rec, _Srv())
    assert "shell" in str(exc.value) and "still running" in str(exc.value)
    assert killed == ["agent", "shell"]
    assert os.path.isdir(path) and holding.find(path) is None


# --- V3 ---------------------------------------------------------------------------


def _clone_session(env, monkeypatch, name):
    from backend.session import provisioned as pv

    clone = os.path.join(str(env["tmp"]), name)
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    w = pv.ProvisionedCloneWorktree.__new__(pv.ProvisionedCloneWorktree)
    w.worktreePath, w.branchName, w.sessionName = clone, "u/s", name
    w._provision_settings = None
    w.baseCommitSHA = "x"
    monkeypatch.setattr(w, "_no_tree_hooks", lambda d: (), raising=False)
    return clone, w


def test_a_resume_refuses_to_move_a_branch_over_a_commit_head_lacks(env, monkeypatch):
    from backend.session.provisioned import ProvisionError

    clone, w = _clone_session(env, monkeypatch, "s-refuse")
    git(clone, "checkout", "-q", "-b", "u/s")
    write(os.path.join(clone, "f.txt"), "mine\n")
    git(clone, "add", "f.txt")
    git(clone, "commit", "-qm", "mine")
    tip = git(clone, "rev-parse", "HEAD")
    git(clone, "checkout", "-q", "-b", "scratch", "HEAD~1")
    write(os.path.join(clone, "f.txt"), "an edit in the way\n")
    with pytest.raises(ProvisionError) as exc:
        w.Setup()
    assert "left the branch and the checkout as they are" in str(exc.value)
    assert git(clone, "rev-parse", "u/s") == tip
    assert git(clone, "symbolic-ref", "HEAD") == "refs/heads/scratch"
    assert open(os.path.join(clone, "f.txt")).read() == "an edit in the way\n"
    tips = [p for p in holding.kept_pins() if "resume-tip-" in p["ref"]]
    assert [p["sha"] for p in tips] == [tip]


def test_a_resume_may_move_a_branch_its_head_already_contains(env, monkeypatch):
    clone, w = _clone_session(env, monkeypatch, "s-ahead")
    git(clone, "checkout", "-q", "-b", "u/s")
    tip = git(clone, "rev-parse", "HEAD")
    git(clone, "checkout", "-q", "-b", "scratch")
    write(os.path.join(clone, "f.txt"), "one\n")
    git(clone, "add", "f.txt")
    git(clone, "commit", "-qm", "ahead")
    write(os.path.join(clone, "f.txt"), "two, in the way\n")
    w.Setup()
    assert git(clone, "symbolic-ref", "HEAD") == "refs/heads/u/s"
    out = subprocess.run(
        ["git", "-C", clone, "merge-base", "--is-ancestor", tip, "u/s"],
        capture_output=True,
    )
    assert out.returncode == 0  # the old tip is in the branch's history


# --- V4 ---------------------------------------------------------------------------


def _forge(name, rec):
    import json

    d = os.path.join(holding.root(), name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, holding.RECORD), "w") as f:
        json.dump(rec, f)
    return d


def test_a_record_naming_a_folder_not_its_own_is_ignored_and_logged_once(env, caplog):
    repo = env["repo"]
    holding._IGNORED.clear()
    outside = _forge(
        "forged1",
        {"id": "forged1", "folder": repo, "path": repo, "state": "held", "bytes": 1},
    )
    other = _worktree(env, "w-real")
    real, _ = holding.put(other, "t", repo=repo)
    wrong_id = _forge(
        "forged2",
        dict(
            holding.read(real["id"]),
            id="someone-else",
            state="trashed",
            trash_path=os.path.join(str(env["tmp"]), "gone"),
        ),
    )
    # Its folder is its own, in the holding folder: only its id differs.
    mine = os.path.join(holding.root(), "forged3", "x")
    os.makedirs(mine)
    id_only = _forge(
        "forged3",
        {"id": "other", "folder": mine, "path": mine, "state": "held", "bytes": 1},
    )
    before = open(os.path.join(wrong_id, holding.RECORD)).read()
    with caplog.at_level(logging.WARNING, logger="backend.web.core.holding"):
        for _ in range(3):
            ids = [i["id"] for i in holding.summary()["items"]]
            assert ids == [real["id"]]
        assert holding.empty("forged1")[1] != ""
        with pytest.raises(ValueError):
            holding.put_back("forged1")
    said = [r for r in caplog.records if "is ignored" in r.getMessage()]
    assert sorted(r.getMessage().split()[3] for r in said) == [
        "forged1",
        "forged2",
        "forged3",
    ]
    assert holding.empty("forged3")[1] != "" and os.path.isdir(mine)
    assert open(os.path.join(wrong_id, holding.RECORD)).read() == before
    assert os.path.isfile(os.path.join(id_only, holding.RECORD))
    assert os.path.isdir(os.path.join(repo, ".git"))  # never moved
    assert os.path.isfile(os.path.join(outside, holding.RECORD))  # never cleared
    assert os.path.isfile(os.path.join(wrong_id, holding.RECORD))
    assert os.path.isdir(real["folder"])


#: A program that outlives its pane's hangup (it ignores SIGHUP) but stays
#: in the pane's process tree as the close read it.
# It catches the hangup (survives it) but doesn't ignore it: one that
# ignores it is nohup's, detached on purpose, never signalled (judge 14).
_STAYS = (
    "import signal, sys, time; signal.signal(signal.SIGHUP, lambda *a: None); "
    "open(sys.argv[1], 'w').write(str(__import__('os').getpid())); time.sleep(120)"
)


@pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)
def test_a_moves_close_ends_only_the_agent_panes_own_tree(tmp_path, monkeypatch):
    """The lead's ruling on the move's close (pressed=True): a Move is the
    person's press, so it ends what the agent pane's own process tree left
    — and only that. A job the agent detached stays and is listed (judge
    6); what the Shell tab runs is the person's: listed, never ended, and
    its pane tree is not reaped (only a Delete does that, judge 13)."""
    import datetime as dt
    import tempfile

    from backend.web.core import made_by_us
    from backend.web.core import session_reap as sr
    from backend.web.core import session_teardown as st
    from backend.web.core import sleep as _sleep
    from tests.unit.test_judge_leftovers6 import DETACHED_JOB, _alive

    base = short_tmp.mkdtemp("r13m")  # short socket path
    sock = os.path.join(base, "s.sock")
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*args, check=True):
        return subprocess.run(
            ["tmux", "-S", sock, *args],
            env=env,
            capture_output=True,
            text=True,
            check=check,
        )

    def live(name):
        return tmux("has-session", "-t", "=" + name, check=False).returncode == 0

    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    monkeypatch.setattr(st, "_warn", lambda *a: None)
    monkeypatch.setattr(st, "_note_ended", lambda record, ended: None)
    monkeypatch.setattr(st, "_namesake", lambda r: False)
    monkeypatch.setattr(st, "_capture_panes", lambda r: None)
    monkeypatch.setattr(st, "_tmux_live", live)
    monkeypatch.setattr(st, "_tmux_gone", lambda name: not live(name))
    monkeypatch.setattr(sr, "GRACE_S", 1.0)
    monkeypatch.setattr(sr, "_left_path", lambda: os.path.join(base, "left.json"))
    reaped = []
    monkeypatch.setattr(_sleep, "_pane_tree", lambda name: [("tree of", name)])
    monkeypatch.setattr(_sleep, "_reap", lambda tree, *a, **kw: reaped.append(tree))
    # The stub tree isn't pids: the detached filter (r14) is tested apart.
    monkeypatch.setattr(st, "_not_detached", lambda record, which, tree: tree)

    class _Srv:
        def _kill_agent_session(self, t):
            tmux("kill-session", "-t", "=mv_agent", check=False)

        _kill_named_session = _kill_agent_session

        def _kill_shell_session(self, t):
            tmux("kill-session", "-t", "=mv_shell", check=False)

    def wait_pid(path):
        for _ in range(100):
            if os.path.exists(path) and open(path).read().strip():
                return int(open(path).read())
            time.sleep(0.1)
        raise AssertionError("never started: " + path)

    def pane(name):
        out = tmux(
            "list-panes",
            "-s",
            "-t",
            "=" + name,
            "-F",
            "#{socket_path}\t#{pane_id}\t#{pane_pid}",
        )
        s, p, ppid = out.stdout.strip().splitlines()[0].split("\t")
        return sr.capture([int(ppid)], [p], s)

    pids = []
    try:
        since = time.time() - 5
        own = os.path.join(base, "wt")
        os.makedirs(own)
        for name in ("mv_agent", "mv_shell"):
            tmux("new-session", "-d", "-s", name, "-c", own)
        job = os.path.join(base, "job.py")
        open(job, "w").write(DETACHED_JOB)
        cmd = "%s -c %s %s &"
        tmux(
            "send-keys",
            "-t",
            "=mv_agent:",
            cmd % (sys.executable, repr(_STAYS), os.path.join(base, "a.pid")),
            "Enter",
        )
        tmux(
            "send-keys",
            "-t",
            "=mv_agent:",
            "%s %s %s" % (sys.executable, job, os.path.join(base, "d.pid")),
            "Enter",
        )
        tmux(
            "send-keys",
            "-t",
            "=mv_shell:",
            cmd % (sys.executable, repr(_STAYS), os.path.join(base, "s.pid")),
            "Enter",
        )
        in_tree = wait_pid(os.path.join(base, "a.pid"))
        detached = wait_pid(os.path.join(base, "d.pid"))
        shell = wait_pid(os.path.join(base, "s.pid"))
        pids = [in_tree, detached, shell]
        time.sleep(0.5)
        record = st.Teardown(
            title="mv",
            agent_tmux="mv_agent",
            shell_tmux="mv_shell",
            worktree=own,
            created=dt.datetime.fromtimestamp(since).isoformat(),
            panes={"agent": pane("mv_agent"), "shell": pane("mv_shell")},
            pressed=True,  # the move's close
            wipe=False,
        )
        st._step_agent(record, _Srv())
        st._step_shell(record, _Srv())
        assert not _alive(in_tree), "the agent pane's own tree was not ended"
        assert _alive(detached) and _alive(shell)
        listed = {r["pid"]: r["why"] for r in sr.left_running()}
        assert listed.get(detached) == sr.W_DETACHED, listed
        assert listed.get(shell) == sr.W_SHELL, listed
        assert reaped == [[("tree of", "mv_agent")]]  # never the shell's tree
    finally:
        for pid in pids:
            if _alive(pid):
                os.kill(pid, 9)  # this test's own scratch programs, by pid
        tmux("kill-server", check=False)
        shutil.rmtree(base, ignore_errors=True)
