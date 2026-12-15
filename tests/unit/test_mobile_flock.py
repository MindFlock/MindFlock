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
    frame = [
        "* Claude Code (stub)",
        "  a scripted screen",
        "",
        "> Add a password reset",
        "",
        "● I'll add a model.",
    ]
    chrome = [
        "",
        "✻ Sublimating… (2607s · ↓ 96542 tokens ·",
        "thinking)",
        "",
        '❯ Try "fix lint errors"',
        "",
        "  ⏸ manual mode on · esc to interrupt",
        "",
    ]
    # Three redraws, the newest cut short by the screen's bottom.
    screen = frame + chrome + frame + chrome + frame[:-1] + ["● I'll add a"]
    assert run(f"F.chatLines({json.dumps(screen)})") == frame


def test_chat_keeps_short_repeats_and_whole_turns():
    assert run('F.chatLines(["a", "b", "a", "b"])') == ["a", "b", "a", "b"]
    short = ["x", "y", "z", "x", "y", "z", "w"]
    assert run(f"F.chatLines({json.dumps(short)})") == short
    # A different answer to the same question is a new turn.
    twice = ["> do X", "", "● Done X.", "", "> do X", "", "● Did X again."]
    assert run(f"F.chatLines({json.dumps(twice)})") == twice
    assert run("F.chatLines(null)") == []


def test_chat_keeps_order_whatever_it_drops():
    """chatLines only ever removes lines: its output is a subsequence of
    the input, so Chat can never show an answer above its question."""
    import random

    rnd = random.Random(7)
    pool = ["> ask", "● said", "", "──", "* banner", "  sub", "● more"]
    cases = [[rnd.choice(pool) for _ in range(rnd.randint(0, 40))] for _ in range(300)]
    script = (
        "var F=require(" + json.dumps(str(FLOCK)) + ");"
        "var bad=0;" + "var cases=" + json.dumps(cases) + ";"
        "cases.forEach(function(c){var o=F.chatLines(c),i=0;"
        "o.forEach(function(l){while(i<c.length&&c[i]!==l)i++;if(i>=c.length)bad++;i++;});});"
        "console.log(bad);"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "0"


def test_chat_drops_a_closing_paragraph_the_screen_repeats():
    # The CLI shows its last message again under a rule, no prompt between.
    lines = ["> Find out", "", "● The test races", "", "──", "", "● The test races"]
    assert run(f"F.chatLines({json.dumps(lines)})") == lines[:5]
    # A word inside a longer line is not a repeat.
    lines = ["● The test races in CI", "", "──", "", "● The test races"]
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
        # Offline is not needs-you (the shared rule): red with its Restart, quiet, uncounted.
        ("offline", "quiet", {"activity": "offline"}),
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


def test_flock_decides_the_send_target_before_voice_or_everything():
    """Voice mode and Everything send to their own session; in the Flock a
    draft typed on Home (or on another session's screen) must never reach
    them. sendCompose asks FL.composeTo first, and every delayed step of a
    send (the hub lookup, the Enter a beat later) goes to the socket of the
    moment Send was pressed or nowhere."""
    js = JS.read_text()
    fn = js[
        js.index("  function sendCompose() {") : js.index(
            "  function autosizeCompose() {"
        )
    ]
    assert fn.index("FL.composeTo(flock.state)") < fn.index("voiceTakesSend()")
    assert fn.index("FL.composeTo(flock.state)") < fn.index("everythingTakesSend()")
    assert "if (!flockOff) {" in fn
    assert "var sock = ws;" in fn
    assert 'setTimeout(function () { send("\\r"); }, 150);' not in fn


def test_chat_shows_each_turn_once_and_never_a_reply_above_its_prompt():
    """Round 4: a resize redraws a 5-line frame; the copy cut at the top
    starts with the reply. Chat shows the banner, the prompt, the reply."""
    frame = [
        "* Claude Code (stub)",
        "",
        "> Rewrite the guide",
        "",
        "● Rewrote docs/guide.md.",
    ]
    screen = ["● Rewrote docs/guide.md.", ""] + frame + [""] + frame + [""] + frame
    assert run(f"F.chatLines({json.dumps(screen)})") == frame


def test_chat_drops_a_dialog_and_the_tmux_bar():
    screen = [
        "> Export invoices as CSV",
        "",
        "● The export needs a job queue; I'll add redis.",
        "",
        "Bash command",
        "",
        "  uv add redis",
        "  Add redis as a dependency",
        "",
        "Do you want to proceed?",
        "❯ 1. Yes",
        "  2. Yes, and don't ask again for this command",
        "  3. No, and tell Claude what to do differently (esc)",
        "",
        "Esc to cancel · Tab to amend",
        "[mindflock0:bash* ",
        "23:50",
    ]
    assert run(f"F.chatLines({json.dumps(screen)})") == [
        "> Export invoices as CSV",
        "",
        "● The export needs a job queue; I'll add redis.",
    ]
    # A numbered list that is not a Yes/No dialog stays.
    plan = ["● Plan:", "1. Add the model", "2. Add the route", "Ready?"]
    assert run(f"F.chatLines({json.dumps(plan)})") == plan


def test_back_closes_every_sheet_by_its_own_close_button():
    """Review 5: Back with a sheet open closes that sheet (Android's back
    gesture), so every sheet in the table must exist with the button that
    closes it, and the Flock's popstate asks the table first."""
    import re

    static = ROOT / "backend" / "web" / "static"
    js = (static / "mobile.js").read_text(encoding="utf-8")
    html = (static / "mobile.html").read_text(encoding="utf-8")
    m = re.search(r"var FLOCK_SHEET_CLOSE = \{(.*?)\};", js, re.S)
    assert m, "the sheet table is gone"
    pairs = re.findall(r'"([\w-]+)":\s*"([\w-]+)"', m.group(1))
    assert len(pairs) >= 10
    for sheet, button in pairs:
        assert f'id="{sheet}"' in html, sheet
        assert f'id="{button}"' in html, button
        assert 'class="sheet' in html.split(f'id="{sheet}"')[1][:40], sheet
    # every plain sheet in the page is in the table (the asking sheet keeps its own entry)
    sheets = set(re.findall(r'<div id="([\w-]+)" class="sheet[ "]', html)) - {
        "asking-sheet"
    }
    assert sheets <= {s for s, _ in pairs}, sheets - {s for s, _ in pairs}
    pop = js.split(
        'window.addEventListener("popstate", function () {\n    if (!flock.on) return;'
    )[1][:120]
    assert "sheetBackPopstate()" in pop


DEVICE_ROWS = [
    {"title": "a", "needs": "asking", "state": "needs_you"},
    {
        "title": "mac::b",
        "needs": "",
        "state": "working",
        "device": "mac",
        "deviceLabel": "mac-mini",
    },
    {"title": "c", "needs": "", "state": "idle"},
    {
        "title": "mac::d",
        "needs": "halted",
        "state": "needs_you",
        "device": "mac",
        "deviceLabel": "mac-mini",
    },
    {"title": "rig::e", "needs": "", "state": "idle", "device": "rig"},
]


def test_home_splits_sessions_by_device_this_one_first():
    rows = json.dumps(DEVICE_ROWS[1:] + DEVICE_ROWS[:1])  # a remote row comes first
    assert run(f"F.devices({rows})") == [
        {"key": "", "label": "This device", "total": 2, "needs": 1},
        {"key": "mac", "label": "mac-mini", "total": 2, "needs": 1},
        {"key": "rig", "label": "rig", "total": 1, "needs": 0},
    ]


def test_one_device_has_no_split():
    here = json.dumps([r for r in DEVICE_ROWS if not r.get("device")])
    away = json.dumps([r for r in DEVICE_ROWS if r.get("device") == "mac"])
    assert run(
        f"[F.devices({here}), F.devices({away}), F.devices([]), F.devices(null)]"
    ) == [
        [],
        [],
        [],
        [],
    ]


def test_a_picked_device_shows_its_sessions_only():
    rows = json.dumps(DEVICE_ROWS)
    titles = "(k) => F.onDevice(%s, k).map((r) => r.title)" % rows
    assert run(
        f"[({titles})('mac'), ({titles})(''), ({titles})(null), ({titles})('gone')]"
    ) == [
        ["mac::b", "mac::d"],
        ["a", "c"],
        ["a", "mac::b", "c", "mac::d", "rig::e"],
        ["a", "mac::b", "c", "mac::d", "rig::e"],  # a device that went away: everything
    ]
    # The picked device's Home has its own groups.
    assert run(f"F.home(F.onDevice({rows}, 'mac')).count") == 1


def test_the_home_screen_groups_by_device_not_a_strip():
    js = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()
    home = js[
        js.index("function flockHome(force)") : js.index("  var FLOCK_CLEARED_MS")
    ]
    # Device membership reads from the list: a header per device (the fold),
    # not a filter strip above it.
    assert "FL.fold(rows," in home
    assert "flockDeviceHead(s)" in home
    assert "fl-devs" not in js
    # The header and the badge count every device, whatever is folded.
    assert "flockBadge(all);" in home


def test_the_quiet_count_breaks_down_by_each_rows_own_word():
    """E08 (the usability study): "N quiet" keeps its word on Home's line —
    non-programmers read "idle" as stuck — and a tap (or the tooltip) tells
    experts which quiet: each session's own chip word, most common first."""
    rows = [
        {"title": "a", "ss": {"label": "Awaiting task"}},
        {"title": "b", "ss": {"label": "Agent closed"}},
        {"title": "c", "ss": {"label": "Awaiting task"}},
        {"title": "d", "ss": {}},
    ]
    assert run(f"F.quietBreakdown({json.dumps(rows)})") == (
        "2 Awaiting task · 1 Agent closed · 1 Quiet"
    )
    assert run("F.quietBreakdown([])") == ""
    js = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()
    assert 'flock.quietOpen ? all.quiet.length + " quiet: " + quietWhy' in js
    assert 'all.quiet.length + " quiet: " + quietWhy + " (tap to show)"' in js


def test_the_count_line_says_how_many_agents_closed():
    """Home's count line names closed agents apart from the quiet ones
    (sweep 2026-12-14: "6 need you · 3 working · 2 closed · 6 quiet" beat
    "… · 8 quiet" 20-0 in the usability study); a closed agent is still
    never "need you"."""
    off = "{ss: {state: 'offline'}}"
    idle = "{ss: {state: 'idle'}}"
    got = run(
        "[F.headCounts({count: 6, working: [1, 2, 3], quiet: [%s, %s, %s, %s]}),"
        " F.headCounts({count: 1, working: [], quiet: [%s]}),"
        " F.headCounts({count: 0, working: [1], quiet: [%s]}),"
        " F.headCounts({})]" % (off, off, idle, idle, idle, off)
    )
    assert got == [
        ["6 need you", "3 working", "2 closed", "2 quiet"],
        ["1 needs you", "1 quiet"],
        ["1 working", "1 closed"],
        [],
    ]
    # The page draws its count line from it.
    js = (FLOCK.parent / "mobile.js").read_text()
    assert "FL.headCounts(all)" in js
    # A portrait phone keeps it to one line: three counts, quiet dropped first.
    assert "window.innerWidth < 420 ? 3 : 4" in js
