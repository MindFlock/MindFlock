"""The first start (w164, "First prompt running"): a new install opens on
Home, says under the box where the agent will work and with what, and the
first sentence typed there starts a session in the person's own project.

The journey counts what the person does besides typing the sentence: before
the first start it was 3 clicks (the first-run card's Continue, Continue,
Start) over a card that covered Home, and the session it started ran in the
general folder when typed into Home instead. Now it is no click and one key
(Enter), at 1280 and at 390 wide.
"""

from __future__ import annotations

import json
import stat
import time
import urllib.request

import pytest

from tests.e2e import _server

expect = pytest.importorskip("playwright.sync_api").expect

PROMPT = "add a /health endpoint that returns ok"


def _get(srv, path: str):
    with urllib.request.urlopen(srv.base_url + path, timeout=10) as r:
        return json.loads(r.read().decode())


def _sessions(srv) -> list:
    return [r for r in srv.state() if r.get("path") and r.get("title") != "Home"]


def _wait_session(srv, timeout: float = 45.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        rows = _sessions(srv)
        if rows:
            return rows[0]
        time.sleep(0.3)
    raise AssertionError("no session started within %ss" % timeout)


def _first_prompt(srv, page) -> dict:
    """From an empty home to a working session, counting what is pressed
    besides the sentence. Returns the counts and the session."""
    clicks = keys = 0
    page.goto(srv.base_url + "/")
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)

    line = page.locator(".start-line")
    expect(line).to_have_attribute("data-need", "ready", timeout=20_000)
    # Its name, then where it is (the sandbox's repo is outside its home
    # folder, so the path is shown whole, cut in its middle when long).
    expect(line).to_contain_text("Works in %s (" % srv.repo.name)
    expect(line).to_contain_text("%s) with" % srv.repo.name)
    # Nothing over Home: no first-run card, no dialog, no welcome card, no
    # tour, no Setup chip before there is anything to set up.
    page.wait_for_timeout(3000)  # the old card came about 3 s after open
    expect(page.locator(".fr-card")).to_have_count(0)
    expect(page.locator(".modal, .ui-dlg-layer")).to_have_count(0)
    expect(page.locator("#welcome-corner")).to_have_count(0)
    expect(page.locator(".coach-layer")).to_have_count(0)
    expect(page.locator("#setup-chip")).to_have_count(0)

    box = page.locator("textarea.home-input")
    if (
        page.evaluate("document.activeElement?.classList.contains('home-input')")
        is not True
    ):
        box.click()
        clicks += 1
    page.keyboard.type(PROMPT)
    page.keyboard.press("Enter")
    keys += 1
    return {"clicks": clicks, "keys": keys, "session": _wait_session(srv)}


@pytest.mark.mf_server(onboarded=False, stub_agent=True)
def test_first_prompt_running(mf_server, page):
    got = _first_prompt(mf_server, page)
    assert (got["clicks"], got["keys"]) == (0, 1), got
    # In the person's project, not the general folder.
    assert got["session"]["path"] == str(mf_server.repo), got["session"]
    # Home says where it went.
    expect(page.locator(".home-thread, .home-pane").first).to_contain_text(
        got["session"]["title"], timeout=15_000
    )
    expect(page.locator(".start-line")).to_have_count(0)


@pytest.mark.mf_server(onboarded=False, stub_agent=True)
def test_first_prompt_running_390_wide(mf_server, _browser):
    context = _browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        got = _first_prompt(mf_server, page)
        assert (got["clicks"], got["keys"]) == (0, 1), got
        assert got["session"]["path"] == str(mf_server.repo), got["session"]
        # The line and the box fit: nothing runs off the side.
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= 390, width
    finally:
        context.close()


def _install_stub_agent(srv) -> None:
    """What a finished install leaves: the agent on PATH, signed in."""
    (srv.home / ".claude.json").write_text('{"oauthAccount": {"stub": true}}\n')
    stub = srv.scratch / "bin" / "claude"
    stub.write_text(_server.STUB_AGENT)
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.mark.mf_server(onboarded=False, stub_agent=False)
def test_with_no_agent_enter_keeps_the_words_until_the_fix(mf_server, page):
    """No coding agent yet: a sentence typed into Home is not thrown into a
    session that can only fail. Enter keeps it in the box and the line says
    what is missing with its fix; once the agent is there, the same Enter
    starts the session in the person's project."""
    page.goto(mf_server.base_url + "/")
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    line = page.locator(".start-line")
    expect(line).to_have_attribute("data-need", "agent", timeout=20_000)

    box = page.locator("textarea.home-input")
    box.click()
    page.keyboard.type(PROMPT)
    page.keyboard.press("Enter")
    page.wait_for_timeout(7000)  # past Home's 5 s undo grace
    expect(box).to_have_value(PROMPT)
    assert _sessions(mf_server) == []
    expect(line).to_have_attribute("data-held", "1")
    expect(line).to_contain_text("Your words are kept")
    expect(line.locator("button.sl-install")).to_be_visible()
    # The send button holds them too.
    send = page.locator(".home-field-foot button.btn-primary")
    if send.count():
        send.first.click()
        page.wait_for_timeout(1500)
        expect(box).to_have_value(PROMPT)

    _install_stub_agent(mf_server)
    expect(line).to_have_attribute("data-need", "ready", timeout=20_000)
    expect(box).to_have_value(PROMPT)
    box.focus()
    page.keyboard.press("Enter")
    row = _wait_session(mf_server)
    assert row["path"] == str(mf_server.repo), row


def test_a_returning_person_never_sees_the_first_start(mf_server, page, open_app):
    """Onboarded (an upgrade from 0.24 is migrated to onboarded): the server
    says nothing is due and Home draws no line."""
    assert _get(mf_server, "/api/first-start") == {"due": False}
    open_app(mf_server)
    expect(page.locator(".home-input").first).to_be_visible(timeout=15_000)
    page.wait_for_timeout(3000)
    expect(page.locator(".start-line")).to_have_count(0)
    expect(page.locator(".fr-card")).to_have_count(0)


def test_show_the_welcome_again_still_opens_the_welcome(mf_server, page, open_app):
    """The first-run card that used to open the welcome is gone; Settings ›
    General › Help still opens the one welcome card, on demand. While
    Settings is open the corner it sits in is inert (Settings is a modal
    page), so it is answered once Settings is left."""
    open_app(mf_server)
    page.locator("#settings-btn").click()
    settings = page.locator("#settings-page")
    expect(settings).to_be_visible(timeout=15_000)
    settings.locator(".set-nav-item[data-section='general']").click()
    expect(page.locator("#welcome-corner")).to_have_count(0)
    settings.locator("[data-help-row='welcome']").click()
    corner = page.locator("#welcome-corner")
    expect(corner).to_be_visible(timeout=10_000)
    expect(corner).to_contain_text("Show me around (1 min)")
    settings.get_by_text("Back to your flock").click()
    expect(settings).to_have_count(0, timeout=10_000)
    corner.locator(".wc-got").click()
    expect(corner).to_have_count(0)
