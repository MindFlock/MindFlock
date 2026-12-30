"""The phone page's links (the iPhone helper's findings): /m#home opens
Home; #needs-you/<id> and #card=<id> open that card; a card the address
names always ends on top, on a fresh load (Home's first read must not cover
it) and when it comes while the answer to the card before it is on its way.
"""

import json
import re

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402


def _cards(page):
    body = page.request.get(page.url.split("/m")[0] + "/api/decisions").json()
    return body.get("cards") or []


def _home(page):
    return page.locator(".hth").first


def _on_top(page, cid):
    """The card ``cid`` is what shows: the stack open at it, Home under it."""
    expect(page.locator("#v1-stack")).to_be_visible(timeout=15_000)
    expect(page.locator("#v1-stack .v1s-card").first).to_have_attribute(
        "data-card", cid, timeout=15_000
    )
    expect(_home(page)).to_be_hidden()


def test_home_hash_opens_home(fleet, surface):
    page = surface("phone")
    page.goto(fleet.base_url + "/m#home")
    expect(_home(page)).to_be_visible(timeout=20_000)
    assert page.evaluate("location.hash") == ""
    # From the list, the address again: Home.
    page.locator(".hth-back").first.click()
    expect(_home(page)).to_be_hidden()
    page.evaluate("location.hash = '#home'")
    expect(_home(page)).to_be_visible()


def test_needs_you_hash_opens_that_card_and_home_is_back_after(fleet, surface):
    page = surface("phone")
    expect(_home(page)).to_be_visible(timeout=20_000)
    cards = _cards(page)
    assert len(cards) >= 3, "the fleet has cards"
    cid = cards[2]["id"]
    page.evaluate(
        "(id) => { location.hash = '#needs-you/' + encodeURIComponent(id); }", cid
    )
    _on_top(page, cid)
    page.locator("#v1-stack .v1-back").first.click()
    expect(page.locator("#v1-stack")).to_be_hidden()
    expect(_home(page)).to_be_visible()


def test_a_fresh_load_of_a_card_link_ends_with_that_card_on_top(fleet, surface):
    """Seen 1 in 5 before: Home's first read finished after the link had
    cleared the address, and Home covered the card."""
    page = surface("phone")
    expect(_home(page)).to_be_visible(timeout=20_000)
    cards = _cards(page)
    for i in range(5):
        cid = cards[(i + 1) % len(cards)]["id"]
        page.goto(fleet.base_url + "/m#card=" + cid)
        _on_top(page, cid)
        page.wait_for_timeout(2500)  # every read in: still on top
        _on_top(page, cid)


def test_a_card_linked_while_the_answer_before_it_is_on_its_way_ends_on_top(
    fleet, surface
):
    """Seen 1 in 5 before: a #card=<id> within a second of answering the
    card before it, and that answer's end moved past it, or closed the stack
    for Home, which covered the new card."""
    page = surface("phone")
    expect(_home(page)).to_be_visible(timeout=20_000)
    cards = [c for c in _cards(page) if c.get("kind") == "permission"]
    others = [c for c in _cards(page) if c.get("kind") != "permission"]
    assert cards and len(others) >= 2, "the fleet has a permission and more"
    first, named = cards[0], others[-1]
    held = []

    def _hold(route):
        # The answer's reply waits until the new link is in (nothing reaches
        # the session: the reply is the test's own).
        if route.request.method == "POST":
            held.append(route)
        else:
            route.continue_()

    page.route(re.compile(r".*/api/decisions/[^/?]+/[^/?]+$"), _hold)
    page.goto(fleet.base_url + "/m#card=" + first["id"])
    _on_top(page, first["id"])
    page.wait_for_timeout(800)  # past the answer guard
    page.locator("#v1-stack").get_by_role(
        "button", name=re.compile(r"^1\. Yes")
    ).first.click()
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held, "the answer was sent"
    page.evaluate(
        "(id) => { location.hash = '#card=' + encodeURIComponent(id); }", named["id"]
    )
    page.wait_for_timeout(300)
    held[0].fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps({"ok": True, "effect": "Runs this one command"}),
    )
    page.wait_for_timeout(1500)
    _on_top(page, named["id"])


def test_a_list_change_mid_press_does_not_lose_the_answer(fleet, surface):
    """The iPhone live walk lost 1 press in 24: "10 need you" became "11"
    while a finger was on the card's answer; the card was drawn again, the
    tap went nowhere, and the same card stayed with no toast. A real press
    here: the finger goes down, the list grows, the finger comes up."""
    page = surface("phone")
    expect(_home(page)).to_be_visible(timeout=20_000)
    cards = [c for c in _cards(page) if c.get("kind") == "permission"]
    assert cards, "the fleet has a permission card"
    first = cards[0]
    grow = {"on": False}
    sent = []

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        if grow["on"]:
            extra = dict(body["cards"][-1], id="new-one")
            body["cards"] = body["cards"] + [extra]
            body["count"] = len(body["cards"])
        route.fulfill(response=resp, body=json.dumps(body))

    def _answer(route):
        if route.request.method != "POST":
            route.continue_()
            return
        sent.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "effect": "Runs this one command"}),
        )

    page.route(re.compile(r".*/api/decisions(\?.*)?$"), _list)
    page.route(re.compile(r".*/api/decisions/[^/?]+/[^/?]+$"), _answer)
    page.goto(fleet.base_url + "/m#card=" + first["id"])
    _on_top(page, first["id"])
    page.wait_for_timeout(800)  # past the answer guard
    count = page.locator("#v1-stack .v1s-of")
    before = count.inner_text()
    yes = page.locator("#v1-stack").get_by_role("button", name=re.compile(r"^1\. Yes"))
    box = yes.first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    grow["on"] = True
    with page.expect_response(re.compile(r".*/api/decisions(\?.*)?$")):
        page.evaluate("() => window.MindFlockStack.refresh()")
    page.wait_for_timeout(300)
    page.mouse.up()
    for _ in range(30):
        if sent:
            break
        page.wait_for_timeout(100)
    assert len(sent) == 1 and first["id"] in sent[0], sent
    page.wait_for_timeout(500)
    assert len(sent) == 1  # once
    expect(page.locator("#v1-stack .v1s-toast")).to_be_visible()
    # The list grew: drawn under the finger, or right after the press where
    # the page holds redraws while a finger is down (mobile-press.js).
    expect(count).not_to_have_text(before, timeout=5_000)


def test_the_need_you_pill_is_pressable_from_home(fleet, surface):
    """Home's thread lies under the phone's head, never over it: the pills
    stay pressable. Need you opens the cards over Home, and Home is back
    when they close; Routes is the person choosing that list."""
    page = surface("phone")
    home = _home(page)
    expect(home).to_be_visible(timeout=20_000)
    pill = page.locator("button.v1-pill[data-pill=needs]").first
    expect(pill).to_be_visible()
    # Nothing covers it: the press lands on the pill itself.
    pill.click(trial=True, timeout=5_000)
    head = page.locator("#home-bar").bounding_box()
    top = home.bounding_box()["y"]
    assert abs(top - (head["y"] + head["height"])) <= 1, (top, head)
    if __import__("os").environ.get("MINDFLOCK_E2E_SHOTS") == "1":
        from pathlib import Path

        out = Path(__file__).resolve().parents[1] / "_artifacts" / "phone-links"
        out.mkdir(parents=True, exist_ok=True)
        import socket

        host = re.escape(socket.gethostname().split(".")[0])
        # No machine's own name in a picture: it reads "laptop".
        page.evaluate(
            r"""(h) => { const re = new RegExp(h + '(\.local)?', 'gi');
              const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
              while ((n = w.nextNode())) { const v = n.nodeValue.replace(re, 'laptop'); if (v !== n.nodeValue) n.nodeValue = v; } }""",
            host,
        )
        page.screenshot(path=str(out / "home-under-the-head.png"))
    pill.click()
    expect(page.locator("#v1-stack")).to_be_visible(timeout=10_000)
    expect(home).to_be_hidden()
    page.locator("#v1-stack .v1-back").first.click()
    expect(page.locator("#v1-stack")).to_be_hidden()
    expect(home).to_be_visible()
    page.locator("button.v1-pill[data-pill=routes]").first.click()
    expect(home).to_be_hidden()


def test_what_home_covers_is_out_of_reach_until_sessions(fleet, surface):
    """Home's thread covers the list under the head. The list's rows took no
    tap (Home lay over them) yet a key or a screen reader still reached
    them: while Home is open they are not there; the head's pills are, and
    "‹ Sessions" brings the list back."""
    page = surface("phone")
    home = _home(page)
    expect(home).to_be_visible(timeout=20_000)
    row = page.locator("#home-list .v1-row").first
    expect(row).to_be_attached(timeout=15_000)
    expect(row).to_be_hidden()
    # Tab after Tab never lands in the list.
    hits = []
    for _ in range(40):
        page.keyboard.press("Tab")
        hit = page.evaluate(
            "() => { const a = document.activeElement;"
            " return a && a.closest && a.closest('#home-list, #home-note')"
            " ? a.outerHTML.slice(0, 80) : ''; }"
        )
        if hit:
            hits.append(hit)
    assert hits == [], hits
    page.locator("button.v1-pill[data-pill=needs]").first.click(
        trial=True, timeout=5_000
    )
    page.locator(".hth-back").first.click()
    expect(home).to_be_hidden()
    expect(row).to_be_visible()
    row.click(trial=True, timeout=5_000)


@pytest.mark.parametrize("width", [390, 320])
def test_homes_field_rows_stay_on_one_line_with_44_px_presses(fleet, surface, width):
    """Every press on Home's field reaches 44 px each way (the mode pills by
    a hit area larger than their drawn 32 px), and neither its row of modes
    nor its row of buttons wraps on a 390 or a 320 px phone."""
    page = surface("phone")
    page.set_viewport_size({"width": width, "height": 700})
    expect(_home(page)).to_be_visible(timeout=20_000)
    got = page.evaluate("""() => {
          const box = (e) => {
            const r = e.getBoundingClientRect(), b = getComputedStyle(e, '::before');
            let t = r.top, h = r.height;
            if (b.content !== 'none' && b.position === 'absolute') {
              t = r.top + 1 + parseFloat(b.top); h = r.bottom - 1 - parseFloat(b.bottom) - t;
            }
            return {top: Math.round(r.top), w: r.width, h: h, hitTop: t};
          };
          const all = (s) => [...document.querySelectorAll(s)].filter((e) => e.offsetParent).map(box);
          return {modes: all('#hth .hth-mode'), row: all('#hth .hth-row > button'), width: innerWidth};
        }""")
    assert len(got["modes"]) == 3 and len(got["row"]) >= 2, got
    for name in ("modes", "row"):
        assert len({b["top"] for b in got[name]}) == 1, (width, name, got[name])
        for b in got[name]:
            assert b["w"] >= 44 and b["h"] >= 43.5, (width, name, b)


#: WebKit on iOS, as the iPhone's trace shows it (r-d1.app.log): the click
#: of a tap is dropped when nodes were added or removed anywhere on the page
#: between the finger going down and coming up, even with the same button,
#: still connected, under the finger. Chrome keeps that click; this puts
#: iOS's rule into the page (window.__dropped counts the clicks it ate).
WEBKIT_TAP = """
(() => {
  let mo = null, dirty = false;
  window.__dropped = 0;
  document.addEventListener('pointerdown', () => {
    dirty = false;
    if (mo) mo.disconnect();
    mo = new MutationObserver((rs) => { if (rs.length) dirty = true; });
    mo.observe(document, { childList: true, characterData: true, subtree: true });
  }, true);
  document.addEventListener('pointerup', () => { if (mo) { mo.takeRecords().length && (dirty = true); mo.disconnect(); mo = null; } }, true);
  window.addEventListener('click', (ev) => {
    if (!dirty) return;
    dirty = false;
    window.__dropped += 1;
    ev.stopImmediatePropagation();
    ev.preventDefault();
  }, true);
})();
"""

#: A redraw of a sessions sheet's list (mobile.html's div.sheet-list), the
#: way every phone redraw starts: its first line is the press gate's.
SHEET_REDRAW = """() => {
  const list = document.querySelector('div.sheet-list');
  const draw = () => {
    if (window.MindFlockPress && window.MindFlockPress.hold('test-sheet', draw)) return;
    list.textContent = '';
    for (let i = 0; i < 15; i++) list.appendChild(document.createElement('div'));
    window.__sheetDrawn = (window.__sheetDrawn || 0) + 1;
  };
  draw();
}"""


def test_no_press_is_lost_to_a_redraw_while_the_finger_is_down(fleet, surface):
    """The iPhone lost 2 presses in 24: 15–19 ms after the finger went down
    on a card's answer, the list grew ("10 need you" became 11) and the
    pills (nav), Home's list and a sheet's list were drawn again; the
    finger came up on the same button and iOS gave no click. While a finger
    is down every redraw waits for its press (mobile-press.js): the click
    lands, the answer goes once, and the redraws come right after."""
    page = surface("phone")
    page.add_init_script(script=WEBKIT_TAP)
    # The press gate comes from the page itself (mobile.html loads
    # mobile-press.js before mobile-home.js).
    expect(_home(page)).to_be_visible(timeout=20_000)
    cards = [c for c in _cards(page) if c.get("kind") == "permission"]
    assert cards, "the fleet has a permission card"
    first = cards[0]
    grow = {"on": False}
    sent = []

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        if grow["on"]:
            extra = dict(body["cards"][-1], id="new-one")
            body["cards"] = body["cards"] + [extra]
            body["count"] = len(body["cards"])
        route.fulfill(response=resp, body=json.dumps(body))

    def _answer(route):
        if route.request.method != "POST":
            route.continue_()
            return
        sent.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "effect": "Runs this one command"}),
        )

    page.route(re.compile(r".*/api/decisions(\?.*)?$"), _list)
    page.route(re.compile(r".*/api/decisions/[^/?]+/[^/?]+$"), _answer)
    # A new page load, so both scripts above are in it from the start (a
    # change of the address's # alone loads nothing).
    page.goto("about:blank")
    page.goto(fleet.base_url + "/m#card=" + first["id"])
    _on_top(page, first["id"])
    page.wait_for_timeout(800)  # past the answer guard
    pill = page.locator("button.v1-pill[data-pill=needs]").first
    pill_before = pill.inner_text()
    count = page.locator("#v1-stack .v1s-of")
    before = count.inner_text()
    yes = page.locator("#v1-stack").get_by_role("button", name=re.compile(r"^1\. Yes"))
    box = yes.first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    grow["on"] = True
    with page.expect_response(re.compile(r".*/api/decisions(\?.*)?$")):
        page.evaluate(
            "() => { window.MindFlockStack.refresh(); window.MindFlockHome.refresh(true); }"
        )
    page.evaluate(SHEET_REDRAW)
    page.wait_for_timeout(300)
    # What is on screen while the finger is still down.
    during = (
        count.inner_text(),
        pill.inner_text(),
        page.evaluate("window.__sheetDrawn || 0"),
    )
    page.mouse.up()
    for _ in range(30):
        if sent:
            break
        page.wait_for_timeout(100)
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten the click"
    assert len(sent) == 1 and first["id"] in sent[0], sent
    page.wait_for_timeout(500)
    assert len(sent) == 1  # once
    expect(page.locator("#v1-stack .v1s-toast")).to_be_visible()
    # Held while the finger was down: nothing was drawn again...
    assert during == (before, pill_before, 0), during
    # ...and the redraws held during the press came right after it.
    assert page.evaluate("window.__sheetDrawn || 0") == 1
    expect(pill).not_to_have_text(pill_before, timeout=5_000)
