"""The corner card's ways out (docs/qa/1.0-leaving-and-returning.md): each
one is taken after the person went to the card (Alt+A), and the page is
read after it: where the person is, where the keys are, and the card.

Nothing here answers the card: the fleet stays as the walk after it expects.
"""

from __future__ import annotations

import re

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

CARD = "aside.corner-card"

#: Where the person is, where the keys are and what the card shows.
STATE = """
() => {
  const c = document.querySelector('aside.corner-card');
  const a = document.activeElement;
  return {hash: location.hash, host: location.host,
          card: c ? ((c.querySelector('.corner-headline') || {}).textContent || '') : null,
          armed: !!c && c.matches(':focus-within'),
          focus: a ? (a.id || a.tagName.toLowerCase()) : '',
          entries: history.length};
}
"""


def _card_in_needs_you(page, went):
    """The card the corner showed, on Needs you: its article, named by its
    session and its whole headline. Once the prompt is read, the card's
    heading is the ask ("Wants to run a command") and the command sits in its
    answer block ("Allow this? $ rm -rf build/receipts"), so the corner's
    headline is not one run of text there (CI 631)."""
    return page.locator("main").get_by_role("article", name=went["card"])


def _went_to_the_card(page):
    """On Reports, the keys on the Incoming tab, then Alt+A to the card."""
    page.set_viewport_size({"width": 1500, "height": 950})
    page.evaluate("location.hash = '#reports'")
    expect(page.locator(CARD)).to_be_visible(timeout=20_000)
    page.wait_for_timeout(1800)  # past its first moments: a key is taken
    page.locator("#intake-btn").focus()
    page.keyboard.press("Alt+a")
    page.wait_for_function(
        "() => document.querySelector('aside.corner-card').matches(':focus-within')"
    )
    return page.evaluate(STATE)


def test_escape_goes_back_to_where_the_keys_were_and_the_card_stays(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.keyboard.press("Escape")
    now = page.evaluate(STATE)
    assert now["focus"] == "intake-btn", now
    assert now["card"] == went["card"] and not now["armed"], now
    assert now["hash"] == "#reports", now


def test_a_click_elsewhere_goes_there_and_the_card_stays(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.locator("#reports-page").click(position={"x": 300, "y": 300})
    now = page.evaluate(STATE)
    assert not now["armed"] and now["focus"] == "reports-page", now
    assert now["card"] == went["card"], now


def test_a_tab_goes_there_and_needs_you_has_the_card_itself(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.locator("#view-terminals-btn").click()
    expect(page).to_have_url(re.compile(r"#terminals$"))
    page.get_by_role("tab", name="Needs you").first.click()
    page.wait_for_timeout(600)
    now = page.evaluate(STATE)
    assert now["hash"].startswith("#needs-you") and now["card"] is None, now
    # The card it was is on the page, not in the corner.
    expect(_card_in_needs_you(page, went)).to_be_visible()


def test_back_changes_place_once_and_stays_in_mindflock(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.go_back()
    page.wait_for_timeout(600)
    now = page.evaluate(STATE)
    # Going to the card took no history entry: Back undoes the move to
    # Reports, the place before it, and never leaves MindFlock.
    assert now["host"] == went["host"] and now["hash"] != "#reports", now
    assert now["entries"] == went["entries"], now


def test_a_reload_shows_the_card_again_without_taking_the_keys(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.reload()
    expect(page.locator(CARD)).to_be_visible(timeout=20_000)
    page.wait_for_timeout(1500)
    now = page.evaluate(STATE)
    assert now["hash"] == "#reports" and now["card"] == went["card"], now
    assert not now["armed"], now


def test_later_stays_later_after_a_reload(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    page.locator(CARD + " button.corner-later-text").click()
    page.wait_for_function(
        "(was) => ((document.querySelector('aside.corner-card .corner-headline') || {}).textContent || '') !== was",
        arg=went["card"],
    )
    page.reload()
    page.wait_for_timeout(3000)
    assert page.evaluate(STATE)["card"] != went["card"]


def test_answer_in_needs_you_opens_the_card_there_like_a_tab(fleet, surface):
    page = surface("desk", "")
    went = _went_to_the_card(page)
    # Its way to Needs you: "Answer in Needs you" under a prompt's own
    # answers, or Answer on a card with none (a pause, a review): both open
    # the card there (CornerCard openCard). Which card the corner shows is
    # the shared fleet's order at that moment.
    page.locator(CARD + " :is(button.corner-open, button.corner-answer)").click()
    expect(page).to_have_url(re.compile(r"#needs-you"))
    expect(_card_in_needs_you(page, went)).to_be_visible()
    # A change of view, as a tab is: no history entry of its own, so Back
    # goes where it goes from Reports, and stays in MindFlock.
    assert page.evaluate(STATE)["entries"] == went["entries"]
    page.go_back()
    page.wait_for_timeout(600)
    now = page.evaluate(STATE)
    assert now["host"] == went["host"] and now["hash"] == "#terminals", now
