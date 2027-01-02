"""Judge 14: an independent reader's failing tests, one per fault found at
fede66f7a ("git's note of a held worktree is locked; judge 13").

Each test has its own MindFlock home (``env`` of test_finished_tidy), its
own Trash folder (``MINDFLOCK_TRASH_DIR`` from tests/conftest.py: never the
owner's) and, where tmux is used, its own socket under the short temp root (tests/short_tmp.py) reached
only as ``tmux -S <that socket>`` with TMUX and TMUX_PANE taken out.

Faults, worst first (the report says each one's kind):

1. V1: "the Trash no longer has it" is read as "not at ``trash_path`` by
   ``os.path.lexists``", so a folder the person takes back out of the Trash
   by hand (test 1), or a Trash MindFlock can't read for one list (test
   1b: ``lexists`` is False on a permission error), counts as emptied: git's
   note is removed (index, HEAD, reflog) and the record folder dropped, so
   the checkout they take back is no git checkout any more.
2. V2: Close and Delete now SIGTERM/SIGKILL what the person started in the
   session's Shell tab with ``nohup … &`` (a job they asked to outlive the
   shell), though ``_reap_marked`` says the Shell tab's programs are the
   person's: never ended, only listed (test 2).
3. V3: a PR refresh moves the PR's local branch off a commit nothing else
   holds (HEAD on another branch, clean tree): no keep, no pin, no word
   (test 3).
4. V1: when the record goes, git's note is removed with the worktree's HEAD
   reflog; a commit only that reflog holds is lost to the person's next
   plain ``git gc`` (git itself would have kept it) (test 4).
5. Keep-before-overwrite keeps the working tree, never the index: a staged
   version edited since is wiped by the refresh's ``reset --hard`` (test 7).
6. By premise, judge 10's tests 3 and 6: a clone's (or a nested clone's)
   only copy of a commit goes into the Trash with no word on its row or in
   the dialog, and is gone when the Trash is emptied (test 6; a worktree's
   is pinned and outlives it).
7. Junk: on Windows the record goes at once ("Recycle Bin" is no path), so a
   Restore from the Recycle Bin puts the folder back into the holding folder
   with no row, and its git note stays locked for ever (test 5).
"""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401
from tests import short_tmp


def _worktree(env, name, branch=""):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch or "u/" + name, path)
    return path


def _record(hid):
    """MindFlock's own record, whatever its state (read() hides none here:
    the file itself, as clear_stuck reads it)."""
    return holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))


def _trash(env, name):
    """Put away, then Move to Trash (the test's own Trash folder) → (record,
    where the folder is in the Trash)."""
    w = _worktree(env, name)
    write(os.path.join(w, "staged.txt"), "staged, never committed\n")
    git(w, "add", "staged.txt")
    write(os.path.join(w, "staged.txt"), "staged, then edited again\n")
    rec, err = holding.put(w, "t", repo=env["repo"])
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    where = _record(rec["id"])["trash_path"]
    assert where.startswith(os.environ["MINDFLOCK_TRASH_DIR"]), where
    return rec, where


# --- 1. V1: a folder taken out of the Trash by hand loses its git note ---------


@pytest.mark.parametrize("to", ["its old place", "the Desktop"])
def test_1_a_folder_taken_back_out_of_the_trash_stays_a_git_checkout(env, to):
    """The person opens their Trash and drags the folder out: back to where
    it lived (``rec["path"]``), or to their Desktop. That is not an emptied
    Trash. Yet the next list (``summary`` → ``clear_stuck``) sees no folder
    at ``trash_path``, takes it for emptied, and ``_finish_notes`` unlocks
    and removes git's note of the worktree: the folder they took back says
    "not a git repository", its staged work (the index) and its HEAD are
    gone, and ``git worktree repair`` has nothing left to repair.

    Steps: worktree with a staged change; Put; Move to Trash; rename the
    folder out of the Trash folder; summary(); git status in it."""
    rec, where = _trash(env, "w-drag-" + to.split()[-1].lower())
    if to == "its old place":
        back = rec["path"]
    else:
        desk = os.path.join(str(env["tmp"]), "Desktop")
        os.makedirs(desk)
        back = os.path.join(desk, rec["name"])
    os.rename(where, back)  # the person's own drag out of the Trash
    holding.summary()  # Left over is opened: the list notices
    if to == "the Desktop":
        # The owner's rule (2027-01-02), over this test's first premise:
        # MindFlock can't tell a folder dragged elsewhere from an emptied
        # Trash, and an emptied Trash asks for nothing. It is forgotten: the
        # folder keeps its files, git's note goes, and its commits and what
        # was staged are kept first, under Commits kept.
        assert _record(rec["id"]) is None
        assert os.path.isfile(os.path.join(back, "staged.txt"))
        assert [p for p in holding.kept_pins(flat=True) if p["from"] == "staged"]
        return
    st = subprocess.run(
        ["git", "-C", back, "status", "--porcelain"], capture_output=True, text=True
    )
    assert st.returncode == 0, (
        "MindFlock removed git's note of a folder the person took back out of "
        "the Trash (%s): %s" % (to, st.stderr.strip())
    )
    staged = git(back, "diff", "--cached", "--name-only")
    assert "staged.txt" in staged.split(), "its staged work is gone"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs modes")
def test_1b_a_trash_that_cant_be_read_for_a_moment_is_not_an_emptied_one(env):
    """The folder is still in the Trash, but MindFlock can't look into the
    Trash for a moment (a network or external Trash that is offline, a Mac
    server started by an app without Full Disk Access, a permission
    changed): ``os.path.lexists`` answers False on that error, so
    ``clear_stuck`` takes the folder for emptied and removes git's note.
    The person's Put Back from the Trash then gives a folder git calls "not
    a git repository": the brief's "a folder still restorable but its note
    already removed" — proved.

    Steps: Put a worktree with staged work; Move to Trash; the Trash's
    ``files`` folder unreadable for one list; readable again; the Trash's
    Put Back (back to held/<id>/<name>); summary(); git status there."""
    rec, where = _trash(env, "w-unread")
    files = os.path.dirname(where)
    os.chmod(files, 0)
    try:
        holding.summary()  # one list while the Trash can't be read
    finally:
        os.chmod(files, 0o700)
    assert os.path.isdir(where), "the folder never left the Trash"
    gone = not os.path.isdir(os.path.dirname(rec["folder"]))
    # The Trash's Put Back, to where it came from (its record folder made
    # again when it went, as a file manager does for a vanished place).
    os.makedirs(os.path.dirname(rec["folder"]), exist_ok=True)
    os.rename(where, rec["folder"])
    holding.summary()
    st = subprocess.run(
        ["git", "-C", rec["folder"], "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    assert st.returncode == 0, (
        "a Trash MindFlock couldn't read for one list was taken for emptied: "
        "git's note went, and the Put Back gives %s" % st.stderr.strip()
    )
    assert (
        not gone and holding.read(rec["id"]) is not None
    ), "and MindFlock dropped its record: the row never comes back"


# --- 2. V2: Close ends a nohup job the person started in the Shell tab --------


JOB = r"""
import os, sys, time
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(120)
"""


def _ps(*args):
    return subprocess.run(
        ["ps", *args], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}
    ).stdout


def _ps_stat(pid):
    """``(ppid, start)`` as sleep._proc_stat gives them, read by ps (so the
    real reaper runs on macOS too, where there is no /proc)."""
    out = _ps("-o", "ppid=,stat=", "-p", str(pid)).split()
    if len(out) < 2 or out[1].startswith("Z"):
        return None
    start = _ps("-o", "lstart=", "-p", str(pid)).strip()
    if not start:
        return None
    return int(out[0]), int(time.mktime(time.strptime(start, "%a %b %d %H:%M:%S %Y")))


@pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)
def test_2_a_close_never_ends_a_nohup_job_the_person_started_in_the_shell_tab(
    monkeypatch,
):
    """The person types ``nohup ./long-job &`` in the session's Shell tab: a
    job they asked to outlive the shell. They Close the session. The close
    (``_step_shell`` → ``_end_shell``, new this round, for Close as well as
    Delete) reads the Shell tab's process tree before the kill and, once
    the hangup is past, SIGTERMs then SIGKILLs everything of it still
    running: the person's job ends. ``_reap_marked``'s own rule: "The Shell
    tab's (which "shell") is the person's: never ended, only listed"; and
    judge 6's: a job that left the tree is left running and listed.

    Steps: scratch tmux server; a shell session; ``nohup python3 job.py &``
    in it; session_teardown._step_shell on a Teardown naming it (the tree
    read by ps where /proc is missing)."""
    from backend.web.core import session_reap as sr
    from backend.web.core import session_teardown as st
    from backend.web.core import sleep as _sleep

    base = short_tmp.mkdtemp("j14v2")
    sock = os.path.join(base, "s.sock")
    tenv = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*args, check=True):
        return subprocess.run(
            ["tmux", "-S", sock, *args],
            env=tenv,
            capture_output=True,
            text=True,
            check=check,
        )

    def has(name):
        return tmux("has-session", "-t", "=" + name, check=False).returncode == 0

    def tree(name):
        out = tmux(
            "list-panes", "-s", "-t", "=" + name, "-F", "#{pane_pid}", check=False
        )
        roots = [int(x) for x in out.stdout.split() if x.isdigit()]
        kids = {}
        for line in _ps("-A", "-o", "pid=,ppid=").splitlines():
            p = line.split()
            if len(p) == 2:
                kids.setdefault(int(p[1]), []).append(int(p[0]))
        found, todo = [], list(roots)
        while todo:
            pid = todo.pop()
            s = _ps_stat(pid)
            if s is not None and pid not in [f for f, _ in found]:
                found.append((pid, s[1]))
                todo.extend(kids.get(pid, ()))
        return found

    monkeypatch.setattr(_sleep, "_proc_stat", _ps_stat)
    monkeypatch.setattr(_sleep, "_pane_tree", tree)
    monkeypatch.setattr(st, "_tmux_gone", lambda name: not has(name))
    monkeypatch.setattr(st, "_tmux_live", has)
    monkeypatch.setattr(st, "_namesake", lambda r: False)
    monkeypatch.setattr(st, "_reap_marked", lambda record, which: None)
    monkeypatch.setattr(sr, "_left_path", lambda: os.path.join(base, "left.json"))
    from backend.web.core import removals

    signalled = []
    real_end = removals.end

    def end(pid, sig, why):
        signalled.append(pid)
        return real_end(pid, sig, why)

    monkeypatch.setattr(removals, "end", end)

    class _Srv:
        def _kill_shell_session(self, title):
            tmux("kill-session", "-t", "=j14_shell", check=False)

    pid = 0
    try:
        tmux("new-session", "-d", "-s", "j14_shell", "-c", base, "/bin/sh")
        script, pidfile = os.path.join(base, "job.py"), os.path.join(base, "job.pid")
        with open(script, "w") as fh:
            fh.write(JOB)
        tmux(
            "send-keys",
            "-t",
            "=j14_shell:",
            "nohup %s %s %s >/dev/null 2>&1 &" % (sys.executable, script, pidfile),
            "Enter",
        )
        for _ in range(100):
            if os.path.exists(pidfile) and open(pidfile).read().strip():
                pid = int(open(pidfile).read())
                break
            time.sleep(0.1)
        assert pid, "the person's job never started"
        assert pid in [p for p, _ in tree("j14_shell")]
        record = st.Teardown(title="j14", shell_tmux="j14_shell", worktree=base)
        st._step_shell(record, _Srv())
        time.sleep(0.5)
        assert not has("j14_shell")
        assert pid not in signalled, "MindFlock itself signalled the person's job"
        assert _ps_stat(pid) is not None, (
            "the close ended the person's nohup job in the Shell tab (the "
            "Shell tab's programs are the person's: never ended, only listed)"
        )
    finally:
        if pid and _ps_stat(pid) is not None:
            os.kill(pid, signal.SIGKILL)  # this test's own scratch job
        tmux("kill-server", check=False)
        shutil.rmtree(base, ignore_errors=True)


# --- 3. V3: a PR refresh moves a branch off a commit nothing else holds -------


def test_3_a_pr_refresh_never_moves_the_branch_off_a_commit_only_it_holds(env):
    """A PR's checkout from an earlier run: its agent committed on the PR's
    branch (unpushed), then switched to a branch of its own and left the
    tree clean. The PR refresh (``_checkout_pr_head``) asks ``needs_keep``
    about HEAD only: HEAD is held by the other branch and is in the PR
    head's history, so nothing is kept; ``checkout -B <head_ref> <sha>`` then
    moves the PR branch off the agent's commit. No ref holds it (only the
    branch's reflog, which git expires), Commits kept doesn't list it, and
    nobody is told. The clone resume got ``pin_tip``/``may_move_branch``
    for this very case this round; this site did not.

    Steps: an upstream with refs/pull/7/head; a clone with the PR branch and
    a local commit on it; another branch checked out; _checkout_pr_head."""
    from backend.ticket_ingestion import pr_provisioner as pp

    up = env["repo"]
    git(up, "checkout", "-q", "-b", "feature")
    pr_sha = commit(up, "pr.txt", "the PR\n")
    git(up, "update-ref", "refs/pull/7/head", pr_sha)
    git(up, "checkout", "-q", "main")
    d = os.path.join(str(env["tmp"]), "pr-7")
    subprocess.run(["git", "clone", "-q", up, d], check=True)
    git(d, "checkout", "-q", "-b", "feature", pr_sha)
    mine = commit(d, "agent.txt", "the agent's unpushed commit\n")
    git(d, "checkout", "-q", "-b", "try-another-way", pr_sha)
    assert git(d, "status", "--porcelain") == ""
    pr = types.SimpleNamespace(number=7, head_ref="feature", head_sha=pr_sha)
    asyncio.run(
        pp.PRProvisioner._checkout_pr_head(None, pr, __import__("pathlib").Path(d))
    )
    held_by = git(d, "for-each-ref", "--contains", mine, "--format=%(refname)")
    assert held_by, (
        "the PR refresh moved %s off the agent's commit %s and no ref holds it "
        "now (only an expiring reflog)" % ("feature", mine[:8])
    )


# --- 4. V1: the worktree's own reflog goes with its note ----------------------


def test_4_a_commit_only_the_worktrees_reflog_holds_outlives_the_record(env):
    """git keeps a commit the worktree's HEAD reflog names (gc counts every
    worktree's reflog), for 30 days at least, and a note whose folder is
    gone for 3 months more. When a trashed record goes, ``_finish_notes``
    pins HEAD, refs/worktree, refs/bisect and in-progress heads, then
    removes the note — and with it ``logs/HEAD``. A commit only that reflog
    holds (an agent's commit on a detached HEAD it then switched away from)
    is unreachable at once: the person's own plain ``git gc --prune=now``
    (no reflog expiry) takes it.

    Control first: the same plain gc keeps it while the note is there."""
    repo = env["repo"]
    w = _worktree(env, "w-reflog")
    git(w, "checkout", "-q", "--detach")
    only = commit(w, "r.txt", "only the worktree's reflog has this\n")
    git(w, "checkout", "-q", "u/w-reflog")
    git(repo, "gc", "--quiet", "--prune=now")  # the control: still there
    assert git(repo, "cat-file", "-t", only) == "commit"
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_record(rec["id"])["trash_path"])  # the person empties the Trash
    holding.summary()
    # Rewritten again (the owner's rule, 2027-01-02): an emptied Trash is
    # forgotten by itself and git's note goes with it, but only after every
    # commit its HEAD reflog names is pinned. The person's plain gc keeps
    # the commit.
    assert _record(rec["id"]) is None
    note = os.path.join(repo, ".git", "worktrees", "w-reflog")
    assert not os.path.isdir(note), "git's note of the worktree stayed"
    assert only in [p["sha"] for p in holding.kept_pins(flat=True)]
    git(repo, "gc", "--quiet", "--prune=now")
    got = subprocess.run(
        ["git", "-C", repo, "cat-file", "-e", only + "^{commit}"], capture_output=True
    )
    assert got.returncode == 0, (
        "the commit only the worktree's reflog held went with git's note: a "
        "plain git gc took it"
    )


# --- 5. Junk: Windows' Recycle Bin is no path, so the record goes at once ----


def test_5_a_folder_restored_from_the_recycle_bin_comes_back_as_a_row(env, monkeypatch):
    """Windows: ``os_trash._move_windows`` answers "Recycle Bin", which is no
    absolute path, so ``_empty`` drops the record at once (no "trashed"
    record, ``_finish_notes`` never runs). The Recycle Bin's Restore puts the
    folder back where it came from — held/<id>/<name> — and it has no row
    in Left over (no Put back, no Move to Trash); git's note of it stays
    locked "put away by MindFlock" for ever. The docstring says "the row
    comes back with it".

    Steps: Put; Move to Trash with os_trash.move standing in for Windows
    (one rename into a scratch bin, answer "Recycle Bin"); rename it back;
    summary()."""
    from backend.web.core import os_trash

    bin_ = os.path.join(str(env["tmp"]), "bin")
    os.makedirs(bin_)

    def windows_move(path, why):
        os.rename(path, os.path.join(bin_, "x"))
        return "Recycle Bin", ""

    w = _worktree(env, "w-win")
    rec, _ = holding.put(w, "t", repo=env["repo"])
    monkeypatch.setattr(os_trash, "move", windows_move)
    assert holding.empty(rec["id"])[1] == ""
    os.makedirs(os.path.dirname(rec["folder"]), exist_ok=True)
    os.rename(os.path.join(bin_, "x"), rec["folder"])  # the Recycle Bin's Restore
    ids = [i["id"] for i in holding.summary()["items"]]
    assert rec["id"] in ids, (
        "the folder the Recycle Bin restored sits in the holding folder with "
        "no row in Left over"
    )


# --- 6. by premise, judge 10's tests 3 and 6: a clone's commits, unsaid -------


@pytest.mark.parametrize("shape", ["held clone", "clone nested in a worktree"])
def test_6_trashing_a_clone_with_commits_found_nowhere_else_says_so(env, shape):
    """Judge 10's tests 3 and 6 fail "by premise" (``loose_count`` is gone),
    but their loss is hidden, not gone. A worktree's commits are pinned in
    its repository at Move to Trash and outlive the emptied Trash; a clone's
    (a clone-strategy session, a PR clone), or a clone an agent made inside
    a worktree (vendor/lib), live only in its own .git: they go with the
    folder, the row says nothing of them, and the dialog says only "Moves
    it to the Trash. It leaves your disk when you empty the Trash." When the
    person empties their Trash, the agent's unpushed commit is gone, and
    nothing ever said the folder held the only copy.

    Steps: a clone with a commit its remote lacks (detached HEAD), held; or
    a worktree with such a clone in vendor/lib, held; Left over's row; Move
    to Trash; the person empties the Trash."""
    up = env["repo"]
    if shape == "held clone":
        folder = os.path.join(env["root"], "clone-s")
        subprocess.run(["git", "clone", "-q", up, folder], check=True)
        git(folder, "checkout", "-q", "--detach")
        only = commit(folder, "fix.txt", "the agent's fix, never pushed\n")
        rec, err = holding.put(folder, "t", kind="deleted")
        inside = os.path.join(rec["folder"]) if rec else ""
    else:
        folder = _worktree(env, "w-vendor")
        lib = os.path.join(folder, "vendor", "lib")
        subprocess.run(["git", "clone", "-q", up, lib], check=True)
        only = commit(lib, "patch.txt", "the agent's library patch, never pushed\n")
        rec, err = holding.put(folder, "t", repo=up, kind="deleted")
        inside = os.path.join(rec["folder"], "vendor", "lib") if rec else ""
    assert rec and not err, err
    assert git(inside, "cat-file", "-t", only) == "commit"
    row = [i for i in holding.summary()["items"] if i["id"] == rec["id"]][0]
    told = "commit" in " ".join(str(v) for v in row.values()).lower()
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_record(rec["id"])["trash_path"])  # the person empties the Trash
    holding.summary()
    kept = only in {p["sha"] for p in holding.kept_pins()}
    assert told or kept, (
        "the %s held the only copy of commit %s: its row never said so, Move "
        "to Trash kept nothing, and the emptied Trash took it" % (shape, only[:8])
    )


# --- 7. keep-before-overwrite keeps the working tree, never the index ---------


def test_7_a_pr_refresh_keeps_the_staged_version_it_wipes(env):
    """``keep_worktree`` commits the working tree through a private index
    (``read-tree HEAD`` + ``add -A``): a file staged at one version and
    edited again since is kept at its working-tree version only. The PR
    refresh's ``reset --hard`` then wipes the real index, and the staged
    version (``git add -p`` of half a change, then more editing) is on no
    ref: a dangling blob git's next gc takes. ``git stash`` would have kept
    both.

    Steps: a PR checkout on its branch; stage version A of a file, edit it
    to B; _checkout_pr_head; is blob A reachable from any ref?"""
    from pathlib import Path

    from backend.ticket_ingestion import pr_provisioner as pp

    up = env["repo"]
    git(up, "checkout", "-q", "-b", "feature")
    pr_sha = commit(up, "pr.txt", "the PR\n")
    git(up, "update-ref", "refs/pull/8/head", pr_sha)
    git(up, "checkout", "-q", "main")
    d = os.path.join(str(env["tmp"]), "pr-8")
    subprocess.run(["git", "clone", "-q", up, d], check=True)
    git(d, "checkout", "-q", "-b", "feature", pr_sha)
    write(os.path.join(d, "notes.txt"), "A: the half I staged on purpose\n")
    git(d, "add", "notes.txt")
    staged = git(d, "rev-parse", ":notes.txt")
    write(os.path.join(d, "notes.txt"), "B: then I tried something else\n")
    pr = types.SimpleNamespace(number=8, head_ref="feature", head_sha=pr_sha)
    asyncio.run(pp.PRProvisioner._checkout_pr_head(None, pr, Path(d)))
    assert [p for p in holding.kept_pins() if p["from"] == "pr-refresh"]
    objs = git(d, "rev-list", "--objects", "--all").split()
    assert staged in objs, (
        "the refresh kept the working tree (B) and wiped the index: the staged "
        "version A (%s) is on no ref" % staged[:8]
    )
