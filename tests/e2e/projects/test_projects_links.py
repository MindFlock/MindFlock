"""Projects, the links and the last owner's-walk fixes, in a browser on the
same sealed scratch MindFlock as the four journeys (see this package's
conftest; every project and person is invented):

- "slipped, not told" on a list row opens Tell for that person: one click.
- The Work-in-it actions (Keep, Move…) stand in one column on every row.
- A Stuck project's In the way box carries the server's act {label, hash}
  as its primary button, on the computer and on the phone.
- The phone page opens the place a link names: /m#projects (the list),
  /m#projects/<id> (that project: the iPhone app sends
  mindflock://projects/<id> so), and /m#home (Home). Each also works while
  the page is open, and the address then goes back to /m.
- On the phone's list too, the owed words open Tell, as a sheet.
"""

from __future__ import annotations

PARTNER = "p-0000000001"  # Stuck, "slipped, not told", one person: Noor
NIGHTLY = "p-0000000002"
INVOICE = "p-0000000003"


def test_slipped_not_told_opens_tell_for_that_person_in_one_click(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects")
    owed = page.locator("li.pj-row[data-project='%s'] .pj-owed" % PARTNER)
    expect(owed).to_have_text("slipped, not told", timeout=10_000)
    owed.click()
    dialog = page.locator("#pj-tell-dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog).to_contain_text("Noor")
    expect(dialog.locator("textarea")).to_have_value(
        __import__("re").compile(r"^Hi Noor, a short update on Partner API keys\.")
    )
    assert page.evaluate("location.hash") == "#projects/%s/tell/Noor" % PARTNER
    # Tell opened over that project's page, so closing it leaves you there.
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0, timeout=5_000)
    assert page.evaluate("location.hash") == "#projects/" + PARTNER
    # Back on the list, the rest of a row still opens its project.
    page.evaluate("location.hash = '#projects'")
    # A person's click on the row's reason (the name's button covers the row).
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
    acts = page.locator("#projects-page .pj-work-row:not(.is-fold) .pj-work-acts")
    expect(acts).to_have_count(4, timeout=10_000)
    boxes = [acts.nth(i).bounding_box() for i in range(4)]
    moves = page.locator("#projects-page .pj-work-acts button:last-child")
    move_boxes = [moves.nth(i).bounding_box() for i in range(4)]
    for b in boxes[1:]:
        assert abs(b["x"] - boxes[0]["x"]) < 1, boxes  # one column
    for b in move_boxes[1:]:
        assert (
            abs(b["x"] + b["width"] - move_boxes[0]["x"] - move_boxes[0]["width"]) < 1
        ), move_boxes
    assert [moves.nth(i).inner_text() for i in range(4)] == ["Move…"] * 4


def test_a_stuck_projects_box_has_the_servers_button(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = open_page("#projects/" + PARTNER)
    act = page.locator("#pj-way-act")
    expect(act).to_have_text("Open the merged session", timeout=10_000)
    assert "btn-primary" in (act.get_attribute("class") or "")
    act.click()
    # The session the work stopped in, on its card in Needs you.
    page.wait_for_function("location.hash.startsWith('#needs-you')", timeout=10_000)
    assert (
        page.evaluate("decodeURIComponent(location.hash)") == "#needs-you/partner-keys"
    )
    expect(page.locator("#projects-page")).to_have_count(0)
    # A project with nothing to do about it has no button there.
    page.evaluate("location.hash = '#projects/%s'" % INVOICE)
    expect(page.locator(".pj-box.is-way")).to_contain_text(
        "A4 or US Letter", timeout=10_000
    )
    expect(page.locator("#pj-way-act")).to_have_count(0)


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
    expect(page.locator(".v1-pj-row .v1-pj-name").first).to_have_text(
        "Partner API keys"
    )
    assert _hash_clears(page), "the address stays on #projects"
    # Home does not come up over it once it is ready.
    page.wait_for_timeout(1500)
    expect(rows.first).to_be_visible()


def test_the_phone_opens_a_project_from_a_link(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects/" + INVOICE)
    lede = page.locator(".v1-pj-lede")
    expect(lede).to_contain_text("Invoice export is waiting on you", timeout=15_000)
    expect(lede).to_be_visible()
    expect(page.locator(".v1-pj-box")).to_have_count(3)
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
    lede = page.locator(".v1-pj-lede")
    expect(lede).to_contain_text("Partner API keys", timeout=15_000)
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


def test_the_phones_list_opens_tell_from_the_owed_words(open_page, scene):
    import re

    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects")
    owed = page.locator(
        ".v1-pj-row-wrap:has([data-project='%s']) .v1-pj-owed" % PARTNER
    )
    expect(owed).to_have_text("slipped, not told", timeout=15_000)
    owed.click()
    sheet = page.locator("#v1-pj-tell-sheet")
    expect(sheet).to_be_visible(timeout=10_000)
    expect(sheet).to_contain_text("Noor")
    expect(sheet.locator("textarea")).to_have_value(
        re.compile(r"^Hi Noor, a short update on Partner API keys\.")
    )
    # It opened on the list: the list is still under it.
    expect(page.locator(".v1-pj-row")).to_have_count(7)
    expect(page.locator(".v1-pj-lede")).to_have_count(0)


def test_the_phones_stuck_box_has_the_servers_button(open_page, scene):
    from playwright.sync_api import expect

    scene("seven")
    page = _phone(open_page, "m#projects/" + PARTNER)
    act = page.locator("#v1-pj-way-act")
    expect(act).to_have_text("Open the merged session", timeout=15_000)
    expect(act).to_be_visible()
    assert "v1-pj-primary" in (act.get_attribute("class") or "")
