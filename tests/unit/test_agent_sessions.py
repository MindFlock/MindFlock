"""tmux session plumbing for a session's two panes (agent CLI + shell):
``backend.web.core.agent_sessions``.

Every ``tmux`` invocation is routed through ``proc.run_capped``, which is
replaced here with a scripted recorder so the branches (attach-existing,
create, the duplicate-session race, kill/teardown, typed input) are exercised
with zero real processes. The agent-launch branch mocks the provider and the
exit-marker / launcher plumbing it consults.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from backend.web import server
from backend.web.core import agent_sessions
from backend.web.core import proc
from tests._timing import wait_until
from tests import short_tmp


class FakeProc:
    """Minimal ``subprocess.CompletedProcess`` stand-in."""

    def __init__(self, returncode: int = 0, stderr: bytes = b""):
        self.returncode = returncode
        self.stderr = stderr


class Recorder:
    """Records every ``_run_capped`` argv and answers via a handler keyed on the
    tmux subcommand. ``responses`` maps a subcommand (``has-session``,
    ``new-session``, …) to a FakeProc or a list of FakeProcs consumed in order."""

    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or {}

    def _subcmd(self, argv):
        # argv[0] == "tmux"; argv[1] is the tmux subcommand.
        return argv[1] if len(argv) > 1 else ""

    def __call__(self, args, **kw):
        argv = list(args)
        self.calls.append(argv)
        resp = self.responses.get(self._subcmd(argv), FakeProc(0))
        if isinstance(resp, list):
            return resp.pop(0) if resp else FakeProc(0)
        return resp

    def argvs(self, subcmd):
        return [c for c in self.calls if self._subcmd(c) == subcmd]


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(proc, "run_capped", r)
    return r


# --------------------------------------------------------------------------- #
# name helpers
# --------------------------------------------------------------------------- #
def test_shell_tmux_name_sanitizes_and_suffixes():
    # to_mindflock_tmux_name strips whitespace + prepends the prefix; _sh suffix.
    assert agent_sessions._shell_tmux_name("My Title") == "mindflock_MyTitle_sh"


def test_shell_tmux_name_dots_become_underscores():
    assert agent_sessions._shell_tmux_name("a.b") == "mindflock_a_b_sh"


# --------------------------------------------------------------------------- #
# _live_session_name
# --------------------------------------------------------------------------- #
def test_live_session_name_present(rec):
    rec.responses = {"has-session": FakeProc(0)}
    assert agent_sessions._live_session_name("mindflock_x") == "mindflock_x"
    # has-session is asked with the -t= form.
    assert rec.calls[0][:2] == ["tmux", "has-session"]
    assert "-t=mindflock_x" in rec.calls[0]


def test_live_session_name_absent(rec):
    rec.responses = {"has-session": FakeProc(1)}
    assert agent_sessions._live_session_name("mindflock_x") is None


# --------------------------------------------------------------------------- #
# _ensure_shell_session
# --------------------------------------------------------------------------- #
def test_ensure_shell_attaches_existing_without_creating(rec):
    rec.responses = {"has-session": FakeProc(0)}
    name, err = agent_sessions._ensure_shell_session("Title", "/wt")
    assert (name, err) == ("mindflock_Title_sh", None)
    assert rec.argvs("new-session") == []  # never created


def test_ensure_shell_creates_and_sets_options(rec, monkeypatch):
    applied = []
    monkeypatch.setattr(agent_sessions, "apply_scroll_speed", lambda: applied.append(1))
    # Not live, create succeeds.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    name, err = agent_sessions._ensure_shell_session("Title", "/wt")
    assert (name, err) == ("mindflock_Title_sh", None)
    new = rec.argvs("new-session")[0]
    assert new[:3] == ["tmux", "new-session", "-d"]
    assert "-c" in new and "/wt" in new
    # Options tuned: set-option is ["tmux","set-option","-t",name,opt,val].
    opts = {(c[-2], c[-1]) for c in rec.argvs("set-option")}
    assert ("mouse", "on") in opts
    # 20,000 lines unless general.shell_history_lines says otherwise (it was
    # a fixed 100,000: tmux holds the history in its server's memory).
    assert ("history-limit", "20000") in opts
    assert ("window-size", "latest") in opts
    assert ("alternate-screen", "off") in opts
    assert applied == [1]  # scroll speed re-asserted


def test_shell_history_lines_follows_the_setting_within_bounds(monkeypatch):
    from backend.config import settings as _settings

    general = type("G", (), {"shell_history_lines": None})()
    monkeypatch.setattr(
        _settings, "load_settings", lambda: type("S", (), {"general": general})()
    )
    assert agent_sessions.shell_history_lines() == 20000
    general.shell_history_lines = 50000
    assert agent_sessions.shell_history_lines() == 50000
    general.shell_history_lines = 5
    assert agent_sessions.shell_history_lines() == 1000
    general.shell_history_lines = 10**9
    assert agent_sessions.shell_history_lines() == 200000

    def boom():
        raise RuntimeError("settings unreadable")

    monkeypatch.setattr(_settings, "load_settings", boom)
    assert agent_sessions.shell_history_lines() == 20000


def test_shell_history_lines_round_trips_through_settings():
    from backend.config.settings import GeneralSettings

    assert "shell_history_lines" not in GeneralSettings().to_dict()
    g = GeneralSettings.from_dict({"shell_history_lines": 30000})
    assert g.shell_history_lines == 30000
    assert g.to_dict()["shell_history_lines"] == 30000
    assert (
        GeneralSettings.from_dict({"shell_history_lines": "x"}).shell_history_lines
        is None
    )


def test_ensure_shell_create_race_treated_as_success(rec):
    # new-session fails ("duplicate session"), but a follow-up has-session shows
    # it now exists (the websocket + commit both raced to create it).
    rec.responses = {
        "has-session": [FakeProc(1), FakeProc(0)],
        "new-session": FakeProc(1, stderr=b"duplicate session"),
    }
    name, err = agent_sessions._ensure_shell_session("Title", "/wt")
    assert (name, err) == ("mindflock_Title_sh", None)


def test_ensure_shell_create_failure_returns_stderr(rec):
    rec.responses = {
        "has-session": [FakeProc(1), FakeProc(1)],
        "new-session": FakeProc(1, stderr=b"  no server running  "),
    }
    name, err = agent_sessions._ensure_shell_session("Title", "/wt")
    assert name == "mindflock_Title_sh"
    assert err == "no server running"  # decoded + stripped


# --------------------------------------------------------------------------- #
# _send_to_shell / _send_to_agent
# --------------------------------------------------------------------------- #
def test_send_to_shell_types_then_enter(rec):
    agent_sessions._send_to_shell("sh1", "ls -la")
    sends = rec.argvs("send-keys")
    assert len(sends) == 2
    assert sends[0][-2:] == ["-l", "ls -la"]  # literal text
    assert sends[1][-1] == "Enter"  # then a separate Enter


def test_send_to_agent_empty_name_is_false(rec):
    assert agent_sessions._send_to_agent("", "hi") is False
    assert rec.calls == []  # short-circuits before touching tmux


def test_send_to_agent_missing_session_is_false(rec):
    rec.responses = {"has-session": FakeProc(1)}
    assert agent_sessions._send_to_agent("s", "hi") is False


def test_send_to_agent_type_failure_is_false(rec):
    rec.responses = {"has-session": FakeProc(0), "send-keys": FakeProc(1)}
    assert agent_sessions._send_to_agent("s", "hi") is False


def test_send_to_agent_submit_sends_enter_after_pause(rec, monkeypatch):
    slept = []
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: slept.append(s))
    rec.responses = {"has-session": FakeProc(0), "send-keys": FakeProc(0)}
    assert agent_sessions._send_to_agent("s", "hi", submit=True) is True
    sends = rec.argvs("send-keys")
    assert sends[0][-3:] == ["-l", "--", "hi"]
    assert sends[-1][-1] == "Enter"
    assert slept == [0.15]  # ended the paste burst before Enter


def test_send_to_agent_enter_only_presses_enter(rec, monkeypatch):
    """An empty text is an Enter-only send (the voice "over", /send
    {"enter": true}): nothing is typed, Enter is pressed. A bare `tmux` for
    the empty text failed and made every "over" a 502 with nothing pressed."""
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: None)
    rec.responses = {"has-session": FakeProc(0), "send-keys": FakeProc(0)}
    assert agent_sessions._send_to_agent("s", "", submit=True) is True
    assert all(argv != ["tmux"] for argv in rec.calls)
    sends = rec.argvs("send-keys")
    assert sends == [["tmux", "send-keys", "-t", "=s:", "Enter"]]


def test_multi_line_text_goes_in_as_one_bracketed_paste(rec, monkeypatch):
    """``send-keys -l`` sends each LF as a raw byte, and a prompt_toolkit CLI
    (aider, …) submits on it: a held initial prompt decorated with the red-zone
    note reached aider as four separate turns. A multi-line text is loaded
    into a one-shot buffer and pasted with ``-p`` (bracketed), then ONE Enter."""
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: None)
    seen = {}

    class Loader:
        def __call__(self, args, **kw):
            argv = list(args)
            if argv[1] == "load-buffer":
                with open(argv[-1], encoding="utf-8") as fh:
                    seen["content"] = fh.read()
            return rec(args, **kw)

    monkeypatch.setattr(proc, "run_capped", Loader())
    text = "Fix the bug\n\n---\n\nRed zones: `a/`"
    assert agent_sessions._send_to_agent("s", text, submit=True) is True
    assert seen["content"] == text
    (load,) = rec.argvs("load-buffer")
    (paste,) = rec.argvs("paste-buffer")
    buf = load[load.index("-b") + 1]
    assert paste[paste.index("-b") + 1] == buf
    assert "-p" in paste and "-d" in paste and paste[-2:] == ["-t", "=s:"]
    sends = rec.argvs("send-keys")
    # No literal typing of the text — only the submitting Enter.
    assert sends == [["tmux", "send-keys", "-t", "=s:", "Enter"]]
    assert not os.path.exists(load[-1])  # the temp file is cleaned up


def test_multi_line_paste_failure_is_false_and_sends_no_enter(rec, monkeypatch):
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: None)
    rec.responses = {"has-session": FakeProc(0), "paste-buffer": FakeProc(1)}
    assert agent_sessions._send_to_agent("s", "a\nb", submit=True) is False
    assert rec.argvs("send-keys") == []
    assert rec.argvs("delete-buffer")  # the one-shot buffer is dropped


def test_send_to_agent_no_submit_skips_enter(rec, monkeypatch):
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: None)
    rec.responses = {"has-session": FakeProc(0), "send-keys": FakeProc(0)}
    assert agent_sessions._send_to_agent("s", "hi", submit=False) is True
    sends = rec.argvs("send-keys")
    assert len(sends) == 1  # only the literal text; no Enter
    assert sends[0][-3:] == ["-l", "--", "hi"]


def test_concurrent_typers_never_interleave_text_and_enter(rec, monkeypatch):
    """Two automatic typers (queue drain + delivery "now") on one session:
    the second's text must not land inside the first's text-to-Enter pause,
    or the CLI submits "<prompt><message>" as one turn."""
    import threading

    real_sleep = agent_sessions.time.sleep
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: real_sleep(0.05))
    rec.responses = {"has-session": FakeProc(0), "send-keys": FakeProc(0)}
    first = threading.Thread(target=agent_sessions._send_to_agent, args=("s", "a"))
    first.start()
    real_sleep(0.01)  # inside the first typer's pause
    agent_sessions._send_to_agent("s", "b")
    first.join()
    tail = [argv[-1] for argv in rec.argvs("send-keys")]
    assert tail == ["a", "Enter", "b", "Enter"]


# --------------------------------------------------------------------------- #
# kill helpers
# --------------------------------------------------------------------------- #
def test_kill_named_session(rec):
    """EXACT match (``-t=name``): tmux resolves a missing name as a unique
    prefix, so closing ``x`` whose agent was already dead killed the live
    ``x-w1`` beside it."""
    agent_sessions._kill_named_session("mindflock_x")
    kills = rec.argvs("kill-session")
    assert kills == [["tmux", "kill-session", "-t=mindflock_x"]]


def test_kill_shell_session_targets_sh_name(rec):
    agent_sessions._kill_shell_session("Title")
    assert rec.argvs("kill-session")[0][-1] == "-t=mindflock_Title_sh"


def test_kill_agent_session_targets_agent_name(rec):
    agent_sessions._kill_agent_session("Title")
    assert rec.argvs("kill-session")[0][-1] == "-t=mindflock_Title"


class _PrefixTmux:
    """A tmux stand-in that resolves ``-t`` the way tmux 3.x does (verified
    read-only against the real one): ``=name`` / ``-t=name`` / ``=name:`` only
    exactly; a bare name exactly, else as a UNIQUE prefix."""

    def __init__(self, *names):
        self.sessions = set(names)
        self.typed = []

    def _resolve(self, t):
        if t.startswith("="):
            name = t[1:].split(":", 1)[0]
            return name if name in self.sessions else None
        name = t.split(":", 1)[0]
        if name in self.sessions:
            return name
        hits = [s for s in self.sessions if s.startswith(name)]
        return hits[0] if len(hits) == 1 else None

    def __call__(self, args, **kw):
        argv = list(args)
        if any(a.startswith("-t=") for a in argv):
            target = next(a for a in argv if a.startswith("-t="))[2:]
        else:
            target = argv[argv.index("-t") + 1]
        hit = self._resolve(target)
        if hit is None:
            return FakeProc(1, stderr=b"can't find session: x\n")
        if argv[1] == "kill-session":
            self.sessions.discard(hit)
        elif argv[1] == "send-keys":
            self.typed.append(hit)
        return FakeProc(0)


def test_kill_of_a_dead_session_spares_its_prefix_sibling(monkeypatch):
    """``orch``'s agent is dead (its tmux gone); ``orch-w1`` is live. Closing
    / deleting / profile-swapping ``orch`` kills ITS session — with the bare
    ``-t mindflock_orch`` tmux resolved that to ``mindflock_orch-w1``."""
    fake = _PrefixTmux("mindflock_orch-w1")
    monkeypatch.setattr(proc, "run_capped", fake)
    agent_sessions._kill_agent_session("orch")
    agent_sessions._kill_named_session("mindflock_orch")
    assert fake.sessions == {"mindflock_orch-w1"}
    assert agent_sessions.session_probe("mindflock_orch") == "gone"
    assert agent_sessions._send_escape_to_agent("mindflock_orch") is False
    assert fake.typed == []
    # …and the stand-in really does reproduce the bug for the bare form.
    fake(["tmux", "kill-session", "-t", "mindflock_orch"])
    assert fake.sessions == set()


# --- session_probe: a failed probe is not a missing session -------------------
@pytest.mark.parametrize(
    "rc,stderr,want",
    [
        (0, b"", "live"),
        (1, b"can't find session: mindflock_x\n", "gone"),
        (1, b"no server running on /tmp/tmux-1000/default\n", "gone"),
        (
            1,
            b"error connecting to /tmp/tmux-1000/default (No such file or directory)\n",
            "gone",
        ),
        (1, b"", "gone"),  # a test double's bare exit 1
        (124, b"timed out after 10s: tmux has-session -t=mindflock_x", "unknown"),
        (1, b"server exited unexpectedly\n", "unknown"),
        (1, b"lost server\n", "unknown"),
    ],
)
def test_session_probe_tells_gone_from_no_answer(monkeypatch, rc, stderr, want):
    seen = []

    def run(args, **kw):
        seen.append(list(args))
        return subprocess.CompletedProcess(args, rc, b"", stderr)

    monkeypatch.setattr(proc, "run_capped", run)
    assert agent_sessions.session_probe("mindflock_x") == want
    assert seen == [["tmux", "has-session", "-t=mindflock_x"]]


def test_session_probe_exception_is_unknown(monkeypatch):
    def boom(*a, **k):
        raise OSError("fork failed")

    monkeypatch.setattr(proc, "run_capped", boom)
    assert agent_sessions.session_probe("mindflock_x") == "unknown"


# --------------------------------------------------------------------------- #
# _ensure_agent_session
# --------------------------------------------------------------------------- #
class FakeInst:
    def __init__(
        self,
        wt="/wt",
        program="claude",
        in_place=False,
        launch_args=(),
        provisioned=True,
    ):
        self._wt = wt
        self.Program = program
        self.InPlace = in_place
        self.LaunchArgs = launch_args
        self.Provisioned = provisioned

    def GetWorktreePath(self):
        return self._wt


class FakeProvider:
    def __init__(self, natural=False, cmd="claude --continue"):
        self._natural = natural
        self._cmd = cmd
        self.hooks_installed = []

    def is_natural_exit(self, code):
        return self._natural

    def build_launch_command(self, ctx):
        self.last_ctx = ctx
        return self._cmd

    def install_activity_hooks(self, wt, name):
        self.hooks_installed.append((wt, name))


def _wire_agent(monkeypatch, provider, *, marker=None, isfile=False):
    monkeypatch.setattr(agent_sessions.providers, "resolve", lambda prog: provider)
    monkeypatch.setattr(agent_sessions, "_read_exit_marker", lambda name: marker)
    monkeypatch.setattr(agent_sessions, "_clear_exit_marker", lambda name: None)
    monkeypatch.setattr(
        agent_sessions, "_wrap_launch_cmd", lambda cmd, name: "WRAP<%s>" % cmd
    )
    monkeypatch.setattr(agent_sessions, "apply_scroll_speed", lambda: None)
    monkeypatch.setattr(agent_sessions.os.path, "isfile", lambda p: isfile)
    monkeypatch.setattr(agent_sessions.os.path, "isdir", lambda p: True)


def test_ensure_agent_attaches_existing(rec, monkeypatch):
    rec.responses = {"has-session": FakeProc(0)}
    prov = FakeProvider()
    _wire_agent(monkeypatch, prov)
    name, err = agent_sessions._ensure_agent_session(FakeInst(), "Title")
    assert (name, err) == ("mindflock_Title", None)
    assert rec.argvs("new-session") == []
    assert prov.hooks_installed == []  # never reached launch


def test_ensure_agent_missing_workspace(rec, monkeypatch):
    rec.responses = {"has-session": FakeProc(1)}
    _wire_agent(monkeypatch, FakeProvider())
    monkeypatch.setattr(agent_sessions.os.path, "isdir", lambda p: False)
    name, err = agent_sessions._ensure_agent_session(FakeInst(wt=""), "Title")
    assert name == "mindflock_Title"
    assert err == "workspace no longer exists"


def test_ensure_agent_fresh_start_clears_thread_marker(rec, monkeypatch):
    # Natural exit -> fresh start -> the recorded thread id is dropped so a later
    # crash-resume can't target a conversation this run never had.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=True, cmd="claude")
    _wire_agent(monkeypatch, prov, marker=0, isfile=False)
    cleared = []
    from backend.providers import thread_markers

    monkeypatch.setattr(thread_markers, "clear", lambda name: cleared.append(name))

    name, err = agent_sessions._ensure_agent_session(FakeInst(), "Title")
    assert (name, err) == ("mindflock_Title", None)
    assert cleared == ["mindflock_Title"]
    # build_launch_command saw resume=False (natural exit).
    assert prov.last_ctx.resume is False
    # The wrapped command is what tmux new-session runs (sh -c <wrapped>).
    new = rec.argvs("new-session")[0]
    assert new[-1] == "WRAP<claude>"
    assert prov.hooks_installed == [("/wt", "mindflock_Title")]


def test_ensure_agent_resume_keeps_thread_marker(rec, monkeypatch):
    # Unnatural death (marker 137) -> resume -> thread marker is NOT cleared.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False, cmd="claude --continue")
    _wire_agent(monkeypatch, prov, marker=137, isfile=False)
    cleared = []
    from backend.providers import thread_markers

    monkeypatch.setattr(thread_markers, "clear", lambda name: cleared.append(name))

    agent_sessions._ensure_agent_session(FakeInst(), "Title")
    assert cleared == []  # resume keeps the id
    assert prov.last_ctx.resume is True


def test_ensure_agent_uses_launcher_when_present(rec, monkeypatch):
    # A provisioned worktree with a launcher script: re-run it verbatim (it
    # handles --continue), don't ask the provider to build a command.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False)
    _wire_agent(monkeypatch, prov, marker=None, isfile=True)
    # Only the launcher's own join (other path math — realpath — still works).
    real_join = os.path.join
    monkeypatch.setattr(
        agent_sessions.os.path,
        "join",
        lambda *a: (
            "/wt/.mindflock_launch.sh"
            if a and a[-1] == agent_sessions.provisioning.LAUNCHER_BASENAME
            else real_join(*a)
        ),
    )

    agent_sessions._ensure_agent_session(FakeInst(in_place=False), "Title")
    new = rec.argvs("new-session")[0]
    assert new[-1] == "WRAP</wt/.mindflock_launch.sh>"
    assert not hasattr(prov, "last_ctx")  # provider command path not taken


def test_ensure_agent_ignores_a_launcher_of_a_session_that_is_not_provisioned(
    rec, monkeypatch
):
    # A plain session has no launcher: a `.mindflock_launch.sh` in its tree
    # (committed, or brought by a pull) is not run; the provider's command is.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False)
    _wire_agent(monkeypatch, prov, marker=None, isfile=True)
    agent_sessions._ensure_agent_session(FakeInst(provisioned=False), "Title")
    assert rec.argvs("new-session")[0][-1] == "WRAP<claude --continue>"


def test_ensure_agent_inplace_ignores_launcher(rec, monkeypatch):
    # In-place sessions borrow a worktree and must never reuse its owner's
    # launcher — they always build a fresh provider command.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False, cmd="claude")
    _wire_agent(monkeypatch, prov, marker=None, isfile=True)
    agent_sessions._ensure_agent_session(FakeInst(in_place=True), "Title")
    assert prov.last_ctx.in_place is True  # provider path taken despite launcher


def test_ensure_agent_none_command_falls_back_to_bare_program(rec, monkeypatch):
    # A custom program whose provider returns None -> run the bare program.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False, cmd=None)
    _wire_agent(monkeypatch, prov, marker=None, isfile=False)
    agent_sessions._ensure_agent_session(
        FakeInst(program="mytool", in_place=True), "Title"
    )
    new = rec.argvs("new-session")[0]
    assert new[-1] == "WRAP<mytool>"  # bare Program was wrapped


def test_ensure_agent_hook_install_failure_is_swallowed(rec, monkeypatch):
    # install_activity_hooks is best-effort; a raise must not abort the launch.
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    prov = FakeProvider(natural=False, cmd="claude")

    def boom(wt, name):
        raise RuntimeError("hooks broken")

    prov.install_activity_hooks = boom
    _wire_agent(monkeypatch, prov, marker=137, isfile=False)
    name, err = agent_sessions._ensure_agent_session(FakeInst(in_place=True), "Title")
    assert (name, err) == ("mindflock_Title", None)  # launch still succeeded


def test_ensure_agent_create_race_treated_as_success(rec, monkeypatch):
    rec.responses = {
        "has-session": [FakeProc(1), FakeProc(0)],
        "new-session": FakeProc(1, stderr=b"duplicate session"),
    }
    prov = FakeProvider(natural=True, cmd="claude")
    _wire_agent(monkeypatch, prov, marker=0, isfile=False)
    from backend.providers import thread_markers

    monkeypatch.setattr(thread_markers, "clear", lambda name: None)
    name, err = agent_sessions._ensure_agent_session(FakeInst(), "Title")
    assert (name, err) == ("mindflock_Title", None)


def test_ensure_agent_create_failure_returns_stderr(rec, monkeypatch):
    rec.responses = {
        "has-session": [FakeProc(1), FakeProc(1)],
        "new-session": FakeProc(1, stderr=b"boom"),
    }
    prov = FakeProvider(natural=True, cmd="claude")
    _wire_agent(monkeypatch, prov, marker=0, isfile=False)
    from backend.providers import thread_markers

    monkeypatch.setattr(thread_markers, "clear", lambda name: None)
    name, err = agent_sessions._ensure_agent_session(FakeInst(), "Title")
    assert (name, err) == ("mindflock_Title", "boom")


# --- a trailing ';' survives tmux --------------------------------------------
def test_literal_keys_argv_sends_trailing_semicolons_as_hex():
    """tmux reads an argument ending in ``;`` as a separator and drops it, so
    trailing semicolons go as ``-H 3b`` after the literal text."""
    assert agent_sessions.literal_keys_argv("s", "fix it") == [
        "tmux",
        "send-keys",
        "-t",
        "=s:",
        "-l",
        "--",
        "fix it",
    ]
    assert agent_sessions.literal_keys_argv("s", "a; b;;") == [
        "tmux",
        "send-keys",
        "-t",
        "=s:",
        "-l",
        "--",
        "a; b",
        ";",
        "send-keys",
        "-t",
        "=s:",
        "-H",
        "3b",
        "3b",
    ]
    assert agent_sessions.literal_keys_argv("s", ";") == [
        "tmux",
        "send-keys",
        "-t",
        "=s:",
        "-H",
        "3b",
    ]


@pytest.mark.skipif(not __import__("shutil").which("tmux"), reason="no tmux")
def test_literal_keys_argv_round_trips_through_real_tmux(tmp_path):
    """On a scratch tmux server (its own -S socket, never the user's), the
    text arrives with its trailing semicolons."""
    import subprocess

    import tempfile

    # A short dir under /tmp: macOS's pytest tmp_path (/private/var/folders/…)
    # is longer than a unix socket path may be, and tmux refuses to start.
    short = short_tmp.mkdtemp("mft")
    sock = os.path.join(short, "t.sock")
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    base = ["tmux", "-S", sock]
    subprocess.run(
        base + ["new-session", "-d", "-s", "t", "-x", "80", "-y", "5", "cat"],
        check=True,
        env=env,
    )

    def tmux_out(*args):
        return subprocess.run(
            base + list(args), capture_output=True, text=True, env=env
        ).stdout

    try:
        # Once cat runs in the pane (not after a nap that hopes it does).
        assert wait_until(
            lambda: tmux_out("display", "-p", "-t", "t", "#{pane_current_command}")
            .strip()
            .endswith("cat")
        )
        argv = agent_sessions.literal_keys_argv("t", "echo a; b;")
        subprocess.run(base + argv[1:], check=True, env=env)
        wait_until(lambda: "b;" in tmux_out("capture-pane", "-p", "-t", "t"))
        assert "echo a; b;" in tmux_out("capture-pane", "-p", "-t", "t")
    finally:
        subprocess.run(base + ["kill-server"], env=env)
        __import__("shutil").rmtree(short, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Second read of 580, M2: a relaunch records the account its agent runs as
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "env, want",
    [
        ({"MINDFLOCK_PROFILE_ID": "work", "CLAUDE_CONFIG_DIR": "/a/w"}, "id:work"),
        ({}, "id:"),
    ],
)
def test_ensure_agent_records_the_launch_account(rec, monkeypatch, env, want):
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    _wire_agent(monkeypatch, FakeProvider(natural=True, cmd="claude"), marker=0)
    monkeypatch.setattr(
        agent_sessions.providers.launch_script,
        "profile_overlay",
        lambda prog, pid, model: (dict(env), ()),
    )
    agent_sessions._ensure_agent_session(FakeInst(), "Title")
    opts = {(c[-2], c[-1]) for c in rec.argvs("set-option")}
    assert ("@mindflock-profile", want) in opts
    rec_cmd = [c for c in rec.argvs("set-option") if c[-2] == "@mindflock-profile"][0]
    assert rec_cmd[2:4] == ["-t", "=mindflock_Title:"]
