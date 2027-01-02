"""The phone's session page, "+" and Home's notices (T-092, SPEC §11):
mobile-work.js's rules run under node, and the page's wiring read as text.

The session page draws the full route line (no bird) and never a Needs you
card: the agent's terminal answers it (off that tab, one "Asking in" line); "+" is the box (several lines, @name, Save as an idea, Start → New
session step by step); Home ends with Notices for moves and account
switches. An answer-only phone is never drawn a button the gate refuses."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
WORK = STATIC / "mobile-work.js"
HOME = STATIC / "mobile-home.js"
MOBILE = STATIC / "mobile.js"
HTML = STATIC / "mobile.html"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = (
        f"const W = require({json.dumps(str(WORK))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code],
        capture_output=True,
        text=True,
        timeout=30,
        env=dict(os.environ, TZ="UTC"),
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


SHIP_IT = {
    "id": "f1",
    "plan_name": "Ship it",
    "state": "running",
    "cursor": 2,
    "steps": [
        {"id": "a", "kind": "agent", "title": "Agent works"},
        {"id": "b", "kind": "test", "title": "Run the tests"},
        {"id": "c", "kind": "verify", "title": "Verify"},
        {"id": "d", "kind": "you", "title": "Wait for me", "halt": True},
        {"id": "e", "kind": "ship", "title": "Push"},
    ],
    "step_states": {
        "a": {"state": "done"},
        "b": {"state": "done"},
        "c": {"state": "running", "note": "5 of 7 green"},
    },
}


def stops(line):
    return [(s["title"], s["tone"], s["current"], s["glyph"]) for s in line["stops"]]


# --------------------------------------------------------------------------- #
# The full route line
# --------------------------------------------------------------------------- #
@needs_node
def test_the_line_is_drawn_from_the_flight_done_green_with_a_check():
    line = run(f"W.lineOfFlight({json.dumps(SHIP_IT)})")
    assert stops(line) == [
        ("Agent works", "done", False, "check"),
        ("Run the tests", "done", False, "check"),
        ("Verify", "working", True, "stop-verify"),
        ("Wait for me", "future", False, "stop-you"),
        ("Push", "future", False, "stop-ship"),
    ]
    assert line["current"] == 2
    assert line["stops"][2]["status"] == "5 of 7 green"
    assert line["stops"][3]["halt"] is True
    # The sentence after the route's name; a later stop that waits on you
    # says so.
    assert run(f"W.sentence(W.lineOfFlight({json.dumps(SHIP_IT)}))") == {
        "lead": "Step 3 of 5 · Verify",
        "next": "then it asks you",
    }


@needs_node
def test_a_failed_a_paused_and_a_waiting_stop_take_their_colour():
    halted = dict(SHIP_IT, state="halted")
    halted["step_states"] = dict(
        SHIP_IT["step_states"],
        c={"state": "failed", "detail": {"failed_reason": "2 of 43 failed"}},
    )
    line = run(f"W.lineOfFlight({json.dumps(halted)})")
    cur = line["stops"][line["current"]]
    assert (cur["tone"], cur["status"], cur["reason"]) == (
        "danger",
        "failed",
        "2 of 43 failed",
    )
    assert run(f"W.sentence(W.lineOfFlight({json.dumps(halted)}))")["next"] == ""
    paused = dict(SHIP_IT, state="paused")
    paused["step_states"] = {"a": {"state": "done"}, "b": {"state": "done"}}
    cur = run(f"W.lineOfFlight({json.dumps(paused)})")["stops"][2]
    assert (cur["tone"], cur["word"], cur["status"]) == ("attn", "Paused", "paused")
    waiting = dict(SHIP_IT, state="waiting_you", cursor=3)
    waiting["step_states"] = dict(
        SHIP_IT["step_states"], c={"state": "done"}, d={"state": "waiting_you"}
    )
    cur = run(f"W.lineOfFlight({json.dumps(waiting)})")["stops"][3]
    assert (cur["tone"], cur["status"], cur["current"]) == ("attn", "needs you", True)


@needs_node
def test_a_group_is_one_stop_and_a_loop_is_a_mark_on_the_stop_before_it():
    f = {
        "plan_name": "Review",
        "state": "running",
        "cursor": 1,
        "steps": [
            {"id": "a", "kind": "agent", "title": "Agent works"},
            {"id": "b", "kind": "test", "title": "Unit", "parallel": {"id": "p"}},
            {"id": "c", "kind": "checks", "title": "Lint", "parallel": {"id": "p"}},
            {"id": "d", "kind": "loop", "title": "Again"},
            {"id": "e", "kind": "ship", "title": "Push"},
        ],
        "step_states": {
            "a": {"state": "done"},
            "b": {"state": "done"},
            "c": {"state": "running"},
            "d": {"state": "pending", "detail": {"runs": 3}},
        },
    }
    line = run(f"W.lineOfFlight({json.dumps(f)})")
    assert [s["title"] for s in line["stops"]] == ["Agent works", "Unit", "Push"]
    group = line["stops"][1]
    assert group["count"] == 2 and group["current"] and group["tone"] == "working"
    assert group["loop"] == 3
    assert run("W.foldTone(['done', 'danger', 'working'])") == "danger"
    assert run("W.foldTone(['done', 'skipped'])") == "done"
    assert run("W.foldTone(['skipped', 'skipped'])") == "skipped"


@needs_node
def test_a_phone_that_may_only_answer_draws_the_line_from_the_row():
    row = {
        "plan_name": "Ship it",
        "state": "halted",
        "cursor": 1,
        "total": 4,
        "step": {"id": "s2", "kind": "command", "title": "Lint", "state": "failed"},
        "reason": "exit 1",
    }
    line = run(f"W.lineOfRow({json.dumps(row)})")
    assert [(s["tone"], s["current"], s["title"]) for s in line["stops"]] == [
        ("done", False, ""),
        ("danger", True, "Lint"),
        ("future", False, ""),
        ("future", False, ""),
    ]
    assert run(f"W.stepWord(W.lineOfRow({json.dumps(row)}))") == "Step 2 of 4"
    done = dict(row, state="done")
    assert run(f"W.stepWord(W.lineOfRow({json.dumps(done)}))") == "Finished"


@needs_node
def test_a_stop_offers_run_it_again_and_skip_only_where_the_gate_allows():
    failed = {"stepId": "c", "tone": "danger", "current": True}
    working = {"stepId": "c", "tone": "working", "current": True}
    done = {"stepId": "a", "tone": "done", "current": False}
    unnamed = {"stepId": "", "tone": "danger", "current": True}
    got = run(
        "["
        f"W.stopActions({json.dumps(failed)}, false),"
        f"W.stopActions({json.dumps(working)}, false),"
        f"W.stopActions({json.dumps(done)}, false),"
        f"W.stopActions({json.dumps(unnamed)}, false),"
        f"W.stopActions({json.dumps(failed)}, true)"
        "]"
    )
    assert [[a["label"] for a in acts] for acts in got] == [
        ["Run it again", "Skip this stop"],
        ["Skip this stop"],
        [],
        [],
        [],
    ]
    # The verbs are the session route's (POST /api/instances/<t>/route/<verb>),
    # which the gate refuses an answer-only phone.
    assert [a["verb"] for a in got[0]] == ["retry", "skip"]
    for verb in ("retry", "skip"):
        assert not phone_gate.answer_only_allowed(
            "http", "POST", "/api/instances/flaky-ci/route/" + verb
        )


@needs_node
def test_every_stop_glyph_is_in_the_stamped_sprite():
    glyphs = set(re.findall(r'^    "([a-z0-9-]+)": ', HOME.read_text(), re.M))
    names = run(
        "W.STOP_GLYPHS.map(function (k) { return W.stopGlyph(k); })"
        ".concat([W.stopGlyph('you'), W.stopGlyph('nonesuch'), 'check', 'k-move', 'k-account', 'idea', 'plus', 'send'])"
    )
    missing = [n for n in names if n not in glyphs]
    assert not missing, missing


# --------------------------------------------------------------------------- #
# Home's notices
# --------------------------------------------------------------------------- #
MOVED_ROW = {
    "title": "mac-mini::docs-search",
    "display_title": "docs-search",
    "device": "mac-mini",
    "device_label": "mac-mini",
    "moved": {"from": "studio-laptop.local", "reason": "memory", "at": 1000},
}
MOVE = {
    "id": "m1",
    "title": "docs-search",
    "device": "mac-mini",
    "remote_title": "docs-search",
    "namespaced": "mac-mini::docs-search",
    "state": "done",
    "started": 900,
    "finished": 990,
}


def notices(**o):
    return run(f"W.moveNotices({json.dumps(o)})")


@needs_node
def test_a_session_moved_from_here_says_moved_to_with_bring_back():
    got = notices(
        rows=[{"title": "api-auth"}, MOVED_ROW],
        moves=[MOVE],
        here=["studio-laptop"],
        now=2000,
    )
    assert [(n["text"], n["move"]) for n in got] == [
        ("docs-search moved to mac-mini to free memory", "m1")
    ]
    # No record of the move here (or a phone that may not read the moves):
    # the line, without Bring back.
    got = notices(rows=[MOVED_ROW], moves=None, here=["studio-laptop"], now=2000)
    assert [(n["text"], n["move"]) for n in got] == [
        ("docs-search moved to mac-mini to free memory", "")
    ]
    # One computer, two names.
    assert run("W.sameComputer('studio-laptop.local', ['STUDIO-LAPTOP'])") is True
    assert run("W.sameComputer('work-pc', ['studio-laptop'])") is False


@needs_node
def test_no_notice_for_a_move_from_elsewhere_an_old_one_or_one_brought_back():
    elsewhere = dict(MOVED_ROW, moved=dict(MOVED_ROW["moved"], **{"from": "work-pc"}))
    assert notices(rows=[elsewhere], moves=[], here=["studio-laptop"], now=2000) == []
    assert (
        notices(
            rows=[MOVED_ROW], moves=[MOVE], here=["studio-laptop"], now=1000 + 25 * 3600
        )
        == []
    )
    back = dict(MOVED_ROW, moved=dict(MOVED_ROW["moved"], reason="back"))
    assert notices(rows=[back], moves=[], here=["studio-laptop"], now=2000) == []
    # Brought back: its row is this computer's again, the record stays.
    assert (
        notices(rows=[{"title": "docs-search"}], moves=[MOVE], here=[], now=2000) == []
    )


@needs_node
def test_a_move_under_way_and_one_that_rolled_back_say_so():
    running = dict(MOVE, id="m2", title="flaky-ci", state="running", label="mac-mini")
    rolled = dict(
        MOVE, id="m3", title="api-auth", state="rolled_back", error="it went offline."
    )
    got = notices(
        rows=[{"title": "api-auth"}, {"title": "flaky-ci"}],
        moves=[running, rolled],
        here=[],
        now=2000,
    )
    assert sorted(n["text"] for n in got) == [
        "Couldn’t move api-auth to mac-mini: it went offline. Still here.",
        "flaky-ci: Moving to mac-mini…",
    ]
    assert all(n["move"] == "" for n in got)
    # Its computer not connected: the record alone, with Bring back.
    got = notices(rows=[], moves=[MOVE], here=[], now=2000)
    assert [(n["text"], n["move"]) for n in got] == [
        ("docs-search moved to mac-mini", "m1")
    ]


@needs_node
def test_account_switches_are_one_notice_per_batch():
    frames = [
        {
            "session": s,
            "ts": 100 + k,
            "data": {
                "to": "work",
                "to_label": "Work",
                "from": "default",
                "from_label": "Personal",
                "reset_at": 1798300800 + 40 * 60,
                "batch": "b1",
            },
        }
        for k, s in enumerate(["api-auth", "flaky-ci", "docs-refresh", "orchestrator"])
    ]
    got = run(f"W.switchNotices({json.dumps(frames)}, null, 200)")
    assert [n["text"] for n in got] == [
        "4 sessions continued on Work · Personal back 4:40 pm"
    ]
    one = run(
        f"W.switchNotices({json.dumps(frames[:1])}, function (t) {{ return t.toUpperCase(); }}, 200)"
    )
    assert [n["text"] for n in one] == [
        "API-AUTH continued on Work · Personal back 4:40 pm"
    ]
    assert run(f"W.switchNotices({json.dumps(frames)}, null, 100 + 25 * 3600)") == []


# --------------------------------------------------------------------------- #
# "+"
# --------------------------------------------------------------------------- #
@needs_node
def test_the_box_says_what_start_and_save_will_do():
    got = run(
        "[W.plan(''), W.plan('fix the login bug'), W.plan('@api-auth make tokens last 15 minutes'),"
        " W.plan('add /health\\nupdate the README\\n\\nbump deps')]"
    )
    assert [(p["kind"], p["label"], p["idea"]) for p in got] == [
        ("", "Start", "Save as an idea"),
        ("one", "Start", "Save as an idea"),
        ("send", "Send to api-auth", "Save as an idea"),
        ("many", "Start 3 sessions", "Add as 3 ideas"),
    ]
    assert (got[2]["target"], got[2]["text"]) == (
        "api-auth",
        "make tokens last 15 minutes",
    )
    assert run("W.addressed('email @bob later')") is None


# --------------------------------------------------------------------------- #
# The page's wiring
# --------------------------------------------------------------------------- #
def test_the_page_loads_it_after_the_stack_and_before_mobile_js():
    html = HTML.read_text()
    at = {
        f: html.index('src="/%s"' % f)
        for f in ("mobile-home.js", "mobile-stack.js", "mobile-work.js", "mobile.js")
    }
    assert (
        at["mobile-home.js"]
        < at["mobile-stack.js"]
        < at["mobile-work.js"]
        < at["mobile.js"]
    )
    assert phone_gate.answer_only_allowed("http", "GET", "/mobile-work.js")


def test_mobile_js_mounts_it_on_the_1_0_page_only_and_classic_keeps_its_plus():
    src = MOBILE.read_text()
    v1 = src.index("if (flock.v1) {\n      window.MindFlockHome.mount(")
    mount = src.index("window.MindFlockWork.mount(")
    assert v1 < mount < src.index("flockPaint();\n  }\n  flockInit();")
    assert (
        "if (flock.v1 && window.MindFlockWork) window.MindFlockWork.openNew(); else openNewSheet();"
        in src
    )
    assert "W.session(inst, row);" in src and "workSync();" in src
    # Short at a large text size, where the long one is cut mid-word.
    assert (
        'flock.v1 ? (window.innerWidth < 340 ? "Tell it…" : "Tell it something…")'
        in src
    )


def test_home_ends_with_the_notices_group():
    src = HOME.read_text()
    paint = src[
        src.index("  function paint(m, force) {") : src.index("  function paintHead(")
    ]
    assert "noticesSig()" in paint
    assert paint.index('group(list, "Quiet", quiet);') < paint.index("N.notices()")


def test_what_an_answer_only_phone_is_refused_the_page_does_not_offer():
    """Every write the page makes beyond answering a card is one the gate
    refuses an answer-only phone, and the page checks the phone first."""
    src = WORK.read_text()
    for method, path in (
        ("POST", "/api/ideas"),
        ("POST", "/api/router/send"),
        ("POST", "/api/work/destinations"),
        ("GET", "/api/placement/moves"),
        ("POST", "/api/placement/moves/m1/undo"),
        ("GET", "/api/placement/unsettled"),
        ("POST", "/api/placement/unsettled/p1/here"),
        ("GET", "/api/flights/f1"),
        ("POST", "/api/instances/flaky-ci/route/retry"),
    ):
        assert not phone_gate.answer_only_allowed("http", method, path), path
    # ...while what it reads to draw the card and the line is allowed.
    for path in (
        "/api/decisions",
        "/api/instances",
        "/api/mobile/phones",
        "/api/remote/hello",
    ):
        assert phone_gate.answer_only_allowed("http", "GET", path), path
    assert phone_gate.answer_only_allowed("http", "POST", "/api/decisions/c1/yes")
    assert phone_gate.answer_only_allowed("websocket", "GET", "/api/events")
    # The gates in the page: "+" refuses, the moves are not read, Bring back
    # is dropped, the route's record is not read, a stop has no actions.
    assert (
        'if (S.answerOnly !== false) { hook("toast")("This phone can only answer.'
        in src
    )
    assert "S.answerOnly === false && S.movesOk" in src
    assert (
        'if (S.answerOnly !== false) moves.forEach(function (n) { n.move = ""; });'
        in src
    )
    assert "if (S.answerOnly !== false || !S.flightOk || S.flightBusy) return;" in src
    assert "stopActions(st, S.answerOnly !== false)" in src
    # Its session page: no typing, Stop, keys, files or ship (the gate
    # refuses each), one line instead.
    assert 'app.classList.toggle("wk-ro", S.answerOnly)' in src
    assert (
        "#composer, #chat-stop-row, #keys, #smart-keys, #ship-btn, #hub-attach" in src
    )
    assert "This phone can only answer. Type to this session on your computer." in src
    for method, path in (
        ("POST", "/api/instances/flaky-ci/send"),
        ("POST", "/api/instances/flaky-ci/interrupt"),
        ("POST", "/api/hub/upload"),
    ):
        assert not phone_gate.answer_only_allowed("http", method, path), path
    # The card's answers are the stack's face(): the ops the gate allows.
    assert "st.face(card, !!S.answerOnly)" in src


def test_no_answer_goes_by_a_swipe_or_by_voice_here():
    src = WORK.read_text()
    for word in (
        "touchstart",
        "touchmove",
        "pointerdown",
        "pointermove",
        "SpeechRecognition",
        "speechSynthesis",
    ):
        assert word not in src, word


def test_text_from_sessions_never_goes_in_as_markup():
    src = WORK.read_text()
    assert "innerHTML" not in src
    assert "insertAdjacentHTML" not in src and "outerHTML" not in src


def test_the_words_are_the_tables():
    src = WORK.read_text()
    for banned in (
        "Move it back",
        "Flew",
        "flew to",
        "Retry",
        "Rerun",
        "Offload",
        "New work",
    ):
        assert banned not in src, banned
    for word in (
        "Bring back",
        "Run it again",
        "Skip this stop",
        " moved to ",
        "Save as an idea",
    ):
        assert word in src, word


# ---- starts waiting to hear from another computer (GET /api/placement/unsettled)


@needs_node
def test_a_waiting_start_says_who_is_awaited_and_what_start_it_here_does():
    rows = run(
        "W.startRows(%s)"
        % json.dumps(
            [
                {
                    "id": "p1",
                    "device": "mac-mini-7f3a",
                    "label": "mac-mini",
                    "name": "fix-login",
                    "task": "Fix the login loop",
                    "state": "unknown",
                    "sentence": "Waiting to hear from mac-mini whether it started this",
                    "actions": ["here"],
                },
                # Tried here already: the line falls back, the button retries.
                {
                    "id": "p2",
                    "device": "work-pc-21c0",
                    "state": "here",
                    "actions": ["here"],
                },
                {"name": "no id"},
            ]
        )
    )
    assert [r["id"] for r in rows] == ["p1", "p2"]
    a, b = rows
    assert a["name"] == "fix-login" and a["task"] == "Fix the login loop" and a["here"]
    assert a["line"] == "Waiting to hear from mac-mini whether it started this"
    assert a["both"] == (
        "Start it here starts it on this computer now, and mac-mini is told to "
        "cancel it. If mac-mini had already started it, it runs on both computers: "
        "close the one you don\u2019t need."
    )
    assert b["line"] == "Waiting to hear from work-pc-21c0 whether it started this"
    assert b["both"] == "Start it here tries it on this computer again."
    # The words on screen say computer, never device.
    assert "device" not in json.dumps(
        [{k: v for k, v in r.items() if k != "id"} for r in rows]
    ).replace("work-pc", "")


def test_home_draws_the_waiting_starts_in_waiting_to_start():
    home = HOME.read_text()
    paint = home[
        home.index("  function paint(m, force) {") : home.index("  function paintHead(")
    ]
    assert (
        'group(list, "Waits" /*w:state.waiting*/, waiting, N0 && typeof N0.starts === "function" ? N0.starts() : null);'
        in paint
    )
    # Home repaints when they change.
    assert "N.startsSig()" in home
    work = WORK.read_text()
    tick = work[
        work.index("  function tick(force) {") : work.index("  function readDecisions(")
    ]
    # Read only by a phone that may do more than answer (the gate refuses the rest).
    assert "S.answerOnly === false && S.startsOk" in tick
    assert '"/api/placement/unsettled/" + enc(r.id) + "/here"' in work


def _fn(src: str, name: str) -> str:
    i = src.index("  function %s(" % name)
    j = src.index("\n  }\n", i)
    return src[i:j]


def test_the_session_page_never_draws_a_card_over_the_terminal():
    """The owner: "a box hanging right above on a session when the options
    already exist below". The page draws no card; off the agent's terminal
    one line says where it asks, for an ask only, and opens that tab."""
    src = WORK.read_text(encoding="utf-8")
    paint = _fn(src, "paintSession")
    assert "cardEl(" not in paint
    assert 'S.els.card.textContent = "";' in paint
    assert "GUARD_PROMPT_KINDS.indexOf(str(c && c.kind)) >= 0" in paint
    assert (
        '"Asking in " + (t ? str(t.textContent).trim() || "Terminal" : "Terminal")'
        in paint
    )
    assert "asks && !onAgentTab()" in paint
    assert 'app.classList.remove("wk-card-on")' in paint
    assert "document.querySelector('#tabs .tab[data-tab=\"agent\"]')" in _fn(
        src, "agentTab"
    )
    assert "t.click();" in src


def test_opening_an_asking_session_from_the_list_opens_no_sheet_over_it():
    src = MOBILE.read_text(encoding="utf-8")
    i = src.index("  function sessionRow(inst) {")
    row = src[i : src.index("\n  }\n", i)]
    click = row[row.index('main.addEventListener("click"') :]
    click = click[: click.index("});")]
    assert "select(title);" in click
    assert "askOpenFor" not in click
