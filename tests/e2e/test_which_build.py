"""L5: which build is running, read off a window — Settings › Updates says
the short commit after the version, the bottom bar's computer button says
the build in its hover; both are GET /api/version's {version, commit}."""

from __future__ import annotations

import re

import pytest

expect = pytest.importorskip("playwright.sync_api").expect


def test_settings_and_the_bar_say_which_build_runs(mf_server, page, open_app):
    got = mf_server.api("/api/version")
    assert set(got) == {"version", "commit"}
    short = (got["commit"] or "")[:7]
    if not re.fullmatch(r"[0-9a-f]{7}", short):
        pytest.skip("this sandbox's server knows no commit")

    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server)
    item = page.locator(".mf-computer-item").first
    expect(item).to_be_visible(timeout=30_000)
    item.hover()
    tip = page.locator("[role=tooltip]")
    expect(tip).to_contain_text(", build " + short, timeout=10_000)
    # The name a screen reader hears is the computer's, not the build's.
    assert ", build " not in (item.get_attribute("aria-label") or "")
    page.mouse.move(700, 450)

    page.locator("#settings-btn").click()
    settings = page.locator("#settings-page")
    expect(settings).to_be_visible(timeout=15_000)
    settings.locator(".set-nav-item[data-section='updates']").click()
    line = settings.locator("#upd-version")
    expect(line).to_contain_text(", build " + short, timeout=15_000)
    assert line.locator("span[title='%s']" % got["commit"]).count() == 1
