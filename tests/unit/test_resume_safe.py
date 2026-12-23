"""A relaunch never costs a session its conversation or its task.

What happened (2026-12-22, WSL): a Windows drive mount went dead, so Claude
Code could not read a settings file there. Every resume failed, the launch
chain fell back to a fresh session each time, each fresh CLI only got as far
as an error dialog, and each one's session id was recorded as the window's
conversation: three ids in a row, none with a transcript. A second session,
started with a task, lost the task and later came up inside an older,
unrelated conversation of the same folder.

Pinned here:

* a thread marker only ever names a real conversation, and the id it
  replaces stays one step back (the hook, ``thread_markers``);
* a marker that names a conversation that never came to exist is pointed
  back at the window's last real one (Claude's ``repair_thread_marker``);
* a resume that failed for a reason outside the task starts no fresh session
  (``launch_script.unless_start_failed``, ``providers.start_check``);
* a window with no conversation of its own never runs ``--continue``;
* a hook that does not belong to a turn proves nothing about a launch: the
  kept first prompt survives it (``start_guard._hooked_since``).
"""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest

from backend import providers
from backend.providers import activity_markers as am
from backend.providers import claude as claude_mod
from backend.providers import launch_script, start_check, thread_markers
from backend.providers.base import LaunchContext
from backend.web.core import start_guard, terminal

from tests.unit.test_start_failures import CLAUDE_POLICY_EIO, CLAUDE_SETTINGS_DIALOG

WIN = "mindflock_w"


@pytest.fixture(autouse=True)
def _dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "threads"))
    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(tmp_path / "activity"))
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "exit")
    start_guard._reset_for_tests()
    yield
    start_guard._reset_for_tests()


def _fire(payload: dict, state: str = "idle", session: str = WIN) -> None:
    """Run the Claude activity hook as the CLI would, with ``payload``."""
    cmd = am.hook_command(state, record_thread=True)
    env = {k: v for k, v in os.environ.items() if k != "TMUX_PANE"}
    env["MINDFLOCK_SESSION_NAME"] = session
    subprocess.run(["sh", "-c", cmd], input=json.dumps(payload).encode(), env=env)


# --------------------------------------------------------------------------- #
# Fault A: the conversation pointer
# --------------------------------------------------------------------------- #
def test_a_cli_that_only_reached_an_error_screen_never_takes_the_pointer(tmp_path):
    thread_markers.record(WIN, "real-conversation")
    # Three fresh CLIs, each closed on its error dialog: SessionEnd carries
    # the id each one minted, and none of them has a transcript.
    for sid in ("fresh-1", "fresh-2", "fresh-3"):
        _fire(
            {
                "hook_event_name": "SessionEnd",
                "session_id": sid,
                "transcript_path": str(tmp_path / (sid + ".jsonl")),
            }
        )
    assert thread_markers.read(WIN) == "real-conversation"
    assert thread_markers.history(WIN) == {"real-conversation"}


def test_a_window_with_no_pointer_does_not_get_one_from_an_error_screen(tmp_path):
    _fire({"hook_event_name": "SessionEnd", "session_id": "fresh-1"})
    _fire({"hook_event_name": "Notification", "session_id": "fresh-1"})
    _fire({"session_id": "fresh-1"})  # an event with no name proves nothing
    assert thread_markers.read(WIN) == ""
    assert thread_markers.history(WIN) == set()


def test_a_turn_makes_the_new_conversation_current_and_keeps_the_old_one():
    thread_markers.record(WIN, "old-conversation")
    _fire({"hook_event_name": "UserPromptSubmit", "session_id": "new-one"}, "working")
    assert thread_markers.read(WIN) == "new-one"
    assert thread_markers.previous(WIN) == "old-conversation"
    assert thread_markers.history(WIN) == {"old-conversation", "new-one"}


def test_a_transcript_on_disk_makes_it_real_whatever_the_event(tmp_path):
    thread_markers.record(WIN, "old-conversation")
    transcript = tmp_path / "resumed.jsonl"
    transcript.write_text("{}\n")
    _fire(
        {
            "hook_event_name": "SessionEnd",
            "session_id": "resumed",
            "transcript_path": str(transcript),
        }
    )
    assert thread_markers.read(WIN) == "resumed"
    assert thread_markers.previous(WIN) == "old-conversation"


def test_the_same_id_again_changes_nothing():
    thread_markers.record(WIN, "first")
    thread_markers.record(WIN, "second")
    _fire({"hook_event_name": "SessionEnd", "session_id": "second"})
    _fire({"hook_event_name": "Stop", "session_id": "second"})
    assert thread_markers.read(WIN) == "second"
    assert thread_markers.previous(WIN) == "first"


def test_the_marker_says_which_event_wrote_it():
    _fire({"hook_event_name": "Stop", "session_id": "x"})
    state, age, ev = am.read_activity_marker_event(WIN)
    assert (state, ev) == ("idle", "Stop") and age < 5
    assert am.marker_proves_turn(WIN) is not None
    _fire({"hook_event_name": "SessionEnd", "session_id": "x"})
    assert am.read_activity_marker_event(WIN)[2] == "SessionEnd"
    assert am.marker_proves_turn(WIN) is None


def test_record_and_clear_keep_the_previous_id():
    thread_markers.record(WIN, "id-one")
    assert thread_markers.previous(WIN) == ""
    thread_markers.record(WIN, "id-two")
    assert thread_markers.previous(WIN) == "id-one"
    thread_markers.clear(WIN)  # a fresh launch
    assert thread_markers.read(WIN) == ""
    assert thread_markers.previous(WIN) == "id-two"
    assert thread_markers.ordered_history(WIN) == ["id-two", "id-one"]
    # A window that is going away forgets it.
    thread_markers.clear(WIN, forget_accounts=True)
    assert thread_markers.previous(WIN) == ""


def test_the_previous_file_is_no_thread_marker_to_any_reader():
    thread_markers.record(WIN, "id-one")
    thread_markers.record(WIN, "id-two")
    assert thread_markers.claimed() == {"id-two"}  # the *.thread glob skips it


def test_restore_only_takes_an_id_the_window_had():
    thread_markers.record(WIN, "id-one")
    thread_markers.record(WIN, "id-two")
    assert thread_markers.restore(WIN, "never-mine") is False
    assert thread_markers.restore(WIN, "id-one") is True
    assert thread_markers.read(WIN) == "id-one"
    assert thread_markers.previous(WIN) == "id-two"


def test_a_cli_named_at_launch_files_the_id_it_replaces(tmp_path):
    thread_markers.record(WIN, "kept")
    rec = thread_markers.record_shell(WIN, "minted-at-launch")
    subprocess.run(["sh", "-c", rec], check=True)
    assert thread_markers.read(WIN) == "minted-at-launch"
    assert thread_markers.previous(WIN) == "kept"
    # And with nothing to replace, it still records.
    rec = thread_markers.record_shell("mindflock_other", "first-ever")
    subprocess.run(["sh", "-c", rec], check=True)
    assert thread_markers.read("mindflock_other") == "first-ever"


# --- a pointer that already names nothing is repaired ---------------------- #
@pytest.fixture
def project(tmp_path, monkeypatch):
    """A Claude transcript folder for one workdir; ``add(id)`` makes a
    conversation real."""
    proj = tmp_path / "claude" / "projects" / "slug"
    proj.mkdir(parents=True)
    monkeypatch.setattr(claude_mod, "_claude_project_dirs", lambda wd: [str(proj)])

    def add(tid):
        (proj / (tid + ".jsonl")).write_text("{}\n")

    return add


def test_a_pointer_at_nothing_goes_back_to_the_last_real_conversation(project):
    # The state the machine was left in: the real conversation, then three
    # ids that never had a transcript, the last of them current.
    project("real-conversation")
    for tid in ("real-conversation", "fresh-1", "fresh-2", "fresh-3"):
        thread_markers.record(WIN, tid)
    assert claude_mod.repair_thread_marker(WIN, "/work") == "real-conversation"
    assert thread_markers.read(WIN) == "real-conversation"
    assert thread_markers.previous(WIN) == "fresh-3"  # still one step back


def test_a_good_pointer_is_left_alone(project):
    project("older")
    project("current")
    thread_markers.record(WIN, "older")
    thread_markers.record(WIN, "current")
    assert claude_mod.repair_thread_marker(WIN, "/work") == ""
    assert thread_markers.read(WIN) == "current"


def test_nothing_is_repaired_on_no_evidence(project, monkeypatch):
    thread_markers.record(WIN, "id-one")
    thread_markers.record(WIN, "id-two")
    # Neither has a transcript: nothing better to point at.
    assert claude_mod.repair_thread_marker(WIN, "/work") == ""
    assert thread_markers.read(WIN) == "id-two"
    # No transcript folder can be seen at all (a drive not answering).
    monkeypatch.setattr(claude_mod, "_claude_project_dirs", lambda wd: [])
    assert claude_mod.repair_thread_marker(WIN, "/work") == ""
    # A marker a fresh start cleared stays cleared.
    thread_markers.clear(WIN)
    assert claude_mod.repair_thread_marker(WIN, "/work") == ""
    assert thread_markers.read(WIN) == ""


def test_the_resume_command_names_the_repaired_conversation(project, monkeypatch):
    monkeypatch.setattr(claude_mod, "install_activity_hooks", lambda *a, **k: None)
    monkeypatch.setattr(claude_mod, "pre_trust_workdir", lambda *a, **k: None)
    project("real-conversation")
    thread_markers.record(WIN, "real-conversation")
    thread_markers.record(WIN, "fresh-1")
    cmd = providers.get("claude").build_launch_command(
        LaunchContext(program="claude", resume=True, session_name=WIN, workdir="/work")
    )
    assert cmd.startswith("claude --resume real-conversation || ")


# --- no fresh session after a failure outside the task --------------------- #
def _chain(tmp_path, check_exit=None):
    """Run ``false || <fresh fallback>`` as a launch chain would, with a
    check script that exits ``check_exit`` (None: no script named) →
    ``(exit status, output)``."""
    env = {k: v for k, v in os.environ.items() if k != start_check.ENV}
    if check_exit is not None:
        check = tmp_path / "check"
        check.write_text("#!/bin/sh\nexit %d\n" % check_exit)
        env[start_check.ENV] = str(check)
    cmd = "false || " + launch_script.unless_killed(
        launch_script.unless_start_failed("echo FRESH-STARTED")
    )
    done = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, env=env)
    return done.returncode, done.stdout


def test_no_fresh_session_when_the_check_finds_a_start_failure(tmp_path):
    code, out = _chain(tmp_path, check_exit=0)
    assert "FRESH-STARTED" not in out
    assert launch_script.NO_FRESH_NOTE in out
    assert code == 1  # not a clean quit: the next start resumes


def test_the_fresh_fallback_runs_as_before_otherwise(tmp_path):
    assert _chain(tmp_path, check_exit=1) == (0, "FRESH-STARTED\n")
    assert _chain(tmp_path, check_exit=None) == (0, "FRESH-STARTED\n")


def test_the_note_fits_the_start_guards_reading_of_the_screen():
    # The guard reads the CLI's error as the END of the screen it left; the
    # chain's one line after it must not hide it.
    from backend.providers import start_failures as sf

    screen = CLAUDE_POLICY_EIO + launch_script.NO_FRESH_NOTE + "\n"
    assert providers.get("claude").start_failure(screen) is not None
    assert len(launch_script.NO_FRESH_NOTE.splitlines()) == 1
    assert sf.EXIT_AFTER_LINES >= 1


def test_the_check_reads_the_providers_own_patterns():
    assert start_check.found("claude", CLAUDE_POLICY_EIO) is True
    assert start_check.found("claude", CLAUDE_SETTINGS_DIALOG) is True
    assert start_check.found("claude", "No conversation found to continue\n") is False
    assert start_check.found("claude", "") is False
    # The words quoted in a prompt, above the CLI's own input box, are not it.
    quoted = CLAUDE_POLICY_EIO + "\n".join("line %d" % i for i in range(8)) + "\n"
    assert start_check.found("claude", quoted) is False


def test_the_check_script_is_written_only_for_a_cli_that_declares_failures(tmp_path):
    path = tmp_path / "exit" / "mindflock_w.startcheck"
    assert start_check.write(path, "claude") == str(path)
    text = path.read_text()
    assert "backend.providers.start_check claude" in text
    assert os.access(path, os.X_OK)
    # goose declares none: nothing to ask, nothing written.
    assert providers.resolve("goose").start_failure_patterns() == ()
    assert start_check.write(tmp_path / "exit" / "g.startcheck", "goose") is None


def test_the_check_main_answers_by_exit_code(monkeypatch):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(CLAUDE_POLICY_EIO))
    assert start_check.main(["claude"]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("all good\n"))
    assert start_check.main(["claude"]) == 1


def test_a_resume_relaunch_names_its_check_script(tmp_path):
    export = terminal._start_check_export(WIN, "claude")
    path = terminal._start_check_path(WIN)
    assert export == "export %s=%s; " % (start_check.ENV, path)
    assert path.is_file()
    assert terminal._start_check_export(WIN, "") == ""
    assert terminal._start_check_export(WIN, "goose") == ""


def test_only_a_cli_with_declared_failures_gets_the_gate_in_its_chain():
    gate = '[ -n "$%s" ]' % start_check.ENV
    claude = claude_mod.claude_launch_command("claude", resume=True, thread_id="abcd")
    # Once, on the fresh fallback; the retry of the resume is not gated.
    assert claude.count(gate) == 1
    assert claude.index(gate) > claude.index("sleep 3")
    thread_markers.record(WIN, "abcd")
    goose = providers.resolve("goose").build_launch_command(
        LaunchContext(program="goose", resume=True, session_name=WIN)
    )
    assert gate not in goose


# --------------------------------------------------------------------------- #
# Fault B: the task
# --------------------------------------------------------------------------- #
def test_a_window_with_no_conversation_of_its_own_never_continues(monkeypatch):
    # --continue opens the FOLDER's newest conversation: for a window whose
    # first launch died before its first turn, somebody else's.
    claude = providers.get("claude")
    cmd = claude.build_launch_command(
        LaunchContext(program="claude", resume=True, session_name=WIN)
    )
    assert cmd == "claude"
    # With its own conversation recorded: that one, by id.
    thread_markers.record(WIN, "mine-1234")
    cmd = claude.build_launch_command(
        LaunchContext(program="claude", resume=True, session_name=WIN)
    )
    assert cmd.startswith("claude --resume mine-1234 || ")
    assert "--continue" not in cmd


def _marker(ev, state="idle", ts=None):
    p = am.marker_path(WIN)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"state": state, "ts": int(time.time() if ts is None else ts)}
    if ev is not None:
        doc["ev"] = ev
    p.write_text(json.dumps(doc))


@pytest.mark.parametrize("ev", ["SessionEnd", "Notification", "", None])
def test_a_hook_outside_a_turn_does_not_prove_the_launch_started(ev):
    # The CLI the relaunch replaced fires SessionEnd as it dies, a moment
    # after the relaunch was noted.
    at = time.time() - 5
    _marker(ev, ts=at + 1)
    assert start_guard._hooked_since(WIN, at) is False


@pytest.mark.parametrize("ev", ["UserPromptSubmit", "PreToolUse", "Stop"])
def test_a_hook_of_a_turn_proves_it(ev):
    at = time.time() - 5
    _marker(ev, ts=at + 1)
    assert start_guard._hooked_since(WIN, at) is True
    # …but not one from before this launch.
    _marker(ev, ts=at - 30)
    assert start_guard._hooked_since(WIN, at) is False


def test_a_marker_from_an_older_hook_proves_it_only_by_working():
    at = time.time() - 5
    _marker(None, state="working", ts=at + 1)
    assert start_guard._hooked_since(WIN, at) is True


def test_the_task_survives_the_dying_clis_last_hook(monkeypatch):
    """The whole sequence: a first launch with a task stops on the settings
    error dialog; the guard closes it and relaunches; the closed CLI's
    SessionEnd lands after the relaunch was noted. The task is still kept,
    and the relaunch is still the guard's."""
    from backend.web.core import agent_io

    title = "w"
    name = start_guard._tmux_name(title)
    assert name == WIN
    monkeypatch.setattr(start_guard, "_pane_live", lambda t: True)
    monkeypatch.setattr(
        agent_io, "capture_screen", lambda n, back=120: (CLAUDE_SETTINGS_DIALOG, None)
    )

    class Inst:
        Program = "claude"

    start_guard.note_seed(title, "Fix the login bug")
    start_guard.note_launch(name, now=time.time() - 3)
    assert start_guard.observe(None, title, Inst(), "clarify") is True
    assert start_guard.row_state(title)["state"] == "retrying"
    # The retry: a new launch is noted, then the old CLI's SessionEnd fires.
    start_guard.note_launch(name, now=time.time() - 1)
    _marker("SessionEnd")
    assert start_guard.observe(None, title, Inst(), "clarify") is True
    assert start_guard.pending_seed(title) == "Fix the login bug"
    # Its first real turn ends the wait and uses the task up.
    _marker("UserPromptSubmit", state="working")
    assert start_guard.observe(None, title, Inst(), "working") is False
    assert start_guard.pending_seed(title) == ""


# --------------------------------------------------------------------------- #
# The pieces together
# --------------------------------------------------------------------------- #
def test_the_error_printed_twice_is_still_read_as_the_end_of_the_screen():
    # A resume chain runs the CLI twice before it gives up: the screen the
    # guard reads holds the error twice, then the chain's one line.
    screen = CLAUDE_POLICY_EIO * 2 + launch_script.NO_FRESH_NOTE + "\n"
    failure = providers.get("claude").start_failure(screen)
    assert failure is not None and failure.errno == "EIO"
    assert start_check.found("claude", CLAUDE_POLICY_EIO * 2) is True
    # Still not when it is followed by a screenful of something else.
    buried = CLAUDE_POLICY_EIO * 2 + "\n".join("line %d" % i for i in range(8))
    assert providers.get("claude").start_failure(buried) is None


from tests.unit.test_start_guard import (  # noqa: E402,F401
    FakeInst,
    FakeProvider,
    launch,
)


class _Provider(FakeProvider):
    """A provider that declares start failures and can repair its pointer."""

    name = "claude"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.repaired = []

    def start_failure_patterns(self):
        return claude_mod.CLAUDE_START_FAILURES

    def repair_resume_thread(self, session_name, workdir):
        self.repaired.append((session_name, workdir))
        return ""

    def launcher_spec(self):
        spec = super().launcher_spec()
        spec.start_check = True
        return spec


def test_a_resume_relaunch_exports_the_check_and_repairs_the_pointer(
    monkeypatch, tmp_path, launch
):
    from backend.web.core import agent_sessions

    prov = _Provider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    name, err = agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "r1")
    assert err is None
    assert prov.ctxs[-1].resume is True
    assert prov.repaired == [(name, str(tmp_path))]
    new_session = next(c for c in launch if c[1] == "new-session")
    wrapped = new_session[-1]
    check = terminal._start_check_path(name)
    assert wrapped == "WRAP<export %s=%s; claude --continue>" % (start_check.ENV, check)
    assert check.is_file()


def test_a_fresh_relaunch_has_no_chain_and_exports_nothing(
    monkeypatch, tmp_path, launch
):
    from backend.web.core import agent_sessions

    prov = _Provider(cmd="claude 'the task'")
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    start_guard.note_seed("r2", "the task")
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "r2")
    assert prov.ctxs[-1].resume is False and prov.repaired == []
    new_session = next(c for c in launch if c[1] == "new-session")
    assert new_session[-1] == "WRAP<claude 'the task'>"


def test_a_launcher_written_before_the_check_is_rewritten(
    monkeypatch, tmp_path, launch
):
    from backend.session import provisioned
    from backend.web.core import agent_sessions

    prov = _Provider()
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda p: prov)
    rewritten = []
    monkeypatch.setattr(
        agent_sessions._server(),
        "_rewrite_provisioned_launcher",
        lambda inst, wt, title="": rewritten.append(title),
    )
    old = 'claude --continue || { echo "[mindflock] resume failed twice"; claude; }\n'
    (tmp_path / provisioned.LAUNCHER_BASENAME).write_text(old)
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "r3")
    assert rewritten == ["r3"]
    # One that already asks is left alone.
    rewritten.clear()
    (tmp_path / provisioned.LAUNCHER_BASENAME).write_text(
        old + '# "$%s"\n' % start_check.ENV
    )
    for c in list(launch):
        launch.remove(c)
    agent_sessions._ensure_agent_session(FakeInst(str(tmp_path)), "r3")
    assert rewritten == []
