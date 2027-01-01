"""Second independent review of no-leftovers (frozen at 2c11188e9): ways the
cleanup loses the owner's work or ends something that is not its own. Each
test states what the brief (and the branch's own docstrings) promise; a
failure here is a finding of the review report.

Everything runs on scratch tmux servers (their own ``-S`` socket under
the short temp root, tests/short_tmp.py), scratch git repositories and a scratch MindFlock home in
pytest's tmp_path: never the real home, tmux server or repositories.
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

from backend.session.git import created
from backend.web.core import finished_tidy as ft
from backend.web.core import made_by_us
from backend.web.core import recently_closed as rc
from backend.web.core import session_reap as sr
from backend.web.core import session_teardown as st
from backend.web.core import worktree_gc as gc
from tests import short_tmp

needs_tmux = pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)


# --------------------------------------------------------------------------- #
# Scratch home, repositories and tmux
# --------------------------------------------------------------------------- #
def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def write(path, text="x\n"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as f:
        f.write(text)


def commit(cwd, name, text="x\n"):
    write(os.path.join(str(cwd), name), text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)
    return git(cwd, "rev-parse", "HEAD")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A scratch MindFlock home (worktrees root, Recently closed store, kept
    root) and one repository with a ``main`` branch."""
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("[maintenance]\n\tautoDetach = false\n[gc]\n\tautoDetach = false\n")
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.com")
    gc._caches.clear()
    monkeypatch.setattr(ft, "_restored", {})
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    store = home / "recently_closed.json"
    monkeypatch.setattr(rc, "_path_fn", lambda: (lambda: str(store)))
    srv = sys.modules.get("backend.web.server")
    if srv is not None:
        monkeypatch.setattr(srv, "_recently_closed_path", lambda: str(store))
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "README", "hello\n")
    root = home / "worktrees"
    root.mkdir()
    return {"tmp": tmp_path, "home": home, "repo": str(repo), "root": str(root)}


def closed(env, name, *, spawned=True, ago=3600.0):
    """A worker's worktree with one commit of its own, closed ``ago`` s ago,
    and its Recently closed entry → (entry, path)."""
    path = os.path.join(env["root"], "u", name)
    branch = "u/" + name
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path, "main")
    created.record_created(path, env["repo"], branch, title=name)
    commit(path, name + ".txt", "work of %s\n" % name)
    at = dt.datetime.fromtimestamp(time.time() - ago).astimezone().isoformat()
    entry = {
        "id": "%s-1" % name,
        "title": name,
        "branch": branch,
        "folder": path,
        "in_place": False,
        "closed_at": at,
        "data": {
            "title": name,
            "spawned": spawned,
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


def usage(env):
    u = gc.Usage(repos=[env["repo"]])
    u.procs = lambda p: ""
    return u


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


def _wait_dead(pid: int, s: float) -> None:
    end = time.time() + s
    while time.time() < end and _alive(pid):
        time.sleep(0.1)


#: Started in a pane: detaches (double fork, setsid), writes its pid, then
#: becomes argv[2] (exec keeps the pid and the environment).
DETACH = r"""
import os, sys, time
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)
if len(sys.argv) > 3:
    os.chdir(sys.argv[3])
open(sys.argv[1], "w").write(str(os.getpid()))
os.execv(sys.argv[2], [sys.argv[2], "300"])
"""


class Tmux:
    """A scratch tmux server on its own socket."""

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

    def capture(self, session):
        """What session_reap.panes reads before the kill (socket, server
        pid, pane ids, when)."""
        out = self(
            "list-panes",
            "-s",
            "-t",
            "=" + session,
            "-F",
            "#{socket_path}\t#{pid}\t#{pane_id}\t#{pane_pid}",
        ).stdout.split("\n")[0]
        sock, server, pane, pane_pid = out.split("\t")
        cap = sr.capture([int(pane_pid)], [pane], sock)
        assert cap, "the processes or the boot couldn't be read"
        cap.update({"socket": sr._norm(sock), "server": int(server), "ids": [pane]})
        return cap

    def start_detached(self, session, base, program, cwd=""):
        """Run ``program`` from the session's pane, detached from it."""
        script = os.path.join(base, "detach.py")
        write(script, DETACH)
        pidfile = os.path.join(base, os.path.basename(program) + ".pid")
        cmd = "%s %s %s %s %s" % (sys.executable, script, pidfile, program, cwd)
        self("send-keys", "-t", "=" + session + ":", cmd, "Enter")
        for _ in range(100):
            if os.path.exists(pidfile) and open(pidfile).read().strip():
                return int(open(pidfile).read())
            time.sleep(0.1)
        raise AssertionError("the detached program never started")


@pytest.fixture
def tmuxdir():
    base = short_tmp.mkdtemp("mfjl2")
    made = []

    def make(name="s"):
        t = Tmux(os.path.join(base, name + ".sock"))
        made.append(t)
        return t

    yield base, make
    for t in made:
        t("kill-server", check=False)
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def reaping(monkeypatch):
    """The reap as a close runs it, with cleanup on and the log quiet."""
    said = []
    monkeypatch.setattr(st, "_warn", lambda *a: said.append(a))
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    return said


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).isoformat()


LISTEN_C = (
    "#include <unistd.h>\n#include <string.h>\n#include <sys/socket.h>\n"
    "#include <netinet/in.h>\n#include <arpa/inet.h>\n"
    "int main(void){int s=socket(AF_INET,SOCK_STREAM,0);"
    "struct sockaddr_in a;memset(&a,0,sizeof a);a.sin_family=AF_INET;"
    "a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);a.sin_port=0;"
    "bind(s,(struct sockaddr*)&a,sizeof a);listen(s,1);sleep(300);return 0;}\n"
)


def _program_named(base: str, name: str, *, listen: bool = False) -> str:
    """A program that sleeps (``listen``: on a port of its own, as a database
    does), whose program name is ``name``. Compiled everywhere: macOS kills
    a copied system binary (code signing), and a copied ``sleep`` on Linux
    may be a multi-call coreutils (Ubuntu 26.04's) that, named ``vim``, exits
    at once."""
    dst = os.path.join(base, name)
    if listen:
        if not shutil.which("cc"):
            pytest.skip("no C compiler to make a stand-in server")
        write(dst + ".c", LISTEN_C)
        subprocess.run(["cc", "-o", dst, dst + ".c"], check=True, capture_output=True)
    else:
        if not shutil.which("cc"):
            pytest.skip("no C compiler to make a stand-in program")
        src = dst + ".c"
        write(src, "#include <unistd.h>\nint main(void){sleep(300);return 0;}\n")
        subprocess.run(["cc", "-o", dst, src], check=True, capture_output=True)
    os.chmod(dst, 0o755)
    return dst


# --------------------------------------------------------------------------- #
# 1. Reopen drops the person's kept-aside .env. A tidy copies the folder's
#    small ignored files (.env, keys, a local database) aside; the Reopen
#    rebuilds the folder with ``git worktree add`` — which runs the repo's
#    post-checkout hook — puts the copies back only "where nothing is", then
#    deletes ALL the copies. A hook that makes a .env from .env.example (a
#    common setup step) means the real .env is never put back and its only
#    copy is deleted.
# --------------------------------------------------------------------------- #
def test_reopen_never_deletes_a_kept_file_it_did_not_put_back(env):
    hook = os.path.join(env["repo"], ".git", "hooks", "post-checkout")
    write(hook, "#!/bin/sh\n[ -f .env ] || cp .env.example .env\nexit 0\n")
    os.chmod(hook, 0o755)
    commit(env["repo"], ".env.example", "API_KEY=changeme\n")
    commit(env["repo"], ".gitignore", ".env\n")
    entry, path = closed(env, "w-env")
    # What the person (or the agent) put in it: the real key.
    write(os.path.join(path, ".env"), "API_KEY=sk-live-the-only-copy\n")
    # Now kept by itself (a .env that exists nowhere else); the copy aside
    # is the person's "Put it away".
    assert not ft.tidy(entry, usage(env))["ok"]
    r = ft.tidy(entry, usage(env), person=True)
    assert r["ok"], r
    assert not os.path.exists(path)
    # 1.0 (after judge 8): the folder moved whole into the holding folder,
    # its .env with it (nothing is kept aside, nothing deleted).
    from backend.web.core import holding

    kept = holding.read(stored("w-env-1")[ft.MARK]["held"])["folder"]
    assert open(os.path.join(kept, ".env")).read().startswith("API_KEY=sk-live")
    assert ft.bring_back(stored("w-env-1"), prepare=False)
    back = open(os.path.join(path, ".env")).read()
    survives = back.startswith("API_KEY=sk-live") or (
        os.path.isfile(os.path.join(kept, ".env"))
    )
    assert survives, (
        "after Reopen the folder's .env is %r and the kept copy of the real "
        "one was deleted" % back
    )


# --------------------------------------------------------------------------- #
# 2. Throw it away: "a patch is saved first (worktree_gc.save_work); if that
#    fails, nothing is thrown away". The patch is ``git diff`` without
#    ``--no-textconv``: a file with a textconv diff driver (git-crypt,
#    *.docx, *.gpg) is saved as its converted text, a patch that cannot be
#    applied. The reset --hard then loses the work for good.
# --------------------------------------------------------------------------- #
def test_throw_away_saves_a_patch_that_brings_the_work_back(env, monkeypatch):
    from backend.web.core import kept_work

    commit(env["repo"], ".gitattributes", "*.dat diff=conv\n")
    commit(env["repo"], "notes.dat", "v1\n")
    git(env["repo"], "config", "diff.conv.textconv", "tr a-z A-Z <")
    entry, path = closed(env, "w-conv")
    write(os.path.join(path, "notes.dat"), "v2 two days of work\n")
    monkeypatch.setattr(kept_work, "_find", lambda eid, srv=None: entry)
    monkeypatch.setattr(kept_work, "_refusal", lambda e, srv=None: "")
    monkeypatch.setattr(
        "backend.web.core.worktree_gc_driver.build_usage", lambda *a, **k: usage(env)
    )
    r = kept_work.discard("w-conv-1", True)
    assert r["ok"], r
    # 1.0 (after judge 8): Throw away moves the folder whole into the
    # holding folder (no patch to get wrong); Put back brings the work back.
    from backend.web.core import holding

    assert not os.path.exists(path)
    holding.put_back(holding.find(path)["id"])
    got = open(os.path.join(path, "notes.dat")).read()
    assert got == "v2 two days of work\n", (
        "Put back does not bring the thrown-away work back: %r" % got
    )


# --------------------------------------------------------------------------- #
# 3. session_reap.NEVER is documented as "Never ended, whoever started them"
#    (databases, tmux/screen servers, editors) — but the list is applied to
#    the Shell pane only. Started from the AGENT pane ("start the dev
#    database" on the person's data dir, a second tmux server with its own
#    sessions), it is ended at the close, SIGKILL after 10 s.
# --------------------------------------------------------------------------- #
@needs_tmux
def test_a_database_started_from_the_agent_pane_is_never_ended(
    tmuxdir, reaping, tmp_path
):
    base, make = tmuxdir
    t = make("agent")
    data = tmp_path / "pgdata"  # the person's database, outside the folder
    data.mkdir()
    created_at = time.time() - 5
    t("new-session", "-d", "-s", "mindflock_db")
    db = t.start_detached(
        "mindflock_db", base, _program_named(base, "postgres", listen=True), str(data)
    )
    try:
        assert sr.command(db) == "postgres"
        record = st.Teardown(
            title="db",
            agent_tmux="mindflock_db",
            created=_iso(created_at),
            panes={"agent": t.capture("mindflock_db")},
        )
        t("kill-session", "-t", "=mindflock_db")
        st._reap_marked(record, "agent")
        _wait_dead(db, 2.0)
        assert _alive(db), (
            "closing the session ended postgres (working in %s), a program "
            "that serves a port: never ended by a close (judge 5)" % data
        )
    finally:
        if _alive(db):
            os.kill(db, 9)


# --------------------------------------------------------------------------- #
# 4. Inherited is not owned. A MindFlock server started from a session's
#    pane (`mindflock serve` typed in a lead's Shell or agent pane while
#    developing, `mindflock devices bootstrap --join` which starts one via
#    cli._start_server_detached; restart.py's execv keeps that environment
#    for every later restart) carries the pane's TMUX and TMUX_PANE, and so
#    does everything IT spawns — the machine-wide MCP bridge every window
#    shares (mcp_share._start: env=dict(os.environ)), its other helpers.
#    When that session closes, the server spares only itself and its
#    parents: its children are ended.
# --------------------------------------------------------------------------- #
@needs_tmux
def test_closing_a_session_never_ends_what_the_server_itself_started(
    tmuxdir, reaping, monkeypatch
):
    base, make = tmuxdir
    t = make("lead")
    created_at = time.time() - 30
    t("new-session", "-d", "-s", "mindflock_lead")
    cap = t.capture("mindflock_lead")
    # This process plays the MindFlock server started from that pane.
    monkeypatch.setenv("TMUX", "%s,%d,0" % (cap["socket"], cap["server"]))
    monkeypatch.setenv("TMUX_PANE", cap["ids"][0])
    bridge = subprocess.Popen(  # what mcp_share._start does, detached
        [sys.executable, "-c", "import time; time.sleep(300)"],
        start_new_session=True,
        env=dict(os.environ),
    )
    try:
        time.sleep(1.2)
        cap = t.capture("mindflock_lead")  # at the close: the bridge is running
        record = st.Teardown(
            title="lead",
            agent_tmux="mindflock_lead",
            created=_iso(created_at),
            panes={"agent": cap},
        )
        t("kill-session", "-t", "=mindflock_lead")
        st._reap_marked(record, "agent")
        time.sleep(0.5)
        assert bridge.poll() is None, (
            "closing 'lead' ended pid %d, a child of the MindFlock server "
            "(the shared MCP bridge), because the server was started from "
            "that pane" % bridge.pid
        )
    finally:
        if bridge.poll() is None:
            bridge.kill()
        bridge.wait(5)


# --------------------------------------------------------------------------- #
# 5. Branch tidy counts a remote-tracking ref as "on a remote". MindFlock
#    never prunes refs/remotes (it fetches only the base branches), so a
#    branch deleted on the server (a PR closed unmerged, its branch removed
#    on GitHub) still "is on a remote" here: the local branch — the last real
#    copy — goes, its pin expires 30 days later because the stale ref "holds"
#    it, and the next `git fetch --prune` by the person drops the commits.
# --------------------------------------------------------------------------- #
def test_a_branch_whose_remote_copy_is_gone_is_never_lost(env):
    from backend.web.core import branch_tidy as bt

    origin = env["tmp"] / "origin.git"
    git(env["tmp"], "init", "-q", "--bare", "-b", "main", str(origin))
    repo = env["repo"]
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")
    git(repo, "checkout", "-q", "-b", "agent/try-retry")
    sha = commit(repo, "retry.py", "an approach nobody merged\n")
    git(repo, "push", "-q", "origin", "agent/try-retry")
    git(repo, "checkout", "-q", "main")
    # Someone deletes the PR's branch on the server (from another clone).
    other = env["tmp"] / "other"
    git(env["tmp"], "clone", "-q", str(origin), str(other))
    git(other, "push", "-q", "origin", "--delete", "agent/try-retry")
    assert git(origin, "branch", "--list", "agent/try-retry") == ""
    got = bt.tidy_repo(repo, {"agent/try-retry": {"base": "main"}})
    later = time.time() + 31 * 86400
    bt.tidy_repo(repo, {}, now=later)  # the pin's expiry, a month on
    git(repo, "fetch", "-q", "--prune")  # the person's next pull
    holders = git(repo, "for-each-ref", "--contains", sha, "--format=%(refname)")
    assert holders, (
        "agent/try-retry's commit %s is on no ref any more: removed %r because "
        "a stale origin/agent/try-retry 'held' it" % (sha[:10], got["removed"])
    )


# --------------------------------------------------------------------------- #
# 6. state.py moves a newer MindFlock's state.json aside as
#    state.json.newer-<ts> and promises "no byte of the newer state is ever
#    destroyed" — the only copy of every session's record after a
#    downgrade. tidy_home keeps the newest 5 and removes the rest, so a
#    desktop app and a CLI of different versions taking turns on one home
#    (two MindFlocks on one computer) delete the one that held the sessions.
# --------------------------------------------------------------------------- #
def test_a_newer_state_backup_is_never_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    home = tmp_path / "home"
    home.mkdir()
    first = home / "state.json.newer-20261201-090000"
    first.write_text('{"schema_version": 99, "instances": ["60 sessions"]}')
    os.utime(first, (time.time() - 20 * 86400,) * 2)
    for i in range(5):
        p = home / ("state.json.newer-2026121%d-090000" % i)
        p.write_text('{"schema_version": 99, "instances": []}')
        os.utime(p, (time.time() - (10 - i) * 86400,) * 2)
    made_by_us.tidy_home(str(home))
    assert first.exists(), (
        "tidy_home removed %s, the only copy of the newer MindFlock's sessions"
        % first.name
    )


# --------------------------------------------------------------------------- #
# 7. macOS: "a process in it" never keeps a folder. The tidy's usage reads
#    processes with disk_ledger.Procs.scan(), which needs /proc: on macOS it
#    is "blind" (empty) and using() answers "" — nothing running — and
#    neither finished_tidy nor kept_work looks at ``blind``. A dev server, a
#    long run writing its output, the person's terminal or editor in the
#    folder: the folder is removed under them (same for Throw it away).
# --------------------------------------------------------------------------- #
def test_a_folder_a_program_is_running_in_is_kept(env):
    from backend.web.core import finished_tidy_driver as ftd

    entry, path = closed(env, "w-busy")
    run = subprocess.Popen(["sleep", "300"], cwd=path)
    try:
        time.sleep(0.5)
        u = ftd._usage(None)  # what the server's pass builds
        r = ft.tidy(entry, u)
        assert os.path.isdir(path) and not r["ok"], (
            "the folder was removed while process %d (sleep) ran in it: %r "
            "(processes blind: %s)"
            % (run.pid, r, getattr(getattr(u, "proc_index", None), "blind", "?"))
        )
    finally:
        run.kill()
        run.wait(5)


# --------------------------------------------------------------------------- #
# 8. Reopen of a tidied session runs `git worktree prune` on the whole
#    repository (_bring_back_locked, and _take_back on any failure). The
#    branch's own stray sweep refuses exactly that unless every stale entry
#    is MindFlock's — Reopen doesn't ask. A worktree the person made by hand
#    on an external drive that is unplugged right then loses its
#    registration (its HEAD, index and logs): plugged back in, git no longer
#    knows it.
# --------------------------------------------------------------------------- #
def test_reopen_never_prunes_a_worktree_on_a_drive_that_is_gone(env):
    drive = env["tmp"] / "Volumes" / "ext"
    mine = drive / "big-refactor"
    git(env["repo"], "worktree", "add", "-q", "-b", "mine", str(mine), "main")
    write(str(mine / "staged.py"), "staged, not committed\n")
    git(mine, "add", "staged.py")
    entry, path = closed(env, "w-prune")
    assert ft.tidy(entry, usage(env))["ok"]
    unplugged = env["tmp"] / "Volumes" / "ext-unplugged"
    os.rename(str(drive), str(unplugged))  # the drive is gone
    try:
        assert ft.bring_back(stored("w-prune-1"), prepare=False)
    finally:
        os.rename(str(unplugged), str(drive))  # plugged back in
    cp = subprocess.run(
        ["git", "-C", str(mine), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0 and "staged.py" in cp.stdout, (
        "the hand-made worktree on the external drive is broken after a "
        "Reopen elsewhere: %s" % (cp.stderr.strip() or cp.stdout)
    )
