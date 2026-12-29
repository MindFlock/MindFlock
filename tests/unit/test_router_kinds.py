"""The top box decides the KIND of a message first, then its place (brief
w130). The corpus (tests/unit/router_kinds_corpus.py: 200+ messages over
v1-fleet, an empty fleet and a busy one) holds wrong at 0, needless
questions under 8 % and every message under 30 ms."""

from __future__ import annotations

import json
import os
import types

from backend.web.core import message_kind as mk
from backend.web.core import prompt_router as pr
from tests.unit import router_kinds_corpus as C


def test_the_corpus_is_big_and_spread_over_three_fleets():
    assert sum(len(c) for _r, _p, c in C.FLEETS.values()) >= 200
    assert len(C.BUSY) == 25
    assert len({r["repo"] for r in C.BUSY}) == 4


def test_nothing_goes_wrong_and_few_questions_are_needless():
    got = C.score(pr)
    c = got["counts"]
    assert c["wrong"] == 0, "\n".join(m for m in got["misses"] if m.startswith("WRONG"))
    assert c["asked_needless"] / c["messages"] < 0.08, got["misses"]
    assert got["slowest_ms"] < 30, got["slowest_ms"]


def _v1():
    with open(
        os.path.join(os.path.dirname(__file__), "fixtures", "v1_fleet_instances.json")
    ) as f:
        return json.load(f)


def _one(text, rows=None, now=C.NOW, **kw):
    kept = mk.time
    mk.time = types.SimpleNamespace(time=lambda: now)
    try:
        kw.setdefault("projects", C.V1_PROJECTS)
        kw.setdefault("guess", C._guess_for(C.V1_PROJECTS))
        return pr.split(
            text, _v1() if rows is None else rows, settings={"model": "words"}, **kw
        )
    finally:
        mk.time = kept


def test_a_question_about_the_app_leads_with_ask_and_starts_nothing():
    [p] = _one("how do i connect github?")
    assert p["to"] is None and p["ask"] == "help"


def test_a_question_about_a_session_opens_its_state_never_the_docs():
    [p] = _one("whats the status of theme toggle")
    assert p["to"] is None and p["ask"] == "status" and p["look"] == "theme-toggle"


def test_remind_me_is_the_persons_list_with_its_date():
    [p] = _one("tomorrow 9am remind me to review the db migration")
    assert p["to"] == {
        "kind": "remind",
        "text": "Review the db migration",
        "due": "2026-12-29T09:00",
        "when": "Once tomorrow at 9:00",
    }


def test_time_words_schedule_on_the_right_day_never_now():
    [p] = _one("acme-api: friday at 3pm rotate the staging keys")
    assert p["to"]["kind"] == "schedule"
    assert p["to"]["schedule"] == {"once": "2027-01-01T15:00"}
    [p] = _one("in acme-web, upgrade react to 19 next week")
    assert p["to"]["schedule"] == {"once": "2027-01-04T09:00"}
    assert "Mon 4 Jan at 9:00" in p["to"]["when"]
    [p] = _one("sometime next month redo the docs")
    assert p["to"] is None


def test_later_without_a_colon_is_an_idea():
    [p] = _one("for later look into moving ci to arm runners")
    assert p["to"] == {"kind": "idea"}


def test_a_named_session_beats_shared_task_words():
    [p] = _one("nightly deps: skip the major versions")
    assert p["to"]["title"] == "nightly-deps"
    [p] = _one("wroker-schema go with sqlite")
    assert p["to"]["title"] == "worker-schema"


def test_a_command_is_never_typed_into_an_agent():
    [p] = _one("db migration agent closed? restart it")
    assert p["to"] is None and p["ask"] == "command"
    assert p["command"] == {"verb": "restart", "title": "db-migration"}


def test_a_url_belongs_to_its_question_and_starts_nothing():
    pieces = _one("where does acme-web run? https://staging.acme.test")
    assert len(pieces) == 1 and pieces[0]["to"] is None
    [p] = _one("https://staging.acme.test")
    assert p["to"] is None


def test_an_ok_with_one_command_waiting_offers_that_session_first():
    [p] = _one("sure, run it")
    assert p["to"] is None
    assert p["choices"][0]["title"] == "billing-export"


def test_two_things_lose_no_half():
    [p] = _one("write tests for the csv export and the api docs examples")
    assert p["to"] is None
    assert (
        p["text"].lower() == "write tests for the csv export and the api docs examples"
    )
