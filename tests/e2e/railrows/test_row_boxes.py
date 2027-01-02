"""Nothing on a rail row lies over anything else, at rest or hovered.

The owner's picture: a lead's "workers 3 ⌄" dropped to a line of its own, on
the line that links the lead to its workers, and on hover the ⋯ and ✕ lay
over the counters and the time. This walk measures the box of every piece
drawn on every session row of the ``v1-fleet`` rail (status icon, name,
marks, team chips, the flock count, the time, the route dots, the
⋯ and ✕, line 2's words, links and since-when) and fails when:

* two pieces overlap (more than half a pixel each way);
* a piece sticks out of its row;
* a row is taller than its density's row (two lines, 44 px; compact one
  line, 30 px);
* hovering a row moves, resizes or re-cuts anything that was drawn at rest
  (only the time and the dots may step aside, whole), or changes its
  height;
* picking rows for the selection bar (or letting them go) moves, resizes or
  re-cuts anything on any row, or draws a tick box (rows have none: a
  picked row is highlighted).

At rail widths 220, 260 and 340 px, comfortable and compact, light and
dark, at 100 % and 125 % (Windows' scaling), with the lead's workers open
and folded, a long name, a session whose folder is gone (its Delete word),
another computer's row, a session in a window of its own, the selected
row, a row with keyboard focus, and rows picked for the selection bar.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.timeout(900)

WIDTHS = (220, 260, 340)
DENSITIES = ("comfortable", "compact")
THEMES = ("light", "dark")
SCALES = (1, 1.25)

#: One row's pieces: every drawn leaf (own text, an icon, a button, a box)
#: under `.inst-row`, never the floating hover card or the family lines.
MEASURE = r"""(title) => {
  // Not drawn pieces: the hover card, the family lines, and a cut name's
  // full copy (transparent, under the drawn one: MidName.css .is-cut).
  const SKIP = '.row-card, .nl, .inst-tail, .mid-name.is-cut > .mid-head, .mid-name.is-cut > .mid-tail';
  const HOLDERS = ['row-l1', 'meta', 'row-end', 'row-info', 'row-acts', 'row-l2',
    'team-chips', 'roll-line', 'row-l2-links', 'row-l2-link-wrap'];
  const li = document.querySelector('#sidebar li.inst[data-title="' + CSS.escape(title) + '"]');
  if (!li) return null;
  const row = li.querySelector(':scope > .inst-row');
  const rr = row.getBoundingClientRect();
  const seen = new Map();
  const pieces = [];
  for (const el of row.querySelectorAll('*')) {
    if (el.closest(SKIP)) continue;
    if (HOLDERS.some((c) => el.classList.contains(c))) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility !== 'visible') continue;
    let op = 1;
    for (let a = el; a && a !== li; a = a.parentElement) op *= parseFloat(getComputedStyle(a).opacity);
    if (op < 0.05) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    const piece = own || el.tagName.toLowerCase() === 'svg' ||
      el.matches('button, [role=button], [role=checkbox], .row-dots, .idx');
    if (!piece) continue;
    const up = el.parentElement && el.parentElement !== row ? el.parentElement.classList[0] || el.parentElement.tagName.toLowerCase() : '';
    const name = (up ? up + ' > ' : '') + el.tagName.toLowerCase() + '.' + [...el.classList].join('.');
    const n = (seen.get(name) || 0) + 1;
    seen.set(name, n);
    pieces.push({
      key: name + '#' + n,
      text: own ? el.textContent.trim() : '',
      info: !!el.closest('.row-info'),
      l: r.left - rr.left, t: r.top - rr.top, r: r.right - rr.left, b: r.bottom - rr.top,
      el,
    });
  }
  const over = [];
  for (let i = 0; i < pieces.length; i++) for (let j = i + 1; j < pieces.length; j++) {
    const a = pieces[i], c = pieces[j];
    if (a.el.contains(c.el) || c.el.contains(a.el)) continue;
    const ox = Math.min(a.r, c.r) - Math.max(a.l, c.l), oy = Math.min(a.b, c.b) - Math.max(a.t, c.t);
    if (ox > 0.5 && oy > 0.5) over.push(a.key + (a.text ? ' "' + a.text + '"' : '') + ' x ' +
      c.key + (c.text ? ' "' + c.text + '"' : '') + ' (' + ox.toFixed(1) + ' x ' + oy.toFixed(1) + ')');
  }
  const out = [];
  for (const p of pieces)
    if (p.l < -0.5 || p.r > rr.width + 0.5 || p.t < -0.5 || p.b > rr.height + 0.5)
      out.push(p.key + (p.text ? ' "' + p.text + '"' : '') + ' sticks out of its row');
  return {
    height: rr.height,
    box: { x: rr.left, y: rr.top, width: rr.width, height: rr.height },
    over, out,
    pieces: pieces.map((p) => ({ key: p.key, text: p.text, info: p.info, l: p.l, t: p.t, r: p.r, b: p.b })),
  };
}"""

ROW_H = {"comfortable": 44, "compact": 30}


TITLES = (
    "() => [...document.querySelectorAll('#sidebar li.inst:not(.window-row)')]"
    ".filter((li) => li.querySelector(':scope > .inst-row') && li.offsetParent)"
    ".map((li) => li.dataset.title)"
)


def _titles(page):
    return page.evaluate(TITLES)


def _away(page):
    page.mouse.move(1000, 880)


#: Until the row's CSS transitions have ended → the frames it took (-1: still
#: running after 20). Reduce motion makes every transition 0.01 ms, but a
#: transition still ends on a frame, and headless Chrome draws few (7-12 in
#: 500 ms measured): read straight after the pointer left the row, its ⋯ and
#: ✕ were still fading out at time 0 (opacity 1: "drawn at rest"), and 60 ms
#: into the hover the fade back in had not ticked (opacity 0: "goes on
#: hover") — CI, 220 px folded orchestrator, the fold click having just
#: hovered the row. What a person sees under reduce motion is each end state.
SETTLE = r"""async (title) => {
  const li = document.querySelector('#sidebar li.inst[data-title="' + CSS.escape(title) + '"]');
  const frame = () => new Promise((r) => requestAnimationFrame(() => r()));
  for (let i = 0; i < 20; i++) {
    await frame();
    const moving = li ? li.getAnimations({ subtree: true })
      .filter((a) => a instanceof CSSTransition && a.playState === 'running') : [];
    if (!moving.length) { await frame(); return i; }
  }
  return -1;
}"""


def _settle(page, title):
    return page.evaluate(SETTLE, title)


def _measure(page, title):
    _settle(page, title)
    return page.evaluate(MEASURE, title)


def _texts(measured):
    return {p["key"]: p["text"] for p in (measured or {}).get("pieces", [])}


def _check_row(page, title, density, where):
    """The problems of one row: at rest, then hovered against rest. A row
    whose words changed by themselves meanwhile (its time went from "now" to
    "1 min": the row reads differently at rest too) is measured again."""
    for _ in range(3):
        bad, before = _check_row_once(page, title, density, where)
        if not bad:
            break
        page.wait_for_timeout(60)
        if _texts(_measure(page, title)) == before:
            break
    return bad


def _check_row_once(page, title, density, where):
    """(problems, the row's words at rest): the words are what _check_row
    compares afterwards to see whether the row changed by itself."""
    bad = []
    _away(page)
    rest = _measure(page, title)
    if rest is None:
        return bad, {}
    tag = "%s %s" % (where, title)
    bad += ["%s: %s" % (tag, x) for x in rest["over"] + rest["out"]]
    if rest["height"] > ROW_H[density] + 0.5:
        bad.append(
            "%s: %.1f px high (a %s row is %d)"
            % (tag, rest["height"], density, ROW_H[density])
        )
    # The row's box from the same measure (the viewport's, as the mouse's).
    box = rest["box"]
    if box["width"] < 1 or box["height"] < 1:
        return bad, _texts(rest)
    # Over the name's end: never on a chip or button, so no tooltip or
    # menu opens over the row.
    page.mouse.move(box["x"] + box["width"] * 0.45, box["y"] + 8)
    page.wait_for_timeout(60)
    hov = _measure(page, title)
    bad += ["%s (hovered): %s" % (tag, x) for x in hov["over"] + hov["out"]]
    if abs(hov["height"] - rest["height"]) > 0.5:
        bad.append(
            "%s: %.1f px high hovered, %.1f at rest"
            % (tag, hov["height"], rest["height"])
        )
    now = {p["key"]: p for p in hov["pieces"]}
    for p in rest["pieces"]:
        q = now.get(p["key"])
        if q is None:
            if not p["info"]:
                bad.append("%s: %s goes on hover" % (tag, p["key"]))
            continue
        moved = max(abs(p[k] - q[k]) for k in ("l", "t", "r", "b"))
        if moved > 0.5:
            bad.append(
                "%s: %s%s moves %.1f px on hover"
                % (tag, p["key"], ' "%s"' % p["text"] if p["text"] else "", moved)
            )
        if p["text"] != q["text"]:
            bad.append('%s: "%s" reads "%s" on hover' % (tag, p["text"], q["text"]))
    # No move away here: the next check starts with one, and what follows a
    # walk over the rows moves the mouse itself.
    return bad, _texts(rest)


def _places(page):
    """Every row's pieces, where they are: {title: {key: (l, t, r, b, text)}},
    and the row with keyboard focus under the key None (its ⋯ and ✕ show on
    focus, picking or not)."""
    # One call for the whole rail (a call per row was most of the time).
    focus, measured = page.evaluate(
        "() => { const measure = "
        + MEASURE
        + "; return [document.activeElement?.closest?.('li.inst')?.dataset?.title"
        " || '', (" + TITLES + ")().map((t) => [t, measure(t)])]; }"
    )
    out = {None: focus}
    for t, m in measured:
        if m:
            out[t] = {
                p["key"]: (
                    round(p["l"], 1),
                    round(p["t"], 1),
                    round(p["r"], 1),
                    round(p["b"], 1),
                    p["text"],
                )
                for p in m["pieces"]
            }
    return out


def _same_places(before, after, where):
    """What moved or grew between two _places, on every row but the one with
    keyboard focus. The fleet is live meanwhile: a row whose pieces or words
    changed (its status, an ask, its time going "now" → "1 min", which
    re-cuts its line) is not compared; the rest must not move by half a px.
    At least half the rows must be compared, or it says so."""
    bad = []
    skip = {before.get(None), after.get(None)}
    rows = [t for t in before if t is not None]
    compared = 0
    for t in rows:
        now = after.get(t)
        if now is None:
            bad.append("%s: %s is gone" % (where, t))
            continue
        if t in skip or set(now) != set(before[t]):
            continue
        if any(p[4] != now[k][4] for k, p in before[t].items()):
            continue
        compared += 1
        for k, p in before[t].items():
            q = now[k]
            moved = max(abs(p[i] - q[i]) for i in range(4))
            if moved > 0.5:
                bad.append("%s %s: %s moves %.1f px" % (where, t, k, moved))
    if compared * 2 < len(rows):
        bad.append(
            "%s: only %d of %d rows held still to compare"
            % (where, compared, len(rows))
        )
    return bad


def _check_all(page, density, where):
    bad = []
    for t in _titles(page):
        bad += _check_row(page, t, density, where)
    return bad


def _walk(page, density, where):
    bad = []
    side = page.locator("#sidebar").bounding_box()
    width = int(where.split("px", 1)[0])
    assert side and abs(side["width"] - width) < 2, "%s: the rail is %s px" % (
        where,
        side and side["width"],
    )
    names = _titles(page)
    assert {
        "orchestrator",
        "worker-api",
        "mac-mini::docs-search",
        "theme-toggle",
    } <= set(names), names
    bad += _check_all(page, density, where)
    # The selected row (its terminal on screen) and a row with keyboard
    # focus (the next one, by ↓).
    page.locator("#sidebar li.inst[data-title='release-notes'] .title").click()
    page.wait_for_timeout(150)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(100)
    focused = page.evaluate("() => document.activeElement?.dataset?.title || ''")
    for t in ("release-notes", focused):
        if t:
            bad += _check_row(page, t, density, where + " selected/focus")
    # The lead's workers folded.
    flock = page.locator("#sidebar li.inst[data-title='orchestrator'] .row-flock")
    flock.click()
    page.wait_for_timeout(150)
    bad += _check_row(page, "orchestrator", density, where + " folded")
    flock.click()
    # Picked for the selection bar: no row draws a box, and nothing on any
    # row moves when picking starts, or when it ends.
    # The fleet is live: when the minute turns, every row's time re-cuts its
    # line at once and too few rows are left to compare. That says nothing
    # about picking, so that one answer is asked for again, once.
    got = _pick_round(page, density, where)
    if any("held still" in b for b in got):
        got = _pick_round(page, density, where)
    return bad + got


def _pick_round(page, density, where):
    bad = []
    page.keyboard.press("Escape")
    _away(page)
    page.wait_for_timeout(100)
    rest = _places(page)
    page.locator("#sidebar li.inst[data-title='release-notes'] .title").click(
        modifiers=["ControlOrMeta"]
    )
    page.locator("#sidebar li.inst[data-title='api-docs'] .title").click(
        modifiers=["Shift"]
    )
    page.wait_for_timeout(150)
    picked = page.evaluate(
        "() => document.querySelectorAll('#sidebar li.inst.bulk-picked').length"
    )
    if picked < 2:
        bad.append("%s: Shift+click picked %d rows" % (where, picked))
    boxes = page.evaluate(
        "() => document.querySelectorAll('#sidebar .row-pick, #sidebar [role=checkbox]').length"
    )
    if boxes:
        bad.append("%s: %d tick boxes on the rail while picking" % (where, boxes))
    _away(page)
    page.wait_for_timeout(100)
    bad += _same_places(rest, _places(page), where + " picking starts")
    bad += _check_all(page, density, where + " picking")
    page.keyboard.press("Escape")
    _away(page)
    page.wait_for_timeout(150)
    bad += _same_places(rest, _places(page), where + " picking ends")
    return bad


def test_no_row_piece_overlaps_moves_or_grows(rail, request):
    from tests.e2e.railrows.conftest import ARTIFACTS

    bad = []
    for scale in SCALES:
        for theme in THEMES:
            for density in DENSITIES:
                for width in WIDTHS:
                    where = "%dpx %s %s %s%%" % (
                        width,
                        density,
                        theme,
                        int(scale * 100),
                    )
                    page = rail(width=width, density=density, theme=theme, scale=scale)
                    try:
                        got = _walk(page, density, where)
                    except Exception as err:  # noqa: BLE001 — say it, walk on
                        got = [
                            "%s: the walk broke: %s" % (where, str(err).splitlines()[0])
                        ]
                    if got:
                        out = ARTIFACTS / "rows"
                        out.mkdir(parents=True, exist_ok=True)
                        try:
                            page.locator("#sidebar").screenshot(
                                path=str(out / (where.replace(" ", "-") + ".png"))
                            )
                        except Exception:  # noqa: BLE001
                            pass
                    bad += got
                    page.context.close()
    assert not bad, "%d problems:\n%s" % (len(bad), "\n".join(bad[:80]))
