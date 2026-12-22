"""The state tick does not parse a screen it parsed the pass before.

``agent_state._dialog_parsed`` is asked of every session's visible screen on
every pass; an unchanged screen answers from its last verdict. The verdict is
tied to the provider object and its parse function, so a different provider,
a reloaded one or a patched parser is parsed afresh.
"""

from __future__ import annotations

import pytest

from backend.web.core import agent_state


class _Provider:
    def __init__(self, found=True):
        self.calls = 0
        self.found = found

    def parse_dialog(self, text):
        self.calls += 1
        return {"options": [{"key": "1"}]} if self.found else None


@pytest.fixture(autouse=True)
def _clean():
    agent_state._PARSED_MEMO.clear()
    yield
    agent_state._PARSED_MEMO.clear()


def test_an_unchanged_screen_is_parsed_once():
    p = _Provider()
    assert agent_state._dialog_parsed(p, "Do you want to proceed?\n> 1. Yes") is True
    assert agent_state._dialog_parsed(p, "Do you want to proceed?\n> 1. Yes") is True
    assert agent_state._dialog_parsed(p, "Do you want to proceed?\n> 1. Yes") is True
    assert p.calls == 1


def test_a_screen_with_no_dialog_is_remembered_too():
    p = _Provider(found=False)
    assert agent_state._dialog_parsed(p, "> ") is False
    assert agent_state._dialog_parsed(p, "> ") is False
    assert p.calls == 1


def test_a_changed_screen_is_parsed_again():
    p = _Provider()
    agent_state._dialog_parsed(p, "one")
    agent_state._dialog_parsed(p, "two")
    agent_state._dialog_parsed(p, "one")
    assert p.calls == 2


def test_another_provider_parses_the_same_screen_itself():
    a, b = _Provider(found=True), _Provider(found=False)
    assert agent_state._dialog_parsed(a, "same") is True
    assert agent_state._dialog_parsed(b, "same") is False
    assert (a.calls, b.calls) == (1, 1)


def test_a_patched_parser_is_not_answered_from_the_old_one(monkeypatch):
    p = _Provider(found=True)
    assert agent_state._dialog_parsed(p, "same") is True
    monkeypatch.setattr(p, "parse_dialog", lambda text: None)
    assert agent_state._dialog_parsed(p, "same") is False


def test_a_parser_that_raises_is_no_evidence_and_is_not_remembered():
    p = _Provider()
    boom = {"on": True}

    def parse(text):
        if boom["on"]:
            raise ValueError("bad screen")
        return {"options": [1]}

    p.parse_dialog = parse
    assert agent_state._dialog_parsed(p, "x") is False
    boom["on"] = False
    assert agent_state._dialog_parsed(p, "x") is True


def test_the_memo_is_bounded():
    p = _Provider()
    for i in range(agent_state._PARSED_MEMO_MAX + 10):
        agent_state._dialog_parsed(p, "screen %d" % i)
    assert len(agent_state._PARSED_MEMO) <= agent_state._PARSED_MEMO_MAX
