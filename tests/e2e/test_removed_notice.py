"""Recently closed says once what the age rule took off the list (GET
/api/recent ``removed_notice``), on the web and on the phone, until Dismiss tells
the server it was seen (POST /api/recently-closed/removed-notice/seen)."""

from __future__ import annotations

import json
import time

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

WORDS = "3 closed sessions with nothing left to reopen were removed from this list."


def _seed(srv, n=3):
    """What the age rule leaves when it takes rows: the notice beside the
    recently-closed store in the server's home."""
    path = srv.home / ".mindflock" / "recently_closed_removed.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"count": n, "at": time.time()}), encoding="utf-8")


def _notice(srv):
    return srv.api("/api/recent").get("removed_notice")


def test_recently_closed_says_once_what_the_age_rule_removed(mf_server, page, open_app):
    _seed(mf_server)
    assert _notice(mf_server)["count"] == 3
    open_app(mf_server)
    # More › Recently closed (the footer's button shows only once something
    # was closed; this list has no rows, only the notice).
    page.locator("#more-btn").click()
    page.locator("#more-menu [aria-label^='Recently closed']").first.click()
    line = page.locator("#recent-dialog .recent-notice")
    expect(line).to_have_text(WORDS + "Dismiss", timeout=10_000)
    # Above the filter and the rows.
    top = line.bounding_box()["y"]
    assert top < page.locator("#recent-dialog .dlg-filter-row").bounding_box()["y"]
    line.get_by_role("button", name="Dismiss").click()
    expect(line).to_have_count(0)
    deadline = time.time() + 5
    while _notice(mf_server) is not None and time.time() < deadline:
        time.sleep(0.2)
    assert _notice(mf_server) is None, "Dismiss did not tell the server"

    # The phone's closed list says it too (a new notice), and Dismiss there.
    _seed(mf_server, n=3)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(mf_server.base_url + "/m")
    page.wait_for_timeout(1500)
    page.evaluate("() => document.getElementById('sessions-recent').click()")
    phone = page.locator("#recent-sheet #recent-notice")
    expect(phone).to_be_visible(timeout=10_000)
    expect(phone).to_contain_text(WORDS)
    assert (
        phone.bounding_box()["y"]
        <= page.locator("#recent-sheet #recent-list").bounding_box()["y"]
    )
    phone.get_by_role("button", name="Dismiss").click()
    expect(phone).to_be_hidden()
    deadline = time.time() + 5
    while _notice(mf_server) is not None and time.time() < deadline:
        time.sleep(0.2)
    assert _notice(mf_server) is None, "the phone's Dismiss did not tell the server"
