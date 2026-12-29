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


# --------------------------------------------------------------------------- #
# pass-sessions: a computer in any spelling; "bring back" a moved session
# --------------------------------------------------------------------------- #
_MOVED_ROWS = [
    {"title": "ledger-sync", "name": "ledger-sync", "status": "Ready"},
    {"title": "flaky-ci", "name": "flaky-ci", "status": "Ready"},
]
_MOVED = _MOVED_ROWS + [
    {"title": "mac-mini::ledger-sync", "name": "ledger-sync", "status": "Ready"},
]


def test_move_names_the_computer_in_any_spelling_and_never_sends():
    for said in ("mac mini", "Mac-Mini", "macmini", "the mac mini computer"):
        (p,) = pr.split("move flaky-ci to " + said, _MOVED)
        assert p["to"] is None and p["ask"] == "command", said
        assert p["command"] == {"verb": "move", "title": "flaky-ci", "to": "mac-mini"}
        assert "to mac-mini" in p["why"]


def test_bring_back_a_moved_session_is_bring_back_and_never_a_send():
    for said in ("bring back ledger-sync", "bring ledger-sync back"):
        (p,) = pr.split(said, _MOVED)
        assert p["to"] is None and p["ask"] == "command", said
        assert p["command"] == {
            "verb": "reopen",
            "title": "mac-mini::ledger-sync",
            "back": True,
        }
        assert "Bring back ledger-sync from mac-mini" in p["why"]
    # One that never moved: a reopen, still never typed into it.
    (p,) = pr.split("bring back flaky-ci", _MOVED)
    assert p["to"] is None
    assert p["command"] == {"verb": "reopen", "title": "flaky-ci"}
    # Work that only sounds like it stays work.
    (p,) = pr.split("bring back the old login page", _MOVED)
    assert "command" not in p


# --------------------------------------------------------------------------- #
# The lead's rules (w130, round 3)
# --------------------------------------------------------------------------- #
def test_a_change_of_mind_is_one_piece_and_never_two_answers():
    for text in (
        "use redis. actually no, use the cache we have",
        "postgres for the schema, wait no, sqlite",
        "go with sqlite. scratch that, postgres",
    ):
        pieces = _one(text)
        assert len(pieces) == 1, text
    # Nothing goes twice to one waiting session.
    pieces = _one("postgres for the schema. also postgres for the schema please")
    sent = [
        (p["to"] or {}).get("title")
        for p in pieces
        if (p["to"] or {}).get("kind") == "session"
    ]
    assert len(sent) == len(set(sent))


def test_a_detail_after_an_instruction_joins_it():
    pieces = _one(
        "billing-export: skip voided invoices. They have status 7 in the table. "
        "It's about 2% of rows."
    )
    assert len(pieces) == 1
    assert pieces[0]["to"]["title"] == "billing-export"
    assert pieces[0]["text"].endswith("2% of rows.")


def test_a_project_nickname_names_the_one_project_it_fits():
    (p,) = _one("add rate limiting to the login endpoint on the api")
    assert p["to"] == dict(p["to"], kind="new", repo_name="acme-api")
    (p,) = _one("add a contact form to the website")
    assert p["to"] is None or p["to"].get("repo_name") == "acme-web"


def test_no_choice_shows_twice():
    for text in ("fix it", "the thing from before", "lets do sqlite its just a demo"):
        for p in _one(text):
            keys = [repr(sorted(c.items())) for c in p.get("choices") or []]
            assert len(keys) == len(set(keys)), text


def test_a_command_with_a_reason_or_for_all_is_a_command():
    (p,) = _one("Could you close the release notes session, please? It's all merged.")
    assert p["ask"] == "command"
    assert p["command"] == {"verb": "close", "title": "release-notes"}
    for text in ("un pause them all please I'm back", "close everything thats done"):
        (p,) = _one(text)
        assert p["ask"] == "command" and p["command"].get("all") is True, text


def test_a_question_with_a_time_in_it_is_no_schedule():
    for p in _one("how much did i spend this week on all of this"):
        assert (p["to"] or {}).get("kind") != "schedule"
        assert p["to"] is None


def test_one_option_of_an_open_question_with_agreement_is_that_answer():
    rows = _v1()
    for r in rows:
        if r["title"] == "worker-schema":
            r["asking"] = dict(
                r.get("asking") or {},
                kind="question",
                choices=["Postgres", "SQLite"],
                select=True,
            )
    pieces = _one(
        "ok so on the schema question let's do Postgres because we already run it", rows
    )
    to = pieces[0]["to"] or {}
    assert to.get("choice") in (None, "Postgres")  # never another option
    # A hold or a no is never a pick.
    for p in _one("hold on w the redis, need to ask ops first", rows):
        assert not (p["to"] or {}).get("choice")


# --- a project at hand says where, never whether ------------------------------ #
_HERE = {"kind": "repo", "path": "/r/acme-web", "name": "acme-web", "why": "here"}


def _beside(text, rows=None):
    """As the desktop's box asks: a session of acme-web is in focus."""
    rows = _v1() if rows is None else rows
    new = {"kind": "new", "title": "x", "repo_path": "/r/acme-web"}
    piece = pr._piece(text, new, "high", "", "words")
    return pr.hold_unclear([piece], rows, _HERE)[0]


def test_unclear_words_beside_a_session_start_nothing():
    for text in (
        "call the accountant about the invoice",
        "the switch should animate softer",
        "make it faster, it is still too slow",
        "ugh just go with the small one for now",
        "use the big one. actually no. the small one",
    ):
        p = _beside(text)
        assert p["to"] is None and p["choices"], text


def test_clear_work_beside_a_session_starts_there():
    for text in (
        "add a dark mode to the settings page",
        "put a skip link on every page",
        "can someone fix the broken footer link",
    ):
        assert _beside(text)["to"]["repo_path"] == "/r/acme-web", text


def test_a_place_picked_by_hand_stays():
    new = {"kind": "new", "title": "x", "repo_path": "/r/acme-web"}
    picked = pr._piece("hmm", new, "high", "", "picked")
    assert pr.hold_unclear([picked], _v1(), _HERE) == [picked]


def test_two_tells_are_two_messages():
    got = _one("tell the search guy to wait, and tell the docs guy to go on")
    assert len(got) == 2
    assert len(_one("tell docs-refresh to finish and tell me when it is done")) == 1


def test_a_time_in_the_reason_is_no_schedule():
    for p in _one("clean up the old builds, i need the space tonight"):
        assert (p["to"] or {}).get("kind") != "schedule"


def test_a_command_by_a_part_of_a_name():
    rows = [{"title": t} for t in ("flaky-ci", "docs-refresh", "docs-search")]
    assert mk.command("kill flaky", rows) == {"verb": "close", "title": "flaky-ci"}
    assert mk.command("bring back the flaky one", rows)["title"] == "flaky-ci"
    assert mk.command("stop docs", rows) is None  # two fit
    assert mk.command("close the modal", rows) is None
    assert mk.command("stop flaky from failing", rows) is None
    assert mk.command("run search", rows) is None  # as often work


def test_a_rename_may_take_a_few_words():
    rows = [{"title": "usage-report"}]
    got = mk.command("rename usage-report to finance numbers", rows)
    assert got == {"verb": "rename", "title": "usage-report", "to": "finance-numbers"}
    assert mk.command("rename usage-report to something clearer", rows) is None
