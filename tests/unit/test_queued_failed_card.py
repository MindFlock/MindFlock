"""A queued start that failed is a Needs you card (judge 8 open issue b).

A start that waited in the launch gate's queue and then failed leaves only a
placeholder row (core.pending ``start_failed``): no session. It had no card,
so Needs you could still say "Nothing needs you". Now it is a
``couldnt_start`` card: the reason and the request's words (Copy the
request). While this server still holds the request: **Try again**, which
starts it again exactly once, and **Dismiss**. Otherwise **Dismiss** only."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.responses import JSONResponse

from backend.web.core import decisions as D
from backend.web.core import pending
from backend.web.core import session_create as SC

NOW = 500_000.0
WORDS = "Fix the flaky test in tests/test_api.py and say what was wrong"


def _row(held, **failed):
    rec = {
        "error": "the create did not finish within 120 s",
        "at": NOW - 60,
        "prompt_preview": WORDS[:20],
        "words": WORDS,
        "kind": "spawn",
        "held": held,
    }
    rec.update(failed)
    return {
        "title": "worker-3",
        "pending": True,
        "status": "loading",
        "activity": "offline",
        "activity_since": 0.0,
        "program": "claude",
        "provider": "claude",
        "start_failed": rec,
    }


@pytest.fixture(autouse=True)
def _clean():
    pending._PENDING.clear()
    pending._HELD.clear()
    yield
    pending._PENDING.clear()
    pending._HELD.clear()


def test_a_held_request_offers_try_again_and_dismiss_with_its_words():
    (card,) = D.build([_row(True)], [], now=NOW)
    pub = D.public(card)
    assert pub["kind"] == "couldnt_start" and pub["band"] == "trouble"
    assert (
        pub["headline"] == "It couldn't start: the create did not finish within 120 s"
    )
    assert pub["look_at"] == {"text": WORDS}
    assert pub["yes"]["label"] == "Try again" and pub["no"]["label"] == "Dismiss"
    assert card["_acts"]["yes"] == [D._post("/api/launch-gate/worker-3/try-again")]
    assert card["_acts"]["no"] == [D._post("/api/launch-gate/worker-3/cancel")]
    assert pub["extras"] == [{"label": "Copy the request", "op": "copy", "text": WORDS}]
    assert pub["short"] == "Couldn't start"
    # Its line in the sidebar and on the phone says what the card says.
    assert pub["line"] == {"state": "failed", "word": "Couldn't start"}


def test_without_the_request_only_dismiss_and_the_words_stay_to_copy():
    (card,) = D.build([_row(False)], [], now=NOW)
    pub = D.public(card)
    assert pub["yes"]["label"] == "Dismiss" and pub["no"] is None
    assert card["_acts"]["yes"] == [D._post("/api/launch-gate/worker-3/cancel")]
    assert pub["look_at"] == {"text": WORDS}
    assert pub["extras"][0]["op"] == "copy"
    # The copy is answered here (LOCAL), never sent anywhere.
    assert D.acts(card, "copy") == [D._local("copy")]


def test_nothing_needs_you_never_shows_while_a_failed_start_waits():
    cards = D.build([_row(False)], [], now=NOW)
    assert D.summary(cards)["count"] == 1
    assert D.summary(cards)["head"].startswith("Needs you 1")


def test_a_start_only_queued_or_loading_has_no_card():
    row = _row(True)
    row["start_failed"] = None
    assert D.build([row], [], now=NOW) == []


def test_old_rows_without_words_fall_back_to_the_preview():
    row = _row(False)
    row["start_failed"].pop("words")
    (card,) = D.build([row], [], now=NOW)
    assert D.public(card)["look_at"] == {"text": WORDS[:20]}


def test_the_row_says_held_and_never_carries_the_request():
    pending.fail("worker-3", "boom", kind="spawn", prompt=WORDS)
    assert pending.hold(
        "worker-3", {"payload": {"prompt": WORDS, "token": "x"}, "person": "p"}
    )
    snap = pending.failed("worker-3")
    assert snap["words"] == WORDS and "payload" not in snap
    assert pending.held("worker-3")
    # Dismiss drops the request with its row.
    assert pending.dismiss("worker-3")
    assert not pending.held("worker-3") and pending.take("worker-3") is None


def test_nothing_is_held_for_a_title_with_no_failed_row():
    assert not pending.hold("nope", {"payload": {"prompt": "x"}})


def test_try_again_starts_it_exactly_once(monkeypatch):
    pending.fail("worker-3", "boom", kind="spawn", prompt=WORDS)
    pending.hold(
        "worker-3",
        {"payload": {"prompt": WORDS, "spawned": True}, "person": "p", "kind": "spawn"},
    )
    made = []

    async def gated(payload, *, person="", kind="spawn"):
        return None, "worker-3"

    async def create(payload, **kw):
        made.append((payload, kw))
        return JSONResponse({"title": payload["title"]}, status_code=201)

    monkeypatch.setattr(SC, "_create_gated", gated)
    monkeypatch.setattr(SC, "create", create)
    status, body = asyncio.run(SC.try_again("worker-3"))
    assert (status, body) == (201, {"title": "worker-3"})
    assert len(made) == 1
    assert made[0][0]["prompt"] == WORDS and made[0][0]["title"] == "worker-3"
    assert made[0][1]["person"] == "p" and made[0][1]["kind"] == "spawn"
    # Its failed row went with the press.
    assert pending.failed("worker-3") is None
    # A second press starts nothing.
    status, body = asyncio.run(SC.try_again("worker-3"))
    assert status == 409 and body["held"] is False
    assert len(made) == 1


def test_try_again_that_has_to_wait_again_is_queued(monkeypatch):
    pending.fail("worker-3", "boom", kind="spawn", prompt=WORDS)
    pending.hold("worker-3", {"payload": {"prompt": WORDS}, "kind": "spawn"})

    async def gated(payload, *, person="", kind="spawn"):
        return JSONResponse({"title": "worker-3", "queued": True}, status_code=202), ""

    async def create(payload, **kw):  # pragma: no cover — must not run
        raise AssertionError("created while it should wait")

    monkeypatch.setattr(SC, "_create_gated", gated)
    monkeypatch.setattr(SC, "create", create)
    assert asyncio.run(SC.try_again("worker-3")) == (
        202,
        {"title": "worker-3", "queued": True},
    )


def test_a_refused_try_again_holds_it_again_with_the_new_reason(monkeypatch):
    pending.fail("worker-3", "boom", kind="spawn", prompt=WORDS)
    pending.hold("worker-3", {"payload": {"prompt": WORDS}, "kind": "spawn"})

    async def gated(payload, *, person="", kind="spawn"):
        return JSONResponse({"error": "the repo is gone"}, status_code=400), ""

    monkeypatch.setattr(SC, "_create_gated", gated)
    monkeypatch.setattr(
        SC, "_server", lambda: (_ for _ in ()).throw(RuntimeError("no server"))
    )
    status, body = asyncio.run(SC.try_again("worker-3"))
    assert status == 400
    assert pending.failed("worker-3")["error"] == "the repo is gone"
    assert pending.held("worker-3")


def test_a_queued_launch_that_fails_holds_its_request(monkeypatch):
    pending.add("worker-3", "spawn")

    async def create(payload, **kw):
        return JSONResponse({"error": "no room"}, status_code=409)

    monkeypatch.setattr(SC, "create", create)
    monkeypatch.setattr(
        SC, "_server", lambda: (_ for _ in ()).throw(RuntimeError("no server"))
    )
    monkeypatch.setitem(SC._LAUNCH_LOOP, "loop", None)
    err = SC.queued_launch("worker-3", {"prompt": WORDS}, "p", kind="spawn")()
    assert err == "no room"
    assert pending.failed("worker-3")["words"] == WORDS
    assert pending.held("worker-3")
    assert pending.take("worker-3")["payload"]["prompt"] == WORDS


def test_the_route_answers_409_when_nothing_is_held():
    from fastapi.testclient import TestClient

    from backend.web import server

    with TestClient(server.app) as client:
        r = client.post("/api/launch-gate/nothing-here/try-again")
    assert r.status_code == 409 and r.json()["held"] is False


def test_the_live_list_reads_failed_placeholder_rows(monkeypatch):
    """The published sessions leave placeholder rows out; the list adds the
    failed ones, so their card is there on every surface."""
    from backend.web.core import events

    monkeypatch.setattr(events, "sessions_snapshot", lambda: [])
    monkeypatch.setattr(D, "rows_published", lambda: True)
    pending.fail("worker-3", "No folder at /tmp/gone", kind="spawn", prompt=WORDS)
    pending.hold("worker-3", {"payload": {"prompt": WORDS}})
    cards = [c for c in D.decisions() if c["kind"] == "couldnt_start"]
    assert [c["subject"] for c in cards] == ["worker-3"]
    assert cards[0]["yes"]["label"] == "Try again"
