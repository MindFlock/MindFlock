"""Messages that never lie on top of each other (judge 3, daily finding 8),
held in the real app on the round-8 fleet.

A sticky "Open PR failed" card sat over the next confirmations, and a
session put on a route showed no confirmation while its tile still said "Put
on a route" for 10 s. Runs after ``test_r8_1b_walk_fixes`` and before the
walk; it puts one session on a route and takes it off again.
"""

from __future__ import annotations

import time

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

#: An error card exactly as lib/errorPop draws it (it is not on the
#: extension API), into the host it creates.
_ERROR = r"""
() => {
  let host = document.getElementById("cs-errors");
  if (!host) { host = document.createElement("div"); host.id = "cs-errors"; document.body.appendChild(host); }
  const card = document.createElement("div");
  card.className = "cs-error";
  card.dataset.key = "Open PR failed gh";
  card.dataset.kind = "error";
  const head = document.createElement("div");
  head.className = "cs-error-head";
  head.textContent = "Open PR failed";
  const body = document.createElement("div");
  body.className = "cs-error-body";
  body.textContent = "failed to open a pull request: gh: not available in the sandbox";
  card.append(head, body);
  host.appendChild(card);
}
"""

#: Every visible toast that overlaps a visible error card.
_OVERLAPS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); return r.width && r.height && getComputedStyle(el).visibility !== "hidden" ? r : null; };
  const out = [];
  for (const e of document.querySelectorAll("#cs-errors .cs-error")) {
    const a = vis(e); if (!a) continue;
    for (const t of document.querySelectorAll(".ui-toast")) {
      const b = vis(t); if (!b) continue;
      if (a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)
        out.push((t.innerText || "").replace(/\s+/g, " ").slice(0, 60));
    }
  }
  return out;
}
"""


def test_an_error_that_stays_leaves_the_confirmations_beside_it(fleet, surface):
    page = surface("desk", "#needs-you")
    page.wait_for_timeout(1500)
    # One toast at a time (judge 6 newcomer 3): behind a toast that waits on
    # you (the notifications nudge, with its Turn on) a plain confirmation
    # folds to the bell, with a "more" line saying so.
    waiting = page.locator(".ui-toast").filter(
        has=page.get_by_role("button", name="Dismiss")
    )
    if waiting.count():
        page.evaluate("() => window.mindflock.toast('Answered Postgres')")
        expect(page.locator(".ui-toast", has_text="Answered Postgres")).to_have_count(
            0, timeout=3_000
        )
        expect(page.get_by_role("button", name="1 more · see them")).to_be_visible()
        for _ in range(3):
            d = page.locator(".ui-toast").get_by_role("button", name="Dismiss")
            if not d.count():
                break
            d.first.click()
            page.wait_for_timeout(300)
    page.evaluate(_ERROR)
    page.evaluate("() => window.mindflock.toast('Answered SQLite')")
    toast = page.locator(".ui-toast", has_text="Answered SQLite")
    expect(toast).to_be_visible(timeout=3_000)
    page.wait_for_timeout(400)  # the stack places itself on the next frames
    assert page.evaluate(_OVERLAPS) == []
    # Errors first: the error card is nearer the corner than the toast.
    err = page.locator("#cs-errors .cs-error").first.bounding_box()
    box = toast.bounding_box()
    assert box["y"] + box["height"] <= err["y"], (box, err)


def test_a_route_switch_confirms_at_once_and_the_tile_shows_it(fleet, surface):
    page = surface("desk", "")
    # One session's tile, by name: which tiles are up, and their order, is
    # the page's own (the last used first), and "the first with a route"
    # became another tile in the middle of the test.
    title = "search-index"
    page.locator("li.inst[data-title='%s'] .meta .title" % title).first.click()
    pane = page.locator("section.pane[data-title='%s']" % title)
    expect(pane.locator(".prs-chip").first).to_be_visible(timeout=20_000)
    chip = pane.locator(".prs-chip").first
    before = chip.inner_text().strip()
    chip.click()
    menu = page.get_by_role("menu").last
    expect(menu).to_be_visible(timeout=3_000)
    menu.get_by_text("More routes…").click()
    option = page.get_by_role("option").first
    expect(option).to_be_visible(timeout=3_000)
    name = option.inner_text().split("\n")[0].strip()
    t0 = time.monotonic()
    option.click()
    toast = page.locator(".ui-toast", has_text=title).first
    # Said at the click, before (or as) the server answers.
    expect(toast).to_be_visible(timeout=1_000)
    # The tile shows the new route within a second, not at the next tick.
    expect(pane.locator(".prs-chip").first).to_contain_text(name[:12], timeout=1_000)
    assert time.monotonic() - t0 < 1.5
    # Its Undo puts the old route back.
    toast.get_by_role("button", name="Undo").first.click()
    expect(pane.locator(".prs-chip").first).to_contain_text(before[:12], timeout=5_000)


def test_the_notifications_nudge_asks_once_per_person_not_per_address(fleet, surface):
    """Newcomer judge 3: "A session needs you — Turn on notifications" came
    back on every load. A new address for the same MindFlock starts with
    empty browser storage; the mark in the synced prefs still says asked."""
    nudge = ".ui-toast:has-text('Want a nudge when this happens?')"
    page = surface("desk", "#needs-you")
    # Shown here (or by an earlier test on this fleet): the mark is synced.
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if "notify-nudge" in (fleet.get("/api/prefs").get("tours_seen") or []):
            break
        page.wait_for_timeout(500)
    assert "notify-nudge" in (fleet.get("/api/prefs").get("tours_seen") or [])
    # The same MindFlock at another address: a fresh browser storage.
    other = page.context.browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        p2 = other.new_page()
        p2.goto(fleet.base_url.replace("127.0.0.1", "localhost") + "/#needs-you")
        expect(p2.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        p2.wait_for_timeout(6_000)
        assert p2.locator(nudge).count() == 0
    finally:
        other.close()
