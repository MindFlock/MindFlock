"""When it will be done, and how far it goes by itself: journeys on the web
page and the phone, on the real server (see this package's conftest).

(e) "When will Invoice export be done?": the list row answers with its
    basis, and the page says the same under its lede.
(f) A route held by "Ask before each merge" shows on the page with Go
    ahead; pressing it lets the real route go on.
(g) Changing the limit: "Merge, ask to deploy" says what happens; "All the
    way" is locked and says what it still needs.
(h) The phone: the same estimate on the list and the page, and the limit
    line with the held route.
(i) A project with no level chosen says "As each route says" and holds
    nothing: an update never adds a stop.
"""

from __future__ import annotations

import re

from .conftest import INVOICE, NOTES, THEME

ESTIMATE = re.compile(r"About \d+ days after you answer")
BASIS = re.compile(
    r"2 of 6 points met in \d+ days of work; \d points? (has|have) waited on you"
)


def test_e_when_will_it_be_done_from_the_list_and_the_page(open_page):
    from playwright.sync_api import expect

    page = open_page("/#projects")
    row = page.locator("li.pj-row[data-project='%s']" % INVOICE)
    expect(row.locator(".pj-est-short")).to_have_text(ESTIMATE, timeout=15_000)
    expect(row.locator(".pj-est-basis")).to_have_text(BASIS)
    # The estimate took the place of "last touched" on the row.
    expect(row).not_to_contain_text("min ago")
    row.locator("button.pj-row-main").click()
    est = page.locator(".pj-estimate")
    expect(est).to_contain_text("When:", timeout=10_000)
    expect(est).to_have_text(
        re.compile(r"When: About \d+ days after you answer: 2 of 6 points met")
    )
    assert page.errors == [], page.errors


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


def test_h_the_phone_has_the_estimate_and_the_limit(open_page):
    from playwright.sync_api import expect

    page = open_page("/m#projects", w=390, h=844)
    row = page.locator(".v1-pj-row[data-project='%s']" % INVOICE)
    expect(row.locator(".v1-pj-est")).to_have_text(
        re.compile(r"About \d+ days after you answer: 2 of 6 points met"),
        timeout=20_000,
    )
    row.click()
    expect(page.locator(".v1-pj-lede ~ .v1-pj-est")).to_contain_text(
        "2 of 6 points met", timeout=10_000
    )
    limit = page.locator(".v1-pj-limit")
    expect(limit).to_contain_text("How far it goes by itself")
    expect(limit.locator("select")).to_have_value("ask")
    # What is in the way, and its one action, come before the setting: on a
    # phone the setting above them pushed the Answer below the fold.
    assert page.evaluate(
        "() => !!(document.querySelector('.v1-pj-boxes').compareDocumentPosition("
        "document.querySelector('.v1-pj-limit')) & Node.DOCUMENT_POSITION_FOLLOWING)"
    )
    assert page.errors == [], page.errors


def test_i_a_project_with_no_level_chosen_adds_no_stop(open_page, real):
    from playwright.sync_api import expect

    page = open_page("/#projects/%s" % NOTES)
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
