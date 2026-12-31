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
    """390 px: + New is Home's field with New session chosen (it was the New
    dialog, #new). A reload brings back no dialog: Home opens as it was left
    (its own rule, components/home/homeOpen), still on New session, with the
    words typed (the whole-day judge, fault 7: a reload that dropped the
    mode sent the half-written start to Best place). The next + New keeps
    both."""
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 390, "height": 844})
    open_app(mf_server)
    page.locator("#new-btn").click()
    field = page.locator(".home-input:visible").first
    expect(field).to_be_visible(timeout=10_000)
    chosen = page.locator(".home-mode[aria-checked=true]:visible")
    expect(chosen).to_have_text("New session")
    field.fill("a lamp for the harbor")
    page.wait_for_timeout(600)
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    page.wait_for_timeout(1500)
    expect(page.locator("#new-form")).to_have_count(0)
    assert page.evaluate("location.hash") != "#new"
    # Home was left open, so it is open again, as it was: New session.
    expect(field).to_have_value("a lamp for the harbor", timeout=10_000)
    expect(chosen).to_have_text("New session")
    page.locator("#new-btn").click()
    expect(field).to_have_value("a lamp for the harbor", timeout=10_000)
    expect(chosen).to_have_text("New session")


def test_phone_back_closes_the_tell_sheet_and_stays_on_the_phone_page(
    mf_server, page, open_app
):
    """/m: the sessions list's "Tell your agents anything…" bar opens Home's
    thread over the list (it was Dispatch's sheet, #dsp-full, which stays
    only for a server without Home). The phone's Back closes it (it used to
    leave the phone page) and the list and its bar are there; the words are
    there when it opens again. The phone opens on Home: its "‹ Sessions" is
    how a person reaches the list."""
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(mf_server.base_url + "/m")
    home = page.locator(".hth").first
    expect(home).to_be_visible(timeout=30_000)
    page.locator(".hth-back").first.click()
    expect(home).to_be_hidden()
    bar = page.locator(".dsp-bar-open").first
    expect(bar).to_be_visible(timeout=10_000)
    bar.click()
    expect(home).to_be_visible(timeout=10_000)
    home.locator(".hth-field").fill("half told")
    page.wait_for_timeout(300)
    page.go_back()
    expect(home).to_be_hidden(timeout=10_000)
    assert "/m" in page.url, page.url
    expect(bar).to_be_visible()
    bar.click()
    expect(home.locator(".hth-field")).to_have_value("half told", timeout=10_000)


#: Home left open when the person last left (the key the old rule kept:
#: "opens where it was left"). Opening the app no longer reads it.
HOME_LEFT_OPEN = "try { localStorage.setItem('mf.home.open', '1'); } catch (e) {}"


def test_opening_the_app_lands_on_home(mf_server, page, open_app):
    """The owner's pick: "Home + what needs me" is the first screen. A bare
    address opens on Home, sessions or not (it used to open where it was
    left, so with sessions and Home never opened: Terminals)."""
    row = _ready(page, mf_server, open_app)
    expect(row).to_be_visible()
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=10_000)
    # ...and within the visit a click off Home goes to that tab, as before.
    page.locator("button.lb-tab[data-view=routes]").click()
    expect(over).to_have_count(0, timeout=10_000)


def test_a_session_address_opens_that_session_not_home(mf_server, page, open_app):
    """An address that names a session (the server's links say
    #needs-you/<title>) opens on it, not on Home, even for a person who
    had Home open when they last left."""
    _create_session(mf_server, TITLE)
    page.add_init_script(script=HOME_LEFT_OPEN)
    open_app(mf_server, "/#needs-you/" + TITLE)
    expect(page.locator("#decisions-view")).to_be_visible(timeout=15_000)
    page.wait_for_timeout(1500)
    expect(page.locator("section.home-over")).to_have_count(0)
    assert page.evaluate("decodeURIComponent(location.hash)").startswith("#needs-you")


def test_a_reload_on_projects_stays_on_projects(mf_server, page, open_app):
    """A page the address names stays on screen across a reload: Projects
    is Projects again, not Home over it, even for a person who had Home
    open when they last left."""
    _create_session(mf_server, TITLE)
    page.add_init_script(script=HOME_LEFT_OPEN)
    open_app(mf_server, "/#projects")
    projects = page.locator("#projects-page")
    expect(projects).to_be_visible(timeout=15_000)
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    expect(projects).to_be_visible(timeout=15_000)
    page.wait_for_timeout(1500)
    expect(page.locator("section.home-over")).to_have_count(0)
    assert page.evaluate("location.hash").startswith("#projects")


#: Each animation frame from the page's start: whether the Terminals empty
#: state (#empty: "Start your first session", "Get set up", "All sessions
#: hidden") is drawn, and whether Home open large is.
_FRAMES = """
window.__frames = [];
(function tick() {
  const e = document.getElementById('empty');
  const r = e && e.getBoundingClientRect();
  window.__frames.push({
    empty: !!(r && r.width && r.height),
    home: !!document.querySelector('section.home-over textarea.home-input'),
  });
  if (window.__frames.length < 5000) requestAnimationFrame(tick);
})();
"""


def _frames_until_home(page):
    expect(page.locator("section.home-over textarea.home-input")).to_be_visible(
        timeout=15_000
    )
    page.wait_for_timeout(1500)
    return page.evaluate("window.__frames")


def test_the_first_paint_on_home_never_shows_the_terminals_empty_state(mf_server, page):
    """The first screen is Home (the owner's pick): opening the app with no
    sessions draws Home first, never the Terminals empty state for a moment
    before Home lands over it. Every frame from the page's start is looked
    at, on the first open and on a reload. And "What moved" (this sandbox
    is a person updating from 0.x) does not pop in seconds later over Home
    the person is reading: it had its moment at load, or waits for a
    pause."""
    page.add_init_script(script=_FRAMES)
    for step in ("open", "reload"):
        if step == "open":
            page.goto(mf_server.base_url + "/")
        else:
            page.reload()
        frames = _frames_until_home(page)
        assert len(frames) >= 5, "too few frames recorded on %s: %d" % (
            step,
            len(frames),
        )
        shown = [i for i, f in enumerate(frames) if f["empty"]]
        assert not shown, (
            "on %s the Terminals empty state was drawn in %d of %d frames "
            "(first at frame %d) before Home"
            % (step, len(shown), len(frames), shown[0])
        )
        assert frames[-1]["home"]
        if step == "open":
            # Reading Home, no click yet, a few seconds in.
            page.wait_for_timeout(4000)
            expect(page.get_by_text("MindFlock 1.0: what moved")).to_have_count(0)


def test_back_after_leaving_home_returns_to_home(mf_server, page, open_app):
    """Rule 3: Back undoes the last change of place. Home → a tab, Home → a
    session's row, Home → Settings: each is one change of place, so Back
    (or Settings' own way back) is Home again, and the address says #home.
    It used to land on whatever was under Home before it was opened."""
    row = _ready(page, mf_server, open_app)
    over = page.locator("section.home-over")
    _open_home(page)
    page.locator("button.lb-tab[data-view=routes]").click()
    expect(over).to_have_count(0, timeout=10_000)
    page.go_back()
    expect(over).to_be_visible(timeout=10_000)
    assert page.evaluate("location.hash") == "#home"

    row.locator(".inst-row").first.click()
    expect(over).to_have_count(0, timeout=10_000)
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )
    page.go_back()
    expect(over).to_be_visible(timeout=10_000)
    assert page.evaluate("location.hash") == "#home"

    page.locator("#settings-btn").click()
    expect(page.get_by_text("Back to your flock")).to_be_visible(timeout=10_000)
    expect(over).to_have_count(0)
    page.get_by_text("Back to your flock").click()
    expect(over).to_be_visible(timeout=10_000)
    # Still MindFlock after one Back more: the tab's first entry, the grid.
    page.go_back()
    expect(over).to_have_count(0, timeout=10_000)
    assert page.url.startswith(mf_server.base_url)
    expect(page.locator("#sidebar")).to_be_visible()


def test_phone_back_from_a_notification_link_goes_to_the_list_then_leaves(
    mf_server, page
):
    """/m?s=<title> (a notification's tap) opens that session. The phone's
    Back goes to the list, still on the phone page (it used to leave at
    once: the link was the tab's only entry); its address says the list
    then (/m), and a reload of the session's address reopens the session."""
    _create_session(mf_server, TITLE)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(mf_server.base_url + "/")
    page.goto(mf_server.base_url + "/m?s=" + TITLE)
    tabs = page.get_by_role("button", name="Terminal")
    expect(tabs).to_be_visible(timeout=30_000)
    assert "s=" + TITLE in page.url, page.url
    page.reload()
    expect(tabs).to_be_visible(timeout=30_000)
    page.go_back()
    expect(tabs).to_be_hidden(timeout=10_000)
    assert page.url.endswith("/m"), page.url
