"""A session's own tab never lays a Needs you card over or above its
terminal (the owner, twice: "having this ridiculous box hanging right above
on a session when the options already exist below"). The terminal is where
that session is answered; its card lives in Needs you.

Desktop: billing-export asks permission and worker-schema a question; their
panes show the terminal and the status line's sentence, no card, no "Open
the session". Needs you still has their cards.

Phone: on the session page's Terminal tab, no card. On Diff (no terminal),
one thin line "Asking in Terminal" that opens the Terminal tab. Opening an
asking session from the sessions list lays no sheet over it.

Reads only: nothing is answered."""

from __future__ import annotations

import re

import pytest

from tests.e2e.round8._fleet import wait_for

expect = pytest.importorskip("playwright.sync_api").expect

ASKING = ("billing-export", "worker-schema")


def test_a_session_pane_shows_no_card_while_needs_you_has_it(fleet, surface):
    page = surface("desk", "#terminals")
    for title in ASKING:
        row = page.locator("li.inst[data-title='%s']" % title)
        quiet = page.get_by_text(" quiet").locator("visible=true")
        if not row.is_visible() and quiet.count():
            quiet.first.click()
        row.scroll_into_view_if_needed()
        row.click()
        pane = page.locator(".pane[data-title='%s']" % title).first
        expect(pane).to_be_visible(timeout=20_000)
        # Its status line says it needs you: the mark stays.
        expect(pane.locator(".tile-status")).to_be_visible()
        assert wait_for(
            lambda: pane.locator(".tile-status").get_attribute("data-state")
            == "st-asks",
            20,
        )
        # No card: not the compact one, not the full one, not an answer block.
        page.wait_for_timeout(1500)
        assert (
            pane.locator(
                ".tile-decision, .pane-decision, .tile-answer, article.dc-card"
            ).count()
            == 0
        )
        assert pane.get_by_text("Open the session").count() == 0
    page.goto(fleet.base_url + "/#needs-you")
    view = page.locator("#decisions-view")
    expect(view).to_be_visible(timeout=20_000)
    assert wait_for(lambda: all(view.get_by_text(t).count() > 0 for t in ASKING), 20)


def test_the_phone_session_page_has_no_card_and_off_the_terminal_one_line(
    fleet, surface
):
    page = surface("phone")
    page.goto(fleet.base_url + "/m?s=billing-export")
    assert wait_for(
        lambda: page.evaluate("document.getElementById('app').dataset.screen || ''")
        == "session",
        20,
    )
    # /m?s= is a push's link: the person tapped it, so that session's answer
    # sheet opens (by design); Later puts it away.
    sheet = page.locator("#asking-sheet")
    if wait_for(lambda: sheet.is_visible(), 8):
        sheet.click(position={"x": 4, "y": 4})
        expect(sheet).to_be_hidden(timeout=10_000)
    agent = page.locator('#tabs .tab[data-tab="agent"]')
    expect(agent).to_have_class(re.compile(r"\bactive\b"), timeout=10_000)
    # The Terminal tab: the terminal, no card above it.
    page.wait_for_timeout(6000)  # past a poll of the session's card read
    box = page.locator("#wk-session")
    assert box.locator(".wk-card, .wk-cardbox > *").count() == 0
    assert box.locator(".wk-asking").is_hidden()
    # Diff: no terminal there, so one line says where it asks.
    page.locator('#tabs .tab[data-tab="diff"]').click()
    line = box.locator(".wk-asking")
    expect(line).to_be_visible(timeout=10_000)
    words = agent.inner_text().strip()
    expect(line).to_have_text("Asking in " + words)
    assert box.locator(".wk-card, .wk-cardbox > *").count() == 0
    # A tap opens the terminal; the line goes.
    line.click()
    expect(agent).to_have_class(re.compile(r"\bactive\b"), timeout=10_000)
    expect(line).to_be_hidden(timeout=10_000)


def test_opening_an_asking_session_from_the_list_lays_no_sheet_over_it(fleet, surface):
    page = surface("phone")
    page.goto(fleet.base_url + "/m?s=worker-api")
    assert wait_for(
        lambda: page.evaluate("document.getElementById('app').dataset.screen || ''")
        == "session",
        20,
    )
    # The sessions list (the name in the head), then the asking session's row.
    page.evaluate("() => document.getElementById('picker').click()")
    row = page.locator(
        "#sessions-sheet .sess-row[data-title='worker-schema'] .sess-main"
    )
    expect(row).to_be_visible(timeout=10_000)
    row.click()
    assert wait_for(
        lambda: page.evaluate("document.getElementById('app').dataset.screen || ''")
        == "session",
        20,
    )
    page.wait_for_timeout(3000)
    assert page.locator("#asking-sheet").is_hidden()
    assert (
        page.locator("#wk-session .wk-card, #wk-session .wk-cardbox > *").count() == 0
    )
