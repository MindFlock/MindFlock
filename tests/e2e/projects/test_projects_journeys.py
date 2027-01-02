"""Projects' journeys (w200), in a browser on a sealed scratch MindFlock
whose projects are invented (see this package's conftest):

(a) "How is Invoice export going?": from the first screen to the two lines
    that say where it stands, in at most two clicks.
(b) The list is one row a project: its status sentence, its steps to done
    and "needs you: N"; nothing asks to sort, keep or say "Not one".
(c) Agree to a finish line; one point becomes true; the page's Now word
    changes by itself.
(d) Tell Sam, from the project's ⋯: what changed is ticked, the draft is
    there, Copy marks Sam as told, with Undo.
"""

from __future__ import annotations

import re
import time

INVOICE = "p-0000000003"
DOCS = "p-0000000006"


def test_a_how_is_invoice_export_going_in_two_clicks(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("")
    clicks = 0
    page.locator("#view-projects-btn").click()
    clicks += 1
    row = page.locator(
        "#projects-page li.pj-row[data-project='%s'] button.pj-row-main" % INVOICE
    )
    expect(row).to_be_visible(timeout=10_000)
    # What waits on the person comes first, before anything is opened.
    expect(page.locator("#projects-page li.pj-row").first).to_have_attribute(
        "data-group", "you"
    )
    row.click()
    clicks += 1
    now = page.locator("#projects-page .pj-now")
    # With a card the line is its count; the card, right under, says what.
    expect(now).to_contain_text("1 thing needs you", timeout=10_000)
    expect(page.locator("#projects-page .pj-cards")).to_contain_text("A4 or US Letter?")
    expect(page.locator("#projects-page .pj-since")).to_be_visible()
    expect(page.locator("#pj-go")).to_be_visible()
    assert clicks <= 2
    assert page.errors == [], page.errors


def test_b_the_list_says_how_each_project_is_doing_and_asks_nothing(
    open_page, scene, pj
):
    from playwright.sync_api import expect

    scene("seven")
    status, body = pj.call("GET", "/api/projects")
    assert status == 200 and body["offers"] == []
    page = open_page("#projects")
    rows = page.locator("#projects-page li.pj-row")
    expect(rows).to_have_count(len(body["projects"]), timeout=10_000)
    invoice = page.locator("#projects-page li.pj-row[data-project='%s']" % INVOICE)
    expect(invoice).to_contain_text("needs you: 1")
    expect(invoice.locator(".pj-steps")).to_contain_text("merged")
    expect(invoice).to_contain_text("reports to Sam")
    for gone in ("Keep", "Not one", "Make it a project"):
        expect(page.get_by_role("button", name=gone, exact=True)).to_have_count(0)
    # "needs you: 1" opens its card.
    invoice.locator(".pj-needs").click()
    page.wait_for_function("location.hash.indexOf('#needs-you') === 0", timeout=10_000)
    assert page.errors == [], page.errors


def test_c_agree_then_a_point_comes_true_by_itself(open_page, scene, prove):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects/" + DOCS)
    head = page.locator("#projects-page .pj-section-head").filter(
        has=page.locator("#pj-finish-h")
    )
    expect(head).to_contain_text("3 of 4 proposed points", timeout=10_000)
    page.get_by_role("button", name="Sounds good").click()
    expect(head).to_contain_text("3 of 4 true", timeout=10_000)
    word = page.locator("#projects-page .pj-now-word")
    expect(word).to_have_text(re.compile(r"^(Moving|Idle)$"), timeout=10_000)
    # A live check finds the last point true: no click, no reload.
    prove(DOCS)
    expect(head).to_contain_text("4 of 4 true", timeout=15_000)
    expect(word).to_have_text("Done", timeout=15_000)
    # The rail's row too: names only, its status the row's tooltip.
    expect(
        page.locator("#projects-page .pj-rail-row[aria-current=page]")
    ).to_have_attribute("title", re.compile("All 4 points true"))
    assert page.errors == [], page.errors


def test_d_tell_sam(open_page, scene, pj):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects")
    page.locator("li.pj-row[data-project='%s'] button.pj-row-main" % INVOICE).click()
    page.get_by_role("button", name="More for Invoice export").click()
    page.get_by_role("menuitem", name="Tell Sam what changed").click()
    dialog = page.locator("#pj-tell-dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    ticked = dialog.locator("input[type=checkbox]:checked")
    expect(ticked.first).to_be_visible(timeout=10_000)
    draft = dialog.locator("textarea")
    expect(draft).to_have_value(
        re.compile(r"^Hi Sam, a short update on Invoice export\.")
    )
    draft.fill(draft.input_value() + "\nOne question: A4 only, or US Letter too?")
    dialog.get_by_role("button", name="Copy", exact=True).click()
    toast = page.get_by_text("Sam is marked as told today")
    expect(toast).to_be_visible(timeout=10_000)
    copied = page.evaluate("navigator.clipboard.readText()")
    assert "One question: A4 only" in copied
    status, view = pj.call("GET", "/api/project/" + INVOICE)
    sam = [p for p in view["people"] if p["name"] == "Sam"][0]
    assert sam["told_words"] == "today"
    # Undo puts the last time back.
    page.get_by_role("button", name="Undo").click()
    for _ in range(30):
        sam = [
            p
            for p in pj.call("GET", "/api/project/" + INVOICE)[1]["people"]
            if p["name"] == "Sam"
        ][0]
        if sam["told_words"] != "today":
            break
        time.sleep(0.2)
    assert sam["told_words"] == "23 Dec (6 days ago)"
    assert page.errors == [], page.errors
