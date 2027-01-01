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


def _sent(page, words):
    """Enter sends the whole text to Home: the box stays open, empty, for
    the next thought; the send is an entry in Home's thread (Lately in Home,
    in the box), and while Home is off screen one notice says what is still
    to come (Undo while it waits, Choose for a part that needs a place)."""
    box = page.locator("#palette-input")
    expect(box).to_have_value("", timeout=20_000)
    expect(box).to_be_focused()
    expect(
        page.locator("#palette .tbx-row").filter(has_text=words).first
    ).to_be_visible(timeout=20_000)


def _notice(page, words):
    return page.locator(".ui-toasts .ui-toast").filter(has_text=words).first


def _held(page, words):
    """The part waiting for a place, in the entry Home's thread keeps for
    these words (the entry shows what was sent, its part where it waits)."""
    entry = page.locator(".home-entry").filter(
        has=page.locator(".home-said", has_text=words)
    )
    return entry.locator(".home-leg.is-held")


def _place_as_idea(page, held):
    """Placed as an idea, so the fleet's other tests see nothing of it."""
    held.get_by_role("button", name="Elsewhere…").click()
    page.get_by_role("menuitem", name="Save as an idea").click()
    expect(held).to_have_count(0, timeout=20_000)


def test_a_message_without_a_place_is_not_lost(fleet, surface):
    page = surface("desk", "")
    _open(page)
    words = "the thing is broken again on the form"
    page.keyboard.type(words)
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("Choose where it goes", timeout=10_000)
    page.keyboard.press("Enter")
    _sent(page, words)
    # Not lost: the notice says it waits for a place...
    expect(_notice(page, "Not sent yet")).to_be_visible(timeout=20_000)
    # ...and the box, closed and opened again, has it in Lately in Home, held.
    page.keyboard.press("Escape")
    _open(page)
    row = page.locator("#palette .tbx-row").filter(has_text=words).first
    expect(row).to_contain_text("Not sent yet: choose where it goes", timeout=10_000)
    row.click()
    held = _held(page, words)
    expect(held).to_be_visible(timeout=10_000)
    _place_as_idea(page, held)


def _send_idea(page, words):
    _open(page)
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.type("idea: " + words)
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("idea", timeout=10_000)
    page.keyboard.press("Enter")
    _sent(page, words)
    expect(_notice(page, "Sending it")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")


def _aim(page, button):
    """The pointer on the button where it is now, as a person's is before
    they press. The corner stack moves its toasts clear of a card that comes
    or grows (lib/cornerStack), so a spot read a moment earlier can be
    stale: on a slow browser the press landed where the notice had been, on
    a terminal, and the box closed with nothing undone. So: aim, and aim
    again until the button holds still under the pointer."""
    was = None
    for _ in range(50):
        spot = button.bounding_box()
        x, y = spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2
        page.mouse.move(x, y)
        under = button.evaluate(
            "(b, [x, y]) => b.contains(document.elementFromPoint(x, y))", [x, y]
        )
        if under and was == (x, y):
            return
        was = (x, y) if under else None
        page.wait_for_timeout(100)
    raise AssertionError(
        "the Undo button never held still under the pointer: %r" % (spot,)
    )


def test_undo_works_with_the_box_open_again(fleet, surface):
    page = surface("desk", "")
    _send_idea(page, "dark mode for the pdf")
    _open(page)
    undo = page.locator(".ui-toasts").get_by_role("button", name="Undo")
    # A real press: down and up where the button is.
    _aim(page, undo)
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
    _sent(page, "a quieter bell")
    # The next thought, in the box at once: Undo stays on screen beside it.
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
    words = "the other thing is broken again on the form"
    page.keyboard.type(words)
    first = page.locator("#palette .tbx-row").first
    expect(first).to_contain_text("Choose where it goes", timeout=10_000)
    page.keyboard.press("Enter")
    _sent(page, words)
    expect(_notice(page, "Not sent yet")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    _open(page)
    page.keyboard.type("newer words")
    # Choose opens Home on the part that needs a place.
    page.locator(".ui-toasts").get_by_role("button", name="Choose").click()
    held = _held(page, words)
    expect(held).to_be_visible(timeout=10_000)
    _place_as_idea(page, held)
    page.keyboard.press("Escape")
    expect(_open(page)).to_have_value("newer words")
    page.keyboard.press("ControlOrMeta+A")
    page.keyboard.press("Backspace")
    page.keyboard.press("Escape")
