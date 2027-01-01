"""Independent review of no-leftovers: cases where the new cleanup ends or
loses something that is not its own. Each test states the behaviour the
brief asks for; a failure here is a finding (see the review report).

Everything runs on scratch tmux servers (their own -S socket), scratch git
repos and pytest's tmp_path: never the real home, tmux server or temp dir.
"""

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

from backend.web.core import session_reap as sr
from backend.web.core import session_teardown as st
from tests import short_tmp

needs_tmux = pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)

DETACH = r"""
import os, sys, time
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)
if len(sys.argv) > 2:
    os.chdir(sys.argv[2])
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(120)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    )
    return bool(out.stdout.strip()) and not out.stdout.strip().startswith("Z")


def _wait_dead(pid: int, s: float = 6.0) -> None:
    end = time.time() + s
    while time.time() < end and _alive(pid):
        time.sleep(0.1)


class Tmux:
    def __init__(self, sock: str):
        self.sock = sock
        self.env = {
            k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")
        }

    def __call__(self, *args, check=True):
        return subprocess.run(
            ["tmux", "-S", self.sock, *args],
            check=check,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def panes(self, session):
        """What session_reap.panes captures before the kill: the socket, the
        tmux server's pid, the pane ids and when (a capture without the
        server pid or the time is not trusted, so the reap finds nothing)."""
        out = self(
            "list-panes",
            "-s",
            "-t",
            "=" + session,
            "-F",
            "#{socket_path}\t#{pid}\t#{pane_id}",
        )
        sock, server, pane = out.stdout.strip().splitlines()[0].split("\t")
        return {
            "socket": sr._norm(sock),
            "server": int(server),
            "ids": [pane],
            "at": time.time(),
        }

    def detach_child(self, session, pidfile, cwd=""):
        script = os.path.join(os.path.dirname(pidfile), "detach.py")
        with open(script, "w") as fh:
            fh.write(DETACH)
        cmd = "%s %s %s %s" % (sys.executable, script, pidfile, cwd)
        self("send-keys", "-t", "=" + session + ":", cmd, "Enter")
        for _ in range(100):
            if os.path.exists(pidfile) and open(pidfile).read().strip():
                return int(open(pidfile).read())
            time.sleep(0.1)
        raise AssertionError("the detached child never started")


@pytest.fixture
def tmuxdir():
    base = short_tmp.mkdtemp("mfjl")
    made = []

    def make(name="s"):
        t = Tmux(os.path.join(base, name + ".sock"))
        made.append(t)
        return t

    yield base, make
    for t in made:
        t("kill-server", check=False)
    shutil.rmtree(base, ignore_errors=True)


def _iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).isoformat()


@pytest.fixture
def quiet_warn(monkeypatch):
    said = []
    monkeypatch.setattr(st, "_warn", lambda *a: said.append(a))
    return said


# --------------------------------------------------------------------------- #
# 1. A teardown replayed after the tmux server restarted kills ANOTHER
#    session: the journal keeps pane ids, and pane ids restart at %0 on a new
#    tmux server on the same socket path.
# --------------------------------------------------------------------------- #
@needs_tmux
def test_replayed_teardown_after_tmux_restart_spares_other_sessions(
    tmuxdir, quiet_warn
):
    base, make = tmuxdir
    t = make("default")
    created = time.time() - 60
    t("new-session", "-d", "-s", "mindflock_closing")
    captured = t.panes("mindflock_closing")
    # What _capture_panes journals before the kill.
    record = st.Teardown(
        title="closing",
        agent_tmux="mindflock_closing",
        created=_iso(created),
        panes={"agent": captured},
    )
    # The machine stops here (wsl --shutdown, a reboot, a crash): the tmux
    # server goes with it. At the next start MindFlock restores the OTHER
    # sessions on a fresh tmux server at the same socket path, then replays
    # the journal.
    t("kill-server", check=False)
    time.sleep(0.3)
    t("new-session", "-d", "-s", "mindflock_other")
    other = t.panes("mindflock_other")
    assert other["ids"] == captured["ids"], "a fresh tmux server reuses pane ids"
    victim = t.detach_child("mindflock_other", os.path.join(base, "other.pid"))
    try:
        st._reap_marked(record, "agent")
        _wait_dead(victim, 1.0)
        assert _alive(victim), (
            "the replayed teardown of 'closing' ended a process of the live "
            "session 'other' (same socket path, same recycled pane id)"
        )
    finally:
        if _alive(victim):
            os.kill(victim, 9)


# --------------------------------------------------------------------------- #
# 2. Linux/WSL: two titles that map to the same systemd unit name. Closing
#    one ends the other live session's agent and everything in its scope.
#    (Titles allow any character but / \\ :: and control characters; the
#    unit name keeps only [A-Za-z0-9_.-] and 80 characters.)
#    Now: a close ends only its own panes' process tree as recorded before
#    the kill; no scope or name is ever read, so these ask that nothing
#    outside a capture is found (the scopes= argument is gone).
# --------------------------------------------------------------------------- #
def test_closing_one_session_never_takes_another_sessions_scope():
    from backend.providers import agent_limits as al
    from backend.session.tmux.tmux import to_mindflock_tmux_name

    closing = to_mindflock_tmux_name("PR #12 review")
    live = to_mindflock_tmux_name("PR @12 review")
    assert closing != live, "two different tmux sessions"
    unit = al.unit_name(live)  # the live session's own scope
    table = [
        {
            "pid": 424242,
            "start": time.time(),
            "env": {},
            "cgroup": "/user.slice/user-1000.slice/user@1000.service/mindflock.slice/%s.scope/agent"
            % unit,
        }
    ]
    got = sr.find([], since=time.time() - 3600, table=table)
    assert got == [], (
        "closing 'PR #12 review' would end the live 'PR @12 review' agent: %r" % got
    )


def test_long_titles_sharing_80_characters_are_different_scopes():
    from backend.providers import agent_limits as al
    from backend.session.tmux.tmux import to_mindflock_tmux_name

    # Workers an agent names after one long task, told apart at the end.
    stem = "investigate-the-flaky-integration-test-in-the-payments-service-retry-path"
    closing = to_mindflock_tmux_name(stem + "-part-1")
    live = to_mindflock_tmux_name(stem + "-part-2")
    assert len(stem + "-part-1") <= 120
    table = [
        {
            "pid": 424243,
            "start": time.time(),
            "env": {},
            "cgroup": "/user.slice/mindflock.slice/%s.scope" % al.unit_name(live),
        }
    ]
    assert sr.find([], since=time.time() - 3600, table=table) == []


# --------------------------------------------------------------------------- #
# 3. cleanup.mode = off "stops all of it" (the brief's overriding rule) —
#    but a close still ends what the person left running.
# --------------------------------------------------------------------------- #
@needs_tmux
def test_cleanup_off_ends_nothing_the_session_left_running(
    tmuxdir, quiet_warn, monkeypatch
):
    from backend.web.core import made_by_us

    monkeypatch.setattr(made_by_us, "_mode_off", lambda: True)
    base, make = tmuxdir
    t = make("off")
    created = time.time() - 5
    t("new-session", "-d", "-s", "mindflock_db_shell")
    captured = t.panes("mindflock_db_shell")
    db = t.detach_child("mindflock_db_shell", os.path.join(base, "db.pid"))
    captured["at"] = time.time()  # the capture is taken at the close
    try:
        record = st.Teardown(
            title="db",
            shell_tmux="mindflock_db_shell",
            created=_iso(created),
            panes={"shell": captured},
        )
        t("kill-session", "-t", "=mindflock_db_shell")
        st._reap_marked(record, "shell")
        _wait_dead(db, 5.0)
        assert _alive(
            db
        ), "cleanup.mode = off, yet the close ended the person's database"
    finally:
        if _alive(db):
            os.kill(db, 9)


# --------------------------------------------------------------------------- #
# 4. The brief: "processes a closed session leaves IN ITS FOLDER". The reap
#    never looks at the folder: a program the person started from the
#    session's Shell pane and pointed elsewhere (an editor opened on another
#    project, a database with its data dir in ~/data) is ended too.
# --------------------------------------------------------------------------- #
@needs_tmux
def test_a_program_started_from_the_shell_pane_outside_the_folder_is_kept(
    tmuxdir, quiet_warn, tmp_path
):
    base, make = tmuxdir
    t = make("editor")
    folder = tmp_path / "worktree"
    folder.mkdir()
    elsewhere = tmp_path / "my-other-project"
    elsewhere.mkdir()
    created = time.time() - 5
    t("new-session", "-d", "-s", "mindflock_w_shell", "-c", str(folder))
    captured = t.panes("mindflock_w_shell")
    editor = t.detach_child(
        "mindflock_w_shell", os.path.join(base, "ed.pid"), str(elsewhere)
    )
    captured["at"] = time.time()  # the capture is taken at the close
    try:
        record = st.Teardown(
            title="w",
            shell_tmux="mindflock_w_shell",
            worktree=str(folder),
            created=_iso(created),
            panes={"shell": captured},
        )
        t("kill-session", "-t", "=mindflock_w_shell")
        st._reap_marked(record, "shell")
        _wait_dead(editor, 5.0)
        assert _alive(editor), (
            "a program whose working folder is %s (not the session's) was ended"
            % elsewhere
        )
    finally:
        if _alive(editor):
            os.kill(editor, 9)


# --------------------------------------------------------------------------- #
# 5. Branch tidy: a pin expires whatever happened since. A branch removed
#    because its commits were on a remote (merged into develop, or only
#    pushed) is lost for good once that remote branch is force-pushed or
#    deleted, and nobody was ever told.
# --------------------------------------------------------------------------- #
def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        },
    ).stdout.strip()


def test_a_pin_never_expires_while_it_is_the_only_copy(tmp_path):
    from backend.web.core import branch_tidy as bt

    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    repo = tmp_path / "repo"
    _git(tmp_path, "clone", "-q", str(origin), str(repo))
    (repo / "a").write_text("a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "a")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "branch", "develop")
    _git(repo, "push", "-q", "origin", "develop")
    # An agent's branch, merged into develop (not main) and pushed.
    _git(repo, "checkout", "-q", "-b", "agent/w1")
    (repo / "w1").write_text("the agent's work\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "w1 work")
    work = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "develop")
    _git(repo, "merge", "-q", "--ff-only", "agent/w1")
    _git(repo, "push", "-q", "origin", "develop")
    _git(repo, "checkout", "-q", "main")

    now = time.time()
    got = bt.tidy_repo(str(repo), {"agent/w1": {"base": "main"}}, now=now)
    assert [b for b, _ in got["removed"]] == ["agent/w1"]

    # develop is rewritten on the remote (someone reverts by force-push) and
    # this clone fetches it; local develop follows.
    _git(repo, "push", "-q", "-f", "origin", "main:develop")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "branch", "-f", "develop", "main")
    _git(repo, "reflog", "expire", "--expire=now", "--all")

    bt.expire_pins(str(repo), now=now + 31 * 86400)
    held = _git(repo, "for-each-ref", "--contains", work, "--format=%(refname)")
    assert held, (
        "the agent's commit %s is now on no ref at all: the 30-day pin expired "
        "although nothing else held it, and nobody was told" % work[:10]
    )


# --------------------------------------------------------------------------- #
# 6. Throw it away in a folder two sessions share: a live session whose title
#    merely CONTAINS the closed one's title is not seen as using it.
# --------------------------------------------------------------------------- #
def test_throw_away_refuses_a_folder_a_live_session_shares(tmp_path, monkeypatch):
    from backend.web.core import finished_tidy as ft
    from backend.web.core import kept_work as kw
    from backend.web.core import worktree_gc as gc
    from backend.web.core import worktree_gc_driver as wgd

    repo = tmp_path / "api"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "a")
    root = tmp_path / "worktrees"
    root.mkdir()
    wt = root / "fix"
    _git(repo, "worktree", "add", "-q", "-b", "agent/fix", str(wt))
    entry = {
        "id": "rc1",
        "title": "fix",
        "closed_at": time.time() - 30 * 86400,
        "data": {
            "worktree": {
                "worktree_path": str(wt),
                "repo_path": str(repo),
                "branch_name": "agent/fix",
            }
        },
    }
    monkeypatch.setattr(gc, "worktrees_root", lambda: str(root))
    monkeypatch.setattr(wgd, "_closed_entries", lambda srv: [entry])
    monkeypatch.setattr(ft, "folder_of", lambda e: str(wt))
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    monkeypatch.setattr(gc, "kept_root", lambda: str(tmp_path / "kept-work"))

    # A live session, asleep (no process), working in the same folder: the
    # usage line build_usage writes for it (worktree_gc_driver.note).
    real = wgd.build_usage

    def usage(srv=None, after_days=0):
        u = real(srv, after_days=after_days)
        u.in_use.setdefault(gc.norm(str(wt)), "session 'fix-login' (sleeping)")
        return u

    monkeypatch.setattr(wgd, "build_usage", usage)
    (wt / "a.txt").write_text("fix-login's unsaved edit\n")
    out = kw.discard("rc1", confirm=True)
    assert not out["ok"], (
        "the live session's uncommitted edit was thrown away: %r" % out
    )
    assert (wt / "a.txt").read_text() == "fix-login's unsaved edit\n"
