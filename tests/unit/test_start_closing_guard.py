"""One guard for a title that is still closing, on every start path.

Close and Delete answer before the teardown has run (core.session_teardown).
A new session that took the same title in that moment would find its tmux
name taken, or have its state cleared by the old one's teardown. Create,
Reopen and Rename waited for it; the PR review, ticket, issue, epic, in-place
and copy starts did not. They all pass ``user_guards.check_start`` (or its
route twin ``refuse_create``) before their session exists, so the wait lives
there, once.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from pathlib import Path

import pytest

from backend.session import tmux
from backend.web.core import session_teardown as td
from backend.web.core import user_guards as ug

ROOT = Path(__file__).resolve().parents[2]


class _Pending:
    def __init__(self) -> None:
        self.finished = threading.Event()


@pytest.fixture
def closing(monkeypatch):
    """A teardown of "work" that is pending until the test finishes it."""
    rec = _Pending()
    name = tmux.to_mindflock_tmux_name("work")
    monkeypatch.setitem(td.ENDING, name, rec)

    def finish() -> None:
        td.ENDING.pop(name, None)
        rec.finished.set()

    yield finish
    finish()


def test_a_free_title_is_not_made_to_wait():
    assert td.start_refusal("nobody-closed-this") == ""
    assert td.start_refusal("") == ""


def test_a_closing_title_refuses_after_the_wait(closing):
    why = td.start_refusal("work", timeout=0.05)
    assert (
        why == "The last session called work is still closing. Try again in a moment."
    )


def test_a_start_waits_for_the_teardown_and_then_goes(closing):
    threading.Timer(0.1, closing).start()
    assert td.start_refusal("work", timeout=5) == ""


def test_check_start_denies_with_mindflocks_own_sentence(closing, monkeypatch):
    monkeypatch.setattr(td, "JOIN_TIMEOUT_S", 0.05)
    v = ug.check_start(title="work", repo="/r", agent="claude", source="ticket")
    assert v.allowed is False and v.event == ug.CLOSING
    # Not "refused by your guard hook": no hook decided this.
    assert v.message() == v.reason
    assert "still closing" in v.reason and "guard hook" not in v.message()


def test_check_start_lets_it_through_once_the_teardown_is_done(closing):
    threading.Timer(0.1, closing).start()
    v = ug.check_start(title="work", repo="/r", agent="claude", source="pr_review")
    assert v.allowed is True


def test_check_start_costs_nothing_when_nothing_is_closing(monkeypatch):
    def boom(*a, **k):  # the wait must not even be entered
        raise AssertionError("waited for a title that is not closing")

    monkeypatch.setattr(td, "wait", boom)
    assert ug.check_start(title="fresh", repo="", agent="claude").allowed is True


def test_the_route_twin_answers_409_closing(closing, monkeypatch):
    monkeypatch.setattr(td, "JOIN_TIMEOUT_S", 0.05)
    refusal, warnings = asyncio.run(
        ug.refuse_create(title="work", repo="/r", agent="claude", source="copy")
    )
    assert refusal is not None and refusal.status_code == 409
    body = json.loads(bytes(refusal.body))
    assert body["closing"] is True and "still closing" in body["error"]
    assert warnings == []


def test_the_route_twin_is_silent_for_a_free_title():
    refusal, warnings = asyncio.run(
        ug.refuse_create(title="fresh", repo="", agent="claude", source="copy")
    )
    assert refusal is None and warnings == []


# Every path that puts a new session into the registry, and the line that does
# it. Each must have asked the shared guard first, in the same function.
_START_PATHS = [
    ("backend/web/core/pr_review.py", "srv.ENGINE.instances[title] = inst"),
    ("backend/web/core/ticket_start.py", "srv.ENGINE.instances[title] = inst"),
    ("backend/web/core/issue_start.py", "srv.ENGINE.instances[title] = inst"),
    ("backend/web/core/epic_start.py", "srv.ENGINE.instances[title] = inst"),
    ("backend/web/core/flight_driver.py", "srv.ENGINE.instances[name] = inst"),
    ("backend/web/core/session_create.py", "srv.ENGINE.instances[title] = inst"),
    ("backend/web/server.py", "ENGINE.instances[new_title] = inst"),  # copy
    ("backend/web/server.py", "ENGINE.instances[open_title] = inst"),  # reopen a folder
]


@pytest.mark.parametrize("path,line", _START_PATHS)
def test_every_start_path_asks_the_guard_before_it_registers(path, line):
    src = (ROOT / path).read_text()
    at = src.index(line)
    head = src[:at]
    # The enclosing top-level function: from its "def" to the registry line.
    start = max(head.rfind("\ndef "), head.rfind("\nasync def "))
    body = head[start:]
    assert re.search(r"_user_guards\.(check_start|refuse_create)\(", body), path


def test_the_in_place_adopt_asks_the_guard_before_the_agent_starts():
    # It registers its (unique, never a closing) title first and asks in its
    # background start, before inst.Start.
    src = (ROOT / "backend/web/server.py").read_text()
    body = src[src.index("def _create_inplace_session(") :]
    body = body[: body.index("\n\n\n")]
    assert "_unique_title(" in body
    assert body.index("_user_guards.check_start(") < body.index("inst.Start")


def test_the_title_pickers_treat_a_closing_title_as_taken():
    src = (ROOT / "backend/web/server.py").read_text()
    body = src[src.index("def _unique_title(") :][:700]
    assert "_session_teardown.pending(name)" in body
