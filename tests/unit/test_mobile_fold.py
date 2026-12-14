"""Home's folds on the phone (backend/web/static/mobile-flock.js fold/hidden/
digest), run under node.

The rule every fold keeps: a session that needs you is never folded away. A
worker folded under its parent, a device header shut, the To-do summary line:
none of them may hide one. Each check plants a session that needs you inside
a fold and looks for it in the Needs you list and on the fold's header; each
has a control with nobody asking, where no mark may show.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FLOCK = ROOT / "backend" / "web" / "static" / "mobile-flock.js"
MOBILE = ROOT / "backend" / "web" / "static" / "mobile.js"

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


def row(title, needs="", state="idle", parent="", device="", label=""):
    return {
        "title": title,
        "needs": needs,
        "state": state,
        "parent": parent,
        "device": device,
        "deviceLabel": label,
    }


# A lead with three workers on this device, one more session here, and two
# on the Mac mini (one with a worker of its own).
def family(asking: bool):
    return [
        row("lead", state="working"),
        row("w-ui", state="working", parent="lead"),
        row("w-api", state="idle", parent="lead"),
        row(
            "w-charts",
            needs="asking" if asking else "",
            state="needs_you" if asking else "working",
            parent="lead",
        ),
        row("docs", state="idle"),
        row("mac::ios", state="working", device="mac", label="ethans-mac-mini"),
        row(
            "mac::ios-w",
            state="working",
            parent="mac::ios",
            device="mac",
            label="ethans-mac-mini",
        ),
    ]


def titles(entries):
    return [e["row"]["title"] for e in entries]


def fold(rows, closed=None, opened=None):
    opts = json.dumps({"closed": closed or {}, "open": opened or {}})
    return run(f"F.fold({json.dumps(rows)}, {opts})")


# --- workers folded under their parent ------------------------------------


def test_planted_a_folded_worker_that_asks_is_on_top_and_marks_its_parent():
    rows = family(asking=True)
    f = fold(rows)  # every parent folded (the default)
    # The worker is a card in Needs you...
    assert titles(f["needs"]) == ["w-charts"]
    assert run(f"F.hidden({json.dumps(rows)}, F.fold({json.dumps(rows)}))") == []
    # ...and its parent's folded card says one of its workers needs you.
    here = f["sections"][0]
    lead = next(e for e in here["entries"] if e["row"]["title"] == "lead")
    assert lead["open"] is False
    assert [k["title"] for k in lead["kids"]] == ["w-ui", "w-api", "w-charts"]
    assert lead["kidsNeed"] == 1
    assert run(f"F.kidsWords({json.dumps(lead)})") == "3 workers · 1 needs you"
    # Workers never stand on their own in the device list.
    assert "w-charts" not in titles(here["entries"])
    assert "w-ui" not in titles(here["entries"])


def test_control_no_worker_asks_no_mark():
    rows = family(asking=False)
    f = fold(rows)
    assert f["needs"] == []
    assert f["count"] == 0
    lead = next(e for e in f["sections"][0]["entries"] if e["row"]["title"] == "lead")
    assert lead["kidsNeed"] == 0
    assert run(f"F.kidsWords({json.dumps(lead)})") == "3 workers"
    assert all(s["needs"] == 0 for s in f["sections"])


def test_a_parent_opens_by_name_and_only_that_one():
    f = fold(family(asking=False), opened={"lead": True})
    entries = {e["row"]["title"]: e for s in f["sections"] for e in s["entries"]}
    assert entries["lead"]["open"] is True
    assert entries["mac::ios"]["open"] is False


def test_a_parent_that_needs_you_brings_its_workers_to_the_top():
    rows = family(asking=False)
    rows[0] = row("lead", needs="halted", state="needs_you")
    f = fold(rows)
    assert titles(f["needs"]) == ["lead"]
    assert [k["title"] for k in f["needs"][0]["kids"]] == ["w-ui", "w-api", "w-charts"]
    # It is not listed twice: the device list goes on without it.
    assert "lead" not in titles(f["sections"][0]["entries"])


def test_grandchildren_fold_under_the_topmost_listed_session():
    rows = [
        row("lead", state="working"),
        row("mid", state="working", parent="lead"),
        row("leaf", needs="asking", state="needs_you", parent="mid"),
    ]
    f = fold(rows)
    lead = f["sections"][0]["entries"][0]
    assert lead["row"]["title"] == "lead"
    assert [k["title"] for k in lead["kids"]] == ["mid", "leaf"]
    assert lead["kidsNeed"] == 1
    assert titles(f["needs"]) == ["leaf"]


def test_a_worker_whose_parent_is_gone_stands_alone_and_a_loop_ends():
    rows = [
        row("orphan", state="working", parent="closed-lead"),
        row("a", parent="b"),
        row("b", parent="a"),
    ]
    f = fold(rows)
    got = titles(f["sections"][0]["entries"])
    assert "orphan" in got
    # a and b name each other: one of them leads, the other is its worker.
    assert len([t for t in got if t in ("a", "b")]) == 1
    assert f["total"] == 3


# --- device headers -------------------------------------------------------


def test_planted_a_shut_device_header_still_counts_and_shows_who_needs_you():
    rows = family(asking=False) + [
        row(
            "mac::android",
            needs="asking",
            state="needs_you",
            device="mac",
            label="ethans-mac-mini",
        )
    ]
    f = fold(rows, closed={"mac": True})
    assert [s["key"] for s in f["sections"]] == ["", "mac"]
    assert f["multi"] is True
    mac = f["sections"][1]
    assert mac["open"] is False
    assert mac["label"] == "ethans-mac-mini"
    assert mac["total"] == 3 and mac["needs"] == 1
    assert run(f"F.deviceWords({json.dumps(mac)})") == "3 sessions · 1 needs you"
    # The asking one is on top whatever the header says.
    assert titles(f["needs"]) == ["mac::android"]
    assert (
        run(
            f"F.hidden({json.dumps(rows)}, F.fold({json.dumps(rows)}, {{closed: {{mac: true}}}}))"
        )
        == []
    )


def test_control_a_shut_device_with_nobody_asking_has_no_mark():
    f = fold(family(asking=False), closed={"mac": True})
    mac = f["sections"][1]
    assert mac["needs"] == 0
    assert run(f"F.deviceWords({json.dumps(mac)})") == "2 sessions"


def test_this_device_comes_first_and_one_device_has_no_fold():
    rows = family(asking=False)
    remote_first = rows[5:] + rows[:5]
    f = fold(remote_first)
    assert [s["label"] for s in f["sections"]] == ["This device", "ethans-mac-mini"]
    only_here = [r for r in rows if not r["device"]]
    g = fold(only_here, closed={"": True})
    assert g["multi"] is False
    assert g["sections"][0]["open"] is True  # nothing to shut on one device


def test_busy_sessions_lead_their_device():
    rows = [row("idle-a"), row("busy-b", state="working"), row("idle-c")]
    f = fold(rows)
    assert titles(f["sections"][0]["entries"]) == ["busy-b", "idle-a", "idle-c"]


def test_every_needing_session_is_on_top_whatever_is_folded():
    # Every combination of asking worker / shut header / open parent.
    for asking in (True, False):
        for closed in ({}, {"mac": True}, {"": True, "mac": True}):
            for opened in ({}, {"lead": True}):
                rows = family(asking) + [
                    row("mac::x", needs="ready", state="idle", device="mac"),
                    row(
                        "mac::y",
                        needs="halted",
                        state="needs_you",
                        parent="mac::ios",
                        device="mac",
                    ),
                ]
                expr = "F.hidden(%s, F.fold(%s, %s))" % (
                    json.dumps(rows),
                    json.dumps(rows),
                    json.dumps({"closed": closed, "open": opened}),
                )
                assert run(expr) == []


def test_hidden_catches_a_fold_that_drops_one():
    # The check itself works: a Needs you list missing a session is caught.
    rows = family(asking=True)
    assert run(f"F.hidden({json.dumps(rows)}, {{needs: []}})") == ["w-charts"]


# --- the To-do summary line ----------------------------------------------


def test_the_summary_line_counts_and_marks_what_needs_you():
    # Planted: a to-do that waits on you is inside the folded line: the line
    # carries a mark, in words that say it is a TO-DO. It is never "N need
    # you": that is the count of sessions stopped on you, and one screen
    # showing "1 needs you" over "NEEDS YOU 7" was two numbers for one word.
    assert run("F.digest({you: 3, check: 5, todo: 12})") == {
        "parts": [
            {"key": "check", "n": 5, "text": "5 to check"},
            {"key": "todo", "n": 12, "text": "12 to-dos"},
        ],
        "you": 3,
        "mark": "3 to-dos wait on you",
    }
    assert run("F.digest({you: 1, todo: 1})") == {
        "parts": [{"key": "todo", "n": 1, "text": "1 to-do"}],
        "you": 1,
        "mark": "1 to-do waits on you",
    }
    assert "need" not in run("F.digest({you: 2, todo: 2})")["mark"]
    # Control: nothing needs you, no mark.
    assert run("F.digest({check: 2, todo: 3})")["mark"] == ""
    empty = {"parts": [], "you": 0, "mark": ""}
    assert run("[F.digest({}), F.digest(null), F.digest({you: -2, check: 'x'})]") == [
        empty,
        empty,
        empty,
    ]


# --- the page uses the rules -----------------------------------------------


def test_home_draws_from_the_fold_and_never_folds_needs_you():
    js = MOBILE.read_text()
    home = js[
        js.index("  function flockHome(force)") : js.index("  var FLOCK_CLEARED_MS")
    ]
    assert "FL.fold(rows," in home
    # The Needs you group has no "Show N more": every card is drawn.
    needs = home[home.index("f.needs.forEach") :][:400]
    assert "FLOCK_QUIET_SHOWN" not in needs
