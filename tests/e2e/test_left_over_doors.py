"""Left over is one press from where disk space is spoken of (the lead's u9
item 3, from the desktop walk: once the Delete toast was gone, Left over
was three presses down, Needs you › Your list › Left over, under a name
that does not say it).

The computer menu in the lower bar, under "Clean up this computer", and
Settings › Disk cleanup each have "Open Left over".
"""

from __future__ import annotations

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS

expect = pytest.importorskip("playwright.sync_api").expect

#: Left over's own first words (its tab's lede, or its empty state).
LEFT_OVER = "What closed and deleted sessions left behind|Nothing left over"


def _on_left_over(page):
    import re

    expect(page.get_by_role("tab", name="Left over")).to_have_attribute(
        "aria-selected", "true", timeout=15_000
    )
    expect(page.locator("#decisions-view")).to_contain_text(re.compile(LEFT_OVER))


def test_the_computer_menu_opens_left_over(mf_server, page, open_app):
    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server)
    item = page.locator(".mf-computer-item").first
    expect(item).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    item.click()
    door = page.get_by_role("menuitem", name="Open Left over")
    expect(door).to_be_visible(timeout=10_000)
    door.click()
    _on_left_over(page)


def test_disk_cleanup_opens_left_over(mf_server, page, open_app):
    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server, "/#settings/cleanup")
    row = page.locator("#cleanup-left-over")
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    row.get_by_role("button", name="Open Left over").click()
    _on_left_over(page)
    # Settings went: Left over is the page now.
    expect(page.locator("#cleanup-left-over")).to_have_count(0)
