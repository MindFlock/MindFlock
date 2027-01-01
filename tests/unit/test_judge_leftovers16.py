"""Judge 16: an independent reader's failing tests, one per fault found at
0cb516dae ("judge 15's rulings X1-X5").

Each test has its own MindFlock home (``env`` of test_finished_tidy) and its
own Trash folder (``MINDFLOCK_TRASH_DIR`` from tests/conftest.py: never the
owner's). Run them with ``--basetemp`` under a short temp folder.

Faults, worst first:

1. Loses the person's work. Rewind (and every other "keep first, then
   overwrite" door: PR refresh, a clone session's resume) keeps the working
   tree with ``git add -A`` through a private index. A git clone inside the
   worktree that the outer repository does not track (an agent swapped a
   vendored copy for a real clone of the library) goes into that keep as
   ONE gitlink: none of its files are kept. When the commit being rewound
   to tracks files at those paths, ``git reset --hard`` overwrites them
   inside the nested clone: the agent's uncommitted fix there is in no
   commit, no object store, no folder (test 1).
2. Loses the person's work behind a false promise. Forget it's dialog says
   "Its commits and what was staged stay in <repo>, under Commits kept".
   ``_pin_staged`` writes the note's index with ``git write-tree``, which
   fails on an index with unmerged entries (a merge stopped on a conflict),
   and Forget goes on anyway: the files the person had resolved and staged
   are on nothing once git prunes the note it unlocked (test 2; its
   control, the same with no conflict, passes).
3. Wrong word (W5). ``_gits`` skips ``.venv``/``venv``/``node_modules`` and
   stops at depth 6, so a whole clone there (``pip install -e
   git+…`` clones into ``.venv/src/<name>``) is not seen: the held row says
   "Its commits stay in <repo>, under Commits kept" and Move to Trash's
   dialog doesn't say a clone goes with it, though its unpushed commit
   exists only in that folder (test 3; its control at ``vendor/lib`` passes).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

from backend.web.core import holding
from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401


def _worktree(env, name, branch="", repo=""):
    path = os.path.join(env["root"], name)
    git(repo or env["repo"], "worktree", "add", "-q", "-b", branch or "u/" + name, path)
    return path


def _rec(hid):
    return holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))


def _aged_gc(repo_git):
    """The person's own gc three months on, strict: no reflog left, nothing
    unreachable kept as a loose object."""
    old = time.time() - 100 * 86400
    wt = os.path.join(repo_git, "worktrees")
    for top, dirs, files in os.walk(wt):
        for n in dirs + files:
            os.utime(os.path.join(top, n), (old, old), follow_symlinks=False)
    for args in (
        ["reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all"],
        ["gc", "--quiet", "--prune=now"],
    ):
        subprocess.run(["git", "--git-dir", repo_git, *args], capture_output=True)


def _has(git_dir, obj):
    return (
        subprocess.run(
            ["git", "--git-dir", git_dir, "cat-file", "-e", obj], capture_output=True
        ).returncode
        == 0
    )


def _lib(env):
    lib = os.path.join(str(env["tmp"]), "libsrc")
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "x.c", "orig\n")
    return lib


# --- 1. Rewind over a nested clone ------------------------------------------


def test_1_rewind_overwrites_a_nested_clones_uncommitted_fix_it_never_kept(
    env, monkeypatch
):
    """Steps: a route's checkpoint is taken while the library is vendored
    (``vendor/lib/x.c`` tracked). The agent then drops the vendored copy,
    clones the library into ``vendor/lib`` and fixes ``x.c`` there (not
    committed). The person presses Rewind to here on the checkpoint.

    ``checkpoint.rewind`` calls ``holding.keep_worktree`` ("the worktree as
    it is now ... kept"), whose ``git add -A`` records ``vendor/lib`` as a
    gitlink only, then ``reset --hard`` to the checkpoint, which writes the
    checkpoint's ``x.c`` over the fix inside the nested clone. The fix is in
    no repository and no folder afterwards."""
    from backend.web.core import flight_driver, flights
    from backend.web.core.flight_kinds import checkpoint

    lib = _lib(env)
    w = _worktree(env, "wr")
    sha = commit(w, "vendor/lib/x.c", "orig\n")  # where the checkpoint was taken
    git(w, "rm", "-rq", "vendor")
    git(w, "commit", "-qm", "use a clone of the library instead of the copy")
    nested = os.path.join(w, "vendor", "lib")
    git(w, "clone", "-q", lib, nested)
    write(os.path.join(nested, "x.c"), "the agent's fix, not committed yet\n")
    fix = git(w, "hash-object", "vendor/lib/x.c")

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
    out = checkpoint.rewind(flight, step, {})
    assert out.get("kept"), out

    now = open(os.path.join(nested, "x.c")).read()
    kept = any(
        _has(d, fix)
        for d in (os.path.join(env["repo"], ".git"), os.path.join(nested, ".git"))
    )
    assert now == "the agent's fix, not committed yet\n" or kept, (
        "Rewind wrote the checkpoint's vendor/lib/x.c over the agent's "
        "uncommitted fix in the nested clone (now %r), and its keep %s holds "
        "only a gitlink: the fix (blob %s) is in no repository"
        % (now, out.get("kept"), fix[:10])
    )


# --- 2. Forget and a stopped merge's staged files ---------------------------


def _forget_after_the_trash_is_emptied(env, w):
    rec, err = holding.put(w, "the person deleted the session", repo=env["repo"])
    assert rec and not err, err
    hid = rec["id"]
    _n, err = holding.empty(hid)
    assert not err, err
    # The person empties the (scratch) Trash: the folder and its .trashinfo.
    tp = _rec(hid)["trash_path"]
    shutil.rmtree(tp)
    info = os.path.join(
        os.path.dirname(os.path.dirname(tp)),
        "info",
        os.path.basename(tp) + ".trashinfo",
    )
    os.remove(info)
    assert [r["id"] for r in holding.lost()] == [hid]
    why = holding.forget(hid, holding._name_of(_rec(hid)))
    assert not why, why
    # git's own clean-up of the note Forget unlocked, then a strict gc.
    git(env["repo"], "worktree", "prune")
    _aged_gc(os.path.join(env["repo"], ".git"))


def test_2_forget_drops_the_files_resolved_and_staged_in_a_stopped_merge(env):
    """Steps: in a session the agent merges a branch, hits a conflict in two
    files, resolves one and stages it (``git add``), and stops. The session
    is deleted, its folder moved to the Trash from Left over, and the Trash
    emptied. The row "No longer in the Trash" offers Forget it, whose dialog
    says "Its commits and what was staged stay in <repo>, under Commits
    kept"; the person presses it.

    ``_pin_staged`` runs ``git write-tree`` on a copy of the note's index;
    with unmerged entries it fails and returns nothing, and Forget unlocks
    the note anyway. After git's prune the resolved file is on nothing."""
    w = _worktree(env, "wm")
    base = commit(w, "a.txt", "base\n")
    commit(w, "b.txt", "base b\n")
    git(w, "checkout", "-q", "-b", "side", base)
    commit(w, "a.txt", "side\n")
    side = commit(w, "b.txt", "side b\n")
    git(w, "checkout", "-q", "u/wm")
    git(w, "branch", "-D", "side")
    commit(w, "a.txt", "mine\n")
    commit(w, "b.txt", "mine b\n")
    git(w, "merge", side, check=False)  # stops on the conflicts
    write(os.path.join(w, "a.txt"), "resolved by hand: only staged, never committed\n")
    git(w, "add", "a.txt")
    resolved = git(w, "hash-object", "a.txt")
    assert "b.txt" in git(w, "ls-files", "-u")  # still unmerged

    _forget_after_the_trash_is_emptied(env, w)
    kept = [p["ref"] for p in holding.kept_pins(flat=True)]
    assert _has(os.path.join(env["repo"], ".git"), resolved), (
        "Forget's dialog said what was staged stays under Commits kept; the "
        "file resolved and staged in the stopped merge (blob %s) is gone after "
        "git pruned the note (kept: %r)" % (resolved[:10], kept)
    )


def test_2_control_forget_keeps_what_was_staged_without_a_conflict(env):
    w = _worktree(env, "ws")
    commit(w, "a.txt", "base\n")
    write(os.path.join(w, "a.txt"), "staged, never committed\n")
    git(w, "add", "a.txt")
    staged = git(w, "hash-object", "a.txt")
    _forget_after_the_trash_is_emptied(env, w)
    assert _has(os.path.join(env["repo"], ".git"), staged)


# --- 3. A whole clone the row doesn't see -----------------------------------


def _held_row(env, w):
    rec, err = holding.put(w, "the person deleted the session", repo=env["repo"])
    assert rec and not err, err
    return next(i for i in holding.summary()["items"] if i["id"] == rec["id"])


def _clone_with_a_commit(env, lib, at):
    git(env["tmp"], "clone", "-q", lib, at)
    return commit(at, "x.c", "the agent's fix, committed, never pushed\n")


def test_3_a_clone_in_venv_src_is_said_to_keep_its_commits_in_the_repo(env):
    """Steps: in a session the agent runs ``pip install -e git+<lib>`` (pip
    clones it into ``.venv/src/lib``), fixes the library and commits there
    (no push). Delete the session; Left over's held row reads "Its commits
    stay in <repo>, under Commits kept" and Move to Trash's dialog is the
    plain one (``clone`` False): nothing says the fix exists only in this
    folder and leaves with it when the Trash is emptied."""
    lib = _lib(env)
    w = _worktree(env, "wv")
    _clone_with_a_commit(env, lib, os.path.join(w, ".venv", "src", "lib"))
    row = _held_row(env, w)
    assert row["clone"] and not row["commits"].startswith("Its commits stay in"), (
        "a whole clone with an unpushed commit is in .venv/src/lib, yet the "
        "row says %r (clone=%r)" % (row["commits"], row["clone"])
    )


def test_3_control_the_same_clone_at_vendor_lib_is_named(env):
    lib = _lib(env)
    w = _worktree(env, "wl")
    _clone_with_a_commit(env, lib, os.path.join(w, "vendor", "lib"))
    row = _held_row(env, w)
    assert row["clone"] and "vendor/lib" in row["commits"], row
