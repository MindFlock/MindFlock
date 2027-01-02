"""After "Sounds good", work already done is shipped, not sent again (the
lead's u9 item 2, from the desktop walk).

The walk agreed a project's finish line after its session had done the
work, and the page said "no session has worked on it since… Your move:
send one on it". With the session idle and its work in its folder, not
merged, what is left is to merge it: the page says so under "Left before
it is done", and "Open <session>" opens the session, where it ships.

Each test makes its own session (its own title), and puts away "MindFlock
1.0: what moved" when it opens: the journeys share one server, and the
sheet, shown once on a later load, covered the page in the second test.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "footer-links"
#: The second test's own session.
NAMED = "footer-names"


def _row(srv, title=TITLE):
    return next((s for s in srv.state() if s.get("title") == title), {}) or {}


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


def _open(page, open_app, srv, path):
    """Open ``path`` and put away "what moved" if it comes up (once)."""
    open_app(srv, path)
    try:
        page.get_by_role("button", name=re.compile("^Got it")).click(timeout=4_000)
    except Exception:  # noqa: BLE001 — not shown on this load
        pass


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
    _open(page, open_app, mf_server, "/#projects/" + pid)
    # Built, not merged, nobody working: what is left is to merge it, and
    # "Open footer-links" opens the session where it ships.
    expect(page.locator(".pj-left")).to_contain_text("Merge it", timeout=20_000)
    expect(page.locator(".pj-left")).not_to_contain_text("send one on it")
    act = page.locator("#pj-go")
    expect(act).to_have_text("Open " + TITLE)
    act.click()
    pane = page.locator("section.pane[data-title='%s']" % TITLE)
    expect(pane).to_be_visible(timeout=15_000)


def test_a_session_named_on_the_page_opens_its_tile(mf_server, page, open_app):
    """Its name under Work in it selected it behind Projects: nothing seemed
    to happen. It opens its tile on the grid."""
    _create_session(mf_server, NAMED)
    lid = _row(mf_server, NAMED).get("lineage_id")
    assert lid, _row(mf_server, NAMED)
    made = _post(
        mf_server,
        "/api/projects/make",
        {
            "name": "Footer link names",
            "sessions": [lid],
            "from_prompt": "Name the footer links",
        },
    )
    page.set_viewport_size({"width": 1440, "height": 900})
    _open(page, open_app, mf_server, "/#projects/" + made["id"])
    page.locator(".pj-work-title", has_text=NAMED).click()
    expect(page.locator("section.pane[data-title='%s']" % NAMED)).to_be_visible(
        timeout=15_000
    )
    expect(page.locator("#projects-page")).to_have_count(0)
