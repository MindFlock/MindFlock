"""Judge 15: an independent reader's failing tests, one per fault found at
82b2fdef9 ("judge 14's rulings W1-W5").

Each test has its own MindFlock home (``env`` of test_finished_tidy), its
own Trash folder (``MINDFLOCK_TRASH_DIR`` from tests/conftest.py: never the
owner's). Run them with ``--basetemp`` under a short temp folder.

Faults, worst first (the report says each one's kind):

1. W3: every "is this commit still held?" check (``_held_locally`` in
   move_branch, ``_keep_tip``, Drop's ``_pin_only``) trusts any ref under
   ``refs/mindflock/*``. A flight's checkpoint ref
   (``refs/mindflock/flights/<fid>/<sid>``) is one, and MindFlock deletes
   it by itself when the person removes the finished route
   (``checkpoint.forget``, no check). So a branch moved off a commit only a
   checkpoint holds is not pinned, and removing the route takes the last
   ref: the commit is gone at the next gc (test 1).
2. W1: Forget is offered for a folder MindFlock can't see, including one
   that IS in the Trash (Windows: every row from the start, "in the Recycle
   Bin, where MindFlock can't see it"), with "nothing is lost by it". The
   press removes git's note: the folder the person restores is no git
   checkout any more (even after ``git worktree repair``), and what was
   only staged in it is gone (test 2).
3. V1: Put refuses a repository with linked worktrees living outside it
   only while their folder is on disk: one in the Trash doesn't count, so
   the repository is put away (and can go to the Trash) with that
   worktree's note and its pins inside it (test 3).
4. Junk: one Forget leaves one Commits kept row per amended commit of the
   worktree's reflog (40 amends: 40 rows, 40 Drops; no Drop all) (test 4).
5. Junk (W2): Claude Code runs every Bash-tool command in a session of its
   own, so ``detached_in`` takes all the agent's own background commands
   for jobs detached on purpose: no Close, Delete or reap ends them; they
   keep running and writing into the moved folder, one set per session
   (test 5).

``test_1_control`` passes: the same move with no checkpoint ref pins the
commit, so test 1 fails only because of the checkpoint ref.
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
    subprocess.run(
        [
            "git",
            "--git-dir",
            repo_git,
            "reflog",
            "expire",
            "--expire=now",
            "--expire-unreachable=now",
            "--all",
        ],
        capture_output=True,
    )
    subprocess.run(
        ["git", "--git-dir", repo_git, "gc", "--quiet", "--prune=now"],
        capture_output=True,
    )


def _has(repo_git, sha):
    return (
        subprocess.run(
            ["git", "--git-dir", repo_git, "cat-file", "-e", sha + "^{commit}"],
            capture_output=True,
        ).returncode
        == 0
    )


# --- 1. a checkpoint ref counts as a hold, and MindFlock deletes it itself ----


def test_1_a_commit_only_a_flight_checkpoint_holds_is_lost_when_the_route_goes(env):
    """W3's door (``move_branch``) pins a branch's old tip "unless ... a
    refs/mindflock ref holds it". A flight's checkpoint stop records the
    session's HEAD under ``refs/mindflock/flights/<fid>/<sid>``; when the
    person later removes the finished route (DELETE /api/flights/<id>),
    ``checkpoint.forget`` deletes that ref with no look at what else holds
    the commit.

    Steps: a flight's checkpoint stop records the agent's last commit T on
    its branch; the branch is moved (a PR refresh onto the force-pushed PR
    head, a resume, a branch tidy): T is "held" by the checkpoint ref, so
    nothing is pinned and Commits kept has no row; the person removes the
    finished route: T is on no ref, and the next gc deletes it."""
    from backend.web.core.flight_kinds import checkpoint

    repo = env["repo"]
    git(repo, "checkout", "-q", "-b", "u/agent")
    t = commit(repo, "agent.txt", "the agent's last commit\n")
    git(repo, "checkout", "-q", "main")
    flight = {
        "id": "f1",
        "step_states": {"s1": {"detail": {"repo": os.path.join(repo, ".git")}}},
    }
    ref = checkpoint.ref_of(flight, {"id": "s1"})
    git(repo, "update-ref", ref, t)  # what the checkpoint stop records

    ok, why = holding.move_branch(
        repo, "u/agent", "main", "the PR was refreshed", how="ref", label="pr-refresh"
    )
    assert ok, why
    # The person removes the finished route (flight_driver.remove).
    assert checkpoint.forget(flight) == 1
    _aged_gc(os.path.join(repo, ".git"))
    assert _has(os.path.join(repo, ".git"), t), (
        "the agent's commit was held only by a flight's checkpoint ref, which "
        "MindFlock deleted when the route was removed: nothing kept it"
    )


def test_1_control_with_no_checkpoint_ref_the_commit_is_pinned(env):
    repo = env["repo"]
    git(repo, "checkout", "-q", "-b", "u/agent")
    t = commit(repo, "agent.txt", "the agent's last commit\n")
    git(repo, "checkout", "-q", "main")
    ok, why = holding.move_branch(
        repo, "u/agent", "main", "the PR was refreshed", how="ref", label="pr-refresh"
    )
    assert ok, why
    _aged_gc(os.path.join(repo, ".git"))
    assert _has(os.path.join(repo, ".git"), t)
    assert any(p["sha"] == t for p in holding.kept_pins())


# --- 2. Forget of a folder that is in the Trash breaks it ---------------------


def test_2_forget_of_a_folder_still_in_the_recycle_bin_breaks_its_checkout(
    env, monkeypatch
):
    """Windows: a worktree moved to the Recycle Bin is a "No longer in the
    Trash" row from the start ("in the Recycle Bin, where MindFlock can't
    see it") with Forget it and Forget all, whose title says its commits
    are kept first and the code comment says nothing is lost. The folder is
    in the Recycle Bin all along. Forget removes git's note (its HEAD, its
    index); the person then Restores it from the Recycle Bin (back to where
    MindFlock put it): it is no git checkout any more, even after ``git
    worktree repair``, what was only staged in it is gone after a gc, and
    no row lists the folder now lying in the holding folder.

    The same happens on macOS/Linux to a folder dragged out of the Trash
    (the row says "moved") or a Trash MindFlock can't read for a moment."""
    from backend.web.core import os_trash

    repo = env["repo"]
    w = _worktree(env, "w-bin")
    commit(w, "a.txt", "committed\n")
    write(os.path.join(w, "staged.txt"), "staged, never committed\n")
    git(w, "add", "staged.txt")
    write(os.path.join(w, "staged.txt"), "staged, then edited again\n")
    staged_blob = git(w, "rev-parse", ":staged.txt")
    rec, err = holding.put(w, "t", repo=repo)
    assert rec and not err, err
    bin_ = os.path.join(str(env["tmp"]), "recycle-bin-stand-in")
    os.makedirs(bin_)

    def _recycle(folder, why):
        os.rename(folder, os.path.join(bin_, "w-bin"))  # where Windows keeps it
        return "Recycle Bin", ""

    monkeypatch.setattr(os_trash, "move", _recycle)
    assert holding.empty(rec["id"])[1] == ""
    # No row (the owner's rule, 2027-01-02); the API's Forget still names
    # it, and for a Recycle Bin MindFlock can't look in, git's note stays.
    assert holding.summary()["lost"] == []
    rows = [r for r in holding.lost() if r["id"] == rec["id"]]
    assert rows, "a Recycle Bin record, kept"
    assert holding.forget(rec["id"], rows[0]["name"]) == ""

    # The person Restores it from the Recycle Bin: back where it was taken from.
    os.makedirs(os.path.dirname(rec["folder"]), exist_ok=True)
    os.rename(os.path.join(bin_, "w-bin"), rec["folder"])
    subprocess.run(
        ["git", "-C", repo, "worktree", "repair", rec["folder"]], capture_output=True
    )
    st = subprocess.run(
        ["git", "-C", rec["folder"], "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    assert st.returncode == 0, (
        "Forget of a folder that was in the Recycle Bin all along: restored, "
        "it is no git checkout any more (%s)" % st.stderr.strip()
    )
    _aged_gc(os.path.join(repo, ".git"))
    assert (
        subprocess.run(
            ["git", "-C", repo, "cat-file", "-e", staged_blob], capture_output=True
        ).returncode
        == 0
    ), "what was only staged in it is gone"


# --- 3. a repository whose worktree is in the Trash is put away ---------------


def test_3_put_takes_a_repository_whose_worktree_is_in_the_trash(env):
    """The claim: Put refuses a folder whose repositories keep linked
    worktrees living outside it. ``_outside_checkouts`` counts a worktree
    only while ``os.path.lexists`` its folder; one MindFlock moved to the
    Trash is not there, so its repository (a clone-strategy session's
    clone, a base clone) is put away — with that worktree's git note
    (index, HEAD) and its pins (refs/mindflock/… live in the repository)
    inside it. Commits kept still lists those pins "in" a repository that
    is now in the holding folder (or, after its own Move to Trash, gone),
    and a Put Back of the worktree from the Trash gives a broken checkout.

    Steps: a clone C with a linked worktree W beside it; W is put away and
    moved to the Trash; C is removed: it is put away."""
    clone = os.path.join(env["root"], "clone")
    git(env["tmp"], "clone", "-q", env["repo"], clone)
    w = _worktree(env, "w-of-clone", repo=clone)
    commit(w, "w.txt", "the worktree's own commit\n")
    rec, err = holding.put(w, "t", repo=clone)
    assert rec and not err, err
    # While W is held, C is refused (W lives outside it): the claim works.
    assert holding.put(clone, "the session was deleted")[0] is None
    assert holding.empty(rec["id"])[1] == ""
    assert os.path.isdir(os.path.join(clone, ".git", "worktrees", "w-of-clone"))

    rec2, err2 = holding.put(clone, "the session was deleted")
    assert (
        rec2 is None and err2
    ), "the clone was put away though a worktree of it is in the Trash: its " "git note and its pins went with it (%s)" % (
        rec2 or {}
    ).get(
        "folder"
    )


# --- 4. Forget turns every amend into its own Commits kept row ----------------


def test_4_forget_leaves_one_commits_kept_row_per_amend(env):
    """Forget pins every independent tip of the worktree's HEAD reflog, each
    as its own ref and its own row under Commits kept (``reflog-1`` ...
    ``reflog-N``), each with its own Drop and its own dialog; there is no
    Drop all. Every ``commit --amend`` (and every rebase) an agent made
    leaves one such tip. git itself would have let them go after 30 days
    (gc.reflogExpireUnreachable); MindFlock keeps them for ever, as rows.

    Steps: an agent amends its commit 40 times; Delete; Move to Trash;
    empty the Trash; Forget it: 40 rows "was forgotten; its checkout had
    been on this commit (its reflog)", 40 presses to clear. Junk: the
    owner's "i hate how much junk i am seeing"."""
    repo = env["repo"]
    w = _worktree(env, "w-amend")
    commit(w, "f.txt", "v0\n")
    for i in range(40):
        write(os.path.join(w, "f.txt"), "v%d\n" % (i + 1))
        git(w, "commit", "-q", "-a", "--amend", "-m", "amend %d" % i)
    rec, err = holding.put(w, "t", repo=repo)
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])  # the person empties the Trash
    holding.summary()  # forgotten by itself (the owner's rule, 2027-01-02)
    assert _rec(rec["id"]) is None
    rows = [p for p in holding.kept_pins() if p["from"] == "reflog"]
    assert len(rows) <= 1, (
        "one Forget left %d rows under Commits kept, one per amended commit, "
        "each to be dropped by hand" % len(rows)
    )


# --- 5. the agent's own background commands count as "detached on purpose" ----


def test_5_an_agents_tool_command_is_never_ended_by_close_or_delete(tmp_path):
    """``session_reap.detached_in`` calls a process "detached on purpose"
    (never signalled by a Close, a Move, a Delete, nor the agent pane's
    reap) when it is in another session than the pane's. Claude Code runs
    EVERY Bash-tool command in a session of its own (Node's ``spawn(...,
    {detached: true})`` = setsid; on this machine the agent's tool shell is
    its own session leader while its MCP servers share the pane's). So all
    an agent left running from its tool — a test watcher, a build loop, a
    background job — and everything it started survive every Close and
    Delete of the session, keep writing into the folder that moved into the
    holding folder (and into the Trash), and pile up, one set per session.

    Here: a pane root runs an "agent", which runs a tool command the way
    Claude Code does (new session) that loops writing a file. The pane
    tree's capture marks it detached: the reap won't end it."""
    from backend.web.core import session_reap

    out = tmp_path / "written-after-close.txt"
    agent = (
        "import subprocess, sys, time\n"
        "subprocess.Popen(['/bin/sh', '-c', 'while :; do date >> %s; sleep 1; done'],"
        " start_new_session=True)\n"
        "time.sleep(60)\n" % out
    )
    root = subprocess.Popen(
        ["/bin/sh", "-c", 'exec "$0" -c "$1"', os.sys.executable, agent],
        start_new_session=True,  # the pane's own session, as tmux makes it
    )
    try:
        deadline = time.time() + 10
        cap = {}
        while time.time() < deadline:
            cap = session_reap.capture([root.pid])
            if len(cap.get("tree") or ()) >= 3:
                break
            time.sleep(0.2)
        tree = {int(r["pid"]) for r in cap.get("tree") or ()}
        assert len(tree) >= 3, cap  # agent, its tool shell, the tool's sleep
        detached = set(cap.get("detached") or ())
        assert not (tree - {root.pid}) & detached, (
            "the agent's own tool command is taken for a job the person "
            "detached on purpose: no Close or Delete ever ends it"
        )
    finally:
        # Every process this test started, by its process group (the tool
        # command's own session is its own group), then by pid.
        pids = {int(r["pid"]) for r in (cap.get("tree") or ())} | {root.pid}
        for p in sorted(pids, reverse=True):
            for kill in (os.killpg, os.kill):
                try:
                    if kill is os.kill or os.getpgid(p) == p:
                        kill(p, 9)
                except OSError:
                    pass
        root.wait(timeout=5)
