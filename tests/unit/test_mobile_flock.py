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
    # A sheet built by script (Tell your agents) joins the table after it,
    # with the ids its builder gives the sheet and its close button.
    assert 'FLOCK_SHEET_CLOSE["dsp-full"] = "dsp-back";' in js
    dispatch = (static / "mobile-dispatch.js").read_text(encoding="utf-8")
    assert 'box.id = "dsp-full";' in dispatch
    assert 'back.id = "dsp-back";' in dispatch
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
        {"key": "", "label": "This computer", "total": 2, "needs": 1},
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
        {"title": "a", "ss": {"label": "Idle"}},
        {"title": "b", "ss": {"label": "Agent closed"}},
        {"title": "c", "ss": {"label": "Idle"}},
        {"title": "d", "ss": {}},
    ]
    assert run(f"F.quietBreakdown({json.dumps(rows)})") == (
        "2 Idle · 1 Agent closed · 1 Quiet"
    )
    assert run("F.quietBreakdown([])") == ""
    js = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()
    assert 'flock.quietOpen ? all.quiet.length + " quiet: " + quietWhy' in js
    assert 'all.quiet.length + " quiet: " + quietWhy + " (tap to show)"' in js


# --- The two buttons of every Needs-you card (pair) --------------------------- #
MOBILE_JS = ROOT / "backend" / "web" / "static" / "mobile.js"
MOBILE_CSS = ROOT / "backend" / "web" / "static" / "mobile.css"


def pair(state: dict, word_set: str = "friendly"):
    return run(f"F.pair({json.dumps(state)}, {json.dumps(word_set)})")


def _b(label: str, does: str, act: str) -> dict:
    return {"label": label, "does": does, "act": act}


LEAVE = _b("Leave it", "Takes the buttons off this card", "leave")


def test_pair_a_question_has_one_button_that_opens_it():
    assert pair({"needs": "asking", "dialog": True}) == {
        "yes": _b("Answer…", "Opens its question", "answer"),
        "no": None,
    }


def test_pair_a_paused_route_carries_on_or_waits_with_a_note():
    assert pair({"needs": "wait_for_me", "reason": "flight_paused"}) == {
        "yes": _b("Carry on", "The route carries on", "carry_on"),
        "no": _b("Wait a bit…", "Stays paused. The agent gets your why", "say"),
    }


def test_pair_a_push_with_no_remote_or_no_sign_in_is_never_please_fix_it():
    """judge 7 daily 2: an agent can't add your remote or sign you in."""
    no_remote = pair({"needs": "halted", "canFix": False, "gap": "no_remote"})
    assert no_remote["yes"] == _b(
        "Skip this stop", "Nothing to push to. The route goes on", "skip"
    )
    sign_in = pair({"needs": "halted", "canFix": False, "gap": "no_sign_in"})
    assert sign_in["yes"] == _b(
        "Run it again", "Sign in first, or it fails the same way", "retry"
    )
    for p in (no_remote, sign_in):
        assert "fix" not in (p["yes"]["label"] + p["no"]["label"]).lower()
    src = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()
    assert "canFix: !!(fl && fl.step && !fl.step.gap && !remoteRoute(inst))," in src
    assert (
        'gap: fl && fl.step && fl.step.gap ? String(fl.step.gap.kind || "") : "",'
        in src
    )
    assert 'skip: "route_skip",' in src
    assert 'acts: gap.kind === "no_remote" ? [SKIP, RETRY] : [RETRY, SKIP],' in src


def test_pair_a_stop_that_is_yours():
    assert pair({"needs": "wait_for_me"}) == {
        "yes": _b("All good", "Marks this stop done. The route goes on", "done"),
        "no": _b("Not quite…", "The agent gets your why and fixes it", "say"),
    }


def test_pair_a_verify_stop_opens_its_checks_and_has_no_no():
    assert pair({"needs": "wait_for_me", "verifyStop": True}) == {
        "yes": _b("Open the checks", "Shows the steps to try", "open"),
        "no": None,
    }


def test_pair_a_failed_stop_the_agent_can_fix():
    assert pair({"needs": "halted", "canFix": True}) == {
        "yes": _b(
            "Please fix it", "The agent fixes it, then the stop runs again", "fix"
        ),
        "no": _b("More answers…", "Run it again, skip it, or open it", "sheet"),
    }


def test_pair_a_failed_stop_on_another_device_runs_again():
    got = pair({"needs": "halted", "canFix": False})
    assert got["yes"] == _b("Run it again", "Runs the stop again as it is", "retry")
    assert got["no"]["act"] == "sheet"


def test_pair_a_verify_that_waits_on_you():
    assert pair({"needs": "broken", "reason": "verify_confirm"}) == {
        "yes": _b("Verified", "You tried the steps and they worked", "verify_yes"),
        "no": _b("Not verified…", "The agent gets what you saw", "verify_no"),
    }


@pytest.mark.parametrize("reason", ["verify_failed", "verify_blocked"])
def test_pair_a_verify_that_failed(reason):
    assert pair({"needs": "broken", "reason": reason}) == {
        "yes": _b(
            "Please fix it", "Its agent gets what failed and fixes it", "verify_fix"
        ),
        "no": LEAVE,
    }


@pytest.mark.parametrize(
    "state",
    [
        {"needs": "checks", "reason": "checks_failing"},
        {"needs": "broken", "reason": "precommit_failed"},
    ],
)
def test_pair_failing_checks_and_a_failed_pre_commit(state):
    assert pair(state) == {
        "yes": _b(
            "Please fix it", "Tells the agent to find out why and fix it", "checks_fix"
        ),
        "no": LEAVE,
    }


def test_pair_a_plan():
    assert pair({"needs": "plan"}) == {
        "yes": _b("Sounds good…", "Opens the plan. You press Go there", "sheet"),
        "no": _b("Let's change it…", "It re-plans with your note", "say"),
    }


def test_pair_an_approval():
    assert pair({"needs": "approval"}) == {
        "yes": _b("Approve…", "Opens what it wants to ship", "sheet"),
        "no": _b("Not yet…", "Nothing ships. The agent gets your why", "say"),
    }


@pytest.mark.parametrize(
    "act, does",
    [
        ("commit", "Commits the work"),
        ("push", "Pushes the branch"),
        ("pr", "Opens the pull request form"),
        ("merge", "Opens the merge step"),
        ("other", "Takes the next step"),
    ],
)
def test_pair_ready_work_says_the_next_git_step(act, does):
    assert pair({"needs": "ready", "ship": "Push", "shipAct": act}) == {
        "yes": _b("Push", does, "ship"),
        "no": _b("Not yet…", "Nothing ships. The agent gets your why", "say"),
    }


def test_pair_other_trouble_has_one_button():
    assert pair({"needs": "broken", "reason": "setup_failed"}) == {
        "yes": _b("Fix…", "Opens what is wrong", "sheet"),
        "no": None,
    }
    assert pair({"needs": "behaviors"}) == {
        "yes": _b("Open the checks", "Shows what Verify found", "sheet"),
        "no": None,
    }
    # Ready with no step known: still one honest button.
    assert pair({"needs": "ready"})["no"] is None


@pytest.mark.parametrize(
    "word, label",
    [
        ("", "Restart it"),
        ("Restart", "Restart it"),
        ("Start", "Start it"),
        ("Wake", "Wake it"),
        ("Try again", "Try again"),
    ],
)
def test_pair_a_stopped_agent(word, label):
    assert pair({"offline": True, "restart": word}) == {
        "yes": _b(label, "Starts the agent again, with its conversation", "restart"),
        "no": _b("Leave it", "The agent stays stopped", "leave"),
    }


def test_pair_what_needs_you_wins_over_offline_and_nothing_gets_none():
    assert (
        pair({"needs": "halted", "offline": True, "canFix": True})["yes"]["act"]
        == "fix"
    )
    assert pair({}) is None
    assert pair({"state": "working"}) is None


def test_pair_the_three_word_sets_change_labels_never_what_they_do():
    sets = {
        s: pair({"needs": "wait_for_me"}, s) for s in ("plain", "friendly", "casual")
    }
    assert [sets[s]["yes"]["label"] for s in sets] == ["Done", "All good", "Nice"]
    assert [sets[s]["no"]["label"] for s in sets] == [
        "Not right…",
        "Not quite…",
        "Nah, redo it…",
    ]
    assert len({sets[s]["yes"]["does"] for s in sets}) == 1
    assert len({sets[s]["no"]["act"] for s in sets}) == 1
    paused = {"needs": "wait_for_me", "reason": "flight_paused"}
    assert [
        pair(paused, s)["no"]["label"] for s in ("plain", "friendly", "casual")
    ] == [
        "Hold it…",
        "Wait a bit…",
        "Hold up…",
    ]
    halted = {"needs": "halted", "canFix": True}
    assert [
        pair(halted, s)["yes"]["label"] for s in ("plain", "friendly", "casual")
    ] == [
        "Let the agent fix it",
        "Please fix it",
        "Intern, please fix",
    ]
    assert [
        pair({"needs": "plan"}, s)["yes"]["label"]
        for s in ("plain", "friendly", "casual")
    ] == [
        "Go…",
        "Sounds good…",
        "Go for it…",
    ]
    # An unknown set reads as Friendly.
    assert pair({"needs": "wait_for_me"}, "shouty") == sets["friendly"]


def test_pair_a_no_that_takes_a_note_ends_in_an_ellipsis():
    for state in (
        {"needs": "wait_for_me"},
        {"needs": "wait_for_me", "reason": "flight_paused"},
        {"needs": "plan"},
        {"needs": "approval"},
        {"needs": "ready", "ship": "Push", "shipAct": "push"},
    ):
        for s in ("plain", "friendly", "casual"):
            no = pair(state, s)["no"]
            assert no["act"] == "say" and no["label"].endswith("…"), (state, s)


def test_the_page_draws_both_buttons_no_at_the_left():
    src = MOBILE_JS.read_text()
    card = src[src.index("  function flockCard(r, seen, slim) {") :]
    card = card[: card.index("  function flockPairOf(r) {")]
    # Every kind but a parsed permission goes through pair, one shape.
    assert "var pr = flockLeft(inst) ? null : flockPairOf(r);" in card
    no = card.index("row2.appendChild(flockPairBtn(inst, r, pr.no, false, compact));")
    yes = card.index("row2.appendChild(flockPairBtn(inst, r, pr.yes, true, compact));")
    assert no < yes
    assert 'row2.className = "fl-yn" + (compact ? " fl-yn-sm" : "");' in card
    # The permission card it already had: No appended before Yes too.
    assert card.index("row.appendChild(no);") < card.index("row.appendChild(yes);")
    btn = src[src.index("  function flockPairBtn(inst, r, b, yes, small) {") :]
    btn = btn[: btn.index("\n  }\n")]
    assert 'el.className = "fl-go " + (yes ? "fl-yes" : "fl-no")' in btn
    assert 'does.className = "fl-go-does";' in btn
    assert "FL.pair({" in src
    assert (
        'localStorage.getItem("mf-card-words")'
        in src[src.index("  function flockPairOf(r) {") :][:400]
    )


def test_the_page_dispatches_each_act_and_a_note_needs_words():
    src = MOBILE_JS.read_text()
    run_ = src[src.index("  function flockPairRun(title, needs, b, btn) {") :]
    run_ = run_[: run_.index("\n  }\n")]
    for key in (
        'done: "route_done"',
        'carry_on: "route_resume"',
        'retry: "route_retry"',
        'fix: "route_fix"',
        'verify_yes: "verify_yes"',
        'verify_no: "verify_no"',
        'verify_fix: "verify_fix"',
    ):
        assert key in run_
    for act in ('"restart"', '"checks_fix"', '"leave"', '"say"'):
        assert "b.act === " + act in run_
    say = src[src.index("  function flockSay(title, head, detail) {") :]
    say = say[: say.index("\n  }\n")]
    assert 'if (!note) { flashStatus("Nothing sent. Say why first."); return; }' in say
    assert 'postFor(title, "send", { text: note })' in say
    # A pressed Yes marks the Yes, and dims both.
    busy = src[src.index("  function flockBusy(title, verb) {") :]
    busy = busy[: busy.index("\n  }\n")]
    assert (
        'card.querySelector(".fl-yn .fl-yes") || card.querySelector(".fl-go")' in busy
    )
    css = MOBILE_CSS.read_text()
    assert ".fl-go-does {" in css and ".fl-yn.fl-yn-sm {" in css


def test_a_row_at_work_while_its_work_is_checked_live_says_so():
    """Judge 12 recheck 4: the live check's verify ("working", verifying)
    made the phone's row say its task for good while work said Checking it
    live. The desktop's rowStatus: at work, line 2 is the work's line."""
    inst = {
        "title": "t2",
        "work": {
            "id": "w",
            "stage": "checking",
            "line": "Checking it live",
            "merged": True,
        },
    }
    assert run(f"F.busyLine({json.dumps(inst)}, 'working')") == "Checking it live"
    assert run(f"F.busyLine({json.dumps(inst)}, 'idle')") == ""
    building = dict(
        inst,
        work={"id": "w", "stage": "building", "line": "Being built", "merged": False},
    )
    assert run(f"F.busyLine({json.dumps(building)}, 'working')") == ""
    assert run("F.busyLine({title: 'x'}, 'working')") == ""


def test_the_home_list_draws_that_line_on_the_row():
    home = (ROOT / "backend" / "web" / "static" / "mobile-home.js").read_text()
    assert "var rows = withWorkLines(m.rows || [], m.insts);" in home
    assert "FL.busyLine(by[r.title], r.state)" in home


def test_a_finished_session_opens_on_the_reader():
    # u10's phone walk: a finished session opened on Terminal. Its work to
    # check (or merged) is what to read; Terminal stays the default.
    rows = [{"title": "done-one", "done": True}, {"title": "busy-one"}]
    home = run("F.start()")

    def first(title, pref):
        act = {"type": "open", "title": title, "pref": pref}
        return run(
            f"F.nav({json.dumps(home)}, {json.dumps(act)}, {json.dumps(rows)}).view"
        )

    assert first("done-one", "agent") == "chat"
    assert first("busy-one", "agent") == "agent"
    assert first("busy-one", "chat") == "chat"


def test_the_phone_list_says_which_sessions_are_finished():
    # mobile.js hands FL.nav the rows: "done" is its work to check (Ready to
    # check) or merged, and never while it works or for a peer's row.
    js = MOBILE_JS.read_text()
    body = js.split("function flockList() {", 1)[1].split("\n  }\n", 1)[0]
    assert "var toCheck = flockToCheck();" in body
    assert 'done: !peer && inst.activity !== "working" &&' in body
    assert (
        '(!!inst.pr_merged || inst.stage === "merged" || !!toCheck[inst.title])' in body
    )


def test_a_session_that_finishes_while_open_keeps_its_tab():
    # Only opening picks the Reader: a poll that finds it finished leaves
    # the person on the tab they are reading.
    home = run("F.start()")
    act = {"type": "open", "title": "one", "pref": "agent"}
    opened = run(
        f"F.nav({json.dumps(home)}, {json.dumps(act)}, "
        f'{json.dumps([{"title": "one", "ready": True}])})'
    )
    assert opened["view"] == "agent"
    polled = run(
        f'F.nav({json.dumps(opened)}, {{"type": "poll"}}, '
        f'{json.dumps([{"title": "one", "ready": True, "done": True}])})'
    )
    assert polled["view"] == "agent"
