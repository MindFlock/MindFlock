"""Your computers and Move to on the phone (T-154, SPEC §11, §13.1, §13.1.1):
mobile-computers.js's rules run under node, and the page's wiring read as
text.

The phone says what the desktop says: the same state words per computer,
the same This computer lead sentence, the same Move to list with the same
greyed reasons, and the same request to move (the server's safe handoff, at
the session's next pause). An answer-only phone is shown none of it."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
COMP = STATIC / "mobile-computers.js"
MOBILE = STATIC / "mobile.js"
MOVE_MENU = ROOT / "frontend" / "src" / "components" / "devices" / "MoveToMenu.tsx"
PLACEMENT = ROOT / "frontend" / "src" / "lib" / "placement.ts"
MODEL = (
    ROOT
    / "frontend"
    / "src"
    / "components"
    / "bars"
    / "items"
    / "memory"
    / "thisComputerModel.ts"
)

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = (
        f"const C = require({json.dumps(str(COMP))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


GB = 1024 * 1024 * 1024

DEVICES = {
    "self": {"device": "laptop", "host": "work-laptop"},
    "devices": [
        {"device": "laptop", "host": "work-laptop", "member": True, "connected": True},
        {"device": "mini", "host": "mac-mini", "member": True, "connected": True},
        {"device": "work", "host": "work-pc", "member": True, "connected": True},
        {"device": "old", "host": "old-box", "member": True, "connected": False},
        {"device": "stranger", "host": "x", "member": False, "connected": False},
    ],
}

PLACEMENT_DEVICES = {
    "peers": [
        {
            "device": "mini",
            "host": "mac-mini",
            "ok": True,
            "stale": False,
            "report": {
                "label": "mac-mini",
                "headroom": {
                    "memory": {"available_mb": 10035, "level": "ok"},
                    "cpu": {"level": "ok"},
                },
            },
        },
        {
            "device": "work",
            "host": "work-pc",
            "ok": True,
            "stale": False,
            "report": {
                "label": "work-pc",
                "headroom": {
                    "memory": {"available_mb": 2048, "level": "low"},
                    "cpu": {"level": "ok"},
                    "room_for": 0,
                },
                "power": {"on_battery": True},
            },
        },
    ]
}
TAKES = {"mini": {"takes": True, "always_on": True}, "work": {"takes": False}}


@needs_node
def test_your_computers_in_words_like_the_desktop():
    got = run(
        f"C.others({json.dumps(PLACEMENT_DEVICES)}, {json.dumps(TAKES)}, {json.dumps(DEVICES)})"
        ".map(c => [c.key, c.name, c.word, C.otherLine(c)])"
    )
    assert got == [
        ["mini", "mac-mini", "fine", "fine · 9.8 GB free · takes sessions"],
        ["work", "work-pc", "memory tight", "memory tight · 2.0 GB free"],
        ["old", "old-box", "not connected", "not connected"],
    ]


@needs_node
def test_this_computer_reads_ok_tight_or_busy():
    got = run("""[
          C.thisWord({ level: "ok", cpu: { level: "ok" } }),
          C.thisWord({ level: "low" }),
          C.thisWord({ level: "critical" }),
          C.thisWord({ level: "ok", cpu: { level: "busy" } }),
          C.thisWord(null),
          C.selfName({ self: { device: "laptop", host: "work-laptop" } }),
          C.selfName({}),
          C.linked(%s).map(d => d.device),
        ]""" % json.dumps(DEVICES))
    assert got == [
        "fine",
        "memory tight",
        "memory tight",
        "CPU busy",
        "fine",
        "work-laptop",
        "This computer",
        ["mini", "work", "old"],
    ]


@needs_node
def test_the_chip_shows_with_more_than_one_computer_and_is_amber_when_short():
    got = run("""[
          C.chipOf({ count: 1, name: "work-laptop", short: false }),
          C.chipOf({ count: 3, name: "work-laptop", short: false }),
          C.chipOf({ count: 2, name: "work-laptop", short: true }),
        ]""")
    assert got == [
        {"show": False, "text": "", "hot": False},
        {"show": True, "text": "work-laptop", "hot": False},
        {"show": True, "text": "work-laptop", "hot": True},
    ]


# --------------------------------------------------------------------------- #
# The This computer lead sentence (§13.1), as the desktop's leadOf says it
# --------------------------------------------------------------------------- #
@needs_node
def test_the_lead_sentence_calm_tight_and_busy():
    here = [
        {"title": "docs-refresh", "sleptForMemory": False},
        {"title": "flaky-ci", "sleptForMemory": True},
        {"title": "api-auth", "sleptForMemory": False},
    ]
    got = run(f"""(() => {{
          const here = {json.dumps(here)};
          const names = {{ mini: "mac-mini" }};
          return [
            C.leadOf({{ reading: {{ level: "ok", cpu: {{ level: "ok" }} }}, here }}),
            C.leadOf({{ reading: {{ level: "low" }}, here, episode: {{ open: {{ slept: ["api-auth"] }} }}, names,
                       proposals: [{{ id: "p1", title: "docs-refresh", device: "mini", at: 2 }}] }}),
            C.leadOf({{ reading: {{ level: "low" }}, here, names,
                       moves: [{{ id: "m1", title: "docs-refresh", device: "mini", state: "running" }}] }}),
            C.leadOf({{ reading: {{ level: "ok", cpu: {{ level: "busy" }}, gate: {{ queued: [1] }} }}, here: [], names }}),
          ];
        }})()""")
    assert got == [
        {"text": "All fine. Nothing to do.", "keep": None},
        {
            "text": "Memory is tight. MindFlock put 2 idle sessions to sleep. Next, docs-refresh can move to mac-mini.",
            "keep": {
                "kind": "proposal",
                "title": "docs-refresh",
                "to": "mac-mini",
                "id": "p1",
            },
        },
        {
            "text": "Memory is tight. MindFlock put 1 idle session to sleep. Next, docs-refresh moves to mac-mini at its next pause.",
            "keep": None,
        },
        {"text": "CPU is busy. New starts wait (1 queued).", "keep": None},
    ]


def test_the_lead_words_are_the_desktops():
    desk = MODEL.read_text()
    phone = COMP.read_text()
    for words in (
        "All fine. Nothing to do.",
        '"Memory is tight."',
        '" MindFlock put "',
        '"CPU is busy."',
        '" New starts wait ("',
        '" Next, "',
        '" at its next pause."',
        '" can move to "',
    ):
        assert words in desk, words
        assert words in phone, words


@needs_node
def test_the_meters_say_memory_used_of_total_and_cpu():
    got = run(
        f"C.meters({{ total: {int(25.4 * GB)}, available: {int(3 * GB)}, level: 'low', cpu: {{ util: 34.4, level: 'ok' }} }})"
    )
    assert got == [
        {"label": "Memory", "pct": 88, "text": "22.4 of 25.4 GB", "hot": True},
        {"label": "CPU", "pct": 34, "text": "34%", "hot": False},
    ]


# --------------------------------------------------------------------------- #
# Move to: the same list, the same greyed reasons
# --------------------------------------------------------------------------- #
@needs_node
def test_move_to_lists_the_computers_with_the_desktops_reasons():
    decision = {
        "candidates": [
            {
                "device": "mini",
                "excluded": "has no checkout of acme-api",
                "always_on": True,
            },
            {"device": "work", "excluded": "codex is not signed in there"},
        ]
    }
    got = run(f"""(() => {{
          const cs = C.others({json.dumps(PLACEMENT_DEVICES)}, {json.dumps(TAKES)}, {json.dumps(DEVICES)});
          return C.targetsFor(cs, {json.dumps(decision)}, "");
        }})()""")
    assert got == [
        {
            "key": "mini",
            "name": "mac-mini",
            "why": "",
            "room": "9.8 GB free · always on",
            "note": "acme-api isn't there yet · it is copied over first",
        },
        {
            "key": "work",
            "name": "work-pc",
            "why": "Codex isn't signed in there",
            "room": "2.0 GB free",
            "note": "",
        },
        {
            "key": "old",
            "name": "old-box",
            "why": "not connected",
            "room": "",
            "note": "",
        },
    ]


@needs_node
def test_battery_and_no_room_grey_a_computer_without_a_decision():
    got = run(f"""(() => {{
          const cs = C.others({json.dumps(PLACEMENT_DEVICES)}, {json.dumps(TAKES)}, {json.dumps(DEVICES)});
          return C.targetsFor(cs, null, "").map(t => [t.key, t.why]);
        }})()""")
    assert got == [["mini", ""], ["work", "on battery"], ["old", "not connected"]]


@needs_node
def test_the_hard_reasons_read_as_the_desktop_reads_them():
    got = run(
        """["is offline or not answering", "claude is not signed in there", "aider is not installed there",
            "runs an older MindFlock", "is not one of your linked devices", "can't take it: disk is full",
            "takes no automatic placements", "is busy"].map(C.hardReason)"""
    )
    assert got == [
        {"why": "not connected", "note": ""},
        {"why": "Claude Code isn't signed in there", "note": ""},
        {"why": "Aider isn't installed there", "note": ""},
        {"why": "runs an older MindFlock", "note": ""},
        {"why": "not one of your computers", "note": ""},
        {"why": "disk is full", "note": ""},
        {"why": "", "note": ""},
        {"why": "busy", "note": ""},
    ]


def test_the_move_words_are_the_desktops():
    desk = MOVE_MENU.read_text() + PLACEMENT.read_text()
    phone = COMP.read_text()
    for words in (
        " isn't there yet · it is copied over first",
        "Start it again there.",
        "at its next pause",
        "not connected",
        "on battery",
        "no room",
        "No other computer yet",
        "add one first",
        "Add a computer…",
        "Nothing here to move",
        "Still here.",
    ):
        assert words in desk, words
        assert (
            words.replace("…", "\\u2026").replace("·", "\\u00b7") in phone
            or words in phone
        ), words


@needs_node
def test_what_does_not_travel_is_said_before_the_tap():
    got = run("""[
          C.staysHereNote({ listening: [{ port: 5173 }] }),
          C.staysHereNote({ listening: [{ port: 5173 }, { port: 8080 }, { port: 9 }] }),
          C.staysHereNote({ listening: [] }),
          C.staysHereNote({}),
        ]""")
    assert got == [
        "Its dev server on :5173 stops here. Start it again there.",
        "Its dev server on :5173 and :8080 stops here. Start it again there.",
        "",
        "",
    ]


@needs_node
def test_a_working_session_moves_at_its_next_pause_an_idle_one_at_once():
    got = run("""[
          ["working", "asks", "idle", "asleep", "failed", "review"].map(C.atPause),
          C.moveWords({ stage: "waiting", to: "mac-mini" }),
          C.moveWords({ stage: "waiting", to: "mac-mini", why: "api is switching to another account — move it once the switch is done" }),
          C.moveWords({ stage: "moving", to: "mac-mini" }),
          C.moveWords({ stage: "failed", to: "mac-mini", error: "it went offline" }),
          C.moveWords({ stage: "failed", to: "mac-mini" }),
          C.moveWords({ stage: "failed", back: true, from: "mac-mini", error: "no answer" }),
          C.moveWords(null),
        ]""")
    assert got == [
        [False, False, True, True, True, True],
        "To mac-mini at its next pause",
        # Mid-switch to another account: the server's sentence, then a retry.
        "api is switching to another account — move it once the switch is done. To mac-mini after that",
        "Moving to mac-mini…",
        "Couldn't move to mac-mini: it went offline. Still here.",
        "Couldn't move to mac-mini: it could not be reached. Still here.",
        "Couldn't bring it back: no answer. Still on mac-mini.",
        "",
    ]


@needs_node
def test_bring_back_finds_the_move_that_sent_it_there():
    moves = [
        {
            "id": "m1",
            "title": "api",
            "device": "mini",
            "state": "done",
            "namespaced": "mini::api",
            "started": 5,
        },
        {
            "id": "m0",
            "title": "api",
            "device": "mini",
            "state": "done",
            "remote_title": "api",
            "started": 1,
        },
        {
            "id": "m2",
            "title": "docs",
            "device": "mini",
            "state": "failed",
            "namespaced": "mini::docs",
        },
    ]
    got = run(f"""(() => {{
          const m = {json.dumps(moves)};
          const id = (r) => r ? r.id : null;
          return [
            id(C.moveOf({{ title: "mini::api", device: "mini" }}, m)),
            id(C.moveOf({{ title: "mini::docs", device: "mini" }}, m)),
            id(C.moveOf({{ title: "api" }}, m)),
            C.isLocal({{ title: "api" }}), C.isLocal({{ title: "mini::api" }}), C.isLocal({{ title: "x", device: "mini" }}),
            C.isLocal({{ title: "x", remote_peer: "p" }}),
          ];
        }})()""")
    assert got == ["m1", None, None, True, False, False, False]


def test_the_move_goes_through_the_servers_safe_handoff():
    src = COMP.read_text()
    assert '"/api/instances/" + enc(l.title) + "/handoff"' in src
    assert "{ device: l.device }" in src
    assert 'j.code === "not_at_turn_boundary"' in src
    # A session mid-switch to another account waits and retries (T-119).
    assert 'j.code === "switching") { l.stage = "waiting"' in src
    assert '"/api/placement/moves/" + enc(rec.id) + "/undo"' in src
    # The desktop sends the same.
    desk = PLACEMENT.read_text()
    assert "/handoff" in desk and "/undo" in desk


def test_move_to_sits_in_the_sessions_sheet_and_only_for_a_phone_that_may_act():
    mob = MOBILE.read_text()
    assert "MC.moveRow(title, inst," in mob
    src = COMP.read_text()
    assert "if (C.answerOnly !== false || !inst || inst.remote_peer" in src
    # The reads Move to needs are refused to an answer-only phone: it never
    # reads them (refresh() waits for answerOnly === false).
    assert "if (C.answerOnly !== false || !C.devicesOk) return;" in src
    for path in ("/api/devices", "/api/placement/devices", "/api/placement/moves"):
        assert not phone_gate.answer_only_allowed("http", "GET", path), path
    assert not phone_gate.answer_only_allowed(
        "http", "POST", "/api/instances/a/handoff"
    )


def test_more_lists_the_desktops_names_for_a_phone_that_may_act():
    mob = MOBILE.read_text()
    block = mob[
        mob.index("function flockMenu()") : mob.index("// Swipe in from the left edge")
    ]
    order = [
        block.index('row("' + w + '"')
        for w in ("Your list", "Recently closed", "Extensions", "Reports", "Settings")
    ]
    assert order == sorted(order)
    assert "if (flock.v1 && mayAct) {" in block
    # The words table: never "To-dos" or "Repo stats" on the phone.
    for banned in ('"To-dos"', '"Repo stats"'):
        assert banned not in block
