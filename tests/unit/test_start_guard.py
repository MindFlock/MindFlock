"""The start guard (backend.web.core.start_guard): an agent that fails to
START for a reason outside its task is noticed, named in plain words,
retried by itself when the cause is transient — after a probe of the failing
file, which never blocks the tick — and never loses the task it was given.

The held-prompt pins at the bottom cover every place a pending prompt waits
across a launch: the seeded first prompt (plain and provisioned), a CLI with
no prompt argument, and the prompt queue (a held worker's task, a route
step's brief, a moved session's brief, a revive's continue all wait there).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import types
import uuid
from pathlib import Path

import pytest

from backend.providers import start_failures as sf
from backend.web.core import agent_sessions, launch_gate, revive, start_guard, terminal
from backend.web.core import proc as _proc

from tests.unit.test_start_failures import CLAUDE_POLICY_EIO, CLAUDE_SETTINGS_DIALOG
from tests._timing import returns_within
from tests import short_tmp

POLICY = "/mnt/c/Program Files/ClaudeCode/managed-settings.json"
NOSPC = CLAUDE_POLICY_EIO.replace("EIO: i/o error", "ENOSPC: no space left on device")


@pytest.fixture(autouse=True)
def _markers(monkeypatch, tmp_path):
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "markers")
    (tmp_path / "markers").mkdir()
    # Memory reads ok unless a test says otherwise.
    from backend import memory_pressure

    monkeypatch.setattr(memory_pressure, "level", lambda *a, **k: "ok")
    # Whether a session's tmux is up comes from the classifier's own probe
    # (agent_state.last_probe); here, from the test's Srv.
    LIVE.clear()
    monkeypatch.setattr(start_guard, "_pane_live", lambda t: _name(t) in LIVE)
    yield


#: tmux names the test's Srv has up.
LIVE: set = set()


def _name(title):
    return start_guard._tmux_name(title)


class Inst:
    def __init__(self, program="claude"):
        self.Program = program


class Srv:
    """The server surface the guard uses."""

    def __init__(self, live=(), created=None, fg="claude"):
        self.live = LIVE
        LIVE.update(live)
        self.created = created
        self.fg = fg
        self.killed = []
        self.launched = []
        self.ENGINE = types.SimpleNamespace(instances={})
        self.err = None

    def _live_session_name(self, name):
        return name if name in self.live else None

    def _pane_meta(self, name):
        return (self.fg, self.created, "1", "80x24")

    def _kill_named_session(self, name):
        self.killed.append(name)
        self.live.discard(name)

    def _ensure_agent_session(self, inst, title, start_retry=False):
        self.launched.append((title, start_retry))
        start_guard.note_launch(_name(title))
        return _name(title), self.err


def _died_with(title, screen, code=1, *, launched_ago=2.0):
    """A plain session whose newest launch died ``launched_ago`` seconds in,
    leaving ``screen`` (as the launch wrapper saves it)."""
    name = _name(title)
    start_guard.note_launch(name, now=time.time() - launched_ago)
    terminal._exit_marker_path(name).write_text("%d\n" % code)
    if screen is not None:
        terminal._exit_screen_path(name).write_text(screen)
    return name


# --------------------------------------------------------------------------- #
# Detect
# --------------------------------------------------------------------------- #
def test_a_young_launch_that_died_on_the_policy_eio_is_retried():
    _died_with("w1", CLAUDE_POLICY_EIO)
    assert start_guard.observe(Srv(), "w1", Inst(), "offline") is True
    row = start_guard.row_state("w1")
    assert row["state"] == "retrying"
    assert row["text"] == "Couldn't start: Windows drive not answering. Trying again…"
    assert row["path"] == POLICY and row["errno"] == "EIO" and row["tries"] == 0
    assert start_guard.holds_quiet("w1")
    assert start_guard.refusal("w1") == start_guard.RETRYING_REFUSED


def test_the_error_dialog_it_stays_up_on_is_read_from_the_live_pane(monkeypatch):
    name = _name("w2")
    start_guard.note_launch(name)
    from backend.web.core import agent_io

    monkeypatch.setattr(
        agent_io, "capture_screen", lambda n, back=0: (CLAUDE_SETTINGS_DIALOG, None)
    )
    # A dialog reads as a question ("clarify"): the guard claims it first.
    assert start_guard.observe(Srv(live={name}), "w2", Inst(), "clarify") is True
    assert start_guard.row_state("w2")["state"] == "retrying"


def test_a_launch_that_started_is_never_judged():
    name = _died_with("w3", CLAUDE_POLICY_EIO, launched_ago=30)
    start_guard.observe(Srv(), "w3", Inst(), "working")
    assert start_guard.observe(Srv(), "w3", Inst(), "offline") is False
    assert start_guard.row_state("w3") is None
    assert name in start_guard._STARTED


def test_an_old_launch_is_not_young():
    _died_with("w4", CLAUDE_POLICY_EIO, launched_ago=start_guard.START_WINDOW_S + 5)
    assert start_guard.observe(Srv(), "w4", Inst(), "offline") is False


def test_an_old_screen_from_before_a_restart_never_relaunches_at_boot():
    # No launch noted by this server: only fresh evidence counts.
    name = _name("w5")
    terminal._exit_marker_path(name).write_text("1\n")
    screen = terminal._exit_screen_path(name)
    screen.write_text(CLAUDE_POLICY_EIO)
    old = time.time() - 3 * 24 * 3600
    os.utime(screen, (old, old))
    assert start_guard.observe(Srv(), "w5", Inst(), "offline") is False
    # …while one saved a moment ago (a launch by another process) counts.
    os.utime(screen, None)
    assert start_guard.observe(Srv(), "w5", Inst(), "offline") is True


def test_a_death_with_another_cause_is_left_to_revive():
    _died_with("w6", "Error: something else broke\n")
    assert start_guard.observe(Srv(), "w6", Inst(), "offline") is False
    assert start_guard.row_state("w6") is None


def test_the_screen_still_being_written_holds_the_death_a_moment():
    name = _died_with("w7", None)
    # Marker written, screen not yet: claimed (core.revive must not hold it)…
    assert start_guard.observe(Srv(), "w7", Inst(), "offline") is True
    assert start_guard.row_state("w7") is None
    # …until the wait is over.
    old = time.time() - start_guard.SCREEN_WAIT_S - 1
    os.utime(terminal._exit_marker_path(name), (old, old))
    assert start_guard.observe(Srv(), "w7", Inst(), "offline") is False


def test_a_cause_no_retry_fixes_goes_to_the_person_at_once():
    from backend.web.addons.todo import store as todos

    _died_with("w8", NOSPC)
    assert start_guard.observe(Srv(), "w8", Inst(), "offline") is True
    row = start_guard.row_state("w8")
    assert row["state"] == "gave_up" and row["cause"] == "no_space"
    assert start_guard.refusal("w8") == start_guard.GAVE_UP_REFUSED
    items = [
        i for i in todos.list_items() if i.get("key") == start_guard.TODO_KEY + "w8"
    ]
    assert len(items) == 1 and items[0]["kind"] == "needs_you"
    assert "disk is full" in items[0]["details"]


# --------------------------------------------------------------------------- #
# Retry
# --------------------------------------------------------------------------- #
def _retrying(title, srv=None):
    _died_with(title, CLAUDE_POLICY_EIO)
    start_guard.observe(srv or Srv(), title, Inst(), "offline")
    return start_guard._RECORDS[title]


def test_nothing_is_relaunched_before_the_delay():
    _retrying("r1")
    assert start_guard.auto_tick(Srv(), start=lambda *a: None) == []


def test_a_still_failing_probe_spends_no_try():
    rec = _retrying("r2")
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(
        POLICY, ok=False, state="error", detail="EIO", at=now
    )
    assert start_guard.auto_tick(Srv(), now=now, start=lambda *a: None) == []
    rec = start_guard._RECORDS["r2"]
    assert rec["tries"] == 0 and rec["state"] == "retrying"
    assert rec["next_at"] == pytest.approx(now + start_guard.PROBE_RECHECK_S)


def test_a_probe_in_flight_never_blocks_the_tick(monkeypatch):
    rec = _retrying("r3")

    stuck = threading.Event()

    def hang(paths, timeout):
        stuck.wait(30)  # the probe hangs until the test lets it go
        return {}

    monkeypatch.setattr(sf, "probe_paths", hang)
    got = {}
    try:
        # The tick came back while the probe was still hanging.
        assert returns_within(
            lambda: got.update(
                r=start_guard.auto_tick(
                    Srv(), now=rec["next_at"] + 1, start=lambda *a: None
                )
            )
        )
    finally:
        stuck.set()
    assert got["r"] == []


def test_once_the_file_answers_it_is_relaunched_through_the_one_path():
    rec = _retrying("r4")
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    srv = Srv()
    srv.ENGINE.instances["r4"] = Inst()
    ran = []
    assert start_guard.auto_tick(
        srv, now=now, start=lambda fn, *a: ran.append((fn, a))
    ) == ["r4"]
    assert start_guard._RECORDS["r4"]["tries"] == 1
    assert start_guard.observe(srv, "r4", Inst(), "offline") is True  # in flight
    fn, args = ran[0]
    fn(*args)
    assert srv.launched == [("r4", True)]


def test_the_retry_closes_what_the_failed_launch_left():
    rec = _retrying("r5")
    srv = Srv(live={_name("r5")})
    srv.ENGINE.instances["r5"] = Inst()
    start_guard._RECORDS["r5"]["state"] = start_guard.LAUNCHING
    start_guard._INFLIGHT.add("r5")
    start_guard._retry_one(srv, "r5")
    assert srv.killed == [_name("r5")]
    assert srv.launched == [("r5", True)]


def test_it_gives_up_after_its_tries_and_raises_one_todo():
    from backend.web.addons.todo import store as todos

    srv = Srv()
    srv.ENGINE.instances["r6"] = Inst()
    _retrying("r6")
    for i in range(start_guard.MAX_TRIES):
        rec = start_guard._RECORDS["r6"]
        assert rec["state"] == "retrying", i
        now = rec["next_at"] + 0.5
        start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
        start_guard.auto_tick(srv, now=now, start=lambda fn, *a: fn(*a))
        # The relaunched agent dies the same way.
        _died_with("r6", CLAUDE_POLICY_EIO)
        rec["first_at"] = time.time()  # keep inside the window for the count
        start_guard.observe(srv, "r6", Inst(), "offline")
    row = start_guard.row_state("r6")
    assert row["state"] == "gave_up" and row["tries"] == start_guard.MAX_TRIES
    items = [
        i
        for i in todos.list_items()
        if i.get("key") == start_guard.TODO_KEY + "r6" and not i.get("done")
    ]
    assert len(items) == 1
    d = items[0]["details"]
    assert POLICY in d
    assert "The Windows drive isn't answering inside WSL" in d
    assert "wsl --shutdown" in d
    assert "tried again %d times" % start_guard.MAX_TRIES in d
    assert items[0]["text"] == "r6 couldn't start: Windows drive not answering"


def test_it_gives_up_when_the_drive_stays_down_past_the_window():
    rec = _retrying("r7")
    now = rec["first_at"] + start_guard.GIVE_UP_S + 1
    start_guard._set_probe_for_tests(POLICY, ok=False, state="stalled", at=now)
    start_guard._RECORDS["r7"]["next_at"] = now - 1
    start_guard.auto_tick(Srv(), now=now, start=lambda *a: None)
    assert start_guard.row_state("r7")["state"] == "gave_up"


def test_memory_distress_is_named_as_the_likely_cause(monkeypatch):
    from backend import memory_pressure

    monkeypatch.setattr(memory_pressure, "level", lambda *a, **k: "critical")
    _died_with("r8", CLAUDE_POLICY_EIO.replace("EIO: i/o", "ENOSPC: x"))
    _retrying("r9")
    row = start_guard.row_state("r9")
    assert row["memory"] is True and "almost out of memory" in row["detail"]
    item = start_guard.todo_item("r9", start_guard._RECORDS["r9"])
    assert "almost out of memory, which is the likely cause" in item["details"]


def test_a_live_reading_ends_it_and_closes_the_todo():
    from backend.web.addons.todo import store as todos

    _died_with("r10", NOSPC)
    start_guard.observe(Srv(), "r10", Inst(), "offline")
    start_guard.note_launch(_name("r10"), now=time.time() - 60)
    start_guard.observe(Srv(), "r10", Inst(), "idle")
    assert start_guard.row_state("r10") is None
    assert not [
        i
        for i in todos.list_items()
        if i.get("key") == start_guard.TODO_KEY + "r10" and not i.get("done")
    ]


def test_a_persons_start_is_the_try_again(monkeypatch):
    _died_with("r11", NOSPC)
    start_guard.observe(Srv(), "r11", Inst(), "offline")
    assert start_guard.refusal("r11") == start_guard.GAVE_UP_REFUSED
    monkeypatch.setattr(revive, "missing_agent", lambda *a: None)
    monkeypatch.setattr(revive, "died_mid_turn", lambda *a, **k: False)
    monkeypatch.setattr(revive, "_drop_quit_shell", lambda *a: False)
    seen = []
    srv = types.SimpleNamespace(
        _ensure_agent_session=lambda inst, title: seen.append(
            start_guard.refusal(title)
        )
        or ("n", None)
    )
    revive.relaunch(Inst(), "r11", srv=srv, release=True)
    assert seen == [None]  # not refused: the tries start over
    assert start_guard._RECORDS["r11"]["state"] == start_guard.LAUNCHING


# --------------------------------------------------------------------------- #
# The launch gate's short hold
# --------------------------------------------------------------------------- #
def test_the_drive_hold_while_the_failing_path_still_fails():
    _retrying("g1")
    now = time.time()
    start_guard._set_probe_for_tests(POLICY, ok=False, state="stalled", at=now)
    assert "Windows drive isn't answering" in start_guard.drive_hold(now)
    d = launch_gate.decide("auto", now=now)
    assert (d["decision"], d["why"]) == ("wait", "drive")
    # A person's start is never held by it.
    assert launch_gate.decide("person", now=now)["why"] != "drive"


def test_the_hold_lifts_when_the_path_answers_or_after_a_minute():
    _retrying("g2")
    now = time.time()
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    assert start_guard.drive_hold(now) is None
    start_guard._set_probe_for_tests(POLICY, ok=False, state="stalled", at=now + 61)
    assert start_guard.drive_hold(now + start_guard.HOLD_WINDOW_S + 1) is None


def test_no_hold_without_a_failure():
    assert start_guard.drive_hold() is None


# --------------------------------------------------------------------------- #
# The launch wrapper saves the screen of a non-zero exit
# --------------------------------------------------------------------------- #
def test_the_wrapper_notes_the_launch_and_saves_the_screen_after_the_marker():
    wrapped = terminal._wrap_launch_cmd("claude", "mindflock_wx")
    marker = str(terminal._exit_marker_path("mindflock_wx"))
    screen = str(terminal._exit_screen_path("mindflock_wx"))
    assert "; claude; echo $? > " in wrapped
    assert wrapped.index(marker) < wrapped.index("capture-pane")
    assert '-t "$TMUX_PANE"' in wrapped and screen in wrapped
    assert '[ -z "$TMUX_PANE" ] ||' in wrapped  # never a bare tmux outside one
    assert start_guard.launched_at("mindflock_wx") is not None


def test_a_new_launch_drops_the_old_screen():
    name = _died_with("wy", CLAUDE_POLICY_EIO)
    terminal._wrap_launch_cmd("claude", name)
    assert not terminal._exit_screen_path(name).exists()


def test_native_windows_has_no_screen_tail(monkeypatch):
    monkeypatch.setattr(terminal.mux, "IS_WINDOWS", True)
    assert terminal._exit_screen_tail("'m'", Path("/x.screen")) == ""


@pytest.mark.skipif(shutil.which("tmux") is None, reason="needs tmux")
def test_end_to_end_a_cli_that_refuses_to_start_leaves_its_screen(
    monkeypatch, tmp_path
):
    """A stub agent prints Claude's real failure text and exits 1 inside a
    PRIVATE tmux server (own socket dir, mode 0700, $TMUX unset); the wrapper
    saves its screen, and the guard reads it as a retryable start failure."""
    from backend.providers import agent_limits, launch_script

    monkeypatch.setattr(agent_limits, "wrap_launch", lambda cmd, name: cmd)
    monkeypatch.setattr(launch_script, "oom_score_prefix", lambda: "")
    monkeypatch.setenv("MINDFLOCK_SCROLLBACK", "0")
    stub = tmp_path / "stub-agent"
    stub.write_text("#!/bin/sh\ncat <<'EOF'\n%sEOF\nexit 1\n" % CLAUDE_POLICY_EIO)
    stub.chmod(0o755)
    name = "mindflock_e2e" + uuid.uuid4().hex[:6]
    wrapped = terminal._wrap_launch_cmd(str(stub), name)
    # A short folder under /tmp, not tmp_path: a Mac's tmp_path
    # (/private/var/folders/…/pytest-of-…/…) makes the socket path longer than
    # the 104 bytes a unix socket may have, and `new-session` failed there.
    sockdir = Path(short_tmp.mkdtemp("mf-sg-"))
    sockdir.chmod(0o700)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env["TMUX_TMPDIR"] = str(sockdir)
    sock = str(sockdir / "s")
    subprocess.run(
        [
            "tmux",
            "-S",
            sock,
            "-f",
            "/dev/null",
            "new-session",
            "-d",
            "-s",
            name,
            "-x",
            "200",
            "-y",
            "40",
            "sh",
            "-c",
            wrapped,
        ],
        check=True,
        env=env,
    )
    try:
        # Wait for the wrapper to finish (screen saved), by a deadline: a busy
        # machine can take seconds to start tmux; a quiet one takes ~50 ms.
        screen = terminal._exit_screen_path(name)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if screen.exists() and screen.stat().st_size:
                break
            time.sleep(0.05)
        assert terminal._read_exit_marker(name) == 1
        text = terminal._read_exit_screen(name)
        assert text and "Unable to read managed policy settings" in text
        assert (
            start_guard.observe(Srv(), "e2e", Inst(), "offline") is False
        )  # other title
        start_guard.note_launch(_name("e2e"))
        terminal._exit_marker_path(_name("e2e")).write_text("1\n")
        terminal._exit_screen_path(_name("e2e")).write_text(text)
        assert start_guard.observe(Srv(), "e2e", Inst(), "offline") is True
        assert start_guard.row_state("e2e")["errno"] == "EIO"
    finally:
        subprocess.run(
            ["tmux", "-S", sock, "kill-session", "-t", name],
            capture_output=True,
            env=env,
        )
        shutil.rmtree(sockdir, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Held prompts: none is consumed by a launch that failed
# --------------------------------------------------------------------------- #
class FakeProvider:
    def __init__(self, cmd="claude --continue", prompt_arg="{prompt}"):
        self._cmd = cmd
        self._prompt_arg = prompt_arg
        self.ctxs = []

    def is_natural_exit(self, code):
        return False

    def build_launch_command(self, ctx):
        self.ctxs.append(ctx)
        return self._cmd

    def install_activity_hooks(self, wt, name):
        pass

    def launcher_spec(self):
        return types.SimpleNamespace(
            resume_flag="--continue", prompt_arg=self._prompt_arg
        )


class FakeInst:
    def __init__(self, wt, program="claude"):
        self._wt = wt
        self.Program = program
        self.InPlace = False
        self.LaunchArgs = ()
        self.Provisioned = True

    def GetWorktreePath(self):
        return self._wt


@pytest.fixture
def launch(monkeypatch):
    calls = []

    class P:
        returncode = 0
        stderr = b""

    def run(args, **kw):
        calls.append(list(args))
        if args[1] == "has-session":
            p = P()
            p.returncode = 1
            return p
        return P()

    monkeypatch.setattr(_proc, "run_capped", run)
    monkeypatch.setattr(
        agent_sessions, "_wrap_launch_cmd", lambda cmd, name: "WRAP<%s>" % cmd
    )
    monkeypatch.setattr(agent_sessions, "apply_scroll_speed", lambda: None)
    monkeypatch.setattr(agent_sessions, "_read_exit_marker", lambda name: 1)
    from backend.providers import mcp_attach

    monkeypatch.setattr(mcp_attach, "attach_args", lambda *a, **k: ())
    monkeypatch.setattr(mcp_attach, "refresh_launcher_config", lambda *a, **k: False)
    monkeypatch.setattr(mcp_attach, "launcher_attach_stale", lambda *a, **k: False)
    return calls


def test_a_plain_relaunch_carries_the_pending_first_prompt(
    monkeypatch, tmp_path, launch
):
    prov = FakeProvider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    start_guard.note_seed("p1", "Fix the login bug")
    name, err = agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "p1")
    assert err is None
    ctx = prov.ctxs[-1]
    assert (
        ctx.prompt == "Fix the login bug" and ctx.resume is False
    )  # never a resume at an empty prompt


def test_without_a_pending_seed_it_resumes_as_before(monkeypatch, tmp_path, launch):
    prov = FakeProvider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "p2")
    assert prov.ctxs[-1].prompt == "" and prov.ctxs[-1].resume is True


def test_a_provisioned_relaunch_runs_its_first_launch_again(
    monkeypatch, tmp_path, launch
):
    from backend.session import provisioned

    prov = FakeProvider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    (tmp_path / provisioned.LAUNCHER_BASENAME).write_text("#!/bin/sh\n")
    (tmp_path / provisioned.PROMPT_BASENAME).write_text("Fix the login bug")
    started = tmp_path / provisioned.STARTED_MARKER
    started.write_text("")
    # No pending seed: the marker stays (a rerun resumes).
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "p3")
    assert started.exists()
    # Its first launch died before the prompt went in: the marker goes, so
    # the launcher's first-launch branch types the prompt file again.
    start_guard.note_seed("p3", "Fix the login bug")
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "p3")
    assert not started.exists()


def test_a_cli_with_no_prompt_argument_gets_the_seed_through_the_queue(
    monkeypatch, tmp_path, launch
):
    from backend.web.core import prompt_queue

    prov = FakeProvider(cmd=None)
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    prompt_queue.enqueue("p4", "a later prompt")
    start_guard.note_seed("p4", "the task")
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path), program="mycli"), "p4")
    st = prompt_queue.get_state("p4")
    assert [i["text"] for i in st["items"]] == ["the task", "a later prompt"]
    assert start_guard.pending_seed("p4") == ""  # the queue holds it now


def test_automatic_relaunches_wait_while_the_guard_owns_the_start(
    monkeypatch, tmp_path, launch
):
    _retrying("p5")
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: FakeProvider())
    _n, err = agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "p5")
    assert err == agent_sessions.START_RETRY_REFUSED
    _n, err = agent_sessions._ensure_agent_session(
        FakeInst(str(tmp_path)), "p5", start_retry=True
    )
    assert err is None


def test_the_seed_is_kept_until_the_agent_is_proven_started():
    start_guard.note_seed("p6", "task")
    name = _name("p6")
    start_guard.note_launch(name)
    # An early idle frame proves nothing (the CLI may not have drawn yet).
    start_guard.observe(Srv(), "p6", Inst(), "idle")
    assert start_guard.pending_seed("p6") == "task"
    # A working reading does.
    start_guard.observe(Srv(), "p6", Inst(), "working")
    assert start_guard.pending_seed("p6") == ""


def test_a_seed_from_another_process_is_seen_and_cleared(tmp_path):
    # The ticket pipeline (another process) writes the same file.
    start_guard.has_seed("p7")  # cache read
    import json

    path = start_guard.seeds_path()
    data = json.loads(Path(path).read_text()) if os.path.exists(path) else {}
    data["p7"] = {"prompt": "ticket", "at": time.time()}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data))
    os.utime(path, (time.time() + 5, time.time() + 5))
    assert start_guard.has_seed("p7")
    start_guard.observe(
        Srv(), "p7", Inst(), "working"
    )  # a launch this server never noted
    assert start_guard.pending_seed("p7") == ""


def test_the_engine_notes_the_seed_of_a_fresh_launch_only(monkeypatch):
    from backend.session import instance as inst_mod

    noted = []
    monkeypatch.setattr(
        start_guard, "note_seed", lambda t, p, ident="": noted.append((t, p))
    )

    class Stop:
        def __getattr__(self, name):
            raise RuntimeError("stop")

    i = types.SimpleNamespace(
        Title="e1", Prompt="the task", PeerShare="", Provisioned=False
    )
    # The hook runs before the launch context is built; stop right there.
    i._tmux_session = Stop()
    i._git_worktree = types.SimpleNamespace(GetWorktreePath=lambda: "/wt")
    i.Program = "claude"
    for resume in (True, False):
        with pytest.raises(RuntimeError):
            inst_mod.Instance._configure_launch_command(i, resume=resume)
    assert noted == [("e1", "the task")]


def test_the_queue_never_relaunches_or_types_into_a_failed_start(monkeypatch):
    """A held worker's task, a route step's brief, a moved session's brief and
    a revive's continue all wait in the prompt queue: while the guard owns the
    start, the drain neither relaunches the agent nor consumes an item."""
    from backend.web.core import prompt_queue, queue_driver

    prompt_queue.enqueue("q1", "route step brief")
    prompt_queue.set_flags("q1", enabled=True, held=False)
    _retrying("q1")
    relaunched = []
    srv = types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={"q1": Inst()}),
        _agent_activity=lambda inst, title: "offline",
        _ensure_agent_session=lambda *a, **k: relaunched.append(a),
    )
    monkeypatch.setattr(queue_driver, "_server", lambda: srv)
    monkeypatch.setattr(queue_driver, "_typing_held", lambda *a: False)
    monkeypatch.setattr(
        queue_driver._launch_gate,
        "gate_auto",
        lambda *a, **k: relaunched.append("gate"),
    )
    queue_driver._drain_one_queue("q1")
    assert relaunched == []
    assert [i["text"] for i in prompt_queue.get_state("q1")["items"]] == [
        "route step brief"
    ]


def test_forget_drops_everything_for_a_deleted_session():
    _retrying("f1")
    start_guard.note_seed("f1", "task")
    start_guard.forget("f1")
    assert start_guard.row_state("f1") is None and start_guard.pending_seed("f1") == ""


# --------------------------------------------------------------------------- #
# No notification noise; core.revive does not hold what the guard owns
# --------------------------------------------------------------------------- #
@pytest.fixture
def bus(monkeypatch):
    from backend.web import server
    from backend.web.core import events as events_mod

    b = events_mod.EventBus()
    monkeypatch.setattr(events_mod, "BUS", b)
    monkeypatch.setattr(server, "_ACTIVITY_SETTLE_SECONDS", 0.0)
    for t in ("n1", "n2"):
        server._EVENT_SNAPSHOT.pop(t, None)
    got = []
    b.subscribe(got.append)
    yield server, got
    for t in ("n1", "n2"):
        server._EVENT_SNAPSHOT.pop(t, None)


def _acts(got):
    return [
        (e["old"], e["new"]) for e in got if e["event"] == "session.activity_changed"
    ]


def test_a_failed_start_rings_no_bell(bus):
    server, got = bus
    server._emit_state_changes("n1", "ready", "idle", "agent")  # seed
    _retrying("n1")
    server._emit_state_changes("n1", "ready", "offline", "agent")
    server._emit_state_changes("n1", "ready", "clarify", "agent")  # its error dialog
    assert _acts(got) == []
    # Without the guard the same Offline is announced, as before.
    server._emit_state_changes("n2", "ready", "idle", "agent")
    server._emit_state_changes("n2", "ready", "offline", "agent")
    assert _acts(got) == [("idle", "offline")]


def test_the_tick_leaves_an_owned_death_to_the_guard(monkeypatch):
    from backend.web import server

    _retrying("t1")

    class I:
        Program = "claude"

        def GetWorktreePath(self):
            return ""

    row = {
        "title": "t1",
        "activity": "offline",
        "stage": "agent",
        "status": "running",
        "check": None,
    }
    monkeypatch.setitem(server.ENGINE.instances, "t1", I())
    monkeypatch.setattr(server, "_build_instances_snapshot", lambda: [row])
    monkeypatch.setattr(server, "_reply_superseded", lambda *a: False)
    monkeypatch.setattr(server, "_check_session_budget", lambda *a: None)
    monkeypatch.setattr(server, "_emit_state_changes", lambda *a: None)
    monkeypatch.setattr(server._events, "set_sessions_snapshot", lambda rows: None)
    judged = []
    monkeypatch.setattr(server._revive, "observe", lambda *a, **k: judged.append(a[1]))
    monkeypatch.setattr(server._revive, "auto_tick", lambda *a, **k: None)
    monkeypatch.setattr(start_guard, "auto_tick", lambda *a, **k: [])
    server._instances_tick()
    assert judged == []  # not held as a crash
    assert row["agent_start"]["state"] == "retrying"


def test_a_rename_moves_the_seed_and_the_retry():
    from backend.web.core import rename

    assert "start_seeds.json" in rename.registered_files()
    _retrying("old")
    start_guard.note_seed("old", "the task")
    start_guard.rename("old", "new")
    assert (
        start_guard.pending_seed("new") == "the task"
        and start_guard.pending_seed("old") == ""
    )
    assert (
        start_guard.row_state("new")["state"] == "retrying"
        and start_guard.row_state("old") is None
    )


# --------------------------------------------------------------------------- #
# The phone's row (mobile.js under node) mirrors the rail's
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_reads_agent_start_like_the_rail():
    import json

    from tests.unit.test_mobile_restart import STATIC, _whole

    js = (STATIC / "mobile.js").read_text()
    pre = js[js.index("  var SESSION_STATES = ") : js.index("  function sessionState(")]
    script = (
        "function verifyOf(){return null;} function isPeerRow(i){return !!(i&&i.remote_peer);}\n"
        + pre
        + _whole(js, "sessionState")
        + "var row = {title: 't', activity: 'offline', agent_start: {state: 'retrying',"
        " text: \"Couldn't start: Windows drive not answering. Trying again…\", detail: 'd'}};\n"
        "var a = sessionState(row);\n"
        "row.agent_start.state = 'gave_up'; var b = sessionState(row);\n"
        "row.remote_peer = true; var c = sessionState(row);\n"
        "process.stdout.write(JSON.stringify([a, b, c]));"
    )
    out = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    a, b, c = json.loads(out.stdout)
    assert (a["state"], a["label"], a["tone"], a["inBell"], a["restartable"]) == (
        "starting",
        "Trying again",
        "muted",
        False,
        False,
    )
    assert a["hint"].startswith(
        "Couldn't start: Windows drive not answering. Trying again…"
    )
    assert (b["state"], b["label"], b["tone"], b["inBell"], b["restartable"]) == (
        "offline",
        "Couldn't start",
        "broken",
        False,
        True,
    )
    assert b["restartLabel"] == "Try again"  # its action sheet's Restart row
    assert "Try again starts it again" in b["hint"]
    assert c["restartable"] is False


# --------------------------------------------------------------------------- #
# Review round (PR #546): each finding's pin
# --------------------------------------------------------------------------- #
def _write_marker(title, state="clarify", ts=None, ev="PermissionRequest"):
    import json

    from backend.providers import activity_markers

    p = activity_markers.marker_path(_name(title))
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"state": state, "ts": time.time() if ts is None else ts}
    if ev:
        doc["ev"] = ev
    p.write_text(json.dumps(doc))


def _capture(monkeypatch, screen):
    from backend.web.core import agent_io

    monkeypatch.setattr(agent_io, "capture_screen", lambda n, back=0: (screen, None))


# 1. A pasted error message never gets a working agent killed and relaunched.
def test_a_pasted_error_in_a_live_agents_question_is_not_a_start_failure(
    monkeypatch,
):
    from tests.unit.test_start_failures import PASTED_THEN_QUESTION

    name = _name("q1")
    start_guard.note_launch(name)
    _capture(monkeypatch, PASTED_THEN_QUESTION)
    srv = Srv(live={name})
    srv.ENGINE.instances["q1"] = Inst()
    assert start_guard.observe(srv, "q1", Inst(), "clarify") is False
    assert start_guard.row_state("q1") is None and not start_guard.holds_quiet("q1")
    start_guard.auto_tick(srv, start=lambda fn, *a: fn(*a))
    assert srv.killed == [] and srv.launched == []


def test_an_exit_failure_on_a_live_pane_is_not_read(monkeypatch):
    # The exit pattern's words on a LIVE pane (a CLI that is up) are text in
    # its transcript, never its own start failure.
    name = _name("q2")
    start_guard.note_launch(name)
    _capture(monkeypatch, CLAUDE_POLICY_EIO)
    assert start_guard.observe(Srv(live={name}), "q2", Inst(), "clarify") is False
    assert start_guard.row_state("q2") is None


def test_its_own_hooks_prove_a_live_question_real(monkeypatch):
    # Even the real dialog's words: a CLI whose hooks reported a TURN since
    # the launch (here: it asked for a permission) started, and its question
    # is a question.
    name = _name("q3")
    start_guard.note_launch(name, now=time.time() - 2)
    _write_marker("q3")
    _capture(monkeypatch, CLAUDE_SETTINGS_DIALOG)
    assert start_guard.observe(Srv(live={name}), "q3", Inst(), "clarify") is False
    assert start_guard.row_state("q3") is None


def test_a_saved_screen_without_a_failing_exit_is_not_read():
    # No exit code (or 0): the wrapper saves no screen, and a stale one from
    # an older launch is never read.
    name = _died_with("q4", CLAUDE_POLICY_EIO, code=0)
    assert start_guard.observe(Srv(), "q4", Inst(), "offline") is False
    assert start_guard.row_state("q4") is None
    terminal._exit_marker_path(name).unlink()
    terminal._exit_screen_path(name).unlink()
    assert start_guard.observe(Srv(), "q4", Inst(), "offline") is False


# 2. Retries keep to the limits: one relaunch per tick, none while memory is
#    short.
def test_one_relaunch_per_tick():
    srv = Srv()
    for t in ("m1", "m2", "m3"):
        _retrying(t)
        srv.ENGINE.instances[t] = Inst()
    now = max(start_guard._RECORDS[t]["next_at"] for t in ("m1", "m2", "m3")) + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    got = []
    for _ in range(3):
        got.append(start_guard.auto_tick(srv, now=now, start=lambda *a: None))
    assert [len(g) for g in got] == [1, 1, 1]
    assert sorted(sum(got, [])) == ["m1", "m2", "m3"]


@pytest.mark.parametrize("level", ["low", "critical"])
def test_a_retry_waits_without_a_try_while_memory_is_short(monkeypatch, level):
    from backend import memory_pressure

    rec = _retrying("m4")
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    monkeypatch.setattr(memory_pressure, "level", lambda *a, **k: level)
    assert start_guard.auto_tick(Srv(), now=now, start=lambda *a: None) == []
    rec = start_guard._RECORDS["m4"]
    assert rec["tries"] == 0 and rec["state"] == "retrying"
    assert rec["next_at"] > now and rec["waiting"] == "memory"
    # Memory back: it goes.
    monkeypatch.setattr(memory_pressure, "level", lambda *a, **k: "ok")
    later = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=later)
    assert start_guard.auto_tick(Srv(), now=later, start=lambda *a: None) == ["m4"]


# 3. No tmux subprocess for an offline row, per tick, forever.
class NoTmuxSrv(Srv):
    """Records every question to tmux (a raise could be swallowed)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.asked = []

    def _live_session_name(self, name):
        self.asked.append(name)
        return None

    def _pane_meta(self, name):
        self.asked.append(name)
        return ("claude", None, "1", "80x24")


def test_an_offline_row_asks_tmux_nothing():
    srv = NoTmuxSrv()
    # Never launched by this server (a long-dead row after a restart), and
    # one this server launched long ago.
    assert start_guard.observe(srv, "x1", Inst(), "offline") is False
    start_guard.note_launch(_name("x2"), now=time.time() - 3600)
    assert start_guard.observe(srv, "x2", Inst(), "offline") is False
    # A CLI that declares no start failures is never even looked at.
    start_guard.note_launch(_name("x3"))
    assert start_guard.observe(srv, "x3", Inst("goose"), "offline") is False
    # A young death is read from its saved screen alone.
    _died_with("x4", CLAUDE_POLICY_EIO)
    assert start_guard.observe(srv, "x4", Inst(), "offline") is True
    assert srv.asked == []


def test_an_unnoted_launch_is_dated_by_the_classifiers_own_reading(monkeypatch):
    from backend.web.core import agent_state

    name = _name("x5")
    LIVE.add(name)
    monkeypatch.setitem(
        agent_state._ACTIVITY_CACHE, "x5", {"created": str(int(time.time() - 3600))}
    )
    _capture(monkeypatch, CLAUDE_SETTINGS_DIALOG)
    assert start_guard.observe(NoTmuxSrv(), "x5", Inst(), "clarify") is False
    monkeypatch.setitem(
        agent_state._ACTIVITY_CACHE, "x5", {"created": str(int(time.time() - 2))}
    )
    assert start_guard.observe(NoTmuxSrv(), "x5", Inst(), "clarify") is True


# 4. A seed never outlives its session, nor reaches another one.
def test_a_seed_is_bound_to_its_session():
    start_guard.note_seed("s1", "the old task", ident="1000")
    # A NEW session that reuses the title.
    assert start_guard.pending_seed("s1", "2000") == ""
    assert not start_guard.has_seed("s1")
    start_guard.note_seed("s1", "its own task", ident="2000")
    assert start_guard.pending_seed("s1", "2000") == "its own task"


def test_a_seed_expires():
    import json

    start_guard.note_seed("s2", "task", ident="1")
    path = Path(start_guard.seeds_path())
    data = json.loads(path.read_text())
    data["s2"]["at"] = time.time() - start_guard.SEED_MAX_AGE_S - 1
    path.write_text(json.dumps(data))
    os.utime(path, (time.time() + 7, time.time() + 7))
    assert start_guard.pending_seed("s2", "1") == ""


def test_prune_drops_what_is_kept_for_sessions_gone_without_a_route():
    import json

    start_guard.note_seed("s3", "gone task")
    start_guard.note_seed("s4", "a pipeline seed this server has not loaded yet")
    start_guard.note_seed("s5", "a live session's task")
    _retrying("s3")
    path = Path(start_guard.seeds_path())
    data = json.loads(path.read_text())
    data["s3"]["at"] = time.time() - start_guard.PRUNE_GRACE_S - 1
    path.write_text(json.dumps(data))
    os.utime(path, (time.time() + 9, time.time() + 9))
    start_guard.prune({"s5"})
    assert not start_guard.has_seed("s3") and start_guard.row_state("s3") is None
    assert start_guard.has_seed("s4") and start_guard.has_seed("s5")


def test_the_tick_prune_reaches_the_guard(monkeypatch):
    from backend.web.core import session_removal

    seen = []
    monkeypatch.setattr(start_guard, "prune", lambda live: seen.append(set(live)))
    session_removal._prune_session_state({"a", "b"})
    assert seen == [{"a", "b"}]


def test_a_seed_written_after_the_start_was_proven_is_still_cleared():
    name = _name("s6")
    start_guard.note_launch(name)
    start_guard.observe(Srv(), "s6", Inst(), "working")  # proven started
    # The pipeline (another process) notes its seed late.
    start_guard.note_seed("s6", "task")
    start_guard.observe(Srv(), "s6", Inst(), "working")
    assert start_guard.pending_seed("s6") == ""


def test_the_seed_store_is_locked_across_processes():
    import threading

    from backend import compat

    start_guard.note_seed("s7", "first")
    fh = open(start_guard.seeds_path() + ".lock", "a+")  # another process's
    compat.flock(fh, compat.LOCK_EX)
    t = threading.Thread(target=start_guard.note_seed, args=("s8", "second"))
    t.start()
    t.join(0.4)
    assert t.is_alive()  # waits for the other writer
    compat.flock(fh, compat.LOCK_UN)
    fh.close()
    t.join(5)
    assert start_guard.pending_seed("s7") == "first"
    assert start_guard.pending_seed("s8") == "second"


def test_the_engine_binds_the_seed_and_skips_a_cli_that_cannot_carry_it(
    monkeypatch,
):
    import datetime

    from backend import providers
    from backend.session import instance as inst_mod

    noted = []
    monkeypatch.setattr(
        start_guard,
        "note_seed",
        lambda t, p, ident="": noted.append((t, p, ident)),
    )

    class Stop:
        def __getattr__(self, name):
            raise RuntimeError("stop")

    def run(prompt_arg):
        monkeypatch.setattr(
            providers, "resolve", lambda p: FakeProvider(prompt_arg=prompt_arg)
        )
        i = types.SimpleNamespace(
            Title="e2", Prompt="the task", PeerShare="", Provisioned=False
        )
        i.CreatedAt = datetime.datetime.fromtimestamp(1700000000)
        i._tmux_session = Stop()
        i._git_worktree = types.SimpleNamespace(GetWorktreePath=lambda: "/wt")
        i.Program = "mycli"
        with pytest.raises(RuntimeError):
            inst_mod.Instance._configure_launch_command(i, resume=False)

    run("")
    assert noted == []  # its first prompt goes through the prompt queue
    run("{prompt}")
    assert noted == [("e2", "the task", "1700000000")]


def test_a_relaunch_never_takes_another_sessions_seed(monkeypatch, tmp_path, launch):
    import datetime

    prov = FakeProvider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    start_guard.note_seed("s9", "the deleted session's task", ident="1000")
    inst = FakeInst(str(tmp_path))
    inst.CreatedAt = datetime.datetime.fromtimestamp(2000)
    agent_sessions._ensure_agent_session(inst, "s9")
    assert prov.ctxs[-1].prompt == "" and prov.ctxs[-1].resume is True


# 5. A real question after a retry is announced; a retry that raised is over.
def test_a_retry_that_comes_up_into_a_real_question_is_announced(monkeypatch):
    srv = Srv()
    srv.ENGINE.instances["k1"] = Inst()
    rec = _retrying("k1", srv)
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    start_guard.auto_tick(srv, now=now, start=lambda fn, *a: fn(*a))
    assert start_guard._RECORDS["k1"]["state"] == start_guard.LAUNCHING
    # The relaunch is up, asking an ordinary question.
    LIVE.add(_name("k1"))
    _capture(monkeypatch, "Do you trust the files in this folder?\n❯ 1. Yes\n  2. No\n")
    assert start_guard.observe(srv, "k1", Inst(), "clarify") is False
    assert start_guard.row_state("k1") is None
    assert not start_guard.holds_quiet("k1")


def test_holds_quiet_never_covers_a_launch_in_flight():
    start_guard._RECORDS["k2"] = {"state": start_guard.LAUNCHING, "first_at": 0}
    assert not start_guard.holds_quiet("k2")


def test_a_retry_that_raises_is_not_left_trying_again():
    class Boom(Srv):
        def _ensure_agent_session(self, inst, title, start_retry=False):
            raise RuntimeError("tmux went away")

    srv = Boom()
    srv.ENGINE.instances["k3"] = Inst()
    rec = _retrying("k3", srv)
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    start_guard.auto_tick(srv, now=now, start=lambda fn, *a: fn(*a))
    assert start_guard.row_state("k3") is None and not start_guard.owns("k3")
    assert "k3" not in start_guard._INFLIGHT


# Minor items
def test_a_session_deleted_during_its_retry_is_not_launched():
    class DeletedMeanwhile(Srv):
        def _kill_named_session(self, name):
            super()._kill_named_session(name)
            start_guard.forget("d1")  # the person deleted it meanwhile

    srv = DeletedMeanwhile()
    srv.ENGINE.instances["d1"] = Inst()
    rec = _retrying("d1", srv)
    LIVE.add(_name("d1"))  # what the failed launch left is still up
    now = rec["next_at"] + 1
    start_guard._set_probe_for_tests(POLICY, ok=True, at=now)
    start_guard.auto_tick(srv, now=now, start=lambda fn, *a: fn(*a))
    assert srv.launched == []


def test_a_built_command_without_a_prompt_argument_gets_the_seed_queued(
    monkeypatch, tmp_path, launch
):
    from backend.web.core import prompt_queue

    # A generic CLI with no prompt_arg: its builder returns the base command
    # (not None), without the seed.
    prov = FakeProvider(cmd="mycli --yolo", prompt_arg="")
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    start_guard.note_seed("g1", "the task")
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path), program="mycli"), "g1")
    st = prompt_queue.get_state("g1")
    assert [i["text"] for i in st["items"]] == ["the task"]


def test_an_idle_launchers_shell_is_no_proof_the_agent_started():
    start_guard.note_seed("h1", "task")
    start_guard.note_launch(_name("h1"), now=time.time() - 60)
    # A provisioned launcher whose CLI died dropped to `exec bash -i`: a
    # shell prompt can read idle.
    start_guard.observe(Srv(fg="bash"), "h1", Inst(), "idle")
    assert start_guard.pending_seed("h1") == "task"
    start_guard.observe(Srv(fg="claude"), "h1", Inst(), "idle")
    assert start_guard.pending_seed("h1") == ""


def test_a_hung_probe_never_holds_up_the_process_exit(tmp_path):
    # The probe's stat runs on a daemon thread: a process exiting with one
    # stuck in a hung stat still exits.
    import sys

    code = (
        "import time\n"
        "from backend.providers import start_failures as sf\n"
        "from backend.web.core import start_guard\n"
        "sf.probe_paths = lambda paths, timeout: time.sleep(3600)\n"
        "start_guard.probe('/hung/path')\n"
        "time.sleep(0.3)\n"
        "print('exiting')\n"
    )
    env = dict(os.environ, MINDFLOCK_START_SEEDS_FILE=str(tmp_path / "seeds.json"))
    t0 = time.time()
    p = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=str(Path(__file__).resolve().parents[2]),
    )
    assert p.returncode == 0, p.stderr
    assert "exiting" in p.stdout and time.time() - t0 < 30
