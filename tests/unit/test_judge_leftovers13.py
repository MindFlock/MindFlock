"""Judge 13 (10921303a, "MindFlock never destroys a person's folder;
judge 12"): each test is one fault, written to FAIL on that commit and to
pass once it is fixed. No app code is changed here.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy: its own MINDFLOCK_HOME, its own
holding folder) and the test's own Trash folder (MINDFLOCK_TRASH_DIR, set
by tests/conftest.py). Nothing here talks to tmux or the owner's Trash.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest

from backend.web.core import holding
from tests.unit.test_finished_tidy import (  # noqa: F401
    commit,
    env,
    git,
)


@pytest.fixture
def scratch(env, tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(tmp_path / "assistant"))
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    trash = os.environ.get("MINDFLOCK_TRASH_DIR", "")
    assert trash.startswith(str(tmp_path)), trash  # never the owner's Trash
    return env


def _worktree(env, name, branch):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path)
    return path


def _reachable(repo, sha):
    """Some ref of ``repo`` (or a checkout's HEAD) still reaches ``sha``."""
    refs = git(repo, "for-each-ref", "--contains", sha, "--format=%(refname)")
    if refs.strip():
        return True
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("HEAD "):
            cp = subprocess.run(
                ["git", "-C", repo, "merge-base", "--is-ancestor", sha, line[5:]],
                capture_output=True,
            )
            if cp.returncode == 0:
                return True
    return False


def _trashed(hid):
    """The record of a folder Move to Trash sent away (its ``trash_path``)."""
    with open(os.path.join(holding.root(), hid, holding.RECORD)) as f:
        return json.load(f)


def _three_months_in_the_trash(repo):
    """What the person's own git does while a worktree sits in the Trash:
    ``git gc`` (the automatic one too) runs ``git worktree prune --expire
    3.months.ago`` (gc.worktreePruneExpire). Its note's files age; gc runs.
    ``J13_CONTROL=1`` runs the same without the three months: tests 1 pass
    then, so it is the prune of the trashed worktree's note that loses."""
    old = time.time() - (0 if os.environ.get("J13_CONTROL") else 100) * 86400
    admin = os.path.join(repo, ".git", "worktrees")
    for top, dirs, files in os.walk(admin):
        for n in dirs + files:
            os.utime(os.path.join(top, n), (old, old), follow_symlinks=False)
        os.utime(top, (old, old))
    git(repo, "gc", "--quiet")


# ------------- 1. a worktree in the Trash: git's own gc deletes what its note held


def test_a_submodules_branch_outlives_a_worktree_in_the_trash(scratch):
    """Judge 11's test 2, without the count. A worktree's submodule keeps
    its whole repository in the worktree's note (``.git/worktrees/<id>/
    modules/<name>``), outside the folder. Move to Trash sends the folder
    to the Trash and leaves the note pointing at a path that is gone. The
    person's own ``git gc`` (gc.worktreePruneExpire, 3 months) then prunes
    the note, and the submodule's repository with it: a commit on a
    submodule branch that exists nowhere else is gone — while the folder
    still sits in the Trash, with nobody having emptied anything.

    Steps: a session with a submodule, the agent commits a fix on a
    submodule branch; Delete the session; Left over → Move to Trash; keep
    working in the repository for three months (git gc runs on its own)."""
    env = scratch
    repo = env["repo"]
    lib = os.path.join(str(env["tmp"]), "lib")
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "lib.txt", "library\n")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib")
    git(repo, "commit", "-q", "-m", "add lib")
    w = _worktree(env, "w-sub", "u/sub")
    git(w, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q")
    sub = os.path.join(w, "lib")
    sub_git = git(sub, "rev-parse", "--path-format=absolute", "--git-dir")
    assert not sub_git.startswith(w + os.sep), sub_git
    git(sub, "checkout", "-q", "-b", "fix")
    fix = commit(sub, "fix.txt", "a fix only this branch has\n")
    git(sub, "checkout", "-q", "--detach", "HEAD~1")

    rec, err = holding.put(w, "the person deleted the session", repo=repo)
    assert rec and not err, err
    _n, err = holding.empty(rec["id"])
    assert not err, err
    assert os.path.isdir(_trashed(rec["id"])["trash_path"])  # in the Trash

    _three_months_in_the_trash(repo)
    alive = os.path.isdir(sub_git) and (
        subprocess.run(
            [
                "git",
                "--git-dir",
                sub_git,
                "--work-tree",
                str(env["tmp"]),
                "cat-file",
                "-e",
                fix + "^{commit}",
            ],
            capture_output=True,
        ).returncode
        == 0
    )
    assert alive, (
        "the folder is still in the Trash, yet git's own gc pruned its note "
        "%s and the submodule's branch fix (%s) with it" % (sub_git, fix[:10])
    )


def test_a_per_worktree_ref_outlives_a_worktree_in_the_trash(scratch):
    """Judge 11's test 7, without the count: ``refs/worktree/*`` live in
    the worktree's note, which git gc prunes three months after Move to
    Trash left it pointing at nothing. No pin holds that commit."""
    env = scratch
    repo = env["repo"]
    w = _worktree(env, "w-wtref", "u/wtref")
    keep = commit(w, "kept.txt", "kept by a per-worktree ref only\n")
    git(w, "update-ref", "refs/worktree/keep", keep)
    git(w, "reset", "-q", "--hard", "HEAD~1")

    rec, err = holding.put(w, "the person deleted the session", repo=repo)
    assert rec and not err, err
    _n, err = holding.empty(rec["id"])
    assert not err, err
    _three_months_in_the_trash(repo)
    own = subprocess.run(
        [
            "git",
            "-C",
            repo,
            "rev-parse",
            "--verify",
            "-q",
            "worktrees/w-wtref/refs/worktree/keep",
        ],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert own == keep or _reachable(repo, keep), (
        "the worktree is in the Trash; git gc pruned its note and "
        "refs/worktree/keep with it: %s is on no ref" % keep[:10]
    )


def test_a_commit_made_in_the_held_folder_outlives_its_move_to_trash(scratch):
    """Judge 10's test 4, without the count. A commit made in the held
    folder after it was put away (an agent finishing a commit as Delete
    moved its folder; the person opening the held folder) is on its
    detached HEAD only: the pin was taken at the Put and Move to Trash
    keeps only that (``_settle_pins`` never reads HEAD again). Once git
    gc prunes the note of the trashed worktree, nothing holds it."""
    env = scratch
    repo = env["repo"]
    w = _worktree(env, "w-late", "u/late")
    commit(w, "a.txt", "work\n")
    rec, err = holding.put(w, "the person deleted the session", repo=repo)
    assert rec and not err, err
    late = commit(rec["folder"], "late.txt", "the agent's last commit\n")
    _n, err = holding.empty(rec["id"])
    assert not err, err
    _three_months_in_the_trash(repo)
    assert _reachable(repo, late), (
        "Move to Trash kept the pin of the Put only; git gc pruned the "
        "trashed worktree's note and %s is on no ref" % late[:10]
    )


def test_put_back_from_the_trash_after_three_months_is_a_working_checkout(scratch):
    """The claim: "A record stays as trashed so a Put Back from the Trash
    gives a working checkout". After git gc pruned the note, the folder the
    Trash puts back has a ``.git`` file naming a note that is gone: not a
    git repository, and its index (staged work) went with the note."""
    env = scratch
    repo = env["repo"]
    w = _worktree(env, "w-back", "u/back")
    commit(w, "a.txt", "work\n")
    rec, err = holding.put(w, "the person deleted the session", repo=repo)
    assert rec and not err, err
    _n, err = holding.empty(rec["id"])
    assert not err, err
    _three_months_in_the_trash(repo)
    os.rename(_trashed(rec["id"])["trash_path"], rec["folder"])  # Trash's Put Back
    cp = subprocess.run(
        ["git", "-C", rec["folder"], "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0, (
        "put back from the Trash after git gc: %s" % cp.stderr.strip()
    )


# ----------------- 2. a clone session's resume moves its branch off its own commits


def test_a_clone_resume_never_moves_the_sessions_branch_off_its_commits(scratch):
    """A clone-strategy session whose agent switched to another branch and
    left an edit there. Resume (``ProvisionedCloneWorktree.Setup``) keeps
    the working tree (``keep_worktree``: HEAD and the edit), then runs
    ``git checkout <its branch>``; git refuses (the edit would be
    overwritten), and the fallback ``git checkout -B <its branch>`` RESETS
    the session's branch to the current HEAD. The session's own commit on
    its branch is on no branch, no tag and no kept pin: the keep held the
    other HEAD, not the branch's tip. Only the reflog has it (git expires
    it in 30 days, then gc deletes it).

    Steps: a clone session commits on its branch; its agent runs ``git
    switch -c scratch main`` and edits a file the branch changed; the
    session is paused and resumed."""
    from backend.session.provisioned import ProvisionedCloneWorktree

    env = scratch
    d = os.path.join(str(env["tmp"]), "clone-session")
    os.makedirs(d)
    git(d, "init", "-q", "-b", "main")
    commit(d, "f.txt", "base\n")
    git(d, "checkout", "-q", "-b", "u/s")
    mine = commit(d, "f.txt", "the session's own work\n")
    git(d, "checkout", "-q", "-b", "scratch", "main")
    with open(os.path.join(d, "f.txt"), "w") as f:
        f.write("an edit on another branch\n")

    wt = ProvisionedCloneWorktree(
        settings=None,
        repoPath=d,
        worktreePath=d,
        sessionName="s",
        branchName="u/s",
        isExistingBranch=True,
    )
    try:
        wt.Setup()
    except Exception:  # noqa: BLE001 — a refusal is fine: nothing moved
        pass
    tip = git(d, "rev-parse", "-q", "--verify", "refs/heads/u/s")
    held = git(d, "for-each-ref", "--contains", mine, "--format=%(refname)")
    assert tip == mine or held.strip(), (
        "resume moved u/s from the session's commit %s to %s; no ref holds "
        "it now (refs: %r)" % (mine[:10], tip[:10], held)
    )


# ------------- 3. Delete moves the folder while the session's shell still runs


def test_delete_ends_the_sessions_shell_before_its_folder_moves(scratch, monkeypatch):
    """``_step_agent`` ends the agent's tmux session, then ``_wipe`` moves
    the folder (rename, detach HEAD, pin HEAD). The session's SHELL pane
    (``_step_shell``) is ended only in the NEXT step. Whatever runs there —
    the person's ``git commit`` with a slow hook, a dev server, an agent's
    ``nohup`` child — keeps working in the moved folder: a commit it makes
    lands on the detached HEAD after the pin (judge 10's test 4 through the
    shell), which Move to Trash then keeps only in git's note (test 1).

    Steps: a session with its shell pane open, a commit running there;
    Delete the session."""
    from backend.web.core import session_teardown as st
    from tests.unit.test_finished_tidy import closed

    env = scratch
    _entry, path = closed(env, "w1")
    ended = []

    class _Zones:
        def forget(self, *a, **kw):
            pass

        def after_kill(self, *a, **kw):
            pass

    class _Srv:
        _red_zone_monitor = _Zones()

        def _kill_agent_session(self, t):
            ended.append("agent")

        def _kill_named_session(self, t):
            ended.append("agent")

        def _kill_shell_session(self, t):
            ended.append("shell")

        def _workspace_roots(self):
            return [env["root"]]

    at_move = {}
    real_put = holding.put

    def put(p, *a, **kw):
        at_move.setdefault("ended", list(ended))
        return real_put(p, *a, **kw)

    monkeypatch.setattr(holding, "put", put)
    monkeypatch.setattr(st, "_instance_of", lambda r: None)
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    monkeypatch.setattr(st, "_namesake", lambda r: False)
    monkeypatch.setattr(st, "_tmux_live", lambda n: False)
    monkeypatch.setattr(st, "_tmux_gone", lambda n: False)
    monkeypatch.setattr(st, "_reap_marked", lambda r, w: None)
    monkeypatch.setattr(st, "_capture_panes", lambda r: None)
    from backend.web.core import sleep as _sleep

    monkeypatch.setattr(_sleep, "_pane_tree", lambda n: [])
    rec = st.Teardown(
        title="w1",
        worktree=path,
        wipe=True,
        agent_tmux="mf-w1",
        shell_tmux="mf-w1-shell",
    )
    srv = _Srv()
    for _name, step in st.STEPS[:2]:
        step(rec, srv)
    assert at_move, "Delete did not move the folder"
    assert "shell" in at_move["ended"], (
        "the folder moved while the session's shell still ran (ended by "
        "then: %s)" % at_move["ended"]
    )


# ------------- 4. Move to Trash trusts the folder a record names


def test_move_to_trash_never_takes_a_folder_outside_the_holding_folder(scratch):
    """``_folder_ok`` says "its folder is in the holding folder, not a
    link" but checks only that the path exists and is no link; ``_empty``
    then trashes ``rec["folder"]`` as written. A record that names a folder
    outside ``held/`` — a stray or hand-edited ``held.json``, one restored
    from a backup of another home, a forged "trashed" record (which
    ``clear_stuck`` turns back into "held" as soon as that path exists) —
    is listed under Put away, and Move to Trash moves the person's live
    folder into the Trash.

    Steps: a held.json in held/<id>/ whose folder is the person's repo;
    Left over → Move to Trash on that row."""
    env = scratch
    live = env["repo"]
    hroot = holding.root()
    hid = "20260101-000000_forged_000000"
    os.makedirs(os.path.join(hroot, hid))
    with open(os.path.join(hroot, hid, holding.RECORD), "w") as f:
        json.dump(
            {
                "v": 1,
                "id": hid,
                "path": live,
                "folder": live,
                "name": "repo",
                "state": "trashed",
                "trash_path": "/nonexistent",
                "pins": [],
            },
            f,
        )
    holding.clear_stuck()
    listed = [r["id"] for r in holding.held()]
    _n, err = holding.empty(hid)
    assert os.path.isdir(os.path.join(live, ".git")), (
        "a record naming %s (listed: %s) made Move to Trash take the person's "
        "live repository; err=%r" % (live, hid in listed, err)
    )
