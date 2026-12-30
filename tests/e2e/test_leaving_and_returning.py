"""Leaving a thing and coming back to it (docs/qa/1.0-leaving-and-returning.md).

Home open large sits over the Terminals grid. A click elsewhere means "I am
going there": a tab (Terminals too), a session's row, the back button — Home
gets out of the way and what was clicked is on screen. Its words stay for the
next time it opens; a reload after leaving does not bring it back; a click
that goes nowhere (the bell's menu, the sidebar's empty space, Home's own
menus) leaves it open. Escape in its field closes it at once, also in New
session after words were typed and cleared.

Each journey drives the real bundle in headless Chrome against a sandboxed
server (conftest.py) and looks at the screen.
"""

from __future__ import annotations

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "harbor-lamp"


def _open_home(page):
    page.locator("li.home-row .inst-row").click()
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=10_000)
    field = over.locator(".home-input")
    expect(field).to_be_focused(timeout=10_000)
    return over, field


def _ready(page, srv, open_app):
    _create_session(srv, TITLE)
    open_app(srv)
    row = page.locator("li.inst[data-title='%s']" % TITLE)
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(page.locator("li.home-row")).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    return row


def _focus_visible(page) -> bool:
    """The focused element is on screen (never something hidden or gone)."""
    return page.evaluate("""() => {
          const a = document.activeElement;
          if (!a || a === document.body) return true;
          const r = a.getBoundingClientRect();
          if (!r.width || !r.height) return false;
          const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
          return !!hit && (a === hit || a.contains(hit) || hit.contains(a));
        }""")


def test_a_tab_leaves_home_and_terminals_shows_the_grid(mf_server, page, open_app):
    _ready(page, mf_server, open_app)
    over, field = _open_home(page)
    field.fill("half a thought")

    # Another tab: Home goes; back on Terminals it is not over the grid again.
    page.locator("button.lb-tab[data-view=routes]").click()
    expect(page.locator("section.home-over")).to_have_count(0)
    page.locator("button.lb-tab[data-view=terminals]").click()
    expect(page.locator("section.home-over")).to_have_count(0)
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )

    # The Terminals tab while Home covers the grid: the grid.
    over, field = _open_home(page)
    # The words typed before leaving are there.
    expect(field).to_have_value("half a thought")
    page.locator("button.lb-tab[data-view=terminals]").click()
    expect(page.locator("section.home-over")).to_have_count(0)
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible()
    assert _focus_visible(page)

    # Left by going elsewhere: a reload opens where it was left, without Home.
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )
    page.wait_for_timeout(1500)
    expect(page.locator("section.home-over")).to_have_count(0)


def test_a_row_leaves_home_even_the_one_already_focused(mf_server, page, open_app):
    row = _ready(page, mf_server, open_app)
    row.locator(".inst-row").first.click()
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )
    _open_home(page)
    # The session under Home is the focused one already: its row still goes there.
    row.locator(".inst-row").first.click()
    expect(page.locator("section.home-over")).to_have_count(0)
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible()
    assert _focus_visible(page)


def test_a_click_that_goes_nowhere_leaves_home_open(mf_server, page, open_app):
    _ready(page, mf_server, open_app)
    over, field = _open_home(page)
    # The bell's menu opens over Home; Home stays under it.
    page.locator("#notif-btn").click()
    expect(page.locator("#notif-pop")).to_be_visible(timeout=10_000)
    expect(over).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#notif-pop")).to_have_count(0)
    expect(over).to_be_visible()
    # The sidebar's empty space.
    box = page.locator("#sidebar").bounding_box()
    if box:
        page.mouse.click(box["x"] + 20, box["y"] + box["height"] - 120)
    expect(over).to_be_visible()


def test_back_leaves_home_and_stays_in_mindflock(mf_server, page, open_app):
    _ready(page, mf_server, open_app)
    # A place to go back to: a link to Routes (one history entry), then the
    # Terminals tab (it replaces that entry's address).
    page.evaluate("location.hash = '#routes'")
    expect(page.locator("button.lb-tab[data-view=routes]")).to_have_attribute(
        "aria-selected", "true", timeout=10_000
    )
    page.locator("button.lb-tab[data-view=terminals]").click()
    _open_home(page)
    page.go_back()
    expect(page.locator("section.home-over")).to_have_count(0, timeout=10_000)
    # Still MindFlock, on the grid.
    assert page.url.startswith(mf_server.base_url)
    expect(page.locator("#sidebar")).to_be_visible()
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible()


def test_home_opened_from_settings_is_on_screen(mf_server, page, open_app):
    _ready(page, mf_server, open_app)
    page.locator("#settings-btn").click()
    expect(page.get_by_text("Back to your flock")).to_be_visible(timeout=10_000)
    # + New in the top bar: Home's field with New session.
    page.locator("#new-btn").click()
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=10_000)
    expect(over.locator(".home-input")).to_be_focused(timeout=10_000)
    # Not drawn under the Settings page: it is what is on screen.
    assert _focus_visible(page)
    box = over.bounding_box()
    assert box
    hit = page.evaluate(
        "([x, y]) => !!document.elementFromPoint(x, y)?.closest('section.home-over')",
        [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
    )
    assert hit, "Home opened under the Settings page"


def test_escape_closes_home_after_words_typed_and_cleared_in_new_session(
    mf_server, page, open_app
):
    _ready(page, mf_server, open_app)
    page.keyboard.press("Control+n")
    over = page.locator("section.home-over")
    field = over.locator(".home-input")
    expect(field).to_be_focused(timeout=10_000)
    expect(page.locator(".home-mode[aria-checked=true]")).to_have_text("New session")
    field.fill("a lamp for the harbor")
    field.fill("")
    page.keyboard.press("Escape")
    expect(over).to_have_count(0)


# --------------------------------------------------------------------------- #
# Part 2: the same question for what opens over or beside something else
# --------------------------------------------------------------------------- #
def test_back_with_home_open_on_a_fresh_tab_closes_home_and_stays(
    mf_server, page, open_app
):
    """No earlier entry in the tab: Home's open takes one, so Back closes it
    instead of leaving MindFlock; Forward opens it again; Escape steps back
    over its entry (the address stops saying #home)."""
    _ready(page, mf_server, open_app)
    _open_home(page)
    assert page.evaluate("location.hash") == "#home"
    page.go_back()
    expect(page.locator("section.home-over")).to_have_count(0, timeout=10_000)
    assert page.url.startswith(mf_server.base_url)
    expect(page.locator("#sidebar")).to_be_visible()
    page.go_forward()
    expect(page.locator("section.home-over")).to_be_visible(timeout=10_000)
    page.keyboard.press("Escape")
    expect(page.locator("section.home-over")).to_have_count(0)
    page.wait_for_timeout(500)
    assert page.evaluate("location.hash") != "#home"
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    page.wait_for_timeout(1500)
    expect(page.locator("section.home-over")).to_have_count(0)


def test_a_reload_does_not_bring_new_back_but_keeps_its_words(
    mf_server, page, open_app
):
    """390 px: + New is the New dialog (#new). A reload shows the page under
    it, not the dialog; the words typed are there on the next + New."""
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 390, "height": 844})
    open_app(mf_server)
    page.locator("#new-btn").click()
    box = page.locator("#new-box")
    expect(box).to_be_visible(timeout=10_000)
    box.fill("a lamp for the harbor")
    page.wait_for_timeout(600)
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    page.wait_for_timeout(1500)
    expect(page.locator("#new-form")).to_have_count(0)
    assert page.evaluate("location.hash") != "#new"
    page.locator("#new-btn").click()
    expect(page.locator("#new-box")).to_have_value(
        "a lamp for the harbor", timeout=10_000
    )


def test_phone_back_closes_the_tell_sheet_and_stays_on_the_phone_page(
    mf_server, page, open_app
):
    """/m: Tell your agents is a sheet over Home. The phone's Back closes it
    (it used to leave the phone page); the words are there when it opens."""
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(mf_server.base_url + "/m")
    bar = page.locator(".dsp-bar-open").first
    expect(bar).to_be_visible(timeout=30_000)
    bar.click()
    sheet = page.locator("#dsp-full")
    expect(sheet).to_be_visible(timeout=10_000)
    sheet.locator(".dsp-field").fill("half told")
    page.wait_for_timeout(300)
    page.go_back()
    expect(sheet).to_be_hidden(timeout=10_000)
    assert "/m" in page.url, page.url
    expect(bar).to_be_visible()
    bar.click()
    expect(sheet.locator(".dsp-field")).to_have_value("half told", timeout=10_000)
