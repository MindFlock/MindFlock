"""Home's agent answering, live, in the browser (the owner, 22:35: "home is
answering a question for me and i dont see like the thinking logic or
anythoing as it loads just the end").

A stub stands in for Home's agent: the page's ``/api/home`` and its live
socket are answered here, with one question that wakes the agent, takes three
steps and answers (the frames the server sends once routes/home_steps has
read them from the agent's transcript; that reading has its own tests in
tests/unit/test_home_steps.py). What is checked is what a person sees: one
line that changes in place with the time so far, Stop, the field usable and
Esc in it not stopping anything, then the answer with "How it got this ▸".
"""

import json
import re
import time

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

QUESTION = "how is api-auth doing?"

#: Pictures name no real machine or person: host names read "laptop".
_MASK = """() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const v = n.nodeValue.replace(/[A-Za-z0-9-]+\\.local\\b/g, 'laptop')
    .replace(/^[a-z][a-z0-9-]*\\/(?=[a-z])/, (m) => (/^(feature|fix|dev)\\//.test(m) ? m : 'dev/'));
    if (v !== n.nodeValue) n.nodeValue = v; } }"""


def _mask(page):
    """This machine's own name, in every form it shows (``x.local``, ``x``,
    any case), reads "laptop" in a picture; then the generic mask."""
    import socket

    host = re.escape(socket.gethostname().split(".")[0])
    page.evaluate(
        r"""(h) => { const re = new RegExp(h + '(\.local)?', 'gi');
          const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
          while ((n = w.nextNode())) { const v = n.nodeValue.replace(re, 'laptop'); if (v !== n.nodeValue) n.nodeValue = v; } }""",
        host,
    )
    page.evaluate(_MASK)


def _entry(reply, at):
    return {
        "id": "hq1",
        "at": at,
        "from": {"computer": "laptop", "this_computer": True, "via": "home"},
        "text": QUESTION,
        "mode": "ask",
        "legs": [
            {
                "id": "l1",
                "text": QUESTION,
                "kind": "home",
                "session": None,
                "computer": "laptop",
                "this_computer": True,
                "state": "sent",
                "session_state": None,
                "line": None,
                "asking": None,
                "why": None,
                "undo": {"can": False, "words": ""},
            }
        ],
        "reply": reply,
        "kept": None,
        "state": "working",
    }


def _stubbed(page, start):
    """Answer the page's Home from here → ``(send(reply), stops)``."""
    sock = {}
    stops = []

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        body["entries"] = [
            _entry(
                {"state": "waking", "text": "", "rows": None, "confirm": None}, start
            )
        ]
        body["more"] = False
        route.fulfill(response=resp, body=json.dumps(body))

    def _live(ws):
        sock["ws"] = ws  # never connected to the server: the stub speaks

    def _stop(route):
        stops.append(route.request.post_data_json)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "entry": _entry(
                        {
                            "state": "failed",
                            "stopped": True,
                            "text": "Stopped. Ask again for a fresh answer.",
                            "rows": None,
                            "confirm": None,
                        },
                        start,
                    ),
                    "stopped": True,
                }
            ),
        )

    page.route(re.compile(r".*/api/home(\?.*)?$"), _list)
    page.route_web_socket(re.compile(r".*/api/home/live$"), _live)
    page.route(re.compile(r".*/api/home/stop$"), _stop)

    def send(reply):
        assert "ws" in sock, "Home never opened its live socket"
        sock["ws"].send(
            json.dumps(
                {
                    "type": "entry",
                    "entry": _entry(
                        dict({"text": "", "rows": None, "confirm": None}, **reply),
                        start,
                    ),
                }
            )
        )

    return send, stops


def _open_home(page):
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    # The Home row opens Home with its thread (+ New would fold it away).
    page.locator("#instance-list li.home-row").click()
    expect(page.locator(".home-input").first).to_be_visible(timeout=10_000)
    expect(page.locator(".home-entry[data-id='hq1']")).to_be_visible(timeout=10_000)


def test_the_answer_says_what_it_is_doing_then_how_it_got_there(fleet, surface):
    page = surface("desk", "")
    start = time.time()
    send, stops = _stubbed(page, start)
    _open_home(page)
    reply = page.locator(".home-entry[data-id='hq1'] .home-reply")
    now = reply.locator(".home-reply-now")
    expect(now).to_have_text("Waking Home's agent…")
    expect(reply.get_by_role("button", name="Stop")).to_be_visible()

    # Step 1, 7 s in: what it does, and the time so far.
    s1 = {"at": start + 6, "words": "Looking at your sessions"}
    send({"state": "answering", "since": start - 7, "now": s1["words"], "steps": [s1]})
    expect(now).to_have_text("Looking at your sessions")
    expect(reply.locator(".home-reply-took")).to_have_text(re.compile(r"^\d+ s$"))
    top = reply.locator(".home-reply-live").bounding_box()["y"]
    field_top = page.locator(".home-input").first.bounding_box()["y"]

    # Step 2: the line changes in place; nothing on the page moves.
    s2 = {"at": start + 9, "words": "Reading what api-auth last said"}
    send(
        {
            "state": "answering",
            "since": start - 7,
            "now": s2["words"],
            "steps": [s1, s2],
        }
    )
    expect(now).to_have_text("Reading what api-auth last said")
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        out = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / "_artifacts"
            / "home-answers-live"
        )
        out.mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(1200)  # the time so far ticks once
        _mask(page)  # no machine's own names in a picture
        page.screenshot(path=str(out / "middle-of-an-answer.png"))
    assert reply.locator(".home-reply-live").bounding_box()["y"] == top
    assert page.locator(".home-input").first.bounding_box()["y"] == field_top

    # The field stays usable meanwhile, and Esc in it stops nothing.
    box = page.locator(".home-input").first
    box.click()
    box.type("and billing-export?")
    expect(box).to_have_value("and billing-export?")
    box.press("Escape")  # closes Home open large, as it did: never Stop
    page.wait_for_timeout(300)
    assert stops == []
    if not now.count():
        page.locator("#instance-list li.home-row").click()
    expect(now).to_have_text("Reading what api-auth last said")
    expect(box).to_have_value("and billing-export?")  # the words stay

    # Step 3, then the answer, whole, with how it got there under it.
    s3 = {"at": start + 12, "words": "Running pytest -q tests/auth"}
    send(
        {
            "state": "answering",
            "since": start - 7,
            "now": s3["words"],
            "steps": [s1, s2, s3],
        }
    )
    expect(now).to_have_text("Running pytest -q tests/auth")
    send(
        {
            "state": "done",
            "at": start + 15,
            "since": start - 7,
            "took": 22,
            "text": "api-auth is green: 41 tests pass, nothing waits on you.",
            "steps": [s1, s2, s3, {"at": start + 14, "words": "Sending the answer"}],
        }
    )
    expect(reply.locator(".home-reply-text")).to_have_text(
        "api-auth is green: 41 tests pass, nothing waits on you."
    )
    expect(reply.locator(".home-reply-live")).to_have_count(0)
    how = reply.get_by_role("button", name=re.compile("How it got this"))
    expect(how).to_have_attribute("aria-expanded", "false")
    expect(reply.get_by_role("button", name="Open Home's agent")).to_be_visible()
    how.click()
    steps = reply.locator(".home-reply-steps li")
    expect(steps).to_have_text(
        [
            "Looking at your sessions",
            "Reading what api-auth last said",
            "Running pytest -q tests/auth",
            "Sending the answer",
            "Took 22 s",
        ]
    )
    assert stops == []


def test_stop_is_a_press_and_says_it_stopped(fleet, surface):
    page = surface("desk", "")
    start = time.time()
    send, stops = _stubbed(page, start)
    _open_home(page)
    reply = page.locator(".home-entry[data-id='hq1'] .home-reply")
    send(
        {
            "state": "answering",
            "since": start,
            "now": "Looking at your sessions",
            "steps": [{"at": start, "words": "Looking at your sessions"}],
        }
    )
    expect(reply.locator(".home-reply-now")).to_have_text("Looking at your sessions")
    reply.get_by_role("button", name="Stop").click()
    expect(reply.locator(".home-reply-text")).to_have_text(
        "Stopped. Ask again for a fresh answer."
    )
    assert stops == [{"entry": "hq1"}]
    expect(reply).to_have_class(re.compile(r"\bis-stopped\b"))
    expect(reply.locator(".home-reply-live")).to_have_count(0)


def test_the_phone_shows_the_same_live_line_and_the_answer(fleet, surface):
    """The phone's Home: one line that changes with the time so far and
    Stop, then the answer and "How it got this"."""
    start = time.time() - 9
    page = surface("phone", "")
    send, stops = _stubbed(page, start)
    page.reload()
    thread = page.locator(".hth-entry[data-id='hq1']")
    expect(thread).to_have_count(1, timeout=20_000)
    now = thread.locator(".hth-live-now")
    expect(now).to_have_text("Waking Home's agent…")
    page.wait_for_timeout(1500)  # the socket opens
    send({"state": "answering", "since": start, "now": "Looking at your sessions"})
    expect(now).to_have_text("Looking at your sessions")
    send(
        {
            "state": "answering",
            "since": start,
            "now": "Reading what api-auth last said",
            "steps": [
                {"at": start + 2, "words": "Looking at your sessions"},
                {"at": start + 4, "words": "Reading what api-auth last said"},
            ],
        }
    )
    expect(now).to_have_text("Reading what api-auth last said")
    expect(thread.locator(".hth-live-took")).to_have_text(re.compile(r"^\d+ s$"))
    expect(thread.get_by_role("button", name="Stop")).to_be_visible()
    expect(thread.locator(".hth-reply")).to_have_count(0)  # whole, when sent
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        from pathlib import Path

        out = Path(__file__).resolve().parents[1] / "_artifacts" / "home-answers-live"
        out.mkdir(parents=True, exist_ok=True)
        _mask(page)
        page.screenshot(path=str(out / "phone-middle-of-an-answer.png"))
    send(
        {
            "state": "done",
            "since": start,
            "took": 21,
            "text": "api-auth is green: its last run passed.",
            "steps": [
                {"at": start + 2, "words": "Looking at your sessions"},
                {"at": start + 4, "words": "Reading what api-auth last said"},
                {"at": start + 20, "words": "Sending the answer"},
            ],
        }
    )
    expect(thread.locator(".hth-reply")).to_have_text(
        "api-auth is green: its last run passed."
    )
    expect(thread.locator(".hth-live")).to_have_count(0)
    how = thread.get_by_role("button", name=re.compile("How it got this"))
    how.click()
    steps = thread.locator(".hth-steps li")
    expect(steps).to_have_text(
        [
            "Looking at your sessions",
            "Reading what api-auth last said",
            "Sending the answer",
            "Took 21 s",
        ]
    )
    assert stops == []


def test_send_now_on_a_part_waiting_its_5_s(fleet, surface):
    """router-seamless fault E: "→ heron-csv · why · goes in 5 s · Undo ·
    Send now"; Send now goes to Home's server as act now."""
    start = time.time()
    page = surface("desk", "")
    legs = []

    def waiting_entry():
        return {
            "id": "hw1",
            "at": start,
            "from": {"computer": "laptop", "this_computer": True, "via": "home"},
            "text": "the export drops the last row",
            "mode": "auto",
            "legs": [
                {
                    "id": "l1",
                    "text": "the export drops the last row",
                    "kind": "session",
                    "session": "heron-csv",
                    "computer": "laptop",
                    "this_computer": True,
                    "state": "waiting",
                    "batch": "b1",
                    "piece": "p1",
                    "seconds_left": 60,
                    "why": "It changed the csv reader today",
                    "undo": {"can": True, "words": "Takes it back before it goes."},
                }
            ],
            "reply": None,
            "kept": None,
            "state": "working",
        }

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        body["entries"] = [waiting_entry()]
        body["more"] = False
        route.fulfill(response=resp, body=json.dumps(body))

    def _leg(route):
        legs.append(route.request.post_data_json)
        e = waiting_entry()
        e["legs"][0].update(state="sent", seconds_left=None)
        route.fulfill(
            status=200, content_type="application/json", body=json.dumps({"entry": e})
        )

    page.route(re.compile(r".*/api/home(\?.*)?$"), _list)
    page.route_web_socket(re.compile(r".*/api/home/live$"), lambda ws: None)
    page.route(re.compile(r".*/api/home/leg$"), _leg)
    page.reload()
    page.locator("#instance-list li.home-row").first.click()
    leg = page.locator(".home-entry[data-id='hw1'] .home-leg")
    expect(leg).to_have_count(1, timeout=20_000)
    head = leg.locator(".home-leg-head")
    expect(head).to_contain_text("→")
    expect(head).to_contain_text("heron-csv")
    expect(head).to_contain_text("· It changed the csv reader today")
    expect(head).to_contain_text(re.compile(r"· goes in \d+ s"))
    expect(head.get_by_role("button", name="Undo")).to_be_visible()
    now = head.get_by_role("button", name="Send now")
    expect(now).to_be_visible()
    # One line on a desktop pane: Send now sits beside the place.
    assert abs(now.bounding_box()["y"] - head.locator("b").bounding_box()["y"]) < 12
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        from pathlib import Path

        out = Path(__file__).resolve().parents[1] / "_artifacts" / "home-answers-live"
        out.mkdir(parents=True, exist_ok=True)
        _mask(page)
        page.screenshot(path=str(out / "send-now.png"))
    now.click()
    expect(leg.get_by_role("button", name="Send now")).to_have_count(0)
    assert legs == [{"entry": "hw1", "leg": "l1", "act": "now"}]


SCREEN_LINE = "At a screen of its own (a sign-in or a question)"


def test_the_header_says_when_homes_agent_sits_at_a_screen_of_its_own(fleet, surface):
    """The real agent at its first-run menu read "idle" and Home's header
    said "Ready". Now the server reads its input box; with none on screen
    the header says so, with Open Home's agent beside it, which opens it."""
    page = surface("desk", "")
    sock = {}

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        body["entries"] = []
        body["more"] = False
        body["agent"] = {"state": "idle", "line": "Ready", "enabled": True}
        body["host"]["this_computer"] = True
        route.fulfill(response=resp, body=json.dumps(body))

    page.route(re.compile(r".*/api/home(\?.*)?$"), _list)
    page.route_web_socket(
        re.compile(r".*/api/home/live$"), lambda ws: sock.__setitem__("ws", ws)
    )
    page.reload()
    page.locator("#instance-list li.home-row").first.click()
    line = page.locator(".home-pane .home-agent")
    expect(line).to_have_text("Ready", timeout=20_000)
    expect(line.get_by_role("button", name="Open Home's agent")).to_have_count(0)
    page.wait_for_timeout(1500)  # the socket opens
    assert "ws" in sock, "Home never opened its live socket"
    sock["ws"].send(
        json.dumps(
            {
                "type": "agent",
                "agent": {
                    "state": "asks",
                    "line": SCREEN_LINE,
                    "enabled": True,
                    "screen": True,
                },
            }
        )
    )
    expect(line.locator(".home-agent-line")).to_have_text(SCREEN_LINE)
    expect(line).not_to_contain_text("Ready")
    button = line.get_by_role("button", name="Open Home's agent")
    expect(button).to_be_visible()
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        from pathlib import Path

        out = Path(__file__).resolve().parents[1] / "_artifacts" / "home-answers-live"
        out.mkdir(parents=True, exist_ok=True)
        _mask(page)
        page.screenshot(path=str(out / "header-at-a-screen.png"))
    button.click()
    expect(page.locator(".chat-pane")).to_be_visible(timeout=10_000)
    # Back at its prompt: Ready again, no button.
    sock["ws"].send(
        json.dumps(
            {
                "type": "agent",
                "agent": {"state": "idle", "line": "Ready", "enabled": True},
            }
        )
    )
    expect(line).to_have_text("Ready")
