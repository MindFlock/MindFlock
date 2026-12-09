"""The first prompt a plain session's queue types into a CLI that takes none
at launch (aider, goose, kimi, hermes…): it waits for the CLI's declared
input box (``[launch] ready_pattern``), and when its Enter did not take — the
draft still in the box, the screen still — Enter is pressed once more.

The queue path had neither: it typed on the first settled "idle" (a CLI
that sits still while loading reads idle) and pressed Enter once.
"""

from __future__ import annotations

import datetime as _dt
import time

import pytest

from backend.web.core import prompt_queue as pq
from backend.web.core import queue_driver as qd
from tests.unit.test_prompt_queue import drain, qfile  # noqa: F401

LOADING = "Aider v0.86.2\nModel: openai/mock with whole edit format\n"
READY = LOADING + "─" * 40 + "\n> \n"


@pytest.fixture
def aider(drain, monkeypatch):
    """d1 runs aider, launched 10 s ago; the drain reads idle; the screen is
    whatever ``shown[0]`` says; started retry threads are recorded."""
    server, sent = drain
    inst = server.ENGINE.instances["d1"]
    monkeypatch.setattr(inst, "Program", "aider")
    monkeypatch.setattr(
        inst,
        "CreatedAt",
        _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=10),
    )
    monkeypatch.setattr(server, "_agent_activity", lambda i, t: "idle")
    shown = [LOADING]
    monkeypatch.setattr(server._agent_io, "capture_screen", lambda n: (shown[0], None))
    started = []
    monkeypatch.setattr(qd, "_start_thread", lambda fn, *a: started.append((fn, a)))
    return server, sent, shown, started


def test_waits_for_the_input_box(aider):
    server, sent, shown, _ = aider
    pq.enqueue("d1", "the ticket")
    server._drain_one_queue("d1")
    assert sent == []  # idle, settled — but the box is not drawn yet
    shown[0] = READY
    server._drain_one_queue("d1")
    assert sent == ["the ticket"]


def test_types_anyway_once_the_wait_is_over(aider, monkeypatch):
    server, sent, shown, _ = aider
    monkeypatch.setattr(
        server.ENGINE.instances["d1"],
        "CreatedAt",
        _dt.datetime.now(_dt.timezone.utc)
        - _dt.timedelta(seconds=qd._QUEUE_READY_WAIT + 1),
    )
    pq.enqueue("d1", "the ticket")
    server._drain_one_queue("d1")
    assert sent == ["the ticket"]  # a pattern that never shows holds 60 s at most


def test_a_cli_without_a_pattern_is_not_held(aider, monkeypatch):
    server, sent, shown, _ = aider
    monkeypatch.setattr(server.ENGINE.instances["d1"], "Program", "goose")
    pq.enqueue("d1", "the ticket")
    server._drain_one_queue("d1")
    assert sent == ["the ticket"]


def test_a_failed_capture_is_no_evidence(aider, monkeypatch):
    server, sent, shown, _ = aider
    monkeypatch.setattr(server._agent_io, "capture_screen", lambda n: (None, "gone"))
    pq.enqueue("d1", "the ticket")
    server._drain_one_queue("d1")
    assert sent == ["the ticket"]


def test_the_first_send_schedules_one_check_the_second_none(aider):
    server, sent, shown, started = aider
    shown[0] = READY
    pq.enqueue("d1", "first ticket line")
    pq.enqueue("d1", "second")
    server._drain_one_queue("d1")
    assert sent == ["first ticket line"]
    assert [(fn, a) for fn, a in started] == [
        (qd._confirm_submitted, ("agent_d1", "first ticket line", "aider"))
    ]
    rec = server._QUEUE_STATE["d1"]
    # Sent after the launch (10 s ago), past the 8 s send cooldown.
    rec["armed"], rec["sent_at"] = True, time.time() - 9
    server._drain_one_queue("d1")
    assert sent == ["first ticket line", "second"]
    assert len(started) == 1


def test_a_cli_with_a_prompt_argument_gets_no_check(aider, monkeypatch):
    """claude's first prompt is its launch argument: a queued one is a later
    turn, typed by the queue as always."""
    server, sent, shown, started = aider
    monkeypatch.setattr(server.ENGINE.instances["d1"], "Program", "claude")
    pq.enqueue("d1", "a later turn")
    server._drain_one_queue("d1")
    assert sent == ["a later turn"] and started == []


# --------------------------------------------------------------------------- #
# _confirm_submitted: the one Enter retry
# --------------------------------------------------------------------------- #
TICKET = "Fix the login bug in auth.py\nand add a regression test for it"
STUCK = READY.replace(
    "> \n", "> Fix the login bug in auth.py\nand add a regression test for it\n"
)


@pytest.fixture
def retry(monkeypatch):
    from backend.web import server

    screens: list = []
    monkeypatch.setattr(
        server._agent_io, "capture_screen", lambda n: (screens.pop(0), None)
    )
    monkeypatch.setattr(qd.time, "sleep", lambda s: None)
    keys = []
    monkeypatch.setattr(
        server, "_send_to_agent", lambda n, t, submit=True: keys.append((n, t)) or True
    )
    return screens, keys


def test_still_in_the_box_and_still_gets_one_enter(retry):
    screens, keys = retry
    screens[:] = [STUCK, STUCK]
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == [("agent_d1", "")]  # an Enter, no text


def test_taken_prompt_gets_nothing(retry):
    screens, keys = retry
    screens[:] = [READY]  # the box is empty: it went in
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == []


def test_a_screen_that_moves_is_a_cli_at_work(retry):
    """The prompt echoed into the transcript, a spinner below it."""
    screens, keys = retry
    screens[:] = [STUCK + "⠋ Thinking", STUCK + "⠙ Thinking"]
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == []


def test_a_short_prompt_is_no_evidence(retry):
    screens, keys = retry
    screens[:] = ["> go\n", "> go\n"]
    qd._confirm_submitted("agent_d1", "go", "aider")
    assert keys == []


def test_never_into_a_dialog(retry, monkeypatch):
    from backend import providers

    screens, keys = retry
    screens[:] = [STUCK, STUCK]
    prov = providers.resolve("aider")
    monkeypatch.setattr(type(prov), "dialog_on_screen", lambda self, s: True)
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == []


def test_a_provider_that_reads_its_box_decides(retry, monkeypatch):
    from backend import providers

    screens, keys = retry
    prov = providers.resolve("aider")
    monkeypatch.setattr(type(prov), "input_holds", lambda self, s, t: False)
    screens[:] = [STUCK, STUCK]
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == []  # it says the box is empty, whatever the text shows
    monkeypatch.setattr(type(prov), "input_holds", lambda self, s, t: True)
    screens[:] = ["anything", "anything"]
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == [("agent_d1", "")]


def test_never_raises(retry, monkeypatch):
    screens, keys = retry  # an empty list: capture raises IndexError
    qd._confirm_submitted("agent_d1", TICKET, "aider")
    assert keys == []
