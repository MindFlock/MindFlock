"""Sessions in herdr (backend.session.herdr), end to end: the real session
host against a herdr server in a scratch folder.

By default that herdr is ``fake_herdr.py``, so the suite needs nothing
installed. ``MINDFLOCK_TEST_HERDR=/path/to/herdr`` runs the same tests on a
real one (0.9.5 or newer), in its own config folder.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from tests import short_tmp

pytest.importorskip("pyte")
if os.name == "nt":  # pragma: no cover
    pytest.skip("herdr runs on Linux and macOS", allow_module_level=True)

from backend import muxchoice, osflags  # noqa: E402
from backend.session import mux  # noqa: E402
from backend.session.herdr import api, host  # noqa: E402
from backend.session.winmux import client, proto  # noqa: E402

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_herdr.py")


def tmux(*args, **kw):
    kw.setdefault("timeout", 20)
    return mux.run(["tmux", *args], capture_output=True, text=True, **kw)


def fmt(name, f):
    return tmux("display-message", "-p", "-t", "=%s:" % name, f).stdout.rstrip("\n")


def screen(name, *flags):
    return tmux("capture-pane", "-p", *flags, "-t", "=%s:" % name).stdout


def until(fn, timeout=8.0):
    end = time.monotonic() + timeout
    while True:
        got = fn()
        if got or time.monotonic() > end:
            assert got
            return got
        time.sleep(0.05)


def info():
    with open(os.path.join(proto.run_dir(), "winmux.json")) as f:
        return json.load(f)


def info_saved():
    path = os.path.join(os.environ["MINDFLOCK_HOME"], "run", "herdr.json")
    with open(path) as f:
        doc = json.load(f)
    doc["sessions"].sort(key=lambda d: d.get("close_wanted") is None)
    return doc


def end_host():
    """Kill the host as a crash or a reboot would, sessions left in herdr."""
    pid = info()["pid"]
    os.kill(pid, signal.SIGKILL)
    until(lambda: not client._pid_alive(pid))


@pytest.fixture
def herdr(monkeypatch):
    """A herdr of our own (short paths: a Unix socket's is limited)."""
    root = short_tmp.mkdtemp("mfh")
    bin_dir = os.path.join(root, "bin")
    os.makedirs(bin_dir)
    os.makedirs(os.path.join(root, "work"))
    real = os.environ.get("MINDFLOCK_TEST_HERDR")
    if real:
        os.symlink(real, os.path.join(bin_dir, "herdr"))
    else:
        import sys

        with open(os.path.join(bin_dir, "herdr"), "w") as f:
            f.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, FAKE))
        os.chmod(os.path.join(bin_dir, "herdr"), 0o755)
    for k in list(os.environ):
        if k.startswith(("HERDR_", "TMUX")):
            monkeypatch.delenv(k)
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "herdr")
    monkeypatch.setenv("MINDFLOCK_HOME", os.path.join(root, "mf"))
    monkeypatch.setenv("XDG_CONFIG_HOME", os.path.join(root, "cfg"))
    sock = os.path.join(root, "cfg", "herdr", "herdr.sock")
    monkeypatch.setenv("HERDR_SOCKET_PATH", sock)
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("PATH", bin_dir + os.pathsep + os.environ["PATH"])
    server = subprocess.Popen([os.path.join(bin_dir, "herdr"), "server"])
    until(lambda: os.path.exists(sock))
    until(lambda: _pings())
    yield root
    client.stop_host()
    server.terminate()
    try:
        server.wait(5)
    except subprocess.TimeoutExpired:
        server.kill()
    shutil.rmtree(root, ignore_errors=True)


def _pings():
    try:
        return api.call("ping")
    except api.HerdrError:
        return None


@pytest.fixture
def new(herdr):
    def start(command="exec sh", name=None, **env):
        name = name or "mindflock_t" + uuid.uuid4().hex[:6]
        extra = [x for k, v in env.items() for x in ("-e", "%s=%s" % (k, v))]
        r = tmux(
            "new-session", "-d", "-s", name, "-c", herdr + "/work", *extra, command
        )
        assert r.returncode == 0, r.stderr
        return name

    return start


class Viewer:
    def __init__(self, name, rows, cols, **kw):
        self.t = mux.attach(name, dimensions=(rows, cols), **kw)
        self.out = b""
        self.ended = False
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                self.out += self.t.read(65536)
        except EOFError:
            self.ended = True


# -- what a session is in herdr


def test_a_session_is_a_space_in_its_folder_with_the_shell_as_second_tab(new, herdr):
    a = new()
    new(name=a + "_sh")
    spaces = [
        w
        for w in api.call("workspace.list")["workspaces"]
        if w["label"] == a[len("mindflock_") :]
    ]
    assert len(spaces) == 1
    wid = spaces[0]["workspace_id"]
    tabs = [t for t in api.call("tab.list")["tabs"] if t["workspace_id"] == wid]
    assert [t["label"] for t in tabs] == ["agent", "shell"]
    assert os.path.realpath(fmt(a, "#{pane_current_path}")) == os.path.realpath(
        herdr + "/work"
    )


def test_an_agent_relaunched_beside_its_shell_keeps_the_first_tab(new):
    a = new()
    new(name=a + "_sh")
    tmux("kill-session", "-t=" + a)
    new(name=a)
    tabs = api.call("tab.list")["tabs"]
    assert [t["label"] for t in tabs] == ["agent", "shell"]
    assert len({t["workspace_id"] for t in tabs}) == 1


def test_a_rename_renames_the_space(new):
    a = new()
    assert tmux("rename-session", "-t=" + a, "mindflock_other").returncode == 0
    labels = [w["label"] for w in api.call("workspace.list")["workspaces"]]
    assert "other" in labels


def test_the_environment_and_the_tmux_shim_reach_the_program(new):
    a = new(
        "echo v=$FOO; tmux display-message -p -t $TMUX_PANE 'in #S'; exec sh",
        FOO="b r",
    )
    until(lambda: "in " + a in screen(a))
    assert "v=b r" in screen(a)


def test_select_window_focuses_the_pane(new):
    a, b = new(), new()
    assert tmux("select-window", "-t", "=%s:" % a).returncode == 0
    assert tmux("select-window", "-t", "=%s:" % b).returncode == 0
    if not os.environ.get("MINDFLOCK_TEST_HERDR"):
        ids = {p["pane_id"] for p in api.call("pane.list")["panes"]}
        assert api.call("fake.focused")["pane_id"] in ids


# -- reading and typing


def test_capture_history_and_screen_line_up(new):
    a = new("seq 1 100; exec sh")
    until(lambda: "100" in screen(a))
    rows = int(fmt(a, "#{pane_height}"))
    assert screen(a).count("\n") == rows
    whole = screen(a, "-S", "-").split("\n")
    assert whole[:3] == ["1", "2", "3"]
    assert len(whole) == int(fmt(a, "#{history_size}")) + rows + 1
    some = screen(a, "-S", "-5").split("\n")
    assert some == whole[-len(some) :] and len(some) == rows + 6


def test_send_keys_and_a_paste_arrive_in_order(new):
    a = new("exec cat")
    tmux("send-keys", "-t", "=%s:" % a, "-l", "--", "first ;x")
    tmux("send-keys", "-t", "=%s:" % a, "Enter")
    tmux("load-buffer", "-b", "b", "-", input="pasted text")
    tmux("paste-buffer", "-p", "-d", "-b", "b", "-t", "=%s:" % a)
    tmux("send-keys", "-t", "=%s:" % a, "Enter")
    text = until(lambda: screen(a).count("pasted text") == 2 and screen(a))
    # cat did not ask for marked pastes, so it must not see the marks
    assert "200~" not in text
    assert text.split("\n")[:4] == [
        "first ;x",
        "first ;x",
        "pasted text",
        "pasted text",
    ]


def test_copy_mode_scrolls_the_pane_and_typing_leaves_it(new):
    a = new("seq 1 200; exec sh")
    until(lambda: "200" in screen(a))
    tmux("copy-mode", "-e", "-t", "=%s:" % a)
    tmux("send-keys", "-X", "-N", "7", "-t", "=%s:" % a, "scroll-up")
    assert fmt(a, "#{pane_in_mode} #{scroll_position}") == "1 7"
    assert "200" in screen(a), "capture-pane reads the live screen"
    tmux("send-keys", "-X", "-t", "=%s:" % a, "cancel")
    assert fmt(a, "#{pane_in_mode}") == "0"


def test_a_guarded_session_leaves_copy_mode_before_it_is_typed_into(new):
    """A voice "scroll up" (mux.guard_typing), then a dictated prompt: tmux's
    if-shell guard in the same command leaves herdr's scrolled view first."""
    a = new("seq 1 200; exec sh")
    until(lambda: "200" in screen(a))
    mux.guard_typing(a)
    tmux("copy-mode", "-e", "-t", "=%s:" % a)
    tmux("send-keys", "-X", "-N", "7", "-t", "=%s:" % a, "scroll-up")
    assert fmt(a, "#{pane_in_mode}") == "1"
    argv = ["send-keys", "-t", "=%s:" % a, "-l", "echo $((6*7))xg"]
    assert "if-shell" in mux.leave_copy_mode(["tmux", *argv])
    assert tmux(*argv).returncode == 0
    tmux("send-keys", "-t", "=%s:" % a, "Enter")
    until(lambda: "42xg" in screen(a))
    assert fmt(a, "#{pane_in_mode}") == "0"


# -- clients


def test_the_client_that_types_sets_the_size(new):
    a = new()
    one = Viewer(a, 20, 90)
    until(lambda: fmt(a, "#{pane_width}x#{pane_height}") == "90x20")
    two = Viewer(a, 15, 70)
    until(lambda: fmt(a, "#{pane_width}x#{pane_height}") == "70x15")
    one.t.write(b"echo typed\r")
    until(lambda: fmt(a, "#{pane_width}x#{pane_height}") == "90x20")
    until(lambda: b"typed" in one.out and b"typed" in two.out)
    assert one.out.startswith(b"\x1b[?1049h")


def test_a_watcher_never_sizes_or_takes_control(new):
    a = new()
    before = fmt(a, "#{pane_width}x#{pane_height}")
    w = Viewer(a, 11, 33, ignore_size=True)
    time.sleep(0.5)
    assert fmt(a, "#{pane_width}x#{pane_height}") == before
    assert not w.ended


def test_the_wheel_scrolls(new):
    a = new("seq 1 200; exec sh")
    v = Viewer(a, 20, 80)
    until(lambda: b"200" in v.out)
    v.t.write(b"\x1b[<64;5;5M" * 3)
    until(lambda: fmt(a, "#{scroll_position}") == "3")
    v.t.write(b"x")
    until(lambda: fmt(a, "#{pane_in_mode}") == "0")


def test_another_controller_leaves_us_watching_until_somebody_types(new):
    a = new()
    v = Viewer(a, 20, 90)
    until(lambda: fmt(a, "#{pane_width}") == "90")
    tid = next(p["terminal_id"] for p in api.call("pane.list")["panes"])
    argv = ["herdr", "terminal", "session", "control", tid, "--takeover"]
    other = subprocess.Popen(
        argv + ["--rows", "10", "--cols", "40"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
    )
    try:
        until(lambda: fmt(a, "#{pane_width}") == "40")
        time.sleep(1.0)
        assert fmt(a, "#{pane_width}") == "40", "not fought over"
        assert not v.ended
        v.t.write(b"x")
        until(lambda: fmt(a, "#{pane_width}") == "90")
    finally:
        other.kill()
        other.wait()


# -- lifecycle


def test_a_session_ends_with_its_program(new):
    a = new("read x; exit 3")
    v = Viewer(a, 20, 80)
    tmux("set-option", "-t", "=%s:" % a, "remain-on-exit", "on")
    tmux("send-keys", "-t", "=%s:" % a, "Enter")
    until(lambda: tmux("has-session", "-t=" + a).returncode == 1)
    until(lambda: v.ended)


def test_kill_session_closes_the_pane_and_the_space(new):
    a = new()
    assert tmux("kill-session", "-t=" + a).returncode == 0
    assert api.call("pane.list")["panes"] == []


def test_a_pane_hook_runs_when_the_program_exits(new):
    a, b = new("read x"), new()
    tmux("set-hook", "-t", "=%s:" % a, "pane-exited", "kill-session -t %s" % b)
    tmux("send-keys", "-t", "=%s:" % a, "Enter")
    until(lambda: tmux("has-session", "-t=" + b).returncode == 1)


def test_sessions_outlive_the_host(new):
    a = new("echo here; exec sh", SECRET_TOKEN="do-not-write")
    pane = fmt(a, "#{pane_id} #{pane_pid}")
    end_host()
    assert tmux("has-session", "-t=" + a).returncode == 0
    assert fmt(a, "#{pane_id} #{pane_pid}") == pane
    assert "here" in screen(a)
    state = os.path.join(proto.run_dir(), "herdr.json")
    with open(state) as f:
        assert "do-not-write" not in f.read()
    assert os.stat(state).st_mode & 0o077 == 0


def test_a_new_mindflock_replaces_an_older_host(new, monkeypatch):
    a = new()
    first = info()["pid"]
    client.refresh_host()
    assert info()["pid"] == first, "same code: left alone"
    monkeypatch.setattr(host, "build_id", lambda: "newer")
    client.refresh_host()
    assert not client._pid_alive(first)
    assert tmux("has-session", "-t=" + a).returncode == 0
    assert info()["pid"] != first


def test_uninstall_ends_the_host_and_leaves_the_sessions(new):
    from backend import uninstall

    new()
    assert uninstall._session_host_running() and uninstall._stop_session_host()
    assert not client.host_running()
    assert len(api.call("pane.list")["panes"]) == 1


# -- the choice


def test_the_choice(monkeypatch):
    have = {"tmux"}
    monkeypatch.setattr(
        muxchoice.shutil, "which", lambda n: "/x/" + n if n in have else None
    )
    monkeypatch.setattr(muxchoice, "configured", lambda: "auto")
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    assert muxchoice.active() == "tmux"
    have.add("herdr")
    assert muxchoice.chosen() == "tmux", "tmux stays the default"
    have.remove("tmux")
    assert muxchoice.chosen() == "herdr"
    assert muxchoice.active() == "tmux", "fixed while this process runs"
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "herdr")
    assert muxchoice.active() == "tmux", "the environment too: one answer"
    muxchoice.reset()
    assert muxchoice.active() == "herdr" and mux.uses_host()


def test_neither_installed_is_asked_again(monkeypatch):
    have = set()
    monkeypatch.setattr(
        muxchoice.shutil, "which", lambda n: "/x/" + n if n in have else None
    )
    monkeypatch.setattr(muxchoice, "configured", lambda: "auto")
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    assert muxchoice.active() == "tmux" and not muxchoice.herdr()
    have.add("herdr")  # `brew install herdr` while MindFlock runs
    assert muxchoice.herdr() and muxchoice.active() == "herdr"
    have.add("tmux")
    assert muxchoice.active() == "herdr", "fixed once there is one"


def _write_settings(home, general):
    os.makedirs(home, exist_ok=True)
    with open(os.path.join(home, "settings.json"), "w") as f:
        json.dump({"schema_version": 1, "general": general}, f)


def test_the_setting_and_the_environment(monkeypatch, tmp_path):
    from backend.config import settings

    s = settings.GeneralSettings.from_dict({"multiplexer": "HERDR"})
    assert s.multiplexer == "herdr" and s.to_dict()["multiplexer"] == "herdr"
    assert (
        settings.GeneralSettings.from_dict({"multiplexer": "screen"}).multiplexer == ""
    )
    assert "multiplexer" not in settings.GeneralSettings().to_dict()

    home = str(tmp_path / "mf")
    _write_settings(home, s.to_dict())
    monkeypatch.setenv("MINDFLOCK_HOME", home)
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "tmux")
    assert muxchoice.configured() == "tmux", "the environment wins"
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    assert muxchoice.configured() == "herdr"
    _write_settings(home, {"multiplexer": "screen"})
    assert muxchoice.configured() == "auto"
    with open(os.path.join(home, "settings.json"), "w") as f:
        f.write("{not json")
    assert muxchoice.configured() == "auto", "a broken file is the default"
    os.remove(os.path.join(home, "settings.json"))
    assert muxchoice.configured() == "auto"
    monkeypatch.setenv("TMUX", "/run/mf/run/winmux,123,0")
    assert muxchoice.configured() == "herdr", "inside a herdr session"


def test_tmux_users_never_reach_the_host(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: seen.append(argv))
    monkeypatch.setattr(client, "run", lambda *a, **k: pytest.fail("host used"))
    mux.run(["tmux", "has-session"])
    osflags.tmux_run(["tmux", "ls"])
    assert seen == [["tmux", "has-session"], ["tmux", "ls"]]


# -- what 1.0 asks of a session (sleep, moves, auto-close)

FAKE_ONLY = pytest.mark.skipif(
    bool(os.environ.get("MINDFLOCK_TEST_HERDR")), reason="the stand-in's switch"
)


@FAKE_ONLY
def test_a_close_herdr_did_not_confirm_keeps_the_session(new):
    """Sleep and a move to another computer stop the agent, then read
    "gone" from has-session: a pane herdr did not close must still read
    alive, or the copy starts there while this agent runs on."""
    from backend.web.core import agent_sessions

    a = new()
    api.call("fake.refuse", methods={"pane.close": "busy"})
    r = tmux("kill-session", "-t=" + a)
    assert r.returncode != 0 and "herdr did not close" in r.stderr
    agent_sessions._kill_named_session(a)  # sleep's and the move's kill
    assert agent_sessions._live_session_name(a) == a
    assert len(api.call("pane.list")["panes"]) == 1
    # herdr answers again: the host closes it by itself, nobody asking.
    api.call("fake.refuse", methods={})
    until(lambda: agent_sessions._live_session_name(a) is None)
    assert api.call("pane.list")["panes"] == []


@FAKE_ONLY
def test_a_wanted_close_survives_the_host(new):
    a, b = new(), new()
    api.call("fake.refuse", methods={"pane.close": "busy"})
    assert tmux("kill-session", "-t=" + a).returncode != 0
    end_host()
    assert info_saved()["sessions"][0]["close_wanted"] is not None
    api.call("fake.refuse", methods={})
    assert tmux("has-session", "-t=" + b).returncode == 0  # a new host
    until(lambda: tmux("has-session", "-t=" + a).returncode != 0)
    assert len(api.call("pane.list")["panes"]) == 1


def test_a_pane_already_gone_in_herdr_closes_cleanly(new):
    a = new()
    api.call("pane.close", pane_id=api.call("pane.list")["panes"][0]["pane_id"])
    r = tmux("kill-session", "-t=" + a)
    until(lambda: tmux("has-session", "-t=" + a).returncode != 0)
    assert "herdr did not close" not in r.stderr, "pane_not_found is a close"


def test_an_agent_gets_no_herdr_pane_identity_its_shell_does(new):
    """Without HERDR_PANE_ID & co. herdr's agent integrations cannot report
    the conversation, so herdr never resumes a MindFlock agent by itself."""
    a = new("echo pane=[$HERDR_PANE_ID] foo=$FOO; exec sh", FOO="kept")
    sh = new("echo pane=[$HERDR_PANE_ID]; exec sh", name=a + "_sh")
    until(lambda: "foo=kept" in screen(a))
    assert "pane=[]" in screen(a)
    if not os.environ.get("MINDFLOCK_TEST_HERDR"):
        until(lambda: "pane=[w" in screen(sh))


@FAKE_ONLY
def test_after_a_herdr_restart_the_agent_comes_back_in_its_place(new):
    a = new()
    space = api.call("pane.list")["panes"][0]["workspace_id"]
    api.call("fake.restart")
    until(lambda: tmux("has-session", "-t=" + a).returncode != 0)
    new(name=a)
    panes = api.call("pane.list")["panes"]
    assert [p["workspace_id"] for p in panes] == [space]


@FAKE_ONLY
def test_a_program_herdr_resumed_by_itself_is_never_doubled(new):
    """herdr's resume_agents_on_restore brought something back in the
    agent's place: a second agent on the same conversation must not start."""
    a = new()
    api.call("fake.restart", resume=["sh", "-c", "set -m; sleep 300; true"])
    until(lambda: tmux("has-session", "-t=" + a).returncode != 0)

    def running():
        pane = api.call("pane.list")["panes"][0]["pane_id"]
        info = api.call("pane.process_info", pane_id=pane)["process_info"]
        return info["foreground_process_group_id"] != info["shell_pid"]

    until(running)
    r = tmux("new-session", "-d", "-s", a, "exec sh")
    assert r.returncode != 0
    assert "resume_agents_on_restore" in r.stderr
    assert len(api.call("pane.list")["panes"]) == 1
    # The person closes that pane in herdr: the session starts again.
    api.call("pane.close", pane_id=api.call("pane.list")["panes"][0]["pane_id"])
    new(name=a)
    assert tmux("has-session", "-t=" + a).returncode == 0


@pytest.fixture
def herdr_window():
    """A process that reads as a person's herdr window: ``herdr``, no
    ``server`` and no pane stream."""
    procs = []

    def open_():
        procs.append(subprocess.Popen(["herdr", "600"], executable="/bin/sleep"))
        time.sleep(3.2)  # past the reading kept from before (WINDOW_TTL_S)

    def close():
        for p in procs:
            p.kill()
            p.wait()
        procs.clear()

    yield SimpleNamespace(open=open_, close=close)
    close()


def test_a_focused_pane_with_no_herdr_window_open_is_not_watched(new, herdr_window):
    """herdr keeps a pane focused with nobody there: that session must still
    go to sleep and move by itself."""
    from backend.session.herdr import host
    from backend.web.core import sleep

    if host.window_open():
        pytest.skip("a herdr window is open on this computer")
    a = new()
    assert tmux("select-window", "-t", "=%s:" % a).returncode == 0
    time.sleep(3.2)
    assert fmt(a, "#{session_attached}") == "0"
    assert sleep._outside_clients(a) == 0
    herdr_window.open()
    assert host.window_open()
    assert sleep._outside_clients(a) == 1
    herdr_window.close()
    time.sleep(3.2)
    assert sleep._outside_clients(a) == 0


def test_processes_that_cannot_be_read_mean_a_window_may_be_open(monkeypatch):
    from backend.session.herdr import host

    def broken(*_a, **_k):
        raise OSError("no ps")

    monkeypatch.setattr(host.subprocess, "run", broken)
    assert host.window_open()


@pytest.mark.parametrize(
    "line, is_open",
    [
        ("herdr", True),
        ("/opt/homebrew/bin/herdr --session work", True),
        ("herdr server", False),
        ("herdr --session work server", False),
        ("/usr/bin/herdr terminal session control t1 --rows 40", False),
        ("vim herdr.md", False),
    ],
)
def test_what_reads_as_a_herdr_window(monkeypatch, line, is_open):
    from backend.session.herdr import host

    out = SimpleNamespace(returncode=0, stdout=("zsh\n%s\n" % line).encode())
    monkeypatch.setattr(host.subprocess, "run", lambda *_a, **_k: out)
    assert host.window_open() is is_open


def test_the_pane_focused_in_herdr_counts_as_watched(new, herdr_window):
    """Somebody looking at a pane in their own herdr window is no client of
    ours: sleep, auto-close and an automatic move must still see them."""
    from backend.web.core import placement_handoff, sleep

    a, b = new(), new()
    herdr_window.open()
    assert tmux("select-window", "-t", "=%s:" % a).returncode == 0
    assert fmt(a, "#{session_attached}") == "1"
    assert fmt(b, "#{session_attached}") == "0"
    assert tmux("list-clients", "-t=" + a, "-F", "#{client_pid}").stdout == "0\n"
    assert tmux("list-clients", "-t=" + b, "-F", "#{client_pid}").stdout == ""
    assert sleep._outside_clients(a) == 1 and sleep._outside_clients(b) == 0
    assert placement_handoff._tmux_activity(a) >= time.time() - 5
    created = float(fmt(b, "#{session_created}"))
    assert placement_handoff._tmux_activity(b) < created + 5
    # The person looks elsewhere.
    assert tmux("select-window", "-t", "=%s:" % b).returncode == 0
    assert sleep._outside_clients(a) == 0 and sleep._outside_clients(b) == 1


@FAKE_ONLY
def test_herdr_not_answering_reads_as_watched_and_is_asked_once(new, monkeypatch):
    from backend.web.core import sleep

    a, b = new(), new()
    api.call("fake.refuse", methods={"pane.list": "busy"})
    time.sleep(1.1)  # past the reading kept from before
    out = tmux("list-sessions", "-F", "#{session_name} #{session_attached}")
    assert sorted(out.stdout.split("\n")[:-1]) == sorted([a + " 1", b + " 1"])
    assert sleep._outside_clients(a) == 1, "when in doubt, someone is"
    api.call("fake.refuse", methods={})


def test_mindflocks_own_viewer_is_not_an_outside_client(new):
    from backend.web.core import sleep

    a = new()
    v = Viewer(a, 24, 80)
    until(lambda: fmt(a, "#{session_attached}") == "1")
    assert sleep._outside_clients(a) == 0, "a browser of this server is counted apart"
    v.t.close()


# -- doctor


@pytest.mark.parametrize(
    "version,status",
    [("0.9.5", "ok"), ("0.10.0", "ok"), ("0.9.4", "fail"), ("", "fail")],
)
def test_doctor_checks_herdr_instead_of_tmux(monkeypatch, tmp_path, version, status):
    from backend import doctor

    _herdr_config(
        monkeypatch, tmp_path, "[session]\nresume_agents_on_restore = false\n"
    )
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "herdr")
    monkeypatch.setenv("HERDR_SOCKET_PATH", "/nonexistent/herdr.sock")
    monkeypatch.setattr(doctor.osenv, "os_kind", lambda: "linux")
    monkeypatch.setattr(
        doctor.shutil, "which", lambda n: "/x/" + n if version else None
    )
    monkeypatch.setattr(doctor, "_run", lambda argv: (0, "herdr " + version))
    assert doctor.check_tmux() is None
    c = doctor.check_herdr()
    assert (c.id, c.status, c.group) == ("herdr", status, "run")
    assert c.install == (status == "fail")
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "tmux")
    assert doctor.check_herdr() is None


def _herdr_config(monkeypatch, tmp_path, text):
    cfg = tmp_path / "cfg"
    (cfg / "herdr").mkdir(parents=True, exist_ok=True)
    if text is not None:
        (cfg / "herdr" / "config.toml").write_text(text)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))


@pytest.mark.parametrize(
    "text,warns",
    [
        (None, True),  # no config: herdr's default resumes agents
        ("[session]\n", True),
        ("[session]\nresume_agents_on_restore = true\n", True),
        ("not toml [", True),
        ("[session]\nresume_agents_on_restore = false\n", False),
    ],
)
def test_doctor_warns_while_herdr_resumes_agents_itself(
    monkeypatch, tmp_path, text, warns
):
    from backend import doctor

    _herdr_config(monkeypatch, tmp_path, text)
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "herdr")
    monkeypatch.setenv("HERDR_SOCKET_PATH", "/nonexistent/herdr.sock")
    monkeypatch.setattr(doctor.osenv, "os_kind", lambda: "macos")
    monkeypatch.setattr(doctor.shutil, "which", lambda n: "/x/" + n)
    monkeypatch.setattr(doctor, "_run", lambda argv: (0, "herdr 0.9.5"))
    c = doctor.check_herdr()
    assert c.status == ("warn" if warns else "ok")
    if warns:
        assert "resume_agents_on_restore = false" in c.fix
        assert str(tmp_path / "cfg" / "herdr" / "config.toml") in c.fix


def test_an_old_herdr_server_is_refused(monkeypatch):
    monkeypatch.setattr(api, "call", lambda m, **p: {"version": "0.9.4"})
    with pytest.raises(api.HerdrError, match="0.9.5 or newer"):
        api.ensure_server()
