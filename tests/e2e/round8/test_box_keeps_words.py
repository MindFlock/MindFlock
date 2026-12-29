"""The top box loses nothing: words typed and not sent, Undo after Esc, a
message that waits for its place, and no letter that goes to a terminal."""

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402


def _open(page):
    page.get_by_role("button", name="Tell your agents anything").first.click()
    box = page.locator("#palette-input")
    expect(box).to_be_visible(timeout=10_000)
    return box


def test_words_not_sent_are_there_again(fleet, surface):
    page = surface("desk", "")
    for how in ("esc", "outside", "reload"):
        box = _open(page)
        page.keyboard.press("ControlOrMeta+A")
        words = "half a thought " + how
        page.keyboard.type(words)
        if how == "esc":
            page.keyboard.press("Escape")
        elif how == "outside":
            page.mouse.click(640, 790)
        else:
            page.reload()
        expect(page.locator("#palette-input")).to_have_count(0, timeout=10_000)
        expect(_open(page)).to_have_value(words)
        page.keyboard.press("ControlOrMeta+A")
        page.keyboard.press("Backspace")
        page.keyboard.press("Escape")


def test_letters_typed_as_the_focus_moves_stay_in_the_box(fleet, surface):
    page = surface("desk", "")
    expect(page.locator(".xterm").first).to_be_attached(timeout=20_000)
    box = _open(page)
    for _ in range(10):
        # What a session just clicked does a moment later: its terminal
        # takes the focus from under the box.
        page.evaluate(
            "() => document.querySelector('.xterm textarea, .xterm')?.focus()"
        )
        page.keyboard.type("yes 1 ")
    expect(box).to_have_value("yes 1 " * 10)
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")


def test_a_message_without_a_place_is_not_lost(fleet, surface):
    page = surface("desk", "")
    _open(page)
    page.keyboard.type("the thing is broken again on the form")
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("Choose where it goes", timeout=10_000)
    page.keyboard.press("Enter")
    expect(page.locator("#palette .dsp-piece.is-held")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    _open(page)
    row = page.locator("#palette .tbx-row").first
    expect(row).to_contain_text("Choose where it goes")
    row.click()
    held = page.locator("#palette .dsp-piece.is-held")
    expect(held).to_be_visible(timeout=10_000)
    # Placed as an idea, so the fleet's other tests see nothing of it.
    held.get_by_role("button", name="Elsewhere…").click()
    page.get_by_role("menuitem", name="Save as an idea").click()
    expect(held).to_have_count(0, timeout=20_000)
