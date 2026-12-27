"""The phone's answer guard: a tap in the half second after a question came up,
or became another one, answers nothing, and says so when it changed.

Every phone file that answers carries a stamped copy of the desktop's rule
(``scripts/phone_shared.py``, between ``// guard:begin`` and ``// guard:end``):
the card stack (mobile-stack.js), the session page's card (mobile-work.js),
the agent's keys under the terminal (mobile-keys.js) and the ask sheet
(mobile.js). Each copy is run here, under node, against the same case table
the desktop's vitest runs (frontend/src/__tests__/answerGuardCases.json).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
CASES = ROOT / "frontend" / "src" / "__tests__" / "answerGuardCases.json"
sys.path.insert(0, str(ROOT / "scripts"))
import phone_shared  # noqa: E402

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)

FILES = [p.name for p in phone_shared.GUARD_FILES]


def _text(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def _block(name: str) -> str:
    t = _text(name)
    b = t.index(phone_shared.GUARD_BEGIN)
    e = t.index(phone_shared.GUARD_END, b)
    return t[b:e]


def _node(code: str):
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_four_phone_files_that_answer_carry_the_current_stamp():
    assert FILES == ["mobile-stack.js", "mobile-work.js", "mobile-keys.js", "mobile.js"]
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "phone_shared.py")],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stdout
    blocks = {_block(n) for n in FILES}
    assert len(blocks) == 1  # one rule, four identical copies


def test_the_numbers_and_the_sentence_are_the_desktops():
    ask = (ROOT / "frontend" / "src" / "lib" / "askGuard.ts").read_text()
    deck = (ROOT / "frontend" / "src" / "lib" / "deckHold.ts").read_text()
    block = _block("mobile-stack.js")
    assert "export const ANSWER_GUARD_MS = 500;" in ask
    assert "var ANSWER_GUARD_MS = 500;" in block
    sentence = re.search(r'export const CHANGED_NOW = ("[^"]*");', deck).group(1)
    assert sentence == '"This just changed. Read it, then answer."'
    assert "var CHANGED_NOW = %s;" % sentence in block
    assert "var CHANGED_SIGN_MS = 1800;" in block


@needs_node
@pytest.mark.parametrize("name", FILES)
def test_each_phone_copy_passes_the_desktops_cases(name):
    code = (
        "(function(){\n"
        + _block(name)
        + "\nconst T = "
        + CASES.read_text(encoding="utf-8")
        + ";\nconst out = {same: [], clock: [], dialog: [], card: []};\n"
        "T.sameAsk.forEach(function (c) { out.same.push([c.why, sameAsk(c.was, c.now, c.ids || {}), c.same]); });\n"
        "T.clock.forEach(function (c) {\n"
        "  var s = NOTHING_SHOWN;\n"
        "  c.steps.forEach(function (st) { s = nextShowing(s, st[0], { now: st[2], id: st[1], acted: function (k) { return st[3].indexOf(k) >= 0; } }); });\n"
        "  c.press.forEach(function (p) { out.clock.push([c.why, p[0], pressVerdict(s, p[0]), p[1]]); });\n"
        "});\n"
        "T.dialogFace.forEach(function (c) { out.dialog.push([guardDialogFace(c.title, c.d), c.face]); });\n"
        "T.cardFace.forEach(function (c) { out.card.push([guardCardFace(c.card), c.face]); });\n"
        "process.stdout.write(JSON.stringify(out));\n"
        "})();"
    )
    out = _node(code)
    assert len(out["same"]) >= 8 and len(out["clock"]) >= 8
    for why, got, want in out["same"]:
        assert got == want, why
    for why, at, got, want in out["clock"]:
        assert got == want, (why, at)
    for got, want in out["dialog"] + out["card"]:
        assert got == want


# ---- the agent's keys under the terminal: a tap, with a stand-in page ------
FAKE_DOM = r"""
function El(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.on = {}; this.dataset = {}; this.style = {};
  var cls = []; var me = this;
  this.classList = { add: function (c) { if (cls.indexOf(c) < 0) cls.push(c); }, remove: function (c) { cls = cls.filter(function (x) { return x !== c; }); },
    contains: function (c) { return cls.indexOf(c) >= 0; }, toggle: function (c, on) { if (on === undefined) on = !me.classList.contains(c); if (on) me.classList.add(c); else me.classList.remove(c); } };
  Object.defineProperty(this, "className", { get: function () { return cls.join(" "); }, set: function (v) { cls = String(v).split(/\s+/).filter(Boolean); } });
  var text = "";
  Object.defineProperty(this, "textContent", { get: function () { return text; }, set: function (v) { text = String(v); if (v === "") me.children = []; } });
}
El.prototype.appendChild = function (c) { this.children.push(c); return c; };
El.prototype.insertBefore = function (c) { this.children.push(c); return c; };
El.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); };
El.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
El.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
El.prototype.hasAttribute = function (k) { return k in this.attrs; };
El.prototype.addEventListener = function (k, f) { this.on[k] = f; };
El.prototype.querySelector = function () { return null; };
El.prototype.querySelectorAll = function () { return []; };
El.prototype.remove = function () {};
global.document = { createElement: function (t) { return new El(t); }, getElementById: function () { return null; }, hidden: false };
global.localStorage = { getItem: function () { return null; }, setItem: function () {} };
"""


@needs_node
def test_a_tap_on_the_agents_keys_just_after_the_prompt_changed_answers_nothing():
    keys = json.dumps(str(STATIC / "mobile-keys.js"))
    code = (
        FAKE_DOM + "var T = 0; Date.now = function () { return T; };\n"
        "var K = require(" + keys + ");\n"
        "function mapOf(id, seq, q) { return { provider: 'claude', stop: {}, dialog: { id: id, kind: 'dialog', question: q, command: '', multi: false, seq: seq },\n"
        "  keys: [{ id: 'opt:1', meaning: 'Yes', label: 'Yes', kind: 'yes', keys: ['1'], hint: '1', send: 'answer' }] }; }\n"
        "var MAP = mapOf('d1', 3, 'Run npm test?'), DID = 'd1';\n"
        "global.fetch = function () { var m = MAP; return Promise.resolve({ ok: true, json: function () { return Promise.resolve(m); } }); };\n"
        "var answers = [], notes = [], host = new El('div');\n"
        "K.mount(new El('div'), {});\n"
        "K.smartMount(host, { title: function () { return 'api'; }, row: function () { return { activity: 'clarify', asking: { kind: 'dialog', dialog_id: DID } }; },\n"
        "  onTerminal: function () { return true; }, send: function () {}, layout: function () {}, note: function (m) { notes.push(m); },\n"
        "  answer: function (t, id, k, seq) { answers.push([t, id, k, seq]); return new Promise(function () {}); } });\n"
        "function tick() { return new Promise(function (r) { setImmediate(r); }); }\n"
        "function tap() { var b = host.children.filter(function (c) { return c.classList.contains('sk-answer'); })[0]; b.on.click(); }\n"
        "(async function () {\n"
        "  var out = {};\n"
        "  K.smartSync(true); await tick(); await tick();\n"
        "  out.dimFirst = host.hasAttribute('data-not-yet');\n"
        "  T = 200; tap(); out.early = [answers.length, notes.slice()];\n"
        "  T = 5000; MAP = mapOf('d2', 4, 'Delete the branch?'); DID = 'd2'; K.smartSync(); await tick(); await tick();\n"
        "  out.dimChanged = host.hasAttribute('data-not-yet');\n"
        "  T = 5300; tap(); out.changed = [answers.length, notes.slice()];\n"
        "  T = 5600; tap(); out.taken = answers.slice();\n"
        "  process.stdout.write(JSON.stringify(out)); process.exit(0);\n"
        "})();\n"
    )
    out = _node(code)
    # The prompt appeared: its answers dim, and a tap 200 ms in answers
    # nothing, quietly (it replaced nothing).
    assert out["dimFirst"] is True
    assert out["early"] == [0, []]
    # Another prompt came up under the thumb: nothing is answered, and the
    # page says it changed.
    assert out["dimChanged"] is True
    assert out["changed"] == [0, ["This just changed. Read it, then answer."]]
    # Past the half second the tap answers the prompt on screen, pinned to
    # its id and its ask's number.
    assert out["taken"] == [["api", "d2", ["1"], 4]]


def test_the_keys_map_carries_the_asks_number_and_command():
    from backend.web.core import mobile_keys

    m = mobile_keys.key_map(
        "claude",
        {
            "parsed": True,
            "id": "d9",
            "kind": "dialog",
            "question": "Run it?",
            "command": "npm test",
            "seq": 7,
            "options": [
                {"key": "1", "label": "Yes", "kind": "yes"},
                {"key": "2", "label": "No", "kind": "no"},
            ],
        },
    )
    assert m["dialog"]["seq"] == 7
    assert m["dialog"]["command"] == "npm test"
    unnumbered = mobile_keys.key_map(
        "claude",
        {
            "parsed": True,
            "id": "d9",
            "question": "Run it?",
            "options": [{"key": "1", "label": "Yes", "kind": "yes"}],
        },
    )
    assert "seq" not in unnumbered["dialog"]


# ---- the wiring of each place, read as text --------------------------------
def test_the_card_stack_holds_a_tap_on_a_card_that_just_came_up():
    s = _squash(_text("mobile-stack.js"))
    # The card shown is tracked on every paint, by the server card's face;
    # a card answered here, or passed by hand, coming off is no change.
    assert (
        'S.shown = nextShowing(S.shown, guardCardFace(c), { id: c ? str(c.id) : "", '
        "acted: function (k) { return !!(S.mine[k] || S.passed[k]); } }); holdButtons();"
    ) in s
    assert "if (S.id) S.passed[S.id] = true;" in s
    # Every op but Open (and a No with its written reason) asks the guard
    # before anything is posted.
    press = s[s.index("function press(c, op, label, note) {") :]
    press = press[: press.index("fetch(")]
    assert 'if (op === "open") { openSession(c); return; }' in press
    assert "if (!note && guardRefuses(c)) return;" in press
    g = s[s.index("function guardRefuses(c) {") :]
    g = g[: g.index("// One of the card's ops")]
    assert 'if (v === "take") return false;' in g
    assert (
        'if (v === "changed") { buzz("warning"); var said = { id: c.id, text: CHANGED_NOW }; S.say = said;'
        in g
    )
    assert "CHANGED_SIGN_MS" in g
    assert "html.v1 .v1s-btns[data-not-yet] .v1s-btn { opacity: .45; }" in _text(
        "mobile.css"
    )


def test_the_session_pages_card_holds_a_tap_on_a_card_that_just_came_up():
    s = _squash(_text("mobile-work.js"))
    assert (
        'S.shown = nextShowing(S.shown, guardCardFace(cards[0] || null), { id: cards[0] ? str(cards[0].id) : "", '
        "acted: function (k) { return !!S.mine[k]; } }); holdCard();"
    ) in s
    # Another session's page is a new page: what it shows is new, not changed.
    assert "if (S.title !== was) { S.shown = NOTHING_SHOWN;" in s
    press = s[s.index("function press(c, op, label, note) {") :]
    press = press[: press.index('call("POST"')]
    assert "if (!note && guardRefuses(c)) return;" in press
    assert "S.mine[str(c.id)] = true;" in s
    assert "var said = { id: c.id, text: CHANGED_NOW }; S.say = said;" in s
    assert ".wk-cardbox[data-not-yet] button { opacity: .45; }" in s


def test_the_ask_sheet_holds_a_tap_on_a_prompt_that_just_came_up():
    s = _squash(_text("mobile.js"))
    assert (
        "ask.shown = nextShowing(ask.shown, d ? guardDialogFace(e.title, d) : null, "
        "{ acted: function (k) { return !!ask.mine[k]; } }); askHold();"
    ) in s
    # Opened, or moved to another ask, by hand: what comes up is new.
    assert "var wasOpen = ask.open; ask.shown = NOTHING_SHOWN;" in s
    answer = s[s.index("function askAnswer(opt, after) {") :]
    answer = answer[: answer.index("fetch(")]
    assert (
        "if (after ? askWhyMoved() : askGuardRefuses()) return; askMarkMine();"
        in answer
    )
    sel = s[s.index("function askSelPost(keys, text) {") :]
    sel = sel[: sel.index("askPostAnswer(")]
    assert (
        "if (!ask.sel.voice && !text && askGuardRefuses()) return; askMarkMine();"
        in sel
    )
    why = s[s.index("function askWhyStart(opt) {") :]
    why = why[: why.index("askRender();")]
    assert "if (askGuardRefuses()) return; ask.whyAt = ask.shown.at;" in why
    # A No whose reason was being written answers nothing once the prompt
    # became another one (the clock restarted).
    moved = s[s.index("function askWhyMoved() {") :]
    assert moved.startswith(
        "function askWhyMoved() { if (ask.shown.face && ask.shown.at === ask.whyAt) return false;"
    )
    assert "askErr(CHANGED_NOW);" in s
    assert "#asking-sheet[data-not-yet] .asking-opt { opacity: .45; }" in _text(
        "mobile.css"
    )


def test_the_agents_keys_send_the_asks_number_and_dim_only_answers():
    k = _squash(_text("mobile-keys.js"))
    assert "h.answer(title, map.dialog.id, k.keys, map.dialog.seq)" in k
    assert '(k.send === "answer" ? " sk-answer" : "")' in k
    m = _squash(_text("mobile.js"))
    assert (
        'answer: function (title, dialogId, keys, seq) { var body = { keys: keys, dialog_id: dialogId, by: "user" }; '
        'if (typeof seq === "number") body.seq = seq;'
    ) in m
    assert "#smart-keys[data-not-yet] .sk-answer { opacity: .45; }" in _text(
        "mobile.css"
    )
