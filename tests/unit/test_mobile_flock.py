"""The phone page's Flock rules (backend/web/static/mobile-flock.js), run under node.

Whole-result checks with the answers written by hand: which Home group a
session lands in, the one next-step button's words, and the screen moves
(open / back / tab / a session closing). verify/check_flock_nav.mjs walks every
state of the same functions; these pin literal outcomes it does not spell out.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FLOCK = ROOT / "backend" / "web" / "static" / "mobile-flock.js"
HTML = ROOT / "backend" / "web" / "static" / "mobile.html"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = f"const F = require({json.dumps(str(FLOCK))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_loads_the_rules_before_mobile_js():
    html = HTML.read_text()
    assert '<script src="/mobile-flock.js"></script>' in html
    assert html.index("/mobile-flock.js") < html.index('<script src="/mobile.js">')


def test_each_state_lands_in_its_group():
    rows = [
        {"title": "ask", "needs": "asking", "state": "needs_you"},
        {"title": "route", "needs": "wait_for_me", "state": "needs_you"},
        {"title": "halt", "needs": "halted", "state": "needs_you"},
        {"title": "broken", "needs": "broken", "state": "offline"},
        {"title": "ready", "needs": "ready", "state": "idle"},
        {"title": "work", "needs": "", "state": "working"},
        {"title": "boot", "needs": "", "state": "starting"},
        {"title": "verif", "needs": "", "state": "verifying"},
        {"title": "limit", "needs": "", "state": "limit"},
        {"title": "idle", "needs": "", "state": "idle"},
        {"title": "off", "needs": "", "state": "offline"},
        {
            "title": "ask",
            "needs": "",
            "state": "idle",
        },  # a duplicate title is listed once
    ]
    h = run(f"F.home({json.dumps(rows)})")
    assert [r["title"] for r in h["needs"]] == [
        "ask",
        "route",
        "halt",
        "broken",
        "ready",
    ]
    assert [r["title"] for r in h["working"]] == ["work", "boot", "verif", "limit"]
    assert [r["title"] for r in h["quiet"]] == ["idle", "off"]
    assert h["count"] == 5
    assert h["total"] == 11


def test_an_empty_or_missing_list_is_an_empty_home():
    assert run("F.home([])") == {
        "needs": [],
        "working": [],
        "quiet": [],
        "count": 0,
        "total": 0,
    }
    assert run("F.home(null)")["total"] == 0


@pytest.mark.parametrize(
    "inst, act, want",
    [
        (
            {"stage": "agent", "diff_stat": {"uncommitted": {"files": 3}}},
            "commit",
            {"act": "commit", "label": "Commit 3 files"},
        ),
        (
            {"stage": "agent", "diff_stat": {"uncommitted": {"files": 1}}},
            "commit",
            {"act": "commit", "label": "Commit 1 file"},
        ),
        (
            {"stage": "agent", "diff_stat": {"uncommitted": {"files": 0}}},
            "commit",
            None,
        ),
        ({"stage": "agent"}, "commit", None),
        (
            {"stage": "interrupt", "diff_stat": {"uncommitted": {"files": 0}}},
            "commit",
            {"act": "commit", "label": "Commit"},
        ),
        (
            {"stage": "agent", "stage_reset": True},
            "commit",
            {"act": "commit", "label": "Commit"},
        ),
        (
            {"stage": "agent", "diff_stat": {"uncommitted": {"files": -2}}},
            "commit",
            None,
        ),
        (
            {"stage": "agent", "diff_stat": {"uncommitted": {"files": 2.7}}},
            "commit",
            {"act": "commit", "label": "Commit 2 files"},
        ),
        ({"stage": "committed"}, "push", {"act": "push", "label": "Push"}),
        ({"stage": "pushed"}, "pr", {"act": "pr", "label": "Open PR"}),
        ({"stage": "pr"}, "merge", {"act": "merge", "label": "Merge"}),
        ({"stage": "committed"}, None, None),
        ({"stage": "pr"}, "bogus", None),
        (None, "push", None),
    ],
)
def test_the_next_step_button(inst, act, want):
    assert run(f"F.shipStep({json.dumps(inst)}, {json.dumps(act)})") == want


LIST = [
    {"title": "a", "peer": False, "ready": True},
    {"title": "p", "peer": True, "ready": True},
    {"title": "l", "peer": False, "ready": False},
]


def nav(state, act):
    return run(f"F.nav({json.dumps(state)}, {json.dumps(act)}, {json.dumps(LIST)})")


def test_open_back_tab_and_closed():
    home = run("F.start()")
    assert home == {"screen": "home", "current": None, "view": "chat", "note": ""}
    a = nav(home, {"type": "open", "title": "a"})
    assert a == {"screen": "session", "current": "a", "view": "chat", "note": ""}
    assert nav(home, {"type": "open", "title": "a", "pref": "agent"})["view"] == "agent"
    assert (
        nav(home, {"type": "open", "title": "p"})["view"] == "agent"
    )  # a peer's: its agent only
    assert nav(home, {"type": "open", "title": "nope"}) == home
    assert nav(a, {"type": "tab", "view": "diff"})["view"] == "diff"
    p = nav(home, {"type": "open", "title": "p"})
    assert nav(p, {"type": "tab", "view": "shell"}) == p
    assert nav(p, {"type": "tab", "view": "chat"})["view"] == "chat"
    assert nav(a, {"type": "back"}) == {
        "screen": "home",
        "current": None,
        "view": "chat",
        "note": "",
    }
    gone = nav(a, {"type": "closed", "title": "a"})
    assert gone == {"screen": "home", "current": None, "view": "chat", "note": "gone"}
    assert nav(a, {"type": "closed", "title": "p"}) == a


def test_socket_and_typing_follow_the_screen():
    home = run("F.start()")
    a = nav(home, {"type": "open", "title": "a"})
    l = nav(home, {"type": "open", "title": "l"})
    assert run(f"F.socketFor({json.dumps(home)}, {json.dumps(LIST)})") is None
    assert run(f"F.socketFor({json.dumps(a)}, {json.dumps(LIST)})") == "a"
    assert (
        run(f"F.socketFor({json.dumps(l)}, {json.dumps(LIST)})") is None
    )  # still setting up
    assert run(f"F.composeTo({json.dumps(home)})") == {"kind": "new", "title": None}
    assert run(f"F.composeTo({json.dumps(a)})") == {"kind": "send", "title": "a"}


def test_a_session_whose_agent_is_gone_keeps_only_its_shell_socket():
    rows = [{"title": "g", "peer": False, "ready": True, "gone": True}]
    on = lambda view: {"screen": "session", "current": "g", "view": view, "note": ""}
    for view, want in (("chat", None), ("agent", None), ("diff", None), ("shell", "g")):
        assert (
            run(f"F.socketFor({json.dumps(on(view))}, {json.dumps(rows)})") == want
        ), view


def test_chat_drops_the_cli_chrome_and_a_redrawn_frame():
    screen = [
        "> Add a password reset",
        "",
        "● I'll add a model.",
        "",
        "✻ Sublimating… (2607s · ↓ 96542 tokens ·",
        "thinking)",
        "",
        '❯ Try "fix lint errors"',
        "",
        "  ⏸ manual mode on · esc to interrupt",
        "",
        "* Claude Code (stub)",
        "",
        "> Add a password reset",
        "",
        "● I'll add a model.",
        "",
        "  ? for shortcuts",
    ]
    assert run(f"F.chatLines({json.dumps(screen)})") == [
        "> Add a password reset",
        "",
        "● I'll add a model.",
        "",
        "* Claude Code (stub)",
    ]


def test_chat_keeps_short_repeats_and_new_lines():
    assert run('F.chatLines(["a", "b", "a", "b"])') == ["a", "b", "a", "b"]
    assert run('F.chatLines(["x", "y", "z", "x", "y", "z", "w"])') == [
        "x",
        "y",
        "z",
        "w",
    ]
    assert run("F.chatLines(null)") == []


def test_chat_drops_a_closing_paragraph_the_screen_repeats():
    lines = ["● The test races", "", "> Find out", "", "● The test races"]
    assert run(f"F.chatLines({json.dumps(lines)})") == [
        "● The test races",
        "",
        "> Find out",
    ]
    # a word inside an earlier line is not a repeat
    lines = ["Done. now x", "", "b", "", "Done."]
    assert run(f"F.chatLines({json.dumps(lines)})") == lines


def test_back_from_chat_leaves_no_session_header_on_home():
    css = (ROOT / "backend" / "web" / "static" / "mobile.css").read_text()
    assert "#app.flock.reading > #bar" not in css
    assert '#app.flock.reading[data-screen="session"] > #bar' in css
    js = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()
    assert "if (reader.open && reader.embedded) readerClose(true);" in js


JS = ROOT / "backend" / "web" / "static" / "mobile.js"


def test_raw_rows_through_the_real_classifier_land_in_their_groups():
    """Ask 10 on the page's own code: raw /api/instances rows go through
    mobile.js needsYouKind + sessionState (as flockRows does), then FL.home.
    The expected group of each row is written by hand."""
    js = JS.read_text()
    src = js[js.index("  var SESSION_STATES = {") : js.index("  function poll() {")]

    def flight(state, title, actor="robot"):
        return {
            "id": "f_" + title,
            "plan_name": "Ticket to PR",
            "cursor": 1,
            "total": 3,
            "state": state,
            "step": {"id": "s2", "kind": "checks", "title": title, "actor": actor},
        }

    rows = [
        (
            "question",
            "needs",
            {
                "activity": "idle",
                "asking": {"kind": "question", "text": "Redis?", "ts": 1},
            },
        ),
        (
            "permission",
            "needs",
            {
                "activity": "clarify",
                "asking": {"kind": "dialog", "text": "Run uv add?", "ts": 1},
            },
        ),
        (
            "route-you",
            "needs",
            {"activity": "idle", "flight": flight("waiting_you", "Try it", "you")},
        ),
        (
            "halted",
            "needs",
            {"activity": "idle", "flight": flight("halted", "CI checks")},
        ),
        ("working", "working", {"activity": "working"}),
        ("limit", "working", {"activity": "limit"}),
        ("offline", "needs", {"activity": "offline"}),
        (
            "idle-dirty",
            "quiet",
            {
                "activity": "idle",
                "diff_stat": {
                    "uncommitted": {"files": 2, "additions": 5, "deletions": 1}
                },
            },
        ),
        ("verified", "quiet", {"activity": "idle", "verify": {"state": "passed"}}),
        ("clean", "quiet", {"activity": "idle"}),
    ]
    insts = [dict(status="running", title=t, **extra) for t, _, extra in rows]
    script = (
        "var localStorage = { getItem: function () { return null; }, setItem: function () {} };\n"
        + src
        + "\nvar FL = require("
        + json.dumps(str(FLOCK))
        + ");\nvar insts = "
        + json.dumps(insts)
        + ";\nvar h = FL.home(insts.map(function (i) { var ss = sessionState(i);"
        " return { title: i.title, needs: needsYouKind(i), state: ss.state }; }));\n"
        "var out = {}; FL.GROUPS.forEach(function (g) { h[g].forEach(function (r) { out[r.title] = g; }); });\n"
        "console.log(JSON.stringify({ groups: out, count: h.count }));\n"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    got = json.loads(res.stdout)
    assert got["groups"] == {t: g for t, g, _ in rows}
    assert got["count"] == sum(1 for _, g, _ in rows if g == "needs")
