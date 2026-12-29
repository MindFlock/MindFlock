"""A session sent to another device starts there once, whatever happened to
the answer (core.send_session._create_once; docs/placement.md "One start,
never twice").

Each send's create carries a request id from placement's receipt store
(``place-<hex>``). When its answer is lost (no answer, a 5xx, a 2xx that is
not JSON or has no title), the device is asked by that id: started = the
send succeeded with that title; never seen after every probe and a
confirmed cancel = today's error ("send again" is then true); anything else
= an error that says it may have started there, and a repeat of the same
send reuses the id, so it never makes a second session. An older device
(no request route) gets today's behaviour with a sentence that does not
claim nothing started. A 4xx stays a refusal.

The other device is the existing fakes of test_send_session /
test_send_files, wrapped with the real receipt store; no network, no real
~/.mindflock.
"""

from __future__ import annotations

import pytest

from backend.web.core import placement_apply as A
from backend.web.core import remote
from backend.web.core import send_session
from backend.web.core import spawn_intent as SI
from tests.unit.test_send_session import TITLE, _send, world  # noqa: F401


class Receiver:
    """The device's create route as server._once_per_request runs it, over
    the fake's own create. ``modes`` for the next creates, in order: ``ok``,
    ``lost`` (made, answer lost), ``crash`` (made, then a 500: the receipt is
    dropped as on an exception), ``crash_nothing`` (a 500 before anything was
    made), ``late`` (not arrived yet: ``deliver()``), ``page`` (a 200 that is
    not JSON: nothing made). ``silent`` answers nothing; ``old`` has no
    request route."""

    def __init__(self, monkeypatch, created, *modes, old=False):
        self.inner_post = remote.post_json
        self.inner_get = remote.get_json
        self.created = created
        self.modes = list(modes)
        self.old = old
        self.silent = False
        self.held = []
        self.cancels = 0
        self.asks = 0
        self.ids = []
        monkeypatch.setattr(remote, "post_json", self.post_json)
        monkeypatch.setattr(remote, "get_json", self.get_json)
        monkeypatch.setattr(A, "NO_ANSWER_GAP_S", 0.0)

    def exists(self, title):
        return any(b.get("title") == title for b in self.created)

    async def _create(self, dev, path, body, timeout):
        body = dict(body)
        rid = body.pop("request_id", None)
        if rid is not None:
            got = SI.receipt_begin(
                "spawn", rid, meta={"title": body["title"], "device": "linux-box"}
            )
            if got is not None and got[0] == "done":
                return got[1], dict(got[2], replayed=True)
            if got is not None and got[0] == "cancelled":
                return 409, {"error": "cancelled", "cancelled": True}
            if got is not None:
                return 409, {"error": "still being handled", "in_progress": True}
        status, out = await self.inner_post(dev, path, body, timeout)
        if rid is not None:
            SI.receipt_finish("spawn", rid, status, out)
        return status, out

    def deliver(self):
        import asyncio

        got = [asyncio.run(self._create(*h)) for h in self.held]
        self.held = []
        return got

    async def post_json(self, dev, path, body, timeout=10.0, **kw):
        if self.silent:
            return 0, None
        if path == "/api/instances":
            rid = body.get("request_id")
            self.ids.append(rid)
            mode = self.modes.pop(0) if self.modes else "ok"
            if mode == "late":
                self.held.append((dev, path, dict(body), timeout))
                return 0, None
            if mode == "page":
                return 200, None
            if mode in ("crash", "crash_nothing"):
                b = dict(body)
                b.pop("request_id", None)
                if rid:
                    SI.receipt_begin("spawn", rid, meta={"title": b["title"]})
                if mode == "crash":
                    await self.inner_post(dev, path, b, timeout)
                    if rid:
                        SI.place_made(b["title"])  # as session_create notes it
                if rid:
                    SI.receipt_drop("spawn", rid)  # the exception after begin
                return 500, None
            status, out = await self._create(dev, path, body, timeout)
            if mode == "lost":
                return 0, None
            return status, out
        if path.startswith("/api/placement/requests/") and path.endswith("/cancel"):
            if self.old:
                return 404, None
            self.cancels += 1
            return A.received_cancel(
                path.split("/")[-2], {"device": "linux-box"}, exists=self.exists
            )
        return await self.inner_post(dev, path, body, timeout, **kw)

    async def get_json(self, dev, path, timeout=3.0, **kw):
        if self.silent:
            return 0, None
        if path.startswith("/api/placement/requests/"):
            if self.old:
                return 404, None
            self.asks += 1
            code, body = A.received_status(
                path.rsplit("/", 1)[-1], {"device": "linux-box"}, exists=self.exists
            )
            return code, body if code == 200 else None
        return await self.inner_get(dev, path, timeout, **kw)


def _silent_after_create(rx, monkeypatch):
    real = rx.post_json

    async def post_json(dev, path, body, timeout=10.0, **kw):
        out = await real(dev, path, body, timeout, **kw)
        if path == "/api/instances":
            rx.silent = True
        return out

    monkeypatch.setattr(remote, "post_json", post_json)


# --------------------------------------------------------------------------- #
# send_session (git)
# --------------------------------------------------------------------------- #
class TestSendSession:
    def test_every_create_carries_a_request_id(self, world, monkeypatch):
        rx = Receiver(monkeypatch, world["dev"].created, "ok")
        assert _send().status_code == 200
        assert len(rx.ids) == 1 and SI.is_place_id(rx.ids[0] or "")
        assert A.unsettled(open_only=False) == []

    def test_answer_lost_after_it_started_is_a_success(self, world, monkeypatch):
        rx = Receiver(monkeypatch, world["dev"].created, "lost")
        r = _send()
        assert r.status_code == 200, r.text
        assert r.json()["title"] == "mac::%s" % TITLE
        assert len(world["dev"].created) == 1

    def test_a_5xx_after_it_started_is_a_success(self, world, monkeypatch):
        rx = Receiver(monkeypatch, world["dev"].created, "crash")
        r = _send()
        assert r.status_code == 200, r.text
        assert len(world["dev"].created) == 1

    def test_never_seen_and_cancelled_is_todays_error_and_true(
        self, world, monkeypatch
    ):
        rx = Receiver(monkeypatch, world["dev"].created, "late")
        r = _send()
        assert r.status_code == 502 and r.json()["code"] == "device_offline"
        assert "send again" in r.json()["error"]
        assert rx.cancels == 1 and rx.asks == A.NO_ANSWER_PROBES
        ((status, body),) = rx.deliver()
        assert status == 409 and body.get("cancelled") is True
        assert world["dev"].created == []
        assert A.unsettled(open_only=False) == []

    def test_a_5xx_before_anything_was_made_is_settled_the_same(
        self, world, monkeypatch
    ):
        rx = Receiver(monkeypatch, world["dev"].created, "crash_nothing")
        r = _send()
        assert r.status_code == 502 and "send again" in r.json()["error"]
        assert rx.cancels == 1 and world["dev"].created == []

    def test_silent_says_it_may_have_started_and_a_repeat_makes_no_second(
        self, world, monkeypatch
    ):
        rx = Receiver(monkeypatch, world["dev"].created, "lost")
        _silent_after_create(rx, monkeypatch)
        r = _send()
        assert r.status_code == 502, r.text
        err = r.json()["error"]
        assert r.json()["code"] == "maybe_started"
        assert "may have started there" in err and "look on mac first" in err.lower()
        assert len(world["dev"].created) == 1
        [item] = A.unsettled()
        assert item["actions"] == [], "a send has no Start it here: it is here"
        # The device is back; the same send again reuses the id: no second one.
        rx.silent = False
        monkeypatch.setattr(remote, "post_json", rx.post_json)
        r = _send()
        assert r.status_code == 200, r.text
        assert r.json()["title"] == "mac::%s" % TITLE
        assert len(world["dev"].created) == 1, "never a second session"
        assert len(set(rx.ids)) == 1, "the repeat reused the id"
        assert A.unsettled() == []

    def test_an_older_device_never_claims_nothing_started(self, world, monkeypatch):
        rx = Receiver(monkeypatch, world["dev"].created, "lost", old=True)
        r = _send()
        assert r.status_code == 502
        err = r.json()["error"]
        assert "before the session started" not in err
        assert "may have started there" in err

    def test_a_4xx_stays_a_refusal(self, world, monkeypatch):
        # The device's list did not come (its stand-in has none): the create
        # steps by refusals, TITLE_TRIES past the name, then says so.
        world["dev"].taken = {TITLE} | {
            "%s-%d" % (TITLE, n) for n in range(2, send_session.TITLE_TRIES + 2)
        }
        rx = Receiver(monkeypatch, world["dev"].created)
        r = _send()
        assert r.status_code == 409 and r.json()["code"] == "title_taken"
        assert rx.asks == 0 and rx.cancels == 0
        assert A.unsettled(open_only=False) == []

    def test_a_page_that_is_not_json_is_settled_by_the_id(self, world, monkeypatch):
        rx = Receiver(monkeypatch, world["dev"].created, "page")
        r = _send()
        assert r.status_code == 502 and "send again" in r.json()["error"]
        assert rx.cancels == 1 and world["dev"].created == []
