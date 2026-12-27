"""Needs you is one list: four groups, one count, Your answers (T-173).

``backend.web.core.needs_you`` and what ``GET /api/decisions``, ``POST
/api/decisions/answers`` and ``mindflock status`` say with it.
"""

from __future__ import annotations

import json

import pytest

from backend.web.core import decisions as D
from backend.web.core import needs_you as N
from backend.web.core import outbox
from tests.unit.test_decisions import NOW, DIALOG, _row, _seven


def _twelve():
    """The fixture mix of the acceptance: 5 waiting, 3 stopped, 3 to check,
    1 from your list — each a card of its own (one card per session)."""

    def card(i, band, kind="question", title=None, since=0.0):
        return {
            "id": "c%d" % i,
            "kind": kind,
            "band": band,
            "session": {"title": title} if title is not None else None,
            "headline": "Card number %d waits on you" % i,
            "since": since or NOW - i,
        }

    out = [card(i, "blocked", title="s%d" % i) for i in range(5)]
    out += [card(5 + i, "trouble", "agent_closed", "w%d" % i) for i in range(3)]
    out += [card(8 + i, "to_check", "review", "r%d" % i) for i in range(3)]
    out += [card(11, "yours", "approval", None)]
    return out


# --------------------------------------------------------------------------- #
# The one count and its four groups
# --------------------------------------------------------------------------- #
def test_twelve_cards_are_one_count_and_four_groups_that_add_up():
    ov = N.overview(_twelve())
    assert ov["count"] == 12
    assert [g["id"] for g in ov["groups"]] == ["waiting", "stopped", "check", "yours"]
    assert [g["heading"] for g in ov["groups"]] == [
        "Waiting on you",
        "Stopped or failing",
        "To check",
        "From your list",
    ]
    assert [g["count"] for g in ov["groups"]] == [5, 3, 3, 1]
    assert sum(g["count"] for g in ov["groups"]) == ov["count"]
    assert ov["head"] == (
        "Needs you 12 · 5 waiting · 3 stopped · 3 to check · 1 from your list"
    )


def test_a_group_with_nothing_is_left_out_of_the_words_but_not_the_groups():
    cards = [c for c in _twelve() if c["band"] != "trouble"]
    ov = N.overview(cards)
    assert ov["head"] == "Needs you 9 · 5 waiting · 3 to check · 1 from your list"
    assert [g["count"] for g in ov["groups"]] == [5, 0, 3, 1]
    assert N.overview([]) == {
        "count": 0,
        "counts": {"blocked": 0, "trouble": 0, "to_check": 0, "yours": 0},
        "groups": N.groups({}),
        "head": "Needs you 0",
        "parts": "",
    }


def test_the_stopped_or_failing_cards_are_in_the_count():
    """The fault this ticket fixes: the pill said 3 while 5 cards waited (it
    counted only Waiting on you). Every band is in the one count."""
    cards = _seven()
    ov = D.summary(cards)
    assert ov["count"] == len(cards) == 7
    assert ov["counts"]["trouble"] == 3


def test_the_groups_follow_the_words_table():
    from backend import words

    assert [g["band"] for g in N.groups({})] == list(D.BANDS)
    assert [g["heading"] for g in N.groups({})] == [
        g["word"] for g in words.GROUPS.values()
    ]


# --------------------------------------------------------------------------- #
# Row words and what a card is about
# --------------------------------------------------------------------------- #
def test_each_card_says_a_few_words_and_what_it_is_about():
    by = {c["kind"]: D.public(c) for c in _seven()}
    assert by["agent_closed"]["short"] == "Agent closed"
    assert by["review"]["short"] == "Ready to review"
    assert by["scheduled_failure"]["short"] == "Scheduled run did not start"
    assert by["approval"]["short"].startswith("Approve: publish 2.4")
    assert by["agent_closed"]["ref"] == "session:billing-export"
    assert by["approval"]["ref"] == "todo:t9"
    assert by["scheduled_failure"]["ref"] == "unattended:u1"
    for c in by.values():
        assert 0 < len(c["short"]) <= N.SHORT_MAX
        assert "_key" not in c and "_acts" not in c


def test_a_long_headline_is_cut_at_a_word():
    card = {
        "kind": "question",
        "headline": "Should the index skip every archived project too?",
    }
    short = N.short_of(card)
    assert short.endswith("…") and len(short) <= N.SHORT_MAX
    assert not short[:-1].endswith(" ")


# --------------------------------------------------------------------------- #
# A worker whose agent closed names its lead
# --------------------------------------------------------------------------- #
def test_a_worker_whose_agent_closed_is_stopped_or_failing_and_names_its_lead():
    rows = [
        _row("orchestrator"),
        _row(
            "worker-api",
            parent="orchestrator",
            activity="offline",
            activity_since=NOW - 840,
        ),
    ]
    (card,) = D.build(rows, [], now=NOW)
    assert card["kind"] == "agent_closed" and card["band"] == "trouble"
    assert card["session"]["lead"] == "orchestrator"
    assert "orchestrator" in card["look_at"]["text"]
    assert card["extras"][0] == {"label": "Open orchestrator", "op": "open_lead"}
    assert D.acts(card, "open_lead") == [
        {"method": "OPEN", "path": "orchestrator", "json": {}, "if_note": False}
    ]
    assert D.public(card)["short"] == "Agent closed"


def test_one_card_per_session_the_next_ask_after_the_first():
    rows = [
        _row(
            "csv-export",
            activity="clarify",
            asking={"kind": "dialog", "ts": NOW - 5, "seq": 1, "dialog": DIALOG},
        )
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    cards = D.build(rows, waiting, now=NOW)
    assert len([c for c in cards if c["session"]["title"] == "csv-export"]) == 1


# --------------------------------------------------------------------------- #
# Your answers
# --------------------------------------------------------------------------- #
@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    N._LOADED[0] = None
    yield tmp_path
    N._LOADED[0] = None


def test_an_answer_on_a_card_is_written_down_with_what_it_does(home):
    card = next(c for c in _seven() if c["kind"] == "permission")
    e = N.record_card(card, "yes", source="phone", now=NOW)
    assert e["said"] == "Sure, just this once"
    assert e["session"] == "api-auth"
    assert e["outcome"] == card["yes"]["effect"]
    assert e["source"] == "phone" and e["undone"] is False
    saved = json.loads((home / "answers.json").read_text("utf-8"))
    assert saved["answers"][0]["id"] == e["id"]


def test_answers_are_newest_first_and_one_can_be_marked_undone(home):
    N.record(said="All good", card="k1", session="docs-refresh", now=NOW)
    N.record(
        said="Not quite…", card="k2", session="csv-export", note="fix it", now=NOW + 1
    )
    assert [a["said"] for a in N.answers()] == ["Not quite…", "All good"]
    assert N.mark_undone("k1") is True
    assert N.mark_undone("nope") is False
    assert [a["undone"] for a in N.answers()] == [False, True]
    assert N.record(said="   ") is None
    # The record is read back from disk by a fresh process.
    N._LOADED[0] = None
    N._ANSWERS.clear()
    assert len(N.answers()) == 2


def test_the_record_keeps_a_bounded_number(home, monkeypatch):
    monkeypatch.setattr(N, "ANSWERS_KEEP", 3)
    for i in range(5):
        N.record(said="Yes %d" % i, now=NOW + i)
    assert [a["said"] for a in N.answers()] == ["Yes 4", "Yes 3", "Yes 2"]


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


@pytest.fixture
def twelve(monkeypatch):
    cards = _twelve()
    for c in cards:
        c.setdefault("_acts", {})
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    return cards


def test_get_serves_the_one_count_its_groups_and_the_head(client, twelve):
    body = client.get("/api/decisions").json()
    assert body["count"] == 12 == len(body["cards"])
    assert [g["count"] for g in body["groups"]] == [5, 3, 3, 1]
    assert body["head"].startswith("Needs you 12 · 5 waiting")
    assert all(c["short"] and c["ref"] for c in body["cards"])
    assert "answers" not in body
    # One session's card: the count stays the whole list's.
    one = client.get("/api/decisions", params={"session": "s0"}).json()
    assert len(one["cards"]) == 1 and one["count"] == 12


def test_answers_from_the_web_are_kept_on_the_server(client, twelve, home):
    r = client.post(
        "/api/decisions/answers",
        json={
            "said": "All good",
            "card": "k-web",
            "session": "docs-refresh",
            "asked": "Look over the guide",
        },
    )
    assert r.status_code == 200 and r.json()["answer"]["source"] == "web"
    assert client.post("/api/decisions/answers", json={"said": ""}).status_code == 400
    got = client.get("/api/decisions", params={"answers": "1"}).json()["answers"]
    assert [(a["said"], a["session"]) for a in got] == [("All good", "docs-refresh")]
    assert client.post(
        "/api/decisions/answers", json={"card": "k-web", "undone": True}
    ).json() == {"ok": True}
    got = client.get("/api/decisions", params={"answers": "1"}).json()["answers"]
    assert got[0]["undone"] is True


def test_an_answer_through_the_card_route_is_written_down(client, monkeypatch, home):
    from backend.web.routes import decisions as R

    cards = _seven()
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    monkeypatch.setattr(D, "poke", lambda: None)

    async def fake(request, method, path, body):
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", fake)
    card = next(c for c in cards if c["kind"] == "permission")
    assert client.post("/api/decisions/%s/yes" % card["id"], json={}).status_code == 200
    (a,) = N.answers()
    assert (a["said"], a["session"], a["card"]) == (
        "Sure, just this once",
        "api-auth",
        card["id"],
    )


def test_the_answer_is_written_down_before_the_list_is_looked_at_again(
    client, monkeypatch, home
):
    """Newcomer judge 4, finding 9: Your answers, open, refetches on
    ``decisions.changed``; the route emitted it (``poke``) before it wrote
    the answer down, so the open page missed the new row."""
    from backend.web.routes import decisions as R

    cards = _seven()
    seen = []
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    monkeypatch.setattr(D, "poke", lambda: seen.append(len(N.answers())))

    async def fake(request, method, path, body):
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", fake)
    card = next(c for c in cards if c["kind"] == "permission")
    assert client.post("/api/decisions/%s/yes" % card["id"], json={}).status_code == 200
    # When the list was looked at again, the answer was already kept.
    assert seen and seen[-1] == 1


# --------------------------------------------------------------------------- #
# mindflock status
# --------------------------------------------------------------------------- #
def test_mindflock_status_prints_the_servers_count_line(monkeypatch, capsys):
    from backend import cli

    body = {
        "count": 12,
        "counts": {"blocked": 5, "trouble": 3, "to_check": 3, "yours": 1},
    }
    monkeypatch.setattr(cli.client, "discover", lambda host, port: "http://x")
    monkeypatch.setattr(
        cli.client, "get", lambda base, path: body if path == "/api/decisions" else []
    )
    import argparse

    args = argparse.Namespace(host=None, port=None, as_json=False)
    assert cli._cmd_status(args) == 0
    assert capsys.readouterr().out.strip() == (
        "12 need you: 5 waiting · 3 stopped · 3 to check · 1 from your list"
    )
    args.as_json = True
    cli._cmd_status(args)
    out = json.loads(capsys.readouterr().out)
    assert out["count"] == 12
