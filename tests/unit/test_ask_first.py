""" "Always ask before sending" (router.json ``ask_first``) holds wherever a
message is placed: the preview the top box and the phone show, and the send
itself. The top box once showed "asks" while the server sent its guess."""

from __future__ import annotations

import pytest

from backend.web.core import prompt_router as pr
from backend.web.routes import dispatch as rt

from .test_topbox_truth import _rows

SETTINGS = {"model": "words", "queue_working": True}
REPLY = "no, don't add redis, use the cache we already have"


@pytest.fixture
def asks(monkeypatch):
    on = {"v": True}
    monkeypatch.setattr(pr, "ask_first", lambda: on["v"])
    return on


def _split(text):
    return rt._split(text, _rows(), [], dict(pr.dispatch_settings(), **SETTINGS))


@pytest.mark.parametrize("text", [REPLY, "use postgres for the dashboard stats"])
def test_a_guess_at_a_session_is_held_with_it_as_a_choice(asks, text):
    asks["v"] = False
    (free,) = _split(text)
    title = free["to"]["title"]
    asks["v"] = True
    (p,) = _split(text)
    assert p["to"] is None
    assert title in p["why"]
    assert p["choices"][0]["title"] == title
    assert p["choices"][1]["kind"] == "new"


def test_the_persons_own_lines_are_held_too(asks):
    (p,) = rt._split_given([REPLY], _rows(), dict(pr.dispatch_settings(), **SETTINGS))
    assert p["to"] is None


@pytest.mark.parametrize(
    "text, kind",
    [("billing-export: use the cache", "session"), ("idea: a dark mode", "idea")],
)
def test_what_you_named_goes_as_placed(asks, text, kind):
    (p,) = _split(text)
    assert p["to"]["kind"] == kind


def test_the_setting_is_read_from_the_routers_file():
    assert pr.ask_first() is False
    pr.set_ask_first(True)
    try:
        assert pr.ask_first() is True
    finally:
        pr.set_ask_first(False)
