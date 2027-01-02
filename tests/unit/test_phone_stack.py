"""The phone's stack (T-091, SPEC §11, §6.3): mobile-stack.js run under node.

Whole-result checks with the answers written by hand: what each swipe does
on a card (an outward Yes is never sent by a swipe), what an answer-only
phone may press (the gate's own table, so no button leads to a 403), the
card's lines, the next card after an answer, and the screen itself driven in
a small fake DOM: a right swipe posts the Yes, a right swipe on an outward
card posts nothing and lights the button, a left swipe opens the note sheet
whose Send stays off until there are words.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import decision_kinds as K
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import phone_gate as pg

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
FLOCK = STATIC / "mobile-flock.js"
HOME = STATIC / "mobile-home.js"
STACK = STATIC / "mobile-stack.js"
HTML = STATIC / "mobile.html"
MJS = STATIC / "mobile.js"
CSS = STATIC / "mobile.css"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def node(code: str):
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def stack(expr: str):
    return node(
        f"const S = require({json.dumps(str(STACK))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )


NOW = 500_000.0


def _row(title, **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def t165_cards():
    """One card of each of T-165's kinds and the helper memory card, built by
    the server's own builders, as the API serves them."""
    approval = {
        "id": "r1",
        "repo": "acme/api",
        "kind": "setup",
        "hash": "h" * 64,
        "text": "npm ci",
        "first_seen": NOW - 120,
        "sessions": ["api-auth"],
        "summary": "acme/api asks to run setup commands",
    }
    rows = [
        _row("api-auth", setup={"state": "approval", "approval": approval}),
        _row(
            "spend",
            budget={
                "cost": 5.2,
                "base": 5.0,
                "limit": 5.0,
                "expires": None,
                "locked": True,
            },
        ),
        _row(
            "zone",
            redzone={
                "zones": 1,
                "breaches": 0,
                "last_block_ts": NOW - 10,
                "guard": "guarded",
                "mode": "green",
                "scope_requests": [{"path": "src/db.py", "ts": NOW - 10, "reason": ""}],
            },
        ),
        _row("shared", shared_branch=True, behind=3),
        _row(
            "pr",
            stage="pr_open",
            merge_state={
                "number": 42,
                "url": "https://github.com/acme/api/pull/42",
                "state": "unstable",
                "mergeable": True,
                "checks": "failed",
                "can_merge": False,
                "blockers": [],
            },
        ),
    ]
    helpers = [
        {
            "key": "helper::shared:aws",
            "id": "shared:aws",
            "kind": "shared",
            "label": "aws MCP server",
            "reason": "aws MCP server holds 2.1 GB",
            "since": NOW - 60,
            "actions": [
                "restart_helper",
                "leave_helper",
                "allow_helper",
                "keep_helper",
            ],
            "mb": 2100,
            "budget_mb": 300,
        }
    ]
    waiting = outbox.build(
        [], [], {}, now=NOW, today_start=NOW - 3600, helpers=helpers
    )["groups"]["waiting"]
    cards = [D.public(c) for c in D.build(rows, waiting, now=NOW)]
    assert {c["kind"] for c in cards} >= set(K.KINDS) | {"memory"}
    return cards


def _card(kind="permission", cid="c1", band="blocked", outward=False, note=True, **kw):
    c = {
        "id": cid,
        "kind": kind,
        "band": band,
        "glyph": "k-permission",
        "session": {
            "title": "api-auth",
            "agent": "claude",
            "agent_logo": "/agents/claude.svg",
        },
        "subject": "api-auth",
        "age_text": "2 min ago",
        "headline": "Wants to run a command: npm test",
        "look_at": {"text": "npm test"},
        "folds": [{"id": "details", "title": "Details", "body": "Repo: acme-api"}],
        "yes": {
            "label": "Sure, just this once",
            "effect": "Runs this one command",
            "op": "yes",
            "outward": outward,
            "careful": False,
        },
        "no": {
            "label": "No thanks\u2026",
            "effect": "Answers No and tells it why",
            "op": "no",
            "note_required": note,
        },
        "extras": [
            {"label": "Allow always", "op": "allow_always"},
            {"label": "Open session", "op": "open"},
        ],
    }
    c.update(kw)
    return c


# --------------------------------------------------------------------------- #
# The copies of the server's tables
# --------------------------------------------------------------------------- #
def test_the_answer_only_table_is_the_gates():
    got = stack("S.ANSWER_ONLY_OPS")
    want = {
        k: (None if v is None else sorted(v))
        for k, v in pg.ANSWER_ONLY_CARD_OPS.items()
    }
    assert {k: (None if v is None else sorted(v)) for k, v in got.items()} == want


def test_the_note_questions_are_the_servers():
    got = stack("[S.NOTE_ASKS, S.NOTE_ASK]")
    assert got == [D._NOTE_ASKS, D._NOTE_ASK]
    card = {"kind": "permission", "session": {"title": "csv-export"}}
    assert stack(f"S.noteAsk({json.dumps(card)})") == D.note_refusal(card)
    assert stack('S.noteAsk({kind: "review", session: null})') == D.note_refusal(
        {"kind": "review", "session": None}
    )


# --------------------------------------------------------------------------- #
# An answer-only phone draws only what the gate lets it press
# --------------------------------------------------------------------------- #
def test_an_answer_only_phone_gets_no_button_that_would_403():
    cards = t165_cards()
    faces = stack(f"{json.dumps(cards)}.map((c) => [c.kind, S.face(c, true)])")
    for kind, f in faces:
        ops = [b["op"] for b in [f["yes"], f["no"]] if b]
        ops += [r["op"] for r in f["rows"]] + [x["op"] for x in f["quiet"]]
        ops += [x["op"] for x in f["beside"]]
        # An "open" extra opens the session in the page; nothing is posted.
        ops += [x["op"] for x in f["extras"] if x["op"] != "open"]
        for op in ops:
            assert pg.answer_only_card_op(kind, op), (kind, op)
        assert bool(f["computer"]) == bool(f["hidden"]), kind
    by = dict(faces)
    assert by["setup"]["yes"] is None and by["setup"]["no"]["label"] == "Don't run"
    assert (
        by["setup"]["computer"]
        == "Answer \u201cApprove and run\u201d on your computer: it runs code that may not be yours."
    )
    assert (
        by["budget"]["computer"]
        == "Answer \u201cRaise for 1 hour\u201d on your computer: it spends money."
    )
    assert by["budget"]["extras"] == [{"label": "Open session", "op": "open"}]
    assert by["scope"]["computer"] == (
        "Answer \u201cAllow this file\u201d on your computer: it changes what the agent may touch."
    )
    assert by["branch_moved"]["computer"] == (
        "Answer \u201cRebase and push\u201d on your computer: it sends work out of your computer."
    )
    assert by["memory"]["yes"]["label"] == "Restart it" and by["memory"]["extras"] == []
    assert by["memory"]["hidden"] == ["Allow it", "Keep restarting it"]
    # Every op allowed: nothing hidden, no line.
    assert by["pr_checks"]["hidden"] == [] and by["pr_checks"]["computer"] == ""
    # A phone that may type sees every answer.
    typing = dict(stack(f"{json.dumps(cards)}.map((c) => [c.kind, S.face(c, false)])"))
    assert typing["setup"]["yes"]["label"] == "Approve and run"
    assert [x["op"] for x in typing["budget"]["extras"]] == [
        "raise_4h",
        "raise_24h",
        "raise_always",
        "open",
    ]
    assert all(f["computer"] == "" for f in typing.values())


def test_the_gate_lets_an_answer_only_phone_load_the_stack_logos_and_fonts():
    def ok(path):
        return pg.answer_only_allowed("http", "GET", path)

    assert ok("/mobile-stack.js")
    assert (
        ok("/agents/claude.svg")
        and ok("/agents/amp.png")
        and ok("/agents/gemini-cli.svg")
    )
    assert ok("/fonts/Inter-Regular-latin.woff2")


# --------------------------------------------------------------------------- #
# Swipes
# --------------------------------------------------------------------------- #
def test_what_each_swipe_does():
    plain = _card()
    outward = _card(outward=True)
    own = _card(note=False)
    choice = _card(
        kind="choice",
        yes=None,
        no=None,
        choice={"options": [{"key": "1", "label": "A", "op": "pick_1"}], "more": False},
    )
    got = stack(
        "(() => { const r = (c, d, ao) => S.act(S.face(c, !!ao), d);\n"
        f"const p = {json.dumps(plain)}, o = {json.dumps(outward)}, w = {json.dumps(own)}, ch = {json.dumps(choice)};\n"
        "return { dirs: [S.swipe(100, 10), S.swipe(-100, 10), S.swipe(5, -100), S.swipe(5, 100), S.swipe(60, 0), S.swipe(0, -79)],\n"
        "  plain: ['right', 'left', 'up', 'down'].map((d) => r(p, d)),\n"
        "  outward: ['right', 'left'].map((d) => r(o, d)),\n"
        "  own: r(w, 'left'), choice: ['right', 'left', 'up'].map((d) => r(ch, d)) }; })()"
    )
    assert got["dirs"] == ["right", "left", "up", "down", "", ""]
    assert got["plain"] == [
        {"act": "send", "op": "yes"},
        {"act": "note"},
        {"act": "next"},
        {"act": "back"},
    ]
    # An outward Yes: the swipe lights the button; it never sends.
    assert got["outward"] == [{"act": "confirm"}, {"act": "note"}]
    # MindFlock's own question: No goes at once, no note.
    assert got["own"] == {"act": "send", "op": "no"}
    assert got["choice"] == [{"act": "none"}, {"act": "none"}, {"act": "next"}]


def test_the_hint_line_says_what_the_swipes_do():
    got = stack(
        f"[S.hint(S.face({json.dumps(_card())})), S.hint(S.face({json.dumps(_card(outward=True))})),"
        f" S.hint(S.face({json.dumps(_card(kind='choice', yes=None, no=None, choice={'options': [{'key': '1', 'label': 'A', 'op': 'p'}]}))}))]"
    )
    assert got == [
        "Swipe \u2192 Sure, just this once \u00b7 \u2190 No thanks \u00b7 \u2191 next",
        "Yes needs a tap here, not a swipe \u00b7 Swipe \u2190 No thanks \u00b7 \u2191 next",
        "Tap an answer \u00b7 Swipe \u2191 next",
    ]


# --------------------------------------------------------------------------- #
# The card's lines, the next card, the count
# --------------------------------------------------------------------------- #
def test_a_card_to_check_says_its_checks_and_overlap():
    review = {
        "checks": [
            {"name": "Its tests", "passed": True},
            {"name": "Amounts keep two decimals", "passed": False},
            {"name": "A claim", "passed": None},
        ],
        "overlap": {
            "path": "src/billing/export_csv.py",
            "sessions": ["billing-export"],
        },
    }
    clean = {"checks": [{"name": "a", "passed": True}, {"name": "b", "passed": True}]}
    got = stack(
        f"[S.checksLine({json.dumps(review)}), S.checksLine({json.dumps(clean)}), S.checksLine({{checks: [{{name: 'x', passed: null}}]}}),"
        f" S.overlapLine({json.dumps(review)}), S.overlapLine({{}}),"
        f" S.alsoSent({{kind: 'review', review: {json.dumps(review)}}}), S.alsoSent({{kind: 'permission', review: {json.dumps(review)}}})]"
    )
    assert got == [
        {"text": "1 of 2 checks failed: amounts keep two decimals", "bad": True},
        {"text": "All 2 checks passed", "bad": False},
        None,
        "billing-export also changed export_csv.py",
        "",
        ["Amounts keep two decimals"],
        [],
    ]


def test_after_an_answer_the_next_card_is_the_next_of_the_same_group():
    old = [
        {"id": "a", "band": "blocked"},
        {"id": "b", "band": "blocked"},
        {"id": "c", "band": "trouble"},
        {"id": "d", "band": "blocked"},
        {"id": "e", "band": "to_check"},
    ]
    got = stack(
        f"(() => {{ const o = {json.dumps(old)}; const w = (ids) => o.filter((c) => ids.includes(c.id));\n"
        "return [S.nextAfter(o, w(['a', 'c', 'd', 'e']), 'b'), S.nextAfter(o, w(['a', 'b', 'c', 'e']), 'd'),"
        " S.nextAfter(o, w(['e']), 'c'), S.nextAfter(o, w(['a']), 'e'), S.nextAfter(o, [], 'a'), S.nextAfter(o, w(['c']), 'zz')]; })()"
    )
    assert got == ["d", "a", "e", "a", None, "c"]


def test_the_counter_is_the_servers_count():
    """Home's number: "7 need you" on the first card, nothing on a card the
    list no longer has, nothing without the server's count."""
    body = {"count": 7, "cards": [{"id": "a"}, {"id": "b"}]}
    one = {"count": 1, "cards": [{"id": "a"}]}
    assert stack(
        f"[S.counter({json.dumps(body)}, 'b', {{a: true}}), S.counter({json.dumps(body)}, 'x'),"
        f" S.counter({{cards: [{{id: 'a'}}]}}, 'a'), S.counter({json.dumps(one)}, 'a')]"
    ) == [
        "7 need you",
        "",
        "",
        "1 needs you",
    ]


def test_the_counter_never_counts_backwards():
    """Judge 3: the phone's "1 of 7" went backwards as answered cards left
    the list (the next one moved up a place) and when Not now went round to
    the first card. It counts the answers given in this walk, and what still
    waits."""
    walk = [
        # On a, nothing answered yet: Home's number.
        ({"count": 7, "cards": [{"id": x} for x in "abcdefg"]}, "a", {}, {}),
        # a answered: it left, b is first of 6.
        (
            {"count": 6, "cards": [{"id": x} for x in "bcdefg"]},
            "b",
            {"a": True},
            {"a": True},
        ),
        # b put off with Not now, and the agent asks again (a new card at the
        # top): one more waits, nothing more is answered.
        (
            {"count": 7, "cards": [{"id": x} for x in "hbcdefg"]},
            "c",
            {"a": True, "b": True},
            {"a": True},
        ),
        # Not now from the last card goes round to the first one seen.
        (
            {"count": 2, "cards": [{"id": "c"}, {"id": "h"}]},
            "c",
            {"a": True, "b": True, "c": True, "h": True, "d": True},
            {"a": True, "d": True},
        ),
    ]
    got = stack(
        "["
        + ", ".join(
            f"S.counter({json.dumps(b)}, {json.dumps(i)}, {json.dumps(s)}, {json.dumps(m)})"
            for b, i, s, m in walk
        )
        + "]"
    )
    assert got == [
        "7 need you",
        "1 answered \u00b7 6 left",
        "1 answered \u00b7 7 left",
        "2 answered \u00b7 2 left",
    ]
    done = [0] + [int(x.split(" answered")[0]) for x in got[1:]]
    assert done == sorted(done)


def test_the_counter_agrees_with_need_you():
    """Judge 10 daily, finding 10: "6 of 11" beside "6 need you" — the walk
    had answered 5 and counted them in. What the counter says still waits is
    the server's count, the number Home's pill and the desktop show."""
    body = {"count": 6, "cards": [{"id": x} for x in "fghijk"]}
    seen = {x: True for x in "abcdef"}
    mine = {x: True for x in "abcde"}
    got = stack(
        f"S.counter({json.dumps(body)}, 'f', {json.dumps(seen)}, {json.dumps(mine)})"
    )
    assert got == "5 answered \u00b7 6 left"
    assert "of 11" not in got
    src = (ROOT / "backend/web/static/mobile-stack.js").read_text()
    assert "counter(S.body, c.id, S.walk, S.mine)" in src


def test_a_push_link_names_the_session_also_by_its_device():
    c = {"session": {"title": "csv-export"}}
    got = stack(
        f"[S.sameSession({json.dumps(c)}, 'csv-export'), S.sameSession({json.dumps(c)}, 'mini::csv-export'),"
        f" S.sameSession({json.dumps(c)}, 'csv'), S.sameSession({{session: null}}, 'csv-export')]"
    )
    assert got == [True, True, False, False]


def test_look_ats_open_is_a_page_or_an_http_link_only():
    got = stack(
        "['/#needs-you', 'https://example.com/x', 'javascript:alert(1)', '//evil.example', 'data:text/html,x', ''].map(S.safeUrl)"
    )
    assert got == ["/#needs-you", "https://example.com/x", "", "", "", ""]


def test_a_diff_is_split_by_file():
    text = "diff --git a/x.py b/x.py\nindex 1..2\n--- a/x.py\n+++ b/x.py\n@@ -1 +1,2 @@\n a\n+b\n-c\ndiff --git a/y.md b/y.md\n+++ b/y.md\n+z\n"
    got = stack(f"S.parseDiff({json.dumps(text)})")
    assert got == [
        {
            "path": "x.py",
            "added": 1,
            "removed": 1,
            "lines": ["@@ -1 +1,2 @@", " a", "+b", "-c"],
        },
        {"path": "y.md", "added": 1, "removed": 0, "lines": ["+z", ""]},
    ]


# --------------------------------------------------------------------------- #
# The screen, in a small fake DOM
# --------------------------------------------------------------------------- #
FAKE_DOM = r"""
function Node(tag, ns) {
  this.tagName = String(tag).toUpperCase(); this.childNodes = []; this.parentNode = null;
  this.attrs = {}; this.listeners = {}; this.style = {}; this._text = ""; this.className = ""; this.hidden = false;
  this.disabled = false; this.value = ""; const self = this;
  this.classList = {
    add: (c) => { const s = new Set(self.className.split(" ").filter(Boolean)); s.add(c); self.className = [...s].join(" "); },
    remove: (c) => { self.className = self.className.split(" ").filter((x) => x && x !== c).join(" "); },
    contains: (c) => self.className.split(" ").includes(c),
    toggle: (c, on) => (on ? self.classList.add(c) : self.classList.remove(c)),
  };
}
Node.prototype.appendChild = function (c) { c.parentNode = this; this.childNodes.push(c); return c; };
Node.prototype.replaceChild = function (n, o) { const i = this.childNodes.indexOf(o); this.childNodes[i] = n; n.parentNode = this; return o; };
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); if (k === "class") this.className = String(v); };
Node.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
Node.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
Node.prototype.hasAttribute = function (k) { return k in this.attrs; };
Node.prototype.addEventListener = function (t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); };
Node.prototype.fire = function (t, ev) { ev = Object.assign({ preventDefault() {}, stopPropagation() {}, target: this, cancelable: true }, ev || {});
  let n = this; const chain = []; while (n) { chain.push(n); n = n.parentNode; } chain.forEach((x) => (x.listeners[t] || []).forEach((f) => f(ev))); };
Node.prototype.focus = function () { made.focused = this; };
Node.prototype.closest = function (sel) { const tags = sel.split(",").map((s) => s.trim().toUpperCase()); let n = this; while (n) { if (tags.includes(n.tagName)) return n; n = n.parentNode; } return null; };
Node.prototype.querySelector = function (sel) { return all(this, cls(sel.replace(/^\./, "")))[0] || null; };
Object.defineProperty(Node.prototype, "textContent", {
  get() { return this.tagName === "#TEXT" ? this._text : this.childNodes.map((c) => c.textContent).join(""); },
  set(v) { this.childNodes = []; if (this.tagName === "#TEXT") this._text = String(v); else if (String(v)) this.appendChild(text(String(v))); },
});
Object.defineProperty(Node.prototype, "innerHTML", { set(v) { if (this.tagName !== "SVG") made.html.push(this.tagName); } });
const made = { html: [], posts: [], focused: null };
function text(v) { const n = new Node("#text"); n._text = v; return n; }
function all(n, pred, out) { out = out || []; if (pred(n)) out.push(n); n.childNodes.forEach((c) => all(c, pred, out)); return out; }
const cls = (c) => (n) => (" " + n.className + " ").includes(" " + c + " ");
const byText = (root, c, t) => all(root, (n) => cls(c)(n) && n.textContent.includes(t))[0];
const app = new Node("div"); const home = new Node("section"); app.appendChild(home);
global.document = {
  createElement: (t) => new Node(t), createElementNS: (ns, t) => new Node(t, ns), createTextNode: (v) => text(v),
  getElementById: (id) => (id === "app" ? app : null), addEventListener() {}, hidden: false,
};
global.history = { pushState() {}, replaceState() {}, back() {}, state: null };
global.window = global;
global.addEventListener = () => {};
global.innerHeight = 844;
let BODY = null;
global.fetch = (url, init) => {
  if (init && init.method === "POST") {
    made.posts.push({ url, body: JSON.parse(init.body || "{}") });
    return Promise.resolve({ status: 200, json: () => Promise.resolve({ ok: true, effect: "Runs this one command" }) });
  }
  if (url === "/api/decisions") return Promise.resolve({ ok: true, json: () => Promise.resolve(BODY) });
  if (url === "/api/mobile/phones") return Promise.resolve({ ok: true, json: () => Promise.resolve({ phones: [] }) });
  return Promise.resolve({ ok: false, json: () => Promise.resolve({}) });
};
// The page's clock: each wait is a second of a person reading, so a swipe
// after one lands past the answer guard's half second (mobile-stack.js).
// `T` may be set by hand to land a tap inside it.
let T = 1.8e12; Date.now = () => T;
const tick = () => { T += 1000; return new Promise((r) => setTimeout(r, 5)); };
function swipeOn(S, dx, dy) {
  const area = all(home, cls("v1s-scroll"))[0];
  const card = all(home, cls("v1s-card"))[0];
  area.fire("touchstart", { touches: [{ clientX: 100, clientY: 300 }], target: card });
  area.fire("touchmove", { touches: [{ clientX: 100 + dx / 2, clientY: 300 + dy / 2 }], target: card });
  area.fire("touchmove", { touches: [{ clientX: 100 + dx, clientY: 300 + dy }], target: card });
  area.fire("touchend", { target: card });
}
"""


def screen(body: dict, script: str, prelude: str = ""):
    return node(
        FAKE_DOM
        + f"global.MindFlockFlock = require({json.dumps(str(FLOCK))});\n"
        + f"global.MindFlockHome = require({json.dumps(str(HOME))});\n"
        + f"const S = require({json.dumps(str(STACK))});\n"
        + f"BODY = {json.dumps(body)};\n"
        + prelude
        + "S.mount(home, { name: (t) => t, open: (t) => { made.opened = t; } });\n"
        # The stack reads again on a timer: end the run once the answer is out.
        + "const done = (o) => process.stdout.write(JSON.stringify(o), () => process.exit(0));\n"
        + "(async () => {\n"
        + script
        + "\n})().catch((e) => { console.error(e); process.exit(1); });\n"
    )


def _body(*cards):
    return {"count": len(cards), "counts": {}, "parts": "", "cards": list(cards)}


def test_a_right_swipe_sends_the_yes_and_shows_the_outcome():
    review = _card(
        kind="review",
        cid="r1",
        band="to_check",
        headline="Drafted the release notes",
        yes={
            "label": "Looks great: mark it reviewed",
            "effect": "Marks it reviewed \u2014 nothing ships",
            "op": "yes",
            "outward": False,
            "careful": False,
        },
        no={
            "label": "Not quite\u2026",
            "effect": "You say why and the agent fixes it",
            "op": "no",
            "note_required": True,
        },
    )
    other = _card(cid="p2")
    got = screen(
        _body(review, other),
        "S.open(); await tick(); await tick();\n"
        "const out = { of: all(home, cls('v1s-of'))[0].textContent, hl: all(home, cls('v1s-hl'))[0].textContent,\n"
        "  btns: all(home, cls('v1s-btn')).map((b) => b.textContent), stacked: app.classList.contains('v1-stacked') };\n"
        "BODY = { count: 1, cards: [BODY.cards[1]] };\n"
        "swipeOn(S, 160, 0); await tick(); await tick();\n"
        "out.posts = made.posts; out.toast = all(home, cls('v1s-toast'))[0].textContent;\n"
        "out.now = all(home, cls('v1s-card'))[0].getAttribute('data-card');\n"
        "out.html = made.html;\n"
        "done(out);",
    )
    assert got["of"] == "2 need you"
    assert got["hl"] == "Drafted the release notes"
    assert got["btns"] == [
        "Not quite\u2026You say why and the agent fixes it",
        "Looks great: mark it reviewedMarks it reviewed \u2014 nothing ships",
    ]
    assert got["stacked"] is True
    assert got["posts"] == [{"url": "/api/decisions/r1/yes", "body": {}}]
    assert (
        got["toast"]
        == "Looks great: mark it reviewed \u2014 api-authRuns this one command"
    )
    assert got["now"] == "p2"
    # No markup from data: the only innerHTML is the icon set's, on an <svg>.
    assert got["html"] == []


def test_a_list_read_while_the_answer_is_on_its_way_is_not_answered_elsewhere():
    """The phone walk: a Yes on this phone, and a list read (the poll, or the
    server's change event) landing before the POST comes back already lacks
    the card. It was answered here, so the next card says nothing about
    "somewhere else"; a card that goes with no press of this phone does."""
    got = screen(
        _body(_card(cid="c1"), _card(cid="p2"), _card(cid="p3")),
        "S.open(); await tick(); await tick();\n"
        "const say = () => all(home, cls('v1s-say')).map((n) => n.textContent);\n"
        "const real = global.fetch; let answer = null;\n"
        "global.fetch = (url, init) => (init && init.method === 'POST')\n"
        "  ? (made.posts.push({ url }), new Promise((r) => { answer = () => r({ status: 200, json: () => Promise.resolve({ ok: true }) }); }))\n"
        "  : real(url, init);\n"
        "swipeOn(S, 160, 0); await tick();\n"
        "BODY = _b(['p2', 'p3']); S.refresh(); await tick(); await tick();\n"
        "const out = { posts: made.posts.map((x) => x.url), during: say(),\n"
        "  now: all(home, cls('v1s-card'))[0].getAttribute('data-card') };\n"
        "answer(); await tick(); await tick();\n"
        "out.after = say();\n"
        # p2 goes with no press here: that one was answered elsewhere.
        "BODY = _b(['p3']); S.refresh(); await tick(); await tick();\n"
        "out.elsewhere = say();\n"
        "done(out);",
        prelude="const _b = (ids) => ({ count: ids.length, cards: BODY.cards.filter((c) => ids.includes(c.id)) });\n",
    )
    assert got["posts"] == ["/api/decisions/c1/yes"]
    assert got["now"] == "p2"
    assert got["during"] == []
    assert got["after"] == []
    assert got["elsewhere"] == ["The one before was answered somewhere else."]


def test_a_right_swipe_on_an_outward_card_sends_nothing_and_lights_the_button():
    push = _card(
        kind="paused",
        cid="o1",
        yes={
            "label": "Carry on",
            "effect": "Commits and pushes it to origin",
            "op": "yes",
            "outward": True,
            "careful": False,
        },
    )
    got = screen(
        _body(push),
        "S.open(); await tick(); await tick();\n"
        "swipeOn(S, 160, 0); await tick();\n"
        "const lit = all(home, cls('v1s-confirm'));\n"
        "const out = { posts: made.posts.slice(), lit: lit.map((b) => b.textContent), say: all(home, cls('v1s-say'))[0].textContent,\n"
        "  hint: all(home, cls('v1s-hint'))[0].textContent };\n"
        "lit[0].fire('click'); await tick(); await tick();\n"
        "out.after = made.posts;\n"
        "done(out);",
    )
    assert got["posts"] == []
    assert got["lit"] == ["Carry onCommits and pushes it to origin"]
    assert (
        got["say"]
        == "\u201cCarry on\u201d sends work out of this computer. Tap the button to do it."
    )
    assert got["hint"].startswith("Yes needs a tap here, not a swipe")
    # The tap on the lit button is what sends it.
    assert got["after"] == [{"url": "/api/decisions/o1/yes", "body": {}}]


def test_a_left_swipe_opens_the_note_sheet_and_send_waits_for_words():
    got = screen(
        _body(_card()),
        "S.open(); await tick(); await tick();\n"
        "swipeOn(S, -160, 0); await tick();\n"
        "const sheet = all(home, cls('v1s-sheet'))[0];\n"
        "const send = all(sheet, cls('v1s-sh-send'))[0], ta = all(sheet, cls('v1s-note'))[0];\n"
        "const out = { open: !sheet.hidden, title: all(sheet, cls('v1s-sh-title'))[0].textContent,\n"
        "  ask: all(sheet, cls('v1s-sh-ask'))[0].textContent, off: send.disabled, focused: made.focused === ta, before: made.posts.slice() };\n"
        "send.fire('click'); await tick(); out.postsEmpty = made.posts.length;\n"
        "ta.value = '   '; ta.fire('input'); out.offSpaces = send.disabled;\n"
        "ta.value = 'Use the cache'; ta.fire('input'); out.on = !send.disabled;\n"
        "send.fire('click'); await tick(); await tick();\n"
        "out.posts = made.posts; out.closed = sheet.hidden;\n"
        "done(out);",
    )
    assert got["open"] is True
    assert got["title"] == "No thanks\u2026"
    assert (
        got["ask"] == "Say why not: api-auth reads your note and carries on without it"
    )
    assert got["off"] is True and got["focused"] is True and got["before"] == []
    assert got["postsEmpty"] == 0 and got["offSpaces"] is True and got["on"] is True
    assert got["posts"] == [
        {"url": "/api/decisions/c1/no", "body": {"note": "Use the cache"}}
    ]
    assert got["closed"] is True


def test_a_send_back_toast_says_what_happened_not_only_what_no_promised():
    """Judge 8 daily, finding 6: a Send back to a sleeping session behind a
    full slot said "Sent". The phone's toast carries the server's outcome
    for a No ("… waits for a free slot (1 ahead): it gets your note as soon
    as it has one"); a Yes keeps the button's own words."""
    review = _card(
        kind="review",
        cid="r1",
        band="to_check",
        session={"title": "api-docs", "agent": "claude"},
        no={
            "label": "Not quite\u2026",
            "effect": "You say why and the agent fixes it",
            "op": "no",
            "note_required": True,
        },
    )
    line = (
        "Sent back. api-docs waits for a free slot (1 ahead): it gets your "
        "note as soon as it has one."
    )
    got = screen(
        _body(review),
        "const old = global.fetch;\n"
        "global.fetch = (u, init) => init && init.method === 'POST'\n"
        "  ? (made.posts.push({ url: u, body: JSON.parse(init.body || '{}') }), Promise.resolve({ status: 200, json: () => Promise.resolve({ ok: true,\n"
        "      effect: 'You say why and the agent fixes it', outcome: "
        + json.dumps(line)
        + " }) }))\n"
        "  : old(u, init);\n"
        "S.open(); await tick(); await tick();\n"
        "swipeOn(S, -160, 0); await tick();\n"
        "const sheet = all(home, cls('v1s-sheet'))[0];\n"
        "const send = all(sheet, cls('v1s-sh-send'))[0], ta = all(sheet, cls('v1s-note'))[0];\n"
        "ta.value = 'the button is grey'; ta.fire('input');\n"
        "send.fire('click'); await tick(); await tick();\n"
        "done({ posts: made.posts, toast: all(home, cls('v1s-toast'))[0].textContent });",
    )
    assert got["posts"] == [
        {"url": "/api/decisions/r1/no", "body": {"note": "the button is grey"}}
    ]
    assert got["toast"].endswith(line)
    assert "You say why" not in got["toast"]


def test_a_skip_that_finished_the_route_says_so_on_the_phone():
    """Judge 10 daily 2: Skip on the last stop worked, yet the answer read as
    failed. The server's answer now carries ``said``, and the phone says it."""
    paused = _card(
        kind="paused",
        cid="paused-1",
        session={"title": "search-index", "agent": "claude"},
        yes={
            "label": "Skip this stop",
            "effect": "acme-api has no remote: “Push” can't run. Skips it; "
            "the route finishes; nothing is pushed",
            "op": "yes",
            "outward": False,
            "careful": False,
        },
    )
    answer = {
        "ok": True,
        "id": "paused-1",
        "op": "yes",
        "steps": [{"path": "/api/flights/f_7d4feb/steps/s2/skip", "status": 200}],
        "effect": paused["yes"]["effect"],
        "outcome": "",
        "said": "Skipped Push; the route finished",
    }
    got = screen(
        _body(paused),
        "const old = global.fetch;\n"
        "global.fetch = (u, init) => init && init.method === 'POST'\n"
        "  ? (made.posts.push({ url: u }), Promise.resolve({ status: 200, json: () => Promise.resolve("
        + json.dumps(answer)
        + ") }))\n"
        "  : old(u, init);\n"
        "S.open(); await tick(); await tick();\n"
        "swipeOn(S, 160, 0); await tick(); await tick();\n"
        "done({ posts: made.posts, toast: all(home, cls('v1s-toast'))[0].textContent,\n"
        "  say: all(home, cls('v1s-say')).map((x) => x.textContent) });",
    )
    assert got["posts"] == [{"url": "/api/decisions/paused-1/yes"}]
    assert got["toast"].endswith("Skipped Push; the route finished")
    assert not any("Not sent" in x for x in got["say"])


def test_the_push_no_link_opens_that_sessions_note_sheet():
    first = _card(cid="a1", session={"title": "other", "agent": "claude"})
    mine = _card(cid="b2", session={"title": "csv-export", "agent": "claude"})
    got = screen(
        _body(first, mine),
        # The Home's older copy has not got the card yet: the fresh read decides.
        "MindFlockHome.take({ count: 1, cards: [BODY.cards[0]] });\n"
        "S.open({ session: 'mini::csv-export', note: true });\n"
        "const early = all(home, cls('v1s-say')).length;\n"
        "await tick(); await tick(); await tick();\n"
        "const sheet = all(home, cls('v1s-sheet'))[0];\n"
        "done({ early, card: all(home, cls('v1s-card'))[0].getAttribute('data-card'), open: !sheet.hidden,\n"
        "  ask: all(sheet, cls('v1s-sh-ask'))[0].textContent });",
    )
    assert got == {
        "early": 0,
        "card": "b2",
        "open": True,
        "ask": "Say why not: csv-export reads your note and carries on without it",
    }


def test_a_link_names_one_card_and_an_answer_id_is_cut_to_it():
    got = stack("""[
      "#card=ask%3Aapi-auth", "#card=ask:api.v2.0a1b2c3d", "#x=1&card=c1", "",
      "#approve=0123456789abcdef", "#card=%E0%A4%A", "#card=" + "a".repeat(400),
    ].map(S.linkCard)""")
    assert got == ["ask:api-auth", "ask:api.v2", "c1", "", "", "", ""]


def test_a_card_link_opens_that_card_and_sends_nothing():
    got = screen(
        _body(_card(cid="a1"), _card(cid="b2")),
        "S.open('b2');\n"
        "await tick(); await tick(); await tick();\n"
        "const at = all(home, cls('v1s-card'))[0].getAttribute('data-card');\n"
        "S.open('gone');\n"
        "await tick(); await tick(); await tick();\n"
        "done({ at, say: all(home, cls('v1s-say')).map((n) => n.textContent),\n"
        "  posts: made.posts.length });",
    )
    assert got["at"] == "b2" and got["posts"] == 0
    assert "already answered" in " ".join(got["say"])


def test_mobile_js_opens_a_card_link_and_then_forgets_it():
    js = (STATIC / "mobile.js").read_text(encoding="utf-8")
    assert "window.MindFlockStack.linkCard(location.hash)" in js
    assert 'window.addEventListener("hashchange", cardLink);' in js
    assert "location.pathname + location.search" in js


# --------------------------------------------------------------------------- #
# The page's wiring
# --------------------------------------------------------------------------- #
def test_the_stack_never_sets_markup():
    src = STACK.read_text()
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert bad not in src


def test_the_page_loads_the_stack_after_the_home_and_before_mobile_js():
    html = HTML.read_text()
    a = html.index('<script src="/mobile-home.js"></script>')
    b = html.index('<script src="/mobile-stack.js"></script>')
    c = html.index('<script src="/mobile.js"></script>')
    assert a < b < c


def test_mobile_js_mounts_the_stack_and_hands_it_the_push_no_link():
    js = MJS.read_text()
    assert 'window.MindFlockStack.mount(document.getElementById("home"),' in js
    assert 'new URLSearchParams(location.search).get("no") === "1"' in js
    assert "window.MindFlockStack.open({ session: t || deepLink, note: true });" in js
    # The 0.24 ask sheet does not open over it.
    assert (
        "if (deepNote && flock.v1 && window.MindFlockStack) { ask.deepDone = true; return; }"
        in js
    )


def test_the_back_badge_prints_the_servers_count():
    js = MJS.read_text()
    body = js[js.index("  function flockBadge() {") :]
    body = body[: body.index("\n  }\n") + 4]
    assert "var n = H.needsYouCount(H.decisions()) || 0;" in body
    # Nothing counted in the page.
    assert not re.search(r"\.needs\b|\.filter\(|flockOther", body)
    assert "localNeed" not in js


def test_the_stack_hides_the_box_and_draws_with_the_tokens():
    css = CSS.read_text()
    sec = css[css.index("/* --- the stack (mobile-stack.js, T-091") :]
    # The box at the bottom goes while the stack is up, on Home only (a
    # session's own box is never hidden by it).
    assert 'html.v1 #app.v1-stacked[data-screen="home"] > #composer' in sec
    # Nor is Home's Dispatch bar on the card screen (judge finding 10: the
    # approved 91-phone390-check-card has no box there, the thumb zone is the
    # two answers'); tests/integration/test_mobile_smoke.py sees it in Chrome.
    assert "html.v1 #app.v1-stacked #dsp-bar { display: none; }" in sec
    # No colour of its own: tokens only.
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", sec)


# --------------------------------------------------------------------------- #
# The look-at line: left out when it says nothing the headline does not
# (T-154); labelled only for a command or a file (judge 3, newcomer 6)
# --------------------------------------------------------------------------- #
def test_look_at_is_left_out_when_the_headline_already_says_it():
    got = stack("""[
          // a failed stop: core/decisions.py puts its reason in both
          S.lookAtText({ headline: "\\u201cPush\\u201d failed: the remote refused the push.", look_at: { text: "the remote refused the push" } }),
          S.lookAtText({ headline: "\\u201cPush\\u201d failed", look_at: { text: "\\u201cPush\\u201d failed" } }),
          // something the headline does not say stays
          S.lookAtText({ headline: "Finished the login fix", look_at: { text: "Commit message: fix login" } }),
          S.lookAtText({ headline: "x", look_at: null }),
          S.lookAtText({ headline: "x", look_at: { text: "  " } }),
        ]""")
    assert got == ["", "", "Commit message: fix login", "", ""]


def test_both_phone_cards_use_the_look_at_rule():
    src = STACK.read_text()
    assert (
        'if (lookText) look.appendChild(el("span", "", lookLabel(c) + lookText));'
        in src
    )
    work = (STACK.parent / "mobile-work.js").read_text()
    assert "st0.lookAtText(c)" in work
    assert "st0.lookLabel(c)" in work
    assert "Look at:" not in src and "Look at:" not in work


def test_a_look_at_line_is_labelled_only_for_a_command_or_a_file():
    got = stack("""[
          S.lookLabel({ look_at: { text: "npm test", kind: "command" } }),
          S.lookLabel({ look_at: { text: "src/limits.py", kind: "file" } }),
          S.lookLabel({ look_at: { text: "Only when this computer runs low" } }),
          S.lookLabel({ look_at: null }),
        ]""")
    assert got == ["It wants to run: ", "The file: ", "", ""]


# --------------------------------------------------------------------------- #
# T-177: the check card's one button, on the phone
# --------------------------------------------------------------------------- #
_OPTIONS = [
    {"id": "", "label": "mark it reviewed"},
    {"id": "commit", "label": "commit"},
    {"id": "push", "label": "commit, push"},
    {"id": "pr", "label": "commit, push, open PR"},
    {"id": "merge", "label": "commit, push, open PR, merge when green"},
]


def _check_card(far="pr", options=_OPTIONS):
    return _card(
        kind="review",
        band="to_check",
        outward=far in ("push", "pr", "merge"),
        yes={
            "label": "Looks good: commit, push, open PR",
            "effect": "Pushes feat/x and opens a PR into main",
            "op": "yes",
            "outward": True,
        },
        review={
            "checks": [{"name": "Its tests", "passed": True}],
            "far": far,
            "far_rule": "set for acme-api",
            "far_options": options,
        },
    )


def test_the_phone_says_how_far_the_check_card_goes_in_the_servers_words():
    card = json.dumps(_check_card())
    got = stack(
        f"[S.farLine({card}, false), S.farLine({card}, true), S.farLine({json.dumps(_card())}, false),"
        f" S.farLine({json.dumps(_check_card(options=[]))}, false)]"
    )
    assert got == [
        {"words": "commit, push, open PR", "rule": "set for acme-api", "pick": True},
        # A phone that may only answer reads it, and can't change it.
        {"words": "commit, push, open PR", "rule": "set for acme-api", "pick": False},
        None,
        # A card whose ends can't change (closed session, the rest of a run).
        {"words": "commit, push, open PR", "rule": "set for acme-api", "pick": False},
    ]


def test_the_phones_yes_sends_how_far_it_said_and_its_words():
    card = json.dumps(_check_card())
    got = stack(
        f"[S.seenBody({card}, 'yes'), S.seenBody({card}, 'no'), S.seenBody({json.dumps(_card())}, 'yes')]"
    )
    assert got == [
        {
            "far": "pr",
            "words": {
                "label": "Looks good: commit, push, open PR",
                "effect": "Pushes feat/x and opens a PR into main",
            },
        },
        {},
        {},
    ]


def test_the_phone_says_a_running_check_and_reads_the_card_again_after_a_changed_reach():
    got = stack(
        "[S.checksLine({checks: [{name: 'a', passed: true}, {name: \"An agent's review\", passed: null, running: true}]}),"
        ' S.checksLine({checks: [{name: "An agent\'s review", passed: null, running: true}]})]'
    )
    assert got == [
        {"text": "1 passed \u00b7 1 still running", "bad": False, "running": True},
        {"text": "Its check is still running", "bad": False, "running": True},
    ]
    src = STACK.read_text()
    assert (
        'if (res.status === 409 && (j.code === "changed" || j.code === "say_far")) read();'
        in src
    )
    # The chip changes this card only, never the project's rule.
    assert '"/api/carry/cards/"' in src and "/api/carry/rules" not in src


def test_the_phones_words_for_each_end_are_the_servers():
    from backend.web.core import carry

    got = stack(
        "['', 'commit', 'push', 'pr', 'merge'].map(function (f) {"
        " return S.farLine({kind: 'review', yes: {op: 'yes'}, review: {far: f, far_options: []}}, false).words; })"
    )
    assert got == [carry.FAR_WORDS[f] for f in ("", "commit", "push", "pr", "merge")]


# ---- the answer guard (scripts/phone_shared.py's stamp) --------------------
# A tap in the half second after the card on screen came up, or became
# another question, posts nothing; when it replaced a card not answered here
# the card says so. tests/unit/test_phone_answer_guard.py runs the rule itself.
GUARD_SCRIPT = (
    "const wait = () => new Promise((r) => setTimeout(r, 5));\n"
    "const yes = () => { const b = all(home, cls('v1s-btn')); return b[b.length - 1]; };\n"
    "const say = () => { const s = all(home, cls('v1s-say'))[0]; return s ? s.textContent : ''; };\n"
    "const dim = () => all(home, cls('v1s-btns'))[0].hasAttribute('data-not-yet');\n"
)


def test_a_tap_just_after_the_card_became_another_question_sends_nothing_and_says_so():
    first = _card(cid="permission-aaa")
    other = dict(
        _card(cid="permission-bbb"),
        session={"title": "billing", "agent": "claude"},
        subject="billing",
        headline="Wants to run a command: uv add redis",
    )
    got = screen(
        _body(first),
        GUARD_SCRIPT + "S.open(); await tick(); await tick();\n"
        # Answered on the computer: the next read brings another session's question.
        "BODY = { count: 1, cards: [BODY.cards[0]] }; BODY.cards = ["
        + json.dumps(other)
        + "];\n"
        "S.open(); await wait(); await wait();\n"
        "const out = { card: all(home, cls('v1s-card'))[0].getAttribute('data-card'), dim: dim() };\n"
        "T += 300; yes().fire('click'); await wait();\n"
        "out.early = made.posts.slice(); out.say = say();\n"
        "T += 300; yes().fire('click'); await wait(); await wait();\n"
        "out.later = made.posts.slice();\n"
        "done(out);",
    )
    assert got["card"] == "permission-bbb"
    assert got["dim"] is True
    assert got["early"] == []
    assert got["say"] == "This just changed. Read it, then answer."
    assert got["later"] == [{"url": "/api/decisions/permission-bbb/yes", "body": {}}]


def test_a_card_the_person_moved_to_holds_a_tap_quietly_and_a_link_card_too():
    a, b = _card(cid="permission-aaa"), dict(
        _card(cid="permission-bbb"), headline="Wants to run a command: uv add redis"
    )
    got = screen(
        _body(a, b),
        GUARD_SCRIPT
        # Opened on a card (a link): a tap at once takes nothing, quietly.
        + "S.open('permission-aaa'); await wait(); await wait();\n"
        "yes().fire('click'); await wait();\n"
        "const out = { opened: made.posts.slice(), openedSay: say() };\n"
        "T += 2000;\n"
        # Not now: the next card is the person's own doing, not a change.
        "all(home, cls('v1s-notnow'))[0].fire('click'); await wait();\n"
        "out.next = all(home, cls('v1s-card'))[0].getAttribute('data-card');\n"
        "T += 100; yes().fire('click'); await wait();\n"
        "out.moved = made.posts.slice(); out.movedSay = say();\n"
        "T += 500; yes().fire('click'); await wait(); await wait();\n"
        "out.later = made.posts.slice();\n"
        "done(out);",
    )
    assert got["opened"] == [] and got["openedSay"] == ""
    assert got["next"] == "permission-bbb"
    assert got["moved"] == [] and got["movedSay"] == ""
    assert got["later"] == [{"url": "/api/decisions/permission-bbb/yes", "body": {}}]


def test_a_choice_draws_every_answer_alike_with_its_explanation():
    """Newcomer judge 5, finding 10: the phone dropped the explanations and
    drew the first answer filled with a tick, the others with ">"."""
    card = _card(
        kind="choice",
        yes=None,
        no=None,
        choice={
            "options": [
                {
                    "key": "1",
                    "label": "Postgres",
                    "desc": "what the API already uses",
                    "op": "pick_1",
                },
                {
                    "key": "2",
                    "label": "SQLite",
                    "desc": "one file, no server",
                    "op": "pick_2",
                },
                {"key": "3", "label": "Redis", "op": "pick_3"},
            ],
            "more": True,
        },
    )
    got = stack(f"S.answerRows(S.face({json.dumps(card)}))")
    assert got == [
        {
            "cls": "v1s-answer",
            "glyph": "",
            "label": "Postgres",
            "effect": "what the API already uses",
        },
        {
            "cls": "v1s-answer",
            "glyph": "",
            "label": "SQLite",
            "effect": "one file, no server",
        },
        {"cls": "v1s-answer", "glyph": "", "label": "Redis", "effect": ""},
    ]
    src = STACK.read_text()
    assert 'btn(i === 0 ? "v1s-yes"' not in src


# --------------------------------------------------------------------------- #
# Held-back code (core/decision_kinds trust_card) on the phone
# --------------------------------------------------------------------------- #
def _trust_card(**kw):
    c = {
        "id": "c1",
        "kind": "setup",
        "headline": "acme/api wants to run its setup commands",
        "yes": {
            "label": "Approve and run",
            "effect": "Runs it now",
            "op": "yes",
            "careful": True,
        },
        "no": {"label": "Don't run", "effect": "Nothing of it runs", "op": "no"},
        "extras": [],
        "trust": {"id": "r1", "hash": "a" * 64, "kind": "setup"},
        "folds": [
            {"id": "text", "title": "What would run", "body": "npm ci", "exact": True}
        ],
    }
    c.update(kw)
    return c


def test_a_held_back_answer_names_the_hash_of_the_text_shown():
    card = json.dumps(_trust_card())
    assert stack(f"S.seenBody({card}, 'yes')") == {"hash": "a" * 64}
    assert stack(f"S.seenBody({card}, 'no')") == {"hash": "a" * 64}
    assert stack(f"S.seenBody({card}, 'open')") == {}


def test_a_held_back_card_is_answered_by_a_tap_never_a_swipe():
    card = json.dumps(_trust_card())
    f = stack(f"S.face({card}, false)")
    assert f["exact"] is True and f["careful"] is True
    for d in ("right", "left"):
        assert stack(f"S.act(S.face({card}, false), {json.dumps(d)})") == {
            "act": "none"
        }
    assert "What would run" in stack(f"S.hint(S.face({card}, false))")


def test_a_held_back_request_with_no_text_has_no_approve():
    card = json.dumps(
        _trust_card(yes=None, trust={"id": "", "hash": "", "kind": "command"})
    )
    f = stack(f"S.face({card}, false)")
    assert f["yes"] is None and f["no"]["label"] == "Don't run"


def test_the_exact_text_scrolls_inside_the_card_on_the_phone():
    css = (STACK.parent / "mobile.css").read_text()
    rule = css[css.index("html.v1 .v1s-exact {") :].split("}", 1)[0]
    assert "overflow: auto" in rule and "max-width: 100%" in rule
    assert "white-space: pre" in rule
    assert '.v1s-card[data-kind="setup"] .v1s-fold { min-height: 44px; }' in css


# --------------------------------------------------------------------------- #
# Open work's It works: a quiet button beside Yes, not under More, no cross
# --------------------------------------------------------------------------- #
def _live(**kw):
    base = {
        "id": "w-1",
        "kind": "live_check",
        "subject": "webhook-retry",
        "session": {"title": "webhook-retry"},
        "yes": {
            "label": "Try again",
            "effect": "Tries to give it your note again",
            "op": "yes",
        },
        "no": None,
        "extras": [
            {"label": "It works", "op": "works"},
            {"label": "Set it aside", "op": "set_aside"},
        ],
    }
    base.update(kw)
    return base


def test_it_works_is_beside_yes_not_under_more():
    f = stack(f"S.face({json.dumps(_live())}, false)")
    assert [x["label"] for x in f["beside"]] == ["It works"]
    assert [x["op"] for x in f["extras"]] == ["set_aside"]
    assert f["no"] is None and f["yes"]["label"] == "Try again"
    # A swipe is still only Yes: It works is a press, never a swipe.
    assert stack(f"S.hint(S.face({json.dumps(_live())}, false))") == (
        "Swipe \u2192 Try again \u00b7 \u2191 next"
    )
    assert stack(f"S.act(S.face({json.dumps(_live())}, false), 'left')") == {
        "act": "none"
    }


def test_works_on_another_kind_stays_where_it_was():
    card = _live(kind="review", extras=[{"label": "It works", "op": "works"}])
    f = stack(f"S.face({json.dumps(card)}, false)")
    assert f["beside"] == [] and [x["op"] for x in f["extras"]] == ["works"]


def test_it_works_draws_quiet_beside_yes_in_the_bar():
    """The bar the page paints: It works left of Try again, no glyph, the
    quiet class; the card's More holds only Set it aside."""
    css = (STACK.parent / "mobile.css").read_text()
    assert "html.v1 .v1s-btn.v1s-beside" in css
    assert "background: transparent" in css.split(".v1s-btn.v1s-beside", 1)[1][:120]
    src = STACK.read_text()
    bar = src[src.index("  function thumbs(") :]
    bar = bar[: bar.index("\n  }\n")]
    assert bar.index("f.beside.forEach") < bar.index("if (f.yes) {")
    assert 'btn("v1s-beside", "",' in bar


def test_a_card_reads_top_to_bottom_project_headline_paragraph_answers_then_if_no_answer():
    """Needs you reworked (w152), on the phone too: the project line (name,
    which point, what waits behind it), the headline that is the question
    itself, the one paragraph, the answers with the agent's pick marked, and
    "If you don't answer" last; a card with none of the new fields (an older
    computer's) draws neither line."""
    choice = _card(
        kind="choice",
        cid="q1",
        glyph="k-question",
        headline="A4 or US Letter for the invoice PDF?",
        story="The PDF invoice is laid out and 14 of 20 tests pass.",
        yes=None,
        no=None,
        extras=[],
        folds=[
            {
                "id": "details",
                "title": "Details",
                "body": "Repo: acme-web\nBranch: feat/pdf",
            }
        ],
        project={
            "id": "p-inv",
            "name": "Invoice export",
            "proposed": True,
            "statement": {
                "id": "s5",
                "n": 5,
                "of": 6,
                "text": "Each invoice can be downloaded as a PDF",
            },
            "behind": "Sam's sign-off waits behind it.",
        },
        if_no_answer={
            "text": "Nothing happens, it waits. Point 5 waits with it, and so does Sam."
        },
        choice={
            "options": [
                {
                    "key": "1",
                    "label": "A4",
                    "op": "pick_1",
                    "desc": "Finishes the 6 tests on A4.",
                },
                {
                    "key": "2",
                    "label": "US Letter",
                    "op": "pick_2",
                    "desc": "The same, on US Letter.",
                },
            ]
        },
        answer={
            "shape": "question",
            "title": "A4 or US Letter for the invoice PDF?",
            "what": {},
            "steps": None,
            "multi": False,
            "review": [],
            "answers": [
                {
                    "n": "1",
                    "key": "1",
                    "label": "A4",
                    "says": "Finishes the 6 tests on A4.",
                    "kind": "choice",
                    "field": None,
                    "checked": None,
                    "pick": True,
                },
                {
                    "n": "2",
                    "key": "2",
                    "label": "US Letter",
                    "says": "The same, on US Letter.",
                    "kind": "choice",
                    "field": None,
                    "checked": None,
                    "pick": False,
                },
            ],
        },
    )
    old = _card(cid="p2")
    got = screen(
        _body(choice, old),
        "S.open(); await tick(); await tick();\n"
        "const card = all(home, cls('v1s-card'))[0];\n"
        "const order = [];\n"
        "all(card, (n) => /^v1s-(project|hl|story|ab|if-no)$/.test(n.className.split(' ')[0])).forEach((n) => order.push(n.className.split(' ')[0]));\n"
        "const out = { order, project: all(card, cls('v1s-project'))[0].textContent, hl: all(card, cls('v1s-hl'))[0].textContent,\n"
        "  titles: all(card, cls('v1s-ab-title')).length, picks: all(home, cls('v1s-pick')).map((n) => n.textContent),\n"
        "  ifno: all(card, cls('v1s-if-no'))[0].textContent, folds: all(card, cls('v1s-fold')).length };\n"
        "all(home, cls('v1s-notnow'))[0].fire('click'); await tick(); await tick();\n"
        "const next = all(home, cls('v1s-card'))[0];\n"
        "out.oldProject = all(next, cls('v1s-project')).length; out.oldIfNo = all(next, cls('v1s-if-no')).length; out.next = next.getAttribute('data-card');\n"
        "done(out);",
    )
    assert got["order"] == ["v1s-project", "v1s-hl", "v1s-story", "v1s-ab", "v1s-if-no"]
    # One quiet line: what waits behind it is in "If you don't answer",
    # which here names what waits already.
    assert got["project"] == (
        "Invoice export \u00b7 proposed point 5 of 6: \u201cEach invoice can be downloaded as a PDF\u201d"
    )
    assert got["hl"] == "A4 or US Letter for the invoice PDF?"
    assert got["titles"] == 0  # the question is said once: the headline
    assert got["picks"] == ["the agent's pick"]
    assert got["folds"] == 0  # Details under a question helps nobody decide
    assert (
        got["ifno"]
        == "If you don't answer: Nothing happens, it waits. Point 5 waits with it, and so does Sam."
    )
    assert got["next"] == "p2"
    assert got["oldProject"] == 0 and got["oldIfNo"] == 0


def test_what_nobody_checked_is_said_by_name_on_the_phone():
    """A card to check names each claim nobody checked in one line (w152),
    the desktop's words."""
    got = node(
        "const S = require(%s);\n"
        "process.stdout.write(JSON.stringify([S.uncheckedLine({ checks: [{ name: 'CHANGELOG.md has a 1.4.0 section.' }, { name: 'ok', passed: true }, { name: 'Dates read 29 Dec' }] }), S.uncheckedLine({ checks: [{ name: 'ok', passed: true }] })]));"
        % json.dumps(str(STACK))
    )
    assert got == [
        "Not checked yet: CHANGELOG.md has a 1.4.0 section; Dates read 29 Dec.",
        "",
    ]


def test_a_card_to_check_keeps_how_far_yes_goes_in_details_on_the_phone():
    """As on the desktop (w152): with no failed check, After Yes is in the
    shut Details, and "0✓ 0✗" is not counted once "Not checked yet" says it.
    A failed check keeps everything in view."""
    c = _check_card()
    c["review"]["checks"] = [{"name": "Every entry links its PR", "passed": None}]
    c["folds"] = [
        {
            "id": "did",
            "title": "What it did",
            "counts": "0\u2713 0\u2717",
            "body": "\u00b7 Every entry links its PR",
        },
        {"id": "details", "title": "Details", "body": "Repo: acme-web"},
    ]
    bad = json.loads(json.dumps(c))
    bad["id"] = "c2"
    bad["review"]["checks"] = [{"name": "Totals add up", "passed": False}]
    script = (
        "S.open(); await tick(); await tick();\n"
        "const card = () => all(home, cls('v1s-card'))[0];\n"
        "const out = { shut: all(card(), cls('v1s-far')).length, counts: all(card(), cls('v1s-counts')).map((n) => n.textContent) };\n"
        "all(card(), cls('v1s-fold')).filter((b) => b.textContent.indexOf('Details') >= 0)[0].fire('click'); await tick();\n"
        "out.open = all(card(), cls('v1s-far')).length;\n"
        "done(out);"
    )
    assert screen(_body(c), script) == {"shut": 0, "counts": [], "open": 1}
    got = screen(_body(bad), script)
    assert got["shut"] == 1


def test_a_failed_stop_on_the_phone_keeps_the_runners_line_in_a_fold():
    """The failed check (w152): once the paragraph says the cause in plain
    words, the headline stops at "failed" and the raw line is under What it
    said. A paragraph that says no cause keeps the server's headline."""
    raw = "exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed"
    c = _card(
        kind="failed_stop",
        band="trouble",
        headline="\u201cRun the tests\u201d failed: " + raw,
        look_at={"text": raw},
        story="It was asked to fix the flaky test. \u201cRun the tests\u201d, stop 1 of 2 of \u201cFix the flaky test\u201d, failed: 2 of 43 tests fail, in src/App.test.tsx.",
        folds=[{"id": "details", "title": "Details", "body": "Repo: acme-web"}],
    )
    old = json.loads(json.dumps(c))
    old["story"] = "It was asked to fix the flaky test."
    script = (
        "S.open(); await tick(); await tick();\n"
        "const card = () => all(home, cls('v1s-card'))[0];\n"
        "const out = { hl: all(card(), cls('v1s-hl'))[0].textContent, folds: all(card(), cls('v1s-fold')).map((b) => b.textContent.trim()) };\n"
        "const said = all(card(), cls('v1s-fold')).filter((b) => b.textContent.indexOf('What it said') >= 0)[0];\n"
        "if (said) { said.fire('click'); await tick(); out.body = all(card(), cls('v1s-foldbody'))[0].textContent; }\n"
        "done(out);"
    )
    assert screen(_body(c), script) == {
        "hl": "\u201cRun the tests\u201d failed",
        "folds": ["What it said", "Details"],
        "body": raw,
    }
    got = screen(_body(old), script)
    assert got["hl"] == "\u201cRun the tests\u201d failed: " + raw
    assert got["folds"] == ["Details"]


def test_the_finish_line_card_on_the_phone_lists_its_points_and_opens_it_to_change():
    """The finish_line card (w152): its points, each with what proves it;
    "Let's change it…" opens the finish line on the page and answers
    nothing; the project line that only says the header's name is left out."""
    c = _card(
        kind="finish_line",
        band="to_check",
        session=None,
        subject="Invoice export",
        headline="Is this the finish line?",
        finish_line={
            "project_id": "p-inv",
            "name": "Invoice export",
            "hash": "#projects/p-inv/finish-line",
            "statements": [
                {
                    "id": "s1",
                    "n": 1,
                    "text": "Finance can download a month of invoices as one CSV",
                    "proof_kinds": ["merged", "checked_live"],
                },
                {
                    "id": "s2",
                    "n": 2,
                    "text": "Each invoice can be downloaded as a PDF",
                    "proof_kinds": ["you_said"],
                },
            ],
        },
        project={
            "id": "p-inv",
            "name": "Invoice export",
            "proposed": True,
            "statement": None,
            "behind": "",
        },
        yes={
            "label": "Sounds good",
            "effect": "Agrees to these points as the finish line",
            "op": "yes",
        },
        no={
            "label": "Let\u2019s change it\u2026",
            "effect": "Opens the finish line to change it; nothing is agreed",
            "op": "no",
            "note_required": False,
        },
    )
    got = screen(
        _body(c),
        "global.location = { assign: (u) => { made.went = u; } };\n"
        "S.open(); await tick(); await tick();\n"
        "const card = all(home, cls('v1s-card'))[0];\n"
        "const out = { points: all(card, cls('v1s-finish-item')).map((n) => n.textContent), project: all(card, cls('v1s-project')).length };\n"
        "all(home, (n) => n.tagName === 'BUTTON' && n.textContent.indexOf('change it') >= 0)[0].fire('click'); await tick();\n"
        "out.went = made.went || ''; out.posts = made.posts.length;\n"
        "done(out);",
    )
    assert got == {
        "points": [
            "Finance can download a month of invoices as one CSVProof: merged, checked live",
            "Each invoice can be downloaded as a PDFProof: you say it works",
        ],
        "project": 0,
        "went": "/#projects/p-inv/finish-line",
        "posts": 0,
    }


# --------------------------------------------------------------------------- #
# A card the address names always ends on top (the iPhone helper's race: a
# #card=<id> within a second of answering the card before it)
# --------------------------------------------------------------------------- #
_HELD_POST = (
    # The answer's reply waits until the script lets it go.
    "let letGo = null;\n"
    "const old = global.fetch;\n"
    "global.fetch = (u, init) => init && init.method === 'POST'\n"
    "  ? (made.posts.push({ url: u }), new Promise((r) => { letGo = () => r({ status: 200,\n"
    "      json: () => Promise.resolve({ ok: true, effect: 'Runs this one command' }) }); }))\n"
    "  : old(u, init);\n"
    "made.back = 0;\n"
    "global.MindFlockThread = { back: () => { made.back += 1; return true; } };\n"
    "const at = () => (all(home, cls('v1s-card'))[0] || { getAttribute: () => null }).getAttribute('data-card');\n"
)


def _three():
    a = _card(cid="a1")
    b = _card(cid="b2")
    b["session"] = dict(b["session"], title="billing-export")
    c = _card(cid="c3")
    c["session"] = dict(c["session"], title="csv-polish")
    return _body(a, b, c)


def test_a_card_linked_while_an_answer_is_on_its_way_is_the_one_on_top():
    got = screen(
        _three(),
        _HELD_POST + "S.open('a1'); await tick(); await tick();\n"
        "swipeOn(S, 160, 0); await tick();\n"
        "S.open({ id: 'c3', session: 'c3', link: true }); await tick();\n"
        "BODY = { count: 2, cards: [BODY.cards[1], BODY.cards[2]] };\n"
        "letGo(); await tick(); await tick(); await tick();\n"
        "done({ posts: made.posts, open: S.isOpen(), at: at(), back: made.back });",
    )
    assert got["posts"] == [{"url": "/api/decisions/a1/yes"}]
    # Not b2 (the next of its group): the card the address named.
    assert got == dict(got, open=True, at="c3", back=0)


def test_a_card_linked_while_home_s_card_answer_is_on_its_way_stays_over_home():
    """The card before it was opened from Home's card (its sheet): its
    answer used to close the stack for Home, and Home covered the new card."""
    got = screen(
        _three(),
        _HELD_POST + "const host = new Node('div'); home.appendChild(host);\n"
        "S.inline(host, 'api-auth', () => {}); await tick(); await tick();\n"
        "const no = byText(host, 'v1s-btn', 'No thanks'); no.fire('click'); await tick();\n"
        "const sheet = all(home, cls('v1s-sheet'))[0];\n"
        "const ta = all(sheet, cls('v1s-note'))[0]; ta.value = 'not now'; ta.fire('input');\n"
        "all(sheet, cls('v1s-sh-send'))[0].fire('click'); await tick();\n"
        "const opened = S.isOpen();\n"
        "S.open({ id: 'c3', session: 'c3', link: true }); await tick();\n"
        "BODY = { count: 2, cards: [BODY.cards[1], BODY.cards[2]] };\n"
        "letGo(); await tick(); await tick(); await tick();\n"
        "done({ opened, posts: made.posts, open: S.isOpen(), at: at(), back: made.back });",
    )
    assert got["opened"] is True and got["posts"] == [{"url": "/api/decisions/a1/no"}]
    assert got == dict(got, open=True, at="c3", back=0)


def test_a_needs_you_address_names_its_card_too():
    got = stack("""[
      "#needs-you/ask%3Aapi-auth", "#needs-you/c1", "#needs-you/away",
      "#needs-you/away/failed", "#needs-you", "#needs-you/c1/x",
    ].map(S.linkCard)""")
    assert got == ["ask:api-auth", "c1", "", "", "", ""]


def test_mobile_js_opens_a_link_as_a_link():
    js = (STATIC / "mobile.js").read_text(encoding="utf-8")
    assert "window.MindFlockStack.open({ id: id, session: id, link: true });" in js


def test_no_card_asks_the_project_question_on_the_phone():
    """Judge fault 12: "New project: <name>? · Make it · No" sat above every
    decision. It is asked on Projects only; a card that still carries an old
    server's offer draws none."""
    offer = {"offer_id": "o1", "name": "Invoice export"}
    got = screen(
        _body(_card(cid="p1", project_offer=offer)),
        "S.open(); await tick(); await tick();\n"
        "const card = all(home, cls('v1s-card'))[0];\n"
        "done({ offer: all(card, cls('v1s-offer')).length, words: card.textContent.indexOf('New project') });",
    )
    assert got == {"offer": 0, "words": -1}
    assert "project_offer" not in STACK.read_text()


def test_an_answer_given_anywhere_takes_its_card_off_the_phones_stack_now():
    """F3 (the live run): the server's list drops an answered card 1.3-3.3 s
    late and the stack read it every 4 s, so the phone kept showing an ask
    answered on the desktop. session.answered (mobile.js) now takes that
    session's waiting card off at once and keeps it off while the server
    still lists it (Home's rule); a newer card, with a new id, shows."""
    got = stack(
        "S.dropAnswered({count: 2, counts: {blocked: 2}, cards: [{id: 'a', band: 'blocked'}, {id: 'b', band: 'blocked'}]}, {a: 1000}, 2000)"
    )
    assert got == {
        "count": 1,
        "counts": {"blocked": 1},
        "cards": [{"id": "b", "band": "blocked"}],
    }
    # Held at most 15 s: then the server's list is believed again.
    got = stack(
        "S.dropAnswered({cards: [{id: 'a', band: 'blocked'}]}, {a: 1000}, 17000).cards.length"
    )
    assert got == 1
    first = _card(cid="p1")
    other = _card(cid="p2")
    other["session"] = dict(other["session"], title="csv-export")
    got = screen(
        _body(first, other),
        "S.open(); await tick(); await tick();\n"
        "const shown = () => (all(home, cls('v1s-card'))[0] || { getAttribute: () => '' }).getAttribute('data-card');\n"
        "const out = { before: shown() };\n"
        "S.answered('api-auth'); await tick(); await tick();\n"
        "out.after = shown();\n"
        "done(out);",
    )
    assert got["before"] == "p1"
    assert got["after"] == "p2"  # the server still lists p1: held off
    src = (ROOT / "backend/web/static/mobile.js").read_text()
    assert "window.MindFlockStack.answered(title)" in src
    assert 'if (f && f.event === "decisions.changed") decisionsChanged();' in src
    changed = src[src.index("  function decisionsChanged() {") :][:400]
    assert "window.MindFlockStack.refresh();" in changed


def test_finished_work_in_a_shared_folder_has_no_commit_on_the_phone():
    """A finished card the server sends with no Yes (another session shares
    its folder, w152): the phone draws no Commit button, says why, and a
    right swipe sends nothing."""
    line = (
        "MindFlock can't commit it by itself: invoice-pdf works in this same "
        "folder, and a commit here would hold both sessions' work."
    )
    fin = _card(
        kind="finished",
        cid="f1",
        band="to_check",
        headline="Export invoices as CSV: 3 files changed, not committed yet",
        yes=None,
        look_at={"text": line},
        no={
            "label": "Not yet\u2026",
            "effect": "The agent gets your why",
            "op": "no",
            "note_required": True,
        },
    )
    got = screen(
        _body(fin),
        "S.open(); await tick(); await tick();\n"
        "const out = { btns: all(home, cls('v1s-btn')).map((b) => b.textContent),\n"
        "  text: all(home, cls('v1s-card'))[0].textContent };\n"
        "swipeOn(S, 160, 0); await tick(); await tick();\n"
        "out.posts = made.posts.slice();\n"
        "done(out);",
    )
    assert not any("Commit" in b for b in got["btns"])
    assert any(b.startswith("Not yet\u2026") for b in got["btns"])
    assert line in got["text"]
    assert "Commit" not in got["text"]
    assert got["posts"] == []


# --------------------------------------------------------------------------- #
# A list change never rebuilds the card on top when it is the same ask (the
# iPhone live walk: "10 need you" → "11 need you" between the card opening
# and the press; the card was drawn again, the tap landed mid-redraw and was
# lost: the same card stayed, no toast)
# --------------------------------------------------------------------------- #
_SAME_ELEMENT_CLICK = (
    # A browser fires click on the element the press went down on only if
    # the finger comes up on that same element; a button drawn again in
    # between is another element, and the click goes nowhere.
    "const press = (find, between) => { const down = find(); down.fire('pointerdown');\n"
    "  return Promise.resolve(between()).then(() => { const up = find();\n"
    "    if (up === down) up.fire('click'); return up === down; }); };\n"
    "const yesBtn = () => byText(home, 'v1s-btn', 'Sure, just this once');\n"
)


def test_a_list_change_between_press_and_release_still_sends_the_answer_once():
    a = _card(cid="a1")
    b = _card(cid="b2")
    b["session"] = dict(b["session"], title="billing-export")
    got = screen(
        _body(a, b),
        _SAME_ELEMENT_CLICK
        + "S.open('a1'); await tick(); await tick(); await tick();\n"
        "const before = all(home, cls('v1s-card'))[0];\n"
        "const same = await press(yesBtn, async () => {\n"
        "  const c = Object.assign({}, BODY.cards[0], { age_text: '1 min ago' });\n"
        "  const n = Object.assign({}, BODY.cards[1], { id: 'n3' });\n"
        "  BODY = { count: 3, counts: {}, parts: '', cards: [c, BODY.cards[1], n] };\n"
        "  S.refresh(); await tick(); await tick();\n"
        "});\n"
        "await tick(); await tick();\n"
        "done({ same, posts: made.posts.map((p) => p.url), card: before === all(home, cls('v1s-card'))[0] || 'answered',\n"
        "  age: (all(home, cls('v1s-age'))[0] || {}).textContent || '' });",
    )
    assert got["same"] is True  # the button under the finger was not redrawn
    assert got["posts"] == ["/api/decisions/a1/yes"]  # sent, once


def test_the_same_ask_keeps_its_card_and_updates_its_age_and_count_in_place():
    a = _card(cid="a1")
    got = screen(
        _body(a),
        "S.open('a1'); await tick(); await tick();\n"
        "const card = all(home, cls('v1s-card'))[0], btn = all(home, cls('v1s-btn'))[0];\n"
        "const c = Object.assign({}, BODY.cards[0], { age_text: '1 min ago' });\n"
        "const n = Object.assign({}, BODY.cards[0], { id: 'n2', headline: 'Wants to run: make' });\n"
        "BODY = { count: 2, counts: {}, parts: '', cards: [c, n] };\n"
        "S.refresh(); await tick(); await tick();\n"
        "const out = { card: card === all(home, cls('v1s-card'))[0], btn: btn === all(home, cls('v1s-btn'))[0],\n"
        "  age: all(home, cls('v1s-age'))[0].textContent, of: all(home, cls('v1s-of'))[0].textContent };\n"
        # Another question on the same card id: drawn again.
        "BODY = { count: 2, counts: {}, parts: '', cards: [Object.assign({}, c, { headline: 'Wants to run: rm -rf dist' }), n] };\n"
        "S.refresh(); await tick(); await tick();\n"
        "out.redrawn = card !== all(home, cls('v1s-card'))[0];\n"
        "out.hl = all(home, cls('v1s-hl'))[0].textContent;\n"
        "done(out);",
    )
    assert got["card"] is True and got["btn"] is True
    assert got["age"] == "\u00b7 1 min ago"
    assert got["of"] == "2 need you"
    assert got["redrawn"] is True and "rm -rf dist" in got["hl"]


def _files_card():
    return _card(
        kind="review",
        cid="r1",
        band="to_check",
        headline="Drafted the release notes",
        folds=[{"id": "files", "title": "Files", "counts": "1 file"}],
        review={"files": [{"path": "notes/release.md", "added": 12, "removed": 3}]},
    )


_OPEN_FILES = """
  S.open();
  await tick();
  const fold = all(home, (n) => cls("v1s-fold")(n) && n.textContent.includes("Files"))[0];
  fold.fire("click");
  await tick();
  const row = byText(home, "v1s-file-all", "All changes");
"""


def test_a_cards_open_files_end_with_one_row_to_the_whole_diff():
    """The card's face gets no Diff button of its own: its files fold, once
    open, ends with the session's whole diff (mobile.js's diff hook, the
    desktop's Diff tab), one press."""
    got = node(
        FAKE_DOM
        + f"global.MindFlockFlock = require({json.dumps(str(FLOCK))});\n"
        + f"global.MindFlockHome = require({json.dumps(str(HOME))});\n"
        + f"const S = require({json.dumps(str(STACK))});\n"
        + f"BODY = {json.dumps(_body(_files_card()))};\n"
        + "S.mount(home, { name: (t) => t, open: (t) => {}, diff: (t) => { made.diff = t; } });\n"
        + "const done = (o) => process.stdout.write(JSON.stringify(o), () => process.exit(0));\n"
        + "(async () => {\n"
        + "  S.open(); await tick();\n"
        + "  const before = all(home, cls('v1s-file-all')).length;\n"
        + _OPEN_FILES
        + "  row.fire('click');\n"
        + "  done({ before, text: row.textContent, diff: made.diff || null, tall: row.style.minHeight });\n"
        + "})().catch((e) => { console.error(e); process.exit(1); });\n"
    )
    assert got["before"] == 0  # not on the card's face
    assert got["text"] == "All changes, as on the desktop's Diff tab"
    assert got["diff"] == "api-auth"
    assert got["tall"] == "44px"


def test_with_no_diff_hook_the_open_files_have_no_such_row():
    got = screen(
        _body(_files_card()),
        _OPEN_FILES + "  done({ row: !!row });",
    )
    assert got == {"row": False}


def test_back_names_the_screen_under_the_cards():
    # u10's walk: "‹ Home" over the sessions list (Home is the thread page).
    got = stack(
        "['home', 'projects', 'routes', 'notdone', 'list', 'away', ''].map(S.backName)"
    )
    assert got == [
        "Sessions",
        "Projects",
        "On a route",
        "Not done yet",
        "Your list",
        "While you were away",
        "Sessions",
    ]
    src = STACK.read_text()
    # Home stepped aside for the cards: back is Home.
    assert 'if (T && typeof T.away === "function" && T.away()) return "Home";' in src
    assert 'S.els.backText.nodeValue = " " + backWhere();' in src
