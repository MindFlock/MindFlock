"""The phone's press gate (backend/web/static/mobile-press.js), under node.

WebKit on iOS drops a tap's click when the page changes around it between
the finger going down and coming up (the iPhone's live walk). While a finger
is down every redraw waits, the last one per name, and runs right after the
press: its click handled, or the press cancelled, or no click CLICK_WAIT_MS
after the finger came up. The browser journey with iOS's rule put into the
page: tests/e2e/round8/test_phone_links.py."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
PRESS = STATIC / "mobile-press.js"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)

#: A document that only keeps its listeners; fire(type) calls them.
HARNESS = """
const on = {};
const doc = { addEventListener(t, f) { (on[t] = on[t] || []).push(f); } };
const fire = (t, ev) => (on[t] || []).forEach((f) => f(ev || {}));
const P = require(%s);
P.install(doc);
const drawn = [];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const draw = (name) => { const again = () => { if (P.hold(name, again)) return; drawn.push(name); }; again(); };
""" % json.dumps(str(PRESS))


def run(body: str):
    code = HARNESS + "(async () => {\n" + body + "\n})();"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_with_no_finger_down_a_redraw_draws_at_once():
    got = run("""
      draw("list");
      process.stdout.write(JSON.stringify([P.down(), drawn]));
    """)
    assert got == [False, ["list"]]


def test_a_redraw_waits_for_the_click_and_the_last_one_per_name_runs_once():
    got = run("""
      fire("pointerdown", { isPrimary: true });
      draw("list"); draw("nav"); draw("list");
      const during = drawn.slice();
      fire("pointerup");
      const afterUp = drawn.slice();
      fire("click");
      // What the click itself draws, it draws at once.
      draw("card");
      const inClick = drawn.slice();
      await wait(5);
      process.stdout.write(JSON.stringify([during, afterUp, inClick, drawn, P.down()]));
    """)
    during, after_up, in_click, end, down = got
    assert during == [] and after_up == []
    assert in_click == ["card"]
    # Each held one once, in the order it was first held.
    assert end == ["card", "list", "nav"]
    assert down is False


def test_a_cancelled_press_lets_its_redraws_through():
    # A press that turns into a scroll is cancelled: nothing waits for a click.
    got = run("""
      fire("pointerdown", { isPrimary: true });
      draw("list");
      fire("pointercancel");
      await wait(5);
      process.stdout.write(JSON.stringify(drawn));
    """)
    assert got == ["list"]


def test_a_press_with_no_click_ends_soon_after_the_finger_comes_up():
    got = run("""
      fire("pointerdown", { isPrimary: true });
      draw("list");
      fire("pointerup");
      await wait(P.CLICK_WAIT_MS / 2);
      const mid = drawn.slice();
      await wait(P.CLICK_WAIT_MS);
      process.stdout.write(JSON.stringify([mid, drawn, P.CLICK_WAIT_MS]));
    """)
    mid, end, ms = got
    assert mid == [] and end == ["list"]
    assert ms <= 400


def test_a_second_copy_of_the_file_keeps_the_first():
    src = PRESS.read_text()
    assert "if (W && W.MindFlockPress) return W.MindFlockPress;" in src
    assert 'doc.addEventListener("click", onClick, true);' in src


def test_every_phone_redraw_of_home_the_stack_and_the_thread_goes_through_it():
    home = (STATIC / "mobile-home.js").read_text()
    assert (
        'window.MindFlockPress.hold("home", function () { paint(m, force); })) return;'
        in home
    )
    # What mobile.js draws when Home's data changed waits too.
    assert 'if (P && P.hold("home-changed", f)) return;' in home
    stack = (STATIC / "mobile-stack.js").read_text()
    assert (
        'W.MindFlockPress.hold("stack", function () { paint(force); })) return;'
        in stack
    )
    assert (
        'W.MindFlockPress.hold("stack-inline", function () { paintInline(force); })) return;'
        in stack
    )
    thread = (STATIC / "mobile-thread.js").read_text()
    assert 'window.MindFlockPress.hold("thread", paint)) return;' in thread
    assert 'window.MindFlockPress.hold("thread-field", paintField)) return;' in thread


def test_a_poll_that_brings_nothing_new_leaves_homes_nodes_where_they_are():
    """Home's thread drew its log, its need-you bar and its mode buttons
    again on every paint (once a second while anything counted down): each
    is now made again only when what it shows changed."""
    thread = (STATIC / "mobile-thread.js").read_text()
    paint = thread[thread.index("  function paint() {") :]
    paint = paint[: paint.index("\n  }\n")]
    # What needs you (the server's one list) keeps its nodes the same way.
    assert "paintNeeds();" in paint
    needs = thread[thread.index("  function paintNeeds() {") :][:900]
    assert "if (T.needsDrawn === sig) return;" in needs
    assert (
        "if (T.painted && logSig === T.logSig) { inlineCard(); paintField(); return; }"
        in paint
    )
    # The log's key holds all it is drawn from (legNode … firstDay read these).
    for part in (
        "p.entries",
        "T.pending",
        "T.busy",
        "T.abTarget",
        "!!T.abHost",
        "T.answering",
        "T.current",
        "T.how",
        "T.files.map",
        "!T.needCount",
        "counting ? Math.floor(Date.now() / 1000) : 0",
    ):
        assert part in paint[paint.index("var logSig") :][:400], part
    # The countdown's next tick is set before that early return.
    assert paint.index("T.tick = setTimeout(paint, 1000)") < paint.index("var logSig")
    field = thread[thread.index("  function paintField() {") :]
    assert "var newModes = T.modesDrawn !== modesSig;" in field[:1500]
    # Home's list and pills, and the stack's card, already kept theirs.
    home = (STATIC / "mobile-home.js").read_text()
    assert "if (sig === H.sig && !force) return;" in home
    assert 'if (loopEl.getAttribute("data-sig") !== sig) {' in home


def test_xterms_own_row_drawing_waits_for_the_press():
    """Output written just before the finger went down is drawn by xterm on
    a later frame, during the press (a loaded machine, 36 ms in). The phone
    wraps the render service's _renderRows behind the gate; that works only
    while the vendored xterm draws rows through it, by `this`, from the frame
    it queued: an upgrade that changes either fails here, not on an iPhone."""
    xterm = (STATIC / "vendor" / "xterm.js").read_text()
    assert (
        "this._renderDebouncer=new o.RenderDebouncer(_.window,((e,t)=>this._renderRows(e,t)))"
        in xterm
    )
    assert "_renderRows(e,t){this._renderer.value&&(" in xterm
    mobile = (STATIC / "mobile.js").read_text()
    assert "    term.open(termHost);\n    holdTermDraws(term);\n" in mobile
    hold = mobile[mobile.index("  function holdTermDraws(t) {") :]
    hold = hold[: hold.index("\n  }\n")]
    assert "var rs = t && t._core && t._core._renderService;" in hold
    assert (
        'if (termLater("term-draw", function () { if (t === term) t.refresh(0, t.rows - 1); })) return;'
        in hold
    )
    assert "return draw.call(rs, start, end);" in hold
    # Rows drawn past _renderRows wait too: each scroll redraws every row
    # through the selection layer (15 taps in 15 lost at 6x CPU without it).
    assert (
        "this._onScroll.event((e=>{this.viewport.syncScrollArea(),this._selectionService.refresh()}))"
        in xterm
    )
    assert "this.renderRows(0,this._bufferService.rows-1)" in xterm
    for method, name in (
        ("handleSelectionChanged", "term-selection"),
        ("handleFocus", "term-focus"),
        ("handleBlur", "term-focus"),
        ("clear", "term-clear"),
        ("handleDevicePixelRatioChange", "term-measure"),
        ("handleCharSizeChanged", "term-charsize"),
    ):
        assert '["%s", "%s"],' % (method, name) in hold, method
    # A window resize mid-press (the keyboard opening): xterm measures its
    # letters again and rewrites its sizes through these (20 taps in 20 lost
    # without the hold), and the phone's fit waits as well.
    assert (
        'addDisposableDomListener)(_.window,"resize",(()=>this.handleDevicePixelRatioChange()))'
        in xterm
    )
    assert "handleDevicePixelRatioChange(){this._charSizeService.measure()," in xterm
    fit = mobile[mobile.index("  function doFit() {") :]
    fit = fit[: fit.index("\n  }\n")]
    assert fit.index('if (termLater("term-fit", doFit)) return;') < fit.index(
        "fit.fit();"
    )
    assert "if (termLater(m[1], function () { own.apply(rs, args); })) return;" in hold
    # Output that comes during the press waits as well.
    assert (
        'if (termHeld.length || termLater("term-output", termFlush)) { termHeld.push(data); return; }'
        in mobile
    )
