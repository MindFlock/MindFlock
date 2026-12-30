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
