"""A sentence a person typed is never lost (w176).

For each sender and each way its step can fail, what happens to the text:
kept somewhere a person can see and send again with one press, said in plain
words on the session's row (and so in Needs you), and never typed into an
agent twice by MindFlock on its own. The two faults that started this are in
test_first_prompt_risks.py; this file covers the rest of the queue's send,
a restart in the middle of one, the evidence that settles a send, the
person's two answers, a person's own unconfirmed send, and the Needs you
card.
"""

from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import agent_state, decisions, prompt_queue, queue_driver
from backend.web.core import decision_kinds, send_outcome
from backend.web.server import app

client = TestClient(app)

TEXT = "Move the retry loop into the client and keep the old helper as a shim"


@pytest.fixture(autouse=True)
def _stores(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "queue.json"))
    monkeypatch.delenv("MINDFLOCK_KEPT_SENTENCES_FILE", raising=False)
    send_outcome._reset_for_tests()
    monkeypatch.setattr(queue_driver, "_dialog_on_screen", lambda i, n: False)
    monkeypatch.setattr(queue_driver, "kick", lambda: False)
    monkeypatch.setattr(server, "_emit_queue_changed", lambda t: None)
    yield
    send_outcome._reset_for_tests()


class _Typer:
    """Stands in for ``server._send_to_agent``: counts what it typed and
    reports ``outcome`` (or refuses: ``ok=False``)."""

    def __init__(self, outcome=send_outcome.SENT, ok=True, during=None):
        self.outcome, self.ok, self.during = outcome, ok, during
        self.typed = []

    def __call__(self, name, text, submit=True):
        if self.during is not None:
            self.during()
        if not self.ok:
            return False
        self.typed.append(text)
        send_outcome.note(self.outcome)
        return True


def _send(monkeypatch, typer, title="s1", text=TEXT, instances=None):
    monkeypatch.setattr(server.ENGINE, "instances", instances or {})
    monkeypatch.setattr(server, "_send_to_agent", typer)
    if not prompt_queue.list_queue(title):
        prompt_queue.enqueue(title, text)
    item = prompt_queue.list_queue(title)[0]
    rec: dict = {}
    return queue_driver._send_queued_item(title, "mf_" + title, item, rec, time.time())


# --------------------------------------------------------------------------- #
# The queue's send
# --------------------------------------------------------------------------- #
def test_a_send_tmux_refused_stays_queued_unmarked_and_goes_again(monkeypatch):
    typer = _Typer(ok=False)
    assert _send(monkeypatch, typer) is False
    items = prompt_queue.list_queue("s1")
    assert [i["text"] for i in items] == [TEXT]
    assert "unsure" not in items[0]  # nothing was typed: an ordinary item
    assert prompt_queue.peek_next("s1")["text"] == TEXT  # the drain retries it


def test_an_unconfirmed_send_is_held_never_typed_again_and_said(monkeypatch):
    typer = _Typer(send_outcome.UNCONFIRMED)
    assert _send(monkeypatch, typer) is True
    assert typer.typed == [TEXT]
    item = prompt_queue.list_queue("s1")[0]
    assert item["unsure"]["why"] == prompt_queue.UNSURE_UNCONFIRMED
    # The drain asks peek_next: nothing to type while it waits for an answer.
    assert prompt_queue.peek_next("s1") is None
    assert queue_driver._next_to_send("s1", time.time()) is None
    # The row says so in plain words, with the two answers.
    row = send_outcome.row_fields("s1")
    assert row["unsure"]["item_id"] == item["id"]
    assert row["unsure"]["words"].startswith("Sent? MindFlock couldn't confirm")
    assert [a["label"] for a in row["unsure"]["actions"]] == [
        "Send again",
        "It arrived",
    ]
    # The banner the Queue tab already draws points at the same item.
    assert row["unconfirmed"]["item_id"] == item["id"]


def test_later_items_wait_behind_a_sentence_that_may_not_have_arrived(monkeypatch):
    prompt_queue.enqueue("s1", TEXT)
    prompt_queue.enqueue("s1", "and then run the tests")
    _send(monkeypatch, _Typer(send_outcome.UNCONFIRMED))
    assert len(prompt_queue.list_queue("s1")) == 2
    assert prompt_queue.peek_next("s1") is None


def test_the_item_is_written_down_as_being_typed_before_the_keys_go_in(monkeypatch):
    seen = {}

    def during():
        # Read from DISK, as a server starting after a crash here would.
        with open(os.environ["MINDFLOCK_PROMPT_QUEUE_FILE"]) as fh:
            seen["item"] = json.load(fh)["s1"]["items"][0]

    _send(monkeypatch, _Typer(send_outcome.SENT, during=during))
    assert seen["item"]["unsure"]["why"] == prompt_queue.UNSURE_SENDING
    # A confirmed send then leaves the queue as before.
    assert prompt_queue.list_queue("s1") == []


def test_a_restart_in_the_middle_of_a_send_holds_the_item_for_the_person(monkeypatch):
    class _Stopped(BaseException):
        """The server process ends while tmux types."""

    def during():
        raise _Stopped()

    with pytest.raises(_Stopped):
        _send(monkeypatch, _Typer(during=during))
    # The next start: in-memory drain state is gone, the queue file is not.
    send_outcome._reset_for_tests()
    queue_driver._QUEUE_STATE.pop("s1", None)
    item = prompt_queue.list_queue("s1")[0]
    assert item["unsure"]["why"] == prompt_queue.UNSURE_SENDING
    assert prompt_queue.peek_next("s1") is None  # never typed a second time
    words = send_outcome.row_fields("s1")["unsure"]["words"]
    assert "stopped while it was typing" in words


def test_a_send_that_cant_be_written_down_types_nothing(monkeypatch):
    def _unwritable(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(prompt_queue, "mark_unsure", _unwritable)
    typer = _Typer()
    assert _send(monkeypatch, typer) is False
    assert typer.typed == []
    assert [i["text"] for i in prompt_queue.list_queue("s1")] == [TEXT]


# --------------------------------------------------------------------------- #
# Evidence settles a held sentence
# --------------------------------------------------------------------------- #
def _hold(monkeypatch, loop=False):
    if loop:
        prompt_queue.set_flags("s1", loop=True)
    _send(monkeypatch, _Typer(send_outcome.UNCONFIRMED))
    return prompt_queue.list_queue("s1")[0]


def test_the_agent_working_after_the_send_settles_it(monkeypatch):
    item = _hold(monkeypatch)
    monkeypatch.setattr(
        agent_state, "last_worked_at", lambda t: item["unsure"]["at"] + 1
    )
    assert queue_driver._settle_unsure("s1") is True
    assert prompt_queue.list_queue("s1") == []
    assert send_outcome.row_fields("s1") == {}


def test_working_before_the_send_settles_nothing(monkeypatch):
    item = _hold(monkeypatch)
    monkeypatch.setattr(
        agent_state, "last_worked_at", lambda t: item["unsure"]["at"] - 1
    )
    monkeypatch.setattr(agent_state, "_session_last_prompt_full", lambda i: None)
    assert queue_driver._settle_unsure("s1") is False
    assert prompt_queue.list_queue("s1")[0]["unsure"]


def test_the_transcript_showing_the_sentence_settles_it(monkeypatch):
    _hold(monkeypatch)
    monkeypatch.setattr(agent_state, "last_worked_at", lambda t: None)
    monkeypatch.setattr(server.ENGINE, "instances", {"s1": SimpleNamespace()})
    monkeypatch.setattr(
        agent_state,
        "_session_last_prompt_full",
        lambda i: "[edited files: a.py]\n" + TEXT,
    )
    assert queue_driver._settle_unsure("s1") is True
    assert prompt_queue.list_queue("s1") == []


def test_a_looping_queue_is_not_settled_by_an_earlier_copy_in_the_transcript(
    monkeypatch,
):
    _hold(monkeypatch, loop=True)
    monkeypatch.setattr(agent_state, "last_worked_at", lambda t: None)
    monkeypatch.setattr(server.ENGINE, "instances", {"s1": SimpleNamespace()})
    monkeypatch.setattr(agent_state, "_session_last_prompt_full", lambda i: TEXT)
    assert queue_driver._settle_unsure("s1") is False


def test_a_looping_item_settled_goes_round_again(monkeypatch):
    item = _hold(monkeypatch, loop=True)
    monkeypatch.setattr(
        agent_state, "last_worked_at", lambda t: item["unsure"]["at"] + 1
    )
    assert queue_driver._settle_unsure("s1") is True
    again = prompt_queue.list_queue("s1")
    assert [i["text"] for i in again] == [TEXT] and "unsure" not in again[0]


# --------------------------------------------------------------------------- #
# The person's two answers
# --------------------------------------------------------------------------- #
def test_it_arrived_records_it_as_sent(monkeypatch):
    item = _hold(monkeypatch)
    assert queue_driver.resolve_unsure("s1", "arrived")["ok"]
    assert prompt_queue.list_queue("s1") == []
    assert item["id"]


def test_send_again_types_it_once_more_and_only_once(monkeypatch):
    _hold(monkeypatch)
    res = queue_driver.resolve_unsure("s1", "again")
    assert res["ok"]
    nxt = prompt_queue.peek_next("s1")
    assert nxt["text"] == TEXT and "unsure" not in nxt
    typer = _Typer(send_outcome.SENT)
    assert _send(monkeypatch, typer) is True
    assert typer.typed == [TEXT]
    assert prompt_queue.list_queue("s1") == []


def test_an_unknown_answer_and_nothing_to_answer_are_refused():
    assert "error" in queue_driver.resolve_unsure("s1", "maybe")
    assert "error" in queue_driver.resolve_unsure("s1", "arrived")


def test_the_answer_route(monkeypatch):
    _hold(monkeypatch)
    monkeypatch.setattr(server.ENGINE, "instances", {"s1": SimpleNamespace()})
    monkeypatch.setattr(server, "_session_limited_until", lambda t: 0.0)
    r = client.post("/api/instances/s1/unsure/arrived", json={})
    assert r.status_code == 200, r.text
    assert r.json()["pending"] == 0 and r.json()["op"] == "arrived"
    assert client.post("/api/instances/s1/unsure/arrived", json={}).status_code == 404
    assert client.post("/api/instances/s1/unsure/maybe", json={}).status_code == 400
    assert client.post("/api/instances/nope/unsure/again", json={}).status_code == 404


# --------------------------------------------------------------------------- #
# A person's own send (the send box, the phone, Send now) never seen arriving
# --------------------------------------------------------------------------- #
LONG = TEXT + " " + "with every caller updated in the same change. " * 20


def test_a_persons_unconfirmed_send_is_kept_whole_across_a_restart():
    send_outcome.record("s2", send_outcome.UNCONFIRMED, send_outcome.VIA_PERSON, LONG)
    assert len(LONG) > 200
    kept = send_outcome.kept("s2")
    assert len(kept) == 1 and kept[0]["text"] == LONG  # whole, not cut at 200
    assert os.path.exists(send_outcome.kept_path())
    # A restart forgets memory; the file still has it, past SHOW_FOR_S.
    send_outcome._reset_for_tests()
    row = send_outcome.row_fields("s2", full=True)
    assert row["kept"][0]["text"] == LONG
    assert "your message" in row["kept"][0]["words"]


def test_a_kept_send_is_settled_by_the_agent_working_after_it():
    send_outcome.record("s2", send_outcome.UNCONFIRMED, "you", TEXT, now=100.0)
    assert send_outcome.kept("s2", worked_at=99.0)
    assert send_outcome.kept("s2", worked_at=101.0) == []


def test_send_again_on_a_kept_send_queues_it_once(monkeypatch):
    send_outcome.record("s2", send_outcome.UNCONFIRMED, "you", TEXT)
    kid = send_outcome.kept("s2")[0]["id"]
    assert queue_driver.resolve_unsure("s2", "again", kept_id=kid)["ok"]
    items = prompt_queue.list_queue("s2")
    assert [i["text"] for i in items] == [TEXT] and items[0].get("person") is True
    assert send_outcome.kept("s2") == []


def test_a_kept_send_the_queue_refuses_stays_kept(monkeypatch):
    send_outcome.record("s2", send_outcome.UNCONFIRMED, "you", TEXT)
    kid = send_outcome.kept("s2")[0]["id"]

    def _full(*a, **k):
        raise ValueError("queue is full (200 items)")

    monkeypatch.setattr(prompt_queue, "enqueue", _full)
    res = queue_driver.resolve_unsure("s2", "again", kept_id=kid)
    assert res.get("kept") is True and "full" in res["error"]
    assert send_outcome.kept("s2")[0]["text"] == TEXT


def test_a_kept_file_that_cant_be_written_still_keeps_it_in_memory(
    monkeypatch, tmp_path
):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    monkeypatch.setenv(
        "MINDFLOCK_KEPT_SENTENCES_FILE", str(blocker / "kept_sentences.json")
    )
    send_outcome.record("s2", send_outcome.UNCONFIRMED, "you", TEXT)
    assert send_outcome.kept("s2")[0]["text"] == TEXT


def test_a_sent_send_keeps_nothing():
    send_outcome.record("s2", send_outcome.SENT, "you", TEXT)
    assert send_outcome.kept("s2") == []
    # Nor does an agent's own message: no person typed it.
    send_outcome.record("s2", send_outcome.UNCONFIRMED, "message", TEXT)
    assert send_outcome.kept("s2") == []


# --------------------------------------------------------------------------- #
# Needs you
# --------------------------------------------------------------------------- #
def _ctx(row):
    return SimpleNamespace(by_title={row["title"]: row}, now=time.time())


def test_needs_you_asks_about_a_held_queue_item(monkeypatch):
    item = _hold(monkeypatch)
    row = {"title": "s1", "queue": send_outcome.row_fields("s1")}
    card = decision_kinds.unsent_card(_ctx(row), row)
    assert card["kind"] == "unsent" and card["band"] == "blocked"
    assert card["headline"].startswith("Sent? MindFlock couldn't confirm")
    assert card["yes"]["label"] == "Send again" and card["yes"]["careful"]
    assert card["no"]["label"] == "It arrived"
    assert card["no"].get("note_required") is False
    yes, no = card["_acts"]["yes"][0], card["_acts"]["no"][0]
    assert yes["path"] == "/api/instances/s1/unsure/again"
    assert no["path"] == "/api/instances/s1/unsure/arrived"
    assert yes["json"] == {"item_id": item["id"]}
    assert TEXT[:40] in card["look_at"]["text"]


def test_needs_you_asks_about_a_kept_sentence():
    send_outcome.keep(
        "s3",
        TEXT,
        send_outcome.VIA_FIRST_PROMPT,
        send_outcome.WHY_NOT_QUEUED,
    )
    row = {"title": "s3", "queue": send_outcome.row_fields("s3")}
    card = decision_kinds.unsent_card(_ctx(row), row)
    assert "first message couldn't be queued" in card["headline"]
    assert card["_acts"]["yes"][0]["json"]["kept_id"].startswith("k")


def test_nothing_to_ask_raises_no_card():
    row = {"title": "s4", "queue": {"pending": 0}}
    assert decision_kinds.unsent_card(_ctx(row), row) is None
    assert decisions.YES_KEYS["unsent"] == "careful"
    assert "unsent" in decisions.OWN_ASKS


# --------------------------------------------------------------------------- #
# Which agent CLIs can confirm a send (docs/qa/never-lose-a-sentence.md)
# --------------------------------------------------------------------------- #
def test_which_providers_can_confirm_a_send():
    from backend import providers

    ways = {p.name: send_outcome.confirm_ways(p) for p in providers.all_providers()}
    assert ways["claude"] == ["input box", "transcript", "activity"]
    assert ways["aider"] == ["input box", "activity"]
    assert ways["codex"] == ["activity"]
    assert ways["generic"] == []
    # Every bundled CLI answers, from its own methods (never raises).
    assert len(ways) >= 44 and all(isinstance(w, list) for w in ways.values())


def test_the_row_shows_a_kept_sentence_without_a_queue_and_cuts_long_text():
    send_outcome.keep(
        "s5", LONG * 3, send_outcome.VIA_FIRST_PROMPT, send_outcome.WHY_NOT_QUEUED
    )
    assert "s5" not in prompt_queue.snapshot()  # no queue entry at all
    row = server._queue_summary("s5", {})
    assert row["kept"][0]["chars"] == len(LONG * 3)
    assert len(row["kept"][0]["text"]) == send_outcome.ROW_TEXT_MAX
    # The Queue tab carries the whole sentence.
    full = send_outcome.row_fields("s5", full=True)["kept"][0]["text"]
    assert full == LONG * 3


# --------------------------------------------------------------------------- #
# A person's send the server could not deliver (send box, phone, Dispatch)
# --------------------------------------------------------------------------- #
@pytest.fixture
def refused(monkeypatch):
    """``POST /send`` to a session whose delivery fails with ``reason``."""
    inst = SimpleNamespace(Title="s6", Program="aider", Status=None)
    monkeypatch.setattr(server.ENGINE, "instances", {"s6": inst})
    monkeypatch.setattr(server, "_flock_typed", lambda *a, **k: False)
    monkeypatch.setattr(server, "_driven_elsewhere", lambda *a, **k: None)
    monkeypatch.setattr(server, "_budget_locked", lambda t: False)
    monkeypatch.setattr(server, "_held_down", lambda t: False)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    monkeypatch.setattr(server, "_session_limited_until", lambda t: 0.0)

    async def _same(request, inst, text):
        return text, None

    async def _nothing(*a, **k):
        return {}

    monkeypatch.setattr(server, "_paste_here", _same)
    monkeypatch.setattr(server, "_hub_prefetch", _nothing)

    def post(reason, **body):
        monkeypatch.setattr(
            server, "_deliver_to_agent", lambda *a, **k: (False, reason)
        )
        body.setdefault("text", TEXT)
        return client.post("/api/instances/s6/send", json=body)

    return post


def test_a_refused_send_is_kept_with_send_again(refused):
    r = refused(server._SEND_FAILED)
    assert r.status_code == 502 and r.json()["kept"] is True
    kept = send_outcome.kept("s6")
    assert [k["text"] for k in kept] == [TEXT]
    assert kept[0]["why"] == send_outcome.WHY_NOT_SENT
    # Nothing was typed: the agent working later settles nothing.
    assert send_outcome.kept("s6", worked_at=time.time() + 60)
    row = {"title": "s6", "queue": send_outcome.row_fields("s6")}
    assert "didn't reach the agent" in row["queue"]["kept"][0]["words"]
    card = decision_kinds.unsent_card(_ctx(row), row)
    assert card["yes"]["label"] == "Send again" and card["no"]["label"] == "Leave it"
    # Send again: into the queue, once; the kept copy is forgotten.
    kid = kept[0]["id"]
    assert queue_driver.resolve_unsure("s6", "again", kept_id=kid)["ok"]
    assert [i["text"] for i in prompt_queue.list_queue("s6")] == [TEXT]
    assert send_outcome.kept("s6") == []


def test_an_agent_that_cant_start_keeps_the_send(refused):
    r = refused("the agent isn't running — open the session to start it")
    assert r.status_code == 409 and r.json()["kept"] is True
    assert send_outcome.kept("s6")[0]["text"] == TEXT


def test_a_paste_without_enter_is_not_kept(refused):
    r = refused(server._SEND_IN_DIALOG, submit=False)
    assert r.status_code == 409 and "kept" not in r.json()
    assert send_outcome.kept("s6") == []
