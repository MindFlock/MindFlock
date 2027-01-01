"""Five tasks typed in a row make five sessions, with Enter only (the lead's
router rule (b), from the desktop walk: "Speed up the login page", typed
right after "Add a dark mode toggle to settings" started its session, went
into that session).

A moment after a send STARTED a session, a task of its own that shares
nothing with that first task is asked, "New session" first, and Enter takes
it. A follow-up ("also …") still goes to the session just started.
"""

from __future__ import annotations

import time

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS

expect = pytest.importorskip("playwright.sync_api").expect

TASKS = [
    "Add a dark mode toggle to settings",
    "Speed up the login page",
    "Write tests for the date parser",
    "Translate the error messages into Spanish",
    "Fix the broken footer links",
]
ALSO = "also make it dark by default"


def _type(page, words):
    box = page.locator("#palette-input")
    if not box.is_visible():
        page.locator(".tb-box-long").click()
    expect(box).to_be_visible(timeout=10_000)
    box.fill(words)
    return box


def _titles(mf_server):
    return [row.get("title") for row in mf_server.state()]


def _next_session(mf_server, before):
    """The session that started after ``before``, once the server has it
    (each line waits out its few seconds with Undo first, untouched)."""
    deadline = time.time() + SESSION_UP_TIMEOUT_MS / 1000 + 10
    while time.time() < deadline:
        now = _titles(mf_server)
        new = [t for t in now if t not in before]
        if new:
            return new[0]
        time.sleep(0.25)
    raise AssertionError("no new session after %s" % before)


def test_five_tasks_make_five_sessions_with_enter_only(mf_server, page, open_app):
    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server)
    expect(page.locator("section.home-over .home-input")).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )
    dlg = page.locator("#palette")
    enter_row = dlg.locator(".tbx-row.is-dispatch")
    made = []
    for n, task in enumerate(TASKS):
        box = _type(page, task)
        if made:
            # A moment after the last one started: asked here, a new
            # session first (Enter), the session just started second.
            expect(enter_row).to_contain_text("Start a new session", timeout=20_000)
            expect(enter_row).to_contain_text(made[-1] + " just started on other work")
            expect(
                dlg.locator(".wb-dest", has_text="Send to " + made[-1])
            ).to_be_visible()
            expect(
                dlg.locator(".wb-dest", has_text="Start a new session")
            ).to_have_count(0)
        else:
            expect(enter_row).to_contain_text("Goes to New session", timeout=20_000)
        box.press("Enter")
        made.append(_next_session(mf_server, made))
        assert len(_titles(mf_server)) == n + 1, _titles(mf_server)

    # A follow-up still goes to the session just started.
    box = _type(page, ALSO)
    expect(enter_row).to_contain_text("Goes to " + made[-1], timeout=20_000)
    box.press("Enter")
    entry = page.locator(".home-entry").filter(
        has=page.locator(".home-said", has_text=ALSO)
    )
    expect(entry).to_have_count(1, timeout=20_000)
    expect(entry.locator(".home-leg").first).to_contain_text(made[-1])
    assert len(_titles(mf_server)) == 5, _titles(mf_server)
