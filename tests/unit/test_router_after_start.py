"""A moment after a send STARTED a session, a task of its own is asked
(the lead's rule (b), from the desktop walk: "Speed up the login page",
typed right after "Add a dark mode toggle to settings" started its
session, went into that session). "New session" first, the just-started
session second; never sent to either. A follow-up ("also …", "it …"),
words it shares, a send that did not start it, or a later minute: as
before, to that session."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from . import router_seamless_corpus as C

JUST = "add-dark-mode-toggle"
FIRST = "Add a dark mode toggle to settings"


@pytest.fixture
def fleet(monkeypatch):
    from backend.web import server
    from backend.web.routes import dispatch as rt

    got = C.install(monkeypatch)
    now = got["now"]
    row = {
        "title": JUST,
        "task": FIRST,
        "task_headline": FIRST,
        "activity": "working",
        "activity_since": now - 30,
        "created_at": now - 30,
        "path": C.repo_path(C.HERE, C.CHECKOUTS[C.HERE][0]),
    }
    rows = got["rows"] + [row]
    monkeypatch.setattr(rt, "_session_rows", lambda request: [dict(r) for r in rows])
    got["client"] = TestClient(server.app)
    return got


def _sent(text: str, new: bool, ago: float = 30.0) -> None:
    from backend.web.core import prompt_router as pr

    pr.record(
        {
            "text": text,
            "target": JUST,
            "new": new,
            "status": "started" if new else "sent",
        },
        now=time.time() - ago,
    )


def _preview(client, text):
    r = client.post("/api/dispatch/preview", json={"text": text})
    assert r.status_code == 200, r.text
    (p,) = r.json()["pieces"]
    return p


def _goes(p) -> str:
    to = p.get("to") or {}
    return str(to.get("title") or "") if to.get("kind") == "session" else ""


@pytest.mark.parametrize(
    "text",
    [
        "Speed up the login page",
        "Write tests for the date parser",
        "Translate the error messages into Spanish",
    ],
)
def test_a_task_of_its_own_just_after_a_start_is_asked_new_first(fleet, text):
    _sent(FIRST, new=True)
    p = _preview(fleet["client"], text)
    assert p["to"] is None, p
    kinds = [(c.get("kind"), c.get("title")) for c in p["choices"]]
    assert kinds[0][0] == "new", kinds
    assert kinds[1] == ("session", JUST), kinds
    assert len(kinds) == 2, kinds
    assert JUST in p["why"] and "Which is it?" in p["why"]
    # Enter takes the first (the top box says both before it is pressed).
    assert p.get("enter_first") is True


@pytest.mark.parametrize(
    "text",
    [
        "also make it dark by default",
        "make it remember the choice",
        "and the toggle should sit under Appearance",
        "use the system setting for the dark mode default",
    ],
)
def test_a_follow_up_just_after_a_start_still_goes_to_it(fleet, text):
    _sent(FIRST, new=True)
    assert _goes(_preview(fleet["client"], text)) == JUST


def test_only_that_ask_says_enter_takes_the_first(fleet):
    p = _preview(fleet["client"], "Speed up the login page")
    assert "enter_first" not in p


def test_after_a_send_that_did_not_start_it_nothing_changes(fleet):
    _sent("make the toggle round", new=False)
    assert _goes(_preview(fleet["client"], "Speed up the login page")) == JUST


def test_past_two_minutes_after_the_start_nothing_changes(fleet):
    _sent(FIRST, new=True, ago=180)
    assert _goes(_preview(fleet["client"], "Speed up the login page")) == JUST


def test_a_task_sharing_a_word_with_the_first_goes_to_it(fleet):
    # "settings" is the first task's own word: more for it, not new work.
    _sent(FIRST, new=True)
    assert _goes(_preview(fleet["client"], "Add a reset button to settings")) == JUST
