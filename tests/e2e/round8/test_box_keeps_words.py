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


def _send_idea(page, words):
    _open(page)
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.type("idea: " + words)
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("idea", timeout=10_000)
    page.keyboard.press("Enter")
    expect(page.locator("#palette .dsp-piece")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")


def test_undo_works_with_the_box_open_again(fleet, surface):
    page = surface("desk", "")
    _send_idea(page, "dark mode for the pdf")
    _open(page)
    undo = page.locator(".ui-toasts").get_by_role("button", name="Undo")
    # A real press: down and up where the button is.
    spot = undo.bounding_box()
    page.mouse.move(spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(80)
    page.mouse.up()
    box = page.locator("#palette-input")
    expect(box).to_have_value("idea: dark mode for the pdf")
    page.wait_for_timeout(6000)
    last = fleet.get("/api/dispatch")["batches"][-1]
    assert [p["state"] for p in last["pieces"]] == ["undone"]
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")


def test_undo_keeps_newer_words(fleet, surface):
    page = surface("desk", "")
    _send_idea(page, "a map of the repo")
    _open(page)
    page.keyboard.type("a newer thought")
    page.keyboard.press("Escape")
    page.locator(".ui-toasts").get_by_role("button", name="Undo").click()
    box = page.locator("#palette-input")
    expect(box).to_have_value("idea: a map of the repo\na newer thought")
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")


def test_typing_the_next_thought_keeps_undo_on_screen(fleet, surface):
    page = surface("desk", "")
    _open(page)
    page.keyboard.type("idea: a quieter bell")
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("idea", timeout=10_000)
    page.keyboard.press("Enter")
    expect(page.locator("#palette .dsp-piece")).to_be_visible(timeout=20_000)
    page.keyboard.type("and the next one")
    undo = page.locator(".ui-toasts").get_by_role("button", name="Undo")
    expect(undo).to_be_visible(timeout=3000)
    undo.click()
    box = page.locator("#palette-input")
    expect(box).to_have_value("idea: a quieter bell\nand the next one")
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")


def test_choose_in_the_notice_keeps_newer_words(fleet, surface):
    page = surface("desk", "")
    _open(page)
    page.keyboard.type("the other thing is broken again on the form")
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("Choose where it goes", timeout=10_000)
    page.keyboard.press("Enter")
    held = page.locator("#palette .dsp-piece.is-held")
    expect(held).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    _open(page)
    page.keyboard.type("newer words")
    page.locator(".ui-toasts").get_by_role("button", name="Choose").click()
    expect(held).to_be_visible(timeout=10_000)
    held.get_by_role("button", name="Elsewhere…").click()
    page.get_by_role("menuitem", name="Save as an idea").click()
    expect(held).to_have_count(0, timeout=20_000)
    page.keyboard.press("Escape")
    expect(_open(page)).to_have_value("newer words")
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")
