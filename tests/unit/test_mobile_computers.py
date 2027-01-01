"""Your computers and Move to on the phone (T-154, SPEC §11, §13.1, §13.1.1):
mobile-computers.js's rules run under node, and the page's wiring read as
text.

The phone says what the desktop says: the same state words per computer,
the same This computer lead sentence, the same Move to list with the same
greyed reasons, and the same request to move (kept by the server until the
session's next pause, then its safe handoff). An answer-only phone is shown none of it.
"""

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
def test_a_computer_has_the_name_the_desktop_gives_it_without_local():
    """The phone's computer chip said "work-laptop.local" under a Home that
    says "work-laptop" (a walk at desktop width): a Mac's ".local" goes, on
    this computer's name and on every other one, as on the desktop."""
    devices = {
        "self": {"device": "laptop", "host": "work-laptop.local"},
        "devices": [
            {
                "device": "laptop",
                "host": "work-laptop.local",
                "member": True,
                "connected": True,
            },
            {
                "device": "mini",
                "host": "mac-mini.LOCAL",
                "member": True,
                "connected": True,
            },
        ],
    }
    assert run(f"C.selfName({json.dumps(devices)})") == "work-laptop"
    got = run(f"C.others({{}}, null, {json.dumps(devices)}).map(c => c.name)")
    assert got == ["mac-mini"]
    peers = {
        "peers": [
            {
                "device": "mini",
                "host": "mac-mini.local",
                "ok": True,
                "stale": False,
                "report": {"label": "mac-mini.local", "headroom": {}},
            }
        ]
    }
    assert run(f"C.others({json.dumps(peers)}, null, null).map(c => c.name)") == [
        "mac-mini"
    ]
    # a name that only ends in "local" as a word keeps it
    assert run('C.selfName({self: {host: "glocal"}})') == "glocal"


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
def test_a_move_this_phone_asked_for_is_said_step_by_step_wherever_you_are():
    """The phone walk: Move to from inside the session, the server took the
    request and then failed it ("mac-mini's MindFlock cannot receive files
    yet"), and the session's screen said nothing (the line is the row's, in
    the list). Each new step of a move this phone asked for is said once."""
    got = run("""(() => {
          const w = { to: "mac-mini", said: "", stage: "" };
          const wait = { stage: "waiting", to: "mac-mini" };
          const moving = { stage: "moving", to: "mac-mini" };
          const failed = { stage: "failed", to: "mac-mini", error: "mac-mini's MindFlock cannot receive files yet" };
          return [
            C.watchStep(w, wait, true),
            C.watchStep({ to: "mac-mini", said: "To mac-mini at its next pause", stage: "waiting" }, wait, true),
            C.watchStep({ to: "mac-mini", said: "To mac-mini at its next pause", stage: "waiting" }, moving, true),
            C.watchStep({ to: "mac-mini", said: "Moving to mac-mini\u2026", stage: "moving" }, failed, true),
            C.watchStep({ to: "mac-mini", said: "Moving to mac-mini\u2026", stage: "moving" }, null, false),
            // Over while it still waited (closed, or the wait dropped): nothing.
            C.watchStep({ to: "mac-mini", said: "To mac-mini at its next pause", stage: "waiting" }, null, false),
            C.watchStep({ to: "mac-mini", said: "", stage: "" }, null, true),
          ];
        })()""")
    assert got == [
        {"say": "To mac-mini at its next pause", "fail": False, "done": False},
        {"say": "", "fail": False, "done": False},
        {"say": "Moving to mac-mini\u2026", "fail": False, "done": False},
        {
            "say": "Couldn't move to mac-mini: mac-mini's MindFlock cannot receive files yet. Still here.",
            "fail": True,
            "done": True,
        },
        {"say": "Moved to mac-mini.", "fail": False, "done": True},
        {"say": "", "fail": False, "done": True},
        {"say": "", "fail": False, "done": True},
    ]


def test_the_phone_follows_one_move_after_each_list_read_through_its_status_line():
    src = COMP.read_text()
    assert (
        'if (!C.moveMany) C.watch[title] = { to: label || device, said: "", stage: "" };'
        in src
    )
    assert (
        'if (step.say) { w.said = step.say; hook("say")(step.say, step.fail); }' in src
    )
    mob = MOBILE.read_text()
    assert "say: function (msg, fail) { flashStatus(msg, fail ? 8000 : 0); }," in mob
    assert (
        "if (window.MindFlockComputers && window.MindFlockComputers.watch) window.MindFlockComputers.watch();"
        in mob
    )
    assert "        computersOnPoll();\n" in mob  # in poll, after each list read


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


def test_the_move_is_kept_by_the_server_like_the_desktops():
    """T-188: the phone asks the server to keep the move until the session's
    next pause (core.move_wait), the desktop's own request; the line is the
    row's, so it is the same on every window and survives this page."""
    src = COMP.read_text()
    assert '"/api/instances/" + enc(title) + "/move-to"' in src
    assert '{ device: device, label: label || device, from: "phone" }' in src
    assert '"/api/instances/" + enc(title) + "/move-to/cancel"' in src
    assert '"/api/instances/" + enc(title) + "/never-move"' in src
    assert '"/api/placement/moves/" + enc(rec.id) + "/undo"' in src
    # No move is held or fired from the page any more.
    assert "/handoff" not in src
    assert "setInterval" not in src
    # The desktop sends the same.
    desk = PLACEMENT.read_text() + MOVE_MENU.read_text()
    assert "/move-to" in desk and "/never-move" in desk and "/undo" in desk
    assert "/handoff`" not in MOVE_MENU.read_text()


@needs_node
def test_the_line_is_the_rows_own():
    got = run("""(() => {
          const w = { device: "mini", label: "mac-mini", stage: "waiting", at: 1, cancel: true };
          const row = { title: "api", move: { pinned: false, wait: w } };
          const sent = { title: "api", device: "mini", to: "mac-mini", stage: "waiting", at: 1000 };
          const back = { title: "api", to: "laptop", stage: "moving", back: true };
          return [
            C.moveWords(C.lineOf(row, null)),
            C.moveWords(C.lineOf({ title: "api", move: { wait: Object.assign({}, w, { stage: "moving", cancel: false }) } }, null)),
            C.lineOf({ title: "api", move: { wait: Object.assign({}, w, { stage: "moving", cancel: false }) } }, null).cancel,
            C.moveWords(C.lineOf({ title: "api", move: { wait: Object.assign({}, w, { stage: "failed", error: "it is not connected" }) } }, null)),
            C.lineOf({ title: "api" }, null),
            C.moveWords(C.lineOf({ title: "api" }, sent, 2000)),
            C.lineOf({ title: "api" }, sent, 1000 + 60000),
            C.lineOf(row, back) === back,
          ];
        })()""")
    assert got == [
        "To mac-mini at its next pause",
        "Moving to mac-mini…",
        False,
        "Couldn't move to mac-mini: it is not connected. Still here.",
        None,
        "To mac-mini at its next pause",
        None,
        True,
    ]


@needs_node
def test_several_at_once_leave_pinned_sessions_and_other_computers_sessions():
    got = run("""C.moveManySplit([
          { title: "a", local: true },
          { title: "b", local: true, pinned: true },
          { title: "mini::c", local: false },
        ])""")
    assert got == {
        "apply": ["a"],
        "skip": [
            {
                "title": "b",
                "one": "is pinned to this computer",
                "many": "are pinned to this computer",
            },
            {
                "title": "mini::c",
                "one": "is on another computer",
                "many": "are on other computers",
            },
        ],
    }


def test_never_move_this_one_and_the_selection_clearing():
    src = COMP.read_text()
    assert 'var NEVER_MOVE = "Never move this one";' in src
    assert 'var STAYS_HERE = "Stays on this computer \\u00b7 you pinned it";' in src
    # Off, its line says what the pin does in a person's words: the phone
    # walk met "the ladder and Move to leave it here" (the ladder is the
    # server's name for the steps that free memory).
    assert (
        'var NEVER_MOVE_OFF = "Keeps it on this computer, even when memory runs low";'
        in src
    )
    assert "ladder" not in "".join(re.findall(r'"[^"\n]*"', src)).lower()
    assert "Stays on this computer · you pinned it" in MOVE_MENU.read_text()
    # After a Move to for several (the selection bar), the selection clears,
    # as the desktop's selection bar does.
    assert "C.moveMany = Array.isArray(titles);" in src
    assert (
        "if (C.moveMany && W && W.MindFlockSelect && W.MindFlockSelect.clear) W.MindFlockSelect.clear();"
        in src
    )
    assert (
        "setBulkMode(false)"
        in (
            ROOT / "frontend" / "src" / "components" / "sidebar" / "SelectionBar.tsx"
        ).read_text()
    )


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
    for path in (
        "/api/instances/a/handoff",
        "/api/instances/a/move-to",
        "/api/instances/a/move-to/cancel",
        "/api/instances/a/never-move",
    ):
        assert not phone_gate.answer_only_allowed("http", "POST", path), path


def test_more_lists_the_desktops_names_for_a_phone_that_may_act():
    mob = MOBILE.read_text()
    block = mob[
        mob.index("function flockMenu()") : mob.index("// Swipe in from the left edge")
    ]
    order = [
        block.index('row("' + w + '"')
        for w in ("Your list", "Recently closed", "Extensions", "Numbers", "Settings")
    ]
    assert order == sorted(order)
    # Update 3: Incoming left the head for Projects; ⋯ keeps it, every phone.
    assert block.index('incomingArrived ? "Incoming \\u00b7 "') < order[1]
    assert "if (flock.v1 && mayAct) {" in block
    # The words table: never "To-dos" or "Repo stats" on the phone.
    for banned in ('"To-dos"', '"Repo stats"'):
        assert banned not in block


# --------------------------------------------------------------------------- #
# Free disk space beside memory, the desktop's words and colours
# --------------------------------------------------------------------------- #
def _disk_placement(mini_disk, work_disk):
    doc = json.loads(json.dumps(PLACEMENT_DEVICES))
    for p in doc["peers"]:
        if p["device"] == "mini" and mini_disk is not None:
            p["report"]["headroom"]["disk"] = mini_disk
        if p["device"] == "work" and work_disk is not None:
            p["report"]["headroom"]["disk"] = work_disk
    return doc


@needs_node
def test_the_phone_says_each_computers_free_disk_beside_memory():
    doc = _disk_placement(
        {
            "free_mb": 35 * 1024,
            "total_mb": 228 * 1024,
            "level": "ok",
            "where": "this disk",
        },
        {
            "free_mb": 1400,
            "total_mb": 476 * 1024,
            "level": "critical",
            "where": "Windows drive C:",
        },
    )
    got = run(
        f"C.others({json.dumps(doc)}, {json.dumps(TAKES)}, {json.dumps(DEVICES)})"
        ".map(c => [c.key, C.otherLine(c), C.otherLineParts(c).filter(p => p.tone).map(p => [p.text, p.tone])])"
    )
    assert got == [
        ["mini", "fine · 9.8 GB free · Disk 35 GB free · takes sessions", []],
        [
            "work",
            "memory tight · 2.0 GB free · Disk 1.4 GB free, almost full",
            [["Disk 1.4 GB free, almost full", "crit"]],
        ],
        ["old", "not connected", []],
    ]


@needs_node
def test_the_phone_low_disk_is_amber_and_an_older_computer_says_nothing():
    doc = _disk_placement(
        {"free_mb": 6250, "total_mb": 256 * 1024, "level": "low", "where": "this disk"},
        None,
    )
    got = run(
        f"C.others({json.dumps(doc)}, {json.dumps(TAKES)}, {json.dumps(DEVICES)})"
        ".map(c => [c.key, C.otherLineParts(c).map(p => [p.text, p.tone])])"
    )
    assert got[0] == [
        "mini",
        [
            ["fine", ""],
            ["9.8 GB free", ""],
            ["Disk 6.1 GB free, low", "warn"],
            ["takes sessions", ""],
        ],
    ]
    # work's report has no disk (an older MindFlock): no disk words, never "0".
    assert all("Disk" not in p[0] for p in got[1][1])


@needs_node
def test_the_phone_this_computer_line_and_disk_meter():
    self_rep = {
        "headroom": {
            "disk": {
                "free_mb": 212 * 1024,
                "total_mb": 460 * 1024,
                "level": "ok",
                "where": "this disk",
            }
        }
    }
    got = run(
        f"[C.thisLineParts({{ level: 'ok' }}, {json.dumps(self_rep)}),"
        f" C.meters({{ total: {int(25.4 * GB)}, available: {int(3 * GB)}, level: 'ok' }}, {json.dumps(self_rep)})[2],"
        f" C.meters({{ level: 'ok' }}, {{ headroom: {{ disk: {{ free_mb: 900, total_mb: 100000, level: 'critical' }} }} }})[2],"
        f" C.meters({{ level: 'ok' }}, null).length,"
        " [C.fmtMb(215), C.fmtMb(1434), C.fmtMb(35 * 1024), C.fmtMb(1900 * 1024)]]"
    )
    assert got[0] == [
        {"text": "fine", "tone": ""},
        {"text": "Disk 212 GB free", "tone": ""},
    ]
    assert got[1] == {
        "label": "Disk",
        "pct": 54,
        "text": "212 GB free of 460 GB",
        "hot": False,
        "tone": "",
    }
    assert got[2] == {
        "label": "Disk",
        "pct": 99,
        "text": "almost full: 900 MB free of 98 GB",
        "hot": True,
        "tone": "crit",
    }
    assert got[3] == 2
    assert got[4] == ["215 MB", "1.4 GB", "35 GB", "1.9 TB"]
