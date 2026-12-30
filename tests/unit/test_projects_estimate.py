"""When a project will be done: the estimate's arithmetic
(``projects_facts.estimate``) and its words (``projects_words.estimate_words``,
``estimate_told``). All data invented."""

from __future__ import annotations

import re

from backend.web.core import projects_facts as F
from backend.web.core import projects_words as W
from tests.unit.test_projects_facts import NOW, D, H, S

START = NOW - 4 * D


def st(n, state="open", met_at=0.0, sessions=("l1",)):
    """A statement as ``statement_view`` gives it."""
    proof = [{"kind": "merged", "at": met_at}] if state == "true" else []
    return {
        "id": "s-%08d" % n,
        "n": n,
        "text": "Point %d" % n,
        "state": state,
        "proof": proof,
        "missing": [] if state == "true" else ["merged"],
        "sessions": list(sessions),
    }


def six(met=2, met_at=NOW - 2 * D):
    return [st(i + 1, "true", met_at) for i in range(met)] + [
        st(i + 1) for i in range(met, 6)
    ]


def est(statements, facts=None, agreed=True, start=START, now=NOW):
    facts = [S("l1")] if facts is None else facts
    return F.estimate(statements, agreed, facts, start, now)


def words(e):
    return W.estimate_words(e)


# --- the arithmetic ---------------------------------------------------------------


def test_the_pace_so_far_gives_the_time_left():
    # 2 of 6 met in 4 days: 2 days a point, 4 points left -> 8 days.
    e = est(six())
    assert e["kind"] == "days"
    assert e["met"] == 2 and e["of"] == 6
    assert abs(e["left_s"] - 8 * D) < 1
    w = words(e)
    assert w["short"] == "About 8 days"
    assert w["basis"] == "2 of 6 points met in 4 days"
    assert w["text"] == "About 8 days: 2 of 6 points met in 4 days."


def test_zero_points_met_gives_no_estimate_and_says_why():
    e = est(six(met=0))
    assert e["kind"] == "no_point"
    assert e["left_s"] == 0
    assert words(e)["text"] == "No estimate yet: no point has been met."


def test_a_project_with_no_finish_line_has_nothing_to_measure_against():
    e = est([])
    assert e["kind"] == "no_finish"
    assert words(e)["text"] == (
        "No estimate yet: there is no finish line to measure against."
    )


def test_all_points_met_is_done_with_how_long_it_took():
    statements = [st(i + 1, "true", NOW - D) for i in range(6)]
    e = est(statements)
    assert e["kind"] == "done"
    assert abs(e["spent_s"] - 3 * D) < 1  # START to the last point met
    assert words(e)["text"] == "Done: all 6 points met in 3 days."


def test_a_stalled_week_gives_no_estimate_only_the_stall():
    # 2 met 9 days ago, nothing worked on or asked since.
    quiet = [S("l1", touched_at=NOW - 9 * D)]
    e = est(six(met_at=NOW - 9 * D), facts=quiet, start=NOW - 12 * D)
    assert e["kind"] == "stalled"
    assert abs(e["quiet_s"] - 9 * D) < 1
    assert words(e)["text"] == (
        "No estimate now: 2 of 6 points met, then nothing moved for 9 days."
    )


def test_six_quiet_days_still_estimate_and_working_is_never_stalled():
    six_days = [S("l1", touched_at=NOW - 6 * D)]
    assert (
        est(six(met_at=NOW - 6 * D), facts=six_days, start=NOW - 8 * D)["kind"]
        == "days"
    )
    working = [S("l1", touched_at=NOW - 9 * D, working=True)]
    assert (
        est(six(met_at=NOW - 9 * D), facts=working, start=NOW - 12 * D)["kind"]
        == "days"
    )


def test_a_card_waiting_on_you_moves_the_estimate_and_its_time_is_yours():
    plain = est(six())
    card = {
        "id": "c1",
        "at": NOW - 2 * D,
        "hash": "#needs-you/x",
        "kind": "ask",
        "text": "",
    }
    e = est(six(), facts=[S("l1", card=card)])
    # The 2 days the card waited are the person's: not in the agents' pace.
    assert e["yours"] == {"points": 4, "since": NOW - 2 * D, "waited_s": 2 * D}
    assert abs(e["work_s"] - 2 * D) < 1
    assert abs(e["left_s"] - 4 * D) < 1  # 1 day a point of work, 4 left
    assert e["left_s"] != plain["left_s"]
    w = words(e)
    assert w["short"] == "About 4 days after you answer"
    assert w["text"] == (
        "About 4 days after you answer: 2 of 6 points met in 2 days of work; "
        "4 points have waited on you for 2 days."
    )


def test_only_the_points_behind_the_card_wait_on_you():
    card = {"id": "c1", "at": NOW - D, "hash": "", "kind": "ask", "text": ""}
    statements = six()
    for s in statements[3:]:
        s["sessions"] = ["l2"]
    e = est(statements, facts=[S("l1", card=card), S("l2")])
    assert e["yours"]["points"] == 1
    assert "1 point has waited on you for 1 day" in words(e)["text"]


def test_no_point_met_with_a_card_says_it_waits_on_you():
    card = {"id": "c1", "at": NOW - 3 * H, "hash": "", "kind": "ask", "text": ""}
    e = est(six(met=0), facts=[S("l1", card=card)])
    assert words(e)["text"] == (
        "No estimate yet: no point has been met; 6 points have waited on you for 3 hours."
    )


def test_a_proposed_finish_line_says_proposed_points():
    w = words(est(six(), agreed=False))
    assert w["basis"] == "2 of 6 proposed points met in 4 days"


def test_a_point_with_no_way_to_prove_it_is_named():
    statements = six()
    statements[5]["state"] = "not_provable"
    assert words(est(statements))["text"].endswith(
        "; point 6 has no way to be proven yet, so it never counts."
    )


def test_a_fast_first_point_does_not_promise_minutes():
    # One point met 10 minutes after the start: the pace takes at least an hour.
    e = est([st(1, "true", NOW), st(2)], start=NOW - 600)
    assert e["left_s"] >= F.MIN_WORK_S
    assert words(e)["short"] == "About 1 hour"


def test_spans_read_aloud():
    assert W.long_span(30 * 60) == "under an hour"
    assert W.long_span(H) == "1 hour"
    assert W.long_span(5 * H) == "5 hours"
    assert W.long_span(D) == "1 day"
    assert W.long_span(13 * D) == "13 days"
    assert W.long_span(21 * D) == "3 weeks"
    assert (
        words({"kind": "days", "met": 1, "of": 2, "left_s": 600, "spent_s": 600})[
            "short"
        ]
        == "Under an hour"
    )


# --- read aloud: never a bare date, always a reason ----------------------------------

_DATE_RX = re.compile(
    r"\b\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b|\b20\d\d\b"
)


def test_every_estimate_is_one_sentence_with_its_basis_and_no_bare_date():
    card = {"id": "c1", "at": NOW - D, "hash": "", "kind": "ask", "text": ""}
    cases = [
        est(six()),
        est(six(met=0)),
        est([]),
        est([st(i + 1, "true", NOW - D) for i in range(6)]),
        est(
            six(met_at=NOW - 9 * D),
            facts=[S("l1", touched_at=NOW - 9 * D)],
            start=NOW - 12 * D,
        ),
        est(six(), facts=[S("l1", card=card)]),
        est(six(), agreed=False),
    ]
    for e in cases:
        w = words(e)
        assert w["text"].count(": ") == 1, w  # a short answer, then its basis
        assert w["text"].endswith(".") and w["text"][0].isupper()
        assert w["basis"] and w["short"]
        assert not _DATE_RX.search(w["text"]), w
        told = W.estimate_told(e)
        assert not _DATE_RX.search(told)


def test_the_tell_draft_carries_it_in_the_persons_own_voice():
    card = {"id": "c1", "at": NOW - D, "hash": "", "kind": "ask", "text": ""}
    e = est(six(), facts=[S("l1", card=card)])
    told = W.estimate_told(e)
    assert told == (
        "My estimate is about 6 days once I answer what is waiting on me: "
        "2 of 6 parts are done after 3 days of work."
    )
    draft = W.tell_draft(
        "Sam Field", "Invoice export", [], [], (2, 6, False), "Point 3", True, when=told
    )
    assert told in draft
    assert "Next:" not in draft  # the estimate takes the last sentence
    assert W.estimate_told(est([st(i + 1, "true", NOW - D) for i in range(6)])) == ""
    assert (
        W.estimate_told(est(six(met=0)))
        == "I can't give a date yet: no part is done so far."
    )
