"""The top box's own rows keep their sends in Home (desktop walk, update 8).

Enter in the top box sends through Home, so every send is an entry in Home's
thread. Its rows under "Where should your task go?" did not: Start a new
session started one that Home never showed, and Send to a session sent
around Home too. Both go through Home now (POST /api/home/start): an entry
with the words and where they went, the same wait with Undo, and the
session starts or hears them once it is up.
"""

from __future__ import annotations

import time

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "search-index"
FIRST = "Add a progress bar to the upload page"
#: Shares "progress bar" with FIRST, so Enter follows the send just made.
SECOND = "Also show the progress bar on the import page"


def _type(page, words):
    page.locator(".tb-box-long").click()
    box = page.locator("#palette-input")
    expect(box).to_be_visible(timeout=10_000)
    box.fill(words)
    return box


def _entry(page, words):
    return page.locator(".home-entry").filter(
        has=page.locator(".home-said", has_text=words)
    )


def test_send_to_a_session_and_start_a_new_session_are_in_home(
    mf_server, page, open_app
):
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server)
    expect(page.locator("section.home-over .home-input")).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )

    # Send to a session: nothing fits, so Enter would start one; the row's
    # Pick one chooses search-index, and Enter sends it there.
    box = _type(page, FIRST)
    dlg = page.locator("#palette")
    expect(dlg).to_contain_text("Goes to New session", timeout=20_000)
    # Its Pick one sits beside the row (the only chooser while Enter starts
    # a new session).
    pick = dlg.locator("button.wb-wrong")
    expect(pick).to_have_text("Pick one")
    pick.click()
    page.get_by_role("menuitem", name=TITLE).click()
    box.press("Enter")
    entry = _entry(page, FIRST)
    expect(entry).to_have_count(1, timeout=20_000)
    expect(entry.locator(".home-leg").first).to_contain_text(TITLE)
    # It waits with Undo before anything reaches the session.
    expect(entry.get_by_role("button", name="Undo")).to_be_visible()
    # The row's send closed the box. Sent now (not after its wait): the
    # next line follows it.
    expect(box).to_have_count(0)
    entry.get_by_role("button", name="Send now").click()
    expect(entry.locator(".home-leg").first).not_to_have_attribute(
        "data-state", "waiting", timeout=20_000
    )

    # Start a new session: Enter now follows that send; the row starts a
    # new session instead, and Home shows it.
    box = _type(page, SECOND)
    expect(dlg).to_contain_text("Goes to " + TITLE, timeout=20_000)
    row = dlg.locator(".wb-dest", has_text="Start a new session")
    row.click()  # the first click opens its choices
    row.click()  # the second does what Enter does
    entry = _entry(page, SECOND)
    expect(entry).to_have_count(1, timeout=20_000)
    leg = entry.locator(".home-leg").first
    expect(leg).not_to_contain_text(TITLE, timeout=20_000)
    # Sent now: the new session starts, and the server has two.
    entry.get_by_role("button", name="Send now").click()
    deadline = time.time() + SESSION_UP_TIMEOUT_MS / 1000
    while time.time() < deadline:
        titles = [row.get("title") for row in mf_server.state()]
        if len(titles) == 2:
            break
        time.sleep(0.25)
    assert len(titles) == 2 and TITLE in titles, titles
    expect(leg).to_contain_text([t for t in titles if t != TITLE][0], timeout=20_000)
