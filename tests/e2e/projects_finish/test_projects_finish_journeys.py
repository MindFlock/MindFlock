"""When it will be done, and how far it goes by itself: journeys on the web
page and the phone, on the real server (see this package's conftest).

(e) "How is Invoice export doing?": the list row says it in one sentence
    with its steps to done (w200: the estimate line is gone from the row
    and the page), and the page opens on the two lines of where it stands.
(f) A route held by "Ask before each merge" shows on the page with Go
    ahead; pressing it lets the real route go on.
(g) Changing the limit, from the project's ⋯: "Merge, ask to deploy" says
    what happens; "All the way" is locked and says what it still needs.
(h) The phone: the same row words on the list, and on the page the limit
    line with the held route, after where it stands.
(i) A project with no level chosen says "As each route says" and holds
    nothing: an update never adds a stop.
"""

from __future__ import annotations

import re

from .conftest import INVOICE, NOTES, THEME


def test_e_how_it_is_doing_from_the_list_and_the_page(open_page):
    from playwright.sync_api import expect

    page = open_page("/#projects")
    row = page.locator("li.pj-row[data-project='%s']" % INVOICE)
    expect(row.locator(".pj-row-b")).not_to_be_empty(timeout=15_000)
    expect(row.locator(".pj-steps")).to_contain_text("merged")
    expect(row.locator(".pj-est-short")).to_have_count(0)
    row.locator("button.pj-row-main").click()
    # Its Now line: a card's count ("1 thing needs you"), else the word and
    # what moves.
    expect(page.locator(".pj-now .pj-now-text")).not_to_be_empty(timeout=10_000)
    expect(page.locator(".pj-since")).to_be_visible()
    expect(page.locator(".pj-estimate")).to_have_count(0)
    assert page.errors == [], page.errors


def _limit_from_the_menu(page):
    """How far it goes by itself: in the project's ⋯ unless a route is held."""
    from playwright.sync_api import expect

    more = page.locator(".pj-more")
    expect(more).to_be_visible(timeout=15_000)
    more.click()
    page.get_by_role("menuitem", name=re.compile("How far it goes by itself")).click()


def test_f_a_held_route_waits_on_the_page_and_go_ahead_lets_it_on(open_page, real):
    from playwright.sync_api import expect

    page = open_page("/#projects/%s" % INVOICE)
    held = page.locator(".pj-limit-held")
    expect(held).to_contain_text(
        "api-docs waits for your go before merging", timeout=20_000
    )
    expect(page.locator(".pj-limit-says")).to_have_text(
        "MindFlock asks you before each merge. Nothing reaches the main branch or production without your go."
    )
    flights = real.call("GET", "/api/flights")[1]["flights"]
    mine = next(f for f in flights if f.get("session") == "api-docs")
    assert "waits for your go" in mine["step_states"]["s1"]["note"]
    held.get_by_role("button", name="Go ahead").click()
    expect(page.locator(".pj-limit-held")).to_have_count(0, timeout=15_000)

    def moved() -> bool:
        f = next(
            x
            for x in real.call("GET", "/api/flights")[1]["flights"]
            if x["id"] == mine["id"]
        )
        return "waits for your go" not in str(f["step_states"]["s1"].get("note") or "")

    page.wait_for_function("() => true")  # one tick for the driver
    for _ in range(40):
        if moved():
            break
        page.wait_for_timeout(500)
    assert moved(), "the route still waits after Go ahead"
    assert page.errors == [], page.errors


def test_g_the_limit_line_changes_and_all_the_way_is_locked(open_page):
    from playwright.sync_api import expect

    page = open_page("/#projects/%s" % THEME, theme="light")
    _limit_from_the_menu(page)
    pick = page.locator(".pj-limit-pick")
    expect(pick).to_contain_text("Merge, ask to deploy", timeout=15_000)
    expect(page.locator(".pj-limit-says")).to_contain_text(
        "merges by itself, then asks you before the deploy"
    )
    pick.click()
    page.get_by_role("menuitemcheckbox", name=re.compile("All the way")).click()
    form = page.locator(".pj-limit-form")
    expect(form.locator(".pj-limit-lock")).to_contain_text(
        "Locked. Needs a production check"
    )
    form.locator("input[name=check]").fill("curl -fsS https://shop.example.test/health")
    form.locator("input[name=rollback]").fill("./deploy.sh rollback")
    form.get_by_role("button", name="Save").click()
    # Kept, but still locked: no track record yet.
    expect(page.locator(".pj-limit-pick")).to_contain_text("Merge, ask to deploy")
    pick.click()
    expect(
        page.get_by_role("menuitemcheckbox", name=re.compile("All the way"))
    ).to_contain_text("more clean merges", timeout=10_000)
    page.keyboard.press("Escape")
    pick.click()
    page.get_by_role(
        "menuitemcheckbox", name=re.compile("Ask before each merge")
    ).click()
    expect(page.locator(".pj-limit-says")).to_have_text(
        re.compile("^MindFlock asks you before each merge")
    )
    assert page.errors == [], page.errors


def test_h_the_phone_has_the_row_words_and_the_limit(open_page):
    from playwright.sync_api import expect

    page = open_page("/m#projects", w=390, h=844)
    row = page.locator(".v1-pj-row[data-project='%s']" % INVOICE)
    expect(row.locator(".v1-pj-steps")).to_be_visible(timeout=20_000)
    expect(row.locator(".v1-pj-est")).to_have_count(0)
    row.click()
    limit = page.locator(".v1-pj-limit")
    expect(limit).to_contain_text("How far it goes by itself", timeout=10_000)
    expect(limit.locator("select")).to_have_value("ask")
    # Where it stands comes before the setting: on a phone the setting
    # above it pushed the Answer below the fold.
    assert page.evaluate(
        "() => !!(document.querySelector('.v1-pj-now').compareDocumentPosition("
        "document.querySelector('.v1-pj-limit')) & Node.DOCUMENT_POSITION_FOLLOWING)"
    )
    assert page.errors == [], page.errors


def test_i_a_project_with_no_level_chosen_adds_no_stop(open_page, real):
    from playwright.sync_api import expect

    page = open_page("/#projects/%s" % NOTES)
    _limit_from_the_menu(page)
    expect(page.locator(".pj-limit-pick")).to_contain_text(
        "As each route says", timeout=15_000
    )
    expect(page.locator(".pj-limit-says")).to_have_text(
        re.compile("^Each route stops where its own steps say, as it always has.")
    )
    expect(page.locator(".pj-limit-held")).to_have_count(0)
    status, body = real.call("GET", "/api/project/%s" % NOTES)
    assert status == 200 and body["limit"]["to"] == "" and body["limit"]["held"] == []
    assert page.errors == [], page.errors
