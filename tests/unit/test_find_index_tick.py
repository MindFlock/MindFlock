"""The Ctrl+F pre-index loop (server._find_index_tick) and the one-listing
pane table it reads (core.pane_table): one tmux call per pass for every
pane, nothing with no browser connected, a capture only for a pane that has
an index and printed, a missing index looked for every 20 s, and a closed
session's index freed."""

from __future__ import annotations

import subprocess
import time
import types

import pytest

from backend.session import mux
from backend.web import server
from backend.web.core import pane_scroll_find as sf
from backend.web.core import pane_table

name = server.tmux.to_mindflock_tmux_name


def _line(
    n,
    *,
    created=1000,
    attached=0,
    activity=None,
    history=5,
    pid=42,
    size="120x30",
    mouse=1,
    alt=0,
    cmd="node",
    active="11",
):
    activity = int(time.time() - 600) if activity is None else int(activity)
    return "\t".join(
        str(x)
        for x in (
            n,
            active,
            created,
            attached,
            activity,
            history,
            pid,
            size,
            mouse,
            alt,
            cmd,
        )
    )


@pytest.fixture
def tmux_calls(monkeypatch):
    """Every tmux argv the tick runs; ``list-panes`` answers from
    ``calls.listing`` (a list of lines)."""
    calls = types.SimpleNamespace(argv=[], listing=[], rc=0, err=b"")

    def run(args, *, timeout, **kw):
        calls.argv.append(list(args))
        if "list-panes" in args:
            return subprocess.CompletedProcess(
                args, calls.rc, "\n".join(calls.listing).encode() + b"\n", calls.err
            )
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(pane_table._proc, "run_capped", run)
    monkeypatch.setattr(mux, "IS_WINDOWS", False)
    pane_table.forget()
    yield calls
    pane_table.forget()


@pytest.fixture
def tick(monkeypatch, tmux_calls):
    titles = ["fx-%d" % i for i in range(6)]
    monkeypatch.setattr(
        server, "ENGINE", types.SimpleNamespace(instances={t: None for t in titles})
    )
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    monkeypatch.setattr(server, "_EVENTS_WS_CLIENTS", 1)
    monkeypatch.setattr(server, "_FIND_INDEX_SEARCH_AT", 0.0)
    monkeypatch.setattr(server, "_FIND_INDEX_SEEN", {})
    monkeypatch.setattr(server, "_HUMAN_INPUT_AT", {})
    monkeypatch.setattr(sf, "_states", {})
    monkeypatch.setattr(sf, "_keys_ok", {})
    monkeypatch.setattr(
        server._events,
        "sessions_snapshot",
        lambda: [{"title": t, "activity": "idle"} for t in titles],
    )
    st = types.SimpleNamespace(titles=titles, calls=tmux_calls, observed=[], built=[])
    monkeypatch.setattr(sf, "observe", lambda n: st.observed.append(n) or 0.0)
    monkeypatch.setattr(
        sf, "background_index", lambda n, notify: st.built.append(n) or True
    )
    # Anything that still asks tmux about ONE session is the old cost.
    monkeypatch.setattr(
        server, "_live_session_name", lambda n: pytest.fail("has-session per pane")
    )
    monkeypatch.setattr(
        server._pane_find,
        "find_mode",
        lambda n: pytest.fail("display-message per pane"),
    )
    monkeypatch.setattr(
        server._pane_find, "_tmux", lambda *a: pytest.fail("tmux call per pane")
    )
    tmux_calls.listing = [_line(name(t)) for t in titles]
    return st


def _indexed(n):
    sf._states[n] = sf._State(
        index=sf._Index(
            lines=["a"],
            lookup={},
            lo=0,
            chrome_below=0,
            width=120,
            lpn=1.0,
            rates=[],
            origin_bottom=0,
            max_top=0,
        )
    )


def test_a_pass_is_one_tmux_call_for_every_pane(tick):
    # Six idle sessions, none indexed, attached somewhere: nothing to build.
    tick.calls.listing = [_line(name(t), attached=1) for t in tick.titles]
    server._find_index_tick()
    assert [a[1] for a in tick.calls.argv] == ["list-panes"]
    assert tick.observed == [] and tick.built == []


def test_nothing_runs_with_no_browser_connected(tick, monkeypatch):
    monkeypatch.setattr(server, "_EVENTS_WS_CLIENTS", 0)
    monkeypatch.setattr(
        server._terminal_ws, "stats", lambda os_count=True: {"sockets": 0}
    )
    server._find_index_tick()
    assert tick.calls.argv == [] and tick.observed == [] and tick.built == []
    # A page with only a terminal open (no events socket) still counts.
    monkeypatch.setattr(
        server._terminal_ws, "stats", lambda os_count=True: {"sockets": 1}
    )
    server._find_index_tick()
    assert [a[1] for a in tick.calls.argv] == ["list-panes"]


def test_only_an_indexed_pane_that_printed_is_captured(tick):
    a, b = name("fx-0"), name("fx-1")
    _indexed(a)
    server._FIND_INDEX_SEARCH_AT = time.monotonic()  # no search this pass
    server._find_index_tick()
    assert tick.observed == [a]  # the first look
    pane_table.forget()
    server._find_index_tick()
    assert tick.observed == [a]  # it printed nothing since
    # It prints: the listing's fingerprint moves, one more capture.
    tick.calls.listing[0] = _line(a, activity=time.time(), history=9)
    pane_table.forget()
    server._find_index_tick()
    assert tick.observed == [a, a]
    assert b not in tick.observed and tick.built == []


def test_a_missing_index_is_looked_for_every_search_interval(tick):
    server._find_index_tick()
    assert tick.built == [name("fx-0")]  # the first eligible pane, one a pass
    pane_table.forget()
    server._find_index_tick()  # 1.5 s later: not yet
    assert tick.built == [name("fx-0")]
    server._FIND_INDEX_SEARCH_AT -= server._FIND_INDEX_SEARCH_INTERVAL + 1
    pane_table.forget()
    server._find_index_tick()
    assert len(tick.built) == 2


def test_a_missing_index_is_built_only_where_it_cant_disturb(tick, monkeypatch):
    t = tick.titles
    now = time.time()
    tick.calls.listing = [
        _line(name(t[0]), attached=1),  # on someone's screen
        _line(name(t[1]), mouse=0),  # tmux scrolls it: no index to build
        _line(name(t[2]), activity=now - 2),  # still printing
        _line(name(t[3])),  # a person just typed
        _line(name(t[4])),  # waiting on a question
        _line(name(t[5])),  # the one
    ]
    server._HUMAN_INPUT_AT[t[3]] = now
    monkeypatch.setattr(
        server._events,
        "sessions_snapshot",
        lambda: [
            {"title": x, "activity": "clarify" if x == t[4] else "idle"} for x in t
        ],
    )
    server._find_index_tick()
    assert tick.built == [name(t[5])]


def test_no_answer_from_tmux_skips_the_pass(tick):
    tick.calls.rc, tick.calls.err = 124, b"timed out"
    _indexed(name("fx-0"))
    server._find_index_tick()
    assert tick.observed == [] and tick.built == []
    assert name("fx-0") in sf._states  # "no answer" frees nothing


def test_state_of_a_session_tmux_no_longer_has_is_freed(tick):
    gone = name("fx-gone")
    _indexed(gone)
    sf._keys_ok[gone] = True
    sf._keys_ok[gone + "_sh"] = False
    server._FIND_INDEX_SEEN[gone] = ((0, 0, ""), 0.0)
    server._find_index_tick()
    assert gone not in sf._states
    assert gone not in sf._keys_ok and gone + "_sh" not in sf._keys_ok
    assert gone not in server._FIND_INDEX_SEEN


def test_a_removed_session_drops_its_index(monkeypatch):
    monkeypatch.setattr(sf, "_states", {})
    monkeypatch.setattr(sf, "_keys_ok", {})
    n = name("fx-closed")
    _indexed(n)
    _indexed(n + "_sh")
    sf._keys_ok[n] = True
    st = sf._states[n]
    assert server._drop_find_index in server._SESSION_REMOVED_HOOKS
    server._drop_find_index("fx-closed")
    assert sf._states == {} and sf._keys_ok == {}
    assert st.cancel.is_set()  # a find running on it stops


# ---- core.pane_table -------------------------------------------------------- #


def test_table_reads_the_active_pane_of_each_session(tmux_calls):
    tmux_calls.listing = [
        _line(
            "mindflock_a",
            created=111,
            attached=2,
            activity=222,
            history=7,
            pid=9,
            size="80x24",
            mouse=1,
            alt=1,
            cmd="claude",
        ),
        _line("mindflock_b", active="10", cmd="bash", pid=1),
        _line("mindflock_b", active="11", cmd="vim", pid=2, mouse=0),
        "garbage",
    ]
    t = pane_table.read()
    a = t["mindflock_a"]
    assert (a.created, a.attached, a.activity, a.history) == (111.0, 2, 222.0, 7)
    assert (a.pid, a.size, a.mouse, a.alternate, a.command) == (
        "9",
        "80x24",
        True,
        True,
        "claude",
    )
    assert (t["mindflock_b"].command, t["mindflock_b"].pid) == ("vim", "2")
    assert set(t) == {"mindflock_a", "mindflock_b"}


@pytest.mark.parametrize(
    "rc,err,want",
    [
        (1, b"no server running on /tmp/tmux-1/default", {}),
        (1, b"error connecting to /x (No such file or directory)", {}),
        (1, b"server exited unexpectedly", None),
        (124, b"timed out after 10s", None),
        (1, b"", None),
    ],
)
def test_no_server_is_empty_and_no_answer_is_none(tmux_calls, rc, err, want):
    tmux_calls.rc, tmux_calls.err = rc, err
    assert pane_table.read() == want


def test_windows_is_asked_per_session_as_before(tmux_calls, monkeypatch):
    monkeypatch.setattr(mux, "IS_WINDOWS", True)
    assert pane_table.read() is None
    assert tmux_calls.argv == []


def test_fresh_shares_one_read_and_drops_it_when_a_session_changed(tmux_calls):
    tmux_calls.listing = [_line("mindflock_a")]
    first = pane_table.fresh(60)
    assert pane_table.fresh(60) is first
    assert len(tmux_calls.argv) == 1
    assert pane_table.fresh(0) is not first  # too old for this caller
    assert len(tmux_calls.argv) == 2
    # This server made (or killed, renamed, respawned) a session: a listing
    # from before must not be served, whatever its age.
    held = pane_table.fresh(60)
    for verb in ("new-session", "kill-session", "rename-session", "respawn-pane"):
        n = len(tmux_calls.argv)
        mux._note_sessions(["tmux", verb, "-t", "x"])
        got = pane_table.fresh(60)
        assert got is not held and len(tmux_calls.argv) == n + 1
        held = got
    n = len(tmux_calls.argv)
    mux._note_sessions(["tmux", "send-keys", "-t", "x", "hello"])
    assert pane_table.fresh(60) is held and len(tmux_calls.argv) == n


def test_fresh_does_not_queue_behind_a_tmux_that_is_not_answering(tmux_calls):
    tmux_calls.rc, tmux_calls.err = 124, b"timed out"
    assert pane_table.fresh(2) is None
    assert pane_table.fresh(2) is None
    assert len(tmux_calls.argv) == 1


def test_mux_run_moves_the_counter_around_a_session_command(monkeypatch):
    seen = []
    monkeypatch.setattr(mux, "IS_WINDOWS", False)
    monkeypatch.setattr(
        mux.subprocess,
        "run",
        lambda argv, **kw: seen.append(mux.sessions_gen())
        or subprocess.CompletedProcess(argv, 0),
    )
    g = mux.sessions_gen()
    mux.run(["tmux", "has-session", "-t=x"])
    assert mux.sessions_gen() == g
    mux.run(["tmux", "kill-session", "-t=x"])
    assert seen[-1] == g + 1  # moved before the command ran...
    assert mux.sessions_gen() == g + 2  # ...and again once it returned
