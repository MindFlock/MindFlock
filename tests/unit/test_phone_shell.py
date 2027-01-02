"""The phone page's 1.0 shell (T-090, SPEC §11): mobile-flock.js's 1.0 rules
and mobile-home.js's Home, run under node; the page's wiring read as text.

Whole-result checks with the answers written by hand: which page a link or
a stored choice opens, which state (icon, word) a session is in, the route
dots, the head's pills and status line, the Needs you block's lines, and the
Home a set of rows paints (in a small fake DOM: no browser here).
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
FLOCK = STATIC / "mobile-flock.js"
HOME = STATIC / "mobile-home.js"
HTML = STATIC / "mobile.html"
CSS = STATIC / "mobile.css"
MJS = STATIC / "mobile.js"
WORDS = ROOT / "frontend" / "src" / "words" / "words.json"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def node(code: str):
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def flock(expr: str):
    return node(
        f"const F = require({json.dumps(str(FLOCK))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )


# --------------------------------------------------------------------------- #
# Shared files: the tokens and the icons are the desktop's, stamped
# --------------------------------------------------------------------------- #
def test_the_phone_tokens_and_icons_are_the_desktops():
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "phone_shared.py")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert out.returncode == 0, out.stdout + out.stderr


def test_the_stamped_tokens_are_the_1_0_palette_for_the_1_0_page_only():
    css = CSS.read_text()
    stamp = css[css.index("/* tokens:begin") : css.index("/* tokens:end */")]
    # tokens.css's dark and light values, on html.v1 (not :root: the
    # classic layout keeps 0.24's palette for its release).
    assert "html.v1 {\n" in stamp and "html.v1.light {\n" in stamp
    for decl in (
        "--bg: #111214;",
        "--attn: #d4a64a;",
        "--danger: #d9644f;",
        "--done: #5ea97a;",
        "--fs-md: 13px;",
        "--r12: 12px;",
    ):
        assert decl in stamp, decl
    light = stamp[stamp.index("html.v1.light {") :]
    assert "--bg: #f4f4f5;" in light and "--attn: #a87410;" in light
    # After mobile.css's own html.light, so the 1.0 values win by order too.
    assert css.index("html.light {") < css.index("/* tokens:begin")


def test_the_1_0_rules_leave_the_classic_page_alone():
    """Every rule after the 1.0 marker is scoped to the 1.0 page (html.v1)
    or to an element only the 1.0 Home makes (.v1-*), so ?layout=classic
    shows 0.24's page as it was."""
    css = CSS.read_text()
    tail = css[css.index("/* tokens:end */") + len("/* tokens:end */") :]
    tail = re.sub(r"/\*.*?\*/", "", tail, flags=re.S)
    # #home-loop / #home-status: the 1.0 head's own elements, hidden on the
    # classic pages.
    ok = (
        "html.v1",
        ".v1-",
        "#home-loop",
        "#home-status",
        "@font-face",
        "@keyframes",
        "@media",
        "to ",
    )
    depth, buf, sels = 0, "", []
    for ch in tail:
        if ch == "{":
            if depth == 0:
                sels.append(buf.strip())
            depth += 1
            buf = ""
        elif ch == "}":
            depth -= 1
            buf = ""
        elif depth == 0:
            buf += ch
    assert sels, "no rules found"
    for sel in sels:
        for one in sel.split(","):
            one = one.strip()
            assert one.startswith(ok), sel


# --------------------------------------------------------------------------- #
# Which page
# --------------------------------------------------------------------------- #
LAYOUTS = [
    # (?layout=, stored mf_m_layout, page)
    ("", None, "v1"),
    ("", "flock", "v1"),  # 0.24's stored default: the default now
    ("", "v1", "v1"),
    ("", "classic", "one"),  # what 0.24 stored for its one-session page
    ("", "classic-home", "flock"),
    ("classic", None, "flock"),  # OD-34: today's layout, one release
    ("classic", "classic", "flock"),
    ("flock", None, "flock"),
    ("one", None, "one"),
    ("v1", "classic", "v1"),
    ("nonsense", "classic-home", "flock"),
]


@needs_node
def test_a_link_or_the_stored_choice_picks_the_page():
    got = flock(
        "[%s]"
        % ",".join(
            "F.layoutOf(%s, %s)" % (json.dumps(q), json.dumps(s)) for q, s, _ in LAYOUTS
        )
    )
    assert got == [want for _, _, want in LAYOUTS]
    # What ⋯ stores is read back as the same page.
    assert flock(
        '["v1","flock","one"].map(m => F.layoutOf("", F.layoutStored(m)))'
    ) == ["v1", "flock", "one"]


@needs_node
def test_the_first_paint_script_agrees_with_layoutOf():
    """mobile.html sets html.v1 before mobile.js runs: the same answer as
    layoutOf for every case (v1 there, and nowhere else)."""
    html = HTML.read_text()
    script = next(
        s
        for s in re.findall(r"<script>(.*?)</script>", html, re.S)
        if "mf_m_layout" in s
    )
    cases = json.dumps([[q, s] for q, s, _ in LAYOUTS])
    got = node(
        "const out = [];\n"
        f"for (const [q, s] of {cases}) {{\n"
        "  const cls = new Set();\n"
        "  const location = { search: q ? '?layout=' + q : '' };\n"
        "  const localStorage = { getItem: (k) => (k === 'mf_m_layout' ? s : null) };\n"
        "  const document = { documentElement: { classList: { add: (c) => cls.add(c) } } };\n"
        f"  (function () {{ {script} }})();\n"
        "  out.push(cls.has('v1'));\n"
        "}\n"
        "process.stdout.write(JSON.stringify(out));"
    )
    assert got == [want == "v1" for _, _, want in LAYOUTS]


def test_the_page_loads_the_home_between_the_rules_and_mobile_js():
    html = HTML.read_text()
    a, b, c = (
        html.index('<script src="/%s"></script>' % f)
        for f in ("mobile-flock.js", "mobile-home.js", "mobile.js")
    )
    assert a < b < c
    assert '<nav id="home-loop"' in html and '<div id="home-status"' in html


def test_an_answer_only_phone_can_load_the_home():
    from backend.web.core import phone_gate

    assert phone_gate.answer_only_allowed("http", "GET", "/mobile-home.js")


# --------------------------------------------------------------------------- #
# States, words, icons
# --------------------------------------------------------------------------- #
@needs_node
def test_the_state_words_and_icons_are_the_tables():
    table = json.loads(WORDS.read_text())
    words = {s["id"]: s["word"] for s in table["states"]}
    icons = {s["id"]: s["icon"] for s in table["states"]}
    got = flock("({w: F.STATE_WORD, i: F.STATE_ICON})")
    assert got["w"] == words
    assert got["i"] == icons


@needs_node
def test_each_session_is_one_state():
    cases = [
        ({"needs": "asking", "state": "needs_you"}, "asks"),
        ({"needs": "plan"}, "asks"),
        ({"needs": "approval"}, "asks"),
        ({"needs": "wait_for_me"}, "asks"),  # §5.3: waits for you at a stop
        ({"needs": "wait_for_me", "reason": "flight_paused"}, "paused"),
        ({"needs": "halted"}, "failed"),
        ({"needs": "broken"}, "failed"),
        ({"needs": "checks"}, "failed"),
        ({"needs": "ready"}, "review"),
        ({"needs": "behaviors"}, "review"),
        ({"offline": True, "state": "offline"}, "offline"),
        ({"state": "working"}, "working"),
        ({"state": "starting"}, "working"),
        ({"state": "verifying"}, "working"),
        ({"state": "limit"}, "waiting"),
        ({"state": "idle", "asleep": True}, "asleep"),
        ({"state": "idle", "landed": True}, "landed"),
        ({"state": "idle", "checkable": True}, "review"),
        ({"state": "idle"}, "idle"),
        ({}, "idle"),
    ]
    got = flock("[%s]" % ",".join("F.stateOf(%s)" % json.dumps(s) for s, _ in cases))
    assert got == [want for _, want in cases]
    # The icon's one colour (frontend/src/icons/names.ts).
    assert flock(
        '["st-working","st-asks","st-failed","st-idle","st-landed"].map(F.iconTone)'
    ) == [
        "text",
        "attn",
        "danger",
        "muted",
        "done",
    ]


# --------------------------------------------------------------------------- #
# Route dots, pills, the status line, the block
# --------------------------------------------------------------------------- #
@needs_node
def test_a_route_is_dots():
    got = flock(
        "["
        'F.dots({id: "f", total: 5, cursor: 1, state: "running"}),'
        'F.dots({id: "f", total: 3, cursor: 2, state: "waiting_you"}),'
        'F.dots({id: "f", total: 3, cursor: 0, state: "paused"}),'
        'F.dots({id: "f", total: 2, cursor: 1, state: "halted"}),'
        'F.dots({id: "f", total: 12, cursor: 10, state: "running"}),'
        'F.dots({id: "f", total: 3, cursor: 3, state: "done"}),'
        "F.dots(null),"
        "F.dots({total: 3, cursor: 1})"
        "]"
    )
    assert got == [
        ["done", "now", "todo", "todo", "todo"],
        ["done", "done", "attn"],
        ["attn", "todo", "todo"],
        ["done", "fail"],
        ["done"] * 6 + ["now", "todo"],  # at most 8; the one it is on stays in view
        [],
        [],
        [],  # a worker's branch-only flight has no id: no route of its own
    ]


@needs_node
def test_the_head_says_the_loop_and_the_status_line():
    got = flock(
        "[F.loop({routes: 4, need: 8, projects: null}), F.loop({routes: 1, need: 1, projects: {n: 7, you: 3}}),"
        " F.loop({routes: 0, need: 0, projects: {n: 1, you: 0}})]"
    )
    # Update 3: Projects took Incoming's place, third (Incoming is under ⋯).
    # No count from the server yet: the pill says "Projects", no number.
    assert [p["text"] for p in got[0]] == ["4 on routes", "8 need you", "Projects"]
    assert got[0][1]["hot"] is True
    assert [p["text"] for p in got[1]] == ["1 on routes", "1 needs you", "7 projects"]
    assert got[1][2]["extra"] == "3 wait on you"
    assert got[2][1]["hot"] is False
    assert [p["text"] for p in got[2]] == ["0 on routes", "0 need you", "1 project"]
    assert got[2][2]["extra"] == ""


@needs_node
def test_a_group_waiting_to_be_sorted_shows_on_the_projects_pill():
    # u10: an offer waited behind "0 projects" with nothing pointing to it.
    got = flock(
        "[F.loop({routes: 0, need: 0, projects: {n: 0, you: 0, sort: 1}}),"
        " F.loop({routes: 0, need: 0, projects: {n: 2, you: 1, sort: 3}})]"
    )
    assert got[0][2]["text"] == "0 projects" and got[0][2]["extra"] == "1 to sort"
    # What waits on you comes first.
    assert got[1][2]["extra"] == "1 wait on you"
    assert flock(
        '[F.statusLine({working: 6, usage: {name: "Claude", pct: 42}}), F.statusLine({working: 0}),'
        ' F.statusLine({working: 1, usage: {name: "Claude", pct: 100}}),'
        ' F.statusLine({working: 1, usage: {name: "Claude", pct: null}})]'
    ) == [
        "6 working \u00b7 Claude 42% used",
        "0 working",
        # Said as what it is (judge 2, newcomer: "Claude 100%" read as a
        # riddle): the share USED, and words, never a dash, with no reading.
        "1 working \u00b7 Claude 100% used",
        "1 working \u00b7 Claude usage unknown",
    ]


@needs_node
def test_the_status_line_reads_usage_as_the_desktop_item_does():
    usage = {
        "providers": [
            {
                "name": "claude",
                "label": "Claude Code",
                "mode": "windowed",
                "window": {"session": {"percent_used": 80}},
            },
            {"name": "codex", "label": "Codex", "mode": "windowed", "window": None},
            {
                "name": "aider",
                "label": "Aider",
                "mode": "metered",
                "window": {"percent_used": 99},
            },
        ],
        "pools": {
            "claude": {
                "accounts": [
                    {"id": "a", "reading": {"session": {"percent_used": 100}}},
                    {"id": "b", "reading": {"session": {"percent_used": 41.6}}},
                    {
                        "id": "c",
                        "left_out": True,
                        "reading": {"session": {"percent_used": 2}},
                    },
                    {
                        "id": "d",
                        "cooling_until": 2e9,
                        "reading": {"session": {"percent_used": 5}},
                    },
                ]
            }
        },
    }
    out = {
        "providers": [
            {"name": "claude", "label": "Claude", "mode": "windowed", "window": None}
        ],
        "pools": {
            "claude": {
                "accounts": [
                    {"id": "a", "cooling_until": 2e9},
                    {"id": "b", "reading": {"percent_used": 100}},
                ]
            }
        },
    }
    weekly = {
        "providers": [
            {
                "name": "codex",
                "label": "Codex",
                "mode": "windowed",
                "window": {"window_kind": "weekly", "weekly": {"percent_used": 30}},
            }
        ]
    }
    got = flock(
        f"[F.usageTop({json.dumps(usage)}, 1e9), F.usageTop({json.dumps(out)}, 1e9),"
        f" F.usageTop({json.dumps(weekly)}), F.usageTop({{providers: []}}), F.usageTop(null)]"
    )
    assert got == [
        # The account with the most room that is not out or left out; Codex
        # has not started its window (0%); Aider pays per use (not a window).
        {"name": "Claude", "pct": 42},
        {"name": "Claude", "pct": 100},  # every account out
        {"name": "Codex", "pct": 30},
        None,
        None,
    ]


@needs_node
def test_the_block_says_the_groups_and_the_first_one():
    got = flock(
        "[F.groupsLine({blocked: 5, trouble: 3, to_check: 3, yours: 1}), F.groupsLine({blocked: 0, to_check: 2}),"
        ' F.groupsLine({}), F.firstLine({session: {title: "docs-refresh"}, headline: "Rewrote the guide\\n for you"}),'
        ' F.firstLine({session: {title: "t1"}, headline: "Asks"}, t => "Nice name"),'
        ' F.firstLine({session: null, subject: "Nightly report", headline: "Did not start"}), F.firstLine(null)]'
    )
    assert got == [
        "5 waiting \u00b7 3 stopped \u00b7 3 to check \u00b7 1 from your list",
        "2 to check",
        "",
        "First: docs-refresh: Rewrote the guide for you",
        "First: Nice name: Asks",
        "First: Nightly report: Did not start",
        "",
    ]


# --------------------------------------------------------------------------- #
# The Home itself, painted into a small fake DOM
# --------------------------------------------------------------------------- #
FAKE_DOM = r"""
const made = { html: [] };
function Node(tag, ns) {
  this.tagName = String(tag).toUpperCase(); this.ns = ns || ""; this.childNodes = []; this.parentNode = null;
  this.attrs = {}; this.listeners = {}; this.style = {}; this._text = ""; this.className = "";
  const self = this;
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
Node.prototype.addEventListener = function (t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); };
Node.prototype.fire = function (t) { (this.listeners[t] || []).forEach((f) => f({ preventDefault() {}, clientX: 0, clientY: 0, key: "" })); };
Object.defineProperty(Node.prototype, "textContent", {
  get() { return this.tagName === "#TEXT" ? this._text : this.childNodes.map((c) => c.textContent).join(""); },
  set(v) { this.childNodes = []; if (this.tagName === "#TEXT") this._text = String(v); else if (String(v)) this.appendChild(text(String(v))); },
});
Object.defineProperty(Node.prototype, "innerHTML", {
  set(v) { made.html.push({ tag: this.tagName, ns: this.ns, cls: this.attrs["class"] || "", v: String(v) }); },
});
function text(v) { const n = new Node("#text"); n._text = v; return n; }
function all(n, pred, out) { out = out || []; if (pred(n)) out.push(n); n.childNodes.forEach((c) => all(c, pred, out)); return out; }
const cls = (c) => (n) => (" " + n.className + " ").includes(" " + c + " ");
global.document = {
  createElement: (t) => new Node(t),
  createElementNS: (ns, t) => new Node(t, ns),
  createTextNode: (v) => text(v),
};
global.window = {};
global.fetch = () => new Promise(() => {});
"""


def home_run(body: str):
    return node(
        FAKE_DOM
        + f"require({json.dumps(str(FLOCK))});\n"
        + f"const H = require({json.dumps(str(HOME))});\n"
        + body
    )


ROWS = [
    {
        "title": "api-auth",
        "group": "working",
        "state": "working",
        "detail": "",
        "line": "Add password reset",
        "dots": ["done", "now", "todo"],
        "route": "Ship it \u00b7 Step 2 of 3 \u00b7 Push",
    },
    {
        "title": "usage",
        "group": "waiting",
        "state": "waiting",
        "detail": "",
        "line": "Monthly report",
        "dots": [],
        "route": "",
    },
    {
        "title": "docs",
        "group": "needs",
        "state": "asks",
        "detail": "Look over the guide",
        "line": "Rewrite the guide",
        "dots": ["attn", "todo"],
        "route": "Docs review \u00b7 Step 1 of 2",
    },
    {
        "title": "db",
        "group": "quiet",
        "state": "offline",
        "detail": "",
        "line": "Migrate invoices",
        "dots": [],
        "route": "",
    },
    {
        "title": "<img src=x onerror=alert(1)>",
        "group": "quiet",
        "state": "idle",
        "detail": "",
        "line": "<b>bold</b>",
        "dots": [],
        "route": "",
    },
]


@needs_node
def test_the_home_leads_with_what_needs_you_then_working_and_quiet():
    decisions = {
        "count": 5,
        "counts": {"blocked": 2, "trouble": 1, "to_check": 1, "yours": 1},
        "cards": [
            {
                "id": "c1",
                "session": {"title": "docs"},
                "headline": "Rewrote the getting-started guide",
            }
        ],
    }
    got = home_run(
        "const loop = new Node('nav'), status = new Node('div'), list = new Node('div');\n"
        "const opened = [], pressed = [];\n"
        "H.mount({ loop, status, list }, { name: (t) => t === 'docs' ? 'docs-refresh' : t, open: (t) => opened.push(t), press: (t) => pressed.push(t) });\n"
        f"global.fetch = (u) => Promise.resolve({{ ok: true, json: () => Promise.resolve(u === '/api/decisions' ? {json.dumps(decisions)} : {{ providers: [{{ name: 'claude', label: 'Claude', mode: 'windowed', window: {{ session: {{ percent_used: 42 }} }} }}] }}) }});\n"
        "H.refresh(true);\n"
        "setTimeout(() => {\n"
        f"  H.paint({{ loaded: true, settling: false, rows: {json.dumps(ROWS)} }});\n"
        "  const rows = all(list, cls('v1-row'));\n"
        "  rows[0].fire('click');\n"
        "  const out = {\n"
        "    loop: all(loop, cls('v1-pill')).map((p) => p.textContent),\n"
        "    hot: all(loop, cls('v1-hot')).map((p) => p.textContent),\n"
        "    status: status.textContent,\n"
        "    block: all(list, cls('v1-block'))[0].childNodes.map((c) => c.textContent),\n"
        "    heads: all(list, cls('v1-group-head')).map((h) => h.textContent),\n"
        "    rows: rows.map((r) => ({ title: r.getAttribute('data-title'), text: r.textContent, label: r.getAttribute('aria-label'),\n"
        "      tip: all(r, cls('v1-st'))[0].title, dots: all(r, cls('v1-dot')).map((d) => d.className) })),\n"
        "    opened,\n"
        "    html: made.html,\n"
        "  };\n"
        "  process.stdout.write(JSON.stringify(out));\n"
        "}, 20);\n"
    )
    # The head: the loop as three pills (the need-you one amber) and the
    # status line, from the server's count (the page counts nothing).
    # Two on a route: api-auth, and docs (in the block, not a row).
    assert got["loop"] == ["2 on routes", "5 need you", "Projects"]
    assert got["hot"] == ["5 need you"]
    assert got["status"] == "1 working \u00b7 Claude 42% used"
    # The block: the count, its groups, the first one (by its name), the button.
    assert got["block"] == [
        "5 need you",
        "2 waiting \u00b7 1 stopped \u00b7 1 to check \u00b7 1 from your list",
        "First: docs-refresh: Rewrote the getting-started guide",
        "Go through them",
    ]
    # Working, Waits, Quiet: the one that needs you is in the block. The
    # table's words (judge finding 4: it said "Waiting to start").
    assert got["heads"] == ["Working", "Waits", "Quiet"]
    assert [r["title"] for r in got["rows"]] == [
        "api-auth",
        "usage",
        "db",
        "<img src=x onerror=alert(1)>",
    ]
    # A row is its name and its task: no state word, no running time; the
    # word is the icon's label and the row's aria label.
    words = json.loads(WORDS.read_text())["states"]
    for r in got["rows"]:
        for w in words:
            assert w["word"] not in r["text"], (w["word"], r["text"])
        assert not re.search(r"\b\d+\s?(s|m|h|min|sec)\b", r["text"]), r["text"]
    assert got["rows"][0]["text"] == "api-authAdd password reset"
    assert got["rows"][0]["tip"] == "Working"
    assert got["rows"][0]["label"] == "api-auth, working"
    assert got["rows"][2]["tip"] == "Agent closed"
    assert got["rows"][0]["dots"] == [
        "v1-dot v1-dot-done",
        "v1-dot v1-dot-now",
        "v1-dot v1-dot-todo",
    ]
    # A name from a session is text, never markup: the only markup set is
    # the icon set's own glyphs, on <svg>.
    assert got["rows"][3]["text"] == "<img src=x onerror=alert(1)><b>bold</b>"
    glyphs = flock_glyphs()
    for h in got["html"]:
        assert h["tag"] == "SVG" and h["ns"] == "http://www.w3.org/2000/svg", h
        assert h["v"] in glyphs, h
    assert got["opened"] == ["api-auth"]


@needs_node
def test_go_through_them_and_the_pills_open_their_lists():
    got = home_run(
        "const loop = new Node('nav'), status = new Node('div'), list = new Node('div');\n"
        "const drawn = [], incoming = [];\n"
        "H.mount({ loop, status, list }, { needs: (box) => { drawn.push('needs'); box.appendChild(new Node('div')); }, incoming: () => incoming.push(1) });\n"
        f"const m = {{ loaded: true, settling: false, rows: {json.dumps(ROWS)} }};\n"
        "H.paint(m);\n"
        "const out = {};\n"
        # No answer from the server yet: no number anywhere, no Go button.
        "out.before = { pill: all(loop, (n) => n.getAttribute('data-pill') === 'needs')[0].textContent,\n"
        "  go: all(list, cls('v1-go')).length, ghost: all(list, cls('v1-block'))[0].className };\n"
        "H.take({ count: 2, counts: { blocked: 2 }, parts: '2 waiting', cards: [] });\n"
        "H.paint(m, true);\n"
        "out.pill = all(loop, (n) => n.getAttribute('data-pill') === 'needs')[0].textContent;\n"
        "all(list, cls('v1-go'))[0].fire('click');\n"
        "out.afterGo = { view: H.view(), drawn: drawn.slice(), head: all(list, cls('v1-group-head')).map((h) => h.textContent) };\n"
        "all(list, cls('v1-back'))[0].fire('click');\n"
        "out.afterBack = H.view();\n"
        "all(loop, (n) => n.getAttribute('data-pill') === 'routes')[0].fire('click');\n"
        "out.routes = all(list, cls('v1-row')).map((r) => r.textContent);\n"
        # Incoming left the head (update 3): ⋯ › Incoming still opens it.
        "H.show('incoming');\n"
        "out.incoming = incoming.length;\n"
        "out.view = H.view();\n"
        # The Projects pill opens mobile-projects.js's list in the Home's box.
        "window.MindFlockProjects = { pill: () => ({ n: 7, you: 3 }), refresh: () => {}, opened: () => '', open: () => {},\n"
        "  sig: () => 's', paint: (box) => { box.appendChild(new Node('p')); out.painted = true; } };\n"
        "H.paint(m, true);\n"
        "out.projectsPill = all(loop, (n) => n.getAttribute('data-pill') === 'projects')[0].textContent;\n"
        "all(loop, (n) => n.getAttribute('data-pill') === 'projects')[0].fire('click');\n"
        "out.projectsView = H.view();\n"
        "all(loop, (n) => n.getAttribute('data-pill') === 'projects')[0].fire('click');\n"
        "out.projectsAgain = H.view();\n"
        "delete window.MindFlockProjects;\n"
        "window.MindFlockStack = { open: () => { out.stack = true; } };\n"
        "all(loop, (n) => n.getAttribute('data-pill') === 'needs')[0].fire('click');\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    # The page never shows a number of its own: none until the server's.
    assert got["before"] == {
        "pill": "Needs you",
        "go": 0,
        "ghost": "v1-block v1-ghost",
    }
    assert got["pill"] == "2 need you"
    assert got["afterGo"] == {
        "view": "needs",
        "drawn": ["needs"],
        "head": ["2 need you"],
    }
    assert got["afterBack"] == "home"
    # On a route: each with its route and stop, as line 2.
    assert got["routes"] == [
        "api-authShip it \u00b7 Step 2 of 3 \u00b7 Push",
        "docsDocs review \u00b7 Step 1 of 2",
    ]
    assert got["incoming"] == 1 and got["view"] == "routes"
    assert got["projectsPill"] == "7 projects \u00b7 3 wait on you"
    assert got["projectsView"] == "projects" and got["painted"] is True
    # A second tap on the lit pill goes Home, as the other pills do.
    assert got["projectsAgain"] == "home"
    # T-091's stack, once it is there, is what the need-you pill opens.
    assert got["stack"] is True


@needs_node
def test_the_count_is_read_in_one_place():
    got = home_run(
        "process.stdout.write(JSON.stringify([H.needsYouCount({count: 12, counts: {}}), H.needsYouCount({}), H.needsYouCount(null)]));"
    )
    assert got == [12, None, None]
    src = HOME.read_text()
    # needsYouCount is the only reader of the answer's count.
    lines = [ln for ln in src.splitlines() if re.search(r"\bbody\.count\b", ln)]
    assert lines == [
        '    return body && typeof body.count === "number" ? body.count : null;'
    ]


def flock_glyphs():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import phone_shared
    finally:
        sys.path.pop(0)
    found = phone_shared.glyphs()
    return {found[i] for i in phone_shared.ICONS}


def test_the_home_never_sets_markup_from_data():
    """innerHTML appears once in mobile-home.js: the icon set's constant
    glyph markup on an <svg> it made."""
    src = HOME.read_text()
    assert src.count("innerHTML") == 1
    assert 'svg.innerHTML = GLYPHS[name] || "";' in src


def test_mobile_js_hands_the_home_plain_rows():
    """The 1.0 Home is painted from mobile.js's own rows, and every 0.24
    Home action is reachable from it (the Needs you list draws 0.24's cards;
    the layout switch keeps both older pages)."""
    js = MJS.read_text()
    assert (
        "if (flock.v1) { flockBadge(all); v1Paint(rows, all, others); return; }" in js
    )
    assert "needs: flockNeedsInto," in js
    assert (
        'flockLayoutGo("flock")' in js
        and 'flockLayoutGo("one")' in js
        and 'flockLayoutGo("v1")' in js
    )


@needs_node
def test_a_session_with_a_card_is_not_quiet():
    """A session that stopped, or whose work waits to be checked, is counted
    in "N need you" and gone through there: never listed as Quiet too."""
    got = node(
        "globalThis.window = {};\n"
        f"require('vm').runInThisContext(require('fs').readFileSync({json.dumps(str(HOME))}, 'utf8'));\n"
        "const H = window.MindFlockHome;\n"
        "const rows = [['stopped', 'quiet'], ['busy', 'working'], ['idle', 'quiet'], ['mac::x', 'quiet']]\n"
        "  .map(([title, group]) => ({ title, group }));\n"
        "const names = (b) => H.quietRows(rows, b).map((r) => r.title);\n"
        "const card = (title) => ({ session: { title } });\n"
        "process.stdout.write(JSON.stringify([\n"
        "  names({ cards: [card('stopped'), card('busy'), { session: null }, card('mac::x')] }),\n"
        "  names(null),\n"
        "]));"
    )
    assert got == [["idle"], ["stopped", "idle", "mac::x"]]


@needs_node
def test_the_needs_you_block_says_its_count_once():
    # u10's walk: "1 needs you" then "1 waiting", the same thing twice.
    got = home_run(
        "process.stdout.write(JSON.stringify([H.partsSayMore('1 waiting', 1),"
        " H.partsSayMore('2 waiting', 3), H.partsSayMore('1 waiting \\u00b7 1 stopped', 2),"
        " H.partsSayMore('', 1)]));"
    )
    assert got == [False, True, True, False]
    assert (
        'if (partsSayMore(g, need)) box.appendChild(el("p", "v1-block-groups", g));'
        in HOME.read_text()
    )
