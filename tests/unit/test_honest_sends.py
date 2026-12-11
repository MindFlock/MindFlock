"""Honest sends, end states and spawn intent.

Pinned:

* core.send_outcome — the landed check (provider proof, fresh fragment, a
  prompt already on screen proves nothing), the poll cap, the ready pattern
  read in Python, the unconfirmed record that self-clears when the agent
  works, and the two continuation prompts (safe to send twice, attributed).
* core.agent_sessions._send_to_agent — still True, Enter still pressed; the
  outcome is ``unconfirmed`` when the text never shows, ``sent`` when it does.
* core.queue_driver._ready_for_prompt — holds a provider with a ready
  pattern until its box shows, gives up after the cap, never holds one
  without a pattern.
* core.agent_io "Honest end states" — stopped by you, can't confirm.
* core.spawn_intent + core.launch_gate — a person's start never queues; a
  refused automatic restore is recorded and held with its resume command.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend import memory_pressure
from backend.web.core import agent_io, agent_sessions, held, send_outcome, spawn_intent
from backend.web.core import launch_gate as gate
from backend.web.core import queue_driver

GiB = 1024**3


@pytest.fixture(autouse=True)
def _clean():
    send_outcome._reset_for_tests()
    with agent_io._STOPPED_LOCK:
        agent_io._STOPPED.clear()
    yield
    send_outcome._reset_for_tests()
    with agent_io._STOPPED_LOCK:
        agent_io._STOPPED.clear()


# --------------------------------------------------------------------------- #
# send_outcome
# --------------------------------------------------------------------------- #
def test_text_landed_needs_fresh_evidence():
    text = "please run the whole test suite now"
    frag = send_outcome.fragment(text)
    assert frag and " " not in frag
    assert (
        send_outcome.text_landed("> please run the whole test suite now", text, "")
        is True
    )
    # Already on screen from an earlier turn: no proof.
    old = "│ > please run the whole test suite now │"
    assert send_outcome.text_landed(old, text, old) is False
    # Provider proof wins even when the fragment is wrapped away.
    assert send_outcome.text_landed("garbled", text, "", holds=True) is True
    assert send_outcome.text_landed(None, text, "") is False
    # A long paste collapsed to a placeholder, new on this screen.
    assert (
        send_outcome.text_landed(
            "> [Pasted text #2 +40 lines]", text, "[Pasted text #1 +3 lines]"
        )
        is True
    )
    assert send_outcome.text_landed("> [Pasted Content 1234 chars]", text, "") is True
    assert (
        send_outcome.text_landed(
            "[Pasted text #1 +3 lines]", text, "[Pasted text #1 +3 lines]"
        )
        is False
    )
    # Box frames and wrapping whitespace don't defeat the match.
    assert (
        send_outcome.text_landed(
            "│ > please run the whole test │\n│ suite now │", text, ""
        )
        is True
    )


def test_wait_landed_polls_then_gives_up_without_raising():
    screens = iter([None, "nothing yet", "> hi there friend"])
    slept = []
    assert (
        send_outcome.wait_landed(
            lambda: next(screens), "hi there friend", "", sleep=slept.append
        )
        is True
    )
    assert slept == [send_outcome.POLL_S, send_outcome.POLL_S]

    def boom():
        raise RuntimeError("tmux gone")

    clock = iter(range(0, 1000))
    slept.clear()
    assert (
        send_outcome.wait_landed(
            boom, "x y z", "", sleep=slept.append, clock=lambda: next(clock) * 0.1
        )
        is False
    )
    assert len(slept) <= int(send_outcome.CAP_S / send_outcome.POLL_S)


def test_ready_pattern_reads_posix_classes():
    aider = r"^[[:alnum:]_-]*> ?$"
    assert send_outcome.ready_on_screen(aider, "output\nmain> ") is True
    assert send_outcome.ready_on_screen(aider, "still thinking…") is False
    assert send_outcome.ready_on_screen("", "x") is None
    assert send_outcome.ready_on_screen(aider, None) is None
    assert send_outcome.ready_on_screen("([", "x") is None  # bad pattern: can't tell


def test_unconfirmed_record_clears_on_work_and_on_a_good_send():
    send_outcome.record("s", send_outcome.UNCONFIRMED, "queue", "do it", now=100.0)
    assert send_outcome.unconfirmed("s", now=101.0)["via"] == "queue"
    # The agent seen working after the send: it landed.
    assert send_outcome.unconfirmed("s", now=102.0, worked_at=101.5) is None
    send_outcome.record("s", send_outcome.UNCONFIRMED, "you", "x", now=200.0)
    send_outcome.record("s", send_outcome.SENT, "you", "y", now=201.0)
    assert send_outcome.unconfirmed("s", now=202.0) is None
    send_outcome.record("s", send_outcome.UNCONFIRMED, "you", "x", now=0.0)
    assert send_outcome.unconfirmed("s", now=send_outcome.SHOW_FOR_S + 1) is None


def test_thread_slot_defaults_to_sent():
    send_outcome.reset()
    assert send_outcome.take() == send_outcome.SENT
    send_outcome.note(send_outcome.UNCONFIRMED)
    assert send_outcome.take() == send_outcome.UNCONFIRMED
    assert send_outcome.take() == send_outcome.SENT  # taken once


def test_continuations_are_attributed_and_safe_to_send_twice():
    for text in send_outcome.CONTINUATIONS:
        assert text.startswith("[MindFlock note: sent automatically by MindFlock")
        assert "do not repeat it" in text
        assert "carry on" in text
    assert queue_driver._LIMIT_RESUME_PROMPT == send_outcome.CONTINUE_AFTER_LIMIT


# --------------------------------------------------------------------------- #
# _send_to_agent: the outcome beside the bool
# --------------------------------------------------------------------------- #
def _fake_send(monkeypatch, screens):
    typed = []
    monkeypatch.setattr(agent_sessions.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        agent_sessions, "_screen_or_none", lambda name: next(screens, None)
    )
    monkeypatch.setattr(agent_sessions, "_input_reader", lambda name, text: None)
    monkeypatch.setattr(send_outcome, "POLL_S", 0.0)
    return typed


def test_send_outcome_through_send_to_agent(monkeypatch):
    from backend.web.core import proc
    from tests.unit.test_agent_sessions import FakeProc, Recorder

    rec = Recorder({"has-session": FakeProc(0), "send-keys": FakeProc(0)})
    monkeypatch.setattr(proc, "run_capped", rec)
    # Never shows: True (Enter pressed anyway), outcome unconfirmed.
    _fake_send(monkeypatch, iter(["$ "] * 200))
    assert agent_sessions._send_to_agent("s", "fix the flaky test", True) is True
    assert send_outcome.take() == send_outcome.UNCONFIRMED
    assert rec.argvs("send-keys")[-1][-1] == "Enter"
    # Shows up: sent.
    _fake_send(monkeypatch, iter(["$ ", "> fix the flaky test"]))
    assert agent_sessions._send_to_agent("s", "fix the flaky test", True) is True
    assert send_outcome.take() == send_outcome.SENT
    # The screen can't be read before typing: no wait, and no claim.
    _fake_send(monkeypatch, iter([]))
    assert agent_sessions._send_to_agent("s", "fix the flaky test", True) is True
    assert send_outcome.take() == send_outcome.UNCONFIRMED
    # Typing without Enter claims nothing either way (it isn't a send yet).
    _fake_send(monkeypatch, iter([]))
    assert agent_sessions._send_to_agent("s", "draft", False) is True
    assert send_outcome.take() == send_outcome.SENT


# --------------------------------------------------------------------------- #
# queue: the provider's ready pattern
# --------------------------------------------------------------------------- #
class _Prov:
    def __init__(self, pattern):
        self._p = pattern

    def launcher_spec(self):
        return SimpleNamespace(ready_pattern=self._p)


def test_queue_waits_for_the_ready_pattern_then_gives_up(monkeypatch):
    from backend.web.core import agent_io as aio

    screen = {"text": "thinking…"}
    monkeypatch.setattr(aio, "capture_screen", lambda name: (screen["text"], None))
    inst = SimpleNamespace(Program="aider")
    import backend.providers as providers

    monkeypatch.setattr(
        providers, "resolve", lambda program: _Prov(r"^[[:alnum:]_-]*> ?$")
    )
    rec: dict = {}
    assert queue_driver._ready_for_prompt(inst, "n", rec, 1000.0) is False
    assert queue_driver._ready_for_prompt(inst, "n", rec, 1010.0) is False
    # Past the cap the queue sends anyway (it never holds forever).
    assert (
        queue_driver._ready_for_prompt(
            inst, "n", rec, 1000.0 + queue_driver._QUEUE_READY_MAX + 1
        )
        is True
    )
    rec.clear()
    screen["text"] = "done\nmain> "
    assert queue_driver._ready_for_prompt(inst, "n", rec, 2000.0) is True
    assert "unready_since" not in rec
    # No pattern: never held.
    monkeypatch.setattr(providers, "resolve", lambda program: _Prov(""))
    screen["text"] = "thinking…"
    assert queue_driver._ready_for_prompt(inst, "n", {}, 3000.0) is True


# --------------------------------------------------------------------------- #
# honest end states
# --------------------------------------------------------------------------- #
def test_stopped_by_you_only_for_a_stop_that_ended_a_working_turn():
    assert agent_io.is_stop_input(b"\x1b") and agent_io.is_stop_input("\x03")
    assert not agent_io.is_stop_input(b"\x1b[A")  # an arrow key, not a stop
    assert not agent_io.is_stop_input(b"q")
    # Escape while idle (closing a menu) is not a stop.
    assert agent_io.note_stop_key("s", b"\x1b", "idle", now=100.0) is False
    assert agent_io.stopped_by_you("s", "idle", 101.0) is None
    assert agent_io.note_stop_key("s", b"\x1b", "working", now=100.0) is True
    assert agent_io.stopped_by_you("s", "idle", 102.0) == 100.0
    assert agent_io.stopped_by_you("s", "working", 102.0) is None
    # A later idle (a new turn ended on its own) is not the stop's.
    assert (
        agent_io.stopped_by_you("s", "idle", 100.0 + agent_io.STOP_WINDOW_S + 60)
        is None
    )
    f = agent_io.end_state_fields("s", "claude", "idle", 102.0)
    assert f == {"stopped_by_you": 100.0, "end_unconfirmed": None}


def test_cant_confirm_reads_the_activity_layer(monkeypatch):
    from backend.web.core import agent_state

    monkeypatch.setattr(agent_state, "last_worked_at", lambda t: 50.0)
    monkeypatch.setattr(agent_state, "last_probe", lambda t: "live")
    monkeypatch.setattr(agent_state, "reading_is_authoritative", lambda t, v: True)
    assert agent_io.end_unconfirmed("s", "claude", "idle") is None
    monkeypatch.setattr(agent_state, "reading_is_authoritative", lambda t, v: False)
    assert agent_io.end_unconfirmed("s", "claude", "idle") == "no_report"
    monkeypatch.setattr(
        agent_state, "last_probe", lambda t: agent_sessions.PROBE_UNKNOWN
    )
    assert agent_io.end_unconfirmed("s", "claude", "idle") == "probe"
    assert agent_io.end_unconfirmed("s", "claude", "working") is None
    # Never worked: no turn to finish.
    monkeypatch.setattr(agent_state, "last_worked_at", lambda t: None)
    assert agent_io.end_unconfirmed("s", "claude", "idle") is None


# --------------------------------------------------------------------------- #
# spawn intent + the launch gate
# --------------------------------------------------------------------------- #
def test_intent_of_known_kinds_and_sources():
    assert spawn_intent.of("revive") == spawn_intent.RESTORE
    assert spawn_intent.of("schedule") == spawn_intent.SCHEDULE
    assert spawn_intent.of("flight") == spawn_intent.ROUTE
    assert spawn_intent.of("ticket") == spawn_intent.PIPELINE
    assert spawn_intent.of("worker turn") == spawn_intent.AGENT
    assert spawn_intent.of("relaunch", "server restart") == spawn_intent.RESTORE
    assert spawn_intent.of("anything", "", "person") == spawn_intent.PERSON
    # Only a caller can say a person asked.
    assert spawn_intent.of("relaunch", "you clicked") != spawn_intent.PERSON
    assert spawn_intent.gate_kind("command") == "person"
    assert spawn_intent.gate_kind("") == "auto"


@pytest.fixture
def g(monkeypatch, tmp_path):
    gate._reset_for_tests()
    monkeypatch.setattr(gate, "AUTO_DRAIN", False)
    monkeypatch.setenv("MINDFLOCK_HELD_FILE", str(tmp_path / "held.json"))
    held._STORE.reset()
    gate.set_probe(lambda: [])
    snap = {
        "level": "critical",
        "available": 1 * GiB,
        "total": 20 * GiB,
        "available_pct": 5.0,
        "psi": None,
    }
    monkeypatch.setattr(memory_pressure, "snapshot", lambda fresh=False: dict(snap))
    monkeypatch.setattr(
        memory_pressure,
        "thresholds",
        lambda: {
            "low": (0.15, 2 * GiB, 20.0, 5.0),
            "critical": (0.07, 1 * GiB, 40.0, 15.0),
        },
    )
    yield
    gate.set_probe(None)
    gate._reset_for_tests()
    held._STORE.reset()


def test_a_persons_start_is_never_queued(g):
    ran = []
    assert (
        gate.gate_auto("a", lambda: ran.append("a"), kind="relaunch", intent="person")
        is None
    )
    assert gate.items() == []
    pub = gate.enqueue("b", lambda: ran.append("b"), kind="spawn", intent="command")
    assert pub["started"] is True and pub["position"] == 0
    import time as _t

    deadline = _t.time() + 5
    while "b" not in ran and _t.time() < deadline:
        _t.sleep(0.01)
    assert "b" in ran and gate.items() == []
    # A system start under the same memory still waits, carrying its intent.
    q = gate.gate_auto("c", lambda: None, kind="revive")
    assert q is not None and q["intent"] == "restore" and q["intent_label"]


def test_a_refused_restore_is_recorded_and_held_with_its_resume(g, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_LAUNCH_QUEUE_MAX", "1")
    monkeypatch.setattr(
        held,
        "hold_refused_restore",
        lambda t, i: held.hold(
            t,
            held.REASON_RESTORE_REFUSED,
            resume="cd /w && claude --continue",
            intent=i,
        ),
    )
    gate.gate_auto("first", lambda: None, kind="spawn")
    with pytest.raises(gate.QueueFull):
        gate.gate_auto("lost", lambda: None, kind="revive")
    (r,) = gate.refused()
    assert r["title"] == "lost" and r["intent"] == "restore"
    assert gate.status()["refused"][0]["title"] == "lost"
    import time as _t

    deadline = _t.time() + 5
    while not held.is_held("lost") and _t.time() < deadline:
        _t.sleep(0.01)
    row = held.row_fields("lost")
    assert row["held_reason"] == held.REASON_RESTORE_REFUSED
    assert row["held_resume"] == "cd /w && claude --continue"
    # A refused system start of another kind is recorded but not held.
    with pytest.raises(gate.QueueFull):
        gate.gate_auto("sched", lambda: None, kind="schedule")
    assert [x["title"] for x in gate.refused()] == ["lost", "sched"]
    assert not held.is_held("sched")
    # A person's Start all (source "on demand") is listed, never held as an
    # automatic restore.
    with pytest.raises(gate.QueueFull):
        gate.enqueue("mine", lambda: None, kind="revive", source="on demand")
    assert gate.refused()[-1]["title"] == "mine"
    _t.sleep(0.2)
    assert not held.is_held("mine")


def test_resume_command_from_the_provider():
    inst = SimpleNamespace(GetWorktreePath=lambda: "/w t", Program="claude")
    cmd = held.resume_command(inst)
    assert cmd.startswith("cd '/w t' && ")
    assert "claude" in cmd
    assert (
        held.resume_command(
            SimpleNamespace(GetWorktreePath=lambda: "", Program="claude")
        )
        == ""
    )


def test_a_refused_restore_raises_one_todo_and_starting_it_checks_it_off(
    g, monkeypatch
):
    from backend.web.addons.todo import store as todos

    def mine():
        return [
            i
            for i in todos.list_items()
            if i.get("key") == held.RESTORE_TODO_KEY + "lost"
        ]

    monkeypatch.setattr(held, "resume_command", lambda inst: "cd /w && claude -c")
    from backend.web.core import engine as _engine

    monkeypatch.setattr(
        _engine,
        "get_engine",
        lambda: SimpleNamespace(instances={"lost": SimpleNamespace()}),
    )
    assert held.hold_refused_restore("lost", "restore") is True
    # A second refusal (the next boot) updates the same item, never a second.
    held.hold_refused_restore("lost", "restore")
    (item,) = mine()
    assert not item.get("done")
    assert item["session"] == "lost" and item["kind"] == "needs_you"
    assert "lost" in item["text"] and "cd /w && claude -c" in item["details"]
    # The person's Start releases the hold and checks the To-do off.
    assert held.release("lost") is True
    (item,) = mine()
    assert item["done"] is True
    # Any other hold's release leaves the To-do list alone.
    held.hold("other", held.REASON_CRASH)
    n = len(todos.list_items())
    held.release("other")
    assert len(todos.list_items()) == n


# --------------------------------------------------------------------------- #
# A message send has the prompt send's three outcomes
# --------------------------------------------------------------------------- #
@pytest.fixture
def typing(monkeypatch):
    """The real ``_mail_type`` / ``_mail_deliver_now`` over a stub typer whose
    outcome the test picks (``state["outcome"]``; ``None`` = tmux refused)."""
    from backend.web import server
    from backend.web.core import mailbox

    state = {"outcome": send_outcome.SENT, "typed": []}

    def send(name, line, submit=True):
        state["typed"].append(line)
        if state["outcome"] is None:
            return False
        send_outcome.note(state["outcome"])
        return True

    monkeypatch.setattr(server, "_send_to_agent", send)
    monkeypatch.setattr(queue_driver, "_dialog_on_screen", lambda inst, name: False)
    monkeypatch.setattr(server, "_typing_held", lambda inst, title: False)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda title: False)
    monkeypatch.setattr(server, "_human_at_keys", lambda t, probe_tmux=True: False)
    monkeypatch.setattr(server, "_live_session_name", lambda name: name)
    monkeypatch.setattr(server, "_pane_holds_agent", lambda name, program=None: True)
    monkeypatch.setattr(server, "_agent_activity", lambda inst, t: "idle")
    monkeypatch.setattr(server, "_tmux_client_input_recent", lambda t, s: False)
    return server, mailbox, state


def test_a_message_typed_but_not_seen_is_unconfirmed_never_retyped(typing):
    server, mailbox, state = typing
    inst = SimpleNamespace(Program="claude")
    # Sent: delivered, no flag.
    a = mailbox.post("rx", "first", sender="tx", delivery="now")
    assert server._mail_deliver_now(inst, "rx", a)[0] == "delivered"
    assert "unconfirmed" not in mailbox.get("rx", a["id"])
    # Unconfirmed: the third outcome, with what to do; consumed, never retyped.
    state["outcome"] = send_outcome.UNCONFIRMED
    b = mailbox.post("rx", "second", sender="tx", delivery="now")
    result, detail = server._mail_deliver_now(inst, "rx", b)
    assert result == "unconfirmed" and "check the session" in detail
    got = mailbox.get("rx", b["id"])
    assert got["state"] == "delivered" and got["unconfirmed"] is True
    assert mailbox.next_pending("rx") is None
    assert send_outcome.row_fields("rx")["unconfirmed"]["via"] == "message"
    # Not sent (tmux refused): back to pending for the lane, no flag.
    state["outcome"] = None
    c = mailbox.post("rx", "third", sender="tx", delivery="now")
    assert server._mail_deliver_now(inst, "rx", c)[0] == "pending"
    got = mailbox.get("rx", c["id"])
    assert got["state"] == "pending" and "unconfirmed" not in got


def test_the_lane_flags_an_unconfirmed_message_too(typing):
    server, mailbox, state = typing
    state["outcome"] = send_outcome.UNCONFIRMED
    m = mailbox.post("rx", "hello", sender="tx")
    got = queue_driver._mail_type(SimpleNamespace(Program="claude"), "rx", "rx", m, 1.0)
    assert got == "delivered"
    assert mailbox.get("rx", m["id"])["unconfirmed"] is True
    # The flag survives a reload of the store's shape.
    assert mailbox._normalize_msg(dict(mailbox.get("rx", m["id"])))["unconfirmed"]
    assert "unconfirmed" not in mailbox._normalize_msg({"id": "m1_1"})
