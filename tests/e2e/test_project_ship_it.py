"""After "Sounds good", work already done is shipped, not sent again (the
lead's u9 item 2, from the desktop walk).

The walk agreed a project's finish line after its session had done the
work, and the page said "no session has worked on it since… Your move:
send one on it". With the session idle and its work in its folder, not
merged, what is left is to ship it: the page says so, and its button opens
the session's diff, where it ships.
"""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "footer-links"


def _row(srv):
    return next((s for s in srv.state() if s.get("title") == TITLE), {}) or {}


def _post(srv, path, body):
    req = urllib.request.Request(
        srv.base_url + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status in (200, 201), r.status
        return json.loads(r.read().decode())


def _changed(srv):
    """Its folder holds a change and the server's diff-stat says so."""
    deadline = time.time() + 30
    wt = None
    while time.time() < deadline and wt is None:
        for key in ("folder", "path"):
            p = _row(srv).get(key)
            if p and Path(p).is_dir() and Path(p) != srv.repo:
                wt = Path(p)
                break
        time.sleep(0.25)
    assert wt is not None, _row(srv)
    (wt / "FOOTER.md").write_text("The footer links go to the right pages.\n")
    deadline = time.time() + 40
    while time.time() < deadline:
        d = _row(srv).get("diff_stat") or {}
        u = d.get("uncommitted") or {}
        if (d.get("files") or 0) + (u.get("files") or 0) > 0:
            return
        time.sleep(0.5)
    raise AssertionError("no diff-stat for the change: %r" % _row(srv))


def test_agreed_after_the_work_the_page_offers_to_ship_it(mf_server, page, open_app):
    _create_session(mf_server, TITLE)
    _changed(mf_server)
    lid = _row(mf_server).get("lineage_id")
    assert lid, _row(mf_server)
    made = _post(
        mf_server,
        "/api/projects/make",
        {
            "name": "Broken footer links",
            "sessions": [lid],
            "from_prompt": "Fix the broken footer links",
        },
    )
    pid = made["id"]
    _post(mf_server, "/api/project/%s/statements" % pid, {"agree": True})

    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server, "/#projects/" + pid)
    way = page.locator(".pj-box.is-way")
    expect(way).to_contain_text(
        TITLE + " has work that is not merged yet.", timeout=20_000
    )
    expect(page.locator(".pj-box.is-way")).not_to_contain_text("send one on it")
    act = page.locator("#pj-way-act")
    expect(act).to_have_text("Open %s to ship it" % TITLE)
    act.click()
    pane = page.locator("section.pane[data-title='%s']" % TITLE)
    expect(pane.locator(".pane-diff-inner")).to_be_visible(timeout=15_000)
    expect(pane.locator(".pane-diff-inner")).to_contain_text("FOOTER.md")


def test_a_session_named_on_the_page_opens_its_tile(mf_server, page, open_app):
    """Its name under Work in it selected it behind Projects: nothing seemed
    to happen. It opens its tile on the grid."""
    _create_session(mf_server, TITLE)
    lid = _row(mf_server).get("lineage_id")
    made = _post(
        mf_server,
        "/api/projects/make",
        {
            "name": "Broken footer links",
            "sessions": [lid],
            "from_prompt": "Fix the broken footer links",
        },
    )
    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server, "/#projects/" + made["id"])
    page.locator(".pj-work-title", has_text=TITLE).click()
    expect(page.locator("section.pane[data-title='%s']" % TITLE)).to_be_visible(
        timeout=15_000
    )
    expect(page.locator("#projects-page")).to_have_count(0)
