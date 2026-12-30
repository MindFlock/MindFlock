"""Keys a session row advertises, and the ways between pages (wave 1.21).

F2 right after a click on a session row renamed nothing and typed "OQ" into
the agent: the click hands the keyboard to the row's terminal, and the
terminal sent F2 on as an escape code (judge 3, daily finding 2). The Menu
key pasted the clipboard into the agent the same way. Now the terminal gives
both back to the row while a row is the last thing clicked; a click INTO the
terminal makes F2 the agent's again.

Runs first in the package, before anything else changes the fleet: it renames
nothing (the edit is left with Escape) and clears what it typed (Ctrl+U).
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: A finished session no other round-8 test answers, ships or types into.
QUIET = "csv-export"
#: xterm's escape code for F2.
F2_SEQ = "\x1bOQ"


def _sent_frames(page) -> list:
    """Every text frame the page sends on any socket, from now on. The page
    loads again, so no socket is older than the listener: a session already
    on screen had its terminal's socket open before this, and what was typed
    into it was never seen here."""
    sent: list = []

    def on_ws(ws):
        ws.on(
            "framesent",
            lambda payload: sent.append(payload if isinstance(payload, str) else ""),
        )

    page.on("websocket", on_ws)
    page.reload()
    return sent


def _typed(frame: str) -> bool:
    """Whether a frame is a key or a paste for the agent: plain text, a
    bracketed paste, or Shift+F10's escape code; not a JSON control message
    nor the terminal's answer to a query."""
    if not frame or frame.startswith("{"):
        return False
    if frame.startswith(("\x1b[?", "\x1b[>", "\x1b]")):
        return "\x1b[200~" in frame
    return True


def _keyboard_in_terminal(page) -> bool:
    return page.evaluate(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))"
    )


def _row(page, title: str):
    return page.locator("li.inst[data-title='%s']" % title)


def _click_row(page, title: str) -> None:
    row = _row(page, title)
    expect(row).to_be_visible(timeout=15_000)
    row.scroll_into_view_if_needed()
    row.locator(".inst-row .meta").first.click()
    page.wait_for_function(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))",
        timeout=10_000,
    )


def test_f2_after_a_click_on_a_row_renames_it_and_types_nothing(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    _click_row(page, QUIET)
    page.wait_for_timeout(300)
    page.keyboard.press("F2")
    edit = _row(page, QUIET).locator("input.title-edit")
    expect(edit).to_be_visible(timeout=5_000)
    expect(edit).to_be_focused()
    assert not any(F2_SEQ in f for f in sent), "F2 reached the agent"
    # Escape leaves the name as it was and gives the keyboard back to the
    # terminal, where it was before F2.
    page.keyboard.press("Escape")
    expect(edit).to_have_count(0)
    page.wait_for_function(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))",
        timeout=5_000,
    )
    # Typing still reaches the agent after all that (that is what the click
    # is for): one letter goes out, then Ctrl+U clears the stub's prompt.
    before = len(sent)
    page.keyboard.type("q")
    # At once, or when this terminal's first connection is up: letters typed
    # before that wait for it (lib/heldKeys), they are never lost.
    for _ in range(15):
        page.wait_for_timeout(200)
        if any("q" in f for f in sent[before:]):
            break
    assert any("q" in f for f in sent[before:]), sent[before:]
    page.keyboard.press("Control+u")


#: Every terminal socket opens 1.5 s late, as on a slow link.
SLOW_TERMINALS = """
(() => {
  const Real = window.WebSocket;
  window.WebSocket = class extends EventTarget {
    static CONNECTING = 0; static OPEN = 1; static CLOSING = 2; static CLOSED = 3;
    constructor(url, p) {
      if (!String(url).includes("/terminal")) return new Real(url, p);
      super();
      this.binaryType = "arraybuffer";
      setTimeout(() => {
        const w = (this.w = new Real(url, p));
        w.binaryType = this.binaryType;
        for (const k of ["open", "message", "close", "error"])
          w.addEventListener(k, (e) => this["on" + k] && this["on" + k](e));
      }, 1500);
    }
    get readyState() { return this.w ? this.w.readyState : 0; }
    send(d) { this.w.send(d); }
    close(...a) { if (this.w) this.w.close(...a); }
  };
})();
"""


def test_letters_typed_before_the_terminal_is_connected_arrive(fleet, surface):
    """A click on a session and typing at once: the letters wait for the
    terminal's first connection (lib/heldKeys) and arrive in order."""
    page = surface("desk", "")
    page.add_init_script(SLOW_TERMINALS)
    sent = _sent_frames(page)
    _click_row(page, QUIET)
    page.keyboard.type("held")
    assert not [f for f in sent if _typed(f)], "typed before it was connected"
    for _ in range(40):
        page.wait_for_timeout(200)
        if any(_typed(f) for f in sent):
            break
    assert [f for f in sent if _typed(f)][:1] == ["held"], sent
    page.keyboard.press("Control+u")


def test_the_menu_key_after_a_click_on_a_row_opens_its_menu(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    for key in ("ContextMenu", "Shift+F10"):
        _click_row(page, QUIET)
        before = len(sent)
        page.keyboard.press(key)
        menu = page.locator("[role=menu]").first
        expect(menu).to_be_visible(timeout=5_000)
        page.wait_for_timeout(300)
        # Nothing was pasted or typed into the agent (the terminal's own
        # replies to its attach, ESC [ ? / ESC [ > / ESC ], are not keys).
        assert not [f for f in sent[before:] if _typed(f)], (key, sent[before:])
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)


def test_f2_in_a_terminal_clicked_into_is_the_agents(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    _click_row(page, QUIET)
    pane = page.locator("section.pane[data-title='%s'] .xterm" % QUIET).first
    expect(pane).to_be_visible(timeout=10_000)
    pane.click()
    assert _keyboard_in_terminal(page)
    page.keyboard.press("F2")
    page.wait_for_timeout(400)
    expect(_row(page, QUIET).locator("input.title-edit")).to_have_count(0)
    assert any(F2_SEQ in f for f in sent), "the terminal did not get its F2"
    page.keyboard.press("Control+u")


# --------------------------------------------------------------------------
# Every way to every page, from every other page (judge 3, daily finding 3:
# Reports' tab did nothing from Incoming, a page drawn over the view).
# Update 3: Projects took Reports' tab; Reports is Projects' Numbers tab.

#: The six pages, and the hash each one's address starts with.
PAGES = {
    "terminals": "#terminals",
    "routes": "#routes",
    "needs-you": "#needs-you",
    "projects": "#projects",
    "incoming": "#incoming",
    "settings": "#settings",
}

#: The bars' door to each page.
TABS = {
    "terminals": "#view-terminals-btn",
    "routes": "#view-routes-btn",
    "needs-you": "#todo-btn",
    "projects": "#view-projects-btn",
    "incoming": "#intake-btn",
    "settings": "#settings-btn",
}

#: The keys (Settings › Keyboard's defaults); Terminals and Projects have no
#: key of their own.
KEYS = {
    "routes": "Alt+r",
    "needs-you": "Alt+j",
    "incoming": "Alt+i",
    "settings": "ControlOrMeta+Comma",
}

#: The top box: what is typed, and the row picked.
TOP_BOX = {
    "terminals": ("terminals", "Go to Terminals"),
    "routes": ("go to routes", "Go to Routes"),
    "needs-you": ("needs you", "Needs you — everything waiting on you"),
    "projects": ("projects", "Projects"),
    "incoming": ("incoming", "Incoming…"),
    "settings": ("open settings", "Open Settings"),
}

_SHOWN = """() => {
  const vis = (sel) => { const el = document.querySelector(sel);
    return !!(el && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'); };
  const h = location.hash || '';
  let drawn = '';
  if (vis('#incoming-title')) drawn = 'incoming';
  else if (vis('#settings-page')) drawn = 'settings';
  else if (vis('#projects-page')) drawn = 'projects';
  else if (vis('#reports-page')) drawn = 'reports';
  else if (vis('#decisions-view')) drawn = 'needs-you';
  else if (h.startsWith('#routes') && !h.startsWith('#routes/canvas')) drawn = 'routes';
  else if (h.startsWith('#terminals')) drawn = 'terminals';
  return {drawn, hash: h};
}"""


def _on(page, name: str) -> bool:
    got = page.evaluate(_SHOWN)
    return got["drawn"] == name and got["hash"].startswith(PAGES[name])


def _wait_on(page, name: str, timeout_ms: int = 4_000) -> dict:
    """Wait until ``name`` is the page drawn and the address says so; the
    last look when it never is."""
    end = page.evaluate("Date.now()") + timeout_ms
    while True:
        got = page.evaluate(_SHOWN)
        if got["drawn"] == name and got["hash"].startswith(PAGES[name]):
            return {}
        if page.evaluate("Date.now()") > end:
            return got
        page.wait_for_timeout(100)


def _go_by_link(page, name: str) -> None:
    """A link to the page (an in-app href, or one pasted): its address."""
    page.evaluate("(h) => { location.hash = h; }", PAGES[name])


def _to_source(page, name: str) -> None:
    # Off any element, so a key is not a text field's.
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    _go_by_link(page, name)
    assert not _wait_on(page, name, 8_000), "could not land on %s" % name
    page.wait_for_timeout(250)


def _press(page, key: str) -> None:
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press(key)


def _top_box(page, target: str) -> None:
    typed, label = TOP_BOX[target]
    page.get_by_role("button", name="Tell your agents anything").first.click()
    box = page.locator("#palette-input")
    expect(box).to_be_visible(timeout=5_000)
    box.fill(typed)
    row = page.locator("#palette .tbx-row").filter(
        has=page.locator(".tbx-label", has_text=label)
    )
    expect(row.first).to_be_visible(timeout=5_000)
    row.first.click()


#: The pages drawn over the view: opening one adds a history entry, so Back
#: closes it and shows the page under it. A switch between the views
#: themselves replaces the address (one entry for the app's views, pinned in
#: frontend routesPage.test.ts and shellRound4.test.ts), so Back is checked
#: from these two only.
OVER = ("incoming", "settings")


def _matrix(page, door, targets, base: str) -> list:
    """Each page × each other page through ``door`` (and Back, from a page
    over the view). The misses, as lines of a table."""
    misses = []
    for src in PAGES:
        for dst in targets:
            if dst == src:
                continue
            if not page.url.startswith(base):
                misses.append(
                    "%s → %s: the step before left the app (%s)" % (src, dst, page.url)
                )
                page.goto(base + "/")
                expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
            _to_source(page, src)
            try:
                door(page, dst)
            except Exception as exc:  # noqa: BLE001 — a door that is not there
                misses.append(
                    "%s → %s: the door failed (%s)" % (src, dst, str(exc)[:120])
                )
                page.keyboard.press("Escape")
                continue
            got = _wait_on(page, dst)
            if got:
                misses.append(
                    "%s → %s: stayed on %s (%s)" % (src, dst, got["drawn"], got["hash"])
                )
                continue
            if dst in OVER and src not in OVER:
                page.go_back()
                got = _wait_on(page, src)
                if got:
                    misses.append(
                        "%s → %s, Back: on %s (%s)"
                        % (src, dst, got["drawn"], got["hash"])
                    )
    return misses


def test_every_page_by_the_bars_from_every_page(fleet, surface):
    page = surface("desk", "")
    misses = _matrix(
        page,
        lambda p, dst: p.locator(TABS[dst]).first.click(),
        list(PAGES),
        fleet.base_url,
    )
    assert not misses, "\n".join(misses)


def test_every_page_by_its_key_from_every_page(fleet, surface):
    page = surface("desk", "")
    misses = _matrix(
        page, lambda p, dst: _press(p, KEYS[dst]), list(KEYS), fleet.base_url
    )
    assert not misses, "\n".join(misses)


def test_every_page_by_the_top_box_from_every_page(fleet, surface):
    page = surface("desk", "")
    misses = _matrix(page, _top_box, list(PAGES), fleet.base_url)
    assert not misses, "\n".join(misses)


def test_every_page_by_a_link_from_every_page(fleet, surface):
    page = surface("desk", "")
    misses = _matrix(page, _go_by_link, list(PAGES), fleet.base_url)
    assert not misses, "\n".join(misses)


# --------------------------------------------------------------------------
# The sidebar holds still under the pointer, and a moment after it leaves
# (judge 3, daily finding 9: rows moved between seeing one and clicking it).
# The change is made in the page's own copy of the session list (the poll's
# answer is edited on its way in), so the shared fleet is never touched.

#: The last row of the list (a working session with no card), and a session
#: that arrives while the pointer is on the list, in the page's copy of the
#: list only: working too, and waiting longer, so its place is above it.
LAST = "api-auth"
ARRIVES = "zz-arrives"


def _rail(page) -> list:
    """The sessions, top to bottom (Home's row, always first, is no session)."""
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('#instance-list li.inst[data-title]:not(.home-row)'))"
        ".map((li) => li.getAttribute('data-title'))"
    )


def _tops(page) -> list:
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('#instance-list li.inst[data-title]:not(.home-row)'))"
        ".map((li) => Math.round(li.getBoundingClientRect().top))"
    )


# The room Home's row takes, the room its place takes, and its words' height,
# with the given line height (what differs between the computers' fonts).
HOME_ROOM = """(line) => {
  const row = document.querySelector('#instance-list li.home-row');
  const room = (el) => {
    const c = getComputedStyle(el);
    return el.getBoundingClientRect().height + parseFloat(c.marginTop) + parseFloat(c.marginBottom);
  };
  const place = document.createElement('li');
  place.className = 'home-row-wait';
  row.after(place);
  const meta = row.querySelector('.meta');
  for (const el of meta.children) el.style.lineHeight = line;
  const got = [room(row), room(place), meta.getBoundingClientRect().height];
  place.remove();
  for (const el of meta.children) el.style.lineHeight = '';
  return got;
}"""


def test_the_sidebar_holds_still_under_the_pointer_and_a_moment_after(fleet, surface):
    import copy
    import json as _json
    import time as _time

    page = surface("desk", "")
    arrive = {"on": False}

    def edit(route):
        resp = route.fetch()
        body = resp.text()
        if arrive["on"]:
            rows = _json.loads(body)
            last = next((r for r in rows if r.get("title") == LAST), None)
            if last is not None:
                new = copy.deepcopy(last)
                new.update(
                    title=ARRIVES,
                    since=1.0,
                    activity_since=1.0,
                    created_at=_time.time(),
                )
                rows.append(new)
            body = _json.dumps(rows)
        route.fulfill(response=resp, body=body)

    page.route("**/api/instances", edit)
    expect(
        page.locator("#instance-list li.inst[data-title='%s']" % LAST)
    ).to_be_visible(timeout=15_000)
    page.wait_for_timeout(1_000)
    before = _rail(page)
    tops = _tops(page)
    assert before and before[-1] == LAST, before
    # The pointer rests on the list; a session arrives meanwhile.
    page.locator("#instance-list li.inst").first.hover()
    arrive["on"] = True
    expect(
        page.locator("#instance-list li.inst[data-title='%s']" % ARRIVES)
    ).to_have_count(1, timeout=10_000)
    page.wait_for_timeout(1_500)
    held = _rail(page)
    # Nothing moved: the new row waits at the end.
    assert held == before + [ARRIVES], held
    # …and Home's row, drawn a moment after the page, pushed none down.
    expect(page.locator("#instance-list li.home-row")).to_be_visible(timeout=10_000)
    assert _tops(page)[: len(tops)] == tops, "the rows moved under the pointer"
    # On any computer's font: the row takes its place's room and no more.
    for line in ("normal", "1.2", "1.5"):
        room, place, words = page.evaluate(HOME_ROOM, line)
        assert room == place, (line, room, place)
        assert words <= room, (line, words, room)
    # The pointer leaves: still so for a moment…
    page.mouse.move(900, 450)
    page.wait_for_timeout(600)
    assert _rail(page) == held, "the rows moved the moment the pointer left"
    # …then the new row takes its place, above the one it waited longer than.
    page.wait_for_timeout(2_500)
    after = _rail(page)
    assert after.index(ARRIVES) < after.index(LAST), after
    page.unroute("**/api/instances")


# --------------------------------------------------------------------------
# A terminal scrolled back (judge 3, newcomer finding 7): the wheel put the
# pane in tmux's scroll-back mode, typing went nowhere, and nothing said why.
# Now the pane says "Scrolled back · Back to live", and typing goes back to
# live and reaches the agent, first letter included.


def _tmux(fleet, *args: str) -> str:
    import subprocess

    out = subprocess.run(
        ["tmux", "-S", str(fleet.tmux_socket), *args],
        capture_output=True,
        text=True,
        timeout=10,
    )
    return out.stdout


def _tmux_name(fleet, title: str) -> str:
    names = _tmux(fleet, "list-sessions", "-F", "#{session_name}").split()
    hits = [n for n in names if n.endswith(title)]
    assert hits, "no tmux session for %s in %s" % (title, names)
    return min(hits, key=len)


def _scrolled_back(fleet, name: str) -> bool:
    return (
        _tmux(
            fleet, "display-message", "-p", "-t", "=%s:" % name, "#{pane_in_mode}"
        ).strip()
        == "1"
    )


def _scroll_back(page, fleet, name: str, pane) -> None:
    box = pane.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(20):
        page.mouse.wheel(0, -300)
        page.wait_for_timeout(150)
        if _scrolled_back(fleet, name):
            return
    raise AssertionError("the wheel never scrolled the pane back")


def test_a_terminal_scrolled_back_says_so_and_typing_goes_back_to_live(fleet, surface):
    import time as _time

    page = surface("desk", "")
    name = _tmux_name(fleet, QUIET)
    _click_row(page, QUIET)
    section = page.locator("section.pane[data-title='%s']" % QUIET).first
    term = section.locator(".xterm").first
    expect(term).to_be_visible(timeout=10_000)
    _tmux(fleet, "send-keys", "-t", "=%s:" % name, "-X", "cancel")
    chip = section.locator(".scrolled-back")
    expect(chip).to_have_count(0)

    # Back to live, by its button.
    _scroll_back(page, fleet, name, term)
    expect(chip).to_be_visible(timeout=5_000)
    expect(chip).to_contain_text("Scrolled back")
    chip.get_by_role("button", name="Back to live").click()
    deadline = _time.time() + 5
    while _scrolled_back(fleet, name) and _time.time() < deadline:
        page.wait_for_timeout(100)
    assert not _scrolled_back(fleet, name), "Back to live left the pane scrolled back"
    expect(chip).to_have_count(0, timeout=5_000)

    # Back to live, by typing: every letter reaches the agent.
    _scroll_back(page, fleet, name, term)
    expect(chip).to_be_visible(timeout=5_000)
    term.click()
    page.keyboard.type("xylophone")
    deadline = _time.time() + 8
    shown = ""
    while _time.time() < deadline:
        shown = _tmux(fleet, "capture-pane", "-p", "-t", "=%s:" % name)
        if "xylophone" in shown:
            break
        page.wait_for_timeout(200)
    page.keyboard.press("Control+u")
    assert not _scrolled_back(fleet, name), "typing left the pane scrolled back"
    assert "xylophone" in shown, (
        "the typed word did not reach the agent whole:\n" + shown[-400:]
    )
    expect(chip).to_have_count(0, timeout=5_000)


# --------------------------------------------------------------------------
# Canvas Fit (judge 3, daily): at the legible floor ("16 routes, 13 shown"),
# the next row was drawn cut in half at the bottom edge, under the Map.

_CUT = """() => {
  const vp = document.querySelector('.sky-viewport').getBoundingClientRect();
  const slots = Array.from(document.querySelectorAll('.sky-line-slot'));
  const drawn = slots.filter((s) => !s.hasAttribute('data-cut'));
  const out = drawn.filter((s) => {
    const r = s.firstElementChild ? s.firstElementChild.getBoundingClientRect() : s.getBoundingClientRect();
    return r.width > 0 && (r.top < vp.top - 1 || r.bottom > vp.bottom + 1 || r.left < vp.left - 1 || r.right > vp.right + 1);
  }).map((s) => s.getAttribute('data-slot'));
  const map = document.querySelector('.sky-minimap');
  const m = map ? map.getBoundingClientRect() : null;
  const under = !m || !m.width ? [] : drawn.filter((s) => {
    const r = (s.firstElementChild || s).getBoundingClientRect();
    return r.left < m.right && r.right > m.left && r.top < m.bottom && r.bottom > m.top;
  }).map((s) => s.getAttribute('data-slot'));
  const note = document.querySelector('.sky-fit-short');
  return {total: slots.length, cut: slots.length - drawn.length, out, under, note: note ? note.textContent : ''};
}"""


def test_canvas_fit_leaves_no_route_cut_at_the_edge_or_under_the_map(fleet, surface):
    import re

    page = surface("desk", "#routes/canvas")
    expect(page.locator(".sky-line-slot").first).to_be_visible(timeout=15_000)
    # Every route, as the judge had it.
    page.locator(".sky-modes").get_by_text("All", exact=True).first.click()
    page.wait_for_function(
        "() => document.querySelectorAll('.sky-line-slot').length > 8", timeout=10_000
    )
    page.get_by_role("button", name="Fit all routes").click()
    page.wait_for_timeout(1_500)
    seen = page.evaluate(_CUT)
    assert seen["total"] > 0, seen
    assert not seen["out"], "routes drawn cut at the canvas's edge: %s" % seen
    assert not seen["under"], "routes drawn under the Map: %s" % seen
    m = re.search(r"(\d+) routes, (\d+) shown", seen["note"])
    if m:
        # What is not drawn is what the note leaves out.
        assert seen["cut"] == int(m.group(1)) - int(m.group(2)), seen
    # A pan draws every route again.
    box = page.locator(".sky-viewport").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, 200)
    page.wait_for_timeout(600)
    assert page.evaluate(_CUT)["cut"] == 0


# --------------------------------------------------------------------------
# A route you made (judge 3, newcomer finding 9): New route › Blank landed
# last of 23 under "Other routes" and said "Works. Never asks you unless it
# fails." Now it comes first, above the built-in ones (folded under
# "Ready-made (N)" once you have a route of your own: the owner, 29 Dec,
# "the routes page looks busy"), and says what it does. The route is
# deleted again at the end.


def test_a_route_you_made_comes_under_your_routes_and_a_blank_one_says_so(
    fleet, surface
):
    page = surface("desk", "#routes")
    expect(page.locator("nav.re-list")).to_be_visible(timeout=15_000)
    # Every saved route, from the server: the list shows the built-in routes
    # open while the person has none of their own, and folds them under
    # Ready-made once they have one.
    before = {p["id"] for p in fleet.get("/api/flights/plans").get("plans") or []}
    page.locator("nav.re-list").get_by_role("button", name="New route").click()
    page.get_by_role("menuitem", name="Blank").click()
    made = page.locator("nav.re-list .re-item")
    after = set(before)
    deadline = time.monotonic() + 10
    while after == before and time.monotonic() < deadline:
        page.wait_for_timeout(250)
        after = {p["id"] for p in fleet.get("/api/flights/plans").get("plans") or []}
    new = sorted(after - before)
    assert len(new) == 1, (new, sorted(after))
    rid = new[0]
    expect(made.and_(page.locator("[data-route='%s']" % rid))).to_have_count(
        1, timeout=5_000
    )
    # With a route of their own (and it picked), the built-in ones fold.
    expect(page.locator("nav.re-list .re-list-more")).to_have_count(1)
    try:
        order = page.evaluate(
            """() => Array.from(document.querySelectorAll('nav.re-list > .re-list-more, nav.re-list > .re-item'))
              .map((el) => el.classList.contains('re-list-more') ? '#Ready-made' : el.getAttribute('data-route'))"""
        )
        assert "#Ready-made" in order, order
        assert order.index(rid) < order.index("#Ready-made"), order
        page.locator("nav.re-list .re-item[data-route='%s']" % rid).click()
        expect(
            page.get_by_text("The agent works; nothing else happens.").first
        ).to_be_visible(timeout=5_000)
    finally:
        page.request.delete(fleet.base_url + "/api/flights/plans/" + rid)


#: Two items of one bar drawn over each other: [bar, left's words, right's].
OVERLAPS = r"""
() => {
  const out = [];
  for (const bar of document.querySelectorAll(".mf-bar")) {
    const seen = [...bar.querySelectorAll("button, .mf-bar-text, .mf-selbar-count, b")]
      .filter((e) => !e.parentElement.closest("button"))
      // The Terminals tab's own arrow sits inside the tab.
      .filter((e) => e.getAttribute("aria-label") !== "Panes on screen")
      .map((e) => ({ t: (e.innerText || e.getAttribute("aria-label") || "").trim(), r: e.getBoundingClientRect() }))
      .filter((x) => x.r.width > 0 && x.r.height > 0)
      .sort((a, b) => a.r.left - b.r.left);
    for (let i = 1; i < seen.length; i++)
      if (seen[i].r.left < seen[i - 1].r.right - 1) out.push([bar.dataset.bar, seen[i - 1].t, seen[i].t]);
  }
  return out;
}
"""


def test_no_two_words_of_a_bar_are_drawn_over_each_other(fleet, surface):
    """At 1280 px "Reports" ran into "While you were away", and into "3
    selected": the bar's zones shrank under their words, so the bar never
    knew it was too narrow and folded nothing."""
    page = surface("desk", "")
    expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
    bad = {}
    for state in ("plain", "selected", "needs-you"):
        if state == "selected":
            page.locator("#rail-select").click()
            page.locator("[role=menuitem][aria-label^='All working']").click()
        if state == "needs-you":
            page.keyboard.press("Escape")
            page.evaluate("location.hash = '#needs-you'")
        for width in (1440, 1366, 1280, 1152, 1024, 1280):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(400)
            if state == "plain":
                # Shorter words in a narrow window, never no line.
                expect(page.locator("#away-line #away-line-finished")).to_be_visible()
            got = page.evaluate(OVERLAPS)
            if got:
                bad["%s %d" % (state, width)] = got
    assert not bad, "\n".join("%s: %s" % kv for kv in bad.items())
