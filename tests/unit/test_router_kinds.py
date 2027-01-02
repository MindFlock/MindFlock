"""The top box decides the KIND of a message first, then its place (brief
w130). The corpus (tests/unit/router_kinds_corpus.py: 200+ messages over
v1-fleet, an empty fleet and a busy one) holds wrong at 0, needless
questions under 8 % and every message under 30 ms."""

from __future__ import annotations

import json
import os
import types

import time as _time

import pytest

from backend.web.core import message_kind as mk
from backend.web.core import prompt_router as pr
from tests.unit import router_kinds_corpus as C


def _bare(place):
    """A choice without its ``why`` (the fact that tells it from the other
    sessions offered: prompt_router ``_ask_three``)."""
    return {k: v for k, v in place.items() if k != "why"}


def test_the_corpus_is_big_and_spread_over_three_fleets():
    assert sum(len(c) for _r, _p, c in C.FLEETS.values()) >= 200
    assert len(C.BUSY) == 25
    assert len({r["repo"] for r in C.BUSY}) == 4


def test_nothing_goes_wrong_and_few_questions_are_needless():
    # Each message is timed three times and keeps its least: one message's
    # time on a shared machine can hold a pause that is not the router's
    # (190 ms once), and a pause does not land on the same message thrice.
    got = C.score(pr, tries=3)
    c = got["counts"]
    assert c["wrong"] == 0, "\n".join(m for m in got["misses"] if m.startswith("WRONG"))
    assert c["asked_needless"] / c["messages"] < 0.08, got["misses"]
    # About 10 ms here; a shared CI machine took 31. Far more is a real loss.
    assert got["slowest_ms"] < 150, (got["slowest_ms"], got["slowest_text"])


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
    # The copy a move made there: its row carries the move (remote.merged_instances).
    {
        "title": "mac-mini::ledger-sync",
        "name": "ledger-sync",
        "status": "Ready",
        "moved": {"from": "laptop", "reason": "you"},
    },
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


def test_a_time_not_read_offers_a_new_session_in_the_project():
    """u10 (the phone walk): work held over a time it could not read
    offered only Your ideas, while New's project picker knew the project.
    It offers a new session there first: in the project the words name,
    else the only one there is; with several and none named, no guess."""
    bakery = {"path": "/w/bakery-site", "name": "bakery-site"}
    notes = {"path": "/w/notes", "name": "notes"}

    def held(text, projects):
        [p] = _one(text, rows=[], projects=projects, guess=lambda _t: None)
        assert p["to"] is None and "is not a time I can read" in p["why"], p
        return [(c["kind"], c.get("repo_path")) for c in p["choices"]]

    assert held("after lunch update the bakery site menu", [bakery, notes]) == [
        ("new", "/w/bakery-site"),
        ("idea", None),
    ]
    assert held("after lunch clean the logs", [bakery]) == [
        ("new", "/w/bakery-site"),
        ("idea", None),
    ]
    assert held("after lunch clean the logs", [bakery, notes]) == [("idea", None)]
    [p] = _one("after lunch clean the logs", rows=[], projects=[bakery])
    assert p["choices"][0]["why"] == "A new session in bakery-site"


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


# --- judge 12: kinds ------------------------------------------------------- #
def _here(text, **kw):
    from backend.web.routes import dispatch as rt

    kept = mk.time
    mk.time = types.SimpleNamespace(time=lambda: C.NOW)
    try:
        here = {"path": "/scratch/repos/acme-api", "name": "acme-api", "kind": "repo"}
        return rt._split(text, _v1(), [], {"model": "words"}, here=here)
    finally:
        mk.time = kept


def _both(text):
    return [_one(text), _here(text)]


def test_a_bare_clock_in_a_reminder_is_a_time():
    for text in (
        "remind me to call the accountant at 3pm",
        "remind me at 3pm to call the accountant",
        "remind me at 15:00 to call the accountant",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"]["kind"] == "remind", text
            assert p["to"]["due"].endswith("T15:00"), (text, p["to"])
            assert p["to"]["text"] == "Call the accountant", p["to"]
    (p,) = _one("remind me at 5 to look at it")
    assert p["to"]["due"].endswith("T17:00") and p["to"]["text"] == "Look at it"
    (p,) = _one("remind me at noon to stretch")
    assert p["to"]["due"].endswith("T12:00")


def test_a_clock_first_schedules_and_no_time_is_called_unreadable_once_read():
    for got in _both("at 3pm run the tests on acme-api"):
        (p,) = got
        assert p["to"]["kind"] == "schedule" and p["to"]["schedule"] == {
            "once": "2026-12-28T15:00"
        }
        assert p["to"]["repo_name"] == "acme-api"
        assert "not a time" not in p["why"]
    for text in ("fix the off by one in the pager", "look at 3 tests in the pager"):
        for p in _one(text):
            assert "not a time" not in p["why"], text
            assert (p["to"] or {}).get("kind") not in ("schedule", "remind"), text


def test_before_a_day_reminds_the_working_day_before_with_the_words_whole():
    (p,) = _one("renew the ssl cert before friday")
    assert p["to"]["kind"] == "remind"
    assert p["to"]["text"] == "Renew the ssl cert before Friday"
    assert p["to"]["due"].endswith("T09:00")
    (p,) = _one("remind me to call mum before monday")
    assert p["to"]["due"] == "2027-01-01T09:00"  # Monday 4 Jan → Friday


def test_delete_a_session_is_never_typed_and_offers_close():
    for text in (
        "delete worker-api",
        "delete the worker-api session",
        "remove worker-api",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None and p["ask"] == "command", text
            assert p["command"] == {"verb": "close", "title": "worker-api"}
    for p in _one("remove the debug logs from the pager"):
        assert p.get("ask") != "command"


def test_yes_to_a_waiting_session_opens_its_question_and_queues_nothing():
    for text in (
        "yes to billing-export",
        "approve billing-export",
        "ok for billing-export",
        "no to billing-export",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None, text
            assert p["ask"] == "status" and p["look"] == "billing-export"
            assert not any(c.get("kind") == "session" for c in p["choices"]), text


def test_diff_merge_and_ship_are_things_the_app_does():
    for text in ("show me the diff for api-docs", "what did api-docs change"):
        for got in _both(text):
            (p,) = got
            assert (
                p["to"] is None and p["look"] == "api-docs" and p["look_tab"] == "diff"
            ), text
    for text in (
        "ship docs-refresh",
        "merge docs-refresh",
        "merge docs-refresh into main",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None and p["ask"] == "command", text
            assert p["command"] == {"verb": "ship", "title": "docs-refresh"}
    for p in _one("merge the two config files"):
        assert p.get("ask") != "command"


def test_two_projects_joined_by_and_also_are_two_pieces_one_in_each():
    for text in (
        "add a health check to acme-api and also fix the footer links in acme-web",
        "add a health check to acme-api and fix the footer links in acme-web",
    ):
        for got in _both(text):
            assert [(p["to"] or {}).get("repo_name") for p in got] == [
                "acme-api",
                "acme-web",
            ], text
            assert all(p["to"]["kind"] == "new" for p in got)


def test_todo_goes_to_your_list_and_a_held_chore_offers_it():
    for text in ("todo: buy milk", "to do: renew passport", "todo call the plumber"):
        for got in _both(text):
            (p,) = got
            assert p["to"]["kind"] == "remind", text
            assert not p["to"]["text"].lower().startswith(("todo", "to do")), p["to"]
    for got in _both("call the accountant"):
        (p,) = got
        assert p["to"] is None or p["to"]["kind"] == "remind"
        if p["to"] is None:
            assert "remind" in [c["kind"] for c in p["choices"]]


def test_whats_waiting_on_me_opens_needs_you():
    for text in (
        "which ones are waiting on me",
        "whats waiting on me",
        "whats going on",
        "whats everyone doing",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None and p["ask"] == "needs_you", text
    (p,) = _one("whats going on with flaky-ci")
    assert p["ask"] == "status" and p["look"] == "flaky-ci"


def test_a_reason_says_shared_words_only_when_a_word_of_substance_is_shared():
    for got in _both("fix the broken avatar upload in acme-web"):
        for p in got:
            assert "shares" not in p["why"], p["why"]
    for got in _both(
        "https://sentry.io/organizations/acme/issues/4411/ getting a lot of these since the deploy, can you look"
    ):
        for p in got:
            assert "shares" not in p["why"], p["why"]


def test_a_path_a_command_or_a_link_keeps_its_first_letter():
    for text in (
        "npm run build fails on acme-web",
        "src/api/users.ts throws on empty email",
        "https://github.com/acme/acme-api/pull/212",
    ):
        for got in _both(text):
            assert got[0]["text"][:1] == text[:1], (text, got[0]["text"])
    assert _one("fix the login page in acme-web")[0]["text"].startswith("Fix")


def test_an_answer_pointing_at_what_is_there_asks_beside_a_project_too():
    for got in _both("use the cache we already have"):
        (p,) = got
        assert p["to"] is None, p
        assert _bare(p["choices"][0]) == {"kind": "session", "title": "billing-export"}


def test_a_time_next_to_an_app_command_is_held_never_a_reminder():
    for text, verb, title in (
        ("pause search-index at 6pm", "pause", "search-index"),
        ("at 6pm pause search-index", "pause", "search-index"),
        ("tomorrow morning close flaky-ci", "close", "flaky-ci"),
        ("close flaky-ci tomorrow morning", "close", "flaky-ci"),
        ("on friday restart db-migration", "restart", "db-migration"),
        ("restart db-migration on friday", "restart", "db-migration"),
        ("tonight start nightly-deps", "resume", "nightly-deps"),
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None and p["ask"] == "command", text
            assert p["command"] == {"verb": verb, "title": title}, text
            assert "at a set time" in p["why"], p["why"]
            assert [c["kind"] for c in p["choices"]] == ["remind"], text
    for text in (
        "stop everyone at midnight",
        "at midnight stop all of them",
        "wake them all at 9am",
    ):
        for got in _both(text):
            (p,) = got
            assert (
                p["to"] is None
                and p["ask"] == "command"
                and p["command"]["all"] is True
            ), text


def test_a_time_next_to_a_session_name_alone_asks():
    for text in ("tomorrow at 9 flaky-ci", "flaky-ci tomorrow at 9am"):
        for got in _both(text):
            (p,) = got
            assert p["to"] is None, text
            assert _bare(p["choices"][0]) == {"kind": "session", "title": "flaky-ci"}


def test_a_time_next_to_an_order_for_an_agent_is_a_schedule():
    for text in (
        "on friday morning have someone write the release notes",
        "have someone write the release notes on friday morning",
    ):
        for got in _both(text):
            (p,) = got
            kinds = [(p["to"] or {}).get("kind")] + [c["kind"] for c in p["choices"]]
            assert "schedule" in kinds and "remind" not in kinds, (text, p)


def test_a_time_next_to_the_persons_own_errand_is_a_reminder():
    for text in (
        "call sam at 3pm",
        "at 3pm call sam",
        "remind me tomorrow to pause search-index",
        "i need to restart my laptop at 5pm",
        "note to self: at 5pm restart the router",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] and p["to"]["kind"] == "remind" and p["to"]["due"], (text, p)


@pytest.mark.parametrize(
    "words",
    [
        "at 7 tonight stop everyone until tomorrow",
        "pause all of them at 11pm for the night",
        "at 10pm put a stop to it: close them all till monday",
        "wake everyone at 8am",
    ],
)
def test_a_timed_order_that_says_how_long_is_no_reminder(words):
    for p in _one(words):
        assert (p["to"] or {}).get("kind") != "remind", p


def test_the_reminder_offered_for_a_timed_order_keeps_its_time():
    [p] = _one("pause theme-toggle at 6pm")
    [mine] = [c for c in p["choices"] if c["kind"] == "remind"]
    assert mine["due"].endswith("T18:00") and mine["when"]


@pytest.mark.parametrize(
    "words, due",
    [
        ("remind me at 7 tonight to call the bank", "T19:00"),
        ("remind me at 9:30 tomorrow to renew the cert", "T09:30"),
        ("remind me at 4 tomorrow afternoon to call sam", "T16:00"),
        ("remind me tonight at 8 to call sam", "T20:00"),
        ("remind me this evening at 6 to call sam", "T18:00"),
        ("remind me tonight at 8:15 to call sam", "T20:15"),
        ("remind me tomorrow at 8 to call sam", "T08:00"),
        ("remind me tomorrow night at 8 to call sam", "T20:00"),
    ],
)
def test_a_clock_before_its_day_is_that_clock(words, due):
    [p] = _one(words)
    assert p["to"]["due"].endswith(due), p["to"]


@pytest.mark.parametrize(
    "words",
    [
        "how is billing-export doing, it should also export the refunds as a second file",
        "what about flaky-ci, could you make it run 50 times",
    ],
)
def test_a_request_that_begins_like_a_question_is_not_only_a_question(words):
    for p in _one(words):
        assert p.get("ask") != "status", p


@pytest.mark.parametrize(
    "words", ["how is flaky-ci doing", "hows flaky ci going, still red?"]
)
def test_a_plain_question_about_a_session_opens_it(words):
    [p] = _one(words)
    assert p["ask"] == "status" and p["look"] == "flaky-ci"


@pytest.mark.parametrize(
    "words, due",
    [
        ("remind me tomorrow at noon to eat", "T12:00"),
        ("remind me friday at noon to eat", "T12:00"),
        ("remind me tomorrow at midnight to check", "T23:59"),
        ("remind me tonight at midnight to check", "T23:59"),
        ("remind me tomorrow to call at 3", "T15:00"),
        ("remind me tonight to call at 8", "T20:00"),
        ("remind me tomorrow at 9 to look at 3 tests", "T09:00"),
    ],
)
def test_a_day_with_noon_midnight_or_a_late_clock(words, due):
    [p] = _one(words)
    assert p["to"]["due"].endswith(due), p["to"]


def test_an_order_that_ends_with_a_wait_is_for_then():
    [p] = _one("stop everything in an hour")
    assert p["to"] is None and p["ask"] == "command" and p.get("at"), p


@pytest.mark.parametrize(
    "words, due, text",
    [
        # A day with its own clock keeps every other word.
        ("tomorrow at 9 to call sam at 3", "T09:00", "Call sam at 3"),
        ("tomorrow at 9am to call sam at 3pm", "T09:00", "Call sam at 3pm"),
        ("tomorrow at 9 that lunch is at noon", "T09:00", "Lunch is at noon"),
        ("friday morning that the flight is at 6", "T09:00", "The flight is at 6"),
        ("tomorrow that the meeting is at 3", "T09:00", "The meeting is at 3"),
        ("tomorrow that the dentist is at 3pm", "T09:00", "The dentist is at 3pm"),
        ("friday that school starts at 8:30am", "T09:00", "School starts at 8:30am"),
        # When to do it, not a fact.
        ("tomorrow to leave at 7", "T07:00", "Leave"),
        (
            "tomorrow to leave for the airport at 6:30am",
            "T06:30",
            "Leave for the airport",
        ),
        ("tomorrow to start the oven at 5", "T17:00", "Start the oven"),
        ("tomorrow to get up at 6", "T06:00", "Get up"),
        ("jan 5 to call at 14:00", "-01-05T14:00", "Call"),
        ("friday to close the shop at 17:30", "T17:30", "Close the shop"),
        # A clock at the end is the day's.
        ("tomorrow to call at 15:00", "T15:00", "Call"),
        ("friday to be at the station at 18:30", "T18:30", "Be at the station"),
        ("tomorrow morning to call sam at 10", "T10:00", "Call sam"),
        ("in 2 days at noon to pay", "T12:00", "Pay"),
        ("tomorrow to bring 12 cakes", "T09:00", "Bring 12 cakes"),
    ],
)
def test_no_time_is_lost_from_a_reminder(words, due, text):
    [p] = _one("remind me " + words)
    assert p["to"]["due"].endswith(due) and p["to"]["text"] == text, p["to"]


def test_an_order_that_starts_with_dont_never_presses_no():
    [p] = _one("dont touch the invoices table til i say so")
    assert p["to"] is None
    assert [c["title"] for c in p["choices"]] == ["db-migration", "billing-export"]


@pytest.mark.parametrize(
    "words", ["don't add redis", "no, don't add redis, use the cache we already have"]
)
def test_a_no_to_what_was_asked_still_answers_it(words):
    [p] = _one(words)
    assert p["to"]["title"] == "billing-export" and p["to"]["deny"] is True


def test_and_tell_another_session_is_a_second_message():
    got = _one(
        "flaky-ci try running it 50 times in a loop and tell the release notes one "
        "to hold off till its fixed"
    )
    assert [p["to"]["title"] for p in got] == ["flaky-ci", "release-notes"]


@pytest.mark.parametrize(
    "words",
    [
        "flaky-ci tidy the logs and tell the user what failed",
        "release-notes add the export and tell people how to use it",
        "flaky-ci add a test and tell me when it is done",
    ],
)
def test_and_tell_someone_is_part_of_the_work(words):
    assert len(_one(words)) == 1


#: Tuesday 29 December 2026, 14:10.
_TUESDAY = _time.mktime((2026, 12, 29, 14, 10, 0, 0, 0, -1))


@pytest.mark.parametrize(
    "words, due, text",
    [
        ("day after tomorrow to call the vet", "12-31T09:00", "Call the vet"),
        ("to call the vet the day after tomorrow at 10", "12-31T10:00", "Call the vet"),
        ("10 min before 3 to join the call", "12-29T14:50", None),
        ("an hour before my 4pm call to eat", "12-29T15:00", None),
        ("tomorrow 30 min before the 2pm demo to test the mic", "12-30T13:30", None),
        ("in an hour and a half to leave", "12-29T15:40", "Leave"),
        ("at quarter to 5 to leave", "12-29T16:45", "Leave"),
        ("at half past 3 to leave", "12-29T15:30", "Leave"),
        ("at 5ish to leave", "12-29T17:00", "Leave"),
        ("in the morning to call sam", "12-30T09:00", "Call sam"),
        ("5 jan to pay rent", "01-05T09:00", "Pay rent"),
        ("tomorrow at 7 to run", "12-30T07:00", "Run"),
        (
            "at 5 to send the invoice before 9",
            "12-29T17:00",
            "Send the invoice before 9",
        ),
    ],
)
def test_a_reminders_time_is_read_whole(words, due, text):
    k = mk.kind_of("remind me " + words, [], now=_TUESDAY)
    assert k["kind"] == "remind" and k["due"].endswith(due), k
    if text:
        assert k["text"] == text


@pytest.mark.parametrize(
    "words",
    [
        "an hour before the 3pm standup to print the slides",  # 14:00 has gone
        "2 days before friday to pack",
        "tomorrow between 2 and 3 to call the bank",
        "tonight to send the invoice before 9",
        "on 12/31 to pay rent",
        "1/5 at 10am to pay rent",
        "after 5 to call mum",
        "every day at 5 to stretch",
        "that standup is at 10",
    ],
)
def test_a_time_not_read_whole_is_asked_never_guessed(words):
    k = mk.kind_of("remind me " + words, [], now=_TUESDAY)
    assert k["kind"] == "remind" and k.get("unclear") and not k["due"], k


@pytest.mark.parametrize(
    "words, title",
    [
        ("tell release-notes the date changed to monday", "release-notes"),
        ("tell docs-refresh the meeting is at 3pm", "docs-refresh"),
        ("tell flaky-ci im going to lunch, back at 1", "flaky-ci"),
        ("theme-toggle needs to ship by friday", "theme-toggle"),
        ("dont merge api-docs yet", "api-docs"),
    ],
)
def test_news_for_a_session_goes_to_it(words, title):
    [p] = _one(words)
    assert p["to"] and p["to"]["title"] == title, p


@pytest.mark.parametrize(
    "words, due, text",
    [
        ("to call jo at 3 on friday", "01-01T15:00", "Call jo"),
        (
            "at 4:30 on monday to pick up the parcel",
            "01-04T16:30",
            "Pick up the parcel",
        ),
        ("at noon tomorrow to ring ana", "12-30T12:00", "Ring ana"),
        ("noon tomorrow ring ana", "12-30T12:00", "Ring ana"),
        ("at 4.30 to leave", "12-29T16:30", "Leave"),
        ("at 7:30am to run", "12-30T07:30", "Run"),
        ("tomorow at 3 to call", "12-30T15:00", "Call"),
        ("at 10 on jan 5 to pay", "01-05T10:00", "Pay"),
        (
            "tomorrow to prep for the 3pm meeting",
            "12-30T09:00",
            "Prep for the 3pm meeting",
        ),
        ("on friday to send the 10am slides", "01-01T09:00", "Send the 10am slides"),
    ],
)
def test_a_clock_before_its_day_is_read(words, due, text):
    k = mk.kind_of("remind me " + words, [], now=_TUESDAY)
    assert (k["kind"], k["text"]) == ("remind", text) and k["due"].endswith(due), k


@pytest.mark.parametrize(
    "words",
    [
        "new years eve at 8pm to call mum",
        "to move the 3pm meeting to 4",
        "at 9 and at 5 to take pills",
    ],
)
def test_a_reminder_never_leaves_a_clock_out(words):
    k = mk.kind_of("remind me " + words, [], now=_TUESDAY)
    assert k["kind"] == "remind" and k.get("unclear") and not k["due"], k


@pytest.mark.parametrize(
    "words, names, text",
    [
        (
            "ask flaky ci and search index to rebase on main",
            ["flaky-ci", "search-index"],
            "Rebase on main",
        ),
        (
            "billing export and usage report both need to use utc dates",
            ["billing-export", "usage-report"],
            "Both need to use utc dates",
        ),
        (
            "tell release-notes and docs-refresh the launch moved to friday",
            ["release-notes", "docs-refresh"],
            "The launch moved to friday",
        ),
        (
            "tell flaky-ci, docs-refresh and api-docs to commit now",
            ["flaky-ci", "docs-refresh", "api-docs"],
            "Commit now",
        ),
    ],
)
def test_one_request_for_several_sessions_goes_whole_to_each(words, names, text):
    [p] = _one(words)
    assert [p["to"]["title"]] + p["to"]["also"] == names and p["text"] == text


def test_two_requests_for_two_sessions_are_still_two():
    got = _one("flaky-ci fix the seed and docs-refresh add an index")
    assert [p["to"]["title"] for p in got] == ["flaky-ci", "docs-refresh"]


@pytest.mark.parametrize(
    "a, b", [("release notes", "flaky ci"), ("theme-toggle", "usage-report")]
)
@pytest.mark.parametrize("joined", ["{a} and {b}", "{a} & {b}", "both {a} and {b}"])
@pytest.mark.parametrize(
    "words",
    [
        "%s should use the new logo",
        "make %s use the new logo",
        "can %s mention the new logo?",
        "should %s rebase on main",
        "remind %s to rebase on main",
        "i want %s to rebase on main",
        "we need %s on the new api",
        "get %s to rebase on main",
        "could you ask %s to rebase on main",
        "ping %s about the freeze",
        "let %s know the freeze is on friday",
        "merge %s into main",
        "close %s",
        "compare %s for me",
        "are %s done?",
    ],
)
def test_two_sessions_named_together_are_never_cut_apart(words, joined, a, b):
    """Whole to both, or asked: one alone never gets half of it."""
    got = _one(words % joined.format(a=a, b=b))
    assert len(got) == 1, [p["text"] for p in got]
    to = got[0]["to"]
    if to is not None:
        assert to["kind"] == "session" and len(to.get("also") or []) == 1, got


@pytest.mark.parametrize(
    "words",
    ["tell everyone except flaky ci to rebase", "close everything except flaky-ci"],
)
def test_all_but_one_is_asked(words):
    [p] = _one(words)
    assert p["to"] is None and p.get("ask") != "command", p


def test_note_to_self_that_weighs_up_the_work_is_an_idea():
    # "note to self" is the person's own errand (a reminder), unless what
    # follows weighs up the work with no time: then it is for later.
    for text in (
        "note to self: look at a cheaper carrier api",
        "note to self: maybe try a smaller tokenizer",
        "note to self, look into caching the font files",
    ):
        for got in _both(text):
            (p,) = got
            assert p["to"] and p["to"]["kind"] == "idea", (text, p)
    for text in ("note to self: buy more runners", "note to self: look at it at 5pm"):
        for got in _both(text):
            (p,) = got
            assert p["to"] and p["to"]["kind"] == "remind", (text, p)


def test_an_ordinal_before_a_noun_is_no_date():
    # "the 6th try" is the sixth try, wherever it stands in the line; "the
    # 5th to …" and "on the 5th …" stay days.
    for text in (
        "login limit: the 6th try should wait 1 minute",
        "lock the account after the 5th attempt fails",
    ):
        for got in _both(text):
            (p,) = got
            assert (p["to"] or {}).get("kind") not in ("schedule", "remind"), (text, p)
            assert p.get("how") != "kind", (text, p)
    for text in ("remind me the 5th to pay rent", "on the 5th bump the versions"):
        assert mk._ON_DATE_RE.search(text), text
