"""Judge 9 (943f05bfc, "nothing is deleted in place; a folder that goes is
moved"): each test is one fault, written to FAIL on that commit and to pass
once it is fixed. No app code is changed here.

The promise under test (the commit, holding.py, removals.py): no press and
no pass deletes the person's bytes in place; every removal MOVES the folder
whole into the holding folder; Empty, the owner's press, is the only real
delete, and it says what goes.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy). Nothing here talks to tmux.
"""

from __future__ import annotations

import os
import threading
import time

import pytest

from backend.web.core import holding
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import (  # noqa: F401
    closed,
    commit,
    env,
    git,
    usage,
    write,
)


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

        def _workspace_roots(self):
            return list(roots)

    return _Srv()


def _survives(path, rel):
    """The file ``rel`` of the folder that was at ``path`` still exists:
    where it was, or in the holding folder."""
    if os.path.exists(os.path.join(path, rel)):
        return True
    rec = holding.find(path)
    return bool(rec) and os.path.exists(os.path.join(rec["folder"], rel))


# ---------------------------------------------------------------- fault 1


@pytest.mark.parametrize("strategy", ["worktree", "clone"])
def test_1_delete_of_a_folder_outside_todays_roots_is_deleted_in_place(
    env, monkeypatch, strategy
):
    """Delete session moves the folder to the holding folder only when it
    lies under a root MindFlock manages TODAY (session_teardown._managed);
    otherwise it calls the engine's Kill straight away, and Kill deletes
    whatever folder its instance names: ``git worktree remove -f`` (worktree
    strategy) or ``shutil.rmtree`` (clone strategy). The comment says "only
    a folder Kill would delete is moved before it" — Kill deletes folders
    outside the roots too.

    How a session's folder ends up outside today's roots: the person changed
    Settings → repository.workspace_dir after a clone-strategy session was
    made (its clone stays in the old dir), or the home moved. Steps: make a
    session in workspace dir A, change the setting to B, write a file in
    the session's folder, Delete the session. The file is gone for good:
    not in place, not in Put away."""
    from backend.session.git.worktree import GitWorktree
    from backend.session.provisioned import ProvisionedCloneWorktree
    from backend.web.core import session_teardown as st

    old_dir = os.path.join(str(env["tmp"]), "workspace-dir-before-the-setting-changed")
    os.makedirs(old_dir)
    path = os.path.join(old_dir, "w1")
    if strategy == "worktree":
        git(env["repo"], "worktree", "add", "-q", "-b", "u/w1", path, "main")
        wt = GitWorktree(
            repoPath=env["repo"],
            worktreePath=path,
            sessionName="w1",
            branchName="u/w1",
            isExistingBranch=True,  # the branch stays: only the folder is at stake
        )
    else:
        git(env["tmp"], "clone", "-q", env["repo"], path)
        wt = ProvisionedCloneWorktree(
            settings=None,
            repoPath=path,
            worktreePath=path,
            sessionName="w1",
            branchName="main",
            isExistingBranch=True,
        )
    write(os.path.join(path, "draft.txt"), "an afternoon of work, not committed\n")

    class _Inst:
        Branch = wt.branchName

        def Kill(self):  # noqa: N802 — Instance.Kill: tmux closed, then this
            wt.Cleanup()

    rec = st.Teardown(title="w1", worktree=path, wipe=True, delete_branch=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    try:
        st._wipe(rec, _srv([env["root"]]), False)
    except RuntimeError:
        pass  # refusing (the folder stays) is a fine answer too
    assert _survives(
        path, "draft.txt"
    ), "Delete deleted %s in place (Kill: %s); the holding folder has nothing" % (
        path,
        "git worktree remove -f" if strategy == "worktree" else "rmtree",
    )


# ---------------------------------------------------------------- fault 2


def _held_busy_folder(env):
    """A folder with a staged file and a commit only its detached HEAD has,
    put away → (record, path, loose sha)."""
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    loose = commit(path, "loose.txt", "a commit no branch has\n")
    write(os.path.join(path, "staged.txt"), "staged, never committed\n")
    git(path, "add", "staged.txt")
    rec, err = holding.put(
        path, "the person put it away", repo=env["repo"], kind="put_away"
    )
    assert rec and not err, err
    return rec, path, loose


def test_2_empty_pressed_while_put_back_runs_wrecks_the_folder_put_back(
    env, monkeypatch
):
    """Put back runs under finished_tidy's lock; Empty
    (finished_tidy_driver.empty → holding.empty_many) takes no lock at all.
    An Empty of the same row (Empty all in a second tab, a double press)
    that lands between Put back's rename and its ``git worktree repair``
    finds git's note still naming the held path, which no longer exists,
    and "forgets" it: ``git worktree remove --force`` deletes git's admin
    folder of the worktree that was JUST PUT BACK (its index: the staged
    file; its HEAD: the only name of a commit), then deletes the pin. The
    folder is back, its git is gone, and its commit is on no ref.

    Steps: Put away a folder with a staged file and a detached commit;
    press Put back and Empty on that row at the same moment."""
    from backend.web.core import finished_tidy_driver as ftd

    rec, path, loose = _held_busy_folder(env)
    hid = rec["id"]
    monkeypatch.setattr(ftd, "_entries", lambda srv: [])
    monkeypatch.setattr(ftd, "_log", lambda *a, **kw: None)
    real_git = holding._git
    fired = []

    def _git(cwd, *args):
        if args[:2] == ("worktree", "repair") and args[2:] == (path,) and not fired:
            # The person's Empty arrives now, from another request thread.
            fired.append(1)
            t = threading.Thread(target=ftd.empty, args=(None, [hid]), daemon=True)
            t.start()
            t.join(timeout=5)  # an Empty that waits for the lock is fine
        return real_git(cwd, *args)

    monkeypatch.setattr(holding, "_git", _git)
    out = ftd.put_back(None, [hid])
    time.sleep(0.2)
    assert fired, "Put back never told git where the folder is"
    assert out["back"], out
    head = git(path, "rev-parse", "HEAD", check=False)
    staged = git(path, "diff", "--cached", "--name-only", check=False)
    reachable = git(
        env["repo"],
        "for-each-ref",
        "--contains",
        loose,
        "--format=%(refname)",
        check=False,
    )
    assert (
        head == loose and "staged.txt" in staged
    ), "the folder put back lost its git: HEAD %r, staged %r" % (head, staged)
    assert reachable, "the commit %s is on no ref any more" % loose


# ---------------------------------------------------------------- fault 3


def test_3_empty_says_its_branch_stays_after_the_branch_is_gone(env, monkeypatch):
    """``loose`` (the Empty dialog: "It holds a commit no branch has, which
    goes too." / else "Its branch stays.") is read ONCE, when the folder is
    put away, and never again. Delete session with "delete the branch"
    moves the folder first (loose = False: the branch still has the commit
    then) and only THEN runs Kill, whose ``branch -D`` deletes the branch.
    The Put away row now says "Its branch stays." about a branch that is
    gone, and Empty deletes the pin, the last ref to those commits, without
    a word.

    Steps: a session with a commit of its own; Delete it with its branch;
    Left over → Put away → Empty: the dialog says "Its branch stays."."""
    from backend.session.git.worktree import GitWorktree
    from backend.web.core import session_teardown as st

    entry, path = closed(env, "w1")
    work = git(path, "rev-parse", "HEAD")
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=path, sessionName="w1", branchName="u/w1"
    )

    class _Inst:
        Branch = "u/w1"

        def Kill(self):  # noqa: N802
            wt.Cleanup()

    rec = st.Teardown(title="w1", worktree=path, wipe=True, delete_branch=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    st._wipe(rec, _srv([env["root"]]), False)
    assert not git(env["repo"], "branch", "--list", "u/w1"), "Kill kept the branch"
    assert not git(
        env["repo"], "for-each-ref", "--contains", work, "refs/heads", "refs/tags"
    ), "a branch still holds the work"
    # Rewritten for today (round 20, the lead's ruling): there is no
    # ``loose`` word read once any more, and no Empty that deletes a pin.
    # The same steps: the commit no branch has is held by MindFlock's own
    # pin, and Move to Trash (Empty today) keeps every pin, listed under
    # Commits kept, so its last ref can't go without a word.
    row = next(i for i in holding.summary()["items"] if i["path"] == path)

    def pinned() -> bool:
        return bool(
            git(env["repo"], "for-each-ref", "--contains", work, "refs/mindflock")
        )

    assert pinned(), "after Delete with its branch, no ref holds %s" % work
    took, why = holding.empty(row["id"])
    assert took and not why, why
    assert pinned(), "Move to Trash dropped the last ref to %s" % work
    assert git(env["repo"], "cat-file", "-t", work) == "commit"


# ---------------------------------------------------------------- fault 4


def test_4_a_nested_worktree_is_left_registered_at_a_path_that_is_gone(env):
    """A session's folder often holds a worktree of its own (an agent's
    ``.claude/worktrees/<name>``). holding.put repairs git's note of the
    OUTER folder only; the inner worktree's note keeps naming the old path,
    so git lists it "prunable". Nothing empties the holding folder by
    itself, so a hold lasts months — and ``git gc`` (gc.worktreePruneExpire,
    3 months) or any ``git worktree prune`` then deletes the inner
    worktree's admin folder: its index (staged work) and HEAD (the only
    name of its detached commits; nothing pins them). Put back brings the
    folder back with that worktree broken.

    Steps: a session whose agent made .claude/worktrees/inner with a staged
    file and a detached commit; Put it away; run ``git worktree prune`` in
    the repository (what git gc does after 3 months); Put back."""
    entry, path = closed(env, "w1")
    inner = os.path.join(path, ".claude", "worktrees", "inner")
    git(path, "worktree", "add", "-q", "--detach", inner)
    loose = commit(inner, "inner.txt", "the agent's commit, on no branch\n")
    write(os.path.join(inner, "staged.txt"), "staged in the inner worktree\n")
    git(inner, "add", "staged.txt")
    rec, err = holding.put(
        path, "the person put it away", repo=env["repo"], kind="put_away"
    )
    assert rec and not err, err
    listing = git(env["repo"], "worktree", "list", "--porcelain")
    git(env["repo"], "worktree", "prune")  # git gc, once the hold is 3 months old
    holding.put_back(rec["id"])
    head = git(inner, "rev-parse", "HEAD", check=False)
    staged = git(inner, "diff", "--cached", "--name-only", check=False)
    assert head == loose and "staged.txt" in staged, (
        "the inner worktree came back without its git (HEAD %r, staged %r); "
        "while held git listed it as:\n%s" % (head, staged, listing)
    )


# ---------------------------------------------------------------- fault 5


def test_5_disk_cleanup_deletes_a_temp_clone_in_place_with_its_ignored_files(
    env, monkeypatch
):
    """ "Empty is the ONLY real delete" is not true: Disk cleanup's agents'
    leftovers (disk_ledger.remove, run by the button AND by the background
    pass under cleanup.mode = auto, worktree_gc_driver._collect_ledger)
    delete in place through removals.remove — no move, no Put back. A
    "tmp clone" is ANY folder of this user's in $TMPDIR with a ``.git``
    folder (a clone the person made there themselves counts), and it is
    "safe" when git status is clean and every commit is pushed: ignored
    files are not looked at (worktree_gc.status_counts), nor are
    assume-unchanged / skip-worktree edits.

    Steps: clone a repository into $TMPDIR, keep an ignored keys.local in
    it, leave it 14 days; cleanup.mode = auto (or press Remove on it in
    Disk cleanup): the folder and keys.local are deleted for good."""
    from backend.web.core import disk_ledger as dl

    tmp = os.path.join(str(env["tmp"]), "TMPDIR")
    os.makedirs(tmp)
    bare = os.path.join(str(env["tmp"]), "origin.git")
    git(env["tmp"], "init", "-q", "--bare", bare)
    git(env["repo"], "push", "-q", bare, "main")
    clone = os.path.join(tmp, "my-clone")
    git(env["tmp"], "clone", "-q", bare, clone)
    with open(os.path.join(clone, ".git", "info", "exclude"), "a") as f:
        f.write("*.local\n")
    write(os.path.join(clone, "keys.local"), "the only copy of these keys\n")
    monkeypatch.setattr(
        dl, "ROOTS", {"claude": [], "tmp": [tmp], "runs": [], "gitnexus_registry": ""}
    )
    recs = [r for r in dl.discover() if gc.norm(r["path"]) == gc.norm(clone)]
    assert recs and recs[0]["kind"] == dl.KIND_TMP_CLONE, dl.discover()
    item = dl.classify_all(
        recs, usage(env), dl.Procs([]), after_days=14, now=time.time() + 15 * 86400
    )[0]
    if not item["safe"]:
        return  # held back: nothing is deleted, the fault is gone
    dl.remove(item)
    assert _survives(
        clone, "keys.local"
    ), "Disk cleanup deleted %s in place, keys.local with it (safe: %s)" % (
        clone,
        item.get("safe_reason"),
    )
