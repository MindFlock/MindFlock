"""The whole-day judge's small joins, walked (faults 14 and 18).

Sleep tells one story everywhere: opening a sleeping session to read it does
not wake it (that would spend the memory it gave back); your next message
does. The judge's own journey (test_day_journeys.py::test_opening_a_sleeping_
session_wakes_it_as_the_menu_says) asserts the other story in its last lines
(opening wakes it); these walk the story the menu, the pane, the phone and
the docs now tell. Same fleet and fixtures (conftest.py).
"""

from __future__ import annotations

import re
import time

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

TITLE = "worker-api"


def _asleep(fleet, title: str) -> bool:
    return bool((fleet.row(title) or {}).get("sleeping"))


def _wait(pred, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.5)
    return pred()


def _row(page, title: str):
    row = page.locator("li.inst[data-title='%s']" % title)
    quiet = page.get_by_text(" quiet").locator("visible=true")
    if not row.is_visible() and quiet.count():
        quiet.first.click()
    row.scroll_into_view_if_needed()
    return row


def _sleep_from_menu(page, fleet, title: str):
    row = _row(page, title)
    row.click(button="right")
    item = page.get_by_role("menuitem", name="Sleep").first
    expect(item).to_contain_text("Wakes on your next message")
    item.click()
    assert _wait(lambda: _asleep(fleet, title), 15), "Sleep did not put it to sleep"
    page.keyboard.press("Escape")
    return row


def test_a_sleeping_session_opened_to_read_stays_asleep_and_your_message_wakes_it(
    fleet, surface
):
    page = surface("desk", "#terminals")
    row = _sleep_from_menu(page, fleet, TITLE)
    row.click()
    pane = page.locator(".pane").filter(has=page.locator(".tile-body-asleep")).first
    expect(pane).to_be_visible(timeout=10_000)
    expect(pane).to_contain_text("Wakes on your next message")
    # Opened to read: it stays asleep (no memory spent).
    time.sleep(6)
    assert _asleep(
        fleet, TITLE
    ), "opening it woke it, though it says your next message does"
    box = pane.get_by_role("textbox", name="Message to %s" % TITLE)
    box.fill("what is left to do here?")
    box.press("Enter")
    assert _wait(lambda: not _asleep(fleet, TITLE), 30), "the message did not wake it"


PHONE_TITLE = "docs-refresh"  # finished and idle; the desk walk above wakes worker-api


def test_the_phone_opens_a_sleeping_session_without_waking_it(fleet, surface):
    said = []
    # Sleep's own safety rules hold (turn ended, nothing attached): ask
    # again for a moment while the fleet settles.
    assert _wait(
        lambda: said.append(fleet.post("/api/instances/%s/sleep" % PHONE_TITLE))
        or said[-1][0] < 300,
        30,
    ), said[-1]
    assert _wait(lambda: _asleep(fleet, PHONE_TITLE), 15)
    page = surface("phone")
    # Opened by its own link (what a notification taps through to): a
    # finished session sits in Needs you, not on the overview's list.
    page.goto(fleet.base_url + "/m?s=" + PHONE_TITLE)
    expect(page.locator("#status")).to_contain_text(
        "Asleep. Wakes on your next message", timeout=15_000
    )
    time.sleep(6)
    assert _asleep(fleet, PHONE_TITLE), "the phone woke it by opening it"

    # Every tab says so (laptop L1): Diff in its own panel, Shell with where
    # the waking message goes, and back on the agent's tab the line again.
    # (The 1.0 page says it in the toast under the header, the older one in
    # the status line: whichever is on screen.)
    def said(words):
        return page.locator("#status:visible, #fl-session-toast:visible").filter(
            has_text=words
        )

    page.locator('.tab[data-tab="diff"]').tap()
    expect(said("Asleep. Wakes on your next message").first).to_be_visible(
        timeout=10_000
    )
    # The line never covers the file bar (laptop L8): it starts under it, so
    # the name of the file between the arrows stays readable however many
    # rows the line takes (the restart wording wraps to two on a phone).
    page.wait_for_timeout(300)
    over = page.evaluate(
        """() => { const h = document.getElementById('diff-head');
          if (!h || !h.getBoundingClientRect().height) return 'no file bar';
          const low = h.getBoundingClientRect().bottom;
          return [...document.querySelectorAll('#status, #fl-session-toast')]
            .filter(e => e.offsetParent !== null && e.getBoundingClientRect().height)
            .filter(e => e.getBoundingClientRect().top < low - 0.5)
            .map(e => [e.id, Math.round(e.getBoundingClientRect().top), Math.round(low)]); }"""
    )
    assert over == [], over
    page.locator('.tab[data-tab="shell"]').tap()
    shell_line = (
        r"^The agent is asleep\. It wakes on your next message in (Terminal|Agent)$"
    )
    expect(said(re.compile(shell_line)).first).to_be_visible(timeout=15_000)
    page.locator('.tab[data-tab="agent"]').tap()
    expect(said("Asleep. Wakes on your next message").first).to_be_visible(
        timeout=15_000
    )
    assert _asleep(fleet, PHONE_TITLE), "walking the tabs woke it"
    page.locator("#compose").fill("what is left to do here?")
    page.locator("#send").tap()
    assert _wait(
        lambda: not _asleep(fleet, PHONE_TITLE), 30
    ), "the phone's message did not wake it"


def test_the_row_menu_is_short(fleet, surface):
    page = surface("desk", "#terminals")
    _row(page, "api-auth").click(button="right")
    menu = page.get_by_role("menu").first
    expect(menu).to_be_visible(timeout=10_000)
    labels = [t.strip() for t in page.get_by_role("menuitem").all_inner_texts()]
    assert 0 < len(labels) <= 14, labels  # twelve, More, and a Wake/Resume at most
    assert "More" in " ".join(labels)
    for gone in ("Move to a folder", "Move to repo", "Queue prompt", "Pause session"):
        assert not any(gone in t for t in labels), (gone, labels)
    page.keyboard.press("Escape")
