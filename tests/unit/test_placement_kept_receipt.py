"""A computer that restarts while a placed session is still starting never
says "started" for a session it lost (docs/placement.md "One start, never
twice"): the create is answered at once, the session is saved only when its
start ends, so the receipt counts only from then (spawn_intent.place_saved).
"""

from __future__ import annotations

import asyncio
import inspect

import pytest

from backend.web.core import placement_apply as P
from backend.web.core import session_create as SC
from backend.web.core import spawn_intent as SI


@pytest.fixture(autouse=True)
def _own_store(monkeypatch, tmp_path):
    monkeypatch.setattr(SI, "place_path", lambda: str(tmp_path / "requests.json"))
    yield
    SI._PLACE_NOW.set("")


def _answered(title="sc-104", kept=False):
    rid = SI.new_place_id()
    assert SI.receipt_begin("spawn", rid, meta={"title": title}) is None
    SI.place_made(title)
    if kept:
        SI.place_saved([title])
    SI.receipt_finish("spawn", rid, 202, {"title": title})
    return rid


def _restart(monkeypatch):
    monkeypatch.setattr(SI, "_BOOT", "the-next-run")


def _state(rid, here):
    return P.received_status(rid, exists=lambda t: t in here)[1]["state"]


def test_still_starting_is_in_progress_until_it_is_saved():
    # The sender lost the answer and asks at once: "started" here would be
    # believed, and a restart a moment later loses the session.
    rid = _answered()
    assert _state(rid, here={"sc-104"}) == "in_progress"
    got = P.received_cancel(rid, exists=lambda t: True)[1]
    assert got["state"] == "in_progress"  # nor may it be cancelled
    SI.place_saved(["sc-104"])
    assert _state(rid, here={"sc-104"}) == "started"


def test_a_start_that_failed_or_was_closed_keeps_its_answer():
    rid = _answered()
    assert _state(rid, here=set()) == "started"


@pytest.mark.parametrize("end", ["saved", "gone"])
def test_in_progress_ends_with_the_start_not_with_a_clock(monkeypatch, end):
    rid = _answered()
    data = SI._place_load()
    data[rid]["at"] -= 3600  # a slow first clone
    SI._place_save(data)
    assert _state(rid, here={"sc-104"}) == "in_progress"
    if end == "saved":
        SI.place_saved(["sc-104"])
    assert _state(rid, here={"sc-104"} if end == "saved" else set()) == "started"


def test_the_persons_own_session_of_that_name_does_not_vouch(monkeypatch):
    rid = _answered()
    _restart(monkeypatch)
    SI.place_saved(["sc-104"])  # made since, saved since
    assert _state(rid, here={"sc-104"}) == "in_progress"
    assert _state(rid, here=set()) == "never_seen"


def test_a_start_waiting_in_the_queue_is_started():
    # The queue is on disk: a restart keeps it.
    rid = SI.new_place_id()
    SI.receipt_begin("spawn", rid, meta={"title": "sc-104"})
    SI.place_made("sc-104")
    SI.receipt_finish("spawn", rid, 202, {"title": "sc-104", "queued": True})
    assert _state(rid, here={"sc-104"}) == "started"


def test_the_sender_waits_for_a_start_that_is_not_saved_yet(monkeypatch):
    """The fault itself: asked before the restart and after it."""
    rid = _answered()
    seen = []

    async def ask(_dev, _rid):
        here = {"sc-104"} if not seen else set()
        got = P.received_status(rid, exists=lambda t: t in here)[1]
        seen.append(got["state"])
        if len(seen) == 1:
            _restart(monkeypatch)  # it dies right after answering
        return got["state"], got.get("title", "")

    async def cancel(_dev, _rid):
        got = P.received_cancel(rid, exists=lambda t: False)[1]
        return got["state"], ""

    monkeypatch.setattr(P, "_ask", ask)
    monkeypatch.setattr(P, "_cancel", cancel)
    monkeypatch.setattr(P, "NO_ANSWER_GAP_S", 0)
    got = asyncio.run(P._after_no_answer({"key": "mini"}, rid, "sc-104"))
    assert seen == ["in_progress", "never_seen", "never_seen"]
    assert got == ("here", "")  # cancelled there: the sender starts it


def test_a_restart_before_the_session_was_saved_lost_it(monkeypatch):
    rid = _answered()
    _restart(monkeypatch)
    assert _state(rid, here=set()) == "never_seen"
    # The sender's cancel is confirmed, so it starts it itself, and a late
    # create with that id is refused.
    got = P.received_cancel(rid, exists=lambda t: False)[1]
    assert got["state"] == "cancelled"
    assert SI.receipt_begin("spawn", rid)[0] == "cancelled"


def test_a_repeat_after_that_restart_waits_for_the_sender_to_settle_it(monkeypatch):
    # Its agent may still run in tmux: only a cancel, which ends that agent
    # first, lets the start go on, and it goes on where it was sent from.
    rid = _answered()
    _restart(monkeypatch)
    monkeypatch.setattr(SI, "_exists_here", lambda t: False)
    assert SI.receipt_begin("spawn", rid, meta={"title": "sc-104"})[0] == "running"
    monkeypatch.setattr(P, "_lost_agent_ended", lambda rec: True)
    got = P.received_cancel(rid, exists=lambda t: False)[1]
    assert got["state"] == "cancelled"


def test_a_session_that_came_back_is_started_for_good(monkeypatch):
    rid = _answered()
    _restart(monkeypatch)
    SI.place_saved(["sc-104"], loaded=True)  # Engine's own load
    assert _state(rid, here={"sc-104"}) == "started"
    # Closed later: still the one start it was.
    assert _state(rid, here=set()) == "started"


@pytest.mark.parametrize("before_the_answer", [True, False])
def test_a_saved_session_stays_started_after_it_is_closed(
    monkeypatch, before_the_answer
):
    rid = _answered(kept=before_the_answer)
    if not before_the_answer:
        SI.place_saved(["sc-104"])
    _restart(monkeypatch)
    assert _state(rid, here=set()) == "started"
    assert P.received_cancel(rid, exists=lambda t: False)[1]["state"] == "started"


def test_a_receipt_from_before_this_was_kept_stands(monkeypatch):
    rid = _answered()
    data = SI._place_load()
    del data[rid]["saved"]
    SI._place_save(data)
    _restart(monkeypatch)
    assert _state(rid, here=set()) == "started"


def test_a_failed_start_marks_its_own_request():
    # (A save marks what it wrote: test_wave5_backend, with the real engine.)
    src = inspect.getsource(SC)
    start = src[src.index("async def _bg_start()") :]
    failed = start.index("except Exception")
    assert failed < start.index("_spawn_intent.place_saved, (), ")
