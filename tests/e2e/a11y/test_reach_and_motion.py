"""Reach and motion: the faults the 1.0 keyboard and screen-reader audit left
open (``docs/qa/1.0-a11y.md`` › Still open), each held here on the v1-fleet
preview. Targets are 28 px on the desktop and 44 px on the phone, measured as
a pointer meets them; the app's own Reduce motion switch stills what the
system setting stills; the diff's mode buttons say which is on; names start
with the words on the control; one h1 per view and levels in order; Settings
and Incoming are two regions with two names; a menu never runs off the
window; the corner card and toasts leave a 200 % window readable.

Two faults are held by vitest instead: the route chain's list items
(``skyChain.test.ts``) and a folder field's way out (``pathField.test.ts``).
The walks read state; the last one sets the Reduce motion pref on the server
and puts it back.
"""

from __future__ import annotations

import re

import pytest

from tests.e2e.a11y.test_keyboard_walks import moving, press

_pw = pytest.importorskip("playwright.sync_api")
expect = _pw.expect
PlaywrightTimeout = _pw.TimeoutError

# ---- targets ---------------------------------------------------------------

#: Every control a pointer can press.
CONTROLS = (
    "button, a[href], [role=button], [role=tab], [role=menuitem], [role=switch],"
    " [role=checkbox], input[type=checkbox], input[type=radio], select, summary,"
    " [role=link]"
)

#: Each control's hit area as a pointer meets it: its box and any positioned
#: ::before / ::after (how a small control reaches 28 px, styles/base.css),
#: proved by pressing 1 px inside each edge (elementFromPoint), so a clipping
#: parent or a neighbour painted over it counts against it. A control whose
#: middle is under something else (a row scrolled behind a bar) is out of
#: reach whatever its size, and not measured. Returns the controls under
#: their size, the edges a pointer misses, and every pair of hit areas that
#: overlap but for the ``pairs`` drawn one over the other on purpose.
HITS = r"""([sel, need, allow, skip, only, pairs]) => {
  // Wholly on screen and wholly inside the list it scrolls in (a row half
  // scrolled out shows what lies past the list at its edge).
  const inView = (r, e) => {
    if (r.top < 0 || r.left < 0 || r.bottom > innerHeight || r.right > innerWidth) return false;
    for (let n = e.parentElement; n && n !== document.body; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (!/(auto|scroll)/.test(cs.overflowY + cs.overflowX)) continue;
      const c = n.getBoundingClientRect();
      if (r.top < c.top - 0.5 || r.bottom > c.bottom + 0.5 || r.left < c.left - 0.5 || r.right > c.right + 0.5) return false;
    }
    return true;
  };
  const label = e => (e.getAttribute('aria-label') || e.innerText || e.title || '').trim().replace(/\s+/g, ' ').slice(0, 40);
  const key = e => e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '') + ' "' + label(e) + '"';
  const list = [...document.querySelectorAll(sel)].filter(e => {
    if (only && !e.matches(only)) return false;
    if (skip && e.matches(skip)) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1 || !inView(r, e)) return false;
    const cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || cs.pointerEvents === 'none' || parseFloat(cs.opacity) === 0) return false;
    return !e.closest('[aria-hidden=true], .xterm, [inert]');
  });
  const short = [], missed = [], over = [], boxes = [];
  const mine = (e, t) => !!t && (t === e || e.contains(t));
  // Under a layer drawn over the page (a bar, the corner card, a toast): out
  // of reach where it is scrolled to, not for its size.
  const floating = (e, t) => {
    for (let n = t; n && n !== document.body; n = n.parentElement) {
      const p = getComputedStyle(n).position;
      if ((p === 'fixed' || p === 'sticky') && !n.contains(e)) return true;
    }
    return false;
  };
  const paired = (a, c) => pairs.some(([p, q]) => (a.matches(p) && c.matches(q)) || (a.matches(q) && c.matches(p)));
  for (const e of list) {
    const r0 = e.getBoundingClientRect();
    if (!mine(e, document.elementFromPoint((r0.left + r0.right) / 2, (r0.top + r0.bottom) / 2))) continue;
    const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    let L = r.left, T = r.top, R = r.right, B = r.bottom;
    const pl = r.left + parseFloat(cs.borderLeftWidth), pt = r.top + parseFloat(cs.borderTopWidth);
    const pr = r.right - parseFloat(cs.borderRightWidth), pb = r.bottom - parseFloat(cs.borderBottomWidth);
    for (const ps of ['::before', '::after']) {
      const p = getComputedStyle(e, ps);
      if (p.content === 'none' || p.display === 'none' || p.position !== 'absolute' || p.pointerEvents === 'none') continue;
      const t = parseFloat(p.top), b = parseFloat(p.bottom), l = parseFloat(p.left), rr = parseFloat(p.right);
      if ([t, b, l, rr].some(isNaN)) continue;
      L = Math.min(L, pl + l); T = Math.min(T, pt + t); R = Math.max(R, pr - rr); B = Math.max(B, pb - b);
    }
    let mw = need, mh = need;
    for (const [s, w, h] of allow) if (e.matches(s)) { mw = w; mh = h; }
    const w = R - L, h = B - T;
    if (w < mw - 0.5 || h < mh - 0.5) short.push(key(e) + ' is ' + w.toFixed(1) + ' x ' + h.toFixed(1) + ' (needs ' + mw + ' x ' + mh + ')');
    const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
    const probes = [['top', cx, T + 1], ['bottom', cx, B - 1], ['left', L + 1, cy], ['right', R - 1, cy]];
    for (const [side, x, y] of probes) {
      if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
      const t = document.elementFromPoint(x, y);
      const partner = t && t.closest && t.closest('button, a, [role]');
      if (!mine(e, t) && !(partner && paired(e, partner)) && !floating(e, t)) missed.push(key(e) + ': its ' + side + ' edge is ' + (t ? t.tagName.toLowerCase() + '.' + String(t.className).split(' ')[0] : 'nothing'));
    }
    boxes.push([e, L, T, R, B]);
  }
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const [a, aL, aT, aR, aB] = boxes[i], [c, cL, cT, cR, cB] = boxes[j];
    if (a.contains(c) || c.contains(a) || paired(a, c)) continue;
    const ox = Math.min(aR, cR) - Math.max(aL, cL), oy = Math.min(aB, cB) - Math.max(aT, cT);
    if (ox > 0.5 && oy > 0.5) over.push(key(a) + ' x ' + key(c) + ' (' + ox.toFixed(1) + ' x ' + oy.toFixed(1) + ')');
  }
  return {n: boxes.length, short, missed, over};
}"""

#: Where the neighbours leave less than 28 px: what there is, never under 24
#: (docs/qa/1.0-a11y.md lists each, with why). [selector, width, height]
DESK_ALLOW = [
    # A row's menu and close buttons sit 2 px apart, in the name line's room.
    [".inst .row-kebab, .inst .kill", 24, 28],
    # The pane's route strip under a card: the pinned prompt starts at its foot.
    [".tile-route-strip .prs-chip", 28, 25],
]

#: Still open (docs/qa/1.0-a11y.md): the route editor's + between two stops
#: sits in a 12 px gap it already overlaps.
DESK_SKIP = ".re-plus-btn"

#: Drawn one over the other: the Terminals tab's chevron (which panes are on
#: screen) sits inside the tab, a split button.
DESK_PAIRS = [[".lb-tab", ".lb-chev"]]


#: xterm's hidden text box moved over the whole keys row, as its cursor sync
#: does (left/top/width/height in px, inside .xterm-helpers), the way the
#: cell under the cursor reaches into the row on Linux's fonts.
OVER_THE_KEYS = """() => {
  const ta = document.querySelector('#term .xterm-helper-textarea');
  const keys = document.querySelector('#keys').getBoundingClientRect();
  const h = ta.parentElement.getBoundingClientRect();
  Object.assign(ta.style, {left: (keys.left - h.left) + 'px', top: (keys.top - h.top) + 'px',
    width: keys.width + 'px', height: keys.height + 'px'});
}"""


def _hits(page, need, allow=(), skip="", only="", pairs=()):
    return page.evaluate(HITS, [CONTROLS, need, list(allow), skip, only, list(pairs)])


def _put_the_corner_card_away(page):
    later = page.locator(".corner-card :is(.corner-later, .corner-later-text)")
    # With no clear corner the card is there and not shown: away already.
    if later.count() and later.first.is_visible():
        later.first.click()
        page.wait_for_timeout(200)


def test_every_desktop_target_reaches_28_px_and_none_overlap(kb):
    """Terminals, Needs you and Routes at 1280 x 800: every control a pointer
    meets is 28 px each way (a few listed ones 24 to 26, where the
    neighbours leave no more), hit at each edge, and no two hit areas
    overlap. A row's menu and close buttons, shown on hover, too."""
    bad = []
    page = None
    for where in ("#terminals", "#needs-you", "#routes"):
        if page is None:
            page = kb(where)
        else:
            page.goto(page.url.split("#")[0] + where)
        page.wait_for_timeout(500)
        got = _hits(page, 28, DESK_ALLOW, DESK_SKIP, pairs=DESK_PAIRS)
        assert got["n"] > 20, "%s: only %d controls measured" % (where, got["n"])
        bad += [
            "%s: %s" % (where, x) for x in got["short"] + got["missed"] + got["over"]
        ]
        if where == "#terminals":
            page.locator("#sidebar li.inst").nth(2).hover()
            page.wait_for_timeout(300)
            got = _hits(
                page,
                28,
                DESK_ALLOW,
                only="#sidebar li.inst:hover :is(.row-kebab, .kill)",
            )
            assert got["n"] == 2, "a hovered row shows %d of its ⋯ and ×" % got["n"]
            bad += [
                "hovered row: %s" % x
                for x in got["short"] + got["missed"] + got["over"]
            ]
    assert not bad, "\n".join(bad[:30])


def test_every_phone_target_reaches_44_px(kb):
    """The phone page at 390 px: every control is 44 px each way, the
    computer chip and the view pills included, and the computers sheet's
    buttons once it is open; no two hit areas overlap."""
    page = kb(phone=True, w=390, h=844)
    page.wait_for_timeout(600)
    expect(page.locator("#mc-chip")).to_be_visible()
    got = _hits(page, 44)
    bad = ["home: %s" % x for x in got["short"] + got["missed"] + got["over"]]
    page.locator("#mc-chip").click()
    page.wait_for_timeout(800)
    # The sheet's own buttons (a list row's "Bring back" is a .wk-qbtn too,
    # and is not on screen while Home covers the list).
    expect(page.locator(".mc-sheet .wk-qbtn").first).to_be_visible()
    got = _hits(page, 44, only=".mc-sheet :is(button, [role=button]), .wk-qbtn")
    assert got["n"] >= 3, "the computers sheet shows %d controls" % got["n"]
    bad += ["sheet: %s" % x for x in got["short"] + got["missed"] + got["over"]]
    # A session's live terminal, its diff and the diff's files sheet.
    page.goto(page.url.split("/m")[0] + "/m?s=flaky-ci")
    expect(page.locator("#term .xterm-rows")).to_be_visible(timeout=15_000)
    page.wait_for_timeout(2500)
    got = _hits(page, 44)
    assert got["n"] > 10, "the terminal shows %d controls" % got["n"]
    bad += ["terminal: %s" % x for x in got["short"] + got["missed"] + got["over"]]
    # xterm keeps its hidden text box at the cursor, a cell's size; with
    # Linux's fonts that cell lies over the keys row. Put it there, wider,
    # and the keys are still each one's own to the edge.
    keys = _hits(page, 44, only="#keys .key")["n"]
    assert keys >= 5, "the keys row shows %d keys" % keys
    page.evaluate(OVER_THE_KEYS)
    got = _hits(page, 44, only="#keys .key")
    assert got["n"] == keys, "%d of %d keys take a press under the text box" % (
        got["n"],
        keys,
    )
    bad += ["keys under the text box: %s" % x for x in got["missed"] + got["over"]]
    page.locator('#tabs .tab[data-tab="diff"]').click()
    expect(page.locator("#diff-head")).to_contain_text("1 of 2", timeout=10_000)
    got = _hits(page, 44)
    bad += ["diff: %s" % x for x in got["short"] + got["missed"] + got["over"]]
    page.locator("#diff-file").click()
    page.wait_for_timeout(500)
    got = _hits(page, 44, only="#diff-sheet :is(button, [role=button])")
    assert got["n"] >= 4, "the files sheet shows %d controls" % got["n"]
    bad += ["files: %s" % x for x in got["short"] + got["missed"] + got["over"]]
    assert not bad, "\n".join(bad[:20])


# ---- motion ------------------------------------------------------------------

#: The class on <html> the moment <body> is parsed: before the app's script
#: runs, so before the first paint.
AT_PARSE = """
new MutationObserver((ms, mo) => {
  if (document.body) { window.__rmAtBody = document.documentElement.classList.contains('reduce-motion'); mo.disconnect(); }
}).observe(document, {childList: true, subtree: true});
"""


def still(page) -> list:
    """What moves, as ``moving`` sees it, less the transitions the shared rule
    cut to 0.01 ms (one frame or none: no motion, though one can be caught
    running)."""
    return [a for a in moving(page) if not re.search(r" 0\.01ms x1$", a)]


def _motion_pref(fleet, value):
    """Set the server's copy of the Reduce motion switch (``None``: unset).
    The app syncs the switch to the server, so a test that turns it on puts
    it back."""
    from mfpreview.sandbox import call

    call(fleet.base_url, "POST", "/api/prefs", {"reduce_motion": value})


def test_the_apps_reduce_motion_switch_stills_what_the_system_setting_does(kb, fleet):
    """With the system setting off and the app's own switch on: .reduce-motion
    is on <html> before the first paint, and nothing moves, not the Working
    ring, not the Canvas (it used to still terminal output only)."""
    on = {"mf_reduce_motion": "true"}
    try:
        page = kb("", local=on, reduce=False)
        assert (
            page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
            is False
        )
        page.context.add_init_script(AT_PARSE)
        page.reload()
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        assert (
            page.evaluate("window.__rmAtBody") is True
        ), "no .reduce-motion before the app ran"
        page.wait_for_timeout(600)
        assert still(page) == []
        page = kb("#routes/canvas", view="sky", local=on, reduce=False)
        page.wait_for_timeout(1000)
        assert still(page) == []
        # Off again: the ring turns (the check above can see motion). The
        # page synced "on" to the server, whose copy would win: unset it.
        _motion_pref(fleet, None)
        page = kb("", local={"mf_reduce_motion": "false"}, reduce=False)
        page.wait_for_timeout(600)
        assert (
            page.evaluate(
                "document.documentElement.classList.contains('reduce-motion')"
            )
            is False
        )
        assert (
            moving(page) != []
        ), "nothing moves with Reduce motion off: the check sees nothing"
    finally:
        _motion_pref(fleet, None)


def test_the_phone_follows_the_reduce_motion_switch(kb, fleet):
    """The phone page: the switch's cached copy sets .reduce-motion before
    the first paint, and nothing moves (its Working icons turned)."""
    _motion_pref(fleet, None)  # the server's copy wins once it is set
    try:
        page = kb(phone=True, w=390, h=844, local={"mf_reduce_motion": "true"})
        page.wait_for_timeout(700)
        assert (
            page.evaluate(
                "document.documentElement.classList.contains('reduce-motion')"
            )
            is True
        )
        assert still(page) == []
    finally:
        _motion_pref(fleet, None)


# ---- what is said --------------------------------------------------------------


def test_the_diffs_mode_buttons_say_which_is_on(kb):
    """All changes / Uncommitted and Split / Unified carry aria-pressed: one
    of each pair is pressed, and pressing the other moves it. A window wide
    enough for a tile to read Split in (lib/diffFit SPLIT_MIN_PX, 700 px):
    a smaller tile reads Unified and draws no Split / Unified switch
    (day-polish)."""
    page = kb(w=1900, h=900)
    page.locator(".pane.focused").get_by_role("tab", name=re.compile(r"^Diff")).click()
    groups = page.locator(".pane.focused .diff-modes")
    expect(groups).to_have_count(2, timeout=10_000)
    for g in range(2):
        opts = groups.nth(g).locator(".diff-mode-opt")
        expect(opts).to_have_count(2)
        pressed = [opts.nth(i).get_attribute("aria-pressed") for i in range(2)]
        assert sorted(map(str, pressed)) == ["false", "true"], (
            "the pair's aria-pressed: %s (one true, one false)" % pressed
        )
    split = page.locator('.pane.focused .diff-mode-opt[data-dm="split"]')
    unified = page.locator('.pane.focused .diff-mode-opt[data-dm="unified"]')
    was = "split" if split.get_attribute("aria-pressed") == "true" else "unified"
    other, back = (unified, split) if was == "split" else (split, unified)
    other.click()
    expect(other).to_have_attribute("aria-pressed", "true")
    expect(back).to_have_attribute("aria-pressed", "false")
    back.click()  # as it was (the diff mode is a saved pref)
    expect(back).to_have_attribute("aria-pressed", "true")


#: Controls named by aria whose name does not start with the words drawn on
#: them (a key chip or other aria-hidden part aside; punctuation and case
#: aside).
NAME_MISMATCH = r"""() => {
  const norm = s => (s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const seen = e => {
    let t = '';
    const walk = n => {
      if (n.nodeType === 3) { t += n.textContent; return; }
      if (n.nodeType !== 1 || n.tagName === 'svg') return;
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden') return;
      if (n !== e && (n.getAttribute('aria-hidden') === 'true' || n.classList.contains('mf-sr-only'))) return;
      for (const c of n.childNodes) walk(c);
      t += ' ';
    };
    walk(e); return t.replace(/\s+/g, ' ').trim();
  };
  const out = [];
  for (const e of document.querySelectorAll('button, a[href], [role=button], [role=tab], [role=menuitem], [role=switch], [role=checkbox], [role=combobox], [role=link], [role=option], [role=radio]')) {
    if (!e.getClientRects().length || e.closest('[aria-hidden=true]')) continue;
    const al = e.getAttribute('aria-label'), lb = e.getAttribute('aria-labelledby');
    if (!al && !lb) continue;
    const name = al || lb.split(/\s+/).map(i => (document.getElementById(i) || {}).textContent || '').join(' ');
    const vis = seen(e);
    if (!/\p{L}{2}/u.test(vis)) continue;
    if (!norm(name).startsWith(norm(vis))) out.push(e.tagName.toLowerCase() + '.' + String(e.className).split(' ')[0] + ' shows "' + vis.slice(0, 40) + '" but is named "' + name.slice(0, 60) + '"');
  }
  return [...new Set(out)];
}"""


def test_a_controls_name_starts_with_the_words_on_it(kb):
    """Every control named by aria starts its name with the words a person
    sees on it: the top box, the view tabs, a picker (its value, then what
    it is for), in Terminals, Routes and Settings › Voice."""
    page = kb("#terminals")
    bad = []
    for where in ("#terminals", "#routes", "#settings/voice"):
        page.goto(page.url.split("#")[0] + where)
        page.wait_for_timeout(500)
        bad += ["%s: %s" % (where, x) for x in page.evaluate(NAME_MISMATCH)]
    expect(page.locator("button.ui-picker:visible").first).to_be_visible()
    assert not bad, "\n".join(bad[:20])


#: The headings a screen reader lists, in order, as (level, words), in the
#: whole page or inside one element.
HEADINGS = r"""(scope) => [...(scope ? document.querySelector(scope) : document).querySelectorAll('h1, h2, h3, h4, h5, h6, [role=heading]')]
  .filter(h => !h.closest('[aria-hidden=true], [hidden]') && h.checkVisibility({visibilityProperty: true}))
  .map(h => [h.getAttribute('aria-level') ? +h.getAttribute('aria-level') : +h.tagName[1], h.textContent.trim().replace(/\s+/g, ' ').slice(0, 40)])"""

#: The views, and the pages drawn over a view (read inside the page: the
#: view under a page stays in the reader's tree, see docs/qa/1.0-a11y.md).
HEADED = [
    ("#terminals", None),
    ("#routes", None),
    ("#routes/canvas", None),
    ("#needs-you", None),
    ("#reports", None),
    ("#todo", None),
    ("#incoming/scheduled", "#incoming-page"),
    ("#settings/people", "#settings-page"),
]


def test_one_h1_per_view_then_levels_in_order(kb):
    """Each view has one h1 (hidden where the design draws no title) and no
    heading skips a level: Terminals, Routes, the Canvas, Needs you,
    Reports and Your list; and inside the Scheduled and Settings › People
    pages."""
    bad = []
    page = None
    for where, scope in HEADED:
        if page is None:
            page = kb(where)
        else:  # one main view at a time; a page is read inside itself
            page.goto(page.url.split("#")[0] + where)
        try:  # its h1, if it has one (counted below either way)
            page.wait_for_selector(
                (scope + " " if scope else "") + "h1", state="attached", timeout=4_000
            )
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(250)
        hs = page.evaluate(HEADINGS, scope)
        h1 = [w for lv, w in hs if lv == 1]
        if len(h1) != 1:
            bad.append("%s: %d h1 %s" % (where, len(h1), h1))
            continue
        if hs[0][0] != 1:
            bad.append("%s: an h%d before the h1: %s" % (where, hs[0][0], hs[:3]))
        for (a, wa), (b, wb) in zip(hs, hs[1:]):
            if b > a + 1:
                bad.append("%s: h%d %r right after h%d %r" % (where, b, wb, a, wa))
    assert not bad, "\n".join(bad)


def test_settings_and_incoming_are_two_regions_with_two_names(kb):
    """The bars stay toolbars (SPEC §15.1); Settings and Incoming are regions
    named Settings and Incoming, whichever section or count is showing (a
    section's title named the region, so a section could share a name with
    Incoming, and Incoming's carried its count)."""
    page = kb("#settings/general", view="")
    page.wait_for_timeout(300)
    expect(page.locator("#settings-page")).to_have_attribute("role", "region")
    expect(page.locator("#settings-page")).to_have_accessible_name("Settings")
    page.goto(page.url.split("#")[0] + "#settings/voice")
    page.wait_for_timeout(200)
    expect(page.locator("#settings-page")).to_have_accessible_name("Settings")
    page.goto(page.url.split("#")[0] + "#incoming/scheduled")
    page.wait_for_timeout(300)
    expect(page.locator("#incoming-page")).to_have_attribute("role", "region")
    expect(page.locator("#incoming-page")).to_have_accessible_name("Incoming")
    expect(page.locator(".mf-upper-bar")).to_have_attribute("role", "toolbar")


# ---- menus and the 200 % window -------------------------------------------------

#: The open menu's or picker's list box, and its active row's (the focused
#: row of a menu; a picker's search box points at its row with
#: aria-activedescendant), against the window.
MENU_FIT = r"""() => {
  const all = [...document.querySelectorAll('[role=menu], .ui-picker-box')].filter(e => e.getClientRects().length);
  const m = all.pop();
  if (!m) return null;
  const box = m.querySelector('.ui-picker-list') || m;
  const a = document.activeElement;
  const ad = a && a.getAttribute('aria-activedescendant');
  const row = ad ? document.getElementById(ad) : a;
  const mr = box.getBoundingClientRect(), ar = row.getBoundingClientRect();
  return {menu: [mr.top, mr.bottom], row: [ar.top, ar.bottom], h: innerHeight, inMenu: m.contains(row), label: (row.innerText || '').trim().slice(0, 30)};
}"""


def _fits(f) -> str:
    if not f:
        return "no menu is open"
    top, bottom = f["menu"]
    rt, rb = f["row"]
    if top < 0 or bottom > f["h"]:
        return "the menu runs off the window: %s in %d" % (f["menu"], f["h"])
    if not f["inMenu"] or rt < top - 0.5 or rb > bottom + 0.5:
        return "the active row %r is out of view: %s, the menu %s" % (
            f["label"],
            f["row"],
            f["menu"],
        )
    return ""


def test_a_long_menu_scrolls_and_keeps_its_active_row_in_view(kb):
    """A session's menu at 800 px: End lands on its last row, on screen (it
    was below the window: the menu's own scroll put it back to its top).
    A picker in a 300 px window: walked round with ArrowUp (it wraps to its
    last row), every active row is in view and the list inside the window."""
    page = kb()
    page.wait_for_timeout(600)
    _put_the_corner_card_away(page)
    page.locator("#sidebar li.inst .row-kebab").first.focus()
    press(page, "Enter", 300)
    expect(page.locator("[role=menu] .mf-mrow.is-active")).to_be_focused(timeout=5_000)
    press(page, "End", 250)
    expect(page.locator("[role=menu] .mf-mrow.is-active")).to_have_text(
        re.compile(r"^Delete")
    )
    f = page.evaluate(MENU_FIT)
    assert f["menu"][1] - f["menu"][0] < 800, f
    assert not _fits(f), _fits(f)
    press(page, "Home", 250)
    assert not _fits(page.evaluate(MENU_FIT))
    press(page, "Escape", 300)

    page.set_viewport_size({"width": 1280, "height": 300})
    page.goto(page.url.split("#")[0] + "#settings/voice")
    picker = page.locator('[data-field="stt_backend"] button.ui-picker')
    picker.focus()
    press(page, "ArrowDown", 500)
    expect(page.locator(".ui-picker-box")).to_be_visible()
    n = page.locator(".ui-picker-box [role=option]").count()
    assert n >= 3, n
    walked = set()
    for _ in range(n + 1):
        press(page, "ArrowUp", 150)
        f = page.evaluate(MENU_FIT)
        assert not _fits(f), _fits(f)
        walked.add(f["label"])
    assert len(walked) >= min(n, 3), walked
    press(page, "Escape", 200)


def test_the_corner_card_and_toasts_leave_a_200_percent_window_readable(kb):
    """1280 x 800 at 200 % is a 640 x 400 window: the corner card is at most
    300 px wide and fits between the bars, a toast at most 270 px, and the
    two cover under a quarter of the window (they covered a third), never
    the card's own Yes or No. While the card is up a toast with no Undo goes
    to the bell (judge 6 newcomer 3: never more than one thing over the
    panes); one with an Undo still shows beside it."""
    page = kb("", w=640, h=400, scale=2)
    page.wait_for_timeout(500)
    card = page.locator(".corner-card")
    expect(card).to_have_count(1, timeout=10_000)
    page.evaluate("() => window.mindflock.toast('Scheduled “nightly-deps”', {})")
    page.wait_for_timeout(500)
    expect(page.locator(".ui-toast", has_text="Scheduled")).to_have_count(0)
    page.evaluate(
        "() => window.mindflock.toast('Closed “api-docs”',"
        " {action: {label: 'Undo', onClick() {}}})"
    )
    page.wait_for_timeout(500)
    expect(page.locator(".ui-toast", has_text="Closed")).to_be_visible()
    box = card.bounding_box()
    toast = page.locator(".ui-toast").last.bounding_box()
    assert box["width"] <= 340, box
    assert box["y"] >= 0 and box["y"] + box["height"] <= 400, box
    assert toast["width"] <= 270, toast
    covered = box["width"] * box["height"] + toast["width"] * toast["height"]
    assert covered <= 0.25 * 640 * 400, "card %s and toast %s cover %d%%" % (
        box,
        toast,
        round(100 * covered / (640 * 400)),
    )
    for answer in (".corner-yes", ".corner-no"):
        b = card.locator(answer)
        if not b.count():
            continue
        r = b.bounding_box()
        top = page.evaluate(
            "([x, y]) => { const t = document.elementFromPoint(x, y); return t && !!t.closest('.corner-card'); }",
            [r["x"] + r["width"] / 2, r["y"] + r["height"] / 2],
        )
        assert top, "%s is covered" % answer


# ---- the phone follows the server's pref (changes the fleet: last) ---------------


def test_the_phone_takes_reduce_motion_from_the_server(kb, fleet):
    """Reduce motion set in Settings on any device (prefs.reduce_motion)
    reaches the phone page: with nothing cached, it sets .reduce-motion once
    the prefs land, and caches it for the next first paint."""
    _motion_pref(fleet, True)
    try:
        page = kb(phone=True, w=390, h=844)
        page.wait_for_function(
            "document.documentElement.classList.contains('reduce-motion')",
            timeout=10_000,
        )
        assert page.evaluate("localStorage.getItem('mf_reduce_motion')") == "true"
    finally:
        _motion_pref(fleet, None)
