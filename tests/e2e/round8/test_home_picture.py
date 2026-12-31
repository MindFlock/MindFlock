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


#: Pictures name no real machine: host names read "laptop".
_MASK = """() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const v = n.nodeValue.replace(/[A-Za-z0-9-]+\\.local\\b/g, 'laptop')
    .replace(/^[a-z][a-z0-9-]*\\/(?=[a-z])/, (m) => (/^(feature|fix|dev)\\//.test(m) ? m : 'dev/'));
    if (v !== n.nodeValue) n.nodeValue = v; } }"""


def test_a_picture_pasted_into_homes_field_is_taken(fleet, surface):
    page = surface("desk", "")
    page.locator("#new-btn").click()
    box = page.locator(".home-over .home-input")
    expect(box).to_be_visible(timeout=10_000)
    page.evaluate(_PASTE, [".home-over .home-input", PNG])
    # A chip at once, and its code once it is in Shared files: on the chip,
    # never in the words (the whole-day judge: the chip AND "file:886m" in
    # the field was the same picture said twice).
    chip = page.locator(".home-over .hub-att-chip")
    expect(chip).to_have_count(1, timeout=15_000)
    expect(chip.and_(page.locator(":not(.is-pending)"))).to_have_attribute(
        "title",
        __import__("re").compile(r"file(@[a-z0-9-]+)?:[a-z0-9]{4,8}"),
        timeout=15_000,
    )
    expect(box).to_have_value("")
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
    assert "file:" not in box.input_value()
    # Its ✕ takes it out; the words stay.
    chip.locator(".hub-att-x").click()
    expect(chip).to_have_count(0)
    expect(box).to_have_value(
        __import__("re").compile(r"^ make the header look like this ?$")
    )


def test_a_picture_sent_from_home_shows_as_its_chip_in_the_thread(fleet, surface):
    """Sent, the thread drew the bare code ("file:2wt2"): now its chip,
    where the code stands, as the field draws it: its small picture, its
    name, opening it."""
    import re

    page = surface("desk", "")
    page.locator("#new-btn").click()
    box = page.locator(".home-over .home-input")
    expect(box).to_be_visible(timeout=10_000)
    page.locator(".home-over").get_by_role("radio", name="Ask Home").click()
    page.evaluate(_PASTE, [".home-over .home-input", PNG])
    done = page.locator(".home-over .hub-att-chip:not(.is-pending)")
    expect(done).to_have_attribute(
        "title", re.compile(r"file:[a-z0-9]{4,8}"), timeout=15_000
    )
    code = re.search(r"file:[a-z0-9]{4,8}", done.get_attribute("title")).group(0)
    expect(box).to_have_value("")  # the chip only, never its code in the words
    box.press("End")
    box.type(" what is wrong in this picture?")
    box.press("Enter")
    said = page.locator(".home-entry .home-text").filter(
        has_text="what is wrong in this picture?"
    )
    expect(said).to_have_count(1, timeout=15_000)
    chip = said.locator("a.home-chip")
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text("shot.png")
    expect(chip.locator("img.home-chip-thumb")).to_have_attribute(
        "src", re.compile(r"^/api/hub/items/[a-z0-9]+/raw$")
    )
    expect(said).not_to_contain_text(code)  # never the bare code
    # It opens the picture.
    assert chip.get_attribute("target") == "_blank"
    loaded = page.evaluate(
        "(img) => img.complete && img.naturalWidth > 0",
        chip.locator("img").element_handle(),
    )
    assert loaded
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        from pathlib import Path

        out = Path(__file__).resolve().parents[1] / "_artifacts" / "home-picture"
        out.mkdir(parents=True, exist_ok=True)
        page.evaluate(_MASK)  # no machine's own names in a picture
        page.screenshot(path=str(out / "picture-chip-in-thread.png"))


_ROW = """() => {
  const top = (s) => { const e = document.querySelector('.home-over ' + s); return e ? Math.round(e.getBoundingClientRect().top) : null; };
  const b = document.querySelector('.home-over .home-attach .hub-attach-btn');
  const r = b.getBoundingClientRect();
  return { mode: top('.home-mode'), clip: top('.home-attach .hub-attach-btn'), w: Math.round(r.width), h: Math.round(r.height),
    name: b.getAttribute('aria-label') };
}"""


@pytest.mark.parametrize("kind", ["narrow", "desk"])
def test_shared_files_stays_on_the_modes_row(fleet, surface, kind):
    """Shared files sits at the right end of Home's modes row. At 390 its
    words did not fit and it took a line of its own under the modes; there
    it is the paperclip alone (its name and tip stay), on the same row."""
    page = surface(kind, "#home")
    expect(page.locator(".home-over .home-input")).to_be_visible(timeout=10_000)
    got = page.evaluate(_ROW)
    assert got["clip"] == got["mode"] or abs(got["clip"] - got["mode"]) <= 4, got
    # The row's own small size (--ctl-h-sm), the paperclip alone too.
    assert got["w"] >= 24 and got["h"] >= 24, got
    assert got["name"] == "Attach from Shared files", got
    clip = page.locator(".home-over .home-attach .hub-attach-btn")
    if kind == "desk":
        expect(clip).to_contain_text("Shared files")
