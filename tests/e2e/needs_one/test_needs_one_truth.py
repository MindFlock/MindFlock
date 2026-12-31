"""What needs me is one number and one list, on Home's first screen
(the whole-day judge's fault 1).

The judge opened the app with ten things waiting and Home said "Say what you
want done"; the tab said one number, Home's own line another, the sidebar's
"All waiting on you" a third. Here the round-8 fleet (three agents asking,
routes stopped, work to check) opens at 1280 and at 390: Home's first screen
lists what needs you under the server's count, and the tab, Home's row, the
sidebar's "All that need you", the corner card and the phone say that count.
Nothing is answered: the fleet stays as the judge's journeys expect.
"""

from __future__ import annotations

import re

import pytest

from tests.e2e.round8._fleet import settle

expect = pytest.importorskip("playwright.sync_api").expect

ASKS = ("billing-export", "pdf-receipts", "worker-schema")


def _one(fleet) -> dict:
    settle(fleet)
    d = fleet.decisions()
    titles = {(c.get("session") or {}).get("title") for c in d["cards"]}
    assert set(ASKS) <= titles, titles
    assert d["count"] == len(d["cards"]) >= 3, d["count"]
    return d


def test_the_app_opens_on_what_needs_you_with_one_count_everywhere(fleet, surface):
    d = _one(fleet)
    n = d["count"]
    page = surface("desk", "")
    # Home is what opens, and its first screen is what needs you.
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=15_000)
    need = over.locator("section.home-need")
    expect(need).to_be_visible(timeout=15_000)
    expect(need).to_have_attribute("data-count", str(n), timeout=15_000)
    expect(over.get_by_text("Say what you want done")).to_have_count(0)
    # The three agents asking are its first rows (waiting on you comes first).
    rows = need.locator("button.home-need-btn")
    expect(rows.first).to_be_visible()
    shown = " ".join(rows.all_inner_texts())
    for t in ASKS:
        assert t in shown, (t, shown)
    if n > rows.count():
        expect(need.locator(".home-need-more")).to_have_text(
            "and %d more" % (n - rows.count())
        )
    # The tab, Home's row in the sidebar: the same number.
    expect(page.locator("#todo-btn .lb-n")).to_have_text(str(n))
    expect(page.locator("li.home-row .home-row-line")).to_contain_text(
        "%d need you" % n
    )
    # The corner card (on the first that waits) says it too.
    corner = page.locator("aside.corner-card .corner-need")
    if corner.count():
        expect(corner).to_have_text("%d need you" % n)
    # Select ▾ by state: All that need you, with the same number.
    page.get_by_role("button", name="Select sessions by state").click()
    item = page.get_by_role(
        "menuitem", name=re.compile(r"^All that need you, %d\b" % n)
    )
    expect(item).to_be_visible(timeout=5_000)
    page.keyboard.press("Escape")
    # A row opens its card in Needs you.
    rows.first.click()
    expect(page.locator("#dc-count")).to_have_text(str(n), timeout=15_000)


def test_the_corner_card_says_the_same_count(fleet, surface):
    d = _one(fleet)
    n = d["count"]
    # Projects shows no ask itself: the corner card comes for the first.
    page = surface("desk", "#projects")
    corner = page.locator("aside.corner-card")
    expect(corner).to_be_visible(timeout=20_000)
    expect(corner.locator(".corner-need")).to_have_text("%d need you" % n)


def test_the_phone_opens_on_what_needs_you_with_the_pills_count(fleet, surface):
    d = _one(fleet)
    n = d["count"]
    page = surface("phone")
    block = page.locator(".hth-needs")
    expect(block).to_be_visible(timeout=20_000)
    expect(block.locator(".hth-needs-n")).to_have_text("%d need you" % n)
    rows = block.locator("button.hth-needs-row")
    expect(rows).to_have_count(min(5, n))
    shown = " ".join(rows.all_inner_texts())
    for t in ASKS:
        assert t in shown, (t, shown)
    expect(page.get_by_text("Say what you want done")).to_have_count(0)
    pill = page.locator("button.v1-pill[data-pill=needs]").first
    expect(pill).to_contain_text("%d need you" % n)
    # A row opens the stack at that card.
    rows.first.click()
    expect(page.locator(".v1s-card").first).to_be_visible(timeout=10_000)
