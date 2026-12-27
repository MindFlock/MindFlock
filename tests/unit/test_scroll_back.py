"""A terminal scrolled back in tmux (core.scroll_back; judge 3, newcomer
finding 7): the pane is told, typing leaves the scroll-back before its keys
land (first letter included), a lone Escape only leaves, and keys that move
through the scroll-back stay in it."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from backend.web.core import scroll_back as sb


class FakeTmux:
    def __init__(self, in_mode: bool) -> None:
        self.in_mode = in_mode
        self.calls: list = []

    def __call__(self, *args: str):
        self.calls.append(args)
        if args[0] == "display-message":
            return SimpleNamespace(
                returncode=0, stdout="1\n" if self.in_mode else "0\n"
            )
        if args[:1] == ("send-keys",) and "cancel" in args:
            self.in_mode = False
        return SimpleNamespace(returncode=0, stdout="")


@pytest.fixture
def tmux(monkeypatch):
    fake = FakeTmux(in_mode=True)
    monkeypatch.setattr(sb, "_tmux", fake)
    return fake


def _watch(told: list) -> sb.ScrollBack:
    return sb.ScrollBack("csv-export", told.append)


def test_mouse_reports_and_moving_keys_are_told_apart_from_typing():
    assert sb.is_mouse(b"\x1b[<64;10;5M")
    assert sb.is_mouse(b"\x1b[<64;10;5M\x1b[<64;10;5M\x1b[<65;3;4m")
    assert sb.is_mouse(b"\x1b[M`!!")
    assert not sb.is_mouse(b"h")
    assert not sb.is_mouse(b"\x1b[<64;10;5Mh")
    for key in (b"\x1b[A", b"\x1bOB", b"\x1b[5~", b"\x1b[6~", b"\x1b[H", b"\x1b[1;2A"):
        assert sb.moves(key), key
    for key in (b"h", b"\r", b"\x7f", b"\x1b", b"\x1bOQ", b"hello"):
        assert not sb.moves(key), key


def test_typing_while_scrolled_back_leaves_first_and_keeps_the_first_letter(tmux):
    told: list = []
    w = _watch(told)
    w.check()
    assert w.back and told == [{"type": "scroll", "back": True}]
    assert asyncio.run(w.before(b"h")) is True
    # The pane left the scroll-back BEFORE the letter was let through.
    assert ("send-keys", "-t", "=csv-export:", "-X", "cancel") in tmux.calls
    assert not tmux.in_mode and not w.back
    assert told[-1] == {"type": "scroll", "back": False}
    # Live now: the next letters pass with no more tmux calls.
    n = len(tmux.calls)
    assert asyncio.run(w.before(b"i")) is True
    assert len(tmux.calls) == n


def test_a_lone_escape_only_leaves_and_moving_keys_stay(tmux):
    told: list = []
    w = _watch(told)
    w.check()
    assert asyncio.run(w.before(b"\x1b[A")) is True
    assert tmux.in_mode and w.back, "an arrow moves through the scroll-back"
    assert asyncio.run(w.before(b"\x1b")) is False
    assert not tmux.in_mode and not w.back


def test_a_stale_reading_is_read_again_before_a_key(tmux):
    told: list = []
    w = _watch(told)
    # Never read (another window scrolled the pane back): the key reads first.
    assert asyncio.run(w.before(b"q")) is True
    assert tmux.calls[0][0] == "display-message"
    assert not tmux.in_mode


def test_live_and_terminal_replies(tmux):
    told: list = []
    w = _watch(told)
    w.check()
    # tmux's probes answered by the terminal never leave the scroll-back.
    assert asyncio.run(w.before(b"\x1b[?1;2c")) is True
    assert tmux.in_mode
    asyncio.run(w.live())
    assert not tmux.in_mode and told[-1] == {"type": "scroll", "back": False}


def test_nothing_is_told_when_nothing_changed(monkeypatch):
    fake = FakeTmux(in_mode=False)
    monkeypatch.setattr(sb, "_tmux", fake)
    told: list = []
    w = _watch(told)
    w.check()
    w.check()
    assert told == []


def test_the_terminal_socket_runs_every_input_through_it():
    import inspect

    from backend.web import server

    src = inspect.getsource(server.terminal_ws)
    assert "scroll = _scroll_back.ScrollBack(name, _tell).start()" in src
    assert src.count("await deliver(") == 3
    assert 'j.get("type") == "live"' in src
    assert "scroll.close," in src
