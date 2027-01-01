"""Judge 11 (7c2469d3c, "one delete, by structure; judge 10's nine
faults"): each test is one fault, written to FAIL on that commit and to
pass once it is fixed. No app code is changed here.

The promise under test (the brief, holding.py, removals.py): no press and
no pass deletes the person's bytes in place; a folder that goes is MOVED
whole into the holding folder; Empty is the one real delete, and its dialog
says what goes with it ("N commits here are on no branch: they go too"),
and a folder with more than the dialog said is not emptied.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy: its own MINDFLOCK_HOME, its own
holding folder). Nothing here talks to tmux.
"""

from __future__ import annotations

import os
import subprocess

from backend.web.core import holding

from tests.unit.test_finished_tidy import (  # noqa: F401
    commit,
    env,
    git,
)


def _reachable(repo, sha):
    """Some ref of ``repo`` (or a checkout's HEAD) still reaches ``sha``."""
    refs = git(repo, "for-each-ref", "--contains", sha, "--format=%(refname)")
    if refs.strip():
        return True
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("HEAD "):
            head = line[5:].strip()
            cp = subprocess.run(
                ["git", "-C", repo, "merge-base", "--is-ancestor", sha, head],
                capture_output=True,
            )
            if cp.returncode == 0:
                return True
    return False


def _worktree(env, name, branch):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path)
    return path


# --------------------------------------------------------------- 1. the count


def test_empty_count_names_a_commit_an_adopted_kept_pin_holds(env):
    """A folder put away, its branch moved elsewhere, put back (its commit on
    no branch: Put back keeps the pin, the list names it), worked on, put away
    again. The new record adopts the kept pin (``_adopt_kept_pins``) and
    Empty deletes it — but the dialog's count (``only_here``) excludes only
    ``refs/mindflock/held/<new id>*``, so the adopted pin
    ``refs/mindflock/held/<old id>`` counts as "held elsewhere": the commit
    it alone holds is not in "N commits on no branch go too", and Empty
    takes it anyway. The person was told 1 commit goes; 2 go."""
    repo = env["repo"]
    w = _worktree(env, "w-adopt", "u/adopt")
    c1 = commit(w, "one.txt", "first work\n")

    rec1, err = holding.put(w, "judge 11: put away", repo=repo, kind="put_away")
    assert rec1 and not err, err
    # The branch moves elsewhere while the folder is held (the person, or a
    # launch that reused the name once a pin held its tip). A branch deleted
    # meanwhile is made again by Put back (and holds the commit); one that
    # moved on is left alone, so the folder comes back on its commit.
    git(repo, "branch", "-f", "u/adopt", c1 + "~1")
    holding.put_back(rec1["id"])
    kept = [p for p in holding.kept_pins() if p["sha"] == c1]
    assert kept, "Put back keeps the pin of a commit on no branch"

    c2 = commit(w, "two.txt", "second work\n")  # on the detached HEAD at c1
    rec2, err = holding.put(w, "judge 11: put away again", repo=repo)
    assert rec2 and not err, err
    assert not holding.kept_pins(), "the kept pin was adopted by the new record"

    # Rewritten for today (round 20, the lead's ruling): there is no count
    # (``holding.loose``) and no Empty that deletes. Move to Trash keeps every
    # pin, the adopted one too (listed under Commits kept): neither commit
    # goes.
    gone, err = holding.empty(rec2["id"])
    assert gone and not err, err
    lost = [c for c in (c1, c2) if not _reachable(repo, c)]
    assert not lost, "Move to Trash made %s unreachable" % lost


# ----------------------------------------------- 2. a submodule's own repository


def test_empty_counts_a_submodules_branch_kept_in_the_worktrees_git_folder(env):
    """A worktree with a submodule: git keeps that submodule's whole
    repository in the worktree's own note (``.git/worktrees/<id>/modules/
    <name>``), outside the folder. ``only_here`` treats it as a checkout
    whose repository is OUTSIDE (it stays, only its HEAD counts), but
    Empty's ``forget`` removes the worktree's note — and with it the
    submodule's repository, its local branches with it. A commit on a
    submodule branch that exists nowhere else is not in the count and is
    gone after Empty."""
    repo = env["repo"]
    tmp = str(env["tmp"])
    lib = os.path.join(tmp, "lib")
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "lib.txt", "library\n")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib")
    git(repo, "commit", "-q", "-m", "add lib")

    w = _worktree(env, "w-sub", "u/sub")
    git(w, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q")
    sub = os.path.join(w, "lib")
    sub_git = git(sub, "rev-parse", "--path-format=absolute", "--git-dir")
    assert not sub_git.startswith(w + os.sep), sub_git  # its repo is outside w

    # Work on a branch of the submodule that exists nowhere else, then back
    # to the commit the superproject names (an agent's side branch).
    git(sub, "checkout", "-q", "-b", "fix")
    fix = commit(sub, "fix.txt", "a fix only this branch has\n")
    git(sub, "checkout", "-q", "--detach", "HEAD~1")

    rec, err = holding.put(w, "judge 11: put away", repo=repo, kind="put_away")
    assert rec and not err, err
    # Rewritten for today (round 20, the lead's ruling): there is no count
    # (``holding.loose``) and no Empty that deletes. Move to Trash keeps
    # git's note of the worktree, and the submodule's repository in it with
    # its branch fix. (Its core.worktree names the folder now in the Trash,
    # so git is pointed at the Trash's copy to read it; Put Back from the
    # Trash makes it a working checkout again.)
    gone, err = holding.empty(rec["id"])
    assert gone and not err, err
    import glob

    trash = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files")
    copy = sorted(glob.glob(os.path.join(trash, "w-sub*", "lib")))
    assert copy, os.listdir(trash)
    alive = os.path.isdir(sub_git) and (
        subprocess.run(
            [
                "git",
                "--git-dir",
                sub_git,
                "--work-tree",
                copy[-1],
                "cat-file",
                "-e",
                fix + "^{commit}",
            ],
            capture_output=True,
        ).returncode
        == 0
    )
    assert alive, (
        "Move to Trash deleted the submodule's repository %s and its branch "
        "fix (%s) with it" % (sub_git, fix[:10])
    )
    branch = subprocess.run(
        [
            "git",
            "--git-dir",
            sub_git,
            "--work-tree",
            copy[-1],
            "rev-parse",
            "refs/heads/fix",
        ],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert branch == fix, branch


# ------------------------------------------- 3. a stale remote-tracking ref


def test_empty_count_does_not_trust_a_remote_tracking_ref_whose_branch_is_gone(env):
    """The session's branch was pushed, then deleted on the remote (a PR
    closed unmerged, its branch deleted there); the local
    ``refs/remotes/origin/<b>`` is stale. The branch goes locally (Delete:
    ``keep_tip`` lets it, since "another ref holds the tip"), the folder is
    held. Empty's count (``only_here``: ``--not --glob=refs/*``) counts the
    stale remote-tracking ref as "elsewhere": "nothing goes". After Empty,
    MindFlock's own ``fetch --prune`` (``worktree_git.fetch_branches``, the
    branch picker) drops that ref, and the commit is gone: the dialog said
    0."""
    repo = env["repo"]
    bare = os.path.join(str(env["tmp"]), "origin.git")
    git(env["tmp"], "init", "-q", "--bare", "-b", "main", bare)
    git(repo, "remote", "add", "origin", bare)
    git(repo, "push", "-q", "origin", "main")
    w = _worktree(env, "w-stale", "u/stale")
    work = commit(w, "work.txt", "work pushed once, its PR closed unmerged\n")
    git(w, "push", "-q", "origin", "u/stale")
    git(repo, "fetch", "-q", "origin")
    git(bare, "branch", "-D", "u/stale")  # deleted on the remote: origin/u/stale stale

    rec, err = holding.put(
        w, "judge 11: its session was deleted", repo=repo, kind="deleted"
    )
    assert rec and not err, err
    assert holding.keep_tip(repo, "u/stale", w) == ""
    git(repo, "branch", "-D", "u/stale")

    # Rewritten for today (round 20, the lead's ruling): there is no count
    # (``holding.loose``) and no Empty that deletes. Move to Trash keeps the
    # record's pin of HEAD, so MindFlock's own fetch --prune dropping the
    # stale remote-tracking ref leaves the commit held.
    gone, err = holding.empty(rec["id"])
    assert gone and not err, err
    from backend.session.git.worktree_git import fetch_branches

    fetch_branches(repo)
    assert _reachable(repo, work), (
        "after Move to Trash and MindFlock's own fetch --prune the commit %s "
        "is on no ref" % work[:10]
    )


# --------------------------------- 4. a failed start forgets someone else's note


def test_a_failed_start_never_forgets_a_note_its_own_step_did_not_make(env):
    """``removals.forget`` promises "never one whose folder is merely
    missing". A worktree moved by hand (``mv``: its note still names the
    old path) holds a staged change and a detached commit. A new session
    whose path is that old path: ``worktree add`` refuses ("missing but
    already registered worktree"), the rollback runs, and its
    ``forget(repo, path)`` takes that note for its own: ``worktree remove
    --force`` deletes the moved worktree's git folder — its HEAD (the
    detached commit, on no ref now) and its index (the staged change)."""
    from backend.session.git.worktree import GitWorktree

    repo = env["repo"]
    old = _worktree(env, "w-moved", "u/moved")
    git(old, "checkout", "-q", "--detach")
    work = commit(old, "work.txt", "a commit on a detached HEAD\n")
    with open(os.path.join(old, "staged.txt"), "w") as f:
        f.write("staged, not committed\n")
    git(old, "add", "staged.txt")
    moved = os.path.join(str(env["tmp"]), "moved-by-hand")
    os.rename(old, moved)  # the person's mv; git's note still names `old`

    wt = GitWorktree(
        repoPath=repo, worktreePath=old, sessionName="new", branchName="u/new"
    )
    try:
        wt.Setup()
    except Exception:  # noqa: BLE001 — the start fails: that is the case
        pass
    git(repo, "worktree", "repair", moved, check=False)
    staged = subprocess.run(
        ["git", "-C", moved, "diff", "--cached", "--name-only"],
        capture_output=True,
        text=True,
    )
    assert _reachable(repo, work) and "staged.txt" in staged.stdout, (
        "the failed start deleted git's note of a worktree it never made: "
        "detached commit reachable=%s, staged=%r (%s)"
        % (_reachable(repo, work), staged.stdout, staged.stderr.strip())
    )


# ------------------------------------------- 5. Empty without the dialog's count


def test_the_empty_route_refuses_ids_without_the_count_the_dialog_named(
    env, monkeypatch
):
    """``POST /api/leftovers/drop-pin`` requires ``seen`` (the commits the
    dialog named); ``POST /api/leftovers/empty`` with ``{"ids": [...]}`` and
    no ``seen`` (an old page, a script, the CLI) passes ``seen=None`` and
    ``holding.empty`` then checks nothing: a held folder whose only copy of
    a commit is in it is emptied though no dialog said a commit goes."""
    import asyncio
    import json

    from backend.web.core import finished_tidy_driver as drv
    from backend.web.routes import cleanup

    async def owner(_request):
        return True

    monkeypatch.setattr(cleanup, "_owner", owner)
    monkeypatch.setattr(cleanup, "_server", lambda: None)
    monkeypatch.setattr(drv, "_entries", lambda srv: [])
    monkeypatch.setattr(drv, "_log", lambda *a, **k: None)

    repo = env["repo"]
    w = _worktree(env, "w-noseen", "u/noseen")
    git(w, "checkout", "-q", "--detach")
    work = commit(w, "work.txt", "a commit on no branch\n")
    rec, err = holding.put(w, "judge 11: put away", repo=repo, kind="put_away")
    assert rec and not err, err
    # Rewritten for today (round 20, the lead's ruling): there is no count
    # (``holding.loose``) and no Empty that deletes. The route asks for
    # ``seen`` (the rows the dialog showed): without it nothing moves, the
    # folder stays held and its commit on no branch is still held.
    res = asyncio.run(cleanup.post_leftovers_empty(None, {"ids": [rec["id"]]}))
    body = json.loads(res.body)
    assert res.status_code == 400 and "seen" in body.get("error", ""), body
    assert holding.find(w) and os.path.isdir(holding.find(w)["folder"])
    assert _reachable(repo, work), "a refused Empty lost %s" % work[:10]


# ------------------------------------------- 6. a delete the one-delete scan can't see


def test_the_one_delete_scan_sees_git_reset_hard():
    """The claim is structural: ``tests/unit/test_one_delete.py`` scans the
    backend for every delete. It looks for rmtree / unlink / rmdir /
    ``worktree remove`` / ``branch -D`` / ``clean -f``, not for ``git reset
    --hard``. ``flight_kinds/checkpoint.py::rewind`` ("Rewind to here")
    runs ``git reset --hard <checkpoint>`` in the session's worktree: every
    uncommitted change made since the checkpoint is overwritten in place
    (no stash of it is made first), and the commits made since are left on
    no ref (no pin). The scan passes over it."""
    from tests.unit import test_one_delete as one

    found = one._deleters()
    key = "backend/web/core/flight_kinds/checkpoint.py::rewind"
    assert key in found, (
        "the one-delete scan does not see `git reset --hard` in %s: a "
        "person's uncommitted work and later commits go in place, unseen" % key
    )


# ------------------------------------------- 7. a per-worktree ref (test 2's hole)


def test_empty_counts_a_commit_only_a_per_worktree_ref_holds(env):
    """The same hole as test 2, without a submodule: a worktree's own refs
    (``refs/worktree/*``, ``refs/bisect/*``) live in its note
    (``.git/worktrees/<id>/refs``), which Empty's ``forget`` deletes. A
    commit only such a ref holds is neither in ``only_here``'s tips (a
    linked worktree counts only its HEAD) nor seen by ``--glob=refs/*`` in
    the main repository, so the dialog says nothing goes, and it goes."""
    repo = env["repo"]
    w = _worktree(env, "w-wtref", "u/wtref")
    keep = commit(w, "kept.txt", "kept by a per-worktree ref only\n")
    git(w, "update-ref", "refs/worktree/keep", keep)
    git(w, "reset", "-q", "--hard", "HEAD~1")  # the branch moves back

    rec, err = holding.put(w, "judge 11: put away", repo=repo, kind="put_away")
    assert rec and not err, err
    own_ref = "worktrees/w-wtref/refs/worktree/keep"
    before = git(repo, "rev-parse", "--verify", "-q", own_ref)
    assert before == keep  # held: the ref is still there and readable
    # Rewritten for today (round 20, the lead's ruling): there is no count
    # (``holding.loose``) and no Empty that deletes. Move to Trash keeps
    # git's note of the worktree, so its own refs stay.
    gone, err = holding.empty(rec["id"])
    assert gone and not err, err
    # Still named: by the worktree's own ref (read from the main repository
    # as worktrees/<id>/refs/...), or by any ref a fix moves it to.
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
    alive = own == keep or _reachable(repo, keep)
    assert alive, (
        "Move to Trash deleted refs/worktree/keep with the worktree's note and "
        "%s is on no ref" % keep[:10]
    )
