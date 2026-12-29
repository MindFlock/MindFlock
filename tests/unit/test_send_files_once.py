"""send_files' "start a session there" starts once, whatever happened to the
answer (core.send_session._create_once). The receiver model is
test_send_once.Receiver over test_send_files' fake device."""

from __future__ import annotations

from backend.web.core import placement_apply as A
from backend.web.core import spawn_intent as SI
from tests.unit.test_send_files import TITLE, _send, world  # noqa: F401
from tests.unit.test_send_once import Receiver, _silent_after_create


def test_answer_lost_after_it_started_is_a_success(world, monkeypatch):  # noqa: F811
    rx = Receiver(monkeypatch, world["dev"].created, "lost")
    r = _send(["tripwire"], note="install it as a service and start it")
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "mlrig2023::" + TITLE
    assert len(world["dev"].created) == 1 and SI.is_place_id(rx.ids[0] or "")


def test_silent_says_it_may_have_started_and_a_repeat_makes_no_second(
    world, monkeypatch  # noqa: F811
):
    rx = Receiver(monkeypatch, world["dev"].created, "lost")
    _silent_after_create(rx, monkeypatch)
    r = _send(["tripwire"], note="install it")
    assert r.status_code == 502, r.text
    assert "may have started there" in r.json()["error"]
    rx.silent = False
    monkeypatch.setattr(
        __import__("backend.web.core.remote", fromlist=["x"]), "post_json", rx.post_json
    )
    r = _send(["tripwire"], note="install it")
    assert r.status_code == 200, r.text
    assert len(world["dev"].created) == 1, "never a second session"
    assert A.unsettled() == []


def test_never_seen_and_cancelled_is_todays_error(world, monkeypatch):  # noqa: F811
    rx = Receiver(monkeypatch, world["dev"].created, "late")
    r = _send(["tripwire"], note="install it")
    assert r.status_code == 502 and "send again" in r.json()["error"]
    assert rx.cancels == 1
    ((status, _b),) = rx.deliver()
    assert status == 409 and world["dev"].created == []


def test_a_repeat_asks_under_the_same_name(monkeypatch):
    """The name a repeat finds in use there may be the session its own first
    try started: it asks for that name again, never for "-2"."""
    import asyncio

    from backend.web.core import remote, send_session

    asked = []

    async def get_json(dev, path, timeout=3.0, **kw):
        return 200, {"instances": [{"title": "tidy"}]}

    async def post_json(dev, path, body, timeout=10.0, **kw):
        asked.append(body["title"])
        return 202, {"title": body["title"]}

    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(remote, "post_json", post_json)
    dev = {"key": "mini", "host": "mini"}
    for repeat in (True, False):
        asyncio.run(
            send_session._create(dev, "tidy", {"request_id": "r1"}, "", repeat=repeat)
        )
    assert asked == ["tidy", "tidy-2"]
