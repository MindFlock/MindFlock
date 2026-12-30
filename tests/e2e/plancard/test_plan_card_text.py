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
    """The plan sits in the card's answer block now (w138): it is still
    formatted (a list, code), scrolls inside its own box, and all of it can
    be reached (scrolled to its end, or Show all)."""
    page = surface("phone")
    page.locator("button.v1-pill[data-pill=needs]").first.click(timeout=20_000)
    plan = page.locator(
        "section.v1s-ab section[aria-label='The plan']", has_text=PLAN_STEP
    )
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
    box = plan.first
    # Formatted: the step is a list row, the code a code block (not one line
    # of markdown text).
    expect(box.locator(".v1s-plan-li", has_text=PLAN_STEP).first).to_be_visible()
    expect(box.locator("pre.v1s-plan-code", has_text=PLAN_CODE).first).to_be_attached()
    # Once: not also as plain text in the block.
    expect(page.locator(".v1s-ab-plan")).to_have_count(0)
    # Its own box scrolls, and all of it can be reached.
    body = box.locator(".v1s-plan-body").first
    got = body.evaluate("""(b) => { const st = getComputedStyle(b);
        const tall = b.scrollHeight > b.clientHeight + 1;
        b.scrollTop = b.scrollHeight;
        const end = Math.abs(b.scrollHeight - b.clientHeight - b.scrollTop) <= 2;
        return { oy: st.overflowY, tall, end }; }""")
    assert got["oy"] in ("auto", "scroll"), got
    assert not got["tall"] or got["end"], got
    show = box.locator("button.v1s-plan-all")
    if show.count():
        show.first.click()
        expect(box).to_have_attribute("data-all", "true")
    # Reached the way a person does: scrolling the card to it (the card can
    # be taller than the screen, e.g. with its project line above the plan).
    code = box.locator("pre.v1s-plan-code", has_text=PLAN_CODE).first
    code.scroll_into_view_if_needed()
    expect(code).to_be_in_viewport()


def test_the_cards_menu_has_open_session_once(fleet, surface):
    page = surface("desk", "#needs-you/rate-limit-plan")
    card = _plan_card(page)
    card.locator("button.dc-more-btn").first.click()
    items = page.get_by_role("menuitem")
    expect(items.first).to_be_visible(timeout=5_000)
    words = [t.strip() for t in items.all_inner_texts()]
    opens = [w for w in words if OPEN_SESSION.match(w.splitlines()[0])]
    assert len(opens) == 1, words
