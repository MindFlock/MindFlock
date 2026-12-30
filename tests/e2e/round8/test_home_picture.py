"""A picture pasted into Home's field is taken (the owner: "i should be able
to paste images into there to help feed as the prompt").

Before, the field had no paste handler: the picture was dropped without a
word and the agent answered "I don't see a picture".
"""

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: A 1 x 1 PNG.
PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA"
    "60e6kgAAAABJRU5ErkJggg=="
)

_PASTE = """([sel, b64]) => {
  const el = document.querySelector(sel);
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const dt = new DataTransfer();
  dt.items.add(new File([bytes], "shot.png", { type: "image/png" }));
  el.focus();
  el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
}"""


def test_a_picture_pasted_into_homes_field_is_taken(fleet, surface):
    page = surface("desk", "")
    page.locator("#new-btn").click()
    box = page.locator(".home-over .home-input")
    expect(box).to_be_visible(timeout=10_000)
    page.evaluate(_PASTE, [".home-over .home-input", PNG])
    # A chip at once, and its code in the words once it is in Shared files.
    chip = page.locator(".home-over .hub-att-chip")
    expect(chip).to_have_count(1, timeout=15_000)
    expect(box).to_have_value(
        __import__("re").compile(r"file(@[a-z0-9-]+)?:[a-z0-9]{4,8}")
    )
    # Only a picture: nothing guesses where it goes, and it says so.
    plans = page.locator(".home-over .home-plan")
    box.press("Enter")
    said = page.locator(".home-over .home-alone")
    expect(said).to_have_text("Add a few words: what should be done with the picture?")
    expect(plans).to_have_count(0)
    # With words it is a start like any other, the picture with it.
    box.press("End")
    box.type(" make the header look like this")
    expect(plans).to_have_count(1, timeout=10_000)
    expect(said).to_have_count(0)
    expect(chip).to_have_count(1)
    box.fill("")
    expect(chip).to_have_count(0)
