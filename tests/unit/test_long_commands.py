"""Long commands (core.long_commands): attribution to a session (scope, pane
tree, environment — including a REPARENTED process, the 2026-12-14 case),
the exclusions (agent, MCP, dev servers, watchers, declared jobs, the
server's own tree), the threshold and "still busy", once-per-process
announcing, Leave, and Stop's safety (never outside the session tree, never
another user's process).

Everything runs against a fake /proc built under tmp_path; nothing here
reads or signals a real process."""

from __future__ import annotations

import os
import signal

import pytest

from backend.web.core import long_commands as lc

HZ = lc._hz()
UP = 10_000.0  # seconds since boot at the first look
OLD = 1_000.0  # an old process started at uptime 1000 s (age ~2.5 h)
SCOPE = (
    "/user.slice/user-1000.slice/user@1000.service/app.slice/"
    "app-mindflock.slice/mindflock-mindflock_fix-1797260776307.scope"
)
CLAUDE_GREP = (
    "/usr/bin/zsh -c source /home/u/.claude/shell-snapshots/s.sh && eval "
    "'grep -rIoh foo /home/u' < /dev/null && pwd -P >| /tmp/claude-cwd"
)


class World:
    """A fake /proc: processes, uptime, and a /proc/net/tcp."""

    def __init__(self, root):
        self.root = str(root)
        os.makedirs(self.root, exist_ok=True)
        self.procs = {}
        self.set_uptime(UP)
        os.makedirs(os.path.join(self.root, "net"), exist_ok=True)
        self.listen = []  # socket inodes in LISTEN
        self._write_tcp()

    def set_uptime(self, up):
        self.up = up
        with open(os.path.join(self.root, "uptime"), "w") as fh:
            fh.write("%.2f 1.00\n" % up)

    def _write_tcp(self):
        lines = [
            "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode"
        ]
        for i, inode in enumerate(self.listen):
            lines.append(
                "   %d: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 %d 1"
                % (i, inode)
            )
        with open(os.path.join(self.root, "net", "tcp"), "w") as fh:
            fh.write("\n".join(lines) + "\n")

    def add(
        self,
        pid,
        comm,
        ppid,
        *,
        argv=None,
        started=OLD,
        cpu=0,
        state="S",
        tty=0,
        env=None,
        cgroup="",
        io=None,
        stdout=None,
        sockets=(),
        listens=False,
    ):
        d = os.path.join(self.root, str(pid))
        os.makedirs(os.path.join(d, "fd"), exist_ok=True)
        self.procs[pid] = dict(
            comm=comm, ppid=ppid, started=started, cpu=cpu, state=state, tty=tty
        )
        self._stat(pid)
        with open(os.path.join(d, "cmdline"), "wb") as fh:
            fh.write(b"\0".join(a.encode() for a in (argv or [comm])) + b"\0")
        with open(os.path.join(d, "environ"), "wb") as fh:
            fh.write(b"\0".join(("%s=%s" % kv).encode() for kv in (env or {}).items()))
        with open(os.path.join(d, "cgroup"), "w") as fh:
            fh.write(
                "0::%s\n" % (cgroup or "/user.slice/user-1000.slice/session-1.scope")
            )
        if io is not None:
            self.set_io(pid, io)
        if stdout:
            os.symlink(stdout, os.path.join(d, "fd", "1"))
        for n, inode in enumerate(sockets):
            os.symlink("socket:[%d]" % inode, os.path.join(d, "fd", str(10 + n)))
            if listens:
                self.listen.append(inode)
        self._write_tcp()

    def _stat(self, pid):
        p = self.procs[pid]
        start = int(p["started"] * HZ)
        fields = [p["state"], str(p["ppid"]), "1", "1", str(p["tty"]), "-1", "0"]
        fields += ["0"] * 4  # minflt cminflt majflt cmajflt
        fields += [str(p["cpu"]), "0", "0", "0"]  # utime stime cutime cstime
        fields += ["20", "0", "1", "0", str(start), "1000000", "100"]
        with open(os.path.join(self.root, str(pid), "stat"), "w") as fh:
            fh.write("%d (%s) %s\n" % (pid, p["comm"], " ".join(fields)))

    def burn(self, pid, seconds):
        """``pid`` used ``seconds`` of CPU since the last look."""
        self.procs[pid]["cpu"] += int(seconds * HZ)
        self._stat(pid)

    def set_state(self, pid, state):
        self.procs[pid]["state"] = state
        self._stat(pid)

    def set_io(self, pid, nbytes):
        with open(os.path.join(self.root, str(pid), "io"), "w") as fh:
            fh.write("rchar: %d\nwchar: 0\nsyscr: 1\nsyscw: 0\n" % nbytes)

    def remove(self, pid):
        import shutil

        shutil.rmtree(os.path.join(self.root, str(pid)))
        self.procs.pop(pid, None)


SERVER = 900


@pytest.fixture
def world(tmp_path):
    """One session "fix" (tmux ``mindflock_fix``): pane 100 → zsh launcher →
    claude 101 (holding the pane's terminal) → an MCP server 102 and the
    Bash tool's shell 103 running ``grep -r`` 104. Pane id %5."""
    w = World(tmp_path / "proc")
    w.add(100, "zsh", 50, argv=["zsh", "-c", "claude"], tty=34816, cgroup=SCOPE)
    w.add(101, "claude", 100, argv=["claude"], tty=34816, cgroup=SCOPE + "/agent")
    w.add(
        102,
        "node",
        101,
        argv=["node", "/home/u/mcp-servers/github/index.js"],
        tty=34816,
        cgroup=SCOPE + "/agent",
    )
    w.add(103, "zsh", 101, argv=CLAUDE_GREP.split(" "), cgroup=SCOPE + "/jobs")
    w.add(
        104,
        "grep",
        103,
        argv=["grep", "-rIoh", "foo", "/home/u"],
        cgroup=SCOPE + "/jobs",
    )
    w.add(SERVER, "python3", 50, argv=["python3", "-m", "backend.web.run"])
    return w


#: This server's tmux socket, and ``$TMUX`` as tmux sets it in its panes.
SOCK = "/tmp/tmux-1000/default"
IN_OUR_TMUX = SOCK + ",4242,0"


def sessions():
    return lc.Sessions(
        titles={"mindflock_fix": "fix"},
        panes={"mindflock_fix": [100]},
        pane_ids={"%5": "mindflock_fix"},
        ports={"5470": "fix"},
        socket=SOCK,
    )


def watch(w):
    return lc.Watch(w.root, me=os.getuid(), server_pid=SERVER)


def look(wa, w, burn=(), threshold=300.0, dt=30.0, s=None):
    """Two looks ``dt`` apart; ``burn`` = {pid: CPU seconds in between}."""
    s = s or sessions()
    wa.tick(s, threshold=threshold)
    w.set_uptime(w.up + dt)
    for pid, secs in dict(burn).items():
        w.burn(pid, secs)
    return wa.tick(s, threshold=threshold)


def pids(rows):
    return sorted(r["pid"] for r in rows)


# --------------------------------------------------------------------------- #
# attribution
# --------------------------------------------------------------------------- #
def test_the_bash_tool_command_is_found_with_its_command_unwrapped(world):
    rows = look(watch(world), world, burn={104: 29.0, 101: 20.0, 102: 25.0})
    assert pids(rows) == [103]  # the command's root: the Bash tool's shell
    r = rows[0]
    assert r["title"] == "fix" and r["how"] == "scope"
    assert r["command"] == "grep -rIoh foo /home/u"
    assert r["cpu_pct"] == 97  # 29 s of the 30 s window
    assert r["procs"] == 2


def test_a_reparented_command_is_found_by_its_scope(world):
    """The incident: the shell is gone and ``grep`` now hangs off
    ``systemd --user`` (pid 290), but its cgroup still names the session."""
    world.add(290, "systemd", 1, argv=["/lib/systemd/systemd", "--user"])
    world.add(
        200,
        "grep",
        290,
        argv=["grep", "-rIoh", "foo", "/home/u"],
        cgroup=SCOPE + "/jobs",
    )
    rows = look(watch(world), world, burn={200: 30.0})
    assert [(r["pid"], r["how"], r["title"]) for r in rows] == [(200, "scope", "fix")]


def test_a_reparented_command_without_a_scope_is_found_by_its_environment(world):
    world.add(
        300,
        "find",
        1,
        argv=["find", "/", "-type", "d", "-name", "sitecheck-bot7"],
        env={"TMUX": IN_OUR_TMUX, "TMUX_PANE": "%5", "HOME": "/home/u"},
    )
    world.add(
        301,
        "rg",
        1,
        argv=["rg", "x", "/"],
        env={"MINDFLOCK_PORT_BASE": "5470"},
    )
    rows = look(watch(world), world, burn={300: 10.0, 301: 10.0})
    got = sorted((r["pid"], r["how"], r["title"]) for r in rows)
    assert got == [(300, "env", "fix"), (301, "env", "fix")]


def test_a_busy_process_of_no_session_is_not_ours(world):
    world.add(
        600,
        "cc1plus",
        1,
        argv=["cc1plus", "big.cpp"],
        env={"TMUX": IN_OUR_TMUX, "TMUX_PANE": "%99"},
    )
    assert look(watch(world), world, burn={600: 30.0}) == []


@pytest.mark.parametrize(
    "marker",
    [
        {"TMUX_PANE": "%5"},
        {"TMUX_PANE": "%5", "MINDFLOCK_SESSION_TITLE": "fix"},
        {"TMUX_PANE": "%9", "MINDFLOCK_PORT_BASE": "5470"},
    ],
)
def test_a_process_of_another_tmux_server_is_never_a_sessions(world, marker):
    """Pane ids are per tmux server: ``%5`` of a person's own tmux, or of
    the host when this is a preview sandbox (whose panes start at %0 too),
    is not this server's pane %5. Nor are that server's sessions' title and
    port block ours — and Stop must never reach such a process."""
    other = "/tmp/mfpv-abc/tmux/sock"
    world.add(
        800,
        "bash",
        1,
        argv=["bash", "/home/u/other-project/train.sh"],
        env=dict(marker, TMUX=other + ",77,0"),
    )
    wa = watch(world)
    assert look(wa, world, burn={800: 30.0}) == []
    # Stop re-reads the owner by the same rules: even a row that named it
    # (a look before this fix) reaches no process.
    start = int(OLD * HZ)
    wa.found = [
        {
            "key": lc._key(800, start),
            "pid": 800,
            "start": start,
            "title": "fix",
            "command": "train.sh",
        }
    ]
    got = wa.stop("fix", 800, sessions(), kill=_no_kill, grace_s=0)
    assert got == {"ok": False, "error": "that process is not this session's"}
    # The same process in THIS server's tmux is the session's.
    world.remove(800)
    world.add(
        801,
        "bash",
        1,
        argv=["bash", "/home/u/other-project/train.sh"],
        env=dict(marker, TMUX=IN_OUR_TMUX),
    )
    rows = look(watch(world), world, burn={801: 30.0})
    assert [(r["pid"], r["how"], r["title"]) for r in rows] == [(801, "env", "fix")]


def test_a_pane_id_without_its_tmux_server_is_not_proof(world):
    world.add(802, "make", 1, argv=["make", "-j8"], env={"TMUX_PANE": "%5"})
    assert look(watch(world), world, burn={802: 30.0}) == []


@pytest.mark.parametrize("made_ago, ours", [(60.0, False), (20_000.0, True)])
def test_a_process_older_than_its_session_is_not_its(world, made_ago, ours):
    """A closed session's orphan keeps its port block and title; a session
    made later that reuses them did not start it."""
    world.add(803, "rg", 1, argv=["rg", "x", "/"], env={"MINDFLOCK_PORT_BASE": "5470"})
    import time as _t

    s = sessions()
    s.created["fix"] = _t.time() - made_ago  # the process is ~2.5 h old
    rows = look(watch(world), world, burn={803: 30.0}, s=s)
    assert pids(rows) == ([803] if ours else [])


def test_the_sessions_carry_their_tmux_socket_and_creation(monkeypatch, tmp_path):
    """sessions_from_server: the socket the pane ids belong to (one
    list-panes, any line), and each session's creation time."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from backend.web.core import proc as _proc

    made = datetime(2026, 12, 1, tzinfo=timezone.utc)
    srv = SimpleNamespace(
        ENGINE=SimpleNamespace(
            instances={"fix": SimpleNamespace(Title="fix", CreatedAt=made)}
        )
    )
    out = (
        "someone_else\t%1\t50\t/tmp/tmux-1000/default\n"
        "mindflock_fix\t%5\t100\t/tmp/tmux-1000/default\n"
    ).encode()
    monkeypatch.setattr(
        _proc,
        "run_capped",
        lambda argv, **k: SimpleNamespace(returncode=0, stdout=out),
    )
    monkeypatch.setenv("MINDFLOCK_PORTS_FILE", str(tmp_path / "ports.json"))
    got = lc.sessions_from_server(srv)
    # The path as tmux printed it; every comparison normalises both sides
    # (on a Mac /tmp is /private/tmp, so comparing a raw path to a resolved
    # one failed there and nowhere else).
    assert lc._norm_socket(got.socket) == lc._norm_socket("/tmp/tmux-1000/default")
    assert got.socket.endswith("/tmux-1000/default")
    assert got.pane_ids == {"%5": "mindflock_fix"}
    assert got.panes == {"mindflock_fix": [100]}
    assert got.created == {"fix": made.timestamp()}


def _no_kill(pid, sig):
    raise AssertionError("signalled %d" % pid)


def test_the_person_shell_pane_is_not_an_agent_session(world):
    """What a person runs in the session's ``_sh`` pane is theirs."""
    s = sessions()
    s.pane_ids["%6"] = "mindflock_fix_sh"  # never in titles
    world.add(
        700,
        "make",
        1,
        argv=["make", "-j8"],
        env={"TMUX": IN_OUR_TMUX, "TMUX_PANE": "%6"},
    )
    assert look(watch(world), world, burn={700: 30.0}, s=s) == []


# --------------------------------------------------------------------------- #
# exclusions
# --------------------------------------------------------------------------- #
def test_the_agent_and_its_mcp_server_are_never_long_commands(world):
    rows = look(watch(world), world, burn={101: 30.0, 102: 30.0})
    assert rows == []


def test_an_mcp_server_that_outlived_its_agent_is_not_a_command(world):
    """Reparented out of the pane tree, still in the scope: its command line
    says MCP, so it is machinery, not something the agent ran."""
    world.add(
        120,
        "node",
        1,
        argv=["node", "/home/u/.npm/_npx/x/mcp-server-github/dist/index.js"],
        cgroup=SCOPE + "/agent",
    )
    assert look(watch(world), world, burn={120: 30.0}) == []


def test_a_busy_agent_is_never_its_own_long_command(world):
    """The agent burning CPU for hours is the agent working, not a command."""
    world.remove(104)
    world.remove(103)
    assert look(watch(world), world, burn={101: 30.0}) == []


def test_without_pane_info_a_process_holding_the_terminal_is_machinery(world):
    """tmux could not be read this look: the scope still names the agent,
    but it holds the pane's terminal, so it is never a "command"."""
    s = sessions()
    s.panes = {}
    rows = look(watch(world), world, burn={101: 30.0, 104: 30.0}, s=s)
    assert 101 not in pids(rows) and 100 not in pids(rows)
    assert pids(rows) == [103]


@pytest.mark.parametrize(
    "argv",
    [
        ["node", "/w/node_modules/vite/bin/vite.js"],
        ["node", "/w/node_modules/.bin/next", "dev"],
        ["npm", "run", "dev"],
        ["tsc", "-w"],
        ["pytest", "--watch"],
        ["python3", "-m", "http.server", "8000"],
        ["tail", "-f", "log.txt"],
        ["uvicorn", "app:app", "--reload"],
    ],
)
def test_dev_servers_and_watchers_are_expected_to_run_long(world, argv):
    world.add(
        400, os.path.basename(argv[0])[:15], 101, argv=argv, cgroup=SCOPE + "/jobs"
    )
    assert look(watch(world), world, burn={400: 30.0}) == []


def test_a_process_listening_on_a_port_is_a_server(world):
    world.add(410, "ruby", 101, argv=["ruby", "app.rb"], sockets=[777001], listens=True)
    assert look(watch(world), world, burn={410: 30.0}) == []


def test_is_long_running_reads_the_program_not_the_search_words():
    assert lc.is_long_running(["grep", "-r", "vite", "/home"]) is False
    assert lc.is_long_running(["grep", "-rw", "watch", "."]) is False
    assert lc.is_long_running(["node", "/x/vite.js", "build"], "vite") is False
    assert lc.is_long_running(["node", "/x/vite.js"], "vite") is True
    assert lc.is_long_running(["npm", "test"]) is False


def test_a_command_declared_long_is_left_alone(world):
    world.add(
        500,
        "python3",
        101,
        argv=["python3", "train.py"],
        env={"MINDFLOCK_EXPECT": "6h"},
        cgroup=SCOPE + "/jobs",
    )
    world.add(
        510,
        "zsh",
        101,
        argv=["zsh", "-c", "eval 'MINDFLOCK_EXPECT=2h make all' < /dev/null"],
        cgroup=SCOPE + "/jobs",
    )
    assert look(watch(world), world, burn={500: 30.0, 510: 30.0}) == []


def test_a_background_job_with_an_expectation_on_file_is_left_alone(
    world, monkeypatch, tmp_path
):
    from backend.providers import claude_background as bg

    monkeypatch.setenv("MINDFLOCK_JOB_EXPECTATIONS_FILE", str(tmp_path / "exp.json"))
    bg.set_expectation("bk1", 6 * 3600, "agent", "fix")
    world.add(
        520,
        "zsh",
        101,
        argv=["zsh", "-c", "eval 'python3 crunch.py' < /dev/null"],
        stdout="/tmp/claude-1000/x/tasks/bk1.output",
    )
    assert look(watch(world), world, burn={520: 30.0}) == []


def test_the_servers_own_tree_is_never_counted(world):
    world.add(
        901,
        "node",
        SERVER,
        argv=["node", "build.js"],
        env={"TMUX": IN_OUR_TMUX, "TMUX_PANE": "%5"},
    )
    assert look(watch(world), world, burn={901: 30.0}) == []


def test_a_persistent_shell_is_machinery_and_what_it_runs_is_the_command(world):
    world.add(530, "bash", 101, argv=["bash"], cgroup=SCOPE + "/jobs")
    world.add(531, "cargo", 530, argv=["cargo", "build"], cgroup=SCOPE + "/jobs")
    assert pids(look(watch(world), world, burn={531: 30.0})) == [531]


# --------------------------------------------------------------------------- #
# threshold and "still busy"
# --------------------------------------------------------------------------- #
def test_under_the_threshold_nothing_is_long(world):
    world.add(540, "grep", 101, argv=["grep", "-r", "x", "/"], started=UP - 200)
    assert look(watch(world), world, burn={540: 30.0}, threshold=300) == []
    w2 = watch(world)
    assert pids(look(w2, world, burn={540: 30.0}, threshold=120)) == [540]


def test_a_threshold_of_zero_turns_it_off(world):
    assert look(watch(world), world, burn={104: 30.0}, threshold=0) == []


def test_an_idle_old_command_is_not_long(world):
    """A ``sleep`` loop is the background-job chip's business."""
    assert look(watch(world), world, burn={104: 0.5}) == []  # 1.7% of a core


def test_the_first_look_never_flags(world):
    world.burn(104, 9000)
    assert watch(world).tick(sessions(), threshold=300) == []


def test_heavy_io_counts_as_busy(world):
    """I/O needs a reading to compare with: the second look takes it, the
    third measures (a CPU-light reader is named ~30 s later than a busy one)."""
    wa = watch(world)
    world.set_io(104, 0)
    assert look(wa, world) == []
    world.set_uptime(world.up + 30)
    world.set_io(104, 300 * 1024 * 1024)  # 10 MB/s
    rows = wa.tick(sessions(), threshold=300)
    assert pids(rows) == [103] and rows[0]["io_mb_s"] == 10.5


def test_blocked_on_disk_two_looks_running_counts_as_busy(world):
    """``find`` over a 9p drive: little CPU, always in state D."""
    world.set_state(104, "D")
    wa = watch(world)
    assert look(wa, world) == []  # first sighting of D: not yet
    world.set_uptime(world.up + 30)
    rows = wa.tick(sessions(), threshold=300)
    assert pids(rows) == [103] and rows[0]["blocked"] is True
    assert lc.detail(rows[0]).endswith("at waiting on disk")


# --------------------------------------------------------------------------- #
# announcing, leaving
# --------------------------------------------------------------------------- #
def test_announced_once_per_process_also_across_a_restart(world):
    rows = look(watch(world), world, burn={104: 30.0})
    assert [r["pid"] for r in watch(world).to_announce(rows)] == [103]
    assert watch(world).to_announce(rows) == []  # a new Watch = a restart


def test_leave_silences_one_process(world):
    wa = watch(world)
    rows = look(wa, world, burn={104: 30.0})
    assert wa.leave("fix", 103)["key"] == rows[0]["key"]
    assert wa.visible() == []
    assert wa.to_announce(rows) == []
    assert wa.leave("fix", 104) is None  # not a long command itself


# --------------------------------------------------------------------------- #
# stop safety
# --------------------------------------------------------------------------- #
class Kills:
    def __init__(self, world=None, dies=()):
        self.sent = []
        self.world = world
        self.dies = set(dies)

    def __call__(self, pid, sig):
        self.sent.append((pid, sig))
        if sig == signal.SIGTERM and pid in self.dies:
            self.world.remove(pid)


def test_stop_signals_the_command_and_its_children_only(world):
    wa = watch(world)
    look(wa, world, burn={104: 30.0, 101: 30.0, 102: 30.0})
    k = Kills()
    res = wa.stop("fix", 103, sessions(), kill=k, sleep=lambda s: None, grace_s=0.01)
    assert res["ok"] is True
    assert sorted(p for p, s in k.sent if s == signal.SIGTERM) == [103, 104]
    assert sorted(p for p, s in k.sent if s == signal.SIGKILL) == [103, 104]
    assert not {100, 101, 102, SERVER} & {p for p, _s in k.sent}


def test_stop_kills_nothing_that_left_on_sigterm(world):
    wa = watch(world)
    look(wa, world, burn={104: 30.0})
    k = Kills(world, dies={103, 104})
    res = wa.stop("fix", 103, sessions(), kill=k, sleep=lambda s: None, grace_s=0.5)
    assert res["killed"] == [] and sorted(res["signalled"]) == [103, 104]


def test_stop_refuses_what_is_not_a_long_command_of_that_session(world):
    wa = watch(world)
    look(wa, world, burn={104: 30.0, 101: 30.0})
    k = Kills()
    for title, pid in (
        ("fix", 101),
        ("fix", 102),
        ("fix", 104),
        ("other", 103),
        ("fix", SERVER),
    ):
        assert (
            wa.stop(title, pid, sessions(), kill=k, sleep=lambda s: None)["ok"] is False
        )
    assert k.sent == []


def test_stop_refuses_a_reused_pid(world):
    wa = watch(world)
    look(wa, world, burn={104: 30.0})
    world.remove(104)
    world.remove(103)
    world.add(103, "vim", 1, argv=["vim"], started=UP + 20)  # a new process, same pid
    k = Kills()
    res = wa.stop("fix", 103, sessions(), kill=k, sleep=lambda s: None)
    assert res == {"ok": False, "error": "that command has already ended"}
    assert k.sent == []


def test_stop_never_signals_another_users_process(world, monkeypatch):
    wa = watch(world)
    look(wa, world, burn={104: 30.0})
    real_scan = lc.scan

    def scan_with_other_user(root):
        table = real_scan(root)
        table[104].uid = os.getuid() + 1  # the grep is someone else's
        return table

    monkeypatch.setattr(lc, "scan", scan_with_other_user)
    k = Kills()
    res = wa.stop("fix", 103, sessions(), kill=k, sleep=lambda s: None, grace_s=0.01)
    assert res["ok"] is True
    assert {p for p, _s in k.sent} == {103}

    def root_is_other_users(root):
        table = real_scan(root)
        table[103].uid = os.getuid() + 1
        return table

    monkeypatch.setattr(lc, "scan", real_scan)
    world.set_uptime(world.up + 30)
    world.burn(104, 30.0)
    assert pids(wa.tick(sessions(), threshold=300)) == [103]  # listed again
    monkeypatch.setattr(lc, "scan", root_is_other_users)
    k2 = Kills()
    res = wa.stop("fix", 103, sessions(), kill=k2, sleep=lambda s: None)
    assert res == {"ok": False, "error": "that process belongs to another user"}
    assert k2.sent == []


def test_stop_refuses_a_process_that_is_no_longer_the_sessions(world):
    wa = watch(world)
    world.add(
        300, "find", 1, argv=["find", "/"], env={"TMUX": IN_OUR_TMUX, "TMUX_PANE": "%5"}
    )
    look(wa, world, burn={300: 30.0})
    s = sessions()
    s.pane_ids = {}  # the session is gone: nothing ties pid 300 to it now
    s.ports = {}
    wa._env_owner.clear()
    k = Kills()
    res = wa.stop("fix", 300, s, kill=k, sleep=lambda s_: None)
    assert res["ok"] is False and k.sent == []


# --------------------------------------------------------------------------- #
# the routes
# --------------------------------------------------------------------------- #
def test_the_routes_refuse_unknown_sessions_and_non_long_commands(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.server import app

    c = TestClient(app)
    assert (
        c.post("/api/instances/no-such-session-xyz/long-commands/1/stop").status_code
        == 404
    )
    assert (
        c.post("/api/instances/no-such-session-xyz/long-commands/1/leave").status_code
        == 404
    )
    body = c.get("/api/long-commands").json()
    assert body["threshold_s"] == 600.0 and isinstance(body["commands"], list)

    title = "lc-route-test"
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (object(), None))
    monkeypatch.setattr(lc, "sessions_from_server", lambda srv: lc.Sessions())
    r = c.post("/api/instances/%s/long-commands/4242/stop" % title)
    assert r.status_code == 409
    assert (
        c.post("/api/instances/%s/long-commands/4242/leave" % title).status_code == 409
    )


def test_the_stop_route_tells_the_agent(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.core import mailbox
    from backend.web.server import app

    row = {"pid": 4242, "command": "grep -r x ~", "elapsed_s": 1260, "cpu_pct": 98}
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (object(), None))
    monkeypatch.setattr(lc, "sessions_from_server", lambda srv: lc.Sessions())
    monkeypatch.setattr(
        lc,
        "stop",
        lambda t, p, s: {"ok": True, "row": row, "signalled": [4242], "killed": []},
    )
    posted = []
    monkeypatch.setattr(
        mailbox, "post", lambda to, text, **kw: posted.append((to, text, kw)) or {}
    )
    body = TestClient(app).post("/api/instances/fix/long-commands/4242/stop").json()
    assert body == {
        "title": "fix",
        "pid": 4242,
        "stopped": True,
        "signalled": [4242],
        "killed": [],
        "told": True,
    }
    assert posted[0][0] == "fix" and "grep -r x ~" in posted[0][1]
    assert posted[0][2]["kind"] == mailbox.NOTE_KIND


def test_the_watcher_loads_where_os_has_no_getuid(monkeypatch):
    # Native Windows: server.py builds the watcher at import, and os has no
    # getuid there (the Windows CI job failed at import, 2026-12-14).
    monkeypatch.delattr(lc.os, "getuid", raising=False)
    w = lc.Watch()
    assert w.me == -1


def test_announcing_waits_for_a_strained_machine(monkeypatch):
    # A long command on a calm machine is just work: no card, toast or bell
    # (owner, 2026-12-14: "popping up too much"); its row keeps the chip.
    from backend import cpu_pressure

    for level, want in (
        ("ok", False),
        ("unknown", False),
        ("busy", True),
        ("overloaded", True),
    ):
        monkeypatch.setattr(cpu_pressure, "level", lambda fresh=False, _l=level: _l)
        assert lc.machine_strained() is want


def test_the_default_threshold_is_ten_minutes():
    assert lc.DEFAULT_MINUTES == 10


# ---- a card only for a command that is itself heavy and not already slowed


@pytest.mark.parametrize(
    "cpu_pct,slowed,want",
    [
        (12, False, False),  # the owner's case minus the slowing: a find at 12%
        (12, True, False),  # the owner's case: 12% and already slowed
        (99, False, False),  # just under a whole core
        (100, False, True),  # a whole core, nothing done about it yet
        (231, False, True),
        (231, True, False),  # heavy, but fair share already made room
    ],
)
def test_a_card_only_for_a_heavy_command_not_already_slowed(
    monkeypatch, cpu_pct, slowed, want
):
    from backend.web.core import fair_share

    monkeypatch.setattr(fair_share, "for_session", lambda title: {"slowed": slowed})
    assert lc.worth_a_card({"title": "s", "cpu_pct": cpu_pct}) is want


def test_a_card_is_judged_by_cpu_alone_when_fair_share_cannot_say(monkeypatch):
    from backend.web.core import fair_share

    def boom(title):
        raise RuntimeError("no cgroups here")

    monkeypatch.setattr(fair_share, "for_session", boom)
    assert lc.worth_a_card({"title": "s", "cpu_pct": 150}) is True
    monkeypatch.setattr(fair_share, "for_session", lambda title: None)
    assert lc.worth_a_card({"title": "s", "cpu_pct": 150}) is True
    assert lc.worth_a_card({"title": "s", "cpu_pct": 20}) is False


def test_a_light_command_is_not_marked_announced_so_it_can_card_later(monkeypatch):
    """The loop filters BEFORE to_announce: a command passed over while light
    must still be announced once it turns heavy."""
    import asyncio

    from backend.web.core import fair_share

    monkeypatch.setattr(fair_share, "for_session", lambda title: None)
    monkeypatch.setattr(lc, "machine_strained", lambda: True)
    monkeypatch.setattr(lc, "sessions_from_server", lambda srv: [])
    monkeypatch.setattr(lc, "TICK_SECONDS", 0)
    rows = [{"key": "7:1", "pid": 7, "title": "s", "cpu_pct": 12}]
    asked = []

    class W:
        def tick(self, sessions):
            return rows

        def to_announce(self, found, worth=None):
            fresh = [r for r in found if worth is None or worth(r)]
            asked.append([r["key"] for r in fresh])
            return fresh

    monkeypatch.setattr(lc, "WATCH", W())
    sent = []

    async def run(n):
        task = asyncio.ensure_future(lc.run_loop(None, sent.append, lambda: False))
        for _ in range(n):
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(run(3))
    assert sent == [] and all(a == [] for a in asked)  # light: never announced
    rows[0]["cpu_pct"] = 180
    asyncio.run(run(3))
    assert sent and sent[0]["key"] == "7:1"


def test_a_command_announced_once_is_not_announced_again_after_a_dip(
    world, monkeypatch
):
    """Pruning goes by what is LIVE, not by what is worth a card now: a
    command that dips under a core and comes back must not card twice."""
    wa = watch(world)
    row = {"key": "9:1", "pid": 9, "title": "s", "cpu_pct": 180}
    heavy = lambda r: r["cpu_pct"] >= 100  # noqa: E731
    assert [r["key"] for r in wa.to_announce([row], heavy)] == ["9:1"]
    row["cpu_pct"] = 20
    assert wa.to_announce([row], heavy) == []
    row["cpu_pct"] = 190
    assert wa.to_announce([row], heavy) == []
