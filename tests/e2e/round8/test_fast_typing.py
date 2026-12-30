"""Fast typing loses no letter (dictation, a text expander, a quick hand).

An effect that sets state to the value it already has, on every letter, is a
nested update to React: after 50 with no pause it refuses the next one, and
the box is put back to the text before that letter. New lost one about every
50 letters that way.
"""

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

TEXT = "Fix the login page so that it keeps the name you typed; " * 5


def _typed(page, box) -> list:
    """What each of three goes at TEXT left in the box, when not TEXT."""
    wrong = []
    for _ in range(3):
        box.fill("")
        box.type(TEXT)
        got = box.input_value()
        if got != TEXT:
            wrong.append((len(TEXT) - len(got), got[:80]))
    box.fill("")
    return wrong


def test_the_new_box_keeps_every_letter(fleet, surface):
    # + New is Home's field with New session chosen: its cards are read
    # again as the words change, and no letter is lost meanwhile.
    page = surface("desk", "")
    page.locator("#new-btn").click()
    box = page.locator(".home-input")
    expect(box).to_be_visible(timeout=10_000)
    expect(page.locator(".home-mode[aria-checked=true]")).to_have_text("New session")
    assert not _typed(page, box)


def test_the_top_box_keeps_every_letter(fleet, surface):
    page = surface("desk", "")
    # Its button, not a key: ⌘K opens it on a Mac only.
    page.get_by_role("button", name="Tell your agents anything").first.click()
    box = page.locator("input:focus, textarea:focus").first
    expect(box).to_be_visible(timeout=10_000)
    assert not _typed(page, box)


def test_a_cards_note_keeps_every_letter(fleet, surface):
    page = surface("desk", "#needs-you")
    card = page.locator("#decisions-view article.dc-card[data-size=full]").first
    expect(card).to_be_visible(timeout=15_000)
    page.wait_for_timeout(700)  # the card takes no answer for 500 ms
    page.keyboard.press("n")
    box = card.locator("textarea").first
    expect(box).to_be_visible(timeout=10_000)
    assert not _typed(page, box)


def test_the_phones_box_keeps_every_letter(fleet, surface):
    page = surface("phone", "")
    # The phone opens on Home: its "‹ Sessions" goes to the list, as a
    # person does, and the list's bar opens the box.
    home = page.locator(".hth").first
    expect(home).to_be_visible(timeout=20_000)
    page.locator(".hth-back").first.click()
    expect(home).to_be_hidden()
    page.get_by_role("button", name="Tell your agents anything").first.click()
    box = page.locator("textarea:visible, input[type=text]:visible").first
    expect(box).to_be_visible(timeout=10_000)
    assert not _typed(page, box)


def test_a_letter_typed_right_after_new_is_not_lost(fleet, surface):
    # + New is pressed and the field takes the keyboard a few milliseconds
    # later; a letter typed in between went to the button and was lost
    # ("quick heron" arrived as "uick heron"). The press and the keys go to
    # the browser one after the other, with nothing waited for in between.
    page = surface("desk", "")
    btn = page.locator("#new-btn")
    expect(btn).to_be_visible(timeout=10_000)
    b = btn.bounding_box()
    at = {
        "x": b["x"] + b["width"] / 2,
        "y": b["y"] + b["height"] / 2,
        "button": "left",
        "clickCount": 1,
    }
    cdp = page.context.new_cdp_session(page)
    box = page.locator(".home-over .home-input")
    wrong = []
    for n in range(12):
        # Keys with nothing between them, and keys a frame apart: a caret set
        # late put letters in the wrong order ("qick heronu") on a real
        # laptop. This machine never showed it, so the order's own proof is
        # homeHeldKeys.test.ts and that laptop's check; this keeps the gaps.
        gap = (0, 15, 30)[n % 3]
        cdp.send("Input.dispatchMouseEvent", {"type": "mousePressed", **at})
        cdp.send("Input.dispatchMouseEvent", {"type": "mouseReleased", **at})
        page.keyboard.type("quick heron", delay=gap)
        expect(box).to_be_focused(timeout=10_000)
        page.wait_for_timeout(150)
        got = box.input_value()
        if got != "quick heron":
            wrong.append((n, got))
        box.fill("")
        page.locator('.home-over button[aria-label="Close Home"]').click()
        expect(page.locator(".home-over")).to_have_count(0, timeout=10_000)
    assert not wrong, wrong
