"""Dispatch, round two (wave 1.28 "right session"): fewer questions, never a
wrong send.

* a sure match to a session mid-turn goes there and waits on its queue for
  the end of the turn, and says so ("Ask before sending to a session that
  is working" still asks);
* a reply that answers what exactly one waiting session asks goes to it as
  that answer (a menu's option is picked); a yes to a permission, a command
  or a plan is never given; a new instruction for a session that waits on
  you waits behind its question;
* a word only one session in the fleet has is a strong sign, unless the
  words open new work;
* a generic word of a session's title ("refresh") is a weak one.

No model, agent, tmux or real queue: every door is faked.
"""

from __future__ import annotations

import asyncio

from starlette.requests import Request

import pytest

from backend.web.core import prompt_router as pr

from . import dispatch_corpus as dc

WORDS = {"model": "words"}


def _bare(place):
    """A choice without its ``why`` (the fact that tells it from the other
    sessions offered: prompt_router ``_ask_three``)."""
    return {k: v for k, v in place.items() if k != "why"}


def _one(text, rows=None, settings=WORDS):
    [p] = pr.split(
        text, rows if rows is not None else dc.rows_for(pr), settings=settings
    )
    return p


def _req():
    return Request({"type": "http", "headers": [], "state": {}, "app": None})


# --------------------------------------------------------------------------- #
# 1. mid-turn: it waits for the end of the turn
# --------------------------------------------------------------------------- #
def test_a_sure_match_to_a_working_session_waits_for_its_turn_and_says_so():
    # Two facts of its own work ("password", "reset" in its task line): it
    # goes, and waits for the end of the turn (w155: a person who says what
    # the work is is not asked).
    p = _one("the password reset email goes to spam")
    assert p["to"] == {"kind": "session", "title": "api-auth", "wait": "turn"}
    assert p["why"].endswith("api-auth is working; it gets this next.")
    assert "password reset" in p["why"]
    p = _one("the dashboard cards look squished on my ipad")
    assert p["to"] == {"kind": "session", "title": "worker-ui", "wait": "turn"}
    # One shared word alone asks (w130): api-auth first, and picked it waits
    # for the end of its turn.
    p = _one("can you also do reset links that work only once")
    assert p["to"] is None
    assert _bare(p["choices"][0]) == {
        "kind": "session",
        "title": "api-auth",
        "wait": "turn",
    }
    assert p["why"].startswith("api-auth is working; it gets this next.")


def test_ask_before_sending_to_a_working_session_still_asks():
    p = _one(
        "the password reset email goes to spam",
        settings={"model": "words", "ask_if_working": True},
    )
    assert p["to"] is None
    assert "api-auth" in p["why"]
    assert p["choices"][0]["title"] == "api-auth"


def test_a_weak_match_to_a_working_session_is_still_asked():
    # One word two sessions have ("dashboard"): no sure match, no send.
    p = _one("the dashboard is slow")
    assert p["to"] is None


# --------------------------------------------------------------------------- #
# 2. waiting on you: an answer goes as the answer, an instruction waits
# --------------------------------------------------------------------------- #
def test_a_menu_option_goes_to_the_one_session_that_offers_it_as_the_pick():
    p = _one("postgres")
    assert p["to"] == {
        "kind": "session",
        "title": "worker-schema",
        "answer": True,
        "choice": "Postgres",
    }
    assert p["why"] == (
        "worker-schema asked “Which database should the dashboard stats use?”; "
        "this goes to it as your answer."
    )
    assert _one("lets go with sqlite")["to"]["choice"] == "SQLite"


def test_words_two_waiting_sessions_offer_are_held_never_guessed():
    # The one wrong send of the lead's 32: it made a new session.
    p = _one("yes go ahead with redis")
    assert p["to"] is None
    assert p["why"] == "billing-export and worker-schema both asked about “redis”."
    assert {c.get("title") for c in p["choices"]} == {"billing-export", "worker-schema"}


def test_a_yes_to_a_permission_or_a_plan_is_never_given():
    # Only billing-export's permission prompt offers "redis" once the menu
    # that also does is gone: held, never sent.
    rows = [r for r in dc.rows_for(pr) if r["title"] != "worker-schema"]
    p = _one("yes go ahead with redis", rows)
    assert p["to"] is None
    assert p["why"] == "billing-export is waiting for your OK; answer it there."
    rows = [
        r
        for r in dc.rows_for(pr)
        if r["title"] not in ("worker-schema", "billing-export")
    ]
    rows.append(
        dict(
            dc.FLEET[0],
            title="deploy-plan",
            task_headline="Plan the deploy",
            activity="asking",
            asking={"kind": "dialog", "text": "Approve the plan to deploy to staging?"},
        )
    )
    p = _one("yes staging", rows)
    assert p["to"] is None


def test_a_question_in_prose_gets_the_reply_as_its_answer():
    rows = dc.rows_for(pr) + [
        dict(
            dc.FLEET[0],
            title="tax-columns",
            task_headline="Add tax columns to the invoice view",
            activity="idle",
            asking={
                "kind": "question",
                "text": "Should I keep the totals column or drop it?",
            },
        )
    ]
    p = _one("yes keep the totals column", rows)
    assert p["to"] == {"kind": "session", "title": "tax-columns", "answer": True}
    assert "as your answer" in p["why"]


def test_a_menu_reply_that_names_no_option_is_held():
    rows = [dict(r) for r in dc.rows_for(pr)]
    for r in rows:
        if r["title"] == "worker-schema":
            r["asking"] = dict(r["asking"], choices=["Postgres", "SQLite"])
            r["last_turn"] = ""
    # Its question says "database", but no option is "database".
    p = _one("database", rows)
    assert p["to"] is None


def test_a_new_instruction_for_a_session_that_waits_on_you_waits_behind_its_question():
    p = _one("rate limiter should be 100 a minute not 60")
    # Its name and task ("rate", "limiter"): it goes (w155), and waits
    # behind the question; never typed into it.
    assert p["to"] == {
        "kind": "session",
        "title": "rate-limit-plan",
        "wait": "question",
    }
    assert p["why"].endswith(
        "rate-limit-plan is waiting on you; this waits behind its question."
    )


# --------------------------------------------------------------------------- #
# 3. a word only one session has
# --------------------------------------------------------------------------- #
def test_a_word_only_one_session_has_goes_there():
    # Shared words alone never send (w130): that session is the first
    # choice, one key away; a question about it opens it.
    for text, title in (
        ("receipts should go out for refunds too", "pdf-receipts"),
        ("usage numbers for october look wrong", "usage-report"),
        ("Make the reset tokens last 15 minutes.", "api-auth"),
    ):
        p = _one(text)
        assert p["to"] is None and p["choices"][0]["title"] == title, (text, p["why"])
    p = _one("did the migration finish?")
    assert p["ask"] == "status" and p["look"] == "db-migration"


def test_new_work_that_merely_mentions_a_word_does_not_go_there():
    for text, not_to in (
        ("write a blog post about the csv export", ("billing-export", "csv-polish")),
        ("make a slack notification when a payment fails", ("pdf-receipts",)),
        ("Make the login page remember the email address.", ("pdf-receipts",)),
        ("Write the usage alerts for the api", ("usage-report",)),
    ):
        p = _one(text)
        assert not (p["to"] and p["to"].get("title") in not_to), (text, p["to"])


# --------------------------------------------------------------------------- #
# 4. a generic word of a title
# --------------------------------------------------------------------------- #
def test_a_generic_word_of_a_title_is_weak():
    from backend.web.core import session_topics as st

    rows = dc.rows_for(pr)
    ranked = {
        f["row"]["title"]: f
        for f in st.rank("dark mode doesnt stick when i refresh", rows, now=0)
    }
    # "refresh" of docs-refresh's name says nothing about its work...
    assert ranked["docs-refresh"]["evidence"] == 0
    assert (
        max(ranked.values(), key=lambda f: f["score"])["row"]["title"] == "theme-toggle"
    )
    # ... and so docs-refresh, in focus, does not hold it back. One word
    # ("dark") is no sure hint on its own (wave 1.36), so no line either.
    assert (
        pr.elsewhere("dark mode doesnt stick when i refresh", "docs-refresh", rows)
        is None
    )
    # Said in the task itself, it tells.
    plan = next(r for r in rows if r["title"] == "rate-limit-plan")
    assert "plan" in st.doc_of(plan, 0)


# --------------------------------------------------------------------------- #
# Landing: queued, picked, never typed into a turn
# --------------------------------------------------------------------------- #
def _land(monkeypatch, tmp_path, piece, **fakes):
    from backend.web.routes import dispatch as rt

    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    calls = {"send": [], "queue": [], "answer": []}

    async def send(title, text, request):
        calls["send"].append((title, text))
        return 200, {"sent": True}

    async def queue(title, text):
        calls["queue"].append((title, text))
        return 200, {"queued": True, "id": "q7"}

    async def answer(title, choice, request):
        calls["answer"].append((title, choice))
        return fakes.get("answer_status", 200), fakes.get("answer_body", {"ok": True})

    monkeypatch.setattr(rt, "_send_session", send)
    monkeypatch.setattr(rt, "_queue_to", queue)
    monkeypatch.setattr(rt, "_answer_choice", answer)
    monkeypatch.setattr(rt, "_is_live", lambda title: True)
    monkeypatch.setattr(rt, "_queue_ids", lambda title: [])
    state, fields = asyncio.run(rt._land(piece, _req()))
    return state, fields, calls


def test_a_piece_for_a_working_session_lands_on_its_queue_not_its_box(
    monkeypatch, tmp_path
):
    piece = _one("the password reset email goes to spam")
    assert piece["to"]["title"] == "api-auth"  # sure: it goes there
    state, fields, calls = _land(monkeypatch, tmp_path, piece)
    assert calls["send"] == [] and calls["answer"] == []
    assert calls["queue"] == [("api-auth", piece["text"])]
    assert state == "queued"
    assert fields["result"]["queued"] == {"api-auth": "q7"}
    # Undo can still take it out.
    assert pr.undo_words(dict(piece, state="queued", result=fields["result"]))["can"]


def test_a_menu_answer_lands_as_the_pick_and_cannot_be_undone(monkeypatch, tmp_path):
    piece = _one("postgres")
    state, fields, calls = _land(monkeypatch, tmp_path, piece)
    assert calls["answer"] == [("worker-schema", "Postgres")]
    assert calls["send"] == [] and calls["queue"] == []
    assert state == "sent"
    assert fields["result"]["answered"] == ["worker-schema"]
    undo = pr.undo_words(dict(piece, state="sent", result=fields["result"]))
    assert not undo["can"]
    assert "took it as the answer to its question" in undo["words"]


def test_a_menu_that_changed_meanwhile_fails_and_presses_nothing_else(
    monkeypatch, tmp_path
):
    piece = _one("postgres")
    state, fields, calls = _land(
        monkeypatch,
        tmp_path,
        piece,
        answer_status=409,
        answer_body={"error": "worker-schema has no option “Postgres” now"},
    )
    assert state == "failed"
    assert "no option" in fields["error"]
    assert calls["send"] == [] and calls["queue"] == []


def test_answer_choice_picks_only_an_exact_option_on_a_one_question_menu(monkeypatch):
    from fastapi.responses import JSONResponse

    from backend.web import server
    from backend.web.routes import router as rt

    shown = {
        "id": "d1",
        "kind": "select",
        "parsed": True,
        "question": "Which database?",
        "options": [
            {"key": "1", "label": "Postgres", "kind": "other"},
            {"key": "2", "label": "SQLite", "kind": "other", "keys": ["Down", "Enter"]},
        ],
    }
    pressed = []

    async def dialog(title, quiet=None):
        return JSONResponse(shown)

    async def answer(title, request, payload=None):
        pressed.append((title, payload))
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_dialog", dialog)
    monkeypatch.setattr(server, "instance_answer", answer)
    status, _ = asyncio.run(rt._answer_choice("worker-schema", "sqlite", _req()))
    assert status == 200
    assert pressed == [
        ("worker-schema", {"keys": ["Down", "Enter"], "dialog_id": "d1", "by": "user"})
    ]
    # A permission prompt, a many-pick menu or a missing option: nothing.
    for body in (
        dict(shown, kind="dialog"),
        dict(shown, multi=True),
        dict(shown, options=shown["options"][1:]),
    ):
        shown = body
        pressed.clear()
        status, got = asyncio.run(
            rt._answer_choice("worker-schema", "Postgres", _req())
        )
        assert status == 409 and pressed == [], body


def test_a_select_dialog_row_carries_its_option_labels(monkeypatch):
    from backend.web.core import agent_state, asking

    screen = "menu screen"
    monkeypatch.setattr(agent_state, "state_since", lambda t: 1.0)
    monkeypatch.setattr(agent_state, "last_screen", lambda t, age: screen)

    class _Prov:
        def parse_dialog(self, s):
            return {"kind": "select"}

    monkeypatch.setattr(asking, "_provider", lambda inst: _Prov())
    from backend.providers import dialogs

    monkeypatch.setattr(
        dialogs,
        "describe",
        lambda parsed, s: {
            "id": "d1",
            "parsed": True,
            "kind": "select",
            "question": "Which database?",
            "options": [
                {"label": "Postgres", "kind": "other"},
                {"label": "SQLite", "kind": "other"},
                {"label": "Type something.", "kind": "text"},
                {"label": "Chat about this", "kind": "chat"},
            ],
        },
    )
    from backend.web.core import plan_card

    monkeypatch.setattr(plan_card, "enrich", lambda body, *a, **k: body)
    monkeypatch.setattr(asking, "_DIALOG_MEMO", {})
    out = asking.dialog_asking("worker-schema", object())
    assert out["select"] is True
    assert out["choices"] == ["Postgres", "SQLite"]


def test_a_busy_session_named_or_picked_by_hand_still_gets_it_on_its_queue():
    from backend.web.routes import dispatch as rt

    rows = dc.rows_for(pr)
    p = _one("@api-auth the reset email needs a subject line", rows)
    assert p["to"] == {"kind": "session", "title": "api-auth", "wait": "turn"}
    assert p["why"].endswith("api-auth is working; it gets this next.")
    place, why = rt._place({"kind": "session", "title": "billing-export"}, p, rows)
    assert place == {"kind": "session", "title": "billing-export", "wait": "question"}
    place, why = rt._place({"kind": "session", "title": "docs-refresh"}, p, rows)
    assert place == {"kind": "session", "title": "docs-refresh"}


# --------------------------------------------------------------------------- #
# Found by the fresh 30 (written after tuning): each was a wrong send
# --------------------------------------------------------------------------- #
def test_a_reply_with_a_hedge_still_answers_the_menu():
    p = _one("go with postgres i guess")
    assert p["to"] and p["to"]["choice"] == "Postgres"


def test_short_words_that_point_back_or_ask_never_start_a_session():
    for text in ("hmm that doesnt look right", "whats the status", "why is it slow"):
        p = _one(text)
        assert p["to"] is None, text
        assert p["why"] == "It doesn't say which work it is about."


def test_new_work_is_never_queued_on_a_busy_session_on_shared_words():
    p = _one("make a cli command that exports invoices")
    assert p["to"] is None
    assert p["choices"][0]["title"] == "billing-export"


@pytest.mark.parametrize(
    "text",
    ["sounds good", "looks great", "perfect, thanks", "redis or postgres, i dont care"],
)
def test_an_acknowledgement_never_starts_a_session(text):
    from tests.unit import dispatch_corpus as D

    for p in pr.split(text, D.rows_for(pr), settings={"model": "words"}):
        assert D._where(p) == "ask", p


def test_a_message_that_says_idea_is_one():
    from tests.unit import dispatch_corpus as D

    (p,) = pr.split(
        "idea: let people pay with apple pay",
        D.rows_for(pr),
        settings={"model": "words"},
    )
    assert p["to"]["kind"] == "idea"


@pytest.mark.parametrize(
    "text, cron",
    [
        ("each friday at 4 send me a summary", "0 16 * * 5"),
        ("every friday at 9 send me a summary", "0 9 * * 5"),
        ("every friday at 4am send me a summary", "0 4 * * 5"),
        ("every monday morning at 5 send me a summary", "0 5 * * 1"),
        ("every monday evening at 8 send me a summary", "0 20 * * 1"),
        ("every monday at 16:30 send me a summary", "30 16 * * 1"),
    ],
)
def test_an_hour_without_am_or_pm_is_when_a_person_is_awake(text, cron):
    assert pr.schedule_cue(text)["schedule"] == {"cron": cron}


def test_building_something_that_runs_nightly_is_not_a_nightly_task():
    from tests.unit import dispatch_corpus as D

    rows = D.rows_for(pr)
    split = lambda t: pr.split(t, rows, settings={"model": "words"})  # noqa: E731
    (p,) = split("write a script that backs up the database every night")
    assert D._where(p) in ("new", "ask")
    (p,) = split("write a summary of open bugs every friday")
    assert D._where(p) == "schedule"
