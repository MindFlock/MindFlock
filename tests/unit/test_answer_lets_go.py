"""Once answered, an ask lets go (the owner: "Stuff also lingers even after
i give an answer").

Measured with real Claude Code 2.1.358 (a permission for a command that runs
30 s, allowed with the key in the session's terminal): the dialog left the
screen 9 ms after the key, yet the session read ``clarify`` — card, count,
row, bell, phone — for 30.8 s, until the allowed command FINISHED and its
PostToolUse hook took the marker back. The tile flipped between "It asks you
something on its screen" and nothing every 4-5 s meanwhile. A refusal did
the same, and the No's reason waited in the queue behind it (~70 s).

The screen is the truth once the person answered: no dialog and the CLI's
input box drawn again means the ask is over, whatever the marker says. The
screens are real captures (``claude358_perm_*``).
"""

from __future__ import annotations

import json
import os

import pytest

from backend.providers import activity_markers
from backend.session import tmux
from backend.web import server
from backend.web.core import agent_state
from tests.unit.test_screen_evidence import _screen, probe  # noqa: F401

UP = "claude358_perm_up"
RUNNING = "claude358_perm_allowed_running"
ESCAPED = "claude358_perm_escaped"


@pytest.fixture
def marker(tmp_path, monkeypatch):
    """``marker(ev, at)``: the session's hook marker file written now, its
    mtime set to ``at`` on the test clock (the fixture ``probe`` freezes
    ``time.time``; the answered-check reads the file's own stamp)."""
    agent_state._ASK_SEEN.clear()
    agent_state._ASK_HELD.clear()
    name = tmux.to_mindflock_tmux_name("sess")

    def write(ev, at):
        path = activity_markers.marker_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {"state": "clarify", "ts": int(at)}
        if ev:
            body["ev"] = ev
        path.write_text(json.dumps(body), encoding="utf-8")
        os.utime(path, (at, at))

    yield write
    agent_state._ASK_SEEN.clear()
    agent_state._ASK_HELD.clear()


def test_esc_in_the_terminal_ends_the_ask(probe, marker):  # noqa: F811
    """Esc fires no hook at all: the marker would say clarify until the next
    prompt. The dialog left and the box is back: over."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_frames(UP, ESCAPED), marker="clarify", marker_at=t0)
    assert at(t0 + 0.5) == "clarify"
    assert at(t0 + 1.0) != "clarify"


def _frames(*names):
    """A pane that shows ``names`` one capture after another (then the last)."""
    shown = [_screen(n) for n in names]
    n = {"i": -1}

    def next_frame():
        n["i"] = min(n["i"] + 1, len(shown) - 1)
        return shown[n["i"]]

    return next_frame


def test_an_allowed_command_running_is_not_waiting_on_you(probe, marker):  # noqa: F811
    """The measured case: the dialog was seen, then the allowed command runs
    with the marker still ``clarify`` (fresh, well inside the 45 s trust)."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_frames(UP, RUNNING), marker="clarify", marker_at=t0)
    assert at(t0 + 0.5) == "clarify"  # the dialog is up
    reading = at(t0 + 2.0)  # answered: the command runs
    assert reading != "clarify"
    assert reading == "working"  # Claude's own "esc to interrupt" line


def test_the_marker_alone_holds_no_ask_the_screen_has_dropped(
    probe, marker
):  # noqa: F811
    """No dialog was ever caught (answered between two captures): a
    PermissionRequest marker past its grace with the input box back is over."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_screen(RUNNING), marker="clarify", marker_at=t0)
    assert at(t0 + 1.0) == "clarify"  # a hook fires a beat before its dialog
    assert at(t0 + agent_state._ASK_UNSEEN_GRACE_S + 0.1) == "working"


def test_a_new_prompt_is_never_hidden_by_the_answered_one(probe, marker):  # noqa: F811
    """Two asks in a row: the first answered, the second's hook writes a new
    marker. Before its dialog is drawn it already reads clarify; drawn, too."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_frames(UP, RUNNING, RUNNING, UP), marker="clarify", marker_at=t0)
    assert at(t0 + 0.5) == "clarify"
    assert at(t0 + 2.0) == "working"  # the first is answered
    marker("PermissionRequest", t0 + 2.5)  # the next ask's hook
    assert at(t0 + 2.6) == "clarify"  # its dialog not drawn yet: still waits
    assert at(t0 + 2.9) == "clarify"  # drawn


def test_a_notification_after_a_refusal_does_not_bring_the_ask_back(
    probe, marker
):  # noqa: F811
    """Measured: ~8 s after a refused permission Claude fired a Notification
    hook (``clarify``, no event name) with no dialog on screen, and the row
    went back to "needs you" for half a minute."""
    t0 = 10_000.0
    marker("", t0)
    at = probe(_screen(RUNNING), marker="clarify", marker_at=t0)
    assert at(t0 + agent_state._ASK_UNSEEN_GRACE_OTHER_S + 0.1) != "clarify"


@pytest.mark.parametrize("name", ["claude2_redraw_glitch", "claude2_bash"])
def test_a_dialog_still_up_keeps_waiting_whatever_its_age(
    probe, marker, name
):  # noqa: F811
    """No input box under a dialog — parsed or not (a redraw glitch) — so the
    answered-check never fires while one is up."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_screen(name), marker="clarify", marker_at=t0)
    for dt in (0.5, 4.0, 20.0, 44.0):
        assert at(t0 + dt) == "clarify"


def test_no_input_box_is_no_proof(probe, marker, monkeypatch):  # noqa: F811
    """A frame without the CLI's box (a CLI that can't read its box, or one
    caught mid-redraw) changes nothing: the marker stays in charge."""
    from backend.providers.claude import ClaudeProvider

    monkeypatch.setattr(ClaudeProvider, "input_draft", lambda self, screen: None)
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_frames(UP, RUNNING), marker="clarify", marker_at=t0)
    assert at(t0 + 0.5) == "clarify"
    assert at(t0 + 5.0) == "clarify"


def test_the_seen_marks_are_forgotten_with_the_session():
    agent_state._ASK_SEEN["gone"] = (1, 2, 3)
    agent_state._ASK_HELD["gone"] = ((1, 2, 3), "x")
    agent_state.forget("gone")
    assert "gone" not in agent_state._ASK_SEEN
    assert "gone" not in agent_state._ASK_HELD
    agent_state._ASK_SEEN["gone2"] = (1, 2, 3)
    agent_state.prune(["other"])
    assert "gone2" not in agent_state._ASK_SEEN
    server._ACTIVITY_CACHE.pop("gone", None)


# --------------------------------------------------------------------------- #
# The opposite fault: a dialog no reader knows must not read idle at 45 s      #
# --------------------------------------------------------------------------- #
ODD_DIALOG = [
    "─" * 100,
    " Pick a colour scheme for the report",
    "",
    "   [ Light ]   [ Dark ]   [ Match the system ]",
    "",
    " ←/→ to move · Enter to pick",
]


def _odd(question="Pick a colour scheme for the report"):
    """A dialog no reader knows (the preview stub's "odd" layout: buttons in
    a row, arrows to move) where Claude's input box was, under a real
    transcript."""
    lines = _screen(RUNNING).splitlines()
    top = [ln for ln in lines if not ln.startswith("#!")][:-5]
    odd = list(ODD_DIALOG)
    odd[1] = " " + question
    return "\n".join(top + odd) + "\n"


def test_the_odd_screen_is_unknown_to_every_reader():
    from backend import providers

    p = providers.resolve("claude")
    s = _odd()
    assert not agent_state._dialog_parsed(p, s)
    assert not agent_state._dialog_at_bottom(p, s)
    assert p.input_draft(s) is None


def test_a_dialog_no_reader_knows_keeps_waiting_past_the_trust_window(
    probe, marker
):  # noqa: F811
    """F33 of the walk: the card showed the terminal, then 45 s in the stale
    clarify marker went to the pane, which read the still screen as idle —
    "Idle. Ready for your next message" with the dialog up, and the card
    left Needs you. The CLI's word, no input box and the same screen hold it."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_odd(), marker="clarify", marker_at=t0)
    readings = [at(t0 + 4.0 * i) for i in range(45)]  # 3 minutes, polled every 4 s
    assert set(readings) == {"clarify"}, readings


def test_the_held_dialog_lets_go_when_the_screen_changes(probe, marker):  # noqa: F811
    """It can't get stuck: past the trust window, any change at the bottom of
    the screen (answered there, the box back, another screen) hands it to
    the pane, and the box back reads at once."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    shown = {"s": _odd()}
    at = probe(lambda: shown["s"], marker="clarify", marker_at=t0)
    assert at(t0 + 10.0) == "clarify"
    assert at(t0 + 60.0) == "clarify"
    shown["s"] = _odd("Something else entirely")
    assert at(t0 + 64.0) != "clarify"
    # Back to the first frame: the hold went with the change, never restored.
    shown["s"] = _odd()
    assert at(t0 + 68.0) != "clarify"


def test_the_box_back_ends_the_held_dialog(probe, marker):  # noqa: F811
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    shown = {"s": _odd()}
    at = probe(lambda: shown["s"], marker="clarify", marker_at=t0)
    assert at(t0 + 10.0) == "clarify"
    assert at(t0 + 60.0) == "clarify"
    shown["s"] = _screen(RUNNING)
    assert at(t0 + 61.0) == "working"


def test_a_held_screen_seen_only_after_the_window_holds_nothing(
    probe, marker
):  # noqa: F811
    """The hold is what the screen showed while the CLI's word was fresh: a
    server that first looks at it past the window (a restart) proves
    nothing, and the pane decides as before."""
    t0 = 10_000.0
    marker("PermissionRequest", t0)
    at = probe(_odd(), marker="clarify", marker_at=t0)
    assert at(t0 + 60.0) != "clarify"
