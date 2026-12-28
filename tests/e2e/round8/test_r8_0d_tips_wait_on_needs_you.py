"""A first-use tip never opens while you answer cards on Needs you; it waits
for a quiet moment on its own page (judge 8, a working day, finding 9).

"Routes shows every session's route…" opened over the Needs you list while
cards were being answered (SPEC §6.6.1: nothing opens by itself over your
work). Here, with tips on and none seen yet, the page's clock runs four
minutes on Needs you (past the quiet first three) and no tip opens. Back on
Terminals, the click that took you there holds it for 30 s more; after that
quiet, the tip opens there.

Reads only: it changes nothing of the fleet.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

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
    " if (!sessionStorage.getItem('r8w:' + k)) { localStorage.setItem(k, kv[k]);"
    " sessionStorage.setItem('r8w:' + k, '1'); } } catch (e) {} } })();"
    % json.dumps(_LOCAL)
)


def test_no_tip_on_needs_you_and_one_after_a_quiet_moment_on_terminals(_browser, fleet):
    ctx = _browser.new_context(
        viewport={"width": 1440, "height": 900}, color_scheme="dark"
    )
    ctx.add_init_script(_INIT)
    page = ctx.new_page()
    try:
        page.clock.install()
        page.goto(fleet.base_url + "/#needs-you")
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        tip = page.locator(".ftip")
        # Four minutes on Needs you, a tick at a time past the first three.
        page.clock.run_for("02:58")
        for _ in range(62):
            page.clock.run_for(1000)
            assert not (tip.count() and tip.is_visible()), "a tip opened on Needs you"
        # To Terminals: the click is no quiet moment, so nothing yet…
        page.locator("#view-terminals-btn").click()
        for _ in range(25):
            page.clock.run_for(1000)
            assert not (
                tip.count() and tip.is_visible()
            ), "a tip opened right after a click"
        # …and after 30 s with no click or key, the tip opens there.
        for _ in range(30):
            if tip.count() and tip.is_visible():
                break
            page.clock.run_for(1000)
        expect(tip).to_be_visible(timeout=5_000)
    finally:
        ctx.close()
