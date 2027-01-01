"""Journeys: Start right (core/start_right.py) from Home's field and from a
ticket, on a real server (stub agent) in headless Chrome.

* A small fix: type, Enter, and it starts as before. No offer, no
  questions, one key press, nothing new on screen.
* A feature: the offer under its leg says why; the grace ends with no
  answer and the interview opens; picks, a free line, the notes, Yes; the
  session starts on the Start right route (checks first, the existing
  review stop).
* Just start: one press, it starts as a small one. Plan it first: one
  press in Move it… on a small start, then Skip the rest and Yes.
* A ticket's Begin work that sizes as a feature: the same offer and
  interview in Home's thread.

The router runs on words here (no model: the stub agent cannot answer).
Set ``MFSR_SHOTS`` to a folder to keep a picture of each moment.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS  # noqa: E402

SMALL = "fix the typo in the README install section"
FEATURE = "add a settings page where people can choose their notification channels"
GRACE_MS = 5_000
#: The unanswered interview's wait on its own server (two minutes in use).
SHORT_WAIT_S = 20


def _call(srv, method: str, path: str, body=None):
    req = urllib.request.Request(
        srv.base_url + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", "replace")
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, {"raw": raw}


def _shot(page, name: str) -> None:
    out = os.environ.get("MFSR_SHOTS")
    if out:
        os.makedirs(out, exist_ok=True)
        page.screenshot(path=os.path.join(out, name + ".png"))


def _home(srv, page, open_app):
    """Home with its field, the router on words, the grace at 5 s."""
    status, _ = _call(
        srv, "PUT", "/api/dispatch/settings", {"model": "words", "grace_s": 5}
    )
    if status == 405:
        status, _ = _call(
            srv, "POST", "/api/dispatch/settings", {"model": "words", "grace_s": 5}
        )
    assert status == 200
    # "What moved" and the tours marked seen, as scripts/preview.py does: no
    # dialog opens over the leg mid-journey.
    _call(
        srv,
        "POST",
        "/api/prefs",
        {"welcome_tour": True, "hints": False, "whats_new_seen": "1.0.0"},
    )
    page.add_init_script(
        "(() => { try { localStorage.setItem('mf_welcome_tour', 'true');"
        " localStorage.setItem('mf_hints', 'false'); } catch (e) {} })();"
    )
    open_app(srv)
    got_it = page.get_by_role("button", name=re.compile("^Got it"))
    try:
        got_it.click(timeout=4_000)  # "MindFlock 1.0: what moved", once
    except Exception:  # noqa: BLE001 — not shown on this run
        pass
    field = page.locator(".home-input")
    expect(field).to_be_visible(timeout=10_000)
    best = page.locator(".home-mode", has_text="Best place")
    best.click()
    expect(best).to_have_attribute("aria-checked", "true")
    return field


def _leg(page, text: str):
    """The one leg of the entry that says ``text`` (a one-part entry shows
    its words on the entry, not on the leg)."""
    return page.locator(".home-entry", has_text=text).last.locator(".home-leg").first


def _flights_on(srv, plan: str):
    status, body = _call(srv, "GET", "/api/flights?all=1")
    assert status == 200, body
    return [f for f in body.get("flights") or [] if f.get("plan_id") == plan]


def _wait(cond, timeout=30.0, what="it"):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = cond()
        if last:
            return last
        time.sleep(0.3)
    raise AssertionError("never happened: %s (%r)" % (what, last))


def _sessions(srv):
    return [s.get("title") for s in srv.state()]


def test_a_small_fix_starts_as_before(mf_server, page, open_app):
    field = _home(mf_server, page, open_app)
    before = set(_sessions(mf_server))
    field.fill(SMALL)
    field.press("Enter")  # the one press, as before
    leg = _leg(page, SMALL)
    expect(leg).to_contain_text(re.compile("goes in|going now"), timeout=10_000)
    _shot(page, "small-1280")
    # Nothing new on screen: no reason line, no Just start, no questions.
    expect(page.locator(".home-start, .home-start-why")).to_have_count(0)
    expect(page.get_by_role("button", name="Just start")).to_have_count(0)
    page.wait_for_timeout(GRACE_MS + 1_000)
    expect(page.locator(".home-start")).to_have_count(0)
    new = _wait(
        lambda: set(_sessions(mf_server)) - before,
        SESSION_UP_TIMEOUT_MS / 1000,
        "a session",
    )
    assert new
    assert _flights_on(mf_server, "builtin:startright") == []


def test_a_feature_is_interviewed_and_starts_on_the_route(mf_server, page, open_app):
    field = _home(mf_server, page, open_app)
    field.fill(FEATURE)
    field.press("Enter")
    leg = _leg(page, FEATURE)
    why = leg.locator(".home-start-why")
    expect(why).to_contain_text("This looks like a feature: ", timeout=10_000)
    expect(leg.get_by_role("button", name="Just start")).to_be_visible()
    _shot(page, "offer-1280")
    # No answer within the grace: the default for a feature, the interview.
    q = leg.locator(".home-start")
    expect(q).to_contain_text("1 of 4", timeout=GRACE_MS + 10_000)
    expect(q).to_contain_text("starts by itself in")
    _shot(page, "question-1280")
    q.locator("button.home-held-row").first.click()  # a pick
    expect(q).to_contain_text("2 of 4")
    q.locator(".home-start-input").fill("A new screen under Settings")
    q.locator(".home-start-input").press("Enter")  # the free line
    expect(q).to_contain_text("3 of 4")
    q.locator("button.home-held-row").first.click()
    expect(q).to_contain_text("4 of 4")
    q.locator("button.home-held-row").first.click()
    expect(q).to_contain_text("Here is what I wrote down")
    for title in ("What it is for", "How it looks", "What must stay safe"):
        expect(q).to_contain_text(title)
    expect(q).to_contain_text("A new screen under Settings")
    _shot(page, "notes-1280")
    q.get_by_role("button", name="Yes, start").click()
    expect(leg).to_contain_text(
        re.compile("on Start right", re.I), timeout=SESSION_UP_TIMEOUT_MS
    )
    _shot(page, "started-1280")
    flights = _wait(
        lambda: _flights_on(mf_server, "builtin:startright"), 30, "the route armed"
    )
    steps = flights[0]["steps"]
    kinds = [s["kind"] for s in steps]
    assert kinds[:5] == ["agent", "test", "agent", "test", "review"], kinds
    assert steps[1]["config"]["expect"] == "fail"


def test_just_start_is_one_press(mf_server, page, open_app):
    field = _home(mf_server, page, open_app)
    before = set(_sessions(mf_server))
    field.fill(FEATURE)
    field.press("Enter")
    leg = _leg(page, FEATURE)
    leg.get_by_role("button", name="Just start").click(timeout=10_000)
    expect(leg.locator(".home-start")).to_have_count(0)
    _wait(
        lambda: set(_sessions(mf_server)) - before,
        SESSION_UP_TIMEOUT_MS / 1000,
        "a session",
    )
    page.wait_for_timeout(1_000)
    assert _flights_on(mf_server, "builtin:startright") == []


def test_plan_it_first_forces_it_on_a_small_start(mf_server, page, open_app):
    field = _home(mf_server, page, open_app)
    field.fill(SMALL)
    field.press("Enter")
    leg = _leg(page, SMALL)
    leg.get_by_role("button", name=re.compile("Move it|Elsewhere")).click(
        timeout=10_000
    )
    page.get_by_role("menuitem", name=re.compile("Plan it first")).click()
    q = leg.locator(".home-start")
    expect(q).to_contain_text("1 of 4", timeout=10_000)
    q.get_by_role("button", name="Skip the rest").click()
    expect(q).to_contain_text("Here is what I wrote down")
    q.get_by_role("button", name="Yes, start").click()
    expect(leg).to_contain_text(
        re.compile("on Start right", re.I), timeout=SESSION_UP_TIMEOUT_MS
    )
    _wait(lambda: _flights_on(mf_server, "builtin:startright"), 30, "the route armed")


def test_a_feature_ticket_is_offered_the_same_in_homes_thread(
    mf_server, page, open_app
):
    _home(mf_server, page, open_app)
    # Begin work's own call (TicketsTab), with the ticket's title.
    status, body = _call(
        mf_server,
        "POST",
        "/api/tickets/start",
        {
            "source": "tracker",
            "id": "T-7",
            "title": "Users can export a month of invoices",
            "from": "incoming",
        },
    )
    assert status == 202 and body["started"] is False, body
    leg = _leg(page, "T-7")
    expect(leg.locator(".home-start-why")).to_contain_text(
        "This looks like a feature", timeout=10_000
    )
    expect(leg.locator(".home-start")).to_contain_text(
        "1 of 4", timeout=GRACE_MS + 10_000
    )
    leg.locator(".home-start").get_by_role("button", name="Skip the rest").click()
    expect(leg.locator(".home-start")).to_contain_text("Here is what I wrote down")
    _shot(page, "ticket-1280")
    # Taken back: nothing starts.
    leg.get_by_role("button", name="Undo").click()
    expect(leg).to_have_attribute("data-state", "undone", timeout=10_000)


@pytest.mark.mf_server(env={"MINDFLOCK_INTERVIEW_WAIT_S": str(SHORT_WAIT_S)})
def test_an_unanswered_interview_starts_after_two_minutes_and_takes_answers_later(
    mf_server, page, open_app
):
    """Nobody answers: when the wait is up (two minutes; this server's is
    SHORT_WAIT_S, so the run does not sit out two minutes) the interview
    starts on the route by itself, its line says so, and the question left
    still takes an answer (typed to the running agent). The two minutes
    themselves: test_start_right.py (INTERVIEW_WAIT_S == 120) and
    homeStartRight.test.ts (120 s reads "starts by itself in 2 min")."""
    field = _home(mf_server, page, open_app)
    field.fill(FEATURE)
    field.press("Enter")
    leg = _leg(page, FEATURE)
    q = leg.locator(".home-start")
    expect(q).to_contain_text("1 of 4", timeout=GRACE_MS + 10_000)
    expect(q).to_contain_text(re.compile(r"starts by itself in \d+ s"))
    expect(leg).to_contain_text(
        "Started without the notes: answer any time and the agent is told",
        timeout=(SHORT_WAIT_S + 30) * 1000,
    )
    _wait(lambda: _flights_on(mf_server, "builtin:startright"), 30, "the route armed")
    _shot(page, "late-1280")
    leg.locator(".home-start button.home-held-row").first.click()
    expect(leg.locator(".home-start")).to_contain_text("2 of 4", timeout=10_000)
    expect(leg).to_contain_text("Started without the notes")
