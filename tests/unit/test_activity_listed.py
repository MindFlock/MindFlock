"""The instances tick's activity probes share ONE tmux listing and ONE
batched capture (core.pane_table, agent_state.prefetch_screens) instead of
a has-session + display-message + capture-pane per session, and a session
the listing does not hold is still asked about by itself, so *gone* and
*unknown* stay apart."""

from __future__ import annotations

import subprocess
import time
import types

import pytest

from backend.session import mux
from backend.web import server
from backend.web.core import agent_sessions
from backend.web.core import agent_state
from backend.web.core import pane_table

name = server.tmux.to_mindflock_tmux_name


class _Provider:
    """A CLI with no hooks and no dialog parser: the pure pane path."""

    def reports_activity(self):
        return False

    def activity_state(self, n):
        return None

    def activity_state_age(self, n):
        return None

    def waiting_prompt_patterns(self):
        return []

    def working_pane_patterns(self):
        return ()

    def progress_token_pattern(self):
        return None


def _line(n, created=1000, pid=42, size="120x30", cmd="claude"):
    return "\t".join(
        str(x)
        for x in (n, "11", created, 0, int(time.time()) - 600, 5, pid, size, 0, 0, cmd)
    )


@pytest.fixture
def flock(monkeypatch):
    """N running sessions on a fake tmux that counts what it is asked."""
    titles = ["al-%d" % i for i in range(8)]
    st = types.SimpleNamespace(
        titles=titles,
        argv=[],
        listed=set(name(t) for t in titles),
        list_rc=0,
        list_err=b"",
        has={},
    )

    def run(args, **kw):
        args = list(args)
        st.argv.append(args)
        if "list-panes" in args:
            out = "\n".join(_line(n) for n in sorted(st.listed)).encode() + b"\n"
            return subprocess.CompletedProcess(args, st.list_rc, out, st.list_err)
        if "has-session" in args:
            rc, err = st.has.get(args[-1][3:], (0, b""))
            return subprocess.CompletedProcess(args, rc, b"", err)
        if args[1] == "display-message" and "capture-pane" in args:  # the batch
            out = b""
            for i, a in enumerate(args):
                if a == "display-message":
                    out += args[i + 2].encode() + b"\nscreen\n"
            return subprocess.CompletedProcess(args, 0, out, b"")
        if "display-message" in args:
            return subprocess.CompletedProcess(
                args, 0, b"claude\t1000\t42\t120x30\n", b""
            )
        if "capture-pane" in args:
            return subprocess.CompletedProcess(args, 0, b"screen\n", b"")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(mux, "IS_WINDOWS", False)
    monkeypatch.setattr(mux.subprocess, "run", run)
    monkeypatch.setattr(agent_state, "_PANE_TABLE_ENABLED", True)
    monkeypatch.setattr(agent_state, "_LAST_SCREEN", {})
    monkeypatch.setattr(server, "_agent_exited", lambda n, created: False)
    monkeypatch.setattr(server, "_pane_quit_to_shell", lambda *a: False)
    monkeypatch.setattr(server, "_pane_has_agent_process", lambda pid: True)
    monkeypatch.setattr(server, "_pane_cpu_jiffies", lambda pid: None)
    monkeypatch.setattr(server, "_dismiss_trust_prompt", lambda *a, **k: False)
    monkeypatch.setattr(agent_state, "_startup_trust_gate_clarify", lambda *a: False)
    monkeypatch.setattr(agent_state, "_maybe_record_thread", lambda *a: None)
    monkeypatch.setattr(server.providers, "resolve", lambda prog: _Provider())
    for t in titles:
        agent_state._ACTIVITY_CACHE.pop(t, None)
        agent_state._MISSES.pop(t, None)
    pane_table.forget()
    st.insts = [
        types.SimpleNamespace(
            Title=t, Program="claude", Status="running", Started=lambda: True
        )
        for t in titles
    ]
    yield st
    pane_table.forget()
    for t in titles:
        agent_state._ACTIVITY_CACHE.pop(t, None)
        agent_state._MISSES.pop(t, None)


def _verbs(st):
    out = []
    for a in st.argv:
        if a[1] == "display-message" and "capture-pane" in a:
            out.append("batch")
        else:
            out.append(a[1])
    return out


def test_a_tick_is_one_listing_and_one_batched_capture(flock):
    assert agent_state.prefetch_screens(flock.insts) == len(flock.titles)
    got = [agent_state._agent_activity(i, i.Title, listed=True) for i in flock.insts]
    assert got == ["idle"] * len(flock.titles)
    assert _verbs(flock) == ["list-panes", "batch"]


def test_no_session_no_listing(flock):
    """An idle server with no session asks tmux nothing on its tick."""
    assert agent_state.prefetch_screens([]) == 0
    assert agent_state.prefetch_screens(iter(())) == 0
    assert _verbs(flock) == []


def test_a_caller_that_did_not_ask_for_the_listing_asks_tmux_itself(flock):
    inst = flock.insts[0]
    assert agent_state._agent_activity(inst, inst.Title) == "idle"
    assert _verbs(flock) == ["has-session", "display-message", "capture-pane"]


def test_the_memoized_reader_is_the_listed_one():
    import inspect

    assert "listed=True" in inspect.getsource(server._agent_activity_cached)
    assert "prefetch_screens(insts)" in inspect.getsource(
        server._build_instances_snapshot
    )


def test_a_session_the_listing_lacks_is_asked_about_by_itself(flock):
    """It may be newer than the listing: only has-session says it is gone."""
    newer, dead = flock.insts[0], flock.insts[1]
    flock.listed -= {name(newer.Title), name(dead.Title)}
    flock.has[name(dead.Title)] = (1, b"can't find session: x")
    assert agent_state._agent_activity(newer, newer.Title, listed=True) == "idle"
    agent_state._agent_activity(dead, dead.Title, listed=True)
    assert agent_state.last_probe(dead.Title) == agent_sessions.PROBE_GONE
    assert _verbs(flock).count("has-session") == 2
    assert _verbs(flock).count("list-panes") == 1


def test_a_failed_listing_reads_unknown_not_gone(flock):
    """tmux gave no answer to the listing, and none about the session: the
    reading is 'unknown' (the last one is kept), never an instant offline."""
    inst = flock.insts[0]
    assert agent_state._agent_activity(inst, inst.Title, listed=True) == "idle"
    pane_table.forget()
    flock.list_rc, flock.list_err = 124, b"timed out"
    flock.has[name(inst.Title)] = (124, b"timed out")
    assert agent_state._agent_activity(inst, inst.Title, listed=True) == "idle"
    assert agent_state.last_probe(inst.Title) == agent_sessions.PROBE_UNKNOWN
    assert not agent_state.offline_confirmed(inst.Title)


def test_no_server_in_the_listing_still_asks_before_it_says_gone(flock):
    inst = flock.insts[0]
    flock.list_rc, flock.list_err = 1, b"no server running on /tmp/x"
    flock.has[name(inst.Title)] = (1, b"no server running on /tmp/x")
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert agent_state.last_probe(inst.Title) == agent_sessions.PROBE_GONE
    assert "has-session" in _verbs(flock)


def test_the_listing_is_not_served_across_a_relaunch_this_server_made(flock):
    inst = flock.insts[0]
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert _verbs(flock).count("list-panes") == 1
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert _verbs(flock).count("list-panes") == 1  # shared
    mux.run(["tmux", "kill-session", "-t=" + name(inst.Title)])
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert _verbs(flock).count("list-panes") == 2  # read again


def test_a_reused_screen_keeps_the_time_it_was_captured(flock, monkeypatch):
    """Reusing the tick's capture must not make it look newer: past
    _LISTED_MAX_AGE_S the probe captures for itself again."""

    class _Dialogs(_Provider):
        pass

    monkeypatch.setattr(agent_state, "_reads_dialogs", lambda p: True)
    monkeypatch.setattr(agent_state, "_dialog_parsed", lambda p, s: False)
    inst = flock.insts[0]
    agent_state.prefetch_screens(flock.insts)
    at = agent_state._LAST_SCREEN[inst.Title][0]
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert agent_state._LAST_SCREEN[inst.Title][0] == at
    assert "capture-pane" not in _verbs(flock)
    agent_state._LAST_SCREEN[inst.Title] = (
        at - agent_state._LISTED_MAX_AGE_S - 1,
        "old\n",
    )
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert "capture-pane" in _verbs(flock)


def test_a_young_sessions_trust_gate_check_reads_the_ticks_capture(flock, monkeypatch):
    """For its first five minutes every probe of a session looked for a
    trust gate on a capture of its own."""
    seen = []
    monkeypatch.setattr(
        agent_state,
        "_startup_trust_gate_clarify",
        lambda srv, inst, title, name, created, screen=None: seen.append(screen)
        and False,
    )
    agent_state.prefetch_screens(flock.insts)
    inst = flock.insts[0]
    agent_state._agent_activity(inst, inst.Title, listed=True)
    assert seen == ["screen\n"]
    agent_state._agent_activity(inst, inst.Title)  # asks tmux itself
    assert seen[-1] is None


def test_the_trust_gate_takes_no_capture_when_it_is_handed_a_screen(monkeypatch):
    calls = []
    monkeypatch.setattr(
        agent_state.mux, "run", lambda argv, **kw: calls.append(argv) or None
    )
    srv = types.SimpleNamespace(
        _dismiss_trust_prompt=lambda inst, title, name, text: text == "gate"
    )
    young = time.time() - 5
    assert agent_state._startup_trust_gate_clarify(srv, None, "t", "n", young, "gate")
    assert not agent_state._startup_trust_gate_clarify(
        srv, None, "t", "n", young, "plain"
    )
    assert calls == []
    old = time.time() - agent_state._TRUST_GATE_STARTUP_WINDOW_S - 5
    assert not agent_state._startup_trust_gate_clarify(srv, None, "t", "n", old, "gate")


def test_off_under_pytest_unless_a_test_turns_it_on(monkeypatch):
    monkeypatch.setattr(agent_state, "_PANE_TABLE_ENABLED", None)
    assert agent_state._pane_table_enabled() is False
    assert agent_state._listed_pane("mindflock_x") is None
