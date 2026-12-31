"""Who Home's field talks to, as a person meets it (core: routes/dispatch.py's
target; the field: components/home/homeTalk.ts).

Attention first: pressing a session's line in Home talks to that session,
the field and Send say so ("Talking to search-index", "Send to
search-index"), and a line that names nothing goes there. Only a clear lead
leaves it ("tell flaky-ci to ..."). × is Best place again. Twenty quiet
minutes and it lapses by itself (the page's clock stubbed forward).

At the two sizes a person uses: 1280 x 800 and the web app at 390 x 844.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: A send sets who Home talks to when its line leaves: the Undo grace (5 s)
#: and the field's read after it.
LEFT_MS = 15_000

SHOTS = Path(__file__).resolve().parents[1] / "_artifacts" / "hometalk"

#: Pictures name no real machine: host names read "laptop".
_MASK = """() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const v = n.nodeValue.replace(/[A-Za-z0-9-]+\\.local\\b/gi, 'laptop');
    if (v !== n.nodeValue) n.nodeValue = v; } }"""


def _shot(page, name: str) -> None:
    if os.environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.evaluate(_MASK)
        page.screenshot(path=str(SHOTS / (name + ".png")))


def _home(page):
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=15_000)
    field = over.locator("textarea.home-input")
    expect(field).to_be_visible(timeout=10_000)
    send = over.locator(".home-field").get_by_role(
        "button", name=re.compile(r"^Send( to .+)?$")
    )
    return over, field, send


def _went_to(fleet, words: str, timeout: float = 30.0) -> list:
    """The sessions Home's entry with ``words`` went to, once its lines have
    gone (past their Undo grace): who Home talks to follows the line that
    landed last, so each step waits for its own, as a person reading the
    thread does."""
    end = time.time() + timeout
    seen = None
    while time.time() < end:
        for e in fleet.get("/api/home").get("entries") or []:
            if (e.get("text") or "").strip() == words and e.get("legs"):
                seen = e["legs"]
                if all(l.get("state") in ("sent", "queued") for l in seen):
                    return [l.get("session") for l in seen]
        time.sleep(0.4)
    raise AssertionError("%r did not go: its legs are %r" % (words, seen))


def _say(field, words: str) -> None:
    field.fill(words)
    field.press("Enter")
    expect(field).to_have_value("")


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_a_session_pressed_in_home_is_who_its_lines_go_to(fleet, surface, kind):
    fleet.post("/api/home/target", {"title": ""})  # Best place to start from
    page = surface(kind, "#home")
    over, field, send = _home(page)
    expect(send).to_have_text("Send")
    expect(over.locator(".home-talking")).to_have_count(0)

    # A line for search-index, by name: its line in Home's thread, and Home
    # talks to search-index (a send is attention).
    first = "tell search-index to add a docstring to reindex (%s)" % kind
    _say(field, first)
    assert _went_to(fleet, first) == ["search-index"]
    # (When the line leaves: after its 5 s Undo grace.)
    chip = over.locator(".home-talking")
    expect(chip).to_have_text(re.compile(r"Talking to\s*search-index"), timeout=LEFT_MS)

    # A clear lead leaves it: the line goes to flaky-ci, and Home talks to
    # flaky-ci after.
    other = "tell flaky-ci to rerun the dashboard test (%s)" % kind
    _say(field, other)
    assert _went_to(fleet, other) == ["flaky-ci"]
    expect(send).to_have_text("Send to flaky-ci", timeout=LEFT_MS)

    # Pressing search-index's line: Home talks to it, and says so before
    # Enter.
    talk = (
        over.locator(".home-entry")
        .filter(has_text=first)
        .locator(".home-leg-talk")
        .filter(has_text="search-index")
    )
    talk.click()
    expect(chip).to_have_text(re.compile(r"Talking to\s*search-index"))
    expect(send).to_have_text("Send to search-index")
    expect(over.locator(".home-hint").first).to_contain_text(
        "Lines that name nothing go to search-index"
    )
    _shot(page, "talking-to-%s" % kind)

    # A line that names nothing goes there.
    plain = "also cover the empty index case (%s)" % kind
    _say(field, plain)
    assert _went_to(fleet, plain) == ["search-index"]

    # × is Best place: no chip, Send is Send.
    expect(chip).to_have_count(1)
    over.locator(".home-talking-off").click()
    expect(chip).to_have_count(0)
    expect(send).to_have_text("Send")
    got = fleet.get("/api/home/target")
    assert got.get("target") is None, got
    _shot(page, "best-place-%s" % kind)


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_twenty_quiet_minutes_and_it_is_best_place_again(fleet, surface, kind):
    fleet.post("/api/home/target", {"title": ""})
    page = surface(kind, "#home")
    page.clock.install()
    page.reload()
    over, field, send = _home(page)
    line = "tell search-index to log each reindex run (%s)" % kind
    _say(field, line)
    assert _went_to(fleet, line) == ["search-index"]
    talk = (
        over.locator(".home-entry")
        .filter(has_text=line)
        .locator(".home-leg-talk")
        .filter(has_text="search-index")
    )
    expect(talk).to_be_visible(timeout=15_000)
    talk.click()
    expect(send).to_have_text("Send to search-index")

    # Ten minutes: still talking to it.
    page.clock.fast_forward("10:00")
    page.wait_for_timeout(300)
    expect(send).to_have_text("Send to search-index")
    # Twenty-one: lapsed, by the page's own clock (no reload, no send).
    page.clock.fast_forward("11:00")
    expect(over.locator(".home-talking")).to_have_count(0, timeout=5_000)
    expect(send).to_have_text("Send")


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_the_last_line_sent_wins_and_best_place_holds_against_late_lines(
    fleet, surface, kind
):
    """No waiting for lines to land between steps: two lines sent one after
    the other, the first to a session that may be busy, so it can land
    second; who Home talks to follows the order they were SENT. Then × while
    a line is still in its Undo grace: it lands after × and keeps its own
    destination, and Home stays at Best place."""
    fleet.post("/api/home/target", {"title": ""})
    page = surface(kind, "#home")
    over, field, send = _home(page)
    first = "tell search-index to note the reindex time (%s)" % kind
    second = "tell flaky-ci to keep the dashboard test quiet (%s)" % kind
    _say(field, first)
    _say(field, second)  # at once: the first is still in its grace
    assert _went_to(fleet, first) == ["search-index"]
    assert _went_to(fleet, second) == ["flaky-ci"]
    expect(send).to_have_text("Send to flaky-ci", timeout=LEFT_MS)

    late = "and keep the old checks too (%s)" % kind
    _say(field, late)
    over.locator(".home-talking-off").click()  # before the line lands
    expect(send).to_have_text("Send")
    assert _went_to(fleet, late) == ["flaky-ci"]  # its own destination
    # Read again after it landed: still Best place.
    page.wait_for_timeout(2_000)
    expect(over.locator(".home-talking")).to_have_count(0)
    expect(send).to_have_text("Send")
    assert fleet.get("/api/home/target").get("target") is None
