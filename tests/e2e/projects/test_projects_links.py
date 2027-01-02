"""Projects, the links, in a browser on the same sealed scratch MindFlock as
the journeys (see this package's conftest; every project and person is
invented):

- The rest of a list row (its status sentence) opens its project.
- The sessions' ⋯ stand in one column on every row.
- "Open <session>" is the page's one primary button (beside the first
  card's first answer), on the computer and on the phone; a card that
  can't be answered in place opens that card.
- The phone page opens the place a link names: /m#projects (the list),
  /m#projects/<id> (that project: the iPhone app sends
  mindflock://projects/<id> so), and /m#home (Home). Each also works while
  the page is open, and the address then goes back to /m.
- The phone's list says what the computer's does: steps and "needs you".
"""

from __future__ import annotations

PARTNER = "p-0000000001"  # Stuck, "slipped, not told", one person: Noor
NIGHTLY = "p-0000000002"
INVOICE = "p-0000000003"


def test_the_status_sentence_of_a_row_opens_its_project(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects")
    # A person's click on the row's status sentence (the name's button
    # covers the row).
    reason = page.locator("li.pj-row[data-project='%s'] .pj-row-b" % NIGHTLY)
    expect(reason).to_be_visible(timeout=10_000)
    box = reason.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.locator("#projects-page")).to_have_attribute("data-at", "project")
    assert page.evaluate("location.hash") == "#projects/" + NIGHTLY


def test_the_work_actions_stand_in_one_column(open_page, scene):
    from playwright.sync_api import expect

    scene("thirty")
    page = open_page("#projects/" + NIGHTLY)
    acts = page.locator("#projects-page .pj-work-row .pj-work-acts button")
    expect(acts.first).to_be_visible(timeout=10_000)
    n = acts.count()
    assert n >= 4, n
    boxes = [acts.nth(i).bounding_box() for i in range(n)]
    for b in boxes[1:]:
        assert abs(b["x"] - boxes[0]["x"]) < 1, boxes  # one column


def test_open_is_the_pages_one_primary_button(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects/" + PARTNER)
    go = page.locator("#pj-go")
    expect(go).to_contain_text("Open ", timeout=10_000)
    assert "btn-primary" in (go.get_attribute("class") or "")
    expect(page.locator("#projects-page .pj-arrive .btn-primary")).to_have_count(1)
    expect(page.locator("#projects-page .pj-page-head .btn-primary")).to_have_count(0)
    # A card that needs you is answered from the page: Answer opens it.
    page.evaluate("location.hash = '#projects/%s'" % INVOICE)
    card = page.locator("#projects-page .pj-card")
    expect(card).to_contain_text("A4 or US Letter", timeout=10_000)
    card.get_by_role("button", name="Answer").click()
    page.wait_for_function("location.hash.startsWith('#needs-you')", timeout=10_000)
    assert page.evaluate("decodeURIComponent(location.hash)") == "#needs-you/pdf-layout"


def _phone(open_page, where):
    from playwright.sync_api import expect

    page = open_page(where, w=390, h=844)
    expect(page.locator("html.v1")).to_have_count(1, timeout=15_000)
    return page


def _hash_clears(page):
    for _ in range(60):
        if page.evaluate("location.hash") == "":
            return True
        page.wait_for_timeout(250)
    return False


def test_the_phone_opens_the_projects_list_from_a_link(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects")
    rows = page.locator(".v1-pj-row")
    expect(rows).to_have_count(7, timeout=15_000)
    expect(rows.first).to_be_visible()
    # What waits on the person first, as on the computer.
    expect(page.locator(".v1-pj-row").first).to_have_attribute("data-group", "you")
    assert _hash_clears(page), "the address stays on #projects"
    # Home does not come up over it once it is ready.
    page.wait_for_timeout(1500)
    expect(rows.first).to_be_visible()


def test_the_phone_opens_a_project_from_a_link(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects/" + INVOICE)
    lede = page.locator(".v1-pj-now")
    expect(lede).to_contain_text("1 thing needs you", timeout=15_000)
    expect(page.locator(".v1-pj-card")).to_have_count(1)
    expect(page.locator(".v1-pj-card")).to_contain_text("A4 or US Letter")
    assert _hash_clears(page)
    page.wait_for_timeout(1500)
    expect(lede).to_be_visible()


def test_the_phone_follows_a_link_while_open_and_home_from_one(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m")
    home = page.locator(".hth:not(.hidden)")
    expect(home).to_have_count(1, timeout=15_000)
    # The app open on Home, then a mindflock://projects/<id> link.
    page.evaluate("location.hash = '#projects/%s'" % PARTNER)
    lede = page.locator(".v1-pj-title")
    expect(lede).to_have_text("Partner API keys", timeout=15_000)
    expect(lede).to_be_visible()
    expect(home).to_have_count(0)
    assert _hash_clears(page)
    # Then a link to Home.
    page.evaluate("location.hash = '#home'")
    expect(home).to_have_count(1, timeout=10_000)
    assert _hash_clears(page)


def test_the_phone_opens_home_from_a_link(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#home")
    expect(page.locator(".hth:not(.hidden)")).to_have_count(1, timeout=15_000)
    assert _hash_clears(page)


def test_the_phones_list_says_what_the_computers_does(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects")
    wrap = page.locator(".v1-pj-row-wrap:has([data-project='%s'])" % INVOICE)
    expect(wrap.locator(".v1-pj-needs-n")).to_have_text("needs you: 1", timeout=15_000)
    expect(wrap.locator(".v1-pj-steps")).to_be_visible()
    expect(wrap).to_contain_text("reports to Sam")
    expect(page.get_by_role("button", name="Not one", exact=True)).to_have_count(0)


def test_the_phones_project_opens_its_session(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects/" + PARTNER)
    go = page.locator("#v1-pj-go")
    expect(go).to_contain_text("Open ", timeout=15_000)
    expect(go).to_be_visible()
    assert "v1-pj-primary" in (go.get_attribute("class") or "")
