"""Projects on the Needs you cards (w150 contract): ``project``,
``if_no_answer`` and ``project_offer`` on every card, the order inside a
band, and the ``finish_line`` card (``core.projects`` through
``core.decisions.build``). All names and data invented."""

from __future__ import annotations

import statistics
import time

import pytest

from backend.web.core import decisions as D
from backend.web.core import projects as P
from tests.unit.test_projects_store import row

NOW = time.time()


@pytest.fixture
def rows(monkeypatch):
    box: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    return box


def card(cid, title, lid, *, age=60.0, band="blocked", kind="question"):
    return {
        "id": cid,
        "kind": kind,
        "glyph": "k-question",
        "band": band,
        "session": {"title": title, "lineage_id": lid},
        "subject": title,
        "since": NOW - age,
        "age_text": "",
        "headline": "Which one?",
        "look_at": None,
        "folds": [],
        "yes": None,
        "no": None,
        "extras": [],
    }


def listed(cards, finish_lines=()):
    out = D.build(
        [],
        [],
        now=NOW,
        cards_in=cards,
        finish_lines=finish_lines,
        annotate=P.annotate_cards,
        order=P.card_order,
        offer=P.offer_cards,
    )
    return [D.public(c) for c in out]


def project(name, lid, points, people=()):
    pid = P.make(name=name, sessions=[lid])
    P.edit_statements(
        pid,
        {"edit": [{"text": t, "proof_kinds": ["merged"]} for t in points]},
        person=True,
    )
    if people:
        P.set_people(pid, [{"name": n} for n in people])
    return pid


# --------------------------------------------------------------------------- #
# The fields
# --------------------------------------------------------------------------- #
def test_without_projects_every_card_still_says_what_happens_if_left(rows):
    out = listed([card("c1", "alpha", "l1")])
    assert out[0]["if_no_answer"] == {"text": "Nothing happens, it waits."}
    assert "project" not in out[0] and "project_offer" not in out[0]


def test_a_card_carries_its_project_and_what_waits_with_it(rows):
    rows += [row("l1", "alpha")]
    pid = project("Invoice export", "l1", ["One CSV a month", "PDF too"], ["Sam"])
    [c] = listed([card("c1", "alpha", "l1")])
    assert c["project"]["id"] == pid and c["project"]["name"] == "Invoice export"
    assert c["project"]["statement"]["n"] == 1 and c["project"]["statement"]["of"] == 2
    assert c["project"]["proposed"] is True
    assert c["if_no_answer"]["text"] == (
        "Nothing happens, it waits. Proposed point 1 waits with it, and so does Sam."
    )
    assert "_order" not in c  # internal, never served
    # the state as the Projects page words it, and its place in that list
    assert c["project"]["state"] == "No finish line yet"
    assert c["project"]["state_word"] == "no_finish" and c["project"]["rank"] == 0


def test_the_project_line_carries_the_projects_lists_order(rows):
    rows += [row("l1", "late"), row("l2", "fine")]
    a = project("Agreed, nobody on it", "l1", ["One"])
    P.edit_statements(a, {"agree": True}, person=True)
    b = project("Still proposed", "l2", ["One"])
    out = {
        c["id"]: c for c in listed([card("c1", "late", "l1"), card("c2", "fine", "l2")])
    }
    ranks = {c["project"]["id"]: c["project"]["rank"] for c in out.values()}
    listed_order = [p["id"] for p in P.board_list()["projects"]]
    assert sorted(ranks, key=ranks.get) == listed_order
    assert {a, b} == set(ranks)


def test_the_offer_rides_on_a_sessions_first_card_only_and_never_after_no(rows):
    rows += [
        row("l1", "alpha", task="Fix the login redirect on mobile", created_at=NOW)
    ]
    first = listed([card("c1", "alpha", "l1")])[0]
    assert first["project_offer"]["name"] == "Login redirect"
    offer_id = first["project_offer"]["offer_id"]
    # the same card keeps it; a later card of the same session never has it
    assert listed([card("c1", "alpha", "l1")])[0]["project_offer"]["offer_id"] == (
        offer_id
    )
    assert "project_offer" not in listed([card("c2", "alpha", "l1")])[0]
    # after No it is gone from the first card too
    P.not_one(offer_id)
    assert "project_offer" not in listed([card("c1", "alpha", "l1")])[0]


def test_no_offer_once_a_project_holds_the_session(rows):
    rows += [
        row("l1", "alpha", task="Fix the login redirect on mobile", created_at=NOW)
    ]
    P.make(name="Sign-in", sessions=["l1"])
    assert "project_offer" not in listed([card("c1", "alpha", "l1")])[0]


# --------------------------------------------------------------------------- #
# The order inside a band: one test per rule
# --------------------------------------------------------------------------- #
def test_order_rule_1_a_card_on_the_last_open_point_goes_first(rows):
    rows += [row("l1", "last"), row("l2", "many")]
    project("Almost there", "l1", ["The last one"])
    project("Long way", "l2", ["One", "Two", "Three"])
    out = listed([card("c1", "last", "l1", age=10), card("c2", "many", "l2", age=900)])
    assert [c["id"] for c in out] == ["c1", "c2"]


def test_order_rule_2_then_a_card_a_named_person_waits_on(rows):
    rows += [row("l1", "waited"), row("l2", "nobody")]
    project("Waited for", "l1", ["One", "Two"], ["Sam"])
    project("Nobody waits", "l2", ["One", "Two"])
    out = listed(
        [card("c1", "waited", "l1", age=10), card("c2", "nobody", "l2", age=900)]
    )
    assert [c["id"] for c in out] == ["c1", "c2"]


def test_order_rule_3_then_more_points_behind_it(rows):
    rows += [row("l1", "more"), row("l2", "fewer")]
    project("More behind", "l1", ["One", "Two", "Three"])
    project("Fewer behind", "l2", ["One", "Two"])
    out = listed([card("c1", "more", "l1", age=10), card("c2", "fewer", "l2", age=900)])
    assert [c["id"] for c in out] == ["c1", "c2"]


def test_order_rule_4_then_oldest_first_and_bands_still_come_first(rows):
    out = listed(
        [
            card("young", "a", "l1", age=10),
            card("old", "b", "l2", age=900),
            card("check", "c", "l3", age=5000, band="to_check"),
        ]
    )
    assert [c["id"] for c in out] == ["old", "young", "check"]


# --------------------------------------------------------------------------- #
# Is this the finish line?
# --------------------------------------------------------------------------- #
def test_one_finish_line_card_per_proposed_project_gone_once_agreed(rows):
    rows += [row("l1", "alpha")]
    pid = project("Invoice export", "l1", ["One CSV a month", "PDF too"])
    asks = P.finish_line_asks()
    assert [a["project_id"] for a in asks] == [pid]
    [c] = [c for c in listed([], asks) if c["kind"] == "finish_line"]
    assert c["headline"] == "Is this the finish line?" and c["band"] == "to_check"
    assert c["session"] is None and c["subject"] == "Invoice export"
    assert [s["text"] for s in c["finish_line"]["statements"]] == [
        "One CSV a month",
        "PDF too",
    ]
    assert c["finish_line"]["hash"] == "#projects/%s/finish-line" % pid
    assert (c["yes"]["label"], c["no"]["label"]) == ("Sounds good", "Let's change it…")
    assert c["no"]["note_required"] is False
    assert c["look_at"]["text"] == "1. One CSV a month · 2. PDF too"
    assert c["yes"]["effect"] == "The project is done when these 2 points are true"
    assert c["if_no_answer"]["text"] == (
        "Nothing happens, it waits. The finish line stays proposed."
    )
    built = D.build([], [], now=NOW, finish_lines=asks)
    assert D.acts(built[0], "yes")[0]["path"] == "/api/project/%s/statements" % pid
    assert D.acts(built[0], "yes")[0]["json"] == {"agree": True}
    P.edit_statements(pid, {"agree": True}, person=True)
    assert P.finish_line_asks() == []


def test_no_finish_line_card_without_points_or_without_projects(rows):
    assert P.finish_line_asks() == []
    rows += [row("l1", "alpha")]
    P.make(name="Bare", sessions=["l1"])
    assert P.finish_line_asks() == []


# --------------------------------------------------------------------------- #
# What it costs
# --------------------------------------------------------------------------- #
def test_under_a_millisecond_a_card_and_nothing_measurable_without_projects(rows):
    # nothing: one cached stat for the whole list
    cards = [card("c%d" % i, "s%d" % i, "l%d" % i) for i in range(60)]
    t0 = time.perf_counter()
    for _ in range(20):
        P.annotate_cards([dict(c) for c in cards])
    per_card_empty = (time.perf_counter() - t0) / (20 * 60)
    # the offers read every row once a minute at most, then a dict lookup
    rows += [
        row("l%d" % i, "s%d" % i, task="Fix the export number %d" % i, created_at=NOW)
        for i in range(60)
    ]
    P.offer_cards([dict(c) for c in cards])
    t0 = time.perf_counter()
    for _ in range(20):
        P.offer_cards([dict(c) for c in cards])
    per_card_offer = (time.perf_counter() - t0) / (20 * 60)
    del rows[:]
    # 60 sessions, 20 projects
    rows += [row("l%d" % i, "s%d" % i) for i in range(60)]
    for j in range(20):
        P.make(name="Project %d" % j, sessions=["l%d" % (j * 3)])
    P.annotate_cards([dict(c) for c in cards])  # builds the line index once
    runs = []
    for _ in range(20):
        batch = [dict(c) for c in cards]
        t0 = time.perf_counter()
        P.annotate_cards(batch)
        runs.append((time.perf_counter() - t0) / len(batch))
    per_card = statistics.median(runs)
    print(
        "\nannotate: no projects %.1f µs a card; 60 sessions, 20 projects "
        "%.1f µs a card; offers %.1f µs a card"
        % (per_card_empty * 1e6, per_card * 1e6, per_card_offer * 1e6)
    )
    assert per_card_empty < 0.00005
    assert per_card_offer < 0.001
    assert per_card < 0.001
