"""Fifth judge of the leftover cleanup, after it was made simple and
``finished_tidy.may_go`` became the one key (1ccbb3744, b28f54ca4): one
failing test per fault found. Each test says what the owner loses, or what
is ended that was not the session's own, and the exact steps.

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
import sys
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
    base = Path(short_tmp.mkdtemp("judge5-"))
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
# 1. Reopen: a folder made at the path meanwhile is deleted whole
# --------------------------------------------------------------------------- #
def test_reopen_never_deletes_a_folder_made_at_its_path_meanwhile(scratch, monkeypatch):
    """Loses work. Steps: a closed session's clean worktree is tidied away
    by the automatic pass (mark "gone"). The person presses Reopen. While
    the Reopen reads the pin and writes the mark (between _bring_back_locked's
    `os.path.lexists(path)` check and its `git worktree add`), something
    makes the folder again: the person restores it from a backup / Time
    Machine, or `mkdir` + saves a file there, or another server's Reopen of
    the same entry. `git worktree add` then fails ("already exists"), and
    the Reopen's undo, _take_back, runs `git worktree remove --force` (git
    refuses: not a worktree) and then removals.remove(path,
    pressed_by_person=True): the whole folder and the person's file in it
    are deleted. _take_back's docstring says "the path was empty before":
    nothing checks that. Brief item 3: "Reopen ... with the folder made
    again meanwhile". The undo must take only what its own `worktree add`
    made."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc as gc

    home = scratch / "home"
    repo = _repo(scratch / "repo")
    wt = _worktree(repo, home)
    e = _entry(wt, repo)
    _store(e)
    res = ft.tidy(e, _nothing_runs())
    assert res["ok"], res
    assert not wt.exists()
    # 1.0 (after judge 8): the tidy moved it to the holding folder; the
    # owner's Empty deleted it there, so Reopen rebuilds it (worktree add).
    from backend.web.core import finished_tidy_driver as ftd
    from backend.web.core import holding

    assert ftd.empty(None, [holding.find(str(wt))["id"]])["emptied"]

    real = gc._git

    def made_meanwhile(cwd, *args, **kw):
        if tuple(args[:2]) == ("worktree", "add"):
            wt.mkdir(parents=True, exist_ok=True)
            (wt / "mine.txt").write_text("the person's file, saved a moment ago\n")
        return real(cwd, *args, **kw)

    monkeypatch.setattr(gc, "_git", made_meanwhile)
    with pytest.raises(ft.BringBackError):
        ft.bring_back(_stored("e1"), prepare=False)
    monkeypatch.setattr(gc, "_git", real)

    assert (wt / "mine.txt").exists(), (
        "a Reopen whose `git worktree add` failed because the folder was made "
        "again meanwhile deleted that folder and the person's file in it"
    )


# --------------------------------------------------------------------------- #
# 2. Close: a server the person started in the Shell tab is ended
# --------------------------------------------------------------------------- #
def test_a_close_leaves_a_server_the_person_started_running(scratch):
    """Ends what is not its own. Steps: in a session's Shell tab the person
    starts a dev server meant to outlive the session (`nohup python3 -m
    http.server 8000 &`, `nohup npm run dev &`, `nohup uvicorn app:app &`:
    the same shape). They close the session. _capture_panes reads the shell
    pane's tree before the kill (the server is in it), and _reap_marked →
    session_reap.judge spares only the basenames in NEVER (databases,
    multiplexers, editors); `python3` / `node` / `uvicorn` are not there, so
    end() sends SIGTERM, then SIGKILL. session_reap's own docstring and rule
    4 of the brief both say "a database or OTHER SERVER PROGRAM … is left
    running and listed": a program listening on a port is a server, whatever
    its executable is called.

    Here: a `python3 -m http.server` that has left its parent (as nohup + the
    shell's exit leave it) and listens on 127.0.0.1, captured as one pane's
    tree; judge() must not put it among those to end."""
    from backend.web.core import session_reap as sr

    p = subprocess.run(
        [
            "/bin/sh",
            "-c",
            '"$0" -m http.server 0 --bind 127.0.0.1 >/dev/null 2>&1 </dev/null & echo $!',
            sys.executable,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    pid = int(p.stdout.strip())
    try:
        deadline = time.monotonic() + 15
        listening = False
        while time.monotonic() < deadline and not listening:
            out = subprocess.run(
                ["lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN"],
                capture_output=True,
                text=True,
            ).stdout
            listening = "LISTEN" in out
            time.sleep(0.2)
        assert listening, "the scratch server never listened"
        captured = sr.capture([pid], ["%1"], short_tmp.path("judge5-no-such-socket"))
        assert captured and any(r["pid"] == pid for r in captured["tree"])
        procs = sr.find([captured], since=0.0)
        assert any(p_ == pid for p_, _s in procs), "find() did not see the server"
        ok, left = sr.judge(procs, captured)
        assert pid not in [p_ for p_, _s in ok], (
            "a close would end a server program (python3 -m http.server, "
            "listening on a port) that the person started in the session's "
            "Shell tab: only databases, multiplexers and editors are spared"
        )
    finally:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# 3. A commit held only by a remote-tracking ref that is gone on the server
# --------------------------------------------------------------------------- #
def test_a_commit_held_only_by_a_stale_remote_tracking_ref_is_not_held(scratch):
    """Loses a commit. Steps: in a session's worktree the agent commits on
    its branch `feat_x` and pushes it; a teammate (or the forge, after a
    closed PR) deletes `feat_x` on the server; the session detaches its HEAD
    and its local branch is deleted (`git checkout --detach; git branch -D
    feat_x`, or a branch rename/cleanup). The only ref holding the commit is
    now `refs/remotes/origin/feat_x`, a cache of a branch that no longer
    exists. The session is closed. The automatic pass asks may_go: the
    folder is clean, `_held_elsewhere` finds the remote-tracking ref, so
    loose_commits names nothing and may_go grants the pass; `git worktree
    remove` takes the folder and its HEAD reflog, the last thing that named
    the commit. The person's next `git fetch --prune` (or `fetch.prune=true`)
    drops origin/feat_x and the commit is unreachable, then gc'd. Brief item
    1: "a branch held only by a remote-tracking ref that is gone on the
    server". A stale remote-tracking ref must not count as a holder (or the
    folder stays / the commit gets a branch of its own first)."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import removals

    home = scratch / "home"
    repo = _repo(scratch / "repo")
    origin = scratch / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    git(repo, "remote", "add", "origin", str(origin))
    wt = _worktree(repo, home)
    git(wt, "checkout", "-q", "-b", "feat_x")
    (wt / "r.txt").write_text("the agent's commit\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "mine")
    mine = git(wt, "rev-parse", "HEAD").stdout.strip()
    git(wt, "push", "-q", "origin", "feat_x")
    git(wt, "checkout", "-q", "--detach")
    git(repo, "branch", "-D", "feat_x")
    subprocess.run(
        ["git", "--git-dir", str(origin), "branch", "-D", "feat_x"],
        capture_output=True,
        check=True,
    )  # gone on the server; the local cache origin/feat_x still names it

    ok = ft.may_go(str(wt), _nothing_runs())
    if isinstance(ok, removals.Pass):
        assert removals.away(ok, "judge 5") == ""
    git(repo, "fetch", "-q", "--prune", "origin")
    holders = git(
        repo, "for-each-ref", "--contains", mine, "--format=%(refname)"
    ).stdout
    assert wt.exists() or holders.strip(), (
        "the automatic pass removed a detached folder whose commit only a "
        "stale remote-tracking ref held; after `git fetch --prune` no ref "
        "names the commit (granted: %r)" % (ok,)
    )


# --------------------------------------------------------------------------- #
# 4. The ticket pipeline's re-provision deletes the last run's folder whole
# --------------------------------------------------------------------------- #
def test_a_ticket_reprovision_never_deletes_the_last_runs_work(scratch):
    """Loses work (outside the lock: not one of the cleanup's own modules,
    but a removal of a leftover folder by itself, with no check at all).
    Steps: the ticket pipeline runs without the MindFlock runner (or a
    low-context ticket goes through InteractiveClarificationHandler first):
    EnvironmentProvisioner.provision(story) clones into
    `<workspace_dir>/<branch>`. The agent works there; the run fails or is
    retried (orchestrator retries up to _ISSUE_MAX_ATTEMPTS), or the
    clarification session is followed by the real run. The next provision
    of the same story calls _git_clone, whose first line is `if
    directory.exists(): shutil.rmtree(directory)`: the previous run's
    uncommitted files and unpushed commits are deleted, not through
    core/removals.py, not asked of may_go, not logged in removals.log. The
    worktree strategy's re-run (worktree_reclaim) asks may_go for exactly
    this case; the clone strategy's does not."""
    import asyncio
    import types

    from backend.ticket_ingestion.config import PipelineConfig
    from backend.ticket_ingestion.provisioner import EnvironmentProvisioner

    src = _repo(scratch / "src")
    ws = scratch / "ws"
    cfg = PipelineConfig(repo_url=str(src), workspace_dir=ws)
    prov = EnvironmentProvisioner(cfg)
    story = types.SimpleNamespace(id="T-1", repo_url="")
    directory = ws / "feature-t-1"
    asyncio.run(prov._git_clone(story, directory))
    assert (directory / ".git").is_dir()
    (directory / "work.py").write_text("the last run's uncommitted work\n")

    try:
        asyncio.run(prov._git_clone(story, directory))  # the retry / the real run
    except Exception:  # noqa: BLE001 — refusing is fine; deleting is not
        pass
    assert (directory / "work.py").exists() or any(
        p.name == "work.py" for p in scratch.rglob("work.py")
    ), "a re-provision of the same ticket deleted the last run's folder and its work"


def test_put_back_never_moves_over_a_folder_made_at_its_path_meanwhile(
    scratch, monkeypatch
):
    """1.0 (after judge 8): the same race on Put back. The folder is made
    again between Put back's look and its rename: the rename refuses a
    folder with files in it, nothing is written over, and the held folder
    stays where it is."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import holding
    from backend.web.core import removals

    home = scratch / "home"
    repo = _repo(scratch / "repo")
    wt = _worktree(repo, home)
    e = _entry(wt, repo)
    _store(e)
    assert ft.tidy(e, _nothing_runs())["ok"]
    rec = holding.find(str(wt))
    real = removals.move

    def made_meanwhile(src, dst, why):
        if os.path.realpath(dst) == os.path.realpath(str(wt)):
            wt.mkdir(parents=True, exist_ok=True)
            (wt / "mine.txt").write_text("the person's file, saved a moment ago\n")
        return real(src, dst, why)

    monkeypatch.setattr(removals, "move", made_meanwhile)
    with pytest.raises(ft.BringBackError):
        ft.bring_back(_stored("e1"), prepare=False)
    monkeypatch.setattr(removals, "move", real)
    assert (wt / "mine.txt").read_text() == "the person's file, saved a moment ago\n"
    assert sorted(os.listdir(wt)) == ["mine.txt"]
    assert holding.read(rec["id"]) and os.path.isdir(rec["folder"])
