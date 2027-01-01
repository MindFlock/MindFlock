"""Reach and return, and the file view (docs/web-ui.md "The file view").

Each journey drives the real bundle in headless Chrome against a sandboxed
server (conftest.py), with a stub agent CLI: nothing here depends on one
vendor's CLI.

* the file view opens from a double-clicked diff line, at that line;
* find across the workspace opens a hit's file at its line;
* a hand edit lands in the worktree, the Diff tab shows it, and the agent
  reads one line about it with its next prompt (typed into its terminal);
* an edit made in the second the Diff tab opens is shown too;
* a Diff tab that cannot follow the worktree says so, and catches up;
* a 20,000-line file opens and jumps to its end without a long frame;
* Open in my editor runs the editor on that file at that line;
* the checks strip's failed check and new review thread arrive without a
  reload, and the thread opens the file at its line;
* the ticket a session came from is on the bottom bar, and its move on the
  board shows there without a reload.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "lamp-post"


def _row(srv, title=TITLE):
    return next((s for s in srv.state() if s.get("title") == title), {})


def _worktree(srv, title=TITLE) -> Path:
    deadline = time.time() + 30
    while time.time() < deadline:
        row = _row(srv, title)
        for key in ("folder", "path"):
            p = row.get(key)
            if (
                p
                and Path(p).is_dir()
                and (Path(p) / ".git").exists()
                and Path(p) != srv.repo
            ):
                return Path(p)
        time.sleep(0.25)
    raise AssertionError("no worktree for %r: %r" % (title, _row(srv, title)))


def _ready(page, srv, open_app, files=None):
    _create_session(srv, TITLE)
    wt = _worktree(srv)
    for rel, text in (files or {}).items():
        p = wt / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    open_app(srv, "/#terminals")  # these journeys work in a pane, not on Home
    pane = page.locator("section.pane[data-title='%s']" % TITLE)
    expect(pane).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    return wt, pane


def _no_dialog(page):
    """A first-load note (What moved) may open over the work: close it, as
    the person would, before pressing what lies under it."""
    for _ in range(4):
        if not page.locator(".ui-dlg-layer").count():
            return
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)


def _diff_tab(pane):
    pane.locator("button.tile-tab[data-tab='diff']").click()
    expect(pane.locator(".pane-diff-inner")).to_be_visible(timeout=15_000)


APP = "".join("line %d of the app\n" % i for i in range(1, 41))


def _changed_app(wt):
    text = APP.replace("line 20 of the app", "line 20 CHANGED by the agent")
    (wt / "src" / "app.py").write_text(text)


def _commit(srv, wt):
    env = {**os.environ, **srv.env}
    subprocess.run(["git", "-C", str(wt), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(wt), "commit", "-qm", "app"], check=True, env=env)


def test_a_double_clicked_diff_line_opens_the_file_there(mf_server, page, open_app):
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _commit(mf_server, wt)
    _changed_app(wt)
    _diff_tab(pane)
    line = pane.locator(
        ".pane-diff-inner [data-fv-line]", has_text="CHANGED by the agent"
    ).first
    expect(line).to_be_visible(timeout=15_000)
    line.dblclick()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    picked = fv.locator(".fv-line.is-sel")
    expect(picked).to_have_attribute("data-line", "20")
    expect(picked).to_contain_text("CHANGED by the agent")
    expect(fv.locator(".fv-line.is-changed[data-line='20']")).to_be_visible()
    # Syntax colours (Python): a keyword is drawn as one.
    # ← Changes goes back to the diff.
    fv.locator("button.fv-back").click()
    expect(pane.locator(".diff-file .sd-file[data-file='src/app.py']")).to_be_visible()


def test_find_across_the_workspace_opens_the_hit(mf_server, page, open_app):
    wt, pane = _ready(
        page,
        mf_server,
        open_app,
        {
            "src/app.py": APP,
            "lib/helpers.py": "def helper():\n    return 'needle in lib'\n",
        },
    )
    _changed_app(wt)
    _diff_tab(pane)
    pane.locator(".diff-file .sd-file[data-file='src/app.py']").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    fv.locator(".fv-body").click()
    page.keyboard.press("Control+Shift+F")
    box = fv.locator("input.fv-ws")
    expect(box).to_be_focused()
    box.fill("needle in lib")
    box.press("Enter")
    hit = fv.locator("button.fv-hit[data-hit='lib/helpers.py:2']")
    expect(hit).to_be_visible(timeout=10_000)
    hit.click()
    other = pane.locator(".fv[data-path='lib/helpers.py']")
    expect(other).to_be_visible(timeout=10_000)
    expect(other.locator(".fv-line.is-sel")).to_have_attribute("data-line", "2")
    # Find in the file and go to a line, by their keys.
    other.locator(".fv-body").click()
    page.keyboard.press("Control+F")
    find = other.locator("input.fv-find")
    expect(find).to_be_focused()
    find.fill("needle")
    find.press("Enter")
    expect(other.locator(".fv-matches")).to_have_text("1 of 1")
    expect(other.locator(".fv-mark.is-cur")).to_have_text("needle")


def _pane_text(srv, title=TITLE) -> str:
    row = _row(srv, title)
    name = row.get("tmux_name")
    env = {k: v for k, v in srv.env.items() if k not in ("TMUX", "TMUX_PANE")}
    out = subprocess.run(
        ["tmux", "-S", str(srv.tmux_socket), "capture-pane", "-p", "-J", "-t", name],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
    )
    return out.stdout.decode("utf-8", "replace")


def test_a_hand_edit_is_saved_seen_in_the_diff_and_told_to_the_agent(
    mf_server, page, open_app
):
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _changed_app(wt)
    _diff_tab(pane)
    pane.locator(".diff-file .sd-file[data-file='src/app.py']").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    fv.locator(".fv-line[data-line='7'] .fv-ln").click()
    fv.locator("button.fv-edit").click()
    box = fv.locator("textarea.fv-edit-text")
    expect(box).to_have_value("line 7 of the app")
    box.fill("line 7 fixed BY HAND")
    fv.locator("button.fv-save").click()
    expect(fv.locator(".fv-line[data-line='7']")).to_contain_text(
        "line 7 fixed BY HAND", timeout=10_000
    )
    # In the worktree, and nowhere else.
    assert "line 7 fixed BY HAND" in (wt / "src" / "app.py").read_text()
    assert "BY HAND" not in (mf_server.repo / "README.md").read_text()
    # The diff shows it.
    fv.locator("button.fv-back").click()
    expect(
        pane.locator(".pane-diff-inner", has_text="line 7 fixed BY HAND")
    ).to_be_visible(timeout=15_000)
    # The agent's next prompt carries the one line (the send box's path).
    req = __import__("urllib.request").request.Request(
        mf_server.base_url + "/api/instances/%s/send" % TITLE,
        data=json.dumps({"text": "carry on please"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with __import__("urllib.request").request.urlopen(req, timeout=30) as r:
        assert r.status == 200
    deadline = time.time() + 20
    screen = ""
    while time.time() < deadline:
        screen = _pane_text(mf_server)
        if "carry on please" in screen:
            break
        time.sleep(0.3)
    flat = " ".join(screen.split())
    assert "the person edited by hand src/app.py line 7" in flat, flat[-800:]
    assert "Keep their change; don't overwrite it.] carry on please" in flat, flat[
        -800:
    ]


def test_an_edit_made_as_the_diff_tab_opens_is_shown(mf_server, page, open_app):
    """The open Diff tab follows the worktree (lib/diffLive): its first ask
    is the stamp it starts from. That ask waited a whole round when the tab
    had just opened (its root was not known yet), so an edit made in that
    second went into the starting stamp and was never shown: a hand edit
    saved right after opening the file view stayed out of the diff (CI, a
    slow runner). The edit here keeps the file's line count, so the row's
    diff stats do not move: only the watch can bring it."""
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _changed_app(wt)
    deadline = time.time() + 30
    while time.time() < deadline:
        if (_row(mf_server).get("diff_stat") or {}).get("additions") == 40:
            break
        time.sleep(0.25)
    else:
        raise AssertionError("no diff stats: %r" % _row(mf_server))
    # The page has the stats too (the tab's count): they do not move again.
    expect(pane.locator("button.tile-tab[data-tab='diff']")).to_contain_text(
        "1", timeout=30_000
    )
    _no_dialog(page)
    _diff_tab(pane)
    expect(
        pane.locator(".pane-diff-inner", has_text="line 20 CHANGED by the agent")
    ).to_be_visible(timeout=15_000)
    text = (wt / "src" / "app.py").read_text()
    (wt / "src" / "app.py").write_text(
        text.replace("line 9 of the app", "line 9 edited just after")
    )
    expect(
        pane.locator(".pane-diff-inner", has_text="line 9 edited just after")
    ).to_be_visible(timeout=10_000)


def test_a_diff_tab_that_cannot_follow_says_so_and_catches_up(
    mf_server, page, open_app
):
    """The open Diff tab follows the worktree by asking for its stamp. One
    failed ask used to end that for good, and the tab then sat on an old
    diff without a word. Now it says it is not following, asks again (less
    often), and once answered shows what changed meanwhile."""
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _changed_app(wt)
    expect(pane.locator("button.tile-tab[data-tab='diff']")).to_contain_text(
        "1", timeout=30_000
    )
    asks = {"n": 0}

    def _stamp(route):
        asks["n"] += 1
        if asks["n"] <= 2:
            route.fulfill(status=500, body='{"error": "busy"}')
        else:
            route.continue_()

    page.route("**/diff-stamp", _stamp)
    _no_dialog(page)
    _diff_tab(pane)
    expect(
        pane.locator(".pane-diff-inner", has_text="line 20 CHANGED by the agent")
    ).to_be_visible(timeout=15_000)
    note = pane.locator(".diff-follow-off")
    expect(note).to_have_text("Not following edits now", timeout=10_000)
    text = (wt / "src" / "app.py").read_text()
    (wt / "src" / "app.py").write_text(
        text.replace("line 9 of the app", "line 9 edited while not followed")
    )
    expect(
        pane.locator(".pane-diff-inner", has_text="line 9 edited while not followed")
    ).to_be_visible(timeout=20_000)
    expect(note).to_have_count(0)
    assert asks["n"] >= 3, asks


def test_a_20000_line_file_opens_without_freezing(mf_server, page, open_app):
    big = "".join(
        "row %05d = compute(%d)  # filler\n" % (i, i) for i in range(1, 20001)
    )
    wt, pane = _ready(
        page, mf_server, open_app, {"src/app.py": APP, "data/big.py": big}
    )
    _changed_app(wt)
    _diff_tab(pane)
    pane.locator(".diff-file .sd-file[data-file='src/app.py']").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    page.evaluate("""() => { window.__long = [];
          window.__lo = new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long.push(e.duration); });
          window.__lo.observe({ type: "longtask", buffered: false }); }""")
    fv.locator("button.fv-ws-btn").click()
    box = fv.locator("input.fv-ws")
    box.fill("row 19999 =")
    box.press("Enter")
    hit = fv.locator("button.fv-hit[data-hit='data/big.py:19999']")
    expect(hit).to_be_visible(timeout=15_000)
    sel = ".fv[data-path='data/big.py'] .fv-line.is-sel[data-line='19999']"
    # The page notes the press and the moment the line is drawn itself: how
    # long the open took, not how often the test looked (expect polls at up
    # to 1 s apart, and a slow machine paid that on top).
    page.evaluate(
        """(sel) => {
          window.__t0 = null; window.__shown = null;
          document.addEventListener("pointerdown", () => { if (window.__t0 === null) window.__t0 = performance.now(); }, { capture: true, once: true });
          const seen = () => { const e = document.querySelector(sel); return !!e && e.getBoundingClientRect().height > 0; };
          const mo = new MutationObserver(() => { if (seen()) { window.__shown = performance.now(); mo.disconnect(); } });
          mo.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] });
        }""",
        sel,
    )
    hit.click()
    target = pane.locator(sel)
    expect(target).to_be_visible(timeout=15_000)
    page.wait_for_function("() => window.__shown !== null && window.__t0 !== null")
    took = page.evaluate("() => window.__shown - window.__t0")
    drawn = pane.locator(".fv[data-path='data/big.py'] .fv-line").count()
    # Scroll back to the top: still only the lines near the view, once the
    # first line is drawn (not after a set wait).
    page.evaluate(
        """() => { const b = document.querySelector(".fv[data-path='data/big.py'] .fv-body"); b.scrollTop = 0; }"""
    )
    expect(
        pane.locator(".fv[data-path='data/big.py'] .fv-line[data-line='1']")
    ).to_be_visible(timeout=10_000)
    drawn_top = pane.locator(".fv[data-path='data/big.py'] .fv-line").count()
    # Every long task up to now, delivered or still queued in the observer.
    longest = max(
        page.evaluate(
            "() => window.__long.concat(window.__lo.takeRecords().map((e) => e.duration))"
        )
        or [0]
    )
    print(
        "20,000-line file: opened at line 19999 in %.0f ms, %d lines drawn "
        "(%d at the top), longest task %.0f ms" % (took, drawn, drawn_top, longest)
    )
    assert drawn < 200, drawn
    assert drawn_top < 200, drawn_top
    assert took < 3000, took
    assert longest < 300, longest


def test_a_file_opened_at_a_line_stays_there_when_its_changes_come_later(
    mf_server, page, open_app
):
    """CI, under load: a search hit opened data/big.py at line 19,999, the
    text drew there, and the file's changed lines (every line: a new file)
    came after it and pulled the view back to line 1. The header still said
    "line 19999". Here the changed lines are held back until the text is
    drawn at the asked line, so that order happens every time."""
    big = "".join(
        "row %05d = compute(%d)  # filler\n" % (i, i) for i in range(1, 20001)
    )
    wt, pane = _ready(
        page, mf_server, open_app, {"src/app.py": APP, "data/big.py": big}
    )
    _changed_app(wt)
    _diff_tab(pane)
    held = []
    page.route(
        re.compile(r".*/file-diff\?path=data%2Fbig\.py.*"),
        lambda route: held.append(route),
    )
    pane.locator(".diff-file .sd-file[data-file='src/app.py']").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    fv.locator("button.fv-ws-btn").click()
    box = fv.locator("input.fv-ws")
    box.fill("row 19999 =")
    box.press("Enter")
    fv.locator("button.fv-hit[data-hit='data/big.py:19999']").click()
    sel = ".fv[data-path='data/big.py'] .fv-line.is-sel[data-line='19999']"
    expect(pane.locator(sel)).to_be_visible(timeout=15_000)
    wait_for_held = time.time() + 10
    while not held and time.time() < wait_for_held:
        page.wait_for_timeout(100)
    assert held, "the file's changed lines were never asked for"
    for r in held:
        r.continue_()
    # The changed lines are in (every drawn line is marked) …
    expect(
        pane.locator(".fv[data-path='data/big.py'] .fv-line.is-changed").first
    ).to_be_visible(timeout=15_000)
    page.wait_for_timeout(500)
    # … and the view is still at the asked line.
    expect(pane.locator(sel)).to_be_visible()
    top = page.evaluate(
        """() => document.querySelector(".fv[data-path='data/big.py'] .fv-body").scrollTop"""
    )
    assert top > 19000 * 10, top
    page.unroute(re.compile(r".*/file-diff\?path=data%2Fbig\.py.*"))


def test_open_in_my_editor_opens_the_file_at_the_line(mf_server, page, open_app):
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _commit(mf_server, wt)
    _changed_app(wt)
    # A stand-in for the person's editor: Cursor is the default, and its
    # shell command is looked up on PATH when the button is pressed.
    log = mf_server.scratch / "editor-argv.txt"
    stub = mf_server.scratch / "bin" / "cursor"
    stub.write_text('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % log)
    stub.chmod(0o755)
    _diff_tab(pane)
    pane.locator(".diff-file .sd-file[data-file='src/app.py']").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    fv.locator(".fv-line[data-line='20'] .fv-ln").click()
    fv.locator("button.fv-editor").click()
    deadline = time.time() + 15
    while time.time() < deadline and not log.exists():
        time.sleep(0.2)
    argv = log.read_text().split("\n")
    assert argv[:3] == [str(wt), "-g", "%s:20" % (wt / "src" / "app.py")], argv
    # The diff's own per-file button: the file at its first change.
    log.unlink()
    fv.locator("button.fv-back").click()
    pane.locator(".diff-file button.diff-file-editor").first.click()
    deadline = time.time() + 15
    while time.time() < deadline and not log.exists():
        time.sleep(0.2)
    # The file is new on this branch, so its first change is its line 1.
    assert log.read_text().split("\n")[2] == "%s:1" % (
        wt / "src" / "app.py"
    ), log.read_text()


def test_checks_and_a_review_thread_come_back_without_a_reload(
    mf_server, page, open_app
):
    """The checks strip reads GitHub through the server; here the server's
    two answers are stood in for (the row says the PR is open, the checks
    doc changes from running to failed with a new review thread) so the
    journey sees what the person sees when they come back."""
    wt, pane = _ready(page, mf_server, open_app, {"src/app.py": APP})
    _changed_app(wt)
    state = {"phase": "running"}
    pr = "https://github.example/acme/app/pull/7"

    def rows(route):
        resp = route.fetch()
        data = resp.json()
        items = data if isinstance(data, list) else data.get("instances", data)
        for r in items if isinstance(items, list) else []:
            if r.get("title") == TITLE:
                r["stage"] = "pr"
                r["pr_url"] = pr
                r["merge_state"] = {
                    "url": pr,
                    "number": 7,
                    "checks": "pending" if state["phase"] == "running" else "failed",
                }
        route.fulfill(response=resp, json=data)

    def checks(route):
        failed = state["phase"] != "running"
        doc = {
            "checks": [
                {
                    "id": "c1",
                    "name": "unit tests",
                    "state": "failed" if failed else "pending",
                    "conclusion": "failure" if failed else "",
                    "url": "https://github.example/acme/app/actions/runs/1/job/2",
                    "seconds": 42,
                    "summary": "",
                    "job_id": None,
                }
            ],
            "summary": {
                "verdict": "failed" if failed else "pending",
                "total": 1,
                "failed": 1 if failed else 0,
                "pending": 0 if failed else 1,
                "passed": 0,
            },
            "pr": {"number": 7, "url": pr, "state": "OPEN"},
            "conflicts": [],
            "comments": {
                "unresolved": 1 if failed else 0,
                "error": "",
                "threads": (
                    [
                        {
                            "path": "src/app.py",
                            "line": 20,
                            "url": pr + "#discussion_r1",
                            "author": "reviewer",
                            "text": "Please keep line 20 as it was",
                        }
                    ]
                    if failed
                    else []
                ),
            },
            "next_step": None,
            "watch": None,
            "head_sha": "abc",
            "fetched_at": time.time(),
            "why": "",
            "rate_limited_until": 0,
        }
        route.fulfill(json=doc)

    page.route("**/api/instances", rows)
    page.route("**/api/instances?*", rows)
    page.route("**/api/instances/%s/pr-checks" % TITLE, checks)
    strip = pane.locator(".pc-strip")
    expect(strip).to_be_visible(timeout=20_000)
    # They come back: CI failed, a reviewer wrote. No reload.
    state["phase"] = "failed"
    expect(strip).to_have_class(
        __import__("re").compile("is-(bad|failed|danger)"), timeout=30_000
    )
    _no_dialog(page)
    strip.locator("button.pc-details").click()
    link = strip.locator(".pc-check a.pc-link")
    expect(link).to_have_attribute(
        "href", "https://github.example/acme/app/actions/runs/1/job/2"
    )
    thread = strip.locator(".pc-thread")
    expect(thread).to_contain_text("Please keep line 20 as it was")
    expect(thread.locator("a.pc-link")).to_have_attribute("href", pr + "#discussion_r1")
    thread.locator("button.pc-thread-open").click()
    fv = pane.locator(".fv[data-path='src/app.py']")
    expect(fv).to_be_visible(timeout=10_000)
    expect(fv.locator(".fv-line.is-sel")).to_have_attribute("data-line", "20")


def test_the_ticket_is_one_click_away_and_its_move_comes_back(
    mf_server, page, open_app
):
    store = mf_server.home / ".mindflock" / "session_tickets.json"
    rec = {
        TITLE: {
            "source": "tracker",
            "id": "123",
            "key": "sc-123",
            "name": "Fix the login loop",
            "url": "https://tracker.example/story/123",
            "state": "To do",
            "moved_at": 0,
            "checked_at": time.time(),
        }
    }
    store.write_text(json.dumps(rec))
    _wt, pane = _ready(page, mf_server, open_app)
    pane.click(position={"x": 40, "y": 10})
    item = page.locator(".bar-ticket")
    expect(item).to_have_text("sc-123 · To do", timeout=20_000)
    # Someone moved it on the board; the server's next read says so.
    rec[TITLE]["state"] = "In review"
    rec[TITLE]["moved_at"] = time.time()
    store.write_text(json.dumps(rec))
    expect(item).to_have_text("sc-123 · moved to In review", timeout=20_000)
    # The tracker's page, stood in for: the click lands on the ticket.
    page.context.route(
        "https://tracker.example/**",
        lambda route: route.fulfill(
            body="<title>ticket</title>", content_type="text/html"
        ),
    )
    _no_dialog(page)
    with page.expect_popup() as pop:
        item.click()
    pop.value.wait_for_load_state()
    assert pop.value.url == "https://tracker.example/story/123", pop.value.url
