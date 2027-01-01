"""The sixth judge of the leftover cleanup (frozen at aa3527d92): each test
here fails on that commit and names what a person loses.

The promise is ~/mindflock-v1/v1/build/briefs/w144-leftovers-simple.md (its
seven rules). Everything runs in scratch homes, scratch repositories and a
scratch tmux socket under the short temp root (tests/short_tmp.py); every tmux command names its own
socket (-S) with "TMUX", "TMUX_PANE" taken out of its environment, and only
this file's own scratch processes are ever signalled.

1. A close ends a program the agent detached from its pane (rule 4: anything
   that left the tree is left running and listed).
2. A tidy stopped right before its removal leaves the folder whole but
   marked put away: no pass ever looks at it again, and a Put it away
   stopped there makes a folder with unsaved work vanish from Left over.
3. A process reading that was cut (4000 open files per process) is taken
   for "nothing runs here" (rule 5: a reading that was cut can't tell).
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import removals
from backend.web.core import worktree_gc as gc
from tests import short_tmp

# --------------------------------------------------------------- scratch home


def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def commit(cwd, name, text="x\n"):
    p = os.path.join(str(cwd), name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)


@pytest.fixture
def home(monkeypatch):
    base = short_tmp.mkdtemp("j6h-")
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


# ------------------------------------- 1. a detached program is not the close's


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


#: What an agent runs to keep a long job going after its session ends
#: (``nohup … & disown`` / ``setsid``): it leaves the pane's process tree.
DETACHED_JOB = r"""
import os, sys, time
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(120)
"""


@pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)
def test_a_close_leaves_running_a_job_the_agent_detached_and_lists_it(monkeypatch):
    """Rule 4 of the order: "A server program, an editor, a multiplexer, or
    anything that left the tree is left running and listed."

    The agent of a worker starts a long job and detaches it (double fork +
    setsid: a training run, an import, a soak test it was asked to leave
    running). The person closes the session. The close reads the pane, finds
    the job outside the pane's tree but carrying the pane in its
    environment, and ENDS it (SIGTERM, then SIGKILL): hours of the job's work
    are lost, and Tidy up's "left running" list never shows it.

    Steps: scratch tmux server; agent pane; the pane runs DETACHED_JOB; the
    close's own capture (session_reap.capture of the pane) puts the job in
    ``left``; kill-session; session_teardown._reap_marked(record, "agent").
    """
    from backend.web.core import made_by_us
    from backend.web.core import session_reap as sr
    from backend.web.core import session_teardown as st

    base = short_tmp.mkdtemp("j6t")  # a socket path is short
    sock = os.path.join(base, "s.sock")
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*args, check=True):
        return subprocess.run(
            ["tmux", "-S", sock, *args],
            env=env,
            capture_output=True,
            text=True,
            check=check,
        )

    own = os.path.join(base, "wt")
    os.makedirs(own)
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    monkeypatch.setattr(st, "_warn", lambda *a: None)
    monkeypatch.setattr(st, "_note_ended", lambda record, ended: None)
    monkeypatch.setattr(sr, "GRACE_S", 1.0)
    monkeypatch.setattr(
        sr, "_left_path", lambda: os.path.join(base, "left_running.json")
    )
    pid = 0
    try:
        since = time.time() - 5
        tmux("new-session", "-d", "-s", "j6_agent", "-c", own)
        script, pidfile = os.path.join(base, "job.py"), os.path.join(base, "job.pid")
        with open(script, "w") as fh:
            fh.write(DETACHED_JOB)
        tmux(
            "send-keys",
            "-t",
            "=j6_agent:",
            "%s %s %s" % (sys.executable, script, pidfile),
            "Enter",
        )
        for _ in range(100):
            if os.path.exists(pidfile) and open(pidfile).read().strip():
                pid = int(open(pidfile).read())
                break
            time.sleep(0.1)
        assert pid, "the detached job never started"
        time.sleep(0.5)
        out = tmux(
            "list-panes",
            "-s",
            "-t",
            "=j6_agent",
            "-F",
            "#{socket_path}\t#{pane_id}\t#{pane_pid}",
        )
        s, pane, ppid = out.stdout.strip().splitlines()[0].split("\t")
        captured = sr.capture([int(ppid)], [pane], s)
        assert pid in [r["pid"] for r in captured.get("left") or []], captured
        record = st.Teardown(
            title="j6",
            agent_tmux="j6_agent",
            worktree=own,
            created=dt.datetime.fromtimestamp(since).isoformat(),
            panes={"agent": captured},
        )
        tmux("kill-session", "-t", "=j6_agent")
        st._reap_marked(record, "agent")
        assert _alive(pid), (
            "the close ended a job that had left the session's tree (rule 4: "
            "left running and listed)"
        )
        assert pid in {
            r["pid"] for r in sr.left_running()
        }, "and Tidy up doesn't list it"
    finally:
        if pid and _alive(pid):
            os.kill(pid, signal.SIGKILL)  # this test's own scratch job
        tmux("kill-server", check=False)
        shutil.rmtree(base, ignore_errors=True)


# --------------------------- 2. a tidy stopped before its removal: put away, not


def test_a_tidy_stopped_before_its_removal_is_looked_at_again(home, monkeypatch):
    """The automatic tidy writes the mark ("going") on the entry, then
    removes the folder. Killed between the two (a restart, an update, the
    lid), the folder is whole and clean but the entry says it was put away.

    No pass ever looks at it again: ``candidates`` skips every marked entry,
    so it is never removed, never slimmed (its node_modules stays), Left
    over doesn't list it (kept_work skips a marked entry that isn't
    ``gone``), and Recently closed calls it tidied. The person loses
    nothing but the disk space, for ever, under a wrong word.

    Steps: a clean closed worker; ft.tidy with ``_before_remove`` raising
    (the kill); then the next pass over the stored entries."""
    entry, path = closed(home, "w1")

    def die(p):
        raise Killed()

    monkeypatch.setattr(ft, "_before_remove", die)
    with pytest.raises(Killed):
        ft.tidy(entry, no_programs())
    monkeypatch.setattr(ft, "_before_remove", None)
    assert os.path.isdir(path) and ft.tidied(stored("w1-1"))["state"] == "going"

    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    e = stored("w1-1")
    assert not (os.path.isdir(path) and ft.tidied(e)), (
        "after a tidy killed before its removal, the folder %s stays whole for "
        "ever while its entry says it was put away (the next pass: %r)" % (path, res)
    )


def test_a_put_it_away_stopped_before_its_removal_stays_in_left_over(home, monkeypatch):
    """The person's door: Put it away on a folder with unsaved work writes
    the mark ("going"), pins the work, then removes the folder. Killed
    before the removal, the folder and its unsaved work are still there —
    and Left over no longer shows it at all: not as kept (the entry is
    marked) and not as put away (that row needs the state ``gone``). The
    work sits on disk where nothing in MindFlock points to it.

    Steps: a closed worker with an uncommitted edit (Left over lists it);
    ft.tidy(person=True) with ``_before_remove`` raising; kept_work.scan."""
    from backend.web.core import kept_work

    entry, path = closed(home, "w2")
    with open(os.path.join(path, "w2.txt"), "w") as f:
        f.write("an edit nobody committed\n")
    monkeypatch.setattr(kept_work, "_cache", {"at": 0.0, "items": []})
    before = [r.get("id") for r in kept_work.scan(fresh=True)]
    assert "w2-1" in before, before

    def die(p):
        raise Killed()

    monkeypatch.setattr(ft, "_before_remove", die)
    with pytest.raises(Killed):
        ft.tidy(entry, no_programs(), person=True)
    monkeypatch.setattr(ft, "_before_remove", None)
    with open(os.path.join(path, "w2.txt")) as f:
        assert f.read() == "an edit nobody committed\n"

    after = [r.get("id") for r in kept_work.scan(fresh=True)]
    assert "w2-1" in after, (
        "a Put it away killed before its removal: the folder %s still holds "
        "its unsaved edit, but Left over shows it nowhere (rows: %r)" % (path, after)
    )


# ----------------------------------- 3. a cut process reading can't say "nobody"


def test_a_cut_process_reading_keeps_the_folder(home, tmp_path):
    """Rule 5: "any reading that failed or was cut means 'can't tell':
    keep". The Mac's reading (disk_ledger.Procs.scan_lsof; /proc's is the
    same, ``listdir(fd)[:4000]``) keeps at most 4000 open files per process
    and drops the rest without a word. A program with more open files than
    that (a database, an indexer, a build daemon) whose working folder is
    elsewhere and that holds a file in the worktree past the 4000th is read
    as "nothing runs in it": may_go grants the pass and the folder is
    removed under the running program (and with it the ignored output it
    is writing there).

    Steps: a clean closed worktree; a stand-in lsof printing one process
    with 4001 open files, the last in the worktree; Procs.scan_lsof(lsof=…);
    may_go with that reading."""
    from backend.web.core import disk_ledger as dl

    _entry, path = closed(home, "w3")
    lines = ["p999991", "cindexer", "fcwd", "n" + short_tmp.root()]
    for i in range(4000):
        lines += ["f%d" % (i + 10), "n" + short_tmp.path("j6-other", "file%d" % i)]
    lines += ["f4999", "n" + os.path.realpath(os.path.join(path, "out.bin"))]
    listing = tmp_path / "lsof.txt"
    listing.write_text("\n".join(lines) + "\n")
    fake = tmp_path / "lsof"
    fake.write_text("#!/bin/sh\ncat %s\n" % listing)
    fake.chmod(0o755)

    procs = dl.Procs.scan_lsof(lsof=str(fake))
    assert procs.blind is not True and procs.procs, "the stand-in reading was not read"
    u = gc.Usage()
    u.proc_index, u.procs = procs, procs.using
    ok = ft.may_go(path, u)
    assert not isinstance(ok, removals.Pass), (
        "the reading of process 999991 was cut at 4000 files, yet may_go says "
        "nothing runs in %s and grants its removal" % path
    )
