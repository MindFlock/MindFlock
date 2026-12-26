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

import pytest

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


def end_host():
    """Kill the host as a crash or a reboot would, sessions left in herdr."""
    pid = info()["pid"]
    os.kill(pid, signal.SIGKILL)
    until(lambda: not client._pid_alive(pid))


@pytest.fixture
def herdr(monkeypatch):
    """A herdr of our own (short paths: a Unix socket's is limited)."""
    root = tempfile.mkdtemp(prefix="mfh", dir="/tmp")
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
    monkeypatch.setattr(muxchoice, "_active", None)
    monkeypatch.setattr(muxchoice, "configured", lambda: "auto")
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    assert muxchoice.active() == "tmux"
    have.add("herdr")
    assert muxchoice.chosen() == "tmux", "tmux stays the default"
    have.remove("tmux")
    assert muxchoice.chosen() == "herdr"
    assert muxchoice.active() == "tmux", "fixed while this process runs"
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "herdr")
    assert muxchoice.active() == "herdr" and mux.uses_host()


def test_the_setting_and_the_environment(monkeypatch):
    from backend.config import settings

    s = settings.GeneralSettings.from_dict({"multiplexer": "HERDR"})
    assert s.multiplexer == "herdr" and s.to_dict()["multiplexer"] == "herdr"
    assert (
        settings.GeneralSettings.from_dict({"multiplexer": "screen"}).multiplexer == ""
    )
    assert "multiplexer" not in settings.GeneralSettings().to_dict()

    class Stored:
        general = s

    monkeypatch.setattr(settings, "load_settings", lambda: Stored)
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setenv("MINDFLOCK_MULTIPLEXER", "tmux")
    assert muxchoice.configured() == "tmux", "the environment wins"
    monkeypatch.delenv("MINDFLOCK_MULTIPLEXER")
    assert muxchoice.configured() == "herdr"


def test_tmux_users_never_reach_the_host(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: seen.append(argv))
    monkeypatch.setattr(client, "run", lambda *a, **k: pytest.fail("host used"))
    mux.run(["tmux", "has-session"])
    osflags.tmux_run(["tmux", "ls"])
    assert seen == [["tmux", "has-session"], ["tmux", "ls"]]


# -- doctor


@pytest.mark.parametrize(
    "version,status",
    [("0.9.5", "ok"), ("0.10.0", "ok"), ("0.9.4", "fail"), ("", "fail")],
)
def test_doctor_checks_herdr_instead_of_tmux(monkeypatch, version, status):
    from backend import doctor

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


def test_an_old_herdr_server_is_refused(monkeypatch):
    monkeypatch.setattr(api, "call", lambda m, **p: {"version": "0.9.4"})
    with pytest.raises(api.HerdrError, match="0.9.5 or newer"):
        api.ensure_server()
