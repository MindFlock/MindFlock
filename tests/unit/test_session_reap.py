"""A closed session's own processes end with it, and nobody else's do.

On a scratch tmux server (its own -S socket, never the user's): what is in
the AGENT pane's process tree when the close reads it (pid, start time,
executable, the boot), or carries that pane in its environment after
leaving the tree (double fork + setsid), is ended after the kill, even once
it was reparented — unless it serves a port; the Shell tab's is never
ended, only listed; a capture of another boot, a recycled pid, a process
older than the session and the caller itself are never touched.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

from backend.web.core import session_reap as sr
from tests import short_tmp

pytestmark = pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)

#: A process that leaves its pane's process tree (double fork + setsid), keeps
#: running with the pane's environment, and writes its pid to a file.
DETACH = r"""
import os, sys, time
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)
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
    # A zombie is not alive.
    out = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    )
    return bool(out.stdout.strip()) and not out.stdout.strip().startswith("Z")


class Tmux:
    def __init__(self, base: str, name: str):
        self.sock = os.path.join(base, name + ".sock")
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
        """What session_reap.panes reads, on this scratch server."""
        out = self(
            "list-panes",
            "-s",
            "-t",
            "=" + session,
            "-F",
            "#{socket_path}\t#{pane_id}\t#{pane_pid}",
        )
        sock, pane, pid = out.stdout.strip().splitlines()[0].split("\t")
        return sr.capture([int(pid)], [pane], sock)

    def run(self, session, line):
        self("send-keys", "-t", "=" + session + ":", line, "Enter")

    def detach_child(self, session, pidfile):
        script = os.path.join(os.path.dirname(pidfile), "detach.py")
        with open(script, "w") as fh:
            fh.write(DETACH)
        self(
            "send-keys",
            "-t",
            "=" + session + ":",
            "%s %s %s" % (sys.executable, script, pidfile),
            "Enter",
        )
        for _ in range(100):
            if os.path.exists(pidfile) and open(pidfile).read().strip():
                return int(open(pidfile).read())
            time.sleep(0.1)
        raise AssertionError("the detached child never started")


@pytest.fixture
def scratch():
    base = short_tmp.mkdtemp("mfrp")
    servers = []

    def make(name):
        t = Tmux(base, name)
        servers.append(t)
        return t

    yield base, make
    for t in servers:
        t("kill-server", check=False)
    shutil.rmtree(base, ignore_errors=True)


#: Stays in the pane's tree (a plain background job) and writes its pid.
# It outlives the hangup by catching it, not by ignoring it: a job that
# ignores it (nohup) is detached on purpose and never signalled (judge 14).
STAY = r"""
import signal, sys, time
signal.signal(signal.SIGHUP, lambda *a: None)
open(sys.argv[1], "w").write(__import__("os").getpid().__str__())
time.sleep(120)
"""


def _wait_pid(pf: str) -> int:
    for _ in range(100):
        if os.path.exists(pf) and open(pf).read().strip():
            return int(open(pf).read())
        time.sleep(0.1)
    raise AssertionError("it never started")


def _gone(pid: int) -> bool:
    for _ in range(50):
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


def _stay(t, base, session, name="stay") -> int:
    script = os.path.join(base, name + ".py")
    with open(script, "w") as fh:
        fh.write(STAY)
    pf = os.path.join(base, name + ".pid")
    t.run(session, "%s %s %s >/dev/null 2>&1 &" % (sys.executable, script, pf))
    return _wait_pid(pf)


def _kill(*pids):
    for p in pids:
        try:
            os.kill(p, 9)
        except OSError:
            pass


def test_what_was_in_the_panes_tree_ends_with_its_session(scratch):
    base, make = scratch
    t = make("a")
    since = time.time() - 1
    t("new-session", "-d", "-s", "work", "-x", "80", "-y", "10")
    pid = _stay(t, base, "work")
    try:
        captured = t.panes("work")  # at the close, before the kill
        assert pid in [r["pid"] for r in captured["tree"]]
        t("kill-session", "-t", "=work")
        time.sleep(0.3)
        assert _alive(pid), "nohup: it outlives the tmux session"
        procs = sr.find([captured], since=since)
        assert pid in [p for p, _ in procs]
        assert pid in sr.end(procs, grace=1.0)
        assert _gone(pid)
    finally:
        _kill(pid)


def test_what_left_the_tree_is_left_running_and_listed(scratch):
    """Judge 6's ruling: a job the agent detached from its pane (nohup, a
    double fork, setsid) left the tree on purpose. The pane's mark in its
    environment finds it, so it is listed, but only what is still in the
    pane's tree ends with a close."""
    base, make = scratch
    t = make("b")
    t("new-session", "-d", "-s", "work", "-x", "80", "-y", "10")
    pid = t.detach_child("work", os.path.join(base, "child.pid"))
    try:
        captured = t.panes("work")
        assert pid not in [r["pid"] for r in captured["tree"]]
        if not captured["left"]:
            pytest.skip("a Mac's ps -E shows no environment for this program")
        assert pid in [r["pid"] for r in captured["left"]]
        t("kill-session", "-t", "=work")
        procs = sr.find([captured], since=time.time() - 60)
        assert pid in [p for p, _ in procs]
        # The pane's shell may outlive kill-session by a moment (its SIGHUP):
        # then it is found too, and ends with the close, or has ended by
        # the time it is judged and is in neither list. What this test is
        # about is the detached job.
        ok, left = sr.judge(procs, captured)
        assert pid not in [p for p, _ in ok], ok
        assert [r["why"] for r in left if r["pid"] == pid] == [sr.W_DETACHED], left
        assert all(r["why"] != sr.W_UNSURE for r in left), left
        ok, left = sr.judge(procs, captured, own=False)  # the Shell tab's
        assert not ok
        assert [r["why"] for r in left if r["pid"] == pid] == [sr.W_SHELL], left
    finally:
        _kill(pid)


def test_a_capture_of_another_boot_ends_nothing(scratch):
    base, make = scratch
    t = make("c")
    t("new-session", "-d", "-s", "work")
    pid = _stay(t, base, "work")
    try:
        captured = dict(t.panes("work"), boot="the boot before")
        assert sr.find([captured]) == []
        assert sr.find([{k: v for k, v in captured.items() if k != "boot"}]) == []
    finally:
        _kill(pid)


def test_a_process_older_than_the_session_is_not_its(scratch):
    base, make = scratch
    t = make("d")
    t("new-session", "-d", "-s", "work")
    pid = _stay(t, base, "work")
    try:
        captured = t.panes("work")
        assert sr.find([captured], since=time.time() + 3600) == []
    finally:
        _kill(pid)


def test_a_recycled_pid_is_never_signalled(scratch):
    base, make = scratch
    t = make("e")
    t("new-session", "-d", "-s", "work")
    pid = _stay(t, base, "work")
    try:
        captured = t.panes("work")
        for r in captured["tree"]:
            r["start"] -= 3600  # another process had that pid an hour ago
        assert sr.find([captured]) == []
        assert sr.end([(pid, time.time() - 3600)], grace=0.2) == []
        assert _alive(pid)
    finally:
        _kill(pid)


def test_never_this_process_nor_what_it_started():
    child = subprocess.Popen(["sleep", "30"])
    try:
        captured = sr.capture([os.getpid()])
        assert captured and child.pid in [r["pid"] for r in captured["tree"]]
        assert sr.find([captured]) == []
    finally:
        child.kill()
        child.wait()


def test_nothing_captured_finds_nothing():
    assert sr.find([]) == []
    assert sr.find([{}]) == []


#: Listens on a port of its own (a dev server), then stays; writes its pid.
SERVE = r"""
import os, socket, sys, time
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen(1)
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(120)
"""


def _serve(t, base, session, name="serve") -> int:
    script = os.path.join(base, name + ".py")
    with open(script, "w") as fh:
        fh.write(SERVE)
    pf = os.path.join(base, name + ".pid")
    t.run(session, "nohup %s %s %s >/dev/null 2>&1 &" % (sys.executable, script, pf))
    return _wait_pid(pf)


def test_a_close_ends_its_own_and_lists_what_it_leaves(scratch, tmp_path, monkeypatch):
    from backend.web.core import made_by_us
    from backend.web.core import session_teardown as st

    base, make = scratch
    t = make("close")
    own = tmp_path / "wt"
    own.mkdir()
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    monkeypatch.setattr(st, "_warn", lambda *a: None)
    monkeypatch.setattr(sr, "GRACE_S", 2.0)
    monkeypatch.setattr(sr, "_left_path", lambda: str(tmp_path / "left_running.json"))
    named = []
    monkeypatch.setattr(st, "_note_ended", lambda record, ended: named.extend(ended))
    since = time.time() - 5
    t("new-session", "-d", "-s", "w_agent", "-c", str(own))
    t("new-session", "-d", "-s", "w_shell", "-c", str(own))
    mine = _stay(t, base, "w_agent", "mine")
    served = _serve(t, base, "w_agent", "served")
    person = _stay(t, base, "w_shell", "person")
    try:
        record = st.Teardown(
            title="w",
            agent_tmux="w_agent",
            shell_tmux="w_shell",
            worktree=str(own),
            entry_id="rc1",
            created=__import__("datetime").datetime.fromtimestamp(since).isoformat(),
            panes={"agent": t.panes("w_agent"), "shell": t.panes("w_shell")},
            pressed=True,  # a close a person pressed: only then does the reap end
        )
        t("kill-session", "-t", "=w_agent")
        t("kill-session", "-t", "=w_shell")
        st._reap_marked(record, "agent")
        st._reap_marked(record, "shell")
        assert _gone(mine)
        assert any("(pid %d)" % mine in x for x in named)
        assert _alive(served), "a program serving a port was ended"
        assert _alive(person), "a program started in the Shell tab was ended"
        listed = {r["pid"]: r for r in sr.left_running()}
        assert set(listed) == {served, person}
        assert listed[served]["serves"] and listed[served]["why"].startswith(
            "it serves port "
        )
        assert listed[person]["why"] == sr.W_SHELL
        # The person's End it: only that very process, then it is gone.
        assert sr.end_left(served, listed[served]["start"] + 30) != ""
        assert sr.end_left(served, listed[served]["start"]) == ""
        assert _gone(served)
    finally:
        _kill(mine, served, person)


# --------------------------------------------------------------------------- #
# The session's own agent is never "a program still running" for its Delete
# --------------------------------------------------------------------------- #
_SERVE = (
    "import signal, socket, sys, time\n"
    "if sys.argv[1] == 'nohup': signal.signal(signal.SIGHUP, signal.SIG_IGN)\n"
    "s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(1)\n"
    "time.sleep(60)\n"
)
_PANE = (
    "import subprocess, sys, time\n"
    "serve = sys.argv[1]\n"
    "agent = subprocess.Popen([sys.executable, '-c', serve, 'agent'])\n"
    "tool = subprocess.Popen([sys.executable, '-c', serve, 'tool'], start_new_session=True)\n"
    "kept = subprocess.Popen([sys.executable, '-c', serve, 'nohup'])\n"
    "print(agent.pid, tool.pid, kept.pid, flush=True)\n"
    "time.sleep(60)\n"
)


@pytest.fixture
def agent_pane(tmp_path):
    """A pane stand-in in ``tmp_path/wt``: its own process (a session and
    group leader, as tmux makes a pane's), and three children working in
    the folder, each listening on a port: the agent CLI (in the pane's
    group, as the launcher starts it; the owner's was Claude Code's
    ``2.1.358``), a tool's server the agent started in a session of its own,
    and one that ignores the hangup (``nohup``)."""
    import signal

    wt = tmp_path / "wt"
    wt.mkdir()
    root = subprocess.Popen(
        [sys.executable, "-c", _PANE, _SERVE],
        cwd=str(wt),
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    agent, tool, kept = (int(x) for x in root.stdout.readline().split())
    time.sleep(0.5)  # the children listen and set their signal masks
    try:
        yield {
            "wt": str(wt),
            "root": root.pid,
            "agent": agent,
            "tool": tool,
            "kept": kept,
        }
    finally:
        for p in (tool,):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        try:
            os.killpg(root.pid, signal.SIGKILL)
        except OSError:
            pass
        root.wait(timeout=5)


@pytest.mark.skipif(sys.platform == "win32", reason="process groups")
def test_the_hangup_reaches_the_panes_own_group_only(agent_pane):
    cap = sr.capture([agent_pane["root"]])
    hung = sr.hung_up(cap)
    assert agent_pane["root"] in hung and agent_pane["agent"] in hung, (hung, cap)
    assert agent_pane["tool"] not in hung  # a session of its own
    assert agent_pane["kept"] not in hung  # ignores the hangup


@pytest.mark.skipif(sys.platform == "win32", reason="process groups")
def test_a_delete_never_names_the_sessions_own_agent_as_still_running(
    agent_pane, monkeypatch
):
    """Seen on the owner's laptop: "2.1.358 is still running in this folder …
    End them and delete" — Claude Code itself, spared by the reap as a
    process serving a port. The kill's hangup ends it; what outlives the
    hangup is still named."""
    # This test's own children stand for the pane's: the rule that spares
    # what the server (here: pytest) started is off.
    monkeypatch.setattr(sr, "_spared", lambda table: {0, 1, os.getpid()})
    cap = sr.capture([agent_pane["root"]])
    monkeypatch.setattr(
        sr, "panes", lambda name, jobs=False: cap if name == "a" else {}
    )
    got = {r["pid"] for r in sr.survivors_in("a", "sh", agent_pane["wt"])}
    assert agent_pane["agent"] not in got and agent_pane["root"] not in got, got
    assert {agent_pane["tool"], agent_pane["kept"]} <= got, got


def test_hung_up_reads_nothing_without_roots():
    assert sr.hung_up({}) == set()
    assert sr.hung_up({"tree": [{"pid": 5, "start": 1.0}], "roots": []}) == set()
