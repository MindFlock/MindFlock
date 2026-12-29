"""The rows' ``draft`` — unsent text in an idle agent's input box ("Writing…").

* :meth:`ClaudeProvider.input_draft` on real ``capture-pane -e`` screens
  (tests/fixtures/claude_input_box): typed text counts, the dim placeholder
  (``Try "…"``) and a dim suggested next prompt do not, nor does an empty box;
* :func:`dialogs.undimmed_text`: SGR 2 hides text, a colour's own numbers
  (``38;5;2``) are not the dim attribute;
* :func:`core.draft.for_row`: the gating (idle only, typed within the hour,
  quiet for 5 s, a provider that can read its box) and that the answer is
  kept — one capture — until the last-input stamp moves.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.providers import dialogs
from backend.providers.base import BaseProvider
from backend.providers.claude import ClaudeProvider
from backend.web.core import draft

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "claude_input_box"


def _screen(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name, held",
    [
        ("typed.ans", True),
        ("typed_wrapped.ans", True),
        ("placeholder.ans", False),
        ("suggestion.ans", False),
        ("empty.ans", False),
        ("empty_gray_glyph.ans", False),
    ],
)
def test_claude_reads_typed_text_not_placeholders(name, held):
    assert ClaudeProvider().input_draft(_screen(name)) is held


def test_claude_no_box_is_unknown():
    assert ClaudeProvider().input_draft("") is None
    assert ClaudeProvider().input_draft("just some output\n$ \n") is None


def test_base_provider_cannot_tell():
    assert BaseProvider().input_draft(_screen("typed.ans")) is None


def test_undimmed_text():
    assert dialogs.undimmed_text("\x1b[39m❯\xa0\x1b[2mTry it\x1b[0m") == "❯\xa0"
    assert dialogs.undimmed_text("a\x1b[2mb\x1b[22mc") == "ac"
    # 38;5;2 is a colour (green), not the dim attribute.
    assert dialogs.undimmed_text("\x1b[38;5;2mtyped\x1b[39m") == "typed"
    assert dialogs.undimmed_text("\x1b[38;2;1;2;3mrgb") == "rgb"


class _Inst:
    Program = "claude"


class _Cap:
    def __init__(self, screen):
        self.screen = screen
        self.calls = 0

    def __call__(self, title):
        self.calls += 1
        return self.screen


NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _fresh_memo():
    draft._MEMO.clear()
    yield
    draft._MEMO.clear()


def test_typed_and_quiet_is_a_draft():
    cap = _Cap(_screen("typed.ans"))
    got = draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap)
    assert got == {"at": NOW - 8}
    assert cap.calls == 1


def test_placeholder_is_no_draft():
    cap = _Cap(_screen("placeholder.ans"))
    assert draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap) is None


@pytest.mark.parametrize(
    "activity, typed_ago",
    [
        ("working", 8),  # mid-turn: Working wins, no capture
        ("clarify", 8),
        ("offline", 8),
        ("idle", 2),  # still typing: under the 5 s quiet
        ("idle", 2 * 3600),  # typed long ago: not this person's draft
    ],
)
def test_gated_sessions_never_capture(activity, typed_ago):
    cap = _Cap(_screen("typed.ans"))
    assert (
        draft.for_row("a", _Inst(), activity, NOW - typed_ago, now=NOW, capture=cap)
        is None
    )
    assert cap.calls == 0


def test_never_typed_never_captures():
    cap = _Cap(_screen("typed.ans"))
    assert draft.for_row("a", _Inst(), "idle", 0.0, now=NOW, capture=cap) is None
    assert cap.calls == 0


def test_provider_that_cannot_read_its_box_never_captures(monkeypatch):
    from backend import providers

    monkeypatch.setattr(providers, "resolve", lambda program: BaseProvider())
    cap = _Cap(_screen("typed.ans"))
    assert draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap) is None
    assert cap.calls == 0


def test_answer_is_kept_until_the_stamp_moves():
    cap = _Cap(_screen("typed.ans"))
    for dt in (0, 4, 8):
        assert draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW + dt, capture=cap)
    assert cap.calls == 1
    # Submitted/cleared: new input moves the stamp, the box is read again.
    cap.screen = _screen("empty.ans")
    assert (
        draft.for_row("a", _Inst(), "idle", NOW + 1, now=NOW + 9, capture=cap) is None
    )
    assert cap.calls == 2


def test_kept_answer_is_rechecked():
    cap = _Cap(_screen("typed.ans"))
    draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap)
    draft.for_row(
        "a", _Inst(), "idle", NOW - 8, now=NOW + draft.RECHECK_S + 1, capture=cap
    )
    assert cap.calls == 2


def test_failed_capture_is_no_draft():
    cap = _Cap(None)
    assert draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap) is None


def test_input_takes_the_draft_off_the_published_row(monkeypatch):
    from backend.web.core import events

    rows = [{"title": "a", "draft": {"at": NOW - 8}}, {"title": "b", "draft": None}]
    patched = []
    monkeypatch.setattr(events, "sessions_snapshot", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(
        events, "patch_session_snapshot", lambda t, row: patched.append((t, row))
    )
    cap = _Cap(_screen("typed.ans"))
    assert draft.for_row("a", _Inst(), "idle", NOW - 8, now=NOW, capture=cap)
    draft.note_input("a")
    assert patched == [("a", {"title": "a", "draft": None})]
    # Once: a second keystroke has nothing left to take off.
    draft.note_input("a")
    assert len(patched) == 1
    # A session that never showed Writing… costs no snapshot read.
    monkeypatch.setattr(events, "sessions_snapshot", lambda: pytest.fail("read"))
    draft.note_input("b")


def test_human_input_reaches_the_draft(monkeypatch):
    from backend.web import server
    from backend.web.core import state_events

    monkeypatch.setattr(server, "_HUMAN_INPUT_AT", {})
    seen = []
    monkeypatch.setattr(draft, "note_input", seen.append)
    state_events._note_human_input("some-title")
    assert seen == ["some-title"]


#: Claude Code 2.1.358's box, as captured on a light theme: the suggested next
#: prompt in a middle grey, not dim.
_RULE = "\x1b[38;5;245m" + "─" * 40 + "\x1b[39m"


def _box(line: str) -> str:
    return "\n".join(["● Done.", _RULE, line, _RULE, "  ? for shortcuts"])


@pytest.mark.parametrize(
    "line, held",
    [
        ("\x1b[39m❯\xa0\x1b[38;5;240mswitch test two: say MANGO\x1b[39m", False),
        ("\x1b[39m❯\xa0\x1b[38;5;246mrun the tests\x1b[39m", False),
        ("\x1b[39m❯\xa0\x1b[38;2;153;153;153mrun the tests\x1b[39m", False),
        ("\x1b[39m❯\xa0\x1b[90mrun the tests\x1b[39m", False),
        ("\x1b[38;5;240m❯\xa0\x1b[39m", False),
        ("\x1b[39m❯\xa0run the tests", True),
        ("\x1b[38;5;240m❯\xa0\x1b[39mrun the tests", True),
        # A typed command is drawn in a colour, and typed words before or
        # after something grey still count.
        ("\x1b[39m❯\xa0\x1b[38;5;153m/compact\x1b[39m", True),
        ("\x1b[39m❯\xa0\x1b[38;2;87;105;247m/compact\x1b[39m", True),
        ("\x1b[39m❯\xa0/model \x1b[38;5;240m[model]\x1b[39m", True),
        ("\x1b[39m❯\xa0[Pasted text #1 +39 lines]", True),
        ("\x1b[39m❯\xa0@READ", True),
        ("\x1b[39m❯\xa0\x1b[2mwrite the fruit quiz\x1b[0m", False),
        ("\x1b[39m❯\xa0\x1b[38;5;255mwhite words\x1b[39m", True),
        ("\x1b[39m❯\xa0\x1b[38;5;232mblack words\x1b[39m", True),
    ],
)
def test_a_grey_suggestion_is_no_draft(line, held):
    """A move waited, and Bring back was refused, for words nobody typed."""
    assert ClaudeProvider().input_draft(_box(line)) is held


def test_grey_counts_as_text_unless_asked():
    assert dialogs.undimmed_text("\x1b[38;5;240mgrey\x1b[39m") == "grey"
