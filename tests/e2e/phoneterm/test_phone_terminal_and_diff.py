"""The phone does everything: a session's live terminal and its diff, at 390
and 320 wide (``/m``, touch).

From a row and from a card, one tap to the terminal: live output arrives, a
typed line goes in, the keys row sends Ctrl+C and the arrows, a drag up
scrolls back and Back to live returns; the terminal's type is the desktop
terminals' own. The diff: one file at a time, ‹ › and the files sheet move
between files, added and removed lines show, and nothing scrolls sideways.
Back returns to where the person was (the list, the card). Every control is
44 x 44. A terminal that is not on screen holds no live socket: Home, Diff,
Reader and a page in the background hold none.
"""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

import pytest

from tests.e2e.a11y.test_reach_and_motion import _hits
from tests.e2e.round8.test_phone_links import WEBKIT_TAP

_pw = pytest.importorskip("playwright.sync_api")
expect = _pw.expect

ROOT = Path(__file__).resolve().parents[3]
WIDTHS = (390, 320)

#: Every socket the page opens, kept so a test can count the live ones.
COUNT_SOCKETS = """(() => {
  const O = window.WebSocket;
  window.__mfSockets = [];
  const W = function (u, p) { const s = p ? new O(u, p) : new O(u); window.__mfSockets.push(s); return s; };
  W.prototype = O.prototype;
  W.CONNECTING = 0; W.OPEN = 1; W.CLOSING = 2; W.CLOSED = 3;
  window.WebSocket = W;
})();"""
#: Terminal and Shell sockets that are open or opening.
LIVE = (
    "(window.__mfSockets || []).filter(s => /\\/api\\/instances\\/.+\\/(terminal|shell)$/"
    ".test(s.url) && s.readyState < 2).length"
)


def _font_family() -> str:
    """The desktop terminals' font list (frontend/src/lib/terminalFont.ts)."""
    src = (ROOT / "frontend" / "src" / "lib" / "terminalFont.ts").read_text()
    return re.search(r"TERM_FONT_FAMILY = '([^']+)'", src).group(1)


def _phone(kb, w):
    page = kb(phone=True, w=w, h=844)
    page.context.add_init_script(COUNT_SOCKETS)
    page.reload()
    expect(page.locator(".hth").first).to_be_visible(timeout=20_000)
    return page


def _live(page) -> int:
    return page.evaluate(LIVE)


def _wait_live(page, n, timeout=8000):
    page.wait_for_function(LIVE + " === " + str(n), timeout=timeout)


def _screen(page) -> str:
    return page.evaluate("document.getElementById('app').dataset.screen || ''")


def _term_text(page) -> str:
    return page.locator("#term .xterm-rows").inner_text()


def _wait_text(page, pattern, timeout=15_000):
    page.wait_for_function(
        "(re) => new RegExp(re).test((document.querySelector('#term .xterm-rows') || {}).innerText || '')",
        arg=pattern,
        timeout=timeout,
    )


def _open_from_list(page, title):
    page.locator(".hth-back").first.click()
    row = page.locator('.v1-row[data-title="%s"]' % title)
    expect(row).to_be_visible(timeout=10_000)
    row.click()
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=10_000)
    assert _screen(page) == "session"


def _tab(page, name):
    page.locator('#tabs .tab[data-tab="%s"]' % name).click()


def _key(page, key):
    page.locator('#keys .key[data-key="%s"]' % key).click()


def _type_line(page, text):
    page.locator("#compose").fill(text)
    page.locator("#send").click()


def _drag_down(page, sel="#term"):
    """A one-finger drag down over ``sel`` (earlier output: tmux's scroll-back)."""
    box = page.locator(sel).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 60
    cdp = page.context.new_cdp_session(page)
    cdp.send(
        "Input.dispatchTouchEvent",
        {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]},
    )
    for i in range(1, 13):
        cdp.send(
            "Input.dispatchTouchEvent",
            {"type": "touchMove", "touchPoints": [{"x": x, "y": y + i * 22}]},
        )
        page.wait_for_timeout(30)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def _no_sideways(page, where):
    got = page.evaluate(
        "() => ({page: document.scrollingElement.scrollWidth, win: innerWidth,"
        " body: document.getElementById('diff-body').scrollWidth,"
        " box: document.getElementById('diff-body').clientWidth})"
    )
    assert got["page"] <= got["win"], "%s: the page scrolls sideways %s" % (where, got)
    assert got["body"] <= got["box"] + 1, "%s: the diff scrolls sideways %s" % (
        where,
        got,
    )


def _short(page, where, only=""):
    got = _hits(page, 44, only=only)
    bad = got["short"] + got["missed"] + got["over"]
    return ["%s: %s" % (where, x) for x in bad], got["n"]


def _changes(fleet, title, long_line):
    """Two changed files in ``title``'s worktree: a tracked file with one line
    changed (a removed and an added line) and a new file whose one line is
    far wider than a phone."""
    import json
    import urllib.request

    with urllib.request.urlopen(fleet.base_url + "/api/instances") as r:
        rows = json.loads(r.read())
    folder = next(i["folder"] for i in rows if i["title"] == title)
    tracked = subprocess.run(
        ["git", "-C", folder, "ls-files"], capture_output=True, text=True, check=True
    ).stdout.split()
    first = next(
        f for f in tracked if f.endswith((".py", ".md", ".ts", ".tsx", ".txt"))
    )
    p = Path(folder) / first
    text = p.read_text().splitlines() or [""]
    text[0] = text[0] + "  # changed on the phone journey"
    p.write_text("\n".join(text) + "\n")
    (Path(folder) / "zz_long_line.txt").write_text(long_line + "\n")
    return first


# ---- the terminal ------------------------------------------------------------


@pytest.mark.parametrize("w", WIDTHS)
def test_a_terminal_from_the_list_is_live_types_scrolls_back_and_comes_back(kb, w):
    page = _phone(kb, w)
    assert _live(page) == 0, "Home holds no terminal socket"
    _open_from_list(page, "worker-api")
    _wait_live(page, 1)
    # The terminal's own type: the desktop terminals' font list.
    fam = page.evaluate(
        "getComputedStyle(document.querySelector('#term .xterm-rows')).fontFamily"
    )
    assert fam.replace(" ", "") == _font_family().replace(" ", "")

    # A typed line goes in, and the agent's live output arrives.
    _type_line(page, "hello from the phone")
    _wait_text(page, r"> hello from the phone")
    _wait_text(page, r"\d+ tokens")
    first = re.search(r"(\d+) tokens", _term_text(page)).group(1)
    page.wait_for_function(
        "(was) => { const m = /(\\d+) tokens/.exec(document.querySelector('#term .xterm-rows').innerText); return m && m[1] !== was; }",
        arg=first,
        timeout=8000,
    )

    # A drag up scrolls back; the bar says so; Back to live returns.
    page.wait_for_timeout(7000)  # the stub's turn is over: a quiet screen
    _drag_down(page)
    bar = page.locator("#term-wrap .mt-back")
    expect(bar).to_be_visible(timeout=8000)
    expect(bar).to_contain_text("Scrolled back")
    bar.locator(".mt-back-live").click()
    expect(bar).to_have_count(0, timeout=8000)

    # Every control on the terminal's screen is 44 x 44.
    bad, n = _short(page, "terminal %d" % w)
    assert n > 10, "only %d controls measured" % n
    assert not bad, "\n".join(bad[:20])

    # Back: the list, as it was, and no socket.
    page.go_back()
    expect(page.locator('.v1-row[data-title="worker-api"]')).to_be_visible(timeout=8000)
    assert _screen(page) == "home"
    _wait_live(page, 0)


@pytest.mark.parametrize("w", WIDTHS)
def test_the_keys_row_sends_ctrl_c_and_the_arrows(kb, w):
    """On the session's Shell: ``cat -v`` shows what each key sends; ↑ and ←
    arrive as their escape codes, ^C ends cat and the shell answers again."""
    page = _phone(kb, w)
    _open_from_list(page, "worker-api")
    keys = page.evaluate(
        "[...document.querySelectorAll('#keys .key')].map(k => k.dataset.key)"
    )
    assert keys[:2] == ["esc", "ctrl-c"], keys
    for k in ("up", "down", "left", "right", "enter"):
        assert k in keys
    _tab(page, "shell")
    _wait_live(page, 1)
    page.wait_for_timeout(1500)
    _type_line(page, "cat -v")
    page.wait_for_timeout(800)
    _key(page, "up")
    _key(page, "left")
    _wait_text(page, r"\^\[\[A\^\[\[D")
    _key(page, "ctrl-c")
    page.wait_for_timeout(500)
    _type_line(page, "echo phone-$((40+2))")
    _wait_text(page, r"phone-42")


#: Each key's four edges, 1 px in, and what a press there meets.
KEY_EDGES = """() => [...document.querySelectorAll('#keys .key')].filter(k => k.offsetWidth).flatMap(k => {
  const r = k.getBoundingClientRect(), cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
  return [['top', cx, r.top + 1], ['bottom', cx, r.bottom - 1], ['left', r.left + 1, cy], ['right', r.right - 1, cy]]
    .filter(([, x]) => x >= 0 && x < innerWidth)
    .map(([side, x, y]) => { const t = document.elementFromPoint(x, y);
      return k.contains(t) ? '' : k.dataset.key + ' ' + side + ': ' + (t ? t.tagName.toLowerCase() + '.' + String(t.className).split(' ')[0] : 'nothing'); });
}).filter(Boolean)"""

#: Where xterm's hidden text box is, and the box it lies in.
HELPER = """() => { const ta = document.querySelector('#term .xterm-helper-textarea');
  const r = ta.getBoundingClientRect(), s = document.querySelector('#term .xterm-screen').getBoundingClientRect();
  return {focused: document.activeElement === ta, l: r.left, t: r.top, b: r.bottom, sr: s.right, sb: s.bottom}; }"""


@pytest.mark.parametrize("w", WIDTHS)
def test_the_terminals_hidden_text_box_never_takes_a_keys_press(kb, w):
    """xterm keeps a hidden text box at the cursor, a cell's size; with
    Linux's fonts the cell at the last row reached into the keys row and
    took "Arrow up"'s edge. The cursor at the last row and column, the
    terminal tapped (the box has focus: the phone's keyboard path), the box
    then made as tall as any font could make it: every key's edges are the
    key's own."""
    page = _phone(kb, w)
    _open_from_list(page, "worker-api")
    _tab(page, "shell")
    _wait_live(page, 1)
    page.wait_for_timeout(1500)
    _type_line(page, "clear; printf '\\033[999;999H'; sleep 60")
    page.wait_for_timeout(1200)
    page.locator("#term .xterm-screen").tap()
    # At the cursor once xterm has drawn it there: the last row and column.
    at_end = "(a => a.b > a.sb - 40 && a.l > a.sr - 40)((" + HELPER + ")())"
    try:
        page.wait_for_function("() => " + at_end, timeout=8000)
    except _pw.TimeoutError:
        pass  # the assert below says where it is
    at = page.evaluate(HELPER)
    assert at["focused"], "a tap on the terminal gives xterm's text box focus"
    assert at["b"] > at["sb"] - 40 and at["l"] > at["sr"] - 40, at
    assert page.evaluate(KEY_EDGES) == []
    # Any font's cell: from the cursor down past the keys row, and wider.
    page.evaluate(
        """() => { const ta = document.querySelector('#term .xterm-helper-textarea');
          const r = ta.getBoundingClientRect(), k = document.querySelector('#keys').getBoundingClientRect();
          ta.style.height = (k.bottom - r.top + 20) + 'px';
          ta.style.width = (k.width) + 'px'; ta.style.left = (parseFloat(ta.style.left) - k.width / 2) + 'px'; }"""
    )
    assert page.evaluate(KEY_EDGES) == []
    _key(page, "ctrl-c")


# ---- the diff ------------------------------------------------------------------


@pytest.mark.parametrize("w", WIDTHS)
def test_a_diff_moves_between_files_and_never_scrolls_sideways(kb, fleet, w):
    long_line = "wide " * 120
    tracked = _changes(fleet, "worker-api", long_line.strip())
    page = _phone(kb, w)
    _open_from_list(page, "worker-api")
    _wait_live(page, 1)
    _tab(page, "diff")
    expect(page.locator("#diff-head")).to_contain_text("1 of 2", timeout=10_000)
    _wait_live(page, 0)  # the terminal is not on screen: no socket
    assert Path(tracked).name in page.locator("#diff-name").inner_text()
    expect(page.locator("#diff-body .dl.add").first).to_be_visible()
    expect(page.locator("#diff-body .dl.del").first).to_be_visible()
    _no_sideways(page, "file 1")

    page.locator("#diff-next").click()
    expect(page.locator("#diff-head")).to_contain_text("2 of 2")
    expect(page.locator("#diff-name")).to_have_text("zz_long_line.txt")
    line = page.locator("#diff-body .dl.add").first
    expect(line).to_be_visible()
    assert line.bounding_box()["height"] > 60, "the long line wraps"
    _no_sideways(page, "file 2")
    expect(page.locator("#diff-next")).to_be_disabled()

    bad, _n = _short(page, "diff %d" % w)
    # The files sheet: every file, and a tap opens it.
    page.locator("#diff-file").click()
    rows = page.locator("#diff-files .df-row")
    expect(rows).to_have_count(2)
    page.wait_for_timeout(400)
    more, n = _short(
        page, "files sheet %d" % w, only="#diff-sheet :is(button, [role=button])"
    )
    assert n >= 4, "the files sheet shows %d controls" % n
    bad += more
    rows.first.click()
    expect(page.locator("#diff-sheet")).to_be_hidden()
    expect(page.locator("#diff-head")).to_contain_text("1 of 2")
    assert not bad, "\n".join(bad[:20])

    # Back to the terminal: it attaches again.
    _tab(page, "agent")
    _wait_live(page, 1)
    page.go_back()
    expect(page.locator('.v1-row[data-title="worker-api"]')).to_be_visible(timeout=8000)
    _wait_live(page, 0)


# ---- from a card, and back to it -------------------------------------------------


def test_a_terminal_opened_from_a_card_comes_back_to_that_card(kb, fleet):
    page = _phone(kb, 390)
    cards = page.request.get(fleet.base_url + "/api/decisions").json()["cards"]
    card = next(c for c in cards if (c.get("session") or {}).get("title") == "flaky-ci")
    # The card's link, as a notification opens it: Home steps aside for it.
    page.evaluate(
        "(id) => { location.hash = '#card=' + encodeURIComponent(id); }", card["id"]
    )
    top = page.locator("#v1-stack .v1s-card").first
    expect(top).to_have_attribute("data-card", card["id"], timeout=10_000)
    page.get_by_role("button", name="More for flaky-ci").click()
    page.get_by_role("button", name=re.compile("^Open session")).click()
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=10_000)
    expect(page.locator("#v1-stack")).to_be_hidden()
    _wait_live(page, 1)
    page.go_back()
    expect(page.locator("#v1-stack")).to_be_visible(timeout=8000)
    expect(page.locator("#v1-stack .v1s-card").first).to_have_attribute(
        "data-card", card["id"]
    )
    _wait_live(page, 0)


# ---- memory and battery ------------------------------------------------------------


def test_a_terminal_off_screen_holds_no_socket(kb):
    page = _phone(kb, 390)
    _open_from_list(page, "worker-api")
    _wait_live(page, 1)
    # Reader: the conversation, not the terminal.
    _tab(page, "chat")
    _wait_live(page, 0)
    _tab(page, "agent")
    _wait_live(page, 1)
    # The page in the background, then in front again.
    page.evaluate(
        "Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});"
        "document.dispatchEvent(new Event('visibilitychange'))"
    )
    _wait_live(page, 0)
    page.evaluate(
        "Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});"
        "document.dispatchEvent(new Event('visibilitychange'))"
    )
    _wait_live(page, 1)
    _wait_text(page, r"\S")  # drawn again from the pane


# ---- a session's link ------------------------------------------------------------


def test_a_session_link_opens_its_terminal_not_home_over_it(kb, fleet):
    """/m?s=<title> (a notification's tap): the session's terminal, live, and
    Home's first read does not cover it."""
    page = _phone(kb, 390)
    page.goto(fleet.base_url + "/m?s=worker-api")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    page.wait_for_timeout(3000)  # Home's first read is in
    expect(page.locator(".hth").first).to_be_hidden()
    assert _screen(page) == "session"
    _wait_live(page, 1)
    page.locator('#tabs .tab[data-tab="diff"]').click()  # nothing over the session
    expect(page.locator("#diff-wrap")).to_be_visible()


# --------------------------------------------------------------------------- #
# A press is never lost to a redraw (mobile-press.js)
# --------------------------------------------------------------------------- #

RENAMED = "renamed by the poll"


def _ios_rule(page):
    """From now on, iOS's rule: a tap's click is dropped when nodes were
    added or removed between the finger going down and coming up. Put on
    just before the press a journey measures, so getting there is not."""
    page.evaluate(WEBKIT_TAP)


def _poll_renames(page, other):
    """Route the sessions list so that, once ``on``, ``other`` comes back with
    a new name: the next poll has something to draw."""
    import json as _json

    state = {"on": False}

    def _list(route):
        resp = route.fetch()
        body = resp.json()
        if state["on"] and isinstance(body, list):
            for i in body:
                if i.get("title") == other:
                    i["name"] = RENAMED
        route.fulfill(response=resp, body=_json.dumps(body))

    page.route(re.compile(r".*/api/instances(\?.*)?$"), _list)
    return state


def _press_through_a_poll(page, target, state):
    """Finger down on ``target``; a poll with a change lands; finger up."""
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    _ios_rule(page)
    box = target.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    state["on"] = True
    with page.expect_response(re.compile(r".*/api/instances(\?.*)?$")):
        # What the page does when it comes back to the front: poll now.
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(300)
    page.mouse.up()


def _renamed_count(page) -> int:
    return page.evaluate(
        "(w) => [...document.querySelectorAll('.v1-row, #session-list *')]"
        ".filter(e => (e.textContent || '').includes(w)).length",
        RENAMED,
    )


def test_a_row_pressed_while_a_poll_redraws_the_list_still_opens(kb, fleet):
    """The sessions list is drawn again by every poll that changed something.
    A tap on a row while that poll lands must still open the row: the list
    waits for the press, and is drawn right after it."""
    page = _phone(kb, 390)
    state = _poll_renames(page, "flaky-ci")
    page.locator(".hth-back").first.click()
    row = page.locator('.v1-row[data-title="worker-api"]')
    expect(row).to_be_visible(timeout=10_000)
    page.wait_for_timeout(500)
    _press_through_a_poll(page, row, state)
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=10_000)
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten the tap"
    assert _screen(page) == "session"
    # The redraw held during the press came right after it.
    page.wait_for_function(
        "(w) => [...document.querySelectorAll('.v1-row, #session-list *')]"
        ".some(e => (e.textContent || '').includes(w))",
        arg=RENAMED,
        timeout=5_000,
    )


def test_a_file_pressed_in_files_while_a_poll_lands_still_opens(kb, fleet):
    """On the Files sheet, a poll that changed something (a session renamed)
    redraws the lists and the header behind it. A tap on a file while it
    lands must still show that file."""
    _changes(fleet, "worker-api", "x" * 300)
    page = _phone(kb, 390)
    state = _poll_renames(page, "flaky-ci")
    page.goto(fleet.base_url + "/m?s=worker-api")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "diff")
    expect(page.locator("#diff-stat")).to_contain_text("1 of 2", timeout=15_000)
    page.locator("#diff-file").click()
    rows = page.locator("#diff-files .df-row")
    expect(rows).to_have_count(2)
    page.wait_for_timeout(500)
    _press_through_a_poll(page, rows.nth(1), state)
    expect(page.locator("#diff-stat")).to_contain_text("2 of 2", timeout=5_000)
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten the tap"
    expect(page.locator("#diff-sheet")).to_be_hidden()
    page.wait_for_function(
        "(w) => [...document.querySelectorAll('#session-list *')]"
        ".some(e => (e.textContent || '').includes(w))",
        arg=RENAMED,
        timeout=5_000,
    )


def test_ctrl_c_pressed_while_output_streams_still_stops_it(kb, fleet):
    """Live output redraws the terminal many times a second; ^C is pressed
    exactly then. Output that comes during the press waits for it, so the
    tap lands and the command stops."""
    page = _phone(kb, 390)
    # A shell no other journey types into.
    page.goto(fleet.base_url + "/m?s=flaky-ci")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "shell")
    _wait_live(page, 1)
    page.wait_for_timeout(1500)
    _type_line(
        page, "for i in $(seq 1 600); do echo tick-$i; sleep 0.02; done; echo loop-done"
    )
    _wait_text(page, r"tick-2\d")
    key = page.locator('#keys .key[data-key="ctrl-c"]')
    key.scroll_into_view_if_needed()
    _ios_rule(page)
    box = key.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(200)  # output keeps coming while the finger is down
    page.mouse.up()
    page.wait_for_timeout(2500)
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten the tap"
    # Output lines, not the typed command (which names both).
    lines = [ln.strip() for ln in _term_text(page).splitlines()]
    assert "tick-600" not in lines and "loop-done" not in lines, lines[-12:]


def test_no_key_tap_is_lost_while_output_streams_on_a_slow_phone(kb, fleet):
    """xterm parses output that came just before the finger went down in
    timed chunks, and on a slow phone that runs into the press: the screen
    scrolls, and each scroll redraws every row through the selection layer,
    past the row drawing the press holds. iOS then eats the tap (one in 50
    on a slow runner; 15 in 15 at 6x CPU here). Every press on the keys row
    here lands, and the output held meanwhile is drawn after it."""
    page = _phone(kb, 390)
    page.goto(fleet.base_url + "/m?s=flaky-ci")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "shell")
    _wait_live(page, 1)
    page.wait_for_timeout(1500)
    _type_line(
        page,
        "for i in $(seq 1 20000); do echo tock-$i; sleep 0.005; done; echo tock-end",
    )
    _wait_text(page, r"tock-\d")
    key = page.locator('#keys .key[data-key="esc"]')
    key.scroll_into_view_if_needed()
    _ios_rule(page)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
    try:
        box = key.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        for _ in range(12):
            page.mouse.down()
            page.wait_for_timeout(200)
            page.mouse.up()
            page.wait_for_timeout(400)
    finally:
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten a tap"
    # What came during the presses is drawn after them.
    before = re.findall(r"tock-(\d+)", _term_text(page))
    page.wait_for_timeout(1500)
    after = re.findall(r"tock-(\d+)", _term_text(page))
    assert after and before and int(after[-1]) > int(before[-1]), (
        before[-3:],
        after[-3:],
    )
    _key(page, "ctrl-c")


def _term_rows(page) -> int:
    return page.evaluate("document.querySelectorAll('#term .xterm-rows > div').length")


def _settled_rows(page) -> int:
    """The terminal's rows once its fit has landed: the same count for a
    whole second (on a loaded machine the first fit comes late, and the
    count read before it is not the screen's)."""
    deadline = time.time() + 15
    n, since = _term_rows(page), time.time()
    while time.time() < deadline:
        page.wait_for_timeout(100)
        now = _term_rows(page)
        if now != n:
            n, since = now, time.time()
        elif time.time() - since >= 1.0:
            return n
    raise AssertionError("the terminal's rows never settled")


def test_a_key_pressed_as_the_keyboard_opens_is_not_lost(kb, fleet):
    """The keyboard opening or closing while a finger is on the keys row
    resizes the page under the press. xterm then measures its letters again
    and rewrites its sizes, and fitting the new height adds or removes rows:
    iOS ate 20 taps in 20. Now all of that waits for the press, and the
    terminal takes its new size as the finger comes up."""
    page = _phone(kb, 390)
    page.goto(fleet.base_url + "/m?s=flaky-ci")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "shell")
    _wait_live(page, 1)
    page.wait_for_timeout(1500)
    tall_rows = _settled_rows(page)
    key = page.locator('#keys .key[data-key="esc"]')
    key.scroll_into_view_if_needed()
    _ios_rule(page)
    vp = page.viewport_size
    tall, short = vp["height"], vp["height"] - 300
    try:
        for i in range(10):
            box = key.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            page.wait_for_timeout(30)
            page.set_viewport_size(
                {"width": vp["width"], "height": short if i % 2 == 0 else tall}
            )
            page.wait_for_timeout(150)
            page.mouse.up()
            if i == 0:
                # The fit held during the press came right after it.
                page.wait_for_function(
                    "(n) => document.querySelectorAll('#term .xterm-rows > div').length < n",
                    arg=tall_rows,
                    timeout=5_000,
                )
            page.wait_for_timeout(300)
    finally:
        page.set_viewport_size({"width": vp["width"], "height": tall})
    assert page.evaluate("window.__dropped") == 0, "iOS would have eaten a tap"
    page.wait_for_function(
        "(n) => document.querySelectorAll('#term .xterm-rows > div').length === n",
        arg=tall_rows,
        timeout=5_000,
    )
    _key(page, "ctrl-c")  # bash keeps the last Esc as a prefix


# --------------------------------------------------------------------------- #
# The whole file, from the diff
# --------------------------------------------------------------------------- #

NEEDLE_AT, LONG_AT, NOTE_LINES = 90, 60, 120


def _notes(fleet, title):
    """A new 120-line file in ``title``'s worktree: line 60 far wider than a
    phone, line 90 holding the one word a person looks for."""
    import json
    import urllib.request

    with urllib.request.urlopen(fleet.base_url + "/api/instances") as r:
        rows = json.loads(r.read())
    folder = next(i["folder"] for i in rows if i["title"] == title)
    lines = ["note line %d" % n for n in range(1, NOTE_LINES + 1)]
    lines[LONG_AT - 1] = "wide " + "-".join(["word"] * 120)
    lines[NEEDLE_AT - 1] = "the haystack hides one needle here"
    (Path(folder) / "zz_notes.md").write_text("\n".join(lines) + "\n")


def _at_line(page):
    return page.evaluate(
        "() => { const e = document.querySelector('#file-body .fl.is-at');"
        " return e ? {n: +e.dataset.n, h: e.getBoundingClientRect().height, t: e.textContent} : null; }"
    )


@pytest.mark.parametrize("w", WIDTHS)
def test_the_whole_file_opens_from_the_diff_finds_and_back_returns(kb, fleet, w):
    """From a diff file, one tap reads the whole file: find a word, go to a
    line, long lines wrapped (nothing scrolls sideways), every control
    44 x 44. One Back (the phone's, or the view's own ‹) lands on the same
    diff file ("k of n", not the first)."""
    _changes(fleet, "flaky-ci", "y" * 300)
    _notes(fleet, "flaky-ci")
    page = _phone(kb, w)
    page.goto(fleet.base_url + "/m?s=flaky-ci")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "diff")
    stat = page.locator("#diff-stat")
    expect(stat).to_contain_text(re.compile(r"^1 of \d+"), timeout=15_000)
    for _ in range(12):  # › to the notes file, wherever it sits in the list
        if page.locator("#diff-name").inner_text() == "zz_notes.md":
            break
        page.locator("#diff-next").click()
    expect(page.locator("#diff-name")).to_have_text("zz_notes.md")
    where = re.match(r"\d+ of \d+", stat.inner_text()).group(0)
    assert not where.startswith("1 of"), where

    # One tap: the row at the top of the diff file.
    page.locator("#diff-body .df-open").click()
    view = page.locator("#file-view")
    expect(view).to_be_visible(timeout=10_000)
    expect(page.locator("#file-name")).to_contain_text("zz_notes.md")
    expect(page.locator("#file-body .fl").first).to_be_visible(timeout=10_000)
    expect(page.locator("#diff-head")).to_be_hidden()
    assert _live(page) == 0, "the file view holds no terminal socket"

    # Find a word: the line it is on is marked and in view.
    page.locator("#file-find").fill("needle")
    page.locator("#file-find").press("Enter")
    expect(page.locator("#file-count")).to_have_text("1 of 1")
    at = _at_line(page)
    assert at and at["n"] == NEEDLE_AT and "needle" in at["t"], at
    expect(page.locator("#file-body .fl.is-at")).to_be_in_viewport()

    # Go to a line: the wide one wraps under its number.
    page.locator("#file-goto").fill(str(LONG_AT))
    page.locator("#file-goto").press("Enter")
    at = _at_line(page)
    assert at and at["n"] == LONG_AT and at["h"] > 60, at
    got = page.evaluate(
        "() => ({page: document.scrollingElement.scrollWidth, win: innerWidth,"
        " body: document.getElementById('file-body').scrollWidth,"
        " box: document.getElementById('file-body').clientWidth})"
    )
    assert got["page"] <= got["win"] and got["body"] <= got["box"] + 1, got

    bad, n = _short(page, "file %d" % w)
    assert n >= 5, "only %d controls measured" % n
    assert not bad, "\n".join(bad[:20])

    # One Back: the same diff file.
    page.go_back()
    expect(view).to_be_hidden(timeout=5_000)
    expect(stat).to_contain_text(where)
    expect(page.locator("#diff-name")).to_have_text("zz_notes.md")
    assert _screen(page) == "session"

    # The view's own ‹ does the same; the phone's Back then leaves the session.
    page.locator("#diff-body .df-open").click()
    expect(view).to_be_visible(timeout=10_000)
    page.locator("#file-back").click()
    expect(view).to_be_hidden()
    expect(stat).to_contain_text(where)
    page.go_back()
    page.wait_for_function(
        "document.getElementById('app').dataset.screen === 'home'", timeout=5_000
    )


def test_the_terminal_fits_its_box_when_the_asking_line_comes_and_goes(kb, fleet):
    """What sits above the terminal changes its box without a window resize:
    the rows follow, both ways (xterm kept 30 rows in a 17-row box for
    seconds, the prompt below the fold). No card sits there any more; off the
    agent's terminal (here the Shell tab) an ask is one line, "Asking in
    Terminal", which comes and goes with the ask."""
    import json as _json

    page = _phone(kb, 390)
    hide = {"on": True}

    def decisions(route):
        if not hide["on"]:
            return route.continue_()
        resp = route.fetch()
        body = resp.json()
        body["cards"] = [
            c
            for c in body.get("cards") or []
            if ((c.get("session") or {}).get("title") or "") != "billing-export"
        ]
        route.fulfill(response=resp, body=_json.dumps(body))

    page.route("**/api/decisions*", decisions)
    page.goto(fleet.base_url + "/m?s=billing-export")
    # /m?s= is a push's link: its answer sheet opens by design; Later.
    sheet = page.locator("#asking-sheet")
    try:
        expect(sheet).to_be_visible(timeout=5_000)
        sheet.click(position={"x": 4, "y": 4})
        expect(sheet).to_be_hidden(timeout=10_000)
    except AssertionError:
        pass
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    _tab(page, "shell")
    _wait_live(page, 1)
    line = page.locator("#wk-session .wk-asking")
    expect(line).to_be_hidden()
    assert page.locator("#wk-session .wk-card").count() == 0
    tall = _settled_rows(page)
    rows = "document.querySelectorAll('#term .xterm-rows > div').length"
    # Its ask comes (the next read of the list has it): the line, no card.
    hide["on"] = False
    page.evaluate("() => window.MindFlockWork.tick(true)")
    expect(line).to_be_visible(timeout=10_000)
    assert page.locator("#wk-session .wk-card").count() == 0
    page.wait_for_function("(n) => %s < n" % rows, arg=tall, timeout=1_500)
    page.wait_for_function(FITS, timeout=1_500)
    # And goes: the rows fill the box again (compared with the box, not with
    # the count before: that one may be read before the first fit landed).
    hide["on"] = True
    page.evaluate("() => window.MindFlockWork.tick(true)")
    expect(line).to_be_hidden(timeout=10_000)
    page.wait_for_function("(n) => %s > n" % rows, arg=0, timeout=1_500)
    page.wait_for_function(FITS, timeout=1_500)


#: The terminal's rows are the fit for its box as it is now: the rows xterm's
#: fit addon works out (its parent's height, less the terminal's own
#: padding, over a row's height), so none waits below the fold.
FITS = """() => { const x = document.querySelector('#term .xterm');
  const rs = document.querySelectorAll('#term .xterm-rows > div');
  if (!x || !rs.length) return false;
  const h = rs[0].getBoundingClientRect().height; if (!h) return false;
  const xs = getComputedStyle(x);
  const avail = parseInt(getComputedStyle(x.parentElement).height, 10)
    - parseInt(xs.paddingTop, 10) - parseInt(xs.paddingBottom, 10);
  return rs.length === Math.max(1, Math.floor(avail / h)); }"""
