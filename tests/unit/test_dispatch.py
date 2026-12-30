"""Dispatch (T-139, SPEC §8.3): one message split into thoughts, each placed
in a session, a new session, an idea, a schedule or a ticket, sent after a
grace, undoable and movable. ``core.prompt_router.split`` and its batches,
``routes/dispatch.py``. Never a real model: every split passes its own
``ask``; never a real session: the doors each piece goes through are
replaced, and the idea and template stores live under ``tmp_path``."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.web.core import prompt_router as pr
from backend.web.routes import dispatch as _dispatch_routes
from tests.unit.test_mobile_pair import gate, store  # noqa: F401 — phone fixtures

#: The grace timer as the server runs it (the client fixture replaces it).
_REAL_ARM = _dispatch_routes._arm

#: The prototype's example message (mockups/v1-unified/js/dispatch.js).
EXAMPLE = (
    "the csv export should also handle refunds, the amounts were off in its "
    "test. tell api-auth to make the reset tokens last 15 minutes, not 30. can "
    "someone look at why the date picker test flakes in safari too. we should "
    "add a /health endpoint to acme-api that returns the build version. and "
    "eventually dark mode for the invoice pdf. every friday morning, update the "
    "dependencies"
)

#: The prototype's sessions (js/data.js), the ones the example speaks of.
ROWS = [
    {
        "title": t,
        "repo": repo,
        "branch": branch,
        "task_headline": task,
        "path": "/w/" + repo,
        "activity_since": 100 - i,
    }
    for i, (t, repo, branch, task) in enumerate(
        [
            ("api-auth", "acme-api", "feat/password-reset", "Add password reset flow"),
            (
                "billing-export",
                "acme-api",
                "feat/redis-queue",
                "Export invoices as CSV",
            ),
            (
                "flaky-ci",
                "acme-web",
                "fix/date-picker-flake",
                "Fix the flaky date picker test",
            ),
            (
                "csv-export",
                "acme-api",
                "feat/csv-export",
                "Download invoices as a CSV file",
            ),
            ("docs-refresh", "acme-docs", "docs/getting-started", "Rewrite the guide"),
            (
                "worker-api",
                "acme-api",
                "feat/search-v2-api",
                "Search endpoint and its tests",
            ),
        ]
    )
]

TICKETS = [
    {"source": "shortcut", "id": "SC-1443", "title": "Dark mode for the invoice PDF"}
]

#: The small model's answer for the example, as the prototype splits it.
#: Piece 2 still says "tell api-auth" and the model put it elsewhere: the
#: name must win.
MODEL_ANSWER = json.dumps(
    {
        "pieces": [
            {
                "text": "The CSV export should also handle refunds; the amounts were off in its test.",
                "place": "csv-export",
                "confidence": "high",
                "why": "about the CSV export it is building",
            },
            {
                "text": "Tell api-auth to make the reset tokens last 15 minutes, not 30.",
                "place": "billing-export",
                "confidence": "low",
                "why": "a guess",
            },
            {
                "text": "Look at why the date picker test flakes in Safari too.",
                "place": "flaky-ci",
                "confidence": "high",
                "why": "same date picker tests",
            },
            {
                "text": "Add a /health endpoint to acme-api that returns the build version.",
                "place": "new",
                "confidence": "high",
                "why": "new work no session is on",
            },
            {
                "text": "Eventually: dark mode for the invoice PDF.",
                "place": "idea",
                "confidence": "low",
                "why": "“eventually” reads like an idea, but ticket SC-1443 asks for the same thing",
                "others": ["ticket:SC-1443"],
            },
            {
                "text": "Every Friday morning, update the dependencies.",
                "place": "schedule",
                "confidence": "high",
                "why": "“every Friday” is a schedule",
                "when": "every Friday at 9:00",
            },
        ]
    }
)


def _bare(place):
    """A choice without its ``why`` (the fact that tells it from the other
    sessions offered: prompt_router ``_ask_three``)."""
    return {k: v for k, v in place.items() if k != "why"}


def model_says(answer):
    seen = []

    def ask(prompt):
        seen.append(prompt)
        return answer

    ask.seen = seen
    return ask


def no_model(prompt):
    raise TimeoutError("the model timed out")


def guess(text):
    return {"kind": "repo", "path": "/w/acme-api", "name": "acme-api", "why": "named"}


def kinds(pieces):
    return [(p["to"] or {}).get("kind") for p in pieces]


# --------------------------------------------------------------------------- #
# split: the example (acceptance 1)
# --------------------------------------------------------------------------- #
def test_the_example_splits_into_six_pieces_with_one_model_call():
    ask = model_says(MODEL_ANSWER)
    pieces = pr.split(EXAMPLE, ROWS, ask=ask, tickets=TICKETS, guess=guess)
    assert len(ask.seen) == 1  # one call splits AND places
    assert "SC-1443" in ask.seen[0] and "csv-export" in ask.seen[0]
    assert len(pieces) == 6
    sessions = [p["to"]["title"] for p in pieces if kinds([p]) == ["session"]]
    assert sessions == ["csv-export", "api-auth", "flaky-ci"]
    # The name beat the model's guess, and its words came off.
    assert pieces[1]["how"] == "name" and pieces[1]["confidence"] == "high"
    assert pieces[1]["text"] == "Make the reset tokens last 15 minutes, not 30."
    new = pieces[3]
    assert new["to"]["kind"] == "new" and new["to"]["repo_path"] == "/w/acme-api"
    assert new["to"]["title"]  # the session it will start is named
    sched = pieces[5]["to"]
    assert sched["kind"] == "schedule" and sched["schedule"] == {"cron": "0 9 * * 5"}
    assert sched["when"] == "Fridays at 9:00" and sched["repo_path"]
    assert sched["prompt"] == "Update the dependencies."
    held = pieces[4]
    assert held["to"] is None and held["confidence"] == "low"
    assert "SC-1443" in held["why"]
    assert [_bare(c) for c in held["choices"]] == [
        {"kind": "idea"},
        {
            "kind": "ticket",
            "source": "shortcut",
            "id": "SC-1443",
            "title": "Dark mode for the invoice PDF",
        },
    ]
    placed = [p for p in pieces if p["to"]]
    assert len(placed) == 5  # 5 go, 1 waits for you: not 3 of 6


def test_without_a_model_the_example_still_splits_and_places_every_piece():
    pieces = pr.split(EXAMPLE, ROWS, ask=no_model, guess=guess)
    assert len(pieces) == 6
    assert [(p["to"] or {}).get("title") for p in pieces[:2]] == [
        "csv-export",
        "api-auth",
    ]
    # Two telling words of flaky-ci's own task line ("date picker"): sure,
    # so it goes (w155; mere shared words still only ask, w130).
    assert pieces[2]["to"] == {"kind": "session", "title": "flaky-ci"}
    assert "date picker" in pieces[2]["why"]
    # "endpoint" is a word every API task says (COMMON_WORDS): it ties the
    # task to no session. It is new work in acme-api (SPEC §8.3's own
    # example: "→ + New session · health-endpoint").
    assert pieces[3]["to"]["kind"] == "new"
    assert pieces[3]["to"]["repo_name"] == "acme-api"
    assert kinds(pieces[4:]) == ["idea", "schedule"]  # the cues, before words


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"pieces": []}',
        # Drops most of the message: never trusted.
        json.dumps({"pieces": [{"text": "Refunds.", "place": "new"}]}),
    ],
)
def test_an_answer_the_split_cannot_trust_falls_back_to_sentences(answer):
    pieces = pr.split(EXAMPLE, ROWS, ask=model_says(answer), guess=guess)
    assert len(pieces) == 6 and pieces[1]["how"] == "name"


def test_words_only_never_asks_the_model():
    ask = model_says(MODEL_ANSWER)
    pieces = pr.split(EXAMPLE, ROWS, ask=ask, settings={"model": "words"}, guess=guess)
    assert ask.seen == [] and len(pieces) == 6


def test_a_place_the_model_invents_goes_to_the_words():
    answer = json.dumps(
        {"pieces": [{"text": "Fix the flaky date picker test.", "place": "nope"}]}
    )
    pieces = pr.split("Fix the flaky date picker test.", ROWS, ask=model_says(answer))
    # The words decide: its task line's own words, sure (w155).
    assert pieces[0]["to"] == {"kind": "session", "title": "flaky-ci"}
    assert pieces[0]["how"] == "words"


def test_a_ticket_not_offered_is_never_a_place():
    answer = json.dumps(
        {"pieces": [{"text": "Dark mode for the invoice PDF.", "place": "ticket:SC-9"}]}
    )
    pieces = pr.split("Dark mode for the invoice PDF.", ROWS, ask=model_says(answer))
    assert (pieces[0]["to"] or {}).get("kind") != "ticket"
    assert all(c.get("kind") != "ticket" for c in pieces[0]["choices"])


def test_start_new_off_holds_every_new_piece():
    pieces = pr.split(
        EXAMPLE,
        ROWS,
        ask=model_says(MODEL_ANSWER),
        tickets=TICKETS,
        settings={"start_new": False},
        guess=guess,
    )
    new = pieces[3]
    assert new["to"] is None and new["choices"][0]["kind"] == "new"


def test_ask_if_working_holds_a_piece_for_a_working_session():
    rows = [
        dict(r, activity="working") if r["title"] == "flaky-ci" else r for r in ROWS
    ]
    text = "Look at why the date picker test flakes in Safari too."
    # The model picks the working session: the setting holds it for a pick.
    # (Shared words alone never pick a working session at all, judge 5
    # daily 2: that starts a new session with flaky-ci offered.)
    picked = model_says(
        json.dumps(
            {
                "pieces": [
                    {
                        "text": text,
                        "place": "flaky-ci",
                        "confidence": "high",
                        "why": "same date picker tests",
                    }
                ]
            }
        )
    )
    pieces = pr.split(
        text, rows, ask=picked, settings={"ask_if_working": True}, guess=guess
    )
    assert pieces[0]["to"] is None
    # Picked by hand, it waits for the end of the turn (wave 1.28 round 2).
    assert _bare(pieces[0]["choices"][0]) == {
        "kind": "session",
        "title": "flaky-ci",
        "wait": "turn",
    }
    # A sure word match to it is held the same while the setting is on
    # (round 2: off, it would wait for the end of the turn), flaky-ci first.
    pieces = pr.split(
        text, rows, ask=no_model, settings={"ask_if_working": True}, guess=guess
    )
    assert pieces[0]["to"] is None
    assert "flaky-ci" in pieces[0]["why"]
    assert _bare(pieces[0]["choices"][0]) == {
        "kind": "session",
        "title": "flaky-ci",
        "wait": "turn",
    }
    # Then the other sessions that fit (three at most), a new session last.
    assert pieces[0]["choices"][-1]["kind"] == "new"


@pytest.mark.parametrize(
    "text, when, sched, prompt",
    [
        (
            "every friday morning, update the dependencies",
            "Fridays at 9:00",
            {"cron": "0 9 * * 5"},
            "Update the dependencies",
        ),
        (
            "Each weekday at 8:30 run the smoke tests",
            "Every weekday at 8:30",
            {"at": "08:30", "days": "weekdays"},
            "Run the smoke tests",
        ),
        (
            "every night rebuild the index",
            "Every day at 21:00",
            {"at": "21:00", "days": "daily"},
            "Rebuild the index",
        ),
        (
            "on Mondays at 5pm, tidy branches",
            "Mondays at 17:00",
            {"cron": "0 17 * * 1"},
            "Tidy branches",
        ),
    ],
)
def test_schedule_cues(text, when, sched, prompt):
    got = pr.schedule_cue(text)
    assert got == {"when": when, "schedule": sched, "prompt": prompt}


def test_on_friday_alone_is_a_date_not_a_schedule():
    assert pr.schedule_cue("ship it on Friday") is None


def _at(y, mo, d, h, mi):
    import datetime as _dt

    return _dt.datetime(y, mo, d, h, mi).timestamp()


#: Saturday 26 December 2026, 15:20 local.
_NOW = _at(2026, 12, 26, 15, 20)


@pytest.mark.parametrize(
    "text, when, once, prompt",
    [
        (
            "Update the dependencies tonight",
            "Once tonight at 21:00",
            "2026-12-26T21:00",
            "Update the dependencies",
        ),
        (
            "tonight at 11 rebuild the index",
            "Once tonight at 23:00",
            "2026-12-26T23:00",
            "Rebuild the index",
        ),
        (
            "Run the migrations tomorrow morning",
            "Once tomorrow at 9:00",
            "2026-12-27T09:00",
            "Run the migrations",
        ),
        (
            "clean the logs this evening",
            "Once tonight at 18:00",
            "2026-12-26T18:00",
            "Clean the logs",
        ),
        (
            "today at 4 tidy the readme",
            "Once today at 16:00",
            "2026-12-26T16:00",
            "Tidy the readme",
        ),
    ],
)
def test_once_cues_match_the_quick_schedule(text, when, once, prompt):
    """N1: "tonight", "tomorrow morning" schedule it once, the same words the
    top box's preview and New read (frontend work/quickSchedule)."""
    got = pr.schedule_cue(text, now=_NOW)
    assert got == {"when": when, "schedule": {"once": once}, "prompt": prompt}


def test_tonight_behind_the_clock_is_tomorrow_and_a_bare_at_is_no_cue():
    late = _at(2026, 12, 26, 21, 30)
    got = pr.schedule_cue("tonight at 8 run the report", now=late)
    assert got["schedule"] == {"once": "2026-12-27T20:00"}
    assert got["when"] == "Once tomorrow at 20:00"
    assert pr.schedule_cue("bump the version at 9", now=_NOW) is None
    assert pr.schedule_cue("look at 3 failing tests", now=_NOW) is None


@pytest.mark.parametrize("word", ["eventually", "someday", "maybe", "one day"])
def test_idea_cues(word):
    pieces = pr.split("%s add a dark theme to the invoices" % word, ROWS, ask=no_model)
    assert pieces[0]["to"] == {"kind": "idea"}


def test_names_win_in_the_fallback_too():
    pieces = pr.split("@docs-refresh eventually rewrite the intro", ROWS, ask=no_model)
    assert pieces[0]["to"] == {"kind": "session", "title": "docs-refresh"}


def test_an_at_name_that_is_no_session_is_held_never_a_new_session():
    """Newcomer judge 4, finding 4: "@zebra fix the header" started a
    session called zebra-fix-header. It is held now: "No session called
    zebra", the closest session first, a new session second; in every path
    (the words, the model, the split as the top box showed it)."""
    model = json.dumps(
        {
            "pieces": [
                {
                    "text": "@zebra fix the header",
                    "place": "new",
                    "confidence": "high",
                    "why": "new work",
                }
            ]
        }
    )
    for pieces in (
        pr.split("@zebra fix the header", ROWS, ask=no_model, guess=guess),
        pr.split("@zebra fix the header", ROWS, ask=model_says(model), guess=guess),
        pr.split_as_given(["@zebra fix the header"], ROWS, guess=guess),
    ):
        (p,) = pieces
        assert p["to"] is None
        assert p["why"] == "No session called zebra."
        assert p["text"] == "Fix the header"
        assert p["quote"] == "@zebra fix the header"
        assert [c["kind"] for c in p["choices"]] == ["session", "new"]
    titles = {r["title"] for r in ROWS}
    assert p["choices"][0]["title"] in titles
    # A near miss is held too, the name it is near offered first (judge 7
    # newcomer 1: "@login-page" went to a session with "page" in its name).
    (p,) = pr.split("@flaky-cl rerun it", ROWS, ask=no_model, guess=guess)
    assert p["to"] is None and p["why"] == "No session called flaky-cl."
    assert p["choices"][0]["title"] == "flaky-ci"
    # With no session at all, still held: a new session is the one place.
    (p,) = pr.split("@zebra fix the header", [], ask=no_model, guess=guess)
    assert p["to"] is None and [c["kind"] for c in p["choices"]] == ["new"]
    # A name that is a session still goes there at once.
    (p,) = pr.split("@docs-refresh fix the header", ROWS, ask=no_model, guess=guess)
    assert p["to"] == {"kind": "session", "title": "docs-refresh"}


def test_a_project_name_never_picks_a_session():
    """ "acme-api" says where new work runs, not which session is on it."""
    pieces = pr.split("Add rate limits to acme-api", ROWS, ask=no_model, guess=guess)
    assert (pieces[0]["to"] or {}).get("kind") != "session"


# --------------------------------------------------------------------------- #
# Batches and honest undo
# --------------------------------------------------------------------------- #
def test_a_history_write_keeps_the_batches_and_settings():
    pr.set_dispatch_settings({"grace_s": 3})
    b = pr.new_batch("x", [pr._piece("x", {"kind": "idea"}, "high", "", "cue")], 3)
    pr.record({"text": "hello", "target": "docs"})
    pr.set_ask_first(True)
    pr.clear()
    assert pr.get_batch(b["id"])["pieces"][0]["state"] == "waiting"
    assert pr.dispatch_settings()["grace_s"] == 3
    assert set(pr.state()) == {"items", "ask_first"}


def test_a_piece_is_claimed_once_and_only_when_due():
    b = pr.new_batch("x", [pr._piece("x", {"kind": "idea"}, "high", "", "cue")], 5)
    pid = b["pieces"][0]["id"]
    assert pr.claim(b["id"], pid, now=time.time()) is None  # grace not over
    assert pr.claim(b["id"], pid, now=time.time() + 6)["state"] == "sending"
    assert pr.claim(b["id"], pid, now=time.time() + 6) is None  # never twice
    assert pr.due(time.time() + 6) == []


def test_a_piece_left_going_by_another_process_is_held_not_sent(monkeypatch):
    b = pr.new_batch("x", [pr._piece("x", {"kind": "idea"}, "high", "", "cue")], 5)
    monkeypatch.setattr(pr, "_PROCESS", "restarted")
    p = pr.get_batch(b["id"])["pieces"][0]
    assert p["state"] == "held" and p["choices"] == [{"kind": "idea"}]
    assert pr.due(time.time() + 60) == []


def test_undo_words_say_what_cannot_be_taken_back():
    typed = {"state": "sent", "to": {"kind": "session", "title": "api-auth"}}
    words = pr.undo_words(typed)
    assert words["can"] is False and "can't be taken back" in words["words"]
    assert "correction" in words["words"]
    queued = dict(typed, state="queued")
    assert pr.undo_words(queued)["can"] is True
    new = {"state": "sent", "to": {"kind": "new"}, "result": {"session": "x"}}
    assert (
        pr.undo_words(new)["can"]
        and "pushed or opened stays" in pr.undo_words(new)["words"]
    )
    assert pr.undo_words({"state": "waiting", "to": {"kind": "idea"}})["can"]
    # A held line was never sent: Undo drops it (brief w155, the lead's
    # real try, fault D).
    assert pr.undo_words({"state": "held", "to": None})["can"] is True


def test_the_batch_head_counts_like_the_spec():
    b = {
        "pieces": [{"state": "sent"}] * 3
        + [{"state": "waiting"}, {"state": "queued"}, {"state": "held"}]
    }
    assert pr.batch_head(b) == "6 thoughts · 5 sent · 1 needs you"


def test_a_rename_follows_the_batches():
    b = pr.new_batch(
        "x", [pr._piece("x", pr.place_session("flaky-ci"), "high", "", "name")], 0
    )
    pr.rename_session("flaky-ci", "date-picker")
    assert pr.get_batch(b["id"])["pieces"][0]["to"]["title"] == "date-picker"


def test_too_many_thoughts_is_said():
    pieces = [pr._piece("x", {"kind": "idea"}, "high", "", "cue")] * (pr.PIECES_MAX + 1)
    with pytest.raises(pr.DispatchError) as err:
        pr.new_batch("x", pieces, 0)
    assert err.value.status == 400


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch, tmp_path):
    from backend.web import server
    from backend.web.core import auth
    from backend.web.routes import dispatch as rt

    monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(tmp_path / "templates.json"))
    monkeypatch.setattr(rt, "_session_rows", lambda request: ROWS)
    monkeypatch.setattr(rt, "_guess", guess)
    # No likely project unless a test sets one (it would read this computer).
    monkeypatch.setattr(rt, "_likely", lambda rows: None)
    state = {"ask": model_says(MODEL_ANSWER)}
    monkeypatch.setattr(
        rt,
        "_split",
        lambda text, rows, tickets, settings: pr.split(
            text,
            rows,
            ask=state["ask"],
            tickets=tickets,
            settings=settings,
            guess=guess,
        ),
    )
    sent, created, removed, tickets, queues = [], [], [], [], {}

    async def fake_send(title, text, request):
        sent.append((title, text))
        if title == "flaky-ci":  # busy: it waits in the queue
            queues.setdefault(title, []).append("q%d" % len(sent))
            return 200, {"sent": False, "queued": True}
        return 200, {"sent": True, "submitted": True}

    #: This computer's sessions, by title (what _live_sessions reads).
    live = {}
    #: Starts still on their way: in flight, or waiting in the launch queue.
    starting, queued_starts = set(), set()
    ticket = {"mode": "made"}

    def make(title, lineage):
        live[title] = {"title": title, "lineage_id": lineage, "created_at": time.time()}

    chosen = []

    async def fake_start(text, repo_path, start_anyway, request, **picked):
        created.append((text, repo_path, start_anyway))
        # A route (Start right's) or a name the start asked for.
        chosen.append(picked)
        if "low memory" in text and not start_anyway:
            return 409, {"memory_confirm": True, "message": "Memory is low"}
        make("health-endpoint", "lin-new-%d" % len(created))
        return 202, {
            "title": "health-endpoint",
            "lineage_id": live["health-endpoint"]["lineage_id"],
        }

    async def fake_remove(title):
        removed.append(title)
        if live.pop(title, None) is None:
            return 404, {"error": "instance not found: %s" % title}
        return 200, {"ok": True}

    ticket_routes = []

    async def fake_ticket(place, request, **route):
        tickets.append(place["id"])
        # Start right's plan and notes for the fuller way.
        ticket_routes.append(route)
        title = "sc-1443-dark-mode"
        if ticket["mode"] == "made":
            make(title, "lin-ticket-%d" % len(tickets))
        elif ticket["mode"] == "starting":
            starting.add(title)
        else:
            queued_starts.add(title)
        return 202, {"started": True, "title": title}

    def cancel_queued(title):
        if title in queued_starts:
            queued_starts.discard(title)
            return True
        return False

    monkeypatch.setattr(rt, "_live_sessions", lambda: [dict(r) for r in live.values()])
    monkeypatch.setattr(
        rt, "_start_waiting", lambda t: t in starting or t in queued_starts
    )
    monkeypatch.setattr(rt, "_cancel_queued", cancel_queued)
    monkeypatch.setattr(rt, "STOP_SETTLE_S", 0.0)
    monkeypatch.setattr(
        rt, "_SWEEP", {"task": None, "pokes": 0, "checked": True, "has": False}
    )
    kicks = []
    monkeypatch.setattr(rt, "_kick_stops", lambda: kicks.append(1))

    async def yes(scope):
        return True

    monkeypatch.setattr(rt, "_send_session", fake_send)
    monkeypatch.setattr(rt, "_start_new", fake_start)
    monkeypatch.setattr(rt, "_remove_session", fake_remove)
    monkeypatch.setattr(rt, "_start_ticket", fake_ticket)
    monkeypatch.setattr(rt, "_queue_ids", lambda title: list(queues.get(title, [])))

    def unqueue(title, item):
        if item in queues.get(title, []):
            queues[title].remove(item)
            return True
        return False

    monkeypatch.setattr(rt, "_unqueue", unqueue)
    monkeypatch.setattr(auth, "may_configure", yes)
    # A schedule is refused without its agent; CI has none installed.
    from backend.web.addons import templates as _templates

    monkeypatch.setattr(_templates, "_agent_installed", lambda program: True)
    armed = []
    monkeypatch.setattr(rt, "_arm", lambda b, request: armed.append(b))
    c = TestClient(server.app)
    c.rt, c.state, c.chosen, c.ticket_routes = rt, state, chosen, ticket_routes
    c.live, c.starting, c.queued_starts, c.ticket, c.kicks, c.make = (
        live,
        starting,
        queued_starts,
        ticket,
        kicks,
        make,
    )
    c.sent, c.created, c.removed, c.tickets, c.queues, c.armed = (
        sent,
        created,
        removed,
        tickets,
        queues,
        armed,
    )
    return c


def _grace(c, s):
    assert c.post("/api/dispatch/settings", json={"grace_s": s}).status_code == 200


def _flush(c, ahead=120.0):
    """Every grace over: what is due goes (as the timers would send it)."""
    from starlette.requests import Request

    scope = {"type": "http", "headers": [], "state": {}, "app": None}
    asyncio.run(c.rt.flush_due(Request(scope), now=time.time() + ahead))


def _send(c, text=EXAMPLE, **kw):
    r = c.post("/api/dispatch", json=dict({"text": text, "tickets": TICKETS}, **kw))
    assert r.status_code == 200, r.text
    return r.json()["batch"]


def _piece(c, batch, i):
    return c.get("/api/dispatch/" + batch["id"]).json()["batch"]["pieces"][i]


def test_the_example_lands_five_and_holds_one(client):
    _grace(client, 0)
    b = _send(client)
    assert b["head"] == "6 thoughts · 5 sent · 1 needs you"
    states = [p["state"] for p in b["pieces"]]
    assert states == ["sent", "sent", "queued", "sent", "held", "sent"]
    assert [t for t, _ in client.sent] == ["csv-export", "api-auth", "flaky-ci"]
    assert client.sent[1][1] == "Make the reset tokens last 15 minutes, not 30."
    assert client.created == [
        (
            "Add a /health endpoint to acme-api that returns the build version.",
            "/w/acme-api",
            False,
        )
    ]
    assert client.tickets == []  # the held piece started nothing
    from backend.web.addons import templates
    from backend.web.core import idea_backlog

    names = [t["name"] for t in templates.list_templates()]
    assert names == ["Update the dependencies."]
    assert templates.list_templates()[0]["schedule"] == {"cron": "0 9 * * 5"}
    assert idea_backlog.list_ideas() == []  # held: no idea before you pick
    _flush(client)
    assert len(client.sent) == 3 and len(client.created) == 1  # nothing twice


def test_undo_inside_the_grace_reaches_nobody(client):
    _grace(client, 5)
    b = _send(client)
    assert client.armed == [b["id"]] and client.sent == []
    for p in b["pieces"]:
        if p["state"] == "waiting":
            assert p["undo"]["can"] and p["seconds_left"] > 0
            r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], p["id"]))
            assert r.status_code == 200, r.text
            assert r.json()["piece"]["state"] == "undone"
            assert "never reaches" not in r.json()["piece"]["undo"]["words"]
            assert "never reached" in r.json()["piece"]["undo"]["words"]
    _flush(client)
    assert client.sent == [] and client.created == []
    from backend.web.addons import templates

    assert templates.list_templates() == []


def test_after_the_grace_each_piece_goes_once(client):
    _grace(client, 5)
    b = _send(client)
    _flush(client)
    _flush(client)
    assert len(client.sent) == 3 and len(client.created) == 1
    head = client.get("/api/dispatch/" + b["id"]).json()["batch"]["head"]
    assert head == "6 thoughts · 5 sent · 1 needs you"


def test_undo_on_a_new_session_after_the_grace_stops_and_removes_it(client):
    _grace(client, 0)
    b = _send(client)
    new = b["pieces"][3]
    assert new["result"]["session"] == "health-endpoint"
    assert new["result"]["lineage_id"] == "lin-new-1"
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], new["id"]))
    assert r.status_code == 200, r.text
    assert client.removed == ["health-endpoint"]
    p = r.json()["piece"]
    assert p["state"] == "undone" and p["reached"] is True
    # The other pieces are untouched.
    assert [x["state"] for x in r.json()["batch"]["pieces"]] == [
        "sent",
        "sent",
        "queued",
        "undone",
        "held",
        "sent",
    ]


def test_undo_on_a_typed_prompt_says_it_cannot(client):
    _grace(client, 0)
    b = _send(client)
    typed = b["pieces"][1]
    assert typed["undo"]["can"] is False
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], typed["id"]))
    assert r.status_code == 409
    assert r.json()["cannot_undo"] is True
    assert "can't be taken back" in r.json()["error"]
    assert _piece(client, b, 1)["state"] == "sent"


def test_undo_takes_a_queued_prompt_out_of_the_queue(client):
    _grace(client, 0)
    b = _send(client)
    q = b["pieces"][2]
    assert q["state"] == "queued" and client.queues["flaky-ci"]
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], q["id"]))
    assert r.status_code == 200, r.text
    assert client.queues["flaky-ci"] == []


def test_undo_after_the_queue_typed_it_says_so(client):
    _grace(client, 0)
    b = _send(client)
    q = b["pieces"][2]
    client.queues["flaky-ci"].clear()  # the agent took it meanwhile
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], q["id"]))
    assert r.status_code == 409 and "typed it in" in r.json()["error"]
    p = _piece(client, b, 2)
    assert p["state"] == "sent" and p["result"]["typed"] == ["flaky-ci"]
    assert p["undo"]["can"] is False


def test_undo_on_an_idea_and_a_schedule_removes_them(client):
    from backend.web.addons import templates
    from backend.web.core import idea_backlog

    _grace(client, 0)
    b = _send(client)
    sched = b["pieces"][5]
    assert (
        client.post("/api/dispatch/%s/%s/undo" % (b["id"], sched["id"])).status_code
        == 200
    )
    assert templates.list_templates() == []
    idea = _send(client, "someday add a dark theme")
    assert len(idea_backlog.list_ideas()) == 1
    r = client.post("/api/dispatch/%s/%s/undo" % (idea["id"], idea["pieces"][0]["id"]))
    assert r.status_code == 200 and idea_backlog.list_ideas() == []


def test_a_move_takes_it_from_the_old_place_and_gives_it_to_the_new(client):
    """The prototype's P12: flaky-ci loses the piece, docs-refresh gets it,
    no other piece changes."""
    _grace(client, 0)
    b = _send(client)
    moved = b["pieces"][2]
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], moved["id"]),
        json={"to": {"kind": "session", "title": "docs-refresh"}},
    )
    assert r.status_code == 200, r.text
    p = r.json()["piece"]
    assert client.queues["flaky-ci"] == []  # the old place lost it
    assert client.sent[-1] == ("docs-refresh", moved["text"])
    assert p["to"] == {"kind": "session", "title": "docs-refresh"}
    assert p["how"] == "moved" and "kept_by" not in p
    others = [x for x in r.json()["batch"]["pieces"] if x["id"] != moved["id"]]
    assert [x["state"] for x in others] == ["sent", "sent", "sent", "held", "sent"]


def test_moving_a_typed_prompt_says_the_old_session_keeps_it(client):
    _grace(client, 0)
    b = _send(client)
    typed = b["pieces"][1]
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], typed["id"]),
        json={"to": {"kind": "idea"}},
    )
    assert r.status_code == 200, r.text
    p = r.json()["piece"]
    # Its agent has not finished with it (wave 1.28): it is told to
    # disregard it, and never asked to undo anything.
    assert p["kept_by"]["words"] == "api-auth was told to disregard it."
    assert p["to"] == {"kind": "idea"} and p["state"] == "sent"
    told = [x for t, x in client.sent if t == "api-auth"][-1]
    assert told.startswith("Please disregard my last message (“Make the reset")
    assert "Don't undo anything" in told


def test_moving_a_prompt_its_agent_finished_asks_first_and_undoes_nothing(
    client, monkeypatch
):
    _grace(client, 0)
    b = _send(client)
    typed = b["pieces"][1]
    later = time.time() + 60  # it went idle after the send: it acted
    rows = [
        (
            dict(r, activity="idle", activity_since=later)
            if r["title"] == "api-auth"
            else r
        )
        for r in ROWS
    ]
    monkeypatch.setattr(client.rt, "_session_rows", lambda request: rows)
    url = "/api/dispatch/%s/%s/move" % (b["id"], typed["id"])
    r = client.post(url, json={"to": {"kind": "idea"}})
    assert r.status_code == 409, r.text
    assert r.json()["acted"] is True
    assert r.json()["error"] == (
        "api-auth already acted on it. Nothing there is undone. "
        "Send it to your ideas anyway?"
    )
    sent_before = list(client.sent)
    r = client.post(url, json={"to": {"kind": "idea"}, "anyway": True})
    assert r.status_code == 200, r.text
    p = r.json()["piece"]
    assert p["kept_by"]["words"] == (
        "api-auth already acted on it; nothing there is undone."
    )
    assert p["to"] == {"kind": "idea"}
    assert client.sent == sent_before  # nobody told to disregard a done job


def test_moving_a_new_session_to_an_idea_removes_the_session(client):
    from backend.web.core import idea_backlog

    _grace(client, 0)
    b = _send(client)
    new = b["pieces"][3]
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], new["id"]), json={"to": {"kind": "idea"}}
    )
    assert r.status_code == 200, r.text
    assert client.removed == ["health-endpoint"]
    assert [i["text"] for i in idea_backlog.list_ideas()] == [new["text"]]


def test_a_move_inside_the_grace_starts_a_new_grace_and_sends_once(client):
    _grace(client, 5)
    b = _send(client)
    p = b["pieces"][0]
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], p["id"]),
        json={"to": {"kind": "session", "title": "billing-export"}},
    )
    assert r.json()["piece"]["state"] == "waiting"
    _flush(client)
    assert [t for t, _ in client.sent].count("billing-export") == 1
    assert "csv-export" not in [t for t, _ in client.sent]


def test_picking_the_ticket_starts_it_and_undo_stops_it(client):
    _grace(client, 0)
    b = _send(client)
    held = b["pieces"][4]
    assert held["state"] == "held" and held["undo"]["can"] is True  # drops it
    r = client.post(
        "/api/dispatch/%s/%s/pick" % (b["id"], held["id"]), json={"choice": 1}
    )
    assert r.status_code == 200, r.text
    assert client.tickets == ["SC-1443"]
    assert r.json()["piece"]["result"]["session"] == "sc-1443-dark-mode"
    assert r.json()["piece"]["result"]["lineage_id"] == "lin-ticket-1"
    # All of them went: said plainly, not "6 thoughts · 6 sent" (newcomer
    # judge 5 read "1 thought · 1 sent" twice).
    assert r.json()["batch"]["head"] == "All 6 sent"
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    assert r.status_code == 200 and client.removed == ["sc-1443-dark-mode"]
    # Send it again: the same place.
    r = client.post("/api/dispatch/%s/%s/move" % (b["id"], held["id"]), json={})
    assert r.status_code == 200 and client.tickets == ["SC-1443", "SC-1443"]


def test_pick_is_for_a_held_piece_only(client):
    _grace(client, 0)
    b = _send(client)
    r = client.post("/api/dispatch/%s/p1/pick" % b["id"], json={"choice": 0})
    assert r.status_code == 409


def test_a_low_memory_refusal_fails_and_start_anyway_starts_it(client):
    _grace(client, 0)
    client.state["ask"] = no_model
    b = _send(client, "Build a weather app with low memory mode.")
    p = b["pieces"][0]
    assert p["state"] == "failed" and p["memory_confirm"] is True
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], p["id"]), json={"start_anyway": True}
    )
    assert r.json()["piece"]["state"] == "sent"
    assert client.created[-1][2] is True


def test_with_the_model_timing_out_it_splits_places_and_sends_once(client):
    _grace(client, 5)
    client.state["ask"] = no_model
    b = _send(client)
    assert len(b["pieces"]) == 6
    _flush(client)
    _flush(client)
    texts = [t for _, t in client.sent]
    # Two named sessions get theirs, and flaky-ci the flaky test its task
    # line names (sure, w155); each once.
    assert len(texts) == len(set(texts)) == 3
    # The /health piece shares one word with a running session: a new
    # session in acme-api, never a send to that session.
    assert [c[1] for c in client.created] == ["/w/acme-api"]
    assert not any("/health" in t for t in texts)


def test_a_schedule_is_refused_to_a_caller_who_may_not_configure(client, monkeypatch):
    from backend.web.addons import templates
    from backend.web.core import auth

    async def no(scope):
        return False

    _grace(client, 0)
    monkeypatch.setattr(auth, "may_configure", no)
    b = _send(client)
    assert b["pieces"][5]["state"] == "failed"
    assert templates.list_templates() == []


def test_only_the_sender_may_undo_or_move(client, monkeypatch):
    _grace(client, 5)
    b = _send(client)
    monkeypatch.setattr(client.rt, "_person", lambda request: "someone-else")
    r = client.post("/api/dispatch/%s/p1/undo" % b["id"])
    assert r.status_code == 403
    r = client.post("/api/dispatch/%s/p1/move" % b["id"], json={"to": {"kind": "idea"}})
    assert r.status_code == 403


def test_bad_bodies(client):
    assert client.post("/api/dispatch", json={"text": "  "}).status_code == 400
    assert (
        client.post("/api/dispatch", json={"text": "x", "tickets": "no"}).status_code
        == 400
    )
    for body in (
        {"grace_s": -1},
        {"grace_s": 61},
        {"grace_s": True},
        {"start_new": "yes"},
        {"model": "big"},
    ):
        assert client.post("/api/dispatch/settings", json=body).status_code == 400
    _grace(client, 5)
    b = _send(client)
    r = client.post(
        "/api/dispatch/%s/p1/move" % b["id"],
        json={"to": {"kind": "session", "title": "ghost"}},
    )
    assert r.status_code == 400 and "ghost" in r.json()["error"]
    assert client.post("/api/dispatch/nope/p1/undo").status_code == 404
    assert client.post("/api/dispatch/%s/p9/undo" % b["id"]).status_code == 404


def test_settings_list_and_clear(client):
    got = client.get("/api/dispatch/settings").json()
    assert got == {
        "grace_s": 5,
        "start_new": True,
        "ask_if_working": False,
        "model": "auto",
    }
    _grace(client, 0)
    _send(client)
    listed = client.get("/api/dispatch").json()
    assert len(listed["batches"]) == 1 and listed["settings"]["grace_s"] == 0
    assert client.delete("/api/dispatch").json()["batches"] == []


def test_sends_land_in_recently_sent(client):
    _grace(client, 0)
    _send(client)
    items = client.get("/api/router").json()["items"]
    assert [i["target"] for i in items] == [
        "csv-export",
        "api-auth",
        "flaky-ci",
        "health-endpoint",
    ]
    assert {i["how"] for i in items} == {"dispatch"}


# --------------------------------------------------------------------------- #
# Reach: a guest link and an answer-only phone are refused
# --------------------------------------------------------------------------- #
DISPATCH_CALLS = [
    ("POST", "/api/dispatch", {"text": "tell api-auth to push"}),
    ("GET", "/api/dispatch", None),
    ("GET", "/api/dispatch/b1", None),
    ("POST", "/api/dispatch/b1/p1/undo", None),
    ("POST", "/api/dispatch/b1/p1/move", {"to": {"kind": "idea"}}),
    ("POST", "/api/dispatch/b1/p1/pick", {"choice": 0}),
    ("POST", "/api/dispatch/settings", {"grace_s": 0}),
    ("DELETE", "/api/dispatch", None),
]


def test_the_phone_gate_refuses_every_dispatch_call_to_an_answer_only_phone():
    from backend.web.core import phone_gate as pg

    for method, path, _body in DISPATCH_CALLS:
        scope = {"type": "http", "method": method, "path": path}
        assert pg.phone_verdict(scope, answer_only=True) == pg.ANSWER_ONLY_REFUSAL
        assert pg.phone_verdict(scope, answer_only=False) == ""  # a typing phone


def test_through_the_gate_an_answer_only_phone_cannot_dispatch(gate, client):
    from backend.web.core import phone_gate as pg
    from backend.web.server import app
    from tests.unit.test_mobile_pair import BROWSER, _bearer, _owner
    from tests.unit.test_phone_gate import _answer_only_phone, _typing_phone

    owner = _owner()
    phone, j = _answer_only_phone(owner)
    for method, path, body in DISPATCH_CALLS:
        for c, h in ((phone, BROWSER), (TestClient(app), _bearer(j["credential"]))):
            r = c.request(method, path, json=body, headers=h)
            assert r.status_code == 403, (path, r.text)
            assert r.json()["error"] == pg.ANSWER_ONLY_REFUSAL
    assert client.sent == [] and client.created == []
    typing, _j = _typing_phone(owner)
    r = typing.post(
        "/api/dispatch", json={"text": "tell api-auth to push"}, headers=BROWSER
    )
    assert r.status_code == 200, r.text  # a typing phone types: it may dispatch


def test_the_route_refuses_an_answer_only_phone_even_past_the_gate(client, monkeypatch):
    from backend.web.core import phone_gate as pg

    monkeypatch.setattr(pg, "is_answer_only", lambda scope: True)
    r = client.post("/api/dispatch", json={"text": "tell api-auth to push"})
    assert r.status_code == 403 and r.json()["code"] == "answer_only"
    assert client.sent == []


def test_a_guest_link_cannot_dispatch(client, monkeypatch, tmp_path):
    from backend.web import server
    from backend.web.core import guest_tunnel, guests

    monkeypatch.setattr(guests, "_path", lambda: str(tmp_path / "guest_links.json"))
    monkeypatch.setattr(guests, "_LINKS", None)
    monkeypatch.setattr(guest_tunnel, "_binary", lambda: None)
    monkeypatch.setenv("MINDFLOCK_AUTH_TOKEN", "owner-token-abc123")
    monkeypatch.delenv("MINDFLOCK_AUTH", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    rec = guests.create("Pat", ["api-auth"])
    g = TestClient(server.app)
    g.headers["Authorization"] = "Bearer " + rec["token"]
    for method, path, body in DISPATCH_CALLS:
        r = g.request(method, path, json=body)
        assert r.status_code == 403, (path, r.text)
    assert client.sent == [] and client.created == []


def test_the_route_itself_refuses_a_guest(client, monkeypatch):
    from backend.web.core import guests

    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"label": "Pat"})
    for method, path, body in DISPATCH_CALLS:
        r = client.request(method, path, json=body)
        assert r.status_code == 403 and r.json()["code"] == "guest", path


def test_the_real_grace_timer_sends_after_it_and_undo_stops_one(client, monkeypatch):
    """The timers themselves (no stand-in): the routes run in one event loop
    with a 1 s grace; one piece undone inside it, the rest go once it is
    over, each once."""
    from starlette.requests import Request

    from backend.web.routes import dispatch as rt

    monkeypatch.setattr(rt, "_arm", _REAL_ARM)
    _grace(client, 1)
    scope = {"type": "http", "method": "POST", "headers": [], "state": {}}

    async def main():
        req = Request(dict(scope))
        r = await rt.dispatch({"text": EXAMPLE, "tickets": TICKETS}, req)
        b = json.loads(r.body)["batch"]
        assert client.sent == [] and list(rt._TIMERS) == [b["id"]]
        r = await rt.dispatch_undo(b["id"], "p1", req)
        assert json.loads(r.body)["piece"]["state"] == "undone"
        await asyncio.sleep(1.6)
        return b["id"]

    batch_id = asyncio.run(main())
    assert [t for t, _ in client.sent] == ["api-auth", "flaky-ci"]
    assert len(client.created) == 1
    got = pr.get_batch(batch_id)
    assert [p["state"] for p in got["pieces"]] == [
        "undone",
        "sent",
        "queued",
        "sent",
        "held",
        "sent",
    ]
    assert rt._TIMERS == {}


def test_a_model_piece_keeps_its_lines():
    snippet = "Add this check to csv-export:\nif amount < 0:\n    raise ValueError"
    answer = json.dumps(
        {"pieces": [{"text": snippet, "place": "csv-export", "confidence": "high"}]}
    )
    pieces = pr.split(snippet, ROWS, ask=model_says(answer))
    assert pieces[0]["text"].endswith("if amount < 0:\n    raise ValueError")


# --- Undo while a session is still starting -------------------------------- #
def _sweep(c, now=None):
    return asyncio.run(c.rt.sweep_stops(now=now))


def _pick_ticket(c, mode):
    """Send the example, then pick the held piece's ticket with the start in
    ``mode``: "made", "starting" (in flight) or "queued" (waiting)."""
    _grace(c, 0)
    c.ticket["mode"] = mode
    b = _send(c)
    held = b["pieces"][4]
    r = c.post("/api/dispatch/%s/%s/pick" % (b["id"], held["id"]), json={"choice": 1})
    assert r.status_code == 200, r.text
    return b, held


def test_undo_while_the_session_is_starting_says_stopping_then_removes_it(client):
    b, held = _pick_ticket(client, "starting")
    assert "lineage_id" not in _piece(client, b, 4)["result"]
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    assert r.status_code == 200, r.text
    p = r.json()["piece"]
    # Not there yet: Undo has not won, so it does not say "undone".
    assert p["state"] == "stopping"
    assert p["undo"]["can"] is False and p["undo"]["words"].startswith("Stopping")
    assert p["stopping"]["session"] == "sc-1443-dark-mode"
    assert client.kicks and len(pr.stops()) == 1
    assert _sweep(client) == 1 and client.removed == []
    # The session appears: the next pass removes it, and only then "undone".
    client.starting.clear()
    client.make("sc-1443-dark-mode", "lin-late")
    assert _sweep(client) == 0
    assert client.removed == ["sc-1443-dark-mode"]
    assert "sc-1443-dark-mode" not in client.live
    p = _piece(client, b, 4)
    assert p["state"] == "undone" and "stopping" not in p
    assert pr.stops() == []


def test_undo_of_a_queued_start_calls_it_back(client):
    b, held = _pick_ticket(client, "queued")
    assert client.queued_starts == {"sc-1443-dark-mode"}
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    assert r.status_code == 200, r.text
    assert r.json()["piece"]["state"] == "undone"
    assert client.queued_starts == set() and client.removed == []
    assert pr.stops() == []


def test_a_stop_survives_a_restart(client, monkeypatch):
    b, held = _pick_ticket(client, "starting")
    client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    # Another process: the stop is read back from the store.
    monkeypatch.setattr(pr, "_PROCESS", "after-restart")
    monkeypatch.setattr(
        client.rt, "_SWEEP", {"task": None, "pokes": 0, "checked": False, "has": False}
    )
    assert _piece(client, b, 4)["state"] == "stopping"

    async def first_event():
        client.rt._on_event({"event": "session.updated", "session": "x"})
        await asyncio.sleep(0)

    asyncio.run(first_event())
    assert client.kicks and client.rt._SWEEP["has"] is True
    client.starting.clear()
    client.make("sc-1443-dark-mode", "lin-late")
    assert _sweep(client) == 0 and client.removed == ["sc-1443-dark-mode"]
    assert _piece(client, b, 4)["state"] == "undone"


def test_undo_never_removes_a_session_this_batch_did_not_make(client):
    _grace(client, 0)
    b = _send(client)
    new = b["pieces"][3]
    # Ours went away and someone else's took the same title.
    client.live.pop("health-endpoint")
    client.make("health-endpoint", "someone-elses")
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], new["id"]))
    assert r.status_code == 200, r.text
    assert client.removed == []
    assert client.live["health-endpoint"]["lineage_id"] == "someone-elses"
    assert r.json()["piece"]["state"] == "undone"


def test_a_start_with_no_id_matches_only_a_session_made_after_it(client):
    # A same-titled session made an hour before the start is not ours.
    client.make("sc-1443-dark-mode", "older")
    client.live["sc-1443-dark-mode"]["created_at"] -= 3600
    b, held = _pick_ticket(client, "starting")
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    assert r.json()["piece"]["state"] == "stopping"
    assert _sweep(client) == 1 and client.removed == []
    assert client.live["sc-1443-dark-mode"]["lineage_id"] == "older"


def test_a_session_that_keeps_refusing_is_said_not_stopped(client):
    b, held = _pick_ticket(client, "starting")
    client.post("/api/dispatch/%s/%s/undo" % (b["id"], held["id"]))
    later = time.time() + client.rt.STOP_GIVE_UP_S + 60
    assert _sweep(client, now=later) == 0
    p = _piece(client, b, 4)
    assert p["state"] == "sent" and "could not be stopped" in p["undo_error"]
    assert pr.stops() == []


def test_moving_a_starting_session_away_stops_it_once_it_appears(client):
    b, held = _pick_ticket(client, "starting")
    r = client.post(
        "/api/dispatch/%s/%s/move" % (b["id"], held["id"]),
        json={"to": {"kind": "idea"}},
    )
    assert r.status_code == 200, r.text
    p = r.json()["piece"]
    assert p["to"]["kind"] == "idea" and p["state"] == "sent"
    assert p["stopping"]["session"] == "sc-1443-dark-mode"
    client.starting.clear()
    client.make("sc-1443-dark-mode", "lin-late")
    assert _sweep(client) == 0 and client.removed == ["sc-1443-dark-mode"]
    p = _piece(client, b, 4)
    assert p["state"] == "sent" and "stopping" not in p


# --- The no-model split keeps what belongs together ------------------------- #
def test_a_stack_trace_stays_with_its_thought():
    text = (
        "Fix the crash in csv-export:\n"
        "Traceback (most recent call last):\n"
        '  File "export.py", line 3, in <module>\n'
        "    main()\n"
        "ValueError: bad amount"
    )
    assert pr.sentences(text) == [text]
    pieces = pr.split(text, ROWS, ask=no_model)
    assert len(pieces) == 1 and pieces[0]["text"].endswith("ValueError: bad amount")


def test_a_fenced_block_stays_whole_and_the_next_thought_splits():
    text = (
        "Run this in billing-export\n```\nmake build\n\nmake test\n```\n"
        "Also update the docs."
    )
    got = pr.sentences(text)
    assert got == [
        "Run this in billing-export\n```\nmake build\n\nmake test\n```",
        "Update the docs.",
    ]


def test_a_list_after_a_colon_and_a_carried_line_stay_together():
    assert pr.sentences(
        "Clean up worker-api:\n- remove the old flag\n- rename the queue"
    ) == ["Clean up worker-api:\n- remove the old flag\n- rename the queue"]
    assert pr.sentences(
        "Make the export faster\nbecause the nightly job times out"
    ) == ["Make the export faster\nbecause the nightly job times out"]
    assert pr.sentences("Add a retry:\n    for i in range(3):\n        go()") == [
        "Add a retry:\n    for i in range(3):\n        go()"
    ]


def test_separate_lines_still_split():
    assert pr.sentences("Fix the login bug\nUpdate the readme\n- add a badge") == [
        "Fix the login bug",
        "Update the readme",
        "- add a badge",
    ]


def test_a_long_message_keeps_its_rest_for_the_person(client):
    lines = ["Fix thing number %d in csv-export." % i for i in range(1, 16)]
    client.state["ask"] = no_model
    _grace(client, 5)
    b = _send(client, " ".join(lines))
    ps = b["pieces"]
    assert len(ps) == pr.PIECES_MAX == 12
    rest = ps[-1]
    assert rest["state"] == "held" and rest["to"] is None
    assert "the rest waits here" in rest["why"]
    # Nothing is dropped: every thought is in some piece.
    joined = "\n".join(p["text"] for p in ps)
    for i in range(1, 16):
        assert "thing number %d " % i in joined
    assert rest["text"].startswith("Fix thing number 12")


def test_a_piece_from_before_ids_is_not_removed_blind(client):
    _grace(client, 0)
    b = _send(client)
    new = b["pieces"][3]
    # A piece written before the create's id was kept: {session} only.
    pr.settle(b["id"], new["id"], "sent", result={"session": "health-endpoint"})
    r = client.post("/api/dispatch/%s/%s/undo" % (b["id"], new["id"]))
    assert r.status_code == 409 and client.removed == []
    assert "not removed blind" in r.json()["error"]
    p = _piece(client, b, 3)
    assert p["state"] == "sent" and "not removed blind" in p["undo_error"]


def test_a_message_sent_again_with_its_id_goes_once(client):
    """The iPhone app repeats a held message whose answer it never saw."""
    c = client[0] if isinstance(client, tuple) else client
    assert c.get("/api/dispatch").json()["request_ids"] is True
    body = {"text": "tell api-auth to add tests", "request_id": "held-0001-abcd"}
    first = c.post("/api/dispatch", json=body).json()
    again = c.post("/api/dispatch", json=body).json()
    assert again["replayed"] is True
    assert again["batch"]["id"] == again["batch_id"] == first["batch"]["id"]
    assert len(c.get("/api/dispatch").json()["batches"]) == 1
    # The same words under another id, or none, are another message.
    c.post("/api/dispatch", json=dict(body, request_id="held-0002-abcd"))
    c.post("/api/dispatch", json={"text": body["text"]})
    assert len(c.get("/api/dispatch").json()["batches"]) == 3
    bad = c.post("/api/dispatch", json=dict(body, request_id="no spaces please"))
    assert bad.status_code == 400


def test_a_cleared_list_still_knows_the_ids_it_had():
    pieces = [{"text": "x", "to": None}]
    first = pr.new_batch("x", pieces, 0, "ann", request_id="held-0003-abcd")
    pr.clear_batches()
    pr.set_ask_first(True)  # another write of the same file keeps them
    assert pr.seen_request("held-0003-abcd", "ann") == first["id"]
    with pytest.raises(pr.RepeatedRequest):
        pr.new_batch("x", pieces, 0, "ann", request_id="held-0003-abcd")
    # Another person's id is their own.
    assert pr.seen_request("held-0003-abcd", "bob") == ""


def test_new_work_runs_in_the_project_you_are_in(monkeypatch):
    """The top box sends ``here`` (the session in focus): a piece no
    project is named for starts in that session's project, not in General."""
    from backend.web.core import work_place
    from backend.web.routes import dispatch as rt

    monkeypatch.setattr(
        rt, "_guess", lambda t: {"kind": "general", "path": "", "name": "General"}
    )
    here = work_place.project_of("api-auth", ROWS)
    assert here["path"] == "/w/acme-api"
    [p] = rt._split("build a weather station dashboard", ROWS, [], {}, here=here)
    assert p["to"]["kind"] == "new" and p["to"]["repo_path"] == "/w/acme-api"
    [p] = rt._split("build a weather station dashboard", ROWS, [], {})
    assert p["to"]["kind"] == "new" and "repo_path" not in p["to"]


# --------------------------------------------------------------------------- #
# No here (the phone, the Dispatch panel): the likely project, not General
# --------------------------------------------------------------------------- #
ONLY = {
    "kind": "repo",
    "path": "/w/acme-api",
    "name": "acme-api",
    "why": "your only project",
}


def _general(why):
    return lambda t: {"kind": "general", "path": "", "name": "General", "why": why}


def test_with_no_here_work_with_no_clue_starts_in_the_likely_project(monkeypatch):
    from backend.web.core.repo_guess import NOTHING_WHY
    from backend.web.routes import dispatch as rt

    monkeypatch.setattr(rt, "_guess", _general(NOTHING_WHY))
    [p] = rt._split("build a weather station dashboard", ROWS, [], {}, likely=ONLY)
    assert p["to"]["kind"] == "new" and p["to"]["repo_path"] == "/w/acme-api"


def test_with_no_here_text_plainly_not_about_code_stays_in_general(monkeypatch):
    from backend.web.routes import dispatch as rt

    monkeypatch.setattr(rt, "_guess", _general("a general question"))
    [p] = rt._split("how do I free up disk space", ROWS, [], {}, likely=ONLY)
    # A question never starts a session (brief w130): held, with Ask how
    # something works offered beside it; a new session it may offer runs in
    # General.
    assert p["to"] is None and p.get("offer_help") is True
    assert all("repo_path" not in c for c in p["choices"] if c["kind"] == "new")


def test_the_route_hands_the_likely_project_to_the_split_only_without_here(
    client, monkeypatch
):
    from backend.web.routes import dispatch as rt

    seen = []

    def split(text, rows, tickets, settings, **kw):
        seen.append(kw)
        return pr.split(
            text,
            rows,
            ask=model_says(MODEL_ANSWER),
            tickets=tickets,
            settings=settings,
            guess=guess,
        )

    monkeypatch.setattr(rt, "_split", split)
    monkeypatch.setattr(rt, "_likely", lambda rows: ONLY)
    client.post("/api/dispatch", json={"text": "build a weather station dashboard"})
    client.post(
        "/api/dispatch", json={"text": "build a weather dashboard", "here": "api-auth"}
    )
    assert seen[0] == {"likely": ONLY}
    assert list(seen[1]) == ["here"] and seen[1]["here"]["path"] == "/w/acme-api"


# --------------------------------------------------------------------------- #
# D4: each line's place can be changed before Send, and the split the
# person saw is what is sent
# --------------------------------------------------------------------------- #
#: Two lines the model would take as one thought ("merges two lines").
TWO_LINES = "Add a /health endpoint that returns the build version.\nDark mode for the invoice pdf"
MERGED = json.dumps(
    {
        "pieces": [
            {
                "text": "Add a /health endpoint that returns the build version, "
                "and dark mode for the invoice pdf",
                "place": "billing-export",
                "confidence": "high",
                "why": "both about the API",
            }
        ]
    }
)
REWORDED = json.dumps(
    {
        "pieces": [
            {
                "text": "Expose a health route reporting the build.",
                "place": "csv-export",
                "confidence": "high",
                "why": "x",
            },
            {
                "text": "Invoices in dark mode.",
                "place": "billing-export",
                "confidence": "high",
                "why": "x",
            },
        ]
    }
)


def _as_seen(*lines):
    """The pieces a top box sends: each previewed line, with its place."""
    return [dict(quote=q, **extra) for q, extra in lines]


@pytest.mark.parametrize("model", [MERGED, REWORDED], ids=["merges", "rewords"])
def test_the_split_the_person_saw_is_sent_as_it_is(client, model):
    # A model that merges the two lines, or rewords them, is never asked: a
    # line whose place was changed by hand goes where it was sent.
    ask = model_says(model)
    client.state["ask"] = ask
    _grace(client, 0)
    b = _send(
        client,
        TWO_LINES,
        pieces=_as_seen(
            (
                "Add a /health endpoint that returns the build version.",
                {"to": {"kind": "session", "title": "api-auth"}, "picked": True},
            ),
            ("Dark mode for the invoice pdf", {"to": {"kind": "idea"}}),
        ),
    )
    assert ask.seen == []
    got = [
        (p["quote"], p["to"]["kind"], p["to"].get("title"), p["how"])
        for p in b["pieces"]
    ]
    assert got == [
        (
            "Add a /health endpoint that returns the build version.",
            "session",
            "api-auth",
            "picked",
        ),
        ("Dark mode for the invoice pdf", "idea", None, "preview"),
    ]
    assert [p["state"] for p in b["pieces"]] == ["sent", "sent"]
    assert client.sent[-1] == (
        "api-auth",
        "Add a /health endpoint that returns the build version.",
    )


def test_two_identical_lines_keep_their_own_picks(client):
    client.state["ask"] = model_says(MERGED)
    _grace(client, 0)
    b = _send(
        client,
        "Pull main.\nPull main.",
        pieces=_as_seen(
            (
                "Pull main.",
                {"to": {"kind": "session", "title": "api-auth"}, "picked": True},
            ),
            (
                "Pull main.",
                {"to": {"kind": "session", "title": "flaky-ci"}, "picked": True},
            ),
        ),
    )
    assert [p["to"]["title"] for p in b["pieces"]] == ["api-auth", "flaky-ci"]
    assert sorted(t for t, _ in client.sent[-2:]) == ["api-auth", "flaky-ci"]


def test_a_line_without_a_place_is_placed_on_its_own_never_split_again(client):
    ask = model_says(MERGED)
    client.state["ask"] = ask
    b = _send(
        client,
        TWO_LINES + "\nTell flaky-ci to retry. And log the seed",
        pieces=_as_seen(
            (
                "Add a /health endpoint that returns the build version.",
                {"to": {"kind": "idea"}, "picked": True},
            ),
            ("Dark mode for the invoice pdf", {}),
            ("Tell flaky-ci to retry. And log the seed", {}),
        ),
    )
    assert ask.seen == []
    assert len(b["pieces"]) == 3
    assert b["pieces"][2]["quote"] == "Tell flaky-ci to retry. And log the seed"
    assert b["pieces"][2]["to"]["title"] == "flaky-ci"


def test_a_picked_place_that_cannot_be_sends_nothing(client):
    _grace(client, 0)
    r = client.post(
        "/api/dispatch",
        json={
            "text": TWO_LINES,
            "pieces": _as_seen(
                (
                    "Add a /health endpoint that returns the build version.",
                    {"to": {"kind": "idea"}, "picked": True},
                ),
                (
                    "Dark mode for the invoice pdf",
                    {"to": {"kind": "session", "title": "nobody"}, "picked": True},
                ),
            ),
        },
    )
    assert r.status_code == 400 and "No session is called nobody" in r.text
    assert client.sent == []
    for bad in ("api-auth", [], [{"quote": ""}], [{"quote": "x", "to": "idea"}]):
        r = client.post("/api/dispatch", json={"text": "Fix the login", "pieces": bad})
        assert r.status_code == 400, bad
    # A pick past what one message carries would be folded into the rest.
    many = [{"quote": "Line %d" % i} for i in range(14)]
    many[13]["to"] = {"kind": "idea"}
    r = client.post("/api/dispatch", json={"text": "x", "pieces": many})
    assert r.status_code == 400 and "11 thoughts at a time" in r.text


def test_a_batch_that_all_went_says_so_plainly():
    """Newcomer judge 5 read "1 thought · 1 sent" twice."""
    assert pr.batch_head({"pieces": [{"state": "sent"}]}) == "Sent"
    assert pr.batch_head({"pieces": [{"state": "queued"}] * 3}) == "All 3 sent"
    # Anything held or failed keeps the counts.
    held = {"pieces": [{"state": "sent"}, {"state": "held"}]}
    assert pr.batch_head(held) == "2 thoughts · 1 sent · 1 needs you"


def test_a_near_name_is_not_you_named_it():
    """Newcomer judge 5 typed @add-dark-mod-tog and read "You named
    add-dark-mode-toggle.": a match on what was typed says so."""
    exact = pr._by_name("@flaky-ci fix the picker test", ROWS)
    assert exact["why"] == "You named flaky-ci."
    same = pr._by_name("@FLAKY-CI fix the picker test", ROWS)
    assert same["why"] == "You named flaky-ci."
    near = pr._by_name("@flaky fix the picker test", ROWS)
    assert near is not None and near["to"]["title"] == "flaky-ci"
    assert near["why"] == "Closest to “flaky”: flaky-ci."


# --------------------------------------------------------------------------- #
# Judge 5 daily 2: shared words never send into a session that waits on you
# or is mid-turn; the phone sees where each thought goes before Send.
# --------------------------------------------------------------------------- #
JUDGE5 = "Add a CSV header row test for the invoices export"


def _waiting_rows():
    return [
        dict(r, asking={"kind": "permission"}) if r["title"] == "billing-export" else r
        for r in ROWS
        if r["title"] != "csv-export"
    ]


def test_a_task_for_a_waiting_session_waits_behind_its_question():
    rows = _waiting_rows()
    # Idle, the words send it there (as before).
    idle = [dict(r, asking=None) for r in rows]
    [p] = pr.split(JUDGE5, idle, ask=no_model, settings={"model": "words"}, guess=guess)
    # Idle, three words of its name and task: sure, it goes (w155).
    assert p["to"] == {"kind": "session", "title": "billing-export"}
    # Waiting on a permission: never typed into its question (judge 5), nor
    # a second session for its work. Words that open new work ("Add a…")
    # are not sure enough to send: held, billing-export first, and picked it
    # waits behind the question (busy is a note, wave 1.36).
    [p] = pr.split(JUDGE5, rows, ask=no_model, settings={"model": "words"}, guess=guess)
    assert p["to"] is None
    assert _bare(p["choices"][0]) == {
        "kind": "session",
        "title": "billing-export",
        "wait": "question",
    }
    assert p["choices"][-1]["kind"] == "new"
    assert p["why"].startswith("billing-export is waiting on you")
    # A follow-up on its work waits behind its question (wave 1.28 round 2).
    follow = "The CSV invoices export should include the tax column."
    [p] = pr.split(follow, rows, ask=no_model, settings={"model": "words"}, guess=guess)
    # Sure (its name and task), it goes and waits behind the question.
    assert p["to"] == {
        "kind": "session",
        "title": "billing-export",
        "wait": "question",
    }
    assert p["why"].endswith(
        "billing-export is waiting on you; this waits behind its question."
    )
    # Mid-turn: it gets it next.
    working = [
        dict(r, activity="working") if r["title"] == "billing-export" else r
        for r in idle
    ]
    [p] = pr.split(
        follow, working, ask=no_model, settings={"model": "words"}, guess=guess
    )
    assert p["to"] == {"kind": "session", "title": "billing-export", "wait": "turn"}
    assert p["why"].endswith("billing-export is working; it gets this next.")


def test_the_preview_places_like_a_send_and_sends_nothing(client, monkeypatch):
    c = client
    monkeypatch.setattr(c.rt, "_session_rows", lambda request: _waiting_rows())

    asked = []

    def model(prompt):
        asked.append(prompt)
        raise RuntimeError("no model")

    c.state["ask"] = model
    before = len(c.get("/api/dispatch").json()["batches"])
    r = c.post("/api/dispatch/preview", json={"text": JUDGE5})
    assert r.status_code == 200, r.text
    [p] = r.json()["pieces"]
    assert p["to"] is None  # held: new work, and billing-export waits on you
    assert {"kind": "session", "title": "billing-export", "wait": "question"} in [
        _bare(c) for c in p["choices"]
    ]
    assert "waiting on you" in p["why"]
    assert c.sent == [] and c.created == [] and c.armed == []
    assert len(c.get("/api/dispatch").json()["batches"]) == before
    assert c.post("/api/dispatch/preview", json={"text": "  "}).status_code == 400
    # Asked at every pause in typing: it never starts an agent to decide.
    assert asked == []


def test_a_new_piece_says_why_in_plain_words():
    """Judge 9, finding 6: "New work no session is on." read as a stray
    phrase; the default reason is a plain sentence."""
    answer = json.dumps(
        {
            "pieces": [
                {
                    "text": "Add a /health endpoint to acme-api that returns the build version.",
                    "place": "new",
                    "confidence": "high",
                    "why": "",
                }
            ]
        }
    )
    (piece,) = pr.split(
        "Add a /health endpoint to acme-api that returns the build version.",
        ROWS,
        ask=model_says(answer),
        guess=guess,
    )
    assert piece["to"]["kind"] == "new"
    assert piece["why"] == "New work: no session has it yet."
    assert (
        "New work no session is on." not in open(pr.__file__, encoding="utf-8").read()
    )


def test_the_preview_carries_the_kind_rows_to_the_page(client, monkeypatch):
    """brief w130: a command, a status question and a reminder reach the top
    box and the phone with what their rows need (ask, command, look, due)."""
    c = client
    monkeypatch.setattr(c.rt, "_session_rows", lambda request: _waiting_rows())
    c.state["ask"] = lambda prompt: (_ for _ in ()).throw(RuntimeError("no model"))
    r = c.post("/api/dispatch/preview", json={"text": "restart billing-export"})
    [p] = r.json()["pieces"]
    assert p["to"] is None and p["ask"] == "command"
    assert p["command"] == {"verb": "restart", "title": "billing-export"}
    r = c.post("/api/dispatch/preview", json={"text": "is billing-export done yet?"})
    [p] = r.json()["pieces"]
    assert p["ask"] == "status" and p["look"] == "billing-export"
    r = c.post(
        "/api/dispatch/preview",
        json={"text": "remind me tomorrow at 9 to call the bank"},
    )
    [p] = r.json()["pieces"]
    assert p["to"]["kind"] == "remind" and p["to"]["due"].endswith("T09:00")
    assert c.sent == [] and c.created == []
