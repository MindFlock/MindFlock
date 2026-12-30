"""The Router (core.prompt_router, routes/router.py): one box that sends each
prompt to the session it belongs to. Never a real model: every ``route`` call
here passes its own ``ask``."""

from __future__ import annotations

import json
import os

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.web.core import prompt_router as pr

ROWS = [
    {
        "title": "sitecheck-bot7",
        "repo": "sitecheck",
        "branch": "emandel/redirects",
        "task_headline": "Fix login redirect loop",
        "last_turn": "The redirect now stops after one hop.",
        "activity_since": 30,
    },
    {
        "title": "login-fix",
        "repo": "app",
        "task_headline": "Fix the OAuth login button",
        "activity_since": 20,
    },
    {
        "title": "voice-pronounce",
        "repo": "app",
        "task_headline": "Shape spoken text for TTS",
        "activity_since": 10,
    },
    {"title": "docs", "repo": "app", "task_headline": "Write the docs site"},
]


def no_model(prompt):
    raise RuntimeError("no model in tests")


def model_says(answer):
    seen = []

    def ask(prompt):
        seen.append(prompt)
        return answer

    ask.seen = seen
    return ask


# --------------------------------------------------------------------------- #
# Step 1: a name
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text, target, body",
    [
        ("@login-fix run the tests", "login-fix", "Run the tests"),
        ("@login-fix: run the tests", "login-fix", "Run the tests"),
        ("tell sitecheck to rebase on main", "sitecheck-bot7", "Rebase on main"),
        ("Please ask docs: add a FAQ", "docs", "Add a FAQ"),
        ("for the voice session: try again", "voice-pronounce", "Try again"),
        ("docs: add a page about routes", "docs", "Add a page about routes"),
        ("tell login fix to push", "login-fix", "Push"),
    ],
)
def test_a_named_session_wins_without_a_model(text, target, body):
    out = pr.route(text, ROWS, ask=model_says("never asked"))
    assert out["how"] == "name"
    assert out["target"] == target
    assert out["confidence"] == "high"
    assert out["text"] == body
    assert out["choices"][0] == target
    assert len(out["choices"]) <= pr.CHOICES_MAX


def test_naming_does_not_call_the_model():
    ask = model_says('{"pick": "docs", "confidence": "high"}')
    pr.route("@login-fix go", ROWS, ask=ask)
    assert ask.seen == []


def test_a_colon_needs_the_whole_name_start():
    # "Note: …" names no session: the colon form is strict, so it falls
    # through to the model / words.
    assert pr.addressed("Note: the bug is in login", ROWS) is None


def test_a_name_two_sessions_share_is_low_and_lists_both():
    rows = ROWS + [{"title": "login-fix-2", "repo": "app"}]
    out = pr.route("@login run it", rows, ask=no_model)
    assert out["confidence"] == "low"
    assert {"login-fix", "login-fix-2"} <= set(out["choices"])
    assert out["text"] == "Run it"


def test_pending_hidden_and_quiet_rows_are_not_candidates_but_remote_ones_are():
    rows = [
        {"title": "a"},
        {"title": "mac::b", "device": "mac", "display_title": "b"},
        {"title": "c", "pending": True},
        {"title": "d", "hidden_by": "verify"},
        {"title": "e", "quiet": True},
        {"title": "peer::f", "device": "peer", "remote_peer": True},
    ]
    got = pr.candidates(rows)
    # Wave 1.35: a session on another computer is one like the rest, called
    # by its own name; a peer link's is that person's.
    assert [r["title"] for r in got] == ["a", "mac::b"]
    assert got[1]["name"] == "b"
    assert "name" not in rows[1]  # the caller's row is not changed


def test_a_quiet_remote_twin_is_no_candidate():
    rows = [
        {"title": "b"},
        {"title": "mac::b", "device": "mac", "device_quiet": True},
        {"title": "mac::c", "device": "mac", "device_quiet": True},
    ]
    assert [r["title"] for r in pr.candidates(rows)] == ["b", "mac::c"]


# --------------------------------------------------------------------------- #
# Step 2: the model
# --------------------------------------------------------------------------- #
def test_the_model_pick_is_used_with_its_reason():
    ask = model_says(
        'Sure: {"pick": "voice-pronounce", "confidence": "high", '
        '"why": "it is about speech", "others": ["docs", "nope"]}'
    )
    out = pr.route("make the numbers read aloud right", ROWS, ask=ask)
    assert out["how"] == "model"
    assert out["target"] == "voice-pronounce"
    assert out["confidence"] == "high"
    assert out["reason"] == "it is about speech"
    assert out["choices"][:2] == ["voice-pronounce", "docs"]
    assert len(out["choices"]) == 3
    # The prompt describes each session: title, repo, branch, task, reply tail.
    p = ask.seen[0]
    assert '"title": "sitecheck-bot7"' in p and '"repo": "sitecheck"' in p
    assert "emandel/redirects" in p and "Fix login redirect loop" in p
    assert "stops after one hop" in p
    assert "make the numbers read aloud right" in p


def test_the_model_may_say_new():
    out = pr.route(
        "build a weather app",
        ROWS,
        ask=model_says('{"pick": "new", "confidence": "high"}'),
    )
    assert out["new"] is True and out["target"] is None
    # A new session always asks first.
    assert out["confidence"] == "low"


@pytest.mark.parametrize(
    "raw",
    ["not json", '{"pick": "ghost"}', "[1, 2]", '{"pick": ""}', ""],
)
def test_an_unusable_answer_falls_back_to_words(raw):
    out = pr.route("make the TTS pronounce numbers", ROWS, ask=model_says(raw))
    assert out["how"] == "words"
    assert out["target"] == "voice-pronounce"


def test_a_model_failure_falls_back_to_words():
    out = pr.route("make the TTS pronounce numbers", ROWS, ask=no_model)
    assert out["how"] == "words"
    assert out["target"] == "voice-pronounce"
    assert out["confidence"] == "high"
    # The reason is a fact a person can check (wave 1.36): its task.
    assert out["reason"] == "It works on “Shape spoken text for TTS”"


def test_parse_answer_matches_titles_case_blind():
    got = pr.parse_answer('{"pick": "DOCS", "confidence": "HIGH"}', ROWS)
    assert got["target"] == "docs" and got["confidence"] == "high"


def test_the_real_model_is_never_run_under_tests():
    with pytest.raises(RuntimeError):
        pr.ask_model("hello")


# --------------------------------------------------------------------------- #
# Step 3: words
# --------------------------------------------------------------------------- #
def test_a_word_every_session_shares_names_none():
    # "app" is the repo of three of four sessions: it points at no one.
    out = pr.route("build a weather app", ROWS, ask=no_model)
    assert out["new"] is True
    assert out["target"] is None
    assert out["confidence"] == "low"
    assert len(out["choices"]) == 3


def test_a_close_call_is_low_confidence():
    rows = [
        {"title": "a", "task_headline": "Fix the login page"},
        {"title": "b", "task_headline": "Fix the login API"},
        {"title": "c", "task_headline": "Write docs"},
    ]
    out = pr.route("the login is broken", rows, ask=no_model)
    assert out["confidence"] == "low"
    assert set(out["choices"][:2]) == {"a", "b"}


# The newcomer judge (N1): "Update the dependencies and run the tests" went
# by default to write-tests-delete-button, on the one word "tests".
FLEET = [
    {"title": "add-dark-mode-toggle", "task_headline": "Add dark mode toggle"},
    {
        "title": "write-tests-delete-button",
        "task_headline": "Write tests for delete button",
    },
    {
        "title": "make-tiny-todo-list-web-page",
        "task_headline": "Make tiny todo list web page",
    },
    {"title": "add-footer-year", "task_headline": "Add footer with year"},
]


def test_one_rare_shared_word_is_never_a_sure_match():
    # "tests" is a word every task says (COMMON_WORDS): it names no session,
    # so the task starts a new one; the session is still a choice.
    out = pr.route("Update the dependencies and run the tests", FLEET, ask=no_model)
    assert out["target"] is None
    assert out["new"] is True
    assert out["confidence"] == "low"
    assert "write-tests-delete-button" in out["choices"]


def test_two_shared_common_words_are_no_match():
    """D4: "write, api" sent a new task for acme-api into usage-report. Words
    every task says never tie a task to a session: a new one starts."""
    rows = [
        {
            "title": "usage-report",
            "repo": "acme-api",
            "task_headline": "Write monthly usage report query",
        },
        {"title": "release-notes", "repo": "acme-web", "task_headline": "Draft notes"},
    ]
    out = pr.route("Write the rate limit for the api", rows, ask=no_model)
    assert out["target"] is None
    assert out["new"] is True
    # One telling word ("usage") still offers it, never as the default.
    out = pr.route("Write the usage alerts for the api", rows, ask=no_model)
    assert out["target"] == "usage-report"
    assert out["confidence"] == "low"


def test_two_shared_words_are_a_sure_match():
    out = pr.route("the delete button tests flake", FLEET, ask=no_model)
    assert out["target"] == "write-tests-delete-button"
    assert out["confidence"] == "high"


def test_overlap_is_stable_and_best_first():
    ranked = pr.overlap("redirect loop", ROWS)
    assert ranked[0][1]["title"] == "sitecheck-bot7"
    assert [r["title"] for s, r in ranked[1:]] == [
        "login-fix",
        "voice-pronounce",
        "docs",
    ]


def test_no_sessions_and_no_text():
    assert pr.route("hi", [], ask=no_model)["new"] is True
    assert pr.route("  ", ROWS, ask=no_model)["target"] is None


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #
def test_the_store_is_redirected_under_pytest():
    assert "router.json" in pr.store_path()
    assert not pr.store_path().startswith(os.path.expanduser("~/.mindflock"))


def test_record_correct_cap_and_settings(monkeypatch):
    a = pr.record(
        {"text": "one", "target": "docs", "how": "words", "status": "sent"}, now=1.0
    )
    b = pr.record(
        {"text": "one", "target": "login-fix", "corrects": a["id"], "status": "sent"}
    )
    st = pr.state()
    assert [i["id"] for i in st["items"]] == [a["id"], b["id"]]
    assert st["items"][0]["wrong"] is True
    assert st["items"][1]["corrects"] == a["id"]
    assert st["ask_first"] is False
    assert pr.set_ask_first(True)["ask_first"] is True
    assert pr.state()["ask_first"] is True
    monkeypatch.setattr(pr, "HISTORY_MAX", 3)
    for n in range(5):
        pr.record({"text": str(n)})
    assert [i["text"] for i in pr.state()["items"]] == ["2", "3", "4"]
    assert pr.clear()["items"] == []
    assert pr.state()["ask_first"] is True


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    from backend.web import server
    from backend.web.routes import router as rt

    monkeypatch.setattr(rt, "_session_rows", lambda request: ROWS)
    monkeypatch.setattr(
        rt, "_route", lambda text, rows: pr.route(text, rows, ask=no_model)
    )
    monkeypatch.setattr(
        rt,
        "_guess",
        lambda text: {"kind": "repo", "path": "/r/app", "name": "app", "why": "named"},
    )
    sent = []

    async def fake_send(title, payload, request=None):
        sent.append((title, payload))
        if title == "busy":
            return JSONResponse({"sent": False, "queued": True, "submitted": False})
        if title == "ghost":
            return JSONResponse({"error": "no such session"}, status_code=404)
        return JSONResponse({"sent": True, "submitted": True})

    monkeypatch.setattr(server, "instance_send", fake_send)
    created = []

    async def fake_create(payload, person=""):
        created.append(payload)
        if payload.get("title") == "low-memory" and not payload.get("start_anyway"):
            return JSONResponse(
                {"memory_confirm": True, "message": "Memory is low"}, status_code=409
            )
        return JSONResponse({"title": payload["title"]}, status_code=202)

    monkeypatch.setattr(rt._session_create, "create_requested", fake_create)
    monkeypatch.setattr(rt._session_create, "free_title", lambda base: base)
    c = TestClient(server.app)
    c.sent, c.created = sent, created
    return c


def test_route_previews_and_sends_nothing(client):
    r = client.post("/api/router/route", json={"text": "@docs add a FAQ"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["target"] == "docs" and body["confidence"] == "high"
    assert "repo" not in body  # sure picks skip the guess
    assert client.sent == []
    low = client.post("/api/router/route", json={"text": "build a weather app"}).json()
    assert low["new"] is True and low["repo"]["path"] == "/r/app"
    assert client.post("/api/router/route", json={"text": " "}).status_code == 400


def test_send_goes_through_instance_send_dialog_safe(client):
    r = client.post(
        "/api/router/send",
        json={
            "text": "Add a FAQ",
            "target": "docs",
            "how": "name",
            "reason": "You named it.",
        },
    )
    assert r.status_code == 200, r.text
    assert client.sent == [("docs", {"text": "Add a FAQ", "dialog_safe": True})]
    item = r.json()["item"]
    assert (
        item["status"] == "sent" and item["target"] == "docs" and item["how"] == "name"
    )
    queued = client.post(
        "/api/router/send", json={"text": "x", "target": "busy"}
    ).json()
    assert queued["item"]["status"] == "queued"
    hist = client.get("/api/router").json()
    assert [i["target"] for i in hist["items"]] == ["docs", "busy"]


def test_a_failed_send_is_recorded_with_its_status(client):
    r = client.post("/api/router/send", json={"text": "x", "target": "ghost"})
    assert r.status_code == 404
    assert r.json()["item"]["status"] == "failed"
    assert "no such session" in r.json()["item"]["error"]


def test_wrong_one_resend_marks_the_first(client):
    first = client.post(
        "/api/router/send", json={"text": "x", "target": "docs"}
    ).json()["item"]
    client.post(
        "/api/router/send",
        json={"text": "x", "target": "login-fix", "corrects": first["id"]},
    )
    items = client.get("/api/router").json()["items"]
    assert items[0]["wrong"] is True and items[1]["corrects"] == first["id"]


def test_new_starts_a_session_named_from_the_task(client):
    r = client.post(
        "/api/router/send",
        json={
            "text": "Build a weather app",
            "new": True,
            "repo_path": "/r/app",
            "from_main": True,
        },
    )
    assert r.status_code == 200, r.text
    assert client.created[-1] == {
        "title": "build-weather-app",
        "prompt": "Build a weather app",
        "repo_path": "/r/app",
        "from_main": True,
    }
    assert r.json()["item"]["status"] == "started"
    assert r.json()["item"]["target"] == "build-weather-app"
    client.post("/api/router/send", json={"text": "fix it", "new": True})
    assert client.created[-1]["guess_place"] is True


def test_low_memory_asks_first_and_records_nothing(client):
    r = client.post("/api/router/send", json={"text": "low memory", "new": True})
    assert r.status_code == 409 and r.json()["result"]["memory_confirm"] is True
    assert client.get("/api/router").json()["items"] == []
    r = client.post(
        "/api/router/send",
        json={"text": "low memory", "new": True, "start_anyway": True},
    )
    assert r.status_code == 200


@pytest.mark.parametrize(
    "body",
    [{"text": ""}, {"text": "x"}, {"text": "x", "target": "docs", "new": True}],
)
def test_send_needs_text_and_one_destination(client, body):
    assert client.post("/api/router/send", json=body).status_code == 400


def test_settings_and_clear(client):
    assert (
        client.post("/api/router/settings", json={"ask_first": "yes"}).status_code
        == 400
    )
    assert (
        client.post("/api/router/settings", json={"ask_first": True}).json()[
            "ask_first"
        ]
        is True
    )
    client.post("/api/router/send", json={"text": "x", "target": "docs"})
    assert client.delete("/api/router").json()["items"] == []
    assert client.get("/api/router").json()["ask_first"] is True


def test_history_file_is_json_in_the_tmp_store(client):
    client.post("/api/router/send", json={"text": "x", "target": "docs"})
    with open(pr.store_path()) as f:
        assert json.load(f)["items"][0]["target"] == "docs"


def test_a_rename_follows_the_history():
    a = pr.record({"text": "one", "target": "old-name"})
    pr.record({"text": "two", "target": "someone-else"})
    assert pr.rename_session("old-name", "new-name") == 1
    items = {i["id"]: i for i in pr.state()["items"]}
    assert items[a["id"]]["target"] == "new-name"
    assert pr.rename_session("old-name", "x") == 0


# --- One message for several sessions ---------------------------------------- #
@pytest.mark.parametrize(
    "text",
    [
        "@api-auth @billing-export pull the latest main",
        "@api-auth, @billing-export: pull the latest main",
        "@api-auth and @billing-export pull the latest main",
    ],
)
def test_two_named_sessions_both_get_it(text):
    """ "@api-auth @billing-export pull the latest main" went to api-auth
    only, with "@billing-export" left inside the text."""
    rows = [{"title": "api-auth"}, {"title": "billing-export"}, {"title": "docs"}]
    out = pr.route(text, rows, ask=no_model)
    assert out["targets"] == ["api-auth", "billing-export"]
    assert out["target"] == "api-auth"
    assert out["text"] == "Pull the latest main"
    assert out["confidence"] == "high" and out["how"] == "name"
    assert out["reason"] == "You named them."


def test_a_wrong_name_among_several_sends_to_none():
    rows = [{"title": "api-auth"}, {"title": "billing-export"}]
    out = pr.route("@api-auth @nope pull the latest main", rows, ask=no_model)
    assert out["target"] is None and out["targets"] == [] and out["new"] is False
    assert out["confidence"] == "low"
    assert out["reason"] == "No session is called “nope”. Nothing was sent."
    assert out["choices"] == ["api-auth"]


# --------------------------------------------------------------------------- #
# The work box says when a session at its limit carries on (T-127, SPEC §8.5)
# --------------------------------------------------------------------------- #
NOW = 1_800_000_000.0


def _limited(title="login-fix", until=0.0, provider="claude", profile="work"):
    return dict(
        next(r for r in ROWS if r["title"] == title),
        activity="limit",
        provider=provider,
        profile_effective=profile,
        queue={"limited_until": until},
    )


def test_waits_note_uses_the_queues_hold_first():
    def no_reset(*a):
        raise AssertionError("asked the account while the queue knows")

    row = _limited(until=NOW + 600)
    note = pr.waits_note(row, NOW, reset_at=no_reset)
    from backend.web.core import usage_api

    assert note["until"] == NOW + 600
    assert note["line"] == (
        "login-fix waits until %s, when its account's limit resets."
        % usage_api.clock(NOW + 600)
    )


def test_waits_note_falls_back_to_the_sessions_own_account():
    asked = []

    def reset_at(agent, pid, now):
        asked.append((agent, pid))
        return NOW + 3600 if pid == "work" else None

    note = pr.waits_note(_limited(), NOW, reset_at=reset_at)
    assert asked == [("claude", "work")] and note["until"] == NOW + 3600
    # Not known: said plainly, no time promised.
    note = pr.waits_note(_limited(profile="spare"), NOW, reset_at=reset_at)
    assert note == {
        "title": "login-fix",
        "until": None,
        "line": "login-fix is at its usage limit and waits for it to reset.",
    }
    # Not at its limit: no note.
    assert pr.waits_note(ROWS[1], NOW) is None


def test_route_to_a_limited_session_carries_waits(monkeypatch):
    from backend.web.core import usage_api

    monkeypatch.setattr(usage_api, "limit_reset_at", lambda *a: None)
    rows = [r for r in ROWS if r["title"] != "login-fix"] + [_limited(until=9e12)]
    got = pr.route("@login-fix run the tests", rows, ask=no_model)
    assert got["target"] == "login-fix"
    assert [w["title"] for w in got["waits"]] == ["login-fix"]
    assert got["waits"][0]["until"] == 9e12
    # A session with room: no waits key at all.
    got = pr.route("@docs fix the typo", rows, ask=no_model)
    assert "waits" not in got


def test_limit_reset_at_reads_the_accounts_own_meter(tmp_path, monkeypatch):
    """usage_api.limit_reset_at: the cooling mark first, then a spent window
    in that account's own kept reading — file reads only."""
    from backend.providers import claude_usage_api as cu
    from backend.providers import profile_home as ph
    from backend.web.core import usage_api

    monkeypatch.setattr(ph, "cooling_until", lambda a, p, now=None: None)
    seen = []

    def stored(pid, now=None):
        seen.append(pid)
        return {
            "session": {"percent_used": 100, "end": NOW + 900},
            "weekly": {"percent_used": 40, "end": NOW + 9e4},
        }

    monkeypatch.setattr(cu, "stored_account_reading", stored)
    assert usage_api.limit_reset_at("claude", "work", NOW) == NOW + 900
    assert usage_api.limit_reset_at("claude", "default", NOW) == NOW + 900
    assert seen == ["work", ""]
    monkeypatch.setattr(ph, "cooling_until", lambda a, p, now=None: NOW + 60)
    assert usage_api.limit_reset_at("claude", "work", NOW) == NOW + 60
    monkeypatch.setattr(ph, "cooling_until", lambda a, p, now=None: None)
    monkeypatch.setattr(
        cu,
        "stored_account_reading",
        lambda pid, now=None: {"session": {"percent_used": 50}},
    )
    assert usage_api.limit_reset_at("claude", "work", NOW) is None
    assert usage_api.limit_reset_at("aider", "", NOW) is None


def test_clock_is_written_like_a_person():
    import time as _t

    at = _t.mktime((2026, 12, 24, 15, 40, 0, 0, 0, -1))
    from backend.web.core import usage_api

    assert usage_api.clock(at) == "3:40 pm"
    assert usage_api.clock(at - 15 * 3600) == "12:40 am"


# Judge 5 daily 2: "Add a CSV header row test for the invoices export" went
# into billing-export, which was waiting on a permission, on shared words.
BUSY_ROWS = [
    {"title": "billing-export", "task_headline": "Export invoices as CSV"},
    {"title": "docs-refresh", "task_headline": "Rewrite the guide"},
]


@pytest.mark.parametrize(
    "state, busy",
    [
        ({"asking": {"kind": "permission"}}, "waiting on you"),
        ({"activity": "clarify"}, "waiting on you"),
        ({"dialog": True}, "waiting on you"),
        ({"activity": "working"}, "in the middle of a turn"),
    ],
)
def test_shared_words_never_send_into_a_session_that_waits_or_works(state, busy):
    rows = [dict(BUSY_ROWS[0], **state), BUSY_ROWS[1]]
    text = "Add a CSV header row test for the invoices export"
    out = pr.route(text, rows, ask=no_model)
    # Never sent on words alone (low), and busy is a note, not a reason for a
    # second session for its work (wave 1.36): it stays the place, and a
    # pick of it waits for the turn or behind the question.
    assert out["new"] is False
    assert out["confidence"] == "low"
    assert out["target"] == "billing-export"
    assert out["busy"] == busy
    assert out["reason"].endswith("billing-export is %s." % busy)
    assert pr.busy_words(rows[0]) == busy


def test_an_idle_session_still_takes_shared_words_and_a_name_still_reaches_a_busy_one():
    text = "Add a CSV header row test for the invoices export"
    out = pr.route(text, BUSY_ROWS, ask=no_model)
    assert (out["target"], out["confidence"], out["new"]) == (
        "billing-export",
        "high",
        False,
    )
    assert pr.busy_words(BUSY_ROWS[0]) == ""
    busy = [dict(BUSY_ROWS[0], activity="working"), BUSY_ROWS[1]]
    named = pr.route("@billing-export add a CSV header row", busy, ask=no_model)
    assert (named["target"], named["confidence"]) == ("billing-export", "high")


def test_the_busy_reason_says_the_fact_and_the_state():
    rows = [dict(BUSY_ROWS[0], activity="working"), BUSY_ROWS[1]]
    out = pr.route(
        "Add a CSV header row test for the invoices export", rows, ask=no_model
    )
    assert out["reason"] == (
        "It works on “Export invoices as CSV”. billing-export is in the middle of a turn."
    )


def test_a_lookup_while_typing_never_starts_an_agent(monkeypatch):
    """The top box, New and the work box ask at every pause in typing; each
    one used to start an agent CLI that ran on for up to 15 s."""
    from backend.web.core import prompt_router as core
    from backend.web.routes import router as routes
    from backend.web.routes import work

    asked = []
    monkeypatch.setattr(core, "ask_model", lambda p: asked.append(p) or "{}")
    rows = [
        {"title": "billing-export", "status": "running", "repo": "acme-api"},
        {"title": "docs-refresh", "status": "running", "repo": "acme-web"},
    ]
    for ask in (routes._route, work._route):
        out = ask("the invoices export needs a header row", rows)
        assert out["how"] == "words"
    assert asked == []


@pytest.mark.parametrize(
    "text,to",
    [
        ("@login-page add a forgot password link", None),
        ("@auth-page add a link", None),
        ("@api-uath use the new error format", None),
        ("tell login page to add a link", None),
        ("@api-auth use it", "api-auth"),
        ("@auth use it", "api-auth"),
        ("@api use it", "api-auth"),
        ("@keeps-to-do add a title", "make-small-web-page-keeps-to-do"),
        ("tell the api auth session to use it", "api-auth"),
    ],
)
def test_a_typed_name_reaches_only_a_session_it_names(text, to):
    """One shared word made it "You named it" and sent it there."""
    rows = [
        {"title": "make-small-web-page-keeps-to-do", "status": "running"},
        {"title": "api-auth", "status": "running"},
    ]
    out = pr.route(text, rows, pr.words_only)
    if to:
        assert (out["target"], out["how"]) == (to, "name")
    else:
        assert out["how"] != "name" and out["confidence"] != "high"
    if text.startswith("@") and not to:
        assert out["target"] is None and out["new"] is False
        assert out["reason"].startswith("No session called ")
        assert set(out["choices"]) == {r["title"] for r in rows}
        assert pr.addressed_many("@api-auth " + text, rows)["missing"]
