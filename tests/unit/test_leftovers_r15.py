"""The lead's follow-up to judge 14 (W2): a shell at its prompt, with nothing
the person started, never raises "End them and delete". Real shells on a
scratch tmux server (the short temp root, tests/short_tmp.py; ``$TMUX`` unset): plain zsh, zsh with
prompt helpers started the ways gitstatusd, zsh-async, a precmd hook and
an rc-file agent start theirs, plain bash and bash with helpers; fish when
it is installed. Each at its prompt → Delete goes straight through, the
helpers end with their shell and a Close lists none of them; each with
``sleep 600 &``, with vim open, with a foreground build → the card names
exactly that.

The rule (``session_reap.jobs_of``) has no list of names: a person's
program is a job — a process group other than the shell's own — that is
the terminal's foreground group or holds the terminal.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
import uuid

import pytest

from tests.unit.test_finished_tidy import env  # noqa: F401
from tests.unit.test_leftovers_r14 import scratch_tmux  # noqa: F401

pytestmark = pytest.mark.skipif(
    not shutil.which("tmux") or sys.platform == "win32", reason="needs tmux"
)

PY = sys.executable
#: Ends when its shell does: polls its parent (as a helper fed by its shell).
POLL = (
    "import os,sys,time\n" "p=os.getppid()\n" "while os.getppid()==p: time.sleep(0.2)\n"
)
#: An rc-file agent (ssh-agent, gpg-agent): forks into its own session.
AGENT = (
    "import os,sys,time\n"
    "if os.fork(): sys.exit(0)\n"
    "os.setsid()\n"
    "if os.fork(): sys.exit(0)\n"
    "time.sleep(600)\n"
)


def _pids(mark):
    out = subprocess.run(
        ["ps", "-axo", "pid=,command="], capture_output=True, text=True
    ).stdout
    return [
        int(ln.split(None, 1)[0])
        for ln in out.splitlines()
        if mark in ln and "ps -axo" not in ln
    ]


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _script(d, name, text):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write(text)
    return p


def _zsh(d, tag, helpers):
    home = os.path.join(d, "zdot")
    os.makedirs(home)
    rc = "PROMPT='%# '\nunsetopt beep\n"
    if helpers:
        poll = _script(d, "poll.py", POLL)
        agent = _script(d, "agent.py", AGENT)
        rc += (
            # an agent an rc file starts (ssh-agent, gpg-agent); first, so it
            # holds no end of the pipe below (a real one closes its fds)
            "%(py)s %(agent)s agent-%(t)s </dev/null >/dev/null 2>&1\n"
            # gitstatusd's way: a daemon fed by a pipe from the shell
            "exec {GS}> >(exec %(py)s -c 'import sys; sys.stdin.read()' gs-%(t)s "
            ">/dev/null 2>&1)\n"
            # zsh-async's way: a worker disowned, its ends off the terminal
            "%(py)s %(poll)s async-%(t)s </dev/null >/dev/null 2>&1 &!\n"
            # a precmd hook on the first prompt, job control off
            "_h() { setopt local_options no_monitor; "
            "%(py)s %(poll)s precmd-%(t)s </dev/null >/dev/null 2>&1 &!; "
            "precmd_functions=(${precmd_functions:#_h}) }\n"
            "precmd_functions+=(_h)\n"
        ) % {"py": PY, "poll": poll, "agent": agent, "t": tag}
    _script(home, ".zshrc", rc)
    return "env ZDOTDIR=%s zsh -i" % home, (
        ["gs-", "async-", "precmd-", "agent-"] if helpers else []
    )


def _bash(d, tag, helpers):
    rc = "PS1='$ '\n"
    if helpers:
        poll = _script(d, "poll.py", POLL)
        agent = _script(d, "agent.py", AGENT)
        rc += (
            "%(py)s %(poll)s rcjob-%(t)s </dev/null >/dev/null 2>&1 & disown\n"
            'PROMPT_COMMAND=\'[ -z "$H" ] && { H=1; %(py)s %(poll)s '
            "pc-%(t)s </dev/null >/dev/null 2>&1 & disown; }'\n"
            "%(py)s %(agent)s agent-%(t)s </dev/null >/dev/null 2>&1\n"
        ) % {"py": PY, "poll": poll, "agent": agent, "t": tag}
    rc_path = _script(d, "bashrc", rc)
    return "bash --noprofile --rcfile %s -i" % rc_path, (
        ["rcjob-", "pc-", "agent-"] if helpers else []
    )


def _fish(d, tag, helpers):
    return "fish --no-config", []


SHELLS = {
    "zsh": lambda d, t: _zsh(d, t, False),
    "zsh-helpers": lambda d, t: _zsh(d, t, True),
    "bash": lambda d, t: _bash(d, t, False),
    "bash-helpers": lambda d, t: _bash(d, t, True),
    "fish": lambda d, t: _fish(d, t, False),
}


@pytest.fixture
def shell_tab(scratch_tmux, tmp_path, request):
    """``(name, helper pids, type)`` of a Shell tab at its prompt."""
    kind = request.param
    if kind == "fish" and not shutil.which("fish"):
        pytest.skip("fish is not installed on this machine")
    if kind.startswith("zsh") and not shutil.which("zsh"):
        pytest.skip("zsh is not installed on this machine")
    t = scratch_tmux
    tag = uuid.uuid4().hex[:6]
    d = str(tmp_path)
    cmd, marks = SHELLS[kind](d, tag)
    name = "mfr15_" + kind.replace("-", "_")
    t["tmux"]("new-session", "-d", "-s", name, "-x", "100", "-y", "30", cmd)
    prompt = (
        "%" if kind.startswith("zsh") else ("$" if kind.startswith("bash") else ">")
    )
    helpers = {}
    deadline = time.time() + 15
    while time.time() < deadline:
        screen = t["tmux"](
            "capture-pane", "-p", "-t", "=" + name + ":", check=False
        ).stdout
        helpers = {m: _pids(m + tag) for m in marks}
        if prompt in screen and all(helpers.values()):
            break
        time.sleep(0.2)
    assert all(helpers.values()), helpers
    time.sleep(0.5)  # the first prompt's hooks have run
    pids = {m: v[0] for m, v in helpers.items()}
    t["started"].extend(pids.values())

    def typed(keys):
        t["tmux"]("send-keys", "-t", "=" + name + ":", keys, "Enter")

    return {"name": name, "helpers": pids, "typed": typed, "t": t, "d": d}


def _programs(name, want=None, timeout=10.0):
    from backend.web.core import session_reap

    deadline = time.time() + timeout
    got = session_reap.shell_programs(name)
    while want is not None and time.time() < deadline:
        names = sorted({r["command"] for r in got["running"] if r["leader"]})
        if names == want:
            break
        time.sleep(0.3)
        got = session_reap.shell_programs(name)
    return got


def _busy(name):
    from backend.web.core import session_end

    srv = type("S", (), {"_shell_tmux_name": staticmethod(lambda t: name)})()
    old = session_end._server
    session_end._server = lambda: srv
    try:
        b = session_end.shell_busy("s")
    finally:
        session_end._server = old
    return None if b is None else b.to_json()


ALL = ["zsh", "zsh-helpers", "bash", "bash-helpers", "fish"]


class _Srv:
    def __init__(self, t, name):
        self.t, self.name, self.kills = t, name, []

    def _kill_shell_session(self, title):
        self.kills.append(title)
        self.t["tmux"]("kill-session", "-t", "=" + self.name, check=False)


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_at_its_prompt_a_delete_goes_straight_through(shell_tab, env):
    from backend.web.core import session_teardown as st

    name = shell_tab["name"]
    assert _programs(name)["running"] == []
    assert _busy(name) is None
    rec = st.Teardown(
        title="s", shell_tmux=name, agent_tmux="none", wipe=True, pressed=True
    )
    srv = _Srv(shell_tab["t"], name)
    st._end_shell(rec, srv, reap=False)  # no card: it went through
    assert srv.kills == ["s"]
    # The shell's own helpers end with it (the agent an rc file started is
    # not the person's either, and, like ssh-agent, outlives its shell).
    deadline = time.time() + 10
    ends = [p for m, p in shell_tab["helpers"].items() if m != "agent-"]
    while any(_alive(p) for p in ends) and time.time() < deadline:
        time.sleep(0.2)
    assert not [p for p in ends if _alive(p)]


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_a_close_lists_none_of_the_shells_own_helpers(shell_tab, env, monkeypatch):
    from backend.web.core import session_reap, session_teardown as st

    listed = []
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, w, rows: listed.extend(rows)
    )
    name = shell_tab["name"]
    rec = st.Teardown(
        title="s", shell_tmux=name, agent_tmux="none", wipe=False, pressed=True
    )
    srv = _Srv(shell_tab["t"], name)
    st._capture_panes(rec)
    st._end_shell(rec, srv)
    assert srv.kills == ["s"]  # nothing of the person's: the tab ends
    helper_pids = set(shell_tab["helpers"].values())
    assert not [r for r in listed if r["pid"] in helper_pids], listed


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_a_background_sleep_is_named(shell_tab):
    shell_tab["typed"]("sleep 600 &")
    got = _programs(shell_tab["name"], ["sleep"])
    shell_tab["t"]["started"].extend(r["pid"] for r in got["running"])
    assert sorted({r["command"] for r in got["running"] if r["leader"]}) == ["sleep"]
    assert _busy(shell_tab["name"])["programs"] == ["sleep"]


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_vim_open_is_named(shell_tab):
    if not shutil.which("vim"):
        pytest.skip("vim is not installed")
    # Named by its program file, as every program is: vim on a Mac, vim.basic
    # on Debian and Ubuntu (vim there is a link to it); an editor either way.
    want = os.path.basename(os.path.realpath(shutil.which("vim")))
    shell_tab["typed"]("vim -u NONE -N")
    got = _programs(shell_tab["name"], [want])
    shell_tab["t"]["started"].extend(r["pid"] for r in got["running"])
    assert _busy(shell_tab["name"])["programs"] == [want]


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_a_foreground_build_is_named(shell_tab):
    if not shutil.which("make"):
        pytest.skip("make is not installed")
    mk = _script(shell_tab["d"], "Makefile", "all:\n\tsleep 600\n\techo done\n")
    shell_tab["typed"]("make -f %s" % mk)
    got = _programs(shell_tab["name"], ["make"])
    deadline = time.time() + 10  # the make shim starts the real make first
    while "sleep" not in {r["command"] for r in got["running"]}:
        assert time.time() < deadline, got
        time.sleep(0.3)
        got = _programs(shell_tab["name"])
    shell_tab["t"]["started"].extend(r["pid"] for r in got["running"])
    # The build's own children (its sleep) are part of it, not named apart.
    assert _busy(shell_tab["name"])["programs"] == ["make"]
    assert "sleep" in {r["command"] for r in got["running"]}


@pytest.mark.parametrize("shell_tab", ALL, indirect=True)
def test_a_foreground_job_off_the_terminal_is_named(shell_tab):
    """Every end redirected, yet the shell waits on it: the terminal's
    foreground group, so it is the person's."""
    shell_tab["typed"]("sleep 600 </dev/null >/dev/null 2>&1")
    got = _programs(shell_tab["name"], ["sleep"])
    shell_tab["t"]["started"].extend(r["pid"] for r in got["running"])
    assert _busy(shell_tab["name"])["programs"] == ["sleep"]
