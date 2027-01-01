"""The seventh judge of the leftover cleanup (frozen at ac8e485c6): each test
here fails on that commit and names what a person loses, or what it ends
or says wrongly.

The promise is ~/mindflock-v1/v1/build/briefs/w144-leftovers-simple.md (its
seven rules). Everything runs in scratch homes and scratch repositories
under the short temp root (tests/short_tmp.py); the only process ever signalled is one this file
started itself.

Loses the person's work:

1. A tracked file whose bytes a git clean filter hides (a notebook's
   outputs stripped by its filter, an LFS-style filter) is "clean" to git,
   so the tidy removes the folder by itself and those bytes exist nowhere.
2. A Put it away stopped before its removal, then the person kept working
   in the folder (it is listed as theirs in Left over): Reopen moves their
   newer work into ``kept-work/left-behind`` with a note saying MindFlock
   doesn't need it, and gives them back the older pinned copy.

Says "nothing runs here" when it can't tell (rule 1, rule 5):

3. The Mac's reading (one ``lsof``) never reads a program's arguments, so
   an editor opened on a file in the folder from elsewhere (``nano
   <folder>/notes.txt``, ``code <folder>``) is "nothing runs".
4. A process reading up to 20 s old is taken as fresh right before the
   removal: a program the person started in the folder 10 s ago is not
   seen and its folder goes.

Changes the person's folder without their word:

5. With cleanup off, settle() writes back a tracked file the person deleted
   in a Put it away folder that stopped before its removal (their
   uncommitted work), though "cleanup off: marks taken back only".

Ends something rule 4 says it leaves running:

6. An editor or a multiplexer in the pane's tree is ended like any other
   program (rule 4: "a server program, an editor, a multiplexer, or anything
   that left the tree is left running and listed").

Leaves the reopened folder wrong (nothing lost):

7. A tidy whose git removal was cut after ``.env`` went: Reopen mends the
   tracked files but never copies the ``.env`` back from the main checkout,
   though the mark's ``from_main`` says to.
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

from backend.web.core import disk_ledger as dl
from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import removals
from backend.web.core import session_reap
from backend.web.core import worktree_gc as gc
from tests import short_tmp

# --------------------------------------------------------------- scratch home


def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def read(path):
    with open(path) as f:
        return f.read()


def commit(cwd, name, text="x\n"):
    write(os.path.join(str(cwd), name), text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)


@pytest.fixture
def home(monkeypatch):
    base = short_tmp.mkdtemp("j7h-")
    h = os.path.join(base, "home")
    os.makedirs(h)
    gcfg = os.path.join(base, "gitconfig")
    with open(gcfg, "w") as f:
        f.write(
            "[gc]\n\tauto = 0\n\tautoDetach = false\n[maintenance]\n\tautoDetach = false\n"
        )
    monkeypatch.setenv("MINDFLOCK_HOME", h)
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", os.path.join(base, "assistant"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", gcfg)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.com")
    gc._caches.clear()
    monkeypatch.setattr(ft, "_restored", {})
    monkeypatch.setattr(ft, "_before_remove", None)
    store = os.path.join(h, "recently_closed.json")
    monkeypatch.setattr(rc, "_path_fn", lambda: (lambda: store))
    srv = sys.modules.get("backend.web.server")
    if srv is not None:
        monkeypatch.setattr(srv, "_recently_closed_path", lambda: store)
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "README", "hello\n")
    root = gc.worktrees_root()
    os.makedirs(root, exist_ok=True)
    assert gc.strictly_under(root, h), root  # never the real ~/.mindflock
    assert gc.strictly_under(gc.kept_root(), h), gc.kept_root()
    yield {"base": base, "home": h, "repo": repo, "root": root}
    shutil.rmtree(base, ignore_errors=True)


def closed(env, name):
    """An agent's worker, closed an hour ago, with one commit on its branch."""
    path = os.path.join(env["root"], "u", name)
    branch = "u/" + name
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path, "main")
    commit(path, name + ".txt", "work of %s\n" % name)
    at = dt.datetime.fromtimestamp(time.time() - 3600).astimezone().isoformat()
    entry = {
        "id": name + "-1",
        "title": name,
        "branch": branch,
        "folder": path,
        "closed_at": at,
        "data": {
            "title": name,
            "spawned": True,
            "worktree": {
                "repo_path": env["repo"],
                "worktree_path": path,
                "branch_name": branch,
            },
        },
    }
    rc.update(lambda items: items + [entry])
    return entry, path


def stored(entry_id):
    return next(e for e in rc._load_recently_closed() if e["id"] == entry_id)


def no_programs():
    u = gc.Usage()
    u.procs = lambda p: ""
    return u


class Killed(BaseException):
    """The server process dies here (a kill, a crash, the power)."""


def stop_before_removal(monkeypatch, entry, *, person=False):
    def die(_path):
        raise Killed()

    monkeypatch.setattr(ft, "_before_remove", die)
    with pytest.raises(Killed):
        ft.tidy(entry, no_programs(), person=person)
    monkeypatch.setattr(ft, "_before_remove", None)


# ------------------------------- 1. bytes a clean filter hides from git status


def test_a_tracked_file_whose_bytes_a_clean_filter_hides_is_not_removed(home):
    """nbstripout-style: the clean filter drops a notebook's outputs, so
    ``git status`` (and ``git worktree remove`` without --force) calls the
    folder clean while the outputs on disk exist only in it. The tidy
    removes it by itself; Reopen rebuilds the notebook without them.

    MindFlock knows this case (``finished_tidy.filtered_only_here``, used by
    come_home) but neither ``check`` nor ``may_go`` asks it."""
    repo = home["repo"]
    git(repo, "config", "filter.strip.clean", "sed -e /OUTPUT/d")
    git(repo, "config", "filter.strip.smudge", "cat")
    commit(repo, ".gitattributes", "*.ipynb filter=strip\n")
    commit(repo, "nb.ipynb", "cell: train()\n")
    entry, path = closed(home, "f1")
    nb = os.path.join(path, "nb.ipynb")
    with open(nb, "a") as f:
        f.write("OUTPUT: accuracy 0.93 after 6 hours of training\n")
    # The agent's `git add -A && git commit`: the stripped blob is the same,
    # the index takes the file's new size, and the outputs stay on disk.
    git(path, "add", "nb.ipynb")
    assert git(path, "status", "--porcelain") == ""  # git calls it clean

    res = ft.tidy(entry, no_programs())

    assert os.path.isfile(nb) and "OUTPUT: accuracy 0.93" in read(nb), (
        "the folder went by itself (%r) with the notebook's outputs, which "
        "exist nowhere else: the clean filter hides them from git status" % res
    )


# --------------- 2. Reopen after a stopped Put it away, the person worked since


def test_reopen_keeps_what_the_person_wrote_after_a_put_away_stopped(home, monkeypatch):
    """Put it away pins the uncommitted edit and dies before its removal.
    The folder stands and is listed as the person's in Left over, so they
    go on editing it. A pass cannot settle it (the pin no longer matches),
    so Reopen sets the folder aside and rebuilds it from the OLD pin: their
    newer text is in kept-work/left-behind under a note that says MindFlock
    doesn't need it, and the reopened session has the older one."""
    entry, path = closed(home, "p1")
    work = os.path.join(path, "p1.txt")
    write(work, "first draft, uncommitted\n")
    stop_before_removal(monkeypatch, entry, person=True)
    assert os.path.isdir(path) and ft.half_away(stored("p1-1"))

    write(work, "second draft, written after the stop: the one that counts\n")
    ft.pass_once(rc._load_recently_closed(), no_programs())
    ft.bring_back(stored("p1-1"))

    left = os.path.join(gc.kept_root(), ft.LEFT_SUBDIR)
    notes = []
    for dirpath, _dirs, files in os.walk(left):
        if "README.txt" in files:
            notes.append(read(os.path.join(dirpath, "README.txt")).strip())
    assert (
        read(work) == "second draft, written after the stop: the one that counts\n"
    ), (
        "Reopen gave back %r; the person's newer text was moved under %s "
        "with this note: %r" % (read(work), left, notes)
    )


# ------------------------- 3. the Mac's reading never sees a program's arguments


@pytest.mark.skipif(not shutil.which("lsof"), reason="the lsof reader needs lsof")
def test_the_lsof_reading_sees_an_editor_opened_on_a_file_in_the_folder(home):
    """``nano <folder>/notes.txt`` (or ``code <folder>``) run from another
    folder: the editor holds no file of the folder open and its working
    folder is elsewhere; only its arguments name the folder. The /proc
    reader reads arguments; the Mac's lsof reader does not, and says
    "nothing runs here" (not "can't tell"): may_go grants the removal,
    and the unsaved new file has no folder to be saved in."""
    entry, path = closed(home, "e1")
    notes = os.path.join(path, "notes.txt")  # not saved yet: only in the editor
    editor = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)", notes],
        cwd=home["base"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(0.5)
        procs = dl.Procs.scan_lsof()
        if procs.blind or procs.using(os.path.join(home["base"], "nobody-here")):
            pytest.skip("this machine's lsof reading can't tell for any folder")
        u = gc.Usage()
        u.proc_index, u.procs, u.procs_at = procs, procs.using, time.monotonic()
        ok = ft.may_go(path, u)
        assert procs.using(path) and not isinstance(ok, removals.Pass), (
            "process %d names %s in its arguments, yet the lsof reading says "
            "%r and may_go granted the removal" % (editor.pid, notes, procs.using(path))
        )
    finally:
        editor.kill()
        editor.wait(timeout=10)


# ------------------- 4. a reading up to 20 s old is "fresh" right before removal


def test_a_program_started_after_the_reading_keeps_the_folder(home):
    """The pass read the processes 10 s ago. Since then the person opened a
    terminal in the closed session's folder and started a dev server. The
    tidy asks "right before the removal" (``_late``, ``may_go``), but
    ``fresh()`` reads again only past ``PROCS_FRESH_S`` (20 s), so the 10 s
    old reading answers: the folder goes from under the running program."""
    entry, path = closed(home, "r1")
    before = dl.Procs([])
    now = dl.Procs(
        [
            {
                "pid": 424242,
                "comm": "node",
                "cwd": path,
                "files": [],
                "refs": [],
                "env": {},
            }
        ]
    )
    u = gc.Usage()
    u.proc_index, u.procs = before, before.using
    u.procs_at = time.monotonic() - 10.0
    u.refresh_procs = lambda: now

    res = ft.tidy(entry, u)

    assert os.path.isdir(path), (
        "the folder was removed (%r) while a program the person started 10 s "
        "ago runs in it: the reading used was 10 s old" % res
    )


# --------------- 5. cleanup off: settle undoes the person's uncommitted deletion


def test_with_cleanup_off_settle_leaves_a_persons_deletion_alone(home, monkeypatch):
    """The person's uncommitted work is a deleted tracked file. Put it away
    pins it and dies before its removal. With cleanup off, settle is said
    to take marks back only; it first runs ``_write_back_missing``, which
    takes every " D" for a cut removal and checks the file out again, so the
    folder now holds what the person deleted (and stays marked "going")."""
    entry, path = closed(home, "d1")
    old = os.path.join(path, "README")
    os.remove(old)  # the person's work: this file goes
    stop_before_removal(monkeypatch, entry, person=True)
    assert not os.path.exists(old)

    ft.settle(rc._load_recently_closed(), None, finish=False)

    assert not os.path.exists(
        old
    ), "with cleanup off, settle wrote back README, which the person had " "deleted (their uncommitted work); the mark still says %r" % (
        ft.tidied(stored("d1-1")) or {}
    ).get(
        "state"
    )


# ---------------- 7. a mended cut removal comes back without its copied .env


def test_reopen_of_a_mended_cut_removal_puts_its_env_back(home, monkeypatch):
    """The tidy took the folder because its ``.env`` was the main checkout's
    (the mark says ``from_main``: Reopen copies it back from there). Git's
    removal was cut half way: ``.env`` and a tracked file were already
    deleted, the ``.git`` file not yet. Reopen mends the tracked file from
    git ("there") and drops the mark, but never copies ``.env`` back: the
    session comes back without its settings. Nothing is lost (main has it);
    the reopened folder is wrong."""
    repo = home["repo"]
    commit(repo, ".gitignore", ".env\n")
    write(os.path.join(repo, ".env"), "API_KEY=from-main\n")
    entry, path = closed(home, "v1")
    shutil.copy2(os.path.join(repo, ".env"), os.path.join(path, ".env"))
    stop_before_removal(monkeypatch, entry)
    assert ft.tidied(stored("v1-1")).get("from_main") == [".env"]
    os.remove(os.path.join(path, ".env"))  # what git's cut removal took
    os.remove(os.path.join(path, "README"))

    ft.bring_back(stored("v1-1"))

    assert os.path.isfile(os.path.join(path, "README"))  # mended from git
    assert os.path.isfile(os.path.join(path, ".env")), (
        "Reopen mended the folder but left out its .env, which the mark "
        "said to copy back from the main checkout"
    )


# ------------------------------- 6. an editor or a multiplexer in the pane tree


def test_a_close_leaves_an_editor_and_a_multiplexer_in_the_pane_running(monkeypatch):
    """Rule 4: a server program, an editor, a multiplexer, or anything that
    left the tree is left running and listed. ``judge`` checks the tree, the
    ports and whether the program can be read, never what the program is:
    a vim and a tmux still in the pane's tree, serving no port, are ended.
    Nothing is signalled here (judge only decides)."""
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    procs = [(910001, 1000.0), (910002, 1000.0), (910003, 1000.0)]
    captured = {
        "tree": [
            {"pid": 910001, "start": 1000.0, "exe": "/usr/bin/vim"},
            {"pid": 910002, "start": 1000.0, "exe": "/opt/homebrew/bin/tmux"},
            {"pid": 910003, "start": 1000.0, "exe": "/opt/homebrew/bin/nvim"},
        ],
        "left": [],
    }

    ok, left = session_reap.judge(procs, captured)

    assert ok == [], "would end %r; left running: %r" % (ok, left)
