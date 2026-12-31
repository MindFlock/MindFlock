"""The whole-day judge's small joins, on the server (faults 13, 14, 16).

13  Projects answers "what is the status" in ten seconds: one wording for one
    wait, "In the way: <question>" said once (the box says only the thing),
    and the route's "step 2 of 3" on the page as on the bottom bar.
14  Sleep: Home's agent and the memory notice say "your next message".
16  A send another computer refused says why in a person's words, once: the
    "it gets this next" it would have waited behind goes with the failure.
"""

from __future__ import annotations

import pytest

from backend.web.core import home_agent
from backend.web.core import projects as P
from backend.web.core import projects_words as W
from backend.web.core import prompt_router as pr
from backend.web.core import sleep


# --------------------------------------------------------------------------- #
# 14. Sleep's words
# --------------------------------------------------------------------------- #
def test_home_agent_and_the_memory_notice_say_your_next_message_wakes_it():
    assert home_agent.LINES["asleep"] == "Asleep · wakes on your next message"
    assert sleep.memory_notice_text(["a"]).endswith("It wakes on your next message.")
    assert sleep.memory_notice_text(["a", "b"]).endswith(
        "They wake on your next message."
    )


# --------------------------------------------------------------------------- #
# 16. A refused send
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "status, says",
    [
        (501, "runs an older MindFlock that can't take messages from here"),
        (404, "runs an older MindFlock"),
        (403, "did not let this computer in"),
        (503, "did not answer in time"),
        (0, "did not answer in time"),
        (409, "the session is busy there"),
        (500, "something went wrong there"),
    ],
)
def test_a_refused_send_says_why_in_words(status, says):
    line = pr.refused_words("api", "mac-mini", status)
    assert line.startswith("api on mac-mini did not take it: ")
    assert says in line
    assert str(status) not in line.replace("mac-mini", "")


def test_a_failed_piece_drops_what_it_would_have_waited_behind(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    title = "mac-mini::api"
    wait = pr.wait_words(title, "turn")
    b = pr.new_batch(
        "also add tests",
        [
            {
                "text": "also add tests",
                "how": "name",
                "to": {"kind": "session", "title": title, "wait": "turn"},
                "why": "Its name says api. " + wait,
            }
        ],
        0,
    )
    pid = b["pieces"][0]["id"]
    got = pr.settle(
        b["id"], pid, "failed", error=pr.refused_words("api", "mac-mini", 501)
    )
    assert "gets this next" not in got["why"]
    assert got["why"] == "Its name says api."
    assert "older MindFlock" in got["error"]


def test_a_queued_piece_keeps_its_wait_line(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    wait = pr.wait_words("api", "turn")
    b = pr.new_batch(
        "x",
        [
            {
                "text": "x",
                "how": "name",
                "to": {"kind": "session", "title": "api", "wait": "turn"},
                "why": wait,
            }
        ],
        0,
    )
    got = pr.settle(b["id"], b["pieces"][0]["id"], "queued", result={"session": "api"})
    assert got["why"] == wait


# --------------------------------------------------------------------------- #
# 13. Projects
# --------------------------------------------------------------------------- #
NOW = 1_800_000_000.0
CARD = {
    "id": "c1",
    "at": NOW - 130,
    "hash": "#needs-you/w",
    "kind": "ask",
    "text": "Which database should the dashboard stats use?",
}


def _you(since: float) -> dict:
    return {
        "word": "you",
        "why": "card",
        "since": since,
        "card": CARD,
        "whose_move": {"who": "you"},
        "fact": {"kind": "card", "at": since},
    }


def test_the_state_word_is_worded_as_of_the_answer_not_the_board():
    count = {"true": 0, "of": 0, "proposed": False}
    st = _you(NOW - 130)
    stale = W.state_words(st, count, NOW - 125)  # the board, built 2 min earlier
    assert stale["label"] == "Waiting on you · a moment"
    dto = P._state_dto({"state": st, "count": count, "words": stale}, NOW)
    assert dto["label"] == "Waiting on you · 2 min"
    assert "waiting 2 min" in W.in_the_way_box(st, count, NOW)


def test_in_the_way_is_said_once_the_box_says_only_the_thing():
    count = {"true": 0, "of": 0, "proposed": False}
    st = _you(NOW - 130)
    lede = W.in_the_way_words(st, count, NOW)
    box = W.in_the_way_box(st, count, NOW)
    assert lede.startswith("In the way: ")
    assert not box.startswith("In the way")
    assert "Your move" not in box
    assert (
        box
        == "The question “Which database should the dashboard stats use?”, waiting 2 min."
    )
    other = dict(
        st, word="other", wait={"who": "Dana", "what": "the copy for the page"}
    )
    assert (
        W.in_the_way_box(other, count, NOW) == "The copy for the page, since 2 min ago."
    )


def test_the_next_box_drops_the_word_its_head_says():
    assert (
        W.box_words("Next: say what will be true when this is done.", "Next: ")
        == "Say what will be true when this is done."
    )
    assert (
        W.box_words("Nothing comes next: it is done.", "Next: ")
        == "Nothing comes next: it is done."
    )


def test_the_route_s_place_shows_on_the_page():
    row = {
        "flight": {
            "plan_name": "Ship the dashboard",
            "cursor": 1,
            "total": 3,
            "state": "running",
            "step": {"title": "Let CI settle"},
        }
    }
    route = P._route_of(row)
    assert route == {
        "plan": "Ship the dashboard",
        "n": 2,
        "total": 3,
        "kind": "running",
        "step": "Let CI settle",
    }
    assert W.route_words(route) == "Ship the dashboard: step 2 of 3, Let CI settle"
    working = {"title": "orchestrator", "working": True, "route": route}
    assert (
        W.now_words([working])
        == "orchestrator is working. Ship the dashboard: step 2 of 3, Let CI settle."
    )
    parked = {
        "title": "orchestrator",
        "working": False,
        "route": dict(route, kind="waiting_you"),
    }
    assert (
        W.now_words([parked])
        == "Nothing is working on it now; Ship the dashboard: step 2 of 3, Let CI settle."
    )
    assert (
        W.now_words([{"title": "a", "working": True, "route": None}]) == "a is working."
    )
    # Not in the air: no route on the page.
    assert P._route_of({"flight": dict(row["flight"], state="done")}) is None
    assert P._route_of({}) is None
