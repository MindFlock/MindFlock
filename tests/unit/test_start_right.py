"""Start right (``core.start_right``, docs/flights.md "Start right"): Home's
field and a ticket start size the request; a small fix starts as before, a
feature is offered the interview way inside the usual Undo grace, and starts
on the built-in route ``builtin:startright`` (checks first, the route's own
review stop, a page that shows it working).

Sends go through the real Dispatch split and batches and Home's real routes
(``tests/unit/test_home.py``'s ``home``: never a real model, never a real
session). The sizing is measured on a written corpus
(``tests/fixtures/start_right_corpus.json``) and on a held-out set nobody
tuned against (``start_right_holdout.json``).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from backend.web.core import flights as F
from backend.web.core import prompt_router as pr
from backend.web.core import start_right as sr
from tests.unit.test_dispatch import _flush, client  # noqa: F401
from tests.unit.test_home import home  # noqa: F401
from tests.unit.test_mobile_pair import gate, store  # noqa: F401 — phone fixtures


@pytest.fixture(autouse=True)
def _someone_who_has_started_before(monkeypatch):
    # These are a returning person's starts; a new install's first sentence
    # has its own test at the end.
    from backend.web.routes import dispatch as routes

    monkeypatch.setattr(routes, "_first_start_due", lambda: False)


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SMALL = "fix the typo in the README install section"
FEATURE = "add a settings page where people can choose their notification channels"


def _items(name):
    return json.loads((FIXTURES / name).read_text())["items"]


# --------------------------------------------------------------------------- #
# Sizing
# --------------------------------------------------------------------------- #
def test_the_corpus_is_sized_right_and_fast(capsys):
    items = _items("start_right_corpus.json")
    assert len(items) >= 60
    assert sum(i["want"] == "small" for i in items) >= 30
    assert sum(i["want"] == "feature" for i in items) >= 30
    rep = sr.corpus_report(items)
    with capsys.disabled():
        print(
            "\nstart-right corpus: %(right)d/%(total)d right, %(small_called_feature)d "
            "small called feature, %(feature_called_small)d feature called small, "
            "%(ms_mean).4f ms mean, %(ms_max).4f ms max" % rep
        )
    assert rep["right"] >= 70, rep["misses"]
    assert rep["small_called_feature"] <= 1 and rep["feature_called_small"] <= 1
    assert rep["ms_mean"] < 1.0


def test_the_held_out_set_errs_only_toward_just_starting(capsys):
    """Written after the rules last changed, never used to change them: its
    misses are features that just start (as today), never a small fix held
    up by an interview."""
    rep = sr.corpus_report(_items("start_right_holdout.json"))
    with capsys.disabled():
        print(
            "\nstart-right held out: %(right)d/%(total)d right, "
            "%(small_called_feature)d small called feature, "
            "%(feature_called_small)d feature called small" % rep
        )
    assert rep["total"] >= 20
    assert rep["small_called_feature"] == 0
    assert rep["right"] >= 18


def test_the_fresh_held_out_lines_never_call_a_small_one_a_feature(capsys):
    """Eight lines written for update 5 by a writer who had not seen the
    rule; blind they scored 7/8 (see the fixture's "about")."""
    rep = sr.corpus_report(_items("start_right_holdout_fresh.json"))
    with capsys.disabled():
        print(
            "\nstart-right fresh held out: %(right)d/%(total)d right, "
            "%(small_called_feature)d small called feature, "
            "%(feature_called_small)d feature called small" % rep
        )
    assert rep["total"] == 8
    assert rep["small_called_feature"] == 0, rep["misses"]


def test_words_saying_it_is_small_count():
    """ "just the button, the theme already exists": the person says it is
    small, and unsure errs small. Saying a feature plainly stays a feature."""
    assert (
        sr.size(
            "can you add a dark-mode toggle to the existing header, just the "
            "button, the theme already exists"
        )["size"]
        == sr.SMALL
    )
    assert sr.size("add a dark-mode toggle to the header")["size"] == sr.FEATURE
    assert sr.size("Add dark mode")["size"] == sr.FEATURE


def test_sizing_calls_no_model_and_reads_no_disk(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no model, no process, no file on the typing path")

    monkeypatch.setattr(pr, "ask_model", boom)
    import builtins
    import subprocess

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(builtins, "open", boom)
    got = sr.size(FEATURE)
    assert got["size"] == sr.FEATURE and got["ms"] < 5
    src = Path(sr.__file__).read_text()
    assert "prompt_router" not in src and "ask_model" not in src


def test_the_reason_fits_on_one_line_under_the_offer():
    got = sr.size("add an admin area with three screens and a new setting for roles")
    assert got["why"] == "This looks like a feature: three screens and a setting"
    got = sr.size(FEATURE)
    assert got["why"].startswith("This looks like a feature: ")
    assert "screen" in got["why"] and "setting" in got["why"]
    assert "\n" not in got["why"] and len(got["why"]) <= 80
    assert sr.size(SMALL)["size"] == sr.SMALL
    # A project's name is not a part: "acme-api" is no API.
    assert "connection" not in sr.size("rename getUser in acme-api")["why"]


def test_a_ticket_type_counts_more_than_its_title():
    assert sr.size("Saved searches", {"type": "feature"})["size"] == sr.FEATURE
    assert sr.size("Saved searches", {"type": "bug"})["size"] == sr.SMALL


# --------------------------------------------------------------------------- #
# The interview and the notes
# --------------------------------------------------------------------------- #
def test_at_most_five_questions_each_with_picks():
    assert 1 <= len(sr.QUESTIONS) <= 5
    for i in range(len(sr.QUESTIONS)):
        q = sr.question(i)
        assert q["ask"].endswith("?") and len(q["picks"]) >= 2
        assert q["n"] == i + 1 and q["of"] == len(sr.QUESTIONS)
    assert sr.question(len(sr.QUESTIONS)) is None
    notes = {q["note"] for q in sr.QUESTIONS}
    assert notes == {"for", "look", "safe"}


def test_three_notes_from_the_answers_and_from_nothing():
    n = sr.notes(FEATURE, {"for": "My team", "look": "Like the rest of the app"})
    assert set(n) == {"for", "look", "safe"}
    assert "My team" in n["for"] and FEATURE in n["for"]
    assert n["look"] == "Like the rest of the app."
    assert "keeps working" in n["safe"]  # unanswered: written from the request
    p = sr.first_prompt(FEATURE, n)
    assert p.startswith(FEATURE)
    for title in ("What it is for", "How it looks", "What must stay safe"):
        assert title in p
    assert "before the feature" in p and "Do not build the feature yet" in p


def test_the_route_is_checks_first_then_the_existing_review_then_proof(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    plan = F.get_plan(sr.ROUTE_ID)
    assert plan["builtin"] and plan["name"] == "Start right"
    kinds = [s["kind"] for s in plan["steps"]]
    # Finished: one note (bell and phone) that links the page, no last stop
    # that waits on the person (the owner: "Needs me + finished").
    assert kinds == [
        "agent",
        "test",
        "agent",
        "test",
        "review",
        "agent",
        "ship",
        "notify",
    ]
    assert plan["steps"][7]["config"]["link"] == "{proof}"
    # The first stop is the session's first prompt (it asks for the checks).
    assert not plan["steps"][0]["config"].get("prompt")
    assert F.start_cursor(plan, "", attach=True) == 1
    assert plan["steps"][1]["config"]["expect"] == "fail"
    assert kinds.index("test") < kinds.index("review")
    proof = plan["steps"][5]["config"]["prompt"]
    assert ".mindflock_proof/index.html" in proof
    # The owner's three parts, in order, and nothing else asked for.
    at = [
        proof.index(h)
        for h in (
            "How to try it myself",
            "What was checked",
            "What changed in the code",
        )
    ]
    assert at == sorted(at)
    assert "second agent" in proof and "made-up" in proof
    assert F.normalize_plan(plan, strict=True)["steps"] == plan["steps"]
    assert sr.PROOF_FILE == os.path.join(".mindflock_proof", "index.html")


# --------------------------------------------------------------------------- #
# From Home's field
# --------------------------------------------------------------------------- #
def _grace(c, s):
    assert c.post("/api/dispatch/settings", json={"grace_s": s}).status_code == 200


def _say(c, text):
    r = c.post("/api/home/say", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def _leg(c, entry_id):
    got = c.get("/api/home").json()["entries"]
    return next(e for e in got if e["id"] == entry_id)["legs"][0]


def _press(c, entry, act, **kw):
    r = c.post(
        "/api/home/leg",
        json=dict({"entry": entry["id"], "leg": "l1", "act": act}, **kw),
    )
    assert r.status_code == 200, r.text
    return r.json()["entry"]["legs"][0]


def _one_new(c, text):
    """Home's field, one line, sent as a new session (as the router would
    place new work)."""
    r = c.post(
        "/api/home/say",
        json={
            "text": text,
            "pieces": [{"quote": text, "to": {"kind": "new"}, "picked": True}],
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def test_a_small_fix_starts_as_before_with_nothing_new(home):
    _grace(home, 5)
    e = _one_new(home, SMALL)
    leg = e["legs"][0]
    assert leg["kind"] == "new" and leg["state"] == "waiting"
    assert "start" not in leg  # nothing new on screen
    _flush(home)
    leg = _leg(home, e["id"])
    assert leg["state"] == "sent" and "start" not in leg
    assert home.created[-1][0] == SMALL  # the words as typed
    assert "plan" not in home.chosen[-1]


def test_a_feature_is_offered_then_interviewed_then_starts_on_the_route(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    leg = e["legs"][0]
    assert leg["start"]["step"] == "offer" and leg["start"]["size"] == "feature"
    assert leg["start"]["why"].startswith("This looks like a feature: ")
    # No answer within the grace: the default for a feature, the interview.
    _flush(home)
    leg = _leg(home, e["id"])
    assert leg["state"] == "waiting" and leg["start"]["step"] == "asking"
    assert leg["start"]["question"]["n"] == 1
    # (the flush stood two minutes ahead: the wait counts from then)
    assert sr.INTERVIEW_WAIT_S <= leg["start"]["starts_in"] <= sr.INTERVIEW_WAIT_S + 130
    assert home.created == []  # nothing started yet
    for q in sr.QUESTIONS:
        leg = _press(home, e, "answer", q=q["id"], text=q["picks"][0])
    assert leg["start"]["step"] == "notes"
    titles = [n["title"] for n in leg["start"]["notes"]]
    assert titles == ["What it is for", "How it looks", "What must stay safe"]
    leg = _press(home, e, "yes")
    assert leg["state"] == "sent" and leg["start"]["step"] == "started"
    assert leg["start"]["route"] == "Start right"
    prompt = home.created[-1][0]
    assert prompt.startswith(FEATURE) and "Like the rest of the app" in prompt
    assert home.chosen[-1]["plan"] == sr.ROUTE_ID
    kept = sr.kept_notes(session="health-endpoint")
    assert kept and kept[0]["notes"]["look"] == "Like the rest of the app."


def test_just_start_skips_the_fuller_way_in_one_press(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    leg = _press(home, e, "just")
    assert leg["state"] == "sent"
    assert home.created[-1][0] == FEATURE
    assert "plan" not in home.chosen[-1]


def test_plan_it_first_forces_it_on_a_small_request_in_one_press(home):
    _grace(home, 5)
    e = _one_new(home, SMALL)
    leg = _press(home, e, "full")
    assert leg["start"]["step"] == "asking" and leg["start"]["way"] == "full"
    leg = _press(home, e, "skip")  # skipped at the first question
    assert leg["start"]["step"] == "notes"
    leg = _press(home, e, "yes")
    assert leg["state"] == "sent" and home.chosen[-1]["plan"] == sr.ROUTE_ID


def test_the_interview_may_be_skipped_at_any_question(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    leg = _press(home, e, "answer", q="for", text="My team")
    assert leg["start"]["question"]["id"] == "look"
    leg = _press(home, e, "skip")
    assert leg["start"]["step"] == "notes"
    assert "My team" in leg["start"]["notes"][0]["text"]


def test_an_unanswered_interview_starts_by_itself_after_two_minutes(home):
    """Ten idle minutes was a stall: two minutes, then it starts on the
    route with notes from what it has, the agent told answers may follow,
    and the leg says so with the questions left under it."""
    assert sr.INTERVIEW_WAIT_S == 120
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)  # the grace is over: the interview opens
    leg = _press(home, e, "answer", q="for", text="My team")
    assert leg["start"]["starts_in"] <= 120  # each answer: two more minutes
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 1)
    leg = _leg(home, e["id"])
    assert leg["state"] == "sent" and home.chosen[-1]["plan"] == sr.ROUTE_ID
    assert leg["start"]["step"] == "started" and leg["start"]["late"] is True
    assert leg["start"]["words"] == (
        "Started without the notes: answer any time and the agent is told"
    )
    assert leg["start"]["question"]["id"] == "look"
    prompt = home.created[-1][0]
    assert "My team" in prompt and "Their answers may arrive while you work" in prompt


def test_answers_after_it_started_reach_the_running_agent(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 130)  # nobody answered
    leg = _leg(home, e["id"])
    assert leg["start"]["late"] and leg["start"]["question"]["id"] == "for"
    session = leg["start"]["session"]
    n = len(home.sent)
    leg = _press(home, e, "answer", q="for", text="My team")
    assert home.sent[-1][0] == session and len(home.sent) == n + 1
    assert "My team" in home.sent[-1][1] and "Who is it for" in home.sent[-1][1]
    assert leg["start"]["question"]["id"] == "look"
    # A stale answer is still refused, and nothing is typed for it.
    r = home.post(
        "/api/home/leg",
        json={"entry": e["id"], "leg": "l1", "act": "answer", "q": "for", "text": "x"},
    )
    assert r.status_code == 400 and len(home.sent) == n + 1
    # It already started: Just start / Yes mean nothing now.
    r = home.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "yes"})
    assert r.status_code == 409 or r.status_code == 400
    for q in sr.QUESTIONS[1:]:
        leg = _press(home, e, "answer", q=q["id"], text=q["picks"][1])
    told = home.sent[-1][1]
    assert "The three notes now read:" in told and "What must stay safe" in told
    assert "late" not in leg["start"] and "question" not in leg["start"]
    kept = sr.kept_notes(session=session)
    assert kept and "My team" in kept[0]["notes"]["for"]


def test_skip_the_rest_after_it_started_ends_the_questions_quietly(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 130)
    n = len(home.sent)
    leg = _press(home, e, "skip")
    assert "late" not in leg["start"] and len(home.sent) == n


def test_an_unanswered_interview_can_still_be_undone(home):
    """Taken back mid-interview: nothing starts, even after the two minutes."""
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    assert _leg(home, e["id"])["start"]["step"] == "asking"
    leg = _press(home, e, "undo")
    assert leg["state"] == "undone"
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 600)
    assert home.created == []


def test_a_stale_answer_is_refused_and_says_why(home):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    _press(home, e, "answer", q="for", text="Me")
    r = home.post(
        "/api/home/leg",
        json={"entry": e["id"], "leg": "l1", "act": "answer", "q": "for", "text": "x"},
    )
    assert r.status_code == 400 and "already answered" in r.json()["error"]


def test_the_top_box_and_quick_send_are_not_sized(home):
    """Only Home's own thread draws the interview: the top box (Dispatch
    straight) and Ctrl+P's quick send start as before."""
    _grace(home, 5)
    r = home.post(
        "/api/dispatch",
        json={"text": FEATURE, "pieces": [{"quote": FEATURE, "to": {"kind": "new"}}]},
    )
    assert r.status_code == 200
    assert "start" not in r.json()["batch"]["pieces"][0]
    r = home.post(
        "/api/home/say",
        json={
            "text": FEATURE,
            "via": "quick",
            "pieces": [{"quote": FEATURE, "to": {"kind": "new"}, "picked": True}],
        },
    )
    assert "start" not in r.json()["entry"]["legs"][0]


# --------------------------------------------------------------------------- #
# From a ticket
# --------------------------------------------------------------------------- #
@pytest.fixture
def tickets(home, monkeypatch):
    from backend.web import server

    launched = []

    async def fake_launch(source, ticket_id, **kw):
        launched.append((source, ticket_id, kw))
        return {"started": True, "title": "%s-%s" % (source, ticket_id)}

    monkeypatch.setattr(server._ticket_start, "launch", fake_launch)
    monkeypatch.setattr(server, "git_available", lambda: True)
    home.launched = launched
    return home


def test_a_feature_ticket_goes_through_homes_thread(tickets):
    c = tickets
    _grace(c, 5)
    r = c.post(
        "/api/tickets/start",
        json={
            "source": "sc",
            "id": "SC-7",
            "title": "Users can export a month of invoices",
            "type": "story",
            "labels": ["billing"],
        },
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["started"] is False and body["home"] and body["size"] == "feature"
    assert c.launched == []  # nothing launched yet
    leg = _leg(c, body["home"])
    assert leg["kind"] == "ticket" and leg["start"]["step"] == "offer"
    _flush(c)
    entry = {"id": body["home"]}
    leg = _press(c, entry, "skip")
    leg = _press(c, entry, "yes")
    assert leg["state"] == "sent"
    route = c.ticket_routes[-1]
    assert (
        route["plan"] == sr.ROUTE_ID and "What must stay safe" in route["extra_prompt"]
    )


def test_a_small_ticket_starts_as_before(tickets):
    c = tickets
    r = c.post(
        "/api/tickets/start",
        json={
            "source": "sc",
            "id": "SC-8",
            "title": "Typo on the pricing page",
            "type": "bug",
        },
    )
    assert r.status_code == 202 and r.json()["started"] is True
    ((src, tid, kw),) = c.launched
    assert (
        (src, tid) == ("sc", "SC-8") and kw["plan"] == "" and kw["extra_prompt"] == ""
    )


def test_a_ticket_start_without_a_title_or_by_an_agent_is_untouched(tickets):
    c = tickets
    r = c.post("/api/tickets/start", json={"source": "sc", "id": "SC-9"})
    assert r.status_code == 202 and r.json()["started"] is True
    r = c.post(
        "/api/tickets/start",
        json={
            "source": "sc",
            "id": "SC-10",
            "title": "Saved searches",
            "type": "feature",
            "way": "just",
        },
    )
    assert r.json()["started"] is True
    assert [t for _s, t, _k in c.launched] == ["SC-9", "SC-10"]


def test_plan_it_first_on_a_small_ticket(tickets):
    c = tickets
    _grace(c, 5)
    r = c.post(
        "/api/tickets/start",
        json={
            "source": "sc",
            "id": "SC-11",
            "title": "Typo on the pricing page",
            "type": "bug",
            "way": "full",
        },
    )
    body = r.json()
    assert body["started"] is False
    leg = _leg(c, body["home"])
    assert leg["start"]["way"] == "full"


# --------------------------------------------------------------------------- #
# The page that shows it working
# --------------------------------------------------------------------------- #
def _proof(folder: Path, html="<h1>It works</h1>"):
    d = folder / ".mindflock_proof"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(html)


def test_the_proof_page_is_served_sandboxed(home, tmp_path, monkeypatch):
    from backend.web.routes import start_right as rt

    wt = tmp_path / "wt"
    _proof(wt)
    rows = {
        "health-endpoint": {
            "title": "health-endpoint",
            "worktree": {"worktree_path": str(wt)},
        }
    }
    monkeypatch.setattr(rt, "_row", lambda t: rows.get(t, {}))
    r = home.get("/api/start-right/proof/health-endpoint")
    assert r.status_code == 200 and "It works" in r.text
    assert r.headers["content-security-policy"].startswith("sandbox;")
    assert home.get("/api/start-right/proof/nobody").status_code == 404


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks")
def test_a_proof_that_links_out_of_the_worktree_is_not_served(
    home, tmp_path, monkeypatch
):
    from backend.web.routes import start_right as rt

    wt = tmp_path / "wt"
    (wt / ".mindflock_proof").mkdir(parents=True)
    secret = tmp_path / "secret.txt"
    secret.write_text("not for the page")
    os.symlink(secret, wt / ".mindflock_proof" / "index.html")
    rows = {"s": {"title": "s", "worktree": {"worktree_path": str(wt)}}}
    monkeypatch.setattr(rt, "_row", lambda t: rows.get(t, {}))
    assert home.get("/api/start-right/proof/s").status_code == 404


def test_the_finished_line_links_the_page(home, tmp_path):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _press(home, e, "full")
    leg = _press(home, e, "yes")
    assert "proof" not in leg["start"]
    wt = tmp_path / "wt"
    _proof(wt)
    home.rows["health-endpoint"] = {
        "title": "health-endpoint",
        "worktree": {"worktree_path": str(wt)},
    }
    leg = _leg(home, e["id"])
    assert leg["start"]["proof"] == "/api/start-right/proof/health-endpoint"


def test_the_finished_note_links_the_page_in_the_bell_and_on_the_phone(
    tmp_path, monkeypatch
):
    """The route's last stop: the note's text, and its link to the page once
    the page exists: the app path in the bell's event, the full address
    (the notifications click URL's origin) on the phone."""
    from backend.web.core import flight_driver as D
    from backend.web.core import ntfy

    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    wt = tmp_path / "wt"
    rows = {
        "health-endpoint": {
            "title": "health-endpoint",
            "worktree": {"worktree_path": str(wt)},
        }
    }
    monkeypatch.setattr(sr, "session_row", lambda t: rows.get(t, {}))
    plan = F.get_plan(sr.ROUTE_ID)
    step = plan["steps"][-1]
    flight = {
        "id": "f_1",
        "plan_name": "Start right",
        "session": "health-endpoint",
        "subject": {"kind": "manual", "title": "Add a health endpoint"},
        "steps": plan["steps"],
        "step_states": {},
    }

    # No page yet: no link.
    assert F.fill_prompt("{proof}", flight) == ""
    _proof(wt)
    assert F.fill_prompt("{proof}", flight) == "/api/start-right/proof/health-endpoint"

    emitted, pushed = [], []
    monkeypatch.setattr(D, "_emit", lambda ev, f, data: emitted.append((ev, data)))

    class Cfg:
        active = True
        click_url = "https://mf.example.test/m"

    async def publish(cfg, **kw):
        pushed.append(kw)
        return True, ""

    monkeypatch.setattr(ntfy, "load", lambda: Cfg())
    monkeypatch.setattr(ntfy, "publish", publish)
    out = D._run_notify(flight, step)
    assert out["delivered"] == "phone"
    ev, data = emitted[-1]
    assert ev == "flight.notified"
    assert (
        data["text"] == "Add a health endpoint: finished and checked. See it working."
    )
    assert data["link"] == "/api/start-right/proof/health-endpoint"
    assert (
        pushed[-1]["click"]
        == "https://mf.example.test/api/start-right/proof/health-endpoint"
    )
    assert (
        D._absolute_link("/x", "") == ""
        and D._absolute_link("https://a.test/y", "") == "https://a.test/y"
    )


def test_a_new_installs_first_sentence_just_starts(home, monkeypatch):
    # The first five minutes are for seeing an agent work: a feature typed on
    # a new install is not held for questions.
    from backend.web.routes import dispatch as routes

    monkeypatch.setattr(routes, "_first_start_due", lambda: True)
    _grace(home, 0)
    e = _one_new(home, FEATURE)
    leg = _leg(home, e["id"])
    assert leg["state"] == "sent" and "start" not in leg
    assert home.created[-1][0] == FEATURE


def test_a_renamed_session_keeps_its_notes_and_its_interview(home):
    """start_right.json keys its notes by session title: core.rename's
    registry moves them, and a late interview's next answer goes to the
    session under its new name (its Dispatch piece is renamed too)."""
    from backend.web.core import rename

    assert "start_right.json" in rename.registered_files()
    store = next(s for s in rename.REGISTRY if "start_right.json" in s.files)
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _flush(home)
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 130)  # started without the notes
    old = _leg(home, e["id"])["start"]["session"]
    sr.keep_notes(old, "/w/acme-api", FEATURE, {"for": "Choosing channels."})
    # The registry's two entries that hold a start: its notes, its piece.
    store.rename(old, "notify-settings")
    pr.rename_session(old, "notify-settings")
    assert sr.kept_notes(session=old) == []
    assert (
        sr.kept_notes(session="notify-settings")[0]["notes"]["for"]
        == "Choosing channels."
    )
    _press(home, e, "answer", q="for", text="My team")
    assert home.sent[-1][0] == "notify-settings"


# --------------------------------------------------------------------------- #
# Every way in (the whole-day judge, faults 2, 3, 4 and 10)
# --------------------------------------------------------------------------- #
WEBHOOK = (
    "Build a webhook integration in acme-api so customers get notified when a "
    "receipt is emailed"
)


def test_new_session_mode_sizes_a_feature_as_best_place_does(home):
    """Home's New session mode starts through ``POST /api/home/start`` (via
    "new"): the same offer, then the same interview."""
    _grace(home, 5)
    r = home.post(
        "/api/home/start",
        json={
            "text": FEATURE,
            "via": "new",
            "items": [{"line": FEATURE, "action": "new"}],
        },
    )
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    assert e["from"]["via"] == "new"
    leg = e["legs"][0]
    assert leg["start"]["step"] == "offer" and leg["start"]["size"] == "feature"
    _flush(home)
    assert _leg(home, e["id"])["start"]["step"] == "asking"
    assert home.created == []
    # A small fix the same way: nothing new.
    r = home.post(
        "/api/home/start",
        json={"text": SMALL, "via": "new", "items": [{"line": SMALL, "action": "new"}]},
    )
    assert "start" not in r.json()["entry"]["legs"][0]


def test_a_held_line_picked_as_a_new_session_is_sized_then(home):
    """ "Not sure where this goes" → "A new session": the pick sizes it as
    Enter would have, so a feature still gets the offer; picked onto a
    session it has none."""
    _grace(home, 5)
    r = home.post(
        "/api/home/say",
        json={"text": FEATURE, "pieces": [{"quote": FEATURE, "held": True}]},
    )
    e = r.json()["entry"]
    assert e["legs"][0]["state"] == "held" and "start" not in e["legs"][0]
    leg = _press(home, e, "pick", to={"kind": "new"})
    assert leg["state"] == "waiting" and leg["start"]["size"] == "feature"
    assert leg["start"]["step"] == "offer"
    # Picked onto a session instead: a message, no interview.
    other = "add a dashboard page that lists every export with its size"
    r = home.post(
        "/api/home/say",
        json={"text": other, "pieces": [{"quote": other, "held": True}]},
    )
    e2 = r.json()["entry"]
    assert e2["legs"][0]["state"] == "held"
    leg = _press(home, e2, "pick", to={"kind": "session", "title": "csv-export"})
    assert "start" not in leg
    # A top-box send (not sized at Enter) is not sized on its pick either.
    third = "build a calendar view of every scheduled export with a new setting"
    b = home.post(
        "/api/dispatch",
        json={"text": third, "pieces": [{"quote": third, "held": True}]},
    ).json()["batch"]
    p = b["pieces"][0]
    got = home.post(
        "/api/dispatch/%s/%s/pick" % (b["id"], p["id"]), json={"to": {"kind": "new"}}
    ).json()["piece"]
    assert "start" not in got


SLACK = (
    "Build a Slack integration in acme-web so the team gets a message when a "
    "nightly export finishes"
)
DETAIL = "Also make the Slack message say how long the nightly export took"


def _waiting_feature(c):
    _grace(c, 5)
    e = _one_new(c, SLACK)
    _flush(c)  # the grace is over: its interview opens
    leg = _leg(c, e["id"])
    assert leg["start"]["step"] == "asking" and leg["session"]
    return e, leg


def test_a_detail_sent_while_a_feature_waits_joins_that_feature(home):
    e, feature = _waiting_feature(home)
    d = _say(home, DETAIL)
    leg = d["legs"][0]
    assert leg["kind"] == "session" and leg["session"] == feature["session"]
    assert "has not started yet" in leg["why"]
    _flush(home, ahead=10)  # the detail's own grace (the feature still waits)
    leg = _leg(home, d["id"])
    assert leg["state"] == "queued" and home.created == []
    assert _leg(home, e["id"])["start"]["step"] == "asking"  # still asking
    # The feature starts: the detail goes in with it, one session.
    _press(home, e, "skip")
    _press(home, e, "yes")
    assert len(home.created) == 1
    prompt = home.created[-1][0]
    assert prompt.startswith(SLACK) and "Added while it waited to start:" in prompt
    assert "say how long the nightly export took" in prompt
    started = _leg(home, e["id"])["session"]  # the name it got
    leg = _leg(home, d["id"])
    assert leg["state"] == "sent" and leg["session"] == started


def test_a_detail_that_joined_can_be_taken_back_before_it_starts(home):
    e, _feature = _waiting_feature(home)
    d = _say(home, DETAIL)
    _flush(home, ahead=10)
    leg = _press(home, d, "undo")
    assert leg["state"] == "undone"
    _press(home, e, "skip")
    _press(home, e, "yes")
    assert "nightly export took" not in home.created[-1][0]


def test_undo_of_the_waiting_feature_takes_its_details_back_too(home):
    e, _feature = _waiting_feature(home)
    d = _say(home, DETAIL)
    _flush(home, ahead=10)
    _press(home, e, "undo")
    assert _leg(home, d["id"])["state"] == "undone"
    _flush(home, ahead=sr.INTERVIEW_WAIT_S + 600)
    assert home.created == []


def test_other_words_are_not_pulled_into_a_waiting_feature(home):
    _e, feature = _waiting_feature(home)
    d = _say(home, "fix the typo in the README install section")
    places = [l.get("session") for l in d["legs"]]
    offered = [c["label"] for l in d["legs"] for c in l.get("choices") or []]
    assert feature["session"] not in places
    assert not any(o.startswith(feature["session"]) for o in offered)


def test_a_detail_that_only_might_fit_is_offered_the_waiting_feature_first(
    home, monkeypatch
):
    _e, feature = _waiting_feature(home)
    from backend.web.core import session_topics as topics

    real = topics.rank

    def unsure(text, rows, **kw):
        out = real(text, rows, **kw)
        for f in out:
            f["sure"] = False
        return out

    monkeypatch.setattr(topics, "rank", unsure)
    d = _say(home, DETAIL)
    leg = d["legs"][0]
    assert leg["state"] == "held"
    assert leg["choices"][0]["label"].startswith(feature["session"] + " ·")
    assert "has not started yet" in leg["why"]


def _talking_to(monkeypatch):
    """The test router as the real one ends while Home talks to a session:
    its pieces through ``_to_target`` (routes.dispatch ``_split``)."""
    from backend.web.routes import dispatch as rt

    stub = rt._split

    def split(text, rows, tickets, settings, target=None, **_kw):
        pieces = stub(text, rows, tickets, settings)
        return rt._to_target(pieces, target, rows, text) if target else pieces

    monkeypatch.setattr(rt, "_split", split)


def test_a_detail_joins_the_waiting_feature_even_while_home_talks_to_another(
    home, monkeypatch
):
    """The journey that failed about one run in six: Home was talking to a
    session an earlier send had started, and the detail went there
    ("Talking to …"), the waiting feature not even offered."""
    _talking_to(monkeypatch)
    e, feature = _waiting_feature(home)
    r = home.post("/api/home/say", json={"text": DETAIL, "target": "csv-export"})
    assert r.status_code == 200, r.text
    leg = r.json()["entry"]["legs"][0]
    assert leg["kind"] == "session" and leg["session"] == feature["session"]
    assert "has not started yet" in leg["why"]
    # Other words still go to the session talked to.
    r = home.post(
        "/api/home/say",
        json={
            "text": "fix the typo in the README install section",
            "target": "csv-export",
        },
    )
    assert r.json()["entry"]["legs"][0]["session"] == "csv-export"


def test_unsure_while_home_talks_to_another_asks_with_both(home, monkeypatch):
    _talking_to(monkeypatch)
    _e, feature = _waiting_feature(home)
    from backend.web.core import session_topics as topics

    real = topics.rank

    def unsure(text, rows, **kw):
        out = real(text, rows, **kw)
        for f in out:
            f["sure"] = False
        return out

    monkeypatch.setattr(topics, "rank", unsure)
    r = home.post("/api/home/say", json={"text": DETAIL, "target": "csv-export"})
    leg = r.json()["entry"]["legs"][0]
    assert leg["state"] == "held"
    labels = [c["label"] for c in leg["choices"]]
    assert labels[0].startswith(feature["session"] + " ·")
    assert any(l.split(" ·")[0] == "csv-export" for l in labels[1:]), labels


def test_the_questions_fit_work_behind_the_scenes():
    """No "How should it look?" for a webhook: the set follows what the
    sizer saw; each question asks one thing."""
    assert sr.asks_for(WEBHOOK) == "work"
    assert sr.asks_for(SLACK) == "work"
    assert sr.asks_for(FEATURE) == "look"  # a settings page
    assert sr.asks_for("Add dark mode") == "look"
    st = sr.fresh(WEBHOOK)
    asks = [sr.question(i, st["asks"])["ask"] for i in range(len(sr.WORK_QUESTIONS))]
    assert "How should it look?" not in asks
    assert "What should happen when it fails?" in asks
    for qs in sr.ASKS.values():
        assert 1 <= len(qs) <= 5
        assert {q["note"] for q in qs} == {"for", "look", "safe"}
        for q in qs:
            # One question: one "?", no "and" joining two asks.
            assert q["ask"].count("?") == 1 and ", and " not in q["ask"], q["ask"]
    n = sr.notes(WEBHOOK, {"fails": "Stop and tell me"}, "work")
    assert n["look"] == "No new screen. When it fails: Stop and tell me."


def test_a_webhook_is_interviewed_with_the_work_questions(home):
    _grace(home, 5)
    e = _one_new(home, WEBHOOK)
    _flush(home)
    leg = _leg(home, e["id"])
    assert leg["start"]["question"]["ask"] == "Who is it for?"
    leg = _press(home, e, "answer", q="for", text="Everyone who uses it")
    assert leg["start"]["question"]["id"] == "fails"


def test_a_screen_named_as_the_place_is_not_a_screen_to_make():
    """ "Add a loading spinner to the dashboard" changes the dashboard: a
    small start (round8's walk starts it with two other lines, at once). A
    screen that is the thing made still makes it a feature."""
    assert sr.size("Add a loading spinner to the dashboard")["size"] == sr.SMALL
    assert sr._parts("add a loading spinner to the dashboard") == {}
    assert sr.size("Fix the typo on the pricing page")["size"] == sr.SMALL
    got = sr.size("add a new tab to the dashboard for saved reports")
    assert got["size"] == sr.FEATURE and got["why"] == (
        "This looks like a feature: a screen"
    )
    assert sr.size(FEATURE)["size"] == sr.FEATURE


def test_a_part_noun_naming_another_thing_is_not_a_part_to_make():
    """ "the export button", "a log line", "the sync job": the button, the
    line, an existing job, not an export, a log or a connection to build
    (the lead's corpus siblings of the dashboard spinner). A part that is
    the thing made still counts."""
    for t in (
        "Add a tooltip to the export button on the reports page",
        "Add a log line when the nightly backup starts",
        "add a log line when the sync job starts",
    ):
        assert sr.size(t)["size"] == sr.SMALL, t
    assert sr._parts("add a log line when the sync job starts") == {}
    assert sr.size("build the search page with filters")["size"] == sr.FEATURE
    assert sr._parts("add an export to csv") == {"flow": 1}
    got = sr.size(
        "add a webhook system: users register URLs, we sign and retry "
        "deliveries, and show a delivery log"
    )
    assert got["size"] == sr.FEATURE


def test_add_dark_mode_sizes_as_a_feature():
    got = sr.size("Add dark mode")
    assert (
        got["size"] == sr.FEATURE
        and got["why"] == "This looks like a feature: a new look"
    )
    assert sr.size("fix the dark mode contrast on the buttons")["size"] == sr.SMALL


def _flight(started, worked=False, cursor=0, state="running", plan=sr.ROUTE_ID):
    return {
        "id": "fl1",
        "plan_id": plan,
        "plan_name": "Start right",
        "session": "add-slack-export-note",
        "state": state,
        "cursor": cursor,
        "started": started,
        "steps": [{"id": "s1", "kind": "agent", "title": "Write the checks first"}],
        "step_states": {
            "s1": {
                "state": "running",
                "since": started,
                "note": "waiting for the agent to start",
                "detail": {"worked_at": started + 5} if worked else {},
            }
        },
    }


def test_a_route_whose_agent_never_began_says_so_after_five_minutes():
    now = 10_000.0
    assert sr.STALL_S == 300
    assert sr.stalled(_flight(now - 60), now) == ""  # a minute: starting
    words = sr.stalled(_flight(now - 20 * 60), now)
    assert words == (
        "add-slack-export-note has not started: its agent has not begun the "
        "first stop in 20 min"
    )
    # Working on its checks for long is fine; so is any later stop, a paused
    # route, or another route.
    assert sr.stalled(_flight(now - 3600, worked=True), now) == ""
    assert sr.stalled(_flight(now - 3600, cursor=1), now) == ""
    assert sr.stalled(_flight(now - 3600, state="paused"), now) == ""
    assert sr.stalled(_flight(now - 3600, plan="builtin:bugfix"), now) == ""


def test_the_stalled_route_is_a_needs_you_card_with_what_to_do():
    from backend.web.core import decisions as D

    now = 10_000.0
    ctx = D._Ctx(
        {"add-slack-export-note": {"title": "add-slack-export-note"}},
        {},
        {},
        D.DEFAULT_WORDS,
        now,
    )
    cards = sr.stalled_cards(ctx, [_flight(now - 20 * 60), _flight(now - 30)])
    assert len(cards) == 1
    c = cards[0]
    assert c["headline"].startswith("add-slack-export-note has not started: ")
    assert c["band"] == "trouble" and c["kind"] == "couldnt_start"
    assert "Open it and look at its window" in c["look_at"]["text"]
    assert c["yes"]["label"] == "Open it" and c["_acts"]["yes"][0]["method"] == "OPEN"
    assert c["no"]["label"] == "Stop the route"
    assert c["_acts"]["no"][0]["path"] == "/api/flights/fl1/cancel"
    # Left once ("Leave it closed"): not again.
    assert sr.stalled_cards(ctx, [_flight(now - 20 * 60)], dismissed=[c["id"]]) == []


def test_needs_you_gathers_the_stalled_route_card(monkeypatch):
    from backend.web.core import decisions as D
    from backend.web.core import flights as _flights

    fl = _flight(1.0)
    monkeypatch.setattr(_flights, "list_flights", lambda include_finished=False: [fl])
    gaps = []
    got = D.decisions(gaps=gaps)
    assert "start_right" not in gaps
    assert any(
        c["headline"].startswith("add-slack-export-note has not started") for c in got
    )


def test_homes_line_says_a_stalled_route_has_not_started(home, monkeypatch):
    _grace(home, 5)
    e = _one_new(home, FEATURE)
    _press(home, e, "full")
    leg = _press(home, e, "yes")
    session = leg["start"]["session"]
    fl = dict(_flight(1.0), session=session)
    monkeypatch.setattr(home.home_rt, "_flights_now", lambda: [fl])
    leg = _leg(home, e["id"])
    assert leg["start"]["stalled"].startswith(session + " has not started: ")
    assert "Open it and look at its window" in leg["start"]["stalled_how"]
    monkeypatch.setattr(home.home_rt, "_flights_now", lambda: [])
    assert "stalled" not in _leg(home, e["id"])["start"]


def test_new_sessions_plan_starts_a_new_feature_new_and_offers_the_fit(
    home, monkeypatch
):
    """In New session mode a new feature is new work: its card starts new
    (and is sized), the session that fits stays offered ("may do this
    already · Continue there"). A change to what exists still continues."""
    rt = home.home_rt
    sure = [
        {
            "title": "pdf-receipts",
            "name": "pdf-receipts",
            "computer": "",
            "state": "idle",
            "sure": "yes",
            "why": "It works on receipts",
            "score": 5,
        }
    ]
    monkeypatch.setattr(rt, "_fits", lambda line, here, rows, request: list(sure))
    got = home.post("/api/home/plan", json={"text": WEBHOOK}).json()["items"][0]
    assert got["action"] == "new" and got["fits"][0]["title"] == "pdf-receipts"
    got = home.post(
        "/api/home/plan", json={"text": "make the csv export handle refunds"}
    ).json()["items"][0]
    assert got["action"] == "continue"
