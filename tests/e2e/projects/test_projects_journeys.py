"""Projects' four journeys (update 3, w151), in a browser on a sealed
scratch MindFlock whose projects are invented (see this package's conftest):

(a) "How is Invoice export going?": from the first screen to its lede, read
    out loud, in at most two clicks.
(b) Forty loose sessions into projects, in under two minutes.
(c) Agree to a finish line; one point becomes true; the count and the state
    word change by themselves.
(d) Tell Sam: what changed is ticked, the draft is there, Copy marks Sam as
    told, with Undo. Two clicks from the list.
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
    # The first screen: the lower bar's Projects tab, in Reports' place.
    page.locator("#view-projects-btn").click()
    clicks += 1
    row = page.locator(
        "#projects-page li.pj-row[data-project='%s'] button.pj-row-main" % INVOICE
    )
    expect(row).to_be_visible(timeout=10_000)
    # The list says which one is slipping before anything is opened.
    expect(page.locator("#projects-page li.pj-row").first).to_have_attribute(
        "data-word", "stuck"
    )
    row.click()
    clicks += 1
    lede = page.locator("#projects-page .pj-lede")
    expect(lede).to_contain_text(
        "Invoice export is waiting on you: 4 of 6 points", timeout=10_000
    )
    expect(lede).to_contain_text("A4 or US Letter?")
    assert clicks <= 2
    # Read out loud: the lede is plain sentences, and Copy takes them whole.
    expect(
        page.locator("#projects-page .pj-lede-wrap button", has_text="Copy")
    ).to_be_visible()
    assert page.errors == [], page.errors


def test_b_forty_loose_sessions_into_projects(open_page, scene, pj):
    from playwright.sync_api import expect

    scene("forty")
    status, body = pj.call("GET", "/api/projects")
    assert status == 200
    assert (
        sum(len(o["sessions"]) for o in body["offers"]) == 40 and body["projects"] == []
    )
    started = time.monotonic()
    page = open_page("#projects")
    groups = page.locator("#projects-page li.pj-group")
    expect(groups).to_have_count(8, timeout=10_000)
    # Keep five, merge two into the first kept, say one is not a project.
    for _ in range(5):
        groups.first.get_by_role("button", name="Keep", exact=True).click()
        page.wait_for_timeout(200)
    expect(groups).to_have_count(3, timeout=10_000)
    for _ in range(2):
        groups.first.get_by_role("button", name="Merge into…").click()
        page.get_by_role("menuitem").first.click()
        page.wait_for_timeout(200)
    expect(groups).to_have_count(1, timeout=10_000)
    # The last group: not a project. Nothing is left to sort, so the list.
    groups.first.get_by_role("button", name="Not one", exact=True).click()
    expect(page.locator("#projects-page li.pj-row")).to_have_count(5, timeout=10_000)
    elapsed = time.monotonic() - started
    assert elapsed < 120, elapsed
    status, body = pj.call("GET", "/api/projects")
    assert body["offers"] == [] and len(body["projects"]) == 5
    # The merged sessions are in the project they were merged into.
    works = sorted(
        len(pj.call("GET", "/api/project/" + r["id"])[1]["work"])
        for r in body["projects"]
    )
    assert sum(works) == 35, works  # 5 x 5 kept + 2 x 5 merged; 5 left loose
    assert page.errors == [], page.errors


def test_b2_keeping_the_last_group_opens_it_where_its_finish_line_asks(
    open_page, scene, pj
):
    """Keep under "Proposed finish line" on the last group: the sort is over,
    so its page opens, and the finish line it proposed asks for a yes. (It
    left a list that said "No finish line yet" and nothing more.)"""
    from playwright.sync_api import expect

    scene("first")
    page = open_page("#projects")
    groups = page.locator("#projects-page li.pj-group")
    expect(groups).to_have_count(6, timeout=10_000)
    for left in (5, 4, 3, 2, 1):
        groups.first.get_by_role("button", name="Keep", exact=True).click()
        expect(groups).to_have_count(left, timeout=10_000)
    # Kept while others are left: the sort stays the page.
    expect(page.locator(".pj-sort-foot")).to_contain_text("Kept:")
    last = groups.first.locator(".pj-name").inner_text()
    groups.first.get_by_role("button", name="Keep", exact=True).click()
    expect(page.get_by_role("heading", name=last)).to_be_visible(timeout=10_000)
    expect(page.get_by_text("Is this the finish line?")).to_be_visible()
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
    word = page.locator("#projects-page .pj-page-head .pj-word")
    expect(word).to_have_text("On track")
    # A live check finds the last point true: no click, no reload.
    prove(DOCS)
    expect(head).to_contain_text("4 of 4 true", timeout=15_000)
    expect(word).to_have_text(re.compile(r"^Done"), timeout=15_000)
    # The rail's row too.
    expect(
        page.locator("#projects-page [data-project='%s']" % DOCS).first
    ).to_contain_text("4 of 4")
    assert page.errors == [], page.errors


def test_d_tell_sam(open_page, scene, pj):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects")
    page.locator("li.pj-row[data-project='%s'] button.pj-row-main" % INVOICE).click()
    page.locator("#pj-tell").click()  # "Tell Sam…": the second click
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
