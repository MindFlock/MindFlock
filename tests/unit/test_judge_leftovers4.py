"""Fourth judge of the leftover cleanup, after it was made simple
(fc2eda756): one failing test per fault found. Each test says what the owner
loses, or what is taken from under a session, and the exact steps.

Real git; scratch homes, repos and folders under the short temp root (tests/short_tmp.py) only (never
the real ~/.mindflock, ~/.mindflock-assistant, tmux server or port 8765):
MINDFLOCK_HOME and MINDFLOCK_ASSISTANT_DIR point into a fresh scratch folder,
TMUX and TMUX_PANE are unset, and the scratch folder is removed afterwards.
No tmux is started by any test here."""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from tests import short_tmp


def git(cwd, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check
    )


def _repo(path: Path, ignore: str = "") -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n")
    if ignore:
        (path / ".gitignore").write_text(ignore)
    git(path, "add", "-A")
    git(path, "commit", "-qm", "a")
    return path


@pytest.fixture
def scratch(monkeypatch):
    base = Path(short_tmp.mkdtemp("judge4-"))
    home = base / "home"
    (home / "worktrees").mkdir(parents=True)
    (base / "assistant").mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(base / "assistant"))
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    from backend.web.core import finished_tidy as ft

    ft._restored.clear()
    try:
        yield base
    finally:
        ft._restored.clear()
        shutil.rmtree(base, ignore_errors=True)


def _worktree(repo: Path, home: Path, name: str = "feat_0123456789abcdef") -> Path:
    wt = home / "worktrees" / name
    git(repo, "worktree", "add", "-q", "-b", "feat", str(wt))
    return wt


def _entry(wt: Path, repo: Path, eid: str = "e1", **extra) -> dict:
    closed = _dt.datetime.now().astimezone() - _dt.timedelta(hours=2)
    e = {
        "id": eid,
        "title": "s1",
        "folder": str(wt),
        "closed_at": closed.isoformat(),
        "data": {
            "spawned": True,
            "worktree": {"worktree_path": str(wt), "repo_path": str(repo)},
        },
    }
    e.update(extra)
    return e


def _store(*entries):
    from backend.web.core import recently_closed as rc

    rc._save_recently_closed(list(entries))


def _stored(eid: str) -> dict:
    from backend.web.core import recently_closed as rc

    for e in rc._load_recently_closed():
        if e.get("id") == eid:
            return e
    raise AssertionError("entry %s left the store" % eid)


def _nothing_runs():
    from backend.web.core import worktree_gc as gc

    u = gc.Usage()
    u.procs = lambda p: ""  # the process reading says: nothing runs there
    return u


# --------------------------------------------------------------------------- #
# 1. slim: a git checkout inside .venv goes with it
# --------------------------------------------------------------------------- #
def test_slim_never_deletes_a_git_checkout_inside_a_venv(scratch):
    """Loses work. Steps: a session's worktree ignores `.venv/`. In it the
    agent ran `pip install -e git+https://…#egg=mylib` (pip's default src
    folder inside a virtualenv is `.venv/src/`, so mylib is a full git
    checkout at `.venv/src/mylib`), then fixed a bug there and committed it
    (not pushed). The folder also has one untracked file, so the automatic
    pass keeps it (K_UNTRACKED) and calls slim(). slim lists the ignored
    folders, sees the name `.venv` and removes it whole: the nested checkout
    and its commit are gone. check() keeps such a folder for exactly this
    (K_NESTED, "another git checkout inside it"); slim, the other half of the
    same pass, never asks. Rule 2 says only rebuildable parts go; a checkout
    with its own commits is not rebuildable."""
    from backend.web.core import finished_tidy as ft

    home = scratch / "home"
    repo = _repo(scratch / "repo", ignore=".venv/\n")
    wt = _worktree(repo, home)
    (wt / "draft.txt").write_text("keeps the folder\n")
    lib = wt / ".venv" / "src" / "mylib"
    lib.mkdir(parents=True)
    git(lib, "init", "-q", "-b", "main")
    git(lib, "config", "user.email", "t@example.invalid")
    git(lib, "config", "user.name", "t")
    (lib / "fix.py").write_text("print('the fix')\n")
    git(lib, "add", "-A")
    git(lib, "commit", "-qm", "the bug fix, only here")
    e = _entry(wt, repo)
    _store(e)

    res = ft.pass_once([e], _nothing_runs())

    assert res["tidied"] == [], res
    assert (lib / ".git").is_dir(), (
        "slim deleted a git checkout with its own commit inside .venv: %r" % res
    )


# --------------------------------------------------------------------------- #
# 2. Put it away, cut half way: Reopen drops the pin of untracked work
# --------------------------------------------------------------------------- #
class _Killed(BaseException):
    """The server dies (kill -9, power) in the middle of a step."""


def test_put_away_cut_after_only_untracked_files_went_keeps_the_pin(
    scratch, monkeypatch
):
    """Loses work. Steps: a closed session's folder whose only work is a new
    file `notes.txt` (untracked). The person presses Put it away in Tidy up
    (tidy(person=True)): the pin is made (notes.txt is in its work-tree
    commit), the mark says "going", and `git worktree remove --force` starts.
    It deletes `notes.txt` and the server is killed before git gets to the
    tracked files (git removes in directory order). The person reopens:
    bring_back -> _left_behind sees a `.git` file and no tracked file
    missing (_cut looks at tracked files only), calls it "there", and
    _finish_there drops the pin (update-ref -d). notes.txt is now nowhere: not
    in the folder, not under any ref. Rule 2 (judge 3's fault 1): a half-done
    removal is recognised by the mark and never written over from HEAD; here
    the half-done removal is taken for a whole folder and its pin thrown
    away."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc as gc

    home = scratch / "home"
    repo = _repo(scratch / "repo")
    wt = _worktree(repo, home)
    (wt / "notes.txt").write_text("three hours of notes\n")
    e = _entry(wt, repo)
    _store(e)

    # 1.0 (after judge 8): no git removal runs; the folder moves by one
    # rename, so the kill falls right after it (the folder whole in the
    # holding folder, the mark not yet saying so).
    from backend.web.core import holding

    real = holding.put

    def cut(*a, **kw):
        real(*a, **kw)
        raise _Killed()

    monkeypatch.setattr(holding, "put", cut)
    with pytest.raises(_Killed):
        ft.tidy(e, _nothing_runs(), person=True)
    monkeypatch.setattr(holding, "put", real)
    assert not wt.exists()

    ft.bring_back(_stored("e1"), prepare=False)

    assert (
        wt / "notes.txt"
    ).read_text() == "three hours of notes\n", (
        "after a Put it away cut and a Reopen, notes.txt is not back"
    )


# --------------------------------------------------------------------------- #
# 3. Put it away twice: the older kept copy is deleted first
# --------------------------------------------------------------------------- #
def test_a_second_put_away_never_deletes_a_kept_file_a_reopen_could_not_put_back(
    scratch,
):
    """Loses work. Steps: a closed session's folder has an ignored
    `.env.local` with the person's own keys (nowhere else). Put it away:
    `.env.local` is kept aside under kept-work/tidied/<id>/ignored/ and the
    folder goes. Meanwhile someone commits a template `.env.local` on the
    branch (and stops ignoring it). Reopen: the branch is checked out at its
    new tip, the kept `.env.local` can't go back over a tracked file, so it is
    `left` and its kept folder stays: the only copy of the keys. Later the
    person puts the folder away again: _keep_aside first removes the whole
    kept folder of this path ("an older copy kept aside from this same
    folder") — the keys are gone. Nothing told the person the copy was the
    only one."""
    from backend.web.core import finished_tidy as ft

    home = scratch / "home"
    repo = _repo(scratch / "repo", ignore=".env.local\n")
    wt = _worktree(repo, home)
    (wt / ".env.local").write_text("API_KEY=the-persons-own\n")
    e = _entry(wt, repo)
    _store(e)

    r = ft.tidy(e, _nothing_runs(), person=True)
    assert r["ok"], r
    # 1.0 (after judge 8): the folder moved whole, its .env.local with it.
    from backend.web.core import holding

    kept = Path(holding.find(str(wt))["folder"]) / ".env.local"
    assert kept.read_text() == "API_KEY=the-persons-own\n"

    # The branch moves on: a template .env.local is now tracked.
    other = scratch / "other"
    git(repo, "worktree", "add", "-q", str(other), "feat")
    (other / ".gitignore").write_text("")
    (other / ".env.local").write_text("API_KEY=\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "template")
    git(repo, "worktree", "remove", "--force", str(other))

    ft.bring_back(_stored("e1"), prepare=False)
    # Put back gives the folder back as it was, its own keys in it (its
    # branch moved on: HEAD stays on the folder's own commit).
    assert (wt / ".env.local").read_text() == "API_KEY=the-persons-own\n"

    # Closed again a day later (past the 30-minute "just reopened" hold),
    # put away again.
    ft._restored.clear()
    _store(_entry(wt, repo, eid="e2"))
    r2 = ft.tidy(_stored("e2"), _nothing_runs(), person=True)
    assert r2["ok"], r2
    found = [
        p
        for p in Path(holding.root()).rglob(".env.local")
        if p.read_text() == "API_KEY=the-persons-own\n"
    ]
    assert found, "the person's own .env.local was deleted by the second put away"


# --------------------------------------------------------------------------- #
# 4. Git is not the last check for ignored files
# --------------------------------------------------------------------------- #
def test_an_ignored_file_written_after_the_check_is_not_removed_with_the_folder(
    scratch, monkeypatch
):
    """Loses work (a narrow window). Steps: a clean closed folder, its commit
    on its branch, nothing ignored in it: check() says it may go, the mark is
    written ("going"). Right then the person's editor (opened on the parent
    folder, so no process has its cwd in this one) saves `scratch.local`
    there, a file git ignores (`*.local`). _late() looks again only at
    processes and sessions, and `git worktree remove` without --force looks
    only at tracked and untracked files: ignored ones go with the folder.
    The module says "git itself is the last check"; for what git ignores it
    is no check at all, and nothing reads them again after the mark (the
    window holds the store write and, when the list is 20 s old, a fresh
    process reading)."""
    from backend.web.core import finished_tidy as ft

    home = scratch / "home"
    repo = _repo(scratch / "repo", ignore="*.local\n")
    wt = _worktree(repo, home)
    e = _entry(wt, repo)
    _store(e)

    def editor_saves(path):
        with open(os.path.join(path, "scratch.local"), "w") as f:
            f.write("written a moment after the check\n")

    monkeypatch.setattr(ft, "_before_remove", editor_saves)
    ft.tidy(e, _nothing_runs())

    assert (
        wt / "scratch.local"
    ).exists(), "an ignored file written after the check went with the folder"


# --------------------------------------------------------------------------- #
# 5. slim takes node_modules from a folder that was just reopened
# --------------------------------------------------------------------------- #
def test_slim_leaves_a_just_reopened_folder_alone(scratch):
    """Takes from under a live session. Steps: a closed session is reopened
    (bring_back puts BACK_AT on its entry and starts the worktree's
    preparation: `npm install` into node_modules). The pass that runs next
    uses a process list read up to 20 s before (PROCS_FRESH_S), so neither
    the agent nor npm is in it. tidy() keeps the folder ("it was just
    reopened") — and pass_once then calls slim() on it anyway, which looks
    only at that process list and deletes node_modules under the reopened
    session. Every reason tidy keeps a folder for "now" (just reopened, a
    live session in it) is lost on slim."""
    from backend.web.core import finished_tidy as ft

    home = scratch / "home"
    repo = _repo(scratch / "repo", ignore="node_modules/\n")
    wt = _worktree(repo, home)
    nm = wt / "node_modules" / "left-pad"
    nm.mkdir(parents=True)
    (nm / "index.js").write_text("module.exports = 1\n")
    e = _entry(wt, repo, back_at=time.time())
    _store(e)

    res = ft.pass_once([_stored("e1")], _nothing_runs())

    assert res["kept"].get(str(wt)) == ft.K_JUST_BACK, res
    assert nm.exists(), "slim deleted node_modules of a folder just reopened"


# --------------------------------------------------------------------------- #
# 6. A bisect under way goes with the folder
# --------------------------------------------------------------------------- #
def test_a_bisect_under_way_keeps_the_folder(scratch):
    """Loses work. Steps: in a session's worktree on branch `feat` the agent
    (or the person) is bisecting a regression: `git bisect start`, `bisect
    bad`, `bisect good <base>`, a few steps marked, and the session is
    closed half way. git calls the folder clean, its HEAD (a commit of the
    branch) is held by `feat`, nothing is ignored: the automatic pass removes
    it with `git worktree remove`. The bisect's marks (refs/bisect/*, which
    are per-worktree refs, and BISECT_LOG in the worktree's own git dir) go
    with it. work_pin.refusal names a bisect, rebase or merge under way as
    work that can't be kept (K_BUSY) — for the person's door only; the
    automatic door, which must remove only what can lose nothing, never
    asks."""
    from backend.web.core import finished_tidy as ft

    home = scratch / "home"
    repo = _repo(scratch / "repo")
    wt = _worktree(repo, home)
    for i in range(4):
        (wt / "a.txt").write_text("a%d\n" % i)
        git(wt, "commit", "-qam", "step %d" % i)
    good = git(repo, "rev-parse", "main").stdout.strip()
    git(wt, "bisect", "start")
    git(wt, "bisect", "bad")
    git(wt, "bisect", "good", good)
    assert git(wt, "bisect", "log").returncode == 0
    e = _entry(wt, repo)
    _store(e)

    res = ft.tidy(e, _nothing_runs())

    assert wt.is_dir() and not res.get("ok"), (
        "a folder with a bisect under way was removed by itself: %r" % res
    )


# --------------------------------------------------------------------------- #
# 7. $TMUX of the person's default server survives into a scratch server
# --------------------------------------------------------------------------- #
def test_a_scratch_server_forgets_the_default_tmux_server_it_was_started_from():
    """Ends what is not its own. Steps: from a shell inside one of the
    person's MindFlock sessions ($TMUX=<tmp>/tmux-<uid>/default,…,
    $TMUX_PANE=%12) start a scratch server: MINDFLOCK_HOME=<tmp>/x
    TMUX_TMPDIR=<tmp>/x/tmux mindflock serve. At start
    session_reap.leave_pane_env drops TMUX only when it "names the default
    socket", and it works the default out from the SCRATCH TMUX_TMPDIR — so
    the person's real default socket is "not default" and kept
    (TMUX=<tmp>/tmux-<uid>/default,0,0). $TMUX beats TMUX_TMPDIR, so
    every bare `tmux` the scratch server runs (mux.run: list-panes for
    session_reap.panes, kill-session at a close) goes to the person's real
    server: a scratch close of a session that shares a name with a real one
    captures and ends the real one's process tree."""
    from backend.web.core import session_reap as sr

    uid = os.getuid()
    real = sr._default_socket({})  # the person's own tmux socket
    env = {
        "TMUX": real + ",45436,12",
        "TMUX_PANE": "%12",
        "TMUX_TMPDIR": short_tmp.path("judge4-scratch", "tmux"),
    }

    sr.leave_pane_env(env)

    assert "TMUX_PANE" not in env
    left = env.get("TMUX", "")
    assert not left or os.path.realpath(left.rsplit(",", 2)[0]) != os.path.realpath(
        real
    ), ("a scratch server keeps $TMUX=%s: its tmux calls reach the real server" % left)
