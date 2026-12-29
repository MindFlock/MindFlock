"""No agent runs on with no session (``core.launch_guard``): a Start that a
close overtook stops its own agent, and the net stops this MindFlock's own
agents that no session owns — never anyone else's."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from backend.session import instance as I
from backend.session.tmux import tmux as T
from backend.web import server
from backend.web.core import launch_guard as G
from backend.web.core import session_end
from backend.web.core import session_teardown as td

from tests.unit._ending import add, world

NAME = T.to_mindflock_tmux_name("cut-mid")


class _Tmux:
    def __init__(self, calls, name):
        self.calls, self.name = calls, name

    def close(self):
        self.calls.live.discard(self.name)


class _Inst(I.Instance):
    """An Instance whose start is only its last step: the agent's tmux
    session appears. ``during`` runs before that (where a close can land)."""

    def __init__(self, title, calls, during=None):
        self.Title = title
        self.Status = None
        self._started = False
        self._tmux_session = None
        self.calls, self.during = calls, during

    def _start(self, first_time_setup):
        if self.during:
            self.during()
        self.calls.live.add(T.to_mindflock_tmux_name(self.Title))
        self._tmux_session = _Tmux(self.calls, T.to_mindflock_tmux_name(self.Title))
        self._started = True

    def SetStatus(self, status):
        self.Status = status


@pytest.fixture
def w(monkeypatch, tmp_path):
    eng, calls = world(monkeypatch, tmp_path)
    monkeypatch.setattr(I, "START_WATCH", G.WATCH)
    return eng, calls


def _close_mid_start(eng, calls, title="cut-mid"):
    """A session registered, then closed (its teardown run to the end) while
    its agent is still starting."""
    holder = {}

    def close():
        session_end.end_session(eng, title, wipe=False, wait=True)

    inst = _Inst(title, calls, during=close)
    eng.instances[title] = inst
    holder["inst"] = inst
    return inst


def test_a_close_while_the_agent_starts_leaves_no_agent_running(w):
    eng, calls = w
    inst = _close_mid_start(eng, calls)
    inst.Start(True)
    # The teardown ran before the agent existed (nothing to stop then); the
    # start saw its session closed and stopped the agent it had just made.
    assert NAME not in calls.live
    assert "cut-mid" not in eng.instances
    assert inst.Started() is False
    assert G.starting() == set()


def test_without_the_guard_that_agent_ran_on(w, monkeypatch):
    """The bug itself: the same close with no watch leaves it running."""
    eng, calls = w
    monkeypatch.setattr(I, "START_WATCH", None)
    inst = _close_mid_start(eng, calls)
    inst.Start(True)
    assert NAME in calls.live and "cut-mid" not in eng.instances


def test_a_close_after_the_start_is_stopped_by_its_teardown(w):
    eng, calls = w
    inst = _Inst("cut-mid", calls)
    eng.instances["cut-mid"] = inst
    inst.Start(True)
    assert NAME in calls.live and inst.Started()
    session_end.end_session(eng, "cut-mid", wipe=False, wait=True)
    assert NAME not in calls.live


def test_a_session_that_stays_keeps_its_agent(w):
    eng, calls = w
    inst = _Inst("kept", calls)
    eng.instances["kept"] = inst
    inst.Start(True)
    assert T.to_mindflock_tmux_name("kept") in calls.live and inst.Started()


def test_a_start_that_fails_is_no_longer_counted_as_starting(w):
    eng, calls = w

    def boom():
        assert G.starting() == {"bad"}
        raise RuntimeError("no worktree")

    inst = _Inst("bad", calls, during=boom)
    with pytest.raises(RuntimeError):
        inst.Start(True)
    assert G.starting() == set()


# --------------------------------------------------------------------------- #
# The net
# --------------------------------------------------------------------------- #
def _n(title):
    return T.to_mindflock_tmux_name(title)


@pytest.fixture
def net(w, monkeypatch, tmp_path):
    """A loaded server, a readable state.json (``state(...)`` writes it), no
    Recently closed entries (``closed_titles`` adds some)."""
    eng, calls = w
    eng.instances_loaded = True
    for d in (G._UNOWNED, G._LEFT, G._SAID):
        d.clear()
    G._SAW_START.clear()
    tagged = []
    closed = set()
    monkeypatch.setattr(G, "tagged_agents", lambda: list(tagged))
    monkeypatch.setattr(G, "_closed_titles", lambda: set(closed))
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    state = tmp_path / "state.json"

    def write_state(*titles, raw=None):
        if raw is not None:
            state.write_bytes(raw)
            return
        items = [{"title": t} for t in titles]
        state.write_text(json.dumps({"instances": items}))

    write_state()
    yield SimpleNamespace(
        eng=eng, calls=calls, tagged=tagged, closed=closed, state=write_state
    )
    for d in (G._UNOWNED, G._LEFT, G._SAID):
        d.clear()
    G._SAW_START.clear()


def _live(net, *titles):
    for t in titles:
        net.tagged.append(_n(t))
        net.calls.live.add(_n(t))


def _passes(net, until=1000.0):
    out = []
    for now in (0.0, G.GRACE_S - 1, until):
        out += G.pass_once(server, now=now)
    return out


def _killed(net):
    return [c[1] for c in net.calls if c[0] == "kill_named"]


def test_a_closed_sessions_agent_is_stopped_after_a_minute(net):
    """A restart in the middle of a close: the session is in Recently closed
    (positive evidence), its agent still runs, another session is fine."""
    add(net.eng, net.calls, "kept")
    net.state("kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    assert G.pass_once(server, now=0.0) == []
    assert G.pass_once(server, now=G.GRACE_S - 1) == []
    assert G.pass_once(server, now=G.GRACE_S) == [NAME]
    assert _killed(net) == [NAME]
    assert G.left_over() == []


def test_an_agent_this_process_saw_start_is_evidence_too(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    G.WATCH.begin(SimpleNamespace(Title="cut-mid"))
    G._STARTING.clear()  # the start ended; its session never stayed
    assert _passes(net) == [NAME]


def test_mere_absence_is_no_evidence_it_was_closed(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "stranger")
    assert _passes(net) == []
    assert _killed(net) == []
    (left,) = G.left_over()
    assert (
        left["name"] == _n("stranger") and "nothing says it was closed" in left["why"]
    )


def test_a_broken_state_file_stops_nothing_with_five_agents_live(net):
    titles = ["a%d" % i for i in range(5)]
    _live(net, *titles)
    net.closed.update(titles)
    net.state(raw=b'{"instances": [{"title": "a0"}, {"tit')  # half written
    assert _passes(net, until=99999.0) == []
    assert _killed(net) == []


def test_an_empty_state_file_stops_nothing(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    net.state(raw=b"")
    assert _passes(net, until=99999.0) == []


def test_a_missing_config_folder_stops_nothing(net, monkeypatch, tmp_path):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "gone"))
    assert _passes(net, until=99999.0) == []


def test_a_session_list_that_never_loaded_stops_nothing(net):
    net.eng.instances_loaded = False
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    assert _passes(net, until=99999.0) == []


def test_an_instance_that_failed_to_load_is_owned(net):
    """In state.json but not loaded here (FromInstanceData raised)."""
    add(net.eng, net.calls, "kept")
    net.state("kept", "flaky")
    _live(net, "kept", "flaky")
    net.closed.add("flaky")  # even with an old closed entry of that name
    assert _passes(net, until=99999.0) == []


def test_several_unowned_at_once_are_left_for_the_person(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "x", "y")
    net.closed.update({"x", "y"})
    assert _passes(net, until=99999.0) == []
    assert sorted(v["name"] for v in G.left_over()) == [_n("x"), _n("y")]
    assert "lost track" in G.left_over()[0]["why"]


def test_the_only_agent_running_is_never_stopped(net):
    _live(net, "cut-mid")
    net.closed.add("cut-mid")
    assert _passes(net, until=99999.0) == []
    assert [v["name"] for v in G.left_over()] == [NAME]


def test_the_net_leaves_every_owned_agent_alone(net, monkeypatch):
    names = {t: _n(t) for t in ("here", "other", "ending")}
    _live(net, *names)
    net.closed.update(names)
    add(net.eng, net.calls, "here")  # registered here
    net.state("other")  # saved by another server sharing this folder
    monkeypatch.setattr(td, "is_ending", lambda n: n == names["ending"])
    assert _passes(net, until=99999.0) == []
    assert _killed(net) == []


def test_an_owner_that_comes_back_resets_the_wait(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    G.pass_once(server, now=0.0)
    add(net.eng, net.calls, "cut-mid")  # reopened
    G.pass_once(server, now=30.0)
    net.eng.instances.pop("cut-mid")
    assert G.pass_once(server, now=70.0) == []  # its minute starts again
    assert G.pass_once(server, now=70.0 + G.GRACE_S) == [NAME]


def test_a_starting_agent_is_owned(net):
    add(net.eng, net.calls, "kept")
    _live(net, "kept", "cut-mid")
    net.closed.add("cut-mid")
    G.WATCH.begin(SimpleNamespace(Title="cut-mid"))
    try:
        assert _passes(net, until=99999.0) == []
    finally:
        G._STARTING.clear()


def test_only_this_mindflocks_tagged_agent_sessions_count(monkeypatch):
    me = "/home/me/.mindflock"
    out = "\n".join(
        [
            "mindflock_a\t" + me,  # ours
            "mindflock_b\t/home/me/other-mindflock",  # another MindFlock's
            "mindflock_c\t",  # an older build's, or untagged
            "work\t" + me,  # a person's own session, whatever its option
            "mindflock_a_sh\t" + me,  # a shell pane
        ]
    )
    monkeypatch.setattr(T, "owner_id", lambda: me)
    from backend.session import mux

    monkeypatch.setattr(mux, "uses_host", lambda: False)
    monkeypatch.setattr(
        mux,
        "run",
        lambda argv, **k: subprocess.CompletedProcess(argv, 0, out + "\n", ""),
    )
    assert G.tagged_agents() == ["mindflock_a"]


def test_a_new_agent_session_is_tagged_with_its_owner(monkeypatch):
    seen = []
    ts = T.TmuxSession.__new__(T.TmuxSession)
    ts.sanitized_name = "mindflock_x"
    ts._cmd_exec = SimpleNamespace(run=lambda c: seen.append(list(c.args)))
    monkeypatch.setattr(T, "owner_id", lambda: "/home/me/.mindflock")
    ts._record_owner()
    ((argv,),) = [seen]
    assert argv[-2:] == [T.OWNER_OPTION, "/home/me/.mindflock"]
    assert argv[1] == "set-option"
