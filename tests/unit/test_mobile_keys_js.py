"""The phone's key bar and agent keys (backend/web/static/mobile-keys.js), run under node.

The pure half only: the layout a browser stores (default = the bar as it
always was), reorder / hide / custom keys, key combos and the lockable
Ctrl / Alt, and what the agent-keys row shows for a GET /keys answer.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KEYS = ROOT / "backend" / "web" / "static" / "mobile-keys.js"
HTML = ROOT / "backend" / "web" / "static" / "mobile.html"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = f"const K = require({json.dumps(str(KEYS))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_loads_the_keys_before_mobile_js_and_keeps_the_static_bar():
    html = HTML.read_text()
    assert html.index("/mobile-keys.js") < html.index('<script src="/mobile.js">')
    bar = html.split('<div id="keys">')[1].split("</div>")[0]
    # The static default (what shows without the module) is the module's.
    assert [k.split('"')[0] for k in bar.split('data-key="')[1:]] == run(
        "K.shown(K.defaults())"
    )
    assert 'id="ctrl"' not in bar


def test_the_default_has_ctrl_c_one_tap_away_and_tab_last():
    """Ctrl+C on the bar (stopping a command needs no keyboard), eight keys
    that fit 44 px each at 390 wide, tab last (past the edge at 320); the
    held Ctrl waits in the editor."""
    assert run("K.shown(K.defaults())") == [
        "esc",
        "ctrl-c",
        "up",
        "down",
        "left",
        "right",
        "enter",
        "tab",
    ]
    assert run("K.defaults().hidden.ctrl") is True
    assert run("K.seqFor(K.defaults(), 'ctrl-c', K.modsStart())") == "\x03"
    # A layout a browser saved keeps its own keys: the old bar reads back.
    old = {
        "v": 1,
        "order": ["esc", "ctrl", "tab", "up", "down", "left", "right", "enter"],
        "hidden": {},
    }
    assert run(f"K.shown(K.normalize({json.dumps(old)}))") == old["order"]
    # An empty, broken or foreign store reads as the default.
    for raw in ("null", "42", '"x"', "{}", '{"order": "nope"}'):
        assert run(f"K.shown(K.normalize({raw}))") == run("K.shown(K.defaults())")


def test_reorder_hide_and_a_store_round_trip():
    L = run('K.setHidden(K.move(K.defaults(), "enter", -1), "tab", true)')
    assert run(f"K.shown({json.dumps(L)})") == [
        "esc",
        "ctrl-c",
        "up",
        "down",
        "left",
        "enter",
        "right",
    ]
    # Moving the first key earlier changes nothing.
    assert run('K.shown(K.move(K.defaults(), "esc", -1))')[0] == "esc"
    # What the browser stored reads back the same.
    assert run(
        f"K.shown(K.normalize(JSON.parse(JSON.stringify({json.dumps(L)}))))"
    ) == run(f"K.shown({json.dumps(L)})")
    # A key the store doesn't know (an old store) is dropped; a built-in it
    # doesn't name joins hidden.
    got = run('K.normalize({order: ["enter", "bogus", "esc"], hidden: {}})')
    assert got["order"][:2] == ["enter", "esc"] and "bogus" not in got["order"]
    assert got["hidden"]["ctrl"] is True


def test_custom_combo_and_text_keys():
    L = run(
        'K.addCustom(K.addCustom(K.defaults(), {kind: "combo", combo: "Ctrl+C"}, 1), '
        '{kind: "text", text: "/compact", enter: true, label: "compact"}, 2)'
    )
    ids = run(f"K.shown({json.dumps(L)})")
    customs = [i for i in ids if i.startswith("k_")]
    assert len(customs) == 2
    # Added keys land before ⏎.
    assert ids.index(customs[1]) + 1 == ids.index("enter") and ids.index(
        customs[0]
    ) < ids.index("enter")
    sent = run(
        f"[K.seqFor({json.dumps(L)}, {json.dumps(customs[0])}, K.modsStart()),"
        f" K.seqFor({json.dumps(L)}, {json.dumps(customs[1])}, K.modsStart())]"
    )
    assert sent == ["\x03", "/compact\r"]
    assert run('K.addCustom(K.defaults(), {kind: "combo", combo: "hyper+q"})') is None
    assert run('K.addCustom(K.defaults(), {kind: "text", text: ""})') is None
    removed = run(f"K.shown(K.removeCustom({json.dumps(L)}, {json.dumps(customs[0])}))")
    assert customs[0] not in removed


@pytest.mark.parametrize(
    "combo,seq",
    [
        ("ctrl+c", "\x03"),
        ("alt+b", "\x1bb"),
        ("shift+tab", "\x1b[Z"),
        ("ctrl+up", "\x1b[1;5A"),
        ("alt+left", "\x1b[1;3D"),
        ("f1", "\x1bOP"),
        ("f12", "\x1b[24~"),
        ("esc", "\x1b"),
        ("ctrl-alt-x", "\x1b\x18"),
        ("/", "/"),
    ],
)
def test_combos(combo, seq):
    assert run(f"K.comboSeq({json.dumps(combo)})") == seq


def test_ctrl_taps_once_for_the_next_key_twice_to_lock():
    st = run('K.tapMod(K.modsStart(), "ctrl", 0)')
    assert st["ctrl"] == "armed"
    assert run(f'K.seqFor(K.defaults(), "up", {json.dumps(st)})') == "\x1b[1;5A"
    assert run(f"K.typed('c', {json.dumps(st)})") == "\x03"
    assert run(f"K.release({json.dumps(st)}).ctrl") == "off"
    locked = run(f'K.tapMod({json.dumps(st)}, "ctrl", {run("K.LOCK_MS")})')
    assert locked["ctrl"] == "locked"
    assert run(f"K.release({json.dumps(locked)}).ctrl") == "locked"  # stays down
    assert run(f'K.tapMod({json.dumps(locked)}, "ctrl", 99999).ctrl') == "off"
    # Armed, tapped again too late: off, not locked.
    assert run(f'K.tapMod({json.dumps(st)}, "ctrl", 5000).ctrl') == "off"
    # Alt puts an ESC in front; a paste goes through untouched.
    alt = run('K.tapMod(K.modsStart(), "alt", 0)')
    assert run(f"K.typed('f', {json.dumps(alt)})") == "\x1bf"
    assert run(f"K.typed('hello', {json.dumps(alt)})") == "hello"


STOP_MAP = {
    "provider": "claude",
    "dialog": None,
    "keys": [
        {"id": "stop", "meaning": "Stop", "hint": "Esc", "send": "pty", "bytes": "\x1b"}
    ],
}
DIALOG_MAP = {
    "provider": "claude",
    "dialog": {"id": "d1", "kind": "dialog", "question": "Proceed?"},
    "keys": [
        {"id": "opt:1", "meaning": "Yes", "hint": "1", "send": "answer", "keys": ["1"]},
        {
            "id": "opt:3",
            "meaning": "No",
            "hint": "Esc",
            "send": "answer",
            "keys": ["Escape"],
        },
    ],
}


def test_the_agent_row_shows_stop_while_working_and_answers_while_asking():
    assert [
        k["meaning"]
        for k in run(f"K.smartView({json.dumps(STOP_MAP)}, {{activity: 'working'}})")
    ] == ["Stop"]
    assert run(f"K.smartView({json.dumps(STOP_MAP)}, {{activity: 'idle'}})") == []
    assert [
        k["meaning"]
        for k in run(f"K.smartView({json.dumps(DIALOG_MAP)}, {{activity: 'clarify'}})")
    ] == ["Yes", "No"]
    assert run("K.smartView(null, {activity: 'working'})") == []
    assert run(f"K.smartName({json.dumps(STOP_MAP['keys'][0])})") == "Stop, sends Esc"


def test_the_agent_row_re_reads_only_when_the_row_moved():
    a = run("K.smartSig('s', {activity: 'working'})")
    assert a == run("K.smartSig('s', {activity: 'working', name: 'x'})")
    assert a != run("K.smartSig('s', {activity: 'clarify'})")
    assert run(
        "K.smartSig('s', {activity: 'idle', asking: {kind: 'dialog', dialog_id: 'a'}})"
    ) != run(
        "K.smartSig('s', {activity: 'idle', asking: {kind: 'dialog', dialog_id: 'b'}})"
    )
    assert run("K.rowAsks({asking: {kind: 'question'}})") is False


def test_stop_is_not_repeated_over_the_bars_own_esc():
    """The owner: "get rid of the stop esc thing, it is repetitive". Claude
    Code's Stop is Esc, which the bar's esc key already sends: no Stop · Esc
    over it. An agent whose stop is a key the bar lacks keeps its Stop, and
    a bar that hides esc gets it back."""
    bar = run("K.barSeqs(K.defaults())")
    assert "\x1b" in bar and "\r" in bar
    assert (
        run(
            f"K.smartView({json.dumps(STOP_MAP)}, {{activity: 'working'}}, K.barSeqs(K.defaults()))"
        )
        == []
    )
    ctrl_c = dict(
        STOP_MAP, keys=[dict(STOP_MAP["keys"][0], hint="Ctrl+C", bytes="\x03")]
    )
    # The bar's own ^C sends a Ctrl+C stop: no second Stop over it.
    assert (
        run(
            f"K.smartView({json.dumps(ctrl_c)}, {{activity: 'working'}}, K.barSeqs(K.defaults()))"
        )
        == []
    )
    no_cc = "K.barSeqs(K.setHidden(K.defaults(), 'ctrl-c', true))"
    assert [
        k["meaning"]
        for k in run(
            f"K.smartView({json.dumps(ctrl_c)}, {{activity: 'working'}}, {no_cc})"
        )
    ] == ["Stop"]
    no_esc = "K.barSeqs(K.setHidden(K.defaults(), 'esc', true))"
    assert [
        k["meaning"]
        for k in run(
            f"K.smartView({json.dumps(STOP_MAP)}, {{activity: 'working'}}, {no_esc})"
        )
    ] == ["Stop"]
    # A dialog's options are never dropped, even an "Esc" one.
    assert [
        k["meaning"]
        for k in run(
            f"K.smartView({json.dumps(DIALOG_MAP)}, {{activity: 'clarify'}}, K.barSeqs(K.defaults()))"
        )
    ] == ["Yes", "No"]


def test_edit_keys_focus_follows_the_moved_key_to_an_arrow_that_still_works():
    """Move earlier / Move later repaint the list; focus goes to the moved
    key's same arrow, or to its other arrow once that one is disabled (the
    key reached an end), as Customize does on the desktop."""
    # (index after the move, number of keys, direction) -> arrow to focus
    assert run("K.arrowAfterMove(3, 8, -1)") == 0  # still room: same arrow
    assert run("K.arrowAfterMove(3, 8, 1)") == 1
    assert run("K.arrowAfterMove(0, 8, -1)") == 1  # now first: Move later
    assert run("K.arrowAfterMove(7, 8, 1)") == 0  # now last: Move earlier
    src = KEYS.read_text()
    paint = src.split("function paintEditor(")[1].split("\n  function ")[0]
    assert "arrowAfterMove(" in paint and ".focus(" in paint
    assert "save(move(ui.layout, id, -1)); paintEditor(-1)" in src
    assert "save(move(ui.layout, id, 1)); paintEditor(1)" in src
