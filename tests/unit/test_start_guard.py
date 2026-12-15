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
import time
import types
import uuid
from pathlib import Path

import pytest

from backend.providers import start_failures as sf
from backend.web.core import agent_sessions, launch_gate, revive, start_guard, terminal
from backend.web.core import proc as _proc

from tests.unit.test_start_failures import CLAUDE_POLICY_EIO, CLAUDE_SETTINGS_DIALOG

POLICY = "/mnt/c/Program Files/ClaudeCode/managed-settings.json"
NOSPC = CLAUDE_POLICY_EIO.replace("EIO: i/o error", "ENOSPC: no space left on device")


@pytest.fixture(autouse=True)
def _markers(monkeypatch, tmp_path):
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "markers")
    (tmp_path / "markers").mkdir()
    # Memory reads ok unless a test says otherwise.
    from backend import memory_pressure

    monkeypatch.setattr(memory_pressure, "level", lambda *a, **k: "ok")
    yield


def _name(title):
    return start_guard._tmux_name(title)


class Inst:
    def __init__(self, program="claude"):
        self.Program = program


class Srv:
    """The server surface the guard uses."""

    def __init__(self, live=(), created=None):
        self.live = set(live)
        self.created = created
        self.killed = []
        self.launched = []
        self.ENGINE = types.SimpleNamespace(instances={})
        self.err = None

    def _live_session_name(self, name):
        return name if name in self.live else None

    def _pane_meta(self, name):
        return ("bash", self.created, "1", "80x24")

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

    def hang(paths, timeout):
        time.sleep(3)
        return {}

    monkeypatch.setattr(sf, "probe_paths", hang)
    t0 = time.monotonic()
    assert (
        start_guard.auto_tick(Srv(), now=rec["next_at"] + 1, start=lambda *a: None)
        == []
    )
    assert time.monotonic() - t0 < 0.5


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
    sockdir = tmp_path / "tmux"
    sockdir.mkdir(mode=0o700)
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
        screen = terminal._exit_screen_path(name)
        for _ in range(100):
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


# --------------------------------------------------------------------------- #
# Held prompts: none is consumed by a launch that failed
# --------------------------------------------------------------------------- #
class FakeProvider:
    def __init__(self, cmd="claude --continue"):
        self._cmd = cmd
        self.ctxs = []

    def is_natural_exit(self, code):
        return False

    def build_launch_command(self, ctx):
        self.ctxs.append(ctx)
        return self._cmd

    def install_activity_hooks(self, wt, name):
        pass

    def launcher_spec(self):
        return types.SimpleNamespace(resume_flag="--continue")


class FakeInst:
    def __init__(self, wt, program="claude"):
        self._wt = wt
        self.Program = program
        self.InPlace = False
        self.LaunchArgs = ()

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
    monkeypatch.setattr(start_guard, "note_seed", lambda t, p: noted.append((t, p)))

    class Stop:
        def __getattr__(self, name):
            raise RuntimeError("stop")

    i = types.SimpleNamespace(Title="e1", Prompt="the task", PeerShare="")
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
    assert c["restartable"] is False
