"""A plan waiting for your go is read on its card, everywhere it is answered
(judge 2, D1 and N2: the desktop card said "Wants to start on this plan" and
showed no plan; the lead fixed the stack's kind in c47cccb26). Held here in
the real app on the preview's ``plan-card`` scenario:

* the desktop's Needs you card carries the plan's own text;
* so does the phone's card (``/m``, its stack);
* so does the card of the list (Needs you's All at once);
* the card's ⋯ menu has "Open session" once ("Open session" and "Open the
  session" were both there).
"""

from __future__ import annotations

import re

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

#: Words of rate-limit-plan's plan body (not its title, which the headline
#: carries anyway): a step of its list, and its code.
PLAN_STEP = "token bucket per API key"
PLAN_CODE = "TokenBucket(rate=10, burst=20)"
#: The head of the session's card in the stack.
CARD = "#decisions-view article.dc-card[data-size=full]"
#: Every way the menu could word opening the session.
OPEN_SESSION = re.compile(r"^\s*Open (the )?session\s*$", re.I)


def _plan_card(page):
    card = page.locator(CARD).first
    expect(card.locator(".dc-session")).to_have_text("rate-limit-plan", timeout=20_000)
    return card


def test_the_desktop_card_shows_the_plan(fleet, surface):
    page = surface("desk", "#needs-you/rate-limit-plan")
    card = _plan_card(page)
    expect(card).to_contain_text(PLAN_STEP, timeout=15_000)
    expect(card).to_contain_text(PLAN_CODE)


def test_the_list_card_shows_the_plan(fleet, surface):
    page = surface("desk", "#needs-you/rate-limit-plan")
    _plan_card(page)
    page.locator(".lb-seg").get_by_text("All at once", exact=True).first.click()
    expect(page.locator("#decisions-view")).to_have_attribute(
        "data-mode", "list", timeout=10_000
    )
    card = _plan_card(page)
    expect(card).to_contain_text(PLAN_STEP, timeout=15_000)


def test_the_phone_card_shows_the_plan(fleet, surface):
    page = surface("phone")
    page.locator("button.v1-pill[data-pill=needs]").first.click(timeout=20_000)
    plan = page.locator("section[aria-label='The plan']", has_text=PLAN_STEP)
    # The stack shows one card at a time: Not now walks to the next.
    for _ in range(4):
        if plan.count():
            break
        page.wait_for_timeout(1_500)
        if not plan.count():
            later = page.get_by_role("button", name=re.compile(r"^Not now", re.I))
            if later.count():
                later.first.click()
    expect(plan.first).to_be_visible(timeout=15_000)
    expect(plan.first).to_contain_text(PLAN_CODE)


def test_the_cards_menu_has_open_session_once(fleet, surface):
    page = surface("desk", "#needs-you/rate-limit-plan")
    card = _plan_card(page)
    card.locator("button.dc-more-btn").first.click()
    items = page.get_by_role("menuitem")
    expect(items.first).to_be_visible(timeout=5_000)
    words = [t.strip() for t in items.all_inner_texts()]
    opens = [w for w in words if OPEN_SESSION.match(w.splitlines()[0])]
    assert len(opens) == 1, words
