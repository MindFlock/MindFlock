"""First-use tips never cover the tabs, the lower bar or the strip above a
list (judge 8, finding 7).

"The top box sends what you write…" opened on top of the Reports tab, and the
click on Reports did nothing until Got it; at 1024 it covered the While you
were away strip. Here a tip is brought up for real (the page's clock moved
past the quiet first minutes, tips switched on) at 1440 and 1024: its card
touches none of the top bar, the tab row, the bottom bar, a row of tabs or a
strip, and one click on the Reports tab beside it opens Reports.

Reads only: it changes nothing of the fleet.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: What the card must never touch (components/tips/FeatureTips.tsx KEEP_CLEAR).
KEEP_CLEAR = (
    "#topbar, .mf-lower-bar, .mf-bar--bottom, [role=tablist], #away-strip, "
    ".rail-notices"
)
#: Tips on, none seen yet, the tour done.
_LOCAL = {
    "mf_welcome_tour": "true",
    "mf_hints": "true",
    "mf_feature_tips_on": "true",
    "mf_feature_tips": json.dumps(
        {"used": [], "dismissed": [], "shown": {}, "last": 0}
    ),
}
_INIT = (
    "(() => { const kv = %s; for (const k in kv) { try {"
    " if (!sessionStorage.getItem('r8t:' + k)) { localStorage.setItem(k, kv[k]);"
    " sessionStorage.setItem('r8t:' + k, '1'); } } catch (e) {} } })();"
    % json.dumps(_LOCAL)
)

_TOUCHING = """(sel) => {
  const card = document.querySelector('.ftip').getBoundingClientRect();
  const hit = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (card.left < r.right && r.left < card.right && card.top < r.bottom && r.top < card.bottom)
      hit.push((el.id || el.className || el.tagName) + '');
  }
  return hit;
}"""


@pytest.mark.parametrize("size", [(1440, 900), (1024, 768)], ids=["1440", "1024"])
def test_a_tip_covers_no_bar_and_the_tab_beside_it_works_first_time(
    _browser, fleet, size
):
    w, h = size
    ctx = _browser.new_context(viewport={"width": w, "height": h}, color_scheme="dark")
    ctx.add_init_script(_INIT)
    page = ctx.new_page()
    try:
        page.clock.install()
        page.goto(fleet.base_url + "/")
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        # To the end of the quiet first minutes after a load (3 min), then a
        # tick at a time until the tip is up (it fades by itself after 40 s).
        page.clock.run_for("02:58")
        tip = page.locator(".ftip")
        for _ in range(30):
            if tip.count() and tip.is_visible():
                break
            page.clock.run_for(1000)
        expect(tip).to_be_visible(timeout=5_000)
        page.wait_for_timeout(300)  # its layout effect has placed it
        assert page.evaluate(_TOUCHING, KEEP_CLEAR) == [], "the tip covers a bar"
        # The tab beside it works at the first click.
        projects = page.locator("#view-projects-btn")
        expect(projects).to_be_visible()
        projects.click(timeout=3_000)
        expect(page.locator("#view-projects-btn")).to_have_class(
            __import__("re").compile(r"\bis-on\b"), timeout=5_000
        )
    finally:
        ctx.close()
