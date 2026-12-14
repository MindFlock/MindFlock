"""An agent whose process exited or crashed reads Offline as soon as that is
known — never Idle (pass-2 judge M1, 2026-12-13).

The fleet preview's ``db-migration`` crashes a second after its launch. Its
row read Idle for minutes, folded into "+4 quiet", then turned Offline. Three
causes, each pinned here against fakes:

* the activity probe read an agent that had ENDED as ``idle``: the launch
  wrapper's exit marker (layer 0), and a pane the agent left to the
  provisioned launcher's ``exec bash -i`` (the bare-shell layer, and the CLI's
  own last "idle" hook marker above it) — now ``offline``;
* a tmux session that vanished read its previous reading (``idle``) until a
  second miss, even with the wrapper's exit marker on record — now Offline at
  the first miss;
* a crash no tick had seen live (it died between two 4 s ticks) was never
  held, so the open pane's terminal socket relaunched it, it crashed again,
  and the row cycled Idle → Offline — now the exit marker written during this
  run is enough to hold it.

And Offline's action, Restart, must work on the shell an agent quit to: the
pane is a live tmux, which a relaunch used to reattach and leave as it was.
"""

from __future__ import annotations

import os
import threading
import time
import types

import pytest

from backend.session.storage import Status
from backend.web import server
from backend.web.core import agent_state
from backend.web.core import held
from backend.web.core import revive
from backend.web.core import terminal


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    agent_state._ARGS_TABLE_CACHE.clear()
    agent_state._ACTIVITY_CACHE.clear()
    agent_state._MISSES.clear()
    agent_state._LAST_PROBE.clear()
    revive._auto_reset_for_tests()
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "markers")
    monkeypatch.setattr(revive, "died_mid_turn", lambda *a, **k: False)
    monkeypatch.setattr(revive, "_fleet_oom_kills", lambda: None)
    monkeypatch.setattr(revive, "_machine_oom_kills", lambda: 0)
    yield
    agent_state._ARGS_TABLE_CACHE.clear()
    agent_state._ACTIVITY_CACHE.clear()
    agent_state._MISSES.clear()
    agent_state._LAST_PROBE.clear()
    revive._auto_reset_for_tests()


def _table(monkeypatch, rows):
    """The shared process table: ``rows`` = [(pid, ppid, args)], or None for
    one that can't be read."""
    if rows is None:
        monkeypatch.setattr(agent_state, "_args_table", lambda: None)
        return
    children, argv = {}, {}
    for pid, ppid, args in rows:
        children.setdefault(ppid, []).append(pid)
        argv[pid] = args
    monkeypatch.setattr(agent_state, "_args_table", lambda: (children, argv))


NOW = 10_000.0
OLD = NOW - 600  # a session created ten minutes ago
LAUNCHER = (
    "sh -c rm -f /m/mindflock_x.code; /wt/.mindflock_launch.sh; echo $? > /m/x.code"
)


# --------------------------------------------------------------------------- #
# the quit-to-shell proof
# --------------------------------------------------------------------------- #
def test_an_agent_that_quit_to_the_launchers_shell_is_proven_gone(monkeypatch):
    _table(monkeypatch, [("10", "1", LAUNCHER), ("11", "10", "bash -i")])
    assert agent_state._pane_quit_to_shell("claude", "bash", "10", OLD, NOW)


@pytest.mark.parametrize(
    "child",
    [
        "node /usr/lib/node_modules/@anthropic-ai/claude-code/cli.js",  # the agent
        "claude --resume abc",
        "vim notes.md",  # a person's command in the shell: can't call it quit
        "sleep 3",  # the launcher's resume pause
    ],
)
def test_anything_but_a_shell_in_the_pane_is_no_proof(monkeypatch, child):
    _table(
        monkeypatch,
        [("10", "1", LAUNCHER), ("11", "10", "bash -i"), ("12", "11", child)],
    )
    assert not agent_state._pane_quit_to_shell("claude", "bash", "10", OLD, NOW)


def test_no_proof_while_the_launcher_starts_or_the_table_is_unreadable(monkeypatch):
    _table(monkeypatch, [("10", "1", LAUNCHER)])
    # Inside the launch grace the launcher's own bash is a bare shell too.
    young = NOW - agent_state._QUIT_TO_SHELL_GRACE_S + 1
    assert not agent_state._pane_quit_to_shell("claude", "bash", "10", young, NOW)
    assert not agent_state._pane_quit_to_shell("claude", "bash", "10", None, NOW)
    # The pane's own process missing from the table: can't tell.
    assert not agent_state._pane_quit_to_shell("claude", "bash", "99", OLD, NOW)
    _table(monkeypatch, None)  # ps failed
    assert not agent_state._pane_quit_to_shell("claude", "bash", "10", OLD, NOW)


def test_a_session_whose_program_is_a_shell_is_running_not_quit(monkeypatch):
    _table(monkeypatch, [("10", "1", "bash")])
    assert not agent_state._pane_quit_to_shell("bash", "bash", "10", OLD, NOW)
    assert not agent_state._pane_quit_to_shell("zsh -l", "zsh", "10", OLD, NOW)


def test_a_non_shell_foreground_is_never_quit(monkeypatch):
    _table(monkeypatch, [("10", "1", "bash -i")])
    assert not agent_state._pane_quit_to_shell("claude", "node", "10", OLD, NOW)
    assert not agent_state._pane_quit_to_shell("claude", "bash", "", OLD, NOW)


# --------------------------------------------------------------------------- #
# the activity reading
# --------------------------------------------------------------------------- #
class _Inst:
    Status = 0
    Program = "claude"

    def Started(self):
        return True


@pytest.fixture
def pane(monkeypatch):
    """A live tmux whose pane is the launcher's bash (fg "bash", pid 10),
    created ten minutes ago, and whose CLI's last hook marker says idle."""
    monkeypatch.setattr(server.time, "time", lambda: NOW)
    monkeypatch.setattr(server.tmux, "to_mindflock_tmux_name", lambda t: "mf_" + t)
    monkeypatch.setattr(
        agent_state._agent_sessions, "session_probe", lambda name: "live"
    )
    monkeypatch.setattr(server, "_pane_meta", lambda name: ("bash", OLD, "10", "80x24"))
    monkeypatch.setattr(server, "_agent_exited", lambda name, created: False)
    monkeypatch.setattr(agent_state, "_startup_trust_gate_clarify", lambda *a: False)
    monkeypatch.setattr(server, "_read_exit_marker", lambda name: None)
    stub = types.SimpleNamespace(
        activity_state=lambda name: "idle",
        activity_state_age=lambda name: 1.0,
        reports_activity=lambda: True,
        name="claude",
    )
    monkeypatch.setattr(server.providers, "resolve", lambda prog: stub)
    monkeypatch.setattr(agent_state, "_maybe_record_thread", lambda *a: None)
    monkeypatch.setattr(agent_state, "_reads_dialogs", lambda p: False)
    monkeypatch.setattr(agent_state, "_marker_is_current", lambda *a: True)
    monkeypatch.setattr(agent_state, "_idle_or_limit", lambda *a, **k: "idle")
    return stub


def test_a_crashed_agent_left_at_its_shell_reads_offline_not_idle(monkeypatch, pane):
    # The CLI's last hook said idle; it crashed; the launcher's `exec bash -i`
    # holds the pane. The dead agent's marker must not outvote the pane.
    _table(monkeypatch, [("10", "1", LAUNCHER), ("11", "10", "bash -i")])
    assert server._agent_activity(_Inst(), "db-migration") == "offline"


def test_a_running_agent_under_the_launcher_still_reads_its_marker(monkeypatch, pane):
    _table(
        monkeypatch,
        [("10", "1", LAUNCHER), ("11", "10", "bash -i"), ("12", "11", "claude")],
    )
    assert server._agent_activity(_Inst(), "busy") == "idle"


def test_an_exit_marker_for_this_incarnation_reads_offline(monkeypatch, pane):
    monkeypatch.setattr(server, "_agent_exited", lambda name, created: True)
    assert server._agent_activity(_Inst(), "db-migration") == "offline"


def test_a_vanished_session_with_its_exit_marker_is_offline_at_the_first_miss(
    monkeypatch, tmp_path
):
    """Before: a definite miss returned the last reading ("idle") until a
    second one >= 2 s later. An exit marker written in the incarnation last
    seen is a death on the record, not a probe that might flicker."""
    monkeypatch.setattr(server.tmux, "to_mindflock_tmux_name", lambda t: "mf_" + t)
    rec = agent_state._activity_record("db-migration", time.time() - 30)
    agent_state._verdict(rec, "idle", time.time())
    marker = terminal._exit_marker_path("mf_db-migration")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n")
    monkeypatch.setattr(server, "_read_exit_marker", terminal._read_exit_marker)
    assert agent_state._missing_reading("db-migration", "gone") == "offline"


def test_without_an_exit_marker_one_miss_still_keeps_the_last_reading(monkeypatch):
    """The flake guard stays for a probe with no death on record."""
    monkeypatch.setattr(server.tmux, "to_mindflock_tmux_name", lambda t: "mf_" + t)
    monkeypatch.setattr(server, "_read_exit_marker", lambda name: None)
    rec = agent_state._activity_record("api", time.time() - 30)
    agent_state._verdict(rec, "idle", time.time())
    assert agent_state._missing_reading("api", "gone") == "idle"


# --------------------------------------------------------------------------- #
# held at once, even when no tick saw it live
# --------------------------------------------------------------------------- #
class _Wt:
    def __init__(self, wt):
        self.Status = Status.Running
        self.PeerShare = ""
        self.InPlace = False
        self.Program = "claude"
        self._wt = wt

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self._wt


def _srv(inst, alive=()):
    alive = set(alive)
    return types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={"db": inst}, lock=threading.RLock()),
        _read_exit_marker=terminal._read_exit_marker,
        _is_natural_exit=terminal._is_natural_exit,
        _live_session_name=lambda name: (
            name if any(name.endswith(t) for t in alive) else None
        ),
        alive=alive,
    )


def _marker(code, *, mtime=None):
    from backend.session import tmux

    p = terminal._exit_marker_path(tmux.to_mindflock_tmux_name("db"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("%d\n" % code)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def test_a_crash_between_two_ticks_is_held_at_once(tmp_path):
    inst = _Wt(str(tmp_path))
    srv = _srv(inst)
    _marker(1)  # the wrapper recorded a crash during this run
    revive.observe(srv, "db", inst, "offline")  # no tick ever saw it live
    assert held.info("db")["reason"] == held.REASON_CRASH


def test_a_clean_quit_or_a_marker_from_before_the_server_is_not_held(tmp_path):
    inst = _Wt(str(tmp_path))
    srv = _srv(inst)
    _marker(0)
    revive.observe(srv, "db", inst, "offline")
    assert not held.is_held("db")
    _marker(1, mtime=revive._STARTED_AT - 60)  # the boot hold's business
    revive.observe(srv, "db", inst, "offline")
    assert not held.is_held("db")


def test_a_marker_is_judged_once_and_a_live_tmux_waits(tmp_path, monkeypatch):
    inst = _Wt(str(tmp_path))
    srv = _srv(inst, alive={"db"})
    _marker(1)
    calls = []
    real = revive.hold_reason_after_death

    def spy(*a):
        calls.append(1)
        return real(*a)

    monkeypatch.setattr(revive, "hold_reason_after_death", spy)
    # Its tmux still up (the session closing behind the marker): not yet.
    revive.observe(srv, "db", inst, "offline")
    assert calls == [] and not held.is_held("db")
    srv.alive.clear()
    revive.observe(srv, "db", inst, "offline")
    revive.observe(srv, "db", inst, "offline")
    assert len(calls) == 1 and held.is_held("db")


# --------------------------------------------------------------------------- #
# Restart works on the shell an agent quit to
# --------------------------------------------------------------------------- #
def _restart_srv(quit_to_shell):
    killed, ensured = [], []
    srv = types.SimpleNamespace(
        _live_session_name=lambda name: name,
        _pane_meta=lambda name: ("bash", OLD, "10", "80x24"),
        _pane_quit_to_shell=lambda *a: quit_to_shell,
        _kill_named_session=lambda name: killed.append(name),
        _ensure_agent_session=lambda inst, title: (
            ensured.append(title),
            ("mf_" + title, None),
        )[1],
        _read_exit_marker=lambda name: None,
    )
    return srv, killed, ensured


def test_restart_closes_the_shell_an_agent_quit_to_then_launches(monkeypatch):
    monkeypatch.setattr(revive, "missing_agent", lambda *a: None)
    srv, killed, ensured = _restart_srv(True)
    _name, err, _cont = revive.relaunch(_Inst(), "db", srv)
    assert err is None and len(killed) == 1 and ensured == ["db"]


def test_restart_leaves_a_pane_that_runs_something_alone(monkeypatch):
    monkeypatch.setattr(revive, "missing_agent", lambda *a: None)
    srv, killed, ensured = _restart_srv(False)
    revive.relaunch(_Inst(), "db", srv)
    assert killed == [] and ensured == ["db"]
