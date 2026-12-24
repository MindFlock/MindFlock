"""What never moves by itself (core.placement_handoff.checks; SPEC §13.1
"Never moved automatically").

What is pinned:

- a session serving a port stays ("stays: dev server on :5173") and never
  moves automatically; by hand it may; a port that can't be read keeps it
  here too (fails closed);
- a session in the person's own folder (in place) never moves by itself,
  and by hand the person is asked "Move it anyway?" first;
- the bundle path (no remote, or no checkout there) is for moves by hand;
- a session moved here in the last hour stays, and that survives a restart
  (a file), follows a rename and is bound to that very session;
- the port readers: /proc where it exists, else lsof, else netstat.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from backend.web.core import placement_handoff as Hd
from backend.web.core import send_session as SS

CREATED = _dt.datetime(2026, 12, 1, 9, 0, 0)


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path, remote=False):
    os.makedirs(path)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    with open(os.path.join(path, "app.py"), "w") as f:
        f.write("print('v1')\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "one")
    if remote:
        git(path, "remote", "add", "origin", "https://example.invalid/acme/api.git")
    return path


class _Here:
    """One running, idle session "web" here, at a turn boundary, with no
    fence and nothing typed; its ports and remote are what a test says."""

    def __init__(self, tmp_path, monkeypatch, *, in_place=False, path=None):
        self.path = path or _repo(str(tmp_path / "web"), remote=True)
        self.inst = SimpleNamespace(
            Title="web",
            Program="claude",
            Path=self.path,
            InPlace=in_place,
            CreatedAt=CREATED,
            GetWorktreePath=lambda: self.path,
        )
        srv = SimpleNamespace(ENGINE=SimpleNamespace(instances={"web": self.inst}))
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(
            Hd, "_row", lambda t: {"title": t, "activity": "idle", "status": "ready"}
        )
        monkeypatch.setattr(Hd, "_fenced", lambda inst, t: False)
        monkeypatch.setattr(Hd, "_not_running", lambda inst, t: "")
        monkeypatch.setattr(Hd, "_draft_in_box", lambda inst, t: False)
        self.ports = []
        self.scans = 0

        def ports(title):
            self.scans += 1
            return self.ports

        monkeypatch.setattr(Hd, "serving_ports", ports)


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_RECENT_FILE", str(tmp_path / "placement_recent.json")
    )
    Hd._reset_for_tests()
    yield
    Hd._reset_for_tests()


def _refused(title="web", **kw):
    with pytest.raises(Hd.Refusal) as got:
        Hd.checks(title, **kw)
    return got.value


# --------------------------------------------------------------------------- #
# Serving a port
# --------------------------------------------------------------------------- #
class TestServingAPort:
    def test_a_dev_server_keeps_it_here_and_says_so(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        h.ports = [5173]
        r = _refused(auto=True)
        assert r.code == "serving" and r.extra["ports"] == [5173]
        assert r.extra["stays"] == "dev server on :5173"
        assert ":5173" in r.message
        # This computer's list: "stays: dev server on :5173".
        assert Hd.stays("web") == "dev server on :5173"

    def test_by_hand_it_may_move_and_nothing_is_scanned(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        h.ports = [5173]
        inst, _row = Hd.checks("web")
        assert inst is h.inst and h.scans == 0

    def test_several_ports_are_all_named(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        h.ports = [3000, 5173]
        assert Hd.stays("web") == "dev server on :3000, :5173"

    def test_no_port_and_all_else_fine_moves(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        assert Hd.stays("web") == ""
        assert h.scans == 1

    def test_ports_that_cant_be_read_keep_it_here(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        h.ports = None
        r = _refused(auto=True)
        assert r.code == "unchecked"
        assert "whether it serves a port" in r.extra["unchecked"]
        # By hand nothing is asked about ports.
        Hd.checks("web")

    def test_a_move_by_itself_is_refused_before_anything_leaves(
        self, tmp_path, monkeypatch
    ):
        h = _Here(tmp_path, monkeypatch)
        h.ports = [5173]
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": "mini"})
        res = asyncio.run(Hd.move("web", "mini", auto=True, reason="memory is low"))
        assert res["state"] == "refused" and res["code"] == "serving"
        assert Hd.moves() == []


# --------------------------------------------------------------------------- #
# In place (the person's own folder)
# --------------------------------------------------------------------------- #
class TestInPlace:
    def test_never_by_itself(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch, in_place=True)
        r = _refused(auto=True)
        assert r.code == "in_place" and not r.extra.get("ask")
        assert Hd.stays("web") == "works in your own folder"
        assert h.scans == 0  # cheap rules first

    def test_by_hand_the_person_is_asked_move_anyway(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch, in_place=True)
        r = _refused()
        assert r.code == "in_place" and r.extra["ask"] and r.extra["in_place"]
        assert r.message.endswith("Move it anyway?")
        assert h.path in r.message and "your own folder" in r.message
        assert r.body()["ask"] is True  # what the route sends the UI
        # The person said move anyway.
        inst, _row = Hd.checks("web", unchecked_ok=True)
        assert inst is h.inst

    def test_one_question_with_what_couldnt_be_checked(self, tmp_path, monkeypatch):
        _Here(tmp_path, monkeypatch, in_place=True)
        monkeypatch.setattr(Hd, "_fenced", lambda inst, t: None)
        r = _refused()
        assert r.code == "in_place" and r.extra["ask"]
        assert r.extra["unchecked"] and "couldn't check" in r.message
        Hd.checks("web", unchecked_ok=True)

    def test_a_folder_mindflock_made_is_not_the_persons(self, tmp_path, monkeypatch):
        from backend.config import config as C

        home = tmp_path / "mfhome"
        landed = _repo(str(home / "inbox" / "t1" / "api"), remote=True)
        monkeypatch.setattr(C, "GetConfigDir", lambda: str(home))
        h = _Here(tmp_path, monkeypatch, in_place=True, path=landed)
        assert not Hd._own_folder(h.inst)
        Hd.checks("web")  # nothing asked


# --------------------------------------------------------------------------- #
# The bundle path
# --------------------------------------------------------------------------- #
class TestBundlePath:
    def test_no_remote_stays(self, tmp_path, monkeypatch):
        bare = _repo(str(tmp_path / "local-only"))
        _Here(tmp_path, monkeypatch, path=bare)
        assert Hd._has_remote(SimpleNamespace(GetWorktreePath=lambda: bare)) is False
        r = _refused(auto=True)
        assert r.code == "bundle_only"
        assert Hd.stays("web") == "needs the bundle path"
        Hd.checks("web")  # by hand it may go as a bundle

    def test_a_remote_is_fine_and_no_workspace_cant_tell(self, tmp_path):
        withr = _repo(str(tmp_path / "r"), remote=True)
        assert Hd._has_remote(SimpleNamespace(GetWorktreePath=lambda: withr)) is True
        gone = SimpleNamespace(GetWorktreePath=lambda: str(tmp_path / "nope"))
        assert Hd._has_remote(gone) is None

    def test_unknown_remote_keeps_it_here(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: None)
        r = _refused(auto=True)
        assert r.code == "unchecked" and h.scans == 0

    @pytest.mark.parametrize("why", ["no_checkout", "no_remote"])
    def test_auto_refuses_when_the_device_has_no_checkout(
        self, tmp_path, monkeypatch, why
    ):
        """The device decides the way: a remote is not enough when that
        computer has no copy of the repository."""
        h = _Here(tmp_path, monkeypatch)
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": "mini"})
        url = "" if why == "no_remote" else "https://example.invalid/acme/api.git"
        monkeypatch.setattr(
            SS,
            "local_facts",
            lambda inst, title, allow_dirty=False: {
                "wt": h.path,
                "branch": "main",
                "url": url,
            },
        )

        async def find_repo(dev, facts):
            raise Hd.Refusal(404, "repo_missing", "no copy there")

        monkeypatch.setattr(SS, "find_repo", find_repo)

        async def run(fn, *a, **k):
            return fn(*a, **k)

        sent = []

        async def transfer(*a, **k):
            sent.append(a)
            return {"id": "t"}

        from backend.web.core import send_files as SF

        monkeypatch.setattr(SF, "transfer", transfer)
        res = asyncio.run(Hd.move("web", "mini", auto=True, run=run))
        assert res["state"] == "refused" and res["code"] == "bundle_only"
        assert sent == [] and Hd.moves() == []


# --------------------------------------------------------------------------- #
# Moved in the last hour
# --------------------------------------------------------------------------- #
class TestMovedRecently:
    def test_a_session_moved_here_stays_an_hour(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        Hd.note_moved(h.inst, "web", "laptop")
        r = _refused(auto=True)
        assert r.code == "moved_recently"
        assert Hd.stays("web") == "moved here in the last hour"
        Hd.checks("web")  # by hand it may
        # An hour later it may move by itself again.
        real = time.time
        monkeypatch.setattr(Hd.time, "time", lambda: real() + Hd.RECENT_S + 1)
        assert Hd.moved_ago(h.inst, "web") is None

    def test_it_survives_a_restart(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        Hd.note_moved(h.inst, "web", "laptop")
        on_disk = json.load(open(os.environ["MINDFLOCK_PLACEMENT_RECENT_FILE"]))
        assert on_disk["web"]["from"] == "laptop"
        Hd._reset_for_tests()  # a new process reads the file
        assert _refused(auto=True).code == "moved_recently"

    def test_a_later_session_of_that_name_is_not_it(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        Hd.note_moved(h.inst, "web")
        h.inst.CreatedAt = CREATED + _dt.timedelta(hours=1)
        assert Hd.moved_ago(h.inst, "web") is None

    def test_it_follows_a_rename_and_goes_with_the_session(self, tmp_path, monkeypatch):
        h = _Here(tmp_path, monkeypatch)
        Hd.note_moved(h.inst, "web")
        Hd.rename_received("web", "web-2")
        assert Hd.moved_ago(h.inst, "web") is None
        assert Hd.moved_ago(h.inst, "web-2") is not None
        Hd.forget_received("web-2")
        assert Hd.moved_ago(h.inst, "web-2") is None

    def test_a_received_copy_is_noted(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Hd._input_hold, "hold", lambda *a, **k: None)
        inst = SimpleNamespace(Title="moved", CreatedAt=CREATED)
        err = Hd.arm_receive(
            inst,
            "moved",
            {"id": "abcdef0123", "transfer": "", "tree": "a" * 40},
            in_place=False,
            repo_path="",
            sender="laptop",
        )
        assert err == ""
        assert Hd.moved_ago(inst, "moved") is not None

    def test_the_store_is_registered_for_renames(self):
        from backend.web.core import rename

        assert "placement_recent.json" in rename.registered_files()


# --------------------------------------------------------------------------- #
# Reading the ports
# --------------------------------------------------------------------------- #
def _cp(rc=0, out="", err=""):
    return SimpleNamespace(returncode=rc, stdout=out, stderr=err)


class TestPortReaders:
    def test_lsof_output(self, monkeypatch):
        from backend.web.core import proc

        seen = []

        def run(argv, **kw):
            seen.append(argv)
            return _cp(
                0, "p101\nf20\nn*:5173\np102\nf7\nn127.0.0.1:8000\nn[::1]:9229\n"
            )

        monkeypatch.setattr(proc, "run_capped", run)
        assert Hd._lsof_ports({101, 102}) == {5173, 8000, 9229}
        assert "-sTCP:LISTEN" in seen[0] and "101,102" in seen[0]

    def test_lsof_found_nothing_vs_failed(self, monkeypatch):
        from backend.web.core import proc

        monkeypatch.setattr(proc, "run_capped", lambda argv, **kw: _cp(1))
        assert Hd._lsof_ports({1}) == set()
        monkeypatch.setattr(
            proc, "run_capped", lambda argv, **kw: _cp(1, err="lsof: bad option")
        )
        assert Hd._lsof_ports({1}) is None

        def missing(argv, **kw):
            raise FileNotFoundError("lsof")

        monkeypatch.setattr(proc, "run_capped", missing)
        assert Hd._lsof_ports({1}) is None

    MAC = (
        "Active Internet connections (including servers)\n"
        "Proto Recv-Q Send-Q  Local Address          Foreign Address        (state)"
        "      rxbytes txbytes rhiwat shiwat  process:pid  state\n"
        "tcp4  0  0  *.5173   *.*   LISTEN   0 0 131072 131072  node:4242  00000\n"
        "tcp6  0  0  ::1.8000 *.*   LISTEN   0 0 131072 131072  python3.12:999 0\n"
        "tcp4  0  0  10.0.0.2.5173  10.0.0.9.5555  ESTABLISHED 1 2 3 4 node:4242 0\n"
    )
    LINUX = (
        "Active Internet connections (only servers)\n"
        "Proto Recv-Q Send-Q Local Address  Foreign Address  State  PID/Program name\n"
        "tcp   0  0  0.0.0.0:5173   0.0.0.0:*  LISTEN  4242/node\n"
        "tcp6  0  0  :::8000        :::*       LISTEN  999/python3\n"
        "tcp   0  0  127.0.0.1:631  0.0.0.0:*  LISTEN  -\n"
    )
    WINDOWS = (
        "  Proto  Local Address   Foreign Address  State      PID\n"
        "  TCP    0.0.0.0:5173    0.0.0.0:0        LISTENING  4242\n"
        "  TCP    0.0.0.0:8000    0.0.0.0:0        LISTENING  999\n"
    )

    @pytest.mark.parametrize(
        "platform,text", [("darwin", MAC), ("linux", LINUX), ("win32", WINDOWS)]
    )
    def test_netstat_output(self, monkeypatch, platform, text):
        from backend.web.core import proc

        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(proc, "run_capped", lambda argv, **kw: _cp(0, text))
        assert Hd._netstat_ports({4242}) == {5173}
        assert Hd._netstat_ports({4242, 999}) == {5173, 8000}
        assert Hd._netstat_ports({7}) == set()

    def test_netstat_without_process_names_cant_tell(self, monkeypatch):
        from backend.web.core import proc

        old_mac = "tcp4  0  0  *.5173  *.*  LISTEN\n"
        monkeypatch.setattr(sys, "platform", "darwin")
        monkeypatch.setattr(proc, "run_capped", lambda argv, **kw: _cp(0, old_mac))
        assert Hd._netstat_ports({4242}) is None

    def test_serving_ports_falls_back_lsof_then_netstat(self, monkeypatch):
        from backend.session import tmux
        from backend.web.core import memory_watch as mw
        from backend.web.core import session_ports as sp

        monkeypatch.setattr(
            mw, "pane_pids", lambda: {tmux.to_mindflock_tmux_name("web"): [10]}
        )
        monkeypatch.setattr(sp, "supported", lambda root=None: False)
        monkeypatch.setattr(sp, "_server_ports", lambda: [8765])
        monkeypatch.setattr(Hd, "_pid_tree", lambda roots: {10, 11})
        monkeypatch.setattr(Hd, "_lsof_ports", lambda pids: {8765, 5173})
        assert Hd.serving_ports("web") == [5173]  # the server's port left out
        monkeypatch.setattr(Hd, "_lsof_ports", lambda pids: None)
        monkeypatch.setattr(Hd, "_netstat_ports", lambda pids: {3000})
        assert Hd.serving_ports("web") == [3000]
        monkeypatch.setattr(Hd, "_netstat_ports", lambda pids: None)
        assert Hd.serving_ports("web") is None
        # No pane read for a running session: can't tell.
        monkeypatch.setattr(mw, "pane_pids", lambda: {})
        assert Hd.serving_ports("web") is None

    def test_serving_ports_reads_proc_where_it_exists(self, monkeypatch):
        from backend.session import tmux
        from backend.web.core import memory_watch as mw
        from backend.web.core import session_ports as sp

        monkeypatch.setattr(
            mw, "pane_pids", lambda: {tmux.to_mindflock_tmux_name("web"): [10]}
        )
        monkeypatch.setattr(sp, "supported", lambda root=None: True)
        monkeypatch.setattr(
            sp,
            "scan",
            lambda panes, **kw: {"web": [{"port": 5173, "loopback": True}]},
        )
        monkeypatch.setattr(
            Hd, "_lsof_ports", lambda pids: pytest.fail("lsof on /proc")
        )
        assert Hd.serving_ports("web") == [5173]

    def test_pid_tree(self, monkeypatch):
        from backend.web.core import proc

        table = "  1     0\n 10     1\n 11    10\n 12    11\n 20     1\n"
        monkeypatch.setattr(proc, "run_capped", lambda argv, **kw: _cp(0, table))
        assert Hd._pid_tree([10]) == {10, 11, 12}

    @pytest.mark.skipif(not shutil.which("lsof"), reason="no lsof here")
    def test_real_lsof_sees_a_real_listener(self):
        """The fallback against the real tool: a child process listening on
        a free port is found by its pid."""
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import socket,time;s=socket.socket();"
                "s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);"
                "s.bind(('127.0.0.1',%d));s.listen();print('up',flush=True);"
                "time.sleep(30)" % port,
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            assert child.stdout.readline().strip() == "up"
            assert port in (Hd._lsof_ports({child.pid}) or set())
            tree = Hd._pid_tree([os.getpid()])
            assert tree is not None and child.pid in tree
        finally:
            child.kill()
            child.wait()
