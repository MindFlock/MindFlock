"""The corner card on the owner's laptop (update 2, real try): it stays
where it came and as it came, a press in its first seconds is answered or
visibly refused, a session whose tile is covered gets its card, and the card
and the toasts leave the line being typed in a pane clear.

Answers are caught in the page (``page.route``): nothing here is really
answered, so the fleet stays as the walk after it expects.
"""

from __future__ import annotations

import re
import time

import pytest

from tests.e2e.round8._fleet import wait_for

expect = pytest.importorskip("playwright.sync_api").expect

CARD = "aside.corner-card"

#: Where the card is, its fold, its box and whether its buttons are dimmed
#: ("not yet"), read in one go.
SPOT = """
(sel) => {
  const c = document.querySelector(sel);
  if (!c) return null;
  const r = c.getBoundingClientRect();
  return {place: c.dataset.place || '', fold: c.dataset.fold || '',
          box: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
          notYet: c.hasAttribute('data-not-yet'),
          id: (c.getAttribute('aria-label') || '') + ' | ' + ((c.querySelector('.corner-headline') || {}).textContent || '')};
}
"""


def _no(page):
    """The card's No: its pair's, or the prompt's own No row."""
    return (
        page.locator(CARD)
        .locator("button.corner-no, .corner-block button")
        .filter(has_text=re.compile(r"^\s*\d*\s*No\b"))
    )


def _catch_answers(page) -> list:
    """Every answer the page sends, caught and answered "ok"."""
    sent = []

    def _ok(route):
        sent.append(route.request.url)
        route.fulfill(status=200, content_type="application/json", body='{"ok": true}')

    page.route("**/api/decisions/*/yes", _ok)
    page.route("**/api/decisions/*/no", _ok)
    page.route("**/api/instances/*/answer", _ok)
    return sent


def test_the_corner_card_stays_as_it_came_and_a_press_at_1s_is_not_swallowed(
    fleet, surface
):
    page = surface("desk", "")
    page.set_viewport_size({"width": 1500, "height": 950})
    sent = _catch_answers(page)
    posts = []
    page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
    page.evaluate("location.hash = '#reports'")
    expect(page.locator(CARD)).to_be_visible(timeout=20_000)
    # Later on each card until one with a No in sight comes up (its pair's,
    # or the prompt's own No row); that card's arrival is the moment watched.
    for _ in range(8):
        if _no(page).count():
            break
        was = page.evaluate(SPOT, CARD)["id"]
        page.locator(
            CARD + " :is(button.corner-later, button.corner-later-text)"
        ).first.click()
        page.wait_for_function(
            "([s, was]) => { const c = document.querySelector(s); if (!c) return false;"
            " const id = (c.getAttribute('aria-label') || '') + ' | ' + ((c.querySelector('.corner-headline') || {}).textContent || '');"
            " return id !== was }",
            arg=[CARD, was],
            timeout=10_000,
        )
    assert _no(page).count(), page.locator(CARD).inner_text()
    t0 = time.time()
    first = page.evaluate(SPOT, CARD)
    seen, pressed, refused = [first], False, False
    while time.time() - t0 < 4.5:
        s = page.evaluate(SPOT, CARD)
        if (
            s
            and s["id"] == first["id"]
            and (s["place"], s["fold"], s["box"])
            != (
                seen[-1]["place"],
                seen[-1]["fold"],
                seen[-1]["box"],
            )
        ):
            seen.append(dict(s, at=round(time.time() - t0, 2)))
        if not pressed and time.time() - t0 >= 1.0:
            pressed = True
            no = _no(page)
            if no.count():
                no.first.click()
                time.sleep(0.05)
                refused = page.evaluate(SPOT, CARD) is not None and bool(
                    page.evaluate(SPOT, CARD)["notYet"]
                )
        time.sleep(0.05)
    # Never moved or folded by itself.
    assert len(seen) == 1, seen
    # The No at 1 s went, opened Needs you for its why, or was refused in
    # sight: never nothing at all.
    opened = page.evaluate("() => location.hash").startswith("#needs-you")
    assert sent or opened or refused, (
        "the No did nothing",
        first,
        posts,
        page.locator(CARD).inner_text() if page.locator(CARD).count() else "",
        page.locator(".ui-toast").all_inner_texts(),
    )


#: What lies over the last lines of the pane with the keyboard: the corner
#: card and each toast, by name, with the box they share with those lines.
OVER_TYPING = """
(rows) => {
  const pane = document.activeElement && document.activeElement.closest('.pane');
  if (!pane) return ['no pane has the keyboard'];
  const term = pane.querySelector('.xterm-screen') || pane;
  const t = term.getBoundingClientRect();
  const band = {left: t.left, right: t.right, top: t.bottom - rows * 18, bottom: t.bottom};
  const out = [];
  for (const el of document.querySelectorAll('aside.corner-card, .ui-toast')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || el.getAttribute('aria-hidden') === 'true') continue;
    if (getComputedStyle(el).visibility === 'hidden') continue;  // waiting in the stack, unseen
    if (r.left < band.right && band.left < r.right && r.top < band.bottom && band.top < r.bottom)
      out.push((el.className || '').split(' ')[0] + ' ' + [r.left, r.top, r.width, r.height].map(Math.round).join(',')
               + ' over the last lines ' + [band.left, band.top, band.right, band.bottom].map(Math.round).join(','));
  }
  return out;
}
"""


@pytest.mark.parametrize("card", ["card", "no card"])
@pytest.mark.parametrize("size", [(1500, 950), (700, 900)])
def test_the_card_and_toasts_leave_the_line_being_typed_clear(
    fleet, surface, size, card
):
    from tests.e2e.round8.test_r8_1_rules import _one_calm_pane

    page = surface("desk", "")
    page.set_viewport_size({"width": 1500, "height": 950})
    pane = _one_calm_pane(page)
    if card == "no card":
        # Every corner card put away (Later, kept in this browser only): a
        # toast alone in the corner, as on the laptop at 700 x 900.
        for _ in range(10):
            later = page.locator(
                CARD + " :is(button.corner-later, button.corner-later-text)"
            )
            if not later.count():
                break
            later.first.click()
            page.wait_for_timeout(300)
    # The owner's sizes; the pane is set up wide (its row is easy to click).
    page.set_viewport_size({"width": size[0], "height": size[1]})
    pane.locator(".xterm, .term, [class*=terminal]").first.click()
    # A toast as the laptop had one (67 px, with an Undo, so it gets a place
    # beside the corner card): in the page's own toast stack, so the corner
    # stack's own rules place it.
    page.evaluate("""() => {
          let stack = document.querySelector('.ui-toasts');
          if (!stack) { stack = document.createElement('div'); stack.className = 'ui-toasts'; document.body.appendChild(stack); }
          const t = document.createElement('div');
          t.className = 'ui-toast has-action'; t.style.height = '67px'; t.textContent = 'Answered — billing-export · Undo';
          stack.appendChild(t);
        }""")
    page.keyboard.type("a few words")
    # The pane was just opened and the window sized by this test: from the
    # moment the panes have settled (the laptop's cover lasted all 11 s).
    page.wait_for_timeout(600)
    over, end = [], time.time() + 6.0
    while time.time() < end:
        over += page.evaluate(OVER_TYPING, 3)
        time.sleep(0.2)
    page.keyboard.press("Control+u")
    assert page.evaluate(
        "() => [...document.querySelectorAll('.ui-toast')].some(t => getComputedStyle(t).visibility !== 'hidden')"
    ), "no toast in sight to check"
    assert not sorted(set(over)), sorted(set(over))


def _asking(fleet) -> str:
    """A session that asks something now (a permission or a question)."""
    for c in fleet.decisions()["cards"]:
        t = (c.get("session") or {}).get("title")
        if (
            t
            and c.get("band") == "blocked"
            and c.get("kind") in ("permission", "choice", "ask", "question")
        ):
            return t
    raise AssertionError("no session asks anything")


def _diag(fleet, page):
    """What the server and the page hold, for a failure's message."""
    cards = [
        ((c.get("session") or {}).get("title"), c.get("kind"), c.get("band"))
        for c in fleet.decisions()["cards"]
    ]
    dom = page.evaluate(
        """() => ({card: [...document.querySelectorAll('aside.corner-card')].map(c => [c.getAttribute('aria-label'), c.dataset.place, c.dataset.fold, JSON.stringify(c.getBoundingClientRect())]),
                   panes: [...document.querySelectorAll('.pane[data-title]')].map(p => p.dataset.title),
                   hash: location.hash, focus: document.activeElement && document.activeElement.className,
                   later: localStorage.getItem('mf-corner-later'),
                   under: Object.fromEntries([['bottom', 681, 908], ['top', 84, 311], ['lineTop', 84, 118], ['lineBottom', 874, 908]].map(([n, t, b]) => {
                     const seen = new Set();
                     for (let y = t + 8; y < b; y += 24) for (let x = 1160; x < 1488; x += 40) {
                       const e = document.elementsFromPoint(x, y).find(e => !e.closest('aside.corner-card, .corner-stack, .typing-band'));
                       if (e) seen.add(e.tagName + '.' + String(e.className).split(' ').slice(0, 2).join('.') + (e.textContent || '').trim().slice(0, 20));
                     }
                     return [n, [...seen].slice(0, 8)];
                   })) })"""
    )
    return {"cards": cards, "dom": dom}


def test_a_tile_under_home_open_large_gets_its_corner_card(fleet, surface):
    """Its tile is in the grid but Home lies over it: nobody can see it."""
    from tests.e2e.round8.test_r8_1_rules import _one_calm_pane

    who = _asking(fleet)
    page = surface("desk", "")
    page.set_viewport_size({"width": 1500, "height": 950})
    _one_calm_pane(page, who)
    # Its own tile on screen: no corner card for it. Every other one away.
    for _ in range(10):
        later = page.locator(
            CARD + " :is(button.corner-later, button.corner-later-text)"
        )
        if not later.count():
            break
        later.first.click()
        page.wait_for_timeout(300)
    expect(page.locator(CARD)).to_have_count(0, timeout=5_000)
    page.locator("#new-btn").click()
    expect(page.locator(".home-over")).to_be_visible(timeout=10_000)
    card = page.locator(CARD)
    try:
        expect(card).to_be_visible(timeout=5_000)
    except AssertionError:
        raise AssertionError(_diag(fleet, page))
    expect(card).to_have_attribute("aria-label", who + " asks you")
    assert card.get_attribute("data-place") in ("bottom", "top")


def test_in_a_grid_of_four_the_card_of_a_session_not_in_it_shows(fleet, surface):
    """Typing in one of four tiles: the card of a session not in the grid is
    shown (whole or as its line), never left off for seconds.

    The grid opens with the session looked at last among its tiles. Here
    that is db-migration, whose agent closed after a crash, as an earlier
    test left it in CI (where it was the first tile): its tile says so and
    has no terminal, so the typing goes into a tile that has one."""
    page = surface("desk", "")
    page.set_viewport_size({"width": 1500, "height": 950})
    expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
    page.locator("li.inst[data-title='db-migration']").click()
    expect(page.locator("section.pane[data-title='db-migration']")).to_be_visible(
        timeout=10_000
    )
    page.locator("#panes-btn").click()
    page.locator("[role^=menuitem]:has-text('4')").first.click()
    panes = page.locator("section.pane:not(.missing-pane):not(.loading-pane)")
    expect(panes).to_have_count(4, timeout=10_000)
    shown = page.evaluate(
        "() => [...document.querySelectorAll('.pane[data-title]')].map(p => p.dataset.title)"
    )
    outside = "api-auth"
    assert outside not in shown, shown
    term = ".xterm, .term, [class*=terminal]"
    assert "db-migration" in shown, shown
    closed = page.locator("section.pane[data-title='db-migration']")
    expect(closed).to_contain_text("Agent closed")
    expect(closed.locator(term)).to_have_count(0)
    # Every card of the four tiles is theirs (no corner card): typing in one
    # that runs, a session outside the grid starts to ask.
    live = panes.filter(has=page.locator(term))
    expect(live).to_have_count(3, timeout=10_000)
    live.first.locator(term).first.click()
    page.keyboard.type("a few words")
    try:
        fleet.set_screen(outside, "choose")
        # The corner shows one card at a time: one of a session outside the
        # grid (api-auth's, or one ranked before it).
        try:
            page.wait_for_function(
                """(shown) => { const c = document.querySelector('aside.corner-card');
                     if (!c) return false;
                     const who = (c.getAttribute('aria-label') || '').replace(/ asks you$/, '');
                     return who && !shown.includes(who) }""",
                arg=shown,
                timeout=15_000,
            )
        except Exception:
            raise AssertionError(_diag(fleet, page))
        # While it is there it is in sight (its session may move on and the
        # card go: that is no fault).
        places, end = [], time.time() + 6.0
        while time.time() < end:
            places.append(
                page.evaluate(
                    "() => { const c = document.querySelector('aside.corner-card'); return c && c.dataset.place }"
                )
            )
            time.sleep(0.2)
        assert "off" not in places, places
    finally:
        page.keyboard.press("Control+u")
        fleet.set_screen(outside, "idle")


def test_the_corner_says_the_same_words_as_needs_you(fleet, surface):
    """One wording for the same answer in both places: the prompt's own
    answers, never "Sure, just this once" or "No thanks…" beside them."""
    # A permission of its own (earlier journeys answer the seeded ones).
    who = "api-auth"
    fleet.set_screen(who, "ask")
    try:
        _same_words(fleet, surface, who)
    finally:
        fleet.set_screen(who, "idle")


def _same_words(fleet, surface, who):
    wait_for(
        lambda: any(
            (c.get("session") or {}).get("title") == who
            and c.get("kind") == "permission"
            for c in fleet.decisions()["cards"]
        ),
        30,
        what=who + "'s permission",
    )
    page = surface("desk", "")
    page.set_viewport_size({"width": 1500, "height": 950})
    page.evaluate("location.hash = '#reports'")
    corner = {}
    for _ in range(8):
        c = page.locator(CARD)
        expect(c).to_be_visible(timeout=20_000)
        if (c.get_attribute("aria-label") or "").startswith(who):
            corner = c.locator("button").all_inner_texts()
            break
        was = page.evaluate(SPOT, CARD)["id"]
        c.locator(":is(button.corner-later, button.corner-later-text)").first.click()
        page.wait_for_function(
            "([s, was]) => { const c = document.querySelector(s); if (!c) return false;"
            " const id = (c.getAttribute('aria-label') || '') + ' | ' + ((c.querySelector('.corner-headline') || {}).textContent || '');"
            " return id !== was }",
            arg=[CARD, was],
            timeout=10_000,
        )
    assert corner, ("no corner card for " + who, _diag(fleet, page))
    page.evaluate("location.hash = '#needs-you'")
    page.locator("#dc-queue-col button.dc-q-btn", has_text=who).first.click()
    deck = page.locator(".dc-card, .dcc").first.locator("button")
    expect(deck.filter(has_text="Yes").first).to_be_visible(timeout=10_000)
    deck = deck.all_inner_texts()

    def labels(texts):
        return [t.split("\n")[1] for t in texts if re.match(r"^\d\n", t) and "\n" in t]

    assert not [t for t in corner if "just this once" in t or "No thanks" in t], corner
    assert labels(corner) and labels(corner) == labels(deck), (corner, deck)
