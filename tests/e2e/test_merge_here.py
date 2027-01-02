"""N1: a project with no remote can't push or open a pull request, so its
committed work goes into main here: the row menu's "Merge into <base>
here…" asks, merges the session's branch into the project's own checkout on
this computer, and says so (core/merge_here.py)."""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.request

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "merge-here-demo"


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
            "GIT_AUTHOR_NAME": "Test Person",
            "GIT_AUTHOR_EMAIL": "person@example.invalid",
            "GIT_COMMITTER_NAME": "Test Person",
            "GIT_COMMITTER_EMAIL": "person@example.invalid",
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(cwd),
        },
    ).stdout.strip()


def _row(srv):
    return next((s for s in srv.state() if s.get("title") == TITLE), None)


def _start(srv):
    req = urllib.request.Request(
        srv.base_url + "/api/instances",
        data=json.dumps({"title": TITLE, "repo_path": str(srv.repo)}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status in (200, 202), r.status
    end = time.time() + 30
    while time.time() < end:
        row = _row(srv)
        if row and row.get("status") not in (None, "", "loading") and row.get("folder"):
            return row
        time.sleep(0.25)
    raise AssertionError("the session never started: %r" % _row(srv))


def test_the_menu_merges_committed_work_into_main_here(mf_server, page, open_app):
    row = _start(mf_server)
    wt = row["folder"]
    assert wt != str(mf_server.repo)
    (__import__("pathlib").Path(wt) / "notes.txt").write_text("the session's work\n")
    _git(wt, "add", "notes.txt")
    _git(wt, "commit", "-qm", "the session's work")
    head = _git(wt, "rev-parse", "HEAD")
    # The row learns it is committed, with no remote, and its base.
    end = time.time() + 40
    while time.time() < end:
        row = _row(mf_server) or {}
        if (
            row.get("stage") == "committed"
            and row.get("has_origin") is False
            and row.get("base_branch")
        ):
            break
        time.sleep(0.5)
    assert row.get("stage") == "committed", row.get("stage")
    base = row["base_branch"]
    assert _git(mf_server.repo, "rev-parse", base) != head

    page.set_viewport_size({"width": 1440, "height": 900})
    open_app(mf_server)
    item = page.locator("li.inst[data-title='%s']" % TITLE)
    expect(item).to_be_visible(timeout=30_000)
    item.click(button="right")
    page.get_by_role(
        "menuitem", name=re.compile("Merge into %s here" % re.escape(base))
    ).first.click()
    page.get_by_role("button", name="Merge into %s" % base, exact=True).click()
    expect(
        page.get_by_text("Merged into %s on this computer" % base).first
    ).to_be_visible(timeout=15_000)
    # Main in the project's own checkout now has the session's work.
    assert _git(mf_server.repo, "rev-parse", base) == head
    assert (mf_server.repo / "notes.txt").read_text() == "the session's work\n"
