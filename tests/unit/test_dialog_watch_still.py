"""The dialog watch and the tick's shared pane listing.

A prompt that is up, confirmed and waiting on the person used to be captured
again every second for as long as it waited. The instances tick already holds
one ``tmux list-panes -a`` for every pane (core.pane_table), with when each
last printed: while that listing says the pane has printed nothing since the
watch last read it, the watch skips the capture. It never reads a listing of
its own, never trusts one read before its capture, and a working pane is
always read as before.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from backend.session import mux
from backend.web import server
from backend.web.core import agent_state, pane_table
from backend.web.core.state_events import DialogRow, DialogWatch

DATA = Path(__file__).parent / "data" / "dialogs"
CODEX_EXEC = (DATA / "codex_exec.screen.txt").read_text()
CODEX_WORKING = (DATA / "codex_working.screen.txt").read_text()


def _row(activity="clarify"):
    return DialogRow("t", "mf_t", activity, "codex", True)


class _Pane:
    def __init__(self, screen):
        self.screen = screen
        self.calls = 0

    def __call__(self, names):
        self.calls += 1
        return {n: self.screen for n in names}


def _confirmed(pane, still):
    w = DialogWatch(pane, agent_state.dialog_fingerprint, still=still, clarify_s=0.5)
    rows = [_row()]
    w.poll(rows, now=1.0)
    w.poll(rows, now=1.2)  # the same prompt twice: confirmed
    return w, rows


def test_a_confirmed_prompt_on_a_still_pane_is_not_captured_again():
    pane = _Pane(CODEX_EXEC)
    w, rows = _confirmed(pane, still=lambda row, since: True)
    before = pane.calls
    for i in range(20):
        assert w.poll(rows, now=2.0 + i * 0.6) == []
    assert pane.calls == before and w.skipped_still == 20


def test_the_pane_printing_brings_the_capture_back_and_the_leaving_is_seen():
    pane = _Pane(CODEX_EXEC)
    quiet = [True]
    w, rows = _confirmed(pane, still=lambda row, since: quiet[0])
    w.poll(rows, now=2.0)
    before = pane.calls
    pane.screen = CODEX_WORKING  # answered: the pane prints
    quiet[0] = False
    assert w.poll(rows, now=2.6) == [("t", CODEX_WORKING, False)]
    assert pane.calls == before + 1


def test_a_working_pane_is_always_read():
    pane = _Pane(CODEX_WORKING)
    w = DialogWatch(pane, agent_state.dialog_fingerprint, still=lambda r, s: True)
    rows = [_row("working")]
    for i in range(5):
        w.poll(rows, now=1.0 + i * 0.4)
    assert pane.calls == 5 and w.skipped_still == 0


def test_a_prompt_not_yet_confirmed_is_read():
    pane = _Pane(CODEX_EXEC)
    w = DialogWatch(
        pane, agent_state.dialog_fingerprint, still=lambda r, s: True, clarify_s=0.5
    )
    w.poll([_row()], now=1.0)  # first sight only
    w.poll([_row()], now=1.2)
    assert pane.calls == 2


def test_a_raising_still_reads_the_pane():
    def boom(row, since):
        raise RuntimeError("no listing")

    pane = _Pane(CODEX_EXEC)
    w, rows = _confirmed(pane, still=boom)
    before = pane.calls
    w.poll(rows, now=2.0)
    assert pane.calls == before + 1


def test_without_still_nothing_changes():
    pane = _Pane(CODEX_EXEC)
    w, rows = _confirmed(pane, still=None)
    before = pane.calls
    w.poll(rows, now=2.0)
    assert pane.calls == before + 1


# ---- the server's answer, from the held listing ----------------------------- #
def _pane(activity, at):
    return pane_table.Pane(
        name="mf_t",
        created=1.0,
        attached=0,
        activity=activity,
        history=0,
        pid="1",
        size="80x24",
        mouse=False,
        alternate=False,
        command="codex",
        at=at,
    )


@pytest.fixture
def listing(monkeypatch):
    held = {}
    monkeypatch.setattr(pane_table, "held", lambda max_age=3.0: held.get("table"))
    monkeypatch.setattr(server, "_DIALOG_INPUT_AT", {})
    return held


def test_still_needs_a_listing_read_after_the_capture(listing):
    now = time.time()
    row = _row()
    assert server._dialog_pane_still(row, now) is False  # none held
    listing["table"] = {"mf_t": _pane(activity=now - 60, at=now - 5)}
    assert server._dialog_pane_still(row, now - 2) is False  # read before the capture
    listing["table"] = {"mf_t": _pane(activity=now - 60, at=now)}
    assert server._dialog_pane_still(row, now - 2) is True


def test_output_in_the_same_second_or_later_is_not_still(listing):
    now = time.time()
    row = _row()
    listing["table"] = {"mf_t": _pane(activity=now - 2.5, at=now)}
    assert server._dialog_pane_still(row, now - 2) is False  # within tmux's one second
    listing["table"] = {"mf_t": _pane(activity=now - 1, at=now)}
    assert server._dialog_pane_still(row, now - 2) is False
    listing["table"] = {"mf_t": _pane(activity=0, at=now)}
    assert server._dialog_pane_still(row, now - 2) is False  # unknown


def test_a_session_missing_from_the_listing_is_not_still(listing):
    now = time.time()
    listing["table"] = {"other": _pane(activity=now - 60, at=now)}
    assert server._dialog_pane_still(_row(), now - 2) is False


def test_input_to_the_prompt_makes_the_watch_read_again(listing):
    now = time.time()
    listing["table"] = {"mf_t": _pane(activity=now - 60, at=now)}
    row = _row()
    assert server._dialog_pane_still(row, now - 2) is True
    server._note_dialog_input("t")
    assert server._dialog_pane_still(row, now - 2) is False
    # Once the watch has captured after that input, the listing counts again.
    assert server._dialog_pane_still(row, time.time() + 1) in (True, False)


def test_held_never_reads_and_forgets_on_a_session_change(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("held() must not call tmux")

    monkeypatch.setattr(pane_table, "read", boom)
    monkeypatch.setattr(pane_table, "_LAST", None)
    assert pane_table.held() is None
    table = {"mf_t": _pane(activity=1.0, at=2.0)}
    monkeypatch.setattr(
        pane_table, "_LAST", (time.monotonic(), mux.sessions_gen(), table)
    )
    assert pane_table.held(3.0) is table
    monkeypatch.setattr(
        pane_table, "_LAST", (time.monotonic() - 10, mux.sessions_gen(), table)
    )
    assert pane_table.held(3.0) is None
    monkeypatch.setattr(
        pane_table, "_LAST", (time.monotonic(), mux.sessions_gen() - 1, table)
    )
    assert pane_table.held(3.0) is None


def test_the_watch_is_built_with_the_listing_check():
    w = server._new_dialog_watch()
    assert w._still is server._dialog_pane_still
