"""A sleeping session the queue wakes gets its prompt as soon as its CLI
shows its provider's own ready sign (``send_outcome.takes_prompt``: a
declared ``[launch] ready_pattern``, or its box reader), not after the boot
grace and the idle dwell (20 s + 12 s: 42 to 45 s from send to typed with a
real agent). The caps stay the fallback: a CLI that never shows its sign,
or has none, is typed into no sooner than before.

The drain runs on a fake clock, one pass a second, against an invented
session (never real tmux)."""

from __future__ import annotations

import datetime as _dt

import pytest

from backend.web.core import prompt_queue as pq
from backend.web.core import queue_driver as qd
from tests.unit.test_prompt_queue import drain, qfile  # noqa: F401

LOADING = "Aider v0.86.2\nModel: openai/mock with whole edit format\n"
READY = LOADING + "─" * 40 + "\n> \n"
T0 = 1_900_000_000.0  # the wake


@pytest.fixture
def woken(drain, monkeypatch):
    """d1 was created a day ago and woken by the queue at T0; the drain
    reads idle; ``clock[0]`` is now; ``screen(now)`` is what its pane shows."""
    server, sent = drain
    inst = server.ENGINE.instances["d1"]
    monkeypatch.setattr(
        inst, "CreatedAt", _dt.datetime.fromtimestamp(T0 - 86400, _dt.timezone.utc)
    )
    monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
    monkeypatch.setattr(qd, "_start_thread", lambda fn, *a: None)
    clock = [T0]
    monkeypatch.setattr(qd.time, "time", lambda: clock[0])
    state = {"screen": lambda now: LOADING}
    monkeypatch.setattr(
        server._agent_io,
        "capture_screen",
        lambda n, colors=False, back=0: (state["screen"](clock[0]), None),
    )
    server._QUEUE_STATE["d1"] = {
        "armed": True,
        "sent_at": 0.0,
        "rebooted_at": T0,
        "idle_since": None,
    }

    def run(program, screen, until=90):
        """Drain once a second from T0 until the prompt is typed → seconds
        from the wake to the send (None: not by ``until``)."""
        monkeypatch.setattr(inst, "Program", program)
        state["screen"] = screen
        pq.enqueue("d1", "the queued words")
        for s in range(0, until + 1):
            clock[0] = T0 + s
            server._drain_one_queue("d1")
            if sent:
                return s
        return None

    return run, sent


def test_a_cli_ready_at_three_seconds_gets_it_at_three_seconds(woken):
    run, sent = woken
    took = run("aider", lambda now: READY if now - T0 >= 3 else LOADING)
    assert took == 3
    assert sent == ["the queued words"]


def test_a_cli_that_never_shows_its_sign_waits_no_less_than_before(woken):
    run, sent = woken
    took = run("aider", lambda now: LOADING)
    # Never before both caps; at the ready gate's own cap (60 s), as before.
    assert took is not None
    assert took >= qd._QUEUE_BOOT_GRACE + qd._QUEUE_IDLE_SETTLE
    assert took == qd._QUEUE_READY_WAIT


def test_a_cli_with_no_sign_keeps_the_caps(woken):
    run, sent = woken
    took = run("codex", lambda now: READY)  # a ">" on screen means nothing here
    # The boot grace, then the idle dwell from its first idle sighting.
    assert took == qd._QUEUE_BOOT_GRACE + qd._QUEUE_IDLE_SETTLE


def test_a_session_typed_into_since_the_wake_settles_as_before(woken, drain):
    server, _sent = drain
    run, sent = woken
    server._QUEUE_STATE["d1"]["sent_at"] = T0 + 0.5  # something went in after
    took = run("aider", lambda now: READY)
    assert took >= qd._QUEUE_BOOT_GRACE + qd._QUEUE_IDLE_SETTLE


def test_never_raises(woken, drain, monkeypatch):
    server, _sent = drain

    def boom(n):
        raise RuntimeError("no pane")

    monkeypatch.setattr(server._agent_io, "capture_screen", boom)
    rec = dict(server._QUEUE_STATE["d1"])
    assert qd._woke_ready(server.ENGINE.instances["d1"], "d1", rec, T0 + 1) is False


# --------------------------------------------------------------------------- #
# A CLI with no pattern, read by its own box reader (claude.py, goose's
# input_prompt): the screens of claude 2.1.358 and the captured goose boxes
# --------------------------------------------------------------------------- #
_GREY, _OFF = "\x1b[38;5;240m", "\x1b[39m"
_RULE = "\x1b[38;5;245m" + "─" * 60 + _OFF


def _claude(box: str) -> str:
    return "\n".join(["⏺ Done.", "", _RULE, box, _RULE, "  ⏵⏵ auto mode on"])


CLAUDE_EMPTY = _claude(_OFF + "❯\xa0" + _GREY + 'Try "fix typecheck errors"' + _OFF)
CLAUDE_BARE = _claude(_GREY + "❯\xa0" + _OFF)  # after a turn: no placeholder
CLAUDE_DRAFT = _claude(_OFF + "❯\xa0half a thought")
CLAUDE_TRUST = "\n".join(
    [
        _RULE,
        " Trust this repository?",
        " ❯ No, exit",
        "   Yes, I trust this repository",
        " enter to confirm · esc to cancel",
    ]
)
CLAUDE_RESUMING = "❯ Reply with only the word PEAR\n\n⏺ PEAR\n"  # history only


def _data(name: str) -> str:
    from pathlib import Path

    return (Path(__file__).parent / "data" / "input_box" / name).read_text()


@pytest.mark.parametrize(
    "program,screen,want",
    [
        ("claude", CLAUDE_EMPTY, True),
        ("claude", CLAUDE_BARE, True),
        ("claude", CLAUDE_DRAFT, False),  # a person's words: not for typing
        ("claude", CLAUDE_TRUST, False),  # a menu: typing would pick a row
        ("claude", CLAUDE_RESUMING, False),  # no box drawn yet
        ("claude", "", None),  # no screen: can't tell
        ("goose", "goose_empty.ansi", True),
        ("goose", "goose_typed.ansi", False),
        ("aider", READY, True),  # its pattern; its box reader finds no draft
        ("aider", LOADING, False),
        ("codex", READY, None),  # no sign at all
    ],
)
def test_one_answer_to_can_it_take_a_prompt(monkeypatch, program, screen, want):
    from backend import providers
    from backend.web.core import agent_io
    from backend.web.core import send_outcome as so

    if screen.endswith(".ansi"):
        screen = _data(screen)
    monkeypatch.setattr(
        agent_io,
        "capture_screen",
        lambda n, colors=False, back=0: (screen, None if screen else "gone"),
    )
    assert so.takes_prompt(providers.resolve(program), "d1") is want


def _relaunched(last_run: str, this_run: str = "") -> str:
    """A relaunched pane: the last run's output as a relaunch prints it
    (scrollback_store.render_replay: dimmed, under a divider), then what this
    run's agent has drawn so far."""
    from backend.web.core import scrollback_store

    return scrollback_store.render_replay(last_run, 1_900_000_000.0) + this_run


@pytest.mark.parametrize(
    "program,screen,want",
    [
        # Only the last run's box: the CLI is still starting.
        ("claude", _relaunched(CLAUDE_EMPTY), False),
        ("claude", _relaunched(CLAUDE_EMPTY, "Loading…\n"), False),
        ("claude", _relaunched(CLAUDE_EMPTY, CLAUDE_EMPTY), True),
        ("claude", _relaunched(CLAUDE_EMPTY, CLAUDE_DRAFT), False),
        ("aider", _relaunched(READY), False),
        ("aider", _relaunched(READY, LOADING), False),
        ("aider", _relaunched(LOADING, READY), True),
        ("codex", _relaunched(READY), None),  # still no sign at all
    ],
)
def test_the_last_runs_box_above_the_divider_is_not_this_runs(
    monkeypatch, program, screen, want
):
    """Found with a stub agent: a relaunch prints the last run's output, its
    empty box at the bottom, and a CLI that had not drawn its own yet read
    ready and was typed into while it started."""
    from backend import providers
    from backend.providers import dialogs
    from backend.web.core import agent_io
    from backend.web.core import send_outcome as so

    plain = "\n".join(dialogs.strip_ansi(ln) for ln in screen.split("\n"))
    monkeypatch.setattr(
        agent_io,
        "capture_screen",
        lambda n, colors=False, back=0: (screen if colors else plain, None),
    )
    assert so.takes_prompt(providers.resolve(program), "d1") is want


def test_this_run_cuts_at_the_last_divider():
    from backend.web.core import scrollback_store as sb

    twice = _relaunched(_relaunched("older"), "now\n")
    assert sb.this_run(twice) == ("\nnow\n", True)  # its blank line kept
    assert sb.this_run("no divider\n") == ("no divider\n", False)
    assert sb.REPLAY_MARK in sb.render_replay("x", 0.0)


def test_claude_declares_no_pattern_its_box_reader_is_its_sign():
    """One sign per question: a pattern for claude could not tell a draft
    from an empty box (both show "❯" + no-break space), and Home's agent
    reads the same box with the same reader."""
    from backend import providers
    from backend.web.core import send_outcome as so

    claude = providers.resolve("claude")
    assert so.ready_pattern_of(claude) == "" and claude.reads_input_box()


def test_a_woken_claude_gets_it_once_its_box_is_drawn(woken):
    run, sent = woken
    took = run("claude", lambda now: CLAUDE_EMPTY if now - T0 >= 2 else CLAUDE_RESUMING)
    assert took == 2 and sent == ["the queued words"]


def test_a_woken_claude_with_a_draft_in_its_box_is_not_typed_into_early(woken):
    run, sent = woken
    took = run("claude", lambda now: CLAUDE_DRAFT)
    assert took is None or took >= qd._QUEUE_BOOT_GRACE + qd._QUEUE_IDLE_SETTLE


def test_a_woken_goose_gets_it_once_its_box_is_drawn(woken):
    run, sent = woken
    empty = _data("goose_empty.ansi")
    took = run("goose", lambda now: empty if now - T0 >= 4 else LOADING)
    assert took == 4
