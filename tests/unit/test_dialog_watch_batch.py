"""The dialog watch reads every working pane of a poll in ONE tmux call.

Each session kept its own timer, so two that started a moment apart (or one
that was urgent for a second) drifted out of phase and each cost a tmux
process of its own: twice the spawns for the same reads. A session whose turn
comes within half an interval now rides along with the call being made.
"""

from __future__ import annotations

from backend.web.core.state_events import DialogRow, DialogWatch


class _Panes:
    def __init__(self):
        self.calls = []

    def __call__(self, names):
        self.calls.append(list(names))
        return {n: "nothing to see\n" for n in names}


def _row(title, activity="working", parses=True):
    return DialogRow(title, "mf_" + title, activity, "codex", parses)


def _run(rows_at, seconds=30.0, **kw):
    panes = _Panes()
    w = DialogWatch(panes, lambda program, screen: None, load=lambda: 0.0, **kw)
    k = 0
    while k * 0.1 < seconds:
        w.poll(rows_at(k), now=k * 0.1)
        k += 1
    return panes, w


def test_sessions_out_of_phase_share_one_call_per_interval():
    a, b, c = _row("a"), _row("b"), _row("c")
    # b starts 0.2 s after a, c 0.2 s after b: three timers, three phases.
    panes, w = _run(lambda k: [a] if k < 2 else [a, b] if k < 4 else [a, b, c])
    # One call per 0.3 s, not one per session per 0.3 s.
    assert len(panes.calls) <= 30.0 / 0.3 + 3
    # ...and every pane is still read at the cadence it had.
    per_pane = sum(len(c) for c in panes.calls) / 3
    assert per_pane >= 30.0 / 0.4
    assert sum(1 for c in panes.calls if len(c) == 3) > len(panes.calls) * 0.9


def test_a_session_due_later_than_half_an_interval_is_not_read_early():
    a, b = _row("a"), _row("b")
    panes = _Panes()
    w = DialogWatch(panes, lambda program, screen: None, load=lambda: 0.0, screen_s=1.0)
    w.poll([a], now=0.0)  # a is next due at 1.0
    w.poll([a, b], now=0.1)  # b is new: due now. a is 0.9 s away: not taken.
    assert panes.calls == [["mf_a"], ["mf_b"]]
    w.poll([a, b], now=1.0)  # a is due; b (due 1.1) rides along
    assert panes.calls[-1] == ["mf_a", "mf_b"]


def test_riders_never_push_a_poll_past_its_cap():
    rows = [_row(str(i)) for i in range(12)]
    panes, w = _run(lambda k: rows, seconds=3.0, max_captures=8)
    assert max(len(c) for c in panes.calls) <= 8


def test_an_idle_fleet_costs_no_call_at_all():
    rows = [_row(str(i), activity="idle") for i in range(15)]
    panes, w = _run(lambda k: rows, seconds=5.0)
    assert panes.calls == [] and w.capture_calls == 0


def test_a_session_with_no_parser_never_rides_along():
    a, plain = _row("a"), _row("p", parses=False)
    panes, w = _run(lambda k: [a, plain], seconds=3.0)
    assert all(c == ["mf_a"] for c in panes.calls)
